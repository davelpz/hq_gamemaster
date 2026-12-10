// layout.js: the printed HeroQuest board, the same for every quest: its size, its rooms and where its walls are.
// The 2D board (js/board/core.js) and the 3D view (js/board3d/) both import it, so the browser has one copy; the
// server's copy is hqgm/board.py, and tests/test_server.py checks the two agree. Owns nothing quest specific
// (doors, rock, furniture come from game/state) and imports nothing, so any module can use it.

const W = 26, H = 19;
// Room letter -> its rectangles [x1, y1, x2, y2] (inclusive). Room S is two rectangles.
const ROOMS = {
  A:[[1,1,4,3]], B:[[5,1,8,3]], C:[[1,4,4,8]], D:[[5,4,8,8]], E:[[9,1,11,5]],
  F:[[14,1,16,5]], G:[[17,1,20,4]], H:[[21,1,24,4]], I:[[17,5,20,8]], J:[[21,5,24,8]],
  K:[[10,7,15,11]],
  L:[[1,10,4,13]], M:[[5,10,6,12]], N:[[7,10,8,12]], O:[[1,14,4,17]], P:[[5,13,8,17]], Q:[[9,13,11,17]],
  R:[[14,13,17,17]], S:[[17,10,20,12],[18,13,20,13]], T:[[21,10,24,13]], U:[[18,14,20,17]], V:[[21,14,24,17]]
};
// REGION[y][x]: the room letter of a square, or null in a corridor.
const REGION = Array.from({ length: H }, () => Array(W).fill(null));
for (const [k, rects] of Object.entries(ROOMS)) for (const [x1, y1, x2, y2] of rects)
  for (let y = y1; y <= y2; y++) for (let x = x1; x <= x2; x++) REGION[y][x] = k;
const inB = (x, y) => x >= 0 && y >= 0 && x < W && y < H;
const reg = (x, y) => (inB(x, y) ? REGION[y][x] : undefined);   // undefined off the board
const K = (x, y) => x + "," + y;
// True if the printed board has a wall on edge (d, x, y): V:x:y is the edge between (x-1, y) and (x, y), H:x:y the
// edge between (x, y-1) and (x, y). The board's outline is a wall.
function isWallEdge(d, x, y) {
  if (d === "V") return x <= 0 || x >= W || reg(x - 1, y) !== reg(x, y);
  return y <= 0 || y >= H || reg(x, y - 1) !== reg(x, y);
}

export { H, inB, isWallEdge, K, reg, REGION, ROOMS, W };
