// Keyboards: the sounds Douyin DJ versions play their riffs on, and the riffs themselves as notes.
// A sound is either recorded notes (files in songs/_keys, on this computer only) or a synth patch from patches.js.
import { PATCHES } from './patches.js';
export const SLOTS = ['k1', 'k2', 'k3', 'k4', 'k5', 'k6', 'k7', 'k8']; // timeline tracks a keyboard can sit on
export const SOUND_KINDS = [
  ['', 'All'],
  ['lead', 'Leads'],
  ['pluck', 'Plucks'],
  ['chord', 'Chords'],
  ['piano', 'Pianos'],
  ['organ', 'Organs'],
  ['stab', 'Stabs'],
  ['bell', 'Bells'],
  ['pad', 'Pads'],
  ['bass', 'Basses'],
];
export const RIFF_KINDS = [
  ['', 'All'],
  ['drop', 'Drops'],
  ['intro', 'Intros'],
  ['fill', 'Fills'],
];
const byOrder = (l) => l.sort((a, b) => (a.order ?? 999) - (b.order ?? 999));
export const lib = { sounds: byOrder([...PATCHES]), riffs: [], like: {}, raw: '' };
export const sound = (id) => lib.sounds.find((s) => s.id === id) || PATCHES[0];
// true when something new was read
export async function loadKeys() {
  let raw = '';
  try {
    const r = await fetch('/songs/_keys/keys.json', { cache: 'no-store' });
    if (r.ok) raw = await r.text();
    if (raw === lib.raw) return false;
    const d = raw ? JSON.parse(raw) : {};
    lib.sounds = byOrder([...(d.sounds || []), ...PATCHES]);
    lib.riffs = d.riffs || [];
    lib.like = d.like || {}; // sound -> songs it turns up in
    lib.raw = raw;
    return true;
  } catch {
    return false; // caught half written: the next look reads it
  }
}
export const files = (s) => (s.zones || []).map((z) => z[0]);

// what a sound plays when you press Play on it, in C major / A minor. [bar, bars, note, loudness]
const s16 = (l, len = 1, v = 0.8) => l.map(([t, m, d = len, x = v]) => [t / 16, d / 16, m, x]);
const chordHits = (at, l, d) => at.flatMap((t) => l.map((m) => [t / 16, d / 16, m, 0.75]));
export const PHRASE = {
  lead: s16([
    [0, 76, 3],
    [3, 74, 3],
    [6, 72, 2],
    [8, 74, 3],
    [11, 72, 1],
    [12, 69, 4],
    [16, 72, 3],
    [19, 74, 3],
    [22, 76, 2],
    [24, 79, 3],
    [27, 76, 1],
    [28, 74, 4],
  ]),
  chords: [
    ...chordHits([0, 3, 6, 10, 12], [57, 60, 64], 2),
    ...chordHits([16, 19, 22], [53, 57, 60], 2),
    ...chordHits([24, 27, 30], [55, 59, 62], 2),
  ],
  pad: [
    ...[57, 60, 64, 69].map((m) => [0, 1, m, 0.7]),
    ...[53, 60, 65, 69].map((m) => [1, 0.5, m, 0.7]),
    ...[55, 59, 62, 67].map((m) => [1.5, 0.5, m, 0.7]),
  ],
  // for sounds that carry a whole chord on every key
  line: s16([0, 3, 6, 10, 12, 16, 19, 22, 24, 27, 30].map((t) => [t, t < 16 ? 69 : t < 24 ? 65 : 67, 2])),
  bass: s16(
    [
      [2, 45],
      [6, 45],
      [10, 45],
      [14, 45],
      [18, 41],
      [22, 41],
      [26, 43],
      [30, 43],
    ],
    2,
    0.85,
  ),
};
// the notes a sound was made from, on average: where it sounds most like itself
export const middle = (s) =>
  s.zones ? s.zones.reduce((a, z) => a + z[1], 0) / s.zones.length : s.mid || (s.kind === 'bass' ? 44 : 72);
export const phraseOf = (s) => {
  const l =
      PHRASE[
        s.phrase ||
          { pad: 'pad', bass: 'bass', chord: 'chords', stab: 'chords', piano: 'chords', organ: 'chords' }[s.kind] ||
          'lead'
      ],
    up = 12 * Math.round((middle(s) - l.reduce((a, n) => a + n[2], 0) / l.length) / 12);
  return { id: s.id, name: s.name, sound: s.id, bpm: 128, home: 0, bars: 2, notes: l.map(([t, d, m, v]) => [t, d, m + up, v]) };
};

// ---- one note of a sound. d is how long it is held in seconds; leave it out to hold until off() is called.
const waves = new WeakMap(), // audio context -> its built waveforms
  curves = {};
