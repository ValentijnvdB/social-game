"""The real bridge runner against the real server over a real WebSocket, with a fake serial port."""

import asyncio
import json
import queue
import socket
import threading
import time

import uvicorn
from starlette.testclient import TestClient

from clicker_bridge.runner import BridgeRunner
from clicker_server.app import create_app


class FakeSerial:
    """Stands in for the USB port: lines pushed by the test come out of readline()."""

    def __init__(self):
        self._in: queue.Queue[bytes] = queue.Queue()
        self.written: list[dict] = []

    def push(self, msg: dict) -> None:
        self._in.put((json.dumps(msg) + "\n").encode())

    def readline(self) -> bytes:
        try:
            return self._in.get(timeout=0.05)
        except queue.Empty:
            return b""

    def write(self, data: bytes) -> int:
        self.written.append(json.loads(data))
        return len(data)

    def close(self) -> None:
        pass


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def press(i: int) -> dict:
    return {"t": "press", "mboot": 7, "id": i, "mac": "AA:BB:CC:DD:EE:01", "boot": 5, "seq": i,
            "btn": 1 + i % 6, "ts": 1_000_000 + i * 1000, "stale": 0, "fw": 2}


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


class ServerThread:
    def __init__(self, db_path, port):
        self.app = create_app(db_path, durable=False)
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self):
        self.thread.start()
        assert wait_for(lambda: self.server.started)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(5)

    def count(self) -> int:
        return self.app.state.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_bridge_waits_for_a_late_server_and_delivers_everything(tmp_path):
    port = free_port()
    fake = FakeSerial()
    runner = BridgeRunner(fake, f"ws://127.0.0.1:{port}/ws/bridge", tmp_path / "q.sqlite", "bridge-1", durable=False)
    stop_flag = {}

    def run_bridge():
        async def go():
            stop_flag["stop"] = asyncio.Event()
            stop_flag["loop"] = asyncio.get_running_loop()
            await runner.run(stop_flag["stop"])
        asyncio.run(go())

    thread = threading.Thread(target=run_bridge, daemon=True)
    thread.start()
    try:
        for i in range(20):                            # the server is not running yet
            fake.push(press(i))
        assert wait_for(lambda: len([m for m in fake.written if m["t"] == "ack"]) >= 20)   # acked from disk

        server = ServerThread(tmp_path / "s.sqlite", port)
        server.start()
        try:
            assert wait_for(lambda: server.count() == 20, timeout=15)
            for i in range(20, 30):                    # and live afterwards
                fake.push(press(i))
            assert wait_for(lambda: server.count() == 30)
            assert wait_for(lambda: runner.bridge.queue.pending_count() == 0)
        finally:
            server.stop()
    finally:
        stop_flag["loop"].call_soon_threadsafe(stop_flag["stop"].set)
        thread.join(10)


def test_websocket_endpoint_protocol(tmp_path):
    app = create_app(tmp_path / "s.sqlite", durable=False)
    with TestClient(app) as client, client.websocket_connect("/ws/bridge") as ws:
        ws.send_json({"t": "hello_bridge", "bridge_id": "b1"})
        assert ws.receive_json() == {"t": "welcome"}
        ws.send_json({"t": "line", "qseq": 1, "line": press(1)})
        assert ws.receive_json() == {"t": "ack", "qseq": 1}
        ws.send_json({"t": "line", "qseq": 2, "line": press(1)})     # duplicate
        assert ws.receive_json() == {"t": "ack", "qseq": 2}
        ws.send_json({"t": "clock_req", "b0": 42})
        reply = ws.receive_json()
        assert reply["t"] == "clock_resp" and reply["b0"] == 42 and reply["s1"] > 0
    assert app.state.conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1
    assert client.get("/health").json()["ok"] is True
