// board3d/board3d.js: the 3D view of the board (three.js; tracking issue #30). It draws game/state as a dungeon
// you can orbit, and computes no rules and sends nothing. The board (index.html) shows it behind its 2D / 3D
// switch (js/board/view3d.js; phase 2, issue #23; the default view since phase 8, issue #29). It owns the scene,
// the camera and the frame loop; the page owns its buttons, the settings and the connection, and calls
// update(state) with every new game/state. It copies the few fixed-board
// helpers it needs instead of importing js/board/ (whose core.js boots the full board).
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

import * as THREE from "three";
import { OrbitControls } from "three/addons/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

// ---------- The fixed board (same as web/js/board/core.js) ----------
const W = 26, H = 19;
const ROOMS = {
  A:[[1,1,4,3]], B:[[5,1,8,3]], C:[[1,4,4,8]], D:[[5,4,8,8]], E:[[9,1,11,5]],
  F:[[14,1,16,5]], G:[[17,1,20,4]], H:[[21,1,24,4]], I:[[17,5,20,8]], J:[[21,5,24,8]],
  K:[[10,7,15,11]],
  L:[[1,10,4,13]], M:[[5,10,6,12]], N:[[7,10,8,12]], O:[[1,14,4,17]], P:[[5,13,8,17]], Q:[[9,13,11,17]],
  R:[[14,13,17,17]], S:[[17,10,20,12],[18,13,20,13]], T:[[21,10,24,13]], U:[[18,14,20,17]], V:[[21,14,24,17]]
};
const REGION = Array.from({ length: H }, () => Array(W).fill(null));
for (const [k, rects] of Object.entries(ROOMS)) for (const [x1, y1, x2, y2] of rects)
  for (let y = y1; y <= y2; y++) for (let x = x1; x <= x2; x++) REGION[y][x] = k;
const inB = (x, y) => x >= 0 && y >= 0 && x < W && y < H;
const reg = (x, y) => (inB(x, y) ? REGION[y][x] : undefined);
const K = (x, y) => x + "," + y;
// V:x:y is the edge between (x-1, y) and (x, y); H:x:y the edge between (x, y-1) and (x, y).
function isWallEdge(d, x, y) {
  if (d === "V") return x <= 0 || x >= W || reg(x - 1, y) !== reg(x, y);
  return y <= 0 || y >= H || reg(x, y - 1) !== reg(x, y);
}

// ---------- Settings ----------
const WALL_FULL = 0.95, WALL_LOW = 0.3;   // wall heights (a square is 1)
const WALL_T = 0.16;                      // wall thickness
const FIG_H = 1.2;                        // a picture standee's height
const STAIRS_DEPTH = .18;                 // how far the stairway model goes below the floor
const PIT_DEPTH = .3;                     // the same for the pit model
const SCONCE_Y = .4;                      // the bottom of a wall torch, above the floor
// Turns the torch model, made side-on (plate at -x, arm along +x but about 25 degrees off square), so its arm
// and torch stand straight out from the wall: a quarter turn less those 25 degrees (15 measured from the model's
// vertices, then 10 more by eye: Dave, 2 Dec 2026).
const SCONCE_TURN = -Math.PI / 2 + 25 * Math.PI / 180;
const VIEWS = ["front", "right", "back", "left"];
const FIGURE_VIEWS = { barbarian: VIEWS }; // the pictures we have so far: web/figures/<id>-<view>.png
// The figure models, keyed by hero id, monster type (data/monsters.json), ally id or a named monster's name, each
// with its height in squares (base to the top of the model). Each model was made on its own, at its own scale, so neither
// its size in the file nor its base says how big it should be next to the others: the height is set by eye
// here (the Dwarf a head shorter than the rest).
const FIGURE_MODELS = {};                 // id -> {height}: models.json "figures" (filled by init)
// The furniture models (web/models/furniture/<type>.glb). Each was made facing +z with its length along x, but
// at its own proportions: a table scaled to fill its 3x2 squares would stand taller than the heroes. So each is
// fitted to its footprint and then held to `height` (squares): pressed down to it, or with `shrink`, scaled down
// evenly (small pieces, where a squashed look would show). `repeat` puts that many copies side by side (a row of
// bookcases, not one bookcase stretched three squares). `wall`: the back stands against the wall. `fill`: stretch
// to the whole footprint instead of keeping the model's width-to-depth ratio.
const FURNITURE_MODELS = {};              // type -> {height, repeat, wall, fill, shrink}: models.json "furniture"
const FURN_PAD = .1;                      // room left around a furniture model inside its squares
// The other board pieces made as models (web/models/board/<name>.glb), each made facing +z. Until one loads,
// or without it, the simple version drawn here is used. secret_door is a found secret door (game/state
// secretFound, which only ever lists found ones: a secret door is not in game/state at all before that).
const BOARD_PIECES = [];                  // models.json "board": door, door_frame, stairs, remains, torch, pit, ...
// Dressing for rooms with no furniture (web/models/decor/<id>.glb, models.json "decor"): a banner, chains or crossed
// weapons on a wall, a heap of skulls in a corner. Only for show: it never blocks a square, is not in game/state,
// and the same room always gets the same pieces (see dressRooms). Each is held to `height` (squares) at its own
// proportions; `wall` pieces hang with their flat back on the wall, the others stand tucked into a corner.
const DECOR_MODELS = {};                  // id -> {height, wall}: models.json "decor"
const BASE_SLICE = 0.03;
// The widest a figure's base may be (radius, squares): a model made with a broad base (the gargoyle's wings and
// rock) is scaled down until its base fits its own square, so it never stands over the next one and the rings
// round it (ringFor) stay outside it (Dave, 3 Dec 2026: Verag's base hid the selection ring).
const BASE_MAX_R = .46;                  // the bottom 3% of a model's height is taken as its base
const TORCH_GAP = 5;                      // corridor torches are at least this many squares apart

let S = null, HERO = {}, MON = {};
let report = () => {};                    // where load errors go (init's onStatus)
// The settings (the board's Settings panel, js/board/view3d.js, through setOption and setGraphics):
// walls: cut (cutaway), full, low. torches: torchlight on or off. camSpeed: how fast dragging and the wheel turn
// and zoom the camera (1 normal). all: draw the whole map, fog or not (console only). fig: how the figures are
// drawn: model, views4 or views1 (console only, see above).
// gfx: "full" or "light" (setGraphics): light draws fewer pixels, smaller shadows, no shadows from the models and
// only the torches nearest the spot looked at, for slower graphics chips (Dave's laptop drew 10 a second in full).
// tex: "painted" or "drawn" floor and wall textures (see Painted textures).
const opt = { all: false, walls: "cut", torches: true, fig: "model", gfx: "full", camSpeed: 1, tex: "painted", follow: true };
// Each hero's facing, in quarter turns from north: 0 north, 1 east, 2 south, 3 west.
const facing = { barbarian: 2, dwarf: 2, elf: 2, wizard: 2 };

// ---------- Renderer, scene, camera ----------
const canvas = document.createElement("canvas");   // the page puts it where it wants it (mount)
canvas.className = "view3d";
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(pixelRatio());
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;
const scene = new THREE.Scene();
scene.background = new THREE.Color("#0e0b0a");
const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 200);
camera.position.set(13, 16, 30);
const controls = new OrbitControls(camera, canvas);
controls.target.set(13, 0, 9.5);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.screenSpacePanning = false;      // pan along the floor
controls.minDistance = 2.5;
controls.maxDistance = 40;
controls.minPolarAngle = 0.25;            // never straight down: standees look thin from above
controls.maxPolarAngle = 1.32;            // never below the floor
controls.update();

// Lights: a dim cool fill, a warm key light that casts the shadows, and torches in the explored rooms and corridors.
const fill = new THREE.HemisphereLight("#8a9bb8", "#3a2a1e", 0.9);
scene.add(fill);
const sun = new THREE.DirectionalLight("#ffe2b8", 1.6);
sun.position.set(4, 18, 2);
sun.target.position.set(13, 0, 9.5);
sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096);
Object.assign(sun.shadow.camera, { left: -17, right: 17, top: 14, bottom: -14, near: 1, far: 50 });
sun.shadow.bias = -0.0005;
sun.shadow.normalBias = 0.02;
scene.add(sun, sun.target);

// Below everything, a dark ground so the unexplored dungeon is a void, not the page background.
const ground = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.MeshStandardMaterial({ color: "#0b0908", roughness: 1 }));
ground.rotation.x = -Math.PI / 2;
ground.position.set(13, -0.12, 9.5);
scene.add(ground);

const dungeon = new THREE.Group();        // rebuilt on every state change
const figures = new THREE.Group();
scene.add(dungeon, figures);
let torches = [];                         // {light, base, phase}
let standees = [];                        // picture standees to turn every frame
// Cutaway walls: every wall piece, rock mass and door, so the ones between the camera and the spot it looks at
// can drop to low walls (updateCutaway, every frame). {im, i, x, z, sx, sz, full, low, h} for instanced pieces,
// {group, x, z, full, low, h} for doors.
let cutaway = [];

// ---------- Procedural textures (canvas) ----------
function rng(seed) {                      // mulberry32: the same stones every time
  let a = seed >>> 0;
  return () => { a |= 0; a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
}
function canvasTex(w, h, draw, repeat) {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = renderer.capabilities.getMaxAnisotropy();
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; }
  return t;
}
// One floor square: four worn flagstones with mortar, and a darker groove at the square's edge so squares can
// still be counted.
function flagstones(base, seed) {
  return canvasTex(256, 256, (g, w, h) => {
    const r = rng(seed);
    g.fillStyle = "#2a221d"; g.fillRect(0, 0, w, h);
    const cut = 128 + (r() - .5) * 30, cutY = 128 + (r() - .5) * 30;
    const stones = [[6, 6, cut - 4, cutY - 4], [cut + 2, 6, w - 6, cutY + 10], [6, cutY + 2, cut + 12, h - 6], [cut + 16, cutY + 14, w - 6, h - 6]];
    for (const [x0, y0, x1, y1] of stones) {
      const c = new THREE.Color(base).offsetHSL(0, 0, (r() - .5) * .08);
      g.fillStyle = "#" + c.getHexString();
      g.beginPath(); g.roundRect(x0, y0, x1 - x0, y1 - y0, 10); g.fill();
      for (let i = 0; i < 260; i++) {
        g.fillStyle = r() < .5 ? "rgba(0,0,0,.10)" : "rgba(255,255,255,.07)";
        g.fillRect(x0 + r() * (x1 - x0), y0 + r() * (y1 - y0), 2 + r() * 4, 2 + r() * 4);
      }
      if (r() < .5) {                                     // a crack
        g.strokeStyle = "rgba(20,14,10,.55)"; g.lineWidth = 1.5; g.beginPath();
        let px = x0 + (x1 - x0) * r(), py = y0 + 4;
        g.moveTo(px, py);
        for (let i = 0; i < 5; i++) { px += (r() - .5) * 30; py += (y1 - y0) / 5; g.lineTo(px, py); }
        g.stroke();
      }
    }
    g.strokeStyle = "rgba(10,8,6,.85)"; g.lineWidth = 6; g.strokeRect(0, 0, w, h);
  });
}
// Stone blocks for the walls: one unit long, half a unit tall (repeated up the wall).
const brick = canvasTex(256, 128, (g, w, h) => {
  const r = rng(7);
  g.fillStyle = "#3a302a"; g.fillRect(0, 0, w, h);
  const rows = 3, rh = h / rows;
  for (let i = 0; i < rows; i++) {
    let x = i % 2 ? -40 : 0;
    while (x < w) {
      const bw = 70 + r() * 40;
      const c = new THREE.Color("#8a7d70").offsetHSL(0, (r() - .5) * .05, (r() - .5) * .12);
      g.fillStyle = "#" + c.getHexString();
      g.beginPath(); g.roundRect(x + 2, i * rh + 2, bw - 4, rh - 4, 4); g.fill();
      for (let j = 0; j < 90; j++) {
        g.fillStyle = r() < .5 ? "rgba(0,0,0,.12)" : "rgba(255,255,255,.08)";
        g.fillRect(x + r() * bw, i * rh + r() * rh, 2 + r() * 3, 2 + r() * 3);
      }
      x += bw;
    }
  }
}, true);
const roughRock = canvasTex(128, 128, (g, w, h) => {
  const r = rng(3);
  g.fillStyle = "#2c2628"; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 700; i++) {
    g.fillStyle = r() < .5 ? "rgba(0,0,0,.25)" : "rgba(255,255,255,.06)";
    g.fillRect(r() * w, r() * h, 2 + r() * 6, 2 + r() * 6);
  }
}, true);
const woodTex = canvasTex(128, 128, (g, w, h) => {
  const r = rng(11);
  g.fillStyle = "#6b4426"; g.fillRect(0, 0, w, h);
  for (let i = 0; i < 40; i++) {
    g.strokeStyle = r() < .5 ? "rgba(30,15,5,.35)" : "rgba(255,220,170,.10)";
    g.lineWidth = 1 + r() * 2; g.beginPath();
    const y = r() * h; g.moveTo(0, y); g.bezierCurveTo(w / 3, y + (r() - .5) * 8, 2 * w / 3, y + (r() - .5) * 8, w, y + (r() - .5) * 6);
    g.stroke();
  }
  g.strokeStyle = "rgba(20,10,4,.7)"; g.lineWidth = 3;
  for (const x of [w / 3, 2 * w / 3]) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); }
}, true);

