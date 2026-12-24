"""The campaign: what the heroes carry from one quest to the next, and the armory between quests (M7).

Rulebook (2021), "What happens between quests?" (p.22) and "A Trip to the Armory" (p.13):
* starting Body and Mind come back and all spells return once a quest is over;
* heroes keep the treasure they found (gold, potions, artifacts) and take it into the next quest;
* between quests they may buy any number of weapons and armor from the armory with their gold; the
  items are always in stock;
* a hero may own several weapons but attacks with one at a time;
* a dead hero is out for the rest of the quest and may be renamed and played as a new character next quest.
  Their armor, weapons and treasure can be picked up by another hero in the same room; otherwise the
  monsters claim them and they leave the game (an artifact the monsters steal turns up as treasure early in
  the next quest);
* a quest's final reward is split among the heroes.

The quest's rewards are data (issue #39), paid by :func:`end_quest` to the heroes still alive:
    "reward": {"gold": 180, "split": true, "when": {"killed": ["ulag"]}, "condition": "Ulag is destroyed"}
or a list of them. ``gold`` goes to each surviving hero, or with ``split`` is divided evenly among them
(rounded down); ``title`` gives each of them a title instead (Quest 14: "Champion"). ``when`` says when it is
earned: "won" (the default: the quest's goal done, as end_quest's outcome says; Quests 2, 4, 7, 12) or
{"killed": [monster ids]} (all of them destroyed, whatever the outcome; Quests 3, 8). ``condition`` is the
Quest Book's wording, for Claude. ``"bounty": {"goblin": 10, "orc": 20}`` (Quest 11) pays the hero who
destroyed each monster of those types (game/state ``killedBy`` and ``killedType``), if they survive. A
monster Zargon removes by hand has no killer and earns no bounty.

The ``campaign`` document:
    {"party": [hero ids in turn order],
     "heroes": {id: {"name", "gold", "items": [...], "weapons": [...], "weapon": <in use>, "armor": [...]}},
     "completed": [quest ids], "lostArtifacts": [...], "history": [{quest, outcome, round}]}
``party`` is who plays, in turn order (a new campaign takes :func:`hqgm.roster.default_party`; a campaign
saved before it had one plays its ``heroes`` in their stored order). ``weapons`` are the weapons a hero
owns, ``weapon`` the one in use, ``armor`` the armor pieces worn (one per slot: armor, helmet, shield,
bracers). Everything else they carry is in ``items`` (potions, tool kit,
artifacts such as the Talisman of Lore, which work while carried).

:func:`hero_stats` turns that into the numbers the game uses: attack = the weapon's dice (1 without a weapon,
Dave's Rust ruling), defend = the character card's dice plus armor bonuses (no shield with a Battle Axe or a
Staff), Body and Mind plus artifact bonuses, plate mail limits movement to 1 red die, and long weapons
attack diagonally.

Heroes carry every weapon they own into a quest (game/state heroes[id].weapons) and pick one per attack
(hqgm.rules.combat: crossbow shots, thrown daggers and handaxes, bare hands). Not modelled yet (Claude rules
on them): the special powers of Phantom Blade and Fortune's Longsword. Orc's Bane's second attack against an orc
(cards.json ``twiceVs``) and the Spirit Blade's fourth die against undead (``attackVs``) are in hqgm.rules.combat.
"""

from __future__ import annotations

import copy
from typing import Any

from .. import cards, roster, sets
from . import CAMPAIGN_SCHEMA, Illegal, equipment
from .combat import usable_weapon
from .ending import survivors
from .figures import The, label, the
from .schema import Campaign, CampaignHero, GameState, Hero, Quest

ARMOR_SLOTS = equipment.ARMOR_SLOTS


def _card(name: str) -> dict[str, Any]:
    c = cards.find(name, "armory") or cards.find(name, "artifacts")
    if not c:
        raise Illegal(f"No armory or artifact card named {name!r}.")
    return c


