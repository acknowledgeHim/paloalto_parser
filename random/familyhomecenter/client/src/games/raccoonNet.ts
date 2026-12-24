/* ── Raccoon Bandits – network co-op client ───────────────────── */

import type { Player, Entity, Input } from './raccoonLogic.js';

// Minimal player state sent over the wire
export interface NetPlayerState {
  x: number; y: number; vx: number; vy: number;
  facing: string; power: string; dead: boolean;
  frame: number; ducking: boolean; tailFloating: boolean;
  onGround: boolean; score: number; coins: number; lives: number;
}

export interface NetEntityState {
  idx: number;
  x: number; y: number; vx: number; vy: number;
  alive: boolean; hp: number; subKind: string;
  shellMoving?: boolean;
}

type MsgHandler = {
  onJoined?: (opponentName: string) => void;
  onLeft?: () => void;
  onRemotePlayer?: (state: NetPlayerState) => void;
  onRemoteEntities?: (ents: NetEntityState[]) => void;
  onLevelChange?: (idx: number) => void;
  onError?: (msg: string) => void;
};

export class GameSync {
  private ws: WebSocket | null = null;
  private handlers: MsgHandler = {};
  roomCode = '';
  isHost = false;
  connected = false;
  peerName = '';

  connect(wsUrl: string): Promise<void> {
    return new Promise((resolve, reject) => {
      try {
        this.ws = new WebSocket(wsUrl);
      } catch {
        reject(new Error('WebSocket connection failed'));
        return;
      }
      this.ws.onopen = () => { this.connected = true; resolve(); };
      this.ws.onclose = () => { this.connected = false; this.handlers.onLeft?.(); };
      this.ws.onerror = () => { this.connected = false; reject(new Error('WebSocket error')); };
      this.ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string);
          switch (msg.type) {
            case 'created': this.roomCode = msg.code; this.isHost = true; break;
            case 'joined': this.peerName = msg.opponent ?? ''; this.handlers.onJoined?.(this.peerName); break;
            case 'state': this.handlers.onRemotePlayer?.(msg.player); break;
            case 'entities': this.handlers.onRemoteEntities?.(msg.ents); break;
            case 'level': this.handlers.onLevelChange?.(msg.idx); break;
            case 'left': this.handlers.onLeft?.(); break;
            case 'error': this.handlers.onError?.(msg.message); break;
          }
        } catch { /* ignore malformed */ }
      };
    });
  }

  on(handlers: MsgHandler) { Object.assign(this.handlers, handlers); }

  createRoom(memberName: string): void {
    this.send({ type: 'create', name: memberName });
  }
  joinRoom(code: string, memberName: string): void {
    this.send({ type: 'join', code, name: memberName });
  }
  sendPlayerState(p: Player): void {
    const s: NetPlayerState = {
      x: p.x, y: p.y, vx: p.vx, vy: p.vy,
      facing: p.facing, power: p.power, dead: p.dead,
      frame: p.frame, ducking: p.ducking, tailFloating: p.tailFloating,
      onGround: p.onGround, score: p.score, coins: p.coins, lives: p.lives,
    };
    this.send({ type: 'state', player: s });
  }
  sendEntities(ents: Entity[]): void {
    const list: NetEntityState[] = [];
    for (let i = 0; i < ents.length; i++) {
      const e = ents[i];
      if (e.kind !== 'enemy') continue;
      list.push({ idx: i, x: e.x, y: e.y, vx: e.vx, vy: e.vy, alive: e.alive, hp: e.hp, subKind: e.subKind as string, shellMoving: e.shellMoving });
    }
    this.send({ type: 'entities', ents: list });
  }
  sendLevelChange(idx: number): void {
    this.send({ type: 'level', idx });
  }

  disconnect(): void {
    this.ws?.close();
    this.ws = null;
    this.connected = false;
    this.roomCode = '';
    this.isHost = false;
    this.peerName = '';
  }

  private send(data: unknown): void {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(data));
  }
}
