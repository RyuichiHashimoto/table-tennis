"""大会情報をHTML・PDF・JSONから取得する。"""

from __future__ import annotations

from datetime import datetime, timezone
from email.message import Message
from html.parser import HTMLParser
from io import BytesIO
from ipaddress import ip_address
import re
import socket
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pypdf import PdfReader

from jobs.schedule.ikeda import is_ikeda_page
from jobs.schedule.njsf import is_njsf_list
from jobs.schedule.p4match import is_p4match_list
from jobs.schedule.schemas import SourceDocument, SourceKind


DEFAULT_TIMEOUT_SEC = 30
DEFAULT_MAX_BYTES = 8 * 1024 * 1024
USER_AGENT = "TT-Analyzer-Schedule/1.0"
DOCUMENT_ACCEPT = "text/html, application/pdf, application/json"
XLSX_ACCEPT = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
# HTML の文字コードの宣言を探す範囲（先頭からのバイト数）
META_CHARSET_SCAN_BYTES = 4096
_META_CHARSET = re.compile(rb"<meta\b[^>]*?\bcharset\s*=\s*[\"']?\s*([A-Za-z0-9_.:-]+)", re.IGNORECASE)
# 機種依存文字（①・㈱ など）も読めるよう、Shift_JIS は上位互換の cp932 で読む
_SHIFT_JIS_NAMES = {"shift_jis", "shift-jis", "sjis", "x-sjis", "ms_kanji", "windows-31j"}


class SourceFetchError(RuntimeError):
    """収集元の取得または読み取りに失敗したことを表す。"""


class _SafeRedirectHandler(HTTPRedirectHandler):
    """リダイレクト先にも収集元URLと同じ安全性検査を適用する。"""

    def __init__(self, allowed_domains: list[str] | None) -> None:
        super().__init__()
        self.allowed_domains = allowed_domains

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        _validate_source_url(newurl, self.allowed_domains)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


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
            attr = dict(attrs)
            # i2unet は href を書かず、data-url の URL へ JavaScript で移動する
            href = attr.get("href") or attr.get("data-url")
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
    allowed_domains: list[str] | None = None,
) -> SourceDocument:
    """URLから文書を取得し、LLMが読めるテキストへ変換する。"""
    raw, headers = _download(source_url, DOCUMENT_ACCEPT, timeout_sec, max_bytes, allowed_domains)
    content_type = headers.get_content_type().lower()
    header_charset = headers.get_content_charset()

    kind = _detect_kind(source_url, content_type)
    try:
        text = _extract_text(raw, kind, source_url, header_charset)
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


def fetch_xlsx(
    source_url: str,
    *,
    timeout_sec: int = DEFAULT_TIMEOUT_SEC,
    max_bytes: int = DEFAULT_MAX_BYTES,
    allowed_domains: list[str] | None = None,
) -> bytes:
    """URLからExcelファイルを取得し、中身をそのまま返す。"""
    raw, _ = _download(source_url, XLSX_ACCEPT, timeout_sec, max_bytes, allowed_domains)
    return raw


def _download(
    source_url: str, accept: str, timeout_sec: int, max_bytes: int, allowed_domains: list[str] | None
) -> tuple[bytes, Message]:
    """安全性を検査しながら取得し、(中身, HTTPヘッダー) を返す。"""
    _validate_source_url(source_url, allowed_domains)
    request = Request(source_url, headers={"Accept": accept, "User-Agent": USER_AGENT})
    try:
        opener = build_opener(_SafeRedirectHandler(allowed_domains))
        with opener.open(request, timeout=timeout_sec) as response:  # noqa: S310 - 接続前とリダイレクト時に検査する
            _validate_source_url(response.geturl(), allowed_domains)
            headers = response.headers
            raw = response.read(max_bytes + 1)
    except Exception as exc:
        raise SourceFetchError(f"failed to fetch source: {exc}") from exc
    if len(raw) > max_bytes:
        raise SourceFetchError(f"source exceeds maximum size of {max_bytes} bytes")
    return raw, headers


