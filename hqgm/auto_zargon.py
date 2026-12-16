"""Zargon plays by himself: starts the monsters' turn the moment it is due (issue #105).

Until now Zargon's turn waited for a player to type "go" in Claude. With the campaign's setting "Zargon plays by
himself" on (game/state ``autoZargon``, the ``auto_zargon`` action), this store listener sees that the turn is due
(hqgm.rules.zargon.plays_alone), waits a moment so the table sees whose turn it is, and plays it with the built-in
tactics (hqgm.rules.tactics), as one change like any other (hqgm.changes). If the campaign also has a voice for him
(``zargonVoice``), Claude's line, grudge and spell wish go into the turn when they come in time (hqgm.zargon_voice).

What it owns: when the turn is played, one at a time, and what happens if it cannot be: the setting turns itself off
and the board asks for "go" again, so the game is never stuck. What it does not own: the tactics, the rules, the
setting, or what Claude is asked. Requests that need a ruling and quest endings still wait for "go".
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import Any, cast

from .changes import Draft, change, quest_path
from .rules.brief import Answer
from .rules.reveal import log as log_line
from .rules.schema import GameState
from .rules.tactics import play_turn
from .rules.zargon import plays_alone
from .store import Doc, DocStore, VersionConflict
from .zargon_voice import ZargonVoice

log = logging.getLogger("hqgm.auto_zargon")

# Seconds between the last hero's turn and the monsters': long enough to read "Zargon's turn" on the board and for
# the hero's last step to finish.
PAUSE = 1.5
TRIES = 3           # a player's change that lands in the same instant makes ours out of date: look again


class _NotNow(Exception):
    """The turn stopped being due while we waited (someone played it, or turned the setting off)."""


class AutoZargon:
    """Store listener that plays Zargon's turn when it is due and the open campaign says so."""

    def __init__(self, store: DocStore, pause: float | None = None, voice: ZargonVoice | None = None):
        self.store = store
        self.voice = voice                       # None: he plays in silence
        self.pause = PAUSE if pause is None else pause
        self._task: asyncio.Task[None] | None = None

    async def __call__(self, path: str, doc: Doc | None) -> None:
        if path == "game/state":
            if self.voice and doc:
                self.voice.heard(doc)
            self.check()

    def check(self) -> None:
        """Start playing if the turn is due and nobody is at it. Never waits: the store calls this in the middle of
        a write, and the turn is a write of its own."""
        if self.due() and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self._run())

    def due(self) -> bool:
        doc = self.store.get("game/state")
        return doc is not None and plays_alone(cast(GameState, doc.data))

    async def stop(self) -> None:
        """Server shutdown: drop a turn still waiting to start."""
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        if self.voice:
            await self.voice.stop()

    async def _run(self) -> None:
        """Play for as long as a turn is due. A loop, because a turn that comes due while this task is still
        finishing (a round every hero sleeps through) finds it running and starts no second one."""
        failed = 0
        while self.due():
            if self.voice:
                self.voice.prepare()                 # he thinks while the table reads "Zargon's turn"
            await asyncio.sleep(self.pause)
            answer = await self.voice.answer() if self.voice else None
            try:
                await self._play(answer)
                failed = 0
            except _NotNow:
                continue
            except VersionConflict as e:          # another change, or another campaign opened (SaveSwitched)
                failed += 1
                log.info("Zargon's turn met another change (%s)", e)
                if failed >= TRIES:
                    await self._give_up()
                    return
            except Exception:
                log.exception("Zargon could not play his turn by himself")
                await self._give_up()
                return

    async def _play(self, answer: Answer | None) -> None:
        said = answer or Answer(grudge=self.voice.grudge() if self.voice else None)

        def run(d: Draft) -> dict[str, Any]:
            if not plays_alone(d.state):          # checked again on the state this change really starts from
                raise _NotNow
            out = play_turn(d.state, d.quest, d.fx, said.grudge, said.line, said.wish)
            moved = out.pop("questMonsters", None)
            if moved is not None:                 # Escape: the caster is back in the private quest map
                d.write(quest_path(d.quest["id"]), {"monsters": moved})
            return out
        _, result, _ = await change(self.store, "zargon", run)
        log.info("Zargon played his turn: %s", result["results"] or "no monster acted")

    async def _give_up(self) -> None:
        """Back to "type go in Claude" for this campaign, with a line in the log so the table knows why."""
        def run(d: Draft) -> None:
            if not plays_alone(d.state):
                raise _NotNow
            d.state["autoZargon"] = False
            log_line(d.state, "Zargon could not play his turn by himself. Type go in Claude. (The Settings screen "
                              "turns him on again.)", True)
        try:
            await change(self.store, "zargon", run)
        except _NotNow:
            pass
        except Exception:
            log.exception("could not turn Zargon's own turns off")
