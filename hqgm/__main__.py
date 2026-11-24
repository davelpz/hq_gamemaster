"""Start the HeroQuest table:  python -m hqgm  [--port 8765] [--open] [--save saves/session.json]

Also the maintenance entry points for saves:
    python -m hqgm --list-backups            show the round backups in saves/history/
    python -m hqgm --restore <file> [--open] make a backup the current save, then start as usual

This module only parses arguments and starts uvicorn. The app lives in hqgm.server, backups in
hqgm.backups.
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from pathlib import Path

import uvicorn

from . import backups
from .server import SAVES, create_app


def main() -> None:
    ap = argparse.ArgumentParser(prog="hqgm", description="HeroQuest table: board + game store + MCP server")
    ap.add_argument("--host", default="127.0.0.1", help="bind address (keep 127.0.0.1 unless you add auth)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--save", type=Path, default=None, help="save file (default saves/session.json)")
    ap.add_argument("--open", action="store_true", help="open the board in the default browser")
    ap.add_argument("--restore", metavar="FILE", default=None,
                    help="restore a round backup (path, or a file name from saves/history/) before starting")
    ap.add_argument("--list-backups", action="store_true", help="list round backups for this save and exit")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    save = args.save or (SAVES / "session.json")

    if args.list_backups:
        files = backups.list_backups(save)
        if not files:
            print(f"No backups yet in {backups.history_dir(save)}")
        for f in files:
            print(f.name)
        return

    if args.restore:
        try:
            src = backups.resolve_backup(args.restore, save)
            safety = backups.restore(src, save)
        except (FileNotFoundError, ValueError) as e:
            sys.exit(f"restore failed: {e}")
        print(f"Restored {src.name} into {save}")
        if safety:
            print(f"The previous save was kept as {safety.name}")

    url = f"http://{args.host}:{args.port}/"
    print(f"Board:      {url}   (owner view: {url}#zargon)")
    print(f"MCP:        {url}mcp")
    if args.open:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(create_app(save), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