// ---------- Materials and shared geometry ----------
const M = {
  room: new THREE.MeshStandardMaterial({ map: flagstones("#b8a98f", 1), roughness: .92 }),
  corridor: new THREE.MeshStandardMaterial({ map: flagstones("#7d766c", 2), roughness: .95 }),
  wall: new THREE.MeshStandardMaterial({ map: brick, roughness: .9 }),
  wallTop: new THREE.MeshStandardMaterial({ color: "#5d524a", roughness: .95 }),
  post: new THREE.MeshStandardMaterial({ map: brick, color: "#cfc5bb", roughness: .9 }),
  rock: new THREE.MeshStandardMaterial({ map: roughRock, roughness: 1 }),
  wood: new THREE.MeshStandardMaterial({ map: woodTex, roughness: .8 }),
  darkWood: new THREE.MeshStandardMaterial({ map: woodTex, color: "#7a6a60", roughness: .8 }),
  iron: new THREE.MeshStandardMaterial({ color: "#3d3d42", roughness: .5, metalness: .7 }),
  gold: new THREE.MeshStandardMaterial({ color: "#c9a14a", roughness: .35, metalness: .8 }),
  stone: new THREE.MeshStandardMaterial({ color: "#8d867e", roughness: .9 }),
  darkStone: new THREE.MeshStandardMaterial({ color: "#5c5650", roughness: .95 }),
  cloth: new THREE.MeshStandardMaterial({ color: "#4a2f63", roughness: 1 }),
  red: new THREE.MeshStandardMaterial({ color: "#7a1f24", roughness: .9 }),
  pit: new THREE.MeshStandardMaterial({ color: "#050403", roughness: 1 }),
  pitWall: new THREE.MeshStandardMaterial({ map: roughRock, color: "#6a5a50", roughness: 1 }),
  fire: new THREE.MeshStandardMaterial({ color: "#ff8a2a", emissive: "#ff6a10", emissiveIntensity: 2.2 }),
  trap: new THREE.MeshBasicMaterial({ color: "#e0602a", transparent: true, opacity: .75, depthWrite: false }),
  ring: new THREE.MeshBasicMaterial({ color: "#e8c25a", transparent: true, opacity: .95, depthWrite: false }),
  base: new THREE.MeshStandardMaterial({ color: "#1d1a18", roughness: .6 }),
};

// ---------- Painted textures ----------
// opt.tex "painted" (the default) dresses the floors and walls in the hand-painted pictures in
// web/models/textures/ instead of the drawn ones above; "drawn" goes back (the Settings panel's Textures).
// Each picture tiles seamlessly, so it is laid across the floor rather than once per square: the stones run on
// from square to square. A room picture covers 2 by 2 squares and a corridor picture 4 by 4 (its cobbles are
// small), so a square shows one part of it: one material per part (a clone of the texture with its own offset;
// clones share the image, so it is uploaded once), and the floor is one instanced mesh per part. The dark groove
// at each square's edge is painted in, so squares can still be counted. The wall picture is one unit wide and
// one unit tall, which makes its bricks about brick-sized next to a figure. Until the pictures load (or if they
// fail) the drawn textures stay.
const PAINTED = {
  room: { file: "room_floor.jpg", squares: 2 },
  corridor: { file: "corridor_floor.jpg", squares: 4 },
  wall: { file: "wall.jpg" },
};
const painted = {};                       // room / corridor: [material per part]; wall: the texture
function loadPainted() {
  const imgs = new THREE.ImageLoader();
  for (const [kind, { file, squares }] of Object.entries(PAINTED)) {
    imgs.load("models/textures/" + file, img => {
      if (kind === "wall") {
        const t = new THREE.Texture(img);
        t.colorSpace = THREE.SRGBColorSpace;
        t.anisotropy = renderer.capabilities.getMaxAnisotropy();
        t.wrapS = t.wrapT = THREE.RepeatWrapping;
        t.needsUpdate = true;
        painted.wall = t;
      } else {
        const tex = canvasTex(img.width, img.height, (g, w, h) => {
          g.drawImage(img, 0, 0, w, h);
          g.strokeStyle = "rgba(10,8,6,.8)"; g.lineWidth = Math.round(w / squares * .024);
          for (let i = 0; i <= squares; i++) {
            const p = i * w / squares;
            g.beginPath(); g.moveTo(p, 0); g.lineTo(p, h); g.moveTo(0, p); g.lineTo(w, p); g.stroke();
          }
        }, true);
        const mats = [];
        // Part (i, j) is the square at x % squares == i, y % squares == j. A box's top face has u along +x and
        // v running from 1 at its north edge to 0 at its south edge, hence the flipped row.
        for (let j = 0; j < squares; j++) for (let i = 0; i < squares; i++) {
          const t = tex.clone();
          t.repeat.set(1 / squares, 1 / squares);
          t.offset.set(i / squares, (squares - 1 - j) / squares);
          mats.push(new THREE.MeshStandardMaterial({ map: t, roughness: M[kind].roughness }));
        }
        painted[kind] = mats;
      }
      if (opt.tex === "painted") build();
    }, undefined, () => report("Could not load the painted texture " + file + "; the drawn one stays."));
  }
}

const unitBox = new THREE.BoxGeometry(1, 1, 1);
// A box mesh: size (sx, sy, sz), standing on y0, centered on (x, z).
function box(mat, sx, sy, sz, x, y0, z, parent, shadow = true) {
  const m = new THREE.Mesh(unitBox, mat);
  m.scale.set(sx, sy, sz);
  m.position.set(x, y0 + sy / 2, z);
  m.castShadow = shadow; m.receiveShadow = true;
  (parent || dungeon).add(m);
  return m;
}
function cyl(mat, r, h, x, y0, z, parent, seg = 14) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), mat);
  m.position.set(x, y0 + h / 2, z);
  m.castShadow = true; m.receiveShadow = true;
  parent.add(m);
  return m;
}

// ---------- What is known ----------
function explored() {
  if (opt.all || !Array.isArray(S.seenCells)) return null;             // null: everything
  const out = new Set(S.seenCells), rooms = S.rooms || {};
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) { const r = reg(x, y); if (r && rooms[r]) out.add(K(x, y)); }
  const st = S.board && S.board.stairs;
  if (st) for (const [dx, dy] of [[0, 0], [1, 0], [0, 1], [1, 1]]) out.add(K(st.x + dx, st.y + dy));
  return out;
}

// ---------- Building the dungeon ----------
function clear(group) {
  for (const c of [...group.children]) {
    group.remove(c);
    c.traverse(o => { if (o.geometry && o.geometry !== unitBox && !o.userData.shared) o.geometry.dispose(); });
  }
}

// Rebuild what changed: the dungeon when its key changed (or force), the figures always.
let dungeonSig = null, buildMs = 0;       // buildMs: how long the last dungeon rebuild took (debug.stats)
function build(force = true) {
  const sig = S ? dungeonKey() : null;
  if (force || sig !== dungeonSig) { const t = performance.now(); dungeonSig = sig; buildDungeon(); buildMs = Math.round(performance.now() - t); }
  clear(figures);
  standees = []; modelFigs = []; pickables = [];
  figGroups = new Map();
  if (S) addFigures();
  startGlides();
  buildMarks();
  wake();
}
// Everything the dungeon layer draws from: when none of it changes, a state push only moves figures.
function dungeonKey() {
  return JSON.stringify([S.board, S.seenCells, S.rooms, S.doors, S.secretFound, S.furniture, S.traps, S.blocked, opt.all, opt.walls,
    opt.torches, opt.tex, Object.keys(furnModels).length, Object.keys(pieces).length, Object.keys(painted).length,
    Object.keys(decorModels).length]);
}

function buildDungeon() {
  clear(dungeon);
  for (const t of torches) t.light.intensity = 0;
  lightsUsed = 0;
  torches = []; cutaway = []; spots = [];
  if (!S) return;
  const WH = opt.walls === "low" ? WALL_LOW : WALL_FULL;
  const paint = opt.tex === "painted";
  const wallTex = paint && painted.wall ? painted.wall : brick;
  M.wall.map = M.post.map = wallTex;
  wallTex.repeat.set(1, WH / (wallTex === brick ? 0.5 : 1));   // the drawn bricks are half a unit tall
  const known = explored();
  const isKnown = (x, y) => !known || known.has(K(x, y));
  const rock = new Set((S.board && S.board.rock) || []);
  const isRock = (x, y) => rock.has(K(x, y));
  const open = (x, y) => inB(x, y) && isKnown(x, y) && !isRock(x, y);
  const doors = S.doors || {};
  const secret = new Set(S.secretFound || []);       // found secret doors: stone, not wood
  const st = S.board && S.board.stairs;
  const isStairs = (x, y) => st && x >= st.x && x < st.x + 2 && y >= st.y && y < st.y + 2;
  const pits = new Set(Object.values(S.traps || {}).filter(t => t.kind === "pit" && t.sprung).map(t => K(t.x, t.y)));
  fresh = freshCells(isKnown);
  fogEdges(isKnown, isRock);

  // Floors: one instanced mesh for room squares, one for corridors.
  const cells = { room: [], corridor: [] };
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
    if (open(x, y) && !isStairs(x, y) && !pits.has(K(x, y))) cells[reg(x, y) ? "room" : "corridor"].push([x, y]);
  const tile = new THREE.BoxGeometry(1, 0.1, 1);
  const mtx = new THREE.Matrix4();
  for (const [kind, list] of Object.entries(cells)) {
    if (!list.length) continue;
    if (paint && painted[kind]) {
      // Painted: each square shows its own part of the picture, not turned, so the stones join up.
      const P = PAINTED[kind].squares, parts = painted[kind].map(() => []);
      for (const [x, y] of list) parts[(y % P) * P + (x % P)].push([x, y]);
      parts.forEach((sq, p) => {
        if (!sq.length) return;
        const im = new THREE.InstancedMesh(tile, painted[kind][p], sq.length);
        sq.forEach(([x, y], i) => { mtx.makeTranslation(x + .5, -0.05, y + .5); im.setMatrixAt(i, mtx); });
        im.receiveShadow = true;
        dungeon.add(im);
      });
      continue;
    }
    const im = new THREE.InstancedMesh(tile, M[kind], list.length);
    const r = rng(kind === "room" ? 5 : 6);
    list.forEach(([x, y], i) => {
      // Turn each tile a random quarter turn so the stones do not repeat.
      mtx.makeRotationY(Math.floor(r() * 4) * Math.PI / 2).setPosition(x + .5, -0.05, y + .5);
      im.setMatrixAt(i, mtx);
    });
    im.receiveShadow = true;
    dungeon.add(im);
  }

  // The stairway (2x2): stone steps going down toward the far side.
  if (st && isKnown(st.x, st.y) && pieces.stairs) {
    // The model, sunk so its rim is level with the floor (it is the way down, and figures stand on it).
    const m = piece("stairs", 2, STAIRS_DEPTH, 2);
    m.position.add(new THREE.Vector3(st.x + 1, -STAIRS_DEPTH + .02, st.y + 1));
    dungeon.add(m);
  } else if (st && isKnown(st.x, st.y)) {
    for (let i = 0; i < 6; i++) {
      const h = 0.1 - i * 0.035;
      const m = box(i % 2 ? M.darkStone : M.stone, 2, 0.1, 1 / 3, st.x + 1, h - 0.1, st.y + (i + .5) / 3);
      m.castShadow = false;
    }
    box(M.darkStone, 2.04, 0.18, 0.06, st.x + 1, -0.04, st.y + 0.03);
  }

  // Walls: a stone segment on every wall edge next to an open square, and a post on every corner a segment
  // or a door touches, so joints look solid from every side.
  const posts = new Set();
  const edgeSeen = (d, x, y) => {
    const a = d === "V" ? [x - 1, y] : [x, y - 1];
    return open(...a) || open(x, y);
  };
  const wallMats = [M.wall, M.wall, M.wallTop, M.wallTop, M.wall, M.wall];
  const segs = [];
  for (const d of ["V", "H"]) {
    for (let y = 0; y < H + (d === "H" ? 1 : 0); y++) for (let x = 0; x < W + (d === "V" ? 1 : 0); x++) {
      const key = `${d}:${x}:${y}`;
      if (!edgeSeen(d, x, y)) continue;
      if (key in doors) { addDoor(d, x, y, doors[key], WH, secret.has(key)); posts.add(K(x, y)); posts.add(d === "V" ? K(x, y + 1) : K(x + 1, y)); continue; }
      if (!isWallEdge(d, x, y)) continue;
      segs.push([d, x, y]);
      posts.add(K(x, y)); posts.add(d === "V" ? K(x, y + 1) : K(x + 1, y));
    }
  }
  if (segs.length) {
    const im = new THREE.InstancedMesh(unitBox, wallMats, segs.length);
    const q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
    segs.forEach(([d, x, y], i) => {
      if (d === "V") { s.set(WALL_T, WH, 1); p.set(x, WH / 2, y + .5); } else { s.set(1, WH, WALL_T); p.set(x + .5, WH / 2, y); }
      im.setMatrixAt(i, mtx.compose(p, q, s));
      cutaway.push({ im, i, x: p.x, z: p.z, sx: s.x, sz: s.z, full: WH, low: WALL_LOW, h: WH });
    });
    im.castShadow = true; im.receiveShadow = true;
    dungeon.add(im);
  }
  if (posts.size) {
    const im = new THREE.InstancedMesh(unitBox, M.post, posts.size);
    const q = new THREE.Quaternion(), s = new THREE.Vector3(0.24, WH + 0.04, 0.24), p = new THREE.Vector3();
    [...posts].forEach((k, i) => {
      const [x, y] = k.split(",").map(Number);
      im.setMatrixAt(i, mtx.compose(p.set(x, (WH + .04) / 2, y), q, s));
      cutaway.push({ im, i, x, z: y, sx: .24, sz: .24, full: WH + .04, low: WALL_LOW + .04, h: WH + .04 });
    });
    im.castShadow = true; im.receiveShadow = true;
    dungeon.add(im);
  }

  // Rock: solid masses, only beside open squares (the rest of the rock is never seen).
  const near = (x, y) => [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]].some(([dx, dy]) => open(x + dx, y + dy));
  const rocks = [];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (isRock(x, y) && near(x, y)) rocks.push([x, y]);
  if (rocks.length) {
    const im = new THREE.InstancedMesh(unitBox, M.rock, rocks.length);
    const q = new THREE.Quaternion(), s = new THREE.Vector3(1, WH - 0.02, 1), p = new THREE.Vector3();
    rocks.forEach(([x, y], i) => {
      im.setMatrixAt(i, mtx.compose(p.set(x + .5, (WH - .02) / 2, y + .5), q, s));
      cutaway.push({ im, i, x: x + .5, z: y + .5, sx: 1, sz: 1, full: WH - .02, low: WALL_LOW - .02, h: WH - .02 });
    });
    im.castShadow = true; im.receiveShadow = true;
    dungeon.add(im);
  }

  // Furniture, rubble, traps.
  for (const f of Object.values(S.furniture || {})) if (isKnown(f.x, f.y)) addFurniture(f, open, isRock);
  for (const b of Object.values(S.blocked || {})) if (isKnown(b.x, b.y)) rubble(b.x, b.y, 0.55, 40 + b.x * 7 + b.y);
  for (const t of Object.values(S.traps || {})) if (isKnown(t.x, t.y)) addTrap(t);

  // Torches: a warm flickering light over every explored room, sized to the room, and dimmer ones along the
  // explored corridors, at least TORCH_GAP squares apart, so the whole board is lit evenly when everything
  // is on show. (It used to be the 8 rooms nearest the camera's target, which left far rooms dark.) Point
  // lights without shadows are cheap; a full board is about 22 rooms and 15 corridor torches.
  const under = new Set();                 // squares with furniture on them
  for (const f of Object.values(S.furniture || {})) for (let y = f.y; y < f.y + (f.h || 1); y++) for (let x = f.x; x < f.x + (f.w || 1); x++) under.add(K(x, y));
  const walls = (x, y) => [                 // the four sides of square (x, y): edge, spot on the wall face, turn
    ["H", x, y, x + .5, y + WALL_T / 2, 0, x, y - 1], ["V", x, y, x + WALL_T / 2, y + .5, Math.PI / 2, x - 1, y],
    ["V", x + 1, y, x + 1 - WALL_T / 2, y + .5, -Math.PI / 2, x + 1, y], ["H", x, y + 1, x + .5, y + 1 - WALL_T / 2, Math.PI, x, y + 1]];
  const solid = ([d, ex, ey, , , , ox, oy]) => !(`${d}:${ex}:${ey}` in doors) && (isWallEdge(d, ex, ey) || isRock(ox, oy) || !inB(ox, oy));
  // A room is dressed and lit only if it is seen and not walled off as rock: a quest that leaves rooms out of
  // play (Quest 2) fills them with rock, and a full reveal (the alarm, or the end of the quest) marks them seen
  // too, which used to hang torches and decorations in the empty dark where those rooms would be.
  const roomKnown = rects => rects.some(([x1, y1, x2, y2]) => open(x1, y1) && open(x2, y2));
  const lit = new Set();                    // wall edges with a torch on them (dressRooms leaves them alone)
  if (opt.torches) {
    let i = 0;
    const torch = (x, z, base, dist) => spots.push({ x, y: 1.5, z, color: "#ffa24a", base, dist, phase: (i++) * 1.7, t0: warmAt(x, z) });
    // A torch you can see goes on a wall of each lit room (the north wall's middle first, then outward and round
    // the other walls, never over a door or furniture) and beside each corridor light. The light itself stays
    // where it was, high in the middle, so rooms stay evenly lit.
    const sconceOn = (x, y, sides) => {
      const w = walls(x, y).find((e, j) => sides.includes(j) && solid(e));
      if (w) { sconce(w[3], w[4], w[5]); lit.add(w.slice(0, 3).join(":")); }
      return !!w;
    };
    for (const [k, rects] of Object.entries(ROOMS)) {
      if (!roomKnown(rects)) continue;
      const [x1, y1, x2, y2] = rects[0], w = x2 - x1 + 1, h = y2 - y1 + 1;
      torch((x1 + x2 + 1) / 2, (y1 + y2 + 1) / 2, 6, Math.max(7, Math.hypot(w, h) + 3));
      const mid = (a, b) => [...Array(b - a + 1).keys()].map(i => a + i).sort((p, q) => Math.abs(p - (a + b) / 2) - Math.abs(q - (a + b) / 2));
      const tries = [...mid(x1, x2).map(x => [x, y1, 0]), ...mid(y1, y2).map(y => [x1, y, 1]), ...mid(y1, y2).map(y => [x2, y, 2]), ...mid(x1, x2).map(x => [x, y2, 3])];
      tries.some(([x, y, side]) => !under.has(K(x, y)) && sconceOn(x, y, [side]));
    }
    const lights = [];
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
      if (reg(x, y) || !open(x, y) || isStairs(x, y)) continue;
      if (lights.some(([lx, ly]) => Math.max(Math.abs(lx - x), Math.abs(ly - y)) < TORCH_GAP)) continue;
      lights.push([x, y]);
      if (opt.gfx !== "light") torch(x + .5, y + .5, 3, 6);    // light graphics: corridors take the fill light
      sconceOn(x, y, [0, 1, 2, 3]);
    }
  }
  dressRooms({ under, walls, solid, roomKnown, lit, isStairs, doors });
  assignLights();
  if (fresh) liftVeils(fresh);
}

