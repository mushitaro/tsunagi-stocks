from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from tsunagi.simulator.grid_search import grid_search
from tsunagi.simulator.recommender import (
    RANGE_CONFIG,
    load_klines_for_range,
    recommend_top,
)


router = APIRouter(prefix="/recommend", tags=["recommend"])


class RecommendRequest(BaseModel):
    # Ignore any unknown fields so older clients that still send TP/SL/DB
    # don't get a 422 — the recommender now derives those itself.
    model_config = ConfigDict(extra="ignore")

    range_label: str = Field(default="1M", pattern="^(1D|1W|1M|3M)$")
    universe: list[str] | None = None
    max_codes: int = Field(default=10, ge=1, le=200)
    initial_capital_usd: float = 1000.0
    reinvest: bool = True
    top_n: int = 5


class RecommendItem(BaseModel):
    code: str
    return_pct: float
    win_rate: float
    trade_count: int
    score: float
    final_capital_usd: float
    suggested_take_profit_pct: float
    suggested_stop_loss_pct: float
    suggested_dip_buy_pct: float


@router.post("/stocks", response_model=list[RecommendItem])
async def recommend_stocks(payload: RecommendRequest) -> list[RecommendItem]:
    out = await recommend_top(
        range_label=payload.range_label,
        universe=payload.universe,
        max_codes=payload.max_codes,
        initial_capital_usd=payload.initial_capital_usd,
        reinvest=payload.reinvest,
        top_n=payload.top_n,
    )
    return [RecommendItem(**c.__dict__) for c in out]


class GridSearchRequest(BaseModel):
    code: str = Field(pattern=r"^US\.[A-Z0-9.]+$")
    range_label: str = Field(default="1M", pattern="^(1D|1W|1M|3M)$")
    initial_capital_usd: float = 1000.0
    reinvest: bool = True
    top_n: int = 10
    # Grid step (% increment). 1.0 = coarse fast (~1300 combos), 0.5 = balanced
    # (~9000 combos, default), 0.25 = fine (~70k combos, slow).
    step: float = Field(default=0.5, ge=0.1, le=2.0)


class GridResultItem(BaseModel):
    take_profit_pct: float
    stop_loss_pct: float
    dip_buy_pct: float
    return_pct: float
    win_rate: float
    trade_count: int


@router.post("/params", response_model=list[GridResultItem])
async def search_optimal_params(payload: GridSearchRequest) -> list[GridResultItem]:
    cfg = RANGE_CONFIG[payload.range_label]
    klines = await load_klines_for_range(payload.code, payload.range_label)
    if len(klines) < 5:
        raise HTTPException(
            400,
            f"insufficient kline data for {payload.code} ({payload.range_label}): "
            f"got {len(klines)} bars (need at least 5). The market may be closed "
            f"or {cfg['ktype']} data is not yet available for this stock.",
        )

    step = payload.step
    if abs(step - 0.5) < 1e-9 and abs(cfg["default_step"] - 0.5) > 1e-9:
        step = cfg["default_step"]

    tp_lo, tp_hi = cfg["tp"]
    sl_lo, sl_hi = cfg["sl"]
    db_lo, db_hi = cfg["db"]

    out = grid_search(
        klines,
        initial_capital_usd=payload.initial_capital_usd,
        reinvest=payload.reinvest,
        tp_range=(tp_lo, tp_hi, step),
        sl_range=(sl_lo, sl_hi, step),
        db_range=(db_lo, db_hi, step),
    )
    with_trades = [g for g in out if g.trade_count > 0]
    final = with_trades if with_trades else out
    return [GridResultItem(**g.__dict__) for g in final[: payload.top_n]]


# Backwards compat: older tests / callers may import RANGE_DAYS
RANGE_DAYS = {"1D": 5, "1W": 14, "1M": 30, "3M": 90}
