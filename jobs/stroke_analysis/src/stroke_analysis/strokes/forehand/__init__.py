"""フォアハンド固有の処理。"""

from stroke_analysis.strokes.base import Stroke
from stroke_analysis.strokes.forehand import config
from stroke_analysis.strokes.forehand.metrics import METRIC_FIELDS, compute

FOREHAND = Stroke(
    name=config.NAME,
    label=config.LABEL,
    swing_params=config.SWING_PARAMS,
    hit_window_sec=config.HIT_WINDOW_SEC,
    metric_fields=METRIC_FIELDS,
    compute=compute,
)
