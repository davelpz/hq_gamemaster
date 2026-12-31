// board/view3d.js: the 3D view over the map (the 3D board, issues #23 to #30). The map is drawn by the 3D view
// (js/board3d/board3d.js); the HUD, dice, cards, scrolls and pop-ups are the page's. The 3D options and the camera
// are remembered per browser (localStorage).
//
// The 2D board is gone (issue #214, Dave 31 Dec 2026: nobody played in it): the big screen needs WebGL 2, and says
// so when it has none (the phones do not: they have their own map). The board drawn flat lives on as the HUD's
// minimap (board/map.js).
//
// The browser tests that are not about 3D set localStorage "hq.no3d" (tests/ui/conftest.py): the page is the same
// HUD, but no 3D scene or models load, so they run fast and need no graphics card. start3d() (go_3d in the tests)
// loads the 3D view after all.
//
// Playing from 3D (phase 3, issue #24): the 3D view draws what S.options offers and reports clicks (onPick); this
// module answers them with the same calls the 2D board makes (moveHero, moveAlly, the jump intent, openDoor,
// selecting a monster for the side panel's attack buttons). No rules here either.
//
// The 3D options (graphics, walls, camera speed, torchlight, textures, follow) are chosen on the Settings screen
// (board/settings.js, Menu > Settings); the game screen keeps only the camera buttons (orbit, Focus).
import { armoryOpen, renderArmory } from "./armory.js";
import { $, HERO_META, requestRender, S, send, setStatus, shownState, T, TOPT, ui } from "./core.js";
import { aimList, chooseAim } from "./aim.js";
import { held } from "./fx.js";
import { pointedIds } from "./monsters.js";
import { moveAlly, moveHero, openDoor } from "./turn.js";

const CAMERA_KEY = "hq.camera3d", SETTINGS_KEY = "hq.settings3d";
const OLD_GFX_KEY = "hq.graphics3d";      // before phase 8 the graphics choice was saved on its own
const DEFAULTS = { gfx: "full", walls: "cut", camSpeed: 1, torches: true, tex: "painted", follow: true };
const store = {
  get: k => { try { return localStorage.getItem(k); } catch (e) { return null; } },      // private mode: nothing kept
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode */ } },
};
function loadSettings() {
  let saved = {};
  try { saved = JSON.parse(store.get(SETTINGS_KEY) || "{}") || {}; } catch (e) { saved = {}; }
  if (!saved.gfx && store.get(OLD_GFX_KEY) === "light") saved.gfx = "light";
  const out = { ...DEFAULTS };
  if (saved.gfx === "light") out.gfx = "light";
  if (["cut", "full", "low"].includes(saved.walls)) out.walls = saved.walls;
  if ([0.6, 1, 1.6].includes(Number(saved.camSpeed))) out.camSpeed = Number(saved.camSpeed);
  if (saved.torches === false) out.torches = false;
  if (saved.tex === "drawn") out.tex = "drawn";
  if (saved.follow === false) out.follow = false;
  return out;
}
const settings = loadSettings();
const hasWebGL2 = (() => { try { return !!document.createElement("canvas").getContext("webgl2"); } catch (e) { return false; } })();
let view = null, loading = null;
// The title screen's 3D looks cover the whole window (title/backdrop.js): while one is up the board's own 3D view
// stops drawing, so the two scenes never render at once.
let covered = false;
// The test switch (above): no 3D until start3d().
let wanted = store.get("hq.no3d") !== "1";

function load() {
  if (!loading) {
    loading = import("../board3d/board3d.js").then(m => {
      m.init({ container: $("view3dBox"), cameraKey: CAMERA_KEY, onStatus: setStatus, onPick: picked, pace: T,
               graphics: settings.gfx });
      for (const k of ["walls", "torches", "camSpeed", "tex", "follow"]) if (settings[k] !== DEFAULTS[k]) m.setOption(k, settings[k]);
      view = m;
      window.b3d = m.debug;               // for the console and tests/test_ui_smoke.py
      if (S) m.update(S, context());
      takePortraits();
      m.setRunning(!covered);
      return m;
    }).catch(err => {
      // No 3D on this computer after all (the WebGL context was refused, a file failed): say so on the board.
      view = null; loading = null;
      no3d("The 3D board could not start: " + String(err.message || err) + " Reload the page to try again.");
    });
  }
  return loading;
}

