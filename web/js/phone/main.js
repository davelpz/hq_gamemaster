// phone/main.js: the phone controller's entry point (issue #106). Loaded by web/phone.html as a module.
//
// Each player holds their own phone or tablet and plays their hero from it, while the big screen keeps the shared
// board. This page is one more view of the same game: the same socket (web/js/hqdb.js), the same game/state with its
// options, and the same intents the board sends (core.js act). It computes no rules and offers nothing the server
// would refuse. It loads no 3D: the portraits are pictures (web/portraits/, scripts/make_portraits.py).
//
// What it owns: which heroes this phone plays (remembered on the phone, localStorage "hq.phone.heroes"), which screen
// is up, and when to alert the player (alert.js). The screens are Join and My hero (screens.js), My turn with its
// sheets (turn.js), and Defend and Attack, which draw themselves while the dice play out (defend.js, attack.js: thrown
// dice). Walking still happens on the big screen; the phone's map is the issue's step 3.
import { act, adopt, HERO_META, lastActError, loadRoster, OPT, S, setStatus, ui } from "../board/core.js";
import { alertPlayer, needsTap, setSound, soundOn, unlock } from "./alert.js";
import { cardView, heroCards, heroScreen, joinScreen, menuSheet, spellCards, waitScreen } from "./screens.js";
import { dyingSheet, sheetHtml, targets, turnScreen, waysToAttack } from "./turn.js";
import { AttackThrow } from "./attack.js";
import { DefendThrow } from "./defend.js";
import { DiceTray } from "./dice3d.js";

const KEY = "hq.phone.heroes";
const ARM_MS = 1200;            // the Defend dice wake this long after the attack shows (the big screen plays the blow)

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
  throw: null,                  // the dice screen while it plays out (a DefendThrow or an AttackThrow), or null
  sheet: null,                  // the sheet over My turn: {kind: attack|spells|items|search|ask, ..., msg}
  moveFaces: null,              // {hero, round, faces}: the red dice of the move roll seen this turn
  seenMoves: new Set(),         // move rolls already seen ("round|hero|total"), so each is rolled on screen once
  rolling: false,               // the red dice are rolling across the screen
  booted: false,                // the first state has been looked at (what it holds is not played again)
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
// My turn: one of my heroes is the active one and no defense is waiting.
const myTurn = () => S && S.phase === "heroes" && phone.mine.includes(S.active) && !((S.pending || []).length) && S.heroes[S.active];
// A fallen hero of mine waiting for the moment of death (S.options.dying), the first one.
const myDying = () => (OPT().dying || []).find(d => phone.mine.includes(d.hero)) || null;
function laterMine() {
  return ((S && S.pending) || []).slice(1).find(p => !p.ally && phone.mine.includes(p.hero)) || null;
}

