// editor/notes.js: a custom quest's notes in the quest editor (issue #183, phase 5a): the form for one letter's note,
// the step lists (a note's "do", its chest trap's "do", a quest item's "when used"), and the changes they make.
//
// What it owns: the note form (kind, text, the kind's own fields, the chest trap, when it happens by itself, what it
// does, and (phase 5b) only if: the conditions it waits for) and turning each input or button into a change of the quest
// file (setNoteField, noteAction). It covers what the 14 Quest Book quests use, and custom quests' own rules (flags, a
// note waiting for conditions, opening and unlocking doors; hqgm/rules/conditions.py): the note kinds and fields of DESIGN.md 4.2, ``when`` (hqgm/rules/events.py WHEN: a door
// opens, a letter's room is revealed, a hero enters it, monsters are killed) and the effects of events.py's EFFECTS,
// each with the fields its handler reads. A field nobody touched is left exactly as it was (a copied quest keeps its
// file, extra fields included). What it does not own: the history (main.js wraps every change in one), the rules the
// steps run (hqgm/rules/events.py, search.py, items.py), or the checks (the server's checker lists what is wrong).
//
// Inputs name what they change in data-nfield: "note|<letter>|<field>" for the note itself, and
// "step|<list>|<index>|<field>" for a step, where <list> is "n:<letter>" (the note's do), "t:<letter>" (its chest
// trap's do) or "i:<item name, URI-encoded>" (a quest item's do). Buttons say what they do in data-nact.
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
const TITLE = s => String(s).replace(/_/g, " ").replace(/\b\w/g, ch => ch.toUpperCase());

const KINDS = { treasure: "Treasure (a treasure search finds it)", search: "Search (a search finds only this text)",
  event: "Event", rule: "Room rule (for Zargon)", monster: "A monster's note", trap: "Trap", carry: "A thing to carry", secret: "Secret" };
// The steps a do list can hold (hqgm/rules/events.py EFFECTS), in words. main.js shows them on the note cards too.
const STEP = { revealAll: "reveal the whole map", scroll: "show a scroll", addAlly: "add an ally", placeMonster: "place a monster",
  wake: "wake a statue", attack: "a monster attacks", revealSecretDoor: "reveal a secret door", moveFurniture: "move furniture",
  give: "give an item", stone: "turn to stone", findEquipment: "find the stolen equipment", mine: "gold to mine",
  setFlag: "set a flag", addFlag: "add to a flag", openDoor: "open a door", unlockDoor: "unlock a door" };
const CHEST_TRAPS = { poison_needle: "Poison needle", poison_gas: "Poison gas", chest: "Other" };

// ---------- Where things are ----------
const notes = q => q.notes || {};
const doorLabel = d => `${d.key}: between ${d.d === "V" ? `${d.x - 1},${d.y} and ${d.x},${d.y}` : `${d.x},${d.y - 1} and ${d.x},${d.y}`}`;
const monsterLabel = m => (m.name ? `${m.name} (${m.id})` : `${TITLE(m.t)} ${m.id}`);
// Every monster a step or a "when" may name: the quest's, and those a placeMonster step brings in (the Witch Lord).
function allMonsters(q) {
  const out = [...(q.monsters || [])];
  for (const n of Object.values(notes(q))) for (const d of n.do || []) if (d.do === "placeMonster" && d.monster && d.monster.id) out.push(d.monster);
  return out;
}
// The furniture carrying a note's letter (its chest), or null.
const furnitureOf = (q, letter) => (q.furniture || []).find(f => f.note === letter) || null;

// The do list at a list path ("n:A", "t:A", "i:Iron%20Key", "w:3": the tripwire that is trap 3); with ``make``,
// created when missing.
function stepsAt(q, path, make = false) {
  const [where, rawKey] = [path.slice(0, 1), path.slice(2)], key = where === "i" ? decodeURIComponent(rawKey) : rawKey;
  let owner = null;
  if (where === "n") owner = notes(q)[key];
  else if (where === "t") owner = notes(q)[key] && (make ? (notes(q)[key].trap = notes(q)[key].trap || {}) : notes(q)[key].trap);
  else if (where === "i") owner = (q.questItems || {})[key];
  else if (where === "w") owner = (q.traps || [])[+key];
  if (!owner) return null;
  if (!owner.do && make) owner.do = [];
  return owner.do || null;
}
function dropEmptySteps(q, path) {
  const [where, rawKey] = [path.slice(0, 1), path.slice(2)], key = where === "i" ? decodeURIComponent(rawKey) : rawKey;
  const owner = where === "n" ? notes(q)[key] : where === "t" ? (notes(q)[key] || {}).trap : where === "w" ? (q.traps || [])[+key]
    : (q.questItems || {})[key];
  if (owner && Array.isArray(owner.do) && !owner.do.length) delete owner.do;
}

