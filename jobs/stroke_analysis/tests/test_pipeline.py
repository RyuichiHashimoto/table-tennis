"""描いた動画と、座標が分かっている骨格推定で、全工程を通す。"""

import csv
import os
import subprocess
import sys

import numpy as np
import pytest

from helpers import DrawnPlayersBackend, swinging_points, write_drawn_video
from stroke_analysis import (
    PlayerPick,
    StrokeAnalysisError,
    compute_metrics,
    detect_swings,
    estimate_pose,
    list_players,
    prepare_video,
    render_overlay,
    summarize,
)
from stroke_analysis.cli import main
from stroke_analysis.common.config import NOTE_2D

PEAKS = [1.0, 2.5, 4.0]


@pytest.fixture(scope="module")
def analyzed(tmp_path_factory):
    folder = tmp_path_factory.mktemp("pipeline")
    target = swinging_points(180, PEAKS) + (500, 50)
    other = swinging_points(180, [1.8, 3.3]) + (50, 50)
    write_drawn_video(folder / "in.mp4", [target, other], [(40, 40, 200), (200, 80, 40)])
    backend, work = DrawnPlayersBackend([target, other]), folder / "work"
    prepare_video(folder / "in.mp4", work)
    players = list_players(work, 2.0, backend)
    assert [p.number for p in players] == [1, 2] and players[0].box[0] < players[1].box[0]
    progress = []
    pose = estimate_pose(work, [PlayerPick(2.0, 2)], backend, lambda done, total: progress.append((done, total)))
    np.testing.assert_allclose(pose.keypoints, target, atol=0.01)
    assert progress[-1] == (180, 180)
    return work, backend


def relabel(work, labels):
    path = work / "candidates.csv"
    rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    for row, label in zip(rows, labels):
        row["label"] = label
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def test_whole_pipeline(analyzed, capsys):
    work, backend = analyzed
    calls = backend.calls
    estimate_pose(work, [PlayerPick(2.0, 1)], backend)
    estimate_pose(work, [PlayerPick(2.0, 2)], backend)
    assert backend.calls == calls  # 選び直しても、重い骨格推定はやり直さない

    found = detect_swings(work, "right", overwrite=True)
    np.testing.assert_allclose([c.peak_sec for c in found], PEAKS, atol=1 / 30)
    assert len(list((work / "frames").glob("*.jpg"))) == 3
    with pytest.raises(StrokeAnalysisError, match="fh と書いた行がありません"):
        compute_metrics(work)

    relabel(work, ["fh", "serve", "FH"])
    with pytest.raises(StrokeAnalysisError, match="--overwrite"):
        detect_swings(work, "right")  # ラベルを消さない

    results = compute_metrics(work)
    assert [r.id for r in results] == [1, 3]
    assert results[0].values["hit_hip_height"] == pytest.approx(1.6, abs=1e-3)

    summary = summarize(work)
    row = next(r for r in summary.rows if r.metric == "hit_stance_width")
    assert (row.count, row.median, row.iqr) == (2, pytest.approx(0.8, abs=1e-3), pytest.approx(0, abs=1e-3))
    for name in ("metrics.csv", "summary.csv"):
        rows = list(csv.DictReader((work / "forehand" / name).open(encoding="utf-8-sig")))
        assert rows and all(r["note"] == NOTE_2D for r in rows)

    def seconds(**options):
        (video,) = render_overlay(work, speed=0.25, **options)
        return float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
            capture_output=True, text=True, check=True).stdout)  # fmt: skip

    assert seconds() == pytest.approx(2 * 2.0 * 4, abs=0.6)  # 前後1秒の場面が2つ、4倍の長さ
    assert seconds(before_sec=0, after_sec=0) == pytest.approx(2 * 0.9 * 4, abs=0.4)  # 場面の範囲よりは短くしない
    assert seconds(before_sec=0.5, after_sec=1.5) == pytest.approx(2 * 2.0 * 4, abs=0.6)

    relabel(work, ["fh", "fh", "fh"])
    with pytest.raises(StrokeAnalysisError, match="metrics"):
        summarize(work)  # 古い指標を集計しない
    assert main(["metrics", str(work)]) == 0 and main(["summary", str(work)]) == 0
    assert "見かけの値" in capsys.readouterr().out


def test_mistakes_are_explained_without_a_traceback(analyzed, tmp_path, capsys):
    work, _ = analyzed
    assert main(["metrics", str(tmp_path / "none")]) == 1
    assert main(["pose", str(work), "--pick", "2.0:9"]) == 1
    assert main(["pose", str(work), "--pick", "1.0:1"]) == 1
    errors = capsys.readouterr().err
    assert "stroke prepare" in errors and "9 番" in errors and "stroke players" in errors


def test_telemetry_is_disabled():
    """別のプロセスで、実際のライブラリの状態を確かめる。"""
    code = (
        "from stroke_analysis.common.backends.ultralytics import disable_telemetry as d; d(offline=True)\n"
        "from ultralytics.utils.events import events; from ultralytics import settings\n"
        "from openvino_telemetry import Telemetry\n"
        "assert not events.enabled and settings['sync'] is False\n"
        "assert Telemetry.opted_out_by_env()\n"
    )
    env = {k: v for k, v in os.environ.items() if not k.startswith(("YOLO_", "OPENVINO_"))}
    subprocess.run([sys.executable, "-c", code], check=True, env=env)
