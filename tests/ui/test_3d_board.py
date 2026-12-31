"""Browser tests of the 3D view: switching to it, clicking and moving in it, attacking, Zargon's turn,
its settings and renderer, the camera, room dressing, figures, reveals and recovering from a drawing error.

Split out of tests/test_ui_smoke.py (issue #160); the fixtures are in conftest.py, the helpers in ui_helpers.py.
"""

from __future__ import annotations

import json
import re

import pytest

from hqgm import dice

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import (  # noqa: E402
    LOAD_3D,
    ON_WEBGL,
    SETTINGS_NOW,
    AllSkulls,
    back_to_game,
    click_3d,
    end_turn_and_expect,
    expect_picked,
    go_3d,
    mcp_call,
    mcp_merge,
    open_settings,
    pick,
    show_setting,
    wait_until,
)


def test_the_3d_view_draws_the_game_and_follows_it(page, live_server):
    """Phase 2 of the 3D board (issue #23): the 3D view draws the game in three.js and follows state pushes. Since
    the 2D view went (issue #214) it is the only board; the tests that are not about 3D switch it off ("hq.no3d"),
    so three.js is not loaded until go_3d starts it."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
        pytest.skip("no WebGL 2 in this headless browser")
    assert page.evaluate("window.b3d") is None                      # three.js is not loaded until 3D is chosen
    expect(page.locator("#view3dBtn")).to_have_count(0)             # no switch on the game screen (Dave, 10 Dec)
    go_3d(page)
    expect(page.locator("#view3dBox canvas")).to_be_visible()
    assert page.evaluate("b3d.stats().running") is True

    # A change made by Claude reaches the 3D view (the figures layer follows every push).
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 3, "y": 16}}})
    page.wait_for_function("b3d.state().heroes.barbarian.y === 16")

    # The performance baseline (issue #135, DESIGN.md 3.1) measures frames and reads the renderer's counts.
    base = page.evaluate("b3d.baseline(10000)")                     # software rendering can take 3 seconds a frame
    assert base["fps"] > 0 and base["cpuMsAvg"] > 0 and base["cpuMsMax"] >= base["cpuMsP95"]
    assert base["drawCalls"] > 0 and base["triangles"] > 0 and base["shaders"] > 0
    assert base["gfx"] in ("full", "light")

    # The atmosphere (issue #58): full graphics draw through the glow, darker, and every wall torch has a flame;
    # light graphics draw straight to the canvas with the old even light.
    page.wait_for_function("b3d.stats().flames > 0", timeout=LOAD_3D)
    page.wait_for_function("b3d.stats().glow === true")
    full_fill = page.evaluate("b3d.stats().fill")
    # Torch shadows (issue #135 step 5): torches by the active hero cast them, and the shadow maps are drawn again
    # when a figure moves but not while the board is still.
    page.wait_for_function("b3d.stats().shadows.torches.some(t => t[2] > 0)")
    page.wait_for_function("(n => new Promise(r => setTimeout(() => r(b3d.stats().shadows.draws === n), 800)))"
                           "(b3d.stats().shadows.draws)")
    draws = page.evaluate("b3d.stats().shadows.draws")
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 3, "y": 15}}})
    page.wait_for_function(f"b3d.stats().shadows.draws > {draws}")
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 3, "y": 16}}})
    page.evaluate("import('/js/board3d/board3d.js').then(m => m.setGraphics('light'))")
    page.wait_for_function("b3d.stats().glow === false")
    assert page.evaluate("b3d.stats().fill") > full_fill
    assert page.evaluate("b3d.stats().shadows.torches") == []       # light graphics: no torch casts shadows
    page.evaluate("import('/js/board3d/board3d.js').then(m => m.setGraphics('full'))")
    page.wait_for_function("b3d.stats().glow === true")

    # Particles (issue #135 step 4): sparks on a hit, a dust puff for a kill, a spell's fire. The tests run with
    # reduced motion, so there are no ambient embers and every particle here came from these calls.
    fx = "import('/js/board3d/board3d.js').then(m => m.fx.%s)"
    page.evaluate(fx % "flash(3, 16, '#e0483f')")
    page.wait_for_function("b3d.stats().particles.glow > 0")
    page.evaluate(fx % "burst({x: 3, y: 16})")
    page.wait_for_function("b3d.stats().particles.smoke > 0")
    page.wait_for_function("b3d.stats().particles.glow === 0 && b3d.stats().particles.smoke === 0", timeout=LOAD_3D)
    page.evaluate(fx % "spell({fx: 'fireball', from: [3, 16], at: [6, 16]})")
    page.wait_for_function("b3d.stats().particles.glow > 0")


def test_a_hero_turn_and_a_door_from_the_3d_view(page, live_server):
    """Move highlights from S.options as gold tiles; clicking one walks the hero there step by step; the
    glowing door opens when clicked. The same intents as the 2D board."""
    go_3d(page)
    assert page.evaluate("b3d.stats().reach") == 0                    # nothing to click before the roll
    mcp_merge(live_server.mcp_url, {"turn": {"moveRoll": 8, "moveLeft": 8}})
    page.wait_for_function("b3d.stats().reach > 0")
    assert page.evaluate("b3d.stats().reach") == page.evaluate("S.options.turn.move.ends.length")
    hover = page.evaluate("b3d.screenOf(3.5, 17.5)")
    page.mouse.move(hover["x"], hover["y"])
    sync_api.expect(page.locator(".hover3d")).to_contain_text("Move here")
    click_3d(page, 3.5, 17.5, until="ui.busy || (S.heroes.barbarian.x === 3 && S.heroes.barbarian.y === 17)")
    page.wait_for_function("S.heroes.barbarian.x === 3 && S.heroes.barbarian.y === 17 && !ui.busy")
    assert page.evaluate("S.turn.moveLeft") == 3
    assert page.evaluate("S.options.turn.doors").count("H:3:18") == 1
    click_3d(page, 3.5, 18, 0.45, until="ui.busy || S.doors['H:3:18'] === 'open'")   # the door south of him
    page.wait_for_function("S.doors['H:3:18'] === 'open'")


def test_selecting_and_attacking_a_monster_from_the_3d_view(page, live_server):
    """A monster in reach gets a red ring; clicking its figure selects it for the side panel's attack button."""
    go_3d(page)
    # The Barbarian stands beside the orc, not south of it: there, between it and the camera, his taller figure
    # (1.1 squares since #104, the orc 1.05) took the click meant for the orc.
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 4, "y": 14}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [3, 14]})["ok"]
    page.wait_for_function("b3d.state().monsters && b3d.state().monsters.wm1")
    assert page.evaluate("S.options.turn.near").count("wm1") == 1     # next to the Barbarian
    page.wait_for_function("b3d.stats().marks > 0")                  # its red ring
    click_3d(page, 3.5, 14.5, 0.5, until="ui.selected === 'wm1'")
    page.wait_for_function("ui.selected === 'wm1'")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack Orc").click()
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.monsters.wm1") is None                    # three skulls, no shields: the orc falls


