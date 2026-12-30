import unittest

from jobs.schedule.sources import _extract_text

URL = "https://example.com/"


def _html(charset: str) -> str:
    return f'<html><head><meta http-equiv=Content-Type content="text/html; charset={charset}"></head><body><p>市長杯①</p></body></html>'


class SourceEncodingTest(unittest.TestCase):
    """収集元の文字コード判定のテスト。"""

    def test_reads_shift_jis_declared_in_meta(self) -> None:
        self.assertEqual("市長杯①", _extract_text(_html("shift_jis").encode("cp932"), "html", URL))

    def test_reads_charset_declared_in_header(self) -> None:
        raw = "<p>市長杯</p>".encode("euc_jp")
        self.assertEqual("市長杯", _extract_text(raw, "html", URL, "euc-jp"))

    def test_reads_iso_2022_jp(self) -> None:
        raw = "<p>市長杯</p>".encode("iso2022_jp")
        self.assertEqual("市長杯", _extract_text(raw, "html", URL, "iso-2022-jp"))

    def test_reads_utf8_without_declaration(self) -> None:
        self.assertEqual("市長杯", _extract_text("<p>市長杯</p>".encode(), "html", URL))

    def test_falls_back_when_declaration_is_wrong_or_unknown(self) -> None:
        for charset in ("shift_jis", "no-such-charset", "hex"):
            with self.subTest(charset=charset):
                self.assertEqual("市長杯①", _extract_text(_html(charset).encode(), "html", URL))

    def test_broken_byte_does_not_garble_the_rest(self) -> None:
        raw = _html("shift_jis").encode("cp932").replace(b"</p>", b"\xff</p>")
        self.assertIn("市長杯①", _extract_text(raw, "html", URL))

    def test_json_ignores_meta_in_values(self) -> None:
        text = '{"title": "市長杯 <meta charset=shift_jis>"}'
        self.assertEqual(text, _extract_text(text.encode(), "json", URL))
