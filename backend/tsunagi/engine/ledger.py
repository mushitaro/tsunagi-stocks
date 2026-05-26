"""Per-stock cash_reserved_usd ledger updates.

`cash_reserved_usd` represents the USD pocket dedicated to one stock_config.
- Initial value at registration: equal to `initial_budget_usd`.
- After BUY fill: subtract qty*fill_price + fees.
- After SELL fill: add qty*fill_price (fees already paid out from realized cash).

Returns the new cash value; caller persists.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FillSummary:
    side: str  # 'BUY' | 'SELL'
    qty: float
    avg_fill_price_usd: float
    fees_usd: float = 0.0


def apply_fill(
    cash_reserved_usd: float, current_qty: float, fill: FillSummary
) -> tuple[float, float]:
    if fill.qty <= 0:
        return cash_reserved_usd, current_qty
    notional = fill.qty * fill.avg_fill_price_usd
    if fill.side.upper() == "BUY":
        new_cash = cash_reserved_usd - notional - fill.fees_usd
        new_qty = current_qty + fill.qty
    elif fill.side.upper() == "SELL":
        new_cash = cash_reserved_usd + notional - fill.fees_usd
        new_qty = max(0.0, current_qty - fill.qty)
    else:
        raise ValueError(f"unknown side: {fill.side}")
    if new_cash < 0:
        new_cash = 0.0
    return float(new_cash), float(new_qty)


def weighted_avg_price(prev_avg: float | None, prev_qty: float, fill: FillSummary) -> float:
    """For partial-fill aggregation: rolling weighted average (BUY only)."""
    if fill.side.upper() != "BUY":
        return prev_avg if prev_avg is not None else fill.avg_fill_price_usd
    if prev_avg is None or prev_qty <= 0:
        return fill.avg_fill_price_usd
    total_qty = prev_qty + fill.qty
    if total_qty <= 0:
        return fill.avg_fill_price_usd
    return (prev_avg * prev_qty + fill.avg_fill_price_usd * fill.qty) / total_qty
