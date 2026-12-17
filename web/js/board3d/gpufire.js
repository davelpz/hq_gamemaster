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
// What it owns: the clouds and how Fire of Wrath, Ball of Flame and Firestorm look on the card. What it does not own: when a
// spell plays, how long until it lands and the light it throws on the room (particles.js), or the frame loop (board3d.js, through particles.js step).

import * as THREE from "three";
import { abs, cos, float, Fn, hash, If, instancedArray, instanceIndex, mix, mx_noise_vec3, select, sin, smoothstep, sqrt, uint, uniform,
  uv, vec2, vec3, vec4 } from "three/tsl";
import { backend, opt, renderer, scene } from "./core.js";

// The clouds of each spell. Lengths are in squares, times in seconds; a pair is [least, most], picked per particle.
// when they are born: over `dur`, from `delay` on, counted from the start or, with `after`, from the ball's landing;
//   or, with `path`, all along the ball's flight, where the ball is at that moment.
//   With `loop` (seconds, or Infinity) every particle is born again and again as it dies, for as long as the fire burns
//   (the flight), but no longer than `loop`: a fire of any length with a steady number of flames.
// where: `room`: anywhere on the floor of the room, at height y; a `ring` round the square's centre at height y, or a `ball` of that radius round the place.
// how they move: rise: upward speed at birth; burst: speed away from the middle of the ball; carry: how much of the
//   flying ball's own speed they keep (1: they fly with it, and go out when it lands); lift: upward pull; drag: how fast
//   they slow; swirl: sideways pull round the column; pinch: pull towards its middle (flames narrow to a tip); gust,
//   grain: strength and fineness of the turbulence.
// how they look: size: [at birth, at death]; tall: how much higher than wide; colours: birth, middle, death (over 1
//   glows); alpha: how solid one particle is; order: drawn after the lower ones.
const FIRE = [[2.5, .22, .01], [1.7, .13, .006], [.45, .014, .002]];
const EMBER = [[2.1, .13, .006], [1, .05, .003], [.28, .008, .002]];   // a deeper red: the ball's trail and its blast
const SOOT = [[.1, .05, .035], [.05, .042, .038], [.035, .032, .03]];
const WRATH = [
  { count: 24000, delay: 0, dur: 1.15, life: [.35, .95], ring: [.04, .4], y: [.02, .1], rise: [1.4, 3.2], lift: 2.8, drag: .9,
    swirl: 3.2, pinch: 5, gust: 9, grain: 2.6, size: [.085, .03], tall: 1.9, colours: FIRE, alpha: .3, order: 5 },
  { count: 3000, delay: .35, dur: 1.2, life: [.9, 1.7], ring: [0, .25], y: [.9, 1.5], rise: [.5, 1], lift: .35, drag: .8,
    swirl: 1, pinch: .3, gust: 2.6, grain: 1.3, size: [.14, .5], tall: 1, colours: SOOT, alpha: .06, order: 4 },
];
// How long the target goes on burning after the ball bursts: past the resist dice and the result, which comes
// almost 3 s after it (with less, the fire was out by the time the dice were read, and it went unseen).
const BURN = 3.5;
// Ball of Flame: the ball, its trail, the blast, the flames that cling to the target (heights from the middle of the
// figure, where the ball lands), and the smoke.
const BALL = [
  { count: 20000, path: true, life: [.06, .2], ball: [0, .24], rise: [0, .3], burst: [0, .4], carry: 1, lift: .5, drag: 0,
    swirl: 0, pinch: 0, gust: 10, grain: 4, size: [.13, .07], tall: 1.1, colours: FIRE, alpha: .5, order: 6 },
  { count: 22000, path: true, life: [.15, .7], ball: [0, .12], rise: [0, .5], burst: [0, .3], carry: .3, lift: 1.2, drag: 2.5,
    swirl: 0, pinch: 0, gust: 14, grain: 3, size: [.075, .02], tall: 1.3, colours: EMBER, alpha: .16, order: 5 },
  { count: 16000, after: true, delay: 0, dur: .12, life: [.3, .95], ball: [0, .16], rise: [.2, 1.4], burst: [.4, 3.4], carry: 0, lift: 2,
    drag: 3.4, swirl: 0, pinch: 0, gust: 16, grain: 2.2, size: [.09, .03], tall: 1.5, colours: EMBER, alpha: .3, order: 5 },
  { count: 40000, after: true, delay: .05, dur: BURN, life: [.25, .7], ring: [.04, .32], y: [-.65, .15], rise: [.5, 1.5], lift: 2.2,
    drag: 1.2, swirl: 1.5, pinch: 4, gust: 9, grain: 2.8, size: [.09, .03], tall: 1.8, colours: EMBER, alpha: .45, order: 5 },
  { count: 9000, after: true, delay: .12, dur: BURN, life: [.8, 1.6], ball: [0, .4], rise: [.4, 1], burst: [.1, .7], carry: 0, lift: .4,
    drag: 1.2, swirl: 0, pinch: 0, gust: 2.6, grain: 1.3, size: [.16, .55], tall: 1, colours: SOOT, alpha: .06, order: 4 },
];
// Firestorm (issue #146): the whole floor of a room. It roars up, then burns lower until the last victim has rolled.
const STORM = [
  { count: 46000, loop: 1.9, life: [.4, 1], room: true, y: [.02, .12], rise: [1.1, 3], lift: 2.4, drag: 1, swirl: 0, pinch: 0, gust: 11, grain: 1.9,
    size: [.14, .04], tall: 2, colours: EMBER, alpha: .17, order: 5 },
  { count: 34000, loop: Infinity, life: [.3, .75], room: true, y: [.02, .08], rise: [.5, 1.5], lift: 1.8, drag: 1.2, swirl: 0, pinch: 0, gust: 8, grain: 2.2,
    size: [.12, .03], tall: 1.8, colours: EMBER, alpha: .27, order: 5 },
  { count: 5000, loop: Infinity, life: [1, 2], room: true, y: [.8, 1.5], rise: [.4, .9], lift: .3, drag: .8, swirl: 0, pinch: 0, gust: 2.4, grain: 1,
    size: [.25, .8], tall: 1, colours: SOOT, alpha: .05, order: 4 },
];
// How long a spell's last particle outlives its landing (or its start, for the column).
const lasting = set => Math.max(...set.map(c => (c.path || c.loop ? 0 : c.delay + c.dur) + c.life[1]));
const WRATH_SECONDS = lasting(WRATH), BLAST_SECONDS = lasting(BALL), STORM_AFTER = lasting(STORM);

