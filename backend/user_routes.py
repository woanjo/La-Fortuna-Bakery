import json
import os
import re
import secrets
import smtplib
from datetime import date, datetime, timezone
from email.message import EmailMessage

from flask import Blueprint, current_app, jsonify, request, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from auth_routes import get_current_customer, serialize_customer
from extensions import db
from models import AuditLog, User

user_bp = Blueprint("user", __name__, url_prefix="/api/user")

ONBOARDING_DIETARY_GOALS = [
    {"id": "low_calorie", "label": "Low Calorie", "desc": "Prioritize lighter breads with fewer calories"},
    {"id": "low_sugar", "label": "Low Sugar", "desc": "Minimize added and total sugars per portion"},
    {"id": "high_protein", "label": "High Protein", "desc": "Boost breads higher in protein content"},
    {"id": "high_fiber", "label": "High Fiber", "desc": "Favor whole-grain and fiber-rich options"},
    {"id": "low_fat", "label": "Low Fat", "desc": "Keep total fat content on the lower side"},
    {"id": "low_sodium", "label": "Low Sodium", "desc": "Limit sodium levels per serving"},
]


# =====================================================
# CUSTOMER DASHBOARD SUMMARY
# =====================================================

@user_bp.route("/dashboard", methods=["GET"])
def customer_dashboard():
    user = get_current_customer()
    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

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


# =====================================================
# CUSTOMER FAVORITES TOGGLE
# =====================================================

@user_bp.route("/favorites/toggle", methods=["POST"])
def toggle_customer_favorite():
    user = get_current_customer()
    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "Invalid request."
        }), 400

    try:
        product_id = int(data.get("product_id"))
    except (TypeError, ValueError):
        return jsonify({
            "status": "error",
            "message": "A valid product_id is required."
        }), 400

    FavoriteModel = User.favorites.property.mapper.class_

    try:
        existing = FavoriteModel.query.filter_by(
            user_id=user.id,
            product_id=product_id
        ).first()

        if existing:
            db.session.delete(existing)
            favorited = False
        else:
            db.session.add(FavoriteModel(
                user_id=user.id,
                product_id=product_id
            ))
            favorited = True

        db.session.commit()

        return jsonify({
            "status": "success",
            "favorited": favorited,
            "product_id": product_id,
            "favorite_ids": [f.product_id for f in user.favorites],
        }), 200

    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Failed to toggle customer favorite.")
        return jsonify({
            "status": "error",
            "message": "Unable to update favorites."
        }), 500


# =====================================================
# ONBOARDING & DIETARY PREFERENCES HELPERS
# =====================================================

def _ensure_preferences_schema():
    """Inspect public.user_preferences and ensure required preference columns exist."""
    cols = db.session.execute(
        text("""
            SELECT column_name, data_type, udt_name, is_nullable, column_default
            FROM information_schema.columns
            WHERE table_schema = 'public' AND table_name = 'user_preferences'
        """)
    ).fetchall()

    if not cols:
        db.session.execute(
            text("""
                CREATE TABLE IF NOT EXISTS public.user_preferences (
                    user_id INTEGER PRIMARY KEY,
                    allergens TEXT[] DEFAULT '{}',
                    dietary_goals TEXT[] DEFAULT '{}',
                    preferred_categories TEXT[] DEFAULT '{}',
                    disliked_ingredients TEXT[] DEFAULT '{}',
                    onboarding_completed BOOLEAN DEFAULT FALSE,
                    updated_at TIMESTAMP DEFAULT NOW()
                )
            """)
        )
        db.session.commit()
        return {
            "user_id": {"data_type": "integer", "udt_name": "int4", "nullable": False, "default": None},
            "allergens": {"data_type": "ARRAY", "udt_name": "_text", "nullable": True, "default": "'{}'"},
            "dietary_goals": {"data_type": "ARRAY", "udt_name": "_text", "nullable": True, "default": "'{}'"},
            "preferred_categories": {"data_type": "ARRAY", "udt_name": "_text", "nullable": True, "default": "'{}'"},
            "disliked_ingredients": {"data_type": "ARRAY", "udt_name": "_text", "nullable": True, "default": "'{}'"},
            "onboarding_completed": {"data_type": "boolean", "udt_name": "bool", "nullable": True, "default": "false"},
            "updated_at": {"data_type": "timestamp without time zone", "udt_name": "timestamp", "nullable": True, "default": "now()"},
        }

    col_info = {
        row[0]: {
            "data_type": row[1],
            "udt_name": row[2],
            "nullable": row[3] == "YES",
            "default": row[4],
        }
        for row in cols
    }

    expected_columns = {
        "allergens": ("TEXT[] DEFAULT '{}'", "ARRAY", "_text"),
        "dietary_goals": ("TEXT[] DEFAULT '{}'", "ARRAY", "_text"),
        "preferred_categories": ("TEXT[] DEFAULT '{}'", "ARRAY", "_text"),
        "disliked_ingredients": ("TEXT[] DEFAULT '{}'", "ARRAY", "_text"),
        "onboarding_completed": ("BOOLEAN DEFAULT FALSE", "boolean", "bool"),
    }

    added = False
    for col_name, (col_def, dtype, udt) in expected_columns.items():
        if col_name not in col_info and not (
            (col_name == "preferred_categories" and "bread_preferences" in col_info)
            or (col_name == "disliked_ingredients" and "avoided_ingredients" in col_info)
        ):
            db.session.execute(
                text(f"ALTER TABLE public.user_preferences ADD COLUMN IF NOT EXISTS {col_name} {col_def}")
            )
            col_info[col_name] = {"data_type": dtype, "udt_name": udt, "nullable": True, "default": None}
            added = True

    if added:
        db.session.commit()

    return col_info


