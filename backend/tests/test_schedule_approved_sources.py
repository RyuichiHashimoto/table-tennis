"""公開用で収集元を一覧に固定する処理のテスト。"""

from __future__ import annotations

from contextlib import nullcontext
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.routing import APIRoute
from sqlalchemy import create_engine

from jobs.schedule.approved_sources import (
    ApprovedSource,
    ApprovedSourcesError,
    approved_domains,
    dump_approved_sources,
    load_approved_sources,
    sources_locked,
)
from jobs.schedule.schemas import SourceImportResult, PlaceLookupSummary, VenueLookupSummary
from jobs.schedule.service import run_schedule_import
from jobs.schedule.sources import SourceFetchError, _SafeRedirectHandler
from table_tennis_backend.schedule.router import ensure_sources_editable, router
from table_tennis_backend.schedule.store import (
    ScheduleSource,
    create_schedule_source,
    fetch_schedule_sources,
    sync_schedule_sources,
)

URL = "https://a.example/x"
OTHER_URL = "https://evil.example/x"
LOCKED = {"SCHEDULE_SOURCES_LOCKED": "true", "SCHEDULE_IMPORT_MODE": ""}
UNLOCKED = {"SCHEDULE_SOURCES_LOCKED": ""}


class ApprovedSourcesFileTest(unittest.TestCase):
    def load(self, text: str):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sources.json"
            path.write_text(text, encoding="utf-8")
            return load_approved_sources(path)

    def test_dumps_only_enabled_sources_without_memo(self) -> None:
        row = {"id": 1, "name": "協会", "region": "大阪府", "memo": "秘密", "enabled": True}
        text = dump_approved_sources(
            [{**row, "url": "https://b.example/"}, {**row, "url": OTHER_URL, "enabled": False}, {**row, "url": URL}]
        )
        self.assertEqual([URL, "https://b.example/"], [source.url for source in self.load(text)])
        self.assertNotIn("秘密", text)

    def test_rejects_dump_without_enabled_sources(self) -> None:
        with self.assertRaises(ApprovedSourcesError):
            dump_approved_sources([])

    def test_rejects_broken_files(self) -> None:
        source = {"name": "協会", "url": URL}
        for text in ("", "{", "[]", "{}", json.dumps([source, source]), json.dumps([{**source, "url": "file:///a"}])):
            with self.subTest(text=text), self.assertRaises(ApprovedSourcesError):
                self.load(text)
        with self.assertRaises(ApprovedSourcesError):
            load_approved_sources(Path("/nonexistent.json"))

    def test_committed_file_is_valid(self) -> None:
        self.assertTrue(load_approved_sources())

    def test_rejects_unknown_lock_value(self) -> None:
        with patch.dict(os.environ, {"SCHEDULE_SOURCES_LOCKED": "ture"}), self.assertRaises(ApprovedSourcesError):
            sources_locked()


class LockedImportTest(unittest.TestCase):
    def setUp(self) -> None:
        self.load_db = self.replace("load_enabled_source_urls", return_value=[OTHER_URL])
        self.replace("load_approved_sources", return_value=[ApprovedSource(name="協会", url=URL)])
        self.replace("schedule_job_lock", side_effect=lambda: nullcontext(True))
        self.replace("_record_result")
        self.replace("_lookup_venues", return_value=VenueLookupSummary())
        self.replace("_update_places", return_value=PlaceLookupSummary())
        self.import_source = self.replace(
            "_import_source", side_effect=lambda url, **_: SourceImportResult(source_url=url)
        )

    def replace(self, name: str, **kwargs):
        patcher = patch(f"jobs.schedule.service.{name}", **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def imported_urls(self) -> list[str]:
        return [call.args[0] for call in self.import_source.call_args_list]

    @patch.dict(os.environ, LOCKED)
    def test_ignores_urls_in_db(self) -> None:
        run_schedule_import()
        self.assertEqual([URL], self.imported_urls())
        self.assertEqual(["a.example"], self.import_source.call_args.kwargs["allowed_domains"])
        self.load_db.assert_not_called()

    @patch.dict(os.environ, LOCKED)
    def test_rejects_unapproved_url_and_agent_mode(self) -> None:
        with self.assertRaises(ApprovedSourcesError):
            run_schedule_import([URL, OTHER_URL], mode="url")
        with self.assertRaises(ApprovedSourcesError):
            run_schedule_import(mode="agent", prompt="大会を探す")
        self.import_source.assert_not_called()

    def test_treats_www_and_bare_domain_as_same_site(self) -> None:
        self.assertEqual(["ikeda.in"], approved_domains([ApprovedSource(name="池田市", url="https://www.ikeda.in/x")]))

    @patch.dict(os.environ, UNLOCKED)
    def test_development_still_uses_db(self) -> None:
        run_schedule_import(mode="url")
        self.assertEqual([OTHER_URL], self.imported_urls())
        self.assertIsNone(self.import_source.call_args.kwargs["allowed_domains"])

    def test_rejects_redirect_to_unapproved_site(self) -> None:
        with self.assertRaisesRegex(SourceFetchError, "not allowed"):
            _SafeRedirectHandler(["a.example"]).redirect_request(None, None, 302, "", {}, OTHER_URL)


class LockedApiTest(unittest.TestCase):
    def test_only_changes_are_guarded(self) -> None:
        guarded = {
            (method, route.path)
            for route in router.routes
            if isinstance(route, APIRoute)
            and any(dependency.call is ensure_sources_editable for dependency in route.dependant.dependencies)
            for method in route.methods
        }
        self.assertEqual(
            {
                ("POST", "/schedule/sources"),
                ("PATCH", "/schedule/sources/{source_id}"),
                ("DELETE", "/schedule/sources/{source_id}"),
            },
            guarded,
        )

    def test_returns_403_only_when_locked(self) -> None:
        with patch.dict(os.environ, LOCKED), self.assertRaises(HTTPException) as caught:
            ensure_sources_editable()
        self.assertEqual(403, caught.exception.status_code)
        with patch.dict(os.environ, UNLOCKED):
            ensure_sources_editable()


class SyncSourcesTest(unittest.TestCase):
    def test_matches_table_to_list(self) -> None:
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        ScheduleSource.__table__.create(engine)
        with patch("table_tennis_backend.schedule.store.get_engine", return_value=engine):
            create_schedule_source({"name": "旧名", "url": URL, "enabled": False, "memo": "メモ"})
            create_schedule_source({"name": "不審", "url": OTHER_URL})
            approved = [
                {"name": "協会", "url": URL, "region": "大阪府"},
                {"name": "追加", "url": "https://b.example/", "region": ""},
            ]
            for _ in range(2):  # 起動のたびに実行しても結果は同じ
                sync_schedule_sources(approved)
            rows = {row["url"]: row for row in fetch_schedule_sources()}
        self.assertEqual(3, len(rows))
        self.assertEqual(("協会", True, "メモ"), tuple(rows[URL][key] for key in ("name", "enabled", "memo")))
        self.assertTrue(rows["https://b.example/"]["enabled"])
        self.assertFalse(rows[OTHER_URL]["enabled"])


if __name__ == "__main__":
    unittest.main()