// Build one cloud of a fire from its settings: {kernel: the compute shader, sprite}. u: the fire's uniforms.
function makeCloud(c, u) {
  const pos = instancedArray(c.count, "vec4"), vel = instancedArray(c.count, "vec4");   // vec4: no padding to get wrong
  // A steady random number from 0 to 1 for this particle; k picks which one.
  const steady = k => hash(instanceIndex.add(uint(k * 100003)).add(u.seed));
  const life = mix(float(c.life[0]), float(c.life[1]), steady(2));
  // loop: which of its lives this is (0 for the first), so each one starts somewhere else. Its first begins within one
  // life of the start, so the fire is up at once.
  const first = steady(1).mul(life), turn = c.loop ? u.clock.sub(first).div(life).floor().max(0) : null;
  const rand = c.loop ? k => hash(instanceIndex.add(uint(k * 100003)).add(u.seed).add(uint(turn).mul(uint(7919)))) : steady;
  const between = (k, [lo, hi]) => mix(float(lo), float(hi), rand(k));
  const born = c.loop ? first.add(turn.mul(life)) : c.path ? rand(1).mul(u.flight) : rand(1).mul(c.dur).add(c.delay).add(c.after ? u.flight : 0);
  const flying = u.to.sub(u.from).div(u.flight);

  // Where a particle starts and how fast, at its own moment of birth.
  function birth() {
    if (c.room) {
      const spot = vec3(rand(3).sub(.5).mul(u.size.x), between(6, c.y), rand(4).sub(.5).mul(u.size.y));
      return { p: u.to.add(spot), v: vec3(0, between(5, c.rise), 0) };
    }
    const a = rand(3).mul(Math.PI * 2), r = between(4, c.ring || c.ball), up = vec3(0, between(5, c.rise), 0);
    if (c.ring) return { p: u.to.add(vec3(cos(a).mul(r), between(6, c.y), sin(a).mul(r))), v: up };
    const high = rand(6).mul(2).sub(1), flat = sqrt(float(1).sub(high.mul(high)));          // even over a sphere
    const way = vec3(cos(a).mul(flat), c.after ? abs(high) : high, sin(a).mul(flat));      // a blast goes up, not into the floor
    const along = born.div(u.flight), arc = vec3(0, sin(along.mul(Math.PI)).mul(ARC), 0);   // the ball's path (headAt)
    const middle = c.path ? mix(u.from, u.to, along).add(arc) : u.to;
    return { p: middle.add(way.mul(r)), v: way.mul(between(9, c.burst)).add(up).add(flying.mul(c.carry)) };
  }
  const kernel = Fn(() => {
    const p = pos.element(instanceIndex), v = vel.element(instanceIndex);
    const age = u.clock.sub(born);
    // Born since the last frame: placed as if it had started at its own moment, so a slow frame leaves no bands.
    If(age.greaterThanEqual(0).and(u.before.lessThan(born)), () => {
      const b = birth();
      p.assign(vec4(b.p.add(b.v.mul(age)), 1));
      v.assign(vec4(b.v, 0));
    }).ElseIf(age.greaterThan(0).and(age.lessThan(life)), () => {
      const dt = u.clock.sub(u.before);
      const off = p.xz.sub(u.to.xz);
      const wind = mx_noise_vec3(p.xyz.mul(c.grain).sub(vec3(0, u.clock.mul(3), 0)).add(float(u.seed).mul(.001))).mul(c.gust);
      const pull = vec3(off.y.negate().mul(c.swirl).sub(off.x.mul(c.pinch)), c.lift, off.x.mul(c.swirl).sub(off.y.mul(c.pinch)));
      v.xyz.assign(v.xyz.add(pull.add(wind).mul(dt)).mul(float(1).sub(dt.mul(c.drag)).max(0)));
      p.xyz.assign(p.xyz.add(v.xyz.mul(dt)));
    });
    p.y.assign(p.y.max(.02));
  })().compute(c.count);

  const mat = new THREE.SpriteNodeMaterial({ transparent: true, depthWrite: false });
  // t: how far through its life, 0 to 1. Unborn and dead particles are drawn with no size, which costs nothing.
  const t = u.clock.sub(born).div(life);
  let alive = t.greaterThanEqual(0).and(t.lessThan(1));
  if (c.loop) alive = alive.and(born.lessThan(c.loop === Infinity ? u.flight : u.flight.min(c.loop)));      // no new flames after that
  if (c.carry === 1) alive = alive.and(u.clock.lessThan(u.flight));     // the ball itself is gone once it bursts
  const s = mix(float(c.size[0]), float(c.size[1]), t).mul(mix(.7, 1.3, rand(7)));
  mat.positionNode = pos.toAttribute().xyz;
  mat.scaleNode = select(alive, vec2(s, s.mul(c.tall)), vec2(0));
  const [young, mid, old] = c.colours.map(rgb => vec3(...rgb));
  const colour = mix(mix(young, mid, smoothstep(0, .4, t)), old, smoothstep(.4, 1, t)).mul(mix(.45, 1.35, rand(8)));   // uneven: licks, not a glow
  const solid = smoothstep(0, .12, t).mul(smoothstep(1, .55, t)).mul(c.alpha);
  const spot = float(1).sub(uv().sub(.5).length().mul(2)).max(0);      // soft round edge
  mat.colorNode = vec4(colour.toVarying(), solid.toVarying().mul(spot.mul(spot)));

  const sprite = new THREE.Sprite(mat);
  // Its own geometry: all sprites share one, and when a label is thrown away (a monster wounded or slain) that one is
  // disposed, and three.js frees every buffer drawn with it: the flames' places were wiped in the middle of the fire.
  sprite.geometry = sprite.geometry.clone();
  sprite.count = c.count;
  sprite.frustumCulled = false;             // its own bounds are one point
  sprite.renderOrder = c.order;
  sprite.visible = false;
  sprite.userData.shared = true;
  scene.add(sprite);
  return { kernel, sprite };
}

