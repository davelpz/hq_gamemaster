// board/monsters.js: the monster cards (issue #175): who is on the board and what they can do, at a glance. In 3D
// they are a rail down the right side, facing the heroes' rail; in 2D small cards under the heroes in the sidebar
// (the same elements: board.css "Monster cards" places them). A click opens the larger card: in 3D a drawer that
// slides out from the rail with a pointer at the clicked card (issue #208, the mirror of the hero drawer), in 2D a
// centred window with the same look.
//
// One card per kind of monster, with a count: three goblins have the same numbers, so they share a card. A monster
// with a name of its own, or with other numbers than the rest of its type, gets its own.
//
// What it owns: grouping and ordering the cards, drawing them, the larger card, and which monsters are pointed at
// (pointedIds, which the 2D and 3D boards mark). What it does not own: the numbers (game/state, as the server sends
// them), what may be attacked (S.options), and the marks on the board (view.js, board3d/pick.js).
//
// The larger card leaves out what the players should find out by playing (Dave, 19 Dec 2026): the Dread spells a
// monster knows, what it is immune to, and the one weapon that harms it.
import { $, esc, monsterFacts, monsterName, requestRender, S, shownMonsters, ui } from "./core.js";
import { STAT, statHtml } from "./stats.js";
import { monsterArt } from "../phone/art.js";

const STATS = [["atk", "Attack", "attack"], ["def", "Defend", "defend"], ["body", "Body", "maxBody"], ["mind", "Mind", "mind"], ["move", "Move", "move"]];

let hoverKey = null;          // the card under the mouse
let openKey = null;           // the group whose larger card is open
let attacker = null;          // the monster whose attack or spell is playing (fx.js, setAttacker)

const typeName = m => monsterFacts(m).type;
const groupKey = m => [m.t, m.name || "", m.attack, m.defend, m.maxBody, m.mind, m.move].join("|");

// The monsters as the cards show them: as the board does (core.js shownMonsters), and a monster a hero is attacking
// as it was until the battle panel shows the result, so the card does not tell it while the dice still roll.
const cardMonsters = () => ({ ...shownMonsters(), ...ui.heldCards });

// [{key, name, list: [monster, ...]}]: named monsters first, then the kinds nearest the active hero. Measured from
// where the hero's turn began, so the cards do not change places while they walk.
function groups() {
  const by = new Map();
  for (const m of Object.values(cardMonsters())) {
    const key = groupKey(m);
    if (!by.has(key)) by.set(key, { key, name: m.name || typeName(m), list: [] });
    by.get(key).list.push(m);
  }
  const h = S.heroes && S.heroes[S.active], t = S.turn;
  const at = h ? [(t && t.sx) ?? h.x, (t && t.sy) ?? h.y] : null;
  const far = g => at ? Math.min(...g.list.map(m => Math.abs(m.x - at[0]) + Math.abs(m.y - at[1]))) : 0;
  for (const g of by.values()) {
    if (g.list.length === 1) g.name = monsterName(g.list[0]);             // the last one standing is still "Goblin 2"
    g.list.sort((a, b) => (a.n || 0) - (b.n || 0));
  }
  return [...by.values()].map(g => ({ ...g, named: !!g.list[0].name, far: far(g) }))
    .sort((a, b) => Number(b.named) - Number(a.named) || a.far - b.far || a.name.localeCompare(b.name));
}

// The monsters to mark on the board: those of the card the mouse is on, or of the larger card that is open (on a
// tablet there is no pointing, so opening a card does it).
function pointedIds() {
  const key = hoverKey || openKey;
  return key && S ? Object.values(cardMonsters()).filter(m => groupKey(m) === key).map(m => m.id) : [];
}

