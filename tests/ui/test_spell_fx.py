"""Browser tests of spells on the board: hero and Dread spells cast, their cards, what the board holds
back until a spell lands, lasting looks, Firestorm, Lightning Bolt, summons and Escape, the Genie, and spell fire.

Split out of tests/test_ui_smoke.py (issue #160); the fixtures are in conftest.py, the helpers in ui_helpers.py.
"""

from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import (  # noqa: E402
    LOAD_3D,
    choose_view,
    dismiss_card,
    end_turn_and_expect,
    go_3d,
    keep_cards_up,
    mcp_call,
    mcp_merge,
    wait_until,
)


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
