"""Headless browser smoke test of the board against a live server.

Plays one full round the way the table does: the Barbarian rolls to move and asks for a search,
Claude (here an MCP client) resolves it, every hero ends their turn, the banner tells Dave to type ZT,
Claude ends Zargon's turn, and round 2 starts with a round backup on disk.

Skipped when Playwright or a usable browser is missing. Playwright's own Chromium is used when
installed (``playwright install chromium``), otherwise the installed Edge or Chrome.
"""

from __future__ import annotations

import asyncio
import json
import re
import threading
import time
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

pytestmark = pytest.mark.ui        # the slow browser tests: `pytest -m "not ui"` skips them (pyproject.toml)

from mcp import ClientSession  # noqa: E402
from mcp.client.streamable_http import streamable_http_client  # noqa: E402

from hqgm import backups, dice  # noqa: E402

# Room to breathe (Dave's machine runs his own server and its voice while the suite runs; the 3D view renders
# in software, on the CPU, so a busy machine makes everything slower). The defaults only cap how long a test waits
# for something that does happen, so a passing test is no slower; a broken one fails later, not never.
EXPECT_TIMEOUT = 20_000          # expect(...): was Playwright's 5 s
ACTION_TIMEOUT = 60_000          # clicks and wait_for_function: was 30 s
LOAD_3D = 90_000                 # the 3D view loading its models, painted textures and room dressing
sync_api.expect.set_options(timeout=EXPECT_TIMEOUT)

QUEST1 = json.loads((Path(__file__).resolve().parents[1] / "data/quests/base/quest1.json").read_text(encoding="utf-8"))

# The browser tests draw with WebGL 2, whatever this computer offers (issue #135 step 6): the WebGPU picture is checked
# by eye. Only when nothing is chosen yet, so a test that picks a renderer and reloads keeps it.
ON_WEBGL = "if (localStorage.getItem('hq.renderer') === null) localStorage.setItem('hq.renderer', 'webgl')"


class AllSkulls:
    """Fixed dice for the test: every combat die a skull, every red die a 1."""

    def choice(self, seq):
        return "skull"

    def randint(self, a, b):
        return a


def mcp_call(url: str, tool: str, args: dict) -> dict:
    """Call one MCP tool from a separate thread (Playwright's sync API owns this thread's event loop)."""
    out: dict = {}

    async def go() -> None:
        async with streamable_http_client(url) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                out.update((await s.call_tool(tool, args)).structured_content)

    t = threading.Thread(target=lambda: asyncio.run(go()))
    t.start()
    t.join(timeout=ACTION_TIMEOUT / 1000)
    return out


def mcp_merge(url: str, patch: dict) -> dict:
    """Read game/state and merge ``patch`` into it over MCP, like Claude does.

    Runs in its own thread with its own event loop, because Playwright's sync API owns this one.
    """
    out: dict = {}

    async def go() -> None:
        async with streamable_http_client(url) as streams:
            async with ClientSession(streams[0], streams[1]) as s:
                await s.initialize()
                state = (await s.call_tool("get_doc", {"path": "game/state"})).structured_content
                res = await s.call_tool("write_doc", {"path": "game/state", "data": patch, "if_version": state["version"]})
                out.update(res.structured_content)

    t = threading.Thread(target=lambda: asyncio.run(go()))
    t.start()
    t.join(timeout=ACTION_TIMEOUT / 1000)
    assert out.get("ok"), out
    return out


@pytest.fixture
def page(live_server):
    with sync_api.sync_playwright() as p:
        browser = None
        for kw in ({}, {"channel": "msedge"}, {"channel": "chrome"}):
            try:
                # SwiftShader gives headless Chromium WebGL, for the 3D view.
                browser = p.chromium.launch(args=["--enable-unsafe-swiftshader", "--use-angle=swiftshader"], **kw)
                break
            except Exception:
                continue
        if browser is None:
            pytest.skip("no Chromium, Edge or Chrome available to Playwright")
        ctx = browser.new_context(reduced_motion="reduce", viewport={"width": 1400, "height": 900})
        ctx.add_init_script(ON_WEBGL)
        # 3D is the default view (phase 8); most tests click the 2D board, so a fresh browser starts there here.
        # (Only when nothing is saved yet: a test that picks 3D and reloads keeps it.)
        ctx.add_init_script("if (localStorage.getItem('hq.boardView') === null) localStorage.setItem('hq.boardView', '2d')")
        pg = ctx.new_page()
        pg.set_default_timeout(ACTION_TIMEOUT)
        errors: list[str] = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(live_server.url)
        # A new tab opens on the title screen (issue #67); Continue goes into the game. A reload in the same tab
        # goes straight back to the game, so the tests' page.reload() calls never see it again.
        expect_ = sync_api.expect
        expect_(pg.locator("#title")).to_be_visible()
        pg.locator("#tsContinue").click()
        expect_(pg.locator("#title")).to_be_hidden()
        # A new game opens with the quest's parchment (read aloud to all players); it stays up until clicked.
        expect_(pg.locator("#qnote.parchment.open")).to_be_visible()
        expect_(pg.locator("#qnTitle")).to_have_text("Quest 1: The Trial")
        expect_(pg.locator("#qnText")).to_contain_text("You have learned well, my friends.")
        pg.locator("#qnote").click()
        expect_(pg.locator("#qnote")).to_be_hidden()
        yield pg
        browser.close()
        assert not errors, errors


def end_turn_and_expect(page, banner_text: str) -> None:
    button = page.locator("#actions button", has_text="End turn")
    sync_api.expect(button).to_be_enabled()
    button.click()
    sync_api.expect(page.locator("#banner")).to_contain_text(banner_text)


@pytest.mark.smoke
def test_board_plays_a_hero_round_and_a_zargon_turn(page, live_server):
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")

    # Hero turn: roll to move fills the dice tray with two red dice.
    page.locator("#actions button", has_text="Roll to move").click()
    expect(page.locator("#dice .die.red")).to_have_count(2)

    # M3: the quest map is off limits to the page, and moves and doors go through the server.
    denied = page.evaluate("db.doc('zargon/quest1').get().then(() => 'read', e => e.code)")
    assert denied == "permission-denied"
    expect(page.locator("#qname")).to_have_text("Quest 1: The Trial")
    # M4: the page cannot write game/state at all; a known roll is set the way Claude would set it.
    assert page.evaluate("db.doc('game/state').merge({round: 9}).then(() => 'wrote', e => e.code)") == "permission-denied"
    mcp_merge(live_server.mcp_url, {"turn": {"moveRoll": 8, "moveLeft": 8}})
    page.wait_for_function("S.turn.moveLeft === 8")
    page.evaluate("async () => { await moveHero('3,17'); }")                      # 5 server steps
    assert page.evaluate("[S.heroes.barbarian.x, S.heroes.barbarian.y, S.turn.moveLeft]") == [3, 17, 3]
    page.evaluate("async () => { await openDoor('H:3:18'); }")
    assert page.evaluate("S.doors['H:3:18']") == "open"
    page.evaluate("async () => { await moveHero('3,18'); }")
    assert page.evaluate("S.doors['H:7:18']") == "closed"           # the corridor came into view
    assert page.evaluate("Object.values(S.blocked).map(b => b.id)") == ["b4"]

    # A search resolves at once on the server (8 Dec 2026): its scroll opens and nothing waits for Claude.
    page.locator("#actions button", has_text="Search doors").click()
    expect(page.locator("#qnote.open")).to_be_visible()
    expect(page.locator("#qnTitle")).to_have_text("Secret doors")
    expect(page.locator("#requests")).to_be_empty()
    expect(page.locator("#log")).to_contain_text("find no secret doors")
    page.locator("#qnote").click()
    expect(page.locator("#qnote")).to_be_hidden()
    sk = next(m for m in QUEST1["monsters"] if m["id"] == "sk1")
    # A monster on the board, so the round does not skip Zargon's turn.
    mcp_merge(live_server.mcp_url, {"monsters": {"sk1": {**sk, "x": 6, "y": 18, "maxBody": sk["body"]}}})   # down the corridor

    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")
    end_turn_and_expect(page, "Type go in Claude")

    # Zargon's turn, the M5 way: one zargon_turn call. The skeleton walks up the corridor and attacks.
    # The test server runs in this process, so the dice can be fixed: every die is a skull.
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {
            "actions": [{"monster": "sk1", "to": [4, 18], "attack": "barbarian"}],
            "narration": "A skeleton rattles out of the dark."})
        assert res["ok"] and res["defensesWaiting"][0]["hits"] == 2, res
        # The battle panel holds the Defend button; the defense is an intent, then the server starts round 2.
        page.locator("#cbx button.cbbtn").click()
        expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert page.evaluate("S.pending.length") == 0
    assert page.evaluate("S.heroes.barbarian.body") == 6                # 2 skulls, no shields: -2
    expect(page.locator("#log")).to_contain_text("A skeleton rattles out of the dark.")

    # The round-2 backup is written by the server as the round starts; give the file a moment.
    deadline = time.time() + 5
    while True:
        labels = [p.name.rsplit("-", 1)[-1] for p in backups.list_backups(live_server.save)]
        if labels == ["r1.json", "r2.json"] or time.time() > deadline:
            break
        time.sleep(0.05)
    assert labels == ["r1.json", "r2.json"]


def test_zargon_plays_by_himself_when_the_setting_is_on(page, live_server):
    """Issue #105 step 1: switched on in Settings, the last hero's End turn is enough. The banner says the monsters
    stir (nobody is asked to type go), the orc attacks, and the Defend roll starts round 2."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    page.locator("#tsSettingsBtn").click()
    expect_picked(page, "stWho", "app")                              # Claude in the Claude app, by default
    pick(page, "stWho", "table")
    page.wait_for_function("S.autoZargon === true")
    page.locator('#title .ts-panel[data-panel="settings"] [data-back]').click()
    page.locator("#tsContinue").click()
    orc = {"id": "wm1", "t": "orc", "x": 3, "y": 15, "name": None, "body": 1, "maxBody": 1, "attack": 3, "defend": 2,
           "move": 8, "mind": 2}
    mcp_merge(live_server.mcp_url, {"monsters": {"wm1": orc}})
    previous = dice.set_rng(AllSkulls())
    try:
        for nxt in ("Dwarf's turn", "Elf's turn", "Wizard's turn", "His monsters stir"):
            end_turn_and_expect(page, nxt)
        page.locator("#cbx button.cbbtn").click()                     # the attack came by itself: roll Defend
        expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    page.reload()                                                     # kept in the save, not in this browser
    page.wait_for_function("window.S && S.autoZargon === true")


def test_who_speaks_for_zargon_is_chosen_in_settings(page, live_server):
    """Issue #105 step 2, as issue #157 shows it: the models to choose from come from the server, and so does why he
    cannot speak (a test never has a Claude account). They show under the voice card only; choosing that card turns on
    "the table plays him" with a model, and the choice is kept in the save."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    page.locator("#tsSettingsBtn").click()
    expect(page.locator("#stWords")).to_have_count(0)
    pick(page, "stWho", "voice")
    page.wait_for_function("S.autoZargon === true && S.zargonVoice === 'opus'")
    expect(page.locator("#stWords input")).to_have_count(3)
    expect(page.locator("#stZargonNote")).to_contain_text("HQGM_ANTHROPIC_API_KEY")
    pick(page, "stWords", "sonnet")
    page.wait_for_function("S.zargonVoice === 'sonnet'")
    expect_picked(page, "stWords", "sonnet")
    pick(page, "stWho", "table")                                      # in silence: the table still plays him
    page.wait_for_function("S.autoZargon === true && S.zargonVoice === ''")
    pick(page, "stWho", "voice")                                      # the voice last chosen comes back
    page.wait_for_function("S.zargonVoice === 'sonnet'")


def wait_until(page, expr: str, timeout: int = ACTION_TIMEOUT) -> None:
    """Wait until ``expr`` resolves to something true: an expression that gives a promise, such as
    ``import('/js/board/core.js').then(m => ...)`` to read a module's state. ``page.wait_for_function`` cannot do that:
    it takes the promise itself for true and returns at once, so such a wait never waited (found in the Firestorm test,
    which then read the log before the spell was done). Polls in the page every 100 ms."""
    page.evaluate("""async ([expr, ms]) => {
        const test = new Function(`return (${expr});`), end = performance.now() + ms;
        while (!(await test())) {
            if (performance.now() > end) throw new Error(`timed out after ${ms} ms waiting for ${expr}`);
            await new Promise(r => setTimeout(r, 100));
        }
    }""", [expr, timeout])


