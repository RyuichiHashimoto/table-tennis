import json
import unittest
from contextlib import nullcontext
from datetime import date, datetime, timedelta, timezone
from unittest.mock import ANY, patch

from pydantic import ValidationError

from jobs.schedule.crawler import parse_json_schedule
from jobs.schedule.discoverer import _build_discovery_payload, _parse_discovery_response
from jobs.schedule.extractor import (
    EXTRACTION_INSTRUCTIONS,
    _build_payload,
    _parse_response,
    _split_text,
    extractor_version,
)
from jobs.schedule.matching import find_stored_non_tournaments, reuse_stored_ids
from jobs.schedule.njsf import collect_njsf_events, is_njsf_list
from jobs.schedule.p4match import configured_prefectures, is_p4match_list, parse_p4match_list
from jobs.schedule.robots import RobotsChecker, RobotsDisallowedError, robots_url_for
from jobs.schedule.schemas import (
    DiscoveredSource,
    ExtractedEvent,
    ScheduleRecord,
    SourceDocument,
    SourceImportResult,
    SourcePageCache,
    StoredSchedule,
    PlaceLookupSummary,
    VenueLookupSummary,
)
from jobs.schedule.service import (
    _import_source,
    _normalize_events,
    hash_document_text,
    _trusted_detail_url,
    configured_allowed_domains,
    configured_import_mode,
    run_schedule_import,
)
from jobs.schedule.sources import SourceFetchError, _validate_source_url
from jobs.schedule.store import load_source_page_cache
from table_tennis_backend.schedule.store import is_schedule_visible


def document(kind: str = "html", text: str = "大会情報") -> SourceDocument:
    return SourceDocument(
        source_url="https://example.com/events",
        content_type="text/html",
        kind=kind,
        text=text,
        fetched_at=datetime.now(timezone.utc),
    )


class ScheduleSchemaTest(unittest.TestCase):
    def test_rejects_datetime_without_timezone(self) -> None:
        with self.assertRaises(ValidationError):
            ExtractedEvent(
                external_id=None,
                title="テスト大会",
                kind="tournament",
                starts_at=datetime(2027, 1, 2, 10, 0),
                entry_deadline=None,
                venue="テスト体育館",
                competition="シングルス",
                detail_url=None,
                status="scheduled",
                evidence="1月2日開催",
                confidence=0.9,
            )


class ScheduleVisibilityTest(unittest.TestCase):
    """日程に表示する期間のテスト。"""

    # 日本時間では 2027-01-10 0:30 開始（UTC ではまだ 1/9）
    starts_at = datetime(2027, 1, 9, 15, 30, tzinfo=timezone.utc)

    def test_visible_until_entry_deadline(self) -> None:
        deadline = date(2027, 1, 5)
        self.assertTrue(is_schedule_visible(self.starts_at, deadline, date(2027, 1, 5)))
        self.assertFalse(is_schedule_visible(self.starts_at, deadline, date(2027, 1, 6)))

    def test_visible_until_start_date_in_japan_when_deadline_is_unknown(self) -> None:
        self.assertTrue(is_schedule_visible(self.starts_at, None, date(2027, 1, 10)))
        self.assertFalse(is_schedule_visible(self.starts_at, None, date(2027, 1, 11)))


class JsonCrawlerTest(unittest.TestCase):
    def test_parses_events_array_without_llm(self) -> None:
        source = document("json", json.dumps({"events": [{
            "id": "event-1",
            "title": "テスト大会",
            "starts_at": "2027-01-02T10:00:00+09:00",
            "venue": "テスト体育館",
        }]}))
        events = parse_json_schedule(source)
        self.assertEqual("event-1", events[0].external_id)
        self.assertEqual("テスト大会", events[0].title)
        self.assertIsNone(events[0].entry_deadline)

    def test_reads_entry_deadline_in_japan_time(self) -> None:
        rows = [
            {"title": "A", "starts_at": "2027-01-20", "deadline": "2027-01-10"},
            {"title": "B", "starts_at": "2027-01-20", "entry_deadline": "2027-01-09T15:00:00Z"},
        ]
        events = parse_json_schedule(document("json", json.dumps(rows)))
        self.assertEqual([date(2027, 1, 10)] * 2, [event.entry_deadline for event in events])


P4MATCH_ROW = """
<tr class="list_item" data-id="{id}" data-city="{city}" data-date="2027-04-04 13:00:00" data-regist_date="2026-12-23">
  <td class="d-none d-sm-table-cell city">{pref}</td>
  <td class='str-red'>04/04(日)<br>13:30</td>
  <td data-name="大会">
    <p class="name"><a href="/game/game_detail.php?id={id}" data-new_text="New"> 第2回 {name} </a></p>
    <p>吹田卓球センター</p>
  </td>
  <td data-event="混S">混S</td>
  <td data-format="1" class="d-none d-sm-table-cell"><a href="/support/help/game_format.php">P4MATCH戦</a></td>
</tr>
"""


