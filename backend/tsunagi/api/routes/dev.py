"""Dev-only endpoints for E2E testing."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from tsunagi.engine.orchestrator import get_orchestrator
from tsunagi.engine.order_router import RealEnvBlocked


router = APIRouter(prefix="/dev", tags=["dev"])


@router.post("/inject_price")
async def inject_price(code: str, price: float) -> dict:
    if price <= 0:
        raise HTTPException(400, "price must be positive")
    get_orchestrator().price_feed.inject_price(code, price)
    return {"ok": True, "code": code, "price": price}


@router.post("/test_real_guard")
async def test_real_guard() -> dict:
    """Verify the REAL-env guard. Always returns 400 with RealEnvBlocked."""
    from tsunagi.engine.order_router import OrderRequest
    from tsunagi.engine.state_machine import TriggerReason

    req = OrderRequest(
        local_order_id="test",
        stock_config_id=0,
        trd_env="REAL",
        acc_id="0",
        code="US.AAPL",
        side="BUY",
        qty=1,
        price_at_decision_usd=100.0,
        trigger_reason=TriggerReason.INITIAL,
    )
    try:
        await get_orchestrator().order_router.enqueue(req)
    except RealEnvBlocked as e:
        raise HTTPException(400, f"blocked as expected: {e}")
    raise HTTPException(500, "guard FAILED to block REAL env")