def quest_rewards(state: GameState, quest: Quest, outcome: str) -> dict[str, Any]:
    """What the quest file's ``reward`` and ``bounty`` (see the module docstring) pay at its end: ``gold``
    {hero: coins}, ``titles`` {hero: [titles]} and ``lines`` (what to tell the players), for the heroes still
    alive. Pure: :func:`end_quest` applies it."""
    alive = survivors(state)                  # on the board, or escaped by the stairs (hqgm.rules.ending)
    gold: dict[str, int] = {}
    titles: dict[str, list[str]] = {}
    lines: list[str] = []
    raw = quest.get("reward") or []
    dead = set(state.get("dead") or [])
    for r in raw if isinstance(raw, list) else [raw]:
        when = r.get("when", "won")
        met = outcome == "won" if isinstance(when, str) else all(m in dead for m in when.get("killed", []))
        why = f" ({r['condition']})" if r.get("condition") else ""
        if not met or not alive:
            if r.get("gold") or r.get("title"):
                lines.append(f"No reward{why}: not earned.")
            continue
        if r.get("gold"):
            each = int(r["gold"]) // len(alive) if r.get("split") else int(r["gold"])
            for h in alive:
                gold[h] = gold.get(h, 0) + each
            lines.append(f"Reward{why}: {each} gold to each hero" + (f" ({r['gold']} shared)" if r.get("split") else "") + ".")
        if r.get("title"):
            for h in alive:
                titles.setdefault(h, []).append(str(r["title"]))
            lines.append(f"Every surviving hero is named {r['title']}{why}.")
    bounty = quest.get("bounty") or {}
    if bounty:
        types = {m["id"]: m["t"] for m in quest.get("monsters", [])}       # saves from before killedType
        kinds = state.get("killedType") or {}
        earned: dict[str, int] = {}
        for mid, hid in (state.get("killedBy") or {}).items():
            pay = int(bounty.get(kinds.get(mid) or types.get(mid, ""), 0))
            if pay and hid in alive:
                earned[hid] = earned.get(hid, 0) + pay
        for hid, n in earned.items():
            gold[hid] = gold.get(hid, 0) + n
            lines.append(f"Bounty: {the(hid, state)} earns {n} gold for the monsters they destroyed.")
    return {"gold": gold, "titles": titles, "lines": lines}


def fresh_hero(hid: str) -> CampaignHero:
    """A hero as they start their first quest (or a new character after a death): the starting weapon on
    their character card (data/heroes.json)."""
    w = roster.hero(hid).get("weapon")
    return {"name": None, "gold": 0, "items": [], "weapons": [w] if w else [], "weapon": w, "armor": []}


def new_campaign(quest_book: str = sets.BASE, hero_sets: list[str] | None = None,
                 party: list[str] | None = None, names: dict[str, str] | None = None) -> Campaign:
    """A campaign at its start: which quest book is played, which sets the party may come from (issue #66),
    and the party in turn order (default: the first heroes of those sets), each with their starting kit and
    the name the players gave them, if any (``names``, hero id -> name; issue #98, checked by
    :func:`names_refusal`)."""
    hero_sets = list(hero_sets or [sets.BASE if sets.is_custom(quest_book) else quest_book])
    party_ = list(party or roster.default_party(hero_sets))
    heroes = {h: fresh_hero(h) for h in party_}
    for h, name in (names or {}).items():
        if h in heroes:
            heroes[h]["name"] = clean_name(name)
    return {"questBook": quest_book, "heroSets": hero_sets, "party": party_,
            "heroes": heroes, "completed": [], "lostArtifacts": [],
            "history": [], "schemaVersion": CAMPAIGN_SCHEMA}


# ----- hero names (issue #98) -----
# A hero may have a name the players gave them, chosen on the New campaign screen and changed in the armory
# between quests. It lives on the campaign's hero (campaign.heroes[hid].name) and is copied into game/state at
# the start of each quest (apply_to_state); figures.label() shows it in every message. A new character after a
# death starts without one (fresh_hero), as they are someone new.

