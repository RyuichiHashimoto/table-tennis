from unittest.mock import patch

import numpy as np

from stroke_analysis.common.schemas import FrameDetections
from stroke_analysis.common.tracking import COLOR_SIZE, MISSING, DetectionTable, track_player

RED, BLUE = np.eye(COLOR_SIZE, dtype=np.float32)[[0, 20]]


def table_of(frames):
    """frames: フレームごとの [(左端のx, 服の色), ...]。枠は幅40・高さ100。"""
    detections, colors = [], []
    for people in frames:
        boxes = np.array([[x, 0, x + 40, 100] for x, _ in people], float).reshape(-1, 4)
        detections.append(FrameDetections(boxes, np.ones(len(people)), np.zeros((len(people), 17, 3))))
        colors.append(np.array([c for _, c in people]).reshape(-1, COLOR_SIZE))
    return DetectionTable(detections, colors)


def test_follows_in_both_directions_even_if_order_changes():
    frames = [[(100 + 2 * i, RED), (400, BLUE)][:: 1 if i % 2 else -1] for i in range(20)]
    people = track_player(table_of(frames), [(9, 0)], 30)
    assert [frames[i][p][1] is RED for i, p in enumerate(people)] == [True] * 20


def test_missing_player_is_not_replaced_by_someone_nearby():
    frames = [[(100, RED), (130, BLUE)] if not 5 <= i < 12 else [(110, BLUE)] for i in range(20)]
    people = track_player(table_of(frames), [(0, 0)], 30)
    assert (people[5:12] == MISSING).all()
    assert (people[:5] == 0).all() and (people[12:] == 0).all()


def test_ambiguous_frames_are_missing():
    frames = [[(100, RED)] if i != 5 else [(96, RED), (104, RED)] for i in range(10)]
    people = track_player(table_of(frames), [(0, 0)], 30)
    assert people[5] == MISSING and (np.delete(people, 5) == 0).all()


def test_gives_up_after_a_long_absence_until_picked_again():
    frames = [[(100, RED)] if not 10 <= i < 150 else [] for i in range(200)]
    assert (track_player(table_of(frames), [(0, 0)], 30)[10:] == MISSING).all()
    people = track_player(table_of(frames), [(0, 0), (180, 0)], 30)
    assert (people[150:] == 0).all() and (people[10:150] == MISSING).all()


def test_conflicting_picks_leave_the_gap_missing():
    frames = [[(100, RED), (300, RED)] for _ in range(20)]
    people = track_player(table_of(frames), [(0, 0), (19, 1)], 30)
    assert people[0] == 0 and people[19] == 1 and (people[1:19] == MISSING).all()


def test_uses_the_side_that_reaches_the_next_pick():
    """後ろからの追跡だけが途中で別の人に移る場合、次の指定に届いた前からの結果を使う。"""

    def follow(table, start, person, stop, fps, params):
        if stop >= start:
            return {i: person for i in range(start, stop + 1)}
        return {i: person if i > 15 else 1 - person for i in range(start, stop - 1, -1)}

    frames = [[(100, RED), (300, RED)] for _ in range(20)]
    with patch("stroke_analysis.common.tracking._follow", follow):
        people = track_player(table_of(frames), [(0, 0), (19, 0)], 30)
    assert (people == 0).all()
