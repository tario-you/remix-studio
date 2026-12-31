// The beat side of a Douyin DJ version: drums, off-beat bass, risers. Everything here is made in code.
// The numbers come from measuring 58 DJ versions of love songs: 48 have a kick on every beat.
const SR = 44100;
const noise = (seed) => () => {
  seed = (seed + 0x6d2b79f5) | 0;
  let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
  t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
  return ((t ^ (t >>> 14)) >>> 0) / 2147483648 - 1;
};
// one filter, run once over a finished sound. kind: low, high, band, peak
const pass = (x, kind, f, q = 0.707, gain = 0) => {
  const w = (2 * Math.PI * f) / SR,
    c = Math.cos(w),
    a = Math.sin(w) / (2 * q),
    A = 10 ** (gain / 40),
    [b0, b1, b2, a0, a1, a2] = {
      low: [(1 - c) / 2, 1 - c, (1 - c) / 2, 1 + a, -2 * c, 1 - a],
      high: [(1 + c) / 2, -1 - c, (1 + c) / 2, 1 + a, -2 * c, 1 - a],
      band: [a, 0, -a, 1 + a, -2 * c, 1 - a],
      peak: [1 + a * A, -2 * c, 1 - a * A, 1 + a / A, -2 * c, 1 - a / A],
    }[kind],
    y = new Float32Array(x.length);
  let x1 = 0,
    x2 = 0,
    y1 = 0,
    y2 = 0;
  for (let i = 0; i < x.length; i++) {
    const v = (b0 * x[i] + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2) / a0;
    x2 = x1;
    x1 = x[i];
    y2 = y1;
    y1 = v;
    y[i] = v;
  }
  return y;
};
const gen = (sec, f) => Float32Array.from({ length: Math.round(sec * SR) }, (_, i) => f(i / SR, i));
// a line through measured points: [[ms or s, value], ...]
const through = (pts, t) => {
  if (t <= pts[0][0]) return pts[0][1];
  for (let i = 1; i < pts.length; i++)
    if (t <= pts[i][0]) {
      const [a, u] = pts[i - 1],
        [b, v] = pts[i];
      return u + ((v - u) * (t - a)) / (b - a);
    }
  return pts.at(-1)[1];
};
const level = (x, peak) => {
  let m = 1e-9;
  for (const v of x) m = Math.max(m, Math.abs(v));
  return x.map((v) => (v * peak) / m);
};
const mix = (...l) => l[0].map((_, i) => l.reduce((s, x) => s + (x[i] || 0), 0));
const fade = (x, sec = 0.01) => x.map((v, i) => v * Math.min(1, (x.length - i) / (sec * SR)));