def keep_cards_up(page) -> None:
    """A revealed card closes by itself after 13 seconds. On a busy machine a test that checks what the board holds back
    while the card is up, then clicks it away, could see it close first and wait for nothing (issue #159). Keep cards
    up until clicked, for this page (not after a reload)."""
    page.evaluate("import('/js/board/cards.js').then(m => { m.REVEAL.ms = 10 * 60 * 1000; })")


def dismiss_card(page, card: str) -> None:
    """Spells and potions flip their card up big for everyone; at the table a player clicks it away."""
    view = page.locator("#cardView")
    sync_api.expect(view).to_be_visible()
    sync_api.expect(page.locator("#cvFront img")).to_have_attribute("alt", card)
    view.click()
    sync_api.expect(view).to_be_hidden()


def test_the_board_recovers_when_the_connection_drops_during_an_action(page, live_server):
    """Issue #72: a request whose socket closed before the reply never settled, so every later action queued
    behind it and the board froze until a reload. Now it fails with "disconnected" and the next one goes through."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    # The next action frame closes the socket instead of going out, as if the network dropped mid-action.
    page.evaluate("""() => {
      const send = WebSocket.prototype.send;
      WebSocket.prototype.send = function (text) {
        if (/"op":"act"/.test(text)) { WebSocket.prototype.send = send; this.close(); return; }
        return send.call(this, text);
      };
    }""")
    page.locator("#actions button", has_text="Roll to move").click()
    expect(page.locator("#status")).to_contain_text("Synced")      # reconnected and resynced
    expect(page.locator("#dice .die.red")).to_have_count(0)
    page.locator("#actions button", has_text="Roll to move").click()
    expect(page.locator("#dice .die.red")).to_have_count(2)
    assert page.evaluate("ui.busy") is False

def test_spells_and_items_from_the_board(page, live_server):
    """M6: the spell picker, the Use and Give buttons in the hero popup, and effect badges."""
    keep_cards_up(page)
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]      # wm1
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 14]})["ok"]      # wm2
    assert mcp_call(live_server.mcp_url, "gm_adjust", {
        "patch": {"items": {"wizard": ["Potion of Strength", "Potion of Defense"], "barbarian": ["Potion of Battle"]},
                  "heroes": {"barbarian": {"x": 4, "y": 16}}},
        "reason": "Test kit."})["ok"]

    # Potion of Battle: the attack waits after the roll; the hero rerolls before the orc defends.
    page.locator("#actions button", has_text="Attack").first.click()
    page.locator("#actions button", has_text="Reroll (Potion of Battle)").click()
    dismiss_card(page, "Potion of Battle")
    page.wait_for_function("S.itemsUsed && S.itemsUsed.barbarian && S.itemsUsed.barbarian.includes('Potion of Battle')")
    assert page.evaluate("S.turn.actionDone") is True and page.evaluate("!S.turn.attackRoll")
    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")

    # Spell picker: Tempest on the orc.
    page.locator("#actions button", has_text="Cast spell").click()
    expect(page.locator("#spellModal")).to_be_visible()
    page.locator('#spellModal [data-spell="Tempest"]').click()
    page.locator("#spellModal button.tgt", has_text="wm2").click()
    expect(page.locator("#spellModal")).to_be_hidden()
    dismiss_card(page, "Tempest")
    assert page.evaluate("S.monsters.wm2.skipRound") == 1
    assert page.evaluate("S.spellsUsed.wizard") == ["Tempest"]
    # Cast once per quest: the card is now stamped and cannot be picked again.
    page.evaluate("openSpells()")
    expect(page.locator('#spellModal [data-spell="Tempest"]')).to_be_disabled()
    page.evaluate("closeSpells()")

    # Hero popup: drink the Potion of Strength, give the Potion of Defense to the Elf.
    page.locator('#heroes [data-hero="wizard"]').click()
    page.locator('#heroModal button[data-use="0"]').click()
    dismiss_card(page, "Potion of Strength")
    expect(page.locator("#heroModal .fxchip")).to_contain_text("+2 attack")
    page.locator('#heroModal button[data-give="0"]').click()
    page.locator("#heroModal button.tgt", has_text="Elf").click()
    page.wait_for_function("S.items.elf && S.items.elf.includes('Potion of Defense')")
    assert page.evaluate("S.items.wizard") == []
    expect(page.locator('#heroes [data-hero="wizard"] .fxchip')).to_contain_text("+2 attack")
    # A weapon is given the same way (Dave, 12 Dec 2026): the Wizard hands the weapon in his hand to the Dwarf.
    held = page.evaluate("S.heroes.wizard.weapon")
    page.locator('#heroModal button[data-givew="0"]').click()
    page.locator("#heroModal button.tgt", has_text="Dwarf").click()
    # The Dwarf takes it as a weapon if he can fight with it, or carries it among his items if not. (Wait for
    # that, not for the Wizard to lose it: a hero with no weapons list has nothing to lose before the reply.)
    page.wait_for_function(f"[...(S.heroes.dwarf.weapons || []), ...((S.items || {{}}).dwarf || [])].includes({held!r})")
    assert page.evaluate("S.heroes.wizard.weapon") != held


def test_a_spell_plays_after_its_card_is_closed(page, live_server, rig):
    """Dave, 14 Dec 2026: the spell card hid the monster falling. A fire spell's outcome waits for the card: while
    it is up the slain orc still stands (held) and the resist roll is not thrown; once it is closed the fire plays,
    the dice are thrown and then the orc falls. (The server runs in this process, so rig fixes its dice.)"""
    keep_cards_up(page)
    expect = sync_api.expect
    rig(reds=(2,))                                     # the orc fails to resist (5 or 6 saves)
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]      # wm1
    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")
    # In 3D, noting what the view is asked to play (15 Dec 2026: the event's id overwrote the animation's name on
    # the way, so the 3D view was asked for an unknown spell and no fire was ever drawn).
    choose_view(page, "3d")
    page.wait_for_function("window.b3d && b3d.stats().figures > 0", timeout=LOAD_3D)
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const play = m.fx.spell; window.played = [];
        m.fx.spell = r => { const ms = play(r); window.played.push({ ...r, ms }); return ms; }; })""")
    page.locator("#actions button", has_text="Cast spell").click()
    page.locator('#spellModal [data-spell="Fire of Wrath"]').click()
    page.locator("#spellModal button.tgt", has_text="wm1").click()
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("S.fx && S.fx.ev && S.fx.ev[0].type === 'spell'")
    ev = page.evaluate("S.fx.ev[0]")
    assert ev["fx"] == "fireWrath" and ev["d"]["id"] == "wm1" and ev["kill"] and ev["resist"] == [2]
    ghosts = "import('/js/board/fx.js').then(m => Object.keys(m.held.ghosts))"
    thrown = "!!document.querySelector('#diceThrow.on')"
    page.wait_for_timeout(600)
    assert page.evaluate(thrown) is False              # the resist roll waits for the card
    assert page.evaluate(ghosts) == ["wm1"]            # gone from the state, still drawn while the card is up
    assert page.evaluate("window.played") == []        # and so does the fire
    # The result is not given away either (Dave, 15 Dec 2026): the log stops at the cast, the tray at the last roll.
    expect(page.locator("#log")).to_contain_text("casts Fire of Wrath")
    expect(page.locator("#log")).not_to_contain_text("destroyed")
    expect(page.locator("#dice")).not_to_contain_text("resists")
    shown = "import('/js/board/core.js').then(m => 'wm1' in m.shownState().monsters)"
    assert page.evaluate(shown)                        # with its name and Body marks, in 3D and on the 2D board
    # The dice are up for under two seconds, and without a graphics card a 3D frame can take three, so a test that
    # looks once a frame misses them: note the throw when it happens.
    page.evaluate("""() => new MutationObserver(() => { if (document.querySelector('#diceThrow.on')) window.thrown = true; })
        .observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] })""")
    dismiss_card(page, "Fire of Wrath")
    page.wait_for_function("window.played.length === 1")
    cast = page.evaluate("window.played[0]")
    assert cast["fx"] == "fireWrath" and cast["at"] == [4, 17] and cast["ms"] > 0, cast
    page.wait_for_function("window.thrown === true")
    wait_until(page, f"{ghosts}.then(k => k.length === 0)")
    wait_until(page, f"{shown}.then(there => !there)")
    expect(page.locator("#log")).to_contain_text("destroyed")
    expect(page.locator("#dice")).to_contain_text("resists")


def test_a_wounded_monster_keeps_its_body_until_the_spell_lands(page, live_server, rig):
    """Dave, 15 Dec 2026: a mummy's Body marks dropped while the fire was still flying. The board draws the Body it
    had until then; once the spell has played nothing is held back any more."""
    keep_cards_up(page)
    expect = sync_api.expect
    rig(reds=(2,))
    r = mcp_call(live_server.mcp_url, "place_monster", {"type": "mummy", "at": [4, 17]})
    full = r["monster"]["maxBody"]
    for who in ("Dwarf", "Elf", "Wizard"):
        end_turn_and_expect(page, f"{who}'s turn")
    page.locator("#actions button", has_text="Cast spell").click()
    page.locator('#spellModal [data-spell="Fire of Wrath"]').click()
    page.locator("#spellModal button.tgt", has_text="wm1").click()
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function(f"S.monsters.wm1.body === {full - 1}")          # the server has the wound
    shown = "import('/js/board/core.js').then(m => m.shownState().monsters.wm1.body)"
    assert page.evaluate(shown) == full
    expect(page.locator("#board title", has_text=f"Body {full}").first).to_be_attached()
    dismiss_card(page, "Fire of Wrath")
    wait_until(page, f"{shown}.then(b => b === {full - 1})")
    page.wait_for_function("!ui.heldLog.length && !ui.heldDice && !Object.keys(ui.heldMonsters).length")
    expect(page.locator("#log")).to_contain_text("takes 1 damage")


def test_the_version_shows_in_the_2d_footer_and_on_the_title_screen(page, live_server):
    """Dave, 10 Dec 2026: a way to see the version on the board (hqgm/version.py, /api/version). In 3D the
    footer is hidden; the title screen (Menu) shows it in either view."""
    from hqgm import __version__
    expect = sync_api.expect
    expect(page.locator("#appVersion2d")).to_contain_text("v" + __version__)
    go_3d(page)
    expect(page.locator("#appVersion2d")).to_be_hidden()
    page.locator("#menuBtn").click()
    expect(page.locator("#appVersionTitle")).to_contain_text("v" + __version__)


def test_armor_found_mid_quest_is_put_on_from_the_hero_popup(page, live_server):
    """Dave, 10 Dec 2026: Borin's Armor found in Quest 7 sat in the Dwarf's items until the armory. Now the hero
    popup offers Put on, on the hero's own turn."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"items": {"barbarian": ["Helmet"]}},
                                                       "reason": "Test kit."})["ok"]
    defend = page.evaluate("S.heroes.barbarian.defend")
    page.locator('#heroes [data-hero="barbarian"]').click()
    page.locator('#heroModal button[data-wear="0"]').click()
    page.wait_for_function("S.heroes.barbarian.armorPieces && S.heroes.barbarian.armorPieces.includes('Helmet')")
    assert page.evaluate("S.heroes.barbarian.defend") == defend + 1
    assert page.evaluate("S.items.barbarian") == []
    expect(page.locator('#heroModal button[data-wear]')).to_have_count(0)


def close_ending(page) -> None:
    """The ending scroll end_quest puts up stays until clicked (the players read it before the armory). Then the
    title screen opens by itself at the quest book (issue #69; Dave, 11 Dec 2026: everything between quests is on
    the title screen); Back to its between-quests menu, as a player going to the armory first would."""
    expect = sync_api.expect
    expect(page.locator("#qnote.ending")).to_be_visible()
    page.locator("#qnote").click()
    expect(page.locator("#qnote")).to_be_hidden()
    expect(page.locator("#tsBookPanel")).to_be_visible()
    page.locator("#tsBookPanel [data-back]").click()
    expect(page.locator("#tsMenu")).to_be_visible()
    expect(page.locator("#tsContinue")).to_be_hidden()                # no quest to go back to
    expect(page.locator("#tsRestart")).to_be_hidden()
    expect(page.locator("#tsArmoryBtn")).to_be_visible()


def open_armory(page):
    """The between-quests menu's Armory: the armory panel on the title screen."""
    page.locator("#tsArmoryBtn").click()
    sync_api.expect(page.locator("#tsArmoryPanel")).to_be_visible()
    return page.locator("#armoryBody")


