// board3d/board3d.js: the 3D view of the board (three.js; tracking issue #30). It draws game/state as a dungeon
// you can orbit, and computes no rules and sends nothing. The board (index.html) shows it behind its 2D / 3D
// switch (js/board/view3d.js; phase 2, issue #23; the default view since phase 8, issue #29). It owns the scene,
// the camera and the frame loop; the page owns its buttons, the settings and the connection, and calls
// update(state) with every new game/state. The fixed board comes from js/layout.js, shared with the 2D board
// (it does not import js/board/, whose core.js boots the full board).
//
// Layers: the dungeon (floor, walls, doors, furniture, traps, torches) is rebuilt only when what it shows
// changes (dungeonKey: the fog, the doors, the furniture, the traps, the options); the figures on every update.
// The frame loop draws every frame while anything moves (the camera, a cutaway wall, an eased orbit) and only
// about 11 times a second otherwise, for the torch flicker; nothing at all while the view is hidden.
//
// Playing from 3D (phase 3, issue #24): with update(state, {interactive: true}) a third layer, the marks, draws
// what the server offers in S.options.turn (gold tiles where the hero can move, blue jump landings, a glow on
// doors that can be opened, a red ring under monsters in reach, a gold one under the selected monster). A click
// is reported to the page (init's onPick: {kind: "move" | "ally" | "jump" | "door" | "monster", ...}); this
// module still sends nothing, and the page runs the same intents as the 2D board. Clicks are found against
// simple invisible shapes (pickables: a cylinder per figure, the tiles, a box per openable door), not the
// detailed models, so hovering stays cheap. Hovering shows a label and, over a move tile, the path there.
//
// Animation (phase 5, issue #26): figures glide square by square when their square changes between updates (a
// hop for longer jumps), monsters follow the route Zargon's turn recorded (fx "move" events, played in order by
// js/board/fx.js through the page's fx calls), and the combat effects of the 2D board have 3D versions (lunge,
// flash, floating number, burst, a bolt for ranged attacks), fired by fx.js at the same moments as the 2D ones,
// so the battle panel, dice and voice stay in step. Heroes topple when they fall and stand up when they rise.
// The page can hold a monster on its old square until its move plays, and keep a killed monster standing until
// its burst (context.held). Durations go through the page's pace (core.js T, SLOW); prefers-reduced-motion
// turns the movement off and keeps the flashes and numbers.
//
// Reveals (phase 4, issue #25): squares that became explored since the last build start under a black veil that
// fades away, in a wave from the active hero (a corridor lights up square by square, a room opens out from the
// door; a big reveal such as Quest 2's alarm spreads slower across the board). A newly revealed room's torch
// warms up as its veil lifts. Where an explored square meets unexplored open floor with no wall between them, the
// floor fades into the dark instead of stopping at a hard edge. Unexplored squares are still never drawn.
//
// World units: one square is 1 unit. Square (x, y) of the board covers world x..x+1 and z = y..y+1, the floor
// is y = 0 and up is +y. So the board's north (row 0) is world -z.
//
// What is drawn: floor tiles (rooms lighter than corridors), walls with posts at the corners, rock masses,
// doors (closed panels, open ones swung back), furniture backed against the nearest wall, the
// stairway, rubble, known traps, and the figures. Only explored squares are drawn (fog of war) unless opt.all is
// set (from the console: b3d.setOption("all", true)). All textures are drawn on canvases here, so the page needs no image files except the
// figure pictures.
//
// Figures are standees, like the sprites of early Doom: flat pictures that turn about the vertical axis to face
// the camera. The Barbarian has four pictures (web/figures/barbarian-front|back|left|right.png, cut from Dave's
// view sheet); which one is shown follows the camera's angle to the way he faces; opt.fig "views1" shows the front
// picture only. Everyone else is a lettered stand-in. Since every figure has a 3D model the pictures are only a
// fallback (b3d.setOption("fig", "views4") from the console).
//
// A figure is a real 3D model (web/models/<id>.glb, FIGURE_MODELS): it is scaled to its height, stands on the
// floor and turns to its facing. The models came from Dave (made with an image-to-3D tool, then simplified from
// millions of triangles with scripts/shrink_model.py).
//
// Furniture is a 3D model too where we have one (web/models/furniture/<type>.glb, FURNITURE_MODELS), fitted to
// its squares; until it loads, or for a type with no model, it is the simple box model drawn here.
//
// Which models exist, and their sizes, is data: web/models/models.json, read by init. Adding a model is a file and
// a line there (CLAUDE.md, "Adding a 3D model").
//
// Modules (split out of the one board3d.js, issue #77; like js/board/ split board.js in #8): this file is the entry
// and holds what the page calls, build() and the frame loop. core.js has the shared state and the scene;
// materials.js, models.js, lights.js, dungeon.js, furniture.js, dressing.js, figures.js, camera.js, reveal.js,
// anim.js, pick.js, aim.js and portraits.js hold the sections their names say. Modules import each other in a circle
// (a loaded model asks for build, build calls every layer), which ES modules allow because the names used across
// it are functions called later; code that runs at load time uses only three.js, layout.js, core.js and
// materials.js, which import nothing of the rest.

