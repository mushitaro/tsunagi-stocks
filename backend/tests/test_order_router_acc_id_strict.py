"""B3: acc_id must be strictly numeric. Falling back to 0 silently risked
sending orders to moomoo's "default account" (potentially the wrong one).
"""
from __future__ import annotations

import pytest

from tsunagi.engine.order_router import OrderRequest, OrderRouter
from tsunagi.engine.state_machine import TriggerReason


def _req(*, acc_id: str, side: str = "BUY") -> OrderRequest:
    return OrderRequest(
        local_order_id=f"acc-id-{acc_id!r}",
        stock_config_id=1,
        trd_env="SIMULATE",
        acc_id=acc_id,
        code="US.AAPL",
        side=side,
        qty=1.0,
        price_at_decision_usd=100.0,
        trigger_reason=TriggerReason.INITIAL,
    )


@pytest.mark.asyncio
async def test_invalid_acc_id_marks_failure_without_calling_moomoo(monkeypatch):
    """A non-numeric acc_id should fail-closed at the router, never reaching
    place_order, never being silently coerced to acc_id=0."""
    router = OrderRouter()

    recorded: list[tuple] = []

    async def _record_pending(req):  # type: ignore[no-untyped-def]
        return None

    async def _mark_failure(req, reason: str):  # type: ignore[no-untyped-def]
        recorded.append((req.acc_id, reason))

    # Pretend SDK is available so we get past the early sdk_unavailable bail.
    monkeypatch.setattr(
        "tsunagi.engine.order_router.sdk_is_available", lambda: True
    )
    monkeypatch.setattr(router, "_record_pending", _record_pending)
    monkeypatch.setattr(router, "_mark_failure", _mark_failure)

    # If acc_id parsing fell back to 0, we'd reach the `get_trade_ctx` call
    # next — patch it to a sentinel that would mark a different failure
    # ("connect_failed: …") so we can distinguish.
    def _boom(*a, **kw):
        raise AssertionError(
            "moomoo connect should NOT be reached when acc_id is invalid"
        )

    monkeypatch.setattr(
        "tsunagi.moomoo_client.connection.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": _boom}),
    )

    result = await router._submit(_req(acc_id="abc-123"))
    assert result.success is False
    assert result.error == "invalid_acc_id"
    assert recorded and recorded[0][0] == "abc-123"
    assert "invalid_acc_id" in recorded[0][1]


@pytest.mark.asyncio
async def test_valid_acc_id_passes_validation(monkeypatch):
    router = OrderRouter()
    monkeypatch.setattr(
        "tsunagi.engine.order_router.sdk_is_available", lambda: True
    )

    async def _record_pending(req):  # type: ignore[no-untyped-def]
        return None

    captured: list[str] = []

    async def _mark_failure(req, reason: str):  # type: ignore[no-untyped-def]
        captured.append(reason)

    monkeypatch.setattr(router, "_record_pending", _record_pending)
    monkeypatch.setattr(router, "_mark_failure", _mark_failure)

    # connect_failed is the next failure point and tells us we got past
    # acc_id parsing.
    def _boom(*a, **kw):
        raise RuntimeError("simulated_connect_failure")

    monkeypatch.setattr(
        "tsunagi.engine.order_router.get_context_manager",
        lambda: type("M", (), {"get_trade_ctx": _boom}),
    )
    result = await router._submit(_req(acc_id="1287360"))
    assert result.success is False
    # The error is from the deeper layer, NOT invalid_acc_id.
    assert "invalid_acc_id" not in (result.error or "")
    assert captured and "connect_failed" in captured[0]
