"""Convert simulation_equity_curve.position_qty and simulation_trades.qty to Float.

moomoo Japan supports fractional shares (e.g. 0.3109 株). Migration 0004 already
converted the live trade tables (trade_states / orders / executions) to Float,
but the historical-simulation tables were missed. Convert them so the
recommender / simulator can model sub-share positions for small budgets.

Revision ID: 0005
Revises: 0004
Create Date: 2026-04-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("simulation_equity_curve") as batch:
        batch.alter_column(
            "position_qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
        )
    with op.batch_alter_table("simulation_trades") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Integer(),
            type_=sa.Float(),
            existing_nullable=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("simulation_trades") as batch:
        batch.alter_column(
            "qty",
            existing_type=sa.Float(),
            type_=sa.Integer(),
            existing_nullable=False,
        )
    with op.batch_alter_table("simulation_equity_curve") as batch:
        batch.alter_column(
            "position_qty",
            existing_type=sa.Float(),
            type_=sa.Integer(),
            existing_nullable=False,
        )