import * as THREE from "three";
import { H, W } from "../layout.js";
import { activeUntil, backend, BOARD_PIECES, camera, canvas, controls, DECOR_MODELS, dungeon, facing, FIGURE_MODELS, figures, fill, FURNITURE_MODELS, opt, pace, ready, renderer, report, resize, S, setPace, setReady, setReport, setRoster, setState, sun, wake } from "./core.js";
import { clear } from "./materials.js";
import { decorModels, furnModels, loadModels, models, pieces } from "./models.js";
import { aimShadows, assignedAt, assignLights, dropLights, LIGHTING, lightPool, lightsUsed, shadowStats, staleShadows, stepShadows, torches } from "./lights.js";
import { buildDungeon, flames, flickerFlames, loadPainted, painted, updateCutaway } from "./dungeon.js";
import { addFigures, modelFigs, standees, turnActive, updateModels, updateStandees } from "./figures.js";
import { focus, follow, frameOrFollow, lookAt, watch, orbitAnim, orbitBy, panAnim, restoreCamera, setView, shake, shakeAnim, shakeOffset, stepOrbit, stepPan, zoomBy } from "./camera.js";
import { fogEdgeCount, veilsMade } from "./reveal.js";
import { aim, anims, applyAnims, burst, cast, checkFalls, effects, effectsMade, figGroups, flash, float, lunge, move, movesMade, poseOf, rise, shot, startGlides } from "./anim.js";
import { buildMarks, clearHover, hover, hoverEl, marks, pickables, pickAt, reach, ringFor, screenOf, setOnPick } from "./pick.js";
import { stepAimDark } from "./aim.js";
import { portrait } from "./portraits.js";
import { isGlowing, present } from "./post.js";
import { genie, strike } from "./genie.js";
import { castSmoke } from "./smoke.js";
import { castStorm } from "./storm.js";
import { castSpell, endLooks, lookList, startLooks, stepLooks } from "./magic.js";
import { castDread } from "./dread.js";
import { beginRigs, endRigs, hasRig, loadRigged, RIGGED, rigOf, setRigged, stepRigs } from "./rigged.js";
import { liveCounts, onFlash, puff, spell, step as stepParticles } from "./particles.js";

// Rebuild what changed: the dungeon when its key changed (or force), the figures always.
let dungeonSig = null, buildMs = 0;       // buildMs: how long the last dungeon rebuild took (debug.stats)
function build(force = true) {
  const sig = S ? dungeonKey() : null;
  if (force || sig !== dungeonSig) { const t = performance.now(); dungeonSig = sig; buildDungeon(); buildMs = Math.round(performance.now() - t); }
  clear(figures);
  standees.length = 0; modelFigs.length = 0; pickables.length = 0;
  figGroups.clear();
  startLooks();
  beginRigs();
  if (S) addFigures();
  endRigs();                                // rigged heroes no longer on the board let go of their copies
  endLooks();
  startGlides();
  buildMarks();
  aimShadows();
  staleShadows();
  wake();
}
// Everything the dungeon layer draws from: when none of it changes, a state push only moves figures.
function dungeonKey() {
  return JSON.stringify([S.board, S.seenCells, S.rooms, S.doors, S.secretFound, S.furniture, S.traps, S.looseCeiling, S.blocked, S.mine, opt.all, opt.walls,
    opt.torches, opt.tex, Object.keys(furnModels).length, Object.keys(pieces).length, Object.keys(painted).length,
    Object.keys(decorModels).length]);
}

// Full or light graphics (see opt.gfx). The pool is emptied so it regrows to what this mode needs (one recompile).
function setGraphics(mode) {
  opt.gfx = mode === "light" ? "light" : "full";
  dropLights();
  const size = opt.gfx === "light" ? 1024 : 4096;
  sun.shadow.mapSize.set(size, size);       // WebGPURenderer resizes the shadow map to this at its next render
  fill.intensity = LIGHTING[opt.gfx].fill;                // light: the far rooms have no torch of their own
  sun.intensity = LIGHTING[opt.gfx].sun;
  // Light graphics: the detailed models (about 75,000 triangles each) cast no shadows, which halves the work
  // of drawing them; the walls still do. Copies take this from their source model at the next build.
  for (const src of [...Object.values(models), ...Object.values(furnModels).map(f => f.root), ...Object.values(pieces).map(f => f.root)])
    src.traverse(o => { if (o.isMesh) o.castShadow = opt.gfx !== "light"; });
  resize();
  build();
}