// A door on edge (d, x, y): posts each side (from the wall pass), a lintel when walls are tall, and a wooden
// panel that is closed in the gap or swung open against the wall. A found secret door (secret) is a slab of the
// wall's stone instead (the secret_door model), so it still looks like what it was.
function addDoor(d, x, y, state, WH, secret = false) {
  const g = new THREE.Group();
  const vert = d === "V";
  g.position.set(vert ? x : x + .5, 0, vert ? y + .5 : y);
  if (vert) g.rotation.y = Math.PI / 2;     // local x runs along the edge
  dungeon.add(g);
  cutaway.push({ group: g, x: g.position.x, z: g.position.z, full: 1, low: WALL_LOW / WH, h: 1 });
  const ph = Math.min(WH, 0.85) - 0.02;
  if (opt.walls !== "low") {
    if (pieces.door_frame) g.add(piece("door_frame", 1.08, WH, WALL_T + 0.06));
    else box(M.darkWood, 1, 0.12, WALL_T + 0.04, 0, WH - 0.12, 0, g);
  }
  const panel = new THREE.Group();
  panel.position.set(-0.4, 0, 0);           // the hinge
  g.add(panel);
  const kind = secret ? "secret_door" : "door";
  if (pieces[kind]) {
    const m = piece(kind, 0.78, ph, secret ? 0.14 : 0.08);
    m.position.x += 0.39;
    panel.add(m);
  } else doorPanel(panel, ph, secret);
  if (state === "open") {
    // Swing into the room side if there is one, else to the south / east.
    const a = vert ? [x - 1, y] : [x, y - 1];
    const into = reg(...a) && !reg(x, y) ? -1 : 1;
    panel.rotation.y = -into * Math.PI / 2 * 0.92;
  }
  if (!state) g.traverse(o => { if (o.material) { o.material = o.material.clone(); o.material.transparent = true; o.material.opacity = .35; } });
}
// A wall torch (the torch model) with its back on a wall face at (x, z), turned by rot (0 faces south). It hides
// while the cutaway has lowered the wall in front of the camera, and with low walls, so it never floats.
function sconce(x, z, rot) {
  if (!pieces.torch || opt.walls === "low") return;
  const g = new THREE.Group();
  g.position.set(x, SCONCE_Y, z);
  g.rotation.y = rot;
  // The torch model was made side-on: its wall plate is at its -x end, the arm along +x. SCONCE_TURN puts the
  // arm out into the room (playtest, 2 Dec 2026: unturned it ran along the wall; a full quarter turn left it
  // angled). Then it moves out until its rearmost point just touches the wall.
  const m = piece("torch", .36, .36, .36, true), turn = new THREE.Group();
  turn.rotation.y = SCONCE_TURN;
  turn.add(m);
  const hx = pieces.torch.size.x * m.scale.x / 2, hz = pieces.torch.size.z * m.scale.z / 2;
  turn.position.z = hx * Math.abs(Math.sin(SCONCE_TURN)) + hz * Math.abs(Math.cos(SCONCE_TURN));
  g.add(turn);
  dungeon.add(g);
  cutaway.push({ hide: g, x, z, full: 1, low: 0, h: 1 });
}

// ---------- Room dressing ----------
// Rooms the heroes have seen that have no furniture look bare, so each gets a piece or two of DECOR_MODELS: one
// or two hangings on its walls (two in a room of 12 squares or more), never on a door, a torch's wall or right
// beside a door, at least two squares apart; and in about half of them a heap of skulls tucked into a free
// corner (not on the stairway; a room with the stairway is dressed too, the stairs are not furniture). The choice is seeded from the room's letter, so a room looks the same every time it is drawn (and on
// every computer). Dressing is only for show: it is not in game/state and takes up no square; the corner heap
// sits in the corner's back quarter, behind where a figure's base stands.
function hashStr(s) { let h = 2166136261; for (const c of s) h = Math.imul(h ^ c.charCodeAt(0), 16777619); return h >>> 0; }
function dressRooms({ under, walls, solid, roomKnown, lit, isStairs, doors }) {
  const ids = Object.keys(DECOR_MODELS).filter(k => decorModels[k]).sort();
  const hang = ids.filter(k => DECOR_MODELS[k].wall), heaps = ids.filter(k => !DECOR_MODELS[k].wall);
  if (!ids.length) return;
  for (const [room, rects] of Object.entries(ROOMS)) {
    if (!roomKnown(rects)) continue;
    const [x1, y1, x2, y2] = rects[0];
    const cells = [];
    for (const [a, b, c, d] of rects) for (let y = b; y <= d; y++) for (let x = a; x <= c; x++) cells.push([x, y]);
    if (cells.some(([x, y]) => under.has(K(x, y)))) continue;
    const r = rng(hashStr("decor:" + room));
    // Wall spots: the room's solid wall edges, not a torch's and not next to a door along the same wall.
    const nearDoor = ([d, ex, ey]) => (d === "H" ? [[ex - 1, ey], [ex + 1, ey]] : [[ex, ey - 1], [ex, ey + 1]])
      .some(([a, b]) => `${d}:${a}:${b}` in doors);
    const spotsFree = [];
    for (const [x, y] of cells) for (const w of walls(x, y)) {
      if (reg(w[6], w[7]) === room || !solid(w) || lit.has(w.slice(0, 3).join(":")) || nearDoor(w)) continue;
      spotsFree.push(w);
    }
    if (hang.length && opt.walls !== "low") {
      const want = cells.length >= 12 ? 2 : 1, used = [], kinds = [...hang];
      for (let n = 0; n < want && spotsFree.length && kinds.length; n++) {
        const pick = spotsFree.filter(w => used.every(u => Math.hypot(u[3] - w[3], u[4] - w[4]) >= 2));
        if (!pick.length) break;
        const w = pick[Math.floor(r() * pick.length)];
        const kind = kinds.splice(Math.floor(r() * kinds.length), 1)[0];
        used.push(w);
        hangDecor(kind, w[3], w[4], w[5]);
      }
    }
    const corners = [[x1, y1, -1, -1], [x2, y1, 1, -1], [x1, y2, -1, 1], [x2, y2, 1, 1]]
      .filter(([x, y]) => reg(x, y) === room && !isStairs(x, y));
    if (heaps.length && corners.length && r() < .5) {
      const [cx, cy, sx, sy] = corners[Math.floor(r() * corners.length)];
      heapDecor(heaps[Math.floor(r() * heaps.length)], cx + .5 + sx * .26, cy + .5 + sy * .26, r() * Math.PI * 2);
    }
  }
}
// A copy of decor model t, `height` tall at its own proportions, centred on the origin at floor level. Returns it
// with its depth (front to back, after turning a model made side-on so its thin side is the depth).
function decorCopy(t) {
  const { root, size, center } = decorModels[t];
  const k = DECOR_MODELS[t].height / size.y;
  const m = root.clone();
  m.scale.setScalar(k);
  m.position.set(-center.x * k, -(center.y - size.y / 2) * k, -center.z * k);
  const g = new THREE.Group();
  g.add(m);
  const sideOn = size.x < size.z * .7;      // thinner across than deep: made side-on
  if (sideOn) g.rotation.y = Math.PI / 2;
  return { g, depth: (sideOn ? size.x : size.z) * k };
}
// A hanging (banner, chains, shield) with its back on the wall face at (x, z), turned by rot (0 faces south), its
// top just under the wall's top. Like the wall torches it hides while the cutaway has lowered its wall.
function hangDecor(t, x, z, rot) {
  const { g: m, depth } = decorCopy(t);
  const g = new THREE.Group();
  g.position.set(x, Math.max(.05, WALL_FULL - .08 - DECOR_MODELS[t].height), z);
  g.rotation.y = rot;
  m.position.z = depth / 2 + .005;
  g.add(m);
  g.userData.decor = t;
  dungeon.add(g);
  cutaway.push({ hide: g, x, z, full: 1, low: 0, h: 1 });
}
// A heap (skulls and candles) standing at (x, z), turned by rot.
function heapDecor(t, x, z, rot) {
  const { g } = decorCopy(t);
  g.position.set(x, 0, z);
  g.rotation.y += rot;
  g.userData.decor = t;
  dungeon.add(g);
}

// The plank door drawn here, until the door model loads; a plain stone slab for a secret door.
function doorPanel(panel, ph, secret = false) {
  if (secret) { box(M.stone, 0.78, ph, 0.12, 0.39, 0, 0, panel); return; }
  box(M.wood, 0.78, ph, 0.07, 0.39, 0, 0, panel);
  box(M.iron, 0.78, 0.05, 0.08, 0.39, ph * 0.2, 0, panel);
  box(M.iron, 0.78, 0.05, 0.08, 0.39, ph * 0.75, 0, panel);
  const ring = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.012, 6, 12), M.gold);
  ring.position.set(0.66, ph * 0.5, 0.05);
  panel.add(ring);
}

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
  spots.push({ x: p.x, y: p.y, z: p.z, color: "#ff7a2a", base: 3, dist: 4, phase: 9, t0: warmAt(p.x, p.z) });
}

