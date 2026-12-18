// phone/turn.js: My turn on the phone (issue #106, step 2): the turn's buttons, in the look of the approved "My turn"
// and "Attack" mockups. Roll to move, then one action: attack, cast a spell, search, disarm; any time: use an item,
// ask Zargon, end the turn. Walking is still done on the big screen (the phone's map is step 3).
//
// What it owns: the markup of the turn screen and of the sheets that slide up over it (pick a monster and a weapon,
// a spell and its target, an item, a search, a question for Zargon, a fallen hero's last chance). What it does not:
// send anything or keep any state (main.js does both, from data-act on the buttons), or decide what is allowed. Every
// button comes from S.options (hqgm/rules/options.py: turn, heroes, dying), the same list the big screen draws its
// buttons from; the server checks again when the intent arrives.
import { esc, HERO_META, heroOpt, MON_META, S, theHero, TOPT, TRAP_NAME } from "../board/core.js";
import { gems, hearts, heroArt, icon, medal, monsterArt, zargonArt } from "./art.js";
import { attackTitle } from "./attack.js";
import { theMonster } from "./defend.js";
import { cardImg, cardStrip, fxChips, heroCards, heroTabs } from "./screens.js";

const RED = "#e04a4a";
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const SEARCH = [
  { kind: "treasure", label: "Search for treasure", ic: "chest", col: "#f0cf78" },
  { kind: "secret", label: "Search for secret doors", ic: "door", col: "#c9bca6" },
  { kind: "traps", label: "Search for traps", ic: "tool", col: "#8fd19a" },
];
const monName = m => m.name || (MON_META[m.t] ? MON_META[m.t][0] : m.t);
const tOpt = () => TOPT() || {};

// The weapons a hero can use on a monster now, from the options: [{weapon, how, dice}], the one in hand first.
function waysToAttack(mid) { return (tOpt().attacks || {})[mid] || []; }
// The monsters this hero can attack now, nearest first as the server lists them.
function targets() { return (tOpt().near || []).map(id => (S.monsters || {})[id]).filter(Boolean); }

// What the turn's line says: what is left to do, as the big screen's banner says it.
function turnLine(t) {
  if (t.allyRoll != null) return t.allyLeft > 0 ? "Move your companion on the big screen, then end the turn." : "Your companion has moved. End the turn.";
  if (!t.moveRoll && !t.actionDone) return "Roll to move, or act first.";
  if (t.moveLeft > 0) return `${plural(t.moveLeft, "square")} left: walk on the big screen.`;
  if (t.actionDone) return "Action taken. End the turn when ready.";
  return "Movement done. Take an action or end the turn.";
}

// The banner's line: the round and what a turn is; the move panel and the tiles say the rest.
function bannerLine(t) {
  if (t.actionDone && (t.moved || t.moveRoll)) return "Action taken. End the turn when ready.";
  return `Round ${S.round || 1} · move and one action, any order`;
}

// The red dice of this turn's move. ``faces``: the roll as main.js saw it (S.dice holds only the latest dice, so an
// attack replaces them); without them, just the total.
function moveDice(t, faces) {
  const sum = (faces || []).reduce((a, b) => a + b, 0);
  return faces && sum === t.moveRoll ? faces.map(v => `<span class="rdie">${v}</span>`).join("") : `<span class="rdie wide">${t.moveRoll}</span>`;
}

