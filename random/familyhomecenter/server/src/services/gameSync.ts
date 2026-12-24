import type { Server as HttpServer } from 'node:http';
import { WebSocketServer, type WebSocket } from 'ws';

interface Room {
  code: string;
  host: WebSocket;
  hostName: string;
  guest: WebSocket | null;
  guestName: string;
}

const rooms = new Map<string, Room>();

function makeCode(): string {
  const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let code = '';
  for (let i = 0; i < 4; i++) code += chars[Math.floor(Math.random() * chars.length)];
  return rooms.has(code) ? makeCode() : code;
}

function relay(from: WebSocket, to: WebSocket | null, data: string): void {
  if (to && to.readyState === 1) to.send(data);
}

export function attachGameSyncWebSocket(server: HttpServer): void {
  const wss = new WebSocketServer({ server, path: '/ws/raccoon-bandits' });

  wss.on('connection', (ws: WebSocket) => {
    let myRoom: Room | null = null;
    let amHost = false;

    ws.on('message', (raw) => {
      let msg: any;
      try { msg = JSON.parse((raw as Buffer).toString('utf8')); } catch { return; }

      switch (msg.type) {
        case 'create': {
          const code = makeCode();
          const room: Room = { code, host: ws, hostName: msg.name ?? '', guest: null, guestName: '' };
          rooms.set(code, room);
          myRoom = room;
          amHost = true;
          ws.send(JSON.stringify({ type: 'created', code }));
          break;
        }
        case 'join': {
          const room = rooms.get(String(msg.code ?? '').toUpperCase());
          if (!room) { ws.send(JSON.stringify({ type: 'error', message: 'Room not found' })); return; }
          if (room.guest) { ws.send(JSON.stringify({ type: 'error', message: 'Room is full' })); return; }
          room.guest = ws;
          room.guestName = msg.name ?? '';
          myRoom = room;
          amHost = false;
          ws.send(JSON.stringify({ type: 'joined', opponent: room.hostName }));
          room.host.send(JSON.stringify({ type: 'joined', opponent: room.guestName }));
          break;
        }
        case 'state':
        case 'entities':
        case 'level': {
          if (!myRoom) return;
          const target = amHost ? myRoom.guest : myRoom.host;
          relay(ws, target, (raw as Buffer).toString('utf8'));
          break;
        }
      }
    });

    ws.on('close', () => {
      if (!myRoom) return;
      const other = amHost ? myRoom.guest : myRoom.host;
      if (other && other.readyState === 1) other.send(JSON.stringify({ type: 'left' }));
      rooms.delete(myRoom.code);
      myRoom = null;
    });
  });
}
