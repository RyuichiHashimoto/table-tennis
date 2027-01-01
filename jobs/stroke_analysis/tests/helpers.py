"""テスト用の、座標が分かっている骨格と動画。"""

from __future__ import annotations

from pathlib import Path
import subprocess

import cv2
import numpy as np

from stroke_analysis.common import schemas as k
from stroke_analysis.common.drawing import draw_skeleton
from stroke_analysis.common.schemas import FrameDetections, PoseSequence

FPS = 30.0
TORSO = 100.0


def standing_points() -> np.ndarray:
    """胴の長さ100、腰の高さ1.6、足幅0.8、左膝180度、右膝90度、右肘90度の骨格。"""
    points = np.zeros((k.KEYPOINT_COUNT, 2))
    points[:5] = (200, 70)
    points[k.LEFT_SHOULDER], points[k.RIGHT_SHOULDER] = (230, 100), (170, 100)
    points[k.LEFT_HIP], points[k.RIGHT_HIP] = (240, 200), (160, 200)
    points[k.LEFT_KNEE], points[k.LEFT_ANKLE] = (240, 280), (240, 360)
    # 右膝: 腰→膝は斜め右下、膝→足首は斜め左下で直角になる
    points[k.RIGHT_KNEE], points[k.RIGHT_ANKLE] = (240, 280), (160, 360)
    points[k.LEFT_ELBOW], points[k.LEFT_WRIST] = (230, 150), (230, 200)
    points[k.RIGHT_ELBOW], points[k.RIGHT_WRIST] = (170, 150), (120, 150)
    return points


def make_pose(points: np.ndarray, confidence: float = 0.9) -> PoseSequence:
    count = len(points)
    boxes = np.concatenate([points.min(axis=1), points.max(axis=1)], axis=1)
    return PoseSequence(FPS, points.astype(float), np.full((count, k.KEYPOINT_COUNT), confidence), boxes)


def swinging_points(frame_count: int, peaks_sec: list[float]) -> np.ndarray:
    """peaks_sec の時刻に、右手首が最も速く横へ動く。"""
    points = np.repeat(standing_points()[None], frame_count, axis=0)
    times = np.arange(frame_count) / FPS
    for number, peak in enumerate(peaks_sec):
        direction = 1 if number % 2 == 0 else -1
        points[:, k.RIGHT_WRIST, 0] += direction * 60 * (1 + np.tanh((times - peak) / 0.06))
    return points


class DrawnPlayersBackend:
    """描いた2人の座標をそのまま返す、骨格推定の代わり。"""

    name = "drawn"

    def __init__(self, people: list[np.ndarray]) -> None:
        self.people = people
        self.calls = 0

    def detect(self, frame: np.ndarray) -> FrameDetections:
        # 画像の左上に書き込んだフレーム番号を読む
        bits = [frame[8, 8 + 16 * b].mean() > 128 for b in range(10)]
        index = sum(1 << b for b, on in enumerate(bits) if on)
        self.calls += 1
        points = np.stack([person[index] for person in self.people])
        boxes = np.concatenate([points.min(axis=1) - 10, points.max(axis=1) + 10], axis=1)
        confidence = np.full((*points.shape[:2], 1), 0.9)
        return FrameDetections(boxes, np.full(len(points), 0.9), np.concatenate([points, confidence], axis=2))


def write_drawn_video(path: Path, people: list[np.ndarray], colors: list[tuple[int, int, int]]) -> None:
    width, height = 960, 540
    command = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{width}x{height}",
               "-framerate", str(int(FPS)), "-i", "pipe:0", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]  # fmt: skip
    with subprocess.Popen(command, stdin=subprocess.PIPE) as process:
        for index in range(len(people[0])):
            frame = np.full((height, width, 3), 90, dtype=np.uint8)
            for bit in range(10):
                if index >> bit & 1:
                    frame[0:16, 16 * bit : 16 * bit + 16] = 255
            for person, color in zip(people, colors):
                top = person[index, [k.LEFT_SHOULDER, k.RIGHT_SHOULDER]].min(axis=0).astype(int)
                bottom = person[index, [k.LEFT_HIP, k.RIGHT_HIP]].max(axis=0).astype(int)
                cv2.rectangle(frame, tuple(int(v) for v in top), tuple(int(v) for v in bottom), color, -1)
                draw_skeleton(frame, person[index])
            process.stdin.write(frame.tobytes())
        process.stdin.close()
        assert process.wait() == 0
