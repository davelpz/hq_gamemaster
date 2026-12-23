// editor/tools.js: the map tools of the quest editor (issue #183, phase 3): the tool bar over a custom quest's map, and
// what the pointer does on the map with each tool.
//
// What it owns: which tool is in hand and its choices (phase 3b: the furniture type and its turn, the monster type, the
// trap kind), the tool bar and its hint, turning a pointer on the map into a square or a wall
// edge, the mark under the pointer, and calling the change for the tool (edit.js) on a click or a drag. A drag is one
// step of the history, however many squares it crosses. What it does not own: the changes themselves or the history
// (edit.js), drawing (map.js), the page's panels and keys (main.js, which hands it select/redraw/say in attach()).
import { H, W } from "../layout.js";
import * as E from "./edit.js";

const C = 40;
// The tools, in the order of the bar. ``hint``: the line under the bar while the tool is in hand.
const TOOLS = [
  { id: "select", label: "Select", hint: "Click a piece to see it; drag it to move it. Delete takes the selected piece away." },
  { id: "rock", label: "Rock", hint: "Click or drag over squares to fill them with solid rock; start on rock to clear it." },
  { id: "door", label: "Door", hint: "Click a wall between two squares to put a door there; click a door to take it away." },
  { id: "secret", label: "Secret door", hint: "Click a wall between two squares to put a secret door there; click one to take it away." },
  { id: "blocked", label: "Blocked", hint: "Click a square to block it (a fallen-rock tile); click a blocked square to clear it." },
  { id: "stairs", label: "Stairway", hint: "Click the top-left square of where the 2 by 2 stairway goes." },
  { id: "furniture", label: "Furniture", hint: "Pick the piece and its turn, then click its top-left square." },
  { id: "monster", label: "Monster", hint: "Pick the type, then click a square: it gets the type's stats; change them in the panel." },
  { id: "trap", label: "Trap", hint: "Pick the kind, then click a square." },
  { id: "letter", label: "Letter", hint: "Click a square to put the next free letter there, then write its note in the panel." },
  { id: "start", label: "Start", hint: "Click up to four squares where the heroes start, in turn order (instead of the stairway)." },
  { id: "escape", label: "Escape", hint: "Click the square the Dread spell Escape sends its caster to." },
  { id: "teleport", label: "Teleport", hint: "Click a square for each dice total 2 to 12, in order: a hero going through any door lands there." },
];
const EDGE_TOOLS = new Set(["door", "secret"]);
const TRAPS = { pit: "Pit", spear: "Spear", block: "Falling block", tripwire: "Tripwire" };   // tripwire: phase 5c
let tool = "select", drag = null, ctx = null, box = null;
const opts = { furniture: "table", turned: false, monster: "orc", trap: "pit" };   // the tools' choices; kept between quests
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
const TITLE = s => String(s).replace(/_/g, " ").replace(/\b\w/g, ch => ch.toUpperCase());