function render() {
  const app = $("app");
  const live = S && S.heroes && Object.keys(S.heroes).length && !phone.choosing && myHeroes().length;
  // An attack playing out keeps its screen: a DefendThrow draws itself, and a redraw here would wipe its dice.
  if (phone.throw && (!live || phone.throw.done)) { phone.throw.destroy(); phone.throw = null; }
  if (!phone.throw && live) {
    const p = firstMineWaiting();
    if (p) startThrow(p.hero, p, null);
  }
  if (phone.throw) {
    phone.throw.setReady(Date.now() >= (phone.armedAt[phone.throw.pid] || 0));
    document.body.dataset.screen = "defend";
  } else {
    let html;
    if (!S || !S.heroes || !Object.keys(S.heroes).length) html = waitScreen("Waiting for the table to start a quest on the big screen.");
    else if (phone.choosing || !myHeroes().length) {
      if (!phone.choosing) { phone.choosing = true; phone.picks = new Set(myHeroes()); }
      html = joinScreen(phone.picks);
    } else {
      if (!myHeroes().includes(phone.cur)) phone.cur = myHeroes()[0];
      const later = laterMine();
      const notice = later ? `${HERO_META[later.hero].label} is attacked next: wait for the first defense.` : "";
      const mf = phone.moveFaces, faces = mf && mf.hero === S.active && mf.round === S.round ? mf.faces : null;
      html = myTurn() && phone.cur === S.active ? turnScreen(phone.cur, myHeroes(), notice, phone.busy, faces, phone.rolling)
        : heroScreen(phone.cur, myHeroes(), notice);
    }
    if (app.dataset.html !== html) { app.innerHTML = html; app.dataset.html = html; }
    document.body.dataset.screen = app.firstElementChild ? app.firstElementChild.classList[1] || "" : "";
  }
  // The sheet over My turn (or a fallen hero's last chance, which wins). Redrawn only when it changes, so a question
  // being typed survives a new state.
  if (phone.sheet && !(myTurn() && phone.cur === S.active && !phone.throw)) phone.sheet = null;
  const dying = live && !phone.throw ? myDying() : null;
  const sheet = dying ? dyingSheet(dying) : phone.sheet ? sheetHtml(S.active, phone.sheet) : "";
  const sh = $("sheet");
  const typed = $("askText");
  if (typed && phone.sheet && phone.sheet.kind === "ask") phone.sheet.text = typed.value;     // kept through a redraw
  sh.hidden = !sheet;
  if (sh.dataset.html !== sheet) { sh.innerHTML = sheet; sh.dataset.html = sheet; if (phone.sheet && phone.sheet.kind === "ask") setTimeout(() => { const t = $("askText"); if (t) t.focus(); }, 50); }
  // The menu and the card viewer sit outside #app, so a new state does not close them.
  $("menu").hidden = !phone.menu;
  if (phone.menu) $("menu").innerHTML = menuSheet(soundOn());
  $("cardview").hidden = !phone.card;
  if (phone.card) $("cardview").innerHTML = cardView(phone.card.list, phone.card.i, phone.card.owner);
  $("tapsound").hidden = !(needsTap() && phone.mine.length && !phone.choosing);
}

// The Defend screen for an attack on one of my heroes (``att``: the pending attack), or, with ``replay``, for a defense
// already rolled on the big screen: the dice are thrown by themselves onto that roll.
function startThrow(hid, att, replay) {
  phone.cur = hid;
  $("app").dataset.html = "";                     // the hero screen is drawn afresh afterwards
  phone.throw = new DefendThrow($("app"), hid, att, {
    replay,
    send: sendDefense,
    onDone: () => { phone.throw = null; render(); },
  });
}

// The Attack screen: ``att`` {mid, weapon, how, dice} picked on the attack sheet, or, with ``replay``, an attack already
// rolled on the big screen (its dice are thrown by themselves).
function startAttack(hid, att, replay) {
  phone.cur = hid;
  phone.sheet = null;
  $("app").dataset.html = "";
  phone.throw = new AttackThrow($("app"), hid, att, {
    replay,
    act: sendIntent,
    onDone: () => { phone.throw = null; render(); },
  });
}

