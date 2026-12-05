import unittest

from ai_service import AIService
from test_recommendation_engine import PRODUCTS


class CatalogBrowsingTests(unittest.TestCase):

    def setUp(self):
        self.preferences = {
            "allergens": ["Wheat / Gluten", "Peanuts"]
        }

        def provider(message, candidates):
            self.fail("Provider must not be called.")

        self.service = AIService(provider=provider)

    def test_catalog_browsing_with_allergies(self):
        result = self.service.chat(
            "Show me your pastries",
            PRODUCTS,
            preferences=self.preferences,
        )

        self.assertEqual(result["mode"], "catalog")
        self.assertIn("Hopia Mongo", result["reply"])
        self.assertIn("Recorded allergens", result["reply"])
        self.assertEqual(result["recommendations"], [])

    def test_personalized_allergy_safeguard(self):
        result = self.service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences=self.preferences,
        )

        self.assertEqual(result["mode"], "safety")
        self.assertEqual(result["recommendations"], [])

    def test_unavailable_catalog_product(self):
        result = self.service.chat(
            "Do you sell pizza?",
            PRODUCTS,
            preferences=self.preferences,
        )

        self.assertEqual(result["mode"], "catalog")
        self.assertIn("No matching products", result["reply"])
        self.assertEqual(result["recommendations"], [])


if __name__ == "__main__":
    unittest.main()