// The frame loop. draw() runs every frame while something moves (wake() asks for that for a while) and every
// IDLE_MS otherwise, for the torch flicker (not at all when the torches are off).
const IDLE_MS = 90;
const RIG_MS_LIGHT = 33;
let running = false, lastDraw = 0, rafId = 0;
let rigsBusy = false;                     // a rigged hero is on the board (rigged.js stepRigs): its idle is playing
function frame(now) {
  rafId = 0;
  if (!running) return;
  // A rigged hero's idle keeps the view drawing: every frame in full graphics, about 30 a second in light.
  const rigs = rigsBusy && now - lastDraw >= (opt.gfx === "light" ? RIG_MS_LIGHT : 0);
  if (rigs || now < activeUntil || orbitAnim || panAnim || shakeAnim || (opt.torches && now - lastDraw >= IDLE_MS)) { draw(now); lastDraw = now; }
  rafId = requestAnimationFrame(frame);
}
let drawn = 0;                            // frames drawn so far (debug.benchmark counts them)
// While debug.baseline measures: how long each draw() took on the CPU (ms), and the renderer's counts for the last
// frame. Null the rest of the time, so a normal frame does no extra work.
let drawTimes = null;
function draw(now) {
  if (drawTimes) {
    const t0 = performance.now();
    drawFrame(now);
    drawTimes.push(performance.now() - t0);
  } else drawFrame(now);
}
let wasMoving = false;                    // a figure moved last frame: its shadow needs one more look where it stopped
function drawFrame(now) {
  drawn++;
  stepOrbit(now);
  stepPan(now);
  // Keep the target over the board.
  controls.target.x = Math.max(0, Math.min(W, controls.target.x));
  controls.target.z = Math.max(0, Math.min(H, controls.target.z));
  controls.target.y = 0.3;                 // orbit about waist height, so close-ups frame the figures
  if (controls.update()) wake(200);        // still easing (damping)
  if (opt.gfx === "light" && assignedAt && assignedAt.distanceTo(controls.target) > 1) assignLights();
  for (const t of torches) {
    const warm = t.t0 && now < t.t0 + pace(700) ? Math.max(0, Math.min(1, (now - t.t0) / pace(700))) : 1;
    t.light.intensity = warm * t.base * (0.85 + 0.1 * Math.sin(now / 90 + t.phase) + 0.06 * Math.sin(now / 37 + t.phase * 3));
    if (warm < 1) wake(60);
  }
  flickerFlames(now, false);                // the flames breathe like the torchlight (it flickers with reduced motion too)
  if (stepLooks(now)) wake(60);             // what drifts round a figure under a spell (magic.js)
  if (stepParticles(now)) wake(60);         // sparks, embers and spell fire (particles.js) keep the loop going
  if (stepShadows(now)) wake(60);           // torch shadows fading in or out (lights.js)
  const turned = [updateStandees(), updateModels()].some(Boolean);
  const moving = applyAnims(now), walls = updateCutaway();
  // The rigged heroes' mixers (rigged.js); their shadows move with them. In light graphics the models cast none.
  rigsBusy = stepRigs(now);
  if (rigsBusy && opt.gfx !== "light") staleShadows();
  if (moving) wake(60);
  if (walls) wake(100);
  if (moving || wasMoving || walls || turned) staleShadows();
  wasMoving = moving;
  hover();
  stepAimDark();                           // the dark round a spell's targets follows the camera (aim.js)
  const jolt = shakeOffset(now);
  if (jolt) { camera.position.add(jolt); wake(60); }
  present();                               // bloom and vignette in full graphics (post.js)
  if (jolt) camera.position.sub(jolt);
}

