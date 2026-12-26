"""JSON形式の大会日程をLLMを使わずに正規化する。"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from jobs.schedule.schemas import ExtractedEvent, SourceDocument


def parse_json_schedule(document: SourceDocument) -> list[ExtractedEvent]:
    """一般的なキー名を持つJSON日程を抽出モデルへ変換する。"""
    payload = json.loads(document.text)
    rows = payload if isinstance(payload, list) else payload.get("events", payload.get("matches", []))
    if not isinstance(rows, list):
        raise ValueError("JSON source must contain an events or matches array")
    return [_normalize(row, document.source_url, index) for index, row in enumerate(rows) if isinstance(row, dict)]


def _normalize(row: dict[str, Any], source_url: str, index: int) -> ExtractedEvent:
    starts_at_value = _first(row, "starts_at", "start_at", "startTime", "date", "scheduled_at")
    title = _first(row, "title", "name", "event_name", "tournament")
    if not starts_at_value or not title:
        raise ValueError(f"event {index + 1}: title and starts_at are required")

    starts_at = datetime.fromisoformat(str(starts_at_value).replace("Z", "+00:00"))
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=ZoneInfo("Asia/Tokyo"))
    deadline_value = _first(row, "entry_deadline", "application_deadline", "deadline")
    return ExtractedEvent(
        external_id=str(_first(row, "id", "external_id", "uuid")) if _first(row, "id", "external_id", "uuid") else None,
        title=str(title),
        kind="tournament",
        starts_at=starts_at,
        entry_deadline=_parse_date(deadline_value) if deadline_value else None,
        venue=str(_first(row, "venue", "location", "place") or ""),
        competition=str(_first(row, "competition", "league", "category") or ""),
        detail_url=str(_first(row, "url", "source_url", "link") or source_url),
        status="scheduled",
        evidence="JSON source record",
        confidence=1.0,
    )


def _parse_date(value: Any) -> date:
    """日付または日時の文字列から、日本時間の日付を取り出す。"""
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed.astimezone(ZoneInfo("Asia/Tokyo")).date() if parsed.tzinfo else parsed.date()


def _first(row: dict[str, Any], *keys: str) -> Any:
    return next((row[key] for key in keys if row.get(key) not in (None, "")), None)
