"""Soft failures (broker-state desync) must not consume the freeze budget.

`no_sellable_position` and `clipped_to_zero` are recoverable: the reconciler
heals the local TradeState on the next tick. Counting them as "stuck" would
freeze a stock to state=ERROR through no fault of the user.
"""
from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import delete


def _bootstrap_db_once() -> None:
    from alembic import command
    from alembic.config import Config

    repo_root = Path(__file__).resolve().parents[2]
    cfg = Config(str(repo_root / "alembic.ini"))
    cfg.set_main_option(
        "script_location",
        str(repo_root / "backend" / "tsunagi" / "alembic"),
    )
    db_path = os.environ["TSUNAGI_DB_PATH"]
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")
    command.upgrade(cfg, "head")


_bootstrap_db_once()


from tsunagi.db.models import OrderRecord, Portfolio, StockConfig, TradeState  # noqa: E402
from tsunagi.db.session import session_scope  # noqa: E402
from tsunagi.engine.orchestrator import (  # noqa: E402
    FAILED_FREEZE_LIMIT,
    _consecutive_failures_impl,
)


@pytest_asyncio.fixture()
async def stock_id():
    async with session_scope() as ses:
        await ses.execute(delete(OrderRecord))
        await ses.execute(delete(TradeState))
        await ses.execute(delete(StockConfig))
        await ses.execute(delete(Portfolio))
        p = Portfolio(
            name="t-soft", trd_env="SIMULATE", role="AUTO_TRADE",
            acc_id="1", auto_trade_enabled=1, enabled=1,
        )
        ses.add(p)
        await ses.flush()
        cfg = StockConfig(
            portfolio_id=p.id, code="US.AAPL", initial_budget_jpy=10_000,
            initial_budget_usd=68.97, fx_rate_at_registration=145.0,
            take_profit_pct=5.0, stop_loss_pct=7.0, dip_buy_pct=5.0,
            enabled=1,
        )
        ses.add(cfg)
        await ses.flush()
        ses.add(TradeState(stock_config_id=cfg.id, state="HOLDING", qty=100.0))
        await ses.flush()
        sid = cfg.id
    yield sid


def _failed(stock_id: int, *, reason: str, suffix: str) -> OrderRecord:
    return OrderRecord(
        local_order_id=f"f-{suffix}",
        stock_config_id=stock_id,
        trd_env="SIMULATE",
        acc_id="1",
        code="US.AAPL",
        side="SELL",
        order_type="MARKET",
        qty=100.0,
        price_at_decision_usd=3000.0,
        status="FAILED",
        trigger_reason="STOP_LOSS",
        created_at=datetime.utcnow(),
        failure_reason=reason,
    )


@pytest.mark.asyncio
async def test_no_sellable_position_does_not_count(stock_id):
    """5x `no_sellable_position` must NOT freeze the stock — reconciler will heal it."""
    async with session_scope() as ses:
        for i in range(FAILED_FREEZE_LIMIT):
            ses.add(_failed(
                stock_id,
                reason=f"no_sellable_position: req_qty=100 pos=None can_sell=None",
                suffix=f"nsp-{i}",
            ))
    n = await _consecutive_failures_impl(stock_id)
    assert n == 0  # soft failure → no freeze


@pytest.mark.asyncio
async def test_clipped_to_zero_does_not_count(stock_id):
    async with session_scope() as ses:
        for i in range(FAILED_FREEZE_LIMIT):
            ses.add(_failed(
                stock_id,
                reason="clipped_to_zero: req=100 can_sell=0",
                suffix=f"ctz-{i}",
            ))
    n = await _consecutive_failures_impl(stock_id)
    assert n == 0


@pytest.mark.asyncio
async def test_genuine_moomoo_error_still_freezes(stock_id):
    """Hard rejections (e.g. true Invalid quantity from a config bug) still
    freeze, so the user is alerted and can investigate."""
    async with session_scope() as ses:
        for i in range(FAILED_FREEZE_LIMIT):
            ses.add(_failed(
                stock_id,
                reason="moomoo_error: Invalid quantity",
                suffix=f"hard-{i}",
            ))
    n = await _consecutive_failures_impl(stock_id)
    assert n == FAILED_FREEZE_LIMIT
