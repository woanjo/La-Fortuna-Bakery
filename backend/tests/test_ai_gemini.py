import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask

from ai_gemini import DEFAULT_GEMINI_MODEL, GeminiProvider, create_client
from ai_personalization import load_customer_context
from ai_quota import quota_status
from ai_routes import ai_bp
from test_ai_integration import PRODUCTS


class GeminiRouteTests(unittest.TestCase):
    def setUp(self):
        self.sdk = self.enterContext(patch("ai_gemini.create_client"))
        self.generate = self.sdk.return_value.models.generate_content
        self.generate.return_value.text = '{"product_ids":[1]}'
        self.enterContext(patch("ai_routes.get_current_customer", return_value=SimpleNamespace(id=7)))
        self.enterContext(patch("ai_routes.ai_rate_limiter.check", return_value=(True, 0)))
        self.enterContext(patch("ai_routes.load_active_products", return_value=[
            dict(PRODUCTS[0], kcal=180, sugar=None), PRODUCTS[1],
        ]))
        self.context = self.enterContext(patch("ai_routes.load_customer_context", return_value=({}, [])))
        self.reserve = self.enterContext(patch("ai_routes.DailyAIQuota.reserve", return_value=True))
        self.enterContext(patch("ai_routes.DailyAIQuota.snapshot", return_value=quota_status("available", 19)))

    @staticmethod
    def client(**settings):
        app = Flask(__name__)
        env = {"AI_PROVIDER": "gemini", "GEMINI_API_KEY": "fixture-only", "AI_EXTERNAL_ENABLED": "true"}
        with patch.dict("os.environ", env | settings, clear=True):
            app.register_blueprint(ai_bp)
        return app.test_client()

    @staticmethod
    def chat(client, message="Show me Hopia Mongo"):
        result = client.post("/api/ai/chat", json={"message": message})
        return result.status_code, result.json

    def test_catalog_only_context_and_grounded_result(self):
        client = self.client()
        self.assertEqual(client.get("/api/ai/health").json["mode"], "gemini")
        self.reserve.side_effect = lambda _: not self.generate.called
        status, body = self.chat(client)
        self.assertEqual((status, body["mode"]), (200, "ai"))
        self.assertEqual(body["recommendations"][0]["product"]["id"], 1)
        self.reserve.assert_called_once_with(7)
        call = self.generate.call_args.kwargs
        self.assertEqual(call["model"], DEFAULT_GEMINI_MODEL)
        payload = json.loads(call["contents"])
        self.assertEqual(set(payload), {"request", "catalog"})
        self.assertEqual(payload["request"], "Select Hopia Mongo.")
        self.assertEqual(payload["catalog"][0]["nutrition"]["kcal"], 180)
        self.assertIsNone(payload["catalog"][0]["nutrition"]["sugar"])
        self.assertEqual(payload["catalog"][0]["allergens"], PRODUCTS[0]["allergens"])
        self.assertNotIn("fixture-only", call["contents"])

    def test_failures_and_quota_exhaustion_preserve_local_results(self):
        client = self.client(GEMINI_MODEL="gemini-other-flash")
        for text in ("garbage", '{"product_ids":[999]}', '{"product_ids":[true]}'):
            self.generate.return_value.text = text
            self.assertEqual(self.chat(client)[1]["mode"], "fallback")
        self.generate.side_effect = TimeoutError
        self.assertEqual(self.chat(client)[1]["mode"], "fallback")
        self.assertEqual(self.generate.call_args.kwargs["model"], "gemini-other-flash")
        self.generate.reset_mock()
        self.reserve.return_value = False
        self.assertEqual(self.chat(client)[1]["mode"], "fallback")
        self.generate.assert_not_called()

    def test_disabled_and_personalized_requests_do_not_call_gemini(self):
        for settings in ({"AI_EXTERNAL_ENABLED": "false"}, {"GEMINI_API_KEY": ""}):
            client = self.client(**settings)
            self.assertEqual(client.get("/api/ai/health").json["mode"], "fallback")
            self.assertEqual(self.chat(client)[1]["mode"], "catalog")
        self.sdk.assert_not_called()
        client = self.client()
        self.context.return_value = ({"allergens": ["Wheat"]}, [])
        status, body = self.chat(client)
        self.assertEqual((status, body["mode"]), (200, "ai"))
        self.assertEqual(body["recommendations"], [])
        self.assertEqual(body["catalog_products"][0]["id"], 1)

        payload = json.loads(self.generate.call_args.kwargs["contents"])
        self.assertEqual(set(payload), {"request", "catalog"})
        self.assertEqual(payload["request"], "Select Hopia Mongo.")
        self.assertIn("not personalized", body["reply"])

        self.generate.reset_mock()
        self.reserve.reset_mock()
        for prompt in ("Recommend bread", "Is hopia safe for an allergy?"):
            status, body = self.chat(client, prompt)
            self.assertEqual((status, body["mode"]), (200, "safety"))
            self.assertEqual(body["recommendations"], [])
        self.reserve.assert_not_called()
        self.generate.assert_not_called()

    def test_public_discovery_with_completed_preferences(self):
        client = self.client()
        self.context.return_value = ({
            "allergens": ["SyntheticAllergen"],
            "bread_preferences": ["SyntheticCategory"],
            "avoided_ingredients": ["SyntheticIngredient"],
        }, [999])

        status, body = self.chat(client)
        self.assertEqual((status, body["mode"]), (200, "ai"))
        self.assertEqual(body["recommendations"], [])
        self.assertTrue(body["catalog_products"])

        contents = self.generate.call_args.kwargs["contents"]
        self.assertNotIn("SyntheticAllergen", contents)
        self.assertNotIn("SyntheticCategory", contents)
        self.assertNotIn("SyntheticIngredient", contents)
        self.reserve.assert_called_once_with(7)

        self.generate.reset_mock()
        self.reserve.reset_mock()

        status, body = self.chat(client, "Recommend bread")
        self.assertEqual((status, body["mode"]), (200, "safety"))
        self.assertEqual(body["recommendations"], [])
        self.generate.assert_not_called()
        self.reserve.assert_not_called()

        self.generate.side_effect = TimeoutError
        status, body = self.chat(client)
        self.assertEqual((status, body["mode"]), (200, "catalog"))
        self.assertEqual(body["recommendations"], [])
        self.assertTrue(body["catalog_products"])

    def test_sdk_initialization_failure_keeps_health_in_fallback(self):
        self.sdk.side_effect = RuntimeError("fixture-only")
        response = self.client().get("/api/ai/health")
        self.assertEqual(response.json["mode"], "fallback")
        self.assertNotIn("fixture-only", response.get_data(as_text=True))

    def test_presentation_prompts_with_legacy_empty_allergies(self):
        client = self.client()
        customer = SimpleNamespace(id=7, allergens=[], bread_preferences=[], avoided_ingredients=[], favorites=[])
        self.context.side_effect = lambda _: load_customer_context(customer)
        with patch("ai_personalization.load_saved_preferences", return_value={
            "allergens": ["No known allergies", "None"], "bread_preferences": "{}", "avoided_ingredients": "null",
        }) as saved:
            for prompt in ("Recommend bread", "Recommend a bread", "Could you suggest some bread, please?"):
                with self.subTest(prompt=prompt):
                    status, body = self.chat(client, prompt)
                    self.assertEqual((status, body["mode"]), (200, "ai"))
                    self.assertEqual(json.loads(self.generate.call_args.kwargs["contents"])["request"],
                                     "Select bakery products.")
            self.assertEqual(self.reserve.call_count, 3)
            self.generate.reset_mock()
            self.reserve.reset_mock()
            saved.return_value["allergens"].append("Milk")
            for prompt in ("Recommend bread", "Recommend a bread"):
                status, body = self.chat(client, prompt)
                self.assertEqual((status, body["mode"], body["recommendations"]), (200, "safety", []))
            for prompt in ("What types of bread does La Fortuna offer?", "What kinds of bread do you have?",
                           "Do you have Hopia Munggo?"):
                status, body = self.chat(client, prompt)
                self.assertEqual((status, body["mode"], body["recommendations"]), (200, "catalog", []))
                self.assertTrue(body["catalog_products"])
        self.generate.assert_not_called()
        self.reserve.assert_not_called()

    def test_installed_sdk_formats_request_without_network(self):
        from google import genai
        import httpx2

        def respond(request):
            self.assertEqual(request.url.host, "generativelanguage.googleapis.com")
            self.assertEqual(request.url.path, f"/v1/models/{DEFAULT_GEMINI_MODEL}:generateContent")
            payload = json.loads(request.content)
            self.assertEqual(payload["generationConfig"]["responseMimeType"], "application/json")
            self.assertIn("responseJsonSchema", payload["generationConfig"])
            return httpx2.Response(200, json={"candidates": [{
                "content": {"role": "model", "parts": [{"text": '{"product_ids":[1]}'}]},
            }]})

        with create_client("fixture-only") as configured:
            self.assertEqual(configured._api_client._http_options.timeout, 8000)
            self.assertEqual(configured._api_client._http_options.retry_options.attempts, 1)
        with httpx2.Client(transport=httpx2.MockTransport(respond)) as transport:
            with genai.Client(api_key="fixture-only", vertexai=False, http_options=genai.types.HttpOptions(
                api_version="v1", httpx_client=transport,
            )) as client:
                self.assertEqual(GeminiProvider(client, DEFAULT_GEMINI_MODEL)(
                    "Recommend bread", [{"id": 1, "name": "Hopia Mongo"}],
                ), [1])
