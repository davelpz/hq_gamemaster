// phone/dice3d.js: the dice thrown on the phone (issue #106): combat dice held in the hand and rattled, flicked (or
// tapped) away; and the red movement dice, tossed across the whole screen when the hero rolls to move. They fly,
// tumble, bounce off the edges and each other, and land showing the faces the server rolled.
//
// The dice are CSS 3D cubes moved by a small physics step in JavaScript (position, height, spin; walls and other dice),
// not three.js: the phone page loads no 3D library, works on any phone over plain HTTP, and stays light. The server has
// already rolled when the dice leave the hand (the throw starts as the player lets go, the intent goes at the same
// moment), so the animation only decides where the dice land and how they tumble there, never what they show.
//
// What it owns: the dice tray (a stage element given by the caller), the hand, the throw, the landing, and the dice
// sounds (shared audio context and on/off switch from alert.js). What it does not own: when to throw or what was
// rolled (main.js and the server), or the screens around the tray (screens.js).
import { faceSvg } from "./art.js";
import { audio } from "./alert.js";

// ---------------- the die ----------------
// A combat die: three skulls, two white shields, one black shield. Which face sits where on the cube, and the turn
// (rotateX, rotateY) that brings each place to the front. Cube faces are placed with rotateY/rotateX + translateZ.
// A red movement die (``kind`` "red") uses the same places with the numbers 1 to 6, opposite faces adding up to 7.
const PLACES = {
  front: { face: "white", show: [0, 0], put: "rotateY(0deg)" },
  back: { face: "skull", show: [0, 180], put: "rotateY(180deg)" },
  right: { face: "skull", show: [0, -90], put: "rotateY(90deg)" },
  left: { face: "black", show: [0, 90], put: "rotateY(-90deg)" },
  top: { face: "skull", show: [-90, 0], put: "rotateX(90deg)" },
  bottom: { face: "white", show: [90, 0], put: "rotateX(-90deg)" },
};
const RED = { front: 1, back: 6, right: 3, left: 4, top: 2, bottom: 5 };
// Pips on a 24 x 24 face, for the red dice.
const PIPS = {
  1: [[12, 12]], 2: [[7, 7], [17, 17]], 3: [[7, 7], [12, 12], [17, 17]], 4: [[7, 7], [17, 7], [7, 17], [17, 17]],
  5: [[7, 7], [17, 7], [12, 12], [7, 17], [17, 17]], 6: [[7, 6.5], [17, 6.5], [7, 12], [17, 12], [7, 17.5], [17, 17.5]],
};
function pipSvg(n, size) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" role="img" aria-label="${n}">`
    + (PIPS[n] || []).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.4" fill="#fff6ea"/>`).join("") + "</svg>";
}
// The picture on one face: a combat face, or a red die's pips.
const faceArt = (kind, face, px) => kind === "red" ? pipSvg(face, px) : faceSvg(face, px);
// What sits on each place of a new die.
const startLayout = kind => kind === "red" ? { ...RED } : Object.fromEntries(Object.entries(PLACES).map(([pl, v]) => [pl, v.face]));

// Each place's outward direction on the cube before it turns (CSS axes: x right, y down, z toward the viewer).
const NORMAL = { front: [0, 0, 1], back: [0, 0, -1], right: [1, 0, 0], left: [-1, 0, 0], top: [0, -1, 0], bottom: [0, 1, 0] };
// Which place faces the viewer when the cube is turned rotateZ(rz) rotateX(rx) rotateY(ry): rotateY acts first, then
// rotateX; rotateZ only spins it flat on the table, so it never changes the face on top.
function frontPlace(rx, ry) {
  const ax = rx * Math.PI / 180, ay = ry * Math.PI / 180;
  let best = "front", top = -2;
  for (const [place, [x, y, z]] of Object.entries(NORMAL)) {
    const z1 = -x * Math.sin(ay) + z * Math.cos(ay);
    const z2 = y * Math.sin(ax) + z1 * Math.cos(ax);
    if (z2 > top) { top = z2; best = place; }
  }
  return best;
}
// The nearest turn that lies flat (a multiple of 90 degrees): the die tips onto the face it is mostly showing, so its
// last move is a small one (under 45 degrees) and the face it came to rest on was on top before it stopped.
const flatNearest = cur => 90 * Math.round(cur / 90);
const rand = (a, b) => a + Math.random() * (b - a);       // only for how the dice tumble, never for what they show

