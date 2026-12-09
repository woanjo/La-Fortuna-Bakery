
from datetime import datetime, timedelta, timezone
import json
import math
import re

from flask import Blueprint, jsonify, request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from auth_routes import get_current_customer
from extensions import db
from models import (
    AuditLog,
    Ingredient,
    Product,
)
from product_routes import product_query, serialize_product


recommendation_bp = Blueprint(
    "recommendations",
    __name__,
    url_prefix="/api/recommendations",
)


GOAL_KEYS = (
    "low_calorie",
    "low_sugar",
    "high_protein",
    "high_fiber",
    "low_fat",
    "low_sodium",
)

GOAL_LABELS = {
    "low_calorie": "Low Calorie",
    "low_sugar": "Low Sugar",
    "high_protein": "High Protein",
    "high_fiber": "High Fiber",
    "low_fat": "Low Fat",
    "low_sodium": "Low Sodium",
}

GOAL_ALIASES = {
    "low calorie": "low_calorie",
    "low calories": "low_calorie",
    "low_calorie": "low_calorie",
    "low sugar": "low_sugar",
    "less sugar": "low_sugar",
    "low_sugar": "low_sugar",
    "high protein": "high_protein",
    "protein rich": "high_protein",
    "high_protein": "high_protein",
    "high fiber": "high_fiber",
    "fiber rich": "high_fiber",
    "high_fiber": "high_fiber",
    "low fat": "low_fat",
    "low_fat": "low_fat",
    "low sodium": "low_sodium",
    "low salt": "low_sodium",
    "low_sodium": "low_sodium",
}

ALLERGEN_SYNONYMS = {
    "milk": "dairy",
    "dairy": "dairy",
    "gatas": "dairy",
    "evaporated milk": "dairy",
    "condensed milk": "dairy",
    "butter": "dairy",
    "keso": "dairy",
    "cheese": "dairy",
    "lactose": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "itlog": "egg",
    "salted egg": "egg",
    "egg wash": "egg",
    "custard": "egg",
    "peanut": "peanut",
    "peanuts": "peanut",
    "mani": "peanut",
    "tree nut": "nuts",
    "tree nuts": "nuts",
    "nut": "nuts",
    "nuts": "nuts",
    "pili": "nuts",
    "almond": "nuts",
    "walnut": "nuts",
    "kasuy": "nuts",
    "cashew": "nuts",
    "wheat": "wheat",
    "gluten": "wheat",
    "harina": "wheat",
    "bread flour": "wheat",
    "cake flour": "wheat",
    "soy": "soy",
    "soya": "soy",
    "soy lecithin": "soy",
    "toyo": "soy",
    "soy sauce": "soy",
    "tausi": "soy",
    "sesame": "sesame",
    "linga": "sesame",
    "sesame seeds": "sesame",
    "sesame oil": "sesame",
}

AVOIDED_SYNONYMS = {
    "lard / pork fat": ("lard", "pork fat", "mantika", "baboy", "pork", "chicharon"),
    "lard": ("lard", "pork fat", "mantika", "baboy", "pork"),
    "pork": ("pork", "baboy", "lard", "mantika", "asado", "pork floss", "hamonado"),
    "refined white sugar": ("white sugar", "refined sugar", "sugar", "asukal"),
    "margarine / shortening": ("margarine", "shortening", "vegetable shortening"),
    "grated coconut / copra": ("coconut", "niyog", "bukayo", "macapuno", "copra"),
    "coconut": ("coconut", "niyog", "bukayo", "macapuno", "copra"),
    "processed / cheddar cheese": ("cheese", "cheddar", "keso", "queso"),
    "cheese": ("cheese", "cheddar", "keso", "queso"),
    "artificial food coloring": ("food coloring", "coloring", "red dye", "yellow dye"),
    "raisins": ("raisins", "pasas"),
    "cinnamon": ("cinnamon", "kanela"),
}


PREF_COLUMN_CANDIDATES = (
    "allergens",
    "dietary_allergens",
    "dietary_goals",
    "nutrition_goals",
    "health_goals",
    "preferred_categories",
    "bread_preferences",
    "disliked_ingredients",
    "avoided_ingredients",
    "sugar_limit",
    "fiber_goal",
    "primary_style",
)


