// board3d/genie.js: the Genie (issue #146). He rises out of blue smoke over the monster he is sent against, or beside the
// door he is to open, waits there while the dice roll, strikes when he is told to, and is gone.
//
// What it owns: his body, his moves and his light. What it does not own: the particle pools and the lamp (particles.js), or
// when he comes and strikes (js/board/fx.js playGenie and fxLunge). His body is the model "genie" when models.json lists
// one; without it he is made of smoke, shaped by where the puffs are born.

import * as THREE from "three";
import { opt, wake } from "./core.js";
import { effect } from "./anim.js";
import { fireLight } from "./lights.js";
import { models } from "./models.js";
import { blaze, emit, rnd } from "./particles.js";

const ARRIVE = .95, STRIKE = .5, FADE = .8;  // seconds: he rises, he strikes, he blows away
const LAST = 15;                             // the longest he waits for his blow, should it never come
const TURN = Math.PI * 2, BLUE = [.2, .38, .8], EYES = [1.4, 2.6, 4];
const smooth = k => { const t = Math.min(1, Math.max(0, k)); return t * t * (3 - 2 * t); };
let here = null;                             // the Genie on the board now: {entry, struck: when he was told to strike}

// ---------- The body of smoke ----------
// Where a puff is born, in the Genie's own space (he faces +z, his feet, or tail, at 0), and how big it is.
// hit: 0 with the fist raised, 1 at the end of the blow.
const along = (pts, t) => {                   // the point t of the way along a chain of points
  const s = Math.min(.9999, t) * (pts.length - 1), i = Math.floor(s), u = s - i;
  return pts[i].map((v, k) => v + (pts[i + 1][k] - v) * u);
};
const mixTo = (a, b, k) => a.map((v, i) => v + (b[i] - v) * k);
function bodyPoint(s, hit) {
  const pick = Math.random(), t = Math.random();
  if (pick < .3) {                           // the tail: a twist, thin at the bottom
    const a = t * 6 - s * 4, r = .16 * Math.sin(Math.PI * Math.min(1, t * .9 + .1));
    return [Math.cos(a) * r, t * .52, Math.sin(a) * r, .09 + .17 * t];
  }
  if (pick < .62) {                          // belly, chest and shoulders
    const wide = .07 + .16 * t, a = Math.random() * TURN, r = Math.sqrt(Math.random());
    return [Math.cos(a) * r * wide, .5 + .4 * t, Math.sin(a) * r * wide * .55, .17];
  }
  if (pick < .72) { const a = Math.random() * TURN, r = rnd(0, .055); return [Math.cos(a) * r, 1.06 + rnd(-.07, .07), .03 + Math.sin(a) * r, .12]; }
  const right = pick < .87;
  const arm = right ? [[-.22, .85, 0], mixTo([-.4, .93, .02], [-.26, .78, .3], hit), mixTo([-.34, 1.24, .08], [-.06, .55, .62], hit)]
    : [[.22, .85, 0], [.4, .68, .06], [.36, .52, .26]];
  const [x, y, z] = along(arm, t);
  return [x + rnd(-.02, .02), y + rnd(-.02, .02), z + rnd(-.02, .02), right && t > .8 ? .17 : .11];
}
// n puffs of him. up: how far he has risen (0 to 1); gone: how far he has blown away.
function puffs(g, n, s, up, hit, gone, size) {
  const c = Math.cos(g.rotation.y), q = Math.sin(g.rotation.y);
  for (let i = 0; i < n; i++) {
    const [lx, ly, lz, wide] = bodyPoint(s, hit);
    if (ly > up * 1.35) continue;
    const x = g.position.x + lx * c + lz * q, z = g.position.z - lx * q + lz * c, k = Math.random() < .35 ? rnd(1.5, 2.4) : rnd(.35, 1.1);
    emit("smoke", x, g.position.y + ly, z, rnd(-.06, .06) + gone * rnd(-.7, .7), rnd(.02, .14) + gone * .7, rnd(-.06, .06) + gone * rnd(-.7, .7),
         rnd(.35, .6) + gone * .5, wide * 2.3 * size, wide * 3 * size, BLUE[0] * k, BLUE[1] * k, BLUE[2] * k, .75);
  }
  if (up > .95 && gone < .2) for (const side of [-.028, .028]) {
    const lx = side, lz = .1;
    emit("glow", g.position.x + lx * c + lz * q, g.position.y + 1.08, g.position.z - lx * q + lz * c, 0, 0, 0, .07, .045, .04, ...EYES, 1);
  }
}