def test_armory_between_quests(page, live_server):
    """M7: after end_quest the board opens the armory; buying a Helmet raises the Barbarian's defend."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"barbarian": {"gold": 300}}},
                                                       "reason": "The heroes found a chest."})["ok"]
    assert mcp_call(live_server.mcp_url, "end_quest", {"outcome": "won"})["ok"]
    close_ending(page)
    armory = open_armory(page)
    armory.locator('button[data-buy="Helmet"]').click()
    page.wait_for_function("S.heroes.barbarian.defend === 3")
    expect(armory.locator('.ar-hero[data-ahero="barbarian"]')).to_contain_text("175g")   # the party's cards
    expect(armory.locator('button[data-buy="Plate Mail"]')).to_be_disabled()
    page.locator("#tsArmoryPanel [data-back]").click()                # Done: back to the between-quests menu
    expect(page.locator("#tsMenu")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#title")).to_be_visible()                    # between quests the title stays up
    campaign = mcp_call(live_server.mcp_url, "get_campaign", {})
    assert campaign["heroes"]["barbarian"]["armor"] == ["Helmet"] and campaign["completed"] == [1]


def test_the_quest_book_starts_the_next_quest_between_quests(page, live_server):
    """Issue #69: when a quest ends, the quest book opens once its scroll is read: Quest 1 done, Quest 2 next with
    Start, later quests locked, the party's gold at a glance. Start sets up Quest 2 with the campaign's heroes.
    Picked on the title screen it is a panel there, like Load and Settings (Dave, 11 Dec 2026), with Back to the
    menu; starting a quest from it goes straight into the game."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    page.locator("#menuBtn").click()                                  # mid-quest it can be read, not started from
    page.locator("#tsBook").click()
    expect(page.locator("#tsBookPanel")).to_be_visible()
    expect(page.locator("#tsQbSub")).to_have_text("Quest 1 is in progress.")
    expect(page.locator("#tsQbBody [data-start]")).to_have_count(0)
    page.locator("#tsBookPanel [data-back]").click()
    expect(page.locator("#tsMenu")).to_be_visible()
    page.locator("#tsContinue").click()
    expect(page.locator("#title")).to_be_hidden()
    # No hero left on the board (Dave, 10 Dec 2026: all escaped in Quest 9): phase "over", but the quest is not
    # ended until Claude ends it, so the book stays shut and the board waits for the ending scroll.
    page.evaluate("S.phase = 'over'; window.render()")                 # as the server sends it then
    page.wait_for_timeout(600)
    expect(page.locator("#title")).to_be_hidden()
    assert mcp_call(live_server.mcp_url, "end_quest", {"outcome": "won"})["ok"]
    expect(page.locator("#qnote.ending")).to_be_visible()
    page.locator("#qnote").click()
    book = page.locator("#tsBookPanel")                                # the title screen comes up at the book
    expect(book).to_be_visible()
    rows = book.locator(".qb-q")
    expect(rows).to_have_count(14)
    expect(rows.nth(0)).to_contain_text("Completed")
    expect(rows.nth(1)).to_contain_text("The Rescue of Sir Ragnar")
    expect(rows.nth(1)).to_contain_text("Next quest")
    expect(rows.nth(2)).to_contain_text("Locked")
    expect(book.locator("[data-start]")).to_have_count(1)
    expect(book.locator(".qb-hero")).to_have_count(4)
    expect(book.locator(".qb-hero").first).to_contain_text("gold")
    book.locator("[data-back]").click()                               # the between-quests menu leads with the book
    expect(page.locator("#tsContinue")).to_be_hidden()
    expect(page.locator("#tsBook")).to_have_class(re.compile(r"\bprimary\b"))
    expect(page.locator("#tsBook")).to_be_focused()
    page.reload()                                                      # a page opened between quests: the title
    expect(page.locator("#title")).to_be_visible()
    expect(page.locator("#tsArmoryBtn")).to_be_visible()
    page.locator("#tsBook").click()
    expect(book).to_be_visible()
    book.locator("[data-start='2']").click()
    expect(page.locator("#title")).to_be_hidden()
    expect(page.locator("#qnTitle")).to_have_text("Quest 2: The Rescue of Sir Ragnar")   # its parchment
    page.wait_for_function("S.quest === 2 && S.phase === 'heroes'")


def test_the_armory_filters_by_use_and_what_the_hero_can_buy(page, live_server):
    """Playtest (Dave, 29 Nov 2026): filter the shop by Attack, Defend, Potions, Tools, and hide what the
    hero cannot buy (too dear, owned, or not for them)."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"wizard": {"gold": 200}}},
                                                       "reason": "The heroes found a chest."})["ok"]
    assert mcp_call(live_server.mcp_url, "end_quest", {"outcome": "won"})["ok"]
    close_ending(page)
    open_armory(page)
    shop = page.locator("#armoryBody button[data-buy]")
    page.locator('#armoryBody [data-ahero="wizard"]').click()
    page.locator('#armoryBody [data-akind="potion"]').click()
    expect(page.locator('#armoryBody button[data-buy="Potion of Speed"]')).to_be_visible()
    expect(page.locator('#armoryBody button[data-buy="Helmet"]')).to_have_count(0)
    names = shop.evaluate_all("bs => bs.map(b => b.dataset.buy)")
    assert set(names) == {"Potion of Battle", "Potion of Dexterity", "Potion of Restoration", "Potion of Speed",
                          "Venom Antidote"}
    page.locator('#armoryBody [data-akind="attack"]').click()
    assert "Holy Water" in shop.evaluate_all("bs => bs.map(b => b.dataset.buy)")
    page.locator("#armoryBody [data-abuyable]").check()
    # 200 gold: no Crossbow (not for the Wizard), no Holy Water (400g), no Dagger (he owns one); the Staff fits.
    names = shop.evaluate_all("bs => bs.map(b => b.dataset.buy)")
    assert names and "Crossbow" not in names and "Holy Water" not in names and "Staff" in names and "Dagger" not in names
    assert shop.evaluate_all("bs => bs.every(b => !b.disabled)")
    expect(page.locator("#armoryBody .sec", has_text="For sale")).to_contain_text("showing")
    # The filters stay set for the next hero.
    page.locator('#armoryBody [data-ahero="barbarian"]').click()
    expect(page.locator('#armoryBody [data-akind="attack"]')).to_have_class("chip school on")
    expect(page.locator("#armoryBody [data-abuyable]")).to_be_checked()


def test_the_ending_scroll_shows_when_claude_ends_the_quest(page, live_server):
    """Dave, 3 Dec 2026: Quest 1 ended with only a log line. end_quest now puts up a scroll on every board: the
    outcome, Claude's closing words (epilogue), and the rewards and the fallen. It stays until clicked."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"elf": {"alive": False, "body": 0}}})
    page.wait_for_function("S.heroes.elf.alive === false")
    res = mcp_call(live_server.mcp_url, "end_quest", {"outcome": "won", "give": {"elf": "dwarf"},
                                                      "epilogue": "Verag is dust. The catacombs fall quiet."})
    assert res["ok"], res
    expect(page.locator("#qnote")).to_be_visible()
    expect(page.locator("#qnEye")).to_have_text("Victory!")
    expect(page.locator("#qnTitle")).to_have_text("Quest 1: The Trial")
    expect(page.locator("#qnText")).to_have_text("Verag is dust. The catacombs fall quiet.")
    expect(page.locator("#qnLines li")).to_have_text(["The Elf fell. The Dwarf carries their things home."])
    page.wait_for_timeout(1500)
    expect(page.locator("#qnote")).to_be_visible()                    # no auto-close
    page.locator("#qnote").click()
    expect(page.locator("#qnote")).to_be_hidden()
    page.locator("#tsBookPanel [data-back]").click()                  # the title opened at the quest book (#69)
    expect(page.locator("#tsArmoryBtn")).to_be_visible()              # and stays up between quests


def test_a_fallen_hero_is_offered_a_save_at_the_moment_of_death(page, live_server):
    """Dave, 3 Dec 2026: the Wizard fell and nobody was offered his own Water of Healing. Now the board asks:
    one button per way to save the hero, and Let them fall."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"wizard": {"body": 0}}},
                                                       "reason": "Verag's claws."})["ok"]
    expect(page.locator("#dyingModal")).to_be_visible()
    expect(page.locator("#dyingTitle")).to_have_text("The Wizard has fallen!")
    page.locator("#dyingModal button", has_text="Cast Water of Healing on themself").click()
    expect(page.locator("#dyingModal")).to_be_hidden()
    page.wait_for_function("S.heroes.wizard.alive === true && S.heroes.wizard.body === 4")
    # The Dwarf has no way to save himself, but the Wizard's Water of Healing is spent: nothing to ask.
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"dwarf": {"body": 0}}},
                                                       "reason": "A spear."})["ok"]
    page.wait_for_function("S.heroes.dwarf.alive === false")
    page.wait_for_timeout(800)
    expect(page.locator("#dyingModal")).to_be_hidden()
    # The Elf can still cast her own Heal Body: asked, and let fall this time.
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"elf": {"body": 0}}},
                                                       "reason": "An arrow."})["ok"]
    expect(page.locator("#dyingModal button", has_text="Cast Heal Body on themself")).to_be_visible()
    page.locator("#dyingModal button", has_text="Let the Elf fall").click()
    expect(page.locator("#dyingModal")).to_be_hidden()
    page.wait_for_function("(S.options.dying || []).length === 0 && S.heroes.elf.alive === false")


def test_the_board_says_when_the_quest_can_be_ended(page, live_server):
    """Issue #38: with Verag destroyed and every hero on the stairway, the banner says the quest is complete
    and offers to end it; an escaped hero is stamped ESCAPED, not FALLEN, and leaves no token behind."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"elf": {"escaped": True, "alive": False}}})
    page.wait_for_function("S.heroes.elf.escaped === true")
    expect(page.locator('#heroes [data-hero="elf"]')).to_have_class(re.compile(r"(^|\s)escaped(\s|$)"))
    expect(page.locator('#heroes [data-hero="elf"]')).not_to_have_class(re.compile(r"(^|\s)dead(\s|$)"))
    # Verag is destroyed; the next Zargon tool call (any action) checks the quest. Everyone left on the board
    # is still on the stairway, where they started.
    mcp_merge(live_server.mcp_url, {"dead": ["ga1"]})
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"barbarian": {"x": 1}}},
                                                       "reason": "back on the stairs"})["ok"]
    expect(page.locator("#banner")).to_contain_text("Quest complete!")
    expect(page.locator("#banner")).to_contain_text("End the quest when you are ready")
    expect(page.locator("#actions button", has_text="End the quest")).to_be_enabled()


def test_the_players_end_the_quest_and_say_who_carries_the_fallen_heros_things(page, live_server):
    """Issue #105 step 3: "End the quest" on the board, no Claude. The Dwarf fell, so the board asks first."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"dwarf": {"body": 0, "alive": False}}, "dead": ["ga1"]})
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"barbarian": {"x": 1}}},
                                                       "reason": "back on the stairs"})["ok"]
    page.locator("#actions button", has_text="End the quest").click()
    expect(page.locator("#endGo")).to_be_disabled()
    page.locator('#endModal [data-fallen="dwarf"]').select_option("elf")
    page.locator("#endGo").click()
    page.wait_for_function("S.phase === 'armory'")
    expect(page.locator("#qnote")).to_be_visible()
    expect(page.locator("#qnLines")).to_contain_text("The Elf carries their things home")


def test_a_question_is_typed_on_the_board_and_answered_on_a_scroll(page, live_server):
    """Issue #105 step 3: Z opens the box, Enter asks. A test has no Claude account, so the answer comes the old way,
    through the Claude app, and lands on the same scroll."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    page.keyboard.press("z")
    expect(page.locator("#askText")).to_be_focused()
    expect(page.locator("#askText")).to_have_value("")
    expect(page.locator("#askSend")).to_be_disabled()
    page.keyboard.type("Can a <b>staff</b> hit diagonally?")
    page.keyboard.press("Enter")
    expect(page.locator("#askModal")).to_be_hidden()
    expect(page.locator("#requests")).to_contain_text("asks: Can a <b>staff</b> hit diagonally?")
    expect(page.locator("#requests")).to_contain_text("Type go in Claude")
    assert mcp_call(live_server.mcp_url, "resolve_request", {"ruling": "It can, sadly for my orcs."})["ok"]
    expect(page.locator("#qnote")).to_be_visible()
    expect(page.locator("#qnTitle")).to_have_text("Can a <b>staff</b> hit diagonally?")
    expect(page.locator("#qnText")).to_have_text("It can, sadly for my orcs.")


