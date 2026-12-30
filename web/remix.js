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
  const hs = song.hook.filter((h) => h + L <= song.bars),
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
      else if (tr === 'sub') {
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
        for (let i = 0; i < c.d * 8; i++) if (!(i % 8 === 4 && c.d === 1)) notes.push([c.t + i / 8, 0.125, up[i % 8], v[i % 8]]);
      }
    }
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
  let from = 1;
  const total = plan.reduce((a, s) => a + s.len, 0) + 1;
  plan.forEach((s, i) => {
    const nx = plan[i + 1],
      pv = plan[i - 1],
      joined = nx && Math.abs(s.src + s.len - nx.src) < 1e-6,
      was = pv && Math.abs(pv.src + pv.len - s.src) < 1e-6,
      off = at - s.src,
      h = Math.floor(s.len / 2),
      b = at;
    sec.push({ at: b, name: s.name });
    const sings = E.vocals.slice(s.src, s.src + s.len).some((v) => v > -30);
    if (sings && s.kind !== 'breather' && s.kind !== 'outro') {
      const a = was ? s.src : (gap(song, pk, s.src, -0.6, 0.25) ?? s.src),
        z = joined && nx.kind !== 'outro' ? s.src + s.len : (gap(song, pk, s.src + s.len, -0.6, 0.25) ?? s.src + s.len);
      add('vocals', a + off, z - a, {
        src: a,
        ...(was ? {} : { fi: 0.015 }),
        ...(joined && nx.kind !== 'outro' ? {} : { fo: 0.05 }),
      });
      if (!i) from = Math.min(1, a + off);
    }
    for (const st of ['piano', 'guitar', 'other', 'bass']) {
      if (s.kind === 'breather' && st !== 'other') continue;
      const e = E[st].slice(s.src, s.src + s.len);
      let x = e.findIndex((v) => v > -36),
        y = e.length;
      if (x < 0) continue;
      while (e[y - 1] <= -36) y--;
      add(st, b + x, y - x, {
        src: s.src + x,
        ...(s.kind === 'breather' ? { gain: -5, fo: 0.5 } : {}),
        ...(s.kind === 'outro' ? { fo: Math.min(3, s.len) } : {}),
      });
    }
    const drop = Math.max(0, s.kind === 'hook' ? 0 : E.drums.slice(s.src, s.src + s.len).findIndex((v) => v > -24.5)),
      syn = (tr, o = 0, n = s.len - o, x = {}) => {
        if (n > 0) add(tr, b + o, n, { pat: pat(tr, s.name, s.src, s.len), src: o, ...x });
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
    if (K === 'bridge') syn('pad', h, undefined, { fi: 1 });
    else syn('pad');
    if (K === 'hook') {
      syn('sub');
      syn('pluck', 0, h, { gain: -4 });
      syn('pluck', h);
      syn('saw', h, undefined, { gain: -3 });
    }
    if (K === 'breather') {
      syn('sub', 0, undefined, { gain: -4 });
      syn('chops');
      syn('bells');
    }
    if (K === 'bridge') {
      syn('bells', h);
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
      syn('bells', 0, Math.min(drop, 3));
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
    if (s.kind === 'breather') fl.push([b - 0.4, 0.97], [b + 0.4, 0.62], [b + s.len - 1.5, 0.62], [b + s.len, 0.95]);
    if (s.kind === 'last') fl.push([b - 1.2, 0.97], [b - 0.2, 0.66], [b, 0.97]);
    if (s.kind === 'outro') fl.push([b, 0.95], [b + s.len, 0.5]);
    at += s.len;
  });
  add('vinyl', from, total - from, { fi: 0.1, fo: 2 });
  const tr = (vol, rev, dly, lp, hp, pan = 0, hide = false) => ({ vol, pan, rev, dly, lp, hp, mute: hide, solo: false, hide });
  return {
    v: 2,
    title: `${song.title} · slowed`,
    bpm: Math.round(song.bpm * 0.75),
    key: 4,
    voice: 3,
    swing: 0.35,
    pump: 0.85,
    from,
    end: total,
    sections: sec,
    clips,
    pats,
    filter: fl.length ? fl : [[0, 0.97]],
    loop: { on: false, a: 1, b: 9 },
    tracks: {
      vocals: tr(0, 0.3, 0.1, 0.97, 150),
      ghost: tr(-6, 0.6, 0.2, 0.75, 320),
      chops: tr(-8, 0.45, 0.4, 0.85, 260),
      piano: tr(-2, 0.25, 0, 0.88, 90, -0.12),
      guitar: tr(-6, 0.25, 0, 0.87, 140, 0.18),
      other: tr(-7, 0.25, 0, 0.86, 150),
      bass: tr(-13, 0, 0, 0.66, 130),
      drums: tr(-8, 0.1, 0, 0.94, 2600, 0, true),
      pad: tr(-6, 0.35, 0, 0.54, 150),
      saw: tr(-1, 0.3, 0.08, 0.76, 170),
      pluck: tr(-3, 0.3, 0.35, 0.86, 220),
      bells: tr(-8, 0.4, 0.3, 0.8, 250, 0.1),
      sub: tr(-10, 0, 0, 0.56, 26),
      kit: tr(-7, 0.12, 0, 0.88, 25),
      fx: tr(-10, 0.25, 0, 0.9, 30),
      vinyl: tr(0, 0, 0, 0.9, 60, 0, true),
    },
    master: { vol: -4, room: 0.5, warm: 0.22, wobble: 0.3, echo: 1, grit: 0, crush: 0 },
  };
}
