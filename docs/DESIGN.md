# HeroQuest Game Master: Design

Version 0.1, 23 Nov 2026. Read REQUIREMENTS.md first. MILESTONES.md says what to build in which order.

## 1. Big picture

```
 +-------------------+        WebSocket /ws         +-------------------------------------------+
 | Browser tab(s)    | <--------------------------> |  hqgm  (one Python process, one event loop) |
 | web/index.html    |   docs pushed on change      |                                           |
 | board.js, hqdb.js |   intents / writes           |   FastAPI app                             |
 +-------------------+                              |    /            static board (web/)       |
                                                    |    /ws          browser protocol           |
 +-------------------+   stdio     +------------+   |    /mcp         MCP Streamable HTTP        |
 | Claude Desktop    | ----------> | mcp-remote | ->|    /api/health                             |
 | (Dave types "ZT") |             |  (relay)   |   |                                           |
 +-------------------+             +------------+   |   DocStore  (game/state, zargon/*)        |
 +-------------------+   http transport             |   rules/    (geometry, reveals, intents)  |
 | Claude Code (dev) | -----------------------------|   saves/campaigns/<slot>/session.json     |
 +-------------------+                              +-------------------------------------------+
```

Principles:

1. **The server is the single source of truth.** Browsers and Claude both change the game through it.
   Since M4 both go through the same rules code (`hqgm/actions.py` -> `hqgm/rules/`), so they can never
   disagree. The browser only renders and sends intents.
2. **Claude does judgment, code does mechanics.** Legal moves, dice, reveals and bookkeeping are code.
   Monster tactics, narration, quest-note wording and odd rule calls are Claude.
3. **Incremental port.** M1 keeps the artifact's data model and lets the ported board keep its own
   rules, so the table is playable on day one. Later milestones move logic into Python one area at a time.
4. **Secrets stay on the server.** Since M3 the browser never receives the quest map; reveals are
   computed on the server and only what the heroes see is written to `game/state`.

## 2. Repository layout

```
hq_gamemaster/
  README.md                 quick start
  CLAUDE.md                 rules for Claude Code working in this repo
  pyproject.toml
  config/claude_desktop_config.example.json         Claude Desktop via npx mcp-remote
  config/claude_desktop_config.relay.example.json   Claude Desktop via python -m hqgm.relay (no Node)
  data/
    cards.json              all card text (treasure, spells, dreadSpells, armory, artifacts)
    voices.json             the spoken voices (story, callout, zargon) and name respellings (section 3.2)
    tts/                    Kokoro model files (scripts/get_voice.py) and the clip cache (git-ignored)
    quests/quest1.json      PRIVATE quest map + quest notes (The Trial)
  docs/
    REQUIREMENTS.md  DESIGN.md  MILESTONES.md
    ZARGON_PROJECT_INSTRUCTIONS.md   paste into the claude.ai Project when switching to MCP mode
    reference/heroquest-gm-reference.md   the artifact-era GM reference (schema + procedures)
  hqgm/
    __main__.py             CLI: python -m hqgm [--port] [--open] [--save]
    server.py               FastAPI app, WebSocket hub, browser access rules, seeding
    store.py                DocStore: versioned JSON docs, deep merge, listeners, persistence
    mcp_tools.py            MCP server and tools
    dice.py                 combat and red dice (SystemRandom)
    deck.py                 treasure deck
    auto_zargon.py          plays Zargon's turn by itself when the campaign says so (section 10)
    phones.py               who plays from a phone (presence) and the join address's QR code (section 3.3)
    editor.py               the quest editor's quest list and quest files, and who may open it (section 3.4)
    zargon_voice.py         when Claude is asked for Zargon's words, how long the table waits, his notebook
    mind.py                 the request to the Claude API; the only module that knows the SDK or a model id
    backups.py              round backups in the save's history/, --restore
slots.py                campaign save slots: saves/campaigns.json + saves/campaigns/<slug>/ (#66)
sets.py                 game sets (data/sets.json): what a campaign turns on, where its quest book is
    relay.py                stdio MCP relay to /mcp for Claude Desktop without Node
    actions.py              the players' actions: REGISTRY, argument parsing (used by /ws act and MCP tools)
    changes.py              the one write path: load, rules, after-change checks, stamp, one transaction;
                            start_quest (section 4.1)
    gm_tools.py             Zargon's checked tools over the store (was zargon.py); mcp_tools.py wraps them
    tts.py                  the server voice: text to WAV with Kokoro, cached (section 3.2)
    version.py              the build running: hqgm.__version__ plus the git commit (/api/version, get_situation)
    board.py                the fixed 26 x 19 board: rooms, regions, edge keys, walls
    roster.py               heroes and monster types from data/heroes.json and data/monsters.json
    migrations.py           save schema versions and the ordered steps that upgrade an old save
    cards.py                card data from data/cards.json: lookups, properties (flag), name normalisation
    rules/                  pure rules (section 7): figures.py and geometry.py at the bottom, then reveal,
                            effects, turns, traps, allies, intents, combat, spells, items, search, zargon;
                            after_change.py on top (events, settle, ending after every change)
  web/
    index.html  favicon.svg  phone.html (the phone controller at /phone, section 3.3)
    editor.html (the quest editor at /editor, section 3.4)
    css/board.css  css/phone.css  css/editor.css
    js/editor/              the quest editor (section 3.4): main.js (the screens, the selection's panel, the keys),
                            map.js (a whole quest as one SVG), tools.js (the map tools and the pointer), edit.js
                            (the changes to a quest and their undo history), rules.js (the quest's text and rules),
                            notes.js (a note's form and the step lists)
    js/hqdb.js              WebSocket client with the artifact db API shape
    js/board/               the board as ES modules (issue #8), loaded with <script type="module" src="js/board/main.js">:
                              core.js   fixed board, names and colors, shared state (S, ui, options), talking to the server
                              turn.js   moving along the server's paths, doors, attacks, requests, defense
                              view.js   dice tray, the board drawing, the side panel and its buttons
                              cards.js  card images and reveals, the quest note scroll
                              cardfiles.js  which picture file shows a card (shared with the phone page)
                              phones.js the Phones button, the join panel (QR code), who plays from a phone
                              voice.js  the voice: story, combat call-outs, Zargon's narration (section 3.2)
                              hero.js   the hero popup (stats, items, spells); armory.js; spells.js (spell picker)
                              aim.js    who a spell or an item can be used on: the list, the words and the marks on
                                        a flat map (shared with the phone); target.js the big screen's bar for it
                              fx.js     combat animation, battle panel, toasts
                              main.js   render(), restart, Escape, boot
                              view3d.js the 3D view over the map and the 3D options (section 3.1)
                              map.js    the 3D HUD's minimap and big map: the board drawn flat (section 3.1)
                            renders, animates, sends intents; draws S.options (no rules)
    js/phone/               the phone controller (section 3.3): main.js (connection, which heroes, which screen,
                              alerts), screens.js (the screens as HTML), art.js (portraits, icons, hearts, dice),
                              alert.js (the flash, synthesised sounds, vibration), turn.js (My turn and its sheets),
                              throw.js (what the dice screens share), defend.js (the Defend screen), attack.js
                              (the Attack screen), dice3d.js (thrown 3D dice, combat and red: the tray, the
                              physics, the landing on the server's roll)
    js/layout.js            the printed board (size, rooms, walls), shared by js/board/ and js/board3d/
    js/board3d/             the 3D view (section 3.1), ES modules (split in issue #77):
                              board3d.js  the entry: init, update(state), build(), the frame loop, debug
                              core.js     shared state (S, opt, facing), renderer, scene, camera, wake()
                              materials.js drawn textures, materials, box/cyl; models.js loading the .glb models
                              dungeon.js  floors, walls, doors, torches, traps, cutaway; furniture.js; dressing.js
                              lights.js   the torch light pool; reveal.js veils and fog edges
                              figures.js  models, standees, facing; anim.js glides and combat effects
                              rigged.js   the rigged heroes: loading, a mixer per figure, play() and its marks
                              camera.js   orbit, follow, shake; pick.js marks, picking, hover; portraits.js
                              aim.js      the targets of a spell: their rings and the dark round them
    vendor/three/           three.js r187 and the add-ons it needs, stored in the repo (README.md there)
    models/                 3D models (.glb): heroes, monster types and named characters; furniture/ and
                            board/ (doors, stairway, traps, wall torch). Made by Dave (image to 3D), then
                            simplified to 3 to 5 MB each; the full-size sources stay in data/ (git-ignored).
                            models.json lists them with their sizes (the 3D view reads it); rigged/ the
                            heroes with a skeleton and animation clips, copied in as made
    cards/<deck>/*.svg      83 card images
    portraits/<id>.webp     a portrait of every figure model, for the phone page (scripts/make_portraits.py)
  scripts/  run.ps1  smoke_mcp.py  shrink_model.py (a source model to web/models/ and models.json)
            make_portraits.py (the phone's portraits, photographed from the models by a running board)
            get_voice.py (download the voice model)  try_voice.py (hear a line in a voice)
  data/     cards.json  heroes.json  monsters.json  quests/questN.json
  tests/    named by topic (test_spells.py, test_search.py, test_hero_actions.py, ...); conftest.py
            (live_server and rig fixtures), rigs.py (shared rules-test helpers), golden/
  saves/    session.json, history/ (git-ignored)
```

## 3. Technology choices

