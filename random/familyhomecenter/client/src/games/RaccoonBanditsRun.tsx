import { useEffect, useRef, useCallback, useState } from 'react';
import { FullscreenButton, useFullscreen } from '../utils/fullscreen.js';
import {
  T, VIEW_COLS, VIEW_ROWS, VW, VH,
  Tile, isSolid, isPlatform,
  WALK_MAX, RUN_MAX,
  GRAVITY, JUMP_V0, STOMP_BOUNCE, LASER_SPEED,
  PW, PH_SMALL, PH_BIG, powerHeight,
  type Player, type Entity, type Level, type LevelDef, type Input, type Dir,
  type PowerState, type MultiplayerMode, type ItemKind, type EnemyKind,
  newPlayer, buildLevel, tileAt, stepPlayer, stepEntity,
  checkPlayerEntity, handleStomp, handleHurt, handleCollect,
  hitBlock, checkLaserEntity, spawnLaser, spawnScorePopup,
  ALL_LEVELS, WORLDS, PLAYER_COLORS, PLAYER_NAMES,
} from './raccoonLogic.js';

// ── Pixel-art sprite data ───────────────────────────────────────────────────
// Each sprite is a 2D array of color strings ('' = transparent).
// Drawn at 1:1 on the virtual canvas (16×16 tiles), then scaled up for display.

type Sprite = string[][];

// Raccoon body colors
const FUR = '#8a8a8a';
const FUR_D = '#5e5e5e';
const FUR_L = '#b0b0b0';
const MASK = '#1a1a1a';
const SNOUT = '#c8a882';
const NOSE = '#222';
const EYE_W = '#fff';
const EYE = '#111';
const EAR_IN = '#d4a0a0';
const BELLY = '#c4bfb4';
const TAIL1 = '#6e6e6e';
const TAIL2 = '#3a3a3a';
const PAWS = '#3e3e3e';
const GOGGLES = '#e02020';
const GOGGLE_LENS = '#ff6666';
const TAIL_POWER = '#d4a44a';

function makeRaccoonSmall(facing: Dir, frame: number, power: PowerState, invFlash: boolean): Sprite {
  if (invFlash) return makeFlashSprite(14, 14);
  // 14×14 pixel raccoon, well-proportioned
  const s: Sprite = Array.from({ length: 14 }, () => new Array(14).fill(''));
  const f = facing === 1;
  const walkCycle = frame % 4;

  // Ears (row 0-1)
  const eL = f ? 2 : 9;
  const eR = f ? 9 : 2;
  s[0][eL] = FUR_D; s[0][eL + 1] = FUR_D;
  s[0][eR] = FUR_D; s[0][eR + 1] = FUR_D;
  s[1][eL] = FUR; s[1][eL + 1] = EAR_IN;
  s[1][eR] = EAR_IN; s[1][eR + 1] = FUR;

  // Head (rows 1-5): rounded
  for (let x = 3; x <= 10; x++) s[1][x] = FUR;
  for (let x = 2; x <= 11; x++) { s[2][x] = FUR; s[3][x] = FUR; s[4][x] = FUR; }
  for (let x = 3; x <= 10; x++) s[5][x] = FUR;

  // Eye mask band (row 2-3)
  for (let x = 2; x <= 11; x++) { s[2][x] = MASK; s[3][x] = MASK; }
  // Eyes in mask
  const eyeL = f ? 4 : 8;
  const eyeR = f ? 8 : 4;
  s[2][eyeL] = EYE_W; s[2][eyeL + 1] = EYE;
  s[2][eyeR] = EYE; s[2][eyeR + 1] = EYE_W;
  s[3][eyeL] = EYE_W; s[3][eyeL + 1] = EYE;
  s[3][eyeR] = EYE; s[3][eyeR + 1] = EYE_W;

  // Goggles overlay
  if (power === 'laser') {
    s[2][eyeL - 1] = GOGGLES; s[2][eyeR + 2] = GOGGLES;
    s[3][eyeL - 1] = GOGGLES; s[3][eyeR + 2] = GOGGLES;
    s[2][eyeL] = GOGGLE_LENS; s[2][eyeL + 1] = GOGGLE_LENS;
    s[2][eyeR] = GOGGLE_LENS; s[2][eyeR + 1] = GOGGLE_LENS;
    s[3][eyeL] = GOGGLE_LENS; s[3][eyeL + 1] = GOGGLE_LENS;
    s[3][eyeR] = GOGGLE_LENS; s[3][eyeR + 1] = GOGGLE_LENS;
  }

  // Snout / nose (row 4)
  s[4][6] = SNOUT; s[4][7] = SNOUT;
  s[4][f ? 7 : 6] = NOSE;

  // Body (rows 6-9)
  for (let y = 6; y <= 9; y++) {
    for (let x = 4; x <= 9; x++) s[y][x] = FUR;
  }
  // Belly
  for (let y = 7; y <= 9; y++) {
    s[y][5] = BELLY; s[y][6] = BELLY; s[y][7] = BELLY; s[y][8] = BELLY;
  }
  s[6][5] = FUR_D; s[6][8] = FUR_D; // shoulders

  // Arms (simple, based on walk frame)
  const armY = walkCycle < 2 ? 7 : 8;
  s[armY][3] = PAWS;
  s[armY][10] = PAWS;

  // Legs (animated walk)
  if (walkCycle === 0 || walkCycle === 2) {
    s[10][4] = FUR_D; s[10][5] = FUR_D; s[10][8] = FUR_D; s[10][9] = FUR_D;
    s[11][4] = PAWS; s[11][5] = PAWS; s[11][8] = PAWS; s[11][9] = PAWS;
  } else if (walkCycle === 1) {
    s[10][3] = FUR_D; s[10][4] = FUR_D; s[10][9] = FUR_D; s[10][10] = FUR_D;
    s[11][3] = PAWS; s[11][4] = PAWS; s[11][9] = PAWS; s[11][10] = PAWS;
  } else {
    s[10][5] = FUR_D; s[10][6] = FUR_D; s[10][7] = FUR_D; s[10][8] = FUR_D;
    s[11][5] = PAWS; s[11][6] = PAWS; s[11][7] = PAWS; s[11][8] = PAWS;
  }

  // Tail (row 8-11, behind body)
  const tx = f ? 1 : 11;
  s[7][tx] = TAIL1; s[7][tx + 1] = TAIL2;
  s[8][tx] = TAIL2; s[8][tx + 1] = TAIL1;
  s[9][tx] = TAIL1;
  if (power === 'tail') {
    s[6][tx] = TAIL_POWER; s[7][tx] = TAIL_POWER;
    s[8][tx] = TAIL_POWER; s[9][tx] = TAIL_POWER;
    s[6][tx + (f ? -1 : 1)] = TAIL_POWER;
  }

  return s;
}

