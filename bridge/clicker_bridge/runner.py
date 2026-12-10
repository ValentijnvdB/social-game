"""Runs the bridge for real: a serial port on one side, a WebSocket to the server on the other.

All bridge logic runs on one asyncio event loop. The serial port is read in a thread, which
hands every line to the loop.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from pathlib import Path
from typing import Protocol

import websockets

from .core import Bridge
from .queue import DurableQueue

log = logging.getLogger("clicker_bridge")

TICK_S = 0.05
RECONNECT_MIN_S = 1.0
RECONNECT_MAX_S = 10.0


class SerialLike(Protocol):
    def readline(self) -> bytes: ...   # returns b"" on timeout
    def write(self, data: bytes) -> int: ...
    def close(self) -> None: ...


def monotonic_us() -> int:
    return time.monotonic_ns() // 1000


class BridgeRunner:
    def __init__(self, port: SerialLike, server_url: str, queue_path: str | Path, bridge_id: str,
                 name: str = "", *, durable: bool = True):
        self.port = port
        self.server_url = server_url
        self._out: asyncio.Queue | None = None          # messages for the current connection
        self._write_lock = threading.Lock()
        self._stop_reader = threading.Event()
        self.bridge = Bridge(
            DurableQueue(queue_path, durable=durable), bridge_id,
            send_master=self._write_master, send_server=self._send_server, now_us=monotonic_us, name=name,
        )

    # ---- plumbing ---------------------------------------------------------------------

    def _write_master(self, msg: dict) -> None:
        data = (json.dumps(msg, separators=(",", ":")) + "\n").encode()
        with self._write_lock:
            try:
                self.port.write(data)
            except Exception:                            # a failing port must not stop the bridge loop
                log.exception("writing to the master failed")

    def _send_server(self, msg: dict) -> None:
        if self._out is not None:
            self._out.put_nowait(msg)

    def _reader(self, loop: asyncio.AbstractEventLoop) -> None:
        while not self._stop_reader.is_set():
            try:
                raw = self.port.readline()
            except Exception:
                log.exception("reading from the master failed")
                time.sleep(1)
                continue
            if raw:
                loop.call_soon_threadsafe(self.bridge.on_master_line, raw.decode("utf-8", errors="replace").strip())

    # ---- main loop --------------------------------------------------------------------

    async def run(self, stop: asyncio.Event) -> None:
        loop = asyncio.get_running_loop()
        reader = threading.Thread(target=self._reader, args=(loop,), daemon=True, name="serial-reader")
        reader.start()
        ticker = asyncio.create_task(self._ticker(stop))
        delay = RECONNECT_MIN_S
        try:
            while not stop.is_set():
                connected_ok = await self._connect_once(stop)
                delay = RECONNECT_MIN_S if connected_ok else min(delay * 2, RECONNECT_MAX_S)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                except asyncio.TimeoutError:
                    pass
        finally:
            self._stop_reader.set()
            ticker.cancel()
            self.bridge.queue.close()

    async def _ticker(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            self.bridge.tick()
            await asyncio.sleep(TICK_S)

    async def _connect_once(self, stop: asyncio.Event) -> bool:
        """One connection. Returns True if the connection was established."""
        try:
            async with websockets.connect(self.server_url) as ws:
                log.info("connected to %s", self.server_url)
                self._out = asyncio.Queue()
                self.bridge.on_server_connected()
                sender = asyncio.create_task(self._sender(ws))
                receiver = asyncio.create_task(self._receiver(ws))
                stopper = asyncio.create_task(stop.wait())
                done, pending = await asyncio.wait({sender, receiver, stopper}, return_when=asyncio.FIRST_COMPLETED)
                for t in pending:
                    t.cancel()
                for t in done:
                    if t is not stopper and t.exception():
                        log.warning("connection ended: %s", t.exception())
                return True
        except (OSError, websockets.WebSocketException) as exc:
            log.warning("cannot reach the server: %s", exc)
            return False
        finally:
            self._out = None
            self.bridge.on_server_disconnected()

    async def _sender(self, ws) -> None:
        assert self._out is not None
        while True:
            msg = await self._out.get()
            await ws.send(json.dumps(msg, separators=(",", ":")))

    async def _receiver(self, ws) -> None:
        async for text in ws:
            try:
                msg = json.loads(text)
            except ValueError:
                continue
            if isinstance(msg, dict):
                self.bridge.on_server_message(msg)
