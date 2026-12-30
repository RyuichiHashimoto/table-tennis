"""収集した大会を、登録済みの同じ大会と対応づける。

LLM は読み直すたびに大会名や会場の書き方が少し変わる。書き方から作った external_id だけで
判定すると同じ大会が二重に登録されるため、登録済みの大会の external_id を引き継ぐ。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import date, datetime
import re
from typing import Protocol, TypeVar
import unicodedata
from zoneinfo import ZoneInfo

from jobs.schedule.schemas import ExtractedEvent, ScheduleRecord, StoredSchedule


_TOKYO = ZoneInfo("Asia/Tokyo")
_PARENTHESES_PATTERN = re.compile(r"\([^()]*\)")
_NUMBER_PATTERN = re.compile(r"\d+")


class _Dated(Protocol):
    @property
    def title(self) -> str: ...

    @property
    def starts_at(self) -> datetime: ...


_Item = TypeVar("_Item", bound=_Dated)


def reuse_stored_ids(records: list[ScheduleRecord], stored: list[StoredSchedule]) -> list[ScheduleRecord]:
    """登録済みの大会と同じと判断した大会に、登録済みの external_id を引き継ぐ。

    同じ開催日の中で、大会名、かっこ内を除いた大会名の順に比べる。
    相手を 1 件に絞れない場合は、別の大会を上書きしないよう引き継がない。
    """
    stored_ids = {item.external_id for item in stored}
    matched = {record.external_id: record.external_id for record in records if record.external_id in stored_ids}

    for title_key in (_normalize_title, _base_title):
        records_by_key = _group_by_date_and_title(records, title_key)
        stored_by_key = _group_by_date_and_title(stored, title_key)
        for key, same_records in records_by_key.items():
            same_stored = stored_by_key.get(key, [])
            if len(same_records) != 1 or len(same_stored) != 1:
                continue
            record, candidate = same_records[0], same_stored[0]
            if record.external_id in matched or candidate.external_id in matched.values():
                continue
            if _has_different_notes(record.title, candidate.title):
                continue
            matched[record.external_id] = candidate.external_id

    return [
        record.model_copy(update={"external_id": matched.get(record.external_id, record.external_id)})
        for record in records
    ]


def find_stored_non_tournaments(events: list[ExtractedEvent], stored: list[StoredSchedule]) -> list[str]:
    """大会以外、または参加者が限られると判定した催しと、開催日・名前が同じ登録済みの行の external_id を返す。

    大会以外を除く判定を入れる前に登録した行や、判定が変わった行を見つけるために使う。
    同じ日・同じ名前の大会もあるときは、大会を隠さないよう対象にしない。
    """
    tournaments = _group_by_date_and_title([e for e in events if e.kind == "tournament"], _normalize_title)
    others = _group_by_date_and_title([e for e in events if e.kind != "tournament"], _normalize_title)
    return [
        item.external_id
        for key, items in _group_by_date_and_title(stored, _normalize_title).items()
        if key in others and key not in tournaments
        for item in items
    ]


def same_title(left: str, right: str) -> bool:
    """回数や主催者名などが付いていても、一方の大会名が他方を含めば True。"""
    left_title, right_title = _base_title(left), _base_title(right)
    if not left_title or not right_title or _has_different_notes(left, right):
        return False
    return left_title in right_title or right_title in left_title


def _group_by_date_and_title(
    items: Sequence[_Item], title_key: Callable[[str], str]
) -> dict[tuple[date, str], list[_Item]]:
    groups: dict[tuple[date, str], list[_Item]] = defaultdict(list)
    for item in items:
        title = title_key(item.title)
        if title:
            groups[(item.starts_at.astimezone(_TOKYO).date(), title)].append(item)
    return groups


def _normalize_title(title: str) -> str:
    """全角・半角、大文字・小文字、空白の違いをなくす。"""
    return "".join(unicodedata.normalize("NFKC", title).casefold().split())


def _base_title(title: str) -> str:
    """かっこ内の補足を除いた大会名を返す。"""
    return _PARENTHESES_PATTERN.sub("", _normalize_title(title))


def _has_different_notes(left: str, right: str) -> bool:
    """両方にかっこ書きがあり内容が違えば True（「（一般）」と「（高校）」は別の大会とみなす）。

    「（レディース）」と「（レディース大会）」のように、一方が他方を含むものは書き方の違いとみなす。
    ただし「（1部）」と「（11部）」のように、数字が違うものは別の大会とする。
    """
    left_notes = _notes(left)
    right_notes = _notes(right)
    if not left_notes or not right_notes:
        return False
    if _NUMBER_PATTERN.findall(left_notes) != _NUMBER_PATTERN.findall(right_notes):
        return True
    return left_notes not in right_notes and right_notes not in left_notes


def _notes(title: str) -> str:
    """かっこ内の補足をつなげて返す。無ければ空文字。"""
    return "".join(note[1:-1] for note in _PARENTHESES_PATTERN.findall(_normalize_title(title)))