function makeRaccoonBig(facing: Dir, frame: number, power: PowerState, invFlash: boolean): Sprite {
  if (invFlash) return makeFlashSprite(16, 28);
  // 16×28 pixel raccoon — taller, more detailed
  const s: Sprite = Array.from({ length: 28 }, () => new Array(16).fill(''));
  const f = facing === 1;
  const walkCycle = frame % 4;

  // Ears (row 0-2)
  const eL = f ? 2 : 11;
  const eR = f ? 11 : 2;
  s[0][eL] = FUR_D; s[0][eL + 1] = FUR_D; s[0][eL + 2] = FUR_D;
  s[0][eR] = FUR_D; s[0][eR + 1] = FUR_D; s[0][eR + 2] = FUR_D;
  s[1][eL] = FUR; s[1][eL + 1] = EAR_IN; s[1][eL + 2] = FUR;
  s[1][eR] = FUR; s[1][eR + 1] = EAR_IN; s[1][eR + 2] = FUR;

  // Head (rows 2-8)
  for (let y = 2; y <= 8; y++) {
    const inset = y === 2 || y === 8 ? 4 : y <= 3 ? 3 : 2;
    for (let x = inset; x < 16 - inset; x++) s[y][x] = FUR;
  }

  // Eye mask (rows 4-6)
  for (let y = 4; y <= 6; y++) {
    for (let x = 2; x <= 13; x++) s[y][x] = MASK;
  }
  // Eyes (3px wide each)
  const eyeL = f ? 4 : 10;
  const eyeR = f ? 10 : 4;
  for (let y = 4; y <= 5; y++) {
    s[y][eyeL] = EYE_W; s[y][eyeL + 1] = EYE; s[y][eyeL + 2] = EYE_W;
    s[y][eyeR] = EYE_W; s[y][eyeR + 1] = EYE; s[y][eyeR + 2] = EYE_W;
  }

  if (power === 'laser') {
    for (let y = 4; y <= 6; y++) {
      s[y][eyeL - 1] = GOGGLES; s[y][eyeR + 3] = GOGGLES;
    }
    for (let y = 4; y <= 5; y++) {
      s[y][eyeL] = GOGGLE_LENS; s[y][eyeL + 1] = GOGGLE_LENS; s[y][eyeL + 2] = GOGGLE_LENS;
      s[y][eyeR] = GOGGLE_LENS; s[y][eyeR + 1] = GOGGLE_LENS; s[y][eyeR + 2] = GOGGLE_LENS;
    }
  }

  // Snout (rows 6-7)
  for (let x = 5; x <= 10; x++) s[7][x] = SNOUT;
  for (let x = 6; x <= 9; x++) s[6][x] = SNOUT;
  s[7][f ? 8 : 7] = NOSE; s[7][f ? 9 : 6] = NOSE;

  // Body (rows 9-20)
  for (let y = 9; y <= 20; y++) {
    const inset = y <= 10 ? 3 : y >= 19 ? 5 : 4;
    for (let x = inset; x < 16 - inset; x++) s[y][x] = FUR;
  }
  // Belly patch
  for (let y = 11; y <= 18; y++) {
    for (let x = 5; x <= 10; x++) s[y][x] = BELLY;
  }
  s[9][4] = FUR_D; s[9][11] = FUR_D;
  s[10][3] = FUR_D; s[10][12] = FUR_D;

  // Arms
  const armY = 12 + (walkCycle % 2);
  for (let dy = 0; dy < 3; dy++) {
    s[armY + dy][2] = FUR_D; s[armY + dy][3] = FUR_D;
    s[armY + dy][12] = FUR_D; s[armY + dy][13] = FUR_D;
  }
  s[armY + 3][2] = PAWS; s[armY + 3][3] = PAWS;
  s[armY + 3][12] = PAWS; s[armY + 3][13] = PAWS;

  // Legs (animated)
  const legBase = 21;
  if (walkCycle === 0 || walkCycle === 2) {
    for (let dy = 0; dy < 4; dy++) {
      s[legBase + dy][4] = FUR_D; s[legBase + dy][5] = FUR_D; s[legBase + dy][6] = FUR_D;
      s[legBase + dy][9] = FUR_D; s[legBase + dy][10] = FUR_D; s[legBase + dy][11] = FUR_D;
    }
    for (let dy = 4; dy < 6; dy++) {
      s[legBase + dy][4] = PAWS; s[legBase + dy][5] = PAWS; s[legBase + dy][6] = PAWS;
      s[legBase + dy][9] = PAWS; s[legBase + dy][10] = PAWS; s[legBase + dy][11] = PAWS;
    }
  } else if (walkCycle === 1) {
    for (let dy = 0; dy < 4; dy++) {
      s[legBase + dy][3] = FUR_D; s[legBase + dy][4] = FUR_D; s[legBase + dy][5] = FUR_D;
      s[legBase + dy][10] = FUR_D; s[legBase + dy][11] = FUR_D; s[legBase + dy][12] = FUR_D;
    }
    for (let dy = 4; dy < 6; dy++) {
      s[legBase + dy][3] = PAWS; s[legBase + dy][4] = PAWS;
      s[legBase + dy][11] = PAWS; s[legBase + dy][12] = PAWS;
    }
  } else {
    for (let dy = 0; dy < 4; dy++) {
      s[legBase + dy][5] = FUR_D; s[legBase + dy][6] = FUR_D; s[legBase + dy][7] = FUR_D;
      s[legBase + dy][8] = FUR_D; s[legBase + dy][9] = FUR_D; s[legBase + dy][10] = FUR_D;
    }
    for (let dy = 4; dy < 6; dy++) {
      s[legBase + dy][5] = PAWS; s[legBase + dy][6] = PAWS; s[legBase + dy][7] = PAWS;
      s[legBase + dy][8] = PAWS; s[legBase + dy][9] = PAWS; s[legBase + dy][10] = PAWS;
    }
  }

  // Tail
  const tx = f ? 0 : 14;
  for (let dy = 0; dy < 6; dy++) {
    const c = dy % 2 === 0 ? TAIL1 : TAIL2;
    s[10 + dy][tx] = c; s[10 + dy][tx + 1] = c;
  }
  if (power === 'tail') {
    for (let dy = 0; dy < 8; dy++) {
      s[8 + dy][tx] = TAIL_POWER; s[8 + dy][tx + 1] = TAIL_POWER;
      if (dy < 4) s[8 + dy][tx + (f ? -1 : 2)] = TAIL_POWER;
    }
  }

  return s;
}

function makeFlashSprite(w: number, h: number): Sprite {
  return Array.from({ length: h }, () => new Array(w).fill('#ffffff88'));
}

// ── Enemy sprites ───────────────────────────────────────────────────────────
const RAT_BODY = '#7a5a3a';
const RAT_DARK = '#5a3a1a';
const RAT_BELLY = '#c8a888';
const RAT_EYE = '#ff2222';
const RAT_TAIL = '#8a6a4a';

function makeRatSprite(facing: Dir, frame: number): Sprite {
  const s: Sprite = Array.from({ length: 14 }, () => new Array(14).fill(''));
  const f = facing === 1;
  const walk = frame % 2;
  // Body
  for (let y = 4; y <= 10; y++) {
    const inset = y <= 5 || y >= 10 ? 4 : 3;
    for (let x = inset; x < 14 - inset; x++) s[y][x] = RAT_BODY;
  }
  // Head
  for (let x = (f ? 8 : 1); x < (f ? 13 : 6); x++) {
    s[3][x] = RAT_BODY; s[4][x] = RAT_BODY; s[5][x] = RAT_BODY;
  }
  // Ears
  s[2][f ? 9 : 4] = RAT_DARK; s[2][f ? 11 : 2] = RAT_DARK;
  // Eye
  s[4][f ? 11 : 2] = RAT_EYE;
  // Nose
  s[5][f ? 12 : 1] = RAT_DARK;
  // Belly
  for (let y = 7; y <= 9; y++) for (let x = 5; x <= 8; x++) s[y][x] = RAT_BELLY;
  // Legs
  const legOff = walk === 0 ? 0 : 1;
  s[11][4 - legOff] = RAT_DARK; s[11][5 - legOff] = RAT_DARK;
  s[11][8 + legOff] = RAT_DARK; s[11][9 + legOff] = RAT_DARK;
  s[12][4 - legOff] = RAT_DARK; s[12][9 + legOff] = RAT_DARK;
  // Tail
  const tx = f ? 1 : 11;
  s[8][tx] = RAT_TAIL; s[9][tx] = RAT_TAIL; s[9][tx + (f ? -1 : 1)] = RAT_TAIL;
  return s;
}

const CAT_BODY = '#e88833';
const CAT_DARK = '#bb6622';
const CAT_WHITE = '#f0e0d0';
const CAT_EYE = '#44cc44';

function makeCatSprite(facing: Dir, frame: number): Sprite {
  const s: Sprite = Array.from({ length: 14 }, () => new Array(14).fill(''));
  const f = facing === 1;
  const walk = frame % 2;
  // Body
  for (let y = 4; y <= 10; y++) {
    const inset = y <= 5 || y >= 10 ? 3 : 2;
    for (let x = inset; x < 14 - inset; x++) s[y][x] = CAT_BODY;
  }
  // Stripes
  for (let y = 5; y <= 9; y += 2) { s[y][3] = CAT_DARK; s[y][10] = CAT_DARK; }
  // Head
  for (let x = (f ? 8 : 1); x < (f ? 14 : 7); x++) {
    s[2][x] = CAT_BODY; s[3][x] = CAT_BODY; s[4][x] = CAT_BODY;
  }
  // Ears (pointy)
  s[1][f ? 9 : 4] = CAT_BODY; s[0][f ? 9 : 4] = CAT_DARK;
  s[1][f ? 12 : 1] = CAT_BODY; s[0][f ? 12 : 1] = CAT_DARK;
  // Eyes
  s[3][f ? 10 : 3] = CAT_EYE; s[3][f ? 12 : 1] = CAT_EYE;
  // Nose
  s[4][f ? 13 : 0] = '#ff8888';
  // White belly
  for (let y = 7; y <= 9; y++) for (let x = 5; x <= 8; x++) s[y][x] = CAT_WHITE;
  // Legs
  const lo = walk === 0 ? 0 : 1;
  s[11][3 - lo] = CAT_DARK; s[11][4 - lo] = CAT_DARK;
  s[11][9 + lo] = CAT_DARK; s[11][10 + lo] = CAT_DARK;
  s[12][3 - lo] = CAT_DARK; s[12][10 + lo] = CAT_DARK;
  // Tail
  const tx = f ? 0 : 12;
  s[6][tx] = CAT_BODY; s[5][tx] = CAT_BODY; s[4][tx + (f ? 0 : 1)] = CAT_BODY;
  return s;
}

