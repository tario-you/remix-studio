import { linked, AS_NOTES } from './engine.js';
import { SLOTS } from './keys.js';
// Turns a prepared song into a layered, slowed project. build(song, vocalPeaks, plan?) -> project
const seqId = () => {
  let n = 0;
  return () => `c${++n}`;
};
export function gap(song, pk, bar, lo, hi) {
  // last quiet moment before the voice comes in near `bar`
  const f = (b) => Math.round((song.t0 + (b * 240) / song.bpm) * 100),
    a = f(bar + lo),
    z = f(bar + hi),
    w = (i) => {
      let m = 0;
      for (let k = -5; k <= 5; k++) m = Math.max(m, pk[i + k] || 0);
      return m;
    };
  let best = 1e9,
    at = f(bar);
  for (let i = a; i < z; i++) {
    const v = Math.max(4, w(i));
    if (v <= best) {
      best = v;
      at = i;
    }
  }
  return best > 60 ? null : ((at / 100 - song.t0) * song.bpm) / 240;
}
export function autoPlan(song) {
  const E = song.energy,
    vo = E.vocals,
    L = 8,
    mean = (a, s, n) => a.slice(s, s + n).reduce((x, y) => x + y, 0) / n,
    loud = (s) => mean(E.drums, s, L) + mean(E.bass, s, L) * 0.5;
  // with nobody singing there is no chorus to go by: the loudest stretch is the best part
  const all = (s) => Object.values(E).reduce((t, e) => t + e.slice(s, s + L).reduce((x, y) => x + 10 ** (y / 10), 0), 0),
    sung = vo.filter((v) => v > -36).length > song.bars * 0.08;
  let top = 0;
  for (let i = 1; i + L <= song.bars && !sung; i++) if (all(i) > all(top)) top = i;
  const hs = (sung ? song.hook : [top]).filter((h) => h + L <= song.bars),
    H = hs.reduce((a, b) => (loud(b) > loud(a) ? b : a), hs[0] ?? 0),
    last = hs.at(-1) ?? H;
  let q = null;
  for (let i = 4; i < song.bars - 8; i++) {
    const v = mean(vo, i, 4);
    if (v < -40 && (!q || mean(E.other, i, 4) > q[1])) q = [i, mean(E.other, i, 4)];
  }
  const S = [{ name: 'Hook', kind: 'hook', src: H, len: L }];
  if (q) S.push({ name: 'Breather', kind: 'breather', src: q[0], len: 4 });
  const pre = Math.max(0, last - 8);
  S.push(
    { name: 'Bridge', kind: 'bridge', src: pre, len: last - pre },
    { name: 'Last hook', kind: 'last', src: last, len: Math.min(L, song.bars - last) },
  );
  const o = last + L;
  if (o + 2 < song.bars) S.push({ name: 'Outro', kind: 'outro', src: o, len: Math.min(4, song.bars - o) });
  return S.filter((s) => s.len > 0);
}
const LOUD = { piano: 18, guitar: 12, other: 21, bass: 23 }; // dB from a real part's level to the same level as notes
export function build(song, pk, plan = autoPlan(song)) {
  const id = seqId(),
    clips = [],
    pats = {},
    E = song.energy,
    sec = [],
    fl = [];
  let at = 1;
  const add = (tr, a, len, o = {}) => {
    const l = clips.filter((c) => c.tr === tr).at(-1);
    if (
      l &&
      o.src != null &&
      l.src != null &&
      !l.rev &&
      !o.rev &&
      !o.pat &&
      !l.fo &&
      !o.fi &&
      Math.abs(l.at + l.len - a) < 1e-6 &&
      Math.abs(l.src + l.len - o.src) < 1e-6
    ) {
      l.len += len;
      if (o.fo) l.fo = o.fo;
      return l;
    }
    const c = { id: id(), tr, at: a, len, ...o };
    clips.push(c);
    return c;
  };
  const near = (pc, c) => {
    let m = c - 6 + ((((pc - c + 6) % 12) + 12) % 12);
    return m;
  };
  const progression = (src, len) => {
    const o = [];
    for (let i = 0; i < len * 2; i++) {
      const c = song.chords[src * 2 + i];
      if (!c) break;
      const l = o.at(-1);
      if (l && l.r === c[0] && l.q === c[1] && i % 2) l.d += 0.5;
      else o.push({ t: i / 2, d: 0.5, r: c[0], q: c[1] });
    }
    return o;
  };
  const tones = (c) => (c.q === 'm' ? [0, 3, 7, 10] : [0, 4, 7, 14]).map((x) => c.r + x);
  const tie = (l) => {
    // a note both chords share is held through, not struck again
    for (let i = l.length - 1; i >= 0; i--) {
      const n = l[i],
        b = l.find((x) => x !== n && x[2] === n[2] && Math.abs(x[0] + x[1] - n[0]) < 1e-6);
      if (b) ((b[1] += n[1]), l.splice(i, 1));
    }
  };
  const pat = (tr, name, src, len) => {
    const notes = [];
    for (const c of progression(src, len)) {
      const [r, t3, t5, x] = tones(c);
      if (tr === 'pad')
        for (const [m, v] of [
          [near(r, 48), 0.7],
          [near(t5, 57), 0.6],
          [near(t3, 62), 0.62],
          [near(x, 67), 0.4],
        ])
          notes.push([c.t, c.d, m, v]);
      else if (tr === 'hold')
        for (const [m, v] of [
          [near(r, 48), 0.7],
          [near(t5, 55), 0.6],
          [near(t3, 60), 0.6],
          [near(r, 67), 0.4],
        ])
          notes.push([c.t, c.d, m, v]);
      else if (tr === 'strings')
        for (const [m, v] of [
          [near(r, 43), 0.8],
          [near(t5, 55), 0.6],
          [near(t3, 64), 0.65],
          [near(r, 72), 0.45],
        ])
          notes.push([c.t, c.d, m, v]);
      else if (tr === 'zither') {
        const q = [near(r, 60), near(t5, 67), near(r, 72), near(t3, 76)];
        [
          [0, 0, 0.9],
          [2, 1, 0.6],
          [4, 2, 0.75],
          [6, 3, 0.8],
          [8, 2, 0.85],
          [11, 1, 0.55],
          [12, 3, 0.7],
        ].forEach(([st, w, v]) => st / 16 < c.d && notes.push([c.t + st / 16, 0.25, q[w], v]));
      } else if (tr === 'sub') {
        const m = near(r, 34);
        if (c.d < 1 || name === 'Breather') notes.push([c.t, c.d * 0.94, m, 0.85]);
        else notes.push([c.t, 0.62, m, 0.85], [c.t + 0.6875, 0.28, m, 0.6]);
      } else if (tr === 'saw')
        for (const [m, v] of [
          [near(r, 55), 0.7],
          [near(t5, 62), 0.7],
          [near(t3, 66), 0.75],
          [near(r, 72), 0.55],
        ])
          notes.push([c.t, c.d, m, v]);
      else if (tr === 'pluck') {
        const q = [near(r, 64), near(t5, 69), near(t3, 74), near(r, 77)],
          o = [0, 1, 2, 3, 1, 2, 3, 2],
          v = [0.9, 0.45, 0.6, 0.75, 0.4, 0.65, 0.5, 0.35];
        for (let i = 0; i < c.d * 16; i++) notes.push([c.t + i / 16, 0.0625, q[o[i % 8]], v[i % 8]]);
      } else if (tr === 'chops') {
        const z = song.chop?.midi ?? 64,
          q = [near(t5, z), near(t3, z), near(r, z)];
        for (const [st, l, w, v] of c.d === 1
          ? [
              [0, 3, 0, 0.9],
              [3, 3, 1, 0.7],
              [6, 2, 0, 0.8],
              [8, 3, 2, 0.85],
              [11, 1, 1, 0.5],
              [12, 4, 0, 0.75],
            ]
          : [
              [0, 3, 0, 0.9],
              [3, 3, 1, 0.7],
              [6, 2, 2, 0.8],
            ])
          notes.push([c.t + st / 16, l / 16, q[w], v]);
      } else {
        const up = [near(r, 72), near(t5, 77), near(t3, 81), near(x, 84), near(t3, 81), near(t5, 77), near(x, 84), near(t3, 88)],
          v = [0.85, 0.4, 0.6, 0.72, 0.35, 0.5, 0.62, 0.3];
        for (let i = 0; i < c.d * 8; i++) if (i % 2 === 0) notes.push([c.t + i / 8, 0.125, up[i % 8], v[i % 8]]);
      }
    }
    if (tr === 'hold' || tr === 'strings') tie(notes);
    const k = `${tr}-${name}`.toLowerCase().replace(/\s+/g, '-');
    pats[k] = { name: `${name}`, tr, kind: 'notes', len, notes };
    return k;
  };
  const S16 = (s) => [...s].map((c) => (c === '-' ? 0 : +c / 9));
  pats['beat-soft'] = {
    name: 'Soft',
    tr: 'kit',
    kind: 'steps',
    len: 1,
    rows: {
      kick: S16('9-------7--6----'),
      snare: S16('----------------'),
      snap: S16('----8-------8---'),
      hat: S16('----------------'),
      shaker: S16('----------------'),
    },
  };
  pats['beat-full'] = {
    name: 'Full',
    tr: 'kit',
    kind: 'steps',
    len: 1,
    rows: {
      kick: S16('9-------7--7----'),
      snare: S16('----8-------8--2'),
      snap: S16('----5-------6---'),
      hat: S16('5-3-5-3-5-3-5-32'),
      shaker: S16('----------------'),
    },
  };
  pats['beat-dj'] = {
    name: 'DJ kick',
    tr: 'kit',
    kind: 'steps',
    len: 1,
    rows: {
      kick: S16('9-9-9-9-9-9-9-9-'),
      snare: S16('----------------'),
      snap: S16('--5---5---5---5-'),
      hat: S16('-5-5-5-5-5-5-5-5'),
      shaker: S16('----------------'),
    },
  };
  pats['beat-snaps'] = {
    name: 'Snaps',
    tr: 'kit',
    kind: 'steps',
    len: 1,
    rows: {
      kick: S16('6---------------'),
      snare: S16('----------------'),
      snap: S16('----6-------7---'),
      hat: S16('----------------'),
      shaker: S16('----------------'),
    },
  };
  // as loud as the real part is in this song
  const part = (st) => {
    const e = E[st].filter((v) => v > -36);
    return e.length ? Math.max(-24, Math.min(6, Math.round(e.reduce((a, v) => a + v, 0) / e.length + LOUD[st]))) : -6;
  };
  let from = 1;
  const total = plan.reduce((a, s) => a + s.len, 0) + 1;
  plan.forEach((s, i) => {
    const nx = plan[i + 1],
      pv = plan[i - 1],
      joined = nx && Math.abs(s.src + s.len - nx.src) < 1e-6,
      was = pv && Math.abs(pv.src + pv.len - s.src) < 1e-6,
      off = at - s.src,
      band = s.band ?? s.src, // the bars the instruments and chords come from, when the voice is laid over another part
      h = Math.floor(s.len / 2),
      b = at;
    sec.push({ at: b, name: s.name });
    if (s.kind === 'rest') {
      at += s.len;
      return;
    }
    const sings = E.vocals.slice(s.src, s.src + s.len).some((v) => v > -30);
    if (sings && s.kind !== 'breather' && s.kind !== 'outro') {
      const a = was ? s.src : (gap(song, pk, s.src, -0.6, 0.25) ?? s.src),
        z =
          s.until ??
          (joined && nx.kind !== 'outro' ? s.src + s.len : (gap(song, pk, s.src + s.len, -0.6, 0.25) ?? s.src + s.len));
      add('vocals', a + off, z - a, {
        src: a,
        ...(was ? {} : { fi: 0.015 }),
        ...(joined && nx.kind !== 'outro' && !s.until ? {} : { fo: 0.05 }),
      });
      if (song.stems.includes('air')) add('air', a + off, z - a, { src: a, ...(was ? {} : { fi: 0.015 }), fo: 0.05 });
      if (s.kind === 'hook' || s.kind === 'last') add('harmony', a + off, z - a, { src: a, fi: 0.015, fo: 0.05 });
      if (!i) from = Math.min(1, a + off);
    }
    for (const st of ['piano', 'guitar', 'other', 'bass']) {
      if (s.kind === 'breather' && st !== 'other' && st !== 'piano') continue;
      const e = E[st].slice(band, band + s.len);
      let x = e.findIndex((v) => v > -36),
        y = e.length;
      if (x < 0) continue;
      while (e[y - 1] <= -36) y--;
      add(st, b + x, y - x, {
        src: band + x,
        ...(s.kind === 'breather' ? { fo: 0.25 } : {}),
        ...(s.level ? { gain: s.level } : {}),
        ...(s.kind === 'outro' ? { fo: Math.min(3, s.len) } : {}),
      });
    }
    for (const [st, tr] of Object.entries(AS_NOTES)) {
      // the same part as notes
      const l = (song.notes?.[st] || [])
        .filter((n) => n[0] >= band - 1e-6 && n[0] < band + s.len - 1e-6)
        .map(([t, d, m, v]) => [t - band, Math.min(d, band + s.len - t), m, v]);
      if (l.length < 3 || (s.kind === 'breather' && st !== 'other' && st !== 'piano')) continue;
      const k = `${tr}-${s.name}`.toLowerCase().replace(/\s+/g, '-');
      pats[k] = { name: s.name, tr, kind: 'notes', len: s.len, notes: l };
      add(tr, b, s.len, {
        pat: k,
        src: 0,
        real: true, // plays the recording until one of its notes is edited
        band,
        gain: part(st),
        ...(s.kind === 'outro' ? { fo: Math.min(3, s.len) } : {}),
      });
    }
    const drop = Math.max(0, s.kind === 'hook' ? 0 : E.drums.slice(s.src, s.src + s.len).findIndex((v) => v > -24.5)),
      syn = (tr, o = 0, n = s.len - o, x = {}) => {
        if (n > 0) add(tr, b + o, n, { pat: pat(tr, s.name, band, s.len), src: o, ...x });
      },
      K = s.kind,
      mid = K === 'last' ? drop + Math.floor((s.len - drop) / 2) : h;
    if (K !== 'breather' && K !== 'outro' && K !== 'bridge') add('drums', b + drop, s.len - drop, { src: s.src + drop });
    if (K === 'hook') {
      add('kit', b, h, { pat: 'beat-soft' });
      add('kit', b + h, s.len - h, { pat: 'beat-full' });
    }
    if (K === 'bridge') add('kit', b + h, s.len - h, { pat: 'beat-snaps' });
    if (K === 'build' || K === 'last') add('kit', b + drop, s.len - drop, { pat: 'beat-full' });
    const end = K === 'outro' ? { fo: Math.min(3, s.len) } : {};
    syn('hold', 0, undefined, end);
    syn('strings', 0, undefined, end);
    if (K !== 'breather') syn('zither', K === 'last' ? 0 : h, undefined, end);
    if (K === 'bridge') syn('pad', h, undefined, { fi: 1 });
    else syn('pad');
    if (K === 'hook') {
      syn('sub', h);
      syn('pluck', 0, h, { gain: -4 });
      syn('pluck', h);
      syn('saw', h, undefined, { gain: -3 });
    }
    if (K === 'breather') {
      syn('chops');
      syn('bells');
    }
    if (K === 'bridge') {
      syn('sub', h);
      syn('pluck', s.len - 2, 2, { gain: -5, fi: 1 });
    }
    if (K === 'build') {
      syn('sub');
      syn('pluck');
      syn('saw', h, undefined, { gain: -4 });
    }
    if (K === 'last') {
      syn('sub', drop);
      syn('pluck', drop);
      syn('saw', drop);
      syn('chops', mid, undefined, { gain: -3 });
      syn('bells');
    }
    if (K === 'outro') {
      syn('bells');
      syn('chops', 0, Math.min(3, s.len), { gain: -4, fo: 3 });
    }
    if (K === 'last') {
      const a = gap(song, pk, s.src, -0.6, 0.25) ?? s.src,
        l = 0.95;
      add('ghost', a + off - l, l, { src: a, rev: 1, fi: 0.8, fo: 0.02, gain: 2 });
    }
    const root = (x) => near(song.chords[Math.min(song.chords.length - 1, Math.round(x * 2))]?.[0] ?? 0, 64),
      up = (x, l) => {
        if (x - l >= 1) {
          add('fx', x - l, l, { fx: 'riser', note: root(x - off) });
          add('fx', x, 1, { fx: 'hit' });
        }
      };
    if (K === 'build') up(b, 1);
    if (K === 'last') up(b + drop, 2);
    if (s.kind === 'hook' && !i) fl.push([0, 0.97]);
    if (s.kind === 'breather') fl.push([b, 0.97], [b + s.len / 2, 0.8], [b + s.len, 0.97]);
    if (s.kind === 'outro') fl.push([b, 0.95], [b + s.len, 0.5]);
    at += s.len;
  });
  add('vinyl', from, total - from, { fi: 0.1, fo: 2 });
  // starts clean: voice, the song's own instruments, a pad, bells and a smooth bass. The rest waits, switched off, in Sounds.
  const tr = (vol, rev, dly, lp, hp, pan = 0, hide = false) => ({ vol, pan, rev, dly, lp, hp, mute: hide, solo: false, hide });
  return {
    v: 2,
    title: `${song.title} · slowed`,
    bpm: Math.round(song.bpm * 0.75),
    key: 0,
    voice: 0,
    swing: 0.35,
    pump: 0,
    from,
    end: total,
    sections: sec,
    clips,
    pats,
    filter: fl.length ? fl : [[0, 0.97]],
    loop: { on: false, a: 1, b: 9 },
    tracks: {
      vocals: tr(0, 0.3, 0.06, 0.97, 130),
      air: tr(0, 0, 0, 1, 130, 0, true),
      harmony: tr(-7, 0.3, 0, 0.9, 200, 0.25, true),
      ghost: tr(-6, 0.6, 0.2, 0.75, 320, 0, true),
      chops: tr(-8, 0.45, 0.4, 0.85, 260, 0, true),
      keys: tr(0, 0, 0, 1, 0, 0, true),
      gtr: tr(0, 0, 0, 1, 0, 0, true),
      oth: tr(0, 0, 0, 1, 0, 0, true),
      ebass: tr(0, 0, 0, 1, 0, 0, true),
      piano: tr(0, 0.25, 0, 0.92, 45),
      guitar: tr(-6, 0.25, 0, 0.87, 140, 0.18),
      other: tr(-9, 0.25, 0, 0.86, 150),
      bass: tr(-13, 0, 0, 0.66, 130),
      drums: tr(-5, 0.05, 0, 1, 0, 0, true),
      line: tr(-8, 0.3, 0, 0.8, 40, 0, true),
      hold: tr(-9, 0.12, 0, 0.72, 90, 0, true),
      strings: tr(-4, 0.3, 0, 0.93, 60, 0, true),
      zither: tr(-9, 0.3, 0.1, 0.95, 120, 0.15, true),
      pad: tr(-9, 0.3, 0, 0.46, 170),
      saw: tr(-1, 0.3, 0.08, 0.76, 170, 0, true),
      pluck: tr(-3, 0.3, 0.35, 0.86, 220, 0, true),
      bells: tr(-12, 0.4, 0.15, 0.78, 250, 0.1),
      sub: tr(-11, 0, 0, 0.45, 26),
      kit: tr(-7, 0.12, 0, 0.88, 25, 0, true),
      tk: tr(-8, 0, 0, 1, 0, 0, true),
      bounce: tr(-10.5, 0, 0, 1, 0, 0, true),
      hichop: tr(-10, 0, 0, 0.95, 300, 0, true),
      fx: tr(-10, 0.25, 0, 0.9, 30, 0, true),
      vinyl: tr(0, 0, 0, 0.9, 60, 0, true),
      shout: tr(0, 0, 0, 1, 80, 0, true),
      ...Object.fromEntries(SLOTS.map((k) => [k, tr(0, 0, 0, 1, 30, 0, true)])),
    },
    master: { vol: -2, room: 0.33, warm: 0.15, thin: 0, wobble: 0.12, echo: 0.67, grit: 0, crush: 0 },
  };
}

