from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import Portfolio, StockConfig, TradeState
from tsunagi.moomoo_client.account_resolver import (
    filter_us_demo,
    filter_us_real,
    list_accounts,
)


router = APIRouter(prefix="/portfolios", tags=["portfolios"])


class PortfolioOut(BaseModel):
    id: int
    name: str
    trd_env: str
    role: str
    acc_id: str
    security_firm: str | None
    jp_acc_type: str | None
    max_stocks: int
    virtual_capital_jpy: float
    auto_trade_enabled: int
    enabled: int
    created_at: datetime

    model_config = {"from_attributes": True}


class PortfolioCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    trd_env: str = Field(pattern="^(SIMULATE|REAL)$")
    role: str = Field(default="AUTO_TRADE", pattern="^(AUTO_TRADE|OBSERVE)$")
    acc_id: str
    security_firm: str | None = None
    jp_acc_type: str | None = None
    max_stocks: int = 4


@router.get("", response_model=list[PortfolioOut])
async def list_portfolios(session: AsyncSession = Depends(db_session)) -> list[Portfolio]:
    return list(
        (await session.execute(select(Portfolio).order_by(Portfolio.id))).scalars().all()
    )


@router.post("", response_model=PortfolioOut)
async def create_portfolio(
    payload: PortfolioCreate, session: AsyncSession = Depends(db_session)
) -> Portfolio:
    # auto_trade_enabled: SIMULATE defaults to ON, REAL defaults to OFF (manual-only).
    auto_default = 1 if payload.trd_env == "SIMULATE" else 0
    p = Portfolio(
        name=payload.name,
        trd_env=payload.trd_env,
        role=payload.role,
        acc_id=payload.acc_id,
        security_firm=payload.security_firm,
        jp_acc_type=payload.jp_acc_type,
        max_stocks=payload.max_stocks,
        auto_trade_enabled=auto_default,
    )
    session.add(p)
    await session.flush()
    return p


class AutoTradeToggle(BaseModel):
    auto_trade_enabled: bool


class PortfolioUpdate(BaseModel):
    virtual_capital_jpy: float | None = Field(default=None, ge=0)
    jp_acc_type: str | None = None


@router.patch("/{portfolio_id}", response_model=PortfolioOut)
async def update_portfolio(
    portfolio_id: int,
    payload: PortfolioUpdate,
    session: AsyncSession = Depends(db_session),
) -> Portfolio:
    p = (
        await session.execute(select(Portfolio).where(Portfolio.id == portfolio_id))
    ).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "portfolio not found")
    if payload.virtual_capital_jpy is not None:
        p.virtual_capital_jpy = payload.virtual_capital_jpy
    if payload.jp_acc_type is not None:
        VALID_ACC_TYPES = {'JP_TOKUTEI', 'JP_NISA_GENERAL', 'JP_NISA_GROWTH', 'JP_GENERAL'}
        if payload.jp_acc_type not in VALID_ACC_TYPES:
            raise HTTPException(400, f"invalid jp_acc_type: must be one of {VALID_ACC_TYPES}")
        p.jp_acc_type = payload.jp_acc_type
    return p


@router.post("/{portfolio_id}/auto-trade", response_model=PortfolioOut)
async def toggle_auto_trade(
    portfolio_id: int,
    payload: AutoTradeToggle,
    session: AsyncSession = Depends(db_session),
) -> Portfolio:
    """Batch on/off for every stock in this portfolio.

    The runtime gate (orchestrator) only checks per-stock TradeState.state, so
    this endpoint *also* updates the per-stock states to keep the UI promise:

      - on=True  → every TradeState in DISABLED is reset to INIT (and
                   `Portfolio.auto_trade_enabled = 1` for display only).
      - on=False → every active TradeState (INIT / HOLDING / WAITING_*) is
                   forced to DISABLED (`auto_trade_enabled = 0`).

    Per-stock toggles continue to work independently afterwards — this is just
    the bulk shortcut.
    """
    from sqlalchemy import update

    p = (
        await session.execute(select(Portfolio).where(Portfolio.id == portfolio_id))
    ).scalar_one_or_none()
    if p is None:
        raise HTTPException(404, "portfolio not found")
    p.auto_trade_enabled = 1 if payload.auto_trade_enabled else 0

    stock_ids_subq = (
        select(StockConfig.id).where(StockConfig.portfolio_id == portfolio_id)
    )
    if payload.auto_trade_enabled:
        # Re-enable: restore the correct state based on current position.
        # If the stock has qty > 0, it should go back to HOLDING (not INIT,
        # which would trigger a duplicate initial buy).
        # If qty == 0, the stock is genuinely idle and goes to INIT.
        disabled_rows = (
            await session.execute(
                select(TradeState)
                .where(
                    TradeState.stock_config_id.in_(stock_ids_subq),
                    TradeState.state == "DISABLED",
                )
            )
        ).scalars().all()
        for ts in disabled_rows:
            if ts.qty > 0:
                ts.state = "HOLDING"
            else:
                ts.state = "INIT"
    else:
        await session.execute(
            update(TradeState)
            .where(
                TradeState.stock_config_id.in_(stock_ids_subq),
                TradeState.state.in_(
                    ["INIT", "HOLDING", "WAITING_AFTER_PROFIT", "WAITING_AFTER_LOSS"]
                ),
            )
            .values(state="DISABLED")
        )
    return p


@router.get("/discover")
async def discover_accounts() -> dict:
    """Run moomoo account discovery."""
    accounts = list_accounts()
    return {
        "demo": [a.__dict__ for a in filter_us_demo(accounts)],
        "real": [a.__dict__ for a in filter_us_real(accounts)],
    }
