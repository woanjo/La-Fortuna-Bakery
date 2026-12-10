from functools import wraps

from flask import Blueprint, current_app, jsonify, request, session
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from ai_personalization import merge_values, PreferenceDataError
from sqlalchemy.orm import selectinload

from extensions import db
from models import Allergen, AuditLog, Ingredient, User

ingredients_bp = Blueprint("ingredients", __name__, url_prefix="/api")

ALLOWED_INGREDIENT_CATEGORIES = [
    "Flours & Grains",
    "Dairy & Eggs",
    "Fats & Oils",
    "Sweeteners",
    "Nuts & Seeds",
    "Fruits & Fillings",
    "Leaveners, Yeast & Spices",
    "Other"
]


# =====================================================
# ADMIN AUTHORIZATION
# Uses the same session contract as product_routes.py.
# =====================================================
def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        user_id = session.get("user_id")

        if not user_id:
            return jsonify({
                "status": "error",
                "message": "Administrator login required."
            }), 401

        user = db.session.get(User, user_id)

        if user is None or not user.is_active or user.role != "admin":
            session.clear()
            return jsonify({
                "status": "error",
                "message": "Administrator access denied."
            }), 403

        return function(*args, **kwargs)

    return wrapper


# =====================================================
# SERIALIZATION AND QUERY HELPERS
# =====================================================
def ingredient_query():
    return Ingredient.query.options(
        selectinload(Ingredient.products),
        selectinload(Ingredient.users),
        selectinload(Ingredient.allergen)
    )


def normalize_ingredient_name(value):
    return " ".join(str(value).strip().casefold().split())


def load_customer_reference_map():
    columns = db.session.execute(text("""
        SELECT column_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND table_name = 'user_preferences'
    """)).scalars().all()

    selected = [
        column for column in
        ("disliked_ingredients", "avoided_ingredients")
        if column in columns
    ]

    if "user_id" not in columns or not selected:
        raise SQLAlchemyError("Customer preference storage unavailable.")

    statement = text(
        "SELECT p.user_id, "
        + ", ".join("p." + column for column in selected)
        + " FROM public.user_preferences p"
        + " JOIN public.users u ON u.id = p.user_id"
        + " WHERE u.role = :role"
    )

    rows = db.session.execute(
        statement, {"role": "customer"}
    ).mappings().all()

    references = {}

    for row in rows:
        try:
            names = merge_values(
                *[row.get(column) for column in selected]
            )
        except PreferenceDataError as error:
            raise SQLAlchemyError(
                "Unable to interpret customer preferences."
            ) from error

        for name in names:
            key = normalize_ingredient_name(name)
            references.setdefault(key, set()).add(row["user_id"])

    return references


def ingredient_customer_count(ingredient, reference_map=None):
    if reference_map is None:
        reference_map = load_customer_reference_map()

    customer_ids = {
        user.id for user in ingredient.users
        if user.role == "customer"
    }

    customer_ids.update(
        reference_map.get(
            normalize_ingredient_name(ingredient.name),
            set()
        )
    )

    return len(customer_ids)


def serialize_ingredient(ingredient, reference_map=None):
    product_names = sorted(
        [product.name for product in ingredient.products],
        key=str.casefold
    )
    product_count = len(ingredient.products)
    customer_count = ingredient_customer_count(ingredient, reference_map)

    return {
        "id": ingredient.id,
        "name": ingredient.name,
        "category": ingredient.category or "Other",
        "allergenId": ingredient.allergen_id,
        "allergenName": ingredient.allergen.name if ingredient.allergen else None,
        "productUsage": product_count,
        "customerUsage": customer_count,
        "totalUsage": product_count + customer_count,
        "productNames": product_names,
        "canDelete": product_count == 0 and customer_count == 0
    }


def clean_ingredient_name(value):
    if not isinstance(value, str):
        raise ValueError("Ingredient name must be text.")

    name = value.strip()

    if not name:
        raise ValueError("Ingredient name is required.")

    if len(name) > 150:
        raise ValueError("Ingredient name must not exceed 150 characters.")

    return name


