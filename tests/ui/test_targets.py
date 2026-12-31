"""Browser tests of choosing who a spell or an item is for (issue #180): the targets light up on the board with their
numbers, a click chooses one, and nothing is spent until Cast it. In 2D, in 3D and on the phone. The numbers themselves
are tests/test_figures.py, who is offered tests/test_options.py.
"""

from __future__ import annotations

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_phone import close_phones, open_phone  # noqa: E402, F401  (close_phones: an autouse fixture)
from ui_helpers import aim_at, dismiss_card, go_3d, keep_cards_up, mcp_merge, pick_spell, wait_until  # noqa: E402


def goblin(i: str, x: int, y: int, **kw) -> dict:
    return {"id": i, "t": "goblin", "x": x, "y": y, "name": None, "body": 1, "maxBody": 1, "attack": 2, "defend": 1, "mind": 1,
            "move": 10, **kw}


def wizards_turn(live_server, page, **extra) -> None:
    """The Wizard's turn with three goblins in the start room, left to right 1, 2, 3, and a fourth he cannot see."""
    mcp_merge(live_server.mcp_url, {"phase": "heroes", "active": "wizard", "pending": [],
        "heroes": {"barbarian": {"x": 1, "y": 14}, "dwarf": {"x": 1, "y": 15}, "elf": {"x": 1, "y": 16},
                   "wizard": {"x": 2, "y": 15}},
        "turn": {"hero": "wizard", "moveRoll": 5, "moveLeft": 5, "actionDone": False, "moved": False},
        "monsters": {"ga": goblin("ga", 3, 14), "gb": goblin("gb", 4, 15), "gc": goblin("gc", 4, 17),
                     "gz": goblin("gz", 20, 3)}, **extra})
    page.wait_for_function("S.active === 'wizard' && Object.keys(S.monsters).length === 4")


# Who a spell can be cast on now (aim.js aimList): what the 3D view lights up (the flat board went, issue #214).
AIM = "import('/js/board/aim.js').then(a => a.aimList(ui.aim).map(t => t.name).sort())"

def test_a_goblin_is_chosen_by_its_number_and_nothing_is_spent_until_cast_it(page, live_server):
    """Dave, 20 Dec 2026: with three goblins in a room there was no way to know which one the spell was for."""
    keep_cards_up(page)
    expect = sync_api.expect
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    wizards_turn(live_server, page)
    page.wait_for_function("Object.values(S.monsters).filter(m => m.n).length === 4")   # numbered, all the time
    pick_spell(page, "Ball of Flame")
    title, sub = page.locator("#aimBar .ab-title"), page.locator("#aimBar .ab-sub")
    expect(sub).to_have_text("Click a monster with a red ring. The Wizard can see 3.")
    expect(page.locator("#banner")).to_contain_text("Casting Ball of Flame")
    # who can be clicked (aim.js aimList: what the 3D view lights up; the board has no flat copy since issue #214)
    assert page.evaluate(AIM) == ["Goblin 1", "Goblin 2", "Goblin 3"]
    expect(page.locator("#actions button")).to_have_count(0)                    # the bar stands in for the buttons
    expect(page.locator("#aimBar .ab-cast")).to_have_count(0)
    # Choose one, then another: the question follows, and only Cast it casts.
    aim_at(page, "m:ga")
    expect(title).to_have_text("Ball of Flame on Goblin 1?")
    expect(sub).to_have_text("To change, click another goblin.")
    aim_at(page, "m:gb")
    expect(title).to_have_text("Ball of Flame on Goblin 2?")
    expect(page.locator("#aimBar .ab-pt b")).to_have_text("2")
    assert page.evaluate("(S.spellsUsed || {}).wizard || []") == []
    # Escape goes back to the turn with the spell unspent; Enter casts once a target is chosen.
    page.keyboard.press("Escape")
    expect(page.locator("#aimBar")).to_be_hidden()
    expect(page.locator("#actions button", has_text="Cast spell")).to_be_enabled()
    pick_spell(page, "Ball of Flame")
    page.keyboard.press("Enter")                                                # nobody chosen: nothing, not End turn either
    expect(page.locator("#banner")).to_contain_text("Wizard's turn")
    aim_at(page, "m:gb")
    page.keyboard.press("Enter")
    expect(page.locator("#aimBar")).to_be_hidden()
    dismiss_card(page, "Ball of Flame")
    assert page.evaluate("S.spellsUsed.wizard") == ["Ball of Flame"]
    ev = page.evaluate("S.fx.ev[0].d")
    assert ev["id"] == "gb" and ev["n"] == 2
    expect(page.locator("#log")).to_contain_text("Goblin 2")
    assert not errors, errors


