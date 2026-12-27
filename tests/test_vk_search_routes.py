import unittest
from urllib.parse import unquote_plus

from vkus.browser import BrowserManager


class VkSearchRouteTests(unittest.TestCase):
    def test_unified_search_uses_one_posts_and_one_comments_route(self):
        routes = BrowserManager._build_vk_search_routes("ремонт Орск", "all")
        self.assertEqual([mode for mode, _ in routes], ["posts", "comments"])
        self.assertTrue(all("/search/statuses?" in url for _, url in routes))
        self.assertTrue(all("/feed" not in url for _, url in routes))
        self.assertIn("ремонт Орск", unquote_plus(routes[0][1].split("c%5Bq%5D=", 1)[1].split("&q=", 1)[0]))
        self.assertIn("type%3Areply", routes[1][1])
        self.assertIn("type%3Areply", routes[1][1].split("&q=", 1)[0])

    def test_comments_route_encodes_reply_operator_in_both_query_fields(self):
        routes = BrowserManager._build_vk_search_routes("цветы", "comments")
        self.assertEqual(len(routes), 1)
        mode, url = routes[0]
        self.assertEqual(mode, "comments")
        self.assertEqual(url.count("type%3Areply"), 2)
        self.assertIn("цветы type:reply", unquote_plus(url.split("c%5Bq%5D=", 1)[1].split("&q=", 1)[0]))

    def test_posts_route_does_not_add_reply_operator(self):
        routes = BrowserManager._build_vk_search_routes("компьютерный мастер", "posts")
        self.assertEqual(len(routes), 1)
        self.assertEqual(routes[0][0], "posts")
        self.assertNotIn("type%3Areply", routes[0][1])


if __name__ == "__main__":
    unittest.main()
