import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from jobs.schedule.details import MAX_DETAIL_PAGES, fill_from_details
from jobs.schedule.extractor import DETAIL_INSTRUCTIONS, EXTRACTION_INSTRUCTIONS, extractor_version
from jobs.schedule.schemas import ExtractedEvent, ScheduleRecord, SourceDocument, SourcePageCache, StoredSchedule
from jobs.schedule.service import _import_source

JST = timezone(timedelta(hours=9))
SOURCE = "https://example.com/"
NOW = datetime(2027, 1, 1, tzinfo=JST)


def at(day: int, hour: int = 0) -> datetime:
    return datetime(2027, 2, day, hour, tzinfo=JST)


def record(day: int = 7, hour: int = 0, venue: str = "", url: str = SOURCE + "a.pdf", title: str = "会長杯", deadline: date | None = None, **update: object) -> ScheduleRecord:
    return ScheduleRecord(
        external_id=f"{day}-{title}", title=title, starts_at=at(day, hour), entry_deadline=deadline,
        venue=venue, competition="", source_url=url,
        **update,
    )


def event(day: int = 7, hour: int = 9, venue: str = "総合体育館", title: str = "第12回会長杯", **update: object) -> ExtractedEvent:
    values = dict(
        external_id=None, title=title, kind="tournament", starts_at=at(day, hour), entry_deadline=None,
        venue=venue, competition="", detail_url=None, status="scheduled", evidence="", confidence=0.9,
    )
    return ExtractedEvent(**{**values, **update})


def cache(url: str, fetched_at: datetime = NOW) -> SourcePageCache:
    return SourcePageCache(
        url=url, content_hash="h", extractor_version="v", extracted_events=[],
        last_fetched_at=fetched_at, last_extracted_at=fetched_at,
    )


