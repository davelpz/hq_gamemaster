# HeroQuest Quest Book (2021): the text of all 14 quests

Transcribed from Dave's copy, `docs/F3649_en-us_heroquest-game-instructions-rulebook.pdf` (30 Nov 2026). The
quest pages in the PDF are scanned images with no text layer, so this file saves rendering and reading them
again. Text is verbatim (parchment, notes, monster stats, wandering monster); headings and the "Mechanics"
lines under each quest are ours.

**Not in here: the maps.** A quest's map (rooms in play, doors, monsters, furniture, traps, letters) lives in
`data/quests/base/questN.json` once that quest is transcribed, checked against the printed map with
`scripts/quest_overlay.py` (see `docs/MILESTONES.md`). To look at a printed map, render its PDF page (table
below) at about 110 dpi, for example with PyMuPDF in a scratch folder.

| Quest | Title | PDF page | Book page | Map in `data/quests/base/` |
|---|---|---|---|---|
| 1 | The Trial | 16 | 5 | quest1.json |
| 2 | The Rescue of Sir Ragnar | 17 | 7 | quest2.json |
| 3 | Lair of the Orc Warlord | 18 | 9 | quest3.json |
| 4 | Prince Magnus' Gold | 19 | 11 | quest4.json |
| 5 | Melar's Maze | 20 | 13 | quest5.json |
| 6 | Legacy of the Orc Warlord | 21 | 15 | quest6.json |
| 7 | The Lost Wizard | 22 | 17 | quest7.json |
| 8 | The Fire Mage | 23 | 19 | quest8.json |
| 9 | Race Against Time | 24 | 21 | quest9.json |
| 10 | Castle of Mystery | 25 | 23 | quest10.json |
| 11 | Bastion of Dread | 26 | 25 | not yet |
| 12 | Barak Tor: Barrow of the Witch Lord | 27 | 27 | not yet |
| 13 | Quest for the Spirit Blade | 28 | 29 | not yet |
| 14 | Return to Barak Tor | 29 | 31 | not yet |

PDF page 15 is Mentor's introduction (below). PDF page 30 is "Design Your Own Quest Adventures": the blank
map and the symbol legend (goblins, orcs, skeletons, zombies, abominations, mummies, Dread warriors;
falling-block traps, blocked squares, double-blocked squares, secret doors, stairs, spear traps, pit traps,
tables, chests, doors; bookcase, sorcerer's table, alchemist's bench, throne, fireplace, cupboard, tomb,
rack, weapons rack).

General rules printed with Quest 1, true for every quest:
- "At the beginning of each quest, only the parchment text should be read aloud to all players."
- "In each quest, notes prefaced with a capital letter correspond to a matching letter location on the
  quest map."
- "Dark shaded areas on all quest maps are considered solid rock."

---

## Introduction (book page 3)

The fire burns warmly, but casts little light into Mentor's study. The flickering shadows only hint at the
vast number of books and scrolls that fill the many shelves. Slowly, Mentor walks over to the fire.

"Well, my friends, your training is complete. You are not yet true heroes; you have yet to prove yourselves.
But first, let me tell you of Zargon....

"Many centuries ago, Zargon was my apprentice. The young sorcerer worked hard and learned quickly. But
impatience devoured Zargon, who wanted to learn more powerful magic. I spoke of the dangers, and cautioned
patience, for in time my apprentice would become a great sorcerer. But Zargon could not wait, breaking into my
study each night to read my spell books. The secrets held within them were great indeed. Upon learning these
secrets, Zargon fled.

"When I caught up with Zargon, I found my former apprentice greatly changed, having pledged allegiance to the
great powers of Dread. Fool! Zargon saw magic only as a shortcut to power and paid no heed to the terrible
price that would have to be paid. I tried to reason with Zargon, but to no avail. The evil sorcerer laughed
in my face and then unleashed a terrible spell that I was hard-pressed to counter. For many days we battled,
but Zargon had allies stronger even than I, and I could not defeat them. In the end, as we both weakened,
Zargon fled and sought refuge in the Northern Dread Wastes. There the evil sorcerer licked battle wounds and
honed skills, conjuring ancient powers with which to overthrow the Realm.

