// board/monsters.js: the monster cards (issue #175): who is on the board and what they can do, at a glance. In 3D
// they are a rail down the right side, facing the heroes' rail; in 2D small cards under the heroes in the sidebar
// (the same elements: board.css "Monster cards" places them). A click opens the larger card.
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
import { $, esc, FX_LABEL, MON_META, requestRender, S, shownMonsters, ui } from "./core.js";
import { statHtml } from "./hud.js";
import { monsterArt } from "../phone/art.js";

const STATS = [["atk", "Attack", "attack"], ["def", "Defend", "defend"], ["body", "Body", "maxBody"], ["mind", "Mind", "mind"], ["move", "Move", "move"]];
// Where the face is in the portraits that do not have it near the top (the rest use board.css's 18%): the cards are
// wider than the pictures, so only a band of each shows.
const FACE_AT = { abomination: "100%", gargoyle: "100%", ulag: "72%", verag: "100%" };

let hoverKey = null;          // the card under the mouse
let openKey = null;           // the group whose larger card is open
let attacker = null;          // the monster whose attack or spell is playing (fx.js, setAttacker)

const typeName = m => (MON_META[m.t] || [m.t])[0];
const about = m => (MON_META[m.t] || [])[2] || [];            // what its kind means for the rules: [{label, note}]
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
function picture(m, letter = true) {
  const art = monsterArt(m), id = (art.src.match(/([^/]+)\.webp$/) || [])[1];
  return `<img alt="" src="${esc(art.src)}"${art.alt ? ` data-alt="${esc(art.alt)}"` : ""}${letter && FACE_AT[id] ? ` style="object-position:50% ${FACE_AT[id]}"` : ""} data-letter="${esc(art.letter)}" draggable="false">`;
}
// A portrait that is not there: the type's own (a named monster without one), else the first letter.
function pictureFailed(e) {
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.alt) { img.src = img.dataset.alt; delete img.dataset.alt; img.style.objectPosition = ""; return; }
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
    b.className = `mon${g.named ? " named" : ""}${g.list.some(m => m.id === ui.selected) ? " sel" : ""}${g.list.some(m => m.id === attacker) ? " striking" : ""}`;
    if (rail.children[i] !== b) rail.insertBefore(b, rail.children[i] || null);      // only a card out of place moves
  });
  fitRail(list.length);
  document.body.classList.toggle("has-mons", list.length > 0);
  if (openKey) drawDetail(list.find(g => g.key === openKey));
}
// The 3D rail's size for n cards: they share what is free between the view buttons and the log (a narrow window hides
// the log: board.css, 1100px), the portraits giving way; past what fits with a portrait worth seeing, two columns.
const CARD_REST = 72, MIN_PT = 40, MAX_PT = 100;            // px: a card without its portrait, with the gap under it
function fitRail(n) {
  const rail = $("monRail"), free = window.innerHeight - (window.innerWidth <= 1100 ? 150 : 286);
  const two = n > Math.max(1, Math.floor(free / (CARD_REST + MIN_PT)));
  const rows = Math.max(1, two ? Math.ceil(n / 2) : n);
  rail.classList.toggle("two", two);
  rail.style.setProperty("--mpt", `${Math.max(MIN_PT - 6, Math.min(MAX_PT, Math.floor(free / rows) - CARD_REST))}px`);
}
window.addEventListener("resize", () => fitRail(cards.size));

// The monster whose attack or spell is playing (null: none): its card glows red.
function setAttacker(id) {
  if (attacker === id) return;
  attacker = id;
  if (S) renderMonsters();
}

// ---------- The larger card ----------
const COUNT = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"];
const an = word => `${/^[aeiou]/i.test(word) ? "An" : "A"} ${word.toLowerCase()}`;
function effectsOf(m) {
  const out = (m.effects || []).map(e => (FX_LABEL[e.kind] || (() => e.kind))(e));
  if (m.skipRound != null && m.skipRound === S.round) out.push("Misses its next turn");
  return [...new Set(out)].join(", ");
}
let detailHtml = "";
function drawDetail(g) {
  if (!g) { closeMonster(); return; }                  // the last of them has gone
  const m = g.list[0], n = g.list.length, tags = about(m);
  const kind = [g.named ? an(typeName(m)) : n > 1 ? `${COUNT[n] || n} on the board` : "", ...tags.map(t => t.label)].filter(Boolean).join(" · ");
  const row = (x, i) => {
    const name = n > 1 ? `${g.name} ${i + 1}` : "Body left", fx = effectsOf(x);
    return `<div class="md-row"><span class="md-who">${esc(name)}${fx ? `<span class="md-fx"> · ${esc(fx)}</span>` : ""}</span>${hearts(x)}<b>${x.body} of ${x.maxBody}</b>${
      n > 1 ? `<button type="button" class="brass" data-select="${esc(x.id)}" aria-label="Select ${esc(name)} on the board">Select</button>` : ""}</div>`;
  };
  const html = `<div class="md-pt">${picture(m, false)}</div>
    <div class="md-main"><div class="md-head"><h2 id="monModalTitle">${esc(g.name)}</h2>${kind ? `<p>${esc(kind)}</p>` : ""}</div>
      <div class="md-stats">${STATS.map(([k, label, f]) => `<div>${statHtml(k, m[f], label)}<small>${label}</small></div>`).join("")}</div>
      ${tags.map(t => `<p class="md-note">${esc(t.note)}</p>`).join("")}
      <div class="md-rows">${g.list.map(row).join("")}</div>
      ${n > 1 ? "" : `<button type="button" class="brass md-one" data-select="${esc(m.id)}">Select on the board</button>`}</div>
    <button type="button" class="md-x" data-close aria-label="Close">&#x2715;</button>`;
  if (html !== detailHtml) { $("monModalBody").innerHTML = html; detailHtml = html; }
  $("monModal").hidden = false;
}
const monsterOpen = () => openKey !== null;
function closeMonster() { openKey = null; detailHtml = ""; $("monModal").hidden = true; requestRender(); }

$("monRail").addEventListener("click", e => {
  const b = e.target instanceof Element && e.target.closest(".mon");
  if (!(b instanceof HTMLElement)) return;
  openKey = b.dataset.key || null;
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
