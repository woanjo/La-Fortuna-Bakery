import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from extensions import db, migrate
from deployment import configure_web

BASE_DIR = Path(__file__).resolve().parent
if os.getenv("APP_ENV") != "production":
    load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")
SECRET_KEY = os.getenv("SECRET_KEY")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is required.")

if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is required.")

# Initialize Flask
app = Flask(__name__, static_folder=None)
configure_web(app, os.environ, BASE_DIR.parent)

# Configure PostgreSQL
app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
    "pool_timeout": 30,
    "hide_parameters": True,
    "connect_args": {
        "connect_timeout": 15
    }
}

# Configure sessions
app.config["SECRET_KEY"] = SECRET_KEY
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)

# Initialize database and migrations
try:
    db.init_app(app)
except (SQLAlchemyError, ImportError, ValueError):
    raise RuntimeError("Flask could not initialize the configured PostgreSQL engine.") from None
migrate.init_app(app, db)

# Register database models
import models

# Register API blueprints
from product_routes import products_bp
app.register_blueprint(products_bp)

from ingredient_routes import ingredients_bp
app.register_blueprint(ingredients_bp)

from auth_routes import auth_bp
app.register_blueprint(auth_bp)

from user_routes import user_bp
app.register_blueprint(user_bp)

from feedback_routes import feedback_bp
app.register_blueprint(feedback_bp)

from ai_routes import ai_bp
app.register_blueprint(ai_bp)

from recommendation_routes import recommendation_bp
app.register_blueprint(recommendation_bp)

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
            connection.execute(text("SELECT 1"))

        return jsonify({
            "status": "success",
            "message": "Flask is connected to PostgreSQL!",
        }), 200

    except Exception:
        app.logger.exception("Database health check failed.")
        return jsonify({
            "status": "error",
            "message": "Database connection unavailable."
        }), 503


if __name__ == "__main__":
    if app.config["PRODUCTION"]:
        raise SystemExit("Start the production application using a WSGI server and app:app.")
    app.run(
        host=app.config["APP_HOST"],
        port=app.config["APP_PORT"],
        debug=app.config["DEBUG"],
    )
