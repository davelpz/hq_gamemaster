"""M6: effects, spells, items and searches, each checked against its card text with fixed dice."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hqgm import deck as deckmod
from hqgm import dice
from hqgm.actions import apply_action
from hqgm.rules import Illegal, combat, effects
from hqgm.rules import zargon as rz
from hqgm.rules.intents import new_game, roll_move, step
from hqgm.rules.items import give_item, use_item
from hqgm.rules.search import resolve_request
from hqgm.rules.spells import cast_dread_spell, cast_hero_spell

ROOT = Path(__file__).resolve().parent.parent
QUEST = json.loads((ROOT / "data" / "quests" / "quest1.json").read_text(encoding="utf-8"))
FX = {"id": "s5", "ts": 0}
# Room O (the stairway) holds all four heroes at the start: barbarian 1,14  dwarf 2,14  elf 1,15  wizard 2,15.


class Dice:
    """Scripted dice. ``faces`` for combat dice (cycled), ``reds`` for red dice (cycled)."""

    def __init__(self, faces=("skull",), reds=(1,)):
        self.faces, self.reds, self.i, self.j = list(faces), list(reds), 0, 0

    def choice(self, seq):
        f = self.faces[self.i % len(self.faces)]
        self.i += 1
        return f

    def randint(self, a, b):
        r = self.reds[self.j % len(self.reds)]
        self.j += 1
        return r


@pytest.fixture
def rig():
    """rig(faces=..., reds=...) fixes the dice for one test."""
    prev = dice._rng

    def set_(faces=("skull",), reds=(1,)):
        dice.set_rng(Dice(faces, reds))
    yield set_
    dice.set_rng(prev)


def orc(mid, x, y, **kw):
    return {"id": mid, "t": "orc", "x": x, "y": y, "name": None, "body": 1, "maxBody": 1, "attack": 3, "defend": 2,
            "move": 8, "mind": 2, **kw}


def turn_of(hero: str, *monsters, moves: int = 0) -> dict:
    s = new_game(QUEST)
    s["active"] = hero
    s["turn"].update(hero=hero, moveLeft=moves, moveRoll=moves or None)
    s["monsters"] = {m["id"]: m for m in monsters}
    s["seenM"] = [m["id"] for m in monsters]
    return s


# ----- hero spells -----

def test_spell_school_turn_and_once_per_quest(rig):
    rig()
    s = turn_of("wizard", orc("or9", 4, 17))
    with pytest.raises(Illegal, match="does not know Earth"):
        cast_hero_spell(s, QUEST, "wizard", "Rock Skin", "wizard", FX)
    with pytest.raises(Illegal, match="own turn"):
        cast_hero_spell(s, QUEST, "elf", "Rock Skin", "elf", FX)
    cast_hero_spell(s, QUEST, "wizard", "Courage", "barbarian", FX)
    assert s["spellsUsed"]["wizard"] == ["Courage"] and s["turn"]["actionDone"]
    assert s["reveal"]["card"] == "Courage" and s["reveal"]["deck"] == "spells"
    s["turn"]["actionDone"] = False
    with pytest.raises(Illegal, match="already cast Courage"):
        cast_hero_spell(s, QUEST, "wizard", "Courage", "barbarian", FX)


def test_line_of_sight_is_needed(rig):
    rig()
    s = turn_of("wizard", orc("or9", 3, 18))           # outside room O, the door H:3:18 is closed
    with pytest.raises(Illegal, match="cannot see"):
        cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)


def test_ball_of_flame_and_fire_of_wrath(rig):
    rig(reds=(5, 2))                                    # one save: Ball of Flame does 1 of 2
    s = turn_of("wizard", orc("or9", 4, 17, body=3, maxBody=3))
    out = cast_hero_spell(s, QUEST, "wizard", "Ball of Flame", "or9", FX)
    assert out["damage"] == 1 and s["monsters"]["or9"]["body"] == 2
    rig(reds=(6,))
    s = turn_of("wizard", orc("or9", 4, 17))
    assert cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)["damage"] == 0
    rig(reds=(3,))
    s = turn_of("wizard", orc("or9", 4, 17))
    cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)
    assert "or9" in s["dead"] and "or9" not in s["monsters"]


def test_genie_attack_and_door(rig):
    rig(faces=("skull",))                               # 5 skulls; the orc defends with 2 skulls, no black shields
    s = turn_of("wizard", orc("or9", 4, 17))
    out = cast_hero_spell(s, QUEST, "wizard", "Genie", "or9", FX)
    assert out["damage"] == 5 and "or9" in s["dead"] and s["fx"]["ev"][0]["a"]["id"] == "wizard"
    s = turn_of("wizard")
    cast_hero_spell(s, QUEST, "wizard", "Genie", None, FX, door="H:3:18")
    assert s["doors"]["H:3:18"] == "open"


def test_sleep_and_tempest_on_monsters(rig):
    rig(reds=(1, 1))                                    # the orc (Mind 2) fails to resist
    s = turn_of("wizard", orc("or9", 4, 17), {"id": "sk9", "t": "skeleton", "x": 4, "y": 16, "name": None,
                                              "body": 1, "maxBody": 1, "attack": 2, "defend": 2, "move": 6, "mind": 0})
    cast_hero_spell(s, QUEST, "wizard", "Sleep", "or9", FX)
    assert effects.has(s["monsters"]["or9"], "sleep")
    s = turn_of("wizard", {"id": "sk9", "t": "skeleton", "x": 4, "y": 16, "name": None, "body": 1, "maxBody": 1,
                           "attack": 2, "defend": 2, "move": 6, "mind": 0})
    with pytest.raises(Illegal, match="mummies, zombies or skeletons"):
        cast_hero_spell(s, QUEST, "wizard", "Sleep", "sk9", FX)
    s = turn_of("wizard", orc("or9", 4, 17))
    cast_hero_spell(s, QUEST, "wizard", "Tempest", "or9", FX)
    assert s["monsters"]["or9"]["skipRound"] == 1


def test_courage_adds_two_dice_once_and_rock_skin_adds_one_until_hurt(rig):
    rig(faces=("white",))
    s = turn_of("barbarian", orc("or9", 1, 13 + 0))     # placeholder position, moved next to the barbarian below
    s["monsters"]["or9"].update(x=1, y=16)
    s["heroes"]["barbarian"].update(x=1, y=17)
    effects.add(s["heroes"]["barbarian"], "attackDice", "Courage", n=2, breakNoLos=True)
    combat.attack(s, "barbarian", "or9", FX)
    assert len(s["fx"]["ev"][0]["atk"]) == 5 and not effects.has(s["heroes"]["barbarian"], "attackDice")
    # Rock Skin: one more defense die, broken by the first lost Body Point.
    s = turn_of("barbarian")
    effects.add(s["heroes"]["dwarf"], "rockSkin", "Rock Skin", n=1)
    s["pending"] = [{"id": "p1", "mid": "x", "hero": "dwarf", "hits": 3}]
    rig(faces=("skull",))
    combat.defend(s, "p1", FX)
    assert len(s["fx"]["ev"][0]["def"]) == 3 and not effects.has(s["heroes"]["dwarf"], "rockSkin")


def test_swift_wind_doubles_the_movement_dice(rig):
    rig(reds=(2,))
    s = turn_of("elf")
    effects.add(s["heroes"]["elf"], "moveDice", "Swift Wind", mult=2)
    assert roll_move(s) == [2, 2, 2, 2] and s["turn"]["moveLeft"] == 8
    assert not effects.has(s["heroes"]["elf"], "moveDice")


def test_pass_through_rock_and_veil_of_mist(rig):
    s = turn_of("barbarian", moves=3)
    s["heroes"]["barbarian"].update(x=3, y=17)
    effects.add(s["heroes"]["barbarian"], "passThroughRock", "Pass Through Rock")
    step(s, QUEST, (3, 18), last=True)                  # through the closed door H:3:18 (a wall for this move)
    assert (s["heroes"]["barbarian"]["x"], s["heroes"]["barbarian"]["y"]) == (3, 18)
    assert not effects.has(s["heroes"]["barbarian"], "passThroughRock")
    s = turn_of("barbarian", orc("or9", 3, 16), moves=3)
    s["heroes"]["barbarian"].update(x=3, y=15)
    with pytest.raises(Illegal, match="monster"):
        step(s, QUEST, (3, 16))
    effects.add(s["heroes"]["barbarian"], "veilOfMist", "Veil of Mist")
    with pytest.raises(Illegal, match="monster"):
        step(s, QUEST, (3, 16), last=True)              # may pass, not stop
    step(s, QUEST, (3, 16))
    step(s, QUEST, (3, 17), last=True)


def test_healing_at_the_moment_of_death(rig):
    s = turn_of("wizard")
    s["heroes"]["elf"].update(body=0, alive=False)
    with pytest.raises(Illegal, match="moment of death"):
        cast_hero_spell(s, QUEST, "wizard", "Water of Healing", "elf", FX)
    s["phase"], s["active"] = "zargon", None
    cast_hero_spell(s, QUEST, "wizard", "Water of Healing", "elf", FX, at_death=True)
    assert s["heroes"]["elf"]["alive"] and s["heroes"]["elf"]["body"] == 4 and s["heroes"]["wizard"]["mind"] == 5


def test_wand_of_magic_allows_two_different_spells(rig):
    rig(reds=(6,))
    s = turn_of("wizard", orc("or9", 4, 17, body=3, maxBody=3))
    s["items"] = {"wizard": ["Wand of Magic"]}
    cast_hero_spell(s, QUEST, "wizard", "Courage", "barbarian", FX)
    assert not s["turn"]["actionDone"]
    with pytest.raises(Illegal, match="already cast"):
        cast_hero_spell(s, QUEST, "wizard", "Courage", "dwarf", FX)
    cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)
    assert s["turn"]["actionDone"]


# ----- Dread spells -----

def zturn(*monsters) -> dict:
    s = new_game(QUEST)
    s.update(phase="zargon", active=None, turn=None, zargonDone=False)
    s["monsters"] = {m["id"]: m for m in monsters}
    s["seenM"] = [m["id"] for m in monsters]
    return s


def test_dread_fear_sleep_and_turn_start_breaks(rig):
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Fear", "wizard", FX)      # (the Wizard stands between the orc and the Barbarian)
    with pytest.raises(Illegal, match="already cast a spell"):
        cast_dread_spell(s, QUEST, "or9", "Sleep", "dwarf", FX)
    with pytest.raises(Illegal, match="instead of attacking"):
        rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 15], "attack": "wizard"}], "", FX)
    rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 15]}], "", FX)   # moving is fine; the round starts
    assert effects.has(s["heroes"]["wizard"], "fear")
    # Round 2 reaches the Wizard: rolling 1s on 6 Mind dice does not break Fear, and Fear does not skip the turn.
    for _ in range(3):
        apply_action(s, QUEST, "end_turn", {}, FX)
    assert s["active"] == "wizard" and effects.has(s["heroes"]["wizard"], "fear")
    assert any("tries to break Fear" in e["m"] for e in s["log"])


def test_dread_sleep_skips_the_hero_turn_until_broken(rig):
    rig(reds=(2,))
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Sleep", "wizard", FX)
    rz.zargon_turn(s, QUEST, [], "", FX)
    for _ in range(3):
        apply_action(s, QUEST, "end_turn", {}, FX)
    # The Wizard is the last hero: asleep, the turn passes on to Zargon.
    assert s["phase"] == "zargon" and any("Wizard is asleep" in e["m"] for e in s["log"])


def test_firestorm_hits_everyone_in_the_room_but_the_caster(rig):
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17), orc("or8", 4, 16))
    out = cast_dread_spell(s, QUEST, "or9", "Firestorm", None, FX)
    assert {v.get("hero") or v.get("monster") for v in out["victims"]} == {"barbarian", "dwarf", "elf", "wizard", "or8"}
    assert s["heroes"]["wizard"]["body"] == 1 and "or9" in s["monsters"] and "or8" in s["dead"]


def test_summon_orcs_places_them_around_the_caster(rig):
    rig(reds=(6,))
    s = zturn(orc("or9", 4, 17))
    out = cast_dread_spell(s, QUEST, "or9", "Summon Orcs", None, FX)
    assert len(out["placed"]) == 6 and all(s["monsters"][m]["t"] == "orc" for m in out["placed"])


def test_lightning_bolt_runs_until_a_wall(rig):
    s = zturn(orc("or9", 4, 14))
    out = cast_dread_spell(s, QUEST, "or9", "Lightning Bolt", None, FX, direction="W")
    assert out["path"] == [[3, 14], [2, 14], [1, 14]]
    assert s["heroes"]["dwarf"]["body"] == 5 and s["heroes"]["barbarian"]["body"] == 6


def test_dread_spells_that_need_a_ruling_change_nothing(rig):
    s = zturn(orc("or9", 4, 17))
    for spell in ("Escape", "Summon Specters"):           # Quest 1 has no escapeTo; no Specter card yet
        assert "needs_ruling" in cast_dread_spell(s, QUEST, "or9", spell, "barbarian", FX)
    assert "dreadUsed" not in s


def test_rust_destroys_a_metal_sword_or_a_helmet_but_not_artifacts():
    s = zturn(orc("or9", 4, 17))
    with pytest.raises(Illegal, match="no metal sword or helmet"):       # the Wizard carries a Dagger
        cast_dread_spell(s, QUEST, "or9", "Rust", "wizard", FX)
    out = cast_dread_spell(zturn(orc("or9", 3, 15)), QUEST, "or9", "Rust", "dwarf", FX)
    assert out["destroyed"] == "Shortsword"
    s = zturn(orc("or9", 3, 15))
    cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    assert s["heroes"]["dwarf"]["weapon"] is None and s["heroes"]["dwarf"]["attack"] == 1
    assert s["lostItems"]["dwarf"] == ["Shortsword"]
    s = zturn(orc("or9", 3, 15))
    s["heroes"]["dwarf"].update(armor="Helmet", defend=3, weapon="Spirit Blade")
    out = cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    dwarf = s["heroes"]["dwarf"]
    assert out["destroyed"] == "Helmet" and dwarf["defend"] == 2 and dwarf["weapon"] == "Spirit Blade"


def test_escape_hides_the_caster_at_the_quests_escape_square():
    quest = dict(QUEST, escapeTo=[12, 18])
    s = zturn(orc("or9", 4, 17))
    out = cast_dread_spell(s, quest, "or9", "Escape", None, FX)
    assert "or9" not in s["monsters"] and "or9" not in s["seenM"]
    hidden = next(m for m in out["questMonsters"] if m["id"] == "or9")
    assert (hidden["x"], hidden["y"]) == (12, 18)


def test_zargon_turn_move_then_cast():
    s = zturn(orc("or9", 4, 17))
    out = rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 16], "cast": {"spell": "Fear", "target": "wizard"}}], "", FX)
    assert out["results"][0]["cast"]["spell"] == "Fear" and effects.has(s["heroes"]["wizard"], "fear")
    with pytest.raises(Illegal, match="not both"):
        rz.zargon_turn(zturn(orc("or9", 4, 17)), QUEST,
                       [{"monster": "or9", "attack": "wizard", "cast": {"spell": "Fear", "target": "wizard"}}], "", FX)


# ----- items -----

def test_potions(rig):
    rig(reds=(4,))
    s = turn_of("barbarian")
    s["items"] = {"elf": ["Potion of Healing", "Potion of Strength"]}
    s["heroes"]["elf"].update(body=0, alive=False)
    with pytest.raises(Illegal, match="Only a Potion of Healing"):
        use_item(s, QUEST, "elf", "Potion of Strength", None, 9, 0)
    use_item(s, QUEST, "elf", "Potion of Healing", None, 9, 0)          # at the moment of death, any phase
    assert s["heroes"]["elf"]["alive"] and s["heroes"]["elf"]["body"] == 4
    assert s["itemsUsed"]["elf"] == ["Potion of Healing"] and s["reveal"]["card"] == "Potion of Healing"
    use_item(s, QUEST, "elf", "Potion of Strength", None, 9, 0)
    assert effects.get(s["heroes"]["elf"], "attackDice")[0]["n"] == 2


def test_heroic_brew_gives_two_attacks(rig):
    rig(faces=("white",))
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Heroic Brew"]}
    use_item(s, QUEST, "barbarian", "Heroic Brew", None, 9, 0)
    combat.attack(s, "barbarian", "or9", FX)
    assert not s["turn"]["actionDone"]
    combat.attack(s, "barbarian", "or9", FX)
    assert s["turn"]["actionDone"]


def test_holy_water_and_give(rig):
    s = turn_of("dwarf", {"id": "sk9", "t": "skeleton", "x": 3, "y": 14, "name": None, "body": 1, "maxBody": 1,
                          "attack": 2, "defend": 2, "move": 6, "mind": 0})
    s["items"] = {"dwarf": ["Holy Water", "Potion of Defense"]}
    use_item(s, QUEST, "dwarf", "Holy Water", "sk9", 9, 0)
    assert "sk9" in s["dead"] and s["turn"]["actionDone"]
    give_item(s, "dwarf", "wizard", "Potion of Defense")
    assert s["items"]["wizard"] == ["Potion of Defense"] and s["items"]["dwarf"] == []
    with pytest.raises(Illegal, match="giver's own turn"):
        give_item(s, "wizard", "elf", "Potion of Defense")


def test_passive_items_are_not_used():
    s = turn_of("barbarian")
    s["items"] = {"barbarian": ["Talisman of Lore"]}
    with pytest.raises(Illegal, match="works all the time"):
        use_item(s, QUEST, "barbarian", "Talisman of Lore", None, 9, 0)


def test_potion_of_battle_rerolls_between_the_attack_roll_and_the_defense(rig):
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Potion of Battle"]}
    rig(faces=("white",))
    combat.attack(s, "barbarian", "or9", FX)                      # 3 blanks: the attack waits for the choice
    assert s["turn"]["attackRoll"]["atk"] == ["white"] * 3 and "fx" not in s
    with pytest.raises(Illegal, match="Finish the attack"):
        apply_action(s, QUEST, "end_turn", {}, FX)
    other = turn_of("barbarian")
    other["items"] = {"barbarian": ["Potion of Battle"]}
    with pytest.raises(Illegal, match="right after your attack roll"):     # no attack roll waiting
        use_item(other, QUEST, "barbarian", "Potion of Battle", None, 9, 0)
    rig(faces=("skull", "skull", "skull", "white", "white"))   # the reroll: 3 skulls; the orc rolls 2 whites
    apply_action(s, QUEST, "finish_attack", {"reroll": True}, FX)
    assert s["fx"]["ev"][0]["atk"] == ["skull"] * 3 and "or9" in s["dead"]
    assert s["itemsUsed"]["barbarian"] == ["Potion of Battle"] and s["turn"]["actionDone"]
    assert "attackRoll" not in s["turn"]


def test_keeping_the_roll_keeps_the_potion(rig):
    s = turn_of("barbarian", orc("or9", 1, 16, body=3, maxBody=3))
    s["heroes"]["barbarian"].update(x=1, y=17)
    s["items"] = {"barbarian": ["Potion of Battle"]}
    rig(faces=("skull",))
    combat.attack(s, "barbarian", "or9", FX)
    apply_action(s, QUEST, "finish_attack", {"reroll": False}, FX)
    assert s["items"]["barbarian"] == ["Potion of Battle"] and s["fx"]["ev"][0]["hits"] == 3


def test_venom_antidote_heals_only_counted_poison_damage():
    s = turn_of("barbarian")
    s["items"] = {"elf": ["Venom Antidote", "Venom Antidote"]}
    with pytest.raises(Illegal, match="has none"):
        use_item(s, QUEST, "elf", "Venom Antidote", None, 9, 0)
    s["heroes"]["elf"].update(body=2, poisonDamage=3)
    use_item(s, QUEST, "elf", "Venom Antidote", None, 9, 0)
    assert s["heroes"]["elf"]["body"] == 4 and s["heroes"]["elf"]["poisonDamage"] == 1


# ----- searches -----

def search_state(hero: str, x: int, y: int, kind: str = "treasure") -> dict:
    s = turn_of(hero)
    s["heroes"][hero].update(x=x, y=y)
    s["requests"] = [{"hero": hero, "kind": kind, "round": 1, "x": x, "y": y}]
    return s


def test_quest_note_treasure_once_then_nothing():
    s = search_state("elf", 10, 3)                      # room E holds note D: 84 gold, once
    out, patch = resolve_request(s, QUEST, None, None, None, 9, 0, FX)
    assert out["gold"] == 84 and s["heroes"]["elf"]["gold"] == 84 and s["notesTaken"] == ["D"] and patch is None
    assert s["note"]["gold"] == 84 and s["requests"] == []
    s["requests"] = [{"hero": "dwarf", "kind": "treasure", "round": 1, "x": 10, "y": 3}]
    out, _ = resolve_request(s, QUEST, None, None, None, 10, 0, FX)
    assert out["alreadyTaken"] and s["heroes"]["dwarf"]["gold"] == 0


def test_deck_draws_gold_potion_hazard_wandering(rig):
    for card, check in [("Gold!", lambda s, o: s["heroes"]["elf"]["gold"] == 25),
                        ("Potion of Healing", lambda s, o: s["items"]["elf"] == ["Potion of Healing"]),
                        ("Hazard! (pit)", lambda s, o: s["heroes"]["elf"]["body"] == 5 and s["active"] != "elf"),
                        ("Wandering Monster", lambda s, o: s["monsters"][o["monster"]]["t"] == "orc" and s["pending"])]:
        rig(faces=("skull",))
        s = search_state("elf", 2, 16)                  # room O has no quest note
        s["active"] = "elf"
        d = {"quest": 1, "remaining": {card: 1}, "drawn": []}
        prev = dice._rng
        dice.set_rng(type("One", (), {"choice": lambda self, seq: seq[0], "randint": lambda self, a, b: 1})())
        try:
            out, patch = resolve_request(s, QUEST, d, None, None, 9, 0, FX)
        finally:
            dice.set_rng(prev)
        assert out["card"] == card and patch["drawn"][-1]["card"] == card, card
        assert check(s, out), card


def test_secret_doors_and_traps_none_in_quest_1():
    s = search_state("dwarf", 2, 16, "secret")
    out, _ = resolve_request(s, QUEST, None, None, None, 9, 0, FX)
    assert out["found"] == [] and "no secret doors" in s["note"]["text"]


def test_board_intents_for_spells_and_items(rig):
    rig(reds=(1,))
    s = turn_of("wizard", orc("or9", 4, 17))
    apply_action(s, QUEST, "cast_spell", {"spell": "Tempest", "target": "or9"}, FX)
    assert s["monsters"]["or9"]["skipRound"] == 1
    s = turn_of("elf")
    s["items"] = {"elf": ["Potion of Defense"]}
    apply_action(s, QUEST, "give_item", {"item": "Potion of Defense", "to": "dwarf"}, FX)
    assert s["items"]["dwarf"] == ["Potion of Defense"]
    s["items"]["elf"] = ["Potion of Battle"]
    with pytest.raises(Illegal, match="right after your attack roll"):
        apply_action(s, QUEST, "use_item", {"item": "Potion of Battle"}, FX)


def test_full_deck_still_works_with_draw():
    d = deckmod.new_deck(1)
    card, patch = deckmod.draw(d, "elf", 1)
    assert patch["drawn"][0]["card"] == card


# ----- M7: ranged and thrown weapons, weapon choice per attack (Dave's rulings, 24 Nov 2026) -----

def ranged_state(hero: str, hx: int, hy: int, *monsters, weapons=None) -> dict:
    s = turn_of(hero, *monsters)
    s["heroes"][hero].update(x=hx, y=hy)
    if weapons is not None:
        s["heroes"][hero]["weapons"] = weapons
    return s


def test_throwing_the_wizards_only_dagger_leaves_him_bare_handed(rig):
    rig(faces=("skull",))
    s = ranged_state("wizard", 2, 15, orc("or9", 4, 17))
    combat.attack(s, "wizard", "or9", FX, "Dagger", QUEST)
    ev = s["fx"]["ev"][0]
    assert len(ev["atk"]) == 1 and ev["a"]["ranged"] is True and "or9" in s["dead"]
    assert s["heroes"]["wizard"]["weapon"] is None and s["heroes"]["wizard"]["weapons"] == []
    assert s["heroes"]["wizard"]["attack"] == 1 and s["lostItems"]["wizard"] == ["Dagger"]


def test_crossbow_shoots_what_it_sees_but_not_the_eight_squares_around(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Broadsword", "Crossbow"])
    combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    assert len(s["fx"]["ev"][0]["atk"]) == 3 and s["heroes"]["barbarian"]["weapon"] == "Crossbow"
    for mx, my in ((2, 16), (2, 17)):                     # diagonal and side: both too close
        s = ranged_state("barbarian", 1, 17, orc("or9", mx, my), weapons=["Crossbow"])
        with pytest.raises(Illegal, match="Too close"):
            combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=["Crossbow"])
    s["heroes"]["barbarian"]["weapon"] = "Crossbow"
    with pytest.raises(Illegal, match="fight with 1 die"):
        combat.attack(s, "barbarian", "or9", FX, None, QUEST)
    combat.attack(s, "barbarian", "or9", FX, "fists", QUEST)                     # bare hands: 1 die
    assert len(s["fx"]["ev"][0]["atk"]) == 1


def test_switching_weapons_mid_quest_and_reach_checks(rig):
    rig(faces=("white",))
    s = ranged_state("barbarian", 1, 17, orc("or9", 2, 17), weapons=["Broadsword", "Crossbow"])
    s["heroes"]["barbarian"].update(weapon="Crossbow", attack=3)
    combat.attack(s, "barbarian", "or9", FX, "Broadsword", QUEST)                  # pick the sword back up
    assert s["heroes"]["barbarian"]["weapon"] == "Broadsword" and len(s["fx"]["ev"][0]["atk"]) == 3
    s = ranged_state("barbarian", 1, 17, orc("or9", 4, 17), weapons=["Broadsword"])
    with pytest.raises(Illegal, match="cannot reach"):
        combat.attack(s, "barbarian", "or9", FX, "Broadsword", QUEST)
    with pytest.raises(Illegal, match="does not carry"):
        combat.attack(s, "barbarian", "or9", FX, "Crossbow", QUEST)
    s = ranged_state("wizard", 3, 18, orc("or9", 3, 15))                          # behind the closed door H:3:18
    with pytest.raises(Illegal, match="cannot see"):
        combat.attack(s, "wizard", "or9", FX, "Dagger", QUEST)


def test_thrown_weapon_stays_lost_in_the_campaign():
    from hqgm.rules import campaign as camp
    c = camp.new_campaign(QUEST)
    s = new_game(QUEST)
    camp.apply_to_state(s, QUEST, c)
    s["heroes"]["wizard"].update(weapon=None, weapons=[], attack=1)
    s["lostItems"] = {"wizard": ["Dagger"]}
    camp.end_quest(c, s, QUEST, "won")
    assert c["heroes"]["wizard"]["weapons"] == [] and c["heroes"]["wizard"]["weapon"] is None
