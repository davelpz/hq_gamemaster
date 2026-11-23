from hqgm import deck


def test_full_deck_has_24_cards():
    assert sum(deck.FULL_DECK.values()) == 24


def test_draw_rules():
    d = deck.new_deck(1)
    for _ in range(200):
        card, patch = deck.draw(d, "elf", 1)
        before = d["remaining"][card]
        after = patch["remaining"][card]
        if card in deck.RETURNS_TO_DECK:
            assert after == before
        else:
            assert after == before - 1
        assert patch["drawn"][-1] == {"round": 1, "hero": "elf", "card": card}
        d = {**d, **patch}
        if sum(d["remaining"].values()) == sum(d["remaining"][c] for c in deck.RETURNS_TO_DECK):
            break


def test_minus_carry_over():
    d = deck.new_deck(2, {"Potion of Healing": 1})
    assert d["remaining"]["Potion of Healing"] == 2
