"""選んだ選手を前後に追う。確信が持てないフレームは、別の人で埋めずに欠損にする。"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from stroke_analysis.common.config import TrackingParams
from stroke_analysis.common.schemas import FrameDetections

MISSING = -1
HUE_BINS, SATURATION_BINS, VALUE_BINS = 12, 3, 3
COLOR_SIZE = HUE_BINS * SATURATION_BINS + VALUE_BINS
LOW_SATURATION = 50  # これより色が薄い画素は、色相ではなく明るさで比べる
COLOR_WEIGHT = 1.0  # 候補を比べるときの、位置に対する服の色の重み


@dataclass
class DetectionTable:
    """全フレームの検出結果と、それぞれの服の色。"""

    frames: list[FrameDetections]
    colors: list[np.ndarray]


def clothing_color(frame: np.ndarray, box: np.ndarray) -> np.ndarray:
    """枠の胴のあたりの色の分布（合計1）。"""
    x1, y1, x2, y2 = box
    width, height = x2 - x1, y2 - y1
    rows = slice(max(0, int(y1 + 0.18 * height)), max(0, int(y1 + 0.5 * height)))
    columns = slice(max(0, int(x1 + 0.3 * width)), max(0, int(x1 + 0.7 * width)))
    patch = frame[rows, columns]
    if patch.size == 0:
        return np.zeros(COLOR_SIZE, dtype=np.float32)
    hue, saturation, value = cv2.split(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV))
    vivid = saturation >= LOW_SATURATION
    colored = np.histogram2d(
        hue[vivid], saturation[vivid], bins=(HUE_BINS, SATURATION_BINS), range=((0, 180), (LOW_SATURATION, 256))
    )[0].ravel()
    gray = np.histogram(value[~vivid], bins=VALUE_BINS, range=(0, 256))[0]
    histogram = np.concatenate([colored, gray]).astype(np.float32)
    return histogram / histogram.sum()


def color_distance(a: np.ndarray, b: np.ndarray) -> float:
    """色の分布の違い。0 で同じ、1 で共通部分なし。"""
    return float(np.sqrt(max(0.0, 1.0 - float(np.sum(np.sqrt(a * b))))))


def box_iou(box: np.ndarray, others: np.ndarray) -> np.ndarray:
    top_left = np.maximum(box[:2], others[:, :2])
    bottom_right = np.minimum(box[2:], others[:, 2:])
    overlap = np.prod(np.clip(bottom_right - top_left, 0, None), axis=1)
    area = np.prod(box[2:] - box[:2])
    areas = np.prod(others[:, 2:] - others[:, :2], axis=1)
    return overlap / np.maximum(area + areas - overlap, 1e-9)


def _follow(
    table: DetectionTable, start: int, person: int, stop: int, fps: float, params: TrackingParams
) -> dict[int, int]:
    """start から stop（含む）へ1フレームずつ追い、{フレーム: 検出の番号} を返す。"""
    step = 1 if stop >= start else -1
    box = table.frames[start].boxes[person]
    color = table.colors[start][person].copy()
    last_seen = start
    path = {start: person}

    for index in range(start + step, stop + step, step):
        lost_frames = abs(index - last_seen) - 1
        if lost_frames / fps > params.max_lost_sec:
            break
        boxes = table.frames[index].boxes
        if len(boxes) == 0:
            continue
        height = max(box[3] - box[1], 1.0)
        centers = (boxes[:, :2] + boxes[:, 2:]) / 2
        moves = np.linalg.norm(centers - (box[:2] + box[2:]) / 2, axis=1) / height
        overlaps = box_iou(box, boxes)
        scales = np.maximum((boxes[:, 3] - boxes[:, 1]) / height, 1e-6)
        colors = np.array([color_distance(color, c) for c in table.colors[index]])

        allowed_move = min(params.base_move + params.move_per_sec * lost_frames / fps, params.max_move)
        near = moves <= allowed_move
        if lost_frames == 0:
            near |= overlaps >= params.min_iou
        same_size = np.maximum(scales, 1 / scales) <= params.max_scale_change
        color_limit = params.max_color_distance if lost_frames == 0 else params.max_color_distance_lost
        possible = np.flatnonzero(near & same_size & (colors <= color_limit))
        if len(possible) == 0:
            continue
        costs = moves + (1 - overlaps) + COLOR_WEIGHT * colors
        ranked = possible[np.argsort(costs[possible])]
        if len(ranked) > 1 and costs[ranked[1]] - costs[ranked[0]] < params.ambiguity_margin:
            continue  # どちらが対象の選手か決められない

        best = int(ranked[0])
        path[index] = best
        box = boxes[best]
        color = (1 - params.color_update) * color + params.color_update * table.colors[index][best]
        last_seen = index
    return path


def _drop_drift(path: dict[int, int], start: int, absent: int) -> dict[int, int]:
    """対象がいないはずのフレームで誰かを追っていたら、そこへ続く一続きの区間を捨てる。"""
    step = 1 if absent < start else -1
    index = absent
    while index in path and index != start:
        del path[index]
        index += step
    return path


def track_player(
    table: DetectionTable, anchors: list[tuple[int, int]], fps: float, params: TrackingParams = TrackingParams()
) -> np.ndarray:
    """利用者の指定（フレーム、検出の番号）から、各フレームの検出の番号を決める。

    番号が MISSING の指定は「対象の選手はこのフレームに写っていない」という意味。

    隣り合う指定の間は両側から追う。片側だけが次の指定の人に届けばそちらを使い、
    それ以外で結果が食い違うフレームは欠損にする。
    """
    count = len(table.frames)
    result = np.full(count, MISSING, dtype=int)
    anchors = sorted(anchors)
    if all(person == MISSING for _, person in anchors):
        return result

    first_frame, first_person = anchors[0]
    last_frame, last_person = anchors[-1]
    paths = []
    if first_person != MISSING:
        paths.append(_follow(table, first_frame, first_person, 0, fps, params))
    if last_person != MISSING:
        paths.append(_follow(table, last_frame, last_person, count - 1, fps, params))
    for (left, left_person), (right, right_person) in zip(anchors, anchors[1:]):
        if left_person == MISSING or right_person == MISSING:
            if left_person != MISSING:
                paths.append(_drop_drift(_follow(table, left, left_person, right, fps, params), left, right))
            if right_person != MISSING:
                paths.append(_drop_drift(_follow(table, right, right_person, left, fps, params), right, left))
            continue
        forward = _follow(table, left, left_person, right, fps, params)
        backward = _follow(table, right, right_person, left, fps, params)
        forward_arrived = forward.get(right) == right_person
        backward_arrived = backward.get(left) == left_person
        if forward_arrived != backward_arrived:
            # 片側だけが次の指定の人に届いたなら、もう片側は途中で別の人に移っている
            paths.append(forward if forward_arrived else backward)
            continue
        # 指定したフレームでは、追跡の結果より利用者の指定を優先する
        forward[right], backward[left] = right_person, left_person
        conflicts = {i for i in forward.keys() & backward.keys() if forward[i] != backward[i]}
        paths.append({i: p for i, p in (forward | backward).items() if i not in conflicts})
    for path in paths:
        for index, person in path.items():
            result[index] = person
    return result
