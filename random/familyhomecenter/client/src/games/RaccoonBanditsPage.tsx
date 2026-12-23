import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client.js';
import { MemberAvatar } from '../components/MemberAvatar.js';
import { useFamilyMembers } from '../state/FamilyMemberContext.js';
import { startPlay } from './plays.js';
import { RaccoonBanditsRun, type RunProps } from './RaccoonBanditsRun.js';
import { ALL_LEVELS, WORLDS, type MultiplayerMode, PLAYER_NAMES } from './raccoonLogic.js';
import { LimitNote, useActivityClock, useLimit } from '../utils/limits.js';

const GAME = 'raccoon-bandits';

interface PlayInfo {
  owned: boolean;
  plays_left: number | null;
  save: Partial<SaveState> | null;
  best: number | null;
  top: Array<{ member_id: string; score: number }>;
}

interface SaveState {
  bestScores: Record<string, number>;
  totalCoins: number;
  highestLevel: number;
}

export function RaccoonBanditsPage() {
  const { members, activeProfile } = useFamilyMembers();
  const me = activeProfile;
  const [info, setInfo] = useState<PlayInfo | null>(null);
  const [playing, setPlaying] = useState(false);
  const [mode, setMode] = useState<MultiplayerMode>('single');
  const [startLevel, setStartLevel] = useState(0);
  const [save, setSave] = useState<SaveState>({ bestScores: {}, totalCoins: 0, highestLevel: 0 });
  const [showControls, setShowControls] = useState(false);
  const limit = useLimit(me?.id, `game:${GAME}`);
  useActivityClock(me?.id, `game:${GAME}`, playing, limit.setStatus);

  const load = () => {
    if (!me) return;
    api.get<PlayInfo>(`/games/${GAME}/play/${me.id}`).then((r) => {
      setInfo(r);
      if (r.save) setSave({ bestScores: {}, totalCoins: 0, highestLevel: 0, ...r.save });
    }).catch(() => {});
  };

  useEffect(load, [me?.id]);

  const handlePlay = async () => {
    if (!me || !info) return;
    if (!info.owned && info.plays_left === 0) return;
    const left = await startPlay(GAME, me.id);
    if (left === null && !info.owned) return;
    setPlaying(true);
  };

  const handleFinish = async (results: Array<{ name: string; score: number; coins: number; livesLeft: number }>) => {
    setPlaying(false);
    if (!me) return;
    const p1 = results[0];
    if (p1) {
      try {
        await api.post(`/games/${GAME}/play/${me.id}/result`, { score: p1.score, acting_member_id: me.id });
      } catch { /* ok */ }
      const newSave = { ...save };
      newSave.totalCoins += p1.coins;
      const highest = Math.max(save.highestLevel, startLevel + 1);
      newSave.highestLevel = Math.min(highest, ALL_LEVELS.length - 1);
      setSave(newSave);
      try {
        await api.put(`/games/${GAME}/play/${me.id}/save`, { save: newSave, acting_member_id: me.id });
      } catch { /* ok */ }
    }
    load();
  };

  const handleQuit = () => setPlaying(false);

  if (!me) return <p>Loading…</p>;

  if (playing) {
    const names = mode === 'single' ? [me.name]
      : [me.name, PLAYER_NAMES[1]];
    return (
      <div style={{ padding: 8 }}>
        <RaccoonBanditsRun
          levelIndex={startLevel}
          mode={mode}
          playerNames={names}
          onFinish={handleFinish}
          onQuit={handleQuit}
        />
        <p style={{ textAlign: 'center', marginTop: 8, opacity: 0.6, fontSize: 13 }}>
          Press <b>Esc</b> to quit
        </p>
      </div>
    );
  }

  return (
    <div style={{ padding: '12px 16px', maxWidth: 600, margin: '0 auto' }}>
      <Link to="/games" style={{ fontSize: 13, opacity: 0.7 }}>← Games</Link>
      <h2 style={{ margin: '8px 0' }}>🦝 Raccoon Bandits</h2>
      <p style={{ fontSize: 14, lineHeight: 1.5, margin: '0 0 12px' }}>
        Run, jump, and stomp your way through the city as a raccoon bandit!
        Smash question boxes for coins, grab <b>trash bags</b> to grow big,
        put on <b>laser goggles</b> to zap enemies with your eyes, snag the
        <b> bandit mask</b> for invincibility, or earn a <b>raccoon tail</b> to
        float through the air. Watch out for rats, cats, crows, and possums —
        and face the boss at the end of each world!
      </p>

      {info && (
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 12 }}>
          <MemberAvatar member={me} size={36} />
          <div>
            <div style={{ fontWeight: 600 }}>{me.name}</div>
            {info.best !== null && <div style={{ fontSize: 13, opacity: 0.7 }}>Best: {info.best.toLocaleString()}</div>}
          </div>
        </div>
      )}

      {/* Mode selector */}
      <div style={{ marginBottom: 12 }}>
        <label style={{ fontWeight: 600, fontSize: 14 }}>Mode:</label>
        <div style={{ display: 'flex', gap: 8, marginTop: 4 }}>
          {([
            ['single', '1 Player'],
            ['turns', '2P Take Turns'],
            ['coop', '2P Co-op'],
          ] as const).map(([m, label]) => (
            <button key={m}
              onClick={() => setMode(m)}
              style={{
                padding: '6px 14px', borderRadius: 6, border: '2px solid',
                borderColor: mode === m ? '#6688cc' : '#888',
                background: mode === m ? '#6688cc22' : 'transparent',
                fontWeight: mode === m ? 700 : 400, cursor: 'pointer', fontSize: 13,
              }}>
              {label}
            </button>
          ))}
        </div>
        {mode === 'turns' && (
          <p style={{ fontSize: 12, opacity: 0.7, margin: '4px 0 0' }}>
            Take turns on the same keyboard — when one player dies or finishes, the other goes.
          </p>
        )}
        {mode === 'coop' && (
          <p style={{ fontSize: 12, opacity: 0.7, margin: '4px 0 0' }}>
            Play at the same time! P1: Arrow keys + Z (jump) + X (run/shoot).
            P2: I/J/K/L + I (jump) + O (run/shoot). Take different paths or team up against the boss!
          </p>
        )}
      </div>

      {/* World / level selector */}
      <div style={{ marginBottom: 12 }}>
        <label style={{ fontWeight: 600, fontSize: 14 }}>Start level:</label>
        {WORLDS.map((world, wi) => (
          <div key={wi} style={{ marginTop: 6 }}>
            <div style={{ fontSize: 13, fontWeight: 600, opacity: 0.8 }}>{world.name}</div>
            <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 2 }}>
              {world.levels.map((lev) => {
                const idx = ALL_LEVELS.indexOf(lev);
                const unlocked = idx <= save.highestLevel || idx === 0;
                return (
                  <button key={idx}
                    disabled={!unlocked}
                    onClick={() => setStartLevel(idx)}
                    style={{
                      padding: '4px 10px', borderRadius: 4, border: '2px solid',
                      borderColor: startLevel === idx ? '#ffcc00' : unlocked ? '#888' : '#444',
                      background: startLevel === idx ? '#ffcc0022' : 'transparent',
                      opacity: unlocked ? 1 : 0.4, cursor: unlocked ? 'pointer' : 'default',
                      fontSize: 12, fontWeight: startLevel === idx ? 700 : 400,
                    }}>
                    {lev.name}{lev.bossLevel ? ' 👑' : ''}
                  </button>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Play button */}
      <button onClick={handlePlay}
        disabled={!info || (!info.owned && info.plays_left === 0)}
        style={{
          display: 'block', width: '100%', padding: '12px 0', borderRadius: 8,
          background: 'linear-gradient(135deg, #6688cc, #44aa66)',
          color: '#fff', fontWeight: 700, fontSize: 18, border: 'none',
          cursor: 'pointer', marginBottom: 12,
        }}>
        🦝 Play!
      </button>

      <LimitNote status={limit.status} />

      {/* Controls */}
      <button onClick={() => setShowControls(!showControls)}
        style={{ background: 'none', border: 'none', cursor: 'pointer', fontSize: 13, color: '#6688cc', padding: 0 }}>
        {showControls ? '▾ Hide controls' : '▸ Show controls'}
      </button>
      {showControls && (
        <div style={{ fontSize: 13, lineHeight: 1.8, marginTop: 4, padding: '8px 12px', background: '#00000011', borderRadius: 8 }}>
          <div><b>Player 1:</b></div>
          <div>← → or A/D — Move</div>
          <div>Space / Z / ↑ / W — Jump (hold for higher)</div>
          <div>X / Shift — Run faster / Shoot laser</div>
          <div>↓ / S — Duck (when big)</div>
          <div>Esc — Quit</div>
          {(mode === 'coop' || mode === 'turns') && (
            <>
              <div style={{ marginTop: 6 }}><b>Player 2 (Co-op):</b></div>
              <div>J / L — Move</div>
              <div>I — Jump</div>
              <div>O — Run / Shoot</div>
              <div>K — Duck</div>
            </>
          )}
          <div style={{ marginTop: 6 }}><b>Power-ups:</b></div>
          <div>🗑️ Trash Bag — Grow big (take an extra hit)</div>
          <div>🥽 Laser Goggles — Shoot laser beams from your eyes</div>
          <div>🎭 Bandit Mask — Temporary invincibility</div>
          <div>🦝 Raccoon Tail — Float in the air (hold jump)</div>
          <div>♻️ 1-UP Lid — Extra life</div>
          <div style={{ marginTop: 6 }}><b>Tips:</b></div>
          <div>• Jump on enemies to stomp them</div>
          <div>• Hit ? boxes from below for coins and power-ups</div>
          <div>• Break bricks when you're big</div>
          <div>• Collect 100 coins for an extra life</div>
          <div>• Bosses take 5 stomps (or laser hits) to defeat</div>
          {mode === 'coop' && (
            <div>• In co-op, take different paths! First to the flag wins the level for both.</div>
          )}
        </div>
      )}

      {/* Leaderboard */}
      {info && info.top.length > 0 && (
        <div style={{ marginTop: 12 }}>
          <h3 style={{ fontSize: 14, margin: '0 0 6px' }}>🏆 Best scores</h3>
          {info.top.map((t, i) => {
            const m = members.find((mm) => mm.id === t.member_id);
            return (
              <div key={i} style={{ display: 'flex', gap: 8, alignItems: 'center', fontSize: 13, padding: '2px 0' }}>
                <span style={{ width: 18, textAlign: 'right', fontWeight: 600 }}>{i + 1}.</span>
                {m && <MemberAvatar member={m} size={20} />}
                <span>{m?.name ?? '?'}</span>
                <span style={{ marginLeft: 'auto', fontWeight: 600 }}>{t.score.toLocaleString()}</span>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
