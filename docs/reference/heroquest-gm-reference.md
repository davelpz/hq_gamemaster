# HeroQuest GM Reference

> Copied from the claude.ai Project on 23 Nov 2026. Written for the artifact board (HeroQuest Table).
> In the local server, `db_get` / `db_write` map to the MCP tools `get_doc` / `write_doc`, and dice come
> from `roll_dice`. The data model below is still the one `hqgm` uses (see docs/DESIGN.md section 4).

Working reference for running the HeroQuest Table board. Read this before the first board write in a chat.

## 1. Coordinates and the fixed board

- The grid is 26 x 19 squares. `x` runs 0-25 left to right and `y` runs 0-18 top to bottom.
- Rooms are rectangles `[x1, y1, x2, y2]`, inclusive. Every square not in a room is corridor. Walls exist between squares of different regions.

| Room | Squares | Room | Squares |
|---|---|---|---|
| A | 1,1-4,3 | L | 1,10-4,13 |
| B | 5,1-8,3 | M | 5,10-6,12 |
| C | 1,4-4,8 | N | 7,10-8,12 |
| D | 5,4-8,8 | O | 1,14-4,17 (stairway room) |
| E | 9,1-11,5 | P | 5,13-8,17 |
| F | 14,1-16,5 | Q | 9,13-11,17 |
| G | 17,1-20,4 | R | 14,13-17,17 |
| H | 21,1-24,4 | S | 17,10-20,12 plus 18,13-20,13 (L-shape) |
| I | 17,5-20,8 | T | 21,10-24,13 |
| J | 21,5-24,8 | U | 18,14-20,17 |
| K | 10,7-15,11 (center) | V | 21,14-24,17 |

- Door keys: `V:x:y` is the edge between (x-1,y) and (x,y). `H:x:y` is the edge between (x,y-1) and (x,y).
- Stairway: the 2 x 2 tile at (1,14)-(2,15). Heroes start there and may share it.
- Melee needs orthogonal adjacency AND no wall or closed door on the shared edge. Check this for every monster attack, the same way the board does for heroes.

## 2. Database documents

### `zargon/questN` (private quest map, owner-only)
`id, name, goal, stairs{x,y}, rock["x,y"...], doors[{x,y,d,key}], blocked[{id,x,y}], furniture[{id,t,x,y,w,h,note?}], monsters[{id,t,x,y,move,attack,defend,body,mind,name?}], letters{A:[x,y]...}, heroStats{...}, wandering`.
Quest notes (the text for letters A-E) are NOT stored here. They live in the quest files in this project.
(Local server: notes now live in `notes` inside `data/quests/questN.json`. Since M3 the browser cannot read `zargon/questN` at all: the server reveals rooms, corridors and doors into `game/state` as heroes move, and `game/state.board` holds the public part: name, goal, stairs, rock.)

### `zargon/deck` (private treasure deck, owner-only)
`quest, note, remaining{cardName: count}, drawn[{round, hero, card}]`. Kept out of `game/state` so the players can't see what is left. Card names: `Gold!`, `Jewels!`, `Gem!`, `Potion of Healing`, `Potion of Strength`, `Potion of Defense`, `Heroic Brew`, `Hazard! (pit)`, `Hazard! (arrow)`, `Wandering Monster` (24 cards in a full deck; text in `cards.json`). Reset to the full deck at the start of each quest.

### `game/state` (live game)
- `quest, round, phase` ("heroes", "zargon" or "over"), `order`, `active`, `turn{hero, moveRoll, moveLeft, moved, actionDone, sx, sy}`
- `heroes{id:{x,y,body,maxBody,mind,maxMind,attack,defend,gold,alive,weapon,armor?,bonusAttack?,rockSkin?}}`
- `monsters{id:{id,t,x,y,body,maxBody,attack,defend,move,mind,name,skipRound?}}`: revealed and alive monsters only.
- `doors{key:"closed"|"open"}`, `furniture{}`, `blocked{}`, `rooms{A:true}`: what has been revealed.
- `seenCells["x,y"]` (local server): corridor squares a hero has had in line of sight. With `rooms` it is the
  explored area; the board covers everything else in fog of war.
- `seenM[]`: monster ids ever revealed. `dead[]`: killed monster ids.
- `pending[{id, mid, hero, hits}]`: attacks waiting for the hero to roll defense on the board. Local server: an
  attack on an ally has `ally: true` and the ally's id in `hero`.
