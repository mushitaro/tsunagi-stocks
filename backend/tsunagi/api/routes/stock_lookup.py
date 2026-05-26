"""Stock symbol lookup with EN / 日本語 / Ticker matching.

Static seed table (popular US stocks) is searched first for instant suggestions.
For unknown queries the moomoo `get_stock_basicinfo(market=US)` cache is used.

The seed data lives in `popular_stocks.json` (UTF-8) so we don't depend on
the host's default text encoding for source files (Windows defaults to cp932,
which mangles Japanese string literals embedded in `.py`).
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path

from fastapi import APIRouter
from loguru import logger

from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


router = APIRouter(prefix="/stocks", tags=["stocks"])


@dataclass(frozen=True)
class StockHint:
    code: str
    symbol: str
    name_en: str
    name_ja: str


def _load_popular() -> list[StockHint]:
    here = Path(__file__).resolve().parent
    path = here / "popular_stocks.json"
    with open(path, encoding="utf-8") as f:
        rows = json.load(f)
    return [StockHint(**r) for r in rows]


POPULAR: list[StockHint] = _load_popular()


_basic_info_cache: list[StockHint] | None = None


async def _moomoo_basicinfo() -> list[StockHint]:
    """Fetch + cache the full US tickers list from moomoo (one-shot)."""
    global _basic_info_cache
    if _basic_info_cache is not None:
        return _basic_info_cache
    if not sdk_is_available():
        _basic_info_cache = []
        return _basic_info_cache
    try:
        ctx = get_context_manager().get_quote_ctx()
        ret, df = await asyncio.to_thread(
            ctx.get_stock_basicinfo,
            sdk.Market.US,
            sdk.SecurityType.STOCK,
            None,
        )
    except Exception as e:
        logger.debug(f"basicinfo fetch failed: {e}")
        _basic_info_cache = []
        return _basic_info_cache
    if ret != sdk.RET_OK or df is None:
        _basic_info_cache = []
        return _basic_info_cache
    out: list[StockHint] = []
    for i in range(len(df)):
        r = df.iloc[i]
        code = str(r.get("code") or "")
        if not code.startswith("US."):
            continue
        symbol = code.split(".", 1)[1]
        name = str(r.get("name") or symbol)
        out.append(StockHint(code=code, symbol=symbol, name_en=name, name_ja=""))
    logger.info(f"Loaded {len(out)} US tickers from moomoo basicinfo")
    _basic_info_cache = out
    return out


def _matches(hint: StockHint, q: str) -> bool:
    ql = q.lower().strip()
    if not ql:
        return False
    if hint.symbol.lower().startswith(ql):
        return True
    if hint.code.lower().startswith(ql):
        return True
    if ql in hint.name_en.lower():
        return True
    if hint.name_ja and q.strip() in hint.name_ja:
        return True
    return False


@router.get("/lookup")
async def lookup(q: str = "", limit: int = 20) -> dict:
    """Search popular hints first, then fall back to moomoo's full ticker list."""
    if not q.strip():
        return {"results": [h.__dict__ for h in POPULAR[:limit]]}
    matches: list[StockHint] = [h for h in POPULAR if _matches(h, q)]
    if len(matches) < limit:
        seen = {h.code for h in matches}
        for h in await _moomoo_basicinfo():
            if h.code in seen:
                continue
            if _matches(h, q):
                matches.append(h)
                if len(matches) >= limit * 2:
                    break
    return {"results": [h.__dict__ for h in matches[:limit]]}
