"use strict";
// ---------- Fixed gameboard (the printed board, same for every quest) ----------
const W = 26, H = 19, CS = 40, PAD = 0;
const SLOW = 1.1;                       // global animation slow-down (1 = original speed); keep --slow in the CSS in step
const T = ms => Math.round(ms * SLOW);
const ROOMS = {
  A:[[1,1,4,3]], B:[[5,1,8,3]], C:[[1,4,4,8]], D:[[5,4,8,8]], E:[[9,1,11,5]],
  F:[[14,1,16,5]], G:[[17,1,20,4]], H:[[21,1,24,4]], I:[[17,5,20,8]], J:[[21,5,24,8]],
  K:[[10,7,15,11]],
  L:[[1,10,4,13]], M:[[5,10,6,12]], N:[[7,10,8,12]], O:[[1,14,4,17]], P:[[5,13,8,17]], Q:[[9,13,11,17]],
  R:[[14,13,17,17]], S:[[17,10,20,12],[18,13,20,13]], T:[[21,10,24,13]], U:[[18,14,20,17]], V:[[21,14,24,17]]
};
const REGION = Array.from({length:H}, () => Array(W).fill(null));
for (const [k, rects] of Object.entries(ROOMS)) for (const [x1,y1,x2,y2] of rects)
  for (let y=y1; y<=y2; y++) for (let x=x1; x<=x2; x++) REGION[y][x] = k;
const reg = (x,y) => REGION[y][x];
const inB = (x,y) => x>=0 && y>=0 && x<W && y<H;

// Heroes and monster types come from the server (/api/roster, hqgm/roster.py: data/heroes.json and
// data/monsters.json), loaded once at boot before the first render (loadRoster).
// HERO_META[id] = {label, init, color, role, spellSchools, abilities}; MON_META[type] = [name, abbr].
const HERO_META = {};
const MON_META = {};
const spellSchoolsOf = hid => (HERO_META[hid] && HERO_META[hid].spellSchools) || [];
const hasAbility = (hid, a) => ((HERO_META[hid] && HERO_META[hid].abilities) || []).includes(a);
async function loadRoster() {
  const r = await (await fetch("/api/roster")).json();
  Object.assign(HERO_META, r.heroes);
  for (const [t, m] of Object.entries(r.monsters)) MON_META[t] = [m.name, m.abbr];
}
// Allies (playtest, 28 Nov 2026): figures on the heroes' side that are not heroes, in S.allies. Quest 2's Sir
// Ragnar: his escort (the hero who opened his cell) moves him after their own turn; monsters attack him.
const ALLY_META = { ragnar: { label: "Sir Ragnar", color: "#8a6d1f", init: "R" } };
const allyMeta = a => ALLY_META[a.id] || { label: a.name || a.id, color: "#8a6d1f", init: (a.name || a.id)[0].toUpperCase() };
const livingAllies = () => Object.values((S && S.allies) || {}).filter(a => a.alive !== false);
const allyAt = (x, y) => livingAllies().find(a => a.x === x && a.y === y);
const escortedBy = hid => livingAllies().find(a => a.escort === hid);
// Who a pending attack or a battle-panel figure is: a hero, or an ally (same id space in S.pending).
function figMeta(id) {
  if (HERO_META[id]) return HERO_META[id];
  const a = ((S && S.allies) || {})[id];
  return a ? allyMeta(a) : { label: id, color: "#555", init: "?" };
}
const theFig = id => HERO_META[id] ? "the " + HERO_META[id].label : figMeta(id).label;
const FURN_LABEL = { tomb:"Tomb", chest:"Chest", table:"Table", sorcerers_table:"Sorcerer's table", fireplace:"Fireplace",
  throne:"Throne", rack:"Rack", bookcase:"Bookcase", alchemists_bench:"Alchemist's bench", weapons_rack:"Weapons rack", cupboard:"Cupboard" };

// ---------- State ----------
let db = null, S = null;   // S = game/state. The private quest map never reaches the browser (M3).
let selected = null;        // selected monster id
let busy = false;           // animating a move
let resetArmed = false;
const peek = () => location.hash === "#zargon";
const $ = id => document.getElementById(id);
const K = (x,y) => x + "," + y;
const edgeKey = (d,x,y) => d + ":" + x + ":" + y;  // V:x:y = between (x-1,y)|(x,y); H:x:y = between (x,y-1)/(x,y)

function setStatus(t) { $("status").textContent = t; }
function showMsg(t) { const m = $("msg"); if (!t) { m.hidden = true; return; } m.hidden = false; m.textContent = t; }

// ---------- Geometry helpers ----------
function edgeBetween(ax,ay,bx,by) {
  if (ax !== bx) return edgeKey("V", Math.max(ax,bx), ay);
  return edgeKey("H", ax, Math.max(ay,by));
}
function doorState(key) { return S && S.doors ? S.doors[key] : undefined; }
function isWallEdge(d,x,y) {           // true if the printed board has a wall here
  if (d === "V") { if (x<=0 || x>=W) return true; return reg(x-1,y) !== reg(x,y); }
  if (y<=0 || y>=H) return true; return reg(x,y-1) !== reg(x,y);
}
function edgeBlocks(d,x,y) {           // wall that is not an open door
  if (!isWallEdge(d,x,y)) return false;
  return doorState(edgeKey(d,x,y)) !== "open";
}
// The public part of the quest map lives in S.board (name, goal, stairs, rock); the server puts it there.
const rockSet = () => new Set((S && S.board && S.board.rock) || []);
function revealedBlockedSet() { return new Set(Object.values(S.blocked || {}).map(b => K(b.x,b.y))); }
function furnitureCells() {
  const s = new Set();
  for (const f of Object.values(S.furniture || {})) for (let y=f.y; y<f.y+f.h; y++) for (let x=f.x; x<f.x+f.w; x++) s.add(K(x,y));
  return s;
}
// Melee reach: orthogonally adjacent with no wall or closed door on the shared edge.
function canMelee(ax,ay,bx,by, diagonal) {
  // Staff and Longsword (hero.diagonal, set by the server from the weapon) also reach diagonal neighbours,
  // unless both ways around the shared corner are walled (the line-of-sight corner rule).
  if (diagonal && Math.abs(ax-bx) === 1 && Math.abs(ay-by) === 1) {
    const blocked = (x1,y1,x2,y2) => { const e = edgeBetween(x1,y1,x2,y2).split(":"); return edgeBlocks(e[0], +e[1], +e[2]); };
    return !((blocked(ax,ay,bx,ay) || blocked(bx,ay,bx,by)) && (blocked(ax,ay,ax,by) || blocked(ax,by,bx,by)));
  }
  if (Math.abs(ax-bx)+Math.abs(ay-by) !== 1) return false;
  const e = edgeBetween(ax,ay,bx,by).split(":");
  return !edgeBlocks(e[0], +e[1], +e[2]);
}
// Traps the heroes know about (M7): S.traps = {"x,y": {x, y, kind: pit|spear|block|chest, sprung}}. Hidden
// traps stay on the server and spring when a hero steps on them (hqgm/rules/traps.py).
const knownTraps = () => Object.values((S && S.traps) || {});
const rubbleSet = () => new Set(knownTraps().filter(t => t.kind === "block" && t.sprung).map(t => K(t.x,t.y)));
// Squares a planned path must not cross: a found trap, or an open pit. The hero may still end a move there
// (stepping in on purpose); to get past, jump it or disarm it.
const trapStopSet = () => new Set(knownTraps().filter(t => t.kind !== "chest" && !(t.kind === "block" && t.sprung)).map(t => K(t.x,t.y)));
// A hero with the "disarm" ability (the Dwarf) needs no Tool Kit.
const hasToolKit = (hid) => hasAbility(hid, "disarm") || ((S.items || {})[hid] || []).includes("Tool Kit");
// Where the active hero can land by jumping a trap next to them: [{trap:[x,y], to:[x,y]}].
function jumpLandings(hid) {
  const h = S.heroes[hid], out = [];
  if (!S.turn || (S.turn.moveLeft || 0) < 2 || hasFx(h, "restrained")) return out;
  const rock = rockSet(), sb = revealedBlockedSet(), fc = furnitureCells(), rub = rubbleSet();
  const steps = [[1,0],[-1,0],[0,1],[0,-1]];
  for (const t of knownTraps()) {
    if (t.kind === "chest" || (t.kind === "block" && t.sprung)) continue;
    if (Math.abs(t.x - h.x) + Math.abs(t.y - h.y) !== 1) continue;
    const e = edgeBetween(h.x,h.y,t.x,t.y).split(":");
    if (edgeBlocks(e[0], +e[1], +e[2])) continue;
    for (const [dx,dy] of steps) {
      const lx = t.x+dx, ly = t.y+dy, k = K(lx,ly);
      if (!inB(lx,ly) || (lx === h.x && ly === h.y)) continue;
      const e2 = edgeBetween(t.x,t.y,lx,ly).split(":");
      if (edgeBlocks(e2[0], +e2[1], +e2[2])) continue;
      if (rock.has(k) || sb.has(k) || fc.has(k) || rub.has(k) || monsterAt(lx,ly) || heroAt(lx,ly)) continue;
      out.push({ trap: [t.x,t.y], to: [lx,ly] });
    }
  }
  return out;
}
// Found, unsprung traps the active hero could disarm now (the Dwarf, or a Tool Kit; an action).
function disarmable(hid) {
  const h = S.heroes[hid];
  if (!S.turn || S.turn.actionDone || !hasToolKit(hid)) return [];
  return knownTraps().filter(t => {
    if (t.sprung) return false;
    if (t.kind === "chest") return canMelee(h.x,h.y,t.x,t.y);
    if (Math.abs(t.x - h.x) + Math.abs(t.y - h.y) !== 1) return false;
    const e = edgeBetween(h.x,h.y,t.x,t.y).split(":");
    return !edgeBlocks(e[0], +e[1], +e[2]) && !monsterAt(t.x,t.y) && !heroAt(t.x,t.y);
  });
}
const TRAP_NAME = { pit: "pit trap", spear: "spear trap", block: "falling block trap", chest: "trapped chest" };
// Fog of war: what the heroes have explored. A revealed room (S.rooms) or a corridor square a hero has seen
// (S.seenCells, kept by the server for the rest of the quest). Games saved before the fog have no seenCells:
// they show no fog. The #zargon peek view shows everything.
function exploredSet() {
  if (!S || !Array.isArray(S.seenCells) || peek()) return null;
  const out = new Set(S.seenCells), rooms = S.rooms || {};
  for (let y=0; y<H; y++) for (let x=0; x<W; x++) { const r = reg(x,y); if (r && rooms[r]) out.add(K(x,y)); }
  const st = S.board && S.board.stairs;
  if (st) for (const [dx,dy] of [[0,0],[1,0],[0,1],[1,1]]) out.add(K(st.x+dx, st.y+dy));
  return out;
}
function monsterAt(x,y) { return Object.values(S.monsters || {}).find(m => m.x===x && m.y===y); }
function heroAt(x,y, except) { return Object.entries(S.heroes).find(([id,h]) => h.alive && h.x===x && h.y===y && id!==except); }
function isStairs(x,y) { const st = S && S.board && S.board.stairs; return !!st && x>=st.x && x<st.x+2 && y>=st.y && y<st.y+2; }

// Line of sight and reveals run on the server since M3 (hqgm/rules/geometry.py, hqgm/rules/reveal.py):
// they need the private quest map. The board asks with db.act("step" | "open_door" | "new_game").
// A door key "V:x:y" / "H:x:y" is all the board needs to draw a door and find its two squares.
function parseDoor(key) { const [d, x, y] = key.split(":"); return { key, d, x: +x, y: +y }; }
function doorCells(d) { return d.d === "V" ? [d.x-1,d.y,d.x,d.y] : [d.x,d.y-1,d.x,d.y]; }

// ---------- Movement ----------
function reachable(hid) {
  const h = S.heroes[hid];
  // Vines (Creeping Grasp) hold the hero in place; Pass Through Rock ignores walls (but never offers an end
  // square in solid rock); Veil of Mist passes monsters (but never ends on one). The server checks each step.
  const held = hasFx(h, "restrained"), throughWalls = hasFx(h, "passThroughRock"), veil = hasFx(h, "veilOfMist");
  const left = held ? 0 : (S.turn.moveLeft || 0);
  // Only what the heroes know: revealed blocked squares and furniture. Anything still hidden is caught
  // by the server when the step is sent, and the move stops there.
  const rock = rockSet(), sb = revealedBlockedSet(), fc = furnitureCells(), rub = rubbleSet(), stop = trapStopSet();
  const known = exploredSet();          // fog: only squares the heroes have explored (Pass Through Rock excepted)
  const dist = new Map([[K(h.x,h.y), 0]]), prev = new Map();
  const qq = [[h.x,h.y]];
  while (qq.length) {
    const [x,y] = qq.shift(); const d = dist.get(K(x,y));
    if (d >= left) continue;
    if (d > 0 && stop.has(K(x,y))) continue;          // a known trap: step onto it, but never through it
    for (const [nx,ny] of [[x+1,y],[x-1,y],[x,y+1],[x,y-1]]) {
      if (!inB(nx,ny) || dist.has(K(nx,ny))) continue;
      const e = edgeBetween(x,y,nx,ny).split(":");
      if (!throughWalls && edgeBlocks(e[0], +e[1], +e[2])) continue;
      if ((!throughWalls && rock.has(K(nx,ny))) || sb.has(K(nx,ny)) || fc.has(K(nx,ny)) || rub.has(K(nx,ny)) || (!veil && monsterAt(nx,ny))) continue;
      if (known && !throughWalls && !known.has(K(nx,ny))) continue;
      dist.set(K(nx,ny), d+1); prev.set(K(nx,ny), K(x,y)); qq.push([nx,ny]);
    }
  }
  const ends = new Map();
  for (const [k,d] of dist) {
    if (d === 0) continue;
    const [x,y] = k.split(",").map(Number);
    if ((heroAt(x,y,hid) || allyAt(x,y)) && !isStairs(x,y)) continue;  // may pass over heroes and allies, not stop on them
    if (monsterAt(x,y) || rock.has(k)) continue;      // Veil of Mist / Pass Through Rock: never end there
    ends.set(k, d);
  }
  return { ends, prev };
}
// Where an ally can go with what is left of his roll: like a hero, but he never steps onto a known trap and
// has no spells to help him. The server checks every step (hqgm/rules/allies.py).
function allyReachable(a) {
  const left = (S.turn && S.turn.allyLeft) || 0;
  const rock = rockSet(), sb = revealedBlockedSet(), fc = furnitureCells(), rub = rubbleSet(), stop = trapStopSet();
  const known = exploredSet();
  const dist = new Map([[K(a.x,a.y), 0]]), prev = new Map(), qq = [[a.x,a.y]];
  while (qq.length) {
    const [x,y] = qq.shift(); const d = dist.get(K(x,y));
    if (d >= left) continue;
    for (const [nx,ny] of [[x+1,y],[x-1,y],[x,y+1],[x,y-1]]) {
      const k = K(nx,ny);
      if (!inB(nx,ny) || dist.has(k)) continue;
      const e = edgeBetween(x,y,nx,ny).split(":");
      if (edgeBlocks(e[0], +e[1], +e[2])) continue;
      if (rock.has(k) || sb.has(k) || fc.has(k) || rub.has(k) || stop.has(k) || monsterAt(nx,ny) || allyAt(nx,ny)) continue;
      if (known && !known.has(k)) continue;
      dist.set(k, d+1); prev.set(k, K(x,y)); qq.push([nx,ny]);
    }
  }
  const ends = new Map();
  for (const [k,d] of dist) {
    if (d === 0) continue;
    const [x,y] = k.split(",").map(Number);
    if (heroAt(x,y) && !isStairs(x,y)) continue;
    ends.set(k, d);
  }
  return { ends, prev };
}
async function moveAlly(a, target) {
  if (busy) return;
  const { ends, prev } = allyReachable(a);
  if (!ends.has(target)) return;
  const steps = pathTo(prev, K(a.x,a.y), target);
  busy = true;
  for (let i = 0; i < steps.length; i++) {
    const [x,y] = steps[i].split(",").map(Number);
    if (!(await act("ally_step", { hero: S.active, ally: a.id, to: [x, y], last: i === steps.length - 1 }))) break;
    render();
    if (!(S.turn && S.turn.allyLeft > 0) || S.turn.allyLeaveBlock) break;    // a trap sprang under him
    await new Promise(r => setTimeout(r, T(110)));
  }
  busy = false;
  render();
}
function pathTo(prev, from, to) {
  const out = []; let k = to;
  while (k && k !== from) { out.unshift(k); k = prev.get(k); }
  return out;
}

