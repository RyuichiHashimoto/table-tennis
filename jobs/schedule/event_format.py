"""大会の種目・団体戦の形式・人数・男女の条件を、文字列から読み取る。

書かれていないことは推測せず、不明（空、または unknown）のままにする。
"""

from __future__ import annotations

from collections.abc import Iterable
import re
import unicodedata

from jobs.schedule.schemas import EventFormat, EventType, ExtractedEvent, GenderRule


# 画面に並べる順
EVENT_TYPE_ORDER: tuple[EventType, ...] = ("singles", "doubles", "team")
# 1 試合に含まれるシングルス・ダブルスの数がこれより少なければ、団体戦の形式とはみなさない
MIN_TEAM_MATCHES = 3
# 「3ダブルス」は DDD と書く。これより多いときは「5S」のように数で書く
MAX_SPELLED_MATCHES = 3

_KANJI_DIGITS = str.maketrans("一二三四五六七八九", "123456789")
# 「1番ダブルス・2番シングルス・3番シングルス」
_NUMBERED = re.compile(r"([1-9])番\s*[:はが]?\s*(ダブルス|シングルス?|[DWS](?![A-Z]))")
# 「DSS」「WSS」
_SPELLED = re.compile(r"(?<![A-Z])[DWS]{3,7}(?![A-Z])")
# 「1ダブルス2シングルス」「2D1S」「3W」
_COUNT = r"(?<![\d第])[1-9]\s*(?:ダブルス|シングルス?|[DWS](?![A-Z]))"
_COUNTED = re.compile(rf"{_COUNT}(?:[\s・、,+と]*{_COUNT})*")
_COUNT_PART = re.compile(r"([1-9])\s*(ダブルス|シングルス?|[DWS])")

_TEAM = re.compile(r"団体|チーム(?:戦|リーグ|大会|対抗)|ペアマッチ")
_SINGLES = re.compile(r"シングル|単(?=卓球|大会|$|[\s・、,()])|[男女混子合]S(?![A-Z])")
_DOUBLES = re.compile(r"ダブルス|ミックス|[男女混子合][DW](?![A-Z])")

_OPEN = re.compile(r"男女不問|性別不問|性別(?:の)?制限(?:なし|無し)|混合?シングルス|混合?S(?![A-Z])")
_WOMAN_REQUIRED = re.compile(r"女[子性][^、。\n]{0,8}(?:必須|必ず|以上)")
_MEN = re.compile(r"男子|男性|男女別|男[SDW](?![A-Z])")
_MIXED = re.compile(r"ミックス|混合ダブルス|混合[DW](?![A-Z])")
_WOMEN = re.compile(r"レディース|女子|女性|婦人|女[SDW](?![A-Z])")

_SIZE_RANGE = re.compile(r"([1-9])\s*(?:人|名)?\s*[~〜-]\s*([1-9])\s*(?:人|名)")
_SIZE = re.compile(r"(?<!\d)([1-9])\s*(?:人|名)(?=\s*(?:で|制|団体|の?チーム|1組|$))")


def format_of_event(event: ExtractedEvent) -> EventFormat:
    """抽出した大会の種目と参加の条件を返す。不明な項目は、大会名と区分の文字から読み取る。

    LLM は「1ダブルス2シングルス」を DSS と書くなど、分からない試合順まで決めることがある。
    根拠として引用した原文に形式が書かれていれば、そちらを使う。
    """
    quoted_format = read_team_format(event.evidence)
    # 形式に含まれるシングルス・ダブルスは、大会の種目ではなく団体戦の中身
    event_types: list[EventType] = ["team"] if quoted_format else event.event_types
    extracted = EventFormat(
        event_types=event_types,
        team_format=quoted_format or read_team_format(event.team_format),
        team_size=_team_size(_normalize(event.team_size)),
        gender_rule=event.gender_rule,
    )
    return merge_formats(extracted, read_event_format(event.title, event.competition))


