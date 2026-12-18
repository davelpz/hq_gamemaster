// phone/screens.js: what each screen of the phone page shows (issue #106, step 1): pick your hero, my hero (when it is
// not my turn), Defend, and the result of a defense; plus the card viewer and the menu.
//
// What it owns: turning game/state (S, read only) and the phone's own choices (which heroes it plays) into markup.
// What it does not: send anything, keep any state, or decide which screen is up (main.js). It computes no rules:
// what a hero may do comes from S.options, like everything the big board offers.
import { esc, FX_BAD, FX_LABEL, HERO_META, heroOpt, OPT, S, theHero } from "../board/core.js";
import { cardSrc } from "../board/cardfiles.js";
import { die, gems, hearts, heroArt, icon, medal, monsterArt, portraitBox, zargonArt } from "./art.js";

const RED = "#e04a4a";

// ---------- pieces ----------
function moveLabel(h) { return h.moveDice === 1 ? "1 die" : "2d6"; }
function statTile(ic, color, value, label, cls = "") {
  return `<div class="stat ${cls}">${icon(ic, 20, color)}<b>${esc(value)}</b><small>${label}</small></div>`;
}
// A hero's cards, in the hero popup's order: weapons (the one in use first), armor, then items.
function heroCards(hid) {
  const h = S.heroes[hid], out = [];
  const owned = (h.weapons || [h.weapon]).filter(Boolean);
  const held = h.weapon ? owned.indexOf(h.weapon) : -1;
  const weapons = held >= 0 ? [owned[held], ...owned.filter((_, i) => i !== held)] : owned;
  weapons.forEach(w => out.push({ name: w, deck: "armory", cap: "Weapon" }));
  (h.armor || "").split(",").map(s => s.trim()).filter(Boolean).forEach(a => out.push({ name: a, deck: "armory", cap: "Armor" }));
  ((S.items || {})[hid] || []).forEach(it => out.push({ name: it, deck: null, cap: "Item" }));
  ((S.itemsUsed || {})[hid] || []).forEach(it => out.push({ name: it, deck: null, cap: "Used", stamp: "Used" }));
  return out;
}
function spellCards(hid) {
  return (heroOpt(hid).spells || []).map(c => ({ name: c.name, deck: "spells", cap: c.school, stamp: c.used ? "Cast" : "" }));
}
function cardImg(c, cls = "") {
  const src = cardSrc(c.name, c.deck);
  return src ? `<img class="cardimg ${cls}" src="${esc(src)}" alt="${esc(c.name)}" draggable="false">`
    : `<span class="cardimg ph ${cls}">${esc(c.name)}</span>`;
}
function cardStrip(list, group) {
  return `<div class="cards">${list.map((c, i) => `<button type="button" class="cardbtn${c.stamp ? " spent" : ""}" data-act="card" data-group="${group}" data-i="${i}" aria-label="${esc(c.name)}: show the card">`
    + cardImg(c) + (c.stamp ? `<span class="stamp">${esc(c.stamp)}</span>` : "") + `<span class="cap">${esc(c.name)}</span></button>`).join("")}</div>`;
}
// The hero's lines of the log, newest first: what happened to them (hit, gold, a trap) from the board's own log.
function heroFeed(hid, n = 4) {
  const m = HERO_META[hid] || {}, names = [m.label, `the ${m.type}`, `The ${m.type}`].filter(Boolean);
  const lines = (S.log || []).filter(e => e && typeof e.m === "string" && names.some(x => e.m.includes(x)));
  return lines.slice(-n).reverse().map(e => {
    const t = e.m;
    let ic = "dice", col = "#c9bca6", tag = "";
    const lost = t.match(/loses (\d+) Body/), gold = t.match(/(\d+) gold/i);
    if (lost) { ic = "sword"; col = "#ff8f86"; tag = `<b class="neg">-${lost[1]}</b>`; }
    else if (gold) { ic = "coin"; col = "#f0cf78"; tag = `<b class="gold">+${gold[1]}</b>`; }
    else if (/trap/i.test(t)) { ic = "tool"; col = "#8fd19a"; }
    else if (/potion|heal|drinks/i.test(t)) { ic = "flask"; col = "#8fd19a"; }
    else if (/finds|found|treasure/i.test(t)) { ic = "chest"; col = "#f0cf78"; }
    else if (/attacks|slays|defeats|kills/i.test(t)) { ic = "sword"; col = "#ff8f86"; }
    return `<li><span class="chip">${icon(ic, 16, col)}</span><span class="txt">${esc(t)}</span>${tag}</li>`;
  }).join("");
}
function fxChips(h) {
  const list = (h.effects || []).map(e => `<span class="fx${FX_BAD.has(e.kind) ? " bad" : ""}">${esc((FX_LABEL[e.kind] || (() => e.kind))(e))}</span>`);
  if (!h.alive && h.escaped) list.unshift('<span class="fx good">Escaped</span>');
  else if (!h.alive) list.unshift('<span class="fx bad">Fallen</span>');
  if (h.carrying) list.push(`<span class="fx">Carrying the ${esc(h.carrying)}</span>`);
  return list.length ? `<div class="fxrow">${list.join("")}</div>` : "";
}

