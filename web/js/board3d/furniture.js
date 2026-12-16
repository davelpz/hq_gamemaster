// board3d/furniture.js: furniture, backed against the nearest wall: the 3D model fitted to its squares where there
// is one (FURNITURE_MODELS), else a simple box model drawn here (MODELS), and a fireplace's glow. Split out of
// board3d.js (issue #77).

import * as THREE from "three";
import { isWallEdge } from "../layout.js";
import { dungeon, FURN_PAD, FURNITURE_MODELS, opt } from "./core.js";
import { box, cyl, M, rng } from "./materials.js";
import { furnModels } from "./models.js";
import { spots } from "./lights.js";
import { warmAt } from "./reveal.js";

// Furniture faces away from the wall it stands against: the side of its footprint with the most wall (the long
// sides only, for long pieces). Models are built along local x (length L) with their back at local -z.
function addFurniture(f, open, isRock) {
  const wallish = (d, x, y, ox, oy) => (isWallEdge(d, x, y) || isRock(ox, oy) ? 1 : 0);
  const score = { n: 0, s: 0, w: 0, e: 0 };
  for (let x = f.x; x < f.x + f.w; x++) { score.n += wallish("H", x, f.y, x, f.y - 1); score.s += wallish("H", x, f.y + f.h, x, f.y + f.h); }
  for (let y = f.y; y < f.y + f.h; y++) { score.w += wallish("V", f.x, y, f.x - 1, y); score.e += wallish("V", f.x + f.w, y, f.x + f.w, y); }
  let sides = f.w > f.h ? ["n", "s"] : f.h > f.w ? ["w", "e"] : ["n", "w", "e", "s"];
  const back = sides.reduce((a, b) => (score[b] > score[a] ? b : a));
  const rot = { n: 0, s: Math.PI, w: Math.PI / 2, e: -Math.PI / 2 }[back];
  const [L, D] = back === "n" || back === "s" ? [f.w, f.h] : [f.h, f.w];
  const g = new THREE.Group();
  g.position.set(f.x + f.w / 2, 0, f.y + f.h / 2);
  g.rotation.y = rot;
  dungeon.add(g);
  if (furnModels[f.t]) furnitureModel(g, f.t, L, D);
  else (MODELS[f.t] || MODELS.generic)(g, L, D);
}

// A fireplace's glow, flickering with the torches (box model or 3D model alike).
function fireLight(g, D) {
  g.updateMatrixWorld(true);
  const p = g.localToWorld(new THREE.Vector3(0, .3, -D / 2 + .7));
  spots.push({ x: p.x, y: p.y, z: p.z, color: "#ff7a2a", base: 3, dist: 4, phase: 9, noShadow: true, t0: warmAt(p.x, p.z) });
}

// A furniture 3D model fitted to its squares (see FURNITURE_MODELS). g is the piece's group: length L along local
// x, depth D along z, back at -z.
function furnitureModel(g, t, L, D) {
  const { root, size, center } = furnModels[t], cfg = FURNITURE_MODELS[t], n = cfg.repeat || 1;
  const Ls = (L - FURN_PAD) / n, Ds = D - FURN_PAD;
  let k = Math.min(Ls / size.x, Ds / size.z);
  let kx = cfg.fill ? Ls / size.x : k, kz = cfg.fill ? Ds / size.z : k, ky = k;
  if (cfg.shrink) { k = Math.min(k, cfg.height / size.y); kx = ky = kz = k; }
  else ky = Math.min(ky, cfg.height / size.y);
  const z = cfg.wall ? -D / 2 + FURN_PAD / 2 + size.z * kz / 2 : 0;
  for (let i = 0; i < n; i++) {
    const m = root.clone();
    m.scale.set(kx, ky, kz);
    m.position.set(-L / 2 + FURN_PAD / 2 + Ls * (i + .5) - center.x * kx, -center.y * ky + size.y * ky / 2, z - center.z * kz);
    g.add(m);
  }
  if (t === "fireplace") fireLight(g, D);
}

