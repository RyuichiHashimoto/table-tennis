"""YouTube の再生リストのタイトル・サムネイル・日付・動画の一覧を取得する。"""

import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime
from http import HTTPStatus
from logging import getLogger
from typing import Any
from zoneinfo import ZoneInfo

logger = getLogger(__name__)

# YouTube が公開している埋め込み情報の取得先。API キーが要らず、限定公開の再生リストも URL が分かれば取得できる
OEMBED_URL = "https://www.youtube.com/oembed"
TIMEOUT_SEC = 10
YT_DLP_TIMEOUT_SEC = 30
# 見られない動画には、タイトルの代わりにこの文字が入る
UNAVAILABLE_VIDEO_TITLES = frozenset({"[Private video]", "[Deleted video]"})
DISPLAY_TIMEZONE = ZoneInfo("Asia/Tokyo")
# 非公開・削除済み・ID の誤りのときに返る
UNAVAILABLE_STATUSES = frozenset(
    {HTTPStatus.BAD_REQUEST, HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN, HTTPStatus.NOT_FOUND}
)


class PlaylistUnavailableError(ValueError):
    """再生リストが非公開か、存在しない。"""


class PlaylistInfoFetchError(RuntimeError):
    """通信の失敗などで、再生リストの情報を取得できなかった。"""


@dataclass(frozen=True)
class PlaylistInfo:
    title: str
    thumbnail_url: str | None


def fetch_playlist_info(playlist_url: str) -> PlaylistInfo:
    """タイトルとサムネイルを返す。playlist_url は youtube_playlist_url で検査済みのものを渡す。"""
    query = urllib.parse.urlencode({"url": playlist_url, "format": "json"})
    try:
        with urllib.request.urlopen(f"{OEMBED_URL}?{query}", timeout=TIMEOUT_SEC) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code in UNAVAILABLE_STATUSES:
            raise PlaylistUnavailableError("playlist is not available") from exc
        raise PlaylistInfoFetchError("failed to fetch playlist info") from exc
    except (OSError, ValueError) as exc:
        raise PlaylistInfoFetchError("failed to fetch playlist info") from exc
    title = str(body.get("title") or "").strip()
    if not title:
        raise PlaylistInfoFetchError("failed to fetch playlist info")
    return PlaylistInfo(title=title, thumbnail_url=body.get("thumbnail_url") or None)


def fetch_first_video_date(playlist_url: str) -> date | None:
    """再生リストの最初の動画の公開日を、日本時間で返す。

    再生リストの作成日は API キーなしでは取得できないため、その代わりに使う。
    日付が無くても一覧には出せるので、取得できなければログに残して None を返す。
    """
    command = [
        "yt-dlp", "--no-warnings", "--skip-download", "--ignore-no-formats-error",
        "--playlist-items", "1", "--print", "timestamp", playlist_url,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=YT_DLP_TIMEOUT_SEC)
        return datetime.fromtimestamp(int(result.stdout.strip()), DISPLAY_TIMEZONE).date()
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        logger.warning("failed to fetch the first video date of a playlist: %s", exc)
        return None


def fetch_playlist_videos(playlist_url: str) -> list[dict[str, Any]]:
    """再生リストに入っている動画を、並び順どおりに返す。非公開や削除済みの動画は除く。"""
    command = ["yt-dlp", "--no-warnings", "--flat-playlist", "--dump-single-json", playlist_url]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=YT_DLP_TIMEOUT_SEC)
        entries = json.loads(result.stdout)["entries"]
        return [
            {
                "video_id": entry["id"],
                "title": entry["title"],
                "duration_sec": int(entry["duration"]) if entry.get("duration") else None,
            }
            for entry in entries
            if entry.get("title") and entry["title"] not in UNAVAILABLE_VIDEO_TITLES
        ]
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError) as exc:
        raise PlaylistInfoFetchError("failed to fetch playlist videos") from exc
