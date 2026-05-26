"""Pure state-machine logic — no IO, no side effects.

Inputs:
  - StateSnapshot (current state, reference price, qty, cash, params)
  - market price tick

Outputs:
  - StateAction enum (NONE / BUY_INITIAL / SELL_TP / SELL_SL / BUY_DIP)
  - target qty (for BUY actions — see fractional note below)
  - reason

Fractional shares:
    moomoo Japan (FUTUJP) accepts fractional qty up to 4 decimal places
    when using NORMAL (limit) orders.  This matches the mobile app's
    '金額指定買付' (amount-based buy) behavior.

  - **BUY actions produce a fractional qty** (4-decimal precision) via
    ``_floor_qty`` — e.g. budget $68.97 at $200/share → qty=0.3448.
  - **SELL actions pass through ``snap.qty`` as-is** (full position close).
    The order router clips to ``can_sell_qty`` from the live position.

The engine layer wraps this with DB writes and order routing.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import floor


# moomoo Japan accepts fractional qty up to 4 decimals.
QTY_DECIMALS = 4
_QTY_SCALE = 10 ** QTY_DECIMALS


class State(str, Enum):
    INIT = "INIT"
    HOLDING = "HOLDING"
    WAITING_AFTER_PROFIT = "WAITING_AFTER_PROFIT"
    WAITING_AFTER_LOSS = "WAITING_AFTER_LOSS"
    DISABLED = "DISABLED"
    ERROR = "ERROR"


class TriggerReason(str, Enum):
    INITIAL = "INITIAL"
    TAKE_PROFIT = "TAKE_PROFIT"
    STOP_LOSS = "STOP_LOSS"
    DIP_BUY = "DIP_BUY"


class Action(str, Enum):
    NONE = "NONE"
    BUY_INITIAL = "BUY_INITIAL"
    SELL_TP = "SELL_TP"
    SELL_SL = "SELL_SL"
    BUY_DIP_AFTER_PROFIT = "BUY_DIP_AFTER_PROFIT"
    BUY_DIP_AFTER_LOSS = "BUY_DIP_AFTER_LOSS"


@dataclass(frozen=True)
class StateSnapshot:
    state: State
    reference_price_usd: float | None
    # qty can be fractional in DB (e.g. fractional buy of 0.3448 株).
    # The state machine reads it as-is for SELL actions (full position close).
    qty: float
    cash_reserved_usd: float
    initial_budget_usd: float
    take_profit_pct: float
    stop_loss_pct: float
    dip_buy_pct: float


@dataclass(frozen=True)
class Decision:
    action: Action
    # Fractional for BUY actions (4-decimal precision);
    # the current ``snap.qty`` (possibly fractional) is forwarded for SELL actions.
    target_qty: float
    reason: TriggerReason | None
    detail: str | None = None


def _floor_qty(usd_amount: float, price: float) -> float:
    """Largest fractional qty (4-decimal precision) buyable for ``usd_amount``.

    moomoo Japan (FUTUJP) accepts fractional qty up to 4 decimal places
    when using NORMAL (limit) orders — matching the mobile app's '金額指定
    買付' behavior.  Floor (not round) ensures we never exceed the budget.
    """
    if price <= 0 or usd_amount <= 0:
        return 0.0
    raw = usd_amount / price
    return floor(raw * _QTY_SCALE) / _QTY_SCALE


def evaluate(snap: StateSnapshot, current_price_usd: float) -> Decision:
    """Pure decision function. Caller is responsible for actually ordering."""
    if current_price_usd is None or current_price_usd <= 0:
        return Decision(Action.NONE, 0, None, "invalid_price")

    if snap.state in (State.DISABLED, State.ERROR):
        return Decision(Action.NONE, 0, None, "halted")

    if snap.state == State.INIT:
        # 新規追加 → 直ちに初期買付。予算 = initial_budget_usd（USDロック済み）。
        qty = _floor_qty(snap.initial_budget_usd, current_price_usd)
        if qty <= 0:
            return Decision(Action.NONE, 0, None, "init_qty_zero")
        return Decision(Action.BUY_INITIAL, qty, TriggerReason.INITIAL, "initial_buy")

    if snap.state == State.HOLDING:
        if snap.reference_price_usd is None or snap.qty <= 0:
            return Decision(Action.NONE, 0, None, "holding_inconsistent")
        tp_threshold = snap.reference_price_usd * (1 + snap.take_profit_pct / 100.0)
        sl_threshold = snap.reference_price_usd * (1 - snap.stop_loss_pct / 100.0)
        if current_price_usd >= tp_threshold:
            return Decision(
                Action.SELL_TP, snap.qty, TriggerReason.TAKE_PROFIT,
                f">= ref*{1+snap.take_profit_pct/100:.4f}",
            )
        if current_price_usd <= sl_threshold:
            return Decision(
                Action.SELL_SL, snap.qty, TriggerReason.STOP_LOSS,
                f"<= ref*{1-snap.stop_loss_pct/100:.4f}",
            )
        return Decision(Action.NONE, 0, None, "holding_within_band")

    if snap.state in (State.WAITING_AFTER_PROFIT, State.WAITING_AFTER_LOSS):
        if snap.reference_price_usd is None:
            return Decision(Action.NONE, 0, None, "waiting_no_ref")
        dip_threshold = snap.reference_price_usd * (1 - snap.dip_buy_pct / 100.0)
        if current_price_usd > dip_threshold:
            return Decision(Action.NONE, 0, None, "waiting_above_dip")

        if snap.state == State.WAITING_AFTER_PROFIT:
            qty = _floor_qty(snap.cash_reserved_usd, current_price_usd)
            if qty <= 0:
                return Decision(Action.NONE, 0, None, "no_cash")
            return Decision(
                Action.BUY_DIP_AFTER_PROFIT, qty, TriggerReason.DIP_BUY,
                "reinvest_all_cash",
            )

        # WAITING_AFTER_LOSS: 当初予算ベース、不足ならあるだけ
        usable = min(snap.initial_budget_usd, snap.cash_reserved_usd)
        qty = _floor_qty(usable, current_price_usd)
        if qty <= 0:
            return Decision(Action.NONE, 0, None, "no_cash_after_loss")
        return Decision(
            Action.BUY_DIP_AFTER_LOSS, qty, TriggerReason.DIP_BUY,
            "buy_initial_budget_or_remaining",
        )

    return Decision(Action.NONE, 0, None, f"unknown_state:{snap.state}")


def next_state_after_fill(
    current_state: State, action: Action
) -> State:
    """State transition after an order has been filled (full or final partial)."""
    if action == Action.BUY_INITIAL:
        return State.HOLDING
    if action == Action.SELL_TP:
        return State.WAITING_AFTER_PROFIT
    if action == Action.SELL_SL:
        return State.WAITING_AFTER_LOSS
    if action in (Action.BUY_DIP_AFTER_PROFIT, Action.BUY_DIP_AFTER_LOSS):
        return State.HOLDING
    return current_state
