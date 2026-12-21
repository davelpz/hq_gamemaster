"""The phone controller's server side (issue #106): the /phone page, its portraits, and what it loads.

The page itself is tested in a browser in tests/ui/test_phone.py. Here: the server serves it, it loads no 3D (a phone
on the home network must open fast: no three.js, no models), and every figure with a 3D model has its portrait picture
(scripts/make_portraits.py), since the phone shows portraits where the board's HUD photographs the models.
Step 4 (hqgm/phones.py): a phone's hello reaches the boards as table/phones and its leaving takes it off, and the
join panel gets the phone address with its QR code.
"""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

from hqgm import phones
from hqgm.server import create_app

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
IMPORT = re.compile(r"""^\s*import\s[^"']*?["']([^"']+)["']""", re.M)


def figures() -> list[str]:
    return list(json.loads((WEB / "models" / "models.json").read_text(encoding="utf-8"))["figures"])


def test_the_phone_page_is_served_at_slash_phone(tmp_path):
    c = TestClient(create_app(tmp_path / "session.json"))
    r = c.get("/phone")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-cache"
    assert 'src="js/phone/main.js"' in r.text and 'href="css/phone.css"' in r.text
    assert 'src="js/hqdb.js"' in r.text
    for name in ("js/phone/main.js", "js/phone/screens.js", "js/phone/art.js", "js/phone/alert.js", "css/phone.css",
                 "js/board/cardfiles.js"):
        assert c.get("/" + name).status_code == 200, name


def phone_modules() -> set[Path]:
    """Every module the phone page loads: web/js/phone/main.js and all it imports, followed through."""
    seen: set[Path] = set()
    todo = [WEB / "js" / "phone" / "main.js"]
    while todo:
        f = todo.pop().resolve()
        if f in seen:
            continue
        seen.add(f)
        for spec in IMPORT.findall(f.read_text(encoding="utf-8")):
            assert spec.startswith("."), f"{f.name} imports {spec!r}: the phone page has no import map (no three.js)"
            todo.append(f.parent / spec)
    return seen


def test_the_phone_page_loads_no_3d_and_none_of_the_board_screen():
    """No three.js, no 3D view, no board entry point: only the shared core (state, roster, intents), card files
    and the stat icons."""
    mods = {p.relative_to(WEB).as_posix() for p in phone_modules()}
    assert not [m for m in mods if "board3d" in m or "vendor" in m or "three" in m], mods
    board = {m for m in mods if m.startswith("js/board/")}
    assert board <= {"js/board/aim.js", "js/board/core.js", "js/board/cardfiles.js", "js/board/stats.js", "js/layout.js"}, board
    html = (WEB / "phone.html").read_text(encoding="utf-8")
    assert "importmap" not in html and "three" not in html and "board3d" not in html


def test_every_figure_with_a_3d_model_has_a_portrait_for_the_phone(tmp_path):
    """make_portraits.py makes web/portraits/<id>.webp for each figure in models.json; a new model needs one too
    (CLAUDE.md, "Adding a 3D model"). No picture is left over for a figure that is gone."""
    have = {p.stem for p in (WEB / "portraits").glob("*.webp")}
    missing = sorted(set(figures()) - have)
    assert not missing, f"run scripts/make_portraits.py {' '.join(missing)} (with the server running)"
    assert have <= set(figures()), sorted(have - set(figures()))
    c = TestClient(create_app(tmp_path / "session.json"))
    for fid in ("dwarf", "orc", "zargon"):
        r = c.get(f"/portraits/{fid}.webp")
        assert r.status_code == 200 and r.content[:4] == b"RIFF" and r.content[8:12] == b"WEBP", fid


# ---------- presence and joining (step 4: hqgm/phones.py) ----------

def test_hello_names_only_a_short_list_of_hero_ids():
    assert phones.clean_heroes(["dwarf", "elf", "dwarf"]) == ["dwarf", "elf"]
    assert phones.clean_heroes([]) == []
    for bad in (None, "dwarf", [1], ["Dwarf"], ["dwarf; drop"], ["x" * 41], ["h"] * 9):
        assert phones.clean_heroes(bad) is None, bad


def test_presence_counts_phones_per_hero_and_says_when_it_changed():
    p = phones.Presence()
    a, b = object(), object()
    assert p.set(a, ["dwarf"]) and p.set(b, ["dwarf", "elf"])
    assert p.data() == {"heroes": {"dwarf": 2, "elf": 1}, "phones": 2}
    assert not p.set(b, ["dwarf", "elf"])            # the same again (a reconnect's hello): nothing to push
    v = p.doc().version
    assert p.drop(b) and p.doc().version == v + 1
    assert p.data() == {"heroes": {"dwarf": 1}, "phones": 1}
    assert not p.drop(b)                              # a board's socket closing is not a phone leaving
    assert p.set(a, []) and p.data() == {"heroes": {}, "phones": 1}    # still a phone, choosing a hero


def frames_until(ws, pred, limit=10):
    for _ in range(limit):
        f = ws.receive_json()
        if pred(f):
            return f
    raise AssertionError("the frame never came")


def test_a_phones_hello_reaches_the_boards_and_its_leaving_takes_it_off(tmp_path):
    """The board subscribes to table/phones; a phone's hello and its socket closing are pushed to it at once."""
    is_phones = lambda f: f.get("op") == "doc" and f.get("path") == phones.PATH  # noqa: E731
    with TestClient(create_app(tmp_path / "session.json")) as c, c.websocket_connect("/ws") as board:
        board.send_json({"op": "sub", "path": phones.PATH})
        assert frames_until(board, is_phones)["data"] == {"heroes": {}, "phones": 0}
        with c.websocket_connect("/ws") as phone:
            phone.send_json({"op": "hello", "id": 1, "heroes": ["dwarf"]})
            assert phone.receive_json() == {"op": "ok", "id": 1}
            f = frames_until(board, is_phones)
            assert f["data"] == {"heroes": {"dwarf": 1}, "phones": 1} and f["exists"]
            phone.send_json({"op": "hello", "id": 2, "heroes": "dwarf"})
            assert phone.receive_json()["code"] == "bad-args"
        assert frames_until(board, is_phones)["data"] == {"heroes": {}, "phones": 0}
        # Presence is never written to the save: it is not a stored document.
        assert c.app.state.store.get(phones.PATH) is None


def test_the_join_panel_gets_the_phone_address_and_its_qr_code(tmp_path):
    with TestClient(create_app(tmp_path / "s.json", join_url="http://192.168.1.20:8765/phone")) as c:
        j = c.get("/api/join").json()
        assert j["url"] == "http://192.168.1.20:8765/phone" and j["reason"] is None
        assert j["svg"].startswith("<svg") and "<path" in j["svg"]
    # Only this computer's server (no --host 0.0.0.0): no address a phone could open, and why.
    with TestClient(create_app(tmp_path / "t.json"), base_url="http://127.0.0.1:8765") as c:
        j = c.get("/api/join").json()
        assert j["url"] is None and j["svg"] is None and "--host 0.0.0.0" in j["reason"]
    # The board opened by another computer's name: that name works for a phone too.
    with TestClient(create_app(tmp_path / "u.json", allowed_hosts=["gamepc.local"]),
                    base_url="http://gamepc.local:8765") as c:
        assert c.get("/api/join").json()["url"] == "http://gamepc.local:8765/phone"
