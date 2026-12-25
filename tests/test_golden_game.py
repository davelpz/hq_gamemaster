"""Golden-game replay: the server rules must play a whole game exactly like the old browser board did.

tests/golden/game1.json was recorded by running board.js from M2 (every rule still in the browser) in Node,
with a bot playing the heroes and Zargon on a fixed stream of dice (tests/golden/gen_game1.js). It holds
the dice, the starting state, every action with the state after it, and the final state.

The replay feeds the same dice (through hqgm.dice.set_rng) and the same actions to
hqgm.rules.intents.new_game and hqgm.actions.apply_action, and Zargon's turns as the same state patches
Claude would write (deep merge, then the round rule hqgm.rules.turns.settle). After every action the
state must match the recording, apart from fields that are new on the server or made differently:
``rev``/``by`` (who wrote it), ``board``/``notesTaken`` (added in M3), fx ``id``/``ts`` (random and clock
in the browser, ``s<rev>`` and server time now), furniture ``note`` (no longer public since M3)
heroes' ``worn`` (artifact bonuses, Dec 2026), the dice's ``hero`` (who rolled, 12 Dec 2026) and an attacker's
``swing`` in fx (how the figure strikes on the 3D board, issue #195). A hero who
acted and then moved kept no squares in the recording; since 12 Dec 2026 they keep the rest of the roll, so the
``moveLeft`` of such a turn is not compared.

Searches: in the recording a search stayed open until Zargon's patch cleared it. Since 8 Dec 2026 the request
action resolves a search on the spot (hqgm.rules.search.resolve_now), drawing dice and cards the recording
never drew, so the replay files the request the old way (:func:`file_request`) and Zargon's recorded patch
still settles it.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from unittest import mock

import pytest

from hqgm import dice
from hqgm.actions import apply_action
from hqgm.rules import after_change, ending, events, intents, turns
from hqgm.store import deep_merge

ROOT = Path(__file__).resolve().parent.parent
QUEST = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
GAME = json.loads((ROOT / "tests" / "golden" / "game1.json").read_text(encoding="utf-8"))


class DiceStream:
    """Replays the recorded dice: each entry is a face index 0..5, as board.js's rnd(6) produced it."""

    def __init__(self, values: list[int]):
        self.values, self.i = values, 0

    def _next(self) -> int:
        v = self.values[self.i]
        self.i += 1
        return v

    def choice(self, seq):           # combat die: COMBAT_FACES[index], same table as board.js
        return seq[self._next() % len(seq)]

    def randint(self, a: int, b: int) -> int:   # red die: 1 + index
        assert (a, b) == (1, 6)
        return a + self._next()


def normalize(state: dict, keep_log: int | None = None) -> dict:
    s = copy.deepcopy(state)
    added = ("rev", "by", "board", "notesTaken", "seenCells", "schemaVersion", "killedBy", "killedType", "dying",
             "questOver", "searched")   # searched: who searched which room for treasure (9 Dec 2026)
    for k in added:   # added after M2
        s.pop(k, None)
    if s.get("fx"):
        s["fx"].pop("id", None)
        s["fx"].pop("ts", None)
        for ev in s["fx"].get("ev") or []:
            if isinstance(ev.get("a"), dict):
                ev["a"].pop("swing", None)  # how the figure strikes on the 3D board (issue #195)
    for f in (s.get("furniture") or {}).values():
        f.pop("note", None)
    for h in (s.get("heroes") or {}).values():
        h.pop("worn", None)                 # artifact bonuses already counted (hqgm.rules.equipment.wear, Dec 2026)
    if isinstance(s.get("dice"), dict):
        s["dice"].pop("hero", None)         # who rolled, for the 3D tray beside their card (12 Dec 2026)
    t = s.get("turn")
    if isinstance(t, dict) and t.get("actionDone") and t.get("moved"):
        t.pop("moveLeft", None)             # acted, then moved: the rest of the roll is kept now (12 Dec 2026)
    # The quest-end line (hqgm.rules.ending, issue #38) is new on the server: the M2 board never wrote it.
    s["log"] = [e for e in s.get("log", []) if not str(e.get("m", "")).startswith(("The quest is lost.", "The quest is won!"))]
    if keep_log is not None:
        s["log"] = s.get("log", [])[-keep_log:]
    for e in s.get("log") or []:            # the request hint was "Type resolve in Claude" until "go" (3 Dec 2026)
        if isinstance(e, dict) and isinstance(e.get("m"), str):
            e["m"] = e["m"].replace("Type resolve in Claude.", "Type go in Claude.")
            if " searches for " in e["m"]:     # searches resolve themselves since 8 Dec 2026: no "type go"
                e["m"] = e["m"].replace(" Type go in Claude.", "")
    return s


def zargon_patch(state: dict, patch: dict) -> dict:
    """Expand the recorded log marker back into the full array Claude would send."""
    p = copy.deepcopy(patch)
    if isinstance(p.get("log"), dict) and "__append__" in p["log"]:
        p["log"] = state.get("log", []) + p["log"]["__append__"]
    return p


def file_request(state: dict, kind: str, fx: dict) -> None:
    """The request action as it was when the game was recorded: filed for Zargon, not resolved. The recording's
    bot also searched with monsters about, which the rulebook forbids (pp.15-16, enforced since 9 Dec 2026), so
    that check is switched off for the replay."""
    with mock.patch.object(intents, "search_refusal", lambda *a: None):
        intents.request(state, kind, None, quest=QUEST)
    events.check(state, QUEST, fx, 0, 0)
    turns.settle(state)
    ending.check(state, QUEST)


@pytest.fixture
def stream():
    s = DiceStream(GAME["dice"])
    previous = dice.set_rng(s)
    yield s
    dice.set_rng(previous)


def test_golden_game_replays_exactly(stream, monkeypatch):
    # The numbers of monsters of a kind ("Goblin 2", issue #180) are new since the recording, in its log lines too.
    monkeypatch.setattr(after_change, "number_monsters", lambda state: None)
    state = intents.new_game(QUEST)
    assert normalize(state) == normalize(GAME["initial"]), "starting state differs"

    for n, rec in enumerate(GAME["records"]):
        intent = dict(rec["intent"])
        kind = intent.pop("do")
        fx = {"id": f"s{n}", "ts": 0}
        if kind == "zargon":
            deep_merge(state, zargon_patch(state, intent["patch"]))
            turns.settle(state)
        elif kind == "move":
            path = intent["path"]
            for i, sq in enumerate(path):
                apply_action(state, QUEST, "step", {"to": sq, "last": i == len(path) - 1}, fx)
        elif kind == "request":
            file_request(state, intent["kind"], fx)
        else:
            apply_action(state, QUEST, kind, intent, fx)
        expected = normalize(rec["state"])
        got = normalize(state, keep_log=len(expected["log"]))
        assert got == expected, f"record {n} ({kind} {intent}) differs"

    assert stream.i == len(GAME["dice"]), "every recorded die was used, no more and no fewer"
    final, got = normalize(GAME["final"]), normalize(state)
    # The log is capped (LOG_MAX): the server's quest-end line pushed one old line off the front, so compare the
    # lines both still hold.
    n = min(len(final["log"]), len(got["log"]))
    final["log"], got["log"] = final["log"][-n:], got["log"][-n:]
    assert got == final
    assert state["phase"] == "over"


def test_golden_game_covers_every_hero_action():
    kinds = {r["intent"]["do"] for r in GAME["records"]}
    assert kinds >= {"roll_move", "move", "undo_move", "open_door", "attack", "defend", "request",
                     "end_turn", "adjust_body", "zargon"}
