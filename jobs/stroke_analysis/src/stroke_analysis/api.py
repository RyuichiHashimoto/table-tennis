"""外から使う関数。打法名から担当のフォルダを選び、共通の処理とつなぐ。"""

from __future__ import annotations

from dataclasses import asdict, replace
import math
from pathlib import Path

from stroke_analysis.common.backends import DEFAULT_BACKEND, resolve_backend
from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.candidates import (
    keep_labels,
    read_candidates,
    write_candidates,
    write_contact_sheets,
)
from stroke_analysis.common.config import (
    DETECTION_MIN_CONFIDENCE,
    MIN_KEYPOINT_CONFIDENCE,
    NOTE_2D,
    OVERLAY_AFTER_SEC,
    OVERLAY_BEFORE_SEC,
    SwingParams,
)
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.hits import refine_hits
from stroke_analysis.common.overlay import write_overlay
from stroke_analysis.common.players import write_players
from stroke_analysis.common.pose import load_pose, track_pose
from stroke_analysis.common.ranges import ALL_SIDES, load_ranges, side_at
from stroke_analysis.common.schemas import (
    HANDS,
    PlayerBox,
    PlayerPick,
    PoseSequence,
    ProgressCallback,
    Summary,
    SwingCandidate,
    SwingMetrics,
    VideoInfo,
)
from stroke_analysis.common.sounds import load_sounds, save_sounds
from stroke_analysis.common.summary import summarize_scenes, write_scene_csv, write_summary_csv
from stroke_analysis.common.swings import find_swings, wrist_speed
from stroke_analysis.common.video import convert_video, load_video_info
from stroke_analysis.common.workdir import WorkDir, file_digest, read_json, write_json
from stroke_analysis.strokes import DEFAULT_STROKE, get_stroke
from stroke_analysis.strokes.base import Stroke

PathLike = str | Path


def prepare_video(
    input_path: PathLike,
    work_dir: PathLike,
    fps: float | None = None,
    overwrite: bool = False,
    on_progress: ProgressCallback | None = None,
) -> VideoInfo:
    """mp4・mov を、向きを直した H.264 の固定フレームレートの動画に変換する。"""
    work = WorkDir(work_dir)
    info = convert_video(Path(input_path), work, fps, overwrite, on_progress)
    save_sounds(work, info.video_id, Path(input_path))
    return info


def list_players(
    work_dir: PathLike, time_sec: float, backend: str | PoseBackend = DEFAULT_BACKEND
) -> list[PlayerBox]:
    """指定した時刻の画像に、人物の枠と番号を描いて保存する。"""
    return write_players(WorkDir(work_dir), time_sec, resolve_backend(backend))


def estimate_pose(
    work_dir: PathLike,
    picks: list[PlayerPick],
    backend: str | PoseBackend = DEFAULT_BACKEND,
    on_progress: ProgressCallback | None = None,
) -> PoseSequence:
    """番号で選んだ選手を追い、全フレームの関節を保存する。見失った区間は欠損にする。"""
    return track_pose(WorkDir(work_dir), picks, backend, on_progress)


def detect_swings(
    work_dir: PathLike,
    hand: str,
    params: SwingParams | None = None,
    stroke: str = DEFAULT_STROKE,
    min_confidence: float = DETECTION_MIN_CONFIDENCE,
    overwrite: bool = False,
    on_progress: ProgressCallback | None = None,
    keep: list[SwingCandidate] | None = None,
    use_sound: bool = True,
) -> list[SwingCandidate]:
    """手首が速く動いた場面を探し、candidates.csv とコマ送り画像を作る。

    音声がある動画では、打った瞬間を打球音で決める（use_sound=False なら手首が最も速い時刻のまま）。
    keep に前回のラベル付きの場面を渡すと、新しい候補にラベルと時刻を引き継ぐ。
    """
    work = WorkDir(work_dir)
    if hand not in HANDS:
        raise StrokeAnalysisError(f"利き手は {' か '.join(HANDS)} で指定してください: {hand}")
    if work.candidates.exists() and not overwrite:
        raise StrokeAnalysisError(
            f"{work.candidates} があります。書き込んだラベルを消してやり直すときだけ --overwrite を付けてください"
        )
    params = params or get_stroke(stroke).swing_params
    pose = load_pose(work)
    speed = wrist_speed(pose, hand, min_confidence, params.smooth_window_sec, params.smooth_order)
    candidates = find_swings(speed, pose.fps, params)
    sounds = load_sounds(work, load_video_info(work).video_id) if use_sound else None
    if sounds is not None:
        candidates = refine_hits(candidates, sounds, speed, pose.fps, params)
    candidates = keep_labels(candidates, keep or [])
    write_contact_sheets(work, pose, candidates, on_progress)
    write_json(work.settings, {"hand": hand, "detection": asdict(params), "min_confidence": min_confidence})
    write_candidates(work.candidates, candidates)
    return candidates


