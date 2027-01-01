"""指定した時刻の人物に番号を付け、利用者が選べるようにする。"""

from __future__ import annotations

from dataclasses import asdict

import cv2
import numpy as np

from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.drawing import HIGHLIGHT_COLOR, draw_text
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import FrameDetections, PlayerBox, PlayerPick, VideoInfo
from stroke_analysis.common.video import FrameReader, load_video_info
from stroke_analysis.common.workdir import WorkDir, read_json, replace_when_done, write_json


def frame_at(info: VideoInfo, time_sec: float) -> int:
    if not 0 <= time_sec <= info.duration_sec:
        raise StrokeAnalysisError(f"時刻は 0〜{info.duration_sec:.2f} 秒で指定してください: {time_sec}")
    return min(round(time_sec * info.fps), info.frame_count - 1)


def write_players(work: WorkDir, time_sec: float, backend: PoseBackend) -> list[PlayerBox]:
    info = load_video_info(work)
    index = frame_at(info, time_sec)
    frame = _read_frame(work, index)
    return _write(work, info, time_sec, index, frame, backend.detect(frame))


def write_detected_players(
    work: WorkDir, info: VideoInfo, time_sec: float, index: int, detections: FrameDetections
) -> list[PlayerBox]:
    """保存してある骨格推定の結果を使って、番号を付けた画像を作る。"""
    return _write(work, info, time_sec, index, _read_frame(work, index), detections)


def _read_frame(work: WorkDir, index: int) -> np.ndarray:
    with FrameReader(work.video) as reader:
        for _, frame in reader.read_range(index, index + 1):
            return frame
    raise StrokeAnalysisError(f"{index} 番目のフレームを読めません: {work.video}")


def _write(
    work: WorkDir, info: VideoInfo, time_sec: float, index: int, frame: np.ndarray, detections: FrameDetections
) -> list[PlayerBox]:
    order = sorted(range(len(detections.boxes)), key=lambda i: detections.boxes[i][0])  # 左から順に番号を付ける
    players = [
        PlayerBox(number, tuple(float(v) for v in detections.boxes[i]), float(detections.scores[i]))
        for number, i in enumerate(order, start=1)
    ]

    text_height = max(14, info.height // 40)
    for player in players:
        x1, y1, x2, y2 = (round(v) for v in player.box)
        cv2.rectangle(frame, (x1, y1), (x2, y2), HIGHLIGHT_COLOR, 2)
    for player in players:  # 枠の線で番号が隠れないよう、番号は後から描く
        x1, y1 = round(player.box[0]), round(player.box[1])
        draw_text(frame, str(player.number), (x1, y1 - 2 * text_height), text_height, HIGHLIGHT_COLOR)
    with replace_when_done(work.players(time_sec, ".jpg")) as partial:
        if not cv2.imwrite(str(partial), frame):
            raise StrokeAnalysisError(f"画像を保存できません: {partial}")
    write_json(
        work.players(time_sec, ".json"),
        {"video_id": info.video_id, "frame": index, "players": [asdict(p) for p in players]},
    )
    return players


def load_pick(work: WorkDir, info: VideoInfo, pick: PlayerPick) -> tuple[int, tuple[float, ...]]:
    """指定された選手の、フレーム番号と枠を返す。"""
    path = work.require(work.players(pick.time_sec, ".json"), f"players {work.path} --time {pick.time_sec:g}")
    data = read_json(path)
    if data["video_id"] != info.video_id:
        raise StrokeAnalysisError(f"{path} は変換前の動画の結果です。`stroke players` をやり直してください")
    for player in data["players"]:
        if player["number"] == pick.number:
            return data["frame"], tuple(player["box"])
    raise StrokeAnalysisError(f"{pick.time_sec:g} 秒の画像に {pick.number} 番の人はいません")
