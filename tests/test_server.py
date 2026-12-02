"""Browser access rules and the ``act`` intents over the WebSocket (M3: no quest map; M4: no writes)."""

import json
from pathlib import Path

from fastapi.testclient import TestClient

from hqgm.server import create_app

QUEST = json.loads((Path(__file__).resolve().parent.parent / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))
SECRET_KEYS = {"notes", "letters", "heroStats", "secretDoors", "traps", "wandering", "_comment"}


def client(tmp_path):
    return TestClient(create_app(tmp_path / "session.json"))


def gm_merge(c, patch):
    """Set up a position the way Claude would (a write on the server side), since browsers cannot write."""
    c.portal.call(c.app.state.store.merge, "game/state", patch)


def test_board_page_and_cards_are_served(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/").status_code == 200
        assert c.get("/cards/treasure/gold-2021.svg").status_code == 200
        assert c.get("/api/health").json()["docs"]["zargon/quest1"] == 1


def test_3d_prototype_page_and_three_js_are_served(tmp_path):
    """Phase 1 of the 3D board (issue #22): page, script, three.js (stored in the repo), pictures and models."""
    c = TestClient(create_app(tmp_path / "session.json"))
    for path in ("/board3d.html", "/js/board3d/board3d.js", "/vendor/three/three.module.js", "/vendor/three/three.core.js",
                 "/vendor/three/OrbitControls.js", "/figures/barbarian-front.png", "/figures/barbarian-back.png",
                 "/figures/barbarian-left.png", "/figures/barbarian-right.png", "/models/barbarian.glb", "/models/dwarf.glb",
                 "/models/elf.glb", "/models/wizard.glb", "/models/skeleton.glb", "/models/goblin.glb",
                 "/models/orc.glb", "/models/zombie.glb", "/models/mummy.glb", "/models/dread_warrior.glb",
                 "/models/gargoyle.glb", "/models/abomination.glb",
                 *(f"/models/furniture/{t}.glb" for t in ("chest", "table", "bookcase", "cupboard", "fireplace", "throne",
                                                           "rack", "weapons_rack", "tomb", "alchemists_bench",
                                                           "sorcerers_table")),
                 *(f"/models/{t}.glb" for t in ("ulag", "grak", "balur", "witch_lord", "ragnar", "dread_sorcerer")),
                 *(f"/models/board/{t}.glb" for t in ("door", "door_frame", "stairs", "remains", "torch", "pit",
                                                       "falling_block", "secret_door")),
                 "/vendor/three/loaders/GLTFLoader.js", "/vendor/three/utils/BufferGeometryUtils.js",
                 "/vendor/three/utils/SkeletonUtils.js"):
        assert c.get(path).status_code == 200, path


def test_board_files_are_revalidated_so_updates_show_on_reload(tmp_path):
    """Playtest (29 Nov 2026): a cached board.css hid a style fix until the cache was cleared."""
    c = TestClient(create_app(tmp_path / "session.json"))
    for path in ("/", "/css/board.css", "/js/board/main.js", "/js/board/core.js"):
        r = c.get(path)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-cache", path


def test_first_run_seeds_a_game_with_public_board_info(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "sub", "path": "game/state"})
        state = ws.receive_json()["data"]
        assert state["board"] == {"quest": 1, "name": "The Trial", "goal": QUEST["goal"],
                                  "parchment": QUEST["parchment"], "stairs": QUEST["stairs"], "rock": QUEST["rock"]}
        # The quest opens with its parchment as a scroll on every board (29 Nov 2026).
        assert state["note"]["kind"] == "quest" and state["note"]["text"] == QUEST["parchment"]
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
        gm_merge(c, {"heroes": {"barbarian": {"x": 3, "y": 17}}, "turn": {"moveLeft": 5}})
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

        gm_merge(c, {"turn": {"moveRoll": 4, "moveLeft": 4}})
        ws.send_json({"op": "get", "id": 2, "path": "game/state"})
        state = ws.receive_json()["data"]

        ws.send_json({"op": "act", "id": 4, "action": "step", "to": [3, 15]})   # diagonal
        assert ws.receive_json()["code"] == "illegal"
        ws.send_json({"op": "act", "id": 5, "action": "step", "hero": "elf", "to": [2, 14]})
        assert "Barbarian's turn" in ws.receive_json()["message"]

        ws.send_json({"op": "act", "id": 6, "action": "step", "to": [2, 14]})
        ok = ws.receive_json()
        assert ok["op"] == "ok"
        hero, turn = ok["data"]["heroes"]["barbarian"], ok["data"]["turn"]
        assert (hero["x"], hero["y"]) == (2, 14) and turn["moveLeft"] == 3 and turn["moved"] is True
        assert ok["data"]["rev"] == state["rev"] + 1 and ok["data"]["by"] == "server"


def test_browser_cannot_write_game_state_any_more(tmp_path):
    """M4: no set or merge from a browser, on any document. Changes are intents."""
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        for i, op in enumerate(("set", "merge")):
            ws.send_json({"op": op, "id": i, "path": "game/state", "data": {"round": 99}})
            err = ws.receive_json()
            assert err["code"] == "permission-denied" and '"act"' in err["message"]
        ws.send_json({"op": "get", "id": 5, "path": "game/state"})
        assert ws.receive_json()["data"]["round"] == 1


def test_a_hero_turn_through_intents(tmp_path):
    """Roll, take the turn's action, end the turn: every step is an intent and the dice come from the server."""
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "act", "id": 1, "action": "roll_move"})
        rolled = ws.receive_json()["data"]
        a, b = rolled["dice"]["red"]
        assert rolled["turn"]["moveRoll"] == a + b == rolled["turn"]["moveLeft"]
        ws.send_json({"op": "act", "id": 2, "action": "roll_move"})
        assert "already rolled" in ws.receive_json()["message"]
        ws.send_json({"op": "act", "id": 3, "action": "request", "kind": "secret"})
        req = ws.receive_json()["data"]
        assert req["requests"][-1]["kind"] == "secret" and req["turn"]["actionDone"]
        ws.send_json({"op": "act", "id": 4, "action": "attack", "monster": "sk1"})
        assert "already taken your action" in ws.receive_json()["message"]
        ws.send_json({"op": "act", "id": 5, "action": "end_turn"})
        ended = ws.receive_json()["data"]
        assert ended["active"] == "dwarf" and ended["turn"]["moveRoll"] is None


def test_defend_and_the_next_round_start_on_the_server(tmp_path):
    """Zargon attacks (a write like Claude's), the hero defends by intent, and the round advances by itself."""
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        gm_merge(c, {"phase": "zargon", "active": None, "turn": None, "zargonDone": True,
                     "monsters": {"sk1": {"id": "sk1", "t": "skeleton", "x": 3, "y": 14, "body": 1, "maxBody": 1,
                                          "attack": 2, "defend": 2, "move": 6, "mind": 0, "name": None}},
                     "pending": [{"id": "p1", "mid": "sk1", "hero": "dwarf", "hits": 1}]})
        ws.send_json({"op": "act", "id": 1, "action": "defend", "pid": "nope"})
        assert "in order" in ws.receive_json()["message"]
        ws.send_json({"op": "act", "id": 2, "action": "defend", "pid": "p1"})
        data = ws.receive_json()["data"]
        assert data["pending"] == [] and data["round"] == 2 and data["phase"] == "heroes"
        assert data["fx"]["ev"][0]["type"] == "defend" and data["fx"]["id"] == f"s{data['rev']}"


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
