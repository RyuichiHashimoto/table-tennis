from typing import Any

from fastapi import APIRouter, HTTPException

from table_tennis_backend.schedule.schemas import ScheduleSourceCreateRequest, ScheduleSourceUpdateRequest
from table_tennis_backend.schedule.store import (
    DuplicateSourceUrlError,
    create_schedule_source,
    delete_schedule_source,
    fetch_schedule_sources,
    fetch_scheduled_matches,
    update_schedule_source,
)

router = APIRouter(prefix="/schedule", tags=["schedule"])


@router.get("")
def list_schedule() -> list[dict[str, Any]]:
    return fetch_scheduled_matches()


@router.get("/sources")
def list_schedule_sources() -> list[dict[str, Any]]:
    """参照サイト（大会日程の収集元）の一覧を返す。"""
    return fetch_schedule_sources()


@router.post("/sources", status_code=201)
def create_schedule_source_api(req: ScheduleSourceCreateRequest) -> dict[str, Any]:
    """参照サイトを登録する。同じ URL があれば 400。"""
    try:
        return create_schedule_source(req.model_dump())
    except DuplicateSourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.patch("/sources/{source_id}")
def update_schedule_source_api(source_id: int, req: ScheduleSourceUpdateRequest) -> dict[str, Any]:
    """参照サイトを更新する。送られた項目だけを変える。"""
    values = {key: value for key, value in req.model_dump(exclude_unset=True).items() if value is not None}
    try:
        updated = update_schedule_source(source_id, values)
    except DuplicateSourceUrlError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if updated is None:
        raise HTTPException(status_code=404, detail="schedule source not found")
    return updated


@router.delete("/sources/{source_id}")
def delete_schedule_source_api(source_id: int) -> dict[str, Any]:
    """参照サイトを削除する。"""
    if not delete_schedule_source(source_id):
        raise HTTPException(status_code=404, detail="schedule source not found")
    return {"ok": True}
