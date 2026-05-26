"""Demo-side Reconciler — synchronizes DB trade_state with moomoo positions.

Run on engine startup and when a new stock_config is added.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass

from loguru import logger
from sqlalchemy import select

from tsunagi.db.models import (
    OrderRecord,
    Portfolio,
    StockConfig,
    TradeState,
)
from tsunagi.db.session import session_scope
from tsunagi.engine.state_machine import State
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


@dataclass
class PositionRow:
    code: str
    qty: float  # fractional supported (moomoo Japan / fractional US)
    average_cost_usd: float


async def fetch_position(
    trd_env: str, acc_id: str, code: str, security_firm: str | None = None
) -> PositionRow | None:
    """Query moomoo for a position (SIMULATE or REAL). Returns None if no holding."""
    if not sdk_is_available():
        return None
    try:
        ctx = await asyncio.to_thread(get_context_manager().get_trade_ctx, trd_env, security_firm)
        sdk_env = sdk.TrdEnv.REAL if trd_env == "REAL" else sdk.TrdEnv.SIMULATE
        ret, df = await asyncio.to_thread(
            ctx.position_list_query,
            code=code,
            trd_env=sdk_env,
            acc_id=int(acc_id) if acc_id.isdigit() else 0,
            refresh_cache=True,  # required for STOCK_AND_OPTION demo
        )
    except Exception as e:
        logger.warning(f"position_list_query failed for {code}: {e}")
        return None
    if ret != sdk.RET_OK or df is None or len(df) == 0:
        return None
    row = df.iloc[0]
    qty = float(row.get("qty") or 0)  # fractional support
    if qty <= 0:
        return None
    avg = float(row.get("average_cost") or 0)  # FIELD_MAPPING: average_cost (not cost_price)
    return PositionRow(code=code, qty=qty, average_cost_usd=avg)


# backwards compat alias
async def fetch_demo_position(acc_id: str, code: str) -> PositionRow | None:
    return await fetch_position("SIMULATE", acc_id, code)


async def reconcile_stock(stock_config_id: int) -> None:
    """Reconcile a single stock_config's trade_state with moomoo position
    (works for both SIMULATE and REAL env)."""
    async with session_scope() as ses:
        cfg = (
            await ses.execute(
                select(StockConfig).where(StockConfig.id == stock_config_id)
            )
        ).scalar_one_or_none()
        if cfg is None:
            return
        portfolio = (
            await ses.execute(select(Portfolio).where(Portfolio.id == cfg.portfolio_id))
        ).scalar_one()

        ts = (
            await ses.execute(
                select(TradeState).where(TradeState.stock_config_id == cfg.id)
            )
        ).scalar_one_or_none()
        if ts is None:
            ts = TradeState(stock_config_id=cfg.id, state="INIT")
            ses.add(ts)
            await ses.flush()

        pos = await fetch_position(
            portfolio.trd_env, portfolio.acc_id, cfg.code, portfolio.security_firm
        )
        # B13: Preserve user-set safety states (ERROR / DISABLED) across
        # reconciliation. The reconciler's job is to mirror moomoo's view of
        # the position, NOT to override deliberate halts. We still update
        # qty/cash/ref so the UI reflects reality, but state stays put so
        # the orchestrator continues to ignore this stock until a human
        # explicitly resets it via the per-stock ON toggle.
        is_safety_halted = ts.state in (State.ERROR.value, State.DISABLED.value)
        if pos is not None:
            ts.qty = pos.qty
            ts.reference_price_usd = pos.average_cost_usd
            spent = pos.qty * pos.average_cost_usd
            ts.cash_reserved_usd = max(0.0, cfg.initial_budget_usd - spent)
            if not is_safety_halted:
                ts.state = State.HOLDING.value
        else:
            # 新規追加 or 売却済 → INIT のまま（state machine が次の tick で初期買付を発火）
            if not is_safety_halted and ts.state in ("HOLDING", "INIT"):
                ts.state = State.INIT.value
                ts.qty = 0
                ts.reference_price_usd = None
                ts.cash_reserved_usd = cfg.initial_budget_usd
        # B8: Mark any prior FAILED orders for this stock as STALE so they
        # neither pollute UI history nor (more importantly) trip the
        # consecutive-failure freeze in the orchestrator after reconciliation.
        from sqlalchemy import update as _sql_update

        await ses.execute(
            _sql_update(OrderRecord)
            .where(
                OrderRecord.stock_config_id == cfg.id,
                OrderRecord.status == "FAILED",
            )
            .values(status="STALE")
        )

        logger.info(
            f"reconciled {cfg.code}: state={ts.state} qty={ts.qty} "
            f"ref={ts.reference_price_usd} cash={ts.cash_reserved_usd:.2f}"
        )


async def reconcile_all() -> None:
    async with session_scope() as ses:
        rows = (
            await ses.execute(
                select(StockConfig.id)
                .join(Portfolio, Portfolio.id == StockConfig.portfolio_id)
                .where(
                    StockConfig.enabled == 1,
                    Portfolio.enabled == 1,
                )
            )
        ).scalars().all()
    for sid in rows:
        try:
            await reconcile_stock(sid)
        except Exception as e:
            logger.warning(f"reconcile_stock({sid}) failed: {e}")
