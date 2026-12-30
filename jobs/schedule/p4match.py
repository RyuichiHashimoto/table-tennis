"""P4match の大会一覧（旧形式）を LLM を使わずに大会情報へ変換する。

一覧は全国の大会を 1 ページに並べた HTML で、各行の ``data-city`` に都道府県番号
（JIS の都道府県コード。26=京都府、27=大阪府）、``data-date`` に年つきの日時が入っている。
本文が大きく（約 1MB）、LLM に渡すと費用がかかるため、行の属性から直接読み取り、
指定した都道府県の行だけを残す。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time as clock_time
from html.parser import HTMLParser
import os
import re
import time
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from jobs.schedule.prefectures import PREFECTURES
from jobs.schedule.details import DETAIL_INTERVAL_SEC, MAX_DETAIL_PAGES, fill_format
from jobs.schedule.event_format import combine_formats
from jobs.schedule.schemas import (
    EventFormat,
    EventType,
    ExtractedEvent,
    GenderRule,
    ListedEvent,
    ScheduleRecord,
    SourceDocument,
    StoredSchedule,
)


P4MATCH_HOSTS = {"p4match.com", "www.p4match.com"}
P4MATCH_LIST_PATH = "/game/game_list.php"
DEFAULT_PREFECTURES = frozenset({26, 27})  # 京都府・大阪府
_TOKYO = ZoneInfo("Asia/Tokyo")
_TIME_PATTERN = re.compile(r"(\d{1,2}):(\d{2})")
_DEADLINE_PATTERN = re.compile(r"^(\d{1,2})/(\d{1,2})")
_DEADLINE_CELL_INDEX = 5  # 締切日の列がある表では 6 列目
# 一覧の種目の略号の 2 文字目（混S・混W・混P）と、大会ページの「種目」の値
_LIST_TYPES: dict[str, EventType] = {"S": "singles", "D": "doubles", "W": "doubles", "P": "team"}
_DETAIL_TYPES: dict[str, EventType] = {
    "個人戦": "singles",
    "シングルス": "singles",
    "ダブルス": "doubles",
    "ペアマッチ": "team",
    "団体戦": "team",
}
_DETAIL_BLOCK_PATTERN = re.compile(r"^種目\d+$")


def is_p4match_list(source_url: str) -> bool:
    """URL が P4match の大会一覧なら True。"""
    parsed = urlparse(source_url)
    return (parsed.hostname or "").lower() in P4MATCH_HOSTS and parsed.path == P4MATCH_LIST_PATH


def configured_prefectures(raw_value: str | None = None) -> frozenset[int]:
    """収集する都道府県番号を ``SCHEDULE_P4MATCH_PREFECTURES`` から読み取る。省略時は京都府・大阪府。"""
    raw = raw_value if raw_value is not None else os.getenv("SCHEDULE_P4MATCH_PREFECTURES", "")
    values = [value.strip() for value in raw.replace("\n", ",").split(",") if value.strip()]
    if not values:
        return DEFAULT_PREFECTURES
    try:
        codes = frozenset(int(value) for value in values)
    except ValueError as exc:
        raise ValueError("SCHEDULE_P4MATCH_PREFECTURES must be comma-separated prefecture codes (1-47)") from exc
    if any(not 1 <= code <= 47 for code in codes):
        raise ValueError("SCHEDULE_P4MATCH_PREFECTURES must be comma-separated prefecture codes (1-47)")
    return codes


def parse_p4match_list(
    document: SourceDocument,
    prefectures: frozenset[int] | None = None,
) -> list[ExtractedEvent]:
    """一覧の HTML から、指定した都道府県の大会を取り出す。

    同じ大会が複数の表に載っていても 1 件にする。締切日の列は一部の表にしか無いので、
    どれかの表に締切日があればそれを使う。
    """
    targets = prefectures if prefectures is not None else configured_prefectures()
    parser = _ListParser()
    parser.feed(document.text)
    if not parser.rows:
        raise ValueError("P4match list did not contain any game rows")

    events: dict[str, ExtractedEvent] = {}
    for row in parser.rows:
        if row.city not in targets:
            continue
        event = _to_event(row)
        if event is None:
            continue
        known = events.get(row.game_id)
        if known is None:
            events[row.game_id] = event
        elif known.entry_deadline is None and event.entry_deadline is not None:
            events[row.game_id] = known.model_copy(update={"entry_deadline": event.entry_deadline})
    return list(events.values())


def fill_p4match_formats(
    records: list[ScheduleRecord],
    stored: list[StoredSchedule],
    fetch_detail: Callable[[str], str],
    *,
    sleep: Callable[[float], None] | None = None,
) -> tuple[list[ScheduleRecord], list[str]]:
    """一覧に種目が無い大会を大会ページで補い、(大会の一覧, エラー) を返す。

    前に読んだ大会は登録済みの値を使い、1 回に読むページ数には上限を設ける。残りは次の回で読む。
    """
    stored_by_id = {item.external_id: item for item in stored}
    filled: list[ScheduleRecord] = []
    errors: list[str] = []
    fetched = 0
    for record in sorted(records, key=lambda item: item.starts_at):
        known = stored_by_id.get(record.external_id)
        if known is not None:
            record = fill_format(record, known.event_format)
        # 種目が分かっていれば読まない。混合の団体戦などは、大会ページにも男女の内訳が無い
        if not record.event_types and fetched < MAX_DETAIL_PAGES:
            fetched += 1
            (sleep or time.sleep)(DETAIL_INTERVAL_SEC)
            try:
                record = fill_format(record, parse_p4match_detail(fetch_detail(record.source_url)))
            except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の大会を止めない
                errors.append(f"{record.source_url}: {exc}")
        filled.append(record)
    return filled, errors


def parse_p4match_detail(text: str) -> EventFormat:
    """大会ページの本文にある「種目1」以降の「種目」「性別」の値を読む。"""
    lines = [line.strip() for line in text.splitlines()]
    starts = [index for index, line in enumerate(lines) if _DETAIL_BLOCK_PATTERN.match(line)]
    if not starts:
        raise ValueError("P4match detail page did not contain event fields")
    formats = []
    for start, end in zip(starts, [*starts[1:], len(lines)]):
        block = lines[start + 1 : end]
        event_type = _DETAIL_TYPES.get(_value_after(block, "種目"))
        gender = _value_after(block, "性別")
        formats.append(
            EventFormat(event_types=[event_type] if event_type else [], gender_rule=_gender_rule(event_type, gender))
        )
    return combine_formats(formats)


def _value_after(lines: list[str], label: str) -> str:
    """見出しの次の行を返す。無ければ空文字。"""
    return next((value for name, value in zip(lines, lines[1:]) if name == label), "")


def _list_format(label: str) -> EventFormat:
    """一覧の「混S」などの略号を読む。知らない書き方なら不明とする。"""
    if len(label) != 2 or label[1] not in _LIST_TYPES:
        return EventFormat()
    event_type = _LIST_TYPES[label[1]]
    return EventFormat(event_types=[event_type], gender_rule=_gender_rule(event_type, label[0]))


def _gender_rule(event_type: EventType | None, gender: str) -> GenderRule:
    if gender.startswith("女"):
        return "women"
    if gender.startswith("混") or gender == "男女混合":
        # ダブルスと団体戦の「混合」は、男女のペアが要るのか、誰でもよいのかを区別できない
        return "open" if event_type == "singles" else "unknown"
    return "men" if gender.startswith("男") else "unknown"


class _Row:
    def __init__(self, game_id: str, city: int, date: str) -> None:
        self.game_id = game_id
        self.city = city
        self.date = date
        self.cells: list[str] = []
        self.title = ""
        self.detail_href = ""
        self.paragraphs: list[str] = []
        self.event = ""


class _ListParser(HTMLParser):
    """``<tr class="list_item">`` の行から、属性とセルの文字を集める。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[_Row] = []
        self._row: _Row | None = None
        self._cell: list[str] | None = None
        self._paragraph: list[str] | None = None
        self._link: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        if tag == "tr" and "list_item" in attr.get("class", "").split():
            try:
                city = int(attr.get("data-city", ""))
            except ValueError:
                return
            if attr.get("data-id") and attr.get("data-date"):
                self._row = _Row(attr["data-id"], city, attr["data-date"])
            return
        if self._row is None:
            return
        if tag == "td":
            self._cell = []
            if attr.get("data-event"):
                self._row.event = attr["data-event"]
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")
        elif tag == "p":
            self._paragraph = []
        elif tag == "a" and "game_detail.php" in attr.get("href", ""):
            self._row.detail_href = attr["href"]
            self._link = []

    def handle_endtag(self, tag: str) -> None:
        if self._row is None:
            return
        if tag == "a" and self._link is not None:
            self._row.title = _squash("".join(self._link))
            self._link = None
        elif tag == "p" and self._paragraph is not None:
            self._row.paragraphs.append(_squash("".join(self._paragraph)))
            self._paragraph = None
        elif tag == "td" and self._cell is not None:
            self._row.cells.append(_squash("".join(self._cell)))
            self._cell = None
        elif tag == "tr":
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        for buffer in (self._cell, self._paragraph, self._link):
            if buffer is not None:
                buffer.append(data)


