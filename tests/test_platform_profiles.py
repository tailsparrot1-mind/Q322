import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from vkus.platform_profiles import (
    PLATFORMS,
    PlatformProfile,
    avito_search_url,
    classify_demand_signal,
)


class PlatformProfileTests(unittest.TestCase):
    def test_each_platform_has_an_independent_profile_and_port(self):
        profiles = [PlatformProfile(name) for name in PLATFORMS]
        self.assertEqual(len({profile.profile_dir for profile in profiles}), len(profiles))
        self.assertEqual(len({profile.port for profile in profiles}), len(profiles))
        self.assertTrue(all(".vkus" in str(profile.profile_dir) for profile in profiles))

    def test_avito_search_is_native_and_city_scoped(self):
        url = avito_search_url("ищу мастера", "Оренбург")
        parsed = urlparse(url)
        self.assertEqual(parsed.netloc, "www.avito.ru")
        self.assertEqual(parsed.path, "/orenburg")
        self.assertEqual(parse_qs(parsed.query)["q"], ["ищу мастера"])

    def test_unknown_city_falls_back_to_avito_russia(self):
        parsed = urlparse(avito_search_url("ремонт", "Неизвестный город"))
        self.assertEqual(parsed.path, "/rossiya")

    def test_demand_signal_is_only_a_lexical_hint(self):
        self.assertEqual(classify_demand_signal("Ищу мастера по ремонту"), "possible_demand")
        self.assertEqual(classify_demand_signal("Предлагаю услуги ремонта"), "likely_offer")
        self.assertEqual(classify_demand_signal("Ремонт квартир качественно"), "manual_review")


if __name__ == "__main__":
    unittest.main()