"I must observe and measure the strength of Zargon's magic. The powers the evil sorcerer has called upon will
destroy us all if I relax from this vigil. Zargon's legions threatened us once before. Then it was Rogar who
aided me and defeated them. Now they are on the march again; already they have assailed the Borderlands. The
Realm must again look for heroes and to this end have I trained you.

"Each of you must complete fourteen quests. If you do this, you will be acclaimed as champions of the Realm
and dubbed Sovereign Knights. Only then will you be on the road to becoming true heroes. I shall speak with
you again on your return. If you return...."

---

## Quest 1: The Trial

> "You have learned well, my friends. Now has come the time of your first trial. You must first enter the
> catacombs that contain Fellmarg's tomb. You must seek out and destroy Verag, a foul gargoyle that hides in
> the catacombs. This quest is not easy, and you must work together in order to survive. This is your first
> step on the road to becoming true heroes. Tread carefully, my friends."

*Zargon, you may tell everyone that there are no traps or secret doors in this first quest. However, you
should also warn them that this is a tough adventure. It is meant to show the players that their chances of
survival depends on how well they work together.*

**Notes**
- **A.** The weapons on this weapons rack are chipped, rusted, and broken. There is nothing here that the
  heroes would want.
- **B.** This treasure chest is empty.
- **C.** This mummy is the guardian of Fellmarg's tomb and was once a mighty warrior. It rolls 4 Attack dice
  instead of 3.
- **D.** The first hero who searches for treasure finds 84 gold coins in this treasure chest.
- **E.** The first hero who searches for treasure finds 120 gold coins in this treasure chest.

**Wandering Monster:** Orc

Mechanics: named monster (Verag); one monster's stats changed (C); treasure once (D, E). Done.

---

## Quest 2: The Rescue of Sir Ragnar

> "Sir Ragnar, one of the King's most powerful knights, has been captured. There is reason to believe that he
> is being held prisoner by Ulag, the orc warlord. You are to find Sir Ragnar and bring him back to the
> stairway. Prince Magnus offers a reward of 240 gold coins, to be divided among the heroes, if they rescue
> Sir Ragnar. No reward is earned if Sir Ragnar is killed during the escape."

**Notes**
- **A.** The treasure chest has a trap with a poison needle in it. If a hero searches for treasure before the
  trap is disarmed, they lose 1 Body Point. The chest is empty.
- **B.** The first hero who searches the room for treasure finds 60 gold coins inside this chest. They also
  find a *potion of healing*, which restores up to 4 lost Body Points when consumed.

**Finding Sir Ragnar:** When Sir Ragnar is found, an alarm sounds. Use the plastic Dread sorcerer figure to
represent Sir Ragnar on the board. Place all remaining monsters, doors, and furniture on the board. All doors
are now open. Sir Ragnar should be moved by the hero who opened the door to his cell. (Heroes cannot search
for treasure in the cell.) That hero takes their regular turn first, then rolls 1 red die to move the wounded
knight. Sir Ragnar must be moved back to the stairs alive in order for the heroes to collect the reward (see
parchment text above). Sir Ragnar may not attack but may roll 2 Defend dice. He has 2 Body Points left.

**Wandering Monster:** Orc

Mechanics: trapped chest; event when the cell is opened (reveal everything, open every door, add an ally
escorted by the opener); no treasure search in the cell; reward only if the ally reaches the stairs alive.
Done (allies, `trigger_event`).

---

## Quest 3: Lair of the Orc Warlord

> "Prince Magnus has ordered that the orc warlord, Ulag, who was responsible for the imprisonment of Sir
> Ragnar, be sought out and destroyed. When Ulag is destroyed, the heroes are to be rewarded 180 gold coins to
> be divided among them. Any treasure found in Ulag's stronghold may be kept by the finder alone."

**Notes**
- **A.** This is the orc's armory. The first hero who searches for treasure finds a staff weapon that they may
  add to their character sheet or may give to another hero. This staff is exactly like the one described in
  the armory.
- **B.** The first hero who searches for treasure finds 24 gold coins and a *potion of healing* in the
  cupboard. The potion restores up to 4 lost Body Points when consumed.

**Ulag:** Use the orc figure with the large sword to represent Ulag. Ulag has the following stats:

| Movement | Attack | Defend | Body | Mind |
|---|---|---|---|---|
| 10 | 4 | 5 | 2 | 3 |

**Wandering Monster:** Orc

Mechanics: named monster with its own stats; a weapon found. Done.

