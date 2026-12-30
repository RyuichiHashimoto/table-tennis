import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from jobs.schedule.prefectures import prefecture_in
from jobs.schedule.schemas import PendingVenue, VenueLocation
from jobs.schedule.venues import (
    MAX_CONSECUTIVE_ERRORS,
    VenueLookupError,
    _build_payload,
    _parse_location,
    lookup_pending_venues,
    lookup_venue,
)

EVIDENCE_URL = "https://example.com/access?id=1"
NOW = datetime(2027, 1, 1, tzinfo=timezone.utc)


def pending(name: str = "吹田卓球センター") -> PendingVenue:
    return PendingVenue(
        provider_url="https://example.com/list", venue=name, known_prefecture="大阪府",
        title="テスト大会", source_url="https://example.com/1", provider_name=None, region=None,
    )


def response(prefecture: str = "大阪府", city: str = "吹田市", evidence_url: str = EVIDENCE_URL) -> dict:
    answer = {"prefecture": prefecture, "city": city, "evidence_url": evidence_url}
    return {
        "status": "completed",
        "output": [
            {"type": "web_search_call", "action": {"sources": [{"url": EVIDENCE_URL}]}},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(answer)}]},
        ],
    }


class PrefectureInTest(unittest.TestCase):
    def test_reads_only_when_exactly_one_is_written(self) -> None:
        cases = {
            "大阪府　緑橋卓球場": "大阪府",
            "東京都府中市総合体育館": "東京都",
            "大阪府・京都府": "",
            "吹田卓球センター": "",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(expected, prefecture_in(text))


class ParseLocationTest(unittest.TestCase):
    def test_accepts_grounded_answer(self) -> None:
        for city in ("吹田市", "大阪市浪速区", "久御山町"):
            with self.subTest(city=city):
                self.assertEqual(city, _parse_location(response(city=city), "大阪府").city)

    def test_ignores_tracking_parameter_in_evidence_url(self) -> None:
        location = _parse_location(response(evidence_url=EVIDENCE_URL + "&utm_source=openai"), "")
        self.assertEqual(EVIDENCE_URL, location.evidence_url)

    def test_treats_doubtful_answers_as_unknown(self) -> None:
        cases = {
            "検索していないページ": (response(evidence_url="https://invented.example/"), ""),
            "収集元と違う都道府県": (response(prefecture="京都府"), "大阪府"),
            "存在しない都道府県": (response(prefecture="大阪"), ""),
            "市区町村でない": (response(city="吹田市江坂町1-2"), ""),
            "不明という回答": (response("", "", ""), "大阪府"),
        }
        for name, (answer, known) in cases.items():
            with self.subTest(name):
                self.assertEqual(VenueLocation.unknown(), _parse_location(answer, known))


class LookupTest(unittest.TestCase):
    def test_payload_requires_web_search(self) -> None:
        payload = _build_payload(pending(), "test-model")
        self.assertEqual("required", payload["tool_choice"])
        self.assertTrue(payload["text"]["format"]["strict"])
        self.assertIn("吹田卓球センター", payload["input"])

    @patch.dict("os.environ", {"OPENAI_API_KEY": ""})
    def test_requires_api_key(self) -> None:
        with self.assertRaises(VenueLookupError):
            lookup_venue(pending())

    @patch("jobs.schedule.venues.save_venue")
    @patch("jobs.schedule.venues.lookup_venue")
    @patch("jobs.schedule.venues.load_pending_venues")
    def test_saves_unknown_but_not_failures(self, load, lookup, save) -> None:
        load.return_value = [pending("A"), pending("B"), pending("C")]
        found = VenueLocation(prefecture="大阪府", city="吹田市", evidence_url=EVIDENCE_URL)
        lookup.side_effect = [found, RuntimeError("timeout"), VenueLocation.unknown()]
        summary = lookup_pending_venues(["https://example.com/list"], now=NOW)
        self.assertEqual((1, 1, 1), (summary.found, summary.unknown, len(summary.errors)))
        self.assertEqual(["A", "C"], [call.args[0].venue for call in save.call_args_list])

    @patch("jobs.schedule.venues.lookup_venue", side_effect=RuntimeError("api down"))
    @patch("jobs.schedule.venues.load_pending_venues")
    def test_stops_after_repeated_failures(self, load, lookup) -> None:
        load.return_value = [pending(str(i)) for i in range(10)]
        lookup_pending_venues(["https://example.com/list"], now=NOW)
        self.assertEqual(MAX_CONSECUTIVE_ERRORS, lookup.call_count)


if __name__ == "__main__":
    unittest.main()
