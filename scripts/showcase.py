"""Reset a save to the start of a quest with the whole board on show, for looking at the 3D board.

    python scripts/showcase.py [N] [--open-doors] [--save FILE]   (default: the campaign played last)

Stop the server first: it keeps the store in memory and would write its own copy back over this one.

What it does, through the server's own code (so the browser still gets only public game state):

1. ``load_quest(N, force=True)``: a fresh quest N with the campaign heroes on the stairs, the same as Claude
   restarting the quest (the quest in progress is thrown away).
2. ``reveal_all``: every room with its furniture and monsters, every corridor, every door (the rule Quest 2's
   alarm uses). Secret doors and traps stay hidden, as in play. ``--open-doors`` opens every door too.

It is a tool for the look of the board, not for play: the heroes start with every monster already placed.
"""

from __future__ import annotations

import argparse
import asyncio
import copy
from pathlib import Path

from hqgm import gm_tools as zargon
from hqgm.rules.reveal import reveal_all
from hqgm.server import SAVES
from hqgm.slots import Slots
from hqgm.store import DocStore


async def showcase(save: Path, quest_no: int, open_doors: bool) -> None:
    store = DocStore(save)
    store.load()
    loaded = await zargon.load_quest(store, quest_no, force=True)
    if not loaded["ok"]:
        raise SystemExit(f"load_quest failed: {loaded['message']}")
    doc, quest = store.get("game/state"), store.get(f"zargon/quest{quest_no}")
    assert doc is not None and quest is not None
    state = copy.deepcopy(doc.data)
    found = reveal_all(state, quest.data, open_doors)
    state["rev"] = int(state.get("rev") or 0) + 1
    await store.set("game/state", state, doc.version)
    print(f"{save}: Quest {quest_no}, {loaded['name']}, everything on show "
          f"({len(found)} monsters, {len(state.get('doors', {}))} doors{', all open' if open_doors else ''}).")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("quest", nargs="?", type=int, default=1)
    ap.add_argument("--open-doors", action="store_true", help="open every door as well")
    ap.add_argument("--save", type=Path, default=None, help="a save file (default: the campaign slot played last)")
    args = ap.parse_args()
    slots = Slots(SAVES)
    save = args.save or slots.save_file(slots.to_open())
    asyncio.run(showcase(save, args.quest, args.open_doors))


if __name__ == "__main__":
    main()
