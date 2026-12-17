"""Web検索を使って大会日程の公式収集元URLを発見する。"""

from __future__ import annotations

import json
import os
from typing import Any, Mapping
from urllib.parse import urldefrag, urlparse

from pydantic import ValidationError

from jobs.schedule.extractor import DEFAULT_MODEL, DEFAULT_TIMEOUT_SEC, OPENAI_RESPONSES_URL, _post_json
from jobs.schedule.schemas import DiscoveredSource, MAX_DISCOVERED_SOURCES, SourceDiscovery
from jobs.schedule.sources import SourceFetchError, normalize_domain


MAX_ALLOWED_DOMAINS = 100
DEFAULT_MAX_TOOL_CALLS = 5


class SourceDiscoveryError(RuntimeError):
    """エージェント方式の収集元探索に失敗したことを表す。"""


def discover_sources(
    prompt: str,
    *,
    allowed_domains: list[str] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> list[DiscoveredSource]:
    """プロンプトに従ってWeb検索し、検索結果で確認できたURLだけを返す。"""
    if not prompt.strip():
        raise SourceDiscoveryError("search prompt is required for agent mode")
    domains = _normalize_domains(allowed_domains or [])
    key = api_key or os.getenv("OPENAI_API_KEY")
    if not key:
        raise SourceDiscoveryError("OPENAI_API_KEY is required for agent mode")
    selected_model = model or os.getenv("SCHEDULE_AGENT_MODEL") or os.getenv("OPENAI_MODEL") or DEFAULT_MODEL

    payload = _build_discovery_payload(prompt.strip(), domains, selected_model)
    try:
        response = _post_json(OPENAI_RESPONSES_URL, payload, key, timeout_sec)
    except Exception as exc:
        raise SourceDiscoveryError(f"source discovery request failed: {exc}") from exc
    return _parse_discovery_response(response, domains)


def _build_discovery_payload(prompt: str, allowed_domains: list[str], model: str) -> dict[str, Any]:
    """Responses APIのWeb検索リクエストを組み立てる。"""
    web_search: dict[str, Any] = {"type": "web_search", "search_context_size": "medium"}
    if allowed_domains:
        web_search["filters"] = {"allowed_domains": allowed_domains}
    return {
        "model": model,
        "tools": [web_search],
        "tool_choice": "required",
        "max_tool_calls": DEFAULT_MAX_TOOL_CALLS,
        "include": ["web_search_call.action.sources"],
        "instructions": (
            "あなたは卓球大会日程の公式情報源を探す調査担当者です。"
            "必ずWeb検索を行い、主催団体、競技団体、会場などの公式ページを優先してください。"
            "大会情報そのものではなく、日程を確認できるページURLを最大"
            f"{MAX_DISCOVERED_SOURCES}件返してください。"
            "SNS、まとめサイト、検索結果ページ、情報の裏付けがないURLは除外してください。"
            "urlには検索で実際に確認した完全なURLを変更せずに入れてください。"
        ),
        "input": prompt,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "schedule_source_discovery",
                "strict": True,
                "schema": SourceDiscovery.model_json_schema(),
            }
        },
    }


def _parse_discovery_response(
    response: Mapping[str, Any],
    allowed_domains: list[str] | None = None,
) -> list[DiscoveredSource]:
    """構造化出力を検証し、Web検索の参照元に含まれるURLだけを採用する。"""
    if response.get("status") not in (None, "completed"):
        raise SourceDiscoveryError(f"source discovery did not complete: {response.get('status')}")

    texts: list[str] = []
    for item in response.get("output", []):
        if not isinstance(item, Mapping) or item.get("type") != "message":
            continue
        for content in item.get("content", []):
            if not isinstance(content, Mapping):
                continue
            if content.get("type") == "refusal":
                raise SourceDiscoveryError(f"source discovery was refused: {content.get('refusal', '')}")
            if content.get("type") == "output_text":
                texts.append(str(content.get("text", "")))
    output_text = "".join(texts).strip()
    if not output_text:
        raise SourceDiscoveryError("source discovery did not include output text")
    try:
        discovery = SourceDiscovery.model_validate_json(output_text)
    except ValidationError as exc:
        raise SourceDiscoveryError(f"source discovery output failed schema validation: {exc}") from exc

    searched_urls = _collect_search_source_urls(response)
    if not searched_urls:
        raise SourceDiscoveryError("source discovery did not include verifiable web search sources")

    domains = _normalize_domains(allowed_domains or [])
    accepted: list[DiscoveredSource] = []
    seen_urls: set[str] = set()
    for source in discovery.sources:
        normalized_url = _normalize_url(source.url)
        hostname = (urlparse(normalized_url).hostname or "").lower()
        if normalized_url not in searched_urls:
            continue
        if domains and not any(hostname == domain or hostname.endswith(f".{domain}") for domain in domains):
            continue
        if normalized_url not in seen_urls:
            accepted.append(source.model_copy(update={"url": normalized_url}))
            seen_urls.add(normalized_url)
    return accepted


def _collect_search_source_urls(response: Mapping[str, Any]) -> set[str]:
    """Web検索ツールが実際に参照したURLを収集する。"""
    urls: set[str] = set()
    for item in response.get("output", []):
        if not isinstance(item, Mapping) or item.get("type") != "web_search_call":
            continue
        action = item.get("action", {})
        if not isinstance(action, Mapping):
            continue
        for source in action.get("sources", []):
            if not isinstance(source, Mapping) or not source.get("url"):
                continue
            try:
                urls.add(_normalize_url(str(source["url"])))
            except SourceDiscoveryError:
                continue
    return urls


def _normalize_url(url: str) -> str:
    """照合用にフラグメントだけを除去し、HTTP(S) URLを検証する。"""
    normalized, _ = urldefrag(url.strip())
    parsed = urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise SourceDiscoveryError(f"invalid discovered URL: {url}")
    if parsed.username or parsed.password:
        raise SourceDiscoveryError("discovered URL must not include credentials")
    return normalized


def _normalize_domains(domains: list[str]) -> list[str]:
    """Web検索へ渡す許可ドメインを正規化・重複除去する。"""
    try:
        normalized = list(dict.fromkeys(normalize_domain(domain) for domain in domains if domain.strip()))
    except SourceFetchError as exc:
        raise SourceDiscoveryError(str(exc)) from exc
    if len(normalized) > MAX_ALLOWED_DOMAINS:
        raise SourceDiscoveryError(f"allowed domains must not exceed {MAX_ALLOWED_DOMAINS}")
    return normalized