def _pick_column(col_info, candidates):
    """Return the first matching column name present in col_info."""
    for name in candidates:
        if name in col_info:
            return name
    return None


def _bind_list_param(param_name, values, meta):
    """Return (SQL expression, bound Python value) matching the exact PostgreSQL column type."""
    data_type = meta["data_type"]
    udt_name = meta["udt_name"]

    if data_type == "ARRAY":
        base_type = udt_name[1:] if udt_name.startswith("_") else "text"
        return f"CAST(:{param_name} AS {base_type}[])", values
    if data_type in ("json", "jsonb"):
        return f"CAST(:{param_name} AS {data_type})", json.dumps(values)
    return f":{param_name}", ", ".join(values)


def _deserialize_pref_list(raw_val):
    """Normalize stored PostgreSQL ARRAY, JSONB, or comma-separated text back into a Python list."""
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return [str(x).strip() for x in raw_val if str(x).strip()]
    if isinstance(raw_val, str):
        text_val = raw_val.strip()
        if text_val.startswith("["):
            try:
                parsed = json.loads(text_val)
                return [str(x).strip() for x in parsed if str(x).strip()]
            except Exception:
                pass
        return [x.strip() for x in text_val.split(",") if x.strip()]
    return []


# =====================================================
# CUSTOMER ONBOARDING & DIETARY PREFERENCES
# =====================================================

