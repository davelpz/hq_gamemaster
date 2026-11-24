"""The game server: one Python process that serves the board, the live game store and the MCP tools.

    browser tab(s)  <-- WebSocket /ws -->  +------------------------------+
                                           |  hqgm.server (FastAPI)       |
    Claude Desktop  --> mcp-remote  -----> |  /mcp  MCP Streamable HTTP   |
    Claude Code     --> http transport --> |  DocStore (+ saves/*.json)   |
                                           +------------------------------+

Everything runs on one asyncio event loop, so there is no threading and no locking beyond the
store's own asyncio.Lock.

Store listeners registered here: the WebSocket hub (live board updates) and, after the save is
loaded, hqgm.backups.RoundBackups (one backup in saves/history/ per round).

Access rules for browsers (milestone M1, "compat mode"):
* Browsers may write only ``game/state``.
* Browsers may read ``game/state``, the quest map ``zargon/questN`` (the ported board still runs
  room reveals itself, exactly like the artifact did) and ``zargon/deck`` with ``remaining`` hidden.
  Quest notes are always stripped. Milestone M3 moves reveals to the server and closes this gap.
"""

from __future__ import annotations

import contextlib
import json
import logging
from pathlib import Path
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import deck as deckmod
from .backups import RoundBackups
from .mcp_tools import build_mcp
from .store import Doc, DocStore, VersionConflict

log = logging.getLogger("hqgm")

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DATA = ROOT / "data"
SAVES = ROOT / "saves"

BROWSER_WRITABLE = {"game/state"}
SECRET_QUEST_KEYS = {"notes", "_comment"}


def browser_view(path: str, doc: Doc | None) -> dict[str, Any] | None:
    """What a browser may see of a document, or None when it may not read it at all."""
    if path == "game/state":
        return doc.data if doc else None
    if path.startswith("zargon/quest"):
        return {k: v for k, v in doc.data.items() if k not in SECRET_QUEST_KEYS} if doc else None
    if path == "zargon/deck":
        return {"quest": doc.data.get("quest"), "drawn": doc.data.get("drawn", [])} if doc else None
    return None


def browser_may_read(path: str) -> bool:
    return path == "game/state" or path == "zargon/deck" or path.startswith("zargon/quest")


def wire(path: str, doc: Doc | None) -> dict[str, Any]:
    data = browser_view(path, doc)
    return {"op": "doc", "path": path, "exists": doc is not None, "version": doc.version if doc else 0, "data": data}


class Hub:
    """Tracks open browser sockets and which paths each one subscribed to."""

    def __init__(self) -> None:
        self.subs: dict[WebSocket, set[str]] = {}

    async def broadcast(self, path: str, doc: Doc | None) -> None:
        frame = json.dumps(wire(path, doc), ensure_ascii=False)
        for ws, paths in list(self.subs.items()):
            if path in paths:
                try:
                    await ws.send_text(frame)
                except Exception:
                    self.subs.pop(ws, None)


async def seed(store: DocStore) -> None:
    """First run (no save file): load Quest 1 and a full Treasure deck. The board creates game/state."""
    quest = json.loads((DATA / "quests" / "quest1.json").read_text(encoding="utf-8"))
    await store.set("zargon/quest1", quest)
    await store.set("zargon/deck", deckmod.new_deck(1))
    log.info("seeded zargon/quest1 and zargon/deck")


def create_app(save_file: Path | None = None) -> FastAPI:
    store = DocStore(save_file or (SAVES / "session.json"))
    hub = Hub()
    store.add_listener(hub.broadcast)
    mcp = build_mcp(store, DATA / "cards.json")
    # The SDK builds a tiny Starlette app with one route at /mcp. We lift that route into our own
    # router (a Mount would answer only /mcp/ and send a bare /mcp to the static files).
    mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp")

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        if not store.load():
            await seed(store)
        # Added after load so the round already in progress does not get a duplicate backup.
        store.add_listener(RoundBackups(store))
        async with mcp.session_manager.run():   # the MCP transport needs its task group running
            yield

    app = FastAPI(title="HeroQuest Table", lifespan=lifespan)
    app.state.store = store

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(WEB / "index.html")

    @app.get("/api/health")
    async def health() -> JSONResponse:
        return JSONResponse({"ok": True, "docs": {p: store.get(p).version for p in store.paths()}})

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket) -> None:
        await ws.accept()
        hub.subs[ws] = set()
        try:
            while True:
                try:
                    msg = json.loads(await ws.receive_text())
                except ValueError:
                    continue
                await handle(ws, msg)
        except WebSocketDisconnect:
            pass
        finally:
            hub.subs.pop(ws, None)

    async def reply(ws: WebSocket, frame: dict[str, Any]) -> None:
        await ws.send_text(json.dumps(frame, ensure_ascii=False))

    async def handle(ws: WebSocket, msg: dict[str, Any]) -> None:
        op, path, rid = msg.get("op"), msg.get("path", ""), msg.get("id")
        if op in ("sub", "get") and not browser_may_read(path):
            if rid is not None:
                await reply(ws, {"op": "err", "id": rid, "code": "permission-denied", "message": f"cannot read {path}"})
            return
        if op == "sub":
            hub.subs[ws].add(path)
            await reply(ws, wire(path, store.get(path)))
        elif op == "unsub":
            hub.subs[ws].discard(path)
        elif op == "get":
            w = wire(path, store.get(path))
            await reply(ws, {"op": "ok", "id": rid, "exists": w["exists"], "version": w["version"], "data": w["data"]})
        elif op in ("set", "merge"):
            if path not in BROWSER_WRITABLE:
                await reply(ws, {"op": "err", "id": rid, "code": "permission-denied", "message": f"cannot write {path}"})
                return
            data = msg.get("data") or {}
            try:
                if op == "set":
                    doc = await store.set(path, data, msg.get("ifVersion"))
                else:
                    doc = await store.merge(path, data, msg.get("ifVersion"))
            except VersionConflict as e:
                await reply(ws, {"op": "err", "id": rid, "code": "conflict", "message": str(e), "version": e.actual})
                return
            await reply(ws, {"op": "ok", "id": rid, "version": doc.version})
        elif rid is not None:
            await reply(ws, {"op": "err", "id": rid, "code": "bad-op", "message": f"unknown op {op!r}"})

    app.router.routes.extend(mcp_app.routes)
    app.mount("/", StaticFiles(directory=WEB), name="web")   # css/, js/, cards/
    return app
