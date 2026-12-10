"""Run the server: python -m clicker_server --db data/server.sqlite"""

import argparse

import uvicorn

from .app import create_app


def main() -> None:
    parser = argparse.ArgumentParser(description="Social game server")
    parser.add_argument("--db", default="data/server.sqlite", help="SQLite database file")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--web", default=None, help="folder with the built web pages (default: web/dist)")
    args = parser.parse_args()
    from pathlib import Path
    Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"web_dir": args.web} if args.web else {}
    uvicorn.run(create_app(args.db, **kwargs), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
