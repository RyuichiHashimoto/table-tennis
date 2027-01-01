import subprocess

import numpy as np
import pytest

from stroke_analysis import prepare_video
from stroke_analysis.common.hits import refine_hits
from stroke_analysis.common.schemas import SwingCandidate
from stroke_analysis.common.sounds import SAMPLE_RATE, Sounds, find_sounds, load_sounds
from stroke_analysis.common.workdir import WorkDir
from stroke_analysis.strokes.forehand.config import SWING_PARAMS

FPS = 30


def wave_with_clicks(seconds, clicks):
    """小さな雑音の中に、打球のような短い音を入れる。"""
    rng = np.random.default_rng(0)
    wave = rng.normal(0, 60, seconds * SAMPLE_RATE)
    length = SAMPLE_RATE // 100
    for when in clicks:
        start = round(when * SAMPLE_RATE)
        wave[start : start + length] += rng.normal(0, 8000, length) * np.exp(-np.arange(length) / (length / 5))
    return wave.clip(-32768, 32767).astype(np.int16)


def test_finds_clicks_including_at_chunk_borders():
    clicks = [3.0, 3.4, 59.99, 60.3, 119.0]
    np.testing.assert_allclose(find_sounds(wave_with_clicks(125, clicks)).times, clicks, atol=0.01)


def test_steady_tone_and_silence_are_not_hits():
    times = np.arange(5 * SAMPLE_RATE) / SAMPLE_RATE
    assert len(find_sounds((8000 * np.sin(2 * np.pi * 1000 * times)).astype(np.int16)).times) == 0
    assert len(find_sounds(np.zeros(5 * SAMPLE_RATE, np.int16)).times) == 0
    assert len(find_sounds(np.zeros(0, np.int16)).times) == 0


def test_prepare_saves_sounds_in_video_time(tmp_path):
    """音声が映像より0.5秒遅れて始まる動画でも、映像の時刻で記録する。"""
    (tmp_path / "a.raw").write_bytes(wave_with_clicks(4, [1.0, 2.5]).tobytes())
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x64:r=30:d=5", "-itsoffset", "0.5",
         "-f", "s16le", "-ar", str(SAMPLE_RATE), "-ac", "1", "-i", str(tmp_path / "a.raw"), "-c:a", "aac",
         str(tmp_path / "in.mp4")], check=True)  # fmt: skip
    info = prepare_video(tmp_path / "in.mp4", tmp_path / "work")
    sounds = load_sounds(WorkDir(tmp_path / "work"), info.video_id)
    after_start = sounds.times[sounds.times > 0.6]  # 無音から録音が始まる瞬間（0.5秒）も音として拾う
    np.testing.assert_allclose(after_start, [1.5, 3.0], atol=0.03)
    assert load_sounds(WorkDir(tmp_path / "work"), "other") is None


def test_video_without_audio_has_no_sounds(tmp_path):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=black:s=64x64:r=30:d=1", str(tmp_path / "in.mp4")],
        check=True,
    )
    info = prepare_video(tmp_path / "in.mp4", tmp_path / "work")
    assert len(load_sounds(WorkDir(tmp_path / "work"), info.video_id).times) == 0


def candidate(number, peak):
    return SwingCandidate(number, peak - 0.5, peak, peak + 0.4)


def sounds_at(*pairs):
    return Sounds(np.array([t for t, _ in pairs]), np.array([s for _, s in pairs], float))


def test_hit_is_the_sound_with_the_fastest_wrist_not_the_loudest():
    speed = np.full(300, 1.0)
    speed[round(3.3 * FPS)], speed[round(3.0 * FPS)] = 6.0, 9.0
    sounds = sounds_at((2.5, 90), (3.3, 20), (3.8, 50), (4.5, 99))
    (hit,) = refine_hits([candidate(1, 3.0)], sounds, speed, FPS, SWING_PARAMS)
    assert (hit.peak_sec, hit.hit_by) == (3.3, "sound")
    assert (hit.start_sec, hit.end_sec) == (pytest.approx(2.8), pytest.approx(3.7))


def test_candidate_without_a_matching_sound_is_left_unsure():
    speed = np.full(300, 1.0)
    speed[150:] = np.nan
    original = candidate(1, 3.0)
    for sounds in (sounds_at(), sounds_at((3.2, 50)), sounds_at((5.5, 50))):
        assert refine_hits([original], sounds, speed, FPS, SWING_PARAMS) == [original]


def test_candidates_of_the_same_hit_are_merged_and_renumbered():
    speed = np.full(300, 1.0)
    speed[round(3.3 * FPS)] = speed[round(7.0 * FPS)] = 6.0
    found = refine_hits(
        [candidate(1, 3.0), candidate(2, 3.8), candidate(3, 7.2)], sounds_at((3.3, 20), (7.0, 20)), speed, FPS,
        SWING_PARAMS,
    )  # fmt: skip
    assert [(c.id, c.peak_sec) for c in found] == [(1, 3.3), (2, 7.0)]