def test_a_crossbow_shot_is_offered_without_picking_the_monster(page, live_server):
    """Dave, 3 Dec 2026: the Dwarf could shoot the Abomination, but no button showed until it was clicked, and
    only monsters next to the hero were ringed. Every monster in reach of any weapon carried is ringed now, and
    when there is only one it is the target straight away."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"weapons": ["Broadsword", "Crossbow"]},
                                               "dwarf": {"x": 1, "y": 17}, "elf": {"x": 2, "y": 17},
                                               "wizard": {"x": 3, "y": 17}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 14]})["ok"]
    page.wait_for_function("Object.keys(S.monsters || {}).length === 1 && S.options.turn.near.length === 1")
    shoot = page.locator("#actions button", has_text="Shoot Orc (Crossbow)")
    expect(shoot).to_be_enabled()
    shoot.click()
    expect(page.locator("#log")).to_contain_text("Barbarian attacks Orc")


def test_the_hero_panel_shows_a_title_the_hero_earned(page, live_server):
    """Issue #39: Quest 14 names the surviving heroes Champion; the campaign keeps it and the hero popup shows it."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"elf": {"titles": ["Champion"]}}})
    page.wait_for_function("(S.heroes.elf.titles || []).length === 1")
    page.locator('#heroes [data-hero="elf"]').click()
    expect(page.locator("#heroModal .sub .htitle")).to_have_text("Champion")
    page.keyboard.press("Escape")
    page.locator('#heroes [data-hero="dwarf"]').click()
    expect(page.locator("#heroModal .sub .htitle")).to_have_count(0)


def test_the_hero_panel_shows_every_weapon_the_hero_owns(page, live_server):
    """Playtest (Dave, 24 Nov 2026): the Wizard bought a Staff; the panel showed it but not his Dagger."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"wizard": {"weapons": ["Dagger", "Staff"], "weapon": "Staff"}}})
    page.wait_for_function("S.heroes.wizard.weapon === 'Staff'")
    page.locator('#heroes [data-hero="wizard"]').click()
    cells = page.locator("#heroModal .cardgrid").first.locator(".cardcell")
    expect(cells).to_have_count(2)
    expect(cells.nth(0).locator("button.card")).to_have_attribute("data-card", "Staff")
    expect(cells.nth(0).locator(".cap")).to_have_text("Weapon (in use)")
    expect(cells.nth(1).locator("button.card")).to_have_attribute("data-card", "Dagger")


def test_throwing_a_dagger_from_the_board(page, live_server):
    """M7: a hero picks the weapon for each attack; the Wizard throws his dagger and is left bare-handed."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]
    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")
    page.evaluate("ui.selected = 'wm1'; render();")                  # the same as clicking the orc on the board
    page.locator("#actions button", has_text="Throw Dagger at Orc").click()
    page.wait_for_function("S.turn.actionDone === true")
    assert page.evaluate("S.heroes.wizard.weapon") is None
    assert page.evaluate("S.lostItems.wizard") == ["Dagger"]
    assert page.evaluate("S.fx.ev[0].a.ranged") is True


def test_a_found_trap_on_the_board_jump_squares_and_disarm(page, live_server):
    """M7 traps: a found trap is drawn, jump landings are offered, and the Dwarf disarms it with a button."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    # A found, unsprung pit east of the Dwarf (2,14), as a search for traps would leave it.
    mcp_merge(live_server.mcp_url, {"traps": {"3,14": {"x": 3, "y": 14, "kind": "pit", "sprung": False}}})
    end_turn_and_expect(page, "Dwarf's turn")
    page.wait_for_function("[...document.querySelectorAll('#board title')].some(t => t.textContent === 'Found: pit trap')")
    previous = dice.set_rng(AllSkulls())             # red dice 1 + 1 = 2 moves; the disarm die a skull
    try:
        page.locator("#actions button", has_text="Roll to move").click()
        page.wait_for_function("S.turn.moveRoll === 2")
        assert sorted(j["to"] for j in page.evaluate("S.options.turn.jumps")) == [[3, 15], [4, 14]]
        assert page.evaluate("S.options.turn.move.ends.includes('3,14') && !S.options.turn.move.ends.includes('4,14')")
        page.locator("#actions button", has_text="Disarm the pit trap").click()   # a skull is fine for the Dwarf
        page.wait_for_function("S.turn.actionDone === true")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("[S.heroes.dwarf.x, S.heroes.dwarf.y]") == [3, 14]
    assert page.evaluate("Object.keys(S.traps || {}).length") == 0 and page.evaluate("S.trapsGone") == ["3,14"]


def test_sir_ragnar_is_drawn_and_his_escort_moves_him(page, live_server):
    """Playtest (Dave, 28 Nov 2026): the escort rolls 1 red die after their own turn and clicks his square."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"allies": {"ragnar": {
        "id": "ragnar", "name": "Sir Ragnar", "x": 3, "y": 14, "body": 2, "maxBody": 2, "defend": 2,
        "moveDice": 1, "escort": "barbarian", "alive": True}}})
    expect(page.locator('#board g.ally[data-ally="ragnar"]')).to_have_count(1)
    expect(page.locator('#heroes [data-hero="barbarian"] .ally-chip')).to_contain_text("Escorting Sir Ragnar")
    previous = dice.set_rng(AllSkulls())             # the red die a 1
    try:
        page.locator("#actions button", has_text="Move Sir Ragnar").click()
        page.wait_for_function("S.turn.allyRoll === 1")
    finally:
        dice.set_rng(previous)
    expect(page.locator("#actions button", has_text="Roll to move")).to_have_count(0)   # own turn over
    assert page.evaluate("S.options.turn.ally.ends.includes('3,15')")
    page.locator('#board rect.ally-reach[x="123"][y="603"]').click()                    # square 3,15
    page.wait_for_function("S.allies.ragnar.y === 15 && S.turn.allyLeft === 0")
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 15]})["ok"]
    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")
    end_turn_and_expect(page, "Type go in Claude")
    # The orc attacks him; he rolls his own 2 Defend dice from the battle panel, and falls (all skulls).
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {"actions": [{"monster": "wm1", "attack": "ragnar"}]})
        assert res["ok"] and res["defensesWaiting"][0]["hero"] == "ragnar", res
        expect(page.locator("#cbx button.cbbtn")).to_have_text("Sir Ragnar: roll 2 Defend dice")
        expect(page.locator("#pending")).to_contain_text("attacks Sir Ragnar")
        page.locator("#cbx button.cbbtn").click()
        expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.allies.ragnar.alive") is False
    expect(page.locator("#log")).to_contain_text("Sir Ragnar has fallen!")


def test_the_quest_button_shows_the_parchment_again(page, live_server):
    """Playtest (Dave, 29 Nov 2026): the quest's story can be read again at any time."""
    expect = sync_api.expect
    page.locator("#questBtn").click()
    expect(page.locator("#qnote.parchment.open")).to_be_visible()
    expect(page.locator("#qnText")).to_contain_text("Tread carefully, my friends.")
    page.locator("#qnote").click()
    expect(page.locator("#qnote")).to_be_hidden()


def test_the_quest_story_is_read_aloud_when_the_voice_is_on(page, live_server):
    """Playtest (Dave, 29 Nov 2026): with the Voice toggle on, the story is read whenever its scroll opens
    (quest start, Quest button); closing the scroll stops it. With the voice off it stays silent.
    The test stands in for the speech engine (headless Chromium has no voices) and checks what it was asked."""
    expect = sync_api.expect
    # This stand-in never finishes a line: the story is still being read when the scroll is closed.
    page.evaluate("""() => { window.__said = []; window.__cancels = 0;
        speechSynthesis.speak = u => window.__said.push(u.text);
        speechSynthesis.cancel = () => { window.__cancels++; }; }""")
    page.locator("#questBtn").click()                                  # voice off: nothing read
    expect(page.locator("#qnote.open")).to_be_visible()
    assert page.evaluate("window.__said") == []
    page.locator("#qnote").click()
    expect(page.locator("#qnote")).to_be_hidden()
    page.locator("#voiceBtn").click()
    page.wait_for_function("window.__said.length >= 1")              # "Voice on."
    page.locator("#questBtn").click()
    page.wait_for_function("window.__said.length >= 2")
    said = page.evaluate("window.__said")                              # read a sentence or two at a time
    assert said[1].startswith("Quest 1: The Trial. You have learned well"), said
    cancels = page.evaluate("window.__cancels")
    page.locator("#qnote").click()                                     # closing the scroll stops the voice
    expect(page.locator("#qnote")).to_be_hidden()
    assert page.evaluate("window.__cancels") > cancels
    # A new quest (here a restart) reads its story by itself.
    n = len(page.evaluate("window.__said"))
    page.locator("#menuBtn").click()                                  # Restart quest is in the Menu, two clicks
    page.locator("#tsRestart").click()
    expect(page.locator("#tsRestartSub")).to_contain_text("Click again")
    page.locator("#tsRestart").click()
    expect(page.locator("#title")).to_be_hidden()
    expect(page.locator("#qnote.parchment.open")).to_be_visible()
    page.wait_for_function(f"window.__said.length > {n}")
    assert page.evaluate("window.__said")[n].startswith("Quest 1: The Trial.")


def test_voice_call_outs_are_off_until_turned_on_then_speak_as_the_dice_land(page, live_server):
    """Playtest (Dave, 29 Nov 2026): short spoken lines for attacks, kills, falls and traps. Off by default
    and remembered per browser. The test stands in for the speech engine and checks what it was asked."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    page.evaluate("""() => { window.__said = [];
        speechSynthesis.speak = u => { window.__said.push(u.text); setTimeout(() => u.onend && u.onend(), 0); };
        speechSynthesis.cancel = () => {}; }""")
    expect(page.locator("#voiceBtn")).to_have_attribute("aria-pressed", "false")
    def say_lines():
        return page.evaluate("window.__said")
    page.evaluate("say('Should not be heard.')")
    assert say_lines() == []
    page.locator("#voiceBtn").click()
    expect(page.locator("#voiceBtn")).to_have_attribute("aria-pressed", "true")
    assert say_lines() == ["Voice on."]
    assert page.evaluate("localStorage.getItem('hqVoice')") == "on"
    # A monster attacks the Dwarf: the attack roll, then the defense, each spoken when its dice land.
    dx, dy = page.evaluate("[S.heroes.dwarf.x, S.heroes.dwarf.y]")
    res = mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [dx + 1, dy]})
    assert res["ok"], res
    end_turn_and_expect(page, "Dwarf's turn")
    end_turn_and_expect(page, "Elf's turn")
    end_turn_and_expect(page, "Wizard's turn")
    end_turn_and_expect(page, "Type go in Claude")
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {"actions": [{"monster": "wm1", "attack": "dwarf"}]})
        assert res["ok"], res
        expect(page.locator("#cbx button.cbbtn")).to_be_visible()
        page.wait_for_function("window.__said.length >= 2")
        assert say_lines()[1] == "The Orc attacks the Dwarf! Three skulls."
        page.locator("#cbx button.cbbtn").click()
        page.wait_for_function("window.__said.length >= 3")
    finally:
        dice.set_rng(previous)
    assert say_lines()[2] == "The Dwarf loses three Body."            # all skulls: nothing blocked
    # Hero attack lines (the same code the battle panel calls when the dice land).
    kill = page.evaluate("""combatLine('attack', {type: 'attack', a: {k: 'h', id: 'barbarian'},
        d: {k: 'm', id: 'x', t: 'goblin'}, hits: 2, dmg: 1, kill: true, left: 0}, null, 'a')""")
    assert kill in ("The Goblin is slain!", "The Barbarian destroys the Goblin!", "The Goblin falls!")
    named = page.evaluate("""combatLine('attack', {type: 'attack', a: {k: 'h', id: 'elf'},
        d: {k: 'm', id: 'v', t: 'gargoyle', name: 'Verag'}, hits: 2, dmg: 2, kill: false, left: 1}, null, 'a')""")
    assert named == "Two wounds! Verag has one Body left."
    titled = page.evaluate("""combatLine('attack', {type: 'attack', a: {k: 'h', id: 'elf'},
        d: {k: 'm', id: 'w', t: 'dread_sorcerer', name: 'Witch Lord', titled: true}, hits: 2, dmg: 2, kill: false,
        left: 1}, null, 'a')""")
    assert titled == "Two wounds! The Witch Lord has one Body left."
    # Turning it off silences it, and the setting is remembered.
    page.locator("#voiceBtn").click()
    page.evaluate("say('Not heard either.')")
    assert "Not heard either." not in say_lines()
    assert page.evaluate("localStorage.getItem('hqVoice')") == "off"


def test_fog_of_war_covers_what_the_heroes_have_not_explored(page, live_server):
    """Fog of war: only room O (the stairway) is explored at the start; the move highlights stay out of the fog."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert page.evaluate("exploredSet().size") == 16                 # room O, 4 x 4
    assert page.locator("#board path.fog").count() == 1
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Roll to move").click()
        page.wait_for_function("S.turn.moveRoll === 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.options.turn.move.ends.every(k => exploredSet().has(k))")


