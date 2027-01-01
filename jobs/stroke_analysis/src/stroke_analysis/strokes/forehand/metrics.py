"""フォアハンドの指標。値はすべて2次元映像上の見かけの値。"""

from __future__ import annotations

import numpy as np

from stroke_analysis.common import schemas as k
from stroke_analysis.common.config import TORSO_WINDOW_SEC
from stroke_analysis.common.geometry import (
    distance,
    joint_angle,
    midpoint,
    nanmedian,
    torso_lengths,
    window_slice,
)
from stroke_analysis.common.schemas import MetricField, PoseSequence, SwingCandidate, SwingMetrics
from stroke_analysis.common.swings import wrist_speed
from stroke_analysis.strokes.forehand import config

_PHASES = {"before": "打つ前", "hit": "打つ瞬間"}
_POSTURE = [
    ("hip_height", "胴の長さ比", "腰の高さ（小さいほど低い）"),
    ("stance_width", "胴の長さ比", "足幅"),
    ("knee_angle_left", "度", "左膝の角度"),
    ("knee_angle_right", "度", "右膝の角度"),
    ("elbow_angle", "度", "利き腕の肘の角度"),
]
METRIC_FIELDS = [
    MetricField("torso_length", "px", "胴の長さ（前後1秒の中央値。長さの基準）"),
    *(
        MetricField(f"{phase}_{name}", unit, f"{phase_name}の{description}")
        for phase, phase_name in _PHASES.items()
        for name, unit, description in _POSTURE
    ),
    MetricField("max_wrist_speed", "胴の長さ/秒", "場面の中での手首の速さの最大値（肩の中点から見た速さ）"),
]


def compute(pose: PoseSequence, scene: SwingCandidate, hand: str, min_confidence: float) -> SwingMetrics:
    points = pose.reliable_keypoints(min_confidence)

    def window(start_sec: float, end_sec: float) -> slice:
        return window_slice(pose.frame_count, pose.fps, start_sec, end_sec)

    peak = scene.peak_sec
    torso = nanmedian(torso_lengths(points[window(peak - TORSO_WINDOW_SEC, peak + TORSO_WINDOW_SEC)]))
    if not torso > 0:
        torso = float("nan")
    values = {"torso_length": torso}
    phases = {
        "before": window(peak - config.BEFORE_FROM_SEC, peak - config.BEFORE_TO_SEC),
        "hit": window(peak - config.HIT_WINDOW_SEC, peak + config.HIT_WINDOW_SEC),
    }
    for phase, frames in phases.items():
        for name, value in _posture(points[frames], torso, hand).items():
            values[f"{phase}_{name}"] = value

    params = config.SWING_PARAMS
    # 場面ごとに動画全体を計算し直さないよう、前後だけを切り出す
    margin = TORSO_WINDOW_SEC + params.smooth_window_sec
    around = window(scene.start_sec - margin, scene.end_sec + margin)
    part = PoseSequence(pose.fps, pose.keypoints[around], pose.confidence[around], pose.boxes[around])
    frames = window(scene.start_sec, scene.end_sec)
    speed = wrist_speed(part, hand, min_confidence, params.smooth_window_sec, params.smooth_order)
    speed = speed[frames.start - around.start : frames.stop - around.start]
    values["max_wrist_speed"] = float(np.nanmax(speed)) if np.isfinite(speed).any() else float("nan")
    return SwingMetrics(id=scene.id, peak_sec=peak, values=values)


def _posture(points: np.ndarray, torso: float, hand: str) -> dict[str, float]:
    """範囲内のフレームごとに計算し、欠損を除いた中央値を取る。"""
    hips = midpoint(points[:, k.LEFT_HIP], points[:, k.RIGHT_HIP])
    ankles = midpoint(points[:, k.LEFT_ANKLE], points[:, k.RIGHT_ANKLE])
    if hand == "right":
        shoulder, elbow, wrist = k.RIGHT_SHOULDER, k.RIGHT_ELBOW, k.RIGHT_WRIST
    else:
        shoulder, elbow, wrist = k.LEFT_SHOULDER, k.LEFT_ELBOW, k.LEFT_WRIST
    return {
        # 画像の y は下向きなので、足首から腰を引くと高さになる
        "hip_height": nanmedian(ankles[:, 1] - hips[:, 1]) / torso,
        "stance_width": nanmedian(distance(points[:, k.LEFT_ANKLE], points[:, k.RIGHT_ANKLE])) / torso,
        "knee_angle_left": nanmedian(
            joint_angle(points[:, k.LEFT_HIP], points[:, k.LEFT_KNEE], points[:, k.LEFT_ANKLE])
        ),
        "knee_angle_right": nanmedian(
            joint_angle(points[:, k.RIGHT_HIP], points[:, k.RIGHT_KNEE], points[:, k.RIGHT_ANKLE])
        ),
        "elbow_angle": nanmedian(joint_angle(points[:, shoulder], points[:, elbow], points[:, wrist])),
    }
