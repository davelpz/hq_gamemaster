// board/hero.js: The hero window (a drawer beside the hero rail, issue #206): stats, gear slots, items (use and
// give) and spell cards.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { $, esc, fxChips, HERO_META, heroOpt, lastActError, S, send, spellSchoolsOf, theHero, ui } from "./core.js";
import { cardFace, cardThumb, showCard } from "./cards.js";
import { startAim } from "./target.js";

let openHeroId = null;
// A hero's spell cards (name, school, target, text, used) come with the options: heroOpt(id).spells.
let openSchool = null;

let lastHeroHtml = "";
// The hero window is a drawer beside the hero rail (issue #206, option D of the mockups): pips and medallions for the
// stats, then three tabs. Gear puts the hero's portrait between six slots (helmet, weapon, bracers; armor, shield,
// worn artifacts), each filled from the card's `slot` (S.options: heroOpt(id).armor, items[i].worn), and shows the
// chosen card below with its buttons. Items holds what the hero carries, Spells the spell cards.
// openTab is the tab shown; gearSel the gear chosen ("w0" a weapon, "a1" an armor piece, "i3" a worn item, by its
// place in S.items). Both reset when another hero's window opens.
let openTab = "gear", gearSel = null;
const SLOT_ICON = {          // the faint outline an empty slot shows
  helmet: '<path d="M5 11a7 7 0 0 1 14 0v5H5z"/><path d="M9 16v4M15 16v4"/>',
  weapon: '<path d="M14.5 3.5h6v6L10 20l-3.5-3.5z"/><path d="m5 13 6 6M3 21l3-3"/>',
  bracers: '<path d="M6 6h12v12H6z"/><path d="M6 10h12M6 14h12"/>',
  armor: '<path d="M6 4h12l2 5-3 2v9H7v-9L4 9z"/>',
  shield: '<path d="M12 3 5 6v5c0 5 3 8.5 7 10 4-1.5 7-5 7-10V6z"/>',
  worn: '<circle cx="12" cy="14" r="6"/><path d="M9 5h6l-3 3z"/>',
};
const SLOT_LABEL = { helmet: "Helmet", weapon: "Weapon", bracers: "Bracers", armor: "Armor", shield: "Shield", worn: "Rings · cloak" };
const SLOT_SIDES = [["helmet", "weapon", "bracers"], ["armor", "shield", "worn"]];

// Everything the hero has on, by slot: { slot: [{ key, name, deck, cap, cell }] }, the first of each the one shown
// big. ``cell`` is the card's markup with its buttons for the space under the slots.
function gearBySlot(id, h, items) {
  const by = { helmet: [], weapon: [], bracers: [], armor: [], shield: [], worn: [] };
  // Every weapon the hero owns (they pick one per attack); the one in hand first. Only that one copy moves: a hero may
  // carry two of the same weapon (Quest 3's staff found by a Wizard who already has one), and both are shown.
  const owned = (h.weapons || [h.weapon]).filter(Boolean);
  const held = h.weapon ? owned.indexOf(h.weapon) : -1;
  const weapons = held >= 0 ? [owned[held], ...owned.filter((_, i) => i !== held)] : owned;
  weapons.forEach((w, i) => {
    const cap = held >= 0 && i === 0 ? "Weapon, in hand" : "Weapon, carried";
    by.weapon.push({ key: `w${i}`, name: w, deck: "armory", cap, cell: cardThumb(w, "armory", "", cap, weaponGive(id, w, i)) });
  });
  (heroOpt(id).armor || []).forEach((a, i) => {
    const cap = a.counts ? SLOT_LABEL[a.slot] : `${SLOT_LABEL[a.slot]}, not with this weapon`;
    by[a.slot in by ? a.slot : "armor"].push({ key: `a${i}`, name: a.name, deck: "armory", cap, cell: cardThumb(a.name, "armory", "", cap) });
  });
  // Rings, cloaks and talismans the hero wears (heroOpt(id).items[i].worn), still givable.
  itemCells(id, items, true).forEach(c => by.worn.push({ key: `i${c.i}`, name: c.name, deck: null, cap: "Worn", cell: c.html }));
  return by;
}
function slotHtml(slot, list, sel) {
  const icon = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true">${SLOT_ICON[slot]}</svg>`;
  const main = list[0];
  const big = main
    ? `<button type="button" class="gslot full${sel === main.key ? " sel" : ""}" data-sel="${main.key}" data-slot="${slot}" aria-label="${SLOT_LABEL[slot]}: ${esc(main.name)}" aria-pressed="${sel === main.key}">${cardFace(main.name, main.deck, "")}</button>`
    : `<span class="gslot" data-slot="${slot}" role="img" aria-label="${SLOT_LABEL[slot]}: empty">${icon}</span>`;
  // A second weapon, or a second ring: small slots in a row under the big one.
  const more = list.slice(1).map(e => `<button type="button" class="gmini${sel === e.key ? " sel" : ""}" data-sel="${e.key}" aria-label="${esc(e.name)}" aria-pressed="${sel === e.key}">${cardFace(e.name, e.deck, "")}</button>`).join("");
  return `<div class="gcell">${big}<span class="glbl">${SLOT_LABEL[slot]}</span>${more ? `<div class="gmore">${more}</div>` : ""}</div>`;
}

