import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask
from sqlalchemy import func
from werkzeug.security import generate_password_hash

from auth_routes import auth_bp
from models import User


class AICustomerSessionTests(unittest.TestCase):
    def setUp(self):
        app = Flask(__name__)
        app.config.update(TESTING=True, SECRET_KEY="synthetic-session-key")
        app.register_blueprint(auth_bp)
        self.client = app.test_client()

        customer = SimpleNamespace(
            id=42, username="test-customer", email="test@example.invalid",
            first_name="Test", last_name="Customer", birthdate=None,
            profile_image_url=None, role="customer", is_active=True,
            password_hash=generate_password_hash("synthetic-password"),
        )
        query = Mock()
        query.filter.return_value.first.return_value = customer
        self.enterContext(patch("auth_routes.User", SimpleNamespace(
            query=query, role=User.role, username=User.username, email=User.email,
        )))
        self.enterContext(patch("auth_routes.db", SimpleNamespace(
            func=func, session=Mock(get=Mock(return_value=customer)),
        )))

    def login(self, password="synthetic-password"):
        return self.client.post("/api/auth/user/login", json={
            "identifier": "test-customer", "password": password,
        })

    def session_id(self):
        response = self.client.get("/api/auth/user/me")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["Cache-Control"], "no-store, private")
        return response.get_json()["ai_session_id"]

    def test_identifier_is_generated_and_rotates_on_each_successful_login(self):
        self.assertEqual(self.login().status_code, 200)
        original = self.session_id()
        self.assertRegex(original, r"^[A-Za-z0-9_-]{43}$")
        self.assertEqual(self.session_id(), original)

        self.assertEqual(self.login(password="invalid-password").status_code, 401)
        self.assertEqual(self.session_id(), original)
        self.assertEqual(self.login().status_code, 200)
        rotated = self.session_id()
        self.assertNotEqual(rotated, original)

        self.assertEqual(self.client.post("/api/auth/user/logout").status_code, 200)
        logged_out = self.client.get("/api/auth/user/me")
        self.assertEqual(logged_out.status_code, 401)
        self.assertNotIn("ai_session_id", logged_out.get_json())

        self.assertEqual(self.login().status_code, 200)
        self.assertNotIn(self.session_id(), (original, rotated))
