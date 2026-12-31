// board/view.js: Drawing: the dice tray, the board (squares, furniture, traps, doors, figures, the move highlights
// from S.options) and the side panel with the action buttons.
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { openAsk } from "./ask.js";
import { endQuest } from "./ending.js";
import { $, allyMeta, CS, esc, escortedBy, exploredSet, FURN_LABEL, fxChips, H, hasFx, HERO_META, isWallEdge, K, knownTraps, MON_META, monsterName, parseDoor, peek, reg, requestRender, rockSet, S, send, shownHero, shownLog, shownMonsters, T, theFig, theHero, TOPT, TRAP_NAME, ui, W } from "./core.js";
import { KEYS, markKey } from "./keys.js";
import { aliveOrder, attack, endTurn, moveAlly, moveHero, openDoor, request, rollMove, undoMove } from "./turn.js";
import { closeHero, openHero, openHeroId } from "./hero.js";
import { openSpells } from "./spells.js";
import { aimLayer, aimList, aimWords, chooseAim, numberBadge } from "./aim.js";
import { renderAimBar } from "./target.js";
import { heroFxActive, lungeOf, pendingReady, showAttack } from "./fx.js";
import { actionIcon, renderZargonCard, sweepBanner } from "./hud.js";
import { statHtml, STAT } from "./stats.js";
import { pointedIds, renderMonsters } from "./monsters.js";
import { phoneBadge } from "./phones.js";
import { throwDice } from "./diceroll.js";
import { sfx } from "./sfx.js";

// ---------- Rendering ----------
const svgNS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent, text) {
  const e = document.createElementNS(svgNS, tag);
  for (const [k,v] of Object.entries(attrs||{})) e.setAttribute(k, v);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
function shieldSvg(fill, stroke) {
  return `<svg viewBox="0 0 24 24"><path d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5z" fill="${fill}" stroke="${stroke}" stroke-width="1.6"/></svg>`;
}
function faceHtml(f, hl) {
  const cls = "die" + (hl ? " hit" : "");
  if (f === "skull") return `<span class="${cls}" title="Skull">&#9760;</span>`;
  if (f === "white") return `<span class="${cls}" title="White shield">${shieldSvg("#fff","#222")}</span>`;
  return `<span class="${cls}" title="Black shield">${shieldSvg("#1b1b1b","#1b1b1b")}</span>`;
}
function renderDice() {
  const d = S && S.dice, box = $("dice");
  if (d && d.fx && ui.heldDice) return;        // a spell's resist roll: not before its dice are thrown (fx.js playSpell)
  box.classList.toggle("empty", !d);           // the 3D HUD hides the tray until the first roll
  // In the 3D HUD the battle panel (fx.js) rolls and shows combat dice, so the tray keeps to movement rolls: a
  // combat roll there would give the result away before the panel's dice land. The exception is a Potion of
  // Battle roll waiting for Reroll or Keep, which only the tray shows.
  box.classList.toggle("combat", !!(d && d.combat) && !(S.turn && S.turn.attackRoll));
  if (!d) {
    box.innerHTML = `<span class="label">No roll yet</span><div class="faces"></div>`;
    lastDiceSig = null;          // seen: the first roll after this is new and gets thrown (it used to go silent)
    return;
  }
  let faces = "";
  if (d.red) faces = d.red.map(n => `<span class="die red">${n}</span>`).join("");
  if (d.combat) faces = d.combat.map(f => faceHtml(f, f===d.mark)).join("");
  if (d.vs && d.vs.length) faces += `<span style="align-self:center;color:var(--ink-dim)">vs</span>` + d.vs.map(f => faceHtml(f, f===d.vsMark)).join("");
  box.innerHTML = `<span class="label">${esc(d.label)}</span><div class="faces">${faces}</div>`;
  requestAnimationFrame(() => placeTray(box, d.hero));
  const sig = JSON.stringify(d);
  // A new red roll (movement, an ally's move, a resist roll) is thrown across the middle of the screen with its
  // own sounds (diceroll.js); combat dice tumble in the battle panel (fx.js). A spell's resist roll (d.fx) is
  // thrown by the spell's animation instead, after its card is closed (fx.js playSpell).
  if (lastDiceSig !== undefined && sig !== lastDiceSig && d.red && !d.fx) throwDice(d.red);
  if (lastDiceSig !== undefined && sig !== lastDiceSig && !d.fx && !reduceMotion()) {
    box.querySelectorAll(".die").forEach((die, i) => {
      const fin = die.innerHTML, red = die.classList.contains("red");
      die.classList.add("tumble");
      const iv = setInterval(() => { die.innerHTML = red ? String(1 + Math.floor(Math.random()*6)) : faceInner(FACES[Math.floor(Math.random()*6)]); }, 70);
      setTimeout(() => { clearInterval(iv); die.innerHTML = fin; die.classList.remove("tumble"); die.classList.add("landed"); }, T(420 + i*90));
    });
  }
  lastDiceSig = sig;
}
let lastDiceSig;
// In 3D the tray floats beside the hero rail: level with the card of the hero who rolled (game/state.dice.hero;
// Dave, 12 Dec 2026), so it is plain whose roll it is, and it stays there when the turn passes. A roll by no hero
// (a monster resisting a spell) goes back to the top.
function placeTray(box, hid) {
  if (!document.body.classList.contains("is3d")) { box.style.top = ""; return; }
  const card = hid && document.querySelector(`.hero[data-hero="${hid}"]`);
  if (!card) { box.style.top = ""; return; }
  // The 3D HUD's tray is position: fixed (no offsetParent), so its top is measured from the window.
  const parent = box.offsetParent;
  const top = card.getBoundingClientRect().top - (parent ? parent.getBoundingClientRect().top : 0);
  // A narrow window (board.css, 1100px) puts the banner beside the rail as well: keep the tray under it.
  const floor = innerWidth <= 1100 ? Math.round($("banner").getBoundingClientRect().bottom) + 8 : 12;
  box.style.top = Math.max(floor, Math.round(top)) + "px";
}
// The window changing size can move the banner (board.css, 1100px): place the tray again.
window.addEventListener("resize", () => { if (S && S.dice) placeTray($("dice"), S.dice.hero); });
const FACES = ["skull","skull","skull","white","white","black"];
function faceInner(f) { return f === "skull" ? "&#9760;" : f === "white" ? shieldSvg("#fff","#222") : shieldSvg("#1b1b1b","#1b1b1b"); }
const reduceMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };


