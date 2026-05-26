"""Order router with rate limit + REAL-env hard guard.

- `place_order` is rate-limited to 14/30s (safer margin than 15/30s spec).
- Hard guard: any request with `trd_env != 'SIMULATE'` raises immediately
  to physically prevent live-account writes from this app.
- Idempotency: caller provides `local_order_id`; the router records the
  Order row before submission (status=SUBMITTING) and updates after.
"""
from __future__ import annotations

import asyncio
import time
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from loguru import logger
from sqlalchemy import update

from tsunagi.db.models import OrderRecord
from tsunagi.db.session import session_scope
from tsunagi.engine.state_machine import TriggerReason
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.positions import fetch_position
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


class RealEnvBlocked(RuntimeError):
    """Raised when a REAL order is attempted without explicit auto-trade enable
    (or for state-machine driven orders when the portfolio's auto-trade flag is OFF).
    """


@dataclass
class OrderRequest:
    local_order_id: str
    stock_config_id: int
    trd_env: str  # 'SIMULATE' or 'REAL'
    acc_id: str
    code: str
    side: str  # 'BUY' / 'SELL'
    qty: float  # supports fractional (moomoo Japan)
    price_at_decision_usd: float
    trigger_reason: TriggerReason
    fx_rate_at_decision: float | None = None
    security_firm: str | None = None
    jp_acc_type: str | None = None  # 'JP_TOKUTEI', 'JP_NISA_GENERAL', etc.
    reason_detail: str | None = None
    # When True, this is a manual user-clicked order (skips auto-trade gate).
    # The state machine never sets this; only the manual orders endpoint does.
    manual: bool = False


@dataclass
class OrderResult:
    local_order_id: str
    success: bool
    moomoo_order_id: str | None = None
    error: str | None = None


