import { useEffect, useRef, useCallback, useState } from 'react';
import { FullscreenButton, useFullscreen } from '../utils/fullscreen.js';
import {
  T, VIEW_COLS, VIEW_ROWS, VW, VH,
  Tile, isSolid, isSlope,
  WALK_MAX, RUN_MAX,
  GRAVITY, STOMP_BOUNCE, LASER_SPEED,
  PW, PH_SMALL, PH_BIG, powerHeight,
  type Player, type Entity, type Level, type LevelDef, type Input, type Dir,
  type PowerState, type MultiplayerMode, type EnemyKind, type WarpDef, type LevelStyle,
  newPlayer, buildLevel, tileAt, stepPlayer, stepEntity,
  checkPlayerEntity, handleStomp, handleHurt, handleCollect,
  hitBlock, checkLaserEntity, spawnLaser, spawnScorePopup,
  ALL_LEVELS, WORLDS, PLAYER_COLORS, PLAYER_NAMES, CHARACTERS,
} from './raccoonLogic.js';
import { MusicEngine, worldTrackIndex, BOSS_TRACK } from './raccoonMusic.js';
import type { GameSync, NetPlayerState } from './raccoonNet.js';
import { drawRaccoonSprite, drawEnemySprite, drawItemSprite, walkFrame } from './raccoonSprites.js';

const RS = 3; // render scale — canvas pixels per game unit
const CW = VW * RS;
const CH = VH * RS;

// ── types ───────────────────────────────────────────────────────
type Sprite = string[][];
export interface RunResult { score: number; coins: number; levelIdx: number }
export interface KeyBindings {
  up: string; down: string; left: string; right: string;
  jump: string; run: string;
}
export const DEFAULT_KEYS: KeyBindings = { up: 'ArrowUp', down: 'ArrowDown', left: 'ArrowLeft', right: 'ArrowRight', jump: 'z', run: 'x' };
export interface Controls {
  mode: MultiplayerMode;
  levelIdx: number;
  onFinish: (r: RunResult) => void;
  netSync?: GameSync | null;
  remoteName?: string;
  keyBindings?: KeyBindings;
  characterIdx?: number;
}

interface GameState {
  phase: 'ready' | 'playing' | 'dying' | 'level_complete' | 'game_over' | 'victory';
  players: Player[];
  level: Level;
  levelIdx: number;
  input: Input[];
  camX: number;
  camY: number;
  screenShake: number;
  bossAlive: boolean;
  turnIndex: number;
  phaseTimer: number;
  mode: MultiplayerMode;
  remotePlayer: NetPlayerState | null;
}

// ── tile & bg themes ────────────────────────────────────────────
interface TileTheme {
  grassTop: string; grassBot: string;
  groundA: string; groundB: string;
  brickA: string; brickB: string; brickM: string;
  stoneA: string; stoneB: string;
  pipeA: string; pipeB: string; pipeRim: string;
}
interface BgTheme {
  skyTop: string; skyBot: string;
  farColor: string; farType: 'hills' | 'buildings' | 'pyramids' | 'mountains' | 'trees' | 'coral' | 'clouds';
  cloudColor: string;
  weatherType?: 'snow' | 'sand' | 'rain' | 'bubbles';
}
const TILE_THEMES: Record<string, TileTheme> = {
  suburb:   { grassTop:'#2a2',grassBot:'#1a1',groundA:'#964B00',groundB:'#7a3c00',brickA:'#c44',brickB:'#a33',brickM:'#ddd',stoneA:'#999',stoneB:'#777',pipeA:'#595',pipeB:'#373',pipeRim:'#7b7' },
  junkyard: { grassTop:'#886',grassBot:'#665',groundA:'#665544',groundB:'#554433',brickA:'#996',brickB:'#774',brickM:'#aa9',stoneA:'#888',stoneB:'#666',pipeA:'#688',pipeB:'#466',pipeRim:'#8aa' },
  desert:   { grassTop:'#da4',grassBot:'#b82',groundA:'#da4',groundB:'#b82',brickA:'#d96',brickB:'#b74',brickM:'#fc8',stoneA:'#cc9',stoneB:'#aa7',pipeA:'#886',pipeB:'#664',pipeRim:'#aa8' },
  frozen:   { grassTop:'#adf',grassBot:'#8bf',groundA:'#89b',groundB:'#679',brickA:'#8ce',brickB:'#6ac',brickM:'#def',stoneA:'#9bc',stoneB:'#7a9',pipeA:'#8ab',pipeB:'#689',pipeRim:'#acd' },
  jungle:   { grassTop:'#183',grassBot:'#062',groundA:'#543',groundB:'#432',brickA:'#874',brickB:'#653',brickM:'#a96',stoneA:'#776',stoneB:'#554',pipeA:'#285',pipeB:'#163',pipeRim:'#3a7' },
  ocean:    { grassTop:'#48a',grassBot:'#368',groundA:'#357',groundB:'#246',brickA:'#5aa',brickB:'#388',brickM:'#8cc',stoneA:'#689',stoneB:'#467',pipeA:'#4a8',pipeB:'#286',pipeRim:'#6ca' },
  sky:      { grassTop:'#ddd',grassBot:'#bbb',groundA:'#ccc',groundB:'#aaa',brickA:'#eec',brickB:'#cca',brickM:'#ffe',stoneA:'#ddc',stoneB:'#bba',pipeA:'#dda',pipeB:'#bb8',pipeRim:'#ffc' },
};
const BG_THEMES: Record<string, BgTheme> = {
  suburb:   { skyTop:'#5588cc',skyBot:'#aaccee',farColor:'#4a4',farType:'hills',cloudColor:'#fff' },
  junkyard: { skyTop:'#556',skyBot:'#889',farColor:'#665',farType:'buildings',cloudColor:'#aab' },
  desert:   { skyTop:'#e96',skyBot:'#fc8',farColor:'#da4',farType:'pyramids',cloudColor:'#fda',weatherType:'sand' },
  frozen:   { skyTop:'#89b',skyBot:'#bdf',farColor:'#9ab',farType:'mountains',cloudColor:'#eef',weatherType:'snow' },
  jungle:   { skyTop:'#2a4',skyBot:'#486',farColor:'#163',farType:'trees',cloudColor:'#8a8' },
  ocean:    { skyTop:'#246',skyBot:'#48a',farColor:'#357',farType:'coral',cloudColor:'#6aa',weatherType:'bubbles' },
  sky:      { skyTop:'#adf',skyBot:'#dff',farColor:'#eef',farType:'clouds',cloudColor:'#fff' },
};

// ── level-style theme overrides ─────────────────────────────
function getStyledTileTheme(base: TileTheme, style: LevelStyle): TileTheme {
  switch (style) {
    case 'underground':
      return { ...base,
        grassTop: '#555', grassBot: '#444',
        groundA: '#3a3a3a', groundB: '#2a2a2a',
        brickA: '#665', brickB: '#443', brickM: '#887',
        stoneA: '#555', stoneB: '#444',
      };
    case 'building':
      return { ...base,
        grassTop: '#8a7a6a', grassBot: '#7a6a5a',
        groundA: '#6a5a4a', groundB: '#5a4a3a',
        brickA: '#a88', brickB: '#866', brickM: '#cbb',
        stoneA: '#998', stoneB: '#776',
      };
    case 'water':
      return { ...base,
        grassTop: '#4a8a6a', grassBot: '#3a7a5a',
      };
    case 'sky':
      return { ...base,
        grassTop: '#ddd', grassBot: '#ccc',
        groundA: '#bbb', groundB: '#aaa',
      };
    default: return base;
  }
}
function getStyledBgTheme(base: BgTheme, style: LevelStyle): BgTheme {
  switch (style) {
    case 'underground':
      return { ...base,
        skyTop: '#111', skyBot: '#222',
        farColor: '#1a1a1a', farType: 'buildings',
        cloudColor: '#333',
        weatherType: undefined,
      };
    case 'building':
      return { ...base,
        skyTop: '#443322', skyBot: '#665544',
        farColor: '#554433', farType: 'buildings',
        cloudColor: '#776655',
        weatherType: undefined,
      };
    case 'water':
      return { ...base,
        skyTop: '#2255aa', skyBot: '#44aadd',
        cloudColor: '#88bbee',
      };
    case 'sky':
      return { ...base,
        skyTop: '#88ccff', skyBot: '#ddeeff',
        farColor: '#eef', farType: 'clouds',
        cloudColor: '#fff',
        weatherType: undefined,
      };
    default: return base;
  }
}

// ── sprite helpers ──────────────────────────────────────────────
function drawSprite(ctx: CanvasRenderingContext2D, sp: Sprite, x: number, y: number, flip = false) {
  const h = sp.length, w = sp[0]?.length ?? 0;
  for (let r = 0; r < h; r++) for (let c = 0; c < w; c++) {
    const clr = sp[r][flip ? w - 1 - c : c];
    if (clr && clr !== '.') { ctx.fillStyle = clr; ctx.fillRect(x + c, y + r, 1, 1); }
  }
}
function blitSprite(ctx: CanvasRenderingContext2D, cv: HTMLCanvasElement, x: number, y: number, flip = false) {
  if (flip) {
    ctx.save();
    ctx.translate(x + cv.width, y);
    ctx.scale(-1, 1);
    ctx.drawImage(cv, 0, 0);
    ctx.restore();
  } else {
    ctx.drawImage(cv, x, y);
  }
}

