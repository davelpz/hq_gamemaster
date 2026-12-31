"""Browser tests of playing the game on the board: a hero round and a Zargon turn, the table playing
Zargon, combat and weapons, traps, Sir Ragnar, death, fog of war, a dropped connection and the keys.

Split out of tests/test_ui_smoke.py (issue #160); the fixtures are in conftest.py, the helpers in ui_helpers.py.
"""

from __future__ import annotations

import re
import time

import pytest

from hqgm import backups, dice

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import LOAD_3D, QUEST1, AllSkulls, end_turn_and_expect, expect_picked, mcp_call, mcp_merge, pick, wait_until  # noqa: E402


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


def test_armor_found_mid_quest_is_put_on_from_the_hero_popup(page, live_server):
    """Dave, 10 Dec 2026: Borin's Armor found in Quest 7 sat in the Dwarf's items until the armory. Now the hero
    popup offers Put on, on the hero's own turn."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert mcp_call(live_server.mcp_url, "gm_adjust", {"patch": {"items": {"barbarian": ["Helmet"]}},
                                                       "reason": "Test kit."})["ok"]
    defend = page.evaluate("S.heroes.barbarian.defend")
    page.locator('#heroes [data-hero="barbarian"]').click()
    page.locator('#heroModal [data-tab="items"]').click()
    page.locator('#heroModal button[data-wear="0"]').click()
    page.wait_for_function("S.heroes.barbarian.armorPieces && S.heroes.barbarian.armorPieces.includes('Helmet')")
    assert page.evaluate("S.heroes.barbarian.defend") == defend + 1
    assert page.evaluate("S.items.barbarian") == []
    expect(page.locator('#heroModal button[data-wear]')).to_have_count(0)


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


def test_the_hero_panel_shows_every_weapon_the_hero_owns(page, live_server):
    """Playtest (Dave, 24 Nov 2026): the Wizard bought a Staff; the panel showed it but not his Dagger. The gear tab
    (issue #206) shows the weapon in hand in the Weapon slot and the others as small slots under it."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"wizard": {"weapons": ["Dagger", "Staff"], "weapon": "Staff"}}})
    page.wait_for_function("S.heroes.wizard.weapon === 'Staff'")
    page.locator('#heroes [data-hero="wizard"]').click()
    weapon = page.locator('#heroModal .gcell:has(.gslot[data-slot="weapon"])')
    expect(weapon.locator(".gslot")).to_have_attribute("aria-label", "Weapon: Staff")
    expect(weapon.locator(".gmini")).to_have_count(1)
    expect(weapon.locator(".gmini")).to_have_attribute("aria-label", "Dagger")
    expect(page.locator("#heroModal .gdetail button.card")).to_have_attribute("data-card", "Staff")
    expect(page.locator("#heroModal .gdetail .gtext")).to_contain_text("Weapon, in hand")
    weapon.locator(".gmini").click()                                   # the carried one shows below when chosen
    expect(page.locator("#heroModal .gdetail button.card")).to_have_attribute("data-card", "Dagger")
    expect(page.locator("#heroModal .gdetail .gtext")).to_contain_text("Weapon, carried")
    expect(page.locator('#heroModal .gslot[data-slot="helmet"]')).to_have_attribute("aria-label", "Helmet: empty")


def test_the_hero_window_puts_armor_and_rings_in_their_slots(page, live_server):
    """Issue #206: each armor piece sits in the slot its card names, a worn ring in the Rings slot, and a potion on
    the Items tab, which counts only what is carried."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    mcp_merge(live_server.mcp_url, {"heroes": {"barbarian": {"armorPieces": ["Helmet", "Shield"], "armor": "Helmet, Shield"}},
                                    "items": {"barbarian": ["Ring of Fortitude", "Potion of Healing"]}})
    page.wait_for_function("(S.items.barbarian || []).length === 2")
    page.locator('#heroes [data-hero="barbarian"]').click()
    expect(page.locator('#heroModal .gslot[data-slot="helmet"]')).to_have_attribute("aria-label", "Helmet: Helmet")
    expect(page.locator('#heroModal .gslot[data-slot="shield"]')).to_have_attribute("aria-label", "Shield: Shield")
    worn = page.locator('#heroModal .gslot[data-slot="worn"]')
    expect(worn).to_have_attribute("aria-label", "Rings · cloak: Ring of Fortitude")
    expect(page.locator('#heroModal .gslot[data-slot="armor"]')).to_have_attribute("aria-label", "Armor: empty")
    page.locator('#heroModal .gslot[data-slot="shield"]').click()
    expect(page.locator("#heroModal .gdetail button.card")).to_have_attribute("data-card", "Shield")
    page.locator('#heroModal [data-tab="items"]').click()
    expect(page.locator('#heroModal [data-tab="items"]')).to_have_text("Items · 1")
    expect(page.locator("#heroModal .hpane button.card")).to_have_attribute("data-card", "Potion of Healing")
    page.locator('#heroModal [data-act="close"]').click()
    expect(page.locator("#heroModal")).to_be_hidden()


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
    page.wait_for_function("[...document.querySelectorAll('#miniMap title')].some(t => t.textContent === 'Found: pit trap')")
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
    expect(page.locator('#miniMap [data-ally="ragnar"]')).to_have_count(1)
    expect(page.locator('#heroes [data-hero="barbarian"] .ally-chip')).to_contain_text("Escorting Sir Ragnar")
    previous = dice.set_rng(AllSkulls())             # the red die a 1
    try:
        page.locator("#actions button", has_text="Move Sir Ragnar").click()
        page.wait_for_function("S.turn.allyRoll === 1")
    finally:
        dice.set_rng(previous)
    expect(page.locator("#actions button", has_text="Roll to move")).to_have_count(0)   # own turn over
    assert page.evaluate("S.options.turn.ally.ends.includes('3,15')")
    # what a click on square 3,15 in 3D does (view3d.js picked); the 3D clicks have their own tests (test_3d_board.py)
    page.evaluate("""Promise.all([import('/js/board/turn.js'), import('/js/board/core.js')])
        .then(([t, c]) => t.moveAlly(c.S.allies.ragnar, '3,15'))""")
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


def test_fog_of_war_covers_what_the_heroes_have_not_explored(page, live_server):
    """Fog of war: only room O (the stairway) is explored at the start; the move highlights stay out of the fog."""
    expect = sync_api.expect
    expect(page.locator("#banner")).to_contain_text("Barbarian's turn")
    assert page.evaluate("exploredSet().size") == 16                 # room O, 4 x 4
    sync_api.expect(page.locator("#miniMap path.fog")).to_have_count(1)
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Roll to move").click()
        page.wait_for_function("S.turn.moveRoll === 2")
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.options.turn.move.ends.every(k => exploredSet().has(k))")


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
    for sel in ("#actions button", "#heroes .hero", "#view3dBox", "#menuBtn", "body"):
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


def monsters_on_board(live_server, page) -> None:
    """Verag (hurt), two Dread Warriors (one hurt, one asleep) and an orc near the Barbarian, for the monster cards."""
    h = page.evaluate("S.heroes.barbarian")
    def mon(i, t, dx, dy, body, full, atk, dfn, mind, move, **kw):
        return {"id": i, "t": t, "x": h["x"] + dx, "y": h["y"] + dy, "body": body, "maxBody": full, "attack": atk,
                "defend": dfn, "mind": mind, "move": move, **kw}
    mcp_merge(live_server.mcp_url, {"monsters": {
        "dw1": mon("dw1", "dread_warrior", 2, 0, 2, 3, 4, 4, 3, 7),
        "dw2": mon("dw2", "dread_warrior", 2, 1, 3, 3, 4, 4, 3, 7, effects=[{"kind": "sleep", "src": "Sleep"}]),
        "or8": mon("or8", "orc", 1, 0, 1, 1, 3, 2, 2, 8),
        "ga8": mon("ga8", "gargoyle", 3, 2, 2, 3, 4, 5, 4, 6, name="Verag", immune=["Fire"], spells={"Fear": 1})}})


def test_monster_cards_show_who_is_on_the_board(page, live_server):
    """Issue #175: a card per kind with its numbers, named monsters first, hearts for each monster with more than 1
    Body; pointing marks them on the board; the last one gone takes its card away."""
    expect = sync_api.expect
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    rail = page.locator("#monRail")
    expect(rail.locator(".mon")).to_have_count(0)
    expect(rail).to_be_hidden()
    monsters_on_board(live_server, page)
    expect(rail.locator(".mon .name")).to_have_text(["Verag", "Orc", "Dread Warrior ×2"])
    warriors = rail.locator(".mon").nth(2)
    assert warriors.locator(".stat").all_inner_texts() == ["4", "4", "3", "3", "7"]
    expect(warriors.locator(".top .ht")).to_have_count(6)
    expect(warriors.locator(".top .ht.lost")).to_have_count(1)
    expect(rail.locator(".mon").nth(1).locator(".ht")).to_have_count(0)                  # 1 Body: no hearts
    warriors.hover()
    pointed = "import('/js/board/monsters.js').then(m => m.pointedIds().length)"     # what the 3D view marks
    wait_until(page, f"{pointed}.then(n => n === 2)")
    page.mouse.move(5, 5)
    wait_until(page, f"{pointed}.then(n => n === 0)")
    mcp_merge(live_server.mcp_url, {"monsters": {"ga8": {"__delete__": True}}})
    expect(rail.locator(".mon .name")).to_have_text(["Orc", "Dread Warrior ×2"])
    assert not errors, errors


def test_a_monster_card_opens_and_selects_one_on_the_board(page, live_server):
    """Issue #175: the larger card names the stats and gives each monster its Body and effects; Select picks that one
    on the board. What the players should find out by playing (spells, immunity) is not on it."""
    expect = sync_api.expect
    monsters_on_board(live_server, page)
    box = page.locator("#monModal")
    page.locator("#monRail .mon", has_text="Dread Warrior").click()
    expect(box.locator("h2")).to_have_text("Dread Warrior")
    expect(box.locator(".md-head p")).to_have_text("Two on the board")
    expect(box.locator(".md-row")).to_have_count(2)
    expect(box.locator(".md-row").nth(0)).to_contain_text("2 of 3")
    expect(box.locator(".md-row").nth(1)).to_contain_text("Asleep")
    box.locator('[data-select="dw2"]').click()
    expect(box).to_be_hidden()
    expect(page.locator("#monRail .mon.sel .name")).to_have_text("Dread Warrior ×2")
    page.locator("#monRail .mon", has_text="Verag").click()
    expect(box.locator(".md-head p")).to_have_text("A gargoyle")
    text = box.inner_text()
    assert "Fire" not in text and "Fear" not in text and "immune" not in text.lower(), text
    page.keyboard.press("Escape")
    expect(box).to_be_hidden()
    # An undead monster says so, and the card closes by itself when its monster has gone.
    h = page.evaluate("S.heroes.barbarian")
    mcp_merge(live_server.mcp_url, {"monsters": {"mu8": {"id": "mu8", "t": "mummy", "x": h["x"] + 1, "y": h["y"] + 1,
              "body": 2, "maxBody": 2, "attack": 3, "defend": 4, "mind": 0, "move": 4}}})
    page.locator("#monRail .mon", has_text="Mummy").click()
    expect(box.locator(".md-head p")).to_have_text("Undead")
    expect(box.locator(".md-note")).to_contain_text("Holy Water")
    mcp_merge(live_server.mcp_url, {"monsters": {"mu8": {"__delete__": True}}})
    expect(box).to_be_hidden()


def test_a_monster_card_waits_for_the_blow(page, live_server):
    """Issue #175: the card loses Body, or goes, when the battle panel shows the result, not while the dice roll."""
    expect = sync_api.expect
    h = page.evaluate("S.heroes.barbarian")
    mcp_merge(live_server.mcp_url, {"monsters": {"go8": {"id": "go8", "t": "goblin", "x": h["x"] + 1, "y": h["y"],
              "name": None, "body": 1, "maxBody": 1, "attack": 2, "defend": 1, "mind": 1, "move": 10}}})
    card = page.locator("#monRail .mon", has_text="Goblin")
    expect(card).to_be_visible()
    # Note, in the page, whether the card was still there once the server had already removed the goblin.
    page.evaluate("""() => { window.__waited = false; const t = setInterval(() => {
        if (!S.monsters.go8) { if (!document.querySelector('#monRail .mon')) clearInterval(t);
        else window.__waited = true; } }, 20); }""")
    previous = dice.set_rng(AllSkulls())
    try:
        page.locator("#actions button", has_text="Attack").first.click()
        expect(card).to_have_count(0)
    finally:
        dice.set_rng(previous)
    assert page.evaluate("S.monsters.go8 === undefined && window.__waited") is True
