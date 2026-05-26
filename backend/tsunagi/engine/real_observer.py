"""Read-only observer for REAL accounts — no place_order ever."""
from __future__ import annotations

import asyncio
from datetime import datetime

from loguru import logger
from sqlalchemy import delete, select

from tsunagi.config import get_settings
from tsunagi.db.models import (
    Portfolio,
    RealAccountSnapshot,
    RealPositionCache,
    StockConfig,
    TradeState,
)
from sqlalchemy import select as _select
from tsunagi.db.session import session_scope
from tsunagi.moomoo_client.connection import get_context_manager
from tsunagi.moomoo_client.fx_service import get_fx_service
from tsunagi.moomoo_client.sdk import is_available as sdk_is_available
from tsunagi.moomoo_client.sdk import sdk


class RealAccountObserver:
    """Periodic polling: positions + account funds for REAL portfolios."""

    def __init__(self) -> None:
        self._task: asyncio.Task | None = None
        self._running = False

    def start(self) -> None:
        if self._task is None:
            self._running = True
            self._task = asyncio.create_task(self._loop(), name="real-observer")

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
        interval = get_settings().real_observer_interval_seconds
        while self._running:
            try:
                await self._iterate_once()
            except Exception as e:
                logger.warning(f"real_observer iter failed: {e}")
            await asyncio.sleep(interval)

    async def _iterate_once(self) -> None:
        async with session_scope() as ses:
            real_portfolios = (
                await ses.execute(
                    select(Portfolio).where(
                        Portfolio.trd_env == "REAL",
                        Portfolio.enabled == 1,
                    )
                )
            ).scalars().all()
        if not real_portfolios:
            return
        if not sdk_is_available():
            return

        try:
            fx_quote = await get_fx_service().get_current_rate()
            fx_rate = fx_quote.rate
        except Exception:
            fx_rate = None

        for portfolio in real_portfolios:
            await self._refresh_one(portfolio.id, portfolio.acc_id, portfolio.security_firm, fx_rate)

    async def _refresh_one(
        self,
        portfolio_id: int,
        acc_id: str,
        security_firm: str | None,
        fx_rate: float | None,
    ) -> None:
        try:
            ctx = await asyncio.to_thread(
                get_context_manager().get_trade_ctx, "REAL", security_firm
            )
        except Exception as e:
            logger.debug(f"real ctx unavailable: {e}")
            return

        # Positions
        try:
            ret, df = await asyncio.to_thread(
                ctx.position_list_query,
                trd_env=sdk.TrdEnv.REAL,
                acc_id=int(acc_id) if acc_id.isdigit() else 0,
                refresh_cache=False,
            )
            if ret == sdk.RET_OK and df is not None:
                await self._save_positions(portfolio_id, df, fx_rate)
        except Exception as e:
            logger.warning(f"position_list_query(REAL) failed: {e}")

        # Account info
        try:
            ret, df = await asyncio.to_thread(
                ctx.accinfo_query,
                trd_env=sdk.TrdEnv.REAL,
                acc_id=int(acc_id) if acc_id.isdigit() else 0,
                refresh_cache=False,
                currency=sdk.Currency.USD,
            )
            if ret == sdk.RET_OK and df is not None and len(df) > 0:
                await self._save_account(portfolio_id, df, fx_rate)
        except Exception as e:
            logger.warning(f"accinfo_query(REAL) failed: {e}")

    async def _save_positions(self, portfolio_id: int, df, fx_rate: float | None) -> None:
        """Save raw position cache + auto-create stock_configs for new positions.

        Existing real positions are treated as auto-trade stocks: if a position
        is observed for which no stock_config exists, create one with default
        TP/SL/DB and budget = current market value. Reconciler will then set
        trade_state to HOLDING with ref = average_cost.
        """
        observed: list[dict] = []
        if hasattr(df, "iloc"):
            for i in range(len(df)):
                r = df.iloc[i]
                observed.append(
                    dict(
                        code=str(r.get("code")),
                        qty=float(r.get("qty") or 0),
                        average_cost_usd=float(r.get("average_cost") or 0) or None,
                        market_val_usd=float(r.get("market_val") or 0) or None,
                        nominal_price_usd=float(r.get("nominal_price") or 0) or None,
                        unrealized_pl_usd=float(r.get("unrealized_pl") or 0) or None,
                        pl_ratio_avg_cost=float(r.get("pl_ratio_avg_cost") or 0) or None,
                    )
                )
        now = datetime.utcnow()
        async with session_scope() as ses:
            # Refresh raw cache for Window B display (informational).
            await ses.execute(
                delete(RealPositionCache).where(RealPositionCache.portfolio_id == portfolio_id)
            )
            for o in observed:
                ses.add(RealPositionCache(portfolio_id=portfolio_id, fetched_at=now, **o))

            # Existing stock_configs for this portfolio (code → StockConfig)
            existing_cfg_rows = (
                await ses.execute(
                    _select(StockConfig).where(StockConfig.portfolio_id == portfolio_id)
                )
            ).scalars().all()
            existing_by_code: dict[str, StockConfig] = {c.code: c for c in existing_cfg_rows}

            # 1) Auto-create new stock_configs for newly-observed positions.
            # B11: cap auto-budget so a large pre-existing real position
            # doesn't translate into a giant initial_budget_usd that the
            # state machine would later spend on dip-buys. The cap matches
            # the recommend / simulate UX default (¥10,000) — users can
            # always raise it manually after registration.
            AUTO_BUDGET_CAP_JPY = 10_000.0
            for o in observed:
                if o["qty"] <= 0:
                    continue
                if o["code"] in existing_by_code:
                    continue
                position_value_usd = (o["market_val_usd"] or 0) or (
                    (o["average_cost_usd"] or 0) * o["qty"]
                )
                if position_value_usd <= 0:
                    continue
                # Use the smaller of (current position value) and (cap).
                cap_usd = AUTO_BUDGET_CAP_JPY / fx_rate if fx_rate else position_value_usd
                budget_usd = min(position_value_usd, cap_usd)
                budget_jpy = budget_usd * fx_rate if fx_rate else 0
                cfg = StockConfig(
                    portfolio_id=portfolio_id,
                    code=o["code"],
                    initial_budget_jpy=budget_jpy,
                    initial_budget_usd=budget_usd,
                    fx_rate_at_registration=fx_rate or 0,
                    take_profit_pct=5.0,
                    stop_loss_pct=7.0,
                    dip_buy_pct=5.0,
                    enabled=1,
                )
                ses.add(cfg)
                await ses.flush()
                ses.add(
                    TradeState(
                        stock_config_id=cfg.id,
                        state="HOLDING",
                        reference_price_usd=o["average_cost_usd"],
                        qty=o["qty"],
                        cash_reserved_usd=max(0.0, budget_usd - o["qty"] * (o["average_cost_usd"] or 0)),
                        last_event_at=now,
                    )
                )
                existing_by_code[o["code"]] = cfg
                logger.info(
                    f"auto-created stock_config for existing position: "
                    f"{o['code']} qty={o['qty']} avg=${o['average_cost_usd']:.2f}"
                )

            # 2) Sync trade_state for ALL real positions on every tick.
            # Skip if there's a pending order for that config (state machine
            # might have just placed an order, don't trample its expectations).
            from tsunagi.db.models import OrderRecord

            for o in observed:
                cfg = existing_by_code.get(o["code"])
                if cfg is None:
                    continue
                pending = (
                    await ses.execute(
                        _select(OrderRecord.id).where(
                            OrderRecord.stock_config_id == cfg.id,
                            OrderRecord.status.in_(["SUBMITTING", "SUBMITTED", "PARTIAL"]),
                        ).limit(1)
                    )
                ).scalar_one_or_none()
                if pending is not None:
                    continue
                ts = (
                    await ses.execute(
                        _select(TradeState).where(TradeState.stock_config_id == cfg.id)
                    )
                ).scalar_one_or_none()
                if ts is None:
                    ts = TradeState(stock_config_id=cfg.id, state="HOLDING")
                    ses.add(ts)
                    await ses.flush()
                # Authoritative sync with moomoo
                ts.qty = o["qty"]
                if o["average_cost_usd"]:
                    ts.reference_price_usd = o["average_cost_usd"]
                # Keep cash_reserved best-effort: if we have no cash tracking yet,
                # initialize from initial_budget - position cost.
                spent = o["qty"] * (o["average_cost_usd"] or 0)
                if ts.cash_reserved_usd <= 0:
                    ts.cash_reserved_usd = max(0.0, cfg.initial_budget_usd - spent)
                if ts.state == "INIT":
                    ts.state = "HOLDING"
                ts.last_event_at = now

    async def _save_account(self, portfolio_id: int, df, fx_rate: float | None) -> None:
        r = df.iloc[0]
        snap = RealAccountSnapshot(
            portfolio_id=portfolio_id,
            ts=datetime.utcnow(),
            total_assets_usd=_safe_float(r.get("total_assets")),
            us_cash_usd=_safe_float(r.get("us_cash")),
            frozen_cash_usd=_safe_float(r.get("frozen_cash")),
            market_val_usd=_safe_float(r.get("market_val")),
            fx_rate_usd_jpy=fx_rate,
        )
        async with session_scope() as ses:
            ses.add(snap)


def _safe_float(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        if f != f:  # NaN
            return None
        return f
    except (TypeError, ValueError):
        return None