// ---------- Effects (M6) ----------
// Spells, potions and Dread spells leave effects on figures: S.heroes[id].effects / S.monsters[id].effects,
// each {kind, src, ...}. The server applies them (hqgm/rules/effects.py); the board only shows them.
const hasFx = (fig, kind) => !!(fig && fig.effects && fig.effects.some(e => e.kind === kind));
const FX_LABEL = {
  attackDice: e => `+${e.n} attack`, defendDice: e => `+${e.n} defend`, rockSkin: () => "Rock Skin", extraAttack: () => "2 attacks",
  moveDice: e => `x${e.mult} move dice`, moveBonus: e => `+${e.n} move`, passThroughRock: () => "Through walls",
  veilOfMist: () => "Veil of Mist", fear: () => "Fear", sleep: () => "Asleep", paralyzed: () => "Paralyzed",
  commanded: () => "Commanded", missTurn: () => "Misses a turn", dreadlights: () => "Dreadlights", restrained: () => "Vines" };
const FX_BAD = new Set(["fear", "sleep", "paralyzed", "commanded", "missTurn", "dreadlights", "restrained"]);
function fxChips(fig) {
  const list = (fig && fig.effects) || [];
  if (!list.length) return "";
  return `<div class="fxchips">${list.map(e => `<span class="fxchip${FX_BAD.has(e.kind) ? " bad" : ""}" title="${esc(e.src)}">${esc((FX_LABEL[e.kind] || (() => e.kind))(e))}</span>`).join("")}</div>`;
}

// ---------- Talking to the server ----------
// Since M4 the board never changes game/state itself: every button sends an intent (db.act) and the
// server applies the rules (hqgm/rules/), rolls the dice (hqgm/dice.py) and answers with the new state.
// The same state is pushed to every other open tab. Sver is the store version of S, so an older copy
// (a push that arrives after a newer reply) never replaces a newer one.
let Sver = 0;
let acting = Promise.resolve();       // intents go one at a time, in click order
function adopt(data, version) {
  if (!data || version < Sver) return false;
  S = JSON.parse(JSON.stringify(data)); Sver = version;
  if (selected && !(S.monsters||{})[selected]) selected = null;
  setStatus(`Synced · rev ${S.rev||0}`);
  return true;
}
// Resolves to true when the server applied the intent (S is then the new state), false when the rules
// said no (the reason shows in the footer).
let lastActError = "";
function act(action, args) {
  const p = acting.then(() => db.act(action, args)).then(res => { adopt(res.data, res.version); lastActError = ""; return true; }, e => {
    lastActError = e && e.code === "illegal" ? e.message : "Server error: " + (e && (e.message || e.code) || e);
    setStatus(lastActError);
    return false;
  });
  acting = p.then(() => {}, () => {});
  return p;
}
async function send(action, args) { const ok = await act(action, args); render(); return ok; }

// ---------- Turn flow ----------
const aliveOrder = () => S.order.filter(id => S.heroes[id].alive);
function endTurn() { selected = null; return send("end_turn", { hero: S.active }); }
function rollMove() { return send("roll_move", { hero: S.active }); }
async function moveHero(target) {
  if (busy) return;
  const hid = S.active, h = S.heroes[hid];
  const { ends, prev } = reachable(hid);
  if (!ends.has(target)) return;
  const steps = pathTo(prev, K(h.x,h.y), target);
  busy = true;
  // One server step per square: the server moves the hero and reveals what they now see, so rooms and
  // corridors open up square by square. A step into something hidden is refused and the move stops.
  // "last" lets the server apply the end-of-move rules (not on another hero; no more moving after acting).
  for (let i = 0; i < steps.length; i++) {
    const [x,y] = steps[i].split(",").map(Number);
    if (!(await act("step", { hero: hid, to: [x, y], last: i === steps.length - 1 }))) break;
    render();
    // A trap sprang: the turn ended, the move ended (a pit), or the hero must now pick a square off the rubble.
    if (S.active !== hid || !S.turn || !(S.turn.moveLeft > 0) || S.turn.leaveBlock) break;
    await new Promise(r => setTimeout(r, T(110)));
  }
  busy = false;
  render();
}
function undoMove() { return send("undo_move", { hero: S.active }); }
async function openDoor(key) {
  // The server opens it and reveals both sides (it knows what is behind the door; the board does not).
  if (busy) return;
  busy = true;
  await act("open_door", { hero: S.active, key });
  busy = false;
  render();
}
function attack(mid) { return send("attack", { hero: S.active, monster: mid }); }
function request(kind) { return send("request", { hero: S.active, kind }); }
function defend(pid) {
  // The Defend button stays locked until this attack's animation has played (pendingReady).
  if (!(S.pending||[]).length || S.pending[0].id !== pid || !pendingReady(pid)) return;
  return send("defend", { pid });
}

// ---------- Rendering ----------
const svgNS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent, text) {
  const e = document.createElementNS(svgNS, tag);
  for (const [k,v] of Object.entries(attrs||{})) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
function shieldSvg(fill, stroke) {
  return `<svg viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/></svg>`;
}
function faceHtml(f, hl) {
  const cls = "die" + (hl ? " hit" : "");
  if (f === "skull") return `<span class="${cls}" title="Skull">&#9760;</span>`;
  if (f === "white") return `<span class="${cls}" title="White shield">${shieldSvg("#fff","#222")}</span>`;
  return `<span class="${cls}" title="Black shield">${shieldSvg("#1b1b1b","#1b1b1b")}</span>`;
}
function renderDice() {
  const d = S && S.dice, box = $("dice");
  if (!d) { box.innerHTML = `<span class="label">No roll yet</span><div class="faces"></div>`; return; }
  let faces = "";
  if (d.red) faces = d.red.map(n => `<span class="die red">${n}</span>`).join("");
  if (d.combat) faces = d.combat.map(f => faceHtml(f, f===d.mark)).join("");
  if (d.vs && d.vs.length) faces += `<span style="align-self:center;color:var(--ink-dim)">vs</span>` + d.vs.map(f => faceHtml(f, f===d.vsMark)).join("");
  box.innerHTML = `<span class="label">${esc(d.label)}</span><div class="faces">${faces}</div>`;
  const sig = JSON.stringify(d);
  if (lastDiceSig !== undefined && sig !== lastDiceSig && !reduceMotion()) {
    box.querySelectorAll(".die").forEach((die, i) => {
      const fin = die.innerHTML, red = die.classList.contains("red");
      die.classList.add("tumble");
      const iv = setInterval(() => { die.innerHTML = red ? String(1 + Math.floor(Math.random()*6)) : faceInner(FACES[Math.floor(Math.random()*6)]); }, 70);
      setTimeout(() => { clearInterval(iv); die.innerHTML = fin; die.classList.remove("tumble"); die.classList.add("landed"); }, T(420 + i*90));
    });
  }
  lastDiceSig = sig;
}
let lastDiceSig;
const FACES = ["skull","skull","skull","white","white","black"];
function faceInner(f) { return f === "skull" ? "&#9760;" : f === "white" ? shieldSvg("#fff","#222") : shieldSvg("#1b1b1b","#1b1b1b"); }
const reduceMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };
function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ "&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;" })[c]); }

