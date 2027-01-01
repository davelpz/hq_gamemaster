// board3d/rigged.js: the rigged heroes, models with a skeleton and animation clips (web/models/rigged/<id>.glb, listed
// in models.json "rigged"). It owns loading and caching those files, one live copy per figure on the board that lives
// across rebuilds (so a state push does not restart a hero's idle), each copy's AnimationMixer, and the small
// controller the rest of the view plays clips through: play(name) returns a promise, and the moments that matter in a
// clip (the blow landing in "attack", the spell leaving the hand in "cast") call back from the clip's own time.
//
// What it does not own: where a figure stands, which way it faces, its slides, hops, falls and the whole-figure rock
// of a strike (figures.js, anim.js, moves.js). Those move the figure's group and its "model" wrapper; the copy here
// sits inside the wrapper and only its bones move. Animation is display only: nothing here reads or changes the game.
//
// A hero with no rigged file, or whose file fails to load, is drawn with its plain model from models.json "figures"
// as before; a clip that is missing is skipped with a warning and its promise resolves at once. Nothing ever waits on
// an animation that cannot play.

import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { clone as cloneSkinned } from "three/addons/utils/SkeletonUtils.js";
import { opt, pace, reducedMotion, wake } from "./core.js";
import { build } from "./board3d.js";

// models.json "rigged" (id -> {}) and "riggedScale": the files are made to scale with each other (a hero about 1 tall,
// the Dwarf 0.81), so one factor sizes them all; no model is fitted to a height of its own.
const RIGGED = {};
let SCALE = 1;
function setRigged(list, scale) {
  Object.assign(RIGGED, list || {});
  if (typeof scale === "number" && scale > 0) SCALE = scale;
}

// The moments in a one-shot clip that the game cares about (seconds into the clip, at normal pace): the blow lands
// at 0.70 s of "attack", the spell leaves the hand at 0.80 s of "cast". The controller calls the callback of that
// name when the clip's own time passes the mark. "swing" (0.58 s) is only for show: where the slash arc starts, so
// it sweeps through as the blow lands (anim.js lunge).
const MARKS = { attack: [["swing", .58], ["impact", .70]], cast: [["release", .80]] };
const FADE_IN = .12;                        // seconds to blend from idle into a one-shot (it starts in idle's first pose)
const FADE_BACK = .15;                      // and back to idle when it ends

// id -> {scene, clips: {name: AnimationClip}, height}: each file, loaded once. Failed ids are remembered so they are not
// asked for again.
const sources = {};
const failed = new Set();
function loadRigged() {
  const loader = new GLTFLoader();
  for (const id of Object.keys(RIGGED)) {
    const url = "models/rigged/" + id + ".glb";
    loader.load(url, gltf => {
      const root = gltf.scene;
      root.traverse(o => { if (o.isMesh) { o.receiveShadow = true; o.frustumCulled = false; } });   // a posed limb can leave the bind-pose bounds
      const clips = Object.fromEntries(gltf.animations.map(c => [c.name, c]));
      if (!clips.idle) console.warn(`rigged ${id}: no idle clip; it stands still`);
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root, true);
      sources[id] = { scene: root, clips, height: box.max.y - box.min.y };
      build(false);
    }, undefined, err => {
      failed.add(id);
      console.warn(`rigged ${id}: could not load ${url}, using the plain model (${err.message || err})`);
    });
  }
}
const hasRig = id => !!sources[id];
// How tall a rigged hero stands (squares), or null if it is not drawn rigged.
const rigHeight = id => sources[id] ? sources[id].height * SCALE : null;

