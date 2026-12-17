"""大会日程ジョブで使用するデータモデル。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


SourceKind = Literal["html", "pdf", "json"]
EventStatus = Literal["scheduled", "cancelled", "postponed"]
ImportMode = Literal["url", "agent"]
MAX_DISCOVERED_SOURCES = 10


class SourceDocument(BaseModel):
    """収集元から取得してテキスト化した文書。"""

    model_config = ConfigDict(extra="forbid")

    source_url: str
    content_type: str
    kind: SourceKind
    text: str
    fetched_at: datetime


class ExtractedEvent(BaseModel):
    """LLMまたはJSONソースから抽出した大会情報。"""

    model_config = ConfigDict(extra="forbid")

    external_id: str | None
    title: str = Field(min_length=1)
    starts_at: datetime
    venue: str
    competition: str
    detail_url: str | None
    status: EventStatus
    evidence: str
    confidence: float | None = Field(ge=0, le=1)

    @field_validator("starts_at")
    @classmethod
    def validate_timezone(cls, value: datetime) -> datetime:
        """DBへ保存する日時にタイムゾーンを必須とする。"""
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("starts_at must include a timezone offset")
        return value


class ExtractedSchedule(BaseModel):
    """Structured Outputsのルートオブジェクト。"""

    model_config = ConfigDict(extra="forbid")

    events: list[ExtractedEvent]


class DiscoveredSource(BaseModel):
    """Web検索で発見した大会情報ページ。"""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    title: str = Field(min_length=1)
    reason: str = Field(min_length=1)


class SourceDiscovery(BaseModel):
    """エージェント方式の検索結果。"""

    model_config = ConfigDict(extra="forbid")

    sources: list[DiscoveredSource] = Field(max_length=MAX_DISCOVERED_SOURCES)


class ScheduleRecord(BaseModel):
    """scheduled_matchesへ保存する正規化済みレコード。"""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    title: str
    starts_at: datetime
    venue: str
    competition: str
    source_url: str

    def to_store_dict(self) -> dict[str, object]:
        """既存のupsert関数が受け取る辞書へ変換する。"""
        return self.model_dump()


class SourceImportResult(BaseModel):
    """収集元1件の実行結果。"""

    model_config = ConfigDict(extra="forbid")

    source_url: str
    found: int = 0
    imported: int = 0
    skipped: int = 0
    error: str | None = None


class JobSummary(BaseModel):
    """日次ジョブ全体の実行結果。"""

    model_config = ConfigDict(extra="forbid")

    started_at: datetime
    finished_at: datetime
    results: list[SourceImportResult]

    @property
    def succeeded(self) -> bool:
        return bool(self.results) and all(result.error is None for result in self.results)
