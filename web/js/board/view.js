// board/view.js: Drawing: the dice tray and the side panel (the 3D HUD) with the action buttons. The board itself is
// the 3D view's (view3d.js) and the minimap's (map.js); the flat SVG board went with the 2D view (issue #214).
// Split out of the single board.js (issue #8); the modules share state through core.js.
import { openAsk } from "./ask.js";
import { endQuest } from "./ending.js";
import { $, allyMeta, esc, escortedBy, fxChips, HERO_META, knownTraps, monsterName, S, send, shownHero, shownLog, T, theFig, theHero, TOPT, TRAP_NAME, ui } from "./core.js";
import { KEYS, markKey } from "./keys.js";
import { aliveOrder, attack, endTurn, request, rollMove, undoMove } from "./turn.js";
import { closeHero, openHero, openHeroId } from "./hero.js";
import { openSpells } from "./spells.js";
import { aimList, aimWords } from "./aim.js";
import { renderAimBar } from "./target.js";
import { pendingReady, showAttack } from "./fx.js";
import { actionIcon, renderZargonCard, sweepBanner } from "./hud.js";
import { statHtml, STAT } from "./stats.js";
import { renderMonsters } from "./monsters.js";
import { phoneBadge } from "./phones.js";
import { throwDice } from "./diceroll.js";
import { sfx } from "./sfx.js";

// ---------- Rendering ----------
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

export { attackLabels, faceHtml, faceInner, FACES, lastDiceSig, pie, reduceMotion, renderDice, renderHeroCards, renderSide, shieldSvg };
