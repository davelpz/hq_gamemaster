// editor/map.js: a whole quest drawn as one SVG for the quest editor (issue #183), every piece on it, secrets included.
//
// What it owns: turning a quest file (data/quests/<book>/questN.json, DESIGN.md section 4.2) into SVG markup, and
// naming each piece so the editor can say what was clicked (data-pick="<kind>:<index>", see pieceAt in main.js). The
// look follows the approved mockup: rock dark, rooms and corridors in two stone tones, walls red, doors brass, secret
// doors dashed violet, monsters as round portraits.
// What it does not own: the page, the selection's panel (main.js), or any rule. It reads the quest and nothing else,
// and imports only the printed board (layout.js), so it is the same drawing for a Quest Book quest and a custom one.
import { H, isWallEdge, reg, W } from "../layout.js";

const C = 40;                                      // a square, in SVG units: the board's own 1040 x 760
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
// The file id of a portrait (web/portraits): a named monster's name ("witch_lord") or a monster type, as on the phone.
const portraitId = name => String(name).toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
const TITLE = s => String(s).replace(/_/g, " ").replace(/\b\w/g, ch => ch.toUpperCase());

// What a click can select: the kind of piece and where its list is in the quest file.
const LISTS = { monster: "monsters", furniture: "furniture", door: "doors", secret: "secretDoors", blocked: "blocked", trap: "traps" };

function floor(q) {
  const rock = new Set(q.rock || []), out = [];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (rock.has(`${x},${y}`)) { out.push(`<rect class="rock" x="${x * C}" y="${y * C}" width="${C}" height="${C}"/>`); continue; }
    out.push(`<rect class="sq ${regionClass(x, y)}" x="${x * C + .5}" y="${y * C + .5}" width="${C - 1}" height="${C - 1}"/>`);
  }
  return { out, rock };
}
const regionClass = (x, y) => (reg(x, y) ? "room" : "hall");        // a room has a letter, a corridor none

// The walls: every edge of the printed board with a wall, unless solid rock is on both sides.
function walls(rock) {
  const out = [], open = (x, y) => x >= 0 && y >= 0 && x < W && y < H && !rock.has(`${x},${y}`);
  for (let y = 0; y <= H; y++) for (let x = 0; x <= W; x++) {
    if (y < H && isWallEdge("V", x, y) && (open(x - 1, y) || open(x, y)))
      out.push(`M${x * C} ${y * C}v${C}`);
    if (x < W && isWallEdge("H", x, y) && (open(x, y - 1) || open(x, y)))
      out.push(`M${x * C} ${y * C}h${C}`);
  }
  return `<path class="wall" d="${out.join("")}"/>`;
}

// A door on its edge: brass; one that never opens (door "false") grey and crossed; a secret door dashed violet.
function door(d, i, kind) {
  const v = d.d === "V", x = d.x * C, y = d.y * C;
  const r = v ? `x="${x - 7}" y="${y + 7}" width="14" height="${C - 14}"` : `x="${x + 7}" y="${y - 7}" width="${C - 14}" height="14"`;
  const cls = kind === "secret" ? "secret" + (d.search === false ? " hidden" : "") : d.false ? "door shut" : "door";
  const lock = d.lock ? `<circle class="lockmark" cx="${x + (v ? 0 : C / 2)}" cy="${y + (v ? C / 2 : 0)}" r="5"/>` : "";   // a locked door
  return `<g data-pick="${kind}:${i}"><rect class="${cls}" ${r} rx="3"/>${lock}</g>`;
}

function furniture(f, i) {
  const x = f.x * C, y = f.y * C, w = f.w * C, h = f.h * C;
  const label = esc(TITLE(f.t)), long = Math.max(w, h), small = Math.min(w, h) < C * 1.5 && long < C * 2;
  const cx = x + w / 2, cy = y + h / 2, up = h > w ? ` transform="rotate(-90 ${cx} ${cy})"` : "";   // a tall piece: read it sideways
  const size = Math.min(small ? 10 : 13, (long - 10) / (label.length * .55));                     // the name fits its piece
  return `<g class="furn${f.place ? " place" : ""}" data-pick="furniture:${i}"><rect x="${x + 4}" y="${y + 4}" width="${w - 8}" height="${h - 8}" rx="5"/>`
    + `<text x="${cx}" y="${cy + size * .38}" font-size="${size.toFixed(1)}"${up}>${label}</text></g>`;
}

const TRAP_MARK = { pit: "M-9 -9h18v18h-18z", spear: "M0 -11l5 9h-3v12h-4v-12h-3z", block: "M-10 -10h20v20h-20zM-10 -10l20 20M10 -10l-20 20",
  tripwire: "M-11 0h22M-11 -5v10M11 -5v10" };   // a wire between two pegs
function trap(t, i) {
  if (t.note) return "";                           // a chest trap: it belongs to the furniture with that note
  const cx = t.x * C + C / 2, cy = t.y * C + C / 2;
  return `<g class="trap" data-pick="trap:${i}" transform="translate(${cx} ${cy})"><circle r="15"/>`
    + `<path d="${TRAP_MARK[t.kind] || TRAP_MARK.pit}"/></g>`;
}

