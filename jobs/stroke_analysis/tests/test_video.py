from fractions import Fraction
import subprocess

import numpy as np
import pytest

from stroke_analysis import StrokeAnalysisError, prepare_video
from stroke_analysis.common.video import FrameReader, choose_rate


def ffmpeg(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


@pytest.mark.parametrize(
    ("average", "expected"),
    [("30000/1001", Fraction(30000, 1001)), ("2997/100", Fraction(30000, 1001)), ("60/1", 60), ("240/1", 60),
     ("15/1", 15), ("0/0", 30)],
)  # fmt: skip
def test_choose_rate(average, expected):
    assert choose_rate(average) == expected


def test_hevc_with_rotation_becomes_upright_h264(tmp_path):
    flat, source = tmp_path / "flat.mov", tmp_path / "phone.MOV"
    ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x180:r=30:d=1", "-c:v", "libx265", "-x265-params", "log-level=error",
           "-tag:v", "hvc1", flat)  # fmt: skip
    ffmpeg("-display_rotation", "90", "-i", flat, "-c", "copy", source)
    info = prepare_video(source, tmp_path / "work")
    assert (info.width, info.height, info.fps, info.frame_count) == (180, 320, 30, 30)
    codec = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_name:stream_side_data=rotation", "-of", "csv=p=0",
         str(tmp_path / "work/video.mp4")], capture_output=True, text=True, check=True)  # fmt: skip
    assert codec.stdout.strip() == "h264"


def test_variable_rate_keeps_real_time(tmp_path):
    """前半30fps・後半10fpsの動画でも、長さと時刻が変わらない。"""
    source = tmp_path / "vfr.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=black:s=160x120:r=30:d=4", "-vf",
           "drawbox=c=white:t=fill:enable='gte(t,3)',select='lt(t,2)+not(mod(n,3))'", "-fps_mode", "vfr",
           "-c:v", "libx264", source)  # fmt: skip
    info = prepare_video(source, tmp_path / "work", fps=30)
    assert info.duration_sec == pytest.approx(4, abs=0.1)
    with FrameReader(tmp_path / "work/video.mp4") as reader:
        bright = [i for i, frame in reader.read_range(0, info.frame_count) if frame.mean() > 128]
    assert bright[0] == pytest.approx(90, abs=1)


def test_reader_returns_exact_frames_in_any_order(tmp_path):
    source = tmp_path / "ramp.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=black:s=64x64:r=30:d=3", "-vf", "geq=lum='16+2*N':cb=128:cr=128", source)
    info = prepare_video(source, tmp_path / "work")
    with FrameReader(tmp_path / "work/video.mp4") as reader:
        full = {i: f.mean() for i, f in reader.read_range(0, info.frame_count)}
        assert len(full) == info.frame_count == 90
        assert (np.diff(list(full.values())) > 0).all()
        for start in (70, 10, 40):
            assert {i: f.mean() for i, f in reader.read_range(start, start + 5)} == {
                i: full[i] for i in range(start, start + 5)
            }


def test_work_dir_is_not_silently_reused(tmp_path):
    first, second = tmp_path / "a.mp4", tmp_path / "b.mp4"
    for path in (first, second):
        ffmpeg("-f", "lavfi", "-i", "testsrc=s=64x64:r=30:d=0.5", path)
    prepare_video(first, tmp_path / "work")
    assert prepare_video(first, tmp_path / "work").source == "a.mp4"
    with pytest.raises(StrokeAnalysisError, match="別の動画"):
        prepare_video(second, tmp_path / "work")
    assert prepare_video(second, tmp_path / "work", overwrite=True).source == "b.mp4"


def test_broken_file_leaves_nothing_behind(tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    with pytest.raises(StrokeAnalysisError):
        prepare_video(broken, tmp_path / "work")
    assert not (tmp_path / "work/video.mp4").exists()


def test_seeking_in_a_long_video_lands_on_the_exact_frame(tmp_path):
    """Bフレームのある動画で、シークした先のフレームが、順に読んだときと同じになる。"""
    source = tmp_path / "long.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=30000/1001:d=60", source)
    info = prepare_video(source, tmp_path / "work")
    with FrameReader(tmp_path / "work/video.mp4") as reader:
        digest = {i: hash(f.tobytes()) for i, f in reader.read_range(0, info.frame_count)}
        assert len(set(digest.values())) == info.frame_count
        for start in (1700, 3, 901, 899, 1500, 250, info.frame_count - 2):
            found = {i: hash(f.tobytes()) for i, f in reader.read_range(start, start + 2)}
            assert found == {i: digest[i] for i in range(start, start + 2)}
