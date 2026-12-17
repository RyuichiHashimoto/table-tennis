"""動画分析結果の評価機能。"""

from table_tennis_backend.video_analysis.evaluation.ground_truth import load_ground_truth
from table_tennis_backend.video_analysis.evaluation.metrics import evaluate_predictions

__all__ = ["load_ground_truth", "evaluate_predictions"]
