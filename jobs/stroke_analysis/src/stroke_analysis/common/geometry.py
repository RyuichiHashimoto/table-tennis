"""関節座標からの計算。入力に NaN（欠損）があれば、結果も NaN になる。"""

from __future__ import annotations

import warnings

import numpy as np

from stroke_analysis.common import schemas as k


def midpoint(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return (a + b) / 2


def distance(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.linalg.norm(a - b, axis=-1)


def joint_angle(a: np.ndarray, vertex: np.ndarray, b: np.ndarray) -> np.ndarray:
    """a - vertex - b の角度（0〜180度）。伸びきると180度。"""
    u, v = a - vertex, b - vertex
    norm = np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosine = np.sum(u * v, axis=-1) / np.where(norm > 0, norm, np.nan)
    return np.degrees(np.arccos(np.clip(cosine, -1.0, 1.0)))


def nanmedian(values: np.ndarray) -> float:
    """欠損を除いた中央値。すべて欠損なら、警告を出さずに NaN を返す。"""
    values = np.asarray(values, dtype=float)
    values = values[np.isfinite(values)]
    return float(np.median(values)) if len(values) else float("nan")


def window_slice(frame_count: int, fps: float, start_sec: float, end_sec: float) -> slice:
    """start_sec 以上 end_sec 以下のフレームの範囲。"""
    tolerance = 1e-6  # 0.15 秒 × 30fps のような割り切れる値が、誤差で外れないようにする
    first = int(np.ceil(start_sec * fps - tolerance))
    last = int(np.floor(end_sec * fps + tolerance))
    return slice(min(max(first, 0), frame_count), min(max(last + 1, 0), frame_count))


def torso_lengths(points: np.ndarray) -> np.ndarray:
    """各フレームの胴の長さ（両肩の中点と両腰の中点の距離）。"""
    shoulders = midpoint(points[:, k.LEFT_SHOULDER], points[:, k.RIGHT_SHOULDER])
    hips = midpoint(points[:, k.LEFT_HIP], points[:, k.RIGHT_HIP])
    return distance(shoulders, hips)


def rolling_nanmedian(values: np.ndarray, radius: int) -> np.ndarray:
    """前後 radius フレームの、欠損を除いた中央値。"""
    padded = np.pad(values, radius, constant_values=np.nan)
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * radius + 1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # 全部が欠損の範囲
        return np.nanmedian(windows, axis=1)
