import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from jobs.schedule.places import (
    CLEAR_AGE,
    MAX_CONSECUTIVE_ERRORS,
    REFRESH_AGE,
    Place,
    build_query,
    search_place,
    update_venue_places,
)
from table_tennis_backend.schedule.store import (
    ScheduledMatch,
    ScheduleSource,
    ScheduleVenue,
    VenuePlace,
    fetch_scheduled_matches,
)

URL = "https://a.example/"
VENUE = "吹田卓球センター"
KEY = ("大阪府", "吹田市", VENUE)
NOW = datetime.now(timezone.utc)
FOUND = Place("place-1", 34.76, 135.52)
MOVED = Place("place-2", 34.80, 135.50)


def result(address: str = "日本、〒564-0028 大阪府吹田市昭和町1-1", types: tuple[str, ...] = ("gym",)) -> dict:
    return {
        "id": FOUND.place_id, "formattedAddress": address, "types": list(types),
        "location": {"latitude": FOUND.latitude, "longitude": FOUND.longitude},
    }


class SearchPlaceTest(unittest.TestCase):
    def search(self, places: list[dict], city: str = "吹田市") -> Place | None:
        with patch("jobs.schedule.places._request_json", return_value={"places": places} if places else {}):
            return search_place("大阪府", city, VENUE, "key")

    def test_accepts_facility_in_same_city(self) -> None:
        self.assertEqual(FOUND, self.search([result()]))
        self.assertEqual(FOUND, self.search([result("日本、大阪府 大阪市 浪速区湊町１丁目")], "大阪市浪速区"))

    def test_rejects_doubtful_results(self) -> None:
        cases = {
            "見つからない": [],
            "別の市": [result("日本、大阪府茨木市1-1")],
            "別の都道府県": [result("日本、京都府吹田市1-1")],
            "施設ではなく市そのもの": [result("日本、大阪府吹田市", ("locality", "political"))],
        }
        for name, places in cases.items():
            with self.subTest(name):
                self.assertIsNone(self.search(places))

    def test_query_does_not_repeat_prefecture(self) -> None:
        self.assertEqual("大阪府 大阪市東成区 緑橋卓球場", build_query("大阪府", "大阪市東成区", "大阪府　緑橋卓球場"))


class UpdateVenuePlacesTest(unittest.TestCase):
    """検索は 1 度だけで、手で直した内容を守ることのテスト。DB はメモリ上の SQLite を使う。"""

    def setUp(self) -> None:
        self.engine = create_engine("sqlite://")
        for model in (ScheduleSource, ScheduleVenue, ScheduledMatch, VenuePlace):
            model.__table__.create(self.engine)
        self.addCleanup(self.engine.dispose)
        self.start("table_tennis_backend.schedule.store.get_engine", return_value=self.engine)
        self.search = self.start("jobs.schedule.places.search_place", return_value=FOUND)
        self.fetch = self.start("jobs.schedule.places.fetch_place", return_value=MOVED)
        with Session(self.engine) as session:
            session.add(ScheduleSource(name="協会", url=URL, enabled=True))
            session.commit()
        self.add_match(VENUE)

    def start(self, target: str, **kwargs):
        patcher = patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def add_match(self, venue: str, city: str = "吹田市") -> None:
        with Session(self.engine) as session:
            session.add(ScheduledMatch(
                provider_url=URL, external_id=venue, title="大会", source_url=URL,
                starts_at=NOW + timedelta(days=100), venue=venue, prefecture="",
            ))
            session.add(ScheduleVenue(
                provider_url=URL, venue=venue, known_prefecture="", prefecture="大阪府", city=city, looked_up_at=NOW,
            ))
            session.commit()

    def edit_place(self, **values) -> None:
        with Session(self.engine) as session:
            row = session.get(VenuePlace, KEY)
            for name, value in values.items():
                setattr(row, name, value)
            session.commit()

    def place(self) -> VenuePlace:
        with Session(self.engine) as session:
            return session.get(VenuePlace, KEY)

    def shown_position(self) -> tuple[float | None, float | None]:
        row = fetch_scheduled_matches()[0]
        return row["latitude"], row["longitude"]

    def run_job(self, now: datetime = NOW):
        return update_venue_places(api_key="key", now=now)

    def test_searches_each_venue_only_once(self) -> None:
        self.assertEqual(1, self.run_job().registered)
        self.assertEqual((FOUND.latitude, FOUND.longitude), self.shown_position())
        self.run_job()
        self.search.assert_called_once_with(*KEY, "key")
        self.fetch.assert_not_called()

    def test_undecided_venue_is_not_searched_again(self) -> None:
        self.search.return_value = None
        self.assertEqual(1, self.run_job().undecided)
        self.run_job()
        self.assertEqual(1, self.search.call_count)
        self.fetch.assert_not_called()
        self.assertEqual((None, None), self.shown_position())

    def test_corrected_place_id_is_located_and_kept(self) -> None:
        self.run_job()
        self.edit_place(place_id=MOVED.place_id)
        self.assertEqual((None, None), self.shown_position())
        self.run_job()
        self.fetch.assert_called_once_with(MOVED.place_id, "key")
        self.assertEqual(MOVED.place_id, self.place().place_id)
        self.assertEqual((MOVED.latitude, MOVED.longitude), self.shown_position())
        self.assertEqual(1, self.search.call_count)

    def test_old_position_is_refreshed_by_place_id(self) -> None:
        self.run_job()
        self.run_job(NOW + REFRESH_AGE + timedelta(days=1))
        self.fetch.assert_called_once_with(FOUND.place_id, "key")
        self.assertEqual((MOVED.latitude, MOVED.longitude), self.shown_position())

    def test_position_is_cleared_when_it_cannot_be_refreshed(self) -> None:
        self.run_job()
        self.fetch.side_effect = RuntimeError("api down")
        self.run_job(NOW + CLEAR_AGE + timedelta(days=1))
        self.assertEqual((None, None), self.shown_position())
        self.assertEqual(FOUND.place_id, self.place().place_id)

    def test_without_key_nothing_is_searched(self) -> None:
        with patch.dict("os.environ", {"GOOGLE_PLACES_API_KEY": ""}):
            self.assertTrue(update_venue_places(now=NOW).skipped)
        self.search.assert_not_called()

    def test_venue_without_city_is_not_searched(self) -> None:
        self.add_match("市民体育館", city="")
        self.run_job()
        self.assertEqual(1, self.search.call_count)

    def test_failures_are_not_saved_and_stop_early(self) -> None:
        for index in range(MAX_CONSECUTIVE_ERRORS + 1):
            self.add_match(f"会場{index}")
        self.search.side_effect = RuntimeError("api down")
        self.assertEqual(MAX_CONSECUTIVE_ERRORS, len(self.run_job().errors))
        self.assertEqual(MAX_CONSECUTIVE_ERRORS, self.search.call_count)
        self.assertIsNone(self.place())


if __name__ == "__main__":
    unittest.main()
