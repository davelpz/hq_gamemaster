"""Hero spells (Spell cards), each checked against its card text with fixed dice."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, turn_of

from hqgm.rules import Illegal, combat, effects
from hqgm.rules.intents import roll_move, step
from hqgm.rules.spells import cast_hero_spell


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


def test_the_cast_comes_before_its_result_in_the_log(rig):
    """Dave, 3 Dec 2026: a Ball of Flame's resist roll was logged above "The Wizard casts Ball of Flame", so the
    cast looked as if nothing came of it."""
    rig(reds=(6, 5))                                    # two saves: no damage
    s = turn_of("wizard", orc("or9", 4, 17, body=3, maxBody=3))
    before = len(s["log"])
    cast_hero_spell(s, QUEST, "wizard", "Ball of Flame", "or9", FX)
    lines = [e["m"] for e in s["log"][before:]]
    assert lines[0].startswith("The Wizard casts Ball of Flame") and "takes no damage" in lines[1], lines
    s = turn_of("wizard", orc("or9", 4, 17))
    s["log"] = []                                       # an empty log: the cast is still first
    rig(reds=(3,))
    cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)
    assert s["log"][0]["m"].startswith("The Wizard casts Fire of Wrath") and "destroyed" in s["log"][1]["m"]


def test_genie_attack_and_door(rig):
    rig(faces=("skull",))                               # 5 skulls; the orc defends with 2 skulls, no black shields
    s = turn_of("wizard", orc("or9", 4, 17))
    out = cast_hero_spell(s, QUEST, "wizard", "Genie", "or9", FX)
    assert out["damage"] == 5 and "or9" in s["dead"]
    # The board: he comes, then the attack is his and not the Wizard's (issue #146).
    comes, attack = s["fx"]["ev"]
    assert (comes["type"], comes["fx"], comes["at"], comes["a"]["id"]) == ("spell", "genie", [4, 17], "wizard")
    assert "d" not in comes and attack["type"] == "attack" and attack["a"]["genie"] and attack["kill"]
    s = turn_of("wizard")
    cast_hero_spell(s, QUEST, "wizard", "Genie", None, FX, door="H:3:18")
    assert s["doors"]["H:3:18"] == "open"
    (comes,) = s["fx"]["ev"]
    assert comes["door"] == "H:3:18" and "at" not in comes and comes["line"] in [e["m"] for e in s["log"]]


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


def test_the_spells_that_last_send_an_fx_event_too(rig):
    """Issue #146: Tempest, Sleep, Rock Skin and Courage are drawn on the board, so each sends the "spell" event. Sleep
    can be shaken off at once: the event has the roll and whether it held."""
    for who, spell, fx, target in (("wizard", "Tempest", "tempest", "or9"), ("elf", "Rock Skin", "rockSkin", "dwarf"),
                                   ("wizard", "Courage", "courage", "wizard")):
        s = turn_of(who, orc("or9", 4, 17))
        s["dice"] = {"label": "an older roll", "red": [1]}
        cast_hero_spell(s, QUEST, who, spell, target, FX)
        (ev,) = s["fx"]["ev"]
        assert (ev["type"], ev["fx"], ev["d"]["id"]) == ("spell", fx, target) and "took" not in ev and "dmg" not in ev
        assert ev["line"] in [e["m"] for e in s["log"]] and "fx" not in s["dice"]
    for roll, held in ((3, True), (6, False)):
        rig(reds=(roll,) * 6)
        s = turn_of("wizard", orc("or9", 4, 17, mind=2))
        cast_hero_spell(s, QUEST, "wizard", "Sleep", "or9", FX)
        (ev,) = s["fx"]["ev"]
        assert ev["fx"] == "sleep" and ev["took"] is held and ev["resist"] == [roll] * 2
        assert s["dice"] == {"label": "Orc resists", "red": [roll] * 2, "fx": True}        # thrown after the mist
        assert effects.has(s["monsters"]["or9"], "sleep") is held


def test_a_spell_with_an_animation_sends_an_fx_event(rig):
    """Issue #135 step 4 (Dave, 14 Dec 2026: the card hid the monster falling): a fire or healing spell sends
    the board a "spell" fx event, played after the card closes. It names the caster and the target as they stood
    (a slain target is gone from the state), the result, and the resist roll, which the board throws itself."""
    rig(reds=(3,))
    s = turn_of("wizard", orc("or9", 4, 17))
    w = s["heroes"]["wizard"]
    cast_hero_spell(s, QUEST, "wizard", "Fire of Wrath", "or9", FX)
    assert "or9" not in s["monsters"]
    (ev,) = s["fx"]["ev"]
    assert ev["type"] == "spell" and ev["fx"] == "fireWrath" and ev["spell"] == "Fire of Wrath"
    assert (ev["a"]["k"], ev["a"]["id"], ev["a"]["x"], ev["a"]["y"]) == ("h", "wizard", w["x"], w["y"])
    assert (ev["d"]["k"], ev["d"]["id"], ev["d"]["t"], ev["d"]["x"], ev["d"]["y"]) == ("m", "or9", "orc", 4, 17)
    assert ev["dmg"] == 1 and ev["kill"] and ev["left"] == 0 and ev["resist"] == [3]
    assert ev["line"] in [e["m"] for e in s["log"]]        # the board hides the log after it until the fire lands
    assert s["dice"]["fx"] is True                       # the animation throws the resist dice, not the tray
    assert "body" not in ev["d"] and "alive" not in ev["d"]
    rig(reds=(6, 5))
    s = turn_of("wizard", orc("or9", 4, 17, body=3, maxBody=3))
    cast_hero_spell(s, QUEST, "wizard", "Ball of Flame", "or9", FX)
    (ev,) = s["fx"]["ev"]
    assert ev["fx"] == "fireball" and ev["dmg"] == 0 and not ev["kill"] and ev["left"] == 3
    s = turn_of("wizard", orc("or9", 4, 17))
    cast_hero_spell(s, QUEST, "wizard", "Swift Wind", "barbarian", FX)
    (ev,) = s["fx"]["ev"]
    assert ev["fx"] == "swiftWind" and ev["d"]["id"] == "barbarian" and not ev["fell"]
