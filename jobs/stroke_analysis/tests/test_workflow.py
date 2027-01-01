"""試合1本の3つのコマンドを、描いた動画で通す。前半は奥側、後半は手前側。"""

import csv

import numpy as np
import pytest

from helpers import FPS, DrawnPlayersBackend, swinging_points, write_drawn_video
from stroke_analysis import GameRange, PlayerPick, StrokeAnalysisError, finish_match, start_match, track_match
from stroke_analysis.common.candidates import read_candidates
from stroke_analysis.strokes.forehand.config import SWING_PARAMS

PEAKS = [2.0, 3.5, 7.0, 8.5]
RANGES = [GameRange("far", 0.5, 4.5), GameRange("near", 5.5, 9.5)]


@pytest.fixture
def match(tmp_path):
    target = swinging_points(300, PEAKS) + (500, 50)
    other = swinging_points(300, [3.0, 8.0]) + (50, 50)
    write_drawn_video(tmp_path / "in.mp4", [target, other], [(40, 40, 200), (200, 80, 40)])
    return tmp_path / "in.mp4", tmp_path / "work", DrawnPlayersBackend([target, other])


def labels(work):
    return {round(c.peak_sec, 1): c.label for c in read_candidates(work / "candidates.csv", SWING_PARAMS, 10)}


def test_match_from_start_to_finish(match):
    source, work, backend = match
    images = start_match(source, work, RANGES, backend)
    assert [i.game.side for i in images] == ["far", "near"] and all(i.path.exists() for i in images)
    assert backend.calls == 240  # 範囲の中の8秒だけを推定する

    first, second = (PlayerPick(i.time_sec, 2) for i in images)
    result = track_match(work, "right", [first])
    assert [c for _, c in result.coverage] == [1.0, None]  # 後半はまだ指定していない
    assert [(i.game.side, i.reason) for i in result.images] == [("near", "選手を選ぶ画像")]
    result = track_match(work, picks=[second])  # 利き手と前の指定は覚えている
    assert [c for _, c in result.coverage] == [1.0, 1.0]
    assert result.images == [] and result.warnings == []
    np.testing.assert_allclose([c.peak_sec for c in result.candidates], PEAKS, atol=1 / FPS)
    assert len(list((work / "pages").glob("*.jpg"))) == 1

    done = finish_match(work, ids=[1, 2, 4])
    assert [v.name for v in done.videos] == ["forehand_slow_far.mp4", "forehand_slow_near.mp4"]
    counts = {(r.side, r.metric): r.count for r in done.summary.rows}
    assert (counts["far", "hit_hip_height"], counts["near", "hit_hip_height"]) == (2, 1)
    rows = list(csv.DictReader((work / "forehand/metrics.csv").open(encoding="utf-8-sig")))
    assert [(r["id"], r["side"]) for r in rows] == [("1", "far"), ("2", "far"), ("4", "near")]

    done = finish_match(work, ids=[1])  # 選び直すと、手前側の古い動画は残らない
    assert [p.name for p in (work / "forehand").glob("*.mp4")] == ["forehand_slow_far.mp4"]
    with pytest.raises(StrokeAnalysisError, match="候補に無い番号"):
        finish_match(work, ids=[99])


def test_labels_survive_tracking_again(match):
    source, work, backend = match
    images = start_match(source, work, RANGES, backend)
    picks = [PlayerPick(i.time_sec, 2) for i in images]
    track_match(work, "right", picks)
    added = finish_match(work, ids=[1, 3], added_times=[6.2]).added
    assert added[0].id == 5
    result = track_match(work, picks=[PlayerPick(images[0].time_sec, 2)])
    assert labels(work) == {2.0: "fh", 3.5: "", 6.2: "fh", 7.0: "fh", 8.5: ""}
    assert any("引き継ぎました" in w for w in result.warnings)


def test_selection_and_hits_can_be_updated_later(match):
    source, work, backend = match
    images = start_match(source, work, RANGES, backend)
    track_match(work, "right", [PlayerPick(i.time_sec, 2) for i in images])
    finish_match(work, ids=[1, 2])
    finish_match(work, include=[3], exclude=[2], hits={1: 2.2})
    assert labels(work) == {2.2: "fh", 3.5: "", 7.0: "fh", 8.5: ""}
    first = read_candidates(work / "candidates.csv", SWING_PARAMS, 10)[0]
    assert (first.start_sec, first.end_sec, first.hit_by) == (pytest.approx(1.7), pytest.approx(2.6), "user")
    with pytest.raises(StrokeAnalysisError, match="候補に無い番号"):
        finish_match(work, hits={99: 2.0})
    with pytest.raises(StrokeAnalysisError, match="動画の長さ"):
        finish_match(work, hits={1: 99.0})
    assert labels(work)[2.2] == "fh"  # 誤った指定では何も変わらない


def test_wrong_person_is_pointed_out(match):
    source, work, backend = match
    images = start_match(source, work, [GameRange("near", 0, 9.9)], backend)
    at = images[0].time_sec
    from stroke_analysis import list_players

    list_players(work, 9.0, backend)
    result = track_match(work, "right", [PlayerPick(at, 2), PlayerPick(9.0, 1)])
    assert any("服の色が違います" in w for w in result.warnings)


def test_start_resumes_and_extends_without_repeating(match):
    source, work, backend = match

    class Interrupted(Exception):
        pass

    def stop(done, total):
        if done == 150:  # 1つ目の範囲（120フレーム）は保存済み、2つ目の途中
            raise Interrupted

    with pytest.raises(Interrupted):
        start_match(source, work, RANGES, backend, on_detect=stop)
    backend.calls = 0
    start_match(source, work, RANGES, backend)
    assert backend.calls == 120
    backend.calls = 0
    start_match(source, work, [GameRange("far", 0.5, 5.0), RANGES[1]], backend)
    assert backend.calls == 15  # 延ばした0.5秒だけ


def test_track_explains_what_is_missing(match):
    source, work, backend = match
    start_match(source, work, RANGES, backend)
    with pytest.raises(StrokeAnalysisError, match="利き手"):
        track_match(work)
    with pytest.raises(StrokeAnalysisError, match="1回以上"):
        track_match(work, "right")
    with pytest.raises(StrokeAnalysisError, match="範囲に入っていません"):
        track_match(work, "right", [PlayerPick(5.0, 1)])
