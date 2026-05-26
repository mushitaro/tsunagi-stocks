"""Simulation orchestration: persist runs and equity/trade rows.

Kline granularity is range-dependent and matches the recommender / optimizer
exactly (see :mod:`tsunagi.simulator.range_config`):

  - ``1D`` → 5-min bars over 4 days
  - ``1W`` → 60-min bars over 9 days
  - ``1M`` / ``3M`` → daily bars over 32 / 92 days

This keeps ``simulation = optimization = recommendation`` so a TP/SL/DB tuple
returned by ``/recommend/params`` reproduces the same return when re-run via
``/simulation/runs``. ``FIXED_FREQ`` keeps daily bars because its strategy
(N times per DAY/WEEK/MONTH) is inherently calendar-based.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta

from loguru import logger
from sqlalchemy import select

from tsunagi.db.models import (
    SimulationEquityCurve,
    SimulationRun,
    SimulationTrade,
)
from tsunagi.db.session import session_scope
from tsunagi.moomoo_client.fx_service import get_fx_service
from tsunagi.simulator.data_loader import get_daily_klines
from tsunagi.simulator.fixed_freq import FixedFreqParams, run_fixed_freq
from tsunagi.simulator.range_config import load_klines_for_range, range_days
from tsunagi.simulator.rule_based import BacktestParams, BacktestResult, run_rule_based


async def run_simulation(
    *,
    mode: str,
    code: str,
    range_label: str,
    params: dict,
) -> int:
    """Persist a simulation_runs row and return its id."""
    days = range_days(range_label)
    end_d = date.today()
    start_d = end_d - timedelta(days=days)
    initial = float(params.get("initial_capital_usd", 1000.0))

    async with session_scope() as ses:
        run = SimulationRun(
            mode=mode,
            code=code,
            range_label=range_label,
            range_start=datetime.combine(start_d, datetime.min.time()),
            range_end=datetime.combine(end_d, datetime.min.time()),
            params_json=json.dumps(params),
            initial_capital_usd=initial,
            status="RUNNING",
        )
        ses.add(run)
        await ses.flush()
        run_id = run.id

    try:
        if mode == "FIXED_FREQ":
            # FIXED_FREQ is calendar-based (N per DAY/WEEK/MONTH); always use daily bars.
            klines = await get_daily_klines(code, start_d, end_d)
        else:
            klines = await load_klines_for_range(code, range_label)
        if len(klines) < 2:
            await _mark_error(run_id, "insufficient kline data")
            return run_id

        if mode == "RULE_BASED":
            res = run_rule_based(
                klines,
                BacktestParams(
                    initial_capital_usd=initial,
                    take_profit_pct=float(params.get("take_profit_pct", 5.0)),
                    stop_loss_pct=float(params.get("stop_loss_pct", 7.0)),
                    dip_buy_pct=float(params.get("dip_buy_pct", 5.0)),
                    reinvest=bool(params.get("reinvest", True)),
                ),
            )
        elif mode == "FIXED_FREQ":
            res = run_fixed_freq(
                klines,
                FixedFreqParams(
                    initial_capital_usd=initial,
                    times=int(params.get("times", 3)),
                    period=str(params.get("period", "WEEK")).upper(),
                    reinvest=bool(params.get("reinvest", True)),
                ),
            )
        else:
            await _mark_error(run_id, f"unknown mode: {mode}")
            return run_id

        await _persist_results(run_id, res, klines[0].ts.date(), klines[-1].ts.date())
        return run_id
    except Exception as e:
        logger.exception(f"simulation run failed: {e}")
        await _mark_error(run_id, str(e))
        return run_id


async def _persist_results(
    run_id: int, res: BacktestResult, start_d: date, end_d: date
) -> None:
    fx_map = await get_fx_service().get_historical_daily(start_d, end_d)
    final_jpy = (
        res.final_capital_usd * fx_map.get(end_d, 0.0)
        if fx_map.get(end_d)
        else None
    )

    async with session_scope() as ses:
        run = (
            await ses.execute(select(SimulationRun).where(SimulationRun.id == run_id))
        ).scalar_one()
        run.status = "DONE"
        run.finished_at = datetime.utcnow()
        run.final_capital_usd = res.final_capital_usd
        run.final_capital_jpy = final_jpy
        run.total_return_pct = res.total_return_pct
        run.win_rate = res.win_rate
        run.trade_count = res.trade_count

        for ep in res.equity_curve:
            fx = fx_map.get(ep.ts.date())
            ses.add(
                SimulationEquityCurve(
                    run_id=run_id,
                    ts=ep.ts,
                    equity_usd=ep.equity_usd,
                    equity_jpy=(ep.equity_usd * fx) if fx else None,
                    position_qty=ep.position_qty,
                    state=ep.state,
                    fx_rate_usd_jpy=fx,
                )
            )
        for t in res.trades:
            fx = fx_map.get(t.ts.date())
            ses.add(
                SimulationTrade(
                    run_id=run_id, ts=t.ts, side=t.side, price_usd=t.price,
                    qty=t.qty, reason=t.reason, pnl_usd=t.pnl_usd,
                    fx_rate_usd_jpy=fx,
                )
            )


async def _mark_error(run_id: int, msg: str) -> None:
    async with session_scope() as ses:
        run = (
            await ses.execute(select(SimulationRun).where(SimulationRun.id == run_id))
        ).scalar_one()
        run.status = "ERROR"
        run.error = msg
        run.finished_at = datetime.utcnow()