function renderBoard() {
  const svg = $("board"); svg.innerHTML = "";
  svg.setAttribute("viewBox", `0 0 ${W*CS} ${H*CS}`);
  const g = el("g", {}, svg);
  const rock = rockSet();
  const myTurn = S && S.phase === "heroes" && S.turn && !ui.busy && !ui.aim;     // choosing a target: no moves
  // floor
  for (let y=0; y<H; y++) for (let x=0; x<W; x++) {
    const r = reg(x,y);
    let fill = r ? "#e8dbbd" : "#b3ac9f";
    if (peek() && rock.has(K(x,y))) fill = "#6b5560";
    el("rect", { x:x*CS, y:y*CS, width:CS, height:CS, fill, stroke:"#00000022", "stroke-width":1 }, g);
  }
  // stairs
  const stairs = S.board && S.board.stairs;
  if (stairs) {
    const sx = stairs.x*CS, sy = stairs.y*CS;
    el("rect", { x:sx+2, y:sy+2, width:CS*2-4, height:CS*2-4, fill:"#8a7f70", stroke:"#3a2f28", "stroke-width":2 }, g);
    for (let i=1; i<6; i++) el("line", { x1:sx+4, y1:sy+i*CS*2/6, x2:sx+CS*2-4, y2:sy+i*CS*2/6, stroke:"#3a2f28", "stroke-width":2 }, g);
  }
  // reachable highlight (S.options.turn.move / .ally, from the server)
  const to = myTurn ? TOPT() : null;
  const escorted = to && to.ally ? (S.allies || {})[to.ally.id] : null;
  if (escorted) {
    for (const k of to.ally.ends) {
      const [x,y] = k.split(",").map(Number);
      const r = el("rect", { x:x*CS+3, y:y*CS+3, width:CS-6, height:CS-6, rx:5, fill:"#d1a84c55", stroke:"#d1a84c", "stroke-width":1.5, class:"cell-hot ally-reach" }, g);
      r.addEventListener("click", () => moveAlly(escorted, k));
    }
  } else if (to && to.move) {
    for (const k of to.move.ends) {
      const [x,y] = k.split(",").map(Number);
      const r = el("rect", { x:x*CS+3, y:y*CS+3, width:CS-6, height:CS-6, rx:5, fill:"#d1a84c55", stroke:"#d1a84c", "stroke-width":1.5, class:"cell-hot" }, g);
      r.addEventListener("click", () => moveHero(k));
    }
  }
  // furniture
  const furn = Object.values(S.furniture||{});
  const hidF = [];   // the #zargon peek view no longer gets hidden furniture (the quest map stays on the server)
  for (const [list, ghost] of [[furn,false],[hidF,true]]) for (const f of list) {
    const gg = el("g", { opacity: ghost ? .35 : 1 }, g);
    el("rect", { x:f.x*CS+4, y:f.y*CS+4, width:f.w*CS-8, height:f.h*CS-8, rx:4, fill: f.t==="chest" ? "#8b5a2b" : "#6e5a4b", stroke:"#2b211b", "stroke-width":2, "stroke-dasharray": ghost ? "5 4" : "" }, gg);
    const lbl = FURN_LABEL[f.t];
    const tall = f.h > f.w, room = (tall ? f.h : f.w) * CS - 10;
    const fs = Math.max(7, Math.min(12, room / (lbl.length * 0.56)));
    const tx = (f.x+f.w/2)*CS, ty = (f.y+f.h/2)*CS;
    el("text", { x:tx, y:ty+fs*0.35, "text-anchor":"middle", "font-size": fs.toFixed(1), fill:"#f2ebdb", "font-weight":700, transform: tall ? `rotate(-90 ${tx} ${ty})` : "" }, gg, lbl);
  }
  // blocked squares
  const blk = Object.values(S.blocked||{});
  const hidB = [];
  for (const [list, ghost] of [[blk,false],[hidB,true]]) for (const b of list) {
    const gg = el("g", { opacity: ghost ? .35 : 1 }, g);
    el("rect", { x:b.x*CS+1, y:b.y*CS+1, width:CS-2, height:CS-2, fill:"#4a4040", stroke:"#1e1818", "stroke-width":2 }, gg);
    el("path", { d:`M${b.x*CS+6} ${b.y*CS+6} L${b.x*CS+CS-6} ${b.y*CS+CS-6} M${b.x*CS+CS-6} ${b.y*CS+6} L${b.x*CS+6} ${b.y*CS+CS-6}`, stroke:"#9b8f8f", "stroke-width":3 }, gg);
  }
  // Quest 10's mine entrance (S.mine, set when a hero first enters its room): a dark shaft in a timber frame with
  // gold glittering at its lip. A marker only: heroes may stand on it.
  if (S.mine && S.mine.x != null) {
    const x = S.mine.x*CS, y = S.mine.y*CS;
    const gg = el("g", { "pointer-events": "none" }, g);
    el("rect", { x:x+3, y:y+3, width:CS-6, height:CS-6, rx:2, fill:"#120c08", stroke:"#7a5230", "stroke-width":4 }, gg);
    el("rect", { x:x+9, y:y+9, width:CS-18, height:CS-18, fill:"#000", opacity:.6 }, gg);
    for (const [cx,cy] of [[.3,.72],[.45,.78],[.6,.7],[.38,.62],[.53,.6]])
      el("circle", { cx:x+cx*CS, cy:y+cy*CS, r:CS*.08, fill:"#e8c25a", stroke:"#7a5a1a", "stroke-width":1 }, gg);
    el("title", {}, gg, "The entrance to the mine");
  }
  // traps the heroes know about (S.traps). Found: dashed outline; sprung pit: the hole; rubble: fallen stone.
  for (const t of knownTraps()) {
    const x = t.x*CS, y = t.y*CS;
    const gg = el("g", { "pointer-events": "none" }, g);
    if (t.kind === "chest") {
      el("circle", { cx:x+CS-9, cy:y+9, r:8, fill:"#c2410c", stroke:"#2b1a0e", "stroke-width":1.5 }, gg);
      el("text", { x:x+CS-9, y:y+13, "text-anchor":"middle", "font-size":12, "font-weight":800, fill:"#fff" }, gg, "!");
    } else if (t.kind === "pit" && t.sprung) {
      el("rect", { x:x+3, y:y+3, width:CS-6, height:CS-6, rx:4, fill:"#1c1512", stroke:"#5b3a26", "stroke-width":3 }, gg);
      el("rect", { x:x+9, y:y+9, width:CS-18, height:CS-18, rx:3, fill:"#000", opacity:.55 }, gg);
    } else if (t.kind === "block" && t.sprung) {
      el("rect", { x:x+1, y:y+1, width:CS-2, height:CS-2, fill:"#6b625a", stroke:"#2a2420", "stroke-width":2 }, gg);
      for (const [cx,cy,r] of [[.3,.32,.17],[.68,.3,.14],[.45,.66,.2],[.75,.72,.12]])
        el("circle", { cx:x+cx*CS, cy:y+cy*CS, r:r*CS, fill:"#8d8378", stroke:"#3a322c", "stroke-width":1.5 }, gg);
    } else {
      el("rect", { x:x+4, y:y+4, width:CS-8, height:CS-8, rx:4, fill:"#c2410c22", stroke:"#c2410c", "stroke-width":2, "stroke-dasharray":"5 3" }, gg);
      el("text", { x:x+CS/2, y:y+CS/2+5, "text-anchor":"middle", "font-size":14, "font-weight":800, fill:"#c2410c" }, gg,
        t.kind === "pit" ? "PIT" : t.kind === "spear" ? "\u2191" : "\u25bc");
    }
    el("title", {}, gg, (t.sprung ? "Sprung " : "Found: ") + TRAP_NAME[t.kind]);
  }
  // Quest 13's loose ceiling, where a hero has stepped (S.looseCeiling): cracks and a few fallen stones on the
  // floor (not the falling-block tile, which the book never places), so the heroes can steer round it.
  for (const k of S.looseCeiling || []) {
    const [lx, ly] = k.split(",").map(Number), x = lx*CS, y = ly*CS;
    const gg = el("g", { "pointer-events": "none" }, g);
    el("path", { d: `M${x+CS*.18} ${y+CS*.22} L${x+CS*.42} ${y+CS*.45} L${x+CS*.36} ${y+CS*.7} M${x+CS*.42} ${y+CS*.45} L${x+CS*.78} ${y+CS*.38}`,
      stroke: "#3a322c", "stroke-width": 1.6, fill: "none", opacity: .8 }, gg);
    for (const [cx, cy, r] of [[.66,.68,.07],[.28,.78,.05],[.74,.22,.05],[.52,.58,.04]])
      el("circle", { cx: x+cx*CS, cy: y+cy*CS, r: r*CS, fill: "#8d8378", stroke: "#3a322c", "stroke-width": 1 }, gg);
    el("title", {}, gg, "Loose ceiling: roll 1 red die on stepping here (4 to 6 costs 1 Body; only a 6 with a helmet)");
  }
  for (const j of (to && to.jumps) || []) {
    const [lx,ly] = j.to;
    const r = el("rect", { x:lx*CS+5, y:ly*CS+5, width:CS-10, height:CS-10, rx:5, fill:"#4f7fd955", stroke:"#4f7fd9", "stroke-width":2, "stroke-dasharray":"4 3", class:"cell-hot" }, g);
    el("title", {}, r, `Jump the ${TRAP_NAME[(S.traps[K(j.trap[0], j.trap[1])] || {}).kind] || "trap"} to here (2 moves, fails on a skull)`);
    r.addEventListener("click", () => { if (!ui.busy) send("jump", { hero: S.active, trap: j.trap, to: j.to }); });
  }
  // walls
  const wallPath = [];
  for (let y=0; y<H; y++) for (let x=0; x<=W; x++) if (isWallEdge("V",x,y)) wallPath.push(`M${x*CS} ${y*CS}V${(y+1)*CS}`);
  for (let y=0; y<=H; y++) for (let x=0; x<W; x++) if (isWallEdge("H",x,y)) wallPath.push(`M${x*CS} ${y*CS}H${(x+1)*CS}`);
  el("path", { d: wallPath.join(""), stroke:"#7e1d2a", "stroke-width":5, "stroke-linecap":"square", fill:"none" }, g);
  // fog of war over everything unexplored (walls included); known doors, figures and reach highlights on top
  const known = exploredSet();
  if (known) {
    const fog = [];
    // Each square overlaps its neighbours by 1px (no seams); on the board's outer edge it reaches 4px further
    // to hide the outer wall's stroke, without eating into the walls of explored rooms inside.
    for (let y=0; y<H; y++) for (let x=0; x<W; x++) if (!known.has(K(x,y))) {
      const x0 = x*CS - (x === 0 ? 4 : 1), y0 = y*CS - (y === 0 ? 4 : 1);
      const x1 = (x+1)*CS + (x === W-1 ? 4 : 1), y1 = (y+1)*CS + (y === H-1 ? 4 : 1);
      fog.push(`M${x0} ${y0}H${x1}V${y1}H${x0}z`);
    }
    if (fog.length) el("path", { d: fog.join(""), fill: "#15110f", class: "fog", "pointer-events": "none" }, g);
  }
  // doors
  // Only doors the heroes know about are in S.doors; the key says where each one is. A found secret door
  // (S.secretFound) is grey stone instead of wood.
  const secretFound = new Set(S.secretFound || []);
  for (const d of Object.keys(S.doors || {}).map(parseDoor)) {
    const st = S.doors[d.key];
    const vert = d.d === "V";
    const cx = vert ? d.x*CS : (d.x+.5)*CS, cy = vert ? (d.y+.5)*CS : d.y*CS;
    const w = vert ? 12 : 26, hgt = vert ? 26 : 12;
    const gg = el("g", { opacity: st ? 1 : .35 }, g);
    if (st === "open") {
      el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, fill:"#e8dbbd", stroke:"none" }, gg);
      el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, fill:"none", stroke:"#8b5a2b", "stroke-width":2, "stroke-dasharray":"3 3" }, gg);
      if (secretFound.has(d.key)) el("title", {}, gg, "A secret door, found and open");
    } else {
      const canOpen = !!to && st === "closed" && (to.doors || []).includes(d.key);
      const r = el("rect", { x:cx-w/2, y:cy-hgt/2, width:w, height:hgt, rx:2, fill: canOpen ? "#d1a84c" : secretFound.has(d.key) ? "#8d867e" : "#8b5a2b", stroke:"#2b1a0e", "stroke-width":2, class: canOpen ? "cell-hot" : "" }, gg);
      if (canOpen) { r.addEventListener("click", () => openDoor(d.key)); el("title", {}, r, "Open this door"); }
    }
  }
  // fallen heroes: tipped-over token with a skull badge (cosmetic only, does not block movement)
  for (const id of S.order) {
    const hh = shownHero(id); if (!hh || hh.alive || hh.escaped) continue;    // an escaped hero has left the board
    const cx = (hh.x+.5)*CS, cy = (hh.y+.5)*CS;
    const f = heroFxActive(id, "fall");
    const gg = el("g", { "pointer-events": "none" }, g);
    if (f) el("circle", { cx, cy, r:15, class:"fx-ring red", style:`animation-delay:-${f}ms` }, gg);
    el("ellipse", { cx, cy:cy+5, rx:17, ry:7, fill:"rgba(40,20,20,.28)" }, gg);
    const tok = el("g", { class: "htok " + (f ? "falling" : "lying"), style: f ? `animation-delay:-${f}ms` : "" }, gg);
    el("circle", { cx, cy, r:15, fill: HERO_META[id].color, stroke:"#4a4252", "stroke-width":2.5, opacity:.72 }, tok);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff", opacity:.9 }, tok, HERO_META[id].init);
    el("circle", { cx:cx+12, cy:cy-10, r:8, fill:"#2a0f12", stroke:"#e0483f", "stroke-width":1.5 }, gg);
    el("text", { x:cx+12, y:cy-6, "text-anchor":"middle", "font-size":11, fill:"#f2ebdb" }, gg, "\u2620");
    el("title", {}, gg, `${HERO_META[id].label} has fallen here`);
  }
  // monsters
  const mons = Object.values(shownMonsters());
  const hidM = [];
  const near = new Set((to && to.near) || []), pointed = new Set(pointedIds());
  const canStrike = S.turn && (!S.turn.actionDone || (to && to.again));   // a second attack (Orc's Bane) rings too
  for (const [list, ghost] of [[mons,false],[hidM,true]]) for (const m of list) {
    const adj = !ghost && near.has(m.id);
    const gg = el("g", { opacity: ghost ? .4 : 1, class: (!ghost) ? "cell-hot" : "" }, g);
    const lu = !ghost && lungeOf("m:" + m.id);
    if (lu) { gg.classList.add("lunge"); gg.setAttribute("style", `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms`); }
    const cx = (m.x+.5)*CS, cy = (m.y+.5)*CS;
    el("circle", { cx, cy, r:16, fill: m.name ? "#1f4d2c" : "#2f6a3c", stroke: ui.selected===m.id ? "#d1a84c" : (adj && canStrike ? "#e0483f" : "#0f2416"), "stroke-width": ui.selected===m.id || (adj && canStrike) ? 4 : 2.5, "stroke-dasharray": ghost ? "4 3" : "" }, gg);
    el("text", { x:cx, y:cy+5, "text-anchor":"middle", "font-size":13, "font-weight":700, fill:"#f2ebdb" }, gg, MON_META[m.t][1]);
    if (!ghost && m.maxBody > 1) for (let i=0; i<m.maxBody; i++)
      el("rect", { x:cx-(m.maxBody*7)/2+i*7, y:cy+12, width:5, height:5, fill: i < m.body ? "#6fae6a" : "#4b3f3f" }, gg);
    if (m.name) el("text", { x:cx, y:cy-19, "text-anchor":"middle", "font-size":11, "font-weight":700, fill:"#1f4d2c" }, gg, m.name);
    const asleep = hasFx(m, "sleep"), skips = m.skipRound != null && m.skipRound === S.round;
    if (!ghost && m.n) gg.insertAdjacentHTML("beforeend", numberBadge(cx, cy, m.n));      // "Goblin 2"
    if (asleep || skips) el("text", { x:m.n ? cx-14 : cx+14, y:cy-10, "text-anchor":"middle", "font-size":12, "font-weight":800, fill:"#86a3e0" }, gg, asleep ? "Zz" : "~");
    if (pointed.has(m.id)) el("path", { d:`M${cx-9} ${cy-31}h18l-9 13z`, fill:"#e7c573", stroke:"#000", "stroke-width":1.5, class:"mon-mark" }, gg);
    if (!ghost) gg.addEventListener("click", () => { ui.selected = ui.selected===m.id ? null : m.id; requestRender(); });
    el("title", {}, gg, `${monsterName(m)}  Move ${m.move} · Attack ${m.attack} · Defend ${m.defend} · Body ${m.body ?? m.maxBody}${asleep ? " · ASLEEP" : ""}${skips ? " · misses its next turn" : ""}`);
  }
  // allies (Sir Ragnar): a knight's token with Body pips; a fallen ally lies with a skull badge
  for (const a of Object.values(S.allies || {})) {
    const am = allyMeta(a), cx = (a.x+.5)*CS, cy = (a.y+.5)*CS;
    const gg = el("g", { class: "ally", "data-ally": a.id }, g);
    const lu = lungeOf("a:" + a.id);
    if (lu) { gg.classList.add("lunge"); gg.setAttribute("style", `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms`); }
    if (a.alive === false) {
      el("ellipse", { cx, cy:cy+5, rx:17, ry:7, fill:"rgba(40,20,20,.28)" }, gg);
      el("circle", { cx, cy, r:15, fill: am.color, stroke:"#4a4252", "stroke-width":2.5, opacity:.6 }, gg);
      el("text", { x:cx+12, y:cy-6, "text-anchor":"middle", "font-size":11, fill:"#f2ebdb" }, gg, "\u2620");
      el("title", {}, gg, `${am.label} has fallen here`);
      continue;
    }
    if (escorted && escorted.id === a.id) el("circle", { cx, cy, r:19, fill:"none", stroke:"#d1a84c", "stroke-width":3 }, gg);
    el("rect", { x:cx-15, y:cy-15, width:30, height:30, rx:7, fill: am.color, stroke:"#f2ebdb", "stroke-width":2 }, gg);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff" }, gg, am.init);
    for (let i=0; i<a.maxBody; i++)
      el("rect", { x:cx-(a.maxBody*7)/2+i*7, y:cy+12, width:5, height:5, fill: i < a.body ? "#6fae6a" : "#4b3f3f" }, gg);
    const esc_ = a.escort && HERO_META[a.escort] ? ` · moved by ${theHero(a.escort)}` : "";
    el("title", {}, gg, `${am.label}  Body ${a.body}/${a.maxBody} · Defend ${a.defend} · cannot attack${esc_}${a.safe ? " · on the stairway" : ""}`);
  }
  // heroes (offset when sharing the stairs)
  const placed = {}, at = {};          // at: where each is drawn, for the target rings
  for (const id of S.order) {
    const hh = shownHero(id); if (!hh.alive) continue;
    const k = K(hh.x,hh.y); const n = placed[k] = (placed[k]||0) + 1;
    const off = n > 1 ? [[0,0],[8,-8],[-8,8],[8,8]][n-1] : [0,0];
    const cx = (hh.x+.5)*CS + off[0], cy = (hh.y+.5)*CS + off[1];
    at["h:" + id] = [cx, cy];
    const active = S.active === id;
    const lu = lungeOf("h:" + id);
    const hg = el("g", lu ? { class: "lunge", style: `--lx:${lu.dx}px;--ly:${lu.dy}px;animation-delay:-${lu.ms}ms` } : {}, g);
    if (active) el("circle", { cx, cy, r:19, fill:"none", stroke:"#d1a84c", "stroke-width":3 }, hg);
    const r = heroFxActive(id, "rise");
    if (r) el("circle", { cx, cy, r:15, class:"fx-ring green", style:`animation-delay:-${r}ms` }, hg);
    const tok = el("g", { class: "htok" + (r ? " rising" : ""), style: r ? `animation-delay:-${r}ms` : "" }, hg);
    // A stone statue (Quest 7's purple flask): the token turns grey until the hero comes back to life.
    el("circle", { cx, cy, r:15, fill: hasFx(hh, "stone") ? "#8d8b86" : HERO_META[id].color, stroke:"#f2ebdb", "stroke-width":2 }, tok);
    el("text", { x:cx, y:cy+6, "text-anchor":"middle", "font-size":17, "font-weight":800, fill:"#fff" }, tok, HERO_META[id].init);
  }
  // choosing a spell's target (issue #180): the rest goes dark, and only the targets answer
  const list = ui.aim && aimList(ui.aim);
  if (list) {
    g.insertAdjacentHTML("beforeend", aimLayer(list, ui.aim.chosen, [W*CS, H*CS], "", at));
    g.querySelectorAll("[data-aim]").forEach(x => x.addEventListener("click", () => { chooseAim(ui.aim, x.getAttribute("data-aim")); requestRender(); }));
  }
}