def p4match_document(*rows: str) -> SourceDocument:
    return SourceDocument(
        source_url="https://p4match.com/game/game_list.php?mode=legacy&kind=1",
        content_type="text/html",
        kind="p4match",
        text="<table><tbody>" + "".join(rows) + "</tbody></table>",
        fetched_at=datetime.now(timezone.utc),
    )


class P4matchListTest(unittest.TestCase):
    def test_detects_list_url(self) -> None:
        self.assertTrue(is_p4match_list("https://p4match.com/game/game_list.php?mode=legacy&kind=1"))
        self.assertFalse(is_p4match_list("https://p4match.com/game/game_detail.php?id=1"))
        self.assertFalse(is_p4match_list("https://example.com/game/game_list.php"))

    def test_keeps_only_target_prefectures_and_deduplicates(self) -> None:
        source = p4match_document(
            P4MATCH_ROW.format(id=1, city=27, pref="大阪府", name="大阪P4"),
            P4MATCH_ROW.format(id=2, city=13, pref="東京都", name="東京P4"),
            P4MATCH_ROW.format(id=1, city=27, pref="大阪府", name="大阪P4"),
        )
        events = parse_p4match_list(source, frozenset({26, 27}))
        self.assertEqual(1, len(events))
        event = events[0]
        self.assertEqual("p4match-1", event.external_id)
        self.assertEqual("第2回 大阪P4", event.title)
        self.assertEqual("吹田卓球センター", event.venue)
        self.assertEqual("P4match（混S）", event.competition)
        self.assertEqual("/game/game_detail.php?id=1", event.detail_url)
        # data-date（13:00）ではなく、表示されている開始時刻（13:30）を使う
        self.assertEqual(datetime(2027, 4, 4, 4, 30, tzinfo=timezone.utc), event.starts_at)

    def test_detail_url_is_trusted_and_resolved(self) -> None:
        source = p4match_document(P4MATCH_ROW.format(id=5, city=26, pref="京都府", name="京都P4"))
        records, skipped = _normalize_events(
            source, parse_p4match_list(source, frozenset({26})), now=datetime(2027, 1, 1, tzinfo=timezone.utc)
        )
        self.assertEqual(0, skipped)
        self.assertEqual("https://p4match.com/game/game_detail.php?id=5", records[0].source_url)
        self.assertEqual("京都府", records[0].prefecture)

    def test_reads_deadline_from_any_table(self) -> None:
        plain = P4MATCH_ROW.format(id=1, city=27, pref="大阪府", name="大阪P4")
        cases = {
            "04/02<br>(金)": date(2027, 4, 2),
            "04/04<br>(日)": date(2027, 4, 4),
            # 開催日（4/4）より後の月日は前の年とみなす
            "12/28<br>(月)": date(2026, 12, 28),
            "-": None,
            "02/30": None,
        }
        for shown, expected in cases.items():
            cell = f'<td data-column-value="{shown}" class="str-red">{shown}</td></tr>'
            with_deadline = plain.replace("</tr>", cell)
            for rows in ((with_deadline,), (plain, with_deadline), (with_deadline, plain)):
                with self.subTest(shown=shown, rows=len(rows)):
                    events = parse_p4match_list(p4match_document(*rows), frozenset({27}))
                    self.assertEqual([expected], [event.entry_deadline for event in events])

    def test_rejects_page_without_rows(self) -> None:
        with self.assertRaises(ValueError):
            parse_p4match_list(p4match_document(), frozenset({27}))

    def test_reads_prefectures(self) -> None:
        self.assertEqual(frozenset({26, 27}), configured_prefectures(""))
        self.assertEqual(frozenset({27, 28}), configured_prefectures("27, 28"))
        with self.assertRaises(ValueError):
            configured_prefectures("大阪")
        with self.assertRaises(ValueError):
            configured_prefectures("48")


NJSF_URL = "https://www.njsf.net/zenkoku/tabletennis/"
NJSF_EVENT_URL = "https://www.njsf.net/zenkoku/events/event/"


def njsf_row(slug: str, venue: str | None, title: str = "卓球大会", shown: str = "2027年 1月 28日") -> str:
    venue_class = f"eo-event-venue-{venue} " if venue else ""
    return (
        f'<li class="{venue_class}eo-event-cat-tabletennis eo-all-day"> '
        f'<a href="{NJSF_EVENT_URL}{slug}/">{title}</a> ｜ {shown} </li>'
    )


def njsf_document(*rows: str) -> SourceDocument:
    return SourceDocument(
        source_url=NJSF_URL,
        content_type="text/html",
        kind="njsf",
        text=f'<ul><li>メニュー</li></ul><ul  class="eo-events eo-events-shortcode">{"".join(rows)}</ul>',
        fetched_at=datetime.now(timezone.utc),
    )


