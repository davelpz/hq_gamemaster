// board3d/dread.js: the last of Zargon's spells (issue #146 step 5): Cloud of Dread, Creeping Grasp, Dreadlights, Fear,
// Command, Channel Dread and Rust. Each has a short effect when it is cast; the five that grip a hero also have a look
// that stays on them until the spell is broken.
//
// What it owns: those cast effects (castDread), and the things a gripped hero wears: the vines of Creeping Grasp, the
// threads of Command and the ring of Dreadlights (props), with what drifts off a hero under Fear, Cloud of Dread or
// Dreadlights (DREAD_DRIFT). What it does not own: which looks a figure has and its coat of paint (magic.js kindsOf,
// SURFACE, from the figure's `effects` alone), the particle pools and the lamp (particles.js), or when a spell plays and
// what its result shows (js/board/fx.js).
//
// Cost: the vines, threads and ring are a few meshes each, so they stay in light graphics and under reduced motion (only
// still there). What drifts needs the frame loop, so it goes with full graphics only (magic.js drifting).

import * as THREE from "three";
import { wake } from "./core.js";
import { canvasTex } from "./materials.js";
import { effect, figGroups } from "./anim.js";
import { blaze, emit, emitFor, LAMP_Y, rnd } from "./particles.js";
import { fireLight } from "./lights.js";

const TURN = Math.PI * 2;
const smoothly = k => { const t = Math.min(1, Math.max(0, k)); return t * t * (3 - 2 * t); };

// ---------- Fear ----------
// Shadows run in from all round and close over the hero. Then the hero is drained pale (magic.js SURFACE.fear) and stands in
// a pool of shadow, with dark wisps creeping up out of it.
const SHADOW = [.02, .01, .03];
function fear(x, z) {
  const dur = 1.2;
  emitFor(dur, 220, (n, t) => {
    for (let i = 0; i < n; i++) {
      const a = Math.random() * TURN, r = rnd(.7, 1) - .4 * t, y = rnd(.1, 1.3);
      emit("smoke", x + Math.cos(a) * r, y, z + Math.sin(a) * r, -Math.cos(a) * .7, -y * .4, -Math.sin(a) * .7, rnd(.8, 1.2),
           .7, 1.05, ...SHADOW, .95, 0, .8, 0, 1.2, x, z);
    }
  });
  wake(dur * 1000 + 1300);
  return 1300;
}

// ---------- Command ----------
// Red threads come down from above and tie onto the hero's head and hands, like a puppet's; they stay while Zargon has
// them. The threads fade out as they go up, so nobody sees what holds them.
const threadTex = canvasTex(8, 128, (g, w, h) => {
  const up = g.createLinearGradient(0, 0, 0, h);         // the picture's top is the thread's end on the hero
  up.addColorStop(0, "rgba(255,255,255,1)"); up.addColorStop(.6, "rgba(255,255,255,.55)"); up.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = up; g.fillRect(0, 0, w, h);
});
// Length 1 from its top end (y 0) to the hero's end (y 1), which is the picture's top: opaque there, fading upwards.
const threadGeo = new THREE.CylinderGeometry(.009, .009, 1, 5, 1, true).translate(0, .5, 0);
// Where each thread is tied on (as the model faces, +z ahead, its right hand towards -x) and where it goes up to.
const TIES = [[0, 1.02, 0, 0, 2.7, -.05], [-.24, .62, .06, -.12, 2.6, .05], [.24, .62, .06, .12, 2.6, .05], [0, .85, -.12, 0, 2.65, -.18]];
const AXIS = new THREE.Vector3(0, 1, 0);       // the thread geometry's length, before it is turned
// The threads as a group on the figure's square, turned as its model is (turn). grown(0 to 1): how far down they reach.
function threads(turn = 0) {
  const g = new THREE.Group(), mat = new THREE.MeshBasicMaterial({ map: threadTex, color: "#ff3524", transparent: true,
    depthWrite: false, blending: THREE.AdditiveBlending });
  g.rotation.y = turn;
  const lines = TIES.map(([x, y, z, tx, ty, tz]) => {
    const top = new THREE.Vector3(tx, ty, tz), way = new THREE.Vector3(x, y, z).sub(top), m = new THREE.Mesh(threadGeo, mat);
    m.position.copy(top);
    m.quaternion.setFromUnitVectors(AXIS, way.clone().normalize());            // from the top down to where it is tied
    m.userData.shared = true;
    m.renderOrder = 3;
    g.add(m);
    return { m, length: way.length() };
  });
  const grown = k => { for (const l of lines) l.m.scale.y = Math.max(.001, l.length * k); };
  grown(1);
  return { g, grown, sway: s => { g.rotation.x = Math.sin(s * 1.3) * .03; g.rotation.z = Math.sin(s * 1.7 + 1) * .03; },
    fade: k => { mat.opacity = k; } };
}
function command(x, z, r) {
  const dur = 1.4, t = threads(turnOf(r.id));
  t.g.position.set(x, 0, z);
  effect(t.g, dur * 1000, k => { const s = k * dur; t.grown(smoothly(s / .9)); t.fade(Math.min(1, (dur - s) / .25)); });
  emitFor(.9, 40, (n, f) => {                // sparks run down the threads as they come
    for (let i = 0; i < n; i++) {
      const [tx, ty, tz] = TIES[Math.floor(Math.random() * TIES.length)];
      emit("glow", x + tx, ty - (ty - 1) * f, z + tz, 0, -1.6, 0, rnd(.3, .5), .05, .02, 1.6, .2, .12, .9);
    }
  });
  wake(dur * 1000 + 600);
  return 1300;
}
// Which way the hero's model faces (0 when it is not built).
function turnOf(id) {
  const g = id && figGroups.get("h:" + id), model = g && g.getObjectByName("model");
  return model ? model.rotation.y : 0;
}
// How tall the hero's model stands (1 when it is not built): a Dwarf's helmet is lower than a Barbarian's.
const box = new THREE.Box3();
function heightOf(id) {
  const g = id && figGroups.get("h:" + id), model = g && g.getObjectByName("model");
  return model ? Math.max(.4, box.setFromObject(model).max.y - g.position.y) : 1;
}

