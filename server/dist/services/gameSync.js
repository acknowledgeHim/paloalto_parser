import { WebSocketServer } from 'ws';
const rooms = new Map();
function makeCode() {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789';
    let code = '';
    for (let i = 0; i < 4; i++)
        code += chars[Math.floor(Math.random() * chars.length)];
    return rooms.has(code) ? makeCode() : code;
}
function relay(from, to, data) {
    if (to && to.readyState === 1)
        to.send(data);
}
export function attachGameSyncWebSocket(server) {
    const wss = new WebSocketServer({ server, path: '/ws/raccoon-bandits' });
    wss.on('connection', (ws) => {
        let myRoom = null;
        let amHost = false;
        ws.on('message', (raw) => {
            let msg;
            try {
                msg = JSON.parse(raw.toString('utf8'));
            }
            catch {
                return;
            }
            switch (msg.type) {
                case 'create': {
                    const code = makeCode();
                    const room = { code, host: ws, hostName: msg.name ?? '', guest: null, guestName: '' };
                    rooms.set(code, room);
                    myRoom = room;
                    amHost = true;
                    ws.send(JSON.stringify({ type: 'created', code }));
                    break;
                }
                case 'join': {
                    const room = rooms.get(String(msg.code ?? '').toUpperCase());
                    if (!room) {
                        ws.send(JSON.stringify({ type: 'error', message: 'Room not found' }));
                        return;
                    }
                    if (room.guest) {
                        ws.send(JSON.stringify({ type: 'error', message: 'Room is full' }));
                        return;
                    }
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
                    if (!myRoom)
                        return;
                    const target = amHost ? myRoom.guest : myRoom.host;
                    relay(ws, target, raw.toString('utf8'));
                    break;
                }
            }
        });
        ws.on('close', () => {
            if (!myRoom)
                return;
            const other = amHost ? myRoom.guest : myRoom.host;
            if (other && other.readyState === 1)
                other.send(JSON.stringify({ type: 'left' }));
            rooms.delete(myRoom.code);
            myRoom = null;
        });
    });
}
