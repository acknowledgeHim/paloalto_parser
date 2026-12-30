/* ── Raccoon Bandits – game logic ──────────────────────────────── */

// ── tile size & viewport ────────────────────────────────────────
export const T = 16;
export const VIEW_COLS = 20;
export const VIEW_ROWS = 15;
export const VW = VIEW_COLS * T;
export const VH = VIEW_ROWS * T;
const LEVEL_ROWS = 15;
const GROUND_H = 3;

// ── tile enum ───────────────────────────────────────────────────
export const enum Tile {
  AIR = 0, GRASS = 1, GROUND = 2, BRICK = 3, QUESTION = 4,
  POWERUP_BOX = 5, PIPE_TL = 6, PIPE_TR = 7, PIPE_L = 8, PIPE_R = 9,
  STONE = 10, COIN_TILE = 11, FLAG_POLE = 12, FLAG_TOP = 13,
  CASTLE_WALL = 14, CASTLE_TOP = 15, PLATFORM = 16, SPENT_BOX = 17,
  HIT_BRICK = 18, ICE = 19, WATER = 20, QUICKSAND = 21, CLOUD = 22,
  SLOPE_UP = 23, SLOPE_DOWN = 24,
  WARP_PIPE_TL = 25, WARP_PIPE_TR = 26,
}
export function isSolid(t: Tile): boolean {
  return t === Tile.GRASS || t === Tile.GROUND || t === Tile.BRICK ||
    t === Tile.QUESTION || t === Tile.POWERUP_BOX || t === Tile.SPENT_BOX ||
    t === Tile.PIPE_TL || t === Tile.PIPE_TR || t === Tile.PIPE_L || t === Tile.PIPE_R ||
    t === Tile.STONE || t === Tile.CASTLE_WALL || t === Tile.CASTLE_TOP ||
    t === Tile.HIT_BRICK || t === Tile.ICE ||
    t === Tile.WARP_PIPE_TL || t === Tile.WARP_PIPE_TR;
}
export function isSlope(t: Tile): boolean {
  return t === Tile.SLOPE_UP || t === Tile.SLOPE_DOWN;
}
export function isPlatform(t: Tile): boolean {
  return t === Tile.PLATFORM || t === Tile.CLOUD;
}

// ── physics constants ───────────────────────────────────────────
export const WALK_MAX = 4.0;
export const RUN_MAX = 7.0;
export const GRAVITY = 28;
export const JUMP_V0 = 13.5;
const JUMP_CUT = 5.5;
const GROUND_ACCEL = 14;
const GROUND_DECEL = 14;
const AIR_ACCEL = 9;
const SKID_DECEL = 24;
const FALL_MAX = 18;
export const STOMP_BOUNCE = 11;
export const LASER_SPEED = 14;
const TAIL_FLOAT_VY = 2.5;
const INVINCIBILITY_TIME = 10;
const SPEED_JUMP_BONUS = 0.3;

// ── player sizes ────────────────────────────────────────────────
export const PW = 14;
export const PH_SMALL = 14;
export const PH_BIG = 28;
export function powerHeight(ps: PowerState): number {
  return ps === 'small' ? PH_SMALL : PH_BIG;
}

// ── types ───────────────────────────────────────────────────────
export type Dir = 'left' | 'right';
export type PowerState = 'small' | 'big' | 'laser' | 'tail' | 'invincible';
export type MultiplayerMode = 'single' | 'turns' | 'coop' | 'netcoop';
export type ItemKind = 'pizza' | 'hot_dog' | 'cake' | 'taco' | 'oneup';
export type EnemyKind =
  'rat' | 'cat' | 'possum' | 'crow' | 'snake' | 'bat' | 'crab' |
  'scorpion' | 'yeti' | 'monkey' | 'fish' | 'eagle' | 'turtle' | 'shell' |
  'skunk' | 'garbage' |
  'snowball' | 'coconut' |
  'boss_trash' | 'boss_scrap' | 'boss_pharaoh' | 'boss_bear' |
  'boss_ape' | 'boss_kraken' | 'boss_storm';

export interface Input {
  left: boolean; right: boolean; up: boolean; down: boolean;
  jump: boolean; run: boolean;
}
export interface Player {
  x: number; y: number; vx: number; vy: number;
  w: number; h: number; facing: Dir;
  power: PowerState; prevPower: PowerState;
  onGround: boolean; ducking: boolean;
  invTimer: number; hurtTimer: number; starTimer: number;
  dead: boolean; lives: number; coins: number; score: number;
  tailFloating: boolean; frame: number;
  onIce: boolean; inWater: boolean;
  sliding: boolean; onSlope: Tile | null;
  holdingShell: Entity | null;
}
export interface Entity {
  kind: 'enemy' | 'item' | 'coin' | 'laser' | 'popup' | 'fireball';
  subKind: EnemyKind | ItemKind | 'coin' | 'laser' | 'popup';
  x: number; y: number; vx: number; vy: number;
  w: number; h: number;
  facing: Dir; alive: boolean; hp: number;
  timer: number; frame: number;
  startY: number; startX: number;
  activateRange: number;
  shellMoving?: boolean;
  held?: boolean;
}
export interface WarpDef {
  enterX: number; enterY: number;
  exitX: number; exitY: number;
  type: 'underwater' | 'sky' | 'coins' | 'powerup' | 'backwards';
}
export interface Level {
  tiles: Tile[][]; rows: number; cols: number;
  entities: Entity[]; spawns: Array<[number, number]>;
  flagX: number;
  def: LevelDef;
  cloudTimers?: Map<string, number>;
  warps: WarpDef[];
  slopeHeights?: Map<string, number>;
}
export type LevelStyle = 'overground' | 'underground' | 'building' | 'water' | 'sky';
export interface LevelDef {
  name: string; world: number; level: number;
  bg: string; build: () => BuildResult;
  bossLevel: boolean;
  style: LevelStyle;
}
interface BuildResult {
  tiles: Tile[][]; entities: Entity[];
  spawns: Array<[number, number]>; flagX: number;
  warps: WarpDef[];
  style: LevelStyle;
}

// ── constructors ────────────────────────────────────────────────
export function newPlayer(spawnX: number, spawnY: number, _idx: number): Player {
  return {
    x: spawnX * T, y: spawnY * T, vx: 0, vy: 0,
    w: PW, h: PH_SMALL, facing: 'right',
    power: 'small', prevPower: 'small',
    onGround: false, ducking: false,
    invTimer: 0, hurtTimer: 0, starTimer: 0,
    dead: false, lives: _difficulty === 'easy' ? 7 : _difficulty === 'hard' ? 2 : 4, coins: 0, score: 0,
    tailFloating: false, frame: 0,
    onIce: false, inWater: false,
    sliding: false, onSlope: null,
    holdingShell: null,
  };
}

const ENEMY_DEFS: Record<string, { w: number; h: number; hp: number; speed: number; activateRange: number }> = {
  rat:          { w: 14, h: 12, hp: 1, speed: 2.0, activateRange: 999 },
  cat:          { w: 16, h: 14, hp: 2, speed: 2.5, activateRange: 999 },
  possum:       { w: 14, h: 12, hp: 1, speed: 1.5, activateRange: 999 },
  crow:         { w: 16, h: 12, hp: 1, speed: 2.5, activateRange: 999 },
  snake:        { w: 16, h: 6,  hp: 1, speed: 3.5, activateRange: 999 },
  bat:          { w: 14, h: 10, hp: 1, speed: 0,   activateRange: 6 },
  crab:         { w: 14, h: 12, hp: 1, speed: 1.8, activateRange: 999 },
  scorpion:     { w: 16, h: 10, hp: 1, speed: 2.0, activateRange: 5 },
  yeti:         { w: 20, h: 22, hp: 2, speed: 1.5, activateRange: 8 },
  monkey:       { w: 14, h: 14, hp: 1, speed: 0,   activateRange: 7 },
  fish:         { w: 12, h: 12, hp: 1, speed: 0,   activateRange: 999 },
  eagle:        { w: 18, h: 14, hp: 1, speed: 0,   activateRange: 7 },
  turtle:       { w: 18, h: 18, hp: 1, speed: 1.5, activateRange: 999 },
  shell:        { w: 16, h: 12, hp: 99, speed: 0,  activateRange: 999 },
  skunk:        { w: 16, h: 14, hp: 2, speed: 0,   activateRange: 8 },
  garbage:      { w: 10, h: 8,  hp: 1, speed: 4.0, activateRange: 999 },
  snowball:     { w: 8,  h: 8,  hp: 1, speed: 5.0, activateRange: 999 },
  coconut:      { w: 8,  h: 8,  hp: 1, speed: 4.0, activateRange: 999 },
  boss_trash:   { w: 28, h: 28, hp: 5, speed: 2.0, activateRange: 999 },
  boss_scrap:   { w: 30, h: 30, hp: 6, speed: 1.8, activateRange: 999 },
  boss_pharaoh: { w: 28, h: 32, hp: 6, speed: 2.2, activateRange: 999 },
  boss_bear:    { w: 32, h: 30, hp: 7, speed: 2.5, activateRange: 999 },
  boss_ape:     { w: 32, h: 32, hp: 7, speed: 2.0, activateRange: 999 },
  boss_kraken:  { w: 30, h: 34, hp: 8, speed: 1.5, activateRange: 999 },
  boss_storm:   { w: 28, h: 30, hp: 8, speed: 2.5, activateRange: 999 },
};