// ---------- The form ----------
const nf = (letter, field) => `note|${letter}|${field}`;
const text = (field, label, value, rows = 0, hint = "") => `<label class="field"><span>${label}</span>${rows
  ? `<textarea data-nfield="${esc(field)}" rows="${rows}" placeholder="${esc(hint)}">${esc(value ?? "")}</textarea>`
  : `<input data-nfield="${esc(field)}" value="${esc(value ?? "")}" placeholder="${esc(hint)}"${field.endsWith("item") || field.endsWith("|item") ? ` list="cardnames"` : ""}>`}</label>`;
const num = (field, label, value, min = 0) => `<label class="field narrow"><span>${label}</span><input type="number" min="${min}" data-nfield="${esc(field)}" value="${esc(value ?? "")}"></label>`;
const check = (field, on, label) => `<label class="check"><input type="checkbox" data-nfield="${esc(field)}"${on ? " checked" : ""}> ${label}</label>`;
const select = (field, label, options, on) => `<label class="field"><span>${label}</span><select data-nfield="${esc(field)}">${options.map(([v, l]) =>
  `<option value="${esc(v)}"${String(v) === String(on ?? "") ? " selected" : ""}>${esc(l)}</option>`).join("")}</select></label>`;
const act = (a, label, cls = "btn small") => `<button class="${cls}" data-nact="${esc(a)}">${label}</button>`;
const monsterChecks = (q, field, chosen) => `<div class="checks">${allMonsters(q).map(m =>
  check(`${field}:${m.id}`, chosen.includes(m.id), esc(monsterLabel(m)))).join("") || `<span class="dim">The quest has no monsters yet.</span>`}</div>`;
const cardList = catalog => `<datalist id="cardnames">${[...catalog.cards].map(c => `<option value="${esc(c)}">`).join("")}</datalist>`;

function kindFields(q, letter, n) {
  const out = [];
  if (n.kind === "treasure" || n.kind === "search" || n.kind === "rule") {
    out.push(`<div class="pair">${num(nf(letter, "gold"), "Gold", n.gold)}<div>${check(nf(letter, "once"), n.once, "Only the first search finds it")}</div></div>`);
    out.push(`<div class="lab">Items found</div><ul class="items">${(n.items || []).map((it, i) => `<li>${esc(it)} ${act(`item-del|${letter}|${i}`, "Remove")}</li>`).join("")}</ul>`
      + `<div class="pair"><input data-additem="${esc(letter)}" list="cardnames" placeholder="a card or a quest item">${act(`item-add|${letter}`, "Add", "btn")}</div>`);
    out.push(check(nf(letter, "noTreasure"), n.noTreasure, "No treasure search here (the room holds nothing)"));
    if (n.noTreasure) out.push(text(nf(letter, "noTreasureText"), "What a search is told instead", n.noTreasureText, 2));
    const waits = (n.requires || {}).killed;
    out.push(check(nf(letter, "requires"), !!waits, "Nothing is found until these monsters are dead"));
    if (waits) out.push(monsterChecks(q, nf(letter, "requiresKilled"), waits) + text(nf(letter, "waitingText"), "What a search is told meanwhile", n.waitingText, 2));
  }
  if (n.kind === "monster") out.push(select(nf(letter, "monster"), "Which monster", [["", "Pick one"], ...allMonsters(q).map(m => [m.id, monsterLabel(m)])], n.monster));
  if (n.kind === "carry") out.push(text(nf(letter, "item"), "The thing (a quest item the heroes carry home)", n.item, 0, "e.g. Royal Chest"));
  return out.length ? `<div class="card"><div class="lab">${esc(TITLE(n.kind || ""))}</div>${out.join("")}</div>` : "";
}

