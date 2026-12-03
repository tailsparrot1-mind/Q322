import unittest
from datetime import datetime
from unittest.mock import patch

from vkus.browser import BrowserManager


class FakeLogger:
    def info(self, *_args, **_kwargs):
        pass

    def warning(self, *_args, **_kwargs):
        pass


class FakeDriver:
    def __init__(self, rows):
        self.rows = rows

    def execute_script(self, script, *_args):
        if "querySelectorAll" in script:
            return self.rows
        return None


class CommunityPostSearchTests(unittest.TestCase):
    def make_browser(self, rows):
        browser = object.__new__(BrowserManager)
        browser.logger = FakeLogger()
        browser.navigate = lambda *_args, **_kwargs: None
        browser.get = lambda: FakeDriver(rows)
        browser.verify_authenticated = lambda **_kwargs: True
        browser.ensure_authenticated = lambda **_kwargs: True
        browser.has_vk_session_cookie = lambda: True
        browser._looks_like_login = lambda _driver: False
        return browser

    def test_search_returns_matching_posts_from_selected_community(self):
        rows = [
            {
                "text": "Ищу мастера для ремонта ноутбука, желательно сегодня",
                "post_url": "https://vk.ru/wall-123_10",
                "url": "https://vk.ru/wall-123_10",
                "profile_url": "https://vk.ru/id55",
                "author_name": "Иван",
                "date_ts": datetime(2026, 11, 20).timestamp() * 1000,
                "date_text": "20.11.2026",
                "kind": "posts",
            },
            {
                "text": "Продам старый велосипед",
                "post_url": "https://vk.ru/wall-123_11",
                "url": "https://vk.ru/wall-123_11",
                "profile_url": "https://vk.ru/id56",
                "author_name": "Пётр",
                "date_ts": datetime(2026, 11, 19).timestamp() * 1000,
                "date_text": "19.11.2026",
                "kind": "posts",
            },
        ]
        browser = self.make_browser(rows)
        with patch("vkus.browser.time.sleep", return_value=None):
            found = browser.search_community_posts(
                "https://vk.ru/club123", "ремонта ноутбука", city="Оренбург"
            )
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["author_name"], "Иван")
        self.assertEqual(found[0]["city"], "Оренбург")
        self.assertEqual(found[0]["kind"], "posts")

    def test_explicit_year_filter_can_find_historical_posts(self):
        rows = [{
            "text": "Ищу компьютерного мастера",
            "post_url": "https://vk.ru/wall-123_20",
            "url": "https://vk.ru/wall-123_20",
            "profile_url": "https://vk.ru/id57",
            "author_name": "Мария",
            "date_ts": datetime(2024, 5, 20).timestamp() * 1000,
            "date_text": "20.05.2024",
            "kind": "posts",
        }]
        browser = self.make_browser(rows)
        with patch("vkus.browser.time.sleep", return_value=None):
            found = browser.search_community_posts(
                "https://vk.ru/club123", "компьютерного мастера", year="2024"
            )
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["author_name"], "Мария")

    def test_no_matching_posts_returns_clear_error(self):
        browser = self.make_browser([{
            "text": "Продам велосипед",
            "post_url": "https://vk.ru/wall-123_30",
            "url": "https://vk.ru/wall-123_30",
            "profile_url": "",
            "author_name": "",
            "date_ts": datetime(2026, 11, 20).timestamp() * 1000,
            "date_text": "20.11.2026",
            "kind": "posts",
        }])
        with patch("vkus.browser.time.sleep", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "публикации по заданным словам не найдены"):
                browser.search_community_posts(
                    "https://vk.ru/club123", "ищу электрика"
                )


if __name__ == "__main__":
    unittest.main()
