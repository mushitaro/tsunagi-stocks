"""RULE_BASED backtest: apply +TP/-SL/-DB% to historical klines.

Decision model (matches the live state machine in ``engine/state_machine.py``):

  - The trigger reference is **always** the entry price (``ref_price``) — i.e.
    the price at which the position was last opened or closed. TP/SL/DB are
    expressed as fixed percentages from ``ref_price``.
  - Within each bar we use ``open_px`` for gap detection and ``high_px`` /
    ``low_px`` for intra-bar threshold touches. Using only ``close_px`` would
    miss any trigger that was hit and reverted within the bar — which the live
    1-second tick loop *would* catch — so high/low is the closer model.

Fill model:

  - Gap-up (``open >= tp``) or gap-down (``open <= sl`` / ``open <= db``):
    fill at ``open_px``.
  - Otherwise, intra-bar threshold touch fills at the **threshold price** itself
    (limit-order analogue), not at the next bar's open.

Intra-bar collision rules:

  - HOLDING with both ``high >= tp`` and ``low <= sl``: pick the side closer to
    ``open`` — that's the side the price reached first under the standard
    "open → near extreme → far extreme → close" assumption.
  - WAITING → DIP_BUY transitions to HOLDING but **does not** evaluate TP/SL in
    the same bar (and vice versa). Bar OHLC cannot tell us the order in which
    extremes were visited, so we conservatively defer the second leg to the
    next bar. This biases the simulator slightly toward fewer round-trips than
    a perfect tick replay would produce — preferable to over-fitting on
    speculative intra-bar ordering.

Fractional shares: moomoo Japan supports fractional positions (e.g. 0.3109 株).
The simulator therefore models qty as float, quantized to 4 decimal places
(moomoo's accepted precision — see ``api/routes/orders.py:135``).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from math import floor

from tsunagi.simulator.data_loader import KlineRow


# moomoo Japan accepts fractional qty up to 4 decimals.
QTY_DECIMALS = 4
_QTY_SCALE = 10 ** QTY_DECIMALS


def _quantize_qty(raw: float) -> float:
    """Floor to QTY_DECIMALS so we never request more than `usd_amount` worth.

    Rounding up could produce a cost that exceeds available cash by a fraction
    of a cent — using floor matches what the live order router does.
    """
    if raw <= 0:
        return 0.0
    return floor(raw * _QTY_SCALE) / _QTY_SCALE


@dataclass
class BacktestParams:
    initial_capital_usd: float
    take_profit_pct: float = 5.0
    stop_loss_pct: float = 7.0
    dip_buy_pct: float = 5.0
    reinvest: bool = True  # True=再投資、False=固定額


@dataclass
class TradeEvent:
    ts: datetime
    side: str  # 'BUY' / 'SELL'
    price: float
    qty: float  # fractional, quantized to QTY_DECIMALS
    reason: str  # 'INITIAL'/'TAKE_PROFIT'/'STOP_LOSS'/'DIP_BUY'
    pnl_usd: float | None = None


@dataclass
class EquityPoint:
    ts: datetime
    equity_usd: float
    position_qty: float  # fractional
    state: str


@dataclass
class BacktestResult:
    final_capital_usd: float
    total_return_pct: float
    win_rate: float
    trade_count: int
    max_drawdown_pct: float
    trades: list[TradeEvent] = field(default_factory=list)
    equity_curve: list[EquityPoint] = field(default_factory=list)


def _floor_qty(usd_amount: float, price: float) -> float:
    """Return the largest fractional qty (4-decimal precision) buyable for usd_amount."""
    if price <= 0 or usd_amount <= 0:
        return 0.0
    return _quantize_qty(usd_amount / price)


def run_rule_based(klines: list[KlineRow], params: BacktestParams) -> BacktestResult:
    if len(klines) < 2:
        return BacktestResult(
            final_capital_usd=params.initial_capital_usd,
            total_return_pct=0.0,
            win_rate=0.0,
            trade_count=0,
            max_drawdown_pct=0.0,
        )

    cash = params.initial_capital_usd
    qty: float = 0.0
    state = "WAITING_AFTER_PROFIT"
    ref_price = klines[0].open_px

    trades: list[TradeEvent] = []
    equity: list[EquityPoint] = []

    profitable_trades = 0
    total_round_trips = 0
    last_buy_price: float | None = None
    last_buy_qty: float = 0.0

    peak_equity = params.initial_capital_usd
    max_dd = 0.0

    def _record_equity(bar: KlineRow, current_state: str) -> None:
        nonlocal peak_equity, max_dd
        eq = cash + qty * bar.close_px
        equity.append(
            EquityPoint(ts=bar.ts, equity_usd=eq, position_qty=qty, state=current_state)
        )
        if eq > peak_equity:
            peak_equity = eq
        if peak_equity > 0:
            dd = (peak_equity - eq) / peak_equity * 100
            if dd > max_dd:
                max_dd = dd

    for i, bar in enumerate(klines):
        # ── Initial buy: fill at first bar's open, then defer judgment to next bar.
        if i == 0:
            buy_qty = _floor_qty(cash, bar.open_px)
            if buy_qty > 0:
                cost = buy_qty * bar.open_px
                cash -= cost
                qty = buy_qty
                last_buy_price = bar.open_px
                last_buy_qty = buy_qty
                trades.append(
                    TradeEvent(
                        ts=bar.ts, side="BUY", price=bar.open_px,
                        qty=buy_qty, reason="INITIAL",
                    )
                )
                state = "HOLDING"
                ref_price = bar.open_px
            _record_equity(bar, state)
            continue

        # ── HOLDING: check TP / SL.
        if state == "HOLDING" and ref_price is not None and qty > 0:
            tp = ref_price * (1 + params.take_profit_pct / 100)
            sl = ref_price * (1 - params.stop_loss_pct / 100)

            fill_price: float | None = None
            reason = ""
            next_state = state

            if bar.open_px >= tp:
                fill_price = bar.open_px
                reason = "TAKE_PROFIT"
                next_state = "WAITING_AFTER_PROFIT"
            elif bar.open_px <= sl:
                fill_price = bar.open_px
                reason = "STOP_LOSS"
                next_state = "WAITING_AFTER_LOSS"
            else:
                tp_touch = bar.high_px >= tp
                sl_touch = bar.low_px <= sl
                if tp_touch and sl_touch:
                    # Pick the side closer to open as the first-hit.
                    if abs(tp - bar.open_px) <= abs(bar.open_px - sl):
                        fill_price = tp
                        reason = "TAKE_PROFIT"
                        next_state = "WAITING_AFTER_PROFIT"
                    else:
                        fill_price = sl
                        reason = "STOP_LOSS"
                        next_state = "WAITING_AFTER_LOSS"
                elif tp_touch:
                    fill_price = tp
                    reason = "TAKE_PROFIT"
                    next_state = "WAITING_AFTER_PROFIT"
                elif sl_touch:
                    fill_price = sl
                    reason = "STOP_LOSS"
                    next_state = "WAITING_AFTER_LOSS"

            if fill_price is not None:
                proceeds = qty * fill_price
                pnl = (
                    (fill_price - last_buy_price) * qty
                    if last_buy_price is not None
                    else 0.0
                )
                if pnl > 0:
                    profitable_trades += 1
                total_round_trips += 1
                if not params.reinvest:
                    # 固定額モード：cash に戻すのは「初期予算 + 買付に使った額」のみ
                    # 利益分は除外（=切り捨て）
                    cash = params.initial_capital_usd
                else:
                    cash += proceeds
                trades.append(
                    TradeEvent(
                        ts=bar.ts, side="SELL", price=fill_price, qty=last_buy_qty,
                        reason=reason, pnl_usd=pnl,
                    )
                )
                qty = 0.0
                ref_price = fill_price
                state = next_state
                # Defer DIP_BUY evaluation to the next bar.
                _record_equity(bar, state)
                continue

        # ── WAITING: check DIP_BUY.
        elif state in ("WAITING_AFTER_PROFIT", "WAITING_AFTER_LOSS") and ref_price is not None:
            db = ref_price * (1 - params.dip_buy_pct / 100)
            fill_price = None

            if bar.open_px <= db:
                fill_price = bar.open_px
            elif bar.low_px <= db:
                fill_price = db

            if fill_price is not None:
                if state == "WAITING_AFTER_PROFIT":
                    usable = cash if params.reinvest else min(params.initial_capital_usd, cash)
                else:  # WAITING_AFTER_LOSS — 当初予算 cap
                    usable = min(params.initial_capital_usd, cash)
                buy_qty = _floor_qty(usable, fill_price)
                if buy_qty > 0:
                    cost = buy_qty * fill_price
                    cash -= cost
                    qty = buy_qty
                    last_buy_price = fill_price
                    last_buy_qty = buy_qty
                    trades.append(
                        TradeEvent(
                            ts=bar.ts, side="BUY", price=fill_price, qty=buy_qty,
                            reason="DIP_BUY",
                        )
                    )
                    state = "HOLDING"
                    ref_price = fill_price
                    # Defer TP/SL evaluation to the next bar.

        _record_equity(bar, state)

    return BacktestResult(
        final_capital_usd=equity[-1].equity_usd if equity else params.initial_capital_usd,
        total_return_pct=(
            (equity[-1].equity_usd - params.initial_capital_usd)
            / params.initial_capital_usd * 100
            if equity
            else 0.0
        ),
        win_rate=(profitable_trades / total_round_trips * 100) if total_round_trips > 0 else 0.0,
        trade_count=len([t for t in trades if t.side == "SELL"]),
        max_drawdown_pct=max_dd,
        trades=trades,
        equity_curve=equity,
    )
