// three.js is vendored as plain JavaScript (web/vendor/three) and reached through the board's import map
// ("three", "three/tsl", "three/addons/..."). The checker is told only that the modules and the names the board imports exist;
// their contents are not typed. A new addon import gets its line here, a new TSL function its name.
declare module "three" { const three: any; export = three; }
declare module "three/tsl" { export const abs: any, cos: any, dot: any, float: any, Fn: any, hash: any, If: any, instancedArray: any,
  instancedBufferAttribute: any, instanceIndex: any, materialColor: any, mix: any, mx_noise_float: any, mx_noise_vec3: any, pass: any, positionGeometry: any, screenUV: any,
  select: any, sin: any, smoothstep: any, sqrt: any, texture: any, uint: any, uniform: any, uv: any, vec2: any, vec3: any, vec4: any; }
declare module "three/addons/tsl/display/BloomNode.js" { export const bloom: any; }
declare module "three/addons/loaders/GLTFLoader.js" { export const GLTFLoader: any; }
declare module "three/addons/OrbitControls.js" { export const OrbitControls: any; }
declare module "three/addons/utils/SkeletonUtils.js" { export const clone: any; }
