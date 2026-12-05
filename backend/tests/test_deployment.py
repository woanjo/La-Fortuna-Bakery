import unittest
from pathlib import Path
from smtplib import SMTPAuthenticationError
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from flask import Flask, session
from sqlalchemy import func
from werkzeug.security import generate_password_hash

from auth_routes import auth_bp
from deployment import configure_web
from models import User
from user_routes import user_bp


ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://bakery.example"
PRODUCTION = {"APP_ENV": "production", "TRUSTED_FRONTEND_ORIGINS": ORIGIN}


class DeploymentTests(unittest.TestCase):
    def make_app(self, environ, root=ROOT):
        app = Flask(__name__, static_folder=None)
        app.config["SECRET_KEY"] = "synthetic-test-signing-key"
        configure_web(app, environ, root)

        @app.post("/api/test-session")
        def test_session():
            session["test"] = True
            return "", 204

        return app

    def test_development_origins_and_port(self):
        app = self.make_app({"PORT": "5100", "APP_DEBUG": "true"})
        self.assertEqual(app.config["APP_HOST"], "127.0.0.1")
        self.assertEqual(app.config["APP_PORT"], 5100)
        self.assertTrue(app.debug)
        client = app.test_client()
        for origin in ("http://127.0.0.1:5500", "http://localhost:5100"):
            response = client.post("/api/test-session", headers={"Origin": origin})
            self.assertEqual(response.status_code, 204)
            self.assertEqual(response.headers["Access-Control-Allow-Origin"], origin)
            self.assertNotIn("Secure", response.headers["Set-Cookie"])
        denied = client.post("/api/test-session", headers={"Origin": "null"})
        self.assertEqual(denied.status_code, 403)

    def test_production_cors_csrf_cookies_and_cache(self):
        app = self.make_app(dict(PRODUCTION, APP_DEBUG="true"))
        self.assertFalse(app.debug)
        client = app.test_client()
        for headers in ({}, {"Origin": "null"}, {"Origin": "https://other.example"}):
            denied = client.post("/api/test-session", headers=headers, base_url=ORIGIN)
            self.assertEqual(denied.status_code, 403)
            self.assertNotIn("Access-Control-Allow-Origin", denied.headers)
            self.assertNotIn("Set-Cookie", denied.headers)

        accepted = client.post("/api/test-session", headers={"Origin": ORIGIN}, base_url=ORIGIN)
        self.assertEqual(accepted.status_code, 204)
        self.assertEqual(accepted.headers["Access-Control-Allow-Origin"], ORIGIN)
        self.assertEqual(accepted.headers["Access-Control-Allow-Credentials"], "true")
        self.assertEqual(accepted.headers["Cache-Control"], "no-store, private")
        for attribute in ("Secure", "HttpOnly", "SameSite=Lax"):
            self.assertIn(attribute, accepted.headers["Set-Cookie"])

        preflight = client.options("/api/test-session", headers={
            "Origin": ORIGIN, "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type",
        })
        self.assertEqual(preflight.status_code, 200)
        self.assertIn("POST", preflight.headers["Access-Control-Allow-Methods"])

    def test_requires_explicit_https_production_origins(self):
        for origin in ("", "http://localhost:5500"):
            with self.subTest(origin=origin), self.assertRaises(RuntimeError):
                self.make_app(dict(PRODUCTION, TRUSTED_FRONTEND_ORIGINS=origin))

    def test_frontend_files_are_allowlisted(self):
        client = self.make_app(PRODUCTION).test_client()
        self.assertEqual(client.get("/").location, "/User/index.html")
        for url in ("/User/index.html", "/ADMIN/login.html", "/js/api_config.js", "/css/index.css"):
            with self.subTest(url=url), client.get(url) as response:
                self.assertEqual(response.status_code, 200)
        for url in ("/backend/app.py", "/backend/.env", "/.git/config", "/js/../backend/app.py", "/README.md"):
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code, 404)

    def test_symlink_outside_asset_directory_is_blocked(self):
        with TemporaryDirectory() as workspace:
            root = Path(workspace).resolve()
            (root / "js").mkdir()
            (root / "private.js").write_text("hidden", encoding="utf-8")
            try:
                (root / "js" / "public.js").symlink_to(root / "private.js")
            except OSError:
                self.skipTest("Creating symlinks requires privileges on this host.")
            client = self.make_app(PRODUCTION, root).test_client()
            self.assertEqual(client.get("/js/public.js").status_code, 404)

    def test_api_only_mode(self):
        client = self.make_app(dict(PRODUCTION, SERVE_FRONTEND="false")).test_client()
        self.assertEqual(client.get("/User/index.html").status_code, 404)

    def test_production_exceptions_are_redacted(self):
        app = self.make_app(PRODUCTION)

        @app.get("/api/test-error")
        def test_error():
            raise RuntimeError("synthetic private data")

        with self.assertLogs(app.logger, "ERROR") as logs:
            response = app.test_client().get("/api/test-error")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("synthetic private data", response.get_data(as_text=True))
        self.assertIn("Application operation failed.", logs.output[0])
        self.assertNotIn("synthetic private data", logs.output[0])

    def test_customer_and_admin_login_on_the_production_origin(self):
        app = self.make_app(PRODUCTION)
        app.register_blueprint(auth_bp)
        password = "Synthetic-password1!"
        account = SimpleNamespace(
            id=31, email="account@example.invalid", username="account",
            first_name="Test", last_name="Account", birthdate=None,
            profile_image_url=None, is_active=True, password_hash=generate_password_hash(password),
        )
        query = Mock()
        query.filter.return_value.first.return_value = account
        with (
            patch("auth_routes.User", SimpleNamespace(
                query=query, role=User.role, username=User.username, email=User.email,
            )),
            patch("auth_routes.db", SimpleNamespace(
                session=Mock(get=Mock(return_value=account)), func=func,
            )),
        ):
            for role, path, field, me in (
                ("admin", "admin/login", "username", "me"),
                ("customer", "user/login", "identifier", "user/me"),
            ):
                with self.subTest(role=role):
                    account.role = role
                    client = app.test_client()
                    login = client.post("/api/auth/" + path, base_url=ORIGIN,
                                        headers={"Origin": ORIGIN},
                                        json={field: account.username, "password": password})
                    self.assertEqual(login.status_code, 200)
                    self.assertIn("Secure", login.headers["Set-Cookie"])
                    verified = client.get("/api/auth/" + me, base_url=ORIGIN)
                    self.assertEqual(verified.status_code, 200)
                    self.assertEqual(verified.json["user"]["role"], role)

    def test_existing_brevo_flow_with_mocked_email_and_data(self):
        app = self.make_app(PRODUCTION)
        app.register_blueprint(user_bp)
        customer = SimpleNamespace(
            id=31, is_active=True, email="customer@example.invalid",
            first_name="Test", role="customer",
            password_hash=generate_password_hash("Old-password1"),
        )
        query = Mock()
        query.filter.return_value.first.return_value = customer
        db_session = Mock()
        db_session.get.return_value = customer
        config = {
            "BREVO_SMTP_LOGIN": "synthetic-login", "BREVO_SMTP_KEY": "synthetic-key",
            "BREVO_SENDER_EMAIL": "sender@example.invalid", "BREVO_SMTP_PORT": "587",
        }
        with (
            patch("user_routes.User", SimpleNamespace(query=query, role=User.role, email=User.email)),
            patch("user_routes.db", SimpleNamespace(session=db_session, func=func)),
            patch.dict("os.environ", config, clear=True),
            patch("user_routes.secrets.randbelow", return_value=123456),
            patch("user_routes.smtplib.SMTP") as smtp,
        ):
            client = app.test_client()

            def post(endpoint, data):
                return client.post("/api/user/" + endpoint, json=data, headers={"Origin": ORIGIN})

            start = post("forgot-password", {"email": customer.email})
            self.assertEqual(start.status_code, 200)
            mail = smtp.return_value.__enter__.return_value
            mail.login.assert_called_once_with(config["BREVO_SMTP_LOGIN"], config["BREVO_SMTP_KEY"])
            mail.starttls.assert_called_once()
            mail.send_message.assert_called_once()
            verified = post("verify-reset-code", {
                "challenge_token": start.json["challenge_token"], "code": "123456",
            })
            self.assertEqual(verified.status_code, 200)
            result = post("reset-password", {
                "reset_token": verified.json["reset_token"], "new_password": "New-password1!",
            })
            self.assertEqual(result.status_code, 200)
            db_session.commit.assert_called_once()

    def test_brevo_errors_keep_only_diagnostic_categories_in_server_logs(self):
        app = self.make_app(PRODUCTION)
        app.register_blueprint(user_bp)
        customer = SimpleNamespace(
            is_active=True, email="customer@example.invalid", first_name="Test",
        )
        query = Mock()
        query.filter.return_value.first.return_value = customer
        with (
            patch("user_routes.User", SimpleNamespace(query=query, role=User.role, email=User.email)),
            patch("user_routes.db", SimpleNamespace(func=func)),
            patch("user_routes._send_brevo_otp_email") as send,
        ):
            client = app.test_client()
            marker = "synthetic private SMTP detail"
            for error in (SMTPAuthenticationError(535, marker.encode()), TimeoutError(marker)):
                with self.subTest(error_type=type(error).__name__):
                    send.side_effect = error
                    with self.assertLogs(app.logger, "ERROR") as logs:
                        response = client.post("/api/user/forgot-password", headers={"Origin": ORIGIN},
                                               json={"email": customer.email})
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.json, {
                        "status": "error",
                        "message": "Unable to send the verification code right now. Please try again.",
                    })
                    self.assertIn(type(error).__name__, logs.output[0])
                    self.assertNotIn(marker, logs.output[0])
