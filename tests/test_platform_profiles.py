import unittest
from urllib.parse import parse_qs, urlparse

from vkus.platform_profiles import (
    PLATFORMS,
    PlatformProfile,
    avito_search_url,
    classify_demand_signal,
    classify_avito_account,
    avito_public_search_allowed,
    diagnose_avito_access,
)


class PlatformProfileTests(unittest.TestCase):
    def test_profiles_are_isolated_from_each_other(self):
        profiles = [PlatformProfile(name) for name in PLATFORMS]
        self.assertEqual(len({profile.profile_dir for profile in profiles}), len(profiles))
        self.assertEqual(len({profile.config["slug"] for profile in profiles}), len(profiles))
        self.assertTrue(all(".vkus" in str(profile.profile_dir) for profile in profiles))

    def test_avito_search_uses_native_site_and_city(self):
        parsed = urlparse(avito_search_url("ищу мастера", "Оренбург"))
        self.assertEqual(parsed.netloc, "www.avito.ru")
        self.assertEqual(parsed.path, "/orenburg")
        self.assertEqual(parse_qs(parsed.query)["q"], ["ищу мастера"])

    def test_unknown_city_uses_all_russia(self):
        parsed = urlparse(avito_search_url("ремонт", "Неизвестный город"))
        self.assertEqual(parsed.path, "/rossiya")

    def test_demand_classification_is_only_a_lexical_hint(self):
        self.assertEqual(classify_demand_signal("Ищу мастера по ремонту"), "possible_demand")
        self.assertEqual(classify_demand_signal("Предлагаю услуги ремонта"), "likely_offer")
        self.assertEqual(classify_demand_signal("Ремонт квартир качественно"), "manual_review")

    def test_ip_restriction_is_not_misreported_as_login_problem(self):
        self.assertEqual(
            diagnose_avito_access("Доступ ограничен: проблема с IP", ""),
            "ip_restriction",
        )

    def test_security_check_is_distinct_from_ip_restriction(self):
        self.assertEqual(
            diagnose_avito_access("Проверка безопасности", ""),
            "security_check",
        )

    def test_normal_search_page_has_no_access_error(self):
        self.assertIsNone(diagnose_avito_access("Ремонт в Оренбурге", "Результаты поиска"))

    def test_avito_account_requires_positive_login_marker(self):
        self.assertEqual(classify_avito_account(True, False), "connected")
        self.assertEqual(classify_avito_account(False, True), "login_required")
        self.assertEqual(classify_avito_account(False, False), "unknown")

    def test_avito_account_block_takes_precedence(self):
        self.assertEqual(
            classify_avito_account(True, False, "ip_restriction"),
            "blocked",
        )

    def test_public_search_does_not_require_login(self):
        self.assertTrue(avito_public_search_allowed(None))
        self.assertTrue(avito_public_search_allowed(""))
        self.assertFalse(avito_public_search_allowed("ip_restriction"))
        self.assertFalse(avito_public_search_allowed("security_check"))

    def test_non_avito_cannot_run_avito_search(self):
        with self.assertRaises(ValueError):
            PlatformProfile("Профи.ру").search_avito("ремонт")


if __name__ == "__main__":
    unittest.main()
