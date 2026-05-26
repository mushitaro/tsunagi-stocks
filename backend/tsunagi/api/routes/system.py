from __future__ import annotations

import os
import signal
from datetime import datetime

from fastapi import APIRouter

from tsunagi.moomoo_client.connection import check_opend_alive
from tsunagi.moomoo_client.fx_service import get_fx_service
from tsunagi.moomoo_client.market_clock import get_market_state
from tsunagi.moomoo_client import opend_launcher
from tsunagi.config import get_settings


router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
async def health() -> dict:
    return {"ok": True, "ts": datetime.utcnow().isoformat()}


@router.get("/opend")
async def opend_status() -> dict:
    s = get_settings()
    status = check_opend_alive(s.futu_opend_host, s.futu_opend_port)
    exe_path = opend_launcher.find_opend_exe()
    return {
        "host": s.futu_opend_host,
        "port": s.futu_opend_port,
        "connected": status.connected,
        "detail": status.detail,
        "exe_path": str(exe_path) if exe_path else None,
    }


@router.post("/opend/launch")
async def opend_launch() -> dict:
    """Launch OpenD GUI (hidden) if not already running. Idempotent."""
    if opend_launcher.is_running():
        return {"ok": True, "already_running": True}
    exe = opend_launcher.find_opend_exe()
    if exe is None:
        return {"ok": False, "error": "OpenD GUI not found. Install via /install-moomoo-opend."}
    opend_launcher.launch_hidden(exe)
    ok = opend_launcher.wait_until_ready(timeout_seconds=30.0)
    return {"ok": ok, "exe_path": str(exe)}


@router.get("/market")
async def market_state() -> dict:
    state = get_market_state()
    return {"us_state": state.us_state, "is_rth": state.is_rth}


@router.get("/fx")
async def fx_rate() -> dict:
    quote = await get_fx_service().get_current_rate()
    return {
        "pair": "USD/JPY",
        "rate": quote.rate,
        "source": quote.source,
        "ts": quote.ts.isoformat(),
    }


@router.get("/summary")
async def system_summary() -> dict:
    """One-shot endpoint for the top-nav engine indicator."""
    from sqlalchemy import func, select

    from tsunagi.db.models import OrderRecord, StockConfig, TradeState
    from tsunagi.db.session import session_scope

    s = get_settings()
    opend = check_opend_alive(s.futu_opend_host, s.futu_opend_port)
    market = get_market_state()
    try:
        fx = await get_fx_service().get_current_rate()
        fx_block = {"rate": fx.rate, "source": fx.source, "ts": fx.ts.isoformat()}
    except Exception:
        fx_block = None

    async with session_scope() as ses:
        active_stocks = (
            await ses.execute(
                select(func.count(StockConfig.id)).where(StockConfig.enabled == 1)
            )
        ).scalar_one()
        holding_stocks = (
            await ses.execute(
                select(func.count(TradeState.id)).where(TradeState.state == "HOLDING")
            )
        ).scalar_one()
        disabled_stocks = (
            await ses.execute(
                select(func.count(TradeState.id)).where(TradeState.state == "DISABLED")
            )
        ).scalar_one()
        pending_orders = (
            await ses.execute(
                select(func.count(OrderRecord.id)).where(
                    OrderRecord.status.in_(["SUBMITTING", "SUBMITTED", "PARTIAL"])
                )
            )
        ).scalar_one()
    return {
        "opend": {"connected": opend.connected, "detail": opend.detail},
        "market": {"us_state": market.us_state, "is_rth": market.is_rth},
        "fx": fx_block,
        "active_stocks": active_stocks,
        "holding_stocks": holding_stocks,
        "disabled_stocks": disabled_stocks,
        "pending_orders": pending_orders,
    }


@router.post("/pause-all")
async def pause_all() -> dict:
    """Master kill-switch: set every stock_config's trade_state to DISABLED."""
    from sqlalchemy import update

    from tsunagi.db.models import TradeState
    from tsunagi.db.session import session_scope

    async with session_scope() as ses:
        result = await ses.execute(
            update(TradeState)
            .where(TradeState.state.in_(["INIT", "HOLDING", "WAITING_AFTER_PROFIT", "WAITING_AFTER_LOSS"]))
            .values(state="DISABLED")
        )
    return {"ok": True, "disabled_count": result.rowcount or 0}


@router.post("/resume-all")
async def resume_all() -> dict:
    """Resume from DISABLED — back to INIT (Reconciler will re-evaluate next tick)."""
    from sqlalchemy import update

    from tsunagi.db.models import TradeState
    from tsunagi.db.session import session_scope

    async with session_scope() as ses:
        result = await ses.execute(
            update(TradeState)
            .where(TradeState.state == "DISABLED")
            .values(state="INIT")
        )
    return {"ok": True, "resumed_count": result.rowcount or 0}


@router.get("/db-info")
async def db_info() -> dict:
    """Diagnostic endpoint — exposes the DB file path, size, and per-table row
    counts. Useful for confirming "data is persisted" and for the Settings UI
    to display where state lives.
    """
    from pathlib import Path

    from sqlalchemy import func, select

    from tsunagi.db.models import (
        OrderRecord,
        Portfolio,
        SimulationRun,
        StockConfig,
        TradeState,
    )
    from tsunagi.db.session import session_scope

    s = get_settings()
    path = Path(s.tsunagi_db_path)
    exists = path.exists()
    size_bytes = path.stat().st_size if exists else 0
    mtime = (
        datetime.utcfromtimestamp(path.stat().st_mtime).isoformat() if exists else None
    )

    async with session_scope() as ses:
        portfolios = (
            await ses.execute(select(func.count(Portfolio.id)))
        ).scalar_one()
        stocks_total = (
            await ses.execute(select(func.count(StockConfig.id)))
        ).scalar_one()
        stocks_enabled = (
            await ses.execute(
                select(func.count(StockConfig.id)).where(StockConfig.enabled == 1)
            )
        ).scalar_one()
        trade_states = (
            await ses.execute(select(func.count(TradeState.id)))
        ).scalar_one()
        orders = (
            await ses.execute(select(func.count(OrderRecord.id)))
        ).scalar_one()
        sim_runs = (
            await ses.execute(select(func.count(SimulationRun.id)))
        ).scalar_one()

    return {
        "db_path": str(path),
        "exists": exists,
        "size_bytes": size_bytes,
        "last_modified": mtime,
        "counts": {
            "portfolios": portfolios,
            "stock_configs_total": stocks_total,
            "stock_configs_enabled": stocks_enabled,
            "trade_states": trade_states,
            "orders": orders,
            "simulation_runs": sim_runs,
        },
    }


@router.post("/shutdown")
async def shutdown() -> dict:
    """Graceful exit: send SIGTERM to self after returning the response."""
    import asyncio

    async def _exit() -> None:
        await asyncio.sleep(0.1)
        os.kill(os.getpid(), signal.SIGTERM)

    asyncio.create_task(_exit())
    return {"ok": True, "shutting_down": True}