const POSSUM_BODY = '#aaa';
const POSSUM_DARK = '#777';
const POSSUM_FACE = '#e8d8c8';
const POSSUM_EYE = '#222';

function makePossumSprite(facing: Dir, frame: number): Sprite {
  const s: Sprite = Array.from({ length: 14 }, () => new Array(14).fill(''));
  const f = facing === 1;
  for (let y = 3; y <= 10; y++) {
    const inset = y <= 4 || y >= 10 ? 4 : 3;
    for (let x = inset; x < 14 - inset; x++) s[y][x] = POSSUM_BODY;
  }
  // Head
  for (let x = (f ? 8 : 1); x < (f ? 13 : 6); x++) {
    s[3][x] = POSSUM_BODY; s[4][x] = POSSUM_FACE; s[5][x] = POSSUM_FACE;
  }
  // Eyes
  s[4][f ? 10 : 3] = POSSUM_EYE; s[4][f ? 11 : 2] = POSSUM_EYE;
  // Ears
  s[2][f ? 9 : 4] = POSSUM_DARK; s[2][f ? 11 : 2] = POSSUM_DARK;
  // Legs
  const lo = (frame % 2);
  s[11][4 - lo] = POSSUM_DARK; s[11][9 + lo] = POSSUM_DARK;
  s[12][4 - lo] = POSSUM_DARK; s[12][9 + lo] = POSSUM_DARK;
  // Tail
  const tx = f ? 1 : 11;
  s[8][tx] = POSSUM_DARK; s[9][tx] = POSSUM_DARK; s[10][tx + (f ? -1 : 1)] = POSSUM_DARK;
  return s;
}

const CROW_BODY = '#1a1a2e';
const CROW_WING = '#2e2e44';
const CROW_BEAK = '#e8a020';
const CROW_EYE = '#ffcc00';

function makeCrowSprite(facing: Dir, frame: number): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(14).fill(''));
  const f = facing === 1;
  const flap = Math.floor(frame) % 3;
  // Body
  for (let y = 4; y <= 8; y++) for (let x = 4; x <= 9; x++) s[y][x] = CROW_BODY;
  // Head
  for (let x = (f ? 8 : 2); x < (f ? 12 : 6); x++) s[3][x] = CROW_BODY;
  for (let x = (f ? 8 : 2); x < (f ? 12 : 6); x++) s[4][x] = CROW_BODY;
  s[3][f ? 11 : 2] = CROW_EYE;
  s[4][f ? 12 : 1] = CROW_BEAK;
  // Wings
  const wingY = flap === 0 ? 3 : flap === 1 ? 5 : 4;
  for (let x = 1; x <= 3; x++) s[wingY][x] = CROW_WING;
  for (let x = 10; x <= 12; x++) s[wingY][x] = CROW_WING;
  // Tail feathers
  const tx = f ? 2 : 10;
  s[7][tx] = CROW_BODY; s[8][tx] = CROW_BODY;
  return s;
}

const BOSS_FUR = '#4a2a2a';
const BOSS_DARK = '#2a1a1a';
const BOSS_BELT = '#cc8800';
const BOSS_EYE = '#ff4444';

function makeBossSprite(facing: Dir, frame: number, hp: number): Sprite {
  const s: Sprite = Array.from({ length: 28 }, () => new Array(28).fill(''));
  const f = facing === 1;
  // Large body
  for (let y = 6; y <= 22; y++) {
    const inset = y <= 8 || y >= 21 ? 6 : y <= 10 ? 5 : 4;
    for (let x = inset; x < 28 - inset; x++) s[y][x] = BOSS_FUR;
  }
  // Head
  for (let y = 2; y <= 7; y++) {
    const inset = y <= 3 ? 8 : 6;
    for (let x = inset; x < 28 - inset; x++) s[y][x] = BOSS_FUR;
  }
  // Angry eyes
  const eL = f ? 10 : 16;
  const eR = f ? 16 : 10;
  s[4][eL] = BOSS_EYE; s[4][eL + 1] = BOSS_EYE;
  s[4][eR] = BOSS_EYE; s[4][eR + 1] = BOSS_EYE;
  s[3][eL + (f ? 1 : 0)] = BOSS_DARK; // angry eyebrow
  s[3][eR + (f ? 0 : 1)] = BOSS_DARK;
  // Teeth
  for (let x = 10; x <= 17; x++) s[7][x] = '#fff';
  // Belt
  for (let x = 5; x <= 22; x++) s[14][x] = BOSS_BELT;
  s[14][13] = '#ffcc00'; s[14][14] = '#ffcc00'; // buckle
  // Arms
  for (let y = 10; y <= 16; y++) {
    s[y][3] = BOSS_DARK; s[y][4] = BOSS_DARK;
    s[y][23] = BOSS_DARK; s[y][24] = BOSS_DARK;
  }
  // Legs
  for (let y = 22; y <= 26; y++) {
    s[y][8] = BOSS_DARK; s[y][9] = BOSS_DARK; s[y][10] = BOSS_DARK;
    s[y][17] = BOSS_DARK; s[y][18] = BOSS_DARK; s[y][19] = BOSS_DARK;
  }
  // Damage flashing
  if (hp <= 2) {
    for (let y = 0; y < 28; y++) for (let x = 0; x < 28; x++) {
      if (s[y][x] === BOSS_FUR && Math.floor(frame * 4) % 2 === 0) s[y][x] = '#8a4a4a';
    }
  }
  return s;
}

// ── Item sprites ────────────────────────────────────────────────────────────
function makeTrashBagSprite(): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(12).fill(''));
  // Grey trash bag shape
  for (let y = 2; y <= 10; y++) {
    const inset = y <= 3 ? 3 : y >= 10 ? 2 : 1;
    for (let x = inset; x < 12 - inset; x++) s[y][x] = '#5a5a5a';
  }
  // Tie at top
  s[1][5] = '#3a3a3a'; s[1][6] = '#3a3a3a';
  // Wrinkles
  s[5][3] = '#4a4a4a'; s[7][7] = '#4a4a4a'; s[8][4] = '#4a4a4a';
  // Shine
  s[4][3] = '#7a7a7a'; s[5][4] = '#7a7a7a';
  return s;
}

function makeGogglesSprite(frame: number): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(12).fill(''));
  const glow = Math.floor(frame * 3) % 2 === 0;
  // Red goggles
  for (let y = 3; y <= 8; y++) {
    for (let x = 1; x <= 4; x++) s[y][x] = glow ? '#ff4444' : GOGGLES;
    for (let x = 7; x <= 10; x++) s[y][x] = glow ? '#ff4444' : GOGGLES;
  }
  // Lenses
  for (let y = 4; y <= 7; y++) {
    s[y][2] = GOGGLE_LENS; s[y][3] = GOGGLE_LENS;
    s[y][8] = GOGGLE_LENS; s[y][9] = GOGGLE_LENS;
  }
  // Bridge
  s[5][5] = GOGGLES; s[5][6] = GOGGLES;
  s[6][5] = GOGGLES; s[6][6] = GOGGLES;
  // Strap
  s[5][0] = '#882222'; s[5][11] = '#882222';
  return s;
}

function makeMaskSprite(frame: number): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(12).fill(''));
  const sparkle = Math.floor(frame * 6) % 3;
  // Bandit mask (like a domino mask) with star power shimmer
  const c = ['#ffcc00', '#ffaa00', '#ff8800'][sparkle];
  for (let y = 3; y <= 8; y++) {
    const inset = y <= 4 || y >= 8 ? 2 : 1;
    for (let x = inset; x < 12 - inset; x++) s[y][x] = c;
  }
  // Eye holes
  s[5][3] = '#000'; s[5][4] = '#000'; s[6][3] = '#000'; s[6][4] = '#000';
  s[5][7] = '#000'; s[5][8] = '#000'; s[6][7] = '#000'; s[6][8] = '#000';
  return s;
}

function makeTailLeafSprite(): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(12).fill(''));
  // Raccoon tail leaf — a striped tail shape
  const colors = [TAIL_POWER, '#b88a30'];
  for (let y = 1; y <= 10; y++) {
    const w = y <= 3 ? 4 : y <= 6 ? 6 : y <= 8 ? 5 : 3;
    const startX = 6 - Math.floor(w / 2);
    for (let x = startX; x < startX + w; x++) {
      s[y][x] = colors[y % 2];
    }
  }
  s[0][5] = TAIL_POWER; s[0][6] = TAIL_POWER;
  return s;
}

