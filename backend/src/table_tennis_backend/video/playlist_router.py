"""動画ページに並べる再生リストの Web API ルートを定義する。"""

from collections.abc import Iterator
from contextlib import contextmanager
from logging import getLogger
from typing import Any

from fastapi import APIRouter, HTTPException

from table_tennis_backend.video.playlist_info import (
    PlaylistInfoFetchError,
    PlaylistUnavailableError,
    fetch_first_video_date,
    fetch_playlist_info,
    fetch_playlist_videos,
)
from table_tennis_backend.video.playlist_store import (
    DuplicatePlaylistError,
    create_playlist,
    delete_playlist,
    fetch_playlist_url,
    fetch_playlists,
    update_playlist,
    update_playlist_videos,
)
from table_tennis_backend.video.schemas import PlaylistSaveRequest
from table_tennis_backend.video.youtube import UnsupportedVideoUrlError, youtube_playlist_url

logger = getLogger(__name__)

router = APIRouter(prefix="/video-playlists", tags=["video-playlists"])


@router.get("")
def list_playlists_api() -> list[dict[str, Any]]:
    """再生リストの一覧を、開催日の新しい順に返す。"""
    return fetch_playlists()


@router.post("", status_code=201)
def create_playlist_api(req: PlaylistSaveRequest) -> dict[str, Any]:
    """再生リストを登録する。空の項目には YouTube の情報を使う。

    再生リスト以外の URL・登録済み・非公開は 400、YouTube の情報を取得できなければ 502。
    """
    with _http_errors():
        return create_playlist(**_playlist_values(req))


@router.put("/{playlist_id}")
def update_playlist_api(playlist_id: int, req: PlaylistSaveRequest) -> dict[str, Any]:
    """再生リストの登録内容を、送られた内容で置き換える。空の項目には YouTube の情報を使う。"""
    with _http_errors():
        updated = update_playlist(playlist_id, **_playlist_values(req))
    if updated is None:
        raise HTTPException(status_code=404, detail="playlist not found")
    return updated


@router.post("/{playlist_id}/refresh")
def refresh_playlist_api(playlist_id: int) -> dict[str, Any]:
    """動画の一覧を YouTube から取り直す。取得できなければ 502。"""
    url = fetch_playlist_url(playlist_id)
    if url is None:
        raise HTTPException(status_code=404, detail="playlist not found")
    with _http_errors():
        updated = update_playlist_videos(playlist_id, fetch_playlist_videos(url))
    if updated is None:
        raise HTTPException(status_code=404, detail="playlist not found")
    return updated


@router.delete("/{playlist_id}")
def delete_playlist_api(playlist_id: int) -> dict[str, bool]:
    """再生リストの登録を消す。"""
    if not delete_playlist(playlist_id):
        raise HTTPException(status_code=404, detail="playlist not found")
    return {"ok": True}


def _playlist_values(req: PlaylistSaveRequest) -> dict[str, Any]:
    """保存する値を作る。サムネイルと動画の一覧は、保存のたびに取り直す。"""
    url = youtube_playlist_url(req.url)
    info = fetch_playlist_info(url)
    return {
        "url": url,
        "title": req.title or info.title,
        "held_on": req.held_on or fetch_first_video_date(url),
        "thumbnail_url": info.thumbnail_url,
        "videos": _videos_or_none(url),
    }


def _videos_or_none(url: str) -> list[dict[str, Any]] | None:
    """動画の一覧を返す。あとから取り直せるので、取得できなくても登録は止めずに None を返す。"""
    try:
        return fetch_playlist_videos(url)
    except PlaylistInfoFetchError as exc:
        logger.warning("failed to fetch playlist videos: %s", exc.__cause__)
        return None


@contextmanager
def _http_errors() -> Iterator[None]:
    """登録と更新で起きる例外を、HTTP のエラーに置き換える。"""
    try:
        yield
    except (UnsupportedVideoUrlError, DuplicatePlaylistError, PlaylistUnavailableError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PlaylistInfoFetchError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
