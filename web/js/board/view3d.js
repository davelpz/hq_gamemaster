// board/view3d.js: the 2D / 3D switch over the map (phase 2 of the 3D board, issue #23). In 3D the map is drawn
// by the 3D view (js/board3d/board3d.js) instead of the SVG board; the side panel, dice, cards, scrolls and
// pop-ups stay as they are. Display only in this phase: moves, doors and attacks are still made from 2D or by
// Claude, and the 3D view shows them. The choice and the 3D camera are remembered per browser (localStorage).
//
// three.js and the models (about 130 MB) are loaded only the first time 3D is chosen (a dynamic import), so the
// 2D board starts as fast as before.
import { $, S, setStatus } from "./core.js";

const MODE_KEY = "hq.boardView", CAMERA_KEY = "hq.camera3d";
const hasWebGL2 = (() => { try { return !!document.createElement("canvas").getContext("webgl2"); } catch (e) { return false; } })();
let mode = "2d", view = null, loading = null;
try { if (hasWebGL2 && localStorage.getItem(MODE_KEY) === "3d") mode = "3d"; } catch (e) { /* private mode */ }

function load() {
  if (!loading) {
    loading = import("../board3d/board3d.js").then(m => {
      view = m;
      m.init({ container: $("view3dBox"), cameraKey: CAMERA_KEY, onStatus: setStatus });
      window.b3d = m.debug;               // for the console and tests/test_ui_smoke.py
      if (S) m.update(S);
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
  if (view) { view.setRunning(is3d); if (is3d && S) view.update(S); }
}

// Called by render() with every new game/state; only the 3D view on screen is kept up to date.
function render3d() { if (view && mode === "3d" && S) view.update(S); }

// Q / E orbit, F centers on the active hero, R turns them (only in 3D, and not while a pop-up is open).
document.addEventListener("keydown", e => {
  if (mode !== "3d" || !view || e.ctrlKey || e.altKey || e.metaKey) return;
  if (e.target.closest && e.target.closest("input, textarea, select")) return;
  if (document.querySelector(".modal-back:not([hidden]), #qnote:not([hidden]), #cardView:not([hidden])")) return;
  const k = e.key.toLowerCase();
  if (k === "q") view.orbitBy(-Math.PI / 4);
  else if (k === "e") view.orbitBy(Math.PI / 4);
  else if (k === "f") view.focus();
  else if (k === "r") view.turnActive();
});

$("view2dBtn").addEventListener("click", () => setMode("2d"));
$("view3dBtn").addEventListener("click", () => setMode("3d"));
$("orbitL").addEventListener("click", () => view && view.orbitBy(-Math.PI / 4));
$("orbitR").addEventListener("click", () => view && view.orbitBy(Math.PI / 4));
$("focus3d").addEventListener("click", () => view && view.focus());
if (!hasWebGL2) { $("view3dBtn").disabled = true; $("view3dBtn").title = "This browser has no WebGL 2 (check that hardware acceleration is on)"; }
setMode(mode);

export { render3d };