// ---------- Dreadlights ----------
// Ghostly green flames rise round the hero, and a ring of them stays at their feet.
const GHOST = [.22, 1.05, .42];
const ringTex = canvasTex(128, 128, (g, w, h) => {
  const glow = g.createRadialGradient(w / 2, h / 2, w * .2, w / 2, h / 2, w / 2);
  glow.addColorStop(0, "rgba(255,255,255,0)"); glow.addColorStop(.55, "rgba(255,255,255,.9)"); glow.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = glow; g.fillRect(0, 0, w, h);
});
const ringGeo = new THREE.PlaneGeometry(1, 1).rotateX(-Math.PI / 2);
function flameRing() {
  const mat = new THREE.MeshBasicMaterial({ map: ringTex, color: "#4dff7a", transparent: true, opacity: .55, depthWrite: false,
    blending: THREE.AdditiveBlending }), m = new THREE.Mesh(ringGeo, mat);
  m.position.y = .03;
  m.scale.set(1, 1, 1);
  m.userData.shared = true;
  m.renderOrder = 2;
  return { g: m, flicker: s => { mat.opacity = .45 + .12 * Math.sin(s * 9) + .08 * Math.sin(s * 23 + 2); } };
}
function tongue(x, z, up) {               // one green flame on the ring round (x, z), turning round it
  const a = Math.random() * TURN, r = rnd(.3, .4);
  emit("glow", x + Math.cos(a) * r, .05, z + Math.sin(a) * r, 0, up, 0, rnd(.5, .9), .24, .04, ...GHOST, .6, 0, .6, 0, 2.6, x, z);
}
function dreadlights(x, z) {
  const dur = 1.3;
  fireLight.position.set(x, LAMP_Y, z);
  blaze(dur + .6, s => 2 * Math.min(1, s / .3) * Math.min(1, (dur + .6 - s) / .6), "#5dff8a");
  emitFor(dur, 220, n => { for (let i = 0; i < n; i++) tongue(x, z, rnd(.8, 1.9)); });
  wake(dur * 1000 + 1000);
  return 1300;
}

// The pool of shadow under a frightened hero: black in the middle, fading out past their base.
const poolTex = canvasTex(128, 128, (g, w, h) => {
  const dark = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
  dark.addColorStop(0, "rgba(0,0,0,1)"); dark.addColorStop(.72, "rgba(0,0,0,.92)"); dark.addColorStop(1, "rgba(0,0,0,0)");
  g.fillStyle = dark; g.fillRect(0, 0, w, h);
});
function shadowPool() {
  const mat = new THREE.MeshBasicMaterial({ map: poolTex, color: "#07040a", transparent: true, opacity: .92, depthWrite: false }),
    m = new THREE.Mesh(ringGeo, mat);
  m.position.y = .015;
  m.scale.set(1.7, 1, 1.7);
  m.userData.shared = true;
  m.renderOrder = 1;
  return { g: m, step() {} };
}

