// board/map.js: the map in the 3D HUD (issue #214): a round minimap in the top-right corner and, on a click or M,
// the big map in the game's frame. Both are the board drawn flat from game/state (what the 2D board showed: the
// rooms and corridors the heroes have seen, under the fog), in the HUD's dark stone and gold, with no clicks of its
// own: playing is done in 3D. Since the 2D board went (issue #214, phase 2) this is the only flat drawing of the
// board on the big screen. The minimap follows the spot the camera looks at and shows what the camera sees as a
// dotted wedge (the map stays north-up and the wedge turns as the camera orbits); a click on a square of the big
// map glides the camera there.
//
// Owns: drawing the board flat (drawMap), the minimap, the big map pop-up and the M key. Nothing of playing (the 3D
// view's clicks) nor of the camera (view3d.js asks the 3D view). No rules: it only draws what the browser was sent,
// so nothing new reaches it.
import { $, allyMeta, CS, esc, exploredSet, FURN_LABEL, H, hasFx, HERO_META, isWallEdge, K, knownTraps, MON_META, monsterName, parseDoor, reg, S, shownHero, shownMonsters, theHero, TRAP_NAME, ui, W } from "./core.js";
import { cameraView, lookAtSquare } from "./view3d.js";

const NS = "http://www.w3.org/2000/svg";
// The HUD's map colours: dark stone floors, gold walls (the frames' gold), a fog darker than the floor.
const PAL = { room: "#3d3026", corridor: "#272019", grid: "#ffffff14", wall: "#e7c573", fog: "#0d0a08", furn: "#5e4a34", chest: "#7a4a22",
  furnEdge: "#1a120c", label: "#e8dcc2", blocked: "#14100d", blockedX: "#6b5a44", stairs: "#6b5a44", stairLines: "#c9b27c",
  door: "#8b5a2b", doorEdge: "#2b1a0e", secret: "#8d867e", trap: "#e0603c", monster: "#2f6a3c", monsterEdge: "#0f2416", token: "#f2ebdb", active: "#ffe7a8" };

function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}

