"""Dread spells cast by Zargon's monsters, and casting during Zargon's turn."""

from __future__ import annotations

import pytest
from rigs import FX, QUEST, orc, turn_of, zturn

from hqgm.actions import apply_action
from hqgm.rules import Illegal, effects
from hqgm.rules import zargon as rz
from hqgm.rules.reveal import add_monster
from hqgm.rules.spells import cast_dread_spell, cast_hero_spell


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


def test_a_dread_cast_comes_before_its_result_in_the_log(rig):
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17))
    before = len(s["log"])
    cast_dread_spell(s, QUEST, "or9", "Fear", "wizard", FX)
    lines = [e["m"] for e in s["log"][before:]]
    assert "casts Fear" in lines[0] and "Fear grips the Wizard" in lines[1], lines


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
    assert any(e["m"].endswith("appear around the Orc.") for e in s["log"])


def test_lightning_bolt_runs_until_a_wall(rig):
    s = zturn(orc("or9", 4, 14))
    out = cast_dread_spell(s, QUEST, "or9", "Lightning Bolt", None, FX, direction="W")
    assert out["path"] == [[3, 14], [2, 14], [1, 14]]
    assert s["heroes"]["dwarf"]["body"] == 5 and s["heroes"]["barbarian"]["body"] == 6


def test_a_spell_at_everybody_sends_one_event_with_every_victim(rig):
    """Issue #146: Firestorm and Lightning Bolt have no single target, so their event lists who was struck, as they
    stood, with what became of each."""
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17), orc("or8", 4, 16))
    s["heroes"]["wizard"]["body"] = 2
    cast_dread_spell(s, QUEST, "or9", "Firestorm", None, FX)
    (ev,) = s["fx"]["ev"]
    assert (ev["type"], ev["fx"], ev["a"]["id"]) == ("spell", "firestorm", "or9") and "d" not in ev and "path" not in ev
    hits = {h["d"]["id"]: h for h in ev["hits"]}
    assert set(hits) == {"barbarian", "dwarf", "elf", "wizard", "or8"} and all(h["resist"] == [1, 1] for h in hits.values())
    assert hits["or8"]["kill"] and (hits["or8"]["d"]["x"], hits["or8"]["d"]["y"]) == (4, 16)      # gone from the state
    assert hits["wizard"]["fell"] and hits["wizard"]["left"] == 0
    assert not hits["barbarian"]["fell"] and hits["barbarian"]["dmg"] == 3 and "body" not in hits["barbarian"]["d"]
    assert ev["line"] in [e["m"] for e in s["log"]]
    # Inside zargon_turn it joins the turn's events, in order.
    s = zturn(orc("or9", 4, 17))
    rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 15], "cast": {"spell": "Firestorm"}}], "", FX)
    assert [e["type"] for e in s["fx"]["ev"]] == ["move", "spell"]


def test_a_bolts_path_is_sent_only_as_far_as_the_heroes_have_explored(rig):
    """Issue #146: where a bolt stops shows where a wall is, so the board gets the explored part of its path only. Claude,
    who has the map, gets all of it."""
    s = zturn(orc("or9", 4, 14))
    cast_dread_spell(s, QUEST, "or9", "Lightning Bolt", None, FX, direction="W")
    (ev,) = s["fx"]["ev"]
    assert ev["fx"] == "lightning" and ev["path"] == [[3, 14], [2, 14], [1, 14]]
    assert [h["dmg"] for h in ev["hits"]] == [2, 2] and "resist" not in ev["hits"][0]
    s = zturn(orc("or9", 3, 16))
    s["doors"]["H:3:18"] = "open"                                 # the bolt leaves the room; nobody has looked out yet
    out = cast_dread_spell(s, QUEST, "or9", "Lightning Bolt", None, FX, direction="S")
    assert out["path"][:2] == [[3, 17], [3, 18]]
    assert s["fx"]["ev"][0]["path"] == [[3, 17]]


def test_a_summoning_tells_the_board_who_came_and_where(rig):
    """Issue #146: the board keeps the new monsters out of sight until their smoke rises, so the event names them."""
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17))
    out = cast_dread_spell(s, QUEST, "or9", "Summon Undead", None, FX)
    (ev,) = s["fx"]["ev"]
    assert (ev["type"], ev["fx"], ev["a"]["id"], ev["roll"]) == ("spell", "summonUndead", "or9", [1]) and "d" not in ev
    assert [d["id"] for d in ev["placed"]] == out["placed"] and len(out["placed"]) == 4
    assert all((s["monsters"][d["id"]]["x"], s["monsters"][d["id"]]["y"]) == (d["x"], d["y"]) for d in ev["placed"])
    assert s["dice"]["fx"] is True and ev["line"] in [e["m"] for e in s["log"]]


