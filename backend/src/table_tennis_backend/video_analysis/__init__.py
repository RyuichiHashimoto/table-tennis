"""未解析の卓球動画からラリー情報を生成する機能。"""

from table_tennis_backend.video_analysis.schemas import AnalysisResult
from table_tennis_backend.video_analysis.service import analyze_video

__all__ = ["AnalysisResult", "analyze_video"]
