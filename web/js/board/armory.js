// board/armory.js: The armory between quests: buying and equipping.
// Split out of the single board.js (issue #8); the modules share state through core.js.
// It is a panel of the title screen (Dave, 11 Dec 2026: everything between quests lives on the title screen, the
// board is for playing a quest): board/title.js shows the panel and calls openArmory; leaving it calls closeArmory.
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
function closeArmory() { armoryOpen = false; }        // the title screen hides the panel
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
  // The party as cards (Dave, 11 Dec 2026: the names were small chips): portrait, name, class and gold. The portraits
  // are the 3D models' pictures (ui.portraits, board/view3d.js); without them, the hero's letter on its colour.
  const goldOf = id => (((ui.campaignDoc || {}).heroes || {})[id] || { gold: S.heroes[id].gold || 0 }).gold || 0;
  const pic = (id, big = false) => {
    const m = HERO_META[id];
    const inner = ui.portraits[id] ? `<img alt="" src="${ui.portraits[id]}">` : `<span class="init">${esc(m.init)}</span>`;
    return `<span class="ar-pt${big ? " big" : ""}" style="--c:${esc(m.color)}">${inner}</span>`;
  };
  const tabs = S.order.map(id => `<button type="button" class="ar-hero${id === armoryHero ? " on" : ""}" data-ahero="${id}"
      aria-pressed="${id === armoryHero}">${pic(id)}<span class="ar-who"><b>${esc(HERO_META[id].label)}</b>
      ${HERO_META[id].label !== HERO_META[id].type ? `<small>${esc(HERO_META[id].type)}</small>` : ""}</span><span class="ar-gold">${goldOf(id)}g</span></button>`).join("");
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
  // The panel's plaque says "The Armory" (index.html, issue #210); this is the line under it.
  $("armoryBody").innerHTML = `<p class="ar-lead">Between quests. Gold is shared out as each hero earned it; a hero may own several weapons and fights with one.</p>
    <div class="mbody">
      <div class="ar-party">${tabs}</div>
      <div class="ar-head">${pic(armoryHero, true)}
        <div class="ar-title"><div class="ar-name">${esc(hm.label)}</div>
          <div class="ar-sub">${hm.label !== hm.type ? esc(hm.type) + " · " : ""}<span class="ar-gold">${goldOf(armoryHero)} gold to spend</span></div>
          <form class="arename" data-rename><input id="armoryName" maxlength="20" autocomplete="off"
            placeholder="${esc(hm.type)}" value="${esc(ch.name || "")}" aria-label="The ${esc(hm.type)}'s name (empty for none)">
            <button type="submit" class="mini">Rename</button><small class="muted">Empty: known as the ${esc(hm.type)}.</small></form></div></div>
      <div class="tiles">${["Attack", "Defend", "Body", "Mind"].map((k, i) => `<div class="tile"><div class="k">${k}</div><div class="v">${[h.attack, h.defend, h.maxBody, h.maxMind][i]}</div></div>`).join("")}</div>
      ${armoryMsg ? `<div class="spellmsg" role="alert">${esc(armoryMsg)}</div>` : ""}
      <div><div class="sec">Weapons</div><div class="cardgrid">${ownedWeapons || '<span class="muted">No weapon: attacks with 1 die.</span>'}</div></div>
      ${worn ? `<div><div class="sec">Armor worn</div><div class="cardgrid">${worn}</div></div>` : ""}
      ${carried ? `<div><div class="sec">Carried</div><div class="cardgrid">${carried}</div></div>` : ""}
      <div><div class="sec">For sale (${ch.gold} gold)${shown.length < forSale.length ? ` · showing ${shown.length} of ${forSale.length}` : ""}</div>
        <div class="afilters">${filters}</div>
        <div class="cardgrid">${shop || '<span class="muted">Nothing here matches. Try another filter.</span>'}</div></div>
    </div>`;
}
$("armoryBody").addEventListener("click", async e => {
  const b = e.target.closest("button"); if (!b || b.disabled) return;
  if (b.dataset.card !== undefined) { showCard(b.dataset.card, b.dataset.deck || null, {}); return; }
  if (b.dataset.ahero) { armoryHero = b.dataset.ahero; armoryMsg = ""; renderArmory(); return; }
  if (b.dataset.akind) { armoryKind = b.dataset.akind; renderArmory(); return; }
  if (b.dataset.buy || b.dataset.equip) {
    const ok = await send(b.dataset.buy ? "buy" : "equip", { hero: armoryHero, item: b.dataset.buy || b.dataset.equip });
    armoryMsg = ok ? "" : lastActError; renderArmory();
  }
});
// Rename (issue #98): the campaign keeps the name, and game/state shows it at once (actions.rename_hero).
$("armoryBody").addEventListener("submit", async e => {
  if (!e.target.matches("[data-rename]")) return;
  e.preventDefault();
  const ok = await send("rename_hero", { hero: armoryHero, name: $("armoryName").value });
  armoryMsg = ok ? "" : lastActError; renderArmory();
});
$("armoryBody").addEventListener("change", e => {
  if (e.target.matches("[data-abuyable]")) { armoryBuyable = e.target.checked; renderArmory(); }
});

export { ARMORY_KINDS, armoryBuyable, armoryCards, armoryHero, armoryKind, armoryKindOf, armoryMsg, armoryOpen, ARTIFACT_GEAR, canEquip, closeArmory, loadArmoryCards, openArmory, renderArmory };
