"""音と手首の速さから、打った瞬間を決める。"""

from __future__ import annotations

from dataclasses import replace

import numpy as np

from stroke_analysis.common.config import SwingParams
from stroke_analysis.common.schemas import HIT_BY_SOUND, SwingCandidate
from stroke_analysis.common.sounds import Sounds

SEARCH_SEC = 1.0  # 手首が最も速い時刻から、この範囲の音を調べる
SPEED_FRAMES = 2  # 音の前後この数のフレームで、手首の速さを見る


def refine_hits(
    candidates: list[SwingCandidate], sounds: Sounds, speed: np.ndarray, fps: float, params: SwingParams
) -> list[SwingCandidate]:
    """音がした瞬間のうち、手首が最も速いものを打点にする。

    台で弾む音や隣の台の音も混ざるため、音の強さでは選ばない。手首が速く動いている音が無ければ、
    元の時刻のままにする。同じ音に決まった候補は、1つのスイングとしてまとめる。
    """
    sound_speeds = np.zeros(len(sounds.times))
    for i, time_sec in enumerate(sounds.times):
        frame = round(time_sec * fps)
        around = speed[max(0, frame - SPEED_FRAMES) : frame + SPEED_FRAMES + 1]
        if np.isfinite(around).any():
            sound_speeds[i] = np.nanmax(around)

    duration = len(speed) / fps
    used: set[int] = set()
    result = []
    for candidate in candidates:
        near = np.flatnonzero(
            (np.abs(sounds.times - candidate.peak_sec) <= SEARCH_SEC) & (sound_speeds >= params.height)
        )
        if len(near) == 0:
            result.append(candidate)
            continue
        best = int(near[np.argmax(sound_speeds[near])])
        if best in used:
            continue
        used.add(best)
        hit = float(sounds.times[best])
        result.append(
            replace(
                candidate,
                start_sec=max(0.0, hit - params.before_sec),
                peak_sec=hit,
                end_sec=min(duration, hit + params.after_sec),
                hit_by=HIT_BY_SOUND,
            )
        )
    result.sort(key=lambda c: c.peak_sec)
    return [replace(c, id=number) for number, c in enumerate(result, start=1)]
