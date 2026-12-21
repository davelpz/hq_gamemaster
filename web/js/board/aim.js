// board/aim.js: choosing who a spell or an item is for, on the map (issue #180): which figures and doors it can be used
// on now, the words that go with it, and the marks over a flat map (everything else dimmed, a red ring round a monster, a
// green one round a hero, gold round the one chosen). Dave, 20 Dec 2026: with three goblins in a room nothing told the
// Wizard's player which goblin they were about to burn.
//
// What it owns: those three things, for the big screen and the phone alike. What it does not own: the choice itself
// (``ui.aim`` on the big screen, target.js; ``phone.aim`` on the phone, main.js), the bar with Cancel and Cast it, the
// rings in 3D (board3d/aim.js), or any rule: who is offered is ``targets`` in the spell's or item's options
// (hqgm/rules/options.py card_targets), and the server checks again when it is cast. It touches no page, as the phone
// loads it too.
//
// An aim is {hero, kind: "spell" | "item", name, chosen: a target's key or null, msg: why the server refused, sending}.
// A target's key says what it is: "m:go1" a monster, "h:elf" a hero, "d:V:3:4" a door (board3d/anim.js names its figures
// the same way).
import { CS, esc, HERO_META, heroOpt, monsterName, parseDoor, S, theHero, theMonster, TOPT } from "./core.js";

const RED = "#ff5a4f", GREEN = "#5fd07a", GOLD = "#ffd76a";

// The options of the card being used, while it can still be used: a spell on the caster's own turn with the action left,
// an item as long as the hero has it. Null otherwise.
function aimCard(aim) {
  if (!aim || !S || !S.heroes || !S.heroes[aim.hero] || (S.pending || []).length) return null;
  const o = heroOpt(aim.hero);
  if (aim.kind === "item") return (o.items || []).find(i => i.name === aim.name && i.use && i.targets) || null;
  const to = TOPT();
  if (S.phase !== "heroes" || S.active !== aim.hero || !to || !to.canCast || S.turn.actionDone) return null;
  return (o.spells || []).find(c => c.name === aim.name && !c.used) || null;
}
// Who and what it can be used on now: [{key, kind: monster | hero | door, id, x, y (the middle, in squares), name, the
// (in a sentence), n (its number), m (the monster), vert (a door in an upright wall)}], monsters left to right. Null when
// the card cannot be used any more.
function aimList(aim) {
  const card = aimCard(aim), t = card && card.targets;
  if (!t) return null;
  const mons = t.monsters.map(id => (S.monsters || {})[id]).filter(Boolean).sort((a, b) => a.x - b.x || a.y - b.y);
  return [
    ...mons.map(m => ({ key: `m:${m.id}`, kind: "monster", id: m.id, x: m.x + .5, y: m.y + .5, name: monsterName(m), the: theMonster(m), n: m.n, m })),
    ...t.heroes.map(id => ({ key: `h:${id}`, kind: "hero", id, x: S.heroes[id].x + .5, y: S.heroes[id].y + .5,
      name: HERO_META[id].label, the: id === aim.hero ? "yourself" : theHero(id) })),
    ...t.doors.map(parseDoor).map(d => ({ key: `d:${d.key}`, kind: "door", id: d.key, vert: d.d === "V",
      x: d.d === "V" ? d.x : d.x + .5, y: d.d === "V" ? d.y + .5 : d.y, name: "Closed door", the: "this door" })),
  ];
}
const newAim = (hero, kind, name) => ({ hero, kind, name, chosen: null, msg: "", sending: false });
function chooseAim(aim, key) { if (aim && !aim.sending) { aim.chosen = key; aim.msg = ""; } }
// The intent that does it: [action, args].
function aimIntent(aim) {
  const at = aim.chosen.slice(2), door = aim.chosen.startsWith("d:");
  return aim.kind === "item" ? ["use_item", { hero: aim.hero, item: aim.name, target: at }]
    : ["cast_spell", { hero: aim.hero, spell: aim.name, ...(door ? { door: at } : { target: at }) }];
}

// ---------- the words ----------
// Why there is nothing to choose.
const aimNobody = aim => aim.kind === "item" ? `There is nobody to use the ${aim.name} on right now.`
  : `${theHero(aim.hero, true)} can see nobody to cast ${aim.name} on.`;
