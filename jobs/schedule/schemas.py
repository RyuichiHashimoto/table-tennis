"""大会日程ジョブで使用するデータモデル。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


SourceKind = Literal["html", "pdf", "json", "p4match", "njsf", "ikeda"]
EventStatus = Literal["scheduled", "cancelled", "postponed"]
# tournament: 試合をする大会 / restricted: 参加者が市内在住者などに限られる大会 / other: 講習会・練習会など大会以外
EventKind = Literal["tournament", "restricted", "other"]
EventType = Literal["singles", "doubles", "team"]
# 男女の条件。open: 男女を問わない / men: 男性だけで出られる部がある / mixed: 女性が必ず要る
# women: 女性だけ / unknown: 書かれていない
GenderRule = Literal["open", "men", "mixed", "women", "unknown"]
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


def _require_all_properties(schema: dict[str, Any]) -> None:
    """Structured Outputs は全項目を必須とし、既定値を書けないため、出力形式だけを合わせる。"""
    for definition in schema["properties"].values():
        definition.pop("default", None)
    schema["required"] = list(schema["properties"])


class EventFormat(BaseModel):
    """大会の種目と参加の条件。不明な項目は、空または unknown。"""

    model_config = ConfigDict(extra="forbid")

    event_types: list[EventType] = Field(default_factory=list)
    # 団体戦の形式。試合順が分かれば「DSS」、本数だけなら「2D1S」
    team_format: str = ""
    # 団体戦の 1 チームの人数。「3〜6人」など
    team_size: str = ""
    gender_rule: GenderRule = "unknown"

    @property
    def event_format(self) -> EventFormat:
        """種目と参加の条件だけを取り出す。"""
        return EventFormat(**{name: getattr(self, name) for name in EventFormat.model_fields})

    @property
    def lacks_format(self) -> bool:
        """種目か男女の条件が分からなければ True。"""
        return not self.event_types or self.gender_rule == "unknown"


class ExtractedEvent(EventFormat):
    """LLMまたはJSONソースから抽出した大会情報。"""

    model_config = ConfigDict(extra="forbid", json_schema_extra=_require_all_properties)

    external_id: str | None
    title: str = Field(min_length=1)
    kind: EventKind
    starts_at: datetime
    entry_deadline: date | None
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


class ListedEvent(ExtractedEvent):
    """LLMを使わずに読んだ大会情報。一覧に開催地の都道府県があれば持つ。

    ExtractedEventに項目を足すと、LLMの出力形式と保存済みの抽出結果まで変わるため分けている。
    """

    prefecture: str = ""


class ExtractedSchedule(BaseModel):
    """Structured Outputsのルートオブジェクト。"""

    model_config = ConfigDict(extra="forbid")

    events: list[ExtractedEvent]


class SourcePageCache(BaseModel):
    """収集元ページの前回の本文ハッシュと抽出結果。"""

    model_config = ConfigDict(extra="forbid")

    url: str
    content_hash: str
    extractor_version: str
    extracted_events: list[ExtractedEvent]
    last_fetched_at: datetime
    last_extracted_at: datetime

    def matches(self, content_hash: str, extractor_version: str) -> bool:
        """本文と抽出の版が前回と同じなら True（LLM 抽出を省ける）。"""
        return self.content_hash == content_hash and self.extractor_version == extractor_version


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


class ScheduleRecord(EventFormat):
    """scheduled_matchesへ保存する正規化済みレコード。"""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    title: str
    starts_at: datetime
    entry_deadline: date | None
    venue: str
    competition: str
    source_url: str
    # 収集元に書かれている開催地の都道府県。無ければ空文字
    prefecture: str = ""

    def to_store_dict(self) -> dict[str, object]:
        """既存のupsert関数が受け取る辞書へ変換する。"""
        return self.model_dump()


class StoredSchedule(EventFormat):
    """登録済みの大会のうち、同じ大会かどうかの判定と、値の引き継ぎに使う項目。"""

    model_config = ConfigDict(extra="forbid")

    external_id: str
    title: str
    starts_at: datetime
    venue: str = ""
    entry_deadline: date | None = None


class PendingVenue(BaseModel):
    """所在地をまだ調べていない会場と、調べる手がかり。"""

    model_config = ConfigDict(extra="forbid")

    provider_url: str
    venue: str
    known_prefecture: str
    title: str
    source_url: str
    provider_name: str | None = None
    region: str | None = None


class VenueLocation(BaseModel):
    """会場の所在地。分からなければすべて空文字。"""

    model_config = ConfigDict(extra="forbid")

    prefecture: str
    city: str
    evidence_url: str

    @classmethod
    def unknown(cls) -> VenueLocation:
        return cls(prefecture="", city="", evidence_url="")


class VenueLookupSummary(BaseModel):
    """会場の所在地を調べた結果の件数。"""

    model_config = ConfigDict(extra="forbid")

    found: int = 0
    unknown: int = 0
    errors: list[str] = Field(default_factory=list)


class PlaceLookupSummary(BaseModel):
    """会場の緯度経度を調べた結果の件数。"""

    model_config = ConfigDict(extra="forbid")

    # API キーが無く、何も調べなかったら True
    skipped: bool = False
    registered: int = 0
    # 検索しても決められず、place_id を空で登録した会場
    undecided: int = 0
    located: int = 0
    errors: list[str] = Field(default_factory=list)


class SourceImportResult(BaseModel):
    """収集元1件の実行結果。"""

    model_config = ConfigDict(extra="forbid")

    source_url: str
    found: int = 0
    imported: int = 0
    skipped: int = 0
    llm_skipped: bool = False
    error: str | None = None


class JobSummary(BaseModel):
    """日次ジョブ全体の実行結果。"""

    model_config = ConfigDict(extra="forbid")

    started_at: datetime
    finished_at: datetime
    results: list[SourceImportResult]
    venues: VenueLookupSummary = Field(default_factory=VenueLookupSummary)
    places: PlaceLookupSummary = Field(default_factory=PlaceLookupSummary)

    @property
    def succeeded(self) -> bool:
        return bool(self.results) and all(result.error is None for result in self.results)
