"""Periodic price_snapshots writer (1-min granularity, threshold-skipped)."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime

from loguru import logger
from sqlalchemy import select

from tsunagi.db.models import Portfolio, PriceSnapshot, StockConfig, TradeState
from tsunagi.db.session import session_scope


@dataclass
class _LastWrite:
    ts: datetime
    price: float


class SnapshotWriter:
    """Aggregates incoming ticks and writes 1-min summary rows.

    Skips writes when consecutive prices differ by less than 0.5%.
    """

    THRESHOLD_PCT = 0.5
    PERIOD_SECONDS = 60

    def __init__(self) -> None:
        self._last: dict[int, _LastWrite] = {}  # stock_config_id -> last
        self._lock = asyncio.Lock()
        self._fx_rate: float | None = None

    def set_fx_rate(self, rate: float | None) -> None:
        self._fx_rate = rate

    async def maybe_write(self, code: str, price_usd: float, ts: datetime) -> None:
        async with self._lock:
            cfg_ids = await self._stock_config_ids_for_code(code)
            for cfg_id in cfg_ids:
                last = self._last.get(cfg_id)
                if last is not None:
                    age = (ts - last.ts).total_seconds()
                    pct = abs(price_usd - last.price) / last.price * 100 if last.price else 0
                    if age < self.PERIOD_SECONDS and pct < self.THRESHOLD_PCT:
                        continue
                await self._persist(cfg_id, price_usd, ts)
                self._last[cfg_id] = _LastWrite(ts=ts, price=price_usd)

    @staticmethod
    async def _stock_config_ids_for_code(code: str) -> list[int]:
        async with session_scope() as ses:
            return list(
                (
                    await ses.execute(
                        select(StockConfig.id)
                        .join(Portfolio, Portfolio.id == StockConfig.portfolio_id)
                        .where(StockConfig.code == code, StockConfig.enabled == 1)
                    )
                ).scalars().all()
            )

    async def _persist(self, stock_config_id: int, price_usd: float, ts: datetime) -> None:
        try:
            async with session_scope() as ses:
                ts_state = (
                    await ses.execute(
                        select(TradeState).where(TradeState.stock_config_id == stock_config_id)
                    )
                ).scalar_one_or_none()
                qty = ts_state.qty if ts_state else 0
                cash = ts_state.cash_reserved_usd if ts_state else 0.0
                pos_value = qty * price_usd
                ses.add(
                    PriceSnapshot(
                        stock_config_id=stock_config_id,
                        ts=ts.replace(microsecond=0),
                        market_price_usd=price_usd,
                        position_value_usd=pos_value,
                        cash_reserved_usd=cash,
                        total_principal_usd=pos_value + cash,
                        fx_rate_usd_jpy=self._fx_rate,
                    )
                )
        except Exception as e:
            logger.warning(f"snapshot persist skipped: {e}")
