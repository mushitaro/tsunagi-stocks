"""Market clock utilities — relies on moomoo `get_global_state` when available."""
from __future__ import annotations

from dataclasses import dataclass

from loguru import logger

from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import sdk
from tsunagi.utils.time import is_us_rth


@dataclass(frozen=True)
class MarketState:
    us_state: str  # 'OPEN' / 'PRE' / 'CLOSED' / 'AFTER' / 'UNKNOWN'
    is_rth: bool


def _normalize_us_state(raw: object) -> str:
    name = getattr(raw, "name", None) or str(raw)
    name = name.upper()
    if name in {"MORNING", "AFTERNOON"}:
        return "OPEN"
    if "PRE" in name:
        return "PRE"
    if "AFTER" in name:
        return "AFTER"
    if name in {"CLOSED", "REST", "WAITING_OPEN"}:
        return "CLOSED"
    return "UNKNOWN"


def get_market_state() -> MarketState:
    """Best-effort US market state.

    Tries moomoo `get_global_state`; falls back to local clock RTH check.
    """
    try:
        ctx = get_context_manager().get_quote_ctx()
        ret, data = ctx.get_global_state()
        if ret == 0 or (hasattr(sdk, "RET_OK") and ret == sdk.RET_OK):
            us_raw = data.get("market_us") if isinstance(data, dict) else None
            us_state = _normalize_us_state(us_raw)
            return MarketState(us_state=us_state, is_rth=us_state == "OPEN")
        logger.warning(f"get_global_state failed: {data}")
    except Exception as e:
        logger.debug(f"get_market_state fallback to local clock: {e}")
    rth = is_us_rth()
    return MarketState(us_state="OPEN" if rth else "CLOSED", is_rth=rth)