const wave = (ctx, id, h) => {
  let m = waves.get(ctx);
  if (!m) waves.set(ctx, (m = {}));
  return (m[id] ??= ctx.createPeriodicWave(new Float32Array(h.length + 1), new Float32Array([0, ...h])));
};
const drive = (k) => (curves[k] ??= Float32Array.from({ length: 1025 }, (_, i) => Math.tanh((i / 512 - 1) * k) / Math.tanh(k)));
export function voice(ctx, out, s, smp, midi, t, d = Infinity, v = 0.8, prev = null) {
  const g = new GainNode(ctx, { gain: 0 }),
    nodes = [],
    [a, dec, sus, rel] = s.amp || [0.003, 0, 1, 0.06],
    top = v * (s.gain ?? 1);
  let len = Infinity; // how long it can sound at all
  const env = (p, hi, A, D, S) => {
    p.setValueAtTime(0, t);
    p.linearRampToValueAtTime(hi, t + A);
    if (S < 1) p.setTargetAtTime(hi * S, t + A, D / 3);
  };
  if (s.zones) {
    const z = s.zones.reduce((p, q) => (Math.abs(q[1] - midi) < Math.abs(p[1] - midi) ? q : p)),
      b = smp(z[0]);
    if (!b) return null;
    const n = new AudioBufferSourceNode(ctx, { buffer: b, playbackRate: 2 ** ((midi - z[1] - z[2] / 100) / 12) });
    if (z[4]) Object.assign(n, { loop: true, loopStart: z[3], loopEnd: z[4] });
    else len = b.duration / n.playbackRate.value;
    n.connect(g);
    n.start(t);
    nodes.push(n);
    env(g.gain, top, a, dec, sus);
  } else {
    let into = g;
    if (s.drive) {
      const w = new WaveShaperNode(ctx, { curve: drive(s.drive) });
      w.connect(into);
      into = w;
    }
    for (const f of s.eq || []) {
      const w = new BiquadFilterNode(ctx, { type: f[0], frequency: f[1], gain: f[2] || 0, Q: f[3] || 0.7 });
      w.connect(into);
      into = w;
    }
    if (s.filter) {
      const [hz, Q, up, time, track = 0.5] = s.filter,
        w = new BiquadFilterNode(ctx, { type: 'lowpass', Q }),
        base = Math.min(19000, hz * 2 ** ((track * (midi - 60)) / 12));
      w.frequency.setValueAtTime(Math.min(20000, base * 2 ** up), t);
      if (up) w.frequency.setTargetAtTime(base, t + 0.002, time / 3);
      w.connect(into);
      into = w;
    }
    const sides = {},
      side = (x) => {
        const k = x.toFixed(1);
        if (k === '0.0') return into;
        if (!sides[k]) (sides[k] = new StereoPannerNode(ctx, { pan: x })).connect(into);
        return sides[k];
      };
    const f0 = 440 * 2 ** ((midi - 69) / 12),
      from = s.glide && prev != null ? 440 * 2 ** ((prev - 69) / 12) : f0;
    let lfo = null;
    if (s.vib) {
      const [rate, cents, wait] = s.vib,
        o = new OscillatorNode(ctx, { frequency: rate });
      lfo = new GainNode(ctx, { gain: 0 });
      lfo.gain.setValueAtTime(0, t);
      lfo.gain.setValueAtTime(0, t + wait);
      lfo.gain.linearRampToValueAtTime(cents, t + wait + 0.12);
      o.connect(lfo);
      o.start(t);
      nodes.push(o);
    }
    s.osc.forEach((x, k) => {
      const n = x.n || 1,
        m = new GainNode(ctx, { gain: (x.mix ?? 1) / Math.sqrt(n) });
      if (x.dec) {
        // a click, a hammer, a second tone that dies away under the first
        m.gain.setValueAtTime(m.gain.value, t);
        m.gain.setTargetAtTime(0, t + 0.002, x.dec / 3);
      }
      for (let i = 0; i < n; i++) {
        const at = n > 1 ? (2 * i) / (n - 1) - 1 : 0,
          o = new OscillatorNode(ctx, { detune: at * (x.det || 0) + (x.fine || 0) }),
          r = 2 ** ((x.semi || 0) / 12);
        if (Array.isArray(x.w)) o.setPeriodicWave(wave(ctx, `${s.id}${k}`, x.w));
        else o.type = x.w;
        o.frequency.setValueAtTime(from * r, t);
        if (from !== f0) o.frequency.setTargetAtTime(f0 * r, t, s.glide / 3);
        if (x.drop) {
          // starts higher and falls into the note
          o.frequency.setValueAtTime(f0 * r * 2 ** (x.drop[0] / 12), t);
          o.frequency.setTargetAtTime(f0 * r, t, x.drop[1] / 3);
        }
        lfo?.connect(o.detune);
        const own = new GainNode(ctx, { gain: 1 });
        o.connect(own).connect(m);
        if (x.wide && n > 1)
          (own.disconnect(), own.connect(new StereoPannerNode(ctx, { pan: at * x.wide * (i % 2 ? -1 : 1) })).connect(m));
        o.start(t);
        nodes.push(o);
      }
      m.connect(side(x.pan || 0));
    });
    env(g.gain, top, a, dec, sus);
    if (sus < 0.02) len = a + dec * 2.2;
  }
  g.connect(out);
  const stop = (x) => {
    for (const n of nodes) {
      try {
        n.stop(x);
      } catch {}
    }
  };
  const off = (x) => {
    const e = Math.max(x, t + a + 0.01);
    g.gain.cancelAndHoldAtTime(e);
    g.gain.setTargetAtTime(0, e, rel / 3);
    stop(e + rel * 2.2 + 0.03);
  };
  if (d < Infinity) off(t + d);
  else if (len < Infinity) stop(t + len + 0.05);
  nodes[0].addEventListener('ended', () => g.disconnect(), { once: true });
  return { g, nodes, off };
}

