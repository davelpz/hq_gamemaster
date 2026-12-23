// editor/edit.js: changing a custom quest in the quest editor (issue #183, phase 3): the changes the map tools make,
// and the history that undoes and redoes them.
//
// What it owns: each change to a quest file as a plain function over the quest (paint rock, put or take away a door,
// a secret door, a blocked square, move the stairway; phase 3b: put furniture, a monster, a trap, a letter, a start,
// Escape or teleport square; set a piece's fields; move or delete any piece), which squares and edges a change may
// use, and the history (undo, redo, whether there is anything unsaved). What it does not own: the page, the pointer
// or the keys (main.js), drawing (map.js), the checks (the server's checker runs on every save, hqgm/quests.py) or
// any game rule. Changes never refuse a quest the checker would complain about (a monster on rock, a letter without
// a note): an unfinished quest is the usual case, and the checker's list says what is left to do. They only refuse
// what the file cannot hold (a door that is not on a wall of the printed board, a piece off the board).
import { H, inB, isWallEdge, W } from "../layout.js";

const key = (x, y) => `${x},${y}`;

// ---------- The history ----------
// Each change keeps the quest as it was before (as JSON text, so later changes cannot reach into it). A drag (painting
// rock, moving a piece) is one change however many squares it crosses: begin() at the start, then changes to the
// quest itself, then end().
const LIMIT = 300;
const H_ = { quest: null, saved: "", undo: [], redo: [], open: null };

function startEditing(quest) {
  Object.assign(H_, { quest, saved: JSON.stringify(quest), undo: [], redo: [], open: null });
}
const quest = () => H_.quest;
function begin() {
  if (H_.open === null) H_.open = JSON.stringify(H_.quest);
}
function end() {
  if (H_.open === null) return false;
  const before = H_.open;
  H_.open = null;
  if (before === JSON.stringify(H_.quest)) return false;   // a click that changed nothing is not a step to undo
  H_.undo.push(before);
  if (H_.undo.length > LIMIT) H_.undo.shift();
  H_.redo = [];
  return true;
}
// One change at once: fn(quest) changes it. True when anything changed.
function change(fn) {
  begin();
  fn(H_.quest);
  return end();
}
function step(from, to) {
  if (!from.length) return null;
  to.push(JSON.stringify(H_.quest));
  H_.quest = JSON.parse(from.pop());
  return H_.quest;
}
const undo = () => step(H_.undo, H_.redo);         // the quest as it was, or null when there is nothing to undo
const redo = () => step(H_.redo, H_.undo);
const canUndo = () => H_.undo.length > 0;
const canRedo = () => H_.redo.length > 0;
const dirty = () => H_.quest !== null && JSON.stringify(H_.quest) !== H_.saved;
function markSaved() {
  H_.saved = JSON.stringify(H_.quest);
}

// ---------- Where things may go ----------
// The edge nearest a point (SVG units, 40 to a square): {d, x, y} in the quest file's terms (V:x:y between (x-1, y)
// and (x, y); H:x:y between (x, y-1) and (x, y)).
function edgeAt(ux, uy, C = 40) {
  const x = Math.floor(ux / C), y = Math.floor(uy / C), fx = ux / C - x, fy = uy / C - y;
  const near = [[fx, "V", x, y], [1 - fx, "V", x + 1, y], [fy, "H", x, y], [1 - fy, "H", x, y + 1]].sort((a, b) => a[0] - b[0])[0];
  return { d: near[1], x: near[2], y: near[3] };
}
// A door can sit on an edge of the printed board that has a wall, with a square on both sides (not the outline).
function doorEdgeOk({ d, x, y }) {
  const [ax, ay] = d === "V" ? [x - 1, y] : [x, y - 1];
  return inB(ax, ay) && inB(x, y) && isWallEdge(d, x, y);
}
const doorOf = ({ d, x, y }) => ({ x, y, d, key: `${d}:${x}:${y}` });

// ---------- The changes ----------
function setRock(q, x, y, on) {
  if (!inB(x, y)) return;
  const rock = new Set(q.rock || []);
  if (on) rock.add(key(x, y)); else rock.delete(key(x, y));
  q.rock = [...rock];
}
const isRock = (q, x, y) => (q.rock || []).includes(key(x, y));

