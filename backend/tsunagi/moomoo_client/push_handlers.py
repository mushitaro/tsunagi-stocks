"""Trade push handlers — invoke registered callbacks from the engine.

`TradeOrderHandlerBase` and `TradeDealHandlerBase` are SDK classes with `on_recv_rsp`
that's called by SDK threads. We dispatch to thread-safe queues that the engine
consumes from its asyncio loop.
"""
from __future__ import annotations

import queue
from collections.abc import Callable
from typing import Any

from loguru import logger

from tsunagi.moomoo_client.sdk import sdk


_order_queue: queue.Queue[dict] = queue.Queue(maxsize=1024)
_deal_queue: queue.Queue[dict] = queue.Queue(maxsize=1024)


def get_order_queue() -> queue.Queue[dict]:
    return _order_queue


def get_deal_queue() -> queue.Queue[dict]:
    return _deal_queue


def _row_to_dict(data: Any) -> list[dict]:
    if data is None:
        return []
    if hasattr(data, "to_dict"):
        try:
            return data.to_dict(orient="records")
        except Exception:
            pass
    if isinstance(data, list):
        return data
    return [{"raw": str(data)}]


def make_handlers() -> tuple:
    """Build the order + deal handler classes bound to the module-level queues."""

    class _OrderHandler(sdk.TradeOrderHandlerBase):  # type: ignore
        def on_recv_rsp(self, rsp_pb):  # type: ignore
            ret, content = self.parse_data(rsp_pb)  # type: ignore
            if ret != sdk.RET_OK:
                logger.warning(f"order push parse failed: {content}")
                return ret, content
            for row in _row_to_dict(content):
                try:
                    _order_queue.put_nowait(row)
                except queue.Full:
                    logger.warning("order queue full; dropping push")
            return ret, content

    class _DealHandler(sdk.TradeDealHandlerBase):  # type: ignore
        def on_recv_rsp(self, rsp_pb):  # type: ignore
            ret, content = self.parse_data(rsp_pb)  # type: ignore
            if ret != sdk.RET_OK:
                logger.warning(f"deal push parse failed: {content}")
                return ret, content
            for row in _row_to_dict(content):
                try:
                    _deal_queue.put_nowait(row)
                except queue.Full:
                    logger.warning("deal queue full; dropping push")
            return ret, content

    return _OrderHandler, _DealHandler


def attach(trade_ctx: Any) -> None:
    """Register handler instances on the given trade context."""
    OrderHandler, DealHandler = make_handlers()
    trade_ctx.set_handler(OrderHandler())
    trade_ctx.set_handler(DealHandler())


# convenience: provide a direct callback registration alternative for tests
_callbacks: list[Callable[[str, dict], None]] = []


def add_callback(cb: Callable[[str, dict], None]) -> None:
    _callbacks.append(cb)


def dispatch_pending() -> None:
    """Drain queues into registered callbacks (for synchronous test harness)."""
    while True:
        try:
            row = _order_queue.get_nowait()
        except queue.Empty:
            break
        for cb in _callbacks:
            try:
                cb("ORDER", row)
            except Exception as e:
                logger.warning(f"order callback failed: {e}")
    while True:
        try:
            row = _deal_queue.get_nowait()
        except queue.Empty:
            break
        for cb in _callbacks:
            try:
                cb("DEAL", row)
            except Exception as e:
                logger.warning(f"deal callback failed: {e}")
