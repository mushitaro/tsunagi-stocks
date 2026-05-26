from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import Portfolio, StockConfig, TradeState
from tsunagi.engine.reconciler import reconcile_stock
from tsunagi.engine.state_machine import State
from tsunagi.moomoo_client.fx_service import get_fx_service


router = APIRouter(prefix="/stocks", tags=["stocks"])


class StockConfigCreate(BaseModel):
    portfolio_id: int
    code: str = Field(pattern=r"^US\.[A-Z0-9.]+$")
    initial_budget_jpy: float = Field(gt=0)
    take_profit_pct: float = Field(default=5.0, gt=0, le=50)
    stop_loss_pct: float = Field(default=7.0, gt=0, le=50)
    dip_buy_pct: float = Field(default=5.0, gt=0, le=50)
    # initial_buy=True (default) leaves TradeState in INIT so the next price
    # tick will fire the INITIAL buy. False creates the config in DISABLED so
    # nothing happens until the user explicitly toggles 「銘柄を ON」.
    initial_buy: bool = True


class StockConfigUpdate(BaseModel):
    take_profit_pct: float | None = Field(default=None, gt=0, le=50)
    stop_loss_pct: float | None = Field(default=None, gt=0, le=50)
    dip_buy_pct: float | None = Field(default=None, gt=0, le=50)
    initial_budget_jpy: float | None = Field(default=None, gt=0)


class StockConfigOut(BaseModel):
    id: int
    portfolio_id: int
    code: str
    initial_budget_jpy: float
    initial_budget_usd: float
    fx_rate_at_registration: float
    take_profit_pct: float
    stop_loss_pct: float
    dip_buy_pct: float
    enabled: int
    created_at: datetime

    model_config = {"from_attributes": True}


class TradeStateOut(BaseModel):
    state: str
    reference_price_usd: float | None
    qty: float  # supports fractional shares (moomoo Japan)
    cash_reserved_usd: float
    last_event_at: datetime | None
    last_error: str | None

    model_config = {"from_attributes": True}


@router.get("", response_model=list[StockConfigOut])
async def list_stocks(
    portfolio_id: int | None = None,
    session: AsyncSession = Depends(db_session),
) -> list[StockConfig]:
    stmt = select(StockConfig).order_by(StockConfig.display_order, StockConfig.id)
    if portfolio_id is not None:
        stmt = stmt.where(StockConfig.portfolio_id == portfolio_id)
    return list((await session.execute(stmt)).scalars().all())


class StockStateSummary(BaseModel):
    """Lightweight {stock_id: state} mapping for header/banner counters."""

    stock_id: int
    code: str
    state: str


@router.get("/states", response_model=list[StockStateSummary])
async def list_stock_states(
    portfolio_id: int | None = None,
    session: AsyncSession = Depends(db_session),
) -> list[StockStateSummary]:
    """Bulk fetch of TradeState.state for every (enabled) stock in the portfolio.

    Used by the Live / Demo tabs to display "disabled count" banners without
    issuing one query per card.
    """
    stmt = (
        select(StockConfig.id, StockConfig.code, TradeState.state)
        .join(TradeState, TradeState.stock_config_id == StockConfig.id)
        .where(StockConfig.enabled == 1)
    )
    if portfolio_id is not None:
        stmt = stmt.where(StockConfig.portfolio_id == portfolio_id)
    rows = (await session.execute(stmt)).all()
    return [
        StockStateSummary(stock_id=r[0], code=r[1], state=r[2]) for r in rows
    ]