// Put a door (list "doors") or secret door ("secretDoors") on an edge, or take it away if one is there. One edge holds
// one door: a door put where a secret door is replaces it, and the other way round.
function toggleDoor(q, list, edge) {
  if (!doorEdgeOk(edge)) return false;
  const k = doorOf(edge).key, other = list === "doors" ? "secretDoors" : "doors";
  const had = (q[list] || []).some(d => d.key === k);
  q[list] = (q[list] || []).filter(d => d.key !== k);
  q[other] = (q[other] || []).filter(d => d.key !== k);
  if (!had) q[list].push(doorOf(edge));
  return true;
}

// A blocked square on (x, y), or none if one is there. Each has an id ("b0", "b1", ...); a new one takes the lowest free.
function toggleBlocked(q, x, y) {
  if (!inB(x, y)) return;
  const list = q.blocked || [], at = list.findIndex(b => b.x === x && b.y === y);
  if (at >= 0) { list.splice(at, 1); q.blocked = list; return; }
  const ids = new Set(list.map(b => b.id));
  let n = 0;
  while (ids.has(`b${n}`)) n++;
  q.blocked = [...list, { id: `b${n}`, x, y }];
}

// The stairway is 2 x 2: (x, y) is its top-left square, kept on the board.
function setStairs(q, x, y) {
  q.stairs = { x: Math.max(0, Math.min(W - 2, x)), y: Math.max(0, Math.min(H - 2, y)) };
}

// Where a selected piece is: [x, y] of its top-left square, or for a door its edge. Used to move it.
const LISTS = { monster: "monsters", furniture: "furniture", door: "doors", secret: "secretDoors", blocked: "blocked", trap: "traps" };
function pieceAt(q, kind, k) {
  if (LISTS[kind]) return (q[LISTS[kind]] || [])[+k] || null;
  if (kind === "stairs") return q.stairs || null;
  return null;
}
function spotOf(q, kind, k) {
  const e = pieceAt(q, kind, k);
  if (e) return [e.x, e.y];
  if (kind === "letter") return (q.letters || {})[k] || null;
  if (kind === "start") return (q.start || [])[+k] || null;
  if (kind === "escape") return q.escapeTo || null;
  if (kind === "teleport") return (q.teleport || {})[k] || null;
  return null;
}
// Move a piece (not a door) so its top-left square is (x, y), kept on the board whole.
function moveTo(q, kind, k, x, y) {
  const e = pieceAt(q, kind, k);
  const w = kind === "stairs" ? 2 : e && kind === "furniture" ? e.w || 1 : 1, h = kind === "stairs" ? 2 : e && kind === "furniture" ? e.h || 1 : 1;
  const nx = Math.max(0, Math.min(W - w, x)), ny = Math.max(0, Math.min(H - h, y));
  if (e) { e.x = nx; e.y = ny; return; }
  if (kind === "letter" && q.letters && q.letters[k]) q.letters[k] = [nx, ny];
  else if (kind === "start" && q.start && q.start[+k]) q.start[+k] = [nx, ny];
  else if (kind === "escape" && q.escapeTo) q.escapeTo = [nx, ny];
  else if (kind === "teleport" && q.teleport && q.teleport[k]) q.teleport[k] = [nx, ny];
}
// Move a door or secret door to another edge, if a door may go there and none is there yet.
function moveDoor(q, kind, k, edge) {
  const d = pieceAt(q, kind, k), to = doorOf(edge);
  if (!d || !doorEdgeOk(edge) || [...(q.doors || []), ...(q.secretDoors || [])].some(o => o !== d && o.key === to.key)) return false;
  Object.assign(d, to);
  return true;
}

