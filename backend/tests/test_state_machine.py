from __future__ import annotations

import pytest

from tsunagi.engine.state_machine import (
    Action,
    Decision,
    State,
    StateSnapshot,
    TriggerReason,
    evaluate,
    next_state_after_fill,
)


def make_snapshot(**overrides) -> StateSnapshot:
    base = dict(
        state=State.HOLDING,
        reference_price_usd=100.0,
        qty=10,
        cash_reserved_usd=0.0,
        initial_budget_usd=1000.0,
        take_profit_pct=5.0,
        stop_loss_pct=7.0,
        dip_buy_pct=5.0,
    )
    base.update(overrides)
    return StateSnapshot(**base)  # type: ignore[arg-type]


# ---- INIT ----

def test_init_triggers_initial_buy():
    snap = make_snapshot(state=State.INIT, qty=0, cash_reserved_usd=1000.0, reference_price_usd=None)
    d = evaluate(snap, current_price_usd=100.0)
    assert d.action == Action.BUY_INITIAL
    assert d.target_qty == 10.0  # floor4(1000 / 100) = 10.0
    assert d.reason == TriggerReason.INITIAL


def test_init_fractional_buy():
    """Budget that buys a fractional qty — the core use case for 金額指定買付."""
    snap = make_snapshot(
        state=State.INIT, qty=0, cash_reserved_usd=68.97,
        initial_budget_usd=68.97, reference_price_usd=None,
    )
    d = evaluate(snap, current_price_usd=200.0)
    assert d.action == Action.BUY_INITIAL
    # floor4(68.97 / 200) = floor4(0.34485) = 0.3448
    assert d.target_qty == 0.3448


def test_init_tiny_budget_still_buys():
    """Even a ¥500 budget (~$3.45) should produce a fractional qty."""
    snap = make_snapshot(
        state=State.INIT, qty=0, cash_reserved_usd=3.45,
        initial_budget_usd=3.45, reference_price_usd=None,
    )
    d = evaluate(snap, current_price_usd=200.0)
    assert d.action == Action.BUY_INITIAL
    # floor4(3.45 / 200) = floor4(0.01725) = 0.0172
    assert d.target_qty == 0.0172


def test_init_with_zero_budget_returns_none():
    snap = make_snapshot(
        state=State.INIT, qty=0, cash_reserved_usd=0.0,
        initial_budget_usd=0.0, reference_price_usd=None,
    )
    d = evaluate(snap, current_price_usd=100.0)
    assert d.action == Action.NONE
    assert d.detail == "init_qty_zero"


# ---- HOLDING: take profit ----

def test_holding_take_profit_at_5pct():
    snap = make_snapshot()
    d = evaluate(snap, current_price_usd=105.0)
    assert d.action == Action.SELL_TP
    assert d.target_qty == 10
    assert d.reason == TriggerReason.TAKE_PROFIT


def test_holding_no_action_just_below_tp():
    snap = make_snapshot()
    d = evaluate(snap, current_price_usd=104.99)
    assert d.action == Action.NONE


# ---- HOLDING: stop loss ----

def test_holding_stop_loss_at_7pct():
    snap = make_snapshot()
    d = evaluate(snap, current_price_usd=93.0)
    assert d.action == Action.SELL_SL
    assert d.target_qty == 10
    assert d.reason == TriggerReason.STOP_LOSS


def test_holding_no_action_in_band():
    snap = make_snapshot()
    d = evaluate(snap, current_price_usd=98.0)
    assert d.action == Action.NONE


# ---- WAITING_AFTER_PROFIT: dip buy reinvest ----

def test_waiting_after_profit_reinvests_all_cash():
    snap = make_snapshot(
        state=State.WAITING_AFTER_PROFIT,
        qty=0,
        reference_price_usd=105.0,
        cash_reserved_usd=1050.0,  # post-profit cash
    )
    d = evaluate(snap, current_price_usd=99.75)  # exactly -5% from 105
    assert d.action == Action.BUY_DIP_AFTER_PROFIT
    # floor4(1050 / 99.75) = floor4(10.5263...) = 10.5263
    assert d.target_qty == 10.5263
    assert d.reason == TriggerReason.DIP_BUY


def test_waiting_no_action_above_dip_threshold():
    snap = make_snapshot(
        state=State.WAITING_AFTER_PROFIT, qty=0, reference_price_usd=105.0,
        cash_reserved_usd=1050.0,
    )
    d = evaluate(snap, current_price_usd=100.0)
    assert d.action == Action.NONE


# ---- WAITING_AFTER_LOSS: original budget cap ----

