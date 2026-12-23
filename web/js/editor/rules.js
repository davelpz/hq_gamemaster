// editor/rules.js: a custom quest's text and quest-wide rules in the quest editor (issue #183, phase 4): the form beside
// the map when nothing is selected, and the changes it makes.
//
// What it owns: the form (name, goal, parchment, wandering monster, how the quest is won, rewards, gold per monster,
// escape, loose ceiling, equipment taken, quest items) and turning each input into a change of the quest file
// (setRule). The file's shapes are DESIGN.md 4.2's, read by hqgm/rules/ending.py (win), campaign.py (reward, bounty),
// equipment.py and events.py: ``win`` and ``reward`` are one object or a list, so the form keeps a list and writes one
// object when there is one. A field nobody touched is left exactly as it was (a Quest Book quest copied keeps its
// file). What it does not own: the history (edit.js: main.js wraps every setRule in a change), the notes and the step
// lists, a quest item's "when used" included (notes.js), or the checks (the server's checker on every save).
import { stepsHtml } from "./notes.js";

const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
const TITLE = s => String(s).replace(/_/g, " ").replace(/\b\w/g, ch => ch.toUpperCase());

const list = v => (v === undefined || v === null ? [] : Array.isArray(v) ? v : [v]);
// Write a list back the way the file holds it: nothing, one object, or a list.
function store(q, key, items, empty) {
  if (!items.length) { if (empty === undefined) delete q[key]; else q[key] = empty; return; }
  q[key] = items.length === 1 ? items[0] : items;
}
// The allies a quest's notes bring in (an addAlly step, or a note's ally): who "an ally reaches the stairway" can name.
function allies(q) {
  const out = new Map();
  for (const n of Object.values(q.notes || {})) {
    if (n.ally && n.ally.id) out.set(n.ally.id, n.ally.name || n.ally.id);
    for (const d of n.do || []) if (d.ally && d.ally.id) out.set(d.ally.id, d.ally.name || d.ally.id);
  }
  return out;
}
const who = m => (m.name ? `${m.name} (${m.id})` : `${TITLE(m.t)} ${m.id}`);

// ---------- The form ----------
const text = (field, label, value, rows = 0, hint = "") => `<label class="field"><span>${label}</span>${rows
  ? `<textarea data-qfield="${field}" rows="${rows}" placeholder="${esc(hint)}">${esc(value ?? "")}</textarea>`
  : `<input data-qfield="${field}" value="${esc(value ?? "")}" placeholder="${esc(hint)}">`}</label>`;
