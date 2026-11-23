"""Start the HeroQuest table:  python -m hqgm  [--port 8765] [--open] [--save saves/session.json]"""

from __future__ import annotations

import argparse
import logging
import threading
import webbrowser
from pathlib import Path

import uvicorn

from .server import create_app


def main() -> None:
    ap = argparse.ArgumentParser(prog="hqgm", description="HeroQuest table: board + game store + MCP server")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (keep 127.0.0.1 unless you add auth)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--save", type=Path, default=None, help="save file (default saves/session.json)")
    ap.add_argument("--open", action="store_true", help="open the board in the default browser")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    url = f"http://{args.host}:{args.port}/"
    print(f"Board:      {url}   (owner view: {url}#zargon)")
    print(f"MCP:        {url}mcp")
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(args.save), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
