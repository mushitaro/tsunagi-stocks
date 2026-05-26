"""real_positions_cache.qty: Integer -> Float (fractional shares support)

Revision ID: 0002
Revises: 0001
Create Date: 2026-04-28
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("real_positions_cache") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
            existing_server_default="0",
            server_default="0.0",
        )


def downgrade() -> None:
    with op.batch_alter_table("real_positions_cache") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Float(),
            type_=sa.Integer(),
            existing_nullable=False,
            existing_server_default="0.0",
            server_default="0",
        )