def test_an_attack_strikes_in_the_weapons_style_and_the_one_hit_jolts_back(page, live_server):
    """Issue #195: the Barbarian's Broadsword chops (the swing the server puts on the attack, data/cards.json), the
    monster hit recoils, and both end back on their squares, upright. The Barbarian is rigged (board3d/rigged.js), so
    he swings with his attack clip rather than the whole-figure chop; the orc, a plain model, still recoils."""
    page.emulate_media(reduced_motion="no-preference")              # the fixture turns motion off; strikes need it
    go_3d(page)
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 4, "y": 14, "weapon": "Broadsword"}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [3, 14]})["ok"]
    mcp_merge(live_server.mcp_url, {"monsters": {"wm1": {"body": 9, "maxBody": 9}}})     # it lives to answer the blow
    page.wait_for_function("b3d.state().monsters && b3d.state().monsters.wm1 && b3d.state().monsters.wm1.body === 9")
    click_3d(page, 3.5, 14.5, 0.5, until="ui.selected === 'wm1'")
    wait_until(page, "!!b3d.rigState('h:barbarian')", LOAD_3D)     # loaded rigged (until then he chops as a plain model)
    before = page.evaluate("b3d.stats().moves")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack Orc").click()
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.fx.ev[0].a.swing") == "chop"
    swings, recoils = before.get("rig:attack", 0), before.get("recoil", 0)
    wait_until(page, f"(b3d.stats().moves['rig:attack'] || 0) > {swings} && (b3d.stats().moves.recoil || 0) > {recoils}")
    wait_until(page, "b3d.stats().anims === 0")
    for key in ("h:barbarian", "m:wm1"):
        assert page.evaluate(f"b3d.poseOf('{key}')") == {"off": 0, "tip": 0}, key


