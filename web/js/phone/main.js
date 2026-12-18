// phone/main.js: the phone controller's entry point (issue #106, step 1). Loaded by web/phone.html as a module.
//
// Each player holds their own phone or tablet and plays their hero from it, while the big screen keeps the shared
// board. This page is one more view of the same game: the same socket (web/js/hqdb.js), the same game/state with its
// options, and the same intents the board sends (core.js act). It computes no rules and offers nothing the server
// would refuse. It loads no 3D: the portraits are pictures (web/portraits/, scripts/make_portraits.py).
//
// What it owns: which heroes this phone plays (remembered on the phone, localStorage "hq.phone.heroes"), which screen
// is up, and when to alert the player (alert.js). Step 1 has the screens Join, My hero, Defend and the Defend result;
// the turn's buttons, the mini map and the big screen's QR code come in later steps (the issue's plan).
import { act, adopt, HERO_META, loadRoster, S, setStatus, ui } from "../board/core.js";
import { alertPlayer, needsTap, setSound, soundOn, unlock } from "./alert.js";
import { cardView, defendScreen, heroCards, heroScreen, joinScreen, menuSheet, resultScreen, spellCards, waitScreen } from "./screens.js";

const KEY = "hq.phone.heroes";
const ARM_MS = 1200;            // the Defend button wakes this long after the attack shows (the big screen plays the blow)
const RESULT_MS = 7000;         // a defense's result stays up this long, then the hero card comes back

const $ = id => document.getElementById(id);
function loadMine() {
  try { const v = JSON.parse(localStorage.getItem(KEY) || "[]"); return Array.isArray(v) ? v.filter(x => typeof x === "string") : []; }
  catch (e) { return []; }
}
function saveMine() { try { localStorage.setItem(KEY, JSON.stringify(phone.mine)); } catch (e) { /* not remembered: fine */ } }
// Tell the server whom this phone plays, so the big screen marks those heroes (hqgm/phones.py). hqdb.js sends it
// again after every reconnect.
function sayHello() { if (ui.db) ui.db.hello({ heroes: phone.mine }); }

// The phone's own state. Nothing here goes to the server.
const phone = {
  mine: loadMine(),             // hero ids this phone plays, in the party's order
  cur: null,                    // the hero on screen (a tab when there are two)
  choosing: false,              // the join screen is up (no hero yet, or "Change hero")
  picks: new Set(),             // the join screen's ticks
  menu: false,
  card: null,                   // {list, i, owner}: the card viewer
  result: null,                 // {ev, until}: a defense's result on screen
  seenPending: new Set(),       // attacks already alerted for
  armedAt: {},                  // pending id -> when its Defend button wakes
  lastFx: undefined,            // S.fx.id last looked at (undefined: not yet, so old results are not replayed)
  lastActive: undefined,        // S.active / phase last seen, to alert once when a turn starts
  busy: false,
};

// ---------- what to show ----------
const myHeroes = () => phone.mine.filter(id => S && S.heroes && S.heroes[id]);
function firstMineWaiting() {
  const p = ((S && S.pending) || [])[0];
  return p && !p.ally && phone.mine.includes(p.hero) ? p : null;
}
function laterMine() {
  return ((S && S.pending) || []).slice(1).find(p => !p.ally && phone.mine.includes(p.hero)) || null;
}

function render() {
  const app = $("app");
  let html;
  if (!S || !S.heroes || !Object.keys(S.heroes).length) html = waitScreen("Waiting for the table to start a quest on the big screen.");
  else if (phone.choosing || !myHeroes().length) {
    if (!phone.choosing) { phone.choosing = true; phone.picks = new Set(myHeroes()); }
    html = joinScreen(phone.picks);
  } else {
    const p = firstMineWaiting();
    if (p) {
      phone.cur = p.hero;
      html = defendScreen(p.hero, p, Date.now() >= (phone.armedAt[p.id] || 0));
    } else if (phone.result && Date.now() < phone.result.until && S.heroes[phone.result.ev.d.id]) {
      html = resultScreen(phone.result.ev);
    } else {
      phone.result = null;
      if (!myHeroes().includes(phone.cur)) phone.cur = myHeroes()[0];
      const later = laterMine();
      const notice = later ? `${HERO_META[later.hero].label} is attacked next: wait for the first defense.` : "";
      html = heroScreen(phone.cur, myHeroes(), notice);
    }
  }
  if (app.dataset.html !== html) { app.innerHTML = html; app.dataset.html = html; }
  document.body.dataset.screen = app.firstElementChild ? app.firstElementChild.classList[1] || "" : "";
  // The menu and the card viewer sit outside #app, so a new state does not close them.
  $("menu").hidden = !phone.menu;
  if (phone.menu) $("menu").innerHTML = menuSheet(soundOn());
  $("cardview").hidden = !phone.card;
  if (phone.card) $("cardview").innerHTML = cardView(phone.card.list, phone.card.i, phone.card.owner);
  $("tapsound").hidden = !(needsTap() && phone.mine.length && !phone.choosing);
}

