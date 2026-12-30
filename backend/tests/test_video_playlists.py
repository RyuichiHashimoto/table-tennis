from __future__ import annotations

import io
import json
import subprocess
import unittest
import urllib.error
from datetime import date
from unittest.mock import Mock, patch

from fastapi import HTTPException

from table_tennis_backend.video.playlist_info import (
    PlaylistInfo,
    PlaylistInfoFetchError,
    fetch_first_video_date,
    fetch_playlist_videos,
)
from table_tennis_backend.video.playlist_router import (
    create_playlist_api,
    delete_playlist_api,
    refresh_playlist_api,
    update_playlist_api,
)
from table_tennis_backend.video.playlist_store import DuplicatePlaylistError
from table_tennis_backend.video.schemas import PlaylistSaveRequest
from table_tennis_backend.video.youtube import UnsupportedVideoUrlError, youtube_playlist_url

PLAYLIST_ID = "PLabcdefghij0123456789_-ABCDEFGHIJ"
PLAYLIST_URL = f"https://www.youtube.com/playlist?list={PLAYLIST_ID}"
ROUTER = "table_tennis_backend.video.playlist_router"


class PlaylistUrlTest(unittest.TestCase):
    def test_accepts_playlist_urls(self) -> None:
        for url in (
            f" {PLAYLIST_URL}&si=abc ",
            f"https://m.youtube.com/playlist?list={PLAYLIST_ID}",
            f"https://www.youtube.com/watch?v=dQw4w9WgXcQ&list={PLAYLIST_ID}&index=2",
            f"https://youtu.be/dQw4w9WgXcQ?list={PLAYLIST_ID}",
        ):
            with self.subTest(url=url):
                self.assertEqual(PLAYLIST_URL, youtube_playlist_url(url))

    def test_rejects_other_urls(self) -> None:
        for url in (
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/playlist?list=WL",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ",
            f"https://example.com/playlist?list={PLAYLIST_ID}",
            f"https://youtube.com@example.com/playlist?list={PLAYLIST_ID}",
            f"javascript:alert(1)?list={PLAYLIST_ID}",
            "http://[broken",
            "",
        ):
            with self.subTest(url=url), self.assertRaises(UnsupportedVideoUrlError):
                youtube_playlist_url(url)


INFO = PlaylistInfo(title="県選手権", thumbnail_url="https://i.ytimg.com/vi/a/hqdefault.jpg")
VIDEOS = [{"video_id": "yZaBhJO0_s8", "title": "由谷 VS 田中 雅起 (個人)", "duration_sec": 1017}]


class PlaylistInfoTest(unittest.TestCase):
    @patch("table_tennis_backend.video.playlist_info.subprocess.run")
    def test_first_video_date_is_in_japan_time(self, run) -> None:
        # 2026-12-27 15:30 UTC は、日本では 12/28
        run.return_value.stdout = "1798385400\n"
        self.assertEqual(date(2026, 12, 28), fetch_first_video_date(PLAYLIST_URL))

    def test_first_video_date_is_none_on_failure(self) -> None:
        for effect in (
            subprocess.TimeoutExpired("yt-dlp", 1),
            subprocess.CalledProcessError(1, "yt-dlp"),
            FileNotFoundError(),
            [Mock(stdout="NA\n")],
        ):
            with (
                self.subTest(effect=effect),
                patch("table_tennis_backend.video.playlist_info.subprocess.run", side_effect=effect),
                self.assertLogs("table_tennis_backend.video.playlist_info", "WARNING"),
            ):
                self.assertIsNone(fetch_first_video_date(PLAYLIST_URL))

    @patch("table_tennis_backend.video.playlist_info.subprocess.run")
    def test_videos_exclude_unavailable_ones(self, run) -> None:
        run.return_value.stdout = json.dumps({"entries": [
            {"id": "yZaBhJO0_s8", "title": "由谷 VS 田中 雅起 (個人)", "duration": 1017.0},
            {"id": "aaaaaaaaaaa", "title": "[Private video]", "duration": None},
            {"id": "bbbbbbbbbbb", "title": "表彰式"},
        ]})
        self.assertEqual(
            [*VIDEOS, {"video_id": "bbbbbbbbbbb", "title": "表彰式", "duration_sec": None}],
            fetch_playlist_videos(PLAYLIST_URL),
        )

    def test_videos_raise_on_failure(self) -> None:
        for effect in (subprocess.TimeoutExpired("yt-dlp", 1), [Mock(stdout="null")], [Mock(stdout="")]):
            with (
                self.subTest(effect=effect),
                patch("table_tennis_backend.video.playlist_info.subprocess.run", side_effect=effect),
                self.assertRaises(PlaylistInfoFetchError),
            ):
                fetch_playlist_videos(PLAYLIST_URL)


