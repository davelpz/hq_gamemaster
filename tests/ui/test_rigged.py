"""Browser tests of the rigged heroes on the 3D board (web/js/board3d/rigged.js): models with a skeleton and animation
clips, each figure with its own mixer, the controller's play() promise and its impact mark, and the fallback to the
plain model when a rigged file is missing. Animation is display only: nothing here changes the game.
"""

from __future__ import annotations

import pytest

from hqgm import dice

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import LOAD_3D, AllSkulls, click_3d, go_3d, mcp_call, mcp_merge, wait_until  # noqa: E402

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


def test_the_game_events_play_the_clips(page, live_server):
    """Step 3: a hero's attack in the game plays the attack clip and the hit is shown at its impact; a hero who takes
    damage plays hit (a red ring that is only a monster's skulls, before the Defend roll, does not); a caster's spell
    waits for the cast clip's release."""
    page.emulate_media(reduced_motion="no-preference")
    go_3d(page)
    wait_until(page, "['barbarian', 'wizard'].every(h => b3d.rigState('h:' + h))", timeout=LOAD_3D)
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 4, "y": 14, "weapon": "Broadsword"}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [3, 14]})["ok"]
    mcp_merge(live_server.mcp_url, {"monsters": {"wm1": {"body": 9, "maxBody": 9}}})
    page.wait_for_function("b3d.state().monsters && b3d.state().monsters.wm1 && b3d.state().monsters.wm1.body === 9")
    click_3d(page, 3.5, 14.5, 0.5, until="ui.selected === 'wm1'")
    # When the orc's red ring shows (anim.js flash), the Barbarian's clip is at least at its impact.
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const f = m.fx.flash; window._at = null;
      m.fx.flash = (...a) => { if (a[2] === '#e0483f' && window._at === null) { const r = b3d.rig('h:barbarian');
        window._at = r.cur && r.cur.name === 'attack' ? r.cur.action.time : -1; } return f(...a); }; })""")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack Orc").click()
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    wait_until(page, "window._at !== null")
    at = page.evaluate("window._at")
    assert at == -1 or at >= .7, at                 # -1: the clip had already ended, which is later still
    assert page.evaluate("b3d.stats().moves['rig:attack']") >= 1

    hits = page.evaluate("b3d.stats().moves['rig:hit'] || 0")
    s = page.evaluate("[S.heroes.wizard.x, S.heroes.wizard.y]")
    page.evaluate(f"import('/js/board3d/board3d.js').then(m => m.fx.flash({s[0]}, {s[1]}, '#e0483f', null, false))")
    page.wait_for_timeout(300)
    assert page.evaluate("b3d.stats().moves['rig:hit'] || 0") == hits                   # skulls only: no hit clip
    page.evaluate(f"import('/js/board3d/board3d.js').then(m => m.fx.flash({s[0]}, {s[1]}, '#e0483f', {{ x: 3, y: 14 }}))")
    wait_until(page, f"(b3d.stats().moves['rig:hit'] || 0) > {hits} && b3d.rigState('h:wizard').playing === 'hit'")

    # fx3d.cast resolves at the release mark of the Wizard's cast clip, not before.
    wait_until(page, "b3d.rigState('h:wizard').playing === 'idle'")
    res = page.evaluate(f"""async () => {{ const v = await import('/js/board/view3d.js'), t0 = performance.now();
      await v.fx3d.cast({{ k: 'h', id: 'wizard', x: {s[0]}, y: {s[1]} }}, null, 'Fire', false);
      const r = b3d.rig('h:wizard');
      return {{ ms: performance.now() - t0, time: r.cur ? r.cur.action.time : -1 }}; }}""")
    assert res["time"] >= .8 or res["time"] == -1, res
    assert res["ms"] >= 600, res


# The way the rigged Barbarian faces in the world, in whole degrees (0 south, -90 west).
YAW = (f"(() => {{ const o = b3d.rig('{KEY}').root, q = o.quaternion.clone(); o.getWorldQuaternion(q);"
       " const f = o.position.clone().set(0, 0, 1).applyQuaternion(q);"
       " return Math.round(Math.atan2(f.x, f.z) * 180 / Math.PI); })()")


def test_a_hero_keeps_facing_the_monster_it_killed(page, live_server):
    """The monster a blow kills leaves the board while the attack clip still plays: the hero keeps facing where it
    stood instead of turning back to its own facing (south) mid-swing (Dave, 30 Dec 2026)."""
    page.emulate_media(reduced_motion="no-preference")
    go_3d(page)
    wait_until(page, LOADED, timeout=LOAD_3D)
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 4, "y": 14, "weapon": "Broadsword"}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [3, 14]})["ok"]
    mcp_merge(live_server.mcp_url, {"monsters": {"wm1": {"body": 1, "maxBody": 1}}})
    page.wait_for_function("b3d.state().monsters && b3d.state().monsters.wm1 && b3d.state().monsters.wm1.body === 1")
    # Placed by a merge, the Barbarian walks to his square first (facing the way he goes): wait until he stands.
    wait_until(page, f"b3d.stats().anims === 0 && {YAW} === -90")      # turned to the orc, to his west
    click_3d(page, 3.5, 14.5, 0.5, until="ui.selected === 'wm1'")
    # Every way it faces, frame by frame, from the attack until the clip is over.
    page.evaluate(f"window._yaw = new Set(); window._done = false;"
                  f" (function t() {{ window._yaw.add({YAW}); if (!window._done) requestAnimationFrame(t); }})()")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack Orc").click()
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    wait_until(page, "!b3d.state().monsters.wm1 && b3d.rigState('h:barbarian').playing === 'idle'", timeout=15000)
    page.wait_for_timeout(500)
    yaws = page.evaluate("window._done = true, [...window._yaw]")
    assert yaws == [-90], yaws


def test_a_hero_turns_to_the_monster_it_attacks(page, live_server):
    """Beside two monsters, the hero faces the one it attacks, not the nearest one listed first (Dave, 30 Dec 2026:
    the Barbarian attacked an orc while facing an abomination), and keeps facing it through the blow that kills it."""
    page.emulate_media(reduced_motion="no-preference")
    go_3d(page)
    wait_until(page, LOADED, timeout=LOAD_3D)
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 4, "y": 14, "weapon": "Broadsword"}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "abomination", "at": [4, 13]})["ok"]   # north: listed first
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [3, 14]})["ok"]          # west
    wait_until(page, "Object.values(b3d.state().monsters || {}).some(m => m.t === 'orc')")   # the page has both now
    orc = page.evaluate("Object.values(b3d.state().monsters).find(m => m.t === 'orc').id")
    mcp_merge(live_server.mcp_url, {"monsters": {orc: {"body": 1, "maxBody": 1}}})
    # Before the attack he faces the abomination (north, 180): the nearest monster, and the first listed.
    wait_until(page, f"b3d.state().monsters['{orc}'].body === 1 && b3d.stats().anims === 0 && {YAW} === 180")
    click_3d(page, 3.5, 14.5, 0.5, until=f"ui.selected === '{orc}'")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack Orc").click()
        wait_until(page, f"{YAW} === -90")                                       # turned to the orc as it attacks
        page.evaluate(f"window._yaw = new Set(); window._done = false;"
                      f" (function t() {{ window._yaw.add({YAW}); if (!window._done) requestAnimationFrame(t); }})()")
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    wait_until(page, f"!b3d.state().monsters['{orc}'] && b3d.rigState('h:barbarian').playing === 'idle'", timeout=15000)
    yaws = page.evaluate("window._done = true, [...window._yaw]")
    assert yaws == [-90], yaws                                                  # through the kill, until the clip ends
