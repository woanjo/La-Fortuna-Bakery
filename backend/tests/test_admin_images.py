import random
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from flask import Flask
from PIL import Image
from sqlalchemy import event
from werkzeug.security import generate_password_hash

from auth_routes import auth_bp
from deployment import configure_web
from extensions import db
from image_storage import MAX_IMAGE_BYTES, PROFILE_BYTES, PRODUCT_BYTES
from models import Allergen, ProductCategory, StoredImage, User
from product_routes import products_bp
from user_routes import user_bp


ORIGIN = "https://bakery.example.invalid"
CUSTOMER_PHOTO = "https://example.invalid/customer.png"
PROFILE = {"full_name": "Test Admin", "username": "admin1", "email": "admin1@example.invalid"}


class AdminImageTests(unittest.TestCase):
    def test_product_image_references_preserve_uploads_and_repair_legacy_names(self):
        from product_routes import product_image_url

        upload = "/api/products/images/" + "a" * 32
        hosted = "https://example.invalid/bread.webp"
        self.assertEqual(product_image_url(upload, "unrelated.png"), upload)
        self.assertEqual(product_image_url(hosted, None), hosted)
        with patch.dict("product_routes.LOCAL_IMAGE_NAMES", {"hopia.jpg": "Hopia.JPG"}, clear=True):
            self.assertEqual(product_image_url("images/HOPIA.jpg", None), "/img/Hopia.JPG")
            self.assertEqual(product_image_url("images/old-name.png", "Hopia.jpg"), "/img/Hopia.JPG")
            self.assertIsNone(product_image_url("images/not-in-repo.jpg", None))
            self.assertIsNone(product_image_url("javascript:alert(1)", "Hopia.jpg"))

    def setUp(self):
        app = Flask(__name__)
        app.config.update(TESTING=True, SECRET_KEY="image-test-key", SQLALCHEMY_DATABASE_URI="sqlite://")
        configure_web(app, {"APP_ENV": "production", "TRUSTED_FRONTEND_ORIGINS": ORIGIN}, Path("."))
        db.init_app(app)
        app.register_blueprint(auth_bp)
        app.register_blueprint(products_bp)
        app.register_blueprint(user_bp)
        self.enterContext(app.app_context())
        db.create_all()
        self.addCleanup(self.close_database)
        db.session.add_all([
            User(id=id_, username=username, email=f"{username}@example.invalid",
                 first_name="Test", last_name="User", role=role, password_hash="synthetic",
                 profile_image_url=CUSTOMER_PHOTO if role == "customer" else None)
            for id_, username, role in ((1, "admin1", "admin"), (2, "admin2", "admin"),
                                        (3, "customer", "customer"), (4, "other", "customer"))
        ])
        db.session.add(ProductCategory(id=1, name="Bread"))
        db.session.commit()
        self.app = app
        self.client = self.as_user(1)
        image = Image.new("RGB", (4, 4))
        exif = Image.Exif()
        exif[305] = "private fixture metadata"
        buffer = BytesIO()
        image.save(buffer, format="PNG", exif=exif)
        self.png = buffer.getvalue()

    @staticmethod
    def close_database():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()

    def as_user(self, user_id):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = user_id
        return client

    def upload(self, purpose, *, client=None, content=None, name="picture.png", origin=ORIGIN):
        return (client or self.client).post(
            "/api/auth/admin/images",
            headers={"Origin": origin},
            data={"purpose": purpose, "image": (BytesIO(self.png if content is None else content), name)},
        )

    def save_profile(self, fields, *, client=None, profile=PROFILE):
        return (client or self.client).put(
            "/api/auth/profile", json=profile | fields, headers={"Origin": ORIGIN}
        )

    def test_upload_requires_admin_and_trusted_origin(self):
        self.assertEqual(self.upload("profile", client=self.app.test_client()).status_code, 401)
        self.assertEqual(self.upload("product", client=self.as_user(3)).status_code, 401)
        self.assertEqual(self.upload("product", origin="https://other.example.invalid").status_code, 403)
        self.assertEqual(StoredImage.query.count(), 0)

    def test_invalid_data_and_oversize_are_rejected(self):
        for purpose, content, name in (
            ("profile", b"not a picture", "fake.png"),
            ("product", self.png, "mismatch.jpg"),
            ("product", self.png[:45], "truncated.png"),
            ("product", b"", "empty.png"),
            ("unknown", self.png, "picture.png"),
            ("product", b"x" * (MAX_IMAGE_BYTES + 1), "oversize.png"),
        ):
            with self.subTest(purpose=purpose, name=name):
                self.assertEqual(self.upload(purpose, content=content, name=name).status_code, 400)
        self.assertEqual(self.upload("product", content=b"x" * (MAX_IMAGE_BYTES + 70_000)).status_code, 413)
        self.assertEqual(StoredImage.query.count(), 0)

    def test_customer_upload_accepts_decoded_still_formats_and_browser_mime_variants(self):
        client = self.as_user(3)
        endpoint = "/api/auth/user/profile-photo"

        def send(data, mime):
            return client.put(endpoint, headers={"Origin": ORIGIN}, data={
                "image": (BytesIO(data), "portrait", mime),
            })

        for format, mime in (
            ("JPEG", "image/jpeg"), ("JPEG", "image/jpg"), ("PNG", "image/png"),
            ("PNG", "application/octet-stream"), ("WEBP", "image/webp"),
        ):
            with self.subTest(format=format, mime=mime):
                data = BytesIO()
                Image.new("RGB", (16, 16)).save(data, format=format)
                response = send(data.getvalue(), mime)
                self.assertEqual(response.status_code, 200, response.json)
                saved = client.get(response.json["profile_image_url"])
                self.assertEqual(saved.mimetype, "image/webp")
                with Image.open(BytesIO(saved.data)) as image:
                    image.load()
                    self.assertEqual(image.size, (16, 16))

        animation = BytesIO()
        Image.new("RGB", (16, 16)).save(animation, format="WEBP", save_all=True, append_images=[
            Image.new("RGB", (16, 16), "red"),
        ], duration=100)
        self.assertIn("still image", send(animation.getvalue(), "image/webp").json["message"])
        self.assertIn("declared image type", send(self.png, "image/jpeg").json["message"])
        self.assertEqual(send(b"fake", "application/octet-stream").status_code, 400)
        with patch.object(Image.Image, "save", side_effect=OSError("private encoder details")):
            failure = send(self.png, "image/png")
        self.assertEqual(failure.status_code, 503)
        self.assertNotIn("private encoder details", failure.json["message"])
        self.assertEqual(StoredImage.query.count(), 1)

    def test_private_photo_save_replace_remove_and_delivery(self):
        upload = self.upload("profile")
        self.assertEqual(upload.status_code, 201)
        self.assertNotIn("secure_url", upload.json)
        token = upload.json["photo_token"]
        other_admin = self.as_user(2)
        self.assertEqual(self.save_profile({"profile_image_token": token}, client=other_admin, profile={
            "full_name": "Other Admin", "username": "admin2", "email": "admin2@example.invalid",
        }).status_code, 400)
        photo = self.save_profile({"profile_image_token": token}).json["user"]["profile_image_url"]
        self.assertTrue(photo.startswith("/api/auth/admin/profile-photo/"))
        self.assertEqual(self.save_profile({"profile_image_token": token}).status_code, 400)
        response = self.client.get(photo)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "image/webp")
        with Image.open(BytesIO(response.data)) as image:
            self.assertFalse(image.getexif())
        self.assertIn("no-store", response.headers["Cache-Control"])
        for client, status in ((self.app.test_client(), 401), (self.as_user(3), 401), (other_admin, 404)):
            self.assertEqual(client.get(photo).status_code, status)
        self.assertEqual(self.client.get("/api/products/images/" + photo.rsplit("/", 1)[1]).status_code, 404)
        self.assertEqual(self.client.get("/api/auth/me").json["user"]["profile_image_url"], photo)
        replacement = self.upload("profile").json["photo_token"]
        new_photo = self.save_profile({"profile_image_token": replacement}).json["user"]["profile_image_url"]
        self.assertNotEqual(new_photo, photo)
        self.assertEqual(self.client.get(photo).status_code, 404)
        self.assertIsNone(db.session.get(StoredImage, photo.rsplit("/", 1)[1]))
        self.assertEqual(self.client.get(new_photo).status_code, 200)
        self.assertIsNone(self.save_profile({"profile_image_url": None}).json["user"]["profile_image_url"])
        self.assertEqual(self.client.get(new_photo).status_code, 404)
        self.assertEqual(self.as_user(3).get("/api/auth/user/me").json["user"]["profile_image_url"], CUSTOMER_PHOTO)

    def test_public_product_image_create_replace_remove(self):
        first = self.upload("product")
        self.assertEqual(first.status_code, 201)
        url = first.json["image_url"]
        self.assertTrue(url.startswith("/api/products/images/"))
        public = self.app.test_client()
        self.assertEqual(public.get(url).status_code, 404)
        created = self.client.post("/api/admin/products", headers={"Origin": ORIGIN}, json={
            "name": "Sample bread", "categoryId": 1, "image": url,
        })
        self.assertEqual(created.status_code, 201)
        route = f"/api/admin/products/{created.json['product']['id']}"
        self.assertEqual(public.get("/api/products").json["products"][0]["image"], url)
        self.assertEqual(public.get(url).mimetype, "image/webp")
        replacement = self.upload("product").json["image_url"]
        self.assertNotEqual(replacement, url)
        self.assertEqual(self.as_user(2).put(route, headers={"Origin": ORIGIN}, json={
            "image": replacement,
        }).status_code, 400)
        self.assertEqual(public.get(url).status_code, 200)
        self.assertEqual(self.client.put(route, headers={"Origin": ORIGIN}, json={
            "image": replacement,
        }).status_code, 200)
        self.assertEqual(public.get("/api/products").json["products"][0]["image"], replacement)
        self.assertEqual(public.get(url).status_code, 404)
        self.assertEqual(self.client.put(route, headers={"Origin": ORIGIN}, json={
            "image": None,
        }).status_code, 200)
        self.assertIsNone(public.get("/api/products").json["products"][0]["image"])
        self.assertEqual(public.get(replacement).status_code, 404)
        self.assertEqual(StoredImage.query.count(), 0)

    def test_large_images_are_compressed_and_listing_does_not_read_binary(self):
        image = Image.frombytes("RGB", (1200, 900), random.Random(42).randbytes(1200 * 900 * 3))
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        profile = self.upload("profile", content=buffer.getvalue()).json["photo_token"]
        self.save_profile({"profile_image_token": profile})
        product = self.upload("product", content=buffer.getvalue()).json["image_url"]
        self.assertEqual(self.client.post("/api/admin/products", headers={"Origin": ORIGIN}, json={
            "name": "Sample bread", "categoryId": 1, "image": product,
        }).status_code, 201)
        rows = {row.kind: len(row.content) for row in StoredImage.query.all()}
        self.assertLess(rows["profile"], PROFILE_BYTES)
        self.assertLess(rows["product"], PRODUCT_BYTES)
        statements = []

        def record(_connection, _cursor, statement, *_args):
            statements.append(statement)

        engine = db.engine
        event.listen(engine, "before_cursor_execute", record)
        try:
            self.assertEqual(self.client.get("/api/auth/me").status_code, 200)
            self.assertEqual(self.client.get("/api/admin/products").status_code, 200)
            self.assertEqual(self.app.test_client().get("/api/products").status_code, 200)
        finally:
            event.remove(engine, "before_cursor_execute", record)
        self.assertTrue(statements)
        self.assertFalse(any("stored_images" in query for query in statements))

    def test_customer_photo_persists_and_is_owner_only_after_sign_in(self):
        account = db.session.get(User, 3)
        account.password_hash = generate_password_hash("fixture-password")
        account.allergens = [Allergen(name="Milk", slug="milk")]
        db.session.commit()
        endpoint = "/api/auth/user/profile-photo"
        auth_headers = {"Origin": ORIGIN}

        def sign_in(client):
            response = client.post("/api/auth/user/login", headers=auth_headers, json={
                "identifier": "customer", "password": "fixture-password",
            })
            self.assertEqual(response.status_code, 200)
            return response.json["user"]["profile_image_url"]

        client = self.app.test_client()
        other = self.as_user(4)
        self.assertEqual(sign_in(client), CUSTOMER_PHOTO)

        def put_photo(target, content=self.png, headers=auth_headers):
            return target.put(endpoint, data={"image": (BytesIO(content), "portrait.png")}, headers=headers)

        self.assertEqual(put_photo(self.app.test_client()).status_code, 401)
        self.assertEqual(put_photo(self.client).status_code, 401)
        self.assertEqual(put_photo(client, headers={"Origin": "https://other.example.invalid"}).status_code, 403)
        self.assertEqual(put_photo(client, b"fake image").status_code, 400)
        self.assertEqual(StoredImage.query.count(), 0)
        self.assertEqual(other.delete(endpoint, headers=auth_headers).status_code, 200)

        photo = put_photo(client).json["profile_image_url"]
        self.assertTrue(photo.startswith(endpoint + "/"))
        db.session.remove()
        self.assertEqual(db.session.get(User, 3).profile_image_url, "db-image:" + photo.rsplit("/", 1)[1])
        dashboard = client.get("/api/user/dashboard").json
        self.assertEqual(dashboard["user"]["profile_image_url"], photo)
        self.assertEqual(dashboard["preferences"]["allergens"], ["Milk"])
        self.assertEqual(client.post("/api/auth/user/logout", headers=auth_headers).status_code, 200)
        for viewer, status in ((client, 401), (other, 404), (self.client, 401)):
            self.assertEqual(viewer.get(photo).status_code, status)
        client = self.app.test_client()
        self.assertEqual(sign_in(client), photo)
        self.assertIn("no-store", client.get(photo).headers["Cache-Control"])
        self.assertEqual(client.get(photo).mimetype, "image/webp")
        self.assertEqual(put_photo(client, b"bad replacement").status_code, 400)
        self.assertEqual(client.get("/api/auth/user/me").json["user"]["profile_image_url"], photo)
        replacement = put_photo(client).json["profile_image_url"]
        self.assertNotEqual(replacement, photo)
        self.assertEqual(client.get(photo).status_code, 404)
        self.assertEqual(client.get(replacement).status_code, 200)
        self.assertIsNone(client.delete(endpoint, headers=auth_headers).json["profile_image_url"])
        self.assertEqual(client.get(replacement).status_code, 404)
        self.assertIsNone(client.get("/api/user/dashboard").json["user"]["profile_image_url"])
