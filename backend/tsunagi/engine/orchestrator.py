"""Top-level engine orchestrator — wires price_feed → state_machine → order_router."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import select, update

from sqlalchemy import select as _sa_select

from tsunagi.api.ws.stream import get_hub
from tsunagi.config import get_settings
from tsunagi.db.models import OrderRecord, Portfolio, StockConfig, TradeState
from tsunagi.db.session import session_scope


# Re-fire suppression: don't re-enqueue an order for the same stock_config
# while a recent FAILED entry exists within this window. Without this guard
# (B1 in plan), a moomoo rejection (e.g. "Invalid quantity") would re-fire
# every price tick (~1s) and spam the broker.
FAILED_BACKOFF_SECONDS = 30
# After this many *consecutive* FAILED orders the trade_state is moved to
# ERROR so the orchestrator stops trying entirely until a human resets it.
FAILED_FREEZE_LIMIT = 5
from tsunagi.engine.fill_poller import FillPoller
from tsunagi.engine.order_router import OrderRequest, OrderRouter
from tsunagi.engine.price_feed import PriceFeed
from tsunagi.engine.real_observer import RealAccountObserver
from tsunagi.engine.reconciler import reconcile_all
from tsunagi.engine.snapshot_writer import SnapshotWriter
from tsunagi.engine.state_machine import (
    Action,
    State,
    StateSnapshot,
    evaluate,
)
from tsunagi.moomoo_client.fx_service import get_fx_service
from tsunagi.moomoo_client import opend_launcher


class Orchestrator:
    def __init__(self) -> None:
        self.price_feed = PriceFeed()
        self.order_router = OrderRouter()
        self.real_observer = RealAccountObserver()
        self.snapshot_writer = SnapshotWriter()
        self.fill_poller = FillPoller()
        self._fx_refresh_task: asyncio.Task | None = None
        self._started = False

    async def start(self) -> None:
        if self._started:
            return
        logger.info("Orchestrator starting")
        # Auto-launch OpenD GUI (hidden) if not already running
        try:
            await asyncio.to_thread(opend_launcher.ensure_running, 30.0)
        except Exception as e:
            logger.warning(f"opend auto-launch skipped: {e}")
        await reconcile_all()
        self.order_router.start()
        self.real_observer.start()
        self.fill_poller.start()
        self.price_feed.subscribe(self._on_price_tick)
        self.price_feed.start()
        self._fx_refresh_task = asyncio.create_task(
            self._refresh_fx_loop(), name="fx-refresh"
        )
        self._started = True
        logger.info("Orchestrator started")

    async def stop(self) -> None:
        if not self._started:
            return
        logger.info("Orchestrator stopping")
        if self._fx_refresh_task is not None:
            self._fx_refresh_task.cancel()
            try:
                await self._fx_refresh_task
            except asyncio.CancelledError:
                pass
            self._fx_refresh_task = None
        await self.price_feed.stop()
        await self.fill_poller.stop()
        await self.real_observer.stop()
        await self.order_router.stop()
        self._started = False
        logger.info("Orchestrator stopped")

    async def _refresh_fx_loop(self) -> None:
        s = get_settings()
        while True:
            try:
                quote = await get_fx_service().get_current_rate()
                self.snapshot_writer.set_fx_rate(quote.rate)
                await get_hub().broadcast(
                    {
                        "type": "fx",
                        "pair": "USD/JPY",
                        "rate": quote.rate,
                        "source": quote.source,
                        "ts": quote.ts.isoformat(),
                    }
                )
            except Exception as e:
                logger.warning(f"fx refresh failed: {e}")
            await asyncio.sleep(s.fx_refresh_seconds)

    async def _on_price_tick(self, code: str, price: float, ts: datetime) -> None:
        await self.snapshot_writer.maybe_write(code, price, ts)
        await get_hub().broadcast(
            {"type": "price", "code": code, "price_usd": price, "ts": ts.isoformat()}
        )
        await self._evaluate_for_simulate_portfolios(code, price, ts)

    async def _evaluate_for_simulate_portfolios(
        self, code: str, price: float, ts: datetime
    ) -> None:
        # Per-stock-only gating: the runtime gate is now solely
        #   (StockConfig.enabled == 1) AND (TradeState.state != DISABLED, ERROR).
        # The portfolio-level `auto_trade_enabled` flag is no longer checked here
        # — it is now a UI-side aggregate / batch shortcut. Pressing
        # "全銘柄 ON" / "全銘柄 OFF" performs a bulk update of the per-stock
        # TradeState rows (see api/routes/portfolios.py::toggle_auto_trade),
        # which is what actually drives the orchestrator.
        async with session_scope() as ses:
            rows = (
                await ses.execute(
                    select(StockConfig, TradeState, Portfolio)
                    .join(TradeState, TradeState.stock_config_id == StockConfig.id, isouter=True)
                    .join(Portfolio, Portfolio.id == StockConfig.portfolio_id)
                    .where(
                        StockConfig.code == code,
                        StockConfig.enabled == 1,
                        Portfolio.enabled == 1,
                    )
                )
            ).all()

        for cfg, ts_state, portfolio in rows:
            if ts_state is None:
                ts_state = TradeState(
                    stock_config_id=cfg.id,
                    state=State.INIT.value,
                    cash_reserved_usd=cfg.initial_budget_usd,
                )
                async with session_scope() as ses2:
                    ses2.add(ts_state)

            # Escalation: if the last FAILED_FREEZE_LIMIT orders all FAILED,
            # freeze this stock at state=ERROR until a human resets it.
            if ts_state.state != State.ERROR.value:
                fails = await self._consecutive_failures(cfg.id)
                if fails >= FAILED_FREEZE_LIMIT:
                    async with session_scope() as ses_e:
                        await ses_e.execute(
                            update(TradeState)
                            .where(TradeState.id == ts_state.id)
                            .values(
                                state=State.ERROR.value,
                                last_error=f"too_many_failures: last {fails} orders all FAILED",
                            )
                        )
                    logger.error(
                        f"{cfg.code}: 連敗 {fails} 回で自動売買停止 (state=ERROR). "
                        f"OrderRecord 履歴を確認の上、UI から再開してください。"
                    )
                    continue

            # Idempotency guard — blocks both in-flight orders AND
            # recently-failed ones (FAILED_BACKOFF_SECONDS window). Prevents the
            # every-tick re-fire loop both during normal pending and during a
            # storm of immediate moomoo rejections.
            if await self._has_pending_order(cfg.id):
                continue

            snap = StateSnapshot(
                state=State(ts_state.state),
                reference_price_usd=ts_state.reference_price_usd,
                qty=ts_state.qty,
                cash_reserved_usd=ts_state.cash_reserved_usd,
                initial_budget_usd=cfg.initial_budget_usd,
                take_profit_pct=cfg.take_profit_pct,
                stop_loss_pct=cfg.stop_loss_pct,
                dip_buy_pct=cfg.dip_buy_pct,
            )
            decision = evaluate(snap, price)
            if decision.action == Action.NONE:
                # 予算不足など、ユーザーが気付きにくい不発条件は1回だけ警告
                if (
                    ts_state.state == State.INIT.value
                    and decision.detail == "init_qty_zero"
                    and ts_state.last_error != "budget_below_one_share"
                ):
                    msg = (
                        f"{cfg.code}: 予算 ${cfg.initial_budget_usd:.2f} は "
                        f"現値 ${price:.2f}/株 に満たないため買付できません"
                    )
                    logger.warning(msg)
                    async with session_scope() as ses3:
                        from sqlalchemy import update as _upd
                        await ses3.execute(
                            _upd(TradeState)
                            .where(TradeState.id == ts_state.id)
                            .values(last_error="budget_below_one_share")
                        )
                continue

            try:
                fx_quote = await get_fx_service().get_current_rate()
                fx_rate = fx_quote.rate
            except Exception:
                fx_rate = None

            side = "BUY" if decision.action in (
                Action.BUY_INITIAL, Action.BUY_DIP_AFTER_PROFIT, Action.BUY_DIP_AFTER_LOSS
            ) else "SELL"

            req = OrderRequest(
                local_order_id=_new_uuid(),
                stock_config_id=cfg.id,
                trd_env=portfolio.trd_env,  # SIMULATE or REAL — gated upstream by auto_trade_enabled
                acc_id=portfolio.acc_id,
                code=cfg.code,
                side=side,
                qty=decision.target_qty,
                price_at_decision_usd=price,
                trigger_reason=decision.reason,
                fx_rate_at_decision=fx_rate,
                security_firm=portfolio.security_firm,
                jp_acc_type=getattr(portfolio, 'jp_acc_type', None) or 'JP_TOKUTEI',
                reason_detail=decision.detail,
            )
            try:
                await self.order_router.enqueue(req)
                logger.info(
                    f"order enqueued: {cfg.code} {side} qty={decision.target_qty} "
                    f"reason={decision.reason}"
                )
            except Exception as e:
                logger.warning(f"order enqueue failed: {e}")


def _new_uuid() -> str:
    import uuid
    return str(uuid.uuid4())


# ---- helpers attached to Orchestrator below ----
async def _has_pending_order_impl(stock_config_id: int) -> bool:
    """True if there's a still-active or recently-failed order for this stock_config.

    Active = SUBMITTING / SUBMITTED / PARTIAL (we already have something in flight).
    Recent failure = FAILED with created_at within FAILED_BACKOFF_SECONDS — we
    deliberately wait before re-firing so a permanently-rejecting condition
    (e.g. moomoo rejecting the qty / position) doesn't generate one order per
    price tick. Without this, a single rejection turned into a 1-per-second
    spam loop against the broker (see B1 in plan).
    """
    cutoff = datetime.utcnow() - timedelta(seconds=FAILED_BACKOFF_SECONDS)
    async with session_scope() as ses:
        # In-flight order
        if (
            await ses.execute(
                _sa_select(OrderRecord.id).where(
                    OrderRecord.stock_config_id == stock_config_id,
                    OrderRecord.status.in_(["SUBMITTING", "SUBMITTED", "PARTIAL"]),
                ).limit(1)
            )
        ).scalar_one_or_none() is not None:
            return True
        # Recent failure
        if (
            await ses.execute(
                _sa_select(OrderRecord.id).where(
                    OrderRecord.stock_config_id == stock_config_id,
                    OrderRecord.status == "FAILED",
                    OrderRecord.created_at >= cutoff,
                ).limit(1)
            )
        ).scalar_one_or_none() is not None:
            return True
    return False


async def _consecutive_failures_impl(stock_config_id: int) -> int:
    """Return N if the last FAILED_FREEZE_LIMIT orders for this stock are *all*
    FAILED with reasons that suggest a stuck condition, else 0. Used to escalate
    a stuck stock to TradeState.state=ERROR.

    Some failure modes are *transient by design* and must not consume the
    freeze budget (otherwise WAITING_AFTER_LOSS where cash < 1 lot would
    permanently freeze the stock):
    - ``no_sellable_position`` / ``clipped_to_zero``: SELL with a stale or
      zero broker position. Reconciler will heal the local state.
    """
    SOFT_FAILURE_MARKERS = ("no_sellable_position", "clipped_to_zero")
    async with session_scope() as ses:
        rows = list(
            (
                await ses.execute(
                    _sa_select(OrderRecord.status, OrderRecord.failure_reason)
                    .where(OrderRecord.stock_config_id == stock_config_id)
                    .order_by(OrderRecord.id.desc())
                    .limit(FAILED_FREEZE_LIMIT)
                )
            ).all()
        )
    if len(rows) < FAILED_FREEZE_LIMIT:
        return 0
    for status, reason in rows:
        if status != "FAILED":
            return 0
        reason_str = (reason or "")
        if any(m in reason_str for m in SOFT_FAILURE_MARKERS):
            return 0
    return len(rows)


# Bind them as methods on Orchestrator (added at module load time)
Orchestrator._has_pending_order = staticmethod(_has_pending_order_impl)
Orchestrator._consecutive_failures = staticmethod(_consecutive_failures_impl)


_orchestrator: Orchestrator | None = None


def get_orchestrator() -> Orchestrator:
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = Orchestrator()
    return _orchestrator
