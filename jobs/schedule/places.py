"""会場の位置を Google の Places API で調べる。

会場名での検索は会場ごとに 1 度だけ行い、場所の番号（place_id）を venue_places に残す。
緯度経度は規約で 30 日までしか保存できないので、期限の前に place_id を指定して取り直す。
place_id が間違っていれば venue_places を直接直す。次の回に、直した place_id の位置を取る。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
import json
import os
import re
from typing import Any, NamedTuple
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from table_tennis_backend.schedule.store import (
    POSITION_MAX_AGE,
    clear_old_positions,
    fetch_places_to_locate,
    fetch_unregistered_venues,
    register_venue_place,
    save_place_position,
)

from jobs.schedule.schemas import PlaceLookupSummary


API_KEY_ENV = "GOOGLE_PLACES_API_KEY"
SEARCH_URL = "https://places.googleapis.com/v1/places:searchText"
DETAILS_URL = "https://places.googleapis.com/v1/places/"
# 料金は受け取る項目で決まるので、使う項目だけを指定する
SEARCH_FIELDS = "places.id,places.location,places.formattedAddress,places.types"
DETAILS_FIELDS = "id,location"
TIMEOUT_SEC = 20

# 1 回の実行で検索する会場の上限。残りは次の回に調べる
MAX_SEARCHES_PER_RUN = 50
# 収集は週 1 回なので、次の回までに期限が来る緯度経度は、この回で消す
CLEAR_AGE = POSITION_MAX_AGE - timedelta(days=8)
# 消す前に取り直す
REFRESH_AGE = CLEAR_AGE - timedelta(days=8)
# 続けて失敗したら、API の障害や設定の誤りとみなして打ち切る
MAX_CONSECUTIVE_ERRORS = 3

# 施設ではなく、地域や道路を表す種類。会場が見つからないと、市そのものが返ることがある
_AREA_TYPES = frozenset({"political", "postal_code", "route"})


class PlaceLookupError(RuntimeError):
    """Places API の呼び出しに失敗したことを表す。"""


class Place(NamedTuple):
    """Google の場所の番号と緯度経度。"""

    place_id: str
    latitude: float
    longitude: float


def update_venue_places(*, api_key: str | None = None, now: datetime | None = None) -> PlaceLookupSummary:
    """未登録の会場の検索と、古い緯度経度の取り直しを行い、取り直せなかったものは期限の前に消す。"""
    current = now or datetime.now(timezone.utc)
    key = api_key or os.getenv(API_KEY_ENV)
    summary = PlaceLookupSummary(skipped=not key)
    try:
        if key:
            _register_new_venues(summary, key, current)
            _locate_places(summary, key, current)
    finally:
        # キーを外したあとや失敗した回も、保存の期限は守る
        clear_old_positions(current - CLEAR_AGE)
    return summary


def _register_new_venues(summary: PlaceLookupSummary, api_key: str, now: datetime) -> None:
    consecutive_errors = 0
    for row in fetch_unregistered_venues(MAX_SEARCHES_PER_RUN):
        prefecture, city, venue = row["prefecture"], row["city"], row["venue"]
        try:
            place = search_place(prefecture, city, venue, api_key)
            register_venue_place(
                prefecture, city, venue,
                place_id=place.place_id if place else "",
                latitude=place.latitude if place else None,
                longitude=place.longitude if place else None,
                searched_at=now,
            )
        except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の会場を止めない
            summary.errors.append(f"{venue}: {exc}")
            consecutive_errors += 1
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                return
            continue
        consecutive_errors = 0
        if place:
            summary.registered += 1
        else:
            summary.undecided += 1


def _locate_places(summary: PlaceLookupSummary, api_key: str, now: datetime) -> None:
    rows = fetch_places_to_locate(now - REFRESH_AGE)
    # 大体育室と小体育室のように、同じ場所を指す会場は 1 度だけ取る
    venues = {row["place_id"]: row["venue"] for row in rows}
    consecutive_errors = 0
    for place_id, venue in venues.items():
        try:
            place = fetch_place(place_id, api_key)
            save_place_position(place_id, latitude=place.latitude, longitude=place.longitude, located_at=now)
        except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の会場を止めない
            summary.errors.append(f"{venue}: {exc}")
            consecutive_errors += 1
            if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                return
            continue
        consecutive_errors = 0
        summary.located += 1


def search_place(prefecture: str, city: str, venue: str, api_key: str) -> Place | None:
    """会場名で検索した 1 位を返す。施設でない・市区町村が違うなら、別の場所とみなして None。"""
    response = _request_json(
        SEARCH_URL,
        api_key,
        SEARCH_FIELDS,
        {"textQuery": build_query(prefecture, city, venue), "languageCode": "ja", "regionCode": "JP", "pageSize": 1},
    )
    results = response.get("places") or []
    if not results:
        return None
    first = results[0]
    if _AREA_TYPES.intersection(first.get("types", [])):
        return None
    address = _compact(first.get("formattedAddress", ""))
    if _compact(prefecture) not in address or _compact(city) not in address:
        return None
    return _to_place(first)


def fetch_place(place_id: str, api_key: str) -> Place:
    """place_id を指定して、今の緯度経度を取る。"""
    return _to_place(_request_json(DETAILS_URL + urllib.parse.quote(place_id, safe=""), api_key, DETAILS_FIELDS))


def build_query(prefecture: str, city: str, venue: str) -> str:
    """「大阪府 吹田市 吹田卓球センター」の形にする。会場名の先頭にある都道府県は重ねない。"""
    return f"{prefecture} {city} {venue.removeprefix(prefecture).strip()}"


def _compact(value: str) -> str:
    """全角・半角の違いと空白を除いて比べられるようにする。"""
    return re.sub(r"\s", "", unicodedata.normalize("NFKC", value))


def _to_place(value: Mapping[str, Any]) -> Place:
    try:
        location = value["location"]
        # 値が 0 の座標は省かれるが、日本の会場では起こらないので誤りとして扱う
        return Place(str(value["id"]), float(location["latitude"]), float(location["longitude"]))
    except (KeyError, TypeError, ValueError) as exc:
        raise PlaceLookupError("Places API response did not include a location") from exc


def _request_json(url: str, api_key: str, fields: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    """payload があれば POST、無ければ GET で呼ぶ。"""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None,
        headers={"Content-Type": "application/json", "X-Goog-Api-Key": api_key, "X-Goog-FieldMask": fields},
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SEC) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise PlaceLookupError(f"Places API request failed: {exc.code} {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise PlaceLookupError(f"Places API request failed: {exc}") from exc