# =====================================================
# GENERAL HELPERS
# =====================================================

def _norm(value):
    return " ".join(str(value or "").strip().lower().split())


def _split_terms(value):
    raw = str(value or "").strip()
    if not raw:
        return []
    parts = [p.strip() for p in raw.split("/") if p.strip()]
    return parts if len(parts) > 1 else [raw]


def _canonical_allergen_tokens(value):
    tokens = set()

    for part in _split_terms(value):
        normed = _norm(part)

        if normed:
            tokens.add(ALLERGEN_SYNONYMS.get(normed, normed))

    return tokens


def _expand_avoided_tokens(value):
    normed = _norm(value)

    if not normed:
        return set()

    if normed in AVOIDED_SYNONYMS:
        return set(AVOIDED_SYNONYMS[normed])

    tokens = set()

    for part in _split_terms(value):
        p_norm = _norm(part)

        if not p_norm:
            continue

        if p_norm in AVOIDED_SYNONYMS:
            tokens.update(AVOIDED_SYNONYMS[p_norm])
        else:
            tokens.add(p_norm)

    return tokens


def _to_float(value):
    if value is None or value == "":
        return None

    try:
        result = float(value)

        if not math.isfinite(result):
            return None

        return result

    except (TypeError, ValueError):
        return None


def _deserialize_list(raw_val):
    if not raw_val:
        return []

    if isinstance(raw_val, (list, tuple)):
        return [
            str(x).strip()
            for x in raw_val
            if str(x).strip()
        ]

    if isinstance(raw_val, str):
        val = raw_val.strip()

        if not val or _norm(val) == "not set":
            return []

        if val.startswith("["):
            try:
                parsed = json.loads(val)

                if isinstance(parsed, list):
                    return [
                        str(x).strip()
                        for x in parsed
                        if str(x).strip()
                    ]

            except ValueError:
                pass

        return [
            x.strip()
            for x in re.split(r"[,;|]+", val)
            if x.strip()
        ]

    return []


def _merge_unique(*groups):
    merged = []
    seen = set()

    for group in groups:
        for item in _deserialize_list(group):
            key = _norm(item)

            if key and key != "not set" and key not in seen:
                seen.add(key)
                merged.append(item)

    return merged


def _parse_goal_tokens(values):
    found = []

    for item in _deserialize_list(values):
        key = GOAL_ALIASES.get(_norm(item))

        if key and key not in found:
            found.append(key)

    return found


# =====================================================
# LOAD CUSTOMER PREFERENCES
# =====================================================

def _load_sql_preferences(user_id):
    try:
        existing_cols = set(
            db.session.execute(
                text("""
                    SELECT column_name
                    FROM information_schema.columns
                    WHERE table_schema = 'public'
                      AND table_name = 'user_preferences'
                """)
            ).scalars().all()
        )

    except SQLAlchemyError:
        db.session.rollback()
        return {}

    if "user_id" not in existing_cols:
        return {}

    selected = [
        col for col in PREF_COLUMN_CANDIDATES
        if col in existing_cols
    ]

    if not selected:
        return {}

    try:
        row = db.session.execute(
            text(
                "SELECT " + ", ".join(selected)
                + " FROM public.user_preferences "
                "WHERE user_id = :uid LIMIT 1"
            ),
            {"uid": user_id},
        ).mappings().first()

    except SQLAlchemyError:
        db.session.rollback()
        return {}

    return dict(row) if row else {}


