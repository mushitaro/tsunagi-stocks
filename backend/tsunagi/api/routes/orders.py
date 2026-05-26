"""Manual orders + order listing.

Manual orders bypass the state machine — they're triggered by an explicit
user action in Window A or B. Input is in JPY (the user's mental currency);
the backend converts to USD via current FX, then to fractional shares using
the latest market price. moomoo Japan accepts fractional `qty` for
fractional-eligible stocks.

Order modes:
  - amount_jpy + side BUY  → buy fractional shares worth ≈ amount_jpy
  - amount_jpy + side SELL → sell fractional shares worth ≈ amount_jpy
  - sell_all=true (SELL only) → sell entire position
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import uuid4

import asyncio
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import OrderRecord, Portfolio, StockConfig, TradeState
from tsunagi.engine.order_router import OrderRequest
from tsunagi.engine.orchestrator import get_orchestrator
from tsunagi.engine.state_machine import TriggerReason
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.fx_service import get_fx_service
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


router = APIRouter(prefix="/orders", tags=["orders"])


class ManualOrderRequest(BaseModel):
    portfolio_id: int
    code: str = Field(pattern=r"^US\.[A-Z0-9.]+$")
    side: Literal["BUY", "SELL"]
    # Either amount_jpy or sell_all=true must be set.
    amount_jpy: float | None = Field(default=None, gt=0)
    sell_all: bool = False
    confirmed: bool = False


async def _current_price_usd(code: str) -> float | None:
    if not sdk_is_available():
        return None
    try:
        ctx = await asyncio.to_thread(get_context_manager().get_quote_ctx)
        ret, df = await asyncio.to_thread(ctx.get_market_snapshot, [code])
    except Exception:
        return None
    if ret != sdk.RET_OK or df is None or len(df) == 0:
        return None
    r = df.iloc[0]
    for f in ("last_price", "nominal_price", "cur_price"):
        v = r.get(f)
        try:
            if v is not None and float(v) > 0:
                return float(v)
        except (TypeError, ValueError):
            continue
    return None


@router.post("/manual")
async def manual_order(
    payload: ManualOrderRequest, session: AsyncSession = Depends(db_session)
) -> dict:
    portfolio = (
        await session.execute(select(Portfolio).where(Portfolio.id == payload.portfolio_id))
    ).scalar_one_or_none()
    if portfolio is None:
        raise HTTPException(404, "portfolio not found")
    if portfolio.trd_env == "REAL" and not payload.confirmed:
        raise HTTPException(
            400,
            "REAL orders require `confirmed: true`. Confirm via the UI first.",
        )
    if not payload.sell_all and (payload.amount_jpy is None or payload.amount_jpy <= 0):
        raise HTTPException(400, "amount_jpy must be positive (or set sell_all=true).")
    if payload.sell_all and payload.side != "SELL":
        raise HTTPException(400, "sell_all only valid for SELL")

    fx_quote = await get_fx_service().get_current_rate()
    if fx_quote.rate <= 0:
        raise HTTPException(503, "FX rate unavailable")
    price = await _current_price_usd(payload.code)
    if price is None or price <= 0:
        raise HTTPException(503, f"current price unavailable for {payload.code}")

    # Resolve / create stock_config
    cfg = (
        await session.execute(
            select(StockConfig).where(
                StockConfig.portfolio_id == portfolio.id,
                StockConfig.code == payload.code,
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        cfg = StockConfig(
            portfolio_id=portfolio.id,
            code=payload.code,
            initial_budget_jpy=payload.amount_jpy or 0,
            initial_budget_usd=(payload.amount_jpy or 0) / fx_quote.rate,
            fx_rate_at_registration=fx_quote.rate,
            take_profit_pct=5.0,
            stop_loss_pct=7.0,
            dip_buy_pct=5.0,
            enabled=0,
        )
        session.add(cfg)
        await session.flush()

    # Compute fractional qty
    if payload.sell_all:
        # B5: for REAL, query the live broker position so we don't act on a
        # potentially-stale TradeState/cache. For SIMULATE, TradeState is
        # authoritative because the simulator owns it.
        if portfolio.trd_env == "REAL":
            from tsunagi.moomoo_client.positions import fetch_position

            try:
                acc_id_int = int(portfolio.acc_id)
            except (TypeError, ValueError):
                raise HTTPException(400, f"portfolio acc_id is not numeric: {portfolio.acc_id!r}")
            pos = await fetch_position(
                code=payload.code,
                trd_env="REAL",
                acc_id=acc_id_int,
                security_firm=portfolio.security_firm,
            )
            if pos is None or pos.can_sell_qty <= 0:
                raise HTTPException(400, "no sellable position on broker")
            qty = float(pos.can_sell_qty)
        else:
            ts = (
                await session.execute(
                    select(TradeState).where(TradeState.stock_config_id == cfg.id)
                )
            ).scalar_one_or_none()
            if ts is None or ts.qty <= 0:
                raise HTTPException(400, "no position to sell")
            qty = float(ts.qty)
    else:
        usd_amount = payload.amount_jpy / fx_quote.rate
        qty = usd_amount / price
        # Round to 4 decimals — moomoo Japan typically tracks 4 dp for fractional.
        qty = round(qty, 4)
        if qty <= 0:
            raise HTTPException(400, "computed qty is zero")

    req = OrderRequest(
        local_order_id=str(uuid4()),
        stock_config_id=cfg.id,
        trd_env=portfolio.trd_env,
        acc_id=portfolio.acc_id,
        code=payload.code,
        side=payload.side,
        qty=qty,
        price_at_decision_usd=price,
        trigger_reason=TriggerReason.INITIAL,
        fx_rate_at_decision=fx_quote.rate,
        security_firm=portfolio.security_firm,
        jp_acc_type=getattr(portfolio, 'jp_acc_type', None) or 'JP_TOKUTEI',
        reason_detail=f"MANUAL · ¥{int(payload.amount_jpy):,}" if payload.amount_jpy else "MANUAL · sell_all",
        manual=True,
    )

    await session.commit()

    await get_orchestrator().order_router.enqueue(req)
    return {
        "ok": True,
        "local_order_id": req.local_order_id,
        "stock_config_id": cfg.id,
        "trd_env": portfolio.trd_env,
        "qty": qty,
        "price_usd": price,
        "fx_rate": fx_quote.rate,
        "estimated_usd": qty * price,
    }


class OrderOut(BaseModel):
    id: int
    local_order_id: str
    moomoo_order_id: str | None
    stock_config_id: int
    trd_env: str
    code: str
    side: str
    qty: float
    status: str
    trigger_reason: str
    reason_detail: str | None
    failure_reason: str | None
    submitted_at: datetime | None
    filled_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


@router.get("", response_model=list[OrderOut])
async def list_orders(
    portfolio_id: int | None = None,
    limit: int = 50,
    session: AsyncSession = Depends(db_session),
) -> list[OrderRecord]:
    stmt = (
        select(OrderRecord)
        .order_by(desc(OrderRecord.id))
        .limit(limit)
    )
    if portfolio_id is not None:
        stmt = stmt.join(StockConfig, StockConfig.id == OrderRecord.stock_config_id).where(
            StockConfig.portfolio_id == portfolio_id
        )
    return list((await session.execute(stmt)).scalars().all())