// A monster: its portrait in a ring, red for a plain one, gold for one with a name of its own.
function monster(m, i, portraits) {
  const own = m.name ? portraitId(m.name) : "", id = own && portraits.has(own) ? own : portraitId(m.t);
  const cx = m.x * C + C / 2, cy = m.y * C + C / 2, r = 17;
  return `<g class="mon${m.name ? " named" : ""}" data-pick="monster:${i}">`
    + `<clipPath id="cp${i}"><circle cx="${cx}" cy="${cy}" r="${r}"/></clipPath>`
    + `<circle class="disc" cx="${cx}" cy="${cy}" r="${r}"/>`
    + `<image href="portraits/${id}.webp" x="${cx - r}" y="${cy - r}" width="${2 * r}" height="${2.4 * r}" clip-path="url(#cp${i})" preserveAspectRatio="xMidYMin slice"/>`
    + `<circle class="ring" cx="${cx}" cy="${cy}" r="${r}"/></g>`;
}

function stairs(s) {
  if (!s) return "";
  const x = s.x * C, y = s.y * C, lines = [0, 1, 2, 3, 4, 5].map(k => `<path d="M${x + 8} ${y + 12 + k * 11}h${2 * C - 16}"/>`).join("");
  return `<g class="stairs" data-pick="stairs:0"><rect x="${x + 3}" y="${y + 3}" width="${2 * C - 6}" height="${2 * C - 6}" rx="4"/>${lines}</g>`;
}

// Small round marks: start squares (numbered in party order), the Escape square, the teleport squares (numbered by
// the dice roll that sends a hero there).
function marks(q) {
  const out = [], mark = (x, y, cls, text, pick) => out.push(`<g class="mark ${cls}" data-pick="${pick}">`
    + `<circle cx="${x * C + C / 2}" cy="${y * C + C / 2}" r="12"/><text x="${x * C + C / 2}" y="${y * C + C / 2 + 5}">${esc(text)}</text></g>`);
  (q.start || []).forEach(([x, y], i) => mark(x, y, "start", i + 1, `start:${i}`));
  if (q.escapeTo) mark(q.escapeTo[0], q.escapeTo[1], "escape", "E", "escape:0");
  for (const [n, [x, y]] of Object.entries(q.teleport || {})) mark(x, y, "teleport", n, `teleport:${n}`);
  return out.join("");
}

function letters(q) {
  return Object.entries(q.letters || {}).map(([k, [x, y]]) => `<g class="letter" data-pick="letter:${esc(k)}">`
    + `<rect x="${x * C + 2}" y="${y * C + 2}" width="20" height="20" rx="4"/><text x="${x * C + 12}" y="${y * C + 17}">${esc(k)}</text></g>`).join("");
}

// The whole quest. portraits: the portrait ids the server has (a named monster without one shows its type's).
function questSvg(q, portraits = new Set()) {
  const { out, rock } = floor(q);
  return `<svg class="qmap" viewBox="0 0 ${W * C} ${H * C}" role="img" aria-label="${esc(q.name)}: the whole quest map">`
    + out.join("") + walls(rock)
    + (q.blocked || []).map((b, i) => `<g class="blocked" data-pick="blocked:${i}"><rect x="${b.x * C + 4}" y="${b.y * C + 4}" width="${C - 8}" height="${C - 8}" rx="4"/>`
      + `<path d="M${b.x * C + 11} ${b.y * C + 11}l18 18M${b.x * C + 29} ${b.y * C + 11}l-18 18"/></g>`).join("")
    + stairs(q.stairs) + (q.furniture || []).map(furniture).join("") + (q.traps || []).map(trap).join("")
    + (q.doors || []).map((d, i) => door(d, i, "door")).join("") + (q.secretDoors || []).map((d, i) => door(d, i, "secret")).join("")
    + marks(q) + (q.monsters || []).map((m, i) => monster(m, i, portraits)).join("") + letters(q)
    + `<rect class="sel" id="qsel" x="0" y="0" width="0" height="0" rx="6"/></svg>`;
}

// Where a piece lies, in SVG units, for the selection frame: {x, y, w, h}, or null.
function pieceBox(q, kind, key) {
  const list = LISTS[kind] ? q[LISTS[kind]] || [] : null, e = list ? list[+key] : null;
  if (kind === "furniture" && e) return { x: e.x * C, y: e.y * C, w: e.w * C, h: e.h * C };
  if ((kind === "door" || kind === "secret") && e) return e.d === "V" ? { x: e.x * C - 10, y: e.y * C, w: 20, h: C } : { x: e.x * C, y: e.y * C - 10, w: C, h: 20 };
  if (e) return { x: e.x * C, y: e.y * C, w: C, h: C };
  if (kind === "letter" && q.letters && q.letters[key]) return { x: q.letters[key][0] * C, y: q.letters[key][1] * C, w: C, h: C };
  if (kind === "stairs" && q.stairs) return { x: q.stairs.x * C, y: q.stairs.y * C, w: 2 * C, h: 2 * C };
  const at = kind === "start" ? (q.start || [])[+key] : kind === "escape" ? q.escapeTo : kind === "teleport" ? (q.teleport || {})[key] : null;
  return at ? { x: at[0] * C, y: at[1] * C, w: C, h: C } : null;
}

export { LISTS, pieceBox, portraitId, questSvg, TITLE };