def read_event_format(*texts: str) -> EventFormat:
    """大会名や種目の欄などの文字をつなげて読み取る。"""
    text = _normalize(" ".join(texts))
    team_format = read_team_format(text)
    event_types: list[EventType] = []
    if team_format or _TEAM.search(text):
        # 「ミックスダブルスによる団体戦」は、ダブルスの大会ではなく団体戦とする
        event_types = ["team"]
    else:
        if _SINGLES.search(text):
            event_types.append("singles")
        if _DOUBLES.search(text):
            event_types.append("doubles")
    return EventFormat(
        event_types=event_types,
        team_format=team_format,
        team_size=_team_size(text) if event_types == ["team"] else "",
        gender_rule=_gender_rule(text),
    )


def read_team_format(value: str) -> str:
    """団体戦の形式を返す。試合順が分かれば「DSS」、本数だけなら「2D1S」。読み取れなければ空文字。

    W はダブルスを表す書き方なので、D にそろえる。
    """
    text = _normalize(value)
    numbered = _NUMBERED.findall(text)
    if len(numbered) >= MIN_TEAM_MATCHES and [int(number) for number, _ in numbered] == list(
        range(1, len(numbered) + 1)
    ):
        return "".join(_letter(name) for _, name in numbered)
    spelled = _SPELLED.search(text)
    if spelled:
        return spelled.group().replace("W", "D")
    for matched in _COUNTED.finditer(text):
        parts = [(int(count), _letter(name)) for count, name in _COUNT_PART.findall(matched.group())]
        total = sum(count for count, _ in parts)
        if total < MIN_TEAM_MATCHES:
            continue
        if len(parts) == 1 and total <= MAX_SPELLED_MATCHES:
            return parts[0][1] * total
        return "".join(f"{count}{letter}" for count, letter in parts)
    return ""


def merge_formats(preferred: EventFormat, fallback: EventFormat) -> EventFormat:
    """preferred で不明な項目だけを fallback で埋める。団体戦でなければ、形式と人数は持たない。"""
    event_types = preferred.event_types or fallback.event_types
    team_format = preferred.team_format or fallback.team_format
    if not event_types and team_format:
        event_types = ["team"]
    is_team = "team" in event_types
    return EventFormat(
        event_types=ordered_types(event_types),
        team_format=team_format if is_team else "",
        team_size=(preferred.team_size or fallback.team_size) if is_team else "",
        gender_rule=preferred.gender_rule if preferred.gender_rule != "unknown" else fallback.gender_rule,
    )


def combine_formats(formats: Iterable[EventFormat]) -> EventFormat:
    """同じ大会が種目ごとに分かれているときに、1 つにまとめる。形式と人数は、食い違えば不明とする。"""
    items = list(formats)
    rules = {item.gender_rule for item in items}
    return EventFormat(
        event_types=ordered_types(name for item in items for name in item.event_types),
        team_format=_only({item.team_format for item in items if item.team_format}),
        team_size=_only({item.team_size for item in items if item.team_size}),
        gender_rule=_combined_rule(rules),
    )


def ordered_types(event_types: Iterable[EventType]) -> list[EventType]:
    """重複を除き、画面に並べる順にする。"""
    found = set(event_types)
    return [name for name in EVENT_TYPE_ORDER if name in found]


def _combined_rule(rules: set[GenderRule]) -> GenderRule:
    """男性だけで出られる種目が 1 つでもあれば、それを採る。出られないと言えるのは、全種目がそうと分かるときだけ。"""
    for rule in ("open", "men"):
        if rule in rules:
            return rule
    if "unknown" in rules or not rules:
        return "unknown"
    return "mixed" if "mixed" in rules else "women"


def _gender_rule(text: str) -> GenderRule:
    if _OPEN.search(text):
        return "open"
    if _WOMAN_REQUIRED.search(text):
        return "mixed"
    if _MEN.search(text):
        return "men"
    if _MIXED.search(text):
        return "mixed"
    return "women" if _WOMEN.search(text) else "unknown"


def _team_size(text: str) -> str:
    text = text.translate(_KANJI_DIGITS)
    matched = _SIZE_RANGE.search(text)
    if matched:
        return f"{matched.group(1)}〜{matched.group(2)}人"
    matched = _SIZE.search(text)
    return f"{matched.group(1)}人" if matched else ""


def _letter(name: str) -> str:
    return "S" if name.startswith(("シ", "S")) else "D"


def _only(values: set[str]) -> str:
    return next(iter(values)) if len(values) == 1 else ""


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).upper().replace("スリーダブルス", "3ダブルス")
