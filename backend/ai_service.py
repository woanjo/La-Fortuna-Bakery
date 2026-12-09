from ai_security import build_public_request
from recommendation_engine import (
    classify_catalog_query,
    is_bakery_related,
    query_features,
    recommend_products,
)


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
        provider_allowed = self.provider is not None and build_public_request(message) is not None
        candidate_limit = 12 if provider_allowed else 3

        matches = []
        if intent == "catalog":
            matches = recommend_products(products, query=query, limit=10, strict=True)
        elif intent == "recommendation" or features:
            matches = recommend_products(products, query=query, limit=candidate_limit, strict=True)
            if not matches and (intent == "recommendation" or is_bakery_related(message)):
                matches = recommend_products(products, query=query, limit=candidate_limit, strict=False)
            if not matches and (intent == "recommendation" or is_bakery_related(message)):
                matches = recommend_products(products, query="", limit=candidate_limit, strict=False)
        elif is_bakery_related(message):
            matches = recommend_products(products, query="", limit=candidate_limit, strict=False)

        specific_recommendation = intent == "recommendation" and bool(features)

        if intent == "catalog" and (not provider_allowed or not matches):
            return self.catalog_response(matches)
        if not matches:
            return {
                "status": "success",
                "mode": "scope",
                "reply": (
                    "I can help with La Fortuna Bakeshop and its catalog. "
                    "Try a bakery question or a product name, ingredient, or flavor."
                ),
                "recommendations": [],
            }

        if load_context is not None:
            preferences, favorite_ids = load_context()
        preferences = preferences or {}
        favorite_ids = list(favorite_ids or [])
        has_personal_context = any(bool(value) for value in preferences.values()) or bool(favorite_ids)

        if intent == "catalog" and has_personal_context:
            return self.catalog_response(matches)

        recommendations = matches
        if has_personal_context:
            recommendations = recommend_products(
                products=products,
                preferences=preferences,
                query=query,
                favorite_ids=favorite_ids,
                limit=candidate_limit,
                strict=(intent == "catalog"),
            )
            if not recommendations and (intent == "recommendation" or is_bakery_related(message)):
                recommendations = recommend_products(
                    products=products,
                    preferences=preferences,
                    query="",
                    favorite_ids=favorite_ids,
                    limit=candidate_limit,
                    strict=False,
                )

        if not recommendations:
            if specific_recommendation:
                return self.catalog_response(matches, introduction=(
                    "No matching recommendations based on your saved preferences. "
                    "These catalog listings may contain ingredients you avoid."
                ))
            return {
                "status": "success",
                "mode": "fallback",
                "reply": (
                    "I could not find catalog products that match your request "
                    "and saved preferences."
                ),
                "recommendations": [],
            }

        if not provider_allowed:
            return {
                "status": "success",
                "mode": "fallback",
                "reply": self.build_reply(recommendations[:3]),
                "recommendations": recommendations[:3],
            }

        # Only non-personal product information is supplied
        # to the optional external AI provider.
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
                    for key in ("serving", "kcal", "sugar", "protein", "fat", "fiber", "sodium")
                },
            }
            for item in recommendations
        ]

        if self.provider is not None:
            try:
                options = {} if reserve_attempt is None else {"reserve_attempt": reserve_attempt}
                selected_ids = self.provider(
                    message,
                    candidates,
                    **options,
                )

                if isinstance(selected_ids, list) and not selected_ids:
                    return {
                        "status": "success",
                        "mode": "ai",
                        "reply": (
                            "No matching products were found. "
                            "Try another bakery-related request."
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
                # Preserve availability if inference fails.
                pass

        return {
            "status": "success",
            "mode": "fallback",
            "reply": self.build_reply(recommendations[:3]),
            "recommendations": recommendations[:3],
        }

    @staticmethod
    def catalog_response(matches, *, introduction=None):
        reply = "No matching products are currently available in our catalog."
        if matches:
            reply = AIService.build_reply(matches, include_ingredients=True, introduction=introduction)
        return {
            "status": "success",
            "mode": "catalog",
            "reply": reply,
            "catalog_products": [item["product"] for item in matches],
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
    def build_reply(recommendations, *, include_ingredients=False, introduction=None):
        if introduction is None:
            introduction = (
                "These products are listed in the La Fortuna Bakeshop catalog. "
                "Confirm current stock and any dietary concerns with the bakery."
                if include_ingredients else
                "Here are some options from the current La Fortuna Bakeshop catalog:"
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
                ingredients = ", ".join(product.get("ingredients") or [])
                lines.append("Recorded ingredients: " + (ingredients or "Unavailable"))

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