// editor/tools.js: the map tools of the quest editor (issue #183, phase 3): the tool bar over a custom quest's map, and
// what the pointer does on the map with each tool.
//
// What it owns: which tool is in hand, the tool bar and its hint, turning a pointer on the map into a square or a wall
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
];
const EDGE_TOOLS = new Set(["door", "secret"]);
let tool = "select", drag = null, ctx = null, box = null;

function toolsHtml() {
  return `<div class="tools" role="toolbar" aria-label="Map tools">${TOOLS.map(t => `<button class="tool${t.id === tool ? " on" : ""}" data-tool="${t.id}" aria-pressed="${t.id === tool}">${t.label}</button>`).join("")}</div>`
    + `<div class="hint" id="toolhint">${TOOLS.find(t => t.id === tool).hint}</div>`;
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
  if (box) box.dataset.tool = id;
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
      const n = tool === "stairs" ? 2 : 1;
      a = { x: Math.min(p.x, W - n) * C + 1, y: Math.min(p.y, H - n) * C + 1, width: n * C - 2, height: n * C - 2 };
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
  }
  hover(p);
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

// Start the tools on a custom quest's map box. c: { select(pick), redraw(), say(text), changed() } from main.js.
function attach(mapbox, c) {
  box = mapbox;
  ctx = c;
  box.dataset.tool = tool;
  box.addEventListener("pointerdown", down);
  box.addEventListener("pointermove", move);
  box.addEventListener("pointerup", up);
  box.addEventListener("pointercancel", up);
  box.addEventListener("pointerleave", () => { if (!drag) hover(null); });
}

export { attach, currentTool, setTool, TOOLS, toolsHtml };
