/**
 * 🦝 Raccoon Bandits — SMB3-style platformer logic.
 * Physics, levels, collision, entities, power-ups, multiplayer.
 */

// ── Tile size & viewport ────────────────────────────────────────────────────
export const T = 16;
export const VIEW_COLS = 20;
export const VIEW_ROWS = 15;
export const VW = VIEW_COLS * T; // 320
export const VH = VIEW_ROWS * T; // 240

// ── Tiles ───────────────────────────────────────────────────────────────────
export const enum Tile {
  AIR = 0,
  GROUND = 1,
  GRASS = 2,
  BRICK = 3,
  QUESTION = 4,
  POWERUP_BOX = 5,
  USED_BOX = 6,
  PIPE_TL = 7,
  PIPE_TR = 8,
  PIPE_BL = 9,
  PIPE_BR = 10,
  PLATFORM = 11,
  FLAG_POLE = 12,
  FLAG_TOP = 13,
  HIDDEN = 14,
  SPIKE = 15,
  STONE = 16,
  CASTLE_WALL = 17,
  CASTLE_TOP = 18,
}

export function isSolid(t: Tile): boolean {
  return t === Tile.GROUND || t === Tile.GRASS || t === Tile.BRICK ||
    t === Tile.QUESTION || t === Tile.POWERUP_BOX || t === Tile.USED_BOX ||
    t === Tile.PIPE_TL || t === Tile.PIPE_TR || t === Tile.PIPE_BL ||
    t === Tile.PIPE_BR || t === Tile.STONE || t === Tile.CASTLE_WALL ||
    t === Tile.CASTLE_TOP || t === Tile.HIDDEN;
}

export function isPlatform(t: Tile): boolean {
  return t === Tile.PLATFORM;
}

export function isBreakable(t: Tile): boolean {
  return t === Tile.BRICK;
}

export function isQuestion(t: Tile): boolean {
  return t === Tile.QUESTION || t === Tile.POWERUP_BOX;
}

// ── Physics constants (tiles/sec) ───────────────────────────────────────────
export const WALK_MAX = 5.5;
export const RUN_MAX = 9.5;
export const GROUND_ACCEL = 22;
export const GROUND_DECEL = 16;
export const SKID_DECEL = 30;
export const AIR_ACCEL = 13;
export const GRAVITY = 30;
export const JUMP_V0 = 14.5;
export const JUMP_CUT = 5.5;
export const FALL_MAX = 18;
export const STOMP_BOUNCE = 11;
export const ENEMY_SPEED = 2.0;
export const FAST_ENEMY_SPEED = 3.5;
export const POWERUP_SLIDE = 2.5;
export const LASER_SPEED = 18;
export const INVINCIBLE_TIME = 8;
export const STAR_BOUNCE_V = 8;

// Player hitbox (pixels inside a tile-sized box, centered horizontally)
export const PW = 10; // player width
export const PH_SMALL = 14;
export const PH_BIG = 26;

// ── Power-up state ──────────────────────────────────────────────────────────
export type PowerState = 'small' | 'big' | 'laser' | 'tail';

export function powerHeight(p: PowerState): number {
  return p === 'small' ? PH_SMALL : PH_BIG;
}

// ── Direction ───────────────────────────────────────────────────────────────
export type Dir = -1 | 1;

// ── Player ──────────────────────────────────────────────────────────────────
export interface Player {
  id: number;
  x: number; y: number; // feet position (bottom-center) in pixels
  vx: number; vy: number;
  facing: Dir;
  grounded: boolean;
  power: PowerState;
  invincible: number; // seconds remaining
  dead: boolean;
  deathTimer: number;
  ducking: boolean;
  jumpHeld: boolean;
  shooting: boolean;
  shootCooldown: number;
  animFrame: number;
  animTimer: number;
  skidding: boolean;
  enteringPipe: boolean;
  pipeTimer: number;
  // multiplayer
  name: string;
  color: string;
  lives: number;
  score: number;
  coins: number;
  finished: boolean; // reached the flag
}

export function newPlayer(id: number, x: number, y: number, name: string, color: string): Player {
  return {
    id, x: x * T + T / 2, y: y * T + T, vx: 0, vy: 0,
    facing: 1, grounded: false, power: 'small', invincible: 0,
    dead: false, deathTimer: 0, ducking: false, jumpHeld: false,
    shooting: false, shootCooldown: 0, animFrame: 0, animTimer: 0,
    skidding: false, enteringPipe: false, pipeTimer: 0,
    name, color, lives: 3, score: 0, coins: 0, finished: false,
  };
}

// ── Entities ────────────────────────────────────────────────────────────────
export type EnemyKind = 'rat' | 'cat' | 'possum' | 'crow' | 'boss';
export type ItemKind = 'trash_bag' | 'goggles' | 'mask' | 'tail_leaf' | 'oneup';
export type ProjectileKind = 'laser';

export interface Entity {
  kind: 'enemy' | 'item' | 'projectile' | 'coin_pickup' | 'brick_particle' | 'score_popup';
  subKind: string;
  x: number; y: number;
  vx: number; vy: number;
  w: number; h: number;
  facing: Dir;
  alive: boolean;
  grounded: boolean;
  frame: number;
  timer: number;
  hp: number;
  stompable: boolean;
  fromPlayer?: number;
  value?: number; // score popup
  text?: string;
}

export function spawnEnemy(kind: EnemyKind, x: number, y: number): Entity {
  const defs: Record<EnemyKind, Partial<Entity>> = {
    rat:    { w: 14, h: 14, hp: 1, stompable: true, vx: -ENEMY_SPEED },
    cat:    { w: 14, h: 14, hp: 2, stompable: true, vx: -ENEMY_SPEED },
    possum: { w: 14, h: 14, hp: 1, stompable: true, vx: -ENEMY_SPEED },
    crow:   { w: 14, h: 12, hp: 1, stompable: true, vx: -FAST_ENEMY_SPEED },
    boss:   { w: 28, h: 28, hp: 5, stompable: true, vx: -ENEMY_SPEED * 0.7 },
  };
  const d = defs[kind];
  return {
    kind: 'enemy', subKind: kind,
    x: x * T + T / 2, y: y * T + T,
    vx: d.vx ?? -ENEMY_SPEED, vy: 0,
    w: d.w ?? 14, h: d.h ?? 14,
    facing: -1, alive: true, grounded: false,
    frame: 0, timer: 0, hp: d.hp ?? 1,
    stompable: d.stompable ?? true,
  };
}

export function spawnItem(kind: ItemKind, x: number, y: number): Entity {
  const moving = kind === 'trash_bag' || kind === 'oneup' || kind === 'mask';
  return {
    kind: 'item', subKind: kind,
    x, y: y - T, vx: moving ? POWERUP_SLIDE : 0, vy: kind === 'mask' ? -8 : -4,
    w: 12, h: 12, facing: 1, alive: true, grounded: false,
    frame: 0, timer: 0, hp: 1, stompable: false,
  };
}

export function spawnLaser(px: number, py: number, facing: Dir, playerId: number): Entity {
  return {
    kind: 'projectile', subKind: 'laser',
    x: px + facing * 8, y: py - 6,
    vx: facing * LASER_SPEED, vy: 0,
    w: 8, h: 4, facing, alive: true, grounded: false,
    frame: 0, timer: 0, hp: 1, stompable: false, fromPlayer: playerId,
  };
}

