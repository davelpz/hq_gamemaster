// board/settings.js: The Settings screen (issue #70), a panel of the title screen: the board view, the voice and
// where it comes from, the sound effects, and every 3D option. It is the only place these are set: the game
// screen keeps just the Menu button and the 3D camera buttons.
//
// What it owns: drawing the controls from the current values and handing each change to the module that owns
// the setting. What it does not own: the settings themselves. Each stays where it was, stored as it was
// (localStorage), so nothing changes for a browser that already played: the view and the 3D options in
// board/view3d.js ("hq.boardView", "hq.settings3d"), the title screen's look in title/backdrop.js
// ("hq.titleStyle"), the voice in board/voice.js ("hqVoice", and "hq.voiceSource"
// for server or browser voice), the sound effects in board/sfx.js ("hq.sfx"), the renderer in js/renderer.js
// ("hq.renderer").
// Two settings are the campaign's, not this browser's: "Zargon plays by himself" and who writes his words live in the
// save (game/state autoZargon and zargonVoice, issue #105), so they are sent to the server and every screen at the
// table shows the same.
import { $, act, esc, S } from "./core.js";
import { backend3d, hasWebGL2, saveSetting, setMode, settings3d, viewMode } from "./view3d.js";
import { setVoice, setVoiceSource, voiceOn, voiceSources } from "./voice.js";
import { setSfxLevel, SFX_LEVELS, sfxLevel } from "./sfx.js";
import { KEYS } from "./keys.js";
import { rendererChoice, RENDERERS, setRendererChoice } from "../renderer.js";
import { setTitleStyle, TITLE_STYLES, titleStyle } from "../title/backdrop.js";

const cap = s => s.charAt(0).toUpperCase() + s.slice(1);
// The action bar's shortcut keys (board/keys.js), listed on this screen.
const KEY_NAMES = { roll: "Roll to move", undo: "Take back move", attack: "Attack", cast: "Cast spell",
  treasure: "Search treasure", doors: "Search doors", traps: "Search traps", ask: "Ask Zargon", end: "End turn" };
function select(id, label, value, options, title = "") {
  return `<label class="st-row"${title ? ` title="${esc(title)}"` : ""}><span>${esc(label)}</span><select id="${id}">` +
    options.map(([v, t, off]) => `<option value="${esc(v)}"${String(v) === String(value) ? " selected" : ""}${off ? " disabled" : ""}>${esc(t)}</option>`).join("") +
    `</select></label>`;
}
function check(id, label, on, title = "") {
  return `<label class="st-row chk"${title ? ` title="${esc(title)}"` : ""}><span>${esc(label)}</span><input type="checkbox" id="${id}"${on ? " checked" : ""}></label>`;
}

// Under the Renderer choice: what the 3D view draws with now and, once another is chosen, a button that reloads the
// page, because the renderer is made only once. (A reload in the same tab goes back into the game.)
const drawnWith = rendererChoice();
function rendererNote() {
  const now = { webgpu: "WebGPU", webgl: "WebGL 2" }[backend3d()];
  if (rendererChoice() !== drawnWith) return `Changes when the page reloads. <button type="button" id="stReload">Reload now</button>`;
  return now ? `Drawing with ${now}.` : "";
}

// Who can speak for Zargon (/api/zargon): asked each time the screen opens, so a key set meanwhile shows up.
let zargonInfo = null;
async function loadZargon() {
  try { zargonInfo = await (await fetch("/api/zargon")).json(); } catch { zargonInfo = null; }
  drawZargon();
}
function drawZargon() {
  const box = $("stZargon");
  if (!box || !S) return;
  const z = zargonInfo, on = !!S.zargonVoice;
  const words = [["", "Nobody (he plays in silence)"], ...(z ? z.models.map(m => [m.key, m.label]) : on ? [[S.zargonVoice, S.zargonVoice]] : [])];
  let note = "His monsters move by themselves. With a Claude model he also speaks, holds grudges, answers questions, has the last word when a quest ends and remembers the campaign; each answer is a small charge on this computer's Claude API account.";
  if (z && !z.ok) note += ` ${z.why}`;
  else if (z && z.calls) note += ` This campaign so far: ${z.calls} answer${z.calls === 1 ? "" : "s"}, about $${z.cost.toFixed(2)}.`;
  box.innerHTML = check("stAuto", "Zargon plays by himself", !!S.autoZargon, "The monsters move as soon as the last hero ends their turn. Off: type go in Claude for every turn") +
    select("stWords", "His words from", S.zargonVoice || "", words) +
    `<p class="ts-note" id="stZargonNote">${esc(note)} Kept with the campaign.</p>`;
  /** @type {HTMLSelectElement} */ ($("stWords")).disabled = !S.autoZargon;
}

