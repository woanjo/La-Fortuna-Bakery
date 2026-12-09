import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from flask import Flask
from sqlalchemy.exc import SQLAlchemyError

from ai_quota import quota_status
from ai_routes import ai_bp
from ai_transport import DEFAULT_MODEL, MAX_RESPONSE_BYTES
from test_ai_integration import PRODUCTS


ACCOUNT_ID = "1" * 32
TOKEN = "synthetic-api-token"
CREDENTIALS = {
    "CLOUDFLARE_ACCOUNT_ID": ACCOUNT_ID,
    "CLOUDFLARE_API_TOKEN": TOKEN,
}
ENABLED = dict(CREDENTIALS, AI_EXTERNAL_ENABLED="true")


class WorkersAIHTTPTests(unittest.TestCase):
    def setUp(self):
        self.connect = self.enterContext(patch("ai_transport.http.client.HTTPSConnection"))
        self.connection = self.connect.return_value
        self.response = MagicMock(status=200)
        self.response.headers.get_content_type.return_value = "application/json"
        self.connection.getresponse.return_value.__enter__.return_value = self.response
        self.set_inference({"product_ids": [1]})
        self.enterContext(patch("ai_routes.get_current_customer", return_value=SimpleNamespace(id=7)))
        self.enterContext(patch("ai_routes.load_active_products", return_value=PRODUCTS))
        self.context = self.enterContext(patch("ai_routes.load_customer_context", return_value=({}, [])))
        self.enterContext(patch("ai_routes.ai_rate_limiter.check", return_value=(True, 0)))
        self.reserve = self.enterContext(patch("ai_routes.DailyAIQuota.reserve", return_value=True))
        self.snapshot = self.enterContext(patch(
            "ai_routes.DailyAIQuota.snapshot", return_value=quota_status("available", 20),
        ))

    @staticmethod
    def client(environ):
        app = Flask(__name__)
        with patch.dict("os.environ", environ, clear=True):
            app.register_blueprint(ai_bp)
        return app.test_client()

    def set_inference(self, selection):
        self.response.read.return_value = json.dumps({
            "success": True,
            "result": {"response": selection},
        }).encode()

    @staticmethod
    def chat(client, message="Show me Hopia Mongo"):
        response = client.post("/api/ai/chat", json={"message": message})
        return response.status_code, response.get_json()

    def assert_fallback(self, client):
        status, body = self.chat(client)
        self.assertEqual(status, 200)
        self.assertEqual(body["mode"], "fallback")
        self.assertEqual(body["recommendations"][0]["product"]["id"], 1)

    def test_health_and_disabled_configuration(self):
        cases = [
            ({}, False, False, "fallback"),
            (CREDENTIALS, False, True, "fallback"),
            (dict(CREDENTIALS, AI_EXTERNAL_ENABLED="yes"), False, True, "fallback"),
            ({"AI_EXTERNAL_ENABLED": "true"}, True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_ACCOUNT_ID="bad/account"), True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_API_TOKEN="bad\ntoken"), True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_AI_MODEL="@cf/meta/../bad"), True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_AI_CONNECT_TIMEOUT="wrong"), True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_AI_RESPONSE_TIMEOUT="nan"), True, False, "fallback"),
            (dict(ENABLED, CLOUDFLARE_AI_RESPONSE_TIMEOUT="9"), True, False, "fallback"),
            (dict(ENABLED, AI_GLOBAL_DAILY_LIMIT="0"), True, True, "fallback"),
            (dict(ENABLED, AI_GLOBAL_DAILY_LIMIT="invalid"), True, True, "fallback"),
            (ENABLED, True, True, "cloudflare"),
        ]
        for environ, enabled, configured, mode in cases:
            with self.subTest(enabled=enabled, configured=configured, mode=mode):
                client = self.client(environ)
                response = client.get("/api/ai/health")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store, private")
                health = response.get_json()
                self.assertIs(health["external_enabled"], enabled)
                self.assertIs(health["provider_configured"], configured)
                self.assertIs(health["fallback_available"], True)
                self.assertEqual(health["mode"], mode)
                for value in (TOKEN, ACCOUNT_ID, DEFAULT_MODEL):
                    self.assertNotIn(value, response.get_data(as_text=True))
                if not enabled or not configured:
                    status, body = self.chat(client)
                    self.assertEqual((status, body["mode"]), (200, "catalog"))
                    self.assertEqual(body["catalog_products"][0]["id"], 1)
        self.connect.assert_not_called()
        self.reserve.assert_not_called()

    def test_usage_endpoint_reads_authenticated_customer_allowance_without_reserving(self):
        self.snapshot.return_value = quota_status("available", 13)
        response = self.client(ENABLED).get("/api/ai/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["daily_ai"], self.snapshot.return_value)
        self.snapshot.assert_called_once_with(7)
        self.reserve.assert_not_called()
        self.connect.assert_not_called()

    def test_usage_endpoint_requires_authentication(self):
        with patch("ai_routes.get_current_customer", return_value=None):
            self.assertEqual(self.client(ENABLED).get("/api/ai/usage").status_code, 401)
        self.snapshot.assert_not_called()

    def test_http_inference_and_public_payload(self):
        client = self.client(dict(
            ENABLED,
            CLOUDFLARE_AI_MODEL="@cf/meta/test-model",
            CLOUDFLARE_AI_CONNECT_TIMEOUT="1.5",
            CLOUDFLARE_AI_RESPONSE_TIMEOUT="5",
        ))
        extra_fields = {"customer_id": 7, "internal_notes": "private notes"}
        with patch("ai_routes.load_active_products", return_value=[dict(PRODUCTS[0], **extra_fields)]):
            status, body = self.chat(client)

        self.assertEqual(status, 200)
        self.assertEqual(body["mode"], "ai")
        self.assertEqual(body["recommendations"][0]["product"]["id"], 1)
        self.assertIn(PRODUCTS[0]["cross"], body["reply"])
        self.connect.assert_called_once_with("api.cloudflare.com", timeout=1.5)
        self.connection.sock.settimeout.assert_called_once_with(5)
        args, kwargs = self.connection.request.call_args
        self.assertEqual(args, ("POST", f"/client/v4/accounts/{ACCOUNT_ID}/ai/run/@cf/meta/test-model"))
        self.assertEqual(kwargs["headers"]["Authorization"], f"Bearer {TOKEN}")
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        payload = json.loads(kwargs["body"])
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        content = json.loads(payload["messages"][1]["content"])
        self.assertEqual(content, {
            "request": "Select Hopia Mongo.",
            "catalog": [{
                "id": 1, "name": "Hopia Mongo", "category": "Hopia",
                "description": PRODUCTS[0]["desc"], "ingredients": PRODUCTS[0]["ingredients"],
            }],
        })
        self.response.read.assert_called_once_with(MAX_RESPONSE_BYTES + 1)
        self.connection.close.assert_called_once()
        self.reserve.assert_called_once_with(7)

    def test_documented_text_response(self):
        self.set_inference('{"product_ids":[1]}')
        _, body = self.chat(self.client(ENABLED))
        self.assertEqual(body["mode"], "ai")

    def test_authentication_failure_unavailability_and_redirect(self):
        client = self.client(ENABLED)
        for status in (401, 403, 429, 503, 302):
            with self.subTest(status=status):
                self.response.status = status
                self.assert_fallback(client)
        self.assertEqual(self.connection.request.call_count, 5)
        self.assertEqual(self.connection.close.call_count, 5)
        self.response.read.assert_not_called()

    def test_connect_and_response_timeouts(self):
        client = self.client(ENABLED)
        def timeout():
            self.reserve.assert_called_once_with(7)
            raise TimeoutError

        self.connection.connect.side_effect = timeout
        self.assert_fallback(client)
        self.connection.request.assert_not_called()
        self.connection.connect.side_effect = None
        self.response.read.side_effect = TimeoutError
        self.assert_fallback(client)
        self.assertEqual(self.connection.close.call_count, 2)
        self.assertEqual(self.reserve.call_count, 2)

    def test_exhausted_quota_prevents_provider_and_preserves_local_results(self):
        self.reserve.return_value = False
        for state, remaining in (("customer_limit", 0), ("global_limit", 5)):
            with self.subTest(state=state):
                self.snapshot.return_value = quota_status(state, remaining)
                status, body = self.chat(self.client(ENABLED))
                self.assertEqual(status, 200)
                self.assertEqual(body["mode"], "fallback")
                self.assertEqual(body["recommendations"][0]["product"]["id"], 1)
                self.assertEqual(body["daily_ai"]["status"], state)
        self.connect.assert_not_called()

    def test_quota_storage_failure_prevents_provider_and_preserves_fallback(self):
        self.reserve.side_effect = SQLAlchemyError
        self.snapshot.side_effect = SQLAlchemyError
        status, body = self.chat(self.client(ENABLED))
        self.assertEqual(status, 200)
        self.assertEqual(body["mode"], "fallback")
        self.assertEqual(body["daily_ai"]["status"], "unavailable")
        self.connect.assert_not_called()

    def test_invalid_response_bodies(self):
        client = self.client(ENABLED)
        for data in (b"invalid", b"\xff", b"[]", b"{}", b'{"success":false}',
                     b'{"success":true,"result":{"response":"invalid"}}',
                     b" " * (MAX_RESPONSE_BYTES + 1)):
            with self.subTest(size=len(data)):
                self.response.read.return_value = data
                self.assert_fallback(client)

    def test_wrong_content_type(self):
        self.response.headers.get_content_type.return_value = "text/html"
        self.assert_fallback(self.client(ENABLED))
        self.response.read.assert_not_called()

    def test_product_outside_eligible_candidates_is_rejected(self):
        self.set_inference({"product_ids": [2, 999, True, "1"]})
        self.assert_fallback(self.client(ENABLED))

    def test_public_catalog_and_private_request_routing(self):
        client = self.client(ENABLED)

        profiles = [
            ({"bread_preferences": ["Hopia"]}, []),
            ({}, [1]),
            ({"allergens": ["Wheat"]}, []),
        ]

        for preferences, favorites in profiles:
            with self.subTest(preferences=preferences, favorites=favorites):
                self.context.return_value = preferences, favorites
                self.connect.reset_mock()
                self.reserve.reset_mock()

                status, body = self.chat(client)

                self.assertEqual((status, body["mode"]), (200, "ai"))
                self.assertEqual(body["catalog_products"][0]["id"], 1)
                self.assertEqual(body["recommendations"], [])
                self.assertIn("not personalized", body["reply"])
                self.connect.assert_called()
                self.reserve.assert_called_once()

        self.connect.reset_mock()
        self.reserve.reset_mock()

        self.context.return_value = {"allergens": ["Wheat"]}, []

        status, body = self.chat(client, "Recommend bread")
        self.assertEqual((status, body["mode"]), (200, "safety"))
        self.assertEqual(body["recommendations"], [])

        self.context.return_value = {}, []

        for message in (
            "Show me Hopia Mongo for test@example.invalid",
            "Do you sell pizza?",
        ):
            status, body = self.chat(client, message)
            self.assertEqual(status, 200)
            self.assertEqual(body["recommendations"], [])

        self.connect.assert_not_called()
        self.reserve.assert_not_called()