def extract_user_profile(user):
    sql_prefs = _load_sql_preferences(user.id)

    orm_allergens = list(user.allergens or [])
    orm_avoided = list(user.avoided_ingredients or [])
    orm_bread_prefs = list(user.bread_preferences or [])

    allergen_names = _merge_unique(
        sql_prefs.get("allergens"),
        sql_prefs.get("dietary_allergens"),
        [a.name for a in orm_allergens],
    )

    avoided_names = _merge_unique(
        sql_prefs.get("disliked_ingredients"),
        sql_prefs.get("avoided_ingredients"),
        [i.name for i in orm_avoided],
    )

    bread_pref_names = _merge_unique(
        sql_prefs.get("preferred_categories"),
        sql_prefs.get("bread_preferences"),
        [b.name for b in orm_bread_prefs],
    )

    raw_goal_sources = _merge_unique(
        sql_prefs.get("dietary_goals"),
        sql_prefs.get("nutrition_goals"),
        sql_prefs.get("health_goals"),
        sql_prefs.get("sugar_limit"),
        sql_prefs.get("fiber_goal"),
        sql_prefs.get("primary_style"),
    )

    if user.preferences is not None:
        raw_goal_sources = _merge_unique(
            raw_goal_sources,
            user.preferences.sugar_limit,
            user.preferences.fiber_goal,
            user.preferences.primary_style,
        )

    goals = _parse_goal_tokens(raw_goal_sources)

    favorite_ids = {
        int(fav.product_id)
        for fav in (user.favorites or [])
        if fav.product_id is not None
    }

    allergen_keys = set()

    for key in [
        *allergen_names,
        *(a.slug for a in orm_allergens if a.slug),
    ]:
        allergen_keys.update(_canonical_allergen_tokens(key))

    avoided_keys = set()

    for name in avoided_names:
        avoided_keys.update(_expand_avoided_tokens(name))

    bread_pref_keys = set()

    for key in [
        *bread_pref_names,
        *(b.slug for b in orm_bread_prefs if b.slug),
    ]:
        for part in _split_terms(key):
            normed = _norm(part)

            if normed:
                bread_pref_keys.add(normed)

    return {
        "allergen_ids": {a.id for a in orm_allergens},
        "allergen_names": allergen_names,
        "allergen_keys": allergen_keys,
        "avoided_ids": {i.id for i in orm_avoided},
        "avoided_names": avoided_names,
        "avoided_keys": avoided_keys,
        "bread_pref_ids": {b.id for b in orm_bread_prefs},
        "bread_pref_names": bread_pref_names,
        "bread_pref_keys": bread_pref_keys,
        "dietary_goals": goals,
        "favorite_ids": favorite_ids,
    }


# =====================================================
# STAGE 1: DIETARY SAFETY FILTER
# =====================================================

def check_product_safety(product, profile):
    reasons = []

    prod_allergens = list(product.allergens or [])
    prod_ingredients = list(product.ingredients or [])

    if profile["allergen_ids"] or profile["allergen_keys"]:

        for allergen in prod_allergens:
            prod_tokens = (
                _canonical_allergen_tokens(allergen.slug)
                | _canonical_allergen_tokens(allergen.name)
            )

            if (
                allergen.id in profile["allergen_ids"]
                or prod_tokens & profile["allergen_keys"]
            ):
                reasons.append(f"Contains {allergen.name}")

        for ing in prod_ingredients:

            if ing.allergen is not None:
                ing_a_tokens = (
                    _canonical_allergen_tokens(ing.allergen.slug)
                    | _canonical_allergen_tokens(ing.allergen.name)
                )

                if (
                    ing.allergen.id in profile["allergen_ids"]
                    or ing_a_tokens & profile["allergen_keys"]
                ):
                    reasons.append(
                        f"Made with {ing.name} ({ing.allergen.name})"
                    )

            ing_tokens = _canonical_allergen_tokens(ing.name)

            if ing_tokens & profile["allergen_keys"]:
                reasons.append(f"Made with {ing.name}")

    if profile["avoided_ids"] or profile["avoided_keys"]:

        for ing in prod_ingredients:
            if ing.id in profile["avoided_ids"]:
                reasons.append(f"Contains {ing.name}")
                continue

            ing_norm = _norm(ing.name)

            for av_key in profile["avoided_keys"]:
                if av_key and (
                    av_key in ing_norm or ing_norm in av_key
                ):
                    reasons.append(f"Contains {ing.name}")

    deduped_reasons = list(dict.fromkeys(reasons))

    return len(deduped_reasons) == 0, deduped_reasons


# =====================================================
# STAGE 2: NUTRITION NORMALIZATION
# =====================================================

NUTRITION_FIELDS = {
    "low_calorie": ("calories", True),
    "low_sugar": ("sugar_g", True),
    "high_protein": ("protein_g", False),
    "high_fiber": ("fiber_g", False),
    "low_fat": ("fat_g", True),
    "low_sodium": ("sodium_mg", True),
}