def test_a_shot_a_throw_and_a_cast_are_acted_out_and_end_upright(page, live_server):
    """Issue #195 phase 2: a crossbow draws and kicks back, a dagger is thrown, and a Dread spell's caster casts with
    a glow at its feet (cast_spell, played by fx.js); each figure ends back on its square, upright."""
    page.emulate_media(reduced_motion="no-preference")              # the fixture turns motion off; these need it
    go_3d(page)
    url = live_server.mcp_url
    assert mcp_call(url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]       # wm1
    page.wait_for_function("b3d.state().monsters && b3d.state().monsters.wm1")
    s = page.evaluate("[S.heroes.barbarian.x, S.heroes.barbarian.y, S.heroes.elf.x, S.heroes.elf.y]")
    moves = "b3d.stats().moves"
    page.evaluate(f"""import('/js/board3d/board3d.js').then(m => {{
        const d = {{ k: "m", id: "wm1", t: "orc", x: 4, y: 17 }};
        m.fx.shot({{ k: "h", id: "barbarian", x: {s[0]}, y: {s[1]}, ranged: true }}, d);
        m.fx.shot({{ k: "h", id: "elf", x: {s[2]}, y: {s[3]}, ranged: true, thrown: true }}, d); }})""")
    wait_until(page, f"({moves}.shoot || 0) > 0 && ({moves}.throw || 0) > 0")
    made = page.evaluate("b3d.stats().effectsMade")
    mcp_merge(url, {"phase": "zargon", "active": None})
    assert mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Fear", "target": "wizard"})["ok"]
    wait_until(page, f"({moves}.cast || 0) > 0 && b3d.stats().effectsMade > {made}", LOAD_3D)
    wait_until(page, "b3d.stats().anims === 0")
    for key in ("h:barbarian", "h:elf", "m:wm1"):
        assert page.evaluate(f"b3d.poseOf('{key}')") == {"off": 0, "tip": 0}, key