class NjsfListTest(unittest.TestCase):
    DETAIL = "日にち：2027年1月28日(木)\n会場：東大阪アリーナ\n競技種目：①男子S②女子S\n申込締切：2026年12月28日(月)"

    def collect(self, *rows: str, detail: str = DETAIL) -> list[ExtractedEvent]:
        events, errors = collect_njsf_events(njsf_document(*rows), lambda _url: detail, sleep=lambda _sec: None)
        self.assertEqual([], errors)
        return events

    def test_detects_list_url(self) -> None:
        self.assertTrue(is_njsf_list(NJSF_URL))
        self.assertTrue(is_njsf_list("https://www.njsf.net/zenkoku/tabletennis"))
        self.assertFalse(is_njsf_list(NJSF_EVENT_URL + "2027-0128osaka/"))
        self.assertFalse(is_njsf_list("https://example.com/zenkoku/tabletennis/"))

    def test_reads_details_of_target_prefectures_only(self) -> None:
        fetched: list[str] = []
        waits: list[float] = []

        def fetch(url: str) -> str:
            fetched.append(url)
            return self.DETAIL

        source = njsf_document(
            njsf_row("2027-0128osaka", "osaka", "第28回東大阪平日シングルス"),
            njsf_row("2027-0128tokyo", "tokyo"),
            njsf_row("2027-0128osaka", "osaka", "第28回東大阪平日シングルス"),
            njsf_row("2027-0124kyoto-2", None),
        )
        events, errors = collect_njsf_events(source, fetch, sleep=waits.append)

        self.assertEqual([], errors)
        self.assertEqual([NJSF_EVENT_URL + "2027-0128osaka/", NJSF_EVENT_URL + "2027-0124kyoto-2/"], fetched)
        self.assertEqual([5, 5], waits)
        event = events[0]
        self.assertEqual("njsf-2027-0128osaka", event.external_id)
        self.assertEqual("第28回東大阪平日シングルス", event.title)
        self.assertEqual("2027-01-28T00:00:00+09:00", event.starts_at.isoformat())
        self.assertEqual("東大阪アリーナ", event.venue)
        self.assertEqual("新日本スポーツ連盟（①男子S②女子S）", event.competition)
        self.assertEqual(date(2026, 12, 28), event.entry_deadline)

    def test_venue_class_takes_priority_over_url(self) -> None:
        self.assertEqual([], self.collect(njsf_row("2027-0128osaka", "hyogo")))

    def test_reads_deadline_formats(self) -> None:
        cases = {
            "申込期間：11月29日～12月19日": date(2026, 12, 19),
            "申込期間：2026年12月15日～1月4日": date(2027, 1, 4),
            "申込期間：12月1日〜20日": date(2026, 12, 20),
            "申込締切：２０２７年１月４日（月）": date(2027, 1, 4),
            "申込期間：12月1日～": None,
            "申込締切：定員になり次第": None,
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                events = self.collect(njsf_row("2027-0128osaka", "osaka"), detail=f"会場：体育館\n{line}")
                self.assertEqual(expected, events[0].entry_deadline)

    def test_reads_start_time_and_cancellation(self) -> None:
        events = self.collect(
            njsf_row("a", "osaka", shown="2027年 1月 15日 8:00 AM"),
            njsf_row("b", "osaka", title="【中止】卓球大会", shown="2027年 1月 15日 1:30 PM"),
        )
        self.assertEqual(["08:00", "13:30"], [event.starts_at.strftime("%H:%M") for event in events])
        self.assertEqual(["scheduled", "cancelled"], [event.status for event in events])

    def test_rejects_page_without_rows(self) -> None:
        with self.assertRaises(ValueError):
            self.collect()

    @patch("jobs.schedule.njsf.time.sleep")
    @patch("jobs.schedule.service.save_schedule_records", side_effect=lambda _url, records: len(records))
    @patch("jobs.schedule.service.fetch_source")
    def test_import_saves_readable_events_and_reports_failed_details(self, fetch, save_records, _sleep) -> None:
        upcoming = datetime.now(timezone.utc) + timedelta(days=2)
        shown = f"{upcoming.year}年 {upcoming.month}月 {upcoming.day}日"
        source = njsf_document(njsf_row("good", "osaka", shown=shown), njsf_row("bad", "kyoto", shown=shown))

        def fake_fetch(url: str, **_kwargs: object) -> SourceDocument:
            if url == NJSF_URL:
                return source
            if url.endswith("/bad/"):
                raise SourceFetchError("HTTP 500")
            return document(text=self.DETAIL)

        fetch.side_effect = fake_fetch
        result = _import_source(NJSF_URL, robots=AllowAllRobots())

        self.assertEqual(1, result.imported)
        self.assertIn("/bad/: HTTP 500", result.error or "")
        saved = save_records.call_args.args[1]
        self.assertEqual([NJSF_EVENT_URL + "good/"], [record.source_url for record in saved])


class ExtractorTest(unittest.TestCase):
    def test_payload_enables_strict_structured_outputs(self) -> None:
        payload = _build_payload(document(), "大会情報", "test-model")
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertEqual("json_schema", payload["text"]["format"]["type"])

    def test_parses_completed_response(self) -> None:
        output = {"events": [{
            "external_id": None,
            "title": "テスト大会",
            "kind": "tournament",
            "starts_at": "2027-01-02T10:00:00+09:00",
            "entry_deadline": "2026-12-20",
            "venue": "テスト体育館",
            "competition": "シングルス",
            "detail_url": None,
            "status": "scheduled",
            "evidence": "1月2日10時開始",
            "confidence": 0.9,
        }]}
        response = {"status": "completed", "output": [{
            "type": "message",
            "content": [{"type": "output_text", "text": json.dumps(output)}],
        }]}
        event = _parse_response(response).events[0]
        self.assertEqual("テスト大会", event.title)
        self.assertEqual(date(2026, 12, 20), event.entry_deadline)

    def test_chunks_large_documents_with_overlap(self) -> None:
        chunks = _split_text("a" * 5000, 2000)
        self.assertGreater(len(chunks), 2)
        self.assertTrue(all(len(chunk) <= 2000 for chunk in chunks))


class SourceDiscovererTest(unittest.TestCase):
    def test_payload_requires_web_search_and_applies_domain_filter(self) -> None:
        payload = _build_discovery_payload("公式大会を探す", ["jtta.or.jp"], "test-model")
        self.assertEqual("required", payload["tool_choice"])
        self.assertEqual(["jtta.or.jp"], payload["tools"][0]["filters"]["allowed_domains"])
        self.assertEqual(["web_search_call.action.sources"], payload["include"])
        self.assertTrue(payload["text"]["format"]["strict"])

    def test_accepts_only_urls_grounded_in_web_search_sources(self) -> None:
        output = {"sources": [
            {
                "url": "https://www.jtta.or.jp/events#schedule",
                "title": "大会予定",
                "reason": "公式サイト",
            },
            {
                "url": "https://invented.example/events",
                "title": "架空ページ",
                "reason": "候補",
            },
        ]}
        response = {"status": "completed", "output": [
            {
                "type": "web_search_call",
                "action": {
                    "type": "search",
                    "sources": [{"type": "url", "url": "https://www.jtta.or.jp/events"}],
                },
            },
            {
                "type": "message",
                "content": [{"type": "output_text", "text": json.dumps(output)}],
            },
        ]}
        sources = _parse_discovery_response(response, ["jtta.or.jp"])
        self.assertEqual(1, len(sources))
        self.assertEqual("https://www.jtta.or.jp/events", sources[0].url)


class SourceSecurityTest(unittest.TestCase):
    @patch("jobs.schedule.sources.socket.getaddrinfo")
    def test_rejects_private_source_address(self, getaddrinfo) -> None:
        getaddrinfo.return_value = [(2, 1, 6, "", ("127.0.0.1", 80))]
        with self.assertRaises(SourceFetchError):
            _validate_source_url("http://example.com/events")

    @patch("jobs.schedule.sources.socket.getaddrinfo")
    def test_accepts_public_address_in_allowed_domain(self, getaddrinfo) -> None:
        getaddrinfo.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
        _validate_source_url("https://events.example.com/list", ["example.com"])

    @patch("jobs.schedule.sources.socket.getaddrinfo")
    def test_rejects_source_outside_allowed_domain(self, getaddrinfo) -> None:
        getaddrinfo.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
        with self.assertRaises(SourceFetchError):
            _validate_source_url("https://other.example/events", ["example.com"])


@patch("jobs.schedule.service.update_venue_places", new=PlaceLookupSummary)
@patch("jobs.schedule.service.lookup_pending_venues", new=lambda _urls: VenueLookupSummary())
class ScheduleServiceTest(unittest.TestCase):
    @patch("jobs.schedule.service.record_source_result")
    @patch("jobs.schedule.service._import_source", return_value=SourceImportResult(source_url="https://a.example/x"))
    @patch("jobs.schedule.service.schedule_job_lock", return_value=nullcontext(True))
    def test_venue_lookup_failure_does_not_fail_import(self, *_mocks: object) -> None:
        with patch("jobs.schedule.service.lookup_pending_venues", side_effect=RuntimeError("db down")):
            summary = run_schedule_import(["https://a.example/x"], mode="url")
        self.assertTrue(summary.succeeded)
        self.assertEqual(["db down"], summary.venues.errors)

    @patch("jobs.schedule.service.record_source_result")
    @patch("jobs.schedule.service._import_source", return_value=SourceImportResult(source_url="https://a.example/x"))
    @patch("jobs.schedule.service.schedule_job_lock", return_value=nullcontext(True))
    def test_place_lookup_failure_does_not_fail_import(self, *_mocks: object) -> None:
        with patch("jobs.schedule.service.update_venue_places", side_effect=RuntimeError("api down")):
            summary = run_schedule_import(["https://a.example/x"], mode="url")
        self.assertTrue(summary.succeeded)
        self.assertEqual(["api down"], summary.places.errors)

    @patch("jobs.schedule.service.record_source_result")
    @patch("jobs.schedule.service._import_source")
    @patch("jobs.schedule.service.load_enabled_source_urls")
    @patch("jobs.schedule.service.schedule_job_lock")
    def test_url_mode_reads_enabled_sources_from_db_and_records_results(
        self, job_lock, load_urls, import_source, record_result
    ) -> None:
        job_lock.return_value = nullcontext(True)
        load_urls.return_value = ["https://a.example/x", "https://b.example/y"]
        import_source.side_effect = [
            SourceImportResult(source_url="https://a.example/x", found=2, imported=2),
            SourceImportResult(source_url="https://b.example/y", error="failed to fetch source"),
        ]

        summary = run_schedule_import(mode="url")

        self.assertFalse(summary.succeeded)
        self.assertEqual(["https://a.example/x", "https://b.example/y"], [r.source_url for r in summary.results])
        self.assertEqual(2, record_result.call_count)
        self.assertEqual("failed to fetch source", record_result.call_args_list[1].args[0].error)

    @patch("jobs.schedule.service.load_enabled_source_urls", return_value=[])
    def test_url_mode_without_enabled_sources_is_an_error(self, _load_urls) -> None:
        with self.assertRaises(ValueError):
            run_schedule_import(mode="url")

    @patch("jobs.schedule.service.record_source_result", side_effect=RuntimeError("db down"))
    @patch("jobs.schedule.service._import_source")
    @patch("jobs.schedule.service.schedule_job_lock")
    def test_recording_failure_does_not_stop_import(self, job_lock, import_source, _record_result) -> None:
        job_lock.return_value = nullcontext(True)
        import_source.return_value = SourceImportResult(source_url="https://a.example/x", found=1, imported=1)
        summary = run_schedule_import(["https://a.example/x"], mode="url")
        self.assertTrue(summary.succeeded)

    def test_reads_mode_and_allowed_domains(self) -> None:
        self.assertEqual("agent", configured_import_mode("agent"))
        self.assertEqual(
            ["jtta.or.jp", "tleague.jp"],
            configured_allowed_domains("jtta.or.jp, tleague.jp\njtta.or.jp"),
        )

    @patch("jobs.schedule.service.record_source_result")
    @patch("jobs.schedule.service._import_source")
    @patch("jobs.schedule.service.discover_sources")
    @patch("jobs.schedule.service.schedule_job_lock")
    def test_agent_mode_imports_discovered_urls(self, job_lock, discover_sources, import_source, _record_result) -> None:
        job_lock.return_value = nullcontext(True)
        discover_sources.return_value = [
            DiscoveredSource(url="https://www.jtta.or.jp/events", title="大会予定", reason="公式サイト")
        ]
        import_source.return_value = SourceImportResult(source_url="https://www.jtta.or.jp/events", found=1)

        summary = run_schedule_import(
            mode="agent",
            prompt="今後の公式大会を探す",
            allowed_domains=["jtta.or.jp"],
        )

        self.assertTrue(summary.succeeded)
        discover_sources.assert_called_once_with("今後の公式大会を探す", allowed_domains=["jtta.or.jp"])
        import_source.assert_called_once_with(
            "https://www.jtta.or.jp/events",
            allowed_domains=["jtta.or.jp"],
            robots=ANY,
        )

    def test_untrusted_llm_url_falls_back_to_source(self) -> None:
        self.assertEqual(
            "https://example.com/events",
            _trusted_detail_url(document(), "https://invented.example/event"),
        )

    def test_normalization_skips_cancelled_and_low_confidence_events(self) -> None:
        valid = ExtractedEvent(
            external_id=None,
            title="テスト大会",
            kind="tournament",
            starts_at=datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc),
            entry_deadline=None,
            venue="テスト体育館",
            competition="シングルス",
            detail_url=None,
            status="scheduled",
            evidence="開催予定",
            confidence=0.9,
        )
        cancelled = valid.model_copy(update={"status": "cancelled"})
        low_confidence = valid.model_copy(update={"external_id": "low", "confidence": 0.2})
        records, skipped = _normalize_events(
            document(),
            [valid, cancelled, low_confidence],
            now=datetime(2026, 11, 1, tzinfo=timezone.utc),
        )
        self.assertEqual(1, len(records))
        self.assertEqual(2, skipped)

    def test_normalization_skips_lessons_and_practice_sessions(self) -> None:
        records, skipped = _normalize_events(
            document(),
            [sample_event(), sample_event(title="バックハンド練習会", kind="other")],
        )
        self.assertEqual(["テスト大会"], [record.title for record in records])
        self.assertEqual(1, skipped)

    def test_normalization_skips_restricted_tournaments(self) -> None:
        records, skipped = _normalize_events(
            document(),
            [sample_event(), sample_event(title="市民大会", kind="restricted")],
        )
        self.assertEqual((["テスト大会"], 1), ([record.title for record in records], skipped))

    def test_deadline_after_start_date_is_treated_as_unknown(self) -> None:
        # 日本時間では 1/3 0:00 開始
        event = sample_event(starts_at=datetime(2027, 1, 2, 15, 0, tzinfo=timezone.utc))
        for deadline, expected in ((date(2027, 1, 3), date(2027, 1, 3)), (date(2027, 1, 4), None), (None, None)):
            records, _ = _normalize_events(
                document(),
                [event.model_copy(update={"entry_deadline": deadline})],
                now=datetime(2026, 12, 1, tzinfo=timezone.utc),
            )
            self.assertEqual(expected, records[0].entry_deadline)


