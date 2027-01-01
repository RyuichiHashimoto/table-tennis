"""動画1本ごとの作業フォルダ。ファイルの置き場所と読み書きをまとめる。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from typing import Any

from stroke_analysis.common.errors import StrokeAnalysisError


class WorkDir:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.video = self.path / "video.mp4"
        self.video_info = self.path / "video.json"
        self.sounds = self.path / "sounds.npz"
        self.detections = self.path / "detections.npz"
        self.pose = self.path / "pose.npz"
        self.settings = self.path / "settings.json"
        self.candidates = self.path / "candidates.csv"
        self.frames = self.path / "frames"
        self.pages = self.path / "pages"
        self.ranges = self.path / "ranges.json"
        self.choices = self.path / "choices.json"

    def players(self, time_sec: float, suffix: str) -> Path:
        return self.path / f"players_{time_sec:.3f}{suffix}"

    def stroke_dir(self, stroke: str) -> Path:
        return self.path / stroke

    def require(self, path: Path, command: str) -> Path:
        """前の工程の結果が無ければ、先に実行するコマンドを伝える。"""
        if not path.exists():
            raise StrokeAnalysisError(f"{path} がありません。先に `stroke {command}` を実行してください")
        return path


@contextmanager
def replace_when_done(path: Path) -> Iterator[Path]:
    """途中で止まっても壊れたファイルを残さないよう、書き終えてから置き換える。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f"{path.stem}.partial{path.suffix}")
    try:
        yield partial
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def write_json(path: Path, data: Any) -> None:
    with replace_when_done(path) as partial:
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def file_digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