def test_waiting_after_loss_uses_initial_budget_cap():
    snap = make_snapshot(
        state=State.WAITING_AFTER_LOSS,
        qty=0,
        reference_price_usd=93.0,
        cash_reserved_usd=930.0,
        initial_budget_usd=1000.0,
    )
    # cash 930 < initial 1000, so usable = 930. Price post-dip: 93*0.95 = 88.35
    d = evaluate(snap, current_price_usd=88.35)
    assert d.action == Action.BUY_DIP_AFTER_LOSS
    # floor4(930 / 88.35) = floor4(10.5263...) = 10.5263
    assert d.target_qty == 10.5263


def test_waiting_after_loss_caps_at_initial_budget_when_cash_is_more():
    snap = make_snapshot(
        state=State.WAITING_AFTER_LOSS,
        qty=0,
        reference_price_usd=200.0,
        cash_reserved_usd=5000.0,   # plenty
        initial_budget_usd=1000.0,
    )
    # post-dip: 200 * 0.95 = 190
    d = evaluate(snap, current_price_usd=190.0)
    assert d.action == Action.BUY_DIP_AFTER_LOSS
    # uses min(1000, 5000) = 1000 → floor4(1000 / 190) = floor4(5.2631...) = 5.2631
    assert d.target_qty == 5.2631


# ---- DISABLED / ERROR ----

def test_disabled_returns_none():
    snap = make_snapshot(state=State.DISABLED)
    assert evaluate(snap, 105.0).action == Action.NONE


def test_error_returns_none():
    snap = make_snapshot(state=State.ERROR)
    assert evaluate(snap, 93.0).action == Action.NONE


# ---- invalid inputs ----

@pytest.mark.parametrize("price", [0.0, -1.0])
def test_invalid_price(price: float):
    snap = make_snapshot()
    assert evaluate(snap, price).action == Action.NONE


# ---- transitions ----

def test_transition_init_to_holding_after_initial_fill():
    assert next_state_after_fill(State.INIT, Action.BUY_INITIAL) == State.HOLDING


def test_transition_holding_to_waiting_after_profit():
    assert next_state_after_fill(State.HOLDING, Action.SELL_TP) == State.WAITING_AFTER_PROFIT


def test_transition_holding_to_waiting_after_loss():
    assert next_state_after_fill(State.HOLDING, Action.SELL_SL) == State.WAITING_AFTER_LOSS


def test_transition_waiting_dip_to_holding():
    assert (
        next_state_after_fill(State.WAITING_AFTER_PROFIT, Action.BUY_DIP_AFTER_PROFIT)
        == State.HOLDING
    )
    assert (
        next_state_after_fill(State.WAITING_AFTER_LOSS, Action.BUY_DIP_AFTER_LOSS)
        == State.HOLDING
    )


# ---- SELL: fractional qty pass-through ----

def test_sell_passes_fractional_qty_unchanged():
    """SELL must forward snap.qty as-is for full position close."""
    snap = make_snapshot(
        state=State.HOLDING,
        reference_price_usd=100.0,
        qty=0.3448,  # fractional position from 金額指定買付
    )
    d = evaluate(snap, current_price_usd=105.0)  # TP trigger
    assert d.action == Action.SELL_TP
    assert d.target_qty == 0.3448


# ---- full cycle scenario ----

def test_full_cycle_fractional():
    """Full cycle: ¥10,000 buy → TP sell → dip rebuy at previous sell proceeds."""
    # 1. INIT: budget $68.97, price $200 → buy 0.3448 shares
    snap1 = make_snapshot(
        state=State.INIT, qty=0, cash_reserved_usd=68.97,
        initial_budget_usd=68.97, reference_price_usd=None,
    )
    d1 = evaluate(snap1, 200.0)
    assert d1.action == Action.BUY_INITIAL
    assert d1.target_qty == 0.3448

    # 2. HOLDING: price → $210 (TP 5%), sell all 0.3448
    snap2 = make_snapshot(
        state=State.HOLDING, qty=0.3448, reference_price_usd=200.0,
        cash_reserved_usd=0.0,
    )
    d2 = evaluate(snap2, 210.0)
    assert d2.action == Action.SELL_TP
    assert d2.target_qty == 0.3448

    # 3. WAITING: cash=$72.41 (sell proceeds), price dips to $199.50 (≤210*0.95=199.5)
    snap3 = make_snapshot(
        state=State.WAITING_AFTER_PROFIT, qty=0, reference_price_usd=210.0,
        cash_reserved_usd=72.41,
    )
    d3 = evaluate(snap3, 199.50)
    assert d3.action == Action.BUY_DIP_AFTER_PROFIT
    # floor4(72.41 / 199.50) = floor4(0.36296...) = 0.3629
    assert d3.target_qty == 0.3629