// The red movement dice, tossed from the Roll button across the whole screen; they land on the server's roll, the
// total pops up, and the turn comes back with the squares to walk.
const ROLL_SHOW_MS = 1100;        // the total stays up this long after the dice land
let rollTray = null;
async function showRoll(faces) {
  const fx = $("rollfx");
  rollTray = rollTray || new DiceTray(fx, 80, "red");
  phone.rolling = true;
  fx.hidden = false;
  fx.className = "on";
  fx.querySelectorAll(".total").forEach(e => e.remove());
  render();
  const btn = document.querySelector(".rollmove");
  const r = btn ? btn.getBoundingClientRect() : null;
  const from = r ? { x: r.left + 70, y: r.top + r.height / 2 } : { x: fx.clientWidth / 2, y: fx.clientHeight - 140 };
  await rollTray.toss(faces, from);
  const sum = faces.reduce((a, b) => a + b, 0);
  fx.insertAdjacentHTML("beforeend", `<div class="total"><b>${sum}</b><small>squares</small></div>`);
  await new Promise(res => setTimeout(res, ROLL_SHOW_MS));
  fx.className = "on out";
  await new Promise(res => setTimeout(res, 380));
  rollTray.clear();
  fx.querySelectorAll(".total").forEach(e => e.remove());
  fx.className = "";
  fx.hidden = true;
  phone.rolling = false;
  render();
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
  // A defense one of my heroes just rolled, here or on the big screen: its dice land on the server's roll (the
  // Defend screen's, or a fresh one that throws by itself). The first state after loading only marks where we are, so
  // an old defense is not played again on a reload.
  const fx = S.fx;
  if (phone.lastFx !== undefined && fx && fx.id !== phone.lastFx) {
    const ev = (fx.ev || []).find(e => e.type === "defend" && e.d && e.d.k === "h" && phone.mine.includes(e.d.id));
    if (ev && phone.throw instanceof DefendThrow && !phone.throw.done && phone.throw.pid === ev.pid) phone.throw.resolve(ev);
    else if (ev && (!phone.throw || phone.throw.done) && S.heroes[ev.d.id]) {
      if (phone.throw) phone.throw.destroy();
      startThrow(ev.d.id, ev, ev);
    }
    // One of my heroes attacked: the Attack screen's dice land on the roll, or a fresh one throws them by itself.
    const at = (fx.ev || []).find(e => e.type === "attack" && e.a && e.a.k === "h" && phone.mine.includes(e.a.id) && e.d && e.d.k === "m");
    if (at && phone.throw instanceof AttackThrow && !phone.throw.done && phone.throw.hid === at.a.id) phone.throw.resolve(at);
    else if (at && (!phone.throw || phone.throw.done) && S.heroes[at.a.id]) {
      if (phone.throw) phone.throw.destroy();
      startAttack(at.a.id, {}, at);
    }
  }
  phone.lastFx = fx ? fx.id : null;
  // The move roll's red dice, kept for the turn screen after the next roll replaces them in S.dice; a new one of my
  // heroes' rolls (from here or the big screen) rolls across the screen.
  const dc = S.dice;
  if (dc && dc.red && dc.hero && /moves$/.test(dc.label || "")) {
    phone.moveFaces = { hero: dc.hero, round: S.round, faces: dc.red };
    const key = `${S.round}|${dc.hero}|${(S.turn || {}).moveRoll}`;
    if (!phone.seenMoves.has(key)) {
      phone.seenMoves.add(key);
      if (phone.booted && phone.mine.includes(dc.hero) && !phone.throw) showRoll(dc.red);
    }
  }
  phone.booted = true;
  // The Potion of Battle: the attack stopped after the roll (turn.attackRoll), so the dice land on it and wait.
  const held = S.turn && S.turn.attackRoll;
  if (held && phone.throw instanceof AttackThrow && phone.throw.state === "sending" && !phone.throw.rerolling) phone.throw.rolled(held.atk);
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
// The Defend screen sends the defense as the dice leave the hand. The reply's state goes straight to onState, so the
// server's roll reaches the dice in the time the reply takes (not when the pushed copy comes).
async function sendDefense(pid) { return sendIntent("defend", { pid }); }

// Send one intent. The buttons wait while it is on its way; a refusal shows on the open sheet, or as a red line.
async function sendIntent(action, args) {
  if (phone.busy) return false;
  phone.busy = true;
  render();
  let ok = false;
  try {
    ok = await act(action, args);
    if (!ok) {
      if (phone.sheet) phone.sheet.msg = lastActError;
      else flashError();
    }
  } finally { phone.busy = false; onState(); }
  return ok;
}
// A turn button: send, and close the sheet when the server took it.
async function turnAct(action, args) {
  if (await sendIntent(action, args)) { phone.sheet = null; render(); }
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
  else if (a === "back") { if (phone.throw) phone.throw.finish(); return; }
  else if (a === "throw") { if (phone.throw) phone.throw.go(); return; }
  else if (turnClick(a, b)) return;
  render();
});

