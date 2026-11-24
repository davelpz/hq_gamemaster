"""Browser access rules and the ``act`` op over the WebSocket (from milestone M3)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from hqgm.server import create_app

QUEST = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))
SECRET_KEYS = {"notes", "letters", "heroStats", "secretDoors", "traps", "wandering", "_comment"}


def client(tmp_path):
    return TestClient(create_app(tmp_path / "session.json"))


def test_board_page_and_cards_are_served(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/").status_code == 200
        assert c.get("/cards/treasure/gold-2021.svg").status_code == 200
        assert c.get("/api/health").json()["docs"]["zargon/quest1"] == 1


def test_first_run_seeds_a_game_with_public_board_info(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "path": "game/state"})
        state = ws.receive_json()["data"]
        assert state["board"] == {"quest": 1, "name": "The Trial", "goal": QUEST["goal"],
                                  "stairs": QUEST["stairs"], "rock": QUEST["rock"]}
        assert state["rooms"] == {"O": True} and state["active"] == "barbarian" and state["by"] == "server"


def test_browser_cannot_read_the_quest_map_or_write_zargon_docs(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        for i, path in enumerate(["zargon/quest1", "zargon/quest2", "secret/thing"]):
            ws.send_json({"op": "get", "id": i, "path": path})
            assert ws.receive_json()["code"] == "permission-denied"
        ws.send_json({"op": "sub", "path": "zargon/quest1"})
        ws.send_json({"op": "sub", "id": 9, "path": "zargon/quest1"})
        assert ws.receive_json()["code"] == "permission-denied"

        ws.send_json({"op": "get", "id": 10, "path": "zargon/deck"})
        deck = ws.receive_json()
        assert "remaining" not in deck["data"] and deck["data"]["drawn"] == []

        ws.send_json({"op": "set", "id": 11, "path": "zargon/deck", "data": {}})
        assert ws.receive_json()["code"] == "permission-denied"


def test_no_quest_secrets_in_game_state_after_reveals(tmp_path):
    """Walk out of the stairway and open doors: nothing private may land in what the browser gets."""
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "get", "id": 1, "path": "game/state"})
        state = ws.receive_json()["data"]
        state["heroes"]["barbarian"].update(x=3, y=17)
        state["turn"]["moveLeft"] = 5
        ws.send_json({"op": "set", "id": 2, "path": "game/state", "data": state})
        ws.receive_json()
        ws.send_json({"op": "act", "id": 3, "action": "open_door", "key": "H:3:18"})
        after = ws.receive_json()
        assert after["op"] == "ok", after
        ws.send_json({"op": "act", "id": 4, "action": "step", "to": [3, 18]})
        data = ws.receive_json()["data"]
        assert not SECRET_KEYS & set(data)
        assert all("note" not in f for f in data["furniture"].values())
        assert set(data["doors"]) <= {d["key"] for d in QUEST["doors"]}
        assert "H:7:18" in data["doors"]


def test_act_step_moves_reveals_and_refuses_illegal_moves(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "act", "id": 1, "action": "step", "to": [2, 14]})
        err = ws.receive_json()
        assert err["code"] == "illegal" and "Roll to move" in err["message"]

        ws.send_json({"op": "get", "id": 2, "path": "game/state"})
        state = ws.receive_json()["data"]
        state["turn"].update(moveRoll=4, moveLeft=4)
        ws.send_json({"op": "set", "id": 3, "path": "game/state", "data": state})
        ws.receive_json()

        ws.send_json({"op": "act", "id": 4, "action": "step", "to": [3, 15]})   # diagonal
        assert ws.receive_json()["code"] == "illegal"
        ws.send_json({"op": "act", "id": 5, "action": "step", "hero": "elf", "to": [2, 14]})
        assert "Barbarian's turn" in ws.receive_json()["message"]

        ws.send_json({"op": "act", "id": 6, "action": "step", "to": [2, 14]})
        ok = ws.receive_json()
        assert ok["op"] == "ok"
        hero, turn = ok["data"]["heroes"]["barbarian"], ok["data"]["turn"]
        assert (hero["x"], hero["y"]) == (2, 14) and turn["moveLeft"] == 3 and turn["moved"] is True
        assert ok["data"]["rev"] == state["rev"] + 1 and ok["data"]["by"] == "server"   # the raw set kept rev


def test_act_pushes_to_other_tabs(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as a, c.websocket_connect("/ws") as b:
        b.send_json({"op": "sub", "path": "game/state"})
        first = b.receive_json()
        a.send_json({"op": "act", "id": 1, "action": "new_game"})
        assert a.receive_json()["op"] == "ok"
        pushed = b.receive_json()
        assert pushed["op"] == "doc" and pushed["data"]["rev"] == first["data"]["rev"] + 1


def test_unknown_action_is_refused(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "act", "id": 1, "action": "teleport"})
        err = ws.receive_json()
        assert err["code"] == "illegal" and "new_game" in err["message"]


def test_old_save_is_migrated(tmp_path):
    """A save from before M3: no game/state.board, and furniture notes copied into public state."""
    old_state = {"quest": 1, "round": 3, "rev": 40, "by": "board", "phase": "heroes",
                 "furniture": {"f1": {"id": "f1", "t": "chest", "x": 10, "y": 5, "w": 1, "h": 1, "note": "D"}}}
    save = {"format": 1, "docs": {"game/state": {"data": old_state, "version": 7},
                                  "zargon/quest1": {"data": QUEST, "version": 1}}}
    (tmp_path / "session.json").write_text(json.dumps(save), encoding="utf-8")
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "get", "id": 1, "path": "game/state"})
        state = ws.receive_json()["data"]
        assert state["board"]["name"] == "The Trial" and state["round"] == 3
        assert "note" not in state["furniture"]["f1"]
        assert state["rev"] == 41 and state["by"] == "server"
