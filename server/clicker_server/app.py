"""FastAPI application: the WebSocket endpoint for bridges (docs/protocol.md, hop 3) and the API."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import db
from .api import create_router
from .hub import Hub
from .ingest import BridgeSession


def server_now_us() -> int:
    return time.time_ns() // 1000


DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "dist"


def create_app(db_path: str | Path, *, durable: bool = True, now_us=server_now_us,
               web_dir: str | Path | None = DEFAULT_WEB_DIR) -> FastAPI:
    conn = db.connect(db_path, durable=durable)
    hub = Hub()
    app = FastAPI(title="Social game server")
    app.state.conn = conn
    app.state.hub = hub
    app.include_router(create_router(conn, hub, now_us))

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "schema_version": db.schema_version(conn)}

    @app.websocket("/ws/bridge")
    async def bridge_socket(ws: WebSocket) -> None:
        await ws.accept()
        session = BridgeSession(conn, now_us)
        outbox = hub.register()

        async def sender() -> None:
            while True:
                await ws.send_json(await outbox.get())

        send_task = asyncio.create_task(sender())
        try:
            while True:
                msg = await ws.receive_json()
                if not isinstance(msg, dict):
                    continue
                # handle() is synchronous and short, so handlers of several bridges never interleave.
                for reply in session.handle(msg):
                    outbox.put_nowait(reply)
        except WebSocketDisconnect:
            pass
        finally:
            send_task.cancel()
            hub.unregister(outbox)

    if web_dir is not None and Path(web_dir).is_dir():      # the built pages; mounted last so /api and /ws win
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
