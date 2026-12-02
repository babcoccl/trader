"""add vol_index table (spec P3.2)

Revision ID: 9b4e2f1a8c30
Revises: 8a3f1c2d9e45
Create Date: 2026-12-01 21:10:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9b4e2f1a8c30"
down_revision: str | None = "8a3f1c2d9e45"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(38, 18)


def upgrade() -> None:
    op.create_table(
        "vol_index",
        sa.Column("symbol", sa.String(16), primary_key=True),
        sa.Column("time", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("open", MONEY, nullable=False),
        sa.Column("high", MONEY, nullable=False),
        sa.Column("low", MONEY, nullable=False),
        sa.Column("close", MONEY, nullable=False),
        sa.Column(
            "source",
            sa.String(32),
            nullable=False,
            server_default=sa.text("'deribit'"),
        ),
    )
    op.create_index("ix_vol_index_time", "vol_index", ["time"])


def downgrade() -> None:
    op.drop_index("ix_vol_index_time", table_name="vol_index")
    op.drop_table("vol_index")
