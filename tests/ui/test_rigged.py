"""Browser tests of the rigged heroes on the 3D board (web/js/board3d/rigged.js): models with a skeleton and animation
clips, each figure with its own mixer, the controller's play() promise and its impact mark, and the fallback to the
plain model when a rigged file is missing. Animation is display only: nothing here changes the game.
"""

from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import LOAD_3D, go_3d, wait_until  # noqa: E402

KEY = "h:barbarian"
LOADED = f"b3d.rigged().loaded.includes('barbarian') && !!b3d.rigState('{KEY}') && b3d.rigState('{KEY}').onBoard"


def test_the_barbarian_is_rigged_and_plays_its_clips(page):
    go_3d(page)
    wait_until(page, LOADED, timeout=LOAD_3D)
    st = page.evaluate(f"b3d.rigState('{KEY}')")
    assert st["skinned"] == 1 and st["playing"] == "idle"
    # A rebuild (every state push) keeps the same copy and mixer, so the idle does not restart.
    assert page.evaluate(f"(() => {{ const r = b3d.rig('{KEY}'); b3d.build(); return b3d.rig('{KEY}') === r; }})()")
    # With reduced motion (the fixture's) a clip does not play: play() resolves at once, with the impact still called.
    assert page.evaluate(f"""async () => {{ let hit = 0;
      const done = await b3d.rig('{KEY}').play('attack', {{ impact: () => hit++ }});
      return [done, hit]; }}""") == [False, 1]
    # A clip the file does not have never leaves anyone waiting.
    assert page.evaluate(f"b3d.playRig('{KEY}', 'dance')") is False

    page.emulate_media(reduced_motion="no-preference")
    t0 = page.evaluate(f"b3d.rigState('{KEY}').mixerTime")
    wait_until(page, f"b3d.rigState('{KEY}').mixerTime > {t0} + .2")          # the mixer runs on its own (the idle)
    # attack: the impact mark is called from the clip's own time (0.70 s, at the page's pace), once, before the end;
    # then the figure is back in its idle, restarted from the start.
    res = page.evaluate(f"""async () => {{ const r = b3d.rig('{KEY}'), marks = [];
      const done = await r.play('attack', {{ impact: () => marks.push(r.cur ? +r.cur.action.time.toFixed(2) : -1) }});
      return {{ done, marks, after: b3d.rigState('{KEY}') }}; }}""")
    assert res["done"] is True and len(res["marks"]) == 1 and .7 <= res["marks"][0] < 1.5, res
    assert res["after"]["playing"] == "idle" and res["after"]["idleTime"] < .5, res
    # A one-shot cut short by another resolves too (not done), and calls its marks so the game goes on.
    res = page.evaluate(f"""async () => {{ const r = b3d.rig('{KEY}'); let hit = 0;
      const first = r.play('attack', {{ impact: () => hit++ }}); const second = r.play('hit');
      return [await first, hit, await second]; }}""")
    assert res == [False, 1, True]


def test_a_missing_rigged_model_falls_back_to_the_plain_one(page):
    warnings: list[str] = []
    page.on("console", lambda m: warnings.append(m.text) if m.type == "warning" else None)
    page.route("**/models/rigged/barbarian.glb", lambda r: r.fulfill(status=404, body="no"))
    go_3d(page)
    wait_until(page, "b3d.models().includes('barbarian')", timeout=LOAD_3D)
    wait_until(page, "b3d.rigged().listed.includes('barbarian')")
    page.wait_for_timeout(500)
    assert page.evaluate(f"b3d.rigState('{KEY}')") is None
    assert page.evaluate("b3d.rigged().loaded") == []
    assert page.evaluate(f"b3d.figPos('{KEY}')") is not None                  # still on the board, as the plain model
    assert any("rigged barbarian: could not load" in w for w in warnings), warnings


def test_every_hero_is_rigged_and_the_casters_cast(page):
    """All four heroes of the base game are rigged; the Elf and the Wizard have a cast clip whose release mark (0.80 s)
    is called from the clip's time. The Barbarian has none: asking for it never leaves anyone waiting."""
    go_3d(page)
    heroes = ["barbarian", "dwarf", "elf", "wizard"]
    wait_until(page, f"{heroes}.every(h => b3d.rigged().loaded.includes(h) && b3d.rigState('h:' + h))", timeout=LOAD_3D)
    assert sorted(page.evaluate("b3d.rigged().listed")) == heroes
    page.emulate_media(reduced_motion="no-preference")
    for h in ("elf", "wizard"):
        res = page.evaluate(f"""async () => {{ const r = b3d.rig('h:{h}'), marks = [];
          const done = await r.play('cast', {{ release: () => marks.push(r.cur ? +r.cur.action.time.toFixed(2) : -1) }});
          return {{ done, marks }}; }}""")
        assert res["done"] is True and len(res["marks"]) == 1 and .8 <= res["marks"][0] < 1.8, (h, res)
    assert page.evaluate("b3d.playRig('h:barbarian', 'cast')") is False
