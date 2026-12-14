"""Rolling backups of the game, one per round, and restoring from them.

What this module owns:
* :class:`RoundBackups`, a store listener. Whenever ``game/state.round`` changes (a new round starts,
  or the quest restarts at round 1) it writes the whole store to
  ``<save dir>/history/<save stem>-<YYYYmmdd-HHMMSS-micro>-r<round>.json`` and keeps only the newest ``keep``
  files for that save. A backup has the same format as the save file, so restoring is a file copy.
* :func:`restore`, used by ``python -m hqgm --restore <file>`` before the server starts.
* :func:`list_backups`, used by ``python -m hqgm --list-backups``.
* :func:`unreadable_advice`, what to tell Dave when a save cannot be read (issue #114): the newest backup and the
  command that restores it.

What it does not own: the live save file itself (``hqgm.store``) and any rules about what a round is.
It only watches the ``round`` field the board (and later the rules code) writes.

Restoring while the server is running is not supported on purpose: the server holds the store in
memory and would overwrite the restored file on its next write. Stop the server, restore, start again.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .store import Doc, DocStore, write_json_atomic

log = logging.getLogger("hqgm.backups")

KEEP = 50


def history_dir(save_path: Path) -> Path:
    return save_path.parent / "history"


def _stamp() -> str:
    # Local time reads naturally in a file browser. Fixed width, so file names sort chronologically.
    # Microseconds keep two backups in the same second (a quest restart right after a round) apart.
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def list_backups(save_path: Path) -> list[Path]:
    """Backups for this save file, oldest first (the timestamp in the name sorts chronologically)."""
    d = history_dir(save_path)
    if not d.exists():
        return []
    return sorted(d.glob(f"{save_path.stem}-*.json"))


def unreadable_advice(save_path: Path, slug: str | None = None) -> str:
    """How to get a save back that cannot be read (hqgm.store.SaveUnreadable, issue #114): the command that
    restores its newest round backup, or, with none, where the file is. ``slug``: the campaign slot it is in
    (None: a ``--save`` file)."""
    # Round backups only: a -prerestore copy is whatever the save was before a restore, maybe this very file.
    files = [f for f in list_backups(save_path) if not f.stem.endswith("-prerestore")]
    where = f"--campaign {slug}" if slug else f"--save {save_path}"
    if not files:
        return (f"It has no round backups. The file was left as it is, so it can be repaired by hand: {save_path}")
    return (f"The file was left as it is. To go back to its newest round backup, stop the server and run: "
            f"python -m hqgm {where} --restore {files[-1].name}")


class RoundBackups:
    """Store listener that snapshots the store at the start of every round.

    ``last_round`` starts from whatever was loaded, so restarting the server does not write a backup
    for the round already in progress. The first time ``game/state`` appears (a brand new game) counts
    as a round start, so round 1 of every quest gets a backup too.
    """

    def __init__(self, store: DocStore, keep: int = KEEP):
        self.store = store
        self.keep = keep
        self._follow()

    def _follow(self) -> None:
        """Take the round from the save now open, so opening it (at start, or switching campaigns) is no new
        round: the next backup is the next real round start, written into that save's own history folder."""
        state = self.store.get("game/state")
        self.last_round: Any = state.data.get("round") if state else None
        self.save_path = self.store.save_path

    async def __call__(self, path: str, doc: Doc | None) -> None:
        if path != "game/state" or self.store.save_path is None:
            return
        if self.store.save_path != self.save_path:      # another campaign was opened (DocStore.switch)
            self._follow()
            return
        if doc is None:
            return
        rnd = doc.data.get("round")
        if rnd == self.last_round:
            return
        self.last_round = rnd
        self.write(f"r{rnd}")

    def write(self, label: str) -> Path | None:
        """Write one backup now and prune old ones. Returns the file written."""
        save = self.store.save_path
        if save is None:
            return None
        target = history_dir(save) / f"{save.stem}-{_stamp()}-{label}.json"
        while target.exists():   # coarse clock on some systems: wait for the stamp to move on
            target = history_dir(save) / f"{save.stem}-{_stamp()}-{label}.json"
        write_json_atomic(target, self.store.snapshot())
        log.info("backup %s", target.name)
        for old in list_backups(save)[:-self.keep]:
            old.unlink(missing_ok=True)
        return target


def resolve_backup(name: str | Path, save_path: Path) -> Path:
    """Accept a full path, or a bare file name that lives in the history folder."""
    p = Path(name)
    if p.exists():
        return p
    q = history_dir(save_path) / p.name
    if q.exists():
        return q
    raise FileNotFoundError(f"no backup {name!s} (looked in {history_dir(save_path)})")


def restore(backup: Path, save_path: Path) -> Path | None:
    """Make ``backup`` the current save. Returns the safety copy of the old save, if there was one.

    The current save is first copied into the history folder as ``...-prerestore.json`` so a restore
    can itself be undone. ``game/state.rev`` is moved past both the old and the backup rev and ``by`` is
    set to ``"restore"``: a board tab left open across the restart then accepts the restored state
    instead of mistaking it for an old echo of its own writes (board.js ignores ``by == "board"``
    updates whose rev is not newer than its own).
    """
    payload = json.loads(backup.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("docs"), dict):
        raise ValueError(f"{backup} is not a save file (no 'docs' object)")

    old_rev = 0
    safety: Path | None = None
    if save_path.exists():
        # The safety copy is the file byte for byte: restoring is how an unreadable save is fixed (issue #114), so
        # the old save must not need to parse. Its rev is read when it can be.
        safety = history_dir(save_path) / f"{save_path.stem}-{_stamp()}-prerestore.json"
        safety.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(save_path, safety)
        try:
            current = json.loads(save_path.read_text(encoding="utf-8"))
            old_rev = int(((current.get("docs", {}).get("game/state") or {}).get("data") or {}).get("rev") or 0)
        except (ValueError, TypeError, AttributeError):
            pass

    state = payload["docs"].get("game/state")
    if state and isinstance(state.get("data"), dict):
        state["data"]["rev"] = max(old_rev, int(state["data"].get("rev") or 0)) + 1
        state["data"]["by"] = "restore"
    payload["restoredFrom"] = backup.name
    write_json_atomic(save_path, payload)
    return safety
