"""FastAPI application: the WebSocket endpoint for bridges (docs/protocol.md, hop 3) and the API."""

from __future__ import annotations

import asyncio
import contextlib
import time
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from . import db
from .api import create_router
from .games import DEFAULT_GAMES_DIR, GameRegistry
from .hub import Hub, Watchers
from .ingest import BridgeSession
from . import play


def server_now_us() -> int:
    return time.time_ns() // 1000


DEFAULT_WEB_DIR = Path(__file__).resolve().parents[2] / "web" / "dist"


def create_app(db_path: str | Path, *, durable: bool = True, now_us=server_now_us,
               web_dir: str | Path | None = DEFAULT_WEB_DIR,
               games_dir: str | Path | None = DEFAULT_GAMES_DIR) -> FastAPI:
    conn = db.connect(db_path, durable=durable)
    hub = Hub()
    watchers = Watchers()
    registry = GameRegistry(games_dir)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        watchers.attach_loop()
        pump = asyncio.create_task(watchers.pump(lambda sid: play.state(conn, registry, sid, now_us())))
        try:
            yield
        finally:
            pump.cancel()

    app = FastAPI(title="Social game server", lifespan=lifespan)
    app.state.conn = conn
    app.state.hub = hub
    app.state.watchers = watchers
    app.state.registry = registry
    app.include_router(create_router(conn, hub, now_us, registry, watchers.notify))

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
                if msg.get("t") == "line":
                    watchers.notify()          # new button events: screens refresh
        except WebSocketDisconnect:
            pass
        finally:
            send_task.cancel()
            hub.unregister(outbox)

    @app.websocket("/ws/session/{session_id}")
    async def session_socket(ws: WebSocket, session_id: str) -> None:
        """Live state of a session for screens and the leader's pages. Read only: commands are
        sent over the HTTP API."""
        try:
            first = play.state(conn, registry, session_id, now_us())
        except play.NotFound:
            await ws.close(code=4404)
            return
        await ws.accept()
        mailbox = watchers.register(session_id)

        async def sender() -> None:
            await ws.send_json(first)
            while True:
                await ws.send_json(await mailbox.get())

        send_task = asyncio.create_task(sender())
        try:
            while True:
                await ws.receive_text()        # nothing is expected; this notices a closed connection
        except WebSocketDisconnect:
            pass
        finally:
            send_task.cancel()
            watchers.unregister(session_id, mailbox)

    if web_dir is not None and Path(web_dir).is_dir():      # the built pages; mounted last so /api and /ws win
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")

    return app
