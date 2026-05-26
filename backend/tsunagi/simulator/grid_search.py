"""Grid search over (TP, SL, DB) for a given stock — pure-Python, vectorized over klines."""
from __future__ import annotations

from dataclasses import dataclass

from tsunagi.simulator.data_loader import KlineRow
from tsunagi.simulator.rule_based import BacktestParams, run_rule_based


@dataclass
class GridResult:
    take_profit_pct: float
    stop_loss_pct: float
    dip_buy_pct: float
    return_pct: float
    win_rate: float
    trade_count: int


def grid_search(
    klines: list[KlineRow],
    *,
    initial_capital_usd: float = 1000.0,
    tp_range: tuple[float, float, float] = (1.0, 10.0, 0.5),
    sl_range: tuple[float, float, float] = (3.0, 15.0, 0.5),
    db_range: tuple[float, float, float] = (1.0, 10.0, 0.5),
    reinvest: bool = True,
) -> list[GridResult]:
    def _arange(start: float, end: float, step: float) -> list[float]:
        out = []
        v = start
        while v <= end + 1e-9:
            out.append(round(v, 4))
            v += step
        return out

    tps = _arange(*tp_range)
    sls = _arange(*sl_range)
    dbs = _arange(*db_range)
    results: list[GridResult] = []
    for tp in tps:
        for sl in sls:
            for db in dbs:
                res = run_rule_based(
                    klines,
                    BacktestParams(
                        initial_capital_usd=initial_capital_usd,
                        take_profit_pct=tp,
                        stop_loss_pct=sl,
                        dip_buy_pct=db,
                        reinvest=reinvest,
                    ),
                )
                results.append(
                    GridResult(
                        take_profit_pct=tp,
                        stop_loss_pct=sl,
                        dip_buy_pct=db,
                        return_pct=res.total_return_pct,
                        win_rate=res.win_rate,
                        trade_count=res.trade_count,
                    )
                )
    results.sort(key=lambda r: r.return_pct, reverse=True)
    return results