def test_the_3d_switch_draws_the_game_and_follows_it(page, live_server):
    """Phase 2 of the 3D board (issue #23): choosing 3D (Menu > Settings) draws the same game in three.js, follows
    state pushes, remembers the choice in this browser, and goes back to the SVG board."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
        pytest.skip("no WebGL 2 in this headless browser")
    assert page.evaluate("window.b3d") is None                      # three.js is not loaded until 3D is chosen
    expect(page.locator("#view3dBtn")).to_have_count(0)             # no switch on the game screen (Dave, 10 Dec)
    choose_view(page, "3d")
    page.wait_for_function("window.b3d && b3d.stats().dungeon > 0 && b3d.stats().figures > 0", timeout=LOAD_3D)
    expect(page.locator("#board")).to_be_hidden()
    expect(page.locator("#view3dBox canvas")).to_be_visible()
    assert page.evaluate("b3d.stats().running") is True
    assert page.evaluate("localStorage.getItem('hq.boardView')") == "3d"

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

    choose_view(page, "2d")
    expect(page.locator("#board")).to_be_visible()
    expect(page.locator("#view3dBox")).to_be_hidden()
    assert page.evaluate("b3d.stats().running") is False            # no frame loop while hidden
    assert page.evaluate("localStorage.getItem('hq.boardView')") == "2d"


# ---------- Playing from the 3D view (phase 3, issue #24) ----------
# These click the 3D canvas with the real mouse, at the screen point of a square, door or figure
# (b3d.screenOf), so the picking is tested as a player uses it.

def go_3d(page) -> None:
    sync_api.expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    if not page.evaluate("!!document.createElement('canvas').getContext('webgl2')"):
        pytest.skip("no WebGL 2 in this headless browser")
    choose_view(page, "3d")
    page.wait_for_function("window.b3d && b3d.stats().dungeon > 0 && b3d.stats().figures > 0", timeout=LOAD_3D)


def open_settings(page) -> None:
    """Menu > Settings: the one place the view and the 3D options are chosen (the game screen has no switch)."""
    if not page.locator("#title").is_visible():
        page.locator("#menuBtn").click()
    page.locator("#tsSettingsBtn").click()
    sync_api.expect(page.locator("#tsSettings")).to_be_visible()


def show_setting(page, name: str) -> None:
    """Issue #157: Settings has tabs and an Advanced fold. Open the tab (and the fold) that holds control ``name``."""
    page.evaluate("""n => { const el = document.getElementById(n), pane = el.closest('[data-pane]');
        document.querySelector(`#stBody .st-tab[data-tab="${pane.dataset.pane}"]`).click();
        const fold = el.closest('details'); if (fold) fold.open = true; }""", name)


def pick(page, name: str, value) -> None:
    """Choose ``value`` in the row of buttons ``name`` (radio inputs underneath)."""
    show_setting(page, name)
    page.locator(f'#{name} input[value="{value}"]').check()


def expect_picked(page, name: str, value) -> None:
    sync_api.expect(page.locator(f"#{name} input:checked")).to_have_value(str(value))


def back_to_game(page) -> None:
    """Back from Settings to the menu (Escape), then Continue."""
    page.keyboard.press("Escape")
    page.locator("#tsContinue").click()
    sync_api.expect(page.locator("#title")).to_be_hidden()


def choose_view(page, view: str) -> None:
    open_settings(page)
    pick(page, "stView", view)
    back_to_game(page)


def click_3d(page, x: float, z: float, y: float = 0, *, until: str) -> None:
    """Click the 3D view where board point (x, z) at height y is on screen (squares are 1 unit, y up), until
    ``until`` (a JS condition: the board took the click) holds. The screen point is worked out just before the
    click; on a busy machine the view can still be settling then, and the click lands on nothing. So it is tried
    again, a few times. ``until`` must also be true once the click's work is done (or under way), so a click
    that did land is never repeated as a second move."""
    for attempt in range(4):
        _click_3d_once(page, x, z, y)
        try:
            page.wait_for_function(until, timeout=15_000)
            return
        except sync_api.TimeoutError:
            if attempt == 3:
                raise


def _click_3d_once(page, x: float, z: float, y: float) -> None:
    page.wait_for_timeout(300)                                       # let the camera settle after a rebuild
    page.wait_for_function("!b3d.stats().panning")                   # and finish gliding after the hero
    # The HUD floats over the 3D view (issue #57). A point under one of its panels is brought into view first, as
    # a player pans; the camera keeps its angle, so a figure in front may then hide the one behind it.
    under = f"(p => (e => e && (e.id || e.className))(document.elementFromPoint(p.x, p.y)))(b3d.screenOf({x}, {z}, {y}))"
    if page.evaluate(under) != "view3d":
        page.evaluate(f"b3d.centerOn({x}, {z})")
        page.wait_for_timeout(300)
    on = page.evaluate(under)
    assert on == "view3d", f"board point {x},{z} is under {on!r}, not the 3D view"
    pt = page.evaluate(f"b3d.screenOf({x}, {z}, {y})")
    page.mouse.click(pt["x"], pt["y"])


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


@pytest.mark.smoke
def test_a_named_hero_who_falls_is_called_by_name(page, live_server):
    """Issue #126: since hero names (#98) the fall toast and the dying dialog said "The Borin has fallen!"."""
    expect = sync_api.expect
    page.evaluate("""() => { window.toasts = [];
      new MutationObserver(() => toasts.push(document.querySelector('#toast .big').textContent))
        .observe(document.querySelector('#toast .big'), {childList: true, characterData: true, subtree: true}); }""")
    mcp_merge(live_server.mcp_url, {"heroes": {"elf": {"name": "Lirien"}}})
    page.wait_for_function("S.heroes.elf.name === 'Lirien'")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"heroes": {"elf": {"body": 0}}},
                                                       "reason": "An arrow."})["ok"]
    expect(page.locator("#dyingTitle")).to_have_text("Lirien has fallen!")
    page.locator("#dyingModal button", has_text="Let Lirien fall").click()
    page.wait_for_function("toasts.includes('Lirien has fallen!')")
    assert not [t for t in page.evaluate("toasts") if "The Lirien" in t]


def test_a_hero_who_falls_to_a_monster_gets_no_rises_banner(page, live_server):
    """Playtest (Dave, 2 Dec 2026): the Elf fell, the board said "has fallen!" and then "rises!". The fall comes
    while the attack is still playing, and the rise banner was the else of the wrong if."""
    expect = sync_api.expect
    page.evaluate("""() => { window.toasts = [];
      new MutationObserver(() => toasts.push(document.querySelector('#toast .big').textContent))
        .observe(document.querySelector('#toast .big'), {childList: true, characterData: true, subtree: true}); }""")
    mcp_merge(live_server.mcp_url, {"heroes": {"elf": {"body": 1}}})
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [1, 16]})["ok"]
    for nxt in ("Dwarf's turn", "Elf's turn", "Wizard's turn", "Type go in Claude"):
        end_turn_and_expect(page, nxt)
    previous = dice.set_rng(AllSkulls())
    try:
        res = mcp_call(live_server.mcp_url, "zargon_turn", {"actions": [{"monster": "wm1", "attack": "elf"}]})
        assert res["ok"], res
        page.emulate_media(reduced_motion="no-preference")     # the dice must roll for the hold to show
        page.locator("#cbx button.cbbtn").click()
        # Dave, 12 Dec 2026: the portrait told the outcome while the Defend dice still rolled. The server says she
        # fell, but her card shows her standing (Body 1) until the result shows on the battle panel, then falls.
        page.wait_for_function("S.heroes.elf.alive === false")
        card = '#heroes [data-hero="elf"]'
        assert page.evaluate(f"!document.querySelector('{card}').classList.contains('dead')")
        page.wait_for_function(f"document.querySelector('{card}').classList.contains('dead')")
        expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.heroes.elf.alive") is False
    # Toasts queue one after another; the round's toast is queued after the fall's, so wait for it.
    page.wait_for_function("toasts.includes(\"Zargon's turn is over\")", timeout=LOAD_3D)
    toasts = page.evaluate("toasts")
    assert "The Elf has fallen!" in toasts and not [t for t in toasts if "rises" in t], toasts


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
        assert page.evaluate("S.fx.ev.map(e => e.type)") == ["move", "mattack"]
        assert page.evaluate("S.fx.ev[0].path.length") == 4                  # three steps: start, two between, end
        page.locator("#cbx button.cbbtn").click()
        sync_api.expect(page.locator("#round")).to_have_text("Round 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("[b3d.state().monsters.wm1.x, b3d.state().monsters.wm1.y]") == [3, 15]


SETTINGS_NOW = "[b3d.opt.gfx, b3d.opt.walls, b3d.opt.torches, b3d.controls.rotateSpeed, b3d.opt.tex]"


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
    expect(page.locator("#board")).to_be_hidden()                    # still 3D
    assert page.evaluate(SETTINGS_NOW) == ["light", "low", False, 1.6, "drawn"]
    open_settings(page)
    expect_picked(page, "stWalls", "low")
    expect(page.locator("#stTorch")).not_to_be_checked()
    expect_picked(page, "stTex", "drawn")
    back_to_game(page)


def test_a_spell_that_lasts_shows_on_the_figure_until_it_ends(page, live_server):
    """Issue #146: the look that stays on a figure comes from its effects in game/state alone, and goes with them. Only
    Courage's extra dice have its glints (a Potion of Strength's are not)."""
    go_3d(page)
    looks = "JSON.stringify(b3d.stats().looks)"
    assert page.evaluate(looks) == "[]"
    wm = mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [4, 15]})
    assert wm["ok"], wm
    mcp_merge(live_server.mcp_url, {
        "monsters": {"wm1": {"skipRound": page.evaluate("S.round"), "effects": [{"kind": "sleep", "src": "Sleep"}]}},
        "heroes": {"barbarian": {"effects": [{"kind": "rockSkin", "src": "Rock Skin", "n": 1}]},
                   "dwarf": {"effects": [{"kind": "attackDice", "src": "Courage", "n": 2, "breakNoLos": True}]},
                   "elf": {"effects": [{"kind": "attackDice", "src": "Potion of Strength", "n": 2}]}}})
    page.wait_for_function(f"{looks} === '[\"m:wm1 sleep\",\"m:wm1 tempest\",\"h:barbarian rockSkin\",\"h:dwarf courage\"]'")
    running = page.evaluate("b3d.stats().effects")
    # The stone bursts off the Barbarian when the spell breaks.
    page.evaluate("""() => { window.most = 0;
        setInterval(() => { window.most = Math.max(window.most, b3d.stats().effects); }, 10); }""")
    mcp_merge(live_server.mcp_url, {"monsters": {"wm1": {"skipRound": 0, "effects": []}},
                                    "heroes": {"barbarian": {"effects": []}, "dwarf": {"effects": []}}})
    page.wait_for_function(f"{looks} === '[]' && window.most > {running}")