NAME_MAX = 20


def clean_name(name: Any) -> str | None:
    """A name as stored: trimmed, inner spaces squeezed; None for no name."""
    if not isinstance(name, str):
        return None
    name = " ".join(name.split())
    return name or None


def name_refusal(hid: str, name: Any, others: dict[str, str | None]) -> str | None:
    """Why ``name`` cannot be ``hid``'s name (None: it can, or it is empty, which clears it). ``others``: the
    other heroes' names in the party. Up to 20 letters, digits, spaces, apostrophes, hyphens and dots; not a
    hero type ("Elf"), so a message never reads as if it were about another hero; not another hero's name."""
    if name is not None and not isinstance(name, str):
        return "A hero's name must be text."
    name = clean_name(name)
    if name is None:
        return None
    if len(name) > NAME_MAX:
        return f"A hero's name is at most {NAME_MAX} letters long."
    if not all(ch.isalnum() or ch in " '-." for ch in name):
        return "A hero's name may use letters, digits, spaces, apostrophes, hyphens and dots."
    types = {roster.hero(h)["label"].lower(): h for h in roster.hero_ids()}
    if name.lower() in types and types[name.lower()] != hid:
        return f"{name!r} is a hero type; choose another name."
    taken = next((o for h, o in others.items() if h != hid and o and name.lower() == o.lower()), None)
    if taken:
        return f"Another hero is already called {taken}."
    return None


def names_refusal(party: list[str], names: Any) -> str | None:
    """Why a new campaign's ``names`` (hero id -> name) cannot be used, or None."""
    if names is None:
        return None
    if not isinstance(names, dict):
        return "names must map hero ids to names."
    stray = [h for h in names if h not in party]
    if stray:
        return f"{', '.join(map(str, stray))} is not in the party."
    cleaned = {h: clean_name(n) if isinstance(n, str) else None for h, n in names.items()}
    for h, n in names.items():
        why = name_refusal(h, n, cleaned)
        if why:
            return why
    return None


def rename(campaign: Campaign, hid: str, name: Any) -> str:
    """The armory's rename (between quests): give ``hid`` a new name, or none. Returns the log line."""
    ch = campaign["heroes"].get(hid)
    if ch is None:
        raise Illegal(f"{hid!r} is not in the party.")
    others = {h: c.get("name") for h, c in campaign["heroes"].items()}
    why = name_refusal(hid, name, others)
    if why:
        raise Illegal(why)
    was = label(hid, campaign)
    ch["name"] = clean_name(name)
    if ch["name"] is None:
        return f"{was} goes by {roster.hero(hid)['label']} again."
    return f"{was} is now called {ch['name']}." if was != ch["name"] else f"{was} keeps the name."


PARTY_MIN, PARTY_MAX = 1, 4      # heroes in a party, each type at most once (Dave, 9 Dec 2026)
CARD_STATS = ("body", "mind", "attack", "defend")   # what a hero's character card prints


def new_campaign_options() -> dict[str, Any]:
    """What the New campaign screen may offer (issue #68), so the board offers only what :func:`party_refusal`
    accepts: the quest books (title, quests transcribed), every set with heroes (each hero with the stats on its
    character card), the party size, and the defaults. Built from the data alone; nothing secret."""
    books = [{"id": b, "title": sets.quest_book_title(b), "quests": sets.quest_count(b)} for b in sets.quest_books()]
    hero_sets = []
    for sid in sets.ids():
        hs = sets.heroes([sid])
        if hs:
            hero_sets.append({"id": sid, "title": sets.get(sid)["title"],
                              "heroes": [{"id": h, **{k: roster.hero(h).get(k) for k in ("label", "role", *CARD_STATS)}}
                                         for h in hs]})
    return {"books": books, "heroSets": hero_sets, "party": {"min": PARTY_MIN, "max": PARTY_MAX},
            "nameMax": NAME_MAX,               # a hero's name, optional (issue #98; name_refusal checks the rest)
            "default": {"questBook": sets.BASE, "heroSets": [sets.BASE], "party": roster.default_party([sets.BASE])}}