- `allies{id:{id,name,x,y,body,maxBody,defend,moveDice,escort,alive,safe?}}` (local server): Quest 2's Sir Ragnar.
  `escort` is the hero who moves him; `safe` once he stands on the stairway.
- `requests[{hero, kind, round, x, y}]`: kind is treasure, secret, traps, spell or other.
- `items{hero:[...]}`, `itemsUsed{hero:[...]}`, `spellsUsed{hero:[...]}`
- `reveal{id, card, deck, hero, caption, ts}`: the card shown big on the shared screen (see section 6a).
- `note{id, title, text, gold, hero, ts}`: a quest-note parchment scroll shown on the shared screen (see section 6b).
- `fx{id, ts, ev[...]}`: combat animations to play (see section 4a).
- `dice{label, red?[n...], combat?[faces], vs?[faces], mark, vsMark}`: shown in the dice tray.
- `log[{r, m, z?, h?}]`: z = Zargon line (red), h = round divider (gold).
- `rev`, `by`, `zargonDone`, `won`
- `notesTaken[]` (local server): quest-note letters whose `once` treasure has been taken, so a second search finds nothing.

## 3. Write rules (important)

- Always `db_get` first, then `db_write` op `merge` with `ifVersion` set to the version you read.
- Set `rev` to current rev + 1 and `by` to "zargon". The board ignores its own echoes by rev, so your rev must be higher. (Local server: `write_doc` does this for you.)
- Merge deep-merges objects, but **arrays replace wholesale**. To append to `log`, `pending`, `items`, `dead` and so on, send the full new array.
- **Deep merge keeps old keys.** When you replace an object such as `reveal`, `note` or `fx`, send every one of its keys, with `0`, `""` or `null` for the ones you don't need. A key you leave out keeps its old value. (22 Nov 2026: a "no secret doors" scroll showed "+84 gold" left over from the previous note.)
- To delete a key inside a merge (for example removing a monster), send `{"monsters": {"or3": {"__delete__": true}}}`.
- On a 409 version conflict, the board was writing at the same moment. Re-read and resend. If the players are mid-turn, write only the fields you need, so you don't clobber their moves.
- Keep the log to roughly the last 30-40 entries when you rewrite it.
- When a monster dies outside a hero attack (spell, Genie), delete it from `monsters` and append its id to `dead`.

## 4. Zargon's turn procedure

