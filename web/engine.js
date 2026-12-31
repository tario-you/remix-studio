// The sound: one graph for live play and for export, so the MP4 is what you hear.
import { SLOTS, files, sound, voice } from './keys.js';
import { STEP, AIR, beatKit, beatFiles, bounceNote, airNodes } from './beats.js';
export const SR = 44100,
  FPS = 30;
export const TRACKS = [
  ['vocals', 'Vocals', 'audio', '#e0705f'],
  ['air', 'Echo in the song', 'audio', '#b98a80'], // the reverb and echo recorded with the voice, split off so it can be off
  ['harmony', 'Harmony', 'audio', '#f0a08e'],
  ['ghost', 'Reverse', 'audio', '#c78bd0'],
  ['chops', 'Vocal chops', 'notes', '#ea86b6'],
  ['keys', 'Piano', 'notes', '#5fa8d3'], // the song's own parts, read into notes and played by recorded instruments
  ['gtr', 'Guitar', 'notes', '#d9a24b'],
  ['oth', 'Strings', 'notes', '#6fbf8f'],
  ['ebass', 'Bass', 'notes', '#8d7be0'],
  ['piano', 'Piano (real)', 'audio', '#5fa8d3'],
  ['guitar', 'Guitar (real)', 'audio', '#d9a24b'],
  ['other', 'Other (real)', 'audio', '#6fbf8f'],
  ['bass', 'Bass (real)', 'audio', '#8d7be0'],
  ['drums', 'Drums', 'audio', '#b0876a'],
  ['line', 'Low note', 'notes', '#e8a13a'],
  ['hold', 'Held synth', 'notes', '#c9b45a'],
  ['strings', 'String chords', 'notes', '#d98a6a'],
  ['zither', 'Guzheng', 'notes', '#b7c46a'],
  ['pad', 'Pad', 'notes', '#4fb5b0'],
  ['saw', 'Supersaw', 'notes', '#ff8a5c'],
  ['pluck', 'Pluck', 'notes', '#8fd16a'],
  ['bells', 'Bells', 'notes', '#e6c35c'],
  ['sub', '808', 'notes', '#6a7fd6'],
  ['kit', 'Beat', 'steps', '#d98fa5'],
  ['tk', 'TikTok beat', 'steps', '#ff8fb8'],
  ['bounce', 'Bounce bass', 'notes', '#8f9bff'],
  ['hichop', 'High voice chop', 'notes', '#ff9fd6'],
  ['fx', 'Riser + hit', 'fx', '#58c4e8'],
  ['vinyl', 'Vinyl', 'tex', '#a39a8a'],
  ['shout', 'DJ clips', 'shot', '#ff6f9f'], // shouts and hooks from the clips folder, each played once
  // keyboards from the Sounds panel. Which sound each plays is kept with the track, in p.tracks[id].inst
  ...['#ffb84d', '#7fd1ff', '#c6e05a', '#d79bff', '#ff8f8f', '#5fe0b0', '#ffd9a0', '#9db2ff'].map((c, i) => [
    SLOTS[i],
    'Keyboard',
    'notes',
    c,
  ]),
].map(([id, name, kind, color], i) => ({
  i,
  id,
  name,
  kind,
  color,
  stem: kind === 'audio' ? (id === 'ghost' ? 'vocals' : id) : null,
  peak: id === 'harmony' || id === 'ghost' ? 'vocals' : id,
}));
export const T = Object.fromEntries(TRACKS.map((t) => [t.id, t]));
export const called = (p, id) => (p.tracks[id].inst ? sound(p.tracks[id].inst).name : T[id].name);
// which recorded instrument plays a track, and how fast a note lets go
const PLAYS = {
  strings: ['strings', 0.11],
  line: ['strings', 0.04],
  oth: ['strings', 0.06],
  zither: ['zither', 0],
  keys: ['keys', 0.09],
  gtr: ['guitar', 0.1],
  ebass: ['ebass', 0.05],
};
export const AS_NOTES = { piano: 'keys', guitar: 'gtr', other: 'oth', bass: 'ebass' };
const REAL = Object.fromEntries(Object.entries(AS_NOTES).map(([a, b]) => [b, a]));
// the recording a clip plays, if it plays one: a voice or stem clip, or a note clip nobody has edited yet
export const recorded = (k) =>
  k.real
    ? { stem: REAL[k.tr], src: k.band + (k.src || 0) }
    : T[k.tr].kind === 'audio'
      ? { stem: k.stem || T[k.tr].stem, src: k.src }
      : null;
export const KIT = ['kick', 'snare', 'snap', 'hat', 'shaker'];
export const kitOf = (P) => P?.kit || KIT; // the sounds in a step pattern, top to bottom
export const stepsPer = (P) => P?.res || 16; // steps in one bar of the project
const PUMP = new Set([
  'keys',
  'gtr',
  'oth',
  'ebass',
  'piano',
  'guitar',
  'other',
  'bass',
  'sub',
  'hold',
  'strings',
  'zither',
  'pad',
  'saw',
  'pluck',
  'bells',
  'chops',
  ...SLOTS,
  'bounce',
  'hichop',
]);
const OWN_BASS = ['ebass', 'bass']; // the song's bass is quiet while a bounce bass plays: two at once turn to mud
export const db = (v) => 10 ** (v / 20);
export const cut = (v) => 120 * (20000 / 120) ** v; // knob 0..1 -> Hz
export const barSec = (p) => 240 / p.bpm;
// tape: the recording itself played slower, so it also gets lower, like a record. Nothing is re-made, so nothing smears.
// Otherwise the stems are stretched, which moves speed and pitch apart but softens the voice.
export const linked = (p, song, bpm) => Object.assign(p, { bpm, key: 12 * Math.log2(bpm / song.bpm), voice: 0 });
export const variant = (p) => (p.tape ? 'tape' : `${+p.bpm.toFixed(2)}_${+p.key.toFixed(2)}_${+p.voice.toFixed(2)}`);
const rng = (s) => () => {
  s = (s + 0x6d2b79f5) | 0;
  let t = Math.imul(s ^ (s >>> 15), 1 | s);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};