// ---------- The board, drawn flat ----------
// Into svg (emptied first), in board pixels (CS per square): floors, the stairway, furniture, blocked squares, the
// traps the heroes know of, walls, the fog over what they have not seen, the doors they know of and the figures.
// The layers the 2D board had, without its move highlights, clicks and animations.
function drawMap(svg) {
  svg.replaceChildren();
  if (!S) return;
  const g = el("g", {}, svg);
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
    el("rect", { x: x*CS, y: y*CS, width: CS, height: CS, fill: reg(x, y) ? PAL.room : PAL.corridor, stroke: PAL.grid, "stroke-width": 1 }, g);
  const st = S.board && S.board.stairs;
  if (st) {
    el("rect", { x: st.x*CS+2, y: st.y*CS+2, width: CS*2-4, height: CS*2-4, fill: PAL.stairs }, g);
    for (let i = 1; i < 6; i++) el("line", { x1: st.x*CS+4, y1: st.y*CS+i*CS/3, x2: st.x*CS+CS*2-4, y2: st.y*CS+i*CS/3, stroke: PAL.stairLines, "stroke-width": 2 }, g);
  }
  for (const f of Object.values(S.furniture || {})) {
    el("rect", { x: f.x*CS+4, y: f.y*CS+4, width: f.w*CS-8, height: f.h*CS-8, rx: 4, fill: f.t === "chest" ? PAL.chest : PAL.furn, stroke: PAL.furnEdge, "stroke-width": 2 }, g);
    const lbl = FURN_LABEL[f.t] || "", tall = f.h > f.w, room = (tall ? f.h : f.w) * CS - 10;
    const fs = Math.max(7, Math.min(12, room / (Math.max(1, lbl.length) * .56))), tx = (f.x + f.w/2)*CS, ty = (f.y + f.h/2)*CS;
    el("text", { x: tx, y: ty + fs*.35, "text-anchor": "middle", "font-size": fs.toFixed(1), fill: PAL.label, "font-weight": 700,
      transform: tall ? `rotate(-90 ${tx} ${ty})` : "" }, g, lbl);
  }
  for (const b of Object.values(S.blocked || {})) {
    el("rect", { x: b.x*CS+1, y: b.y*CS+1, width: CS-2, height: CS-2, fill: PAL.blocked }, g);
    el("path", { d: `M${b.x*CS+7} ${b.y*CS+7}L${b.x*CS+CS-7} ${b.y*CS+CS-7}M${b.x*CS+CS-7} ${b.y*CS+7}L${b.x*CS+7} ${b.y*CS+CS-7}`, stroke: PAL.blockedX, "stroke-width": 3 }, g);
  }
  for (const t of knownTraps()) {
    const x = t.x*CS, y = t.y*CS;
    const r = el("rect", { x: x+5, y: y+5, width: CS-10, height: CS-10, rx: 4, fill: t.sprung ? "#000000aa" : "none", stroke: PAL.trap, "stroke-width": 2, "stroke-dasharray": t.sprung ? "" : "5 3" }, g);
    el("title", {}, r, (t.sprung ? "Sprung " : "Found: ") + (TRAP_NAME[t.kind] || "trap"));
  }
  const walls = [];
  for (let y = 0; y < H; y++) for (let x = 0; x <= W; x++) if (isWallEdge("V", x, y)) walls.push(`M${x*CS} ${y*CS}V${(y+1)*CS}`);
  for (let y = 0; y <= H; y++) for (let x = 0; x < W; x++) if (isWallEdge("H", x, y)) walls.push(`M${x*CS} ${y*CS}H${(x+1)*CS}`);
  el("path", { d: walls.join(""), stroke: PAL.wall, "stroke-width": 5, "stroke-linecap": "square", fill: "none" }, g);
  const known = exploredSet();
  if (known) {
    const fog = [];
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (!known.has(K(x, y))) {
      const x0 = x*CS - (x === 0 ? 4 : 1), y0 = y*CS - (y === 0 ? 4 : 1), x1 = (x+1)*CS + (x === W-1 ? 4 : 1), y1 = (y+1)*CS + (y === H-1 ? 4 : 1);
      fog.push(`M${x0} ${y0}H${x1}V${y1}H${x0}z`);
    }
    if (fog.length) el("path", { d: fog.join(""), fill: PAL.fog, class: "fog" }, g);
  }
  const secret = new Set(S.secretFound || []);
  for (const d of Object.keys(S.doors || {}).map(parseDoor)) {
    const open = S.doors[d.key] === "open", vert = d.d === "V";
    const cx = vert ? d.x*CS : (d.x + .5)*CS, cy = vert ? (d.y + .5)*CS : d.y*CS, w = vert ? 12 : 26, h = vert ? 26 : 12;
    el("rect", { x: cx - w/2, y: cy - h/2, width: w, height: h, rx: 2, fill: open ? PAL.room : secret.has(d.key) ? PAL.secret : PAL.door,
      stroke: open ? PAL.door : PAL.doorEdge, "stroke-width": 2, "stroke-dasharray": open ? "3 3" : "" }, g);
  }
  drawFigures(g);
}
function drawFigures(g) {
  for (const m of Object.values(shownMonsters())) {
    const cx = (m.x + .5)*CS, cy = (m.y + .5)*CS;
    const gg = el("g", { class: "mm-mon", "data-mon": m.id }, g);
    el("circle", { cx, cy, r: 15, fill: PAL.monster, stroke: PAL.monsterEdge, "stroke-width": 2.5 }, gg);
    el("text", { x: cx, y: cy + 5, "text-anchor": "middle", "font-size": 13, "font-weight": 700, fill: PAL.token }, gg, (MON_META[m.t] || ["", "?"])[1]);
    el("title", {}, gg, monsterName(m));
  }
  for (const a of Object.values(S.allies || {})) {
    const am = allyMeta(a), cx = (a.x + .5)*CS, cy = (a.y + .5)*CS;
    const gg = el("g", { class: "mm-ally", "data-ally": a.id, opacity: a.alive === false ? .5 : 1 }, g);
    el("rect", { x: cx - 14, y: cy - 14, width: 28, height: 28, rx: 7, fill: am.color, stroke: PAL.token, "stroke-width": 2 }, gg);
    el("text", { x: cx, y: cy + 6, "text-anchor": "middle", "font-size": 16, "font-weight": 800, fill: "#fff" }, gg, am.init);
    el("title", {}, gg, am.label);
  }
  const placed = {};
  for (const id of S.order || []) {
    const h = shownHero(id);
    if (!h || h.escaped) continue;
    const n = placed[K(h.x, h.y)] = (placed[K(h.x, h.y)] || 0) + 1, off = n > 1 ? [[0, 0], [8, -8], [-8, 8], [8, 8]][n - 1] : [0, 0];
    const cx = (h.x + .5)*CS + off[0], cy = (h.y + .5)*CS + off[1];
    const gg = el("g", { class: "mm-hero", "data-hero": id, opacity: h.alive ? 1 : .5 }, g);
    if (S.active === id && h.alive) el("circle", { cx, cy, r: 21, fill: "none", stroke: PAL.active, "stroke-width": 4, class: "mm-active" }, gg);
    el("circle", { cx, cy, r: 16, fill: hasFx(h, "stone") ? "#8d8b86" : HERO_META[id].color, stroke: PAL.token, "stroke-width": 2.5 }, gg);
    el("text", { x: cx, y: cy + 6, "text-anchor": "middle", "font-size": 17, "font-weight": 800, fill: "#fff" }, gg, h.alive ? HERO_META[id].init : "\u2620");
    el("title", {}, gg, theHero(id));
  }
}