// The buttons of My turn and its sheets (turn.js). Returns true when the click was one of them and is handled (the
// intents redraw when they come back).
function turnClick(a, b) {
  const hid = S && S.active, d = b.dataset;
  if (a === "save" || a === "letfall") {
    const dy = myDying();
    if (!dy) return true;
    if (a === "letfall") sendIntent("let_fall", { hero: dy.hero });
    else { const c = dy.choices[+d.i]; if (c) sendIntent(c.action, c.args); }
    return true;
  }
  if (a === "reroll" || a === "keep") {
    if (phone.throw instanceof AttackThrow && phone.throw.state === "choose") phone.throw.choose(a === "reroll");
    else sendIntent("finish_attack", { hero: hid, reroll: a === "reroll" });
    return true;
  }
  if (!myTurn()) return false;
  const sheet = phone.sheet;
  const SEND = { roll: ["roll_move"], undo: ["undo_move"], end: ["end_turn"], throughdoor: ["through_door"], takegold: ["take_gold"], dropgold: ["drop_gold"] };
  if (SEND[a]) { sendIntent(SEND[a][0], { hero: hid }); return true; }
  if (a === "disarm") { sendIntent("disarm", { hero: hid, trap: [+d.x, +d.y] }); return true; }
  if (a === "free") { sendIntent("free_hero", { hero: hid, target: d.hero }); return true; }
  if (a === "pickup") { sendIntent("pick_up", { hero: hid, furniture: d.f }); return true; }
  if (a === "attack") { const t = targets()[0]; phone.sheet = { kind: "attack", mid: t ? t.id : null, weapon: null }; }
  else if (a === "target" && sheet) { sheet.mid = d.mid; sheet.weapon = null; sheet.msg = ""; }
  else if (a === "weapon" && sheet) sheet.weapon = d.w;
  else if (a === "attackgo") {
    const way = waysToAttack(d.mid).find(w => w.weapon === d.w);
    if (way) startAttack(hid, { mid: d.mid, weapon: way.weapon, how: way.how, dice: way.dice }, null);
  }
  else if (a === "spells" || a === "items" || a === "search" || a === "ask") phone.sheet = { kind: a };
  else if (a === "spell" && sheet) { sheet.spell = d.name; sheet.msg = ""; }
  else if (a === "cast" && sheet) { turnAct("cast_spell", { hero: hid, spell: sheet.spell, ...(d.door ? { door: d.door } : { target: d.target }) }); return true; }
  else if (a === "use" && sheet) {
    const item = ((S.items || {})[hid] || [])[+d.i], o = (OPT().heroes[hid].items || [])[+d.i] || {};
    if (o.target) { sheet.idx = +d.i; sheet.msg = ""; } else { turnAct("use_item", { hero: hid, item }); return true; }
  }
  else if (a === "usetarget") { turnAct("use_item", { hero: hid, item: ((S.items || {})[hid] || [])[+d.i], target: d.target }); return true; }
  else if (a === "wear") { turnAct("wear_armor", { hero: hid, item: ((S.items || {})[hid] || [])[+d.i] }); return true; }
  else if (a === "searchgo") { turnAct("request", { hero: hid, kind: d.kind }); return true; }
  else if (a === "asksend") {
    const text = ($("askText") || {}).value || "";
    if (!text.trim()) { sheet.msg = "Type your question first."; }
    else { turnAct("request", { hero: hid, kind: "other", text: text.trim() }); return true; }
  }
  else if (a === "sheetclose") phone.sheet = null;
  else return false;
  render();
  return true;
}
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
// A tap on the dark around a sheet closes it (not a fallen hero's: that one needs an answer).
$("sheet").addEventListener("click", e => { if (e.target === $("sheet") && phone.sheet) { phone.sheet = null; render(); } });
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