// ---------- screens ----------
// No game yet (a fresh server) or no heroes: say what the table must do.
function waitScreen(text) {
  return `<section class="screen wait">
    <div class="brand"><div class="logo">HeroQuest</div><div class="orn">The Table</div></div>
    <div class="panel waitbox">${medal(zargonArt(), 72, { ring: "#9b3b4a" })}<p>${esc(text)}</p></div>
  </section>`;
}

// Pick your hero (or two). ``picks``: the hero ids ticked so far.
function joinScreen(picks) {
  const order = (S.order || Object.keys(S.heroes || {})).filter(id => S.heroes[id]);
  const tiles = order.map(id => {
    const h = S.heroes[id], m = HERO_META[id] || {}, on = picks.has(id);
    return `<button type="button" class="jtile${on ? " on" : ""}" data-act="pick" data-hero="${id}" aria-pressed="${on}" style="--c:${m.color || "#8a6d1f"}">
      ${portraitBox(heroArt(id))}
      ${on ? `<span class="tick">${icon("check", 16, "#2a1d06", 3)}</span>` : ""}
      <span class="jfoot"><span class="jname"><b>${esc(m.label || id)}</b>${m.label !== m.type ? `<em>${esc(m.type || "")}</em>` : ""}</span>
        <span class="jstats"><span>${hearts(1, 1, 14)}${h.maxBody ?? h.body}</span><span>${gems(1, 1, 13)}${h.maxMind ?? h.mind}</span><span>${icon("sword", 13, "#ff8f86")}${h.attack}</span></span></span>
    </button>`;
  }).join("");
  const names = order.filter(id => picks.has(id)).map(id => (HERO_META[id] || {}).label || id);
  const label = names.length ? `Play as ${names.join(" and ")}` : "Tap your hero";
  return `<section class="screen join">
    <div class="brand"><div class="logo">HeroQuest</div><div class="orn">The Table</div></div>
    <div class="jhead"><h1>Choose your hero</h1><p>${esc(questTitle())}</p></div>
    <div class="jgrid">${tiles}</div>
    <p class="hint">Playing two heroes? Tap a second one too.</p>
    <div class="grow"></div>
    <button type="button" class="btn blood big" data-act="join" ${names.length ? "" : "disabled"}>${esc(label)}</button>
    <p class="hint small">${icon("sound", 16)} This also turns on your phone's sounds.</p>
  </section>`;
}
function questTitle() {
  const b = S.board || {}, n = S.quest;
  return n && b.name ? `Quest ${n} · ${b.name}` : b.name || "";
}

// Whose turn it is, from where this hero stands.
function turnBanner(hid) {
  const round = `<span class="round">${icon("hourglass", 18, "#d9b25a")}Round ${S.round || 1}</span>`;
  if (S.phase === "heroes" && S.active === hid) {
    return `<div class="banner mine brass">${medal(heroArt(hid), 84, { ring: "#fff3c9", cls: "pop" })}
      <div><div class="bt">Your turn</div><div class="bs">Round ${S.round || 1} · play it on the big screen for now</div></div></div>`;
  }
  if (S.phase === "heroes" && S.active && HERO_META[S.active]) {
    const order = (S.order || []).filter(id => S.heroes[id] && S.heroes[id].alive);
    const next = order[(order.indexOf(S.active) + 1) % order.length] === hid;
    return `<div class="banner panel">${medal(heroArt(S.active), 44)}
      <div><div class="bt">${esc(HERO_META[S.active].label)}'s turn</div><div class="bs">${next ? "You play next" : "Watch the big screen"}</div></div>${round}</div>`;
  }
  if (S.phase === "zargon") {
    return `<div class="banner panel zargon">${medal(zargonArt(), 44, { ring: "#9b3b4a" })}
      <div><div class="bt">Zargon's turn</div><div class="bs">His monsters stir</div></div>${round}</div>`;
  }
  const what = S.phase === "armory" ? "Between quests: the armory is open on the big screen" : S.phase === "over" ? "The quest is over" : "Waiting for the table";
  return `<div class="banner panel"><div><div class="bt">${esc(what)}</div></div></div>`;
}

