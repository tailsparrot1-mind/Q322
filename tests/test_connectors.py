import unittest

from vkus.connectors import (
    ConnectorRegistry, ProfiRuConnector, SearchRequest, UnconfiguredConnector, VKCommunityConnector,
)


class FakeBrowser:
    def __init__(self, authenticated=True):
        self.authenticated = authenticated

    def verify_authenticated(self, timeout=8):
        return self.authenticated

    def search_community_comments(self, community_url, query, city, region,
                                  year, month, limit):
        return [{
            "text": "Ищу мастера по ремонту компьютера",
            "author_name": "Иван",
            "profile_url": "https://vk.ru/id1",
            "post_url": "https://vk.ru/wall-1_2",
            "date_text": "4 декабря 2026",
            "date_ts": 1796385600000,
            "city": city,
            "kind": "comments",
        }]


class ConnectorRegistryTests(unittest.TestCase):
    def test_only_vk_is_ready_when_only_vk_adapter_is_registered(self):
        registry = ConnectorRegistry({"VK": VKCommunityConnector(FakeBrowser())})
        statuses = {item.platform: item for item in registry.statuses()}
        self.assertTrue(statuses["VK"].ready)
        self.assertEqual(statuses["VK"].state, "ready")
        self.assertFalse(statuses["Telegram"].ready)
        self.assertEqual(statuses["Telegram"].state, "not_configured")
        self.assertEqual(registry.ready_platforms(), ["VK"])

    def test_vk_login_is_reported_as_needing_login(self):
        connector = VKCommunityConnector(FakeBrowser(authenticated=False))
        status = connector.status()
        self.assertFalse(status.ready)
        self.assertEqual(status.state, "needs_login")

    def test_vk_search_normalizes_real_community_comment_fields(self):
        connector = VKCommunityConnector(FakeBrowser())
        request = SearchRequest(
            query="ремонт компьютера",
            city="Оренбург",
            community_url="https://vk.ru/example",
        )
        hits = connector.search(request, mode="comments")
        self.assertEqual(len(hits), 1)
        hit = hits[0]
        self.assertEqual(hit.platform, "VK")
        self.assertEqual(hit.text, "Ищу мастера по ремонту компьютера")
        self.assertEqual(hit.author, "Иван")
        self.assertEqual(hit.profile_url, "https://vk.ru/id1")
        self.assertEqual(hit.source_url, "https://vk.ru/wall-1_2")
        self.assertEqual(hit.kind, "comments")
        self.assertEqual(hit.city, "Оренбург")

    def test_vk_search_requires_selected_community(self):
        connector = VKCommunityConnector(FakeBrowser())
        with self.assertRaisesRegex(ValueError, "выберите тематическое сообщество"):
            connector.search(SearchRequest(query="ремонт"))


    def test_avito_is_not_ready_until_profile_connector_exists(self):
        registry = ConnectorRegistry({"VK": VKCommunityConnector(FakeBrowser())})
        status = {item.platform: item for item in registry.statuses()}["Avito"]
        self.assertFalse(status.ready)
        self.assertEqual(status.state, "not_configured")
        with self.assertRaisesRegex(RuntimeError, "Avito"):
            registry.get("Avito").search(SearchRequest(query="ремонт"))

    def test_ok_is_not_ready_until_profile_connector_exists(self):
        registry = ConnectorRegistry({"VK": VKCommunityConnector(FakeBrowser())})
        status = {item.platform: item for item in registry.statuses()}["Одноклассники"]
        self.assertFalse(status.ready)
        self.assertEqual(status.state, "not_configured")
        with self.assertRaisesRegex(RuntimeError, "Одноклассники"):
            registry.get("Одноклассники").search(SearchRequest(query="ремонт"))

    def test_profi_is_not_marked_ready_without_verified_search_route(self):
        status = ProfiRuConnector().status()
        self.assertFalse(status.ready)
        self.assertEqual(status.state, "not_configured")

    def test_unconfigured_platform_cannot_claim_search_success(self):
        connector = UnconfiguredConnector("Avito")
        with self.assertRaisesRegex(RuntimeError, "Avito"):
            connector.search(SearchRequest(query="ремонт"))


if __name__ == "__main__":
    unittest.main()