function trapFields(q, letter, n) {
  const f = furnitureOf(q, letter);
  if (!f) return "";
  const t = n.trap, placed = (q.traps || []).find(x => x.note === letter);
  if (!t) return `<div class="card"><div class="lab">Chest trap</div>${check(nf(letter, "trap"), false, `The ${esc(TITLE(f.t))} is trapped`)}</div>`;
  return `<div class="card"><div class="lab">Chest trap</div>${check(nf(letter, "trap"), true, `The ${esc(TITLE(f.t))} is trapped`)}`
    + select(nf(letter, "trapKind"), "Kind", Object.entries(CHEST_TRAPS), placed ? placed.kind : "chest")
    + text(nf(letter, "trap.text"), "What happens (read to the players)", t.text, 2, "e.g. A poison needle springs from the lock!")
    + `<div class="pair">${num(nf(letter, "trap.damage"), "Body points lost", t.damage, 0)}<div>${check(nf(letter, "trap.poison"), t.poison, "Poison")}</div></div>`
    + text(nf(letter, "trap.disarmText"), "Told to a hero who disarms it", t.disarmText, 2)
    + `<div class="lab">Instead of hurting, it does</div>${stepsHtml(q, `t:${letter}`, t.do || [])}</div>`;
}

function whenFields(q, letter, n) {
  const w = n.when || null, mode = w ? ["door", "revealed", "enter", "killed", "flag", "placed"].find(k => k in w) || "" : "";
  const letters = Object.keys(q.letters || {}).map(k => [k, `Letter ${k}`]);
  const doors = [...(q.doors || []), ...(q.secretDoors || [])].map(d => [d.key, doorLabel(d)]);
  let detail = "";
  if (mode === "door") detail = select(nf(letter, "when.door"), "Which door", [["", "Pick one"], ...doors], w.door);
  if (mode === "revealed" || mode === "enter") detail = select(nf(letter, `when.${mode}`), "Which letter's room", [["", "Pick one"], ...letters], w[mode]);
  if (mode === "killed") detail = monsterChecks(q, nf(letter, "when.killed"), w.killed || []);
  if (mode === "flag") detail = `<div class="pair">${text(nf(letter, "when.flag"), "Flag", w.flag, 0, "e.g. lever")}${num(nf(letter, "when.atLeast"), "Reaches", w.atLeast || 1, 1)}</div>`;
  if (mode === "placed") detail = select(nf(letter, "when.placed"), "Which place", [["", "Pick one"], ...placeChoices(q)], w.placed);
  return `<div class="card"><div class="lab">When it happens by itself</div>`
    + select(nf(letter, "when"), "", [["", "Not by itself: a search finds it, or Zargon plays it"], ["door", "When a door is opened"],
      ["revealed", "When a letter's room is revealed"], ["enter", "When a hero enters a letter's room"], ["killed", "When these monsters are all dead"],
      ["flag", "When a flag reaches a number"], ["placed", "When something is put on a place"]], mode)
    + detail + `</div>`;
}

// ``onlyIf`` (phase 5b): conditions that must all hold too, each one kind of fact (hqgm/rules/conditions.py).
const COND = { flag: "A flag is at least", notFlag: "A flag is not set", carrying: "A hero carries", killed: "These monsters are dead",
  on: "A place holds its item", notOn: "A place does not hold its item", allPlaced: "Every place holds its item" };
const condKind = c => ["flag", "notFlag", "carrying", "on", "notOn", "allPlaced"].find(k => c[k] !== undefined) || "killed";
// The furniture carrying a place for an item (phase 5c, hqgm/rules/places.py), as select choices.
const placeChoices = q => (q.furniture || []).filter(f => f.place).map(f => [f.id, `${f.place.name || f.id} (${f.t.replace(/_/g, " ")} ${f.id})`]);
function onlyIfFields(q, letter, n) {
  const conds = n.onlyIf || [];
  const rows = conds.map((c, i) => {
    const k = condKind(c), f = field => nf(letter, `onlyIf.${i}.${field}`);
    let detail = "";
    if (k === "flag") detail = `<div class="pair">${text(f("flag"), "Flag", c.flag)}${num(f("atLeast"), "At least", c.atLeast || 1, 1)}</div>`;
    if (k === "notFlag") detail = text(f("notFlag"), "Flag", c.notFlag);
    if (k === "carrying") detail = text(f("carrying"), "Item", c.carrying, 0, "a card or a quest item");
    if (k === "killed") detail = monsterChecks(q, f("killed"), c.killed || []);
    if (k === "on" || k === "notOn") detail = select(f(k), "Which place", [["", "Pick one"], ...placeChoices(q)], c[k])
      + (k === "on" ? text(f("item"), "Item (empty: the one it wants)", c.item, 0, "a card or a quest item") : "");
    return `<div class="step"><div class="wayhead"><b>${esc(COND[k])}</b>${act(`cond-del|${letter}|${i}`, "Remove")}</div>${detail}</div>`;
  }).join("");
  return `<div class="card"><div class="lab">Only if (all of these hold)</div>`
    + `<p class="dim">Until they do, the note waits${n.kind === "treasure" ? " and a search finds nothing yet" : ""}.</p>${rows}`
    + `<div class="pair"><select data-addcond="${esc(letter)}">${Object.entries(COND).map(([k, l]) => `<option value="${k}">${esc(l)}</option>`).join("")}</select>`
    + act(`cond-add|${letter}`, "Add condition", "btn") + `</div></div>`;
}

