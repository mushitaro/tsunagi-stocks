"""Add 'STALE' to the OrderRecord.status enum CHECK constraint.

The reconciler (B8) now demotes leftover FAILED orders to STALE so they
neither pollute UI history nor count against the consecutive-failure freeze
threshold. The original CHECK only allowed
SUBMITTING/SUBMITTED/PARTIAL/FILLED/CANCELLED/FAILED, so the UPDATE failed
with `CHECK constraint failed: ck_order_status`. Widen the enum.

Revision ID: 0007
Revises: 0006
Create Date: 2026-04-29
"""
from __future__ import annotations

from collections.abc import Sequence

from alembic import op


revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("ck_order_status", type_="check")
        batch.create_check_constraint(
            "ck_order_status",
            "status IN ('SUBMITTING','SUBMITTED','PARTIAL','FILLED','CANCELLED','FAILED','STALE')",
        )


def downgrade() -> None:
    # Repair any STALE rows back to FAILED before tightening.
    op.execute("UPDATE orders SET status = 'FAILED' WHERE status = 'STALE'")
    with op.batch_alter_table("orders") as batch:
        batch.drop_constraint("ck_order_status", type_="check")
        batch.create_check_constraint(
            "ck_order_status",
            "status IN ('SUBMITTING','SUBMITTED','PARTIAL','FILLED','CANCELLED','FAILED')",
        )