// Roll to move; once rolled, the squares left (walked on the big screen) and Take back.
function moveBlock(hid, t, busy, faces, rolling) {
  if (t.allyRoll != null) return `<button type="button" class="btn brass walkmap" data-act="openmap" ${busy ? "disabled" : ""}>${icon("boot", 20)}Move your companion on the map</button>`;
  if (!t.moveRoll || rolling) {
    const done = t.actionDone && t.moved;
    return `<button type="button" class="btn blood rollmove" data-act="roll" ${busy || done || rolling ? "disabled" : ""}>
      <span class="dice"><span class="rdie">?</span>${S.heroes[hid].moveDice === 1 ? "" : '<span class="rdie">?</span>'}</span>
      <span class="lbl"><b>${rolling ? "Rolling…" : "Roll to move"}</b><small>Then walk on the map</small></span></button>`;
  }
  const undo = t.moved && !t.actionDone && !t.noUndo;
  return `<div class="panel moved"><span class="dice">${moveDice(t, faces)}</span>
      <span class="lbl"><b>${t.moveLeft > 0 ? `${plural(t.moveLeft, "square")} left` : "Movement done"}</b><small>Rolled ${t.moveRoll}</small></span>
      ${undo ? `<button type="button" class="btn stone undo" data-act="undo" ${busy ? "disabled" : ""}>${icon("back", 18)}Take back</button>` : ""}</div>
    ${t.moveLeft > 0 ? `<button type="button" class="btn brass walkmap" data-act="openmap" ${busy ? "disabled" : ""}>${icon("boot", 20)}Walk on the map</button>` : ""}`;
}

// One action tile: a portrait or an icon, a title and a line under it.
function tile(act, lead, title, sub, busy, extra = "") {
  return `<button type="button" class="tile" data-act="${act}" ${extra} ${busy ? "disabled" : ""}>${lead}<b>${esc(title)}</b><small>${esc(sub)}</small></button>`;
}
const iconLead = (ic, col) => `<span class="lead">${icon(ic, 22, col)}</span>`;

// The tiles of what this hero can do now (only those: a greyed list of rules would crowd a phone). Search gets a line
// under the tiles when the rules hold it back, with the server's reason.
function actionTiles(hid, t, busy) {
  const to = tOpt(), canAct = !t.actionDone, out = [];
  const near = targets();
  if (near.length && (canAct || to.again)) {
    const m = near[0], close = Math.abs(m.x - S.heroes[hid].x) + Math.abs(m.y - S.heroes[hid].y) <= 1;
    out.push(tile("attack", medal(monsterArt(m), 40, { ring: RED }), to.again && !canAct ? "Attack again" : "Attack",
      near.length > 1 ? `${near.length} monsters in reach` : `${theMonster(m).replace(/^./, c => c.toUpperCase())} ${close ? "beside you" : "in sight"}`, busy));
  }
  const spells = (heroOpt(hid).spells || []).filter(c => !c.used);
  if (canAct && to.canCast && spells.length) out.push(tile("spells", iconLead("star", "#9fc3ff"), "Cast a spell", `${plural(spells.length, "spell")} left`, busy));
  const why = to.searchWhy || {};
  const open = SEARCH.filter(s => !why[s.kind]);
  if (canAct && open.length) out.push(tile("search", iconLead("chest", "#f0cf78"), "Search", open.map(s => s.kind === "secret" ? "doors" : s.kind).join(", "), busy));
  for (const tr of to.disarm || []) {
    out.push(tile("disarm", iconLead("tool", "#f0cf78"), "Disarm", `the ${TRAP_NAME[tr.kind] || "trap"}`, busy, `data-x="${tr.x}" data-y="${tr.y}"`));
  }
  const usable = (heroOpt(hid).items || []).filter(o => o.use || o.wear);
  if (usable.length) out.push(tile("items", iconLead("flask", "#8fd19a"), "Use an item", usable.map(o => o.name).slice(0, 2).join(", "), busy));
  const wide = [];
  for (const vid of to.freeVines || []) wide.push(`<button type="button" class="btn stone" data-act="free" data-hero="${vid}" ${busy || !canAct ? "disabled" : ""}>${vid === hid ? "Break free of the vines" : `Free ${esc(theHero(vid))}`}</button>`);
  for (const fid of to.pickUp || []) wide.push(`<button type="button" class="btn stone" data-act="pickup" data-f="${esc(fid)}" ${busy ? "disabled" : ""}>Pick up the chest</button>`);
  if (to.throughDoor) wide.push(`<button type="button" class="btn brass" data-act="throughdoor" ${busy ? "disabled" : ""}>Through the door</button>`);
  if (to.takeGold) wide.push(`<button type="button" class="btn stone" data-act="takegold" ${busy ? "disabled" : ""}>${icon("coin", 18, "#f0cf78")}Take the gold</button>`);
  if (to.dropGold) wide.push(`<button type="button" class="btn stone" data-act="dropgold" ${busy ? "disabled" : ""}>Put down the gold</button>`);
  let note = "";
  if (canAct && !open.length) note = why.treasure || why.secret || why.traps || "";
  return `<div class="acts">${out.join("")}</div>${wide.join("")}${note ? `<p class="hint small why">${esc(note)}</p>` : ""}`;
}

