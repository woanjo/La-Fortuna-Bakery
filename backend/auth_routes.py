from datetime import datetime, timezone, date
import re
from secrets import token_urlsafe

from flask import Blueprint, Response, jsonify, request, session, current_app, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from extensions import db
from image_storage import (
    ImageEncodingError, MAX_IMAGE_BYTES, PRODUCT_PATH, PROFILE_REFERENCE,
    claim_image, read_image, replace_profile_reference, store_image, validate_image,
)
from models import User, AuditLog

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


# =====================================================
# SHARED USER SERIALIZATION
# =====================================================

def profile_photo_url(user):
    photo = user.profile_image_url
    match = PROFILE_REFERENCE.fullmatch(photo or "")
    if match is None:
        return None if (photo or "").startswith("cloudinary:") else photo
    endpoint = "auth.admin_profile_photo" if user.role == "admin" else "auth.customer_profile_photo"
    return url_for(endpoint, version=match[1])


def serialize_admin(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "profile_image_url": profile_photo_url(user),
        "role": user.role
    }


def serialize_customer(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "birthdate": (
            user.birthdate.isoformat()
            if user.birthdate else None
        ),
        "profile_image_url": profile_photo_url(user),
        "role": user.role
    }


# =====================================================
# SESSION HELPERS
# =====================================================

def get_current_admin():
    user_id = session.get("user_id")

    if not user_id:
        return None

    user = db.session.get(User, user_id)

    if user is None or not user.is_active:
        session.clear()
        return None

    if user.role != "admin":
        return None

    return user


def get_current_customer():
    user_id = session.get("user_id")

    if not user_id:
        return None

    user = db.session.get(User, user_id)

    if user is None or not user.is_active:
        session.clear()
        return None

    if user.role != "customer":
        return None

    return user


# =====================================================
# ADMINISTRATOR LOGIN
# =====================================================

@auth_bp.route("/admin/login", methods=["POST"])
def admin_login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "Invalid request."
        }), 400

    identifier = data.get("username", "")
    password = data.get("password", "")
    remember_me = data.get("remember_me") is True

    if (
        not isinstance(identifier, str)
        or not isinstance(password, str)
        or not identifier.strip()
        or not password
    ):
        return jsonify({
            "status": "error",
            "message": "Username and password are required."
        }), 400

    identifier = identifier.strip().lower()

    user = User.query.filter(
        User.role == "admin",
        or_(
            db.func.lower(User.username) == identifier,
            db.func.lower(User.email) == identifier
        )
    ).first()

    if (
        user is None
        or not user.is_active
        or not check_password_hash(
            user.password_hash, password
        )
    ):
        return jsonify({
            "status": "error",
            "message": "Invalid login credentials."
        }), 401

    session.clear()
    session["user_id"] = user.id
    session["role"] = user.role
    session.permanent = remember_me

    return jsonify({
        "status": "success",
        "message": "Administrator login successful.",
        "user": serialize_admin(user)
    }), 200


# =====================================================
# ADMINISTRATOR SESSION
# =====================================================

@auth_bp.route("/me", methods=["GET"])
def current_user():
    user = get_current_admin()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Not authenticated."
        }), 401

    return jsonify({
        "status": "success",
        "user": serialize_admin(user)
    }), 200


# =====================================================
# ADMINISTRATOR PROFILE UPDATE
# =====================================================

def photo_tokens():
    return URLSafeTimedSerializer(current_app.secret_key, salt="admin-profile-photo")


def read_image_upload(*, admin=False):
    request.max_content_length = MAX_IMAGE_BYTES + 64 * 1024
    if request.content_length and request.content_length > request.max_content_length:
        raise RequestEntityTooLarge
    purpose = request.form.get("purpose") if admin else "profile"
    file = request.files.get("image")
    if purpose not in {"profile", "product"} or file is None:
        raise ValueError("Select an image and a valid upload purpose.")
    return purpose, validate_image(file, product=purpose == "product")


def lock_profile(user):
    db.session.scalar(select(User).where(User.id == user.id).with_for_update()
                      .execution_options(populate_existing=True))


