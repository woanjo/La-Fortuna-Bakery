import re

from flask import Blueprint, jsonify, request, current_app
from sqlalchemy.exc import SQLAlchemyError

from extensions import db
from models import Product
from product_routes import product_query, serialize_product
from ai_service import AIService


ai_bp = Blueprint("ai", __name__, url_prefix="/api/ai")

ai_service = AIService()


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
    return jsonify({
        "status": "success",
        "message": "La Fortuna AI service is running.",
        "provider_configured": False,
        "fallback_available": True,
        "mode": "fallback"
    }), 200


@ai_bp.route("/chat", methods=["POST"])
def ai_chat():
    if request.content_length and request.content_length > 8192:
        return jsonify({
            "status": "error",
            "message": "Request is too large."
        }), 413

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON body is required."
        }), 400

    message = data.get("message")

    if not isinstance(message, str) or not message.strip():
        return jsonify({
            "status": "error",
            "message": "Please enter a message."
        }), 400

    message = message.strip()

    if len(message) > 500:
        return jsonify({
            "status": "error",
            "message": "Maximum message length is 500 characters."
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

        result = ai_service.chat(
            message=message,
            products=products
        )

        return jsonify(result), 200

    except ValueError as error:
        return jsonify({
            "status": "error",
            "message": str(error)
        }), 400

    except SQLAlchemyError:
        db.session.rollback()

        current_app.logger.exception(
            "AI catalog retrieval failed."
        )

        return jsonify({
            "status": "error",
            "message": "The product catalog is temporarily unavailable."
        }), 503

    except Exception:
        current_app.logger.exception(
            "AI assistant request failed."
        )

        return jsonify({
            "status": "error",
            "message": "The assistant is temporarily unavailable."
        }), 500
