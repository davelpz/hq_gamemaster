# Project and code review, 9 December 2026

A review of the whole project before the opening-screens work (#66 to #71) begins: the Python server and rules
(about 8,000 lines), the board's JavaScript (about 4,500), tests (about 7,000), scripts and docs. Each finding
says where it is, why it matters, and what I would do. Findings marked **verified** were reproduced; the rest
come from reading the code.

## The short version

The core is in good shape. The rules are pure functions with good tests, content is data, the board computes
no rules, secrets have tests that guard them, and saves have ordered migrations. The refactoring round of
30 November (#1 to #13) holds up well.

The debt is now mostly in **the layer that writes to the store**. There are six slightly different copies of
"load the state, change it, run the after-action checks, stamp it, store it", and they have drifted apart.
That causes one real bug and two latent ones. #66 (save slots) rewrites exactly this layer, so it should be
cleaned up first.

Recommended before #66:

1. Fix the frozen-board bug (H1). Small.
2. One write path for every change to the game (H2, H3, M4, M5). Medium. #66 needs it anyway.
3. Type the quest map (M3). Medium. #66 adds sets on top of it.
4. CI and a test marker for the slow browser tests (M9). Small.

The browser-side content that would break with expansions (M7) belongs inside #66 itself.

## High: bugs

### H1. A server error during an action freezes the board until a reload (verified)

- **Server:** `hqgm/server.py` `handle()` catches only `Illegal` and `VersionConflict` around `actions.act`.
  Anything else escapes and closes the WebSocket. I sent `{"action": "step", "to": ["a", 1]}` to a test app:
  `int("a")` in `actions._xy` raised `ValueError` and the socket died with a traceback.
- **Board:** `web/js/hqdb.js` reconnects on close but never rejects the requests that were waiting for an
  answer, so the `await act(...)` in `turn.js` never returns. `ui.busy` stays true, and every button stays
  dead until the page is reloaded.
- A malformed argument is unlikely from our own board, but any unexpected exception in the rules (a
  `KeyError` from an old save, for example) does the same thing in the middle of a real game.
- **Fix:**
  - `handle()` catches `Exception`, logs it, and replies `{"op": "err", "code": "server-error"}`.
  - `hqdb.js` rejects everything waiting when the socket closes.
  - Add a test for each.

### H2. The after-action checks run differently depending on who made the change

After a change, three checks should run: quest notes whose `when` came true (`events.check`), the round rule
(`turns.settle`), and won or lost (`ending.check`). Each write path runs a different subset:

| Path | events.check | turns.settle | ending.check |
|---|---|---|---|
| Board actions (`actions.apply_action`) | yes | yes | yes |
| Zargon tools (`zargon._mutate`) | yes | only inside `zargon_turn` and `gm_adjust` | yes |
| Claude's `resolve_request` (`zargon.resolve_request`) | no | no | no |
| `write_doc` (`mcp_tools._stamp_state`) | no | yes | no |

- **Example:** Claude resolves a search ruling with a wandering monster that kills the last hero standing.
  The server doesn't notice the quest is lost until something else writes.
- Today this path only handles rulings, questions and old saves, so it's rare. But it's the kind of drift
  that produced the "Type go in Claude" bug on 9 Dec.
- **Fix:** one `rules.after_change(state, quest, fx)` that every write path calls.

### H3. Changes that touch two documents aren't all-or-nothing

Several actions write more than one document, one after another:

| Action | Writes, in order | Code |
|---|---|---|
| A treasure search | deck, then game/state | `actions.act`, `zargon.resolve_request` |
| Starting a quest | deck, then campaign, then game/state | `zargon.load_quest` |
| The board's restart | deck, then game/state | `actions.act` |
| Ending a quest | campaign, then game/state | `zargon.end_quest` |
| Escape | game/state, then the quest map (with no version check) | `zargon.cast_spell` |

The last write checks the version. If another write landed in between (the board and Claude at the same
moment), only the last write fails, and the earlier ones stay. For example, a Treasure card ends up drawn
that no hero received, or a fresh deck sits beside the old game.

- **Likelihood:** low at a table of one, but the store awaits between the writes, so it can happen.
- **Fix:** a `store.transaction()`: check every version first, apply all the writes under the lock, save
  once, then notify. Save slots (#66) need the same thing to switch campaigns safely.

## Medium: design debt

### M4. Six copies of the write boilerplate, in a module that shares its name with another

- **The copies:** the same stamp-and-store routine (`rev = old + 1`, `by`, `if_version`, turn a
  `VersionConflict` into an error) appears six times:
  1. `actions.act`
  2. `actions._armory`
  3. `zargon._mutate`
  4. `zargon.resolve_request` (a hand copy of `_mutate`)
  5. `zargon.end_quest`
  6. `zargon.load_quest`
- **The name:** `hqgm/zargon.py` (the tool layer over the store) and `hqgm/rules/zargon.py` (the rules) are
  easy to mix up. Its docstring also names `hqgm.rules.movement`.
- **Fix:**
  - One `commit(store, fn, docs=...)` built on H3's transaction.
  - Rename `hqgm/zargon.py` to something like `hqgm/gm_tools.py`.
  - Together with H2 and H3, this becomes one refactor: "one write path".

### M5. Two copies of starting a quest

The sequence new state, then campaign kit, then a deck minus the carried potions appears in two places:
`zargon.load_quest` (Claude) and the `new_game` branch of `actions.act` (the board's restart). #68 and #69
add a third caller, the screens. Extract `start_quest(store, n, campaign, force)` before that happens.

### M3. The quest map has no type

- `GameState` and `Campaign` are TypedDicts that mypy checks.
- The quest map isn't: 84 function signatures take `quest: dict[str, Any]`, and every field is read with
  `.get()` by name.
- `hqgm/quests.py` `validate()` already knows the shape.
- A `Quest` TypedDict in `schema.py` would catch misspelled fields, and give #66 a typed place to add which
  set a quest belongs to.

### M1. Options and intents decide legality separately

- **The split:**
  - `rules/options.py` works out what the board offers: `hero_reach`, `jumps`, `disarmable`, `attacks`.
  - The intents re-check when the action arrives: `intents.step`, `traps.jump`, `traps.disarm`,
    `combat.attack`.
- **The cost:** they're written separately, and they drift. The 9 Dec jump bug was this: the options
  offered a jump that `traps.jump` refused.
- **The pattern that works:** #62 shares one function, `figures.search_refusal`, between the two.
- **Fix:** do the same for jump, disarm and door opening, which are short. Movement is bigger, because the
  options search over many squares and the intent checks a single step; a shared "may this step be taken"
  function would cover both.

### M2. "What blocks a square" is worked out in several places

These all build similar sets of blocked squares from rock, `blocked`, furniture, rubble and figures, each a
little differently:
- `figures.py`: the step check near line 190, and `static_blockers`
- `options._public_blocked`
- `options._public_sight`
- `movement._monster_bfs`

The differences are mostly on purpose: what the heroes know versus the full map. Even so, it's the next
place a rule change could land in one copy but not another. Fix: one function in `figures.py` with
`public: bool`.

### M6. The 3D board is a 2,130-line module

- **The module:** `web/js/board3d/board3d.js` holds about 60 module-level variables and covers textures,
  dungeon building, room dressing, figures and models, camera, animation, picking and portraits.
- **The split:** its section comments already mark where to cut. Split it the way #8 split `board.js`: a
  shared state object plus `dungeon.js`, `dressing.js`, `figures.js`, `camera.js`, `anim.js`, `pick.js`.
- **Layout copies:** it also holds a third copy of the board layout (`ROOMS`, `REGION`, `isWallEdge`),
  beside `web/js/board/core.js` and `hqgm/board.py`. It could import the one in `core.js`. The server
  could also send the layout once, the way `/api/roster` sends heroes.
- **Priority:** not urgent; best done before #58 (atmosphere), which works inside this file.

### M7. Base-game content hard-coded in the browser (expansions will break it)

- `web/js/board/cards.js` `CARD_FILES`: a hand-kept list of 90 card picture files, duplicating
  `data/cards.json`. A new card means editing both.
- `web/js/board3d/board3d.js:139`: `facing = { barbarian: 2, dwarf: 2, elf: 2, wizard: 2 }`. Line 1514 falls
  back to `"barbarian"`.
- `web/js/board/armory.js:10`: the armory opens on `"barbarian"`, which may not be in a custom party.
- `hqgm/cards.py` `in_play()`: "2021 base game only". `/api/armory` relies on it.

**Fix:** handle these inside #66. The server serves the card list per enabled set; facing comes from
`models.json`; the armory opens on the first hero of the party.

### M8. Two sets of instructions for Claude, one of them stale

- **The MCP copy:** `hqgm/mcp_tools.py` `INSTRUCTIONS` (shown to every MCP client) still says "Searches:
  get_situation, then resolve_request". That stopped being true on 8 Dec.
- **The project copy:** `docs/ZARGON_PROJECT_INSTRUCTIONS.md` is the one kept up to date.
- **The docstring:** the module docstring still describes M1's "compat tools" as the plan.
- **Fix:** cut `INSTRUCTIONS` down to a few lines that point at the project instructions, or generate both
  from one source. Add a test that fails if the two disagree on the list of tools.

### M9. No CI, slow browser tests by default, partial type checking

- **No CI:** nothing runs on GitHub. Every check depends on my running it locally before a commit.
- **Slow by default:** a plain `pytest` includes `test_ui_smoke.py`. That's 31 browser tests taking 3 to 10
  minutes, and they fail when the machine is busy, as they did twice on 9 Dec while your game server was
  running.
- **Partial mypy:** it checks the rules but not `server.py`, `store.py`, `zargon.py`, `mcp_tools.py`,
  `backups.py`, `deck.py` or `dice.py`. That's the layer H1 to H3 are in.
- **Fix:**
  - A GitHub Actions workflow running ruff, mypy and the non-browser tests on every pull request.
  - A `ui` pytest marker, so `pytest -m "not ui"` is the quick run.
  - Extend mypy to the remaining modules once M4 has shrunk them.

## Low: tidy-ups

- **L1. Dead code:**
  - `server.handle()`'s `set`/`merge` branch: browsers can't write anything since M4, and
    `BROWSER_WRITABLE` is empty.
  - The `actions.ACTIONS` alias, kept "as before the registry".
  - `roster.hero_ids()`: never called.
- **L2. Stale docs:**
  - `hqgm/rules/__init__.py` describes 3 modules; there are 20.
  - The M7 status line in `docs/MILESTONES.md` still says "in progress, 24 Nov 2026".
- **L3.** `store._notify()` swallows listener errors without logging them. A failing backup listener would
  stop making backups without anyone noticing.
- **L4.** The save keeps every quest map ever loaded (`zargon/quest1` to `quest6` are all in your
  `session.json`). It's harmless (64 KB), but save slots are the time to keep only the current one.
- **L5. Long functions** worth splitting when next touched:
  - `search.resolve_request` (137 lines; one branch per kind of search)
  - `rules/zargon.zargon_turn` (128)
  - `rules/zargon.gm_adjust` (108)
  - `quests._check_events` (132)

  `build_mcp` (269) is a list of thin tool wrappers and is fine.
- **L6.** My own #62 left an awkward fallback in `intents.request`: with no quest map, every monster counts
  as visible. `intents.monster_in_sight` already exists beside it. Fold the two together.
- **L7.** `write_json_atomic` retries with `time.sleep`, which blocks the event loop for up to half a second
  while Windows holds the save file. It's rare and short, so leave it unless it shows up in play.

## What is working well (keep doing it)

- Rules as pure functions over plain dicts, with 678 fast tests (10 seconds) and a golden replay of a whole
  game.
- Registries instead of if/elif chains: actions, items, spells, quest events.
- Content as data: heroes, monsters, cards, quests and voices.
- `S.options`: the board draws what the server allows.
- Secrets guarded by tests on every path to the browser.
- Ordered save migrations with a schema version.
- Thorough comments that say why. The docs are long but current, apart from L2 and M8.
- Measured, nothing needs work: a save is 64 KB and writes in under a millisecond; working out the options
  takes 0.15 ms.

## GitHub issues (label `refactor`, filed 9 Dec 2026)

| Issue | Covers | Size | When |
|---|---|---|---|
| #72 Frozen board after a server error | H1 | Small | Now |
| #73 One write path: transactions, one after-change pipeline, one start_quest | H2, H3, M4, M5 | Medium | Before #66 |
| #74 Type the quest map | M3 | Medium | Before #66 |
| #75 CI, `ui` marker, wider mypy | M9 | Small | Before #66 |
| #76 Share legality checks between options and intents; one blocked-squares helper | M1, M2 | Medium | Any time |
| #77 Split board3d.js | M6 | Medium | Before #58 |
| #78 One source for Claude's instructions | M8 | Small | Any time |
| #79 Tidy-ups | L1 to L6 | Small | With whichever of the above touches the file |
| Comment on #66: browser content per enabled set | M7 | Small | During #66 |