export function spawnCoinPickup(x: number, y: number): Entity {
  return {
    kind: 'coin_pickup', subKind: 'coin',
    x, y, vx: 0, vy: -10, w: 8, h: 8, facing: 1,
    alive: true, grounded: false, frame: 0, timer: 0.4,
    hp: 1, stompable: false,
  };
}

export function spawnBrickParticle(x: number, y: number): Entity[] {
  const ps: Entity[] = [];
  for (let i = 0; i < 4; i++) {
    ps.push({
      kind: 'brick_particle', subKind: 'brick',
      x, y, vx: (i < 2 ? -3 : 3) + Math.random() * 2 - 1,
      vy: -(6 + Math.random() * 4),
      w: 4, h: 4, facing: 1, alive: true, grounded: false,
      frame: 0, timer: 0.6, hp: 1, stompable: false,
    });
  }
  return ps;
}

export function spawnScorePopup(x: number, y: number, value: number): Entity {
  return {
    kind: 'score_popup', subKind: 'score',
    x, y, vx: 0, vy: -3, w: 0, h: 0, facing: 1,
    alive: true, grounded: false, frame: 0, timer: 0.8,
    hp: 1, stompable: false, value, text: `${value}`,
  };
}

// ── Level ───────────────────────────────────────────────────────────────────
export interface LevelDef {
  name: string;
  world: number;
  level: number;
  bg: 'suburb' | 'junkyard' | 'downtown' | 'sewer';
  width: number;
  build: () => { tiles: Tile[][]; entities: Entity[]; spawns: Array<[number, number]>; flagX: number };
  bossLevel?: boolean;
}

export interface Level {
  def: LevelDef;
  tiles: Tile[][];
  rows: number;
  cols: number;
}

export function tileAt(level: Level, col: number, row: number): Tile {
  if (col < 0 || col >= level.cols || row < 0 || row >= level.rows) {
    return row >= level.rows ? Tile.GROUND : Tile.AIR;
  }
  return level.tiles[row][col];
}

export function setTile(level: Level, col: number, row: number, t: Tile): void {
  if (col >= 0 && col < level.cols && row >= 0 && row < level.rows) {
    level.tiles[row][col] = t;
  }
}

// ── Level building helpers ──────────────────────────────────────────────────
function emptyGrid(cols: number, rows: number): Tile[][] {
  return Array.from({ length: rows }, () => new Array(cols).fill(Tile.AIR));
}

function fillGround(grid: Tile[][], cols: number, rows: number, groundH: number, gaps: Array<[number, number]>) {
  for (let x = 0; x < cols; x++) {
    let inGap = false;
    for (const [gs, gw] of gaps) {
      if (x >= gs && x < gs + gw) { inGap = true; break; }
    }
    if (inGap) continue;
    for (let dy = 0; dy < groundH; dy++) {
      const r = rows - 1 - dy;
      if (r >= 0) grid[r][x] = dy === groundH - 1 ? Tile.GRASS : Tile.GROUND;
    }
  }
}

function placePipe(grid: Tile[][], x: number, groundRow: number, height: number) {
  for (let dy = 0; dy < height; dy++) {
    const r = groundRow - 1 - dy;
    if (r < 0) continue;
    grid[r][x] = dy === height - 1 ? Tile.PIPE_TL : Tile.PIPE_BL;
    grid[r][x + 1] = dy === height - 1 ? Tile.PIPE_TR : Tile.PIPE_BR;
  }
}

function placeRow(grid: Tile[][], x: number, row: number, len: number, tile: Tile) {
  for (let i = 0; i < len; i++) {
    if (x + i >= 0 && x + i < grid[0].length && row >= 0 && row < grid.length) {
      grid[row][x + i] = tile;
    }
  }
}

function placeCoinArc(ents: Entity[], x: number, row: number, count: number) {
  for (let i = 0; i < count; i++) {
    const cx = x + i;
    const arcY = row - Math.round(Math.sin((i / (count - 1)) * Math.PI) * 2);
    ents.push({
      kind: 'coin_pickup', subKind: 'floating_coin',
      x: cx * T + T / 2, y: arcY * T + T / 2,
      vx: 0, vy: 0, w: 8, h: 12, facing: 1,
      alive: true, grounded: true, frame: 0, timer: -1,
      hp: 1, stompable: false,
    });
  }
}

function placeCoins(ents: Entity[], x: number, row: number, count: number) {
  for (let i = 0; i < count; i++) {
    ents.push({
      kind: 'coin_pickup', subKind: 'floating_coin',
      x: (x + i) * T + T / 2, y: row * T + T / 2,
      vx: 0, vy: 0, w: 8, h: 12, facing: 1,
      alive: true, grounded: true, frame: 0, timer: -1,
      hp: 1, stompable: false,
    });
  }
}

// ── Level definitions ───────────────────────────────────────────────────────
const GROUND_H = 3;
const ROWS = 15;

