from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import (
    Portfolio,
    RealAccountSnapshot,
    RealPositionCache,
)


router = APIRouter(prefix="/real", tags=["real"])


class RealPositionOut(BaseModel):
    code: str
    qty: float
    average_cost_usd: float | None
    market_val_usd: float | None
    nominal_price_usd: float | None
    unrealized_pl_usd: float | None
    pl_ratio_avg_cost: float | None
    fetched_at: datetime

    model_config = {"from_attributes": True}


class RealAccountSnapshotOut(BaseModel):
    ts: datetime
    total_assets_usd: float | None
    us_cash_usd: float | None
    frozen_cash_usd: float | None
    market_val_usd: float | None
    fx_rate_usd_jpy: float | None

    model_config = {"from_attributes": True}


@router.get("/portfolios/{portfolio_id}/positions", response_model=list[RealPositionOut])
async def list_positions(
    portfolio_id: int, session: AsyncSession = Depends(db_session)
) -> list[RealPositionCache]:
    p = (await session.execute(select(Portfolio).where(Portfolio.id == portfolio_id))).scalar_one_or_none()
    if p is None or p.trd_env != "REAL":
        raise HTTPException(404, "real portfolio not found")
    return list(
        (
            await session.execute(
                select(RealPositionCache).where(RealPositionCache.portfolio_id == portfolio_id)
            )
        ).scalars().all()
    )


@router.get("/portfolios/{portfolio_id}/account", response_model=list[RealAccountSnapshotOut])
async def account_history(
    portfolio_id: int,
    hours: int = 24,
    session: AsyncSession = Depends(db_session),
) -> list[RealAccountSnapshot]:
    p = (await session.execute(select(Portfolio).where(Portfolio.id == portfolio_id))).scalar_one_or_none()
    if p is None or p.trd_env != "REAL":
        raise HTTPException(404, "real portfolio not found")
    since = datetime.utcnow() - timedelta(hours=hours)
    return list(
        (
            await session.execute(
                select(RealAccountSnapshot)
                .where(
                    RealAccountSnapshot.portfolio_id == portfolio_id,
                    RealAccountSnapshot.ts >= since,
                )
                .order_by(RealAccountSnapshot.ts)
            )
        ).scalars().all()
    )
