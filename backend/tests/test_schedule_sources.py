import importlib.util
import unittest
from pathlib import Path

from pydantic import ValidationError

from table_tennis_backend.schedule.schemas import ScheduleSourceCreateRequest, ScheduleSourceUpdateRequest


def _load_migration():
    path = (
        Path(__file__).resolve().parents[1]
        / "src/table_tennis_backend/migrations/versions/0004_add_schedule_sources.py"
    )
    spec = importlib.util.spec_from_file_location("migration_0004", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


class InitialSourcesTest(unittest.TestCase):
    """版 0004 で登録する初期値のテスト。"""

    def setUp(self) -> None:
        self.rows = _load_migration().initial_rows()

    def test_registers_six_enabled_sources_with_unique_urls(self) -> None:
        self.assertEqual(6, len(self.rows))
        self.assertEqual(6, len({row["url"] for row in self.rows}))
        self.assertTrue(all(row["enabled"] for row in self.rows))

    def test_urls_are_ascii_and_named(self) -> None:
        for row in self.rows:
            self.assertTrue(str(row["url"]).isascii(), row["url"])
            self.assertTrue(str(row["url"]).startswith("https://"), row["url"])
            self.assertTrue(row["name"])

    def test_p4match_covers_osaka_and_kyoto(self) -> None:
        p4match = next(row for row in self.rows if "p4match.com" in str(row["url"]))
        self.assertEqual("大阪府・京都府", p4match["region"])


class ScheduleSourceRequestTest(unittest.TestCase):
    def test_trims_name_and_url(self) -> None:
        req = ScheduleSourceCreateRequest(name="  協会 ", url=" https://example.com/a ")
        self.assertEqual("協会", req.name)
        self.assertEqual("https://example.com/a", req.url)
        self.assertTrue(req.enabled)

    def test_rejects_non_http_url(self) -> None:
        for url in ("ftp://example.com/a", "example.com/a", "https://user:pw@example.com/a"):
            with self.assertRaises(ValidationError):
                ScheduleSourceCreateRequest(name="協会", url=url)

    def test_rejects_blank_name(self) -> None:
        with self.assertRaises(ValidationError):
            ScheduleSourceCreateRequest(name="  ", url="https://example.com/a")

    def test_update_allows_partial_values(self) -> None:
        req = ScheduleSourceUpdateRequest(enabled=False)
        self.assertEqual({"enabled": False}, req.model_dump(exclude_unset=True))
        with self.assertRaises(ValidationError):
            ScheduleSourceUpdateRequest(url="not a url")
