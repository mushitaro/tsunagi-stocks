"""FX rate service — moomoo Market.FX primary, exchangerate.host fallback.

Caches into `fx_rates` table. Exposes async methods for current rate and
historical daily rates.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from loguru import logger
from sqlalchemy import select

from tsunagi.config import get_settings
from tsunagi.db.models import FxRate
from tsunagi.db.session import session_scope
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


@dataclass(frozen=True)
class FxQuote:
    rate: float
    ts: datetime
    source: str


CANDIDATE_FX_CODES = ["FX.USDJPY", "FX.USD/JPY", "USD.JPY", "USDJPY"]


class FXRateService:
    def __init__(self) -> None:
        self._settings = get_settings()
        self._lock = asyncio.Lock()
        self._cached: FxQuote | None = None
        self._discovered_moomoo_code: str | None = None
        self._moomoo_unavailable: bool = False

    async def get_current_rate(self) -> FxQuote:
        async with self._lock:
            if self._cached is not None:
                age = (datetime.utcnow() - self._cached.ts).total_seconds()
                if age < self._settings.fx_refresh_seconds:
                    return self._cached

            quote = await self._fetch_from_moomoo()
            if quote is None:
                quote = await self._fetch_from_external()
            if quote is None:
                quote = await self._load_last_cached()
            if quote is None:
                raise RuntimeError("Unable to fetch USD/JPY FX rate from any source")

            self._cached = quote
            await self._persist(quote, kline_type="TICK")
            return quote

    async def get_historical_daily(
        self, start_date: date, end_date: date
    ) -> dict[date, float]:
        """Return a dict of date -> USD/JPY rate (forward-fill missing days)."""
        cached_map = await self._load_cached_daily(start_date, end_date)
        missing = [
            d
            for d in _daterange(start_date, end_date)
            if d not in cached_map and d.weekday() < 5
        ]
        if missing:
            fetched = await self._fetch_external_timeseries(start_date, end_date)
            for d, rate in fetched.items():
                cached_map[d] = rate
                await self._persist(
                    FxQuote(
                        rate=rate,
                        ts=datetime.combine(d, datetime.min.time()),
                        source="EXCHANGERATE_HOST",
                    ),
                    kline_type="1D",
                )
        return _forward_fill(cached_map, start_date, end_date)

    async def _fetch_from_moomoo(self) -> FxQuote | None:
        if self._moomoo_unavailable or not sdk_is_available():
            return None
        try:
            ctx = get_context_manager().get_quote_ctx()
        except Exception as e:
            logger.debug(f"FX moomoo: quote ctx unavailable: {e}")
            return None
        codes = (
            [self._discovered_moomoo_code]
            if self._discovered_moomoo_code
            else CANDIDATE_FX_CODES
        )
        for code in codes:
            try:
                ret, df = await asyncio.to_thread(ctx.get_market_snapshot, [code])
                if ret == sdk.RET_OK and df is not None and len(df) > 0:
                    row = df.iloc[0] if hasattr(df, "iloc") else df[0]
                    price_field = None
                    for f in (
                        "last_price",
                        "nominal_price",
                        "cur_price",
                    ):
                        v = row.get(f) if hasattr(row, "get") else getattr(row, f, None)
                        if v is not None and float(v) > 0:
                            price_field = float(v)
                            break
                    if price_field:
                        self._discovered_moomoo_code = code
                        return FxQuote(
                            rate=price_field,
                            ts=datetime.utcnow(),
                            source="MOOMOO_FX",
                        )
            except Exception as e:
                logger.debug(f"FX moomoo {code} probe failed: {e}")
                continue
        self._moomoo_unavailable = True
        logger.info("FX: moomoo Market.FX not available; using external API")
        return None

    async def _fetch_from_external(self) -> FxQuote | None:
        """Fetch USD/JPY from frankfurter.app (free, no API key)."""
        url = f"{self._settings.fx_fallback_url}/latest"
        try:
            async with httpx.AsyncClient(timeout=5.0, follow_redirects=True) as client:
                resp = await client.get(url, params={"from": "USD", "to": "JPY"})
                resp.raise_for_status()
                payload = resp.json()
                jpy = (payload.get("rates") or {}).get("JPY")
                if jpy is None:
                    return None
                rate = float(jpy)
                if rate <= 0:
                    return None
                return FxQuote(
                    rate=rate, ts=datetime.utcnow(), source="FRANKFURTER"
                )
        except Exception as e:
            logger.warning(f"FX external fetch failed: {e}")
            return None

    async def _fetch_external_timeseries(
        self, start_date: date, end_date: date
    ) -> dict[date, float]:
        """frankfurter.app range endpoint: /YYYY-MM-DD..YYYY-MM-DD?from=USD&to=JPY"""
        url = f"{self._settings.fx_fallback_url}/{start_date.isoformat()}..{end_date.isoformat()}"
        try:
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(url, params={"from": "USD", "to": "JPY"})
                resp.raise_for_status()
                payload = resp.json()
                rates: dict[date, float] = {}
                for k, v in (payload.get("rates") or {}).items():
                    try:
                        d = date.fromisoformat(k)
                        jpy = (v or {}).get("JPY")
                        if jpy is None:
                            continue
                        rate = float(jpy)
                        if rate > 0:
                            rates[d] = rate
                    except Exception:
                        continue
                return rates
        except Exception as e:
            logger.warning(f"FX timeseries fetch failed: {e}")
            return {}

    async def _persist(self, quote: FxQuote, *, kline_type: str) -> None:
        try:
            async with session_scope() as ses:
                ses.add(
                    FxRate(
                        pair="USD/JPY",
                        ts=quote.ts.replace(microsecond=0),
                        rate=quote.rate,
                        source=quote.source,
                        kline_type=kline_type,
                    )
                )
        except Exception as e:
            logger.debug(f"FX persist skipped: {e}")

    async def _load_last_cached(self) -> FxQuote | None:
        try:
            async with session_scope() as ses:
                row = (
                    await ses.execute(
                        select(FxRate)
                        .where(FxRate.pair == "USD/JPY")
                        .order_by(FxRate.ts.desc())
                        .limit(1)
                    )
                ).scalar_one_or_none()
                if row is None:
                    return None
                return FxQuote(rate=row.rate, ts=row.ts, source="CACHED")
        except Exception:
            return None

    async def _load_cached_daily(
        self, start_date: date, end_date: date
    ) -> dict[date, float]:
        try:
            async with session_scope() as ses:
                rows = (
                    await ses.execute(
                        select(FxRate).where(
                            FxRate.pair == "USD/JPY",
                            FxRate.kline_type == "1D",
                            FxRate.ts >= datetime.combine(start_date, datetime.min.time()),
                            FxRate.ts <= datetime.combine(end_date, datetime.max.time()),
                        )
                    )
                ).scalars().all()
                return {r.ts.date(): r.rate for r in rows}
        except Exception:
            return {}


def _daterange(start_date: date, end_date: date):
    current = start_date
    while current <= end_date:
        yield current
        current += timedelta(days=1)


def _forward_fill(
    cached: dict[date, float], start_date: date, end_date: date
) -> dict[date, float]:
    out: dict[date, float] = {}
    last: float | None = None
    sorted_dates = sorted(cached.keys())
    for d in _daterange(start_date, end_date):
        while sorted_dates and sorted_dates[0] <= d:
            last = cached[sorted_dates.pop(0)]
        if last is not None:
            out[d] = last
    return out


_singleton: FXRateService | None = None


def get_fx_service() -> FXRateService:
    global _singleton
    if _singleton is None:
        _singleton = FXRateService()
    return _singleton
