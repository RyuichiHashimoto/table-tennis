"""打法ごとのフォルダが用意する項目。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from stroke_analysis.common.config import SwingParams
from stroke_analysis.common.schemas import MetricField, PoseSequence, SwingCandidate, SwingMetrics


@dataclass(frozen=True)
class Stroke:
    name: str  # コマンドと出力フォルダの名前
    label: str  # candidates.csv のラベル
    swing_params: SwingParams
    hit_window_sec: float  # 「打つ瞬間」とみなす、ピークの前後の秒数
    metric_fields: list[MetricField]
    # (関節, 場面, 利き手, 信頼度の下限) から指標を計算する
    compute: Callable[[PoseSequence, SwingCandidate, str, float], SwingMetrics]
