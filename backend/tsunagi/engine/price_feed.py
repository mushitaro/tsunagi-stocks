"""1-second price tick via `get_market_snapshot` polling.

Distributes prices to:
  - state machine (only for SIMULATE auto-trade portfolios)
  - WS pub/sub (UI display) — for ALL active codes
"""
from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import datetime
from typing import Awaitable

from loguru import logger
from sqlalchemy import select

from tsunagi.config import get_settings
from tsunagi.db.models import Portfolio, RealPositionCache, StockConfig
from tsunagi.db.session import session_scope
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


PriceCallback = Callable[[str, float, datetime], Awaitable[None]]


class PriceFeed:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False
        self._tick_subscribers: list[PriceCallback] = []
        self._dev_inject: dict[str, float] = {}

    def subscribe(self, cb: PriceCallback) -> None:
        self._tick_subscribers.append(cb)

    def unsubscribe(self, cb: PriceCallback) -> None:
        try:
            self._tick_subscribers.remove(cb)
        except ValueError:
            pass

    def start(self) -> None:
        if self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._loop(), name="price-feed")
            logger.info(f"PriceFeed started (interval={get_settings().price_tick_interval_seconds}s)")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def inject_price(self, code: str, price: float) -> None:
        """Dev-only: override the next tick price for a code."""
        self._dev_inject[code] = price

    async def _loop(self) -> None:
        interval = get_settings().price_tick_interval_seconds
        tick_count = 0
        while self._running:
            try:
                await self._tick_once()
                tick_count += 1
                if tick_count % 60 == 1:  # log first tick + every 60s
                    logger.info(f"PriceFeed tick #{tick_count}")
            except Exception as e:
                logger.warning(f"price feed tick error: {e}")
            await asyncio.sleep(interval)

    async def _active_codes(self) -> list[str]:
        codes: set[str] = set()
        async with session_scope() as ses:
            cfg_codes = (
                await ses.execute(
                    select(StockConfig.code)
                    .join(Portfolio, Portfolio.id == StockConfig.portfolio_id)
                    .where(StockConfig.enabled == 1, Portfolio.enabled == 1)
                )
            ).scalars().all()
            real_codes = (
                await ses.execute(
                    select(RealPositionCache.code).where(RealPositionCache.qty > 0)
                )
            ).scalars().all()
        codes.update(cfg_codes)
        codes.update(real_codes)
        return sorted(codes)

    async def _tick_once(self) -> None:
        codes = await self._active_codes()
        if not codes:
            return
        ts = datetime.utcnow()
        # dev inject override
        injected_codes = list(self._dev_inject.keys())
        for code in injected_codes:
            price = self._dev_inject.pop(code)
            await self._dispatch(code, float(price), ts)
        remaining = [c for c in codes if c not in injected_codes]
        if not remaining or not sdk_is_available():
            return
        try:
            ctx = await asyncio.to_thread(get_context_manager().get_quote_ctx)
        except Exception as e:
            logger.debug(f"price feed: quote ctx unavailable: {e}")
            return
        try:
            ret, df = await asyncio.to_thread(ctx.get_market_snapshot, remaining)
        except Exception as e:
            logger.debug(f"snapshot call failed: {e}")
            return
        if ret != sdk.RET_OK or df is None or len(df) == 0:
            return
        for i in range(len(df)):
            r = df.iloc[i]
            code = str(r.get("code"))
            for f in ("last_price", "nominal_price", "cur_price"):
                v = r.get(f)
                try:
                    if v is not None and float(v) > 0:
                        await self._dispatch(code, float(v), ts)
                        break
                except (TypeError, ValueError):
                    continue

    async def _dispatch(self, code: str, price: float, ts: datetime) -> None:
        for cb in list(self._tick_subscribers):
            try:
                await cb(code, price, ts)
            except Exception as e:
                logger.warning(f"price subscriber failed: {e}")
