"""使える打法の一覧。打法を増やすときは、フォルダを作ってここに登録する。"""

from __future__ import annotations

from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.strokes.base import Stroke
from stroke_analysis.strokes.forehand import FOREHAND

STROKES: dict[str, Stroke] = {FOREHAND.name: FOREHAND}
DEFAULT_STROKE = FOREHAND.name


def get_stroke(name: str) -> Stroke:
    if name not in STROKES:
        raise StrokeAnalysisError(f"打法 {name} はありません（使えるもの: {', '.join(STROKES)}）")
    return STROKES[name]
