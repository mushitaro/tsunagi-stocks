from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tsunagi.api.deps import db_session
from tsunagi.db.models import (
    SimulationEquityCurve,
    SimulationRun,
    SimulationTrade,
)
from tsunagi.simulator.runner import run_simulation


router = APIRouter(prefix="/simulation", tags=["simulation"])


class SimulationRequest(BaseModel):
    mode: str = Field(pattern="^(RULE_BASED|FIXED_FREQ)$")
    code: str = Field(pattern=r"^US\.[A-Z0-9.]+$")
    range_label: str = Field(pattern="^(1D|1W|1M|3M)$")
    params: dict = Field(default_factory=dict)


class SimulationOut(BaseModel):
    id: int
    run_uuid: str
    mode: str
    code: str
    range_label: str
    initial_capital_usd: float
    final_capital_usd: float | None
    final_capital_jpy: float | None
    total_return_pct: float | None
    win_rate: float | None
    trade_count: int | None
    status: str
    error: str | None
    created_at: datetime
    finished_at: datetime | None

    model_config = {"from_attributes": True}


class EquityPoint(BaseModel):
    ts: datetime
    equity_usd: float
    equity_jpy: float | None
    position_qty: float  # fractional (moomoo Japan)
    state: str
    fx_rate_usd_jpy: float | None


class TradePoint(BaseModel):
    ts: datetime
    side: str
    price_usd: float
    qty: float  # fractional
    reason: str
    pnl_usd: float | None


@router.post("/run", response_model=SimulationOut)
async def run(
    payload: SimulationRequest,
    bg: BackgroundTasks,
    session: AsyncSession = Depends(db_session),
) -> SimulationRun:
    run_id = await run_simulation(
        mode=payload.mode,
        code=payload.code,
        range_label=payload.range_label,
        params=payload.params,
    )
    return (
        await session.execute(select(SimulationRun).where(SimulationRun.id == run_id))
    ).scalar_one()


@router.get("/runs", response_model=list[SimulationOut])
async def list_runs(
    code: str | None = None,
    limit: int = 50,
    session: AsyncSession = Depends(db_session),
) -> list[SimulationRun]:
    stmt = select(SimulationRun).order_by(SimulationRun.id.desc()).limit(limit)
    if code:
        stmt = stmt.where(SimulationRun.code == code)
    return list((await session.execute(stmt)).scalars().all())


@router.get("/runs/{run_id}", response_model=SimulationOut)
async def get_run(run_id: int, session: AsyncSession = Depends(db_session)) -> SimulationRun:
    r = (
        await session.execute(select(SimulationRun).where(SimulationRun.id == run_id))
    ).scalar_one_or_none()
    if r is None:
        raise HTTPException(404, "run not found")
    return r


@router.get("/runs/{run_id}/equity", response_model=list[EquityPoint])
async def equity_curve(
    run_id: int, session: AsyncSession = Depends(db_session)
) -> list[SimulationEquityCurve]:
    return list(
        (
            await session.execute(
                select(SimulationEquityCurve)
                .where(SimulationEquityCurve.run_id == run_id)
                .order_by(SimulationEquityCurve.ts)
            )
        ).scalars().all()
    )


@router.get("/runs/{run_id}/trades", response_model=list[TradePoint])
async def trades(
    run_id: int, session: AsyncSession = Depends(db_session)
) -> list[SimulationTrade]:
    return list(
        (
            await session.execute(
                select(SimulationTrade)
                .where(SimulationTrade.run_id == run_id)
                .order_by(SimulationTrade.ts)
            )
        ).scalars().all()
    )