(Local server, M5: `get_situation` gives each monster's reachable targets, and one `zargon_turn` call does steps 2 to 6 below with every move and attack checked, the dice rolled, `pending`, `fx`, `dice`, log and `zargonDone` written. The steps stay here as the rules it follows.)

**One ZT per Zargon turn.** Plan every monster's move and attack at once and write them in a single merge with `zargonDone: true`. Dave does not want to type ZT after each monster. If a hero falls to an earlier attack, the board cancels the attacks still queued against that hero by itself and logs "<monster>'s blow lands on a fallen foe."

1. Read the state. Note each hero's position, Body, and adjacent squares. Check any `rockSkin` (section 6).
2. For each monster, BFS up to its `move` value. It is blocked by walls (region change without an open door), closed doors, furniture squares, blocked squares, rock and heroes. It may pass through another monster's square but not stop on it (Dave's ruling, 24 Nov 2026: rulebook p.20 forbids passing over heroes only). It cannot move diagonally or pass through heroes. A fallen hero does not block. Move monsters in an order that lets the ones behind follow the ones in front.
3. Pick a destination orthogonally adjacent to a target with no wall between them. Default target is the lowest-Body hero it can reach. Prefer holding doorways and choke points. A monster with a `skipRound` equal to the current round does nothing; delete the field afterwards.
4. Roll in Python. Combat faces: `['skull']*3 + ['white']*2 + ['black']`. Attack count = monster `attack`. (Local server: `roll_dice`.)
5. Write in one merge: positions, `pending` with one entry per attack that rolled 1 or more skulls, `dice` (the last attack's roll), `fx` with one `mattack` event per attack (section 4a, include misses), `zargonDone: true`, narration in `log`.
6. If nothing can attack, still write `zargonDone: true` so the round advances. The board auto-skips turns only when no monsters are on the board at all.

Defense: heroes roll their `defend` dice on the board. White shields block skulls. Monsters block hero hits with black shields only.

If a hero falls during Zargon's turn and still holds a Potion of Healing (or has their own healing spell), ask the players right away whether they use it. The card works at the moment of death.

## 4a. Combat animations (`fx`)

Every open board plays a new `fx.id` once: a VS panel where the dice tumble and land, then a result banner, while on the board the attacker lunges at the target, the target flashes, a floating "-2", "BLOCKED" or "MISS" rises, and a killed monster cracks and bursts. Monster attacks are sequential: each `mattack` with hits keeps the panel open with the hero's Defend button on it, the defense rolls in the same panel, and only then does the next attack play. The sidebar only shows the queue and a "Show attack" link that reopens the panel. After a reload the panel reopens for the first open defense by itself. Attacks cancelled because their target fell are skipped. Animations wait while a card reveal or quest-note scroll is on screen, and start when it closes.

- The board writes `fx` itself for hero melee attacks (`attack`) and defense rolls (`defend`). Zargon writes `mattack` events on Zargon's turn, and an `attack` event (with `a` = the casting hero) when a hero spell rolls combat dice at a monster or kills it, for example Genie, so the kill burst plays after the spell card closes.
- Shape: `{"id": "z<new rev>", "ts": <int(time.time()*1000)>, "ev": [event, ...]}` (local server: `"ts": "$now"`). Use a new id every time. A board that sees it more than 60 s late skips it.
- `mattack` event: `{"type": "mattack", "pid": "<pending id>", "a": {"k": "m", "id": "<monster id>", "t": "<monster type>", "name": <name or null>, "x": <x>, "y": <y>}, "d": {"k": "h", "id": "<hero id>", "x": <x>, "y": <y>}, "atk": [<faces>], "hits": <skull count>}`. Positions are after the move. Order the events the same as the `pending` entries. `pid` ties the event to its pending defense (leave it out for misses); the board falls back to matching by monster and hero.
- `attack` event: `{"type": "attack", "a": {"k": "h", "id": "<hero>", "x", "y"}, "d": {"k": "m", "id", "t", "name", "x", "y"}, "atk": [faces], "def": [faces], "am": "skull", "dm": "black", "hits": n, "dmg": n, "kill": bool, "left": <monster Body after>}`.
- `defend` events are written by the board only: {pid, a, d, hits, def, dmg, fell, left}.

## 5. Resolving requests

(Local server, M6: `resolve_request` does everything in this section, including the deck draw, the hazard and the wandering monster's immediate attack. The rules below are what it follows.)

- **Treasure:** if the room has a quest note, apply it and write a `note` (section 6b). The first searcher gets it, then the room is empty. (Local server: notes are in `zargon/questN.notes`, keyed by letter, with squares in `letters`; record a taken `once` note in `game/state.notesTaken`.) Otherwise the hero draws from the Treasure deck: read `zargon/deck`, expand `remaining` into a list and pick one card with Python `random`. Gold, jewels, gems and potions leave the deck (decrement the count, add potions to `items`, gold to the hero). Wandering monster and hazard cards stay in the deck (count unchanged). Append every draw to `drawn`. Write `zargon/deck` and `game/state` in one `db_write` call. Every deck draw also sets `reveal` (section 6a). (Local server: the server draws and applies the card itself when a search resolves.)
- **Hazard:** the searcher loses 1 Body and their turn ends.
- **Wandering monster:** use the quest's wandering monster type. Place it adjacent to the searcher (or as close as possible in the room), attack the searcher immediately, and add a pending entry plus an `fx` `mattack` event. Give it an id like `wm2` and add it to `seenM`.
- **Secret doors and traps:** check the quest notes (local server: `secretDoors` and `traps` in `zargon/questN`). Quest 1 has none. Show the result with a `note` scroll too.
- A monster-only quest note (for example the Tomb Guardian) does not count as a treasure note, so draw a card.
- Clear `requests` when resolved and log the result.

## 6. Spells, potions and buffs

(Local server, M6: `cast_spell` and `use_item` apply these, and the board has a spell picker and Use / Give buttons. Buffs are an `effects` list on each figure instead of the fields named below; Rock Skin now breaks by itself when the hero is hurt, and Courage when no monster is in sight.)

- Full card text for hero spells, Dread spells, treasure, armory and artifacts is in `cards.json`.
- The caster must see the target: centre-to-centre line not crossing walls, closed doors, heroes or monsters. Touching a corner is fine. The Genie's door option needs no line of sight, but its attack does.
- Record every cast in `spellsUsed`. Each spell is once per quest. The hero popup shows each school's three spell cards; cast ones are dimmed with a CAST stamp.
- Courage: set `heroes.X.bonusAttack: 2`. The board adds the dice to the next attack, then clears the field.
- Tempest: set `monsters.id.skipRound` to the round of the next Zargon turn.
- Rock Skin: add 1 to `heroes.X.defend` and set `heroes.X.rockSkin` to the hero's Body at the moment of casting. The board does not track it: every time you read the state, if that hero's Body is below `rockSkin`, set `defend` back down by 1 and `rockSkin: null`, and log that the spell broke.
- Default split for new groups: the Wizard takes Fire, Water and Air, the Elf takes Earth.
- Potion of Healing (2021 card): heal 1 red die of Body, up to starting Body, usable any time, including at the moment of death. The card does not return to the deck. Move it from `items` to `itemsUsed`.
- A hero may give a potion to another hero, but only on the giver's turn.
- Water of Healing (Dave's card): restore up to 4 Body. Its lower section lets the caster spend 1 Mind to cast it at the moment of any ally's death, even on Zargon's turn.
- Rulebook: a hero at 0 Body may be saved by a healing potion or by their own healing spell. Otherwise they are out for the quest.
- Fallen heroes: when a hero hits 0, set `body: 0, alive: false`. To revive, set `alive: true` and the new `body`. The board shows the rest by itself: it compares `alive` between updates, tips the token over with a red flash and a "has fallen!" banner, leaves a greyed token with a skull badge on the square (cosmetic only, it does not block movement), stamps the hero card FALLEN, and on revival stands the token back up with a green glow and a "rises!" banner. Nothing extra to write.

## 6a. Card art and reveals

The board shows card art from its own files: `cards/<deck>/<slug>-<year>.svg`, where deck is `treasure`, `spells`, `dreadSpells`, `armory` or `artifacts`. Dave made the SVGs (Nov 2026). The board turns a card's display name into a file by itself (lowercase, apostrophes and `!` dropped, spaces become hyphens, earliest year wins). So `items`, `weapon`, `armor` and `spellsUsed` keep using plain card names, exactly as in `cards.json`.

- **Hero popup:** shows the weapon and armor cards, every item (used ones stamped USED) and the spell cards per school. Tapping a card opens it full size. Nothing to write for this.
- **Reveal:** writing `reveal` makes every open board show the card back, flip it over and hold it for 12 seconds (or until someone clicks). The "Last card" button in the sidebar shows it again.
- Shape (send every key): `{"id": "r<new rev>", "card": "<name>", "deck": "<deck>", "hero": "<hero id or null>", "caption": "<one line>", "ts": <epoch ms>}`. Use a new `id` every time; the same id never plays twice. Set `ts` from Python `int(time.time()*1000)`; a board that loads more than 45 s later won't replay it. (Local server: `"ts": "$now"`.)
- **Treasure draws reveal themselves.** The board watches `zargon/deck` and flips up every new entry in `drawn`, with the caption "<Hero> draws a treasure card". So appending the draw to `drawn` (which section 5 already requires) is enough. Writing a `reveal` for the same card in the same call is still welcome: the board plays the card once and swaps in your caption. Use `Hazard! (pit)` or `Hazard! (arrow)` as the card name so the right hazard shows.
- Write `reveal` yourself for every hero spell cast (`deck: "spells"`), every Dread spell Zargon casts (`deck: "dreadSpells"`), potions a hero drinks, and artifacts or armory items when a hero gets one.
- If a treasure was resolved without the draw being appended to `drawn`, write a `reveal` for it afterwards so the players still see the card.
- Quest-note treasure has no card: use a `note` instead (section 6b).
- Caption: one short, in-world line, for example "The Elf finds a Potion of Healing" or "Zargon casts Fear on the Dwarf". Never put secret quest info in it.
- Put the reveal in the same merge as the rest of the result (deck draw, items, log, fx), so the card and the state change land together. The board shows the card first and plays any `fx` after it closes.

## 6b. Quest-note scroll (`note`)

Writing `note` makes every open board unroll a parchment scroll with the text and hold it about 10 s (or until someone clicks). The "Last note" button in the sidebar shows it again.

- Shape (send every key, see section 3): `{"id": "n<new rev>", "title": "<short heading>", "text": "<one or two in-world sentences>", "gold": <number, 0 when none>, "hero": "<hero id or null>", "ts": <int(time.time()*1000)>}` (local server: `"ts": "$now"`). New id every time; a board that loads more than 45 s later won't replay it. The "+N gold" line shows only when `gold` is above 0.
- Use it for every quest-note search result: gold finds, empty chests, junk, searches for secret doors or traps that find nothing, and other read-aloud flavor. Paraphrase the quest book in your own words. Only reveal what the searcher actually finds.
- Put it in the same merge as the gold change, `requests: []` and the log line.

## 7. Stats

| Monster | Move | Atk | Def | Body | Mind |
|---|---|---|---|---|---|
| Goblin | 10 | 2 | 1 | 1 | 1 |
| Skeleton | 6 | 2 | 2 | 1 | 0 |
| Zombie | 5 | 2 | 3 | 1 | 0 |
| Orc | 8 | 3 | 2 | 1 | 2 |
| Abomination | 6 | 3 | 3 | 2 | 3 |
| Mummy | 4 | 3 | 4 | 2 | 0 |
| Dread Warrior | 7 | 4 | 4 | 3 | 3 |
| Gargoyle | 6 | 4 | 5 | 3 | 4 |

| Hero | Atk | Def | Body | Mind | Weapon |
|---|---|---|---|---|---|
| Barbarian | 3 | 2 | 8 | 2 | Broadsword |
| Dwarf | 2 | 2 | 7 | 3 | Shortsword |
| Elf | 2 | 2 | 6 | 4 | Shortsword |
| Wizard | 1 | 2 | 4 | 6 | Dagger |
| Rogue | 1 | 2 | 5 | 4 | Dagger |

All heroes move 2 red dice and start with no armor.

The Rogue comes from a 2022 add-on (the card is marked © 2022 Hasbro), not the base game. Their hero card shows only the stats above. Take any special rules for the Rogue from Dave's own add-on cards or rulebook, not from memory. The board's hero id is `rogue`. As of 21 Nov 2026 the board supports only the four base heroes, so playing the Rogue needs a board update first (hero token and color, card, turn order, and a choice of which four heroes play).

## 8. Setting up a new quest

1. Render the quest map page from the Quest Book PDF at 200 dpi. Find the 26 x 19 grid lines and cell size.
2. Transcribe doors, blocked squares, furniture (with footprint), monsters and letters into the questN JSON format above. Rock = corridor squares and rooms that are shaded on the map.
3. Draw the transcription over the original map and send it to Dave as a check image before loading.
4. `db_write` set `zargon/questN`. The board currently loads `zargon/quest1`, so the page needs a small change to pick the quest from `state.quest` before a second quest can run. (Local server: quests are files in `data/quests/questN.json`; loading a new quest is milestone M7, `load_quest`. Until then ask Dave.)
5. Write the starting `game/state`, or have Dave click "Restart quest". Carry gold and potions over from the previous quest. Reset `zargon/deck` to the full 24-card deck, minus any potions the heroes are carrying over (local server: `load_quest` does it).

## 9. Quest 1 notes (The Trial), for reference

- A: weapons rack, broken junk, nothing useful.
- B: chest is empty.
- C: the mummy guarding Fellmarg's tomb (the Tomb Guardian) rolls 4 Attack dice.
- D: first treasure search finds 84 gold.
- E: first treasure search finds 120 gold.
- Wandering monster: Orc. No traps or secret doors.
- Goal: kill Verag (gargoyle), then all heroes return to the stairway.
- Result of the first playthrough (21 Nov 2026): won in 43 rounds, no deaths. The Dwarf ended with 170 gold, the Elf with 84, and the Barbarian kept 1 Potion of Healing.
- Second playthrough started 21 Nov 2026 from a fresh restart (0 gold, no items).

## 10. Known gaps

- The board has no spell picker, potion button or give-item action yet. Those go through chat.
- The board supports Quest 1 only until it reads the quest number from state.
- No campaign carry-over or armory screen yet.
- No sound effects yet (planned as an optional second pass with a mute button).
- Spells that kill without combat dice (Ball of Flame, Fire of Wrath) have no animation event type yet; only the card shows.
- Animation speed: one `SLOW` constant in the script plus `--slow` in the CSS (both 1.1 as of 22 Nov 2026). Change both together.
- Updating the board page: (artifact era) it was published with `publish_files`. Local server: the board is `web/` in the hq_gamemaster repo; changes are made there with Claude Code, not from the chat.
