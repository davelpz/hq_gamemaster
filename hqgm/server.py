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

Access rules for browsers (from milestone M4):
* Browsers cannot write any document. Every change is an ``act`` intent (hqgm.actions.ACTIONS: roll,
  step, undo, door, attack, defend, request, end turn, Body fix, new game) that the server checks
  against the rules and applies.
* Browsers may read ``game/state`` and ``zargon/deck`` with ``remaining`` hidden. They cannot read the
  quest map ``zargon/questN`` (since M3): reveals happen on the server, and the public part of the map
  (name, goal, stairs, rock) is in ``game/state.board``.
* ``/api/tts`` turns text the board sends into speech (hqgm.tts). It reads no document: the board only
  sends text it already shows, so it cannot be used to hear anything secret.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from pathlib import Path
from typing import Any, cast

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import actions, migrations, roster, tts
from . import cards as cardmod
from . import deck as deckmod
from .backups import RoundBackups
from .mcp_tools import build_mcp
from .rules import Illegal
from .rules.options import hero_options
from .rules.schema import GameState
from .store import Doc, DocStore, VersionConflict


class BoardFiles(StaticFiles):
    """The board's own files (css/, js/, cards/) with ``Cache-Control: no-cache``.

    Without it a browser may keep using an old board.css or board.js after an update, even on reload
    (playtest, 29 Nov 2026: the armory filters looked unchanged). ``no-cache`` still lets the browser keep
    a copy; it only asks the server first, and an unchanged file comes back as a cheap 304.
    """

    def file_response(self, *args: Any, **kwargs: Any):  # type: ignore[override]
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp

log = logging.getLogger("hqgm")

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
DATA = ROOT / "data"
SAVES = ROOT / "saves"

BROWSER_WRITABLE: set[str] = set()   # M4: nothing; browsers send intents (op "act") instead
BROWSER_READABLE = {"game/state", "zargon/deck", "campaign"}   # campaign: gold and kit, nothing secret


def browser_view(path: str, doc: Doc | None) -> dict[str, Any] | None:
    """What a browser may see of a document, or None when it may not read it at all.

    game/state goes out with ``options`` added: what the players may do right now, worked out by the server
    from game/state alone (hqgm.rules.options; issue #7). It is not stored.
    """
    if path == "game/state":
        return with_options(doc.data) if doc else None
    if path == "campaign":
        return doc.data if doc else None
    if path == "zargon/deck":
        # The board flips up new draws itself; what is left in the deck stays secret.
        return {"quest": doc.data.get("quest"), "drawn": doc.data.get("drawn", [])} if doc else None
    return None


def with_options(state: dict[str, Any]) -> dict[str, Any]:
    """game/state plus ``options`` for the board. A failure here must not cost the players their board:
    it is logged and the board gets ``options: null`` (it then offers no moves until the next update)."""
    try:
        opts = hero_options(cast(GameState, state))
    except Exception:
        log.exception("hero_options failed; sending game/state without options")
        opts = None
    return {**state, "options": opts}


def browser_may_read(path: str) -> bool:
    return path in BROWSER_READABLE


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
    """First run (no save file): Quest 1, a full Treasure deck and the starting game/state."""
    await store.set("zargon/deck", deckmod.new_deck(1))
    await actions.act(store, "new_game", {"quest": 1})
    log.info("seeded zargon/quest1, zargon/deck and game/state")


