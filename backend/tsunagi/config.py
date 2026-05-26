from __future__ import annotations

import os
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def _default_db_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    target = Path(base) / "TsunagiStock"
    target.mkdir(parents=True, exist_ok=True)
    return str(target / "tsunagi.db")


def _default_log_dir() -> str:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
    target = Path(base) / "TsunagiStock" / "logs"
    target.mkdir(parents=True, exist_ok=True)
    return str(target)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    futu_opend_host: str = Field(default="127.0.0.1")
    futu_opend_port: int = Field(default=11111)
    futu_security_firm: str | None = Field(default=None)
    futu_default_market: str = Field(default="US")

    tsunagi_db_path: str = Field(default_factory=_default_db_path)
    tsunagi_log_dir: str = Field(default_factory=_default_log_dir)
    tsunagi_api_host: str = Field(default="127.0.0.1")
    tsunagi_api_port: int = Field(default=18080)
    tsunagi_log_level: str = Field(default="INFO")

    fx_primary_source: str = Field(default="AUTO")  # AUTO | MOOMOO_FX | FRANKFURTER
    fx_fallback_url: str = Field(default="https://api.frankfurter.dev/v1")
    fx_refresh_seconds: int = Field(default=60)

    real_observer_interval_seconds: int = Field(default=30)
    price_tick_interval_seconds: float = Field(default=1.0)
    order_poll_interval_seconds: float = Field(default=2.0)

    @property
    def db_url(self) -> str:
        path = Path(self.tsunagi_db_path).as_posix()
        return f"sqlite+aiosqlite:///{path}"


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings
