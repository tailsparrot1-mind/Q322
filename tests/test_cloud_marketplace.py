import unittest
from unittest.mock import patch

from vkus.cloud_marketplace import CloudMarketplaceError, SupabaseMarketplaceClient


class CloudMarketplaceClientTests(unittest.TestCase):
    def setUp(self):
        self.client = SupabaseMarketplaceClient(
            url="https://example.supabase.co", publishable_key="sb_publishable_test"
        )

    def test_auth_session_is_created(self):
        response = {"access_token": "access", "refresh_token": "refresh",
                    "user": {"id": "user-1", "email": "person@example.com"}}
        with patch.object(self.client, "_request", return_value=response) as request:
            self.client.sign_in("person@example.com", "long-password")
        self.assertTrue(self.client.is_authenticated)
        self.assertEqual(self.client.session.user["id"], "user-1")
        self.assertIn("grant_type=password", request.call_args.args[1])

    def test_auth_session_is_persisted_only_through_keyring(self):
        response = {"access_token": "access", "refresh_token": "refresh",
                    "user": {"id": "user-1"}, "expires_in": 3600}
        with patch.object(self.client, "_request", return_value=response), \
             patch.object(self.client, "_keyring") as keyring_factory:
            fake = type("Keyring", (), {"set_password": lambda *args: None})()
            keyring_factory.return_value = fake
            self.client.sign_in("person@example.com", "long-password")
        self.assertTrue(self.client.session_persistence_available)

    def test_signup_validation(self):
        with self.assertRaises(ValueError):
            self.client.sign_up("not-an-email", "long-password")
        with self.assertRaises(ValueError):
            self.client.sign_up("person@example.com", "short")

    def test_signup_email_confirmation(self):
        with patch.object(self.client, "_request", return_value={"user": {"id": "u"}}):
            result = self.client.sign_up("person@example.com", "long-password")
        self.assertIn("user", result)
        self.assertFalse(self.client.is_authenticated)

    def test_create_listing_requires_auth_and_maps_fields(self):
        payload = {"kind": "Ищу", "category": "Товары", "title": "Куплю цветы",
                   "description": "Букет к празднику", "city": "Орск",
                   "price": "3000", "contact": "@buyer"}
        with self.assertRaises(CloudMarketplaceError):
            self.client.create_listing(payload)
        self.client.session = type("Session", (), {
            "access_token": "token", "refresh_token": "refresh",
            "user": {"id": "u1"},
        })()
        with patch.object(self.client, "_request", return_value=[{"id": "listing-1"}]) as request:
            result = self.client.create_listing(payload)
        self.assertEqual(result["id"], "listing-1")
        self.assertEqual(request.call_args.args[1], "/rest/v1/marketplace_listings")
        self.assertEqual(request.call_args.args[2]["currency"], "RUB")

    def test_public_search_filters_and_pagination(self):
        with patch.object(self.client, "_request", return_value=[]) as request:
            self.client.list_listings(search="цветы", kind="Ищу", city="Орск", limit=20, offset=40)
        query = request.call_args.kwargs["query"]
        self.assertEqual(query["kind"], "eq.Ищу")
        self.assertEqual(query["city"], "ilike.*Орск*")
        self.assertEqual(query["limit"], 20)
        self.assertEqual(query["offset"], 40)
        self.assertIn("цветы", query["and"])


    def test_search_requires_all_words_without_requiring_phrase_order(self):
        with patch.object(self.client, "_request", return_value=[]) as request:
            self.client.list_listings(search="ремонт ноутбука")
        expression = request.call_args.kwargs["query"]["and"]
        self.assertIn("title.ilike.*ремонт*", expression)
        self.assertIn("description.ilike.*ноутбука*", expression)
        self.assertEqual(expression.count("or("), 2)

    def test_search_filter_punctuation_cannot_change_postgrest_expression(self):
        with patch.object(self.client, "_request", return_value=[]) as request:
            self.client.list_listings(search='ноутбук),status.eq.Удалено,or(title.ilike.*')
        query = request.call_args.kwargs["query"]
        expression = query["and"]
        self.assertNotIn("status.eq", expression)
        self.assertNotIn("Удалено", expression)
        self.assertEqual(expression.count("or("), 4)

    def test_city_filter_discards_filter_grammar_characters(self):
        with patch.object(self.client, "_request", return_value=[]) as request:
            self.client.list_listings(city="Орск),status.eq.Архив")
        self.assertEqual(request.call_args.kwargs["query"]["city"], "ilike.*Орск status eq Архив*")

    def test_profile_upsert_uses_authenticated_user_id(self):
        self.client.session = type("Session", (), {
            "access_token": "token", "refresh_token": "refresh",
            "user": {"id": "user-9"},
        })()
        with patch.object(self.client, "_request", return_value=[{"display_name": "Покупатель"}]) as request:
            result = self.client.save_my_profile("Покупатель", "Орск")
        self.assertEqual(result["display_name"], "Покупатель")
        self.assertEqual(request.call_args.args[2]["id"], "user-9")
        self.assertEqual(request.call_args.kwargs["query"]["on_conflict"], "id")

    def test_profile_name_is_required(self):
        self.client.session = type("Session", (), {
            "access_token": "token", "refresh_token": "refresh",
            "user": {"id": "user-9"},
        })()
        with self.assertRaises(ValueError):
            self.client.save_my_profile("", "Орск")

    def test_price_must_be_nonnegative_number(self):
        payload = {"kind": "Ищу", "category": "Товары", "title": "Куплю цветы",
                   "description": "Букет", "city": "Орск", "price": "не знаю"}
        with self.assertRaises(ValueError):
            self.client._normalize_listing(payload)
        payload["price"] = "-1"
        with self.assertRaises(ValueError):
            self.client._normalize_listing(payload)

    def test_incoming_responses_are_scoped_to_owned_listings(self):
        self.client.session = type("Session", (), {
            "access_token": "token", "refresh_token": "refresh",
            "user": {"id": "owner-1"},
        })()
        with patch.object(self.client, "_request", return_value=[]) as request:
            self.client.list_incoming_responses(limit=25, offset=10)
        query = request.call_args.kwargs["query"]
        self.assertEqual(query["listing.owner_id"], "eq.owner-1")
        self.assertIn("marketplace_listings!inner", query["select"])
        self.assertEqual(query["limit"], 25)
        self.assertEqual(query["offset"], 10)

    def test_incoming_responses_require_authentication(self):
        with self.assertRaises(CloudMarketplaceError):
            self.client.list_incoming_responses()

    def test_response_status_is_validated_and_updated(self):
        self.client.session = type("Session", (), {
            "access_token": "token", "refresh_token": "refresh",
            "user": {"id": "owner-1"},
        })()
        with self.assertRaises(ValueError):
            self.client.update_response_status("response-1", "Спам")
        with patch.object(self.client, "_request", return_value=[{"id": "response-1", "status": "Принят"}]) as request:
            result = self.client.update_response_status("response-1", "Принят")
        self.assertEqual(result["status"], "Принят")
        self.assertEqual(request.call_args.args[0], "PATCH")
        self.assertEqual(request.call_args.args[2], {"status": "Принят"})

    def test_invalid_listing_is_rejected(self):
        with self.assertRaises(ValueError):
            self.client._normalize_listing({"kind": "Неверно"})


if __name__ == "__main__":
    unittest.main()
