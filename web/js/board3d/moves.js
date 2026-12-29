// board3d/moves.js: how a whole figure acts out a blow (issue #195). Most models are single painted miniatures with no
// skeleton (the rigged heroes play clips instead: rigged.js), so the miniature itself moves: it winds up, swings and comes back, and the one it hits jolts back or
// braces. Each motion is a short table of poses that anim.js plays over the figure's group, around its base, so the
// figure always ends on its square, upright, facing as before. The slash arc is the swing's trail in the air.
//
// What it owns: the pose tables (STRIKES: chop, slash, thrust; SHOTS: shoot, throw; REACTIONS: recoil, brace; CAST),
// the cast glow's colours (castColor), reading a pose at a moment
// (poseAt), putting a pose on a group (applyPose) and building the slash arc (slashArc). What it does not own: when a
// motion plays or how long (anim.js, with the page's pace), or which style a figure has (the server puts it on the
// attack event, from data/cards.json and data/monsters.json `swing`). Plain three.js; no game state.

import * as THREE from "three";

// A pose: f, how far the figure has gone toward the one it faces (in squares; negative is back); lean, how far its
// top tips that way (radians; negative is back); twist, a turn about its upright (radians); lift, how high it is off
// the floor (squares). Rest is all zero. A table is [[t, pose], ...] from t 0 to 1, rest at both ends.
const REST = { f: 0, lean: 0, twist: 0, lift: 0 };
const pose = (f = 0, lean = 0, twist = 0, lift = 0) => ({ f, lean, twist, lift });

// The three ways to strike, each about 700 ms at normal pace. The blow lands at `hit` (fx.js shows the hit 220 ms
// after the strike starts, so hit * 700 is about that), when the slash arc sweeps through.
const STRIKES = {
  // A big overhead blow (broadsword, axes, the heavy monsters): rear up and back, then come down hard with a step.
  chop: { dur: 700, hit: .34, keys: [[0, REST], [.2, pose(-.1, -.32, 0, .14)], [.34, pose(.3, .46, 0, 0)],
    [.5, pose(.28, .4, 0, 0)], [1, REST]] },
  // A sideways cut (swords, the default): turn away, then turn through toward the target with a step.
  slash: { dur: 700, hit: .34, keys: [[0, REST], [.2, pose(-.06, -.08, -.75, .03)], [.34, pose(.28, .14, .6, 0)],
    [.5, pose(.24, .1, .45, 0)], [1, REST]] },
  // A straight jab (staffs, daggers, the bony monsters): settle back, then a quick long lunge.
  thrust: { dur: 650, hit: .34, keys: [[0, REST], [.2, pose(-.14, -.14, 0, 0)], [.34, pose(.5, .2, 0, .02)],
    [.48, pose(.46, .16, 0, 0)], [1, REST]] },
};
// How the one struck answers the blow, facing the attacker: jolt back and shudder (hit), or lean into it (blocked).
const REACTIONS = {
  recoil: { dur: 480, keys: [[0, REST], [.18, pose(-.2, -.3, .12, .04)], [.34, pose(-.14, -.18, -.1, 0)],
    [.5, pose(-.12, -.14, .06, 0)], [1, REST]] },
  brace: { dur: 420, keys: [[0, REST], [.2, pose(.06, .14, -.08, 0)], [.45, pose(.04, .1, 0, 0)], [1, REST]] },
};
const style = s => (STRIKES[s] ? s : "slash");     // an event without a style (or an old one) slashes

// A shot or a throw (phase 2): the bolt or blade leaves at `release` (anim.js starts its flight then). Kept quick, so
// the flight lands about when fx.js shows the hit.
const SHOTS = {
  // A bow or crossbow: lean away to draw, release, and a short kick back.
  shoot: { dur: 620, release: .16, keys: [[0, REST], [.14, pose(-.08, -.16, 0, 0)], [.2, pose(-.16, -.24, 0, .02)],
    [.4, pose(-.08, -.08, 0, 0)], [1, REST]] },
  // A dagger or handaxe: rear back, then swing forward past upright as it leaves the hand.
  throw: { dur: 620, release: .22, keys: [[0, REST], [.14, pose(-.1, -.34, -.25, .04)], [.26, pose(.16, .36, .3, 0)],
    [.44, pose(.1, .22, .15, 0)], [1, REST]] },
};
// Casting a spell: rise a little and lean back, as the glow grows at the caster's feet, then settle.
const CAST = { dur: 900, keys: [[0, REST], [.3, pose(-.04, -.12, .18, .16)], [.55, pose(.04, .08, -.12, .12)],
  [1, REST]] };
