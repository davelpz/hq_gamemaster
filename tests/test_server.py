"""Browser access rules over the WebSocket (compat mode, milestone M1)."""

from fastapi.testclient import TestClient

from hqgm.server import create_app


def client(tmp_path):
    return TestClient(create_app(tmp_path / "session.json"))


def test_board_page_and_cards_are_served(tmp_path):
    with client(tmp_path) as c:
        assert c.get("/").status_code == 200
        assert c.get("/cards/treasure/gold-2021.svg").status_code == 200
        assert c.get("/api/health").json()["docs"]["zargon/quest1"] == 1


def test_browser_cannot_see_secrets_or_write_zargon_docs(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as ws:
        ws.send_json({"op": "get", "id": 1, "path": "zargon/quest1"})
        quest = ws.receive_json()
        assert quest["op"] == "ok" and "notes" not in quest["data"] and "rock" in quest["data"]

        ws.send_json({"op": "get", "id": 2, "path": "zargon/deck"})
        deck = ws.receive_json()
        assert "remaining" not in deck["data"] and deck["data"]["drawn"] == []

        ws.send_json({"op": "set", "id": 3, "path": "zargon/deck", "data": {}})
        assert ws.receive_json()["code"] == "permission-denied"

        ws.send_json({"op": "get", "id": 4, "path": "secret/thing"})
        assert ws.receive_json()["code"] == "permission-denied"


def test_subscribers_get_pushed_updates(tmp_path):
    with client(tmp_path) as c, c.websocket_connect("/ws") as a, c.websocket_connect("/ws") as b:
        b.send_json({"op": "sub", "path": "game/state"})
        assert b.receive_json()["exists"] is False
        a.send_json({"op": "set", "id": 1, "path": "game/state", "data": {"rev": 1, "by": "board"}})
        assert a.receive_json()["op"] == "ok"
        pushed = b.receive_json()
        assert pushed["op"] == "doc" and pushed["data"]["rev"] == 1
