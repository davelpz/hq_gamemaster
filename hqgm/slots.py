"""Campaign save slots: several campaigns saved side by side (issue #66).

    saves/campaigns.json                    the index: each slot's name, when it was made and last played,
                                            and which slot was played last ("last")
    saves/campaigns/<slug>/session.json     the slot's save (the whole store, hqgm.store)
    saves/campaigns/<slug>/history/         its round backups (hqgm.backups)
    saves/deleted/<slug>-<when>/            a deleted slot's folder, kept as a backup (issue #67)

What it owns: the index, making a slot (a unique folder name from the campaign's name), remembering the slot
played last, deleting a slot (its folder is moved aside, never removed), the public summary of a slot that the
Load screen shows (:func:`summary`), the quest editor's try-out slot (:meth:`Slots.try_out`), and the first start
after slots arrived, which moves the old ``saves/session.json`` and ``saves/history/`` into the first slot so
nothing is lost. An index that cannot be
read is set aside and rebuilt from the slot folders (issue #114).

What it does not own: opening a slot in the running server (hqgm.server switches the store to the slot's save
file and seeds or migrates it), the save format (hqgm.store) and the backups (hqgm.backups). Claude never
reaches this module: the MCP tools cannot switch or delete campaigns (Dave, 9 Dec 2026).

Plain file operations, no store and no event loop, so it is easy to test on a temporary folder.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .store import write_json_atomic

log = logging.getLogger("hqgm.slots")

SAVE_NAME = "session.json"
FIRST_NAME = "My campaign"     # the slot an old save moves into on the first start
TRY_OUT_NAME = "Try-out"       # the quest editor's scratch campaign (issue #183, phase 6)


def slugify(name: str) -> str:
    """A folder name from a campaign name: lower case letters, digits and dashes ("Dave's Quest 1" ->
    "daves-quest-1"); "campaign" when nothing is left."""
    s = re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "").replace("’", "")).strip("-")
    return s[:40].strip("-") or "campaign"


def summary(docs: dict[str, Any]) -> dict[str, Any]:
    """What the Load screen shows of a campaign, from its documents (path -> data): the party, the quest book,
    the quests completed and the quest in play (number and name, from the public board info).

    Only these public facts: never the quest map (zargon/questN), the deck or quest notes, which a browser
    must not see."""
    campaign = docs.get("campaign") or {}
    state = docs.get("game/state") or {}
    board = state.get("board") or {}
    names = {h: c["name"] for h, c in (campaign.get("heroes") or {}).items() if isinstance(c, dict) and c.get("name")}
    return {"party": list(campaign.get("party") or state.get("order") or []),
            "names": names,                    # the players' names for the heroes (issue #98)
            "questBook": campaign.get("questBook"),
            "completed": len(campaign.get("completed") or []),
            "quest": {"n": state.get("quest"), "name": board.get("name")} if state.get("quest") else None}


def read_docs(save: Path) -> dict[str, Any]:
    """The documents of a save file, path -> data ({} when it is missing or unreadable)."""
    try:
        raw = json.loads(save.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {p: d.get("data") for p, d in (raw.get("docs") or {}).items() if isinstance(d, dict)}


@dataclass
class Slots:
    """The save slots under one saves folder (``root``: saves/)."""

    root: Path

    # ----- the index -----

    @property
    def index_path(self) -> Path:
        return self.root / "campaigns.json"

    def index(self) -> dict[str, Any]:
        """{"slots": [{"slug", "name", "created", "lastPlayed"}], "last": slug or None}. Missing: no slots yet.
        One that cannot be read is rebuilt from the slot folders (:meth:`_rebuild`)."""
        if not self.index_path.exists():
            return {"slots": [], "last": None}
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            slots = [s for s in (raw.get("slots") or []) if isinstance(s, dict) and isinstance(s.get("slug"), str)]
            return {"slots": slots, "last": raw.get("last")}
        except (OSError, ValueError, TypeError, AttributeError) as e:
            return self._rebuild(e)

    def _rebuild(self, reason: Exception) -> dict[str, Any]:
        """A campaigns.json that cannot be read (issue #114): set it aside as campaigns.corrupt-<when>.json (never
        removed) and make a new index from the folders in saves/campaigns/, one slot per folder with a save. The
        names were only in the index, so each slot is named after its folder; "last" is the save changed most
        recently. Nothing in a slot is touched."""
        aside = self.root / f"campaigns.corrupt-{time.strftime('%Y%m%d-%H%M%S')}.json"
        n = 2
        while aside.exists():
            aside = aside.with_name(f"campaigns.corrupt-{time.strftime('%Y%m%d-%H%M%S')}-{n}.json")
            n += 1
        os.replace(self.index_path, aside)
        log.error("%s cannot be read (%s): set aside as %s and rebuilt from the campaign folders",
                  self.index_path, reason, aside.name)
        slots: list[dict[str, Any]] = []
        for folder in sorted((self.root / "campaigns").glob("*/")):
            save = folder / SAVE_NAME
            if not save.is_file():
                continue
            when = save.stat().st_mtime
            slots.append({"slug": folder.name, "name": folder.name.replace("-", " ").capitalize(),
                          "created": when, "lastPlayed": when})
        last = max(slots, key=lambda s: s["lastPlayed"])["slug"] if slots else None
        index: dict[str, Any] = {"slots": slots, "last": last}
        self._write(index)
        return index

    def _write(self, index: dict[str, Any]) -> None:
        write_json_atomic(self.index_path, index)

    def folder(self, slug: str) -> Path:
        return self.root / "campaigns" / slug

    def save_file(self, slug: str) -> Path:
        return self.folder(slug) / SAVE_NAME

    def slots(self) -> list[dict[str, Any]]:
        """Every slot, the one played most recently first."""
        return sorted(self.index()["slots"], key=lambda s: -float(s.get("lastPlayed") or 0))

    def find(self, slug: str) -> dict[str, Any] | None:
        return next((s for s in self.index()["slots"] if s["slug"] == slug), None)

    # ----- changes -----

    def create(self, name: str) -> dict[str, Any]:
        """A new, empty slot (its folder; the save is written when the server opens it). The slug is made unique
        with -2, -3, ... Returns the slot's index entry."""
        name = (name or "").strip() or "Campaign"
        index = self.index()
        taken = {s["slug"] for s in index["slots"]}
        base = slug = slugify(name)
        n = 2
        while slug in taken or self.folder(slug).exists():
            slug = f"{base}-{n}"
            n += 1
        now = time.time()
        entry = {"slug": slug, "name": name, "created": now, "lastPlayed": now}
        self.folder(slug).mkdir(parents=True)
        index["slots"].append(entry)
        self._write(index)
        return entry

    def try_out(self) -> dict[str, Any]:
        """The quest editor's try-out slot (issue #183, phase 6): the scratch campaign its Try it plays a custom
        quest in, so a quest being made is never tried in one of the real campaigns. One slot, marked ``tryOut`` in
        the index (so a campaign the players named "Try-out" is never taken for it), made the first time. Returns its
        index entry."""
        found = next((s for s in self.index()["slots"] if s.get("tryOut")), None)
        if found:
            return found
        entry = self.create(TRY_OUT_NAME)
        index = self.index()
        for s in index["slots"]:
            if s["slug"] == entry["slug"]:
                s["tryOut"] = True
        self._write(index)
        return entry | {"tryOut": True}

    def played(self, slug: str) -> None:
        """Remember ``slug`` as the slot played last (what Continue opens)."""
        index = self.index()
        for s in index["slots"]:
            if s["slug"] == slug:
                s["lastPlayed"] = time.time()
        index["last"] = slug
        self._write(index)

    def delete(self, slug: str) -> Path | None:
        """Take a slot out of the index and move its folder to saves/deleted/<slug>-<when>/ (a backup: nothing is
        removed). Returns where it went, or None when there is no such slot. The server refuses to delete the
        slot that is open, so this never pulls a save from under the store."""
        index = self.index()
        if not any(s["slug"] == slug for s in index["slots"]):
            return None
        index["slots"] = [s for s in index["slots"] if s["slug"] != slug]
        if index["last"] == slug:
            index["last"] = None
        dest = None
        if self.folder(slug).exists():
            dest = self.root / "deleted" / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
            n = 2
            while dest.exists():
                dest = dest.with_name(f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}-{n}")
                n += 1
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(self.folder(slug)), str(dest))
        self._write(index)
        return dest or self.root / "deleted"

    def first_start(self) -> str | None:
        """The first start with slots: move ``saves/session.json`` and its ``saves/history/`` into a new slot
        and return its slug. None when there is nothing to move or slots already exist (it runs once)."""
        old_save, old_history = self.root / SAVE_NAME, self.root / "history"
        if self.index_path.exists() or not old_save.exists():
            return None
        slot = self.create(FIRST_NAME)
        dest = self.folder(slot["slug"])
        shutil.move(str(old_save), str(dest / SAVE_NAME))
        if old_history.is_dir():
            shutil.move(str(old_history), str(dest / "history"))
        self.played(slot["slug"])
        return str(slot["slug"])

    def to_open(self) -> str:
        """The slot to open when the server starts: the old single save moved into a slot on the first start,
        else the slot played last, else a new one (a brand new table)."""
        moved = self.first_start()
        if moved:
            return moved
        last = self.index()["last"]
        if last and self.find(last):
            return str(last)
        slots = self.slots()
        if slots:
            return str(slots[0]["slug"])
        return str(self.create(FIRST_NAME)["slug"])
