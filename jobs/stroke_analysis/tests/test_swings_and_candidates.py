import numpy as np
import pytest

from helpers import FPS, make_pose, swinging_points
from stroke_analysis.common.candidates import _sheet_frames, read_candidates, write_candidates
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import SwingCandidate
from stroke_analysis.common.swings import find_swings, wrist_speed
from stroke_analysis.strokes.forehand.config import SWING_PARAMS

HEADER = "id,start_sec,peak_sec,end_sec,label\n"


def speed_of(pose, hand="right"):
    return wrist_speed(pose, hand, 0.5, SWING_PARAMS.smooth_window_sec, SWING_PARAMS.smooth_order)


def test_finds_each_swing_at_its_peak():
    speed = speed_of(make_pose(swinging_points(180, [1.0, 2.5, 4.0])))
    found = find_swings(speed, FPS, SWING_PARAMS)
    assert [c.id for c in found] == [1, 2, 3]
    np.testing.assert_allclose([c.peak_sec for c in found], [1.0, 2.5, 4.0], atol=1 / FPS)


def test_other_hand_does_not_trigger():
    assert find_swings(speed_of(make_pose(swinging_points(120, [2.0])), "left"), FPS, SWING_PARAMS) == []


def test_missing_frames_are_not_bridged():
    pose = make_pose(swinging_points(180, [1.0, 2.5, 4.0]))
    pose.keypoints[70:80], pose.confidence[70:80], pose.boxes[70:80] = np.nan, 0, np.nan
    speed = speed_of(pose)
    assert np.isnan(speed[70:80]).all()
    np.testing.assert_allclose([c.peak_sec for c in find_swings(speed, FPS, SWING_PARAMS)], [1.0, 4.0], atol=1 / FPS)


def test_minimum_distance_holds_across_a_gap():
    speed = np.zeros(60)
    speed[20], speed[30], speed[25] = 8, 9, np.nan
    assert [c.peak_sec for c in find_swings(speed, FPS, SWING_PARAMS)] == [1.0]


def test_csv_round_trip_keeps_order_and_labels(tmp_path):
    path = tmp_path / "candidates.csv"
    rows = [SwingCandidate(1, 0.5, 1.0, 1.4, "fh"), SwingCandidate(2, 2.0, 2.5, 2.9)]
    write_candidates(path, rows)
    assert read_candidates(path, SWING_PARAMS, 10) == rows


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp932"])
def test_reads_rows_edited_by_hand(tmp_path, encoding):
    path = tmp_path / "candidates.csv"
    path.write_bytes((HEADER + "3,4.0,4.5,4.9, ＦＨ \n,,2.0,,fh\n,,,,\n4,6,6.5,7,サーブ\n").encode(encoding))
    found = read_candidates(path, SWING_PARAMS, 10)
    assert found[0] == SwingCandidate(5, 1.5, 2.0, 2.4, "fh", "user")  # 追加した行。空欄は補われる
    assert found[1] == SwingCandidate(3, 4.0, 4.5, 4.9, "fh", "user")
    assert found[2].label == "サーブ"


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("1,1,x,3,fh\n", "2 行目"),
        ("1,1,2,3,fh\n1,4,5,6,fh\n", "重複"),
        ("1,3,2,4,fh\n", "開始"),
        ("1,18,20,21,fh\n", "動画の長さ"),
        ("1,1,,3,fh\n", "peak_sec"),
    ],
)
def test_reports_mistakes_with_the_line(tmp_path, body, message):
    path = tmp_path / "candidates.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    with pytest.raises(StrokeAnalysisError, match=message):
        read_candidates(path, SWING_PARAMS, 10)


def test_contact_sheet_always_shows_the_peak():
    frames = _sheet_frames(SwingCandidate(1, 0.0, 0.1, 0.5), 30, 300)
    assert len(frames) == 8 and frames[4] == 3 and frames == sorted(frames)
