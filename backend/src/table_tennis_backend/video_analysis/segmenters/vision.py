"""画面全体の動き量を用いる再現可能なVisionベースライン。"""

from __future__ import annotations

from table_tennis_backend.video_analysis.preprocessing import MotionSample, sample_motion
from table_tennis_backend.video_analysis.schemas import RallySegment


class VisionRallySegmenter:
    def __init__(
        self,
        *,
        sample_every_sec: float = 0.25,
        threshold_multiplier: float = 1.8,
        bridge_gap_sec: float = 2.0,
        min_rally_sec: float = 1.0,
        max_rally_sec: float = 45.0,
        padding_sec: float = 0.5,
    ):
        self.sample_every_sec = sample_every_sec
        self.threshold_multiplier = threshold_multiplier
        self.bridge_gap_sec = bridge_gap_sec
        self.min_rally_sec = min_rally_sec
        self.max_rally_sec = max_rally_sec
        self.padding_sec = padding_sec

    def detect(self, video_path: str, duration_sec: float) -> list[RallySegment]:
        samples = sample_motion(video_path, self.sample_every_sec)
        return segments_from_motion(
            samples,
            duration_sec=duration_sec,
            threshold_multiplier=self.threshold_multiplier,
            bridge_gap_sec=self.bridge_gap_sec,
            min_rally_sec=self.min_rally_sec,
            max_rally_sec=self.max_rally_sec,
            padding_sec=self.padding_sec,
        )


def segments_from_motion(
    samples: list[MotionSample],
    *,
    duration_sec: float,
    threshold_multiplier: float = 1.8,
    bridge_gap_sec: float = 2.0,
    min_rally_sec: float = 1.0,
    max_rally_sec: float = 45.0,
    padding_sec: float = 0.5,
) -> list[RallySegment]:
    if len(samples) < 2:
        return []
    scores = sorted(sample.score for sample in samples)
    baseline = scores[min(int(len(scores) * 0.30), len(scores) - 1)]
    threshold = max(baseline * threshold_multiplier, 0.008)
    active = [sample for sample in samples if sample.score >= threshold]
    if not active:
        return []
    runs: list[list[MotionSample]] = [[active[0]]]
    for sample in active[1:]:
        if sample.time_sec - runs[-1][-1].time_sec <= bridge_gap_sec:
            runs[-1].append(sample)
        else:
            runs.append([sample])
    segments: list[RallySegment] = []
    for run in runs:
        start = max(run[0].time_sec - padding_sec, 0.0)
        end = min(run[-1].time_sec + padding_sec, duration_sec)
        length = end - start
        if not min_rally_sec <= length <= max_rally_sec:
            continue
        peak = max(sample.score for sample in run)
        confidence = min(0.99, 0.5 + max(peak - threshold, 0) / max(threshold, 0.001))
        segments.append(
            RallySegment(
                start_sec=round(start, 3),
                end_sec=round(end, 3),
                confidence=round(confidence, 3),
                evidence=[f"motion threshold={threshold:.5f}", f"peak={peak:.5f}"],
            )
        )
    return segments
