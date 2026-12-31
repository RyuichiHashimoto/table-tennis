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
from stroke_analysis.common.schemas import PlayerPick

__all__ = [
    "PlayerPick",
    "StrokeAnalysisError",
    "compute_metrics",
    "detect_swings",
    "estimate_pose",
    "list_players",
    "prepare_video",
    "render_overlay",
    "summarize",
]
