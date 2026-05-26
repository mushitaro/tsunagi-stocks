"""Live position lookup against moomoo (no caching, no DB).

Used by the order router to:
 1. Acquire ``position_id`` for the ``place_order(..., position_id=...)`` call,
    which is **required for SELL on Japanese securities firms (FUTUJP)**
    per the moomoo API doc:

        position_id|int|ポジションID
        日本の証券会社で決済する際に入力が必要です
        — moomoo-API-Doc-jp-Python.md:10384-10385

 2. Read ``can_sell_qty`` (= ``qty - frozen``) so we never request more than
    what's actually sellable. Sending a stale qty was the immediate cause of
    "Invalid quantity" rejections on US.MRVL SELL 0.4096.

The ``RealPositionCache`` table (synced periodically by ``RealAccountObserver``)
is intentionally NOT used here: SELL must use a fresh value to avoid acting on
data that may be 10–30 s old.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

from loguru import logger

from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import sdk


@dataclass(frozen=True)
class LivePosition:
    code: str
    qty: float
    can_sell_qty: float
    position_id: int | None
    average_cost_usd: float | None


def _safe_float(v: Any) -> float:
    try:
        return float(v) if v is not None else 0.0
    except (TypeError, ValueError):
        return 0.0


def _safe_int(v: Any) -> int | None:
    try:
        return int(v) if v not in (None, "", "N/A") else None
    except (TypeError, ValueError):
        return None


async def fetch_position(
    *,
    code: str,
    trd_env: str,
    acc_id: int,
    security_firm: str | None,
) -> LivePosition | None:
    """Query moomoo for the current position of ``code`` on the given account.

    Returns None if the position doesn't exist (already sold, never owned, etc.)
    or the SDK call fails. The caller should treat None as "do not submit a
    SELL — no inventory".
    """
    ctx = await asyncio.to_thread(
        get_context_manager().get_trade_ctx, trd_env, security_firm
    )
    sdk_env = sdk.TrdEnv.REAL if trd_env == "REAL" else sdk.TrdEnv.SIMULATE
    try:
        ret, data = await asyncio.to_thread(
            ctx.position_list_query,
            code=code,
            trd_env=sdk_env,
            acc_id=acc_id,
        )
    except Exception as e:
        logger.warning(f"position_list_query exception for {code}: {e}")
        return None
    if ret != sdk.RET_OK or data is None or len(data) == 0:
        # "no rows" is the common case for "no position" — log at debug.
        logger.debug(f"position_list_query empty for {code}: ret={ret} data={data!r}")
        return None
    # data is a pandas DataFrame
    try:
        row = data.iloc[0]
    except Exception:
        return None
    # Verbose log so we can diagnose moomoo "Invalid quantity" rejections —
    # see exactly what fields and types came back.
    try:
        cols = list(getattr(data, "columns", []))
        raw = {c: row.get(c) for c in cols}
        logger.info(f"position_list_query[{code}] raw: {raw}")
    except Exception as _e:
        logger.debug(f"position_list_query[{code}] (introspection failed: {_e})")
    pos = LivePosition(
        code=str(row.get("code", code)),
        qty=_safe_float(row.get("qty")),
        can_sell_qty=_safe_float(row.get("can_sell_qty")),
        position_id=_safe_int(row.get("position_id")),
        average_cost_usd=_safe_float(row.get("average_cost"))
        or _safe_float(row.get("cost_price"))
        or None,
    )
    logger.info(
        f"position[{code}]: qty={pos.qty} can_sell={pos.can_sell_qty} "
        f"position_id={pos.position_id} (type={type(pos.position_id).__name__})"
    )
    return pos