def compute_catalog_bounds(products):
    fields = (
        "calories",
        "sugar_g",
        "protein_g",
        "fiber_g",
        "fat_g",
        "sodium_mg",
    )

    bounds = {}

    for field in fields:
        vals = [
            _to_float(getattr(product, field, None))
            for product in products
        ]

        vals = [value for value in vals if value is not None]

        bounds[field] = (
            (min(vals), max(vals))
            if vals else None
        )

    return bounds


def _normalize_trait(value, bounds, invert=False):
    """
    Missing values return None instead of 0.5.
    This prevents missing nutrition data from receiving ranking credit.
    """
    val = _to_float(value)

    if val is None or bounds is None:
        return None

    min_val, max_val = bounds

    if max_val <= min_val:
        score = 1.0
    else:
        score = (val - min_val) / (max_val - min_val)
        score = max(0.0, min(1.0, score))

    return (1.0 - score) if invert else score


def build_product_vector(product, bounds, profile):
    """
    Builds a product vector.

    Missing nutritional values remain None.
    Category and favorite matching are retained.
    """

    low_cal = _normalize_trait(
        product.calories,
        bounds["calories"],
        invert=True,
    )

    low_sugar = _normalize_trait(
        product.sugar_g,
        bounds["sugar_g"],
        invert=True,
    )

    high_protein = _normalize_trait(
        product.protein_g,
        bounds["protein_g"],
        invert=False,
    )

    high_fiber = _normalize_trait(
        product.fiber_g,
        bounds["fiber_g"],
        invert=False,
    )

    low_fat = _normalize_trait(
        product.fat_g,
        bounds["fat_g"],
        invert=True,
    )

    low_sodium = _normalize_trait(
        product.sodium_mg,
        bounds["sodium_mg"],
        invert=True,
    )

    prod_pref_ids = {
        bp.id for bp in (product.bread_preferences or [])
    }

    prod_pref_keys = set()

    for bp in (product.bread_preferences or []):
        for key in (bp.slug, bp.name):
            for part in _split_terms(key):
                if _norm(part):
                    prod_pref_keys.add(_norm(part))

    if product.category and product.category.name:
        for part in _split_terms(product.category.name):
            if _norm(part):
                prod_pref_keys.add(_norm(part))

    cat_match = 0.0

    if profile["bread_pref_ids"] & prod_pref_ids:
        cat_match = 1.0

    elif any(
        uk in pk or pk in uk
        for uk in profile["bread_pref_keys"]
        for pk in prod_pref_keys
        if uk and pk
    ):
        cat_match = 1.0

    fav_match = (
        1.0
        if product.id in profile["favorite_ids"]
        else 0.0
    )

    return [
        low_cal,
        low_sugar,
        high_protein,
        high_fiber,
        low_fat,
        low_sodium,
        cat_match,
        fav_match,
    ]


def build_user_vector(profile):
    goals = set(profile["dietary_goals"])

    has_bread_prefs = bool(
        profile["bread_pref_ids"] or profile["bread_pref_keys"]
    )

    has_favorites = bool(profile["favorite_ids"])

    return [
        1.0 if "low_calorie" in goals else 0.0,
        1.0 if "low_sugar" in goals else 0.0,
        1.0 if "high_protein" in goals else 0.0,
        1.0 if "high_fiber" in goals else 0.0,
        1.0 if "low_fat" in goals else 0.0,
        1.0 if "low_sodium" in goals else 0.0,
        1.2 if has_bread_prefs else 0.0,
        0.5 if has_favorites else 0.0,
    ]


def cosine_similarity(vec_a, vec_b):
    """
    Calculates cosine similarity using only available features.
    Missing nutritional features are ignored rather than treated as 0.5.
    """

    pairs = [
        (a, b)
        for a, b in zip(vec_a, vec_b)
        if a is not None and a > 0.0 and b is not None
    ]

    if not pairs:
        return 0.0

    dot = sum(a * b for a, b in pairs)

    norm_a = math.sqrt(sum(a * a for a, _ in pairs))
    norm_b = math.sqrt(sum(b * b for _, b in pairs))

    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0

    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


# =====================================================
# NUTRITION INFORMATION STATUS
# =====================================================

