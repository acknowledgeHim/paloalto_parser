import React, { useEffect, useState, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import { MemberAvatar } from '../components/MemberAvatar.js';
import { useFamilyMembers } from '../state/FamilyMemberContext.js';
import { useLimit, LimitNote, useActivityClock } from '../utils/limits.js';
import { startPlay } from './plays.js';
import { RaccoonBanditsRun, type RunResult, type Controls, type KeyBindings, DEFAULT_KEYS } from './RaccoonBanditsRun.js';
import { GameSync } from './raccoonNet.js';
import { WORLDS, ALL_LEVELS, type MultiplayerMode, PLAYER_NAMES, CHARACTERS, type Difficulty, setDifficulty } from './raccoonLogic.js';
import { drawRaccoonSprite } from './raccoonSprites.js';

const BINDINGS_KEY = 'raccoon-bandits-keybindings';
function loadBindings(): KeyBindings {
  try { const s = localStorage.getItem(BINDINGS_KEY); if (s) return { ...DEFAULT_KEYS, ...JSON.parse(s) }; } catch {}
  return { ...DEFAULT_KEYS };
}
function saveBindings(kb: KeyBindings) { localStorage.setItem(BINDINGS_KEY, JSON.stringify(kb)); }
function keyLabel(k: string): string {
  if (k === ' ') return 'Space';
  if (k === 'ArrowUp') return 'Up';
  if (k === 'ArrowDown') return 'Down';
  if (k === 'ArrowLeft') return 'Left';
  if (k === 'ArrowRight') return 'Right';
  if (k === 'Shift') return 'Shift';
  if (k.length === 1) return k.toUpperCase();
  return k;
}

function CharPreview({ color }: { color: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current;
    if (!c) return;
    const ctx = c.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, 48, 56);
    drawRaccoonSprite(ctx, 4, 2, 40, 52, color, 'stand', false);
  }, [color]);
  return <canvas ref={ref} width={48} height={56} style={{ width: 48, height: 56, imageRendering: 'auto' }} />;
}

const GAME = 'raccoon-bandits';