// Delete a piece. The stairway cannot be deleted (every quest has one). Notes that name a deleted monster or letter
// stay: the checker lists them.
function deletable(kind) {
  return kind !== "stairs";
}
function deletePiece(q, kind, k) {
  if (LISTS[kind]) q[LISTS[kind]] = (q[LISTS[kind]] || []).filter((_, i) => i !== +k);
  else if (kind === "letter" && q.letters) delete q.letters[k];
  else if (kind === "start" && q.start) { q.start = q.start.filter((_, i) => i !== +k); if (!q.start.length) delete q.start; }
  else if (kind === "escape") delete q.escapeTo;
  else if (kind === "teleport" && q.teleport) { delete q.teleport[k]; if (!Object.keys(q.teleport).length) delete q.teleport; }
}

// ---------- Putting new pieces (phase 3b) ----------
// The lowest free id "<prefix><n>" counting from ``from`` (furniture "f0", monsters "or1" as the Quest Book's files).
function freeId(list, prefix, from) {
  const ids = new Set((list || []).map(e => e.id));
  let n = from;
  while (ids.has(`${prefix}${n}`)) n++;
  return `${prefix}${n}`;
}
// The piece of a list ("monsters", "furniture", "traps") covering square (x, y): its index, or -1.
function indexAt(q, list, x, y) {
  return (q[list] || []).findIndex(e => e.x <= x && x < e.x + (e.w || 1) && e.y <= y && y < e.y + (e.h || 1));
}
// Furniture of type t, w by h, its top-left square at (x, y) (kept on the board whole). Its index.
function addFurniture(q, t, w, h, x, y) {
  const f = { id: freeId(q.furniture, "f", 0), t, x: Math.max(0, Math.min(W - w, x)), y: Math.max(0, Math.min(H - h, y)), w, h };
  q.furniture = [...(q.furniture || []), f];
  return q.furniture.length - 1;
}
// Turn furniture a quarter: width and height swap, kept on the board.
function turnFurniture(q, i) {
  const f = (q.furniture || [])[i];
  if (!f) return;
  [f.w, f.h] = [f.h || 1, f.w || 1];
  f.x = Math.min(f.x, W - f.w);
  f.y = Math.min(f.y, H - f.h);
}
// A monster of type t on (x, y) with its stat card's numbers (``type``: the catalog's entry: abbr and stats). Its index.
function addMonster(q, t, type, x, y) {
  const m = { id: freeId(q.monsters, type.abbr, 1), t, x, y };
  for (const s of ["move", "attack", "defend", "body", "mind"]) m[s] = type[s];
  q.monsters = [...(q.monsters || []), m];
  return q.monsters.length - 1;
}
// A pit, spear or falling-block trap on (x, y). Its index.
function addTrap(q, kind, x, y) {
  q.traps = [...(q.traps || []), { x, y, kind }];
  return q.traps.length - 1;
}
// The next free letter (A to Z) on (x, y); its letter, or null when all 26 are used. It gets a blank treasure note
// (unless a note of that letter is left from a deleted letter), written in the panel (notes.js).
function addLetter(q, x, y) {
  const used = new Set(Object.keys(q.letters || {}));
  const k = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").find(ch => !used.has(ch));
  if (!k) return null;
  q.letters = { ...(q.letters || {}), [k]: [x, y] };
  if (!(q.notes || {})[k]) q.notes = { ...(q.notes || {}), [k]: { kind: "treasure", text: "" } };   // its note, to write in the panel
  return k;
}
// A start square (the next hero in turn order starts there); at most four. Its index, or -1 when there are four.
function addStart(q, x, y) {
  if ((q.start || []).length >= 4) return -1;
  q.start = [...(q.start || []), [x, y]];
  return q.start.length - 1;
}
function setEscape(q, x, y) {
  q.escapeTo = [x, y];
}
// The next teleport square: the lowest dice total from 2 to 12 without one. Its number, or null when all eleven are set.
function addTeleport(q, x, y) {
  const tp = q.teleport || {}, n = [2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12].find(k => !tp[String(k)]);
  if (n === undefined) return null;
  q.teleport = { ...tp, [String(n)]: [x, y] };
  return String(n);
}

