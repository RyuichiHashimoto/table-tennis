"""設定画面から、未取得の参照サイト1件のデータを読み込む。

取得には時間がかかるため、受付だけを行い、取得は別スレッドで続ける。
実行中の記録はプロセス内に持つ（backend は1プロセスで動かす前提）。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from logging import getLogger
import os
import threading
from typing import Any

from jobs.schedule.service import ScheduleImportBusyError, run_schedule_import
from jobs.schedule.store import schedule_job_lock
from table_tennis_backend.schedule.store import cancel_source_fetch, reserve_source_fetch

logger = getLogger(__name__)

DEFAULT_URL_COOLDOWN_SEC = 60 * 60
DEFAULT_FETCH_INTERVAL_SEC = 60

_state_lock = threading.Lock()
_running_source_id: int | None = None


def is_fetching(source_id: int) -> bool:
    """この参照サイトを画面からの操作で取得中なら True。"""
    return _running_source_id == source_id


def start_source_fetch(source_id: int) -> dict[str, Any] | None:
    """未取得の参照サイトの取得を受け付け、裏側で始める。参照サイトが無ければ None。

    受け付けられないときは ScheduleImportBusyError / SourceNotFetchableError / FetchRateLimitedError。
    """
    _acquire_slot(source_id)
    try:
        # 定期実行などのジョブが動いていないことを確かめてから受け付ける
        with schedule_job_lock() as acquired:
            if not acquired:
                raise ScheduleImportBusyError("another schedule import is already running")
            source = reserve_source_fetch(
                source_id,
                now=datetime.now(timezone.utc),
                url_cooldown=_configured_seconds("SCHEDULE_FETCH_URL_COOLDOWN_SEC", DEFAULT_URL_COOLDOWN_SEC),
                interval=_configured_seconds("SCHEDULE_FETCH_INTERVAL_SEC", DEFAULT_FETCH_INTERVAL_SEC),
            )
        if source is None:
            _release_slot()
            return None
        threading.Thread(target=_run_fetch, args=(source["url"],), name="schedule-source-fetch", daemon=True).start()
        return source
    except BaseException:
        _release_slot()
        raise


def _run_fetch(url: str) -> None:
    """1件を取得する。取得の成否は、収集処理が参照サイトに記録する。"""
    try:
        run_schedule_import([url], mode="url")
    except ScheduleImportBusyError:
        # 受付の直後に定期実行が始まった場合。何も取得していないので、受付を取り消す
        logger.warning("schedule fetch was skipped because another import is running: %s", url)
        try:
            cancel_source_fetch(url)
        except Exception:
            logger.exception("failed to cancel schedule fetch request: %s", url)
    except Exception:
        logger.exception("schedule fetch failed: %s", url)
    finally:
        _release_slot()


def _acquire_slot(source_id: int) -> None:
    global _running_source_id
    with _state_lock:
        if _running_source_id is not None:
            raise ScheduleImportBusyError("another schedule import is already running")
        _running_source_id = source_id


def _release_slot() -> None:
    global _running_source_id
    with _state_lock:
        _running_source_id = None


def _configured_seconds(name: str, default: int) -> timedelta:
    """環境変数から間隔（秒）を読む。未設定なら既定値。"""
    raw = os.getenv(name, "").strip()
    seconds = int(raw) if raw else default
    if seconds < 0:
        raise ValueError(f"{name} must not be negative")
    return timedelta(seconds=seconds)