@pytest.mark.parametrize("room_open", [False, True])
def test_the_escape_event_never_says_where_the_caster_went(rig, room_open):
    """Issue #146: an fx event goes to every browser, and where Escape leads is Zargon's secret."""
    quest = dict(QUEST, escapeTo=[12, 9])
    s = zturn(orc("or9", 4, 17))
    if room_open:
        s.setdefault("rooms", {})["K"] = True
    out = cast_dread_spell(s, quest, "or9", "Escape", None, FX)
    assert out["to"] == [12, 9]                                              # Claude is told
    (ev,) = s["fx"]["ev"]
    assert set(ev) == {"type", "spell", "fx", "line", "a"} and ev["fx"] == "escape"
    assert (ev["a"]["x"], ev["a"]["y"]) == (4, 17)
    if not room_open:
        assert "or9" not in s["monsters"] and "escapeTo" not in str(s) and "[12, 9]" not in str(s["fx"])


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
    assert s["lostItems"]["dwarf"] == ["Shortsword"] and "Shortsword" not in s["heroes"]["dwarf"]["weapons"]
    s = zturn(orc("or9", 3, 15))
    s["heroes"]["dwarf"]["weapons"] = ["Shortsword", "Shortsword"]
    cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    assert s["heroes"]["dwarf"]["weapons"] == ["Shortsword"]                 # only the one in hand rusts
    s = zturn(orc("or9", 3, 15))
    s["heroes"]["dwarf"].update(armor="Helmet", defend=3, weapon="Spirit Blade")
    out = cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    dwarf = s["heroes"]["dwarf"]
    assert out["destroyed"] == "Helmet" and dwarf["defend"] == 2 and dwarf["weapon"] == "Spirit Blade"


def test_rust_finds_a_helmet_worn_with_other_armor():
    """Before 10 Dec 2026 Rust looked for armor == "Helmet", so a hero in "Helmet, Shield, Chain Mail" wore none.
    The helmet also leaves armorPieces, or the quest's end would bring it home (hqgm.rules.equipment)."""
    s = zturn(orc("or9", 3, 15))
    s["heroes"]["dwarf"].update(armor="Helmet, Shield, Chain Mail", armorPieces=["Helmet", "Shield", "Chain Mail"],
                                defend=5, weapon="Spirit Blade")
    out = cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    dwarf = s["heroes"]["dwarf"]
    assert out["destroyed"] == "Helmet" and dwarf["defend"] == 4
    assert dwarf["armorPieces"] == ["Shield", "Chain Mail"] and dwarf["armor"] == "Shield, Chain Mail"
    s = zturn(orc("or9", 3, 15))                                            # a carried helmet adds no Defend die
    s["heroes"]["dwarf"].update(armor=None, armorPieces=[], defend=2, weapon="Spirit Blade")
    s.setdefault("items", {})["dwarf"] = ["Helmet"]
    cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    assert s["items"]["dwarf"] == [] and s["heroes"]["dwarf"]["defend"] == 2


def test_escape_hides_the_caster_at_the_quests_escape_square():
    quest = dict(QUEST, escapeTo=[12, 18])
    s = zturn(orc("or9", 4, 17))
    out = cast_dread_spell(s, quest, "or9", "Escape", None, FX)
    assert "or9" not in s["monsters"] and "or9" not in s["seenM"]
    hidden = next(m for m in out["questMonsters"] if m["id"] == "or9")
    assert (hidden["x"], hidden["y"]) == (12, 18)


def balur_like(x: int, y: int) -> dict:
    return orc("balur", x, y, name="Balur", body=1, maxBody=3, immune=["Fire"], spells={"Escape": 1, "Fear": 1})


def test_escape_keeps_the_casters_spells_immunities_and_wounds():
    """Balur (Quest 8) comes back from Escape still immune to Fire, knowing only his own spells, and still wounded."""
    quest = dict(QUEST, escapeTo=[12, 9])
    s = zturn(balur_like(4, 17))
    out = cast_dread_spell(s, quest, "balur", "Escape", None, FX)
    assert "balur" not in s["monsters"]                       # the middle room is not revealed yet: hidden
    hidden = next(m for m in out["questMonsters"] if m["id"] == "balur")
    assert hidden["immune"] == ["Fire"] and hidden["spells"] == {"Escape": 1, "Fear": 1} and hidden["name"] == "Balur"
    add_monster(s, hidden)                                    # the heroes open the door and see him
    back = s["monsters"]["balur"]
    assert (back["body"], back["maxBody"], back["immune"]) == (1, 3, ["Fire"])
    s["round"] += 1
    with pytest.raises(Illegal, match="does not know Sleep"):
        cast_dread_spell(s, quest, "balur", "Sleep", "wizard", FX)


