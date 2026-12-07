"""Add PostgreSQL binary image storage.

Revision ID: 2ba0d16794ae
Revises: 8cd6e04de9b2
"""

from alembic import op
import sqlalchemy as sa


revision = "2ba0d16794ae"
down_revision = "8cd6e04de9b2"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "stored_images",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("kind", sa.String(7), nullable=False),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="CASCADE"), unique=True),
        sa.Column("pending", sa.Boolean(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "(kind = 'profile' AND owner_id IS NOT NULL AND product_id IS NULL) OR "
            "(kind = 'product' AND ((pending AND owner_id IS NOT NULL AND product_id IS NULL) OR "
            "(NOT pending AND owner_id IS NULL AND product_id IS NOT NULL)))",
            name="ck_stored_images_owner",
        ),
        sa.CheckConstraint(
            "length(content) > 0 AND ((kind = 'profile' AND length(content) < 100000) OR "
            "(kind = 'product' AND length(content) < 250000))",
            name="ck_stored_images_size",
        ),
    )
    op.create_index(
        "ix_stored_images_owner_pending_created", "stored_images", ["owner_id", "pending", "created_at"]
    )


def downgrade():
    op.execute("UPDATE users SET profile_image_url = NULL WHERE profile_image_url LIKE 'db-image:%'")
    op.execute("UPDATE products SET image_url = NULL, image_filename = NULL, image_metadata = NULL "
               "WHERE image_url LIKE '/api/products/images/%'")
    op.drop_table("stored_images")
