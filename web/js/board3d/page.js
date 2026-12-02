// board3d/page.js: the 3D page (board3d.html): every drawing option of the 3D view (board3d.js) as buttons,
// for judging the look. Display only, like the 3D view in the real board. It connects to the game store
// itself and hands each game/state to the view; the real board does the same in js/board/view3d.js.
import * as view from "./board3d.js";

const $ = id => document.getElementById(id);

function setFig(mode) {
  for (const k of ["model", "views4", "views1"]) $("fig_" + k).classList.toggle("on", k === mode);
  view.setOption("fig", mode);
}

const bind = (id, key) => $(id).addEventListener("change", e => view.setOption(key, e.target.checked));
bind("allBox", "all"); bind("torchBox", "torches"); bind("demoBox", "demo");
$("wallSel").addEventListener("change", e => view.setOption("walls", e.target.value));
$("gfxSel").addEventListener("change", e => view.setGraphics(e.target.value));
for (const k of ["model", "views4", "views1"]) $("fig_" + k).addEventListener("click", () => setFig(k));
$("turnFig").addEventListener("click", view.turnActive);
$("rotL").addEventListener("click", () => view.orbitBy(-Math.PI / 4));
$("rotR").addEventListener("click", () => view.orbitBy(Math.PI / 4));
$("focus").addEventListener("click", view.focus);
document.addEventListener("keydown", e => {
  const k = e.key.toLowerCase();
  if (k === "q") view.orbitBy(-Math.PI / 4);
  if (k === "e") view.orbitBy(Math.PI / 4);
  if (k === "f") view.focus();
  if (k === "r") view.turnActive();
});

view.init({ container: document.body, onStatus: t => ($("status").textContent = t) });
view.setRunning(true);
const db = HQDB.connect({ onStatus: t => ($("status").textContent = t) });
db.doc("game/state").onSnapshot(snap => {
  const S = snap.exists ? snap.data() : null;
  $("title").textContent = S && S.board ? `Quest ${S.board.quest}: ${S.board.name}` : "HeroQuest";
  view.update(S);
}, err => ($("status").textContent = "Lost connection (" + err.code + ")"));
window.b3d = view.debug;                  // for screenshots and the tests