// ── raccoon sprite ──────────────────────────────────────────────
function makeRaccoonSmall(color: string): Sprite {
  const _ = '.', C = color, B = '#333', W = '#fff', E = '#222', T = '#999';
  return [
    [_,_,_,B,B,B,B,B,_,_,_,_,_,_],
    [_,_,B,C,C,C,C,C,B,_,_,_,_,_],
    [_,B,C,W,E,C,W,E,C,B,_,_,_,_],
    [_,B,C,C,C,B,C,C,C,B,_,_,_,_],
    [_,_,B,C,C,C,C,C,B,_,_,_,_,_],
    [_,_,_,B,B,B,B,B,_,_,_,_,_,_],
    [_,_,B,C,C,C,C,C,B,_,_,_,_,_],
    [_,B,C,C,C,C,C,C,C,B,_,_,_,_],
    [B,C,C,C,C,C,C,C,C,C,B,_,_,_],
    [B,C,C,C,C,C,C,C,C,C,B,_,_,_],
    [_,B,C,C,C,C,C,C,C,B,_,_,_,_],
    [_,_,B,B,_,_,_,B,B,_,_,_,_,_],
    [_,B,B,B,_,_,_,B,B,B,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,T,T,T,T],
  ];
}
function makeRaccoonBig(color: string): Sprite {
  const _ = '.', C = color, B = '#333', W = '#fff', E = '#222', T = '#999';
  const rows: Sprite = [];
  // head
  rows.push([_,_,_,_,B,B,B,B,B,B,_,_,_,_,_,_]);
  rows.push([_,_,_,B,C,C,C,C,C,C,B,_,_,_,_,_]);
  rows.push([_,_,B,C,C,C,C,C,C,C,C,B,_,_,_,_]);
  rows.push([_,B,C,W,E,C,C,C,W,E,C,C,B,_,_,_]);
  rows.push([_,B,C,C,C,C,B,C,C,C,C,C,B,_,_,_]);
  rows.push([_,_,B,C,C,C,C,C,C,C,C,B,_,_,_,_]);
  rows.push([_,_,_,B,B,B,B,B,B,B,B,_,_,_,_,_]);
  // body
  for (let i = 0; i < 12; i++) {
    const w = i < 4 ? 10 + i : i < 8 ? 14 : 14 - (i - 8) * 2;
    const off = Math.floor((16 - w) / 2);
    const row = new Array(16).fill(_);
    for (let c = off; c < off + w; c++) row[c] = C;
    if (i === 0 || i === w) { row[off] = B; row[off + w - 1] = B; }
    rows.push(row);
  }
  // legs
  rows.push([_,_,_,B,B,B,_,_,_,_,B,B,B,_,_,_]);
  rows.push([_,_,B,B,B,B,_,_,_,_,B,B,B,B,_,_]);
  // tail
  for (let i = rows.length; i < 28; i++) {
    const row = new Array(16).fill(_);
    row[12] = T; row[13] = T; row[14] = T; row[15] = T;
    rows.push(row);
  }
  return rows;
}