// One step of a do list, with its own fields.
function stepHtml(q, path, d, i, count) {
  const sf = field => `step|${path}|${i}|${field}`, monsters = [["", "Pick one"], ...allMonsters(q).map(m => [m.id, monsterLabel(m)])];
  const fields = [];
  if (d.do === "revealAll") fields.push(check(sf("openDoors"), d.openDoors, "And open every door"));
  if (d.do === "scroll") fields.push(text(sf("title"), "Title", d.title), text(sf("text"), "Text (read to the players)", d.text, 3));
  if (d.do === "addAlly") {
    const a = d.ally || {};
    fields.push(`<div class="pair">${text(sf("ally.name"), "Name", a.name)}${text(sf("ally.id"), "Id", a.id)}</div>`
      + `<div class="pair">${num(sf("ally.x"), "Square x", a.x)}${num(sf("ally.y"), "y", a.y)}${num(sf("ally.body"), "Body", a.body, 1)}${num(sf("ally.defend"), "Defend", a.defend, 0)}</div>`
      + `<div class="pair">${text(sf("ally.move"), "Moves", a.move, 0, "e.g. 1 red die")}${text(sf("ally.init"), "Letter on its figure", a.init)}${text(sf("ally.color"), "Colour", a.color, 0, "#8a6d1f")}</div>`);
  }
  if (d.do === "placeMonster") {
    const m = d.monster || {};
    fields.push(`<div class="pair">${select(sf("monster.t"), "Type", Object.entries(STEP_CATALOG.monsters).map(([t, x]) => [t, x.name]), m.t)}${text(sf("monster.id"), "Id", m.id)}</div>`
      + `<div class="pair">${num(sf("monster.x"), "Square x", m.x)}${num(sf("monster.y"), "y", m.y)}${text(sf("monster.name"), "Name of its own", m.name)}</div>`
      + `<div class="statedit">${["move", "attack", "defend", "body", "mind"].map(s => `<label><span>${TITLE(s)}</span><input type="number" min="0" data-nfield="${esc(sf(`monster.${s}`))}" value="${esc(m[s])}"></label>`).join("")}</div>`);
  }
  if (d.do === "wake") fields.push(select(sf("monster"), "Which statue", monsters, d.monster));
  if (d.do === "attack") fields.push(select(sf("monster"), "Which monster", monsters, d.monster),
    select(sf("hero"), "Attacks", [["searcher", "The hero the note concerns (who searched, or whose turn it is)"]], d.hero || "searcher"), check(sf("approach"), d.approach, "Steps next to the hero first"));
  if (d.do === "revealSecretDoor") fields.push(select(sf("door"), "Which secret door", [["", "Pick one"], ...(q.secretDoors || []).map(x => [x.key, doorLabel(x)])], d.door));
  if (d.do === "moveFurniture") fields.push(select(sf("furniture"), "Which piece", [["", "Pick one"], ...(q.furniture || []).map(f => [f.id, `${TITLE(f.t)} ${f.id}`])], d.furniture),
    text(sf("to"), "Slides to the first free of these squares", (d.to || []).map(p => p.join(",")).join("; "), 0, "e.g. 4,8; 4,6"));
  if (d.do === "give") fields.push(text(sf("item"), "Item", d.item, 0, "a card or a quest item"),
    select(sf("to"), "To", [["searcher", "The hero the note concerns (who searched, or whose turn it is)"], ["killer", "Whoever kills a monster"]], d.to || "searcher"),
    d.to === "killer" ? select(sf("monster"), "Which monster", monsters, d.monster) : "");
  if (d.do === "stone") fields.push(num(sf("turns"), "For how many of their turns", d.turns, 1));
  if (d.do === "mine") fields.push(num(sf("gold"), "Gold", d.gold, 1));
  if (d.do === "setFlag") fields.push(`<div class="pair">${text(sf("flag"), "Flag", d.flag, 0, "e.g. lever")}${num(sf("value"), "To", d.value ?? 1, 0)}</div>`);
  if (d.do === "addFlag") fields.push(`<div class="pair">${text(sf("flag"), "Flag", d.flag, 0, "e.g. runes")}${num(sf("by"), "Add", d.by ?? 1)}</div>`);
  if (d.do === "openDoor" || d.do === "unlockDoor") fields.push(select(sf("door"), d.do === "openDoor" ? "Which door" : "Which locked door",
    [["", "Pick one"], ...[...(q.doors || []), ...(d.do === "openDoor" ? q.secretDoors || [] : [])].filter(x => d.do === "openDoor" || x.lock).map(x => [x.key, doorLabel(x)])], d.door));
  return `<div class="step"><div class="wayhead"><b>${i + 1}. ${esc(STEP[d.do] || d.do)}</b><span>`
    + (i > 0 ? act(`step-up|${path}|${i}`, "Up") : "") + (i < count - 1 ? act(`step-down|${path}|${i}`, "Down") : "")
    + act(`step-del|${path}|${i}`, "Remove") + `</span></div>${fields.join("")}</div>`;
}
let STEP_CATALOG = { monsters: {}, cards: [] };       // set by noteForm / stepsHtml callers (the server's catalog)
function stepsHtml(q, path, steps, catalog = null) {
  if (catalog) STEP_CATALOG = catalog;
  return `<div class="steps">${steps.map((d, i) => stepHtml(q, path, d, i, steps.length)).join("") || `<p class="dim">Nothing yet.</p>`}`
    + `<div class="pair"><select data-addstep="${esc(path)}">${Object.entries(STEP).map(([k, l]) => `<option value="${k}">${esc(TITLE(l))}</option>`).join("")}</select>`
    + act(`step-add|${path}`, "Add step", "btn") + `</div></div>`;
}

