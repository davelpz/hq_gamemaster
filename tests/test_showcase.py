"""scripts/showcase.py: a save reset to the start of a quest with the whole board on show (the 3D board's look)."""

import asyncio
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("showcase", ROOT / "scripts" / "showcase.py")
assert spec and spec.loader
showcase = importlib.util.module_from_spec(spec)
spec.loader.exec_module(showcase)


def test_showcase_puts_every_monster_room_and_door_on_the_board(tmp_path):
    save = tmp_path / "session.json"
    asyncio.run(showcase.showcase(save, 1, open_doors=True))
    state = json.loads(save.read_text(encoding="utf-8"))["docs"]["game/state"]["data"]
    quest = json.loads((ROOT / "data" / "quests" / "base" / "quest1.json").read_text(encoding="utf-8"))
    assert {m["id"] for m in quest["monsters"]} <= set(state["monsters"])
    assert {d["key"] for d in quest["doors"]} == set(state["doors"]) and set(state["doors"].values()) == {"open"}
    assert state["board"]["quest"] == 1 and all(h["alive"] for h in state["heroes"].values())
    assert "notes" not in state and "secretDoors" not in state