// ── enemy sprites (parameterized by color) ──────────────────────
function makeSmallEnemy(bodyColor: string, eyeColor: string, h: number): Sprite {
  const _ = '.', C = bodyColor, E = eyeColor, B = '#333';
  const rows: Sprite = [];
  for (let r = 0; r < h; r++) {
    if (r === 0) rows.push([_,_,_,B,B,B,B,B,_,_,_,_,_,_]);
    else if (r === 1) rows.push([_,_,B,C,C,C,C,C,B,_,_,_,_,_]);
    else if (r === 2) rows.push([_,B,C,E,C,C,E,C,C,B,_,_,_,_]);
    else if (r === h - 2) rows.push([_,_,B,B,_,_,_,B,B,_,_,_,_,_]);
    else if (r === h - 1) rows.push([_,B,B,B,_,_,_,B,B,B,_,_,_,_]);
    else rows.push([_,B,C,C,C,C,C,C,C,B,_,_,_,_]);
  }
  return rows;
}
function makeSnakeSprite(): Sprite {
  const _ = '.', G = '#3a3', D = '#282', E = '#f00';
  return [
    [_,_,E,G,G,G,G,G,G,G,G,G,_,_,_,_],
    [_,_,D,G,G,G,G,G,G,G,G,G,D,_,_,_],
    [_,_,_,D,G,G,G,G,G,G,G,D,_,_,_,_],
    [_,_,_,_,D,D,G,G,G,D,D,_,_,_,_,_],
    [_,_,_,_,_,_,D,D,D,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeBatSprite(): Sprite {
  const _ = '.', B = '#433', W = '#654', E = '#f00';
  return [
    [W,W,_,_,_,B,B,_,_,_,W,W,_,_],
    [W,W,W,_,B,B,B,B,_,W,W,W,_,_],
    [_,W,W,B,E,B,E,B,B,W,W,_,_,_],
    [_,_,W,B,B,B,B,B,W,_,_,_,_,_],
    [_,_,_,B,B,B,B,B,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeCrabSprite(): Sprite {
  const _ = '.', C = '#d44', D = '#a22', E = '#222';
  return [
    [_,_,C,_,_,_,_,C,_,_,_,_,_,_],
    [_,C,C,C,C,C,C,C,C,_,_,_,_,_],
    [C,C,E,C,C,C,E,C,C,C,_,_,_,_],
    [C,C,C,C,C,C,C,C,C,C,_,_,_,_],
    [D,D,D,D,D,D,D,D,D,D,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeScorpionSprite(): Sprite {
  const _ = '.', C = '#a62', D = '#842', E = '#f00', T = '#631';
  return [
    [_,_,_,_,_,_,_,_,_,T,T,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,T,T,_,_,_,_,_,_],
    [_,_,E,_,_,E,_,T,T,_,_,_,_,_,_,_],
    [_,C,C,C,C,C,C,C,D,_,_,_,_,_,_,_],
    [C,C,C,C,C,C,C,C,C,_,_,_,_,_,_,_],
    [_,D,D,_,_,_,D,D,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeYetiSprite(): Sprite {
  const _ = '.', W = '#eef', G = '#cce', B = '#333', E = '#44f';
  const rows: Sprite = [];
  rows.push([_,_,_,_,B,B,B,B,B,B,B,B,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,B,W,W,W,W,W,W,W,W,B,_,_,_,_,_,_,_]);
  rows.push([_,_,B,W,E,W,W,W,W,E,W,W,W,B,_,_,_,_,_,_]);
  rows.push([_,_,B,W,W,W,B,B,W,W,W,W,W,B,_,_,_,_,_,_]);
  rows.push([_,_,_,B,W,W,W,W,W,W,W,W,B,_,_,_,_,_,_,_]);
  for (let i = 0; i < 12; i++) {
    const row = new Array(20).fill(_);
    for (let c = 2; c < 16; c++) row[c] = i % 2 === 0 ? W : G;
    row[2] = B; row[15] = B;
    rows.push(row);
  }
  rows.push([_,_,_,B,B,B,B,_,_,_,B,B,B,B,_,_,_,_,_,_]);
  rows.push([_,_,B,B,B,B,B,_,_,_,B,B,B,B,B,_,_,_,_,_]);
  for (let i = rows.length; i < 22; i++) rows.push(new Array(20).fill(_));
  return rows;
}
function makeEagleSprite(): Sprite {
  const _ = '.', B = '#543', W = '#876', E = '#ff0', K = '#222';
  return [
    [_,_,_,_,_,_,B,B,_,_,_,_,_,_,_,_,_,_],
    [W,W,_,_,_,B,B,B,B,_,_,_,W,W,_,_,_,_],
    [W,W,W,_,B,E,B,E,B,B,_,W,W,W,_,_,_,_],
    [_,W,W,B,B,B,K,B,B,B,B,W,W,_,_,_,_,_],
    [_,_,W,B,B,B,B,B,B,B,W,_,_,_,_,_,_,_],
    [_,_,_,B,B,B,B,B,B,B,_,_,_,_,_,_,_,_],
    [_,_,_,_,B,B,B,B,B,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeTurtleSprite(): Sprite {
  const _ = '.', G = '#3a5', D = '#285', S = '#a74', E = '#222';
  return [
    [_,_,_,S,S,S,S,S,_,_,_,_,_,_],
    [_,_,S,S,S,S,S,S,S,_,_,_,_,_],
    [_,G,E,G,S,S,S,G,E,G,_,_,_,_],
    [_,G,G,G,S,S,S,G,G,G,_,_,_,_],
    [G,G,G,G,D,D,D,G,G,G,G,_,_,_],
    [G,G,G,G,D,D,D,G,G,G,G,_,_,_],
    [_,G,G,G,G,G,G,G,G,G,_,_,_,_],
    [_,_,G,G,G,G,G,G,G,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeShellSprite(): Sprite {
  const _ = '.', S = '#a74', D = '#853';
  return [
    [_,_,S,S,S,S,S,S,_,_,_,_,_,_],
    [_,S,S,D,S,S,D,S,S,_,_,_,_,_],
    [S,S,S,S,D,D,S,S,S,S,_,_,_,_],
    [S,S,S,S,S,S,S,S,S,S,_,_,_,_],
    [_,S,S,S,S,S,S,S,S,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeMonkeySprite(): Sprite {
  const _ = '.', C = '#a64', D = '#843', E = '#222', F = '#dc8';
  return [
    [_,_,_,D,D,D,D,_,_,_,_,_,_,_],
    [_,_,D,C,C,C,C,D,_,_,_,_,_,_],
    [_,D,C,E,C,C,E,C,D,_,_,_,_,_],
    [_,D,C,C,F,F,C,C,D,_,_,_,_,_],
    [_,_,D,C,C,C,C,D,_,_,_,_,_,_],
    [_,D,C,C,C,C,C,C,D,_,_,_,_,_],
    [D,C,C,C,C,C,C,C,C,D,_,_,_,_],
    [D,C,C,C,C,C,C,C,C,D,_,_,_,_],
    [_,D,C,C,C,C,C,C,D,_,_,_,_,_],
    [_,_,D,D,_,_,D,D,_,_,_,_,_,_],
    [_,D,D,D,_,_,D,D,D,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeFishSprite(): Sprite {
  const _ = '.', C = '#48d', D = '#269', E = '#222', T = '#6af';
  return [
    [_,_,_,_,C,C,_,_,_,_,_,_],
    [_,_,C,C,C,C,C,C,_,_,_,_],
    [_,C,E,C,C,C,C,C,C,_,_,_],
    [T,C,C,C,C,C,C,C,C,C,_,_],
    [T,C,C,C,C,C,C,C,C,C,_,_],
    [_,C,C,C,C,C,C,C,C,_,_,_],
    [_,_,D,D,C,C,D,D,_,_,_,_],
    [_,_,_,_,D,D,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeCrowSprite(): Sprite {
  const _ = '.', B = '#222', G = '#444', E = '#ff0';
  return [
    [_,_,_,_,B,B,_,_,_,_,_,_,_,_,_,_],
    [G,G,_,B,B,B,B,_,_,G,G,_,_,_,_,_],
    [G,G,G,B,E,B,E,B,G,G,G,_,_,_,_,_],
    [_,G,G,B,B,B,B,B,G,G,_,_,_,_,_,_],
    [_,_,G,B,B,B,B,B,G,_,_,_,_,_,_,_],
    [_,_,_,B,B,B,B,B,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
    [_,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_],
  ];
}
function makeBossSprite(color1: string, color2: string): Sprite {
  const _ = '.', C = color1, D = color2, B = '#222', W = '#fff', E = '#f00';
  const rows: Sprite = [];
  rows.push([_,_,_,_,_,B,B,B,B,B,B,B,B,_,_,_,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,_,B,C,C,C,C,C,C,C,C,B,_,_,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,B,C,C,C,C,C,C,C,C,C,C,B,_,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,B,C,W,E,C,C,C,C,W,E,C,C,C,B,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,B,C,C,C,C,B,B,C,C,C,C,C,C,B,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,B,C,C,C,C,C,C,C,C,C,C,B,_,_,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,_,B,B,B,B,B,B,B,B,B,B,_,_,_,_,_,_,_,_,_,_,_,_,_,_]);
  for (let i = 0; i < 14; i++) {
    const row = new Array(28).fill(_);
    for (let c = 3; c < 20; c++) row[c] = i % 2 === 0 ? C : D;
    row[3] = B; row[19] = B;
    rows.push(row);
  }
  rows.push([_,_,_,_,B,B,B,B,_,_,_,_,_,B,B,B,B,_,_,_,_,_,_,_,_,_,_,_]);
  rows.push([_,_,_,B,B,B,B,B,_,_,_,_,_,B,B,B,B,B,_,_,_,_,_,_,_,_,_,_]);
  for (let i = rows.length; i < 28; i++) rows.push(new Array(28).fill(_));
  return rows;
}
// projectile sprites
function makeProjectileSprite(color: string): Sprite {
  const _ = '.', C = color;
  return [[_,C,C,_,_,_,_,_],[C,C,C,C,_,_,_,_],[C,C,C,C,_,_,_,_],[_,C,C,_,_,_,_,_],
    [_,_,_,_,_,_,_,_],[_,_,_,_,_,_,_,_],[_,_,_,_,_,_,_,_],[_,_,_,_,_,_,_,_]];
}
// item sprites
function makeItemSprite(c1: string, c2: string): Sprite {
  const _ = '.';
  return [
    [_,_,c1,c1,c1,_,_,_,_,_,_,_,_,_],
    [_,c1,c2,c2,c2,c1,_,_,_,_,_,_,_,_],
    [c1,c2,c2,c2,c2,c2,c1,_,_,_,_,_,_,_],
    [c1,c2,c2,c2,c2,c2,c1,_,_,_,_,_,_,_],
    [c1,c2,c2,c2,c2,c2,c1,_,_,_,_,_,_,_],
    [_,c1,c2,c2,c2,c1,_,_,_,_,_,_,_,_],
    [_,_,c1,c1,c1,_,_,_,_,_,_,_,_,_],
  ];
}

const BOSS_COLORS: Record<string, [string, string]> = {
  boss_trash: ['#666', '#444'],
  boss_scrap: ['#996', '#774'],
  boss_pharaoh: ['#da4', '#b82'],
  boss_bear: ['#eef', '#cce'],
  boss_ape: ['#a64', '#843'],
  boss_kraken: ['#448', '#226'],
  boss_storm: ['#669', '#447'],
};

function getEnemySprite(sk: string): Sprite {
  switch (sk) {
    case 'rat': return makeSmallEnemy('#888', '#f00', 12);
    case 'cat': return makeSmallEnemy('#c84', '#0f0', 14);
    case 'possum': return makeSmallEnemy('#aaa', '#222', 12);
    case 'crow': return makeCrowSprite();
    case 'snake': return makeSnakeSprite();
    case 'bat': return makeBatSprite();
    case 'crab': return makeCrabSprite();
    case 'scorpion': return makeScorpionSprite();
    case 'yeti': return makeYetiSprite();
    case 'monkey': return makeMonkeySprite();
    case 'fish': return makeFishSprite();
    case 'eagle': return makeEagleSprite();
    case 'turtle': return makeTurtleSprite();
    case 'shell': return makeShellSprite();
    case 'snowball': return makeProjectileSprite('#eef');
    case 'coconut': return makeProjectileSprite('#a74');
    default:
      if (sk.startsWith('boss_')) {
        const [c1, c2] = BOSS_COLORS[sk] ?? ['#666', '#444'];
        return makeBossSprite(c1, c2);
      }
      return makeSmallEnemy('#888', '#f00', 12);
  }
}

function getItemSprite(sk: string): Sprite {
  switch (sk) {
    case 'trash_bag': return makeItemSprite('#666', '#888');
    case 'goggles': return makeItemSprite('#f80', '#fa0');
    case 'mask': return makeItemSprite('#fff', '#eee');
    case 'tail_leaf': return makeItemSprite('#2a2', '#4c4');
    case 'oneup': return makeItemSprite('#4f4', '#8f8');
    default: return makeItemSprite('#888', '#aaa');
  }
}

// ── tile drawing ────────────────────────────────────────────────
function drawTile(ctx: CanvasRenderingContext2D, tile: Tile, x: number, y: number, theme: TileTheme) {
  switch (tile) {
    case Tile.GRASS: {
      ctx.fillStyle = theme.groundA; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = theme.groundB; ctx.fillRect(x + 3, y + 6, 4, 3); ctx.fillRect(x + 10, y + 10, 3, 3);
      ctx.fillStyle = theme.grassTop; ctx.fillRect(x, y, T, 4);
      ctx.fillStyle = theme.grassBot;
      ctx.fillRect(x + 1, y + 1, 3, 1); ctx.fillRect(x + 6, y + 2, 2, 1); ctx.fillRect(x + 11, y + 1, 3, 1);
      // grass blades
      ctx.fillRect(x + 2, y - 1, 1, 2); ctx.fillRect(x + 7, y - 1, 1, 2); ctx.fillRect(x + 13, y, 1, 1);
      break;
    }
    case Tile.ICE: {
      ctx.fillStyle = '#8ab8d8'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#7aa8c8'; ctx.fillRect(x + 2, y + 5, 5, 4); ctx.fillRect(x + 9, y + 9, 4, 4);
      ctx.fillStyle = '#b0daf0'; ctx.fillRect(x, y, T, 4);
      ctx.fillStyle = '#d0eeff';
      ctx.fillRect(x + 2, y + 1, 4, 1); ctx.fillRect(x + 9, y, 3, 2);
      ctx.fillStyle = 'rgba(255,255,255,0.3)';
      ctx.fillRect(x + 1, y + 2, 6, 1); ctx.fillRect(x + 10, y + 6, 4, 1);
      break;
    }
    case Tile.GROUND: {
      ctx.fillStyle = theme.groundA; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = theme.groundB;
      ctx.fillRect(x + 2, y + 3, 3, 3); ctx.fillRect(x + 8, y + 8, 4, 3);
      ctx.fillRect(x + 12, y + 2, 2, 2); ctx.fillRect(x + 1, y + 10, 3, 2);
      break;
    }
    case Tile.BRICK:
    case Tile.HIT_BRICK: {
      ctx.fillStyle = theme.brickA; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = theme.brickM;
      ctx.fillRect(x, y, T, 1); ctx.fillRect(x, y + 7, T, 1);
      ctx.fillRect(x + 7, y, 1, 8); ctx.fillRect(x + 3, y + 8, 1, 8); ctx.fillRect(x + 11, y + 8, 1, 8);
      // highlights
      ctx.fillStyle = theme.brickB;
      ctx.fillRect(x + 1, y + 1, 2, 1); ctx.fillRect(x + 9, y + 1, 2, 1);
      ctx.fillRect(x + 5, y + 9, 2, 1); ctx.fillRect(x + 13, y + 9, 2, 1);
      // shadow on bottom/right edges
      ctx.fillStyle = 'rgba(0,0,0,0.15)';
      ctx.fillRect(x + 6, y + 5, 1, 2); ctx.fillRect(x + 1, y + 13, 2, 2);
      if (tile === Tile.HIT_BRICK) { ctx.fillStyle = 'rgba(0,0,0,0.2)'; ctx.fillRect(x, y, T, T); }
      break;
    }
    case Tile.QUESTION: {
      ctx.fillStyle = '#da2'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#fb4'; ctx.fillRect(x + 1, y + 1, T - 2, T - 2);
      ctx.fillStyle = '#fda'; ctx.fillRect(x + 2, y + 2, 3, 2);
      ctx.fillStyle = '#c80'; ctx.fillRect(x + T - 3, y + T - 3, 2, 2);
      ctx.fillStyle = '#fff'; ctx.font = 'bold 10px monospace'; ctx.fillText('?', x + 4, y + 12);
      ctx.fillStyle = 'rgba(255,255,255,0.3)'; ctx.fillRect(x + 1, y + 1, T - 2, 1);
      break;
    }
    case Tile.POWERUP_BOX: {
      ctx.fillStyle = '#c22'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#e44'; ctx.fillRect(x + 1, y + 1, T - 2, T - 2);
      ctx.fillStyle = '#f88'; ctx.fillRect(x + 2, y + 2, 3, 2);
      ctx.fillStyle = '#a11'; ctx.fillRect(x + T - 3, y + T - 3, 2, 2);
      ctx.fillStyle = '#fff'; ctx.font = 'bold 10px monospace'; ctx.fillText('!', x + 5, y + 12);
      ctx.fillStyle = 'rgba(255,255,255,0.3)'; ctx.fillRect(x + 1, y + 1, T - 2, 1);
      break;
    }
    case Tile.SPENT_BOX: {
      ctx.fillStyle = '#444'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#555'; ctx.fillRect(x + 1, y + 1, T - 2, T - 2);
      ctx.fillStyle = '#4a4a4a'; ctx.fillRect(x + 3, y + 3, 3, 3); ctx.fillRect(x + 9, y + 9, 3, 3);
      break;
    }
    case Tile.PIPE_TL: case Tile.PIPE_TR:
    case Tile.WARP_PIPE_TL: case Tile.WARP_PIPE_TR: {
      // garbage can lid — rounded dome shape
      const cx0 = x + T / 2;
      // lid dome
      ctx.fillStyle = '#7a7a7a';
      ctx.beginPath(); ctx.ellipse(cx0, y + 6, 7, 5, 0, Math.PI, 0); ctx.fill();
      // lid rim
      ctx.fillStyle = '#8a8a8a';
      ctx.fillRect(x + 1, y + 5, T - 2, 3);
      ctx.fillStyle = '#999';
      ctx.fillRect(x + 1, y + 5, T - 2, 1);
      // handle on top
      ctx.fillStyle = '#aaa';
      ctx.fillRect(x + 5, y + 1, 6, 2);
      ctx.fillStyle = '#bbb';
      ctx.fillRect(x + 6, y, 4, 2);
      // can body peeking below lid
      ctx.fillStyle = '#606060';
      ctx.fillRect(x + 2, y + 8, T - 4, T - 8);
      // highlight strip
      ctx.fillStyle = 'rgba(255,255,255,0.15)';
      ctx.fillRect(x + 4, y + 8, 2, T - 8);
      break;
    }
    case Tile.PIPE_L: case Tile.PIPE_R: {
      // garbage can body — metal cylinder with ridges and dents
      // main body
      ctx.fillStyle = '#606060';
      ctx.fillRect(x + 2, y, T - 4, T);
      // left dark edge (rounded look)
      ctx.fillStyle = '#4a4a4a';
      ctx.fillRect(x + 2, y, 1, T);
      ctx.fillRect(x + 3, y, 1, T);
      // right dark edge
      ctx.fillStyle = '#505050';
      ctx.fillRect(x + T - 3, y, 1, T);
      ctx.fillRect(x + T - 4, y, 1, T);
      // horizontal band ridges
      ctx.fillStyle = '#6e6e6e';
      ctx.fillRect(x + 3, y + 3, T - 6, 1);
      ctx.fillRect(x + 3, y + T - 4, T - 6, 1);
      // center highlight strip (cylindrical sheen)
      ctx.fillStyle = 'rgba(255,255,255,0.12)';
      ctx.fillRect(x + 5, y, 1, T);
      ctx.fillStyle = 'rgba(255,255,255,0.08)';
      ctx.fillRect(x + 6, y, 1, T);
      // vertical ridge lines
      ctx.fillStyle = 'rgba(0,0,0,0.08)';
      ctx.fillRect(x + 8, y, 1, T);
      ctx.fillRect(x + 10, y, 1, T);
      break;
    }
    case Tile.STONE: {
      ctx.fillStyle = theme.stoneA; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = theme.stoneB;
      ctx.fillRect(x + 1, y + 1, 5, 5); ctx.fillRect(x + 8, y + 7, 5, 5);
      ctx.fillRect(x + 10, y + 1, 4, 3);
      ctx.fillStyle = 'rgba(255,255,255,0.1)'; ctx.fillRect(x, y, T, 1);
      ctx.fillStyle = 'rgba(0,0,0,0.1)'; ctx.fillRect(x, y + T - 1, T, 1);
      break;
    }
    case Tile.FLAG_POLE: {
      ctx.fillStyle = '#999'; ctx.fillRect(x + 7, y, 2, T);
      ctx.fillStyle = '#bbb'; ctx.fillRect(x + 7, y, 1, T);
      break;
    }
    case Tile.FLAG_TOP: {
      ctx.fillStyle = '#999'; ctx.fillRect(x + 7, y, 2, T);
      ctx.fillStyle = '#bbb'; ctx.fillRect(x + 7, y, 1, T);
      // flag
      ctx.fillStyle = '#e33'; ctx.fillRect(x, y, 7, 8);
      ctx.fillStyle = '#f55'; ctx.fillRect(x, y, 7, 3);
      ctx.fillStyle = '#c22'; ctx.fillRect(x, y + 6, 7, 2);
      // star on flag
      ctx.fillStyle = '#ff0';
      ctx.fillRect(x + 3, y + 3, 1, 2); ctx.fillRect(x + 2, y + 4, 3, 1);
      break;
    }
    case Tile.CASTLE_WALL: {
      ctx.fillStyle = '#bb9'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#998';
      ctx.fillRect(x, y + 7, T, 1); ctx.fillRect(x + 7, y, 1, T);
      ctx.fillStyle = '#ccb'; ctx.fillRect(x + 1, y + 1, 2, 2);
      ctx.fillStyle = 'rgba(0,0,0,0.05)'; ctx.fillRect(x + 5, y + 9, 6, 5);
      break;
    }
    case Tile.CASTLE_TOP: {
      ctx.fillStyle = '#bb9'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#ddb';
      ctx.fillRect(x, y, 4, 6); ctx.fillRect(x + 6, y, 4, 6); ctx.fillRect(x + 12, y, 4, 6);
      ctx.fillStyle = '#ccb';
      ctx.fillRect(x + 1, y + 1, 2, 2); ctx.fillRect(x + 7, y + 1, 2, 2); ctx.fillRect(x + 13, y + 1, 2, 2);
      break;
    }
    case Tile.PLATFORM: {
      ctx.fillStyle = '#997755'; ctx.fillRect(x, y, T, 5);
      ctx.fillStyle = '#886644'; ctx.fillRect(x, y + 5, T, 1);
      ctx.fillStyle = '#aa8866'; ctx.fillRect(x, y, T, 2);
      ctx.fillStyle = 'rgba(0,0,0,0.1)'; ctx.fillRect(x, y + 4, T, 1);
      break;
    }
    case Tile.CLOUD: {
      ctx.fillStyle = '#eef4ff'; ctx.fillRect(x, y, T, 5);
      ctx.fillStyle = '#dde8f0'; ctx.fillRect(x, y + 5, T, 1);
      ctx.fillStyle = '#fff'; ctx.fillRect(x + 2, y + 1, 4, 1); ctx.fillRect(x + 10, y, 3, 1);
      break;
    }
    case Tile.WATER: {
      ctx.fillStyle = 'rgba(20,70,170,0.55)'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = 'rgba(60,140,220,0.25)';
      ctx.fillRect(x + 1, y + 2, 5, 2); ctx.fillRect(x + 8, y + 8, 5, 2);
      ctx.fillStyle = 'rgba(140,200,255,0.2)';
      ctx.fillRect(x + 3, y + 5, 3, 1); ctx.fillRect(x + 10, y + 12, 4, 1);
      break;
    }
    case Tile.QUICKSAND: {
      ctx.fillStyle = '#c99444'; ctx.fillRect(x, y, T, T);
      ctx.fillStyle = '#b88333';
      ctx.fillRect(x + 2, y + 3, 4, 2); ctx.fillRect(x + 8, y + 7, 5, 2);
      ctx.fillStyle = '#daa555';
      ctx.fillRect(x + 1, y + 1, 3, 1); ctx.fillRect(x + 10, y + 4, 3, 1);
      break;
    }
    case Tile.SLOPE_UP: {
      ctx.beginPath();
      ctx.moveTo(x, y + T); ctx.lineTo(x + T, y); ctx.lineTo(x + T, y + T); ctx.closePath();
      ctx.fillStyle = theme.grassTop; ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,0.1)';
      ctx.beginPath(); ctx.moveTo(x, y + T); ctx.lineTo(x + T, y); ctx.lineTo(x + T, y + 2); ctx.lineTo(x, y + T); ctx.fill();
      break;
    }
    case Tile.SLOPE_DOWN: {
      ctx.beginPath();
      ctx.moveTo(x, y); ctx.lineTo(x + T, y + T); ctx.lineTo(x, y + T); ctx.closePath();
      ctx.fillStyle = theme.grassTop; ctx.fill();
      ctx.fillStyle = 'rgba(255,255,255,0.1)';
      ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + T, y + T); ctx.lineTo(x + T - 2, y + T); ctx.lineTo(x, y + 2); ctx.fill();
      break;
    }
  }
}

// ── background drawing ──────────────────────────────────────────
function drawBackground(ctx: CanvasRenderingContext2D, bg: BgTheme, camX: number, _camY: number, w: number, h: number, time: number) {
  // sky gradient
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, bg.skyTop);
  grad.addColorStop(0.7, bg.skyBot);
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);

  // distant clouds (slow parallax)
  const dcx = -(camX * 0.08) % 300;
  ctx.fillStyle = bg.cloudColor;
  ctx.globalAlpha = 0.3;
  for (let i = 0; i < 4; i++) {
    const bx = dcx + i * 150 + 30;
    const by = 10 + (i * 7) % 15;
    ctx.beginPath();
    ctx.arc(bx, by, 18, 0, Math.PI * 2);
    ctx.arc(bx + 22, by - 5, 14, 0, Math.PI * 2);
    ctx.arc(bx + 40, by - 2, 16, 0, Math.PI * 2);
    ctx.arc(bx + 10, by + 2, 12, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.globalAlpha = 1;

  // near clouds
  const cx = -(camX * 0.2) % 200;
  ctx.fillStyle = bg.cloudColor;
  for (let i = 0; i < 6; i++) {
    const bx = cx + i * 100 + 20;
    const by = 25 + (i % 3) * 18;
    ctx.beginPath();
    ctx.arc(bx, by, 10, 0, Math.PI * 2);
    ctx.arc(bx + 12, by - 4, 8, 0, Math.PI * 2);
    ctx.arc(bx + 22, by - 1, 10, 0, Math.PI * 2);
    ctx.arc(bx + 7, by + 3, 7, 0, Math.PI * 2);
    ctx.fill();
    // cloud highlight
    ctx.fillStyle = 'rgba(255,255,255,0.4)';
    ctx.beginPath(); ctx.arc(bx + 5, by - 5, 5, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = bg.cloudColor;
  }

  // far scenery - mid parallax layer
  const fx2 = -(camX * 0.15) % 200;
  ctx.globalAlpha = 0.35;
  ctx.fillStyle = bg.farColor;
  switch (bg.farType) {
    case 'hills':
      for (let i = 0; i < 5; i++) {
        const bx = fx2 + i * 100;
        ctx.beginPath(); ctx.arc(bx, h - 30, 60, Math.PI, 0); ctx.fill();
      }
      break;
    case 'mountains':
      for (let i = 0; i < 4; i++) {
        const bx = fx2 + i * 120;
        ctx.beginPath(); ctx.moveTo(bx, h - 30); ctx.lineTo(bx + 40, h - 110); ctx.lineTo(bx + 80, h - 30); ctx.fill();
      }
      break;
  }
  ctx.globalAlpha = 1;

  // far scenery - main layer
  const fx = -(camX * 0.3) % 160;
  ctx.fillStyle = bg.farColor;
  switch (bg.farType) {
    case 'hills':
      for (let i = 0; i < 7; i++) {
        const bx = fx + i * 75;
        const rr = 35 + (i * 11) % 20;
        ctx.beginPath(); ctx.arc(bx, h - 40, rr, Math.PI, 0); ctx.fill();
      }
      // grass on hills
      ctx.fillStyle = 'rgba(50,120,50,0.3)';
      for (let i = 0; i < 7; i++) {
        const bx = fx + i * 75;
        ctx.beginPath(); ctx.arc(bx, h - 40, 30, Math.PI, 0); ctx.fill();
      }
      break;
    case 'buildings': {
      for (let i = 0; i < 9; i++) {
        const bx = fx + i * 45;
        const bh = 25 + (i * 17) % 45;
        ctx.fillStyle = bg.farColor;
        ctx.fillRect(bx, h - 40 - bh, 28, bh);
        // windows
        ctx.fillStyle = 'rgba(255,220,100,0.6)';
        for (let wy = 0; wy < Math.floor(bh / 10); wy++) {
          for (let wx = 0; wx < 3; wx++) {
            if ((wy + wx + i) % 3 !== 0)
              ctx.fillRect(bx + 3 + wx * 8, h - 40 - bh + 4 + wy * 10, 4, 5);
          }
        }
      }
      break;
    }
    case 'pyramids':
      for (let i = 0; i < 4; i++) {
        const bx = fx + i * 120 + 20;
        ctx.fillStyle = bg.farColor;
        ctx.beginPath(); ctx.moveTo(bx, h - 40); ctx.lineTo(bx + 40, h - 100); ctx.lineTo(bx + 80, h - 40); ctx.fill();
        // brick lines
        ctx.strokeStyle = 'rgba(0,0,0,0.1)';
        ctx.lineWidth = 0.5;
        for (let ly = 0; ly < 6; ly++) {
          const yy = h - 40 - ly * 10;
          const lx = bx + (ly * 7);
          ctx.beginPath(); ctx.moveTo(lx, yy); ctx.lineTo(bx + 80 - ly * 7, yy); ctx.stroke();
        }
      }
      break;
    case 'mountains':
      for (let i = 0; i < 6; i++) {
        const bx = fx + i * 90;
        const mh = 50 + (i * 13) % 40;
        ctx.fillStyle = bg.farColor;
        ctx.beginPath(); ctx.moveTo(bx, h - 40); ctx.lineTo(bx + 25, h - 40 - mh); ctx.lineTo(bx + 50, h - 40); ctx.fill();
        // snow cap
        ctx.fillStyle = 'rgba(255,255,255,0.6)';
        ctx.beginPath();
        ctx.moveTo(bx + 25, h - 40 - mh);
        ctx.lineTo(bx + 20, h - 40 - mh + 12);
        ctx.lineTo(bx + 30, h - 40 - mh + 12);
        ctx.fill();
      }
      break;
    case 'trees':
      for (let i = 0; i < 10; i++) {
        const bx = fx + i * 42 + 10;
        const th = 15 + (i * 7) % 10;
        // trunk
        ctx.fillStyle = '#5a3a20';
        ctx.fillRect(bx + 6, h - 40 - th, 4, th);
        // foliage layers
        ctx.fillStyle = bg.farColor;
        ctx.beginPath();
        ctx.arc(bx + 8, h - 40 - th - 5, 10, 0, Math.PI * 2); ctx.fill();
        ctx.fillStyle = 'rgba(30,100,30,0.5)';
        ctx.beginPath();
        ctx.arc(bx + 8, h - 40 - th - 10, 7, 0, Math.PI * 2); ctx.fill();
      }
      break;
    case 'coral':
      for (let i = 0; i < 8; i++) {
        const bx = fx + i * 55 + 10;
        const ch = 15 + (i * 13) % 30;
        // coral branches
        ctx.fillStyle = bg.farColor;
        ctx.fillRect(bx, h - 40 - ch, 5, ch);
        ctx.fillRect(bx + 8, h - 40 - ch * 0.7, 4, ch * 0.7);
        ctx.fillRect(bx + 14, h - 40 - ch * 0.5, 3, ch * 0.5);
        // coral tips
        ctx.fillStyle = 'rgba(255,100,100,0.4)';
        ctx.beginPath(); ctx.arc(bx + 2, h - 40 - ch, 4, 0, Math.PI * 2); ctx.fill();
        ctx.beginPath(); ctx.arc(bx + 10, h - 40 - ch * 0.7, 3, 0, Math.PI * 2); ctx.fill();
      }
      break;
    case 'clouds':
      for (let i = 0; i < 6; i++) {
        const bx = fx + i * 80 + 10;
        ctx.beginPath();
        ctx.arc(bx, h - 55, 16, 0, Math.PI * 2);
        ctx.arc(bx + 20, h - 60, 12, 0, Math.PI * 2);
        ctx.arc(bx + 10, h - 50, 10, 0, Math.PI * 2);
        ctx.fill();
      }
      break;
  }

  // ground gradient strip
  ctx.fillStyle = 'rgba(0,0,0,0.08)';
  ctx.fillRect(0, h - 42, w, 2);

  // animated birds / butterflies flying across
  for (let i = 0; i < 4; i++) {
    const seed = i * 97 + 13;
    const birdY = 15 + (seed * 7) % 50;
    const birdX = ((time * (12 + i * 4) + seed * 31) % (w + 60)) - 30;
    const wingPhase = Math.sin(time * 8 + i * 2);
    ctx.fillStyle = bg.farType === 'coral' ? 'rgba(100,180,255,0.4)' : 'rgba(40,40,40,0.35)';
    ctx.beginPath();
    // body
    ctx.ellipse(birdX, birdY, 2, 1, 0, 0, Math.PI * 2); ctx.fill();
    // wings
    ctx.beginPath();
    ctx.moveTo(birdX, birdY);
    ctx.quadraticCurveTo(birdX - 4, birdY - 3 * wingPhase, birdX - 7, birdY - 1 * wingPhase);
    ctx.moveTo(birdX, birdY);
    ctx.quadraticCurveTo(birdX + 4, birdY - 3 * wingPhase, birdX + 7, birdY - 1 * wingPhase);
    ctx.stroke();
  }

  // shooting stars (occasional)
  const starPhase = Math.floor(time * 0.3) % 7;
  if (starPhase < 2) {
    const starT = (time * 0.3 - Math.floor(time * 0.3)) * 3;
    if (starT < 1) {
      const sx = 40 + starPhase * 80 + starT * 120;
      const sy = 5 + starPhase * 10 + starT * 30;
      ctx.strokeStyle = 'rgba(255,255,220,0.7)';
      ctx.lineWidth = 0.8;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(sx - 15, sy - 5); ctx.stroke();
      ctx.fillStyle = 'rgba(255,255,220,0.9)';
      ctx.beginPath(); ctx.arc(sx, sy, 1, 0, Math.PI * 2); ctx.fill();
    }
  }

  // twinkling stars in sky
  for (let i = 0; i < 12; i++) {
    const sx = (i * 29 + 7) % w;
    const sy = (i * 13 + 3) % 35;
    const twinkle = Math.sin(time * 3 + i * 1.7) * 0.5 + 0.5;
    ctx.fillStyle = `rgba(255,255,255,${twinkle * 0.4})`;
    ctx.fillRect(sx, sy, 1, 1);
  }

  // foreground vegetation sway (grass blades at bottom)
  const grassX = -(camX * 0.9) % 20;
  ctx.strokeStyle = 'rgba(60,130,60,0.25)';
  ctx.lineWidth = 0.6;
  for (let i = 0; i < Math.ceil(w / 10) + 2; i++) {
    const gx = grassX + i * 10;
    const sway = Math.sin(time * 2 + i * 0.7) * 2;
    ctx.beginPath();
    ctx.moveTo(gx, h - 42);
    ctx.quadraticCurveTo(gx + sway, h - 50, gx + sway * 1.5, h - 55);
    ctx.stroke();
  }

  // weather particles
  if (bg.weatherType) {
    const wt = bg.weatherType;
    const count = wt === 'snow' ? 70 : wt === 'rain' ? 80 : 50;
    for (let i = 0; i < count; i++) {
      const seed = i * 137 + 42;
      const px = ((seed * 7 + time * (25 + i * 2.5) + camX * 0.5) % (w + 40)) - 20;
      const py = ((seed * 13 + time * (18 + i * 1.5)) % (h + 20)) - 10;
      if (wt === 'snow') {
        const sz = 1 + (i % 3);
        ctx.fillStyle = `rgba(255,255,255,${0.5 + (i % 3) * 0.15})`;
        ctx.beginPath(); ctx.arc(px, py, sz * 0.5, 0, Math.PI * 2); ctx.fill();
      } else if (wt === 'sand') {
        ctx.fillStyle = `rgba(220,180,80,${0.4 + (i % 3) * 0.1})`;
        ctx.fillRect(px, py, 1, 1);
      } else if (wt === 'bubbles') {
        ctx.strokeStyle = `rgba(150,220,255,${0.3 + (i % 3) * 0.1})`;
        ctx.lineWidth = 0.3;
        const bubbleR = 1.5 + i % 3;
        ctx.beginPath(); ctx.arc(px, py, bubbleR, 0, Math.PI * 2); ctx.stroke();
        // bubble shine
        ctx.fillStyle = `rgba(200,240,255,${0.15 + (i % 2) * 0.1})`;
        ctx.beginPath(); ctx.arc(px - bubbleR * 0.3, py - bubbleR * 0.3, bubbleR * 0.3, 0, Math.PI * 2); ctx.fill();
      } else {
        // rain with splashes
        ctx.fillStyle = `rgba(130,170,255,${0.3 + (i % 2) * 0.1})`;
        ctx.fillRect(px, py, 0.5, 3 + i % 2);
        // splash at bottom
        if (py > h - 50 && py < h - 42) {
          ctx.fillStyle = 'rgba(130,170,255,0.2)';
          ctx.fillRect(px - 1, h - 43, 3, 1);
        }
      }
    }
  }
}

// ── coin animation ──────────────────────────────────────────────
function drawCoin(ctx: CanvasRenderingContext2D, x: number, y: number, time: number) {
  const phase = Math.floor(time * 4) % 4;
  const w = [10, 6, 2, 6][phase];
  const ox = (10 - w) / 2;
  ctx.fillStyle = '#fc0'; ctx.fillRect(x + ox, y, w, 12);
  ctx.fillStyle = '#ffe040'; ctx.fillRect(x + ox + 1, y + 1, Math.max(1, w - 2), 3);
  ctx.fillStyle = '#da0'; ctx.fillRect(x + ox, y + 10, w, 2);
  if (w > 3) {
    ctx.fillStyle = '#fff'; ctx.fillRect(x + ox + 1, y + 2, 1, 2);
  }
}

// ── input handling ──────────────────────────────────────────────
function keyMatch(pressed: string, bound: string): boolean {
  if (pressed === bound) return true;
  if (pressed.toLowerCase() === bound.toLowerCase()) return true;
  return false;
}
function setInput(g: { input: Input[]; turnIndex: number }, key: string, down: boolean, kb: KeyBindings): void {
  const p1 = g.input[0] ?? (g.input[0] = { left: false, right: false, up: false, down: false, jump: false, run: false });
  const p2 = g.input[1] ?? (g.input[1] = { left: false, right: false, up: false, down: false, jump: false, run: false });
  // P1 — custom bindings
  if (keyMatch(key, kb.left)) { p1.left = down; return; }
  if (keyMatch(key, kb.right)) { p1.right = down; return; }
  if (keyMatch(key, kb.up)) { p1.up = down; return; }
  if (keyMatch(key, kb.down)) { p1.down = down; return; }
  if (keyMatch(key, kb.jump)) { p1.jump = down; return; }
  if (keyMatch(key, kb.run)) { p1.run = down; return; }
  // P2 (local co-op) — fixed keys
  switch (key) {
    case 'j': case 'J': p2.left = down; break;
    case 'l': case 'L': p2.right = down; break;
    case 'i': case 'I': p2.up = down; p2.jump = down; break;
    case 'k': case 'K': p2.down = down; break;
    case 'o': case 'O': p2.run = down; break;
  }
}

// ── main component ──────────────────────────────────────────────
export function RaccoonBanditsRun({ mode, levelIdx, onFinish, netSync, remoteName, keyBindings, characterIdx = 0 }: Controls) {
  const kb = keyBindings ?? DEFAULT_KEYS;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const fs = useFullscreen<HTMLDivElement>();
  const gRef = useRef<GameState | null>(null);
  const musicRef = useRef<MusicEngine | null>(null);
  const [musicOn, setMusicOn] = useState(true);
  const [musicVol, setMusicVol] = useState(0.3);
  const timeRef = useRef(0);

  const initLevel = useCallback((idx: number, existingPlayers?: Player[]): GameState | null => {
    const def = ALL_LEVELS[idx];
    if (!def) return null;
    const level = buildLevel(def);
    const numPlayers = mode === 'coop' ? 2 : mode === 'netcoop' ? 1 : 1;
    const players = existingPlayers
      ? existingPlayers.map((p, i) => {
          const sp = level.spawns[Math.min(i, level.spawns.length - 1)];
          return { ...p, x: sp[0] * T, y: sp[1] * T, vx: 0, vy: 0, dead: false, onGround: false, ducking: false };
        })
      : Array.from({ length: numPlayers }, (_, i) => {
          const sp = level.spawns[Math.min(i, level.spawns.length - 1)];
          return newPlayer(sp[0], sp[1], i);
        });
    return {
      phase: 'ready', players, level, levelIdx: idx,
      input: players.map(() => ({ left: false, right: false, up: false, down: false, jump: false, run: false })),
      camX: 0, camY: 0, screenShake: 0,
      bossAlive: def.bossLevel,
      turnIndex: 0, phaseTimer: 1.5,
      mode, remotePlayer: null,
    };
  }, [mode]);

  // init
  useEffect(() => {
    const g = initLevel(levelIdx);
    if (!g) return;
    gRef.current = g;
    if (!musicRef.current) { musicRef.current = new MusicEngine(); musicRef.current.volume = musicVol; }

    // network co-op handlers
    if (netSync) {
      netSync.on({
        onRemotePlayer: (state) => { if (gRef.current) gRef.current.remotePlayer = state; },
        onLevelChange: (idx) => {
          const ng = initLevel(idx, gRef.current?.players);
          if (ng) gRef.current = ng;
        },
      });
    }
  }, [levelIdx, initLevel, netSync]);

  // game loop
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext('2d')!;
    let raf = 0;
    let lastTime = 0;
    let syncTimer = 0;

    const keyDown = (e: KeyboardEvent) => { if (gRef.current) setInput(gRef.current, e.key, true, kb); };
    const keyUp = (e: KeyboardEvent) => { if (gRef.current) setInput(gRef.current, e.key, false, kb); };
    window.addEventListener('keydown', keyDown);
    window.addEventListener('keyup', keyUp);

    function loop(ts: number) {
      raf = requestAnimationFrame(loop);
      const rawDt = lastTime ? (ts - lastTime) / 1000 : 0;
      lastTime = ts;
      const dt = Math.min(rawDt, 1 / 20);
      timeRef.current += dt;
      const g = gRef.current;
      if (!g) return;

      // ── update ──
      if (g.phase === 'ready') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) g.phase = 'playing';
      }

      if (g.phase === 'playing') {
        // step players
        for (let i = 0; i < g.players.length; i++) {
          const p = g.players[i];
          const inp = g.input[Math.min(i, g.input.length - 1)];
          const { hitBlocks, reachedFlag, warp } = stepPlayer(p, inp, g.level, dt);
          for (const [bx, by] of hitBlocks) hitBlock(bx, by, g.level, p);

          // warp pipe entry
          if (warp) {
            p.x = warp.exitX;
            p.y = warp.exitY - p.h;
            p.vx = 0; p.vy = 0;
            musicRef.current?.playTone(440, 0.15);
            musicRef.current?.playTone(660, 0.15);
          }

          // laser fire
          if (inp.run && p.power === 'laser' && Math.floor(p.frame * 4) !== Math.floor((p.frame - dt) * 4)) {
            g.level.entities.push(spawnLaser(p.x + (p.facing === 'right' ? p.w : 0), p.y + 6, p.facing));
          }

          if (reachedFlag) {
            g.phase = 'level_complete'; g.phaseTimer = 2;
            break;
          }
          if (p.dead) {
            if (p.lives <= 0) { g.phase = 'game_over'; g.phaseTimer = 3; }
            else { g.phase = 'dying'; g.phaseTimer = 1.5; }
            break;
          }
        }

        // step entities
        for (const e of g.level.entities) stepEntity(e, g.level, g.players, dt);

        // player-entity interactions
        for (let pi = 0; pi < g.players.length; pi++) {
          const p = g.players[pi];
          const pInp = g.input[Math.min(pi, g.input.length - 1)];
          for (const e of g.level.entities) {
            const r = checkPlayerEntity(p, e);
            if (r === 'stomp') {
              const pts = handleStomp(p, e, g.level);
              p.score += pts;
              if (pts > 0) g.level.entities.push(spawnScorePopup(e.x, e.y, pts));
              if ((e.subKind as string).startsWith('boss') && !e.alive) {
                g.bossAlive = false;
                g.screenShake = 0.5;
              }
              musicRef.current?.playTone(600, 0.1);
            } else if (r === 'hurt') {
              handleHurt(p, e);
              musicRef.current?.playTone(200, 0.2, 'sawtooth');
            } else if (r === 'collect') {
              const pts = handleCollect(p, e, g.level, pInp);
              p.score += pts;
              if (pts > 0) g.level.entities.push(spawnScorePopup(e.x, e.y, pts));
              musicRef.current?.playTone(880, 0.08);
            }
          }
          // laser-entity
          for (const laser of g.level.entities) {
            if (laser.kind !== 'laser') continue;
            for (const e of g.level.entities) {
              if (checkLaserEntity(laser, e)) {
                p.score += 100;
                g.level.entities.push(spawnScorePopup(e.x, e.y, 100));
              }
            }
          }
        }

        // clean dead entities
        g.level.entities = g.level.entities.filter(e => e.alive || e.kind === 'popup');

        // screen shake
        if (g.screenShake > 0) g.screenShake -= dt;

        // network sync
        if (netSync?.connected) {
          syncTimer += dt;
          if (syncTimer >= 0.05) {
            syncTimer = 0;
            if (g.players[0]) netSync.sendPlayerState(g.players[0]);
            if (netSync.isHost) netSync.sendEntities(g.level.entities);
          }
        }
      }

      // phase timers
      if (g.phase === 'dying') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          const ng = initLevel(g.levelIdx, g.players);
          if (ng) { ng.phase = 'ready'; ng.phaseTimer = 1; Object.assign(g, ng); }
        }
      }
      if (g.phase === 'level_complete') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          const nextIdx = g.levelIdx + 1;
          if (nextIdx >= ALL_LEVELS.length) {
            g.phase = 'victory'; g.phaseTimer = 5;
          } else {
            const ng = initLevel(nextIdx, g.players);
            if (ng) {
              Object.assign(g, ng);
              if (netSync?.isHost) netSync.sendLevelChange(nextIdx);
            }
          }
        }
      }
      if (g.phase === 'game_over' || g.phase === 'victory') {
        g.phaseTimer -= dt;
        if (g.phaseTimer <= 0) {
          onFinish({ score: g.players[0]?.score ?? 0, coins: g.players[0]?.coins ?? 0, levelIdx: g.levelIdx });
        }
      }

      // ── music ──
      if (musicRef.current && musicOn) {
        const worldIdx = Math.floor(g.levelIdx / 8);
        const isBossLevel = g.levelIdx % 8 === 7;
        if (g.phase === 'playing') {
          if (isBossLevel && g.bossAlive) musicRef.current.play(BOSS_TRACK);
          else musicRef.current.play(worldTrackIndex(worldIdx));
        } else {
          musicRef.current.stop();
        }
      } else {
        musicRef.current?.stop();
      }

      // ── camera ──
      const alivePlayers = g.players.filter(p => !p.dead);
      if (alivePlayers.length > 0) {
        let midX = 0;
        for (const p of alivePlayers) midX += p.x;
        midX /= alivePlayers.length;
        // also include remote player in camera if net co-op
        if (g.remotePlayer && g.mode === 'netcoop') midX = (midX + g.remotePlayer.x) / 2;
        const targetCamX = midX - VW / 2;
        g.camX += (targetCamX - g.camX) * 0.1;
        g.camX = Math.max(0, Math.min(g.level.cols * T - VW, g.camX));
      }

      // ── render ──
      ctx.imageSmoothingEnabled = true;
      const levelStyle = g.level.def.style ?? 'overground';
      const bg = getStyledBgTheme(BG_THEMES[g.level.def.bg] ?? BG_THEMES.suburb, levelStyle);
      const th = getStyledTileTheme(TILE_THEMES[g.level.def.bg] ?? TILE_THEMES.suburb, levelStyle);

      const shakeX = g.screenShake > 0 ? (Math.random() - 0.5) * 4 : 0;
      const shakeY = g.screenShake > 0 ? (Math.random() - 0.5) * 4 : 0;

      ctx.save();
      ctx.scale(RS, RS);
      ctx.translate(shakeX, shakeY);

      // background
      drawBackground(ctx, bg, g.camX, g.camY, VW, VH, timeRef.current);

      // tiles
      const startCol = Math.max(0, Math.floor(g.camX / T) - 1);
      const endCol = Math.min(g.level.cols, Math.ceil((g.camX + VW) / T) + 1);
      for (let ty = 0; ty < g.level.rows; ty++) {
        for (let tx = startCol; tx < endCol; tx++) {
          const tile = g.level.tiles[ty][tx];
          if (tile !== Tile.AIR) drawTile(ctx, tile, tx * T - g.camX, ty * T, th);
        }
      }

      // entities
      for (const e of g.level.entities) {
        if (!e.alive && e.kind !== 'popup') continue;
        if (e.held) continue; // held shells drawn with player
        const ex = e.x - g.camX;
        const ey = e.y;
        if (ex < -32 || ex > VW + 32) continue;

        if (e.kind === 'popup') {
          ctx.fillStyle = '#fff'; ctx.font = '8px monospace';
          ctx.fillText(String(e.hp), ex, ey);
          continue;
        }
        if (e.kind === 'coin') {
          drawCoin(ctx, ex, ey, timeRef.current);
          continue;
        }
        if (e.kind === 'laser') {
          ctx.fillStyle = '#f44'; ctx.fillRect(ex, ey, e.w, e.h);
          ctx.fillStyle = '#faa'; ctx.fillRect(ex + 1, ey + 1, e.w - 2, e.h - 2);
          continue;
        }
        if (e.kind === 'item') {
          drawItemSprite(ctx, ex, ey, e.w, e.h, e.subKind as string);
          continue;
        }
        // enemy
        drawEnemySprite(ctx, ex, ey, e.w, e.h, e.subKind as string, e.facing === 'right', e.frame, e.vy);
      }

      // remote player (network co-op)
      if (g.remotePlayer && g.mode === 'netcoop') {
        const rp = g.remotePlayer;
        const rx = rp.x - g.camX;
        const isBig = rp.power !== 'small';
        const rh = isBig ? PH_BIG : PH_SMALL;
        const rFrame = walkFrame(timeRef.current, rp.vx ?? 0, true, 0);
        ctx.globalAlpha = 0.8;
        drawRaccoonSprite(ctx, rx, rp.y, PW, rh, PLAYER_COLORS[1], rFrame, rp.facing === 'right');
        ctx.globalAlpha = 1;
        ctx.fillStyle = '#fff'; ctx.font = '6px monospace';
        ctx.fillText(remoteName ?? 'Player 2', rx - 4, rp.y - 4);
      }

      // local players
      for (let i = 0; i < g.players.length; i++) {
        const p = g.players[i];
        if (p.dead && g.phase !== 'dying') continue;
        const px = p.x - g.camX;
        const py = p.y;
        const color = i === 0 ? (CHARACTERS[characterIdx]?.color ?? PLAYER_COLORS[0]) : PLAYER_COLORS[i % PLAYER_COLORS.length];
        const isBig = p.power !== 'small';
        const ph = isBig ? PH_BIG : PH_SMALL;
        const pFrame = walkFrame(timeRef.current, p.vx, p.onGround, p.vy);

        if (p.invTimer > 0 && Math.floor(p.invTimer * 10) % 2 === 0) {
          ctx.globalAlpha = 0.4;
        }
        if (p.starTimer > 0) {
          ctx.globalAlpha = 0.7 + Math.sin(timeRef.current * 10) * 0.3;
        }

        // when sliding, use a different visual
        const actualFrame = p.sliding ? 'walk2' as const : pFrame;
        drawRaccoonSprite(ctx, px, py, PW, ph, color, actualFrame, p.facing === 'right');
        ctx.globalAlpha = 1;

        // sliding sparks
        if (p.sliding) {
          ctx.fillStyle = '#ff0';
          for (let si = 0; si < 3; si++) {
            const sx = px + (p.facing === 'right' ? -2 - si * 3 : PW + 2 + si * 3);
            ctx.fillRect(sx, py + ph - 2 + Math.random() * 2, 2, 1);
          }
        }

        // held shell
        if (p.holdingShell) {
          const shx = p.holdingShell.x - g.camX;
          const shy = p.holdingShell.y;
          drawEnemySprite(ctx, shx, shy, p.holdingShell.w, p.holdingShell.h, 'shell', p.facing === 'right');
        }

        // goggles overlay
        if (p.power === 'laser') {
          ctx.fillStyle = '#f80';
          ctx.fillRect(px + 2, py + 2, 3, 2);
          ctx.fillRect(px + 7, py + 2, 3, 2);
          ctx.fillStyle = '#4cf';
          ctx.fillRect(px + 2.5, py + 2.3, 2, 1.4);
          ctx.fillRect(px + 7.5, py + 2.3, 2, 1.4);
        }
        if (p.power === 'tail' && p.tailFloating) {
          ctx.fillStyle = '#6a6';
          const tx = p.facing === 'right' ? px + PW : px - 4;
          ctx.fillRect(tx, py + ph - 6, 5, 3);
        }

        if (g.players.length > 1 || g.mode === 'netcoop') {
          ctx.fillStyle = color; ctx.font = '6px monospace';
          const pName = i === 0 ? (CHARACTERS[characterIdx]?.name ?? PLAYER_NAMES[0]) : (PLAYER_NAMES[i] ?? `P${i + 1}`);
          ctx.fillText(pName, px - 2, py - 4);
        }
      }

      ctx.restore();

      // ambient overlay for underground/building levels (drawn at RS scale already applied by restore)
      ctx.save();
      ctx.scale(RS, RS);
      if (levelStyle === 'underground') {
        const p0 = g.players[0];
        if (p0) {
          const lx = (p0.x + p0.w / 2) - g.camX;
          const ly = p0.y + p0.h / 2;
          const vg = ctx.createRadialGradient(lx, ly, 40, lx, ly, 140);
          vg.addColorStop(0, 'rgba(0,0,0,0)');
          vg.addColorStop(1, 'rgba(0,0,0,0.4)');
          ctx.fillStyle = vg;
          ctx.fillRect(0, 0, VW, VH);
        }
      } else if (levelStyle === 'building') {
        ctx.fillStyle = 'rgba(0,0,0,0.08)';
        ctx.fillRect(0, 0, VW, VH);
      }
      ctx.restore();

      // ── HUD ──
      ctx.fillStyle = 'rgba(0,0,0,0.6)';
      ctx.fillRect(0, 0, VW, 14);
      ctx.fillStyle = '#fff'; ctx.font = '9px monospace';
      const p0 = g.players[0];
      if (p0) {
        ctx.fillText(`★${p0.score}`, 4, 10);
        ctx.fillText(`♥${p0.lives}`, 70, 10);
        ctx.fillText(`🪙${p0.coins}`, 110, 10);
      }
      ctx.fillText(g.level.def.name, VW - 100, 10);

      // boss HP bar
      if (g.level.def.bossLevel && g.bossAlive) {
        const boss = g.level.entities.find(e => (e.subKind as string).startsWith('boss_') && e.alive);
        if (boss) {
          const maxHp = 8;
          const barW = 60;
          const hpW = (boss.hp / maxHp) * barW;
          ctx.fillStyle = '#400'; ctx.fillRect(VW / 2 - barW / 2, 2, barW, 8);
          ctx.fillStyle = '#f44'; ctx.fillRect(VW / 2 - barW / 2, 2, hpW, 8);
          ctx.fillStyle = '#fff'; ctx.font = '6px monospace';
          ctx.fillText('BOSS', VW / 2 - 10, 9);
        }
      }

      // phase overlays
      if (g.phase === 'ready') {
        ctx.fillStyle = 'rgba(0,0,0,0.5)'; ctx.fillRect(0, 0, VW, VH);
        ctx.fillStyle = '#fff'; ctx.font = '14px monospace'; ctx.textAlign = 'center';
        ctx.fillText(g.level.def.name, VW / 2, VH / 2 - 10);
        ctx.font = '10px monospace';
        ctx.fillText('Get Ready!', VW / 2, VH / 2 + 10);
        ctx.textAlign = 'left';
      }
      if (g.phase === 'game_over') {
        ctx.fillStyle = 'rgba(0,0,0,0.7)'; ctx.fillRect(0, 0, VW, VH);
        ctx.fillStyle = '#f44'; ctx.font = '16px monospace'; ctx.textAlign = 'center';
        ctx.fillText('GAME OVER', VW / 2, VH / 2);
        ctx.textAlign = 'left';
      }
      if (g.phase === 'victory') {
        ctx.fillStyle = 'rgba(0,0,0,0.7)'; ctx.fillRect(0, 0, VW, VH);
        ctx.fillStyle = '#ff0'; ctx.font = '16px monospace'; ctx.textAlign = 'center';
        ctx.fillText('VICTORY!', VW / 2, VH / 2 - 10);
        ctx.font = '10px monospace'; ctx.fillStyle = '#fff';
        ctx.fillText(`Score: ${g.players[0]?.score ?? 0}`, VW / 2, VH / 2 + 10);
        ctx.textAlign = 'left';
      }
    }

    raf = requestAnimationFrame(loop);
    return () => {
      cancelAnimationFrame(raf);
      window.removeEventListener('keydown', keyDown);
      window.removeEventListener('keyup', keyUp);
      musicRef.current?.stop();
    };
  }, [initLevel, levelIdx, onFinish, musicOn, mode, netSync, remoteName, kb]);

  // sync volume changes
  useEffect(() => { if (musicRef.current) musicRef.current.volume = musicVol; }, [musicVol]);

  // touch controls
  const handleTouch = useCallback((btn: string, down: boolean) => {
    if (!gRef.current) return;
    const inp = gRef.current.input[0];
    if (!inp) return;
    switch (btn) {
      case 'left': inp.left = down; break;
      case 'right': inp.right = down; break;
      case 'up': inp.up = down; break;
      case 'down': inp.down = down; break;
      case 'A': inp.jump = down; break;
      case 'B': inp.run = down; break;
    }
  }, []);

  const tb = (btn: string) => ({
    onPointerDown: (e: React.PointerEvent) => { e.preventDefault(); handleTouch(btn, true); },
    onPointerUp: (e: React.PointerEvent) => { e.preventDefault(); handleTouch(btn, false); },
    onPointerLeave: (e: React.PointerEvent) => { e.preventDefault(); handleTouch(btn, false); },
  });

  return (
    <div ref={fs.ref} style={{
      position: 'relative', width: '100%', maxWidth: fs.full ? '100%' : 640, margin: '0 auto', touchAction: 'none',
      ...(fs.full ? { display: 'flex', flexDirection: 'column' as const, alignItems: 'center', justifyContent: 'center', height: '100%', background: '#000' } : {}),
    }}>
      <canvas
        ref={canvasRef}
        width={CW}
        height={CH}
        style={{
          border: fs.full ? 'none' : '2px solid #333', borderRadius: fs.full ? 0 : 4, display: 'block',
          ...(fs.full
            ? { width: '100%', height: '100%', objectFit: 'contain' as const }
            : { width: '100%', aspectRatio: `${VW}/${VH}` }),
        }}
      />
      <div style={{ position: 'absolute', top: 4, right: 4, display: 'flex', gap: 4, alignItems: 'center' }}>
        <button onClick={() => {
          if (musicRef.current) musicRef.current.volume = Math.max(0, musicVol - 0.1);
          setMusicVol(v => Math.max(0, v - 0.1));
        }} style={{ fontSize: 12, padding: '2px 5px', background: '#333', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', lineHeight: 1 }}>
          −
        </button>
        <button onClick={() => {
          // toggle music — also resumes AudioContext on first click
          if (!musicRef.current) musicRef.current = new MusicEngine();
          setMusicOn(m => {
            if (m && musicRef.current) musicRef.current.stop();
            return !m;
          });
        }} style={{ fontSize: 14, padding: '2px 6px', background: '#333', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer' }}>
          {musicOn ? '🔊' : '🔇'}
        </button>
        <button onClick={() => {
          if (musicRef.current) musicRef.current.volume = Math.min(1, musicVol + 0.1);
          setMusicVol(v => Math.min(1, v + 0.1));
        }} style={{ fontSize: 12, padding: '2px 5px', background: '#333', color: '#fff', border: 'none', borderRadius: 4, cursor: 'pointer', lineHeight: 1 }}>
          +
        </button>
        <FullscreenButton full={fs.full} toggle={fs.toggle} />
      </div>
      {/* Touch controls */}
      <div style={{ display: 'flex', justifyContent: 'space-between', padding: '8px 0', userSelect: 'none' }}>
        {/* D-pad */}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 44px)', gridTemplateRows: 'repeat(3, 44px)', gap: 2 }}>
          <div />
          <button {...tb('up')} style={dpadStyle}>▲</button>
          <div />
          <button {...tb('left')} style={dpadStyle}>◄</button>
          <div />
          <button {...tb('right')} style={dpadStyle}>►</button>
          <div />
          <button {...tb('down')} style={dpadStyle}>▼</button>
          <div />
        </div>
        {/* Action buttons */}
        <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
          <button {...tb('B')} style={{ ...actionStyle, background: '#d44' }}>B<br/><span style={{fontSize:8}}>Run</span></button>
          <button {...tb('A')} style={{ ...actionStyle, background: '#4a4' }}>A<br/><span style={{fontSize:8}}>Jump</span></button>
        </div>
      </div>
    </div>
  );
}

const dpadStyle: React.CSSProperties = {
  width: 44, height: 44, fontSize: 18, fontWeight: 'bold',
  background: '#444', color: '#fff', border: '2px solid #666', borderRadius: 6,
  display: 'flex', alignItems: 'center', justifyContent: 'center', cursor: 'pointer',
  touchAction: 'none', userSelect: 'none',
};
const actionStyle: React.CSSProperties = {
  width: 56, height: 56, fontSize: 16, fontWeight: 'bold',
  color: '#fff', border: '2px solid #666', borderRadius: '50%',
  display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
  cursor: 'pointer', touchAction: 'none', userSelect: 'none',
};
