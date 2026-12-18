"""The phone controller's server side (issue #106): the /phone page, its portraits, and what it loads.

The page itself is tested in a browser in tests/ui/test_phone.py. Here: the server serves it, it loads no 3D (a phone
on the home network must open fast: no three.js, no models), and every figure with a 3D model has its portrait picture
(scripts/make_portraits.py), since the phone shows portraits where the board's HUD photographs the models.
"""

import json
import re
from pathlib import Path

from fastapi.testclient import TestClient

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
    """No three.js, no 3D view, no board entry point: only the shared core (state, roster, intents) and card files."""
    mods = {p.relative_to(WEB).as_posix() for p in phone_modules()}
    assert not [m for m in mods if "board3d" in m or "vendor" in m or "three" in m], mods
    board = {m for m in mods if m.startswith("js/board/")}
    assert board <= {"js/board/core.js", "js/board/cardfiles.js", "js/layout.js"}, board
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