@router.post("", response_model=StockConfigOut)
async def add_stock(
    payload: StockConfigCreate, session: AsyncSession = Depends(db_session)
) -> StockConfig:
    portfolio = (
        await session.execute(select(Portfolio).where(Portfolio.id == payload.portfolio_id))
    ).scalar_one_or_none()
    if portfolio is None:
        raise HTTPException(404, "portfolio not found")
    # OBSERVE portfolios may still have stock_configs registered for monitoring;
    # the orchestrator's auto_trade_enabled gate prevents auto-fire.

    # capacity check
    existing = (
        await session.execute(
            select(StockConfig).where(
                StockConfig.portfolio_id == portfolio.id, StockConfig.enabled == 1
            )
        )
    ).scalars().all()
    if len(existing) >= portfolio.max_stocks:
        raise HTTPException(400, f"portfolio max_stocks={portfolio.max_stocks} reached")

    fx_quote = await get_fx_service().get_current_rate()
    if fx_quote.rate <= 0:
        raise HTTPException(503, "FX rate unavailable")
    initial_budget_usd = payload.initial_budget_jpy / fx_quote.rate

    cfg = StockConfig(
        portfolio_id=portfolio.id,
        code=payload.code,
        initial_budget_jpy=payload.initial_budget_jpy,
        initial_budget_usd=initial_budget_usd,
        fx_rate_at_registration=fx_quote.rate,
        take_profit_pct=payload.take_profit_pct,
        stop_loss_pct=payload.stop_loss_pct,
        dip_buy_pct=payload.dip_buy_pct,
        display_order=len(existing),
    )
    session.add(cfg)
    await session.flush()

    initial_state = State.INIT.value if payload.initial_buy else State.DISABLED.value
    ts = TradeState(
        stock_config_id=cfg.id,
        state=initial_state,
        cash_reserved_usd=initial_budget_usd,
    )
    session.add(ts)
    await session.flush()
    logger.info(
        f"stock added: {cfg.code} budget=¥{payload.initial_budget_jpy:.0f} "
        f"≒${initial_budget_usd:.2f} (fx={fx_quote.rate}) "
        f"initial_buy={payload.initial_buy} state={initial_state}"
    )

    # reconcile with existing positions if any (e.g. demo account had prior holdings)
    try:
        await reconcile_stock(cfg.id)
    except Exception as e:
        logger.warning(f"reconcile after add failed: {e}")

    return cfg


@router.patch("/{stock_id}", response_model=StockConfigOut)
async def update_stock(
    stock_id: int,
    payload: StockConfigUpdate,
    session: AsyncSession = Depends(db_session),
) -> StockConfig:
    """Edit per-stock parameters (TP / SL / DB / budget) after registration."""
    cfg = (
        await session.execute(select(StockConfig).where(StockConfig.id == stock_id))
    ).scalar_one_or_none()
    if cfg is None:
        raise HTTPException(404, "stock not found")
    if payload.take_profit_pct is not None:
        cfg.take_profit_pct = payload.take_profit_pct
    if payload.stop_loss_pct is not None:
        cfg.stop_loss_pct = payload.stop_loss_pct
    if payload.dip_buy_pct is not None:
        cfg.dip_buy_pct = payload.dip_buy_pct
    if payload.initial_budget_jpy is not None:
        from tsunagi.moomoo_client.fx_service import get_fx_service

        fx_quote = await get_fx_service().get_current_rate()
        if fx_quote.rate <= 0:
            raise HTTPException(503, "FX rate unavailable")
        cfg.initial_budget_jpy = payload.initial_budget_jpy
        cfg.initial_budget_usd = payload.initial_budget_jpy / fx_quote.rate
        cfg.fx_rate_at_registration = fx_quote.rate
    return cfg


@router.delete("/{stock_id}")
async def delete_stock(stock_id: int, session: AsyncSession = Depends(db_session)) -> dict:
    cfg = (
        await session.execute(select(StockConfig).where(StockConfig.id == stock_id))
    ).scalar_one_or_none()
    if cfg is None:
        raise HTTPException(404, "stock not found")
    cfg.enabled = 0
    return {"ok": True}


@router.get("/{stock_id}/state", response_model=TradeStateOut)
async def get_state(stock_id: int, session: AsyncSession = Depends(db_session)) -> TradeState:
    ts = (
        await session.execute(
            select(TradeState).where(TradeState.stock_config_id == stock_id)
        )
    ).scalar_one_or_none()
    if ts is None:
        raise HTTPException(404, "trade state not found")
    return ts


@router.post("/{stock_id}/disable")
async def disable_stock(stock_id: int, session: AsyncSession = Depends(db_session)) -> dict:
    ts = (
        await session.execute(
            select(TradeState).where(TradeState.stock_config_id == stock_id)
        )
    ).scalar_one_or_none()
    if ts is None:
        raise HTTPException(404, "trade state not found")
    ts.state = State.DISABLED.value
    return {"ok": True}


