"""利き手の手首の速さから、スイングの候補を探す。"""

from __future__ import annotations

import numpy as np
from scipy.signal import find_peaks, savgol_filter

from stroke_analysis.common import schemas as k
from stroke_analysis.common.config import TORSO_WINDOW_SEC, SwingParams
from stroke_analysis.common.geometry import midpoint, rolling_nanmedian, torso_lengths
from stroke_analysis.common.schemas import PoseSequence, SwingCandidate, true_runs


def wrist_speed(
    pose: PoseSequence, hand: str, min_confidence: float, window_sec: float, order: int
) -> np.ndarray:
    """肩の中点から見た手首の速さ（胴の長さ/秒）。欠損をまたいだ平滑化はしない。"""
    points = pose.reliable_keypoints(min_confidence)
    wrist = points[:, k.RIGHT_WRIST if hand == "right" else k.LEFT_WRIST]
    relative = wrist - midpoint(points[:, k.LEFT_SHOULDER], points[:, k.RIGHT_SHOULDER])
    torso = rolling_nanmedian(torso_lengths(points), round(TORSO_WINDOW_SEC * pose.fps))
    window = max(round(window_sec * pose.fps) | 1, (order + 1) | 1)  # 奇数にする

    speed = np.full(pose.frame_count, np.nan)
    usable = np.isfinite(relative).all(axis=1) & (torso > 0)
    for start, end in true_runs(usable):
        if end - start < window:
            continue  # 短すぎて平滑化できない
        velocity = np.gradient(relative[start:end], 1 / pose.fps, axis=0)
        raw = np.linalg.norm(velocity, axis=1) / torso[start:end]
        speed[start:end] = np.clip(savgol_filter(raw, window, order), 0, None)
    return speed


def find_swings(speed: np.ndarray, fps: float, params: SwingParams) -> list[SwingCandidate]:
    distance = max(1, round(params.distance_sec * fps))
    peaks: list[int] = []
    for start, end in true_runs(np.isfinite(speed)):
        found, _ = find_peaks(speed[start:end], height=params.height, prominence=params.prominence, distance=distance)
        peaks.extend(int(p) + start for p in found)

    # 欠損の前後の区間どうしでも、近すぎるピークは速いほうだけを残す
    kept: list[int] = []
    for peak in sorted(peaks, key=lambda p: -speed[p]):
        if all(abs(peak - other) >= distance for other in kept):
            kept.append(peak)

    duration = len(speed) / fps
    return [
        SwingCandidate(
            id=number,
            start_sec=max(0.0, peak / fps - params.before_sec),
            peak_sec=peak / fps,
            end_sec=min(duration, peak / fps + params.after_sec),
        )
        for number, peak in enumerate(sorted(kept), start=1)
    ]
