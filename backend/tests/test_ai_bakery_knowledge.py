import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask

from ai_provider import CloudflareAIProvider
from ai_quota import quota_status
from ai_routes import ai_bp
from ai_service import AIService
from bakery_knowledge import ENTRIES, TOPICS, bakery_reply
from test_ai_integration import PRODUCTS


class BakeryKnowledgeTests(unittest.TestCase):
    def test_project_verified_entries_have_sources(self):
        self.assertEqual(ENTRIES.keys(), TOPICS.keys())
        self.assertTrue(all(bool(entry["answer"]) == bool(entry["source"]) for entry in ENTRIES.values()))
        for question, expected in (
            ("What is La Fortuna Bakeshop?", "1953"),
            ("Kailan itinatag ang La Fortuna?", "1953"),
            ("Where is the flagship bakery?", "Osmeña Boulevard"),
            ("Asa man ang La Fortuna?", "Osmeña Boulevard"),
            ("Saan kayo matatagpuan po?", "Osmeña Boulevard"),
            ("What are your specialties?", "hopia"),
            ("Ano ang inyong espesyalidad?", "hopia"),
            ("Paano mag compare ng tinapay?", "Bread Comparison"),
            ("How do I leave feedback?", "Feedback page"),
        ):
            with self.subTest(question=question):
                self.assertIn(expected, bakery_reply(question))

    def test_unknown_business_details_remain_empty(self):
        for topic, question in (
            ("hours", "What time does La Fortuna open?"),
            ("hours", "Bukas ba kayo ngayon?"),
            ("hours", "Unsay orasa moabli?"),
            ("hours", "Are you open on Sundays?"),
            ("contact", "Unsa inyong contact number?"),
            ("contact", "Paano kayo makokontak?"),
            ("other_branches", "Do you have other branches?"),
            ("prices", "Tagpila ang hopia?"),
            ("ordering", "May delivery ba kayo?"),
        ):
            with self.subTest(question=question):
                self.assertIsNone(ENTRIES[topic]["answer"])
                self.assertIn("don’t have verified", bakery_reply(question))
        self.assertIsNone(bakery_reply("Where is Tokyo?"))

    def test_multilingual_catalog_queries_use_catalog_records_and_skip_provider(self):
        transport = Mock()
        reserve = Mock()
        service = AIService(CloudflareAIProvider(transport))
        products = [
            dict(PRODUCTS[0], name="Hopia Munggo"),
            PRODUCTS[1],
            dict(PRODUCTS[0], id=99, name="Hopia Mongo", status="Inactive"),
        ]
        for message, expected in (
            ("Do you carry hopia munggo?", 1),
            ("Naa ba moy hopia mongo?", 1),
            ("May hopia ba kayo?", 1),
            ("Ano ang mga sangkap ng hopia munggo?", 1),
            ("Gusto ko ng malambot at matamis na tinapay", 2),
            ("Ganahan ko ug humok ug tam-is nga tinapay", 2),
        ):
            with self.subTest(message=message):
                result = service.chat(message, products, reserve_attempt=reserve)
                if message.startswith(("Gusto", "Ganahan")):
                    self.assertEqual(result["mode"], "fallback")
                    matched = [item["product"] for item in result["recommendations"]]
                else:
                    self.assertEqual(result["mode"], "catalog")
                    self.assertEqual(result["recommendations"], [])
                    matched = result["catalog_products"]
                self.assertEqual([product["id"] for product in matched], [expected])
        transport.assert_not_called()
        reserve.assert_not_called()

    def test_local_query_preserves_favorites_and_allergy_behavior(self):
        service = AIService()
        result = service.chat("Recommend bread", PRODUCTS, favorite_ids=[2])
        self.assertEqual(result["recommendations"][0]["product"]["id"], 2)
        result = service.chat("May hopia ba kayo?", PRODUCTS, preferences={"allergens": ["Wheat"]})
        self.assertEqual(result["mode"], "catalog")
        self.assertEqual(result["recommendations"], [])
        self.assertIn("Recorded allergens", result["reply"])


class BakeryKnowledgeRouteTests(unittest.TestCase):
    def setUp(self):
        self.transport = Mock()
        self.enterContext(patch(
            "ai_routes.configure_cloudflare",
            return_value=(True, True, CloudflareAIProvider(self.transport)),
        ))
        self.reserve = self.enterContext(patch("ai_routes.DailyAIQuota.reserve"))
        self.enterContext(patch(
            "ai_routes.DailyAIQuota.snapshot", return_value=quota_status("available", 12),
        ))
        self.enterContext(patch("ai_routes.ai_rate_limiter.check", return_value=(True, 0)))
        self.enterContext(patch("ai_routes.get_current_customer", return_value=SimpleNamespace(id=7)))
        self.catalog = self.enterContext(patch("ai_routes.load_active_products", return_value=PRODUCTS))
        self.context = self.enterContext(patch("ai_routes.load_customer_context", return_value=({}, [])))
        app = Flask(__name__)
        app.register_blueprint(ai_bp)
        self.client = app.test_client()

    def test_knowledge_answers_do_not_load_catalog_or_reserve_external_attempts(self):
        for question in ("Where is La Fortuna?", "Bukas ba kayo ngayon?"):
            response = self.client.post("/api/ai/chat", json={"message": question})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json["mode"], "knowledge")
            self.assertEqual(response.json["daily_ai"]["remaining"], 12)
            self.assertEqual(response.json["recommendations"], [])
        self.catalog.assert_not_called()
        self.context.assert_not_called()
        self.reserve.assert_not_called()
        self.transport.assert_not_called()

    def test_multilingual_restrictions_use_existing_safety_path(self):
        for question in ("May tinapay ba kayong walang gatas?", "Naa moy pan nga walay gatas?"):
            with self.subTest(question=question):
                response = self.client.post("/api/ai/chat", json={"message": question})
                self.assertEqual(response.json["mode"], "safety")
                self.assertEqual(response.json["recommendations"], [])
        self.catalog.assert_not_called()
        self.reserve.assert_not_called()
        self.transport.assert_not_called()

    def test_unrelated_and_private_text_remain_local(self):
        for question, mode in (("What is JavaScript?", "scope"),
                               ("Naa ba moy hopia for customer@example.invalid?", "catalog")):
            response = self.client.post("/api/ai/chat", json={"message": question})
            self.assertEqual(response.json["mode"], mode)
            self.assertEqual(response.json["recommendations"], [])
            self.assertFalse(response.json.get("catalog_products"))
            self.assertNotIn("customer@example.invalid", response.json["reply"])
        self.reserve.assert_not_called()
        self.transport.assert_not_called()