// Where the torches burn ({x, y, z, color, base, dist, phase}), gathered by buildDungeon. Full graphics give every
// spot a light; light graphics only the LIGHT_NEAR nearest the camera's target, handed out again as the camera
// moves (draw). Either way the pool keeps the number of lights fixed, so nothing is recompiled on the way.
let spots = [], assignedAt = null;
const LIGHT_NEAR = 10;
function assignLights() {
  for (const t of torches) t.light.intensity = 0;
  lightsUsed = 0; torches = [];
  let list = spots;
  if (opt.gfx === "light") {
    const t = controls.target, d = sp => (sp.x - t.x) ** 2 + (sp.z - t.z) ** 2;
    list = [...spots].sort((a, b) => d(a) - d(b)).slice(0, LIGHT_NEAR);
    assignedAt = t.clone();
  }
  for (const sp of list) {
    const l = poolLight(sp.color, sp.base, sp.dist);
    if (!l) break;
    l.position.set(sp.x, sp.y, sp.z);
    torches.push({ light: l, base: sp.base, phase: sp.phase, t0: sp.t0 || 0 });
  }
}

// Full or light graphics (see opt.gfx). The pool is emptied so it regrows to what this mode needs (one recompile).
function pixelRatio() { return opt.gfx === "light" ? 1 : Math.min(window.devicePixelRatio, 2); }
function setGraphics(mode) {
  opt.gfx = mode === "light" ? "light" : "full";
  for (const l of lightPool) scene.remove(l);
  lightPool.length = 0; lightsUsed = 0; torches = [];
  const size = opt.gfx === "light" ? 1024 : 4096;
  sun.shadow.mapSize.set(size, size);
  if (sun.shadow.map) { sun.shadow.map.dispose(); sun.shadow.map = null; }
  fill.intensity = opt.gfx === "light" ? 1.35 : 0.9;       // the far rooms have no torch of their own then
  // Light graphics: the detailed models (about 75,000 triangles each) cast no shadows, which halves the work
  // of drawing them; the walls still do. Copies take this from their source model at the next build.
  for (const src of [...Object.values(models), ...Object.values(furnModels).map(f => f.root), ...Object.values(pieces).map(f => f.root)])
    src.traverse(o => { if (o.isMesh) o.castShadow = opt.gfx !== "light"; });
  resize();
  build();
}

// Point lights come from a pool that only grows. three.js rebuilds every material's shader when the number of
// lights in the scene changes, which froze the picture for a moment on every reveal (a walking hero seemed to
// jump: playtest, 2 Dec 2026). Unused lights stay in the scene at intensity 0, so a reveal changes no count;
// the pool grows LIGHT_CHUNK at a time, a handful of times a quest at most. Over LIGHT_MAX, a torch is left out.
const LIGHT_CHUNK = 12, LIGHT_MAX = 72;
const lightPool = [];
let lightsUsed = 0;
function poolLight(color, intensity, distance) {
  if (lightsUsed >= lightPool.length) {
    if (lightPool.length >= LIGHT_MAX) return null;
    for (let i = 0; i < LIGHT_CHUNK; i++) {
      const l = new THREE.PointLight("#ffa24a", 0, 6, 1.6);
      scene.add(l);
      lightPool.push(l);
    }
  }
  const l = lightPool[lightsUsed++];
  l.color.set(color); l.intensity = intensity; l.distance = distance; l.decay = 1.6;
  return l;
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

function rubble(x, y, size, seed) {
  const r = rng(seed);
  const g = new THREE.Group();
  g.position.set(x + .5, 0, y + .5);
  dungeon.add(g);
  if (pieces.falling_block) {
    g.rotation.y = Math.floor(r() * 4) * Math.PI / 2;
    g.add(piece("falling_block", .96, size, .96, true));
    return;
  }
  for (let i = 0; i < 9; i++) {
    const s = (.12 + r() * .2) * size / .55;
    const m = new THREE.Mesh(new THREE.DodecahedronGeometry(s, 0), r() < .5 ? M.stone : M.darkStone);
    m.position.set((r() - .5) * .6, s * .7 + (i > 5 ? .2 : 0), (r() - .5) * .6);
    m.rotation.set(r() * 3, r() * 3, r() * 3);
    m.castShadow = true; m.receiveShadow = true;
    g.add(m);
  }
}

function addTrap(t) {
  if (t.kind === "pit" && t.sprung) {           // a hole: the floor tile is missing, with rock walls inside
    const g = new THREE.Group();
    g.position.set(t.x + .5, 0, t.y + .5);
    dungeon.add(g);
    if (pieces.pit) {
      const m = piece("pit", 1, PIT_DEPTH, 1);
      m.position.y += -PIT_DEPTH + .02;
      g.add(m);
      return;
    }
    box(M.pit, 1, .02, 1, 0, -.62, 0, g, false);
    for (const [sx, sz, x, z] of [[1, .06, 0, -.47], [1, .06, 0, .47], [.06, 1, -.47, 0], [.06, 1, .47, 0]]) box(M.pitWall, sx, .6, sz, x, -.6, z, g, false);
    return;
  }
  if (t.kind === "block" && t.sprung) { rubble(t.x, t.y, .7, 90 + t.x * 3 + t.y); return; }
  // A known, unsprung trap (or a trapped chest): a glowing outline on the floor.
  const ring = new THREE.Mesh(new THREE.RingGeometry(.3, .38, 4, 1), M.trap);
  ring.rotation.set(-Math.PI / 2, 0, Math.PI / 4);
  ring.position.set(t.x + .5, .012, t.y + .5);
  dungeon.add(ring);
}

// ---------- Figures ----------
const loader = new THREE.TextureLoader();
const texCache = {};
function pictureTex(url) {
  if (!texCache[url]) {
    const t = loader.load(url, () => {});
    t.colorSpace = THREE.SRGBColorSpace;
    t.anisotropy = renderer.capabilities.getMaxAnisotropy();
    texCache[url] = t;
  }
  return texCache[url];
}
// A lettered stand-in picture: a round (or square, for allies) token on a post, drawn on a canvas.
function tokenTex(text, color, square, stroke) {
  const key = [text, color, square, stroke].join("|");
  if (!texCache[key]) texCache[key] = canvasTex(128, 192, (g, w, h) => {
    g.fillStyle = "#2a221d"; g.fillRect(w / 2 - 6, 90, 12, 100);
    g.fillStyle = color; g.strokeStyle = stroke || "#f2ebdb"; g.lineWidth = 7;
    g.beginPath();
    if (square) g.roundRect(14, 4, 100, 100, 16); else g.arc(64, 56, 52, 0, Math.PI * 2);
    g.fill(); g.stroke();
    g.fillStyle = "#fff"; g.font = "800 60px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
    g.fillText(text, 64, 58);
  });
  return texCache[key];
}
function labelSprite(name, pips) {
  const c = document.createElement("canvas");
  c.width = 256; c.height = 64;
  const g = c.getContext("2d");
  g.font = "700 26px system-ui, sans-serif"; g.textAlign = "center";
  if (name) { g.lineWidth = 6; g.strokeStyle = "#14100e"; g.strokeText(name, 128, 28); g.fillStyle = "#f2ebdb"; g.fillText(name, 128, 28); }
  if (pips) for (let i = 0; i < pips[1]; i++) {
    g.fillStyle = i < pips[0] ? "#6fae6a" : "#4b3f3f";
    g.fillRect(128 - pips[1] * 9 + i * 18, 40, 14, 10);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthWrite: false }));
  s.scale.set(1.2, .3, 1);
  return s;
}

// A standee: a picture on an upright plane whose bottom edge stands on the floor, plus a dark base disc. The
// plane turns about y to face the camera every frame (in animate). Shadows follow the picture's outline.
function standee(x, z, tex, height, aspect, extra) {
  const g = new THREE.Group();
  g.position.set(x, 0, z);
  figures.add(g);
  const mat = new THREE.MeshStandardMaterial({ map: tex, alphaTest: .5, side: THREE.DoubleSide, roughness: .85,
    emissive: "#ffffff", emissiveMap: tex, emissiveIntensity: .28 });
  const geo = new THREE.PlaneGeometry(1, 1);
  geo.translate(0, .5, 0);
  const plane = new THREE.Mesh(geo, mat);
  plane.scale.set(height * aspect, height, 1);
  plane.rotation.order = "YXZ";             // turn to the camera first, then lean back (updateStandees)
  plane.castShadow = true;
  plane.customDepthMaterial = new THREE.MeshDepthMaterial({ depthPacking: THREE.RGBADepthPacking, map: tex, alphaTest: .5 });
  g.add(plane);
  const base = cyl(M.base, .3, .03, 0, 0, 0, g, 24);
  base.castShadow = false;
  standees.push(Object.assign({ group: g, plane, mat, height }, extra));
  return g;
}

// Which model a monster uses: its own if its name has one (Ulag, the Witch Lord), else its type's.
function figureKey(m) {
  const named = m.name && m.name.toLowerCase().replace(/[^a-z]+/g, "_");
  return named && models[named] ? named : m.t;
}

function addFigures() {
  const held = ctx.held || {};
  // A killed monster stays standing until its burst plays (held.ghosts, from fx.js).
  const ghosts = Object.values(held.ghosts || {}).filter(g => !(S.monsters || {})[g.id])
    .map(g => ({ id: g.id, t: g.t, name: g.name, x: g.x, y: g.y, body: 0, maxBody: 1, ghost: true }));
  const mons = [...Object.values(S.monsters || {}), ...ghosts];
  for (const m0 of mons) {
    // A monster whose move has not played yet stays on its old square (held.moves, from fx.js).
    const hold = (held.moves || {})[m0.id];
    const m = hold ? { ...m0, x: hold[0], y: hold[1] } : m0;
    const mm = MON[m.t] || { abbr: "?" };
    const key = figureKey(m);
    if (opt.fig === "model" && models[key]) {
      // A monster has no facing in game/state: it turns to the nearest living hero.
      const g = modelFigure(key, m.x + .5, m.y + .5, null);
      g.getObjectByName("model").rotation.y = towardNearestHero(m.x, m.y);
      track("m:" + m.id, g);
      if (m.ghost) continue;
      if (m.name || m.maxBody > 1) {
        const l = labelSprite(m.name, m.maxBody > 1 ? [m.body, m.maxBody] : null);
        l.position.y = FIGURE_MODELS[key].height + .2; g.add(l);
      }
      monsterProxy(g, m, FIGURE_MODELS[key].height);
      continue;
    }
    const g = standee(m.x + .5, m.y + .5, tokenTex(mm.abbr || "?", m.statue ? "#6b6f74" : m.name ? "#1f4d2c" : "#2f6a3c", false, m.statue ? "#c9ced3" : "#0f2416"), .75, 128 / 192);
    track("m:" + m.id, g);
    if (m.ghost) continue;
    if (m.name || m.maxBody > 1) { const l = labelSprite(m.name, m.maxBody > 1 ? [m.body, m.maxBody] : null); l.position.y = 1.0; g.add(l); }
    monsterProxy(g, m, .9);
  }
  for (const a of Object.values(S.allies || {})) {
    if (a.alive === false) { fallenToken(a.x, a.y, a.color || "#8a6d1f"); continue; }
    if (opt.fig === "model" && models[a.id]) {
      const g = modelFigure(a.id, a.x + .5, a.y + .5, null);
      g.getObjectByName("model").rotation.y = towardNearestMonster(a.x, a.y, mons) ?? 0;
      track("a:" + a.id, g);
      const l = labelSprite(a.name, [a.body, a.maxBody]); l.position.y = FIGURE_MODELS[a.id].height + .2; g.add(l);
      pickProxy(g, FIGURE_MODELS[a.id].height, { kind: "figure", label: `${a.name}: Body ${a.body}/${a.maxBody}` });
      continue;
    }
    const g = standee(a.x + .5, a.y + .5, tokenTex(a.init || (a.name || "A")[0], a.color || "#8a6d1f", true), .75, 128 / 192);
    track("a:" + a.id, g);
    const l = labelSprite(a.name, [a.body, a.maxBody]); l.position.y = 1.0; g.add(l);
    pickProxy(g, .9, { kind: "figure", label: `${a.name}: Body ${a.body}/${a.maxBody}` });
  }
  const placed = {};
  for (const id of S.order || []) {
    const h = S.heroes[id], hm = HERO[id] || { color: "#888", init: "?" };
    if (!h || h.escaped) continue;          // left by the stairs (an escape quest): off the board
    if (!h.alive && toppling(id) && opt.fig === "model" && models[id]) {
      // Just fell: the model topples over (fall anim), then the remains take its place.
      track("h:" + id, modelFigure(id, h.x + .5, h.y + .5, null, QUARTER[facing[id] || 0]));
      continue;
    }
    if (!h.alive) { fallenToken(h.x, h.y, hm.color); continue; }
    const n = placed[K(h.x, h.y)] = (placed[K(h.x, h.y)] || 0) + 1;
    const off = [[0, 0], [.22, -.22], [-.22, .22], [.22, .22]][n - 1] || [0, 0];
    const x = h.x + .5 + off[0], z = h.y + .5 + off[1];
    let g;
    if (opt.fig === "model" && models[id]) {
      g = modelFigure(id, x, z, id, manual[id] ? null : towardNearestMonster(h.x, h.y, mons));
      g.add(facingArrow());
    } else if (FIGURE_VIEWS[id]) {
      const views = Object.fromEntries(FIGURE_VIEWS[id].map(v => [v, pictureTex(`figures/${id}-${v}.png`)]));
      g = standee(x, z, views.front, FIG_H, .78, { id, views });
      g.add(facingArrow());
    } else {
      g = standee(x, z, tokenTex(hm.init, hm.color), .8, 128 / 192);
    }
    if ((h.effects || []).some(e => e.kind === "stone")) petrify(g);   // Quest 7: a stone statue for a while
    if (S.active === id) {
      const ring = new THREE.Mesh(ringFor(id), M.ring);
      ring.position.y = .015;
      ring.userData.shared = true;
      g.add(ring);
    }
    pickProxy(g, (FIGURE_MODELS[id] || { height: 1 }).height, { kind: "figure", label: `${hm.label || id}: Body ${h.body}` });
    track("h:" + id, g);
  }
}
// A hero turned to stone (Quest 7's purple flask): every surface of the figure in grey, its painted detail kept
// as shades of grey. Each material is cloned (models share theirs) with a grey step after the texture is read.
function petrify(g) {
  g.traverse(o => {
    if (!o.isMesh || !o.material || o.name === "facing") return;
    const m = o.material.clone();
    m.onBeforeCompile = sh => {
      sh.fragmentShader = sh.fragmentShader.replace("#include <map_fragment>",
        "#include <map_fragment>\n  diffuseColor.rgb = vec3(dot(diffuseColor.rgb, vec3(.299, .587, .114))) * vec3(.95, .94, .9);");
    };
    m.customProgramCacheKey = () => "stone";
    o.material = m;
  });
}
// An arrow on the floor shows which way a figure faces (4-view pictures and models depend on it).
function facingArrow() {
  const arrow = new THREE.Mesh(new THREE.ConeGeometry(.09, .22, 3), M.ring);
  arrow.name = "facing";
  return arrow;
}
function placeArrow(group, f) { return placeArrowAt(group, QUARTER[f]); }
// The arrow for a facing given as a rotation about y (0 is south, as a model is made).
function placeArrowAt(group, a) {
  const arrow = group.getObjectByName("facing");
  arrow.position.set(Math.sin(a) * .45, .03, Math.cos(a) * .45);
  arrow.rotation.set(Math.PI / 2, 0, Math.PI - a);
  return arrow;
}
const QUARTER = [Math.PI, Math.PI / 2, 0, -Math.PI / 2];   // facing north, east, south, west as a rotation

