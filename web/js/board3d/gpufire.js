// board3d/gpufire.js: spell fire simulated on the graphics card (issue #135 step 6): tens of thousands of small
// flames and a plume of smoke, where particles.js moves a few hundred on the CPU. Only on WebGPU and in full
// graphics; everywhere else (WebGL 2, light graphics, the browser tests) particles.js plays its own fire.
//
// How it works: a "cloud" is a fixed number of particles whose places and speeds live in buffers on the card. Each
// frame one compute shader moves them all and one instanced sprite draws them; the page only sends a few numbers
// (where, and the time). Nothing is read back. Every particle has its own moment of birth within the spell and its
// own length of life, both worked out from its number and the spell's seed, so no list of live ones is kept.
//
// Why the fire is painted over itself (normal blending) and not added up like the glow in particles.js: this many
// additive flames pile up to white, and Dave wants spell fire orange red (15 Dec 2026). Painted, a thick column
// settles on the flames' own colour however many there are.
//
// What it owns: the clouds and how Fire of Wrath looks on the card. What it does not own: when a spell plays and how
// long until it lands (particles.js spell), or the frame loop (board3d.js, through particles.js step).

import * as THREE from "three";
import { cos, float, Fn, hash, If, instancedArray, instanceIndex, mix, mx_noise_vec3, select, sin, smoothstep, uint, uniform,
  uv, vec2, vec3, vec4 } from "three/tsl";
import { backend, opt, renderer, scene } from "./core.js";

// The two clouds of Fire of Wrath. Lengths are in squares, times in seconds; a pair is [least, most], picked per
// particle. dur: how long new particles keep coming, from `delay` on. ring: how far from the square's centre they
// start. rise: upward speed at birth; lift: upward pull; drag: how fast they slow; swirl: sideways pull round the
// column; pinch: pull towards its middle (flames narrow to a tip); gust, grain: strength and fineness of the
// turbulence. size: [at birth, at death], tall: how much higher than wide. colours: birth, middle, death (over 1
// glows). alpha: how solid one particle is. order: drawn after the lower ones.
const FLAME = { count: 24000, delay: 0, dur: 1.15, life: [.35, .95], ring: [.04, .4], y: [.02, .1], rise: [1.4, 3.2], lift: 2.8, drag: .9,
  swirl: 3.2, pinch: 5, gust: 9, grain: 2.6, size: [.085, .03], tall: 1.9,
  colours: [[2.5, .22, .01], [1.7, .13, .006], [.45, .014, .002]], alpha: .3, order: 5 };
const SMOKE = { count: 3000, delay: .35, dur: 1.2, life: [.9, 1.7], ring: [0, .25], y: [.9, 1.5], rise: [.5, 1], lift: .35, drag: .8,
  swirl: 1, pinch: .3, gust: 2.6, grain: 1.3, size: [.14, .5], tall: 1,
  colours: [[.1, .05, .035], [.05, .042, .038], [.035, .032, .03]], alpha: .06, order: 4 };
const lasts = c => c.delay + c.dur + c.life[1];