// places to start from. `plans` is the song's own plan.json, when it has one
export const FEELS = [
  { id: 'real', name: 'The real song, slowed', why: 'Its own music, no drums. Edit a note and an instrument plays that part.' },
  { id: 'one', name: 'Voice + one low note', why: 'Just the voice, slowed, over one soft held note at a time.' },
  { id: 'dj', name: 'DJ style, no drums', why: 'Held synth, strings and bass that dip on each beat.' },
  { id: 'kick', name: 'DJ style with the kick', why: 'The same, plus the kick Douyin remixes use.' },
];
// risers, falls and hits go where one part turns into the next
export const FX = { rise: 3.967, whoosh: 1.17, sweep: 2.428, fall: 0, impact: 0 }; // seconds from the start of the sound to its peak
export function putFx(p, name, on, gain = 0) {
  const names = name === 'riser' ? ['riser', 'hit'] : [name],
    bs = 240 / p.bpm;
  p.clips = p.clips.filter((c) => !names.includes(c.fx));
  if (on)
    p.sections.forEach((s, i) => {
      if (!i || !/hook|bridge|build/i.test(s.name)) return;
      if (name === 'riser') {
        const n = Object.values(p.pats).find((x) => x.tr === 'pad' && x.name === s.name)?.notes[0]?.[2] ?? 60;
        p.clips.push(
          { id: `f1${i}`, tr: 'fx', at: s.at - 1, len: 1, fx: 'riser', note: n + 12 },
          { id: `f2${i}`, tr: 'fx', at: s.at, len: 1, fx: 'hit' },
        );
      } else
        p.clips.push({
          id: `f${name}${i}`,
          tr: 'fx',
          at: s.at - FX[name] / bs,
          len: { rise: 4.18, whoosh: 1.36, sweep: 4, fall: 3.86, impact: 1.14 }[name] / bs,
          fx: name,
          gain,
        });
    });
  const any = p.clips.some((c) => c.tr === 'fx');
  Object.assign(p.tracks.fx, { hide: !any, mute: !any });
  return p;
}
export const beat = (p, on) => {
  // the kick on every beat of the full-speed song: eight to a slowed bar
  p.clips = p.clips.filter((c) => c.tr !== 'kit');
  if (on)
    p.sections.forEach((s, i) => {
      const half = i ? 0 : Math.floor(((p.sections[1]?.at ?? p.end) - s.at) / 2);
      if (/hook|bridge|build/i.test(s.name))
        p.clips.push({
          id: `k${i}`,
          tr: 'kit',
          at: s.at + half,
          len: (p.sections[i + 1]?.at ?? p.end) - s.at - half,
          pat: 'beat-dj',
          src: 0,
        });
    });
  Object.assign(p.tracks.kit, { hide: !on, mute: !on, vol: -8 });
  return p;
};
// one low held note at a time, under several words. It moves only when the song's harmony moves.
export function line(p, song, plan) {
  p.clips = p.clips.filter((c) => c.tr !== 'line');
  let last = 45,
    k = null;
  const free = (r) =>
    [r + 36, r + 48].filter((m) => m >= 36 && m <= 50).sort((a, b) => Math.abs(a - last) - Math.abs(b - last))[0];
  plan.forEach((s, i) => {
    const at = p.sections[i].at;
    if (s.kind === 'rest' && k) {
      // no singing: the note that is sounding just carries on
      const P = p.pats[k];
      P.notes.at(-1)[1] += s.len;
      P.len += s.len;
      p.clips.at(-1).len += s.len;
      return;
    }
    const notes = [],
      from = s.band ?? s.src;
    for (let h = 0; h < s.len * 2; h++) {
      const c = song.chords[from * 2 + h];
      if (!c) break;
      const m = free(c[0]);
      if (notes.at(-1)?.[2] === m) notes.at(-1)[1] += 0.5;
      else notes.push([h / 2, 0.5, m, 0.8]);
      last = m;
    }
    k = `line-${s.name}`.toLowerCase().replace(/\s+/g, '-');
    p.pats[k] = { name: s.name, tr: 'line', kind: 'notes', len: s.len, notes };
    p.clips.push({ id: `l${i}`, tr: 'line', at, len: s.len, src: 0, pat: k });
  });
  p.clips.at(-1).fo = 1;
  return p;
}
export function feel(id, song, pk, plans, keep) {
  const plan = plans?.[id] || plans?.clean || autoPlan(song),
    p = build(song, pk, plan),
    t = p.tracks,
    dj = id === 'dj' || id === 'kick',
    show = (k, on) => Object.assign(t[k], { hide: !on, mute: !on });
  for (const k in t) show(k, false);
  p.clips = p.clips.filter((c) => c.tr !== 'fx');
  show('vocals', true);
  // hardly a voice in it: an instrumental starts as itself, slowed, with its drums
  let sung = 0;
  for (const v of pk) sung += v > 20;
  const plain = id === 'real' && sung < 0.05 * pk.length;
  if (id === 'real' && song.notes && !plain)
    for (const k of Object.values(AS_NOTES))
      show(
        k,
        p.clips.some((c) => c.tr === k),
      );
  else if (id === 'real')
    for (const k of ['piano', 'guitar', 'other', 'bass', ...(plain ? ['drums'] : [])])
      (show(k, true), Object.assign(t[k], { vol: 0, pan: 0, rev: 0, dly: 0, lp: 1, hp: 0 }));
  else show(id === 'one' ? 'line' : 'strings', true);
  line(p, song, plan);
  t.piano.lp = 0.97;
  t.sub.vol = -7;
  if (dj) {
    show('hold', true);
    show('sub', true);
    t.strings.vol = -9;
    putFx(p, 'rise', true, 3);
    putFx(p, 'impact', true, 5);
  }
  beat(p, id === 'kick');
  // every added effect starts off. Sliding a track's reverb or echo up is heard at once.
  for (const k in t) Object.assign(t[k], { rev: 0, dly: 0 });
  t.vocals.lp = 1;
  Object.assign(p.master, { vol: id === 'real' ? -6 : -4, room: 1, echo: 1, wobble: 0, warm: 0 });
  Object.assign(p, { swing: 0, duck: 8, pump: dj ? 0.75 : 0, feel: id });
  p.filter = [
    [0, 1],
    [p.end, 1],
  ];
  p.tape = keep ? !!keep.tape : true;
  if (keep) for (const k of ['bpm', 'key', 'voice', 'title']) p[k] = keep[k];
  else linked(p, song, Math.round(song.bpm * 0.875));
  return p;
}

