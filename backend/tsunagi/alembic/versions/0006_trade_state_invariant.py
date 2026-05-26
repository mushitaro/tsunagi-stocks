"""Add CHECK constraint: HOLDING implies qty > 0.

A TradeState row with state='HOLDING' but qty=0 is logically inconsistent
(claims to hold a position with zero shares) and has historically caused the
state machine to compute zero-qty SELLs and the orchestrator to misroute
fills. Enforce the invariant at the DB level so any code path that violates
it (a buggy fill apply, a partial migration, a manual SQL edit) errors out
loudly instead of silently corrupting state.

The other states are intentionally not constrained:
  INIT / WAITING_AFTER_PROFIT / WAITING_AFTER_LOSS — qty must be 0
  DISABLED / ERROR — qty may be 0 or carry residual that the user can resolve

Only HOLDING is the "I have shares" state and therefore requires qty > 0.

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-29
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Defensive cleanup: any pre-existing inconsistent rows would fail the
    # CHECK below. Repair them by demoting state to INIT before adding the
    # constraint.
    op.execute(
        "UPDATE trade_states SET state = 'INIT' "
        "WHERE state = 'HOLDING' AND qty <= 0"
    )
    with op.batch_alter_table("trade_states") as batch:
        batch.create_check_constraint(
            "ck_trade_state_holding_has_qty",
            "state != 'HOLDING' OR qty > 0",
        )


def downgrade() -> None:
    with op.batch_alter_table("trade_states") as batch:
        batch.drop_constraint("ck_trade_state_holding_has_qty", type_="check")
