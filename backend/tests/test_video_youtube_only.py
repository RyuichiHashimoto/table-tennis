from __future__ import annotations

import unittest
from unittest.mock import patch

from fastapi import HTTPException

from table_tennis_backend.video.router import video_info
from table_tennis_backend.video.schemas import VideoInfoRequest
from table_tennis_backend.video.video_analysis import download_video, fetch_video_info
from table_tennis_backend.video.youtube import UnsupportedVideoUrlError, youtube_watch_url

VIDEO_ID = "dQw4w9WgXcQ"
WATCH_URL = f"https://www.youtube.com/watch?v={VIDEO_ID}"
REJECTED_URLS = (
    "https://example.com/video.mp4",
    f"https://example.com/watch?v={VIDEO_ID}",
    f"https://youtube.com.example.com/watch?v={VIDEO_ID}",
    f"https://youtube.com@example.com/watch?v={VIDEO_ID}",
    "https://www.youtube.com/redirect?q=https://example.com/",
    "https://www.youtube.com/playlist?list=PL123",
    "http://127.0.0.1:8000/status",
    "file:///etc/passwd",
    "--exec=id",
    "http://[broken",
    "",
)


class YoutubeOnlyTest(unittest.TestCase):
    def test_accepts_youtube_video_urls(self) -> None:
        for url in (
            f"{WATCH_URL}&list=PL123&t=10s",
            f"https://youtu.be/{VIDEO_ID}?si=abc",
            f"https://m.youtube.com/watch?v={VIDEO_ID}",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/live/{VIDEO_ID}",
            f" https://www.youtube.com/embed/{VIDEO_ID} ",
        ):
            with self.subTest(url=url):
                self.assertEqual(WATCH_URL, youtube_watch_url(url))

    @patch("table_tennis_backend.video.video_analysis.subprocess.run")
    def test_does_not_access_other_urls(self, run) -> None:
        for url in REJECTED_URLS:
            with self.subTest(url=url):
                with self.assertRaises(UnsupportedVideoUrlError):
                    fetch_video_info(url)
                with self.assertRaises(UnsupportedVideoUrlError):
                    download_video(url, "/nonexistent")
        run.assert_not_called()

    @patch("table_tennis_backend.video.video_analysis.subprocess.run")
    def test_passes_rebuilt_url_to_yt_dlp(self, run) -> None:
        run.return_value.stdout = "{}"
        fetch_video_info(f"https://youtu.be/{VIDEO_ID}")
        self.assertEqual(WATCH_URL, run.call_args.args[0][-1])

    @patch("table_tennis_backend.video.video_analysis.subprocess.run")
    def test_api_returns_400_for_other_sites(self, run) -> None:
        with self.assertRaises(HTTPException) as raised:
            video_info(VideoInfoRequest(url="https://example.com/video.mp4"))
        self.assertEqual(400, raised.exception.status_code)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