// Build one cloud from its settings: {kernel: the compute shader, sprite}. The clock and place are shared uniforms.
const at = uniform(new THREE.Vector3()), clock = uniform(0), before = uniform(-1), seed = uniform(0, "uint");
function makeCloud(c) {
  const pos = instancedArray(c.count, "vec4"), vel = instancedArray(c.count, "vec4");   // vec4: no padding to get wrong
  // A steady random number from 0 to 1 for this particle; k picks which one.
  const rand = k => hash(instanceIndex.add(uint(k * 100003)).add(seed));
  const between = (k, [lo, hi]) => mix(float(lo), float(hi), rand(k));
  const born = rand(1).mul(c.dur).add(c.delay), life = between(2, c.life);

  const kernel = Fn(() => {
    const p = pos.element(instanceIndex), v = vel.element(instanceIndex);
    const age = clock.sub(born);
    // Born since the last frame: placed as if it had started at its own moment, so a slow frame leaves no bands.
    If(age.greaterThanEqual(0).and(before.lessThan(born)), () => {
      const a = rand(3).mul(Math.PI * 2), r = between(4, c.ring), up = between(5, c.rise);
      p.assign(vec4(at.add(vec3(cos(a).mul(r), between(6, c.y).add(up.mul(age)), sin(a).mul(r))), 1));
      v.assign(vec4(0, up, 0, 0));
    }).ElseIf(age.greaterThan(0).and(age.lessThan(life)), () => {
      const dt = clock.sub(before);
      const off = p.xz.sub(at.xz);
      const wind = mx_noise_vec3(p.xyz.mul(c.grain).sub(vec3(0, clock.mul(3), 0)).add(float(seed).mul(.001))).mul(c.gust);
      const pull = vec3(off.y.negate().mul(c.swirl).sub(off.x.mul(c.pinch)), c.lift, off.x.mul(c.swirl).sub(off.y.mul(c.pinch)));
      v.xyz.assign(v.xyz.add(pull.add(wind).mul(dt)).mul(float(1).sub(dt.mul(c.drag)).max(0)));
      p.xyz.assign(p.xyz.add(v.xyz.mul(dt)));
      p.y.assign(p.y.max(.02));
    });
  })().compute(c.count);

  const mat = new THREE.SpriteNodeMaterial({ transparent: true, depthWrite: false });
  // t: how far through its life, 0 to 1. Unborn and dead particles are drawn with no size, which costs nothing.
  const t = clock.sub(born).div(life), alive = t.greaterThanEqual(0).and(t.lessThan(1));
  const s = mix(float(c.size[0]), float(c.size[1]), t).mul(mix(.7, 1.3, rand(7)));
  mat.positionNode = pos.toAttribute().xyz;
  mat.scaleNode = select(alive, vec2(s, s.mul(c.tall)), vec2(0));
  const [young, mid, old] = c.colours.map(rgb => vec3(...rgb));
  const colour = mix(mix(young, mid, smoothstep(0, .4, t)), old, smoothstep(.4, 1, t)).mul(mix(.45, 1.35, rand(8)));   // uneven: licks, not a glow
  const solid = smoothstep(0, .12, t).mul(smoothstep(1, .55, t)).mul(c.alpha);
  const spot = float(1).sub(uv().sub(.5).length().mul(2)).max(0);      // soft round edge
  mat.colorNode = vec4(colour.toVarying(), solid.toVarying().mul(spot.mul(spot)));

  const sprite = new THREE.Sprite(mat);
  sprite.count = c.count;
  sprite.frustumCulled = false;             // its own bounds are one point
  sprite.renderOrder = c.order;
  sprite.visible = false;
  sprite.userData.shared = true;
  scene.add(sprite);
  return { kernel, sprite };
}

let clouds = null, broken = false;         // made at the first use; broken: the card refused, so the CPU fire plays
const END = Math.max(lasts(FLAME), lasts(SMOKE));
let time = END, warm = false;              // seconds into the spell; END or more: nothing burning.
                                           // warm: the shaders are built
const gpuFire = () => backend === "webgpu" && opt.gfx !== "light" && !broken;

function show(on) { for (const c of clouds) c.sprite.visible = on; }
function simulate() {
  try { renderer.compute(clouds.map(c => c.kernel)); } catch (e) {
    console.warn("GPU fire is off:", e);
    broken = true;
    time = END;
    show(false);
  }
}
// Build the shaders ahead of the first spell: the first cast used to freeze the picture for a quarter of a second.
// Runs and draws both clouds once with every particle already dead, so nothing shows.
function warmUp() {
  warm = true;
  clouds = [FLAME, SMOKE].map(makeCloud);
  clock.value = before.value = END;
  show(true);
  simulate();
}
// Start the column on square (x, y). One burns at a time: a second cast moves it. False: not on this card.
function column(x, y) {
  if (!gpuFire()) return false;
  if (!warm) warmUp();
  if (broken) return false;
  at.value.set(x + .5, 0, y + .5);
  seed.value = Math.floor(Math.random() * 1e6);
  time = 0;
  clock.value = 0;
  before.value = -1;
  show(true);
  simulate();
  return !broken;
}
// Move the fire on by dt seconds (particles.js step, before the frame is drawn). True while it burns.
function stepFire(dt) {
  if (time >= END) {
    if (!warm && gpuFire()) warmUp();       // drawn by this frame, hidden from the next
    else if (clouds && clouds[0].sprite.visible) show(false);
    return false;
  }
  before.value = clock.value;
  clock.value = time += dt;
  if (time >= END) { show(false); return false; }
  if (dt > 0) simulate();
  return time < END;
}
// For b3d.stats(): how many particles the card is moving now.
const gpuCount = () => (time < END ? FLAME.count + SMOKE.count : 0);

export { column, END as COLUMN_SECONDS, gpuCount, stepFire };