// My hero: the card, whose turn it is, what they carry, what happened to them. ``mine``: every hero this phone
// plays (tabs when there are two); ``notice``: a line to show above the card (an attack waiting its turn).
function heroScreen(hid, mine, notice) {
  const h = S.heroes[hid], m = HERO_META[hid] || {};
  const tabs = mine.length > 1 ? `<div class="tabs" role="tablist">${mine.filter(id => S.heroes[id]).map(id => {
    const on = id === hid, act = S.phase === "heroes" && S.active === id;
    return `<button type="button" role="tab" aria-selected="${on}" class="tab${on ? " on" : ""}" data-act="tab" data-hero="${id}">${medal(heroArt(id), 30)}${esc(HERO_META[id].label)}${act ? '<span class="dot"></span>' : ""}</button>`;
  }).join("")}</div>` : "";
  const spells = spellCards(hid), left = spells.filter(c => !c.stamp).length;
  const feed = heroFeed(hid);
  return `<section class="screen hero">
    <div class="col">
      ${tabs}
      <header class="hhead">${medal(heroArt(hid), 64, { cls: h.alive ? "" : "gone" })}
        <div class="who"><div class="name">${esc(m.label || hid)}</div><div class="role">${esc([m.label !== m.type ? m.type : "", m.role].filter(Boolean).join(" · "))}</div></div>
        <button type="button" class="iconbtn" data-act="menu" aria-label="Menu">${icon("menu", 22)}</button></header>
      ${notice ? `<div class="notice">${notice}</div>` : ""}
      ${turnBanner(hid)}
      <div class="panel sheet">
        <div class="pips"><span class="row">${hearts(h.body, h.maxBody, 22)}</span><span class="num"><b class="body">${h.body}</b> / ${h.maxBody} Body</span></div>
        <div class="pips"><span class="row">${gems(h.mind, h.maxMind, 20)}</span><span class="num"><b class="mind">${h.mind}</b> / ${h.maxMind} Mind</span></div>
        <div class="stats">${statTile("sword", "#ff8f86", h.bonusAttack ? `${h.attack}+${h.bonusAttack}` : h.attack, "Attack")}${statTile("shield", "#e8dbbd", h.defend, "Defend")}
          ${statTile("boot", "#c9bca6", moveLabel(h), "Move")}${statTile("coin", "#f0cf78", h.gold || 0, "Gold", "gold")}</div>
        ${fxChips(h)}
      </div>
    </div>
    <div class="col">
      <div class="orn">Carrying</div>
      ${cardStrip(heroCards(hid), "kit")}
      ${spells.length ? `<div class="orn">Spells · ${left} left</div>${cardStrip(spells, "spells")}` : ""}
      ${feed ? `<div class="orn">What happened to you</div><ul class="feed">${feed}</ul>` : ""}
    </div>
  </section>`;
}

// Attacked: the attacker, its skulls, and one big Defend button. ``ready``: false for the first moment, while the
// big screen shows the blow land (the button is there but not yet live).
function defendScreen(hid, p, ready) {
  const mon = (S.monsters || {})[p.mid], art = monsterArt(mon), h = S.heroes[hid];
  const n = (OPT().defendDice || {})[p.id] ?? h.defend;
  const skulls = Array.from({ length: Math.max(p.hits, 0) }, () => die("skull", 70, { mark: RED })).join("");
  const shields = Array.from({ length: n }, () => '<svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3l7 3v5c0 5-3.5 8-7 10-3.5-2-7-5-7-10V6z" fill="#fff" stroke="#1b1b1b" stroke-width="1.8"/></svg>').join("");
  const who = mon ? theMonster(mon) : "A monster";
  return `<section class="screen defend">
    <header class="mini">${medal(heroArt(hid), 40)}<b>${esc((HERO_META[hid] || {}).label || hid)}</b><span class="row">${hearts(h.body, h.maxBody, 16)}</span></header>
    <div class="attacker">
      <div class="kicker">Attacked</div>
      ${portraitBox(art, "foe")}
      <h1>${esc(cap(who))} attacks you</h1>
      <p>${p.hits ? `It rolled ${p.hits} skull${p.hits === 1 ? "" : "s"}` : "It rolled no skulls"}</p>
    </div>
    <div class="dice">${skulls}</div>
    <div class="grow"></div>
    <button type="button" class="btn brass huge" data-act="defend" data-pid="${esc(p.id)}" ${ready ? "" : "disabled"}>
      <span>${ready ? `Roll ${n} Defend ${n === 1 ? "die" : "dice"}` : `${esc(cap(who))} strikes…`}</span><span class="shields">${shields}</span></button>
    <p class="hint">Each white shield blocks one skull.</p>
  </section>`;
}
function theMonster(mon) {
  if (mon.name) return mon.titled ? `the ${mon.name}` : mon.name;
  return `the ${monsterArt(mon).name}`;
}
const cap = s => s ? s[0].toUpperCase() + s.slice(1) : s;

