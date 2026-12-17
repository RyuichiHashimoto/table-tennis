"""収集元サイトの robots.txt を確認する。"""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from urllib.error import HTTPError
from urllib.parse import urlparse
from urllib.request import Request, build_opener
from urllib.robotparser import RobotFileParser

from jobs.schedule.sources import (
    DEFAULT_TIMEOUT_SEC,
    USER_AGENT,
    SourceFetchError,
    _SafeRedirectHandler,
    _validate_source_url,
)


# robots.txt として読む最大サイズ（Google の上限 500KiB に合わせる）
MAX_ROBOTS_BYTES = 500 * 1024
# 認証が必要なときは、サイト全体の取得が禁止されているとみなす（urllib.robotparser と同じ扱い）
DISALLOW_ALL_STATUSES = {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}

# robots.txt の URL を受け取り、(HTTP ステータス, 本文) を返す関数
RobotsFetcher = Callable[[str], tuple[int, str]]


class RobotsDisallowedError(SourceFetchError):
    """robots.txt で取得が禁止されていることを表す。"""


class RobotsChecker:
    """サイトごとの robots.txt を 1 回の実行の中で 1 度だけ取得し、取得の可否を判定する。"""

    def __init__(
        self,
        *,
        allowed_domains: list[str] | None = None,
        timeout_sec: int = DEFAULT_TIMEOUT_SEC,
        fetcher: RobotsFetcher | None = None,
    ) -> None:
        self._fetcher = fetcher or (lambda url: fetch_robots_txt(url, allowed_domains, timeout_sec))
        self._parsers: dict[str, RobotFileParser] = {}
        self._errors: dict[str, SourceFetchError] = {}

    def ensure_allowed(self, url: str) -> None:
        """取得が許可されていなければ例外を出す。robots.txt を確認できないときも取得しない。"""
        parser = self._parser_for(robots_url_for(url))
        if not parser.can_fetch(USER_AGENT, url):
            raise RobotsDisallowedError(f"robots.txt disallows fetching: {url}")

    def _parser_for(self, robots_url: str) -> RobotFileParser:
        if robots_url in self._errors:
            raise self._errors[robots_url]
        if robots_url not in self._parsers:
            try:
                status, body = self._fetcher(robots_url)
                self._parsers[robots_url] = build_robots_parser(robots_url, status, body)
            except SourceFetchError as exc:
                self._errors[robots_url] = exc
                raise
        return self._parsers[robots_url]


def robots_url_for(url: str) -> str:
    """URL と同じサイト（スキーム・ホスト・ポート）の robots.txt の URL を返す。"""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise SourceFetchError("source URL must use http or https")
    return f"{parsed.scheme}://{parsed.netloc}/robots.txt"


def build_robots_parser(robots_url: str, status: int, body: str) -> RobotFileParser:
    """HTTP ステータスと本文から判定器を作る。

    - 200: 本文の規則に従う
    - 401・403: すべて禁止
    - それ以外の 4xx（404 など）: robots.txt が無いとみなし、すべて許可
    - 5xx など: 確認できないため例外を出す（その収集元は取得しない）
    """
    parser = RobotFileParser(robots_url)
    if status == HTTPStatus.OK:
        parser.parse(body.splitlines())
    elif status in DISALLOW_ALL_STATUSES:
        parser.disallow_all = True
    elif HTTPStatus.BAD_REQUEST <= status < HTTPStatus.INTERNAL_SERVER_ERROR:
        parser.allow_all = True
    else:
        raise SourceFetchError(f"failed to check robots.txt: HTTP {status} ({robots_url})")
    return parser


def fetch_robots_txt(
    robots_url: str,
    allowed_domains: list[str] | None = None,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
) -> tuple[int, str]:
    """robots.txt を取得し、(HTTP ステータス, 本文) を返す。通信に失敗したら例外を出す。"""
    _validate_source_url(robots_url, allowed_domains)
    request = Request(robots_url, headers={"Accept": "text/plain", "User-Agent": USER_AGENT})
    opener = build_opener(_SafeRedirectHandler(allowed_domains))
    try:
        with opener.open(request, timeout=timeout_sec) as response:  # noqa: S310 - 接続前とリダイレクト時に検査する
            raw = response.read(MAX_ROBOTS_BYTES)
            return response.status, raw.decode("utf-8", errors="replace")
    except HTTPError as exc:
        return exc.code, ""
    except SourceFetchError:
        raise
    except Exception as exc:
        raise SourceFetchError(f"failed to fetch robots.txt: {exc} ({robots_url})") from exc
