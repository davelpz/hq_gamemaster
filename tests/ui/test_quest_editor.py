"""The quest editor page in a browser (issue #183, web/editor.html): the quest list and each Quest Book quest shown
whole, read-only, (phase 2) custom quests made, copied, renamed and deleted, (phase 3) the map tools with undo,
redo and saving, (phase 4) the form for the quest's text and rules, and (phase 5a) the notes and their steps (5b: flags,
conditions, locked doors; 5c: tripwires, places for items), (phase 6) Try it and the custom quest books. Its
server side is tests/test_editor.py; tests/conftest.py gives each test an empty custom-quest folder."""

import re

import pytest

sync_api = pytest.importorskip("playwright.sync_api")


def open_editor(page, live_server, where=""):
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(live_server.url + "editor" + where)
    return errors


def test_the_list_shows_the_quest_book_and_opens_a_quest(page, live_server):
    expect = sync_api.expect
    errors = open_editor(page, live_server)
    book = page.locator('.book[data-book="base"] .qrow')
    expect(book).to_have_count(14)
    expect(book.nth(1)).to_contain_text("The Rescue of Sir Ragnar")
    expect(page.locator('.book[data-book="custom"]')).to_contain_text("None yet.")
    book.nth(1).click()
    expect(page.locator(".robanner")).to_contain_text("read-only")
    expect(page.locator(".qmap .mon")).to_have_count(21)
    expect(page.locator(".side .parchment h2")).to_have_text("The Rescue of Sir Ragnar")
    expect(page.locator(".side .fact").nth(1)).to_contain_text("Sir Ragnar reaches the stairway")
    expect(page.locator(".side .note")).to_have_count(3)
    expect(page.locator(".side .ok")).to_have_text("All checks pass")
    # Click the Abomination: its card; then the letter X: its note; Escape goes back to the whole quest.
    page.locator('.qmap [data-pick="monster:20"]').click()
    expect(page.locator(".side h3")).to_have_text("Abomination")
    expect(page.locator(".side .stats")).to_contain_text("Body")
    assert float(page.locator("#qsel").get_attribute("width") or 0) > 0
    page.locator('.qmap [data-pick="letter:X"]').click()
    expect(page.locator(".side")).to_contain_text("the room of letter X is revealed")
    page.keyboard.press("Escape")
    expect(page.locator(".side .parchment")).to_be_visible()
    page.go_back()
    expect(page.locator('.book[data-book="base"] .qrow')).to_have_count(14)
    assert not errors, errors


def test_every_quest_of_the_book_draws(page, live_server):
    expect = sync_api.expect
    errors = open_editor(page, live_server)
    for n in range(1, 15):
        page.goto(f"{live_server.url}editor#/base/{n}")
        expect(page.locator(".crumbs")).to_contain_text(f"Quest {n}:")
        expect(page.locator(".qmap")).to_be_visible()
        assert page.locator(".qmap .mon").count() > 0
        expect(page.locator(".side .ok")).to_be_visible()
    assert not errors, errors


def test_custom_quests_are_made_copied_renamed_and_deleted(page, live_server):
    expect = sync_api.expect
    errors = open_editor(page, live_server)
    page.locator('[data-act="new"]').click()
    expect(page.locator(".crumbs")).to_contain_text("Quest 1: A new quest")
    expect(page.locator(".robanner")).to_have_count(0)
    expect(page.locator(".side .ok")).to_have_text("All checks pass")
    page.locator("#qname").fill("The Lost Vault")
    page.locator("#qname").press("Enter")
    expect(page.locator("#said")).to_have_text("Saved")
    expect(page.locator(".crumbs")).to_contain_text("Quest 1: The Lost Vault")
    expect(page.locator('.side [data-qfield="name"]')).to_have_value("The Lost Vault")   # the quest form (phase 4)
    # Copy a Quest Book quest: it opens as custom quest 2, whole.
    page.goto(f"{live_server.url}editor#/base/2")
    page.locator('.robanner [data-act="copy"]').click()
    expect(page.locator(".crumbs")).to_contain_text("Quest 2: The Rescue of Sir Ragnar (copy)")
    expect(page.locator(".qmap .mon")).to_have_count(21)
    # Delete asks first; Keep it keeps it, Delete it goes back to the list without it.
    page.locator('[data-act="delete"]').click()
    page.locator('[data-act="delete-no"]').click()
    expect(page.locator("#qname")).to_have_value("The Rescue of Sir Ragnar (copy)")
    page.locator('[data-act="delete"]').click()
    page.locator('[data-act="delete-yes"]').click()
    custom = page.locator('.book[data-book="custom"] .qrow')
    expect(custom).to_have_count(1)
    expect(custom.first).to_contain_text("The Lost Vault")
    assert not errors, errors