def clean_ingredient_category(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Ingredient category is required.")

    category = value.strip()

    if category not in ALLOWED_INGREDIENT_CATEGORIES:
        raise ValueError("Please select a valid ingredient category.")

    return category


def clean_allergen_id(value):
    if value is None or value == "":
        return None

    if isinstance(value, bool):
        raise ValueError("Selected allergen is invalid.")

    try:
        allergen_id = int(value)
    except (TypeError, ValueError):
        raise ValueError("Selected allergen is invalid.")

    allergen = db.session.get(Allergen, allergen_id)

    if allergen is None:
        raise ValueError("Selected allergen does not exist.")

    return allergen.id


def find_duplicate_name(name, exclude_id=None):
    query = Ingredient.query.filter(
        db.func.lower(Ingredient.name) == name.casefold()
    )

    if exclude_id is not None:
        query = query.filter(Ingredient.id != exclude_id)

    return query.first()


def record_ingredient_action(user_id, action, ingredient_id, details_text):
    db.session.add(AuditLog(
        actor_id=user_id,
        action=action,
        entity_type="Ingredient",
        entity_id=str(ingredient_id),
        details=f"{action}: {details_text}"
    ))


# =====================================================
# ADMIN INGREDIENT LIST
# Includes relationship counts, categories, and allergens.
# =====================================================
@ingredients_bp.route("/admin/ingredients", methods=["GET"])
@admin_required
def admin_get_ingredients():
    try:
        ingredients = (
            ingredient_query()
            .order_by(Ingredient.name.asc())
            .all()
        )
        allergens = Allergen.query.order_by(Allergen.name.asc()).all()

        reference_map = load_customer_reference_map()
        serialized = [
            serialize_ingredient(item, reference_map)
            for item in ingredients
        ]

        return jsonify({
            "status": "success",
            "count": len(serialized),
            "ingredients": serialized,
            "categories": ALLOWED_INGREDIENT_CATEGORIES,
            "allergens": [
                {"id": allergen.id, "name": allergen.name}
                for allergen in allergens
            ]
        }), 200

    except SQLAlchemyError:
        current_app.logger.exception("Admin ingredient retrieval failed.")
        return jsonify({
            "status": "error",
            "message": "Unable to retrieve ingredients."
        }), 500


# =====================================================
# CREATE INGREDIENT
# =====================================================
@ingredients_bp.route("/admin/ingredients", methods=["POST"])
@admin_required
def admin_create_ingredient():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON request body is required."
        }), 400

    try:
        name = clean_ingredient_name(data.get("name"))
        category = clean_ingredient_category(data.get("category"))
        allergen_id = clean_allergen_id(data.get("allergenId"))

        if find_duplicate_name(name):
            return jsonify({
                "status": "error",
                "message": "An ingredient with that name already exists."
            }), 409

        ingredient = Ingredient(
            name=name,
            category=category,
            allergen_id=allergen_id
        )
        db.session.add(ingredient)
        db.session.flush()

        record_ingredient_action(
            session.get("user_id"),
            "CREATE",
            ingredient.id,
            f"{ingredient.name} ({ingredient.category})"
        )

        db.session.commit()

        saved = ingredient_query().filter_by(id=ingredient.id).first()

        return jsonify({
            "status": "success",
            "message": "Ingredient created successfully.",
            "ingredient": serialize_ingredient(saved)
        }), 201

    except ValueError as error:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(error)}), 400

    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "status": "error",
            "message": "An ingredient with that name already exists."
        }), 409

    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Ingredient creation failed.")
        return jsonify({
            "status": "error",
            "message": "Unable to create ingredient."
        }), 500


# =====================================================
# UPDATE INGREDIENT
# Existing product/customer relationships are preserved.
# =====================================================
@ingredients_bp.route("/admin/ingredients/<int:ingredient_id>", methods=["PUT"])
@admin_required
def admin_update_ingredient(ingredient_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "status": "error",
            "message": "A valid JSON request body is required."
        }), 400

    try:
        ingredient = ingredient_query().filter_by(id=ingredient_id).first()

        if ingredient is None:
            return jsonify({
                "status": "error",
                "message": "Ingredient not found."
            }), 404

        name = clean_ingredient_name(data.get("name"))
        category = clean_ingredient_category(data.get("category"))
        allergen_id = clean_allergen_id(data.get("allergenId"))

        if find_duplicate_name(name, exclude_id=ingredient.id):
            return jsonify({
                "status": "error",
                "message": "Another ingredient already uses that name."
            }), 409

        old_name = ingredient.name
        ingredient.name = name
        ingredient.category = category
        ingredient.allergen_id = allergen_id

        record_ingredient_action(
            session.get("user_id"),
            "UPDATE",
            ingredient.id,
            f"{old_name} -> {name} ({category})"
        )

        db.session.commit()

        saved = ingredient_query().filter_by(id=ingredient.id).first()

        return jsonify({
            "status": "success",
            "message": "Ingredient updated successfully.",
            "ingredient": serialize_ingredient(saved)
        }), 200

    except ValueError as error:
        db.session.rollback()
        return jsonify({"status": "error", "message": str(error)}), 400

    except IntegrityError:
        db.session.rollback()
        return jsonify({
            "status": "error",
            "message": "An ingredient with that name already exists."
        }), 409

    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Ingredient update failed.")
        return jsonify({
            "status": "error",
            "message": "Unable to update ingredient."
        }), 500


# =====================================================
# DELETE INGREDIENT
# Deletion is blocked while any product or customer uses it.
# =====================================================
@ingredients_bp.route("/admin/ingredients/<int:ingredient_id>", methods=["DELETE"])
@admin_required
def admin_delete_ingredient(ingredient_id):
    try:
        ingredient = ingredient_query().filter_by(id=ingredient_id).first()

        if ingredient is None:
            return jsonify({
                "status": "error",
                "message": "Ingredient not found."
            }), 404

        product_count = len(ingredient.products)
        customer_count = ingredient_customer_count(ingredient)

        if product_count or customer_count:
            return jsonify({
                "status": "error",
                "message": (
                    "This ingredient cannot be deleted because it is still "
                    "referenced by existing products or customer preferences."
                ),
                "productUsage": product_count,
                "customerUsage": customer_count
            }), 409

        ingredient_id_value = ingredient.id
        ingredient_name = ingredient.name

        db.session.delete(ingredient)
        record_ingredient_action(
            session.get("user_id"),
            "DELETE",
            ingredient_id_value,
            ingredient_name
        )

        db.session.commit()

        return jsonify({
            "status": "success",
            "message": "Ingredient deleted successfully."
        }), 200

    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Ingredient deletion failed.")
        return jsonify({
            "status": "error",
            "message": "Unable to delete ingredient."
        }), 500