def sample_event(**update: object) -> ExtractedEvent:
    event = ExtractedEvent(
        external_id=None,
        title="テスト大会",
        kind="tournament",
        # 保存の対象期間（過去 1 日〜 550 日先）に入る日付にする
        starts_at=datetime.now(timezone.utc) + timedelta(days=30),
        entry_deadline=None,
        venue="テスト体育館",
        competition="シングルス",
        detail_url=None,
        status="scheduled",
        evidence="1月2日開催",
        confidence=0.9,
    )
    return event.model_copy(update=update)


class AllowAllRobots:
    """robots.txt の確認を常に許可するテスト用の判定器。"""

    def ensure_allowed(self, url: str) -> None:
        return None


class LoadSourcePageCacheTest(unittest.TestCase):
    def test_ignores_record_in_old_format(self) -> None:
        now = datetime(2026, 12, 1, tzinfo=timezone.utc)
        event = sample_event().model_dump(mode="json")
        row = {
            "url": "https://example.com/events", "content_hash": "a", "extractor_version": "b",
            "extracted_events": [event], "last_fetched_at": now, "last_extracted_at": now,
        }
        with patch("jobs.schedule.store.fetch_source_page", return_value=row):
            self.assertIsNotNone(load_source_page_cache("https://example.com/events"))
            del event["entry_deadline"]
            self.assertIsNone(load_source_page_cache("https://example.com/events"))