function makeOneUpSprite(): Sprite {
  const s: Sprite = Array.from({ length: 12 }, () => new Array(12).fill(''));
  // Green trash can lid — 1-UP
  for (let y = 2; y <= 9; y++) {
    const inset = y <= 3 || y >= 9 ? 3 : 2;
    for (let x = inset; x < 12 - inset; x++) s[y][x] = '#44aa44';
  }
  s[1][4] = '#338833'; s[1][5] = '#338833'; s[1][6] = '#338833'; s[1][7] = '#338833';
  // "1UP" text
  s[5][3] = '#fff'; s[5][5] = '#fff'; s[5][7] = '#fff'; s[5][8] = '#fff';
  s[6][3] = '#fff'; s[6][5] = '#fff'; s[6][7] = '#fff';
  s[7][3] = '#fff'; s[7][5] = '#fff'; s[7][6] = '#fff'; s[7][7] = '#fff'; s[7][8] = '#fff';
  return s;
}

// ── Tile drawing ────────────────────────────────────────────────────────────
const SKY_COLORS: Record<string, [string, string]> = {
  suburb:    ['#6090e0', '#a0c8ff'],
  junkyard:  ['#887766', '#bbaa88'],
  downtown:  ['#2a2040', '#4a3860'],
  sewer:     ['#1a2a1a', '#2a3a2a'],
};

const GROUND_COLORS: Record<string, [string, string, string]> = {
  suburb:    ['#4caf50', '#8b6914', '#6b4914'],
  junkyard:  ['#7a7a60', '#5a5a44', '#4a4a34'],
  downtown:  ['#505060', '#3a3a44', '#2a2a34'],
  sewer:     ['#3a5a3a', '#2a4a2a', '#1a3a1a'],
};

function drawTile(ctx: CanvasRenderingContext2D, tile: Tile, x: number, y: number, bg: string, time: number) {
  const px = x * T;
  const py = y * T;

  switch (tile) {
    case Tile.GRASS: {
      const gc = GROUND_COLORS[bg] ?? GROUND_COLORS.suburb;
      ctx.fillStyle = gc[0];
      ctx.fillRect(px, py, T, 4);
      ctx.fillStyle = gc[1];
      ctx.fillRect(px, py + 4, T, T - 4);
      // Grass detail
      ctx.fillStyle = '#5cbf60';
      for (let gx = 1; gx < T; gx += 4) {
        ctx.fillRect(px + gx, py, 2, 2);
      }
      break;
    }
    case Tile.GROUND: {
      const gc = GROUND_COLORS[bg] ?? GROUND_COLORS.suburb;
      ctx.fillStyle = gc[2];
      ctx.fillRect(px, py, T, T);
      // Dirt texture
      ctx.fillStyle = gc[1];
      ctx.fillRect(px + 2, py + 3, 3, 2);
      ctx.fillRect(px + 10, py + 8, 2, 2);
      break;
    }
    case Tile.BRICK: {
      ctx.fillStyle = '#c06030';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#d08040';
      ctx.fillRect(px + 1, py + 1, 6, 6);
      ctx.fillRect(px + 9, py + 1, 6, 6);
      ctx.fillRect(px + 1, py + 9, 6, 6);
      ctx.fillRect(px + 9, py + 9, 6, 6);
      ctx.fillStyle = '#a04020';
      ctx.fillRect(px, py + 7, T, 2);
      ctx.fillRect(px + 7, py, 2, T);
      break;
    }
    case Tile.QUESTION:
    case Tile.POWERUP_BOX: {
      const bounce = Math.sin(time * 4) * 1;
      ctx.fillStyle = '#e8b830';
      ctx.fillRect(px, py + bounce, T, T);
      ctx.fillStyle = '#f8d858';
      ctx.fillRect(px + 1, py + 1 + bounce, T - 2, T - 2);
      // Question mark
      ctx.fillStyle = '#885500';
      ctx.fillRect(px + 5, py + 3 + bounce, 6, 2);
      ctx.fillRect(px + 9, py + 5 + bounce, 2, 2);
      ctx.fillRect(px + 6, py + 7 + bounce, 4, 2);
      ctx.fillRect(px + 6, py + 9 + bounce, 2, 2);
      ctx.fillRect(px + 6, py + 12 + bounce, 2, 2);
      // Shine
      ctx.fillStyle = '#fff8';
      ctx.fillRect(px + 1, py + 1 + bounce, 2, 2);
      break;
    }
    case Tile.USED_BOX: {
      ctx.fillStyle = '#604830';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#705838';
      ctx.fillRect(px + 1, py + 1, T - 2, T - 2);
      break;
    }
    case Tile.PIPE_TL: {
      ctx.fillStyle = '#305830';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#408040';
      ctx.fillRect(px, py, T, T);
      // Garbage can lid rim
      ctx.fillStyle = '#508850';
      ctx.fillRect(px, py, T, 4);
      ctx.fillStyle = '#306030';
      ctx.fillRect(px, py + 4, T, 2);
      // Handle
      ctx.fillStyle = '#607060';
      ctx.fillRect(px + 4, py, 4, 2);
      break;
    }
    case Tile.PIPE_TR: {
      ctx.fillStyle = '#408040';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#508850';
      ctx.fillRect(px, py, T, 4);
      ctx.fillStyle = '#306030';
      ctx.fillRect(px, py + 4, T, 2);
      ctx.fillStyle = '#607060';
      ctx.fillRect(px + 8, py, 4, 2);
      break;
    }
    case Tile.PIPE_BL:
    case Tile.PIPE_BR: {
      ctx.fillStyle = '#408040';
      ctx.fillRect(px, py, T, T);
      // Vertical ridges
      ctx.fillStyle = '#306030';
      ctx.fillRect(px + 2, py, 1, T);
      ctx.fillRect(px + T - 3, py, 1, T);
      // Shine
      ctx.fillStyle = '#509050';
      ctx.fillRect(px + 5, py, 2, T);
      break;
    }
    case Tile.PLATFORM: {
      ctx.fillStyle = '#886644';
      ctx.fillRect(px, py, T, 4);
      ctx.fillStyle = '#aa8866';
      ctx.fillRect(px + 1, py, T - 2, 2);
      // Support dots
      ctx.fillStyle = '#664422';
      ctx.fillRect(px + 2, py + 4, 2, 4);
      ctx.fillRect(px + T - 4, py + 4, 2, 4);
      break;
    }
    case Tile.FLAG_POLE: {
      ctx.fillStyle = '#888';
      ctx.fillRect(px + 7, py, 2, T);
      break;
    }
    case Tile.FLAG_TOP: {
      ctx.fillStyle = '#888';
      ctx.fillRect(px + 7, py + 4, 2, T - 4);
      // Flag triangle
      ctx.fillStyle = '#ff4444';
      for (let fy = 0; fy < 8; fy++) {
        const fw = 8 - fy;
        ctx.fillRect(px + 9, py + fy, fw, 1);
      }
      // Ball on top
      ctx.fillStyle = '#ffcc00';
      ctx.fillRect(px + 6, py, 4, 4);
      break;
    }
    case Tile.STONE: {
      ctx.fillStyle = '#808080';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#909090';
      ctx.fillRect(px + 1, py + 1, T - 2, T - 2);
      ctx.fillStyle = '#707070';
      ctx.fillRect(px, py + T - 1, T, 1);
      ctx.fillRect(px + T - 1, py, 1, T);
      break;
    }
    case Tile.CASTLE_WALL: {
      ctx.fillStyle = '#a08060';
      ctx.fillRect(px, py, T, T);
      ctx.fillStyle = '#b09070';
      ctx.fillRect(px + 1, py + 1, 6, 6);
      ctx.fillRect(px + 9, py + 9, 6, 6);
      ctx.fillStyle = '#907050';
      ctx.fillRect(px + 7, py, 2, T);
      ctx.fillRect(px, py + 7, T, 2);
      break;
    }
    case Tile.CASTLE_TOP: {
      ctx.fillStyle = '#a08060';
      ctx.fillRect(px, py + 6, T, T - 6);
      // Crenellations
      ctx.fillStyle = '#b09070';
      ctx.fillRect(px, py, 4, T);
      ctx.fillRect(px + 6, py, 4, T);
      ctx.fillRect(px + 12, py, 4, T);
      break;
    }
    case Tile.SPIKE: {
      ctx.fillStyle = '#cc3333';
      for (let sx = 0; sx < 4; sx++) {
        const bx = px + sx * 4;
        ctx.fillRect(bx + 1, py + 8, 2, 8);
        ctx.fillRect(bx + 1, py + 4, 2, 4);
        ctx.fillRect(bx + 2, py + 2, 1, 2);
      }
      break;
    }
  }
}

