// board3d/storm.js: the two spells that strike everybody in their way (issue #146): Firestorm fills the caster's room
// with fire, Lightning Bolt runs from the caster down a line of squares.
//
// What it owns: how those two look. What it does not own: the particle pools and the lamp (particles.js), the fire on the
// graphics card (gpufire.js), or who is struck and when that shows (the server, and js/board/fx.js playAreaSpell). The
// room's shape is the printed board's (layout.js); the bolt's path comes from the server, cut off where the heroes have
// not explored, so nothing here can tell more than the event does.

import * as THREE from "three";
import { H, reg, W } from "../layout.js";
import { reducedMotion, wake } from "./core.js";
import { effect } from "./anim.js";
import { roomFire } from "./gpufire.js";
import { fireLight } from "./lights.js";
import { blaze, emit, emitFor, fire, LAMP_Y, rnd } from "./particles.js";

// ---------- Firestorm ----------
const ROAR = 1.7;                            // seconds the fire has the screen to itself before anybody's result shows
// Every square of the room that square (x, y) is in.
function roomSquares(x, y) {
  const room = reg(x, y), out = [];
  for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) if (room && reg(i, j) === room) out.push([i, j]);
  return out;
}
// hold: ms the fire goes on burning after the first results, while the heroes roll.
function firestorm({ from, hold = 0 }) {
  const squares = roomSquares(...from);
  if (!squares.length) return 0;
  const xs = squares.map(s => s[0]), ys = squares.map(s => s[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs) + 1, z0 = Math.min(...ys), z1 = Math.max(...ys) + 1;
  const dur = ROAR + 1 + hold / 1000, middle = new THREE.Vector3((x0 + x1) / 2, 0, (z0 + z1) / 2);
  fireLight.position.set(middle.x, LAMP_Y, middle.z);
  blaze(dur + .8, s => (12 + 20 * Math.max(0, 1 - Math.max(0, s - ROAR) / .8)) * Math.min(1, s / .35) * Math.min(1, (dur + .8 - s) / .8));
  const spot = () => { const [x, y] = squares[Math.floor(Math.random() * squares.length)]; return [x + Math.random(), y + Math.random()]; };
  const spark = () => { const [x, z] = spot(); emit("glow", x, rnd(.2, 1), z, rnd(-.3, .3), rnd(1, 2.4), rnd(-.3, .3), rnd(.7, 1.5), .035, .012, 3, .8, .1, 1, .4, .5, .6); };
  // A little inside the walls, so no flame is born in the stone.
  if (roomFire(middle, new THREE.Vector2(x1 - x0 - .3, z1 - z0 - .3), dur)) {
    emitFor(dur, 8 * squares.length, n => { for (let i = 0; i < n; i++) spark(); });
  } else {
    // Without the graphics card's fire: as many flames as the pool has room for, taller while it roars.
    const rate = Math.min(4200, 260 * squares.length);
    emitFor(dur, rate, (n, t) => {
      const high = t * dur < ROAR ? 1 : .6;
      for (let i = 0; i < n; i++) {
        const [x, z] = spot();
        fire(x, .05, z, rnd(-.2, .2), rnd(1, 2.6) * high, rnd(-.2, .2), rnd(.35, .7), .5, .12, -.4, .6);
      }
    });
    emitFor(dur, 2 * squares.length, n => { for (let i = 0; i < n; i++) spark(); });
  }
  wake((dur + 2.5) * 1000);
  return ROAR * 1000;
}

// ---------- Lightning Bolt ----------
// The bolt is a chain of thin rods, bent anew every STRIKE_MS, with a few short side branches: a white-hot core inside a
// blue glow, each one instanced mesh. BLUE is brighter than white, so the bloom (post.js) spreads it.
const GATHER = .55, CRACKLE = .9;            // seconds: sparks gather at the caster, then the bolt
const STRIKE_MS = 70, BENDS = 6;             // how often it bends anew; how many rods to a square
const BLUE = [.35, .95, 3.6];
const rod = new THREE.CylinderGeometry(1, 1, 1, 5, 1, true);
const UP = new THREE.Vector3(0, 1, 0);
function rods(n, color, opacity) {
  const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide });
  const mesh = new THREE.InstancedMesh(rod, mat, n);
  mesh.frustumCulled = false;                 // its bounds are one rod at the origin
  mesh.renderOrder = 6;
  mesh.userData.shared = true;                // the rod's shape is kept for the next bolt
  return mesh;
}
// A jagged line from a to b: its points, at most `wild` off the straight one, less towards the ends.
function jagged(a, b, n, wild) {
  return Array.from({ length: n + 1 }, (_, i) => {
    const t = i / n, off = wild * Math.min(1, 4 * t, 4 * (1 - t));
    return a.clone().lerp(b, t).add(new THREE.Vector3(rnd(-off, off), rnd(-off, off), rnd(-off, off)));
  });
}
const one = new THREE.Object3D(), along = new THREE.Vector3();
function layRod(mesh, i, a, b, thick) {
  along.subVectors(b, a);
  one.position.addVectors(a, b).multiplyScalar(.5);
  one.quaternion.setFromUnitVectors(UP, along.clone().normalize());
  one.scale.set(thick, along.length() * 1.04, thick);
  one.updateMatrix();
  mesh.setMatrixAt(i, one.matrix);
}
// path: the squares it crosses, from the one next to the caster.
function lightning({ from, path }) {
  const a = new THREE.Vector3(from[0] + .5, .75, from[1] + .5);
  fireLight.position.set(a.x, 1.4, a.z);
  emitFor(GATHER, 130, n => {                 // blue sparks drawn in to the caster's hands
    for (let i = 0; i < n; i++) {
      const w = Math.random() * Math.PI * 2, r = rnd(.35, .7), y = rnd(.3, 1.2), life = rnd(.18, .35);
      emit("glow", a.x + Math.cos(w) * r, y, a.z + Math.sin(w) * r, -Math.cos(w) * r / life, (a.y - y) / life, -Math.sin(w) * r / life, life, .035, .05, ...BLUE, 1);
    }
  });
  wake((GATHER + CRACKLE) * 1000 + 900);
  if (!path || !path.length) { blaze(GATHER, s => 8 * s / GATHER, "#8fb4ff"); return GATHER * 1000; }   // it struck the wall beside the caster

  const last = path[path.length - 1], before = path[path.length - 2] || from;
  // It runs on to the far edge of its last square, where the wall is.
  const b = new THREE.Vector3(last[0] + .5 + (last[0] - before[0]) * .45, .7, last[1] + .5 + (last[1] - before[1]) * .45);
  const way = b.clone().sub(a), len = way.length(), n = Math.max(4, Math.round(len * BENDS)), BRANCH = 5, branches = Math.max(2, Math.round(len));
  const count = n + branches * BRANCH, core = rods(count, new THREE.Color(1.5, 2.2, 4), 1), glow = rods(count, new THREE.Color(...BLUE), .3);
  const g = new THREE.Group();
  g.add(core, glow);
  const still = reducedMotion();              // one shape that fades, no flicker
  let shape = -1;
  function bend() {
    const pts = jagged(a, b, n, .13);
    for (let i = 0; i < n; i++) { layRod(core, i, pts[i], pts[i + 1], .008); layRod(glow, i, pts[i], pts[i + 1], .03); }
    for (let k = 0; k < branches; k++) {
      const at = pts[1 + Math.floor(Math.random() * (n - 1))];
      const to = at.clone().addScaledVector(way, rnd(.2, .6) / len).add(new THREE.Vector3(rnd(-.5, .5), rnd(-.45, .4), rnd(-.5, .5)));
      const side = jagged(at, to, BRANCH, .07);
      for (let i = 0; i < BRANCH; i++) { layRod(core, n + k * BRANCH + i, side[i], side[i + 1], .004); layRod(glow, n + k * BRANCH + i, side[i], side[i + 1], .014); }
    }
    core.instanceMatrix.needsUpdate = glow.instanceMatrix.needsUpdate = true;
  }
  g.visible = false;
  // Two strokes, the second weaker, as lightning does: no faster flashing than that.
  const stroke = s => (s < 0 ? 0 : Math.max((1 - s / CRACKLE) ** 2, s > .38 ? .75 * (1 - (s - .38) / (CRACKLE - .38)) : 0));
  effect(g, (GATHER + CRACKLE) * 1000, k => {
    const s = k * (GATHER + CRACKLE) - GATHER;
    g.visible = s >= 0;
    if (s < 0) return;
    const now = still ? 0 : Math.floor(s * 1000 / STRIKE_MS);
    if (now !== shape) { shape = now; bend(); }
    const strong = stroke(s);
    core.material.opacity = Math.min(1, strong * 1.4); glow.material.opacity = .34 * strong;
  }, () => { core.dispose(); glow.dispose(); });
  blaze(GATHER + CRACKLE, s => {
    if (s < GATHER) return 8 * s / GATHER;
    fireLight.position.lerpVectors(a, b, .45).y = 1.5;
    return 17 * stroke(s - GATHER);
  }, "#8fb4ff");
  // Sparks off every square it crosses, and off the wall it strikes.
  emitFor(GATHER + .02, 0, (_, t) => {
    if (t < 1) return;
    const spray = (x, y, z, many, fast) => { for (let i = 0; i < many; i++)
      emit("glow", x, y, z, rnd(-fast, fast), rnd(-.3, fast), rnd(-fast, fast), rnd(.3, .8), .04, .012, ...BLUE, 1, 5, .6); };
    for (const [x, y] of path) spray(x + .5 + rnd(-.2, .2), .65, y + .5 + rnd(-.2, .2), 9, 1.5);
    spray(b.x, b.y, b.z, 40, 2.4);
  });
  return GATHER * 1000 + 260;
}

const STORMS = { firestorm, lightning };
// r: {fx, from: [x, y] the caster's square, path, hold}. Returns the ms until its outcome may show, or 0 when the spell is
// not one of these.
const castStorm = r => (r && r.from && STORMS[r.fx] ? STORMS[r.fx](r) : 0);
export { castStorm };
