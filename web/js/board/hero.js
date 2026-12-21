// board/hero.js: The hero popup: stats, equipment, items (use and give) and spell cards.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { $, esc, fxChips, HERO_META, heroOpt, lastActError, S, send, spellSchoolsOf, theHero } from "./core.js";
import { cardFace, cardThumb, showCard } from "./cards.js";
import { startAim } from "./target.js";

let openHeroId = null;
// A hero's spell cards (name, school, target, text, used) come with the options: heroOpt(id).spells.
let openSchool = null;

let lastHeroHtml = "";
function openHero(id) {
  const h = S.heroes[id], hm = HERO_META[id]; if (!h) return;
  if (openHeroId !== id) openSchool = null;
  openHeroId = id;
  const items = (S.items||{})[id] || [], usedItems = (S.itemsUsed||{})[id] || [];
  const schools = spellSchoolsOf(id);
  const book = heroOpt(id).spells;
  const left = sc => book.filter(c => c.school === sc && !c.used).length;
  const totalLeft = schools.reduce((a, sc) => a + left(sc), 0);
  if (schools.length && !schools.includes(openSchool)) openSchool = schools.find(sc => left(sc) > 0) || schools[0];
  const tile = (k, v, color) => `<div class="tile"><div class="k" style="${color ? `color:${color}` : ""}">${k}</div><div class="v">${v}</div></div>`;
  // Every weapon the hero owns (they pick one per attack); the one in use first.
  const owned = (h.weapons || [h.weapon]).filter(Boolean);
  // The weapon in hand goes first. Only that one copy moves: a hero may carry two of the same weapon
  // (Quest 3's staff found by a Wizard who already has one), and both are shown.
  const held = h.weapon ? owned.indexOf(h.weapon) : -1;
  const weapons = held >= 0 ? [owned[held], ...owned.filter((_, i) => i !== held)] : owned;
  const equip = weapons.length
    ? weapons.map((w, i) => cardThumb(w, "armory", "", held >= 0 && i === 0 && weapons.length > 1 ? "Weapon (in use)" : "Weapon",
        weaponGive(id, w, i)))
    : [cardThumb("None", "armory", "", "Weapon")];
  // h.armor is the worn pieces as one display string ("Helmet, Shield"); one card each (no card name has a comma).
  const pieces = a => (a || "").split(",").map(s => s.trim()).filter(Boolean);
  pieces(h.armor).forEach(a => equip.push(cardThumb(a, "armory", "", "Armor")));
  // Quest 6: the hero's own kit is locked away (h.taken) until they collect it; shown stamped, not usable.
  const kit = h.taken || null;
  const takenCards = kit ? [...(kit.weapons || []).map(w => cardThumb(w, "armory", "Taken", "Weapon")),
    ...pieces(kit.armor).map(a => cardThumb(a, "armory", "Taken", "Armor")),
    ...(kit.items || []).map(it => cardThumb(it, null, "Taken"))] : [];
  // Rings, cloaks and talismans the hero wears (heroOpt(id).items[i].worn) show with the equipment, still givable.
  equip.push(...itemCells(id, items, true));
  const bag = itemCells(id, items, false).concat(usedItems.map(it => cardThumb(it, null, "Used")));
  const carried = items.length - (heroOpt(id).items || []).filter(o => o.worn).length;
  const html = `
    <div class="mhead"><div><h2 id="heroModalTitle"><span style="width:16px;height:16px;border-radius:50%;background:${hm.color};flex:none"></span>${esc(hm.label)}${h.name ? ` <small class="htype">${esc(hm.type)}</small>` : ""}${h.alive ? "" : h.escaped ? " (escaped)" : " (fallen)"}</h2>
      <div class="sub">${(h.titles || []).length ? `<b class="htitle">${esc(h.titles.join(", "))}</b> · ` : ""}${hm.role || ""} · Movement 2d6</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">
      <div class="tiles">${tile("Body", `${h.body} / ${h.maxBody}`, "#7fc47a")}${tile("Mind", `${h.mind} / ${h.maxMind}`, "#86a3e0")}${tile("Attack", h.bonusAttack ? `${h.attack}+${h.bonusAttack}` : h.attack)}${tile("Defend", h.defend)}</div>
      ${fxChips(h)}
      <div class="gold-row"><div style="display:flex;align-items:center;gap:10px"><span class="coin">G</span><div><div class="lab">Gold Coins</div><div class="amt">${h.gold || 0}g</div></div></div>
        <div class="adj"><button type="button" class="minus" data-act="body-" ${h.body <= 0 ? "disabled" : ""}>&minus;1 Body</button><button type="button" class="plus" data-act="body+" ${h.body >= h.maxBody ? "disabled" : ""}>+1 Body</button></div></div>
      <div><div class="sec">Equipment</div><div class="cardgrid">${equip.join("")}</div></div>
      ${kit ? `<div><div class="sec">Taken from them</div><div class="muted">No weapons, armor, items or spells until ${esc(theHero(id))} collects this equipment.</div>${takenCards.length ? `<div class="cardgrid">${takenCards.join("")}</div>` : ""}</div>` : ""}
      <div><div class="sec">Items (${carried})</div>${bag.length ? `<div class="cardgrid">${bag.join("")}</div>` : `<div class="muted">No items yet. Treasure and potions show up here.</div>`}
        ${itemMsg ? `<div class="spellmsg" role="alert">${esc(itemMsg)}</div>` : ""}</div>
      ${schools.length ? `<div><div class="sec">Spells (${totalLeft} left${kit ? ", none can be cast yet" : ""})</div>
        ${schools.length > 1 ? `<div class="chips" style="margin-bottom:12px">${schools.map(sc => `<button type="button" class="chip school${openSchool === sc ? " on" : ""}" data-school="${sc}" aria-pressed="${openSchool === sc}">${sc} (${left(sc)})</button>`).join("")}</div>` : ""}
        <div class="cardgrid">${book.filter(c => c.school === openSchool).map(c => cardThumb(c.name, "spells", c.used ? "Cast" : "")).join("")}</div></div>` : ""}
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
  if (b.dataset.use !== undefined || b.dataset.wear !== undefined || b.dataset.give !== undefined
      || b.dataset.givew !== undefined || b.dataset.pick !== undefined) { itemClick(id, b); return; }
  const act = b.dataset.act;
  if (act === "close") closeHero();
  else if (act === "body-") adjustBody(id, -1);
  else if (act === "body+") adjustBody(id, 1);
});
function adjustBody(id, d) { return send("adjust_body", { hero: id, delta: d }); }   // a hand fix, any time
function closeHero() { openHeroId = null; openSchool = null; itemPick = null; itemMsg = ""; lastHeroHtml = ""; $("heroModal").hidden = true; }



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
// The cells for the hero's items that are worn (worn = true, shown with the equipment) or carried (false).
// Each keeps its index in S.items, which Use, Give and the target picker go by.
function itemCells(id, items, worn) {
  const mine = S.phase === "heroes" && S.active === id && !(S.pending || []).length;
  const others = S.order.filter(o => o !== id && S.heroes[o].alive), io = heroOpt(id).items;
  return items.map((it, i) => {
    const acts = [], opt = io[i] || {};
    if (!!opt.worn !== worn) return "";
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
    return itemThumb(it, (acts.length ? `<div class="itemacts">${acts.join("")}</div>` : "") + pick, worn ? "Worn" : "");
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
