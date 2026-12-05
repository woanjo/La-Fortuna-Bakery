import json
import unittest
from unittest.mock import Mock

from ai_provider import CloudflareAIProvider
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


def simulated_response(ids):
    return {
        "success": True,
        "result": {
            "response": json.dumps({
                "product_ids": ids
            })
        }
    }


class AIIntegrationTests(unittest.TestCase):

    def test_provider_service_integration(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([2])
        )

        service = AIService(provider=provider)

        result = service.chat(
            "Recommend something soft and sweet",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "ai")
        self.assertEqual(
            result["recommendations"][0]["product"]["id"],
            2
        )

    def test_provider_unavailable(self):
        unavailable = Mock(
            side_effect=TimeoutError("Provider unavailable")
        )

        service = AIService(
            provider=CloudflareAIProvider(unavailable)
        )

        result = service.chat(
            "Recommend something with mung bean filling",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "fallback")
        self.assertTrue(result["recommendations"])
        unavailable.assert_called_once()

    def test_invalid_provider_product(self):
        service = AIService(
            provider=CloudflareAIProvider(
                lambda payload: simulated_response([999])
            )
        )

        result = service.chat(
            "Recommend bread",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "fallback")

        ids = [
            item["product"]["id"]
            for item in result["recommendations"]
        ]

        self.assertNotIn(999, ids)

    def test_allergy_bypasses_provider(self):
        transport = Mock(
            return_value=simulated_response([1])
        )

        service = AIService(
            provider=CloudflareAIProvider(transport)
        )

        result = service.chat(
            "Recommend bread",
            PRODUCTS,
            preferences={"allergens": ["Wheat"]}
        )

        self.assertEqual(result["mode"], "safety")
        self.assertEqual(result["recommendations"], [])
        transport.assert_not_called()

    def test_inactive_product_cannot_be_selected(self):
        products = [
            PRODUCTS[0],
            dict(PRODUCTS[1], status="Inactive")
        ]

        service = AIService(
            provider=CloudflareAIProvider(
                lambda payload: simulated_response([2])
            )
        )

        result = service.chat(
            "Recommend bread",
            products
        )

        ids = [
            item["product"]["id"]
            for item in result["recommendations"]
        ]

        self.assertNotIn(2, ids)

    def test_catalog_grounded_response(self):
        service = AIService(
            provider=CloudflareAIProvider(
                lambda payload: simulated_response([1])
            )
        )

        result = service.chat(
            "Show me Hopia Mongo",
            PRODUCTS
        )

        self.assertEqual(result["mode"], "ai")
        self.assertIn("Hopia Mongo", result["reply"])
        self.assertIn(
            "Shared bakery equipment",
            result["reply"]
        )
        self.assertNotIn(
            "Special Ensaymada",
            result["reply"]
        )


if __name__ == "__main__":
    unittest.main()
