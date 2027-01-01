import numpy as np
import pytest

from stroke_analysis.cli import _hit, _ids, _pick, _range
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.ranges import GameRange, format_time, load_ranges, parse_time, save_ranges, side_at
from stroke_analysis.common.review import best_selection_second, conflicting_picks, find_review_points
from stroke_analysis.common.schemas import PlayerPick, VideoInfo
from stroke_analysis.common.tracking import MISSING, track_player
from stroke_analysis.common.workdir import WorkDir
from test_tracking import BLUE, RED, table_of

INFO = VideoInfo("id", "a.mp4", 30.0, 30 * 600, 1920, 1080)
FPS = 10


@pytest.mark.parametrize(("text", "seconds"), [("275", 275), ("4:35", 275), ("1:04:35.5", 3875.5)])
def test_parse_time(text, seconds):
    assert parse_time(text) == seconds


def test_format_time_can_be_typed_back():
    for seconds in (0, 9.5, 59.96, 275, 3875.5):
        assert parse_time(format_time(seconds)) == pytest.approx(seconds, abs=0.05)


def test_command_line_values():
    assert _pick("4:35:3") == PlayerPick(275, 3) and _pick("12.5:0") == PlayerPick(12.5, 0)
    assert _range("near=0:30-4:30") == GameRange("near", 30, 270)
    assert _hit("28:5:41.74") == (28, 341.74) and _hit("28:341.74") == (28, 341.74)
    assert _ids("1, 2,8-10") == [1, 2, 8, 9, 10]


def test_ranges_are_sorted_cut_to_the_video_and_know_the_side(tmp_path):
    work = WorkDir(tmp_path)
    save_ranges(work, INFO, [GameRange("far", 300, 9999), GameRange("near", 10, 200)])
    ranges = load_ranges(work, INFO)
    assert ranges == [GameRange("near", 10, 200), GameRange("far", 300, 600)]
    assert (side_at(ranges, 50), side_at(ranges, 400), side_at([], 50)) == ("near", "far", "all")
    with pytest.raises(StrokeAnalysisError, match="範囲に入っていません"):
        side_at(ranges, 250)


@pytest.mark.parametrize(
    "ranges",
    [[], [GameRange("left", 0, 10)], [GameRange("near", 10, 5)], [GameRange("near", 700, 800)],
     [GameRange("near", 0, 20), GameRange("far", 10, 30)]],
)  # fmt: skip
def test_wrong_ranges_are_rejected(tmp_path, ranges):
    with pytest.raises(StrokeAnalysisError):
        save_ranges(WorkDir(tmp_path), INFO, ranges)


def sized_table(frames):
    """table_of に、胴の長さが枠の高さの3割になる関節を付ける。"""
    table = table_of(frames)
    for found in table.frames:
        found.keypoints[:, 11:13, 1] = 0.3 * (found.boxes[:, 3] - found.boxes[:, 1])[:, None]
    return table


def test_absent_pick_discards_the_wrong_person():
    """5秒以降は似た別の人だけが写る。「写っていない」と指定すれば、その区間を捨てる。"""
    frames = [[(100, RED)]] * 30 + [[]] * 5 + [[(104, RED)]] * 30
    assert (track_player(table_of(frames), [(0, 0)], FPS)[40:] == 0).all()
    people = track_player(table_of(frames), [(0, 0), (50, MISSING)], FPS)
    assert (people[:30] == 0).all() and (people[30:51] == MISSING).all()


def test_all_absent_is_all_missing():
    assert (track_player(table_of([[(100, RED)]] * 5), [(2, MISSING)], FPS) == MISSING).all()


def test_review_asks_about_long_losses_and_suspicious_people():
    frames = [[(100, RED), (300, BLUE)]] * 120
    people = np.zeros(120, int)
    people[30:60] = MISSING  # 3秒間見失った。似た服の人は写っている
    people[80:100] = 1  # 2秒間、服の違う人を追っている
    points = find_review_points(sized_table(frames), people, [(5, 0)], FPS, first_frame=1000)
    assert [p.reason for p in points] == ["見失った所", "別の人を追っている疑い"]
    assert 103 <= points[0].time_sec < 106 and 108 <= points[1].time_sec < 110


def test_review_skips_what_the_user_cannot_answer_or_already_answered():
    gone = [[(100, RED)]] * 30 + [[(300, BLUE)]] * 30 + [[(100, RED)]] * 30
    people = np.array([0] * 30 + [MISSING] * 30 + [0] * 30)
    assert find_review_points(sized_table(gone), people, [(5, 0)], FPS, 0) == []  # 似た人が写っていない
    shown = sized_table([[(100, RED)]] * 90)
    assert len(find_review_points(shown, people, [(5, 0)], FPS, 0)) == 1
    assert find_review_points(shown, people, [(5, 0), (45, MISSING)], FPS, 0) == []  # 確認済み


def test_picks_with_different_clothes_are_reported():
    table = table_of([[(100, RED), (300, BLUE)]] * 10)
    assert conflicting_picks(table, [(0, 0), (4, MISSING), (9, 1)]) == [(0, 2)]
    assert conflicting_picks(table, [(0, 0), (9, 0)]) == []


def test_selection_image_avoids_overlapping_people():
    frames = [[(100, RED), (110, BLUE)]] * 20 + [[(100, RED), (300, BLUE)]] * 10 + [[(100, RED)]] * 10
    assert best_selection_second(table_of(frames), FPS, 200, first_frame=100) == 12


def test_selection_image_prefers_a_near_player_and_avoids_absent_times():
    frames = [[(100, RED), (300, BLUE)] for _ in range(400)]
    table = table_of(frames)
    table.frames[350].boxes[0, 3] = 150  # 35秒だけ、手前の選手が大きく写る
    assert best_selection_second(table, FPS, 300, 0) == 0
    assert best_selection_second(table, FPS, 300, 0, near_side=True) == 35
    assert best_selection_second(table, FPS, 300, 0, avoid=[0, 12]) == 22
    assert best_selection_second(table, FPS, 300, 0, avoid=range(0, 40, 5)) is None
