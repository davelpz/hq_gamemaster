// three.js is vendored as plain JavaScript (web/vendor/three) and reached through the board's import map
// ("three", "three/addons/..."). The checker is told only that the modules and the names the board imports exist;
// their contents are not typed. A new addon import gets its line here.
declare module "three" { const three: any; export = three; }
declare module "three/addons/loaders/GLTFLoader.js" { export const GLTFLoader: any; }
declare module "three/addons/OrbitControls.js" { export const OrbitControls: any; }
