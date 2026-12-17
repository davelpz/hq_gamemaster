// board3d/smoke.js: the spells of smoke (issue #146): the summonings, where monsters climb out of it, and Escape, where
// the caster sinks away in it.
//
// What it owns: the smoke and its light. What it does not own: the particle pools and the lamp (particles.js), the
// figures climbing and sinking (anim.js), or who comes and when they show (the server, and js/board/fx.js playSummon and
// playEscape). Escape is told one square only, the one the caster leaves: where it went is Zargon's secret.

import { opt, wake } from "./core.js";
import { sink } from "./anim.js";
import { fireLight } from "./lights.js";
import { blaze, BUDGET, emit, emitFor, rnd } from "./particles.js";

// Smoke is painted over the picture (not added to it), so dark smoke needs the glow in it and the lamp to be seen.
// Violet for Zargon's own magic, grave green for the undead; never red, which reads as fire.
const VIOLET = { smoke: [.06, .042, .088], glow: [.9, .3, 1.9], lamp: "#8f6bff" };
const GRAVE = { smoke: [.036, .07, .042], glow: [.25, 1.5, .4], lamp: "#62d884" };
const TURN = Math.PI * 2;
// A puff's own shade: smoke of one colour is a flat mist, dark and light puffs side by side billow.
const shade = ([r, g, b]) => { const k = Math.random() < .3 ? rnd(1.6, 2.6) : rnd(.15, .8); return [r * k, g * k, b * k]; };
const LIFE = 1.3;                            // seconds a puff lives, about

// Smoke boils up on each of `squares`, `gap` seconds after one another, for `dur` seconds each.
function billow(squares, gap, dur, rate, look) {
  // All of them together stay inside the pool, or the last squares would get none.
  const light = opt.gfx === "light", room = BUDGET[light ? "light" : "full"].smoke * .85;
  const each = Math.min(rate, room / (squares.length * LIFE)), total = (squares.length - 1) * gap + dur, size = light ? 1.5 : 1;
  emitFor(total, each, (n, t) => {
    const s = t * total;
    squares.forEach(([x, y], i) => {
      if (s < i * gap || s > i * gap + dur) return;
      const cx = x + .5, cz = y + .5;
      for (let k = 0; k < n; k++) {
        const a = Math.random() * TURN, r = rnd(0, .36);
        emit("smoke", cx + Math.cos(a) * r, rnd(.04, .3), cz + Math.sin(a) * r, 0, rnd(.2, .95), 0, rnd(.7, 1.3) * LIFE,
             .42 * size, .95 * size, ...shade(look.smoke), .8, 0, .7, 0, rnd(.8, 2.2), cx, cz);
        if (k % 3 === 0) emit("glow", cx + Math.cos(a) * .34, rnd(.03, .4), cz + Math.sin(a) * .34, 0, rnd(.5, 1.3), 0, rnd(.5, 1.1),
                              .07, .02, ...look.glow, .9, 0, .3, 0, rnd(1.5, 3), cx, cz);
      }
    });
  });
  return total;
}
// The light in it: up with the smoke, out with it, over the middle of the squares.
function glow(squares, total, strength, look) {
  const mid = i => squares.reduce((sum, sq) => sum + sq[i] + .5, 0) / squares.length;
  fireLight.position.set(mid(0), 1.3, mid(1));
  blaze(total + .7, s => strength * Math.min(1, s / .5) * Math.min(1, (total + .7 - s) / .8), look.lamp);
  wake((total + 2.2) * 1000);
}

const GATHER = 750;                          // ms of smoke on a square before anybody climbs out of it
const summon = look => ({ squares = [], gap = 0 }) => {
  if (!squares.length) return 0;             // no free square near the caster: nobody comes
  glow(squares, billow(squares, gap / 1000, 1.8, 115, look), 8, look);
  return GATHER;
};
function escape({ at, id }) {
  const [x, z] = [at[0] + .5, at[1] + .5], dur = 1.5;
  billow([at], 0, dur, 190, VIOLET);
  glow([at], dur, 8, VIOLET);
  sink(id, 2100);
  // It closes over the caster and rolls away along the floor.
  let rolled = false;
  emitFor(dur, 0, (_, t) => {
    if (rolled || t < .95) return;
    rolled = true;
    for (let i = 0; i < 44; i++) {
      const a = i / 44 * TURN, v = rnd(.7, 1.3);
      emit("smoke", x + Math.cos(a) * .15, rnd(.05, .18), z + Math.sin(a) * .15, Math.cos(a) * v, rnd(0, .12), Math.sin(a) * v, rnd(.9, 1.6),
           .42, .9, ...shade(VIOLET.smoke), .7, 0, 1.6);
    }
  });
  return 1560;                               // the caster is under the floor (anim.js sink: 72% of 2100 ms)
}

const SMOKES = { summon: summon(VIOLET), summonUndead: summon(GRAVE), escape };
// r: {fx, at, squares, gap, id}. Returns the ms until the monsters may climb out, or the caster is gone; 0 when the spell
// is not one of these.
const castSmoke = r => (r && r.at && SMOKES[r.fx] ? SMOKES[r.fx](r) : 0);
export { castSmoke };
