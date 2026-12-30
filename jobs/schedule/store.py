"""大会日程ジョブから既存PostgreSQLストアを利用する。"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import hashlib
from typing import Iterator

from pydantic import ValidationError
from sqlalchemy import text

from table_tennis_backend.common.postgresqldb import get_engine
from table_tennis_backend.schedule.store import (
    fetch_enabled_source_urls,
    fetch_pending_venues,
    fetch_source_page,
    fetch_stored_schedules,
    hide_scheduled_matches,
    record_schedule_source_result,
    save_source_page,
    save_venue_location,
    upsert_scheduled_matches,
)

from jobs.schedule.schemas import (
    PendingVenue,
    ScheduleRecord,
    SourceImportResult,
    SourcePageCache,
    StoredSchedule,
    VenueLocation,
)


LOCK_NAME = "table-tennis:schedule-import"


@contextmanager
def schedule_job_lock() -> Iterator[bool]:
    """PostgreSQLのロックでジョブの重複実行を防止する。"""
    digest = hashlib.sha256(LOCK_NAME.encode("utf-8")).digest()[:8]
    lock_id = int.from_bytes(digest, byteorder="big", signed=True)
    with get_engine().connect() as connection:
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": lock_id},
            ).scalar()
        )
        try:
            yield acquired
        finally:
            if acquired:
                connection.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": lock_id})


def load_stored_schedules(provider_url: str) -> list[StoredSchedule]:
    """収集元の登録済みの大会を読む。"""
    return [StoredSchedule.model_validate(row) for row in fetch_stored_schedules(provider_url)]


def hide_schedules(provider_url: str, external_ids: list[str]) -> int:
    """登録済みの行を非表示にする。画面で設定済みの行は変えない。"""
    return hide_scheduled_matches(provider_url, external_ids)


def save_schedule_records(provider_url: str, records: list[ScheduleRecord]) -> int:
    """正規化済み日程を既存テーブルへupsertする。"""
    return upsert_scheduled_matches(provider_url, [record.to_store_dict() for record in records])


def load_source_page_cache(url: str) -> SourcePageCache | None:
    """収集元ページの前回の本文ハッシュと抽出結果を読む。無ければ None。

    項目が今と違う古い記録も None とし、抽出し直す。
    """
    row = fetch_source_page(url)
    if row is None:
        return None
    try:
        return SourcePageCache.model_validate(row)
    except ValidationError:
        return None


def save_source_page_cache(cache: SourcePageCache) -> None:
    """収集元ページの本文ハッシュと抽出結果を記録する。"""
    save_source_page(
        cache.url,
        content_hash=cache.content_hash,
        extractor_version=cache.extractor_version,
        extracted_events=[event.model_dump(mode="json") for event in cache.extracted_events],
        fetched_at=cache.last_fetched_at,
        extracted_at=cache.last_extracted_at,
    )


def load_pending_venues(provider_urls: list[str], *, unknown_before: datetime, limit: int) -> list[PendingVenue]:
    """所在地をまだ調べていない会場と、不明のまま日が経った会場を読む。"""
    rows = fetch_pending_venues(provider_urls, unknown_before=unknown_before, limit=limit)
    return [PendingVenue.model_validate(row) for row in rows]


def save_venue(venue: PendingVenue, location: VenueLocation, looked_up_at: datetime) -> None:
    """調べた所在地を記録する。"""
    save_venue_location(
        venue.provider_url,
        venue.venue,
        venue.known_prefecture,
        **location.model_dump(),
        looked_up_at=looked_up_at,
    )


def load_enabled_source_urls() -> list[str]:
    """設定画面で登録した参照サイトのうち、有効なものの URL を返す。"""
    return fetch_enabled_source_urls()


def record_source_result(result: SourceImportResult, fetched_at: datetime) -> None:
    """収集元ごとの結果（最終取得日時・取得状態）を参照サイトに記録する。"""
    record_schedule_source_result(
        result.source_url,
        fetched_at=fetched_at,
        error=result.error,
        imported=result.imported,
    )
