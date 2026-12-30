from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import unquote_plus

from vkus.source_connectors import PublicSearchConnector, _clean


class FakeResponse(BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.close()


class PublicSearchConnectorTests(TestCase):
    def test_clean_normalizes_whitespace(self):
        self.assertEqual(_clean("  ремонт\n  компьютеров  "), "ремонт компьютеров")

    @patch("vkus.source_connectors.time.sleep", return_value=None)
    @patch("vkus.source_connectors.urlopen")
    def test_search_keeps_only_requested_source_domain(self, mock_open, _sleep):
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>Ремонт компьютеров в Оренбурге</title>
            <link>https://www.avito.ru/orenburg/uslugi/remont</link>
            <description>Мастер по ремонту ПК</description>
            <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          </item>
          <item><title>Unrelated result</title>
            <link>https://example.com/result</link>
            <description>Not Avito</description>
            <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          </item>
          <item><title>Spoofed host</title>
            <link>https://avito.ru.evil.example/ad/1</link>
            <description>Not an Avito page</description>
            <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          </item>
        </channel></rss>""".encode("utf-8")
        mock_open.return_value = FakeResponse(rss)
        result = PublicSearchConnector(pause=0).search(
            "Avito", "ремонт компьютеров", "Оренбург", "За всё время", 10,
            signals=["Потенциальные покупатели"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["items"]), 1)
        self.assertIn("avito.ru", result["items"][0]["url"])
        request_url = mock_open.call_args.args[0].full_url
        decoded_query = unquote_plus(request_url)
        self.assertIn('"ищу ремонт компьютеров"', decoded_query)
        self.assertIn('"где купить"', decoded_query)

    @patch("vkus.source_connectors.time.sleep", return_value=None)
    @patch("vkus.source_connectors.urlopen")
    def test_recent_period_excludes_undated_and_old_results(self, mock_open, _sleep):
        rss = b"""<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>Undated</title><link>https://avito.ru/undated</link>
            <description>No date</description></item>
          <item><title>Old</title><link>https://avito.ru/old</link>
            <description>Old listing</description>
            <pubDate>Mon, 01 Jan 2024 08:00:00 GMT</pubDate></item>
        </channel></rss>"""
        mock_open.return_value = FakeResponse(rss)
        result = PublicSearchConnector(pause=0).search(
            "Avito", "ремонт", "Оренбург", "За 7 дней", 10)
        self.assertEqual(result["status"], "empty")
        self.assertEqual(result["items"], [])

    @patch("vkus.source_connectors.time.sleep", return_value=None)
    @patch("vkus.source_connectors.urlopen")
    def test_forum_source_rejects_non_forum_pages(self, mock_open, _sleep):
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel>
          <item><title>Forum topic</title>
            <link>https://forum.example.org/topic/123</link>
            <description>Обсуждение</description>
            <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          </item>
          <item><title>Ordinary article</title>
            <link>https://example.org/article/123</link>
            <description>Не форум</description>
            <pubDate>Sun, 27 Dec 2026 08:00:00 GMT</pubDate>
          </item>
        </channel></rss>""".encode("utf-8")
        mock_open.return_value = FakeResponse(rss)
        result = PublicSearchConnector(pause=0).search(
            "Форумы", "ремонт компьютеров", "Оренбург", "За всё время", 10)
        self.assertEqual(len(result["items"]), 1)
        self.assertIn("/topic/", result["items"][0]["url"])


if __name__ == "__main__":
    import unittest
    unittest.main()
