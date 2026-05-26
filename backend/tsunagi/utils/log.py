from __future__ import annotations

import sys
from pathlib import Path

from loguru import logger

from tsunagi.config import get_settings


def setup_logging() -> None:
    settings = get_settings()
    logger.remove()

    # Reconfigure stdout/stderr to UTF-8 on Windows so JPY/USD symbols don't
    # crash loguru with `UnicodeEncodeError: cp932 codec`.
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    logger.add(
        sys.stdout,
        level=settings.tsunagi_log_level,
        backtrace=False,
        diagnose=False,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level:<7}</level> | <cyan>{name}:{line}</cyan> | {message}",
    )
    log_dir = Path(settings.tsunagi_log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    logger.add(
        log_dir / "tsunagi.log",
        rotation="20 MB",
        retention="30 days",
        encoding="utf-8",
        level=settings.tsunagi_log_level,
        enqueue=True,
        backtrace=False,
        diagnose=False,
    )