function openHero(id) {
  const h = S.heroes[id], hm = HERO_META[id]; if (!h) return;
  if (openHeroId !== id) { openSchool = null; openTab = "gear"; gearSel = null; }
  openHeroId = id;
  const items = (S.items||{})[id] || [], usedItems = (S.itemsUsed||{})[id] || [];
  const schools = spellSchoolsOf(id);
  const book = heroOpt(id).spells;
  const left = sc => book.filter(c => c.school === sc && !c.used).length;
  const totalLeft = schools.reduce((a, sc) => a + left(sc), 0);
  if (schools.length && !schools.includes(openSchool)) openSchool = schools.find(sc => left(sc) > 0) || schools[0];
  if (openTab === "spells" && !schools.length) openTab = "gear";
  const pieces = a => (a || "").split(",").map(s => s.trim()).filter(Boolean);
  // Quest 6: the hero's own kit is locked away (h.taken) until they collect it; shown stamped, not usable.
  const kit = h.taken || null;
  const takenCards = kit ? [...(kit.weapons || []).map(w => cardThumb(w, "armory", "Taken", "Weapon")),
    ...pieces(kit.armor).map(a => cardThumb(a, "armory", "Taken", "Armor")),
    ...(kit.items || []).map(it => cardThumb(it, null, "Taken"))] : [];
  const by = gearBySlot(id, h, items);
  const all = Object.values(by).flat();
  if (!all.some(e => e.key === gearSel)) gearSel = (by.weapon[0] || all[0] || {}).key || null;
  const chosen = all.find(e => e.key === gearSel);
  const bag = itemCells(id, items, false).map(c => c.html).concat(usedItems.map(it => cardThumb(it, null, "Used")));
  const carried = items.length - (heroOpt(id).items || []).filter(o => o.worn).length;
  const pip = (cls, n, max) => Array.from({ length: Math.max(n, max) }, (_, i) => `<i class="${cls}${i >= n ? " lost" : ""}"></i>`).join("");
  const atk = h.attack + (h.bonusAttack || 0);
  // The large photo of the 3D model when there is one, else the saved portrait (320 by 384, the 2D view's), never
  // the rail's small one, which looks blurred at this size.
  const pt = ui.bigPortraits[id] || `portraits/${id}.webp`;
  const tab = (k, label, on) => `<button type="button" class="htab${openTab === k ? " on" : ""}" data-tab="${k}" role="tab" aria-selected="${openTab === k}"${on ? "" : " disabled"}>${label}</button>`;
  let pane;
  if (openTab === "items") {
    pane = bag.length ? `<div class="cardgrid">${bag.join("")}</div>` : `<div class="muted">No items yet. Treasure and potions show up here.</div>`;
  } else if (openTab === "spells") {
    pane = `${kit ? `<div class="muted">None can be cast until ${esc(theHero(id))} collects their equipment.</div>` : ""}
      ${schools.length > 1 ? `<div class="chips">${schools.map(sc => `<button type="button" class="chip school${openSchool === sc ? " on" : ""}" data-school="${sc}" aria-pressed="${openSchool === sc}">${sc} (${left(sc)})</button>`).join("")}</div>` : ""}
      <div class="cardgrid">${book.filter(c => c.school === openSchool).map(c => cardThumb(c.name, "spells", c.used ? "Cast" : "")).join("")}</div>`;
  } else {
    pane = `<div class="doll">
        <div class="gside">${SLOT_SIDES[0].map(sl => slotHtml(sl, by[sl], gearSel)).join("")}</div>
        <div class="dpt" style="--hc:${hm.color}"><img alt="${esc(hm.label)}" src="${pt}"></div>
        <div class="gside">${SLOT_SIDES[1].map(sl => slotHtml(sl, by[sl], gearSel)).join("")}</div>
      </div>
      ${chosen ? `<div class="gdetail">${chosen.cell}<div class="gtext"><span class="glbl">${esc(chosen.cap)}</span><b>${esc(chosen.name)}</b></div></div>`
        : `<div class="muted">Bare hands: 1 die. Nothing worn.</div>`}
      ${kit ? `<div><div class="sec">Taken from them</div><div class="muted">No weapons, armor, items or spells until ${esc(theHero(id))} collects this equipment.</div>${takenCards.length ? `<div class="cardgrid">${takenCards.join("")}</div>` : ""}</div>` : ""}`;
  }
  const html = `
    <div class="mhead"><div><h2 id="heroModalTitle">${esc(hm.label)}${h.name ? ` <small class="htype">${esc(hm.type)}</small>` : ""}${h.alive ? "" : h.escaped ? " (escaped)" : " (fallen)"}</h2>
      <div class="sub">${(h.titles || []).length ? `<b class="htitle">${esc(h.titles.join(", "))}</b> · ` : ""}${hm.role || ""} · Movement 2d6</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">
      <div class="hstats">
        <div class="hvit"><div><span class="k bk">Body</span><span class="bodyrow" title="Body ${h.body}/${h.maxBody}">${pip("pip", h.body, h.maxBody)}</span><b>${h.body}/${h.maxBody}</b></div>
          <div><span class="k mk">Mind</span><span class="mindrow" title="Mind ${h.mind}/${h.maxMind}">${pip("mp", h.mind, h.maxMind)}</span><b>${h.mind}/${h.maxMind}</b></div></div>
        <div class="med"><span class="mv${h.bonusAttack ? " up" : ""}">${atk}</span><span class="k">Attack</span></div>
        <div class="med"><span class="mv">${h.defend}</span><span class="k">Defend</span></div>
        <div class="med gold"><span class="mv">${h.gold || 0}</span><span class="k">Gold</span></div>
      </div>
      ${fxChips(h)}
      <div class="htabs" role="tablist">${tab("gear", "Gear", true)}${tab("items", `Items · ${carried}`, true)}${schools.length ? tab("spells", `Spells · ${totalLeft}`, true) : ""}</div>
      <div class="hpane" role="tabpanel">${pane}</div>
      ${itemMsg ? `<div class="spellmsg" role="alert">${esc(itemMsg)}</div>` : ""}
    </div>
    <div class="mfoot"><span class="fixlbl">Table fix</span><button type="button" class="minus" data-act="body-" ${h.body <= 0 ? "disabled" : ""}>&minus;1 Body</button><button type="button" class="plus" data-act="body+" ${h.body >= h.maxBody ? "disabled" : ""}>+1 Body</button></div>`;
  if (html !== lastHeroHtml || $("heroModal").hidden) { $("heroModalBody").innerHTML = html; lastHeroHtml = html; }
  $("heroModal").hidden = false;
  aimDrawer(id);
}
// In 3D the drawer's pointer aims at the clicked hero's card on the rail (view.js marks that card "peek" while the
// drawer is open, so it glows).
function aimDrawer(id) {
  const card = document.querySelector(`#heroes [data-hero="${id}"]`), body = $("heroModalBody");
  document.querySelectorAll("#heroes .peek").forEach(b => { if (b !== card) b.classList.remove("peek"); });
  if (!card) return;
  card.classList.add("peek");
  const r = card.getBoundingClientRect(), top = body.getBoundingClientRect().top;
  body.style.setProperty("--aim", `${Math.max(24, Math.round(r.top + r.height / 2 - top))}px`);
}
$("heroModalBody").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b || b.disabled || !openHeroId) return;
  const id = openHeroId;
  if (b.dataset.card !== undefined) { showCard(b.dataset.card, b.dataset.deck || null, { stamp: b.dataset.stamp || "" }); return; }
  if (b.dataset.school) { openSchool = b.dataset.school; openHero(id); return; }
  if (b.dataset.tab) { openTab = b.dataset.tab; itemPick = null; openHero(id); return; }
  if (b.dataset.sel) { gearSel = b.dataset.sel; itemPick = null; openHero(id); return; }
  if (b.dataset.use !== undefined || b.dataset.wear !== undefined || b.dataset.give !== undefined
      || b.dataset.givew !== undefined || b.dataset.pick !== undefined) { itemClick(id, b); return; }
  const act = b.dataset.act;
  if (act === "close") closeHero();
  else if (act === "body-") adjustBody(id, -1);
  else if (act === "body+") adjustBody(id, 1);
});
function adjustBody(id, d) { return send("adjust_body", { hero: id, delta: d }); }   // a hand fix, any time
function closeHero() {
  openHeroId = null; openSchool = null; itemPick = null; itemMsg = ""; lastHeroHtml = ""; $("heroModal").hidden = true;
  document.querySelectorAll("#heroes .peek").forEach(b => b.classList.remove("peek"));
}