@user_bp.route("/preferences", methods=["GET", "POST"])
def user_preferences():
    """Load or save a customer's first-time onboarding and dietary preferences."""
    user = get_current_customer()
    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    user_id = user.id

    try:
        col_info = _ensure_preferences_schema()

        allergens_col = _pick_column(col_info, ["allergens", "dietary_allergens"])
        goals_col = _pick_column(col_info, ["dietary_goals", "nutrition_goals", "health_goals"])
        cats_col = _pick_column(col_info, ["preferred_categories", "bread_preferences"])
        avoided_col = _pick_column(col_info, ["disliked_ingredients", "avoided_ingredients"])
        onboard_col = _pick_column(col_info, ["onboarding_completed"])

        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            allergens = [str(x).strip() for x in data.get("allergens", []) if str(x).strip()]
            dietary_goals = [str(x).strip() for x in data.get("dietary_goals", []) if str(x).strip()]
            bread_preferences = [str(x).strip() for x in data.get("bread_preferences", []) if str(x).strip()]
            avoided_ingredients = [str(x).strip() for x in data.get("avoided_ingredients", []) if str(x).strip()]
            onboarding_completed = bool(data.get("onboarding_completed", True))

            field_specs = [
                (allergens_col, "allergens", allergens),
                (goals_col, "goals", dietary_goals),
                (cats_col, "categories", bread_preferences),
                (avoided_col, "avoided", avoided_ingredients),
            ]

            params = {"uid": user_id}
            insert_cols = ["user_id"]
            insert_vals = [":uid"]
            update_sets = []
            handled_cols = {"user_id"}

            for col_name, param_name, values in field_specs:
                if not col_name:
                    continue
                sql_expr, bound_val = _bind_list_param(param_name, values, col_info[col_name])
                params[param_name] = bound_val
                insert_cols.append(col_name)
                insert_vals.append(sql_expr)
                update_sets.append(f"{col_name} = {sql_expr}")
                handled_cols.add(col_name)

            if onboard_col:
                params["completed"] = onboarding_completed
                insert_cols.append(onboard_col)
                insert_vals.append(":completed")
                update_sets.append(f"{onboard_col} = :completed")
                handled_cols.add(onboard_col)

            if "updated_at" in col_info:
                insert_cols.append("updated_at")
                insert_vals.append("NOW()")
                update_sets.append("updated_at = NOW()")
                handled_cols.add("updated_at")

            if "created_at" in col_info:
                insert_cols.append("created_at")
                insert_vals.append("NOW()")
                handled_cols.add("created_at")

            for extra_col, meta in col_info.items():
                if extra_col in handled_cols or meta["nullable"] or meta["default"] is not None:
                    continue
                dtype = meta["data_type"]
                if dtype == "ARRAY":
                    base_type = meta["udt_name"][1:] if meta["udt_name"].startswith("_") else "text"
                    insert_cols.append(extra_col)
                    insert_vals.append(f"CAST('{{}}' AS {base_type}[])")
                elif dtype in ("json", "jsonb"):
                    insert_cols.append(extra_col)
                    insert_vals.append(f"CAST('[]' AS {dtype})")
                elif dtype == "boolean":
                    insert_cols.append(extra_col)
                    insert_vals.append("FALSE")
                elif dtype in ("integer", "bigint", "smallint", "numeric", "real", "double precision"):
                    insert_cols.append(extra_col)
                    insert_vals.append("0")
                elif "timestamp" in dtype or dtype == "date":
                    insert_cols.append(extra_col)
                    insert_vals.append("NOW()")
                else:
                    insert_cols.append(extra_col)
                    insert_vals.append("''")

            existing = db.session.execute(
                text("SELECT 1 FROM public.user_preferences WHERE user_id = :uid LIMIT 1"),
                {"uid": user_id},
            ).fetchone()

            if existing:
                db.session.execute(
                    text(f"""
                        UPDATE public.user_preferences
                        SET {", ".join(update_sets)}
                        WHERE user_id = :uid
                    """),
                    params,
                )
            else:
                db.session.execute(
                    text(f"""
                        INSERT INTO public.user_preferences ({", ".join(insert_cols)})
                        VALUES ({", ".join(insert_vals)})
                    """),
                    params,
                )

            db.session.commit()

            return jsonify({
                "status": "success",
                "message": "Preferences saved.",
                "preferences": {
                    "allergens": allergens,
                    "dietary_goals": dietary_goals,
                    "bread_preferences": bread_preferences,
                    "avoided_ingredients": avoided_ingredients,
                    "onboarding_completed": onboarding_completed,
                },
            }), 200

        select_cols = [c for c in [allergens_col, goals_col, cats_col, avoided_col, onboard_col] if c]
        row_map = {}

        if select_cols:
            row = db.session.execute(
                text(f"""
                    SELECT {", ".join(select_cols)}
                    FROM public.user_preferences
                    WHERE user_id = :uid
                    LIMIT 1
                """),
                {"uid": user_id},
            ).fetchone()

            if row:
                row_map = dict(zip(select_cols, row))

        def _fetch_names(table_name):
            try:
                rows = db.session.execute(
                    text(f"SELECT name FROM public.{table_name} ORDER BY name")
                ).fetchall()
                return [r[0] for r in rows if r[0]]
            except Exception:
                return []

        return jsonify({
            "preferences": {
                "allergens": _deserialize_pref_list(row_map.get(allergens_col)),
                "dietary_goals": _deserialize_pref_list(row_map.get(goals_col)),
                "bread_preferences": _deserialize_pref_list(row_map.get(cats_col)),
                "avoided_ingredients": _deserialize_pref_list(row_map.get(avoided_col)),
                "onboarding_completed": bool(row_map.get(onboard_col, False)),
            },
            "options": {
                "allergens": _fetch_names("allergens"),
                "dietary_goals": ONBOARDING_DIETARY_GOALS,
                "categories": _fetch_names("categories"),
                "ingredients": _fetch_names("ingredients"),
            },
        }), 200

    except Exception:
        db.session.rollback()
        current_app.logger.exception("Failed to process user preferences.")
        return jsonify({"message": "Unable to process dietary preferences."}), 500


