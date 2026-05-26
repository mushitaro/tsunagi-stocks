"""B2 + B4: SELL must consult moomoo for position_id and clip qty to
can_sell_qty. Without these, FUTUJP returns "Invalid quantity" and we
back-off-fail in a loop.

The test mocks `fetch_position` to verify:
  - SELL with valid position fetches position_id and clips qty
  - SELL with no position fails-closed (no place_order call)
  - BUY does NOT call fetch_position
"""
from __future__ import annotations

import pytest

from tsunagi.engine.order_router import OrderRequest, OrderRouter
from tsunagi.engine.state_machine import TriggerReason
from tsunagi.moomoo_client.positions import LivePosition


def _req(side: str, qty: float = 1.0) -> OrderRequest:
    return OrderRequest(
        local_order_id=f"r-{side}-{qty}",
        stock_config_id=1,
        trd_env="REAL",
        acc_id="1287360",
        code="US.MRVL",
        side=side,
        qty=qty,
        price_at_decision_usd=150.0,
        trigger_reason=TriggerReason.STOP_LOSS if side == "SELL" else TriggerReason.INITIAL,
        security_firm="FUTUJP",
    )


class _StubCtx:
    """Minimal trade context recording last place_order kwargs."""

    def __init__(self) -> None:
        self.calls: list[dict] = []
        # Provide the constants the router reads directly.
        self.RET_OK = 0

    def place_order(self, **kwargs) -> tuple[int, object]:
        self.calls.append(kwargs)
        return 0, _StubData()  # RET_OK


class _StubData:
    """Pretends to be a 1-row DataFrame for _extract_order_id."""

    def __init__(self) -> None:
        self.iloc = [type("Row", (), {"get": lambda self, k: "ORDER123"})()]

    def __len__(self) -> int:
        return 1


@pytest.mark.asyncio
async def test_sell_attaches_position_id_and_clips_qty(monkeypatch):
    """SELL of 0.4096 against a position with can_sell_qty=0.4 should be
    clipped to 0.4 and include position_id."""
    router = OrderRouter()

    async def _record(req):  # type: ignore[no-untyped-def]
        return None

    async def _ok(req, mid):  # type: ignore[no-untyped-def]
        return None

    async def _fail(req, reason):  # type: ignore[no-untyped-def]
        raise AssertionError(f"unexpected failure: {reason}")

    monkeypatch.setattr("tsunagi.engine.order_router.sdk_is_available", lambda: True)
    monkeypatch.setattr(router, "_record_pending", _record)
    monkeypatch.setattr(router, "_mark_submitted", _ok)
    monkeypatch.setattr(router, "_mark_failure", _fail)

    stub_ctx = _StubCtx()
    monkeypatch.setattr(
        "tsunagi.engine.order_router.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": staticmethod(lambda *a, **k: stub_ctx)}),
    )

    async def fake_fetch_position(*, code, trd_env, acc_id, security_firm):
        return LivePosition(
            code=code,
            qty=0.4,
            can_sell_qty=0.4,
            position_id=6596101776329286054,
            average_cost_usd=153.0,
        )

    monkeypatch.setattr(
        "tsunagi.engine.order_router.fetch_position", fake_fetch_position
    )

    result = await router._submit(_req("SELL", qty=0.4096))
    assert result.success is True
    assert len(stub_ctx.calls) == 1
    call = stub_ctx.calls[0]
    assert call["position_id"] == 6596101776329286054
    assert call["qty"] == pytest.approx(0.4)  # clipped from 0.4096 to can_sell_qty


@pytest.mark.asyncio
async def test_sell_with_no_position_fails_closed(monkeypatch):
    """SELL when broker returns no position must NOT reach place_order."""
    router = OrderRouter()

    monkeypatch.setattr("tsunagi.engine.order_router.sdk_is_available", lambda: True)

    async def _record(req):  # type: ignore[no-untyped-def]
        return None

    captured: list[str] = []

    async def _mark_failure(req, reason):  # type: ignore[no-untyped-def]
        captured.append(reason)

    monkeypatch.setattr(router, "_record_pending", _record)
    monkeypatch.setattr(router, "_mark_failure", _mark_failure)

    def _no_call(*a, **k):
        raise AssertionError("place_order should not be called when no position")

    monkeypatch.setattr(
        "tsunagi.engine.order_router.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": staticmethod(lambda *a, **k: type("X", (), {"place_order": _no_call})())}),
    )

    async def fake_fetch_position(**kwargs):
        return None  # broker has no position

    monkeypatch.setattr(
        "tsunagi.engine.order_router.fetch_position", fake_fetch_position
    )

    result = await router._submit(_req("SELL", qty=1.0))
    assert result.success is False
    assert result.error == "no_sellable_position"
    assert captured and "no_sellable_position" in captured[0]


@pytest.mark.asyncio
async def test_buy_does_not_call_fetch_position(monkeypatch):
    """BUY path must not invoke fetch_position (it's only for SELL)."""
    router = OrderRouter()

    monkeypatch.setattr("tsunagi.engine.order_router.sdk_is_available", lambda: True)

    async def _record(req):  # type: ignore[no-untyped-def]
        return None

    async def _ok(req, mid):  # type: ignore[no-untyped-def]
        return None

    monkeypatch.setattr(router, "_record_pending", _record)
    monkeypatch.setattr(router, "_mark_submitted", _ok)

    stub_ctx = _StubCtx()
    monkeypatch.setattr(
        "tsunagi.engine.order_router.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": staticmethod(lambda *a, **k: stub_ctx)}),
    )

    called = {"n": 0}

    async def fake_fetch_position(**kwargs):
        called["n"] += 1
        return None

    monkeypatch.setattr(
        "tsunagi.engine.order_router.fetch_position", fake_fetch_position
    )

    result = await router._submit(_req("BUY", qty=1.0))
    assert result.success is True
    assert called["n"] == 0  # SELL helper not invoked for BUY
    assert "position_id" not in stub_ctx.calls[0]  # not attached on BUY
