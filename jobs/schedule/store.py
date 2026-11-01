"""大会日程ジョブから既存PostgreSQLストアを利用する。"""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
from typing import Iterator

from sqlalchemy import text

from table_tennis_backend.common.postgresqldb import get_engine
from table_tennis_backend.schedule.store import upsert_scheduled_matches

from jobs.schedule.schemas import ScheduleRecord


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


def save_schedule_records(provider_url: str, records: list[ScheduleRecord]) -> int:
    """正規化済み日程を既存テーブルへupsertする。"""
    return upsert_scheduled_matches(provider_url, [record.to_store_dict() for record in records])
