"""大会情報の取得・抽出・検証・保存を統括する。"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import os
import sys
from typing import cast
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

from jobs.schedule.approved_sources import (
    ApprovedSourcesError,
    approved_domains,
    approved_urls,
    load_approved_sources,
    sources_locked,
)
from jobs.schedule.crawler import parse_json_schedule
from jobs.schedule.details import fill_from_details
from jobs.schedule.discoverer import discover_sources
from jobs.schedule.event_format import format_of_event
from jobs.schedule.extractor import (
    DETAIL_INSTRUCTIONS,
    EXTRACTION_INSTRUCTIONS,
    extract_schedule,
    extractor_version,
)
from jobs.schedule.ikeda import IKEDA_CITY, IKEDA_HOSTS, IKEDA_PREFECTURE, collect_ikeda_schedule
from jobs.schedule.matching import find_stored_non_tournaments, reuse_stored_ids
from jobs.schedule.njsf import collect_njsf_events
from jobs.schedule.p4match import fill_p4match_formats, parse_p4match_list
from jobs.schedule.places import update_venue_places
from jobs.schedule.prefectures import prefecture_in
from jobs.schedule.robots import RobotsChecker
from jobs.schedule.schemas import (
    ExtractedEvent,
    ImportMode,
    JobSummary,
    ListedEvent,
    PendingVenue,
    PlaceLookupSummary,
    ScheduleRecord,
    SourceDocument,
    SourceImportResult,
    SourcePageCache,
    VenueLocation,
    VenueLookupSummary,
)
from jobs.schedule.sources import fetch_source, fetch_xlsx
from jobs.schedule.store import (
    hide_schedules,
    load_enabled_source_urls,
    load_source_page_cache,
    load_stored_schedules,
    record_source_result,
    save_schedule_records,
    save_source_page_cache,
    save_venue,
    schedule_job_lock,
)
from jobs.schedule.venues import lookup_pending_venues


DEFAULT_MIN_CONFIDENCE = 0.65
DEFAULT_PAST_GRACE_DAYS = 1
DEFAULT_FUTURE_HORIZON_DAYS = 550
DEFAULT_IMPORT_MODE: ImportMode = "url"


class ScheduleImportBusyError(RuntimeError):
    """別の収集が実行中のため、始められない。"""


def configured_import_mode(raw_value: str | None = None) -> ImportMode:
    """実行モードを環境変数から読み取る。"""
    value = (raw_value if raw_value is not None else os.getenv("SCHEDULE_IMPORT_MODE", "")).strip().lower()
    if not value:
        return DEFAULT_IMPORT_MODE
    if value not in {"url", "agent"}:
        raise ValueError("SCHEDULE_IMPORT_MODE must be url or agent")
    return cast(ImportMode, value)


def configured_allowed_domains(raw_value: str | None = None) -> list[str]:
    """カンマまたは改行区切りの許可ドメインを読み取る。"""
    raw = raw_value if raw_value is not None else os.getenv("SCHEDULE_ALLOWED_DOMAINS", "")
    normalized = raw.replace("\n", ",")
    return list(dict.fromkeys(value.strip() for value in normalized.split(",") if value.strip()))


def run_schedule_import(
    source_urls: list[str] | None = None,
    *,
    mode: ImportMode | None = None,
    prompt: str | None = None,
    allowed_domains: list[str] | None = None,
) -> JobSummary:
    """URL指定またはエージェント方式で収集元を決めて処理する。"""
    started_at = datetime.now(timezone.utc)
    selected_mode = mode or configured_import_mode()
    if selected_mode not in {"url", "agent"}:
        raise ValueError("mode must be url or agent")
    domains = allowed_domains if allowed_domains is not None else configured_allowed_domains()

    source_domains = domains if selected_mode == "agent" else None
    if sources_locked():
        # 公開用。DB を書き換えられても別のサイトへアクセスしないよう、イメージ内の一覧だけを使う
        if selected_mode == "agent":
            raise ApprovedSourcesError("agent mode cannot be used while schedule sources are locked")
        approved = load_approved_sources()
        urls = approved_urls(source_urls, approved)
        source_domains = approved_domains(approved)
    elif selected_mode == "url":
        # URL を渡されなければ、設定画面で登録した有効な参照サイトを使う
        urls = source_urls if source_urls is not None else load_enabled_source_urls()
        if not urls:
            raise ValueError("no enabled schedule sources (register them on the settings page)")
    else:
        if source_urls:
            raise ValueError("source_urls cannot be used in agent mode")
        search_prompt = prompt if prompt is not None else os.getenv("SCHEDULE_SEARCH_PROMPT", "")
        if not search_prompt.strip():
            raise ValueError("SCHEDULE_SEARCH_PROMPT is not configured")
        urls = []

    with schedule_job_lock() as acquired:
        if not acquired:
            raise ScheduleImportBusyError("another schedule import is already running")
        if selected_mode == "agent":
            urls = [source.url for source in discover_sources(search_prompt, allowed_domains=domains)]
            if not urls:
                raise RuntimeError("agent mode did not discover any verifiable source URLs")
        # robots.txt はサイトごとに 1 回の実行で 1 度だけ取得する
        robots = RobotsChecker(allowed_domains=source_domains)
        results = []
        for url in urls:
            result = _import_source(url, allowed_domains=source_domains, robots=robots)
            _record_result(result)
            results.append(result)
        venues = _lookup_venues(urls)
        # 市区町村を使って検索するので、所在地を調べたあとに行う
        places = _update_places()

    return JobSummary(
        started_at=started_at, finished_at=datetime.now(timezone.utc), results=results, venues=venues, places=places
    )


def _import_source(
    source_url: str,
    *,
    allowed_domains: list[str] | None = None,
    robots: RobotsChecker | None = None,
) -> SourceImportResult:
    try:
        checker = robots or RobotsChecker(allowed_domains=allowed_domains)

        def fetch_allowed(url: str) -> SourceDocument:
            checker.ensure_allowed(url)
            return fetch_source(url, allowed_domains=allowed_domains)

        def read_detail(url: str) -> tuple[list[ExtractedEvent], SourcePageCache]:
            checker.ensure_allowed(url)
            # リダイレクトで別のサイトへ移ることも防ぐ
            detail = fetch_source(url, allowed_domains=[urlparse(source_url).hostname or ""])
            if detail.kind != "pdf" and detail.content_type not in {"text/html", "application/xhtml+xml"}:
                raise ValueError(f"unsupported detail content type: {detail.content_type}")
            detail_events, detail_cache, _ = _extract_with_cache(detail, DETAIL_INSTRUCTIONS)
            return detail_events, detail_cache

        def read_ikeda_file(url: str) -> bytes:
            checker.ensure_allowed(url)
            return fetch_xlsx(url, allowed_domains=sorted(IKEDA_HOSTS))

        document = fetch_allowed(source_url)
        detail_errors: list[str] = []
        detail_caches: list[SourcePageCache] = []
        cache: SourcePageCache | None = None
        known_venues: dict[str, str] = {}
        llm_skipped = False
        if document.kind == "json":
            events = parse_json_schedule(document)
        elif document.kind == "p4match":
            events = parse_p4match_list(document)
        elif document.kind == "njsf":
            events, detail_errors = collect_njsf_events(document, lambda url: fetch_allowed(url).text)
        elif document.kind == "ikeda":
            ikeda = collect_ikeda_schedule(document, read_ikeda_file)
            events, known_venues, detail_errors = ikeda.events, ikeda.venues, ikeda.errors
        else:
            events, cache, llm_skipped = _extract_with_cache(document)
        records, skipped = _normalize_events(document, events)
        # LLM は読むたびに書き方が変わるので、登録済みの同じ大会があれば上書きする
        non_tournament_ids: list[str] = []
        if cache is not None and events:
            stored = load_stored_schedules(source_url)
            records = reuse_stored_ids(records, stored)
            listed_ids = {record.external_id for record in records}
            records, detail_caches, detail_errors = fill_from_details(
                source_url, records, stored, read_detail, load_source_page_cache
            )
            # リンク先の要項で、参加者が限られると分かった大会
            restricted_ids = listed_ids - {record.external_id for record in records}
            skipped += len(restricted_ids)
            non_tournament_ids = find_stored_non_tournaments(events, stored)
            non_tournament_ids += [item.external_id for item in stored if item.external_id in restricted_ids]
        if document.kind == "p4match" and any(record.lacks_format for record in records):
            records, detail_errors = fill_p4match_formats(
                records, load_stored_schedules(source_url), lambda url: fetch_allowed(url).text
            )
        records = [_with_prefecture(record) for record in records]
        imported = save_schedule_records(source_url, records) if records else 0
        _save_ikeda_venues(source_url, records, known_venues)
        # 以前に大会として登録した講習会や、参加者が限られる大会を、日程画面に出さないようにする
        if non_tournament_ids:
            hide_schedules(source_url, non_tournament_ids)
        # 大会の保存に成功してから記録する。途中で失敗した回は、次の回で抽出し直す
        if cache is not None:
            for page_cache in (cache, *detail_caches):
                save_source_page_cache(page_cache)
        return SourceImportResult(
            source_url=source_url,
            found=len(events),
            imported=imported,
            skipped=skipped,
            llm_skipped=llm_skipped,
            # 読めた大会は保存したうえで、読めなかった詳細ページをエラーとして残す
            error="; ".join(detail_errors) or None,
        )
    except Exception as exc:
        return SourceImportResult(source_url=source_url, error=str(exc))


def _save_ikeda_venues(source_url: str, records: list[ScheduleRecord], venues: dict[str, str]) -> None:
    """Excel の住所で池田市と分かる会場を記録し、あとの Web 検索（有料）の対象から外す。"""
    by_venue = {record.venue: record for record in records if record.venue in venues}
    for name, record in by_venue.items():
        evidence_url = venues[name]
        save_venue(
            PendingVenue(
                provider_url=source_url,
                venue=name,
                known_prefecture=record.prefecture,
                title=record.title,
                source_url=record.source_url,
            ),
            VenueLocation(prefecture=IKEDA_PREFECTURE, city=IKEDA_CITY, evidence_url=evidence_url),
            datetime.now(timezone.utc),
        )


def _lookup_venues(source_urls: list[str]) -> VenueLookupSummary:
    """会場の所在地を調べる。失敗しても、保存済みの日程はそのまま使う。"""
    try:
        summary = lookup_pending_venues(source_urls)
    except Exception as exc:  # noqa: BLE001 - 所在地が分からなくても日程は表示できる
        summary = VenueLookupSummary(errors=[str(exc)])
    for error in summary.errors:
        print(f"failed to look up venue location: {error}", file=sys.stderr)
    return summary


def _update_places() -> PlaceLookupSummary:
    """会場の緯度経度を調べる。失敗しても、保存済みの日程はそのまま使う。"""
    try:
        summary = update_venue_places()
    except Exception as exc:  # noqa: BLE001 - 位置が分からなくても日程は表示できる
        summary = PlaceLookupSummary(errors=[str(exc)])
    for error in summary.errors:
        print(f"failed to update venue place: {error}", file=sys.stderr)
    return summary


def _record_result(result: SourceImportResult) -> None:
    """参照サイトに結果を記録する。記録に失敗しても収集は続ける。"""
    try:
        record_source_result(result, datetime.now(timezone.utc))
    except Exception as exc:  # noqa: BLE001 - 記録の失敗で収集を止めない
        print(f"failed to record schedule source result for {result.source_url}: {exc}", file=sys.stderr)


def _extract_with_cache(
    document: SourceDocument, instructions: str = EXTRACTION_INSTRUCTIONS
) -> tuple[list[ExtractedEvent], SourcePageCache, bool]:
    """本文と抽出の版が前回と同じなら保存済みの抽出結果を使い、違えば LLM で抽出する。

    戻り値は (大会の一覧, 記録する内容, LLM を省いたか)。
    """
    content_hash = hash_document_text(document.text)
    version = extractor_version(instructions=instructions)
    previous = load_source_page_cache(document.source_url)
    if previous is not None and previous.matches(content_hash, version):
        events = previous.extracted_events
        extracted_at = previous.last_extracted_at
        llm_skipped = True
    else:
        events = extract_schedule(document, instructions=instructions)
        extracted_at = document.fetched_at
        llm_skipped = False
    cache = SourcePageCache(
        url=document.source_url,
        content_hash=content_hash,
        extractor_version=version,
        extracted_events=events,
        last_fetched_at=document.fetched_at,
        last_extracted_at=extracted_at,
    )
    return events, cache, llm_skipped


def hash_document_text(text: str) -> str:
    """取り出した本文のハッシュを返す。HTML の書き方だけの変化では値が変わらない。"""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _normalize_events(
    document: SourceDocument,
    events: list[ExtractedEvent],
    *,
    now: datetime | None = None,
) -> tuple[list[ScheduleRecord], int]:
    current = now or datetime.now(timezone.utc)
    earliest = current - timedelta(days=DEFAULT_PAST_GRACE_DAYS)
    latest = current + timedelta(days=DEFAULT_FUTURE_HORIZON_DAYS)
    records_by_id: dict[str, ScheduleRecord] = {}
    skipped = 0

    for event in events:
        # 講習会・練習会などの大会以外と、参加者が市内在住者などに限られる大会は日程に載せない
        if event.kind != "tournament":
            skipped += 1
            continue
        if event.status != "scheduled" or event.starts_at < earliest or event.starts_at > latest:
            skipped += 1
            continue
        if event.confidence is not None and event.confidence < DEFAULT_MIN_CONFIDENCE:
            skipped += 1
            continue

        detail_url = _trusted_detail_url(document, event.detail_url)
        external_id = event.external_id or _stable_external_id(event, detail_url)
        records_by_id[external_id] = ScheduleRecord(
            external_id=external_id,
            title=event.title.strip(),
            starts_at=event.starts_at,
            entry_deadline=_plausible_deadline(event),
            venue=event.venue.strip(),
            competition=event.competition.strip(),
            source_url=detail_url,
            prefecture=event.prefecture if isinstance(event, ListedEvent) else "",
            **format_of_event(event).model_dump(),
        )
    return list(records_by_id.values()), skipped


def _with_prefecture(record: ScheduleRecord) -> ScheduleRecord:
    """収集元の一覧に都道府県が無ければ、会場の書き方から読み取る。"""
    if record.prefecture:
        return record
    return record.model_copy(update={"prefecture": prefecture_in(record.venue)})


def _plausible_deadline(event: ExtractedEvent) -> date | None:
    """開催開始日より後の締切日は読み違いとみなし、不明として扱う。"""
    if event.entry_deadline is None:
        return None
    start_date = event.starts_at.astimezone(ZoneInfo("Asia/Tokyo")).date()
    return event.entry_deadline if event.entry_deadline <= start_date else None


def _trusted_detail_url(document: SourceDocument, detail_url: str | None) -> str:
    if not detail_url:
        return document.source_url
    resolved = urljoin(document.source_url, detail_url)
    parsed = urlparse(resolved)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return document.source_url
    if resolved != document.source_url and detail_url not in document.text and resolved not in document.text:
        return document.source_url
    return resolved


def _stable_external_id(event: ExtractedEvent, detail_url: str) -> str:
    identity = "|".join((detail_url, event.title.strip(), event.starts_at.date().isoformat(), event.venue.strip()))
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
