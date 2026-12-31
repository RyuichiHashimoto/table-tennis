"""骨格推定の部品を名前で選ぶ。"""

from __future__ import annotations

from stroke_analysis.common.backends.base import PoseBackend
from stroke_analysis.common.errors import StrokeAnalysisError

DEFAULT_BACKEND = "ultralytics"
BACKEND_NAMES = (DEFAULT_BACKEND,)


def resolve_backend(backend: str | PoseBackend) -> PoseBackend:
    if not isinstance(backend, str):
        return backend
    if backend == DEFAULT_BACKEND:
        # 読み込みが重いので、使うときにだけ読み込む
        from stroke_analysis.common.backends.ultralytics import UltralyticsBackend

        return UltralyticsBackend()
    raise StrokeAnalysisError(f"骨格推定の部品 {backend} はありません（使えるもの: {', '.join(BACKEND_NAMES)}）")
