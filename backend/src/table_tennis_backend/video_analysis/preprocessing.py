"""動画からLLM・Vision向けの観測データを作成する。"""

from __future__ import annotations

import base64
import math
from dataclasses import dataclass

import cv2  # type: ignore
import numpy as np


@dataclass(frozen=True)
class MotionSample:
    time_sec: float
    score: float


def sample_motion(video_path: str, sample_every_sec: float = 0.25) -> list[MotionSample]:
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video: {video_path}")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0)
    if fps <= 0:
        cap.release()
        raise RuntimeError("Video FPS is unavailable")
    step = max(int(round(fps * sample_every_sec)), 1)
    previous = None
    samples: list[MotionSample] = []
    frame_index = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % step:
            frame_index += 1
            continue
        gray = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), (320, 180))
        score = 0.0 if previous is None else float(cv2.absdiff(gray, previous).mean()) / 255.0
        samples.append(MotionSample(time_sec=frame_index / fps, score=score))
        previous = gray
        frame_index += 1
    cap.release()
    return samples


def contact_sheet_data_urls(
    video_path: str,
    start_sec: float,
    end_sec: float,
    *,
    interval_sec: float = 1.0,
    frames_per_sheet: int = 12,
) -> list[str]:
    if end_sec <= start_sec:
        return []
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise RuntimeError(f"Failed to open video: {video_path}")
    times = np.arange(start_sec, end_sec + 0.0001, max(interval_sec, 0.1)).tolist()
    frames: list[np.ndarray] = []
    for timestamp in times:
        cap.set(cv2.CAP_PROP_POS_MSEC, float(timestamp) * 1000)
        ok, frame = cap.read()
        if not ok:
            continue
        frame = _letterbox(frame, 480, 270)
        cv2.rectangle(frame, (0, 0), (150, 30), (0, 0, 0), -1)
        cv2.putText(
            frame,
            _clock(float(timestamp)),
            (8, 22),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            (255, 255, 255),
            2,
            cv2.LINE_AA,
        )
        frames.append(frame)
    cap.release()
    return [_encode_sheet(frames[i : i + frames_per_sheet]) for i in range(0, len(frames), frames_per_sheet)]


def _letterbox(frame: np.ndarray, width: int, height: int) -> np.ndarray:
    scale = min(width / frame.shape[1], height / frame.shape[0])
    resized = cv2.resize(frame, (max(int(frame.shape[1] * scale), 1), max(int(frame.shape[0] * scale), 1)))
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    x = (width - resized.shape[1]) // 2
    y = (height - resized.shape[0]) // 2
    canvas[y : y + resized.shape[0], x : x + resized.shape[1]] = resized
    return canvas


def _encode_sheet(frames: list[np.ndarray]) -> str:
    columns = 3
    rows = max(math.ceil(len(frames) / columns), 1)
    sheet = np.zeros((rows * 270, columns * 480, 3), dtype=np.uint8)
    for index, frame in enumerate(frames):
        row, column = divmod(index, columns)
        sheet[row * 270 : (row + 1) * 270, column * 480 : (column + 1) * 480] = frame
    ok, encoded = cv2.imencode(".jpg", sheet, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
    if not ok:
        raise RuntimeError("Failed to encode contact sheet")
    return "data:image/jpeg;base64," + base64.b64encode(encoded.tobytes()).decode("ascii")


def _clock(seconds: float) -> str:
    minutes, remainder = divmod(seconds, 60)
    return f"{int(minutes):02d}:{remainder:05.2f}"