// ---------- Creeping Grasp ----------
// Vines burst out of the floor and wind up the hero. If they catch them they stay until cut; if not, they sink back.
const vineMat = new THREE.MeshStandardMaterial({ color: "#2e4419", roughness: .9 });
const leafMat = new THREE.MeshStandardMaterial({ color: "#4a6b22", roughness: .85, side: THREE.DoubleSide });
const leafGeo = new THREE.SphereGeometry(.05, 6, 4).scale(1, .25, .55);
// Three vines, each a curl up round the figure from its own side, and the leaves along it.
const VINES = [0, 2.1, 4.2].map((a0, i) => {
  const turns = (i % 2 ? -1 : 1) * 1.25;
  const at = t => new THREE.Vector3(Math.cos(a0 + t * TURN * turns) * (.3 - .1 * t), t * (.78 + .08 * i), Math.sin(a0 + t * TURN * turns) * (.3 - .1 * t));
  const curve = new THREE.CatmullRomCurve3(Array.from({ length: 16 }, (_, j) => at(j / 15)));
  return { geo: new THREE.TubeGeometry(curve, 48, .022, 5, false), leaves: [.18, .35, .5, .66, .82].map(t => at(t)) };
});
function vines() {
  const g = new THREE.Group();
  for (const v of VINES) {
    const m = new THREE.Mesh(v.geo, vineMat);
    m.userData.shared = true;
    g.add(m);
    v.leaves.forEach((p, j) => {
      const leaf = new THREE.Mesh(leafGeo, leafMat);
      leaf.position.copy(p);
      leaf.rotation.set(.5, j * 1.7, .3 * (j % 2 ? 1 : -1));
      leaf.userData.shared = true;
      g.add(leaf);
    });
  }
  return { g, grown: k => g.scale.set(1, Math.max(.001, k), 1) };
}
const EARTH = [.24, .19, .12];
function grasp(x, z, r) {
  const dur = 1.6, v = vines(), held = r.took !== false;
  v.g.position.set(x, 0, z);
  effect(v.g, dur * 1000, k => {
    const s = k * dur;
    v.grown(held ? smoothly(s / .9) : smoothly(s / .6) * .7 * (1 - smoothly((s - .8) / .6)));
  });
  emitFor(.5, 120, n => {                     // the floor breaks where they come up
    for (let i = 0; i < n; i++) {
      const a = Math.random() * TURN, d = rnd(.15, .38);
      emit("smoke", x + Math.cos(a) * d, .04, z + Math.sin(a) * d, Math.cos(a) * rnd(.2, .6), rnd(.6, 1.4), Math.sin(a) * rnd(.2, .6),
           rnd(.5, .9), .06, .16, ...EARTH.map(c => c * rnd(.7, 1.3)), .8, 3.2, .3);
    }
  });
  wake(dur * 1000 + 900);
  return 1400;
}

// ---------- Channel Dread ----------
// Dark red wisps are drawn out of the hero and across to the caster.
const BLOOD = [.55, .05, .06];
function channel(x, z, r) {
  const dur = 1.3, cx = r.from[0] + .5, cz = r.from[1] + .5, far = Math.hypot(cx - x, cz - z) || 1;
  fireLight.position.set(x, LAMP_Y, z);
  blaze(dur + .5, s => 2 * Math.min(1, s / .3) * Math.min(1, (dur + .5 - s) / .5), "#ff2a2a");
  emitFor(dur, 120, n => {
    for (let i = 0; i < n; i++) {
      const a = Math.random() * TURN, d = rnd(.05, .2), y = rnd(.35, 1), life = rnd(.9, 1.3), sx = x + Math.cos(a) * d, sz = z + Math.sin(a) * d;
      const vx = (cx - sx) / life, vz = (cz - sz) / life, vy = (.75 - y) / life + rnd(-.1, .1);
      if (i % 2) emit("glow", sx, y, sz, vx, vy, vz, life, .13, .04, 1.5, .12, .1, .8);
      else emit("smoke", sx, y, sz, vx, vy, vz, life, .2, .35 + .1 * far, ...BLOOD, .6);
    }
  });
  wake(dur * 1000 + 1400);
  return 1500;
}