@pytest.mark.smoke
def test_a_drawing_error_mid_move_does_not_freeze_the_board(page, live_server):
    """Issue #121: render() threw during a move, ui.busy stayed set and every click was ignored from then on. Now
    the move goes on, the footer says what went wrong, and the board takes the next click."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"turn": {"moveRoll": 8, "moveLeft": 8}})
    page.wait_for_function("S.turn.moveLeft === 8")
    # render() reads ui.lastRound near its end: make it throw while the move holds the board, as a state the board
    # does not expect would. (Before the fix the first throw ended the move and left ui.busy set.)
    page.evaluate("""() => { let v = ui.lastRound; window.drawErrors = 0;
      Object.defineProperty(ui, 'lastRound', { configurable: true, set(x) { v = x; },
        get() { if (ui.busy) { drawErrors++; throw new Error('drawing went wrong'); } return v; } }); }""")
    page.evaluate("async () => { await moveHero('3,17'); }")
    assert page.evaluate("[S.heroes.barbarian.x, S.heroes.barbarian.y, ui.busy]") == [3, 17, False]
    assert page.evaluate("drawErrors") > 0
    page.evaluate("async () => { await openDoor('H:3:18'); }")         # the next click still works
    assert page.evaluate("S.doors['H:3:18']") == "open"


def test_a_zargon_turn_plays_in_the_3d_view(page, live_server):
    """Phase 5 (issue #26): Zargon's move comes with its route (an fx "move" event); the board plays it, then the
    attack, holds for the Defend roll, and starts round 2, with the 3D view on screen. (The page runs with reduced
    motion, so the walking itself is off; the order of events and the end state are what is checked.)"""
    go_3d(page)
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]
    for nxt in ("Dwarf's turn", "Elf's turn", "Wizard's turn", "Type go in Claude"):
        end_turn_and_expect(page, nxt)
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {
            "actions": [{"monster": "wm1", "to": [3, 15], "attack": "wizard"}], "narration": "An orc charges!"})
        assert res["ok"], res
        wait_until(page, "!!(S.fx && S.fx.ev)")      # the new state reaches the page after the call returns
        assert page.evaluate("S.fx.ev.map(e => e.type)") == ["move", "mattack"]
        assert page.evaluate("S.fx.ev[0].path.length") == 4                  # three steps: start, two between, end
        page.locator("#cbx button.cbbtn").click()
        sync_api.expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("[b3d.state().monsters.wm1.x, b3d.state().monsters.wm1.y]") == [3, 15]


def test_the_3d_settings_apply_at_once_and_are_remembered(page, live_server):
    """Phase 8 (issue #29): the 3D options, set on the Settings screen (Menu > Settings; the in-game panel is gone,
    Dave 10 Dec 2026). Light graphics keep only the nearest torches (Dave's laptop: 10 frames a second in full);
    walls, camera speed, torchlight and the painted or simple textures go to the 3D view; all of it, and 3D itself,
    survives a reload."""
    expect = sync_api.expect
    go_3d(page)
    page.wait_for_function("b3d.painted().length === 3", timeout=LOAD_3D)   # the painted textures, by default
    assert page.evaluate("b3d.opt.tex") == "painted"
    expect(page.locator("#set3dBtn")).to_have_count(0)
    open_settings(page)
    pick(page, "stGfx", "light")
    page.wait_for_function("b3d.stats().lightsUsed <= 10 && b3d.stats().lights <= 12")
    pick(page, "stWalls", "low")
    pick(page, "stCam", "1.6")
    page.locator("#stTorch").uncheck()
    pick(page, "stTex", "drawn")
    assert page.evaluate(SETTINGS_NOW) == ["light", "low", False, 1.6, "drawn"]
    assert page.evaluate("b3d.stats().torches") == 0
    back_to_game(page)

    page.reload()
    page.wait_for_function("S && S.board")
    # The parchment opens again only while it is under 45 seconds old (board/cards.js checkNote); on a busy
    # machine getting into 3D takes longer, so close it only if it is up.
    if page.locator("#qnote.open").is_visible():
        page.locator("#qnote").click()
    page.wait_for_function("window.b3d && b3d.stats().dungeon > 0", timeout=LOAD_3D)
    assert page.evaluate(SETTINGS_NOW) == ["light", "low", False, 1.6, "drawn"]
    open_settings(page)
    expect_picked(page, "stWalls", "low")
    expect(page.locator("#stTorch")).not_to_be_checked()
    expect_picked(page, "stTex", "drawn")
    back_to_game(page)


def test_the_renderer_choice_is_kept_and_asks_for_a_reload(page, live_server):
    """Issue #135 step 6: Settings > Renderer. The renderer is made once, when the 3D view loads, so another choice
    offers a reload instead of doing nothing; going back to the one in use takes the offer away."""
    expect = sync_api.expect
    go_3d(page)
    assert page.evaluate("b3d.stats().backend") == "webgl"
    open_settings(page)
    show_setting(page, "stRenderer")
    expect_picked(page, "stRenderer", "webgl")
    expect(page.locator("#stRendererNote")).to_contain_text("Drawing with WebGL 2")
    pick(page, "stRenderer", "auto")
    expect(page.locator("#stReload")).to_be_visible()
    assert page.evaluate("localStorage.getItem('hq.renderer')") == "auto"
    pick(page, "stRenderer", "webgl")
    expect(page.locator("#stReload")).to_have_count(0)
    page.evaluate("localStorage.setItem('hq.renderer', 'nonsense')")
    assert page.evaluate("import('/js/renderer.js').then(m => m.rendererChoice())") == "auto"


def test_a_new_browser_starts_in_3d_and_says_so_when_3d_cannot_start(page, live_server):
    """Phase 8 (issue #29): a new browser draws the board in 3D. If the 3D view cannot start (here its script is
    blocked), the board says so in its place; there is no 2D board to fall back to since issue #214 (Dave: the big
    screen may need WebGL). The HUD stays."""
    expect = sync_api.expect
    if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
        pytest.skip("no WebGL 2 in this headless browser")
    browser = page.context.browser
    for broken in (False, True):
        ctx = browser.new_context(reduced_motion="reduce", viewport={"width": 1400, "height": 900})
        ctx.add_init_script(ON_WEBGL)
        try:
            pg = ctx.new_page()
            if broken:
                pg.route("**/js/board3d/board3d.js", lambda route: route.abort())
            pg.goto(live_server.url)
            expect(pg.locator("#banner")).to_contain_text("Barbarian's turn")
            expect(pg.locator("body")).to_have_class(re.compile(r"\bis3d\b"))
            if not broken:
                pg.wait_for_function("window.b3d && b3d.stats().dungeon > 0", timeout=LOAD_3D)
                expect(pg.locator("#view3dBox .no3d")).to_have_count(0)
            else:
                expect(pg.locator("#view3dBox .no3d")).to_contain_text("This board needs 3D graphics")
                expect(pg.locator("#view3dBox .no3d")).to_contain_text("Reload the page")
        finally:
            ctx.close()


def test_an_empty_room_is_dressed_the_same_every_time_and_furniture_clears_it(page, live_server):
    """Room dressing (models.json "decor"): the Barbarian's start room O (x 1-4, y 14-17) has no furniture in
    Quest 1, so it gets a hanging or two on its walls and maybe a heap of skulls in a corner, all inside the room
    and the same after every rebuild. Furniture in the room takes the dressing away. Only for show: nothing of it
    is in game/state."""
    go_3d(page)
    page.wait_for_function("b3d.decor().length === 4", timeout=LOAD_3D)
    page.wait_for_function("b3d.dressed().length > 0")
    first = page.evaluate("b3d.dressed()")
    assert all(0.9 <= d["x"] <= 5.1 and 13.9 <= d["z"] <= 18.1 for d in first), first
    assert any(d["t"] in ("banner", "chains", "weapon_shield") for d in first)
    page.evaluate("b3d.build()")
    assert page.evaluate("b3d.dressed()") == first
    mcp_merge(live_server.mcp_url, {"furniture": {"t1": {"id": "t1", "t": "table", "x": 2, "y": 15, "w": 2, "h": 1}}})
    page.wait_for_function("b3d.dressed().length === 0")


def test_the_camera_follows_the_hero_whose_turn_it_is(page, live_server):
    """Issue #59: when the turn passes, the camera glides over to the next hero (only the spot it looks at moves).
    With "Camera follows the action" off in Settings it stays where the player left it."""
    go_3d(page)
    page.evaluate("b3d.centerOn(13, 9)")
    page.locator("#actions button", has_text="End turn").click()
    sync_api.expect(page.locator("#banner")).to_contain_text("Dwarf's turn")
    dwarf = page.evaluate("S.heroes.dwarf")
    near = f"(t => Math.hypot(t.x - {dwarf['x'] + .5}, t.z - {dwarf['y'] + .5}) < .2)(b3d.target())"
    page.wait_for_function(near)
    open_settings(page)
    show_setting(page, "stFollow")
    page.locator("#stFollow").uncheck()
    back_to_game(page)
    page.evaluate("b3d.centerOn(13, 9)")
    page.locator("#actions button", has_text="End turn").click()
    sync_api.expect(page.locator("#banner")).to_contain_text("Elf's turn")
    page.wait_for_timeout(900)
    assert page.evaluate("b3d.target()") == {"x": 13, "z": 9}
    assert page.evaluate("JSON.parse(localStorage.getItem('hq.settings3d')).follow") is False


def test_a_room_filled_with_rock_gets_no_dressing(page, live_server):
    """Dave, 9 Dec 2026: at the end of Quest 2 every room counts as seen, and the rooms the quest leaves out of
    play (filled with rock) got hangings and skull heaps floating in the dark. A rock room is not dressed."""
    go_3d(page)
    page.wait_for_function("b3d.decor().length === 4", timeout=LOAD_3D)
    page.wait_for_function("b3d.dressed().length > 0")
    room_o = [f"{x},{y}" for y in range(14, 18) for x in range(1, 5)]
    mcp_merge(live_server.mcp_url, {"board": {"rock": room_o}})
    page.wait_for_function("b3d.dressed().every(d => !(d.x > 0.9 && d.x < 5.1 && d.z > 13.9 && d.z < 18.1))")


def test_every_figure_fits_its_square_and_its_rings_show_round_the_base(page, live_server):
    """Dave, 3 Dec 2026: Verag's broad base hid the ring that shows the monster picked for an attack. A base is
    now at most 0.46 squares across from the centre (the model scaled down if needed), and the rings round a
    figure (selected, in reach, the active hero) start just outside its base."""
    go_3d(page)
    page.wait_for_function("b3d.models().includes('verag') && b3d.models().includes('gargoyle')", timeout=LOAD_3D)
    bases = page.evaluate("b3d.bases()")
    assert max(bases.values()) <= 0.46 + 1e-3, bases
    for key in ("verag", "gargoyle", "dread_warrior", "elf"):
        assert page.evaluate(f"b3d.ringOf('{key}')") > bases[key], key
    assert page.evaluate("b3d.ringOf('elf')") == 0.36                   # small bases keep the old ring


def test_a_reveal_lifts_the_dark_in_the_3d_view(page, live_server):
    """Phase 4 (issue #25): opening the door reveals the corridor beyond under veils that fade away (with motion
    on), and the corridor's open ends shade off into the dark. Nothing unexplored is drawn."""
    go_3d(page)
    page.emulate_media(reduced_motion="no-preference")              # the fixture turns motion off; reveals need it
    assert page.evaluate("b3d.stats().fogEdges") == 0                # room O is closed all round
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"x": 3, "y": 17}}, "turn": {"moveRoll": 6, "moveLeft": 6}})
    page.wait_for_function("S.heroes.barbarian.y === 17")
    # Counted, not caught: without a graphics card one frame can take longer than the veils last, so a test that
    # looks for them while they are up (once a frame, or on a timer) can miss them (issue #166).
    veils = page.evaluate("b3d.stats().veils")
    page.evaluate("async () => { await openDoor('H:3:18'); }")
    page.wait_for_function(f"b3d.stats().veils > {veils}")          # the veils over the new squares
    page.wait_for_function("b3d.stats().effects === 0")
    assert page.evaluate("b3d.stats().fogEdges") > 0                 # the corridor runs on into the dark


