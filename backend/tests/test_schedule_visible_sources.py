import unittest
from datetime import date, datetime
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from table_tennis_backend.schedule.store import (
    ScheduledMatch,
    ScheduleSource,
    ScheduleVenue,
    VenuePlace,
    create_schedule_source,
    fetch_scheduled_matches,
    sync_schedule_sources,
    update_schedule_source,
)

OLD_URL = "https://a.example/2026"
NEW_URL = "https://a.example/"
TODAY = date(2027, 1, 1)


class VisibleSourcesTest(unittest.TestCase):
    """有効な参照サイトの大会だけを日程に出すことのテスト。DB はメモリ上の SQLite を使う。"""

    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        for model in (ScheduleSource, ScheduleVenue, ScheduledMatch, VenuePlace):
            model.__table__.create(self.engine)
        patcher = patch("table_tennis_backend.schedule.store.get_engine", return_value=self.engine)
        patcher.start()
        self.addCleanup(self.engine.dispose)
        self.addCleanup(patcher.stop)

    def add_match(self, url: str, *, hidden: bool = False) -> None:
        with Session(self.engine) as session:
            session.add(
                ScheduledMatch(
                    provider_url=url, external_id=f"{url}-{hidden}", title="大会", source_url=url,
                    starts_at=datetime(2027, 2, 1), venue="", prefecture="", competition="", hidden=hidden,
                )
            )
            session.commit()

    def visible_urls(self, *, hidden: bool = False) -> list[str]:
        return [row["provider_url"] for row in fetch_scheduled_matches(TODAY, hidden=hidden)]

    def test_changed_url_does_not_show_old_and_new_matches(self) -> None:
        create_schedule_source({"name": "連盟", "url": OLD_URL, "enabled": True})
        self.add_match(OLD_URL)
        self.add_match(NEW_URL)
        self.assertEqual([OLD_URL], self.visible_urls())
        sync_schedule_sources([{"name": "連盟", "url": NEW_URL, "region": ""}])
        self.assertEqual([NEW_URL], self.visible_urls())

    def test_reenabled_source_shows_its_matches_again(self) -> None:
        source_id = create_schedule_source({"name": "連盟", "url": OLD_URL, "enabled": True})["id"]
        self.add_match(OLD_URL)
        self.add_match(OLD_URL, hidden=True)
        for enabled, expected in ((False, []), (True, [OLD_URL])):
            with self.subTest(enabled=enabled):
                update_schedule_source(source_id, {"enabled": enabled})
                self.assertEqual(expected, self.visible_urls())
                self.assertEqual(expected, self.visible_urls(hidden=True))


if __name__ == "__main__":
    unittest.main()