function drawSettings() {
  const s = settings3d(), src = voiceSources();
  const both = src.server && src.browser;
  $("stBody").innerHTML = `
    <div class="st-group"><h3>Board</h3>
      ${select("stView", "View", viewMode(), [["2d", "2D: the flat board"], ["3d", hasWebGL2 ? "3D" : "3D (this browser has no WebGL 2)", !hasWebGL2]])}
      ${select("stTitle", "Title screen", titleStyle(), TITLE_STYLES, "The scene behind the menu: the heroes in a torchlit hall, or Zargon himself")}
    </div>
    <div class="st-group"><h3>Zargon</h3>
      <div id="stZargon"></div>
    </div>
    <div class="st-group"><h3>Sound</h3>
      ${check("stVoice", "Voice: the story, call-outs and Zargon", voiceOn)}
      ${both ? select("stVoiceSrc", "Voice from", src.using, [["server", "This computer (Kokoro)"], ["browser", "The browser"]],
                      "Kokoro runs on the game server and sounds more natural; the browser's own voice is the fallback") : ""}
      ${select("stSfx", "Sound effects", sfxLevel(), SFX_LEVELS.map((n, i) => [i, cap(n)]))}
    </div>
    <div class="st-group"><h3>3D</h3>
      ${select("stGfx", "Graphics", s.gfx, [["full", "Full"], ["light", "Light (slower computers)"]], "Light: fewer pixels, smaller shadows, only the nearest torches")}
      ${select("stRenderer", "Renderer", rendererChoice(), RENDERERS, "Auto: WebGPU when this computer has it, otherwise WebGL 2")}
      <p class="ts-note" id="stRendererNote">${rendererNote()}</p>
      ${select("stWalls", "Walls", s.walls, [["cut", "Cutaway"], ["full", "Full height"], ["low", "Low"]], "Cutaway lowers the walls between you and the spot you look at")}
      ${select("stCam", "Camera speed", s.camSpeed, [[0.6, "Slow"], [1, "Normal"], [1.6, "Fast"]])}
      ${select("stTex", "Textures", s.tex, [["painted", "Painted"], ["drawn", "Simple"]])}
      ${check("stTorch", "Torchlight", s.torches)}
      ${check("stFollow", "Camera follows the action", s.follow, "The camera glides to the hero whose turn it is, and on Zargon's turn to each monster that moves or attacks")}
    </div>
    <div class="st-group"><h3>Keyboard</h3>
      <p class="st-keys">${Object.entries(KEY_NAMES).map(([a, n]) => `<span><kbd>${esc(KEYS[a].show)}</kbd> ${esc(n)}</span>`).join("")}</p>
      <p class="ts-note">In 3D: Q and E orbit, F centres on the hero, R turns them, + and - zoom. Escape closes a pop-up.</p>
    </div>
    <p class="ts-note">All but Zargon's settings are saved in this browser, so each screen at the table keeps its own.</p>`;
  drawZargon();
  loadZargon();
}

$("stBody").addEventListener("change", e => {
  const t = e.target, v = t.type === "checkbox" ? t.checked : t.value;
  switch (t.id) {
    // The server's answer is the truth: if it said no (not connected), the box goes back to what the save holds.
    case "stAuto": act("auto_zargon", { on: v }).then(drawZargon); break;
    case "stWords": act("zargon_voice", { model: v }).then(drawZargon); break;
    case "stView": setMode(v); break;
    case "stTitle": setTitleStyle(v); break;
    case "stVoice": setVoice(v); break;
    case "stVoiceSrc": setVoiceSource(v); break;
    case "stSfx": setSfxLevel(Number(v)); break;
    case "stGfx": saveSetting("gfx", v); break;
    case "stRenderer": setRendererChoice(v); $("stRendererNote").innerHTML = rendererNote(); break;
    case "stWalls": saveSetting("walls", v); break;
    case "stCam": saveSetting("camSpeed", Number(v)); break;
    case "stTex": saveSetting("tex", v); break;
    case "stTorch": saveSetting("torches", v); break;
    case "stFollow": saveSetting("follow", v); break;
  }
});
$("stBody").addEventListener("click", e => { if (e.target.id === "stReload") location.reload(); });

export { drawSettings };
