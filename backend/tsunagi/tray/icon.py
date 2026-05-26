"""System tray icon — opens browser windows, shows status, exit cleanly."""
from __future__ import annotations

import threading
import webbrowser
from typing import Callable

from loguru import logger

try:
    import pystray
    from PIL import Image, ImageDraw

    HAS_TRAY = True
except Exception:
    HAS_TRAY = False


def _make_icon_image() -> "Image.Image":
    img = Image.new("RGB", (64, 64), color=(20, 30, 60))
    d = ImageDraw.Draw(img)
    d.rectangle([8, 38, 18, 56], fill=(80, 200, 120))
    d.rectangle([22, 28, 32, 56], fill=(80, 200, 120))
    d.rectangle([36, 18, 46, 56], fill=(80, 200, 120))
    d.rectangle([50, 8, 60, 56], fill=(80, 200, 120))
    return img


def run_tray(
    api_host: str,
    api_port: int,
    on_exit: Callable[[], None],
) -> None:
    if not HAS_TRAY:
        logger.warning("pystray not available; tray disabled")
        return

    base = f"http://{api_host}:{api_port}"

    def open_window(_, __, path: str) -> None:
        webbrowser.open(f"{base}{path}")

    def exit_app(icon: "pystray.Icon", _) -> None:
        try:
            on_exit()
        finally:
            icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("本番を開く", lambda i, m: open_window(i, m, "/live")),
        pystray.MenuItem("レコメンド", lambda i, m: open_window(i, m, "/recommend")),
        pystray.MenuItem("シミュレーション", lambda i, m: open_window(i, m, "/simulation")),
        pystray.MenuItem("デモを開く", lambda i, m: open_window(i, m, "/demo")),
        pystray.MenuItem("最適化", lambda i, m: open_window(i, m, "/optimize")),
        pystray.MenuItem("設定", lambda i, m: open_window(i, m, "/settings")),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("停止して終了", exit_app),
    )

    icon = pystray.Icon("tsunagi-stock", _make_icon_image(), "TSUNAGI-STOCK", menu)
    icon.run()


def run_tray_in_thread(api_host: str, api_port: int, on_exit: Callable[[], None]) -> threading.Thread:
    t = threading.Thread(target=run_tray, args=(api_host, api_port, on_exit), daemon=True)
    t.start()
    return t
