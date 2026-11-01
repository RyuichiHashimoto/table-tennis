"""大会情報をHTML・PDF・JSONから取得する。"""

from __future__ import annotations

from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
import re
from urllib.parse import urljoin, urlparse
from urllib.request import Request, urlopen

from pypdf import PdfReader

from jobs.schedule.schemas import SourceDocument, SourceKind


DEFAULT_TIMEOUT_SEC = 30
DEFAULT_MAX_BYTES = 8 * 1024 * 1024
USER_AGENT = "TT-Analyzer-Schedule/1.0"


class SourceFetchError(RuntimeError):
    """収集元の取得または読み取りに失敗したことを表す。"""


class _HtmlTextExtractor(HTMLParser):
    """LLMへ渡す本文とリンクをHTMLから抽出する。"""

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.parts: list[str] = []
        self.ignored_depth = 0
        self.current_link: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript", "svg"}:
            self.ignored_depth += 1
            return
        if self.ignored_depth:
            return
        if tag == "a":
            href = dict(attrs).get("href")
            if href:
                self.current_link = urljoin(self.base_url, href)
        if tag in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript", "svg"} and self.ignored_depth:
            self.ignored_depth -= 1
            return
        if self.ignored_depth:
            return
        if tag == "a" and self.current_link:
            self.parts.append(f" ({self.current_link})")
            self.current_link = None

    def handle_data(self, data: str) -> None:
        if not self.ignored_depth:
            self.parts.append(data)

    def text(self) -> str:
        lines = (re.sub(r"[ \t]+", " ", line).strip() for line in "".join(self.parts).splitlines())
        return "\n".join(line for line in lines if line)


def fetch_source(
    source_url: str,
    *,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> SourceDocument:
    """URLから文書を取得し、LLMが読めるテキストへ変換する。"""
    parsed_url = urlparse(source_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.netloc:
        raise SourceFetchError("source URL must use http or https")

    request = Request(
        source_url,
        headers={"Accept": "text/html, application/pdf, application/json", "User-Agent": USER_AGENT},
    )
    try:
        with urlopen(request, timeout=timeout_sec) as response:  # noqa: S310 - 管理者設定のURLのみを使用する
            content_type = response.headers.get_content_type().lower()
            raw = response.read(max_bytes + 1)
    except Exception as exc:
        raise SourceFetchError(f"failed to fetch source: {exc}") from exc

    if len(raw) > max_bytes:
        raise SourceFetchError(f"source exceeds maximum size of {max_bytes} bytes")

    kind = _detect_kind(source_url, content_type)
    try:
        text = _extract_text(raw, kind, source_url)
    except Exception as exc:
        raise SourceFetchError(f"failed to read {kind} source: {exc}") from exc
    if not text.strip():
        raise SourceFetchError("source did not contain readable text")

    return SourceDocument(
        source_url=source_url,
        content_type=content_type,
        kind=kind,
        text=text,
        fetched_at=datetime.now(timezone.utc),
    )


def _detect_kind(source_url: str, content_type: str) -> SourceKind:
    path = urlparse(source_url).path.lower()
    if content_type == "application/pdf" or path.endswith(".pdf"):
        return "pdf"
    if content_type in {"application/json", "application/ld+json"} or path.endswith(".json"):
        return "json"
    return "html"


def _extract_text(raw: bytes, kind: SourceKind, source_url: str) -> str:
    if kind == "pdf":
        reader = PdfReader(BytesIO(raw))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)

    decoded = raw.decode("utf-8", errors="replace")
    if kind == "json":
        return decoded

    parser = _HtmlTextExtractor(source_url)
    parser.feed(decoded)
    return parser.text()
