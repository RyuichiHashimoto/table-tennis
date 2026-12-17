"""OpenAI Responses API の最小クライアント。"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Mapping

from pydantic import BaseModel, ValidationError


RESPONSES_URL = "https://api.openai.com/v1/responses"
DEFAULT_MODEL = "gpt-4.1"


class VideoAnalysisLLMError(RuntimeError):
    """動画分析用LLMの呼び出しに失敗したことを表す。"""


def structured_response(
    *,
    instructions: str,
    prompt: str,
    image_data_urls: list[str],
    schema_model: type[BaseModel],
    schema_name: str,
    api_key: str | None = None,
    model: str | None = None,
    timeout_sec: int = 180,
) -> BaseModel:
    key = api_key or os.getenv("OPENAI_API_KEY")
    if not key:
        raise VideoAnalysisLLMError("OPENAI_API_KEY is required for llm strategy")
    selected_model = model or os.getenv("VIDEO_ANALYSIS_LLM_MODEL") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL
    content: list[dict[str, Any]] = [{"type": "input_text", "text": prompt}]
    content.extend({"type": "input_image", "image_url": url, "detail": "high"} for url in image_data_urls)
    payload = {
        "model": selected_model,
        "instructions": instructions,
        "input": [{"role": "user", "content": content}],
        "text": {
            "format": {
                "type": "json_schema",
                "name": schema_name,
                "strict": True,
                "schema": schema_model.model_json_schema(),
            }
        },
    }
    request = urllib.request.Request(
        RESPONSES_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_sec) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise VideoAnalysisLLMError(f"LLM request failed: {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise VideoAnalysisLLMError(f"LLM request failed: {exc}") from exc
    return _parse_response(body, schema_model)


def _parse_response(response: Mapping[str, Any], schema_model: type[BaseModel]) -> BaseModel:
    if response.get("status") not in (None, "completed"):
        raise VideoAnalysisLLMError(f"LLM response did not complete: {response.get('status')}")
    texts: list[str] = []
    for item in response.get("output", []):
        if not isinstance(item, Mapping) or item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if not isinstance(content, Mapping):
                continue
            if content.get("type") == "refusal":
                raise VideoAnalysisLLMError(f"LLM refused analysis: {content.get('refusal', '')}")
            if content.get("type") == "output_text":
                texts.append(str(content.get("text", "")))
    output = "".join(texts).strip()
    if not output:
        raise VideoAnalysisLLMError("LLM response did not include output text")
    try:
        return schema_model.model_validate_json(output)
    except ValidationError as exc:
        raise VideoAnalysisLLMError(f"LLM output failed schema validation: {exc}") from exc