// ---------- Rust ----------
// Orange flakes fall off the sword, at the weapon hand, or off the helmet.
const RUST = [.85, .4, .12];
function rust(x, z, r) {
  const helmet = r.item === "Helmet", a = turnOf(r.id), out = -.24, ahead = .1;
  const px = helmet ? x : x + out * Math.cos(a) + ahead * Math.sin(a), pz = helmet ? z : z - out * Math.sin(a) + ahead * Math.cos(a);
  const tall = heightOf(r.id), y0 = helmet ? tall * .86 : tall * .4, y1 = helmet ? tall * .98 : tall * .85, dur = 1.3;
  emitFor(dur, 200, n => {
    for (let i = 0; i < n; i++) {
      const sx = px + rnd(-.1, .1), sz = pz + rnd(-.1, .1), y = rnd(y0, y1);
      if (i % 4 === 0) emit("glow", sx, y, sz, rnd(-.1, .1), 0, rnd(-.1, .1), rnd(.4, .8), .05, .015, 1.4, .6, .15, .9, 2.5, .5);
      else emit("smoke", sx, y, sz, rnd(-.15, .15), rnd(-.05, .15), rnd(-.15, .15), rnd(.8, 1.3), .06, .08,
                ...RUST.map(c => c * rnd(.6, 1.3)), .95, 1.6, .8, 0, rnd(-3, 3), sx, sz);
    }
  });
  wake(dur * 1000 + 1300);
  return 1400;
}

// ---------- Cloud of Dread ----------
// Purple-black fog rolls out from the caster over the room (or the stretch of corridor it can see: the server's `area`).
const DREAD_FOG = [.15, .07, .2];
function cloudOfDread(x, z, r) {
  const area = r.area && r.area.length ? r.area : [r.at];
  const far = sq => Math.hypot(sq[0] + .5 - x, sq[1] + .5 - z), reach = Math.max(1, ...area.map(far));
  const dur = 2;
  emitFor(dur, 26 * Math.min(area.length, 24), (n, t) => {
    const near = area.filter(sq => far(sq) <= reach * Math.min(1, t * 1.6 + .1));      // it rolls outwards
    for (let i = 0; i < n && near.length; i++) {
      const [sx, sy] = near[Math.floor(Math.random() * near.length)], px = sx + Math.random(), pz = sy + Math.random();
      emit("smoke", px, rnd(.03, .45), pz, rnd(-.15, .15), rnd(.02, .12), rnd(-.15, .15), rnd(1.6, 2.6), .45, 1.1,
           ...DREAD_FOG.map(c => c * rnd(.4, 1.2)), .5, 0, .3);
      if (i % 7 === 0) emit("glow", px, rnd(.1, .6), pz, 0, rnd(.05, .2), 0, rnd(.8, 1.4), .04, .02, .7, .25, 1, .7);
    }
  });
  wake(dur * 1000 + 2600);
  return 1900;
}

// ---------- Casting ----------
const CASTS = { fear, command, dreadlights, grasp, channel, rust, cloudOfDread };
// r: {fx, from: the caster's square, at: the target's, id: the hero's, took, item, area}. Returns the ms until its outcome
// may show, or 0 when the spell is not one of these.
function castDread(r) {
  const play = r && CASTS[r.fx];
  return play && r.at && r.from ? play(r.at[0] + .5, r.at[1] + .5, r) : 0;
}

// ---------- What stays on a gripped hero (magic.js dress) ----------
// Each prop: {g: added to the figure, step(seconds, still)}.
function prop(look, turn) {
  if (look === "grasp") { const v = vines(); return { g: v.g, step() {} }; }
  if (look === "fear") return shadowPool();
  if (look === "command") {
    const t = threads(turn);
    return { g: t.g, step(s, still) { t.sway(still ? 0 : s); } };
  }
  if (look === "dreadlights") {
    const f = flameRing();
    return { g: f.g, step(s, still) { f.flicker(still ? 0 : s); } };
  }
  return null;
}
// What drifts off a hero gripped by one of these, a particle at a time (magic.js stepLooks; full graphics only).
const DREAD_DRIFT = {
  fear(g) {                                    // dark wisps creeping up out of the pool round their feet
    const a = Math.random() * TURN, d = rnd(.3, .5), { x, z } = g.position;
    emit("smoke", x + Math.cos(a) * d, rnd(.03, .15), z + Math.sin(a) * d, -Math.cos(a) * .06, rnd(.15, .3), -Math.sin(a) * .06, rnd(1.6, 2.4),
         .22, .5, ...SHADOW, .6, 0, .2, 0, .5, x, z);
  },
  cloud(g) {                                   // the fog hangs round their feet
    const a = Math.random() * TURN, d = rnd(.1, .45), { x, z } = g.position;
    emit("smoke", x + Math.cos(a) * d, rnd(.03, .35), z + Math.sin(a) * d, 0, rnd(.02, .07), 0, rnd(2.2, 3.2), .4, .9,
         ...DREAD_FOG.map(c => c * rnd(.6, 1.2)), .22, 0, 0, 0, .3, x, z);
  },
  dreadlights(g) { tongue(g.position.x, g.position.z, rnd(.4, .9)); },
};
export { castDread, DREAD_DRIFT, prop };