// ── Draw a pixel-art sprite at a position ───────────────────────────────────
function drawSprite(ctx: CanvasRenderingContext2D, sprite: Sprite, x: number, y: number) {
  for (let sy = 0; sy < sprite.length; sy++) {
    for (let sx = 0; sx < sprite[sy].length; sx++) {
      const c = sprite[sy][sx];
      if (c) {
        ctx.fillStyle = c;
        ctx.fillRect(Math.round(x + sx), Math.round(y + sy), 1, 1);
      }
    }
  }
}

// ── Background drawing ──────────────────────────────────────────────────────
function drawBackground(ctx: CanvasRenderingContext2D, bg: string, camX: number, time: number) {
  const [sky1, sky2] = SKY_COLORS[bg] ?? SKY_COLORS.suburb;
  // Sky gradient
  for (let y = 0; y < VH; y++) {
    const t = y / VH;
    const r = lerp(parseInt(sky1.slice(1, 3), 16), parseInt(sky2.slice(1, 3), 16), t);
    const g = lerp(parseInt(sky1.slice(3, 5), 16), parseInt(sky2.slice(3, 5), 16), t);
    const b = lerp(parseInt(sky1.slice(5, 7), 16), parseInt(sky2.slice(5, 7), 16), t);
    ctx.fillStyle = `rgb(${r},${g},${b})`;
    ctx.fillRect(0, y, VW, 1);
  }

  // Clouds (parallax)
  ctx.fillStyle = '#ffffff44';
  const cloudX = -(camX * 0.1) % VW;
  for (let i = 0; i < 4; i++) {
    const cx = cloudX + i * 100 + Math.sin(i * 2.5) * 30;
    const cy = 20 + i * 15;
    ctx.fillRect(cx, cy, 30, 6);
    ctx.fillRect(cx + 4, cy - 4, 22, 4);
    ctx.fillRect(cx + 8, cy - 7, 14, 3);
  }

  // Distant hills (suburb) or buildings (downtown) — parallax
  if (bg === 'suburb' || bg === 'junkyard') {
    ctx.fillStyle = bg === 'suburb' ? '#3a8a3a44' : '#5a5a4444';
    const hillX = -(camX * 0.15) % VW;
    for (let i = 0; i < 6; i++) {
      const hx = hillX + i * 70;
      const hh = 20 + Math.sin(i * 1.3) * 10;
      ctx.beginPath();
      ctx.moveTo(hx - 20, VH - 48);
      ctx.lineTo(hx + 15, VH - 48 - hh);
      ctx.lineTo(hx + 50, VH - 48);
      ctx.fill();
    }
  } else if (bg === 'downtown') {
    ctx.fillStyle = '#1a1a3044';
    const bldgX = -(camX * 0.2) % VW;
    for (let i = 0; i < 8; i++) {
      const bx = bldgX + i * 50;
      const bh = 30 + Math.sin(i * 2.1) * 20;
      ctx.fillRect(bx, VH - 48 - bh, 20, bh);
      // Windows
      ctx.fillStyle = '#ffcc4433';
      for (let wy = 0; wy < bh - 4; wy += 8) {
        ctx.fillRect(bx + 3, VH - 48 - bh + 2 + wy, 4, 3);
        ctx.fillRect(bx + 12, VH - 48 - bh + 2 + wy, 4, 3);
      }
      ctx.fillStyle = '#1a1a3044';
    }
  }
}

function lerp(a: number, b: number, t: number): number {
  return Math.round(a + (b - a) * t);
}

// ── HUD ─────────────────────────────────────────────────────────────────────
function drawHUD(ctx: CanvasRenderingContext2D, players: Player[], levelName: string, time: number, coopMode: boolean) {
  ctx.fillStyle = '#00000088';
  ctx.fillRect(0, 0, VW, 16);

  ctx.fillStyle = '#fff';
  ctx.font = '7px monospace';

  const p1 = players[0];
  if (p1) {
    // Player 1 info (left side)
    ctx.fillText(`${coopMode ? 'P1' : p1.name}`, 2, 7);
    ctx.fillText(`${String(p1.score).padStart(6, '0')}`, 2, 14);

    // Coins
    ctx.fillStyle = '#ffcc00';
    ctx.fillRect(68, 2, 4, 4);
    ctx.fillStyle = '#fff';
    ctx.fillText(`x${String(p1.coins).padStart(2, '0')}`, 74, 7);

    // Lives
    ctx.fillText(`♥${p1.lives}`, 100, 7);
  }

  // Level name (center)
  ctx.fillStyle = '#fff';
  const nameW = levelName.length * 4;
  ctx.fillText(levelName, VW / 2 - nameW / 2, 7);

  // Time
  ctx.fillText(`T:${Math.max(0, Math.floor(time))}`, VW / 2 - 10, 14);

  if (coopMode && players.length > 1) {
    const p2 = players[1];
    ctx.fillStyle = '#fff';
    ctx.fillText(`P2`, VW - 80, 7);
    ctx.fillText(`${String(p2.score).padStart(6, '0')}`, VW - 80, 14);
    ctx.fillStyle = '#ffcc00';
    ctx.fillRect(VW - 24, 2, 4, 4);
    ctx.fillStyle = '#fff';
    ctx.fillText(`x${String(p2.coins).padStart(2, '0')}`, VW - 18, 7);
    ctx.fillText(`♥${p2.lives}`, VW - 10, 14);
  }
}

// ── Touch controls ──────────────────────────────────────────────────────────
interface TouchBtn { x: number; y: number; w: number; h: number; key: string; label: string }

function touchButtons(): TouchBtn[] {
  return [
    { x: 4, y: VH - 36, w: 22, h: 22, key: 'left', label: '◀' },
    { x: 50, y: VH - 36, w: 22, h: 22, key: 'right', label: '▶' },
    { x: 27, y: VH - 58, w: 22, h: 22, key: 'up', label: '▲' },
    { x: 27, y: VH - 14, w: 22, h: 22, key: 'down', label: '▼' },
    { x: VW - 46, y: VH - 44, w: 28, h: 28, key: 'jump', label: 'A' },
    { x: VW - 20, y: VH - 30, w: 24, h: 24, key: 'run', label: 'B' },
  ];
}

function drawTouchControls(ctx: CanvasRenderingContext2D, pressed: Set<string>) {
  const btns = touchButtons();
  for (const b of btns) {
    const down = pressed.has(b.key);
    ctx.fillStyle = down ? '#ffffff44' : '#ffffff22';
    ctx.beginPath();
    ctx.roundRect(b.x, b.y, b.w, b.h, 4);
    ctx.fill();
    ctx.strokeStyle = '#ffffff44';
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = down ? '#fff' : '#ffffffaa';
    ctx.font = b.key === 'jump' || b.key === 'run' ? 'bold 10px monospace' : '8px monospace';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(b.label, b.x + b.w / 2, b.y + b.h / 2);
  }
  ctx.textAlign = 'left';
  ctx.textBaseline = 'alphabetic';
}

// ── Laser beam effect ───────────────────────────────────────────────────────
function drawLaser(ctx: CanvasRenderingContext2D, e: Entity, camX: number, camY: number) {
  const sx = e.x - camX - e.w / 2;
  const sy = e.y - camY - e.h / 2;
  // Bright red beam with glow
  ctx.fillStyle = '#ff000088';
  ctx.fillRect(sx - 1, sy - 1, e.w + 2, e.h + 2);
  ctx.fillStyle = '#ff4444';
  ctx.fillRect(sx, sy, e.w, e.h);
  ctx.fillStyle = '#ffaaaa';
  ctx.fillRect(sx + 1, sy + 1, e.w - 2, e.h - 2);
}

// ── Coin animation ──────────────────────────────────────────────────────────
function drawCoin(ctx: CanvasRenderingContext2D, x: number, y: number, time: number) {
  const phase = Math.abs(Math.sin(time * 4));
  const w = Math.max(2, Math.round(8 * phase));
  const cx = x - w / 2;
  ctx.fillStyle = '#ffcc00';
  ctx.fillRect(cx, y - 6, w, 10);
  ctx.fillStyle = '#ffdd44';
  ctx.fillRect(cx + 1, y - 5, Math.max(1, w - 2), 8);
  ctx.fillStyle = '#aa8800';
  ctx.fillRect(cx, y - 6, 1, 10);
}