class FillFromDetailsTest(unittest.TestCase):
    """リンク先からの補完のテスト。"""

    def fill(self, records, events=(), *, source=SOURCE, stored=(), error=None, load_cache=lambda _url: None):
        self.read: list[str] = []
        self.sleeps: list[float] = []

        def read_detail(url: str):
            self.read.append(url)
            if error:
                raise error
            return list(events), cache(url)

        return fill_from_details(
            source, records, list(stored), read_detail, load_cache, now=NOW, sleep=self.sleeps.append
        )

    def test_fills_only_blank_fields(self) -> None:
        filled, caches, errors = self.fill([record()], [event()])
        self.assertEqual(("会長杯", at(7, 9), "総合体育館"), (filled[0].title, filled[0].starts_at, filled[0].venue))
        self.assertEqual((1, [], [5]), (len(caches), errors, self.sleeps))
        filled, _, _ = self.fill([record(venue="市民体育館")], [event()])
        self.assertEqual(("市民体育館", at(7, 9)), (filled[0].venue, filled[0].starts_at))

    def test_fills_deadline(self) -> None:
        early, late = date(2027, 1, 20), date(2027, 1, 27)
        complete_but_deadline = record(hour=9, venue="総合体育館")
        cases = (
            (record(), [event(entry_deadline=late)], late),
            (complete_but_deadline, [event(entry_deadline=late)], late),
            # 一覧の締切日は変えない
            (record(deadline=early), [event(entry_deadline=late)], early),
            # 種目ごとに違うときは遅い日、開催日より後の日は使わない
            (record(), [event(entry_deadline=late), event(entry_deadline=early)], late),
            (record(), [event(entry_deadline=date(2027, 2, 8))], None),
            # どの大会のものか決められないときは補わない
            (record(title="市長杯"), [event(entry_deadline=late), event(title="別の大会", entry_deadline=early)], None),
        )
        for item, events, expected in cases:
            with self.subTest(expected=expected, events=len(events)):
                self.assertEqual(expected, self.fill([item], events)[0][0].entry_deadline)

    def test_fills_event_format(self) -> None:
        detail = {"event_types": ["team"], "team_format": "DSS", "team_size": "3〜4人", "gender_rule": "men"}
        filled, _, _ = self.fill([record()], [event(**detail)])
        self.assertEqual(detail, filled[0].event_format.model_dump())
        # 一覧で分かっている項目は変えない
        filled, _, _ = self.fill([record(event_types=["singles"])], [event(**detail)])
        self.assertEqual((["singles"], "", "men"), (filled[0].event_types, filled[0].team_format, filled[0].gender_rule))
        # どの大会のものか決められないときは補わない
        filled, _, _ = self.fill([record(title="市長杯")], [event(**detail), event(title="別の大会")])
        self.assertEqual([], filled[0].event_types)
        # 読めなかった回は、登録済みの値を残す
        stored = StoredSchedule(external_id=record().external_id, title="会長杯", starts_at=at(7), **detail)
        filled, _, _ = self.fill([record()], stored=[stored], error=RuntimeError("404"))
        self.assertEqual(detail, filled[0].event_format.model_dump())

    def test_keeps_stored_values_without_link(self) -> None:
        """リンクが分からず要項を読めない回も、前に分かった値を残す。"""
        item = record(url=SOURCE)
        stored = StoredSchedule(
            external_id=item.external_id, title="会長杯", starts_at=at(7, 9), venue="総合体育館",
            event_types=["singles"], gender_rule="men",
        )
        filled, _, _ = self.fill([item], stored=[stored])
        self.assertEqual([], self.read)
        self.assertEqual(("総合体育館", ["singles"], "men"), (filled[0].venue, filled[0].event_types, filled[0].gender_rule))

    def test_ignores_other_dates_lessons_and_low_confidence(self) -> None:
        for other in (event(day=8), event(kind="other"), event(confidence=0.5)):
            filled, _, _ = self.fill([record()], [other])
            self.assertEqual([record()], filled)

    def test_drops_event_restricted_in_detail(self) -> None:
        restricted = event(kind="restricted")
        self.assertEqual([], self.fill([record()], [restricted])[0])
        # 参加できる部門がある・別の大会・確信度が低いときは残す
        for events in (
            [restricted, event()],
            [event(kind="restricted", title="市民大会")],
            [event(kind="restricted", day=8)],
            [event(kind="restricted", confidence=0.5)],
        ):
            self.assertEqual(1, len(self.fill([record()], events)[0]))

    def test_same_day_events(self) -> None:
        other = event(title="別の大会", venue="別の体育館", hour=8)
        filled, _, _ = self.fill([record()], [other, event()])
        self.assertEqual(("総合体育館", at(7, 9)), (filled[0].venue, filled[0].starts_at))
        # 大会名でも決められないときは補わない
        filled, _, _ = self.fill([record(title="市長杯")], [other, event()])
        self.assertEqual([record(title="市長杯")], filled)
        # 種目ごとに分かれた同じ大会は、早い時刻を使う
        filled, _, _ = self.fill([record()], [event(hour=12), event()])
        self.assertEqual(at(7, 9), filled[0].starts_at)

    def test_reads_only_needed_pages(self) -> None:
        past = record().model_copy(update={"starts_at": datetime(2026, 12, 31, tzinfo=JST)})
        known = {"event_types": ["singles"], "gender_rule": "men"}
        complete = record(hour=9, venue="体育館", deadline=date(2027, 1, 20), **known)
        for item in (complete, past, record(url=SOURCE + "#a"), record(url="https://drive.google.com/x")):
            self.fill([item])
            self.assertEqual([], self.read)
        # 種目か男女の条件が分からないときは読む
        for unknown in ({"event_types": []}, {"gender_rule": "unknown"}):
            self.fill([complete.model_copy(update=unknown)])
            self.assertEqual([SOURCE + "a.pdf"], self.read)
        for host in ("i2unet.com", "p4match.com"):
            self.fill([record(url=f"https://{host}/a")], source=f"https://{host}/")
            self.assertEqual([], self.read)
        self.fill([record(), record(day=8)])
        self.assertEqual([SOURCE + "a.pdf"], self.read)

    def test_limit_prefers_pages_not_read_recently(self) -> None:
        records = [record(day=day, url=f"{SOURCE}{day}.pdf") for day in range(1, MAX_DETAIL_PAGES + 3)]
        recent = {f"{SOURCE}1.pdf", f"{SOURCE}2.pdf"}
        self.fill(records, load_cache=lambda url: cache(url) if url in recent else None)
        self.assertEqual(MAX_DETAIL_PAGES, len(self.read))
        self.assertFalse(recent & set(self.read))

    def test_failure_keeps_stored_values(self) -> None:
        stored = StoredSchedule(external_id=record().external_id, title="会長杯", starts_at=at(7, 9), venue="総合体育館", entry_deadline=date(2027, 1, 20))
        filled, caches, errors = self.fill([record()], stored=[stored], error=RuntimeError("404"))
        self.assertEqual(("総合体育館", at(7, 9)), (filled[0].venue, filled[0].starts_at))
        self.assertEqual(date(2027, 1, 20), filled[0].entry_deadline)
        self.assertEqual(([], [f"{SOURCE}a.pdf: 404"]), (caches, errors))

    def test_detail_instructions_replace_time_rule(self) -> None:
        self.assertIn("最も早い受付開始時刻", DETAIL_INSTRUCTIONS)
        self.assertNotIn("受付開始時刻", EXTRACTION_INSTRUCTIONS)
        self.assertNotEqual(extractor_version(), extractor_version(instructions=DETAIL_INSTRUCTIONS))


