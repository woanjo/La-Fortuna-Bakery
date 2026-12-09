import json

from sqlalchemy import text

from extensions import db


PREFERENCE_COLUMNS = {
    "allergens": (
        "allergens",
        "dietary_allergens",
    ),
    "bread_preferences": (
        "preferred_categories",
        "bread_preferences",
    ),
    "avoided_ingredients": (
        "disliked_ingredients",
        "avoided_ingredients",
    ),
}

EMPTY_ALLERGEN_LABELS = {"none", "null", "no allergies", "no known allergies", "no allergens"}


class PreferenceDataError(Exception):
    """Raised when saved preferences cannot be interpreted."""


def deserialize_list(value):
    if value is None:
        return []

    if isinstance(value, str):
        value = value.strip()

        if value.casefold() in {"", "null", "{}", '"null"'}:
            return []

        if value.startswith("["):
            try:
                value = json.loads(value)
            except json.JSONDecodeError as error:
                raise PreferenceDataError(
                    "Invalid preference data."
                ) from error
        else:
            value = value.split(",")

    if not isinstance(value, (list, tuple)):
        raise PreferenceDataError(
            "Unsupported preference format."
        )

    if any(not isinstance(item, str) for item in value):
        raise PreferenceDataError(
            "Invalid preference item."
        )

    return [
        item.strip()
        for item in value
        if item.strip()
    ]


def merge_values(*groups):
    results = []
    seen = set()

    for group in groups:
        for value in deserialize_list(group):
            key = value.casefold()

            if key not in seen:
                seen.add(key)
                results.append(value)

    return results


def load_saved_preferences(user_id):
    columns = db.session.execute(
        text("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = 'public'
              AND table_name = 'user_preferences'
        """)
    ).scalars().all()

    if "user_id" not in columns:
        raise PreferenceDataError(
            "Preference storage is unavailable."
        )

    selected_columns = [
        column
        for aliases in PREFERENCE_COLUMNS.values()
        for column in aliases
        if column in columns
    ]

    if not selected_columns:
        return {key: [] for key in PREFERENCE_COLUMNS}

    # Column names originate from the fixed allowlist above.
    # The authenticated user ID is a bound SQL parameter.
    statement = text(
        "SELECT " + ", ".join(selected_columns)
        + " FROM public.user_preferences"
        + " WHERE user_id = :uid"
    )

    rows = db.session.execute(
        statement,
        {"uid": user_id}
    ).mappings().all()

    preferences = {}

    for key, aliases in PREFERENCE_COLUMNS.items():
        preferences[key] = merge_values(
            *[
                row.get(column)
                for row in rows
                for column in aliases
                if column in selected_columns
            ]
        )

    return preferences


def load_customer_context(user):
    saved = load_saved_preferences(user.id)

    preferences = {
        "allergens": [
            value for value in merge_values(saved["allergens"], [item.name for item in user.allergens])
            if value.casefold() not in EMPTY_ALLERGEN_LABELS
        ],
        "bread_preferences": merge_values(
            saved["bread_preferences"],
            [item.name for item in user.bread_preferences],
        ),
        "avoided_ingredients": merge_values(
            saved["avoided_ingredients"],
            [item.name for item in user.avoided_ingredients],
        ),
    }

    favorite_ids = sorted({
        favorite.product_id
        for favorite in user.favorites
    })

    return preferences, favorite_ids
