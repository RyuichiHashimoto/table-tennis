"""一覧に会場・開始時刻・申込締切日・種目・男女の条件のどれかが無い大会を、リンク先（要項の PDF など）の情報で補う。

リンク先で参加者が限られると分かった大会は、一覧から除く。大会名と開催日は変えない。リンク先に複数の大会が載っていることがあるため、開催日が同じものだけを使う。
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time as clock_time, timezone
import time
import unicodedata
from urllib.parse import urldefrag, urlparse
from zoneinfo import ZoneInfo

from jobs.schedule.event_format import combine_formats, format_of_event, merge_formats
from jobs.schedule.matching import same_title
from jobs.schedule.schemas import EventFormat, ExtractedEvent, ScheduleRecord, SourcePageCache, StoredSchedule


# 一覧だけで必要な情報がそろうため、リンク先を読まない収集元
EXCLUDED_HOSTS = ("i2unet.com", "p4match.com")
# 収集元 1 件につき、1 回の実行で読むリンク先の上限
MAX_DETAIL_PAGES = 10
# 同じサイトへ続けてアクセスするときにあける秒数（収集方針の「取得のマナー」）
DETAIL_INTERVAL_SEC = 5
MIN_DETAIL_CONFIDENCE = 0.65

_TOKYO = ZoneInfo("Asia/Tokyo")
_NEVER = datetime.min.replace(tzinfo=timezone.utc)

# リンク先の URL を受け取り、抽出した大会と、保存後に記録する内容を返す関数
DetailReader = Callable[[str], tuple[list[ExtractedEvent], SourcePageCache]]


def fill_from_details(
    source_url: str,
    records: list[ScheduleRecord],
    stored: list[StoredSchedule],
    read_detail: DetailReader,
    load_cache: Callable[[str], SourcePageCache | None],
    *,
    now: datetime | None = None,
    sleep: Callable[[float], None] | None = None,
) -> tuple[list[ScheduleRecord], list[SourcePageCache], list[str]]:
    """会場・開始時刻・申込締切日・種目・男女の条件のどれかが無い今後の大会を補い、(大会の一覧, 記録する内容, エラー) を返す。

    読めなかった大会は、登録済みの値があればそれを残す。
    リンク先で参加者が市内在住者などに限られると分かった大会は、一覧に含めない。
    """
    today = (now or datetime.now(timezone.utc)).astimezone(_TOKYO).date()
    targets = [
        record
        for record in records
        if _is_incomplete(record)
        and record.starts_at.astimezone(_TOKYO).date() >= today
        and _is_followable(source_url, record.source_url)
    ]
    events_by_url: dict[str, list[ExtractedEvent]] = {}
    caches: list[SourcePageCache] = []
    errors: list[str] = []
    for url in _select_urls(targets, load_cache):
        (sleep or time.sleep)(DETAIL_INTERVAL_SEC)
        try:
            events_by_url[url], cache = read_detail(url)
            caches.append(cache)
        except Exception as exc:  # noqa: BLE001 - 1 件の失敗で他の大会を止めない
            errors.append(f"{url}: {exc}")

    target_ids = {record.external_id for record in targets}
    stored_by_id = {item.external_id: item for item in stored}
    filled = []
    for record in records:
        if record.external_id in target_ids:
            events = events_by_url.get(_page_url(record.source_url), [])
            if _is_restricted(record, events):
                continue
            record = _fill_from_events(record, events)
        # LLM がリンクを返さず要項を読めない回も、前に分かった値を空に戻さない
        if _is_incomplete(record):
            record = _fill_from_stored(record, stored_by_id.get(record.external_id))
        filled.append(record)
    return filled, caches, errors


def _select_urls(targets: list[ScheduleRecord], load_cache: Callable[[str], SourcePageCache | None]) -> list[str]:
    """上限を超えるときも順に全部を読めるよう、まだ読んでいないもの、前に読んでから長いものを優先する。"""
    urls = list(dict.fromkeys(_page_url(r.source_url) for r in sorted(targets, key=lambda r: r.starts_at)))
    if len(urls) <= MAX_DETAIL_PAGES:
        return urls

    def last_read(url: str) -> datetime:
        cache = load_cache(url)
        return cache.last_fetched_at if cache else _NEVER

    return sorted(urls, key=last_read)[:MAX_DETAIL_PAGES]


def _is_followable(source_url: str, detail_url: str) -> bool:
    """同じサイトの別のページなら True。"""
    if _page_url(detail_url) == _page_url(source_url):
        return False
    host = (urlparse(source_url).hostname or "").lower()
    if any(host == excluded or host.endswith(f".{excluded}") for excluded in EXCLUDED_HOSTS):
        return False
    return (urlparse(detail_url).hostname or "").lower() == host


def _page_url(url: str) -> str:
    return urldefrag(url).url


def _has_time(starts_at: datetime) -> bool:
    """開始時刻が分からない大会は、日本時間の 0:00 で表している。"""
    return starts_at.astimezone(_TOKYO).time() != clock_time(0, 0)


def _is_incomplete(record: ScheduleRecord) -> bool:
    return (
        not record.venue
        or not _has_time(record.starts_at)
        or record.entry_deadline is None
        or record.lacks_format
    )


def _is_same_date(left: datetime, right: datetime) -> bool:
    return left.astimezone(_TOKYO).date() == right.astimezone(_TOKYO).date()


def _is_restricted(record: ScheduleRecord, events: list[ExtractedEvent]) -> bool:
    """同じ大会がリンク先にあり、そのすべてで参加者が限られていれば True。"""
    kinds = {
        event.kind
        for event in events
        if event.kind != "other" and _is_reliable_match(event, record) and same_title(event.title, record.title)
    }
    return kinds == {"restricted"}


def _is_reliable_match(event: ExtractedEvent, record: ScheduleRecord) -> bool:
    """開催日が同じで、確信度が足りていれば True。"""
    return _is_same_date(event.starts_at, record.starts_at) and (
        event.confidence is None or event.confidence >= MIN_DETAIL_CONFIDENCE
    )


def _fill_from_events(record: ScheduleRecord, events: list[ExtractedEvent]) -> ScheduleRecord:
    candidates = [event for event in events if event.kind == "tournament" and _is_reliable_match(event, record)]
    same_named = [event for event in candidates if same_title(event.title, record.title)]
    venues = {
        venue
        for event in same_named or candidates
        if (venue := unicodedata.normalize("NFKC", event.venue).strip())
    }
    times = {event.starts_at for event in same_named or candidates if _has_time(event.starts_at)}
    # 開催日より後の締切日は読み違いとみなす
    start_date = record.starts_at.astimezone(_TOKYO).date()
    deadlines = {
        event.entry_deadline
        for event in same_named or candidates
        if event.entry_deadline is not None and event.entry_deadline <= start_date
    }
    # 同じ大会が種目ごとに分かれているときは、最も早い時刻と、最も遅い締切日を使う
    if same_named and times:
        times = {min(times)}
    if same_named and deadlines:
        deadlines = {max(deadlines)}
    # 別の大会の種目が混ざらないよう、大会名で決められないときは候補が 1 件のときだけ使う
    if same_named or len(candidates) == 1:
        record = fill_format(record, combine_formats(format_of_event(event) for event in same_named or candidates))
    # 候補の値が食い違い、どの大会のものか決められないときは補わない
    return _fill(
        record,
        venues.pop() if len(venues) == 1 else "",
        times.pop() if len(times) == 1 else None,
        deadlines.pop() if len(deadlines) == 1 else None,
    )


def _fill_from_stored(record: ScheduleRecord, stored: StoredSchedule | None) -> ScheduleRecord:
    if stored is None or not _is_same_date(stored.starts_at, record.starts_at):
        return record
    record = fill_format(record, stored.event_format)
    starts_at = stored.starts_at if _has_time(stored.starts_at) else None
    return _fill(record, stored.venue, starts_at, stored.entry_deadline)


def fill_format(record: ScheduleRecord, known: EventFormat) -> ScheduleRecord:
    """種目と参加の条件のうち、不明な項目だけを埋める。"""
    return record.model_copy(update=merge_formats(record.event_format, known).model_dump())


def _fill(
    record: ScheduleRecord, venue: str, starts_at: datetime | None, entry_deadline: date | None
) -> ScheduleRecord:
    """空欄の項目だけを埋める。"""
    update: dict[str, object] = {}
    if not record.venue and venue:
        update["venue"] = venue
    if not _has_time(record.starts_at) and starts_at is not None:
        update["starts_at"] = starts_at
    if record.entry_deadline is None and entry_deadline is not None:
        update["entry_deadline"] = entry_deadline
    return record.model_copy(update=update) if update else record
