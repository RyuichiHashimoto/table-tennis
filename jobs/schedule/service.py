"""大会情報の取得・抽出・検証・保存を統括する。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import os
from typing import cast
from urllib.parse import urljoin, urlparse

from table_tennis_backend.schedule.config import configured_source_urls

from jobs.schedule.crawler import parse_json_schedule
from jobs.schedule.discoverer import discover_sources
from jobs.schedule.extractor import extract_schedule
from jobs.schedule.schemas import (
    ExtractedEvent,
    ImportMode,
    JobSummary,
    ScheduleRecord,
    SourceDocument,
    SourceImportResult,
)
from jobs.schedule.sources import fetch_source
from jobs.schedule.store import save_schedule_records, schedule_job_lock


DEFAULT_MIN_CONFIDENCE = 0.65
DEFAULT_PAST_GRACE_DAYS = 1
DEFAULT_FUTURE_HORIZON_DAYS = 550
DEFAULT_IMPORT_MODE: ImportMode = "url"


def configured_import_mode(raw_value: str | None = None) -> ImportMode:
    """実行モードを環境変数から読み取る。"""
    value = (raw_value if raw_value is not None else os.getenv("SCHEDULE_IMPORT_MODE", "")).strip().lower()
    if not value:
        return DEFAULT_IMPORT_MODE
    if value not in {"url", "agent"}:
        raise ValueError("SCHEDULE_IMPORT_MODE must be url or agent")
    return cast(ImportMode, value)


def configured_allowed_domains(raw_value: str | None = None) -> list[str]:
    """カンマまたは改行区切りの許可ドメインを読み取る。"""
    raw = raw_value if raw_value is not None else os.getenv("SCHEDULE_ALLOWED_DOMAINS", "")
    normalized = raw.replace("\n", ",")
    return list(dict.fromkeys(value.strip() for value in normalized.split(",") if value.strip()))


def run_schedule_import(
    source_urls: list[str] | None = None,
    *,
    mode: ImportMode | None = None,
    prompt: str | None = None,
    allowed_domains: list[str] | None = None,
) -> JobSummary:
    """URL指定またはエージェント方式で収集元を決めて処理する。"""
    started_at = datetime.now(timezone.utc)
    selected_mode = mode or configured_import_mode()
    if selected_mode not in {"url", "agent"}:
        raise ValueError("mode must be url or agent")
    domains = allowed_domains if allowed_domains is not None else configured_allowed_domains()

    if selected_mode == "url":
        urls = source_urls if source_urls is not None else configured_source_urls()
        if not urls:
            raise ValueError("SCHEDULE_SOURCE_URLS is not configured")
    else:
        if source_urls:
            raise ValueError("source_urls cannot be used in agent mode")
        search_prompt = prompt if prompt is not None else os.getenv("SCHEDULE_SEARCH_PROMPT", "")
        if not search_prompt.strip():
            raise ValueError("SCHEDULE_SEARCH_PROMPT is not configured")
        urls = []

    with schedule_job_lock() as acquired:
        if not acquired:
            raise RuntimeError("another schedule import is already running")
        if selected_mode == "agent":
            urls = [source.url for source in discover_sources(search_prompt, allowed_domains=domains)]
            if not urls:
                raise RuntimeError("agent mode did not discover any verifiable source URLs")
        results = [_import_source(url, allowed_domains=domains if selected_mode == "agent" else None) for url in urls]

    return JobSummary(started_at=started_at, finished_at=datetime.now(timezone.utc), results=results)


def _import_source(source_url: str, *, allowed_domains: list[str] | None = None) -> SourceImportResult:
    try:
        document = fetch_source(source_url, allowed_domains=allowed_domains)
        events = parse_json_schedule(document) if document.kind == "json" else extract_schedule(document)
        records, skipped = _normalize_events(document, events)
        imported = save_schedule_records(source_url, records) if records else 0
        return SourceImportResult(
            source_url=source_url,
            found=len(events),
            imported=imported,
            skipped=skipped,
        )
    except Exception as exc:
        return SourceImportResult(source_url=source_url, error=str(exc))


def _normalize_events(
    document: SourceDocument,
    events: list[ExtractedEvent],
    *,
    now: datetime | None = None,
) -> tuple[list[ScheduleRecord], int]:
    current = now or datetime.now(timezone.utc)
    earliest = current - timedelta(days=DEFAULT_PAST_GRACE_DAYS)
    latest = current + timedelta(days=DEFAULT_FUTURE_HORIZON_DAYS)
    records_by_id: dict[str, ScheduleRecord] = {}
    skipped = 0

    for event in events:
        if event.status != "scheduled" or event.starts_at < earliest or event.starts_at > latest:
            skipped += 1
            continue
        if event.confidence is not None and event.confidence < DEFAULT_MIN_CONFIDENCE:
            skipped += 1
            continue

        detail_url = _trusted_detail_url(document, event.detail_url)
        external_id = event.external_id or _stable_external_id(event, detail_url)
        records_by_id[external_id] = ScheduleRecord(
            external_id=external_id,
            title=event.title.strip(),
            starts_at=event.starts_at,
            venue=event.venue.strip(),
            competition=event.competition.strip(),
            source_url=detail_url,
        )
    return list(records_by_id.values()), skipped


def _trusted_detail_url(document: SourceDocument, detail_url: str | None) -> str:
    if not detail_url:
        return document.source_url
    resolved = urljoin(document.source_url, detail_url)
    parsed = urlparse(resolved)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return document.source_url
    if resolved != document.source_url and detail_url not in document.text and resolved not in document.text:
        return document.source_url
    return resolved


def _stable_external_id(event: ExtractedEvent, detail_url: str) -> str:
    identity = "|".join((detail_url, event.title.strip(), event.starts_at.date().isoformat(), event.venue.strip()))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
