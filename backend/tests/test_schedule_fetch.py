import threading
import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from unittest.mock import patch

from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from jobs.schedule.service import ScheduleImportBusyError
from table_tennis_backend.schedule import fetcher
from table_tennis_backend.schedule.router import fetch_schedule_source_api
from table_tennis_backend.schedule.store import (
    FetchRateLimitedError,
    ScheduleFetchRequest,
    ScheduleSource,
    SourceNotFetchableError,
    cancel_source_fetch,
    create_schedule_source,
    delete_schedule_source,
    reserve_source_fetch,
)

URL = "https://example.com/a"
OTHER_URL = "https://example.com/b"
URL_COOLDOWN = timedelta(hours=1)
INTERVAL = timedelta(minutes=1)
# SQLite はタイムゾーンを保存しないため、テストではタイムゾーンなしの時刻を使う
NOW = datetime(2026, 12, 30, 12, 0)


class ReserveSourceFetchTest(unittest.TestCase):
    """受付の制限のテスト。DB はメモリ上の SQLite を使う。"""

    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        for model in (ScheduleSource, ScheduleFetchRequest):
            model.__table__.create(self.engine)
        patcher = patch("table_tennis_backend.schedule.store.get_engine", return_value=self.engine)
        patcher.start()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(patcher.stop)

    def register(self, url: str = URL, **values) -> int:
        return create_schedule_source({"name": "協会", "url": url, **values})["id"]

    def reserve(self, source_id: int, now: datetime = NOW):
        return reserve_source_fetch(source_id, now=now, url_cooldown=URL_COOLDOWN, interval=INTERVAL)

    def test_accepts_unfetched_source(self) -> None:
        self.assertEqual(URL, self.reserve(self.register())["url"])

    def test_missing_source_returns_none(self) -> None:
        self.assertIsNone(self.reserve(999))

    def test_rejects_fetched_source(self) -> None:
        source_id = self.register()
        with Session(self.engine) as session:
            session.get(ScheduleSource, source_id).last_fetched_at = NOW
            session.commit()
        with self.assertRaises(SourceNotFetchableError) as caught:
            self.reserve(source_id)
        self.assertEqual("already_fetched", caught.exception.code)

    def test_rejects_disabled_source(self) -> None:
        with self.assertRaises(SourceNotFetchableError) as caught:
            self.reserve(self.register(enabled=False))
        self.assertEqual("disabled", caught.exception.code)

    def test_same_url_is_limited_even_after_reregistration(self) -> None:
        source_id = self.register()
        self.reserve(source_id)
        delete_schedule_source(source_id)
        source_id = self.register()
        with self.assertRaises(FetchRateLimitedError) as caught:
            self.reserve(source_id, NOW + timedelta(minutes=10))
        self.assertEqual(50 * 60, caught.exception.retry_after_sec)
        self.assertIsNotNone(self.reserve(source_id, NOW + URL_COOLDOWN))

    def test_other_url_is_limited_by_overall_interval(self) -> None:
        self.reserve(self.register())
        other_id = self.register(OTHER_URL)
        with self.assertRaises(FetchRateLimitedError) as caught:
            self.reserve(other_id, NOW + timedelta(seconds=20))
        self.assertEqual(40, caught.exception.retry_after_sec)
        self.assertIsNotNone(self.reserve(other_id, NOW + INTERVAL))

    def test_rejected_request_does_not_extend_the_wait(self) -> None:
        source_id = self.register()
        self.reserve(source_id)
        with self.assertRaises(FetchRateLimitedError):
            self.reserve(source_id, NOW + timedelta(minutes=59))
        self.assertIsNotNone(self.reserve(source_id, NOW + URL_COOLDOWN))

    def test_cancelled_request_can_be_retried(self) -> None:
        source_id = self.register()
        self.reserve(source_id)
        cancel_source_fetch(URL)
        self.assertIsNotNone(self.reserve(source_id))