// The whole form of one letter's note (a custom quest's letter selected, or its card clicked).
function noteForm(q, letter, catalog) {
  STEP_CATALOG = catalog;
  const n = notes(q)[letter];
  if (!n) return `<div class="card">${act(`note-make|${letter}`, `Write a note for letter ${esc(letter)}`, "btn")}</div>`;
  return `<div class="noteform">${cardList(catalog)}<div class="card"><div class="lab">Note ${esc(letter)}</div>`
    + select(nf(letter, "kind"), "Kind", Object.entries(KINDS), n.kind)
    + text(nf(letter, "text"), "Text (what Zargon reads or plays)", n.text, 5) + `</div>`
    + kindFields(q, letter, n) + trapFields(q, letter, n) + whenFields(q, letter, n) + onlyIfFields(q, letter, n)
    + `<div class="card"><div class="lab">What it does</div>${stepsHtml(q, `n:${letter}`, n.do || [])}</div></div>`;
}

// ---------- The changes ----------
const blankStep = (q, kind, letter) => {
  const at = (q.letters || {})[letter] || [1, 1], first = list => (list[0] || {});
  switch (kind) {
    case "revealAll": return { do: kind, openDoors: true };
    case "scroll": return { do: kind, title: "", text: "" };
    case "addAlly": return { do: kind, ally: { id: "ally", name: "", x: at[0], y: at[1], body: 2, defend: 2, move: "1 red die", color: "#8a6d1f", init: "A" } };
    case "placeMonster": {
      const t = Object.keys(STEP_CATALOG.monsters)[0] || "orc", c = STEP_CATALOG.monsters[t] || {};
      return { do: kind, monster: { id: `${c.abbr || t}${allMonsters(q).length + 1}`, t, x: at[0], y: at[1], move: c.move, attack: c.attack, defend: c.defend, body: c.body, mind: c.mind } };
    }
    case "wake": case "attack": return { do: kind, monster: first(allMonsters(q)).id || "", ...(kind === "attack" ? { hero: "searcher" } : {}) };
    case "revealSecretDoor": return { do: kind, door: first(q.secretDoors || []).key || "" };
    case "moveFurniture": return { do: kind, furniture: first(q.furniture || []).id || "", to: [] };
    case "give": return { do: kind, item: "", to: "searcher" };
    case "stone": return { do: kind, turns: 5 };
    case "mine": return { do: kind, gold: 5000 };
    case "setFlag": return { do: kind, flag: "", value: 1 };
    case "addFlag": return { do: kind, flag: "", by: 1 };
    case "openDoor": return { do: kind, door: first(q.doors || []).key || "" };
    case "unlockDoor": return { do: kind, door: first((q.doors || []).filter(x => x.lock)).key || "" };
    default: return { do: kind };
  }
};
const intOr = (v, keep) => { const n = parseInt(v, 10); return Number.isFinite(n) ? n : keep; };
const setOrDrop = (o, k, v) => { if (v === "" || v === null || v === undefined || v === false) delete o[k]; else o[k] = v; };

