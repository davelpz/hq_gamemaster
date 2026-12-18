// phone/defend.js: the Defend screen while an attack plays out (issue #106): the monster's skulls drop in, the player
// holds their Defend dice and throws them (dice3d.js), the dice land on the server's roll, then each white shield
// knocks out a skull and the skulls left strike the hero's hearts.
//
// What it owns: that one screen, from the attack until the player is back at their hero: its markup, the tray and the
// touches on it, and the outcome's animation. It keeps the screen while it plays (main.js does not redraw over it, so a
// new state from the server cannot wipe a throw half way).
//
// What it does not own: the defense itself. The server rolls (the "defend" intent, sent through ``send``); what the
// dice show comes from the server's "defend" event in S.fx (ev.def, ev.hits, ev.dmg, ev.left, ev.fell), which main.js
// hands over with resolve(). When the defense was rolled on the big screen instead, the same event throws the dice by
// itself, so the player still sees their roll.
import { esc, HERO_META, OPT, S } from "../board/core.js";
import { die, faceSvg, hearts, heroArt, medal, monsterArt } from "./art.js";
import { DiceTray, diceSound } from "./dice3d.js";

const RED = "#e04a4a";
const ARRIVE_MS = 260;          // between the monster's skulls dropping in
const BACK_MS = 6500;           // the outcome stays up this long, then the hero comes back
const wait = ms => new Promise(r => setTimeout(r, ms));
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;
const buzz = ms => { if (navigator.vibrate) { try { navigator.vibrate(ms); } catch (e) { /* fine */ } } };

function theMonster(m) {
  if (!m) return "a monster";
  if (m.name) return m.titled ? `the ${m.name}` : m.name;
  return `the ${monsterArt(m).name}`;
}

class DefendThrow {
  // hid: the hero attacked; att: the pending attack {id, mid, hits} (or, replaying a defense rolled elsewhere, the
  // server's event). send(pid): sends the defense, resolves to true when the server took it. onDone(): back to the hero.
  constructor(app, hid, att, { send, onDone, replay = null }) {
    this.app = app; this.hid = hid; this.pid = att.id || att.pid; this.send = send; this.onDone = onDone;
    const mon = replay ? replay.a : (S.monsters || {})[att.mid];
    this.mon = mon ? { t: mon.t, name: mon.name, titled: mon.titled } : null;
    this.hits = replay ? replay.hits : att.hits;
    const h = S.heroes[hid];
    this.n = replay ? (replay.def || []).length : ((OPT().defendDice || {})[this.pid] ?? h.defend);
    this.body = replay ? Math.min(h.maxBody, (replay.left ?? h.body) + (replay.dmg || 0)) : h.body;
    this.maxBody = h.maxBody;
    this.state = "arriving";      // arriving -> ready -> held -> sending -> throwing -> outcome -> done
    this.ev = null;
    this.flick = { vx: 0, vy: 0 };
    this.build();
    this.tray = new DiceTray(this.$(".tray"), this.n > 3 ? 64 : 74);
    this.tray.hold(this.n);
    this.listen();
    // Once the skulls are in: throw at once if the roll is already known (a replay, or the big screen defended while
    // they dropped in), else wait for the player.
    this.arrive().then(() => {
      const ev = this.ev || replay;
      this.ev = null;
      if (ev) this.resolve(ev);
      else if (this.state === "arriving") this.setState("waiting");
    });
  }

  $(sel) { return this.app.querySelector(sel); }
  get done() { return this.state === "done"; }

  build() {
    const who = theMonster(this.mon), hm = HERO_META[this.hid] || {};
    this.app.innerHTML = `<section class="screen defend live" data-pid="${esc(this.pid)}">
      <header class="foe">${medal(monsterArt(this.mon), 52, { ring: RED, glow: "rgba(224,74,74,.5)" })}
        <div class="who"><b>${esc(cap(who))} attacks you</b><small>${this.hits ? `It rolled ${this.hits} skull${this.hits === 1 ? "" : "s"}` : "It rolled no skulls"}</small></div>
        <div class="foedice" aria-label="${this.hits} skulls"></div></header>
      <div class="tray" aria-label="Your Defend dice"><div class="trayhint"></div><div class="pop" aria-live="polite"></div></div>
      <footer class="me">${medal(heroArt(this.hid), 46)}<div class="who"><b>${esc(hm.label || this.hid)}</b><div class="row hearts">${hearts(this.body, this.maxBody, 20)}</div></div>
        <button type="button" class="btn brass rollbtn" data-act="defend" data-pid="${esc(this.pid)}" disabled>Roll</button></footer>
    </section>`;
    this.hint("");
  }

  hint(text) { const el = this.$(".trayhint"); if (el) { el.textContent = text; el.style.opacity = text ? "1" : "0"; } }

  setState(s) {
    this.state = s;
    const roll = this.$(".rollbtn");
    const who = cap(theMonster(this.mon));
    if (s === "arriving") this.hint(`${who} strikes…`);
    if (s === "waiting") this.hint("");
    if (s === "ready") this.hint(`Hold your ${this.n} Defend ${this.n === 1 ? "die" : "dice"}, then flick ${this.n === 1 ? "it" : "them"} up`);
    if (s === "held") this.hint("");
    if (roll) {
      roll.disabled = s !== "ready";
      roll.hidden = s === "throwing" || s === "outcome" || s === "done";
      roll.textContent = `Roll ${this.n}`;
    }
  }