// ---------- What the pages call ----------
// Load the roster and the models; container gets the canvas. cameraKey: where to remember the camera.
function init({ container, onStatus, onPick: pick = null, cameraKey: key = null, pace: p = null, graphics = null } = {}) {
  if (ready) return ready;
  if (p) setPace(p);
  setGraphics(graphics || opt.gfx);         // also sets the lighting for the mode (lights.js LIGHTING)
  if (onStatus) setReport(onStatus);
  setOnPick(pick);
  restoreCamera(key);
  if (container) mount(container);
  const json = url => fetch(url).then(r => { if (!r.ok) throw new Error(url + ": " + r.status); return r.json(); });
  setReady(Promise.all([json("/api/roster"), json("models/models.json")]).then(([r, m]) => {
    setRoster(r.heroes, r.monsters);
    Object.assign(FIGURE_MODELS, m.figures || {}); Object.assign(FURNITURE_MODELS, m.furniture || {});
    BOARD_PIECES.push(...(m.board || []));
    Object.assign(DECOR_MODELS, m.decor || {});
    setRigged(m.rigged, m.riggedScale);
    loadModels();
    loadRigged();
    loadPainted();
  }, err => report("Could not load the models list: " + (err.message || err))));
  return ready;
}
function mount(container) { container.appendChild(canvas); container.appendChild(hoverEl); resize(); }
// A new game/state. The first one frames the active hero, unless a remembered camera was restored.
// context: {interactive: the player may click now (their turn, nothing moving), selected: the monster picked}.
function update(state, context = {}) {
  setState(state, context);
  clearHover();
  checkFalls();
  build(false);
  frameOrFollow();
}
// Run the frame loop while the view is on screen; stop it when hidden.
function setRunning(on) {
  running = on;
  if (on) { resize(); wake(); if (!rafId) rafId = requestAnimationFrame(frame); }
}
function setOption(key, value) {
  opt[key] = value;
  if (key === "follow") { if (value) follow(); return; }
  if (key === "camSpeed") { controls.rotateSpeed = controls.zoomSpeed = controls.panSpeed = value; return; }
  build();
}

// For screenshots, the console and the Playwright tests.
const debug = {
  state: () => S, camera, controls, opt, setOption, setView: (...a) => { setView(...a); wake(); }, facing, build,
  models: () => Object.keys(models), furniture: () => Object.keys(furnModels), pieces: () => Object.keys(pieces),
  painted: () => Object.keys(painted),
  // The rigged heroes (rigged.js): which are listed and loaded, and for a figure key what its mixer is playing.
  rigged: () => ({ listed: Object.keys(RIGGED), loaded: Object.keys(RIGGED).filter(hasRig) }),
  rigState: key => { const r = rigOf(key); if (!r) return null;
    let skinned = 0, onBoard = false, hand = null;
    r.root.traverse(o => { if (o.isSkinnedMesh) skinned++; if (o.name === "weapon_R") hand = o.getWorldPosition(new THREE.Vector3()).toArray().map(v => +v.toFixed(3)); });
    for (let o = r.root; o; o = o.parent) if (o === figures) onBoard = true;
    return { playing: r.cur ? r.cur.name : "idle", idleTime: r.idle ? +r.idle.time.toFixed(3) : null, mixerTime: +r.mixer.time.toFixed(3), skinned, onBoard, hand }; },
  playRig: (key, name) => { const r = rigOf(key); return r ? r.play(name) : Promise.resolve(false); }, rig: rigOf, bases: () => Object.fromEntries(Object.entries(models).map(([k, w]) => [k, +w.userData.baseR.toFixed(3)])),
  ringOf: key => ringFor(key).parameters.innerRadius, decor: () => Object.keys(decorModels),
  dressed: () => dungeon.children.filter(o => o.userData.decor).map(o => ({ t: o.userData.decor, x: +o.position.x.toFixed(2), z: +o.position.z.toFixed(2) })),
  views: () => standees.filter(s => s.views).map(s => ({ id: s.id, view: s.view })),
  stats: () => ({ backend, dungeon: dungeon.children.length, figures: figures.children.length, running, torches: torches.length,
    reach: reach.size, marks: marks.children.length, pointed: marks.children.map(o => o.userData.point).filter(Boolean), anims: anims.size, effects: effects.length, effectsMade, moves: { ...movesMade },
    lights: lightPool.length, lightsUsed, flames: flames.length, glow: isGlowing(), fill: fill.intensity, particles: liveCounts(), looks: lookList(), shadows: shadowStats(), buildMs, fogEdges: fogEdgeCount, veils: veilsMade, panning: !!panAnim, shaking: !!shakeAnim }),
  target: () => ({ x: +controls.target.x.toFixed(2), z: +controls.target.z.toFixed(2) }),
  screenOf, pickAt, portrait, poseOf,
  // Slide the camera (no turn, no zoom) so it looks at board point (x, z): the tests click a square there, clear
  // of the HUD panels around the edges of the window.
  centerOn: (x, z) => { const d = new THREE.Vector3(x - controls.target.x, 0, z - controls.target.z);
    controls.target.add(d); camera.position.add(d); controls.update(); wake(); },
  // How many frames a second this computer manages: keeps the view busy for ms and counts what is drawn. (When
  // nothing moves the view only draws about 11 a second on purpose, so counting idle frames says nothing.)
  benchmark: (ms = 2000) => new Promise(res => {
    const n0 = drawn, t0 = performance.now();
    wake(ms + 100);
    setTimeout(() => res(Math.round((drawn - n0) * 1000 / (performance.now() - t0))), ms);
  }),
  // The numbers the visual effects plan (issue #135) compares every step against. Frames a second stop at the
  // screen's refresh rate on a fast card, so this also times each frame on the CPU (draw(): our per-frame work plus
  // three.js preparing and sending the draw calls) and reads renderer.info (per frame: draw calls and triangles,
  // shadow passes included; in all: shaders, geometries, textures). WebGPURenderer (since issue #135 step 2) counts
  // vertex and fragment shaders apart, so `shaders` is not the old WebGLRenderer's `programs` (linked pairs) of
  // the first baseline. Its per-frame counts are reset by the renderer's own frame loop, which its render() starts,
  // so they cover the last frame drawn. GPU time is not measured: a frame that keeps up with the screen and a low
  // CPU time mean the card has room. Run it in the console: `await b3d.baseline()`; see DESIGN.md section 3.1.
  baseline: (ms = 5000) => new Promise(res => {
    drawTimes = [];
    const n0 = drawn, t0 = performance.now();
    wake(ms + 100);
    setTimeout(() => {
      const secs = (performance.now() - t0) / 1000, times = drawTimes.slice().sort((a, b) => a - b);
      drawTimes = null;
      const at = q => +(times[Math.min(times.length - 1, Math.floor(q * times.length))] || 0).toFixed(2);
      const avg = times.length ? +(times.reduce((a, b) => a + b, 0) / times.length).toFixed(2) : 0;
      const info = renderer.info;
      res({
        backend, gfx: opt.gfx, torchesOn: opt.torches, pixelRatio: renderer.getPixelRatio(),
        canvas: `${canvas.width}x${canvas.height}`,
        fps: +((drawn - n0) / secs).toFixed(1), cpuMsAvg: avg, cpuMsP95: at(0.95), cpuMsMax: at(1),
        drawCalls: info.render.drawCalls, triangles: info.render.triangles, shaders: info.memory.programs,
        geometries: info.memory.geometries, textures: info.memory.textures,
        torches: torches.length, lightsUsed,
      });
    }, ms);
  }),
  figPos: key => { const g = figGroups.get(key); return g ? { x: g.position.x, y: g.position.y, z: g.position.z } : null; },
};

