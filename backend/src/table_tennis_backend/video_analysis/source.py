"""入力URLを解析対象のローカル動画へ解決する。"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlparse

from table_tennis_backend.match.models import fetch_match_input_state
from table_tennis_backend.video.store import (
    fetch_downloaded_video_by_source_url,
    init_video_store,
    upsert_downloaded_video,
)
from table_tennis_backend.video.video_analysis import download_video, fetch_video_info, get_video_duration_sec
from table_tennis_backend.video_analysis.schemas import SourceVideo


MATCH_PATH = re.compile(r"^/match/([0-9a-fA-F-]{36})(?:/edit)?/?$")


class VideoSourceError(RuntimeError):
    """入力元を動画へ解決できなかったことを表す。"""


def prepare_source(requested_url: str, out_dir: str) -> SourceVideo:
    requested = requested_url.strip()
    if not requested:
        raise VideoSourceError("source URL is required")
    local = Path(requested)
    if local.is_file():
        path = str(local.resolve())
        return SourceVideo(
            requested_url=requested,
            resolved_url=local.resolve().as_uri(),
            local_path=path,
            duration_sec=get_video_duration_sec(path),
        )

    resolved_url, match_uuid = resolve_source_url(requested)
    init_video_store()
    existing = fetch_downloaded_video_by_source_url(resolved_url)
    if not existing.empty:
        candidate = str(existing.iloc[0].get("local_path") or "")
        if candidate and Path(candidate).is_file():
            return SourceVideo(
                requested_url=requested,
                resolved_url=resolved_url,
                match_uuid=match_uuid,
                local_path=candidate,
                duration_sec=get_video_duration_sec(candidate),
            )

    try:
        info = fetch_video_info(resolved_url)
        video_path = download_video(resolved_url, out_dir)
        duration = get_video_duration_sec(video_path)
    except Exception as exc:
        raise VideoSourceError(f"failed to download source video: {exc}") from exc
    upsert_downloaded_video(
        source_url=resolved_url,
        local_path=video_path,
        video_id=info.get("id"),
        title=info.get("title"),
        uploader=info.get("uploader"),
        duration=int(duration),
    )
    return SourceVideo(
        requested_url=requested,
        resolved_url=resolved_url,
        match_uuid=match_uuid,
        local_path=video_path,
        duration_sec=duration,
    )


def resolve_source_url(requested_url: str) -> tuple[str, str | None]:
    parsed = urlparse(requested_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise VideoSourceError("source must be an HTTP(S) URL or an existing local file")
    if parsed.username or parsed.password:
        raise VideoSourceError("source URL must not include credentials")
    match = MATCH_PATH.match(parsed.path)
    if not match:
        return requested_url, None
    match_uuid = match.group(1).lower()
    state = fetch_match_input_state(match_uuid)
    youtube_url = str((state or {}).get("youtubeUrl") or "").strip()
    if not youtube_url:
        raise VideoSourceError(f"match {match_uuid} does not have a YouTube URL")
    youtube = urlparse(youtube_url)
    if youtube.scheme not in {"http", "https"} or not youtube.hostname:
        raise VideoSourceError("match has an invalid YouTube URL")
    return youtube_url, match_uuid
