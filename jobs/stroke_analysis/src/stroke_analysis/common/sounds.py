"""動画の音声から、打球や弾む音のような短い音の時刻を取り出す。音声そのものは保存しない。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import subprocess

import numpy as np
from scipy.ndimage import maximum_filter1d, median_filter
from scipy.signal import butter, find_peaks, sosfiltfilt

from stroke_analysis.common.errors import StrokeAnalysisError
from stroke_analysis.common.workdir import WorkDir, replace_when_done

SAMPLE_RATE = 24000
BANDS_HZ = ((800, 2500), (2000, 6000), (4000, 10000))
MIN_BANDS = 2  # 声や足音を除くため、これ以上の帯域で同時に鳴った音だけを使う
HOP = 48  # 2ミリ秒ごとに音の大きさを測る
BASE_STEP, BASE_WINDOW = 5, 101  # 周りの音の大きさは、前後約0.5秒の中央値
RISE_FRAMES = 6  # 12ミリ秒前までの大きさと比べて、急に大きくなったかを見る
MIN_RISE_DB = 8.0
MIN_GAP_SEC = 0.05
SAME_SOUND_SEC = 0.03
CHUNK_SEC, MARGIN_SEC = 60, 2  # 長い動画でもメモリを使いすぎないよう、区切って処理する


@dataclass(frozen=True)
class Sounds:
    times: np.ndarray  # 秒
    strengths: np.ndarray  # 各帯域の立ち上がり（dB）の合計


def _read_audio(path: Path) -> np.ndarray:
    """モノラルの波形。音声が無ければ空。"""
    probe = ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index", "-of", "csv=p=0"]
    command = ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-map", "0:a:0", "-af",
               "aresample=async=1:first_pts=0", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"]  # fmt: skip
    try:
        if not subprocess.run([*probe, str(path)], capture_output=True, check=True).stdout.strip():
            return np.zeros(0, dtype=np.int16)
        return np.frombuffer(subprocess.run(command, capture_output=True, check=True).stdout, dtype=np.int16)
    except subprocess.CalledProcessError as exc:
        reason = exc.stderr.decode(errors="replace").strip()[-500:]
        raise StrokeAnalysisError(f"音声を読めませんでした: {reason}") from exc


def _band_onsets(wave: np.ndarray, low: int, high: int) -> tuple[np.ndarray, np.ndarray]:
    filtered = sosfiltfilt(butter(4, [low, high], "band", fs=SAMPLE_RATE, output="sos"), wave)
    count = len(filtered) // HOP
    level = 10 * np.log10(np.mean(filtered[: count * HOP].reshape(count, HOP) ** 2, axis=1) + 1e-12)
    base = np.repeat(median_filter(level[::BASE_STEP], BASE_WINDOW), BASE_STEP)[:count]
    recent = maximum_filter1d(level, RISE_FRAMES + 2, origin=3)
    before = np.concatenate([np.full(RISE_FRAMES, level[0]), recent[:-RISE_FRAMES]])
    rise = np.minimum(level - base, level - before)
    peaks, found = find_peaks(rise, height=MIN_RISE_DB, distance=round(MIN_GAP_SEC * SAMPLE_RATE / HOP))
    return peaks * HOP / SAMPLE_RATE, found["peak_heights"]


def find_sounds(wave: np.ndarray) -> Sounds:
    """複数の帯域で同時に、急に大きくなった音を探す。"""
    times: list[float] = []
    strengths: list[float] = []
    chunk, margin = CHUNK_SEC * SAMPLE_RATE, MARGIN_SEC * SAMPLE_RATE
    for start in range(0, len(wave), chunk):
        first = max(0, start - margin)
        part = wave[first : start + chunk + margin].astype(np.float64) / 32768
        if len(part) < SAMPLE_RATE:  # 1秒に満たない音声では、周りの大きさと比べられない
            continue
        onsets = []
        for band, (low, high) in enumerate(BANDS_HZ):
            onsets += [(t, h, band) for t, h in zip(*_band_onsets(part, low, high))]
        groups: list[list[tuple[float, float, int]]] = []
        for onset in sorted(onsets):
            if groups and onset[0] - groups[-1][0][0] < SAME_SOUND_SEC:
                groups[-1].append(onset)
            else:
                groups.append([onset])
        for group in groups:
            time_sec = first / SAMPLE_RATE + float(np.mean([t for t, _, _ in group]))
            inside = start <= time_sec * SAMPLE_RATE < start + chunk
            if inside and len({band for _, _, band in group}) >= MIN_BANDS:
                times.append(time_sec)
                strengths.append(sum(h for _, h, _ in group))
    return Sounds(np.array(times), np.array(strengths))


def save_sounds(work: WorkDir, video_id: str, source: Path) -> None:
    """まだ調べていなければ、元の動画の音を調べて保存する。"""
    if load_sounds(work, video_id) is not None:
        return
    sounds = find_sounds(_read_audio(source))
    with replace_when_done(work.sounds) as partial:
        np.savez(partial, video_id=video_id, times=sounds.times, strengths=sounds.strengths)


def load_sounds(work: WorkDir, video_id: str) -> Sounds | None:
    if not work.sounds.exists():
        return None
    with np.load(work.sounds) as data:
        if str(data["video_id"]) != video_id:
            return None
        return Sounds(data["times"], data["strengths"])
