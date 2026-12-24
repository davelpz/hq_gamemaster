// editor/main.js: the quest editor page (issue #183, web/editor.html): the list of quests, a quest shown whole,
// (phase 2) the custom quests: a new one, a copy of any quest, rename, delete, save, and (phase 3) changing a custom
// quest's map with the tools (tools.js, the changes and their undo history in edit.js), and (phase 4) its text and
// quest-wide rules in the form beside the map (rules.js), and (phase 5a) its notes: a letter's note as a form
// (notes.js).
//
// What it owns: the two screens (the list, a quest), fetching them from the server (/api/editor/..., hqgm/editor.py),
// what a click on the map selects and the panel that says what it is, in words (and for a custom quest the fields it can
// change), the keys (undo, redo, save, delete), and sending a custom quest back to be saved (save()). A custom quest
// with unsaved changes is not left by accident: the page asks first (leaveBar). What it does not own: drawing the map (map.js), any rule, or the checks (the server runs the checker
// on every save and sends the problems back); it sends nothing to the game. The page shows every secret of a quest,
// so the server answers it only on the computer it runs on: a phone gets a refusal, shown here as is.
//
// The address says what is open: #/ the list, #/<book>/<n> a quest, so the browser's Back button works.
import * as B from "./books.js";
import * as E from "./edit.js";
import { LISTS, pieceBox, portraitId, questSvg, TITLE } from "./map.js";
import * as N from "./notes.js";
import * as R from "./rules.js";
import * as T from "./tools.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
let open = null;                                   // the quest on screen: the server's answer ({book, n, quest, ...})
let lib = null;                                    // the list screen's answer: {books, customBooks} (phase 6b: the books)
let shownHash = "";                                // the address of what is on screen (to stay on it, see route)
let leaving = null;                                // the address asked for while there are unsaved changes

async function api(path, method = "GET", send = undefined) {
  const init = { cache: "no-store", method };
  if (send !== undefined) Object.assign(init, { body: JSON.stringify(send), headers: { "Content-Type": "application/json" } });
  const r = await fetch(path, init);
  const body = await r.json().catch(() => ({ ok: false, message: `${r.status} ${r.statusText}` }));
  if (!body.ok) throw new Error(body.message || "The server said no.");
  return body;
}

// ---------- The list ----------
async function showList() {
  open = null;
  $("crumbs").innerHTML = "";
  const main = $("main");
  main.innerHTML = `<p class="dim">Loading the quests…</p>`;
  lib = await api("/api/editor/quests");
  drawList();
}
function drawList() {
  const custom = lib.books.find(b => b.id === "custom") || { quests: [] };
  $("main").innerHTML = `<div class="lib">${lib.books.map(bookHtml).join("")}${B.booksHtml(lib.customBooks || [], custom.quests)}</div>`;
}
// A change to the custom quest books (books.js): saved whole at once, then drawn again from what the server kept.
async function saveBooks(books) {
  if (!books) return;
  if (books === lib.customBooks) return drawList();    // only the Delete question opened or closed
  try {
    lib.customBooks = (await api("/api/editor/books", "PUT", { books })).books;
    drawList();
  } catch (e) {
    drawList();
    $("bsaid").textContent = `Not saved: ${e.message}`;
  }
}
function bookHtml(b) {
  const lock = b.readOnly ? `<span class="ro">${LOCK} Read-only: open one to see it whole, or copy it</span>`
    : `<button class="btn" data-act="new">New quest</button>`;
  const rows = b.quests.length ? b.quests.map(q => `<a class="qrow" href="#/${esc(b.id)}/${q.n}" data-quest="${esc(b.id)}/${q.n}">`
    + `<span class="qn">${q.n}</span><span class="qname"><b>${esc(q.name || "(unreadable)")}</b>`
    + `<span class="dim">${q.monsters} monsters${q.problems ? ` · <span class="bad">${q.problems} problem${q.problems === 1 ? "" : "s"}</span>` : ""}</span></span></a>`).join("")
    : `<p class="dim">None yet.</p>`;
  return `<section class="book${b.readOnly ? "" : " custom"}" data-book="${esc(b.id)}"><div class="bookhead"><h2>${esc(b.title)}</h2>${lock}</div>`
    + `<div class="qgrid">${rows}</div></section>`;
}
const LOCK = `<svg width="13" height="15" viewBox="0 0 14 16" aria-hidden="true"><rect x="1" y="7" width="12" height="8" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M4 7V5a3 3 0 016 0v2" fill="none" stroke="currentColor" stroke-width="1.6"/></svg>`;

