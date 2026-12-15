// board3d/lights.js: the torchlight. buildDungeon (dungeon.js) gathers where torches burn (spots); assignLights
// hands them point lights from a pool that only grows, so a reveal never changes the number of lights (which would
// recompile every shader). The flicker is in board3d.js draw. Split out of board3d.js (issue #77).

import * as THREE from "three";
import { controls, opt, scene } from "./core.js";

let torches = [];                         // {light, base, phase, t0}: the lit torches, flickered by draw
// Where the torches burn ({x, y, z, color, base, dist, phase}), gathered by buildDungeon. Full graphics give every
// spot a light; light graphics only the LIGHT_NEAR nearest the camera's target, handed out again as the camera
// moves (draw). Either way the pool keeps the number of lights fixed, so nothing is recompiled on the way.
let spots = [], assignedAt = null;
const LIGHT_NEAR = 10;
function assignLights() {
  for (const t of torches) t.light.intensity = 0;
  lightsUsed = 0; torches = [];
  let list = spots;
  if (opt.gfx === "light") {
    const t = controls.target, d = sp => (sp.x - t.x) ** 2 + (sp.z - t.z) ** 2;
    list = [...spots].sort((a, b) => d(a) - d(b)).slice(0, LIGHT_NEAR);
    assignedAt = t.clone();
  }
  const gain = opt.gfx === "light" ? 1 : LIGHTING.full.torch;
  for (const sp of list) {
    const l = poolLight(sp.color, sp.base * gain, sp.dist);
    if (!l) break;
    l.position.set(sp.x, sp.y, sp.z);
    torches.push({ light: l, base: sp.base * gain, phase: sp.phase, t0: sp.t0 || 0 });
  }
}
// How the dungeon is lit in each graphics mode (setGraphics, assignLights): `fill` the cool light from everywhere,
// `sun` the warm overhead light that casts the shadows, `torch` how much stronger the torches burn than their
// base. Full graphics (issue #58): dark, lit by the torches, with the glow (post.js) on the flames. Light graphics
// keep the even light they always had (no glow, and only the nearest torches are lit).
const LIGHTING = {
  full: { fill: 0.4, sun: 0.55, torch: 1.2 },    // Dave, 14 Dec: torches at 1.6 washed colours out to white
  light: { fill: 1.35, sun: 1.6, torch: 1 },
};

// Point lights come from a pool that only grows. three.js rebuilds every material's shader when the number of
// lights in the scene changes, which froze the picture for a moment on every reveal (a walking hero seemed to
// jump: playtest, 2 Dec 2026). Unused lights stay in the scene at intensity 0, so a reveal changes no count;
// the pool grows LIGHT_CHUNK at a time, a handful of times a quest at most. Over LIGHT_MAX, a torch is left out.
const LIGHT_CHUNK = 12, LIGHT_MAX = 72;
const lightPool = [];
let lightsUsed = 0;
function poolLight(color, intensity, distance) {
  if (lightsUsed >= lightPool.length) {
    if (lightPool.length >= LIGHT_MAX) return null;
    for (let i = 0; i < LIGHT_CHUNK; i++) {
      const l = new THREE.PointLight("#ffa24a", 0, 6, 1.6);
      scene.add(l);
      lightPool.push(l);
    }
  }
  const l = lightPool[lightsUsed++];
  l.color.set(color); l.intensity = intensity; l.distance = distance; l.decay = 1.6;
  return l;
}

// Before a dungeon rebuild: put every torch out and forget the spots (buildDungeon gathers them again).
function resetLights() {
  for (const t of torches) t.light.intensity = 0;
  lightsUsed = 0;
  torches = []; spots = [];
}
// Empty the pool, so it regrows to what the graphics mode needs (setGraphics).
function dropLights() {
  for (const l of lightPool) scene.remove(l);
  lightPool.length = 0; lightsUsed = 0; torches = [];
}

export { assignedAt, assignLights, dropLights, LIGHTING, lightPool, lightsUsed, resetLights, spots, torches };