// "li-li-like": the start of a word, repeated into itself. Picks the clearest word start after a breath.
const N = 3,
  L16 = 1 / 16;
export function stutter(p, song, pk, lo = -1e9, hi = 1e9) {
  const f = (b) => Math.round((song.t0 + (b * 240) / song.bpm) * 100),
    avg = (a, b) => {
      let s = 0;
      for (let i = f(a); i < f(b); i++) s += pk[i] || 0;
      return s / Math.max(1, f(b) - f(a));
    };
  for (const c of p.clips.filter((c) => c.tr === 'vocals' && !c.st)) {
    let best = null;
    for (let x = Math.max(c.at + 0.5, lo); x < Math.min(c.at + c.len - 0.5, hi); x += 0.0125) {
      const q = c.src + x - c.at,
        v = avg(q, q + L16) - 1.4 * avg(q - 0.05, q) - 0.5 * avg(q - N * L16, q);
      if (!best || v > best[0]) best = [v, x];
    }
    if (!best) continue;
    const x = best[1],
      q = c.src + x - c.at,
      end = c.at + c.len;
    for (let i = 0; i < N; i++)
      p.clips.push({ id: `${c.id}s${i}`, tr: 'vocals', at: x - (N - i) * L16, len: L16, src: q, st: 1, fo: 0.008 });
    p.clips.push({ id: `${c.id}e`, tr: 'vocals', at: x, len: end - x, src: q, fo: c.fo });
    c.len = x - N * L16 - c.at;
    c.fo = 0.01;
  }
  return p;
}
export function unstutter(p) {
  const v = p.clips.filter((c) => c.tr === 'vocals' && !c.st).sort((a, b) => a.at - b.at);
  for (const c of v) {
    const n = v.find((x) => Math.abs(x.at - (c.at + c.len + N * L16)) < 1e-6 && Math.abs(x.src - c.src - (x.at - c.at)) < 1e-6);
    if (n) Object.assign(c, { len: n.at + n.len - c.at, fo: n.fo, gone: n.id });
  }
  const gone = new Set(v.map((c) => c.gone).filter(Boolean));
  v.forEach((c) => delete c.gone);
  p.clips = p.clips.filter((c) => !c.st && !gone.has(c.id));
  return p;
}
