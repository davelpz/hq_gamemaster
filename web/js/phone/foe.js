// phone/foe.js: a monster's card on the phone (issue #175, the last step): tap a monster on the map and its card slides
// up, with the same facts as the big screen's card (board/monsters.js): the five stats in words, the Body it has left,
// what is on it now (Asleep), and what its kind means for the rules (Undead).
//
// What it owns: the markup of that sheet and of the row of stats, which the Attack sheet (turn.js) shows too. What it
// does not: when the sheet is up (main.js), what can be attacked (S.options), or the numbers (game/state). Like the big
// card it leaves out what the players should find out by playing: Dread spells, immunities, the weapon that harms it.
import { esc, monsterFacts } from "../board/core.js";
import { statHtml } from "../board/stats.js";
import { hearts, monsterArt, portraitBox } from "./art.js";

const STATS = [["atk", "Attack", "attack"], ["def", "Defend", "defend"], ["body", "Body", "maxBody"], ["mind", "Mind", "mind"], ["move", "Move", "move"]];

const statRow = m => `<div class="fstats">${STATS.map(([k, label, f]) => `<div>${statHtml(k, m[f], label)}<small>${label}</small></div>`).join("")}</div>`;
const bodyLeft = m => `<span class="fbody">${hearts(m.body, m.maxBody, 20)}${m.body} of ${m.maxBody} Body left</span>`;

function monsterSheet(m) {
  const f = monsterFacts(m), art = monsterArt(m);
  const kind = [f.kind, ...f.about.map(a => a.label), ...f.effects].filter(Boolean).join(" · ");
  return `<div class="sheetbox foe" role="dialog" aria-label="${esc(art.name)}">
    <div class="grab"></div>
    <div class="ftop">${portraitBox(art, "fpic")}<div><h1>${esc(art.name)}</h1>${kind ? `<p>${esc(kind)}</p>` : ""}${bodyLeft(m)}</div></div>
    ${statRow(m)}
    ${f.about.map(a => `<p class="fnote">${esc(a.note)}</p>`).join("")}
    <button type="button" class="btn stone" data-act="sheetclose">Close</button>
  </div>`;
}

export { bodyLeft, monsterSheet, statRow };