class TradeHistoryRow(BaseModel):
    order_id: int
    moomoo_order_id: str | None
    side: str
    qty: float
    fill_price_usd: float | None
    fill_jpy: float | None
    status: str
    trigger_reason: str
    pnl_usd: float | None
    submitted_at: datetime | None
    filled_at: datetime | None
    created_at: datetime


@router.get("/{stock_id}/history", response_model=list[TradeHistoryRow])
async def stock_history(
    stock_id: int, limit: int = 50, session: AsyncSession = Depends(db_session)
) -> list[TradeHistoryRow]:
    """Trade history for one stock_config: orders + their executions, newest first."""
    from sqlalchemy import desc

    from tsunagi.db.models import Execution, OrderRecord

    # Pull orders + an aggregate fill view via subquery
    rows = (
        await session.execute(
            select(OrderRecord)
            .where(OrderRecord.stock_config_id == stock_id)
            .order_by(desc(OrderRecord.created_at))
            .limit(limit)
        )
    ).scalars().all()

    out: list[TradeHistoryRow] = []
    # Track running average buy cost for simple per-trade P&L on SELLs
    avg_cost: float | None = None
    qty_held: float = 0.0
    # Process in chronological order (oldest first) for P&L calculation,
    # but emit newest first for display.
    rows_chrono = sorted(rows, key=lambda r: r.created_at)
    pnls: dict[int, float | None] = {}
    for r in rows_chrono:
        execs = (
            await session.execute(
                select(Execution).where(Execution.order_id == r.id)
            )
        ).scalars().all()
        if not execs:
            pnls[r.id] = None
            continue
        total_qty = sum(e.qty for e in execs)
        total_notional = sum(e.qty * e.fill_price_usd for e in execs)
        avg_fill = total_notional / total_qty if total_qty > 0 else 0
        if r.side == "BUY":
            new_qty = qty_held + total_qty
            avg_cost = (
                (qty_held * (avg_cost or 0) + total_notional) / new_qty
                if new_qty > 0 else None
            )
            qty_held = new_qty
            pnls[r.id] = None
        else:  # SELL
            pnl = (avg_fill - (avg_cost or 0)) * total_qty if avg_cost else None
            qty_held = max(0.0, qty_held - total_qty)
            if qty_held == 0:
                avg_cost = None
            pnls[r.id] = pnl

    for r in rows:
        execs = (
            await session.execute(
                select(Execution).where(Execution.order_id == r.id)
            )
        ).scalars().all()
        fill_price = None
        if execs:
            tq = sum(e.qty for e in execs)
            if tq > 0:
                fill_price = sum(e.qty * e.fill_price_usd for e in execs) / tq
        fx = r.fx_rate_at_decision
        fill_jpy = (fill_price * r.qty * fx) if (fill_price and fx) else None
        out.append(
            TradeHistoryRow(
                order_id=r.id,
                moomoo_order_id=r.moomoo_order_id,
                side=r.side,
                qty=r.qty,
                fill_price_usd=fill_price,
                fill_jpy=fill_jpy,
                status=r.status,
                trigger_reason=r.trigger_reason,
                pnl_usd=pnls.get(r.id),
                submitted_at=r.submitted_at,
                filled_at=r.filled_at,
                created_at=r.created_at,
            )
        )
    return out


@router.post("/{stock_id}/enable")
async def enable_stock(stock_id: int, session: AsyncSession = Depends(db_session)) -> dict:
    """Reset a halted stock so the orchestrator re-evaluates it.

    Both DISABLED (user opt-out) and ERROR (5-consecutive-failure freeze) are
    user-recoverable via this endpoint. We also clear ``last_error`` so the
    UI doesn't keep showing a stale error message.

    State restoration logic:
      - qty > 0 → HOLDING (avoids a duplicate BUY_INITIAL on an already-held position)
      - qty == 0 → INIT (genuinely idle; orchestrator will fire initial buy)
    """
    ts = (
        await session.execute(
            select(TradeState).where(TradeState.stock_config_id == stock_id)
        )
    ).scalar_one_or_none()
    if ts is None:
        raise HTTPException(404, "trade state not found")
    if ts.state in (State.DISABLED.value, State.ERROR.value):
        ts.state = State.HOLDING.value if ts.qty > 0 else State.INIT.value
        ts.last_error = None
    return {"ok": True}