function makeDie(size, kind, layout) {
  const el = document.createElement("div");
  el.className = kind === "red" ? "d3 red" : "d3";
  el.style.setProperty("--s", `${size}px`);
  const faces = Object.entries(PLACES).map(([p, v]) =>
    `<div class="d3f ${p}" data-place="${p}" style="transform:${v.put} translateZ(${size / 2}px)">${faceArt(kind, layout[p], Math.round(size * 0.62))}</div>`).join("");
  // A smaller solid cube inside fills the rounded corners, so the die never shows hollow. Its faces only meet at edges:
  // planes that cross each other (the first try) get split by the browser and drew seams across the faces.
  const core = Object.values(PLACES).map(v => `<div class="d3core" style="transform:${v.put} translateZ(${size * 0.44}px)"></div>`).join("");
  el.innerHTML = `<div class="d3shadow"></div><div class="d3lift"><div class="d3cube">${core}${faces}</div></div>`;
  return el;
}

// ---------------- sounds (Web Audio, made here: nothing to load) ----------------
function noise(a, t, d, freq, q, gain) {
  const len = Math.max(1, Math.floor(a.sampleRate * d));
  const buf = a.createBuffer(1, len, a.sampleRate), data = buf.getChannelData(0);
  for (let i = 0; i < len; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3);
  const src = a.createBufferSource(), bp = a.createBiquadFilter(), g = a.createGain();
  src.buffer = buf; bp.type = "bandpass"; bp.frequency.value = freq; bp.Q.value = q; g.gain.value = gain;
  src.connect(bp).connect(g).connect(a.destination);
  src.start(a.currentTime + t);
}
function tone(a, f, t, d, type, gain) {
  const o = a.createOscillator(), g = a.createGain();
  o.type = type; o.frequency.setValueAtTime(f, a.currentTime + t);
  g.gain.setValueAtTime(gain, a.currentTime + t);
  g.gain.exponentialRampToValueAtTime(0.0001, a.currentTime + t + d);
  o.connect(g).connect(a.destination);
  o.start(a.currentTime + t); o.stop(a.currentTime + t + d + 0.02);
}
const SND = {
  rattle: a => { for (let i = 0; i < 3; i++) noise(a, i * rand(0.018, 0.035), 0.03, rand(2600, 4200), 3, 0.35); },
  clack: (a, hard) => { noise(a, 0, 0.05, rand(1800, 2600), 4, 0.5 * hard + 0.15); tone(a, rand(900, 1200), 0, 0.04, "triangle", 0.08 * hard); },
  clang: a => { for (const f of [523, 1307, 2093, 2960]) tone(a, f * rand(0.98, 1.02), 0, 0.6, "sine", 0.07); noise(a, 0, 0.08, 5000, 2, 0.25); },
  hit: a => { tone(a, 92, 0, 0.35, "sine", 0.5); tone(a, 61, 0.02, 0.4, "sine", 0.35); noise(a, 0, 0.12, 700, 1.2, 0.5); },
  block: a => { tone(a, 784, 0, 0.5, "triangle", 0.2); tone(a, 1175, 0.12, 0.7, "triangle", 0.18); },
};
function play(name, ...args) { const a = audio(); if (a) SND[name](a, ...args); }
function buzz(ms) { if (navigator.vibrate) { try { navigator.vibrate(ms); } catch (e) { /* fine */ } } }

// The next frame: an animation frame, or, when the browser holds those back (a page it thinks nobody can see: the
// phone locked mid-throw, or another window over it), a timer a little later. The throw plays by the clock, so a frame
// that comes late only skips ahead; without the timer a throw could wait for ever and its outcome never come (the
// browser tests caught it: a phone's dice sat in the air while the big screen was being driven).
function nextFrame(cb) {
  let done = false, raf = 0, timer = 0;
  const run = () => { if (done) return; done = true; cancelAnimationFrame(raf); clearTimeout(timer); cb(performance.now()); };
  raf = requestAnimationFrame(run);
  timer = setTimeout(run, 100);
  return { cancel() { done = true; cancelAnimationFrame(raf); clearTimeout(timer); } };
}

