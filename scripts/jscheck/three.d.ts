// three.js is vendored as plain JavaScript (web/vendor/three) and reached through the board's import map
// ("three", "three/tsl", "three/addons/..."). The checker is told only that the modules and the names the board imports exist;
// their contents are not typed. A new addon import gets its line here, a new TSL function its name.
declare module "three" { const three: any; export = three; }
declare module "three/tsl" { export const dot: any, float: any, instancedBufferAttribute: any, materialColor: any, mix: any, pass: any,
  screenUV: any, smoothstep: any, texture: any, vec3: any, vec4: any; }
declare module "three/addons/tsl/display/BloomNode.js" { export const bloom: any; }
declare module "three/addons/loaders/GLTFLoader.js" { export const GLTFLoader: any; }
declare module "three/addons/OrbitControls.js" { export const OrbitControls: any; }