// After a defense: the dice, what got through, and the hearts. ``ev``: the server's "defend" event (S.fx).
function resultScreen(ev) {
  const hid = ev.d.id, h = S.heroes[hid] || {}, roll = ev.def || [];
  const mon = ev.a ? { t: ev.a.t, name: ev.a.name, titled: ev.a.titled } : null;
  let blocks = Math.min(roll.filter(f => f === "white").length, ev.hits);
  const dice = roll.map(f => f === "white" && blocks-- > 0 ? die(f, 64, { mark: "#f0cf78" }) : die(f, 64, { dim: true })).join("");
  const blocked = Math.min(roll.filter(f => f === "white").length, ev.hits);
  const left = ev.left ?? h.body, max = h.maxBody ?? left;
  const head = ev.dmg ? `You lose ${ev.dmg} Body` : "You take no damage";
  const sub = ev.fell ? "You have fallen! Only healing magic or a potion can save you now."
    : `${blocked} of ${ev.hits} skull${ev.hits === 1 ? "" : "s"} blocked`;
  return `<section class="screen result">
    <header class="mini">${mon ? medal(monsterArt(mon), 40, { ring: RED }) : ""}<b>${esc(cap(mon ? theMonster(mon) : "The attack"))}'s attack</b><span class="muted">${ev.hits} skull${ev.hits === 1 ? "" : "s"}</span></header>
    <div class="panel rolled"><div class="orn">You rolled</div><div class="dice">${dice}</div></div>
    <div class="outcome">
      <div class="medalwrap">${medal(heroArt(hid), 132, ev.dmg ? { ring: RED, glow: "rgba(224,74,74,.55)" } : {})}${ev.dmg ? `<span class="dmg">-${ev.dmg}</span>` : ""}</div>
      <h1>${esc(head)}</h1>
      <div class="row">${hearts(left, max, 26, ev.dmg)}</div>
      <p>${esc(sub)}</p>
    </div>
    <div class="grow"></div>
    <button type="button" class="btn stone" data-act="back">Back to my hero</button>
    <p class="hint small">Goes back by itself in a few seconds</p>
  </section>`;
}

// The full-size card, over everything. ``list``: the cards it pages through; ``i``: the one shown.
function cardView(list, i, owner) {
  const c = list[i];
  if (!c) return "";
  const thumbs = list.length > 1 ? `<div class="thumbs">${list.map((x, k) => `<button type="button" class="thumb${k === i ? " on" : ""}" data-act="cardto" data-i="${k}" aria-label="${esc(x.name)}">${cardImg(x)}</button>`).join("")}</div>` : "";
  return `<div class="cvhead">${owner ? medal(heroArt(owner), 40) : ""}<span class="cvwho">${esc(owner ? `${theHero(owner, true)} carries` : "")}</span>
      <button type="button" class="iconbtn" data-act="cardclose" aria-label="Close">${icon("close", 20)}</button></div>
    <div class="cvcard">${cardImg(c, "big")}${c.stamp ? `<span class="stamp">${esc(c.stamp)}</span>` : ""}</div>
    ${thumbs}`;
}

// The menu: change hero, sound.
function menuSheet(sound) {
  return `<div class="sheetbox" role="dialog" aria-label="Menu">
    <div class="grab"></div>
    <button type="button" class="btn stone" data-act="change">${icon("swap", 20)}Change hero</button>
    <button type="button" class="btn stone" data-act="sound" aria-pressed="${sound}">${icon(sound ? "sound" : "mute", 20)}Sound ${sound ? "on" : "off"}</button>
    <button type="button" class="btn ghost" data-act="menuclose">Close</button>
  </div>`;
}

export { cardView, defendScreen, heroCards, heroScreen, joinScreen, menuSheet, resultScreen, spellCards, waitScreen };