// the kick: the same slide in all 47 songs it could be read in, 210 Hz down to 44, held level for half a beat, then cut
const SLIDE = [
  [0, 214],
  [8, 200],
  [12, 176],
  [16, 153],
  [20, 131],
  [25, 95],
  [30, 86],
  [40, 73],
  [50, 66],
  [60, 62],
  [80, 53],
  [100, 48.5],
  [130, 46.5],
  [190, 45],
  [600, 44],
];
const kick = ({ top = 1, click = 0.6, drop = 9, sec = 0.6, drive = 1.15 }) => {
  const n = noise(3);
  let ph = 0;
  const body = gen(sec, (t) => {
      ph += (2 * Math.PI * (44 + (through(SLIDE, t * 1000) - 44) * top)) / SR;
      return Math.tanh(Math.sin(ph) * drive) * 10 ** ((-drop * Math.max(0, t - 0.06)) / 20) * Math.min(1, t * 900);
    }),
    tick = pass(
      pass(
        gen(sec, (t) => n() * Math.exp(-t * 190) * Math.min(1, t * 4000)),
        'high',
        900,
      ),
      'low',
      7500,
    );
  return fade(mix(body, tick.map((v) => v * click)), 0.03);
};
// the clap: a few hands a hair apart, bright and even from 1 to 8 kHz, gone after about an eighth of a second
const clap = ({ hands = [0, 0.009, 0.019], slow = 17, high = 0, body = 0.4, sec = 0.42 }) => {
  const n = noise(11),
    raw = gen(sec, (t) => {
      let e = 0;
      for (const h of hands) if (t >= h) e = Math.max(e, Math.exp(-(t - h) * 150));
      const last = hands.at(-1);
      if (t >= last) e = Math.max(e, 0.72 * Math.exp(-(t - last) * slow));
      return n() * e * Math.min(1, t * 2500);
    });
  let x = pass(pass(raw, 'high', 400, 0.45), 'low', 9500 + high, 0.6);
  x = pass(x, 'peak', 3900, 0.55, 5.5);
  const low = pass(raw, 'band', 900, 0.4);
  return fade(mix(level(x, 1), level(low, body)), 0.03);
};
const hat = ({ slow, lo = 6400, sec = 0.4, air = 0 }) => {
  const n = noise(23),
    m = [5123, 6211, 7393, 8467, 9871, 11213], // a little metal in the rush
    x = gen(sec, (t) => {
      let s = n();
      for (const f of m) s += 0.16 * Math.sign(Math.sin(2 * Math.PI * f * t));
      return s * (0.2 * Math.exp(-t * 60) + 0.8 * Math.exp(-t * slow)) * Math.min(1, t * (air ? 60 : 900));
    });
  return fade(pass(pass(x, 'high', lo, 0.8), 'low', 11500, 0.6), 0.03);
};
const shaker = () => {
  const n = noise(31);
  return fade(
    pass(
      pass(
        gen(0.16, (t) => n() * Math.sin(Math.PI * Math.min(1, t / 0.1)) ** 1.6),
        'high',
        5200,
      ),
      'low',
      10500,
    ),
  );
};
const rim = () => {
  const n = noise(41);
  return pass(
    gen(0.12, (t) => (Math.sin(2 * Math.PI * 1720 * t) + 0.6 * Math.sin(2 * Math.PI * 820 * t) + 0.25 * n()) * Math.exp(-t * 75)),
    'high',
    420,
  );
};
const snare = () => {
  const n = noise(47),
    rush = pass(
      pass(
        gen(0.4, (t) => n() * Math.exp(-t * 19) * Math.min(1, t * 1500)),
        'high',
        1100,
      ),
      'low',
      8000,
    ),
    skin = gen(0.4, (t) => Math.sin(2 * Math.PI * (178 + 60 * Math.exp(-t * 60)) * t) * Math.exp(-t * 24) * Math.min(1, t * 900));
  return fade(mix(level(rush, 1), level(skin, 0.7)), 0.03);
};
const thud = () => {
  const n = noise(53);
  let ph = 0;
  const low = gen(1.9, (t) => {
      ph += (2 * Math.PI * (38 + 34 * Math.exp(-t * 12))) / SR;
      return Math.sin(ph) * Math.exp(-t * 3.2) * Math.min(1, t * 160);
    }),
    air = pass(
      pass(
        gen(1.9, (t) => n() * Math.exp(-t * 3.6) * Math.min(1, t * 90)),
        'low',
        2600,
      ),
      'high',
      180,
    );
  return fade(mix(level(low, 1), level(air, 0.32)), 0.25);
};

// step sounds, by the name a pattern's row uses. hold: cut after this much of a beat. dips: the music ducks under it
export const STEP = {
  'tk-kick': { name: 'Kick', make: () => kick({}), peak: 0.9, hold: 0.45, dips: true },
  'tk-deep': { name: 'Deep kick', make: () => kick({ top: 0.55, click: 0.1, drive: 0.7 }), peak: 0.9, hold: 0.45, dips: true },
  'tk-short': { name: 'Short kick', make: () => kick({ drop: 140, click: 0.4 }), peak: 0.88, hold: 0.4, dips: true },
  'tk-clap': { name: 'Clap', make: () => clap({}), peak: 0.62 },
  'tk-snap': {
    name: 'Snap',
    make: () => clap({ hands: [0, 0.012], slow: 34, body: 0.12, high: 1500 }),
    peak: 0.5,
  },
  'tk-snare': { name: 'Snare', make: snare, peak: 0.55 },
  'tk-rim': { name: 'Rim', make: rim, peak: 0.34 },
  'tk-open': { name: 'Open hat', make: () => hat({ slow: 23 }), peak: 0.26 },
  'tk-hat': { name: 'Hat', make: () => hat({ slow: 75, sec: 0.12 }), peak: 0.2 },
  'tk-shake': { name: 'Shaker', make: shaker, peak: 0.16 },
};
export const stepName = (k) => STEP[k]?.name || k[0].toUpperCase() + k.slice(1);
export const beatKit = (buf) => ({
  ...Object.fromEntries(
    Object.entries(STEP)
      .filter(([, s]) => s.make)
      .map(([k, s]) => [k, buf([level(s.make(), s.peak)])]),
  ),
  'tk-thud': buf([level(thud(), 0.9)]),
});
// recordings on this computer that a project's step patterns use
export const beatFiles = (p) =>
  p.tracks.tk?.hide === false
    ? [...new Set(p.clips.filter((c) => c.tr === 'tk').flatMap((c) => p.pats[c.pat]?.kit || []))].filter((k) => STEP[k]?.file)
    : [];