function renderBoard() {
  const svg = $("board"); svg.innerHTML = "";
  svg.setAttribute("viewBox", `0 0 ${W*CS} ${H*CS}`);
  const g = el("g", {}, svg);
  const rock = rockSet();
  const myTurn = S && S.phase === "heroes" && S.turn && !busy;
  // floor
  for (let y=0; y<H; y++) for (let x=0; x<W; x++) {
    const r = reg(x,y);
    let fill = r ? "#e8dbbd" : "#b3ac9f";
    if (peek() && rock.has(K(x,y))) fill = "#6b5560";
    el("rect", { x:x*CS, y:y*CS, width:CS, height:CS, fill, stroke:"#00000022", "stroke-width":1 }, g);
  }
  // stairs
  const stairs = S.board && S.board.stairs;
  if (stairs) {
    const sx = stairs.x*CS, sy = stairs.y*CS;
    el("rect", { x:sx+2, y:sy+2, width:CS*2-4, height:CS*2-4, fill:"#8a7f70", stroke:"#3a2f28", "stroke-width":2 }, g);
    for (let i=1; i<6; i++) el("line", { x1:sx+4, y1:sy+i*CS*2/6, x2:sx+CS*2-4, y2:sy+i*CS*2/6, stroke:"#3a2f28", "stroke-width":2 }, g);
  }
  // reachable highlight
  let reach = null;
  const escorted = myTurn && S.turn.allyRoll != null ? escortedBy(S.active) : null;
  if (escorted && S.turn.allyLeft > 0) {
    for (const [k] of allyReachable(escorted).ends) {
      const [x,y] = k.split(",").map(Number);
      const r = el("rect", { x:x*CS+3, y:y*CS+3, width:CS-6, height:CS-6, rx:5, fill:"#d1a84c55", stroke:"#d1a84c", "stroke-width":1.5, class:"cell-hot ally-reach" }, g);
      r.addEventListener("click", () => moveAlly(escorted, k));
    }
  } else if (myTurn && S.turn.moveLeft > 0) {
    reach = reachable(S.active);
    for (const [k] of reach.ends) {
      const [x,y] = k.split(",").map(Number);
      const r = el("rect", { x:x*CS+3, y:y*CS+3, width:CS-6, height:CS-6, rx:5, fill:"#d1a84c55", stroke:"#d1a84c", "stroke-width":1.5, class:"cell-hot" }, g);
      r.addEventListener("click", () => moveHero(k));
    }
  }
  // furniture
  const furn = Object.values(S.furniture||{});
  const hidF = [];   // the #zargon peek view no longer gets hidden furniture (the quest map stays on the server)
  for (const [list, ghost] of [[furn,false],[hidF,true]]) for (const f of list) {
    const gg = el("g", { opacity: ghost ? .35 : 1 }, g);
    el("rect", { x:f.x*CS+4, y:f.y*CS+4, width:f.w*CS-8, height:f.h*CS-8, rx:4, fill: f.t==="chest" ? "#8b5a2b" : "#6e5a4b", stroke:"#2b211b", "stroke-width":2, "stroke-dasharray": ghost ? "5 4" : "" }, gg);
    const lbl = FURN_LABEL[f.t];
    const tall = f.h > f.w, room = (tall ? f.h : f.w) * CS - 10;
    const fs = Math.max(7, Math.min(12, room / (lbl.length * 0.56)));
    const tx = (f.x+f.w/2)*CS, ty = (f.y+f.h/2)*CS;
    el("text", { x:tx, y:ty+fs*0.35, "text-anchor":"middle", "font-size": fs.toFixed(1), fill:"#f2ebdb", "font-weight":700, transform: tall ? `rotate(-90 ${tx} ${ty})` : "" }, gg, lbl);
  }
  // blocked squares
  const blk = Object.values(S.blocked||{});
  const hidB = [];
  for (const [list, ghost] of [[blk,false],[hidB,true]]) for (const b of list) {
    const gg = el("g", { opacity: ghost ? .35 : 1 }, g);
    el("rect", { x:b.x*CS+1, y:b.y*CS+1, width:CS-2, height:CS-2, fill:"#4a4040", stroke:"#1e1818", "stroke-width":2 }, gg);
    el("path", { d:`M${b.x*CS+6} ${b.y*CS+6} L${b.x*CS+CS-6} ${b.y*CS+CS-6} M${b.x*CS+CS-6} ${b.y*CS+6} L${b.x*CS+6} ${b.y*CS+CS-6}`, stroke:"#9b8f8f", "stroke-width":3 }, gg);
  }
  // traps the heroes know about (S.traps). Found: dashed outline; sprung pit: the hole; rubble: fallen stone.
  for (const t of knownTraps()) {
    const x = t.x*CS, y = t.y*CS;
    const gg = el("g", { "pointer-events": "none" }, g);
    if (t.kind === "chest") {
      el("circle", { cx:x+CS-9, cy:y+9, r:8, fill:"#c2410c", stroke:"#2b1a0e", "stroke-width":1.5 }, gg);
      el("text", { x:x+CS-9, y:y+13, "text-anchor":"middle", "font-size":12, "font-weight":800, fill:"#fff" }, gg, "!");
    } else if (t.kind === "pit" && t.sprung) {
      el("rect", { x:x+3, y:y+3, width:CS-6, height:CS-6, rx:4, fill:"#1c1512", stroke:"#5b3a26", "stroke-width":3 }, gg);
      el("rect", { x:x+9, y:y+9, width:CS-18, height:CS-18, rx:3, fill:"#000", opacity:.55 }, gg);
    } else if (t.kind === "block" && t.sprung) {
      el("rect", { x:x+1, y:y+1, width:CS-2, height:CS-2, fill:"#6b625a", stroke:"#2a2420", "stroke-width":2 }, gg);
      for (const [cx,cy,r] of [[.3,.32,.17],[.68,.3,.14],[.45,.66,.2],[.75,.72,.12]])
        el("circle", { cx:x+cx*CS, cy:y+cy*CS, r:r*CS, fill:"#8d8378", stroke:"#3a322c", "stroke-width":1.5 }, gg);
    } else {
      el("rect", { x:x+4, y:y+4, width:CS-8, height:CS-8, rx:4, fill:"#c2410c22", stroke:"#c2410c", "stroke-width":2, "stroke-dasharray":"5 3" }, gg);
      el("text", { x:x+CS/2, y:y+CS/2+5, "text-anchor":"middle", "font-size":14, "font-weight":800, fill:"#c2410c" }, gg,
        t.kind === "pit" ? "PIT" : t.kind === "spear" ? "\u2191" : "\u25bc");
    }
    el("title", {}, gg, (t.sprung ? "Sprung " : "Found: ") + TRAP_NAME[t.kind]);
  }
  if (myTurn) for (const j of jumpLandings(S.active)) {
    const [lx,ly] = j.to;
    const r = el("rect", { x:lx*CS+5, y:ly*CS+5, width:CS-10, height:CS-10, rx:5, fill:"#4f7fd955", stroke:"#4f7fd9", "stroke-width":2, "stroke-dasharray":"4 3", class:"cell-hot" }, g);
    el("title", {}, r, `Jump the ${TRAP_NAME[(S.traps[K(j.trap[0], j.trap[1])] || {}).kind] || "trap"} to here (2 moves, fails on a skull)`);
    r.addEventListener("click", () => { if (!busy) send("jump", { hero: S.active, trap: j.trap, to: j.to }); });
  }
  // walls
  const wallPath = [];
  for (let y=0; y<H; y++) for (let x=0; x<=W; x++) if (isWallEdge("V",x,y)) wallPath.push(`M${x*CS} ${y*CS}V${(y+1)*CS}`);
  for (let y=0; y<=H; y++) for (let x=0; x<W; x++) if (isWallEdge("H",x,y)) wallPath.push(`M${x*CS} ${y*CS}H${(x+1)*CS}`);
  el("path", { d: wallPath.join(""), stroke:"#7e1d2a", "stroke-width":5, "stroke-linecap":"square", fill:"none" }, g);
  // fog of war over everything unexplored (walls included); known doors, figures and reach highlights on top
  const known = exploredSet();
  if (known) {
    const fog = [];
    // Each square overlaps its neighbours by 1px (no seams); on the board's outer edge it reaches 4px further
    // to hide the outer wall's stroke, without eating into the walls of explored rooms inside.
    for (let y=0; y<H; y++) for (let x=0; x<W; x++) if (!known.has(K(x,y))) {
      const x0 = x*CS - (x === 0 ? 4 : 1), y0 = y*CS - (y === 0 ? 4 : 1);
      const x1 = (x+1)*CS + (x === W-1 ? 4 : 1), y1 = (y+1)*CS + (y === H-1 ? 4 : 1);
      fog.push(`M${x0} ${y0}H${x1}V${y1}H${x0}z`);
    }
    if (fog.length) el("path", { d: fog.join(""), fill: "#15110f", class: "fog", "pointer-events": "none" }, g);
  }
  // doors
  // Only doors the heroes know about are in S.doors; the key says where each one is.
  for (const d of Object.keys(S.doors || {}).map(parseDoor)) {
    const st = S.doors[d.key];
    const vert = d.d === "V";
    const cx = vert ? d.x*CS : (d.x+.5)*CS, cy = vert ? (d.y+.5)*CS : d.y*CS;
    const w = vert ? 12 : 26, hgt = vert ? 26 : 12;
    const gg = el("g", { opacity: st ? 1 : .35 }, g);
    if (st === "open") {
      el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, fill:"#e8dbbd", stroke:"none" }, gg);
      el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, fill:"none", stroke:"#8b5a2b", "stroke-width":2, "stroke-dasharray":"3 3" }, gg);
    } else {
      const canOpen = myTurn && st === "closed" && adjacentToDoor(d);
      const r = el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, rx:2, fill: canOpen ? "#d1a84c" : "#8b5a2b", stroke:"#2b1a0e", "stroke-width":2, class: canOpen ? "cell-hot" : "" }, gg);
      if (canOpen) { r.addEventListener("click", () => openDoor(d.key)); el("title", {}, r, "Open this door"); }
    }
  }
  // fallen heroes: tipped-over token with a skull badge (cosmetic only, does not block movement)
  for (const id of S.order) {
    const hh = S.heroes[id]; if (!hh || hh.alive) continue;
    const cx = (hh.x+.5)*CS, cy = (hh.y+.5)*CS;
    const f = heroFxActive(id, "fall");
    const gg = el("g", { "pointer-events": "none" }, g);
    if (f) el("circle", { cx, cy, r:15, class:"fx-ring red", style:`animation-delay:-${f}ms` }, gg);
    el("ellipse", { cx, cy:cy+5, rx:17, ry:7, fill:"rgba(40,20,20,.28)" }, gg);
    const tok = el("g", { class: "htok " + (f ? "falling" : "lying"), style: f ? `animation-delay:-${f}ms` : "" }, gg);
    el("circle", { cx, cy, r:15, fill: HERO_META[id].color, stroke:"#4a4252", "stroke-width":2.5, opacity:.72 }, tok);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff", opacity:.9 }, tok, HERO_META[id].init);
    el("circle", { cx:cx+12, cy:cy-10, r:8, fill:"#2a0f12", stroke:"#e0483f", "stroke-width":1.5 }, gg);
    el("text", { x:cx+12, y:cy-6, "text-anchor":"middle", "font-size":11, fill:"#f2ebdb" }, gg, "\u2620");
    el("title", {}, gg, `${HERO_META[id].label} has fallen here`);
  }
  // monsters
  const mons = Object.values(S.monsters||{});
  const hidM = [];
  const h = myTurn ? S.heroes[S.active] : null;
  for (const [list, ghost] of [[mons,false],[hidM,true]]) for (const m of list) {
    const adj = h && !ghost && canMelee(h.x,h.y,m.x,m.y, h.diagonal);
    const gg = el("g", { opacity: ghost ? .4 : 1, class: (!ghost) ? "cell-hot" : "" }, g);
    const lu = !ghost && lungeOf("m:" + m.id);
    if (lu) { gg.classList.add("lunge"); gg.setAttribute("style", `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms`); }
    const cx = (m.x+.5)*CS, cy = (m.y+.5)*CS;
    el("circle", { cx, cy, r:16, fill: m.name ? "#1f4d2c" : "#2f6a3c", stroke: selected===m.id ? "#d1a84c" : (adj && !S.turn.actionDone ? "#e0483f" : "#0f2416"), "stroke-width": selected===m.id || (adj && !S.turn.actionDone) ? 4 : 2.5, "stroke-dasharray": ghost ? "4 3" : "" }, gg);
    el("text", { x:cx, y:cy+5, "text-anchor":"middle", "font-size":13, "font-weight":700, fill:"#f2ebdb" }, gg, MON_META[m.t][1]);
    if (!ghost && m.maxBody > 1) for (let i=0; i<m.maxBody; i++)
      el("rect", { x:cx-(m.maxBody*7)/2+i*7, y:cy+12, width:5, height:5, fill: i < m.body ? "#6fae6a" : "#4b3f3f" }, gg);
    if (m.name) el("text", { x:cx, y:cy-19, "text-anchor":"middle", "font-size":11, "font-weight":700, fill:"#1f4d2c" }, gg, m.name);
    const asleep = hasFx(m, "sleep"), skips = m.skipRound != null && m.skipRound === S.round;
    if (asleep || skips) el("text", { x:cx+14, y:cy-10, "text-anchor":"middle", "font-size":12, "font-weight":800, fill:"#86a3e0" }, gg, asleep ? "Zz" : "~");
    if (!ghost) gg.addEventListener("click", () => { selected = selected===m.id ? null : m.id; render(); });
    el("title", {}, gg, `${m.name || MON_META[m.t][0]}  Move ${m.move} · Attack ${m.attack} · Defend ${m.defend} · Body ${m.body ?? m.maxBody}${asleep ? " · ASLEEP" : ""}${skips ? " · misses its next turn" : ""}`);
  }
  // allies (Sir Ragnar): a knight's token with Body pips; a fallen ally lies with a skull badge
  for (const a of Object.values(S.allies || {})) {
    const am = allyMeta(a), cx = (a.x+.5)*CS, cy = (a.y+.5)*CS;
    const gg = el("g", { class: "ally", "data-ally": a.id }, g);
    const lu = lungeOf("a:" + a.id);
    if (lu) { gg.classList.add("lunge"); gg.setAttribute("style", `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms`); }
    if (a.alive === false) {
      el("ellipse", { cx, cy:cy+5, rx:17, ry:7, fill:"rgba(40,20,20,.28)" }, gg);
      el("circle", { cx, cy, r:15, fill: am.color, stroke:"#4a4252", "stroke-width":2.5, opacity:.6 }, gg);
      el("text", { x:cx+12, y:cy-6, "text-anchor":"middle", "font-size":11, fill:"#f2ebdb" }, gg, "\u2620");
      el("title", {}, gg, `${am.label} has fallen here`);
      continue;
    }
    if (escorted && escorted.id === a.id) el("circle", { cx, cy, r:19, fill:"none", stroke:"#d1a84c", "stroke-width":3 }, gg);
    el("rect", { x:cx-15, y:cy-15, width:30, height:30, rx:7, fill: am.color, stroke:"#f2ebdb", "stroke-width":2 }, gg);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff" }, gg, am.init);
    for (let i=0; i<a.maxBody; i++)
      el("rect", { x:cx-(a.maxBody*7)/2+i*7, y:cy+12, width:5, height:5, fill: i < a.body ? "#6fae6a" : "#4b3f3f" }, gg);
    const esc_ = a.escort && HERO_META[a.escort] ? ` · moved by the ${HERO_META[a.escort].label}` : "";
    el("title", {}, gg, `${am.label}  Body ${a.body}/${a.maxBody} · Defend ${a.defend} · cannot attack${esc_}${a.safe ? " · on the stairway" : ""}`);
  }
  // heroes (offset when sharing the stairs)
  const placed = {};
  for (const id of S.order) {
    const hh = S.heroes[id]; if (!hh.alive) continue;
    const k = K(hh.x,hh.y); const n = placed[k] = (placed[k]||0) + 1;
    const off = n > 1 ? [[0,0],[8,-8],[-8,8],[8,8]][n-1] : [0,0];
    const cx = (hh.x+.5)*CS + off[0], cy = (hh.y+.5)*CS + off[1];
    const active = S.active === id;
    const lu = lungeOf("h:" + id);
    const hg = el("g", lu ? { class: "lunge", style: `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms` } : {}, g);
    if (active) el("circle", { cx, cy, r:19, fill:"none", stroke:"#d1a84c", "stroke-width":3 }, hg);
    const r = heroFxActive(id, "rise");
    if (r) el("circle", { cx, cy, r:15, class:"fx-ring green", style:`animation-delay:-${r}ms` }, hg);
    const tok = el("g", { class: "htok" + (r ? " rising" : ""), style: r ? `animation-delay:-${r}ms` : "" }, hg);
    el("circle", { cx, cy, r:15, fill: HERO_META[id].color, stroke:"#f2ebdb", "stroke-width":2 }, tok);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff" }, tok, HERO_META[id].init);
  }
}
function adjacentToDoor(d) {
  const h = S.heroes[S.active]; const [ax,ay,bx,by] = doorCells(d);
  return (h.x===ax && h.y===ay) || (h.x===bx && h.y===by);
}

