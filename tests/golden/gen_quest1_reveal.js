// Records what the artifact board's own reveal and line-of-sight code does on Quest 1, as golden data
// for the Python port (hqgm/rules/geometry.py, hqgm/rules/reveal.py; checked by tests/test_rules_reveal.py).
// The browser reveal code was removed in M3, so run it against the last board.js that had it:
//   git show 4727d31:web/js/board.js > board_head.js
//   node tests/golden/gen_quest1_reveal.js board_head.js data/quests/quest1.json tests/golden/quest1_reveal.json
const fs = require("fs");
const [,, boardPath, questPath, outPath] = process.argv;
const src = fs.readFileSync(boardPath, "utf8");
const top = src.slice(0, src.indexOf("// ---------- Movement"));
const quest = JSON.parse(fs.readFileSync(questPath, "utf8"));
const driver = `
function log(msg, quiet) { S.log.push({ m: msg, z: !!quiet }); }
Q = QUEST;
const fresh = () => ({ heroes:{}, monsters:{}, furniture:{}, blocked:{}, doors:{}, rooms:{}, seenM:[], log:[] });
const snap = () => ({ rooms: Object.keys(S.rooms).sort(), doors: Object.entries(S.doors).sort(), blocked: Object.keys(S.blocked).sort(),
  furniture: Object.keys(S.furniture).sort(), monsters: Object.values(S.monsters).map(m => [m.id, m.x, m.y]).sort(), seenM: S.seenM.slice(), log: S.log.map(e => e.m) });
const rock = new Set(Q.rock), blk = new Set(Q.blocked.map(b => b.x+","+b.y));
const standable = []; for (let y=0;y<H;y++) for (let x=0;x<W;x++) if (!rock.has(x+","+y) && !blk.has(x+","+y)) standable.push([x,y]);
const out = { from: [], doors: [], los: [] };
for (const [x,y] of standable) { S = fresh(); revealFrom(x,y); out.from.push({ at:[x,y], ...snap() }); }
for (const d of Q.doors) {
  const [ax,ay,bx,by] = doorCells(d);
  for (const [vx,vy] of [[ax,ay],[bx,by]]) {
    if (!inB(vx,vy) || rock.has(vx+","+vy)) continue;
    S = fresh(); S.doors[d.key] = "open"; revealRoom(reg(ax,ay)); revealRoom(reg(bx,by)); revealFrom(vx,vy);
    out.doors.push({ key: d.key, viewer: [vx,vy], ...snap() });
  }
}
// Line of sight with random door states and figures, deterministic LCG so the file is reproducible.
let seed = 12345; const r = n => { seed = (seed * 1103515245 + 12345) % 2147483648; return seed % n; };
for (let i=0; i<4000; i++) {
  S = fresh(); for (const d of Q.doors) S.doors[d.key] = r(2) ? "open" : "closed";
  const figs = []; for (let k=0;k<6;k++) { const [fx,fy] = standable[r(standable.length)]; figs.push([fx,fy]); S.monsters["m"+k] = {x:fx,y:fy}; }
  const [ax,ay] = standable[r(standable.length)], [bx,by] = standable[r(standable.length)];
  const withF = !!r(2);
  out.los.push({ a:[ax,ay], b:[bx,by], open: Object.keys(S.doors).filter(k => S.doors[k] === "open"), figures: withF ? figs : null, result: los(ax,ay,bx,by,withF) });
}
OUT = out;
`;
const vm = require("vm");
const ctx = { QUEST: quest, OUT: null, console };
vm.createContext(ctx);
vm.runInContext(top + driver, ctx);
fs.writeFileSync(outPath, JSON.stringify(ctx.OUT));
console.log("from", ctx.OUT.from.length, "doors", ctx.OUT.doors.length, "los", ctx.OUT.los.length,
  "los true", ctx.OUT.los.filter(e => e.result).length);
