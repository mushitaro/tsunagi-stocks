"""WebSocket pub/sub hub.

Single endpoint `/ws/stream`. Connections receive JSON events:
  {"type": "price",     "code": "US.AAPL", "price_usd": 150.12, "ts": "..."}
  {"type": "fx",        "pair": "USD/JPY", "rate": 152.3, "ts": "..."}
  {"type": "state",     "stock_config_id": 7, "state": "HOLDING", ...}
  {"type": "order",     ...}
  {"type": "opend",     "connected": false, "detail": "..."}
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from typing import Any

from fastapi import WebSocket
from loguru import logger


class WSHub:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        async with self._lock:
            self._clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self._clients.discard(ws)

    async def broadcast(self, message: dict[str, Any]) -> None:
        if "ts" not in message:
            message["ts"] = datetime.utcnow().isoformat()
        text = json.dumps(message, ensure_ascii=False, default=str)
        async with self._lock:
            dead: list[WebSocket] = []
            for ws in self._clients:
                try:
                    await ws.send_text(text)
                except Exception as e:
                    logger.debug(f"ws send failed: {e}")
                    dead.append(ws)
            for ws in dead:
                self._clients.discard(ws)


_hub: WSHub | None = None


def get_hub() -> WSHub:
    global _hub
    if _hub is None:
        _hub = WSHub()
    return _hub
