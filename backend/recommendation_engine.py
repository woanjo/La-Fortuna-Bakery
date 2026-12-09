
import re

from ai_security import canonical_public_prompt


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
        *(product.get("ingredients") or []),
    ]

    return normalize(" ".join(str(v or "") for v in values))


def contains_term(text, term):
    text_tokens = tokenize(text)
    term_tokens = tokenize(term)

    return bool(term_tokens) and term_tokens.issubset(text_tokens)


def matches_restrictions(product, preferences):
    product_allergens = (
        product.get("allergens") or []
    )
    product_ingredients = (
        product.get("ingredients") or []
    )

    for allergen in preferences.get("allergens", []):
        if (
            contains_term(
                " ".join(product_allergens),
                allergen
            )
            or contains_term(
                " ".join(product_ingredients),
                allergen
            )
        ):
            return False

    ingredient_text = " ".join(product_ingredients)

    for ingredient in preferences.get(
        "avoided_ingredients", []
    ):
        if contains_term(ingredient_text, ingredient):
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
    "mongo": "mung",
    "monggo": "mung",
    "munggo": "mung",
}

GENERAL_CATALOG_QUESTIONS = (
    r"what(?:'s| is) on (?:your|the) menu",
    r"what do you sell",
    r"what (?:bread|products) (?:do you sell|can i buy at la fortuna(?: bakeshop)?)",
    r"what (?:(?:types|kinds) of )?(?:breads?|products) "
    r"(?:(?:do you|does la fortuna(?: bakeshop)?) (?:offer|have|sell)|are available)",
    r"unsa(?:y| ang)? inyong (?:baligya|tinda)",
    r"unsa nga (?:pan|tinapay) (?:ang )?(?:inyong baligya|naa ninyo)",
    r"ano(?: ang|ng) (?:tinda|binebenta) ninyo",
)

GENERAL_RECOMMENDATION_QUESTIONS = (
    r"what (?:bread |products )?do you (?:recommend|suggest)(?: for me)?",
    r"what should i try",
)

LOCAL_CATALOG_PATTERNS = (
    r"naa(?: ba)? (?:moy|kay|mo ug|mo og|kamo'y) (.+)",
    r"naa bay (.+)",
    r"(?:may(?:roon)? ba kayong|patingin ng|pakita (?:ang|ug|og|sa)) (.+)",
    r"may (.+) ba kayo",
    r"(?:anong|ano ang) (.+) na (?:tinda|available) ninyo",
    r"(?:do you carry|do you offer|what can you tell me about) (.+)",
    r"(?:do you sell|do you have|have you got) (.+)",
    r"(?:is|are) (.+) (?:available|in stock)(?: today| now)?",
    r"(?:what are the ingredients (?:of|in)|ingredients (?:of|in)|"
    r"unsa(?:y| ang) (?:mga )?ingredients sa|ano ang (?:mga )?sangkap ng) (.+)",
)

LOCAL_RECOMMENDATION_PATTERNS = (
    r"(?:ganahan ko (?:ug|og)|gusto ko ng|i-recommend (?:ang|ang inyong)|pa-?recommend ng) (.+)",
)

LOCAL_CATALOG_WORDS = {
    "tinapay": "bread",
    "humok": "soft",
    "malambot": "soft",
    "tam-is": "sweet",
    "matamis": "sweet",
    "matam-is": "sweet",
    "palaman": "filling",
    "palamang": "filling",
    "ug": "and",
    "og": "with",
    "at": "and",
    "na": "",
    "nga": "",
    "may": "with",
    "po": "",
}


def classify_catalog_query(message):
    message = canonical_public_prompt(message) or message
    question = message.casefold().replace("’", "'").strip(" ?!.")
    question = re.sub(r"\s+(?:po|palihog|please)$", "", question)

    if any(
        re.fullmatch(pattern, question)
        for pattern in GENERAL_CATALOG_QUESTIONS
    ):
        return "catalog", "show bread"

    if any(
        re.fullmatch(pattern, question)
        for pattern in GENERAL_RECOMMENDATION_QUESTIONS
    ):
        return "recommendation", "recommend bread"

    for verb, patterns in (
        ("show", LOCAL_CATALOG_PATTERNS),
        ("recommend", LOCAL_RECOMMENDATION_PATTERNS),
    ):
        for pattern in patterns:
            match = re.fullmatch(pattern, question)

            if match:
                terms = (
                    LOCAL_CATALOG_WORDS.get(word, word)
                    for word in match[1].split()
                )

                intent = (
                    "catalog" if verb == "show"
                    else "recommendation"
                )

                return intent, verb + " " + " ".join(terms)

    if re.match(
        r"^(show|list|display|tell me about|what products)\b",
        question
    ):
        return "catalog", message

    if re.match(r"^(recommend|suggest)\b", question):
        return "recommendation", message

    return "search", message


# Negative words are deliberately NOT stop words.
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
    "good", "best", "nice", "pair", "go",
    "eat", "that", "only", "other",
    "just", "one",
}

GENERAL_TERMS = {
    "bread", "bakery", "product", "option",
    "food", "catalog", "menu", "bakeshop",
}

BAKERY_CONTEXT_TERMS = {
    "bread", "pastry", "cake", "cookie", "roll", "hopia",
    "ensaymada", "masi", "pie", "tart", "bun", "biscuit",
    "bakery", "bakeshop", "fortuna", "cebu", "osmena",
    "sweet", "savory", "soft", "flaky", "crust", "filling",
    "bean", "mung", "ube", "cheese", "coconut", "buko",
    "peanut", "sesame", "pork", "egg", "butter", "milk",
    "sugar", "kcal", "calorie", "nutrition", "ingredient",
    "merienda", "coffee", "tea", "breakfast", "snack",
    "dessert", "pasalubong", "gift", "box", "morning",
    "afternoon", "tinapay", "pan", "palaman",
}


def search_tokens(value):
    return {
        WORD_ALIASES.get(word, word)
        for word in tokenize(value)
    }


def query_features(query):
    return (
        search_tokens(query)
        - STOP_WORDS
        - GENERAL_TERMS
    )


def is_bakery_related(message):
    tokens = search_tokens(message)
    return bool(tokens & BAKERY_CONTEXT_TERMS)


def recommend_products(
    products,
    preferences=None,
    query="",
    favorite_ids=None,
    limit=3,
    strict=True,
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

        if requested_features:
            if strict and not requested_features.issubset(product_words):
                continue

            if not strict and not matched_words:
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
            reasons.append(
                "Matches your preferred category"
            )

        if product.get("id") in favorite_ids:
            score += 2
            reasons.append(
                "One of your saved favorites"
            )

        if normalize(product.get("verify")) == "verified":
            score += 1

        if not reasons:
            reasons.append(
                "Available in the bakery catalog"
            )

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

    return results[:max(0, min(limit, 15))]