class AllowAllRobots:
    def ensure_allowed(self, url: str) -> None:
        return None


@patch("jobs.schedule.details.time.sleep")
@patch("jobs.schedule.service.load_stored_schedules", return_value=[])
@patch("jobs.schedule.service.save_source_page_cache")
@patch("jobs.schedule.service.save_schedule_records", side_effect=lambda _url, records: len(records))
@patch("jobs.schedule.service.extract_schedule")
@patch("jobs.schedule.service.load_source_page_cache", return_value=None)
@patch("jobs.schedule.service.fetch_source")
class ImportWithDetailsTest(unittest.TestCase):
    def run_import(self, fetch, extract, detail_type: str = "application/pdf", detail_kind: str = "tournament"):
        start = (datetime.now(JST) + timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        url = SOURCE + "a.pdf"

        def fake_fetch(target: str, **_kwargs: object) -> SourceDocument:
            is_list = target == SOURCE
            return SourceDocument(
                source_url=target, content_type="text/html" if is_list else detail_type,
                kind="html" if is_list or "pdf" not in detail_type else "pdf",
                text=f"会長杯 ({url})", fetched_at=datetime.now(timezone.utc),
            )

        fetch.side_effect = fake_fetch
        extract.side_effect = lambda document, **_kwargs: [
            event(venue="", starts_at=start, detail_url=url)
            if document.source_url == SOURCE
            else event(starts_at=start + timedelta(hours=9), kind=detail_kind)
        ]
        return _import_source(SOURCE, robots=AllowAllRobots()), start

    def test_saves_filled_record_and_both_caches(self, fetch, _load, extract, save, save_cache, *_mocks) -> None:
        result, start = self.run_import(fetch, extract)
        saved = save.call_args.args[1][0]
        self.assertIsNone(result.error)
        self.assertEqual(("総合体育館", start + timedelta(hours=9)), (saved.venue, saved.starts_at))
        self.assertEqual([SOURCE, SOURCE + "a.pdf"], [call.args[0].url for call in save_cache.call_args_list])
        self.assertEqual(["example.com"], fetch.call_args.kwargs["allowed_domains"])

    def test_hides_stored_event_restricted_in_detail(self, fetch, _load, extract, save, _cache, load_stored, _sleep) -> None:
        start = (datetime.now(JST) + timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        load_stored.return_value = [StoredSchedule(external_id="old", title="第12回会長杯", starts_at=start)]
        with patch("jobs.schedule.service.hide_schedules") as hide:
            result, _ = self.run_import(fetch, extract, detail_kind="restricted")
        hide.assert_called_once_with(SOURCE, ["old"])
        save.assert_not_called()
        self.assertEqual((None, 0, 1), (result.error, result.imported, result.skipped))

    def test_unsupported_file_is_reported_but_event_is_saved(self, fetch, _load, extract, save, save_cache, *_mocks) -> None:
        result, _ = self.run_import(fetch, extract, "application/vnd.ms-excel")
        self.assertIn("unsupported detail content type", result.error)
        self.assertEqual((1, 1, 1), (result.imported, extract.call_count, save_cache.call_count))