// ---------- A quest ----------
async function showQuest(book, n) {
  const main = $("main");
  main.innerHTML = `<p class="dim">Loading the quest…</p>`;
  open = await api(`/api/editor/quest/${encodeURIComponent(book)}/${n}`);
  const q = open.quest;
  crumbs();
  const banner = open.readOnly
    ? `<div class="robanner">${LOCK} A quest from ${esc(open.bookTitle)}: read-only. Click anything on the map to see what it is.`
      + `<button class="btn" data-act="copy">Copy to Custom quests</button></div>`
    : `<div class="custombar" id="custombar"></div>`;
  main.innerHTML = `${banner}<div class="qview"><section class="mapcol">${open.readOnly ? "" : T.toolsHtml()}`
    + `<div class="mapbox" id="mapbox">${questSvg(q, new Set(open.portraits))}</div>`
    + `<div class="legend" id="legend">${legend(q)}</div></section><aside class="side" id="side"></aside></div>`;
  if (open.readOnly) {
    $("mapbox").addEventListener("click", e => {
      const g = e.target.closest("[data-pick]");
      select(g ? g.dataset.pick : null);
    });
  } else {
    E.startEditing(q);
    T.attach($("mapbox"), { select, redraw, say: text => customBar(false, text), changed: () => customBar(), catalog: open.catalog });
    customBar();
  }
  select(null);
}
// Draw the map again after a change, keeping the selection when the piece is still there.
function redraw() {
  open.quest = E.quest();
  const pick = $("side").dataset.pick || null, [kind, key] = pick ? pick.split(":") : [];
  $("mapbox").innerHTML = questSvg(open.quest, new Set(open.portraits));
  $("legend").innerHTML = legend(open.quest);
  select(pick && (pieceBox(open.quest, kind, key) || (kind === "note" && (open.quest.notes || {})[key])) ? pick : null);
}
function crumbs() {
  $("crumbs").innerHTML = `<a href="#/">${esc(open.bookTitle)}</a> <span aria-hidden="true">›</span> <b>Quest ${open.n}: ${esc(open.quest.name)}</b>`;
}

// ---------- A custom quest: rename, copy, delete, save, try it ----------
// The bar over a custom quest's map. ``asking``: the delete button was pressed, so it asks first (in the page, not a
// browser dialog). ``said``: what the last save did ("Saved", or why it failed).
function customBar(asking = false, said = "") {
  const bar = $("custombar");
  if (!bar) return;
  if (leaving) {
    bar.innerHTML = `<span class="ask">Quest ${open.n} has changes that are not saved.</span>`
      + `<button class="btn" data-act="leave-save">Save and go</button><button class="btn danger" data-act="leave-drop">Go without saving</button>`
      + `<button class="btn" data-act="leave-stay">Stay</button>`;
    return;
  }
  const dis = ok => (ok ? "" : " disabled");
  bar.innerHTML = asking
    ? `<span class="ask">Delete Quest ${open.n}: ${esc(open.quest.name)}? The editor cannot bring it back (git can, if it was committed).</span>`
      + `<button class="btn danger" data-act="delete-yes">Delete it</button><button class="btn" data-act="delete-no">Keep it</button>`
    : `<label class="namefield">Name <input id="qname" maxlength="80" value="${esc(open.quest.name)}"></label>`
      + `<button class="btn" data-act="rename">Rename</button>`
      + `<button class="btn" data-act="undo" title="Undo (Ctrl+Z)"${dis(E.canUndo())}>Undo</button>`
      + `<button class="btn" data-act="redo" title="Redo (Ctrl+Y)"${dis(E.canRedo())}>Redo</button>`
      + `<button class="btn${E.dirty() ? " unsaved" : ""}" data-act="save" title="Save (Ctrl+S)">${E.dirty() ? "Save changes" : "Saved"}</button>`
      + `<button class="btn" data-act="copy">Copy</button><button class="btn" data-act="delete">Delete</button>`
      + `<button class="btn" data-act="try" title="Play it in the Try-out campaign">Try it</button>`
      + `<span class="said" id="said">${esc(said)}</span>`;
}