def schedule_record(title: str, external_id: str = "new", day: int = 17) -> ScheduleRecord:
    return ScheduleRecord(
        external_id=external_id, title=title, starts_at=datetime(2027, 1, day, tzinfo=timezone.utc),
        entry_deadline=None, venue="", competition="", source_url="https://example.com/events",
    )


def stored_schedule(title: str, external_id: str = "old", day: int = 17) -> StoredSchedule:
    return StoredSchedule(external_id=external_id, title=title, starts_at=datetime(2027, 1, day, tzinfo=timezone.utc))


class ReuseStoredIdsTest(unittest.TestCase):
    """登録済みの同じ大会を見分けるテスト。"""

    def ids(self, records: list[ScheduleRecord], stored: list[StoredSchedule]) -> list[str]:
        return [record.external_id for record in reuse_stored_ids(records, stored)]

    def test_reuses_id_when_only_wording_differs(self) -> None:
        # 実際に二重に登録された大会名の組（上 2 つは会場の書き方だけが違っていた）
        pairs = (
            ("第27回　I2Uなんばカップ", "第27回　I2Uなんばカップ"),
            ("andro杯　緑橋i2Uレーティング", "andro杯　緑橋i2Uレーティング"),
            ("第5回 チームリーグ", "第5回 チームリーグ（レディース大会）"),
            ("ＶＩＣＴＡＳ杯", "ＶＩＣＴＡＳ杯（ＷSＳ）"),
            ("みのりちゃんリーグ", "みのりちゃんリーグ（男女リーグ）"),
            ("第5回 チームリーグ（レディース大会）", "第5回 チームリーグ（レディース）"),
            ("第27回 I2Uなんばカップ", "第２７回　Ｉ２Ｕなんばカップ"),
        )
        for before, after in pairs:
            with self.subTest(after=after):
                self.assertEqual(["old"], self.ids([schedule_record(after)], [stored_schedule(before)]))
                self.assertEqual(["old"], self.ids([schedule_record(before)], [stored_schedule(after)]))

    def test_keeps_different_events_apart(self) -> None:
        cases = (
            ([schedule_record("優勝大会（高校）")], [stored_schedule("優勝大会（一般）")]),
            ([schedule_record("リーグ（1部）")], [stored_schedule("リーグ（11部）")]),
            ([schedule_record("第2回 リーグ")], [stored_schedule("第1回 リーグ")]),
            ([schedule_record("リーグ", day=18)], [stored_schedule("リーグ", day=17)]),
            ([schedule_record("優勝大会")], [stored_schedule("優勝大会（一般）", "a"), stored_schedule("優勝大会（高校）", "b")]),
        )
        for records, stored in cases:
            with self.subTest(title=records[0].title, stored=stored[0].title):
                self.assertEqual(["new"], self.ids(records, stored))

    def test_does_not_merge_two_new_events_into_one(self) -> None:
        records = [schedule_record("優勝大会（一般）", "new-1"), schedule_record("優勝大会（高校）", "new-2")]
        self.assertEqual(["new-1", "new-2"], self.ids(records, [stored_schedule("優勝大会")]))
        self.assertEqual(["old", "new-2"], self.ids(records, [stored_schedule("優勝大会（一般）")]))

    def test_same_external_id_takes_priority(self) -> None:
        records = [schedule_record("名前を変えた大会", "old"), schedule_record("リーグ", "new")]
        self.assertEqual(["old", "new"], self.ids(records, [stored_schedule("リーグ", "old")]))


