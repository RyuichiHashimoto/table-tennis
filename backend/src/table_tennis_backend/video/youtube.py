"""動画の取得元を YouTube の動画だけに制限する。"""

from __future__ import annotations

import re
from urllib.parse import parse_qs, urlparse

SHORT_HOST = "youtu.be"
WATCH_HOSTS = frozenset({"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"})
# /shorts/{動画ID} のように、パスに動画 ID を書く形式
VIDEO_PATH_PREFIXES = frozenset({"shorts", "live", "embed"})
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


class UnsupportedVideoUrlError(ValueError):
    """YouTube の動画の URL ではない。"""


def youtube_watch_url(url: str) -> str:
    """YouTube の動画の URL を検査し、動画 ID から組み立て直した URL を返す。

    YouTube には外部サイトへ転送する URL もあるため、受け取った URL はそのまま使わない。
    """
    try:
        parsed = urlparse(url.strip())
    except ValueError as exc:
        raise UnsupportedVideoUrlError("only YouTube video URLs are supported") from exc
    video_id = ""
    if parsed.scheme in {"http", "https"}:
        segments = parsed.path.strip("/").split("/")
        if parsed.hostname == SHORT_HOST:
            video_id = segments[0]
        elif parsed.hostname in WATCH_HOSTS:
            if segments == ["watch"]:
                video_id = parse_qs(parsed.query).get("v", [""])[0]
            elif len(segments) > 1 and segments[0] in VIDEO_PATH_PREFIXES:
                video_id = segments[1]
    if not _VIDEO_ID.fullmatch(video_id):
        raise UnsupportedVideoUrlError("only YouTube video URLs are supported")
    return f"https://www.youtube.com/watch?v={video_id}"
