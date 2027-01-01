"""動画の変換と読み書き。"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import asdict
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

import cv2
import numpy as np

from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import ProgressCallback, VideoInfo
from stroke_analysis.common.workdir import WorkDir, read_json, replace_when_done, write_json

SUPPORTED_SUFFIXES = {".mp4", ".mov"}
STANDARD_RATES = [
    Fraction(24000, 1001), Fraction(24), Fraction(25), Fraction(30000, 1001), Fraction(30),
    Fraction(50), Fraction(60000, 1001), Fraction(60),
]  # fmt: skip
MAX_DEFAULT_RATE = Fraction(60)  # スローモーション撮影の動画で処理が重くなりすぎないようにする
H264_ARGS = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]


def _run(command: list[str]) -> str:
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=True)
    except FileNotFoundError as exc:
        raise StrokeAnalysisError(f"{command[0]} が見つかりません。README の手順で ffmpeg を入れてください") from exc
    except subprocess.CalledProcessError as exc:
        raise StrokeAnalysisError(f"{command[0]} が失敗しました: {exc.stderr.strip()[-500:]}") from exc
    return result.stdout


def _probe(path: Path) -> dict:
    output = _run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height,avg_frame_rate,r_frame_rate,nb_frames:format=duration", "-of", "json", str(path)]
    )  # fmt: skip
    data = json.loads(output)
    if not data.get("streams"):
        raise StrokeAnalysisError(f"映像が入っていません: {path}")
    return {**data["streams"][0], "duration": data.get("format", {}).get("duration")}


def choose_rate(average: str) -> Fraction:
    """平均フレームレートに最も近い、一般的な固定フレームレートを選ぶ。"""
    try:
        rate = Fraction(average)
    except (ValueError, ZeroDivisionError):
        rate = Fraction(30)
    if rate <= 0:
        rate = Fraction(30)
    if rate >= MAX_DEFAULT_RATE:
        return MAX_DEFAULT_RATE
    nearest = min(STANDARD_RATES, key=lambda standard: abs(standard - rate))
    # 15fps など一般的な値から離れた動画は、元の値を使ってコマの水増しを避ける
    return nearest if abs(nearest - rate) / rate < Fraction(1, 20) else rate.limit_denominator(1001)


def convert_video(
    input_path: Path,
    work: WorkDir,
    fps: float | None = None,
    overwrite: bool = False,
    on_progress: ProgressCallback | None = None,
) -> VideoInfo:
    if not input_path.is_file():
        raise StrokeAnalysisError(f"動画がありません: {input_path}")
    if input_path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise StrokeAnalysisError(f"mp4 か mov を指定してください: {input_path}")
    if fps is not None and not 1 <= fps <= 240:
        raise StrokeAnalysisError("fps は 1〜240 で指定してください")

    source = _probe(input_path)
    rate = Fraction(fps).limit_denominator(1001) if fps else choose_rate(source["avg_frame_rate"])
    stat = input_path.stat()
    key = f"{input_path.name}|{stat.st_size}|{stat.st_mtime_ns}|{rate}"
    video_id = hashlib.sha256(key.encode()).hexdigest()[:16]

    if work.video_info.exists() and work.video.exists():
        existing = load_video_info(work)
        if existing.video_id == video_id:
            return existing
        if not overwrite:
            raise StrokeAnalysisError(
                f"{work.path} には別の動画か別の設定の結果があります。別の作業フォルダを指定するか、"
                "--overwrite を付けてください（骨格推定などはやり直しになります）"
            )

    total = max(1, round(float(source["duration"] or 0) * rate))
    # 回転は ffmpeg が自動で直す。画素が正方形でない動画は、角度がゆがまないように直す
    filters = f"scale=trunc(iw*sar/2)*2:trunc(ih/2)*2,setsar=1,fps={rate}"
    with replace_when_done(work.video) as partial, tempfile.TemporaryFile("w+") as errors:
        command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(input_path), "-map", "0:v:0", "-an", "-sn",
                   "-dn", "-map_metadata", "-1", "-vf", filters, *H264_ARGS, "-progress", "pipe:1", str(partial)]  # fmt: skip
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=errors, text=True) as process:
            for line in process.stdout:
                if on_progress and line.startswith("frame="):
                    on_progress(min(int(line.split("=")[1]), total), total)
        if process.returncode != 0:
            errors.seek(0)
            raise StrokeAnalysisError(f"動画を変換できませんでした: {errors.read().strip()[-500:]}")
        converted = _probe(partial)

    info = VideoInfo(
        video_id=video_id,
        source=input_path.name,
        fps=float(rate),
        frame_count=int(converted["nb_frames"]),
        width=int(converted["width"]),
        height=int(converted["height"]),
    )
    write_json(work.video_info, asdict(info))
    if on_progress:
        on_progress(total, total)
    return info


def load_video_info(work: WorkDir) -> VideoInfo:
    work.require(work.video_info, "prepare")
    work.require(work.video, "prepare")
    return VideoInfo(**read_json(work.video_info))


class FrameReader:
    """prepare で作った固定フレームレートの動画を、フレーム番号で読む。"""

    _SEEK_FRAMES = 300  # これより先へ進むときは、順に読むよりシークのほうが速い

    def __init__(self, path: Path) -> None:
        self._path = path
        self._open()

    def _open(self) -> None:
        self._capture = cv2.VideoCapture(str(self._path))
        if not self._capture.isOpened():
            raise StrokeAnalysisError(f"動画を開けません: {self._path}")
        self._next = 0

    def read_range(self, start: int, end: int) -> Iterator[tuple[int, np.ndarray]]:
        """[start, end) のフレームを順に返す。"""
        if start < self._next or start > self._next + self._SEEK_FRAMES:
            self._seek(start)
        while self._next < end:
            if not self._capture.grab():
                return
            index = self._next
            self._next += 1
            if index >= start:
                ok, frame = self._capture.retrieve()
                if not ok:
                    raise StrokeAnalysisError(f"{index} 番目のフレームを読めません: {self._path}")
                yield index, frame

    def _seek(self, index: int) -> None:
        self._capture.set(cv2.CAP_PROP_POS_FRAMES, index)
        if round(self._capture.get(cv2.CAP_PROP_POS_FRAMES)) == index:
            self._next = index
        else:  # 正しい位置に移れなければ、先頭から数え直す
            self.close()
            self._open()

    def close(self) -> None:
        self._capture.release()

    def __enter__(self) -> FrameReader:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


class VideoWriter:
    """OpenCV の画像を H.264 の動画に書き出す。speed を小さくするとスローになる。"""

    def __init__(self, path: Path, width: int, height: int, fps: float, speed: float) -> None:
        self._errors = tempfile.TemporaryFile("w+")
        command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24",
                   "-s", f"{width}x{height}", "-framerate", f"{fps * speed:.6f}", "-i", "pipe:0",
                   "-r", f"{fps:.6f}", *H264_ARGS, str(path)]  # fmt: skip
        try:
            self._process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=self._errors)
        except FileNotFoundError as exc:
            raise StrokeAnalysisError("ffmpeg が見つかりません。README の手順で入れてください") from exc

    def write(self, frame: np.ndarray) -> None:
        try:
            self._process.stdin.write(frame.tobytes())
        except BrokenPipeError:
            self._finish()

    def _finish(self) -> None:
        try:
            self._process.stdin.close()
        except BrokenPipeError:
            pass  # 失敗の理由は、下で ffmpeg の出力から伝える
        if self._process.wait() != 0:
            self._errors.seek(0)
            raise StrokeAnalysisError(f"動画を書き出せませんでした: {self._errors.read().strip()[-500:]}")

    def __enter__(self) -> VideoWriter:
        return self

    def __exit__(self, exc_type: object, *_: object) -> None:
        try:
            if exc_type is None:
                self._finish()
            else:
                self._process.kill()
                self._process.wait()
        finally:
            self._errors.close()