// ---------------- the tray ----------------
const G = 2600;           // px/s^2: how fast a die falls back to the table
const FRICTION = 3.0;     // per second, on the table
const STEP = 1 / 120;     // the physics step (s); drawing happens once per animation frame
const ROLL = 0.9;         // degrees of tumble per px a die rolls across the table (a 74 px die turns 90 per ~100 px)

class DiceTray {
  // stage: an element the dice move in (position: relative or fixed). size: a die's edge in px. kind: "combat" (skulls
  // and shields) or "red" (the movement dice, 1 to 6).
  constructor(stage, size = 74, kind = "combat") {
    this.stage = stage;
    this.size = size;
    this.kind = kind;
    this.r = size * 0.62;               // a die's footprint for bouncing (a little more than half its edge)
    this.dice = [];
    this.holding = null;
    this.raf = null;          // the next frame (nextFrame), or null
  }

  clear() {
    if (this.raf) this.raf.cancel();
    this.raf = null;
    if (this.holding) clearTimeout(this.holding.rattle);
    this.holding = null;
    for (const d of this.dice) d.el.remove();
    this.dice = [];
  }

  bounds() { return { w: this.stage.clientWidth, h: this.stage.clientHeight }; }

  draw(d) {
    // Height lifts the die toward the viewer (up the screen a little, and bigger); its shadow stays on the table.
    const lift = d.z * 0.35, scale = 1 + d.z / 900;
    d.el.style.transform = `translate(${d.x - this.size / 2}px, ${d.y - this.size / 2}px)`;
    d.lift.style.transform = `translateY(${-lift}px) scale(${scale})`;
    d.cube.style.transform = `rotateZ(${d.rz}deg) rotateX(${d.rx}deg) rotateY(${d.ry}deg)`;
    const s = Math.max(0.45, 1 - d.z / 500);
    d.shadow.style.transform = `translate(${d.z * 0.12}px, ${d.z * 0.05}px) scale(${s})`;
    d.shadow.style.opacity = String(0.55 * s);
  }

  add(x, y) {
    const layout = startLayout(this.kind);
    const el = makeDie(this.size, this.kind, layout);
    this.stage.appendChild(el);
    const d = { el, lift: el.querySelector(".d3lift"), cube: el.querySelector(".d3cube"), shadow: el.querySelector(".d3shadow"),
      x, y, z: 0, vx: 0, vy: 0, vz: 0, rx: rand(0, 360), ry: rand(0, 360), rz: rand(0, 360), wx: 0, wy: 0, wz: 0,
      state: "hand", face: null, layout };
    this.dice.push(d);
    this.draw(d);
    return d;
  }

  // n dice waiting on the table, side by side a little below the middle of the tray, each showing a face and still
  // (Dave, 18 Dec 2026: jiggling at the bottom looked bad). Only a slow, small bob says they can be picked up.
  hold(n) {
    this.clear();
    const { w, h } = this.bounds(), gap = this.size * 1.3;
    this.hand = { x: w / 2, y: h * 0.62 };
    const rest = ["front", "top", "right", "left"];
    for (let i = 0; i < n; i++) {
      const d = this.add(w / 2 + (i - (n - 1) / 2) * gap, h * 0.62);
      const [rx, ry] = PLACES[rest[i % rest.length]].show;
      Object.assign(d, { rx, ry, rz: rand(-14, 14), home: { x: d.x, y: d.y }, phase: i * 1.7 });
    }
    this.holding = { shaking: false, rattle: 0, trail: [], lift: 0 };
    const tick = () => {
      if (!this.holding) return;
      const t = performance.now() / 1000, hold = this.holding;
      // Picked up: the dice rise toward the finger over a fifth of a second; let go of nothing yet: they sink back.
      hold.lift += ((hold.shaking ? 1 : 0) - hold.lift) * 0.2;
      this.dice.forEach((d, i) => {
        const idle = Math.sin(t * 2.4 + d.phase) * 2.5 * (1 - hold.lift);
        // In the hand: gathered under the finger in a small cluster, wobbling on smooth waves (no random jumps).
        const k = n > 1 ? this.size * 0.5 : 0, ang = (i / n) * Math.PI * 2;
        const hx = this.hand.x + Math.cos(ang) * k + Math.sin(t * 31 + i) * 3;
        const hy = this.hand.y - this.size * 0.4 + Math.sin(ang) * k * 0.6 + Math.cos(t * 27 + i * 2) * 3;
        d.x = d.home.x + (hx - d.home.x) * hold.lift;
        d.y = d.home.y + (hy - d.home.y) * hold.lift;
        d.z = 2 + idle + hold.lift * (44 + Math.sin(t * 23 + i) * 6);
        d.wobble = hold.lift * 14;
        const rx = d.restRx ?? (d.restRx = d.rx), ry = d.restRy ?? (d.restRy = d.ry);
        d.rx = rx + Math.sin(t * 19 + i) * d.wobble + hold.lift * 20;
        d.ry = ry + Math.cos(t * 17 + i * 3) * d.wobble;
        this.draw(d);
      });
      this.raf = nextFrame(tick);
    };
    tick();
  }