def test_the_monster_rail_marks_attacks_and_fits(page, live_server):
    """Issue #175: the cards down the right side of the 3D view. Pointing at one marks its monsters, the card of a
    monster that attacks glows, and a crowd of kinds still ends above the log."""
    expect = sync_api.expect
    go_3d(page)
    def mon(i, t, x, y, body=1, **kw):
        return {"id": i, "t": t, "x": x, "y": y, "name": None, "body": body, "maxBody": body, "attack": 3, "defend": 2,
                "move": 8, "mind": 2, **kw}
    mcp_merge(live_server.mcp_url, {"monsters": {"or1": mon("or1", "orc", 3, 15), "or2": mon("or2", "orc", 4, 17),
                                                 "dw1": mon("dw1", "dread_warrior", 4, 18, 3)}})
    rail = page.locator("#monRail")
    expect(rail.locator(".mon")).to_have_count(2)
    expect(rail.locator(".mon .count")).to_have_text(["×2"])
    rail.locator(".mon", has_text="Orc").hover()
    page.wait_for_function("b3d.stats().pointed.sort().join() === 'or1,or2'")
    page.mouse.move(5, 5)
    page.wait_for_function("b3d.stats().pointed.length === 0")
    # The orc attacks: its card glows until the Defend roll is done.
    for nxt in ("Dwarf's turn", "Elf's turn", "Wizard's turn", "Type go in Claude"):
        end_turn_and_expect(page, nxt)
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {"actions": [{"monster": "or1", "attack": "wizard"}],
                                                            "narration": "The orc swings."})
        assert res["ok"], res
        expect(rail.locator(".mon.striking .nm")).to_have_text("Orc")
        page.locator("#cbx button.cbbtn").click()
        expect(page.locator("#round")).to_have_text("Round 2")
        expect(rail.locator(".mon.striking")).to_have_count(0)
    finally:
        dice.set_rng(previous)
    # Every kind at once: two or three columns (the minimap above, issue #214), all of them above the log.
    kinds = ["goblin", "skeleton", "zombie", "abomination", "mummy", "gargoyle", "dread_sorcerer"]
    mcp_merge(live_server.mcp_url, {"monsters": {f"x{i}": mon(f"x{i}", t, 10 + i, 1) for i, t in enumerate(kinds)}})
    expect(rail.locator(".mon")).to_have_count(9)
    log, = boxes(page, "#hudLog")
    cards = page.evaluate("[...document.querySelectorAll('#monRail .mon')].map(e => e.getBoundingClientRect().bottom)")
    assert len(cards) == 9 and all(bottom <= log["y"] for bottom in cards), (cards, log)