def quest_book_status(campaign: Campaign | None, size: int, ready: list[int]) -> dict[str, Any]:
    """Where the party stands in its quest book (issue #69): each quest's status, the next quest and the lost
    ones that may be played again. ``size``: the quests in the printed book; ``ready``: those transcribed.

    Dave (19 Dec 2026): a quest must be won before the next one opens. The party's place in the book is the quest
    after the highest one won; a party that lost it (or turned back) plays it again, and nothing later opens until
    it is won. (From 9 Dec a lost quest could be skipped: a campaign that skipped one and won a later quest keeps
    its place, and may still replay the skipped one.) Statuses: "done" (won), "next", "lost" (to be played again),
    "locked", and "missing" (not transcribed yet: it cannot be played, whatever else it would be). ``next`` is None
    while the party's place is a lost quest: that one is in ``replay``."""
    c = campaign or {}
    done = set(c.get("completed") or [])
    history = list(c.get("history") or [])
    lost = {int(h["quest"]) for h in history if h.get("outcome") != "won" and h.get("quest") is not None} - done
    nxt = max(done, default=0) + 1
    lost = {n for n in lost if n <= nxt}             # a later one lost under the old rule waits its turn again
    quests = []
    for n in range(1, size + 1):
        status = "done" if n in done else "lost" if n in lost else "next" if n == nxt else "locked"
        if n not in ready and status != "done":
            status = "missing"
        quests.append({"n": n, "status": status})
    return {"quests": quests, "next": nxt if nxt in ready and nxt not in lost else None,
            "replay": sorted(n for n in lost if n in ready), "finished": nxt > size}


def quest_start_refusal(campaign: Campaign | None, phase: str | None, n: Any, size: int, ready: list[int]) -> str | None:
    """Why the board may not start quest ``n`` now (None: it may): only between quests, and only the next quest
    of the book or one the party lost (:func:`quest_book_status`). Claude's load_quest is not held to this."""
    if phase not in ("armory", "over"):
        return "A quest is in progress. It has to end (Claude ends it) before the next one starts."
    status = quest_book_status(campaign, size, ready)
    allowed = ([status["next"]] if status["next"] else []) + status["replay"]
    if not isinstance(n, int) or n not in allowed:
        what = (f"quest {', '.join(map(str, allowed))}" if allowed
                else "no quest (the book is done, or the next one is not ready yet)")
        return f"Quest {n} cannot be started now. The quest book offers {what}."
    return None


def party_refusal(quest_book: Any, hero_sets: Any, party: Any) -> str | None:
    """Why a new campaign's choices cannot be played (None: they can): a quest book that is a set with one,
    hero sets that exist, and 1 to 4 different heroes from those sets (Dave, 9 Dec 2026)."""
    if quest_book not in sets.quest_books():
        return f"questBook must be one of {', '.join(sets.quest_books())}, not {quest_book!r}."
    if not isinstance(hero_sets, list) or not hero_sets or not all(sets.is_set(s) for s in hero_sets):
        return f"heroSets must be a list of sets from {', '.join(sets.ids())}."
    if party is None:
        return None
    if not isinstance(party, list) or not PARTY_MIN <= len(party) <= PARTY_MAX or len(set(party)) != len(party):
        return f"party must be {PARTY_MIN} to {PARTY_MAX} different heroes, in turn order."
    allowed = sets.heroes(hero_sets)
    stray = [h for h in party if h not in allowed]
    if stray:
        return f"{', '.join(map(str, stray))} is not a hero of {', '.join(hero_sets)}. Heroes: {', '.join(allowed)}."
    return None


def party(campaign: Campaign | None) -> list[str]:
    """Who plays, in turn order. No campaign yet: the default party."""
    if not campaign:
        return roster.default_party()
    return list(campaign.get("party") or campaign["heroes"])