# DB を読まないよう、登録済みの大会は無いことにする
class FindStoredNonTournamentsTest(unittest.TestCase):
    def event(self, title: str, kind: str = "other", day: int = 17) -> ExtractedEvent:
        starts_at = stored_schedule(title, day=day).starts_at
        return sample_event(title=title, kind=kind, starts_at=starts_at)

    def test_finds_rows_saved_before_classification(self) -> None:
        stored = [
            stored_schedule("ごぶりんず 大人塾", "lesson"),
            stored_schedule("ごぶりんず大人塾", "other-day", day=18),
            stored_schedule("なんばカップ", "cup"),
        ]
        events = [self.event("ごぶりんず大人塾"), self.event("なんばカップ", "tournament")]
        self.assertEqual(["lesson"], find_stored_non_tournaments(events, stored))

    def test_keeps_row_when_tournament_has_same_name(self) -> None:
        events = [self.event("卓球フェス"), self.event("卓球フェス", "tournament")]
        self.assertEqual([], find_stored_non_tournaments(events, [stored_schedule("卓球フェス")]))

    @patch("jobs.schedule.service.save_source_page_cache")
    @patch("jobs.schedule.service.hide_schedules")
    @patch("jobs.schedule.service.load_stored_schedules")
    @patch("jobs.schedule.service._extract_with_cache")
    @patch("jobs.schedule.service.fetch_source")
    def test_import_hides_stored_lesson(self, fetch, extract, load_stored, hide, _save_cache) -> None:
        fetch.return_value = document()
        extract.return_value = ([self.event("大人塾")], ANY, True)
        load_stored.return_value = [stored_schedule("大人塾", "lesson")]

        result = _import_source("https://example.com/events", robots=AllowAllRobots())

        self.assertIsNone(result.error)
        self.assertEqual(0, result.imported)
        hide.assert_called_once_with("https://example.com/events", ["lesson"])


