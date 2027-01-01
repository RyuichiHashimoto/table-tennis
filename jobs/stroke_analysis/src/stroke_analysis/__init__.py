"""卓球の動画から、対象選手の打法ごとの姿勢を分析する関数。"""

from stroke_analysis.api import (
    compute_metrics,
    detect_swings,
    estimate_pose,
    list_players,
    prepare_video,
    render_overlay,
    summarize,
)
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.ranges import GameRange
from stroke_analysis.common.schemas import PlayerPick
from stroke_analysis.workflow import finish_match, start_match, track_match

__all__ = [
    "GameRange",
    "PlayerPick",
    "StrokeAnalysisError",
    "compute_metrics",
    "detect_swings",
    "estimate_pose",
    "finish_match",
    "list_players",
    "prepare_video",
    "render_overlay",
    "start_match",
    "summarize",
    "track_match",
]
