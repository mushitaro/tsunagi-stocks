"""OrderRouter no longer hard-bans REAL — REAL orders are allowed but only
fired by the orchestrator when `Portfolio.auto_trade_enabled = 1`. This test
locks down the OrderRouter contract: it accepts both envs, rejects unknown.
"""
from __future__ import annotations

import pytest

from tsunagi.engine.order_router import OrderRequest, OrderRouter
from tsunagi.engine.state_machine import TriggerReason


def _req(trd_env: str) -> OrderRequest:
    return OrderRequest(
        local_order_id="test-1",
        stock_config_id=1,
        trd_env=trd_env,
        acc_id="123",
        code="US.AAPL",
        side="BUY",
        qty=1,
        price_at_decision_usd=100.0,
        trigger_reason=TriggerReason.INITIAL,
    )


@pytest.mark.asyncio
async def test_router_accepts_simulate(monkeypatch):
    router = OrderRouter()

    async def _no_record(req):
        return None

    monkeypatch.setattr(router, "_record_pending", _no_record)
    # SIMULATE must enqueue without raising
    await router.enqueue(_req("SIMULATE"))


@pytest.mark.asyncio
async def test_router_accepts_real(monkeypatch):
    """REAL is now allowed at the router level (auto-trade gating moved to orchestrator)."""
    router = OrderRouter()

    async def _no_record(req):
        return None

    monkeypatch.setattr(router, "_record_pending", _no_record)
    await router.enqueue(_req("REAL"))


@pytest.mark.asyncio
async def test_router_rejects_unknown_env():
    router = OrderRouter()
    with pytest.raises(ValueError):
        await router.enqueue(_req("STAGING"))
