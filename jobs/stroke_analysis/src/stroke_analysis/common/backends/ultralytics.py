"""Ultralytics YOLO を OpenVINO で動かす骨格推定。Ultralytics は AGPL-3.0。"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from stroke_analysis.common.config import DATA_DIR, MODEL_DIR
from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.schemas import FrameDetections

DEFAULT_MODEL = "yolo26m-pose"
IMAGE_WIDTH = 960
DETECTION_CONFIDENCE = 0.25
STRIDE = 32  # モデルの入力の縦横は、この倍数にする


def disable_telemetry(offline: bool) -> None:
    """利用状況の送信と、実行中の自動インストールを止める。ultralytics の読み込みより前に呼ぶ。"""
    config_dir = DATA_DIR / ".ultralytics"  # 個人の設定ファイルを書き換えない
    config_dir.mkdir(parents=True, exist_ok=True)
    os.environ["YOLO_CONFIG_DIR"] = str(config_dir)
    os.environ["YOLO_AUTOINSTALL"] = "false"
    os.environ["OPENVINO_TELEMETRY_OPTOUT"] = "1"
    if offline:
        os.environ["YOLO_OFFLINE"] = "true"

    from ultralytics import settings

    settings.update({"sync": False})

    from ultralytics.utils.events import events

    events.enabled = False


class UltralyticsBackend:
    def __init__(self, model: str = DEFAULT_MODEL, image_width: int = IMAGE_WIDTH, model_dir: Path = MODEL_DIR) -> None:
        self.name = f"ultralytics/{model}/{image_width}"
        self._model_name = model
        self._image_width = image_width
        self._model_dir = model_dir
        self._model = None
        self._shape: tuple[int, int] | None = None

    def detect(self, frame: np.ndarray) -> FrameDetections:
        if self._model is None or self._shape != frame.shape[:2]:
            self._load(frame.shape[:2])
        result = self._model.predict(
            frame, imgsz=list(self._input_size), conf=DETECTION_CONFIDENCE, classes=[0], device="cpu", verbose=False
        )[0]
        if len(result.boxes) == 0:
            return FrameDetections.empty()
        return FrameDetections(
            boxes=result.boxes.xyxy.cpu().numpy(),
            scores=result.boxes.conf.cpu().numpy(),
            keypoints=result.keypoints.data.cpu().numpy(),
        )

    def _load(self, shape: tuple[int, int]) -> None:
        """動画の縦横比に合わせたモデルを用意する。初回だけ重みを取得して変換する。"""
        # 縦長の動画でも計算量が同じになるよう、長い辺を image_width に合わせる
        scale = self._image_width / max(shape)
        height, width = (max(STRIDE, -(-round(side * scale) // STRIDE) * STRIDE) for side in shape)
        self._input_size = (height, width)
        exported = self._model_dir / f"{self._model_name}-{height}x{width}_openvino_model"
        disable_telemetry(offline=exported.exists())

        from ultralytics import YOLO

        if not exported.exists():
            self._model_dir.mkdir(parents=True, exist_ok=True)
            weights = self._model_dir / f"{self._model_name}.pt"
            try:
                created = YOLO(str(weights)).export(format="openvino", imgsz=[height, width], verbose=False)
            except Exception as exc:
                raise StrokeAnalysisError(
                    f"モデル {self._model_name} を用意できませんでした。初回はインターネット接続が必要です: {exc}"
                ) from exc
            Path(created).rename(exported)
        self._model = YOLO(str(exported), task="pose")
        self._shape = shape