// ---------- Items in the hero popup (M6) ----------
// Potions and usable artifacts get a Use button (any time; Holy Water and Heroic Brew on the hero's own turn),
// and on the holder's turn a Give button. Items that need a target ask for it inline.
// heroOpt(id).items[i] = {name, use, target}: whether the card can be used, and what it asks for first.
// itemPick = {hero, idx, mode: "use" | "give"} for an item, or {hero, widx, weapon, mode: "give"} for a weapon.
let itemPick = null, itemMsg = "";
// A weapon's Give button, on the holder's own turn, like an item's (give_item takes weapons too since Dave's
// 12 Dec 2026 request: the Barbarian found the Wizard's Staff and could not pass it on). ``i`` is its place in
// the popup's weapon list, so only that card opens the picker when a hero carries two of the same weapon.
function weaponGive(id, w, i) {
  const mine = S.phase === "heroes" && S.active === id && !(S.pending || []).length;
  const others = S.order.filter(o => o !== id && S.heroes[o].alive);
  if (!mine || !others.length) return "";
  let out = `<div class="itemacts"><button type="button" class="mini" data-givew="${i}" data-weapon="${esc(w)}">Give</button></div>`;
  if (itemPick && itemPick.hero === id && itemPick.widx === i)
    out += `<div class="itempick">${others.map(o => `<button type="button" class="tgt" data-pick="${esc(o)}">${esc(HERO_META[o].label)}</button>`).join("")}</div>`;
  return out;
}
function itemThumb(name, extra, cap) {
  return `<div class="cardcell"><button type="button" class="card" data-card="${esc(name)}" data-deck="" data-stamp="" aria-label="${esc(name)}: show full size">${cardFace(name, null, "")}</button>${cap ? `<div class="cap">${esc(cap)}</div>` : ""}${extra || ""}</div>`;
}
// The cells for the hero's items that are worn (worn = true, shown in the gear slots) or carried (false), as
// { i, name, html }. Each keeps its index in S.items, which Use, Give and the target picker go by.
function itemCells(id, items, worn) {
  const mine = S.phase === "heroes" && S.active === id && !(S.pending || []).length;
  const others = S.order.filter(o => o !== id && S.heroes[o].alive), io = heroOpt(id).items;
  return items.map((it, i) => {
    const acts = [], opt = io[i] || {};
    if (!!opt.worn !== worn) return null;
    if (opt.use) acts.push(`<button type="button" class="mini" data-use="${i}">Use</button>`);
    // Armor found or handed over is put on mid-quest, on the hero's own turn (S.options: hqgm.rules.equipment).
    if (mine && opt.wear) acts.push(`<button type="button" class="mini" data-wear="${i}">Put on</button>`);
    if (mine && others.length) acts.push(`<button type="button" class="mini" data-give="${i}">Give</button>`);
    let pick = "";
    if (itemPick && itemPick.hero === id && itemPick.idx === i) {
      let opts = [];
      if (itemPick.mode === "give") opts = others.map(o => [o, HERO_META[o].label]);
      else if (opt.target === "fallen") opts = S.order.filter(o => !S.heroes[o].alive && !S.heroes[o].escaped).map(o => [o, HERO_META[o].label]);
      pick = `<div class="itempick">${opts.map(([v, l]) => `<button type="button" class="tgt" data-pick="${esc(v)}">${esc(l)}</button>`).join("") || '<span class="muted">No one to choose.</span>'}</div>`;
    }
    return { i, name: it, html: itemThumb(it, (acts.length ? `<div class="itemacts">${acts.join("")}</div>` : "") + pick, worn ? "Worn" : "") };
  }).filter(Boolean);
}
async function itemClick(id, b) {
  const items = (S.items || {})[id] || [];
  if (b.dataset.use !== undefined) {
    const i = +b.dataset.use, it = items[i];
    const target = (heroOpt(id).items[i] || {}).target;
    if (target === "monster") {             // chosen on the board (target.js), so the popup makes way
      itemPick = null;
      itemMsg = startAim(id, "item", it);
      if (itemMsg) openHero(id); else closeHero();
      return;
    }
    if (target) { itemPick = { hero: id, idx: i, mode: "use" }; itemMsg = ""; openHero(id); return; }
    itemMsg = (await send("use_item", { hero: id, item: it })) ? "" : lastActError;
  } else if (b.dataset.wear !== undefined) {
    itemMsg = (await send("wear_armor", { hero: id, item: items[+b.dataset.wear] })) ? "" : lastActError;
  } else if (b.dataset.give !== undefined) {
    itemPick = { hero: id, idx: +b.dataset.give, mode: "give" }; itemMsg = ""; openHero(id); return;
  } else if (b.dataset.givew !== undefined) {
    itemPick = { hero: id, widx: +b.dataset.givew, weapon: b.dataset.weapon, mode: "give" }; itemMsg = ""; openHero(id); return;
  } else if (b.dataset.pick !== undefined && itemPick) {
    const it = itemPick.weapon || items[itemPick.idx], ok = itemPick.mode === "give"
      ? await send("give_item", { hero: id, item: it, to: b.dataset.pick })
      : await send("use_item", { hero: id, item: it, target: b.dataset.pick });
    itemMsg = ok ? "" : lastActError;
  }
  itemPick = null;
  if (openHeroId) openHero(openHeroId);
}

$("heroModal").addEventListener("click", e => { if (e.target.id === "heroModal") closeHero(); });

export { adjustBody, closeHero, itemCells, itemClick, itemMsg, itemPick, itemThumb, lastHeroHtml, openHero, openHeroId, openSchool };
