"""The quest editor page in a browser (issue #183, web/editor.html): the quest list and each Quest Book quest shown
whole, read-only. Its server side is tests/test_editor.py."""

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
