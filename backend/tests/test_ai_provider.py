import json
import unittest

from ai_provider import (
    AIProviderError,
    CloudflareAIProvider,
)


PRODUCTS = [
    {
        "id": 1,
        "name": "Hopia Mongo",
        "category": "Hopia",
        "description": "Flaky pastry with mung bean filling.",
        "ingredients": ["Wheat Flour", "Mung Bean Paste"],
    },
    {
        "id": 2,
        "name": "Special Ensaymada",
        "category": "Breads",
        "description": "Soft sweet bread with cheese.",
        "ingredients": ["Wheat Flour", "Cheese"],
    },
    {
        "id": 3,
        "name": "Special Masi",
        "category": "Native & Cebuano Treats",
        "description": "Soft rice dough with peanut filling.",
        "ingredients": ["Rice Flour", "Peanuts"],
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


class CloudflareProviderTests(unittest.TestCase):

    def test_valid_response(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([2])
        )

        self.assertEqual(
            provider("Recommend something soft and sweet", PRODUCTS),
            [2]
        )

    def test_multiple_products(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([2, 1])
        )

        self.assertEqual(
            provider("Recommend bread", PRODUCTS),
            [2, 1]
        )

    def test_invented_product_ids(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([999, 1])
        )

        self.assertEqual(
            provider("Recommend bread", PRODUCTS),
            [1]
        )

    def test_duplicate_product_ids(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([1, 1, 2])
        )

        self.assertEqual(
            provider("Recommend bread", PRODUCTS),
            [1, 2]
        )

    def test_invalid_id_types(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response(
                ["1", True, None, 2]
            )
        )

        self.assertEqual(
            provider("Recommend bread", PRODUCTS),
            [2]
        )

    def test_empty_selection(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([])
        )

        self.assertEqual(
            provider("Recommend bread", PRODUCTS),
            []
        )

    def test_empty_catalog(self):
        def transport(payload):
            self.fail("Transport should not be called.")

        provider = CloudflareAIProvider(transport)

        self.assertEqual(
            provider("Recommend bread", []),
            []
        )

    def test_invalid_json(self):
        provider = CloudflareAIProvider(
            lambda payload: {
                "success": True,
                "result": {
                    "response": "Invalid JSON"
                }
            }
        )

        with self.assertRaises(AIProviderError):
            provider("Recommend bread", PRODUCTS)

    def test_failed_provider_response(self):
        provider = CloudflareAIProvider(
            lambda payload: {"success": False}
        )

        with self.assertRaises(AIProviderError):
            provider("Recommend bread", PRODUCTS)

    def test_catalog_field_allowlist(self):
        product = dict(
            PRODUCTS[0],
            email="test@example.com",
            password="synthetic-test-value"
        )

        provider = CloudflareAIProvider(
            lambda payload: simulated_response([1])
        )

        payload = provider.build_payload(
            "Recommend something with mung bean filling",
            [product]
        )

        serialized = json.dumps(payload)

        self.assertNotIn("test@example.com", serialized)
        self.assertNotIn("synthetic-test-value", serialized)

    def test_transport_failure(self):
        def transport(payload):
            raise TimeoutError("Provider timeout")

        provider = CloudflareAIProvider(transport)

        with self.assertRaises(TimeoutError):
            provider("Recommend bread", PRODUCTS)

    def test_payload_structure(self):
        provider = CloudflareAIProvider(
            lambda payload: simulated_response([1])
        )

        payload = provider.build_payload(
            "Show me Hopia Mongo",
            PRODUCTS
        )

        self.assertEqual(
            payload["messages"][0]["role"],
            "system"
        )

        self.assertEqual(
            payload["messages"][1]["role"],
            "user"
        )

        self.assertEqual(payload["temperature"], 0.1)


if __name__ == "__main__":
    unittest.main()
