"""Stock recommender — score a universe by short-term performance.

For each candidate, run a coarse-step grid search over (TP, SL, DB) using the
range-appropriate kline granularity, pick the best-return combo, and report it
as the suggested parameter set. Stocks are ranked by ``return × (1 + win_rate)``.

If no (TP, SL, DB) combo fires any trade over the window, fall back to a
buy-and-hold return over the full window and emit the grid midpoint as the
suggested parameter set so the user has a sane starting point in the
simulation step.

Quota note: each unique code consumes 1 historical-kline quota per 30 days.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from loguru import logger

from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk
from tsunagi.simulator.data_loader import KlineRow
from tsunagi.simulator.grid_search import grid_search
from tsunagi.simulator.range_config import (  # noqa: F401  (re-exported)
    RANGE_CONFIG,
    load_klines_for_range,
)


@dataclass
class RecommendCandidate:
    code: str
    return_pct: float
    win_rate: float
    trade_count: int
    score: float
    final_capital_usd: float
    suggested_take_profit_pct: float
    suggested_stop_loss_pct: float
    suggested_dip_buy_pct: float


DEFAULT_TOP_US_TICKERS = [
    "US.AAPL", "US.MSFT", "US.NVDA", "US.GOOG", "US.AMZN",
    "US.META", "US.TSLA", "US.AVGO", "US.AMD", "US.NFLX",
    "US.ORCL", "US.ADBE", "US.CRM", "US.INTC", "US.CSCO",
    "US.SPY", "US.QQQ", "US.JPM", "US.BAC", "US.WMT",
]


async def fetch_universe(category: str = "AUTO") -> list[str]:
    if category != "DEFAULT" and sdk_is_available():
        try:
            ctx = get_context_manager().get_quote_ctx()
            for plate_code in ("US.SP500", "US.NDX100"):
                try:
                    ret, df = await asyncio.to_thread(ctx.get_plate_stock, plate_code)
                    if ret == sdk.RET_OK and df is not None:
                        codes = [str(r) for r in df["code"].tolist() if r]
                        if codes:
                            return codes
                except Exception as e:
                    logger.debug(f"plate_stock {plate_code}: {e}")
        except Exception as e:
            logger.debug(f"universe fetch failed: {e}")
    return DEFAULT_TOP_US_TICKERS


def _momentum_score(klines: list[KlineRow], window: int) -> tuple[float, float]:
    """Return (score, return_pct) for short-window momentum scoring."""
    if len(klines) < window + 1:
        return 0.0, 0.0
    recent = klines[-window:]
    baseline_close = klines[-window - 1].close_px
    end_close = recent[-1].close_px
    if baseline_close <= 0:
        return 0.0, 0.0
    ret_pct = (end_close - baseline_close) / baseline_close * 100
    if len(klines) >= 30:
        avg_vol = sum((k.volume or 0) for k in klines[-30:-window]) / max(1, 30 - window)
        recent_vol = sum((k.volume or 0) for k in recent) / max(1, window)
        rel_vol = recent_vol / avg_vol if avg_vol > 0 else 1.0
    else:
        rel_vol = 1.0
    score = ret_pct * (1 + min(rel_vol, 3.0))
    return score, ret_pct


def _grid_midpoint(cfg: dict) -> tuple[float, float, float]:
    tp = (cfg["tp"][0] + cfg["tp"][1]) / 2
    sl = (cfg["sl"][0] + cfg["sl"][1]) / 2
    db = (cfg["db"][0] + cfg["db"][1]) / 2
    return round(tp, 2), round(sl, 2), round(db, 2)


async def recommend_top(
    *,
    range_label: str = "1M",
    universe: list[str] | None = None,
    max_codes: int = 10,
    initial_capital_usd: float = 1000.0,
    reinvest: bool = True,
    top_n: int = 5,
) -> list[RecommendCandidate]:
    cfg = RANGE_CONFIG.get(range_label)
    if cfg is None:
        raise ValueError(f"unsupported range_label: {range_label}")

    codes = (universe or await fetch_universe())[:max_codes]
    candidates: list[RecommendCandidate] = []
    step = cfg["recommend_step"]
    tp_lo, tp_hi = cfg["tp"]
    sl_lo, sl_hi = cfg["sl"]
    db_lo, db_hi = cfg["db"]
    mid_tp, mid_sl, mid_db = _grid_midpoint(cfg)

    for code in codes:
        try:
            klines = await load_klines_for_range(code, range_label)
            if len(klines) < 5:
                logger.debug(f"recommend skip {code}: only {len(klines)} klines")
                continue

            grid = grid_search(
                klines,
                initial_capital_usd=initial_capital_usd,
                reinvest=reinvest,
                tp_range=(tp_lo, tp_hi, step),
                sl_range=(sl_lo, sl_hi, step),
                db_range=(db_lo, db_hi, step),
            )
            with_trades = [g for g in grid if g.trade_count > 0]
            if with_trades:
                best = with_trades[0]  # grid_search() returns sorted by return desc
                final_cap = initial_capital_usd * (1 + best.return_pct / 100)
                score = best.return_pct * (1 + min(best.win_rate, 100) / 100)
                candidates.append(
                    RecommendCandidate(
                        code=code,
                        return_pct=best.return_pct,
                        win_rate=best.win_rate,
                        trade_count=best.trade_count,
                        score=score,
                        final_capital_usd=final_cap,
                        suggested_take_profit_pct=best.take_profit_pct,
                        suggested_stop_loss_pct=best.stop_loss_pct,
                        suggested_dip_buy_pct=best.dip_buy_pct,
                    )
                )
            else:
                # Backtest produced zero trades for every combo — fall back to
                # buy-and-hold over the FULL fetched window. This keeps the
                # ranking deterministic given the same kline data (the previous
                # momentum_score path used a 1-bar window for 1D, which made
                # results swing wildly between calls). Grid midpoint is used as
                # the suggested params so the user has a sane starting point in
                # the simulation step.
                first_close = klines[0].close_px
                last_close = klines[-1].close_px
                ret_pct = (
                    (last_close - first_close) / first_close * 100
                    if first_close > 0
                    else 0.0
                )
                final_cap = initial_capital_usd * (1 + ret_pct / 100)
                candidates.append(
                    RecommendCandidate(
                        code=code,
                        return_pct=ret_pct,
                        win_rate=0.0,
                        trade_count=0,
                        # No win_rate signal in fallback → score == raw return so
                        # ranking is comparable with the primary path's score.
                        score=ret_pct,
                        final_capital_usd=final_cap,
                        suggested_take_profit_pct=mid_tp,
                        suggested_stop_loss_pct=mid_sl,
                        suggested_dip_buy_pct=mid_db,
                    )
                )
        except Exception as e:
            logger.debug(f"recommend skip {code}: {e}")
            continue

    candidates.sort(key=lambda c: c.score, reverse=True)
    return candidates[:top_n]
