from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from loguru import logger

from tsunagi.api.routes import (
    dev,
    orders,
    portfolios,
    real_account,
    recommend,
    simulation,
    snapshots,
    stock_lookup,
    stocks,
    system,
)
from tsunagi.api.ws.stream import get_hub
from tsunagi.engine.orchestrator import get_orchestrator


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("FastAPI lifespan: starting orchestrator")
    try:
        await get_orchestrator().start()
    except Exception as e:
        logger.warning(f"orchestrator start error (continuing): {e}")
    try:
        yield
    finally:
        logger.info("FastAPI lifespan: stopping orchestrator")
        try:
            await get_orchestrator().stop()
        except Exception as e:
            logger.warning(f"orchestrator stop error: {e}")


def _frontend_dist() -> Path | None:
    """Locate frontend/dist relative to this file's project root."""
    here = Path(__file__).resolve()
    for ancestor in here.parents:
        candidate = ancestor / "frontend" / "dist"
        if candidate.is_dir():
            return candidate
    return None


def create_app() -> FastAPI:
    app = FastAPI(title="TSUNAGI-STOCK", version="0.1.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(system.router, prefix="/api")
    app.include_router(portfolios.router, prefix="/api")
    app.include_router(stocks.router, prefix="/api")
    app.include_router(stock_lookup.router, prefix="/api")
    app.include_router(real_account.router, prefix="/api")
    app.include_router(orders.router, prefix="/api")
    app.include_router(snapshots.router, prefix="/api")
    app.include_router(simulation.router, prefix="/api")
    app.include_router(recommend.router, prefix="/api")
    app.include_router(dev.router, prefix="/api")

    @app.websocket("/ws/stream")
    async def ws_stream(ws: WebSocket) -> None:
        hub = get_hub()
        await hub.connect(ws)
        try:
            while True:
                await ws.receive_text()  # ignore client messages; broadcast-only model
        except WebSocketDisconnect:
            pass
        finally:
            await hub.disconnect(ws)

    dist = _frontend_dist()
    if dist is not None:
        index_html = dist / "index.html"
        app.mount(
            "/assets", StaticFiles(directory=dist / "assets"), name="frontend-assets"
        )

        @app.get("/{full_path:path}")
        async def spa_fallback(full_path: str) -> Response:
            # don't intercept API/WS paths
            if full_path.startswith("api/") or full_path.startswith("ws"):
                return Response(status_code=404)
            target = dist / full_path
            if full_path and target.is_file():
                return FileResponse(target)
            return FileResponse(index_html)
    else:
        logger.warning(
            "frontend/dist not found — UI will not be served. Run `npm run build` in frontend/."
        )

    return app
