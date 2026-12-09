import os
import re

from flask import Blueprint, jsonify, request, current_app
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import Product
from product_routes import product_query, serialize_product
from ai_service import AIService
from ai_transport import configure_cloudflare
from ai_gemini import configure_gemini
from ai_security import (
    LOCAL_FRONTEND_ORIGINS,
    validate_message,
    is_allowed_origin,
)
from werkzeug.exceptions import RequestEntityTooLarge
from ai_rate_limit import SlidingWindowRateLimiter
from ai_quota import DailyAIQuota, DEFAULT_GLOBAL_DAILY_LIMIT, quota_status
from bakery_knowledge import bakery_reply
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
    provider_name = os.getenv("AI_PROVIDER", "cloudflare").strip().lower()
    if provider_name == "gemini":
        enabled, configured, provider = configure_gemini()
    elif provider_name == "cloudflare":
        enabled, configured, provider = configure_cloudflare()
    else:
        enabled, configured, provider = False, False, None
    try:
        global_limit = int(os.getenv("AI_GLOBAL_DAILY_LIMIT", str(DEFAULT_GLOBAL_DAILY_LIMIT)))
        if not 0 <= global_limit <= 2147483647:
            raise ValueError
    except ValueError:
        app.logger.warning("Invalid AI_GLOBAL_DAILY_LIMIT. External AI quota is disabled.")
        global_limit = 0

    app.extensions["la_fortuna_ai"] = {
        "service": AIService(provider),
        "quota": DailyAIQuota(db.session, global_limit),
        "external_enabled": enabled,
        "provider_configured": configured,
        "provider_name": provider_name,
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
        "mode": ai["provider_name"] if ai["service"].provider and ai["quota"].global_limit else "fallback",
    }), 200


def customer_allowance(ai, customer_id):
    if not ai["external_enabled"]:
        return quota_status("disabled")
    if ai["service"].provider is None:
        return quota_status("unavailable")
    try:
        return ai["quota"].snapshot(customer_id)
    except SQLAlchemyError:
        current_app.logger.error("AI daily allowance could not be read.")
        return quota_status("unavailable")


@ai_bp.get("/usage")
def ai_usage():
    try:
        user = get_current_customer()
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="error", message="Customer verification is temporarily unavailable."), 503
    if user is None:
        return jsonify(status="error", message="Customer login required."), 401

    ai = current_app.extensions["la_fortuna_ai"]
    return jsonify(status="success", daily_ai=customer_allowance(ai, user.id))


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

    customer_id = user.id
    allowed, retry_after = ai_rate_limiter.check(customer_id)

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
        r"\b(?:"
        r"is it safe for|"
        r"is this safe for|"
        r"is this suitable for|"
        r"can i safely eat|"
        r"will this affect my|"
        r"medical advice for|"
        r"treat(?:ment)? for"
        r")\b"
        r".{0,100}"
        r"\b(?:"
        r"allerg\w*|"
        r"diabet\w*|"
        r"intoleran\w*|"
        r"medical condition|"
        r"health condition"
        r")\b"
    )

    ai = current_app.extensions["la_fortuna_ai"]
    if re.search(sensitive_pattern, message, re.IGNORECASE):
        mode = "safety"
        reply = (
            "I can provide general bakery product information, "
            "but cannot determine whether a product is suitable "
            "for an allergy, medical condition or restrictive diet. "
            "Please check the recorded ingredients and consult "
            "the bakery directly."
        )
    else:
        mode = "knowledge"
        reply = bakery_reply(message)

    if reply is not None:
        return jsonify({
            "status": "success",
            "mode": mode,
            "reply": reply,
            "recommendations": [],
            "daily_ai": customer_allowance(ai, customer_id),
        }), 200

    def reserve_attempt():
        try:
            return ai["quota"].reserve(customer_id)
        except SQLAlchemyError:
            current_app.logger.error("AI daily allowance could not be reserved.")
            return False

    try:
        products = load_active_products()

        service = ai["service"]
        result = service.chat(
            message=message,
            products=products,
            load_context=lambda: load_customer_context(user),
            reserve_attempt=reserve_attempt,
        )

        result["daily_ai"] = customer_allowance(ai, customer_id)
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