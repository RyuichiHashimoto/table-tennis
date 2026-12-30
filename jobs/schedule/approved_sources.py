"""公開用で収集してよいサイトの一覧（approved_sources.json）を扱う。

一覧は開発用 PC の `make release` が開発用 DB から作り、公開用イメージに含める。
公開用（SCHEDULE_SOURCES_LOCKED=true）では DB の URL を信用せず、この一覧だけを収集する。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError, field_validator

APPROVED_SOURCES_PATH = Path(__file__).with_name("approved_sources.json")
LOCK_VARIABLE = "SCHEDULE_SOURCES_LOCKED"


class ApprovedSourcesError(RuntimeError):
    """一覧を読めない、または一覧に無いサイトを収集しようとした。"""


class ApprovedSource(BaseModel):
    """収集してよいサイト1件。"""

    model_config = ConfigDict(extra="forbid")

    name: str
    url: str
    region: str = ""

    @field_validator("url")
    @classmethod
    def _validate_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("url must be an http(s) URL")
        return value


_SOURCES = TypeAdapter(list[ApprovedSource])


def sources_locked() -> bool:
    """収集元を一覧に固定しているなら True。書き間違いで固定が外れないよう、不明な値はエラーにする。"""
    value = os.getenv(LOCK_VARIABLE, "").strip().lower()
    if value in {"", "false"}:
        return False
    if value == "true":
        return True
    raise ApprovedSourcesError(f"{LOCK_VARIABLE} must be true or false")


def load_approved_sources(path: Path = APPROVED_SOURCES_PATH) -> list[ApprovedSource]:
    """一覧を読む。無い・壊れている・空・URL が重複しているときは ApprovedSourcesError。"""
    try:
        return _parse(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError, ValueError) as exc:
        raise ApprovedSourcesError(f"failed to load approved schedule sources: {exc}") from exc


def dump_approved_sources(rows: list[dict[str, Any]]) -> str:
    """参照サイトのうち有効なものを、一覧ファイルの書式にする。差分を見やすくするため URL 順に並べる。"""
    sources = [
        {"name": row["name"], "url": row["url"], "region": row["region"]}
        for row in sorted(rows, key=lambda row: row["url"])
        if row["enabled"]
    ]
    text = json.dumps(sources, ensure_ascii=False, indent=2) + "\n"
    try:
        _parse(text)
    except ValueError as exc:
        raise ApprovedSourcesError(f"schedule sources cannot be approved: {exc}") from exc
    return text


def approved_urls(requested: list[str] | None, sources: list[ApprovedSource]) -> list[str]:
    """収集する URL を決める。指定が無ければ一覧のすべて。一覧に無い URL があれば ApprovedSourcesError。"""
    urls = [source.url for source in sources]
    if requested is None:
        return urls
    rejected = [url for url in requested if url not in urls]
    if rejected:
        raise ApprovedSourcesError(f"schedule source is not approved: {', '.join(rejected)}")
    return requested


def approved_domains(sources: list[ApprovedSource]) -> list[str]:
    """一覧にあるサイトのドメイン。リダイレクト先などの制限に使う。

    池田市卓球協会のように www の有無が混ざるサイトがあるため、先頭の www. を除いて同じサイトとみなす。
    """
    return list(dict.fromkeys((urlparse(source.url).hostname or "").removeprefix("www.") for source in sources))


def _parse(text: str) -> list[ApprovedSource]:
    sources = _SOURCES.validate_json(text)
    if not sources:
        raise ValueError("no enabled schedule sources")
    if len({source.url for source in sources}) != len(sources):
        raise ValueError("duplicate schedule source URL")
    return sources