// ---- trying a sound: its own light audio path, so a key answers at once whatever the song is doing
export class Pad {
  constructor(silent) {
    this.silent = silent;
    this.smp = {};
    this.held = new Map();
    this.on = null; // the phrase that is playing
    this.lit = new Set(); // notes to light up
  }
  async open() {
    if (!this.ctx) {
      this.ctx = new AudioContext({ sampleRate: 44100, latencyHint: 'interactive' });
      if (this.silent) {
        try {
          await this.ctx.setSinkId({ type: 'none' });
        } catch {}
      }
      this.out = new GainNode(this.ctx, { gain: 0.55 });
      this.out
        .connect(new DynamicsCompressorNode(this.ctx, { threshold: -4, ratio: 20, knee: 0, attack: 0.002, release: 0.09 }))
        .connect(this.ctx.destination);
    }
    if (this.ctx.state !== 'running') await this.ctx.resume();
  }
  async load(s) {
    await Promise.all(
      files(s).map(async (f) => {
        this.smp[f] ??= fetch(`/songs/_keys/${f}.flac`)
          .then((r) => {
            if (!r.ok) throw new Error(`Could not read ${s.name}`);
            return r.arrayBuffer();
          })
          .then((b) => new OfflineAudioContext(2, 1, 44100).decodeAudioData(b));
        try {
          this.smp[f] = await this.smp[f];
        } catch (e) {
          delete this.smp[f];
          throw e;
        }
      }),
    );
  }
  get = (f) => (this.smp[f] instanceof AudioBuffer ? this.smp[f] : null);
  async down(s, key, midi, tune = 0) {
    const mine = { off: () => (mine.gone = true) }; // let go before it could start
    this.held.set(key, mine);
    await this.open();
    await this.load(s);
    if (mine.gone || this.held.get(key) !== mine) return;
    const n = voice(this.ctx, this.out, s, this.get, midi + tune, this.ctx.currentTime + 0.003, Infinity, 0.8, this.last);
    this.last = midi + tune;
    if (n) mine.off = () => n.off(this.ctx.currentTime);
  }
  up(key) {
    this.held.get(key)?.off();
    this.held.delete(key);
  }
  // a riff at its own speed and pitch, fed a little at a time
  async play(id, s, r, done) {
    this.stop();
    const me = (this.on = { id, live: new Set(), done });
    await this.open();
    await this.load(s);
    if (this.on !== me) return;
    const bar = 240 / r.bpm,
      t0 = this.ctx.currentTime + 0.06,
      l = [...r.notes].sort((a, b) => a[0] - b[0]),
      end = t0 + r.bars * bar + 0.5;
    let i = 0;
    const feed = () => {
      const now = this.ctx.currentTime;
      for (; i < l.length && t0 + l[i][0] * bar < now + 0.35; i++) {
        const [t, d, m, v] = l[i],
          n = voice(this.ctx, this.out, s, this.get, m, Math.max(now, t0 + t * bar), d * bar, v, l[i - 1]?.[2]);
        if (n) me.live.add(n);
      }
      this.lit = new Set(l.filter((n) => t0 + n[0] * bar <= now && t0 + (n[0] + n[1]) * bar > now).map((n) => n[2]));
      me.show?.();
      if (now > end) this.stop();
    };
    me.show = r.show;
    me.tm = setInterval(feed, 40);
    feed();
  }
  stop() {
    const o = this.on;
    if (!o) return;
    this.on = null;
    clearInterval(o.tm);
    this.lit = new Set();
    for (const n of o.live) {
      n.g.gain.cancelScheduledValues(this.ctx.currentTime);
      n.g.gain.setTargetAtTime(0, this.ctx.currentTime, 0.015);
      for (const x of n.nodes) {
        try {
          x.stop(this.ctx.currentTime + 0.1);
        } catch {}
      }
    }
    o.show?.();
    o.done?.();
  }
}

// a riff laid on a song: moved to the song's key by the shortest way, and to the nearest whole multiple of its speed
export const fit = (r, bpm, home) => {
  const up = ((((home - r.home + 6) % 12) + 12) % 12) - 6,
    k = 2 ** Math.round(Math.log2(r.bpm / bpm));
  return { bars: r.bars / k, notes: r.notes.map(([t, d, m, v]) => [t / k, d / k, m + up, v]) };
};
