import { useState } from 'react';
import { Link } from 'react-router-dom';
import { TownSim, type PlayerCarType } from './TownSim.js';

type Role = 'fire' | 'free';

const carChoices: Array<{ type: PlayerCarType; label: string; desc: string }> = [
  { type: 'sedan', label: '🚗 Sedan', desc: 'Balanced speed & handling' },
  { type: 'sports', label: '🏎️ Sports Car', desc: 'Fast & low, tight handling' },
  { type: 'suv', label: '🚙 SUV', desc: 'Tall & sturdy, good grip' },
  { type: 'truck', label: '🛻 Pickup Truck', desc: 'Heavy, strong push' },
  { type: 'van', label: '🚐 Van', desc: 'Big & roomy, slower turns' },
];

export function TownSimPage() {
  const [playing, setPlaying] = useState(false);
  const [role, setRole] = useState<Role>('fire');
  const [playerCar, setPlayerCar] = useState<PlayerCarType>('sedan');

  if (playing) {
    return <TownSim role={role} playerCar={role === 'free' ? playerCar : undefined} onQuit={() => setPlaying(false)} />;
  }

  return (
    <div style={{ padding: 16, maxWidth: 640, margin: '0 auto' }}>
      <Link to="/games" style={{ color: '#4af', textDecoration: 'none' }}>← Games</Link>
      <h1 style={{ margin: '8px 0' }}>🚒 Town Sim</h1>
      <p style={{ color: '#aaa', fontSize: 13, margin: '0 0 16px' }}>
        Drive through a 3D town. Respond to fires, follow street signs, obey traffic lights!
      </p>

      <div style={{ display: 'flex', gap: 8, margin: '0 0 16px', flexWrap: 'wrap' }}>
        {([['fire', '🚒 Fire Department'], ['free', '🚗 Free Drive']] as const).map(([r, label]) => (
          <button key={r} onClick={() => setRole(r)}
            style={{
              padding: '8px 16px', borderRadius: 8, fontSize: 14, cursor: 'pointer',
              background: role === r ? (r === 'fire' ? '#c33' : '#38a') : '#333',
              color: '#fff', border: role === r ? '2px solid #fff' : '2px solid #555',
            }}>{label}</button>
        ))}
      </div>

      {role === 'free' && (
        <div style={{ marginBottom: 16 }}>
          <div style={{ color: '#aaa', fontSize: 13, marginBottom: 6 }}>Choose your car:</div>
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            {carChoices.map(c => (
              <button key={c.type} onClick={() => setPlayerCar(c.type)}
                style={{
                  padding: '6px 12px', borderRadius: 8, fontSize: 13, cursor: 'pointer',
                  background: playerCar === c.type ? '#38a' : '#333',
                  color: '#fff', border: playerCar === c.type ? '2px solid #fff' : '2px solid #555',
                  textAlign: 'left', minWidth: 120,
                }}>
                <div>{c.label}</div>
                <div style={{ fontSize: 10, color: '#aaa' }}>{c.desc}</div>
              </button>
            ))}
          </div>
        </div>
      )}

      <div style={{ background: '#222', borderRadius: 8, padding: 12, marginBottom: 16, fontSize: 13, color: '#ccc' }}>
        <div><b>Controls:</b></div>
        <div>W / ↑ — Accelerate</div>
        <div>S / ↓ — Brake / Reverse</div>
        <div>A / ← — Steer left</div>
        <div>D / → — Steer right</div>
        <div>Space — Horn / Siren</div>
        <div>C — Toggle camera view</div>
      </div>

      <button onClick={() => setPlaying(true)}
        style={{
          padding: '12px 32px', borderRadius: 8, fontSize: 18, cursor: 'pointer',
          background: '#4a4', color: '#fff', border: 'none', fontWeight: 'bold',
        }}>▶ Play</button>
    </div>
  );
}