# =====================================================
# CUSTOMER PROFILE, PASSWORD & ACCOUNT MANAGEMENT
# =====================================================

@user_bp.route("/profile", methods=["PUT"])
def update_customer_profile():
    user = get_current_customer()
    if user is None:
        return jsonify({"status": "error", "message": "Customer login required."}), 401

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid request."}), 400

    first_name = str(data.get("first_name", "")).strip()
    last_name = str(data.get("last_name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    birthdate_raw = str(data.get("birthdate", "")).strip()

    if not first_name or not last_name or not email:
        return jsonify({"status": "error", "message": "First name, last name, and email are required."}), 400

    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"status": "error", "message": "Please enter a valid email address."}), 400

    duplicate = User.query.filter(
        User.id != user.id,
        db.func.lower(User.email) == email
    ).first()
    if duplicate:
        return jsonify({"status": "error", "message": "That email is already in use."}), 409

    if birthdate_raw:
        try:
            parsed_date = date.fromisoformat(birthdate_raw)
            if parsed_date > date.today():
                raise ValueError()
            user.birthdate = parsed_date
        except ValueError:
            return jsonify({"status": "error", "message": "Please enter a valid birthdate (YYYY-MM-DD)."}), 400

    if "profile_image_url" in data:
        raw_img = data.get("profile_image_url")
        if raw_img is None or str(raw_img).strip() == "":
            user.profile_image_url = None
        else:
            img_str = str(raw_img).strip()
            if not (img_str.startswith("data:image/") or img_str.startswith(("http://", "https://"))):
                return jsonify({"status": "error", "message": "Invalid portrait image format."}), 400
            if len(img_str) > 500_000:
                return jsonify({"status": "error", "message": "Portrait image is too large."}), 400
            user.profile_image_url = img_str
    try:
        user.first_name = first_name
        user.last_name = last_name
        user.email = email
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        return jsonify({
            "status": "success",
            "message": "Personal information updated.",
            "user": serialize_customer(user)
        }), 200
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Customer profile update failed.")
        return jsonify({"status": "error", "message": "Unable to update profile."}), 500


@user_bp.route("/password", methods=["PUT"])
def update_customer_password():
    user = get_current_customer()
    if user is None:
        return jsonify({"status": "error", "message": "Customer login required."}), 401

    data = request.get_json(silent=True) or {}
    current_password = str(data.get("current_password", ""))
    new_password = str(data.get("new_password", ""))

    if not check_password_hash(user.password_hash, current_password):
        return jsonify({"status": "error", "message": "Current password is incorrect."}), 400

    if (
        len(new_password) < 8
        or len(new_password) > 128
        or not re.search(r"\d", new_password)
        or not re.search(r"[^A-Za-z0-9\s]", new_password)
    ):
        return jsonify({
            "status": "error",
            "message": "New password must be 8–128 characters with at least one number and symbol."
        }), 400

    try:
        user.password_hash = generate_password_hash(new_password)
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        return jsonify({"status": "success", "message": "Password updated successfully."}), 200
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Customer password update failed.")
        return jsonify({"status": "error", "message": "Unable to update password."}), 500


@user_bp.route("/account", methods=["DELETE"])
def delete_customer_account():
    user = get_current_customer()
    if user is None:
        return jsonify({"status": "error", "message": "Customer login required."}), 401

    data = request.get_json(silent=True) or {}
    password = str(data.get("password", ""))

    if not check_password_hash(user.password_hash, password):
        return jsonify({"status": "error", "message": "Incorrect password."}), 400

    try:
        user.is_active = False
        user.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        session.clear()
        return jsonify({"status": "success", "message": "Account deactivated."}), 200
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Customer account deletion failed.")
        return jsonify({"status": "error", "message": "Unable to delete account."}), 500


# =====================================================
# CUSTOMER FORGOT & RESET PASSWORD (3-STEP OTP FLOW)
# =====================================================

OTP_CHALLENGE_SALT = "lafortuna-otp-challenge"
RESET_VERIFIED_SALT = "lafortuna-reset-verified"
RESET_EXPIRY_SECONDS = 600  # 10 minutes