function level1_1(): ReturnType<LevelDef['build']> {
  const W = 180;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H; // row 12 is grass
  const ents: Entity[] = [];

  // Ground with gaps
  const gaps: Array<[number, number]> = [[22, 3], [52, 3], [78, 2], [105, 4], [140, 3]];
  fillGround(grid, W, ROWS, GROUND_H, gaps);

  // Starting flat area (0-20)
  // Question boxes
  grid[8][10] = Tile.QUESTION;
  grid[8][14] = Tile.POWERUP_BOX;

  // Brick row
  placeRow(grid, 16, 8, 4, Tile.BRICK);
  grid[8][18] = Tile.QUESTION;

  // After first gap (25-50)
  placeRow(grid, 28, 8, 3, Tile.BRICK);
  grid[8][29] = Tile.POWERUP_BOX;
  placeRow(grid, 34, 5, 5, Tile.BRICK);
  grid[5][36] = Tile.QUESTION;

  // Steps up
  for (let i = 0; i < 4; i++) {
    placeRow(grid, 42 + i, groundRow - 1 - i, 1, Tile.STONE);
  }

  // Pipe (garbage can)
  placePipe(grid, 48, groundRow, 3);

  // Coin arcs over gaps
  placeCoinArc(ents, 22, 8, 3);
  placeCoinArc(ents, 52, 8, 3);

  // Mid section (55-75)
  placeRow(grid, 58, 8, 6, Tile.BRICK);
  grid[8][59] = Tile.QUESTION;
  grid[8][62] = Tile.POWERUP_BOX;
  placeRow(grid, 65, 5, 4, Tile.PLATFORM);
  placeCoins(ents, 65, 4, 4);

  // High bricks with question
  grid[4][70] = Tile.QUESTION;
  grid[4][72] = Tile.QUESTION;

  // After gap (80-100)
  placeRow(grid, 83, 8, 5, Tile.BRICK);
  grid[8][85] = Tile.QUESTION;

  // Staircase
  for (let i = 0; i < 5; i++) {
    for (let j = 0; j <= i; j++) {
      grid[groundRow - 1 - j][90 + i] = Tile.STONE;
    }
  }
  // Down the other side
  for (let i = 0; i < 5; i++) {
    for (let j = 0; j < 5 - i; j++) {
      grid[groundRow - 1 - j][95 + i] = Tile.STONE;
    }
  }

  // Pipe
  placePipe(grid, 100, groundRow, 4);

  // Gap with coins
  placeCoinArc(ents, 105, 7, 4);

  // Section before flag (110-140)
  placeRow(grid, 112, 8, 4, Tile.BRICK);
  grid[8][113] = Tile.POWERUP_BOX;
  placeRow(grid, 118, 5, 6, Tile.PLATFORM);
  placeCoins(ents, 118, 4, 6);

  // Final pipe
  placePipe(grid, 130, groundRow, 3);

  // Staircase to flag
  for (let i = 0; i < 8; i++) {
    for (let j = 0; j <= i; j++) {
      grid[groundRow - 1 - j][148 + i] = Tile.STONE;
    }
  }

  // Flag
  const flagX = 160;
  for (let r = 3; r < groundRow; r++) {
    grid[r][flagX] = Tile.FLAG_POLE;
  }
  grid[2][flagX] = Tile.FLAG_TOP;

  // Ground after flag
  fillGround(grid, W, ROWS, GROUND_H, []);
  // Restore gaps for the main area but keep ground after flag
  for (const [gs, gw] of gaps) {
    for (let gx = gs; gx < gs + gw && gx < W; gx++) {
      for (let dy = 0; dy < GROUND_H; dy++) {
        grid[ROWS - 1 - dy][gx] = Tile.AIR;
      }
    }
  }

  // Castle at end
  for (let cx = 165; cx < 172; cx++) {
    for (let cy = 5; cy < groundRow; cy++) {
      grid[cy][cx] = Tile.CASTLE_WALL;
    }
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  // Enemies
  ents.push(spawnEnemy('rat', 20, groundRow - 1));
  ents.push(spawnEnemy('rat', 32, groundRow - 1));
  ents.push(spawnEnemy('rat', 40, groundRow - 1));
  ents.push(spawnEnemy('possum', 60, groundRow - 1));
  ents.push(spawnEnemy('rat', 68, groundRow - 1));
  ents.push(spawnEnemy('cat', 75, groundRow - 1));
  ents.push(spawnEnemy('rat', 88, groundRow - 1));
  ents.push(spawnEnemy('rat', 115, groundRow - 1));
  ents.push(spawnEnemy('cat', 125, groundRow - 1));
  ents.push(spawnEnemy('rat', 135, groundRow - 1));
  ents.push(spawnEnemy('possum', 145, groundRow - 1));

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level1_2(): ReturnType<LevelDef['build']> {
  const W = 160;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  const gaps: Array<[number, number]> = [[30, 2], [55, 4], [85, 3], [120, 3]];
  fillGround(grid, W, ROWS, GROUND_H, gaps);
  for (const [gs, gw] of gaps) {
    for (let gx = gs; gx < gs + gw && gx < W; gx++) {
      for (let dy = 0; dy < GROUND_H; dy++) grid[ROWS - 1 - dy][gx] = Tile.AIR;
    }
  }

  // More platforms, pipes, and enemies — a step up in difficulty
  placeRow(grid, 8, 9, 5, Tile.BRICK);
  grid[9][10] = Tile.QUESTION;
  placeRow(grid, 15, 6, 3, Tile.PLATFORM);
  placeCoins(ents, 15, 5, 3);

  grid[9][20] = Tile.POWERUP_BOX;
  placeRow(grid, 24, 7, 4, Tile.BRICK);
  grid[7][25] = Tile.QUESTION;

  placePipe(grid, 35, groundRow, 4);
  placeCoinArc(ents, 30, 7, 2);

  placeRow(grid, 40, 8, 6, Tile.BRICK);
  grid[8][42] = Tile.POWERUP_BOX;
  placeRow(grid, 46, 5, 5, Tile.PLATFORM);
  placeCoins(ents, 46, 4, 5);

  placeCoinArc(ents, 55, 7, 4);

  placeRow(grid, 62, 9, 4, Tile.BRICK);
  grid[9][63] = Tile.QUESTION;
  placeRow(grid, 68, 6, 6, Tile.PLATFORM);
  placeCoins(ents, 68, 5, 6);

  placePipe(grid, 76, groundRow, 5);
  placeRow(grid, 80, 7, 3, Tile.BRICK);
  grid[7][81] = Tile.POWERUP_BOX;

  placeCoinArc(ents, 85, 7, 3);

  for (let i = 0; i < 6; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][92 + i] = Tile.STONE;
  }
  placeRow(grid, 100, 5, 8, Tile.PLATFORM);
  placeCoins(ents, 100, 4, 8);

  placeRow(grid, 110, 8, 5, Tile.BRICK);
  grid[8][112] = Tile.QUESTION;

  placeCoinArc(ents, 120, 6, 3);

  for (let i = 0; i < 8; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][130 + i] = Tile.STONE;
  }

  const flagX = 145;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;
  for (let cx = 149; cx < 155; cx++) {
    for (let cy = 5; cy < groundRow; cy++) grid[cy][cx] = Tile.CASTLE_WALL;
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  ents.push(spawnEnemy('rat', 12, groundRow - 1));
  ents.push(spawnEnemy('cat', 22, groundRow - 1));
  ents.push(spawnEnemy('rat', 38, groundRow - 1));
  ents.push(spawnEnemy('possum', 50, groundRow - 1));
  ents.push(spawnEnemy('rat', 60, groundRow - 1));
  ents.push(spawnEnemy('crow', 65, 5));
  ents.push(spawnEnemy('cat', 72, groundRow - 1));
  ents.push(spawnEnemy('rat', 90, groundRow - 1));
  ents.push(spawnEnemy('cat', 105, groundRow - 1));
  ents.push(spawnEnemy('possum', 115, groundRow - 1));
  ents.push(spawnEnemy('rat', 125, groundRow - 1));
  ents.push(spawnEnemy('rat', 128, groundRow - 1));
  ents.push(spawnEnemy('crow', 135, 5));

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level1_3_boss(): ReturnType<LevelDef['build']> {
  const W = 100;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  fillGround(grid, W, ROWS, GROUND_H, []);

  // Longer run up with enemies
  placeRow(grid, 10, 8, 4, Tile.BRICK);
  grid[8][11] = Tile.POWERUP_BOX;
  grid[8][13] = Tile.POWERUP_BOX;

  placePipe(grid, 20, groundRow, 3);
  placeRow(grid, 25, 7, 3, Tile.PLATFORM);

  ents.push(spawnEnemy('rat', 15, groundRow - 1));
  ents.push(spawnEnemy('cat', 28, groundRow - 1));
  ents.push(spawnEnemy('rat', 35, groundRow - 1));

  // Boss arena (50-90): walled area
  for (let r = 4; r < groundRow; r++) {
    grid[r][50] = Tile.STONE;
    grid[r][90] = Tile.STONE;
  }
  // Platforms inside arena for dodging
  placeRow(grid, 55, 8, 4, Tile.PLATFORM);
  placeRow(grid, 65, 6, 5, Tile.PLATFORM);
  placeRow(grid, 75, 8, 4, Tile.PLATFORM);
  grid[9][60] = Tile.QUESTION;
  grid[9][70] = Tile.POWERUP_BOX;
  grid[9][80] = Tile.QUESTION;

  // Boss: "Trash King" — a huge raccoon catcher
  ents.push(spawnEnemy('boss', 70, groundRow - 1));

  // Flag after arena
  const flagX = 95;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level2_1(): ReturnType<LevelDef['build']> {
  const W = 180;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  const gaps: Array<[number, number]> = [[25, 4], [50, 3], [75, 5], [110, 3], [145, 4]];
  fillGround(grid, W, ROWS, GROUND_H, gaps);
  for (const [gs, gw] of gaps) {
    for (let gx = gs; gx < gs + gw && gx < W; gx++) {
      for (let dy = 0; dy < GROUND_H; dy++) grid[ROWS - 1 - dy][gx] = Tile.AIR;
    }
  }

  // Junkyard theme — more vertical, industrial
  placePipe(grid, 10, groundRow, 5);
  placeRow(grid, 15, 7, 5, Tile.BRICK);
  grid[7][17] = Tile.POWERUP_BOX;

  placeRow(grid, 22, 4, 3, Tile.PLATFORM);
  placeCoins(ents, 22, 3, 3);
  placeCoinArc(ents, 25, 6, 4);

  placeRow(grid, 32, 8, 6, Tile.BRICK);
  grid[8][34] = Tile.QUESTION;
  grid[8][36] = Tile.POWERUP_BOX;
  placeRow(grid, 38, 5, 4, Tile.PLATFORM);

  placePipe(grid, 44, groundRow, 6);
  placeCoinArc(ents, 50, 6, 3);

  placeRow(grid, 56, 7, 8, Tile.BRICK);
  grid[7][58] = Tile.QUESTION;
  grid[7][62] = Tile.QUESTION;
  placeRow(grid, 60, 4, 5, Tile.PLATFORM);
  placeCoins(ents, 60, 3, 5);

  for (let i = 0; i < 6; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][68 + i] = Tile.STONE;
  }

  placeCoinArc(ents, 75, 6, 5);

  placeRow(grid, 82, 8, 5, Tile.BRICK);
  grid[8][84] = Tile.POWERUP_BOX;
  placeRow(grid, 88, 5, 4, Tile.PLATFORM);
  placeCoins(ents, 88, 4, 4);

  placePipe(grid, 95, groundRow, 4);
  placeRow(grid, 100, 7, 6, Tile.BRICK);
  grid[7][102] = Tile.QUESTION;

  placeCoinArc(ents, 110, 6, 3);

  placeRow(grid, 116, 8, 4, Tile.BRICK);
  grid[8][118] = Tile.POWERUP_BOX;
  placeRow(grid, 122, 5, 6, Tile.PLATFORM);
  placeCoins(ents, 122, 4, 6);

  for (let i = 0; i < 4; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][130 + i] = Tile.STONE;
  }

  placePipe(grid, 138, groundRow, 3);
  placeCoinArc(ents, 145, 6, 4);

  for (let i = 0; i < 8; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][155 + i] = Tile.STONE;
  }

  const flagX = 168;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;
  for (let cx = 172; cx < 178; cx++) {
    for (let cy = 5; cy < groundRow; cy++) grid[cy][cx] = Tile.CASTLE_WALL;
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  ents.push(spawnEnemy('rat', 8, groundRow - 1));
  ents.push(spawnEnemy('cat', 18, groundRow - 1));
  ents.push(spawnEnemy('rat', 30, groundRow - 1));
  ents.push(spawnEnemy('crow', 35, 5));
  ents.push(spawnEnemy('possum', 42, groundRow - 1));
  ents.push(spawnEnemy('rat', 55, groundRow - 1));
  ents.push(spawnEnemy('cat', 65, groundRow - 1));
  ents.push(spawnEnemy('crow', 70, 5));
  ents.push(spawnEnemy('rat', 82, groundRow - 1));
  ents.push(spawnEnemy('cat', 92, groundRow - 1));
  ents.push(spawnEnemy('possum', 100, groundRow - 1));
  ents.push(spawnEnemy('rat', 108, groundRow - 1));
  ents.push(spawnEnemy('crow', 115, 5));
  ents.push(spawnEnemy('cat', 128, groundRow - 1));
  ents.push(spawnEnemy('rat', 140, groundRow - 1));
  ents.push(spawnEnemy('possum', 150, groundRow - 1));

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level2_2(): ReturnType<LevelDef['build']> {
  const W = 170;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  const gaps: Array<[number, number]> = [[20, 3], [40, 4], [65, 3], [90, 5], [125, 4]];
  fillGround(grid, W, ROWS, GROUND_H, gaps);
  for (const [gs, gw] of gaps) {
    for (let gx = gs; gx < gs + gw && gx < W; gx++) {
      for (let dy = 0; dy < GROUND_H; dy++) grid[ROWS - 1 - dy][gx] = Tile.AIR;
    }
  }

  // Multiple paths: high road and low road
  // Low road: ground level with enemies
  // High road: platforms up top with coins

  // Section 1: intro
  placeRow(grid, 8, 8, 5, Tile.BRICK);
  grid[8][10] = Tile.POWERUP_BOX;
  placeRow(grid, 8, 4, 8, Tile.PLATFORM); // high path
  placeCoins(ents, 8, 3, 8);

  placeCoinArc(ents, 20, 6, 3);

  // Section 2: diverging paths
  placeRow(grid, 26, 8, 4, Tile.BRICK);
  grid[8][27] = Tile.QUESTION;
  // Upper path
  placeRow(grid, 26, 4, 10, Tile.PLATFORM);
  placeCoins(ents, 28, 3, 6);
  // Lower continues on ground

  placeCoinArc(ents, 40, 6, 4);

  placeRow(grid, 46, 8, 5, Tile.BRICK);
  grid[8][48] = Tile.POWERUP_BOX;
  placeRow(grid, 46, 4, 10, Tile.PLATFORM);
  placeCoins(ents, 48, 3, 6);

  placePipe(grid, 58, groundRow, 4);

  placeCoinArc(ents, 65, 6, 3);

  // Mid section
  placeRow(grid, 70, 7, 6, Tile.BRICK);
  grid[7][72] = Tile.QUESTION;
  grid[7][74] = Tile.POWERUP_BOX;
  placeRow(grid, 70, 3, 8, Tile.PLATFORM);
  placeCoins(ents, 72, 2, 4);

  placeRow(grid, 80, 9, 4, Tile.BRICK);
  placePipe(grid, 86, groundRow, 5);

  placeCoinArc(ents, 90, 5, 5);

  // Later section
  placeRow(grid, 98, 7, 5, Tile.BRICK);
  grid[7][100] = Tile.QUESTION;
  placeRow(grid, 98, 3, 8, Tile.PLATFORM);
  placeCoins(ents, 100, 2, 4);

  for (let i = 0; i < 5; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][108 + i] = Tile.STONE;
  }

  placeRow(grid, 115, 6, 6, Tile.PLATFORM);
  placeCoins(ents, 115, 5, 6);

  placeCoinArc(ents, 125, 6, 4);

  for (let i = 0; i < 8; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][135 + i] = Tile.STONE;
  }

  const flagX = 150;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;
  for (let cx = 154; cx < 160; cx++) {
    for (let cy = 5; cy < groundRow; cy++) grid[cy][cx] = Tile.CASTLE_WALL;
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  // Lots of enemies
  ents.push(spawnEnemy('rat', 14, groundRow - 1));
  ents.push(spawnEnemy('cat', 25, groundRow - 1));
  ents.push(spawnEnemy('rat', 35, groundRow - 1));
  ents.push(spawnEnemy('crow', 38, 3));
  ents.push(spawnEnemy('possum', 50, groundRow - 1));
  ents.push(spawnEnemy('rat', 55, groundRow - 1));
  ents.push(spawnEnemy('cat', 62, groundRow - 1));
  ents.push(spawnEnemy('crow', 68, 3));
  ents.push(spawnEnemy('rat', 76, groundRow - 1));
  ents.push(spawnEnemy('cat', 83, groundRow - 1));
  ents.push(spawnEnemy('possum', 96, groundRow - 1));
  ents.push(spawnEnemy('rat', 103, groundRow - 1));
  ents.push(spawnEnemy('crow', 110, 3));
  ents.push(spawnEnemy('cat', 118, groundRow - 1));
  ents.push(spawnEnemy('rat', 130, groundRow - 1));
  ents.push(spawnEnemy('possum', 140, groundRow - 1));

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level2_3_boss(): ReturnType<LevelDef['build']> {
  const W = 110;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  fillGround(grid, W, ROWS, GROUND_H, []);

  placeRow(grid, 10, 8, 5, Tile.BRICK);
  grid[8][12] = Tile.POWERUP_BOX;
  grid[8][14] = Tile.POWERUP_BOX;

  ents.push(spawnEnemy('rat', 18, groundRow - 1));
  ents.push(spawnEnemy('cat', 25, groundRow - 1));

  // Boss arena
  for (let r = 3; r < groundRow; r++) {
    grid[r][55] = Tile.STONE;
    grid[r][95] = Tile.STONE;
  }
  placeRow(grid, 60, 8, 5, Tile.PLATFORM);
  placeRow(grid, 70, 6, 6, Tile.PLATFORM);
  placeRow(grid, 80, 8, 5, Tile.PLATFORM);
  placeRow(grid, 65, 4, 4, Tile.PLATFORM);
  placeRow(grid, 78, 4, 4, Tile.PLATFORM);
  grid[9][62] = Tile.QUESTION;
  grid[9][75] = Tile.POWERUP_BOX;
  grid[9][85] = Tile.QUESTION;
  grid[6][67] = Tile.QUESTION;
  grid[6][80] = Tile.QUESTION;

  ents.push(spawnEnemy('boss', 75, groundRow - 1));
  ents.push(spawnEnemy('rat', 65, groundRow - 1));
  ents.push(spawnEnemy('rat', 85, groundRow - 1));

  const flagX = 100;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level3_1(): ReturnType<LevelDef['build']> {
  const W = 200;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  const gaps: Array<[number, number]> = [[18, 4], [35, 3], [55, 5], [80, 4], [105, 3], [130, 5], [160, 4]];
  fillGround(grid, W, ROWS, GROUND_H, gaps);
  for (const [gs, gw] of gaps) {
    for (let gx = gs; gx < gs + gw && gx < W; gx++) {
      for (let dy = 0; dy < GROUND_H; dy++) grid[ROWS - 1 - dy][gx] = Tile.AIR;
    }
  }

  // Downtown — rooftops, tight gaps, lots of enemies
  placeRow(grid, 5, 8, 4, Tile.BRICK);
  grid[8][7] = Tile.POWERUP_BOX;

  placeCoinArc(ents, 18, 6, 4);

  placeRow(grid, 24, 7, 5, Tile.BRICK);
  grid[7][26] = Tile.QUESTION;
  placeRow(grid, 24, 3, 6, Tile.PLATFORM);
  placeCoins(ents, 25, 2, 4);

  placeCoinArc(ents, 35, 6, 3);

  placeRow(grid, 40, 8, 6, Tile.BRICK);
  grid[8][42] = Tile.POWERUP_BOX;
  grid[8][44] = Tile.QUESTION;
  placeRow(grid, 42, 4, 5, Tile.PLATFORM);
  placeCoins(ents, 42, 3, 5);

  placePipe(grid, 48, groundRow, 5);

  placeCoinArc(ents, 55, 5, 5);

  placeRow(grid, 62, 7, 8, Tile.BRICK);
  grid[7][64] = Tile.QUESTION;
  grid[7][68] = Tile.POWERUP_BOX;
  placeRow(grid, 64, 3, 6, Tile.PLATFORM);
  placeCoins(ents, 65, 2, 4);

  placePipe(grid, 72, groundRow, 4);

  placeCoinArc(ents, 80, 5, 4);

  placeRow(grid, 86, 8, 5, Tile.BRICK);
  grid[8][88] = Tile.QUESTION;
  for (let i = 0; i < 5; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][93 + i] = Tile.STONE;
  }

  placeRow(grid, 100, 5, 4, Tile.PLATFORM);
  placeCoins(ents, 100, 4, 4);

  placeCoinArc(ents, 105, 6, 3);

  placeRow(grid, 110, 7, 6, Tile.BRICK);
  grid[7][112] = Tile.POWERUP_BOX;
  placeRow(grid, 112, 3, 6, Tile.PLATFORM);
  placeCoins(ents, 113, 2, 4);

  placePipe(grid, 120, groundRow, 3);

  for (let i = 0; i < 6; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][125 + i] = Tile.STONE;
  }

  placeCoinArc(ents, 130, 5, 5);

  placeRow(grid, 138, 7, 8, Tile.BRICK);
  grid[7][140] = Tile.QUESTION;
  grid[7][144] = Tile.QUESTION;
  placeRow(grid, 140, 3, 8, Tile.PLATFORM);
  placeCoins(ents, 142, 2, 4);

  placePipe(grid, 150, groundRow, 5);

  placeCoinArc(ents, 160, 5, 4);

  for (let i = 0; i < 10; i++) {
    for (let j = 0; j <= i; j++) grid[groundRow - 1 - j][170 + i] = Tile.STONE;
  }

  const flagX = 185;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;
  for (let cx = 189; cx < 196; cx++) {
    for (let cy = 5; cy < groundRow; cy++) grid[cy][cx] = Tile.CASTLE_WALL;
    grid[4][cx] = Tile.CASTLE_TOP;
  }

  ents.push(spawnEnemy('rat', 10, groundRow - 1));
  ents.push(spawnEnemy('cat', 15, groundRow - 1));
  ents.push(spawnEnemy('crow', 20, 5));
  ents.push(spawnEnemy('rat', 28, groundRow - 1));
  ents.push(spawnEnemy('possum', 38, groundRow - 1));
  ents.push(spawnEnemy('cat', 45, groundRow - 1));
  ents.push(spawnEnemy('crow', 52, 4));
  ents.push(spawnEnemy('rat', 60, groundRow - 1));
  ents.push(spawnEnemy('cat', 65, groundRow - 1));
  ents.push(spawnEnemy('crow', 75, 4));
  ents.push(spawnEnemy('rat', 84, groundRow - 1));
  ents.push(spawnEnemy('possum', 90, groundRow - 1));
  ents.push(spawnEnemy('cat', 100, groundRow - 1));
  ents.push(spawnEnemy('crow', 108, 4));
  ents.push(spawnEnemy('rat', 115, groundRow - 1));
  ents.push(spawnEnemy('cat', 122, groundRow - 1));
  ents.push(spawnEnemy('possum', 135, groundRow - 1));
  ents.push(spawnEnemy('crow', 142, 4));
  ents.push(spawnEnemy('rat', 148, groundRow - 1));
  ents.push(spawnEnemy('cat', 155, groundRow - 1));
  ents.push(spawnEnemy('possum', 165, groundRow - 1));

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

function level3_2_boss(): ReturnType<LevelDef['build']> {
  const W = 120;
  const grid = emptyGrid(W, ROWS);
  const groundRow = ROWS - GROUND_H;
  const ents: Entity[] = [];
  fillGround(grid, W, ROWS, GROUND_H, []);

  placeRow(grid, 8, 8, 6, Tile.BRICK);
  grid[8][10] = Tile.POWERUP_BOX;
  grid[8][12] = Tile.POWERUP_BOX;

  placeRow(grid, 18, 5, 4, Tile.PLATFORM);
  placeCoins(ents, 18, 4, 4);

  ents.push(spawnEnemy('rat', 15, groundRow - 1));
  ents.push(spawnEnemy('cat', 22, groundRow - 1));
  ents.push(spawnEnemy('crow', 30, 5));

  // Final boss arena — big, multi-level
  for (let r = 2; r < groundRow; r++) {
    grid[r][55] = Tile.STONE;
    grid[r][100] = Tile.STONE;
  }
  placeRow(grid, 60, 9, 6, Tile.PLATFORM);
  placeRow(grid, 70, 7, 6, Tile.PLATFORM);
  placeRow(grid, 80, 9, 6, Tile.PLATFORM);
  placeRow(grid, 62, 5, 5, Tile.PLATFORM);
  placeRow(grid, 75, 4, 6, Tile.PLATFORM);
  placeRow(grid, 88, 5, 5, Tile.PLATFORM);
  grid[10][65] = Tile.QUESTION;
  grid[10][78] = Tile.POWERUP_BOX;
  grid[10][85] = Tile.QUESTION;
  grid[7][64] = Tile.QUESTION;
  grid[7][90] = Tile.QUESTION;
  grid[4][77] = Tile.POWERUP_BOX;

  ents.push(spawnEnemy('boss', 77, groundRow - 1));
  ents.push(spawnEnemy('cat', 62, groundRow - 1));
  ents.push(spawnEnemy('cat', 88, groundRow - 1));
  ents.push(spawnEnemy('crow', 70, 4));

  const flagX = 108;
  for (let r = 3; r < groundRow; r++) grid[r][flagX] = Tile.FLAG_POLE;
  grid[2][flagX] = Tile.FLAG_TOP;

  return { tiles: grid, entities: ents, spawns: [[3, groundRow - 1]], flagX };
}

export const WORLDS: Array<{ name: string; levels: LevelDef[] }> = [
  {
    name: 'Suburban Streets',
    levels: [
      { name: '1-1  Backyard Breakout', world: 1, level: 1, bg: 'suburb', width: 180, build: level1_1 },
      { name: '1-2  Alley Run', world: 1, level: 2, bg: 'suburb', width: 160, build: level1_2 },
      { name: '1-3  Trash King', world: 1, level: 3, bg: 'suburb', width: 100, build: level1_3_boss, bossLevel: true },
    ],
  },
  {
    name: 'The Junkyard',
    levels: [
      { name: '2-1  Scrap Heap', world: 2, level: 1, bg: 'junkyard', width: 180, build: level2_1 },
      { name: '2-2  Split Path', world: 2, level: 2, bg: 'junkyard', width: 170, build: level2_2 },
      { name: '2-3  Junk Boss', world: 2, level: 3, bg: 'junkyard', width: 110, build: level2_3_boss, bossLevel: true },
    ],
  },
  {
    name: 'Downtown',
    levels: [
      { name: '3-1  Rooftop Chase', world: 3, level: 1, bg: 'downtown', width: 200, build: level3_1 },
      { name: '3-2  The Catcher', world: 3, level: 2, bg: 'downtown', width: 120, build: level3_2_boss, bossLevel: true },
    ],
  },
];

export const ALL_LEVELS: LevelDef[] = WORLDS.flatMap((w) => w.levels);

export function buildLevel(def: LevelDef): Level {
  const data = def.build();
  return { def, tiles: data.tiles, rows: data.tiles.length, cols: data.tiles[0].length };
}

// ── Collision helpers ───────────────────────────────────────────────────────
const EPS = 0.001;

export interface AABB {
  x: number; y: number; w: number; h: number;
}

export function playerAABB(p: Player): AABB {
  const h = powerHeight(p.power);
  return { x: p.x - PW / 2, y: p.y - h, w: PW, h: p.ducking && p.power !== 'small' ? PH_SMALL : h };
}

function overlaps(a: AABB, b: AABB): boolean {
  return a.x < b.x + b.w && a.x + a.w > b.x && a.y < b.y + b.h && a.y + a.h > b.y;
}

function tileAABB(col: number, row: number): AABB {
  return { x: col * T, y: row * T, w: T, h: T };
}

/** Check if a point is inside a solid tile */
function pointSolid(level: Level, px: number, py: number): boolean {
  const col = Math.floor(px / T);
  const row = Math.floor(py / T);
  return isSolid(tileAt(level, col, row));
}

/** Resolve horizontal collisions — push player out of walls. Returns tiles hit. */
function resolveX(p: Player, level: Level): void {
  const h = p.ducking && p.power !== 'small' ? PH_SMALL : powerHeight(p.power);
  const left = p.x - PW / 2;
  const right = p.x + PW / 2;
  const top = p.y - h;
  const bot = p.y - EPS;

  const colL = Math.floor(left / T);
  const colR = Math.floor((right - EPS) / T);
  const rowT = Math.floor(top / T);
  const rowB = Math.floor(bot / T);

  for (let r = rowT; r <= rowB; r++) {
    // Moving right: check right edge
    if (p.vx > 0 && isSolid(tileAt(level, colR, r))) {
      p.x = colR * T - PW / 2;
      p.vx = 0;
      break;
    }
    // Moving left: check left edge
    if (p.vx < 0 && isSolid(tileAt(level, colL, r))) {
      p.x = (colL + 1) * T + PW / 2;
      p.vx = 0;
      break;
    }
  }
}

/** Resolve vertical collisions — land on floors, bonk ceilings. Returns hit tiles. */
interface VertHit { col: number; row: number; tile: Tile; side: 'top' | 'bottom' }
function resolveY(p: Player, level: Level): VertHit[] {
  const h = p.ducking && p.power !== 'small' ? PH_SMALL : powerHeight(p.power);
  const left = p.x - PW / 2 + EPS;
  const right = p.x + PW / 2 - EPS;
  const top = p.y - h;
  const bot = p.y;
  const hits: VertHit[] = [];

  const colL = Math.floor(left / T);
  const colR = Math.floor((right - EPS) / T);

  if (p.vy > 0) {
    // Falling: check feet
    const rowFeet = Math.floor(bot / T);
    for (let c = colL; c <= colR; c++) {
      const t = tileAt(level, c, rowFeet);
      if (isSolid(t)) {
        p.y = rowFeet * T;
        p.vy = 0;
        p.grounded = true;
        hits.push({ col: c, row: rowFeet, tile: t, side: 'top' });
      } else if (isPlatform(t) && p.y - p.vy * (1 / 60) <= rowFeet * T + EPS) {
        // One-way platform: only land if was above it last frame
        p.y = rowFeet * T;
        p.vy = 0;
        p.grounded = true;
      }
    }
  } else if (p.vy < 0) {
    // Rising: check head
    const rowHead = Math.floor(top / T);
    for (let c = colL; c <= colR; c++) {
      const t = tileAt(level, c, rowHead);
      if (isSolid(t)) {
        p.y = (rowHead + 1) * T + h;
        p.vy = 0;
        hits.push({ col: c, row: rowHead, tile: t, side: 'bottom' });
      }
    }
  }
  return hits;
}

// ── Main physics step ───────────────────────────────────────────────────────
export interface Input {
  left: boolean;
  right: boolean;
  jump: boolean;
  run: boolean;
  down: boolean;
}

export interface StepResult {
  headHits: VertHit[];
  died: boolean;
  scored: Array<{ playerId: number; points: number; x: number; y: number }>;
  coinCollected: boolean;
  powerupCollected: ItemKind | null;
  enemyStomped: boolean;
  bossDefeated: boolean;
  reachedFlag: boolean;
}

export function stepPlayer(p: Player, input: Input, level: Level, dt: number): StepResult {
  const result: StepResult = {
    headHits: [], died: false, scored: [], coinCollected: false,
    powerupCollected: null, enemyStomped: false, bossDefeated: false,
    reachedFlag: false,
  };

  if (p.dead || p.finished) return result;

  // Invincibility timer
  if (p.invincible > 0) p.invincible = Math.max(0, p.invincible - dt);

  // Shoot cooldown
  if (p.shootCooldown > 0) p.shootCooldown -= dt;

  // Ducking
  p.ducking = input.down && p.grounded && p.power !== 'small';

  // Horizontal movement
  const maxV = input.run ? RUN_MAX : WALK_MAX;
  const accel = p.grounded ? GROUND_ACCEL : AIR_ACCEL;

  if (input.left && !p.ducking) {
    if (p.vx > 0 && p.grounded) {
      // Skidding
      p.vx -= SKID_DECEL * dt;
      p.skidding = true;
    } else {
      p.vx -= accel * dt;
      p.skidding = false;
    }
    p.facing = -1;
  } else if (input.right && !p.ducking) {
    if (p.vx < 0 && p.grounded) {
      p.vx += SKID_DECEL * dt;
      p.skidding = true;
    } else {
      p.vx += accel * dt;
      p.skidding = false;
    }
    p.facing = 1;
  } else {
    p.skidding = false;
    if (p.grounded) {
      // Decelerate
      if (p.vx > 0) p.vx = Math.max(0, p.vx - GROUND_DECEL * dt);
      else if (p.vx < 0) p.vx = Math.min(0, p.vx + GROUND_DECEL * dt);
    }
  }

  // Clamp speed
  p.vx = Math.max(-maxV, Math.min(maxV, p.vx));

  // Jump
  if (input.jump && p.grounded && !p.jumpHeld) {
    p.vy = -JUMP_V0;
    p.grounded = false;
    p.jumpHeld = true;
  }
  if (!input.jump) {
    p.jumpHeld = false;
    // Variable jump: cut velocity when releasing
    if (p.vy < -JUMP_CUT) p.vy = -JUMP_CUT;
  }

  // Gravity
  if (!p.grounded) {
    p.vy += GRAVITY * dt;
    if (p.vy > FALL_MAX) p.vy = FALL_MAX;
  }

  // Tail float
  if (p.power === 'tail' && !p.grounded && p.vy > 0 && input.jump) {
    p.vy = Math.min(p.vy, 2.5); // slow float
  }

  // Move X
  p.grounded = false;
  p.x += p.vx * T * dt;
  resolveX(p, level);

  // Move Y
  p.y += p.vy * T * dt;
  const hits = resolveY(p, level);
  result.headHits = hits.filter((h) => h.side === 'bottom');

  // Check standing on ground (re-check if not set by resolveY)
  if (!p.grounded) {
    const left = p.x - PW / 2 + EPS;
    const right = p.x + PW / 2 - EPS;
    const feet = p.y + EPS;
    const colL = Math.floor(left / T);
    const colR = Math.floor((right - EPS) / T);
    const rowFeet = Math.floor(feet / T);
    for (let c = colL; c <= colR; c++) {
      const t = tileAt(level, c, rowFeet);
      if (isSolid(t) || isPlatform(t)) {
        if (Math.abs(p.y - rowFeet * T) < 2) {
          p.grounded = true;
          p.y = rowFeet * T;
          break;
        }
      }
    }
  }

  // Clamp to level bounds
  if (p.x < PW / 2) { p.x = PW / 2; p.vx = Math.max(0, p.vx); }
  if (p.x > level.cols * T - PW / 2) { p.x = level.cols * T - PW / 2; p.vx = Math.min(0, p.vx); }

  // Fell off bottom
  if (p.y > level.rows * T + T * 2) {
    result.died = true;
  }

  // Animation
  p.animTimer += dt;
  if (p.grounded) {
    if (Math.abs(p.vx) > 0.5) {
      if (p.animTimer > 0.08) { p.animFrame = (p.animFrame + 1) % 4; p.animTimer = 0; }
    } else {
      p.animFrame = 0;
    }
  }

  // Check flag
  const flagCol = Math.floor(p.x / T);
  const flagRow = Math.floor((p.y - powerHeight(p.power) / 2) / T);
  if (tileAt(level, flagCol, flagRow) === Tile.FLAG_POLE || tileAt(level, flagCol, flagRow) === Tile.FLAG_TOP) {
    result.reachedFlag = true;
  }

  return result;
}

// ── Entity step ─────────────────────────────────────────────────────────────
export function stepEntity(e: Entity, level: Level, players: Player[], dt: number): void {
  if (!e.alive) return;

  // Timers
  if (e.timer > 0 && e.kind !== 'coin_pickup') {
    e.timer -= dt;
    if (e.timer <= 0 && (e.kind === 'brick_particle' || e.kind === 'score_popup')) {
      e.alive = false;
      return;
    }
  }
  if (e.kind === 'coin_pickup' && e.timer > 0) {
    e.timer -= dt;
    if (e.timer <= 0 && e.subKind === 'coin') { e.alive = false; return; }
  }

  // Animation
  e.frame += dt * 4;

  // Gravity for enemies, items, particles
  if (e.kind === 'enemy' || e.kind === 'item' || e.kind === 'brick_particle') {
    if (e.subKind !== 'crow') {
      e.vy += GRAVITY * dt;
      if (e.vy > FALL_MAX) e.vy = FALL_MAX;
    }
  }
  if (e.kind === 'coin_pickup' && e.subKind === 'coin') {
    e.vy += GRAVITY * dt;
  }
  if (e.kind === 'score_popup') {
    e.y += e.vy * T * dt;
    return;
  }

  // Move
  e.x += e.vx * T * dt;
  e.y += e.vy * T * dt;

  // Floating coins don't need collision
  if (e.kind === 'coin_pickup' && e.subKind === 'floating_coin') return;

  // Ground collision for enemies and items
  if (e.kind === 'enemy' || e.kind === 'item') {
    // Floor
    const feetRow = Math.floor(e.y / T);
    const col = Math.floor(e.x / T);
    if (feetRow >= 0 && feetRow < level.rows) {
      if (isSolid(tileAt(level, col, feetRow))) {
        e.y = feetRow * T;
        e.vy = e.subKind === 'mask' ? -STAR_BOUNCE_V : 0;
        e.grounded = true;
      } else {
        e.grounded = false;
      }
    }

    // Walls
    const halfW = e.w / 2;
    const leftCol = Math.floor((e.x - halfW) / T);
    const rightCol = Math.floor((e.x + halfW - EPS) / T);
    const bodyRow = Math.floor((e.y - e.h / 2) / T);
    if (e.vx < 0 && isSolid(tileAt(level, leftCol, bodyRow))) {
      e.vx = -e.vx;
      e.facing = 1;
    } else if (e.vx > 0 && isSolid(tileAt(level, rightCol, bodyRow))) {
      e.vx = -e.vx;
      e.facing = -1;
    }

    // Turn at ledges (enemies only, not items)
    if (e.kind === 'enemy' && e.grounded && e.subKind !== 'crow' && e.subKind !== 'boss') {
      const aheadCol = e.vx > 0 ? Math.floor((e.x + halfW + 2) / T) : Math.floor((e.x - halfW - 2) / T);
      const belowRow = Math.floor(e.y / T);
      if (!isSolid(tileAt(level, aheadCol, belowRow)) && !isPlatform(tileAt(level, aheadCol, belowRow))) {
        e.vx = -e.vx;
        e.facing = e.vx > 0 ? 1 : -1;
      }
    }

    // Crow: fly in a sine wave
    if (e.subKind === 'crow') {
      e.vy = Math.sin(e.frame * 2) * 3;
      e.grounded = false;
    }

    // Boss AI: jump toward nearest player periodically
    if (e.subKind === 'boss') {
      e.timer += dt;
      if (e.timer > 2) {
        e.timer = 0;
        const nearest = players.filter((pp) => !pp.dead && !pp.finished)
          .sort((a, b) => Math.abs(a.x - e.x) - Math.abs(b.x - e.x))[0];
        if (nearest) {
          e.facing = nearest.x > e.x ? 1 : -1;
          e.vx = e.facing * ENEMY_SPEED * 1.5;
          if (e.grounded) e.vy = -10;
        }
      }
    }

    // Off screen bottom: die
    if (e.y > level.rows * T + T * 4) e.alive = false;
  }

  // Laser: die if off screen or hits wall
  if (e.kind === 'projectile') {
    const col = Math.floor(e.x / T);
    const row = Math.floor(e.y / T);
    if (isSolid(tileAt(level, col, row)) || e.x < 0 || e.x > level.cols * T) {
      e.alive = false;
    }
  }
}

// ── Player-entity collision ─────────────────────────────────────────────────
export function checkPlayerEntity(p: Player, e: Entity): 'stomp' | 'hurt' | 'collect' | null {
  if (!e.alive || p.dead || p.finished) return null;

  const pBox = playerAABB(p);
  const eBox: AABB = { x: e.x - e.w / 2, y: e.y - e.h, w: e.w, h: e.h };
  if (!overlaps(pBox, eBox)) return null;

  if (e.kind === 'enemy') {
    // Stomp: player falling, feet above enemy midpoint
    if (p.vy > 0 && pBox.y + pBox.h - 4 < eBox.y + eBox.h / 2 && e.stompable) {
      return 'stomp';
    }
    if (p.invincible > 0) return 'stomp'; // invincible kills enemies
    return 'hurt';
  }

  if (e.kind === 'item' || (e.kind === 'coin_pickup' && e.subKind === 'floating_coin')) {
    return 'collect';
  }

  return null;
}

export function handleStomp(p: Player, e: Entity): { killed: boolean; points: number } {
  e.hp--;
  p.vy = -STOMP_BOUNCE;
  if (e.hp <= 0) {
    e.alive = false;
    const pts = e.subKind === 'boss' ? 5000 : e.subKind === 'cat' ? 400 : e.subKind === 'crow' ? 300 : 200;
    return { killed: true, points: pts };
  }
  return { killed: false, points: 100 };
}

export function handleHurt(p: Player): boolean {
  if (p.invincible > 0) return false;
  if (p.power !== 'small') {
    p.power = 'small';
    p.invincible = 2;
    return false;
  }
  // Die
  p.dead = true;
  p.deathTimer = 1.5;
  p.vy = -10;
  p.vx = 0;
  return true;
}

export function handleCollect(p: Player, e: Entity): { item: string; points: number } {
  e.alive = false;
  if (e.subKind === 'floating_coin' || e.subKind === 'coin') {
    p.coins++;
    if (p.coins >= 100) { p.coins -= 100; p.lives++; }
    p.score += 50;
    return { item: 'coin', points: 50 };
  }
  if (e.subKind === 'trash_bag') {
    if (p.power === 'small') p.power = 'big';
    p.score += 1000;
    return { item: 'trash_bag', points: 1000 };
  }
  if (e.subKind === 'goggles') {
    p.power = 'laser';
    p.score += 1000;
    return { item: 'goggles', points: 1000 };
  }
  if (e.subKind === 'tail_leaf') {
    p.power = 'tail';
    p.score += 1000;
    return { item: 'tail_leaf', points: 1000 };
  }
  if (e.subKind === 'mask') {
    p.invincible = INVINCIBLE_TIME;
    p.score += 2000;
    return { item: 'mask', points: 2000 };
  }
  if (e.subKind === 'oneup') {
    p.lives++;
    return { item: 'oneup', points: 0 };
  }
  return { item: e.subKind, points: 0 };
}

// ── Block hit logic ─────────────────────────────────────────────────────────
export function hitBlock(level: Level, col: number, row: number, power: PowerState): Entity[] {
  const t = tileAt(level, col, row);
  const spawned: Entity[] = [];
  const cx = col * T + T / 2;
  const cy = row * T;

  if (t === Tile.QUESTION) {
    setTile(level, col, row, Tile.USED_BOX);
    spawned.push(spawnCoinPickup(cx, cy));
  } else if (t === Tile.POWERUP_BOX) {
    setTile(level, col, row, Tile.USED_BOX);
    // Spawn power-up based on current state
    if (power === 'small') {
      spawned.push(spawnItem('trash_bag', cx, cy));
    } else if (power === 'big') {
      spawned.push(spawnItem('goggles', cx, cy));
    } else if (power === 'laser' || power === 'tail') {
      spawned.push(spawnItem('mask', cx, cy));
    }
  } else if (t === Tile.BRICK) {
    if (power !== 'small') {
      setTile(level, col, row, Tile.AIR);
      spawned.push(...spawnBrickParticle(cx, cy));
    } else {
      // Small can't break bricks — just bonk
    }
  } else if (t === Tile.HIDDEN) {
    setTile(level, col, row, Tile.USED_BOX);
    spawned.push(spawnItem('oneup', cx, cy));
  }

  return spawned;
}

// ── Laser-entity collision ──────────────────────────────────────────────────
export function checkLaserEntity(laser: Entity, target: Entity): boolean {
  if (!laser.alive || !target.alive || target.kind !== 'enemy') return false;
  const lBox: AABB = { x: laser.x - laser.w / 2, y: laser.y - laser.h / 2, w: laser.w, h: laser.h };
  const eBox: AABB = { x: target.x - target.w / 2, y: target.y - target.h, w: target.w, h: target.h };
  return overlaps(lBox, eBox);
}

// ── Multiplayer modes ───────────────────────────────────────────────────────
export type MultiplayerMode = 'single' | 'turns' | 'coop';

export const PLAYER_COLORS = ['#6688cc', '#cc6644'];
export const PLAYER_NAMES = ['Bandit', 'Rascal'];
