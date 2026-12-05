import unittest

from recommendation_engine import recommend_products


PRODUCTS = [
    {
        "id": 1,
        "name": "Hopia Mongo",
        "cat": "Hopia",
        "desc": "Flaky pastry with sweet mung bean filling",
        "ingredients": ["Wheat Flour", "Mung Bean Paste"],
        "allergens": ["Wheat / Gluten"],
        "cross": "Facility also handles peanuts and dairy.",
        "status": "Active",
        "verify": "Verified",
    },
    {
        "id": 2,
        "name": "Special Masi",
        "cat": "Native & Cebuano Treats",
        "desc": "Soft chewy rice dough with peanut filling",
        "ingredients": ["Rice Flour", "Roasted Peanuts"],
        "allergens": ["Peanuts"],
        "cross": "Contains peanuts.",
        "status": "Active",
        "verify": "Verified",
    },
    {
        "id": 3,
        "name": "Special Ensaymada",
        "cat": "Breads",
        "desc": "Soft sweet bread with butter and cheese",
        "ingredients": ["Wheat Flour", "Butter", "Cheese"],
        "allergens": ["Wheat / Gluten", "Dairy / Milk"],
        "cross": "Shared bakery equipment.",
        "status": "Active",
        "verify": "Verified",
    },
]


class RecommendationTests(unittest.TestCase):

    def test_catalog_results(self):
        results = recommend_products(PRODUCTS)
        self.assertEqual(len(results), 3)

    def test_keyword_matching(self):
        results = recommend_products(
            PRODUCTS,
            query="mung bean"
        )
        self.assertEqual(results[0]["product"]["id"], 1)

    def test_category_preference(self):
        results = recommend_products(
            PRODUCTS,
            preferences={"bread_preferences": ["Breads"]}
        )
        self.assertEqual(results[0]["product"]["id"], 3)

    def test_favorite_priority(self):
        results = recommend_products(
            PRODUCTS,
            favorite_ids=[2]
        )
        self.assertEqual(results[0]["product"]["id"], 2)

    def test_allergy_restrictions(self):
        results = recommend_products(
            PRODUCTS,
            preferences={"allergens": ["Peanuts"]}
        )
        self.assertEqual(results, [])

    def test_avoided_ingredient(self):
        results = recommend_products(
            PRODUCTS,
            preferences={"avoided_ingredients": ["Butter"]}
        )
        ids = [item["product"]["id"] for item in results]
        self.assertNotIn(3, ids)

    def test_inactive_product(self):
        inactive = dict(PRODUCTS[0], status="Inactive")
        results = recommend_products([inactive])
        self.assertEqual(results, [])

    def test_empty_catalog(self):
        self.assertEqual(recommend_products([]), [])

    def test_result_limit(self):
        results = recommend_products(PRODUCTS, limit=1)
        self.assertEqual(len(results), 1)


if __name__ == "__main__":
    unittest.main()
