"""Persist daily LLM request and token reservations."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "provider_usage",
        sa.Column("utc_day", sa.String(10), primary_key=True),
        sa.Column("provider", sa.String(20), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
        sa.Column("reserved_tokens", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("provider_usage")
