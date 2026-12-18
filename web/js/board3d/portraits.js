// board3d/portraits.js: the HUD's hero portraits (issue #57), photographed from the 3D models. Split out of
// board3d.js (issue #77).

import * as THREE from "three";
import { FIGURE_MODELS, ready } from "./core.js";
import { models } from "./models.js";

// The HUD's hero cards show a head-and-shoulders picture of each figure, taken from its 3D model: the same
// painted figure the players see on the board, with no separate art to keep in step. A small second renderer
// photographs the model from the front (models face +z) under a warm key light and a cool rim light, and the
// picture is kept as a data URL. The renderer is freed a few seconds after the last picture, and its WebGL context
// given back at once: a browser keeps only about 16 contexts and drops the oldest past that, which could be the
// board's own.
// portrait(id) resolves to null when there is no model for id (models.json "figures") or it failed to load.
const modelWaits = {};                    // id -> [resolve(ok)]: portraits waiting for a model to load
const portraits = {};                     // "id wxh" -> Promise of a data URL or null (one per size: the HUD asks for
                                          // its small ones, scripts/make_portraits.py for the phone's larger ones)
let shotRenderer = null, shotReady = null, shotTimer = 0;
function modelReady(id, ok) { for (const res of modelWaits[id] || []) res(ok); delete modelWaits[id]; }
function portrait(id, w = 200, h = 240) {
  const key = `${id} ${w}x${h}`;
  if (!portraits[key]) portraits[key] = (async () => {
    await ready;
    if (!FIGURE_MODELS[id]) return null;
    if (!models[id] && !(await new Promise(res => (modelWaits[id] = modelWaits[id] || []).push(res)))) return null;
    return await photograph(models[id], FIGURE_MODELS[id].portrait || {}, w, h);
  })();
  return portraits[key];
}
// The same renderer class as the board (issue #135: one copy of three.js on the page), on its WebGL 2 backend.
// The picture is read from the canvas in the same task as the drawing, before the browser clears it, so the old
// preserveDrawingBuffer (which WebGPURenderer does not have) is not needed.
async function photograph(model, frame, w, h) {
  if (!shotRenderer) {
    shotRenderer = new THREE.WebGPURenderer({ antialias: true, alpha: true, forceWebGL: true });
    shotRenderer.toneMapping = THREE.ACESFilmicToneMapping;
    shotRenderer.toneMappingExposure = 1.15;
    shotReady = shotRenderer.init();
  }
  const r = shotRenderer;
  clearTimeout(shotTimer);
  shotTimer = 0;
  await shotReady;
  if (r !== shotRenderer) return photograph(model, frame, w, h);    // freed while it started: start another
  clearTimeout(shotTimer);
  shotTimer = setTimeout(freeShotRenderer, 4000);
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
function freeShotRenderer() {
  const r = shotRenderer;
  shotRenderer = shotReady = null;
  shotTimer = 0;
  if (!r) return;
  const gl = r.getContext();
  r.dispose();
  const lose = gl && gl.getExtension && gl.getExtension("WEBGL_lose_context");
  if (lose) lose.loseContext();
}

export { modelReady, portrait };
