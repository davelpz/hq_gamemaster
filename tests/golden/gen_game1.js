// Records a whole game of Quest 1 played by a simple bot on the artifact board's own rules (board.js as
// of M2, the last version where every rule ran in the browser). The Python rules must replay it exactly:
// tests/test_golden_game.py feeds the same actions and the same dice to hqgm.actions.apply_action and
// compares the state after every action.
//
//   git show d7177cb:web/js/board.js > board_m2.js
//   node tests/golden/gen_game1.js board_m2.js data/quests/quest1.json tests/golden/game1.json
//
// How it works:
// * board.js runs in a Node vm with a do-nothing DOM. render() and save() are replaced by stubs.
// * Every die board.js rolls (rnd) comes from a fixed stream, recorded in the output as "dice". Python
//   replays with the same stream, so both sides see the same rolls in the same order.
// * The bot decides for the heroes (roll, move, open doors, attack, search, take back a move, end turn)
//   and for Zargon. Zargon's turn is recorded as a plain state patch ("zargon"), exactly what Claude would
//   write with write_doc; its decisions use a separate generator so they never consume the shared dice.
// * After each action the whole game/state is recorded.
"use strict";
const fs = require("fs");
const vm = require("vm");
const [,, boardPath, questPath, outPath] = process.argv;
let src = fs.readFileSync(boardPath, "utf8");
const quest = JSON.parse(fs.readFileSync(questPath, "utf8"));

// Route board.js dice through the recorded stream (fxId keeps Math.random: fx ids are not compared).
const RND = "const rnd = n => Math.floor(Math.random()*n);";
if (!src.includes(RND)) throw new Error("board.js changed: cannot find rnd()");
src = src.replace(RND, "const rnd = n => __nextDie(n);");

// A DOM that accepts anything and does nothing.
function dummy() {
  const fn = function () { return dummy(); };
  return new Proxy(fn, {
    get(t, k) {
      if (k === "classList") return { add() {}, remove() {}, contains() { return false; }, toggle() {} };
      if (k === "hidden") return true;
      if (k === Symbol.toPrimitive) return () => "";
      if (k === "length") return 0;
      return dummy();
    },
    set() { return true; },
    apply() { return dummy(); },
  });
}
const document = { getElementById: () => dummy(), addEventListener() {}, querySelector: () => dummy(), createElement: () => dummy(), createElementNS: () => dummy() };

let seed = 20261123;
const lcg = () => (seed = (seed * 1103515245 + 12345) % 2147483648);
const dice = [];
let botSeed = 777;
const bot = n => { botSeed = (botSeed * 1103515245 + 12345) % 2147483648; return botSeed % n; };

const ctx = {
  document, window: { addEventListener() {} }, location: { hash: "" }, console,
  matchMedia: () => ({ matches: true }), requestAnimationFrame: f => 0, performance: { now: () => 0 },
  setTimeout: (f) => { setImmediate(f); return 0; }, clearTimeout() {},
  __nextDie: n => { const v = lcg() % 6; dice.push(v); return v % n; },
  QUEST: quest, BOT: bot, OUT: null, DONE: null,
};
vm.createContext(ctx);

