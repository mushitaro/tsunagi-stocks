"""Allow real-account trading + per-portfolio auto-trade toggle.

Revision ID: 0003
Revises: 0002
Create Date: 2026-04-28

Changes:
  - portfolios: add `auto_trade_enabled INTEGER NOT NULL DEFAULT 1`.
    For existing REAL portfolios, set 0 (manual-only by default).
  - portfolios: drop CHECK `ck_portfolio_role_env` so REAL+AUTO_TRADE is allowed.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.add_column(
            sa.Column(
                "auto_trade_enabled",
                sa.Integer(),
                nullable=False,
                server_default="1",
            )
        )
        # Drop the strict role+env CHECK; REAL + AUTO_TRADE is now legal.
        batch.drop_constraint("ck_portfolio_role_env", type_="check")

    # Existing REAL portfolios should default to manual-only (auto_trade_enabled=0).
    op.execute(
        "UPDATE portfolios SET auto_trade_enabled = 0 WHERE trd_env = 'REAL'"
    )


def downgrade() -> None:
    with op.batch_alter_table("portfolios") as batch:
        batch.create_check_constraint(
            "ck_portfolio_role_env",
            "(role = 'OBSERVE') OR (role = 'AUTO_TRADE' AND trd_env = 'SIMULATE')",
        )
        batch.drop_column("auto_trade_enabled")
