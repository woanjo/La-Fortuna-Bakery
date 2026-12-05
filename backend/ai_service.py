from recommendation_engine import recommend_products


class AIService:

    def __init__(self, provider=None):
        self.provider = provider

    def chat(
        self,
        message,
        products,
        preferences=None,
        favorite_ids=None,
    ):
        preferences = preferences or {}

        if not isinstance(message, str):
            raise ValueError("Message must be text.")

        message = message.strip()

        if not message:
            raise ValueError("Message cannot be empty.")

        if len(message) > 500:
            raise ValueError(
                "Message must not exceed 500 characters."
            )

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
            query=message,
            favorite_ids=favorite_ids,
            limit=3,
        )

        if not recommendations:
            return {
                "status": "success",
                "mode": "fallback",
                "reply": (
                    "No matching products are currently "
                    "available in our catalog."
                ),
                "recommendations": [],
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
                selected_ids = self.provider(
                    message,
                    candidates,
                )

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
