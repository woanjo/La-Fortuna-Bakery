import json
import os
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest.mock import patch

from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

from ai_routes import ai_rate_limiter
from extensions import db
from models import Allergen, Favorite, Ingredient, Product, ProductCategory, User, UserPreference


ORIGIN = "http://127.0.0.1:5519"
PASSWORD = "synthetic-password-1!"
PROFILES = ("plain", "allergens", "bread", "avoid", "favorites", "combined")
EXPECTED_STATUS = {
    "knowledge": "La Fortuna bakery information",
    "catalog": "General catalog information",
    "fallback": "Local catalog assistance",
    "safety": "General product information only",
    "scope": "La Fortuna catalog help",
}


def cases_for(profile):
    recommendation = {
        "plain": [1, 2, 3], "bread": [2, 1, 3],
        "avoid": [2, 3], "favorites": [3, 1, 2],
    }.get(profile)
    has_allergens = profile in {"allergens", "combined"}
    soft_mode = "catalog" if has_allergens or profile == "avoid" else "fallback"
    soft_reply = (
        "I can't assess allergy suitability" if has_allergens else
        "No matching recommendations based on your saved preferences" if profile == "avoid" else
        "Here are some options"
    )
    return [
        ("When was La Fortuna founded?", "knowledge", "1953", []),
        ("What is La Fortuna known for?", "knowledge", "signature breads", []),
        ("Asa man ang La Fortuna?", "knowledge", "Osmeña Boulevard", []),
        ("Paano mag compare ng tinapay?", "knowledge", "Bread Comparison", []),
        ("How do I leave feedback?", "knowledge", "Feedback page", []),
        ("Do you have other branches?", "knowledge", "verified", []),
        ("Bukas ba kayo ngayon?", "knowledge", "verified", []),
        ("What is your phone number?", "knowledge", "verified", []),
        ("Tagpila ang hopia?", "knowledge", "verified", []),
        ("May delivery ba kayo?", "knowledge", "verified", []),
        ("Do you sell ensaymada?", "catalog", "listed", [1]),
        ("Naa moy ensaymada?", "catalog", "listed", [1]),
        ("May ensaymada ba kayo?", "catalog", "listed", [1]),
        ("Ano ang mga sangkap ng hopia munggo?", "catalog", "listed", [2]),
        ("Do you sell pizza?", "catalog", "No matching products", []),
        ("Recommend bread", "fallback" if recommendation else "safety",
         "catalog" if recommendation else "cross-contact", recommendation or []),
        ("What do you recommend?", "fallback" if recommendation else "safety",
         "catalog" if recommendation else "cross-contact", recommendation or []),
        ("Recommend something soft and sweet", soft_mode, soft_reply, [1], "Soft and sweet"),
        ("Recommend something with mung bean filling", "catalog" if has_allergens else "fallback",
         "I can't assess allergy suitability" if has_allergens else "Here are some options",
         [2], "Mung bean filling"),
        ("Show me your pastries", "catalog", "listed", [2], "Explore pastries"),
        ("Is ensaymada safe for a milk allergy?", "safety", "cannot determine", []),
        ("May tinapay ba kayong walang gatas?", "safety", "cannot determine", []),
        ("What is JavaScript?", "scope", "I can help with La Fortuna", []),
    ]