// Save the open custom quest whole. The server saves it even when the checker finds problems, and sends them back.
async function save() {
  try {
    const sent = open.quest;
    const { problems } = await api(`/api/editor/quest/custom/${open.n}`, "PUT", { quest: sent });
    if (sent === E.quest()) E.markSaved();
    open.problems = problems;
    crumbs();
    select($("side").dataset.pick || null);
    customBar(false, problems.length ? `Saved, with ${problems.length} problem${problems.length === 1 ? "" : "s"}` : "Saved");
  } catch (e) {
    customBar(false, `Not saved: ${e.message}`);
  }
}
async function rename() {
  const name = $("qname").value.trim();
  if (!name) return customBar(false, "A quest needs a name.");
  E.change(q => { q.name = name; });
  open.quest = E.quest();
  await save();
}
function undoRedo(back) {
  if (!(back ? E.undo() : E.redo())) return;
  redraw();
  crumbs();
  customBar();
}
// Delete the selected piece of a custom quest (the Delete key, or the panel's button).
function deleteSelected() {
  const pick = $("side").dataset.pick;
  if (!pick || open.readOnly) return;
  const [kind, key] = pick.split(":");
  if (!E.deletable(kind)) return customBar(false, kind === "stairs" ? "Every quest has a stairway: move it instead." : "Teleport squares come as a set: move them instead.");
  E.change(q => E.deletePiece(q, kind, key));
  select(null);
  redraw();
  customBar();
}
// A field of the selected piece changed in the panel: data-field names it (edit.js setPieceField).
function setField(input) {
  const [kind, key] = ($("side").dataset.pick || "").split(":");
  if (!LISTS[kind]) return;
  E.change(q => E.setPieceField(q, kind, key, input.dataset.field, input.type === "checkbox" ? input.checked : input.value, open.catalog));
  redraw();
  customBar();
}
// The quest form changed (rules.js): one change of the history, then everything drawn again with the keyboard where
// it was (the change event comes when the field is left, so the next field the user moved to keeps the focus).
function afterRuleChange(fn) {
  const ds = document.activeElement && document.activeElement.dataset ? document.activeElement.dataset : {};
  const at = ds.qfield ? `[data-qfield="${CSS.escape(ds.qfield)}"]` : ds.nfield ? `[data-nfield="${CSS.escape(ds.nfield)}"]` : null;
  E.change(fn);
  redraw();
  crumbs();
  customBar();
  const again = at && document.querySelector(at);
  if (again) again.focus();
}
// A button of the note form or a step list (notes.js): its companion input holds the step kind or the item's name.
function noteButton(a) {
  const [what, path] = a.split("|");
  const value = what === "step-add" ? (document.querySelector(`[data-addstep="${CSS.escape(path)}"]`) || {}).value || ""
    : what === "item-add" ? (document.querySelector(`[data-additem="${CSS.escape(path)}"]`) || {}).value || ""
    : what === "cond-add" ? (document.querySelector(`[data-addcond="${CSS.escape(path)}"]`) || {}).value || "" : "";
  afterRuleChange(q => N.noteAction(q, a, value));
}
function ruleButton(act) {
  const name = act === "item-add" ? ($("newitem").value || "") : "";
  if (act === "item-add" && !name.trim()) return;
  afterRuleChange(q => R.ruleAction(q, act, name));
}
function turnSelected() {
  const [kind, key] = ($("side").dataset.pick || "").split(":");
  if (kind !== "furniture") return;
  E.change(q => E.turnFurniture(q, +key));
  redraw();
  customBar();
}
// Make a quest (new or a copy) and open it.
async function make(path) {
  try {
    const { book, n } = await api(path, "POST");
    location.hash = `#/${book}/${n}`;
  } catch (e) {
    $("main").insertAdjacentHTML("afterbegin", `<div class="card bad"><b>${esc(e.message)}</b></div>`);
  }
}
async function remove() {
  await api(`/api/editor/quest/custom/${open.n}`, "DELETE");
  E.startEditing(null);                              // nothing left to save
  location.hash = "#/";
}
// Copy the quest on screen. A custom quest with unsaved changes is saved first, so the copy has them.
async function copyOpen() {
  if (!open.readOnly && E.dirty()) await save();
  if (!open.readOnly && E.dirty()) return;            // the save failed; its message is on the bar
  make(`/api/editor/copy/${encodeURIComponent(open.book)}/${open.n}`);
}
// Try it (phase 6): play the quest on the board, in the Try-out campaign (hqgm/server.py editor_try), saved first so
// the game plays what is on screen. The server refuses a quest the checker finds problems in, and says so here.
async function tryOpen() {
  if (E.dirty()) await save();
  if (E.dirty()) return;                              // the save failed; its message is on the bar
  try {
    await api(`/api/editor/try/${open.n}`, "POST");
    customBar(false, "The board is playing it in the Try-out campaign. Your campaigns are saved as they were.");
    $("said").insertAdjacentHTML("beforeend", ` <a href="/" target="hqgm-board">Open the board</a>`);
  } catch (e) {
    customBar(false, `Not started: ${e.message}`);
  }
}
// Leaving a quest with unsaved changes: go on to the address asked for, after saving or not, or stay.
async function leave(how) {
  const to = leaving;
  leaving = null;
  if (how === "save") await save();
  if (how === "stay" || (how === "save" && E.dirty())) return customBar();
  E.startEditing(null);
  location.hash = to;
}
const ACTS = {
  unselect: () => select(null), new: () => make("/api/editor/new"), copy: copyOpen, rename, delete: () => customBar(true),
  "delete-no": () => customBar(false), "delete-yes": () => remove().catch(e => customBar(false, `Not deleted: ${e.message}`)),
  undo: () => undoRedo(true), redo: () => undoRedo(false), save, try: tryOpen, "del-piece": deleteSelected, "turn-piece": turnSelected,
  "leave-save": () => leave("save"), "leave-drop": () => leave("drop"), "leave-stay": () => leave("stay"),
};
function legend(q) {
  const n = (k, one, many) => { const c = (q[k] || []).length; return c ? `<span>${c} ${c === 1 ? one : many}</span>` : ""; };
  return n("monsters", "monster", "monsters") + n("doors", "door", "doors") + n("secretDoors", "secret door", "secret doors")
    + n("furniture", "piece of furniture", "pieces of furniture") + n("blocked", "blocked square", "blocked squares")
    + n("traps", "trap", "traps") + `<span>${Object.keys(q.letters || {}).length} letters</span>`;
}

