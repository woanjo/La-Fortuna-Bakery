import csv
from pathlib import Path

from app import app
from models import Product
from product_routes import product_query


def export_dataset():
    out_dir = Path(__file__).resolve().parent / "data"
    out_dir.mkdir(exist_ok=True)
    out_file = out_dir / "la_fortuna_bread_dataset.csv"

    with app.app_context():
        products = (
            product_query()
            .filter(Product.status == "Active")
            .order_by(Product.id.asc())
            .all()
        )

        fieldnames = [
            "product_id",
            "code",
            "name",
            "category",
            "serving_size",
            "calories",
            "sugar_g",
            "protein_g",
            "fat_g",
            "fiber_g",
            "sodium_mg",
            "ingredients",
            "allergens",
            "cross_contact_notes",
            "verification_status",
        ]

        with out_file.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            for p in products:
                writer.writerow({
                    "product_id": p.id,
                    "code": p.code,
                    "name": p.name,
                    "category": p.category.name if p.category else "",
                    "serving_size": p.serving_size or "",
                    "calories": float(p.calories) if p.calories is not None else "",
                    "sugar_g": float(p.sugar_g) if p.sugar_g is not None else "",
                    "protein_g": float(p.protein_g) if p.protein_g is not None else "",
                    "fat_g": float(p.fat_g) if p.fat_g is not None else "",
                    "fiber_g": float(p.fiber_g) if p.fiber_g is not None else "",
                    "sodium_mg": float(p.sodium_mg) if p.sodium_mg is not None else "",
                    "ingredients": "; ".join(i.name for i in p.ingredients),
                    "allergens": "; ".join(a.name for a in p.allergens),
                    "cross_contact_notes": p.cross_contact_notes or "",
                    "verification_status": p.verification_status or "",
                })

        print(f"Exported {len(products)} active breads to {out_file}")


if __name__ == "__main__":
    export_dataset()