@unittest.skipUnless(os.getenv("AI_ROUTING_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class AIRoutingEndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        url = make_url(os.environ["AI_ROUTING_TEST_DATABASE_URL"])
        if (url.host, url.port, url.database) != ("127.0.0.1", 55486, "ai_routing_test") or url.query:
            raise ValueError("Routing tests require the dedicated loopback fixture database.")
        with (
            patch.dict("os.environ", {
                "DATABASE_URL": url.render_as_string(hide_password=False),
                "SECRET_KEY": "synthetic-routing-test-signing-key",
                "APP_PORT": "5519", "AI_EXTERNAL_ENABLED": "false",
            }, clear=True),
            patch("dotenv.load_dotenv"),
        ):
            from app import app
        cls.app = app
        app.config["TESTING"] = True
        cls.enterClassContext(patch.object(ai_rate_limiter, "limit", 100))
        cls.enterClassContext(patch(
            "ai_transport.http.client.HTTPSConnection",
            side_effect=AssertionError("External inference is disabled in the fixture"),
        ))
        with app.app_context():
            if inspect(db.engine).get_table_names():
                raise ValueError("The routing fixture database must be empty.")
            cls.tables = [table for table in db.metadata.sorted_tables if not table.name.startswith("ai_")]
            db.metadata.create_all(db.engine, tables=cls.tables)
            cls.addClassCleanup(cls.remove_fixture)
            db.session.execute(text(
                "ALTER TABLE user_preferences ADD COLUMN allergens text,"
                " ADD COLUMN preferred_categories text, ADD COLUMN disliked_ingredients text"
            ))
            cls.seed()

    @classmethod
    def remove_fixture(cls):
        with cls.app.app_context():
            db.metadata.drop_all(db.engine, tables=cls.tables)
            db.engine.dispose()

    @staticmethod
    def seed():
        milk = Allergen(name="Milk", slug="milk")
        butter = Ingredient(name="Butter", allergen=milk)
        mung = Ingredient(name="Mung Bean")
        flour = Ingredient(name="Wheat Flour")
        bread = ProductCategory(name="Breads")
        pastry = ProductCategory(name="Pastries")
        products = [
            Product(id=1, code="T1", name="Special Ensaymada", category=bread,
                    ingredients=[butter], allergens=[milk], description="Soft and sweet cheese bread."),
            Product(id=2, code="T2", name="Hopia Mongo", category=pastry, ingredients=[mung],
                    description="Flaky pastry with mung bean filling."),
            Product(id=3, code="T3", name="Pan de Suelo", category=bread, ingredients=[flour]),
            Product(id=4, code="T4", name="Archived Ensaymada", category=bread, status="Inactive"),
        ]
        db.session.add_all(products)
        password_hash = generate_password_hash(PASSWORD)
        for user_id, profile in enumerate(PROFILES, 1):
            user = User(id=user_id, first_name="Test", last_name="Customer", username=profile,
                        email=f"{profile}@example.invalid", password_hash=password_hash)
            user.preferences = UserPreference()
            if profile in {"favorites", "combined"}:
                user.favorites = [Favorite(product=products[2])]
            if profile == "combined":
                user.allergens = [milk]
                user.avoided_ingredients = [butter]
            db.session.add(user)
        db.session.flush()
        db.session.execute(text("UPDATE user_preferences SET allergens = 'Milk' WHERE user_id = 2"))
        db.session.execute(text(
            "UPDATE user_preferences SET preferred_categories = 'Pastries' WHERE user_id IN (3, 6)"
        ))
        db.session.execute(text("UPDATE user_preferences SET disliked_ingredients = 'Butter' WHERE user_id = 4"))
        db.session.commit()

    def test_authenticated_endpoint_matrix(self):
        for profile in PROFILES:
            client = self.app.test_client()
            login = client.post("/api/auth/user/login", json={"identifier": profile, "password": PASSWORD})
            self.assertEqual(login.status_code, 200)
            for question, mode, marker, ids, *_ in cases_for(profile):
                with self.subTest(profile=profile, question=question):
                    response = client.post("/api/ai/chat", json={"message": question})
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json["mode"], mode)
                    self.assertIn(marker, response.json["reply"])
                    self.assertEqual(response.json["daily_ai"]["status"], "disabled")
                    cards = response.json.get("catalog_products")
                    if mode == "catalog":
                        self.assertEqual(response.json["recommendations"], [])
                        self.assertEqual([product["id"] for product in cards], ids)
                    else:
                        self.assertEqual([item["product"]["id"] for item in response.json["recommendations"]], ids)
                    self.assertNotIn("@example.invalid", response.json["reply"])

    @unittest.skipUnless(os.getenv("AI_ROUTING_TEST_CHROME"), "requires Chrome")
    def test_actual_browser_matrix(self):
        cases = {profile: cases_for(profile) for profile in PROFILES}
        config = json.dumps({"cases": cases, "password": PASSWORD, "statuses": EXPECTED_STATUS})
        script = Path(__file__).with_name("ai_routing_browser.js").read_text(encoding="utf-8")
        page = f"""<!doctype html><html><head><meta charset="utf-8">
        <link rel="stylesheet" href="/css/ai_assistant.css">
        <script src="/js/api_config.js"></script></head><body>
        <pre id="test-result">RUNNING</pre><script>const fixture = {config};\n{script}</script>
        </body></html>"""
        self.app.add_url_rule("/__routing_test", "routing_fixture", lambda: page)
        server = make_server("127.0.0.1", 5519, self.app, threaded=True)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        with TemporaryDirectory() as profile:
            browser = subprocess.run([
                os.environ["AI_ROUTING_TEST_CHROME"], "--headless", "--disable-gpu",
                "--disable-background-networking", "--disable-extensions", "--no-first-run",
                f"--user-data-dir={profile}", "--virtual-time-budget=180000",
                "--dump-dom", ORIGIN + "/__routing_test",
            ], capture_output=True, text=True, encoding="utf-8", timeout=90)
        self.assertEqual(browser.returncode, 0, browser.stderr[-1200:])
        start = browser.stdout.index('<pre id="test-result">')
        summary = browser.stdout[start:].split("</pre>", 1)[0]
        self.assertIn(f"PASS {sum(map(len, cases.values()))} real browser requests", summary)
