import logging

from ai_security import build_public_request
from recommendation_engine import (
    classify_catalog_query,
    is_bakery_related,
    query_features,
    recommend_products,
)

logger = logging.getLogger(__name__)


class AIService:

    def __init__(self, provider=None):
        self.provider = provider

    def chat(
        self,
        message,
        products,
        preferences=None,
        favorite_ids=None,
        *,
        reserve_attempt=None,
        load_context=None,
    ):
        if not isinstance(message, str):
            raise ValueError("Message must be text.")

        message = message.strip()

        if not message:
            raise ValueError("Message cannot be empty.")

        if len(message) > 500:
            raise ValueError(
                "Message must not exceed 500 characters."
            )

        intent, query = classify_catalog_query(message)
        features = query_features(query)

        provider_allowed = (
            self.provider is not None
            and build_public_request(message) is not None
        )

        if self.provider is not None and not provider_allowed:
            logger.warning(
                "AI security filter blocked message from external provider: %r",
                message,
            )

        candidate_limit = 12 if provider_allowed else 3

        # Catalog browsing is separate from personalized recommendations.
        if intent == "catalog":
            matches = recommend_products(
                products=products,
                query=query,
                limit=10,
                strict=True,
            )
            return self.catalog_response(matches)

        # Load saved customer preferences before ranking products.
        if load_context is not None:
            preferences, favorite_ids = load_context()

        preferences = preferences or {}
        favorite_ids = list(favorite_ids or [])

        # Do not search unrelated bakery products when the request
        # contains no identifiable bakery/product information.
        if intent == "search" and not features:
            if not is_bakery_related(message):
                return self.scope_response()

        # Apply dietary restrictions and product matching together.
        recommendations = recommend_products(
            products=products,
            preferences=preferences,
            query=query,
            favorite_ids=favorite_ids,
            limit=candidate_limit,
            strict=True,
        )

        # For natural-language nutrition or pairing questions (e.g.,
        # "lowest sugar", "afternoon coffee") with no literal keyword hit,
        # let Gemini evaluate all allergen-safe products when available.
        used_broad_candidates = False
        if not recommendations and provider_allowed:
            recommendations = recommend_products(
                products=products,
                preferences=preferences,
                query="",
                favorite_ids=favorite_ids,
                limit=candidate_limit,
                strict=False,
            )
            used_broad_candidates = bool(recommendations)

        # Never remove the user's search query just to fill
        # the recommendation list with unrelated products.
        if not recommendations:
            logger.info(
                "No safe product candidates found (features=%r, allergens=%r, avoided=%r)",
                features,
                preferences.get("allergens"),
                preferences.get("avoided_ingredients"),
            )
            if features:
                reply = (
                    "I couldn't find products that match your "
                    "request and saved preferences. "
                    "Try another product, flavor, or category."
                )
            else:
                reply = (
                    "I couldn't find suitable recommendations "
                    "in the current bakery catalog."
                )

            return {
                "status": "success",
                "mode": "no_match",
                "reply": reply,
                "recommendations": [],
            }

        # Local recommendation results remain available
        # even when the external AI provider is unavailable.
        if not provider_allowed:
            return {
                "status": "success",
                "mode": "fallback",
                "reply": self.build_reply(recommendations[:3]),
                "recommendations": recommendations[:3],
            }

        # Only eligible products are supplied to Gemini.
        candidates = [
            {
                "id": item["product"]["id"],
                "name": item["product"].get("name"),
                "category": item["product"].get("cat"),
                "description": item["product"].get("desc"),
                "ingredients": item["product"].get(
                    "ingredients", []
                ),
                "allergens": item["product"].get("allergens") or [],
                "nutrition": {
                    key: item["product"].get(key)
                    for key in (
                        "serving",
                        "kcal",
                        "sugar",
                        "protein",
                        "fat",
                        "fiber",
                        "sodium",
                    )
                },
            }
            for item in recommendations
        ]

        try:
            options = (
                {}
                if reserve_attempt is None
                else {"reserve_attempt": reserve_attempt}
            )

            selected_ids = self.provider(
                message,
                candidates,
                **options,
            )

            if not isinstance(selected_ids, list):
                raise ValueError("Invalid AI selection.")

            if not selected_ids:
                return {
                    "status": "success",
                    "mode": "ai",
                    "reply": (
                        "No matching products were found "
                        "for your request."
                    ),
                    "recommendations": [],
                }

            validated = self.validate_selection(
                selected_ids,
                recommendations,
            )

            if validated:
                return {
                    "status": "success",
                    "mode": "ai",
                    "reply": self.build_reply(validated),
                    "recommendations": validated,
                }

        except Exception:
            logger.exception("Gemini provider call failed")
            if used_broad_candidates:
                return {
                    "status": "success",
                    "mode": "no_match",
                    "reply": (
                        "I couldn't find products that match your "
                        "request and saved preferences. "
                        "Try another product, flavor, or category."
                    ),
                    "recommendations": [],
                }

        return {
            "status": "success",
            "mode": "fallback",
            "reply": self.build_reply(recommendations[:3]),
            "recommendations": recommendations[:3],
        }

    @staticmethod
    def scope_response():
        return {
            "status": "success",
            "mode": "scope",
            "reply": (
                "I can help with La Fortuna Bakeshop and its catalog. "
                "Try asking about a bakery product, flavor, "
                "ingredient, or category."
            ),
            "recommendations": [],
        }

    @staticmethod
    def catalog_response(matches):
        if matches:
            reply = AIService.build_reply(
                matches,
                include_ingredients=True,
            )
        else:
            reply = (
                "No matching products are currently "
                "available in our catalog."
            )

        return {
            "status": "success",
            "mode": "catalog",
            "reply": reply,
            "catalog_products": [
                item["product"] for item in matches
            ],
            "recommendations": [],
        }

    @staticmethod
    def validate_selection(selected_ids, recommendations):
        if not isinstance(selected_ids, list):
            return []

        allowed = {
            item["product"]["id"]: item
            for item in recommendations
        }

        validated = []
        seen = set()

        for product_id in selected_ids:
            if type(product_id) is not int:
                continue

            if product_id in allowed and product_id not in seen:
                validated.append(allowed[product_id])
                seen.add(product_id)

        return validated[:3]

    @staticmethod
    def build_reply(
        recommendations,
        *,
        include_ingredients=False,
        introduction=None,
    ):
        if introduction is None:
            introduction = (
                "These products are listed in the La Fortuna "
                "Bakeshop catalog."
                if include_ingredients
                else "Here are some options from the current "
                     "La Fortuna Bakeshop catalog:"
            )

        lines = [introduction]

        for item in recommendations:
            product = item["product"]

            name = product.get("name", "Bakery product")
            description = product.get("desc") or ""
            allergens = product.get("allergens") or []
            cross_contact = product.get("cross") or (
                "Cross-contact information is unavailable."
            )

            lines.append(f"\n{name}")

            if description:
                lines.append(description)

            if include_ingredients:
                ingredients = ", ".join(
                    product.get("ingredients") or []
                )
                lines.append(
                    "Recorded ingredients: "
                    + (ingredients or "Unavailable")
                )

            if allergens:
                lines.append(
                    "Recorded allergens: "
                    + ", ".join(allergens)
                )
            else:
                lines.append(
                    "No allergens listed in the current record. "
                    "This does not establish allergy safety."
                )

            lines.append(
                f"Cross-contact: {cross_contact}"
            )

        lines.append(
            "\nConfirm ingredient and allergen information "
            "with the bakery if you have dietary concerns."
        )

        return "\n".join(lines)