function toolsHtml() {
  return `<div class="tools" role="toolbar" aria-label="Map tools">${TOOLS.map(t => `<button class="tool${t.id === tool ? " on" : ""}" data-tool="${t.id}" aria-pressed="${t.id === tool}">${t.label}</button>`).join("")}</div>`
    + `<div class="toolrow"><span class="hint" id="toolhint">${TOOLS.find(t => t.id === tool).hint}</span><span class="toolopts" id="toolopts"></span></div>`;
}
// The furniture piece in hand: [w, h] after its turn.
function furnitureSize() {
  const [w, h] = (ctx && ctx.catalog.furniture[opts.furniture]) || [1, 1];
  return opts.turned ? [h, w] : [w, h];
}
// The choices of the tool in hand, beside its hint.
function optionsHtml() {
  const c = ctx && ctx.catalog, pick = (name, list, on) => `<select data-opt="${name}">${Object.entries(list).map(([v, label]) =>
    `<option value="${esc(v)}"${v === on ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
  if (!c) return "";
  if (tool === "furniture") {
    const [w, h] = furnitureSize();
    return pick("furniture", Object.fromEntries(Object.keys(c.furniture).map(t => [t, TITLE(t)])), opts.furniture)
      + `<button class="tool" data-opt-turn="1">Turn</button><span class="dim">${w} × ${h}</span>`;
  }
  if (tool === "monster") return pick("monster", Object.fromEntries(Object.entries(c.monsters).map(([t, m]) => [t, m.name])), opts.monster);
  if (tool === "trap") return pick("trap", TRAPS, opts.trap);
  return "";
}
function showOptions() {
  const el = document.getElementById("toolopts");
  if (el) el.innerHTML = optionsHtml();
}
// A choice changed (main.js passes on the page's change and click events here).
function option(el) {
  if (el.dataset.optTurn) opts.turned = !opts.turned;
  else if (el.dataset.opt) opts[el.dataset.opt] = el.value;
  if (el.dataset.opt === "furniture") opts.turned = false;
  showOptions();
}
function setTool(id) {
  if (!TOOLS.some(t => t.id === id)) return;
  tool = id;
  for (const b of document.querySelectorAll("[data-tool]")) {
    b.classList.toggle("on", b.dataset.tool === id);
    b.setAttribute("aria-pressed", String(b.dataset.tool === id));
  }
  const hint = document.getElementById("toolhint");
  if (hint) hint.textContent = TOOLS.find(t => t.id === id).hint;
  if (box) box.dataset.mode = id;
  showOptions();
}
const currentTool = () => tool;

// The pointer in SVG units (the map's viewBox is W*C by H*C, drawn at whatever size the page gives it).
function point(e) {
  const svg = box.querySelector("svg"), r = svg.getBoundingClientRect();
  const ux = (e.clientX - r.left) * (W * C) / r.width, uy = (e.clientY - r.top) * (H * C) / r.height;
  return { ux, uy, x: Math.floor(ux / C), y: Math.floor(uy / C) };
}

// The mark under the pointer: the square (2 by 2 for the stairway) or the wall edge the tool would use.
function hover(p) {
  const svg = box.querySelector("svg");
  if (!svg) return;
  let r = svg.querySelector("#qhover");
  if (!r) {
    svg.insertAdjacentHTML("beforeend", `<rect id="qhover" class="hover" rx="4"/>`);
    r = svg.querySelector("#qhover");
  }
  let a = { width: 0, height: 0 };
  if (p && tool !== "select") {
    if (EDGE_TOOLS.has(tool)) {
      const ed = E.edgeAt(p.ux, p.uy), ok = E.doorEdgeOk(ed);
      a = ed.d === "V" ? { x: ed.x * C - 6, y: ed.y * C + 2, width: 12, height: C - 4 } : { x: ed.x * C + 2, y: ed.y * C - 6, width: C - 4, height: 12 };
      r.classList.toggle("no", !ok);
    } else {
      const [w, h] = tool === "stairs" ? [2, 2] : tool === "furniture" ? furnitureSize() : [1, 1];
      a = { x: Math.min(p.x, W - w) * C + 1, y: Math.min(p.y, H - h) * C + 1, width: w * C - 2, height: h * C - 2 };
      r.classList.remove("no");
    }
  }
  for (const [k, v] of Object.entries(a)) r.setAttribute(k, v);
}

function down(e) {
  if (e.button !== 0 || !box.querySelector("svg")) return;
  const p = point(e), q = E.quest();
  if (p.x < 0 || p.y < 0 || p.x >= W || p.y >= H) return;
  e.preventDefault();
  box.setPointerCapture(e.pointerId);
  if (tool === "select") {
    const g = e.target.closest("[data-pick]");
    if (!g) return ctx.select(null);
    const pick = g.dataset.pick, [kind, k] = pick.split(":");
    ctx.select(pick);
    const spot = kind === "door" || kind === "secret" ? null : E.spotOf(q, kind, k);
    if (kind !== "door" && kind !== "secret" && !spot) return;       // nothing to move
    E.begin();
    drag = { kind: "move", pick, piece: kind, k, sx: p.x, sy: p.y, spot: spot && [...spot], edge: null };
  } else if (tool === "rock") {
    E.begin();
    drag = { kind: "paint", on: !E.isRock(q, p.x, p.y), last: "" };
    paint(p);
  } else if (EDGE_TOOLS.has(tool)) {
    const ed = E.edgeAt(p.ux, p.uy);
    if (!E.doorEdgeOk(ed)) return ctx.say("A door goes on a wall between two squares: a room's wall, not the edge of the board.");
    if (E.change(qq => E.toggleDoor(qq, tool === "door" ? "doors" : "secretDoors", ed))) ctx.redraw();
  } else if (tool === "blocked") {
    if (E.change(qq => E.toggleBlocked(qq, p.x, p.y))) ctx.redraw();
  } else if (tool === "stairs") {
    if (E.change(qq => E.setStairs(qq, p.x, p.y))) ctx.redraw();
  } else {
    put(q, p);
  }
  hover(p);
}
// The phase 3b tools: put the piece and select it, so the panel shows what it can change. A click on a piece of the
// same kind selects that piece instead of putting a second one on it.
const LIST_OF = { furniture: "furniture", monster: "monsters", trap: "traps" };
function put(q, p) {
  const list = LIST_OF[tool];
  if (list) {
    const there = E.indexAt(q, list, p.x, p.y);
    if (there >= 0 && !(tool === "trap" && q.traps[there].note)) return ctx.select(`${tool}:${there}`);
  }
  let pick = null, refusal = "";
  E.change(qq => {
    if (tool === "furniture") pick = `furniture:${E.addFurniture(qq, opts.furniture, ...furnitureSize(), p.x, p.y)}`;
    else if (tool === "monster") pick = `monster:${E.addMonster(qq, opts.monster, ctx.catalog.monsters[opts.monster], p.x, p.y)}`;
    else if (tool === "trap") pick = `trap:${E.addTrap(qq, opts.trap, p.x, p.y)}`;
    else if (tool === "letter") { const k = E.addLetter(qq, p.x, p.y); pick = k && `letter:${k}`; refusal = "All 26 letters are used."; }
    else if (tool === "start") { const i = E.addStart(qq, p.x, p.y); pick = i >= 0 ? `start:${i}` : null; refusal = "There are four start squares already: move or delete one."; }
    else if (tool === "escape") { E.setEscape(qq, p.x, p.y); pick = "escape:0"; }
    else if (tool === "teleport") { const n = E.addTeleport(qq, p.x, p.y); pick = n && `teleport:${n}`; refusal = "All eleven teleport squares (2 to 12) are set: move them instead."; }
  });
  if (!pick) return ctx.say(refusal);
  ctx.redraw();
  ctx.select(pick);
  ctx.changed();
}
function paint(p) {
  const k = `${p.x},${p.y}`;
  if (k === drag.last || p.x < 0 || p.y < 0 || p.x >= W || p.y >= H) return;
  drag.last = k;
  if (E.isRock(E.quest(), p.x, p.y) !== drag.on) {
    E.setRock(E.quest(), p.x, p.y, drag.on);
    ctx.redraw();
  }
}
function move(e) {
  if (!box.querySelector("svg")) return;
  const p = point(e);
  if (drag && drag.kind === "paint") paint(p);
  else if (drag && drag.kind === "move") {
    const q = E.quest();
    if (drag.piece === "door" || drag.piece === "secret") {
      const ed = E.edgeAt(p.ux, p.uy), id = `${ed.d}:${ed.x}:${ed.y}`;
      if (id !== drag.edge && E.moveDoor(q, drag.piece, drag.k, ed)) { drag.edge = id; ctx.redraw(); }
    } else {
      const x = drag.spot[0] + p.x - drag.sx, y = drag.spot[1] + p.y - drag.sy, at = E.spotOf(q, drag.piece, drag.k);
      if (at && (at[0] !== x || at[1] !== y)) { E.moveTo(q, drag.piece, drag.k, x, y); ctx.redraw(); }
    }
  }
  hover(p);
}
function up() {
  if (!drag) return;
  const was = drag;
  drag = null;
  if (E.end()) ctx.redraw();
  if (was.kind === "move") ctx.select(was.pick);
  ctx.changed();
}

// Start the tools on a custom quest's map box. c: { select(pick), redraw(), say(text), changed(), catalog } from main.js
// (catalog: the server's furniture sizes, monster types, Dread spells, spell schools; hqgm/editor.py catalog()).
function attach(mapbox, c) {
  box = mapbox;
  ctx = c;
  box.dataset.mode = tool;
  showOptions();
  box.addEventListener("pointerdown", down);
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", up);
  box.addEventListener("pointercancel", up);
  box.addEventListener("pointerleave", () => { if (!drag) hover(null); });
}

export { attach, currentTool, option, setTool, TOOLS, toolsHtml, TRAPS };
