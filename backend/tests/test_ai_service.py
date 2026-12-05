import unittest

from ai_service import AIService


PRODUCTS = [
    {
        "id": 1,
        "name": "Hopia Mongo",
        "cat": "Hopia",
        "desc": "Flaky pastry with mung bean filling.",
        "ingredients": ["Wheat Flour", "Mung Bean Paste"],
        "allergens": ["Wheat / Gluten"],
        "cross": "Shared bakery equipment.",
        "status": "Active",
        "verify": "Verified",
    },
    {
        "id": 2,
        "name": "Special Ensaymada",
        "cat": "Breads",
        "desc": "Soft sweet bread with cheese.",
        "ingredients": ["Wheat Flour", "Cheese"],
        "allergens": ["Wheat", "Dairy"],
        "cross": "Shared bakery equipment.",
        "status": "Active",
        "verify": "Verified",
    },
]


class AIServiceTests(unittest.TestCase):

    def test_fallback_without_provider(self):
        service = AIService()

        result = service.chat(
            "Recommend bread",
            PRODUCTS,
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertTrue(result["recommendations"])

    def test_simulated_ai_provider(self):
        def mock_provider(message, candidates):
            return [2]

        service = AIService(provider=mock_provider)

        result = service.chat(
            "Recommend something soft and sweet",
            PRODUCTS,
        )

        self.assertEqual(result["mode"], "ai")
        self.assertEqual(
            result["recommendations"][0]["product"]["id"],
            2,
        )

    def test_reject_invented_product(self):
        service = AIService(
            provider=lambda message, candidates: [999]
        )

        result = service.chat("Recommend bread", PRODUCTS)

        self.assertEqual(result["mode"], "fallback")

        ids = [
            item["product"]["id"]
            for item in result["recommendations"]
        ]

        self.assertNotIn(999, ids)

    def test_mixed_valid_invalid_ids(self):
        service = AIService(
            provider=lambda message, candidates: [999, 2]
        )

        result = service.chat("Recommend bread", PRODUCTS)

        self.assertEqual(result["mode"], "ai")
        self.assertEqual(len(result["recommendations"]), 1)

    def test_duplicate_ids(self):
        service = AIService(
            provider=lambda message, candidates: [1, 1, 1]
        )

        result = service.chat("Recommend bread", PRODUCTS)

        self.assertEqual(len(result["recommendations"]), 1)

    def test_provider_failure(self):
        def failing_provider(message, candidates):
            raise TimeoutError("Provider unavailable")

        service = AIService(provider=failing_provider)

        result = service.chat("Recommend bread", PRODUCTS)

        self.assertEqual(result["mode"], "fallback")

    def test_empty_message(self):
        service = AIService()

        with self.assertRaises(ValueError):
            service.chat("", PRODUCTS)

    def test_long_message(self):
        service = AIService()

        with self.assertRaises(ValueError):
            service.chat("a" * 501, PRODUCTS)

    def test_invalid_message_type(self):
        service = AIService()

        with self.assertRaises(ValueError):
            service.chat(None, PRODUCTS)

    def test_empty_catalog(self):
        service = AIService()

        result = service.chat("Recommend bread", [])

        self.assertEqual(result["recommendations"], [])

    def test_allergy_safety(self):
        service = AIService()

        result = service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={"allergens": ["Wheat"]},
        )

        self.assertEqual(result["mode"], "safety")
        self.assertEqual(result["recommendations"], [])

    def test_cross_contact_disclosure(self):
        service = AIService()

        result = service.chat("Recommend bread", PRODUCTS)

        self.assertIn(
            "Shared bakery equipment",
            result["reply"],
        )


if __name__ == "__main__":
    unittest.main()
