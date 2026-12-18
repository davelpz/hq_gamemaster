"""Browser tests of the phone controller (issue #106, step 1): a phone joins as a hero, shows that hero, defends from
the phone when a monster attacks, and the big screen (the ``page`` fixture's board) follows on the same server. Step 4:
the big screen marks the heroes played from a phone and opens the join panel.

The phone is a second browser context in the same browser: a phone-sized window with touch, as Playwright's mobile
emulation gives it. The server side (the page is served, loads no 3D, every figure has a portrait) is
tests/test_phone_server.py.
"""

from __future__ import annotations

import pytest

from hqgm import dice

sync_api = pytest.importorskip("playwright.sync_api")

from ui_helpers import ACTION_TIMEOUT, AllSkulls, end_turn_and_expect, mcp_merge  # noqa: E402

PHONE = {"viewport": {"width": 390, "height": 844}, "device_scale_factor": 2, "has_touch": True, "is_mobile": True}


def open_phone(page, live_server, heroes=None, **ctx):
    """A phone beside the big screen: a new context in the same browser, on /phone. ``heroes``: already joined
    (remembered on the phone, as after a reload), else it opens on the join screen. ``ctx``: another device than a
    phone (a tablet). Returns (phone page, the URLs it asked for, its script errors)."""
    c = page.context.browser.new_context(**(ctx or PHONE))
    if heroes:
        c.add_init_script(f"localStorage.setItem('hq.phone.heroes', JSON.stringify({heroes!r}))")
    ph = c.new_page()
    ph.set_default_timeout(ACTION_TIMEOUT)
    seen: list[str] = []
    errors: list[str] = []
    ph.on("request", lambda r: seen.append(r.url))
    ph.on("pageerror", lambda e: errors.append(str(e)))
    ph.goto(live_server.url + "phone")
    return ph, seen, errors


def attack(live_server, page, hero: str, hits: int = 2) -> None:
    """Zargon's turn leaves an attack on ``hero`` waiting for its defense: an orc beside them, and the pending entry."""
    h = page.evaluate(f"S.heroes.{hero}")
    mcp_merge(live_server.mcp_url, {
        "phase": "zargon", "active": None,
        "monsters": {"or9": {"id": "or9", "t": "orc", "x": h["x"] + 1, "y": h["y"], "body": 1, "maxBody": 1,
                             "attack": 3, "defend": 2, "move": 8, "mind": 2}},
        "pending": [{"id": "p9", "mid": "or9", "hero": hero, "hits": hits}]})


