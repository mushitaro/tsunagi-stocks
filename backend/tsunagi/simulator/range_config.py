"""Shared range → (kline-type, days) configuration and loader.

Used by both the recommender / optimizer (`recommender.py`) and the simulation
runner (`runner.py`) so that all three flows — simulation, optimization,
recommendation — operate on **identical kline granularity** for a given range.

Per-range grid bounds (tp/sl/db) live alongside the kline config because the
optimizer needs them; the runner only consumes `days` and `ktype`.
"""
from __future__ import annotations

from datetime import date, timedelta

from tsunagi.simulator.data_loader import (
    KlineRow,
    get_daily_klines,
    get_intraday_klines,
)


# Per-range configuration shared with the /recommend/params endpoint.
#  - 1D (5min bars): typical bar move 0.1%-1%   → grid 0.1-2% TP, 0.3-3% SL
#  - 1W (60min bars): typical bar move 0.5%-2%  → grid 0.5-5% TP, 1-7% SL
#  - 1M (daily bars): typical move 1%-3%        → grid 1-10% TP, 3-15% SL
#  - 3M (daily bars): same daily, longer window → grid 1-15% TP, 3-20% SL
RANGE_CONFIG: dict[str, dict] = {
    "1D": {
        "days": 4, "ktype": "K_5M",
        "tp": (0.1, 2.0), "sl": (0.3, 3.0), "db": (0.1, 2.0),
        "default_step": 0.1,
        "recommend_step": 0.2,  # coarser for the per-stock recommend pass
    },
    "1W": {
        "days": 9, "ktype": "K_60M",
        "tp": (0.5, 5.0), "sl": (1.0, 7.0), "db": (0.5, 5.0),
        "default_step": 0.25,
        "recommend_step": 0.5,
    },
    "1M": {
        "days": 32, "ktype": "K_DAY",
        "tp": (1.0, 10.0), "sl": (3.0, 15.0), "db": (1.0, 10.0),
        "default_step": 0.5,
        "recommend_step": 1.0,
    },
    "3M": {
        "days": 92, "ktype": "K_DAY",
        "tp": (1.0, 15.0), "sl": (3.0, 20.0), "db": (1.0, 15.0),
        "default_step": 0.5,
        "recommend_step": 1.0,
    },
}


def range_days(range_label: str) -> int:
    return RANGE_CONFIG[range_label]["days"]


def range_ktype(range_label: str) -> str:
    return RANGE_CONFIG[range_label]["ktype"]


async def load_klines_for_range(code: str, range_label: str) -> list[KlineRow]:
    cfg = RANGE_CONFIG[range_label]
    end_d = date.today()
    start_d = end_d - timedelta(days=cfg["days"])
    if cfg["ktype"] == "K_DAY":
        return await get_daily_klines(code, start_d, end_d)
    return await get_intraday_klines(code, start_d, end_d, ktype=cfg["ktype"])
