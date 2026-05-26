"""Time-series snapshot API for charts."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import PriceSnapshot, StockConfig


router = APIRouter(prefix="/snapshots", tags=["snapshots"])


class SnapshotPoint(BaseModel):
    ts: datetime
    market_price_usd: float
    position_value_usd: float
    cash_reserved_usd: float
    total_principal_usd: float
    fx_rate_usd_jpy: float | None


@router.get("/stocks/{stock_id}", response_model=list[SnapshotPoint])
async def stock_snapshots(
    stock_id: int,
    hours: int = 24,
    session: AsyncSession = Depends(db_session),
) -> list[PriceSnapshot]:
    cfg = (
        await session.execute(select(StockConfig).where(StockConfig.id == stock_id))
    ).scalar_one_or_none()
    if cfg is None:
        raise HTTPException(404, "stock not found")
    since = datetime.utcnow() - timedelta(hours=hours)
    return list(
        (
            await session.execute(
                select(PriceSnapshot)
                .where(
                    PriceSnapshot.stock_config_id == stock_id,
                    PriceSnapshot.ts >= since,
                )
                .order_by(PriceSnapshot.ts)
            )
        ).scalars().all()
    )