// Ask Zargon: a small, quiet button under the hero's cards, away from the action tiles. A question is rare, and as a
// big tile beside Attack and Search it was easy to tap by mistake.
function askButton(busy) {
  return `<button type="button" class="btn ghost askz" data-act="ask" ${busy ? "disabled" : ""}>${medal(zargonArt(), 24, { ring: "#9b3b4a" })}Ask Zargon a question</button>`;
}

// The Potion of Battle's choice, when the attack waits on it and no Attack screen is up (a reload, or the big screen).
function potionBlock(t, busy) {
  const r = t.attackRoll;
  if (!r) return "";
  const sk = (r.atk || []).filter(f => f === "skull").length;
  return `<div class="panel potion"><b>You rolled ${plural(sk, "skull")}</b><small>Drink the Potion of Battle to roll every Attack die again?</small>
    <div class="choose"><button type="button" class="btn brass" data-act="reroll" ${busy ? "disabled" : ""}>${icon("flask", 18)}Reroll</button>
    <button type="button" class="btn blood" data-act="keep" ${busy ? "disabled" : ""}>Keep ${sk}</button></div></div>`;
}

// What this hero asked Zargon and is still waiting for.
function waiting(hid) {
  const LABEL = { treasure: "Searching for treasure", secret: "Searching for secret doors", traps: "Searching for traps", spell: "A spell", other: "Your question", ruling: "A search" };
  const mine = (S.requests || []).filter(r => r.hero === hid);
  return mine.length ? `<div class="panel waitz">${medal(zargonArt(), 36, { ring: "#9b3b4a" })}<div><b>Zargon is thinking</b>
    ${mine.map(r => `<small>${esc(r.text ? `“${r.text}”` : (LABEL[r.kind] || r.kind))}</small>`).join("")}</div></div>` : "";
}

