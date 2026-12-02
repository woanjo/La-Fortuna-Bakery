import json
import os

from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, session
from flask_cors import CORS
from sqlalchemy import text

from extensions import db, migrate

# Load environment variables from backend/.env
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)

# Retrieve environment variables by their names
DATABASE_URL = os.getenv("DATABASE_URL")
SECRET_KEY = os.getenv("SECRET_KEY")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from .env")

if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is missing from .env")

# Initialize Flask
app = Flask(__name__)

# Configure PostgreSQL
app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

# Configure sessions
app.config["SECRET_KEY"] = SECRET_KEY
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = False
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)

# Initialize database and migrations
db.init_app(app)
migrate.init_app(app, db)

# Register database models
import models

# Register product API routes
from product_routes import products_bp
app.register_blueprint(products_bp)

# Register ingredient API routes
from ingredient_routes import ingredients_bp
app.register_blueprint(ingredients_bp)

# Register authentication routes
from auth_routes import auth_bp
app.register_blueprint(auth_bp)

from feedback_routes import feedback_bp
app.register_blueprint(feedback_bp)

# Local development CORS configuration
allowed_origins = [
    "http://127.0.0.1:5500",
    "http://localhost:5500"
]

CORS(
    app,
    resources={r"/api/*": {"origins": allowed_origins}},
    supports_credentials=True
)


# ==============================================================================
# FIRST-TIME USER ONBOARDING & DIETARY PREFERENCES (onboarding.html / dashboard.html)
# ==============================================================================
ONBOARDING_DIETARY_GOALS = [
    {"id": "low_calorie", "label": "Low Calorie", "desc": "Prioritize lighter breads with fewer calories"},
    {"id": "low_sugar", "label": "Low Sugar", "desc": "Minimize added and total sugars per portion"},
    {"id": "high_protein", "label": "High Protein", "desc": "Boost breads higher in protein content"},
    {"id": "high_fiber", "label": "High Fiber", "desc": "Favor whole-grain and fiber-rich options"},
    {"id": "low_fat", "label": "Low Fat", "desc": "Keep total fat content on the lower side"},
    {"id": "low_sodium", "label": "Low Sodium", "desc": "Limit sodium levels per serving"},
]


def _get_current_user_id():
    """Retrieve the logged-in user's ID from the active Flask session."""
    user_obj = session.get("user")
    return (
        session.get("user_id")
        or session.get("id")
        or (user_obj.get("id") if isinstance(user_obj, dict) else None)
    )