  // The finger is on the tray: the dice come to it, rattle, and follow it.
  grab(x, y) {
    if (!this.holding) return;
    this.holding.shaking = true;
    this.move(x, y);
    const rattle = () => {
      if (!this.holding || !this.holding.shaking) return;
      play("rattle");
      buzz(8);
      this.holding.rattle = setTimeout(rattle, rand(90, 150));
    };
    rattle();
  }
  move(x, y) {
    if (!this.holding) return;
    const { w, h } = this.bounds();
    this.hand = { x: Math.min(w - this.r, Math.max(this.r, x)), y: Math.min(h - this.r, Math.max(this.r * 2, y)) };
    const tr = this.holding.trail;
    tr.push({ x, y, t: performance.now() });
    while (tr.length > 6) tr.shift();
  }
  // How the finger was moving as it let go (px/s), from the last few points.
  flick() {
    const tr = this.holding ? this.holding.trail : [];
    if (tr.length < 2) return { vx: 0, vy: 0 };
    const a = tr[0], b = tr[tr.length - 1], dt = Math.max(16, b.t - a.t) / 1000;
    return { vx: (b.x - a.x) / dt, vy: (b.y - a.y) / dt };
  }

  // The red movement dice: no hand and no flick (Dave, 18 Dec 2026: tap Roll, and the dice roll around the screen).
  // They start at ``from`` (near the Roll button) and are thrown up and across the stage, landing on ``faces``.
  toss(faces, from) {
    this.clear();
    this.hand = from;
    return this.throw(faces, { vx: rand(-700, 700), vy: rand(-2100, -1700) });
  }

  // Throw the dice in the hand so they land showing ``faces`` (one per die, as the server rolled them: "skull",
  // "white", "black"). ``flick``: the finger's speed as it let go; a tap or a flick down still throws up the tray.
  // Resolves once every die has settled, with each die's resting place {x, y, face, el} in the tray.
  //
  // How the dice come to show the rolled faces (Dave, 18 Dec 2026: a die tumbled toward a skull, then flipped to a
  // shield at the very end): the whole throw is worked out first (simulate), each die coming to rest flat on whatever
  // face its tumble brings up. Then each die is relabelled: the picture on that face is swapped with one that shows the
  // rolled face (a die keeps three skulls, two white shields and a black one), never the face showing at that moment
  // when it can be helped. Then the worked-out throw plays. So the face a die tumbles onto is the result all along.
  throw(faces, flick = { vx: 0, vy: 0 }) {
    if (this.holding) { clearTimeout(this.holding.rattle); this.holding = null; }
    if (this.raf) this.raf.cancel();
    while (this.dice.length < faces.length) this.add(this.hand.x, this.hand.y);
    while (this.dice.length > faces.length) this.dice.pop().el.remove();
    const up = Math.min(-900, Math.max(-2100, flick.vy < -300 ? flick.vy * 1.1 : -1250));
    const side = Math.max(-500, Math.min(500, flick.vx * 0.5));
    this.dice.forEach((d, i) => {
      d.face = faces[i];
      d.vx = side + rand(-260, 260); d.vy = up * rand(0.85, 1.1); d.z = Math.max(d.z, 30); d.vz = rand(650, 900);
      d.wx = rand(500, 900) * (Math.random() < 0.5 ? -1 : 1); d.wy = rand(500, 900) * (Math.random() < 0.5 ? -1 : 1); d.wz = rand(-200, 200);
    });
    const { frames, events } = this.simulate();
    const last = frames[frames.length - 1];
    this.dice.forEach((d, i) => this.relabel(d, frontPlace(last[i].rx, last[i].ry), frontPlace(d.rx, d.ry)));
    play("rattle");
    return new Promise(resolve => {
      const start = performance.now();
      let next = 0;
      const frame = now => {
        const k = Math.min(frames.length - 1, Math.floor((now - start) / 1000 / STEP));
        while (next < events.length && events[next].k <= k) {
          const e = events[next++];
          if (e.kind === "clack") play("clack", e.hard);
          if (e.kind === "rest") {
            const d = this.dice[e.i];
            play("clack", 0.8); buzz(15);
            d.el.classList.add("landed");
            d.el.dataset.face = String(d.face);
            if (this.kind !== "red") d.el.classList.add(d.face);
          }
          if (e.buzz) buzz(e.buzz);
        }
        this.dice.forEach((d, i) => { Object.assign(d, frames[k][i]); this.draw(d); });
        if (k >= frames.length - 1) {
          this.raf = null;
          for (const d of this.dice) d.state = "rest";
          resolve(this.dice.map(d => ({ x: d.x, y: d.y, face: d.face, el: d.el })));
          return;
        }
        this.raf = nextFrame(frame);
      };
      this.raf = nextFrame(frame);
    });
  }