export function RaccoonBanditsPage() {
  const { members, activeProfile } = useFamilyMembers();
  const me = activeProfile ?? members?.[0];
  const limit = useLimit(me?.id, `game:${GAME}`);
  const [playing, setPlaying] = useState(false);
  useActivityClock(me?.id, `game:${GAME}`, playing, limit.setStatus);

  const [mode, setMode] = useState<MultiplayerMode>('single');
  const [levelIdx, setLevelIdx] = useState(0);
  const [save, setSave] = useState<any>(null);
  const [leaderboard, setLeaderboard] = useState<any[]>([]);
  const [showHelp, setShowHelp] = useState(false);
  const [keyBindings, setKeyBindings] = useState<KeyBindings>(loadBindings);
  const [remapping, setRemapping] = useState<keyof KeyBindings | null>(null);
  const [charIdx, setCharIdx] = useState(() => {
    try { return parseInt(localStorage.getItem('raccoon-bandits-character') ?? '0') || 0; } catch { return 0; }
  });
  const [difficulty, setDiff] = useState<Difficulty>(() => {
    try { return (localStorage.getItem('raccoon-bandits-difficulty') as Difficulty) || 'medium'; } catch { return 'medium'; }
  });

  // network co-op state
  const [netSync, setNetSync] = useState<GameSync | null>(null);
  const [roomCode, setRoomCode] = useState('');
  const [joinCode, setJoinCode] = useState('');
  const [netStatus, setNetStatus] = useState<'idle' | 'connecting' | 'waiting' | 'joined' | 'error'>('idle');
  const [netError, setNetError] = useState('');
  const [peerName, setPeerName] = useState('');

  // load save data
  useEffect(() => {
    if (!me?.id) return;
    api.get(`/games/${GAME}/play/${me.id}`).then((r: any) => {
      setSave(r.data?.save ?? null);
      setLeaderboard(r.data?.leaderboard ?? []);
    }).catch(() => {});
  }, [me?.id]);

  const highestLevel = save?.highestLevel ?? 0;
  const [selectedWorld, setSelectedWorld] = useState(() => Math.min(Math.floor(highestLevel / 8), WORLDS.length - 1));

  const handleFinish = useCallback(async (result: RunResult) => {
    setPlaying(false);
    if (!me?.id) return;
    try {
      await api.post(`/games/${GAME}/play/${me.id}/result`, { score: result.score, acting_member_id: me.id });
      const best = save?.bestScores ?? {};
      best[result.levelIdx] = Math.max(best[result.levelIdx] ?? 0, result.score);
      const newHighest = Math.max(save?.highestLevel ?? 0, result.levelIdx + 1);
      const newSave = {
        bestScores: best,
        totalCoins: (save?.totalCoins ?? 0) + result.coins,
        highestLevel: newHighest,
      };
      await api.put(`/games/${GAME}/play/${me.id}/save`, newSave);
      setSave(newSave);
      // auto-advance to next world if the player just unlocked it
      const newWorld = Math.floor(newHighest / 8);
      if (newWorld > selectedWorld && newWorld < WORLDS.length) setSelectedWorld(newWorld);
    } catch {}
  }, [me?.id, save]);

  const startGame = useCallback(async () => {
    if (!me?.id) return;
    setDifficulty(difficulty);
    await startPlay(GAME, me.id);
    setPlaying(true);
  }, [me?.id, difficulty]);

  // network co-op
  const createRoom = useCallback(async () => {
    setNetStatus('connecting');
    setNetError('');
    const gs = new GameSync();
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${window.location.host}/ws/raccoon-bandits`;
    try {
      await gs.connect(wsUrl);
      gs.createRoom(me?.name ?? PLAYER_NAMES[0]);
      // wait for code
      await new Promise<void>((resolve) => {
        const check = setInterval(() => {
          if (gs.roomCode) { clearInterval(check); resolve(); }
        }, 100);
        setTimeout(() => { clearInterval(check); resolve(); }, 3000);
      });
      setRoomCode(gs.roomCode);
      setNetSync(gs);
      setNetStatus('waiting');
      gs.on({
        onJoined: (name) => { setPeerName(name); setNetStatus('joined'); },
        onLeft: () => { setNetStatus('idle'); setNetError('Peer disconnected'); },
        onError: (msg) => { setNetError(msg); setNetStatus('error'); },
      });
    } catch {
      setNetStatus('error');
      setNetError('Could not connect');
    }
  }, [me?.name]);

  const joinRoom = useCallback(async () => {
    if (!joinCode.trim()) return;
    setNetStatus('connecting');
    setNetError('');
    const gs = new GameSync();
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${proto}//${window.location.host}/ws/raccoon-bandits`;
    try {
      await gs.connect(wsUrl);
      gs.joinRoom(joinCode.trim().toUpperCase(), me?.name ?? PLAYER_NAMES[1]);
      gs.on({
        onJoined: (name) => { setPeerName(name); setNetStatus('joined'); setNetSync(gs); },
        onLeft: () => { setNetStatus('idle'); setNetError('Peer disconnected'); },
        onError: (msg) => { setNetError(msg); setNetStatus('error'); },
      });
      // wait a bit
      await new Promise(r => setTimeout(r, 500));
      if (gs.connected && netStatus !== 'error') setMode('netcoop');
    } catch {
      setNetStatus('error');
      setNetError('Could not connect');
    }
  }, [joinCode, me?.name, netStatus]);

  const disconnectNet = useCallback(() => {
    netSync?.disconnect();
    setNetSync(null);
    setRoomCode('');
    setNetStatus('idle');
    setPeerName('');
    if (mode === 'netcoop') setMode('single');
  }, [netSync, mode]);

  if (!me) return <p>Loading…</p>;

  if (playing) {
    return (
      <RaccoonBanditsRun
        mode={mode}
        levelIdx={levelIdx}
        onFinish={handleFinish}
        netSync={mode === 'netcoop' ? netSync : null}
        remoteName={peerName}
        keyBindings={keyBindings}
        characterIdx={charIdx}
      />
    );
  }

  return (
    <div style={{ padding: 16, maxWidth: 640, margin: '0 auto' }}>
      <Link to="/games" style={{ color: '#4af', textDecoration: 'none' }}>← Games</Link>
      <h1 style={{ margin: '8px 0' }}>🦝 Raccoon Bandits</h1>

      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 12 }}>
        <MemberAvatar member={me} size={32} />
        <span>{me.name}</span>
      </div>

      <LimitNote status={limit.status} />

      {/* Mode selector */}
      <div style={{ display: 'flex', gap: 8, margin: '12px 0', flexWrap: 'wrap' }}>
        {(['single', 'turns', 'coop', 'netcoop'] as MultiplayerMode[]).map(m => (
          <button key={m} onClick={() => setMode(m)}
            style={{ padding: '6px 12px', borderRadius: 6, border: mode === m ? '2px solid #4af' : '2px solid #444',
              background: mode === m ? '#234' : '#111', color: '#fff', cursor: 'pointer', fontSize: 13 }}>
            {m === 'single' ? '1 Player' : m === 'turns' ? 'Take Turns' : m === 'coop' ? 'Local Co-op' : 'Online Co-op'}
          </button>
        ))}
      </div>

      {/* Difficulty selector */}
      <div style={{ display: 'flex', gap: 8, margin: '0 0 12px', alignItems: 'center' }}>
        <span style={{ color: '#aaa', fontSize: 13 }}>Difficulty:</span>
        {(['easy', 'medium', 'hard'] as Difficulty[]).map(d => (
          <button key={d} onClick={() => { setDiff(d); localStorage.setItem('raccoon-bandits-difficulty', d); }}
            style={{ padding: '5px 14px', borderRadius: 6, fontSize: 13, cursor: 'pointer',
              border: difficulty === d ? '2px solid ' + (d === 'easy' ? '#4c4' : d === 'hard' ? '#f44' : '#fa4') : '2px solid #444',
              background: difficulty === d ? (d === 'easy' ? '#143' : d === 'hard' ? '#411' : '#331') : '#111',
              color: difficulty === d ? (d === 'easy' ? '#4c4' : d === 'hard' ? '#f44' : '#fa4') : '#888',
            }}>
            {d === 'easy' ? 'Easy' : d === 'medium' ? 'Medium' : 'Hard'}
          </button>
        ))}
      </div>

      {/* Network co-op panel */}
      {mode === 'netcoop' && (
        <div style={{ background: '#1a1a2e', padding: 12, borderRadius: 8, marginBottom: 12, border: '1px solid #333' }}>
          <h3 style={{ margin: '0 0 8px' }}>Online Co-op</h3>
          {netStatus === 'idle' && (
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <button onClick={createRoom} style={netBtnStyle}>Create Room</button>
              <span style={{ color: '#888' }}>or</span>
              <input value={joinCode} onChange={e => setJoinCode(e.target.value.toUpperCase())}
                placeholder="Room code" maxLength={4}
                style={{ padding: '6px 10px', background: '#222', color: '#fff', border: '1px solid #555', borderRadius: 4, width: 80, fontSize: 16, textTransform: 'uppercase' }} />
              <button onClick={joinRoom} style={netBtnStyle}>Join</button>
            </div>
          )}
          {netStatus === 'connecting' && <p style={{ color: '#aaa' }}>Connecting…</p>}
          {netStatus === 'waiting' && (
            <div>
              <p>Room code: <strong style={{ fontSize: 20, letterSpacing: 4, color: '#4af' }}>{roomCode}</strong></p>
              <p style={{ color: '#aaa' }}>Share this code — waiting for player 2…</p>
              <button onClick={disconnectNet} style={netBtnStyle}>Cancel</button>
            </div>
          )}
          {netStatus === 'joined' && (
            <div>
              <p style={{ color: '#4f4' }}>Connected with <strong>{peerName}</strong></p>
              <button onClick={disconnectNet} style={netBtnStyle}>Disconnect</button>
            </div>
          )}
          {netError && <p style={{ color: '#f44' }}>{netError}</p>}
        </div>
      )}

      {/* Character picker */}
      <div style={{ marginBottom: 16 }}>
        <h3 style={{ margin: '8px 0 8px' }}>Choose Your Raccoon</h3>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8 }}>
          {CHARACTERS.map((ch, ci) => (
            <button key={ch.id} onClick={() => { setCharIdx(ci); localStorage.setItem('raccoon-bandits-character', String(ci)); }}
              style={{
                background: ci === charIdx ? '#1a2a3a' : '#111',
                border: ci === charIdx ? `2px solid ${ch.color}` : '2px solid #333',
                borderRadius: 10, padding: '8px 4px 6px', cursor: 'pointer',
                display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4,
              }}>
              <CharPreview color={ch.color} />
              <span style={{ color: ch.color, fontWeight: 'bold', fontSize: 12 }}>{ch.name}</span>
              <span style={{ color: '#888', fontSize: 10, lineHeight: 1.2 }}>{ch.desc}</span>
            </button>
          ))}
        </div>
      </div>

      {/* World map — one world at a time */}
      <div style={{ marginBottom: 12 }}>
        {/* World navigation */}
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, margin: '8px 0' }}>
          <button
            onClick={() => setSelectedWorld(w => Math.max(0, w - 1))}
            disabled={selectedWorld === 0}
            style={{ padding: '6px 12px', background: selectedWorld > 0 ? '#333' : '#1a1a1a', color: selectedWorld > 0 ? '#fff' : '#555',
              border: '1px solid #555', borderRadius: 6, cursor: selectedWorld > 0 ? 'pointer' : 'default', fontSize: 16 }}>
            ◀
          </button>
          <div style={{ flex: 1, textAlign: 'center' }}>
            <div style={{ fontSize: 18, fontWeight: 'bold', color: '#fff' }}>
              World {selectedWorld + 1}: {WORLDS[selectedWorld].name}
            </div>
            <div style={{ fontSize: 12, color: '#888' }}>
              {selectedWorld + 1} of {WORLDS.length}
              {selectedWorld * 8 > highestLevel && ' 🔒 Complete the previous world to unlock'}
            </div>
          </div>
          <button
            onClick={() => setSelectedWorld(w => Math.min(WORLDS.length - 1, w + 1))}
            disabled={selectedWorld >= WORLDS.length - 1 || (selectedWorld + 1) * 8 > highestLevel}
            style={{ padding: '6px 12px',
              background: selectedWorld < WORLDS.length - 1 && (selectedWorld + 1) * 8 <= highestLevel ? '#333' : '#1a1a1a',
              color: selectedWorld < WORLDS.length - 1 && (selectedWorld + 1) * 8 <= highestLevel ? '#fff' : '#555',
              border: '1px solid #555', borderRadius: 6,
              cursor: selectedWorld < WORLDS.length - 1 && (selectedWorld + 1) * 8 <= highestLevel ? 'pointer' : 'default', fontSize: 16 }}>
            ▶
          </button>
        </div>

        {/* Level map for selected world */}
        <div style={{ background: '#111', borderRadius: 10, padding: 12, border: '1px solid #333' }}>
          {/* Path-style level map */}
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, justifyContent: 'center' }}>
            {WORLDS[selectedWorld].levels.map((lv, li) => {
              const idx = selectedWorld * 8 + li;
              const unlocked = idx <= highestLevel;
              const beaten = idx < highestLevel;
              const isBoss = li === 7;
              const selected = idx === levelIdx;
              const worldLocked = selectedWorld * 8 > highestLevel;
              const canClick = unlocked && !worldLocked;
              return (
                <div key={li} style={{ display: 'flex', alignItems: 'center', gap: 4 }}>
                  {li > 0 && <span style={{ color: beaten ? '#4a4' : '#333', fontSize: 10 }}>{'—'}</span>}
                  <button
                    onClick={() => { if (canClick) setLevelIdx(idx); }}
                    disabled={!canClick}
                    style={{
                      width: 60, height: 60, borderRadius: isBoss ? 12 : '50%',
                      display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
                      gap: 2, cursor: canClick ? 'pointer' : 'default',
                      background: selected ? '#2a4a6a' : beaten ? '#1a3a1a' : unlocked && !worldLocked ? '#1a1a2a' : '#0a0a0a',
                      border: selected ? '3px solid #4af' : isBoss ? '2px solid #f44' : beaten ? '2px solid #4a4' : unlocked && !worldLocked ? '2px solid #446' : '2px solid #222',
                      opacity: worldLocked ? 0.4 : 1,
                      transition: 'all 0.15s',
                    }}>
                    <span style={{ fontSize: 14, fontWeight: 'bold', color: beaten ? '#4c4' : unlocked ? '#fff' : '#444' }}>
                      {beaten ? '★' : !unlocked || worldLocked ? '🔒' : isBoss ? '💀' : `${li + 1}`}
                    </span>
                    <span style={{ fontSize: 8, color: beaten ? '#6a6' : unlocked ? '#aaa' : '#444', lineHeight: 1, textAlign: 'center' }}>
                      {isBoss ? 'BOSS' : `${selectedWorld + 1}-${li + 1}`}
                    </span>
                  </button>
                </div>
              );
            })}
          </div>
          {/* Selected level info */}
          {(() => {
            const wi = selectedWorld;
            const li = levelIdx - wi * 8;
            if (li >= 0 && li < 8) {
              const lv = WORLDS[wi].levels[li];
              return (
                <div style={{ textAlign: 'center', marginTop: 10, color: '#ccc', fontSize: 13 }}>
                  <strong>{lv.name}</strong>
                  {lv.style !== 'overground' && <span style={{ color: '#888', marginLeft: 8 }}>({lv.style})</span>}
                </div>
              );
            }
            return null;
          })()}
        </div>
      </div>

      {/* Play button */}
      <button onClick={startGame}
        disabled={!!limit.status?.over}
        style={{ padding: '12px 32px', fontSize: 18, fontWeight: 'bold', background: '#4a4', color: '#fff',
          border: 'none', borderRadius: 8, cursor: limit.status?.over ? 'default' : 'pointer',
          opacity: limit.status?.over ? 0.5 : 1 }}>
        ▶ Play {ALL_LEVELS[levelIdx]?.name ?? ''}
      </button>

      {/* Controls & key bindings */}
      <div style={{ marginTop: 16 }}>
        <button onClick={() => setShowHelp(!showHelp)}
          style={{ background: 'none', border: 'none', color: '#4af', cursor: 'pointer', fontSize: 15, fontWeight: 'bold' }}>
          {showHelp ? '▾ Controls & Key Bindings' : '▸ Controls & Key Bindings'}
        </button>
        {showHelp && (
          <div style={{ background: '#1a1a2e', padding: 16, borderRadius: 8, marginTop: 6 }}>
            {/* Key binding remapper */}
            <h3 style={{ margin: '0 0 10px', fontSize: 16 }}>Key Bindings</h3>
            <p style={{ fontSize: 13, color: '#aaa', margin: '0 0 10px' }}>Click a key to change it, then press the new key.</p>
            <div style={{ display: 'grid', gridTemplateColumns: '80px 1fr', gap: '6px 12px', alignItems: 'center', marginBottom: 16 }}>
              {(['up', 'down', 'left', 'right', 'jump', 'run'] as Array<keyof KeyBindings>).map(action => (
                <React.Fragment key={action}>
                  <span style={{ fontSize: 15, color: '#ccc', textTransform: 'capitalize', fontWeight: 'bold' }}>
                    {action === 'jump' ? 'A (Jump)' : action === 'run' ? 'B (Run)' : action.charAt(0).toUpperCase() + action.slice(1)}
                  </span>
                  <button
                    onClick={() => setRemapping(action)}
                    onKeyDown={(e) => {
                      if (remapping === action) {
                        e.preventDefault();
                        e.stopPropagation();
                        const newKb = { ...keyBindings, [action]: e.key };
                        setKeyBindings(newKb);
                        saveBindings(newKb);
                        setRemapping(null);
                      }
                    }}
                    style={{
                      padding: '8px 16px', fontSize: 16, fontWeight: 'bold', minWidth: 80, textAlign: 'center',
                      background: remapping === action ? '#446' : '#222',
                      color: remapping === action ? '#ff0' : '#fff',
                      border: remapping === action ? '2px solid #ff0' : '2px solid #555',
                      borderRadius: 6, cursor: 'pointer',
                      animation: remapping === action ? 'pulse 1s infinite' : 'none',
                    }}>
                    {remapping === action ? 'Press a key...' : keyLabel(keyBindings[action])}
                  </button>
                </React.Fragment>
              ))}
            </div>
            <button onClick={() => { setKeyBindings({ ...DEFAULT_KEYS }); saveBindings(DEFAULT_KEYS); }}
              style={{ padding: '6px 14px', background: '#333', color: '#aaa', border: '1px solid #555', borderRadius: 6, cursor: 'pointer', fontSize: 13, marginBottom: 16 }}>
              Reset to defaults
            </button>

            {/* Player 2 info */}
            <h3 style={{ margin: '16px 0 8px', fontSize: 16 }}>Player 2 (Local Co-op)</h3>
            <div style={{ display: 'grid', gridTemplateColumns: '80px 1fr', gap: '4px 12px', fontSize: 15, color: '#ccc' }}>
              <span style={{ fontWeight: 'bold' }}>Left</span><span>J</span>
              <span style={{ fontWeight: 'bold' }}>Right</span><span>L</span>
              <span style={{ fontWeight: 'bold' }}>Up</span><span>I</span>
              <span style={{ fontWeight: 'bold' }}>Down</span><span>K</span>
              <span style={{ fontWeight: 'bold' }}>Jump</span><span>I</span>
              <span style={{ fontWeight: 'bold' }}>Run</span><span>O</span>
            </div>

            {/* Touch */}
            <h3 style={{ margin: '16px 0 8px', fontSize: 16 }}>Touch / Tablet</h3>
            <p style={{ fontSize: 15, color: '#ccc', margin: 0 }}>D-pad on the left, A (jump) and B (run) buttons on the right.</p>

            {/* Tips */}
            <h3 style={{ margin: '16px 0 8px', fontSize: 16 }}>Tips</h3>
            <ul style={{ fontSize: 15, color: '#ccc', margin: 0, paddingLeft: 20, lineHeight: 1.8 }}>
              <li>Run fast + jump = jump further and higher!</li>
              <li>Stomp enemies by landing on them from above</li>
              <li>Hit ? boxes for coins, ! boxes for power-ups</li>
              <li>Power-ups: Trash Bag (grow big), Goggles (laser eyes), Mask (invincible), Leaf (float down slowly)</li>
              <li>Stomp a turtle to turn it into a shell, then kick it into other enemies</li>
              <li>Boss fight at the end of each world (level 8) — stomp the boss 5+ times!</li>
              <li>Ice worlds are slippery, ocean worlds let you swim</li>
              <li>Cloud platforms break if you stand on them too long</li>
            </ul>
          </div>
        )}
      </div>

      {/* Leaderboard */}
      {leaderboard.length > 0 && (
        <div style={{ marginTop: 16 }}>
          <h3>Leaderboard</h3>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #444' }}>
                <th style={{ textAlign: 'left', padding: 4 }}>Player</th>
                <th style={{ textAlign: 'right', padding: 4 }}>Score</th>
              </tr>
            </thead>
            <tbody>
              {leaderboard.map((entry: any, i: number) => (
                <tr key={i} style={{ borderBottom: '1px solid #333' }}>
                  <td style={{ padding: 4 }}>{entry.name ?? 'Player'}</td>
                  <td style={{ textAlign: 'right', padding: 4 }}>{entry.score ?? 0}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const netBtnStyle: React.CSSProperties = {
  padding: '6px 14px', background: '#335', color: '#fff', border: '1px solid #557',
  borderRadius: 6, cursor: 'pointer', fontSize: 13,
};
