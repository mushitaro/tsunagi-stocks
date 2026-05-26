from __future__ import annotations

from tsunagi.engine.ledger import FillSummary, apply_fill, weighted_avg_price


def test_apply_fill_buy():
    cash, qty = apply_fill(
        cash_reserved_usd=1000.0,
        current_qty=0,
        fill=FillSummary(side="BUY", qty=10, avg_fill_price_usd=99.5, fees_usd=1.0),
    )
    assert qty == 10
    assert cash == 1000.0 - 995.0 - 1.0


def test_apply_fill_sell_returns_cash():
    cash, qty = apply_fill(
        cash_reserved_usd=0.0,
        current_qty=10,
        fill=FillSummary(side="SELL", qty=10, avg_fill_price_usd=105.0, fees_usd=1.0),
    )
    assert qty == 0
    assert cash == 0.0 + 1050.0 - 1.0


def test_apply_fill_caps_cash_at_zero():
    cash, qty = apply_fill(
        cash_reserved_usd=10.0,
        current_qty=0,
        fill=FillSummary(side="BUY", qty=1, avg_fill_price_usd=100.0),
    )
    assert qty == 1
    assert cash == 0.0  # was negative, clamped


def test_weighted_avg_buy_first():
    avg = weighted_avg_price(None, 0, FillSummary("BUY", 10, 100.0))
    assert avg == 100.0


def test_weighted_avg_buy_second_partial():
    avg = weighted_avg_price(100.0, 10, FillSummary("BUY", 10, 110.0))
    assert avg == 105.0