---

## Quest 4: Prince Magnus' Gold

> "Three treasure chests have been stolen while being taken to the King. A reward of 240 gold coins has been
> offered to any group of heroes who return the chests and all of the gold. The thieves are a well-known band
> of orcs whose lair is in the Dark Mountains. They are led by Gulthor, a Dread warrior."

**Notes**
- **A.** These are the three chests. They are marked with the prince's royal seal. Each chest is locked and
  contains 250 gold coins and other items of value to Prince Magnus and the King. A hero can carry only one
  chest at a time. When carrying a treasure chest, a hero can only roll 1 red die for movement.

The heroes cannot keep the gold inside the treasure chests.

**Wandering Monster:** Abomination

Mechanics: named monster (Gulthor); carried chests (one per hero, 1 red die to move, not the heroes' gold).
Done.

---

## Quest 5: Melar's Maze

> "Long ago, a powerful wizard by the name of Melar created a **Talisman of Lore** that enhances the wearer's
> understanding of magic. It is rumored that Melar hid the talisman in an underground laboratory at the heart
> of his maze, fearing it might be stolen by the evil minions of Zargon. As you search for the talisman,
> beware of many traps and deadly monsters."

**Notes**
- **A.** The first hero to search for treasure finds a half-filled flask sitting on the alchemist's bench. It
  is a *potion of healing* that restores up to 2 lost Body Points when consumed.
- **B.** This chamber contains a gargoyle that appears to be a stone statue. The gargoyle does not move at
  first and only comes to life after one of the heroes opens the door that leads into the next room. The
  gargoyle cannot be harmed (takes no damage) until it has either moved or attacked a hero.
- **C.** The chest is filled with poisonous gas—it is a trap! If a hero searches for treasure before the trap
  is disarmed, they lose 2 Body Points. The chest also contains 144 gold coins. There is no other treasure in
  this room.
- **D.** The first hero who searches for treasure finds the *Talisman of Lore*. The talisman is a magical
  artifact. Its use is explained on the matching artifact card.
- **E.** If a hero searches for secret doors, they find nothing on either side of the wall. However, if a hero
  searches for treasure they find Melar's key. Upon touching it, the key disappears and the throne slides
  sideways, revealing a secret door!

**Wandering Monster:** Zombie

Mechanics: a half-strength potion of healing (2, not 4); a dormant monster that wakes when a given door is
opened and cannot be harmed until it has moved or attacked; trapped chest with gold; an artifact found; a
treasure search that reveals a secret door (and a secret door search there that finds nothing).

---

## Quest 6: Legacy of the Orc Warlord

> "Ulag's foul offspring, Grak, has sworn revenge on those who killed his father. Although it has taken him
> several months, he has finally tracked you down and captured you in an ambush. Now you are all held prisoner
> in his dungeons while he decides when and how you will meet your fate. While the guard sleeps outside your
> cell, you manage to pick the lock with an old rat bone. You must find your equipment and escape to the
> stairway."

**Notes**

Heroes begin their quest in the room marked, "Cell." Heroes cannot search for treasure in the cell. All of the
heroes' equipment has been taken. They may not use any equipment (weapons, armor, potions, etc.) or cast any
spells until they locate their equipment. A hero with no weapons or armor rolls 1 Attack die and 2 Defend
dice.

- **A.** The heroes' equipment is stored in the cupboard in this room. When the room is searched for
  treasure, the equipment is found. Each remaining hero must then enter the room to collect their belongings.
  The heroes may again cast spells once they enter the room and reclaim their magical powers.
- **B.** These stairs lead out of the dungeon to freedom. Any hero who manages to move onto the stairway tile
  has escaped.

Use an orc figure for Grak. He is an extra tough-looking orc who holds a staff exactly like the one described
in the armory. Grak also wears a *Wizard's Cloak*. Its use is explained on the matching artifact card. If Grak
is killed, the cloak is of special interest to the wizard. Give them the matching artifact card.

**Grak:**

| Movement | Attack | Defend | Body | Mind |
|---|---|---|---|---|
| 8 | 4 | 4 | 3 | 3 |

Grak knows 3 Dread spells that he may cast (one per turn) instead of attacking. The spells are: *fear, sleep,*
and *tempest*. (Refer to the Dread spell cards for details.)

**Wandering Monster:** Abomination

Mechanics: heroes start in a room other than the stairway (the cell); no treasure search in the cell; all
equipment and spells taken until a treasure search in room A, then each hero must enter room A to get theirs
back (1 Attack die and 2 Defend dice until then); a hero who reaches the stairs has escaped (leaves the
board); a named monster with its own stats, a spell list and an artifact it drops for the Wizard.

---

## Quest 7: The Lost Wizard

> "Wardoz, the King's personal wizard, has disappeared. His Majesty fears the wizard has been murdered or
> succumbed to the lures of Dread magic. You must find out what happened to Wardoz. You are each to be paid
> 100 gold coins, upon returning to the stairway."

**Notes**
- **A.** All the Dread warriors in this quest are made of stone and may roll 1 extra Defend dice.
- **B.** This is the weapons room. The first hero who searches for treasure in this room finds the magical
  artifact *Borin's Armor*. Its use is explained on the matching artifact card.
- **C.** This chest has a trap with a poison needle in it. If a hero searches for treasure before the trap is
  disarmed, they lose 2 Body Points. They then find a flask filled with an unidentifiable purple liquid. Do
  not tell the hero what the liquid is at this time. If they drink the liquid, it tastes terrible and causes
  the hero to temporarily turn into a stone statue. They are unable to move for five of their turns. However,
  during that time they cannot be harmed. After five of their turns, they come back to life.
- **D.** Wardoz's treasure chest contains 144 gold coins. The zombie in this room is dressed in wizard's
  robes. It is Wardoz. After destroying Wardoz, the first hero who searches for treasure finds the coins. They
  also find some papers on Wardoz's bench. These papers prove that Wardoz was consumed by the Dread magic he
  was experimenting with and was turned into a mindless zombie.

**Wandering Monster:** Mummy

Mechanics: every monster of one type changed for the whole quest (+1 Defend); an artifact found; trapped
chest with an unknown quest item (a potion that turns the drinker to stone: no moves for five of their turns,
cannot be harmed); treasure that can only be found once a named monster is destroyed; a reward per hero on
returning to the stairs.

---

## Quest 8: The Fire Mage

> "The orcs of the Dark Mountains have been using Elemental fire magic in their raids. Balur, the fire mage,
> is thought to be responsible for helping them. No fire magic can harm Balur and the King's wizards are
> unable to counter his spells. You have therefore been chosen to enter his lair, deep beneath Darkfire Crag.
> His Majesty offers each hero a reward of 100 gold coins for Balur's destruction."

**Notes**

Use the Dread sorcerer figure for Balur. Fire spells do not affect him.

Balur has the following spells, which he may use once during the quest: *ball of flame, firestorm, tempest,
summon orcs, fear*, and *escape*. (Refer to the Dread spell cards for details.) The *escape* spell teleports
him to the square marked "XX" in the middle room. If Balur uses the *escape* spell, do not put him onto that
square until the heroes open the door.

- **A.** The treasure chest contains 150 gold coins and the artifact called the *Wand of Magic*. Its use is
  explained on the matching artifact card.

**Balur:**

| Movement | Attack | Defend | Body | Mind |
|---|---|---|---|---|
| 8 | 2 | 5 | 3 | 7 |

**Wandering Monster:** Abomination

Mechanics: a named monster with its own stats, a spell list (each once per quest) and an immunity (Fire
spells); Escape to a marked square (the existing `escapeTo`); gold and an artifact in a chest; a reward per
hero for destroying him.

---

## Quest 9: Race Against Time

> "A guide has led you into an underground maze that is rumored to hold a great secret. He has led you down
> many dark corridors and finally you find yourself in a room with three doors. Suddenly the guide puts out
> his torch and in darkness you hear him laugh. 'Farewell, my heroes,' he taunts as he makes his escape. You
> realize to your horror that it is a trap! You must escape (make it back to the stairway) or perish in this
> dark, forgotten hole."

**Notes**
- **A.** This is the room where the heroes begin their quest.
- **B.** These treasure chests each contain 100 gold coins.
- **C.** This chest has a trap with poisonous gas. If a hero searches for treasure before the trap is
  disarmed, they lose 3 Body Points. Inside the chest is the artifact called the *Elixir of Life*. Its use is
  explained on the matching artifact card.

**Wandering Monster:** Abomination

Mechanics: heroes start in a room other than the stairway; the goal is reaching the stairs; trapped chest
with an artifact.

---

## Quest 10: Castle of Mystery

> "Long ago, a wizard named Ollar discovered the entrance to a gold mine. Using his great powers, he built a
> magic castle above the mine to protect it. The lower chamber of the castle has many magical doors and is
> guarded by a host of monsters who were trapped in time. Can you find the entrance to the gold mine? Others
> have tried, but the castle thwarted them every time."

**Notes**

As soon as a hero moves through any door, they must stop immediately and roll 2 red dice. They are then
teleported to the square with the same number as the dice total. If that square is already occupied, they
land on the hero or monster in the square. The hero or monster that is landed on loses 1 Body point, and, if
still alive, must roll 2 red dice to see where they are teleported. If the same square number is rolled, roll
again. The first teleported hero remains on the square. Heroes may only pass through one door per turn!

- **A.** If both of these Dread warriors are defeated, the first hero to search for treasure finds that one of
  the warriors was wearing the magical artifact called the *Ring of Return*. Its use is explained on the
  matching artifact card.
- **B.** This square is the entrance to the mine. Any player who enters this room may take 5,000 gold coins.
  However, as long as they are carrying the gold, they may not attack or defend themselves. If the hero puts
  the gold down, it disappears back into the mine.

The quest is over when all of the monsters are killed or when all of the heroes have left the quest by
returning to the stairs on a roll of 2 or 12. When the game is over, tell the players that all the gold found
at the mine entrance is fool's gold and is worthless. Any other treasure that is found is real.

**Wandering Monster:** Ollar's ghost appears, chuckles wildly, and disappears

Mechanics: every door teleports (2 red dice to a numbered square; landing on a figure costs it 1 Body and
teleports it again; one door per turn); the stairway is square "2/12"; treasure only once two given monsters
are dead; a carried object that forbids attacking and defending and is worth nothing at the end; the quest
ends when every monster is dead or every hero has left by the stairs; no wandering monster (flavor text only).

---

## Quest 11: Bastion of Dread

> "Lands to the east have been plagued by marauding orcs and goblins who have allied themselves with Zargon.
> The King has ordered that a band of worthy heroes should be sent forth to destroy them. The orcs are
> well-protected in a strong underground fortress known as the Bastion of Dread. They are led by a small
> group of Dread warriors. You must fight your way in and kill all of the monsters you find. A hero earns a
> bounty of 10 gold coins for each goblin killed; 20 gold coins for each orc killed; 30 gold coins for each
> abomination killed; and 50 gold coins for each Dread warrior killed."

**Notes**
- **A.** This is the armory. The first hero to search for treasure finds a shield exactly like the one
  described in the armory. All the other weapons here are unusable.
- **B.** The gargoyle appears to be a stone statue that does not move. The treasure chest is a trap. If a hero
  searches for treasure before the trap is disarmed, the gargoyle springs to life and immediately attacks. If
  a hero disarms the trap first, they discover (are told by you) what would have happened if they had
  searched for treasure. The gargoyle cannot be harmed until it has either moved or attacked a hero.
- **C.** This Dread warrior has a magic sword. Whoever kills the Dread warrior may take the sword as a prize.
  The sword is the artifact known as *Orc's Bane*. Its use is explained on the matching artifact card.

**Wandering Monster:** Abomination

Mechanics: a bounty per kill by monster type, paid to the hero who kills it; armor found (a shield); a
dormant monster woken by a trapped chest (it attacks at once) and that cannot be harmed until it has moved
or attacked; a monster that drops an artifact for the hero who kills it.

---

## Quest 12: Barak Tor—Barrow of the Witch Lord

> "War with the eastern orcs is brewing and the King needs to unite the lands for the conflict to come. To do
> this, you must find the ancient Star of the West as worn by the Rulers of Legend in ages past. A reward of
> 200 gold coins is offered (to be divided evenly among all heroes) when the Star of the West is returned to
> safety. The Star of the West lies in Barak Tor, the resting place of the evil Witch Lord. He was defeated by
> the magical **Spirit Blade** long ago. This blade is the only weapon that could harm him."

**Notes**
- **A.** These are false doors and cannot be opened at all.
- **B.** The Star of the West is in the zombie's hand.
- **C.** This is a special falling-block trap that collapses automatically after the last hero passes by it.
  It is not sprung by the heroes as they move onto the square. After it falls, it forever blocks that path
  back to the stairs.
- **D.** This is the tomb of the Witch Lord. The Witch Lord is released from his imprisonment when the first
  hero enters the room. Use the Dread sorcerer figure to represent the Witch Lord on the board. Read the text
  that follows to the players.

  > *"You have broken the magic seal that kept the Witch Lord imprisoned. Now he has awoken, and you must
  > run. Only the* **Spirit Blade** *can harm him."*
- **E.** The first hero to search for treasure finds a magical staff hidden behind the bookcase. It is the
  artifact known as the *Wizard's Staff*. Its use is described on the matching artifact card.

**The Witch Lord:** The Witch Lord is not affected by any weapon or spell. Only the *Spirit Blade* can harm
him. The heroes must try to recover the *Spirit Blade* in the next quest. The Witch Lord moves 1 space per
turn and rolls 2 Attack dice. He also knows the following spells: *summon undead, fear, command,* and *ball of
flame*. (Refer to the Dread spell cards for details.)

**Wandering Monster:** Skeleton

Mechanics: false doors (cannot be opened); a quest item a monster carries (the Star of the West, taken when
the zombie dies); a falling block that drops by itself once every hero has passed it, sealing the way back;
an event when the first hero enters room D (a monster appears at X, read-aloud text); a monster that only the
Spirit Blade can harm (moves 1, rolls 2 Attack dice, has a spell list); an artifact found; a reward split on
returning with the Star.

Dave's rulings (30 Nov 2026) on the Witch Lord in this quest:
- The heroes cannot have the Spirit Blade yet (it is Quest 13's treasure), so here he cannot be killed: he is
  a slow pursuer to escape from while the heroes take the Star back to the stairs.
- The book gives no Defend, Body or Mind for him here. Use Quest 14's (Defend 6, Body 4, Mind 6) with this
  quest's Move 1 and Attack 2. They only matter in an unusual case (a replay after Quest 13 with the Spirit
  Blade, or the Rod of Telekinesis below); mark them in the quest file as not from the book.
- "Not affected by any weapon or spell" covers every weapon and spell, including ones that do no damage
  (Sleep, Tempest). An artifact that is not a weapon still works on him: the Rod of Telekinesis can hold him
  (he resists with 1 red die per Mind point, as usual). No quest gives out the Rod (nor Phantom Blade,
  Fortune's Longsword or the Ring of Fortitude), so this matters only if Zargon awards one.

---

## Quest 13: Quest for the Spirit Blade

> "You have awoken the Witch Lord! He poses a most serious threat to the King in the coming war. The Witch
> Lord must be destroyed before he can bring his army of undead to attack His Majesty's forces. Your goal in
> this quest is to find the **Spirit Blade** and return it to safety. Only this ancient weapon can harm the
> Witch Lord. The **Spirit Blade** was forged by the dwarves of the World End Mountain and cooled in the
> elven Fountain of Leben. The sword now lies somewhere in an ancient ruined temple."

**Notes**

In this quest, the rules for falling-block squares are different. Any player who moves onto one of these
squares must roll 1 red die. If they roll a 4, 5, or 6, they lose 1 Body Point. If the player is equipped with
a helmet, they only lose 1 Body Point on a roll of 6. Monsters are not affected by these squares. Do not place
the falling-block tiles onto the gameboard. Heroes are not blocked by these squares in this quest.

- **A.** The first hero who searches for treasure finds the *Spirit Blade*. It is a magical artifact. Its use
  is explained on the matching artifact card.
- **B.** The treasure chest contains 200 gold coins.

**Wandering Monster:** Dread Warrior

Mechanics: falling-block squares work differently for the whole quest (1 red die on entering: 4 to 6 costs 1
Body, only a 6 with a helmet; monsters unaffected; nothing blocks); an artifact found; gold in a chest.

---

## Quest 14: Return to Barak Tor

> "Now that you have found the **Spirit Blade**, you must return to Barak Tor and defeat the Witch Lord. The
> King has ridden forth to meet the eastern orcs at Darkfire Pass. If you fail, the Witch Lord will lead his
> army of undead and attack His Majesty's forces from the rear. Then nothing remains to prevent the forces of
> Dread from overrunning the land!"

**Notes**
- **A.** The Witch Lord's tomb is now empty.

Use the Dread sorcerer figure for the Witch Lord. The Witch Lord is not affected by any weapon or spell other
than the *Spirit Blade*. The Witch Lord has grown stronger! (See stats.) Also, he knows the following spells:
*summon undead, fear* (which he can cast twice), *ball of flame, command,* and *tempest*. Refer to the Dread
spell cards for details.

**The Witch Lord:**

| Movement | Attack | Defend | Body | Mind |
|---|---|---|---|---|
| 10 | 5 | 6 | 4 | 6 |

If the Witch Lord is defeated, he vanishes in a puff of foul, black smoke. When the smoke clears, the heroes
hear the tinkle of metal skittering across the floor. On the floor, they find an artifact—the magical *Spell
Ring*—that the Witch Lord was wearing. Its use is explained on the matching artifact card.

After this quest is successfully completed, all surviving heroes are awarded the title of "Champion" by the
King.

**Wandering Monster:** Mummy

Mechanics: a named monster with its own stats, harmed only by the Spirit Blade, with a spell list (Fear
twice); it drops an artifact when destroyed; a title for the surviving heroes.

---

## What Quests 5 to 14 need beyond what Quests 1 to 4 built (for issue #6)

Status (30 Nov 2026): items 1 to 7 and 13 are in the quest event vocabulary (`hqgm/rules/events.py`, DESIGN.md
section 4.2), except the two trap variants in item 7. Item 11 (rewards) is quest data since issue #39, and item 8
(escape quests, the quest ending when every monster is dead or every hero has left) since #38 (3 Dec 2026).
Items 9, 10 and 12 and the trap variants have issues #40 to #43. All done by 12 Dec 2026: the trap variants
(#40) with Quests 12 and 13.

Already supported: named monsters with their own stats, trapped chests (damage, poison), treasure once,
weapons and potions found, events that reveal everything, open every door and add an ally, carried objects,
Escape to a marked square (`escapeTo`), monster spell lists (Dread spells), rewards at `end_quest`.

New, grouped (quests in brackets):
1. **Where the heroes start**: a room other than the stairway [6, 9].
2. **Rules for one room**: no treasure search here [6]; false doors [12].
3. **Treasure that depends on something**: only once a named monster, or two given monsters, are dead
   [7, 10]; a treasure search that reveals a secret door [5]; artifacts found [5, 7, 8, 9, 12, 13]; armor
   found [11]; a half-strength potion of healing [5]; an unknown quest item (the stone potion) [7].
4. **Monster variations**: one type changed for the whole quest (+1 Defend) [7]; immune to Fire spells [8];
   immune to every weapon and spell but one artifact, while other artifacts still work [12, 14]; a spell list with counts (Fear twice) [6, 8, 12, 14]; drops an
   artifact for its killer or for a given hero [6, 11, 14]; carries a quest item [12].
5. **Dormant monsters**: a statue that wakes when a given door opens [5] or when a trapped chest is searched
   (and attacks at once) [11], and cannot be harmed until it has moved or attacked [5, 11].
6. **Events on entering a room**: a monster appears and read-aloud text [12].
7. **Trap variations**: a falling block that drops by itself once every hero has passed, sealing the way
   back [12]; falling-block squares that cost Body instead of blocking, for a whole quest [13].
8. **Escape quests**: a hero who reaches the stairs leaves the board [6, 9, 10]; the quest ends when every
   monster is dead or every hero has escaped [10].
9. **Equipment taken**: no weapons, armor, potions or spells until found, then each hero must enter a room to
   get theirs back [6].
10. **Teleporting doors** with numbered squares [10]; a carried object that stops its carrier attacking and
    defending [10].
11. **Rewards**: per hero on returning [7]; per hero for a kill [8]; a bounty per monster type to the killer
    [11]; split on returning with a quest item [12]; a title [14].
12. **A stone-statue condition** for a hero: no moves for five of their turns, cannot be harmed [7].
13. **No wandering monster**, flavor text instead [10].

Dave's rulings on these quests are recorded under each quest (Quest 12: the Witch Lord).

Artifacts no quest gives out: Rod of Telekinesis, Phantom Blade, Fortune's Longsword, Ring of Fortitude. The
Treasure deck and the armory do not have them either; heroes only get them if Zargon awards them.
