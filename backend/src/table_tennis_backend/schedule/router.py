from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from jobs.schedule.approved_sources import sources_locked
from jobs.schedule.service import ScheduleImportBusyError
from table_tennis_backend.schedule.fetcher import is_fetching, start_source_fetch
from table_tennis_backend.schedule.schemas import (
    ScheduleSourceCreateRequest,
    ScheduleSourceUpdateRequest,
    ScheduleVisibilityUpdateRequest,
)
from table_tennis_backend.schedule.store import (
    DuplicateSourceUrlError,
    FetchRateLimitedError,
    SourceNotFetchableError,
    create_schedule_source,
    delete_schedule_source,
    fetch_schedule_sources,
    fetch_scheduled_matches,
    set_schedule_hidden,
    update_schedule_source,
)

router = APIRouter(prefix="/schedule", tags=["schedule"])


def ensure_sources_editable() -> None:
    """公開用では収集元を固定しているため、参照サイトの変更を 403 で断る。"""
    if sources_locked():
        raise HTTPException(status_code=403, detail="schedule sources are locked")


@router.get("")
def list_schedule(hidden: bool = False) -> list[dict[str, Any]]:
    """大会日程を返す。hidden=true なら、非表示にした大会だけを返す。"""
    return fetch_scheduled_matches(hidden=hidden)


@router.patch("/{schedule_id}")
def update_schedule_visibility_api(schedule_id: int, req: ScheduleVisibilityUpdateRequest) -> dict[str, Any]:
    """大会を非表示にする、または表示に戻す。"""
    updated = set_schedule_hidden(schedule_id, req.hidden)
    if updated is None:
        raise HTTPException(status_code=404, detail="schedule not found")
    return updated


@router.get("/sources")
def list_schedule_sources() -> list[dict[str, Any]]:
    """参照サイト（大会日程の収集元）の一覧を返す。"""
    return [_with_fetching(source) for source in fetch_schedule_sources()]


@router.post("/sources", status_code=201, dependencies=[Depends(ensure_sources_editable)])
def create_schedule_source_api(req: ScheduleSourceCreateRequest) -> dict[str, Any]:
    """参照サイトを登録する。同じ URL があれば 400。"""
    try:
        return _with_fetching(create_schedule_source(req.model_dump()))
    except DuplicateSourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/sources/{source_id}", dependencies=[Depends(ensure_sources_editable)])
def update_schedule_source_api(source_id: int, req: ScheduleSourceUpdateRequest) -> dict[str, Any]:
    """参照サイトを更新する。送られた項目だけを変える。"""
    values = {key: value for key, value in req.model_dump(exclude_unset=True).items() if value is not None}
    try:
        updated = update_schedule_source(source_id, values)
    except DuplicateSourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="schedule source not found")
    return _with_fetching(updated)


@router.post("/sources/{source_id}/fetch", status_code=202)
def fetch_schedule_source_api(source_id: int) -> dict[str, Any]:
    """未取得の参照サイト1件の取得を受け付ける。取得は裏側で続き、結果は一覧で確認する。

    取得済み・無効・別の収集の実行中なら 409、前回の受付から間隔が空いていなければ 429。
    """
    try:
        source = start_source_fetch(source_id)
    except SourceNotFetchableError as exc:
        raise HTTPException(status_code=409, detail={"code": exc.code}) from exc
    except ScheduleImportBusyError as exc:
        raise HTTPException(status_code=409, detail={"code": "busy"}) from exc
    except FetchRateLimitedError as exc:
        raise HTTPException(
            status_code=429,
            detail={"code": "rate_limited", "retry_after_sec": exc.retry_after_sec},
            headers={"Retry-After": str(exc.retry_after_sec)},
        ) from exc
    if source is None:
        raise HTTPException(status_code=404, detail="schedule source not found")
    return {**source, "fetching": True}


@router.delete("/sources/{source_id}", dependencies=[Depends(ensure_sources_editable)])
def delete_schedule_source_api(source_id: int) -> dict[str, Any]:
    """参照サイトを削除する。"""
    if not delete_schedule_source(source_id):
        raise HTTPException(status_code=404, detail="schedule source not found")
    return {"ok": True}


def _with_fetching(source: dict[str, Any]) -> dict[str, Any]:
    """画面からの操作で取得中かどうかを加える。"""
    return {**source, "fetching": is_fetching(source["id"])}
