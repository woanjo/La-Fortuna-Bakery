from datetime import datetime, timezone, date
import re

from flask import Blueprint, jsonify, request, session, current_app
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from werkzeug.security import (
    check_password_hash,
    generate_password_hash
)

from extensions import db
from models import User, AuditLog

auth_bp = Blueprint("auth", __name__, url_prefix="/api/auth")


# =====================================================
# SHARED USER SERIALIZATION
# =====================================================

def serialize_admin(user):
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "profile_image_url": user.profile_image_url,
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
        "profile_image_url": user.profile_image_url,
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

    # Profile photos must be hosted URLs.
    if "profile_image_url" in data:
        photo_url = data["profile_image_url"]

        if photo_url is not None:
            if not isinstance(photo_url, str):
                return jsonify({
                    "status": "error",
                    "message": "Invalid profile image URL."
                }), 400

            photo_url = photo_url.strip() or None

            if photo_url and (
                not photo_url.startswith("https://")
                and not photo_url.startswith("http://")
            ):
                return jsonify({
                    "status": "error",
                    "message": "Profile image must be an HTTP or HTTPS URL."
                }), 400

            if photo_url and len(photo_url) > 500:
                return jsonify({
                    "status": "error",
                    "message": "Profile image URL is too long."
                }), 400

        user.profile_image_url = photo_url

    try:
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

    # Terms acceptance
    if data.get("terms") is not True:
        return jsonify({
            "status": "error",
            "message": "You must accept the terms."
        }), 400

    # Field length validation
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

    # Username validation
    if not re.fullmatch(
        r"[A-Za-z0-9_.-]+", username
    ):
        return jsonify({
            "status": "error",
            "message": "Username may only contain letters, numbers, underscores, periods, and hyphens."
        }), 400

    # Email validation
    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+", email
    ):
        return jsonify({
            "status": "error",
            "message": "Please enter a valid email address."
        }), 400

    # Password validation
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

    # Birthdate validation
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
        # Check for existing accounts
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

        # Create customer account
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

@auth_bp.route("/user/me", methods=["GET"])
def customer_me():
    user = get_current_customer()

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    return jsonify({
        "status": "success",
        "user": serialize_customer(user)
    }), 200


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

@auth_bp.route("/user/dashboard", methods=["GET"])
def customer_dashboard():
    user = get_current_customer()
    if user is None:
        return jsonify({"status": "error", "message": "Customer login required."}), 401
    pref = user.preferences
    return jsonify({
        "status": "success",
        "user": serialize_customer(user),
        "preferences": {
            "allergens": [a.name for a in user.allergens],
            "avoided_ingredients": [i.name for i in user.avoided_ingredients],
            "bread_preferences": [b.name for b in user.bread_preferences],
            "primary_style": pref.primary_style if pref else None,
        },
        "favorite_ids": [f.product_id for f in user.favorites],
    }), 200
