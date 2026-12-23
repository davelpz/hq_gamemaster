"""The quest editor page in a browser (issue #183, web/editor.html): the quest list and each Quest Book quest shown
whole, read-only, and (phase 2) custom quests made, copied, renamed and deleted. Its server side is tests/test_editor.py;
tests/conftest.py gives each test an empty custom-quest folder."""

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
    expect(page.locator(".side .parchment h2")).to_have_text("The Lost Vault")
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
