"""ポイント判定方式。"""

from table_tennis_backend.video_analysis.judges.base import PointJudge
from table_tennis_backend.video_analysis.judges.llm import LLMPointJudge
from table_tennis_backend.video_analysis.judges.vision import VisionPointJudge

__all__ = ["PointJudge", "LLMPointJudge", "VisionPointJudge"]
