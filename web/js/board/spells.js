// board/spells.js: The spell picker: the caster's spell cards. A click on one closes it and lights up its targets on the
// board (target.js, issue #180); with nobody to cast it on, the picker stays and says so.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { $, esc, HERO_META, heroOpt, S, spellSchoolsOf, theHero } from "./core.js";
import { cardFace } from "./cards.js";
import { startAim } from "./target.js";

let spellPick = null;   // {caster, spell, msg}
function openSpells() { if (!S || !S.active) return; spellPick = { caster: S.active, spell: null, msg: "" }; renderSpells(); }
function closeSpells() { spellPick = null; $("spellModal").hidden = true; }
function renderSpells() {
  if (!spellPick) return;
  const id = spellPick.caster, hm = HERO_META[id], book = heroOpt(id).spells;
  const cardsHtml = spellSchoolsOf(id).map(sc => `<div class="sec">${sc}</div><div class="cardgrid">${book.filter(c => c.school === sc).map(c => {
    const n = c.name, spent = c.used;
    return `<div class="cardcell"><button type="button" class="card${spent ? " spent" : ""}${spellPick.spell === n ? " picked" : ""}" data-spell="${esc(n)}" ${spent ? "disabled" : ""} aria-label="${esc(n)}${spent ? " (cast)" : ""}">${cardFace(n, "spells", spent ? "Cast" : "")}</button><div class="cap">${esc(n)}</div></div>`;
  }).join("")}</div>`).join("");
  $("spellModalBody").innerHTML = `<div class="mhead"><div><h2><span style="width:16px;height:16px;border-radius:50%;background:${hm.color};flex:none"></span>${esc(theHero(id, true))} casts a spell</h2>
      <div class="sub">Pick a spell, then click its target on the board. The caster must be able to see it.</div></div>
      <button type="button" class="x" data-act="close" aria-label="Close">&#x2715;</button></div>
    <div class="mbody">${spellPick.msg ? `<div class="spellmsg" role="alert">${esc(spellPick.msg)}</div>` : ""}${cardsHtml}</div>
    <div class="mfoot"><button type="button" data-act="close">Cancel</button></div>`;
  $("spellModal").hidden = false;
}
$("spellModalBody").addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b || b.disabled || !spellPick) return;
  if (b.dataset.act === "close") { closeSpells(); return; }
  if (!b.dataset.spell) return;
  spellPick.spell = b.dataset.spell;
  spellPick.msg = startAim(spellPick.caster, "spell", b.dataset.spell);
  if (spellPick.msg) renderSpells(); else closeSpells();
});
$("spellModal").addEventListener("click", e => { if (e.target.id === "spellModal") closeSpells(); });

export { closeSpells, openSpells, renderSpells, spellPick };
