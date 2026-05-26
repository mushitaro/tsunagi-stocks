"""Singleton OpenD connection management."""
from __future__ import annotations

import socket
import threading
from dataclasses import dataclass
from typing import Any

from loguru import logger

from tsunagi.config import get_settings
from tsunagi.moomoo_client.sdk import sdk


@dataclass(frozen=True)
class OpenDStatus:
    connected: bool
    detail: str | None = None


def check_opend_alive(host: str, port: int, timeout: float = 2.0) -> OpenDStatus:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        return OpenDStatus(connected=True)
    except ConnectionRefusedError as e:
        return OpenDStatus(connected=False, detail=f"refused: {e}")
    except OSError as e:
        return OpenDStatus(connected=False, detail=str(e))
    finally:
        sock.close()


class ContextManager:
    """Manages OpenQuoteContext / OpenSecTradeContext singletons.

    Thread-safe lazy creation. Reuse contexts across the process lifetime.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._quote_ctx: Any = None
        self._sim_trade_ctx: Any = None
        self._real_trade_ctx: Any = None

    def get_quote_ctx(self) -> Any:
        with self._lock:
            if self._quote_ctx is None:
                self._quote_ctx = self._create_quote_ctx()
            return self._quote_ctx

    def get_trade_ctx(self, trd_env: str, security_firm: str | None = None) -> Any:
        with self._lock:
            if trd_env == "SIMULATE":
                if self._sim_trade_ctx is None:
                    self._sim_trade_ctx = self._create_trade_ctx(security_firm)
                return self._sim_trade_ctx
            if self._real_trade_ctx is None:
                self._real_trade_ctx = self._create_trade_ctx(security_firm)
            return self._real_trade_ctx

    def _create_quote_ctx(self) -> Any:
        s = get_settings()
        status = check_opend_alive(s.futu_opend_host, s.futu_opend_port)
        if not status.connected:
            raise RuntimeError(
                f"OpenD unreachable at {s.futu_opend_host}:{s.futu_opend_port} ({status.detail})"
            )
        logger.info("Creating OpenQuoteContext")
        return sdk.OpenQuoteContext(host=s.futu_opend_host, port=s.futu_opend_port)

    def _create_trade_ctx(self, security_firm: str | None) -> Any:
        s = get_settings()
        status = check_opend_alive(s.futu_opend_host, s.futu_opend_port)
        if not status.connected:
            raise RuntimeError(
                f"OpenD unreachable at {s.futu_opend_host}:{s.futu_opend_port} ({status.detail})"
            )
        kwargs: dict[str, Any] = dict(
            host=s.futu_opend_host,
            port=s.futu_opend_port,
            filter_trdmarket=sdk.TrdMarket.US,
        )
        firm_str = security_firm or s.futu_security_firm
        if firm_str:
            firm_attr = str(firm_str).strip().upper()
            if hasattr(sdk.SecurityFirm, firm_attr):
                kwargs["security_firm"] = getattr(sdk.SecurityFirm, firm_attr)
        logger.info(
            f"Creating OpenSecTradeContext (security_firm={kwargs.get('security_firm')})"
        )
        return sdk.OpenSecTradeContext(**kwargs)

    def close_all(self) -> None:
        with self._lock:
            for ctx in (self._quote_ctx, self._sim_trade_ctx, self._real_trade_ctx):
                if ctx is not None:
                    try:
                        ctx.close()
                    except Exception as e:
                        logger.warning(f"close ctx failed: {e}")
            self._quote_ctx = None
            self._sim_trade_ctx = None
            self._real_trade_ctx = None


_manager: ContextManager | None = None


def get_context_manager() -> ContextManager:
    global _manager
    if _manager is None:
        _manager = ContextManager()
    return _manager