function renderSide() {
  $("qname").textContent = S && S.board ? `Quest ${S.board.quest}: ${S.board.name}` : "HeroQuest";
  const roundText = S ? `Round ${S.round||1}` : "", roundEl = $("round");
  if (roundEl.textContent !== roundText) {
    if (roundEl.textContent) { roundEl.classList.remove("pop"); void roundEl.offsetWidth; roundEl.classList.add("pop"); }   // a new round pops (phase 5)
    roundEl.textContent = roundText;
  }
  // banner
  const b = $("banner");
  const end = S.options && S.options.ending;         // how the quest ends from here (hqgm/rules/ending.py view())
  if (S.questOver && S.phase !== "armory") {
    // The quest can be ended (hqgm.rules.ending): the goal is done and everyone is home, or every hero fell.
    const won = S.questOver.outcome === "won";
    b.className = won ? "banner" : "banner zargon";
    b.innerHTML = `<div class="eyebrow">${won ? "The quest is won" : "The quest is lost"}</div><div class="who">${won ? "Quest complete!" : "All is lost"}</div><div class="what">${esc(S.questOver.why.replace(/^./, c => c.toUpperCase()).replace(/\.$/, ""))}. ${end && end.soon ? "Zargon closes the book on this quest…" : "End the quest when you are ready."}</div>`;
  } else if (S.phase === "heroes") {
    const hm = HERO_META[S.active];
    b.className = "banner";
    const esc_ = S.turn.allyRoll != null ? escortedBy(S.active) : null;
    let what = esc_ ? (S.turn.allyLeft > 0 ? `Move ${allyMeta(esc_).label}: ${S.turn.allyLeft} square${S.turn.allyLeft===1?"":"s"} left. Click a gold square.` : `${allyMeta(esc_).label} has moved. End the turn.`) :
      !S.turn.moveRoll && !S.turn.actionDone ? "Roll to move, or act first." :
      S.turn.moveLeft > 0 ? `${S.turn.moveLeft} square${S.turn.moveLeft===1?"":"s"} of movement left. Click a gold square.` :
      S.turn.actionDone ? "Action taken. End the turn when ready." : "Movement done. Take an action or end the turn.";
    if (ui.aim) what = ui.aim.kind === "spell" ? `Casting ${ui.aim.name}` : `Using the ${ui.aim.name}`;
    const fresh = (S.round||1) > 1 && S.active === aliveOrder()[0] && !S.turn.moveRoll && !S.turn.actionDone && !S.turn.moved;
    b.innerHTML = `${fresh ? `<div class="eyebrow">Zargon's turn is over · Round ${S.round}</div>` : ""}<div class="who" style="color:${hm.color}">${esc(hm.label)}'s turn</div><div class="what">${esc(what)}</div>`;
  } else if (S.phase === "zargon") {
    b.className = "banner zargon";
    const n = (S.pending||[]).length;
    b.innerHTML = S.zargonDone
      ? `<div class="eyebrow">Monsters have moved</div><div class="who">Zargon's turn: defend!</div><div class="what">Roll defense for the ${n === 1 ? "attack" : n + " attacks"} below. Zargon's turn ends after the last defense.</div>`
      : S.options && S.options.zargonPlays      // the server plays the monsters by itself in a moment (issue #105)
      ? `<div class="eyebrow">His monsters stir</div><div class="who">Zargon's turn</div><div class="what">Zargon is moving his monsters.</div>`
      : `<div class="eyebrow">Waiting for Claude</div><div class="who">Zargon's turn</div><div class="what">Zargon's turn. Type go in Claude. The board updates when the monsters move.</div>`;
  } else if (S.phase === "armory") {
    b.className = "banner";
    b.innerHTML = `<div class="eyebrow">Between quests</div><div class="who">The armory is open</div><div class="what">Spend your gold in the armory, then choose a quest from the quest book (both in the Menu).</div>`;
  } else {
    b.className = "banner zargon";
    b.innerHTML = `<div class="who">Quest over</div><div class="what">Type go in Claude to end the quest, or restart it from the Menu.</div>`;
  }
  sweepBanner();
  // pending defends
  const pend = S.pending || [];
  $("pending").innerHTML = pend.slice(0, 1).map(p => {
    const m = S.monsters[p.mid]; const mn = m ? monsterName(m) : (p.mname || "A monster");
    const hm = { label: theFig(p.hero).replace(/^the /, "") }, ready = pendingReady(p.id), who = theFig(p.hero);
    const more = pend.length > 1 ? `<div class="t" style="opacity:.7;font-size:12px">${pend.length - 1} more attack${pend.length === 2 ? "" : "s"} to come</div>` : "";
    return ready ? `<div class="pending"><div class="t">${esc(mn)} attacks ${esc(who)}: ${p.hits} skull${p.hits===1?"":"s"}.</div>
      <div class="pnote">${hm.label} rolls Defend on the battle panel. <a href="#" data-show="${esc(p.id)}">Show attack</a></div>${more}</div>`
      : `<div class="pending"><div class="t">${esc(mn)} is attacking ${esc(who)}…</div>${more}</div>`;
  }).join("");
  $("pending").querySelectorAll("[data-show]").forEach(a => a.addEventListener("click", ev => { ev.preventDefault(); showAttack(a.dataset.show); }));
  // open requests wait for Claude: spells, questions, and the odd search the server could not finish (kind
  // "ruling"); searches themselves resolve at once. A question with its words is answered by the server when Zargon
  // has a voice (options.zargonAnswers), unless it already got no answer; the others wait for "go".
  const reqs = S.requests || [];
  const REQ_LABEL = { treasure: "searches for treasure", secret: "searches for secret doors", traps: "searches for traps", spell: "wants to cast a spell", other: "asks Zargon something", ruling: "waits for Zargon's ruling on a search" };
  $("requests").innerHTML = reqs.length ? `<div class="requests">
      <div class="eyebrow">Waiting for Zargon</div>
      ${reqs.map(r => `<div class="t">${esc((HERO_META[r.hero] || { label: r.hero }).label)} ${r.text ? `asks: ${esc(r.text)}` : `${esc(REQ_LABEL[r.kind] || r.kind)}.`}</div>`).join("")}
      <div class="pnote">${S.options && S.options.zargonAnswers && reqs.every(r => r.text && !r.unanswered) ? "Zargon considers his answer…" : "Type go in Claude."}</div></div>` : "";
  // actions
  // In the 3D HUD the bar shows only what can be done now (a button disabled by the rules gets .na and is hidden),
  // and while an action is on its way (ui.busy) the bar keeps its buttons, greyed, instead of redrawing them all
  // disabled, which would empty it for a moment on every click.
  const is3d = document.body.classList.contains("is3d"), live = $("actions");
  renderAimBar();
  if (ui.aim) {                  // its bar stands in for the buttons; the hint is for the 2D sidebar, away from the bar
    live.innerHTML = "";
    $("hint").textContent = is3d ? "" : aimWords(ui.aim, aimList(ui.aim) || [], "Click").sub;
    return renderHeroCards();
  }
  const freeze = is3d && ui.busy && live.children.length;
  if (freeze) live.querySelectorAll("button").forEach(x => { x.disabled = true; });
  const a = freeze ? document.createElement("div") : live; if (!freeze) a.innerHTML = ""; let hint = "";
  // Between quests (phase "armory") the board shows no buttons: the armory and the quest book are on the title
  // screen, which is up then (board/questbook.js checkQuestBook, board/title.js).
  // ``key``: the shortcut action in board/keys.js (roll, undo, attack, cast, treasure, doors, traps, ask, end).
  const btn = (label, fn, dis, cls, key) => {
    const x = document.createElement("button"); x.type = "button";
    // In 3D the icon sits in a square slot (.sq) and a long label also has a short caption (.cap) under it; the 2D
    // sidebar shows the label alone (board.css). The full label stays in the button for the tooltip and the tests.
    const short = SHORT[label];
    x.innerHTML = `<span class="sq">${actionIcon(label)}</span><span class="lb">${esc(label)}</span>` +
      (short ? `<span class="cap" aria-hidden="true">${esc(short)}</span>` : ""); x.title = label;
    if (short) x.classList.add("has-cap");
    x.addEventListener("pointerdown", () => { if (!x.disabled && is3d) sfx("click", { gain: .5, gap: 60 }); });
    x.disabled = !!dis; if (cls) x.className = cls;
    if (dis && !ui.busy && !/^Rolled /.test(label)) x.classList.add("na");   // not possible now (a roll stays: it shows the number)
    if (key) markKey(x, key);
    x.addEventListener("click", fn); a.appendChild(x); return x;
  };
  // Won or lost: in any phase, beside whatever else can still be done (issue #105, step 3).
  if (end && !end.soon && !pend.length) btn("End the quest", endQuest, ui.busy, "wide primary");
  if (S.phase === "heroes" && !pend.length) {
    const t = S.turn, hh = S.heroes[S.active], to = TOPT() || {};
    const near = (to.near || []).map(id => S.monsters[id]).filter(Boolean);
    let sel = ui.selected && S.monsters[ui.selected];
    if ((!sel || !near.includes(sel)) && near.length === 1) sel = near[0];
    const adj = sel && near.includes(sel);
    if (t.attackRoll) {
      // Potion of Battle: the attack dice are rolled and shown in the tray; the monster has not defended yet.
      const sk = t.attackRoll.atk.filter(f => f === "skull").length;
      btn("Reroll (Potion of Battle)", () => send("finish_attack", { hero: S.active, reroll: true }), ui.busy, "brass wide");
      btn(`Keep the roll (${sk} skull${sk === 1 ? "" : "s"})`, () => send("finish_attack", { hero: S.active, reroll: false }), ui.busy, "primary wide");
      $("hint").textContent = "Drink the Potion of Battle to reroll all your attack dice (the new roll stands), or keep this roll.";
      return renderHeroCards();
    }
    const ally = escortedBy(S.active);
    if (ally && t.allyRoll != null) {
      // The escort's own turn is over (hqgm/rules/allies.py): only the ally's move and End turn are left.
      btn(`Rolled ${t.allyRoll} for ${allyMeta(ally).label}`, () => {}, true, "brass");
      btn("End turn", endTurn, ui.busy || !!t.allyLeaveBlock, "wide primary", "end");
      $("hint").textContent = t.allyLeaveBlock ? `The ceiling is coming down! Click a square next to ${allyMeta(ally).label} to move him clear.`
        : t.allyLeft > 0 ? `Click a gold square to move ${allyMeta(ally).label}. He can pass heroes but not stop on one.` : "";
      return renderHeroCards();
    }
    btn(t.moveRoll ? `Rolled ${t.moveRoll}` : "Roll to move", rollMove, t.moveRoll || (t.actionDone && t.moved) || ui.busy, "brass", "roll");
    btn("Take back move", undoMove, !t.moved || t.actionDone || t.noUndo || ui.busy, "", "undo");
    // One button per way this hero can attack the chosen monster (M7): any weapon they carry next to it,
    // a crossbow or a thrown dagger or handaxe from a distance, or bare hands (1 die) when nothing else
    // reaches. The server checks line of sight and range (hqgm/rules/combat.py).
    const target = (ui.selected && S.monsters[ui.selected]) || sel;
    const opts = target ? attackLabels(hh, target, (to.attacks || {})[target.id] || []) : [];
    if (!opts.length) btn(adj ? `Attack ${monsterName(sel)}` : "Attack", () => attack(sel.id), true, "primary");
    // to.again: the action is taken but the weapon allows one more attack (Orc's Bane against an orc); the
    // options then list only those attacks (hqgm/rules/options.py).
    opts.forEach((o, i) => btn(o.label, () => send("attack", { hero: S.active, monster: target.id, weapon: o.weapon }),
      (t.actionDone && !to.again) || ui.busy, i === 0 ? "primary" : "", i === 0 ? "attack" : ""));
    btn("Cast spell", () => openSpells(), t.actionDone || ui.busy || !to.canCast, "", "cast");
    // Searches the rules forbid right now (a monster in the room or in sight, a room this hero has already
    // searched for treasure) are greyed out, with the server's reason as the tooltip (hqgm/rules/options.py).
    const why = to.searchWhy || {};
    const search = (label, kind, key) => {
      const x = btn(label, () => request(kind), t.actionDone || ui.busy || !!why[kind], "", key);
      if (why[kind]) x.title = `${label}: ${why[kind]} (${KEYS[key].show})`;
    };
    search("Search treasure", "treasure", "treasure");
    search("Search doors", "secret", "doors");
    search("Search traps", "traps", "traps");
    btn("Ask Zargon", openAsk, ui.busy, "", "ask");
    // Creeping Grasp: the held hero, or a hero next to them, can spend the action to tear the vines away.
    for (const vid of to.freeVines || [])
      btn(vid === S.active ? "Break free of the vines" : `Free ${theHero(vid)}`, () => send("free_hero", { hero: S.active, target: vid }), t.actionDone || ui.busy, "wide");
    // Quest 4: a chest the heroes may carry, right next to the active hero (picking up is not an action).
    for (const fid of to.pickUp || [])
      btn("Pick up the chest", () => send("pick_up", { hero: S.active, furniture: fid }), ui.busy, "wide");
    // A custom quest's places for items (hqgm/rules/places.py): put a carried item on one, or take it back. No action.
    for (const p of to.placeItem || [])
      for (const item of p.items) btn(`Put the ${item} on ${p.name}`, () => send("place_item", { hero: S.active, furniture: p.furniture, item }), ui.busy, "wide");
    for (const p of to.takeItem || [])
      btn(`Take the ${p.item} from ${p.name}`, () => send("take_item", { hero: S.active, furniture: p.furniture }), ui.busy, "wide");
    // Quest 10 (hqgm/rules/teleport.py): an open door next to the hero teleports them (a step; one door a turn),
    // and the mine's gold can be taken in its room or put down (it vanishes). None of these is an action.
    if (to.throughDoor) btn("Through the door", () => send("through_door", { hero: S.active }), ui.busy, "wide brass");
    if (to.takeGold) btn("Take the gold", () => send("take_gold", { hero: S.active }), ui.busy, "wide");
    if (to.dropGold) btn("Put down the gold", () => send("drop_gold", { hero: S.active }), ui.busy, "wide");
    // Traps (M7): the Dwarf, or a hero with a Tool Kit, disarms a found trap next to them (an action).
    for (const tr of to.disarm || [])
      btn(`Disarm the ${TRAP_NAME[tr.kind]}`, () => send("disarm", { hero: S.active, trap: [tr.x, tr.y] }), ui.busy, "wide");
    if (ally) btn(`Move ${allyMeta(ally).label} (1 red die)`, () => send("ally_roll", { hero: S.active, ally: ally.id }), ui.busy || !!t.leaveBlock, "wide brass");
    btn("End turn", endTurn, ui.busy || !!t.leaveBlock, "wide primary", "end");
    if (ally && !hint) hint = `You escort ${allyMeta(ally).label}: take your own turn first, then roll to move him (that ends your own moves and actions).`;
    if (t.leaveBlock) hint = "The ceiling is coming down! Click a square next to you to scramble clear: that ends your turn.";
    else if ((to.jumps || []).length && !hint) hint = "Blue squares: jump the trap (2 moves, a skull means you fall in).";
    if (hint) { /* a trap hint (above) wins */ }
    else if (to.again && near.length) hint = `${to.again.weapon}: you may attack ${to.again.vs === "orc" ? "an orc" : "a " + to.again.vs} once more.`;
    else if (near.length > 1 && !adj && !t.actionDone) hint = "Several monsters are in reach (red rings). Click the one to attack.";
    else if (ui.selected && S.monsters[ui.selected] && !opts.length) hint = "Move next to a monster to attack it.";
    else if (!target && Object.values(to.attacks || {}).some(l => l.some(o => o.how === "shoot" || o.how === "throw"))) hint = "Click a monster to shoot or throw at it.";
  }
  $("hint").textContent = hint;
  renderHeroCards();
}
// The 3D hotbar's captions for labels too long for a slot (issue #200, phase 3); the tooltip keeps the full label.
const SHORT = { "Search treasure": "Treasure", "Search doors": "Doors", "Search traps": "Traps", "Take back move": "Take back" };
function renderHeroCards() {
  // heroes
  $("heroes").innerHTML = S.order.map(id => {
    const h = shownHero(id), hm = HERO_META[id];        // held as they were while a blow still plays (fx.js)
    const hurt = h.alive && h.body <= Math.max(1, Math.floor(h.maxBody / 3));
    const pt = ui.portraits[id] ? `<img alt="" src="${ui.portraits[id]}">` : `<span class="init">${esc(hm.init)}</span>`;
    return `<button type="button" class="hero${S.active===id && S.phase==="heroes"?" active":""}${openHeroId===id?" peek":""}${h.alive?"":h.escaped?" escaped":" dead"}${hurt?" hurt":""}" data-hero="${id}" aria-label="${esc(hm.label)} details" style="--hc:${hm.color}">
      <div class="pt">${pt}</div>
      <div class="stats">${statHtml("atk", h.attack + (h.bonusAttack || 0), "Attack dice")}${statHtml("def", h.defend, "Defend dice")}${statHtml("body", h.body, `Body ${h.body}/${h.maxBody}`)}${statHtml("mind", h.mind, `Mind ${h.mind}/${h.maxMind}`)}</div>
      <div class="nm">${esc(hm.label)}${phoneBadge(id)}</div>
      ${vitalsHtml(id, h)}
      <div class="top">
        <span class="name"><span class="dot" style="background:${hm.color}"></span>${esc(hm.label)}${h.name ? ` <small class="htype">${esc(hm.type)}</small>` : ""}${h.alive||h.escaped?"":" ✝"}${phoneBadge(id)}</span>
        <span class="gauges">
          <span class="gauge" title="Body ${h.body}/${h.maxBody}">${pie(h.body, h.maxBody, "#6fae6a")}${h.body}</span>
          <span class="gauge" title="Mind ${h.mind}/${h.maxMind}">${pie(h.mind, h.maxMind, "#6f8fd1")}${h.mind}</span>
        </span>
      </div>
      <div class="bottom">
        <span><span class="lbl">Atk</span> <strong>${h.attack}${h.bonusAttack ? `<span style="color:var(--brass)">+${h.bonusAttack}</span>` : ""}</strong><span class="sep">•</span><span class="lbl">Def</span> <strong>${h.defend}</strong></span>
        <span class="more">Details ›</span>
      </div>
      ${allyCard(id)}
      ${escortedBy(id) ? (a => `<div class="fxchips"><span class="fxchip ally-chip" title="Moves ${esc(allyMeta(a).label)} after their own turn (1 red die)">Escorting ${esc(allyMeta(a).label)} · Body ${a.body}/${a.maxBody}</span></div>`)(escortedBy(id)) : ""}
      ${h.carrying ? `<div class="fxchips"><span class="fxchip" title="1 red die for movement">Carrying ${esc(h.carrying)}</span></div>` : ""}
      ${h.taken ? `<div class="fxchips"><span class="fxchip bad" title="No weapons, armor, items or spells until they collect their equipment">Equipment taken</span></div>` : ""}
      ${h.alive && knownTraps().some(t => t.kind === "pit" && t.sprung && t.x === h.x && t.y === h.y) ? `<div class="fxchips"><span class="fxchip bad" title="One fewer die to attack and defend (never below 1). Step out next turn.">In a pit</span></div>` : ""}
      ${fxChips(h)}
    </button>`;
  }).join("");
  // A click on the open hero's card closes the window; on another hero's card it shows that hero (issue #206).
  $("heroes").querySelectorAll("[data-hero]").forEach(b => b.addEventListener("click", () =>
    openHeroId === b.dataset.hero ? closeHero() : openHero(b.dataset.hero)));
  renderZargonCard(S);
  renderMonsters();
  document.body.classList.toggle("has-ally", Object.values(S.allies || {}).some(x => x.escort));   // the dice step aside
  if (openHeroId) openHero(openHeroId);
  // log
  const L = shownLog().slice(-40);             // without a spell's result until it lands
  const box = $("log");
  box.innerHTML = L.map(e => e.h ? `<div class="h">${esc(e.m)}</div>` : `<div class="${e.z?"z":""}"><span class="r">R${e.r}</span> ${heroNames(esc(e.m))}</div>`).join("");
  box.scrollTop = box.scrollHeight;
  quietLog(L.length ? L[L.length - 1].m + L.length : "");
}
// Each hero's name in a log line in the hero's colour (the 3D HUD's floating log, issue #200 phase 4; the 2D log too).
// Over escaped text: the names are plain words, so they match the same after esc().
function heroNames(html) {
  const names = (S.order || []).map(id => [HERO_META[id] && HERO_META[id].label, HERO_META[id] && HERO_META[id].color]).filter(n => n[0]);
  if (!names.length) return html;
  const color = Object.fromEntries(names), re = new RegExp(`\\b(${names.map(n => n[0].replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})\\b`, "g");
  return html.replace(re, n => `<b class="who" style="color:${color[n]}">${n}</b>`);
}
// The floating log fades after a few seconds without a new line (board.css .quiet), and comes back with the next one.
let logLast = null, logTimer = 0;
const LOG_QUIET_MS = 8000;
function quietLog(last) {
  if (last === logLast) return;
  logLast = last;
  const el = $("hudLog");
  el.classList.remove("quiet");
  clearTimeout(logTimer);
  logTimer = setTimeout(() => el.classList.add("quiet"), LOG_QUIET_MS);
}
// The 3D HUD's hero card (issue #200, phase 2): Body as a row of red pips and Mind as blue diamonds, one per
// point up to the hero's maximum (a lost point stays as a dark empty pip), and Attack and Defend as round
// badges on the portrait's lower corners. The 2D sidebar hides all of it and keeps its gauges.
// A point lost since the last render flashes white and fades to empty. The board re-renders often (every state
// update), so the loss is remembered with its time in `vitalsSeen`, and a render inside the flash gives the new
// pip a negative animation-delay: the flash carries on where it was instead of starting over.
const FLASH_MS = 900, POP_MS = 450;
const vitalsSeen = {};      // hero id -> { body, mind, lost: { body: [from, to, at], mind: [...] } }
function vitalsHtml(id, h) {
  const now = performance.now(), seen = vitalsSeen[id] || (vitalsSeen[id] = { body: h.body, mind: h.mind, lost: {} });
  for (const k of ["body", "mind"]) {
    if (h[k] < seen[k]) seen.lost[k] = [h[k], seen[k], now];          // points h[k] .. seen[k]-1 just went
    else if (h[k] > seen[k]) delete seen.lost[k];                      // healed: nothing left to flash
    seen[k] = h[k];
  }
  const row = (k, cls, max) => {
    const [from, to, at] = seen.lost[k] || [0, 0, 0], age = now - at;
    let out = "";
    for (let i = 0; i < Math.max(max, h[k]); i++) {
      const flash = i >= from && i < to && age < FLASH_MS;
      out += `<i class="${cls}${i >= h[k] ? " lost" : ""}${flash ? " flash" : ""}"${flash ? ` style="animation-delay:-${Math.round(age)}ms"` : ""}></i>`;
    }
    return `<span class="${k}row" title="${k === "body" ? "Body" : "Mind"} ${h[k]}/${max}">${out}</span>`;
  };
  const atk = h.attack + (h.bonusAttack || 0);
  // A badge whose number changed pops (phase 5), carried across re-renders like the flash above. Not on first sight.
  const pop = (k, v) => {
    const was = seen.badge && seen.badge[k];
    seen.badge = seen.badge || {}; seen.popAt = seen.popAt || {};
    if (was != null && was !== v) seen.popAt[k] = now;
    seen.badge[k] = v;
    const age = now - (seen.popAt[k] || -1e9);
    return age < POP_MS ? ` pop" style="animation-delay:-${Math.round(age)}ms` : "";
  };
  return `<div class="vitals">${row("body", "pip", h.maxBody)}${row("mind", "mp", h.maxMind)}</div>
      <span class="badge atk${h.bonusAttack ? " up" : ""}${pop("atk", atk)}" title="Attack ${atk} dice${h.bonusAttack ? ` (+${h.bonusAttack})` : ""}">${atk}${STAT.atk}</span>
      <span class="badge def${pop("def", h.defend)}" title="Defend ${h.defend} dice">${h.defend}${STAT.def}</span>`;
}