// A model figure at world (x, z). With an id it is a hero: updateModels turns it to facing[id] every frame.
// aim: the rotation to face a monster (towardNearestMonster), or null to use facing[id].
function modelFigure(type, x, z, id, aim = null) {
  const g = new THREE.Group();
  g.position.set(x, 0, z);
  const m = models[type].clone();
  m.name = "model";
  g.add(m);
  figures.add(g);
  if (id) modelFigs.push({ group: g, id, aim });
  return g;
}
// A hero model turns to face the nearest monster in its own room (or corridor square's neighbours), else
// the nearest within three squares; null if there is none, and the hero keeps its facing. R turns a hero by
// hand and stops this for that hero (manual) until the page is reloaded.
const manual = {};
function towardNearestMonster(x, y, mons) {
  const room = reg(x, y);
  let best = null, bd = Infinity;
  for (const m of mons) {
    const d = (m.x - x) ** 2 + (m.y - y) ** 2;
    const ok = (room && reg(m.x, m.y) === room) || d <= 9;
    if (ok && d < bd) { bd = d; best = m; }
  }
  return best ? Math.atan2(best.x - x, best.y - y) : null;
}
// The model rotation (about y) that turns a figure on square (x, y) to the nearest living hero; south if none.
function towardNearestHero(x, y) {
  let best = null, bd = Infinity;
  for (const h of Object.values(S.heroes || {})) {
    if (!h.alive) continue;
    const d = (h.x - x) ** 2 + (h.y - y) ** 2;
    if (d < bd) { bd = d; best = h; }
  }
  return best ? Math.atan2(best.x - x, best.y - y) : 0;   // a model faces +z (south) as made
}

// The 3D models, loaded once: each is scaled to its height in FIGURE_MODELS, with its lowest point on the
// floor and its base centered on the square. The base is found from the vertices in the bottom few percent
// of the model, not from the whole bounding box, so a sword or a cloak sticking out does not pull the figure
// off center.
// Clones share the geometry and textures (userData.shared keeps clear() from disposing them).
const models = {};
const furnModels = {};
const pieces = {};                        // name -> {root, size, center}: board pieces (BOARD_PIECES)
const decorModels = {};                   // id -> {root, size, center}: room dressing (DECOR_MODELS)                    // type -> {root, size, center}: furniture models, before fitting
let modelFigs = [];                       // {group, id}: model figures to turn to their facing every frame
function loadModels() {
  const loader = new GLTFLoader();
  for (const [id, { height }] of Object.entries(FIGURE_MODELS)) {
    const url = "models/" + id + ".glb";
    loader.load(url, gltf => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root, true);
      const foot = baseBox(root, box.min.y + (box.max.y - box.min.y) * BASE_SLICE);
      const baseW = Math.max(foot.max.x - foot.min.x, foot.max.z - foot.min.z);
      const k = Math.min(height / (box.max.y - box.min.y), 2 * BASE_MAX_R / baseW);
      const wrap = new THREE.Group();
      root.scale.setScalar(k);
      root.position.set(-(foot.min.x + foot.max.x) / 2 * k, -box.min.y * k, -(foot.min.z + foot.max.z) / 2 * k);
      root.traverse(o => { if (o.isMesh) { o.castShadow = opt.gfx !== "light"; o.receiveShadow = true; o.userData.shared = true; } });
      wrap.add(root);
      wrap.userData.baseR = baseW * k / 2;
      models[id] = wrap;
      build();
      modelReady(id, true);
    }, undefined, err => { modelReady(id, false); report("Could not load " + url + ": " + (err.message || err)); });
  }
  for (const t of Object.keys(FURNITURE_MODELS)) {
    const url = "models/furniture/" + t + ".glb";
    loader.load(url, gltf => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root, true);
      root.traverse(o => { if (o.isMesh) { o.castShadow = opt.gfx !== "light"; o.receiveShadow = true; o.userData.shared = true; } });
      furnModels[t] = { root, size: box.getSize(new THREE.Vector3()), center: box.getCenter(new THREE.Vector3()) };
      build();
    }, undefined, err => { report("Could not load " + url + ": " + (err.message || err)); });
  }
  for (const t of BOARD_PIECES) {
    const url = "models/board/" + t + ".glb";
    loader.load(url, gltf => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root, true);
      root.traverse(o => { if (o.isMesh) { o.castShadow = opt.gfx !== "light"; o.receiveShadow = true; o.userData.shared = true; } });
      pieces[t] = { root, size: box.getSize(new THREE.Vector3()), center: box.getCenter(new THREE.Vector3()) };
      build();
    }, undefined, err => { report("Could not load " + url + ": " + (err.message || err)); });
  }
  for (const t of Object.keys(DECOR_MODELS)) {
    const url = "models/decor/" + t + ".glb";
    loader.load(url, gltf => {
      const root = gltf.scene;
      root.updateMatrixWorld(true);
      const box = new THREE.Box3().setFromObject(root, true);
      root.traverse(o => { if (o.isMesh) { o.castShadow = opt.gfx !== "light"; o.receiveShadow = true; o.userData.shared = true; } });
      decorModels[t] = { root, size: box.getSize(new THREE.Vector3()), center: box.getCenter(new THREE.Vector3()) };
      build();
    }, undefined, err => { report("Could not load " + url + ": " + (err.message || err)); });
  }
}

// A copy of a board piece sized to sx by sy by sz (x, height, z), centred on the origin with its bottom at y 0.
// keep: keep the model's proportions, as large as fits in that box.
function piece(t, sx, sy, sz, keep = false) {
  const { root, size, center } = pieces[t];
  let kx = sx / size.x, ky = sy / size.y, kz = sz / size.z;
  if (keep) kx = ky = kz = Math.min(kx, ky, kz);
  const m = root.clone();
  m.scale.set(kx, ky, kz);
  m.position.set(-center.x * kx, -(center.y - size.y / 2) * ky, -center.z * kz);
  return m;
}

// The box around every vertex below height yCut: the model's base.
function baseBox(root, yCut) {
  const foot = new THREE.Box3(), v = new THREE.Vector3();
  root.traverse(o => {
    if (!o.isMesh) return;
    const pos = o.geometry.attributes.position;
    for (let i = 0; i < pos.count; i++) {
      v.fromBufferAttribute(pos, i).applyMatrix4(o.matrixWorld);
      if (v.y < yCut) foot.expandByPoint(v);
    }
  });
  return foot;
}

function fallenToken(x, y, color) {
  if (pieces.remains) {
    const g = new THREE.Group();
    g.position.set(x + .5, 0, y + .5);
    g.rotation.y = rng(x * 31 + y)() * Math.PI * 2;
    g.add(piece("remains", .85, .3, .85, true));
    figures.add(g);
    return;
  }
  const m = new THREE.Mesh(new THREE.CylinderGeometry(.3, .3, .06, 24), new THREE.MeshStandardMaterial({ color, roughness: .7, transparent: true, opacity: .75 }));
  m.position.set(x + .5, .03, y + .5);
  m.rotation.z = .12;
  figures.add(m);
  const s = labelSprite("☠", null);
  s.position.set(x + .5, .35, y + .5);
  s.scale.set(.9, .22, 1);
  figures.add(s);
}

// Each frame: turn every standee to face the camera (about y only, so it stays upright) and, for 4-view
// figures, pick the picture from the camera's angle to the figure's facing.
// Standees also lean back by a third of the camera's elevation, so they do not go paper thin when seen from
// high up; their feet stay on the floor.
const camXZ = new THREE.Vector2();
// A model faces +z (south) as made; turn it to the monster it faces, else to its facing: north, east, south, west.
function updateModels() {
  for (const m of modelFigs) {
    const a = m.aim ?? QUARTER[facing[m.id] || 0];
    m.group.getObjectByName("model").rotation.y = a;
    placeArrowAt(m.group, a);
  }
}
function updateStandees() {
  for (const s of standees) {
    const p = s.group.position;
    camXZ.set(camera.position.x - p.x, camera.position.z - p.z);
    s.plane.rotation.y = Math.atan2(camXZ.x, camXZ.y);
    s.plane.rotation.x = -Math.atan2(camera.position.y, camXZ.length()) / 3;
    if (!s.views) continue;
    const f = facing[s.id] || 0;
    const fwd = [[0, -1], [1, 0], [0, 1], [-1, 0]][f];          // facing as a world (x, z) direction
    placeArrow(s.group, f).visible = opt.fig === "views4";
    let view = "front";
    if (opt.fig === "views4") {
      // The figure's left is up x forward = (fz, -fx) in (x, z). Front within 45 degrees of facing, back
      // within 45 degrees of behind, otherwise the side the camera is on.
      const len = camXZ.length() || 1, cx = camXZ.x / len, cz = camXZ.y / len;
      const ahead = cx * fwd[0] + cz * fwd[1], left = cx * fwd[1] - cz * fwd[0];
      view = ahead > Math.SQRT1_2 ? "front" : ahead < -Math.SQRT1_2 ? "back" : left > 0 ? "left" : "right";
    }
    const tex = s.views[view];
    if (s.mat.map !== tex) {
      s.mat.map = s.mat.emissiveMap = tex;
      s.plane.customDepthMaterial.map = tex;
      s.mat.needsUpdate = s.plane.customDepthMaterial.needsUpdate = true;
    }
    const img = tex.image;
    if (img && img.width) s.plane.scale.x = s.height * img.width / img.height;
    s.view = view;
  }
}

// Cutaway: pieces more than a quarter square in front of the camera's target (toward the camera) ease down to low
// walls, the rest ease back up. Seen from any side, the near walls are low and the far ones full height.
// Returns whether anything is still moving.
const cq = new THREE.Quaternion(), cs = new THREE.Vector3(), cp = new THREE.Vector3(), cm = new THREE.Matrix4();
function updateCutaway() {
  const t = controls.target;
  let dx = camera.position.x - t.x, dz = camera.position.z - t.z;
  const len = Math.hypot(dx, dz) || 1;
  dx /= len; dz /= len;
  const dirty = new Set();
  let moved = false;
  for (const c of cutaway) {
    const front = opt.walls === "cut" && (c.x - t.x) * dx + (c.z - t.z) * dz > 0.25;
    const want = front ? c.low : c.full;
    if (Math.abs(c.h - want) < 1e-3) continue;
    c.h += (want - c.h) * 0.2;
    if (Math.abs(c.h - want) < 2e-3) c.h = want;
    moved = true;
    if (c.hide) { c.hide.visible = c.h > .9; continue; }
    if (c.group) { c.group.scale.y = c.h; continue; }
    c.im.setMatrixAt(c.i, cm.compose(cp.set(c.x, c.h / 2, c.z), cq, cs.set(c.sx, c.h, c.sz)));
    dirty.add(c.im);
  }
  for (const im of dirty) im.instanceMatrix.needsUpdate = true;
  return moved;
}