| Concern | Choice | Why |
|---|---|---|
| Language | Python 3.11+ | Official MCP SDK, fast iteration on rules, turn-based so speed is irrelevant |
| Web server | FastAPI + uvicorn[standard] | WebSocket and static files in one asyncio loop |
| MCP | `mcp` SDK 2.x, `MCPServer` | Tools from type hints. Note: v2 renamed FastMCP to `mcp.server.mcpserver.MCPServer` |
| UI | Plain HTML/CSS/JS, SVG board | Ported from the artifact as is, no build step |
| 3D view | three.js r187 (its WebGPU build: `WebGPURenderer` on the WebGL 2 backend), stored in the repo, loaded with an import map | Real 3D (orbit, walls, models) with no bundler; works offline; ready for WebGPU, bloom and GPU particles (issue #135) |
| Persistence | One JSON file, atomic replace | Tiny state, human-readable, easy to hand-edit or diff |
| Dice | `random.SystemRandom` | Not seedable or predictable |
| Tests | pytest, FastAPI TestClient, Playwright for UI smoke | All run headless |

One process, one event loop: the MCP Streamable HTTP route is lifted into the FastAPI router and its
session manager runs inside the app lifespan (`server.py`). No threads, no extra locks.

### 3.1 The view layer: 3D

The map is drawn in 3D over `game/state` (tracking issue #30): drawing only, the rules, the options (`S.options`)
and every intent stay on the server. There was a flat 2D SVG board too, until issue #214 (Dave, 31 Dec 2026:
nobody played in it); the board drawn flat lives on as the HUD's minimap and big map (`map.js`, below).

- **3D**: `js/board3d/` (entry `board3d.js`), a three.js scene; `js/board/view3d.js` loads it and answers its
  clicks. The game screen has no switch or settings panel (Dave, 10 Dec 2026): Menu, the camera buttons and the
  minimap. `render()` hands each new state to it (`update(state)`).
  The big screen needs WebGL 2 (Dave, 31 Dec 2026): without it, or if the 3D view fails to start, a notice stands
  in the board's place (`view3d.js no3d`) and the HUD stays. The phones need none (their own flat map). The browser
  tests that are not about 3D set localStorage `hq.no3d` (tests/ui/conftest.py), so no 3D loads; `start3d()`
  (`go_3d` / `start_3d` in the tests) loads it.
  - Renderer (issue #135, step 2): three.js's `WebGPURenderer` with `forceWebGL: true`, so it draws through WebGL 2
    as before and looks the same; a later step offers real WebGPU behind a setting. The import map's `"three"` is
    `three.webgpu.js` (and `"three/tsl"` the node functions), so the add-ons and every module share one copy. It
    starts asynchronously: `core.js` waits for `renderer.init()` at load. The board, the portrait camera
    (`portraits.js`) and the title screen (`title/stage.js`) all use it. Materials stay the usual
    `MeshStandardMaterial` and the like (the renderer turns each into its node version); the one custom shader,
    the stone statue (`figures.js petrify`), is a node material whose `colorNode` greys the painted colour. It
    draws `THREE.Points` one pixel wide, so points of any size are an instanced sprite with `PointsNodeMaterial`
    (the title's embers). Portraits are read from the canvas in the same task as the drawing (no
    `preserveDrawingBuffer`), and the portrait renderer gives its WebGL context back when it is freed.
  - Monster cards (issue #175, `js/board/monsters.js`): in 3D a rail down the right side that faces the heroes', in 2D
    small cards under the heroes in the sidebar. One card per kind (same type, name and numbers) with a count and, for
    more than 1 Body, hearts for each monster; named monsters first, then the kinds nearest to where the active
    hero's turn began. Pointing at a card marks its monsters on the board (`pointedIds`, drawn by view.js and
    board3d/pick.js), a selected monster lights its card, and the card glows red while that monster attacks or casts
    (fx.js `setAttacker`). A card keeps a monster's Body until the battle panel shows the blow (`ui.heldCards`). A
    click opens a larger card (issue #208): in 3D a drawer beside the rail, level with the clicked card, in 2D a centred
    window; the stats as medallions, each monster's Body as pips with its effects, and a crosshair that picks that one
    on the board. What a kind means for the rules (Undead) comes from data/monsters.json `tags` through /api/roster.
    The card never mentions Dread spells, immunities or the one weapon that harms a monster: the players find out by
    playing. The pictures are the phone's (`web/portraits/`), so the 2D board loads no 3D for them.
  - Numbers and targets (issue #180). Monsters of a kind are numbered left to right once there are two ("Goblin 2",
    monster `n`: `hqgm.rules.figures.number_monsters`, after every change). A monster keeps its number when others die, a
    newcomer gets the next one, and they start over when none of the kind is left. The number is on the figure all the
    time (3D, 2D and the phone's map) and in its name everywhere: `roster.monster_name` on the server, `monsterName` in
    board/core.js, so the cards, the log, the call-outs and Zargon all say "Goblin 2".
    Casting a spell takes two steps, so nobody burns the wrong goblin. Picking the card closes the picker and lights up
    who it can be used on; everything else goes dark and takes no clicks. A click chooses one (gold), and the bar in
    place of the action buttons asks "Ball of Flame on Goblin 2?". Nothing is spent until Cast it (or Enter); Cancel or
    Escape goes back, and a refusal shows in the bar. Who is offered is `targets` on each spell and item in `S.options`
    (`options.card_targets`: {monsters, heroes, doors}, by line of sight for a card with `lineOfSight`, and by the card's
    `vs`, `notVs` and `beside` in cards.json). An immune monster lights up like any other: the players find that out by
    playing. Heroes can share a square, so they are buttons in the bar too. Holy Water and the Rod of Telekinesis are
    aimed the same way. A normal attack stays one click on the monster.
  - Game HUD (issue #57): in 3D the canvas fills the window and the sidebar's parts float over it (board.css,
    "Game HUD"; `js/board/hud.js`): the heroes as a portrait rail on the left with Zargon's card under them
    (lit on his turn), the dice beside the rail, the turn banner at the top centre (it sweeps in when the
    turn changes), an icon action bar at the bottom centre showing only what can be done now, the quest
    title and view buttons top right, and the log as a drawer bottom right (Log, or L). Same elements and
    ids as the 2D sidebar; the `hud-*` wrappers are `display: contents` in 2D, so the sidebar is unchanged.
  - HUD frames (issue #200): the parts sit in game frames rather than web boxes (board.css, "Game HUD frames"):
    forged-iron plates with corner rivets (dice, action bar, log), arched portrait frames (gold for the active
    hero), Zargon as a round medallion, shield-shaped monster cards, the quest title on a parchment plaque, the
    turn banner and the middle call-out as gold lettering with no box, and a vignette over the board's edges.
    A hero card shows Body as red pips and Mind as blue diamonds, one per point up to the maximum (a lost point
    stays as an empty pip, and flashes white as it goes: `vitalsHtml` in view.js remembers the loss across
    re-renders), with Attack and Defend as round badges on the portrait's corners (gold when a bonus applies).
    The actions are a hotbar: square iron slots with the key in the corner and a caption (a short one for the long
    labels, view.js `SHORT`; the full label stays as the tooltip), Roll to move lit gold, and End turn a round red
    button beside the bar (still in #actions, for keys.js). A slot presses down and plays `click` (make_sfx.py).
    Top right, Phones and Menu are round icon buttons and the camera three more (turn left, centre, turn right) with
    their keys under them. The status line shows only when it is not "Synced" (core.js `setStatus` marks it ok).
    The log floats with no plate, hero names in their colours (view.js `heroNames`), and fades after 8 s without a
    new line (`quietLog`); open (L) it is a parchment drawer. In a narrow window the dice tray stays under the banner.
    Drawn cursors in 3D (`web/img/cursor-*.svg`): a steel gauntlet, a gold one over what can be clicked, a sword
    over a monster (pick.js sets the canvas's `data-cur`; it also clears the cursor OrbitControls writes on it). A
    hero's Attack or Defend badge and the round pop when they change; monster cards count Body in the same red pips.
  - Minimap and big map (issue #214, map.js): in 3D the top-right corner is a round map in a gold ring, the board
    drawn flat (`drawMap`: what the 2D board drew, in dark stone and gold, without its clicks) around the spot the
    camera looks at, one square past the board's edge at most, with a dotted wedge for what the camera sees (board3d.js
    `viewShape`, where the screen's corners meet the floor). The map stays north-up; the wedge turns. Menu, Phones and
    the camera buttons sit on the ring's arc, the quest's plaque under it, the monster rail under that. A click or M
    opens the big map in the game's frame: drag, scroll to zoom, "Centre on" the active hero, "What the heroes have
    seen", the heroes and monsters in sight listed beside it. A click on a square glides the camera there (camera.js
    `lookAt`), and follow leaves it there until the active hero moves or the turn changes. Only what the browser was
    sent is drawn: the fog covers what the heroes have not seen.
  - Hero window (issue #206, hero.js): a drawer that opens beside the rail in 3D, its pointer at the clicked card
    (which glows, `peek`), the board in view behind it; a centred window in 2D. Stats as pips and medallions, then
    tabs: Gear (the portrait between six slots filled from each card's `slot`: S.options `heroes[id].armor`, built by
    options.py `armor_slots`, and the worn artifacts, `items[i].worn`; extra weapons or rings as small slots, the chosen
    card shown below with Give, Use or Put on), Items (what is carried) and Spells (casters). No rules in the board:
    the weapon for an attack is still picked on the action bar.
  - Portraits: photographed from each figure's 3D model when it loads (`portrait(id)` in board3d/portraits.js, a small
    second renderer, front view, head and shoulders; `models.json` may tune the frame per figure with
    `"portrait": {"from", "to", "dx"}`), kept in `ui.portraits`. Zargon's card uses a `zargon` figure model
    when there is one, else a hooded shape drawn in hud.js.
  - Game feel (issue #59): a hit figure glows red for a moment, a big blow (2+ Body, a kill, a hero falling)
    shakes the camera, and the camera glides to the hero whose turn it is and keeps them in view as they
    walk (Settings: "Camera follows the action"; only the spot looked at moves, never while the player drags).
- **Sound effects** (issue #59, `js/board/sfx.js`, both views): dice, swings and shots, hits, blocks, a monster
  slain, a hero falling, footsteps, doors and traps, played through Web Audio at the moments the battle panel
  and the scrolls already show (a step and a door are noticed as changes in game/state). The clips in
  `web/sounds/` are made by `scripts/make_sfx.py` (synthesised, so they are ours); any can be replaced by a
  recorded CC0 clip of the same name, and a missing one is silent. The Effects button beside the voice button
  steps Off, Low, Medium, High (localStorage `hq.sfx`).
  - Loaded with a dynamic import, so the page and the HUD are up before three.js and the models.
  - Layers: the dungeon (floor, walls, doors, furniture, traps, torches) is rebuilt only when what it draws
    from changes (the fog, doors, furniture, traps, options); the figures on every update.
  - Frame loop: every frame while something moves (the camera, cutaway walls), about 11 a second otherwise
    (torch flicker), none while hidden.
  - Remembered per browser (`localStorage`): the camera (`hq.camera3d`) and the settings (`hq.settings3d`).
  - Settings (phase 8): a panel under the view bar (the Settings button, 3D only). Graphics (below), walls
    (cutaway, full height, low), camera speed (slow, normal, fast: the orbit, zoom and pan speeds) and
    torchlight on or off. Each applies at once (`setGraphics`, `setOption`).
  - Models are data: `web/models/models.json` lists every figure model (by hero id, monster type, ally id or
    a named monster's name, with its height in squares), every furniture model (height and how it fits its
    squares) and the board pieces. The 3D view reads it at start; anything without a model is drawn simply
    in code (a lettered stand-in, a box). `scripts/shrink_model.py` turns a source model into a game-ready
    one and lists it (CLAUDE.md, "Adding a 3D model"); `tests/test_server.py` checks every hero, monster
    type and quest furniture type has one.
  - Asset licences: three.js is MIT (`web/vendor/three/LICENSE`). Every model and the Barbarian's pictures
    were made by Dave (image-to-3D, from his own prompts and pictures), not copied from the game's
    miniatures or artwork. The floor and wall textures are pictures Dave made too
    (`web/models/textures/`: room floor, corridor floor, wall, each tiling seamlessly); the room picture
    covers 2 by 2 squares and the corridor one 4 by 4, so the stones run on across squares, with a groove
    painted at each square's edge. The textures drawn in code stay as the Settings screen's "Simple" choice
    and until the pictures load.
  - Room dressing (`models.json` "decor", `web/models/decor/`): a seen room with no furniture gets one or two
    hangings on its walls (banner, chains, crossed weapons; never on a door, a torch's wall or beside a
    door) and, in about half of them, a heap of skulls in a corner. The choice is seeded from the room's
    letter, so it is the same every time and on every computer. Only for show: it is not in game/state,
    blocks nothing, and goes when furniture is in the room.
  - Playing from 3D (phase 3, issue #24): with `update(state, {interactive, selected})` the 3D view draws what
    `S.options.turn` offers (gold move tiles with the path on hover, blue jump landings, a glow on doors that
    can be opened, a red ring under monsters in reach, a gold ring under the selected one) and reports clicks
    to the page (`onPick`). `view3d.js` answers with the same calls the 2D board makes (`moveHero`,
    `moveAlly`, the `jump` intent, `openDoor`, selecting a monster for the attack buttons). Clicks are tested
    against invisible proxies (a cylinder per figure, the tiles, a box per openable door), not the models.
  - Animation (phase 5, issue #26): a figure whose square changed glides there (a hop for longer jumps).
    `zargon_turn` records each monster's move as an fx `move` event (`a`, `to`, and `path`, the squares it
    stepped through, sent only when every square is explored, so the route gives nothing of the hidden map
    away). `js/board/fx.js` plays fx events in order: a move walks the monster in 3D (no battle panel), then
    its attack. The 2D board effects (lunge, flash, floating number, burst) call their 3D versions
    (`view3d.js fx3d`) at the same moments, plus a bolt for ranged attacks; a monster is held on its old
    square until its move plays and a slain one stays until its burst. Heroes topple when they fall and stand
    when they rise. Durations follow `SLOW` (core.js `T`); reduced motion turns the movement off.
    Strikes (issue #195): the models have no skeleton, so the whole miniature acts out a blow (`board3d/moves.js`:
    tables of poses, each a step toward the target, a tip, a twist and a lift, played around the figure's base so
    it ends on its square, upright). A melee attacker strikes in its style, `a.swing` on the attack event: chop
    (rear back, come down hard), slash (turn away, turn through) or thrust (settle back, a long jab), with a slash
    arc in the air as the blow lands. The server takes the style from the weapon card in hand (`swing` in
    data/cards.json; bare hands and a card without one: slash) or the monster's type (`swing` in
    data/monsters.json; `figures.striker`). The one hit jolts back (recoil), one that blocks leans into it (brace):
    `fx.js` passes the attacker with the red or green ring. A look only: no rule reads `swing`.
    Shots and casts (#195 phase 2): a ranged attacker draws and kicks back (shoot) or rears back and swings
    forward (throw: `a.thrown`, set by `combat` for a thrown dagger or handaxe), and the bolt leaves at the
    release. A caster rises and leans toward the target as a glow grows at its feet, in the colour of the spell's
    school (`school` on the spell event, from data/cards.json; Zargon's Dread spells glow purple); not the Genie,
    who has his own, nor Escape. With reduced motion only the glow shows.
    Rigged heroes (28 Dec 2026): the four base heroes have rigged models with a skeleton and clips (idle, attack,
    hit, and cast for the Elf and the Wizard), in `web/models/rigged/` and models.json `rigged`, all at one shared
    `riggedScale`. `board3d/rigged.js` loads and caches them, keeps one live copy per figure across rebuilds
    (SkeletonUtils.clone) with its own AnimationMixer stepped every frame, and plays clips through a controller:
    `play(name)` returns a promise, and the marks that matter call back from the clip's own time (attack: impact at
    0.70 s; cast: release at 0.80 s). One-shots play once and blend back to idle from its start; idle starts at a
    random time on first load. The copy sits inside the figure's "model" wrapper, so placing, facing, slides and
    the whole-figure rock move the group and never the bones. A rigged attacker plays its attack clip instead of
    the whole-figure strike, and fx.js shows the hit (ring, sound, number, shake) at its impact (`showAttack`
    `blow`), else 220 ms after the lunge as before; a hero who takes damage plays hit with the recoil (not on a
    monster's skulls before the Defend roll: `fxFlash` `wounded`); a rigged caster plays cast and the spell's fire
    leaves at its release (`castBy` resolves then). A timer backs every mark, so nothing waits on an animation that
    cannot play (the view hidden mid-clip); a missing file or clip logs a warning and the plain model is used. While
    a rigged hero is on the board the view draws every frame (about 30 a second in light graphics) and refreshes
    the shadows in full graphics. Display only: no rule, state or tool reads it.
  - Nothing tells an outcome before its animation (12 Dec 2026). A hero being struck is drawn as they were
    (`ui.heldHeroes`: Body, still standing) until the battle panel shows the Defend result, in the portraits,
    the 2D tokens and the 3D figures alike (`core.js shownHero` / `shownState`); the "has fallen" banner and the
    fall come then. Quest scrolls (`state.note`) and the round and turn banners wait until the battle is over.
    Cards (`state.reveal`) do not wait: a spell or potion card shows the action, and its attack waits for the
    card instead (`fx.js waitOverlays`).
  - Reveals (phase 4, issue #25): squares newly explored since the last build start under black veils that
    fade in a wave from the active hero (slower for a big reveal such as Quest 2's alarm); a newly revealed
    room's torch warms up as its veil lifts. Where explored floor meets unexplored open floor with no wall
    between, the floor shades off into the dark. Unexplored squares are never drawn. Reduced motion: no veils.
  - Graphics: Full or Light (in Settings; the older `hq.graphics3d` key is still read). Light draws at the
    screen's normal pixel count, uses a 1024 shadow map, lets the models cast no shadows (the walls still do),
    and lights only the 10 torches nearest the camera's target, with more fill light. Point lights come from a
    pool that only grows, so a reveal never changes the number of lights (which made three.js recompile every
    shader and froze the picture).
  - Atmosphere (issue #58, #135 step 3), full graphics only: the dungeon is dark and lit by its torches (`LIGHTING`
    in `lights.js`: less fill and overhead light, stronger torches; light graphics keep the old even light), every
    wall torch has a flame glow (an additive sprite brighter than white, flickering, in `dungeon.js`), and each
    frame goes through three's node post-processing (`post.js`): a bloom on whatever is brighter than white (the
    flames, the fireplace, glowing gems), then a vignette. Light graphics draw straight to the canvas.
    Unexplored squares are never drawn, so unseen rooms are already black until revealed. `b3d.stats()` has
    `flames`, `glow` and `fill` for the tests. With the glow on, `b3d.baseline()` counts the post-processing passes
    in its draw calls too.
  - Particles (issue #135 step 4, `particles.js`): two instanced sprites, "glow" (additive, brighter than white so
    the bloom catches it) and "smoke" (painted over), simulated on the CPU with fixed arrays (budget 4,000 + 1,000
    in full graphics, 400 + 100 in light). Combat: sparks when `fx.flash` shows a hit (red) or a block (green, a
    few white ones), a dust puff and sparks with `fx.burst` (a kill). Spells: a spell whose card has an `fx` (cards.json:
    `fireball`, `fireWrath`, `heal`) sends a "spell" fx event (`spells._spell_event`: caster, target as it stood,
    damage or healing, kill or fall, resist roll; inside `zargon_turn` it joins the turn's events). The board plays
    it like an attack, after the card is closed (Dave, 14 Dec 2026: the card hid the monster falling): `fx.js`
    `playSpell` holds the slain monster and the target hero as they were, plays the fire or light (`fx.spell`
    resolves when it lands), throws the resist dice (`state.dice.fx` keeps the tray from throwing them early),
    then shows the wound, fall or healing. Until then nothing on screen gives the result away (Dave, 15 Dec 2026):
    the target's Body marks, the log after the event's `line` (the "casts" line) and the tray's resist roll wait too
    (`ui.heldMonsters`, `heldLog`, `heldDice` in core.js). Spell fire is orange red (`FIRE` in particles.js): dim, nearly
    pure red particles, since they are added together where they overlap and brighter ones pile up to white. Ambient, full graphics without reduced motion only:
    embers rising from the torch flames and dust drifting in the room lights; they keep the frame loop drawing
    every frame, which light graphics (the laptop) do not pay for. `b3d.stats().particles` counts the live ones.
  - Torch shadows (issue #135 step 5, `lights.js`, `SHADOWS`), full graphics only: the four torches that light the
    active hero's square most cast shadows (point light shadow maps, 1024 pixels a side). They have lights of their own,
    always four, so no shader is rebuilt when they change torches; the shadows fade out, change and fade in. The plan
    said the two nearest: those were often dim corridor torches, and the next room's light shone through the wall. A
    room's light now hangs towards its wall torch (`TORCH_PULL` in `dungeon.js`), so shadows fall away from the flame
    you see. Shadow maps, the overhead light's too and in light graphics as well, are drawn again only when something
    that casts one moved (`staleShadows`), so a still board draws none. Code that moves something which casts a shadow
    outside `build`, `applyAnims`, `updateCutaway`, `updateModels` and `updateStandees` must call it.
    `b3d.stats().shadows` has the redraw count and the casting torches.
  - Fire on the graphics card (issue #135 step 6, `gpufire.js`): on WebGPU in full graphics the two fire spells are
    tens of thousands of particles moved by compute shaders with swirl and turbulence; the page sends only the places
    and the time. Fire of Wrath is a column of 24,000 flames with 3,000 smoke particles; Ball of Flame (107,000) is the
    ball, its trail, the blast, the flames that cling to the target for `BURN` seconds after it, and the smoke.
    `FLIGHT` in `particles.js` sets how slowly the ball flies, `WATCH` how long the fire burns before the resist dice
    are thrown. `WRATH` and `BALL` hold the look, one line per cloud. The flames are painted over each other, not
    added, so thick fire keeps its orange red. The shaders are built at the first full-graphics frame, so the first
    cast does not stall. WebGL 2 and light graphics keep the fire of `particles.js`. `b3d.stats().particles.gpu` counts
    them while they burn. The browser tests run on WebGL 2 and do not cover this look: check it by eye on the table PC.
  - Firelight (issue #135 step 6): in full graphics, on either renderer, both fire spells light the room (`BLAZE` in
    `particles.js`): carried by the ball, a flash as it bursts, a glow while the target burns; up and out with the
    column. It is one lamp (`fireLight` in `lights.js`) that stays in the scene at intensity 0 between spells, so
    casting recompiles nothing. It casts no shadows, so it can reach a little past a wall.
    `b3d.stats().particles.light` is its strength now.
  - Spells that last (issue #146, `magic.js`): Tempest (a whirlwind), Sleep (mist), Rock Skin (stones close on the hero) and
    Courage (a flare of gold). Each has a cast effect, played like the fire through the card's `fx`, and a look that stays on the
    figure until the spell ends: a turning whirlwind, a dim blue figure with mist, cracked grey stone, gold glints circling the weapon
    arm. The look is drawn only from game/state (`effects`, a monster's `skipRound`, so the Rod of Telekinesis gets the whirlwind
    too), and a hero's effects are held back until the animation has played (`ui.heldHeroes`). When Rock Skin ends, the stone
    bursts off. A monster's Tempest and Sleep have sicklier colours. The event's `took` says whether a Sleep held. Looks are
    coated materials kept per material (`coat`), so a step does not rebuild shaders; light graphics and reduced motion draw
    the looks without the drifting mist, dust and glints. Another lasting spell is a `SURFACE`, a `DRIFT` or both, a line in
    `kindsOf`, and its cast effect in `CASTS`. `b3d.stats().looks` lists them.
  - Spells at everybody in their way (issue #146, `storm.js`): Firestorm and Lightning Bolt. Their "spell" event has no target
    but `hits`, one entry per figure struck (`spells._area_event`), and a bolt's `path`, cut off at the first square the heroes
    have not explored (where it stops would show a wall they have not seen). `fx.js` `playAreaSpell` plays the fire or bolt,
    shows the monsters' fate together, then throws each hero's resist dice in turn under the hero's name; the room burns on
    until the last of them (`hold`), and the log waits for all of it. Firestorm on the graphics card is `STORM` in `gpufire.js`:
    85,000 particles that are born again as they die (`loop`), so the fire can last as long as it must. The bolt is two instanced
    meshes of thin rods bent anew every 70 ms (one fading shape with reduced motion); its light gives two strokes, no
    faster flashing.
  - Spells of smoke (issue #146, `smoke.js`): the summonings and Escape. A summoning's event names who was `placed` and the
    `roll`; `fx.js` `playSummon` throws the die, then the monsters, kept out of sight until now (`ui.heldMonsters` as null),
    climb out of the smoke one after the other (`anim.js` `rise`). Escape's event has only the square the caster left
    (`spells._smoke_event`), never where it went. If that is a room already open, the caster is in game/state for all to see,
    and `playEscape` lets it rise there. Violet smoke for Zargon's own magic, green for the undead.
  - The spells for one move (issue #146, `magic.js`): Swift Wind (streaks of wind round the hero, a trail while they walk
    on the doubled roll), Veil of Mist (the hero a pale ghost) and Pass Through Rock (sandy, worn through, and dust bursting
    out of each wall crossed; the last step ends the spell, so the look before the step decides). Like the others, each look
    is drawn only from the hero's `effects`.
  - The Genie (issue #146, `genie.js`): a "spell" event before his attack, which is marked `a.genie` so `fxLunge` has him
    strike and not the hero. His body is the model `genie` when models.json lists one, otherwise puffs of blue smoke shaped
    like him. When he opens a door the server has opened it already, so `fx.js` holds the whole map as it was
    (`ui.heldBoard`, `core.js` `MAP_KEYS`) until he strikes it. Only the 3D board waits; the 2D one shows the room at once.
  - Zargon's grip (issue #146 step 5, `dread.js`): Fear, Command, Dreadlights, Creeping Grasp, Channel Dread, Rust and
    Cloud of Dread each have a cast effect. The five that hold a hero also leave a look, drawn from the hero's `effects`
    in `magic.js` like the others: Fear darkens them, Cloud of Dread turns them purple-grey, Command ties red threads to
    them, Dreadlights keeps a green ring at their feet and Creeping Grasp winds vines round them. The threads, ring and
    vines are meshes, so they show in light graphics too. Cloud of Dread's event carries the squares its fog covers
    (`area`, only those explored), Channel Dread's its die (`roll`) and Rust's the item it destroyed (`item`).
  - Renderer (issue #135 step 6, `js/renderer.js`): WebGPU or WebGL 2, chosen on the Settings screen (Auto, WebGPU,
    WebGL 2) and kept per browser (`hq.renderer`). Auto takes WebGPU when the browser offers it on a real graphics card,
    else WebGL 2; three.js falls back by itself when WebGPU is asked for and missing. The renderer is made once, so a
    new choice applies when the page reloads (the screen offers that). Browsers offer WebGPU only to https pages and to
    127.0.0.1: another computer at home that opens the board by the server's address gets WebGL 2. `b3d.stats().backend`
    says what is in use. The browser tests stay on WebGL 2, so look at a visual change in both. The portraits and the
    title screen always use WebGL 2.
- The phase 1 prototype page (`board3d.html`, with demo monsters) is gone (phase 8). Options it had that the
  board does not offer are console calls: `b3d.setOption("all", true)` (whole map), `b3d.setOption("fig",
  "views4")` (picture standees; only the Barbarian has pictures). `b3d.benchmark()` measures frames a second.
- Performance baseline (issue #135, step 1). Every step of the visual effects plan reports its numbers against
  this table, taken the same way.
  - Taking it: on the table PC, start the server, open the board in the browser you play in, full screen (F11),
    3D view, and play a quest until a room with several torches and monsters is lit (or load a save that is
    there). Leave the camera at its usual height looking over the room, keep the mouse off the canvas, and in the
    developer console (F12) run `await b3d.baseline()` (5 seconds; `await b3d.baseline(10000)` for 10). Run it
    three times and keep the middle result. Then Menu, Settings, Graphics: Light, and the same again. Note the
    version from the title screen and the browser and its version.
  - What it reports: `fps` (frames drawn a second, capped by the screen's refresh rate, so on a fast card it shows
    only that the view keeps up), `cpuMsAvg` / `cpuMsP95` / `cpuMsMax` (CPU time of one frame: our work each
    frame plus three.js preparing and sending the draw calls; the GPU's own time is not measured), `drawCalls` and
    `triangles` (one frame, shadow passes included), `shaders` (compiled vertex and fragment shaders, counted apart;
    the first readings below, taken with the old WebGLRenderer, give `programs`, linked pairs, which do not compare),
    `geometries` and `textures`
    (held by the GPU), `torches` and `lightsUsed` (torch lights in the scene and in use), and `gfx`,
    `pixelRatio` and `canvas` (the size drawn at), so two runs can be checked to be alike. Firefox rounds
    `performance.now()` to whole milliseconds, so there the p95 and max are whole numbers and the average is only
    rough; compare CPU times between runs in the same browser.
  - Readings (fill in; one row per run kept):

    | Date | Version | Browser | Graphics | Canvas | fps | CPU ms avg / p95 | Draw calls | Triangles | Programs / shaders |
    |------|---------|---------|----------|--------|-----|------------------|------------|-----------|----------|
    | 2026-12-14 | 0.7.22 (perf/baseline) | Firefox 162 | Full | 1920x780 | 60 | 1.27 / 3 | 103 | 3,394,624 | 10 |
    | 2026-12-14 | 0.7.22 (perf/baseline) | Firefox 162 | Light | 1920x780 | 60 | 1.32 / 3 | 83 | 1,617,572 | 10 |
    | 2026-12-14 | 0.7.22 (perf/baseline) | Chrome 158 | Full | 1920x780 | 59 | 1.10 / 2.2 | 108 | 3,669,994 | 10 |
    | 2026-12-14 | 0.7.22 (perf/baseline) | Chrome 159 | Full | 1920x780 | 60 | 0.71 / 1.6 | 108 | 3,669,994 | 10 |
    | 2026-12-14 | 0.7.22 (perf/baseline) | Chrome 159 | Light | 1920x780 | 60 | 0.92 / 1.9 | 88 | 1,892,942 | 10 |
    | 2026-12-14 | 0.7.23 (WebGPURenderer, WebGL 2) | Chrome 159 | Full | 1920x780 | 60 | 1.54 / 2.5 | 109 | 3,669,995 | 20 shaders |
    | 2026-12-14 | 0.7.24 (glow on; another spot, 8 torches) | Chrome 159 | Full | 1920x780 | 60 | 0.75 / 1.1 | 91 | 3,904,377 | 38 shaders |
    | 2026-12-15 | 0.7.25 (ambient particles off: reduced motion; 12 torches, headless) | Chrome 159 | Full | 1920x1080 | 60 | 2.56 / 5 | 111 | 4,459,155 | 50 shaders |
    | 2026-12-15 | 0.7.25 (ambient particles on, about 50 live; same spot, headless) | Chrome 159 | Full | 1920x1080 | 60 | 2.50 / 5 | 112 | 4,459,251 | 52 shaders |
    | 2026-12-15 | 0.7.25 (no ambient particles in light; same spot, headless) | Chrome 159 | Light | 1920x1080 | 60 | 2.34 / 4.4 | 66 | 1,583,307 | 42 shaders |

    Torch shadows, same spot and canvas, headless Chrome 159 with the frame rate uncapped (so these compare only with
    each other; frame ms includes waiting for the GPU):

    | Version | Full graphics | fps | Frame ms | CPU ms avg / p95 | Draw calls | Triangles |
    |---------|---------------|-----|----------|------------------|------------|-----------|
    | 0.7.25 | Any | 526 | 1.90 | 1.82 / 2.1 | 112 | 4,459,253 |
    | 0.7.26 | Still board | 553 | 1.81 | 1.73 / 2.0 | 71 | 1,580,631 |
    | 0.7.26 | Something moves every frame | 251 | 3.98 | 3.89 / 4.4 | 451 | 17,215,665 |

### 3.2 The voice

The board speaks three things when its Voice toggle is on (per browser, so only one screen talks): the quest
parchment and ending scroll (role `story`), short combat call-outs as the dice land (`callout`), and what
Claude narrates as Zargon (`zargon`: the text of `narrate` and of `zargon_turn`'s narration, which the rules
put in `game/state.speech = {id, text, ts}`; each board says a new id once). Zargon speaks before his monsters
act: the battle and move animations wait until he has finished (`voice.js narrationDone`, at most 30 s). A
call-out that cannot start within 2 s of its dice landing is dropped rather than said late.

The sound is made on the server (`hqgm/tts.py`, added 7 Dec 2026 because the browser voices sounded robotic):
Kokoro-82M, an Apache-2.0 speech model, run with onnxruntime on the CPU. It is local only, nothing leaves the
machine. `GET /api/tts?role=&text=` returns a WAV; `GET /api/tts/status` says whether the server can speak.
Clips are cached in `data/tts/cache/` under a hash of the text and the voice settings (pruned to 300 MB at
start). The board sends long text a sentence or two at a time, so a parchment starts reading at once, and asks
for each call-out while the dice tumble. On the i7-12700K a clip is made about six times faster than it plays.

The engine is optional (`pip install -e ".[voice]"` and `scripts/get_voice.py`). Without it, or when a clip
fails, the board falls back to the browser's own voice. `data/voices.json` picks the Kokoro voice, speed,
pitch and echo for each role (Zargon is pitched down with a stone-hall echo) and respells names the voice
gets wrong. `/api/tts` reads no document: the board sends only text it already shows, so it cannot voice a
secret.

### 3.3 The phone controller (issue #106)

Each player can play their hero from their own phone or tablet while the big screen keeps the shared board. The
page is `/phone` (`web/phone.html`, `web/css/phone.css`, modules in `web/js/phone/`); the screens follow the
mockups approved on 18 Dec (linked from the issue).

- **One more view of the same game.** It uses the board's connection (`js/hqdb.js`), state and intents
  (`js/board/core.js`: `S`, `S.options`, `act`) and the card pictures (`js/board/cardfiles.js`, split out of
  cards.js so the phone loads no voice or sound code). It computes no rules; the server refuses a hero acting out
  of turn as it does for the board. Several phones and the big screen may press the same button: the first wins.
- **No 3D.** The portraits are pictures, `web/portraits/<id>.webp`, made from the 3D models by the board's own
  portrait maker (`scripts/make_portraits.py`, run against a running board; `tests/test_phone_server.py` checks
  every figure in models.json has one and that the page imports nothing from `board3d` or three.js).
- **Who plays what** is chosen on the phone (localStorage `hq.phone.heroes`): the join screen ticks one hero or
  two, the menu changes them. The phone tells the server with a `hello` frame (`db.hello`, re-sent on every
  reconnect), and the server tells the boards (presence, below).
- **Presence and joining (step 4, `hqgm/phones.py`, `web/js/board/phones.js`).** The hub keeps each phone socket's
  heroes in memory (never in the save; a phone whose socket closes is taken off at once) and pushes them to the
  boards as the document `table/phones`: `{heroes: {id: number of phones}, phones}`. The big screen marks those
  heroes' cards (a phone and, past one, how many) and counts the phones on its Phones button. The button opens
  "Join with your phone": the phone page's address and a QR code (`/api/join`, drawn on the server with segno),
  and the party with who plays from a phone. The address is the home-network one `--host 0.0.0.0` found
  (`create_app(join_url=...)`, printed at start as "Phones:"), else the name the board was opened with when it is
  not this computer's own; a server that answers only this computer says how to open it to the home network.
  Presence is shown, never enforced: a hero on a phone can still be played with the mouse.
- **Screens (step 1):** Join (the party's portraits), My hero (Body hearts, Mind gems, the four stats, effects,
  the cards carried and spells, whose turn it is, a short "what happened to you" taken from the log) and Defend.
  A later attack on one of mine shows a notice. An ally's defense stays on the big screen.
- **Defend: thrown dice** (`js/phone/defend.js`, `js/phone/dice3d.js`). When `S.pending[0]` is one of mine, the
  monster's skulls drop in and the hero's Defend dice wait on a tray; 1.2 s later (the big screen plays the blow
  first) the player holds them, they rattle, and a flick (or the Roll button) throws them. The `defend` intent goes
  as they leave the hand; the dice land on the server's roll (the `defend` event in `S.fx`: `def`, `hits`, `dmg`,
  `left`, `fell`), then each white shield knocks out a skull and the skulls left strike the hearts. A defense
  rolled on the big screen throws the phone's dice by themselves. The dice are CSS 3D cubes moved by a small
  physics step, not three.js. The throw is worked out before it is shown (every bounce, each die coming to rest on
  whatever face its tumble brings up), then each die's face pictures are swapped so that face carries the rolled
  one, then the worked-out throw plays: what a die tumbles onto is the result all along, never turned at the end.
  While the screen plays, main.js does not redraw over it. Each frame also has a timer behind it (`nextFrame`): a
  browser holds animation frames back from a page it thinks nobody sees, and a throw must still finish. The holding, throwing, flying tokens and result are
  `js/phone/throw.js`, shared with the Attack screen.
- **My turn (step 2, `js/phone/turn.js`).** When one of mine is the active hero and no defense waits, the phone
  shows the turn: Roll to move (a tap, no flick: the red dice tumble across the whole screen, land on the server's
  roll and the total pops up, `#rollfx`; a roll made with the mouse rolls on the phone too; rolled on the phone,
  the map opens to walk), then the squares left with "Walk on the map", Take back, then a tile for each thing the hero can do now, all from `S.options.turn` (the same
  list as the big screen's buttons): Attack, Cast a spell, Search, Disarm, Use an item, and the quest
  extras (break free, pick up the chest, through the door, the mine's gold). Search held back by the rules shows
  the server's reason instead. Ask Zargon is a small button under the hero's cards, not a tile, so it is not tapped
  by mistake beside Attack. The menu's "Change heroes" reopens the picker with Cancel and "Stop playing on this
  phone", which frees every hero (an empty `hello`). Each tile opens a sheet over the turn: the monster and the weapon (each way to
  attack carries the `dice` it rolls, `hqgm.rules.combat.attack_dice`, the count the attack itself uses), the
  spell, the item, the three searches, a question for Zargon. A spell's target (or Holy Water's) is then chosen on the
  map (issue #180): the same marks as the 2D board (`board/aim.js`), with Cancel and Cast it under it; the map closes
  after, unless it was open before. A fallen hero of mine gets the moment
  of death's choices (`S.options.dying`) as a sheet too. The move roll's red dice are kept on the phone, since
  `S.dice` only holds the latest roll.
- **Attack: thrown dice** (`js/phone/attack.js`). The player holds the weapon's Attack dice and flicks them at the
  monster; the `attack` intent goes as they leave the hand and they land on the server's roll (the `attack` event:
  `atk`, `def`, `hits`, `dmg`, `kill`, `left`). The monster's Defend dice drop in, each black shield knocks out one
  of the hero's skulls, and the skulls left strike its hearts: "-N Body", "Slain!", "Blocked!" or "Missed!". With
  a Potion of Battle the attack stops after the roll (`turn.attackRoll`): the dice land and wait for Reroll or Keep
  (`finish_attack`), and a reroll throws them again. An attack made with the mouse is thrown on the phone too.
- **Getting the player's attention** (`js/phone/alert.js`): iPhones ignore vibration, so an attack or the start of
  my turn flashes the screen's edge (red or gold) and plays a short synthesised sound (Web Audio, so Safari plays
  it); Android also buzzes. A browser plays sound only after a tap: joining is that tap, and after a reload a
  "Tap for sound" pill asks for one. The menu turns the sound off.
- **The map (step 3, `js/phone/map.js`).** The dungeon around the hero as an SVG in the approved mockup's look:
  floors painted with the 3D board's textures (`web/models/textures`, a room tile over 2 squares, a corridor tile
  over 4, as `PAINTED` in `board3d/dungeon.js`), blood-red walls, furniture, known traps, doors, and every figure as
  its portrait (monsters with a Body bar). Only what game/state holds is drawn: the fog hides what the heroes have
  not seen, and the view stays over what they have (`knownBox`). On my turn the gold squares are `turn.move.ends`
  (or the escorted ally's `turn.ally`): a tap picks one and shows the path and its length, Walk (or a second tap)
  walks it one `step` per square as the big screen does, so rooms open square by square and a trap stops the walk.
  A door in `turn.doors` opens on a tap; a trap in `turn.disarm` offers Disarm, and the blue squares of
  `turn.jumps` offer Jump; a monster in `turn.near` opens the attack sheet on it. Drag pans, pinch or the buttons
  zoom (`ZOOMS`, squares across), and the walking hero is followed near the edge. Off turn (the menu's "Map of the
  dungeon") it is a map to look at. Any monster that cannot be attacked now shows its card on a tap, on any turn
  (issue #175, `js/phone/foe.js`): the five stats, the Body it has left, its effects and what its kind means for the
  rules, as the big screen's larger card (`monsterFacts` in board/core.js serves both); the attack sheet shows the same
  stats. The monster is ringed in gold, and the map slides up until it shows above the sheet (`liftMap`). main.js owns the walking and the panning; map.js only draws.
- **Giving a card.** On my hero's own turn the full-size card of a weapon or an unused item has "Give to another
  hero": the heroes in `turn.giveTo` (each other living hero still on the board, the ones
  `hqgm.rules.items.give_item` takes) show as portraits, and a tap sends `give_item`. The end of a quest and the
  shop between quests stay on the big screen (Dave: one person does those for the table).
- **Later** (the issue's plan): keeping the screen awake if it proves a problem at the table (a silent looping
  video, or HTTPS).

### 3.4 The quest editor (issue #183)

A page of its own, `/editor` (`web/editor.html`, `web/css/editor.css`, `web/js/editor/`), for looking at quests and
(later) making new ones. Mockup approved 22 Dec 2026 (the claude.ai canvas linked from the issue). It is the one page
that shows a quest's secrets, its whole map and its notes, so the server answers it and its API
(`/api/editor/quests`, `/api/editor/quest/<book>/<n>`) only for the computer it runs on (`hqgm.editor.is_local`):
the phones, and any other computer at home, get a 403. No other page imports its modules (tests/test_editor.py).

- **The Quest Book is read-only.** Dave's transcriptions of the printed quests are viewed, and copied, never changed
  in the editor.
- **Custom quests** live in `data/quests/custom/questN.json`, kept in git like the Quest Book's. They will play as a
  "Custom quests" book a campaign can choose, and "Try it" will play one in a scratch game (Dave, 22 Dec 2026).
  `hqgm.editor` makes a blank one (`POST /api/editor/new`: every field the checker wants, the stairway where Quest 1
  has it, next number), copies any quest whole (`POST /api/editor/copy/<book>/<n>`, renamed "... (copy)"), saves one
  (`PUT /api/editor/quest/custom/<n>`, written to a temporary file then put in place) and deletes one (`DELETE`, the
  page asks first). A save keeps a quest the checker finds problems in and sends the problems back: an unfinished
  quest is the usual case. Nothing is written outside that folder or to any name but `questN.json`; the writes are
  refused for other computers and for other sites' pages (`SameOriginOnly`). The tests write to a temporary folder
  (tests/conftest.py), and every Quest Book quest saved unchanged reads back the same (tests/test_editor.py).
- **Notes** support what the 14 quests use (section 4.2: the note kinds, `when`, the `do` effects); anything more is
  new rules code.

The phases, one PR each: 1 the viewer (done: the list, a quest drawn whole with every piece, a click on a piece says
what it is, the parchment, rules, notes and the checker's findings beside it), 2 custom quests and saving (done: New
quest, Copy, Rename, Delete), 3 the map
tools (3a done: Select, Rock, Door, Secret door, Blocked, Stairway; 3b done: Furniture, Monster, Trap, Letter, Start,
Escape, Teleport), 4 text and quest rules (done), 5 (5a done: the notes editor; 5b done: flags, conditions, locked doors; 5c done: tripwires and places
for items) notes and events, 6 playing a custom quest (6a done: Try it; 6b done: custom quest books a campaign plays in
order, for a storyline).

Try it (phase 6a): the bar over a custom quest has a Try it button. It saves the quest, then the server
(`POST /api/editor/try/{n}`, this computer only) plays it in the Try-out campaign: a save slot of its own, marked
`tryOut` in saves/campaigns.json and made the first time, so a quest being made is never tried in a real campaign.
Each try starts it over: a new campaign with the base game's four heroes playing the custom quests
(`questBook: "custom"`, data/quests/custom/; hqgm.sets treats it as a quest book that is not a set, numbered by
its files) and the quest from its file. Every board switches to it as when a campaign is loaded; the campaign
that was open stays saved and is loaded again from the title screen. A quest the checker finds problems in is
refused: the rules trust a quest file's shape.

Custom quest books (phase 6b, Dave 23 Dec 2026: a storyline): the editor's list screen has a Custom quest books
section. A book is a title and custom quests in playing order (data/quests/custom/books.json, written whole on every
change by `PUT /api/editor/books`, hqgm.editor.save_books; read by hqgm.sets). The board's New campaign screen offers
each book whose first quest is there, next to the Quest Book; its campaign plays the base game's heroes (`heroSets`
`["base"]`) with `questBook: "custom:<id>"`. Its quests are numbered by their place in the book, so the quest book's
rules hold unchanged: each quest won before the next opens, `completed` and the history by that number, and a place
whose quest was deleted shows as missing. hqgm.changes.ensure_quest gives the loaded map that number as its `id`.
Reordering a book while a campaign plays it changes what comes next; deleting one leaves its campaign with no quests
to start (its title reads "A deleted custom quest book").

The map tools (phase 3a): a tool bar over a custom quest's map. Rock paints by dragging (a drag that starts on rock
clears it); a door or secret door goes on the wall edge nearest the pointer and only on a wall of the printed board
between two squares (one edge holds one door: a secret door put on a door replaces it); Select drags any piece to
move it (a door to another wall edge), and Delete (the key or the panel's button) takes the selected piece away, except
the stairway and a teleport square. The panel sets a door's "never opens" and a secret door's "a search never finds
it". Every change, and every whole drag, is one step of the history (`edit.js`: the quest as JSON text before it;
Undo Ctrl+Z, Redo Ctrl+Y). Nothing is saved until Save (Ctrl+S): "Saved" means the quest on screen is the one on disk,
also after undoing back to it. Leaving a quest with unsaved changes asks first (Save and go, Go without saving, Stay;
closing the tab gets the browser's own question). The changes refuse only what a quest file cannot hold; anything
the checker would complain about (a monster on rock, a door with rock on both sides) is allowed and listed.

Phase 3b's tools put a piece and select it, so the panel shows what it can change; a click on a piece of the same kind
selects it instead of stacking a second. What they offer comes with the quest from the server (`hqgm.editor.catalog`):
each furniture type with the size the Quest Book gives it most often (`FURNITURE_SIZE`; Turn swaps width and height),
each monster type with its stat card and id prefix (`roster.monster_abbr`: "or1", "dw2"), the Dread spells and the
spell schools. A monster's panel sets its type (the new type's stats), its numbers, a name of its own (and whether the
name is a title), statue, "harmed only by", immunities and how many of each Dread spell; an emptied field is taken out
of the file. A letter is the next free one, its note left to phase 5 (the checker lists "letter X has no note"). Start
squares are at most four; teleport squares are put in order of the dice totals 2 to 12 and can be deleted one by one.

Phase 4: with nothing selected, a custom quest's panel is a form (`web/js/editor/rules.js`), the checker's list above
it and the notes below: name, goal, parchment; the wandering monster or "none" with what happens instead; the ways to
win (each: monsters killed, none, all or these; an item a hero carries; heroes home carrying a number of an item; an
ally home alive; everyone escaped; and whether the heroes must be back on the stairway); rewards (gold to each or
shared, or a title; the condition in words; paid when the quest is won or when these monsters die); gold per monster
type; escape; loose ceiling; equipment taken (the dice without it); quest items by name (what one does when used is
phase 5). ``win`` and ``reward`` stay one object when there is one and become a list with more, as the Quest Book's
files have them; a field nobody touched is left as it was. Each change is one step of the same history, made when the
field is left; the keyboard stays on the field moved to.

Phase 5a, the notes (`web/js/editor/notes.js`): a custom quest's letter, or its note card, opens the note as a form:
kind and text; a treasure note's gold, "once", items found (cards or quest items, suggested from the catalog's
`cards`), "no treasure search here" and "nothing found until these monsters are dead" with what a search is told
meanwhile; a monster note's monster; a carry note's thing; a chest trap when furniture carries the letter (the note's
`trap` and the `traps` entry on that furniture, made and taken away together); `when` (a door picked from the quest's
doors, a letter's room revealed or entered, monsters killed); and the `do` list. A step list (a note's do, its chest
trap's do, a quest item's "when used" in the quest form) offers every effect of `hqgm/rules/events.py` with the fields
its handler reads ("searcher" is the hero the note concerns), and moves steps up and down. A new letter comes with a
blank treasure note; furniture picks its note letter in its panel. Opening a form changes nothing: a copied Quest Book
note keeps every field, those the form does not show included. Phase 5 also brings new game rules (Dave, 22 Dec 2026; issue #183): conditions and flags
on notes (when, if, do), locked doors and keys, places to put quest items, and tripwires.

## 4. Data model

The M1 data model is exactly the artifact's, documented in `docs/reference/heroquest-gm-reference.md`
sections 1 to 3. Summary:

### 4.1 Documents

| Path | Owner | Contents |
|---|---|---|
| `game/state` | shared | Live game (TypedDict `GameState` in `hqgm/rules/schema.py`): `schemaVersion, quest, board{quest, name, goal, parchment, stairs, rock}, round, phase, order, active, turn, heroes, monsters, doors, secretFound (found secret doors, drawn as stone), furniture, blocked, rooms, seenCells, seenM, dead, pending, requests, items, itemsUsed, spellsUsed, reveal, note, fx, dice, log, rev, by, zargonDone, won, notesTaken, traps, trapsGone, allies` |
| `zargon/quest1` | server/Claude | Private map: `id, name, goal, stairs, rock, doors, blocked, furniture, monsters, letters, wandering, secretDoors, traps, notes` (hero character cards are in `data/heroes.json` since issue #1; an old save's `heroStats` is ignored) |
| `zargon/deck` | server/Claude | `quest, note, remaining{card: n}, drawn[{round, hero, card}]` |
| `campaign` (M7) | server, read by browsers | `schemaVersion`, `party[]` (hero ids in turn order; a save without it plays its `heroes` in stored order), `heroes{id:{name, gold, items[], weapons[], weapon, armor[]}}, completed[], lostArtifacts[], history[]`. Written by `end_quest` and the armory intents; `load_quest` and Restart quest build heroes from it (`rules/campaign.py: hero_stats`). game/state phase `armory` = between quests. |

Schema versions (issue #11): game/state and the campaign carry `schemaVersion` (a save without one is
version 0). On startup `hqgm/migrations.py` runs every step above a document's version, in order, and stamps
the new version. A save from newer code (a document's schema above what this code knows) is never opened
(issue #125): `migrations.check_save` refuses it before the store switches to it, at start (a message, no
traceback) and on Load (`409 save-too-new`), naming the build that wrote it (every save file and backup carries
`build`, `DocStore.writer`). Before a migration writes anything, the whole save is backed up as
`<stem>-<when>-premigrate.json` in its `history/` (`--restore` takes it). New documents are born at
`STATE_SCHEMA` / `CAMPAIGN_SCHEMA` (`hqgm/rules/__init__.py`). The shapes are TypedDicts in
`hqgm/rules/schema.py` (issue #10): type hints only, the documents stay plain JSON dicts.

Store semantics (`hqgm/store.py`), identical to the artifact db:
- integer `version` per document, +1 on every write; `if_version` mismatch is a conflict;
- `merge`: objects deep-merge, arrays replace, `{"__delete__": true}` removes a key;
- `game/state.rev` is the board's own echo filter: the board ignores updates with `by == "board"` and
  `rev <= its rev`. The MCP `write_doc` tool bumps `rev` and sets `by = "zargon"` automatically.
- `DocStore.transaction([Write...])` writes several documents all-or-nothing: every version is checked
  first, then all are stored and saved once, then listeners hear about each (issue #73).

**The one write path (issue #73, `hqgm/changes.py`).** Every change to game/state goes through
`changes.change(store, by, fn)`: read game/state and the quest map, run `fn` on a `Draft` (a private copy of
the state, the quest, `fx`, and `read`/`write` for other documents such as zargon/deck or the campaign), run
`rules.after_change.after_change` (quest events, then `turns.settle`, then `ending.check`; nothing in the
armory), and store game/state stamped `rev = old + 1` and `by` ("server" for the board, "zargon" for Claude)
together with the draft's other writes in one transaction. The board's actions, the armory, every Zargon tool,
resolve_request, end_quest and write_doc merges all use it. Two exceptions: a write_doc `set` of game/state
(a repair or restore, stored stamped without the checks), and starting a quest, `changes.start_quest`
(Claude's load_quest and the board's restart: deck, new campaign if any, and game/state in one transaction;
the checks run on the first action).

### 4.2 Quest file format (`data/quests/<book>/questN.json`)

Same as the artifact's `zargon/questN`, plus quest notes so Claude no longer needs the quest PDF open:

```json
"notes": {
  "D": {"kind": "treasure", "text": "First hero to search for treasure finds 84 gold coins.", "gold": 84, "once": true},
  "C": {"kind": "monster",  "text": "Tomb Guardian rolls 4 Attack dice.", "monster": "mu1"}
},
"secretDoors": [], "traps": []
// secretDoors entries use the door format {x, y, d, key}; traps are {x, y, kind} with kind pit, spear or
// block (falling block), or {x, y, kind, note} for a chest trap on that note's furniture. An optional
// "escapeTo": [x, y] is the safe place the quest map marks for the Dread spell Escape (Quest 1 has none). The caster
// goes back into the quest map there, hidden until seen; in a room already revealed it appears at once.
```

`kind` is `treasure` (optional `gold`, `items`, `once`, and `trap` {damage, poison, text, and optional `do` effects instead of damage and `disarmText` told to the hero who
disarms it}: a trapped chest that
springs on the first search unless the trap was disarmed, listed in `game/state.trapsDisarmed`), `event` (a
scripted moment, see "Quest events" below; Quest 2's alarm), `rule` (a room rule with nothing else, such as
`noTreasure` in Quest 6's cell), `carry` (furniture the heroes can pick up and carry, with
`item`: Quest 4's royal chests; the board shows a Pick up button, the bearer moves with 1 red die, the piece
leaves the board via `game/state.furnitureGone`), `search` (flavor on any search), `monster` (changes a monster, not a treasure note)
or `trap`/`secret` (later quests). The server never sends `notes` to a browser.

**Quest events (issue #6, `hqgm/rules/events.py`).** Any note may carry a `do` list of effects and a `when`
that plays it by itself; the server checks after every action and plays each note once (`notesTaken`).
Without `when`, Claude plays it with `trigger_event`. The module docstring is the reference; in short:

| Field | Values | Quests |
|---|---|---|
| `when` | `{"door": key}`, `{"revealed": letter}`, `{"enter": letter}`, `{"killed": [ids]}` | 2, 5, 6, 11, 12, 14 |
| custom quests' rules (issue #183, phase 5b; `hqgm/rules/conditions.py`) | `when` `{"flag": name, "atLeast": n}`; note `onlyIf`: a list of conditions that must all hold (`{"flag", "atLeast"}`, `{"notFlag"}`, `{"carrying": item}`, `{"killed": [ids]}`; a treasure note waits like `requires`); effects `setFlag` (`flag`, `value`), `addFlag` (`flag`, `by`), `openDoor` (`door`), `unlockDoor` (`door`); door `lock` `{"item": key, "keep": true?}` (`{}`: no keyhole, only a note's unlockDoor; refused from the board without the key, the key used up unless `keep`; Claude's open_door ignores it); win `flag`. game/state `flags` (stripped from the browser's view: their names may give a puzzle away) and `unlocked` | custom |
| trap `tripwire` (issue #183, phase 5c; `hqgm/rules/traps.py` `trip`) | `{"x", "y", "kind": "tripwire", "text", "do": [effects], "search": false?, "repeat": true?}`: a hero or ally (never a monster) stepping onto it stops there; the wire goes into game/state `tripped`, and `events.check` plays its text as a scroll and its steps for that hero (an ally's escort) after the action. Once (then in `trapsGone`) unless `repeat`. A search for traps finds and cuts it unless `search` is false. Never in the public trap list | custom |
| furniture `place` (issue #183, phase 5c; `hqgm/rules/places.py`) | `{"name": "the east altar", "wants": item?, "hidden": true?}`: the piece's public entry gets `place` (its name only) when the room is revealed, or with `hidden` on a treasure search in the room. A hero beside it puts any carried item on an empty place (`place_item`) or takes it back (`take_item`), no action; game/state `placed` {furniture id: item}. Conditions `{"on": id, "item"?}` (holds its wanted item, or that one), `{"notOn": id}`, `{"allPlaced": true}`; `when` `{"placed": id}`. Options `placeItem` / `takeItem` | custom |
| `do` effects | `revealAll` (`openDoors`), `scroll` (`title`, `text`), `addAlly` (`ally` with `color`, `init`), `placeMonster` (`monster`), `wake`, `attack` (`monster`, `hero`, `approach`: it first steps within its Move to the hero), `revealSecretDoor` (`door`), `moveFurniture` (`furniture`, `to`: [x, y] squares in order; the first free one), `give` (`item`, `to`: killer / searcher / hero id, `monster`), `findEquipment` (the taken equipment is in this note's room), `stone` (`turns`: the hero it concerns is a stone statue for that many of their own turns) | 2, 5, 6, 7, 11, 12, 14 |
| note `noTreasure` | a treasure search in that room is refused | 2, 6 |
| treasure `requires` | `{"killed": [ids]}`: nothing is found until they are dead | 7, 10 |
| treasure `do`, trap `do` | effects after a treasure search; a chest trap that runs effects instead of hurting | 5, 11 |
| monster `statue` | `"asleep"` (cannot act or be harmed until woken), `"awake"` (unharmed until it moves or attacks) | 5, 11 |
| monster `immune`, `harmedOnlyBy` | spell schools or "spells" / "weapons"; the one weapon that harms it (every spell blocked, non-weapon artifacts still work) | 8, 12, 14 |
| monster `spells` | `{"Fear": 2, ...}`: the Dread spells it knows and how often | 6, 8, 12, 14 |
| monster `n` | its number among its kind, set by the server once there are two (issue #180); never in a quest file | |
| monster `titled` | `true`: its `name` is a title, so messages say "the Witch Lord"; without it a name stands alone ("Balur") | 1, 12, 14 |
| door `false` | it never opens | 12 |
| secret door `search: false` | a secret door search never finds it; only a note's `revealSecretDoor` does | 5 |
| quest `start` | `[[x, y], ...]` in party order instead of the stairway | 6, 9 |
| quest `wandering: null` + `wanderingText` | no wandering monster, a line of text instead | 10 |
| quest `reward` (issue #39) | one or a list of `{"gold": n, "split": true?, "title": "...", "when": "won" or {"killed": [ids]}, "condition": "..."}`, paid by `end_quest` to the surviving heroes (`split` divides the gold, rounded down; a title goes into the campaign hero's `titles`) | 2, 3, 4, 7, 8, 12, 14 |
| quest `win` (issue #38) | one condition or a list (any one): `killed` (ids or "all", which leaves out a statue still asleep), `carried` (an item a hero holds), `carrying` (`{"item", "count"}`), `allyHome` (ally id), `home` (default true: every hero on the board is on the stairway). The server keeps `game/state.questOver` and `go` tells Claude to end the quest (`hqgm/rules/ending.py`) | 1 to 5, all later quests |
| quest `equipmentTaken` (issue #41) | `{"attack": 1, "defend": 2}`: every hero starts robbed (kit in `heroes[id].taken`), with those dice, no items and no spells; after a `findEquipment` note each hero collects theirs on standing in that room (`game/state.equipmentRoom`, `hqgm/rules/equipment.py`) | 6 |
| quest `questItems` (issue #43) | `{"Flask of Purple Liquid": {"do": [effects]}}`: items that are not cards, given by a note's `give`; using one runs its `do` list for that hero (`hqgm/rules/items.py`). The list stays in the quest file, so the players learn what it does only by using it | 7 |
| quest `escape` (issue #38) | true: a hero who steps onto the stairway leaves the board (`escaped`), a survivor at the end | 6, 9, 10 |
| quest `teleport` | `{"2": [x, y], ..., "12": [x, y]}`: every door teleports the hero who goes through it (a Through the door button; 2 red dice pick the square, the move ends, one door per turn; a figure landed on loses 1 Body and teleports in turn). The board gets only `board.teleport: true` (`hqgm/rules/teleport.py`) | 10 |
| `do` effect `mine` | `gold`: from then on a hero in the note's room may take that gold (`heroes[id].mineGold`, `game/state.mine`); carrying it they may not attack or defend; put down it vanishes; it is never paid | 10 |
| trap `auto` (issue #40) | true, on a `block`: not sprung by stepping on it; once every hero on the board has passed it and nobody stands on it, it drops as rubble for good (`traps.drop_behind`; who has passed is `game/state.trapWatch`, which `server.browser_view` strips). A search does not find it | 12 |
| quest `fallingBlocks` (issue #40) | `"hurt"`: every `block` square is loose ceiling: a hero stepping onto one rolls 1 red die, 4 to 6 costs 1 Body (only a 6 with a helmet worn), every time; the move goes on, nothing falls or blocks, no tile, a search does not find it (`traps.loose_ceiling`) | 13 |
| `questItems` entry without `do` | only carried (no Use button), handed in at `end_quest` instead of going home | 12 |
| quest `bounty` (issue #39) | `{"goblin": 10, ...}`: gold to the surviving hero who destroyed each monster of that type (`killedBy`, `killedType`) | 11 |

Quest notes written before this (`revealAll`, `openAllDoors`, `ally`, `title`, `scroll` on the note itself) are
read as the same effects, so quest maps already in a save keep working. `scripts/quest_check.py` checks every
field above (ids, letters, doors and cards named must exist).

The rules see the quest map as the `Quest` TypedDict (`hqgm/rules/schema.py`, issue #74: `Note`, `Door`,
`QuestMonster`, `Reward`, `WinCondition`, ...), so mypy catches a misspelled field. A new quest field goes in
three places: the TypedDict, `hqgm/quests.py`'s checks, and the table above. `tests/test_schema.py` fails on a
quest file key the TypedDicts do not declare.

### 4.3 Target model (M3+)

Introduce typed models in `hqgm/models.py` (pydantic) for `GameState`, `Hero`, `Monster`, `Quest`,
`Deck`, keeping the same JSON field names so saves and the board stay compatible. Add:
- `effects` per figure (done in M6, `hqgm/rules/effects.py`): `[{"kind", "src", ...}]` with kinds attackDice,
  defendDice, rockSkin, extraAttack, moveDice, moveBonus, passThroughRock, veilOfMist, fear, sleep, paralyzed,
  commanded, missTurn, dreadlights, restrained, stone (`turns`; skips the hero's own turns and nothing can harm
  them, Quest 7) (monsters: sleep). Combat, movement and turn order read them;
  break rolls happen when the spell lands (where the card allows) and at the start of the hero's turn (a
  sleeping monster: at the start of Zargon's turn). `bonusAttack` and the monster field `skipRound` are still
  read (Tempest and the Rod of Telekinesis keep using `skipRound`). The pydantic models are not done yet.
- `campaign` document (done in M7, see 4.1).

## 5. Browser protocol (`/ws`)

JSON text frames.

```
client -> server   {"op":"sub",   "path":"game/state"}
                   {"op":"unsub", "path":"game/state"}
                   {"op":"get",   "id":7, "path":"zargon/deck"}
                   {"op":"set",   "id":8, "path":"game/state", "data":{...}, "ifVersion":12}
                   {"op":"merge", "id":9, "path":"game/state", "data":{...}, "ifVersion":12}
                   {"op":"act",   "id":10, "action":"step", "hero":"elf", "to":[4,15]}      M3: new_game | step | open_door
                   {"op":"hello", "heroes":["dwarf"]}                        a phone page: whom it plays (section 3.3)

server -> client   {"op":"doc", "path":"game/state", "exists":true, "version":13, "data":{...}}   pushed
                   {"op":"ok",  "id":8, "version":13}                       act replies also carry "data": the new public game/state
                   {"op":"err", "id":8, "code":"conflict"|"permission-denied"|"illegal"|"bad-op"|"server-error", "message":"...", "version":13}
```

"server-error" means an action raised something the rules did not expect: the server logs it and keeps the socket
open (issue #72). A frame that is not one JSON object gets `{"op":"err","code":"bad-frame"}`.

Nothing that writes waits for a browser (issue #117): every socket has an outbox and its own sender task
(`server.Client`); a write only queues frames. A document still waiting is replaced by its newer copy (a "gone"
frame never is). A browser that takes no frame for `SEND_TIMEOUT` (10 s) is dropped and reconnects by itself.
On the board, work that holds `ui.busy` (a move square by square, a door, a new game, starting a quest) runs through
`busyWhile` (board/core.js), which always frees the board and redraws, and redraws inside it go through
`safeRender`: a drawing error shows in the footer instead of ending the move and leaving every click ignored
(issue #121). Rendering belongs to core.js (issue #127): main.js registers its `render()` with `onRender`, and every
other module redraws with `requestRender()` (once, in a microtask, however many ask) or `safeRender()` (now, for a
walk drawn square by square). No module imports main.js, so the board's modules never load in a cycle with the
entry point; ESLint's `no-restricted-imports` (eslint.config.mjs) refuses such an import. `window.render` is for
the browser tests only.

Access rules (`server.py: browser_view`, `browser_may_read`; a browser's `set` or `merge` is always refused):

| Path | M1-M2 | M3 | M4 (now) |
|---|---|---|---|
| `game/state` | read + write | read + write, plus `act` for new game, hero steps and doors | read only; every change is an `act` intent |
| `zargon/questN` | read without `notes` | no access | no access |
| `zargon/deck` | read `quest` + `drawn` | read `quest` + `drawn` (the board flips new draws) | same (open question: reveals could come only from `game/state`) |
| `table/phones` | | | read only: who plays from a phone (not stored; hqgm/phones.py, section 3.3) |
| anything else | denied | denied | denied |

`act` intents (`hqgm/actions.py: REGISTRY`, one handler and one help line per action): `new_game`, `roll_move`, `step` (one square; `last: true` on the final square of a
move), `undo_move`, `open_door`, `attack`, `defend`, `request`, `end_turn`, `adjust_body`, and the later ones
listed there (spells, items, traps, allies, the armory).
The server checks each one (the same limits the board's disabled buttons used to enforce), rolls with
`hqgm/dice.py`, and stores the result through the one write path (section 4.1): the after-change checks
(quest events, next round once Zargon is done and no defense waits, won or lost), then `rev = old + 1`,
`by = "server"` and fx id `s<rev>`. The reply carries the new
public state; every other tab gets it pushed. The board keeps `Sver` (`ui.Sver`, board/core.js) (the store version of its copy) so
an older push never replaces a newer reply, and resets it on reconnect.

`step` is checked against the full quest map (a hidden monster or blocked square refuses the step), then
reveals. On startup, saves from before M3 get `game/state.board` added and furniture `note` letters
removed (`actions.migrate`).

`js/hqdb.js` wraps this in the artifact-shaped API (`db.doc(path).get/set/merge/onSnapshot`), queues
requests while disconnected, reconnects with backoff and re-subscribes. A request already sent when the socket closes
is rejected with code "disconnected", because its reply is lost, so the board never waits on it.

## 6. MCP interface

Endpoint `http://127.0.0.1:8765/mcp`. Server name `heroquest`. `INSTRUCTIONS` in `mcp_tools.py` (what every
MCP client is told on connecting) is a few lines: who Zargon is, "go" means `get_situation` then its `next`,
never reveal the map, and a pointer to `docs/ZARGON_PROJECT_INSTRUCTIONS.md`, the one place the procedures
live (issue #78). `tests/test_mcp.py` checks that file names every tool as `name(` and no tool that is gone;
when it changes, it has to be pasted into the claude.ai Project again.

Failures (`gm_tools._guard`): `illegal` (the rules said no), `version_conflict` (the board changed at the same
moment, or another campaign was opened mid-change, `SaveSwitched`, issue #120), `rev_moved`, and `server_error`
(a bug: logged, nothing stored, issue #119). Every tool that changes the game takes an optional `expect_rev`, the
`rev` from `get_situation`, and refuses with `rev_moved` if game/state moved on (`changes.change`, issue #118). The
stdio relay (`hqgm.relay`) says "not reachable, call again" only when the call never reached the server; a call
that went out and lost its reply MAY have been applied, so Claude checks `get_situation` and retries with
`expect_rev`.

### 6.1 M1 tools (shipped and tested)

| Tool | Purpose |
|---|---|
| `get_doc(path)` | `{exists, version, data}` |
| `write_doc(path, data, op="merge"\|"set", if_version)` | write; conflict returns `ok:false` + current version; bumps `rev`/`by` on `game/state`; `"$now"` becomes epoch ms |
| `list_docs()` | paths and versions |
| `roll_dice(combat, red)` | faces, skull/white/black counts, red values and total |
| `lookup_card(name)` | card text from `data/cards.json` |
| `open_door(key)` (M3) | open any door as Zargon (Genie spell, a ruling) with the same reveal as a hero opening it |

With these, the procedures in heroquest-gm-reference.md work unchanged: `db_get` becomes `get_doc`,
`db_write merge` becomes `write_doc`, Python dice become `roll_dice`.

### 6.2 Target tools (M5 to M7)

Designed so one `ZT` is about two calls and Claude cannot make an illegal move. Shipped in M5 (`hqgm/gm_tools.py`, named `zargon.py` until #73,
over the store, pure rules in `hqgm/rules/zargon.py` and `rules/movement.py`, MCP wrappers in `mcp_tools.py`):
`get_situation`, `monster_options`, `zargon_turn`, `narrate`, `gm_adjust`, `place_monster`. Every write is
all-or-nothing (rules run on a copy) and stamped `by = "zargon"`; results carry `serverMs`.

| Tool | Behavior |
|---|---|
| `get_situation()` | Compact text + JSON for Claude: round, phase, each hero (pos, Body/Mind, effects), each revealed monster (pos, stats, effects), open requests, pending defenses. Plus, per monster, the heroes it can reach and attack this turn with the path length. Replaces reading the whole state blob. |
| `monster_options(monster)` | Reachable squares (BFS within Move), attackable heroes from each, choke points nearby. |
| `zargon_turn(actions, narration)` | One call per ZT. `actions = [{"monster":"or2","to":[8,9],"attack":"elf"}, {"monster":"go1","to":[3,4]}]`. Server validates every path in order, moves, rolls attacks, writes `pending` + `fx` + `dice` + log, sets `zargonDone`. Rejects the whole batch with a clear reason if any step is illegal (nothing applied). |
| `resolve_request(index?, ruling?)` (M6, done) | Applies the open request: treasure (quest note or deck draw incl. hazards and wandering monster placement), secret doors, traps, questions, rulings. Returns what happened so Claude can narrate. Since 8 Dec 2026 the board's searches resolve themselves in the `request` action (`rules/search.resolve_now`, same code), so what is left open is a question, a spell request, or a `ruling` request: a search the server could not finish (`need` says why). The `request` action refuses a search the rulebook forbids (pp.15-16, `rules/figures.search_refusal`, 9 Dec 2026): treasure with a monster in the room or in a room this hero has already searched (`searched` in game/state), secret doors or traps with a monster in sight; the board greys those buttons out with the same reason (`searchWhy` in the options). |
| `cast_spell(caster, spell, target)` (M6, done) | Hero or Dread spell: checks once-per-quest and line of sight, rolls, applies the effect, writes `reveal`. Unknown or judgment spells return `needs_ruling` and Claude uses `gm_adjust`. |
| `use_item(hero, item, target?)` (M6, done) | Potions and artifacts; giving is a board intent (`give_item`), for an item or a weapon (Dec 2026). |
| `narrate(text, note?, card?)` | Log line, optional parchment `note` or card `reveal`. |
| `gm_adjust(patch, reason)` | Escape hatch: validated partial update of heroes/monsters/flags with a logged reason. |
| `place_monster(type, at, name?)` | Wandering monsters, summons. |
| `load_quest(n, force?)` (M7, done) | Load questN with the campaign heroes, reset the deck minus carried potions. Also `end_quest(outcome, reward_each, give, epilogue)` (pays the quest file's `reward` and `bounty` by itself; `reward_each` is extra; puts up the ending scroll, `game/state.note` kind "ending", with Claude's `epilogue`) and `get_campaign()`. |
| `get_rules(topic)` | MCP resource or tool returning the relevant reference section (spells, searches, ...). |

Compat tools stay for debugging and odd cases.

### 6.3 Connecting Claude

- **Claude Desktop:** `config/claude_desktop_config.example.json` uses `npx -y mcp-remote http://127.0.0.1:8765/mcp`
  (needs Node.js). Without Node, `config/claude_desktop_config.relay.example.json` runs `python -m hqgm.relay`,
  a stdio MCP server (low-level SDK `Server`) that forwards `tools/list` and `tools/call` to the HTTP endpoint.
  It opens a fresh HTTP session per request, so it survives a game server restart, and returns an error
  result that says "start the game server" when nothing answers. Start the game server before opening a chat.
  Open the config file from Claude Desktop (Settings > Developer > Edit Config): the Microsoft Store build
  keeps it under `%LOCALAPPDATA%\Packages\Claude_...\LocalCache\Roaming\Claude\`.
- **Claude Code (development):** `claude mcp add --transport http heroquest http://127.0.0.1:8765/mcp`.
- The claude.ai Project keeps the rulebook PDFs and gets new instructions from
  `docs/ZARGON_PROJECT_INSTRUCTIONS.md`.

## 7. Rules engine (M3 to M6)

Port from `web/js/board.js` (the artifact logic is proven in play), then extend. Pure functions over
the state, no I/O, fully unit tested. The M3 port of geometry and reveals is checked against golden output
recorded by running the original board.js code in Node on every square of Quest 1
(`tests/golden/`, regenerate with `tests/golden/gen_quest1_reveal.js`).

| Module | Contents (board.js source) |
|---|---|
| `hqgm/board.py` (M3, done) | `W=26, H=19`, `ROOMS`, region map, `edge_between`, `is_wall_edge`, door keys `V:x:y`/`H:x:y` (board.js: "Fixed gameboard" and "Geometry helpers" sections) |
| `hqgm/roster.py` (refactor, issues #1 and #2) | heroes and monster types as data: hero cards (stats, starting weapon, `spellSchools`, `abilities` such as `disarm`, token color), `default_party()` (heroes whose year is in play), monster stat cards with `tags` (`undead`), `new_monster`. `/api/roster` gives the board the display part (`public_catalog`) |
| `rules/figures.py` (refactor, issue #4) | the shared lower layer: `label`, `mref`, occupancy (`occupied`, `hero_at`, `ally_at`, `on_stairs`, `in_pit`), `blocked_squares` (full quest map, or without the quest what the heroes know) and `blocker_at` / `public_blocker_at` (the same per square, with a reason), the shared refusals (`step_refusal` and `check_step`, `hero_step_refusal`, `move_end_refusal`, `door_refusal`, `search_refusal`; issue #76), `free_neighbours` (stepping off rubble), `can_see`, `free_squares_around`. Imports only board, geometry and reveal, so every rules module imports it at the top |
| `rules/geometry.py` (M3, done) | `edge_blocks`, `can_melee`, `los` (centre-to-centre, corners allowed, figures block) |
| `rules/movement.py` (M5, done) | monster BFS (blocked by walls, closed doors, furniture, blocked squares, rock, monsters and living heroes), attack squares per hero, doorways. Hero reachable squares are in `rules/options.py` (issue #7) |
| `rules/options.py` (refactor, issue #7) | what the players may do right now, for the board to draw: reachable squares with paths (hero and escorted ally), doors, jumps, disarms, attacks per monster and weapon, spells and usable items per hero, freeing from vines, chests to pick up. Reads only game/state (never the quest map), so it cannot give anything away; added to game/state as `options` by `server.browser_view`, never stored. Steps, move ends, doors, jumps, disarms and searches are offered by the same refusal function the intent refuses with (issue #76: `figures.*_refusal`, `traps.jump_refusal` / `disarm_refusal`), given what the heroes know instead of the full map, so the two cannot drift; `tests/test_options.py` checks they agree with nothing hidden |
| `rules/zargon.py` (M5, done) | `situation`, `monster_options`, `zargon_turn`, `narrate`, `gm_adjust`, `place_monster` |
| `rules/reveal.py` (M3, done) | `reveal_room`, `reveal_from` (corridor line-of-sight reveal), door reveal (board.js: "Reveal" section) |
| `rules/intents.py` (M3-M4, done) | `new_game`, `roll_move`, `step`, `undo_move`, `open_door`, `request`, `hero_end_turn`, `adjust_body` |
| `rules/combat.py` (M4, done) | attack/defend resolution, `pending` queue, fallen heroes, `fx` events (section 4a of the reference) |
| `rules/ask.py` (issue #105, done) | a hero's question, when the server answers it, and the answer as a scroll (section 10) |
| `rules/brief.py` (issue #105, done) | what Claude is told when he speaks as Zargon, and what his answer may do (section 10) |
| `rules/tactics.py` (issue #105, done) | the built-in Zargon: whom each monster attacks, where it walks, when it casts (section 10) |
| `rules/turns.py` (M4, done) | turn order, `fresh_turn`, `end_turn`, `start_round`, `settle` (auto-advance after Zargon's turn and the last defense) |
| `rules/search.py` (M6, done) | treasure/secret/traps against quest notes and the deck, wandering monster attack |
| `rules/allies.py` (playtest) | figures on the heroes' side that are not heroes (Quest 2's Sir Ragnar), in `game/state.allies`: added by an event note's `ally`, moved by their `escort` after that hero's own turn (`ally_roll`, `ally_step` intents; `turn.allyRoll`, `turn.allyLeft`), block monsters, monster attack targets (pending entries with `ally: true`) |
| `rules/traps.py` (M7) | traps on the map: springing on a step, jump and disarm intents, one fewer die in a pit. `spring_square` is what a trap does to any figure (heroes and Sir Ragnar share it); `spring` adds the hero's turn rules. `game/state.traps` holds only the traps the heroes know (found or sprung), `trapsGone` the spent squares; hidden traps stay in the quest |
| `rules/effects.py` (M6, done) | the effects list, break rolls, start-of-turn effects, damage and healing helpers |
| `rules/items.py` (M6, done) | potions, usable artifacts, giving an item. One handler per card in `ITEMS` (`@item`); passive cards are marked in cards.json |
| `rules/spells.py` (M6, done) | all 12 hero spells and 16 Dread spells, one handler per card in `HERO_SPELLS` / `DREAD_SPELLS` (Summon Specters, and Escape without `escapeTo`, return needs_ruling). A card not in the campaign's game sets is refused first (`in_play_check`, issue #155: the 2023 and 2024 printings belong to no set yet); every caller with a store passes `sets.enabled(campaign)`, and None (the rules tests) checks nothing |

Migration of the browser (done in M4): board.js keeps rendering, but its mutating functions (`moveHero`,
`openDoor`, `attack`, `defend`, `request`, `endTurn`, `rollMove`, `undoMove`, `adjustBody`) are now `act`
intents and `save()` is gone. The server answers with the new public state; animations still play from `fx`.
Since issue #7 the board computes no rules: the server sends what it may offer with game/state
(`options`, `hqgm/rules/options.py`) and checks every intent.

Monster AI stays with Claude. `monster_options` gives Claude the facts; Claude picks targets
(default: weakest reachable hero, hold doorways) and explains its choice in one line.

## 8. Turn flow with Claude in the loop

```
heroes' turns (board) --> last hero ends turn --> phase = "zargon"
   board banner: "Zargon's turn. Type go in Claude."
Dave types ZT --> Claude: get_situation -> decides -> zargon_turn(...)
   server: moves, rolls, writes pending + fx --> board animates, players click Defend
last defense (or Claude writes zargonDone with nothing to defend) --> server starts next round --> heroes again
```

If no monsters are on the board, the round skips Zargon automatically (already true in M1).
Requests (`Search treasure`, `Ask Zargon`) show "Ask Claude: type resolve". Claude calls `resolve_request`.

## 9. Persistence and recovery

- One save per campaign, `saves/campaigns/<slug>/session.json`, rewritten atomically after every write (fine at this
  size). `saves/campaigns.json` lists the slots (name, created, last played) and the one played last, which the server
  opens on start; `/api/campaigns` lists, creates and opens them (the opening screens, #67 to #69), switching the one
  store to the slot's file (`DocStore.switch`: boards are told every old document is gone, then sent the new ones,
  so they take the new game whatever its version). The first start after issue #66 moved `saves/session.json` and
  `saves/history/` into the slot `my-campaign`. `--save FILE` plays one file with no slots (tests, screenshots).
  Claude cannot switch or delete campaigns; `get_situation` names the one open (`campaign`).
- The title screen (`web/js/board/title.js`, issue #67) is the board's front door: Continue, New campaign
  (`web/js/board/newcampaign.js`, issue #68: quest book, party and turn order, name; it offers only what
  `GET /api/campaigns/new` lists, from `rules/campaign.new_campaign_options`), Quest book (`web/js/board/questbook.js`,
  issue #69: between quests the players start the next quest with the `start_quest` action; a quest not won has to be played
  again before the next one opens;
  `GET /api/questbook` lists the quests with their status, `rules/campaign.quest_book_status`), Armory
  (`web/js/board/armory.js`), Restart quest (two clicks; the `new_game` action), Settings
  (`web/js/board/settings.js`, issue #70: per browser, in localStorage, as before; the only place the view and the
  3D options are set. Redesigned in issue #157: tabs for Zargon, Board & 3D, Sound and Keys, each marked "This campaign"
  or "This screen only"; each setting's explanation written under it; rows of buttons and switches over real radio and
  checkbox inputs that keep the old ids), the server's version. The rule (Dave, 11 Dec 2026): the board is for playing a quest,
  everything else is on the title screen. So between quests (phase `armory`) the title is up and stays up: once
  the ending scroll is read it opens at the Quest book, a page opened then goes to its menu, and the menu leads with
  the Quest book and the Armory, with no Continue or Restart quest (`closeTitle` keeps it up then, unless a quest
  was just started). The board shows no buttons between quests. While a 3D look is up the board's own 3D view
  stops drawing (`coverBoard` in `web/js/board/view3d.js`). Its look (`web/js/title/backdrop.js`, `web/css/title.css`; Settings
  "Title screen", localStorage `hq.titleStyle`): The Hall by default, the four hero models in a torchlit hall with
  Zargon looming behind; Zargon's Gaze, Zargon close up in red light with fog and lightning; or Plain, the menu over
  the dimmed game (and what a browser without WebGL gets). The two 3D looks are their own small three.js scene
  (`web/js/title/stage.js`), apart from the game's 3D board, made when the title shows and freed when it closes.
  The panels (Load, New campaign, Quest book, Settings, Credits, Armory) wear the 3D HUD's look (issue #210, the end
  of `web/css/title.css`): one forged iron frame with gold rivets and its name on a plaque, a round Back in the corner
  (Esc), gold for the main action and red for Delete; the logo stays on the menu. A Load slot shows the quests won as
  pips out of the book's size (`questBookSize` in `/api/campaigns`); the quest book shows seals and, during a quest,
  the parchment of the quest in play (the public board's; other quests' parchments are never sent); Credits is a scroll.
  Heroes may have names the players gave them (issue #98:
  `campaign.heroes[hid].name`, copied into game/state; the server's messages go through `rules/figures.label`,
  `the` and `The`, the board's through `HERO_META[id].label` and `theHero`). Shortcut keys (web/js/board/keys.js): Space rolls to move, Enter ends the turn, U, A, C, T, D, P and Z for take back, attack, cast, the three searches and Ask Zargon; a key only presses its own action bar button, so it can do nothing the bar does not offer, and it is off while typing or while a pop-up or the title screen is up. Each button shows its key, and Settings lists them. Enter and Space (like Escape or a click) close a scroll or an enlarged card first, so the key that closes one does nothing else. Right-click shows no browser menu on the board (text boxes keep it). A quest that starts the heroes away from the stairway (Quests 6 and 9, the quest's `start`) keeps it hidden until a hero sees one of its squares: `board.stairsHidden` in game/state (hqgm.rules.reveal `stairs_hidden` / `stairs_check`), and while it is set the browser gets no `board.stairs` (hqgm.server `hide_stairs`); the rules and Claude still use it, Load
  campaign (each slot's public summary, `hqgm.slots.summary`), Credits. `DELETE /api/campaigns/{slug}` moves the
  slot's folder to `saves/deleted/` and refuses the open campaign. When a campaign is opened every board reloads
  (its game/state goes away first, `DocStore.switch`), which resets everything the page had seen of the old game.
- Game sets (`data/sets.json`, `hqgm/sets.py`, issue #66): a set brings heroes, monster types, card printings (by
  year) and a quest book (`data/quests/<folder>/`). A campaign plays one quest book (`campaign.questBook`) and takes
  its party, 1 to 4 different heroes, from the sets it turns on (`campaign.heroSets`). Lookups by id see every set
  (a save always finds what it names); what is offered (armory, default party, the board's card pictures) follows
  the open campaign's sets.
- Rolling backups (M2, `hqgm/backups.py`): a store listener writes the whole store to
  `saves/history/<save stem>-<YYYYmmdd-HHMMSS-micro>-r<round>.json` whenever `game/state.round` changes
  (new round, quest restart, new game), keeping the newest 50 per save. Same format as the save file.
- Restore is CLI only, with the server stopped: `python -m hqgm --restore <file or name>` (then starts as
  usual), `--list-backups` to see them. The replaced save is kept as `...-prerestore.json`. The restored
  `game/state` gets `rev` past both saves and `by = "restore"` so a board tab left open accepts it.
  A live MCP `undo_to(round)` is deferred: restoring under a running board needs the M4 intent model.
  `--campaign <slug>` works on another campaign slot than the one played last (and opens it).
- A save that cannot be read (issue #114) is never opened and never written: `DocStore.switch` reads the new file
  before it changes anything (`hqgm.store.read_save`, `SaveUnreadable`), so Load answers `409 save-unreadable`
  with the open campaign still open, and the start stops with a message instead of a traceback. Both name the
  newest round backup and the `--restore` command for it. A `campaigns.json` that cannot be read is set aside as
  `campaigns.corrupt-<when>.json` and rebuilt from the slot folders (named after the folders).
- `python -m hqgm --save saves/other.json` runs a separate campaign.

## 10. Zargon plays by himself (issue #105)

The server moves the pieces; Claude is Zargon's voice and temper. Steps 1 to 3 are done.

Since issue #157 the Settings screen asks "Who plays Zargon?" with three cards made of the two stored settings:
"Claude, in the Claude app" (`autoZargon` off), "The table, in silence" (on, no `zargonVoice`) and "The table, with
Claude as his voice" (on, with a model; the model and whether Claude can be reached show under that card only).
Choosing a card sets the voice before `autoZargon`, so a turn that starts at once has its voice.

- **Step 1, the built-in Zargon (no AI).** With the campaign's setting "Zargon plays by himself" on (game/state
  `autoZargon`, changed with the `auto_zargon` action from the Settings screen, off by default, carried from quest
  to quest), `hqgm/auto_zargon.py` listens to the store. When `next_step` says Zargon's turn is due it waits
  `PAUSE` seconds and plays it in one change. `hqgm/rules/tactics.py` decides for one monster at a time, on the
  board as the earlier ones left it, and hands each decision to `zargon.TurnInPlay`, the same checked turn
  `zargon_turn` uses. A monster attacks the hero with a grudge on them (`favour`, from step 2) or the
  weakest in reach, otherwise walks closer over explored squares. A quest monster with Dread spells casts them in
  the quest's order when it sees a hero, and flees with Escape when wounded or cornered.
- While it is the server's turn to act, `next_step` answers `wait` with `auto: "zargon_turn"`, so Claude leaves the
  turn alone, and the board gets `options.zargonPlays` and does not ask for "go".
- If the turn fails (a bug, or three version conflicts in a row) the setting turns itself off and the board asks for
  "go" again: the game never hangs.
- Requests that need a ruling and quest endings still wait for "go".
- **Step 2, his words from Claude.** A second setting (game/state `zargonVoice`, the `zargon_voice` action: `opus`,
  `sonnet`, `haiku` or `""`) lets Claude speak for him. Off by default: it costs money.
  - One request a turn, one JSON answer (`rules/brief.py` `SCHEMA`): a line, a grudge, a wish for a Dread spell, notes to
    add and to drop. `check_answer` keeps only what makes sense on the board. The wish is tried first by its caster and
    the built-in choice stands when it is not worth casting.
  - The report he gets (`brief`) holds only what the players can see, so he cannot give away a hidden room.
  - `zargon_voice.py` asks as soon as the turn is due and waits `LIMIT` (10) seconds at most. Later than that the
    monsters move with the built-in tactics and his last grudge, and the line is said when it comes.
  - When a hero falls or a named monster dies he gets one extra line, at most once a round. So two requests a round is
    the most.
  - `zargon/memory` is his notebook: notes (400 words at most), his last lines, his grudge, and the number and cost of
    the answers so far. It belongs to the campaign, outlives quests, and never goes to a browser.
  - `mind.py` is the only module that knows the Anthropic SDK or a model id (`Mind` is the interface). Refusal
    fallbacks are on where the model has them. No answer (no account, an API error, a refusal) means a silent turn and
    one line in the log until he speaks again.
  - The key is `HQGM_ANTHROPIC_API_KEY`, or whatever the SDK finds (`ant auth login`). `/api/zargon` tells the Settings
    screen whether he can speak and what the campaign has spent.
  - His texts are in `data/`, read for every request, so they can be edited while the server runs.
    `scripts/compare_voices.py` runs the models side by side on the same six moments.
- **Step 3, questions and endings on the board.** `rules/zargon.does_alone` says what the server should do for Zargon now:
  `zargon_turn`, `end_quest` or `answer`. `auto_zargon.py` does it, one thing at a time.
  - **Ask Zargon** opens a box; the words go into the request (`text`). With a voice, Claude answers once: he gets what the
    table can see, the party's cards and the rules sheet `data/zargon_rules.md`, never his notebook, as the players
    choose the words. The answer is a scroll (`note`, kind `answer`) read aloud, and changes nothing on the board. No answer
    within 25 seconds leaves the question for "go" (`unanswered`), and it does not hold up the monsters.
  - **End the quest** is a button as soon as a quest is won or lost, with or without Claude (`end_quest` action, kept in
    `ending` until the server closes the quest). If a hero fell and somebody survived, the players first say who carries
    their things home: it cannot be undone and the save does not know who was in the room.
  - With "Zargon plays by himself" on, the quest ends without the button once every hero is home, escaped or fallen and there
    is nothing to decide (`rules/ending.ends_alone`). A quest won with heroes still in the dungeon (Quest 10) waits for them.
  - One request gives both last words. Mentor, who opens every quest, closes it on the ending scroll, in the story voice;
    Zargon then says a parting line in his own (logged too). They may take 15 seconds; without them the scroll has the plain
    words.
  - Still for "go": a spell request, and a search in a quest whose wandering monster has no stat card (none today).
- His texts: `data/zargon_character.md` (who he is) plus one per task, `zargon_turn.md`, `zargon_ending.md`, `zargon_question.md`.

## 11. Security

- Bind 127.0.0.1. The MCP SDK's DNS-rebinding protection stays on (host defaults to 127.0.0.1).
- Browsers cannot write `zargon/*` and never see notes, deck contents or (since M3) the quest map.
- `/api/tts` speaks only the text it is sent and reads no document (section 3.2).
- The quest editor (`/editor`, `/api/editor/...`, section 3.4) sends whole quest files, notes included: it answers
  only requests from this computer's own address (127.0.0.1, ::1), never the phones.
- Only this computer's names reach the server (issue #116): a request whose Host header is not one of them is
  refused (`TrustedHostMiddleware`; `server.LOCAL_HOSTS`, plus the bind address, and for `--host 0.0.0.0` the
  home-network address and computer name, `__main__._allowed_hosts`; `--allow-host NAME` adds one). That stops
  DNS rebinding. A page of another site cannot play either: a WebSocket, or a POST/DELETE, whose `Origin` is not
  this server is refused (`server.SameOriginOnly`, close code 4403 / HTTP 403). Requests without an Origin
  (MCP clients, the relay, scripts) pass.
- Home-network play: `scripts/run.ps1` starts with `--host 0.0.0.0`. There is no token: anyone on the home
  network who can open the board can play, and `/mcp` shows the quest's secrets. Phones as controllers (#106,
  section 3.3) add no new risk (a phone could already open the board); Dave decided on no token unless the game is
  ever put on the internet.

## 12. Testing

- Unit: store semantics, deck rules, every rules module (table-driven, e.g. "orc at (14,8) with Move 8
  can reach (9,9) through open door V:16:9").
- The board's JavaScript (issue #123): `scripts/check_js.py` runs ESLint (`eslint.config.mjs`, the recommended
  rules) and the TypeScript checker (`jsconfig.json`, checkJs, nothing emitted) from `node_modules` (`npm ci`;
  versions pinned in `package.json` and `package-lock.json`). The board has no type annotations, so only the
  checker's error codes that always mean a mistake fail (missing names, imports or exports, a const assigned, a
  name declared twice); `--all` lists the rest. CI runs it, and the browser tests marked `smoke` (with no 3D, `hq.no3d`).
- Static checks: `ruff check hqgm tests scripts` and `mypy` (the rules against the TypedDicts in
  `hqgm/rules/schema.py`, plus actions, roster, cards, quests and migrations; `actions.game_state` is where the
  store's plain dicts become typed). Both must be clean, like the tests. `tests/test_schema.py` checks at run
  time that every key the code writes is declared.
- Server: TestClient WebSocket tests for access control and push updates.
- MCP: `scripts/smoke_mcp.py` against a running server; `tests/test_mcp.py` runs the same checks with the SDK
  client against uvicorn on a free port (`live_server` fixture), directly and through the stdio relay.
- UI smoke (`tests/ui/`, one file per topic since issue #160): Playwright headless (own Chromium, else installed Edge or Chrome) plays
  round 1: the page cannot read the quest map or write game/state; roll to move, a walk out of the stairway
  and door H:3:18 through server steps, a search request resolved over MCP, four End turns, the ZT banner,
  a Zargon attack written over MCP and defended from the battle panel, round 2 started by the server, and
  two round backups. Skipped without Playwright or a browser.
- Golden games (M4, `tests/test_golden_game.py`): `tests/golden/gen_game1.js` runs the M2 board.js (every rule
  still in the browser) in Node; a bot plays a whole Quest 1 game for heroes and Zargon on a fixed dice stream
  and records every action with the state after it. The Python rules replay the same actions and dice
  (`dice.set_rng`, tests only) and must match after every action. A deliberate bug in a rule makes the test
  name the exact action where the states split.
- Golden reveals (M3, `tests/test_reveal.py`): the same idea for line of sight and reveals.

## 13. Known gaps carried over from the artifact

From the reference doc section 10 (spell picker, potion and give buttons done in M6; quest number from
game/state since M3): no campaign carry-over or armory screen (done in M7); equipment bonuses (armor, artifacts like the Talisman) are applied by hand when gained;
no sound; no animation for spells that kill without combat dice. The Rogue (2022 expansion) waits for
M9: the project covers the 2021 base game first.
