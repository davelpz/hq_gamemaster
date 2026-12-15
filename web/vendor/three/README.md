# three.js (stored in the repo)

three.js r187 (npm package `three` 0.187.0), MIT licence (see `LICENSE`). Stored here so the 3D board works
offline with no bundler (issue #30).

Files, copied unchanged from the npm package:

- `three.webgpu.js`, `three.tsl.js` and `three.core.js` (from `build/`): the library as ES modules, in its WebGPU
  build: every usual class plus `WebGPURenderer` and the node materials (`three.tsl.js` holds the TSL node
  functions; `three.webgpu.js` imports it and `three.core.js`). The board uses `WebGPURenderer` on its WebGL 2
  backend (issue #135). The plain `three.module.js` build is not used and not stored.
- `OrbitControls.js` (from `examples/jsm/controls/`): the orbit, zoom and pan camera.
- `tsl/display/BloomNode.js` (from `examples/jsm/tsl/display/`): the glow on flames in full graphics (issue #58). It
  imports `three/webgpu` and `three/tsl`, which the import map names.
- `loaders/GLTFLoader.js` (from `examples/jsm/loaders/`): loads the figure models (`web/models/*.glb`). It
  imports `utils/BufferGeometryUtils.js` and `utils/SkeletonUtils.js` (from `examples/jsm/utils/`), kept at the
  same relative paths.

Pages load them with an import map, so `import * as THREE from "three"` (and `from "three/tsl"`) works in our modules:

```html
<script type="importmap">
  { "imports": { "three": "./vendor/three/three.webgpu.js", "three/tsl": "./vendor/three/three.tsl.js",
                 "three/addons/": "./vendor/three/" } }
</script>
```

To upgrade, download the new package (`https://registry.npmjs.org/three/-/three-<version>.tgz`), copy the
same files over, update the version above, and check the 3D page still draws.