def create_app(save_file: Path | None = None, speaker: tts.Speaker | None = None) -> FastAPI:
    store = DocStore(save_file or (SAVES / "session.json"))
    voice = speaker or tts.Speaker()
    hub = Hub()
    store.add_listener(hub.broadcast)
    mcp = build_mcp(store, DATA / "cards.json")
    # The SDK builds a tiny Starlette app with one route at /mcp. We lift that route into our own
    # router (a Mount would answer only /mcp/ and send a bare /mcp to the static files).
    mcp_app = mcp.streamable_http_app(streamable_http_path="/mcp")

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        loaded = store.load()
        # Registered after load (so the round in progress gets no duplicate backup) but before seeding
        # (so a brand new game gets its round 1 backup).
        store.add_listener(RoundBackups(store))
        if not loaded:
            await seed(store)
        else:
            for line in await migrations.migrate_store(store):
                log.info("migrated %s", line)
        why = voice.unavailable_reason()
        if why:
            log.info("server voice off (the board uses the browser's voice): %s", why)
        else:
            gone = await asyncio.to_thread(voice.prune)
            log.info("server voice ready%s", f"; pruned {gone} old clips" if gone else "")
        async with mcp.session_manager.run():   # the MCP transport needs its task group running
            yield

    app = FastAPI(title="HeroQuest Table", lifespan=lifespan)
    app.state.store = store

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})

    @app.get("/api/armory")
    async def armory() -> JSONResponse:
        """The armory deck for the board's shop screen (public card data: name, cost, slot, dice, who may use it).
        One entry per card name (the earliest printing)."""
        seen: dict[str, dict[str, Any]] = {}
        for c in cardmod.all_cards().get("armory", []):
            if c["name"] not in seen and cardmod.in_play(c):     # 2021 base game only for now
                seen[c["name"]] = {k: c.get(k) for k in ("name", "cost", "slot", "attack", "defendBonus", "notFor",
                                                         "notWith", "diagonal", "ranged", "thrown", "text", "year")}
        return JSONResponse(sorted(seen.values(), key=lambda c: (c["slot"] != "weapon", c["slot"], c["cost"] or 0)))

    @app.get("/api/roster")
    async def roster_api() -> JSONResponse:
        """Heroes and monster types for the board to draw and label figures (hqgm.roster.public_catalog):
        names, token colors and letters, spell schools, abilities. Public card facts only."""
        return JSONResponse(roster.public_catalog(), headers={"Cache-Control": "no-cache"})

    @app.get("/api/tts/status")
    async def tts_status() -> JSONResponse:
        """Whether the server can speak (hqgm.tts). The board asks once at load; when it cannot, the board
        uses the browser's own voice instead."""
        why = voice.unavailable_reason()
        return JSONResponse({"ok": why is None, "roles": voice.roles(), "why": why}, headers={"Cache-Control": "no-cache"})

    @app.get("/api/tts")
    async def tts_clip(role: str = "callout", text: str = "") -> Response:
        """One spoken clip as WAV. The clip for the same text and voice settings never changes (the cache key
        holds the settings), so the browser may keep it a day. Made in a worker thread: the game's event loop
        never waits on the speech engine."""
        try:
            data = await asyncio.to_thread(voice.clip, role, text)
        except tts.VoiceError as e:
            return JSONResponse({"ok": False, "error": e.code, "message": str(e)}, status_code=400)
        except RuntimeError as e:
            return JSONResponse({"ok": False, "error": "voice-unavailable", "message": str(e)}, status_code=503)
        except Exception as e:   # the engine choked on this text: the board says it in the browser's voice
            log.exception("could not speak %r", text[:80])
            return JSONResponse({"ok": False, "error": "voice-failed", "message": str(e)}, status_code=500)
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "max-age=86400"})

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
                await reply(ws, {"op": "err", "id": rid, "code": "permission-denied",
                                 "message": f"cannot write {path}: browsers send intents (op \"act\") since M4"})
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
        elif op == "act":
            try:
                doc = await actions.act(store, str(msg.get("action")), msg)
            except Illegal as e:
                await reply(ws, {"op": "err", "id": rid, "code": "illegal", "message": str(e)})
                return
            except VersionConflict as e:
                await reply(ws, {"op": "err", "id": rid, "code": "conflict", "message": str(e), "version": e.actual})
                return
            except Exception as e:
                # A bug in a handler or the rules (issue #72). Before, the exception closed the socket and the
                # board waited for this reply forever. Log it for Dave, answer the board, keep the socket open.
                # game/state is written last, so a failure leaves it as it was (zargon/deck may already have
                # changed; one write path is issue #73).
                log.exception("action %r failed", msg.get("action"))
                await reply(ws, {"op": "err", "id": rid, "code": "server-error",
                                 "message": f"{type(e).__name__}: {e}"})
                return
            # The new public state comes back in the reply, so the board can carry on without waiting
            # for the pushed copy (which it ignores while it animates a move).
            await reply(ws, {"op": "ok", "id": rid, "version": doc.version, "data": browser_view("game/state", doc)})
        elif rid is not None:
            await reply(ws, {"op": "err", "id": rid, "code": "bad-op", "message": f"unknown op {op!r}"})

    app.router.routes.extend(mcp_app.routes)
    app.mount("/", BoardFiles(directory=WEB), name="web")   # css/, js/, cards/
    return app