// ---------- Camera helpers ----------
let orbitAnim = null;
function orbit(by) {                       // orbit by `by` radians around the target, eased
  const off = camera.position.clone().sub(controls.target);
  orbitAnim = { from: Math.atan2(off.x, off.z), to: Math.atan2(off.x, off.z) + by, t0: performance.now() };
}
function focusActive() {
  const h = S && S.active && S.heroes[S.active];
  if (!h) return;
  const to = new THREE.Vector3(h.x + .5, 0, h.y + .5);
  const shift = to.clone().sub(controls.target);
  controls.target.add(shift);
  camera.position.add(shift);
  const off = camera.position.clone().sub(controls.target);
  if (off.length() > 9) camera.position.copy(controls.target).add(off.setLength(9));
}
// Follow (issue #59, opt.follow, the Settings panel's "Camera follows the hero"): when a hero's turn starts the
// camera glides over to them, and while they walk it glides along whenever they get more than FOLLOW_SLACK
// squares from the spot it looks at, so a short step does not swing the view. Only the spot looked at moves:
// the angle and zoom the player chose stay. Never while the player is dragging the camera, never on Zargon's
// turn. prefers-reduced-motion jumps instead of gliding.
const FOLLOW_SLACK = 3.5;
let panAnim = null, dragging = false, followed = { active: null, round: null };
function panTo(x, z, ms = 650) {
  const to = new THREE.Vector3(Math.max(0, Math.min(W, x)), controls.target.y, Math.max(0, Math.min(H, z)));
  if (reducedMotion()) { const d = to.clone().sub(controls.target); controls.target.add(d); camera.position.add(d); saveCamera(); wake(); return; }
  panAnim = { from: controls.target.clone(), to, t0: performance.now(), dur: pace(ms) };
  wake(ms + 100);
}
function follow() {
  if (!opt.follow || !S || S.phase !== "heroes" || dragging || !framed) return;
  const h = S.active && S.heroes && S.heroes[S.active];
  if (!h || !h.alive) return;
  const newTurn = followed.active !== S.active || followed.round !== S.round;
  followed = { active: S.active, round: S.round };
  const goal = panAnim ? panAnim.to : controls.target;
  if (newTurn || Math.hypot(h.x + .5 - goal.x, h.y + .5 - goal.z) > FOLLOW_SLACK) panTo(h.x + .5, h.y + .5);
}
// Each frame: carry the camera along a glide (target and camera move together, so the view keeps its angle).
function stepPan(now) {
  if (!panAnim) return;
  const k = Math.min(1, (now - panAnim.t0) / panAnim.dur), e = k * k * (3 - 2 * k);
  const want = panAnim.from.clone().lerp(panAnim.to, e), d = want.sub(controls.target);
  controls.target.add(d); camera.position.add(d);
  if (k >= 1) { panAnim = null; saveCamera(); }
}
// Shake (issue #59): a big blow (2 or more Body, a kill, a hero falling) jolts the camera for a moment. The
// offset is added just for the drawing and taken off again, so the camera itself never drifts.
let shakeAnim = null;
function shake(power = 1) {
  if (reducedMotion()) return;
  shakeAnim = { t0: performance.now(), dur: pace(380), amp: .07 * Math.min(2, power) };
  wake(450);
}
function shakeOffset(now) {
  if (!shakeAnim) return null;
  const k = (now - shakeAnim.t0) / shakeAnim.dur;
  if (k >= 1) { shakeAnim = null; return null; }
  const a = shakeAnim.amp * (1 - k) * (1 - k);
  return new THREE.Vector3(Math.sin(now / 17) * a, Math.sin(now / 23 + 1) * a * .6, Math.cos(now / 19) * a);
}
function setView(azDeg, polarDeg, dist, tx, tz) {    // for screenshots: window.b3d.setView(...)
  if (tx != null) controls.target.set(tx, 0.3, tz);
  const az = azDeg * Math.PI / 180, po = polarDeg * Math.PI / 180;
  camera.position.set(controls.target.x + dist * Math.sin(po) * Math.sin(az), controls.target.y + dist * Math.cos(po), controls.target.z + dist * Math.sin(po) * Math.cos(az));
  controls.update();
}

// Size the drawing buffer to the canvas's box on the page (and the screen's pixel ratio, at most 2).
function resize() {
  const w = canvas.clientWidth, h = canvas.clientHeight;
  if (!w || !h) return;
  renderer.setPixelRatio(pixelRatio());
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  wake();
}
new ResizeObserver(resize).observe(canvas);

// The frame loop. draw() runs every frame while something moves (wake() asks for that for a while) and every
// IDLE_MS otherwise, for the torch flicker (not at all when the torches are off).
const IDLE_MS = 90;
let running = false, activeUntil = 0, lastDraw = 0, rafId = 0;
function wake(ms = 400) { activeUntil = Math.max(activeUntil, performance.now() + ms); }
function frame(now) {
  rafId = 0;
  if (!running) return;
  if (now < activeUntil || orbitAnim || panAnim || shakeAnim || (opt.torches && now - lastDraw >= IDLE_MS)) { draw(now); lastDraw = now; }
  rafId = requestAnimationFrame(frame);
}
let drawn = 0;                            // frames drawn so far (debug.benchmark counts them)
function draw(now) {
  drawn++;
  if (orbitAnim) {
    const k = Math.min(1, (now - orbitAnim.t0) / 450), e = k * k * (3 - 2 * k);
    const a = orbitAnim.from + (orbitAnim.to - orbitAnim.from) * e;
    const off = camera.position.clone().sub(controls.target);
    const r = Math.hypot(off.x, off.z);
    camera.position.set(controls.target.x + r * Math.sin(a), camera.position.y, controls.target.z + r * Math.cos(a));
    if (k >= 1) { orbitAnim = null; saveCamera(); }
  }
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
  updateStandees();
  updateModels();
  if (applyAnims(now)) wake(60);
  if (updateCutaway()) wake(100);
  hover();
  const jolt = shakeOffset(now);
  if (jolt) { camera.position.add(jolt); wake(60); }
  renderer.render(scene, camera);
  if (jolt) camera.position.sub(jolt);
}
controls.addEventListener("change", () => wake());
controls.addEventListener("start", () => { dragging = true; panAnim = null; });   // the player takes the camera
controls.addEventListener("end", () => { dragging = false; saveCamera(); });

// The camera is remembered per browser (localStorage, under the key init was given).
let cameraKey = null;
function saveCamera() {
  if (!cameraKey) return;
  const p = camera.position, t = controls.target;
  try { localStorage.setItem(cameraKey, JSON.stringify({ p: [p.x, p.y, p.z], t: [t.x, t.y, t.z] })); } catch (e) { /* private mode */ }
}
function loadCamera() {
  try {
    const c = JSON.parse(localStorage.getItem(cameraKey) || "null");
    if (!c || c.p.length !== 3 || c.t.length !== 3) return false;
    camera.position.set(...c.p); controls.target.set(...c.t); controls.update();
    return true;
  } catch (e) { return false; }
}

// Turn the hero whose turn it is a quarter turn clockwise (the Barbarian when no hero is active).
function turnActive() {
  const id = S && facing[S.active] !== undefined ? S.active : "barbarian";
  // The first press after facing a monster keeps the quarter turn nearest that way, then turns from there.
  const fig = modelFigs.find(m => m.id === id);
  if (!manual[id] && fig && fig.aim != null) facing[id] = ((Math.round((Math.PI - fig.aim) / (Math.PI / 2)) % 4) + 4) % 4;
  facing[id] = (facing[id] + 1) % 4;
  manual[id] = true;
  build(false);
}

// ---------- Reveals (phase 4) ----------
let prevKnown = null, prevQuest = null, prevAll = false;
let fresh = null;                         // Map "x,y" -> when its veil starts lifting, for this build's new squares
let fogEdgeCount = 0;

// The squares explored now but not at the last build: none on the first build, a new quest, "Show whole map"
// switched, or when the explored set shrank (a restart). The time each starts to clear: a wave from the active
// hero (or the middle of what is new), slower for a big reveal.
function freshCells(isKnown) {
  const now = new Set();
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) if (isKnown(x, y)) now.add(K(x, y));
  const quest = S.board && S.board.quest;
  const grew = prevKnown && prevQuest === quest && prevAll === opt.all && [...prevKnown].every(k => now.has(k));
  const added = grew ? [...now].filter(k => !prevKnown.has(k)) : [];
  prevKnown = now; prevQuest = quest; prevAll = opt.all;
  if (!added.length || reducedMotion()) return null;
  const h = (S.heroes || {})[S.active] || Object.values(S.heroes || {}).find(x => x.alive);
  const pts = added.map(k => k.split(",").map(Number));
  const ox = h ? h.x : pts.reduce((a, p) => a + p[0], 0) / pts.length, oy = h ? h.y : pts.reduce((a, p) => a + p[1], 0) / pts.length;
  const big = added.length > 40, step = pace(big ? 30 : 45), t0 = performance.now();
  const out = new Map();
  for (const [x, y] of pts) out.set(K(x, y), t0 + Math.hypot(x - ox, y - oy) * step);
  out.big = big;
  return out;
}
// When the torch at (x, z) should start warming up: as its square's veil lifts, or 0 (already lit).
function warmAt(x, z) { return (fresh && fresh.get(K(Math.floor(x), Math.floor(z)))) || 0; }

// A black veil over each new square that fades away from its start time (shared box geometry, own material).
function liftVeils(cells) {
  const dur = pace(cells.big ? 700 : 450), start = performance.now();
  let last = start;
  for (const t of cells.values()) last = Math.max(last, t);
  for (const [k, t] of cells) {
    const [x, y] = k.split(",").map(Number);
    const mat = new THREE.MeshBasicMaterial({ color: "#060504", transparent: true, opacity: 1, depthWrite: false });
    const v = new THREE.Mesh(unitBox, mat);
    v.scale.set(1.02, 1.5, 1.02);
    v.position.set(x + .5, .74, y + .5);
    v.renderOrder = 6;
    v.userData.shared = true;             // unitBox is shared: the effect cleanup must not dispose it
    const delay = t - start, total = delay + dur;
    effect(v, total, k => { const ms = k * total; mat.opacity = ms < delay ? 1 : Math.max(0, 1 - (ms - delay) / dur); });
  }
}

// The soft edge of the dark: on an explored square, the half next to unexplored open floor (not rock, no wall or
// door between) shades off into black. Nothing beyond the edge is drawn.
const fogTex = canvasTex(4, 64, (g, w, h) => {
  const gr = g.createLinearGradient(0, h, 0, 0);
  gr.addColorStop(0, "rgba(0,0,0,0)"); gr.addColorStop(1, "rgba(0,0,0,0.9)");
  g.fillStyle = gr; g.fillRect(0, 0, w, h);
});
const fogMat = new THREE.MeshBasicMaterial({ map: fogTex, color: "#000000", transparent: true, depthWrite: false });
const fogGeo = new THREE.PlaneGeometry(1, .5).rotateX(-Math.PI / 2);       // dark along its -z edge
function fogEdges(isKnown, isRock) {
  fogEdgeCount = 0;
  const sides = [[0, -1, "H", 0, 0, 0], [0, 1, "H", 0, 1, Math.PI], [-1, 0, "V", 0, 0, Math.PI / 2], [1, 0, "V", 1, 0, -Math.PI / 2]];
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    if (!isKnown(x, y) || isRock(x, y)) continue;
    for (const [dx, dy, d, ex, ey, rot] of sides) {
      const ux = x + dx, uy = y + dy;
      if (!inB(ux, uy) || isKnown(ux, uy) || isRock(ux, uy) || isWallEdge(d, x + ex, y + ey)) continue;
      const m = new THREE.Mesh(fogGeo, fogMat);
      m.position.set(x + .5 + dx * .25, .014, y + .5 + dy * .25);
      m.rotation.y = rot;
      m.renderOrder = 1;
      m.userData.shared = true;
      dungeon.add(m);
      fogEdgeCount++;
    }
  }
}

// ---------- Animation (phase 5) ----------
let pace = ms => ms;                      // the page's pace (init: core.js T, which follows SLOW)
const reducedMotion = () => { try { return matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) { return false; } };
const anims = new Map();                  // figure key ("h:barbarian", "m:or1", "a:ragnar") -> a moving figure
let figGroups = new Map();                // figure key -> its group in the last build
const lastPos = new Map();                // figure key -> where it was drawn last time (world x, z)
const effects = [];                       // short-lived meshes: {obj, t0, dur, step(k, obj)}
const falls = new Map();                  // hero id -> when they fell (the topple plays for a while)
let prevAlive = null;

// A figure group from this build, with the spot it stands on (anims move it from there and back).
function track(key, g) {
  g.userData.base = g.position.clone();
  const m = g.getObjectByName("model");
  g.userData.rot0 = m ? m.rotation.y : 0;
  figGroups.set(key, g);
}
const toppling = id => falls.has(id) && performance.now() - falls.get(id) < pace(1300);

// A moving figure: through points pts at an even speed (cum: the distance walked at each point).
const STEP_MS = 145;                      // per square, about the board's own step (STEP_PAUSE in js/board/turn.js
                                          // and the trip to the server), so a walking hero keeps up, not behind
function moving(kind, pts, msPerSquare, extra = {}) {
  const cum = [0];
  for (let i = 1; i < pts.length; i++) cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  const total = cum[cum.length - 1] || 1;
  return { kind, pts, cum, total, t0: performance.now(), dur: Math.max(pace(90), pace(msPerSquare) * total), lift: 0, ...extra };
}
// Where it is now, with a hop's lift (k: how far through, u: how far through this leg).
function animPoint(a, now) {
  const k = Math.min(1, Math.max(0, (now - a.t0) / a.dur)), d = k * a.total;
  let i = 0;
  while (i < a.pts.length - 2 && a.cum[i + 1] < d) i++;
  const leg = (a.cum[i + 1] - a.cum[i]) || 1, u = Math.min(1, (d - a.cum[i]) / leg);
  const [x0, z0] = a.pts[i], [x1, z1] = a.pts[i + 1];
  return { x: x0 + (x1 - x0) * u, z: z0 + (z1 - z0) * u, k, dx: x1 - x0, dz: z1 - z0, u };
}

// After a build: every figure that stands somewhere new since the last build glides there (one square) or hops
// (a jump of more than a square, such as a move taken back). A glide still under way carries on from where the
// figure is, through the square it was heading for (no corner cutting); a route from Zargon's turn is kept.
function startGlides() {
  const now = performance.now();
  for (const [key, g] of figGroups) {
    const to = [g.userData.base.x, g.userData.base.z], from = lastPos.get(key);
    lastPos.set(key, to);
    const a = anims.get(key);
    if (a && (a.kind === "route" || a.kind === "fall" || a.kind === "rise") && now - a.t0 < a.dur) continue;
    if (!from || reducedMotion() || Math.hypot(to[0] - from[0], to[1] - from[1]) < .01) continue;
    const at = a && now - a.t0 < a.dur && a.pts ? animPoint(a, now) : null;
    const start = at ? [at.x, at.z] : from;
    if (Math.hypot(to[0] - from[0], to[1] - from[1]) > 1.05) {
      anims.set(key, moving("hop", [start, to], 0, { dur: pace(420), lift: .55 }));
    } else {
      const behind = at && Math.hypot(at.x - from[0], at.z - from[1]) > .01;
      anims.set(key, moving("glide", behind ? [start, from, to] : [from, to], STEP_MS));
    }
  }
  for (const key of [...lastPos.keys()]) if (!figGroups.has(key)) lastPos.delete(key);
}

