"""骨格推定の部品が守る形。別のモデルに替えるときは、この形のクラスを作る。"""

from __future__ import annotations

from typing import Protocol

import numpy as np

from stroke_analysis.common.schemas import FrameDetections


class PoseBackend(Protocol):
    # モデルと設定を表す名前。保存した骨格推定の結果を使い回せるかの判断に使う
    name: str

    def detect(self, frame: np.ndarray) -> FrameDetections:
        """BGR 画像に写っている全員の枠と、COCO の17関節（画像上のピクセル座標）を返す。"""
        ...
