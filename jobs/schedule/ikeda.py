"""池田市卓球協会の大会要項（Excel）を LLM を使わずに大会情報へ変換する。

ページには年度ごとの Excel へのリンクだけがある。Excel の「入力用」シートに全大会の
大会名・日付・場所・種目・申込締切日の表があり、開始時刻は大会ごとの要項シートにある。
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time as clock_time
import hashlib
from html.parser import HTMLParser
from io import BytesIO
import re
import time
from typing import Any
import unicodedata
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from jobs.schedule.schemas import EventKind, EventStatus, ExtractedEvent, ListedEvent, SourceDocument


IKEDA_HOSTS = {"ikeda.in", "www.ikeda.in"}
IKEDA_PAGE_PATH = "/index.php"
IKEDA_PAGE_QUERY = "youkou-"
IKEDA_PREFECTURE = "大阪府"
IKEDA_CITY = "池田市"
# 同じサイトへ続けてアクセスするときにあける秒数（収集方針の「取得のマナー」）
FILE_INTERVAL_SEC = 5

_TOKYO = ZoneInfo("Asia/Tokyo")
_ORGANIZER = "池田市卓球協会"
_LINK_KEYWORD = "大会要項"  # 同じページの「加盟申込書」も Excel なので、リンクの文字で選ぶ
_LIST_SHEET = "入力用"
_REQUIRED_HEADERS = ("大会名", "日付", "場所", "種目", "申込締切日")
_VENUE_TABLE_HEADERS = ["場所", "住所"]
_DATE_LABELS = {"日時", "日程"}
_NON_TOURNAMENT_PATTERN = re.compile(r"講習会|練習会|教室")
_UNDECIDED_PATTERN = re.compile(r"未定|中止|延期")
_TIME_PATTERN = re.compile(r"(午後)?\s*(\d{1,2})(?::(\d{2})|時\s*(?:(半)|(\d{1,2})分)?)")

# Excel の URL を受け取り、ファイルの中身を返す関数
FileFetcher = Callable[[str], bytes]
_Row = Sequence[Any]


@dataclass
class IkedaSchedule:
    """読み取った大会と、住所が池田市と確認できた会場の {会場名: 根拠の URL}。"""

    events: list[ExtractedEvent] = field(default_factory=list)
    venues: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def is_ikeda_page(source_url: str) -> bool:
    """URL が池田市卓球協会の「大会の要項と申込書」のページなら True。"""
    parsed = urlparse(source_url)
    return (
        (parsed.hostname or "").lower() in IKEDA_HOSTS
        and parsed.path == IKEDA_PAGE_PATH
        and parsed.query == IKEDA_PAGE_QUERY
    )


def collect_ikeda_schedule(
    document: SourceDocument,
    fetch_file: FileFetcher,
    *,
    sleep: Callable[[float], None] | None = None,
) -> IkedaSchedule:
    """ページにある大会要項の Excel をすべて読む。読めない Excel は errors に残す。"""
    parser = _LinkParser(document.source_url)
    parser.feed(document.text)
    if not parser.urls:
        raise ValueError("Ikeda page did not contain a link to the tournament workbook")

    schedule = IkedaSchedule()
    for url in dict.fromkeys(parser.urls):
        (sleep or time.sleep)(FILE_INTERVAL_SEC)
        try:
            _read_workbook(fetch_file(url), url, schedule)
        except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の年度の Excel を止めない
            schedule.errors.append(f"{url}: {exc}")
    return schedule


class _LinkParser(HTMLParser):
    """リンクの文字に「大会要項」を含む .xlsx の URL を集める。"""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.urls: list[str] = []
        self._url = ""
        self._text = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "a":
            self._url = urljoin(self.base_url, dict(attrs).get("href") or "")
            self._text = ""

    def handle_data(self, data: str) -> None:
        self._text += data

    def handle_endtag(self, tag: str) -> None:
        if tag != "a" or not self._url:
            return
        if urlparse(self._url).path.lower().endswith(".xlsx") and _LINK_KEYWORD in self._text:
            self.urls.append(self._url)
        self._url = ""


def _read_workbook(raw: bytes, url: str, schedule: IkedaSchedule) -> None:
    workbook = load_workbook(BytesIO(raw), read_only=True, data_only=True)
    try:
        if _LIST_SHEET not in workbook.sheetnames:
            raise ValueError(f"sheet not found: {_LIST_SHEET}")
        rows = list(workbook[_LIST_SHEET].iter_rows(values_only=True))
        start_times: dict[tuple[str, date], clock_time] = {}
        for sheet in workbook.worksheets:
            if sheet.title != _LIST_SHEET:
                start_times.update(_start_time_in(list(sheet.iter_rows(values_only=True))))
    finally:
        workbook.close()

    if not rows:
        raise ValueError(f"sheet is empty: {_LIST_SHEET}")
    headers = [_text(value) for value in rows[0]]
    missing = [name for name in _REQUIRED_HEADERS if name not in headers]
    if missing:
        raise ValueError(f"columns not found: {', '.join(missing)}")
    columns = {name: headers.index(name) for name in _REQUIRED_HEADERS}

    found = 0
    for index, row in enumerate(rows[1:], start=1):
        # 大会の表の下に、会場の住所の表が続く
        if [_text(value) for value in row[:2]] == _VENUE_TABLE_HEADERS:
            schedule.venues.update(_ikeda_venues(rows[index + 1 :], url))
            break
        cells = {name: _cell(row, column) for name, column in columns.items()}
        title = _text(cells["大会名"])
        day = _date(cells["日付"])
        if not title or day is None:
            # 日付が空・未定の行は、日程が決まっていないので載せない
            raw_date = _text(cells["日付"])
            if title and raw_date and not _UNDECIDED_PATTERN.search(raw_date):
                schedule.errors.append(f"{url}: unreadable date for {title}: {raw_date}")
            continue
        found += 1
        schedule.events.append(_to_event(title, day, cells, start_times.get((_key(title), day))))
    if not found:
        raise ValueError(f"no dated tournaments in sheet: {_LIST_SHEET}")


def _to_event(title: str, day: date, cells: dict[str, Any], start_time: clock_time | None) -> ExtractedEvent:
    event_type = _text(cells["種目"])
    kind: EventKind = "other" if _NON_TOURNAMENT_PATTERN.search(title) else "tournament"
    return ListedEvent(
        external_id=_external_id(title, day),
        title=title,
        kind=kind,
        starts_at=datetime.combine(day, start_time or clock_time(), tzinfo=_TOKYO),
        entry_deadline=_date(cells["申込締切日"]),
        venue=_text(cells["場所"]),
        competition=f"{_ORGANIZER}（{event_type}）" if event_type else _ORGANIZER,
        # Excel の URL は年度で変わり、開くとダウンロードになるので、リンク先は元のページにする
        detail_url=None,
        status=_status(title),
        evidence="Ikeda workbook row",
        confidence=1.0,
        prefecture=IKEDA_PREFECTURE,
    )


def _external_id(title: str, day: date) -> str:
    """年度と大会名から ID を作る。年度の中で開催日が変わっても、同じ大会として上書きできる。"""
    fiscal_year = day.year if day.month >= 4 else day.year - 1
    return "ikeda-" + hashlib.sha256(f"{fiscal_year}|{_key(title)}".encode("utf-8")).hexdigest()[:24]


def _status(title: str) -> EventStatus:
    if "中止" in title:
        return "cancelled"
    return "postponed" if "延期" in title else "scheduled"


def _start_time_in(rows: list[_Row]) -> dict[tuple[str, date], clock_time]:
    """要項シートの「日時」の行から開始時刻を読む。先頭行の大会名と開催日を鍵にする。"""
    title = next((_key(_text(value)) for value in (rows[0] if rows else ()) if _text(value)), "")
    for row in rows:
        if not any(_text(value) in _DATE_LABELS for value in row):
            continue
        day = next((found for value in row if (found := _date(value))), None)
        matched = _TIME_PATTERN.search(" ".join(_text(value) for value in row if isinstance(value, str)))
        if day is None or matched is None:
            return {}
        afternoon, hour, colon_minute, half, minute = matched.groups()
        hour24 = int(hour) + (12 if afternoon and int(hour) < 12 else 0)
        try:
            return {(title, day): clock_time(hour24, 30 if half else int(colon_minute or minute or 0))}
        except ValueError:
            return {}
    return {}


def _ikeda_venues(rows: list[_Row], url: str) -> dict[str, str]:
    """会場の住所の表から、住所が池田市の会場を集める。表は空行で終わる。"""
    venues: dict[str, str] = {}
    for row in rows:
        name = _text(_cell(row, 0))
        if not name:
            break
        if IKEDA_CITY in _text(_cell(row, 1)):
            venues[name] = url
    return venues


def _cell(row: _Row, index: int) -> Any:
    return row[index] if index < len(row) else None


def _text(value: Any) -> str:
    """セルの値を、全角・半角と空白をそろえた文字列にする。"""
    return "" if value is None else " ".join(unicodedata.normalize("NFKC", str(value)).split())


def _key(title: str) -> str:
    return "".join(title.split()).lower()


def _date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None
