"""Add daily AI usage counters.

Revision ID: 8cd6e04de9b2
Revises: 05e5418c0fde
"""

from alembic import op
import sqlalchemy as sa


revision = "8cd6e04de9b2"
down_revision = "05e5418c0fde"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "ai_global_daily_usage",
        sa.Column("usage_date", sa.Date(), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint("attempts >= 0", name="ck_ai_global_attempts_nonnegative"),
    )
    op.create_table(
        "ai_customer_daily_usage",
        sa.Column(
            "customer_id", sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("usage_date", sa.Date(), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.CheckConstraint("attempts BETWEEN 0 AND 20", name="ck_ai_customer_attempts_range"),
    )


def downgrade():
    op.drop_table("ai_customer_daily_usage")
    op.drop_table("ai_global_daily_usage")