// ---------- The cards ----------
const heart = full => `<i class="ht${full ? "" : " lost"}"></i>`;
const hearts = m => `<span class="hts">${Array.from({ length: m.maxBody }, (_, i) => heart(i < m.body)).join("")}</span>`;
// ``band``: the cards are wider than the pictures, so only a band of each shows: where the face is (art.face), when that
// is not near the top (board.css's 18%).
function picture(m, band = true) {
  const art = monsterArt(m);
  return `<img alt="" src="${esc(art.src)}"${art.alt ? ` data-alt="${esc(art.alt)}"` : ""}${band && art.face ? ` style="object-position:50% ${art.face * 100}%"` : ""} data-letter="${esc(art.letter)}" draggable="false">`;
}
// A portrait that is not there: the type's own (a named monster without one), else the first letter.
function pictureFailed(e) {
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.alt) { img.src = img.dataset.alt; delete img.dataset.alt; return; }
  const s = document.createElement("span");
  s.className = "init"; s.textContent = img.dataset.letter || "?";
  img.replaceWith(s);
}
function cardHtml(g) {
  const m = g.list[0], n = g.list.length;
  const body = m.maxBody > 1 ? `<span class="bodies">${g.list.map(hearts).join("")}</span>` : "";
  return `<span class="pt">${picture(m)}${n > 1 ? `<span class="count">×${n}</span>` : ""}${body}</span>
    <span class="top"><span class="name">${esc(g.name)}${n > 1 ? ` <span class="n">×${n}</span>` : ""}</span>${body}</span>
    <span class="stats">${STATS.map(([k, label, field]) => statHtml(k, m[field], label)).join("")}</span>
    <span class="nm">${esc(g.name)}</span>`;
}
const cardLabel = g => `${g.name}${g.list.length > 1 ? `, ${g.list.length} on the board` : ""}: ${STATS.map(([, label, f]) => `${label} ${g.list[0][f]}`).join(", ")}. Details`;

const cards = new Map();      // key -> its button: kept between renders, so a card slides in once and hovering holds
function renderMonsters() {
  const rail = $("monRail");
  const list = S && S.phase !== "armory" ? groups() : [];
  const keys = new Set(list.map(g => g.key));
  for (const [key, b] of cards) if (!keys.has(key)) { b.remove(); cards.delete(key); if (hoverKey === key) hoverKey = null; }
  list.forEach((g, i) => {
    let b = cards.get(g.key);
    if (!b) {
      b = document.createElement("button");
      b.type = "button";
      b.dataset.key = g.key;
      cards.set(g.key, b);
    }
    const html = cardHtml(g);
    if (b.dataset.html !== html) { b.innerHTML = html; b.dataset.html = html; b.setAttribute("aria-label", cardLabel(g)); }
    b.className = `mon${g.named ? " named" : ""}${g.list.some(m => m.id === ui.selected) ? " sel" : ""}${g.list.some(m => m.id === attacker) ? " striking" : ""}${g.key === openKey ? " peek" : ""}`;
    if (rail.children[i] !== b) rail.insertBefore(b, rail.children[i] || null);      // only a card out of place moves
  });
  fitRail(list.length);
  document.body.classList.toggle("has-mons", list.length > 0);
  if (openKey) drawDetail(list.find(g => g.key === openKey));
}
// The 3D rail's size for n cards: they share what is free between the view buttons and the log (a narrow window hides
// the log: board.css, 1100px), the portraits giving way; past what fits with a portrait worth seeing, two columns.
const CARD_REST = 84, MIN_PT = 40, MAX_PT = 100, MINIMAP = 258;            // px: a card without its portrait (the shield point included), with the gap under it
function fitRail(n) {
  // 30px more than before #200 phase 4: the round camera buttons and their keys stand taller; MINIMAP more since the
  // minimap ring sits over the rail (issue #214, board.css mon-rail top).
  const rail = $("monRail"), free = window.innerHeight - (window.innerWidth <= 1100 ? 180 : 316) - MINIMAP;
  // One column while the cards fit with a portrait worth seeing, then two, then three (the minimap leaves less room).
  const fit = Math.max(1, Math.floor(free / (CARD_REST + MIN_PT)));
  const cols = n <= fit ? 1 : n <= 2 * fit ? 2 : 3;
  const rows = Math.max(1, Math.ceil(n / cols));
  rail.classList.toggle("two", cols === 2);
  rail.classList.toggle("three", cols === 3);
  rail.style.setProperty("--mpt", `${Math.max(MIN_PT - 12, Math.min(MAX_PT, Math.floor(free / rows) - CARD_REST))}px`);
}
window.addEventListener("resize", () => fitRail(cards.size));

// The monster whose attack or spell is playing (null: none): its card glows red.
function setAttacker(id) {
  if (attacker === id) return;
  attacker = id;
  if (S) renderMonsters();
}

