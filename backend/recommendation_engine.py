import re


def normalize(value):
    return " ".join(str(value or "").lower().split())


def tokenize(value):
    return set(re.findall(r"[a-z0-9]+", normalize(value)))


def product_search_text(product):
    values = [
        product.get("name"),
        product.get("cat"),
        product.get("desc"),
        product.get("sub"),
        *product.get("ingredients", []),
    ]

    return normalize(" ".join(str(v or "") for v in values))


def allergen_tokens(value):
    aliases = {
        "milk": "dairy",
        "eggs": "egg",
        "peanuts": "peanut",
        "gluten": "wheat",
    }

    return {
        aliases.get(word, word)
        for word in tokenize(value)
    }


def matches_restrictions(product, preferences):
    allergens = preferences.get("allergens", [])
    avoided = preferences.get("avoided_ingredients", [])

    if allergens:
        if normalize(product.get("verify")) != "verified":
            return False

        # Conservative policy: products with unresolved
        # cross-contact information are not recommended.
        cross = normalize(product.get("cross"))

        if not cross or product.get("flag"):
            return False

        recorded = " ".join([
            *product.get("allergens", []),
            *product.get("ingredients", []),
            cross,
        ])

        recorded_tokens = allergen_tokens(recorded)

        for allergen in allergens:
            if allergen_tokens(allergen) & recorded_tokens:
                return False

        # Text matching cannot establish allergy safety.
        # Withhold personalized suggestions when an
        # allergy is declared until bakery confirmation.
        return False

    ingredients = normalize(
        " ".join(product.get("ingredients", []))
    )

    for ingredient in avoided:
        term = normalize(ingredient)

        if term and term in ingredients:
            return False

    return True


WORD_ALIASES = {
    "breads": "bread",
    "pastries": "pastry",
    "products": "product",
    "options": "option",
    "treats": "treat",
    "fillings": "filling",
    "beans": "bean",
    "peanuts": "peanut",
    "filled": "filling",
    "rolls": "roll",
    "cakes": "cake",
    "cookies": "cookie",
    "recommendations": "recommend",
    "recommendation": "recommend",
    "selling": "sell",
    "sells": "sell",
    "cheesy": "cheese",
}

STOP_WORDS = {
    "a", "an", "the", "i", "me", "my",
    "want", "some", "please", "can", "could",
    "you", "your", "recommend", "something",
    "what", "which", "is", "are", "with",
    "do", "does", "have", "sell", "show",
    "give", "find", "for", "of", "to",
    "and", "any", "would", "like", "try",
    "suggest", "available", "there", "in",
    "from", "about", "tell", "looking",
}

GENERAL_TERMS = {
    "bread", "bakery", "product", "option",
    "food", "catalog", "menu",
}


def search_tokens(value):
    return {
        WORD_ALIASES.get(word, word)
        for word in tokenize(value)
    }


def query_features(query):
    return search_tokens(query) - STOP_WORDS - GENERAL_TERMS


def recommend_products(
    products,
    preferences=None,
    query="",
    favorite_ids=None,
    limit=3,
):
    preferences = preferences or {}
    favorite_ids = set(favorite_ids or [])

    preferred_categories = {
        normalize(category)
        for category in preferences.get(
            "bread_preferences", []
        )
    }

    requested_features = query_features(query)
    results = []

    for product in products:
        if normalize(product.get("status")) != "active":
            continue

        if not matches_restrictions(product, preferences):
            continue

        product_words = search_tokens(
            product_search_text(product)
        )

        matched_words = requested_features & product_words

        # Specific requests must match all requested features.
        # Unrelated products must not enter the candidate list.
        if requested_features:
            if not requested_features.issubset(product_words):
                continue

        score = 0
        reasons = []

        if matched_words:
            score += len(matched_words) * 10
            reasons.append(
                "Matches your requested product features"
            )

        name_words = search_tokens(product.get("name"))
        name_matches = requested_features & name_words

        if name_matches:
            score += len(name_matches) * 5

        category = normalize(product.get("cat"))

        if category in preferred_categories:
            score += 5
            reasons.append("Matches your preferred category")

        if product.get("id") in favorite_ids:
            score += 2
            reasons.append("One of your saved favorites")

        if normalize(product.get("verify")) == "verified":
            score += 1

        if not reasons:
            reasons.append("Available in the bakery catalog")

        results.append({
            "product": product,
            "score": score,
            "reasons": reasons,
        })

    results.sort(
        key=lambda item: (
            -item["score"],
            item["product"].get("id", 0),
        )
    )

    return results[:max(0, min(limit, 10))]