// The HUD's rail (issue #57) shows each hero, and Zargon, as a picture of their 3D model: photographed once each
// model has loaded (board3d/portraits.js portrait()), kept in ui.portraits, and drawn by the next render. No model, no
// picture: the card keeps its letter (or Zargon's hooded shape).
// Asked for from render3d, because the hero list (the roster) may arrive after the 3D view has loaded.
const asked = new Set();
function takePortraits() {
  if (!view) return;
  for (const id of [...Object.keys(HERO_META), "zargon", ...Object.keys((S && S.allies) || {})]) {   // allies: Sir Ragnar
    if (asked.has(id)) continue;
    asked.add(id);
    view.portrait(id).then(url => { if (url) { ui.portraits[id] = url; if (S) requestRender(); if (armoryOpen) renderArmory(); } }).catch(() => {});
    // The hero window shows the hero much larger than the rail (about 290 by 270, more on a sharp screen): its own
    // photo at twice that, so it is not the rail's small one stretched and blurred (Dave, 31 Dec 2026).
    if (HERO_META[id]) view.portrait(id, 600, 560).then(url => { if (url) { ui.bigPortraits[id] = url; if (S) requestRender(); } }).catch(() => {});
  }
}

// The board without 3D: a notice in its place (no WebGL 2, or the 3D view failed). The HUD stays, so the game can
// still be followed, but the board itself is the 3D view.
function no3d(why) {
  const box = $("view3dBox");
  box.innerHTML = `<div class="no3d"><b>This board needs 3D graphics</b><span>${why}</span></div>`;
}
// Load and show the 3D view (at start, and for the tests that switched it off, go_3d).
function start3d() {
  wanted = true;
  if (!hasWebGL2) { no3d("This browser has no WebGL 2. Try an up-to-date Chrome, Edge, Firefox or Safari, or turn on hardware acceleration in its settings."); return Promise.resolve(null); }
  return load();
}

// What the 3D view may offer now: the same test as the 2D board's highlights (the heroes' phase, a turn in
// progress, nothing moving), the monster selected for the attack buttons, and those whose card is pointed at.
// While a spell's target is chosen (ui.aim, issue #180) nothing else can be clicked; aim: who it can be.
const context = () => {
  const list = ui.aim && S ? aimList(ui.aim) : null;
  return { interactive: !!(S && S.phase === "heroes" && S.turn && !ui.busy && !list), selected: list ? null : ui.selected, pointed: pointedIds(), held,
    aim: list && list.map(({ key, kind, id, x, y, name, vert }) => ({ key, kind, id, x, y, name, vert, chosen: key === ui.aim.chosen })) };
};
// A spell was just picked: glide to the middle of its targets if they are off to one side, once.
let aimedAt = null;
function lookAtTargets(aim) {
  if (ui.aim === aimedAt) return;
  aimedAt = ui.aim;
  const figs = (aim || []).filter(t => t.kind !== "door"), to = figs.length ? figs : aim || [];       // the Genie opens far doors too
  if (to.length) view.fx.watch(...["x", "y"].map(k => to.reduce((sum, t) => sum + t[k], 0) / to.length));
}

// Called by render() with every new game/state; only the 3D view on screen is kept up to date.
function render3d() {
  if (!view || !S) return;
  const c = context();
  view.update(shownState(), c);
  lookAtTargets(c.aim);
  takePortraits();
}

// The board effects of js/board/fx.js, played in 3D too when 3D is on screen (phase 5, issue #26). move resolves
// when the monster has walked its route, so fx.js plays Zargon's turn one monster at a time.
const on3d = () => !!view;
const fx3d = {
  aim: (a, d) => { if (on3d()) view.fx.aim(a, d); },
  // onImpact: called when the blow lands, if the 3D attacker times it (a rigged hero's clip); true if it will.
  lunge: (a, d, onImpact) => on3d() ? !!view.fx.lunge(a, d, onImpact) : false,
  shot: (a, d) => { if (on3d()) view.fx.shot(a, d); },
  // The caster's glow (#195), and a rigged hero's cast clip: resolves as the spell leaves the hand (at once otherwise).
  cast: (w, at, school, dread) => new Promise(res => { if (!on3d() || !view.fx.cast(w, at, school, dread, res)) res(); }),
  // from: the attacker (the hit figure reacts); wounded: false for a red ring that is not damage yet (anim.js flash)
  flash: (x, y, c, from, wounded) => { if (on3d()) view.fx.flash(x, y, c, from, wounded); },
  shake: p => { if (on3d()) view.fx.shake(p); },
  float: (x, y, t, c) => { if (on3d()) view.fx.float(x, y, t, c); },
  burst: w => { if (on3d()) { view.fx.burst(w); render3d(); } },
  // A spell's fire, light or wind, {fx, from, at, dread: a monster cast it}; a bolt's path, how long a
  // room burns on (hold, ms); the squares of a summoning; who escapes (id); which
  // way the Genie's door runs (door: V or H) (fx.js playSpell); resolves when it reaches the target.
  spell: r => {
    const ms = on3d() ? view.fx.spell(r) : 0;
    return ms ? new Promise(res => setTimeout(res, ms)) : Promise.resolve();
  },
  // A summoned monster climbs out of the floor; call it just before the monster is drawn for the first time.
  rise: w => { if (on3d()) view.fx.rise(w); },
  // The Genie strikes whoever or whatever he came for, and is gone.
  strike: () => { if (on3d()) view.fx.strike(); },
  // Glide the camera to board square (x, y) if it is off to one side; resolves when it gets there.
  look: (x, y) => {
    if (!on3d()) return Promise.resolve();
    const ms = view.fx.watch(x + .5, y + .5);
    return ms ? new Promise(res => setTimeout(res, ms + 40)) : Promise.resolve();
  },
  move: e => {
    if (!on3d()) return Promise.resolve();
    const ms = view.fx.move(e);
    render3d();                           // drawn at its new square now, walking there
    return new Promise(res => setTimeout(res, ms + 60));
  },
};