def test_a_heros_lasting_spell_waits_for_its_animation(page, live_server):
    """Issue #146: a hero's lasting effect waits for the spell's animation, like a wound does, so the stone look and the
    effect's label are not there while the card is still up."""
    keep_cards_up(page)
    expect = sync_api.expect
    for who in ("Dwarf", "Elf", "Wizard"):
        end_turn_and_expect(page, f"{who}'s turn")
    choose_view(page, "3d")
    page.wait_for_function("window.b3d && b3d.stats().figures > 0", timeout=LOAD_3D)
    mcp_merge(live_server.mcp_url, {"spells": {"wizard": ["Earth", "Fire", "Water"]}})
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const play = m.fx.spell; window.played = [];
        m.fx.spell = r => { const ms = play(r); window.played.push({ ...r, ms, looks: b3d.stats().looks }); return ms; }; })""")
    page.locator("#actions button", has_text="Cast spell").click()
    page.locator('#spellModal [data-spell="Courage"]').click()
    page.locator("#spellModal button.tgt", has_text="Barbarian").click()
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("S.heroes.barbarian.effects && S.heroes.barbarian.effects.length === 1")
    page.wait_for_timeout(500)
    chip = page.locator('#heroes [data-hero="barbarian"] .fxchip')
    expect(chip).to_have_count(0)
    dismiss_card(page, "Courage")
    page.wait_for_function("window.played.length === 1")
    cast = page.evaluate("window.played[0]")
    assert cast["fx"] == "courage" and cast["ms"] > 0 and cast["dread"] is False and cast["looks"] == [], cast
    page.wait_for_function("b3d.stats().looks.includes('h:barbarian courage')")
    expect(chip).to_have_count(1)


def test_a_firestorm_burns_before_it_shows_whom_it_hurt(page, live_server, rig):
    """Issue #146: a spell at everybody in the room. Nobody's wound shows while the card is up; then the fire, and the
    heroes' dice one after the other, each wound with its own roll."""
    keep_cards_up(page)
    expect = sync_api.expect
    rig(reds=(1,))                                                  # nobody saves: 3 damage each
    go_3d(page)
    url = live_server.mcp_url
    assert mcp_call(url, "place_monster", {"type": "orc", "at": [4, 17]})["ok"]       # wm1, the caster
    assert mcp_call(url, "place_monster", {"type": "goblin", "at": [4, 16]})["ok"]    # wm2, burned too
    mcp_merge(url, {"phase": "zargon", "active": None})
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const play = m.fx.spell; window.played = [];
        m.fx.spell = r => { const ms = play(r); window.played.push({ ...r, ms }); return ms; }; })""")
    shown = ("import('/js/board/core.js').then(m => { const s = m.shownState(); "
             "return [s.heroes.barbarian.body, s.heroes.wizard.body, 'wm2' in s.monsters]; })")
    before = page.evaluate(shown)
    out = mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Firestorm"})
    assert out["ok"], out
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("!('wm2' in S.monsters)")
    page.wait_for_timeout(500)
    assert page.evaluate(shown) == before and before[2] and page.evaluate("window.played") == []
    dismiss_card(page, "Firestorm")
    page.wait_for_function("window.played.length === 1")
    cast = page.evaluate("window.played[0]")
    assert cast["fx"] == "firestorm" and cast["from"] == [4, 17] and cast["ms"] > 0 and cast["hold"] > 0, cast
    page.wait_for_function("b3d.stats().particles.glow > 0")
    wait_until(page, f"{shown}.then(s => !s[2])")                         # the goblin burns with the fire ...
    assert page.evaluate(shown)[1] == before[1]                          # ... and the last hero has not rolled yet
    wait_until(page, f"{shown}.then(s => s[0] === {before[0] - 3} && s[1] === {before[1] - 3})", LOAD_3D)
    # The log line waits until the last hero has rolled and the room stops burning (fx.js releaseSpell); that runs on
    # the 3D view's frames, which come slowly on a busy machine (issue #159), so wait for the board to let it go.
    page.wait_for_function("!ui.heldLog.length", timeout=LOAD_3D)
    expect(page.locator("#log")).to_contain_text("Firestorm (rolls 1, 1)")


def test_a_lightning_bolt_is_drawn_and_goes_out(page, live_server):
    """Issue #146: the bolt is drawn along its path and nothing of it stays; one into the wall beside the caster draws no
    bolt."""
    go_3d(page)
    cast = "import('/js/board3d/board3d.js').then(m => m.fx.spell({fx: 'lightning', from: [4, 14], at: [4, 14], path: %s}))"
    assert page.evaluate(cast % "[]") > 0 and page.evaluate("b3d.stats().effects") == 0
    assert page.evaluate(cast % "[[3, 14], [2, 14], [1, 14]]") > 0 and page.evaluate("b3d.stats().effects") == 1
    page.wait_for_function("b3d.stats().effects === 0 && b3d.stats().particles.light === 0")


def test_summoned_monsters_come_with_their_smoke_and_escape_takes_one_away(page, live_server, rig):
    """Issue #146: nobody is on the board before the smoke rises, though game/state has them already; then they climb out
    of the floor. Escape: the caster stands there until its smoke has closed over it."""
    keep_cards_up(page)
    expect = sync_api.expect
    rig(reds=(1,))                                                  # four orcs
    page.emulate_media(reduced_motion="no-preference")              # with reduced motion nobody climbs or sinks
    go_3d(page)
    url = live_server.mcp_url
    assert mcp_call(url, "place_monster", {"type": "orc", "at": [4, 15]})["ok"]       # wm1, the caster
    mcp_merge(url, {"phase": "zargon", "active": None})
    page.evaluate("""Promise.all([import('/js/board3d/board3d.js'), import('/js/board3d/anim.js')]).then(([m, a]) => {
        const play = m.fx.spell; window.played = [];
        const rise = m.fx.rise; window.risen = [];
        m.fx.rise = w => { rise(w); window.risen.push([w.id, a.anims.get('m:' + w.id)?.kind]); };
        m.fx.spell = r => { const ms = play(r); window.played.push({ ...r, ms, anim: a.anims.get('m:' + r.id)?.kind });
            return ms; }; })""")
    shown = "import('/js/board/core.js').then(m => Object.keys(m.shownState().monsters).sort().join())"
    out = mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Summon Orcs"})
    assert out["ok"] and len(out["placed"]) == 4, out
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("Object.keys(S.monsters).length === 5")
    page.wait_for_timeout(500)
    assert page.evaluate(shown) == "wm1" and page.evaluate("b3d.figPos('m:sm1')") is None
    expect(page.locator("#log")).not_to_contain_text("appear around")
    dismiss_card(page, "Summon Orcs")
    page.wait_for_function("window.played.length === 1")
    cast = page.evaluate("window.played[0]")
    assert cast["fx"] == "summon" and len(cast["squares"]) == 4 and cast["ms"] > 0, cast
    page.wait_for_function("[1, 2, 3, 4].every(n => (b3d.figPos('m:sm' + n) || { y: 1 }).y === 0)")
    assert page.evaluate("window.risen") == [[f"sm{n}", "emerge"] for n in range(1, 5)]
    expect(page.locator("#log")).to_contain_text("appear around")

    quest = mcp_call(url, "get_doc", {"path": "zargon/quest1"})
    assert mcp_call(url, "write_doc", {"path": "zargon/quest1", "op": "merge", "data": {"escapeTo": [12, 9]},
                                       "if_version": quest["version"]})["ok"]
    mcp_merge(url, {"monsters": {"wm1": {"castRound": None}}})
    assert mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Escape"})["ok"]
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("!('wm1' in S.monsters)")
    page.wait_for_timeout(500)
    assert "wm1" in page.evaluate(shown) and page.evaluate("b3d.figPos('m:wm1').y") == 0
    dismiss_card(page, "Escape")
    page.wait_for_function("b3d.figPos('m:wm1') === null")
    gone = page.evaluate("window.played")[1:]
    assert [(p["fx"], p["anim"], p["at"]) for p in gone] == [("escape", "sink", [4, 15])]      # and no smoke anywhere else
    expect(page.locator("#log")).to_contain_text("vanishes!")


def test_the_spells_for_one_move_stay_on_the_hero_until_it_is_made(page, live_server):
    """Issue #146: Swift Wind, Veil of Mist and Pass Through Rock show on the hero, and dust bursts from a wall they cross."""
    go_3d(page)
    url = live_server.mcp_url
    looks = "b3d.stats().looks.filter(l => l.startsWith('h:barbarian')).sort().join()"
    mcp_merge(url, {"heroes": {"barbarian": {"x": 3, "y": 17, "effects": [
        {"kind": "moveDice", "src": "Swift Wind", "mult": 2}, {"kind": "passThroughRock", "src": "Pass Through Rock"},
        {"kind": "veilOfMist", "src": "Veil of Mist"}]}}})
    page.wait_for_function(f"{looks} === 'h:barbarian rockWalk,h:barbarian swiftWind,h:barbarian veil'")
    assert page.evaluate("b3d.stats().particles.smoke") == 0
    # Through the south wall of the room (no door there), the last step of the move: the spell is spent, the dust flies.
    mcp_merge(url, {"seenCells": ["3,18"], "heroes": {"barbarian": {"x": 3, "y": 18, "effects": []}}})
    page.wait_for_function(f"{looks} === ''")
    page.wait_for_function("b3d.stats().particles.smoke > 20")
    # A Potion of Speed also doubles the dice, but it is not the wind.
    mcp_merge(url, {"heroes": {"barbarian": {"effects": [{"kind": "moveDice", "src": "Potion of Speed", "mult": 2}]}}})
    page.wait_for_timeout(500)
    assert page.evaluate(looks) == ""