class PlaylistApiTest(unittest.TestCase):
    def test_entered_values_take_priority(self) -> None:
        with (
            patch(f"{ROUTER}.fetch_playlist_info", return_value=INFO),
            patch(f"{ROUTER}.fetch_first_video_date") as first_date,
            patch(f"{ROUTER}.fetch_playlist_videos", return_value=VIDEOS),
            patch(f"{ROUTER}.create_playlist") as create,
        ):
            create_playlist_api(
                PlaylistSaveRequest(url=f"{PLAYLIST_URL}&si=abc", title=" 市民大会 ", held_on=date(2026, 11, 23))
            )
        first_date.assert_not_called()
        create.assert_called_once_with(
            url=PLAYLIST_URL, title="市民大会", held_on=date(2026, 11, 23), thumbnail_url=INFO.thumbnail_url, videos=VIDEOS
        )

    def test_blank_values_use_youtube_info(self) -> None:
        body = json.dumps({"title": INFO.title, "thumbnail_url": INFO.thumbnail_url}).encode()
        with (
            patch("urllib.request.urlopen", return_value=io.BytesIO(body)),
            patch(f"{ROUTER}.fetch_first_video_date", return_value=date(2026, 12, 27)),
            patch(f"{ROUTER}.fetch_playlist_videos", return_value=VIDEOS),
            patch(f"{ROUTER}.create_playlist") as create,
        ):
            create_playlist_api(PlaylistSaveRequest(url=PLAYLIST_URL))
        create.assert_called_once_with(
            url=PLAYLIST_URL, title=INFO.title, held_on=date(2026, 12, 27), thumbnail_url=INFO.thumbnail_url, videos=VIDEOS
        )

    def test_playlist_is_saved_even_if_videos_cannot_be_fetched(self) -> None:
        with (
            patch(f"{ROUTER}.fetch_playlist_info", return_value=INFO),
            patch(f"{ROUTER}.fetch_first_video_date", return_value=None),
            patch(f"{ROUTER}.fetch_playlist_videos", side_effect=PlaylistInfoFetchError("x")),
            patch(f"{ROUTER}.create_playlist") as create,
            self.assertLogs(ROUTER, "WARNING"),
        ):
            create_playlist_api(PlaylistSaveRequest(url=PLAYLIST_URL))
        self.assertIsNone(create.call_args.kwargs["videos"])

    def test_failed_refresh_is_502_and_keeps_saved_videos(self) -> None:
        with (
            patch(f"{ROUTER}.fetch_playlist_url", return_value=PLAYLIST_URL),
            patch(f"{ROUTER}.fetch_playlist_videos", side_effect=PlaylistInfoFetchError("x")),
            patch(f"{ROUTER}.update_playlist_videos") as update,
            self.assertRaises(HTTPException) as raised,
        ):
            refresh_playlist_api(1)
        self.assertEqual(502, raised.exception.status_code)
        update.assert_not_called()

    def test_info_fetch_errors(self) -> None:
        for error, status in (
            (urllib.error.HTTPError("", 403, "", None, None), 400),
            (urllib.error.HTTPError("", 404, "", None, None), 400),
            (urllib.error.HTTPError("", 500, "", None, None), 502),
            (TimeoutError(), 502),
        ):
            with (
                self.subTest(error=error),
                patch("urllib.request.urlopen", side_effect=error),
                patch(f"{ROUTER}.create_playlist") as create,
                self.assertRaises(HTTPException) as raised,
            ):
                create_playlist_api(PlaylistSaveRequest(url=PLAYLIST_URL))
            self.assertEqual(status, raised.exception.status_code)
            create.assert_not_called()

    def test_duplicate_is_400(self) -> None:
        with (
            patch(f"{ROUTER}._playlist_values", return_value={}),
            patch(f"{ROUTER}.create_playlist", side_effect=DuplicatePlaylistError("playlist already exists")),
            self.assertRaises(HTTPException) as raised,
        ):
            create_playlist_api(PlaylistSaveRequest(url=PLAYLIST_URL))
        self.assertEqual(400, raised.exception.status_code)

    def test_missing_playlist_is_404(self) -> None:
        with (
            patch(f"{ROUTER}._playlist_values", return_value={}),
            patch(f"{ROUTER}.update_playlist", return_value=None),
            self.assertRaises(HTTPException) as updated,
        ):
            update_playlist_api(1, PlaylistSaveRequest(url=PLAYLIST_URL))
        with patch(f"{ROUTER}.delete_playlist", return_value=False), self.assertRaises(HTTPException) as deleted:
            delete_playlist_api(1)
        self.assertEqual([404, 404], [updated.exception.status_code, deleted.exception.status_code])


if __name__ == "__main__":
    unittest.main()