def test_a_phone_joins_as_the_dwarf_and_defends_while_the_big_screen_follows(page, live_server):
    expect = sync_api.expect
    ph, seen, errors = open_phone(page, live_server)
    # Join: the party as portraits; nothing to play until a hero is ticked.
    expect(ph.locator(".jtile")).to_have_count(4)
    expect(ph.locator(".jhead p")).to_contain_text("The Trial")
    expect(ph.locator('[data-act="join"]')).to_be_disabled()
    ph.locator('.jtile[data-hero="dwarf"]').tap()
    expect(ph.locator('[data-act="join"]')).to_have_text("Play as Dwarf")
    ph.locator('[data-act="join"]').tap()
    # My hero: the card, whose turn it is, what they carry.
    expect(ph.locator(".hhead .name")).to_have_text("Dwarf")
    expect(ph.locator(".banner")).to_contain_text("Barbarian's turn")
    expect(ph.locator(".banner")).to_contain_text("You play next")
    expect(ph.locator(".pips .body")).to_have_text("7")
    expect(ph.locator(".cardbtn .cap")).to_contain_text(["Shortsword"])
    assert ph.evaluate("localStorage.getItem('hq.phone.heroes')") == '["dwarf"]'
    # A card opens full size and closes again.
    ph.locator(".cardbtn").first.tap()
    expect(ph.locator("#cardview img.big")).to_have_attribute("alt", "Shortsword")
    ph.locator('[data-act="cardclose"]').tap()
    expect(ph.locator("#cardview")).to_be_hidden()

    # An orc attacks the Dwarf: the phone flashes red, the Orc's two skulls drop in, and the Dwarf's two Defend dice
    # wait on the tray; they wake a moment later (the big screen plays the blow first).
    previous = dice.set_rng(AllSkulls())
    try:
        attack(live_server, page, "dwarf", hits=2)
        expect(ph.locator(".defend .foe .who b")).to_have_text("The Orc attacks you")
        expect(ph.locator("#flash")).to_have_class("on attack")
        expect(ph.locator(".foedice .die")).to_have_count(2)
        expect(ph.locator(".tray .d3")).to_have_count(2)
        expect(ph.locator(".trayhint")).to_contain_text("Hold your 2 Defend dice")
        # Hold the dice, then flick them up the tray: the defense goes to the server as they leave the hand.
        box = ph.locator(".tray").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] * 0.7
        ph.mouse.move(x, y)
        ph.mouse.down()
        for i in range(1, 5):
            ph.mouse.move(x + i * 5, y - i * 40)
        ph.mouse.up()
        # The dice land on the server's roll (every die a skull, so no shield), then both skulls strike: 2 Body.
        expect(ph.locator(".tray .d3.landed.skull")).to_have_count(2)
        expect(ph.locator(".tray .pop.on")).to_contain_text("-2")
        expect(ph.locator(".defend .me .heart.lost")).to_have_count(2)
    finally:
        dice.set_rng(previous)
    # The big screen follows: the defense happened on the server, the attack is gone.
    page.wait_for_function("S.heroes.dwarf.body === 5 && !(S.pending || []).length")
    ph.locator('[data-act="back"]').tap()
    expect(ph.locator(".pips .body")).to_have_text("5")
    expect(ph.locator(".feed")).to_contain_text("loses 2 Body")

    # A reload goes straight back to the hero (remembered on the phone), and does not replay the old defense.
    ph.reload()
    expect(ph.locator(".screen.hero")).to_be_visible()
    expect(ph.locator(".screen.defend")).to_have_count(0)
    expect(ph.locator("#tapsound")).to_be_visible()          # a reload needs a tap before the phone can sound
    # The phone loaded no 3D: no three.js, no models.
    assert not [u for u in seen if u.endswith(".glb") or "/vendor/three/" in u or "/board3d/" in u], seen
    assert not errors, errors


def test_a_defense_rolled_on_the_big_screen_is_thrown_on_the_phone_too(page, live_server):
    """The mouse defends for the Dwarf on the big screen: the phone's dice throw themselves onto that roll, with the
    Roll button (the way to throw without a flick) gone, and the outcome plays."""
    expect = sync_api.expect
    ph, _, errors = open_phone(page, live_server, heroes=["dwarf"])
    expect(ph.locator(".hhead .name")).to_have_text("Dwarf")
    previous = dice.set_rng(AllSkulls())
    try:
        attack(live_server, page, "dwarf", hits=1)
        expect(ph.locator(".rollbtn")).to_be_enabled()
        page.evaluate("import('/js/board/core.js').then(m => m.act('defend', {pid: 'p9'}))")
        expect(ph.locator(".tray .d3.landed.skull")).to_have_count(2)
        expect(ph.locator(".rollbtn")).to_be_hidden()
        expect(ph.locator(".tray .pop.on")).to_contain_text("-1")
    finally:
        dice.set_rng(previous)
    # Back to the hero by the Back button (it also goes back by itself after a few seconds).
    ph.locator('[data-act="back"]').tap()
    expect(ph.locator(".pips .body")).to_have_text("6")
    assert not errors, errors


def test_a_phone_only_offers_its_own_heroes_defense(page, live_server):
    """The Elf's phone shows nothing to press when the Dwarf is attacked; the big screen still has the Defend button."""
    expect = sync_api.expect
    ph, _, errors = open_phone(page, live_server, heroes=["elf"])
    expect(ph.locator(".hhead .name")).to_have_text("Elf")
    attack(live_server, page, "dwarf")
    expect(ph.locator(".banner")).to_contain_text("Zargon's turn")
    expect(ph.locator('[data-act="defend"]')).to_have_count(0)
    expect(ph.locator("#flash")).not_to_have_class("on attack")
    assert not errors, errors