def test_zargons_grip_shows_on_the_hero_only_once_its_spell_has_played(page, live_server, rig):
    """Issue #146 step 5: Command's threads stay off the hero until the card is closed and the spell has played; Rust
    tells the board what it ate; every Dread look comes and goes with the hero's effects."""
    keep_cards_up(page)
    rig(reds=(1,))                                                  # nobody breaks anything at once
    go_3d(page)
    url = live_server.mcp_url
    looks = "b3d.stats().looks.filter(l => l.startsWith('h:')).sort().join()"
    assert mcp_call(url, "place_monster", {"type": "orc", "at": [4, 15]})["ok"]       # wm1
    mcp_merge(url, {"phase": "zargon", "active": None, "heroes": {"barbarian": {"x": 3, "y": 16}}})     # in the orc's sight
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const play = m.fx.spell; window.played = [];
        m.fx.spell = r => { const ms = play(r); window.played.push({ ...r, ms }); return ms; }; })""")
    assert mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Command", "target": "barbarian"})["ok"]
    sync_api.expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("S.heroes.barbarian.effects.some(e => e.kind === 'commanded')")
    page.wait_for_timeout(400)
    assert page.evaluate(looks) == ""
    dismiss_card(page, "Command")
    page.wait_for_function(f"{looks} === 'h:barbarian command'")
    cast = page.evaluate("window.played[0]")
    assert (cast["fx"], cast["id"], cast["at"]) == ("command", "barbarian", [3, 16]) and cast["ms"] > 0, cast
    mcp_merge(url, {"monsters": {"wm1": {"castRound": None}}})
    assert mcp_call(url, "cast_spell", {"caster": "wm1", "spell": "Rust", "target": "barbarian"})["ok"]
    dismiss_card(page, "Rust")
    page.wait_for_function("window.played.length === 2")
    assert page.evaluate("[window.played[1].fx, window.played[1].item]") == ["rust", "Broadsword"]
    grip = [{"kind": k, "src": "x"} for k in ("fear", "restrained", "dreadlights")]
    held = [{"kind": "paralyzed", "src": "Cloud of Dread"}]
    mcp_merge(url, {"heroes": {"barbarian": {"effects": grip}, "dwarf": {"effects": held}}})
    page.wait_for_function(f"{looks} === 'h:barbarian dreadlights,h:barbarian fear,h:barbarian grasp,h:dwarf cloud'")
    mcp_merge(url, {"heroes": {"barbarian": {"effects": []}, "dwarf": {"effects": []}}})
    page.wait_for_function(f"{looks} === ''")


def test_the_genie_opens_a_door_and_only_then_is_the_room_seen(page, live_server):
    """Issue #146: game/state has the door open as soon as the spell is cast. The 3D board shows the map as it was until
    the Genie has struck the door."""
    keep_cards_up(page)
    expect = sync_api.expect
    go_3d(page)
    url = live_server.mcp_url
    mcp_merge(url, {"active": "wizard", "turn": {"hero": "wizard", "moveRoll": None, "moveLeft": 0, "moved": False,
                                                 "actionDone": False, "spellsCast": []}})
    page.evaluate("""import('/js/board3d/board3d.js').then(m => { const f = m.fx.strike; window.struck = [];
        m.fx.strike = () => { window.struck.push(m.debug.state().doors['H:3:18'] || 'none'); f(); }; })""")
    out = mcp_call(url, "cast_spell", {"caster": "wizard", "spell": "Genie", "door": "H:3:18"})
    assert out["ok"], out
    expect(page.locator("#cardView")).to_be_visible()
    page.wait_for_function("S.doors['H:3:18'] === 'open'")
    page.wait_for_timeout(400)
    assert page.evaluate("b3d.state().doors['H:3:18']") != "open"
    dismiss_card(page, "Genie")
    page.wait_for_function("window.struck.length === 1")
    assert page.evaluate("window.struck")[0] != "open"
    page.wait_for_function("b3d.state().doors['H:3:18'] === 'open'")
    page.wait_for_function("b3d.stats().effects === 0 && b3d.stats().particles.light === 0")       # and he is gone


def test_spell_fire_is_as_dense_on_a_fast_screen(page, live_server):
    """The fire was emitted per frame, so a 144 Hz screen drew more than twice what a 60 Hz one did (15 Dec 2026).
    Here the particles are stepped by hand, half a second of Fire of Wrath at each rate."""
    go_3d(page)
    counts = page.evaluate("""import('/js/board3d/board3d.js').then(async b => {
        const p = await import('/js/board3d/particles.js');
        b.setRunning(false);
        let now = performance.now() + 1000;
        const run = (hz, secs) => { for (let i = 0; i < hz * secs; i++) p.step(now += 1000 / hz); };
        const out = [];
        for (const hz of [60, 144]) {
            run(60, 4);                                  // whatever was alive burns out
            p.spell({ fx: 'fireWrath', from: [3, 16], at: [3, 16] });
            run(hz, .5);
            out.push(p.liveCounts().glow);
        }
        return out;
    })""")
    assert counts[0] > 200 and abs(counts[0] - counts[1]) < counts[0] * .15, counts
    assert page.evaluate("b3d.stats().particles.gpu") == 0              # gpufire.js is for WebGPU only: not here


def test_spell_fire_lights_the_room_and_goes_out(page, live_server):
    """Issue #135 step 6: in full graphics a fire spell lights the room, and the lamp is out again afterwards. It is
    always in the scene, so casting changes no light count (that would rebuild every shader); light graphics have
    none. Stepped by hand: a frame takes seconds without a graphics card."""
    go_3d(page)
    seen = page.evaluate("""import('/js/board3d/board3d.js').then(async b => {
        const p = await import('/js/board3d/particles.js'), l = await import('/js/board3d/lights.js');
        b.setRunning(false);
        let now = performance.now() + 1000;
        const run = secs => { for (let i = 0; i < 60 * secs; i++) p.step(now += 1000 / 60); return p.liveCounts().light; };
        const out = { there: !!l.fireLight.parent };
        for (const fx of ['fireWrath', 'fireball']) {
            run(4);
            p.spell({ fx, from: [1, 16], at: [3, 16] });
            out[fx] = [run(.5), run(9)];
        }
        b.setGraphics('light');
        out.light = !!l.fireLight.parent;
        return out;
    })""")
    assert seen["there"] and not seen["light"], seen
    for fx in ("fireWrath", "fireball"):
        assert seen[fx][0] > 5 and seen[fx][1] == 0, seen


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


def test_a_new_browser_starts_in_3d_and_falls_back_to_2d_when_3d_cannot_start(page, live_server):
    """Phase 8 (issue #29): 3D is the default view. If the 3D view cannot start (here its script is blocked), the
    board shows the 2D view with a note, and does not remember 2D, so 3D is tried again next time."""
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
            if not broken:
                pg.wait_for_function("window.b3d && b3d.stats().dungeon > 0", timeout=LOAD_3D)
                expect(pg.locator("#board")).to_be_hidden()
                expect(pg.locator("body")).to_have_class(re.compile(r"\bis3d\b"))
            else:
                expect(pg.locator("#board")).to_be_visible()
                expect(pg.locator("body")).not_to_have_class(re.compile(r"\bis3d\b"))
                expect(pg.locator("#toast .big")).to_have_text("The 3D view could not start")
                expect(pg.locator("#toast .small")).to_contain_text("Menu, Settings")
                assert pg.evaluate("localStorage.getItem('hq.boardView')") is None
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


def test_sound_effects_button_and_clips(page, live_server):
    """Issue #59: the Effects button beside the voice button steps Off, Low, Medium, High and is remembered; every
    clip sfx.js plays is served from web/sounds/ and decodes."""
    sync_api.expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    btn = page.locator("#sfxBtn")
    sync_api.expect(btn).to_have_attribute("data-level", "medium")
    btn.click()
    sync_api.expect(btn).to_have_attribute("data-level", "high")
    btn.click()
    sync_api.expect(btn).to_have_attribute("data-level", "off")
    sync_api.expect(btn).not_to_have_class(re.compile(r"(^|\s)on(\s|$)"))
    assert page.evaluate("localStorage.getItem('hq.sfx')") == "0"
    page.reload()
    sync_api.expect(page.locator("#sfxBtn")).to_have_attribute("data-level", "off")
    bad = page.evaluate("""async () => {
        const names = ["dice","swing","hit","block","slay","fall","step1","step2","step3","door","shot","trap"];
        const ac = new OfflineAudioContext(1, 44100, 44100), bad = [];
        for (const n of names) {
          try { const r = await fetch(`sounds/${n}.ogg`); await ac.decodeAudioData(await r.arrayBuffer()); }
          catch (e) { bad.push(n + ": " + e); }
        }
        return bad;
    }""")
    assert bad == []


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
    # Noted by a timer: without a graphics card a frame can take longer than the veils last, so looking once a frame
    # (what wait_for_function does) can miss them.
    page.evaluate("() => { setInterval(() => { if (b3d.stats().effects > 0) window.veiled = true; }, 10); }")
    page.evaluate("async () => { await openDoor('H:3:18'); }")
    page.wait_for_function("window.veiled === true")                # the veils over the new squares
    page.wait_for_function("b3d.stats().effects === 0")
    assert page.evaluate("b3d.stats().fogEdges") > 0                 # the corridor runs on into the dark


def test_the_server_voice_reads_the_story_and_speaks_for_zargon(page, live_server):
    """Dave, 7 Dec 2026: the voice comes from the server (hqgm.tts, here a fake engine) when it can speak. The
    story goes a sentence or two at a time in the story voice; Claude's narration is spoken in Zargon's voice,
    once, on every board with the voice on. The browser's own voice stays quiet."""
    np = pytest.importorskip("numpy")

    class Tone:
        def create(self, text, voice, speed, lang):
            return np.zeros(2400, dtype=np.float32), 24000          # a tenth of a second of silence

    expect = sync_api.expect
    live_server.speaker.set_engine(Tone())
    page.reload()                                                     # the board asks the server once, at load
    expect(page.locator("#qnote.parchment.open")).to_be_visible()
    page.locator("#qnote").click()
    asked: list[tuple[str, str]] = []

    def on_request(req):
        if "/api/tts?" in req.url:
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(req.url).query)
            asked.append((q["role"][0], q["text"][0]))
    page.on("request", on_request)
    page.evaluate("""() => { window.__said = []; speechSynthesis.speak = u => window.__said.push(u.text); }""")
    expect(page.locator("#voiceBtn")).to_be_visible()
    page.locator("#voiceBtn").click()
    page.locator("#questBtn").click()
    deadline = time.time() + 10
    while not any(r == "story" for r, _ in asked) and time.time() < deadline:
        page.wait_for_timeout(100)
    story = [t for r, t in asked if r == "story"]
    assert story and story[0].startswith("Quest 1: The Trial. You have learned well"), asked
    assert all(len(t) < 400 for t in story)                          # a sentence or two, not the whole parchment
    page.locator("#qnote").click()
    res = mcp_call(live_server.mcp_url, "narrate", {"text": "You hear laughter in the dark."})
    assert res["ok"], res
    deadline = time.time() + 10
    while ("zargon", "You hear laughter in the dark.") not in asked and time.time() < deadline:
        page.wait_for_timeout(100)
    assert ("zargon", "You hear laughter in the dark.") in asked, asked
    page.reload()                                                     # an old line is not said again on reload
    expect(page.locator("#voiceBtn")).to_be_visible()
    page.wait_for_timeout(500)
    assert asked.count(("zargon", "You hear laughter in the dark.")) == 1
    assert page.evaluate("window.__said || []") == []


def test_zargons_parting_line_comes_after_mentors_epilogue(page, live_server):
    """Dave, 16 Dec 2026: Mentor closes the quest (the scroll, in the story voice) and Zargon has the last word. His line
    waits for the scroll, and closing the scroll early does not lose it. The browser's voice is replaced by one that
    speaks until it is cancelled."""
    expect = sync_api.expect
    page.evaluate("""() => {
      window.__said = []; let now = null;
      speechSynthesis.speak = u => { window.__said.push(u.text); now = u; };
      speechSynthesis.cancel = () => { const u = now; now = null; if (u && u.onend) u.onend(); };
    }""")
    page.locator("#voiceBtn").click()
    page.evaluate("window.__said.length = 0")
    mcp_merge(live_server.mcp_url, {
        "note": {"id": "end1-x", "kind": "ending", "eyebrow": "Victory!", "title": "Quest 1: The Trial",
                 "text": "Well done, my friends.", "lines": [], "gold": 0, "hero": None, "ts": "$now"},
        "speech": {"id": "zx", "text": "Enjoy it while it lasts.", "ts": "$now"}})
    expect(page.locator("#qnote.ending.open")).to_be_visible()
    page.wait_for_function("window.__said.some(t => t.includes('my friends'))")
    page.wait_for_timeout(300)
    assert not any("while it lasts" in t for t in page.evaluate("window.__said"))      # Mentor is still reading
    page.locator("#qnote").click()
    page.wait_for_function("window.__said.some(t => t.includes('while it lasts'))")


def test_zargon_speaks_before_his_monsters_act(page, live_server):
    """Dave, 12 Dec 2026: Zargon's narration came after the animations, telling what had already happened. Now
    the board waits for his words (voice.js narrationDone), then plays the attack."""
    np = pytest.importorskip("numpy")

    class Slow:
        def create(self, text, voice, speed, lang):
            return np.zeros(24000 * 2, dtype=np.float32), 24000     # two seconds of silence for every line

    expect = sync_api.expect
    live_server.speaker.set_engine(Slow())
    page.reload()
    expect(page.locator("#qnote.parchment.open")).to_be_visible()
    page.locator("#qnote").click()
    page.locator("#voiceBtn").click()                                 # also the click browsers want before audio
    assert mcp_call(live_server.mcp_url, "place_monster", {"type": "orc", "at": [1, 16]})["ok"]
    for nxt in ("Dwarf's turn", "Elf's turn", "Wizard's turn", "Type go in Claude"):
        end_turn_and_expect(page, nxt)
    page.wait_for_timeout(2500)                                       # "Voice on." has had its say
    page.evaluate("""() => { window.__t = {};
      new MutationObserver(() => { if (!__t.panel && document.querySelector('#cbx.show')) __t.panel = performance.now(); })
        .observe(document.querySelector('#cbx'), {attributes: true});
      const play = HTMLMediaElement.prototype.play;
      HTMLMediaElement.prototype.play = function () {
        if (!__t.voice) {
          __t.voice = performance.now();
          this.addEventListener('ended', () => { __t.ended = performance.now(); });
        }
        return play.call(this);
      }; }""")
    res = mcp_call(live_server.mcp_url, "zargon_turn", {"actions": [{"monster": "wm1", "attack": "elf"}],
                                                        "narration": "The orc lunges at the Elf."})
    assert res["ok"], res
    page.wait_for_function("window.__t.panel", timeout=LOAD_3D)
    t = page.evaluate("window.__t")
    assert t.get("voice") and t.get("ended"), t                       # he spoke, and finished ...
    assert t["panel"] >= t["ended"] - 50, t                           # ... before the attack played


def post_json(base: str, path: str, body: dict | None = None, method: str = "POST") -> dict:
    """A JSON request to the test server (the campaign endpoints, hqgm.server /api/campaigns)."""
    import urllib.error
    import urllib.request
    data = json.dumps(body).encode() if body is not None else (b"{}" if method == "POST" else None)
    req = urllib.request.Request(base + path.lstrip("/"), data=data, headers={"Content-Type": "application/json"},
                                 method=method)
    try:
        with urllib.request.urlopen(req) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        return json.loads(e.read())


@pytest.mark.slots
def test_an_open_board_follows_a_switch_of_campaign_and_back(page, live_server):
    """Issues #66 and #67: opening another campaign reloads every open board with the new game (so nothing of the
    old game replays, and the new campaign's parchment opens), and switching back to the first works though its
    game/state has a lower version than the one the board last saw. A board in the game stays past the title."""
    expect = sync_api.expect
    page.wait_for_function("S && S.order.length === 4")
    for hero in ("Dwarf", "Elf", "Wizard"):             # push the first game's version well past a new game's
        end_turn_and_expect(page, hero)
    assert post_json(live_server.url, "/api/campaigns", {"name": "Pair", "party": ["elf", "wizard"]})["ok"]
    expect(page.locator("#qnote.parchment.open")).to_be_visible()        # the new campaign's parchment, after the reload
    expect(page.locator("#title")).to_be_hidden()
    page.wait_for_function("S && S.order.join() === 'elf,wizard'")
    page.locator("#qnote").click()
    assert post_json(live_server.url, "/api/campaigns/my-campaign/open")["ok"]
    expect(page.locator("#banner")).to_contain_text("Wizard's turn")
    page.wait_for_function("S && S.order.length === 4 && S.active === 'wizard'")