@auth_bp.post("/admin/images")
def admin_upload_image():
    user = get_current_admin()
    if user is None:
        return jsonify(status="error", message="Administrator login required."), 401

    try:
        purpose, content = read_image_upload(admin=True)
        image_id = store_image(content, kind=purpose, owner_id=user.id, pending=True)
        db.session.commit()
    except RequestEntityTooLarge:
        return jsonify(status="error", message="Select an image no larger than 5 MB."), 413
    except ValueError as error:
        return jsonify(status="error", message=str(error)), 400
    except ImageEncodingError:
        current_app.logger.error("Image WebP encoding failed.")
        return jsonify(status="error", message="Image processing is temporarily unavailable."), 503
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", message="Image storage is temporarily unavailable."), 503

    if purpose == "profile":
        token = photo_tokens().dumps([user.id, f"db-image:{image_id}"])
        return jsonify(status="success", photo_token=token), 201
    return jsonify(status="success", image_url=PRODUCT_PATH + image_id), 201


@auth_bp.get("/admin/profile-photo/<version>")
def admin_profile_photo(version):
    user = get_current_admin()
    if user is None:
        return jsonify(status="error", message="Administrator login required."), 401
    return deliver_profile_photo(user, version)


def deliver_profile_photo(user, version):
    match = PROFILE_REFERENCE.fullmatch(user.profile_image_url or "")
    if match is None or match[1] != version:
        return jsonify(status="error", message="Profile photo not found."), 404
    try:
        content = read_image(version, kind="profile", owner_id=user.id)
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", message="Image storage is temporarily unavailable."), 503
    if content is None:
        return jsonify(status="error", message="Profile photo not found."), 404
    return Response(bytes(content), content_type="image/webp", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
    })


@auth_bp.route("/profile", methods=["PUT"])
def update_admin_profile():
    user = get_current_admin()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Administrator login required."
        }), 401

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON request body is required."
        }), 400

    full_name = data.get("full_name")
    username = data.get("username")
    email = data.get("email")

    if not all(isinstance(value, str) for value in (
        full_name, username, email
    )):
        return jsonify({
            "status": "error",
            "message": "Name, username, and email are required."
        }), 400

    full_name = full_name.strip()
    username = username.strip()
    email = email.strip().lower()

    if not full_name or not username or not email:
        return jsonify({
            "status": "error",
            "message": "Name, username, and email cannot be empty."
        }), 400

    if len(full_name) > 201:
        return jsonify({
            "status": "error",
            "message": "Full name is too long."
        }), 400

    if (
        len(username) > 80
        or any(character.isspace() for character in username)
    ):
        return jsonify({
            "status": "error",
            "message": "Username must be 80 characters or fewer and cannot contain spaces."
        }), 400

    if len(email) > 255 or not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        return jsonify({
            "status": "error",
            "message": "Please enter a valid email address."
        }), 400

    name_parts = full_name.split()
    first_name = name_parts[0]
    last_name = " ".join(name_parts[1:])

    if len(first_name) > 100 or len(last_name) > 100:
        return jsonify({
            "status": "error",
            "message": "First name or last name is too long."
        }), 400

    duplicate = User.query.filter(
        User.id != user.id,
        or_(
            db.func.lower(User.username) == username.lower(),
            db.func.lower(User.email) == email.lower()
        )
    ).first()

    if duplicate:
        return jsonify({
            "status": "error",
            "message": "That username or email is already being used by another account."
        }), 409

    try:
        if "profile_image_token" in data:
            token = data["profile_image_token"]
            if "profile_image_url" in data or not isinstance(token, str) or len(token) > 512:
                raise ValueError
            owner, reference = photo_tokens().loads(token, max_age=3600)
            match = PROFILE_REFERENCE.fullmatch(reference)
            if owner != user.id or match is None:
                raise ValueError
            lock_profile(user)
            claim_image(match[1], kind="profile", owner_id=user.id)
            replace_profile_reference(user, reference)
        elif "profile_image_url" in data:
            if data["profile_image_url"] is not None:
                raise ValueError
            lock_profile(user)
            replace_profile_reference(user, None)

        user.first_name = first_name
        user.last_name = last_name
        user.username = username
        user.email = email
        user.updated_at = datetime.now(timezone.utc)

        db.session.add(AuditLog(
            actor_id=user.id,
            action="UPDATE",
            entity_type="User",
            entity_id=str(user.id),
            details="Administrator profile updated."
        ))

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Administrator profile updated successfully.",
            "user": serialize_admin(user)
        }), 200

    except (BadData, ValueError, TypeError):
        db.session.rollback()
        return jsonify(status="error", message="Invalid photo upload. Select the image again."), 400
    except IntegrityError:
        db.session.rollback()

        return jsonify({
            "status": "error",
            "message": "That username or email is already in use."
        }), 409

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Administrator profile update failed."
        )

        return jsonify({
            "status": "error",
            "message": "Unable to save administrator profile."
        }), 500