// ── Main component ──────────────────────────────────────────────────────────
export interface RunProps {
  levelIndex: number;
  mode: MultiplayerMode;
  playerNames: string[];
  onFinish: (results: Array<{ name: string; score: number; coins: number; livesLeft: number }>) => void;
  onQuit: () => void;
}

type Phase = 'ready' | 'playing' | 'dying' | 'level_complete' | 'game_over' | 'victory';

interface GameState {
  players: Player[];
  entities: Entity[];
  level: Level;
  levelDef: LevelDef;
  camX: number;
  camY: number;
  phase: Phase;
  phaseTimer: number;
  time: number;
  gameTime: number;
  input: Input[];
  touchPressed: Set<string>;
  currentLevelIndex: number;
  turnIndex: number;
  audioCtx: AudioContext | null;
  shakeTimer: number;
  flagY: number;
}

export function RaccoonBanditsRun({ levelIndex, mode, playerNames, onFinish, onQuit }: RunProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { ref: wrapRef, full, fake, toggle: toggleFull } = useFullscreen<HTMLDivElement>();
  const gameRef = useRef<GameState | null>(null);
  const animRef = useRef(0);
  const lastTimeRef = useRef(0);
  const [showTouch, setShowTouch] = useState(false);

  const initLevel = useCallback((idx: number, existingPlayers?: Player[]): GameState | null => {
    const def = ALL_LEVELS[idx];
    if (!def) return null;
    const data = def.build();
    const level = { def, tiles: data.tiles, rows: data.tiles.length, cols: data.tiles[0].length };

    let players: Player[];
    if (existingPlayers) {
      players = existingPlayers.map((p, i) => {
        const sp = data.spawns[Math.min(i, data.spawns.length - 1)];
        return { ...p, x: sp[0] * T + T / 2, y: sp[1] * T + T, vx: 0, vy: 0, dead: false, finished: false, grounded: false, ducking: false, invincible: 0 };
      });
    } else {
      const numPlayers = mode === 'coop' ? Math.min(playerNames.length, 2) : 1;
      players = [];
      for (let i = 0; i < numPlayers; i++) {
        const sp = data.spawns[Math.min(i, data.spawns.length - 1)];
        const color = PLAYER_COLORS[i % PLAYER_COLORS.length];
        players.push(newPlayer(i, sp[0] + i * 2, sp[1], playerNames[i] ?? `P${i + 1}`, color));
      }
    }

    return {
      players,
      entities: data.entities,
      level,
      levelDef: def,
      camX: 0, camY: 0,
      phase: 'ready' as Phase,
      phaseTimer: 1.5,
      time: 300,
      gameTime: 0,
      input: players.map(() => ({ left: false, right: false, jump: false, run: false, down: false })),
      touchPressed: new Set<string>(),
      currentLevelIndex: idx,
      turnIndex: 0,
      audioCtx: null as AudioContext | null,
      shakeTimer: 0,
      flagY: 0,
    };
  }, [mode, playerNames]);

  // Init game
  useEffect(() => {
    gameRef.current = initLevel(levelIndex);
    return () => { if (animRef.current) cancelAnimationFrame(animRef.current); };
  }, [levelIndex, initLevel]);

  // Detect touch
  useEffect(() => {
    const check = () => setShowTouch('ontouchstart' in window || navigator.maxTouchPoints > 0);
    check();
    window.addEventListener('touchstart', () => setShowTouch(true), { once: true });
  }, []);

  // Sound helper
  const playTone = useCallback((freq: number, dur: number, type: OscillatorType = 'square') => {
    try {
      const g = gameRef.current;
      if (!g) return;
      if (!g.audioCtx) g.audioCtx = new AudioContext();
      const ctx = g.audioCtx;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = type;
      osc.frequency.value = freq;
      gain.gain.value = 0.08;
      gain.gain.linearRampToValueAtTime(0, ctx.currentTime + dur);
      osc.connect(gain).connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + dur);
    } catch { /* audio not available */ }
  }, []);

  // Keyboard input
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const g = gameRef.current;
      if (!g) return;
      if (e.key === 'Escape') { onQuit(); return; }
      setInput(g, e.key, true);
    };
    const up = (e: KeyboardEvent) => {
      const g = gameRef.current;
      if (!g) return;
      setInput(g, e.key, false);
    };
    window.addEventListener('keydown', down);
    window.addEventListener('keyup', up);
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up); };
  }, [onQuit]);

  // Touch input
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const getScale = () => {
      const rect = canvas.getBoundingClientRect();
      return { sx: VW / rect.width, sy: VH / rect.height, ox: rect.left, oy: rect.top };
    };

    const updateTouch = (ev: TouchEvent) => {
      ev.preventDefault();
      const g = gameRef.current;
      if (!g) return;
      const { sx, sy, ox, oy } = getScale();
      const pressed = new Set<string>();
      const btns = touchButtons();
      for (let i = 0; i < ev.touches.length; i++) {
        const tx = (ev.touches[i].clientX - ox) * sx;
        const ty = (ev.touches[i].clientY - oy) * sy;
        for (const b of btns) {
          if (tx >= b.x && tx <= b.x + b.w && ty >= b.y && ty <= b.y + b.h) {
            pressed.add(b.key);
          }
        }
      }
      g.touchPressed = pressed;
      // Map touch buttons to input
      const pi = mode === 'turns' ? g.turnIndex : 0;
      if (g.input[pi]) {
        g.input[pi].left = pressed.has('left');
        g.input[pi].right = pressed.has('right');
        g.input[pi].jump = pressed.has('jump') || pressed.has('up');
        g.input[pi].run = pressed.has('run');
        g.input[pi].down = pressed.has('down');
      }
    };

    const endTouch = (ev: TouchEvent) => {
      ev.preventDefault();
      const g = gameRef.current;
      if (!g) return;
      g.touchPressed.clear();
      const pi = mode === 'turns' ? g.turnIndex : 0;
      if (g.input[pi]) {
        g.input[pi].left = false;
        g.input[pi].right = false;
        g.input[pi].jump = false;
        g.input[pi].run = false;
        g.input[pi].down = false;
      }
    };

    canvas.addEventListener('touchstart', updateTouch, { passive: false });
    canvas.addEventListener('touchmove', updateTouch, { passive: false });
    canvas.addEventListener('touchend', endTouch, { passive: false });
    canvas.addEventListener('touchcancel', endTouch, { passive: false });
    return () => {
      canvas.removeEventListener('touchstart', updateTouch);
      canvas.removeEventListener('touchmove', updateTouch);
      canvas.removeEventListener('touchend', endTouch);
      canvas.removeEventListener('touchcancel', endTouch);
    };
  }, [mode]);

  // Game loop
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d')!;
    canvas.width = VW;
    canvas.height = VH;
    ctx.imageSmoothingEnabled = false;

    const loop = (now: number) => {
      animRef.current = requestAnimationFrame(loop);
      const g = gameRef.current;
      if (!g) return;

      let dt = Math.min((now - (lastTimeRef.current || now)) / 1000, 0.05);
      lastTimeRef.current = now;
      if (dt <= 0) dt = 1 / 60;

      g.gameTime += dt;

      // Phase logic
      if (g.phase === 'ready') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) g.phase = 'playing';
      }

      if (g.phase === 'playing') {
        g.time -= dt;

        // Step each active player
        for (let pi = 0; pi < g.players.length; pi++) {
          const p = g.players[pi];
          if (p.dead || p.finished) continue;
          if (mode === 'turns' && pi !== g.turnIndex) continue;

          const inp = g.input[pi] ?? g.input[0];
          const result = stepPlayer(p, inp, g.level, dt);

          // Head hits: break blocks, spawn items
          for (const hit of result.headHits) {
            const spawned = hitBlock(g.level, hit.col, hit.row, p.power);
            g.entities.push(...spawned);
            if (spawned.length > 0) {
              playTone(600, 0.1);
              g.shakeTimer = 0.1;
            }
          }

          // Reached flag
          if (result.reachedFlag && !p.finished) {
            p.finished = true;
            p.vx = 0;
            const timeBonus = Math.max(0, Math.floor(g.time)) * 10;
            p.score += timeBonus;
            playTone(880, 0.1);
            setTimeout(() => playTone(1100, 0.1), 100);
            setTimeout(() => playTone(1320, 0.2), 200);
          }

          // Died
          if (result.died && !p.dead) {
            p.dead = true;
            p.deathTimer = 1.5;
            p.vy = -10;
            p.vx = 0;
            p.lives--;
            playTone(200, 0.3, 'sawtooth');
          }

          // Shoot laser
          if (p.power === 'laser' && inp.run && p.shootCooldown <= 0 && !p.dead) {
            const activeProjectiles = g.entities.filter((e) => e.kind === 'projectile' && e.alive && e.fromPlayer === p.id);
            if (activeProjectiles.length < 2) {
              g.entities.push(spawnLaser(p.x, p.y - powerHeight(p.power) / 2, p.facing, p.id));
              p.shootCooldown = 0.3;
              p.shooting = true;
              setTimeout(() => { p.shooting = false; }, 150);
              playTone(1200, 0.08);
            }
          }
        }

        // Step entities
        for (const e of g.entities) {
          stepEntity(e, g.level, g.players, dt);
        }

        // Player-entity collisions
        for (const p of g.players) {
          if (p.dead || p.finished) continue;
          if (mode === 'turns' && g.players.indexOf(p) !== g.turnIndex) continue;

          for (const e of g.entities) {
            const result = checkPlayerEntity(p, e);
            if (result === 'stomp') {
              const { killed, points } = handleStomp(p, e);
              p.score += points;
              g.entities.push(spawnScorePopup(e.x, e.y - e.h, points));
              playTone(killed ? 800 : 500, 0.1);
              if (killed && e.subKind === 'boss') {
                g.shakeTimer = 0.5;
                playTone(200, 0.5, 'sawtooth');
              }
            } else if (result === 'hurt') {
              const died = handleHurt(p);
              if (died) {
                p.lives--;
                playTone(200, 0.3, 'sawtooth');
              } else {
                playTone(300, 0.15);
                g.shakeTimer = 0.15;
              }
            } else if (result === 'collect') {
              const { item, points } = handleCollect(p, e);
              if (points > 0) g.entities.push(spawnScorePopup(e.x, e.y - 8, points));
              if (item === 'coin') playTone(1000, 0.05);
              else if (item === 'oneup') { playTone(660, 0.1); setTimeout(() => playTone(880, 0.15), 100); }
              else playTone(700, 0.15);
            }
          }

          // Laser-enemy collisions
          for (const laser of g.entities.filter((e) => e.kind === 'projectile' && e.alive)) {
            for (const enemy of g.entities.filter((e) => e.kind === 'enemy' && e.alive)) {
              if (checkLaserEntity(laser, enemy)) {
                laser.alive = false;
                enemy.hp--;
                if (enemy.hp <= 0) {
                  enemy.alive = false;
                  const pts = enemy.subKind === 'boss' ? 5000 : 200;
                  p.score += pts;
                  g.entities.push(spawnScorePopup(enemy.x, enemy.y - enemy.h, pts));
                  if (enemy.subKind === 'boss') g.shakeTimer = 0.5;
                }
                playTone(600, 0.08);
              }
            }
          }
        }

        // Cleanup dead entities
        g.entities = g.entities.filter((e) => e.alive);

        // Dead player animation
        for (const p of g.players) {
          if (p.dead) {
            p.deathTimer -= dt;
            p.vy += GRAVITY * dt;
            p.y += p.vy * T * dt;
          }
        }

        // Check phase transitions
        const activePlayers = g.players.filter((p) => !p.dead && !p.finished);
        const allFinished = g.players.every((p) => p.finished || p.dead);
        const anyFinished = g.players.some((p) => p.finished);

        if (mode === 'coop' && anyFinished) {
          // In co-op, once anyone reaches flag, level is complete for everyone
          g.phase = 'level_complete';
          g.phaseTimer = 3;
        } else if (mode === 'turns') {
          const currentPlayer = g.players[g.turnIndex];
          if (currentPlayer?.finished) {
            g.phase = 'level_complete';
            g.phaseTimer = 3;
          } else if (currentPlayer?.dead && currentPlayer.deathTimer <= 0) {
            if (currentPlayer.lives <= 0) {
              // Switch to next player or game over
              const nextTurn = (g.turnIndex + 1) % g.players.length;
              const nextPlayer = g.players[nextTurn];
              if (nextPlayer && nextPlayer.lives > 0 && nextTurn !== g.turnIndex) {
                g.turnIndex = nextTurn;
                // Respawn at start
                const sp = g.levelDef.build().spawns[0];
                nextPlayer.x = sp[0] * T + T / 2;
                nextPlayer.y = sp[1] * T + T;
                nextPlayer.dead = false;
                nextPlayer.vx = 0; nextPlayer.vy = 0;
                g.phase = 'ready'; g.phaseTimer = 1.5;
              } else {
                g.phase = 'game_over'; g.phaseTimer = 3;
              }
            } else {
              // Respawn same player
              const sp = g.levelDef.build().spawns[0];
              currentPlayer.x = sp[0] * T + T / 2;
              currentPlayer.y = sp[1] * T + T;
              currentPlayer.dead = false;
              currentPlayer.vx = 0; currentPlayer.vy = 0;
              currentPlayer.power = 'small';
              g.phase = 'ready'; g.phaseTimer = 1.5;
            }
          }
        } else {
          // Single or co-op
          if (allFinished && anyFinished) {
            g.phase = 'level_complete';
            g.phaseTimer = 3;
          }
          const allDead = g.players.every((p) => p.dead);
          if (allDead) {
            const anyLives = g.players.some((p) => p.lives > 0);
            if (anyLives) {
              // Respawn
              g.phase = 'dying';
              g.phaseTimer = 2;
            } else {
              g.phase = 'game_over';
              g.phaseTimer = 3;
            }
          }
        }

        // Time up
        if (g.time <= 0) {
          for (const p of g.players) {
            if (!p.dead && !p.finished) {
              p.dead = true; p.deathTimer = 1.5; p.vy = -10; p.lives--;
            }
          }
        }
      }

      if (g.phase === 'dying') {
        g.phaseTimer -= dt;
        for (const p of g.players) {
          if (p.dead) { p.vy += GRAVITY * dt; p.y += p.vy * T * dt; }
        }
        if (g.phaseTimer <= 0) {
          // Respawn players with lives
          const newGame = initLevel(g.currentLevelIndex, g.players.map((p) => ({
            ...p, dead: false, power: 'small' as PowerState,
          })));
          if (newGame) {
            Object.assign(g, newGame);
            g.phase = 'ready'; g.phaseTimer = 1.5;
          }
        }
      }

      if (g.phase === 'level_complete') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          const nextIdx = g.currentLevelIndex + 1;
          if (nextIdx < ALL_LEVELS.length) {
            const next = initLevel(nextIdx, g.players);
            if (next) {
              Object.assign(g, next);
              g.phase = 'ready'; g.phaseTimer = 1.5;
            }
          } else {
            g.phase = 'victory'; g.phaseTimer = 5;
          }
        }
      }

      if (g.phase === 'game_over') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          onFinish(g.players.map((p) => ({ name: p.name, score: p.score, coins: p.coins, livesLeft: p.lives })));
        }
      }

      if (g.phase === 'victory') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          onFinish(g.players.map((p) => ({ name: p.name, score: p.score, coins: p.coins, livesLeft: p.lives })));
        }
      }

      // Camera
      if (g.phase === 'playing' || g.phase === 'ready') {
        const alivePlayers = g.players.filter((p) => !p.dead);
        if (alivePlayers.length > 0) {
          if (mode === 'coop' && alivePlayers.length > 1) {
            // Co-op: camera tracks midpoint of all living players, zoom out if spread apart
            const minX = Math.min(...alivePlayers.map((p) => p.x));
            const maxX = Math.max(...alivePlayers.map((p) => p.x));
            const targetX = (minX + maxX) / 2 - VW / 2;
            g.camX += (targetX - g.camX) * 5 * dt;
          } else {
            const target = mode === 'turns' ? g.players[g.turnIndex] : alivePlayers[0];
            if (target) {
              const targetX = target.x - VW / 3;
              g.camX += (targetX - g.camX) * 5 * dt;
            }
          }
        }
        g.camX = Math.max(0, Math.min(g.level.cols * T - VW, g.camX));
        g.camY = 0; // fixed vertical camera
      }

      // Screen shake
      let shakeX = 0, shakeY = 0;
      if (g.shakeTimer > 0) {
        g.shakeTimer -= dt;
        shakeX = (Math.random() - 0.5) * 4;
        shakeY = (Math.random() - 0.5) * 4;
      }

      // ── RENDER ──────────────────────────────────────────────────────────
      ctx.save();
      ctx.translate(shakeX, shakeY);

      // Background
      drawBackground(ctx, g.levelDef.bg, g.camX, g.gameTime);

      // Tiles
      const startCol = Math.max(0, Math.floor(g.camX / T) - 1);
      const endCol = Math.min(g.level.cols, startCol + VIEW_COLS + 3);
      for (let r = 0; r < g.level.rows; r++) {
        for (let c = startCol; c < endCol; c++) {
          const tile = tileAt(g.level, c, r);
          if (tile !== Tile.AIR && tile !== Tile.HIDDEN) {
            drawTile(ctx, tile, c - g.camX / T, r, g.levelDef.bg, g.gameTime);
          }
        }
      }

      // Draw order: items, then enemies, then players on top
      // Entities
      for (const e of g.entities) {
        if (!e.alive) continue;
        const sx = e.x - g.camX;
        const sy = e.y - g.camY;
        if (sx < -32 || sx > VW + 32 || sy < -32 || sy > VH + 32) continue;

        if (e.kind === 'enemy') {
          let sprite: Sprite;
          const f = Math.floor(e.frame);
          if (e.subKind === 'rat') sprite = makeRatSprite(e.facing, f);
          else if (e.subKind === 'cat') sprite = makeCatSprite(e.facing, f);
          else if (e.subKind === 'possum') sprite = makePossumSprite(e.facing, f);
          else if (e.subKind === 'crow') sprite = makeCrowSprite(e.facing, f);
          else if (e.subKind === 'boss') sprite = makeBossSprite(e.facing, f, e.hp);
          else continue;
          drawSprite(ctx, sprite, sx - sprite[0].length / 2, sy - sprite.length);
        } else if (e.kind === 'item') {
          let sprite: Sprite;
          if (e.subKind === 'trash_bag') sprite = makeTrashBagSprite();
          else if (e.subKind === 'goggles') sprite = makeGogglesSprite(e.frame);
          else if (e.subKind === 'mask') sprite = makeMaskSprite(e.frame);
          else if (e.subKind === 'tail_leaf') sprite = makeTailLeafSprite();
          else if (e.subKind === 'oneup') sprite = makeOneUpSprite();
          else continue;
          drawSprite(ctx, sprite, sx - 6, sy - 12);
        } else if (e.kind === 'projectile') {
          drawLaser(ctx, e, g.camX, g.camY);
        } else if (e.kind === 'coin_pickup') {
          if (e.subKind === 'floating_coin') {
            drawCoin(ctx, sx, sy, g.gameTime);
          } else {
            // Popping coin
            ctx.fillStyle = '#ffcc00';
            ctx.fillRect(sx - 3, sy - 6, 6, 8);
          }
        } else if (e.kind === 'brick_particle') {
          ctx.fillStyle = '#c06030';
          ctx.fillRect(sx - 2, sy - 2, 4, 4);
        } else if (e.kind === 'score_popup') {
          ctx.fillStyle = '#fff';
          ctx.font = '6px monospace';
          ctx.fillText(e.text ?? '', sx - 8, sy);
        }
      }

      // Players
      for (const p of g.players) {
        if (!p.dead && !p.finished) {
          const sx = p.x - g.camX;
          const sy = p.y - g.camY;
          const invFlash = p.invincible > 0 && Math.floor(g.gameTime * 10) % 2 === 0;
          const isBig = p.power !== 'small';
          const sprite = isBig
            ? makeRaccoonBig(p.facing, p.animFrame, p.power, invFlash)
            : makeRaccoonSmall(p.facing, p.animFrame, p.power, invFlash);
          drawSprite(ctx, sprite, sx - sprite[0].length / 2, sy - sprite.length);

          // Player indicator for multiplayer
          if (g.players.length > 1) {
            ctx.fillStyle = p.color;
            ctx.font = '5px monospace';
            ctx.fillText(`P${p.id + 1}`, sx - 4, sy - sprite.length - 2);
          }
        } else if (p.dead) {
          // Death animation: raccoon flips and falls
          const sx = p.x - g.camX;
          const sy = p.y - g.camY;
          ctx.save();
          ctx.translate(sx, sy - 7);
          ctx.rotate(p.deathTimer * 8);
          const sprite = makeRaccoonSmall(1, 0, 'small', false);
          drawSprite(ctx, sprite, -7, -7);
          ctx.restore();
        }
      }

      ctx.restore();

      // HUD (not affected by shake)
      drawHUD(ctx, g.players, g.levelDef.name, g.time, mode === 'coop');

      // Touch controls
      if (showTouch) drawTouchControls(ctx, g.touchPressed);

      // Overlay messages
      if (g.phase === 'ready') {
        drawCenterText(ctx, g.levelDef.name, VH / 2 - 15);
        if (mode === 'turns') {
          drawCenterText(ctx, `${g.players[g.turnIndex]?.name}'s turn`, VH / 2 + 5);
        }
        drawCenterText(ctx, 'Get Ready!', VH / 2 + 20);
      }

      if (g.phase === 'game_over') {
        drawCenterText(ctx, 'GAME OVER', VH / 2 - 5, '#ff4444', 12);
      }

      if (g.phase === 'victory') {
        drawCenterText(ctx, 'YOU WIN!', VH / 2 - 15, '#ffcc00', 14);
        drawCenterText(ctx, 'All worlds cleared!', VH / 2 + 10);
        let y = VH / 2 + 25;
        for (const p of g.players) {
          drawCenterText(ctx, `${p.name}: ${p.score}`, y);
          y += 12;
        }
      }

      if (g.phase === 'level_complete') {
        drawCenterText(ctx, 'Level Clear!', VH / 2 - 5, '#ffcc00', 12);
      }
    };

    animRef.current = requestAnimationFrame(loop);
    return () => { if (animRef.current) cancelAnimationFrame(animRef.current); };
  }, [initLevel, mode, onFinish, onQuit, playTone, showTouch]);

  return (
    <div ref={wrapRef} className={`raccoon-bandits-game${fake ? ' is-fake-full' : ''}`}
      style={{ position: 'relative', width: '100%', maxWidth: 960, margin: '0 auto', aspectRatio: `${VW}/${VH}` }}>
      <canvas ref={canvasRef}
        style={{ width: '100%', height: '100%', display: 'block', imageRendering: 'pixelated', background: '#000', borderRadius: 8 }} />
      <div style={{ position: 'absolute', top: 4, right: 4, zIndex: 10 }}>
        <FullscreenButton full={full} toggle={toggleFull} />
      </div>
    </div>
  );
}

