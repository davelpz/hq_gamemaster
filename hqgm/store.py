"""Document store for the HeroQuest game server.

This is a deliberately small, in-memory JSON document store with the same semantics the claude.ai
artifact database gave the original board, so the ported board and the existing Zargon procedures
keep working unchanged:

* Documents live at slash paths such as ``game/state``, ``zargon/quest1`` and ``zargon/deck``.
* Every document has an integer ``version`` that goes up by one on every write.
* ``set`` replaces a document. ``merge`` deep-merges a patch into it:
    - dicts merge recursively, so keys you leave out keep their old values;
    - lists and scalars replace wholesale;
    - a value of ``{"__delete__": true}`` removes that key.
* Both accept ``if_version``. A mismatch raises :class:`VersionConflict` (the old HTTP 409).
* Listeners are called after every successful write, which is how browser tabs get live updates.
* The whole store is saved to one JSON file after each write (atomic replace), and reloaded on start.

Rules (who may move where, dice, reveals) are NOT in here. They belong in ``hqgm.rules`` from
milestone M3 on. See docs/DESIGN.md.
"""

from __future__ import annotations

import asyncio
import copy
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger("hqgm.store")

DELETE = "__delete__"

Listener = Callable[[str, "Doc | None"], Awaitable[None]]


class VersionConflict(Exception):
    """Raised when ``if_version`` does not match the stored version."""

    def __init__(self, path: str, expected: int, actual: int):
        super().__init__(f"version conflict on {path}: expected {expected}, current is {actual}")
        self.path = path
        self.expected = expected
        self.actual = actual


@dataclass
class Doc:
    """One stored document."""

    data: dict[str, Any]
    version: int = 0
    updated_at: float = field(default_factory=time.time)

    def to_wire(self, path: str) -> dict[str, Any]:
        """Shape used by the WebSocket protocol and the MCP tools."""
        return {"path": path, "exists": True, "version": self.version, "data": self.data}


def deep_merge(dst: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Merge ``patch`` into ``dst`` in place and return ``dst``.

    Matches the artifact database: objects merge key by key, arrays replace, and
    ``{"__delete__": True}`` deletes the key.
    """
    for key, value in patch.items():
        if isinstance(value, dict) and value.get(DELETE) is True:
            dst.pop(key, None)
        elif isinstance(value, dict) and isinstance(dst.get(key), dict):
            deep_merge(dst[key], value)
        else:
            dst[key] = copy.deepcopy(value)
    return dst


REPLACE_TRIES = 12              # about half a second of retries (REPLACE_WAIT each)
REPLACE_WAIT = 0.04


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON to ``path`` through a temp file and an atomic rename, so a crash mid-write
    never leaves a half-written save behind.

    On Windows the rename is refused (PermissionError) while another program has the save file open: an
    antivirus scan of the file just written, the search indexer, an editor. That lasts a moment, so the rename
    is retried for about half a second before the error is raised (playtest, 2 Dec 2026)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    for attempt in range(REPLACE_TRIES):
        try:
            os.replace(tmp, path)   # atomic on Windows and POSIX
            return
        except PermissionError:
            if attempt == REPLACE_TRIES - 1:
                raise
            time.sleep(REPLACE_WAIT)


def _strip_deletes(value: Any) -> Any:
    """Remove ``__delete__`` markers from data that is written with ``set`` (nothing to delete there)."""
    if isinstance(value, dict):
        return {k: _strip_deletes(v) for k, v in value.items() if not (isinstance(v, dict) and v.get(DELETE) is True)}
    if isinstance(value, list):
        return [_strip_deletes(v) for v in value]
    return value


class DocStore:
    """Async-safe document store with change listeners and file persistence."""

    def __init__(self, save_path: Path | None = None):
        self._docs: dict[str, Doc] = {}
        self._lock = asyncio.Lock()
        self._listeners: list[Listener] = []
        self._save_path = save_path

    # ----- persistence -----

    def load(self) -> bool:
        """Load the save file if it exists. Returns True when something was loaded."""
        if not self._save_path or not self._save_path.exists():
            return False
        raw = json.loads(self._save_path.read_text(encoding="utf-8"))
        self._docs = {p: Doc(d["data"], d["version"], d.get("updatedAt", time.time())) for p, d in raw["docs"].items()}
        return True

    @property
    def save_path(self) -> Path | None:
        return self._save_path

    def snapshot(self) -> dict[str, Any]:
        """The whole store in save-file format. Used by the save file itself and by round backups
        (hqgm.backups), so a backup can be restored simply by copying it over the save file."""
        return {
            "format": 1,
            "savedAt": time.time(),
            "docs": {p: {"data": d.data, "version": d.version, "updatedAt": d.updated_at} for p, d in self._docs.items()},
        }

    def _save(self) -> None:
        """Write the store to the save file. A save that still fails after the retries is logged, not raised:
        the write has already happened in memory, which is the game's real state, so the action must still
        succeed and every board must still hear about it (before 2 Dec 2026 the error failed the action after
        the change was made, so a hero's move stopped halfway and the boards never got the update). The next
        write saves everything again."""
        if not self._save_path:
            return
        try:
            write_json_atomic(self._save_path, self.snapshot())
        except OSError as e:
            log.warning("Could not save %s (will try again on the next change): %s", self._save_path, e)

    # ----- listeners -----

    def add_listener(self, fn: Listener) -> None:
        self._listeners.append(fn)

    async def _notify(self, path: str) -> None:
        doc = self._docs.get(path)
        for fn in list(self._listeners):
            try:
                await fn(path, doc)
            except Exception:  # a broken socket must never break a write
                pass

    # ----- reads -----

    def get(self, path: str) -> Doc | None:
        """Return the stored document (not a copy: callers must not mutate it)."""
        return self._docs.get(path)

    def get_copy(self, path: str) -> dict[str, Any] | None:
        doc = self._docs.get(path)
        return copy.deepcopy(doc.data) if doc else None

    def paths(self) -> list[str]:
        return sorted(self._docs)

    # ----- writes -----

    def _check(self, path: str, if_version: int | None) -> Doc | None:
        current = self._docs.get(path)
        if if_version is not None:
            actual = current.version if current else 0
            if actual != if_version:
                raise VersionConflict(path, if_version, actual)
        return current

    async def set(self, path: str, data: Mapping[str, Any], if_version: int | None = None) -> Doc:
        """Replace a document. Creates it when missing. ``data`` may be a TypedDict (hqgm.rules.schema)."""
        async with self._lock:
            current = self._check(path, if_version)
            doc = Doc(_strip_deletes(copy.deepcopy(data)), (current.version if current else 0) + 1)
            self._docs[path] = doc
            self._save()
        await self._notify(path)
        return doc

    async def merge(self, path: str, patch: dict[str, Any], if_version: int | None = None,
                    transform: Callable[[dict[str, Any], dict[str, Any]], None] | None = None) -> Doc:
        """Deep-merge ``patch`` into a document. Creates it when missing.

        ``transform(old_data, merged_data)`` may adjust the merged result before it is stored
        (used by the MCP layer to bump ``rev`` and stamp ``by`` on ``game/state``).
        """
        async with self._lock:
            current = self._check(path, if_version)
            old = current.data if current else {}
            merged = deep_merge(copy.deepcopy(old), patch)
            if transform:
                transform(old, merged)
            doc = Doc(merged, (current.version if current else 0) + 1)
            self._docs[path] = doc
            self._save()
        await self._notify(path)
        return doc

    async def delete(self, path: str) -> None:
        async with self._lock:
            self._docs.pop(path, None)
            self._save()
        await self._notify(path)
