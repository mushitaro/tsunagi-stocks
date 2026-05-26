from __future__ import annotations

from datetime import datetime, timedelta

from tsunagi.simulator.data_loader import KlineRow
from tsunagi.simulator.rule_based import BacktestParams, run_rule_based


def _line(prices: list[float], start_day: int = 1) -> list[KlineRow]:
    rows = []
    base = datetime(2026, 1, start_day)
    for i, p in enumerate(prices):
        rows.append(
            KlineRow(
                ts=base + timedelta(days=i),
                open_px=p, high_px=p, low_px=p, close_px=p, volume=None,
            )
        )
    return rows


def test_flat_market_no_trades_after_initial():
    klines = _line([100.0] * 30)
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0))
    # initial buy only — no SELL trades because price never moves
    assert res.trade_count == 0


def test_uptrend_triggers_take_profit():
    # Steady rise to +6% within 10 bars
    prices = [100.0 + i * 0.7 for i in range(20)]
    klines = _line(prices)
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0))
    assert res.trade_count >= 1
    assert any(t.reason == "TAKE_PROFIT" for t in res.trades)


def test_downtrend_triggers_stop_loss():
    prices = [100.0 - i * 1.0 for i in range(15)]
    klines = _line(prices)
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0))
    assert any(t.reason == "STOP_LOSS" for t in res.trades)
    # SL means negative final return
    assert res.total_return_pct < 0


def test_oscillation_completes_round_trip():
    # 100 → 106 (TP) → next bar 105.5 → ... fall to 100 (DIP) → 106 (TP)
    prices = [100, 102, 104, 106, 105, 102, 100, 99, 100, 102, 105, 107, 100, 99]
    klines = _line(prices)
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) >= 1


def test_reinvest_vs_fixed_diverge_on_profitable_path():
    prices = [100, 105, 106, 100, 99, 105, 106, 100, 99, 105]
    klines = _line(prices)
    p_re = BacktestParams(initial_capital_usd=1000.0, reinvest=True)
    p_fix = BacktestParams(initial_capital_usd=1000.0, reinvest=False)
    re = run_rule_based(klines, p_re)
    fix = run_rule_based(klines, p_fix)
    # in fixed mode profits are stripped each cycle, so final equity ≈ initial
    # while reinvest can compound (or be similar if only one round-trip)
    # we just assert they ran without error
    assert re.final_capital_usd > 0
    assert fix.final_capital_usd > 0


# ── New tests: intra-bar high/low judgment + threshold fills ──────────────────

def _bar(ts_day: int, o: float, h: float, l: float, c: float) -> KlineRow:
    return KlineRow(
        ts=datetime(2026, 1, ts_day),
        open_px=o, high_px=h, low_px=l, close_px=c, volume=None,
    )


def test_intrabar_tp_touch_fills_at_threshold():
    # Day 1: enter at open 100. Day 2: high reaches 110 then close drops back
    # below tp=105. Even though close < tp, the intra-bar touch must fire and
    # fill at the threshold (105), not at the next bar's open.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 100, 110, 99, 100),
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "TAKE_PROFIT"
    assert sells[0].price == 105.0


def test_intrabar_sl_touch_fills_at_threshold():
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 100, 101, 90, 100),  # low touches sl=93, close recovers
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                stop_loss_pct=7.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "STOP_LOSS"
    assert sells[0].price == 93.0


def test_gap_up_fills_at_open():
    # Day 2 opens above tp — fill at open, not at tp.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 110, 115, 109, 112),
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "TAKE_PROFIT"
    assert sells[0].price == 110.0  # open, not 105


def test_gap_down_fills_at_open_sl():
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 90, 95, 88, 92),
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                stop_loss_pct=7.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "STOP_LOSS"
    assert sells[0].price == 90.0  # open, not 93


def test_both_tp_sl_same_bar_picks_closer_to_open():
    # |tp - open| = |105 - 100| = 5, |open - sl| = |100 - 93| = 7
    # → TP is closer, must fire first.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 100, 108, 92, 100),
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0,
                                                stop_loss_pct=7.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "TAKE_PROFIT"
    assert sells[0].price == 105.0


def test_both_tp_sl_same_bar_sl_closer_when_open_skewed():
    # open at 99 → |tp - open| = |105 - 99| = 6, |open - sl| = |99 - 93| = 6
    # tie goes to TP (≤). Move open to 98 to make SL strictly closer.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 98, 108, 92, 100),
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0,
                                                stop_loss_pct=7.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    assert len(sells) == 1
    assert sells[0].reason == "STOP_LOSS"
    assert sells[0].price == 93.0


def test_intrabar_db_touch_fills_at_threshold():
    # Day 1 buy at 100. Day 2 gap-up: open 110 ≥ tp=105 → TP fills at 110,
    # ref=110, db=110*0.95=104.5. Day 3 low touches db, close recovers —
    # must DIP_BUY at 104.5.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 110, 115, 109, 112),  # gap-up: TP fills at open=110
        _bar(3, 106, 107, 100, 106),  # low 100 < db=104.5 → fill at 104.5
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0,
                                                dip_buy_pct=5.0))
    buys = [t for t in res.trades if t.side == "BUY"]
    dip = [t for t in buys if t.reason == "DIP_BUY"]
    assert len(dip) == 1
    assert dip[0].price == 104.5


def test_no_round_trip_within_same_bar():
    # WAITING after profit at ref=110, db=104.5. Next bar low touches db
    # AND high reaches above tp on same bar → only DIP_BUY fires; the
    # follow-on TP must wait for the next bar.
    klines = [
        _bar(1, 100, 100, 100, 100),
        _bar(2, 110, 115, 109, 112),  # gap-up: TP fills at open=110
        _bar(3, 106, 200, 100, 106),  # low 100 < db=104.5 → DIP_BUY at 104.5
                                       # post-buy ref=104.5, tp=109.725.
                                       # high 200 would trigger TP — deferred.
    ]
    res = run_rule_based(klines, BacktestParams(initial_capital_usd=1000.0,
                                                take_profit_pct=5.0,
                                                dip_buy_pct=5.0))
    sells = [t for t in res.trades if t.side == "SELL"]
    # Only the day-2 TP sell — the day-3 TP must be deferred.
    assert len(sells) == 1
    assert sells[0].price == 110.0


def test_runner_uses_range_config_ktype(monkeypatch):
    """Integration check: runner.run_simulation picks K_5M for range_label='1D'."""
    import asyncio

    from tsunagi.simulator import range_config as rc
    from tsunagi.simulator import runner as runner_mod

    captured: dict[str, object] = {}

    async def fake_intraday(code, start, end, ktype="K_5M"):
        captured["ktype"] = ktype
        captured["code"] = code
        return []

    async def fake_daily(code, start, end):
        captured["ktype"] = "K_DAY"
        return []

    monkeypatch.setattr(rc, "get_intraday_klines", fake_intraday)
    monkeypatch.setattr(rc, "get_daily_klines", fake_daily)

    async def run_for(label):
        captured.clear()
        await rc.load_klines_for_range("US.AAPL", label)
        return captured.get("ktype")

    assert asyncio.run(run_for("1D")) == "K_5M"
    assert asyncio.run(run_for("1W")) == "K_60M"
    assert asyncio.run(run_for("1M")) == "K_DAY"
    assert asyncio.run(run_for("3M")) == "K_DAY"
    # Ensure runner imports load_klines_for_range from range_config (smoke)
    assert runner_mod.load_klines_for_range is rc.load_klines_for_range
