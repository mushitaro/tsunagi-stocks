"""Add Portfolio.virtual_capital_jpy and convert qty fields to Float (fractional support).

Revision ID: 0004
Revises: 0003
Create Date: 2026-04-28
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.add_column(
            sa.Column(
                "virtual_capital_jpy",
                sa.Float(),
                nullable=False,
                server_default="1000000.0",
            )
        )

    # qty fields → Float (supports fractional shares from moomoo Japan etc.)
    with op.batch_alter_table("trade_states") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
            existing_server_default="0",
            server_default="0.0",
        )
    with op.batch_alter_table("orders") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
        )
    with op.batch_alter_table("executions") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("executions") as batch:
        batch.alter_column("qty", type_=sa.Integer(), existing_type=sa.Float(), existing_nullable=False)
    with op.batch_alter_table("orders") as batch:
        batch.alter_column("qty", type_=sa.Integer(), existing_type=sa.Float(), existing_nullable=False)
    with op.batch_alter_table("trade_states") as batch:
        batch.alter_column(
            "qty", type_=sa.Integer(), existing_type=sa.Float(),
            existing_nullable=False, server_default="0",
        )
    with op.batch_alter_table("portfolios") as batch:
        batch.drop_column("virtual_capital_jpy")
