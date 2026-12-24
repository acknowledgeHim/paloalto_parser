/* ── Raccoon Bandits – chiptune music engine ───────────────────── */

// MIDI note → frequency
function noteFreq(n: number): number { return 440 * Math.pow(2, (n - 69) / 12); }

// Track data: melody & bass are MIDI note numbers (0 = rest), one entry per beat
interface Track { bpm: number; melody: number[]; bass: number[]; }

// 7 world themes + boss theme
const TRACKS: Track[] = [
  // 0 — Suburban (C major, heroic adventure, 140 BPM)
  { bpm: 140,
    melody: [72,76,79,76, 72,74,76,79, 69,72,76,72, 69,71,72,76, 65,69,72,69, 65,67,69,72, 67,71,74,71, 67,0,72,0],
    bass:   [48,0,48,52, 48,0,48,52, 45,0,45,48, 45,0,45,48, 41,0,41,45, 41,0,41,45, 43,0,43,47, 43,0,48,0] },
  // 1 — Junkyard (D minor, gritty, 125 BPM)
  { bpm: 125,
    melody: [62,65,69,74, 72,69,65,62, 60,64,67,72, 70,67,64,60, 58,62,65,70, 69,65,62,58, 57,60,64,69, 67,0,62,0],
    bass:   [50,0,50,53, 50,0,50,53, 48,0,48,52, 48,0,48,52, 46,0,46,50, 46,0,46,50, 45,0,45,48, 45,0,50,0] },
  // 2 — Desert (E phrygian, exotic, 115 BPM)
  { bpm: 115,
    melody: [64,65,68,71, 76,71,68,64, 64,62,59,57, 59,62,64,68, 64,65,68,71, 73,71,68,64, 72,71,68,64, 63,0,64,0],
    bass:   [52,0,52,56, 52,0,52,56, 50,0,50,55, 50,0,50,55, 52,0,52,56, 52,0,52,56, 48,0,48,52, 48,0,52,0] },
  // 3 — Frozen (Eb major, twinkling, 105 BPM)
  { bpm: 105,
    melody: [75,79,82,79, 75,77,79,82, 72,75,79,75, 72,74,75,79, 68,72,75,72, 68,70,72,75, 70,74,77,74, 70,0,75,0],
    bass:   [51,0,51,55, 51,0,51,55, 48,0,48,52, 48,0,48,52, 44,0,44,48, 44,0,44,48, 46,0,46,50, 46,0,51,0] },
  // 4 — Jungle (A minor, tribal, 135 BPM)
  { bpm: 135,
    melody: [69,72,76,81, 79,76,72,69, 67,71,74,79, 77,74,71,67, 65,69,72,77, 76,72,69,65, 64,67,71,76, 74,0,69,0],
    bass:   [45,0,45,48, 45,0,45,48, 43,0,43,47, 43,0,43,47, 41,0,41,45, 41,0,41,45, 40,0,40,43, 40,0,45,0] },
  // 5 — Ocean (F major, flowing, 95 BPM)
  { bpm: 95,
    melody: [77,81,84,81, 77,79,81,84, 76,79,82,79, 76,77,79,82, 74,77,81,77, 74,76,77,81, 72,76,79,76, 72,0,77,0],
    bass:   [53,0,53,57, 53,0,53,57, 52,0,52,55, 52,0,52,55, 50,0,50,53, 50,0,50,53, 48,0,48,52, 48,0,53,0] },
  // 6 — Sky (G major, soaring, 120 BPM)
  { bpm: 120,
    melody: [79,83,86,83, 79,81,83,86, 78,81,85,81, 78,79,81,85, 76,79,83,79, 76,78,79,83, 74,78,81,78, 74,0,79,0],
    bass:   [55,0,55,59, 55,0,55,59, 54,0,54,57, 54,0,54,57, 52,0,52,55, 52,0,52,55, 50,0,50,54, 50,0,55,0] },
  // 7 — Boss (C minor, intense, 160 BPM)
  { bpm: 160,
    melody: [72,75,79,84, 84,79,75,72, 70,74,77,82, 82,77,74,70, 68,72,75,80, 80,75,72,68, 67,71,74,79, 79,0,72,0],
    bass:   [48,0,48,51, 48,0,48,51, 46,0,46,50, 46,0,46,50, 44,0,44,48, 44,0,44,48, 43,0,43,47, 43,0,48,0] },
];

export class MusicEngine {
  private ctx: AudioContext | null = null;
  private masterGain: GainNode | null = null;
  private melodyGain: GainNode | null = null;
  private bassGain: GainNode | null = null;
  private currentTrack = -1;
  private position = 0;
  private nextNoteTime = 0;
  private schedulerTimer = 0;
  private playing = false;
  private _volume = 0.3;

  private ensureCtx(): AudioContext {
    if (!this.ctx) {
      this.ctx = new AudioContext();
      this.masterGain = this.ctx.createGain();
      this.masterGain.gain.value = this._volume;
      this.masterGain.connect(this.ctx.destination);
      this.melodyGain = this.ctx.createGain();
      this.melodyGain.gain.value = 0.12;
      this.melodyGain.connect(this.masterGain);
      this.bassGain = this.ctx.createGain();
      this.bassGain.gain.value = 0.09;
      this.bassGain.connect(this.masterGain);
    }
    if (this.ctx.state === 'suspended') this.ctx.resume();
    return this.ctx;
  }