def _validate_source_url(source_url: str, allowed_domains: list[str] | None = None) -> None:
    """外部公開されたHTTP(S) URLだけを収集対象として許可する。"""
    parsed_url = urlparse(source_url)
    hostname = parsed_url.hostname
    if parsed_url.scheme not in {"http", "https"} or not hostname:
        raise SourceFetchError("source URL must use http or https")
    if parsed_url.username or parsed_url.password:
        raise SourceFetchError("source URL must not include credentials")

    normalized_host = hostname.rstrip(".").lower()
    normalized_domains = [normalize_domain(domain) for domain in (allowed_domains or [])]
    if normalized_domains and not any(
        normalized_host == domain or normalized_host.endswith(f".{domain}")
        for domain in normalized_domains
    ):
        raise SourceFetchError(f"source domain is not allowed: {normalized_host}")

    try:
        port = parsed_url.port or (443 if parsed_url.scheme == "https" else 80)
        addresses = socket.getaddrinfo(normalized_host, port, type=socket.SOCK_STREAM)
    except (OSError, ValueError) as exc:
        raise SourceFetchError(f"failed to resolve source host: {exc}") from exc
    if not addresses:
        raise SourceFetchError("source host did not resolve to an address")
    for address in addresses:
        resolved_ip = ip_address(address[4][0])
        if not resolved_ip.is_global:
            raise SourceFetchError(f"source host resolves to a non-public address: {resolved_ip}")


def normalize_domain(domain: str) -> str:
    """許可ドメインをホスト名形式へ正規化する。"""
    value = domain.strip().lower().rstrip(".")
    if "://" in value:
        raise SourceFetchError("allowed domain must not include a URL scheme")
    if not value or "/" in value or ":" in value:
        raise SourceFetchError(f"invalid allowed domain: {domain}")
    return value


def _detect_kind(source_url: str, content_type: str) -> SourceKind:
    if is_p4match_list(source_url):
        return "p4match"
    if is_njsf_list(source_url):
        return "njsf"
    if is_ikeda_page(source_url):
        return "ikeda"
    path = urlparse(source_url).path.lower()
    if content_type == "application/pdf" or path.endswith(".pdf"):
        return "pdf"
    if content_type in {"application/json", "application/ld+json"} or path.endswith(".json"):
        return "json"
    return "html"


def _decode_text(raw: bytes, kind: SourceKind, header_charset: str | None = None) -> str:
    """UTF-8、HTTPヘッダー、HTMLのmetaの順に、誤りなく読める文字コードで読む。

    UTF-8 の本文は Shift_JIS などでも偶然読めて文字化けすることがあるが、逆はほぼ起きないので UTF-8 を先に試す。
    どれでも誤りが出る場合は、宣言された文字コードで読み、読めない文字だけを置き換える。
    """
    declared = [header_charset]
    if kind != "json":
        meta = _META_CHARSET.search(raw[:META_CHARSET_SCAN_BYTES])
        declared.append(meta.group(1).decode("ascii") if meta else None)
    declared_encodings = [encoding for name in declared if (encoding := _usable_encoding(name))]
    # ISO-2022-JP は ESC と ASCII だけで書かれ、UTF-8 としても読めてしまうので、宣言を先に試す
    if b"\x1b" in raw:
        candidates = [*declared_encodings, "utf-8"]
    else:
        candidates = ["utf-8", *declared_encodings]

    for encoding in candidates:
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode((declared_encodings or ["utf-8"])[0], errors="replace")


def _usable_encoding(name: str | None) -> str | None:
    """宣言された文字コード名を Python で使える名前にする。使えない名前なら None。"""
    if not name:
        return None
    normalized = name.strip().lower()
    if normalized in _SHIFT_JIS_NAMES:
        return "cp932"
    try:
        "".encode(normalized)
    except (LookupError, ValueError):
        return None
    return normalized


def _extract_text(raw: bytes, kind: SourceKind, source_url: str, header_charset: str | None = None) -> str:
    if kind == "pdf":
        reader = PdfReader(BytesIO(raw))
        return "\n\n".join(page.extract_text() or "" for page in reader.pages)

    decoded = _decode_text(raw, kind, header_charset)
    # JSON・P4match・新日本スポーツ連盟・池田市卓球協会は、LLM を使わずに変換するので元の文字列のまま渡す
    if kind in {"json", "p4match", "njsf", "ikeda"}:
        return decoded

    parser = _HtmlTextExtractor(source_url)
    parser.feed(decoded)
    return parser.text()