// My turn. ``mine``: every hero this phone plays (tabs); ``notice``: a line above (an attack waiting its turn);
// ``busy``: an intent is on its way (the buttons wait); ``faces``: the red dice of this turn's move, when known;
// ``rolling``: the red dice are rolling across the screen (the result shows once they land).
function turnScreen(hid, mine, notice, busy, faces, rolling) {
  const h = S.heroes[hid], t = S.turn || {};
  const pinned = t.attackRoll ? potionBlock(t, busy) : "";
  const escort = t.allyRoll != null;
  return `<section class="screen turn">
    <div class="col">
      ${heroTabs(hid, mine)}
      <div class="banner mine brass">${medal(heroArt(hid), 84, { ring: "#fff3c9", cls: "pop" })}
        <div><div class="bt">Your turn</div><div class="bs">${esc(bannerLine(t))}</div></div>
        <button type="button" class="iconbtn" data-act="menu" aria-label="Menu">${icon("menu", 22)}</button></div>
      ${notice ? `<div class="notice">${notice}</div>` : ""}
      <div class="vitals"><span class="row">${hearts(h.body, h.maxBody, 17)}</span><span class="row">${gems(h.mind, h.maxMind, 16)}</span>
        <span class="gold">${icon("coin", 17, "#f0cf78")}${h.gold || 0}</span></div>
      ${fxChips(h)}
      ${t.leaveBlock ? '<div class="notice">The ceiling is coming down! Scramble clear on the big screen: that ends your turn.</div>' : ""}
      ${pinned || (escort ? `<div class="panel moved"><span class="dice"><span class="rdie">${t.allyRoll}</span></span><span class="lbl"><b>Your companion's move</b><small>${esc(turnLine(t))}</small></span></div>` : moveBlock(hid, t, busy, faces, rolling) + actionTiles(hid, t, busy))}
      ${waiting(hid)}
    </div>
    <div class="col">
      <div class="orn">Carrying</div>
      ${cardStrip(heroCards(hid), "kit")}
      ${askButton(busy)}
      <div class="grow"></div>
      <button type="button" class="btn blood big endturn" data-act="end" ${busy || t.leaveBlock || t.attackRoll ? "disabled" : ""}>${icon("hourglass", 20)}End turn</button>
    </div>
  </section>`;
}

// ---------- the sheets ----------
// Pick the monster (when there are several) and the weapon, then throw. ``sheet``: {mid, weapon} picked so far.
function attackSheet(hid, sheet) {
  const near = targets();
  const m = (S.monsters || {})[sheet.mid] || near[0];
  if (!m) return closedSheet("There is nothing to attack from here.");
  const ways = waysToAttack(m.id);
  const way = ways.find(w => w.weapon === sheet.weapon) || ways[0];
  const pick = near.length > 1 ? `<div class="targets">${near.map(x => `<button type="button" class="tgt${x.id === m.id ? " on" : ""}" data-act="target" data-mid="${esc(x.id)}">
      ${medal(monsterArt(x), 44, { ring: RED })}<span>${esc(monName(x))}</span></button>`).join("")}</div>` : "";
  const rows = ways.map(w => {
    const on = w === way, fists = w.weapon === "fists";
    const pic = fists ? `<span class="fist">${icon("sword", 26, "#c9bca6")}</span>` : cardImg({ name: w.weapon, deck: "armory" });
    const title = fists ? "Bare hands" : w.how === "shoot" ? `Shoot the ${w.weapon}` : w.how === "throw" ? `Throw the ${w.weapon}` : w.weapon;
    const sub = `${plural(w.dice, "Attack die", "Attack dice")}${w.how === "throw" ? " · lost once thrown" : ""}`;
    return `<button type="button" class="wpn${on ? " on" : ""}" data-act="weapon" data-w="${esc(w.weapon)}">${pic}
      <span class="wt"><b>${esc(title)}</b><small>${esc(sub)}</small></span>${on ? `<span class="tick">${icon("check", 15, "#2a1d06", 3)}</span>` : ""}</button>`;
  }).join("");
  return `<div class="sheetbox atk" role="dialog" aria-label="Attack">
    <div class="grab"></div>
    ${pick}
    <div class="foehead">${medal(monsterArt(m), 76, { ring: RED, glow: "rgba(224,74,74,.4)" })}
      <div><h1>${esc(attackTitle(way ? way.how : "melee", way && way.weapon, m).replace(/^./, c => c.toUpperCase()))}</h1>
      <div class="foestats"><span>${hearts(m.body, m.maxBody || m.body, 15)}${plural(m.body, "Body", "Body")}</span>
        <span>${icon("shield", 15, "#e8dbbd")}${plural(m.defend, "Defend die", "Defend dice")}</span></div></div></div>
    <div class="orn">With</div>
    ${rows}
    ${sheetMsg(sheet)}
    <button type="button" class="btn blood big" data-act="attackgo" data-mid="${esc(m.id)}" data-w="${esc(way ? way.weapon : "")}" ${way ? "" : "disabled"}>${icon("sword", 24)}Roll ${way ? plural(way.dice, "Attack die", "Attack dice") : "Attack dice"}</button>
    <button type="button" class="btn ghost" data-act="sheetclose">Not now</button>
  </div>`;
}

// The spells this hero still has, then the picked spell's targets (as the big screen's spell picker).
function spellSheet(hid, sheet) {
  const book = heroOpt(hid).spells || [];
  const grid = `<div class="cards spellgrid">${book.map(c => `<button type="button" class="cardbtn${c.used ? " spent" : ""}${sheet.spell === c.name ? " picked" : ""}" data-act="spell" data-name="${esc(c.name)}" ${c.used ? "disabled" : ""} aria-label="${esc(c.name)}">
      ${cardImg({ name: c.name, deck: "spells" })}${c.used ? '<span class="stamp">Cast</span>' : ""}<span class="cap">${esc(c.name)}</span></button>`).join("")}</div>`;
  let tg = "";
  const card = book.find(c => c.name === sheet.spell);
  if (card) {
    const kind = card.target, opts = [];
    if (kind === "hero") for (const id of S.order || []) if (S.heroes[id] && S.heroes[id].alive) {
      opts.push(`<button type="button" class="tgt" data-act="cast" data-target="${id}">${medal(heroArt(id), 44)}<span>${esc(HERO_META[id].label)}${id === hid ? " (you)" : ""}</span></button>`);
    }
    if (kind === "monster" || kind === "any") for (const m of Object.values(S.monsters || {})) {
      opts.push(`<button type="button" class="tgt" data-act="cast" data-target="${esc(m.id)}">${medal(monsterArt(m), 44, { ring: RED })}<span>${esc(monName(m))}</span></button>`);
    }
    if (kind === "any") for (const [k, v] of Object.entries(S.doors || {})) if (v === "closed") {
      opts.push(`<button type="button" class="tgt door" data-act="cast" data-door="${esc(k)}"><span class="lead">${icon("door", 22)}</span><span>A closed door</span></button>`);
    }
    tg = `<div class="panel spelltext"><b>${esc(card.name)}</b><small>${esc(card.text || "")}</small></div>
      <div class="orn">Cast it on</div><div class="targets">${opts.join("") || '<span class="muted">Nothing to cast it on right now.</span>'}</div>`;
  }
  return `<div class="sheetbox spells" role="dialog" aria-label="Cast a spell">
    <div class="grab"></div><h1 class="sh">Cast a spell</h1>
    ${tg}${sheetMsg(sheet)}
    ${card ? "" : '<p class="hint small">Pick a spell. You must be able to see its target.</p>'}
    ${grid}
    <button type="button" class="btn ghost" data-act="sheetclose">Close</button>
  </div>`;
}

// The items this hero can use (or put on) now; one that needs a target asks for it.
function itemSheet(hid, sheet) {
  const io = heroOpt(hid).items || [], items = (S.items || {})[hid] || [];
  const rows = items.map((name, i) => {
    const o = io[i] || {};
    if (!o.use && !o.wear) return "";
    const acts = [];
    if (o.use) acts.push(`<button type="button" class="btn brass" data-act="use" data-i="${i}">Use</button>`);
    if (o.wear) acts.push(`<button type="button" class="btn stone" data-act="wear" data-i="${i}">Put on</button>`);
    let pick = "";
    if (sheet.idx === i && o.target) {
      const opts = o.target === "monster" ? Object.values(S.monsters || {}).map(m => [m.id, monName(m), monsterArt(m), RED])
        : (S.order || []).filter(id => S.heroes[id] && !S.heroes[id].alive && !S.heroes[id].escaped).map(id => [id, HERO_META[id].label, heroArt(id), ""]);
      pick = `<div class="targets">${opts.map(([v, l, art, ring]) => `<button type="button" class="tgt" data-act="usetarget" data-i="${i}" data-target="${esc(v)}">${medal(art, 44, ring ? { ring } : {})}<span>${esc(l)}</span></button>`).join("") || '<span class="muted">No one to choose.</span>'}</div>`;
    }
    return `<div class="item">${cardImg({ name, deck: null })}<div class="it"><b>${esc(name)}</b><div class="row">${acts.join("")}</div></div></div>${pick}`;
  }).join("");
  return `<div class="sheetbox items" role="dialog" aria-label="Use an item">
    <div class="grab"></div><h1 class="sh">Use an item</h1>
    ${rows || '<p class="muted">Nothing to use right now.</p>'}${sheetMsg(sheet)}
    <button type="button" class="btn ghost" data-act="sheetclose">Close</button>
  </div>`;
}

// The three searches, each with the server's reason when the rules hold it back.
function searchSheet(hid, sheet) {
  const why = tOpt().searchWhy || {};
  return `<div class="sheetbox search" role="dialog" aria-label="Search">
    <div class="grab"></div><h1 class="sh">Search</h1>
    <p class="hint small">A search is your action for this turn. Zargon tells you what you find.</p>
    ${SEARCH.map(s => `<button type="button" class="srow" data-act="searchgo" data-kind="${s.kind}" ${why[s.kind] ? "disabled" : ""}>
      <span class="lead">${icon(s.ic, 24, s.col)}</span><span class="wt"><b>${s.label}</b>${why[s.kind] ? `<small>${esc(why[s.kind])}</small>` : ""}</span></button>`).join("")}
    ${sheetMsg(sheet)}
    <button type="button" class="btn ghost" data-act="sheetclose">Not now</button>
  </div>`;
}

// A question for Zargon, in the player's words (the "other" request, as the big screen's Ask box).
function askSheet(sheet) {
  return `<div class="sheetbox ask" role="dialog" aria-label="Ask Zargon">
    <div class="grab"></div>
    <div class="foehead">${medal(zargonArt(), 56, { ring: "#9b3b4a" })}<div><h1>Ask Zargon</h1><small class="muted">A rules question, or something you try</small></div></div>
    <textarea id="askText" rows="3" maxlength="400" placeholder="Can I jump over the pit?">${esc(sheet.text || "")}</textarea>
    ${sheetMsg(sheet)}
    <button type="button" class="btn brass big" data-act="asksend">Ask</button>
    <button type="button" class="btn ghost" data-act="sheetclose">Not now</button>
  </div>`;
}

// A fallen hero's last chance (S.options.dying, hqgm/rules/options.py death_saves): the same choices as the big
// screen's, then let them fall.
function dyingSheet(d) {
  return `<div class="sheetbox dying" role="dialog" aria-label="Fallen">
    <div class="grab"></div>
    <div class="foehead">${medal(heroArt(d.hero), 64, { cls: "gone" })}<div><h1>${esc(theHero(d.hero, true))} has fallen!</h1>
      <small class="muted">Save them now, or they stay fallen for the rest of the quest.</small></div></div>
    ${d.choices.map((c, i) => `<button type="button" class="btn brass" data-act="save" data-i="${i}">${esc(c.label)}</button>`).join("")}
    <button type="button" class="btn stone" data-act="letfall">Let ${esc(theHero(d.hero))} fall</button>
  </div>`;
}

function sheetMsg(sheet) { return sheet && sheet.msg ? `<div class="sheetmsg" role="alert">${esc(sheet.msg)}</div>` : ""; }
function closedSheet(text) {
  return `<div class="sheetbox" role="dialog"><div class="grab"></div><p class="muted">${esc(text)}</p>
    <button type="button" class="btn ghost" data-act="sheetclose">Close</button></div>`;
}

// The sheet up now. ``sheet``: {kind, ...} (main.js phone.sheet).
function sheetHtml(hid, sheet) {
  if (sheet.kind === "attack") return attackSheet(hid, sheet);
  if (sheet.kind === "spells") return spellSheet(hid, sheet);
  if (sheet.kind === "items") return itemSheet(hid, sheet);
  if (sheet.kind === "search") return searchSheet(hid, sheet);
  if (sheet.kind === "ask") return askSheet(sheet);
  return "";
}

export { dyingSheet, sheetHtml, targets, turnScreen, waysToAttack };