# ---------- The map tools (phase 3) ----------
C = 40   # a square in the map's SVG units


def at(page, ux, uy):
    """A point of the map (SVG units) on the page."""
    box = page.locator(".qmap").bounding_box()
    return box["x"] + ux * box["width"] / (26 * C), box["y"] + uy * box["height"] / (19 * C)


def click_map(page, ux, uy):
    page.mouse.click(*at(page, ux, uy))


def drag_map(page, a, b, steps=8):
    page.mouse.move(*at(page, *a))
    page.mouse.down()
    page.mouse.move(*at(page, *b), steps=steps)
    page.mouse.up()


def saved(page, live_server, n=1):
    return page.request.get(f"{live_server.url}api/editor/quest/custom/{n}").json()["quest"]


def new_custom_quest(page, live_server):
    errors = open_editor(page, live_server)
    page.locator('[data-act="new"]').click()
    sync_api.expect(page.locator(".crumbs")).to_contain_text("Quest 1: A new quest")
    return errors


def test_rock_paints_by_dragging_and_undo_redo_and_save_work(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    expect(page.locator('[data-act="undo"]')).to_be_disabled()
    page.locator('[data-tool="rock"]').click()
    # The corridor row y = 9 from x = 1 to x = 4: one drag, four squares, one step of the history.
    drag_map(page, (1 * C + 20, 9 * C + 20), (4 * C + 20, 9 * C + 20))
    expect(page.locator(".qmap .rock")).to_have_count(4)
    expect(page.locator('[data-act="save"]')).to_have_text("Save changes")
    page.locator('[data-act="undo"]').click()
    expect(page.locator(".qmap .rock")).to_have_count(0)
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")          # back where it was saved
    page.keyboard.press("Control+y")
    expect(page.locator(".qmap .rock")).to_have_count(4)
    # Starting a drag on rock clears it.
    drag_map(page, (1 * C + 20, 9 * C + 20), (2 * C + 20, 9 * C + 20))
    expect(page.locator(".qmap .rock")).to_have_count(2)
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    assert sorted(saved(page, live_server)["rock"]) == ["3,9", "4,9"]
    assert not errors, errors


def test_doors_secret_doors_blocked_squares_and_the_stairway(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    page.locator('[data-tool="door"]').click()
    click_map(page, 2 * C + 20, 4 * C + 2)                 # the wall between room A (2,3) and room C (2,4)
    expect(page.locator(".qmap .door")).to_have_count(1)
    click_map(page, 2 * C + 2, 2 * C + 20)                 # inside room A: no wall there
    expect(page.locator("#said")).to_contain_text("A door goes on a wall")
    expect(page.locator(".qmap .door")).to_have_count(1)
    page.locator('[data-tool="secret"]').click()
    click_map(page, 2 * C + 20, 4 * C + 2)                 # a secret door on the same wall replaces the door
    expect(page.locator(".qmap .door")).to_have_count(0)
    expect(page.locator(".qmap .secret")).to_have_count(1)
    page.locator('[data-tool="blocked"]').click()
    click_map(page, 1 * C + 20, 9 * C + 20)
    expect(page.locator(".qmap .blocked")).to_have_count(1)
    page.locator('[data-tool="stairs"]').click()
    click_map(page, 10 * C + 20, 1 * C + 20)
    # Select: drag the blocked square two squares right; select the secret door and tick "never found".
    page.locator('[data-tool="select"]').click()
    drag_map(page, (1 * C + 20, 9 * C + 20), (3 * C + 20, 9 * C + 20))
    expect(page.locator(".side h3")).to_have_text("Blocked square")
    page.locator('.qmap [data-pick="secret:0"]').click()
    page.locator('[data-field="search"]').check()
    expect(page.locator(".qmap .secret.hidden")).to_have_count(1)
    page.locator('[data-act="save"]').click()
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["doors"] == [] and q["secretDoors"] == [{"x": 2, "y": 4, "d": "H", "key": "H:2:4", "search": False}]
    assert q["blocked"] == [{"id": "b0", "x": 3, "y": 9}] and q["stairs"] == {"x": 10, "y": 1}
    # Delete takes the selected piece away; the stairway cannot be deleted.
    page.locator('.qmap [data-pick="blocked:0"]').click()
    page.keyboard.press("Delete")
    expect(page.locator(".qmap .blocked")).to_have_count(0)
    page.locator('.qmap [data-pick="stairs:0"]').click()
    page.keyboard.press("Delete")
    expect(page.locator("#said")).to_contain_text("Every quest has a stairway")
    assert not errors, errors


def test_leaving_with_unsaved_changes_asks_first(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    page.locator('[data-tool="blocked"]').click()
    click_map(page, 1 * C + 20, 9 * C + 20)
    page.locator(".crumbs a").click()
    expect(page.locator(".custombar .ask")).to_contain_text("not saved")
    page.locator('[data-act="leave-stay"]').click()
    expect(page.locator(".qmap .blocked")).to_have_count(1)
    page.locator(".crumbs a").click()
    page.locator('[data-act="leave-drop"]').click()
    expect(page.locator('.book[data-book="custom"] .qrow')).to_have_count(1)
    assert saved(page, live_server)["blocked"] == []
    assert not errors, errors


def test_furniture_monsters_traps_letters_and_marks(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    # A bookcase turned upright in room C, then turned back from the panel.
    page.locator('[data-tool="furniture"]').click()
    page.locator('select[data-opt="furniture"]').select_option("bookcase")
    page.locator("[data-opt-turn]").click()
    expect(page.locator(".toolopts")).to_contain_text("1 × 3")
    click_map(page, 1 * C + 20, 5 * C + 20)
    expect(page.locator(".side h3")).to_have_text("Bookcase")
    page.locator('[data-act="turn-piece"]').click()
    # Two orcs (or1, or2); the second becomes a named Dread Warrior with spells and a Fire immunity.
    page.locator('[data-tool="monster"]').click()
    click_map(page, 6 * C + 20, 5 * C + 20)
    click_map(page, 7 * C + 20, 6 * C + 20)
    expect(page.locator(".qmap .mon")).to_have_count(2)
    page.locator('.editbox select[data-field="t"]').select_option("dread_warrior")
    expect(page.locator('.editbox [data-field="attack"]')).to_have_value("4")
    page.locator('.editbox [data-field="name"]').fill("Grak")
    page.locator('.editbox [data-field="name"]').press("Enter")
    expect(page.locator(".qmap .mon.named")).to_have_count(1)
    page.locator('.editbox [data-field="spell:Fear"]').fill("2")
    page.locator('.editbox [data-field="spell:Fear"]').press("Enter")
    page.locator('.editbox [data-field="immune:Fire"]').check()
    page.locator('.editbox [data-field="body"]').fill("5")
    page.locator('.editbox [data-field="body"]').press("Enter")
    # A spear trap, a letter, two start squares, the Escape square, teleport squares 2 and 3.
    page.locator('[data-tool="trap"]').click()
    page.locator('select[data-opt="trap"]').select_option("spear")
    click_map(page, 12 * C + 20, 9 * C + 20)
    page.locator('[data-tool="letter"]').click()
    click_map(page, 2 * C + 20, 2 * C + 20)
    page.locator('[data-tool="start"]').click()
    click_map(page, 14 * C + 20, 9 * C + 20)
    click_map(page, 15 * C + 20, 9 * C + 20)
    page.locator('[data-tool="escape"]').click()
    click_map(page, 22 * C + 20, 2 * C + 20)
    page.locator('[data-tool="teleport"]').click()
    click_map(page, 22 * C + 20, 6 * C + 20)
    click_map(page, 23 * C + 20, 6 * C + 20)
    expect(page.locator(".qmap .teleport")).to_have_count(2)
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["furniture"] == [{"id": "f0", "t": "bookcase", "x": 1, "y": 5, "w": 3, "h": 1}]
    assert q["monsters"][0] == {"id": "or1", "t": "orc", "x": 6, "y": 5,
                                "move": 8, "attack": 3, "defend": 2, "body": 1, "mind": 2}
    assert q["monsters"][1] == {"id": "or2", "t": "dread_warrior", "x": 7, "y": 6, "move": 7, "attack": 4, "defend": 4, "body": 5,
                                "mind": 3, "name": "Grak", "spells": {"Fear": 2}, "immune": ["Fire"]}
    assert q["traps"] == [{"x": 12, "y": 9, "kind": "spear"}] and q["letters"] == {"A": [2, 2]}
    assert q["start"] == [[14, 9], [15, 9]] and q["escapeTo"] == [22, 2] and q["teleport"] == {"2": [22, 6], "3": [23, 6]}
    page.keyboard.press("Escape")                          # the whole quest beside the map: the checker's list
    expect(page.locator(".side .card.bad")).to_contain_text("note A: no text")      # a new letter's blank note (phase 5a)
    # Every new piece moves with Select and goes with Delete, a teleport square too.
    page.locator('[data-tool="select"]').click()
    drag_map(page, (12 * C + 20, 9 * C + 20), (12 * C + 20, 10 * C + 20))
    page.locator('.qmap [data-pick="teleport:3"]').click()
    page.keyboard.press("Delete")
    expect(page.locator(".qmap .teleport")).to_have_count(1)
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["traps"] == [{"x": 12, "y": 10, "kind": "spear"}] and q["teleport"] == {"2": [22, 6]}
    assert not errors, errors


# ---------- The quest's text and rules (phase 4) ----------

def fill(page, field, value):
    """Type into a field of the quest form and leave it (the form changes the quest when a field is left)."""
    box = page.locator(f'[data-qfield="{field}"]')
    box.fill(value)
    box.press("Tab")


def test_the_quest_form_changes_text_win_rewards_and_rules(page, live_server):
    expect = sync_api.expect
    errors = open_editor(page, live_server)
    page.goto(f"{live_server.url}editor#/base/3")
    page.locator('.robanner [data-act="copy"]').click()
    expect(page.locator(".crumbs")).to_contain_text("Lair of the Orc Warlord (copy)")
    fill(page, "name", "The Warlord Returns")
    expect(page.locator(".crumbs")).to_contain_text("Quest 1: The Warlord Returns")
    fill(page, "parchment", "Ulag is back.")
    # The reward: more gold, and still paid when Ulag dies (its "when" untouched).
    fill(page, "reward:0:gold", "300")
    # A second way to win: every monster dead, without coming home.
    page.locator('[data-rule="way-add"]').click()
    page.locator('[data-qfield="win:1:killedMode"]').select_option("all")
    page.locator('[data-qfield="win:1:home"]').uncheck()
    # No wandering monster: a sentence instead. Gold per orc, escape, a quest item.
    page.locator('[data-qfield="wandering"]').select_option("")
    fill(page, "wanderingText", "A cold wind blows.")
    fill(page, "bounty:orc", "15")
    page.locator('[data-qfield="escape"]').check()
    page.locator('[data-qfield="equipmentTaken"]').check()
    page.locator("#newitem").fill("Iron Key")
    page.locator("#newitem").press("Enter")
    expect(page.locator(".qitems")).to_contain_text("Iron Key")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["name"] == "The Warlord Returns" and q["parchment"] == "Ulag is back."
    assert q["reward"] == {"gold": 300, "split": True, "condition": "Ulag is destroyed", "when": {"killed": ["ulag"]}}
    assert q["win"] == [{"killed": ["ulag"]}, {"killed": "all", "home": False}]
    assert q["wandering"] is None and q["wanderingText"] == "A cold wind blows."
    assert q["bounty"] == {"orc": 15} and q["escape"] is True and q["questItems"] == {"Iron Key": {}}
    assert q["equipmentTaken"] == {"attack": 1, "defend": 2}
    # The checker sees the missing note that gives the equipment back.
    expect(page.locator(".side .card.bad")).to_contain_text("equipmentTaken")
    # Undo takes back the last change (the quest item), and the form follows.
    page.keyboard.press("Control+z")
    expect(page.locator(".qitems")).not_to_contain_text("Iron Key")
    # Removing the second way to win writes one object again.
    page.locator('[data-rule="way-del:1"]').click()
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["win"] == {"killed": ["ulag"]} and "questItems" not in q
    assert not errors, errors


# ---------- Notes and their steps (phase 5a) ----------

def nfill(page, field, value):
    box = page.locator(f'[data-nfield="{field}"]')
    box.fill(value)
    box.press("Tab")


def test_a_letters_note_with_a_chest_trap_a_trigger_and_steps(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    # A chest in room A, and letter A beside it: the letter comes with a blank treasure note, open in the panel.
    page.locator('[data-tool="furniture"]').click()
    page.locator('select[data-opt="furniture"]').select_option("chest")
    click_map(page, 2 * C + 20, 2 * C + 20)
    page.locator('[data-tool="letter"]').click()
    click_map(page, 3 * C + 20, 2 * C + 20)
    expect(page.locator(".noteform")).to_contain_text("Note A")
    nfill(page, "note|A|text", "The chest holds a little gold.")
    nfill(page, "note|A|gold", "50")
    page.locator('[data-nfield="note|A|once"]').check()
    page.locator('[data-additem="A"]').fill("Potion of Healing")
    page.locator('[data-additem="A"]').press("Enter")
    expect(page.locator(".noteform .items")).to_contain_text("Potion of Healing")
    # It happens by itself when a hero enters the room, and does two steps (added in the wrong order, then moved).
    page.locator('[data-nfield="note|A|when"]').select_option("enter")
    page.locator('[data-nfield="note|A|when.enter"]').select_option("A")
    page.locator('[data-addstep="n:A"]').select_option("give")
    page.locator('[data-nact="step-add|n:A"]').click()
    nfill(page, "step|n:A|0|item", "Staff")
    page.locator('[data-addstep="n:A"]').select_option("scroll")
    page.locator('[data-nact="step-add|n:A"]').click()
    nfill(page, "step|n:A|1|title", "A glint")
    nfill(page, "step|n:A|1|text", "Something shines in the chest.")
    page.locator('[data-nact="step-up|n:A|1"]').click()
    # The chest carries note A, so the note can have a chest trap.
    page.locator('[data-tool="select"]').click()
    page.locator('.qmap [data-pick="furniture:0"]').click()
    page.locator('.editbox select[data-field="note"]').select_option("A")
    page.locator('.qmap [data-pick="letter:A"]').click()
    page.locator('[data-nfield="note|A|trap"]').check()
    nfill(page, "note|A|trap.text", "A needle!")
    nfill(page, "note|A|trap.damage", "2")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["notes"]["A"] == {
        "kind": "treasure", "text": "The chest holds a little gold.", "gold": 50, "once": True, "items": ["Potion of Healing"],
        "when": {"enter": "A"},
        "do": [{"do": "scroll", "title": "A glint", "text": "Something shines in the chest."},
               {"do": "give", "item": "Staff", "to": "searcher"}],
        "trap": {"damage": 2, "poison": True, "text": "A needle!"}}
    assert q["furniture"][0]["note"] == "A" and q["traps"] == [{"x": 2, "y": 2, "kind": "poison_needle", "note": "A"}]
    # A quest item's "when used" steps, in the quest form.
    page.keyboard.press("Escape")
    page.locator("#newitem").fill("Bitter Draught")
    page.locator("#newitem").press("Enter")
    page.locator('[data-addstep="i:Bitter%20Draught"]').select_option("stone")
    page.locator('[data-nact="step-add|i:Bitter%20Draught"]').click()
    nfill(page, "step|i:Bitter%20Draught|0|turns", "3")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    assert saved(page, live_server)["questItems"] == {"Bitter Draught": {"do": [{"do": "stone", "turns": 3}]}}
    assert not errors, errors


def test_opening_a_copied_quests_notes_changes_nothing(page, live_server):
    """Quest 11's B (a chest trap that wakes and sets on a gargoyle) and Quest 2's X (three steps): opening the forms
    leaves the quest as it was, extra fields and all."""
    expect = sync_api.expect
    errors = open_editor(page, live_server)
    for n, letter, steps in ((11, "B", 2), (2, "X", 3)):
        page.goto(f"{live_server.url}editor#/base/{n}")
        page.locator('.robanner [data-act="copy"]').click()
        expect(page.locator("#qname")).to_have_value(re.compile(r"\(copy\)$"))
        page.locator(f'.qmap [data-pick="letter:{letter}"]').click()
        expect(page.locator(".noteform")).to_contain_text(f"Note {letter}")
        expect(page.locator(".noteform .step")).to_have_count(steps)
        expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    assert not errors, errors


# ---------- Flags, conditions and locked doors (phase 5b) ----------

def test_a_locked_door_a_flag_and_a_condition(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    page.locator('[data-tool="door"]').click()
    click_map(page, 2 * C + 20, 4 * C + 2)                 # the wall between room A and room C
    page.locator('[data-tool="letter"]').click()
    click_map(page, 2 * C + 20, 2 * C + 20)                # letter A in room A
    # The door is locked, opened by the Iron Key, which the hero keeps.
    page.locator('[data-tool="select"]').click()
    page.locator('.qmap [data-pick="door:0"]').click()
    page.locator('.editbox [data-field="lock"]').check()
    page.locator('.editbox [data-field="lockItem"]').fill("Iron Key")
    page.locator('.editbox [data-field="lockItem"]').press("Tab")
    page.locator('.editbox [data-field="lockKeep"]').check()
    expect(page.locator(".qmap .lockmark")).to_have_count(1)
    # Note A: when a hero enters room A, only if they carry the Iron Key: set the flag "seal", unlock... and win on it.
    page.locator('.qmap [data-pick="letter:A"]').click()
    nfill(page, "note|A|text", "The seal.")
    page.locator('[data-nfield="note|A|kind"]').select_option("event")
    page.locator('[data-nfield="note|A|when"]').select_option("enter")
    page.locator('[data-nfield="note|A|when.enter"]').select_option("A")
    page.locator('[data-addcond="A"]').select_option("carrying")
    page.locator('[data-nact="cond-add|A"]').click()
    nfill(page, "note|A|onlyIf.0.carrying", "Iron Key")
    page.locator('[data-addstep="n:A"]').select_option("setFlag")
    page.locator('[data-nact="step-add|n:A"]').click()
    nfill(page, "step|n:A|0|flag", "seal")
    page.keyboard.press("Escape")
    fill(page, "win:0:flag", "seal")
    page.locator("#newitem").fill("Iron Key")
    page.locator("#newitem").press("Enter")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["doors"] == [{"x": 2, "y": 4, "d": "H", "key": "H:2:4", "lock": {"item": "Iron Key", "keep": True}}]
    assert q["notes"]["A"] == {"kind": "event", "text": "The seal.", "when": {"enter": "A"},
                               "onlyIf": [{"carrying": "Iron Key"}], "do": [{"do": "setFlag", "flag": "seal", "value": 1}]}
    assert q["win"] == {"flag": "seal"}
    expect(page.locator(".side .ok")).to_have_text("All checks pass")
    assert not errors, errors


def test_a_tripwire_with_its_text_settings_and_steps(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    page.locator('[data-tool="trap"]').click()
    page.locator('select[data-opt="trap"]').select_option("tripwire")
    click_map(page, 12 * C + 20, 9 * C + 20)
    expect(page.locator(".side h3")).to_have_text("Tripwire")
    box = page.locator('.editbox [data-field="text"]')
    box.fill("A bell rings somewhere.")
    box.press("Tab")
    page.locator('.editbox [data-field="search"]').check()
    page.locator('.editbox [data-field="repeat"]').check()
    page.locator('[data-addstep="w:0"]').select_option("setFlag")
    page.locator('[data-nact="step-add|w:0"]').click()
    nfill(page, "step|w:0|0|flag", "alarm")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    assert saved(page, live_server)["traps"] == [{"x": 12, "y": 9, "kind": "tripwire", "text": "A bell rings somewhere.",
                                                 "search": False, "repeat": True,
                                                 "do": [{"do": "setFlag", "flag": "alarm", "value": 1}]}]
    # Back to a pit: the tripwire's own fields go.
    page.locator('.editbox [data-field="kind"]').select_option("pit")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    assert saved(page, live_server)["traps"] == [{"x": 12, "y": 9, "kind": "pit"}]
    assert not errors, errors


def test_a_place_for_an_item_and_a_note_that_waits_for_it(page, live_server):
    expect = sync_api.expect
    errors = new_custom_quest(page, live_server)
    page.locator('[data-tool="furniture"]').click()
    page.locator('select[data-opt="furniture"]').select_option("throne")
    click_map(page, 2 * C + 20, 2 * C + 20)                # a throne in room A
    page.locator('.editbox [data-field="place"]').check()
    for field, value in (("placeName", "the gem's seat"), ("placeWants", "Red Gem")):
        page.locator(f'.editbox [data-field="{field}"]').fill(value)
        page.locator(f'.editbox [data-field="{field}"]').press("Tab")
    page.locator('.editbox [data-field="placeHidden"]').check()
    expect(page.locator(".qmap .furn.place")).to_have_count(1)
    page.locator('[data-tool="letter"]').click()
    click_map(page, 3 * C + 20, 2 * C + 20)
    nfill(page, "note|A|text", "The throne glows.")
    page.locator('[data-nfield="note|A|kind"]').select_option("event")
    page.locator('[data-nfield="note|A|when"]').select_option("placed")
    page.locator('[data-nfield="note|A|when.placed"]').select_option("f0")
    page.locator('[data-addcond="A"]').select_option("on")
    page.locator('[data-nact="cond-add|A"]').click()
    page.locator('[data-nfield="note|A|onlyIf.0.on"]').select_option("f0")
    page.locator('[data-addstep="n:A"]').select_option("setFlag")
    page.locator('[data-nact="step-add|n:A"]').click()
    nfill(page, "step|n:A|0|flag", "glow")
    page.keyboard.press("Escape")
    page.locator("#newitem").fill("Red Gem")
    page.locator("#newitem").press("Enter")
    page.keyboard.press("Control+s")
    expect(page.locator('[data-act="save"]')).to_have_text("Saved")
    q = saved(page, live_server)
    assert q["furniture"][0]["place"] == {"name": "the gem's seat", "wants": "Red Gem", "hidden": True}
    assert q["notes"]["A"]["when"] == {"placed": "f0"} and q["notes"]["A"]["onlyIf"] == [{"on": "f0"}]
    assert not errors, errors


@pytest.mark.slots
def test_try_it_saves_the_quest_and_plays_it_in_the_try_out_campaign(page, live_server):
    """Phase 6a: Try it plays the quest as saved on the board, in the Try-out campaign."""
    from hqgm import editor, sets
    expect = sync_api.expect
    n = editor.copy_quest(sets.BASE, 2)
    errors = open_editor(page, live_server, f"#/custom/{n}")
    expect(page.locator(".qmap")).to_be_visible()
    page.locator("#qname").fill("Ragnar on trial")
    page.locator("#qname").press("Enter")                     # Rename saves it
    expect(page.locator("#said")).to_have_text("Saved")
    page.locator('[data-act="try"]').click()
    expect(page.locator("#said")).to_contain_text("Try-out campaign")
    expect(page.locator("#said a")).to_have_attribute("href", "/")
    listing = page.request.get(live_server.url + "api/campaigns").json()
    tried = next(s for s in listing["slots"] if s["slug"] == listing["current"])
    assert tried["name"] == "Try-out" and tried["questBookTitle"] == "Custom quests"
    book = page.request.get(live_server.url + "api/questbook").json()
    assert book["title"] == "Custom quests" and book["playing"] == n
    assert next(q for q in book["quests"] if q["n"] == n)["name"] == "Ragnar on trial"
    assert not errors, errors


def test_a_custom_quest_book_is_made_ordered_renamed_and_deleted(page, live_server):
    """Phase 6b: the books on the list screen, saved at each change (data/quests/custom/books.json)."""
    from hqgm import editor, sets
    expect = sync_api.expect
    for n in (1, 2):
        editor.copy_quest(sets.BASE, n)
    errors = open_editor(page, live_server)
    books = page.locator('.book[data-book="books"]')
    expect(books).to_contain_text("None yet.")
    books.locator('[data-bact="new"]').click()
    book = books.locator(".qbook")
    expect(book).to_have_count(1)
    book.locator("select").select_option("2")
    book.locator('[data-bact^="add|"]').click()
    expect(book.locator(".bquests li")).to_have_count(1)
    book.locator("select").select_option("1")
    book.locator('[data-bact^="add|"]').click()
    expect(book.locator(".bquests li")).to_have_count(2)
    book.locator('[data-bact^="up|"]').nth(1).click()                    # quest 1 first
    expect(book.locator(".bquests li").first).to_contain_text("The Trial (copy)")
    book.locator("[data-btitle]").fill("The Dark Road")
    book.locator("[data-btitle]").press("Tab")
    expect(book.locator("[data-btitle]")).to_have_value("The Dark Road")
    assert sets.custom_books() == [{"id": "book-1", "title": "The Dark Road", "quests": [1, 2]}]
    book.locator('[data-bact^="del|"]').click()
    expect(book).to_contain_text("A campaign playing it cannot go on")
    book.locator('[data-bact^="del-yes|"]').click()
    expect(books).to_contain_text("None yet.")
    assert sets.custom_books() == []
    assert not errors, errors
