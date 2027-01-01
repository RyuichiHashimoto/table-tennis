"""選んだ場面をつないだ、骨格付きのスロー動画。"""

from __future__ import annotations

from pathlib import Path

from stroke_analysis.common.drawing import HIGHLIGHT_COLOR, draw_skeleton, draw_text
from stroke_analysis.common.geometry import window_slice
from stroke_analysis.common.schemas import HIT_BY_SPEED, PoseSequence, ProgressCallback, SwingCandidate
from stroke_analysis.common.video import FrameReader, VideoWriter, load_video_info
from stroke_analysis.common.workdir import WorkDir, replace_when_done

VIDEO_NOTE = "2D apparent pose"  # 動画には英数字だけを描く


def write_overlay(
    work: WorkDir,
    pose: PoseSequence,
    scenes: list[SwingCandidate],
    label: str,
    output: Path,
    speed: float,
    min_confidence: float,
    hit_window_sec: float,
    before_sec: float,
    after_sec: float,
    on_progress: ProgressCallback | None = None,
) -> Path:
    info = load_video_info(work)
    points = pose.reliable_keypoints(min_confidence)
    # 場面の開始と終了がもっと外側なら、そちらに合わせる
    ranges = [
        window_slice(
            pose.frame_count,
            pose.fps,
            min(s.start_sec, s.peak_sec - before_sec),
            max(s.end_sec, s.peak_sec + after_sec),
        )
        for s in scenes
    ]
    total = sum(r.stop - r.start for r in ranges)
    text_height = max(12, info.height // 40)
    done = 0
    with (
        replace_when_done(output) as partial,
        FrameReader(work.video) as reader,
        VideoWriter(partial, info.width, info.height, info.fps, speed) as writer,
    ):
        for scene, frames in zip(scenes, ranges):
            hit = window_slice(
                pose.frame_count, pose.fps, scene.peak_sec - hit_window_sec, scene.peak_sec + hit_window_sec
            )
            for index, frame in reader.read_range(frames.start, frames.stop):
                draw_skeleton(frame, points[index])
                title = f"{label} #{scene.id}  {index / pose.fps:.2f}s  x{speed:g}"
                draw_text(frame, title, (10, 10), text_height)
                if hit.start <= index < hit.stop:
                    draw_text(frame, "HIT?" if scene.hit_by == HIT_BY_SPEED else "HIT", (10, 10 + 3 * text_height), text_height, HIGHLIGHT_COLOR)
                draw_text(frame, VIDEO_NOTE, (10, info.height), text_height * 2 // 3)
                writer.write(frame)
                done += 1
                if on_progress:
                    on_progress(done, total)
    return output