const buf = (chs) => {
  const b = new AudioBuffer({ length: chs[0].length, numberOfChannels: chs.length, sampleRate: SR });
  chs.forEach((c, i) => b.copyToChannel(c, i));
  return b;
};
const gen = (sec, f) => {
  const a = new Float32Array(Math.round(sec * SR));
  for (let i = 0; i < a.length; i++) a[i] = f(i / SR, i);
  return a;
};

function makeSounds() {
  const r = rng(7),
    n = () => r() * 2 - 1,
    K = {};
  let ph = 0,
    lp = 0,
    a = 0,
    b = 0;
  K.kick = buf([
    gen(0.5, (t) => {
      ph += (2 * Math.PI * (46 + 95 * Math.exp(-t * 34))) / SR;
      lp += (n() - lp) * 0.12;
      return Math.tanh((Math.sin(ph) * Math.exp(-t * 7.5) + lp * 0.5 * Math.exp(-t * 160)) * 1.3) * Math.min(1, (0.5 - t) * 20);
    }),
  ]);
  K.snare = buf([
    gen(0.34, (t) => {
      a += (n() - a) * 0.38;
      b += (a - b) * 0.07;
      return (
        ((a - b) * 1.5 * Math.exp(-t * 17) + Math.sin(2 * Math.PI * 188 * t) * 0.45 * Math.exp(-t * 26)) * Math.min(1, t * 900)
      );
    }),
  ]);
  a = b = 0;
  K.snap = buf([
    gen(0.3, (t) => {
      a += (n() - a) * 0.3;
      b += (a - b) * 0.13;
      const e = Math.exp(-t * 30) + 0.7 * (t > 0.011 ? Math.exp(-(t - 0.011) * 42) : 0) + 0.22 * Math.exp(-t * 11);
      return (a - b) * 2.1 * e * Math.min(1, t * 1200);
    }),
  ]);
  a = 0;
  K.hat = buf([
    gen(0.09, (t) => {
      const x = n();
      a += (x - a) * 0.62;
      return (x - a) * 0.8 * Math.exp(-t * 62);
    }),
  ]);
  a = 0;
  K.shaker = buf([
    gen(0.13, (t) => {
      const x = n();
      a += (x - a) * 0.5;
      return (x - a) * 0.55 * Math.sin(Math.PI * Math.min(1, t / 0.11)) ** 2;
    }),
  ]);
  const wrap = (x, f) => {
    const m = x.length - f,
      y = x.slice(0, m);
    for (let i = 0; i < f; i++) {
      const w = i / f;
      y[i] = x[i] * Math.sqrt(w) + x[m + i] * Math.sqrt(1 - w);
    }
    return y;
  };
  ph = 0;
  a = 0;
  const boom = buf([
    gen(3, (t) => {
      ph += (2 * Math.PI * (30 + 46 * Math.exp(-t * 7))) / SR;
      a += (n() - a) * 0.09;
      return (
        (Math.tanh(Math.sin(ph) * 1.6 * Math.exp(-t * 1.5)) + a * 1.1 * Math.exp(-t * 6)) *
        Math.min(1, t * 700) *
        Math.min(1, (3 - t) * 4)
      );
    }),
  ]);
  const noise = buf([gen(4, () => n() * 0.5)]);
  const dust = gen(12, () => 0);
  let hum = 0;
  for (let i = 0; i < dust.length; i++) {
    hum += (n() - hum) * 0.012;
    dust[i] = hum * 0.16;
  }
  for (let k = 0; k < 230; k++) {
    const s = Math.floor(r() * (dust.length - 400)),
      g = 0.035 + 0.1 * r() ** 4;
    for (let i = 0; i < 90; i++) dust[s + i] += n() * g * Math.exp(-i / (5 + r() * 9));
  }
  // a soft, dark room
  const ir = [0, 1].map(() => {
    let l = 0;
    return gen(1.9, (t) => {
      if (t < 0.028) return 0;
      const k = 0.42 * Math.exp(-t * 1.6) + 0.04;
      l += (n() - l) * k;
      return l * Math.exp(-t * 3.4) * Math.min(1, (t - 0.028) * 18);
    });
  });
  let e = 0;
  for (const c of ir) for (const v of c) e += v * v;
  const g = 1 / Math.sqrt(e / 2);
  ir.forEach((c) => {
    for (let i = 0; i < c.length; i++) c[i] *= g;
  });
  const vinyl = wrap(dust, 9000);
  return { kit: { ...K, ...beatKit((c) => buf(c)) }, tex: { vinyl: buf([vinyl]) }, boom, noise, ir: buf(ir) };
}