  // Put the rolled face on the place ``final`` that will end up on top, by swapping two face pictures on this die.
  relabel(d, final, showing) {
    if (d.layout[final] === d.face) return;
    const others = Object.keys(d.layout).filter(pl => d.layout[pl] === d.face);
    const swap = others.find(pl => pl !== showing) || others[0];
    if (!swap) return;
    [d.layout[final], d.layout[swap]] = [d.layout[swap], d.layout[final]];
    for (const pl of [final, swap]) {
      const f = d.el.querySelector(`.d3f[data-place="${pl}"]`);
      if (f) f.innerHTML = faceArt(this.kind, d.layout[pl], Math.round(this.size * 0.62));
    }
  }

  // The throw, worked out ahead: every physics step's pose of every die, and the moments to clack and buzz.
  // Ends when all dice rest (each flat on a face), or after 3.2 s.
  simulate() {
    const sim = this.dice.map(d => ({ x: d.x, y: d.y, z: d.z, vx: d.vx, vy: d.vy, vz: d.vz, rx: d.rx, ry: d.ry, rz: d.rz,
      wx: d.wx, wy: d.wy, wz: d.wz, state: "flying", lastHit: -1 }));
    const frames = [], events = [];
    const pose = () => sim.map(d => ({ x: d.x, y: d.y, z: d.z, rx: d.rx, ry: d.ry, rz: d.rz }));
    frames.push(pose());
    for (let k = 1; k < 3.2 / STEP && sim.some(d => d.state !== "rest"); k++) {
      this.step(sim, STEP, k * STEP, (kind, i, extra = {}) => events.push({ k, kind, i, ...extra }));
      frames.push(pose());
    }
    return { frames, events };
  }