// What the camera sees of the board, for the minimap's wedge (board/map.js, issue #214): where the four corners of
// the screen meet the floor, in board units {x, y} (top left, top right, bottom right, bottom left), and the spot it
// looks at. A corner that looks above the horizon, or very far, is cut 30 units along its ray, so the wedge stays
// a short shape on the map rather than running off to infinity.
const floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), viewRay = new THREE.Raycaster();
function viewShape() {
  const corners = [[-1, 1], [1, 1], [1, -1], [-1, -1]].map(([x, y]) => {
    viewRay.setFromCamera(new THREE.Vector2(x, y), camera);
    const hit = viewRay.ray.intersectPlane(floorPlane, new THREE.Vector3());
    const p = hit && hit.distanceTo(camera.position) < 30 ? hit : viewRay.ray.at(30, new THREE.Vector3());
    return { x: p.x, y: p.z };
  });
  return { target: { x: controls.target.x, y: controls.target.z }, corners };
}

// The combat and movement effects, for the page's fx (js/board/fx.js through view3d.js).
// flash and burst also throw particles (particles.js): sparks on a hit or block, a dust puff for a kill. spell plays
// a spell's fire, light or wind ({fx, from, at, dread}; storm.js has
// Firestorm and Lightning Bolt, smoke.js the summonings and Escape, genie.js the Genie, magic.js the lasting spells, particles.js the rest) and returns the ms until it reaches the target.
const fx = { aim, cast, float, lunge, move, rise, shake, shot, strike, watch,
  spell: r => castStorm(r) || castSmoke(r) || genie(r) || castSpell(r) || castDread(r) || spell(r),
  flash: (x, y, color, from, wounded) => { flash(x, y, color, from, wounded); onFlash(x, y, color); },
  burst: w => { burst(w); if (w) puff(w.x, w.y); } };

export { backend, build, canvas, debug, focus, fx, init, lookAt, opt, orbitBy, portrait, setGraphics, setOption, setRunning, turnActive, update, viewShape, zoomBy };
