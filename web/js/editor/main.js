// editor/main.js: the quest editor page (issue #183, web/editor.html): the list of quests, a quest shown whole, and
// (phase 2) the custom quests: a new one, a copy of any quest, rename, delete, save.
//
// What it owns: the two screens (the list, a quest), fetching them from the server (/api/editor/..., hqgm/editor.py),
// what a click on the map selects and the panel that says what it is, in words, and sending a custom quest back to be
// saved (save()). What it does not own: drawing the map (map.js), any rule, or the checks (the server runs the checker
// on every save and sends the problems back); it sends nothing to the game. The page shows every secret of a quest,
// so the server answers it only on the computer it runs on: a phone gets a refusal, shown here as is.
//
// The address says what is open: #/ the list, #/<book>/<n> a quest, so the browser's Back button works.
import { LISTS, pieceBox, portraitId, questSvg, TITLE } from "./map.js";

const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
let open = null;                                   // the quest on screen: the server's answer ({book, n, quest, ...})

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
  const { books } = await api("/api/editor/quests");
  main.innerHTML = `<div class="lib">${books.map(bookHtml).join("")}</div>`;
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
  main.innerHTML = `${banner}<div class="qview"><section class="mapcol"><div class="mapbox" id="mapbox">${questSvg(q, new Set(open.portraits))}</div>`
    + `<div class="legend">${legend(q)}</div></section><aside class="side" id="side"></aside></div>`;
  $("mapbox").addEventListener("click", e => {
    const g = e.target.closest("[data-pick]");
    select(g ? g.dataset.pick : null);
  });
  if (!open.readOnly) customBar();
  select(null);
}
function crumbs() {
  $("crumbs").innerHTML = `<a href="#/">${esc(open.bookTitle)}</a> <span aria-hidden="true">›</span> <b>Quest ${open.n}: ${esc(open.quest.name)}</b>`;
}

// ---------- A custom quest: rename, copy, delete, save ----------
// The bar over a custom quest's map. ``asking``: the delete button was pressed, so it asks first (in the page, not a
// browser dialog). ``said``: what the last save did ("Saved", or why it failed).
function customBar(asking = false, said = "") {
  const bar = $("custombar");
  if (!bar) return;
  bar.innerHTML = asking
    ? `<span class="ask">Delete Quest ${open.n}: ${esc(open.quest.name)}? The editor cannot bring it back (git can, if it was committed).</span>`
      + `<button class="btn danger" data-act="delete-yes">Delete it</button><button class="btn" data-act="delete-no">Keep it</button>`
    : `<label class="namefield">Name <input id="qname" maxlength="80" value="${esc(open.quest.name)}"></label>`
      + `<button class="btn" data-act="rename">Rename</button><button class="btn" data-act="copy">Copy</button>`
      + `<button class="btn" data-act="delete">Delete</button><span class="said" id="said">${esc(said)}</span>`;
}