export class Assets {
  constructor(song, base) {
    this.song = song;
    this.base = base;
    this.regions = [];
    this.rev = new Map();
    Object.assign(this, makeSounds());
    this.use({ bpm: song.bpm, key: 0, voice: 0 });
  }
  use(p) {
    const v = variant(p);
    if (v === this.v) return;
    this.v = v;
    this.regions = [];
    this.rev.clear();
    const R = p.tape ? 1 : this.song.bpm / p.bpm;
    this.srcBar = (240 / this.song.bpm) * R;
    this.t0 = this.song.t0 * R;
    this.dur = this.song.dur * R;
    const c = this.song.chop;
    this.chop = c && { stem: 'vocals', a: c.a * R, b: (c.a + c.d) * R, midi: c.midi };
  }
  sec(b) {
    return this.t0 + b * this.srcBar;
  }
  rate(p) {
    return p.tape ? p.bpm / this.song.bpm : 1;
  }
  file(stem) {
    if (this.v !== 'tape') return `${this.base}/${this.v}/${stem}.pcm`;
    if (stem === 'vocals' && this.tuned) return `${this.base}/tuned/${this.tuned}.pcm`; // with her notes where they were dragged
    return stem === 'harmony' ? `${this.base}/${this.song.bpm}_0_0/harmony.pcm` : `${this.base}/${stem}.pcm`;
  }
  find(stem, a, b) {
    return this.regions.find((r) => r.stem === stem && r.a <= a + 1e-4 && r.b >= b - 1e-4);
  }
  async kitFiles(p) {
    // recorded notes and effects in web/kit, read the first time something needs them
    this.meta ??= await (await fetch('/kit/kit.json')).json();
    this.smp ??= {};
    const want = Object.keys(PLAYS)
      .filter((k) => !p.tracks[k].hide)
      .flatMap((k) => this.meta[PLAYS[k][0]].map((n) => PLAYS[k][0] + n[0]));
    if (!p.tracks.fx.hide) want.push(...p.clips.filter((c) => this.meta.fx[c.fx]).map((c) => c.fx));
    want.push(...beatFiles(p).map((k) => `beat/${k}`));
    if (!p.tracks.shout?.hide) want.push(...p.clips.filter((c) => c.shot).map((c) => `shot/${c.shot}`));
    for (const k of SLOTS)
      if (p.tracks[k]?.inst && !p.tracks[k].hide) want.push(...files(sound(p.tracks[k].inst)).map((f) => `key/${f}`));
    await Promise.all(
      [...new Set(want)].map(async (n) => {
        if (this.smp[n]) return;
        const r = await fetch(
          n.startsWith('shot/')
            ? `/songs/_clips/${n.slice(5)}.flac`
            : n.startsWith('key/')
              ? `/songs/_keys/${n.slice(4)}.flac`
              : n.startsWith('beat/')
                ? `/songs/_beats/${n.slice(5)}.flac`
                : `/kit/${n}.flac`,
        );
        if (!r.ok) throw new Error(`Could not read ${n}`);
        this.smp[n] = await new OfflineAudioContext(2, 1, SR).decodeAudioData(await r.arrayBuffer());
      }),
    );
  }
  async ensure(p) {
    this.use(p);
    await this.make?.(p); // renders this tempo and pitch if it is new
    await this.kitFiles(p);
    const need = [],
      want = p.clips
        .filter((c) => recorded(c) && !p.tracks[c.tr].hide)
        .map((c) => [c, recorded(c)])
        .map(([c, r]) => [r.stem, Math.max(0, this.sec(r.src)), Math.min(this.dur, this.sec(r.src + c.len))]);
    if (this.chop && p.clips.some((c) => c.tr === 'chops' || c.tr === 'hichop')) want.push(['vocals', this.chop.a, this.chop.b]);
    for (const [stem, a, b] of want) {
      const t = { stem };
      if (this.find(t.stem, a, b)) continue;
      const A = Math.max(0, Math.floor((a - 6) / 12) * 12),
        B = Math.min(this.dur, Math.ceil((b + 6) / 12) * 12);
      if (!need.some((n) => n.stem === t.stem && n.a <= A && n.b >= B)) need.push({ stem: t.stem, a: A, b: B });
    }
    await Promise.all(
      need.map(async (n) => {
        const f0 = Math.round(n.a * SR),
          f1 = Math.round(n.b * SR);
        const r = await fetch(this.file(n.stem), { headers: { Range: `bytes=${f0 * 4}-${f1 * 4 - 1}` } });
        if (!r.ok) throw new Error(`Could not read ${n.stem}`);
        const s = new Int16Array(await r.arrayBuffer()),
          L = new Float32Array(s.length >> 1),
          R = new Float32Array(s.length >> 1);
        for (let i = 0; i < L.length; i++) {
          L[i] = s[2 * i] / 32768;
          R[i] = s[2 * i + 1] / 32768;
        }
        const at = this.regions.findIndex((x) => x.stem === n.stem && x.a >= n.a && x.b <= n.b);
        if (at >= 0) this.regions.splice(at, 1);
        this.regions.push({ ...n, b: n.a + L.length / SR, buf: buf([L, R]) });
      }),
    );
  }
  add(stem, a, raw) {
    const s = new Int16Array(raw),
      ch = [0, 1].map((c) => Float32Array.from({ length: s.length >> 1 }, (_, i) => s[2 * i + c] / 32768));
    this.regions.push({ stem, a, b: a + ch[0].length / SR + 0.02, buf: buf(ch) });
  }
  reversed(stem, a, b) {
    const k = `${stem}:${a.toFixed(3)}:${b.toFixed(3)}`;
    if (this.rev.has(k)) return this.rev.get(k);
    const g = this.find(stem, a, b);
    if (!g) return null;
    const i = Math.round((a - g.a) * SR),
      j = Math.round((b - g.a) * SR);
    const o = buf([0, 1].map((c) => g.buf.getChannelData(c).slice(i, j).reverse()));
    this.rev.set(k, o);
    return o;
  }
}

const METER = `registerProcessor('meter',class extends AudioWorkletProcessor{constructor(o){super();this.N=o.numberOfInputs;this.p=new Float32Array(this.N);this.s=new Float32Array(this.N);this.k=0;this.c=0}
process(I){for(let i=0;i<this.N;i++){const x=I[i];for(let c=0;c<x.length;c++){const y=x[c];let m=this.p[i],s=0;for(let j=0;j<y.length;j++){const a=y[j]<0?-y[j]:y[j];if(a>m)m=a;s+=y[j]*y[j]}this.p[i]=m;this.s[i]+=s/x.length}}
this.c+=128;const k=Math.floor((currentFrame+128)/${SR / FPS});if(k>this.k){this.port.postMessage({k:this.k,p:this.p,r:this.s.map(v=>Math.sqrt(v/this.c))});this.k=k;this.c=0;this.p=new Float32Array(this.N);this.s=new Float32Array(this.N)}return true}})`;