// Select a piece ("monster:3", "letter:A", ...) or nothing: frame it on the map and say what it is beside it.
function select(pick) {
  const q = open.quest, sel = $("qsel"), [kind, key] = pick ? pick.split(":") : [null, null];
  const box = pick ? pieceBox(q, kind, key) : null;
  if (sel) for (const [k, v] of Object.entries(box ? { x: box.x - 3, y: box.y - 3, width: box.w + 6, height: box.h + 6 } : { width: 0, height: 0 })) sel.setAttribute(k, v);
  $("side").innerHTML = pick ? `<button class="back" data-act="unselect">‹ The whole quest</button>${pieceHtml(q, kind, key)}${editHtml(q, kind, key)}` : questHtml(q);
  $("side").dataset.pick = pick || "";
}

// The quest itself when nothing is selected: the parchment, how it is won, the rules, the notes, the checker.
function questHtml(q) {
  const problems = open.problems.length
    ? `<div class="card bad"><div class="lab">The checker found ${open.problems.length}</div><ul>${open.problems.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`
    : `<div class="ok">All checks pass</div>`;
  if (!open.readOnly)                                // a custom quest: the checker first, then the form (rules.js), then the notes
    return problems + R.rulesForm(q, open.catalog) + `<div class="lab">Notes</div>` + Object.keys(q.notes || {}).map(k => noteCard(q, k)).join("");
  return `<div class="parchment"><h2>${esc(q.name)}</h2><p>${esc(q.parchment)}</p></div>`
    + `<div class="facts">${fact("Goal", esc(q.goal))}${fact("Won when", winText(q))}${fact("Reward", rewardText(q.reward))}`
    + fact("Wandering monster", q.wandering ? `${portrait(q.wandering)}${esc(TITLE(q.wandering))}` : esc(q.wanderingText || "None")) + `</div>`
    + specials(q) + `<div class="lab">Notes</div>` + Object.keys(q.notes || {}).map(k => noteCard(q, k)).join("") + problems;
}
const fact = (label, html) => `<div class="fact"><div class="lab">${label}</div><div>${html || "None"}</div></div>`;
const portrait = t => `<img class="face" src="portraits/${portraitId(t)}.webp" alt="">`;