def compute_metrics(
    work_dir: PathLike,
    hand: str | None = None,
    min_confidence: float = MIN_KEYPOINT_CONFIDENCE,
    stroke: str = DEFAULT_STROKE,
) -> list[SwingMetrics]:
    """ラベルを付けた場面の指標を計算する。hand を省くと、候補を探したときの利き手を使う。"""
    work, spec = WorkDir(work_dir), get_stroke(stroke)
    pose, scenes = load_pose(work), _labeled_scenes(work, spec)
    if hand is None:
        hand = read_json(work.require(work.settings, "detect"))["hand"]
    if hand not in HANDS:
        raise StrokeAnalysisError(f"利き手は {' か '.join(HANDS)} で指定してください: {hand}")
    results = [
        replace(spec.compute(pose, scene, hand, min_confidence), side=side)
        for scene, side in _with_sides(work, scenes)
    ]
    write_json(
        _metrics_path(work, spec),
        {
            "note": NOTE_2D,
            "stroke": spec.name,
            "hand": hand,
            "min_confidence": min_confidence,
            "inputs": _inputs(work, scenes),
            "scenes": [
                {
                    "id": r.id,
                    "side": r.side,
                    "peak_sec": r.peak_sec,
                    "values": {name: v if math.isfinite(v) else None for name, v in r.values.items()},
                }
                for r in results
            ],
        },
    )
    return results


def render_overlay(
    work_dir: PathLike,
    speed: float = 0.25,
    stroke: str = DEFAULT_STROKE,
    min_confidence: float = MIN_KEYPOINT_CONFIDENCE,
    on_progress: ProgressCallback | None = None,
    before_sec: float = OVERLAY_BEFORE_SEC,
    after_sec: float = OVERLAY_AFTER_SEC,
) -> list[Path]:
    """ラベルを付けた場面をつないだ、骨格付きのスロー動画を作る。手前側と奥側は別の動画にする。"""
    if not 0.05 <= speed <= 1:
        raise StrokeAnalysisError("速さは 0.05〜1 で指定してください")
    if not (0 <= before_sec <= 10 and 0 <= after_sec <= 10):
        raise StrokeAnalysisError("スロー動画の前後の秒数は 0〜10 で指定してください")
    work, spec = WorkDir(work_dir), get_stroke(stroke)
    pose, folder = load_pose(work), work.stroke_dir(spec.name)
    by_side: dict[str, list[SwingCandidate]] = {}
    for scene, side in _with_sides(work, _labeled_scenes(work, spec)):
        by_side.setdefault(side, []).append(scene)
    videos = [
        write_overlay(
            work,
            pose,
            scenes,
            label=spec.label if side == ALL_SIDES else f"{spec.label} {side}",
            output=folder / f"{spec.name}_slow{'' if side == ALL_SIDES else f'_{side}'}.mp4",
            speed=speed,
            min_confidence=min_confidence,
            hit_window_sec=spec.hit_window_sec,
            before_sec=before_sec,
            after_sec=after_sec,
            on_progress=on_progress,
        )
        for side, scenes in by_side.items()
    ]
    for old in folder.glob(f"{spec.name}_slow*.mp4"):  # 場面が無くなった側の、古い動画を残さない
        if old not in videos:
            old.unlink()
    return videos


def summarize(work_dir: PathLike, stroke: str = DEFAULT_STROKE) -> Summary:
    """場面ごとの CSV と、全体の中央値・四分位範囲の CSV を作る。"""
    work, spec = WorkDir(work_dir), get_stroke(stroke)
    data = read_json(work.require(_metrics_path(work, spec), "metrics"))
    if data["inputs"] != _inputs(work, _labeled_scenes(work, spec)):
        raise StrokeAnalysisError(
            "指標を計算した後に、candidates.csv か骨格推定の結果が変わっています。`stroke metrics` をやり直してください"
        )
    scenes = [
        SwingMetrics(
            s["id"], s["peak_sec"], {n: math.nan if v is None else v for n, v in s["values"].items()}, s["side"]
        )
        for s in data["scenes"]
    ]
    summary = summarize_scenes(spec.name, scenes, spec.metric_fields)
    folder = work.stroke_dir(spec.name)
    write_scene_csv(folder / "metrics.csv", scenes, spec.metric_fields)
    write_summary_csv(folder / "summary.csv", summary)
    return summary


def _metrics_path(work: WorkDir, spec: Stroke) -> Path:
    return work.stroke_dir(spec.name) / "metrics.json"


def _labeled_scenes(work: WorkDir, spec: Stroke) -> list[SwingCandidate]:
    work.require(work.candidates, "detect")
    candidates = read_candidates(work.candidates, spec.swing_params, load_video_info(work).duration_sec)
    scenes = [c for c in candidates if c.label == spec.label]
    if not scenes:
        raise StrokeAnalysisError(f"{work.candidates} の label 欄に {spec.label} と書いた行がありません")
    return scenes


def _with_sides(work: WorkDir, scenes: list[SwingCandidate]) -> list[tuple[SwingCandidate, str]]:
    ranges = load_ranges(work, load_video_info(work))
    return [(scene, side_at(ranges, scene.peak_sec)) for scene in scenes]


def _inputs(work: WorkDir, scenes: list[SwingCandidate]) -> dict:
    """計算に使った入力。古い指標を集計しないための照合に使う。"""
    return {
        "pose": file_digest(work.pose),
        "scenes": [{**asdict(scene), "side": side} for scene, side in _with_sides(work, scenes)],
    }
