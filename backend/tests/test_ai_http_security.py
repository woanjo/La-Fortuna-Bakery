import unittest

from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask

from ai_routes import ai_bp
from ai_rate_limit import SlidingWindowRateLimiter


class AIHTTPSecurityTests(unittest.TestCase):

    def setUp(self):
        self.app = Flask(__name__)
        self.app.config["TESTING"] = True

        self.app.register_blueprint(ai_bp)

        self.client = self.app.test_client()

        self.customer = SimpleNamespace(id=1)

        self.auth = patch(
            "ai_routes.get_current_customer",
            return_value=self.customer,
        ).start()

        self.catalog = patch(
            "ai_routes.load_active_products",
            return_value=[],
        ).start()

        self.preferences = patch(
            "ai_routes.load_customer_context",
            return_value=({}, []),
        ).start()

        self.limiter = SlidingWindowRateLimiter(
            limit=10,
            window_seconds=60,
            clock=lambda: 100.0,
        )

        patch(
            "ai_routes.ai_rate_limiter",
            self.limiter,
        ).start()

        self.addCleanup(patch.stopall)

    def send_message(self, message="Recommend bread", **kwargs):
        return self.client.post(
            "/api/ai/chat",
            json={"message": message},
            **kwargs,
        )

    def test_authenticated_request(self):
        response = self.send_message()

        self.assertEqual(response.status_code, 200)

    def test_unauthenticated_request(self):
        self.auth.return_value = None

        response = self.send_message()

        self.assertEqual(response.status_code, 401)
        self.catalog.assert_not_called()

    def test_allowed_frontend_origin(self):
        response = self.send_message(
            headers={
                "Origin": "http://127.0.0.1:5500"
            }
        )

        self.assertEqual(response.status_code, 200)

    def test_localhost_origin(self):
        response = self.send_message(
            headers={
                "Origin": "http://localhost:5500"
            }
        )

        self.assertEqual(response.status_code, 200)

    def test_unapproved_origin(self):
        response = self.send_message(
            headers={
                "Origin": "https://example.invalid"
            }
        )

        self.assertEqual(response.status_code, 403)
        self.auth.assert_not_called()
        self.catalog.assert_not_called()

    def test_configured_origin_replaces_local_defaults(self):
        self.app.config["TRUSTED_FRONTEND_ORIGINS"] = ("https://frontend.example",)
        allowed = self.send_message(headers={"Origin": "https://frontend.example"})
        self.assertEqual(allowed.status_code, 200)

        for origin in ("http://127.0.0.1:5500", "https://frontend.example.invalid"):
            with self.subTest(origin=origin):
                response = self.send_message(headers={"Origin": origin})
                self.assertEqual(response.status_code, 403)

        self.catalog.assert_called_once()

    def test_null_origin_rejected(self):
        response = self.send_message(
            headers={"Origin": "null"}
        )

        self.assertEqual(response.status_code, 403)

    def test_empty_message(self):
        response = self.send_message("")

        self.assertEqual(response.status_code, 400)
        self.catalog.assert_not_called()

    def test_oversized_message(self):
        response = self.send_message("a" * 501)

        self.assertEqual(response.status_code, 400)

    def test_oversized_request(self):
        response = self.send_message("a" * 9000)

        self.assertEqual(response.status_code, 413)
        self.catalog.assert_not_called()

    def test_invalid_content_type(self):
        response = self.client.post(
            "/api/ai/chat",
            data="Recommend bread",
            content_type="text/plain",
        )

        self.assertEqual(response.status_code, 415)

    def test_malformed_json(self):
        response = self.client.post(
            "/api/ai/chat",
            data="{invalid",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_json_structure(self):
        response = self.client.post(
            "/api/ai/chat",
            json=["Recommend bread"],
        )

        self.assertEqual(response.status_code, 400)

    def test_rate_limit_http_response(self):
        for _ in range(10):
            response = self.send_message()
            self.assertEqual(response.status_code, 200)

        response = self.send_message()

        self.assertEqual(response.status_code, 429)
        self.assertEqual(
            response.headers["Retry-After"],
            "60",
        )

        self.assertEqual(self.catalog.call_count, 10)

    def test_customer_rate_limit_isolation(self):
        for _ in range(10):
            self.send_message()

        self.assertEqual(
            self.send_message().status_code,
            429,
        )

        self.auth.return_value = SimpleNamespace(id=2)

        self.assertEqual(
            self.send_message().status_code,
            200,
        )

    def test_response_cache_protection(self):
        response = self.send_message()

        self.assertIn(
            "no-store",
            response.headers["Cache-Control"],
        )

        self.assertEqual(
            response.headers["X-Content-Type-Options"],
            "nosniff",
        )

    def test_error_response_cache_protection(self):
        self.auth.return_value = None

        response = self.send_message()

        self.assertEqual(response.status_code, 401)

        self.assertIn(
            "no-store",
            response.headers["Cache-Control"],
        )

    def test_internal_error_details_not_exposed(self):
        self.catalog.side_effect = ValueError(
            "Synthetic private internal information"
        )

        response = self.send_message()

        self.assertEqual(response.status_code, 400)

        self.assertNotIn(
            "Synthetic private internal information",
            response.get_data(as_text=True),
        )


if __name__ == "__main__":
    unittest.main()