function renderSide() {
  $("qname").textContent = S && S.board ? `Quest ${S.board.quest}: ${S.board.name}` : "HeroQuest";
  $("round").textContent = S ? `Round ${S.round||1}` : "";
  // banner
  const b = $("banner");
  if (S.phase === "heroes") {
    const hm = HERO_META[S.active];
    b.className = "banner";
    const esc_ = S.turn.allyRoll != null ? escortedBy(S.active) : null;
    let what = esc_ ? (S.turn.allyLeft > 0 ? `Move ${allyMeta(esc_).label}: ${S.turn.allyLeft} square${S.turn.allyLeft===1?"":"s"} left. Click a gold square.` : `${allyMeta(esc_).label} has moved. End the turn.`) :
      !S.turn.moveRoll && !S.turn.actionDone ? "Roll to move, or act first." :
      S.turn.moveLeft > 0 ? `${S.turn.moveLeft} square${S.turn.moveLeft===1?"":"s"} of movement left. Click a gold square.` :
      S.turn.actionDone ? "Action taken. End the turn when ready." : "Movement done. Take an action or end the turn.";
    const fresh = (S.round||1) > 1 && S.active === aliveOrder()[0] && !S.turn.moveRoll && !S.turn.actionDone && !S.turn.moved;
    b.innerHTML = `${fresh ? `<div class="eyebrow">Zargon's turn is over · Round ${S.round}</div>` : ""}<div class="who" style="color:${hm.color}">${hm.label}'s turn</div><div class="what">${esc(what)}</div>`;
  } else if (S.phase === "zargon") {
    b.className = "banner zargon";
    const n = (S.pending||[]).length;
    b.innerHTML = S.zargonDone
      ? `<div class="eyebrow">Monsters have moved</div><div class="who">Zargon's turn: defend!</div><div class="what">Roll defense for the ${n === 1 ? "attack" : n + " attacks"} below. Zargon's turn ends after the last defense.</div>`
      : `<div class="eyebrow">Waiting for Claude</div><div class="who">Zargon's turn</div><div class="what">Zargon's turn. Type ZT in Claude. The board updates when the monsters move.</div>`;
  } else if (S.phase === "armory") {
    b.className = "banner";
    b.innerHTML = `<div class="eyebrow">Between quests</div><div class="who">The armory is open</div><div class="what">Spend your gold on weapons and armor. Ask Claude to load the next quest when everyone is ready.</div>`;
  } else {
    b.className = "banner zargon";
    b.innerHTML = `<div class="who">Quest over</div><div class="what">Ask Claude to end the quest (end_quest), or restart it.</div>`;
  }
  // pending defends
  const pend = S.pending || [];
  $("pending").innerHTML = pend.slice(0, 1).map(p => {
    const m = S.monsters[p.mid]; const mn = m ? (m.name || MON_META[m.t][0]) : (p.mname || "A monster");
    const hm = { label: theFig(p.hero).replace(/^the /, "") }, ready = pendingReady(p.id), who = theFig(p.hero);
    const more = pend.length > 1 ? `<div class="t" style="opacity:.7;font-size:12px">${pend.length - 1} more attack${pend.length === 2 ? "" : "s"} to come</div>` : "";
    return ready ? `<div class="pending"><div class="t">${esc(mn)} attacks ${esc(who)}: ${p.hits} skull${p.hits===1?"":"s"}.</div>
      <div class="pnote">${hm.label} rolls Defend on the battle panel. <a href="#" data-show="${esc(p.id)}">Show attack</a></div>${more}</div>`
      : `<div class="pending"><div class="t">${esc(mn)} is attacking ${esc(who)}…</div>${more}</div>`;
  }).join("");
  $("pending").querySelectorAll("[data-show]").forEach(a => a.addEventListener("click", ev => { ev.preventDefault(); showAttack(a.dataset.show); }));
  // open requests (searches, spells, questions) wait for Claude; Claude clears S.requests when it resolves them
  const reqs = S.requests || [];
  const REQ_LABEL = { treasure: "searches for treasure", secret: "searches for secret doors", traps: "searches for traps", spell: "wants to cast a spell", other: "asks Zargon something" };
  $("requests").innerHTML = reqs.length ? `<div class="requests">
      <div class="eyebrow">Waiting for Zargon</div>
      ${reqs.map(r => `<div class="t">${esc((HERO_META[r.hero] || { label: r.hero }).label)} ${esc(REQ_LABEL[r.kind] || r.kind)}.</div>`).join("")}
      <div class="pnote">Type resolve in Claude.</div></div>` : "";
  // actions
  const a = $("actions"); a.innerHTML = ""; let hint = "";
  if (S.phase === "armory") {
    const x = document.createElement("button"); x.type = "button"; x.className = "brass wide"; x.textContent = "Open the armory";
    x.addEventListener("click", () => openArmory()); a.appendChild(x);
  }
  if (S.phase === "heroes" && !pend.length) {
    const t = S.turn, hh = S.heroes[S.active];
    const near = Object.values(S.monsters||{}).filter(m => canMelee(hh.x,hh.y,m.x,m.y, hh.diagonal));
    let sel = selected && S.monsters[selected];
    if ((!sel || !near.includes(sel)) && near.length === 1) sel = near[0];
    const adj = sel && near.includes(sel);
    const inRoom = !!reg(hh.x,hh.y);
    const btn = (label, fn, dis, cls) => { const x = document.createElement("button"); x.type = "button"; x.textContent = label; x.disabled = !!dis; if (cls) x.className = cls; x.addEventListener("click", fn); a.appendChild(x); return x; };
    if (t.attackRoll) {
      // Potion of Battle: the attack dice are rolled and shown in the tray; the monster has not defended yet.
      const sk = t.attackRoll.atk.filter(f => f === "skull").length;
      btn("Reroll (Potion of Battle)", () => send("finish_attack", { hero: S.active, reroll: true }), busy, "brass wide");
      btn(`Keep the roll (${sk} skull${sk === 1 ? "" : "s"})`, () => send("finish_attack", { hero: S.active, reroll: false }), busy, "primary wide");
      $("hint").textContent = "Drink the Potion of Battle to reroll all your attack dice (the new roll stands), or keep this roll.";
      return renderHeroCards();
    }
    const ally = escortedBy(S.active);
    if (ally && t.allyRoll != null) {
      // The escort's own turn is over (hqgm/rules/allies.py): only the ally's move and End turn are left.
      btn(`Rolled ${t.allyRoll} for ${allyMeta(ally).label}`, () => {}, true, "brass");
      btn("End turn", endTurn, busy || !!t.allyLeaveBlock, "wide primary");
      $("hint").textContent = t.allyLeaveBlock ? `The ceiling is coming down! Click a square next to ${allyMeta(ally).label} to move him clear.`
        : t.allyLeft > 0 ? `Click a gold square to move ${allyMeta(ally).label}. He can pass heroes but not stop on one.` : "";
      return renderHeroCards();
    }
    btn(t.moveRoll ? `Rolled ${t.moveRoll}` : "Roll to move", rollMove, t.moveRoll || (t.actionDone && t.moved) || busy, "brass");
    btn("Take back move", undoMove, !t.moved || t.actionDone || t.noUndo || busy);
    // One button per way this hero can attack the chosen monster (M7): any weapon they carry next to it,
    // a crossbow or a thrown dagger or handaxe from a distance, or bare hands (1 die) when nothing else
    // reaches. The server checks line of sight and range (hqgm/rules/combat.py).
    const target = (selected && S.monsters[selected]) || sel;
    const opts = target ? attackOptions(hh, target) : [];
    if (!opts.length) btn(adj ? `Attack ${sel.name || MON_META[sel.t][0]}` : "Attack", () => attack(sel.id), true, "primary");
    opts.forEach((o, i) => btn(o.label, () => send("attack", { hero: S.active, monster: target.id, weapon: o.weapon }),
      t.actionDone || busy, i === 0 ? "primary" : ""));
    btn("Cast spell", () => openSpells(), t.actionDone || busy || !spellSchoolsOf(S.active).length);
    btn("Search treasure", () => request("treasure"), t.actionDone || busy || !inRoom);
    btn("Search doors", () => request("secret"), t.actionDone || busy);
    btn("Search traps", () => request("traps"), t.actionDone || busy);
    btn("Ask Zargon", () => request("other"), busy);
    // Creeping Grasp: the held hero, or a hero next to them, can spend the action to tear the vines away.
    for (const [vid, vh] of Object.entries(S.heroes)) {
      if (!vh.alive || !hasFx(vh, "restrained")) continue;
      if (vid === S.active || Math.abs(vh.x - hh.x) + Math.abs(vh.y - hh.y) === 1)
        btn(vid === S.active ? "Break free of the vines" : `Free the ${HERO_META[vid].label}`, () => send("free_hero", { hero: S.active, target: vid }), t.actionDone || busy, "wide");
    }
    // Quest 4: a chest the heroes may carry, right next to the active hero (picking up is not an action).
    for (const f of Object.values(S.furniture || {}))
      if (f.carry && !hh.carrying && canMelee(hh.x, hh.y, f.x, f.y))
        btn("Pick up the chest", () => send("pick_up", { hero: S.active, furniture: f.id }), busy, "wide");
    // Traps (M7): the Dwarf, or a hero with a Tool Kit, disarms a found trap next to them (an action).
    for (const tr of disarmable(S.active))
      btn(`Disarm the ${TRAP_NAME[tr.kind]}`, () => send("disarm", { hero: S.active, trap: [tr.x, tr.y] }), busy, "wide");
    if (ally) btn(`Move ${allyMeta(ally).label} (1 red die)`, () => send("ally_roll", { hero: S.active, ally: ally.id }), busy || !!t.leaveBlock, "wide brass");
    btn("End turn", endTurn, busy || !!t.leaveBlock, "wide primary");
    if (ally && !hint) hint = `You escort ${allyMeta(ally).label}: take your own turn first, then roll to move him (that ends your own moves and actions).`;
    if (t.leaveBlock) hint = "The ceiling is coming down! Click a square next to you to scramble clear: that ends your turn.";
    else if (jumpLandings(S.active).length && !hint) hint = "Blue squares: jump the trap (2 moves, a skull means you fall in).";
    if (hint) { /* a trap hint (above) wins */ }
    else if (near.length > 1 && !adj && !t.actionDone) hint = "Several monsters are next to you. Click the one to attack.";
    else if (selected && S.monsters[selected] && !opts.length) hint = "Move next to a monster to attack it.";
    else if (!target && (hh.weapons || []).some(w => weaponCard(w).ranged || weaponCard(w).thrown)) hint = "Click a monster to shoot or throw at it.";
  }
  $("hint").textContent = hint;
  renderHeroCards();
}
function renderHeroCards() {
  // heroes
  $("heroes").innerHTML = S.order.map(id => {
    const h = S.heroes[id], hm = HERO_META[id];
    return `<button type="button" class="hero${S.active===id?" active":""}${h.alive?"":" dead"}" data-hero="${id}" aria-label="${hm.label} details">
      <div class="top">
        <span class="name"><span class="dot" style="background:${hm.color}"></span>${hm.label}${h.alive?"":" ✝"}</span>
        <span class="gauges">
          <span class="gauge" title="Body ${h.body}/${h.maxBody}">${pie(h.body, h.maxBody, "#6fae6a")}${h.body}</span>
          <span class="gauge" title="Mind ${h.mind}/${h.maxMind}">${pie(h.mind, h.maxMind, "#6f8fd1")}${h.mind}</span>
        </span>
      </div>
      <div class="bottom">
        <span><span class="lbl">Atk</span> <strong>${h.attack}${h.bonusAttack ? `<span style="color:var(--brass)">+${h.bonusAttack}</span>` : ""}</strong><span class="sep">•</span><span class="lbl">Def</span> <strong>${h.defend}</strong></span>
        <span class="more">Details ›</span>
      </div>
      ${escortedBy(id) ? (a => `<div class="fxchips"><span class="fxchip ally-chip" title="Moves ${esc(allyMeta(a).label)} after their own turn (1 red die)">Escorting ${esc(allyMeta(a).label)} · Body ${a.body}/${a.maxBody}</span></div>`)(escortedBy(id)) : ""}
      ${h.carrying ? `<div class="fxchips"><span class="fxchip" title="1 red die for movement">Carrying ${esc(h.carrying)}</span></div>` : ""}
      ${h.alive && knownTraps().some(t => t.kind === "pit" && t.sprung && t.x === h.x && t.y === h.y) ? `<div class="fxchips"><span class="fxchip bad" title="One fewer die to attack and defend (never below 1). Step out next turn.">In a pit</span></div>` : ""}
      ${fxChips(h)}
    </button>`;
  }).join("");
  $("heroes").querySelectorAll("[data-hero]").forEach(b => b.addEventListener("click", () => openHero(b.dataset.hero)));
  if (openHeroId) openHero(openHeroId);
  // log
  const L = (S.log||[]).slice(-40);
  const box = $("log");
  box.innerHTML = L.map(e => e.h ? `<div class="h">${esc(e.m)}</div>` : `<div class="${e.z?"z":""}"><span class="r">R${e.r}</span> ${esc(e.m)}</div>`).join("");
  box.scrollTop = box.scrollHeight;
}
function pie(v, max, color) {
  const f = max > 0 ? Math.max(0, Math.min(1, v / max)) : 0, c = 11, r = 9.5;
  let wedge = "";
  if (f >= 0.999) wedge = `<circle cx="${c}" cy="${c}" r="${r}" fill="${color}"/>`;
  else if (f > 0) {
    const a = f * 2 * Math.PI, x = c + r * Math.sin(a), y = c - r * Math.cos(a);
    wedge = `<path d="M${c} ${c} L${c} ${c - r} A${r} ${r} 0 ${f > .5 ? 1 : 0} 1 ${x.toFixed(2)} ${y.toFixed(2)} Z" fill="${color}"/>`;
  }
  return `<svg viewBox="0 0 22 22" aria-hidden="true"><circle cx="${c}" cy="${c}" r="${r}" fill="rgba(255,255,255,.06)" stroke="rgba(255,255,255,.22)" stroke-width="1.5"/>${wedge}</svg>`;
}
let openHeroId = null;
const SPELL_SCHOOL_OF = { "Water of Healing": "Water", "Veil of Mist": "Water", "Sleep": "Water", "Ball of Flame": "Fire", "Courage": "Fire", "Fire of Wrath": "Fire",
  "Genie": "Air", "Swift Wind": "Air", "Tempest": "Air", "Heal Body": "Earth", "Pass Through Rock": "Earth", "Rock Skin": "Earth" };
const SPELL_CARDS = {
  Air: [["Genie", "Opens any door on the board (revealing what lies beyond), or attacks any monster in your line of sight with 5 combat dice."],
        ["Tempest", "A small whirlwind envelops one monster of your choice. That monster misses its next turn."],
        ["Swift Wind", "Cast on any one hero, including yourself. That hero rolls twice as many red dice as normal the next time they move."]],
  Earth: [["Pass Through Rock", "Cast on any one hero, including yourself. That hero may move through walls on their next move. Ending a move in solid rock traps them forever!"],
          ["Rock Skin", "Cast on any one hero, including yourself. That hero throws 1 extra combat die when defending. Broken when the hero suffers 1 Body Point of damage."],
          ["Heal Body", "Cast on any one hero, including yourself. Restores up to 4 lost Body Points, but not above their starting number."]],
  Fire: [["Courage", "Cast on any one hero, including yourself. The next time that hero attacks, they roll 2 extra combat dice. Broken the moment no monster is in the hero's line of sight."],
         ["Ball of Flame", "Inflicts 2 Body Points of damage on one monster. The monster rolls 2 red dice; each 5 or 6 reduces the damage by 1."],
         ["Fire of Wrath", "Inflicts 1 Body Point of damage on one monster, unless it immediately rolls a 5 or 6 on 1 red die."]],
  Water: [["Water of Healing", "Cast on any one hero, including yourself. Restores up to 4 lost Body Points, but not above their starting number."],
          ["Sleep", "Puts one monster into a deep sleep: it cannot move, attack or defend. It breaks free by rolling a 6 on 1 red die per Mind Point. Not usable on mummies, zombies or skeletons."],
          ["Veil of Mist", "Cast on any one hero, including yourself. On their next move, that hero may move unseen through spaces occupied by monsters."]]
};
let openSchool = null;
// ---------- Cards ----------
// Files live beside the page at cards/<deck>/<slug>-<year>[-n].svg. When a card exists in several printings, the earliest year wins.
const CARD_FILES = ["armory/bandolier-2022","armory/battle-axe-2021","armory/bracers-2021","armory/broadsword-2021","armory/caltrops-2023","armory/chain-mail-2021","armory/crossbow-2021","armory/dagger-2021","armory/dagger-2022","armory/handaxe-2021","armory/handaxe-2023","armory/helmet-2021","armory/helmet-2023","armory/holy-water-2021","armory/longsword-2021","armory/plate-mail-2021","armory/potion-of-battle-2021","armory/potion-of-battle-2022","armory/potion-of-dexterity-2021","armory/potion-of-dexterity-2022","armory/potion-of-restoration-2021","armory/potion-of-restoration-2022","armory/potion-of-speed-2021","armory/reagent-kit-2023","armory/shield-2021","armory/shortsword-2021","armory/smoke-bomb-2023","armory/staff-2021","armory/tool-kit-2021","armory/venom-antidote-2021","armory/venom-antidote-2022","artifacts/borins-armor-2021","artifacts/elixir-of-life-2021","artifacts/fortunes-longsword-2021","artifacts/orcs-bane-2021","artifacts/phantom-blade-2021","artifacts/ring-of-fortitude-2021","artifacts/ring-of-return-2021","artifacts/rod-of-telekinesis-2021","artifacts/spell-ring-2021","artifacts/spirit-blade-2021","artifacts/talisman-of-lore-2021","artifacts/wand-of-magic-2021","artifacts/wizards-cloak-2021","artifacts/wizards-staff-2021","dreadSpells/ball-of-flame-2021","dreadSpells/channel-dread-2024","dreadSpells/cloud-of-dread-2021","dreadSpells/command-2021","dreadSpells/creeping-grasp-2024","dreadSpells/dreadlights-2023","dreadSpells/escape-2021","dreadSpells/fear-2021","dreadSpells/firestorm-2021","dreadSpells/lightning-bolt-2021","dreadSpells/rust-2021","dreadSpells/sleep-2021","dreadSpells/summon-orcs-2021","dreadSpells/summon-specters-2023","dreadSpells/summon-undead-2021","dreadSpells/tempest-2021","spells/ball-of-flame-2021","spells/courage-2021","spells/fire-of-wrath-2021","spells/genie-2021","spells/heal-body-2021","spells/pass-through-rock-2021","spells/rock-skin-2021","spells/sleep-2021","spells/swift-wind-2021","spells/tempest-2021","spells/veil-of-mist-2021","spells/water-of-healing-2021","treasure/gem-2021","treasure/gold-2021","treasure/hazard-2021","treasure/hazard-2021-2","treasure/heroic-brew-2021","treasure/jewels-2021","treasure/potion-of-defense-2021","treasure/potion-of-healing-2021","treasure/potion-of-strength-2021","treasure/wandering-monster-2021"];
const CARD_DECKS = ["artifacts", "armory", "treasure", "spells", "dreadSpells"];
const CARD_INDEX = {};
CARD_FILES.forEach(f => {
  const [deck, file] = f.split("/"), m = file.match(/^(.*)-(\d{4})(?:-(\d+))?$/); if (!m) return;
  const k = `${deck}/${m[1]}${m[3] ? "#" + m[3] : ""}`, year = +m[2];
  if (!CARD_INDEX[k] || year < CARD_INDEX[k].year) CARD_INDEX[k] = { src: `cards/${f}.svg`, year };
});
const CARD_ALIAS = { "hazard! (pit)": "treasure/hazard", "hazard! (arrow)": "treasure/hazard#2", "hazard!": "treasure/hazard" };
function cardSlug(n) { return String(n).toLowerCase().replace(/\(.*?\)/g, "").replace(/[’'!]/g, "").replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, ""); }
function cardSrc(name, deck) {
  if (!name) return null;
  const a = CARD_ALIAS[String(name).toLowerCase().trim()]; if (a && CARD_INDEX[a]) return CARD_INDEX[a].src;
  const s = cardSlug(name);
  for (const d of deck ? [deck, ...CARD_DECKS] : CARD_DECKS) if (CARD_INDEX[`${d}/${s}`]) return CARD_INDEX[`${d}/${s}`].src;
  return null;
}
function cardFace(name, deck, stamp) {
  const src = cardSrc(name, deck);
  return (src ? `<img src="${src}" alt="${esc(name)}" draggable="false">` : `<span class="card-ph">${esc(name)}</span>`) + (stamp ? `<span class="stamp">${esc(stamp)}</span>` : "");
}
function cardThumb(name, deck, stamp, cap) {
  return `<div class="cardcell"><button type="button" class="card${stamp ? " spent" : ""}" data-card="${esc(name)}" data-deck="${deck || ""}" data-stamp="${stamp || ""}" aria-label="${esc(name)}${stamp ? ` (${stamp.toLowerCase()})` : ""}: show full size">${cardFace(name, deck, stamp)}</button>${cap ? `<div class="cap">${esc(cap)}</div>` : ""}</div>`;
}
// One viewer for both zoom (instant) and reveal (card back first, then flips, auto-closes).
let cvTimer = null, cvFlipTimer = null, cvSeq = 0;
function showCard(name, deck, opt = {}) {
  const v = $("cardView"), flip = $("cvFlip"), front = $("cvFront"), timer = $("cvTimer"), seq = ++cvSeq;
  clearTimeout(cvTimer); clearTimeout(cvFlipTimer);
  $("cvCaption").textContent = opt.caption || "";
  front.innerHTML = cardFace(name, deck, opt.stamp);
  flip.style.transition = "none"; flip.classList.toggle("front-up", !opt.reveal); void flip.offsetWidth; flip.style.transition = "";
  v.setAttribute("aria-label", name);
  v.hidden = false; requestAnimationFrame(() => v.classList.add("open"));
  timer.hidden = !opt.autoMs; timer.classList.remove("run");
  if (opt.reveal) {
    const img = front.querySelector("img");
    const go = () => { if (seq !== cvSeq) return; cvFlipTimer = setTimeout(() => flip.classList.add("front-up"), T(550)); };
    (img && img.decode ? img.decode().catch(() => {}) : Promise.resolve()).then(go);
  }
  if (opt.autoMs) {
    timer.querySelector("span").style.animationDuration = T(opt.autoMs) + "ms"; void timer.offsetWidth; timer.classList.add("run");
    cvTimer = setTimeout(closeCard, T(opt.autoMs));
  }
}
function closeCard() {
  const v = $("cardView"); if (v.hidden) return;
  clearTimeout(cvTimer); clearTimeout(cvFlipTimer); cvSeq++;
  v.classList.remove("open"); setTimeout(() => { if (!v.classList.contains("open")) v.hidden = true; }, 300);
}
$("cardView").addEventListener("click", closeCard);
// Zargon writes state.reveal = { id, card, deck, hero?, caption?, ts }. Each new id plays once on every open board.
let lastRevealId;
function revealCaption(r) { return r.caption || (r.hero && HERO_META[r.hero] ? `${HERO_META[r.hero].label}: ${r.card}` : r.card); }
// ---------- Quest note scroll ----------
// state.note = { id, title, text, gold?, hero?, ts }. Every open board unrolls a new id once.
let lastNoteId, qnTimer = null;
function checkNote() {
  const n = S && S.note;
  $("lastNoteBtn").hidden = !(n && n.text);
  $("questBtn").hidden = !questScroll();
  if (!n || !n.id || !n.text) return;
  const first = lastNoteId === undefined;
  if (n.id === lastNoteId) return;
  lastNoteId = n.id;
  if (Date.now() - (n.ts || 0) > (first ? 45000 : 120000)) return;
  showNote(n, true);
}
function showNote(n, auto) {
  const v = $("qnote");
  // kind "quest": the parchment text the Quest Book says to read aloud at the start. It is long, so it
  // stays up until clicked instead of closing by itself.
  const quest = n.kind === "quest";
  v.classList.toggle("parchment", quest);
  $("qnEye").textContent = quest ? "Read aloud to all players" : n.hero && HERO_META[n.hero] ? `${HERO_META[n.hero].label} searches` : "Quest note";
  $("qnTitle").textContent = n.title || "";
  $("qnText").textContent = n.text || "";
  $("qnGold").textContent = n.gold ? `+${n.gold} gold` : "";
  v.classList.remove("open"); v.hidden = false; void v.offsetWidth; v.classList.add("open");
  clearTimeout(qnTimer); if (auto && !quest) qnTimer = setTimeout(closeNote, T(9000));
  stopReading();
  if (quest && voiceOn) startReading();
  else if (auto && n.kind === "trap") say(n.title);
}
function closeNote() { clearTimeout(qnTimer); stopReading(); const v = $("qnote"); v.classList.remove("open"); setTimeout(() => { if (!v.classList.contains("open")) v.hidden = true; }, T(260)); }

// ---------- Read aloud ----------
// The browser's own text-to-speech (the Web Speech API) reads the quest's story: nothing leaves the
// machine and the server is not involved. With the Voice toggle on (Call-outs, below) the story is read
// whenever its scroll opens: at the start of a quest and from the Quest button. Closing the scroll or
// turning the voice off stops it. Browsers only allow speech after a click on the page, so on a board
// just opened the start-of-quest reading is silent; the Quest button reads it again (Dave, 29 Nov 2026:
// no separate Read aloud button). The voice is the best English one the browser offers: Edge's
// "Natural" voices sound far better than the plain Windows ones Chrome has.
let reading = null;                                   // the utterance being spoken, or null
function canRead() { return "speechSynthesis" in window && typeof SpeechSynthesisUtterance === "function"; }
function storyVoice() {
  const en = window.speechSynthesis.getVoices().filter(v => /^en(-|_|$)/i.test(v.lang));
  return en.find(v => /natural/i.test(v.name)) || en.find(v => /online|neural/i.test(v.name))
    || en.find(v => /en-GB/i.test(v.lang)) || en.find(v => v.default) || en[0] || null;
}
function startReading() {
  const u = new SpeechSynthesisUtterance(`${$("qnTitle").textContent}. ${$("qnText").textContent}`);
  const voice = storyVoice();
  if (voice) { u.voice = voice; u.lang = voice.lang; }
  u.rate = 0.9; u.pitch = 0.9;                        // a little slower and lower: a storyteller, not a robot
  u.onend = u.onerror = () => { if (reading === u) reading = null; };
  window.speechSynthesis.cancel();
  reading = u;
  window.speechSynthesis.speak(u);
}
function stopReading() {
  if (!reading) return;
  reading = null;
  if (canRead()) window.speechSynthesis.cancel();
}
if (canRead()) window.speechSynthesis.getVoices();    // some browsers load their voice list on first ask

// ---------- Call-outs ----------
// Short spoken lines at the big moments: monster attacks, hits, kills, a hero falling, traps, a wandering
// monster. Off by default and set per browser (localStorage), so with the board open on two screens only
// one talks. Lines are spoken when the dice land, never before. Browsers stay silent until the page has
// had a click; after the first click (a roll, a button) call-outs play by themselves.
let voiceOn = false;
try { voiceOn = localStorage.getItem("hqVoice") === "on"; } catch (e) {}
function setVoiceBtn() {
  const b = $("voiceBtn");
  b.classList.toggle("on", voiceOn); b.setAttribute("aria-pressed", String(voiceOn));
  b.title = voiceOn ? "Voice on: click to silence call-outs" : "Voice off: click to hear call-outs";
  b.setAttribute("aria-label", voiceOn ? "Voice on" : "Voice off");
  b.hidden = !canRead();
}
$("voiceBtn").addEventListener("click", () => {
  voiceOn = !voiceOn;
  try { localStorage.setItem("hqVoice", voiceOn ? "on" : "off"); } catch (e) {}
  if (!voiceOn) { stopReading(); if (canRead()) window.speechSynthesis.cancel(); }
  setVoiceBtn();
  if (voiceOn) say("Voice on.");
});
setVoiceBtn();
// The same event picks the same wording on every screen: a hash of a seed (the fx id), not a dice roll.
function pick(lines, seed) {
  let h = 0; for (const ch of String(seed)) h = (h * 31 + ch.charCodeAt(0)) | 0;
  return lines[Math.abs(h) % lines.length];
}
// Speak one call-out. The story being read aloud is never interrupted. If lines pile up (a busy Zargon
// turn) the stale ones are dropped so the voice keeps pace with the board.
function say(text) {
  if (!voiceOn || !canRead() || reading || !text) return;
  const sp = window.speechSynthesis;
  if (sp.pending) sp.cancel();
  const u = new SpeechSynthesisUtterance(text);
  const voice = storyVoice();
  if (voice) { u.voice = voice; u.lang = voice.lang; }
  u.rate = 1.05; u.pitch = 0.9;
  sp.speak(u);
}
const NUM = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight"];
const num = n => NUM[n] || String(n);
// "the Orc", "the Barbarian", but "Sir Ragnar" and "Verag" (named figures) without "the".
function who(w, f) { return w && (w.k === "a" || w.name) ? f.label : `the ${f.label}`; }
const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
// The line for a combat result, when its dice have landed. stage: "attack" (hero attack), "mattack"
// (monster's attack roll), "defend" (the defender's roll that settles it).
function combatLine(stage, e, r, seed) {
  const A = who(e.a, fxWho(e.a)), D = who(e.d, fxWho(e.d));
  if (stage === "attack") {
    if (!e.hits) return pick([`${cap(A)} misses.`, `A miss!`, `${cap(D)} is untouched.`], seed);
    if (!e.dmg) return pick([`${cap(D)} blocks the blow.`, `Blocked!`], seed);
    if (e.kill) return pick([`${cap(D)} is slain!`, `${cap(A)} destroys ${D}!`, `${cap(D)} falls!`], seed);
    return `${num(e.dmg)} ${e.dmg === 1 ? "wound" : "wounds"}! ${cap(D)} has ${num(e.left).toLowerCase()} Body left.`;
  }
  if (stage === "mattack") {
    const n = r;
    if (!n) return pick([`${cap(A)} attacks ${D}, and misses.`, `${cap(A)} swings at ${D}, but misses.`], seed);
    return `${cap(A)} attacks ${D}! ${num(n)} ${n === 1 ? "skull" : "skulls"}.`;
  }
  if (r.fell) return pick([`${cap(D)} has fallen!`, `${cap(D)} falls!`], seed);
  if (!r.dmg) return pick([`${cap(D)} blocks the blow.`, `${cap(D)} takes no damage.`], seed);
  return `${cap(D)} loses ${num(r.dmg).toLowerCase()} Body.`;
}
$("qnote").addEventListener("click", closeNote);
$("lastNoteBtn").addEventListener("click", () => { const n = S && S.note; if (n && n.text) showNote(n, false); });
// The quest's story, any time: from the public board info (game/state.board.parchment).
function questScroll() {
  const b = S && S.board;
  return b && b.parchment ? { kind: "quest", title: `Quest ${b.quest}: ${b.name}`, text: b.parchment } : null;
}
$("questBtn").addEventListener("click", () => { const n = questScroll(); if (n) showNote(n, false); });
function checkReveal() {
  const r = S && S.reveal;
  $("lastCardBtn").hidden = !(r && r.card);
  if (!r || !r.card || !r.id) return;
  const first = lastRevealId === undefined;
  if (r.id === lastRevealId) return;
  lastRevealId = r.id;
  if (first && !(r.ts && Date.now() - r.ts < 45000)) return;   // don't replay an old reveal on page load
  playReveal(r.card, r.deck, revealCaption(r));
}
// Two sources can announce the same card (state.reveal and a new treasure draw in zargon/deck). Play it once;
// if the second source arrives while the card is up, only take its caption.
let lastPlayed = { card: null, at: 0 };
function playReveal(card, deck, caption) {
  if (lastPlayed.card === card && Date.now() - lastPlayed.at < 20000) {
    if (caption && !$("cardView").hidden) $("cvCaption").textContent = caption;
    return;
  }
  lastPlayed = { card, at: Date.now() };
  showCard(card, deck, { reveal: true, caption, autoMs: 12000 });
  if (card === "Wandering Monster") say("A wandering monster!");
}
// Treasure draws reveal themselves: every new entry in zargon/deck.drawn flips up, even if Zargon wrote no reveal.
let deckSeen;
function onDeck(d) {
  const drawn = (d && d.drawn) || [];
  if (deckSeen === undefined || drawn.length < deckSeen) { deckSeen = drawn.length; return; }   // first load or deck reset
  if (drawn.length === deckSeen) return;
  const last = drawn[drawn.length - 1]; deckSeen = drawn.length;
  if (!last || !last.card) return;
  const who = HERO_META[last.hero] ? HERO_META[last.hero].label : "A hero";
  playReveal(last.card, "treasure", `${who} draws a treasure card`);
}
$("lastCardBtn").addEventListener("click", () => { const r = S && S.reveal; if (r && r.card) showCard(r.card, r.deck, { caption: revealCaption(r) }); });

let lastHeroHtml = "";
function openHero(id) {
  const h = S.heroes[id], hm = HERO_META[id]; if (!h) return;
  if (openHeroId !== id) openSchool = null;
  openHeroId = id;
  const items = (S.items||{})[id] || [], usedItems = (S.itemsUsed||{})[id] || [], usedSpells = (S.spellsUsed||{})[id] || [];
  const schools = spellSchoolsOf(id);
  const left = sc => 3 - usedSpells.filter(n => SPELL_SCHOOL_OF[n] === sc).length;
  const totalLeft = schools.reduce((a, sc) => a + left(sc), 0);
  if (schools.length && !schools.includes(openSchool)) openSchool = schools.find(sc => left(sc) > 0) || schools[0];
  const tile = (k, v, color) => `<div class="tile"><div class="k" style="${color ? `color:${color}` : ""}">${k}</div><div class="v">${v}</div></div>`;
  // Every weapon the hero owns (they pick one per attack); the one in use first.
  const owned = (h.weapons || [h.weapon]).filter(Boolean);
  const weapons = h.weapon && owned.includes(h.weapon) ? [h.weapon, ...owned.filter(w => w !== h.weapon)] : owned;
  const equip = weapons.length
    ? weapons.map(w => cardThumb(w, "armory", "", w === h.weapon && weapons.length > 1 ? "Weapon (in use)" : "Weapon"))
    : [cardThumb("None", "armory", "", "Weapon")];
  if (h.armor) equip.push(cardThumb(h.armor, "armory", "", "Armor"));
  const bag = itemCells(id, items).concat(usedItems.map(it => cardThumb(it, null, "Used")));
  const html = `
    <div class="mhead"><div><h2 id="heroModalTitle"><span style="width:16px;height:16px;border-radius:50%;background:${hm.color};flex:none"></span>${hm.label}${h.alive ? "" : " (fallen)"}</h2>
      <div class="sub">${hm.role || ""} · Movement 2d6</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">
      <div class="tiles">${tile("Body", `${h.body} / ${h.maxBody}`, "#7fc47a")}${tile("Mind", `${h.mind} / ${h.maxMind}`, "#86a3e0")}${tile("Attack", h.bonusAttack ? `${h.attack}+${h.bonusAttack}` : h.attack)}${tile("Defend", h.defend)}</div>
      ${fxChips(h)}
      <div class="gold-row"><div style="display:flex;align-items:center;gap:10px"><span class="coin">G</span><div><div class="lab">Gold Coins</div><div class="amt">${h.gold || 0}g</div></div></div>
        <div class="adj"><button type="button" class="minus" data-act="body-" ${h.body <= 0 ? "disabled" : ""}>&minus;1 Body</button><button type="button" class="plus" data-act="body+" ${h.body >= h.maxBody ? "disabled" : ""}>+1 Body</button></div></div>
      <div><div class="sec">Equipment</div><div class="cardgrid">${equip.join("")}</div></div>
      <div><div class="sec">Items (${items.length})</div>${bag.length ? `<div class="cardgrid">${bag.join("")}</div>` : `<div class="muted">No items yet. Treasure and potions show up here.</div>`}
        ${itemMsg ? `<div class="spellmsg" role="alert">${esc(itemMsg)}</div>` : ""}</div>
      ${schools.length ? `<div><div class="sec">Spells (${totalLeft} left)</div>
        ${schools.length > 1 ? `<div class="chips" style="margin-bottom:12px">${schools.map(sc => `<button type="button" class="chip school${openSchool === sc ? " on" : ""}" data-school="${sc}" aria-pressed="${openSchool === sc}">${sc} (${left(sc)})</button>`).join("")}</div>` : ""}
        <div class="cardgrid">${(SPELL_CARDS[openSchool] || []).map(([n]) => cardThumb(n, "spells", usedSpells.includes(n) ? "Cast" : "")).join("")}</div></div>` : ""}
    </div>
    <div class="mfoot"><button type="button" data-act="close">Done</button></div>`;
  if (html !== lastHeroHtml || $("heroModal").hidden) { $("heroModalBody").innerHTML = html; lastHeroHtml = html; }
  $("heroModal").hidden = false;
}
$("heroModalBody").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b || b.disabled || !openHeroId) return;
  const id = openHeroId;
  if (b.dataset.card !== undefined) { showCard(b.dataset.card, b.dataset.deck || null, { stamp: b.dataset.stamp || "" }); return; }
  if (b.dataset.school) { openSchool = b.dataset.school; openHero(id); return; }
  if (b.dataset.use !== undefined || b.dataset.give !== undefined || b.dataset.pick !== undefined) { itemClick(id, b); return; }
  const act = b.dataset.act;
  if (act === "close") closeHero();
  else if (act === "body-") adjustBody(id, -1);
  else if (act === "body+") adjustBody(id, 1);
});
function adjustBody(id, d) { return send("adjust_body", { hero: id, delta: d }); }   // a hand fix, any time
function closeHero() { openHeroId = null; openSchool = null; itemPick = null; itemMsg = ""; lastHeroHtml = ""; $("heroModal").hidden = true; }


// ---------- The armory (M7) ----------
// Between quests (game/state phase "armory") heroes spend their gold. The campaign document holds what each
// hero owns; the server checks gold, who may use what and one armor piece per slot (hqgm/rules/campaign.py).
let campaignDoc = null, armoryCards = null, armoryOpen = false, armoryHero = "barbarian", armoryMsg = "";
// Shop filters (Dave, 29 Nov 2026). They stay set while switching heroes and between visits to the armory.
let armoryKind = "all", armoryBuyable = false;
const ARMORY_KINDS = [["all", "All"], ["attack", "Attack"], ["defend", "Defend"], ["potion", "Potions"], ["tool", "Tools"]];
// What a card is for. Weapons and Holy Water (used instead of an attack) are Attack; helmets, shields,
// bracers and body armor are Defend; potions and the antidote are Potions; kits and the rest are Tools.
function armoryKindOf(c) {
  if (c.slot === "weapon" || c.name === "Holy Water") return "attack";
  if (c.slot !== "misc") return "defend";
  if (/potion|antidote/i.test(c.name)) return "potion";
  return "tool";
}
function loadArmoryCards() {
  if (armoryCards) return Promise.resolve(armoryCards);
  return fetch("/api/armory").then(r => r.json()).then(c => (armoryCards = c));
}
async function openArmory(hero) {
  armoryOpen = true; if (hero) armoryHero = hero; armoryMsg = "";
  await loadArmoryCards(); renderArmory();
}
function closeArmory() { armoryOpen = false; $("armoryModal").hidden = true; }
// Carried things that can be put on or taken up: armory weapons and armor (a fallen friend's, picked up),
// and the artifact weapons and armor. Potions, tool kits and rings work while carried.
const ARTIFACT_GEAR = new Set(["Borin's Armor", "Spirit Blade", "Orc's Bane", "Wizard's Staff", "Phantom Blade", "Fortune's Longsword"]);
function canEquip(name) {
  const plain = String(name).replace(/’/g, "'");
  if (ARTIFACT_GEAR.has(plain)) return true;
  const c = (armoryCards || []).find(x => x.name === name);
  return !!c && c.slot !== "misc";
}
function renderArmory() {
  if (!armoryOpen || !armoryCards || !S) return;
  const ch = ((campaignDoc || {}).heroes || {})[armoryHero] || { gold: S.heroes[armoryHero].gold || 0, weapons: [S.heroes[armoryHero].weapon].filter(Boolean), weapon: S.heroes[armoryHero].weapon, armor: [], items: [] };
  const h = S.heroes[armoryHero], hm = HERO_META[armoryHero];
  const tabs = S.order.map(id => `<button type="button" class="chip school${id === armoryHero ? " on" : ""}" data-ahero="${id}">${HERO_META[id].label} (${(((campaignDoc||{}).heroes||{})[id]||{gold: S.heroes[id].gold||0}).gold}g)</button>`).join("");
  const ownedWeapons = (ch.weapons || []).map(w => itemThumb(w, `<div class="itemacts">${w === ch.weapon
      ? '<span class="fxchip">In hand</span>' : `<button type="button" class="mini" data-equip="${esc(w)}">Use</button>`}</div>`)).join("");
  const worn = (ch.armor || []).map(a => cardThumb(a, "armory", "", "Worn")).join("");
  const carried = (ch.items || []).map(it => itemThumb(it, canEquip(it)
      ? `<div class="itemacts"><button type="button" class="mini" data-equip="${esc(it)}">Equip</button></div>` : "")).join("");
  const owned = new Set([...(ch.weapons || []), ...(ch.armor || [])]);
  const forSale = armoryCards.map(c => {
    const notMine = (c.notFor || []).includes(armoryHero), poor = (c.cost || 0) > ch.gold, have = owned.has(c.name) && c.slot !== "misc";
    return { c, why: notMine ? `Not for the ${hm.label}` : have ? "Owned" : poor ? "Not enough gold" : "" };
  });
  const shown = forSale.filter(({ c, why }) => (armoryKind === "all" || armoryKindOf(c) === armoryKind) && !(armoryBuyable && why));
  const shop = shown.map(({ c, why }) => {
    const stat = c.attack ? `${c.attack} attack` : c.defendBonus ? `+${c.defendBonus} defend` : "";
    return itemThumb(c.name, `<div class="cap">${esc(c.cost)}g${stat ? " · " + esc(stat) : ""}</div>
      <div class="itemacts"><button type="button" class="mini" data-buy="${esc(c.name)}" ${why ? "disabled" : ""} title="${esc(why)}">${why ? esc(why) : "Buy"}</button></div>`);
  }).join("");
  const filters = ARMORY_KINDS.map(([k, label]) => `<button type="button" class="chip school${k === armoryKind ? " on" : ""}" data-akind="${k}" aria-pressed="${k === armoryKind}">${label}</button>`).join("")
    + `<label class="abuy"><input type="checkbox" data-abuyable ${armoryBuyable ? "checked" : ""}> Only what the ${esc(hm.label)} can buy</label>`;
  $("armoryModalBody").innerHTML = `<div class="mhead"><div><h2>The Armory</h2>
      <div class="sub">Between quests. Gold is shared out as each hero earned it; a hero may own several weapons and fights with one.</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">
      <div class="chips" style="margin-bottom:12px">${tabs}</div>
      <div class="tiles">${["Attack", "Defend", "Body", "Mind"].map((k, i) => `<div class="tile"><div class="k">${k}</div><div class="v">${[h.attack, h.defend, h.maxBody, h.maxMind][i]}</div></div>`).join("")}</div>
      ${armoryMsg ? `<div class="spellmsg" role="alert">${esc(armoryMsg)}</div>` : ""}
      <div><div class="sec">Weapons</div><div class="cardgrid">${ownedWeapons || '<span class="muted">No weapon: attacks with 1 die.</span>'}</div></div>
      ${worn ? `<div><div class="sec">Armor worn</div><div class="cardgrid">${worn}</div></div>` : ""}
      ${carried ? `<div><div class="sec">Carried</div><div class="cardgrid">${carried}</div></div>` : ""}
      <div><div class="sec">For sale (${ch.gold} gold)${shown.length < forSale.length ? ` · showing ${shown.length} of ${forSale.length}` : ""}</div>
        <div class="afilters">${filters}</div>
        <div class="cardgrid">${shop || '<span class="muted">Nothing here matches. Try another filter.</span>'}</div></div>
    </div>
    <div class="mfoot"><button type="button" data-act="close">Done</button></div>`;
  $("armoryModal").hidden = false;
}
$("armoryModalBody").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b || b.disabled) return;
  if (b.dataset.act === "close") { closeArmory(); return; }
  if (b.dataset.card !== undefined) { showCard(b.dataset.card, b.dataset.deck || null, {}); return; }
  if (b.dataset.ahero) { armoryHero = b.dataset.ahero; armoryMsg = ""; renderArmory(); return; }
  if (b.dataset.akind) { armoryKind = b.dataset.akind; renderArmory(); return; }
  if (b.dataset.buy || b.dataset.equip) {
    const ok = await send(b.dataset.buy ? "buy" : "equip", { hero: armoryHero, item: b.dataset.buy || b.dataset.equip });
    armoryMsg = ok ? "" : lastActError; renderArmory();
  }
});
$("armoryModalBody").addEventListener("change", e => {
  if (e.target.matches("[data-abuyable]")) { armoryBuyable = e.target.checked; renderArmory(); }
});
$("armoryModal").addEventListener("click", e => { if (e.target.id === "armoryModal") closeArmory(); });

// ---------- Weapons (M7) ----------
// Weapon facts come from the armory deck (/api/armory); artifact weapons are not in it and count as melee.
const weaponCard = name => (armoryCards || []).find(c => c.name === name) || {};
function attackOptions(h, m) {
  const weapons = (h.weapons || [h.weapon]).filter(Boolean);
  const dx = Math.abs(m.x - h.x), dy = Math.abs(m.y - h.y), name = m.name || MON_META[m.t][0];
  const beside = canMelee(h.x, h.y, m.x, m.y), out = [];
  for (const w of weapons) {
    const c = weaponCard(w), diag = !!c.diagonal || /diagonally/.test(c.text || "") || /Staff|Longsword/.test(w);
    if (c.ranged) { if (Math.max(dx, dy) > 1) out.push({ weapon: w, label: `Shoot ${name} (${w})` }); continue; }
    if (beside || (diag && canMelee(h.x, h.y, m.x, m.y, true))) out.push({ weapon: w, label: weapons.length > 1 ? `Attack ${name} (${w})` : `Attack ${name}` });
    else if (c.thrown) out.push({ weapon: w, label: `Throw ${w} at ${name}` });
  }
  if (beside && !out.some(o => !weaponCard(o.weapon).ranged)) out.push({ weapon: "fists", label: `Attack ${name} (1 die)` });
  // The weapon in hand first, so the usual attack stays the big button.
  out.sort((a, b) => (b.weapon === h.weapon) - (a.weapon === h.weapon));
  return out;
}

// ---------- Spell picker (M6) ----------
// "Cast spell" opens this: the caster's spell cards (cast ones are stamped), then the targets for the chosen
// spell. The server checks school, once per quest, line of sight and the turn, rolls and applies the card
// (hqgm/rules/spells.py); a refusal shows here in words.
const SPELL_TARGET = { Genie: "any", Tempest: "monster", "Swift Wind": "hero", "Pass Through Rock": "hero", "Rock Skin": "hero",
  "Heal Body": "hero", Courage: "hero", "Ball of Flame": "monster", "Fire of Wrath": "monster", "Water of Healing": "hero",
  Sleep: "monster", "Veil of Mist": "hero" };
let spellPick = null;   // {caster, spell, msg}
function openSpells() { if (!S || !S.active) return; spellPick = { caster: S.active, spell: null, msg: "" }; renderSpells(); }
function closeSpells() { spellPick = null; $("spellModal").hidden = true; }
function renderSpells() {
  if (!spellPick) return;
  const id = spellPick.caster, hm = HERO_META[id], used = (S.spellsUsed||{})[id] || [];
  const cardsHtml = spellSchoolsOf(id).map(sc => `<div class="sec">${sc}</div><div class="cardgrid">${SPELL_CARDS[sc].map(([n]) => {
    const spent = used.includes(n);
    return `<div class="cardcell"><button type="button" class="card${spent ? " spent" : ""}${spellPick.spell === n ? " picked" : ""}" data-spell="${esc(n)}" ${spent ? "disabled" : ""} aria-label="${esc(n)}${spent ? " (cast)" : ""}">${cardFace(n, "spells", spent ? "Cast" : "")}</button><div class="cap">${esc(n)}</div></div>`;
  }).join("")}</div>`).join("");
  let targets = "";
  if (spellPick.spell) {
    const kind = SPELL_TARGET[spellPick.spell];
    const desc = ((SPELL_CARDS[SPELL_SCHOOL_OF[spellPick.spell]] || []).find(c => c[0] === spellPick.spell) || [])[1] || "";
    const tb = (label, data) => `<button type="button" class="tgt" ${data}>${esc(label)}</button>`;
    let opts = [];
    if (kind === "hero") opts = S.order.filter(h => S.heroes[h].alive).map(h => tb(HERO_META[h].label + (h === id ? " (yourself)" : ""), `data-target="${h}"`));
    if (kind === "monster" || kind === "any") opts = opts.concat(Object.values(S.monsters || {}).map(m => tb(`${m.name || MON_META[m.t][0]} (${m.id})`, `data-target="${m.id}"`)));
    if (kind === "any") opts = opts.concat(Object.entries(S.doors || {}).filter(([, v]) => v === "closed").map(([k]) => tb(`Open door ${k}`, `data-door="${k}"`)));
    // Shown above the cards, so the targets are on screen as soon as a spell is picked.
    targets = `<div class="spelltgt"><div class="sec">${esc(spellPick.spell)}</div><div class="muted">${esc(desc)}</div>
      <div class="tgts">${opts.join("") || '<span class="muted">Nothing to cast it on right now.</span>'}</div></div>`;
  }
  $("spellModalBody").innerHTML = `<div class="mhead"><div><h2><span style="width:16px;height:16px;border-radius:50%;background:${hm.color};flex:none"></span>The ${hm.label} casts a spell</h2>
      <div class="sub">Pick a spell, then its target. The caster must be able to see the target.</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">${targets}${spellPick.msg ? `<div class="spellmsg" role="alert">${esc(spellPick.msg)}</div>` : ""}${cardsHtml}</div>
    <div class="mfoot"><button type="button" data-act="close">Cancel</button></div>`;
  $("spellModal").hidden = false;
}
$("spellModalBody").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b || b.disabled || !spellPick) return;
  if (b.dataset.act === "close") { closeSpells(); return; }
  if (b.dataset.spell) { spellPick.spell = b.dataset.spell; spellPick.msg = ""; renderSpells(); return; }
  if (b.dataset.target || b.dataset.door) {
    const args = { hero: spellPick.caster, spell: spellPick.spell };
    if (b.dataset.target) args.target = b.dataset.target; else args.door = b.dataset.door;
    const ok = await send("cast_spell", args);
    if (ok) closeSpells(); else if (spellPick) { spellPick.msg = lastActError; renderSpells(); }
  }
});
$("spellModal").addEventListener("click", e => { if (e.target.id === "spellModal") closeSpells(); });

// ---------- Items in the hero popup (M6) ----------
// Potions and usable artifacts get a Use button (any time; Holy Water and Heroic Brew on the hero's own turn),
// and on the holder's turn a Give button. Items that need a target ask for it inline.
const USABLE_ITEMS = new Set(["Potion of Healing", "Potion of Strength", "Potion of Defense", "Heroic Brew", "Potion of Restoration",
  "Potion of Speed", "Potion of Dexterity", "Holy Water", "Elixir of Life", "Ring of Return", "Rod of Telekinesis", "Potion of Battle", "Venom Antidote"]);
const ITEM_TARGET = { "Holy Water": "monster", "Rod of Telekinesis": "monster", "Elixir of Life": "fallen" };
let itemPick = null, itemMsg = "";   // itemPick = {hero, idx, mode: "use" | "give"}
function itemThumb(name, extra) {
  return `<div class="cardcell"><button type="button" class="card" data-card="${esc(name)}" data-deck="" data-stamp="" aria-label="${esc(name)}: show full size">${cardFace(name, null, "")}</button>${extra || ""}</div>`;
}
function itemCells(id, items) {
  const mine = S.phase === "heroes" && S.active === id && !(S.pending || []).length;
  const others = S.order.filter(o => o !== id && S.heroes[o].alive);
  return items.map((it, i) => {
    const acts = [];
    if (USABLE_ITEMS.has(it)) acts.push(`<button type="button" class="mini" data-use="${i}">Use</button>`);
    if (mine && others.length) acts.push(`<button type="button" class="mini" data-give="${i}">Give</button>`);
    let pick = "";
    if (itemPick && itemPick.hero === id && itemPick.idx === i) {
      let opts = [];
      if (itemPick.mode === "give") opts = others.map(o => [o, HERO_META[o].label]);
      else if (ITEM_TARGET[it] === "monster") opts = Object.values(S.monsters || {}).map(m => [m.id, `${m.name || MON_META[m.t][0]} (${m.id})`]);
      else if (ITEM_TARGET[it] === "fallen") opts = S.order.filter(o => !S.heroes[o].alive).map(o => [o, HERO_META[o].label]);
      pick = `<div class="itempick">${opts.map(([v, l]) => `<button type="button" class="tgt" data-pick="${esc(v)}">${esc(l)}</button>`).join("") || '<span class="muted">No one to choose.</span>'}</div>`;
    }
    return itemThumb(it, (acts.length ? `<div class="itemacts">${acts.join("")}</div>` : "") + pick);
  });
}
async function itemClick(id, b) {
  const items = (S.items || {})[id] || [];
  if (b.dataset.use !== undefined) {
    const i = +b.dataset.use, it = items[i];
    if (ITEM_TARGET[it]) { itemPick = { hero: id, idx: i, mode: "use" }; itemMsg = ""; openHero(id); return; }
    itemMsg = (await send("use_item", { hero: id, item: it })) ? "" : lastActError;
  } else if (b.dataset.give !== undefined) {
    itemPick = { hero: id, idx: +b.dataset.give, mode: "give" }; itemMsg = ""; openHero(id); return;
  } else if (b.dataset.pick !== undefined && itemPick) {
    const it = items[itemPick.idx], ok = itemPick.mode === "give"
      ? await send("give_item", { hero: id, item: it, to: b.dataset.pick })
      : await send("use_item", { hero: id, item: it, target: b.dataset.pick });
    itemMsg = ok ? "" : lastActError;
  }
  itemPick = null;
  if (openHeroId) openHero(openHeroId);
}

$("heroModal").addEventListener("click", e => { if (e.target.id === "heroModal") closeHero(); });
document.addEventListener("keydown", e => {
  if (e.key !== "Escape") return;
  if (!$("qnote").hidden) closeNote(); else if (!$("cardView").hidden) closeCard(); else if (spellPick) closeSpells(); else if (armoryOpen) closeArmory(); else if (openHeroId) closeHero();
});
// ---------- Combat FX ----------
// state.fx = { id, ts, ev: [event...] }. Every open board plays a new id once. Events:
//  attack  (hero hits monster): a, d, atk[], def[], hits, dmg, kill, left
//  mattack (monster hits hero, written by Zargon): a, d, atk[], hits
//  defend  (hero defends): a (monster or null), d, hits, def[], dmg, fell, left
// a / d = { k: "h"|"m", id, t?, name?, x, y }
let lastFxId, fxQ = [], fxBusy = false, fxSkip = null; const lunges = {};
function lungeOf(key) {
  const l = lunges[key]; if (!l) return null;
  const dt = performance.now() - l.t; return dt < T(520) ? { dx: l.dx, dy: l.dy, ms: Math.max(1, Math.round(dt)) } : null;
}
function fxWho(w) {
  if (!w) return { label: "Unknown", color: "#555", init: "?" };
  if (w.k === "h") { const hm = HERO_META[w.id]; return { label: hm.label, color: hm.color, init: hm.init }; }
  if (w.k === "a") { const am = figMeta(w.id); return { label: am.label, color: am.color, init: am.init }; }
  const mm = MON_META[w.t] || ["Monster", "?"]; return { label: w.name || mm[0], color: w.name ? "#1f4d2c" : "#2f6a3c", init: mm[1] };
}
function checkFx() {
  const f = S && S.fx; if (!f || !f.id) return;
  const first = lastFxId === undefined;
  if (f.id === lastFxId) return;
  lastFxId = f.id;
  if (Date.now() - (f.ts || 0) > (first ? 15000 : 60000)) return;
  const evs = (f.ev || []).map(e => ({ ...e, fx: f.id }));
  // Tie each Zargon attack to its pending defense, so the next attack waits until that defense is rolled.
  const claimed = new Set();
  for (const e of evs) if (e.type === "mattack" && (e.hits ?? 0) > 0) {
    if (!e.pid) { const p = (S.pending || []).find(p => !claimed.has(p.id) && p.mid === (e.a && e.a.id) && p.hero === (e.d && e.d.id)); if (p) e.pid = p.id; }
    if (e.pid) { claimed.add(e.pid); fxUnplayed.add(e.pid); }
  }
  const rest = [];
  for (const e of evs) {
    if (e.type === "defend" && defWaiter && (e.pid ? e.pid === defWaiter.pid : true)) { const w = defWaiter; defWaiter = null; w.res(e); }
    else rest.push(e);
  }
  if (rest.length && rest.every(e => e.type === "defend")) fxQ.unshift(...rest); else fxQ.push(...rest);
  if (!fxBusy && fxQ.length) nextFx();
}
// The open panel waits here for the defense roll of the attack it shows (from the panel button or the sidebar).
let defWaiter = null;
function waitDefense(pid) {
  return new Promise(res => {
    defWaiter = { pid, res };
    const tick = () => {
      if (!defWaiter || defWaiter.pid !== pid) return;
      if (!S || !(S.pending || []).some(p => p.id === pid)) {
        setTimeout(() => { if (defWaiter && defWaiter.pid === pid) { defWaiter = null; res(null); } }, 400);
        return;
      }
      setTimeout(tick, 250);
    };
    tick();
  });
}
// After a reload, or for an attack Zargon sent without an animation: reopen the panel for the first open defense.
const resumedPids = new Set();
// Safety net from the sidebar: reopen the battle panel for an open defense if it is not on screen.
function showAttack(pid) {
  const box = $("cbx");
  if (!box.hidden && box.classList.contains("show")) return;
  fxQ.length = 0; defWaiter = null; fxBusy = false;
  resumedPids.delete(pid); fxUnplayed.delete(pid);
  maybeResume();
}
function maybeResume() {
  if (fxBusy || !S) return;
  const p = (S.pending || [])[0];
  const ally = p && p.ally ? (S.allies || {})[p.hero] : null;
  if (!p || resumedPids.has(p.id) || fxUnplayed.has(p.id) || !(S.heroes[p.hero] || ally)) return;
  resumedPids.add(p.id);
  const m = (S.monsters || {})[p.mid], h = S.heroes[p.hero] || ally;
  fxQ.push({ type: "mattack", resume: true, pid: p.id, hits: p.hits,
    a: m ? { k: "m", id: m.id, t: m.t, name: m.name || null, x: m.x, y: m.y } : null, d: { k: ally ? "a" : "h", id: p.hero, x: h.x, y: h.y } });
  nextFx();
}
// pending ids whose attack animation has not finished yet: their Defend button stays locked
const fxUnplayed = new Set();
function pendingReady(pid) { return !fxUnplayed.has(pid); }
function waitPending(pid) {
  return new Promise(res => {
    const tick = () => { if (!S || !(S.pending || []).some(p => p.id === pid)) res(); else setTimeout(tick, 200); };
    tick();
  });
}
function nextFx() {
  let e = fxQ.shift(); const box = $("cbx");
  // Skip attack animations whose defense was cancelled (their target fell to an earlier attack).
  while (e && e.type === "mattack" && e.pid && !e.resume && (e.hits ?? 0) > 0 && S && !(S.pending || []).some(p => p.id === e.pid)) { fxUnplayed.delete(e.pid); e = fxQ.shift(); }
  if (!e) {
    fxBusy = false;
    if (S) { maybeResume(); if (fxBusy) return; }     // another defense still open: reopen the panel for it
    box.classList.remove("show"); setTimeout(() => { if (!fxBusy) box.hidden = true; }, 200); return;
  }
  fxBusy = true;
  const after = () => {
    if (e.pid) { fxUnplayed.delete(e.pid); if (S) renderSide(); }
    setTimeout(nextFx, 120);
  };
  waitOverlays().then(() => playFx(e)).then(after, after);
}
// Hold combat animations while a card reveal or quest-note scroll is up, so the overlay never hides them.
function overlayUp() { return !$("cardView").hidden || !$("qnote").hidden; }
function waitOverlays() {
  return new Promise(res => {
    const tick = () => { if (overlayUp()) setTimeout(tick, 150); else res(); };
    setTimeout(tick, 80);          // the reveal for the same update opens a moment after the animation is queued
  });
}
function fxWait(ms) { return new Promise(res => { const t = setTimeout(res, ms); fxSkip = () => { clearTimeout(t); res(); }; }); }
function dieSpan(f) { const s = document.createElement("span"); s.className = "die"; s.innerHTML = faceInner(f); return s; }
async function tumbleDice(holder, faces, mark, glow, skipped) {
  holder.innerHTML = "";
  const spans = faces.map(f => { const s = dieSpan(FACES[Math.floor(Math.random()*6)]); holder.appendChild(s); return s; });
  if (!faces.length) return;
  const land = (s, f) => { s.innerHTML = faceInner(f); s.classList.remove("tumble"); s.classList.add("landed"); if (f === mark) s.classList.add(glow); };
  if (skipped() || reduceMotion()) { spans.forEach((s, i) => land(s, faces[i])); return; }
  spans.forEach(s => s.classList.add("tumble"));
  const iv = setInterval(() => spans.forEach(s => { if (s.classList.contains("tumble")) s.innerHTML = faceInner(FACES[Math.floor(Math.random()*6)]); }), 70);
  for (let i = 0; i < spans.length; i++) {
    await fxWait(T(i === 0 ? 560 : 110));
    if (skipped()) { clearInterval(iv); spans.forEach((s, j) => land(s, faces[j])); return; }
    land(spans[i], faces[i]);
  }
  clearInterval(iv);
}
function fxSvg(tag, attrs, parent) { return el(tag, attrs, parent || $("fxsvg")); }
function fxFloat(x, y, text, color) {
  const t = fxSvg("text", { x: (x+.5)*CS, y: (y+.5)*CS - 20, "text-anchor": "middle", "font-size": 22, fill: color, class: "fx-float" }); t.textContent = text;
  setTimeout(() => t.remove(), T(1500));
}
function fxFlash(x, y, color) {
  // Everything is drawn around a local origin inside a translated group, so scale/rotate pivot on the square's centre.
  const g = fxSvg("g", { transform: `translate(${(x+.5)*CS},${(y+.5)*CS})` });
  fxSvg("circle", { cx: 0, cy: 0, r: 17, fill: "none", stroke: color, "stroke-width": 5, class: "fx-flash" }, g);
  setTimeout(() => g.remove(), T(700));
}
function fxBurst(w) {
  const who = fxWho(w);
  const g = fxSvg("g", { transform: `translate(${(w.x+.5)*CS},${(w.y+.5)*CS})` });
  const crack = fxSvg("g", { class: "fx-crack" }, g);
  fxSvg("circle", { cx: 0, cy: 0, r: 16, fill: who.color, stroke: "#0f2416", "stroke-width": 2.5 }, crack);
  fxSvg("path", { d: "M-9 -12 L-2 -2 L-7 4 L3 13 M-2 -2 L9 -6", stroke: "#f2ebdb", "stroke-width": 2, fill: "none" }, crack);
  for (let i = 0; i < 16; i++) {
    const a = (i / 16) * Math.PI * 2 + Math.random() * .4, d = 30 + Math.random() * 30;
    const sz = 4 + Math.random() * 5;
    fxSvg("rect", { x: -sz/2, y: -sz/2, width: sz, height: sz, fill: i % 3 ? who.color : "#f2ebdb", class: "fx-frag",
      style: `--fx:${(Math.cos(a)*d).toFixed(1)}px;--fy:${(Math.sin(a)*d).toFixed(1)}px;--fr:${Math.round(Math.random()*360)}deg;animation-delay:${T(180 + Math.random()*80)}ms` }, g);
  }
  setTimeout(() => g.remove(), T(1200));
}
function fxLunge(a, d) {
  if (!a || !d || a.ranged) return;      // shooting or throwing: nobody steps forward
  const dx = Math.sign(d.x - a.x) * CS * .38, dy = Math.sign(d.y - a.y) * CS * .38;
  lunges[(a.k === "h" ? "h:" : "m:") + a.id] = { dx, dy, t: performance.now() };
  renderBoard(); setTimeout(() => { if (S) renderBoard(); }, T(560));
}
async function playFx(e) {
  const box = $("cbx"); let skipped = false; const isSkipped = () => skipped;
  box.onclick = () => { skipped = true; if (fxSkip) fxSkip(); };
  const A = fxWho(e.a), D = fxWho(e.d);
  const tokHtml = w => `<span class="tok" style="background:${w.color}">${esc(w.init)}</span>`;
  box.className = "cbx " + ((e.d && e.d.y < H/2) ? "bottom" : "top");
  box.innerHTML = `<span class="skip">click to skip</span>
    <div class="row">
      <div class="col"><div class="who">${tokHtml(A)}${esc(A.label)}</div><div class="dd" id="cbA"></div><div class="note" id="cbAn"></div></div>
      <div class="vs">VS</div>
      <div class="col"><div class="who">${tokHtml(D)}${esc(D.label)}</div><div class="dd" id="cbD"></div><div class="note" id="cbDn"></div></div>
    </div>
    <div class="res" id="cbR"></div><div class="sub" id="cbS"></div>`;
  box.hidden = false; void box.offsetWidth; box.classList.add("show");
  const cbA = $("cbA"), cbD = $("cbD"), R = $("cbR"), Sb = $("cbS");
  let res = "", cls = "", sub = "", boardFx = () => {}, mHits = 0;
  if (e.type === "attack") {
    $("cbAn").textContent = "Attack"; $("cbDn").textContent = (e.def && e.def.length) ? "Defend (black shields block)" : "";
    await tumbleDice(cbA, e.atk || [], "skull", "hit", isSkipped);
    if (e.def && e.def.length) { await fxWait(skipped ? 0 : T(200)); await tumbleDice(cbD, e.def, "black", "blk", isSkipped); }
    if (!e.hits) { res = "MISS"; cls = "miss"; sub = "No skulls"; boardFx = () => { fxLunge(e.a, e.d); setTimeout(() => fxFloat(e.d.x, e.d.y, "MISS", "#d8d2de"), T(220)); }; }
    else if (!e.dmg) { res = "BLOCKED!"; cls = "blocked"; sub = `${D.label} blocks every hit`; boardFx = () => { fxLunge(e.a, e.d); setTimeout(() => { fxFlash(e.d.x, e.d.y, "#5fbf73"); fxFloat(e.d.x, e.d.y, "BLOCKED", "#8fe0a0"); }, T(220)); }; }
    else if (e.kill) { res = "DESTROYED!"; cls = "kill"; sub = `${A.label} slays the ${D.label}`; boardFx = () => { fxLunge(e.a, e.d); setTimeout(() => { fxFlash(e.d.x, e.d.y, "#ffcf5a"); fxBurst(e.d); }, T(200)); }; }
    else { res = `${e.dmg} HIT${e.dmg === 1 ? "" : "S"}!`; cls = "hit"; sub = `${D.label} has ${e.left} Body left`; boardFx = () => { fxLunge(e.a, e.d); setTimeout(() => { fxFlash(e.d.x, e.d.y, "#e0483f"); fxFloat(e.d.x, e.d.y, `-${e.dmg}`, "#ff7a70"); }, T(220)); }; }
  } else if (e.type === "mattack") {
    $("cbAn").textContent = e.resume ? "Incoming" : "Attack";
    cbD.innerHTML = "";
    if (e.resume) { cbA.innerHTML = ""; for (let i = 0; i < (e.hits || 0); i++) { const s = dieSpan("skull"); s.classList.add("landed", "hit"); cbA.appendChild(s); } await fxWait(T(300)); }
    else await tumbleDice(cbA, e.atk || [], "skull", "hit", isSkipped);
    const n = e.hits ?? (e.atk || []).filter(f => f === "skull").length;
    mHits = n;
    if (!n) { res = "MISS"; cls = "miss"; sub = "No skulls"; boardFx = () => { fxLunge(e.a, e.d); setTimeout(() => fxFloat(e.d.x, e.d.y, "MISS", "#d8d2de"), T(220)); }; }
    else { res = `${n} SKULL${n === 1 ? "" : "S"}!`; cls = "hit"; sub = `${D.label} must defend`; boardFx = e.resume ? () => {} : () => { fxLunge(e.a, e.d); setTimeout(() => fxFlash(e.d.x, e.d.y, "#e0483f"), T(220)); }; }
  } else if (e.type === "defend") {
    $("cbAn").textContent = "Incoming"; $("cbDn").textContent = "Defend (white shields block)";
    cbA.innerHTML = ""; for (let i = 0; i < (e.hits || 0); i++) { const s = dieSpan("skull"); s.classList.add("hit"); cbA.appendChild(s); }
    await fxWait(skipped ? 0 : T(250));
    await tumbleDice(cbD, e.def || [], "white", "blk", isSkipped);
    if (e.fell) { res = "FALLEN!"; cls = "hit"; sub = `${D.label} drops to 0 Body`; boardFx = () => { fxFlash(e.d.x, e.d.y, "#e0483f"); }; }
    else if (!e.dmg) { res = "BLOCKED!"; cls = "blocked"; sub = `${D.label} takes no damage`; boardFx = () => { fxFlash(e.d.x, e.d.y, "#5fbf73"); fxFloat(e.d.x, e.d.y, "BLOCKED", "#8fe0a0"); }; }
    else { res = `-${e.dmg} BODY`; cls = "hit"; sub = `${D.label} has ${e.left} Body left`; boardFx = () => { fxFlash(e.d.x, e.d.y, "#e0483f"); fxFloat(e.d.x, e.d.y, `-${e.dmg}`, "#ff7a70"); }; }
  } else { box.classList.remove("show"); return; }
  R.textContent = res; R.className = "res " + cls + " slam"; Sb.textContent = sub; Sb.classList.add("on");
  try { boardFx(); } catch (err) {}
  if (!e.resume) say(combatLine(e.type, e, e.type === "mattack" ? mHits : e, `${e.fx}:${e.pid || ""}:${e.type}`));
  if (e.type === "mattack" && e.pid && mHits > 0 && (S.pending || []).some(p => p.id === e.pid)) {
    // Hold the panel open until this hero rolls Defend, here or in the sidebar.
    const hh = S.heroes[e.d.id] || (S.allies || {})[e.d.id];
    box.querySelector(".skip").textContent = "";
    cbD.innerHTML = `<button class="primary cbbtn" type="button">${esc(D.label)}: roll ${hh ? hh.defend : 2} Defend dice</button>`;
    const btn = cbD.querySelector("button");
    btn.addEventListener("click", ev => { ev.stopPropagation(); btn.disabled = true; defend(e.pid); });
    fxUnplayed.delete(e.pid); renderSide();
    const dEv = await waitDefense(e.pid);
    if (dEv) {
      skipped = false; box.querySelector(".skip").textContent = "click to skip";
      $("cbDn").textContent = "Defend (white shields block)";
      R.className = "res"; Sb.classList.remove("on");
      await tumbleDice(cbD, dEv.def || [], "white", "blk", isSkipped);
      let bfx = () => {};
      if (dEv.fell) { res = "FALLEN!"; cls = "hit"; sub = `${D.label} drops to 0 Body`; bfx = () => fxFlash(e.d.x, e.d.y, "#e0483f"); }
      else if (!dEv.dmg) { res = "BLOCKED!"; cls = "blocked"; sub = `${D.label} takes no damage`; bfx = () => { fxFlash(e.d.x, e.d.y, "#5fbf73"); fxFloat(e.d.x, e.d.y, "BLOCKED", "#8fe0a0"); }; }
      else { res = `-${dEv.dmg} BODY`; cls = "hit"; sub = `${D.label} has ${dEv.left} Body left`; bfx = () => { fxFlash(e.d.x, e.d.y, "#e0483f"); fxFloat(e.d.x, e.d.y, `-${dEv.dmg}`, "#ff7a70"); }; }
      R.textContent = res; void R.offsetWidth; R.className = "res " + cls + " slam"; Sb.textContent = sub; Sb.classList.add("on");
      try { bfx(); } catch (err) {}
      say(combatLine("defend", e, dEv, `${dEv.fx || e.fx}:${e.pid}:defend`));
      await fxWait(skipped ? 350 : T(1500));
    }
    box.classList.remove("show"); await fxWait(180);
    return;
  }
  await fxWait(skipped ? 350 : T(1500));
  box.classList.remove("show"); await fxWait(180);
}
let lastRound = null, lastPhase = null, toastTimer = null, toastQ = [], toastBusy = false;
function toast(big, small, kind) { toastQ.push([big, small, kind || ""]); if (!toastBusy) nextToast(); }
function nextToast() {
  const t = $("toast"); const item = toastQ.shift();
  if (!item) { toastBusy = false; return; }
  toastBusy = true; const [big, small, kind] = item;
  t.querySelector(".big").textContent = big; t.querySelector(".small").textContent = small;
  t.classList.remove("fall", "rise"); if (kind) t.classList.add(kind);
  t.classList.add("show"); clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.classList.remove("show"); setTimeout(nextToast, 380); }, T(kind ? 3600 : 3200));
}
// Fall / rise effects: detected by comparing each hero's alive flag between renders.
let prevAlive = null; const heroFx = {};
const FX_MS = T(1300);
function heroFxActive(id, type) {
  const f = heroFx[id]; if (!f || f.type !== type) return 0;
  const dt = performance.now() - f.t; return dt < FX_MS ? Math.max(1, Math.round(dt)) : 0;
}
function checkHeroFx() {
  const now = {}; for (const [id, h] of Object.entries(S.heroes || {})) now[id] = !!h.alive;
  const events = [];
  if (prevAlive) for (const id of Object.keys(now)) {
    if (prevAlive[id] === true && now[id] === false) { heroFx[id] = { type: "fall", t: performance.now() }; events.push(["fall", id]); }
    else if (prevAlive[id] === false && now[id] === true) { heroFx[id] = { type: "rise", t: performance.now() }; events.push(["rise", id]); }
  }
  prevAlive = now;
  if (events.length) setTimeout(() => { if (S) renderBoard(); }, FX_MS + 50);
  return events;
}
function render() {
  if (!S) return;
  const fx = checkHeroFx();
  checkFx();                       // first, so newly queued attacks lock their Defend buttons before the sidebar draws
  maybeResume();
  renderBoard(); renderSide(); renderDice(); checkReveal(); checkNote();
  for (const [type, id] of fx) {
    const lbl = HERO_META[id].label;
    if (type === "fall") toast(`The ${lbl} has fallen!`, "Only healing magic or a potion can save them now", "fall");
    if (type === "fall" && !fxBusy && !fxQ.length) say(`The ${lbl} has fallen!`);
    else toast(`The ${lbl} rises!`, `Back on their feet with ${S.heroes[id].body} Body`, "rise");
  }
  if (lastRound !== null && S.phase === "heroes" && (S.round||1) > lastRound)
    toast("Zargon's turn is over", `Round ${S.round} · ${HERO_META[S.active].label}'s turn`);
  else if (lastPhase === "heroes" && S.phase === "zargon")
    toast("Zargon's turn", "Type ZT in Claude");
  lastRound = S.round || 1; lastPhase = S.phase;
}

// ---------- Restart ----------
// The server builds the starting state (hqgm/rules/intents.py: new_game): it holds the hero stats and
// the quest map, and reveals the stairway room.
async function newGame() {
  busy = true;
  const ok = await act("new_game", {});
  busy = false;
  if (ok) { selected = null; render(); }
}
$("resetBtn").addEventListener("click", () => {
  if (!db) return;
  if (!resetArmed) { resetArmed = true; $("resetBtn").textContent = "Click again to restart"; setTimeout(() => { resetArmed = false; $("resetBtn").textContent = "Restart quest"; }, 4000); return; }
  resetArmed = false; $("resetBtn").textContent = "Restart quest";
  newGame();
});
window.addEventListener("hashchange", render);

// ---------- Boot ----------
(async function boot() {
  // Local client: the game store is the Python server this page was loaded from (see js/hqdb.js).
  // HQDB mimics the small slice of the claude.ai artifact db API that this board used:
  // db.doc(path).get() / .set(data) / .onSnapshot(cb, errCb).
  if (!window.HQDB) { $("banner").innerHTML = `<div class="who">Store client missing</div><div class="what">js/hqdb.js did not load. Start the board with "python -m hqgm".</div>`; return; }
  // After a reconnect the server re-sends the latest game/state. Its version may be lower than ours (the
  // server was restarted from a backup or a fresh save), so forget the old version and take what comes.
  db = HQDB.connect({ onStatus: t => { if (t === "Connected") Sver = 0; setStatus(t); } });
  loadArmoryCards().then(() => { if (S) render(); }).catch(() => {});   // weapon facts for the attack buttons
  const timer = setTimeout(() => showMsg("The game server isn't answering yet. Is \"python -m hqgm\" running?"), 10000);
  // Hero and monster names, colors and spell schools: needed by every render, so wait for them.
  for (;;) {
    try { await loadRoster(); break; } catch (e) { await new Promise(res => setTimeout(res, 2000)); }
  }
  try { db.doc("zargon/deck").onSnapshot(s => onDeck(s.exists ? s.data() : null), () => {}); } catch (e) {}
  // The campaign (gold and kit between quests) feeds the armory screen.
  try { db.doc("campaign").onSnapshot(s => { campaignDoc = s.exists ? s.data() : null; if (armoryOpen) renderArmory(); }, () => {}); } catch (e) {}
  db.doc("game/state").onSnapshot(snap => {
    clearTimeout(timer); showMsg("");
    if (!snap.exists) {
      // The server seeds a game on first run, so this only happens if game/state was deleted.
      if (!S && !busy) newGame();
      return;
    }
    // S is always the server's state, so a push is adopted even while a move animates (it is either the
    // same as a step reply or newer, such as a write from Claude). The server starts the next round by
    // itself after Zargon's turn (hqgm.rules.turns.settle).
    if (!adopt(snap.data(), snap.version)) return;
    render();
  }, err => { clearTimeout(timer); showMsg("Lost connection to the game server (" + err.code + "). Reconnecting…"); });
})();