function setStepField(q, step, field, value) {
  const [obj, k] = field.includes(".") ? field.split(".") : [null, field];
  if (obj) {                                           // ally.<k> or monster.<k> (placeMonster)
    const o = step[obj] = { ...(step[obj] || {}) };
    if (["x", "y", "body", "defend", "move", "attack", "mind"].includes(k) && !(obj === "ally" && k === "move")) o[k] = intOr(value, o[k]);
    else if (obj === "monster" && k === "t" && STEP_CATALOG.monsters[value]) {
      o.t = value;
      for (const s of ["move", "attack", "defend", "body", "mind"]) o[s] = STEP_CATALOG.monsters[value][s];
    } else setOrDrop(o, k, typeof value === "string" ? value.trim() : value);
    return;
  }
  if (k === "to" && step.do === "moveFurniture") {
    step.to = String(value).split(/[;\n]/).map(s => s.split(",").map(x => parseInt(x, 10))).filter(p => p.length === 2 && p.every(Number.isFinite));
  } else if (k === "turns" || k === "gold" || k === "value" || k === "by") step[k] = intOr(value, step[k]);
  else if (k === "openDoors" || k === "approach") setOrDrop(step, k, !!value);
  else if (k === "to" && value !== "killer") { step.to = value; delete step.monster; }
  else step[k] = typeof value === "string" ? value.trim() : value;
}

function setTrap(q, letter, n, on) {
  const f = furnitureOf(q, letter);
  if (on && f) {
    n.trap = n.trap || { damage: 1, poison: true, text: "" };
    if (!(q.traps || []).some(t => t.note === letter)) q.traps = [...(q.traps || []), { x: f.x, y: f.y, kind: "poison_needle", note: letter }];
  } else {
    delete n.trap;
    q.traps = (q.traps || []).filter(t => t.note !== letter);
  }
}

function setWhen(n, field, value, id) {
  if (field === "when") {
    if (!value) delete n.when;
    else n.when = value === "killed" ? { killed: [] } : { [value]: "" };
  } else if (field === "when.killed" && n.when) {
    const ids = new Set(n.when.killed || []);
    if (value) ids.add(id); else ids.delete(id);
    n.when = { killed: [...ids] };
  } else if (field === "when.atLeast" && n.when) {
    const v = intOr(value, 1);
    if (v > 1) n.when.atLeast = v; else delete n.when.atLeast;
  } else if (field === "when.flag" && n.when) n.when = { ...n.when, flag: String(value).trim() };
  else if (n.when) n.when = { [field.slice(5)]: value };
}