// ---------- The minimap ----------
// MINI squares across, centred on the spot the camera looks at but kept inside the board, so the edge of the
// dungeon does not leave half the circle empty.
const MINI = 9;
let lastView = "";
function miniBox(target) {
  const span = MINI * CS, lo = span/2 - CS;      // one square past the edge, so a hero on the outer corridor is not cut by the ring
  const cx = Math.max(lo, Math.min(W*CS - lo, target.x * CS)), cy = Math.max(lo, Math.min(H*CS - lo, target.y * CS));
  return [cx - span/2, cy - span/2, span, span];
}
// Each frame while the minimap shows: follow the camera. Only the viewBox and the wedge change (cheap); the board
// itself is drawn again by renderMaps when the game changes.
function followCamera() {
  requestAnimationFrame(followCamera);
  const svg = $("miniMap");
  if (!svg || !S || document.hidden) return;
  // Without the 3D view (it failed, or the tests switched it off) there is no camera: centre on the active hero.
  const h = S.active && shownHero(S.active);
  const v = cameraView() || (h ? { target: { x: h.x + .5, y: h.y + .5 }, corners: [] } : null);
  if (!v) return;
  const box = miniBox(v.target), pts = v.corners.map(c => `${(c.x*CS).toFixed(0)},${(c.y*CS).toFixed(0)}`).join(" ");
  const key = box.map(n => n.toFixed(0)).join(" ") + "|" + pts;
  if (key === lastView) return;
  lastView = key;
  svg.setAttribute("viewBox", box.map(n => n.toFixed(1)).join(" "));
  const wedge = svg.querySelector(".mm-wedge");
  if (wedge) wedge.setAttribute("points", pts);
}
function drawMini() {
  const svg = $("miniMap");
  if (!svg) return;
  drawMap(svg);
  el("polygon", { class: "mm-wedge", points: "", fill: "rgba(255,231,168,.12)", stroke: "rgba(255,231,168,.7)", "stroke-width": 4, "stroke-dasharray": "10 7", "vector-effect": "non-scaling-stroke" }, svg);
  lastView = "";                          // the wedge was drawn again: put it back where the camera is
}