// the bass: nearly a pure tone with a strong octave on top, as measured, flat until it is let go
const HARM = [-2.7, -2.1, -14.9, -20.1, -23.8, -27.9, -30.6, -31.6].map((v) => 10 ** (v / 20));
const waves = new WeakMap();
export function bounceNote(ctx, f, t, d, v) {
  if (!waves.has(ctx))
    waves.set(ctx, ctx.createPeriodicWave(new Float32Array(9), Float32Array.from([0, ...HARM]), { disableNormalization: true }));
  const o = new OscillatorNode(ctx, { frequency: f, periodicWave: waves.get(ctx) }),
    g = new GainNode(ctx, { gain: 0 }),
    end = t + Math.max(0.05, d - 0.02);
  g.gain.setValueAtTime(0, t);
  g.gain.linearRampToValueAtTime(v * 0.5, t + 0.009);
  g.gain.setTargetAtTime(v * 0.42, t + 0.02, 0.2);
  g.gain.setTargetAtTime(0, end, 0.016);
  o.connect(g);
  o.start(t);
  o.stop(end + 0.15);
  return { o, g };
}

// rushing air. up: climbs 20 dB to the clip's end. down: falls away. thud: a soft low hit
export const AIR = { 'air-up': 'Riser', 'air-down': 'Down-sweep', thud: 'Soft hit' };
export function airNodes(ctx, A, k, t0, t1, done) {
  const n = new AudioBufferSourceNode(ctx, { buffer: k.fx === 'thud' ? A.kit['tk-thud'] : A.noise, loop: k.fx !== 'thud' }),
    g = new GainNode(ctx, { gain: 0 }),
    v = 10 ** ((k.gain || 0) / 20);
  if (k.fx === 'thud') {
    g.gain.value = v;
    n.connect(g);
    n.start(t0, done * (t1 - t0) / Math.max(1e-3, 1 - done));
    n.stop(Math.max(t1, t0 + 0.1) + 1);
    return { n, g };
  }
  const up = k.fx === 'air-up',
    lp = new BiquadFilterNode(ctx, { type: 'lowpass', Q: 0.8 }),
    hp = new BiquadFilterNode(ctx, { type: 'highpass', Q: 0.5 }),
    at = (x) => (up ? 10 ** ((-22 * (1 - x)) / 20) : 10 ** ((-34 * x) / 20)) * 0.75 * v,
    hz = (x) => (up ? 900 * 11 ** x : 9500 * 0.07 ** x);
  g.gain.setValueAtTime(at(done), t0);
  g.gain.exponentialRampToValueAtTime(at(1), t1);
  g.gain.setTargetAtTime(0, t1, up ? 0.012 : 0.04);
  lp.frequency.setValueAtTime(hz(done), t0);
  lp.frequency.exponentialRampToValueAtTime(hz(1), t1);
  hp.frequency.setValueAtTime(up ? 250 + 900 * done : 350, t0);
  if (up) hp.frequency.linearRampToValueAtTime(1150, t1);
  n.connect(hp).connect(lp).connect(g);
  n.start(t0);
  n.stop(t1 + 0.3);
  return { n, g };
}

// a beat is one bar of four kicks in sixteen steps. bass: [step, steps long, half steps from the chord's root, loudness]
const on = (l, v = 0.85) => Array.from({ length: 16 }, (_, i) => (l.includes(i) ? v : 0));
const FOUR = [0, 4, 8, 12],
  BACK = [4, 12],
  OFF = [2, 6, 10, 14],
  BOUNCE = [
    [0, 4.3, 0, 0.8],
    [6, 3.2, 0, 0.85],
    [10, 2.7, 0, 0.8],
  ];