// Save the open custom quest whole. The server saves it even when the checker finds problems, and sends them back.
async function save() {
  try {
    const { problems } = await api(`/api/editor/quest/custom/${open.n}`, "PUT", { quest: open.quest });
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
  open.quest.name = name;
  await save();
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
  location.hash = "#/";
}
const ACTS = {
  unselect: () => select(null), new: () => make("/api/editor/new"),
  copy: () => make(`/api/editor/copy/${encodeURIComponent(open.book)}/${open.n}`), rename, delete: () => customBar(true),
  "delete-no": () => customBar(false), "delete-yes": () => remove().catch(e => customBar(false, `Not deleted: ${e.message}`)),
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
  $("side").innerHTML = pick ? `<button class="back" data-act="unselect">‹ The whole quest</button>${pieceHtml(q, kind, key)}` : questHtml(q);
  $("side").dataset.pick = pick || "";
}

// The quest itself when nothing is selected: the parchment, how it is won, the rules, the notes, the checker.
function questHtml(q) {
  const problems = open.problems.length
    ? `<div class="card bad"><div class="lab">The checker found ${open.problems.length}</div><ul>${open.problems.map(p => `<li>${esc(p)}</li>`).join("")}</ul></div>`
    : `<div class="ok">All checks pass</div>`;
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
  enter: v => `a hero enters the room of letter ${v}`, killed: v => `${[].concat(v).join(", ")} killed` };
// The effects a note's do list can hold (hqgm/rules/events.py EFFECTS), in words.
const STEP = { revealAll: "reveal the whole map", scroll: "show a scroll", addAlly: "add an ally", placeMonster: "place a monster",
  wake: "wake a statue", attack: "a monster attacks", revealSecretDoor: "reveal a secret door", moveFurniture: "move furniture",
  give: "give an item", stone: "turn to stone", findEquipment: "find the stolen equipment", mine: "gold to mine" };
function noteCard(q, k) {
  const n = q.notes[k] || {}, bits = [];
  if (n.when) bits.push("When " + Object.entries(n.when).map(([w, v]) => (WHEN[w] ? WHEN[w](v) : `${w} ${v}`)).join(", "));
  if (n.gold) bits.push(`${n.gold} gold${n.once ? ", once" : ""}`);
  if (n.items) bits.push(n.items.join(", "));
  if (n.trap) bits.push(`Trap: ${n.trap.text || ""}`);
  if (n.requires) bits.push("Nothing found until " + (n.requires.killed || []).map(id => who(q, id)).join(", ") + " killed");
  if (n.noTreasure) bits.push("No treasure search here");
  if (n.do) bits.push("Then: " + n.do.map(d => STEP[d.do] || d.do).join(", "));
  return `<div class="note" data-note="${esc(k)}"><span class="lt">${esc(k)}</span><div><b>${esc(KIND[n.kind] || n.kind)}</b>`
    + `<p>${esc(n.text)}</p>${bits.length ? `<ul>${bits.map(b => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}</div></div>`;
}

// ---------- A selected piece, in words ----------
function pieceHtml(q, kind, key) {
  const e = LISTS[kind] ? (q[LISTS[kind]] || [])[+key] : null;
  if (kind === "monster" && e) return monsterHtml(q, e);
  if (kind === "letter") return `<h3>Letter ${esc(key)}</h3>${noteCard(q, key)}`;
  if (kind === "furniture" && e) return `<h3>${esc(TITLE(e.t))}</h3>${rows([["Square", sq(e)], ["Size", `${e.w} × ${e.h}`], ["Id", e.id]])}`
    + (e.note ? `<div class="lab">Note ${esc(e.note)}</div>${noteCard(q, e.note)}` : "");
  if ((kind === "door" || kind === "secret") && e) return `<h3>${kind === "secret" ? "Secret door" : "Door"}</h3>`
    + rows([["Between", e.d === "V" ? `${e.x - 1},${e.y} and ${e.x},${e.y}` : `${e.x},${e.y - 1} and ${e.x},${e.y}`], ["Key", e.key]])
    + (e.false ? `<p>It never opens.</p>` : "") + (e.search === false ? `<p>A search never finds it: only a note reveals it.</p>` : "");
  if (kind === "blocked" && e) return `<h3>Blocked square</h3>${rows([["Square", sq(e)], ["Id", e.id]])}`;
  if (kind === "trap" && e) return `<h3>${esc(TITLE(e.kind))} trap</h3>${rows([["Square", sq(e)]])}`
    + (e.auto ? `<p>Not sprung by stepping on it: it drops as rubble once every hero has passed.</p>` : "");
  if (kind === "stairs") return `<h3>Stairway</h3>${rows([["Square", sq(q.stairs)]])}<p>Where the heroes start${q.start ? " (this quest: the numbered squares)" : ""} and come back to.</p>`;
  if (kind === "start") return `<h3>Start square ${+key + 1}</h3><p>The ${["first", "second", "third", "fourth"][+key] || "next"} hero in turn order starts here.</p>`;
  if (kind === "escape") return `<h3>Escape square</h3><p>Where the Dread spell Escape sends its caster.</p>`;
  if (kind === "teleport") return `<h3>Teleport square ${esc(key)}</h3><p>A hero going through a door rolls 2 red dice; on ${esc(key)} they land here.</p>`;
  return `<p class="dim">Nothing to say about it.</p>`;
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
    + `<div class="stats">${["move", "attack", "defend", "body", "mind"].map(s => `<div><span>${TITLE(s)}</span><b>${esc(m[s])}</b></div>`).join("")}</div>`
    + (extra.length ? rows(extra) : "");
}

// ---------- The address ----------
async function route() {
  const [book, n] = location.hash.replace(/^#\/?/, "").split("/");
  try {
    if (book && n) await showQuest(decodeURIComponent(book), +n);
    else await showList();
  } catch (e) {
    $("main").innerHTML = `<div class="card bad"><b>${esc(e.message)}</b></div>`;
  }
}
document.addEventListener("click", e => {
  const act = e.target.closest("[data-act]");
  if (act && ACTS[act.dataset.act]) ACTS[act.dataset.act]();
});
document.addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.id === "qname") rename();
  else if (e.key === "Escape" && open && e.target.id !== "qname") select(null);
});
addEventListener("hashchange", route);
route();

export { save, select };
