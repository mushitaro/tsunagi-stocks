"""BUY uses NORMAL (limit) with slippage-buffered price.
SELL uses MARKET on the full live broker position.

Background: moomoo OpenAPI place_order requires `qty` (per-share). The app's
spec is amount-based — we approximate it by:
  - BUY: 指値 at current * (1 + 0.5% buffer) so the spend stays under budget,
         qty is a 4-decimal fractional float.
  - SELL: 成行, qty = live can_sell_qty (全数売却 — ignores possibly-stale DB).
"""
from __future__ import annotations

import pytest

from tsunagi.engine.order_router import OrderRequest, OrderRouter
from tsunagi.engine.state_machine import TriggerReason
from tsunagi.moomoo_client.positions import LivePosition
from tsunagi.moomoo_client.sdk import sdk


def _req(side: str, *, qty: float, price: float = 200.0) -> OrderRequest:
    return OrderRequest(
        local_order_id=f"r-{side}-{qty}",
        stock_config_id=1,
        trd_env="REAL",
        acc_id="1287360",
        code="US.AAPL",
        side=side,
        qty=qty,
        price_at_decision_usd=price,
        trigger_reason=TriggerReason.INITIAL if side == "BUY" else TriggerReason.TAKE_PROFIT,
        security_firm="FUTUJP",
    )


class _StubData:
    def __init__(self) -> None:
        self.iloc = [type("Row", (), {"get": lambda self, k: "ORD-1"})()]

    def __len__(self) -> int:
        return 1


class _StubCtx:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def place_order(self, **kwargs) -> tuple[int, object]:
        self.calls.append(kwargs)
        return 0, _StubData()  # RET_OK


@pytest.fixture
def stub(monkeypatch):
    router = OrderRouter()
    ctx = _StubCtx()

    async def _record(req):  # pragma: no cover - trivial
        return None

    async def _ok(req, mid):  # pragma: no cover
        return None

    captured: list[str] = []

    async def _mark_failure(req, reason):
        captured.append(reason)

    monkeypatch.setattr("tsunagi.engine.order_router.sdk_is_available", lambda: True)
    monkeypatch.setattr(router, "_record_pending", _record)
    monkeypatch.setattr(router, "_mark_submitted", _ok)
    monkeypatch.setattr(router, "_mark_failure", _mark_failure)
    monkeypatch.setattr(
        "tsunagi.engine.order_router.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": staticmethod(lambda *a, **k: ctx)}),
    )
    return router, ctx, captured


@pytest.mark.asyncio
async def test_buy_uses_normal_limit_with_slippage_buffer(stub, monkeypatch):
    router, ctx, _ = stub
    # BUY shouldn't fetch_position; provide a sentinel that explodes if it does.
    async def _fail_fetch(**kwargs):  # pragma: no cover
        raise AssertionError("fetch_position should not be called for BUY")

    monkeypatch.setattr("tsunagi.engine.order_router.fetch_position", _fail_fetch)

    result = await router._submit(_req("BUY", qty=0.3448, price=200.0))
    assert result.success is True
    assert len(ctx.calls) == 1
    call = ctx.calls[0]
    # 指値 (NORMAL), price = 200 * 1.005 = 201.0
    assert call["order_type"] == sdk.OrderType.NORMAL
    assert call["price"] == pytest.approx(201.0)
    assert call["qty"] == 0.3448
    # adjust_limit must be set so moomoo snaps to a valid tick
    assert call["adjust_limit"] == pytest.approx(0.005)


@pytest.mark.asyncio
async def test_buy_fractional_qty_accepted(stub, monkeypatch):
    """Fractional BUY qty should pass through without any lot validation."""
    router, ctx, captured = stub

    async def _fail_fetch(**kwargs):  # pragma: no cover
        raise AssertionError("fetch_position should not be called for BUY")

    monkeypatch.setattr("tsunagi.engine.order_router.fetch_position", _fail_fetch)

    # Any fractional qty should be accepted
    result = await router._submit(_req("BUY", qty=0.0172))
    assert result.success is True
    assert ctx.calls[0]["qty"] == 0.0172


@pytest.mark.asyncio
async def test_sell_uses_market_with_full_live_position(stub, monkeypatch):
    """SELL ignores stale DB qty and uses full broker can_sell_qty (全数売却)."""
    router, ctx, _ = stub

    async def fake_fetch_position(*, code, trd_env, acc_id, security_firm):
        return LivePosition(
            code=code,
            qty=0.3448,        # live broker qty (full position)
            can_sell_qty=0.3448,
            position_id=42,
            average_cost_usd=200.0,
        )

    monkeypatch.setattr(
        "tsunagi.engine.order_router.fetch_position", fake_fetch_position
    )

    # DB qty might be stale (0.2); router must use live 0.3448.
    result = await router._submit(_req("SELL", qty=0.2))
    assert result.success is True
    call = ctx.calls[0]
    assert call["order_type"] == sdk.OrderType.MARKET
    assert call["qty"] == 0.3448  # full live position, not the requested 0.2
    assert call["position_id"] == 42