export const BEATS = [
  {
    id: 'bounce',
    name: 'Bounce',
    zh: '弹跳',
    of: 15,
    why: 'Bass on 1, then between beats, then a gap. Open hat between kicks.',
    rows: { 'tk-kick': on(FOUR), 'tk-clap': on(BACK, 0.8), 'tk-open': on(OFF, 0.8) },
    bass: BOUNCE,
  },
  {
    id: 'soft',
    name: 'Soft bounce',
    zh: '弹跳 氛围',
    of: 11,
    why: 'The same bass, no hat. Quieter and darker.',
    rows: { 'tk-kick': on(FOUR, 0.8), 'tk-clap': on(BACK, 0.7) },
    bass: BOUNCE,
  },
  {
    id: 'steady',
    name: 'Steady bass',
    zh: '慢摇',
    of: 9,
    why: 'A short bass note on every half beat.',
    rows: { 'tk-kick': on(FOUR), 'tk-clap': on(BACK, 0.75), 'tk-open': on(OFF, 0.65) },
    bass: [0, 2, 4, 6, 8, 10, 12, 14].map((s) => [s, 1.5, 0, s % 4 ? 0.85 : 0.6]),
  },
  {
    id: 'kick',
    name: 'Kick and clap',
    zh: '底鼓 拍手',
    of: 9,
    why: "No new bass. The song's own bass stays.",
    rows: { 'tk-kick': on(FOUR, 0.8), 'tk-clap': on(BACK, 0.7) },
  },
  {
    id: 'offbeat',
    name: 'Off-beat bass',
    zh: '反拍',
    of: 4,
    why: 'Kick, bass, kick, bass. Never together.',
    rows: { 'tk-kick': on(FOUR), 'tk-clap': on(BACK, 0.75), 'tk-open': on(OFF, 0.7) },
    bass: OFF.map((s) => [s, 1.9, 0, 0.85]),
  },
];
export const KINDS = [
  ['', 'All'],
  ['beat', 'Beats'],
  ['kick', 'Kicks'],
  ['clap', 'Claps'],
  ['hat', 'Hats'],
  ['bass', 'Bass'],
  ['air', 'Risers'],
  ['voice', 'Voice'],
];
// single sounds. steps: where it usually lands
export const SINGLES = [
  { id: 'tk-kick', kind: 'kick', zh: '底鼓', name: 'DJ kick', why: 'Low and round. Stops after half a beat.', steps: FOUR },
  { id: 'tk-deep', kind: 'kick', zh: '底鼓 闷', name: 'Deep kick', why: 'The same with no knock. The softest one.', steps: FOUR },
  { id: 'tk-short', kind: 'kick', zh: '底鼓 短', name: 'Short kick', why: 'A quick, light thump.', steps: FOUR },
  { id: 'tk-clap', kind: 'clap', zh: '拍手', name: 'Clap', why: 'Bright and short, on 2 and 4.', steps: BACK },
  { id: 'tk-snap', kind: 'clap', zh: '响指', name: 'Finger snap', why: 'Lighter than a clap.', steps: BACK },
  { id: 'tk-snare', kind: 'clap', zh: '军鼓', name: 'Soft snare', why: 'Fuller than a clap.', steps: BACK },
  { id: 'tk-rim', kind: 'clap', zh: '边击', name: 'Rim click', why: 'A small wooden tick.', steps: BACK },
  { id: 'tk-open', kind: 'hat', zh: '开镲', name: 'Open hat', why: 'A short tss between kicks.', steps: OFF },
  { id: 'tk-hat', kind: 'hat', zh: '闭镲', name: 'Closed hat', why: 'A tiny tick between kicks.', steps: OFF },
  {
    id: 'tk-shake',
    kind: 'hat',
    zh: '沙锤',
    name: 'Light shaker',
    why: 'Soft sand, four to a beat.',
    steps: Array.from({ length: 16 }, (_, i) => i),
  },
  { id: 'bassline', kind: 'bass', zh: '弹跳贝斯', name: 'Bounce bass', why: 'Warm and round, follows the chords.', bass: BOUNCE },
  {
    id: 'offbass',
    kind: 'bass',
    zh: '反拍贝斯',
    name: 'Off-beat bass',
    why: 'The same bass, only between kicks.',
    bass: OFF.map((s) => [s, 1.9, 0, 0.85]),
  },
  { id: 'up4', kind: 'air', zh: '白噪 上升', name: 'Riser, 4 beats', why: 'Rushing air that ends at the playhead.', fx: 'air-up', beats: 4 },
  { id: 'up8', kind: 'air', zh: '白噪 上升', name: 'Riser, 8 beats', why: 'The long one. Ends at the playhead.', fx: 'air-up', beats: 8 },
  { id: 'down', kind: 'air', zh: '白噪 下降', name: 'Down-sweep', why: 'Air falling away.', fx: 'air-down', beats: 4 },
  { id: 'thud', kind: 'air', zh: '冲击', name: 'Soft hit', why: 'One low, soft boom.', fx: 'thud', beats: 4 },
  {
    id: 'chop',
    kind: 'voice',
    zh: '人声切片',
    name: 'High voice chop',
    why: "The song's own singer, cut short and pitched up.",
    chop: [
      [0, 2, 7, 0.8],
      [3, 2, 7, 0.6],
      [6, 2, 12, 0.8],
      [10, 2, 7, 0.7],
      [12, 3, 3, 0.7],
    ],
  },
];
// kicks per bar of the project: a slowed song has eight, so the kick stays near the 105 to 135 a minute it has in DJ versions
export const kicks = (p) => (Math.abs(Math.log2((p.bpm * 2) / 122)) < Math.abs(Math.log2(p.bpm / 122)) ? 8 : 4);