# =====================================================
# ADMINISTRATOR LOGOUT
# =====================================================

@auth_bp.route("/logout", methods=["POST"])
def admin_logout():
    if get_current_admin() is None:
        return jsonify({
            "status": "error",
            "message": "Administrator login required."
        }), 401

    session.clear()

    return jsonify({
        "status": "success",
        "message": "Administrator logged out."
    }), 200


# =====================================================
# CUSTOMER REGISTRATION
# =====================================================

@auth_bp.route("/user/register", methods=["POST"])
def customer_register():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "Invalid request."
        }), 400

    fields = [
        "first_name",
        "last_name",
        "email",
        "username",
        "password",
        "birthdate"
    ]

    if not all(
        isinstance(data.get(field), str)
        for field in fields
    ):
        return jsonify({
            "status": "error",
            "message": "All required fields must be provided."
        }), 400

    first_name = data["first_name"].strip()
    last_name = data["last_name"].strip()
    email = data["email"].strip().lower()
    username = data["username"].strip()
    password = data["password"]

    if not all([
        first_name,
        last_name,
        email,
        username,
        password,
        data["birthdate"]
    ]):
        return jsonify({
            "status": "error",
            "message": "Please complete all required fields."
        }), 400

    if data.get("terms") is not True:
        return jsonify({
            "status": "error",
            "message": "You must accept the terms."
        }), 400

    if (
        len(first_name) > 100
        or len(last_name) > 100
        or len(email) > 255
        or len(username) > 80
    ):
        return jsonify({
            "status": "error",
            "message": "One or more fields are too long."
        }), 400

    if not re.fullmatch(
        r"[A-Za-z0-9_.-]+", username
    ):
        return jsonify({
            "status": "error",
            "message": "Username may only contain letters, numbers, underscores, periods, and hyphens."
        }), 400

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        return jsonify({
            "status": "error",
            "message": "Please enter a valid email address."
        }), 400

    if (
        len(password) < 8
        or len(password) > 128
        or not re.search(r"\d", password)
        or not re.search(r"[^A-Za-z0-9\s]", password)
    ):
        return jsonify({
            "status": "error",
            "message": "Password must contain 8 to 128 characters, including a number and a symbol."
        }), 400

    try:
        birthdate = date.fromisoformat(data["birthdate"])

        if birthdate > date.today():
            raise ValueError()

    except ValueError:
        return jsonify({
            "status": "error",
            "message": "Please enter a valid birthdate."
        }), 400

    try:
        duplicate = User.query.filter(
            or_(
                db.func.lower(User.username) == username.lower(),
                db.func.lower(User.email) == email
            )
        ).first()

        if duplicate:
            return jsonify({
                "status": "error",
                "message": "Username or email is already registered."
            }), 409

        customer = User(
            first_name=first_name,
            last_name=last_name,
            email=email,
            username=username,
            password_hash=generate_password_hash(password),
            birthdate=birthdate,
            role="customer",
            is_active=True
        )

        db.session.add(customer)
        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Account created successfully."
        }), 201

    except IntegrityError:
        db.session.rollback()

        return jsonify({
            "status": "error",
            "message": "Username or email is already registered."
        }), 409

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Customer registration failed."
        )

        return jsonify({
            "status": "error",
            "message": "Unable to create account. Please try again."
        }), 500