def get_missing_nutrition(product, goals):
    missing = []

    for goal in goals:
        field_info = NUTRITION_FIELDS.get(goal)

        if not field_info:
            continue

        field, _ = field_info

        if _to_float(getattr(product, field, None)) is None:
            missing.append(field)

    return missing


def get_nutrition_notice(product, goals):
    missing = get_missing_nutrition(product, goals)

    if not missing:
        return None

    return "Nutrition information unavailable"


# =====================================================
# STAGE 3: RECOMMENDATION EXPLANATIONS
# =====================================================

def explain_match(product, prod_vec, profile):
    reasons = []

    goals = set(profile["dietary_goals"])

    kcal = _to_float(product.calories)
    sugar = _to_float(product.sugar_g)
    protein = _to_float(product.protein_g)
    fiber = _to_float(product.fiber_g)
    fat = _to_float(product.fat_g)
    sodium = _to_float(product.sodium_mg)

    if prod_vec[6] is not None and prod_vec[6] > 0.0:
        cat_label = (
            product.category.name
            if product.category
            else "preferred"
        )

        reasons.append(
            f"From your favorite {cat_label} selection"
        )

    if "low_sugar" in goals and sugar is not None:
        reasons.append(
            f"Recorded sugar content: {sugar:g}g per serving"
        )

    if "low_calorie" in goals and kcal is not None:
        reasons.append(
            f"Recorded calories: {kcal:g} kcal per serving"
        )

    if "high_protein" in goals and protein is not None:
        reasons.append(
            f"Recorded protein: {protein:g}g per serving"
        )

    if "high_fiber" in goals and fiber is not None:
        reasons.append(
            f"Recorded fiber: {fiber:g}g per serving"
        )

    if "low_fat" in goals and fat is not None:
        reasons.append(
            f"Recorded fat: {fat:g}g per serving"
        )

    if "low_sodium" in goals and sodium is not None:
        reasons.append(
            f"Recorded sodium: {sodium:g}mg per serving"
        )

    if profile["allergen_names"]:
        reasons.append(
            f"Product allergen records do not list: "
            f"{', '.join(profile['allergen_names'])}"
        )

    if profile["avoided_names"]:
        reasons.append(
            f"Product ingredient records do not list: "
            f"{', '.join(profile['avoided_names'])}"
        )

    if prod_vec[7] is not None and prod_vec[7] > 0.0:
        reasons.append(
            "One of your saved La Fortuna favorites"
        )

    if not reasons:
        cat_label = (
            product.category.name
            if product.category
            else "La Fortuna Bakeshop"
        )

        if _norm(product.verification_status) == "verified":
            reasons.append(
                f"Verified {cat_label} recipe from our Cebu bakeshop"
            )
        else:
            reasons.append(
                f"La Fortuna {cat_label} selection"
            )

    return reasons


# =====================================================
# AUDIT LOG
# =====================================================

def log_recommendation_activity(
    user_id,
    recommended_count,
    excluded_count,
):
    try:
        cutoff = (
            datetime.now(timezone.utc)
            - timedelta(minutes=15)
        )

        recent = (
            AuditLog.query.filter(
                AuditLog.actor_id == user_id,
                AuditLog.action == "RECOMMENDATION_RUN",
                AuditLog.created_at >= cutoff,
            )
            .first()
        )

        if recent is not None:
            return

        entry = AuditLog(
            actor_id=user_id,
            action="RECOMMENDATION_RUN",
            entity_type="recommendation",
            entity_id=str(user_id),
            details=(
                f"Tailored {recommended_count} La Fortuna "
                f"bakeshop picks ({excluded_count} excluded "
                f"by dietary/allergen filters)."
            ),
        )

        db.session.add(entry)
        db.session.commit()

    except SQLAlchemyError:
        db.session.rollback()


# =====================================================
# RECOMMENDATION ENDPOINT
# =====================================================