@patch("jobs.schedule.service.load_stored_schedules", new=lambda _url: [])
@patch("jobs.schedule.service.save_source_page_cache")
@patch("jobs.schedule.service.save_schedule_records", return_value=1)
@patch("jobs.schedule.service.extract_schedule")
@patch("jobs.schedule.service.load_source_page_cache")
@patch("jobs.schedule.service.fetch_source")
class SourcePageCacheTest(unittest.TestCase):
    """本文が前回と同じときに LLM 抽出を省く仕組みのテスト。"""

    def cache_for(self, source: SourceDocument, **update: object) -> SourcePageCache:
        cache = SourcePageCache(
            url=source.source_url,
            content_hash=hash_document_text(source.text),
            extractor_version=extractor_version(),
            extracted_events=[sample_event(title="保存済みの大会")],
            last_fetched_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            last_extracted_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
        )
        return cache.model_copy(update=update)

    def test_skips_llm_when_text_and_version_are_unchanged(
        self, fetch, load_cache, extract, save_records, save_cache
    ) -> None:
        source = document()
        fetch.return_value = source
        load_cache.return_value = self.cache_for(source)

        result = _import_source(source.source_url, robots=AllowAllRobots())

        extract.assert_not_called()
        self.assertTrue(result.llm_skipped)
        self.assertEqual("保存済みの大会", save_records.call_args.args[1][0].title)
        saved = save_cache.call_args.args[0]
        # 抽出した日時は前回のまま、取得した日時は今回の値になる
        self.assertEqual(datetime(2026, 12, 1, tzinfo=timezone.utc), saved.last_extracted_at)
        self.assertEqual(source.fetched_at, saved.last_fetched_at)

    def test_calls_llm_when_text_changed(self, fetch, load_cache, extract, save_records, save_cache) -> None:
        source = document(text="新しい大会情報")
        fetch.return_value = source
        load_cache.return_value = self.cache_for(source, content_hash=hash_document_text("古い大会情報"))
        extract.return_value = [sample_event(title="新しい大会")]

        result = _import_source(source.source_url, robots=AllowAllRobots())

        extract.assert_called_once_with(source, instructions=EXTRACTION_INSTRUCTIONS)
        self.assertFalse(result.llm_skipped)
        saved = save_cache.call_args.args[0]
        self.assertEqual(hash_document_text("新しい大会情報"), saved.content_hash)
        self.assertEqual("新しい大会", saved.extracted_events[0].title)

    def test_overwrites_stored_event_with_different_wording(
        self, fetch, load_cache, extract, save_records, save_cache
    ) -> None:
        source = document()
        fetch.return_value = source
        load_cache.return_value = None
        event = sample_event(title="テスト大会（一般）")
        extract.return_value = [event]
        stored = StoredSchedule(external_id="old", title="テスト大会", starts_at=event.starts_at)

        with patch("jobs.schedule.service.load_stored_schedules", return_value=[stored]) as load_stored:
            result = _import_source(source.source_url, robots=AllowAllRobots())

        self.assertIsNone(result.error)
        load_stored.assert_called_once_with(source.source_url)
        self.assertEqual("old", save_records.call_args.args[1][0].external_id)

    def test_calls_llm_when_extractor_version_changed(
        self, fetch, load_cache, extract, save_records, save_cache
    ) -> None:
        source = document()
        fetch.return_value = source
        load_cache.return_value = self.cache_for(source, extractor_version="old-version")
        extract.return_value = [sample_event()]

        result = _import_source(source.source_url, robots=AllowAllRobots())

        extract.assert_called_once()
        self.assertFalse(result.llm_skipped)

    def test_calls_llm_on_first_run(self, fetch, load_cache, extract, save_records, save_cache) -> None:
        fetch.return_value = document()
        load_cache.return_value = None
        extract.return_value = []

        result = _import_source("https://example.com/events", robots=AllowAllRobots())

        extract.assert_called_once()
        self.assertIsNone(result.error)
        # 大会が 0 件でも記録し、次の回は LLM を省けるようにする
        save_cache.assert_called_once()

    def test_does_not_record_hash_when_saving_events_fails(
        self, fetch, load_cache, extract, save_records, save_cache
    ) -> None:
        fetch.return_value = document()
        load_cache.return_value = None
        extract.return_value = [sample_event()]
        save_records.side_effect = RuntimeError("db error")

        result = _import_source("https://example.com/events", robots=AllowAllRobots())

        self.assertEqual("db error", result.error)
        save_cache.assert_not_called()

    def test_json_sources_do_not_use_cache(self, fetch, load_cache, extract, save_records, save_cache) -> None:
        fetch.return_value = document("json", json.dumps({"events": []}))

        result = _import_source("https://example.com/events", robots=AllowAllRobots())

        self.assertIsNone(result.error)
        load_cache.assert_not_called()
        save_cache.assert_not_called()

    def test_version_changes_with_model(self, *_mocks: object) -> None:
        self.assertNotEqual(extractor_version("model-a"), extractor_version("model-b"))
        self.assertEqual(extractor_version("model-a"), extractor_version("model-a"))