export class Graph {
  static async create(ctx, assets, onMeter) {
    const u = URL.createObjectURL(new Blob([METER], { type: 'text/javascript' }));
    await ctx.audioWorklet.addModule(u);
    URL.revokeObjectURL(u);
    return new Graph(ctx, assets, onMeter);
  }
  constructor(ctx, assets, onMeter) {
    this.ctx = ctx;
    this.A = assets;
    this.live = new Set();
    const G = (v = 1) => new GainNode(ctx, { gain: v }),
      F = (type, frequency, o = {}) => new BiquadFilterNode(ctx, { type, frequency, ...o });
    const M = (this.meter = new AudioWorkletNode(ctx, 'meter', { numberOfInputs: TRACKS.length + 1, numberOfOutputs: 1 })),
      nul = G(0);
    M.connect(nul).connect(ctx.destination);
    M.port.onmessage = (e) => onMeter?.(e.data);
    this.bus = G();
    this.pump = G();
    this.grit = new WaveShaperNode(ctx, { oversample: '2x' });
    this.revIn = G();
    this.dlyIn = G();
    this.S = {};
    for (const t of TRACKS) {
      const s = (this.S[t.id] = {
        in: G(),
        hp: F('highpass', 20, { Q: 0.5 }),
        lp: F('lowpass', 20000, { Q: 0.4 }),
        pan: new StereoPannerNode(ctx),
        out: G(),
        rev: G(0),
        dly: G(0),
      });
      s.in.connect(s.hp).connect(s.lp).connect(s.pan).connect(s.out);
      s.out.connect(PUMP.has(t.id) ? this.pump : this.bus);
      s.out.connect(s.rev).connect(this.revIn);
      s.out.connect(s.dly).connect(this.dlyIn);
      s.out.connect(M, 0, t.i);
    }
    this.pump.connect(this.bus);
    const con = new ConvolverNode(ctx, { buffer: assets.ir, disableNormalization: true });
    this.room = G();
    this.revIn.connect(F('highpass', 190)).connect(con).connect(this.room).connect(this.bus);
    this.d = [new DelayNode(ctx, { maxDelayTime: 3 }), new DelayNode(ctx, { maxDelayTime: 3 })];
    const fb = G(0.42),
      dl = F('lowpass', 2600),
      dh = F('highpass', 260);
    this.echo = G();
    this.dlyIn.connect(this.echo).connect(dh).connect(dl).connect(this.d[0]);
    this.d[0].connect(this.d[1]);
    this.d[1].connect(fb).connect(this.d[0]);
    this.d.forEach((d, i) => {
      const p = new StereoPannerNode(ctx, { pan: i ? 0.55 : -0.55 });
      d.connect(p);
      p.connect(this.bus);
      const w = G(0.05);
      p.connect(w).connect(this.revIn);
    });
    this.sweep = F('lowpass', 20000, { Q: 0.7 });
    this.dull = F('lowpass', 20000, { Q: 0.5 });
    this.thin = F('highpass', 10, { Q: 0.5 });
    const wob = new DelayNode(ctx, { delayTime: 0.008, maxDelayTime: 0.05 });
    this.wow = G(0);
    this.flut = G(0);
    const o1 = new OscillatorNode(ctx, { frequency: 0.47 }),
      o2 = new OscillatorNode(ctx, { frequency: 5.3 });
    o1.connect(this.wow).connect(wob.delayTime);
    o2.connect(this.flut).connect(wob.delayTime);
    o1.start();
    o2.start();
    const glue = new DynamicsCompressorNode(ctx, { threshold: -17, ratio: 2, knee: 12, attack: 0.025, release: 0.28 });
    this.vol = G();
    const lim = new DynamicsCompressorNode(ctx, { threshold: -2.5, ratio: 20, knee: 0, attack: 0.002, release: 0.09 });
    this.bus
      .connect(this.grit)
      .connect(this.sweep)
      .connect(this.dull)
      .connect(this.thin)
      .connect(wob)
      .connect(glue)
      .connect(this.vol)
      .connect(lim);
    this.end = G();
    lim.connect(this.end).connect(ctx.destination);
    this.end.connect(M, 0, TRACKS.length);
  }
  apply(p, song, at = this.ctx.currentTime) {
    const set = (a, v) => {
      if (this.ready) a.setTargetAtTime(v, at, 0.02);
      else a.value = v;
    };
    const solo = Object.values(p.tracks).some((t) => t.solo);
    for (const t of TRACKS) {
      const m = p.tracks[t.id],
        s = this.S[t.id],
        on = !m.hide && (solo ? m.solo : !m.mute);
      set(s.out.gain, on ? db(m.vol) : 0);
      set(s.pan.pan, m.pan);
      set(s.rev.gain, m.rev);
      set(s.dly.gain, m.dly);
      set(s.lp.frequency, cut(m.lp));
      set(s.hp.frequency, m.hp || 20);
    }
    const M = p.master;
    set(this.vol.gain, db(M.vol));
    set(this.room.gain, M.room);
    set(this.dull.frequency, cut(1 - M.warm * 0.6));
    set(this.thin.frequency, 10 * 120 ** (M.thin || 0));
    set(this.echo.gain, M.echo);
    const gk = `${M.grit.toFixed(2)}|${M.crush.toFixed(2)}`;
    if (gk !== this.gk) {
      this.gk = gk;
      const N = 4097,
        c = new Float32Array(N),
        d = 1 + M.grit * 5,
        q = M.crush > 0.02 ? 2 ** (9 - 6 * M.crush) : 0;
      for (let i = 0; i < N; i++) {
        let x = (i / (N - 1)) * 2 - 1;
        if (M.grit > 0.02) x = (Math.tanh(x * d) / Math.tanh(d)) * (1 - M.grit * 0.6);
        if (q) x = Math.round(x * q) / q;
        c[i] = x;
      }
      this.grit.curve = M.grit > 0.02 || q ? c : null;
    }
    set(this.wow.gain, M.wobble * 0.0014);
    set(this.flut.gain, M.wobble * 0.00006);
    const beat = barSec(p) / 4;
    set(this.d[0].delayTime, beat * 0.75);
    set(this.d[1].delayTime, beat * 0.75);
    this.ready = true;
  }
  _keep(n, g) {
    const e = { n, g };
    this.live.add(e);
    n.onended = () => {
      this.live.delete(e);
      g?.disconnect();
    };
    return n;
  }
  stop(at = this.ctx.currentTime) {
    for (const { n, g } of this.live) {
      try {
        if (g) {
          g.gain.cancelScheduledValues(at);
          g.gain.setTargetAtTime(0, at, 0.012);
        }
        n.stop(at + 0.07);
      } catch {}
    }
    for (const a of [this.sweep.frequency, this.pump.gain, ...OWN_BASS.map((k) => this.S[k].in.gain)]) a.cancelScheduledValues(at);
    for (const k of OWN_BASS) this.S[k].in.gain.setTargetAtTime(1, at, 0.02);
    this.pump.gain.setTargetAtTime(1, at, 0.02);
  }
  note(tr, p, song, midi, t, d, v, prev) {
    if (p.tracks[tr].inst) {
      const by = p.key + (song.tune || 0),
        n = voice(
          this.ctx,
          this.S[tr].in,
          sound(p.tracks[tr].inst),
          (f) => this.A.smp[`key/${f}`],
          midi + by,
          t,
          d,
          v,
          prev == null ? null : prev + by,
        );
      n?.nodes.forEach((o, i) => {
        const e = i ? { n: o } : { n: o, g: n.g };
        this.live.add(e);
        o.addEventListener('ended', () => this.live.delete(e), { once: true });
      });
      return;
    }
    const c = this.ctx,
      f = 440 * 2 ** ((midi + p.key - 69 + (song.tune || 0)) / 12),
      out = this.S[tr].in,
      g = new GainNode(c, { gain: 0 });
    let end,
      os = [],
      into = g;
    if (tr === 'chops' || tr === 'hichop') {
      // one held vowel, played like a key
      const h = this.A.chop,
        r = h && this.A.find('vocals', h.a, h.b);
      if (!r) return;
      const n = new AudioBufferSourceNode(c, { buffer: r.buf, playbackRate: 2 ** ((midi - h.midi) / 12) * this.A.rate(p) }),
        L = Math.min(d, (h.b - h.a) / n.playbackRate.value - 0.03);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 1.5, t + 0.012);
      g.gain.setValueAtTime(v * 1.5, t + L * 0.55);
      g.gain.linearRampToValueAtTime(0, t + L);
      n.connect(g).connect(out);
      this._keep(n, g);
      n.start(t, h.a - r.a, h.b - h.a);
      return;
    }
    if (tr === 'bounce') {
      const n = bounceNote(c, f, t, d, v);
      n.g.connect(out);
      this._keep(n.o, n.g);
      return;
    }
    if (PLAYS[tr]) {
      // the nearest recorded note, retuned; strings loop inside their steady part, so they hold as long as the chord does
      const w = midi + p.key + (song.tune || 0),
        [kit, off] = PLAYS[tr],
        q = this.A.meta?.[kit].reduce((a, b) => (Math.abs(b[0] - w) < Math.abs(a[0] - w) ? b : a)),
        b = q && this.A.smp[kit + q[0]];
      if (!b) return;
      const n = new AudioBufferSourceNode(c, { buffer: b, playbackRate: 2 ** ((w - q[0] - q[1] / 100) / 12) }),
        held = kit === 'strings',
        soft = tr === 'strings';
      if (held) Object.assign(n, { loop: true, loopStart: q[2], loopEnd: q[3] });
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v, t + (soft ? 0.09 : held ? 0.05 : 0.003));
      if (off) g.gain.setTargetAtTime(0, t + Math.max(0.05, d - 0.02), off);
      n.connect(g).connect(out);
      this._keep(n, g);
      n.start(t, held ? 0.12 : 0);
      n.stop(t + (off ? d + 0.7 : 2.6));
      return;
    }
    const osc = (type, fr, lv, det = 0, pan = 0) => {
      const o = new OscillatorNode(c, { type, frequency: fr, detune: det }),
        a = new GainNode(c, { gain: lv });
      o.connect(a);
      if (pan) a.connect(new StereoPannerNode(c, { pan })).connect(into);
      else a.connect(into);
      os.push(o);
      return a;
    };
    if (tr === 'hold') {
      // organ-like: full level from the first moment to the last
      for (const [det, pan] of [
        [-6, -0.6],
        [6, 0.6],
      ])
        for (const [h, l] of [
          [1, 0.34],
          [2, 0.24],
          [3, 0.1],
          [4, 0.09],
          [6, 0.035],
        ])
          osc('sine', f * h, l, det, pan);
      osc('sawtooth', f, 0.07);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 0.36, t + 0.02);
      g.gain.setTargetAtTime(0, t + d - 0.02, 0.03);
      end = t + d + 0.25;
    } else if (tr === 'pad') {
      osc('sawtooth', f, 0.3, -8, -0.7);
      osc('sawtooth', f, 0.3, 8, 0.7);
      osc('triangle', f, 0.4);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 0.3, t + Math.min(0.4, d * 0.4));
      g.gain.setValueAtTime(v * 0.3, t + d * 0.85);
      g.gain.setTargetAtTime(0, t + d * 0.85, 0.3);
      end = t + d + 1.6;
    } else if (tr === 'saw') {
      for (const [det, pan, l] of [
        [-19, -0.9, 0.8],
        [-11, 0.6, 0.9],
        [-4, -0.3, 1],
        [4, 0.3, 1],
        [12, -0.6, 0.9],
        [20, 0.9, 0.8],
      ])
        osc('sawtooth', f, 0.11 * l, det, pan);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 0.5, t + 0.03);
      g.gain.setTargetAtTime(v * 0.36, t + 0.05, 0.4);
      g.gain.setTargetAtTime(0, t + d * 0.96, 0.09);
      end = t + d + 0.6;
    } else if (tr === 'pluck') {
      const w = (into = new BiquadFilterNode(c, { type: 'lowpass', Q: 3, frequency: 300 }));
      w.connect(g);
      w.frequency.setValueAtTime(900 + 3800 * v, t);
      w.frequency.setTargetAtTime(420, t + 0.004, 0.07);
      osc('sawtooth', f, 0.4, -5, -0.35);
      osc('square', f, 0.22, 5, 0.35);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 0.6, t + 0.004);
      g.gain.setTargetAtTime(0, t + 0.02, 0.13);
      end = t + 1.1;
    } else if (tr === 'sub') {
      const beat = !p.tracks.kit.hide && !p.tracks.kit.mute; // punches with a beat, swells in smoothly without one
      const w = (into = new WaveShaperNode(c, {
        curve: (this.sat ??= Float32Array.from({ length: 1025 }, (_, i) => Math.tanh((i / 512 - 1) * 2.6))),
      }));
      w.connect(g);
      osc('sine', f, beat ? 0.8 : 0.6);
      const o = os[0];
      if (beat) {
        o.frequency.setValueAtTime(f * 1.9, t);
        o.frequency.exponentialRampToValueAtTime(f, t + 0.05);
      }
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * (beat ? 0.8 : 0.5), t + (beat ? 0.006 : 0.035));
      g.gain.setTargetAtTime(v * 0.42, t + 0.08, 0.7);
      g.gain.setTargetAtTime(0, t + d * 0.93, beat ? 0.05 : 0.09);
      end = t + d + 0.35;
    } else {
      osc('sine', f, 0.8);
      osc('sine', f * 2.001, 0.16);
      const a = osc('sine', f * 4.01, 0.16 * v);
      a.gain.setTargetAtTime(0, t, 0.05);
      g.gain.setValueAtTime(0, t);
      g.gain.linearRampToValueAtTime(v * 0.42, t + 0.006);
      g.gain.setTargetAtTime(0, t + 0.006, 0.5);
      end = t + 3.2;
    }
    g.connect(out);
    os.forEach((o, i) => {
      o.start(t);
      o.stop(end);
      if (!i) this._keep(o, g);
      else {
        const e = { n: o };
        this.live.add(e);
        o.onended = () => this.live.delete(e);
      }
    });
  }
  rise(p, song, k, t0, t1, done) {
    // a held chord note that climbs an octave while it opens up, with a little air on top
    const c = this.ctx,
      g = new GainNode(c, { gain: 0 }),
      w = new BiquadFilterNode(c, { type: 'lowpass', Q: 2, frequency: 250 }),
      at = (x) => x * x,
      f = 440 * 2 ** ((k.note + p.key - 69 + (song.tune || 0)) / 12),
      L = t1 - t0;
    g.gain.setValueAtTime(0.32 * at(done) + 0.001, t0);
    for (let i = 1; i <= 8; i++) {
      const x = done + ((1 - done) * i) / 8;
      g.gain.linearRampToValueAtTime(0.32 * at(x), t0 + (L * i) / 8);
    }
    g.gain.setTargetAtTime(0, t1 - 0.02, 0.012);
    w.frequency.setValueAtTime(250 * 24 ** done, t0);
    w.frequency.exponentialRampToValueAtTime(6000, t1);
    w.connect(g).connect(this.S.fx.in);
    [
      [-14, -0.7],
      [0, 0],
      [14, 0.7],
    ].forEach(([det, pan], i) => {
      const o = new OscillatorNode(c, { type: 'sawtooth', detune: det });
      o.frequency.setValueAtTime(f * 2 ** (done - 1), t0);
      o.frequency.exponentialRampToValueAtTime(f, t1);
      o.connect(new StereoPannerNode(c, { pan })).connect(w);
      this._keep(o, i ? null : g);
      o.start(t0);
      o.stop(t1 + 0.1);
    });
    const n = new AudioBufferSourceNode(c, { buffer: this.A.noise, loop: true }),
      a = new GainNode(c, { gain: 0.12 });
    n.connect(a).connect(w);
    this._keep(n);
    n.start(t0);
    n.stop(t1 + 0.1);
  }
  hit(name, t, v, tr = 'kit', beat = 0) {
    const b = this.A.kit[name] || this.A.smp?.[`beat/${name}`];
    if (!b) return;
    const g = new GainNode(this.ctx, { gain: v }),
      s = new AudioBufferSourceNode(this.ctx, { buffer: b, playbackRate: name === 'kick' ? 0.9 : 1 }),
      hold = STEP[name]?.hold;
    if (hold) {
      // cut off in time for the bass
      g.gain.setValueAtTime(v, t + hold * beat);
      g.gain.setTargetAtTime(0, t + hold * beat, 0.014);
    }
    s.connect(g).connect(this.S[tr].in);
    this._keep(s, g).start(t);
  }
  // everything that starts in bars [a,b); `first` also picks up what is already sounding at a. at(bar) -> context time
  schedule(p, song, a, b, at, first, stopBar = Infinity) {
    const c = this.ctx,
      bs = barSec(p),
      now = c.currentTime;
    for (const k of p.clips) {
      const t = T[k.tr],
        e = Math.min(k.at + k.len, stopBar),
        s = Math.max(k.at, a);
      if (e <= s || p.tracks[k.tr].hide) continue;
      const starts = (k.at >= a && k.at < b) || (first && k.at < a);
      if (t.kind === 'fx') {
        if (!starts) continue;
        if (k.fx === 'hit') {
          if (s - k.at > 0.1) continue;
          const g = new GainNode(c, { gain: 0.9 }),
            n = new AudioBufferSourceNode(c, { buffer: this.A.boom });
          n.connect(g).connect(this.S.fx.in);
          this._keep(n, g);
          n.start(at(s));
        } else if (AIR[k.fx]) {
          const { n, g } = airNodes(c, this.A, k, Math.max(now, at(s)), at(e), (s - k.at) / k.len);
          g.connect(this.S.fx.in);
          this._keep(n, g);
        } else if (this.A.meta?.fx[k.fx]) {
          const b = this.A.smp[k.fx];
          if (!b) continue;
          const g = new GainNode(c, { gain: db(k.gain || 0) }),
            n = new AudioBufferSourceNode(c, { buffer: b });
          n.connect(g).connect(this.S.fx.in);
          this._keep(n, g);
          n.start(Math.max(now, at(s)), (s - k.at) * bs);
        } else this.rise(p, song, k, Math.max(now, at(s)), at(e), (s - k.at) / k.len);
        continue;
      }
      if (t.kind === 'shot') {
        const b = this.A.smp[`shot/${k.shot}`];
        if (!starts || !b) continue;
        const v = db(k.gain || 0),
          t0 = Math.max(now, at(s)),
          t1 = at(e),
          g = new GainNode(c, { gain: v }),
          n = new AudioBufferSourceNode(c, { buffer: b });
        g.gain.setValueAtTime(v, Math.max(t0, t1 - 0.012));
        g.gain.linearRampToValueAtTime(0, t1);
        n.connect(g).connect(this.S.shout.in);
        this._keep(n, g);
        n.start(t0, ((k.src || 0) + s - k.at) * bs);
        n.stop(t1 + 0.01);
        continue;
      }
      const au = recorded(k);
      if (au || t.kind === 'tex') {
        if (!starts) continue;
        const o = s - k.at,
          g = new GainNode(c, { gain: 0 }),
          n = new AudioBufferSourceNode(c, { playbackRate: au ? this.A.rate(p) : 1 }),
          t0 = Math.max(now, at(s)),
          t1 = at(e),
          fi = Math.max(0.004, k.fi || 0),
          fo = Math.max(0.004, k.fo || 0),
          gv = k.real ? 1 : db(k.gain || 0),
          full = k.at + k.len;
        const lv = (x) => gv * Math.min(1, (x - k.at) / fi, Math.max(0, full - x) / fo);
        g.gain.setValueAtTime(Math.max(0, lv(s)), t0);
        if (k.at + fi > s) g.gain.linearRampToValueAtTime(lv(k.at + fi), at(k.at + fi));
        const f0 = Math.max(full - fo, s);
        if (f0 < e) {
          g.gain.setValueAtTime(lv(f0), Math.max(t0, at(f0)));
          g.gain.linearRampToValueAtTime(Math.max(0, lv(e)), t1);
        }
        g.connect(this.S[k.tr].in);
        if (t.kind === 'tex') {
          n.buffer = this.A.tex[k.tr];
          n.loop = true;
          n.connect(g);
          this._keep(n, g);
          n.start(t0, (s * bs) % n.buffer.duration);
          n.stop(t1 + 0.01);
          continue;
        }
        const A0 = this.A.sec(au.src),
          A1 = Math.min(this.A.dur, this.A.sec(au.src + k.len));
        let off;
        if (k.rev) {
          n.buffer = this.A.reversed(au.stem, A0, A1);
          off = o * this.A.srcBar;
        } else {
          const r = this.A.find(au.stem, A0, A1);
          if (!r) continue;
          n.buffer = r.buf;
          off = A0 - r.a + o * this.A.srcBar;
        }
        n.connect(g);
        this._keep(n, g);
        n.start(t0, Math.max(0, off), (e - s) * this.A.srcBar + 0.002);
        continue;
      }
      const P = p.pats[k.pat];
      if (!P) continue;
      const lo = Math.max(k.at, a),
        hi = Math.min(e, b);
      if (hi <= lo && !first) continue;
      const base = k.at - (k.src || 0),
        glides = p.tracks[k.tr].inst && sound(p.tracks[k.tr].inst).glide; // slides in from the note before
      for (let r = Math.floor((lo - base) / P.len) - 1; base + r * P.len < hi; r++) {
        const z = base + r * P.len;
        if (r < 0) continue;
        if (P.kind === 'steps') {
          const res = stepsPer(P),
            beat = (4 / res) * bs;
          for (const row of kitOf(P))
            (P.rows[row] || []).forEach((v, i) => {
              const x = z + i / res;
              if (!v || x < lo - 1e-6 || x >= hi - 1e-6) return;
              const tm = at(x + (i % 2 ? p.swing / (2 * res) : 0));
              this.hit(row, tm, v, k.tr, beat);
              if (STEP[row]?.dips && P.dip && !p.tracks[k.tr].mute) {
                // the music stays down for as long as the kick lasts, then jumps back
                const q = this.pump.gain;
                q.setTargetAtTime(1 - 0.9 * v * P.dip, tm, 0.008);
                q.setTargetAtTime(1, tm + 0.45 * beat, 0.022);
              }
              if (row === 'kick' && !p.tracks.kit.mute && !p.tracks.kit.hide) {
                const q = this.pump.gain;
                q.setTargetAtTime(1 - 0.75 * v * p.pump, tm, 0.012);
                q.setTargetAtTime(1, tm + 0.09, 0.13);
              }
            });
        } else
          for (const [nt, d, m, v] of P.notes) {
            const x = z + nt;
            const mid = first && x < lo && x + d > lo + 0.02 && x >= k.at;
            if (!mid && (x < lo - 1e-6 || x >= hi - 1e-6)) continue;
            const xs = Math.max(x, lo);
            this.note(
              k.tr,
              p,
              song,
              m,
              at(xs),
              (Math.min(x + d, e) - xs) * bs,
              v *
                db(k.gain || 0) *
                Math.min(1, k.fi > 0.01 ? (xs - k.at) / k.fi + 0.12 : 1, k.fo > 0.01 ? (k.at + k.len - xs) / k.fo : 1),
              glides && P.notes.reduce((q, n) => (n[0] < nt - 1e-6 && (!q || n[0] > q[0]) ? n : q), null)?.[2],
            );
          }
      }
    }
    const low = p.tracks.bounce.hide || p.tracks.bounce.mute ? [] : p.clips.filter((k) => k.tr === 'bounce'),
      turns = new Set(low.flatMap((k) => [k.at, k.at + k.len]).filter((x) => x >= a && x < b));
    if (first) turns.add(a);
    for (const x of turns) {
      const over = low.some((k) => x >= k.at - 1e-6 && x < k.at + k.len - 1e-6);
      for (const t of OWN_BASS) this.S[t].in.gain.setTargetAtTime(over ? 0 : 1, Math.max(now, at(x)), 0.012);
    }
    if (p.pump > 0 && (p.tracks.kit.hide || p.tracks.kit.mute) && (p.tracks.tk.hide || p.tracks.tk.mute)) {
      // no kick to duck to: dip where the kicks would be instead
      const q = this.pump.gain,
        D = p.duck || 4;
      for (let i = Math.ceil(a * D - 1e-6); i / D < Math.min(b, p.end) - 1e-6; i++) {
        const tm = at(i / D);
        q.setTargetAtTime(1 - 0.75 * p.pump, tm, 0.012);
        q.setTargetAtTime(1, tm + 0.09, D > 4 ? 0.12 : 0.2);
      }
    }
    const pts = p.filter,
      q = this.sweep.frequency,
      vAt = (x) => {
        if (x <= pts[0][0]) return pts[0][1];
        for (let i = 1; i < pts.length; i++)
          if (x <= pts[i][0]) {
            const [x0, v0] = pts[i - 1],
              [x1, v1] = pts[i];
            return v0 + ((v1 - v0) * (x - x0)) / Math.max(1e-6, x1 - x0);
          }
        return pts.at(-1)[1];
      };
    if (first) q.setValueAtTime(cut(vAt(a)), Math.max(now, at(a)));
    const inside = pts.filter((v) => v[0] > a && v[0] <= b);
    for (const [x, v] of inside) q.exponentialRampToValueAtTime(cut(v), at(x));
    if (b < pts.at(-1)[0] && isFinite(b)) q.exponentialRampToValueAtTime(cut(vAt(b)), at(b));
  }
}