def hero_stats(hid: str, ch: CampaignHero) -> Hero:
    """Body, Mind, Attack, Defend and flags for a hero from their character card and equipment."""
    base = roster.hero(hid)
    weapon = ch.get("weapon")
    wcard = _card(weapon) if weapon else None
    attack = int(wcard.get("attack", base["attack"])) if wcard else 1
    defend = int(base["defend"])
    worn = []
    for a in ch.get("armor", []):
        c = _card(a)
        if c.get("slot") == "shield" and wcard and "Shield" in (wcard.get("notWith") or []):
            continue          # no shield with a Battle Axe or a Staff
        defend += int(c.get("defendBonus") or 0)
        worn.append(a)
    worn_art = equipment.artifact_bonus(hid, list(ch.get("items", [])))   # Wizard's Cloak, Ring, Talisman
    defend += worn_art.get("defend", 0)
    body, mind = int(base["body"]) + worn_art.get("body", 0), int(base["mind"]) + worn_art.get("mind", 0)
    out: Hero = {"attack": attack, "defend": defend, "body": body, "maxBody": body, "mind": mind, "maxMind": mind,
           "weapon": weapon, "armor": ", ".join(worn) or None,
           "armorPieces": list(ch.get("armor", []))}     # all of them, a shield not counted too (equipment.put_on)
    if "Plate Mail" in worn:
        out["moveDice"] = 1                                    # plate mail: 1 red die for movement
    if wcard and (wcard.get("diagonal") or "diagonally" in wcard.get("text", "")):
        out["diagonal"] = True     # Staff, Longsword; artifacts say it in their text (Wizard's Staff, Fortune's Longsword)
    return out


def apply_to_state(state: GameState, quest: Quest, campaign: Campaign) -> None:
    """Put the campaign heroes (stats, gold, items, names) into a fresh game/state. At the start of a quest
    that takes the heroes' equipment (Quest 6), it is then taken (hqgm.rules.equipment); in the armory it is
    all theirs again."""
    state["items"] = {}
    for hid, h in state["heroes"].items():
        ch = campaign["heroes"].get(hid) or fresh_hero(hid)
        h.pop("taken", None)
        h.pop("moveDice", None)
        h.pop("diagonal", None)
        h.update(hero_stats(hid, ch))
        # Every weapon carried; any can be used mid-quest. A weapon the hero may use that sits among their
        # items (a fallen friend's, picked up, in a save from before heirs got weapons) is carried as one too.
        loose = [it for it in ch.get("items", []) if usable_weapon(hid, it) and it not in ch.get("weapons", [])]
        h["weapons"] = list(ch.get("weapons", [])) + loose
        h["gold"] = ch.get("gold", 0)
        h["alive"] = True
        if ch.get("name"):
            h["name"] = ch["name"]
        else:
            h.pop("name", None)                  # a name cleared in the armory (issue #98)
        if ch.get("titles"):
            h["titles"] = list(ch["titles"])
        h.pop("escaped", None)
        if not h.get("weapon") and h["weapons"]:
            h.update(hero_stats(hid, {**ch, "weapon": h["weapons"][0]}))    # nothing in hand: take one up
        bag = [it for it in ch.get("items", []) if it not in loose]
        if bag:
            state["items"][hid] = bag
        h["worn"] = equipment.artifact_bonus(hid, bag)      # counted by hero_stats; equipment.wear tracks changes
    if state.get("phase") == "heroes":
        equipment.take(state, quest)


def carried_treasure(campaign: Campaign) -> dict[str, int]:
    """Treasure-deck cards the heroes carry into the next quest (they stay out of the deck)."""
    deck_names = set(cards.names("treasure"))
    out: dict[str, int] = {}
    for ch in campaign["heroes"].values():
        for it in ch.get("items", []):
            if it in deck_names:
                out[it] = out.get(it, 0) + 1
    return out


