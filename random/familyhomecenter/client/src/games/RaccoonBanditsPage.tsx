import { useEffect, useState, useCallback, useRef } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import { MemberAvatar } from '../components/MemberAvatar.js';
import { useFamilyMembers } from '../state/FamilyMemberContext.js';
import { useLimit, LimitNote, useActivityClock } from '../utils/limits.js';
import { startPlay } from './plays.js';
import { RaccoonBanditsRun, type RunResult, type Controls } from './RaccoonBanditsRun.js';
import { GameSync } from './raccoonNet.js';
import { WORLDS, ALL_LEVELS, type MultiplayerMode, PLAYER_NAMES } from './raccoonLogic.js';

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

  const handleFinish = useCallback(async (result: RunResult) => {
    setPlaying(false);
    if (!me?.id) return;
    try {
      await api.post(`/games/${GAME}/play/${me.id}/result`, { score: result.score, acting_member_id: me.id });
      const best = save?.bestScores ?? {};
      best[result.levelIdx] = Math.max(best[result.levelIdx] ?? 0, result.score);
      const newSave = {
        bestScores: best,
        totalCoins: (save?.totalCoins ?? 0) + result.coins,
        highestLevel: Math.max(save?.highestLevel ?? 0, result.levelIdx + 1),
      };
      await api.put(`/games/${GAME}/play/${me.id}/save`, newSave);
      setSave(newSave);
    } catch {}
  }, [me?.id, save]);

  const startGame = useCallback(async () => {
    if (!me?.id) return;
    await startPlay(GAME, me.id);
    setPlaying(true);
  }, [me?.id]);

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

      {/* World / level selector */}
      <div style={{ marginBottom: 12 }}>
        <h3 style={{ margin: '8px 0 4px' }}>Worlds</h3>
        {WORLDS.map((world, wi) => (
          <div key={wi} style={{ marginBottom: 8 }}>
            <div style={{ fontWeight: 'bold', color: '#ccc', marginBottom: 4 }}>
              {wi + 1}. {world.name}
            </div>
            <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
              {world.levels.map((lv, li) => {
                const idx = wi * 8 + li;
                const unlocked = idx <= highestLevel;
                const isBoss = li === 7;
                return (
                  <button key={li} onClick={() => { if (unlocked) setLevelIdx(idx); }}
                    disabled={!unlocked}
                    style={{
                      padding: '4px 8px', borderRadius: 4, fontSize: 11,
                      background: idx === levelIdx ? '#4af' : unlocked ? '#333' : '#1a1a1a',
                      color: unlocked ? '#fff' : '#555',
                      border: isBoss ? '2px solid #f44' : '1px solid #555',
                      cursor: unlocked ? 'pointer' : 'default',
                      opacity: unlocked ? 1 : 0.5,
                    }}>
                    {wi + 1}-{li + 1}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Play button */}
      <button onClick={startGame}
        disabled={!!limit.status?.over}
        style={{ padding: '12px 32px', fontSize: 18, fontWeight: 'bold', background: '#4a4', color: '#fff',
          border: 'none', borderRadius: 8, cursor: limit.status?.over ? 'default' : 'pointer',
          opacity: limit.status?.over ? 0.5 : 1 }}>
        ▶ Play {ALL_LEVELS[levelIdx]?.name ?? ''}
      </button>

      {/* Controls help */}
      <div style={{ marginTop: 16 }}>
        <button onClick={() => setShowHelp(!showHelp)}
          style={{ background: 'none', border: 'none', color: '#4af', cursor: 'pointer', fontSize: 13 }}>
          {showHelp ? '▾ Hide controls' : '▸ Show controls'}
        </button>
        {showHelp && (
          <div style={{ background: '#1a1a2e', padding: 12, borderRadius: 8, marginTop: 4, fontSize: 12, lineHeight: 1.6 }}>
            <strong>Player 1:</strong> Arrow keys / WASD to move • Z or Space = Jump • X or Shift = Run/Shoot<br/>
            <strong>Player 2 (local):</strong> IJKL to move • I = Jump • O = Run<br/>
            <strong>Touch:</strong> D-pad + A (jump) + B (run)<br/><br/>
            <strong>Tips:</strong><br/>
            • Run fast + jump = jump further & higher!<br/>
            • Stomp enemies by landing on them<br/>
            • Hit ? boxes for coins, ! boxes for power-ups<br/>
            • Power-ups: Trash Bag (grow), Goggles (laser eyes), Mask (invincible), Leaf (float)<br/>
            • Kick turtle shells into other enemies<br/>
            • Boss fights at the end of each world (level 8)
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
