# Social game

A web-based system for running party and quiz games with 30+ participants, each holding a
wireless button box ("clicker"). Clickers talk over ESP-NOW to a receiver ("master") on USB.
A small program, the **bridge**, forwards the presses to the **server**, which runs the games
and drives the screens.

```
clicker --ESP-NOW--> master --USB serial--> bridge --WebSocket--> server --> screens
```

The firmware lives in a separate repository: `espnow-wireless-buttons`.

## Layout

| Path | Contents |
| --- | --- |
| `bridge/` | USB-to-server bridge with a durable on-disk queue |
| `server/` | Server: database, ingest of clicker events |
| `tools/clicker_sim/` | Deterministic simulator of a master and many clickers |
| `web/` | The admin pages (Svelte + Vite); built into `web/dist`, which the server serves |
| `docs/` | Public documentation, start with [docs/protocol.md](docs/protocol.md) |
| `tests/` | pytest suite |

## Development

Requires Python 3.11 or newer.

```
python -m venv .venv
.venv\Scripts\activate        # Windows; use `source .venv/bin/activate` elsewhere
pip install -e ".[dev]"
python -m pytest
```

The browser tests (`tests/test_admin_page_e2e.py`) need Playwright and the built pages, and are skipped
otherwise:

```
pip install playwright
python -m playwright install chromium
cd web && npm install && npm run build
```

## Running

Start the server, then the bridge with the master plugged in (the port is `COM3` on Windows,
`/dev/ttyACM0` on Linux):

```
python -m clicker_server --db data/server.sqlite
python -m clicker_bridge --port COM3 --server ws://localhost:8000/ws/bridge
```

The bridge keeps its queue and its id in `data/bridge/`. Events arrive in the `events` table of
the server database. `python -m clicker_server.report` shows what is stored.

Open `http://localhost:8000/` for the admin page. The pages are served from `web/dist`, so run
`npm run build` in `web/` first (Node.js is only needed for building, not for running the server).
For development, `npm run dev` in `web/` serves the pages on port 5173 and proxies to the server.

The API is documented by the server itself at `http://localhost:8000/docs`.