@recommendation_bp.route("", methods=["GET"])
def get_recommendations():

    try:
        user = get_current_customer()

    except SQLAlchemyError:
        db.session.rollback()

        return jsonify({
            "status": "error",
            "message": (
                "Customer verification is temporarily unavailable."
            ),
        }), 503

    if user is None:
        return jsonify({
            "status": "error",
            "message": "Customer login required.",
        }), 401

    search_query = _norm(request.args.get("q", ""))

    try:
        products = (
            product_query()
            .options(
                selectinload(Product.ingredients).selectinload(
                    Ingredient.allergen
                ),
                selectinload(Product.bread_preferences),
                selectinload(Product.allergens),
                selectinload(Product.category),
            )
            .filter(Product.status == "Active")
            .order_by(Product.id.asc())
            .all()
        )

        profile = extract_user_profile(user)

        bounds = compute_catalog_bounds(products)

        user_vec = build_user_vector(profile)

        has_active_targets = any(
            weight > 0.0
            for weight in user_vec
        )

        safe_entries = []
        excluded_count = 0

        for product in products:

            is_safe, _ = check_product_safety(
                product,
                profile,
            )

            if not is_safe:
                excluded_count += 1
                continue

            if search_query:
                searchable = _norm(
                    " ".join([
                        product.name or "",
                        product.description or "",
                        (
                            product.category.name
                            if product.category
                            else ""
                        ),
                        *[
                            ing.name
                            for ing in (product.ingredients or [])
                        ],
                    ])
                )

                if search_query not in searchable:
                    continue

            prod_vec = build_product_vector(
                product,
                bounds,
                profile,
            )

            missing_nutrition = get_missing_nutrition(
                product,
                profile["dietary_goals"],
            )

            if has_active_targets:
                sim = cosine_similarity(
                    user_vec,
                    prod_vec,
                )

                match_score = round(sim * 100)

                # Products missing selected nutritional data
                # remain visible, but appear lower in ranking.
                if missing_nutrition:
                    match_score = max(
                        0,
                        match_score - (15 * len(missing_nutrition)),
                    )

            else:
                base = 75

                if _norm(product.verification_status) == "verified":
                    base += 15

                if product.id in profile["favorite_ids"]:
                    base += 10

                match_score = min(100, base)

            reasons = explain_match(
                product,
                prod_vec,
                profile,
            )

            serialized = serialize_product(product)

            serialized["match_score"] = match_score
            serialized["match_reasons"] = reasons
            serialized["primary_reason"] = reasons[0]

            serialized["bread_preferences"] = [
                bp.name
                for bp in (product.bread_preferences or [])
            ]

            serialized["missing_nutrition_fields"] = (
                missing_nutrition
            )

            serialized["nutrition_notice"] = (
                get_nutrition_notice(
                    product,
                    profile["dietary_goals"],
                )
            )

            serialized["has_complete_nutrition_for_goals"] = (
                len(missing_nutrition) == 0
            )

            safe_entries.append(serialized)

        safe_entries.sort(
            key=lambda item: (
                -item["match_score"],
                0 if item["has_complete_nutrition_for_goals"] else 1,
                0 if _norm(item.get("verify")) == "verified" else 1,
                item.get("name", "").lower(),
            )
        )

        log_recommendation_activity(
            user_id=user.id,
            recommended_count=len(safe_entries),
            excluded_count=excluded_count,
        )

        return jsonify({
            "status": "success",
            "engine": "La Fortuna Bakeshop Personalization",
            "algorithm": (
                "Constraint-Filtered Content-Based Cosine Similarity"
            ),
            "is_personalized": bool(
                profile["allergen_names"]
                or profile["avoided_names"]
                or profile["bread_pref_names"]
                or profile["dietary_goals"]
                or profile["favorite_ids"]
            ),
            "preferences_summary": {
                "allergens": profile["allergen_names"],
                "avoided_ingredients": profile["avoided_names"],
                "bread_preferences": profile["bread_pref_names"],
                "dietary_goals": [
                    GOAL_LABELS.get(goal, goal)
                    for goal in profile["dietary_goals"]
                ],
                "dietary_goal_keys": profile["dietary_goals"],
            },
            "stats": {
                "total_active_catalog": len(products),
                "recommended_count": len(safe_entries),
                "excluded_count": excluded_count,
                "incomplete_nutrition_count": sum(
                    1
                    for item in safe_entries
                    if not item["has_complete_nutrition_for_goals"]
                ),
            },
            "recommendations": safe_entries,
        }), 200

    except SQLAlchemyError:
        db.session.rollback()

        return jsonify({
            "status": "error",
            "message": (
                "Unable to load bakeshop picks right now."
            ),
        }), 503
