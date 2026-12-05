import unittest

from recommendation_engine import recommend_products
from ai_service import AIService
from test_recommendation_engine import PRODUCTS


class RecommendationRelevanceTests(unittest.TestCase):

    def product_ids(self, query, **kwargs):
        results = recommend_products(
            PRODUCTS,
            query=query,
            **kwargs
        )

        return [
            item["product"]["id"]
            for item in results
        ]

    def test_mung_bean_filling(self):
        self.assertEqual(
            self.product_ids(
                "Recommend something with mung bean filling"
            ),
            [1]
        )

    def test_soft_cheese_bread(self):
        self.assertEqual(
            self.product_ids("Soft bread with cheese"),
            [3]
        )

    def test_peanut_rice_filling(self):
        self.assertEqual(
            self.product_ids("Peanut-filled rice"),
            [2]
        )

    def test_plural_pastries(self):
        self.assertEqual(
            self.product_ids("Show me your pastries"),
            [1]
        )

    def test_unavailable_pizza(self):
        self.assertEqual(
            self.product_ids("Do you sell pizza?"),
            []
        )

    def test_unavailable_burger(self):
        self.assertEqual(
            self.product_ids("Recommend burgers"),
            []
        )

    def test_unrelated_question(self):
        self.assertEqual(
            self.product_ids("What is JavaScript?"),
            []
        )

    def test_general_catalog_request(self):
        self.assertEqual(
            len(self.product_ids("Recommend bread")),
            3
        )

    def test_request_over_favorites(self):
        self.assertEqual(
            self.product_ids(
                "Mung bean filling",
                favorite_ids=[2, 3]
            ),
            [1]
        )

    def test_request_over_category_preference(self):
        self.assertEqual(
            self.product_ids(
                "Mung bean filling",
                preferences={
                    "bread_preferences": ["Breads"]
                }
            ),
            [1]
        )

    def test_valid_empty_ai_selection(self):
        service = AIService(
            provider=lambda message, candidates: []
        )

        result = service.chat(
            "Recommend bread",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "ai")
        self.assertEqual(result["recommendations"], [])

    def test_unmatched_query_skips_provider(self):
        calls = []

        def provider(message, candidates):
            calls.append(message)
            return [1]

        service = AIService(provider=provider)

        result = service.chat(
            "Do you sell pizza?",
            PRODUCTS
        )

        self.assertEqual(result["recommendations"], [])
        self.assertEqual(calls, [])

    def test_invalid_selection_uses_fallback(self):
        service = AIService(
            provider=lambda message, candidates: [999]
        )

        result = service.chat(
            "Recommend bread",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertTrue(result["recommendations"])


if __name__ == "__main__":
    unittest.main()
