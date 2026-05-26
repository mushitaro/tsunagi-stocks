"""OpenD auto-launch helper.

Detects whether OpenD is reachable on the configured host:port. If not,
locates the installed OpenD GUI executable and launches it with a hidden
window, then waits for the TCP port to come up.

Why GUI version (not the CLI `MoomooOpenD.exe`)?
- moomoo official skill explicitly says the CLI version must not be launched.
- The GUI version handles login + WebSocket setup automatically when the user
  has previously authenticated with "Remember me" (credentials live encrypted
  in `AppData.dat`).
- This module makes the GUI version run *headless* by hiding the window —
  giving the same "no clicks every day" experience as a true CLI daemon,
  while staying on moomoo's supported path.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

from loguru import logger

from tsunagi.config import get_settings


_PROC: subprocess.Popen | None = None


def _is_port_open(host: str, port: int, timeout: float = 1.5) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout)
    try:
        sock.connect((host, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def find_opend_exe() -> Path | None:
    """Return path to installed OpenD GUI exe, or None if not found.

    Search order (Windows):
      1. %APPDATA%\\moomoo_OpenD\\moomoo_OpenD.exe (default install path)
      2. environment variable TSUNAGI_OPEND_EXE
      3. common Program Files locations
    """
    explicit = os.environ.get("TSUNAGI_OPEND_EXE")
    if explicit and Path(explicit).is_file():
        return Path(explicit)

    candidates: list[Path] = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append(Path(appdata) / "moomoo_OpenD" / "moomoo_OpenD.exe")
    for prefix in ("C:/Program Files", "C:/Program Files (x86)"):
        candidates.append(Path(prefix) / "moomoo_OpenD" / "moomoo_OpenD.exe")

    for c in candidates:
        if c.is_file():
            return c
    return None


def is_running() -> bool:
    s = get_settings()
    return _is_port_open(s.futu_opend_host, s.futu_opend_port)


def launch_hidden(exe_path: Path | None = None) -> subprocess.Popen | None:
    """Launch the OpenD GUI with a hidden window. Idempotent.

    Returns the started process (or None if no exe found / already running).
    The process inherits no console window thanks to CREATE_NO_WINDOW.
    """
    global _PROC
    if is_running():
        logger.info("OpenD already reachable; not launching")
        return None

    exe = exe_path or find_opend_exe()
    if exe is None:
        logger.warning(
            "OpenD GUI exe not found. Set TSUNAGI_OPEND_EXE or install via /install-moomoo-opend."
        )
        return None

    logger.info(f"Launching OpenD GUI (hidden): {exe}")

    if sys.platform == "win32":
        # Hide the window via STARTUPINFO + CREATE_NO_WINDOW
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE  # SW_HIDE = 0
        creationflags = (
            subprocess.CREATE_NEW_PROCESS_GROUP
            | subprocess.DETACHED_PROCESS
        )
        _PROC = subprocess.Popen(
            [str(exe)],
            cwd=str(exe.parent),
            startupinfo=si,
            creationflags=creationflags,
            close_fds=True,
        )
    else:
        _PROC = subprocess.Popen([str(exe)], cwd=str(exe.parent))

    return _PROC


def wait_until_ready(timeout_seconds: float = 30.0, poll_interval: float = 1.0) -> bool:
    """Block until OpenD is reachable, or timeout. Returns True on success."""
    s = get_settings()
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if _is_port_open(s.futu_opend_host, s.futu_opend_port):
            logger.info(
                f"OpenD ready at {s.futu_opend_host}:{s.futu_opend_port}"
            )
            return True
        time.sleep(poll_interval)
    logger.warning(
        f"OpenD did not become reachable within {timeout_seconds}s"
    )
    return False


def ensure_running(wait_seconds: float = 30.0) -> bool:
    """High-level helper: launch if needed, wait for readiness."""
    if is_running():
        return True
    launch_hidden()
    return wait_until_ready(wait_seconds)
