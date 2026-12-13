"""大会日程機能の環境変数設定。"""

from __future__ import annotations

import os


def configured_source_urls(raw_value: str | None = None) -> list[str]:
    """カンマまたは改行区切りの収集元URLを読み取る。"""
    raw = raw_value if raw_value is not None else os.getenv("SCHEDULE_SOURCE_URLS", "")
    normalized = raw.replace("\n", ",")
    return list(dict.fromkeys(value.strip() for value in normalized.split(",") if value.strip()))