// ---------- watching the game: alerts and results ----------
function onState() {
  if (!S) return render();
  const now = Date.now();
  // A new attack on one of my heroes: alert once, and arm its Defend button a moment later.
  for (const p of S.pending || []) {
    if (p.ally || !phone.mine.includes(p.hero) || phone.seenPending.has(p.id)) continue;
    phone.seenPending.add(p.id);
    phone.armedAt[p.id] = now + ARM_MS;
    setTimeout(render, ARM_MS + 30);
    alertPlayer("attack");
  }
  // A defense one of my heroes just rolled (here or on the big screen): show its result. The first state after
  // loading only marks where we are, so an old result is not shown again on a reload.
  const fx = S.fx;
  if (phone.lastFx !== undefined && fx && fx.id !== phone.lastFx) {
    const ev = (fx.ev || []).find(e => e.type === "defend" && e.d && e.d.k === "h" && phone.mine.includes(e.d.id));
    if (ev) { phone.result = { ev, until: now + RESULT_MS }; setTimeout(render, RESULT_MS + 30); }
  }
  phone.lastFx = fx ? fx.id : null;
  // My turn starts: alert, and bring that hero's tab up.
  const turn = S.phase === "heroes" ? S.active : null;
  if (phone.lastActive !== undefined && turn !== phone.lastActive && turn && phone.mine.includes(turn)) {
    phone.cur = turn;
    alertPlayer("turn");
  }
  phone.lastActive = turn;
  render();
}

// ---------- taps ----------
async function defend(pid) {
  if (phone.busy) return;
  phone.busy = true;
  const b = document.querySelector('[data-act="defend"]');
  if (b) b.disabled = true;
  try {
    const ok = await act("defend", { pid });
    if (!ok) flashError();
  } finally { phone.busy = false; onState(); }       // the reply's state: show the result at once
}
function flashError() {
  const e = $("err");
  e.textContent = document.getElementById("status").textContent || "That did not work.";
  e.hidden = false;
  setTimeout(() => { e.hidden = true; }, 4000);
}
function openCard(group, i, owner) {
  const list = group === "spells" ? spellCards(owner) : heroCards(owner);
  if (list[i]) { phone.card = { list, i, owner }; render(); }
}

document.addEventListener("click", e => {
  const b = e.target instanceof Element ? e.target.closest("[data-act]") : null;
  if (!b || b.disabled) return;
  const a = b.dataset.act;
  if (a === "pick") {
    const id = b.dataset.hero;
    if (phone.picks.has(id)) phone.picks.delete(id); else phone.picks.add(id);
  } else if (a === "join") {
    unlock();                                     // this tap also lets the phone make sound (iPhones need a tap)
    const order = S.order || Object.keys(S.heroes);
    phone.mine = order.filter(id => phone.picks.has(id));
    phone.cur = phone.mine[0];
    phone.choosing = false;
    saveMine();
    sayHello();
  } else if (a === "tab") phone.cur = b.dataset.hero;
  else if (a === "menu") phone.menu = true;
  else if (a === "menuclose") phone.menu = false;
  else if (a === "change") { phone.menu = false; phone.choosing = true; phone.picks = new Set(phone.mine); }
  else if (a === "sound") { setSound(!soundOn()); unlock(); }
  else if (a === "card") openCard(b.dataset.group, +b.dataset.i, phone.cur);
  else if (a === "cardto") phone.card.i = +b.dataset.i;
  else if (a === "cardclose") phone.card = null;
  else if (a === "back") phone.result = null;
  else if (a === "defend") { defend(b.dataset.pid); return; }
  render();
});
// Any tap unlocks the sound after a reload (the "Tap for sound" pill).
document.addEventListener("pointerdown", () => { if (needsTap()) { unlock(); setTimeout(render, 50); } }, { passive: true });
// A portrait that is missing tries its other file (a named monster's type), then shows the figure's letter.
document.addEventListener("error", e => {
  const img = e.target;
  if (!(img instanceof HTMLImageElement)) return;
  if (img.dataset.alt) { const alt = img.dataset.alt; delete img.dataset.alt; img.src = alt; return; }
  const box = img.closest(".medal, .pbox");
  if (box) box.classList.add("noimg");
}, true);
// A swipe across the card viewer pages through the cards.
let swipeX = null;
$("cardview").addEventListener("touchstart", e => { swipeX = e.touches[0].clientX; }, { passive: true });
$("cardview").addEventListener("touchend", e => {
  if (swipeX === null || !phone.card) return;
  const dx = e.changedTouches[0].clientX - swipeX; swipeX = null;
  if (Math.abs(dx) < 50) return;
  const n = phone.card.list.length;
  phone.card.i = (phone.card.i + (dx < 0 ? 1 : n - 1)) % n;
  render();
});

// ---------- boot ----------
async function boot() {
  ui.db = window.HQDB.connect({ onStatus: t => { setStatus(t); document.body.classList.toggle("offline", t !== "Connected"); } });
  sayHello();
  try { await loadRoster(); } catch (e) { setStatus("Could not load the heroes: reload the page"); }
  ui.db.doc("game/state").onSnapshot(snap => {
    if (snap.exists && adopt(snap.data(), snap.version)) onState();
    else if (!snap.exists) render();
  });
  render();
}
window.phoneDebug = { phone, render, S: () => S };     // for the console and the browser tests (tests/ui/test_phone.py)
boot();