// One input changed: ``field`` is its data-nfield, ``value`` its value (a checkbox's checked).
function setNoteField(q, field, value) {
  const parts = field.split("|");
  if (parts[0] === "step") {
    const steps = stepsAt(q, parts[1]), step = steps && steps[+parts[2]];
    if (step) setStepField(q, step, parts.slice(3).join("|"), value);
    return;
  }
  const [, letter, raw] = parts, n = notes(q)[letter];
  if (!n) return;
  const [name, id] = raw.split(":");
  if (name === "kind" || name === "text") n[name] = typeof value === "string" ? value.trim() : value;
  else if (name === "gold") { const g = parseInt(value, 10); if (Number.isFinite(g) && g >= 0) n.gold = g; else delete n.gold; }
  else if (name === "once" || name === "noTreasure") { setOrDrop(n, name, !!value); if (name === "noTreasure" && !value) delete n.noTreasureText; }
  else if (name === "noTreasureText" || name === "waitingText" || name === "item") setOrDrop(n, name, String(value).trim());
  else if (name === "monster") setOrDrop(n, "monster", value);
  else if (name === "requires") { if (value) n.requires = { killed: [] }; else { delete n.requires; delete n.waitingText; } }
  else if (name === "requiresKilled" && n.requires) {
    const ids = new Set(n.requires.killed || []);
    if (value) ids.add(id); else ids.delete(id);
    n.requires = { killed: [...ids] };
  } else if (name === "trap") setTrap(q, letter, n, !!value);
  else if (name === "trapKind") { const t = (q.traps || []).find(x => x.note === letter); if (t) t.kind = value; }
  else if (name.startsWith("trap.") && n.trap) {
    const k = name.slice(5);
    if (k === "damage") n.trap.damage = intOr(value, n.trap.damage);
    else if (k === "poison") n.trap.poison = !!value;
    else setOrDrop(n.trap, k, String(value).trim());
  } else if (name === "when" || name.startsWith("when.")) setWhen(n, name, value, id);
  else if (name.startsWith("onlyIf.")) setCondition(n, name, value, id);
}

// One field of an onlyIf condition: "onlyIf.<i>.<field>" (":<monster id>" for a killed checkbox).
function setCondition(n, name, value, id) {
  const [, i, field] = name.split("."), c = (n.onlyIf || [])[+i];
  if (!c) return;
  if (field === "atLeast") { const v = intOr(value, 1); if (v > 1) c.atLeast = v; else delete c.atLeast; }
  else if (field === "killed") {
    const ids = new Set(c.killed || []);
    if (value) ids.add(id); else ids.delete(id);
    c.killed = [...ids];
  } else if (field === "item") { const v = String(value).trim(); if (v) c.item = v; else delete c.item; }
  else c[field] = String(value).trim();
}

// A button: add, move or remove a step; add or remove an item found; write a note for a letter without one.
// ``value``: the step kind or item name the button's companion input holds.
function noteAction(q, a, value = "") {
  const [what, path, i] = a.split("|");
  if (what === "step-add") {
    const steps = stepsAt(q, path, true), letter = path.startsWith("i:") || path.startsWith("w:") ? null : path.slice(2);
    if (steps && STEP[value]) steps.push(blankStep(q, value, letter));
  } else if (what === "step-up" || what === "step-down" || what === "step-del") {
    const steps = stepsAt(q, path), k = +i;
    if (!steps || !steps[k]) return;
    if (what === "step-del") steps.splice(k, 1);
    else {
      const j = what === "step-up" ? k - 1 : k + 1;
      if (j >= 0 && j < steps.length) [steps[k], steps[j]] = [steps[j], steps[k]];
    }
    dropEmptySteps(q, path);
  } else if (what === "item-add" && value.trim() && notes(q)[path]) notes(q)[path].items = [...(notes(q)[path].items || []), value.trim()];
  else if (what === "item-del" && notes(q)[path]) {
    const n = notes(q)[path];
    n.items = (n.items || []).filter((_, k) => k !== +i);
    if (!n.items.length) delete n.items;
  } else if (what === "note-make") q.notes = { ...notes(q), [path]: { kind: "treasure", text: "" } };
  else if (what === "cond-add" && notes(q)[path]) {
    const blank = { flag: { flag: "" }, notFlag: { notFlag: "" }, carrying: { carrying: "" }, killed: { killed: [] },
      on: { on: "" }, notOn: { notOn: "" }, allPlaced: { allPlaced: true } }[value];
    if (blank) notes(q)[path].onlyIf = [...(notes(q)[path].onlyIf || []), blank];
  } else if (what === "cond-del" && notes(q)[path]) {
    const n = notes(q)[path];
    n.onlyIf = (n.onlyIf || []).filter((_, k) => k !== +i);
    if (!n.onlyIf.length) delete n.onlyIf;
  }
}

export { KINDS, noteAction, noteForm, setNoteField, STEP, stepsHtml };
