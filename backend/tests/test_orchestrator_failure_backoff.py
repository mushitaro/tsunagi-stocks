"""B1: orchestrator must back off after FAILED orders.

These tests use a real on-disk SQLite test DB (the same `_test.db` already
configured by conftest.py). They run alembic migrations once at module load
so the schema (including the new CHECK constraints) is in place, then
exercise `_has_pending_order_impl` and `_consecutive_failures_impl` against
hand-crafted OrderRecord rows.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete


def _bootstrap_db_once() -> None:
    """Run alembic migrations against the test DB on first import. Idempotent."""
    from alembic import command
    from alembic.config import Config

    repo_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option(
        "script_location",
        str(repo_root / "backend" / "tsunagi" / "alembic"),
    )
    # Override the URL to point at the test DB conftest configured.
    db_path = os.environ["TSUNAGI_DB_PATH"]
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")


_bootstrap_db_once()


from tsunagi.db.models import OrderRecord, Portfolio, StockConfig, TradeState  # noqa: E402
from tsunagi.db.session import session_scope  # noqa: E402
from tsunagi.engine.orchestrator import (  # noqa: E402
    FAILED_BACKOFF_SECONDS,
    FAILED_FREEZE_LIMIT,
    _consecutive_failures_impl,
    _has_pending_order_impl,
)


@pytest_asyncio.fixture()
async def stock_id():
    async with session_scope() as ses:
        # Clean any pre-existing rows from earlier test runs.
        await ses.execute(delete(OrderRecord))
        await ses.execute(delete(TradeState))
        await ses.execute(delete(StockConfig))
        await ses.execute(delete(Portfolio))
        p = Portfolio(
            name="t-demo", trd_env="SIMULATE", role="AUTO_TRADE",
            acc_id="1", auto_trade_enabled=1, enabled=1,
        )
        ses.add(p)
        await ses.flush()
        cfg = StockConfig(
            portfolio_id=p.id, code="US.TST", initial_budget_jpy=10000,
            initial_budget_usd=66.0, fx_rate_at_registration=151.5,
            take_profit_pct=5.0, stop_loss_pct=7.0, dip_buy_pct=5.0,
            enabled=1,
        )
        ses.add(cfg)
        await ses.flush()
        ses.add(TradeState(stock_config_id=cfg.id, state="INIT"))
        await ses.flush()
        sid = cfg.id
    yield sid


def _failed_order(stock_id: int, *, age_seconds: int, suffix: str = "") -> OrderRecord:
    return OrderRecord(
        local_order_id=f"f-{age_seconds}{suffix}",
        stock_config_id=stock_id,
        trd_env="SIMULATE",
        acc_id="1",
        code="US.TST",
        side="SELL",
        order_type="MARKET",
        qty=1.0,
        price_at_decision_usd=100.0,
        status="FAILED",
        trigger_reason="STOP_LOSS",
        created_at=datetime.utcnow() - timedelta(seconds=age_seconds),
        failure_reason="moomoo_error: Invalid quantity",
    )


@pytest.mark.asyncio
async def test_recent_failed_blocks_refire(stock_id):
    async with session_scope() as ses:
        ses.add(_failed_order(stock_id, age_seconds=5))
    blocked = await _has_pending_order_impl(stock_id)
    assert blocked is True


@pytest.mark.asyncio
async def test_old_failed_does_not_block(stock_id):
    async with session_scope() as ses:
        ses.add(_failed_order(stock_id, age_seconds=FAILED_BACKOFF_SECONDS + 5))
    blocked = await _has_pending_order_impl(stock_id)
    assert blocked is False


@pytest.mark.asyncio
async def test_consecutive_failures_count(stock_id):
    async with session_scope() as ses:
        for i in range(FAILED_FREEZE_LIMIT):
            ses.add(_failed_order(stock_id, age_seconds=i, suffix=f"-{i}"))
    n = await _consecutive_failures_impl(stock_id)
    assert n == FAILED_FREEZE_LIMIT


@pytest.mark.asyncio
async def test_consecutive_failures_reset_by_success(stock_id):
    """A successful FILLED breaks the streak — N must drop to 0."""
    async with session_scope() as ses:
        for i in range(FAILED_FREEZE_LIMIT):
            ses.add(_failed_order(stock_id, age_seconds=i + 5, suffix=f"-{i}"))
        ses.add(
            OrderRecord(
                local_order_id="ok-1",
                stock_config_id=stock_id,
                trd_env="SIMULATE",
                acc_id="1",
                code="US.TST",
                side="BUY",
                order_type="MARKET",
                qty=1.0,
                price_at_decision_usd=100.0,
                status="FILLED",
                trigger_reason="INITIAL",
                created_at=datetime.utcnow(),
            )
        )
    n = await _consecutive_failures_impl(stock_id)
    assert n == 0