def _get_serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def _send_brevo_otp_email(recipient_email, first_name, otp_code):
    """Send a 6-digit OTP via Brevo Free SMTP Relay."""
    smtp_host = os.getenv("BREVO_SMTP_HOST", "smtp-relay.brevo.com").strip()
    smtp_port = int(os.getenv("BREVO_SMTP_PORT", "587"))
    smtp_login = os.getenv("BREVO_SMTP_LOGIN", "").strip()
    smtp_key = os.getenv("BREVO_SMTP_KEY", "").strip()
    sender_email = os.getenv("BREVO_SENDER_EMAIL", "").strip()
    sender_name = os.getenv("BREVO_SENDER_NAME", "La Fortuna Bakeshop").strip()

    missing = [
        name for name, val in [
            ("BREVO_SMTP_LOGIN", smtp_login),
            ("BREVO_SMTP_KEY", smtp_key),
            ("BREVO_SENDER_EMAIL", sender_email),
        ]
        if not val
    ]
    if missing:
        current_app.logger.error("Missing Brevo settings: %s", ", ".join(missing))
        raise RuntimeError("Brevo SMTP configuration is incomplete.")

    msg = EmailMessage()
    msg["Subject"] = f"{otp_code} is your La Fortuna Bakeshop verification code"
    msg["From"] = f"{sender_name} <{sender_email}>"
    msg["To"] = recipient_email
    msg.set_content(
        f"Hello {first_name or 'Valued Customer'},\n\n"
        "We received a request to reset your La Fortuna Bakeshop password.\n"
        f"Your 6-digit verification code is: {otp_code}\n\n"
        "This code expires in 10 minutes. Do not share it with anyone.\n"
        "If you did not request a password reset, you can safely ignore this email.\n\n"
        "— La Fortuna Bakeshop (Osmeña Blvd, Cebu City)"
    )

    msg.add_alternative(
        f"""
        <div style="font-family: Arial, sans-serif; max-width: 480px; margin: 0 auto; padding: 24px; border: 1px solid #eadfe1; border-radius: 12px;">
          <p style="margin: 0 0 6px; font-size: 11px; letter-spacing: 0.08em; text-transform: uppercase; color: #8a6200; font-weight: bold;">
            La Fortuna Bakeshop &bull; Account Recovery
          </p>
          <h2 style="margin: 0 0 12px; color: #470011; font-size: 20px;">Password Reset Verification Code</h2>
          <p style="margin: 0 0 18px; color: #2b1d1f; font-size: 14px; line-height: 1.5;">
            Hello {first_name or 'Valued Customer'}, enter the 6-digit code below to verify your email address:
          </p>
          <div style="margin: 0 0 18px; padding: 14px; background: #fbf1f2; border-radius: 8px; text-align: center; font-size: 28px; font-weight: bold; letter-spacing: 6px; color: #470011;">
            {otp_code}
          </div>
          <p style="margin: 0; color: #6f5a5d; font-size: 12px; line-height: 1.5;">
            This code will expire in 10 minutes. If you did not request this reset, please ignore this email.
          </p>
        </div>
        """,
        subtype="html"
    )

    with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
        server.ehlo()
        server.starttls()
        server.ehlo()
        server.login(smtp_login, smtp_key)
        server.send_message(msg)


# STEP 1: Validate customer email in DB & send 6-digit code
@user_bp.route("/forgot-password", methods=["POST"])
def customer_forgot_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid request."}), 400

    email = str(data.get("email", "")).strip().lower()
    if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({
            "status": "error",
            "message": "Please enter a valid email address."
        }), 400

    user = User.query.filter(
        User.role == "customer",
        db.func.lower(User.email) == email
    ).first()

    if user is None or not user.is_active:
        return jsonify({
            "status": "error",
            "message": "No active customer account was found with that email address."
        }), 404

    otp_code = f"{secrets.randbelow(1000000):06d}"

    try:
        _send_brevo_otp_email(user.email, user.first_name, otp_code)
    except Exception as error:
        current_app.logger.error("Brevo SMTP OTP delivery failed (%s).", type(error).__name__)
        return jsonify({
            "status": "error",
            "message": "Unable to send the verification code right now. Please try again."
        }), 503

    serializer = _get_serializer()
    challenge_token = serializer.dumps(
        {
            "uid": user.id,
            "otp_hash": generate_password_hash(otp_code),
            "pw": (user.password_hash or "")[:16]
        },
        salt=OTP_CHALLENGE_SALT
    )

    return jsonify({
        "status": "success",
        "message": f"A 6-digit verification code has been sent to {user.email}.",
        "challenge_token": challenge_token
    }), 200


