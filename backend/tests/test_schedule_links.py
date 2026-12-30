import unittest

from jobs.schedule.sources import _extract_text


URL = "https://i2unet.com/event/osaka?hl=ja"
DETAIL_URL = "https://i2unet.com/event/detail/815076b29e53dc3dd5?hl=ja"


def _text(html: str) -> str:
    return _extract_text(html.encode(), "html", URL)


class LinkExtractionTest(unittest.TestCase):
    def test_reads_data_url_when_href_is_missing(self) -> None:
        self.assertEqual(f"市長杯 ({DETAIL_URL})", _text(f'<a data-url="{DETAIL_URL}" class="card__item">市長杯</a>'))

    def test_resolves_relative_data_url(self) -> None:
        self.assertEqual(
            "市長杯 (https://i2unet.com/event/detail/1)", _text('<a data-url="/event/detail/1">市長杯</a>')
        )

    def test_prefers_href_over_data_url(self) -> None:
        self.assertEqual(
            "市長杯 (https://i2unet.com/event/detail/1)",
            _text('<a href="/event/detail/1" data-url="/share/1">市長杯</a>'),
        )

    def test_ignores_link_without_url(self) -> None:
        self.assertEqual("市長杯", _text("<a>市長杯</a>"))


if __name__ == "__main__":
    unittest.main()