function drawCenterText(ctx: CanvasRenderingContext2D, text: string, y: number, color = '#fff', size = 8) {
  ctx.fillStyle = '#00000088';
  ctx.fillRect(VW / 2 - text.length * size * 0.35 - 8, y - size, text.length * size * 0.7 + 16, size + 10);
  ctx.fillStyle = color;
  ctx.font = `bold ${size}px monospace`;
  ctx.textAlign = 'center';
  ctx.fillText(text, VW / 2, y + 2);
  ctx.textAlign = 'left';
}

function setInput(g: { input: Input[]; turnIndex: number }, key: string, down: boolean): void {
  // Player 1: Arrow keys + Z/X (or Space for jump)
  const p1 = g.input[0];
  if (p1) {
    if (key === 'ArrowLeft' || key === 'a') p1.left = down;
    if (key === 'ArrowRight' || key === 'd') p1.right = down;
    if (key === 'ArrowDown' || key === 's') p1.down = down;
    if (key === ' ' || key === 'z' || key === 'Z' || key === 'ArrowUp' || key === 'w') p1.jump = down;
    if (key === 'x' || key === 'X' || key === 'Shift') p1.run = down;
  }
  // Player 2 (co-op): IJKL + U/O
  const p2 = g.input[1];
  if (p2) {
    if (key === 'j' || key === 'J') p2.left = down;
    if (key === 'l' || key === 'L') p2.right = down;
    if (key === 'k' || key === 'K') p2.down = down;
    if (key === 'i' || key === 'I') p2.jump = down;
    if (key === 'o' || key === 'O') p2.run = down;
  }
  // In turns mode, map P1 controls to current turn player
  if (g.input.length > 1 && g.turnIndex !== undefined) {
    const current = g.input[g.turnIndex];
    if (current && g.turnIndex > 0) {
      if (key === 'ArrowLeft' || key === 'a') current.left = down;
      if (key === 'ArrowRight' || key === 'd') current.right = down;
      if (key === 'ArrowDown' || key === 's') current.down = down;
      if (key === ' ' || key === 'z' || key === 'Z' || key === 'ArrowUp' || key === 'w') current.jump = down;
      if (key === 'x' || key === 'X' || key === 'Shift') current.run = down;
    }
  }
}
