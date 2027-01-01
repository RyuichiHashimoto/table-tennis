"""全員の骨格推定の実行と保存、対象選手の関節の取り出し。"""

from __future__ import annotations

import numpy as np

from stroke_analysis.common.backends import resolve_backend
from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.players import frame_at, load_pick
from stroke_analysis.common.schemas import (
    KEYPOINT_COUNT,
    FrameDetections,
    PlayerPick,
    PoseSequence,
    ProgressCallback,
    VideoInfo,
    true_runs,
)
from stroke_analysis.common.tracking import (
    COLOR_SIZE,
    MISSING,
    DetectionTable,
    box_iou,
    clothing_color,
    track_player,
)
from stroke_analysis.common.video import FrameReader, load_video_info
from stroke_analysis.common.workdir import WorkDir, replace_when_done

SAVE_INTERVAL_SEC = 120  # 骨格推定の途中の結果を保存する間隔（動画の秒数）
MIN_PICK_IOU = 0.5  # 番号を付けた枠と、同じ人とみなす重なり


def detect_ranges(
    work: WorkDir,
    info: VideoInfo,
    backend: PoseBackend,
    spans: list[tuple[int, int]],
    on_progress: ProgressCallback | None = None,
) -> DetectionTable:
    """[開始, 終了) のフレームの全員の骨格を推定する。済んだフレームは飛ばす。"""
    key = f"{info.video_id}|{backend.name}"
    loaded = _load_detections(work, key)
    if loaded is None:
        no_color = np.zeros((0, COLOR_SIZE), dtype=np.float32)
        table = DetectionTable([FrameDetections.empty()] * info.frame_count, [no_color] * info.frame_count)
        analyzed = np.zeros(info.frame_count, dtype=bool)
    else:
        table, analyzed = loaded

    wanted = np.zeros(info.frame_count, dtype=bool)
    for start, end in spans:
        wanted[start:end] = True
    wanted &= ~analyzed
    total, done = int(wanted.sum()), 0
    # 途中で止まっても続きから再開できるよう、一定の長さごとに保存する
    chunk = max(1, round(SAVE_INTERVAL_SEC * info.fps))
    with FrameReader(work.video) as reader:
        for run_start, run_end in true_runs(wanted):
            for start in range(run_start, run_end, chunk):
                end = min(start + chunk, run_end)
                for index, frame in reader.read_range(start, end):
                    found = backend.detect(frame)
                    colors = [clothing_color(frame, box) for box in found.boxes]
                    table.frames[index] = found
                    table.colors[index] = np.array(colors, dtype=np.float32).reshape(-1, COLOR_SIZE)
                    analyzed[index] = True
                    done += 1
                    if on_progress:
                        on_progress(done, total)
                if not analyzed[start:end].all():
                    raise StrokeAnalysisError(
                        f"動画を {start / info.fps:.0f} 秒付近から読めませんでした。"
                        "--overwrite を付けて、動画の変換からやり直してください"
                    )
                _save_detections(work, key, table, analyzed)
    return table


def _save_detections(work: WorkDir, key: str, table: DetectionTable, analyzed: np.ndarray) -> None:
    with replace_when_done(work.detections) as partial:
        np.savez(
            partial,
            key=key,
            analyzed=analyzed,
            counts=[len(f.boxes) for f in table.frames],
            boxes=np.concatenate([f.boxes for f in table.frames]).astype(np.float32),
            scores=np.concatenate([f.scores for f in table.frames]).astype(np.float32),
            keypoints=np.concatenate([f.keypoints for f in table.frames]).astype(np.float32),
            colors=np.concatenate(table.colors),
        )


def _load_detections(work: WorkDir, key: str) -> tuple[DetectionTable, np.ndarray] | None:
    """同じ動画と同じモデルの結果が保存してあれば、推定が済んだフレームの印と一緒に読む。"""
    if not work.detections.exists():
        return None
    with np.load(work.detections) as data:
        if str(data["key"]) != key:
            return None
        counts = data["counts"]
        # 印が無いのは、動画全体をまとめて推定していた版の結果
        analyzed = data["analyzed"] if "analyzed" in data else np.ones(len(counts), dtype=bool)
        cuts = np.cumsum(counts)[:-1]
        boxes, scores, keypoints, colors = (
            np.split(data[name], cuts) for name in ("boxes", "scores", "keypoints", "colors")
        )
    return DetectionTable([FrameDetections(*row) for row in zip(boxes, scores, keypoints)], colors), analyzed


