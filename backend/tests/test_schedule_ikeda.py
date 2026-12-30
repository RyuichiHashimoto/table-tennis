import unittest
from datetime import date, datetime, timedelta, timezone
from io import BytesIO
from unittest.mock import patch

from openpyxl import Workbook

from jobs.schedule.ikeda import collect_ikeda_schedule, is_ikeda_page
from jobs.schedule.schemas import SourceDocument
from jobs.schedule.service import _import_source
from jobs.schedule.sources import _detect_kind


PAGE_URL = "https://www.ikeda.in/index.php?youkou-"
FILE_URL = "https://ikeda.in:443/swfu/d/12026.xlsx"
PAGE = (
    '<a href="https://ikeda.in:443/swfu/d/20260401.xlsx"><strong>加盟申込書</strong></a>'
    f'<h4><a href="{FILE_URL}"><strong>2026年度 池田市卓球協会大会要項と申込書</strong></a> Excel</h4>'
)
HEADERS = ("大会名", "日付", "場所", "種目", "申込締切日")
VENUE = "池田市総合スポーツセンター"


def page(text: str = PAGE) -> SourceDocument:
    return SourceDocument(
        source_url=PAGE_URL, content_type="text/html", kind="ikeda", text=text, fetched_at=datetime.now(timezone.utc)
    )


def workbook(*rows: tuple, details: tuple = (), headers: tuple = HEADERS, sheet: str = "入力用") -> bytes:
    """rows は大会の行、details は要項シートの (大会名, 開催日, 時刻の文字)。"""
    book = Workbook()
    listing = book.active
    listing.title = sheet
    venue_table = (
        (), ("場所", "住所", "電話"), (VENUE, "〒563－0038　池田市荘園２丁目"), ("箕面市民体育館", "箕面市"),
        (), ("申込先", "池田市天神１丁目"),
    )
    for row in (headers, *rows, *venue_table):
        listing.append(row)
    for index, (title, day, shown) in enumerate(details):
        detail = book.create_sheet(f"要項{index}")
        for row in ((title,), (), ("1.", "日時", day, None, shown)):
            detail.append(row)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def collect(raw: bytes, text: str = PAGE):
    return collect_ikeda_schedule(page(text), lambda _url: raw, sleep=lambda _sec: None)


class AllowAllRobots:
    def ensure_allowed(self, _url: str) -> None:
        return None


class IkedaScheduleTest(unittest.TestCase):
    DAY = datetime(2027, 1, 17)

    def test_detects_only_the_guideline_page(self) -> None:
        self.assertEqual("ikeda", _detect_kind(PAGE_URL, "text/html"))
        self.assertFalse(is_ikeda_page("https://www.ikeda.in/index.php?taikai-"))
        self.assertFalse(is_ikeda_page("https://example.com/index.php?youkou-"))

    def test_reads_only_the_guideline_workbook(self) -> None:
        fetched: list[str] = []
        raw = workbook(
            ("第27回　ミックスダブルス", self.DAY, VENUE, "団体戦", datetime(2027, 1, 2)),
            details=(("第27回ミックスダブルス", self.DAY, "９時半　～　開会式"),),
        )
        schedule = collect_ikeda_schedule(
            page(), lambda url: fetched.append(url) or raw, sleep=lambda _sec: None
        )

        self.assertEqual([FILE_URL], fetched)
        self.assertEqual([], schedule.errors)
        event = schedule.events[0]
        self.assertEqual("第27回 ミックスダブルス", event.title)
        self.assertEqual("2027-01-17T09:30:00+09:00", event.starts_at.isoformat())
        self.assertEqual(date(2027, 1, 2), event.entry_deadline)
        self.assertEqual("池田市卓球協会（団体戦）", event.competition)
        self.assertEqual({VENUE: FILE_URL}, schedule.venues)

    def test_reads_start_time_formats(self) -> None:
        cases = {"９時　～": "09:00", "９時30分 ～": "09:30", "午後1時": "13:00", "13:15 開始": "13:15", "未定": "00:00"}
        for shown, expected in cases.items():
            with self.subTest(shown=shown):
                raw = workbook(("大会", self.DAY, VENUE), details=(("大会", self.DAY, shown),))
                self.assertEqual(expected, collect(raw).events[0].starts_at.strftime("%H:%M"))

    def test_ignores_start_time_of_another_date(self) -> None:
        raw = workbook(("大会", self.DAY, VENUE), details=(("大会", datetime(2026, 1, 18), "９時"),))
        self.assertEqual("00:00", collect(raw).events[0].starts_at.strftime("%H:%M"))

    def test_skips_undated_rows_and_reports_unreadable_dates(self) -> None:
        schedule = collect(workbook(
            ("大会", self.DAY, VENUE), ("卓球講習会",), ("別の大会", "未定"), ("読めない大会", "1月第3日曜"),
            ("卓球教室", self.DAY, VENUE),
        ))
        self.assertEqual([("大会", "tournament"), ("卓球教室", "other")], [(e.title, e.kind) for e in schedule.events])
        self.assertEqual(1, len(schedule.errors))
        self.assertIn("読めない大会", schedule.errors[0])

    def test_id_survives_date_change_within_fiscal_year(self) -> None:
        def event_id(day: datetime) -> str | None:
            return collect(workbook(("記念大会", day, VENUE))).events[0].external_id

        self.assertEqual(event_id(datetime(2026, 12, 6)), event_id(self.DAY))
        self.assertNotEqual(event_id(self.DAY), event_id(datetime(2027, 4, 4)))

    def test_reports_changed_layout(self) -> None:
        row = ("大会", self.DAY, VENUE)
        broken = {
            "sheet": workbook(row, sheet="一覧"),
            "column": workbook(row, headers=("大会名", "開催日", "場所", "種目", "申込締切日")),
            "rows": workbook(("大会",)),
            "file": b"not a workbook",
        }
        for name, raw in broken.items():
            with self.subTest(name=name):
                schedule = collect(raw)
                self.assertEqual([], schedule.events)
                self.assertEqual(1, len(schedule.errors))
        with self.assertRaises(ValueError):
            collect(b"", text="<p>準備中</p>")

    @patch("jobs.schedule.ikeda.time.sleep")
    @patch("jobs.schedule.service.save_venue")
    @patch("jobs.schedule.service.save_schedule_records", side_effect=lambda _url, records: len(records))
    @patch("jobs.schedule.service.extract_schedule")
    @patch("jobs.schedule.service.fetch_xlsx")
    @patch("jobs.schedule.service.fetch_source", return_value=page())
    def test_import_saves_events_and_known_venues_without_llm(
        self, _fetch, fetch_xlsx, extract, save_records, save_venue, _sleep
    ) -> None:
        day = datetime.combine(date.today() + timedelta(days=5), datetime.min.time())
        fetch_xlsx.return_value = workbook(("大会", day, VENUE), ("遠征大会", day, "箕面市民体育館"))
        result = _import_source(PAGE_URL, robots=AllowAllRobots())

        self.assertIsNone(result.error)
        self.assertEqual(2, result.imported)
        extract.assert_not_called()
        self.assertEqual([PAGE_URL] * 2, [record.source_url for record in save_records.call_args.args[1]])
        save_venue.assert_called_once()
        venue, location, _ = save_venue.call_args.args
        self.assertEqual((VENUE, "大阪府"), (venue.venue, venue.known_prefecture))
        self.assertEqual(("大阪府", "池田市"), (location.prefecture, location.city))


if __name__ == "__main__":
    unittest.main()