// ---------- The big map ----------
let bigBox = null, drag = null, mapIsOpen = false;
const mapOpen = () => mapIsOpen;
// What the heroes have seen, as a box in board pixels, one square of margin round it (the whole board in the
// #zargon peek view or an old save without the fog).
function seenBox() {
  const known = exploredSet();
  if (!known || !known.size) return [-CS/2, -CS/2, W*CS + CS, H*CS + CS];
  let x0 = W, y0 = H, x1 = 0, y1 = 0;
  for (const k of known) { const [x, y] = k.split(",").map(Number); x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
  return fitBox([(x0 - 1)*CS, (y0 - 1)*CS, (x1 - x0 + 3)*CS, (y1 - y0 + 3)*CS]);
}
// Widen a box to the map pane's shape, so the map is never stretched and the box's middle stays in the middle.
function fitBox([x, y, w, h]) {
  const pane = $("bigMap"), r = pane && pane.clientHeight ? pane.clientWidth / pane.clientHeight : 1.2;
  if (w / h < r) { const nw = h * r; x -= (nw - w) / 2; w = nw; } else { const nh = w / r; y -= (nh - h) / 2; h = nh; }
  return [x, y, w, h];
}
function setBox(b) {
  const minW = 5 * CS, maxW = (W + 4) * CS;
  let [x, y, w, h] = b;
  const k = w < minW ? minW / w : w > maxW ? maxW / w : 1;
  if (k !== 1) { x -= (w*k - w) / 2; y -= (h*k - h) / 2; w *= k; h *= k; }
  bigBox = [x, y, w, h];
  $("bigMap").setAttribute("viewBox", bigBox.map(n => n.toFixed(1)).join(" "));
}
function zoom(by, at) {                    // by < 1 zooms in, round board point `at` (the middle when not given)
  const [x, y, w, h] = bigBox, ax = at ? at[0] : x + w/2, ay = at ? at[1] : y + h/2;
  setBox([ax - (ax - x)*by, ay - (ay - y)*by, w*by, h*by]);
}
function centreOn(x, y) {
  const [, , w, h] = bigBox;
  setBox([(x + .5)*CS - w/2, (y + .5)*CS - h/2, w, h]);
}
const boardPoint = (svg, e) => {
  const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  return [p.x, p.y];
};

function bigSide() {
  if (!S) return "";
  const hero = id => {
    const h = shownHero(id);
    if (!h) return "";
    const turn = S.active === id && S.phase === "heroes" ? '<span class="bm-turn">Turn</span>' : "";
    const where = h.escaped ? "Has escaped" : !h.alive ? "Has fallen" : `Body ${h.body} of ${h.maxBody}`;
    return `<button type="button" class="bm-row" data-at="${h.x},${h.y}"${h.escaped ? " disabled" : ""}><span class="bm-dot" style="background:${esc(HERO_META[id].color)}">${esc(HERO_META[id].init)}</span>
      <span class="bm-who"><b>${esc(theHero(id))}</b><small>${esc(where)}</small></span>${turn}</button>`;
  };
  const mons = Object.values(shownMonsters());
  const monRows = mons.map(m => `<button type="button" class="bm-row" data-at="${m.x},${m.y}"><span class="bm-dot foe">${esc((MON_META[m.t] || ["", "?"])[1])}</span>
      <span class="bm-who"><b>${esc(monsterName(m))}</b><small>Body ${m.body ?? m.maxBody}</small></span></button>`).join("");
  const key = [["wall", "Wall"], ["door", "Door"], ["secret", "Secret door, found"], ["stairs", "Stairway"], ["blocked", "Blocked"], ["trap", "Trap the heroes know of"]]
    .map(([k, label]) => `<div class="bm-key"><span class="bm-sw ${k}"></span>${label}</div>`).join("");
  return `<div class="bm-k">Heroes</div>${(S.order || []).map(hero).join("")}
    <div class="bm-k">Monsters in sight</div>${monRows || '<p class="bm-none">None in sight.</p>'}
    <div class="bm-k">Key</div>${key}
    <p class="bm-hint">Only what the heroes have seen. Drag to look around, scroll to zoom, click a square to send the camera there.</p>`;
}
function drawBig() {
  if (!mapIsOpen) return;
  drawMap($("bigMap"));
  el("rect", { class: "bm-hover", x: 0, y: 0, width: CS, height: CS, rx: 4, fill: "none", stroke: PAL.active, "stroke-width": 3, visibility: "hidden" }, $("bigMap"));
  $("bigMapSide").innerHTML = bigSide();
  const who = S && S.active && HERO_META[S.active] ? theHero(S.active) : "";
  $("bmCentre").hidden = !who;
  $("bmCentre").lastElementChild.textContent = who;
  $("bigMapQuest").textContent = S && S.board ? `Quest ${S.board.quest} · ${S.board.name || ""}` : "";
}
function openMap() {
  if (!S) return;
  mapIsOpen = true;
  $("mapModal").hidden = false;
  $("mapBtn").setAttribute("aria-expanded", "true");
  drawBig();
  setBox(seenBox());
  $("bmClose").focus();
}
function closeMap() {
  if (!mapIsOpen) return;
  mapIsOpen = false;
  $("mapModal").hidden = true;
  $("mapBtn").setAttribute("aria-expanded", "false");
  $("mapBtn").focus();
}

// Called by render() (main.js) with every new game/state: draw both maps again.
function renderMaps() {
  drawMini();
  drawBig();
}

// ---------- Wiring ----------
$("mapBtn").addEventListener("click", openMap);
$("bmClose").addEventListener("click", closeMap);
$("mapModal").addEventListener("click", e => { if (e.target === $("mapModal")) closeMap(); });
$("bmIn").addEventListener("click", () => zoom(.75));
$("bmOut").addEventListener("click", () => zoom(1 / .75));
$("bmWhole").addEventListener("click", () => setBox(fitBox([-CS/2, -CS/2, W*CS + CS, H*CS + CS])));
$("bmCentre").addEventListener("click", () => { const h = S && S.active && shownHero(S.active); if (h) centreOn(h.x, h.y); });
$("bigMapSide").addEventListener("click", e => {
  const row = e.target.closest("[data-at]");
  if (row) { const [x, y] = row.dataset.at.split(",").map(Number); centreOn(x, y); }
});
const big = $("bigMap");
big.addEventListener("wheel", e => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, boardPoint(big, e)); }, { passive: false });
big.addEventListener("pointerdown", e => { drag = { x: e.clientX, y: e.clientY, box: bigBox.slice(), moved: false }; big.setPointerCapture(e.pointerId); });
big.addEventListener("pointermove", e => {
  const hover = big.querySelector(".bm-hover");
  if (drag) {
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (Math.hypot(dx, dy) > 5) drag.moved = true;
    if (drag.moved) {
      const k = drag.box[2] / big.clientWidth;
      setBox([drag.box[0] - dx*k, drag.box[1] - dy*k, drag.box[2], drag.box[3]]);
    }
  }
  if (!hover) return;
  const [px, py] = boardPoint(big, e), sx = Math.floor(px / CS), sy = Math.floor(py / CS);
  const on = sx >= 0 && sy >= 0 && sx < W && sy < H && !(drag && drag.moved);
  hover.setAttribute("visibility", on ? "visible" : "hidden");
  if (on) { hover.setAttribute("x", sx*CS); hover.setAttribute("y", sy*CS); }
});
big.addEventListener("pointerup", e => {
  const d = drag;
  drag = null;
  if (!d || d.moved) return;
  const [px, py] = boardPoint(big, e), sx = Math.floor(px / CS), sy = Math.floor(py / CS);
  if (sx < 0 || sy < 0 || sx >= W || sy >= H) return;
  lookAtSquare(sx, sy);                   // the camera glides there; the map closes so the player sees it
  closeMap();
});
big.addEventListener("pointerleave", () => { const h = big.querySelector(".bm-hover"); if (h) h.setAttribute("visibility", "hidden"); });
// M opens and closes the map, in 3D, when no other pop-up, scroll or the title screen is up and no box is typed in.
document.addEventListener("keydown", e => {
  if (e.key.toLowerCase() !== "m" || e.ctrlKey || e.altKey || e.metaKey || e.repeat) return;
  if (e.target.closest && e.target.closest("input, textarea, select")) return;
  if (mapIsOpen) { closeMap(); return; }
  if (ui.title || document.querySelector(".modal-back:not([hidden]), #qnote:not([hidden]), #cardView:not([hidden])")) return;
  openMap();
});
requestAnimationFrame(followCamera);

export { closeMap, drawMap, mapOpen, openMap, renderMaps };