def load_detections(work: WorkDir, info: VideoInfo) -> DetectionTable:
    """`stroke start` で推定した結果を読む。"""
    work.require(work.detections, "start")
    with np.load(work.detections) as data:
        key = str(data["key"])
    if not key.startswith(f"{info.video_id}|"):
        raise StrokeAnalysisError("骨格推定の結果が変換前の動画のものです。`stroke start` からやり直してください")
    return _load_detections(work, key)[0]


def resolve_picks(
    work: WorkDir, info: VideoInfo, table: DetectionTable, picks: list[PlayerPick]
) -> list[tuple[int, int]]:
    """利用者の指定を（フレーム、検出の番号）にする。写っていない（0番）なら番号は MISSING。"""
    anchors = []
    for pick in picks:
        if pick.number == 0:
            anchors.append((frame_at(info, pick.time_sec), MISSING))
            continue
        frame, box = load_pick(work, info, pick)
        boxes = table.frames[frame].boxes
        overlaps = box_iou(np.array(box), boxes) if len(boxes) else np.zeros(1)
        if overlaps.max() < MIN_PICK_IOU:
            raise StrokeAnalysisError(
                f"{pick.time_sec:g} 秒の {pick.number} 番の人が、骨格推定の結果に見つかりません。"
                "`stroke players` をやり直すか、別の時刻で選んでください"
            )
        anchors.append((frame, int(overlaps.argmax())))
    if len({frame for frame, _ in anchors}) != len(anchors):
        raise StrokeAnalysisError("同じ時刻の選手を2回指定しています")
    return anchors


def track_pose(
    work: WorkDir,
    picks: list[PlayerPick],
    backend: str | PoseBackend,
    on_progress: ProgressCallback | None = None,
) -> PoseSequence:
    if not picks:
        raise StrokeAnalysisError("選手を1人以上指定してください（例: --pick 12.0:3）")
    info = load_video_info(work)
    for pick in picks:  # 重い処理の前に、指定の誤りを見つける
        if pick.number:
            load_pick(work, info, pick)
    table = detect_ranges(work, info, resolve_backend(backend), [(0, info.frame_count)], on_progress)
    people = track_player(table, resolve_picks(work, info, table, picks), info.fps)
    pose = build_pose(info, table, people)
    save_pose(work, info, pose)
    return pose


def build_pose(info: VideoInfo, table: DetectionTable, people: np.ndarray) -> PoseSequence:
    """各フレームの検出の番号から、対象選手の関節を取り出す。"""
    pose = PoseSequence(
        fps=info.fps,
        keypoints=np.full((info.frame_count, KEYPOINT_COUNT, 2), np.nan),
        confidence=np.zeros((info.frame_count, KEYPOINT_COUNT)),
        boxes=np.full((info.frame_count, 4), np.nan),
    )
    for index in np.flatnonzero(people != MISSING):
        found, person = table.frames[index], people[index]
        pose.keypoints[index] = found.keypoints[person, :, :2]
        pose.confidence[index] = found.keypoints[person, :, 2]
        pose.boxes[index] = found.boxes[person]
    return pose


def save_pose(work: WorkDir, info: VideoInfo, pose: PoseSequence) -> None:
    with replace_when_done(work.pose) as partial:
        np.savez_compressed(
            partial,
            video_id=info.video_id,
            fps=pose.fps,
            keypoints=pose.keypoints,
            confidence=pose.confidence,
            boxes=pose.boxes,
        )


def load_pose(work: WorkDir) -> PoseSequence:
    info = load_video_info(work)
    work.require(work.pose, "pose")
    with np.load(work.pose) as data:
        if str(data["video_id"]) != info.video_id:
            raise StrokeAnalysisError("pose.npz は変換前の動画の結果です。`stroke players` からやり直してください")
        return PoseSequence(float(data["fps"]), data["keypoints"], data["confidence"], data["boxes"])