def end_quest(campaign: Campaign, state: GameState, quest: Quest, outcome: str,
              reward_each: int = 0, give: dict[str, str | None] | None = None) -> dict[str, Any]:
    """Close the quest into the campaign. Returns a summary. ``campaign`` is mutated.

    ``outcome``: "won" (goal reached and back at the stairway), "abandoned" (returned early) or "failed".
    ``reward_each``: extra gold for every surviving hero, on top of the quest file's ``reward`` and ``bounty``
    (:func:`quest_rewards`), which are paid here by themselves; normally 0.
    ``give``: for each dead hero, the living hero in their room who picks up their things; leave a dead hero
    out (or null) and the monsters claim everything (artifacts go to ``lostArtifacts``).

    In three steps (issue #128: this was one function with 41 branches): every hero's things go home
    (:func:`_bring_home`), each fallen hero's things pass to an heir or the monsters (:func:`_hand_on`), and the
    survivors are paid (:func:`_pay`).
    """
    if outcome not in ("won", "abandoned", "failed"):
        raise Illegal('outcome must be "won", "abandoned" or "failed".')
    give = give or {}
    summary: dict[str, Any] = {"quest": quest["id"], "outcome": outcome, "heroes": {}}
    order = list(state["heroes"])
    dead = [h for h in order if h not in survivors(state)]
    for hid in order:
        _bring_home(campaign, state, quest, hid)
    for hid in dead:
        summary["heroes"][hid] = _hand_on(campaign, state, hid, give.get(hid))
        campaign["heroes"][hid] = fresh_hero(hid)       # a new character next quest
    _pay(campaign, state, quest, outcome, reward_each, [h for h in order if h not in dead], summary)
    if outcome == "won" and quest["id"] not in campaign["completed"]:
        campaign["completed"].append(quest["id"])
    campaign["history"].append({"quest": quest["id"], "outcome": outcome, "round": state.get("round")})
    return summary


def _bring_home(campaign: Campaign, state: GameState, quest: Quest, hid: str) -> None:
    """Copy what hero ``hid`` ends the quest with into their campaign record: gold, items, armor and weapons,
    without what was never theirs to keep (a carried chest, a quest token) or what was lost for good."""
    sh = state["heroes"][hid]
    ch = campaign["heroes"].setdefault(hid, fresh_hero(hid))
    ch["gold"] = int(sh.get("gold") or 0)
    own = equipment.kit(state, hid)            # Quest 6: equipment never collected still goes home
    ch["items"] = list(own["items"])
    if own["armor"] is not None:
        ch["armor"] = list(own["armor"])       # armor put on mid-quest (equipment.put_on) goes home
    if sh.get("carrying") in ch["items"]:
        ch["items"].remove(sh["carrying"])     # Quest 4: the King's chests are not the heroes' to keep
    # A quest item that is only carried (no "do": Quest 12's Star of the West) is handed in, not kept.
    tokens = {n for n, spec in (quest.get("questItems") or {}).items() if "do" not in spec}
    ch["items"] = [i for i in ch["items"] if i not in tokens]
    weapons_kept = sh.get("weapons") is not None
    if weapons_kept:
        # The quest's list is the whole truth: it started as the campaign's, gained what was found or
        # handed over (Quest 3's staff, even a second one), and lost what was thrown or rusted. Copies are
        # kept: a Wizard who finds a staff owns two.
        ch["weapons"] = list(own["weapons"])
    lost = (state.get("lostItems") or {}).get(hid, [])
    for name in lost:                                     # Rust, thrown: gone for good
        if not weapons_kept and name in ch["weapons"]:    # (an old save without a quest weapons list)
            ch["weapons"].remove(name)
        if name in ch["armor"]:
            ch["armor"].remove(name)
    ch["weapon"] = own["weapon"] if own["weapon"] in ch["weapons"] else (ch["weapons"][0] if ch["weapons"] else None)