// The 3D HUD's rail: an escorted ally (Quest 2's Sir Ragnar) as a small card hanging off the right edge of his
// escort's card, so it shows who leads him; it moves when the escort changes. Hidden in the 2D sidebar, where
// the escort's "Escorting ..." chip says the same. It glows while it is his move (after the escort's own turn).
function allyCard(hid) {
  const a = Object.values(S.allies || {}).find(x => x.escort === hid);
  if (!a) return "";
  const am = allyMeta(a), fallen = a.alive === false;
  const moving = !fallen && S.phase === "heroes" && S.active === hid && S.turn && S.turn.allyRoll != null;
  const hurt = !fallen && a.body <= Math.max(1, Math.floor(a.maxBody / 3)) && a.maxBody > 1;
  const pt = ui.portraits[a.id] ? `<img alt="" src="${ui.portraits[a.id]}">` : `<span class="init">${esc(am.init)}</span>`;
  return `<div class="allycard${moving ? " moving" : ""}${hurt ? " hurt" : ""}${fallen ? " fallen" : ""}" data-ally="${esc(a.id)}"
      title="${esc(am.label)}: Body ${a.body}/${a.maxBody}, Defend ${a.defend}${fallen ? ", fallen" : `, escorted by ${esc(theHero(hid))}`}" style="--hc:${am.color}">
    <div class="pt">${pt}</div>
    <div class="stats">${statHtml("body", a.body, `Body ${a.body}/${a.maxBody}`)}${statHtml("def", a.defend, "Defend dice")}</div>
    <div class="nm">${esc(am.label)}</div>
  </div>`;
}
function pie(v, max, color) {
  const f = max > 0 ? Math.max(0, Math.min(1, v / max)) : 0, c = 11, r = 9.5;
  let wedge = "";
  if (f >= 0.999) wedge = `<circle cx="${c}" cy="${c}" r="${r}" fill="${color}"/>`;
  else if (f > 0) {
    const a = f * 2 * Math.PI, x = c + r * Math.sin(a), y = c - r * Math.cos(a);
    wedge = `<path d="M${c} ${c} L${c} ${c - r} A${r} ${r} 0 ${f > .5 ? 1 : 0} 1 ${x.toFixed(2)} ${y.toFixed(2)} Z" fill="${color}"/>`;
  }
  return `<svg viewBox="0 0 22 22" aria-hidden="true"><circle cx="${c}" cy="${c}" r="${r}" fill="rgba(255,255,255,.06)" stroke="rgba(255,255,255,.22)" stroke-width="1.5"/>${wedge}</svg>`;
}