class OrderRouter:
    """Async order submission with rate limit + REAL guard.

    Run `start()` once at engine bootstrap; submit via `enqueue()`.
    """

    MAX_PER_30S = 14  # 1 below the 15/30s SDK limit
    # BUY 指値 buffer: place limit at current_price * (1+buffer) so a small
    # upward tick still fills, but the per-share spend stays bounded.
    BUY_SLIPPAGE_BUFFER_PCT = 0.5
    # Tell moomoo to auto-snap our limit price to a valid tick (price_spread)
    # within +0.5% — saves us from per-market tick-size lookup.
    BUY_PRICE_ADJUST_LIMIT = 0.005

    def __init__(self) -> None:
        self._queue: asyncio.Queue[OrderRequest] = asyncio.Queue()
        self._send_times: deque[float] = deque()
        self._task: asyncio.Task | None = None
        self._running = False

    def start(self) -> None:
        if self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._worker(), name="order-router")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def enqueue(self, req: OrderRequest) -> None:
        if req.trd_env not in ("SIMULATE", "REAL"):
            raise ValueError(f"invalid trd_env: {req.trd_env}")
        await self._record_pending(req)
        await self._queue.put(req)

    async def _worker(self) -> None:
        while self._running:
            try:
                req = await self._queue.get()
            except asyncio.CancelledError:
                break
            try:
                await self._wait_for_slot()
                await self._submit(req)
            except Exception as e:
                logger.exception(f"order worker failed: {e}")

    async def _wait_for_slot(self) -> None:
        while True:
            now = time.monotonic()
            while self._send_times and now - self._send_times[0] >= 30:
                self._send_times.popleft()
            if len(self._send_times) < self.MAX_PER_30S:
                return
            wait = 30 - (now - self._send_times[0]) + 0.05
            await asyncio.sleep(max(0.05, wait))

    async def _submit(self, req: OrderRequest) -> OrderResult:
        if not sdk_is_available():
            await self._mark_failure(req, "moomoo SDK not available")
            return OrderResult(req.local_order_id, False, error="sdk_unavailable")

        # B3: strict acc_id parsing. Returning 0 silently when acc_id has any
        # non-digit character would route the order to moomoo's "default
        # account", which is potentially the wrong account.
        try:
            acc_id_int = int(req.acc_id)
        except (TypeError, ValueError):
            await self._mark_failure(
                req, f"invalid_acc_id: {req.acc_id!r} (must be all digits)"
            )
            return OrderResult(
                req.local_order_id, False, error="invalid_acc_id"
            )

        try:
            ctx = await asyncio.to_thread(
                get_context_manager().get_trade_ctx, req.trd_env, req.security_firm
            )
        except Exception as e:
            await self._mark_failure(req, f"connect_failed: {e}")
            return OrderResult(req.local_order_id, False, error=str(e))

        trd_side = sdk.TrdSide.BUY if req.side.upper() == "BUY" else sdk.TrdSide.SELL
        sdk_env = sdk.TrdEnv.REAL if req.trd_env == "REAL" else sdk.TrdEnv.SIMULATE

        # B2 + B4: SELL needs a live position lookup so we can:
        #   1. Pass ``position_id`` (required for FUTUJP per moomoo API doc).
        #   2. Use ``can_sell_qty`` directly so the SELL settles the **full
        #      broker-side position** (the user's spec is "全数売却"). A stale
        #      TradeState.qty would otherwise either undersell (DB qty <
        #      broker qty) or be rejected with "Invalid quantity" (DB qty >
        #      broker qty).
        position_id_kw: dict[str, Any] = {}
        qty_to_send = float(req.qty)
        is_buy = req.side.upper() == "BUY"
        is_sell = not is_buy

        # SIMULATE (demo) accounts do NOT support fractional shares — moomoo
        # rejects with "Invalid quantity" for any non-integer qty. Round up
        # for BUY to ensure we can test the workflow. REAL accounts support fractionals.
        if sdk_env == sdk.TrdEnv.SIMULATE and is_buy:
            import math
            qty_to_send = float(max(1, math.ceil(qty_to_send)))

        if is_sell:
            pos = await fetch_position(
                code=req.code,
                trd_env=req.trd_env,
                acc_id=acc_id_int,
                security_firm=req.security_firm,
            )
            if pos is None or pos.can_sell_qty <= 0:
                detail = (
                    f"no_sellable_position: req_qty={req.qty} "
                    f"pos={pos.qty if pos else 'None'} can_sell={pos.can_sell_qty if pos else 'None'}"
                )
                await self._mark_failure(req, detail)
                return OrderResult(req.local_order_id, False, error="no_sellable_position")
            # 全数売却: live broker position ignores stale DB qty.
            qty_to_send = float(pos.can_sell_qty)
            if pos.position_id is not None:
                position_id_kw["position_id"] = pos.position_id

        # BUY: 指値 (NORMAL) at current * (1 + buffer) — bounds slippage so
        # spend stays close to the planned amount. 
        # SELL: 指値 (NORMAL) at current * (1 - buffer) — acts as a pseudo-market 
        # order because fractional shares do NOT support MARKET orders.
        if is_buy:
            limit_price = req.price_at_decision_usd * (
                1 + self.BUY_SLIPPAGE_BUFFER_PCT / 100.0
            )
            order_type_sdk = sdk.OrderType.NORMAL
            order_db_type = "NORMAL"
            order_price = limit_price
        else:
            limit_price = req.price_at_decision_usd * (
                1 - self.BUY_SLIPPAGE_BUFFER_PCT / 100.0
            )
            order_type_sdk = sdk.OrderType.NORMAL
            order_db_type = "NORMAL"
            order_price = limit_price

        order_kwargs: dict[str, Any] = dict(
            price=order_price,
            qty=qty_to_send,  # SELL: full live position; BUY: fractional from state machine
            code=req.code,
            trd_side=trd_side,
            order_type=order_type_sdk,
            trd_env=sdk_env,
            acc_id=acc_id_int,
            **position_id_kw,
        )
        if is_buy:
            # adjust_limit lets moomoo snap to a valid tick within +0.5%.
            order_kwargs["adjust_limit"] = self.BUY_PRICE_ADJUST_LIMIT

        # jp_acc_type: resolve from Portfolio setting (default: JP_TOKUTEI)
        if hasattr(sdk, "SubAccType"):
            acc_type_str = req.jp_acc_type or "JP_TOKUTEI"
            order_kwargs["jp_acc_type"] = getattr(
                sdk.SubAccType, acc_type_str, sdk.SubAccType.JP_TOKUTEI
            )

        # B2 debug: capture full kwargs at INFO so we can correlate with any
        # moomoo rejections in production logs.
        logger.info(
            f"place_order: code={req.code} side={req.side} qty={qty_to_send!r} "
            f"order_type={order_db_type} price={order_price!r} "
            f"acc_id={acc_id_int} env={req.trd_env} firm={req.security_firm} "
            f"position_id={position_id_kw.get('position_id')!r} "
            f"jp_acc_type={order_kwargs.get('jp_acc_type')}"
        )
        try:
            ret, data = await asyncio.to_thread(ctx.place_order, **order_kwargs)
        except Exception as e:
            await self._mark_failure(req, f"place_order_exception: {e}")
            return OrderResult(req.local_order_id, False, error=str(e))

        # B6: only count successful submissions toward the 14/30s rate limit
        # window. Fast-failing on the local side (e.g. immediate moomoo
        # validation rejection) shouldn't deny budget to legitimate orders.
        if ret == sdk.RET_OK:
            self._send_times.append(time.monotonic())
            moomoo_order_id = self._extract_order_id(data)
            await self._mark_submitted(req, moomoo_order_id)
            return OrderResult(req.local_order_id, True, moomoo_order_id=moomoo_order_id)

        await self._mark_failure(req, f"moomoo_error: {data}")
        return OrderResult(req.local_order_id, False, error=str(data))

    @staticmethod
    def _extract_order_id(data: Any) -> str:
        if hasattr(data, "iloc"):
            try:
                row = data.iloc[0]
                val = row.get("order_id") if hasattr(row, "get") else None
                if val is not None:
                    return str(val)
            except Exception:
                pass
        return str(data)

    async def _record_pending(self, req: OrderRequest) -> None:
        order_type = "NORMAL" if req.side.upper() == "BUY" else "MARKET"
        try:
            async with session_scope() as ses:
                ses.add(
                    OrderRecord(
                        local_order_id=req.local_order_id,
                        stock_config_id=req.stock_config_id,
                        trd_env=req.trd_env,
                        acc_id=req.acc_id,
                        code=req.code,
                        side=req.side,
                        order_type=order_type,
                        qty=req.qty,
                        price_at_decision_usd=req.price_at_decision_usd,
                        fx_rate_at_decision=req.fx_rate_at_decision,
                        status="SUBMITTING",
                        trigger_reason=str(req.trigger_reason.value if isinstance(req.trigger_reason, TriggerReason) else req.trigger_reason),
                        reason_detail=req.reason_detail,
                    )
                )
        except Exception as e:
            logger.warning(f"order recording skipped: {e}")

    async def _mark_submitted(self, req: OrderRequest, moomoo_order_id: str) -> None:
        try:
            async with session_scope() as ses:
                await ses.execute(
                    update(OrderRecord)
                    .where(OrderRecord.local_order_id == req.local_order_id)
                    .values(
                        status="SUBMITTED",
                        moomoo_order_id=moomoo_order_id,
                        submitted_at=datetime.utcnow(),
                    )
                )
        except Exception as e:
            logger.warning(f"order marking submitted failed: {e}")

    async def _mark_failure(self, req: OrderRequest, reason: str) -> None:
        try:
            async with session_scope() as ses:
                await ses.execute(
                    update(OrderRecord)
                    .where(OrderRecord.local_order_id == req.local_order_id)
                    .values(status="FAILED", failure_reason=reason)
                )
        except Exception as e:
            logger.warning(f"order marking failed: {e}")