// Who a monster id is, in words ("Ulag", "Orc or3").
function who(q, id) {
  const m = (q.monsters || []).find(x => x.id === id);
  return m ? (m.name || `${TITLE(m.t)} ${m.id}`) : id;
}
// An ally's name, from the note that brings them in (an addAlly step), else its id.
function allyName(q, id) {
  for (const n of Object.values(q.notes || {}))
    for (const d of n.do || []) if (d.do === "addAlly" && d.ally && d.ally.id === id) return d.ally.name || id;
  return TITLE(id);
}
function winOne(q, w) {
  const parts = [];
  if (w.killed === "all") parts.push("every monster is killed");
  else if (w.killed) parts.push(`${w.killed.map(id => who(q, id)).join(", ")} ${w.killed.length === 1 ? "is" : "are"} killed`);
  if (w.carried) parts.push(`a hero carries the ${w.carried}`);
  if (w.carrying) parts.push(`the heroes carry ${w.carrying.count} × ${w.carrying.item}`);
  if (w.allyHome) parts.push(`${allyName(q, w.allyHome)} reaches the stairway`);
  if (w.escaped) parts.push("the heroes escape");
  if (!parts.length) return "";
  return parts.join(" and ") + (w.home === false || w.allyHome || w.escaped ? "" : ", and the heroes get back to the stairway");
}
function winText(q) {
  const list = Array.isArray(q.win) ? q.win : [q.win || {}];
  const ways = list.map(w => winOne(q, w)).filter(Boolean);
  return ways.length ? esc(ways.join("; or ")) : "The heroes get back to the stairway";
}
function rewardText(r) {
  if (!r) return "";
  return (Array.isArray(r) ? r : [r]).map(x => esc([x.gold ? `${x.gold} gold${x.split ? ", shared" : " each"}` : "", x.title || "",
    x.condition ? `(${x.condition})` : ""].filter(Boolean).join(" "))).join("<br>");
}
// The quest-wide special rules, in words (DESIGN.md 4.2).
function specials(q) {
  const s = [];
  if (q.escape) s.push("Heroes may escape by the stairway");
  if (q.bounty) s.push("Gold for each monster destroyed: " + Object.entries(q.bounty).map(([t, g]) => `${TITLE(t)} ${g}`).join(", "));
  if (q.fallingBlocks) s.push("Loose ceiling: every falling block square hurts");
  if (q.equipmentTaken) s.push(`Heroes start without their equipment (${q.equipmentTaken.attack} Attack, ${q.equipmentTaken.defend} Defend)`);
  if (q.start) s.push("Heroes start on the numbered squares");
  if (q.teleport) s.push("Every door teleports the hero who goes through it");
  if (q.questItems) s.push("Quest items: " + Object.keys(q.questItems).join(", "));
  return s.length ? `<div class="card"><div class="lab">Special rules</div><ul>${s.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>` : "";
}

const KIND = { treasure: "Treasure", event: "Event", rule: "Room rule", monster: "Monster", search: "Search", carry: "Carry", trap: "Trap", secret: "Secret" };
const WHEN = { door: v => `door ${v} is opened`, revealed: v => `the room of letter ${v} is revealed`,
  enter: v => `a hero enters the room of letter ${v}`, killed: v => `${[].concat(v).join(", ")} killed`, flag: v => `flag ${v} is set`, atLeast: v => `(at least ${v})` };