def test_one_phone_plays_two_heroes_and_is_called_when_one_of_them_starts(page, live_server):
    expect = sync_api.expect
    ph, _, errors = open_phone(page, live_server)
    ph.locator('.jtile[data-hero="dwarf"]').tap()
    ph.locator('.jtile[data-hero="elf"]').tap()
    expect(ph.locator('[data-act="join"]')).to_have_text("Play as Dwarf and Elf")
    ph.locator('[data-act="join"]').tap()
    expect(ph.locator(".tab")).to_have_count(2)
    ph.locator('.tab[data-hero="elf"]').tap()
    expect(ph.locator(".hhead .name")).to_have_text("Elf")
    expect(ph.locator(".orn", has_text="Spells")).to_be_visible()     # the Elf casts: her spell cards show
    # The Barbarian ends his turn on the big screen: the Dwarf starts, so the phone flashes gold and shows him.
    end_turn_and_expect(page, "Dwarf's turn")
    expect(ph.locator(".banner.mine")).to_contain_text("Your turn")
    expect(ph.locator(".hhead .name")).to_have_text("Dwarf")
    expect(ph.locator("#flash")).to_have_class("on turn")
    expect(ph.locator('.tab[data-hero="dwarf"] .dot')).to_be_visible()
    # Change hero from the menu: back to the join screen with both still ticked.
    ph.locator('[data-act="menu"]').tap()
    ph.locator('[data-act="change"]').tap()
    expect(ph.locator(".jtile.on")).to_have_count(2)
    assert not errors, errors


def test_a_tablet_held_sideways_shows_the_hero_sheet_beside_the_cards(page, live_server):
    expect = sync_api.expect
    ph, _, errors = open_phone(page, live_server, heroes=["wizard"],
                       viewport={"width": 1180, "height": 820}, has_touch=True)
    expect(ph.locator(".screen.hero")).to_be_visible()
    assert ph.evaluate("getComputedStyle(document.querySelector('.screen.hero')).flexDirection") == "row"
    cols = ph.locator(".screen.hero > .col")
    a, b = cols.nth(0).bounding_box(), cols.nth(1).bounding_box()
    assert a and b and b["x"] > a["x"] + a["width"] - 1       # side by side
    assert not errors, errors


def test_the_big_screen_shows_who_plays_from_a_phone_and_how_to_join(page, live_server):
    """Step 4: a phone's hero is marked on the big screen's hero card and in the Phones panel, which has the
    address phones open (no QR code here: the test server answers only this computer, and the panel says so)."""
    expect = sync_api.expect
    expect(page.locator("#phonesBtn .pcount")).to_have_count(0)
    ph, _, errors = open_phone(page, live_server, heroes=["dwarf"])
    expect(ph.locator(".hhead .name")).to_have_text("Dwarf")
    expect(page.locator('#heroes .hero[data-hero="dwarf"] .onphone').first).to_be_attached()
    expect(page.locator('#heroes .hero[data-hero="elf"] .onphone')).to_have_count(0)
    expect(page.locator("#phonesBtn .pcount")).to_have_text("1")
    page.locator("#phonesBtn").click()
    panel = page.locator("#phonesPanel")
    expect(panel.locator('.pj-row[data-hero="dwarf"] .pj-tag')).to_have_text("On a phone")
    expect(panel.locator('.pj-row[data-hero="elf"] .pj-tag')).to_have_text("This screen")
    expect(panel.locator(".pj-scan")).to_contain_text("--host 0.0.0.0")
    # Joining a second hero from the menu updates the big screen at once.
    ph.locator('[data-act="menu"]').tap()
    ph.locator('[data-act="change"]').tap()
    ph.locator('.jtile[data-hero="elf"]').tap()
    ph.locator('[data-act="join"]').tap()
    expect(panel.locator('.pj-row[data-hero="elf"] .pj-tag')).to_have_text("On a phone")
    page.keyboard.press("Escape")
    expect(panel).to_be_hidden()
    # The phone goes away (its page closes): the marks go with it.
    ph.context.close()
    expect(page.locator("#heroes .onphone")).to_have_count(0)
    expect(page.locator("#phonesBtn .pcount")).to_have_count(0)
    assert not errors, errors