const MODELS = {
  generic(g, L, D) { box(M.darkWood, L - .2, .4, D - .2, 0, 0, 0, g); },
  table(g, L, D, top = M.wood) {
    box(top, L - .14, .07, D - .14, 0, .42, 0, g);
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) box(M.darkWood, .08, .42, .08, sx * (L / 2 - .16), 0, sz * (D / 2 - .16), g);
  },
  sorcerers_table(g, L, D) {
    MODELS.table(g, L, D, M.cloth);
    cyl(M.stone, .05, .18, -L / 4, .49, 0, g);
    const skull = new THREE.Mesh(new THREE.SphereGeometry(.08, 12, 10), M.stone);
    skull.position.set(L / 5, .56, -.05); skull.castShadow = true; g.add(skull);
  },
  alchemists_bench(g, L, D) {
    MODELS.table(g, L, D);
    const cols = ["#3fa35b", "#4a7fd0", "#c04a3a", "#d0b040"];
    for (let i = 0; i < 5; i++) {
      const m = new THREE.MeshStandardMaterial({ color: cols[i % 4], emissive: cols[i % 4], emissiveIntensity: .35, roughness: .2 });
      cyl(m, .05 + (i % 2) * .02, .14 + (i % 3) * .05, -L / 2 + .3 + i * (L - .6) / 4, .49, -.1 + (i % 2) * .15, g);
    }
  },
  tomb(g, L, D) {
    box(M.stone, L - .16, .42, D - .2, 0, 0, 0, g);
    box(M.darkStone, L - .06, .08, D - .1, 0, .42, 0, g);
    box(M.stone, L * .4, .05, .12, 0, .5, 0, g);
  },
  chest(g, L, D) {
    box(M.wood, .64, .3, .44, 0, 0, 0, g);
    box(M.darkWood, .66, .1, .46, 0, .3, 0, g);
    for (const x of [-.22, .22]) box(M.iron, .05, .42, .47, x, 0, 0, g);
    box(M.gold, .08, .1, .03, 0, .24, .23, g);
  },
  fireplace(g, L, D) {
    const hgt = Math.min(opt.walls === "low" ? .5 : .9, .9);
    box(M.stone, L - .1, hgt, .5, 0, 0, -D / 2 + .25, g);
    box(M.pit, L * .5, hgt * .55, .3, 0, 0, -D / 2 + .36, g, false);
    const fire = box(M.fire, L * .3, .12, .16, 0, 0, -D / 2 + .42, g, false);
    fire.castShadow = false;
    box(M.darkStone, L + .02, .08, .58, 0, hgt, -D / 2 + .27, g);
    fireLight(g, D);
  },
  throne(g, L, D) {
    box(M.red, .6, .36, .55, 0, 0, 0, g);
    box(M.gold, .66, 1.0, .1, 0, 0, -.3, g);
    for (const x of [-.31, .31]) box(M.gold, .06, .55, .5, x, 0, 0, g);
  },
  rack(g, L, D) {
    for (const z of [-.25, .25]) box(M.darkWood, L - .2, .1, .08, 0, .35, z * D, g);
    for (const sx of [-1, 1]) for (const sz of [-1, 1]) box(M.darkWood, .08, .35, .08, sx * (L / 2 - .15), 0, sz * (D / 2 - .2), g);
    for (const sx of [-1, 1]) { const r = cyl(M.wood, .07, D - .3, sx * (L / 2 - .25), .4, 0, g, 10); r.rotation.x = Math.PI / 2; r.position.y = .47; }
  },
  bookcase(g, L, D) {
    const hgt = opt.walls === "low" ? .6 : 1.05, d = Math.min(D, .4);
    box(M.darkWood, L - .08, hgt, d, 0, 0, -D / 2 + d / 2, g);
    const r = rng(21), cols = ["#7a2a22", "#2d4a6b", "#3d5a2a", "#6b5a2a", "#4a2d5a"];
    const shelves = opt.walls === "low" ? 2 : 4;
    for (let s = 0; s < shelves; s++) {
      let x = -L / 2 + .1;
      while (x < L / 2 - .15) {
        const bw = .04 + r() * .05;
        const m = new THREE.MeshStandardMaterial({ color: cols[Math.floor(r() * cols.length)], roughness: .9 });
        box(m, bw - .01, hgt / shelves * (.6 + r() * .25), .05, x + bw / 2, .04 + s * hgt / shelves, -D / 2 + d + .02, g, false);
        x += bw;
      }
    }
  },
  weapons_rack(g, L, D) {
    box(M.darkWood, L - .2, .08, .14, 0, .15, -D / 2 + .15, g);
    box(M.darkWood, L - .2, .08, .14, 0, .75, -D / 2 + .15, g);
    for (let i = 0; i < 4; i++) {
      const x = -L / 2 + .3 + i * (L - .6) / 3;
      cyl(M.wood, .02, 1.0, x, 0, -D / 2 + .22, g, 6);
      box(M.iron, .03, .16, .1, x, .9, -D / 2 + .22, g);
    }
  },
  cupboard(g, L, D) {
    const hgt = opt.walls === "low" ? .6 : 1.0, d = Math.min(D, .45);
    box(M.wood, L - .1, hgt, d, 0, 0, -D / 2 + d / 2, g);
    box(M.darkWood, .02, hgt - .1, .02, 0, .05, -D / 2 + d + .005, g, false);
    for (const x of [-.06, .06]) box(M.gold, .03, .08, .03, x, hgt / 2, -D / 2 + d + .02, g, false);
  },
};

export { addFurniture };