function spawnEnemy(kind: EnemyKind, tileX: number, tileY: number): Entity {
  const d = ENEMY_DEFS[kind] ?? ENEMY_DEFS.rat;
  return {
    kind: 'enemy', subKind: kind,
    x: tileX * T, y: tileY * T - d.h + T,
    vx: d.speed > 0 ? -d.speed * T : 0, vy: 0,
    w: d.w, h: d.h, facing: 'left', alive: true, hp: d.hp,
    timer: 0, frame: 0,
    startY: tileY * T - d.h + T, startX: tileX * T,
    activateRange: d.activateRange,
  };
}
function spawnItem(kind: ItemKind, px: number, py: number): Entity {
  return {
    kind: 'item', subKind: kind,
    x: px, y: py - T, vx: 1.5 * T, vy: -4 * T,
    w: 14, h: 14, facing: 'right', alive: true, hp: 1,
    timer: 0, frame: 0, startY: py, startX: px, activateRange: 999,
  };
}
function spawnCoin(tileX: number, tileY: number): Entity {
  return {
    kind: 'coin', subKind: 'coin',
    x: tileX * T + 2, y: tileY * T + 2,
    vx: 0, vy: 0, w: 10, h: 12,
    facing: 'right', alive: true, hp: 1,
    timer: 0, frame: 0, startY: tileY * T, startX: tileX * T, activateRange: 999,
  };
}
export function spawnLaser(px: number, py: number, dir: Dir): Entity {
  return {
    kind: 'laser', subKind: 'laser',
    x: px, y: py, vx: (dir === 'right' ? 1 : -1) * LASER_SPEED * T, vy: 0,
    w: 8, h: 4, facing: dir, alive: true, hp: 1,
    timer: 2, frame: 0, startY: py, startX: px, activateRange: 999,
  };
}
export function spawnScorePopup(x: number, y: number, score: number): Entity {
  return {
    kind: 'popup', subKind: 'popup',
    x, y, vx: 0, vy: -2 * T, w: 0, h: 0,
    facing: 'right', alive: true, hp: score,
    timer: 0.8, frame: 0, startY: y, startX: x, activateRange: 999,
  };
}

// ── world definitions ───────────────────────────────────────────
interface WorldDef {
  name: string; bg: string;
  enemies: EnemyKind[];
  boss: EnemyKind;
  friction: number;
  waterWorld: boolean;
  levelNames: string[];
  levelStyles: LevelStyle[];
}
const WORLD_DEFS: WorldDef[] = [
  { name: 'Suburban Streets', bg: 'suburb',
    enemies: ['rat', 'cat', 'possum'], boss: 'boss_trash', friction: 1, waterWorld: false,
    levelNames: ['Backyard Breakout','Sewer Tunnel','Sidewalk Sprint','Roof Runner','Park Pond','Alley Run','Suburb Scramble',"Trash King's Den"],
    levelStyles: ['overground','underground','overground','building','water','overground','sky','building'] },
  { name: 'The Junkyard', bg: 'junkyard',
    enemies: ['rat', 'crow', 'turtle'], boss: 'boss_scrap', friction: 1, waterWorld: false,
    levelNames: ['Scrap Alley','Rusty Drain','Metal Mountain','Wreck Warehouse','Toxic Stream','Gear Grind','Crane Sky',"Golem's Lair"],
    levelStyles: ['overground','underground','overground','building','water','overground','sky','building'] },
  { name: 'Scorching Desert', bg: 'desert',
    enemies: ['scorpion', 'snake', 'crow'], boss: 'boss_pharaoh', friction: 1, waterWorld: false,
    levelNames: ['Dune Dash','Pyramid Depths','Sandstorm','Desert Fortress','Oasis Crossing','Mirage Mile','Scorpion Sands',"Pharaoh's Tomb"],
    levelStyles: ['overground','underground','overground','building','water','overground','sky','underground'] },
  { name: 'Frozen Tundra', bg: 'frozen',
    enemies: ['yeti', 'bat', 'crow'], boss: 'boss_bear', friction: 0.3, waterWorld: false,
    levelNames: ['Ice Bridge','Crystal Cave','Snowdrift Sprint','Ice Castle','Frozen River','Blizzard Bluff','Aurora Sky',"Bear's Den"],
    levelStyles: ['overground','underground','overground','building','water','overground','sky','underground'] },
  { name: 'Deep Jungle', bg: 'jungle',
    enemies: ['monkey', 'snake', 'bat'], boss: 'boss_ape', friction: 1, waterWorld: false,
    levelNames: ['Vine Valley','Temple Crypt','Canopy Climb','Ancient Temple','River Run','Swamp Stomp','Treetop Sky',"Ape's Throne"],
    levelStyles: ['overground','underground','overground','building','water','overground','sky','building'] },
  { name: 'Sunken Reef', bg: 'ocean',
    enemies: ['fish', 'crab', 'bat'], boss: 'boss_kraken', friction: 1, waterWorld: true,
    levelNames: ['Coral Coast','Deep Trench','Kelp Forest','Shipwreck Hold','Current Cave','Pearl Path','Sky Reef',"Kraken's Lair"],
    levelStyles: ['overground','underground','water','building','water','overground','sky','underground'] },
  { name: 'Sky Kingdom', bg: 'sky',
    enemies: ['eagle', 'crow', 'bat'], boss: 'boss_storm', friction: 1, waterWorld: false,
    levelNames: ['Cloud Walk','Thunder Depths','Breeze Bridge','Wind Castle','Rain Falls','Rainbow Run','Star Stairs','Storm Throne'],
    levelStyles: ['sky','underground','sky','building','water','sky','sky','building'] },
];

// ── seeded rng ──────────────────────────────────────────────────
function seededRng(seed: number): () => number {
  let s = seed | 0;
  return () => { s = (s * 1664525 + 1013904223) | 0; return (s >>> 0) / 4294967296; };
}

// ── level generation helpers ────────────────────────────────────
function emptyGrid(cols: number, rows: number): Tile[][] {
  return Array.from({ length: rows }, () => new Array<Tile>(cols).fill(Tile.AIR));
}

// heightMap: ground surface row for each column (lower number = higher ground)
function fillGroundWithHills(
  grid: Tile[][], cols: number, rows: number,
  gaps: Array<[number, number]>, iceWorld: boolean,
  rand: () => number,
): number[] {
  const baseGround = rows - 3;
  const heightMap = new Array<number>(cols).fill(baseGround);

  // generate rolling hills using gentle random walk
  let h = 0;
  for (let x = 0; x < cols; x++) {
    // don't hill near start or end
    if (x > 8 && x < cols - 15) {
      const r = rand();
      if (r < 0.08 && h > -3) h--;       // go up
      else if (r < 0.16 && h < 2) h++;    // go down
      else if (r < 0.22) {                // plateau — hold for a few tiles
        // do nothing, stay at current height
      }
    } else {
      // ease back to baseline near edges
      if (h > 0) h--;
      else if (h < 0) h++;
    }

    let inGap = false;
    let nearGap = false;
    for (const [gx, gw] of gaps) {
      if (x >= gx && x < gx + gw) { inGap = true; break; }
      if (x >= gx - 2 && x < gx + gw + 2) { nearGap = true; }
    }
    if (nearGap) h = 0;
    if (inGap) { heightMap[x] = rows; continue; }

    const groundRow = baseGround + h;
    heightMap[x] = groundRow;

    if (groundRow >= 0 && groundRow < rows) {
      grid[groundRow][x] = iceWorld ? Tile.ICE : Tile.GRASS;
      for (let y = groundRow + 1; y < rows; y++) grid[y][x] = Tile.GROUND;
    }
  }

  // add slope tiles where height changes
  for (let x = 1; x < cols - 1; x++) {
    if (heightMap[x] === rows || heightMap[x - 1] === rows) continue;
    if (heightMap[x] < heightMap[x - 1]) {
      // going up (left to right)
      const slopeRow = heightMap[x - 1] - 1;
      if (slopeRow >= 0 && slopeRow < rows && grid[slopeRow][x] === Tile.AIR) {
        grid[slopeRow][x] = Tile.SLOPE_UP;
      }
    } else if (heightMap[x] > heightMap[x - 1]) {
      // going down (left to right)
      const slopeRow = heightMap[x] - 1;
      if (slopeRow >= 0 && slopeRow < rows && grid[slopeRow][x] === Tile.AIR) {
        grid[slopeRow][x] = Tile.SLOPE_DOWN;
      }
    }
  }

  return heightMap;
}

function placeRow(grid: Tile[][], x: number, y: number, len: number, tile: Tile) {
  for (let i = 0; i < len; i++) {
    if (x + i >= 0 && x + i < grid[0].length && y >= 0 && y < grid.length) grid[y][x + i] = tile;
  }
}
function placePipe(grid: Tile[][], x: number, groundRow: number, h: number) {
  for (let dy = 0; dy < h; dy++) {
    const r = groundRow - 1 - dy;
    if (r < 0) break;
    if (dy === h - 1) {
      if (x < grid[0].length) grid[r][x] = Tile.PIPE_TL;
      if (x + 1 < grid[0].length) grid[r][x + 1] = Tile.PIPE_TR;
    } else {
      if (x < grid[0].length) grid[r][x] = Tile.PIPE_L;
      if (x + 1 < grid[0].length) grid[r][x + 1] = Tile.PIPE_R;
    }
  }
}
function placeWarpPipe(grid: Tile[][], x: number, groundRow: number, h: number) {
  for (let dy = 0; dy < h; dy++) {
    const r = groundRow - 1 - dy;
    if (r < 0) break;
    if (dy === h - 1) {
      if (x < grid[0].length) grid[r][x] = Tile.WARP_PIPE_TL;
      if (x + 1 < grid[0].length) grid[r][x + 1] = Tile.WARP_PIPE_TR;
    } else {
      if (x < grid[0].length) grid[r][x] = Tile.PIPE_L;
      if (x + 1 < grid[0].length) grid[r][x + 1] = Tile.PIPE_R;
    }
  }
}