@pytest.mark.slots
def test_the_title_screen_loads_starts_and_deletes_campaigns(page, live_server):
    """Issues #67 and #68: the menu button brings back the title screen; New campaign walks through the quest
    book, the party (picked from hero cards, in turn order) and a name, then goes into the new campaign; Load
    lists every campaign with its party and progress and switches to one; Delete asks first, refuses the open
    campaign and keeps a copy in saves/deleted/."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    expect(page.locator("#title")).to_be_visible()
    expect(page.locator("#tsContinueSub")).to_have_text("My campaign · Quest 1: The Trial")
    page.locator("#tsNew").click()
    expect(page.locator(".nc-book[aria-pressed=true]")).to_contain_text("The Quest Book")
    expect(page.locator(".nc-book")).to_contain_text("quests ready")
    page.locator("#ncNext").click()
    heroes = page.locator(".nc-hero")
    expect(heroes).to_have_count(4)
    expect(page.locator(".nc-hero[aria-pressed=true]")).to_have_count(4)  # the four base heroes, to start with
    expect(page.locator(".nc-hero[data-hero=barbarian]")).to_contain_text("Body 8")
    for hid in ("barbarian", "dwarf"):                                     # leave two out
        page.locator(f".nc-hero[data-hero={hid}]").click()
    expect(page.locator(".nc-order li")).to_have_count(2)
    page.locator(".nc-order [data-down='0']").click()                     # the Wizard goes first
    expect(page.locator(".nc-order li").first).to_contain_text("Wizard")
    page.locator(".nc-hero[data-hero=elf]").click()
    page.locator(".nc-hero[data-hero=wizard]").click()
    expect(page.locator("#ncNext")).to_be_disabled()                      # nobody chosen
    page.locator(".nc-hero[data-hero=wizard]").click()
    page.locator(".nc-hero[data-hero=elf]").click()
    page.locator("#ncNext").click()
    expect(page.locator(".nc-sum")).to_contain_text("Wizard, Elf")
    page.locator("#ncName").fill("Second run")
    page.locator("#ncNext").click()
    expect(page.locator("#qnote.parchment.open")).to_be_visible()        # in the new campaign, past the title
    expect(page.locator("#title")).to_be_hidden()
    page.wait_for_function("S && S.order.join() === 'wizard,elf' && S.active === 'wizard'")
    page.locator("#qnote").click()

    page.locator("#menuBtn").click()
    expect(page.locator("#tsContinueSub")).to_contain_text("Second run")
    page.locator("#tsLoadBtn").click()
    slots = page.locator("#tsSlots .ts-slot")
    expect(slots).to_have_count(2)
    expect(slots.first).to_contain_text("Second run")
    expect(slots.first).to_contain_text("Open now")
    expect(slots.first.locator(".ts-del")).to_have_count(0)               # the open campaign cannot be deleted
    expect(slots.first.locator(".ts-pt")).to_have_count(2)
    expect(slots.nth(1)).to_contain_text("The Quest Book · 0 quests completed · Quest 1: The Trial")
    expect(slots.nth(1).locator(".ts-pt")).to_have_count(4)

    # Delete asks first, then moves the folder aside.
    page.keyboard.press("Escape")
    expect(page.locator("#tsMenu")).to_be_visible()
    page.locator("#tsLoadBtn").click()
    page.locator("#tsSlots [data-load=my-campaign]").click()              # Load switches back
    expect(page.locator("#title")).to_be_hidden()
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    if page.locator("#qnote.open").is_visible():                       # its parchment, while under 45 s old
        page.locator("#qnote").click()
    page.locator("#menuBtn").click()
    page.locator("#tsLoadBtn").click()
    delete = page.locator("[data-del=second-run]")
    delete.click()
    expect(delete).to_have_text("Click again to delete")
    assert (live_server.save.parent.parent / "second-run").exists()       # not yet
    delete.click()
    expect(page.locator("#tsSlots .ts-slot")).to_have_count(1)
    expect(page.locator("#tsMsg")).to_contain_text("saves/deleted")
    kept = list((live_server.save.parent.parent.parent / "deleted").glob("second-run-*"))
    assert len(kept) == 1 and (kept[0] / "session.json").exists()
    page.keyboard.press("Escape")
    page.locator("#tsContinue").click()
    expect(page.locator("#title")).to_be_hidden()




def test_the_settings_screen_applies_each_setting_and_remembers_it(page, live_server):
    """Issue #70: Settings on the title screen (Menu > Settings, the only place since Dave, 10 Dec 2026) sets the
    view, the voice, the sound effects and the 3D options. Each applies at once, shows on the in-game controls,
    and is still set after a reload (stored where it always was)."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    page.locator("#tsSettingsBtn").click()
    expect(page.locator("#tsSettings")).to_be_visible()
    pick(page, "stSfx", "0")
    expect(page.locator("#sfxBtn")).to_have_attribute("data-level", "off")
    page.locator("#stVoice").check()
    expect(page.locator("#voiceBtn")).to_have_attribute("aria-pressed", "true")
    pick(page, "stWalls", "low")
    page.locator("#stTorch").uncheck()
    pick(page, "stView", "3d")
    page.wait_for_function("document.body.classList.contains('is3d')")
    page.wait_for_function("window.b3d && b3d.stats().dungeon > 0", timeout=LOAD_3D)
    assert page.evaluate("[b3d.opt.walls, b3d.opt.torches]") == ["low", False]

    page.reload()                                                         # the title was up: it shows again
    expect(page.locator("#title")).to_be_visible()
    page.locator("#tsSettingsBtn").click()
    expect_picked(page, "stView", "3d")
    expect_picked(page, "stSfx", "0")
    expect(page.locator("#stVoice")).to_be_checked()
    expect_picked(page, "stWalls", "low")
    expect(page.locator("#stTorch")).not_to_be_checked()
    page.keyboard.press("Escape")
    page.locator("#tsContinue").click()
    expect(page.locator("#title")).to_be_hidden()
    expect(page.locator("#view2dBtn, #view3dBtn, #set3dBtn, #set3d")).to_have_count(0)   # the game screen keeps Menu
    expect(page.locator("#menuBtn")).to_be_visible()


def test_the_title_screen_shows_the_hall_and_settings_switch_it_to_zargons_gaze(page, live_server):
    """Dave, 11 Dec 2026: the title screen's look. The Hall by default (the heroes in a torchlit hall, a 3D scene
    behind the menu, freed when the title closes); Settings switches it to Zargon's Gaze or the plain screen at
    once, behind the Settings panel, and the choice is still there after a reload."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    expect(page.locator("#title")).to_have_class(re.compile(r"\bts-hall\b"))
    page.wait_for_function("document.querySelector('#title .ts-stage').classList.contains('on')", timeout=LOAD_3D)
    page.locator("#tsSettingsBtn").click()
    expect_picked(page, "stTitle", "hall")
    pick(page, "stTitle", "gaze")
    expect(page.locator("#title")).to_have_class(re.compile(r"\bts-gaze\b"))
    page.wait_for_function("document.querySelector('#title .ts-stage').classList.contains('on')", timeout=LOAD_3D)
    page.reload()
    expect(page.locator("#title")).to_have_class(re.compile(r"\bts-gaze\b"))
    page.locator("#tsSettingsBtn").click()
    pick(page, "stTitle", "plain")
    expect(page.locator("#title")).to_have_class(re.compile(r"\bts-plain\b"))
    expect(page.locator("#title .ts-stage")).not_to_have_class(re.compile(r"\bon\b"))   # no 3D scene for plain
    page.keyboard.press("Escape")
    page.locator("#tsContinue").click()
    expect(page.locator("#title")).to_be_hidden()


@pytest.mark.slots
def test_a_hero_named_on_the_new_campaign_screen_is_called_by_name_and_renamed_in_the_armory(page, live_server):
    """Issue #98: the party step takes an optional name per hero; the board then calls the hero by it (the type
    shown small beside it), and the armory renames them. A name the server refuses is explained."""
    expect = sync_api.expect
    page.locator("#menuBtn").click()
    page.locator("#tsNew").click()
    page.locator("#ncNext").click()
    page.locator('.nc-hname[data-hname="dwarf"]').fill("Elf")              # a hero type: refused at Start
    page.locator('.nc-hero[data-hero="elf"]').click()                      # a redraw keeps what was typed
    expect(page.locator('.nc-hname[data-hname="dwarf"]')).to_have_value("Elf")
    page.locator("#ncNext").click()
    page.locator("#ncNext").click()
    expect(page.locator("#tsMsg")).to_contain_text("is a hero type")
    page.locator("#ncBack").click()
    page.locator('.nc-hname[data-hname="dwarf"]').fill("Borin")
    page.locator("#ncNext").click()
    expect(page.locator(".nc-sum")).to_contain_text("Barbarian, Borin (Dwarf), Wizard")
    page.locator("#ncName").fill("Named")
    page.locator("#ncNext").click()
    expect(page.locator("#title")).to_be_hidden()
    page.wait_for_function("S && S.heroes.dwarf.name === 'Borin'")
    if page.locator("#qnote.open").is_visible():
        page.locator("#qnote").click()
    card = page.locator('#heroes [data-hero="dwarf"]')
    expect(card).to_contain_text("Borin")
    expect(card.locator(".htype").first).to_have_text("Dwarf")
    page.locator("#actions button", has_text="End turn").click()           # the Barbarian's turn ends
    expect(page.locator("#banner")).to_contain_text("Borin's turn")

    assert mcp_call(live_server.mcp_url, "end_quest", {"outcome": "won"})["ok"]
    close_ending(page)
    armory = open_armory(page)
    armory.locator('[data-ahero="dwarf"]').click()
    expect(page.locator("#armoryName")).to_have_value("Borin")
    page.locator("#armoryName").fill("Gimrik")
    armory.locator(".arename button").click()
    page.wait_for_function("S.heroes.dwarf.name === 'Gimrik'")
    expect(armory.locator('[data-ahero="dwarf"]')).to_contain_text("Gimrik")
    assert mcp_call(live_server.mcp_url, "get_campaign", {})["heroes"]["dwarf"]["name"] == "Gimrik"


@pytest.mark.slots
def test_a_right_click_shows_no_browser_menu_except_in_a_text_box(page, live_server):
    """Dave, 10 Dec 2026: a right-click on the action bar opened the browser's menu ("Save Page As...") over the
    game. The board blocks it everywhere but text boxes (the campaign and hero names), which keep it for paste."""
    sync_api.expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    blocked = """sel => {
        const el = document.querySelector(sel);
        const ev = new MouseEvent("contextmenu", { bubbles: true, cancelable: true });
        el.dispatchEvent(ev);
        return ev.defaultPrevented;
    }"""
    for sel in ("#actions button", "#heroes .hero", "#board", "#menuBtn", "body"):
        assert page.evaluate(blocked, sel) is True, sel
    page.locator("#menuBtn").click()
    page.locator("#tsNew").click()
    page.locator("#ncNext").click()
    page.locator("#ncNext").click()
    assert page.evaluate(blocked, "#ncName") is False                  # the campaign name box keeps its menu


def test_shortcut_keys_press_the_action_bar_buttons(page, live_server):
    """Dave, 10 Dec 2026: Space rolls to move, Enter ends the turn, a letter for each common action. A key only
    presses its own button on the action bar, so a greyed-out action ignores it; each button shows its key."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    roll = page.locator("#actions button[data-key=' ']")
    expect(roll).to_contain_text("Space")
    expect(roll).to_have_attribute("title", re.compile(r"Roll to move \(Space\)"))
    expect(page.locator("#actions button[data-key='Enter']")).to_contain_text("End turn")
    page.keyboard.press("u")                                              # nothing to take back: no effect
    page.keyboard.press("Space")
    page.wait_for_function("S.turn && S.turn.moveRoll > 0")
    page.keyboard.press("Space")                                          # already rolled: the key does nothing
    page.keyboard.press("Enter")
    expect(page.locator("#banner")).to_contain_text("Dwarf's turn")
    assert page.evaluate("S.turn.moveRoll || 0") == 0

    page.locator("#menuBtn").click()                                      # the title screen: Enter is Continue,
    expect(page.locator("#tsContinue")).to_be_focused()
    page.keyboard.press("Enter")                                          # its focused button, not End turn
    expect(page.locator("#title")).to_be_hidden()
    expect(page.locator("#banner")).to_contain_text("Dwarf's turn")
    page.locator("#menuBtn").click()
    page.locator("#tsSettingsBtn").click()
    expect(page.locator(".st-keys")).to_contain_text("Space Roll to move")
    expect(page.locator(".st-keys")).to_contain_text("Enter End turn")
    page.keyboard.press("Escape")
    page.locator("#tsContinue").click()
    expect(page.locator("#banner")).to_contain_text("Dwarf's turn")       # Enter on the title did not end a turn


def test_enter_or_space_closes_a_scroll_without_also_ending_the_turn(page, live_server):
    """Dave, 10 Dec 2026: the scrolls (a search result, a quest note) closed only by a click or Escape. Enter and
    Space close them too, and the key that closes a scroll does nothing else (Enter is also End turn)."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    for key in ("Enter", "Space"):
        page.reload()                                                     # the parchment opens again (under 45 s old)
        expect(page.locator("#qnote.open")).to_be_visible()
        expect(page.locator("#qnote .hint")).to_have_text("Click, or press Enter, to close")
        page.keyboard.press(key)
        expect(page.locator("#qnote")).to_be_hidden()
        expect(page.locator("#banner")).to_contain_text("Barbarian's turn")   # no turn ended, no move rolled
        assert page.evaluate("S.turn.moveRoll || 0") == 0
