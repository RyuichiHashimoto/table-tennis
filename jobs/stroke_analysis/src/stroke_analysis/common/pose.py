"""全員の骨格推定の実行と保存、対象選手の関節の取り出し。"""

from __future__ import annotations

import numpy as np

from stroke_analysis.common.backends import resolve_backend
from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.players import load_pick
from stroke_analysis.common.schemas import (
    KEYPOINT_COUNT,
    FrameDetections,
    PlayerPick,
    PoseSequence,
    ProgressCallback,
    VideoInfo,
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

MIN_PICK_IOU = 0.5  # 番号を付けた枠と、同じ人とみなす重なり


def _detect_all(
    work: WorkDir, info: VideoInfo, backend: PoseBackend, on_progress: ProgressCallback | None
) -> DetectionTable:
    table = DetectionTable([], [])
    with FrameReader(work.video) as reader:
        for index, frame in reader.read_range(0, info.frame_count):
            found = backend.detect(frame)
            table.frames.append(found)
            colors = [clothing_color(frame, box) for box in found.boxes]
            table.colors.append(np.array(colors, dtype=np.float32).reshape(-1, COLOR_SIZE))
            if on_progress:
                on_progress(index + 1, info.frame_count)
    if len(table.frames) != info.frame_count:
        raise StrokeAnalysisError(
            f"動画を最後まで読めませんでした（{len(table.frames)}/{info.frame_count} フレーム）。"
            "`stroke prepare` を --overwrite 付きでやり直してください"
        )
    return table


def _save_detections(work: WorkDir, key: str, table: DetectionTable) -> None:
    with replace_when_done(work.detections) as partial:
        np.savez_compressed(
            partial,
            key=key,
            counts=[len(f.boxes) for f in table.frames],
            boxes=np.concatenate([f.boxes for f in table.frames]).astype(np.float32),
            scores=np.concatenate([f.scores for f in table.frames]).astype(np.float32),
            keypoints=np.concatenate([f.keypoints for f in table.frames]).astype(np.float32),
            colors=np.concatenate(table.colors),
        )


def _load_detections(work: WorkDir, key: str) -> DetectionTable | None:
    """同じ動画と同じモデルの結果が保存してあれば読む。"""
    if not work.detections.exists():
        return None
    with np.load(work.detections) as data:
        if str(data["key"]) != key:
            return None
        cuts = np.cumsum(data["counts"])[:-1]
        boxes, scores, keypoints, colors = (
            np.split(data[name], cuts) for name in ("boxes", "scores", "keypoints", "colors")
        )
    return DetectionTable([FrameDetections(*row) for row in zip(boxes, scores, keypoints)], colors)


def track_pose(
    work: WorkDir,
    picks: list[PlayerPick],
    backend: str | PoseBackend,
    on_progress: ProgressCallback | None = None,
) -> PoseSequence:
    if not picks:
        raise StrokeAnalysisError("選手を1人以上指定してください（例: --pick 12.0:3）")
    info = load_video_info(work)
    chosen = [(pick, *load_pick(work, info, pick)) for pick in picks]  # 重い処理の前に、指定の誤りを見つける
    if len({frame for _, frame, _ in chosen}) != len(chosen):
        raise StrokeAnalysisError("同じ時刻の選手を2回指定しています")

    backend = resolve_backend(backend)
    key = f"{info.video_id}|{backend.name}"
    table = _load_detections(work, key)
    if table is None:
        table = _detect_all(work, info, backend, on_progress)
        _save_detections(work, key, table)

    anchors = []
    for pick, frame, box in chosen:
        boxes = table.frames[frame].boxes
        overlaps = box_iou(np.array(box), boxes) if len(boxes) else np.zeros(1)
        if overlaps.max() < MIN_PICK_IOU:
            raise StrokeAnalysisError(
                f"{pick.time_sec:g} 秒の {pick.number} 番の人が、骨格推定の結果に見つかりません。"
                "`stroke players` をやり直すか、別の時刻で選んでください"
            )
        anchors.append((frame, int(overlaps.argmax())))

    people = track_player(table, anchors, info.fps)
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
    with replace_when_done(work.pose) as partial:
        np.savez_compressed(
            partial,
            video_id=info.video_id,
            fps=pose.fps,
            keypoints=pose.keypoints,
            confidence=pose.confidence,
            boxes=pose.boxes,
        )
    return pose


def load_pose(work: WorkDir) -> PoseSequence:
    info = load_video_info(work)
    work.require(work.pose, "pose")
    with np.load(work.pose) as data:
        if str(data["video_id"]) != info.video_id:
            raise StrokeAnalysisError("pose.npz は変換前の動画の結果です。`stroke players` からやり直してください")
        return PoseSequence(float(data["fps"]), data["keypoints"], data["confidence"], data["boxes"])