def _ensure_preferences_schema():
    """Ensure public.user_preferences exists and has the onboarding_completed flag."""
    cols = db.session.execute(
        text("""
            SELECT column_name, data_type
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
            "allergens": "ARRAY",
            "dietary_goals": "ARRAY",
            "preferred_categories": "ARRAY",
            "disliked_ingredients": "ARRAY",
            "onboarding_completed": "boolean",
            "updated_at": "timestamp without time zone",
        }

    col_map = {row[0]: row[1] for row in cols}
    if "onboarding_completed" not in col_map:
        db.session.execute(
            text("""
                ALTER TABLE public.user_preferences
                ADD COLUMN IF NOT EXISTS onboarding_completed BOOLEAN DEFAULT FALSE
            """)
        )
        db.session.commit()
        col_map["onboarding_completed"] = "boolean"

    return col_map


def _serialize_pref_list(values, data_type):
    """Format a Python list to match the PostgreSQL column type (ARRAY, JSONB, or TEXT)."""
    if data_type == "ARRAY":
        return values
    if data_type in ("json", "jsonb"):
        return json.dumps(values)
    return ", ".join(values)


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


@app.route("/api/user/preferences", methods=["GET", "POST"])
def user_preferences():
    """Load or save a user's first-time onboarding and dietary preferences."""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"message": "Authentication required."}), 401

    try:
        col_map = _ensure_preferences_schema()

        # Save preferences submitted from onboarding.html or profile_settings.html
        if request.method == "POST":
            data = request.get_json(silent=True) or {}
            allergens = [str(x).strip() for x in data.get("allergens", []) if str(x).strip()]
            dietary_goals = [str(x).strip() for x in data.get("dietary_goals", []) if str(x).strip()]
            bread_preferences = [str(x).strip() for x in data.get("bread_preferences", []) if str(x).strip()]
            avoided_ingredients = [str(x).strip() for x in data.get("avoided_ingredients", []) if str(x).strip()]
            onboarding_completed = bool(data.get("onboarding_completed", True))

            a_type = col_map.get("allergens", "ARRAY")
            g_type = col_map.get("dietary_goals", "ARRAY")
            c_type = col_map.get("preferred_categories", "ARRAY")
            i_type = col_map.get("disliked_ingredients", "ARRAY")

            a_cast = "CAST(:allergens AS jsonb)" if a_type in ("json", "jsonb") else ":allergens"
            g_cast = "CAST(:goals AS jsonb)" if g_type in ("json", "jsonb") else ":goals"
            c_cast = "CAST(:categories AS jsonb)" if c_type in ("json", "jsonb") else ":categories"
            i_cast = "CAST(:avoided AS jsonb)" if i_type in ("json", "jsonb") else ":avoided"

            updated_col = ", updated_at" if "updated_at" in col_map else ""
            updated_val = ", NOW()" if "updated_at" in col_map else ""
            updated_set = ", updated_at = NOW()" if "updated_at" in col_map else ""

            db.session.execute(
                text(f"""
                    INSERT INTO public.user_preferences (
                        user_id, allergens, dietary_goals, preferred_categories,
                        disliked_ingredients, onboarding_completed{updated_col}
                    )
                    VALUES (
                        :uid, {a_cast}, {g_cast}, {c_cast},
                        {i_cast}, :completed{updated_val}
                    )
                    ON CONFLICT (user_id) DO UPDATE SET
                        allergens = EXCLUDED.allergens,
                        dietary_goals = EXCLUDED.dietary_goals,
                        preferred_categories = EXCLUDED.preferred_categories,
                        disliked_ingredients = EXCLUDED.disliked_ingredients,
                        onboarding_completed = EXCLUDED.onboarding_completed{updated_set}
                """),
                {
                    "uid": user_id,
                    "allergens": _serialize_pref_list(allergens, a_type),
                    "goals": _serialize_pref_list(dietary_goals, g_type),
                    "categories": _serialize_pref_list(bread_preferences, c_type),
                    "avoided": _serialize_pref_list(avoided_ingredients, i_type),
                    "completed": onboarding_completed,
                },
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

        # GET: Fetch existing user preferences and catalog choices for onboarding
        row = db.session.execute(
            text("""
                SELECT allergens, dietary_goals, preferred_categories, disliked_ingredients, onboarding_completed
                FROM public.user_preferences
                WHERE user_id = :uid
            """),
            {"uid": user_id},
        ).fetchone()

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
                "allergens": _deserialize_pref_list(row[0]) if row else [],
                "dietary_goals": _deserialize_pref_list(row[1]) if row else [],
                "bread_preferences": _deserialize_pref_list(row[2]) if row else [],
                "avoided_ingredients": _deserialize_pref_list(row[3]) if row else [],
                "onboarding_completed": bool(row[4]) if row else False,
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
        app.logger.exception("Failed to process user preferences.")
        return jsonify({"message": "Unable to process dietary preferences."}), 500
# ==============================================================================


@app.route("/api/health", methods=["GET"])
def health_check():
    return jsonify({
        "status": "success",
        "message": "La Fortuna Bakeshop API is running!"
    }), 200


@app.route("/api/health/db", methods=["GET"])
def database_health_check():
    try:
        with db.engine.connect() as connection:
            database_name = connection.execute(
                text("SELECT current_database()")
            ).scalar_one()

        return jsonify({
            "status": "success",
            "message": "Flask is connected to PostgreSQL!",
            "database": database_name
        }), 200

    except Exception:
        app.logger.exception("Database health check failed.")
        return jsonify({
            "status": "error",
            "message": "Database connection unavailable."
        }), 503


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=True
    )