"""P4match の大会一覧（旧形式）を LLM を使わずに大会情報へ変換する。

一覧は全国の大会を 1 ページに並べた HTML で、各行の ``data-city`` に都道府県番号
（JIS の都道府県コード。26=京都府、27=大阪府）、``data-date`` に年つきの日時が入っている。
本文が大きく（約 1MB）、LLM に渡すと費用がかかるため、行の属性から直接読み取り、
指定した都道府県の行だけを残す。
"""

from __future__ import annotations

from datetime import datetime, time
from html.parser import HTMLParser
import os
import re
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from jobs.schedule.schemas import ExtractedEvent, SourceDocument


P4MATCH_HOSTS = {"p4match.com", "www.p4match.com"}
P4MATCH_LIST_PATH = "/game/game_list.php"
DEFAULT_PREFECTURES = frozenset({26, 27})  # 京都府・大阪府
_TOKYO = ZoneInfo("Asia/Tokyo")
_TIME_PATTERN = re.compile(r"(\d{1,2}):(\d{2})")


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
    """一覧の HTML から、指定した都道府県の大会を取り出す。同じ大会が 2 回載っていても 1 件にする。"""
    targets = prefectures if prefectures is not None else configured_prefectures()
    parser = _ListParser()
    parser.feed(document.text)
    if not parser.rows:
        raise ValueError("P4match list did not contain any game rows")

    events: dict[str, ExtractedEvent] = {}
    for row in parser.rows:
        if row.city not in targets or row.game_id in events:
            continue
        event = _to_event(row)
        if event is not None:
            events[row.game_id] = event
    return list(events.values())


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
    start_time = time(int(shown.group(1)), int(shown.group(2))) if shown else listed_at.time()
    starts_at = datetime.combine(listed_at.date(), start_time, tzinfo=_TOKYO)
    venue = next((text for text in row.paragraphs if text and text != row.title), "")
    competition = f"P4match（{row.event}）" if row.event else "P4match"
    return ExtractedEvent(
        external_id=f"p4match-{row.game_id}",
        title=row.title,
        starts_at=starts_at,
        venue=venue,
        competition=competition,
        detail_url=row.detail_href or None,
        status="scheduled",
        evidence="P4match list row",
        confidence=1.0,
    )


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()