// A click in the 3D view: run what the 2D board runs for the same click. The server checks every intent.
function picked(p) {
  if (p.kind === "aim") { chooseAim(ui.aim, p.key); requestRender(); return; }
  if (p.kind === "monster") { ui.selected = ui.selected === p.id ? null : p.id; requestRender(); return; }
  if (ui.busy) return;
  if (p.kind === "move") moveHero(p.key);
  else if (p.kind === "door") openDoor(p.key);
  else if (p.kind === "jump") send("jump", { hero: S.active, trap: p.trap, to: p.to });
  else if (p.kind === "ally") {
    const to = TOPT(), a = to && to.ally && (S.allies || {})[to.ally.id];
    if (a) moveAlly(a, p.key);
  }
}

// Q / E orbit, F centers on the active hero, R turns them, + / - zoom (only in 3D, not while a pop-up is open).
document.addEventListener("keydown", e => {
  if (!view || e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.target.closest && e.target.closest("input, textarea, select")) return;
  if (document.querySelector(".modal-back:not([hidden]), #qnote:not([hidden]), #cardView:not([hidden]), #title:not([hidden])")) return;
  const k = e.key.toLowerCase();
  if (k === "q") view.orbitBy(-Math.PI / 4);
  else if (k === "e") view.orbitBy(Math.PI / 4);
  else if (k === "f") view.focus();
  else if (k === "r") view.turnActive();
  else if (k === "+" || k === "=") view.zoomBy(0.8);
  else if (k === "-" || k === "_") view.zoomBy(1.25);
});

$("orbitL").addEventListener("click", () => view && view.orbitBy(-Math.PI / 4));
$("orbitR").addEventListener("click", () => view && view.orbitBy(Math.PI / 4));
$("focus3d").addEventListener("click", () => view && view.focus());
// ---------- The 3D options (set from the Settings screen, board/settings.js) ----------
// Graphics: full or light (light: fewer pixels, smaller shadows, only the nearest torches). Walls: cutaway, full
// height or low. Camera speed: drag and wheel. Torchlight: the flickering lights (off: the fill light only).
// Follow: the camera glides to the hero whose turn it is and keeps them in view as they walk (issue #59).
// Textures: the painted floor and wall pictures, or the simple drawn ones.
function saveSetting(key, value) {
  settings[key] = value;
  store.set(SETTINGS_KEY, JSON.stringify(settings));
  if (!view) return;
  if (key === "gfx") view.setGraphics(value); else view.setOption(key, value);
}

document.body.classList.add("is3d");      // the HUD's layout (board.css); the name is from when 2D was the other
$("view3dBox").hidden = false;
if (wanted) start3d();

// For the Settings screen (board/settings.js, issue #70): the 3D options, read and set here so they are stored where
// they always were.
const settings3d = () => ({ ...settings });

// The title screen's 3D look is up (on) or gone: pause or resume the board's 3D view.
function coverBoard(on) {
  covered = on;
  if (view) view.setRunning(!on);
}

// For the minimap and the big map (board/map.js, issue #214): what the camera sees of the board (null while the 3D
// view is not on screen), and gliding the camera to board square (x, y).
const cameraView = () => (view ? view.viewShape() : null);
const lookAtSquare = (x, y) => (view ? view.lookAt(x + .5, y + .5) : 0);

// What the 3D view draws with: "webgpu", "webgl", or null while it has not loaded.
const backend3d = () => (view ? view.backend : null);

export { backend3d, cameraView, coverBoard, fx3d, hasWebGL2, lookAtSquare, render3d, saveSetting, settings3d, start3d };