// all enemy kinds available across worlds for ? block surprises
const ALL_ENEMIES: EnemyKind[] = ['rat', 'cat', 'possum', 'crow', 'snake', 'bat', 'crab', 'scorpion', 'turtle'];

// ── procedural level generator ──────────────────────────────────
function generateLevel(worldIdx: number, levelIdx: number): BuildResult {
  const wd = WORLD_DEFS[worldIdx];
  const seed = worldIdx * 10000 + levelIdx * 137 + 42;
  const rand = seededRng(seed);
  const diff = worldIdx * 0.5 + levelIdx * 0.4;
  const isBoss = levelIdx === 7;

  // difficulty multipliers: easy = very few enemies + lots of coins, medium = moderate, hard = lots of enemies + fewer coins
  const dm = _difficulty === 'easy' ? 0.3 : _difficulty === 'hard' ? 1.5 : 0.7;
  const coinMul = _difficulty === 'easy' ? 1.8 : _difficulty === 'hard' ? 0.6 : 1.2;

  const W = isBoss ? 110 : 180 + Math.floor(rand() * 60);
  const grid = emptyGrid(W, LEVEL_ROWS);
  const ents: Entity[] = [];
  const warps: WarpDef[] = [];

  // generate gaps
  const gaps: Array<[number, number]> = [];
  if (!isBoss) {
    let gx = 16 + Math.floor(rand() * 8);
    while (gx < W - 25) {
      const maxGap = Math.min(4, 2 + Math.floor(diff * 0.5));
      const gw = 2 + Math.floor(rand() * maxGap);
      gaps.push([gx, gw]);
      gx += gw + 8 + Math.floor(rand() * 10);
    }
  }

  // fill ground with hills
  const heightMap = fillGroundWithHills(grid, W, LEVEL_ROWS, gaps, wd.friction < 0.5, rand);

  // helper to get surface row at a given x
  const groundAt = (x: number) => x >= 0 && x < W ? heightMap[x] : LEVEL_ROWS - 3;

  if (wd.waterWorld) {
    for (const [gx, gw] of gaps) {
      for (let x = gx; x < gx + gw; x++) {
        for (let y = LEVEL_ROWS - 3; y < LEVEL_ROWS; y++) {
          if (x >= 0 && x < W) grid[y][x] = Tile.WATER;
        }
      }
    }
  }

  // coin arcs over gaps
  for (const [gx, gw] of gaps) {
    if (rand() < 0.5 - coinMul * 0.15) continue;
    const arcH = 3 + Math.floor(rand() * 2);
    const gRow = LEVEL_ROWS - 3;
    for (let i = 0; i < gw; i += 2) {
      const coinY = gRow - arcH - Math.floor(Math.sin(Math.PI * i / Math.max(gw - 1, 1)) * 2);
      ents.push(spawnCoin(gx + i, coinY));
    }
  }

  // ── place sections ──
  let cursor = 10;
  let prevSection = '';
  let warpCount = 0;
  const maxWarps = isBoss ? 0 : 2 + Math.floor(rand() * 2);

  while (cursor < W - (isBoss ? 55 : 25)) {
    const roll = rand();
    let section: string;
    if (roll < 0.14 && prevSection !== 'gauntlet') section = 'gauntlet';
    else if (roll < 0.28) section = 'bricks';
    else if (roll < 0.40) section = 'platforms';
    else if (roll < 0.50) section = 'pipe';
    else if (roll < 0.58) section = 'staircase';
    else if (roll < 0.62) section = 'powerup';
    else if (roll < 0.70 && warpCount < maxWarps) section = 'warp';
    else if (roll < 0.80) section = 'enemy_mix';
    else section = 'flat';

    let used = 0;
    const gr = groundAt(cursor);
    switch (section) {
      case 'bricks': {
        const len = 3 + Math.floor(rand() * 5);
        // find the highest ground across the whole row span to avoid blocks in terrain
        let minGr = gr;
        for (let i = 0; i < len && cursor + i < W; i++) {
          const g = groundAt(cursor + i);
          if (g < minGr) minGr = g;
        }
        const h = Math.max(4, 4 + Math.floor(rand() * 3));
        const r = minGr - h;
        if (r > 0 && r < minGr - 3) {
          placeRow(grid, cursor, r, len, Tile.BRICK);
          let specialPlaced = false;
          for (let i = 0; i < len; i++) {
            if (rand() < 0.2 && !specialPlaced) {
              grid[r][cursor + i] = Tile.QUESTION;
              specialPlaced = true;
            } else if (rand() < 0.1 && specialPlaced) {
              grid[r][cursor + i] = Tile.QUESTION;
            }
          }
        }
        // place enemy under bricks sometimes
        if (rand() < (0.5 + diff * 0.05) * dm) {
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + Math.floor(len / 2), gr - 1));
        }
        used = len + 2;
        break;
      }
      case 'platforms': {
        const count = 2 + Math.floor(rand() * 3);
        let px = cursor;
        for (let i = 0; i < count; i++) {
          const h = 3 + Math.floor(rand() * 4);
          const len = 3 + Math.floor(rand() * 3);
          const tile = wd.bg === 'sky' ? Tile.CLOUD : Tile.PLATFORM;
          const r = gr - h;
          if (r > 0) placeRow(grid, px, r, len, tile);
          if (rand() < 0.4 * coinMul) for (let ci = 0; ci < len; ci += 2) ents.push(spawnCoin(px + ci, r - 1));
          // sometimes enemy on platform
          if (rand() < 0.35 * dm) {
            const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
            ents.push(spawnEnemy(ek, px + 1, r - 1));
          }
          px += len + 2 + Math.floor(rand() * 2);
        }
        used = px - cursor;
        break;
      }
      case 'pipe': {
        const h = 2;
        if (cursor + 2 < W) placePipe(grid, cursor, gr, h);
        if (rand() < (0.35 + diff * 0.05) * dm) {
          const skunkRow = gr - 1 - h;
          if (skunkRow >= 0) ents.push(spawnEnemy('skunk', cursor, skunkRow));
        } else if (rand() < (0.5 + diff * 0.05) * dm) {
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + 3, gr - 1));
        }
        used = 5;
        break;
      }
      case 'warp': {
        const h = 2;
        if (cursor + 2 < W) {
          placeWarpPipe(grid, cursor, gr, h);
          if (rand() < 0.3 * dm) {
            const skunkRow = gr - 1 - h;
            if (skunkRow >= 0) ents.push(spawnEnemy('skunk', cursor, skunkRow));
          }

          // decide warp type
          const warpTypes: WarpDef['type'][] = ['underwater', 'sky', 'coins', 'powerup', 'backwards'];
          const wt = warpTypes[Math.floor(rand() * warpTypes.length)];

          // build bonus room: a hidden area later in the level grid
          const bonusStart = W - 40 + warpCount * 15;
          const bonusLen = 14;
          const bonusRow = 3;

          // clear and build bonus room
          for (let bx = bonusStart; bx < bonusStart + bonusLen && bx < W; bx++) {
            for (let by = bonusRow; by < LEVEL_ROWS; by++) {
              if (by >= 0 && bx < W) grid[by][bx] = Tile.AIR;
            }
            // floor
            if (bx < W) {
              const floorRow = LEVEL_ROWS - 2;
              grid[floorRow][bx] = wt === 'underwater' ? Tile.WATER : Tile.STONE;
              grid[floorRow + 1][bx] = Tile.GROUND;
            }
            // ceiling
            if (bx < W && bonusRow - 1 >= 0) grid[bonusRow - 1][bx] = Tile.STONE;
            // walls
            if (bx === bonusStart && bx < W) for (let by = bonusRow; by < LEVEL_ROWS - 1; by++) grid[by][bx] = Tile.STONE;
            if (bx === bonusStart + bonusLen - 1 && bx < W) for (let by = bonusRow; by < LEVEL_ROWS - 1; by++) grid[by][bx] = Tile.STONE;
          }

          const exitRow = LEVEL_ROWS - 3;
          // fill bonus room with goodies
          switch (wt) {
            case 'coins':
              for (let i = 2; i < bonusLen - 2; i++) {
                ents.push(spawnCoin(bonusStart + i, exitRow - 1));
                if (rand() < 0.5) ents.push(spawnCoin(bonusStart + i, exitRow - 3));
              }
              break;
            case 'powerup':
              if (bonusStart + 5 < W) grid[exitRow - 2][bonusStart + 5] = Tile.POWERUP_BOX;
              if (bonusStart + 7 < W) grid[exitRow - 2][bonusStart + 7] = Tile.POWERUP_BOX;
              for (let i = 3; i < bonusLen - 3; i++) ents.push(spawnCoin(bonusStart + i, exitRow - 1));
              break;
            case 'underwater':
              for (let bx = bonusStart + 1; bx < bonusStart + bonusLen - 1 && bx < W; bx++) {
                for (let by = bonusRow + 1; by < LEVEL_ROWS - 2; by++) grid[by][bx] = Tile.WATER;
              }
              for (let i = 2; i < bonusLen - 2; i++) ents.push(spawnCoin(bonusStart + i, exitRow - 2));
              break;
            case 'sky':
              for (let i = 2; i < bonusLen - 2; i += 2) {
                placeRow(grid, bonusStart + i, exitRow - 2, 2, Tile.CLOUD);
                ents.push(spawnCoin(bonusStart + i, exitRow - 3));
              }
              break;
            case 'backwards':
              for (let i = 2; i < bonusLen - 2; i++) ents.push(spawnCoin(bonusStart + i, exitRow - 1));
              break;
          }

          // place exit pipe in bonus room (leave 3 tiles of clearance to walls)
          const exitPipeX = bonusStart + bonusLen - 5;
          if (exitPipeX < W) {
            placeWarpPipe(grid, exitPipeX, LEVEL_ROWS - 2, 2);
          }

          // determine exit position (after the entrance, or backwards)
          let exitX: number;
          if (wt === 'backwards') {
            exitX = Math.max(5, cursor - 20 - Math.floor(rand() * 15));
          } else {
            exitX = Math.min(W - 20, cursor + 15 + Math.floor(rand() * 20));
          }

          warps.push({
            enterX: cursor * T, enterY: (gr - h) * T,
            exitX: (bonusStart + 2) * T, exitY: (LEVEL_ROWS - 3) * T,
            type: wt,
          });
          // return warp from bonus room back to main level
          warps.push({
            enterX: exitPipeX * T, enterY: (LEVEL_ROWS - 4) * T,
            exitX: exitX * T, exitY: (groundAt(exitX) - 1) * T,
            type: wt,
          });

          warpCount++;
        }
        used = 5;
        break;
      }
      case 'staircase': {
        const steps = 3 + Math.floor(rand() * 4);
        const up = rand() < 0.5;
        for (let i = 0; i < steps; i++) {
          const col = up ? i : steps - 1 - i;
          for (let j = 0; j <= col; j++) {
            const r = gr - 1 - j;
            const c = cursor + i;
            if (r >= 0 && c < W) grid[r][c] = Tile.STONE;
          }
        }
        // enemy on top of staircase
        if (rand() < 0.4 * dm) {
          const topStep = up ? steps - 1 : 0;
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + topStep, gr - steps - 1));
        }
        used = steps + 2;
        break;
      }
      case 'gauntlet': {
        const count = Math.max(1, Math.floor((3 + Math.floor(rand() * (2 + diff * 0.5))) * dm));
        for (let i = 0; i < count; i++) {
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + i * 3, gr - 1));
        }
        used = count * 3 + 2;
        break;
      }
      case 'enemy_mix': {
        const count = Math.max(1, Math.floor((2 + Math.floor(rand() * 3)) * dm));
        const mixEnemies = [...wd.enemies];
        // add one or two from other worlds
        const bonus = ALL_ENEMIES[Math.floor(rand() * ALL_ENEMIES.length)];
        if (!mixEnemies.includes(bonus)) mixEnemies.push(bonus);
        for (let i = 0; i < count; i++) {
          const ek = mixEnemies[Math.floor(rand() * mixEnemies.length)];
          ents.push(spawnEnemy(ek, cursor + i * 4, gr - 1));
        }
        // add turtle sometimes for shell mechanic
        if (rand() < 0.3) {
          ents.push(spawnEnemy('turtle', cursor + count * 4 + 2, gr - 1));
        }
        used = count * 4 + 4;
        break;
      }
      case 'powerup': {
        const len = 3 + Math.floor(rand() * 3);
        let minGr2 = gr;
        for (let i = 0; i < len && cursor + i < W; i++) {
          const g = groundAt(cursor + i);
          if (g < minGr2) minGr2 = g;
        }
        const r = minGr2 - Math.max(5, 4);
        if (r > 0 && r < minGr2 - 3) {
          for (let i = 0; i < len; i++) {
            if (cursor + i < W) grid[r][cursor + i] = Tile.BRICK;
          }
          // one ! block in the middle, maybe one ? on the side
          const mid = Math.floor(len / 2);
          if (cursor + mid < W) grid[r][cursor + mid] = Tile.POWERUP_BOX;
          if (len > 3 && rand() < 0.4) {
            const qx = mid + (rand() < 0.5 ? -2 : 2);
            if (qx >= 0 && qx < len && cursor + qx < W) grid[r][cursor + qx] = Tile.QUESTION;
          }
        }
        // guard with enemies
        if (rand() < 0.5 * dm) {
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + 1, gr - 1));
        }
        used = len + 2;
        break;
      }
      default: {
        used = 5 + Math.floor(rand() * 5);
        if (rand() < 0.6 * dm) {
          const ek = wd.enemies[Math.floor(rand() * wd.enemies.length)];
          ents.push(spawnEnemy(ek, cursor + Math.floor(used / 2), gr - 1));
          // second enemy sometimes
          if (rand() < (0.3 + diff * 0.05) * dm) {
            const ek2 = wd.enemies[Math.floor(rand() * wd.enemies.length)];
            ents.push(spawnEnemy(ek2, cursor + Math.floor(used / 2) + 3, gr - 1));
          }
        } else if (rand() < 0.4 * coinMul) {
          ents.push(spawnCoin(cursor + 2, gr - 2));
        }
      }
    }
    prevSection = section;
    cursor += Math.max(used, 4);
  }

  // boss arena
  if (isBoss) {
    const ax = W - 55;
    const bGr = groundAt(ax + 20);
    for (let r = 2; r < bGr; r++) {
      if (ax >= 0 && ax < W) grid[r][ax] = Tile.STONE;
      if (ax + 42 < W) grid[r][ax + 42] = Tile.STONE;
    }
    placeRow(grid, ax + 5, 8, 5, Tile.PLATFORM);
    placeRow(grid, ax + 18, 6, 6, Tile.PLATFORM);
    placeRow(grid, ax + 32, 8, 5, Tile.PLATFORM);
    if (ax + 12 < W) grid[9][ax + 12] = Tile.POWERUP_BOX;
    if (ax + 28 < W) grid[9][ax + 28] = Tile.POWERUP_BOX;
    ents.push(spawnEnemy(wd.boss, ax + 22, bGr - 1));
    ents.push(spawnEnemy(wd.enemies[0], ax + 8, bGr - 1));
    ents.push(spawnEnemy(wd.enemies[0], ax + 34, bGr - 1));
    ents.push(spawnEnemy(wd.enemies[1 % wd.enemies.length], ax + 15, bGr - 1));
  }

  // scatter extra enemies (more than before)
  const extra = Math.floor(4 + diff * 1.8);
  for (let i = 0; i < extra; i++) {
    const ex = 15 + Math.floor(rand() * (W - 40));
    const gr2 = groundAt(ex);
    if (ex < W && gr2 < LEVEL_ROWS) {
      const ek = rand() < 0.15 ? ALL_ENEMIES[Math.floor(rand() * ALL_ENEMIES.length)]
        : wd.enemies[Math.floor(rand() * wd.enemies.length)];
      let dup = false;
      for (const ent of ents) if (Math.abs(ent.x - ex * T) < T * 3) { dup = true; break; }
      if (!dup) ents.push(spawnEnemy(ek, ex, gr2 - 1));
    }
  }

  // add turtles scattered through every level (for shell mechanic)
  const turtleCount = 1 + Math.floor(rand() * 3);
  for (let i = 0; i < turtleCount; i++) {
    const tx = 20 + Math.floor(rand() * (W - 50));
    const tgr = groundAt(tx);
    if (tgr < LEVEL_ROWS) {
      let dup = false;
      for (const ent of ents) if (Math.abs(ent.x - tx * T) < T * 3) { dup = true; break; }
      if (!dup) ents.push(spawnEnemy('turtle', tx, tgr - 1));
    }
  }

  // ── level style modifications ─────────────────────────────────
  const style = wd.levelStyles[levelIdx];
  if (style === 'underground' || style === 'building') {
    // add ceiling across the whole level
    const ceilRow = style === 'underground' ? 1 : 2;
    for (let cx = 0; cx < W; cx++) {
      for (let cy = 0; cy <= ceilRow; cy++) {
        grid[cy][cx] = style === 'underground' ? Tile.STONE : Tile.BRICK;
      }
    }
    // underground: add stalactite-like stone pillars from ceiling
    if (style === 'underground') {
      for (let cx = 8; cx < W - 10; cx++) {
        if (rand() < 0.03) {
          const pLen = 1 + Math.floor(rand() * 2);
          for (let py = ceilRow + 1; py <= ceilRow + pLen; py++) {
            if (grid[py][cx] === Tile.AIR) grid[py][cx] = Tile.STONE;
          }
        }
      }
    }
    // building: add windows (decorative stone) on back wall at intervals
    if (style === 'building') {
      for (let cx = 10; cx < W - 10; cx += 6 + Math.floor(rand() * 4)) {
        const gy = groundAt(cx);
        const wy = Math.max(ceilRow + 2, gy - 4);
        if (wy + 2 < gy && cx < W) {
          grid[wy][cx] = Tile.STONE;
          grid[wy + 1][cx] = Tile.STONE;
        }
      }
    }
  }
  if (style === 'water') {
    // add water crossings: fill some gaps with water and add shallow ponds
    for (const [gx, gw] of gaps) {
      for (let wx = gx; wx < gx + gw && wx < W; wx++) {
        for (let wy = LEVEL_ROWS - 3; wy < LEVEL_ROWS; wy++) {
          if (wx >= 0 && wx < W) grid[wy][wx] = Tile.WATER;
        }
      }
    }
    // add ponds between gaps
    let pondX = 20 + Math.floor(rand() * 15);
    while (pondX < W - 20) {
      if (rand() < 0.35) {
        const pw = 4 + Math.floor(rand() * 6);
        let inGap = false;
        for (const [gx, gw] of gaps) if (pondX >= gx - 2 && pondX < gx + gw + 2) { inGap = true; break; }
        if (!inGap) {
          for (let wx = pondX; wx < pondX + pw && wx < W; wx++) {
            const gy = groundAt(wx);
            if (gy < LEVEL_ROWS && gy > 0) {
              grid[gy][wx] = Tile.WATER;
              grid[gy - 1][wx] = Tile.WATER;
            }
          }
        }
      }
      pondX += 15 + Math.floor(rand() * 20);
    }
  }
  if (style === 'sky') {
    // remove most ground, replace with cloud platforms
    for (let cx = 8; cx < W - 12; cx++) {
      let inGap = false;
      for (const [gx, gw] of gaps) if (cx >= gx && cx < gx + gw) { inGap = true; break; }
      if (!inGap && rand() < 0.4) {
        // remove ground, leave air
        for (let cy = 0; cy < LEVEL_ROWS; cy++) {
          if (grid[cy][cx] === Tile.GRASS || grid[cy][cx] === Tile.ICE) grid[cy][cx] = Tile.AIR;
          if (grid[cy][cx] === Tile.GROUND) grid[cy][cx] = Tile.AIR;
        }
      }
    }
    // add cloud platforms at various heights
    let cpx = 5;
    while (cpx < W - 15) {
      const cw = 3 + Math.floor(rand() * 4);
      const cy = 5 + Math.floor(rand() * 6);
      for (let ci = 0; ci < cw && cpx + ci < W; ci++) {
        if (grid[cy][cpx + ci] === Tile.AIR) grid[cy][cpx + ci] = Tile.CLOUD;
      }
      cpx += cw + 2 + Math.floor(rand() * 5);
    }
  }

  // ensure at least 4 tiles of solid ground before every gap (runway for jumps)
  for (const [gx, gw] of gaps) {
    for (let rx = Math.max(0, gx - 4); rx < gx; rx++) {
      const gr = heightMap[rx];
      if (gr >= LEVEL_ROWS || gr < 0) {
        // fill in missing ground
        const baseGr = LEVEL_ROWS - 3;
        heightMap[rx] = baseGr;
        grid[baseGr][rx] = wd.friction < 0.5 ? Tile.ICE : Tile.GRASS;
        for (let y = baseGr + 1; y < LEVEL_ROWS; y++) grid[y][rx] = Tile.GROUND;
      }
      // clear obstructions above ground level (pipes, bricks blocking the runway)
      for (let y = Math.max(0, heightMap[rx] - 3); y < heightMap[rx]; y++) {
        const t = grid[y][rx];
        if (t === Tile.PIPE_L || t === Tile.PIPE_R || t === Tile.WARP_PIPE_TL || t === Tile.WARP_PIPE_TR) {
          grid[y][rx] = Tile.AIR;
        }
      }
    }
  }

  // ── reachability validation: ensure no enclosed traps between spawn and flag ──
  // Walk column-by-column and verify there's always a clear horizontal path.
  // A column is "passable" if there's at least a 2-tile-high air gap above ground.
  // If blocked, punch through the obstruction.
  {
    const flagCol = W - 12;
    for (let x = 4; x < flagCol; x++) {
      const gr2 = heightMap[x];
      if (gr2 >= LEVEL_ROWS) continue; // gap in ground, passable by jumping
      // find lowest clear row above ground where player can walk (need 2 tiles clear)
      let passable = false;
      for (let y = Math.max(0, gr2 - 6); y <= gr2 - 1; y++) {
        if (y + 1 < LEVEL_ROWS &&
            !isSolid(grid[y][x]) && !isSolid(grid[y + 1][x]) &&
            !isSolid(grid[y][x]) && !isSolid(grid[Math.max(0, y - 1)][x])) {
          passable = true;
          break;
        }
      }
      if (!passable && gr2 > 2 && gr2 < LEVEL_ROWS) {
        // column is blocked — clear 3 tiles above ground level to open a path
        for (let y = gr2 - 3; y < gr2; y++) {
          if (y >= 0 && y < LEVEL_ROWS) {
            const t = grid[y][x];
            if (isSolid(t) && t !== Tile.GRASS && t !== Tile.ICE && t !== Tile.GROUND) {
              grid[y][x] = Tile.AIR;
            }
          }
        }
        // also remove any entities that were placed inside the now-cleared area
        for (let ei = ents.length - 1; ei >= 0; ei--) {
          const e = ents[ei];
          const etx = Math.floor(e.x / T);
          if (etx === x) {
            const ety = Math.floor(e.y / T);
            if (ety >= gr2 - 3 && ety < gr2) ents.splice(ei, 1);
          }
        }
      }
    }

    // Also ensure the 8 columns before the flag are completely clear above ground
    // (no pipes, bricks, or stone that could box the player in near the goal)
    for (let x = Math.max(0, flagCol - 8); x < flagCol; x++) {
      const gr2 = heightMap[x];
      if (gr2 >= LEVEL_ROWS) continue;
      for (let y = Math.max(0, gr2 - 5); y < gr2; y++) {
        const t = grid[y][x];
        if (t === Tile.PIPE_TL || t === Tile.PIPE_TR || t === Tile.PIPE_L || t === Tile.PIPE_R ||
            t === Tile.WARP_PIPE_TL || t === Tile.WARP_PIPE_TR ||
            t === Tile.BRICK || t === Tile.STONE) {
          grid[y][x] = Tile.AIR;
        }
      }
    }
  }

  // flag and castle
  const flagX = W - 12;
  const fgr = groundAt(flagX);
  for (let r = 3; r < fgr; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;
  for (let cx = flagX + 3; cx < Math.min(flagX + 8, W); cx++) {
    for (let cy = 5; cy < fgr; cy++) grid[cy][cx] = Tile.CASTLE_WALL;
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  return { tiles: grid, entities: ents, spawns: [[3, groundAt(3) - 1]], flagX, warps, style: wd.levelStyles[levelIdx] };
}

// ── build WORLDS / ALL_LEVELS ───────────────────────────────────
export const WORLDS: Array<{ name: string; levels: LevelDef[] }> =
  WORLD_DEFS.map((wd, wi) => ({
    name: wd.name,
    levels: Array.from({ length: 8 }, (_, li) => ({
      name: `${wi + 1}-${li + 1}  ${wd.levelNames[li]}`,
      world: wi + 1,
      level: li + 1,
      bg: wd.bg,
      build: () => generateLevel(wi, li),
      bossLevel: li === 7,
      style: wd.levelStyles[li],
    })),
  }));

export const ALL_LEVELS: LevelDef[] = WORLDS.flatMap(w => w.levels);

export function buildLevel(def: LevelDef): Level {
  const b = def.build();
  return {
    tiles: b.tiles, rows: LEVEL_ROWS, cols: b.tiles[0].length,
    entities: b.entities, spawns: b.spawns, flagX: b.flagX,
    def, cloudTimers: new Map(), warps: b.warps ?? [],
  };
}

// ── difficulty ──────────────────────────────────────────────────
export type Difficulty = 'easy' | 'medium' | 'hard';
let _difficulty: Difficulty = 'medium';
export function setDifficulty(d: Difficulty) { _difficulty = d; }
export function getDifficulty(): Difficulty { return _difficulty; }

// ── multiplayer ─────────────────────────────────────────────────
export const PLAYER_COLORS = ['#7a8a9a', '#a07050', '#5888b0', '#b0a060'];
export const PLAYER_NAMES = ['Bandit', 'Rascal', 'Patches', 'Stripe'];

// ── character roster ────────────────────────────────────────────
export interface CharacterDef {
  id: string;
  name: string;
  color: string;
  accent: string;
  desc: string;
}
export const CHARACTERS: CharacterDef[] = [
  { id: 'bandit',  name: 'Bandit',  color: '#7a8a9a', accent: '#556070', desc: 'The classic grey raccoon — quick and balanced' },
  { id: 'rascal',  name: 'Rascal',  color: '#a07050', accent: '#7a5030', desc: 'Brown and bold — a little wild and reckless' },
  { id: 'patches', name: 'Patches', color: '#5888b0', accent: '#3a6888', desc: 'Cool blue coat — calm under pressure' },
  { id: 'stripe',  name: 'Stripe',  color: '#b0a060', accent: '#8a7a40', desc: 'Golden fur with extra-long tail stripes' },
  { id: 'rosie',   name: 'Rosie',   color: '#d07888', accent: '#a85868', desc: 'Pink and fierce — fastest runner of the crew' },
  { id: 'luna',    name: 'Luna',    color: '#8878b8', accent: '#6858a0', desc: 'Purple night owl — sees best in the dark' },
  { id: 'ember',   name: 'Ember',   color: '#d07040', accent: '#a85020', desc: 'Fiery orange — leaves sparks when she slides' },
  { id: 'frost',   name: 'Frost',   color: '#88c0d0', accent: '#5898a8', desc: 'Icy white-blue — right at home in the tundra' },
];

// ── collision helpers ───────────────────────────────────────────
export function tileAt(level: Level, tx: number, ty: number): Tile {
  if (tx < 0 || tx >= level.cols || ty < 0 || ty >= level.rows) return Tile.AIR;
  return level.tiles[ty][tx];
}
function tileAtPx(level: Level, px: number, py: number): Tile {
  return tileAt(level, Math.floor(px / T), Math.floor(py / T));
}

function resolveX(p: { x: number; y: number; w: number; h: number; vx: number }, level: Level, dt: number): void {
  p.x += p.vx * dt;
  const left = Math.floor(p.x / T);
  const right = Math.floor((p.x + p.w - 1) / T);
  const top = Math.floor(p.y / T);
  const bot = Math.floor((p.y + p.h - 1) / T);
  for (let ty = top; ty <= bot; ty++) {
    if (isSolid(tileAt(level, left, ty)) && p.vx < 0) { p.x = (left + 1) * T; p.vx = 0; }
    if (isSolid(tileAt(level, right, ty)) && p.vx > 0) { p.x = right * T - p.w; p.vx = 0; }
  }
  if (p.x < 0) { p.x = 0; p.vx = 0; }
  if (p.x + p.w > level.cols * T) { p.x = level.cols * T - p.w; p.vx = 0; }
}
function resolveY(p: { x: number; y: number; w: number; h: number; vy: number }, level: Level, dt: number): boolean {
  p.y += p.vy * dt;
  const left = Math.floor(p.x / T);
  const right = Math.floor((p.x + p.w - 1) / T);
  const top = Math.floor(p.y / T);
  const bot = Math.floor((p.y + p.h - 1) / T);
  let landed = false;
  for (let tx = left; tx <= right; tx++) {
    if (isSolid(tileAt(level, tx, top)) && p.vy < 0) { p.y = (top + 1) * T; p.vy = 0; }
    if (isSolid(tileAt(level, tx, bot)) && p.vy > 0) { p.y = bot * T - p.h; p.vy = 0; landed = true; }
    const pt = tileAt(level, tx, bot);
    if (isPlatform(pt) && p.vy > 0) {
      const platTop = bot * T;
      if (p.y + p.h - p.vy * dt <= platTop + 2) { p.y = platTop - p.h; p.vy = 0; landed = true; }
    }
    // slope collision
    const st = tileAt(level, tx, bot);
    if (isSlope(st) && p.vy >= 0) {
      const sx = p.x + p.w / 2 - tx * T;
      const frac = Math.max(0, Math.min(1, sx / T));
      const slopeY = st === Tile.SLOPE_UP
        ? tx * T + T * (1 - frac)  // high on right, low on left
        : tx * T + T * frac;        // high on left, low on right
      const slopeTop = bot * T + slopeY - tx * T;
      if (p.y + p.h > slopeTop) {
        p.y = slopeTop - p.h;
        if (p.vy > 0) p.vy = 0;
        landed = true;
      }
    }
  }
  return landed;
}

// ── step player ─────────────────────────────────────────────────
export function stepPlayer(p: Player, input: Input, level: Level, dt: number): { hitBlocks: Array<[number, number]>; reachedFlag: boolean; warp: WarpDef | null } {
  if (p.dead) return { hitBlocks: [], reachedFlag: false, warp: null };

  const hitBlocks: Array<[number, number]> = [];
  p.frame += dt;
  if (p.invTimer > 0) p.invTimer -= dt;
  if (p.hurtTimer > 0) p.hurtTimer -= dt;
  if (p.starTimer > 0) p.starTimer -= dt;

  // detect surface type
  const footTx = Math.floor((p.x + p.w / 2) / T);
  const footTy = Math.floor((p.y + p.h + 1) / T);
  const footTile = tileAt(level, footTx, footTy);
  p.onIce = footTile === Tile.ICE;
  p.inWater = tileAtPx(level, p.x + p.w / 2, p.y + p.h / 2) === Tile.WATER;

  const frictionMul = p.onIce ? 0.3 : 1;
  const gravMul = p.inWater ? 0.35 : 1;
  const maxFall = p.inWater ? 4 * T : FALL_MAX * T;

  // detect slope under feet
  const slopeTx = Math.floor((p.x + p.w / 2) / T);
  const slopeTy = Math.floor((p.y + p.h) / T);
  const slopeTile = tileAt(level, slopeTx, slopeTy);
  const slopeBelow = isSlope(slopeTile) ? slopeTile : (isSlope(tileAt(level, slopeTx, slopeTy - 1)) ? tileAt(level, slopeTx, slopeTy - 1) : null);
  p.onSlope = slopeBelow;

  // slope physics modifiers
  const goingUphill = (slopeBelow === Tile.SLOPE_UP && p.vx > 0) || (slopeBelow === Tile.SLOPE_DOWN && p.vx < 0);
  const goingDownhill = (slopeBelow === Tile.SLOPE_UP && p.vx < 0) || (slopeBelow === Tile.SLOPE_DOWN && p.vx > 0);
  const slopeMul = goingUphill ? 0.65 : goingDownhill ? 1.3 : 1;

  // sliding: press down while moving on ground (downhill or flat)
  if (input.down && p.onGround && Math.abs(p.vx) > 1.5 * T) {
    p.sliding = true;
  } else if (!input.down || !p.onGround || Math.abs(p.vx) < 0.3 * T) {
    p.sliding = false;
  }

  // ducking
  const ph = powerHeight(p.power);
  if (p.sliding) {
    p.ducking = true; p.h = PH_SMALL;
    if (goingDownhill && slopeBelow) {
      // accelerate downhill when sliding on slopes
      const slideDir = slopeBelow === Tile.SLOPE_UP ? -1 : 1;
      p.vx += slideDir * 20 * T * dt;
      const slideMax = RUN_MAX * T * 1.4;
      if (Math.abs(p.vx) > slideMax) p.vx = Math.sign(p.vx) * slideMax;
    } else {
      // flat ground slide — decelerate gradually
      p.vx *= (1 - 1.5 * dt);
    }
  } else if (input.down && p.onGround) {
    p.ducking = true;
    p.h = p.power === 'small' ? PH_SMALL : PH_SMALL;
  } else if (p.ducking) {
    p.ducking = false; p.h = ph; p.y -= (ph - PH_SMALL);
  } else {
    p.h = ph;
  }

  // horizontal
  const maxV = (input.run ? RUN_MAX : WALK_MAX) * T * slopeMul;
  if (!p.sliding) {
    if (input.left || input.right) {
      const dir = input.right ? 1 : -1;
      p.facing = dir > 0 ? 'right' : 'left';
      const accel = (p.onGround ? GROUND_ACCEL : AIR_ACCEL) * T * frictionMul * slopeMul;
      if (Math.sign(p.vx) === -dir && p.onGround) {
        p.vx += dir * SKID_DECEL * T * dt * frictionMul;
      } else {
        p.vx += dir * accel * dt;
      }
      if (Math.abs(p.vx) > maxV) p.vx = Math.sign(p.vx) * maxV;
    } else if (p.onGround) {
      const decel = GROUND_DECEL * T * frictionMul * dt;
      if (Math.abs(p.vx) < decel) p.vx = 0;
      else p.vx -= Math.sign(p.vx) * decel;
    }
  }

  // swimming
  if (p.inWater && input.jump) p.vy = -5 * T;

  // jump (with speed-dependent boost)
  if (input.jump && p.onGround && !p.inWater) {
    const speedRatio = Math.abs(p.vx) / (RUN_MAX * T);
    const jumpBoost = 1 + speedRatio * SPEED_JUMP_BONUS;
    p.vy = -JUMP_V0 * T * jumpBoost;
    p.onGround = false;
  }
  if (!input.jump && p.vy < -JUMP_CUT * T && !p.inWater) p.vy = -JUMP_CUT * T;

  // tail float
  p.tailFloating = false;
  if (p.power === 'tail' && !p.onGround && p.vy > 0 && input.jump) {
    p.vy = TAIL_FLOAT_VY * T;
    p.tailFloating = true;
  }

  // gravity
  p.vy += GRAVITY * T * gravMul * dt;
  if (p.vy > maxFall) p.vy = maxFall;

  resolveX(p, level, dt);

  // save vy before resolveY (which zeroes it on ceiling hit)
  const vyBeforeResolve = p.vy;
  const yBeforeResolve = p.y;

  const landed = resolveY(p, level, dt);
  p.onGround = landed;

  // head bump: if player was moving up and resolveY pushed them down (hit ceiling)
  if (vyBeforeResolve < -0.5) {
    const movedY = yBeforeResolve + vyBeforeResolve * dt;
    const headTy = Math.floor(movedY / T);
    const headLx = Math.floor(p.x / T);
    const headRx = Math.floor((p.x + p.w - 1) / T);
    for (let tx = headLx; tx <= headRx; tx++) {
      const ht = tileAt(level, tx, headTy);
      if (ht === Tile.QUESTION || ht === Tile.POWERUP_BOX || ht === Tile.BRICK) {
        hitBlocks.push([tx, headTy]);
      }
    }
  }

  // cloud break timer
  if (p.onGround && level.cloudTimers) {
    const ftx = Math.floor((p.x + p.w / 2) / T);
    const fty = Math.floor((p.y + p.h) / T);
    if (tileAt(level, ftx, fty) === Tile.CLOUD) {
      const key = `${ftx},${fty}`;
      const ct = (level.cloudTimers.get(key) ?? 0) + dt;
      level.cloudTimers.set(key, ct);
      if (ct > 1.5) { level.tiles[fty][ftx] = Tile.AIR; level.cloudTimers.delete(key); }
    }
  }

  if (p.y > level.rows * T + T * 4) { p.dead = true; p.lives--; }

  // held shell follows player — release run to fire
  if (p.holdingShell) {
    const sh = p.holdingShell;
    if (!sh.alive) { p.holdingShell = null; }
    else if (!input.run) {
      // released run button → fire the shell
      sh.shellMoving = true;
      sh.vx = (p.facing === 'right' ? 1 : -1) * 10 * T;
      sh.held = false;
      p.holdingShell = null;
    } else {
      sh.x = p.facing === 'right' ? p.x + p.w + 1 : p.x - sh.w - 1;
      sh.y = p.y + (p.h - sh.h) / 2;
      sh.held = true;
    }
  }

  // warp pipe entry: press down while standing on a warp pipe top
  let warp: WarpDef | null = null;
  if (input.down && p.onGround) {
    const ptxL = Math.floor(p.x / T);
    const ptxR = Math.floor((p.x + p.w - 1) / T);
    const pty = Math.floor((p.y + p.h) / T);
    for (let tx = ptxL; tx <= ptxR; tx++) {
      const tt = tileAt(level, tx, pty);
      if (tt === Tile.WARP_PIPE_TL || tt === Tile.WARP_PIPE_TR) {
        for (const w of level.warps) {
          if (Math.abs(p.x - w.enterX) < T * 2 && Math.abs((p.y + p.h) - w.enterY) < T * 2) {
            warp = w;
            break;
          }
        }
        break;
      }
    }
  }

  const ptx = Math.floor((p.x + p.w / 2) / T);
  return { hitBlocks, reachedFlag: ptx >= level.flagX, warp };
}

// ── step entity (AI) ────────────────────────────────────────────
export function stepEntity(e: Entity, level: Level, players: Player[], dt: number): void {
  if (!e.alive) return;
  e.timer += dt;
  e.frame += dt;

  if (e.kind === 'popup') { e.y += e.vy * dt; e.timer -= dt * 2; if (e.timer <= 0) e.alive = false; return; }
  if (e.kind === 'laser') { e.x += e.vx * dt; e.timer -= dt * 2; if (e.timer <= 0 || e.x < 0 || e.x > level.cols * T) e.alive = false; return; }
  if (e.kind === 'coin') return;
  if (e.kind === 'item') {
    e.vy += GRAVITY * T * dt;
    const prevX = e.x;
    resolveX(e, level, dt);
    if (e.x === prevX && e.vx !== 0) e.vx = -e.vx;
    // also bounce off pipe/garbage can tiles
    const wallTx = Math.floor((e.vx > 0 ? e.x + e.w + 1 : e.x - 1) / T);
    const wallTy = Math.floor((e.y + e.h / 2) / T);
    const wt = tileAt(level, wallTx, wallTy);
    if (wt === Tile.PIPE_TL || wt === Tile.PIPE_TR || wt === Tile.PIPE_L || wt === Tile.PIPE_R ||
        wt === Tile.WARP_PIPE_TL || wt === Tile.WARP_PIPE_TR) e.vx = -e.vx;
    resolveY(e, level, dt);
    if (e.y > level.rows * T) e.alive = false;
    return;
  }

  const sk = e.subKind as EnemyKind;
  const nearP = players.reduce<Player | null>((best, p) => {
    if (p.dead) return best;
    const d = Math.abs(p.x - e.x);
    return (!best || d < Math.abs(best.x - e.x)) ? p : best;
  }, null);
  const distP = nearP ? Math.abs(nearP.x - e.x) / T : 999;
  const pDirX = nearP ? Math.sign(nearP.x - e.x) : 0;

  // shared patrol helper
  const patrol = () => {
    e.vy += GRAVITY * T * dt;
    resolveX(e, level, dt);
    resolveY(e, level, dt);
    const ft = Math.floor((e.vx > 0 ? e.x + e.w + 2 : e.x - 2) / T);
    if (isSolid(tileAt(level, ft, Math.floor((e.y + e.h / 2) / T)))) e.vx = -e.vx;
    const et = Math.floor((e.vx > 0 ? e.x + e.w : e.x - 1) / T);
    if (tileAt(level, et, Math.floor((e.y + e.h + 2) / T)) === Tile.AIR && e.y + e.h < level.rows * T - T) e.vx = -e.vx;
    e.facing = e.vx > 0 ? 'right' : 'left';
  };

  switch (sk) {
    case 'rat': case 'possum': case 'crab': case 'turtle':
      if (e.vx === 0) e.vx = -(ENEMY_DEFS[sk]?.speed ?? 2) * T;
      patrol();
      break;
    case 'cat':
      if (e.vx === 0) e.vx = -ENEMY_DEFS.cat.speed * T;
      patrol();
      if (distP < 5 && e.vy === 0 && Math.floor(e.timer * 2) % 4 === 0) e.vy = -8 * T;
      break;
    case 'snake':
      if (e.vx === 0) e.vx = -ENEMY_DEFS.snake.speed * T;
      patrol();
      break;
    case 'shell':
      if (e.shellMoving) {
        e.vy += GRAVITY * T * dt;
        resolveX(e, level, dt);
        resolveY(e, level, dt);
        const ft = Math.floor((e.vx > 0 ? e.x + e.w + 2 : e.x - 2) / T);
        const fty = Math.floor((e.y + e.h / 2) / T);
        const wallTile = tileAt(level, ft, fty);
        if (isSolid(wallTile)) {
          e.vx = -e.vx;
          // shell hits ? or ! blocks from the side
          if (wallTile === Tile.QUESTION || wallTile === Tile.POWERUP_BOX || wallTile === Tile.BRICK) {
            const owner = players[0];
            if (owner) hitBlock(ft, fty, level, owner);
          }
        }
        for (const other of level.entities) {
          if (other === e || !other.alive || other.kind !== 'enemy') continue;
          if (Math.abs(other.x - e.x) < (other.w + e.w) / 2 && Math.abs(other.y - e.y) < (other.h + e.h) / 2) other.alive = false;
        }
      }
      break;
    case 'scorpion':
      e.vy += GRAVITY * T * dt;
      e.vx = distP < e.activateRange ? pDirX * 6 * T : (e.vx === 0 ? -ENEMY_DEFS.scorpion.speed * T : e.vx);
      resolveX(e, level, dt);
      resolveY(e, level, dt);
      e.facing = e.vx > 0 ? 'right' : 'left';
      break;
    case 'crow':
      e.x += e.vx * dt;
      e.y = e.startY + Math.sin(e.timer * 2) * 2 * T;
      if (e.x < T || e.x > (level.cols - 1) * T) e.vx = -e.vx;
      e.facing = e.vx > 0 ? 'right' : 'left';
      break;
    case 'bat':
      if (distP < e.activateRange && nearP) {
        const dx = nearP.x - e.x, dy = nearP.y - e.y;
        const dist = Math.sqrt(dx * dx + dy * dy) || 1;
        e.vx = (dx / dist) * 4 * T; e.vy = (dy / dist) * 4 * T;
        e.x += e.vx * dt; e.y += e.vy * dt;
        if (e.y > e.startY + 6 * T) e.vy = -3 * T;
      } else {
        e.y = e.startY + Math.sin(e.timer * 3) * T * 0.5;
        e.vx = 0;
      }
      e.facing = e.vx >= 0 ? 'right' : 'left';
      break;
    case 'eagle':
      if (distP < e.activateRange && nearP && e.timer > 2 && Math.floor(e.timer * 1.5) % 5 === 0) {
        e.vx = pDirX * 5 * T; e.vy = 6 * T;
      }
      e.x += e.vx * dt; e.y += e.vy * dt;
      if (e.y > e.startY + 4 * T) { e.vy = -3 * T; e.vx *= 0.5; }
      if (e.y < e.startY - T) { e.vy = 0; e.vx = 0; e.y = e.startY; }
      e.facing = e.vx >= 0 ? 'right' : 'left';
      break;
    case 'yeti':
      if (e.vx === 0) e.vx = -ENEMY_DEFS.yeti.speed * T;
      patrol();
      if (distP < e.activateRange && nearP && Math.floor(e.timer * 0.7) !== Math.floor((e.timer - dt) * 0.7)) {
        const sb = spawnEnemy('snowball', Math.floor(e.x / T), Math.floor(e.y / T));
        sb.vx = pDirX * ENEMY_DEFS.snowball.speed * T;
        sb.vy = -3 * T;
        level.entities.push(sb);
      }
      break;
    case 'monkey':
      if (distP < e.activateRange && nearP && Math.floor(e.timer * 0.5) !== Math.floor((e.timer - dt) * 0.5)) {
        const co = spawnEnemy('coconut', Math.floor(e.x / T), Math.floor(e.y / T));
        co.vx = pDirX * ENEMY_DEFS.coconut.speed * T;
        co.vy = -5 * T;
        level.entities.push(co);
      }
      e.facing = pDirX >= 0 ? 'right' : 'left';
      break;
    case 'fish':
      if (Math.floor(e.timer) % 3 === 0 && e.y >= e.startY) e.vy = -10 * T;
      e.vy += GRAVITY * T * 0.7 * dt;
      e.y += e.vy * dt;
      if (e.y > e.startY) { e.y = e.startY; e.vy = 0; }
      break;
    case 'skunk':
      e.facing = pDirX >= 0 ? 'right' : 'left';
      if (distP < e.activateRange && nearP && Math.floor(e.timer * 0.6) !== Math.floor((e.timer - dt) * 0.6)) {
        const gb = spawnEnemy('garbage', Math.floor(e.x / T), Math.floor(e.y / T));
        gb.vx = pDirX * ENEMY_DEFS.garbage.speed * T;
        gb.vy = -4 * T;
        level.entities.push(gb);
      }
      break;
    case 'garbage': {
      e.vy += GRAVITY * T * 0.5 * dt;
      e.x += e.vx * dt; e.y += e.vy * dt;
      if (e.y > level.rows * T || e.x < 0 || e.x > level.cols * T) { e.alive = false; break; }
      const gby = Math.floor((e.y + e.h) / T), gbx = Math.floor(e.x / T);
      if (gby >= 0 && gby < level.rows && gbx >= 0 && gbx < level.cols && isSolid(level.tiles[gby][gbx])) {
        if (Math.abs(e.vx) < 1.5 * T) {
          e.alive = false; break;
        }
        e.y = gby * T - e.h;
        e.vy = 0;
        e.vx *= 0.92;
        if (Math.abs(e.vx) < 1 * T) { e.alive = false; break; }
        if (e.timer > 4) e.alive = false;
      }
      // wall bounce
      const gwx = Math.floor((e.vx > 0 ? e.x + e.w : e.x) / T);
      const gwy = Math.floor(e.y / T);
      if (gwx >= 0 && gwx < level.cols && gwy >= 0 && gwy < level.rows && isSolid(level.tiles[gwy][gwx])) e.vx = -e.vx * 0.5;
      break;
    }
    case 'snowball': case 'coconut':
      e.vy += GRAVITY * T * 0.5 * dt;
      e.x += e.vx * dt; e.y += e.vy * dt;
      if (e.y > level.rows * T || e.x < 0 || e.x > level.cols * T) e.alive = false;
      else {
        const ty = Math.floor(e.y / T), tx = Math.floor(e.x / T);
        if (ty >= 0 && ty < level.rows && tx >= 0 && tx < level.cols && isSolid(level.tiles[ty][tx])) e.alive = false;
      }
      break;
    default:
      if (sk.startsWith('boss_')) {
        e.vy += GRAVITY * T * dt;
        resolveX(e, level, dt);
        resolveY(e, level, dt);
        if (nearP && !nearP.dead) {
          const maxHp = ENEMY_DEFS[sk]?.hp ?? 5;
          const chaseSpeed = (ENEMY_DEFS[sk]?.speed ?? 2) * T * (1 + (1 - e.hp / maxHp) * 0.5);
          e.vx = pDirX * chaseSpeed;
          e.facing = pDirX > 0 ? 'right' : 'left';
          if (e.vy === 0 && Math.floor(e.timer * 0.8) !== Math.floor((e.timer - dt) * 0.8)) {
            e.vy = -((ENEMY_DEFS[sk]?.speed ?? 2) * 4.5) * T;
          }
        }
        const ft = Math.floor((e.vx > 0 ? e.x + e.w + 2 : e.x - 2) / T);
        if (isSolid(tileAt(level, ft, Math.floor((e.y + e.h / 2) / T)))) e.vx = -e.vx;
      }
  }

  if (e.y > level.rows * T + T * 4) e.alive = false;
}

// ── player-entity interactions ──────────────────────────────────
export function checkPlayerEntity(p: Player, e: Entity): 'stomp' | 'hurt' | 'collect' | null {
  if (p.dead || !e.alive) return null;
  // shrink hitboxes slightly so player must actually overlap the sprite
  const shrink = e.kind === 'enemy' ? 3 : 0;
  const ox = Math.abs(p.x + p.w / 2 - (e.x + e.w / 2)) - (p.w + e.w) / 2 + shrink;
  const oy = Math.abs(p.y + p.h / 2 - (e.y + e.h / 2)) - (p.h + e.h) / 2 + shrink;
  if (ox >= 0 || oy >= 0) return null;

  if (e.kind === 'coin' || e.kind === 'item') return 'collect';
  if (e.kind === 'enemy') {
    if (e.held) return null;
    const esk = e.subKind as EnemyKind;
    if (esk === 'shell' && !e.shellMoving) return 'collect';
    // projectiles always hurt
    if (esk === 'snowball' || esk === 'coconut' || esk === 'garbage') {
      return (p.hurtTimer <= 0 && p.invTimer <= 0) ? 'hurt' : null;
    }
    // moving shells hurt from the side
    if (esk === 'shell' && e.shellMoving) {
      return (p.hurtTimer <= 0 && p.invTimer <= 0) ? 'hurt' : null;
    }
    // star/slide = instant kill
    if (p.starTimer > 0) return 'stomp';
    if (p.sliding && p.onGround) return 'stomp';
    // stomp: player is falling (or barely stationary) and feet are in the top half of the enemy
    const playerFeet = p.y + p.h;
    const enemyTop = e.y;
    if (p.vy >= 0 && playerFeet < enemyTop + e.h * 0.6) return 'stomp';
    // otherwise hurt
    if (p.hurtTimer <= 0 && p.invTimer <= 0) return 'hurt';
  }
  return null;
}

export function handleStomp(p: Player, e: Entity, _level: Level): number {
  p.vy = -STOMP_BOUNCE * T;
  const esk = e.subKind as EnemyKind;
  if (esk === 'turtle') {
    e.subKind = 'shell'; e.w = 14; e.h = 10; e.vx = 0; e.shellMoving = false;
    return 100;
  }
  if (esk === 'shell') {
    e.shellMoving = !e.shellMoving;
    if (e.shellMoving) e.vx = (p.x < e.x ? 1 : -1) * 8 * T; else e.vx = 0;
    return 100;
  }
  e.hp--;
  if (e.hp <= 0) { e.alive = false; return esk.startsWith('boss') ? 5000 : 100; }
  return 50;
}

export function handleHurt(p: Player, _e: Entity): void {
  if (p.power === 'small') { p.dead = true; p.lives--; p.vy = -10 * T; }
  else { p.prevPower = p.power; p.power = 'small'; p.h = PH_SMALL; p.hurtTimer = 1.5; p.invTimer = 1.5; }
}

export function handleCollect(p: Player, e: Entity, _level: Level, input?: Input): number {
  if (e.kind === 'coin') { e.alive = false; p.coins++; if (p.coins >= 100) { p.coins -= 100; p.lives++; } return 10; }
  if ((e.subKind as string) === 'shell' && !e.shellMoving) {
    if (p.holdingShell) {
      // already holding one — kick it instead
      e.shellMoving = true; e.vx = (p.facing === 'right' ? 1 : -1) * 8 * T;
    } else if (input?.run) {
      // hold run to pick up
      p.holdingShell = e;
      e.held = true;
      e.shellMoving = false;
      e.vx = 0;
    } else {
      // not holding run — kick it
      e.shellMoving = true; e.vx = (p.facing === 'right' ? 1 : -1) * 8 * T;
    }
    return 100;
  }
  if (e.kind === 'item') {
    e.alive = false;
    switch (e.subKind as ItemKind) {
      case 'pizza': if (p.power === 'small') { p.power = 'big'; p.h = PH_BIG; p.y -= (PH_BIG - PH_SMALL); } return 200;
      case 'hot_dog': p.power = 'laser'; p.h = PH_BIG; p.y -= Math.max(0, PH_BIG - p.h); return 300;
      case 'cake': p.power = 'invincible'; p.starTimer = INVINCIBILITY_TIME; p.h = PH_BIG; p.y -= Math.max(0, PH_BIG - p.h); return 500;
      case 'taco': p.power = 'tail'; p.h = PH_BIG; p.y -= Math.max(0, PH_BIG - p.h); return 300;
      case 'oneup': p.lives++; return 0;
    }
  }
  return 0;
}

// ── block hit ───────────────────────────────────────────────────
export function hitBlock(tx: number, ty: number, level: Level, p: Player): void {
  const t = tileAt(level, tx, ty);
  if (t === Tile.QUESTION) {
    level.tiles[ty][tx] = Tile.SPENT_BOX;
    // ? blocks always give coins
    p.coins++; p.score += 10;
    if (p.coins >= 100) { p.coins -= 100; p.lives++; }
  } else if (t === Tile.POWERUP_BOX) {
    level.tiles[ty][tx] = Tile.SPENT_BOX;
    let ik: ItemKind;
    if (p.power === 'small') ik = 'pizza';
    else if (p.power === 'big') ik = Math.random() < 0.5 ? 'hot_dog' : 'taco';
    else ik = Math.random() < 0.3 ? 'cake' : Math.random() < 0.5 ? 'hot_dog' : 'taco';
    level.entities.push(spawnItem(ik, tx * T, ty * T));
  } else if (t === Tile.BRICK) {
    if (p.power !== 'small') level.tiles[ty][tx] = Tile.AIR;
    else {
      level.tiles[ty][tx] = Tile.HIT_BRICK;
      setTimeout(() => { if (level.tiles[ty]?.[tx] === Tile.HIT_BRICK) level.tiles[ty][tx] = Tile.BRICK; }, 150);
    }
  }
}

// ── laser-entity check ──────────────────────────────────────────
export function checkLaserEntity(laser: Entity, e: Entity): boolean {
  if (!laser.alive || !e.alive || e.kind !== 'enemy') return false;
  const ox = Math.abs(laser.x + laser.w / 2 - (e.x + e.w / 2)) - (laser.w + e.w) / 2;
  const oy = Math.abs(laser.y + laser.h / 2 - (e.y + e.h / 2)) - (laser.h + e.h) / 2;
  if (ox < 0 && oy < 0) { e.hp--; if (e.hp <= 0) e.alive = false; laser.alive = false; return true; }
  return false;
}
