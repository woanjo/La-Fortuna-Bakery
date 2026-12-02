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
    for key in ("user_id", "id", "account_id", "uid"):
        if session.get(key) is not None:
            return session.get(key)
    user_obj = session.get("user")
    if isinstance(user_obj, dict):
        for key in ("id", "user_id", "account_id"):
            if user_obj.get(key) is not None:
                return user_obj.get(key)
    return None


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


@app.route("/api/user/preferences", methods=["GET", "POST"])
def user_preferences():
    """Load or save a user's first-time onboarding and dietary preferences."""
    user_id = _get_current_user_id()
    if not user_id:
        return jsonify({"message": "Authentication required."}), 401

    try:
        col_info = _ensure_preferences_schema()

        allergens_col = _pick_column(col_info, ["allergens", "dietary_allergens"])
        goals_col = _pick_column(col_info, ["dietary_goals", "nutrition_goals", "health_goals"])
        cats_col = _pick_column(col_info, ["preferred_categories", "bread_preferences"])
        avoided_col = _pick_column(col_info, ["disliked_ingredients", "avoided_ingredients"])
        onboard_col = _pick_column(col_info, ["onboarding_completed"])

        # POST: Save preferences from onboarding.html or profile_settings.html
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

            # Supply safe defaults for any extra NOT NULL columns without defaults in existing schemas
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

        # GET: Fetch existing user preferences and catalog choices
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

    except Exception as exc:
        db.session.rollback()
        app.logger.exception("Failed to process user preferences.")
        return jsonify({"message": f"Unable to process dietary preferences: {exc}"}), 500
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