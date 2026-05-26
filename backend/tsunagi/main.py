"""TSUNAGI-STOCK entrypoint — FastAPI + tray + alembic auto-migrate."""
from __future__ import annotations

import os
import signal
import sys
from pathlib import Path

from loguru import logger


def _ensure_db() -> None:
    """Apply alembic migrations to the configured DB path."""
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    # ensure script_location is absolute so alembic finds the env.py
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parent / "alembic"),
    )
    command.upgrade(cfg, "head")


def _request_shutdown() -> None:
    os.kill(os.getpid(), signal.SIGTERM)


def run() -> None:
    from tsunagi.api.app import create_app
    from tsunagi.config import get_settings
    from tsunagi.utils.log import setup_logging

    setup_logging()
    settings = get_settings()
    logger.info(f"Starting TSUNAGI-STOCK on http://{settings.tsunagi_api_host}:{settings.tsunagi_api_port}")

    try:
        _ensure_db()
    except Exception as e:
        logger.error(f"DB migration failed: {e}")
        sys.exit(1)

    app = create_app()

    # Tray runs in background thread (Windows-only sensible)
    if sys.platform == "win32":
        try:
            from tsunagi.tray.icon import run_tray_in_thread
            run_tray_in_thread(settings.tsunagi_api_host, settings.tsunagi_api_port, _request_shutdown)
        except Exception as e:
            logger.warning(f"tray init failed: {e}")

    import uvicorn

    uvicorn.run(
        app,
        host=settings.tsunagi_api_host,
        port=settings.tsunagi_api_port,
        log_level=settings.tsunagi_log_level.lower(),
        access_log=False,
    )


if __name__ == "__main__":
    run()
