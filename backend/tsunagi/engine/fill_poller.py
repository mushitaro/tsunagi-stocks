"""Order fill polling fallback.

moomoo demo accounts (STOCK_AND_OPTION) are documented to be unreliable for
push notifications. This module polls `order_list_query` every N seconds and
syncs our `orders` + `trade_states` tables when orders complete.

Lifecycle: started by Orchestrator alongside other tasks; runs until stop().
"""
from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from loguru import logger
from sqlalchemy import select, update

from tsunagi.config import get_settings
from tsunagi.db.models import (
    Execution,
    OrderRecord,
    Portfolio,
    StockConfig,
    TradeState,
)
from tsunagi.db.session import session_scope
from tsunagi.engine.ledger import FillSummary, apply_fill, weighted_avg_price
from tsunagi.engine.state_machine import Action, State, next_state_after_fill
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


# moomoo OrderStatus enum names that mean "fully filled"
FILLED_ALL = {"FILLED_ALL", "FILLED_PART"}  # FILLED_PART handled below — partial fills aggregate
TERMINAL_BAD = {
    "CANCELLED_ALL",
    "CANCELLED_PART",
    "FAILED",
    "DISABLED",
    "DELETED",
}


class FillPoller:
    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False

    def start(self) -> None:
        if self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._loop(), name="fill-poller")
            interval = get_settings().order_poll_interval_seconds
            logger.info(f"FillPoller started (interval={interval}s)")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def _loop(self) -> None:
        interval = get_settings().order_poll_interval_seconds
        while self._running:
            try:
                await self._tick()
            except Exception as e:
                logger.warning(f"fill poller tick error: {e}")
            await asyncio.sleep(interval)

    async def _tick(self) -> None:
        if not sdk_is_available():
            return
        async with session_scope() as ses:
            rows = (
                await ses.execute(
                    select(OrderRecord, Portfolio)
                    .join(StockConfig, StockConfig.id == OrderRecord.stock_config_id)
                    .join(Portfolio, Portfolio.id == StockConfig.portfolio_id)
                    .where(OrderRecord.status.in_(["SUBMITTING", "SUBMITTED", "PARTIAL"]))
                )
            ).all()
        if not rows:
            return

        for order, portfolio in rows:
            # B7: poll BOTH SIMULATE and REAL. Real-side orders are now
            # produced by this app (per-stock auto-trade gate replaced the
            # old portfolio-level gate), and even when moomoo's fill push is
            # available, polling acts as a backstop for missed pushes.
            try:
                await self._sync_order(order, portfolio)
            except Exception as e:
                logger.warning(f"fill poller: order {order.id} sync failed: {e}")

    async def _sync_order(self, order: OrderRecord, portfolio: Portfolio) -> None:
        if not order.moomoo_order_id:
            return  # not yet submitted to moomoo
        try:
            ctx = await asyncio.to_thread(
                get_context_manager().get_trade_ctx,
                portfolio.trd_env,
                portfolio.security_firm,
            )
        except Exception as e:
            logger.debug(f"trade ctx unavailable: {e}")
            return

        try:
            acc_id_int = int(portfolio.acc_id)
        except (TypeError, ValueError):
            logger.warning(
                f"fill poller: portfolio {portfolio.id} has invalid acc_id "
                f"{portfolio.acc_id!r}; skipping"
            )
            return
        sdk_env = sdk.TrdEnv.REAL if portfolio.trd_env == "REAL" else sdk.TrdEnv.SIMULATE
        try:
            ret, df = await asyncio.to_thread(
                ctx.order_list_query,
                order_id=str(order.moomoo_order_id),
                trd_env=sdk_env,
                acc_id=acc_id_int,
                refresh_cache=True,
            )
        except Exception as e:
            logger.debug(f"order_list_query failed: {e}")
            return

        if ret != sdk.RET_OK or df is None or len(df) == 0:
            return

        r = df.iloc[0]
        moomoo_status = str(r.get("order_status") or "").upper()
        dealt_qty = float(r.get("dealt_qty") or 0)
        dealt_avg = float(r.get("dealt_avg_price") or 0)

        if moomoo_status in FILLED_ALL and dealt_qty > 0 and dealt_avg > 0:
            await self._apply_fill(order, dealt_qty=dealt_qty, dealt_avg=dealt_avg)
        elif moomoo_status in TERMINAL_BAD:
            await self._mark_terminal(order, moomoo_status, str(r.get("last_err_msg") or ""))

    async def _apply_fill(
        self, order: OrderRecord, dealt_qty: float, dealt_avg: float
    ) -> None:
        async with session_scope() as ses:
            # idempotency: if we already recorded a matching execution for this
            # order, skip
            existing_exec = (
                await ses.execute(
                    select(Execution).where(Execution.order_id == order.id)
                )
            ).scalars().first()
            if existing_exec is not None:
                return

            cfg = (
                await ses.execute(
                    select(StockConfig).where(StockConfig.id == order.stock_config_id)
                )
            ).scalar_one()
            ts = (
                await ses.execute(
                    select(TradeState).where(
                        TradeState.stock_config_id == order.stock_config_id
                    )
                )
            ).scalar_one_or_none()
            if ts is None:
                logger.warning(f"trade_state missing for order {order.id}")
                return

            fill = FillSummary(
                side=order.side,
                qty=dealt_qty,
                avg_fill_price_usd=dealt_avg,
                fees_usd=0.0,  # moomoo demo has no fees
            )
            new_cash, new_qty = apply_fill(ts.cash_reserved_usd, ts.qty, fill)

            # Update reference_price based on side
            if order.side == "BUY":
                # Buy fills: weighted avg from prior holdings (if any)
                ts.reference_price_usd = weighted_avg_price(
                    ts.reference_price_usd, ts.qty, fill
                )
            else:
                # Sell fills: reference becomes the sell price (used for next dip-buy threshold)
                ts.reference_price_usd = dealt_avg

            ts.qty = new_qty
            ts.cash_reserved_usd = new_cash
            ts.last_event_at = datetime.utcnow()
            ts.last_error = None

            # B9: For SELL, only transition out of HOLDING when the position
            # is fully closed (new_qty <= 0). A partial fill that leaves
            # residual shares would otherwise move us to WAITING_AFTER_*
            # while still holding inventory — an inconsistent state that
            # confuses the orchestrator on the next tick. We retry in
            # subsequent ticks for the leftover qty.
            is_sell = order.side == "SELL"
            partial_sell_with_leftover = is_sell and new_qty > 0
            if partial_sell_with_leftover:
                # Stay in HOLDING; orchestrator will re-evaluate (and re-fire
                # SELL on the residual on next dip / TP touch).
                logger.info(
                    f"partial SELL fill for order {order.id}: "
                    f"sold={dealt_qty} leftover={new_qty} → state stays HOLDING"
                )
            else:
                # Map order trigger to next state
                try:
                    action_for_trigger = {
                        "INITIAL": (
                            # Manual sell-all uses trigger_reason=INITIAL but
                            # is semantically a SELL. Treat full close like a
                            # take-profit so the state advances to WAITING.
                            Action.SELL_TP if is_sell else Action.BUY_INITIAL
                        ),
                        "TAKE_PROFIT": Action.SELL_TP,
                        "STOP_LOSS": Action.SELL_SL,
                        "DIP_BUY": (
                            Action.BUY_DIP_AFTER_PROFIT
                            if ts.state == State.WAITING_AFTER_PROFIT.value
                            else Action.BUY_DIP_AFTER_LOSS
                        ),
                    }[order.trigger_reason]
                    ts.state = next_state_after_fill(
                        State(ts.state), action_for_trigger
                    ).value
                except (KeyError, ValueError):
                    logger.warning(
                        f"unknown trigger_reason '{order.trigger_reason}' for order {order.id}"
                    )
                # Safety: HOLDING + qty=0 is forbidden by the new CHECK
                # constraint (B10). If the trigger map didn't move us out,
                # force a sane fallback so the DB row stays valid.
                if ts.state == State.HOLDING.value and new_qty <= 0:
                    ts.state = State.WAITING_AFTER_PROFIT.value
                    logger.warning(
                        f"order {order.id}: forced state→WAITING_AFTER_PROFIT after "
                        f"full SELL with unmapped trigger_reason={order.trigger_reason}"
                    )

            # Mark order: PARTIAL if SELL with leftover, otherwise FILLED.
            new_status = "PARTIAL" if partial_sell_with_leftover else "FILLED"
            update_values: dict[str, Any] = {"status": new_status}
            if not partial_sell_with_leftover:
                update_values["filled_at"] = datetime.utcnow()
            await ses.execute(
                update(OrderRecord)
                .where(OrderRecord.id == order.id)
                .values(**update_values)
            )

            # Record execution
            ses.add(
                Execution(
                    order_id=order.id,
                    moomoo_deal_id=f"poll-{order.moomoo_order_id}",
                    qty=dealt_qty,
                    fill_price_usd=dealt_avg,
                    fee_usd=0.0,
                    fx_rate_at_fill=order.fx_rate_at_decision,
                    filled_at=datetime.utcnow(),
                )
            )
            logger.info(
                f"FILL: {cfg.code} {order.side} qty={dealt_qty} @ ${dealt_avg:.4f} "
                f"-> state={ts.state} qty={ts.qty} cash=${ts.cash_reserved_usd:.2f}"
            )

    async def _mark_terminal(
        self, order: OrderRecord, moomoo_status: str, err_msg: str
    ) -> None:
        new_status = "CANCELLED" if "CANCEL" in moomoo_status else "FAILED"
        async with session_scope() as ses:
            await ses.execute(
                update(OrderRecord)
                .where(OrderRecord.id == order.id)
                .values(status=new_status, failure_reason=err_msg or moomoo_status)
            )
        logger.info(
            f"order {order.id} {order.code} {order.side} -> {new_status} ({moomoo_status})"
        )
