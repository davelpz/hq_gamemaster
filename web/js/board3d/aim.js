// board3d/aim.js: choosing a spell's or an item's target in 3D (issue #180): a ring under everyone it can be used on (red a
// monster, green a hero, gold the one chosen), the shapes that take the click, and the dark over the rest of the room.
//
// What it owns: those marks, drawn from ``ctx.aim`` (the page's list, js/board/aim.js aimList, with ``chosen``), and the
// dark, an element over the canvas with a soft hole at each target, moved with the camera every frame. What it does not
// own: who can be chosen (the server, through the page), the numbers over the heads (figures.js), or the click itself
// (pick.js reports it, and the page keeps the choice).
import * as THREE from "three";
import { canvas, ctx, FIGURE_MODELS, opt, S, WALL_FULL, WALL_LOW } from "./core.js";
import { unitBox } from "./materials.js";
import { figGroups } from "./anim.js";
import { figureKey } from "./figures.js";
import { marks, pickables, proxyMat, ringFor, screenOf } from "./pick.js";

const flat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false });
// Darker than they look: the canvas is brightened while a target is chosen (stepAimDark), and a full gold would burn out.
const MA = { monster: flat("#e0160a", 1), hero: flat("#1fa848", 1), chosen: flat("#a8801c", 1), monsterOff: flat("#e0160a", .45),
  heroOff: flat("#1fa848", .45), halo: flat("#a8801c", .4), door: flat("#ff6a4f", .4), doorOn: flat("#a8801c", .7) };
let spots = [];                             // [{x, z, h}]: where the holes in the dark are

// Called at the end of pick.js buildMarks: while a target is chosen only the targets can be clicked, so a hero standing in
// front of a goblin does not take its click.
function buildAim() {
  spots = [];
  if (!ctx.aim) return;
  pickables.length = 0;
  const faded = ctx.aim.some(t => t.chosen);
  for (const t of ctx.aim) {
    const label = `${t.name} (${t.chosen ? "chosen" : "click to choose"})`;
    if (t.kind === "door") { addDoor(t, label); continue; }
    const g = figGroups.get(t.key);         // where it is drawn: heroes sharing a square stand apart
    const x = g ? g.position.x : t.x, z = g ? g.position.z : t.y;
    const key = t.kind === "monster" ? figureKey(S.monsters[t.id]) : t.id;
    const h = opt.fig === "model" && FIGURE_MODELS[key] ? FIGURE_MODELS[key].height : .9;
    addRing(key, x, z, t.chosen ? MA.chosen : MA[t.kind + (faded ? "Off" : "")], 1.1);
    if (t.chosen) addRing(key, x, z, MA.halo, 1.34);
    const body = new THREE.Mesh(new THREE.CylinderGeometry(.42, .42, h + .3, 10), proxyMat);
    body.position.set(x, (h + .3) / 2, z);
    addTarget(body, t, label);
    spots.push({ x, z, h });
  }
}
function addRing(key, x, z, mat, scale) {
  const r = new THREE.Mesh(ringFor(key), mat);
  r.position.set(x, .03, z);
  r.scale.setScalar(scale);
  r.renderOrder = 4;
  r.userData.shared = true;                 // ringFor's shapes are shared: clear() must not dispose them
  marks.add(r);
}
function addDoor(t, label) {
  const wall = (opt.walls === "low" ? WALL_LOW : WALL_FULL) + .04, b = new THREE.Mesh(unitBox, t.chosen ? MA.doorOn : MA.door);
  b.scale.set(t.vert ? .32 : 1.02, wall, t.vert ? 1.02 : .32);
  b.position.set(t.x, wall / 2, t.y);
  b.renderOrder = 3;
  addTarget(b, t, label);
  spots.push({ x: t.x, z: t.y, h: wall });
}
function addTarget(mesh, t, label) {
  mesh.userData.pick = { kind: "aim", key: t.key, label };
  marks.add(mesh);
  pickables.push(mesh);
}

// The dark over the room, every frame: the holes follow the camera. Written only when a hole has moved.
const dark = document.createElement("div");
dark.className = "aim-dark";
dark.hidden = true;
let lastHoles = "";
function stepAimDark() {
  if (!dark.parentNode && canvas.parentNode) canvas.parentNode.appendChild(dark);
  if (dark.hidden !== !ctx.aim) {
    dark.hidden = !ctx.aim;
    canvas.style.filter = ctx.aim ? "brightness(1.6)" : "";        // the room is torch-lit: the targets stand in more light
  }
  if (!ctx.aim) return;
  const r = canvas.getBoundingClientRect();
  const holes = spots.map(s => {
    const top = screenOf(s.x, s.z, s.h + .25), foot = screenOf(s.x, s.z, 0);
    const tall = Math.hypot(foot.x - top.x, foot.y - top.y);
    const rx = Math.max(34, tall * .72).toFixed(0), ry = Math.max(34, tall * .85).toFixed(0);
    const cx = ((top.x + foot.x) / 2 - r.left).toFixed(0), cy = ((top.y + foot.y) / 2 - r.top).toFixed(0);
    return `radial-gradient(ellipse ${rx}px ${ry}px at ${cx}px ${cy}px, transparent 62%, #000)`;
  }).join(", ");
  if (holes === lastHoles) return;
  lastHoles = holes;
  dark.style.maskImage = holes;             // board.css .aim-dark: only where every one of them is dark (mask-composite)
}

export { buildAim, stepAimDark };
