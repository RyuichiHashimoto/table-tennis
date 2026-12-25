import sqlite3
import tempfile
import unittest
from pathlib import Path

from table_tennis_backend.common.migrate import (
    BaselineMismatchError,
    MigrationAction,
    decide_action,
)
from table_tennis_backend.video.import_sqlite import read_sqlite_videos


BASELINE = {
    "matches": frozenset({"id", "uuid", "title"}),
    "points": frozenset({"id", "match_id"}),
}


class DecideActionTest(unittest.TestCase):
    """起動時に行う処理の判定のテスト。DB は使わない。"""

    def test_recorded_db_is_upgraded(self) -> None:
        self.assertEqual(MigrationAction.UPGRADE, decide_action("0002", {}, BASELINE))

    def test_recorded_db_is_upgraded_even_if_columns_differ(self) -> None:
        # 記録がある DB は、以後の版で変わっていて当然なので、0001 とは比べない
        self.assertEqual(MigrationAction.UPGRADE, decide_action("0003", {"matches": {"id"}}, BASELINE))

    def test_empty_db_is_built_from_scratch(self) -> None:
        self.assertEqual(MigrationAction.UPGRADE, decide_action(None, {}, BASELINE))

    def test_existing_db_with_all_columns_is_stamped(self) -> None:
        existing = {
            # 余分なカラム（match_date）は問わない
            "matches": {"id", "uuid", "title", "match_date"},
            "points": {"id", "match_id"},
        }
        self.assertEqual(MigrationAction.STAMP_BASELINE_THEN_UPGRADE, decide_action(None, existing, BASELINE))

    def test_existing_db_missing_a_column_is_rejected(self) -> None:
        existing = {"matches": {"id", "uuid"}, "points": {"id", "match_id"}}
        with self.assertRaisesRegex(BaselineMismatchError, "matches: title"):
            decide_action(None, existing, BASELINE)

    def test_existing_db_missing_a_table_is_rejected(self) -> None:
        with self.assertRaisesRegex(BaselineMismatchError, "points: id, match_id"):
            decide_action(None, {"matches": {"id", "uuid", "title"}}, BASELINE)


class ReadSqliteVideosTest(unittest.TestCase):
    """tt_analyzer.db から動画の記録を読む部分のテスト。"""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "tt_analyzer.db"

    def tearDown(self) -> None:
        self.directory.cleanup()

    def create(self, columns_sql: str, rows: list[tuple]) -> None:
        connection = sqlite3.connect(self.path)
        connection.execute(f"CREATE TABLE downloaded_videos (id INTEGER PRIMARY KEY, {columns_sql})")
        for row in rows:
            placeholders = ", ".join("?" for _ in row)
            connection.execute(
                f"INSERT INTO downloaded_videos (source_url, local_path, downloaded_at) VALUES ({placeholders})", row
            )
        connection.commit()
        connection.close()

    def test_reads_old_schema_without_segment_columns(self) -> None:
        self.create(
            "source_url TEXT, local_path TEXT, downloaded_at TEXT",
            [("https://example.com/a", "/videos/a.mp4", "2026-05-01T10:00:00")],
        )
        videos = read_sqlite_videos(self.path)
        self.assertEqual([{
            "source_url": "https://example.com/a",
            "local_path": "/videos/a.mp4",
            "downloaded_at": "2026-05-01T10:00:00",
        }], videos)

    def test_missing_table_returns_no_videos(self) -> None:
        sqlite3.connect(self.path).close()
        self.assertEqual([], read_sqlite_videos(self.path))

    def test_missing_required_column_is_an_error(self) -> None:
        self.create("source_url TEXT, local_path TEXT, downloaded_at TEXT", [])
        connection = sqlite3.connect(self.path)
        connection.execute("ALTER TABLE downloaded_videos RENAME COLUMN downloaded_at TO saved_at")
        connection.close()
        with self.assertRaisesRegex(ValueError, "downloaded_at"):
            read_sqlite_videos(self.path)

    def test_missing_file_is_an_error(self) -> None:
        with self.assertRaises(FileNotFoundError):
            read_sqlite_videos(self.path)


if __name__ == "__main__":
    unittest.main()