class StartSourceFetchTest(unittest.TestCase):
    """受付と裏側の取得のテスト。DB と収集処理は使わない。"""

    def setUp(self) -> None:
        self.reserve = self.patch("reserve_source_fetch", return_value={"id": 1, "url": URL})
        self.cancel = self.patch("cancel_source_fetch")
        self.job_lock = self.patch("schedule_job_lock", side_effect=lambda: nullcontext(True))
        self.run_import = self.patch("run_schedule_import")

    def patch(self, name: str, **kwargs):
        patcher = patch.object(fetcher, name, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def wait_for_fetch(self) -> None:
        for thread in threading.enumerate():
            if thread.name == "schedule-source-fetch":
                thread.join(timeout=5)

    def test_fetches_only_the_requested_source(self) -> None:
        fetcher.start_source_fetch(1)
        self.wait_for_fetch()
        self.run_import.assert_called_once_with([URL], mode="url")
        self.assertFalse(fetcher.is_fetching(1))

    def test_accepts_only_one_request_at_a_time(self) -> None:
        finish = threading.Event()
        self.run_import.side_effect = lambda *args, **kwargs: finish.wait(timeout=5)
        fetcher.start_source_fetch(1)
        try:
            self.assertTrue(fetcher.is_fetching(1))
            for source_id in (1, 2):
                with self.assertRaises(ScheduleImportBusyError):
                    fetcher.start_source_fetch(source_id)
        finally:
            finish.set()
            self.wait_for_fetch()
        self.reserve.assert_called_once()

    def test_rejects_while_scheduled_job_is_running(self) -> None:
        self.job_lock.side_effect = lambda: nullcontext(False)
        with self.assertRaises(ScheduleImportBusyError):
            fetcher.start_source_fetch(1)
        self.reserve.assert_not_called()
        self.assertFalse(fetcher.is_fetching(1))

    def test_rejected_request_does_not_block_the_next_one(self) -> None:
        self.reserve.side_effect = FetchRateLimitedError(30)
        with self.assertRaises(FetchRateLimitedError):
            fetcher.start_source_fetch(1)
        self.assertFalse(fetcher.is_fetching(1))
        self.run_import.assert_not_called()

    def test_cancels_request_when_scheduled_job_starts_first(self) -> None:
        self.run_import.side_effect = ScheduleImportBusyError("busy")
        with self.assertLogs(fetcher.logger, "WARNING"):
            fetcher.start_source_fetch(1)
            self.wait_for_fetch()
        self.cancel.assert_called_once_with(URL)

    def test_failed_fetch_keeps_the_limit(self) -> None:
        self.run_import.side_effect = OSError("network")
        with self.assertLogs(fetcher.logger, "ERROR"):
            fetcher.start_source_fetch(1)
            self.wait_for_fetch()
        self.cancel.assert_not_called()
        self.assertFalse(fetcher.is_fetching(1))


class FetchApiTest(unittest.TestCase):
    def call(self, **kwargs):
        with patch("table_tennis_backend.schedule.router.start_source_fetch", **kwargs):
            return fetch_schedule_source_api(1)

    def test_returns_fetching_source(self) -> None:
        self.assertEqual({"id": 1, "fetching": True}, self.call(return_value={"id": 1}))

    def test_maps_rejections_to_status_codes(self) -> None:
        cases = [
            (SourceNotFetchableError("disabled"), 409, {"code": "disabled"}),
            (ScheduleImportBusyError("busy"), 409, {"code": "busy"}),
            (FetchRateLimitedError(40), 429, {"code": "rate_limited", "retry_after_sec": 40}),
        ]
        for error, status_code, detail in cases:
            with self.subTest(detail=detail), self.assertRaises(HTTPException) as caught:
                self.call(side_effect=error)
            self.assertEqual((status_code, detail), (caught.exception.status_code, caught.exception.detail))

    def test_missing_source_is_404(self) -> None:
        with self.assertRaises(HTTPException) as caught:
            self.call(return_value=None)
        self.assertEqual(404, caught.exception.status_code)


if __name__ == "__main__":
    unittest.main()
