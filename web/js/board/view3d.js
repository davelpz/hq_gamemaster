// board/view3d.js: the 2D / 3D switch over the map (phase 2 of the 3D board, issue #23). In 3D the map is drawn
// by the 3D view (js/board3d/board3d.js) instead of the SVG board; the side panel, dice, cards, scrolls and
// pop-ups stay as they are. The choice and the 3D camera are remembered per browser (localStorage).
//
// Playing from 3D (phase 3, issue #24): the 3D view draws what S.options offers and reports clicks (onPick); this
// module answers them with the same calls the 2D board makes (moveHero, moveAlly, the jump intent, openDoor,
// selecting a monster for the side panel's attack buttons). No rules here either.
//
// three.js and the models (about 130 MB) are loaded only the first time 3D is chosen (a dynamic import), so the
// 2D board starts as fast as before.
import { $, S, send, setStatus, TOPT, ui } from "./core.js";
import { moveAlly, moveHero, openDoor } from "./turn.js";
import { render } from "./main.js";

const MODE_KEY = "hq.boardView", CAMERA_KEY = "hq.camera3d";
const hasWebGL2 = (() => { try { return !!document.createElement("canvas").getContext("webgl2"); } catch (e) { return false; } })();
let mode = "2d", view = null, loading = null;
try { if (hasWebGL2 && localStorage.getItem(MODE_KEY) === "3d") mode = "3d"; } catch (e) { /* private mode */ }

function load() {
  if (!loading) {
    loading = import("../board3d/board3d.js").then(m => {
      view = m;
      m.init({ container: $("view3dBox"), cameraKey: CAMERA_KEY, onStatus: setStatus, onPick: picked });
      window.b3d = m.debug;               // for the console and tests/test_ui_smoke.py
      if (S) m.update(S, context());
      m.setRunning(mode === "3d");
      return m;
    }, err => {
      loading = null;
      setStatus("3D view failed to load: " + (err.message || err));
      setMode("2d");
    });
  }
  return loading;
}

function setMode(m) {
  mode = m;
  try { localStorage.setItem(MODE_KEY, m); } catch (e) { /* private mode */ }
  const is3d = m === "3d";
  document.body.classList.toggle("is3d", is3d);
  $("view3dBox").hidden = !is3d;
  $("view2dBtn").setAttribute("aria-pressed", String(!is3d));
  $("view3dBtn").setAttribute("aria-pressed", String(is3d));
  if (is3d) load();
  if (view) { view.setRunning(is3d); if (is3d && S) view.update(S, context()); }
}

// What the 3D view may offer now: the same test as the 2D board's highlights (the heroes' phase, a turn in
// progress, nothing moving), and the monster selected for the attack buttons.
const context = () => ({ interactive: !!(S && S.phase === "heroes" && S.turn && !ui.busy), selected: ui.selected });

// Called by render() with every new game/state; only the 3D view on screen is kept up to date.
function render3d() { if (view && mode === "3d" && S) view.update(S, context()); }

// A click in the 3D view: run what the 2D board runs for the same click. The server checks every intent.
function picked(p) {
  if (p.kind === "monster") { ui.selected = ui.selected === p.id ? null : p.id; render(); return; }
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
  if (mode !== "3d" || !view || e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.target.closest && e.target.closest("input, textarea, select")) return;
  if (document.querySelector(".modal-back:not([hidden]), #qnote:not([hidden]), #cardView:not([hidden])")) return;
  const k = e.key.toLowerCase();
  if (k === "q") view.orbitBy(-Math.PI / 4);
  else if (k === "e") view.orbitBy(Math.PI / 4);
  else if (k === "f") view.focus();
  else if (k === "r") view.turnActive();
  else if (k === "+" || k === "=") view.zoomBy(0.8);
  else if (k === "-" || k === "_") view.zoomBy(1.25);
});

$("view2dBtn").addEventListener("click", () => setMode("2d"));
$("view3dBtn").addEventListener("click", () => setMode("3d"));
$("orbitL").addEventListener("click", () => view && view.orbitBy(-Math.PI / 4));
$("orbitR").addEventListener("click", () => view && view.orbitBy(Math.PI / 4));
$("focus3d").addEventListener("click", () => view && view.focus());
if (!hasWebGL2) { $("view3dBtn").disabled = true; $("view3dBtn").title = "This browser has no WebGL 2 (check that hardware acceleration is on)"; }
setMode(mode);

export { render3d };