const driver = `
function render() {}
function save() { S.rev = (S.rev||0) + 1; S.by = "board"; }
function setStatus() {}
function showMsg() {}
const clone = o => JSON.parse(JSON.stringify(o));
function deepMerge(dst, patch) {           // hqgm/store.py semantics: objects merge, arrays replace, __delete__
  for (const [k, v] of Object.entries(patch)) {
    if (v && typeof v === "object" && !Array.isArray(v) && v.__delete__ === true) delete dst[k];
    else if (v && typeof v === "object" && !Array.isArray(v) && dst[k] && typeof dst[k] === "object" && !Array.isArray(dst[k])) deepMerge(dst[k], v);
    else dst[k] = clone(v);
  }
}
const records = [];
// Snapshots keep only the last 5 log lines (the final state is kept whole) to keep the file small.
const rec = intent => { const st = clone(S); st.log = st.log.slice(-5); records.push({ intent, state: st }); };
const dist = (a, b) => Math.abs(a.x - b.x) + Math.abs(a.y - b.y);
const knownClosedDoors = () => Object.keys(S.doors).filter(k => S.doors[k] === "closed").map(k => {
  const [d, x, y] = k.split(":"); return { key: k, d, x: +x, y: +y }; });
const adjMonster = h => Object.values(S.monsters).find(m => canMelee(h.x, h.y, m.x, m.y));
const adjDoor = h => knownClosedDoors().find(d => { const [ax, ay, bx, by] = doorCells(d); return (h.x===ax&&h.y===ay)||(h.x===bx&&h.y===by); });
const visited = new Set();

async function doMove(hid) {
  const h = S.heroes[hid];
  const { ends, prev } = reachable(hid);
  if (!ends.size) return false;
  const opts = [...ends.keys()].map(k => { const [x, y] = k.split(",").map(Number); return { k, x, y }; });
  const mons = Object.values(S.monsters);
  let score;
  if (mons.length) score = o => -Math.min(...mons.map(m => dist(o, m)));
  else {
    const doors = knownClosedDoors();
    const doorSq = new Set(); for (const d of doors) { const [ax, ay, bx, by] = doorCells(d); doorSq.add(ax+","+ay); doorSq.add(bx+","+by); }
    score = o => (doorSq.has(o.k) ? 1000 : 0) + (visited.has(o.k) ? 0 : 50) + dist(o, h) + BOT(5);
  }
  opts.sort((a, b) => score(b) - score(a) || (a.k < b.k ? -1 : 1));
  const target = opts[0].k;
  const path = pathTo(prev, K(h.x, h.y), target).map(k => k.split(",").map(Number));
  await moveHero(target);
  visited.add(target);
  rec({ do: "move", path });
  return true;
}

async function heroTurn() {
  const hid = S.active, h = S.heroes[hid];
  let m = adjMonster(h);
  if (m && !S.turn.actionDone) { attack(m.id); rec({ do: "attack", monster: m.id }); }
  if (S.phase !== "heroes" || S.active !== hid) return;
  rollMove(); rec({ do: "roll_move" });
  if (BOT(6) === 0 && S.turn.moveLeft > 0) {          // sometimes move, change your mind, move again
    if (await doMove(hid)) { undoMove(); rec({ do: "undo_move" }); }
  }
  if (S.turn.moveLeft > 0) await doMove(hid);
  const d = adjDoor(S.heroes[hid]);
  if (d) { openDoor(d.key); rec({ do: "open_door", key: d.key }); }
  m = adjMonster(S.heroes[hid]);
  if (m && !S.turn.actionDone) { attack(m.id); rec({ do: "attack", monster: m.id }); }
  else if (!S.turn.actionDone && reg(S.heroes[hid].x, S.heroes[hid].y) && BOT(3) === 0) { request("treasure"); rec({ do: "request", kind: "treasure" }); }
  else if (!S.turn.actionDone && BOT(5) === 0) { request(BOT(2) ? "secret" : "traps"); rec({ do: "request", kind: S.requests[S.requests.length-1].kind }); }
  if (BOT(9) === 0) { request("other"); rec({ do: "request", kind: "other" }); }
  if (BOT(15) === 0) {                                // a hand fix from the hero popup
    const who = S.order[BOT(4)], dd = S.heroes[who].body >= S.heroes[who].maxBody ? -1 : 1;
    adjustBody(who, dd); rec({ do: "adjust_body", hero: who, delta: dd });
    if (S.phase !== "heroes" || S.active !== hid) return;
  }
  endTurn(); rec({ do: "end_turn" });
}

function zargonTurn() {
  // What Claude would write: monsters close in on the nearest hero and attack, then zargonDone.
  const heroes = S.order.filter(id => S.heroes[id].alive).map(id => ({ id, ...S.heroes[id] }));
  const taken = new Set([...heroes.map(h => h.x+","+h.y), ...Object.values(S.monsters).map(m => m.x+","+m.y)]);
  const patch = { monsters: {}, pending: [], zargonDone: true, requests: [], log: S.log.concat([{ r: S.round, m: "Zargon moves his creatures.", z: true }]) };
  let n = 0;
  for (const m of Object.values(S.monsters)) {
    if (!heroes.length) break;
    const t = heroes.slice().sort((a, b) => dist(m, a) - dist(m, b))[0];
    let pos = { x: m.x, y: m.y };
    if (dist(m, t) > 1 && dist(m, t) <= m.move + 1) {
      for (const [dx, dy] of [[1,0],[-1,0],[0,1],[0,-1]]) {
        const k = (t.x+dx)+","+(t.y+dy);
        if (!taken.has(k) && inB(t.x+dx, t.y+dy)) { taken.delete(m.x+","+m.y); taken.add(k); pos = { x: t.x+dx, y: t.y+dy }; break; }
      }
    }
    patch.monsters[m.id] = pos;
    if (dist(pos, t) === 1) {
      let hits = 0; for (let i = 0; i < m.attack; i++) if (BOT(6) < 3) hits++;
      if (hits) patch.pending.push({ id: "p" + S.round + "_" + (n++), mid: m.id, hero: t.id, hits });
    }
  }
  deepMerge(S, patch); S.rev = (S.rev||0) + 1; S.by = "zargon";
  // What the board did on receiving that write (hqgm.rules.turns.settle on the server since M4).
  if (S.phase === "zargon" && S.zargonDone && !(S.pending||[]).length) { S.dice = null; startRound(); save(); }
  // Recorded with the log as an append marker; the replay expands it to the full array again.
  const recorded = clone(patch); recorded.log = { __append__: patch.log.slice(-1) };   // the one line Zargon adds
  rec({ do: "zargon", patch: recorded });
  while ((S.pending || []).length) { const pid = S.pending[0].id; defend(pid); rec({ do: "defend", pid }); }
}

async function run() {
  Q = QUEST;
  initialState();
  const initial = clone(S);
  for (let guard = 0; guard < 400 && S.phase !== "over" && S.round <= 40; guard++) {
    if (S.phase === "heroes") {
      if ((S.pending || []).length) { const pid = S.pending[0].id; defend(pid); rec({ do: "defend", pid }); continue; }
      await heroTurn();
    } else if (S.phase === "zargon") zargonTurn();
  }
  OUT = { initial, records, final: clone(S) };
}
DONE = run();
`;
vm.runInContext(src + "\n" + driver, ctx);
ctx.DONE.then(() => {
  const out = { dice, ...ctx.OUT };
  fs.writeFileSync(outPath, JSON.stringify(out));
  const kinds = {};
  for (const r of out.records) kinds[r.intent.do] = (kinds[r.intent.do] || 0) + 1;
  const last = out.records[out.records.length - 1].state;
  console.log("records", out.records.length, "dice", dice.length, "round", last.round, "phase", last.phase,
    "dead monsters", (last.dead || []).length, "kinds", JSON.stringify(kinds),
    "heroes", Object.entries(last.heroes).map(([k, h]) => k + ":" + h.body).join(" "));
});