// ---------- The larger card (issue #208: a drawer from the rail) ----------
// The header (name, what it is, Close), the portrait beside Attack, Defend, Mind and Move as medallions, what its kind
// means for the rules, then "On the board": a row per monster with its Body as pips, what is on it now, and a round
// crosshair that selects it on the board. Body is in the rows, not a medallion: each monster has its own.
const COUNT = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const MEDS = [["Attack", "attack", "atk"], ["Defend", "defend", "def"], ["Mind", "mind", "mind"], ["Move", "move", "move"]];
const CROSSHAIR = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="7"/><path d="M12 2v5M12 17v5M2 12h5M17 12h5"/></svg>`;
const CLOSE = `<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>`;
const pips = m => Array.from({ length: m.maxBody }, (_, i) => `<i class="pip${i < m.body ? "" : " lost"}"></i>`).join("");
let detailHtml = "";
function drawDetail(g) {
  if (!g) { closeMonster(); return; }                  // the last of them has gone
  const m = g.list[0], n = g.list.length, facts = monsterFacts(m), tags = facts.about;
  const kind = [g.named ? facts.kind : n > 1 ? `${COUNT[n] || n} on the board` : "", ...tags.map(t => t.label)].filter(Boolean).join(" · ");
  const row = x => {
    const name = monsterName(x), fx = monsterFacts(x).effects.join(", ");
    return `<div class="md-row"><span class="md-who">${esc(name)}</span><span class="md-pips" title="Body ${x.body} of ${x.maxBody}">${pips(x)}</span>` +
      `<b>${x.body} of ${x.maxBody}</b><span class="md-fx">${esc(fx)}</span>` +
      `<button type="button" class="md-aim" data-select="${esc(x.id)}" aria-label="Select ${esc(name)} on the board" title="Select on the board">${CROSSHAIR}</button></div>`;
  };
  const html = `<div class="md-head"><h2 id="monModalTitle">${esc(g.name)}</h2>${kind ? `<p>${esc(kind)}</p>` : ""}</div>
    <button type="button" class="md-x" data-close aria-label="Close">${CLOSE}</button>
    <div class="md-top"><div class="md-pt">${picture(m, false)}</div>
      <div class="md-meds">${MEDS.map(([label, f, k]) => `<div class="med ${k}"><span class="mv">${STAT[k]}<span>${esc(m[f])}</span></span><span class="k">${label}</span></div>`).join("")}</div></div>
    ${tags.map(t => `<p class="md-note">${esc(t.note)}</p>`).join("")}
    <div class="md-k">On the board</div>
    <div class="md-rows">${g.list.map(row).join("")}</div>`;
  if (html !== detailHtml) { $("monModalBody").innerHTML = html; detailHtml = html; }
  $("monModal").hidden = false;
  aimDrawer(g.key);
}
// 3D: the drawer stands level with the clicked card, as near as the window allows (below the top HUD's 16px, its
// bottom on screen), and its pointer (--aim, board.css) aims at the card's middle. A card low on the rail would
// otherwise point below a short drawer. In 2D it is a centred window: no offset, no pointer.
function aimDrawer(key) {
  const card = cards.get(key), body = $("monModalBody");
  if (!card || !document.body.classList.contains("is3d")) { body.style.marginTop = ""; return; }
  const r = card.getBoundingClientRect(), mid = r.top + r.height / 2, h = body.offsetHeight;
  const top = Math.max(16, Math.min(window.innerHeight - h - 16, Math.round(mid - 80)));
  body.style.marginTop = `${top - 16}px`;                             // #monModal's own 16px padding is the rest
  body.style.setProperty("--aim", `${Math.max(24, Math.min(h - 24, Math.round(mid - top)))}px`);
}
const monsterOpen = () => openKey !== null;
function closeMonster() { openKey = null; detailHtml = ""; $("monModal").hidden = true; requestRender(); }

$("monRail").addEventListener("click", e => {
  const b = e.target instanceof Element && e.target.closest(".mon");
  if (!(b instanceof HTMLElement)) return;
  const key = b.dataset.key || null;
  if (key === openKey) { closeMonster(); return; }
  openKey = key;
  requestRender();
});
// Pointing is for a mouse: a finger's tap would leave the marks up after it.
$("monRail").addEventListener("pointerover", e => {
  const b = e.pointerType === "mouse" && e.target instanceof Element ? e.target.closest(".mon") : null;
  const key = b instanceof HTMLElement ? b.dataset.key || null : null;
  if (key !== hoverKey) { hoverKey = key; requestRender(); }
});
$("monRail").addEventListener("pointerleave", () => { if (hoverKey) { hoverKey = null; requestRender(); } });
$("monModal").addEventListener("click", e => {
  const t = e.target;
  if (!(t instanceof Element)) return;
  const pick = t.closest("[data-select]");
  if (pick instanceof HTMLElement) { ui.selected = pick.dataset.select || null; closeMonster(); }
  else if (t.closest("[data-close]") || t.id === "monModal") closeMonster();
});
for (const id of ["monRail", "monModal"]) $(id).addEventListener("error", pictureFailed, true);     // error does not bubble

export { closeMonster, monsterOpen, pointedIds, renderMonsters, setAttacker };