// What to do now: {title, sub, count: {who, n} | null}. ``tap``: the word for pointing ("Click", "Tap"); ``count``: how
// many monsters the caster can see (the phone says "You").
function aimWords(aim, list, tap) {
  const t = list.find(x => x.key === aim.chosen), kinds = new Set(list.map(x => x.kind));
  if (!t) {
    const what = kinds.has("hero") ? "a hero with a green ring"
      : kinds.has("monster") ? `a monster with a red ring${kinds.has("door") ? ", or a closed door" : ""}` : "a closed door";
    const mons = list.filter(x => x.kind === "monster").length;
    return { title: `${aim.name}: choose a target`, sub: `${tap} ${what}.`,
      count: aim.kind === "spell" && mons ? { who: theHero(aim.hero, true), n: mons } : null };
  }
  // "To change, click another goblin": the word that fits every other one that can be chosen of its kind.
  const others = list.filter(x => x !== t && x.kind === t.kind);
  const alike = t.m && !t.m.name && others.some(x => !x.m.name && x.m.t === t.m.t);
  const other = !others.length ? "" : alike ? t.name.replace(/ \d+$/, "").toLowerCase() : t.kind;
  return { title: t.kind === "door" ? `${aim.name}: open this door?` : `${aim.name} on ${t.the}?`,
    sub: other ? `To change, ${tap.toLowerCase()} another ${other}.` : "", count: null };
}

// ---------- the marks on a flat map ----------
// A monster's number beside its token, in the map's units. ``on``: the chosen one, in gold.
function numberBadge(cx, cy, n, on = false) {
  const x = cx + 12, y = cy - 13, r = on ? 9.5 : 8.5;
  return `<g class="numb" pointer-events="none"><circle cx="${x}" cy="${y}" r="${r}" fill="${on ? GOLD : "#1b131c"}" stroke="${on ? "#fff3cf" : "#e8d3a0"}" stroke-width="1.5"/>`
    + `<text x="${x}" y="${y + r * .42}" text-anchor="middle" font-size="${(r * 1.35).toFixed(1)}" font-weight="800" fill="${on ? "#231a08" : "#fff"}">${n}</text></g>`;
}
// Everything over the map while a target is chosen: the dark over the rest (it also takes the clicks, so nothing under it
// answers), the rings, and what can be clicked, marked data-aim with its key (``attrs``: more attributes for those).
// ``size``: the map's width and height in its units. ``at``: where a figure is really drawn when it is not in the middle
// of its square (heroes sharing the stairs), by key.
function aimLayer(list, chosen, size, attrs = "", at = {}) {
  const spot = t => at[t.key] || [t.x * CS, t.y * CS];
  const box = (t, pad) => {
    const [x, y] = spot(t), w = (t.vert ? 12 : 26) + pad, h = (t.vert ? 26 : 12) + pad;
    return `x="${x - w / 2}" y="${y - h / 2}" width="${w}" height="${h}" rx="5"`;
  };
  const hole = t => t.kind === "door" ? `<rect ${box(t, 14)} fill="#000"/>` : `<circle cx="${spot(t)[0]}" cy="${spot(t)[1]}" r="21.5" fill="#000"/>`;
  const whole = `x="${-CS}" y="${-CS}" width="${size[0] + 2 * CS}" height="${size[1] + 2 * CS}"`;
  const marks = list.map(t => {
    const on = t.key === chosen, [x, y] = spot(t), col = on ? GOLD : t.kind === "hero" ? GREEN : RED, wide = on ? 4.5 : 3.5;
    const ring = t.kind === "door" ? `<rect ${box(t, 8)} fill="transparent" stroke="${col}" stroke-width="${wide}"/>`
      : `<circle cx="${x}" cy="${y}" r="18.5" fill="transparent" stroke="${col}" stroke-width="${wide}"/>`;
    const halo = on && t.kind !== "door" ? `<circle cx="${x}" cy="${y}" r="24" fill="none" stroke="#ffe9ae" stroke-width="7" opacity=".35"/>` : "";
    return `<g class="aimpick${on ? " on" : ""}" data-aim="${esc(t.key)}" ${attrs} role="button" aria-label="${esc(t.name)}"${chosen && !on ? ' opacity=".6"' : ""}>${halo}${ring}`
      + `${t.n ? numberBadge(x, y, t.n, on) : ""}<title>${esc(t.name)}</title></g>`;
  });
  return `<g class="aimlayer"><mask id="aimDark" maskUnits="userSpaceOnUse" ${whole}><rect ${whole} fill="#fff"/>${list.map(hole).join("")}</mask>`
    + `<rect ${whole} fill="transparent"/><rect ${whole} fill="#050308" opacity=".55" mask="url(#aimDark)" pointer-events="none"/>${marks.join("")}</g>`;
}

export { aimIntent, aimLayer, aimList, aimNobody, aimWords, chooseAim, newAim, numberBadge };
