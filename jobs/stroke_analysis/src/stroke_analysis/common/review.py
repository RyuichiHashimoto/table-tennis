"""追跡の結果を見直し、利用者に選手を確かめてもらう時刻を選ぶ。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from stroke_analysis.common.geometry import torso_lengths
from stroke_analysis.common.tracking import MISSING, DetectionTable, box_iou, color_distance

LOST_SEC = 2.0  # これより長く見失った所を確かめる
CHECK_SEC = 1.0  # この長さごとに、別の人に移っていないかを調べる
SIMILAR_COLOR = 0.45  # 同じ人の服とみなす色の違い
SUSPECT_COLOR = 0.50  # 別の人の服を疑う色の違い
SUSPECT_SCALE = 1.6  # 指定した時刻と比べた、胴の長さの変化（倍）
AVOID_SEC = 10.0  # 選手が写っていなかった時刻から、これだけ離れた画像を選び直す
NEAR_HEIGHT = 0.4  # 画面の高さに対する、手前の選手とみなす人の大きさ
NEAR_BONUS = 100  # 手前の選手が写っていることを、ほかの条件より優先する
MIN_HEIGHT = 0.15  # 画面の高さに対する、選手とみなす人の大きさ


@dataclass(frozen=True)
class ReviewPoint:
    time_sec: float
    duration_sec: float
    reason: str


def best_selection_second(
    table: DetectionTable,
    fps: float,
    frame_height: int,
    first_frame: int,
    near_side: bool = False,
    avoid: Sequence[float] = (),
) -> float | None:
    """写っている人が多く、重なりが少ない時刻（1秒単位）を選ぶ。

    near_side なら、手前の選手が写っているよう、大きく写った人がいる時刻を優先する。
    avoid には、対象の選手が写っていなかった時刻を渡す。その近くは選ばない。
    """
    best, best_score = None, 0.0
    last_second = int((first_frame + len(table.frames) - 1) / fps)
    for second in range(int(np.ceil(first_frame / fps)), last_second + 1):
        index = round(second * fps) - first_frame
        if not 0 <= index < len(table.frames) or any(abs(second - t) < AVOID_SEC for t in avoid):
            continue
        boxes = table.frames[index].boxes
        boxes = boxes[(boxes[:, 3] - boxes[:, 1]) >= MIN_HEIGHT * frame_height]
        if len(boxes) == 0:
            continue
        overlap = sum(np.sort(box_iou(box, boxes))[:-1].sum() for box in boxes)
        score = len(boxes) - 2 * overlap
        if near_side and (boxes[:, 3] - boxes[:, 1]).max() >= NEAR_HEIGHT * frame_height:
            score += NEAR_BONUS
        if best is None or score > best_score:
            best, best_score = float(second), score
    return best


def _torso(table: DetectionTable, index: int, person: int) -> float:
    return float(torso_lengths(table.frames[index].keypoints[person : person + 1, :, :2])[0])


def find_review_points(
    table: DetectionTable, people: np.ndarray, anchors: list[tuple[int, int]], fps: float, first_frame: int
) -> list[ReviewPoint]:
    """確かめてほしい時刻を、長く続いている順に返す。

    anchors は利用者の指定（table の先頭から数えたフレーム、検出の番号。写っていなければ MISSING）。
    """
    known = [(frame, person) for frame, person in anchors if person != MISSING]
    if not known:
        return []
    reference_colors = [table.colors[frame][person] for frame, person in known]
    reference_torso = float(np.median([_torso(table, frame, person) for frame, person in known]))
    checked = {frame for frame, _ in anchors}
    step = max(1, round(CHECK_SEC * fps))

    def closest_color(index: int, person: int) -> float:
        return min(color_distance(color, table.colors[index][person]) for color in reference_colors)

    def scale_change(index: int, person: int) -> float:
        ratio = max(_torso(table, index, person), 1e-6) / max(reference_torso, 1e-6)
        return max(ratio, 1 / ratio)

    def state_of(start: int) -> str:
        frames = range(start, min(start + step, len(people)))
        seen = [i for i in frames if people[i] != MISSING]
        if len(seen) < len(frames) / 4:
            return "lost"
        if (
            np.median([closest_color(i, people[i]) for i in seen]) > SUSPECT_COLOR
            or np.median([scale_change(i, people[i]) for i in seen]) > SUSPECT_SCALE
        ):
            return "suspect"
        return "ok"

    states = [state_of(start) for start in range(0, len(people), step)]
    points = []
    position = 0
    while position < len(states):
        state, end = states[position], position
        while end < len(states) and states[end] == state:
            end += 1
        start_frame, end_frame = position * step, min(end * step, len(people))
        position = end
        duration = (end_frame - start_frame) / fps
        if state == "ok" or any(start_frame <= frame < end_frame for frame in checked):
            continue
        if state == "lost" and duration < LOST_SEC:
            continue

        # 対象の選手に似た人が写っている時刻を優先する
        first, last = (first_frame + start_frame) / fps, (first_frame + end_frame - 1) / fps
        middle = (first + last) / 2
        ranked = []
        for second in range(int(np.ceil(first)), int(last) + 1) or [round(middle, 1)]:
            index = min(max(round(second * fps) - first_frame, 0), len(people) - 1)
            similar = [
                closest_color(index, person)
                for person in range(len(table.frames[index].boxes))
                if scale_change(index, person) <= SUSPECT_SCALE
            ]
            ranked.append((min(similar, default=1.0), abs(second - middle), float(second)))
        color, _, second = min(ranked)
        if state == "suspect":
            points.append(ReviewPoint(second, duration, "別の人を追っている疑い"))
        elif color <= SIMILAR_COLOR:  # 似た人が写っていなければ、画像を出しても選べない
            points.append(ReviewPoint(second, duration, "見失った所"))
    return sorted(points, key=lambda p: -p.duration_sec)


def conflicting_picks(table: DetectionTable, anchors: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """服の色が違い、同じ人ではなさそうな、隣り合う指定の組（何番目の指定か）。"""
    known = [(i, *anchor) for i, anchor in enumerate(anchors) if anchor[1] != MISSING]
    return [
        (i, j)
        for (i, frame_a, person_a), (j, frame_b, person_b) in zip(known, known[1:])
        if color_distance(table.colors[frame_a][person_a], table.colors[frame_b][person_b]) > SUSPECT_COLOR
    ]