# =====================================================
# CUSTOMER LOGIN
# =====================================================

@auth_bp.route("/user/login", methods=["POST"])
def customer_login():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "Invalid request."
        }), 400

    identifier = data.get("identifier", "")
    password = data.get("password", "")
    remember_me = data.get("remember_me") is True

    if (
        not isinstance(identifier, str)
        or not isinstance(password, str)
        or not identifier.strip()
        or not password
        or len(identifier) > 255
        or len(password) > 128
    ):
        return jsonify({
            "status": "error",
            "message": "Valid username and password are required."
        }), 400

    identifier = identifier.strip().lower()

    try:
        user = User.query.filter(
            User.role == "customer",
            or_(
                db.func.lower(User.username) == identifier,
                db.func.lower(User.email) == identifier
            )
        ).first()

        if (
            user is None
            or not user.is_active
            or not check_password_hash(
                user.password_hash, password
            )
        ):
            return jsonify({
                "status": "error",
                "message": "Invalid login credentials."
            }), 401

        session.clear()
        session["user_id"] = user.id
        session["role"] = user.role
        session.permanent = remember_me

        session["ai_session_id"] = token_urlsafe(32)

        return jsonify({
            "status": "success",
            "message": "Customer login successful.",
            "user": serialize_customer(user)
        }), 200

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "Customer login failed."
        )

        return jsonify({
            "status": "error",
            "message": "Unable to sign in. Please try again."
        }), 500


# =====================================================
# CUSTOMER SESSION VERIFICATION
# =====================================================

@auth_bp.get("/user/profile-photo/<version>")
def customer_profile_photo(version):
    user = get_current_customer()
    if user is None:
        return jsonify(status="error", message="Customer login required."), 401
    return deliver_profile_photo(user, version)


@auth_bp.route("/user/profile-photo", methods=["PUT", "DELETE"])
def update_customer_profile_photo():
    user = get_current_customer()
    if user is None:
        return jsonify(status="error", message="Customer login required."), 401

    content = None
    if request.method == "PUT":
        try:
            _, content = read_image_upload()
        except RequestEntityTooLarge:
            return jsonify(status="error", message="Select an image no larger than 5 MB."), 413
        except ValueError as error:
            return jsonify(status="error", message=str(error)), 400
        except ImageEncodingError:
            current_app.logger.error("Image WebP encoding failed.")
            return jsonify(status="error", message="Image processing is temporarily unavailable."), 503
    try:
        lock_profile(user)
        reference = None
        if content is not None:
            image_id = store_image(content, kind="profile", owner_id=user.id, pending=False)
            reference = f"db-image:{image_id}"
        replace_profile_reference(user, reference)
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", message="Unable to save profile photo."), 500
    return jsonify(status="success", profile_image_url=profile_photo_url(user))


@auth_bp.route("/user/me", methods=["GET"])
def customer_me():
    user = get_current_customer()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    response = jsonify({
        "status": "success",
        "user": serialize_customer(user),
        "ai_session_id": session.get("ai_session_id")
    })

    response.headers["Cache-Control"] = "no-store, private"

    return response, 200


# =====================================================
# CUSTOMER LOGOUT
# =====================================================

@auth_bp.route("/user/logout", methods=["POST"])
def customer_logout():
    if get_current_customer() is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    session.clear()

    return jsonify({
        "status": "success",
        "message": "Customer logged out successfully."
    }), 200


# =====================================================
# BACKWARDS-COMPATIBLE ALIASES (Handled by user_routes.py)
# =====================================================

@auth_bp.route("/user/dashboard", methods=["GET"])
def legacy_customer_dashboard():
    from user_routes import customer_dashboard
    return customer_dashboard()


@auth_bp.route("/user/favorites/toggle", methods=["POST"])
def legacy_toggle_customer_favorite():
    from user_routes import toggle_customer_favorite
    return toggle_customer_favorite()