// ---------- A piece's fields (the panel) ----------
// Set one field of a monster, furniture, trap or door from the panel. ``field``: "move", "name", "spell:Fear",
// "immune:Fire", "statue", ...; ``value``: what the input holds (a checkbox's checked, a number box's text). An empty
// or false value takes the field away, so the file holds only what a piece has. ``catalog``: for a monster's new type.
function setPieceField(q, kind, k, field, value, catalog) {
  const e = pieceAt(q, kind, k);
  if (!e) return;
  const [name, sub] = field.split(":"), drop = v => v === "" || v === false || v === null || v === undefined;
  if (kind === "monster" && name === "t" && catalog.monsters[value]) {
    e.t = value;                                       // a new type: its stat card's numbers
    for (const s of ["move", "attack", "defend", "body", "mind"]) e[s] = catalog.monsters[value][s];
  } else if (kind === "furniture" && name === "t" && catalog.furniture[value]) {
    const [w, h] = catalog.furniture[value], tall = (e.h || 1) > (e.w || 1);   // a new piece: its size, the same way round
    Object.assign(e, { t: value, w: tall ? h : w, h: tall ? w : h });
    e.x = Math.min(e.x, W - e.w);
    e.y = Math.min(e.y, H - e.h);
  } else if (["move", "attack", "defend", "body", "mind"].includes(name)) {
    const n = parseInt(value, 10);
    if (Number.isFinite(n)) e[name] = Math.max(0, Math.min(99, n));
  } else if (name === "spell") {
    const n = Math.max(0, Math.min(9, parseInt(value, 10) || 0)), spells = { ...(e.spells || {}) };
    if (n) spells[sub] = n; else delete spells[sub];
    if (Object.keys(spells).length) e.spells = spells; else delete e.spells;
  } else if (name === "immune") {
    const set = new Set(e.immune || []);
    if (value) set.add(sub); else set.delete(sub);
    if (set.size) e.immune = [...set]; else delete e.immune;
  } else if (name === "false") {
    if (value) e.false = true; else delete e.false;
  } else if (name === "place") {                       // a place for an item (phase 5c): {name, wants, hidden}
    if (value) e.place = e.place || { name: "" }; else delete e.place;
  } else if (name === "placeName" && e.place) e.place.name = String(value).trim();
  else if (name === "placeWants" && e.place) {
    const v = String(value).trim();
    if (v) e.place.wants = v; else delete e.place.wants;
  } else if (name === "placeHidden" && e.place) {
    if (value) e.place.hidden = true; else delete e.place.hidden;
  } else if (name === "lock") {                        // a locked door (phase 5b): {item, keep}, {} for no keyhole
    if (value) e.lock = e.lock || {}; else delete e.lock;
  } else if (name === "lockItem" && e.lock) {
    const v = String(value).trim();
    if (v) e.lock.item = v; else delete e.lock.item;
  } else if (name === "lockKeep" && e.lock) {
    if (value) e.lock.keep = true; else delete e.lock.keep;
  } else if (name === "search") {
    if (value) e.search = false; else delete e.search;
  } else if (name === "auto") {
    if (value && e.kind === "block") e.auto = true; else delete e.auto;
  } else if (name === "kind") {
    e.kind = value;
    if (value !== "block") delete e.auto;
    if (value !== "tripwire") for (const f of ["text", "do", "search", "repeat"]) delete e[f];   // a tripwire's own fields
  } else if (name === "repeat") {
    if (value && e.kind === "tripwire") e.repeat = true; else delete e.repeat;
  } else if (name === "text") {
    if (String(value).trim()) e.text = String(value); else delete e.text;
  } else if (["name", "titled", "statue", "harmedOnlyBy", "t", "note"].includes(name)) {
    const v = typeof value === "string" ? value.trim() : value;
    if (drop(v)) delete e[name]; else e[name] = v;
    if (name === "name" && drop(v)) delete e.titled;   // a title belongs to a name
  }
}

export {
  addFurniture, addLetter, addMonster, addStart, addTeleport, addTrap, begin, canRedo, canUndo, change, deletable,
  deletePiece, dirty, doorEdgeOk, edgeAt, end, indexAt, isRock, markSaved, moveDoor, moveTo, quest, redo, setEscape,
  setPieceField, setRock, setStairs, spotOf, startEditing, toggleBlocked, toggleDoor, turnFurniture, undo,
};
