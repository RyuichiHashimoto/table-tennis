from datetime import date, datetime, timedelta
import math
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import JSON, Boolean, Date, DateTime, Double, Integer, Text, UniqueConstraint, and_, delete, or_, select, update
from sqlalchemy.dialects.postgresql import JSONB, insert
from sqlalchemy.orm import Mapped, Session, mapped_column
from sqlalchemy.sql import func

from table_tennis_backend.common.postgresqldb import Base, get_engine

JST = ZoneInfo("Asia/Tokyo")
# Google の規約で、緯度経度を保存してよい期間
POSITION_MAX_AGE = timedelta(days=30)


class ScheduledMatch(Base):
    __tablename__ = "scheduled_matches"
    __table_args__ = (UniqueConstraint("provider_url", "external_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_url: Mapped[str] = mapped_column(Text, nullable=False)
    external_id: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    # 申込締切日。分からない大会は NULL
    entry_deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    venue: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # 収集元に書かれている開催地の都道府県。無ければ空文字
    prefecture: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    competition: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    # singles / doubles / team の配列。不明なら空
    event_types: Mapped[list[str]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"), nullable=False, server_default="[]"
    )
    # 団体戦の形式（DSS・2D1S など）と 1 チームの人数。不明なら空文字
    team_format: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    team_size: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # 男女の条件。open / men / mixed（女性が必要）/ women / unknown
    gender_rule: Mapped[str] = mapped_column(Text, nullable=False, server_default="unknown")
    # NULL: 未設定（表示する） / true: 非表示 / false: 画面で表示に戻した（収集ジョブは非表示にしない）
    hidden: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ScheduleVenue(Base):
    """Web 検索で調べた会場の所在地。不明だった会場も、調べ直しを防ぐために空文字で残す。

    「市民体育館」のような同じ名前の別会場を取り違えないよう、収集元ごとに持つ。
    """

    __tablename__ = "schedule_venues"
    provider_url: Mapped[str] = mapped_column(Text, primary_key=True)
    venue: Mapped[str] = mapped_column(Text, primary_key=True)
    known_prefecture: Mapped[str] = mapped_column(Text, primary_key=True)
    prefecture: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    city: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    evidence_url: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    looked_up_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class VenuePlace(Base):
    """会場の Google の場所の番号と緯度経度。place_id が間違っていれば、この行を直接直す。

    検索しても決められなかった会場も、検索し直さないよう place_id を空文字にして残す。
    """

    __tablename__ = "venue_places"
    prefecture: Mapped[str] = mapped_column(Text, primary_key=True)
    city: Mapped[str] = mapped_column(Text, primary_key=True)
    venue: Mapped[str] = mapped_column(Text, primary_key=True)
    place_id: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    searched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    # 緯度経度は POSITION_MAX_AGE を過ぎたら消す
    latitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    longitude: Mapped[float | None] = mapped_column(Double, nullable=True)
    # 緯度経度を取ったときの place_id。今の place_id と違えば、直されたとみなして取り直す
    located_place_id: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    located_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# 大会の種目と参加の条件を表すカラム
_FORMAT_FIELDS = ("event_types", "team_format", "team_size", "gender_rule")

# 大会と、その会場の所在地を結び付ける条件
_VENUE_JOIN = and_(
    ScheduleVenue.provider_url == ScheduledMatch.provider_url,
    ScheduleVenue.venue == ScheduledMatch.venue,
    ScheduleVenue.known_prefecture == ScheduledMatch.prefecture,
)

# 収集元の記載を優先し、無ければ調べた都道府県を使う（_serialize と同じ）
_VENUE_PREFECTURE = func.coalesce(func.nullif(ScheduledMatch.prefecture, ""), ScheduleVenue.prefecture)

# 大会と、その会場の緯度経度を結び付ける条件
_PLACE_JOIN = and_(
    VenuePlace.prefecture == _VENUE_PREFECTURE,
    VenuePlace.city == ScheduleVenue.city,
    VenuePlace.venue == ScheduledMatch.venue,
)


class ScheduleSourcePage(Base):
    """収集元ページごとの本文ハッシュと抽出結果。本文が前回と同じなら LLM 抽出を省くために使う。"""

    __tablename__ = "schedule_source_pages"
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    extractor_version: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_events: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    last_fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ScheduleSource(Base):
    """大会日程の参照サイト（収集元）。設定画面で登録し、収集ジョブは有効なものだけを読む。"""

    __tablename__ = "schedule_sources"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    region: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    memo: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_imported: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class ScheduleFetchRequest(Base):
    """画面からのデータ読み込みを最後に受け付けた時刻。URL ごとに持ち、連続した取得を断るために使う。"""

    __tablename__ = "schedule_fetch_requests"
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


SOURCE_EDITABLE_FIELDS = ("name", "url", "region", "enabled", "memo")


class DuplicateSourceUrlError(ValueError):
    """同じ URL の参照サイトがすでにある。"""


class SourceNotFetchableError(ValueError):
    """参照サイトが画面からの取得の対象ではない。code は already_fetched か disabled。"""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class FetchRateLimitedError(ValueError):
    """前回の受付から決められた間隔が空いていない。"""

    def __init__(self, retry_after_sec: int) -> None:
        super().__init__(f"retry after {retry_after_sec} seconds")
        self.retry_after_sec = retry_after_sec


def fetch_schedule_sources() -> list[dict[str, Any]]:
    """参照サイトを登録順に返す。"""
    with Session(get_engine()) as session:
        rows = session.scalars(select(ScheduleSource).order_by(ScheduleSource.id.asc())).all()
        return [_serialize_source(row) for row in rows]


def fetch_enabled_source_urls() -> list[str]:
    """有効な参照サイトの URL を登録順に返す。"""
    with Session(get_engine()) as session:
        statement = select(ScheduleSource.url).where(ScheduleSource.enabled.is_(True)).order_by(ScheduleSource.id.asc())
        return list(session.scalars(statement).all())


def create_schedule_source(values: dict[str, Any]) -> dict[str, Any]:
    """参照サイトを登録する。URL が重複していたら DuplicateSourceUrlError。"""
    with Session(get_engine()) as session:
        _ensure_unique_url(session, values["url"])
        row = ScheduleSource(**{key: values[key] for key in SOURCE_EDITABLE_FIELDS if key in values})
        session.add(row)
        session.commit()
        session.refresh(row)
        return _serialize_source(row)


def update_schedule_source(source_id: int, values: dict[str, Any]) -> dict[str, Any] | None:
    """参照サイトを更新する。無ければ None。URL が他と重複していたら DuplicateSourceUrlError。"""
    with Session(get_engine()) as session:
        row = session.get(ScheduleSource, source_id)
        if row is None:
            return None
        if "url" in values and values["url"] != row.url:
            _ensure_unique_url(session, values["url"])
        for key in SOURCE_EDITABLE_FIELDS:
            if key in values:
                setattr(row, key, values[key])
        row.updated_at = func.now()
        session.commit()
        session.refresh(row)
        return _serialize_source(row)


def delete_schedule_source(source_id: int) -> bool:
    """参照サイトを削除する。消したら True。"""
    with Session(get_engine()) as session:
        result = session.execute(delete(ScheduleSource).where(ScheduleSource.id == source_id))
        session.commit()
        return bool(result.rowcount)


def sync_schedule_sources(sources: list[dict[str, str]]) -> None:
    """参照サイトを渡された一覧に合わせる。一覧に無いサイトは、取得結果を残すため消さずに無効にする。"""
    with Session(get_engine()) as session:
        rows = {row.url: row for row in session.scalars(select(ScheduleSource)).all()}
        for source in sources:
            row = rows.pop(source["url"], None)
            if row is None:
                session.add(ScheduleSource(**source, enabled=True))
                continue
            _set_changed(row, {**source, "enabled": True})
        for row in rows.values():
            _set_changed(row, {"enabled": False})
        session.commit()


def _set_changed(row: ScheduleSource, values: dict[str, Any]) -> None:
    """値が変わる項目があるときだけ、更新日時とともに書き換える。"""
    if all(getattr(row, key) == value for key, value in values.items()):
        return
    for key, value in values.items():
        setattr(row, key, value)
    row.updated_at = func.now()


def record_schedule_source_result(
    url: str,
    *,
    fetched_at: datetime,
    error: str | None,
    imported: int | None,
) -> None:
    """収集ジョブの結果を参照サイトに記録する。登録されていない URL なら何もしない。"""
    with Session(get_engine()) as session:
        row = session.scalars(select(ScheduleSource).where(ScheduleSource.url == url)).first()
        if row is None:
            return
        row.last_fetched_at = fetched_at
        row.last_status = "error" if error else "ok"
        row.last_error = error
        row.last_imported = None if error else imported
        session.commit()


def reserve_source_fetch(
    source_id: int,
    *,
    now: datetime,
    url_cooldown: timedelta,
    interval: timedelta,
) -> dict[str, Any] | None:
    """未取得の参照サイトの取得を受け付け、受付時刻を記録する。参照サイトが無ければ None。

    同時に呼ばれても1件だけを受け付けるよう、収集ジョブのロックを持った状態で呼ぶ。
    """
    with Session(get_engine()) as session:
        row = session.get(ScheduleSource, source_id)
        if row is None:
            return None
        if row.last_fetched_at is not None:
            raise SourceNotFetchableError("already_fetched")
        if not row.enabled:
            raise SourceNotFetchableError("disabled")

        last_for_url = session.scalar(
            select(ScheduleFetchRequest.requested_at).where(ScheduleFetchRequest.url == row.url)
        )
        last_for_any = session.scalar(select(func.max(ScheduleFetchRequest.requested_at)))
        retry_after_sec = fetch_retry_after_sec(
            now, last_for_url=last_for_url, last_for_any=last_for_any, url_cooldown=url_cooldown, interval=interval
        )
        if retry_after_sec > 0:
            raise FetchRateLimitedError(retry_after_sec)

        # 制限の判定に使わなくなった古い記録を消す
        session.execute(
            delete(ScheduleFetchRequest).where(ScheduleFetchRequest.requested_at < now - max(url_cooldown, interval))
        )
        session.merge(ScheduleFetchRequest(url=row.url, requested_at=now))
        session.commit()
        session.refresh(row)
        return _serialize_source(row)


def cancel_source_fetch(url: str) -> None:
    """取得を始められなかった受付を取り消す。"""
    with Session(get_engine()) as session:
        session.execute(delete(ScheduleFetchRequest).where(ScheduleFetchRequest.url == url))
        session.commit()


def fetch_retry_after_sec(
    now: datetime,
    *,
    last_for_url: datetime | None,
    last_for_any: datetime | None,
    url_cooldown: timedelta,
    interval: timedelta,
) -> int:
    """次に取得を受け付けられるまでの秒数（切り上げ）。今すぐ受け付けられるなら 0。"""
    waits = [
        last + period - now
        for last, period in ((last_for_url, url_cooldown), (last_for_any, interval))
        if last is not None
    ]
    longest = max(waits, default=timedelta(0))
    return max(0, math.ceil(longest.total_seconds()))


def _ensure_unique_url(session: Session, url: str) -> None:
    if session.scalars(select(ScheduleSource.id).where(ScheduleSource.url == url)).first() is not None:
        raise DuplicateSourceUrlError("a schedule source with the same URL already exists")


def _serialize_source(row: ScheduleSource) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "url": row.url,
        "region": row.region,
        "enabled": row.enabled,
        "memo": row.memo,
        "last_fetched_at": row.last_fetched_at.isoformat() if row.last_fetched_at else None,
        "last_status": row.last_status,
        "last_error": row.last_error,
        "last_imported": row.last_imported,
    }


def is_schedule_visible(starts_at: datetime, entry_deadline: date | None, today: date) -> bool:
    """日程に表示する大会なら True。

    申込締切日の当日まで表示する。締切日が分からない大会は、開催開始日（日本時間）の当日まで表示する。
    """
    last_visible_date = entry_deadline or starts_at.astimezone(JST).date()
    return today <= last_visible_date


def fetch_scheduled_matches(today: date | None = None, *, hidden: bool = False) -> list[dict[str, Any]]:
    """表示する大会を開始日時の順に返す。申込や開催の日を過ぎた大会は除く（DB には残す）。

    参照サイトを無効にした・削除した大会も除く。URL を変えたサイトの大会が、新旧の両方で出るのを防ぐため。
    hidden が True なら、代わりに非表示にした大会を返す。
    """
    current = today or datetime.now(JST).date()
    with Session(get_engine()) as session:
        is_hidden = ScheduledMatch.hidden.is_(True)
        statement = (
            select(ScheduledMatch, ScheduleVenue, ScheduleSource.name, VenuePlace)
            .join(ScheduleSource, ScheduleSource.url == ScheduledMatch.provider_url)
            .outerjoin(ScheduleVenue, _VENUE_JOIN)
            .outerjoin(VenuePlace, _PLACE_JOIN)
            .where(ScheduleSource.enabled.is_(True), is_hidden if hidden else ~is_hidden)
            .order_by(ScheduledMatch.starts_at.asc())
        )
        rows = session.execute(statement).all()
        return [
            _serialize(row, venue, provider_name, place)
            for row, venue, provider_name, place in rows
            if is_schedule_visible(row.starts_at, row.entry_deadline, current)
        ]


def set_schedule_hidden(schedule_id: int, hidden: bool) -> dict[str, Any] | None:
    """大会を非表示にする、または表示に戻す。無ければ None。"""
    with Session(get_engine()) as session:
        row = session.get(ScheduledMatch, schedule_id)
        if row is None:
            return None
        row.hidden = hidden
        session.commit()
        session.refresh(row)
        venue = session.get(ScheduleVenue, (row.provider_url, row.venue, row.prefecture))
        provider_name = session.scalar(select(ScheduleSource.name).where(ScheduleSource.url == row.provider_url))
        place = venue and session.get(VenuePlace, (row.prefecture or venue.prefecture, venue.city, row.venue))
        return _serialize(row, venue, provider_name or "", place)


def hide_scheduled_matches(provider_url: str, external_ids: list[str]) -> int:
    """収集ジョブが大会以外と判定した行を非表示にする。画面で設定済みの行は変えない。"""
    statement = (
        update(ScheduledMatch)
        .where(
            ScheduledMatch.provider_url == provider_url,
            ScheduledMatch.external_id.in_(external_ids),
            ScheduledMatch.hidden.is_(None),
        )
        .values(hidden=True)
    )
    with Session(get_engine()) as session:
        result = session.execute(statement)
        session.commit()
        return int(result.rowcount)


def fetch_stored_schedules(provider_url: str) -> list[dict[str, Any]]:
    """収集元の登録済みの大会について、同じ大会かどうかの判定と、値の引き継ぎに使う項目を返す。"""
    with Session(get_engine()) as session:
        statement = (
            select(
                ScheduledMatch.external_id,
                ScheduledMatch.title,
                ScheduledMatch.starts_at,
                ScheduledMatch.venue,
                ScheduledMatch.entry_deadline,
                *(getattr(ScheduledMatch, name) for name in _FORMAT_FIELDS),
            )
            .where(ScheduledMatch.provider_url == provider_url)
            .order_by(ScheduledMatch.id.asc())
        )
        return [dict(row) for row in session.execute(statement).mappings()]


def upsert_scheduled_matches(provider_url: str, events: list[dict[str, Any]]) -> int:
    with Session(get_engine()) as session:
        for event in events:
            values = {**event, "provider_url": provider_url, "fetched_at": func.now()}
            statement = insert(ScheduledMatch).values(**values).on_conflict_do_update(
                constraint="scheduled_matches_provider_url_external_id_key",
                set_={key: values[key] for key in ("title", "starts_at", "entry_deadline", "venue", "prefecture", "competition", "source_url", *_FORMAT_FIELDS, "fetched_at")},
            )
            session.execute(statement)
        session.commit()
    return len(events)


def fetch_pending_venues(provider_urls: list[str], *, unknown_before: datetime, limit: int) -> list[dict[str, Any]]:
    """画面に出る今後の大会の会場のうち、所在地を調べていないものを開催日の順に返す。

    不明だった会場は、最後に調べたのが unknown_before より前なら含める。
    """
    today = datetime.now(JST).replace(hour=0, minute=0, second=0, microsecond=0)
    pending = (
        select(
            ScheduledMatch.provider_url,
            ScheduledMatch.venue,
            ScheduledMatch.prefecture.label("known_prefecture"),
            ScheduledMatch.title,
            ScheduledMatch.source_url,
            ScheduledMatch.starts_at,
            ScheduleSource.name.label("provider_name"),
            ScheduleSource.region,
        )
        .distinct(ScheduledMatch.provider_url, ScheduledMatch.venue, ScheduledMatch.prefecture)
        .outerjoin(ScheduleVenue, _VENUE_JOIN)
        .outerjoin(ScheduleSource, ScheduleSource.url == ScheduledMatch.provider_url)
        .where(
            ScheduledMatch.provider_url.in_(provider_urls),
            ScheduledMatch.venue != "",
            ScheduledMatch.starts_at >= today,
            or_(ScheduledMatch.entry_deadline.is_(None), ScheduledMatch.entry_deadline >= today.date()),
            ~ScheduledMatch.hidden.is_(True),
            or_(
                ScheduleVenue.venue.is_(None),
                and_(ScheduleVenue.city == "", ScheduleVenue.looked_up_at < unknown_before),
            ),
        )
        .order_by(
            ScheduledMatch.provider_url, ScheduledMatch.venue, ScheduledMatch.prefecture, ScheduledMatch.starts_at
        )
        .subquery()
    )
    columns = [column for column in pending.c if column.name != "starts_at"]
    with Session(get_engine()) as session:
        statement = select(*columns).order_by(pending.c.starts_at).limit(limit)
        return [dict(row) for row in session.execute(statement).mappings()]


def save_venue_location(
    provider_url: str,
    venue: str,
    known_prefecture: str,
    *,
    prefecture: str,
    city: str,
    evidence_url: str,
    looked_up_at: datetime,
) -> None:
    """会場の所在地を記録する。不明なら空文字を渡す。"""
    with Session(get_engine()) as session:
        session.merge(ScheduleVenue(
            provider_url=provider_url, venue=venue, known_prefecture=known_prefecture,
            prefecture=prefecture, city=city, evidence_url=evidence_url, looked_up_at=looked_up_at,
        ))
        session.commit()


def fetch_unregistered_venues(limit: int) -> list[dict[str, str]]:
    """画面に出る今後の大会の会場のうち、venue_places に無いものを返す。市区町村が不明な会場は除く。"""
    statement = (
        _upcoming_venues(_VENUE_PREFECTURE.label("prefecture"), ScheduleVenue.city, ScheduledMatch.venue)
        .outerjoin(VenuePlace, _PLACE_JOIN)
        .where(VenuePlace.venue.is_(None), _VENUE_PREFECTURE != "", ScheduleVenue.city != "")
        .limit(limit)
    )
    with Session(get_engine()) as session:
        return [dict(row) for row in session.execute(statement).mappings()]


def fetch_places_to_locate(located_before: datetime) -> list[dict[str, str]]:
    """今後の大会の会場のうち、緯度経度を取り直すものを返す。

    緯度経度が無い・located_before より古い・place_id が直された会場が対象。
    """
    statement = (
        _upcoming_venues(VenuePlace.prefecture, VenuePlace.city, VenuePlace.venue, VenuePlace.place_id)
        .join(VenuePlace, _PLACE_JOIN)
        .where(
            VenuePlace.place_id != "",
            or_(
                VenuePlace.located_at.is_(None),
                VenuePlace.located_at < located_before,
                VenuePlace.located_place_id != VenuePlace.place_id,
            ),
        )
    )
    with Session(get_engine()) as session:
        return [dict(row) for row in session.execute(statement).mappings()]


def _upcoming_venues(*columns: Any) -> Any:
    """画面に出る今後の大会の会場を、重複なく選ぶ文を作る。"""
    today = datetime.now(JST).replace(hour=0, minute=0, second=0, microsecond=0)
    return (
        select(*columns)
        .distinct()
        .select_from(ScheduledMatch)
        .join(ScheduleSource, ScheduleSource.url == ScheduledMatch.provider_url)
        .join(ScheduleVenue, _VENUE_JOIN)
        .where(
            ScheduleSource.enabled.is_(True),
            ~ScheduledMatch.hidden.is_(True),
            ScheduledMatch.venue != "",
            or_(
                ScheduledMatch.entry_deadline >= today.date(),
                and_(ScheduledMatch.entry_deadline.is_(None), ScheduledMatch.starts_at >= today),
            ),
        )
    )


def register_venue_place(
    prefecture: str,
    city: str,
    venue: str,
    *,
    place_id: str,
    latitude: float | None,
    longitude: float | None,
    searched_at: datetime,
) -> None:
    """検索した会場を登録する。人が直した内容を守るため、登録済みなら何もしない。"""
    with Session(get_engine()) as session:
        if session.get(VenuePlace, (prefecture, city, venue)) is not None:
            return
        session.add(VenuePlace(
            prefecture=prefecture, city=city, venue=venue, place_id=place_id, searched_at=searched_at,
            latitude=latitude, longitude=longitude,
            located_place_id=place_id, located_at=searched_at if place_id else None,
        ))
        session.commit()


def save_place_position(place_id: str, *, latitude: float, longitude: float, located_at: datetime) -> None:
    """取り直した緯度経度を、その place_id を持つすべての会場に記録する。"""
    with Session(get_engine()) as session:
        session.execute(
            update(VenuePlace)
            .where(VenuePlace.place_id == place_id)
            .values(latitude=latitude, longitude=longitude, located_place_id=place_id, located_at=located_at)
        )
        session.commit()


def clear_old_positions(located_before: datetime) -> int:
    """located_before より前に取った緯度経度を消す。place_id は残す。"""
    with Session(get_engine()) as session:
        result = session.execute(
            update(VenuePlace)
            .where(VenuePlace.located_at < located_before)
            .values(latitude=None, longitude=None, located_place_id="", located_at=None)
        )
        session.commit()
        return int(result.rowcount)


def fetch_source_page(url: str) -> dict[str, Any] | None:
    """収集元ページの前回の記録を返す。無ければ None。"""
    with Session(get_engine()) as session:
        row = session.get(ScheduleSourcePage, url)
        if row is None:
            return None
        return {
            "url": row.url,
            "content_hash": row.content_hash,
            "extractor_version": row.extractor_version,
            "extracted_events": row.extracted_events,
            "last_fetched_at": row.last_fetched_at,
            "last_extracted_at": row.last_extracted_at,
        }


def save_source_page(
    url: str,
    *,
    content_hash: str,
    extractor_version: str,
    extracted_events: list[dict[str, Any]],
    fetched_at: datetime,
    extracted_at: datetime,
) -> None:
    """収集元ページの本文ハッシュと抽出結果を記録する。"""
    values = {
        "url": url,
        "content_hash": content_hash,
        "extractor_version": extractor_version,
        "extracted_events": extracted_events,
        "last_fetched_at": fetched_at,
        "last_extracted_at": extracted_at,
    }
    statement = insert(ScheduleSourcePage).values(**values).on_conflict_do_update(
        index_elements=[ScheduleSourcePage.url],
        set_={key: values[key] for key in values if key != "url"},
    )
    with Session(get_engine()) as session:
        session.execute(statement)
        session.commit()


def _serialize(
    row: ScheduledMatch,
    venue: ScheduleVenue | None = None,
    provider_name: str = "",
    place: VenuePlace | None = None,
) -> dict[str, Any]:
    # place_id が直されたあと、取り直すまでは古い位置を出さない
    located = place is not None and place.place_id != "" and place.located_place_id == place.place_id
    return {"id": row.id, "external_id": row.external_id, "title": row.title,
            "starts_at": row.starts_at.isoformat(),
            "entry_deadline": row.entry_deadline.isoformat() if row.entry_deadline else None,
            "venue": row.venue,
            # 収集元の記載を優先し、無ければ調べた結果を使う。不明なら空文字
            "prefecture": row.prefecture or (venue.prefecture if venue else ""),
            "city": venue.city if venue else "",
            # 会場の位置。分からなければ None
            "latitude": place.latitude if located else None,
            "longitude": place.longitude if located else None,
            "competition": row.competition, "source_url": row.source_url,
            "provider_url": row.provider_url,
            "provider_name": provider_name,
            **{name: getattr(row, name) for name in _FORMAT_FIELDS},
            "hidden": bool(row.hidden),
            "fetched_at": row.fetched_at.isoformat()}