// ---------- The controller: one per figure on the board ----------
class FigureRig {
  constructor(id, root) {
    this.id = id;
    this.root = root;
    this.mixer = new THREE.AnimationMixer(root);
    this.clips = sources[id].clips;
    this.idle = this.clips.idle ? this.mixer.clipAction(this.clips.idle) : null;
    this.cur = null;                        // the one-shot playing: {name, action, marks: [[event, t, fired]], cbs, resolve}
    this.mixer.addEventListener("finished", e => { if (this.cur && e.action === this.cur.action) this.back(); });
    if (this.idle) {
      this.idle.play();
      // First load only: start somewhere in the idle so the heroes do not breathe in step.
      this.idle.time = reducedMotion() ? 0 : Math.random() * this.clips.idle.duration;
    }
    this.mixer.update(0);
  }
  // Play a clip by name. One-shots (anything but idle) play once and blend back to idle, restarted from its start.
  // cbs: {impact, release}, called when the clip's time passes those marks. Resolves when the clip is over, when
  // another one-shot cuts in, when the figure leaves the board, or at once if there is no such clip (or reduced
  // motion), with the callbacks called first so the game's own sequence still goes on.
  play(name, cbs = {}) {
    const clip = this.clips[name];
    if (!clip || reducedMotion()) {
      if (!clip) console.warn(`rigged ${this.id}: no "${name}" clip`);
      for (const [ev] of MARKS[name] || []) if (cbs[ev]) cbs[ev]();
      return Promise.resolve(false);
    }
    if (name === "idle") { this.back(); return Promise.resolve(true); }
    const from = this.cur ? this.cur.action : this.idle;
    this.finish(false);
    const action = this.mixer.clipAction(clip);
    action.reset();
    action.setLoop(THREE.LoopOnce, 1);
    action.clampWhenFinished = true;
    action.timeScale = 1000 / pace(1000);   // the page's pace (slower settings play slower)
    action.play();
    if (from && from !== action) from.crossFadeTo(action, FADE_IN, false);
    wake();
    return new Promise(resolve => {
      this.cur = { name, action, marks: (MARKS[name] || []).map(([ev, t]) => [ev, t, false]), cbs, resolve };
    });
  }
  has(name) { return !!this.clips[name]; }
  // How long a clip lasts at the page's pace (ms), 0 if there is none.
  ms(name) { return this.clips[name] ? pace(this.clips[name].duration * 1000) : 0; }
  // Each frame: move the clip on, then call any mark it passed.
  update(dt) {
    if (reducedMotion()) return;
    this.mixer.update(dt);
    const c = this.cur;
    if (c) for (const m of c.marks) if (!m[2] && c.action.time >= m[1]) { m[2] = true; this.call(c, m[0]); }
  }
  call(c, ev) {
    try { if (c.cbs[ev]) c.cbs[ev](); } catch (e) { console.warn(`rigged ${this.id}: ${ev} callback failed`, e); }
  }
  // The one-shot is over (or cut short): call its marks not yet reached, resolve its promise. done: it ran to its end.
  finish(done) {
    const c = this.cur;
    if (!c) return;
    this.cur = null;
    for (const m of c.marks) if (!m[2]) { m[2] = true; this.call(c, m[0]); }
    c.resolve(done);
  }
  // Back to idle, from its first pose (every one-shot ends there), blending over FADE_BACK.
  back() {
    const c = this.cur;
    this.finish(true);
    if (!this.idle) return;
    this.idle.reset();
    this.idle.play();
    if (c && c.action !== this.idle) c.action.crossFadeTo(this.idle, FADE_BACK, false);
    wake();
  }
  dispose() {
    this.finish(false);
    this.mixer.stopAllAction();
    this.mixer.uncacheRoot(this.root);
  }
}

// figure key ("h:barbarian") -> {rig, wrap}: the copies on the board. A build marks the ones it uses; the rest are
// dropped when it ends (a hero who left the board).
const live = new Map();
let used = new Set();
function beginRigs() { used = new Set(); }
function endRigs() {
  for (const [key, l] of live) if (!used.has(key)) { l.rig.dispose(); live.delete(key); }
}
// The rigged copy for this figure, inside a fresh "model" wrapper for figures.js to place and turn; null if the hero
// has no rigged model (yet). A copy is made with SkeletonUtils.clone (a plain .clone() would share one skeleton),
// once per figure, and reused by every build after.
function rigFor(key, id) {
  const src = sources[id];
  if (!src) return null;
  let l = live.get(key);
  if (!l || l.id !== id) {
    if (l) l.rig.dispose();
    const root = cloneSkinned(src.scene);
    root.scale.setScalar(SCALE);
    root.traverse(o => { if (o.isMesh) { o.userData.shared = true; o.userData.mat0 = o.material; } });
    l = { id, root, rig: new FigureRig(id, root) };
    live.set(key, l);
  }
  used.add(key);
  // A build may have coated it (a spell's look, magic.js) or tinted it: start from its own materials each time.
  l.root.traverse(o => { if (o.isMesh) { o.material = o.userData.mat0; o.castShadow = opt.gfx !== "light"; } });
  const wrap = new THREE.Group();
  wrap.name = "model";
  wrap.add(l.root);
  return wrap;
}
const rigOf = key => (live.get(key) || {}).rig || null;

// Each frame (board3d.js drawFrame): move every mixer on by the real time since the last step, in seconds, so a clip
// keeps to the clock however slowly the frames come: on a slow computer (or the 3D drawn by the processor, as the
// slow test run does, a frame every two seconds or more) a clip jumps along rather than playing many times too slow
// while the game's own sequence waits on it. A hidden tab draws no frames: when it shows again the clock starts over
// there instead of jumping ahead, and a step is at most MAX_STEP (a longer gap is a pause, such as a debugger).
// Never backwards: three.js ends a play-once clip at once on a negative step.
// True while a rigged figure is on the board: the view keeps drawing.
const MAX_STEP = 3;
let last = 0, stepped = 0;
function stepRigs(now) {
  const dt = last ? Math.min(MAX_STEP, Math.max(0, (now - last) / 1000)) : 0;
  last = stepped = now;
  for (const l of live.values()) l.rig.update(dt);
  return live.size > 0 && !reducedMotion();
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) last = 0; });
// How long ago (ms) the mixers last moved on: anim.js's safety timer waits on while the view is still drawing.
const sinceStep = () => (stepped ? performance.now() - stepped : Infinity);

export { beginRigs, endRigs, failed, hasRig, loadRigged, RIGGED, rigFor, rigHeight, rigOf, setRigged, sinceStep, stepRigs };
