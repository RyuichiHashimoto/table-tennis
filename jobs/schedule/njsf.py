"""新日本スポーツ連盟の卓球ページを LLM を使わずに大会情報へ変換する。

一覧には全国の大会の名前・開催日・リンクだけが並び、会場・種目・申込締切は大会ごとの
詳細ページにある。一覧の各行の class（``eo-event-venue-osaka`` など）で開催地を判定し、
対象の府県の大会だけ詳細ページを読む。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
from html.parser import HTMLParser
import re
import time
import unicodedata
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

from jobs.schedule.schemas import EventStatus, ExtractedEvent, ListedEvent, SourceDocument


NJSF_HOST = "www.njsf.net"
NJSF_LIST_PATH = "/zenkoku/tabletennis"
NJSF_EVENT_PATH = "/zenkoku/events/event/"
TARGET_PREFECTURES = {"kyoto": "京都府", "osaka": "大阪府"}
# 同じサイトへ続けてアクセスするときにあける秒数（収集方針の「取得のマナー」）
DETAIL_INTERVAL_SEC = 5

_TOKYO = ZoneInfo("Asia/Tokyo")
_VENUE_CLASS_PREFIX = "eo-event-venue-"
_SLUG_PREFECTURE_PATTERN = re.compile(r"\d([a-z]+)(?:-\d+)?$")
_LIST_DATE_PATTERN = re.compile(r"(\d{4})年\s*(\d{1,2})月\s*(\d{1,2})日(?:\s*(\d{1,2}):(\d{2})\s*(AM|PM))?")
_FIELD_PATTERN = re.compile(r"^(会場|競技種目|種目|申込締切|申込期間)\s*[：:]\s*(.*)$")
_RANGE_PATTERN = re.compile(r"[~〜]|から")
_DEADLINE_PATTERN = re.compile(r"(?:(?:(\d{4})年\s*)?(\d{1,2})月\s*)?(\d{1,2})日")

# 詳細ページの URL を受け取り、本文のテキストを返す関数
DetailFetcher = Callable[[str], str]


def is_njsf_list(source_url: str) -> bool:
    """URL が新日本スポーツ連盟の卓球ページなら True。"""
    parsed = urlparse(source_url)
    return (parsed.hostname or "").lower() == NJSF_HOST and parsed.path.rstrip("/") == NJSF_LIST_PATH


def collect_njsf_events(
    document: SourceDocument,
    fetch_detail: DetailFetcher,
    *,
    sleep: Callable[[float], None] | None = None,
) -> tuple[list[ExtractedEvent], list[str]]:
    """対象の府県の大会を集め、(大会の一覧, 詳細ページのエラー) を返す。

    詳細ページを読めなかった大会は含めない。登録済みの会場や締切を空で上書きしないため。
    """
    parser = _ListParser(document.source_url)
    parser.feed(document.text)
    if not parser.rows:
        raise ValueError("NJSF page did not contain any event rows")

    targets = {row.slug: row for row in parser.rows if row.prefecture in TARGET_PREFECTURES}
    events: list[ExtractedEvent] = []
    errors: list[str] = []
    for row in targets.values():
        (sleep or time.sleep)(DETAIL_INTERVAL_SEC)
        try:
            events.append(_to_event(row, fetch_detail(row.url)))
        except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の大会を止めない
            errors.append(f"{row.url}: {exc}")
    return events, errors


class _Row:
    def __init__(self, classes: list[str]) -> None:
        self.venue_slug = next(
            (name.removeprefix(_VENUE_CLASS_PREFIX) for name in classes if name.startswith(_VENUE_CLASS_PREFIX)), ""
        )
        self.url = ""
        self.title = ""
        self.text = ""

    @property
    def slug(self) -> str:
        return urlparse(self.url).path.rstrip("/").rsplit("/", 1)[-1]

    @property
    def prefecture(self) -> str:
        """開催地の分類を使い、付いていない行だけ URL の末尾（2027-0128osaka など）から読む。"""
        if self.venue_slug:
            return self.venue_slug
        matched = _SLUG_PREFECTURE_PATTERN.search(self.slug)
        return matched.group(1) if matched else ""


class _ListParser(HTMLParser):
    """``<ul class="eo-events">`` の行から、開催地・大会名・リンク・開催日を集める。"""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.rows: list[_Row] = []
        self._in_list = False
        self._row: _Row | None = None
        self._in_link = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr = {key: value or "" for key, value in attrs}
        classes = attr.get("class", "").split()
        if tag == "ul" and "eo-events" in classes:
            self._in_list = True
        elif tag == "li" and self._in_list:
            self._row = _Row(classes)
        elif tag == "a" and self._row is not None and not self._row.url:
            url = urljoin(self.base_url, attr.get("href", ""))
            parsed = urlparse(url)
            if parsed.hostname == NJSF_HOST and parsed.path.startswith(NJSF_EVENT_PATH):
                self._row.url = url
                self._in_link = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._in_link = False
        elif tag == "li" and self._row is not None:
            if self._row.url:
                self.rows.append(self._row)
            self._row = None
        elif tag == "ul":
            self._in_list = False

    def handle_data(self, data: str) -> None:
        if self._row is None:
            return
        if self._in_link:
            self._row.title += data
        else:
            self._row.text += data


def _to_event(row: _Row, detail_text: str) -> ExtractedEvent:
    title = " ".join(row.title.split())
    starts_at = _starts_at(row.text)
    fields = _detail_fields(detail_text)
    if not fields:
        raise ValueError("detail page did not contain event fields")
    event_type = fields.get("競技種目") or fields.get("種目", "")
    deadline_text = fields.get("申込締切") or fields.get("申込期間", "")
    return ListedEvent(
        external_id=f"njsf-{row.slug}",
        title=title,
        kind="tournament",
        starts_at=starts_at,
        entry_deadline=_entry_deadline(deadline_text, starts_at.date()),
        venue=fields.get("会場", ""),
        competition=f"新日本スポーツ連盟（{event_type}）" if event_type else "新日本スポーツ連盟",
        detail_url=row.url,
        status=_status(title),
        evidence="NJSF event page",
        confidence=1.0,
        prefecture=TARGET_PREFECTURES.get(row.prefecture, ""),
    )


def _starts_at(text: str) -> datetime:
    matched = _LIST_DATE_PATTERN.search(text)
    if matched is None:
        raise ValueError("event date was not found in the list")
    year, month, day, hour, minute, meridiem = matched.groups()
    hour24 = int(hour) % 12 + (12 if meridiem == "PM" else 0) if hour else 0
    return datetime(int(year), int(month), int(day), hour24, int(minute or 0), tzinfo=_TOKYO)


def _status(title: str) -> EventStatus:
    if "中止" in title:
        return "cancelled"
    return "postponed" if "延期" in title else "scheduled"


def _detail_fields(text: str) -> dict[str, str]:
    """「会場：〇〇」の形の行を読む。同じ項目が複数あれば最初のものを使う。"""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        matched = _FIELD_PATTERN.match(line.strip())
        if matched:
            fields.setdefault(matched.group(1), matched.group(2).strip())
    return fields


def _entry_deadline(text: str, start_date: date) -> date | None:
    """締切日、または申込期間の最終日を返す。年が無ければ、開催日以前で最も近い年とする。"""
    parts = _RANGE_PATTERN.split(unicodedata.normalize("NFKC", text), maxsplit=1)
    matched = _DEADLINE_PATTERN.search(parts[-1])
    if matched is None:
        return None
    year, month, day = matched.groups()
    if month is None:
        # 「12月1日～20日」のように月を省いた書き方では、開始日の年月を引き継ぐ
        first = _DEADLINE_PATTERN.search(parts[0])
        if first is None or first.group(2) is None:
            return None
        year, month = first.group(1), first.group(2)
    try:
        if year:
            return date(int(year), int(month), int(day))
        is_same_year = (int(month), int(day)) <= (start_date.month, start_date.day)
        return date(start_date.year if is_same_year else start_date.year - 1, int(month), int(day))
    except ValueError:
        return None