// ---------- Weapons (M7) ----------
// Weapon facts come from the armory deck (/api/armory); artifact weapons are not in it and count as melee.
// Button labels for S.options.turn.attacks[monster]: [{weapon, how: melee | shoot | throw | fists}], the weapon
// in hand first (the server orders them).
function attackLabels(h, m, opts) {
  const name = monsterName(m), several = (h.weapons || [h.weapon]).filter(Boolean).length > 1;
  return opts.map(o => ({ weapon: o.weapon, label:
    o.how === "shoot" ? `Shoot ${name} (${o.weapon})` : o.how === "throw" ? `Throw ${o.weapon} at ${name}` :
    o.how === "fists" ? `Attack ${name} (1 die)` : several ? `Attack ${name} (${o.weapon})` : `Attack ${name}` }));
}

// ---------- Spell picker (M6) ----------
// "Cast spell" opens this: the caster's spell cards (cast ones are stamped); the target is then chosen on the board
// (target.js). The server checks school, once per quest, line of sight and the turn, rolls and applies the card
// (hqgm/rules/spells.py); a refusal shows in the target bar in words.

export { attackLabels, el, faceHtml, faceInner, FACES, lastDiceSig, pie, reduceMotion, renderBoard, renderDice, renderHeroCards, renderSide, shieldSvg, svgNS };