class RobotsCheckerTest(unittest.TestCase):
    """robots.txt の確認のテスト。通信はせず、取得結果を差し替える。"""

    def checker(self, status: int, body: str = "") -> tuple[RobotsChecker, list[str]]:
        requested: list[str] = []

        def fetcher(url: str) -> tuple[int, str]:
            requested.append(url)
            return status, body

        return RobotsChecker(fetcher=fetcher), requested

    def test_robots_url_uses_same_site(self) -> None:
        self.assertEqual(
            "https://example.com:8443/robots.txt",
            robots_url_for("https://example.com:8443/guide/list.html?year=2026"),
        )

    def test_allows_path_not_disallowed(self) -> None:
        checker, _ = self.checker(200, "User-agent: *\nDisallow: /admin/\n")
        checker.ensure_allowed("https://example.com/guide/list.html")

    def test_rejects_disallowed_path(self) -> None:
        checker, _ = self.checker(200, "User-agent: *\nDisallow: /admin/\n")
        with self.assertRaises(RobotsDisallowedError):
            checker.ensure_allowed("https://example.com/admin/page.html")

    def test_rule_for_our_user_agent_applies(self) -> None:
        body = "User-agent: TT-Analyzer-Schedule\nDisallow: /\n\nUser-agent: *\nDisallow:\n"
        checker, _ = self.checker(200, body)
        with self.assertRaises(RobotsDisallowedError):
            checker.ensure_allowed("https://example.com/guide/list.html")

    def test_missing_robots_allows_all(self) -> None:
        checker, _ = self.checker(404)
        checker.ensure_allowed("https://example.com/guide/list.html")

    def test_forbidden_robots_disallows_all(self) -> None:
        checker, _ = self.checker(403)
        with self.assertRaises(RobotsDisallowedError):
            checker.ensure_allowed("https://example.com/guide/list.html")

    def test_server_error_stops_fetching(self) -> None:
        checker, _ = self.checker(503)
        with self.assertRaises(SourceFetchError):
            checker.ensure_allowed("https://example.com/guide/list.html")

    def test_fetches_robots_once_per_site(self) -> None:
        checker, requested = self.checker(200, "User-agent: *\nDisallow:\n")
        checker.ensure_allowed("https://example.com/a.html")
        checker.ensure_allowed("https://example.com/b.pdf")
        checker.ensure_allowed("https://other.example/c.html")
        self.assertEqual(["https://example.com/robots.txt", "https://other.example/robots.txt"], requested)

    def test_fetch_failure_is_remembered_for_the_site(self) -> None:
        requested: list[str] = []

        def failing_fetcher(url: str) -> tuple[int, str]:
            requested.append(url)
            raise SourceFetchError("timeout")

        checker = RobotsChecker(fetcher=failing_fetcher)
        for path in ("a.html", "b.html"):
            with self.assertRaises(SourceFetchError):
                checker.ensure_allowed(f"https://example.com/{path}")
        self.assertEqual(1, len(requested))

    @patch("jobs.schedule.service.fetch_source")
    def test_disallowed_source_is_not_fetched(self, fetch) -> None:
        checker, _ = self.checker(200, "User-agent: *\nDisallow: /\n")

        result = _import_source("https://example.com/events", robots=checker)

        fetch.assert_not_called()
        self.assertIn("robots.txt disallows", result.error or "")


if __name__ == "__main__":
    unittest.main()