  // The monster's skulls drop in one by one (what it rolled), with a clack each.
  async arrive() {
    this.setState("arriving");
    const box = this.$(".foedice");
    for (let i = 0; i < this.hits; i++) {
      await wait(ARRIVE_MS);
      if (!box.isConnected) return;
      box.insertAdjacentHTML("beforeend", die("skull", 38, { mark: RED }).replace('class="die', 'class="die in'));
      diceSound("clack", 0.7);
    }
  }

  // main.js: the Defend dice wake (the big screen has played the blow).
  setReady(ready) {
    if (ready && this.state === "waiting") this.setState("ready");
  }

  listen() {
    const el = this.$(".tray");
    const at = e => { const r = el.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
    el.addEventListener("pointerdown", e => {
      if (this.state !== "ready") return;
      el.setPointerCapture(e.pointerId);
      this.setState("held");
      this.tray.grab(...at(e));
    });
    el.addEventListener("pointermove", e => { if (this.state === "held") this.tray.move(...at(e)); });
    const letGo = () => { if (this.state === "held") this.go(this.tray.flick()); };
    el.addEventListener("pointerup", letGo);
    el.addEventListener("pointercancel", letGo);
  }

  // Let go (or the Roll button): send the defense; the dice keep rattling in the hand until the server's roll is back.
  async go(flick = { vx: 0, vy: -1300 }) {
    if (this.state !== "held" && this.state !== "ready") return;
    this.flick = flick;
    this.state = "sending";
    const ok = await this.send(this.pid);
    if (!ok && this.state === "sending") { this.tray.hold(this.n); this.setState("ready"); }
  }

  // The server's "defend" event for this attack (main.js, from S.fx): throw the dice onto its roll.
  async resolve(ev) {
    if (this.state === "arriving") { this.ev = ev; return; }    // thrown once the skulls are in (the constructor)
    if (this.thrown || this.state === "done") return;
    this.thrown = true;
    this.setState("throwing");
    const landed = await this.tray.throw(ev.def || [], this.flick);
    await this.outcome(landed, ev);
  }

  // What the dice did. White shields knock out skulls; whatever else the server let off (ev.hits - ev.dmg beyond the
  // shields) just fades; the skulls left strike, one Body each (ev.dmg, the server's count).
  async outcome(landed, ev) {
    this.state = "outcome";
    await wait(280);
    const skulls = [...this.$(".foedice").children];
    const blocked = Math.max(0, (ev.hits || 0) - (ev.dmg || 0));
    let used = 0;
    for (const d of landed) if (d.face !== "white") d.el.classList.add("dim");
    for (const d of landed.filter(x => x.face === "white")) {
      d.el.classList.add("glow-shield");
      const target = skulls[used];
      if (!target || used >= blocked) continue;
      await this.fly("white", d.el, target);
      target.classList.add("broken");
      diceSound("clang"); buzz(20);
      used++;
      await wait(160);
    }
    for (; used < blocked && used < skulls.length; used++) skulls[used].classList.add("broken");
    let body = this.body;
    for (let i = 0; i < (ev.dmg || 0); i++) {
      const s = skulls[blocked + i];
      if (s) { s.classList.add("strike"); await wait(140); await this.fly("skull", s, this.$(".hearts"), 420); }
      body = Math.max(0, body - 1);
      this.$(".hearts").innerHTML = hearts(body, this.maxBody, 20, i + 1);
      diceSound("hit"); buzz(60);
      const tray = this.$(".tray"); tray.classList.remove("shake"); void tray.offsetWidth; tray.classList.add("shake");
      await wait(120);
    }
    const pop = this.$(".pop");
    if (ev.fell) pop.innerHTML = `<div class="big">Fallen!</div><div class="small">Only healing magic can save you now</div>`;
    else if (ev.dmg) pop.innerHTML = `<div class="big">-${ev.dmg}</div><div class="small">BODY</div>`;
    else { pop.innerHTML = `<div class="big">Blocked!</div><div class="small">${ev.hits ? `${blocked} of ${ev.hits} skull${ev.hits === 1 ? "" : "s"}` : "No skulls"}</div>`; diceSound("block"); }
    pop.className = `pop on ${ev.dmg ? "hurt" : "safe"}`;
    this.$(".me").insertAdjacentHTML("beforeend", `<button type="button" class="btn stone backbtn" data-act="back">Back</button>`);
    this.backTimer = setTimeout(() => this.finish(), BACK_MS);
  }

  // A shield or a skull flying from one element to another, over everything (#fly).
  fly(face, fromEl, toEl, ms = 380) {
    const layer = document.getElementById("fly");
    if (!layer || !fromEl.isConnected || !toEl.isConnected) return Promise.resolve();
    const c = el => { const r = el.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; };
    const a = c(fromEl), b = c(toEl);
    const t = document.createElement("div");
    t.className = `tok ${face === "white" ? "shield" : "skull"}`;
    t.innerHTML = faceSvg(face, 22);
    layer.appendChild(t);
    const anim = t.animate([
      { transform: `translate(${a.x - 17}px, ${a.y - 17}px) scale(.6)` },
      { transform: `translate(${(a.x + b.x) / 2 - 17}px, ${Math.min(a.y, b.y) - 60}px) scale(1.25)`, offset: 0.5 },
      { transform: `translate(${b.x - 17}px, ${b.y - 17}px) scale(.9)` }], { duration: ms, easing: "ease-in-out" });
    return anim.finished.then(() => t.remove(), () => t.remove());
  }

  finish() {
    if (this.state === "done") return;
    clearTimeout(this.backTimer);
    this.destroy();
    this.state = "done";
    this.onDone();
  }

  destroy() {
    clearTimeout(this.backTimer);
    if (this.tray) this.tray.clear();
    const layer = document.getElementById("fly");
    if (layer) layer.innerHTML = "";
  }
}

export { DefendThrow };
