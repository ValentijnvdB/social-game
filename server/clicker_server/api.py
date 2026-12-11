"""HTTP API for the session leader's pages: sessions, participants, clickers, pairing.

There are no accounts yet (decision B20). All handlers are `async def` on purpose: they then run
on the event loop thread, like the WebSocket handlers, so the shared SQLite connection is
never used by two threads at once.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import play, sessions
from .games import GameRegistry
from .hub import Hub
from .ingest import led_command


class NewSession(BaseModel):
    name: str


class SessionChange(BaseModel):
    hide_presses: bool | None = None


class NewParticipant(BaseModel):
    name: str


class ParticipantChange(BaseModel):
    name: str | None = None
    status: str | None = None


class AssignClicker(BaseModel):
    mac: str


class ClickerNumber(BaseModel):
    number: int | None


class ButtonMap(BaseModel):
    map: list[int] | None


class StartRun(BaseModel):
    game_id: str


class RunCommand(BaseModel):
    cmd: str                       # next, prev, clear or end
    page: int | None = None        # the page the leader saw (next, prev)
    action_id: str | None = None   # the action the leader saw (clear)


class DefectiveFlag(BaseModel):
    defective: bool


def create_router(conn: sqlite3.Connection, hub: Hub, now_us: Callable[[], int], registry: GameRegistry,
                  notify: Callable[[], None] = lambda: None) -> APIRouter:
    router = APIRouter(prefix="/api")

    def guard(fn):
        """Translate service errors to HTTP errors."""
        try:
            return fn()
        except (sessions.NotFound, play.NotFound) as exc:
            raise HTTPException(404, f"not found: {exc}")
        except (sessions.Conflict, play.Conflict) as exc:
            raise HTTPException(409, str(exc))
        except ValueError as exc:
            raise HTTPException(422, str(exc))
        finally:
            notify()                       # screens refresh after anything that may have changed

    def with_live_code(p: dict) -> dict:
        """Hide a pairing code that has expired."""
        code = p.get("open_code")
        if code:
            left = (code["expires_us"] - now_us()) / 1_000_000
            p["open_code"] = {"code": code["code"], "seconds_left": round(left, 1)} if left > 0 else None
        return p

    def led(mac: str | None, paired: bool) -> None:
        if mac:
            hub.broadcast(led_command(mac, paired=paired))

    @router.get("/sessions")
    async def list_sessions():
        return sessions.list_sessions(conn)

    @router.post("/sessions", status_code=201)
    async def create_session(body: NewSession):
        return guard(lambda: sessions.create_session(conn, body.name, now_us()))

    @router.get("/sessions/{session_id}")
    async def get_session(session_id: str):
        s = guard(lambda: sessions.get_session(conn, session_id))
        s["participants"] = [with_live_code(p) for p in s["participants"]]
        return s

    @router.patch("/sessions/{session_id}")
    async def change_session(session_id: str, body: SessionChange):
        return guard(lambda: sessions.update_session(conn, session_id, hide_presses=body.hide_presses))

    @router.post("/sessions/{session_id}/participants", status_code=201)
    async def add_participant(session_id: str, body: NewParticipant):
        return guard(lambda: sessions.add_participant(conn, session_id, body.name, now_us()))

    @router.patch("/participants/{participant_id}")
    async def change_participant(participant_id: str, body: ParticipantChange):
        before = guard(lambda: sessions.participant_view(conn, participant_id))
        p = guard(lambda: sessions.update_participant(conn, participant_id, now_us(), name=body.name, status=body.status))
        if before["clicker_mac"] and not p["clicker_mac"]:
            led(before["clicker_mac"], paired=False)       # stopped: the clicker is free again
        return with_live_code(p)

    @router.post("/participants/{participant_id}/pairing")
    async def start_pairing(participant_id: str):
        return guard(lambda: sessions.start_pairing(conn, participant_id, now_us()))

    @router.delete("/participants/{participant_id}/pairing", status_code=204)
    async def cancel_pairing(participant_id: str):
        guard(lambda: sessions.participant_view(conn, participant_id))
        sessions.cancel_pairing(conn, participant_id)

    @router.put("/participants/{participant_id}/clicker")
    async def assign_clicker(participant_id: str, body: AssignClicker):
        before = guard(lambda: sessions.participant_view(conn, participant_id))
        p = guard(lambda: sessions.assign_clicker(conn, participant_id, body.mac, now_us()))
        if before["clicker_mac"] and before["clicker_mac"] != body.mac:
            led(before["clicker_mac"], paired=False)
        led(body.mac, paired=True)
        return p

    @router.delete("/participants/{participant_id}/clicker")
    async def release_clicker(participant_id: str):
        before = guard(lambda: sessions.participant_view(conn, participant_id))
        p = guard(lambda: sessions.release_clicker(conn, participant_id, now_us()))
        led(before["clicker_mac"], paired=False)
        return p

    @router.get("/games")
    async def list_games():
        return registry.listing()

    @router.get("/sessions/{session_id}/play")
    async def get_play_state(session_id: str):
        return guard(lambda: play.state(conn, registry, session_id, now_us()))

    @router.post("/sessions/{session_id}/run", status_code=201)
    async def start_run(session_id: str, body: StartRun):
        guard(lambda: play.start_run(conn, registry, session_id, body.game_id, now_us()))
        return play.state(conn, registry, session_id, now_us())

    @router.post("/sessions/{session_id}/run/command")
    async def run_command(session_id: str, body: RunCommand):
        guard(lambda: play.command(conn, registry, session_id, body.cmd, now_us(), page=body.page, action_id=body.action_id))
        return play.state(conn, registry, session_id, now_us())

    @router.get("/status")
    async def status():
        return {"bridges": hub.count(), "server_time_us": now_us()}

    @router.get("/events/recent")
    async def recent_events(limit: int = 20):
        rows = sessions.recent_events(conn, max(1, min(limit, 200)))
        now = now_us()
        for r in rows:
            r["seconds_ago"] = round((now - r.pop("received_us")) / 1_000_000, 1)
        return rows

    @router.get("/clickers")
    async def list_clickers():
        return sessions.list_clickers(conn)

    @router.put("/clickers/{mac}/number")
    async def set_number(mac: str, body: ClickerNumber):
        guard(lambda: sessions.set_number(conn, mac, body.number))
        return {"mac": mac, "number": body.number}

    @router.put("/clickers/{mac}/button-map")
    async def set_button_map(mac: str, body: ButtonMap):
        guard(lambda: sessions.set_button_map(conn, mac, body.map))
        return {"mac": mac, "button_map": sessions.get_button_map(conn, mac) if body.map else None}

    @router.put("/clickers/{mac}/defective")
    async def set_defective(mac: str, body: DefectiveFlag):
        guard(lambda: sessions.set_defective(conn, mac, body.defective))
        return {"mac": mac, "defective": body.defective}

    return router
