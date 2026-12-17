"""動画取得、ラリー検出、判定、クリップ生成を統括する。"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import hashlib

from table_tennis_backend.video.video_analysis import export_video_segments
from table_tennis_backend.video_analysis.judges import LLMPointJudge, PointJudge, VisionPointJudge
from table_tennis_backend.video_analysis.output import write_json
from table_tennis_backend.video_analysis.schemas import (
    AnalysisResult,
    RallyPrediction,
    Strategy,
)
from table_tennis_backend.video_analysis.segmenters import LLMRallySegmenter, RallySegmenter, VisionRallySegmenter
from table_tennis_backend.video_analysis.source import prepare_source


DEFAULT_OUTPUT_ROOT = "/app/data/video-analysis"


def analyze_video(
    source_url: str,
    *,
    segmenter: Strategy = "llm",
    point_judge: Strategy = "llm",
    output_root: str = DEFAULT_OUTPUT_ROOT,
) -> AnalysisResult:
    started_at = datetime.now(timezone.utc)
    run_id = _run_id(source_url, started_at)
    run_dir = Path(output_root) / run_id
    source_dir = run_dir / "source"
    clips_dir = run_dir / "clips"
    source_dir.mkdir(parents=True, exist_ok=True)
    clips_dir.mkdir(parents=True, exist_ok=True)

    source = prepare_source(source_url, str(source_dir))
    detector = _build_segmenter(segmenter)
    judge = _build_judge(point_judge)
    segments = detector.detect(source.local_path, source.duration_sec)
    warnings: list[str] = []
    if not segments:
        warnings.append("no rally segments were detected")

    clip_result = export_video_segments(
        source.local_path,
        [segment.model_dump() for segment in segments],
        str(clips_dir),
    )
    clip_paths = list(clip_result["clip_paths"])
    rallies: list[RallyPrediction] = []
    for index, (segment, clip_path) in enumerate(zip(segments, clip_paths, strict=True), start=1):
        judgment = judge.judge(source.local_path, segment, index)
        rallies.append(
            RallyPrediction(
                **judgment.model_dump(),
                rally_no=index,
                start_sec=segment.start_sec,
                end_sec=segment.end_sec,
                segment_confidence=segment.confidence,
                clip_path=clip_path,
            )
        )
    result = AnalysisResult(
        run_id=run_id,
        started_at=started_at,
        finished_at=datetime.now(timezone.utc),
        segmenter=segmenter,
        point_judge=point_judge,
        source=source,
        output_dir=str(run_dir),
        rallies=rallies,
        warnings=warnings,
    )
    write_json(run_dir / "rallies.json", result)
    return result


def _build_segmenter(strategy: Strategy) -> RallySegmenter:
    if strategy == "llm":
        return LLMRallySegmenter()
    if strategy == "vision":
        return VisionRallySegmenter()
    raise ValueError(f"unsupported segmenter: {strategy}")


def _build_judge(strategy: Strategy) -> PointJudge:
    if strategy == "llm":
        return LLMPointJudge()
    if strategy == "vision":
        return VisionPointJudge()
    raise ValueError(f"unsupported point judge: {strategy}")


def _run_id(source_url: str, started_at: datetime) -> str:
    digest = hashlib.sha256(source_url.encode("utf-8")).hexdigest()[:8]
    return f"{started_at.strftime('%Y%m%dT%H%M%SZ')}-{digest}"
