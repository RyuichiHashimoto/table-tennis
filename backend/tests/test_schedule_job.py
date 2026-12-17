import json
import unittest
from contextlib import nullcontext
from datetime import datetime, timezone
from unittest.mock import patch

from pydantic import ValidationError

from jobs.schedule.crawler import parse_json_schedule
from jobs.schedule.discoverer import _build_discovery_payload, _parse_discovery_response
from jobs.schedule.extractor import _build_payload, _parse_response, _split_text
from jobs.schedule.schemas import DiscoveredSource, ExtractedEvent, SourceDocument, SourceImportResult
from jobs.schedule.service import (
    _normalize_events,
    _trusted_detail_url,
    configured_allowed_domains,
    configured_import_mode,
    configured_source_urls,
    run_schedule_import,
)
from jobs.schedule.sources import SourceFetchError, _validate_source_url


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
                starts_at=datetime(2027, 1, 2, 10, 0),
                venue="テスト体育館",
                competition="シングルス",
                detail_url=None,
                status="scheduled",
                evidence="1月2日開催",
                confidence=0.9,
            )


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


class ExtractorTest(unittest.TestCase):
    def test_payload_enables_strict_structured_outputs(self) -> None:
        payload = _build_payload(document(), "大会情報", "test-model")
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertEqual("json_schema", payload["text"]["format"]["type"])

    def test_parses_completed_response(self) -> None:
        output = {"events": [{
            "external_id": None,
            "title": "テスト大会",
            "starts_at": "2027-01-02T10:00:00+09:00",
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
        self.assertEqual("テスト大会", _parse_response(response).events[0].title)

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


class ScheduleServiceTest(unittest.TestCase):
    def test_source_urls_are_trimmed_and_deduplicated(self) -> None:
        urls = configured_source_urls("https://a.example/x, https://b.example/y\nhttps://a.example/x")
        self.assertEqual(["https://a.example/x", "https://b.example/y"], urls)

    def test_reads_mode_and_allowed_domains(self) -> None:
        self.assertEqual("agent", configured_import_mode("agent"))
        self.assertEqual(
            ["jtta.or.jp", "tleague.jp"],
            configured_allowed_domains("jtta.or.jp, tleague.jp\njtta.or.jp"),
        )

    @patch("jobs.schedule.service._import_source")
    @patch("jobs.schedule.service.discover_sources")
    @patch("jobs.schedule.service.schedule_job_lock")
    def test_agent_mode_imports_discovered_urls(self, job_lock, discover_sources, import_source) -> None:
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
            starts_at=datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc),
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


if __name__ == "__main__":
    unittest.main()