// The cast glow's colour by school (hero spells, data/cards.json `school` on the spell event); Zargon's Dread spells
// and anything else glow purple.
const SCHOOL_COLORS = { Fire: "#ff7a3a", Water: "#5fb4ff", Air: "#e4f4ff", Earth: "#a7d36b" };
const castColor = (school, dread) => (!dread && SCHOOL_COLORS[school]) || "#b46bff";

// Smooth in and out between two poses (k from 0 to 1).
const ease = k => k * k * (3 - 2 * k);
// The pose of a table at moment k (0 to 1).
function poseAt(keys, k) {
  if (k <= 0) return keys[0][1];
  for (let i = 1; i < keys.length; i++) {
    const [t1, p1] = keys[i], [t0, p0] = keys[i - 1];
    if (k <= t1) {
      const u = ease((k - t0) / ((t1 - t0) || 1));
      return { f: p0.f + (p1.f - p0.f) * u, lean: p0.lean + (p1.lean - p0.lean) * u,
        twist: p0.twist + (p1.twist - p0.twist) * u, lift: p0.lift + (p1.lift - p0.lift) * u };
    }
  }
  return keys[keys.length - 1][1];
}

// Put pose p on figure group g standing at base (a Vector3), facing along dir ([dx, dz], unit length). The tip is a
// turn about the line across dir, so the top of the miniature tips toward dir; the twist is about its own upright.
const UP = new THREE.Vector3(0, 1, 0), axis = new THREE.Vector3(), qLean = new THREE.Quaternion(), qTwist = new THREE.Quaternion();
function applyPose(g, base, dir, p) {
  g.position.set(base.x + dir[0] * p.f, base.y + p.lift, base.z + dir[1] * p.f);
  axis.set(dir[1], 0, -dir[0]);
  qLean.setFromAxisAngle(axis, p.lean);
  qTwist.setFromAxisAngle(UP, p.twist);
  g.quaternion.copy(qLean).multiply(qTwist);
}

// The trail of a swing: a thin curved ribbon in front of the attacker at (x, z), facing dir. chop sweeps down from
// over the head, slash across, thrust is a straight streak. Returns {mesh, mat, segs}: anim.js reveals it along the
// sweep (setDrawRange) and fades it, then throws it away.
const ARC_SEGS = 24;
function slashArc(s, x, z, dir, color = "#fff1c8") {
  const [dx, dz] = dir, side = [dz, -dx];             // across the line of attack
  const pos = [], idx = [];
  for (let i = 0; i <= ARC_SEGS; i++) {
    const u = i / ARC_SEGS, w = .03 + .07 * Math.sin(Math.PI * u);     // thin at both ends
    let cx, cy, cz, nx, ny, nz;                       // a point of the sweep and the way the ribbon is wide there
    if (s === "chop") {                               // down through the vertical plane along dir
      const a = Math.PI * (.62 - .78 * u), r = .5;
      cx = x + dx * (.18 + Math.cos(a) * r); cz = z + dz * (.18 + Math.cos(a) * r); cy = .5 + Math.sin(a) * r;
      nx = dx * Math.cos(a); nz = dz * Math.cos(a); ny = Math.sin(a);
    } else if (s === "thrust") {                      // a straight streak forward
      cx = x + dx * (.2 + .7 * u); cz = z + dz * (.2 + .7 * u); cy = .62;
      nx = 0; ny = 1; nz = 0;
    } else {                                          // across, in front, from one side to the other
      const a = (-.42 + .84 * u) * Math.PI, r = .48;
      cx = x + dx * (.12 + Math.cos(a) * r) + side[0] * Math.sin(a) * r;
      cz = z + dz * (.12 + Math.cos(a) * r) + side[1] * Math.sin(a) * r; cy = .66 - .12 * u;
      nx = 0; ny = 1; nz = 0;
    }
    pos.push(cx - nx * w, cy - ny * w, cz - nz * w, cx + nx * w, cy + ny * w, cz + nz * w);
    if (i < ARC_SEGS) { const b = i * 2; idx.push(b, b + 1, b + 2, b + 1, b + 3, b + 2); }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geo.setIndex(idx);
  const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: .85, depthWrite: false,
    side: THREE.DoubleSide, blending: THREE.AdditiveBlending });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.renderOrder = 4;
  return { mesh, mat, segs: ARC_SEGS };
}

export { applyPose, CAST, castColor, poseAt, REACTIONS, SHOTS, slashArc, STRIKES, style };
