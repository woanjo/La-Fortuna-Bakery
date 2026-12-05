import re

from flask import Blueprint, jsonify, request, current_app
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import Product
from product_routes import product_query, serialize_product
from ai_service import AIService
from ai_transport import configure_cloudflare
from ai_security import (
    LOCAL_FRONTEND_ORIGINS,
    validate_message,
    is_allowed_origin,
)
from werkzeug.exceptions import RequestEntityTooLarge
from ai_rate_limit import SlidingWindowRateLimiter
from auth_routes import get_current_customer
from ai_personalization import (
    load_customer_context,
    PreferenceDataError,
)


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")


@ai_bp.after_request
def protect_ai_response(response):
    response.headers["Cache-Control"] = "no-store, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"

    return response


@ai_bp.record_once
def initialize_ai(state):
    app = state.app
    enabled, configured, provider = configure_cloudflare()
    app.extensions["la_fortuna_ai"] = {
        "service": AIService(provider),
        "external_enabled": enabled,
        "provider_configured": configured,
    }


ai_rate_limiter = SlidingWindowRateLimiter(
    limit=10,
    window_seconds=60,
)


def load_active_products():
    products = (
        product_query()
        .filter(Product.status == "Active")
        .order_by(Product.id.asc())
        .all()
    )

    return [
        serialize_product(product)
        for product in products
    ]


@ai_bp.route("/health", methods=["GET"])
def ai_health():
    ai = current_app.extensions["la_fortuna_ai"]
    return jsonify({
        "status": "success",
        "message": "La Fortuna AI service is running.",
        "external_enabled": ai["external_enabled"],
        "provider_configured": ai["provider_configured"],
        "fallback_available": True,
        "mode": "cloudflare" if ai["service"].provider else "fallback",
    }), 200


@ai_bp.route("/chat", methods=["POST"])
def ai_chat():
    if not is_allowed_origin(
        request.headers.get("Origin"),
        current_app.config.get("TRUSTED_FRONTEND_ORIGINS", LOCAL_FRONTEND_ORIGINS),
    ):
        return jsonify({
            "status": "error",
            "message": "Request origin is not permitted."
        }), 403

    request.max_content_length = 8192

    try:
        user = get_current_customer()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify({
            "status": "error",
            "message": "Customer verification is temporarily unavailable."
        }), 503

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required."
        }), 401

    allowed, retry_after = ai_rate_limiter.check(user.id)

    if not allowed:
        response = jsonify({
            "status": "error",
            "message": (
                "Too many assistant requests. "
                "Please try again shortly."
            ),
            "retry_after": retry_after,
        })

        response.headers["Retry-After"] = str(retry_after)

        return response, 429

    if request.content_length and request.content_length > 8192:
        return jsonify({
            "status": "error",
            "message": "Request is too large."
        }), 413

    if not request.is_json:
        return jsonify({
            "status": "error",
            "message": "JSON content is required."
        }), 415

    try:
        data = request.get_json(silent=True)

    except RequestEntityTooLarge:
        return jsonify({
            "status": "error",
            "message": "Request is too large."
        }), 413

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON body is required."
        }), 400

    try:
        message = validate_message(data.get("message"))
    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    # Conservative prototype scope for allergy,
    # medical and restrictive dietary requests.
    sensitive_pattern = (
        r"\b(allerg\w*|intoleran\w*|safe|"
        r"diabet\w*|weight|diet\w*|calori\w*|"
        r"slim\w*|fasting|avoid\w*|without|"
        r"free|low|lowest|less|no|not|"
        r"health\w*|medical|restrict\w*)\b"
    )

    if re.search(sensitive_pattern, message, re.IGNORECASE):
        return jsonify({
            "status": "success",
            "mode": "safety",
            "reply": (
                "I can provide general bakery product information, "
                "but cannot determine whether a product is suitable "
                "for an allergy, medical condition or restrictive diet. "
                "Please check the recorded ingredients and consult "
                "the bakery directly."
            ),
            "recommendations": []
        }), 200

    try:
        products = load_active_products()

        preferences, favorite_ids = load_customer_context(user)

        service = current_app.extensions["la_fortuna_ai"]["service"]
        result = service.chat(
            message=message,
            products=products,
            preferences=preferences,
            favorite_ids=favorite_ids,
        )

        return jsonify(result), 200

    except PreferenceDataError:
        db.session.rollback()

        return jsonify({
            "status": "error",
            "message": "Saved preferences are temporarily unavailable."
        }), 503

    except ValueError:
        return jsonify({
            "status": "error",
            "message": "The assistant could not process the request."
        }), 400

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.error(
            "AI catalog retrieval failed."
        )

        return jsonify({
            "status": "error",
            "message": "The product catalog is temporarily unavailable."
        }), 503

    except Exception:
        current_app.logger.error(
            "AI assistant request failed."
        )

        return jsonify({
            "status": "error",
            "message": "The assistant is temporarily unavailable."
        }), 500