const STEP = N.STEP;                               // the effects a do list can hold, in words (notes.js)
function noteCard(q, k) {
  const n = q.notes[k] || {}, bits = [];
  if (n.when) bits.push("When " + Object.entries(n.when).map(([w, v]) => (WHEN[w] ? WHEN[w](v) : `${w} ${v}`)).join(", "));
  if (n.gold) bits.push(`${n.gold} gold${n.once ? ", once" : ""}`);
  if (n.items) bits.push(n.items.join(", "));
  if (n.trap) bits.push(`Trap: ${n.trap.text || ""}`);
  if (n.requires) bits.push("Nothing found until " + (n.requires.killed || []).map(id => who(q, id)).join(", ") + " killed");
  if (n.noTreasure) bits.push("No treasure search here");
  if (n.onlyIf) bits.push(`Only if ${n.onlyIf.length} condition${n.onlyIf.length === 1 ? "" : "s"} hold`);
  if (n.do) bits.push("Then: " + n.do.map(d => STEP[d.do] || d.do).join(", "));
  return `<div class="note${open.readOnly ? "" : " editable"}" data-note="${esc(k)}"><span class="lt">${esc(k)}</span><div><b>${esc(KIND[n.kind] || n.kind)}</b>`
    + `<p>${esc(n.text)}</p>${bits.length ? `<ul>${bits.map(b => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}</div></div>`;
}

// ---------- A selected piece, in words ----------
function pieceHtml(q, kind, key) {
  const e = LISTS[kind] ? (q[LISTS[kind]] || [])[+key] : null;
  if (kind === "monster" && e) return monsterHtml(q, e);
  if (kind === "letter" || kind === "note") return `<h3>${kind === "letter" ? "Letter" : "Note"} ${esc(key)}</h3>${open.readOnly ? noteCard(q, key) : ""}`
    + (kind === "note" ? `<p class="dim">No letter ${esc(key)} on the map: put one there with the Letter tool.</p>` : "");
  if (kind === "furniture" && e) return `<h3>${esc(TITLE(e.t))}</h3>${rows([["Square", sq(e)], ["Size", `${e.w} × ${e.h}`], ["Id", e.id], ...(e.place ? [["Place", e.place.name || "unnamed"]] : [])])}`
    + (e.note ? `<div class="lab">Note ${esc(e.note)}</div>${noteCard(q, e.note)}` : "");
  if ((kind === "door" || kind === "secret") && e) return `<h3>${kind === "secret" ? "Secret door" : "Door"}</h3>`
    + rows([["Between", e.d === "V" ? `${e.x - 1},${e.y} and ${e.x},${e.y}` : `${e.x},${e.y - 1} and ${e.x},${e.y}`], ["Key", e.key]])
    + (e.false ? `<p>It never opens.</p>` : "") + (e.lock && open.readOnly ? `<p>Locked${e.lock.item ? `: the ${esc(e.lock.item)} opens it` : ""}.</p>` : "") + (e.search === false ? `<p>A search never finds it: only a note reveals it.</p>` : "");
  if (kind === "blocked" && e) return `<h3>Blocked square</h3>${rows([["Square", sq(e)], ["Id", e.id]])}`;
  if (kind === "trap" && e) return `<h3>${e.kind === "tripwire" ? "Tripwire" : esc(TITLE(e.kind)) + " trap"}</h3>${rows([["Square", sq(e)]])}`
    + (e.kind === "tripwire" ? `<p>Fires when a hero or an ally steps on it (never a monster); the move stops there.</p>` : "")
    + (e.auto ? `<p>Not sprung by stepping on it: it drops as rubble once every hero has passed.</p>` : "");
  if (kind === "stairs") return `<h3>Stairway</h3>${rows([["Square", sq(q.stairs)]])}<p>Where the heroes start${q.start ? " (this quest: the numbered squares)" : ""} and come back to.</p>`;
  if (kind === "start") return `<h3>Start square ${+key + 1}</h3><p>The ${["first", "second", "third", "fourth"][+key] || "next"} hero in turn order starts here.</p>`;
  if (kind === "escape") return `<h3>Escape square</h3><p>Where the Dread spell Escape sends its caster.</p>`;
  if (kind === "teleport") return `<h3>Teleport square ${esc(key)}</h3><p>A hero going through a door rolls 2 red dice; on ${esc(key)} they land here.</p>`;
  return `<p class="dim">Nothing to say about it.</p>`;
}
// What a custom quest's selected piece can change in the panel, and the button that deletes it. Nothing for a Quest
// Book quest. Each input names its field (data-field), set by edit.js setPieceField when it changes.
const box = (field, on, text) => `<label class="check"><input type="checkbox" data-field="${esc(field)}"${on ? " checked" : ""}> ${text}</label>`;
const choose = (field, list, on) => `<select data-field="${field}">${Object.entries(list).map(([v, label]) =>
  `<option value="${esc(v)}"${v === (on ?? "") ? " selected" : ""}>${esc(label)}</option>`).join("")}</select>`;
const textField = (field, label, value, hint = "") => `<label class="field"><span>${label}</span><input data-field="${field}" value="${esc(value ?? "")}" placeholder="${esc(hint)}"></label>`;
function monsterEdit(m) {
  const c = open.catalog;
  return `<label class="field"><span>Type</span>${choose("t", Object.fromEntries(Object.entries(c.monsters).map(([t, x]) => [t, x.name])), m.t)}</label>`
    + `<div class="statedit">${["move", "attack", "defend", "body", "mind"].map(s => `<label><span>${TITLE(s)}</span><input type="number" min="0" max="99" data-field="${s}" value="${esc(m[s])}"></label>`).join("")}</div>`
    + textField("name", "Name of its own", m.name, "none: a plain monster")
    + (m.name ? box("titled", m.titled, "The name is a title (\"the Witch Lord\", not \"Balur\")") : "")
    + `<label class="field"><span>Statue</span>${choose("statue", { "": "Not a statue", asleep: "Asleep until a note wakes it", awake: "Awake: unharmed until it moves" }, m.statue)}</label>`
    + textField("harmedOnlyBy", "Harmed only by", m.harmedOnlyBy, "an artifact, e.g. Spirit Blade")
    + `<div class="lab">Immune to</div><div class="checks">${[...c.schools, "spells", "weapons"].map(s =>
      box(`immune:${s}`, (m.immune || []).includes(s), s === "spells" ? "All spells" : s === "weapons" ? "All weapons" : `${s} magic`)).join("")}</div>`
    + `<div class="lab">Dread spells (how many of each)</div><div class="spelledit">${c.dreadSpells.map(s =>
      `<label><input type="number" min="0" max="9" data-field="spell:${esc(s)}" value="${(m.spells || {})[s] || 0}"><span>${esc(s)}</span></label>`).join("")}</div>`;
}
// A tripwire (phase 5c): its scroll, the two settings Dave asked for, and its steps (the note step list, path w:<i>).
function tripwireEdit(q, e, key) {
  return `<label class="field"><span>Text (the scroll when it fires)</span><textarea data-field="text" rows="3">${esc(e.text || "")}</textarea></label>`
    + box("search", e.search === false, "A search for traps never finds it (otherwise a search finds and cuts it)")
    + box("repeat", e.repeat, "Fires every time (otherwise once)")
    + `<div class="lab">What it does</div>${N.stepsHtml(q, `w:${key}`, e.do || [], open.catalog)}`;
}
function editHtml(q, kind, key) {
  if (open.readOnly) return "";
  const e = LISTS[kind] ? (q[LISTS[kind]] || [])[+key] : null;
  let out = "";
  if (kind === "door" && e) out += box("false", e.false, "Never opens (a false door)") + box("lock", !!e.lock, "Locked")
    + (e.lock ? textField("lockItem", "Opened by the key", e.lock.item, "a card or quest item; empty: only a note unlocks it")
      + box("lockKeep", e.lock.keep, "The hero keeps the key (otherwise it stays in the lock)") : "");
  if (kind === "secret" && e) out += box("search", e.search === false, "A search never finds it: only a note reveals it");
  if (kind === "monster" && e) out += monsterEdit(e);
  if (kind === "furniture" && e) out += `<label class="field"><span>Piece</span>${choose("t", Object.fromEntries(Object.keys(open.catalog.furniture).map(t => [t, TITLE(t)])), e.t)}</label>`
    + `<button class="btn" data-act="turn-piece">Turn it</button>`;
  if (kind === "letter" || kind === "note") out += N.noteForm(q, key, open.catalog);
  if (kind === "furniture" && e) out += `<label class="field"><span>Its note</span>${choose("note", { "": "None", ...Object.fromEntries(Object.keys(q.letters || {}).map(k => [k, `Letter ${k}`])) }, e.note)}</label>`
    + box("place", !!e.place, "A place to put an item on (an altar, a pedestal)")
    + (e.place ? textField("placeName", "Its name, as the heroes see it", e.place.name, "e.g. the east altar")
      + textField("placeWants", "The item that is right there", e.place.wants, "a card or quest item; empty: any item")
      + box("placeHidden", e.place.hidden, "Found by a search for treasure (otherwise seen with the room)") : "");
  if (kind === "trap" && e && !e.note) out += `<label class="field"><span>Kind</span>${choose("kind", T.TRAPS, e.kind)}</label>`
    + (e.kind === "block" ? box("auto", e.auto, "Drops by itself once every hero has passed (not sprung by stepping on it)") : "")
    + (e.kind === "tripwire" ? tripwireEdit(q, e, key) : "");
  if (kind === "note") { /* a note without a letter: nothing on the map to delete */ }
  else if (E.deletable(kind)) out += `<button class="btn danger" data-act="del-piece">Delete this piece</button>`;
  else out += `<p class="dim">Drag it on the map to move it.</p>`;
  return `<div class="editbox">${out}</div>`;
}
const sq = e => `${e.x}, ${e.y}`;
const rows = list => `<dl class="rows">${list.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`;
function monsterHtml(q, m) {
  const own = m.name && open.portraits.includes(portraitId(m.name)) ? m.name : m.t;
  const extra = [];
  if (m.spells) extra.push(["Dread spells", Object.entries(m.spells).map(([s, k]) => `${s} ×${k}`).join(", ")]);
  if (m.immune) extra.push(["Immune to", [].concat(m.immune).join(", ")]);
  if (m.harmedOnlyBy) extra.push(["Harmed only by", m.harmedOnlyBy]);
  if (m.statue) extra.push(["Statue", m.statue === "asleep" ? "asleep until woken" : "awake: unharmed until it moves"]);
  return `<div class="who"><img class="big" src="portraits/${portraitId(own)}.webp" alt=""><div><h3>${esc(m.name || TITLE(m.t))}</h3>`
    + `<div class="dim">${esc(TITLE(m.t))} · id ${esc(m.id)} · square ${sq(m)}</div></div></div>`
    + (open.readOnly ? `<div class="stats">${["move", "attack", "defend", "body", "mind"].map(s => `<div><span>${TITLE(s)}</span><b>${esc(m[s])}</b></div>`).join("")}</div>` : "")   // a custom quest's are in the form below
    + (extra.length ? rows(extra) : "");
}

// ---------- The address ----------
async function route() {
  if (open && !open.readOnly && E.dirty() && location.hash !== shownHash) {
    leaving = location.hash;                          // stay on the quest and ask (customBar's leave question)
    history.replaceState(null, "", shownHash || "#/");
    return customBar();
  }
  shownHash = location.hash;
  const [book, n] = location.hash.replace(/^#\/?/, "").split("/");
  try {
    if (book && n) await showQuest(decodeURIComponent(book), +n);
    else await showList();
  } catch (e) {
    $("main").innerHTML = `<div class="card bad"><b>${esc(e.message)}</b></div>`;
  }
}
document.addEventListener("click", e => {
  const act = e.target.closest("[data-act]"), tool = e.target.closest("[data-tool]");
  if (act && !act.disabled && ACTS[act.dataset.act]) ACTS[act.dataset.act]();
  const bact = e.target.closest("[data-bact]");
  if (bact && !bact.disabled && lib && !open) {
    saveBooks(B.booksAfter(lib.customBooks || [], bact.dataset.bact, id => document.querySelector(`[data-badd="${CSS.escape(id)}"]`).value));
  }
  if (tool) T.setTool(tool.dataset.tool);
  if (e.target.closest("[data-opt-turn]")) T.option(e.target.closest("[data-opt-turn]"));
  const rule = e.target.closest("[data-rule]"), nact = e.target.closest("[data-nact]"), card = e.target.closest(".note.editable");
  if (rule && editing()) ruleButton(rule.dataset.rule);
  if (nact && editing()) noteButton(nact.dataset.nact);
  if (card && editing() && !nact) select(open.quest.letters && open.quest.letters[card.dataset.note] ? `letter:${card.dataset.note}` : `note:${card.dataset.note}`);
});
document.addEventListener("change", e => {
  const d = e.target.dataset || {};
  if (d.field && open && !open.readOnly) setField(e.target);
  if (d.btitle && lib && !open) saveBooks(B.retitled(lib.customBooks || [], d.btitle, e.target.value) || lib.customBooks);
  if (d.opt) T.option(e.target);
  if (d.qfield && editing()) afterRuleChange(q => R.setRule(q, d.qfield, e.target.type === "checkbox" ? e.target.checked : e.target.value));
  if (d.nfield && editing()) afterRuleChange(q => N.setNoteField(q, d.nfield, e.target.type === "checkbox" ? e.target.checked : e.target.value));
});
const editing = () => open && !open.readOnly;
document.addEventListener("keydown", e => {
  const typing = e.target.matches && e.target.matches("input, textarea, select"), ctrl = e.ctrlKey || e.metaKey;
  if (e.key === "Enter" && e.target.id === "qname") rename();
  else if (e.key === "Enter" && e.target.id === "newitem") ruleButton("item-add");
  else if (e.key === "Enter" && e.target.dataset && e.target.dataset.additem) noteButton(`item-add|${e.target.dataset.additem}`);
  else if (ctrl && e.key.toLowerCase() === "s" && editing()) { e.preventDefault(); save(); }
  else if (typing) return;
  else if (ctrl && e.key.toLowerCase() === "z" && editing()) { e.preventDefault(); undoRedo(!e.shiftKey); }
  else if (ctrl && e.key.toLowerCase() === "y" && editing()) { e.preventDefault(); undoRedo(false); }
  else if ((e.key === "Delete" || e.key === "Backspace") && editing()) { e.preventDefault(); deleteSelected(); }
  else if (e.key === "Escape" && open) { select(null); if (editing()) T.setTool("select"); }
});
// Closing the tab or reloading with unsaved changes: the browser's own question (the page cannot word it).
addEventListener("beforeunload", e => { if (editing() && E.dirty()) e.preventDefault(); });
addEventListener("hashchange", route);
route();

export { save, select };