  get volume() { return this._volume; }
  set volume(v: number) {
    this._volume = v;
    if (this.masterGain) this.masterGain.gain.value = v;
  }

  play(trackIdx: number): void {
    if (trackIdx === this.currentTrack && this.playing) return;
    this.stop();
    const ctx = this.ensureCtx();
    this.currentTrack = trackIdx;
    this.position = 0;
    this.nextNoteTime = ctx.currentTime + 0.1;
    this.playing = true;
    this.schedule();
  }

  stop(): void {
    this.playing = false;
    clearTimeout(this.schedulerTimer);
    this.currentTrack = -1;
  }

  playTone(freq: number, dur: number, type: OscillatorType = 'square'): void {
    const ctx = this.ensureCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.value = freq;
    gain.gain.setValueAtTime(0.08 * this._volume, ctx.currentTime);
    gain.gain.linearRampToValueAtTime(0, ctx.currentTime + dur);
    osc.connect(gain).connect(ctx.destination);
    osc.start(ctx.currentTime);
    osc.stop(ctx.currentTime + dur);
  }

  private schedule(): void {
    if (!this.playing || !this.ctx || !this.melodyGain || !this.bassGain) return;
    const track = TRACKS[this.currentTrack];
    if (!track) return;
    const spb = 60 / track.bpm;

    while (this.nextNoteTime < this.ctx.currentTime + 0.2) {
      const mi = this.position % track.melody.length;
      const bi = this.position % track.bass.length;
      const mn = track.melody[mi];
      const bn = track.bass[bi];

      if (mn > 0) this.playNote(mn, this.nextNoteTime, spb * 0.75, 'square', this.melodyGain);
      if (bn > 0) this.playNote(bn, this.nextNoteTime, spb * 0.85, 'triangle', this.bassGain);

      // drums
      if (this.position % 4 === 0) this.playKick(this.nextNoteTime);
      if (this.position % 4 === 2) this.playSnare(this.nextNoteTime);
      if (this.position % 2 === 1) this.playHihat(this.nextNoteTime);

      this.nextNoteTime += spb;
      this.position++;
    }

    this.schedulerTimer = window.setTimeout(() => this.schedule(), 25);
  }

  private playNote(note: number, time: number, dur: number, type: OscillatorType, dest: GainNode): void {
    if (!this.ctx) return;
    const osc = this.ctx.createOscillator();
    const env = this.ctx.createGain();
    osc.type = type;
    osc.frequency.value = noteFreq(note);
    env.gain.setValueAtTime(0.3, time);
    env.gain.exponentialRampToValueAtTime(0.01, time + dur);
    osc.connect(env).connect(dest);
    osc.start(time);
    osc.stop(time + dur + 0.02);
  }

  private playKick(time: number): void {
    if (!this.ctx || !this.masterGain) return;
    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();
    osc.frequency.setValueAtTime(150, time);
    osc.frequency.exponentialRampToValueAtTime(50, time + 0.08);
    gain.gain.setValueAtTime(0.25, time);
    gain.gain.linearRampToValueAtTime(0, time + 0.12);
    osc.connect(gain).connect(this.masterGain);
    osc.start(time);
    osc.stop(time + 0.12);
  }

  private playSnare(time: number): void {
    if (!this.ctx || !this.masterGain) return;
    const bufSize = this.ctx.sampleRate * 0.08;
    const buf = this.ctx.createBuffer(1, bufSize, this.ctx.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < bufSize; i++) data[i] = Math.random() * 2 - 1;
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const gain = this.ctx.createGain();
    gain.gain.setValueAtTime(0.12, time);
    gain.gain.linearRampToValueAtTime(0, time + 0.08);
    const filt = this.ctx.createBiquadFilter();
    filt.type = 'highpass';
    filt.frequency.value = 2000;
    src.connect(filt).connect(gain).connect(this.masterGain);
    src.start(time);
    src.stop(time + 0.08);
  }

  private playHihat(time: number): void {
    if (!this.ctx || !this.masterGain) return;
    const bufSize = this.ctx.sampleRate * 0.03;
    const buf = this.ctx.createBuffer(1, bufSize, this.ctx.sampleRate);
    const data = buf.getChannelData(0);
    for (let i = 0; i < bufSize; i++) data[i] = Math.random() * 2 - 1;
    const src = this.ctx.createBufferSource();
    src.buffer = buf;
    const gain = this.ctx.createGain();
    gain.gain.setValueAtTime(0.06, time);
    gain.gain.linearRampToValueAtTime(0, time + 0.03);
    const filt = this.ctx.createBiquadFilter();
    filt.type = 'highpass';
    filt.frequency.value = 6000;
    src.connect(filt).connect(gain).connect(this.masterGain);
    src.start(time);
    src.stop(time + 0.03);
  }
}

export function worldTrackIndex(worldIdx: number): number {
  return Math.min(worldIdx, TRACKS.length - 2); // 0-6 for worlds
}
export const BOSS_TRACK = 7;