def _hand_on(campaign: Campaign, state: GameState, hid: str, heir: str | None) -> dict[str, Any]:
    """A fallen hero's things and gold go to ``heir`` (a living hero), or with no heir the monsters claim them and
    their artifacts are lost (``lostArtifacts``). Returns the fallen hero's line of the summary."""
    ch = campaign["heroes"][hid]
    things = ch["weapons"] + ch["armor"] + ch["items"]
    if not heir:
        stolen = [t for t in things if cards.find(t, "artifacts")]
        campaign["lostArtifacts"] = campaign.get("lostArtifacts", []) + stolen
        return {"died": True, "claimedByMonsters": things, "gold": ch["gold"], "artifactsToReturn": stolen}
    if heir not in survivors(state):           # alive, or out by the stairs (Quests 6, 9 and 10)
        raise Illegal(f"{heir!r} cannot pick up {the(hid, state)}'s things (not a living hero).")
    hh = campaign["heroes"][heir]
    hh["gold"] += ch["gold"]
    # Weapons the heir may use join their weapons (any can be used next quest); armor and the rest go
    # into their items, to put on in the armory or during the next quest (equipment.put_on). A second
    # copy of a weapon they own, or one they may not use, goes into items too.
    usable = [w for w in ch["weapons"] if usable_weapon(heir, w) and w not in hh["weapons"]]
    hh["weapons"] += usable
    hh["items"] += [w for w in ch["weapons"] if w not in usable] + ch["armor"] + ch["items"]
    return {"died": True, "pickedUpBy": heir, "things": things, "gold": ch["gold"]}


def _pay(campaign: Campaign, state: GameState, quest: Quest, outcome: str, reward_each: int,
         living: list[str], summary: dict[str, Any]) -> None:
    """Pay the quest's rewards and titles (:func:`quest_rewards`) and Zargon's ``reward_each`` to every hero in
    ``living``, and write their lines of the summary."""
    paid = quest_rewards(state, quest, outcome)
    summary["rewards"] = list(paid["lines"])
    if reward_each:
        summary["rewards"].append(f"Zargon adds {int(reward_each)} gold to each surviving hero.")
    for hid in living:
        ch = campaign["heroes"][hid]
        ch["gold"] += int(reward_each) + paid["gold"].get(hid, 0)
        for t in paid["titles"].get(hid, []):
            if t not in ch.setdefault("titles", []):
                ch["titles"].append(t)
        summary["heroes"][hid] = {"gold": ch["gold"], "items": ch["items"]}
        if ch.get("titles"):
            summary["heroes"][hid]["titles"] = ch["titles"]


ENDING_EYEBROW = {"won": "Victory!", "abandoned": "The heroes turn back", "failed": "The quest is lost"}
ENDING_TEXT = {"won": "The quest is done. The heroes return to the stairway in triumph.",
               "abandoned": "The heroes turned back before the quest was done.",
               "failed": "None of the heroes came back from this quest."}


def ending_note(quest: Quest, outcome: str, summary: dict[str, Any], epilogue: str | None,
                note_id: str, ts: int, names: GameState | None = None) -> dict[str, Any]:
    """The scroll every board shows when a quest ends (game/state.note, kind "ending"): the outcome, Claude's
    closing words (``epilogue``; the Quest Book has no ending text, so they are Claude's own, else a plain line
    for the outcome) and ``lines``: what the quest paid (:func:`quest_rewards`) and what became of the fallen.
    Everything on it is public: nothing from the quest's notes. ``names``: the game/state the heroes' names
    come from (issue #98)."""
    lines = list(summary.get("rewards") or [])
    for hid, h in (summary.get("heroes") or {}).items():
        if h.get("pickedUpBy"):
            lines.append(f"{The(hid, names)} fell. {The(h['pickedUpBy'], names)} carries their things home.")
        elif h.get("died"):
            lines.append(f"{The(hid, names)} fell, and the monsters claimed everything they carried.")
    return {"id": note_id, "kind": "ending", "outcome": outcome, "eyebrow": ENDING_EYEBROW[outcome],
            "title": f"Quest {quest['id']}: {quest['name']}",
            "text": (epilogue or "").strip() or ENDING_TEXT[outcome], "lines": lines,
            "gold": 0, "hero": None, "ts": ts}


