// board/armory.js: The armory between quests: buying and equipping.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { $, esc, HERO_META, lastActError, S, send, theHero, ui } from "./core.js";
import { cardThumb, showCard } from "./cards.js";
import { itemThumb } from "./hero.js";

// ---------- The armory (M7) ----------
// Between quests (game/state phase "armory") heroes spend their gold. The campaign document holds what each
// hero owns; the server checks gold, who may use what and one armor piece per slot (hqgm/rules/campaign.py).
// armoryHero: the hero whose purse and kit are shown; null opens on the party's first hero (any party, issue #66).
let armoryCards = null, armoryOpen = false, armoryHero = null, armoryMsg = "";
// Shop filters (Dave, 29 Nov 2026). They stay set while switching heroes and between visits to the armory.
let armoryKind = "all", armoryBuyable = false;
const ARMORY_KINDS = [["all", "All"], ["attack", "Attack"], ["defend", "Defend"], ["potion", "Potions"], ["tool", "Tools"]];
// What a card is for. Weapons and Holy Water (used instead of an attack) are Attack; helmets, shields,
// bracers and body armor are Defend; potions and the antidote are Potions; kits and the rest are Tools.
function armoryKindOf(c) {
  if (c.slot === "weapon" || c.name === "Holy Water") return "attack";
  if (c.slot !== "misc") return "defend";
  if (/potion|antidote/i.test(c.name)) return "potion";
  return "tool";
}
function loadArmoryCards() {
  if (armoryCards) return Promise.resolve(armoryCards);
  return fetch("/api/armory").then(r => r.json()).then(c => (armoryCards = c));
}
async function openArmory(hero) {
  armoryOpen = true; if (hero) armoryHero = hero; if (!S.order.includes(armoryHero)) armoryHero = S.order[0]; armoryMsg = "";
  await loadArmoryCards(); renderArmory();
}
function closeArmory() { armoryOpen = false; $("armoryModal").hidden = true; }
// Carried things that can be put on or taken up: armory weapons and armor (a fallen friend's, picked up),
// and the artifact weapons and armor. Potions, tool kits and rings work while carried.
const ARTIFACT_GEAR = new Set(["Borin's Armor", "Spirit Blade", "Orc's Bane", "Wizard's Staff", "Phantom Blade", "Fortune's Longsword"]);
function canEquip(name) {
  const plain = String(name).replace(/’/g, "'");
  if (ARTIFACT_GEAR.has(plain)) return true;
  const c = (armoryCards || []).find(x => x.name === name);
  return !!c && c.slot !== "misc";
}
function renderArmory() {
  if (!armoryOpen || !armoryCards || !S) return;
  const ch = ((ui.campaignDoc || {}).heroes || {})[armoryHero] || { gold: S.heroes[armoryHero].gold || 0, weapons: [S.heroes[armoryHero].weapon].filter(Boolean), weapon: S.heroes[armoryHero].weapon, armor: [], items: [] };
  const h = S.heroes[armoryHero], hm = HERO_META[armoryHero];
  const tabs = S.order.map(id => `<button type="button" class="chip school${id === armoryHero ? " on" : ""}" data-ahero="${id}">${HERO_META[id].label} (${(((ui.campaignDoc||{}).heroes||{})[id]||{gold: S.heroes[id].gold||0}).gold}g)</button>`).join("");
  const ownedWeapons = (ch.weapons || []).map(w => itemThumb(w, `<div class="itemacts">${w === ch.weapon
      ? '<span class="fxchip">In hand</span>' : `<button type="button" class="mini" data-equip="${esc(w)}">Use</button>`}</div>`)).join("");
  const worn = (ch.armor || []).map(a => cardThumb(a, "armory", "", "Worn")).join("");
  const carried = (ch.items || []).map(it => itemThumb(it, canEquip(it)
      ? `<div class="itemacts"><button type="button" class="mini" data-equip="${esc(it)}">Equip</button></div>` : "")).join("");
  const owned = new Set([...(ch.weapons || []), ...(ch.armor || [])]);
  const forSale = armoryCards.map(c => {
    const notMine = (c.notFor || []).includes(armoryHero), poor = (c.cost || 0) > ch.gold, have = owned.has(c.name) && c.slot !== "misc";
    return { c, why: notMine ? `Not for ${theHero(armoryHero)}` : have ? "Owned" : poor ? "Not enough gold" : "" };
  });
  const shown = forSale.filter(({ c, why }) => (armoryKind === "all" || armoryKindOf(c) === armoryKind) && !(armoryBuyable && why));
  const shop = shown.map(({ c, why }) => {
    const stat = c.attack ? `${c.attack} attack` : c.defendBonus ? `+${c.defendBonus} defend` : "";
    return itemThumb(c.name, `<div class="cap">${esc(c.cost)}g${stat ? " · " + esc(stat) : ""}</div>
      <div class="itemacts"><button type="button" class="mini" data-buy="${esc(c.name)}" ${why ? "disabled" : ""} title="${esc(why)}">${why ? esc(why) : "Buy"}</button></div>`);
  }).join("");
  const filters = ARMORY_KINDS.map(([k, label]) => `<button type="button" class="chip school${k === armoryKind ? " on" : ""}" data-akind="${k}" aria-pressed="${k === armoryKind}">${label}</button>`).join("")
    + `<label class="abuy"><input type="checkbox" data-abuyable ${armoryBuyable ? "checked" : ""}> Only what ${esc(theHero(armoryHero))} can buy</label>`;
  $("armoryModalBody").innerHTML = `<div class="mhead"><div><h2>The Armory</h2>
      <div class="sub">Between quests. Gold is shared out as each hero earned it; a hero may own several weapons and fights with one.</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">
      <div class="chips" style="margin-bottom:12px">${tabs}</div>
      <form class="arename" data-rename><label>Name <input id="armoryName" maxlength="20" autocomplete="off"
        placeholder="${esc(hm.type)}" value="${esc(ch.name || "")}" aria-label="The ${esc(hm.type)}'s name (empty for none)"></label>
        <button type="submit" class="mini">Rename</button><small class="muted">Empty: known as the ${esc(hm.type)}.</small></form>
      <div class="tiles">${["Attack", "Defend", "Body", "Mind"].map((k, i) => `<div class="tile"><div class="k">${k}</div><div class="v">${[h.attack, h.defend, h.maxBody, h.maxMind][i]}</div></div>`).join("")}</div>
      ${armoryMsg ? `<div class="spellmsg" role="alert">${esc(armoryMsg)}</div>` : ""}
      <div><div class="sec">Weapons</div><div class="cardgrid">${ownedWeapons || '<span class="muted">No weapon: attacks with 1 die.</span>'}</div></div>
      ${worn ? `<div><div class="sec">Armor worn</div><div class="cardgrid">${worn}</div></div>` : ""}
      ${carried ? `<div><div class="sec">Carried</div><div class="cardgrid">${carried}</div></div>` : ""}
      <div><div class="sec">For sale (${ch.gold} gold)${shown.length < forSale.length ? ` · showing ${shown.length} of ${forSale.length}` : ""}</div>
        <div class="afilters">${filters}</div>
        <div class="cardgrid">${shop || '<span class="muted">Nothing here matches. Try another filter.</span>'}</div></div>
    </div>
    <div class="mfoot"><button type="button" data-act="close">Done</button></div>`;
  $("armoryModal").hidden = false;
}
$("armoryModalBody").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b || b.disabled) return;
  if (b.dataset.act === "close") { closeArmory(); return; }
  if (b.dataset.card !== undefined) { showCard(b.dataset.card, b.dataset.deck || null, {}); return; }
  if (b.dataset.ahero) { armoryHero = b.dataset.ahero; armoryMsg = ""; renderArmory(); return; }
  if (b.dataset.akind) { armoryKind = b.dataset.akind; renderArmory(); return; }
  if (b.dataset.buy || b.dataset.equip) {
    const ok = await send(b.dataset.buy ? "buy" : "equip", { hero: armoryHero, item: b.dataset.buy || b.dataset.equip });
    armoryMsg = ok ? "" : lastActError; renderArmory();
  }
});
// Rename (issue #98): the campaign keeps the name, and game/state shows it at once (actions.rename_hero).
$("armoryModalBody").addEventListener("submit", async e => {
  if (!e.target.matches("[data-rename]")) return;
  e.preventDefault();
  const ok = await send("rename_hero", { hero: armoryHero, name: $("armoryName").value });
  armoryMsg = ok ? "" : lastActError; renderArmory();
});
$("armoryModalBody").addEventListener("change", e => {
  if (e.target.matches("[data-abuyable]")) { armoryBuyable = e.target.checked; renderArmory(); }
});
$("armoryModal").addEventListener("click", e => { if (e.target.id === "armoryModal") closeArmory(); });

export { ARMORY_KINDS, armoryBuyable, armoryCards, armoryHero, armoryKind, armoryKindOf, armoryMsg, armoryOpen, ARTIFACT_GEAR, canEquip, closeArmory, loadArmoryCards, openArmory, renderArmory };