// One spell's fire: its clouds and the numbers they share. time: seconds into it; end or more: nothing burning. One
// of each kind burns at a time (a second cast of the same spell moves it), but the two kinds can burn together.
function makeFire(set) {
  const u = { from: uniform(new THREE.Vector3()), to: uniform(new THREE.Vector3()), flight: uniform(1),
    clock: uniform(0), before: uniform(-1), seed: uniform(0, "uint"), size: uniform(new THREE.Vector2(1, 1)) };
  return { u, clouds: set.map(c => makeCloud(c, u)), count: set.reduce((n, c) => n + c.count, 0), time: 0, end: 0 };
}
let fires = null, broken = false;          // made at the first full-graphics frame; broken: the card refused, so the CPU fire plays
const gpuFire = () => backend === "webgpu" && opt.gfx !== "light" && !broken;
function show(f, on) { for (const c of f.clouds) c.sprite.visible = on; }
function simulate(f) {
  try { renderer.compute(f.clouds.map(c => c.kernel)); } catch (e) {
    console.warn("GPU fire is off:", e);
    broken = true;
    for (const g of Object.values(fires)) { g.time = g.end; show(g, false); }
  }
}
// Build the shaders ahead of the first spell: the first cast used to freeze the picture for a quarter of a second.
// Runs and draws every cloud once with all its particles already dead, so nothing shows.
function warmUp() {
  fires = { wrath: makeFire(WRATH), ball: makeFire(BALL), storm: makeFire(STORM) };
  for (const f of Object.values(fires)) {
    f.u.clock.value = f.u.before.value = 1000;
    show(f, true);
    simulate(f);
  }
}
function light(name, from, to, flight, seconds, size = null) {
  if (!gpuFire()) return false;
  if (!fires) warmUp();
  if (broken) return false;
  const f = fires[name], u = f.u;
  u.from.value.copy(from); u.to.value.copy(to); u.flight.value = flight;
  if (size) u.size.value.copy(size);
  u.seed.value = Math.floor(Math.random() * 1e6);
  f.time = u.clock.value = 0;
  u.before.value = -1;
  f.end = seconds;
  show(f, true);
  simulate(f);
  return !broken;
}
// Both return false when the fire cannot burn here (not WebGPU, light graphics): the caller plays the CPU's.
// Fire of Wrath: a column on the floor at `foot` (a Vector3).
const column = foot => light("wrath", foot, foot, 1, WRATH_SECONDS);
// Ball of Flame: from one point to another in `flight` seconds, along headAt, then the blast.
const fireBall = (from, to, flight) => light("ball", from, to, flight, flight + BLAST_SECONDS);
// Firestorm: the floor of a room, its middle at `middle` and its size (a Vector2) in squares, for `seconds`.
const roomFire = (middle, size, seconds) => light("storm", middle, middle, seconds, seconds + STORM_AFTER, size);
// Where the ball is, t of the way along (0 to 1); birth() above computes the same on the card.
const ARC = .35;
function headAt(from, to, t, out) { out.lerpVectors(from, to, t).y += Math.sin(t * Math.PI) * ARC; return out; }

// Move the fires on by dt seconds (particles.js step, before the frame is drawn). True while any burns.
function stepFire(dt) {
  if (!fires) { if (gpuFire()) warmUp(); return false; }     // drawn by this frame, hidden from the next
  let burning = false;
  for (const f of Object.values(fires)) {
    if (f.time < f.end) {
      f.u.before.value = f.time;
      f.u.clock.value = f.time += dt;
    }
    if (f.time >= f.end) { if (f.clouds[0].sprite.visible) show(f, false); continue; }
    if (dt > 0) simulate(f);
    burning = true;
  }
  return burning;
}
// For b3d.stats(): how many particles the card is moving now.
const gpuCount = () => (fires ? Object.values(fires).reduce((n, f) => n + (f.time < f.end ? f.count : 0), 0) : 0);

export { BLAST_SECONDS, BURN, column, fireBall, gpuCount, headAt, roomFire, stepFire, WRATH_SECONDS };