  step(dice, dt, elapsed, ev) {
    const { w, h } = this.bounds(), r = this.r;
    dice.forEach((d, i) => {
      if (d.state === "rest") return;
      if (d.state === "settling") { this.settle(d, i, dt, ev); return; }
      d.vz -= G * dt; d.z += d.vz * dt;
      if (d.z <= 0) {
        d.z = 0;
        const impact = -d.vz;
        if (impact > 140) ev("clack", i, { hard: Math.min(1, impact / 900), buzz: impact > 400 ? 12 : 0 });
        d.vz = impact > 120 ? impact * 0.42 : 0;
        d.wx *= 0.7; d.wy *= 0.7;
      }
      if (d.z === 0) {
        const f = Math.exp(-FRICTION * dt);
        d.vx *= f; d.vy *= f; d.wz *= f;
        // On the table a die rolls rather than spins: its tumble follows its speed across the table (moving up the
        // screen turns it over forward), so it slows down with it and the face it will rest on shows for a while.
        const pull = 1 - Math.exp(-6 * dt);
        d.wx += (-d.vy * ROLL - d.wx) * pull;
        d.wy += (d.vx * ROLL - d.wy) * pull;
      }
      d.x += d.vx * dt; d.y += d.vy * dt;
      d.rx += d.wx * dt; d.ry += d.wy * dt; d.rz += d.wz * dt;
      // The tray's edges: a die bounces back off them.
      const knock = () => { if (elapsed - d.lastHit > 0.09) { d.lastHit = elapsed; ev("clack", i, { hard: 0.6 }); } };
      if (d.x < r) { d.x = r; d.vx = Math.abs(d.vx) * 0.55; knock(); }
      if (d.x > w - r) { d.x = w - r; d.vx = -Math.abs(d.vx) * 0.55; knock(); }
      if (d.y < r) { d.y = r; d.vy = Math.abs(d.vy) * 0.5; knock(); }
      if (d.y > h - r) { d.y = h - r; d.vy = -Math.abs(d.vy) * 0.5; knock(); }
      // Slow on the table (or thrown long enough ago): it rolls over onto the nearest flat face and stops.
      if ((d.z === 0 && d.vz === 0 && Math.hypot(d.vx, d.vy) < 28) || elapsed > 2.8) this.startSettle(d);
    });
    this.collide(dice, elapsed, ev);
  }

  // Dice bounce off each other (equal weights; a die that has stopped does not move).
  collide(dice, elapsed, ev) {
    const r2 = this.r * 2;
    for (let i = 0; i < dice.length; i++) for (let j = i + 1; j < dice.length; j++) {
      const a = dice[i], b = dice[j];
      const dx = b.x - a.x, dy = b.y - a.y, dist = Math.hypot(dx, dy) || 0.01;
      if (dist >= r2 || Math.abs(a.z - b.z) > this.size) continue;
      const nx = dx / dist, ny = dy / dist, push = r2 - dist;
      const aFixed = a.state !== "flying", bFixed = b.state !== "flying";
      if (aFixed && bFixed) continue;
      if (aFixed) { b.x += nx * push; b.y += ny * push; } else if (bFixed) { a.x -= nx * push; a.y -= ny * push; }
      else { a.x -= nx * push / 2; a.y -= ny * push / 2; b.x += nx * push / 2; b.y += ny * push / 2; }
      const rel = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny;
      if (rel >= 0) continue;
      const imp = -rel * 0.85;
      if (!aFixed) { a.vx -= imp * nx * (bFixed ? 2 : 1); a.vy -= imp * ny * (bFixed ? 2 : 1); a.wz += rand(-300, 300); }
      if (!bFixed) { b.vx += imp * nx * (aFixed ? 2 : 1); b.vy += imp * ny * (aFixed ? 2 : 1); b.wz += rand(-300, 300); }
      if (imp > 120 && elapsed - a.lastHit > 0.09) { a.lastHit = elapsed; ev("clack", i, { hard: 0.6 }); }
    }
  }

  // The last move: from where its tumble left it onto the nearest flat face, with a small hop. Which face that is
  // depends only on the tumble; the throw relabels the die so it is the rolled one.
  startSettle(d) {
    d.from = { rx: d.rx, ry: d.ry, rz: d.rz, z: d.z };
    d.to = { rx: flatNearest(d.rx), ry: flatNearest(d.ry), rz: d.rz + d.wz * 0.05 };
    d.t = 0;
    d.state = "settling";
  }
  settle(d, i, dt, ev) {
    d.t = Math.min(1, d.t + dt / 0.22);
    const e = 1 - Math.pow(1 - d.t, 3);
    d.rx = d.from.rx + (d.to.rx - d.from.rx) * e;
    d.ry = d.from.ry + (d.to.ry - d.from.ry) * e;
    d.rz = d.from.rz + (d.to.rz - d.from.rz) * e;
    d.z = Math.sin(Math.PI * d.t) * 6 + d.from.z * (1 - d.t);
    d.x += d.vx * dt * (1 - d.t); d.y += d.vy * dt * (1 - d.t);
    if (d.t >= 1) { d.z = 0; d.state = "rest"; ev("rest", i); }
  }
}

export { DiceTray, play as diceSound };
