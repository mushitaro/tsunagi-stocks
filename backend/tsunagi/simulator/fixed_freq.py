"""FIXED_FREQ mode: mechanically alternate BUY/SELL N times per day/week/month."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from tsunagi.simulator.data_loader import KlineRow
from tsunagi.simulator.rule_based import (
    BacktestResult,
    EquityPoint,
    TradeEvent,
    _quantize_qty,
)


@dataclass
class FixedFreqParams:
    initial_capital_usd: float
    times: int  # 1..9
    period: str  # 'DAY' | 'WEEK' | 'MONTH'
    reinvest: bool = True


def _period_key(d: datetime, period: str) -> str:
    if period == "DAY":
        return d.strftime("%Y-%m-%d")
    if period == "WEEK":
        iso = d.isocalendar()
        return f"{iso[0]}-W{iso[1]:02d}"
    if period == "MONTH":
        return d.strftime("%Y-%m")
    raise ValueError(f"unknown period: {period}")


def run_fixed_freq(klines: list[KlineRow], p: FixedFreqParams) -> BacktestResult:
    if len(klines) < 2 or p.times <= 0:
        return BacktestResult(
            final_capital_usd=p.initial_capital_usd,
            total_return_pct=0.0,
            win_rate=0.0,
            trade_count=0,
            max_drawdown_pct=0.0,
        )

    # Group bars by period and pick `times` evenly spaced within each group
    groups: dict[str, list[int]] = {}
    for i, k in enumerate(klines):
        groups.setdefault(_period_key(k.ts, p.period), []).append(i)
    selected_indices: set[int] = set()
    for indices in groups.values():
        if not indices:
            continue
        n = min(p.times, len(indices))
        if n == 1:
            selected_indices.add(indices[len(indices) // 2])
        else:
            step = (len(indices) - 1) / (n - 1)
            for j in range(n):
                selected_indices.add(indices[round(j * step)])

    cash = p.initial_capital_usd
    qty: float = 0.0
    last_buy_price: float | None = None
    side_next = "BUY"
    trades: list[TradeEvent] = []
    equity: list[EquityPoint] = []
    peak = cash
    max_dd = 0.0

    for i, k in enumerate(klines):
        if i in selected_indices:
            if side_next == "BUY":
                usable = cash if p.reinvest else min(p.initial_capital_usd, cash)
                buy_qty = _quantize_qty(usable / k.close_px) if k.close_px > 0 else 0.0
                if buy_qty > 0:
                    cash -= buy_qty * k.close_px
                    qty += buy_qty
                    last_buy_price = k.close_px
                    trades.append(TradeEvent(ts=k.ts, side="BUY", price=k.close_px, qty=buy_qty, reason="FIXED_FREQ"))
                    side_next = "SELL"
            else:
                if qty > 0:
                    proceeds = qty * k.close_px
                    pnl = (k.close_px - (last_buy_price or k.close_px)) * qty
                    if not p.reinvest:
                        cash = p.initial_capital_usd
                    else:
                        cash += proceeds
                    trades.append(
                        TradeEvent(ts=k.ts, side="SELL", price=k.close_px, qty=qty, reason="FIXED_FREQ", pnl_usd=pnl)
                    )
                    qty = 0.0
                    side_next = "BUY"
        eq = cash + qty * k.close_px
        equity.append(EquityPoint(ts=k.ts, equity_usd=eq, position_qty=qty, state="FIXED_FREQ"))
        peak = max(peak, eq)
        if peak > 0:
            max_dd = max(max_dd, (peak - eq) / peak * 100)

    final_eq = equity[-1].equity_usd if equity else p.initial_capital_usd
    sells = [t for t in trades if t.side == "SELL"]
    wins = sum(1 for t in sells if (t.pnl_usd or 0) > 0)
    return BacktestResult(
        final_capital_usd=final_eq,
        total_return_pct=(final_eq - p.initial_capital_usd) / p.initial_capital_usd * 100,
        win_rate=(wins / len(sells) * 100) if sells else 0.0,
        trade_count=len(sells),
        max_drawdown_pct=max_dd,
        trades=trades,
        equity_curve=equity,
    )