export class Player {
  constructor(song, assets, onMeter) {
    this.song = song;
    this.A = assets;
    this.onMeter = onMeter;
    this.playing = false;
    this.pos = 0;
  }
  async _ctx(silent) {
    if (this.ctx) return;
    this.ctx = new AudioContext({ sampleRate: SR, latencyHint: 'playback' });
    if (silent) {
      try {
        await this.ctx.setSinkId({ type: 'none' });
      } catch {}
    }
    this.g = await Graph.create(this.ctx, this.A, this.onMeter);
    this.silent = silent;
  }
  bar() {
    if (!this.playing) return this.pos;
    const t = this.ctx.currentTime - (this.ctx.outputLatency || 0) * 0.9;
    let s = this.segs[0];
    for (const x of this.segs) if (x.t <= t) s = x;
    return Math.max(s.bar, s.bar + (t - s.t) / this.bs);
  }
  async play(p, from, silent) {
    await this._ctx(silent);
    await this.A.ensure(p);
    await this.ctx.resume();
    this.p = p;
    this.g.apply(p, this.song);
    this.playing = true;
    this._from(from);
    this.tm ??= setInterval(() => this.tick(), 60);
  }
  _from(bar) {
    this.g.stop();
    this.bs = barSec(this.p);
    this.segs = [{ t: this.ctx.currentTime + 0.1, bar }];
    this.done = bar;
    this.first = true;
    this.tick();
  }
  tick() {
    if (!this.playing) return;
    const p = this.p,
      lp = p.loop?.on ? p.loop : null;
    let s = this.segs.at(-1);
    const hor = this.ctx.currentTime + 1.4;
    for (let guard = 0; guard < 50; guard++) {
      s = this.segs.at(-1);
      let to = s.bar + (hor - s.t) / this.bs;
      const inLoop = lp && s.bar < lp.b - 0.01,
        lim = inLoop ? lp.b : Infinity;
      to = Math.min(to, lim);
      if (to > this.done) {
        const q = s;
        this.g.schedule(p, this.song, this.done, to, (b) => q.t + (b - q.bar) * this.bs, this.first, lim);
        this.first = false;
        this.done = to;
      }
      if (inLoop && to >= lp.b - 1e-9) {
        this.segs.push({ t: s.t + (lp.b - s.bar) * this.bs, bar: lp.a });
        if (this.segs.length > 6) this.segs.shift();
        this.done = lp.a;
        this.first = true;
      } else break;
    }
    if (this.bar() > p.end + (p.tail ?? 1)) {
      this.stop();
      this.pos = p.from;
      this.onEnd?.();
    }
  }
  async refresh(p, hard) {
    this.p = p;
    if (!this.g) return;
    this.g.apply(p, this.song);
    if (!this.playing) return;
    if (hard) {
      await this.A.ensure(p);
      if (this.playing) this._from(this.bar());
    }
  }
  seek(b) {
    this.pos = b;
    if (this.playing) this._from(b);
  }
  stop() {
    this.pos = this.bar();
    this.playing = false;
    this.g?.stop();
  }
  async preview(p, tr, m) {
    if (this.playing) return;
    await this._ctx(this.silent);
    await this.A.kitFiles(p); // a sound added a moment ago may not be read yet
    await this.ctx.resume();
    this.g.apply(p, this.song);
    this.g.note(tr, p, this.song, m, this.ctx.currentTime + 0.03, 0.5, 0.8);
  }
}

export async function renderMix(p, song, assets, onProgress, tail = 4) {
  await assets.ensure(p);
  const bs = barSec(p),
    sec = (p.end - p.from) * bs + tail,
    oc = new OfflineAudioContext(2, Math.ceil(sec * SR), SR),
    M = [];
  const g = await Graph.create(oc, assets, (m) => {
      M[m.k] = m;
    }),
    at = (b) => 0.02 + (b - p.from) * bs,
    W = 1.5;
  g.apply(p, song, 0);
  // fed in short windows: nodes that wait their turn still cost time on every block
  let done = p.from;
  const feed = (t) => {
    const to = Math.min(p.end, p.from + (t + W + 0.3) / bs);
    if (to > done) {
      g.schedule(p, song, done, to, at, done === p.from, p.end);
      done = to;
    }
    onProgress?.(Math.min(1, t / sec));
  };
  feed(0);
  for (let t = W; t < sec; t += W)
    oc.suspend(t).then(() => {
      feed(t);
      oc.resume();
    });
  const out = await oc.startRendering();
  for (let i = 0, last = -1; i < 60 && M.length !== last; i++) {
    last = M.length;
    await new Promise((r) => setTimeout(r, 100));
  }
  return { out, meters: M, sec };
}
