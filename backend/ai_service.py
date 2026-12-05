import re

from recommendation_engine import local_catalog_query, recommend_products
from ai_security import build_public_request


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
    ):
        preferences = preferences or {}
        favorite_ids = list(favorite_ids or [])

        has_personal_context = (
            any(bool(value) for value in preferences.values())
            or bool(favorite_ids)
        )

        if not isinstance(message, str):
            raise ValueError("Message must be text.")

        message = message.strip()

        if not message:
            raise ValueError("Message cannot be empty.")

        if len(message) > 500:
            raise ValueError(
                "Message must not exceed 500 characters."
            )

        catalog_query = local_catalog_query(message)
        catalog_request = bool(
            re.match(
                r"^(show|list|display|tell me about|"
                r"what products|do you sell)\b",
                catalog_query,
                re.IGNORECASE,
            )
        )

        if preferences.get("allergens") and catalog_request:
            catalog_items = recommend_products(
                products=products,
                preferences={},
                query=catalog_query,
                favorite_ids=[],
                limit=3,
            )

            if not catalog_items:
                return {
                    "status": "success",
                    "mode": "catalog",
                    "reply": (
                        "No matching products are currently "
                        "available in our catalog."
                    ),
                    "recommendations": [],
                }

            lines = [
                "General catalog information only. "
                "These products have not been established "
                "as suitable for your allergies."
            ]

            for item in catalog_items:
                product = item["product"]

                lines.append(
                    "\n" + product.get("name", "Bakery product")
                )

                if product.get("desc"):
                    lines.append(product["desc"])

                ingredients = product.get("ingredients") or []
                allergens = product.get("allergens") or []

                lines.append(
                    "Recorded ingredients: "
                    + (", ".join(ingredients) or "Unavailable")
                )

                lines.append(
                    "Recorded allergens: "
                    + (", ".join(allergens) or "Unavailable")
                )

                lines.append(
                    "Cross-contact: "
                    + (
                        product.get("cross")
                        or "Information unavailable."
                    )
                )

            lines.append(
                "\nConfirm ingredient and cross-contact "
                "information directly with the bakery."
            )

            return {
                "status": "success",
                "mode": "catalog",
                "reply": "\n".join(lines),
                "recommendations": [],
            }

        if preferences.get("allergens"):
            return {
                "status": "success",
                "mode": "safety",
                "reply": (
                    "Please confirm ingredient and "
                    "cross-contact information directly "
                    "with the bakery before choosing a product."
                ),
                "recommendations": [],
            }

        recommendations = recommend_products(
            products=products,
            preferences=preferences,
            query=catalog_query,
            favorite_ids=favorite_ids,
            limit=3,
        )

        if not recommendations:
            return {
                "status": "success",
                "mode": "fallback",
                "reply": (
                    "I can help with La Fortuna Bakeshop and its catalog. "
                    "I couldn’t find a matching product for that question. "
                    "Try a bakery product name, ingredient, or flavor."
                ),
                "recommendations": [],
            }

        # Keep customer-specific processing entirely local.
        # Do not construct external candidates for personalized
        # or unapproved requests. Only the original message may
        # match the external allowlist.

        if (
            self.provider is None
            or has_personal_context
            or build_public_request(message) is None
        ):
            return {
                "status": "success",
                "mode": "fallback",
                "reply": self.build_reply(recommendations),
                "recommendations": recommendations,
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
            "reply": self.build_reply(recommendations),
            "recommendations": recommendations,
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
    def build_reply(recommendations):
        lines = [
            "Here are some options from the current "
            "La Fortuna Bakeshop catalog:"
        ]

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