def boxes(page, *sels: str) -> list[dict]:
    """The boxes of the first element of each selector, measured together in the page once each is laid out.
    Playwright's bounding_box() does not wait and gives None when the element is being replaced at that moment: the
    rails and the action bar redraw after a click or a state change, which made these tests flaky in the full run."""
    sel = json.dumps(sels)
    laid_out = "s => { const e = document.querySelector(s); return !!e && e.getBoundingClientRect().width > 0; }"
    wait_until(page, f"{sel}.every({laid_out})")
    return page.evaluate(f"""{sel}.map(s => {{ const r = document.querySelector(s).getBoundingClientRect();
        return {{ x: r.x, y: r.y, width: r.width, height: r.height }}; }})""")


def test_the_hud_hotbar(page):
    """Issue #200, phase 3: in 3D the actions are slots with short captions for the long labels (the full label stays
    in the button: the tooltip, the tests), and End turn is a round button beside the bar, not in it."""
    expect = sync_api.expect
    go_3d(page)
    treasure = page.locator("#actions button", has_text="Search treasure")
    expect(treasure.locator(".cap")).to_be_visible()
    expect(treasure.locator(".cap")).to_have_text("Treasure")
    expect(treasure.locator(".lb")).to_be_hidden()
    assert treasure.get_attribute("title").startswith("Search treasure")
    expect(page.locator("#actions button[data-key='Enter']")).to_be_visible()
    bar, end = boxes(page, "#actions", "#actions button[data-key='Enter']")
    assert end["x"] >= bar["x"] + bar["width"], (bar, end)          # beside the bar, not on it
    assert end["width"] > 70                                         # the round button, not a slot