def test_escape_into_a_room_already_revealed_appears_there_at_once():
    """A room is revealed only once, so a caster hidden in an open room would never be found again."""
    quest = dict(QUEST, escapeTo=[12, 9])
    s = zturn(balur_like(4, 17))
    s.setdefault("rooms", {})["K"] = True
    out = cast_dread_spell(s, quest, "balur", "Escape", None, FX)
    b = s["monsters"]["balur"]
    assert (b["x"], b["y"]) == (12, 9) and out["to"] == [12, 9] and "balur" in s["seenM"]
    assert next(m for m in out["questMonsters"] if m["id"] == "balur")["x"] == 12
    s = zturn(balur_like(4, 17))                              # a hero stands on the escape square: the next square
    s.setdefault("rooms", {})["K"] = True
    s["heroes"]["elf"].update(x=12, y=9)
    out = cast_dread_spell(s, quest, "balur", "Escape", None, FX)
    b = s["monsters"]["balur"]
    assert (b["x"], b["y"]) != (12, 9) and abs(b["x"] - 12) + abs(b["y"] - 9) == 1


def test_zargon_turn_move_then_cast():
    s = zturn(orc("or9", 4, 17))
    out = rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 16], "cast": {"spell": "Fear", "target": "wizard"}}], "", FX)
    assert out["results"][0]["cast"]["spell"] == "Fear" and effects.has(s["heroes"]["wizard"], "fear")
    with pytest.raises(Illegal, match="not both"):
        rz.zargon_turn(zturn(orc("or9", 4, 17)), QUEST,
                       [{"monster": "or9", "attack": "wizard", "cast": {"spell": "Fear", "target": "wizard"}}], "", FX)


def test_dread_sleep_and_tempest_send_an_fx_event(rig):
    """Issue #146: the event of a Dread Sleep says whether the hero shook it off at once."""
    for roll, held in ((3, True), (6, False)):
        rig(reds=(roll,) * 6)
        s = zturn(orc("or9", 4, 17))
        cast_dread_spell(s, QUEST, "or9", "Sleep", "wizard", FX)
        (ev,) = s["fx"]["ev"]
        assert ev["fx"] == "sleep" and ev["a"]["k"] == "m" and ev["took"] is held
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Tempest", "wizard", FX)
    assert s["fx"]["ev"][0]["fx"] == "tempest" and "took" not in s["fx"]["ev"][0]


def test_a_dread_ball_of_flame_sends_an_fx_event(rig):
    """Issue #135 step 4: a monster's Ball of Flame sends the board the same "spell" event as a hero's, with
    the hero's fall; inside zargon_turn the event joins the turn's events, after the caster's move."""
    rig(reds=(1, 1))
    s = zturn(orc("or9", 4, 17))
    w = s["heroes"]["wizard"]
    w["body"] = 2
    cast_dread_spell(s, QUEST, "or9", "Ball of Flame", "wizard", FX)
    (ev,) = s["fx"]["ev"]
    assert ev["type"] == "spell" and ev["fx"] == "fireball" and ev["a"]["k"] == "m" and ev["d"]["k"] == "h"
    assert ev["dmg"] == 2 and ev["fell"] and ev["left"] == 0
    rig(reds=(1, 1))
    s = zturn(orc("or9", 4, 17))
    rz.zargon_turn(s, QUEST, [{"monster": "or9", "to": [3, 15], "cast": {"spell": "Ball of Flame", "target": "wizard"}}], "", FX)
    kinds = [e["type"] for e in s["fx"]["ev"]]
    assert kinds == ["move", "spell"], kinds
    assert s["fx"]["ev"][1]["line"] in [e["m"] for e in s["log"]]
    assert "fxEvent" not in str(s.get("log"))


