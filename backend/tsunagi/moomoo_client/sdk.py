"""Thin wrapper that imports moomoo SDK lazily.

Allows the rest of the codebase to import from tsunagi.moomoo_client without
having moomoo-api installed (useful for unit tests that mock these symbols).
"""
from __future__ import annotations

from typing import Any


class _SdkProxy:
    """Lazy attribute access to the moomoo module."""

    def __init__(self) -> None:
        self._mod: Any = None

    def _load(self) -> Any:
        if self._mod is None:
            import moomoo  # type: ignore

            self._mod = moomoo
        return self._mod

    def __getattr__(self, name: str) -> Any:
        return getattr(self._load(), name)


sdk = _SdkProxy()


def is_available() -> bool:
    try:
        import moomoo  # noqa: F401  # type: ignore

        return True
    except Exception:
        return False