def to_armory(state: GameState, quest: Quest, campaign: Campaign) -> None:
    """game/state between quests: phase "armory", heroes restored (stats from the campaign)."""
    state["phase"], state["active"], state["pending"], state["requests"] = "armory", None, [], []
    state["zargonDone"], state["dice"] = False, None
    state.pop("questOver", None)
    state.pop("ending", None)
    state["turn"] = None  # type: ignore[typeddict-item]  # null between hero turns (schema.GameState.turn)
    apply_to_state(state, quest, campaign)
    for h in state["heroes"].values():
        h.pop("effects", None)


def buy(campaign: Campaign, hid: str, item: str) -> str:
    """Buy one armory item. Returns a log line. Raises Illegal (not enough gold, not for this hero, ...)."""
    in_play = sets.enabled(campaign)
    c = next((x for x in cards.all_cards().get("armory", []) if x["name"] == item and cards.in_play(x, in_play)), None)
    if not c:
        raise Illegal(f"The armory has no {item!r} (it sells the cards of {', '.join(in_play)}).")
    ch = campaign["heroes"][hid]
    cost = int(c.get("cost") or 0)
    if hid in (c.get("notFor") or []):
        raise Illegal(f"{The(hid, campaign)} may not use {item}.")
    if ch["gold"] < cost:
        raise Illegal(f"{item} costs {cost} gold; {the(hid, campaign)} has {ch['gold']}.")
    slot = c.get("slot")
    if slot == "weapon":
        if item in ch["weapons"]:
            raise Illegal(f"{The(hid, campaign)} already owns a {item}.")
        ch["weapons"].append(item)
    elif slot in ARMOR_SLOTS:
        worn = {(_card(a).get("slot")): a for a in ch["armor"]}
        if slot in worn:
            raise Illegal(f"{The(hid, campaign)} already wears {worn[slot]} ({slot}).")
        held = ch.get("weapon")
        if slot == "shield" and held and "Shield" in (_card(held).get("notWith") or []):
            raise Illegal(f"No shield with a {ch['weapon']}. Pick another weapon first.")
        ch["armor"].append(item)
    else:
        ch["items"].append(item)
    ch["gold"] -= cost
    return f"{The(hid, campaign)} buys {item} for {cost} gold ({ch['gold']} left)."


def equip(campaign: Campaign, hid: str, item: str) -> str:
    """Fight with an owned weapon, or put on armor the hero carries (an artifact like Borin's Armor, or a
    dead friend's things picked up). The piece it replaces goes back into the hero's items. A shield and a
    Battle Axe or Staff may both be owned; the shield just does not count while that weapon is in use."""
    ch = campaign["heroes"][hid]
    c = _card(item)
    if hid in (c.get("notFor") or []):
        raise Illegal(f"{The(hid, campaign)} may not use {item}.")
    slot = c.get("slot")
    if slot == "weapon":
        if item not in ch["weapons"]:
            if item not in ch["items"]:
                raise Illegal(f"{The(hid, campaign)} does not own a {item}.")
            ch["items"].remove(item)
            ch["weapons"].append(item)
        ch["weapon"] = item
        return f"{The(hid, campaign)} takes up the {item}."
    if slot in ARMOR_SLOTS:
        if item not in ch["items"]:
            raise Illegal(f"{The(hid, campaign)} does not carry {item}.")
        for a in list(ch["armor"]):
            if _card(a).get("slot") == slot:
                ch["armor"].remove(a)
                ch["items"].append(a)
        ch["items"].remove(item)
        ch["armor"].append(item)
        return f"{The(hid, campaign)} puts on {item}."
    raise Illegal(f"{item} is not a weapon or armor; it works while carried.")


def snapshot(campaign: Campaign) -> Campaign:
    return copy.deepcopy(campaign)
