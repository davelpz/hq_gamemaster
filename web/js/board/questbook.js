// board/questbook.js: The Quest book screen (issue #69): the campaign's quests in order, where the party stands,
// and Start for the quest that may be played next. Between quests the players start quests here, not Claude.
//
// What it owns: the window, opening it by itself once a quest's ending scroll has been read (once per ending),
// and the party's gold and kit at a glance with a door to the armory. What it does not own: which quests may be
// started (the server: GET /api/questbook from hqgm.rules.campaign.quest_book_status, and the start_quest action
// checks again), starting one (the start_quest action; the new quest arrives as game/state like any other), or
// the armory itself (board/armory.js).
import { $, act, esc, HERO_META, S, ui } from "./core.js";
import { cardThumb } from "./cards.js";
import { openArmory } from "./armory.js";

let book = null;              // the last /api/questbook answer
let shownFor = null;          // the ending (note id) the window last opened by itself for
const STATUS = { done: "Completed", next: "Next quest", lost: "Lost: play it again", locked: "Locked", missing: "Not ready yet" };

async function openQuestBook() {
  $("qbModal").hidden = false;
  $("qbBody").innerHTML = `<p class="qb-wait">Opening the quest book…</p>`;
  try {
    const r = await fetch("/api/questbook", { cache: "no-store" });
    book = r.ok ? await r.json() : null;
  } catch (e) { book = null; }
  draw();
}
function closeQuestBook() { $("qbModal").hidden = true; $("qbMsg").textContent = ""; }
const questBookOpen = () => !$("qbModal").hidden;

function party() {
  const c = ui.campaignDoc;
  const ids = (c && c.party) || (S && S.order) || [];
  return ids.map(id => {
    const h = (c && c.heroes && c.heroes[id]) || {}, m = HERO_META[id] || { label: id, color: "#555" };
    const kit = [...(h.weapon ? [cardThumb(h.weapon, "armory", "", "Weapon")] : []), ...(h.armor || []).map(a => cardThumb(a, "armory", "", "Armor"))];
    return `<div class="qb-hero"><div class="qb-hn"><span class="dot" style="background:${esc(m.color)}"></span>${esc(m.label)}
        <span class="qb-gold">${h.gold || 0} gold</span></div><div class="qb-kit">${kit.join("") || '<span class="dim">No kit yet</span>'}</div></div>`;
  }).join("");
}
function draw() {
  if (!book || !book.ok) { $("qbBody").innerHTML = `<p class="qb-wait">The quest book could not be read.</p>`; return; }
  $("qbTitle").textContent = book.title;
  const playing = !book.between && book.playing;
  $("qbSub").textContent = book.between ? "Between quests: choose the next one." : `Quest ${book.playing} is in progress.`;
  const rows = book.quests.map(q => {
    const here = playing && q.n === book.playing;
    const can = book.between && (q.n === book.next || book.replay.includes(q.n));
    const tag = here ? "In progress" : STATUS[q.status] || q.status;
    return `<li class="qb-q ${esc(q.status)}${here ? " here" : ""}"><span class="qb-n">${q.n}</span>
        <span class="qb-name">${esc(q.name || (here && S.board && S.board.name) || "Quest " + q.n)}</span><span class="qb-tag">${esc(tag)}</span>
        ${can ? `<button type="button" class="brass" data-start="${q.n}">${q.status === "lost" ? "Play again" : "Start"}</button>` : ""}</li>`;
  }).join("");
  const done = book.finished ? `<p class="qb-done">Every quest in the book is done. Well fought!</p>` : "";
  $("qbBody").innerHTML = `${book.between ? `<div class="qb-party">${party()}</div>` : ""}${done}<ol class="qb-list">${rows}</ol>`;
  $("qbArmory").hidden = !(S && S.phase === "armory");
}

$("qbBody").addEventListener("click", async e => {
  const b = e.target.closest("[data-start]"); if (!b) return;
  for (const x of $("qbBody").querySelectorAll("[data-start]")) x.disabled = true;
  $("qbMsg").textContent = "Setting up the quest…";
  ui.busy = true;
  const ok = await act("start_quest", { quest: +b.dataset.start });
  ui.busy = false;
  if (ok) { closeQuestBook(); if (window.render) window.render(); }     // its parchment opens with the new game/state
  else { $("qbMsg").textContent = "The quest could not be started."; draw(); }
});
$("qbClose").addEventListener("click", closeQuestBook);
$("qbModal").addEventListener("click", e => { if (e.target === $("qbModal")) closeQuestBook(); });
$("qbArmory").addEventListener("click", () => { closeQuestBook(); openArmory(); });

// After every render: once Claude has ended the quest (phase "armory") and its ending scroll is read (and nothing
// else is open), the quest book opens by itself, once per ending. A new quest closes it. Not in phase "over" (no
// hero left on the board: all escaped or fallen): the quest is not ended yet, Claude still has to end it with its
// closing words and the ending scroll (Dave, 10 Dec 2026: the book opened the moment the last hero escaped).
function checkQuestBook() {
  if (!S) return;
  if (S.phase === "over") return;
  if (S.phase !== "armory") { if (questBookOpen() && book && book.between) closeQuestBook(); return; }
  const key = (S.note && S.note.kind === "ending" && S.note.id) || `q${S.quest}`;
  if (shownFor === key) return;
  if (ui.title || !$("qnote").hidden || !$("armoryModal").hidden || !$("cardView").hidden) return;
  if (shownFor === null && !(S.note && S.note.ts && Date.now() - S.note.ts < 600000)) { shownFor = key; return; }   // an old ending: not on page load
  shownFor = key;
  openQuestBook();
}
// The ending scroll closes by a click; look again just after it has gone.
$("qnote").addEventListener("click", () => setTimeout(checkQuestBook, 400));

export { checkQuestBook, closeQuestBook, openQuestBook, questBookOpen };