def _to_event(row: _Row) -> ExtractedEvent | None:
    if not row.title:
        return None
    try:
        listed_at = datetime.fromisoformat(row.date)
    except ValueError:
        return None
    # data-date は開始の 30 分前（集合）になっているので、時刻は表示されている開始時刻を使う
    shown = _TIME_PATTERN.search(row.cells[1]) if len(row.cells) > 1 else None
    start_time = clock_time(int(shown.group(1)), int(shown.group(2))) if shown else listed_at.time()
    starts_at = datetime.combine(listed_at.date(), start_time, tzinfo=_TOKYO)
    venue = next((text for text in row.paragraphs if text and text != row.title), "")
    competition = f"P4match（{row.event}）" if row.event else "P4match"
    return ListedEvent(
        external_id=f"p4match-{row.game_id}",
        title=row.title,
        kind="tournament",
        starts_at=starts_at,
        entry_deadline=_entry_deadline(row, starts_at.date()),
        venue=venue,
        competition=competition,
        detail_url=row.detail_href or None,
        status="scheduled",
        evidence="P4match list row",
        confidence=1.0,
        prefecture=_prefecture(row.city),
        **_list_format(row.event).model_dump(),
    )


def _prefecture(code: int) -> str:
    """JIS の都道府県コードを都道府県名にする。"""
    return PREFECTURES[code - 1] if 1 <= code <= len(PREFECTURES) else ""


def _entry_deadline(row: _Row, start_date: date) -> date | None:
    """締切日の列（月/日）を日付にする。年は書かれていないので、開催日以前で最も近い年とする。"""
    if len(row.cells) <= _DEADLINE_CELL_INDEX:
        return None
    shown = _DEADLINE_PATTERN.match(row.cells[_DEADLINE_CELL_INDEX])
    if shown is None:
        return None
    month, day = int(shown.group(1)), int(shown.group(2))
    try:
        year = start_date.year if (month, day) <= (start_date.month, start_date.day) else start_date.year - 1
        return date(year, month, day)
    except ValueError:
        return None


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
