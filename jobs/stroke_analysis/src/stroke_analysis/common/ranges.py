"""分析する時間の範囲（ゲームごと）と、選手の立ち位置。"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import VideoInfo
from stroke_analysis.common.workdir import WorkDir, read_json, write_json

SIDES = {"near": "手前側", "far": "奥側"}
ALL_SIDES = "all"  # 範囲を指定せずに分析したとき


@dataclass(frozen=True)
class GameRange:
    side: str
    start_sec: float
    end_sec: float


def parse_time(text: str) -> float:
    """「275」「4:35」「1:04:35.5」を秒にする。"""
    parts = text.strip().split(":")
    if not 1 <= len(parts) <= 3:
        raise ValueError(text)
    seconds = 0.0
    for part in parts:
        value = float(part)
        if not 0 <= value < float("inf"):
            raise ValueError(text)
        seconds = seconds * 60 + value
    return seconds


def format_time(seconds: float) -> str:
    """秒を「4:35」の形にする。端数があれば「4:35.5」のように付ける。"""
    tenths = round(seconds * 10)
    minutes, rest = divmod(tenths, 600)
    whole, fraction = divmod(rest, 10)
    return f"{minutes}:{whole:02d}" + (f".{fraction}" if fraction else "")


def save_ranges(work: WorkDir, info: VideoInfo, ranges: list[GameRange]) -> list[GameRange]:
    if not ranges:
        raise StrokeAnalysisError("分析する範囲を指定してください（例: --range near=0:30-4:30）")
    ordered: list[GameRange] = []
    for game in sorted(ranges, key=lambda r: r.start_sec):
        text = f"{format_time(game.start_sec)}-{format_time(game.end_sec)}"
        if game.side not in SIDES:
            raise StrokeAnalysisError(f"立ち位置は near（手前側）か far（奥側）で指定してください: {game.side}")
        if game.start_sec >= game.end_sec or game.start_sec >= info.duration_sec:
            raise StrokeAnalysisError(f"範囲が正しくありません: {text}（動画は {format_time(info.duration_sec)} まで）")
        if ordered and game.start_sec < ordered[-1].end_sec:
            raise StrokeAnalysisError(f"範囲が重なっています: {text}")
        ordered.append(GameRange(game.side, game.start_sec, min(game.end_sec, info.duration_sec)))
    write_json(work.ranges, {"video_id": info.video_id, "ranges": [asdict(r) for r in ordered]})
    return ordered


def load_ranges(work: WorkDir, info: VideoInfo) -> list[GameRange]:
    """範囲を指定していなければ空。"""
    if not work.ranges.exists():
        return []
    data = read_json(work.ranges)
    if data["video_id"] != info.video_id:
        raise StrokeAnalysisError("ranges.json は変換前の動画の設定です。`stroke start` からやり直してください")
    return [GameRange(**r) for r in data["ranges"]]


def frame_span(game: GameRange, info: VideoInfo) -> tuple[int, int]:
    """範囲を [開始, 終了) のフレームの番号にする。"""
    start = min(round(game.start_sec * info.fps), info.frame_count - 1)
    return start, max(start + 1, min(round(game.end_sec * info.fps), info.frame_count))


def side_at(ranges: list[GameRange], time_sec: float) -> str:
    if not ranges:
        return ALL_SIDES
    for game in ranges:
        if game.start_sec <= time_sec <= game.end_sec:
            return game.side
    raise StrokeAnalysisError(f"{format_time(time_sec)} の場面は、指定した範囲に入っていません")
