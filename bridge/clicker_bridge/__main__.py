"""Run the bridge: python -m clicker_bridge --port COM3 --server ws://localhost:8000/ws/bridge"""

import argparse
import asyncio
import logging
import uuid
from pathlib import Path

import serial

from .runner import BridgeRunner


def open_port(name: str, baud: int) -> serial.Serial:
    # Opening the USB serial port of an ESP32-C3 can toggle DTR/RTS, which resets the board.
    # Disable both before opening so the master keeps running.
    port = serial.Serial()
    port.port = name
    port.baudrate = baud
    port.timeout = 0.5
    port.dtr = False
    port.rts = False
    port.open()
    return port


def load_bridge_id(directory: Path) -> str:
    path = directory / "bridge_id"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()
    bridge_id = str(uuid.uuid4())
    path.write_text(bridge_id, encoding="utf-8")
    return bridge_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Bridge between the master (USB) and the server")
    parser.add_argument("--port", required=True, help="serial port of the master, for example COM3 or /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--server", default="ws://localhost:8000/ws/bridge")
    parser.add_argument("--data-dir", default="data/bridge", help="holds the queue and the bridge id")
    parser.add_argument("--name", default="")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    directory = Path(args.data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    runner = BridgeRunner(open_port(args.port, args.baud), args.server, directory / "queue.sqlite",
                          load_bridge_id(directory), args.name)

    async def run() -> None:
        stop = asyncio.Event()
        await runner.run(stop)

    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
