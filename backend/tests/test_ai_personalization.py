import unittest

from types import SimpleNamespace
from unittest.mock import patch

from ai_personalization import (
    deserialize_list,
    merge_values,
    load_customer_context,
    PreferenceDataError,
)
from ai_service import AIService
from test_recommendation_engine import PRODUCTS


def customer(
    allergens=None,
    categories=None,
    avoided=None,
    favorites=None,
):
    return SimpleNamespace(
        id=100,
        allergens=[
            SimpleNamespace(name=name)
            for name in (allergens or [])
        ],
        bread_preferences=[
            SimpleNamespace(name=name)
            for name in (categories or [])
        ],
        avoided_ingredients=[
            SimpleNamespace(name=name)
            for name in (avoided or [])
        ],
        favorites=[
            SimpleNamespace(product_id=pid)
            for pid in (favorites or [])
        ],
    )


def saved_preferences(**kwargs):
    return {
        "allergens": kwargs.get("allergens", []),
        "bread_preferences": kwargs.get(
            "bread_preferences", []
        ),
        "avoided_ingredients": kwargs.get(
            "avoided_ingredients", []
        ),
    }


class PersonalizationTests(unittest.TestCase):

    def test_array_preferences(self):
        self.assertEqual(
            deserialize_list(["Hopia", "Breads"]),
            ["Hopia", "Breads"]
        )

    def test_json_preferences(self):
        self.assertEqual(
            deserialize_list('["Hopia", "Breads"]'),
            ["Hopia", "Breads"]
        )

    def test_text_preferences(self):
        self.assertEqual(
            deserialize_list("Hopia, Breads"),
            ["Hopia", "Breads"]
        )

    def test_empty_preferences(self):
        for empty in (None, [], "", "[]", "{}", "null", '"null"'):
            with self.subTest(empty=empty):
                self.assertEqual(deserialize_list(empty), [])

    def test_invalid_preferences(self):
        with self.assertRaises(PreferenceDataError):
            deserialize_list("[invalid")

    def test_merge_duplicates(self):
        self.assertEqual(
            merge_values(
                ["Hopia"],
                ["hopia", "Breads"]
            ),
            ["Hopia", "Breads"]
        )

    @patch("ai_personalization.load_saved_preferences")
    def test_merge_storage_sources(self, loader):
        loader.return_value = saved_preferences(
            bread_preferences=["Hopia"]
        )

        preferences, favorites = load_customer_context(
            customer(
                categories=["Breads"],
                favorites=[1, 3]
            )
        )

        self.assertEqual(
            preferences["bread_preferences"],
            ["Hopia", "Breads"]
        )
        self.assertEqual(favorites, [1, 3])
        loader.assert_called_once_with(100)

    @patch("ai_personalization.load_saved_preferences")
    def test_saved_allergy_safety(self, loader):
        loader.return_value = saved_preferences(
            allergens=["Peanuts"]
        )

        preferences, favorites = load_customer_context(
            customer()
        )

        result = AIService().chat(
            "Recommend bread",
            PRODUCTS,
            preferences=preferences,
            favorite_ids=favorites
        )

        self.assertEqual(result["mode"], "safety")
        self.assertEqual(result["recommendations"], [])

    @patch("ai_personalization.load_saved_preferences")
    def test_favorite_personalization(self, loader):
        loader.return_value = saved_preferences()

        preferences, favorites = load_customer_context(
            customer(favorites=[2])
        )

        result = AIService().chat(
            "Recommend bread",
            PRODUCTS,
            preferences=preferences,
            favorite_ids=favorites
        )

        self.assertEqual(
            result["recommendations"][0]["product"]["id"],
            2
        )

    @patch("ai_personalization.load_saved_preferences")
    def test_category_personalization(self, loader):
        loader.return_value = saved_preferences(
            bread_preferences=["Breads"]
        )

        preferences, favorites = load_customer_context(
            customer()
        )

        result = AIService().chat(
            "Recommend bread",
            PRODUCTS,
            preferences=preferences,
            favorite_ids=favorites
        )

        self.assertEqual(
            result["recommendations"][0]["product"]["id"],
            3
        )

    @patch("ai_personalization.load_saved_preferences")
    def test_ingredient_exclusion(self, loader):
        loader.return_value = saved_preferences(
            avoided_ingredients=["Butter"]
        )

        preferences, favorites = load_customer_context(
            customer()
        )

        result = AIService().chat(
            "Recommend bread",
            PRODUCTS,
            preferences=preferences,
            favorite_ids=favorites
        )

        ids = [
            item["product"]["id"]
            for item in result["recommendations"]
        ]

        self.assertNotIn(3, ids)

    @patch("ai_personalization.load_saved_preferences")
    def test_context_contains_no_account_details(self, loader):
        loader.return_value = saved_preferences()

        user = customer(favorites=[1])
        user.email = "synthetic@example.com"
        user.password_hash = "synthetic-password-hash"

        preferences, favorites = load_customer_context(user)

        self.assertEqual(
            set(preferences),
            {
                "allergens",
                "bread_preferences",
                "avoided_ingredients",
            }
        )
        self.assertEqual(favorites, [1])


if __name__ == "__main__":
    unittest.main()
