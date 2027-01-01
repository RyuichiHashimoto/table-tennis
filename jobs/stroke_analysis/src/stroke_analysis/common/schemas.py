"""工程の間で受け渡すデータの型。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

# COCO の17関節の番号
NOSE = 0
LEFT_SHOULDER, RIGHT_SHOULDER = 5, 6
LEFT_ELBOW, RIGHT_ELBOW = 7, 8
LEFT_WRIST, RIGHT_WRIST = 9, 10
LEFT_HIP, RIGHT_HIP = 11, 12
LEFT_KNEE, RIGHT_KNEE = 13, 14
LEFT_ANKLE, RIGHT_ANKLE = 15, 16
KEYPOINT_COUNT = 17

HANDS = ("right", "left")

# 進み具合の通知（済んだ数、全体の数）
ProgressCallback = Callable[[int, int], None]


@dataclass(frozen=True)
class VideoInfo:
    video_id: str  # 元の動画と変換設定を見分ける値
    source: str
    fps: float
    frame_count: int
    width: int
    height: int

    @property
    def duration_sec(self) -> float:
        return self.frame_count / self.fps


@dataclass
class FrameDetections:
    """1フレームに写っている全員の検出結果。"""

    boxes: np.ndarray  # (人数, 4) x1, y1, x2, y2
    scores: np.ndarray  # (人数,)
    keypoints: np.ndarray  # (人数, 17, 3) x, y, 信頼度

    @classmethod
    def empty(cls) -> FrameDetections:
        return cls(np.zeros((0, 4)), np.zeros(0), np.zeros((0, KEYPOINT_COUNT, 3)))


@dataclass(frozen=True)
class PlayerBox:
    number: int
    box: tuple[float, float, float, float]
    score: float


@dataclass(frozen=True)
class PlayerPick:
    """利用者による選手の指定。time_sec の画像の number 番の人。0 は「写っていない」。"""

    time_sec: float
    number: int


@dataclass
class PoseSequence:
    """対象選手の全フレームの関節。見失ったフレームは NaN、信頼度は 0。"""

    fps: float
    keypoints: np.ndarray  # (フレーム数, 17, 2)
    confidence: np.ndarray  # (フレーム数, 17)
    boxes: np.ndarray  # (フレーム数, 4)

    @property
    def frame_count(self) -> int:
        return len(self.keypoints)

    @property
    def tracked(self) -> np.ndarray:
        return np.isfinite(self.boxes[:, 0])

    def reliable_keypoints(self, min_confidence: float) -> np.ndarray:
        """信頼度の低い関節を NaN にした座標。"""
        points = self.keypoints.copy()
        points[self.confidence < min_confidence] = np.nan
        return points

    def missing_ranges(self) -> list[tuple[float, float]]:
        """見失った区間（開始秒、終了秒）。"""
        return [(s / self.fps, e / self.fps) for s, e in true_runs(~self.tracked)]


# 打った瞬間（peak_sec）の決め方
HIT_BY_SPEED = "speed"  # 手首が最も速い時刻。打点とは限らない
HIT_BY_SOUND = "sound"  # 打球音
HIT_BY_USER = "user"  # 利用者の指定


@dataclass(frozen=True)
class SwingCandidate:
    id: int
    start_sec: float
    peak_sec: float
    end_sec: float
    label: str = ""
    hit_by: str = HIT_BY_SPEED


@dataclass
class SwingMetrics:
    """1場面の指標。計算できなかった値は NaN。"""

    id: int
    peak_sec: float
    values: dict[str, float]
    side: str = "all"  # 選手の立ち位置


@dataclass(frozen=True)
class MetricField:
    name: str
    unit: str
    description: str


@dataclass(frozen=True)
class SummaryRow:
    side: str
    metric: str
    unit: str
    count: int
    median: float
    q1: float
    q3: float
    description: str

    @property
    def iqr(self) -> float:
        return self.q3 - self.q1


@dataclass
class Summary:
    stroke: str
    scene_count: int
    rows: list[SummaryRow] = field(default_factory=list)


def true_runs(mask: np.ndarray) -> list[tuple[int, int]]:
    """True が続く区間を [開始, 終了) の番号で返す。"""
    padded = np.concatenate(([False], np.asarray(mask, dtype=bool), [False])).astype(int)
    edges = np.flatnonzero(np.diff(padded))
    return [(int(s), int(e)) for s, e in zip(edges[::2], edges[1::2])]