def test_the_spells_that_grip_a_hero_send_an_fx_event(rig):
    """Issue #146 step 5: Fear, Command, Dreadlights and Creeping Grasp say whether they took; Channel Dread sends its
    die and Rust the item it ate, which the board shows flaking off."""
    for spell, fx, roll, took in (("Fear", "fear", 1, None), ("Command", "command", 1, True), ("Command", "command", 6, False),
                                  ("Dreadlights", "dreadlights", 6, False)):
        rig(reds=(roll,) * 6)
        s = zturn(orc("or9", 4, 17))
        cast_dread_spell(s, QUEST, "or9", spell, "wizard", FX)
        (ev,) = s["fx"]["ev"]
        assert (ev["fx"], ev["a"]["id"], ev["d"]["id"], ev.get("took")) == (fx, "or9", "wizard", took), spell
    for face, took in (("skull", True), ("shield", False)):
        rig(faces=(face,))
        s = zturn(orc("or9", 4, 17))
        cast_dread_spell(s, QUEST, "or9", "Creeping Grasp", "wizard", FX)
        (ev,) = s["fx"]["ev"]
        assert (ev["fx"], ev["took"], ev.get("dmg")) == ("grasp", took, 1 if took else 0) and "roll" not in ev
    rig(reds=(5,))
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Channel Dread", "wizard", FX)
    (ev,) = s["fx"]["ev"]
    assert (ev["fx"], ev["roll"], ev["dmg"]) == ("channel", [5], 1) and s["dice"]["fx"] is True
    s = zturn(orc("or9", 3, 15))
    cast_dread_spell(s, QUEST, "or9", "Rust", "dwarf", FX)
    (ev,) = s["fx"]["ev"]
    assert (ev["fx"], ev["d"]["id"], ev["item"]) == ("rust", "dwarf", "Shortsword")


def test_cloud_of_dread_sends_its_room_and_who_it_held(rig):
    """Issue #146 step 5: the fog fills the caster's room, so the event carries its squares; each hero caught says
    whether they threw it off at once."""
    rig(reds=(6, 1, 1, 1, 1, 1) * 4)
    s = zturn(orc("or9", 4, 17))
    out = cast_dread_spell(s, QUEST, "or9", "Cloud of Dread", None, FX)
    (ev,) = s["fx"]["ev"]
    assert ev["fx"] == "cloudOfDread" and "d" not in ev and [4, 17] in ev["area"] and [1, 14] in ev["area"]
    assert ev["area"] == out["area"] and all(h["dmg"] == 0 and h["d"]["k"] == "h" for h in ev["hits"])
    assert {h["d"]["id"]: h["took"] for h in ev["hits"]} == {v["hero"]: not v["brokenAtOnce"] for v in out["victims"]}
    assert len(ev["hits"]) == 4


def test_spells_from_sets_the_campaign_does_not_play_are_refused(rig):
    """Issue #155: Dreadlights (2023), Creeping Grasp and Channel Dread (2024) belong to no set yet, so a base-game
    campaign refuses them, by cast_spell and in a turn, and says which spells are in play. A 2021 spell is cast as
    before. A hero spell is checked the same way."""
    base = ["base"]
    for spell in ("Dreadlights", "Creeping Grasp", "Channel Dread"):
        s = zturn(orc("or9", 4, 17))
        with pytest.raises(Illegal, match=f"{spell} .a 20\\d\\d card. is not in the game sets") as e:
            cast_dread_spell(s, QUEST, "or9", spell, "wizard", FX, set_ids=base)
        assert "Fear" in str(e.value) and "Dreadlights" not in str(e.value).split("in play:")[1]
        assert s["monsters"]["or9"].get("castRound") is None      # nothing happened
    s = zturn(orc("or9", 4, 17))
    with pytest.raises(Illegal, match="not in the game sets"):
        rz.zargon_turn(s, QUEST, [{"monster": "or9", "cast": {"spell": "Dreadlights", "target": "wizard"}}], "", FX,
                       set_ids=base)
    rig(reds=(1,))
    s = zturn(orc("or9", 4, 17))
    cast_dread_spell(s, QUEST, "or9", "Fear", "wizard", FX, set_ids=base)
    assert effects.has(s["heroes"]["wizard"], "fear")
    # A quest monster's own spell list is no way round it.
    s = zturn(dict(orc("or9", 4, 17), spells={"Dreadlights": 1}))
    with pytest.raises(Illegal, match="not in the game sets"):
        cast_dread_spell(s, QUEST, "or9", "Dreadlights", "wizard", FX, set_ids=base)
    # The hero side: no 2021 hero knows a spell from another set today, so play a campaign without the base set.
    s = turn_of("wizard", orc("or9", 4, 17))
    with pytest.raises(Illegal, match="Courage .a 2021 card. is not in the game sets"):
        cast_hero_spell(s, QUEST, "wizard", "Courage", "barbarian", FX, set_ids=["another"])
    cast_hero_spell(s, QUEST, "wizard", "Courage", "barbarian", FX, set_ids=base)
