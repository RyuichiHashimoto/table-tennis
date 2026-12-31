"""画像への骨格と文字の描き込み。日本語フォントが無い環境でも同じ表示になるよう、文字は英数字だけにする。"""

from __future__ import annotations

import cv2
import numpy as np

from stroke_analysis.common import schemas as k

LEFT_COLOR = (255, 160, 60)  # 青（左半身）
RIGHT_COLOR = (60, 140, 255)  # 橙（右半身）
CENTER_COLOR = (230, 230, 230)
HIGHLIGHT_COLOR = (0, 255, 255)

BONES = [
    (k.LEFT_SHOULDER, k.LEFT_ELBOW, LEFT_COLOR), (k.LEFT_ELBOW, k.LEFT_WRIST, LEFT_COLOR),
    (k.LEFT_HIP, k.LEFT_KNEE, LEFT_COLOR), (k.LEFT_KNEE, k.LEFT_ANKLE, LEFT_COLOR),
    (k.RIGHT_SHOULDER, k.RIGHT_ELBOW, RIGHT_COLOR), (k.RIGHT_ELBOW, k.RIGHT_WRIST, RIGHT_COLOR),
    (k.RIGHT_HIP, k.RIGHT_KNEE, RIGHT_COLOR), (k.RIGHT_KNEE, k.RIGHT_ANKLE, RIGHT_COLOR),
    (k.LEFT_SHOULDER, k.RIGHT_SHOULDER, CENTER_COLOR), (k.LEFT_HIP, k.RIGHT_HIP, CENTER_COLOR),
    (k.LEFT_SHOULDER, k.LEFT_HIP, CENTER_COLOR), (k.RIGHT_SHOULDER, k.RIGHT_HIP, CENTER_COLOR),
]  # fmt: skip


def draw_skeleton(image: np.ndarray, points: np.ndarray) -> None:
    """欠損（NaN）の関節と、それにつながる線は描かない。"""
    thickness = max(2, image.shape[0] // 360)
    for a, b, color in BONES:
        if np.isfinite(points[[a, b]]).all():
            cv2.line(image, _pixel(points[a]), _pixel(points[b]), color, thickness, cv2.LINE_AA)
    for point in points[k.LEFT_SHOULDER :]:
        if np.isfinite(point).all():
            cv2.circle(image, _pixel(point), thickness + 1, CENTER_COLOR, -1, cv2.LINE_AA)


def draw_text(image: np.ndarray, text: str, origin: tuple[int, int], height: int, color=CENTER_COLOR) -> None:
    """読みやすいよう、黒い下地の上に文字を描く。origin は左上。"""
    font, thickness = cv2.FONT_HERSHEY_SIMPLEX, max(1, height // 12)
    scale = cv2.getFontScaleFromHeight(font, height, thickness)
    (width, text_height), baseline = cv2.getTextSize(text, font, scale, thickness)
    pad = max(2, height // 4)
    x = min(max(origin[0], 0), max(0, image.shape[1] - width - 2 * pad))
    y = min(max(origin[1], 0), max(0, image.shape[0] - text_height - baseline - 2 * pad))
    cv2.rectangle(image, (x, y), (x + width + 2 * pad, y + text_height + baseline + 2 * pad), (0, 0, 0), -1)
    cv2.putText(image, text, (x + pad, y + pad + text_height), font, scale, color, thickness, cv2.LINE_AA)


def _pixel(point: np.ndarray) -> tuple[int, int]:
    return int(round(float(point[0]))), int(round(float(point[1])))
