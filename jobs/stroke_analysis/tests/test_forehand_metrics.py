"""座標が分かっている骨格で、指標の値を確かめる。"""

import math

import numpy as np
import pytest

from helpers import FPS, make_pose, standing_points, swinging_points
from stroke_analysis.common import schemas as k
from stroke_analysis.common.geometry import joint_angle, rolling_nanmedian, window_slice
from stroke_analysis.common.schemas import SwingCandidate
from stroke_analysis.strokes.forehand.metrics import METRIC_FIELDS, compute

SCENE = SwingCandidate(1, 1.5, 2.0, 2.4, "fh")


def still_pose():
    return make_pose(np.repeat(standing_points()[None], 120, axis=0))


@pytest.mark.parametrize(
    ("end", "expected"), [((2, 0), 0), ((1, 1), 45), ((0, 1), 90), ((-1, 1), 135), ((-3, 0), 180)]
)
def test_joint_angle(end, expected):
    assert joint_angle(np.array([1.0, 0]), np.zeros(2), np.array(end, float)) == pytest.approx(expected)


def test_joint_angle_is_missing_when_points_overlap():
    assert math.isnan(joint_angle(np.zeros(2), np.zeros(2), np.ones(2)))


def test_window_includes_both_ends():
    assert window_slice(100, 30, 2.0 - 0.05, 2.0 + 0.05) == slice(59, 62)
    assert window_slice(100, 30, 2.0 - 0.3, 2.0 - 0.15) == slice(51, 56)
    assert window_slice(100, 30, -1, 0.1) == slice(0, 4)


def test_rolling_median_ignores_missing():
    values = np.array([1, np.nan, 3, 100, np.nan, np.nan, np.nan])
    result = rolling_nanmedian(values, 1)
    np.testing.assert_allclose(result[:5], [1, 2, 51.5, 51.5, 100])
    assert np.isnan(result[5:]).all()


@pytest.mark.parametrize("phase", ["before", "hit"])
def test_posture_of_known_skeleton(phase):
    values = compute(still_pose(), SCENE, "right", 0.5).values
    assert values["torso_length"] == pytest.approx(100)
    assert values[f"{phase}_hip_height"] == pytest.approx(1.6)
    assert values[f"{phase}_stance_width"] == pytest.approx(0.8)
    assert values[f"{phase}_knee_angle_left"] == pytest.approx(180)
    assert values[f"{phase}_knee_angle_right"] == pytest.approx(90)
    assert values[f"{phase}_elbow_angle"] == pytest.approx(90)
    assert values["max_wrist_speed"] == pytest.approx(0, abs=1e-9)


def test_left_hand_uses_left_arm():
    assert compute(still_pose(), SCENE, "left", 0.5).values["hit_elbow_angle"] == pytest.approx(180)


def test_values_do_not_depend_on_image_size():
    points = swinging_points(120, [2.0])
    small, large = (compute(make_pose(points * s), SCENE, "right", 0.5).values for s in (1, 2.5))
    assert large.pop("torso_length") == pytest.approx(2.5 * small.pop("torso_length"))
    assert large == pytest.approx(small)


def test_phases_use_their_own_frames():
    points = np.repeat(standing_points()[None], 120, axis=0)
    points[59:62, k.LEFT_ANKLE, 0] += 40  # 打つ瞬間の3フレームだけ足幅を広げる
    values = compute(make_pose(points), SCENE, "right", 0.5).values
    assert values["before_stance_width"] == pytest.approx(0.8)
    assert values["hit_stance_width"] == pytest.approx(1.2)


def test_low_confidence_joint_is_missing_only_where_it_is_used():
    pose = still_pose()
    pose.confidence[:, k.LEFT_ANKLE] = 0.2
    values = compute(pose, SCENE, "right", 0.5).values
    for name in ("hip_height", "stance_width", "knee_angle_left"):
        assert math.isnan(values[f"hit_{name}"])
    assert values["hit_knee_angle_right"] == pytest.approx(90)
    assert values["hit_elbow_angle"] == pytest.approx(90)


def test_untracked_scene_is_all_missing():
    pose = still_pose()
    pose.keypoints[:], pose.confidence[:], pose.boxes[:] = np.nan, 0, np.nan
    values = compute(pose, SCENE, "right", 0.5).values
    assert set(values) == {f.name for f in METRIC_FIELDS}
    assert all(math.isnan(v) for v in values.values())


def test_wrist_speed_is_relative_to_shoulders_and_torso():
    """手首が肩に対して毎秒300px、体全体が毎秒500px動く。胴は100pxなので速さは3。"""
    times = np.arange(120) / FPS
    points = np.repeat(standing_points()[None], 120, axis=0)
    points[:, :, 0] += (500 * times)[:, None]
    points[:, k.RIGHT_WRIST, 0] += 300 * times
    assert compute(make_pose(points), SCENE, "right", 0.5).values["max_wrist_speed"] == pytest.approx(3)