// Heroes who fell or rose since the last update (compared like js/board/fx.js checkHeroFx).
function checkFalls() {
  const now = {};
  for (const [id, h] of Object.entries((S && S.heroes) || {})) now[id] = !!h.alive;
  if (prevAlive && !reducedMotion()) for (const id of Object.keys(now)) {
    if (prevAlive[id] === true && now[id] === false && !S.heroes[id].escaped) {
      falls.set(id, performance.now());
      anims.set("h:" + id, { kind: "fall", t0: performance.now(), dur: pace(1300) });
      setTimeout(() => build(false), pace(1300) + 50);          // then the remains
    } else if (prevAlive[id] === false && now[id] === true) {
      falls.delete(id);
      anims.set("h:" + id, { kind: "rise", t0: performance.now(), dur: pace(900) });
      const h = S.heroes[id];
      setTimeout(() => flash(h.x, h.y, "#5fbf73"), 0);
    }
  }
  prevAlive = now;
}

// Each frame: move every animated figure (after updateModels, so a moving model faces the way it goes).
function applyAnims(now) {
  for (const [key, a] of anims) {
    const g = figGroups.get(key), k = (now - a.t0) / a.dur;
    if (k >= 1 || !g) {
      if (g) { g.position.copy(g.userData.base); g.rotation.set(0, 0, 0); const m = g.getObjectByName("model"); if (m && key[0] !== "h") m.rotation.y = g.userData.rot0; }
      if (k >= 1) anims.delete(key);
      continue;
    }
    const base = g.userData.base, model = g.getObjectByName("model");
    if (a.kind === "lunge") {
      const o = Math.sin(Math.PI * k) * .38;
      g.position.set(base.x + a.dir[0] * o, 0, base.z + a.dir[1] * o);
    } else if (a.kind === "fall") {
      const e = Math.min(1, k * 1.6);
      g.rotation.x = -Math.PI / 2 * e * e;                       // tips over, faster as it goes
      g.position.set(base.x, -.05 * e, base.z);
    } else if (a.kind === "rise") {
      g.rotation.x = -Math.PI / 2 * (1 - k) * (1 - k);
    } else {
      const p = animPoint(a, now);
      const bob = a.lift ? Math.sin(Math.PI * p.k) * a.lift : Math.abs(Math.sin(Math.PI * p.u)) * .05;
      g.position.set(p.x, bob, p.z);
      if (model && (p.dx || p.dz)) model.rotation.y = Math.atan2(p.dx, p.dz);
    }
  }
  for (let i = effects.length - 1; i >= 0; i--) {
    const e = effects[i], k = (now - e.t0) / e.dur;
    if (k >= 1) { if (e.end) e.end(); scene.remove(e.obj); e.obj.traverse(o => { if (o.geometry && !o.userData.shared) o.geometry.dispose(); }); effects.splice(i, 1); continue; }
    e.step(Math.max(0, k), e.obj);
  }
  return anims.size > 0 || effects.length > 0;
}
// end (optional) runs once when the effect is over, to put back whatever it changed.
function effect(obj, dur, step, end) { scene.add(obj); effects.push({ obj, t0: performance.now(), dur, step, end }); wake(); }

// ---- The combat effects (fx.js calls these through the page, at the same moments as its 2D ones) ----
const refKey = w => (w.k === "h" ? "h:" : w.k === "a" ? "a:" : "m:") + w.id;
// The attacker steps toward the defender and back (a shot or a throw has no lunge: see shot).
function lunge(a, d) {
  if (!a || !d || a.ranged || reducedMotion()) return;
  const dx = d.x - a.x, dy = d.y - a.y, len = Math.hypot(dx, dy) || 1;
  anims.set(refKey(a), { kind: "lunge", dir: [dx / len, dy / len], t0: performance.now(), dur: pace(520) });
  wake();
}
// A bolt or a thrown blade flies from the attacker to the defender.
function shot(a, d) {
  if (!a || !d) return;
  const from = new THREE.Vector3(a.x + .5, .7, a.y + .5), to = new THREE.Vector3(d.x + .5, .6, d.y + .5);
  const bolt = new THREE.Mesh(new THREE.BoxGeometry(.04, .04, .42), new THREE.MeshBasicMaterial({ color: "#f4e2b0" }));
  bolt.lookAt(to.clone().sub(from));
  effect(bolt, pace(320), k => bolt.position.lerpVectors(from, to, k));
}
// A ring on the floor that grows and fades (red hit, green block, gold kill).
function flash(x, y, color) {
  const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 1, depthWrite: false, side: THREE.DoubleSide });
  const ring = new THREE.Mesh(new THREE.RingGeometry(.28, .42, 40).rotateX(-Math.PI / 2), mat);
  ring.position.set(x + .5, .05, y + .5);
  ring.renderOrder = 4;
  effect(ring, pace(700), k => { ring.scale.setScalar(1 + k * .9); mat.opacity = 1 - k; });
  if (color === "#e0483f") tint(x, y);         // a red ring is a hit: the figure glows red too
}
// The figure on square (x, y) glows red for a moment (issue #59: a hit should show on the figure itself, not only
// on the floor). Models share their materials between copies, so the glowing one gets its own copies for the
// flash, and its own are put back and the copies thrown away when it ends.
function tint(x, y, color = "#ff2a1a") {
  let g = null;
  for (const fg of figGroups.values()) if (Math.abs(fg.userData.base.x - x - .5) < .1 && Math.abs(fg.userData.base.z - y - .5) < .1) g = fg;
  if (!g) return;
  const red = new THREE.Color(color), swaps = [];
  g.traverse(o => {
    if (!o.isMesh || !o.material || Array.isArray(o.material) || o.material === proxyMat || !o.visible) return;
    const own = o.material.clone();
    swaps.push({ o, old: o.material, own, c0: own.color ? own.color.clone() : null, e0: own.emissive ? own.emissive.clone() : null });
    o.material = own;
  });
  if (!swaps.length) return;
  const carrier = new THREE.Object3D();
  effect(carrier, pace(520), k => {
    const s = (1 - k) * (1 - k);
    for (const w of swaps) {
      if (w.e0) w.own.emissive.copy(w.e0).lerp(red, s * .85);
      else if (w.c0) w.own.color.copy(w.c0).lerp(red, s * .6);
    }
  }, () => { for (const w of swaps) { if (w.o.material === w.own) w.o.material = w.old; w.own.dispose(); } });
}
// A number or word that floats up from the figure and fades ("-2", "BLOCKED", "MISS").
function float(x, y, text, color) {
  const c = document.createElement("canvas");
  c.width = 256; c.height = 96;
  const g = c.getContext("2d");
  g.font = "800 64px system-ui, sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
  g.lineWidth = 10; g.strokeStyle = "#14100e"; g.strokeText(text, 128, 48); g.fillStyle = color; g.fillText(text, 128, 48);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: t, depthTest: false, transparent: true });
  const sp = new THREE.Sprite(mat);
  sp.scale.set(1.1, .41, 1);
  sp.renderOrder = 5;
  effect(sp, pace(1500), k => { sp.position.set(x + .5, 1.35 + k * .7, y + .5); mat.opacity = k < .7 ? 1 : 1 - (k - .7) / .3; });
}
// A slain monster: its model sinks and tips into the floor while fragments fly out.
function burst(w) {
  if (!w) return;
  const key = figureKey(w), g = new THREE.Group();
  g.position.set(w.x + .5, 0, w.y + .5);
  if (models[key]) { const m = models[key].clone(); m.rotation.y = towardNearestHero(w.x, w.y); g.add(m); }
  const h = (FIGURE_MODELS[key] || { height: 1 }).height;
  effect(g, pace(1000), k => { const e = k * k; g.position.y = -h * .9 * e; g.rotation.z = .5 * e; });
  const fragMat = new THREE.MeshStandardMaterial({ color: "#5a4a40", roughness: .8 });
  for (let i = 0; i < 14; i++) {
    const a = i / 14 * Math.PI * 2 + Math.random() * .4, sp = .9 + Math.random() * .9, up = 1.2 + Math.random() * 1.2;
    const f = new THREE.Mesh(new THREE.BoxGeometry(.07, .07, .07), i % 3 ? fragMat : M.ring);
    f.userData.shared = false;
    effect(f, pace(900), k => {
      const t = k * .9;
      f.position.set(w.x + .5 + Math.cos(a) * sp * t, Math.max(.04, .5 + up * t - 3.2 * t * t), w.y + .5 + Math.sin(a) * sp * t);
      f.rotation.set(t * 9, t * 7, 0);
    });
  }
}
// A monster's move on Zargon's turn: along the recorded route (a hop if there is none). Returns how long it takes.
function move(e) {
  if (!e || !e.a || reducedMotion()) return 0;
  const pts = (e.path || [[e.a.x, e.a.y], e.to]).map(([x, y]) => [x + .5, y + .5]);
  const route = !!e.path && pts.length > 1;
  const a = route ? moving("route", pts, 150) : moving("hop", pts, 0, { dur: pace(420), lift: .55 });
  anims.set("m:" + e.a.id, a);
  const dur = a.dur;
  lastPos.set("m:" + e.a.id, [pts[pts.length - 1][0], pts[pts.length - 1][1]]);
  wake();
  return dur;
}

// ---------- Marks, picking and hover (phase 3) ----------
const marks = new THREE.Group();
scene.add(marks);
let ctx = { interactive: false, selected: null };   // from the page with every update
let onPick = null;                        // the page's click handler (init)
let pickables = [];                       // invisible shapes the pointer is tested against
const proxyMat = new THREE.MeshBasicMaterial({ visible: false });
const tileGeo = new THREE.PlaneGeometry(.84, .84).rotateX(-Math.PI / 2);
// A square frame round a tile (a ring with four sides, turned to line up with the square), so a tile still shows
// on the pale, torch-lit floor.
const edgeGeo = new THREE.RingGeometry(.36 * Math.SQRT2, .43 * Math.SQRT2, 4, 1, Math.PI / 4).rotateX(-Math.PI / 2);
const MK = {
  reach: new THREE.MeshBasicMaterial({ color: "#f0a818", transparent: true, opacity: .42, depthWrite: false }),
  edge: new THREE.MeshBasicMaterial({ color: "#ffd04a", transparent: true, opacity: .95, depthWrite: false }),
  path: new THREE.MeshBasicMaterial({ color: "#fff4c2", transparent: true, opacity: .9, depthWrite: false }),
  jump: new THREE.MeshBasicMaterial({ color: "#3d6fe0", transparent: true, opacity: .55, depthWrite: false }),
  jumpEdge: new THREE.MeshBasicMaterial({ color: "#8fb2ff", transparent: true, opacity: .95, depthWrite: false }),
  door: new THREE.MeshBasicMaterial({ color: "#ffcf5a", transparent: true, opacity: .35, depthWrite: false }),
  near: new THREE.MeshBasicMaterial({ color: "#e0483f", transparent: true, opacity: .95, depthWrite: false }),
  sel: new THREE.MeshBasicMaterial({ color: "#e8c25a", transparent: true, opacity: .95, depthWrite: false }),
};
// A ring on the floor just outside a figure's base (the active hero, a monster in reach or selected, the ally
// being moved): sized from the model's base (models[key].userData.baseR), at least the old .36, so it shows round
// a broad base too. One geometry per size, shared.
const ringGeos = new Map();
function ringFor(key) {
  const base = models[key] && opt.fig === "model" ? models[key].userData.baseR : 0;
  const r = Math.max(.36, Math.round((base + .03) * 100) / 100);
  if (!ringGeos.has(r)) ringGeos.set(r, new THREE.RingGeometry(r, r + .09, 40).rotateX(-Math.PI / 2));
  return ringGeos.get(r);
}
let reach = new Map(), reachInfo = null, pathGroup = null;

// An invisible cylinder over a figure, for picking and the hover label.
function pickProxy(g, height, info) {
  const m = new THREE.Mesh(new THREE.CylinderGeometry(.34, .34, height, 10), proxyMat);
  m.position.y = height / 2;
  m.userData.pick = info;
  g.add(m);
  pickables.push(m);
}
function monsterProxy(g, m, height) {
  if (!(S.monsters || {})[m.id]) return;  // a killed one still standing for its burst: nothing to select
  const name = m.name || (MON[m.t] || {}).name || m.t;
  const body = m.body ?? m.maxBody;
  pickProxy(g, height, { kind: "monster", id: m.id,
    label: `${name}: Move ${m.move}, Attack ${m.attack}, Defend ${m.defend}, Body ${body}` });
}
function tile(mat, x, y, info, lift = .025, edgeMat = MK.edge) {
  const t = new THREE.Mesh(tileGeo, mat);
  t.position.set(x + .5, lift, y + .5);
  t.renderOrder = 2;
  t.userData.shared = true;               // tileGeo is shared: clear() must not dispose it
  const e = new THREE.Mesh(edgeGeo, edgeMat);
  e.position.y = .002;
  e.userData.shared = true;
  t.add(e);
  if (info) { t.userData.pick = info; pickables.push(t); }
  marks.add(t);
  return t;
}
const pathTo = (prev, from, to) => { const out = []; let k = to; while (k && k !== from) { out.unshift(k); k = prev[k]; } return out; };

