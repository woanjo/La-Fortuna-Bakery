import unittest

from unittest.mock import Mock

from ai_service import AIService
from ai_provider import CloudflareAIProvider
from test_recommendation_engine import PRODUCTS


class PersonalizationPrivacyTests(unittest.TestCase):

    def setUp(self):
        self.transport = Mock(return_value={
            "success": True,
            "result": {
                "response": '{"product_ids": [1]}'
            }
        })

        self.provider = CloudflareAIProvider(
            self.transport
        )

        self.service = AIService(
            provider=self.provider
        )

    def product_ids(self, result):
        return [
            item["product"]["id"]
            for item in result["recommendations"]
        ]

    def test_public_request_reaches_provider(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
        )

        self.assertEqual(result["mode"], "ai")
        self.assertEqual(self.product_ids(result), [1])
        self.transport.assert_called_once()

    def test_empty_preferences_allow_provider(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={
                "allergens": [],
                "bread_preferences": [],
                "avoided_ingredients": [],
            },
            favorite_ids=[],
        )

        self.assertEqual(result["mode"], "ai")
        self.transport.assert_called_once()

    def test_favorites_remain_local(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            favorite_ids=[2],
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertEqual(self.product_ids(result)[0], 2)
        self.transport.assert_not_called()

    def test_category_preferences_remain_local(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={
                "bread_preferences": ["Breads"]
            },
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertEqual(self.product_ids(result)[0], 3)
        self.transport.assert_not_called()

    def test_avoided_ingredients_remain_local(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={
                "avoided_ingredients": ["Butter"]
            },
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertNotIn(3, self.product_ids(result))
        self.assertTrue(result["recommendations"])
        self.transport.assert_not_called()

    def test_allergy_context_remains_local(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={
                "allergens": ["Wheat"]
            },
        )

        self.assertEqual(result["mode"], "safety")
        self.assertEqual(result["recommendations"], [])
        self.transport.assert_not_called()

    def test_catalog_with_allergy_context_remains_local(self):
        result = self.service.chat(
            "Show me your pastries",
            PRODUCTS,
            preferences={
                "allergens": ["Wheat"]
            },
        )

        self.assertEqual(result["mode"], "catalog")
        self.assertIn("Hopia Mongo", result["reply"])
        self.transport.assert_not_called()

    def test_unknown_personal_context_remains_local(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={
                "future_preference": ["synthetic value"]
            },
        )

        self.assertEqual(result["mode"], "fallback")
        self.transport.assert_not_called()

    def test_unapproved_matching_request_remains_local(self):
        provider = Mock(return_value=[3])

        service = AIService(provider=provider)

        result = service.chat(
            "Soft bread with cheese",
            PRODUCTS,
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertEqual(self.product_ids(result), [3])
        provider.assert_not_called()

    def test_personalized_result_matches_local_engine(self):
        context = {
            "preferences": {
                "bread_preferences": ["Breads"]
            },
            "favorite_ids": [3],
        }

        expected = AIService().chat(
            "Recommend bread",
            PRODUCTS,
            **context,
        )

        actual = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            **context,
        )

        self.assertEqual(actual, expected)
        self.transport.assert_not_called()


if __name__ == "__main__":
    unittest.main()