const num = (field, value, min = 0) => `<input type="number" min="${min}" data-qfield="${field}" value="${esc(value ?? "")}">`;
const check = (field, on, label) => `<label class="check"><input type="checkbox" data-qfield="${field}"${on ? " checked" : ""}> ${label}</label>`;
const select = (field, options, on) => `<select data-qfield="${field}">${options.map(([v, label]) =>
  `<option value="${esc(v)}"${String(v) === String(on ?? "") ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
const button = (act, label, cls = "btn") => `<button class="${cls}" data-rule="${act}">${label}</button>`;
// The monsters of the quest as checkboxes: which ones a condition names.
const monsterChecks = (q, field, chosen) => `<div class="checks">${(q.monsters || []).map(m =>
  check(`${field}:${m.id}`, chosen.includes(m.id), esc(who(m)))).join("") || `<span class="dim">The quest has no monsters yet.</span>`}</div>`;

function wayHtml(q, w, i, many) {
  const mode = w.killed === "all" ? "all" : Array.isArray(w.killed) ? "these" : "";
  const ally = allies(q), carrying = w.carrying || {};
  return `<div class="way" data-way="${i}"><div class="wayhead"><b>${many ? `Way ${i + 1}` : "The goal"}</b>${many ? button(`way-del:${i}`, "Remove", "btn small") : ""}</div>`
    + `<label class="field"><span>Monsters killed</span>${select(`win:${i}:killedMode`, [["", "None needed"], ["all", "Every monster (but a sleeping statue)"], ["these", "These monsters"]], mode)}</label>`
    + (mode === "these" ? monsterChecks(q, `win:${i}:killed`, w.killed) : "")
    + text(`win:${i}:carried`, "A living hero carries", w.carried, 0, "an item, e.g. Talisman of Lore")
    + `<div class="pair">${text(`win:${i}:carryingItem`, "Heroes back home carrying", carrying.item, 0, "an item, e.g. Royal Chest")}`
    + `<label class="field narrow"><span>How many</span>${num(`win:${i}:carryingCount`, carrying.count, 1)}</label></div>`
    + `<label class="field"><span>An ally reaches the stairway alive</span>${select(`win:${i}:allyHome`, [["", "No ally needed"],
      ...[...ally].map(([id, name]) => [id, name]), ...(w.allyHome && !ally.has(w.allyHome) ? [[w.allyHome, w.allyHome]] : [])], w.allyHome)}</label>`
    + check(`win:${i}:escaped`, w.escaped, "Every hero has left by the stairway (with escape on)")
    + text(`win:${i}:flag`, "A flag is set (a note's step sets it)", w.flag, 0, "e.g. relic_returned")
    + check(`win:${i}:home`, w.home !== false, "And the living heroes are back on the stairway")
    + `</div>`;
}

function rewardHtml(q, r, i) {
  const killed = r.when && typeof r.when === "object" ? r.when.killed || [] : null;
  return `<div class="way" data-reward="${i}"><div class="wayhead"><b>Reward ${i + 1}</b>${button(`reward-del:${i}`, "Remove", "btn small")}</div>`
    + `<div class="pair"><label class="field narrow"><span>Gold</span>${num(`reward:${i}:gold`, r.gold)}</label>`
    + `<label class="field"><span>Paid</span>${select(`reward:${i}:split`, [["", "To each hero"], ["split", "Shared among the heroes"]], r.split ? "split" : "")}</label></div>`
    + text(`reward:${i}:title`, "A title instead of gold", r.title, 0, "e.g. Champion")
    + text(`reward:${i}:condition`, "When, in words (read to the players)", r.condition, 0, "e.g. Ulag is destroyed")
    + `<label class="field"><span>Paid</span>${select(`reward:${i}:whenMode`, [["won", "When the quest is won"], ["killed", "When these monsters die, won or not"]], killed ? "killed" : "won")}</label>`
    + (killed ? monsterChecks(q, `reward:${i}:killed`, killed) : "")
    + `</div>`;
}

// The whole form, for a custom quest with nothing selected. catalog: the server's (hqgm/editor.py catalog()).
function rulesForm(q, catalog) {
  const ways = list(q.win).length ? list(q.win) : [{}], rewards = list(q.reward), types = Object.entries(catalog.monsters);
  const bounty = q.bounty || {}, taken = q.equipmentTaken;
  return `<div class="rulesform">`
    + `<div class="card"><div class="lab">The quest</div>${text("name", "Name", q.name)}${text("goal", "Goal (one line, for the players)", q.goal, 2)}`
    + text("parchment", "Parchment (read aloud at the start)", q.parchment, 7) + `</div>`
    + `<div class="card"><div class="lab">Wandering monster</div>`
    + select("wandering", [...types.map(([t, m]) => [t, m.name]), ["", "None: something else happens"]], q.wandering ?? "")
    + (q.wandering ? "" : text("wanderingText", "What happens instead", q.wanderingText, 2, "e.g. A ghost appears, chuckles, and is gone.")) + `</div>`
    + `<div class="card"><div class="lab">Won when</div>${ways.map((w, i) => wayHtml(q, w, i, ways.length > 1)).join(`<div class="or">or</div>`)}`
    + button("way-add", "Add another way to win") + `</div>`
    + `<div class="card"><div class="lab">Rewards</div>${rewards.map((r, i) => rewardHtml(q, r, i)).join("") || `<p class="dim">No reward beyond the treasure found.</p>`}`
    + button("reward-add", "Add a reward") + `</div>`
    + `<div class="card"><div class="lab">Gold for each monster destroyed</div><div class="bounty">${types.map(([t, m]) =>
      `<label><span>${esc(m.name)}</span>${num(`bounty:${t}`, bounty[t] || "")}</label>`).join("")}</div></div>`
    + `<div class="card"><div class="lab">Special rules</div>`
    + check("escape", q.escape, "Heroes may escape by the stairway (they leave the board)")
    + check("fallingBlocks", q.fallingBlocks === "hurt", "Loose ceiling: a falling block square hurts and never blocks")
    + check("equipmentTaken", !!taken, "Heroes start without their equipment")
    + (taken ? `<div class="pair"><label class="field narrow"><span>Attack dice without it</span>${num("equipmentTaken:attack", taken.attack, 1)}</label>`
      + `<label class="field narrow"><span>Defend dice without it</span>${num("equipmentTaken:defend", taken.defend, 1)}</label></div>`
      + `<p class="dim">A note with the step "find the stolen equipment" gives it back.</p>` : "")
    + `</div>`
    + `<div class="card"><div class="lab">Quest items</div><p class="dim">Things found in this quest that are not cards. An item with steps can be used; one without is only carried.</p>`
    + `<div class="qitems">${Object.entries(q.questItems || {}).map(([k, spec]) => `<div class="way"><div class="wayhead"><b>${esc(k)}</b>${button(`item-del:${encodeURIComponent(k)}`, "Remove", "btn small")}</div>`
      + `<div class="lab">When a hero uses it</div>${stepsHtml(q, `i:${encodeURIComponent(k)}`, (spec && spec.do) || [], catalog)}</div>`).join("")}</div>`
    + `<div class="pair"><input id="newitem" placeholder="e.g. Iron Key" maxlength="60">${button("item-add", "Add")}</div></div>`
    + `</div>`;
}

// ---------- The changes ----------
// One input changed: ``field`` is its data-qfield, ``value`` its value (a checkbox's checked).
function setRule(q, field, value) {
  const [part, a, b] = field.split(":"), clean = v => (typeof v === "string" ? v.trim() : v);
  if (part === "name" || part === "goal" || part === "parchment") q[part] = typeof value === "string" ? value.trim() : value;
  else if (part === "wanderingText") { if (clean(value)) q.wanderingText = clean(value); else delete q.wanderingText; }
  else if (part === "wandering") { q.wandering = value || null; if (value) delete q.wanderingText; }
  else if (part === "win") setWin(q, +a, b, field.split(":").slice(3).join(":"), value);
  else if (part === "reward") setReward(q, +a, b, field.split(":").slice(3).join(":"), value);
  else if (part === "bounty") {
    const n = parseInt(value, 10), bounty = { ...(q.bounty || {}) };
    if (n > 0) bounty[a] = n; else delete bounty[a];
    if (Object.keys(bounty).length) q.bounty = bounty; else delete q.bounty;
  } else if (part === "escape") { if (value) q.escape = true; else delete q.escape; }
  else if (part === "fallingBlocks") { if (value) q.fallingBlocks = "hurt"; else delete q.fallingBlocks; }
  else if (part === "equipmentTaken" && !a) { if (value) q.equipmentTaken = q.equipmentTaken || { attack: 1, defend: 2 }; else delete q.equipmentTaken; }
  else if (part === "equipmentTaken" && q.equipmentTaken) { const n = parseInt(value, 10); if (n > 0) q.equipmentTaken[a] = n; }
}

function setWin(q, i, what, id, value) {
  const ways = list(q.win).map(w => ({ ...w }));
  if (!ways.length) ways.push({});
  const w = ways[i];
  if (!w) return;
  const set = (k, v) => { if (v === "" || v === undefined || v === null || v === false) delete w[k]; else w[k] = v; };
  if (what === "killedMode") set("killed", value === "all" ? "all" : value === "these" ? (Array.isArray(w.killed) ? w.killed : []) : null);
  else if (what === "killed") {
    const ids = new Set(Array.isArray(w.killed) ? w.killed : []);
    if (value) ids.add(id); else ids.delete(id);
    w.killed = (q.monsters || []).map(m => m.id).filter(m => ids.has(m));
  } else if (what === "carried") set("carried", String(value).trim());
  else if (what === "carryingItem" || what === "carryingCount") {
    const c = { ...(w.carrying || {}) };
    if (what === "carryingItem") c.item = String(value).trim(); else c.count = Math.max(1, parseInt(value, 10) || 1);
    if (c.item) w.carrying = { item: c.item, count: c.count || 1 }; else delete w.carrying;
  } else if (what === "allyHome") set("allyHome", value);
  else if (what === "escaped") set("escaped", !!value);
  else if (what === "flag") set("flag", String(value).trim());
  else if (what === "home") { if (value) delete w.home; else w.home = false; }
  store(q, "win", ways, {});
}

function setReward(q, i, what, id, value) {
  const rewards = list(q.reward).map(r => ({ ...r })), r = rewards[i];
  if (!r) return;
  const set = (k, v) => { if (v === "" || v === undefined || v === null || v === false) delete r[k]; else r[k] = v; };
  if (what === "gold") { const n = parseInt(value, 10); set("gold", n > 0 ? n : null); }
  else if (what === "split") set("split", value === "split");
  else if (what === "title" || what === "condition") set(what, String(value).trim());
  else if (what === "whenMode") { if (value === "killed") r.when = { killed: r.when && r.when.killed ? r.when.killed : [] }; else delete r.when; }
  else if (what === "killed" && r.when && typeof r.when === "object") {
    const ids = new Set(r.when.killed || []);
    if (value) ids.add(id); else ids.delete(id);
    r.when = { killed: (q.monsters || []).map(m => m.id).filter(m => ids.has(m)) };
  }
  store(q, "reward", rewards);
}

// A button of the form: add or remove a way to win, a reward, a quest item. ``name``: the new item's name.
function ruleAction(q, act, name = "") {
  const [what, arg] = act.split(":");
  if (what === "way-add") store(q, "win", [...(list(q.win).length ? list(q.win) : [{}]), {}], {});
  else if (what === "way-del") store(q, "win", list(q.win).filter((_, i) => i !== +arg), {});
  else if (what === "reward-add") store(q, "reward", [...list(q.reward), { gold: 100, split: true }]);
  else if (what === "reward-del") store(q, "reward", list(q.reward).filter((_, i) => i !== +arg));
  else if (what === "item-add" && name.trim()) q.questItems = { ...(q.questItems || {}), [name.trim()]: (q.questItems || {})[name.trim()] || {} };
  else if (what === "item-del" && q.questItems) {
    delete q.questItems[decodeURIComponent(arg)];
    if (!Object.keys(q.questItems).length) delete q.questItems;
  }
}

export { allies, ruleAction, rulesForm, setRule };
