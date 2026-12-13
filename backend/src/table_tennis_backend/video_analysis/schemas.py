"""動画分析パイプラインで共有するデータモデル。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


Strategy = Literal["llm", "vision"]
PlayerSide = Literal["me", "op", "unknown"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RallySegment(StrictModel):
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]

    @model_validator(mode="after")
    def validate_range(self) -> "RallySegment":
        if self.end_sec <= self.start_sec:
            raise ValueError("end_sec must be greater than start_sec")
        return self


class SegmentBatch(StrictModel):
    segments: list[RallySegment]


class PointJudgment(StrictModel):
    set_no: int | None
    server: PlayerSide
    point_winner: PlayerSide
    end_reason: str
    end_side: str
    rally_len_bucket: str
    result_tags: list[str]
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]


class RallyPrediction(PointJudgment):
    rally_no: int = Field(ge=1)
    start_sec: float = Field(ge=0)
    end_sec: float = Field(gt=0)
    segment_confidence: float = Field(ge=0, le=1)
    clip_path: str


class SourceVideo(StrictModel):
    requested_url: str
    resolved_url: str
    match_uuid: str | None = None
    local_path: str
    duration_sec: float = Field(ge=0)


class AnalysisResult(StrictModel):
    run_id: str
    started_at: datetime
    finished_at: datetime
    segmenter: Strategy
    point_judge: Strategy
    source: SourceVideo
    output_dir: str
    rallies: list[RallyPrediction]
    warnings: list[str]


class EvaluationReport(StrictModel):
    true_segments: int
    predicted_segments: int
    matched_segments: int
    segment_precision: float
    segment_recall: float
    segment_f1: float
    start_mae_sec: float | None
    end_mae_sec: float | None
    point_winner_accuracy: float | None
