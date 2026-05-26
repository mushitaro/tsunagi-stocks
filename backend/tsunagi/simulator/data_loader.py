"""Historical kline loader — moomoo `request_history_kline` with cache.

Cache table `kline_cache` is used to avoid quota consumption.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from loguru import logger
from sqlalchemy import select

from tsunagi.db.models import KlineCache
from tsunagi.db.session import session_scope
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


@dataclass
class KlineRow:
    ts: datetime
    open_px: float
    high_px: float
    low_px: float
    close_px: float
    volume: float | None


async def get_intraday_klines(
    code: str, start: date, end: date, ktype: str = "K_5M"
) -> list[KlineRow]:
    """Fetch intraday klines (5m / 15m / 60m). Used for very short windows
    (1D / 1W) where daily bars are too coarse to optimize against.

    Cache key uses `ktype` so 5m / 60m don't collide with daily data.
    """
    cache_key = ktype.lower().replace("k_", "")
    cached = await _load_cached(code, cache_key, start, end)
    if len(cached) >= 20:  # any intraday window with enough samples → use cache
        return cached
    if not sdk_is_available():
        return cached
    fetched = await _fetch_from_moomoo(code, start, end, ktype)
    if not fetched:
        return cached
    await _persist(code, cache_key, fetched)
    merged = {(r.ts.isoformat()): r for r in cached}
    for r in fetched:
        merged[r.ts.isoformat()] = r
    return sorted(merged.values(), key=lambda r: r.ts)


async def get_daily_klines(code: str, start: date, end: date) -> list[KlineRow]:
    """Return daily klines for [start, end]. Cache hit when possible."""
    cached = await _load_cached(code, "1d", start, end)
    expected_days = _expected_business_days(start, end)
    if len(cached) >= expected_days * 0.7:  # ≥70% covered
        return cached

    if not sdk_is_available():
        return cached

    fetched = await _fetch_from_moomoo(code, start, end, "K_DAY")
    if not fetched:
        return cached
    await _persist(code, "1d", fetched)
    merged_map = {r.ts.date(): r for r in cached}
    for r in fetched:
        merged_map[r.ts.date()] = r
    return sorted(merged_map.values(), key=lambda r: r.ts)


async def _load_cached(code: str, ktype: str, start: date, end: date) -> list[KlineRow]:
    try:
        async with session_scope() as ses:
            rows = (
                await ses.execute(
                    select(KlineCache).where(
                        KlineCache.code == code,
                        KlineCache.ktype == ktype,
                        KlineCache.ts >= datetime.combine(start, datetime.min.time()),
                        KlineCache.ts <= datetime.combine(end, datetime.max.time()),
                    )
                )
            ).scalars().all()
            return [
                KlineRow(
                    ts=r.ts, open_px=r.open_px, high_px=r.high_px,
                    low_px=r.low_px, close_px=r.close_px, volume=r.volume,
                )
                for r in rows
            ]
    except Exception:
        return []


async def _persist(code: str, ktype: str, rows: list[KlineRow]) -> None:
    try:
        async with session_scope() as ses:
            for r in rows:
                # naive upsert: rely on unique constraint; if duplicate, skip
                exists = (
                    await ses.execute(
                        select(KlineCache.id).where(
                            KlineCache.code == code,
                            KlineCache.ktype == ktype,
                            KlineCache.ts == r.ts,
                        )
                    )
                ).scalar_one_or_none()
                if exists is None:
                    ses.add(
                        KlineCache(
                            code=code, ktype=ktype, ts=r.ts,
                            open_px=r.open_px, high_px=r.high_px,
                            low_px=r.low_px, close_px=r.close_px, volume=r.volume,
                            fetched_at=datetime.utcnow(),
                        )
                    )
    except Exception as e:
        logger.warning(f"kline cache persist skipped: {e}")


async def _fetch_from_moomoo(
    code: str, start: date, end: date, ktype: str
) -> list[KlineRow]:
    try:
        ctx = get_context_manager().get_quote_ctx()
    except Exception as e:
        logger.warning(f"data_loader: quote ctx unavailable: {e}")
        return []

    out: list[KlineRow] = []
    page_key = None
    ktype_enum = getattr(sdk.KLType, ktype)
    autype_enum = getattr(sdk.AuType, "QFQ", None)
    while True:
        try:
            ret, df, page_key = await asyncio.to_thread(
                ctx.request_history_kline,
                code,
                start.isoformat(),
                end.isoformat(),
                ktype_enum,
                autype_enum,
                None,
                1000,
                page_key,
            )
        except TypeError:
            # API signature variant — try kwargs
            try:
                ret, df, page_key = await asyncio.to_thread(
                    ctx.request_history_kline,
                    code,
                    start=start.isoformat(),
                    end=end.isoformat(),
                    ktype=ktype_enum,
                    max_count=1000,
                    page_req_key=page_key,
                )
            except Exception as e:
                logger.warning(f"request_history_kline failed: {e}")
                return out
        except Exception as e:
            logger.warning(f"request_history_kline failed: {e}")
            return out
        if ret != sdk.RET_OK or df is None or len(df) == 0:
            break
        for i in range(len(df)):
            r = df.iloc[i]
            ts_raw = r.get("time_key") or r.get("time") or r.get("date")
            if isinstance(ts_raw, str):
                # Preserve full datetime for intraday klines.
                # Format: "2026-04-27 09:35:00" or "2026-04-27" (date-only).
                s = ts_raw.strip()
                ts = datetime.fromisoformat(s.replace(" ", "T")) if " " in s else datetime.fromisoformat(s)
            else:
                ts = datetime.fromtimestamp(float(ts_raw))
            out.append(
                KlineRow(
                    ts=ts,
                    open_px=float(r.get("open")),
                    high_px=float(r.get("high")),
                    low_px=float(r.get("low")),
                    close_px=float(r.get("close")),
                    volume=float(r.get("volume") or 0) or None,
                )
            )
        if not page_key:
            break
    return out


def _expected_business_days(start: date, end: date) -> int:
    n = 0
    d = start
    while d <= end:
        if d.weekday() < 5:
            n += 1
        d += timedelta(days=1)
    return max(1, n)