def test_the_hud_corners_and_quiet_status(page):
    """Issue #200, phase 4: in 3D, Menu, Phones and the camera are round icon buttons (the camera's with their keys
    under them), "Synced" is hidden while the connection is fine and shows when it is not, and the log's hero names
    are in the heroes' colours."""
    expect = sync_api.expect
    go_3d(page)
    sels = ("#menuBtn", "#phonesBtn", "#orbitL", "#focus3d", "#orbitR")
    for sel, box in zip(sels, boxes(page, *sels), strict=True):
        assert abs(box["width"] - box["height"]) < 1 and box["width"] < 44, (sel, box)       # round, not a word
    expect(page.locator("#menuBtn .lbl")).to_be_hidden()
    expect(page.locator("#status")).to_contain_text("Synced")
    expect(page.locator("#status")).to_be_hidden()
    page.evaluate("import('/js/board/core.js').then(m => m.setStatus('Reconnecting...'))")
    expect(page.locator("#status")).to_be_visible()
    expect(page.locator("#log .who").first).to_be_visible()


def test_the_hud_small_touches(page, live_server):
    """Issue #200, phase 5: the drawn cursors are served and used in 3D (the sword over what pick.js marks as a
    monster), and a hero's Attack badge pops when its number changes."""
    expect = sync_api.expect
    go_3d(page)
    for name in ("cursor-gauntlet.svg", "cursor-gauntlet-gold.svg", "cursor-sword.svg"):
        assert page.request.get(f"{live_server.url}/img/{name}").status == 200, name
    cur = page.evaluate("""(() => { const c = document.querySelector('#view3dBox canvas'); c.style.cursor = '';
      const plain = getComputedStyle(c).cursor; c.dataset.cur = 'attack'; const sword = getComputedStyle(c).cursor;
      c.dataset.cur = ''; return [plain, sword]; })()""")
    assert "cursor-gauntlet.svg" in cur[0] and "cursor-sword.svg" in cur[1], cur
    badge = page.locator('.hero[data-hero="barbarian"] .badge.atk')
    expect(badge).not_to_have_class(re.compile(r"\bpop\b"))
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"bonusAttack": 1}}})
    expect(badge).to_have_class(re.compile(r"\bpop\b"))


def test_the_hero_drawer_switches_heroes_from_the_rail(page):
    """Issue #206: in 3D the hero window is a drawer beside the rail. With the Barbarian's open, a click on the Dwarf's
    card shows the Dwarf (it only closed the Barbarian's before: the click landed on the drawer's backdrop, Dave
    31 Dec 2026); a click on the open hero's card closes it; a click on the board outside closes it too."""
    expect = sync_api.expect
    go_3d(page)
    page.locator('#heroes [data-hero="barbarian"]').click()
    expect(page.locator("#heroModalTitle")).to_contain_text("Barbarian")
    expect(page.locator('#heroes [data-hero="barbarian"]')).to_have_class(re.compile(r"\bpeek\b"))
    drawer, rail = boxes(page, "#heroModalBody", '#heroes [data-hero="barbarian"]')
    assert drawer["x"] >= rail["x"] + rail["width"], (rail, drawer)   # beside the rail, not over it
    page.locator('#heroes [data-hero="dwarf"]').click()
    expect(page.locator("#heroModal")).to_be_visible()
    expect(page.locator("#heroModalTitle")).to_contain_text("Dwarf")
    expect(page.locator('#heroes .peek')).to_have_count(1)
    page.locator('#heroes [data-hero="dwarf"]').click()
    expect(page.locator("#heroModal")).to_be_hidden()
    page.locator('#heroes [data-hero="elf"]').click()
    expect(page.locator("#heroModalTitle")).to_contain_text("Elf")
    page.mouse.click(1100, 450)
    expect(page.locator("#heroModal")).to_be_hidden()


