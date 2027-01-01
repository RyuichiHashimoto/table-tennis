"""試合1本を3つのコマンドで分析する流れ。間に、利用者による選手と打法の確認が入る。"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np

from stroke_analysis import api
from stroke_analysis.common.backends import DEFAULT_BACKEND, resolve_backend
from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.candidates import read_candidates, write_candidates
from stroke_analysis.common.config import OVERLAY_AFTER_SEC, OVERLAY_BEFORE_SEC, SwingParams
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.players import write_detected_players
from stroke_analysis.common.pose import build_pose, detect_ranges, load_detections, resolve_picks, save_pose
from stroke_analysis.common.ranges import GameRange, format_time, frame_span, load_ranges, save_ranges
from stroke_analysis.common.review import (
    ReviewPoint,
    best_selection_second,
    conflicting_picks,
    find_review_points,
)
from stroke_analysis.common.schemas import (
    HIT_BY_USER,
    PlayerPick,
    ProgressCallback,
    Summary,
    SwingCandidate,
    VideoInfo,
)
from stroke_analysis.common.tracking import MISSING, DetectionTable, track_player
from stroke_analysis.common.video import load_video_info
from stroke_analysis.common.workdir import WorkDir, read_json, write_json
from stroke_analysis.strokes import DEFAULT_STROKE, get_stroke

MAX_REVIEW_IMAGES = 10


@dataclass(frozen=True)
class SelectionImage:
    game: GameRange
    time_sec: float
    path: Path
    reason: str


@dataclass
class TrackResult:
    coverage: list[tuple[GameRange, float | None]] = field(default_factory=list)  # 指定がまだ無い範囲は None
    images: list[SelectionImage] = field(default_factory=list)  # 次に確かめてほしい画像
    remaining: int = 0  # 枚数の上限で出さなかった所
    warnings: list[str] = field(default_factory=list)
    candidates: list[SwingCandidate] = field(default_factory=list)


@dataclass
class FinishResult:
    summary: Summary
    videos: list[Path]
    added: list[SwingCandidate]


def start_match(
    input_path: str | Path,
    work_dir: str | Path,
    ranges: list[GameRange],
    backend: str | PoseBackend = DEFAULT_BACKEND,
    overwrite: bool = False,
    on_convert: ProgressCallback | None = None,
    on_detect: ProgressCallback | None = None,
) -> list[SelectionImage]:
    """動画を変換し、範囲内の全員の骨格を推定して、ゲームごとに選手を選ぶ画像を1枚作る。"""
    info = api.prepare_video(input_path, work_dir, overwrite=overwrite, on_progress=on_convert)
    work = WorkDir(work_dir)
    ranges = save_ranges(work, info, ranges)
    spans = [frame_span(game, info) for game in ranges]
    table = detect_ranges(work, info, resolve_backend(backend), spans, on_detect)
    images = []
    for game, (first, end) in zip(ranges, spans):
        part = _part(table, first, end)
        second = best_selection_second(part, info.fps, info.height, first, game.side == "near")
        if second is not None:
            images.append(_selection_image(work, info, table, game, second, "選手を選ぶ画像"))
    if not images:
        raise StrokeAnalysisError("指定した範囲に人が見つかりません。範囲の時刻を確かめてください")
    return images


def track_match(
    work_dir: str | Path,
    hand: str | None = None,
    picks: list[PlayerPick] | None = None,
    stroke: str = DEFAULT_STROKE,
    on_progress: ProgressCallback | None = None,
    use_sound: bool = True,
) -> TrackResult:
    """選手を追い、確かめてほしい画像と、スイングの候補を作る。指定は前回までの分に追加される。"""
    work = WorkDir(work_dir)
    info = load_video_info(work)
    ranges = load_ranges(work, info)
    if not ranges:
        raise StrokeAnalysisError("分析する範囲がありません。先に `stroke start` を実行してください")
    table = load_detections(work, info)
    saved_hand, saved_picks = _load_choices(work, info)
    hand = hand or saved_hand
    if hand is None:
        raise StrokeAnalysisError("利き手を --hand right か --hand left で指定してください")

    def in_ranges(pick: PlayerPick) -> bool:
        return any(game.start_sec <= pick.time_sec <= game.end_sec for game in ranges)

    for pick in picks or []:
        if not in_ranges(pick):
            raise StrokeAnalysisError(f"{format_time(pick.time_sec)} は、指定した範囲に入っていません")
    by_time = {pick.time_sec: pick for pick in [*saved_picks, *(picks or [])]}  # 同じ時刻は新しい指定を使う
    # 範囲を変えた後に残った、範囲の外の古い指定は使わない
    chosen = [pick for _, pick in sorted(by_time.items()) if in_ranges(pick)]
    if not any(pick.number for pick in chosen):
        raise StrokeAnalysisError("選手を1回以上指定してください（例: --pick 0:45:3）")
    anchors = resolve_picks(work, info, table, chosen)

    people = np.full(info.frame_count, MISSING)
    result = TrackResult()
    points: list[tuple[GameRange, ReviewPoint]] = []
    for game in ranges:
        first, end = frame_span(game, info)
        inside = [i for i, (frame, _) in enumerate(anchors) if first <= frame < end]
        local = [(anchors[i][0] - first, anchors[i][1]) for i in inside]
        part = _part(table, first, end)
        if all(person == MISSING for _, person in local):
            result.coverage.append((game, None))
            absent = [chosen[i].time_sec for i in inside]
            second = best_selection_second(part, info.fps, info.height, first, game.side == "near", absent)
            if second is not None:
                result.images.append(_selection_image(work, info, table, game, second, "選手を選ぶ画像"))
            continue
        found = track_player(part, local, info.fps)
        people[first:end] = found
        result.coverage.append((game, float((found != MISSING).mean())))
        points += [(game, point) for point in find_review_points(part, found, local, info.fps, first)]
        for a, b in conflicting_picks(part, local):
            one, other = chosen[inside[a]], chosen[inside[b]]
            result.warnings.append(
                f"{format_time(one.time_sec)} の {one.number} 番と {format_time(other.time_sec)} の "
                f"{other.number} 番は、服の色が違います。同じ人か確かめてください"
            )

    params = get_stroke(stroke).swing_params
    old = read_candidates(work.candidates, params, info.duration_sec) if work.candidates.exists() else []
    save_pose(work, info, build_pose(info, table, people))
    write_json(
        work.choices,
        {
            "video_id": info.video_id,
            "hand": hand,
            "picks": [{"time_sec": pick.time_sec, "number": pick.number} for pick in chosen],
        },
    )
    points.sort(key=lambda item: -item[1].duration_sec)
    limit = max(0, MAX_REVIEW_IMAGES - len(result.images))  # まだ選手を選んでいないゲームを先に確かめる
    result.remaining = max(0, len(points) - limit)
    for game, point in sorted(points[:limit], key=lambda item: item[1].time_sec):
        reason = f"{point.reason}（約{point.duration_sec:.0f}秒間）"
        result.images.append(_selection_image(work, info, table, game, point.time_sec, reason))

    labeled = [scene for scene in old if scene.label]
    result.candidates = api.detect_swings(
        work_dir, hand, stroke=stroke, overwrite=True, on_progress=on_progress, keep=labeled, use_sound=use_sound
    )
    if labeled:
        result.warnings.append("候補を探し直したため、番号が変わった可能性があります。書いてあったラベルは引き継ぎました")
    return result


def finish_match(
    work_dir: str | Path,
    ids: list[int] | None = None,
    added_times: list[float] | None = None,
    stroke: str = DEFAULT_STROKE,
    speed: float = 0.25,
    on_progress: ProgressCallback | None = None,
    before_sec: float = OVERLAY_BEFORE_SEC,
    after_sec: float = OVERLAY_AFTER_SEC,
    include: list[int] | None = None,
    exclude: list[int] | None = None,
    hits: dict[int, float] | None = None,
) -> FinishResult:
    """番号でラベルを付け、指標、集計、スロー動画を作る。

    ids を渡すと、その番号だけがこの打法になる。省くと candidates.csv のラベルをそのまま使う。
    include と exclude は、今の選択に番号を足し引きする。hits は {番号: 打った瞬間の秒} で打点を直す。
    """
    work, spec = WorkDir(work_dir), get_stroke(stroke)
    work.require(work.candidates, "track")
    info = load_video_info(work)
    params = spec.swing_params
    candidates = read_candidates(work.candidates, params, info.duration_sec)
    hits = hits or {}
    unknown = sorted({*(ids or []), *(include or []), *(exclude or []), *hits} - {c.id for c in candidates})
    if unknown:
        raise StrokeAnalysisError(f"候補に無い番号です: {', '.join(map(str, unknown))}")
    chosen = {c.id for c in candidates if c.label == spec.label} if ids is None else set(ids)
    chosen = (chosen | set(include or [])) - set(exclude or [])
    updated = [
        replace(c, label=spec.label if c.id in chosen else "" if c.label == spec.label else c.label)
        for c in candidates
    ]
    updated = [_with_hit(c, hits[c.id], info, params) if c.id in hits else c for c in updated]
    changed = updated != candidates
    candidates = updated
    added = []
    for peak in added_times or []:
        new_id = max((c.id for c in candidates), default=0) + 1
        scene = _with_hit(SwingCandidate(new_id, peak, peak, peak, spec.label), peak, info, params)
        candidates.append(scene)
        added.append(scene)
    if changed or added:
        write_candidates(work.candidates, sorted(candidates, key=lambda c: c.peak_sec))
    api.compute_metrics(work_dir, stroke=stroke)
    summary = api.summarize(work_dir, stroke)
    videos = api.render_overlay(
        work_dir, speed, stroke, on_progress=on_progress, before_sec=before_sec, after_sec=after_sec
    )
    return FinishResult(summary, videos, added)


def _with_hit(scene: SwingCandidate, hit: float, info: VideoInfo, params: SwingParams) -> SwingCandidate:
    """利用者が指定した時刻を打点にし、場面の開始と終了も合わせる。"""
    if hit > info.duration_sec:
        raise StrokeAnalysisError(f"時刻が動画の長さを超えています: {format_time(hit)}")
    return replace(
        scene,
        start_sec=max(0.0, hit - params.before_sec),
        peak_sec=hit,
        end_sec=min(info.duration_sec, hit + params.after_sec),
        hit_by=HIT_BY_USER,
    )


def _part(table: DetectionTable, first: int, end: int) -> DetectionTable:
    return DetectionTable(table.frames[first:end], table.colors[first:end])


def _selection_image(
    work: WorkDir, info: VideoInfo, table: DetectionTable, game: GameRange, time_sec: float, reason: str
) -> SelectionImage:
    index = min(round(time_sec * info.fps), info.frame_count - 1)
    write_detected_players(work, info, time_sec, index, table.frames[index])
    return SelectionImage(game, time_sec, work.players(time_sec, ".jpg"), reason)


def _load_choices(work: WorkDir, info: VideoInfo) -> tuple[str | None, list[PlayerPick]]:
    if work.choices.exists():
        data = read_json(work.choices)
        if data["video_id"] == info.video_id:
            return data["hand"], [PlayerPick(**pick) for pick in data["picks"]]
    return None, []