// What the active hero can do, from S.options.turn (the server's list); nothing unless the page says it is the
// player's turn to click (ctx.interactive).
function buildMarks() {
  clear(marks);
  reach = new Map(); reachInfo = null; pathGroup = null;
  const to = ctx.interactive && S && S.options && S.options.turn;
  const near = new Set(to && !(S.turn || {}).actionDone ? to.near || [] : []);
  for (const m of Object.values((S && S.monsters) || {})) {
    const mat = ctx.selected === m.id ? MK.sel : near.has(m.id) ? MK.near : null;
    if (!mat) continue;
    const r = new THREE.Mesh(ringFor(figureKey(m)), mat);
    r.position.set(m.x + .5, .02, m.y + .5);
    r.renderOrder = 2;
    r.userData.shared = true;
    marks.add(r);
  }
  if (!to) return;
  const ally = to.ally && (S.allies || {})[to.ally.id];
  const mv = ally ? to.ally : to.move;
  if (mv) {
    const from = ally ? K(ally.x, ally.y) : K(S.heroes[S.active].x, S.heroes[S.active].y);
    reachInfo = { prev: mv.prev, from, ally: !!ally };
    for (const k of mv.ends) {
      const [x, y] = k.split(",").map(Number), n = pathTo(mv.prev, from, k).length;
      const label = ally ? `Move ${ally.name} here (${n} square${n === 1 ? "" : "s"})` : `Move here (${n} square${n === 1 ? "" : "s"})`;
      reach.set(k, tile(MK.reach, x, y, { kind: ally ? "ally" : "move", key: k, label }));
    }
    if (ally) {
      const r = new THREE.Mesh(ringFor(to.ally.id), MK.sel);
      r.position.set(ally.x + .5, .02, ally.y + .5);
      r.userData.shared = true;
      marks.add(r);
    }
  }
  for (const j of to.jumps || []) {
    const t = (S.traps || {})[K(j.trap[0], j.trap[1])];
    tile(MK.jump, j.to[0], j.to[1], { kind: "jump", trap: j.trap, to: j.to,
      label: `Jump the ${t ? t.kind : "trap"} to here (2 moves, fails on a skull)` }, .03, MK.jumpEdge);
  }
  const WH = opt.walls === "low" ? WALL_LOW : WALL_FULL;
  for (const key of to.doors || []) {
    if ((S.doors || {})[key] !== "closed") continue;
    const [d, x, y] = key.split(":"), vert = d === "V";
    const b = new THREE.Mesh(unitBox, MK.door);
    b.scale.set(vert ? .3 : 1.02, WH + .04, vert ? 1.02 : .3);
    b.position.set(vert ? +x : +x + .5, (WH + .04) / 2, vert ? +y + .5 : +y);
    b.renderOrder = 3;
    b.userData.pick = { kind: "door", key, label: "Open this door" };
    marks.add(b);
    pickables.push(b);
  }
}

const ray = new THREE.Raycaster(), ndc = new THREE.Vector2(), floorPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), hitV = new THREE.Vector3();
// What is under the pointer: the nearest pickable shape, else the floor square if it is a move tile.
function pickAt(clientX, clientY) {
  const r = canvas.getBoundingClientRect();
  ndc.set((clientX - r.left) / r.width * 2 - 1, -(clientY - r.top) / r.height * 2 + 1);
  ray.setFromCamera(ndc, camera);
  const hit = ray.intersectObjects(pickables, false)[0];
  if (hit) return hit.object.userData.pick;
  if (ray.ray.intersectPlane(floorPlane, hitV)) {
    const t = reach.get(K(Math.floor(hitV.x), Math.floor(hitV.z)));
    if (t) return t.userData.pick;
  }
  return null;
}
const ACTS = new Set(["move", "ally", "jump", "door", "monster"]);

// Hover: a label by the pointer, a pointer cursor over what can be clicked, the path to a hovered move tile.
const hoverEl = document.createElement("div");
hoverEl.className = "hover3d";
Object.assign(hoverEl.style, { position: "absolute", pointerEvents: "none", display: "none", zIndex: 4, padding: "3px 8px",
  borderRadius: "6px", background: "rgba(18,15,22,.9)", border: "1px solid #d1a84c", color: "#f2ebdb", font: "600 13px system-ui, sans-serif", whiteSpace: "nowrap" });
let hoverAt = null, hoverKey = null;
function hover() {
  if (!hoverAt) return;
  const p = pickAt(hoverAt.x, hoverAt.y);
  canvas.style.cursor = p && ACTS.has(p.kind) ? "pointer" : "";
  if (p && p.label) {
    const r = canvas.getBoundingClientRect();
    hoverEl.textContent = p.label + (p.kind === "monster" ? (ctx.selected === p.id ? " (selected)" : " (click to select)") : "");
    hoverEl.style.left = (hoverAt.x - r.left + canvas.offsetLeft + 14) + "px";
    hoverEl.style.top = (hoverAt.y - r.top + canvas.offsetTop + 12) + "px";
    hoverEl.style.display = "block";
  } else hoverEl.style.display = "none";
  const k = p && (p.kind === "move" || p.kind === "ally") ? p.key : null;
  if (k === hoverKey) return;
  hoverKey = k;
  if (pathGroup) { marks.remove(pathGroup); pathGroup = null; }
  if (k && reachInfo) {
    pathGroup = new THREE.Group();
    for (const sq of pathTo(reachInfo.prev, reachInfo.from, k)) {
      const [x, y] = sq.split(",").map(Number);
      const t = new THREE.Mesh(tileGeo, MK.path);
      t.position.set(x + .5, .03, y + .5);
      t.scale.setScalar(.6);
      t.renderOrder = 3;
      t.userData.shared = true;
      pathGroup.add(t);
    }
    marks.add(pathGroup);
  }
  wake();
}
// A click is a press and release without dragging (a drag orbits the camera).
let downAt = null;
canvas.addEventListener("pointerdown", e => { downAt = e.button === 0 ? { x: e.clientX, y: e.clientY } : null; });
canvas.addEventListener("pointerup", e => {
  if (!downAt || e.button !== 0 || Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) > 6) return;
  downAt = null;
  const p = pickAt(e.clientX, e.clientY);
  if (p && ACTS.has(p.kind) && onPick) onPick(p);
});
canvas.addEventListener("pointermove", e => { hoverAt = { x: e.clientX, y: e.clientY }; wake(150); });
canvas.addEventListener("pointerleave", () => { hoverAt = null; hoverKey = null; hoverEl.style.display = "none"; canvas.style.cursor = ""; });

// Where a board point is on the screen (client pixels): for the tests, which click real squares and doors.
function screenOf(x, z, y = 0) {
  const v = new THREE.Vector3(x, y, z).project(camera), r = canvas.getBoundingClientRect();
  return { x: r.left + (v.x + 1) / 2 * r.width, y: r.top + (1 - v.y) / 2 * r.height };
}

// ---------- What the pages call ----------
let ready = null, framed = false;
// Load the roster and the models; container gets the canvas. cameraKey: where to remember the camera.
function init({ container, onStatus, onPick: pick = null, cameraKey: key = null, pace: p = null, graphics = null } = {}) {
  if (ready) return ready;
  if (p) pace = p;
  if (graphics) setGraphics(graphics);
  if (onStatus) report = onStatus;
  onPick = pick;
  cameraKey = key;
  framed = !!key && loadCamera();
  if (container) mount(container);
  const json = url => fetch(url).then(r => { if (!r.ok) throw new Error(url + ": " + r.status); return r.json(); });
  ready = Promise.all([json("/api/roster"), json("models/models.json")]).then(([r, m]) => {
    HERO = r.heroes; MON = r.monsters;
    Object.assign(FIGURE_MODELS, m.figures || {}); Object.assign(FURNITURE_MODELS, m.furniture || {});
    BOARD_PIECES.push(...(m.board || []));
    Object.assign(DECOR_MODELS, m.decor || {});
    loadModels();
    loadPainted();
  }, err => report("Could not load the models list: " + (err.message || err)));
  return ready;
}
function mount(container) { container.appendChild(canvas); container.appendChild(hoverEl); resize(); }
// A new game/state. The first one frames the active hero, unless a remembered camera was restored.
// context: {interactive: the player may click now (their turn, nothing moving), selected: the monster picked}.
function update(state, context = {}) {
  S = state;
  ctx = { interactive: !!context.interactive, selected: context.selected || null, held: context.held || null };
  hoverKey = null;
  checkFalls();
  build(false);
  if (!framed && S) { framed = true; focusActive(); saveCamera(); followed = { active: S.active, round: S.round }; }
  else follow();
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
function orbitBy(by) { orbit(by); wake(); }
function focus() { focusActive(); saveCamera(); wake(); }
// Zoom in (k < 1) or out (k > 1), keeping the point looked at.
function zoomBy(k) {
  const off = camera.position.clone().sub(controls.target);
  off.setLength(Math.max(controls.minDistance, Math.min(controls.maxDistance, off.length() * k)));
  camera.position.copy(controls.target).add(off);
  controls.update(); saveCamera(); wake();
}
// ---------- Portraits (the game HUD, issue #57) ----------
// The HUD's hero cards show a head-and-shoulders picture of each figure, taken from its 3D model: the same
// painted figure the players see on the board, with no separate art to keep in step. A small second renderer
// photographs the model from the front (models face +z) under a warm key light and a cool rim light, and the
// picture is kept as a data URL. The renderer is freed a few seconds after the last picture.
// portrait(id) resolves to null when there is no model for id (models.json "figures") or it failed to load.
const modelWaits = {};                    // id -> [resolve(ok)]: portraits waiting for a model to load
const portraits = {};                     // id -> Promise of a data URL or null
let shotRenderer = null, shotTimer = 0;
function modelReady(id, ok) { for (const res of modelWaits[id] || []) res(ok); delete modelWaits[id]; }
function portrait(id, w = 200, h = 240) {
  if (!portraits[id]) portraits[id] = (async () => {
    await ready;
    if (!FIGURE_MODELS[id]) return null;
    if (!models[id] && !(await new Promise(res => (modelWaits[id] = modelWaits[id] || []).push(res)))) return null;
    return photograph(models[id], FIGURE_MODELS[id].portrait || {}, w, h);
  })();
  return portraits[id];
}
function photograph(model, frame, w, h) {
  if (!shotRenderer) {
    shotRenderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    shotRenderer.toneMapping = THREE.ACESFilmicToneMapping;
    shotRenderer.toneMappingExposure = 1.15;
  }
  clearTimeout(shotTimer);
  shotTimer = setTimeout(() => { shotRenderer.dispose(); shotRenderer.forceContextLoss(); shotRenderer = null; }, 4000);
  shotRenderer.setPixelRatio(1);
  shotRenderer.setSize(w, h, false);
  const sc = new THREE.Scene();
  const m = model.clone();
  sc.add(m);
  sc.add(new THREE.HemisphereLight(0xffe6c8, 0x1a1012, 1.4));
  const key = new THREE.DirectionalLight(0xffd2a0, 2.6); key.position.set(-1.2, 2, 2.2); sc.add(key);
  const rim = new THREE.DirectionalLight(0x9fb8ff, 2.2); rim.position.set(1.5, 1.6, -2); sc.add(rim);
  // Frame the top part of the figure: by default from 52% of its height to the top (head and shoulders).
  // models.json may tune it per figure: "portrait": {"from": 0.5, "to": 1.0, "dx": 0}, as fractions of the height.
  const box = new THREE.Box3().setFromObject(m, true), H = box.max.y - box.min.y;
  const y0 = box.min.y + H * (frame.from ?? 0.52), y1 = box.min.y + H * (frame.to ?? 1.0);
  const cx = (box.min.x + box.max.x) / 2 + H * (frame.dx ?? 0), cz = (box.min.z + box.max.z) / 2, cy = (y0 + y1) / 2;
  const cam = new THREE.PerspectiveCamera(26, w / h, 0.01, 50);
  const dist = ((y1 - y0) / 2) / Math.tan(THREE.MathUtils.degToRad(13)) * 1.08;
  cam.position.set(cx + dist * 0.12, cy + (y1 - y0) * 0.12, cz + dist);
  cam.lookAt(cx, cy, cz);
  shotRenderer.render(sc, cam);
  return shotRenderer.domElement.toDataURL("image/png");
}

// For screenshots, the console and the Playwright tests.
const debug = {
  state: () => S, camera, controls, opt, setOption, setView: (...a) => { setView(...a); wake(); }, facing, build,
  models: () => Object.keys(models), furniture: () => Object.keys(furnModels), pieces: () => Object.keys(pieces),
  painted: () => Object.keys(painted), bases: () => Object.fromEntries(Object.entries(models).map(([k, w]) => [k, +w.userData.baseR.toFixed(3)])),
  ringOf: key => ringFor(key).parameters.innerRadius, decor: () => Object.keys(decorModels),
  dressed: () => dungeon.children.filter(o => o.userData.decor).map(o => ({ t: o.userData.decor, x: +o.position.x.toFixed(2), z: +o.position.z.toFixed(2) })),
  views: () => standees.filter(s => s.views).map(s => ({ id: s.id, view: s.view })),
  stats: () => ({ dungeon: dungeon.children.length, figures: figures.children.length, running, torches: torches.length,
    reach: reach.size, marks: marks.children.length, anims: anims.size, effects: effects.length,
    lights: lightPool.length, lightsUsed, buildMs, fogEdges: fogEdgeCount, panning: !!panAnim, shaking: !!shakeAnim }),
  target: () => ({ x: +controls.target.x.toFixed(2), z: +controls.target.z.toFixed(2) }),
  screenOf, pickAt, portrait,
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
  figPos: key => { const g = figGroups.get(key); return g ? { x: g.position.x, y: g.position.y, z: g.position.z } : null; },
};

// The combat and movement effects, for the page's fx (js/board/fx.js through view3d.js).
const fx = { burst, flash, float, lunge, move, shake, shot };

export { canvas, debug, focus, fx, init, opt, orbitBy, portrait, setGraphics, setOption, setRunning, turnActive, update, zoomBy };