def test_the_monster_drawer_opens_beside_the_rail_and_switches(page, live_server):
    """Issue #208: in 3D the monster details are a drawer beside the monster rail, level with the clicked card, which
    glows. A click on another card switches it, on the open one closes it; the crosshair selects that monster."""
    expect = sync_api.expect
    go_3d(page)
    h = page.evaluate("S.heroes.barbarian")
    def mon(i, t, dx, body, full, **kw):
        return {"id": i, "t": t, "x": h["x"] + dx, "y": h["y"], "body": body, "maxBody": full, "attack": 3,
                "defend": 3, "mind": 2, "move": 6, **kw}
    mcp_merge(live_server.mcp_url, {"monsters": {"or1": mon("or1", "orc", 1, 1, 1), "ab1": mon("ab1", "abomination", 2, 1, 2)}})
    rail, box = page.locator("#monRail"), page.locator("#monModal")
    rail.locator(".mon", has_text="Abomination").click()
    expect(page.locator("#monModalTitle")).to_have_text("Abomination")
    expect(rail.locator(".mon.peek")).to_have_count(1)
    expect(box.locator(".md-meds .med")).to_have_count(4)
    expect(box.locator(".md-row .pip")).to_have_count(2)
    expect(box.locator(".md-row .pip.lost")).to_have_count(1)
    drawer, card = boxes(page, "#monModalBody", "#monRail .mon.peek")
    assert drawer["x"] + drawer["width"] <= card["x"], (drawer, card)     # beside the rail
    assert drawer["y"] <= card["y"] + card["height"] / 2 <= drawer["y"] + drawer["height"], (drawer, card)
    rail.locator(".mon", has_text="Orc").click()
    expect(page.locator("#monModalTitle")).to_have_text("Orc")
    expect(rail.locator(".mon.peek")).to_have_count(1)
    rail.locator(".mon", has_text="Orc").click()
    expect(box).to_be_hidden()
    expect(rail.locator(".mon.peek")).to_have_count(0)
    rail.locator(".mon", has_text="Abomination").click()
    box.locator('[data-select="ab1"]').click()
    expect(box).to_be_hidden()
    expect(rail.locator(".mon.sel")).to_contain_text("Abomination")


def test_the_minimap_follows_the_camera(page):
    """Issue #214: in 3D a round minimap in the top-right corner draws the board around the spot the camera looks at,
    with the heroes on it and a wedge for what the camera sees; the wedge turns when the camera orbits. Only what the
    heroes have seen is drawn: the fog covers the rest."""
    expect = sync_api.expect
    go_3d(page)
    mini = page.locator("#miniMap")
    expect(page.locator("#mapBtn")).to_be_visible()
    expect(mini.locator(".mm-hero")).to_have_count(4)
    expect(mini.locator(".fog")).to_have_count(1)
    wait_until(page, "(document.querySelector('#miniMap .mm-wedge').getAttribute('points') || '').length > 0")
    before = mini.locator(".mm-wedge").get_attribute("points")
    page.keyboard.press("e")
    wait_until(page, f"document.querySelector('#miniMap .mm-wedge').getAttribute('points') !== {json.dumps(before)}")
    ring, quest, rail_top = boxes(page, "#mapBtn", ".side .quest", "#orbitR")
    assert quest["y"] >= ring["y"] + ring["height"], (ring, quest)       # the quest's plaque under the ring
    assert quest["y"] >= rail_top["y"] + rail_top["height"], (rail_top, quest)   # and clear of the round buttons


def test_the_big_map_opens_and_sends_the_camera(page):
    """Issue #214: a click on the minimap, or M, opens the big map in the game's frame with the heroes listed; a click
    on a square glides the camera there and closes the map, and the camera stays there until the active hero moves
    (follow used to pull it back on the next update); M and Escape close it."""
    expect = sync_api.expect
    go_3d(page)
    modal = page.locator("#mapModal")
    page.locator("#mapBtn").click()
    expect(modal).to_be_visible()
    expect(page.locator("#bigMapTitle")).to_have_text("Map")
    expect(page.locator("#bigMapSide .bm-row")).to_have_count(4)     # the heroes; no monster is in sight yet
    expect(page.locator("#bigMapSide")).to_contain_text("None in sight")
    expect(page.locator("#bmCentre")).to_contain_text("Barbarian")
    page.keyboard.press("m")
    expect(modal).to_be_hidden()
    page.keyboard.press("m")
    expect(modal).to_be_visible()
    page.locator("#bmWhole").click()
    before = page.evaluate("b3d.controls.target.toArray()")
    # the board square (20, 10), far from the heroes at the start of Quest 1, in screen pixels of the big map
    pt = page.evaluate("""() => { const svg = document.getElementById('bigMap'), m = svg.getScreenCTM();
        const p = new DOMPoint(20.5 * 40, 10.5 * 40).matrixTransform(m); return [p.x, p.y]; }""")
    page.mouse.click(pt[0], pt[1])
    expect(modal).to_be_hidden()
    wait_until(page, "Math.abs(b3d.controls.target.x - 20.5) < .05 && Math.abs(b3d.controls.target.z - 10.5) < .05")
    assert before != page.evaluate("b3d.controls.target.toArray()")
    # the camera's follow does not pull it straight back to the Barbarian on the next update (he has not moved)
    page.evaluate("import('/js/board/core.js').then(m => m.requestRender())")
    page.wait_for_timeout(900)
    assert abs(page.evaluate("b3d.controls.target.x") - 20.5) < .05
    page.keyboard.press("m")
    expect(modal).to_be_visible()
    page.keyboard.press("Escape")
    expect(modal).to_be_hidden()