// ---------- He comes ----------
// r: {from: the caster's square, at: the monster's square or the middle of the door, door: "V" or "H"}. Returns the ms
// until he has risen; 0 when the spell is not his.
function genie(r) {
  if (!r || r.fx !== "genie" || !r.at) return 0;
  if (here) here.entry.dur = 0;
  const target = new THREE.Vector3(r.at[0] + .5, 0, r.at[1] + .5), from = new THREE.Vector3(r.from[0] + .5, 0, r.from[1] + .5);
  const way = target.clone().sub(from);      // from the caster's side to what he strikes
  if (r.door === "V") way.z = 0;             // square on to the door
  if (r.door === "H") way.x = 0;
  if (way.lengthSq() < .01) way.set(0, 0, 1);
  way.normalize();
  const high = r.door ? .12 : .3;            // on his tail, just off the floor
  const spot = target.clone().addScaledVector(way, r.door ? -.5 : -.58);      // on the caster's side of the monster
  const g = new THREE.Group(), body = models.genie ? models.genie.clone() : null;
  const size = body ? body.scale.x : 1;      // models.js sets each model's height with its scale: keep it
  if (body) g.add(body);
  g.userData.shared = true;
  g.position.copy(spot);
  g.rotation.y = Math.atan2(way.x, way.z);
  const me = { entry: null, struck: null, light: 0 }, light = opt.gfx === "light";
  let before = 0, owed = 0;
  me.entry = effect(g, LAST * 1000, k => {
    const s = k * LAST, dt = Math.min(.1, s - before);
    before = s;
    if (me.struck === null && s > LAST - STRIKE - FADE - .2) me.struck = s;
    if (me.struck === Infinity) me.struck = s;                      // told to strike since the last frame
    const since = me.struck === null ? 0 : s - me.struck, hit = me.struck === null ? 0 : Math.sin(Math.PI * Math.min(1, since / STRIKE));
    const up = smooth(s / ARRIVE), gone = smooth((since - STRIKE) / FADE);
    g.position.copy(spot).addScaledVector(way, hit * .35);
    g.position.y = high + Math.sin(s * 2.4) * .03;
    me.light = up * (1 - gone);
    if (body) { const big = Math.max(.001, up * (1 - gone)); body.scale.setScalar(size * big); g.rotation.x = hit * .25; }
    // With a model the smoke is only what he comes out of and goes away in.
    const rate = (light ? 170 : 560) * (body ? (up < 1 || gone > 0 ? .6 : .06) : 1) * (1 - gone);
    owed += rate * dt;
    const n = Math.floor(owed);
    owed -= n;
    puffs(g, n, s, Math.max(.12, up), hit, gone, light ? 1.5 : 1);
    if (me.struck !== null && since > STRIKE + FADE) me.entry.dur = 0;
    wake(120);
  }, () => { me.light = 0; if (here === me) here = null; });
  here = me;
  fireLight.position.set(spot.x, high + 1.3, spot.z);
  blaze(LAST, () => 9 * me.light, "#6fa8ff");
  return ARRIVE * 1000 + 350;
}
// He strikes what he came for, then blows away.
function strike() { if (here && here.struck === null) { here.struck = Infinity; wake(300); } }

export { genie, strike };