# STEP 2: Validate the 6-digit OTP before opening the New Password modal
@user_bp.route("/verify-reset-code", methods=["POST"])
def customer_verify_reset_code():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid request."}), 400

    challenge_token = str(data.get("challenge_token", "")).strip()
    code = re.sub(r"\s+", "", str(data.get("code", "")))

    if not challenge_token:
        return jsonify({
            "status": "error",
            "message": "Verification session expired. Please enter your email again."
        }), 400

    if not re.fullmatch(r"\d{6}", code):
        return jsonify({
            "status": "error",
            "message": "Please enter the 6-digit numeric code sent to your email."
        }), 400

    serializer = _get_serializer()
    try:
        payload = serializer.loads(
            challenge_token,
            salt=OTP_CHALLENGE_SALT,
            max_age=RESET_EXPIRY_SECONDS
        )
    except SignatureExpired:
        return jsonify({
            "status": "error",
            "message": "Your verification code has expired. Please request a new code."
        }), 400
    except BadSignature:
        return jsonify({
            "status": "error",
            "message": "Invalid verification session. Please start again."
        }), 400

    user = db.session.get(User, payload.get("uid"))
    if (
        user is None
        or user.role != "customer"
        or not user.is_active
        or (user.password_hash or "")[:16] != payload.get("pw", "")
    ):
        return jsonify({
            "status": "error",
            "message": "This verification code is no longer valid."
        }), 400

    if not check_password_hash(payload.get("otp_hash", ""), code):
        return jsonify({
            "status": "error",
            "message": "Incorrect verification code. Please check your Gmail and try again."
        }), 400

    reset_token = serializer.dumps(
        {
            "uid": user.id,
            "pw": (user.password_hash or "")[:16]
        },
        salt=RESET_VERIFIED_SALT
    )

    return jsonify({
        "status": "success",
        "message": "Code verified. You may now set your new password.",
        "reset_token": reset_token
    }), 200


# STEP 3: Update password after OTP verification succeeds
@user_bp.route("/reset-password", methods=["POST"])
def customer_reset_password():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"status": "error", "message": "Invalid request."}), 400

    reset_token = str(data.get("reset_token", "")).strip()
    new_password = str(data.get("new_password", ""))

    if not reset_token:
        return jsonify({
            "status": "error",
            "message": "Please verify your email code first."
        }), 400

    if (
        len(new_password) < 8
        or len(new_password) > 128
        or not re.search(r"\d", new_password)
        or not re.search(r"[^A-Za-z0-9\s]", new_password)
    ):
        return jsonify({
            "status": "error",
            "message": "Password must contain 8 to 128 characters, including a number and a symbol."
        }), 400

    serializer = _get_serializer()
    try:
        payload = serializer.loads(
            reset_token,
            salt=RESET_VERIFIED_SALT,
            max_age=RESET_EXPIRY_SECONDS
        )
    except SignatureExpired:
        return jsonify({
            "status": "error",
            "message": "Your reset session expired. Please request a new code."
        }), 400
    except BadSignature:
        return jsonify({
            "status": "error",
            "message": "Invalid reset session. Please start again."
        }), 400

    user = db.session.get(User, payload.get("uid"))
    if (
        user is None
        or user.role != "customer"
        or not user.is_active
        or (user.password_hash or "")[:16] != payload.get("pw", "")
    ):
        return jsonify({
            "status": "error",
            "message": "This reset session is no longer valid."
        }), 400

    try:
        user.password_hash = generate_password_hash(new_password)
        user.updated_at = datetime.now(timezone.utc)

        db.session.add(AuditLog(
            actor_id=user.id,
            action="UPDATE",
            entity_type="User",
            entity_id=str(user.id),
            details="Customer password reset via email OTP verification."
        ))

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Your password has been updated. You can now sign in."
        }), 200

    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Customer password reset failed.")
        return jsonify({
            "status": "error",
            "message": "Unable to reset password. Please try again."
        }), 500