def test_a_spell_with_nobody_to_see_and_one_the_server_refuses(page, live_server, monkeypatch):
    """With nobody in sight the picker stays and says so. A refusal shows in the bar, which stays for another choice."""
    expect = sync_api.expect
    wizards_turn(live_server, page)
    monkeypatch.setattr("hqgm.rules.spells.can_see", lambda *a, **kw: False)    # the server runs in this process
    pick_spell(page, "Ball of Flame")
    aim_at(page, "m:gc")
    page.locator("#aimBar .ab-cast").click()
    expect(page.locator("#aimBar .ab-msg")).to_contain_text("see")
    assert page.evaluate("(S.spellsUsed || {}).wizard || []") == []
    page.locator('#aimBar [data-do="cancel"]').click()
    mcp_merge(live_server.mcp_url, {"monsters": {k: {"__delete__": True} for k in ("ga", "gb", "gc")}})
    page.wait_for_function("Object.keys(S.monsters).length === 1")
    page.locator("#actions button", has_text="Cast spell").click()
    page.locator('#spellModal [data-spell="Ball of Flame"]').click()
    expect(page.locator("#spellModal .spellmsg")).to_have_text("The Wizard can see nobody to cast Ball of Flame on.")


def test_holy_water_is_aimed_like_a_spell(page, live_server):
    expect = sync_api.expect
    wizards_turn(live_server, page, items={"wizard": ["Holy Water"]})
    mcp_merge(live_server.mcp_url, {"monsters": {"ga": {"t": "zombie", "x": 3, "y": 15, "n": None}}})
    page.wait_for_function("S.monsters.ga.t === 'zombie'")
    page.locator('#heroes [data-hero="wizard"]').click()
    page.locator('#heroModal [data-tab="items"]').click()
    page.locator('#heroModal button[data-use="0"]').click()
    expect(page.locator("#heroModal")).to_be_hidden()
    wait_until(page, AIM + ".then(n => n.length === 1)")                          # the zombie beside the Wizard, no goblin
    aim_at(page, "m:ga")
    expect(page.locator("#aimBar .ab-title")).to_have_text("Holy Water on the Zombie?")
    page.locator("#aimBar .ab-cast").click()
    page.wait_for_function("!S.monsters.ga && !(S.items.wizard || []).length")


def test_in_3d_only_the_targets_answer_and_the_rest_goes_dark(page, live_server):
    expect = sync_api.expect
    go_3d(page)
    wizards_turn(live_server, page)
    page.wait_for_function("b3d.stats().reach > 0")
    pick_spell(page, "Ball of Flame")
    expect(page.locator(".aim-dark")).to_be_visible()
    assert page.evaluate("document.querySelector('.aim-dark').style.maskImage.split('radial-gradient').length - 1") == 3
    assert page.evaluate("b3d.stats().reach") == 0
    aim_at(page, "m:gb")
    expect(page.locator("#aimBar .ab-title")).to_have_text("Ball of Flame on Goblin 2?")
    page.locator('#aimBar [data-do="cancel"]').click()
    expect(page.locator(".aim-dark")).to_be_hidden()
    page.wait_for_function("b3d.stats().reach > 0")
    # Heroes can share a square, so they can be picked in the bar.
    pick_spell(page, "Water of Healing")
    aim_at(page, "h:wizard")
    expect(page.locator("#aimBar .ab-title")).to_have_text("Water of Healing on yourself?")


def test_the_phone_chooses_the_target_on_its_map(page, live_server):
    expect = sync_api.expect
    ph, _, errors = open_phone(page, live_server, heroes=["wizard"])
    wizards_turn(live_server, page)
    def pick(spell):
        ph.locator('[data-act="spells"]').tap()
        ph.locator(f'[data-act="spell"][data-name="{spell}"]').tap()
        expect(ph.locator("#sheet")).to_be_hidden()
    pick("Ball of Flame")
    expect(ph.locator(".mhead .mt")).to_contain_text("Choose a target")
    expect(ph.locator(".panel.aim")).to_contain_text("You can see 3 of them.")
    expect(ph.locator("svg.minimap [data-aim]")).to_have_count(3)
    expect(ph.locator('[data-act="aimcast"]')).to_have_count(0)
    ph.locator('svg.minimap [data-aim="m:gc"]').tap()
    expect(ph.locator(".mhead .mt")).to_contain_text("Cast it?")
    expect(ph.locator(".panel.aim .pt b")).to_have_text("Goblin 3")
    expect(ph.locator(".panel.aim .pt small")).to_have_text("1 of 1 Body left. To change, tap another goblin.")
    # Cancel goes back to the turn with nothing spent; Cast it casts and the map closes.
    ph.locator('[data-act="aimcancel"]').tap()
    expect(ph.locator(".screen.turn")).to_be_visible()
    assert page.evaluate("(S.spellsUsed || {}).wizard || []") == []
    pick("Ball of Flame")
    ph.locator('svg.minimap [data-aim="m:ga"]').tap()
    ph.locator('[data-act="aimcast"]').tap()
    page.wait_for_function("(S.spellsUsed || {}).wizard && S.spellsUsed.wizard.includes('Ball of Flame')")
    assert page.evaluate("S.fx.ev[0].d.id") == "ga"
    expect(ph.locator(".screen.turn")).to_be_visible()
    assert not errors, errors
