# three.js (stored in the repo)

three.js r187 (npm package `three` 0.187.0), MIT licence (see `LICENSE`). Stored here so the 3D board works
offline with no bundler (issue #30).

Files, copied unchanged from the npm package:

- `three.module.js` and `three.core.js` (from `build/`): the library as ES modules.
- `OrbitControls.js` (from `examples/jsm/controls/`): the orbit, zoom and pan camera.
- `loaders/GLTFLoader.js` (from `examples/jsm/loaders/`): loads the figure models (`web/models/*.glb`). It
  imports `utils/BufferGeometryUtils.js` and `utils/SkeletonUtils.js` (from `examples/jsm/utils/`), kept at the
  same relative paths.

Pages load them with an import map, so `import * as THREE from "three"` works in our modules:

```html
<script type="importmap">
  { "imports": { "three": "./vendor/three/three.module.js", "three/addons/": "./vendor/three/" } }
</script>
```

To upgrade, download the new package (`https://registry.npmjs.org/three/-/three-<version>.tgz`), copy the
same files over, update the version above, and check the 3D page still draws.
