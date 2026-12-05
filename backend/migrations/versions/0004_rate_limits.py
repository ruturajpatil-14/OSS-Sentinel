"""Shared fixed-window rate limits."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "api_rate_limits",
        sa.Column("window", sa.BigInteger(), primary_key=True),
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("hits", sa.Integer(), nullable=False),
    )


def downgrade():
    op.drop_table("api_rate_limits")
