// The whole studio is drawn here, once for the screen and once for the video.
import { TRACKS, T, kitOf, stepsPer, cut, barSec, called } from './engine.js';
import { SLOTS } from './keys.js';
import { AIR, stepName } from './beats.js';
const C = {
  bg: '#161b1f',
  panel: '#262e34',
  head: '#323c43',
  deep: '#1c2328',
  line: '#2b343a',
  bar: '#12171a',
  text: '#d5dde2',
  dim: '#8a98a1',
  acc: '#ff9d3c',
  led: '#a5e65a',
  red: '#e8604c',
};
const F = (s, w = 500) => `${w} ${s}px -apple-system, "SF Pro Text", "PingFang SC", system-ui, sans-serif`,
  MONO = (s) => `600 ${s}px "SF Mono", ui-monospace, Menlo, monospace`;
const hex = (h, a) => {
  const n = parseInt(h.slice(1), 16);
  return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`;
};
export const LW = 150,
  RUL = 24;
export const rows = (p) => TRACKS.filter((t) => !p.tracks[t.id].hide);
export function layout(W, H, video, p, hear) {
  const n = p ? rows(p).length + 1 : 16,
    beat = !p || !p.tracks.kit.hide || !p.tracks.tk.hide, // no beat, no step sequencer
    list = [...(hear ? ['hear'] : []), ...(beat ? ['rack'] : []), 'roll', 'mix'];
  const narrow = W < 1000,
    two = W < 700,
    TOP = two ? 88 : 48,
    rowMin = narrow ? 18 : 20;
  let bh = Math.round(Math.max(232, Math.min(hear && narrow ? 520 : 330, H * (hear && narrow ? 0.54 : 0.42))));
  const need = TOP + RUL + n * rowMin + 10;
  if (H - bh < need) bh = Math.max(190, H - need);
  const tabs = narrow ? 28 : 0,
    y = H - bh,
    g = 6,
    L = {
      W,
      H,
      narrow,
      two,
      video,
      TOP,
      top: { x: 0, y: 0, w: W, h: TOP },
      play: { x: g, y: TOP + 2, w: W - 2 * g, h: y - TOP - g },
    };
  const b = { y: y + tabs, h: bh - g - tabs };
  if (narrow) {
    L.tabs = { x: g, y, w: W - 2 * g, h: 26 };
    for (const k of list) L[k] = { x: g, w: W - 2 * g, ...b };
  } else {
    const mw = Math.round(Math.max(516, W * 0.44)),
      rw = Math.round(Math.max(250, (W - mw) * 0.44));
    if (beat) L.rack = { x: g, w: rw, ...b };
    L.roll = beat ? { x: g * 2 + rw, w: W - mw - rw - 4 * g, ...b } : { x: g, w: W - mw - 3 * g, ...b };
    L.mix = { x: W - mw - g, w: mw, ...b };
  }
  const P = L.play;
  L.rowH = Math.max(12, (P.h - RUL) / n);
  L.gx = P.x + LW;
  L.gw = P.w - LW;
  L.gy = P.y + RUL;
  return L;
}
const rr = (c, x, y, w, h, r) => {
  c.beginPath();
  c.roundRect(x, y, Math.max(0, w), Math.max(0, h), r);
};
const fit = (c, s, w) => {
  if (c.measureText(s).width <= w) return s;
  while (s.length > 1 && c.measureText(s + '…').width > w) s = s.slice(0, -1);
  return s + '…';
};
const txt = (c, s, x, y, col = C.text, font = F(11), al = 'left', w = 1e9) => {
  c.font = font;
  c.fillStyle = col;
  c.textAlign = al;
  c.textBaseline = 'middle';
  c.fillText(w < 1e9 ? fit(c, s, w) : s, x, y);
};
function panel(c, r, title) {
  c.fillStyle = C.panel;
  rr(c, r.x, r.y, r.w, r.h, 5);
  c.fill();
  if (title != null) {
    c.fillStyle = C.head;
    rr(c, r.x, r.y, r.w, 24, [5, 5, 0, 0]);
    c.fill();
    txt(c, title, r.x + 10, r.y + 12.5, C.text, F(11.5, 600));
  }
}
function knob(c, x, y, r, v, col, label, val) {
  const a0 = Math.PI * 0.75,
    a = a0 + Math.PI * 1.5 * Math.max(0, Math.min(1, v));
  c.lineCap = 'round';
  c.lineWidth = 2.6;
  c.strokeStyle = '#11161a';
  c.beginPath();
  c.arc(x, y, r, a0, a0 + Math.PI * 1.5);
  c.stroke();
  c.strokeStyle = col;
  c.beginPath();
  c.arc(x, y, r, a0, a);
  c.stroke();
  c.fillStyle = '#47535b';
  c.beginPath();
  c.arc(x, y, r - 3.4, 0, 7);
  c.fill();
  c.strokeStyle = '#e9eef1';
  c.lineWidth = 1.6;
  c.beginPath();
  c.moveTo(x + Math.cos(a) * (r - 7.5), y + Math.sin(a) * (r - 7.5));
  c.lineTo(x + Math.cos(a) * (r - 4), y + Math.sin(a) * (r - 4));
  c.stroke();
  if (label) txt(c, label, x, y + r + 6, C.dim, F(9.5), 'center');
  if (val) txt(c, val, x, y - r - 6, C.text, F(9.5, 600), 'center');
}
const NN = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];

export function xOf(S, L, b) {
  return L.gx + (b - S.scroll) * S.zoom;
}
export function barAt(S, L, x) {
  return S.scroll + (x - L.gx) / S.zoom;
}

function wave(c, S, L, k, x0, x1, y, h, col) {
  const pk = S.peaks,
    si = S.song.stems.indexOf(T[k.tr].peak),
    n = S.song.peaks,
    sb = 240 / S.song.bpm,
    t = (b) => (S.song.t0 + (k.rev ? k.src + k.len - (b - k.at) : k.src + (b - k.at)) * sb) * 100,
    m = y + h / 2;
  c.fillStyle = col;
  c.beginPath();
  const st = L.video ? 0.5 : 0.75,
    g = Math.max(1, S.stemPeak[si]);
  for (let x = Math.max(x0, L.gx); x < Math.min(x1, L.gx + L.gw); x += st) {
    let a = t(barAt(S, L, x)),
      b = t(barAt(S, L, x + st));
    if (a > b) [a, b] = [b, a];
    let v = 0;
    for (let i = Math.max(0, a | 0), e = Math.min(n - 1, Math.max(a | 0, b | 0)); i <= e; i++)
      if (pk[si * n + i] > v) v = pk[si * n + i];
    const q = Math.max(0.5, (v / g) * h * 0.48);
    c.rect(x, m - q, st, q * 2);
  }
  c.fill();
}
// the notes she sings inside a voice clip, where they were dragged to. [bar in clip, bars, midi, loudness, name, half steps moved]
export function sung(S, k) {
  const all = S.song.notes?.vocals;
  if (!all || k.tr !== 'vocals' || k.rev) return null;
  const o = [];
  for (const [t, d, m, v] of all) {
    if (t < k.src - 0.02 || t >= k.src + k.len - 0.01) continue;
    const id = t.toFixed(4),
      e = S.p.tune?.[id];
    o.push([Math.max(0, t - k.src), Math.min(d, k.src + k.len - t), m + (e || 0), v, id, e]);
  }
  return o;
}
// what the piano roll shows: a pattern, or one clip of her voice
export function rollPat(S) {
  if (S.pat?.startsWith('voice:')) {
    const k = S.p.clips.find((c) => c.id === S.pat.slice(6)),
      notes = k && sung(S, k);
    return notes ? { tr: 'vocals', name: 'Her voice', len: k.len, notes, sung: true } : null;
  }
  return S.p.pats[S.pat] || null;
}
function clip(c, S, L, k, hits) {
  const t = T[k.tr],
    p = S.p;
  if (S.row[k.tr] == null) return;
  const x0 = xOf(S, L, k.at),
    x1 = xOf(S, L, k.at + k.len);
  if (x1 < L.gx || x0 > L.gx + L.gw) return;
  const y = L.gy + S.row[k.tr] * L.rowH + 1,
    h = L.rowH - 2,
    mute = p.tracks[k.tr].mute,
    X = Math.max(x0, L.gx - 4),
    W = Math.min(x1, L.gx + L.gw + 4) - X,
    sel = S.sel === k.id && !L.video,
    a = mute ? 0.28 : 1,
    hd = h >= 26 ? 11 : 0;
  c.save();
  c.globalAlpha = a;
  c.fillStyle = hex(t.color, 0.3);
  rr(c, X, y, W - 1, h, 3);
  c.fill();
  c.save();
  c.clip();
  if (hd) {
    c.fillStyle = hex(t.color, 0.85);
    c.fillRect(X, y, W, hd);
  }
  const iy = y + hd,
    ih = h - hd;
  const vn = sung(S, k);
  if (vn) {
    const ms = vn.map((n) => n[2]),
      lo = Math.min(...ms),
      hi = Math.max(...ms),
      nh = Math.max(2, Math.min(5, ih / 12));
    for (const [nt, d, m, v, , e] of vn) {
      c.fillStyle = e === null ? hex(t.color, 0.2) : e ? '#fff' : hex(t.color, 0.55 + 0.45 * v);
      c.fillRect(
        x0 + nt * S.zoom,
        iy + 2 + ((hi - m) / Math.max(1, hi - lo)) * (ih - nh - 4),
        Math.max(1.5, d * S.zoom - 0.8),
        nh,
      );
    }
  } else if (t.kind === 'audio') wave(c, S, L, k, x0, x1, iy, ih, hd ? hex(t.color, 1) : t.color);
  else if (t.kind === 'fx') {
    c.fillStyle = hex(t.color, 0.8);
    c.beginPath();
    if (['hit', 'impact', 'fall'].includes(k.fx)) {
      c.moveTo(x0, iy);
      c.lineTo(x0 + S.zoom * 0.7, iy + ih);
      c.lineTo(x0, iy + ih);
    } else {
      c.moveTo(x0, iy + ih);
      c.quadraticCurveTo(x0 + (x1 - x0) * 0.7, iy + ih * 0.8, x1, iy);
      c.lineTo(x1, iy + ih);
    }
    c.fill();
  } else if (t.kind === 'shot') {
    // the words, as many as fit
    c.save();
    c.beginPath();
    c.rect(x0, iy, x1 - x0, ih);
    c.clip();
    txt(c, k.name, x0 + 4, iy + ih / 2, '#fff', F(Math.min(11, ih * 0.6), 600), 'left');
    c.restore();
  } else if (t.kind === 'tex') {
    c.fillStyle = hex(t.color, 0.5);
    for (let x = Math.max(x0, L.gx); x < Math.min(x1, L.gx + L.gw); x += 3) {
      const z = Math.sin(Math.round((x - x0) / 3) * 127.1) * 43758.5453,
        s = z - Math.floor(z),
        q = ih * (0.08 + (s > 0.9 ? 0.36 : 0.04));
      c.fillRect(x, iy + ih / 2 - q, 1.4, q * 2);
    }
  } else {
    const P = p.pats[k.pat];
    if (P) {
      c.fillStyle = hex(t.color, 1);
      const b0 = k.at - (k.src || 0);
      let lo = 1e9,
        hi = -1e9;
      if (P.kind === 'notes')
        for (const n of P.notes) {
          lo = Math.min(lo, n[2]);
          hi = Math.max(hi, n[2]);
        }
      for (let r = 0; b0 + r * P.len < k.at + k.len; r++) {
        const z = b0 + r * P.len;
        if (z + P.len <= k.at) continue;
        if (P.kind === 'steps')
          kitOf(P).forEach((row, j, { length: N }) =>
            (P.rows[row] || []).forEach((v, i) => {
              if (!v) return;
              const bx = z + i / stepsPer(P);
              if (bx < k.at - 1e-6 || bx >= k.at + k.len - 1e-6) return;
              c.globalAlpha = a * (0.4 + 0.6 * v);
              c.fillRect(xOf(S, L, bx), iy + 2 + (j * (ih - 4)) / N, Math.max(1.3, S.zoom / 20), Math.max(1.4, (ih - 4) / N - 1));
            }),
          );
        else
          for (const [nt, d, m, v] of P.notes) {
            const a0 = Math.max(z + nt, k.at),
              a1 = Math.min(z + nt + d, k.at + k.len);
            if (a1 <= a0) continue;
            c.globalAlpha = a * (0.5 + 0.5 * v);
            c.fillRect(
              xOf(S, L, a0),
              iy + 2 + ((hi - m) / Math.max(1, hi - lo)) * (ih - 6),
              Math.max(1.5, (a1 - a0) * S.zoom - 0.8),
              2,
            );
          }
      }
      c.globalAlpha = a;
    }
  }
  if (hd && W > 24) {
    const nm =
      t.kind === 'fx'
        ? { hit: 'Hit', impact: 'Hit', whoosh: 'Whoosh', sweep: 'Guzheng sweep', fall: 'Fall', ...AIR }[k.fx] || 'Riser'
        : t.kind === 'audio' || t.kind === 'tex' || t.kind === 'shot'
          ? t.name
          : `${called(p, t.id)} · ${p.pats[k.pat]?.name || ''}${k.band != null && !k.real ? ' · your notes' : ''}`;
    txt(c, nm, Math.max(X, L.gx) + 4, y + hd / 2 + 0.5, '#12171a', F(8.5, 650), 'left', W - 8);
  }
  c.strokeStyle = '#fff';
  c.lineWidth = 1;
  for (const [f, sgn, X0] of [
    [k.fi, 1, x0],
    [k.fo, -1, x1],
  ])
    if (f > 0.2) {
      c.globalAlpha = 0.55 * a;
      c.beginPath();
      c.moveTo(X0, y + h);
      c.lineTo(X0 + sgn * f * S.zoom, y);
      c.stroke();
    }
  c.restore();
  c.globalAlpha = 1;
  c.strokeStyle = sel ? '#fff' : hex(t.color, 0.9 * a);
  c.lineWidth = sel ? 1.6 : 1;
  rr(c, X + 0.5, y + 0.5, W - 2, h - 1, 3);
  c.stroke();
  c.restore();
  hits?.push({
    x: Math.max(X, L.gx),
    y,
    w: Math.min(x1, L.gx + L.gw) - Math.max(X, L.gx),
    h,
    k: 'clip',
    id: k.id,
    x0,
    x1,
    tip: k.shot ? k.name : null,
  });
}

export function paint(c, S, L, hits) {
  const TOP = 48,
    R = rows(S.p);
  S.row = Object.fromEntries(R.map((t, i) => [t.id, i]));
  const p = S.p,
    { W, H } = L,
    V = L.video,
    H_ = (x, y, w, h, k, o = {}) => hits?.push({ x, y, w, h, k, ...o });
  c.fillStyle = C.bg;
  c.fillRect(0, 0, W, H);
  // top bar
  c.fillStyle = C.head;
  c.fillRect(0, 0, W, L.TOP - 4);
  let x = 12;
  const cy = (TOP - 4) / 2;
  if (!V) {
    const b = (w, k, draw, on, tip) => {
      c.fillStyle = on ? C.acc : '#4a565e';
      rr(c, x, 8, w, 28, 4);
      c.fill();
      c.fillStyle = on ? '#1a1205' : C.text;
      draw(x + w / 2, cy);
      H_(x, 8, w, 28, k, { cur: 'pointer', tip });
      x += w + 5;
    };
    b(
      34,
      'play',
      (a, y) => {
        c.beginPath();
        if (S.playing) {
          c.rect(a - 5, y - 6, 3.6, 12);
          c.rect(a + 1.6, y - 6, 3.6, 12);
        } else {
          c.moveTo(a - 4, y - 7);
          c.lineTo(a + 7, y);
          c.lineTo(a - 4, y + 7);
        }
        c.fill();
      },
      S.playing,
      'Play or pause (space)',
    );
    b(30, 'stop', (a, y) => c.fillRect(a - 5, y - 5, 10, 10), false, 'Back to the start');
    b(
      30,
      'loop',
      (a, y) => {
        c.strokeStyle = c.fillStyle;
        c.lineWidth = 1.8;
        rr(c, a - 7, y - 4.5, 14, 9, 4.5);
        c.stroke();
        c.beginPath();
        c.moveTo(a - 1, y - 8);
        c.lineTo(a + 4, y - 4.5);
        c.lineTo(a - 1, y - 1);
        c.fill();
      },
      p.loop.on,
      'Loop the marked part. Shift-drag on the ruler to mark it.',
    );
    x += 5;
  }
  S.lcd = { x, w: L.narrow ? 112 : 150 };
  c.fillStyle = '#10161a';
  rr(c, x, 7, S.lcd.w, 30, 4);
  c.fill();
  x += S.lcd.w + 8;
  if (L.two) x = 12;
  const ty = L.two ? 46 : 7,
    box = (k, l, v, w, tip) => {
      c.fillStyle = '#10161a';
      rr(c, x, ty, w, 30, 4);
      c.fill();
      txt(c, v, x + 8, ty + 15.5, C.acc, MONO(14));
      txt(c, l, x + w - 8, ty + 15.5, C.dim, F(10.5, 600), 'right');
      H_(x, ty, w, 30, 'tune', { p: k, cur: 'ns-resize', tip });
      x += w + 6;
    },
    sg = (v) => (v > 0 ? '+' : '') + +v.toFixed(1);
  box('bpm', 'BPM', String(Math.round(p.bpm)), 74, 'Tempo. Drag up or down.');
  box('key', 'Key', sg(p.key), 78, 'Everything higher or lower, in half steps');
  if (!p.tape) box('voice', 'Voice', sg(p.voice), 82, 'Up sounds more like a woman, down more like a man');
  x += 8;
  const mk = [
    ['warm', 'Warm', p.master.warm],
    ['wobble', 'Wobble', p.master.wobble],
  ];
  if (W >= 1240)
    for (const [k, l, v] of mk) {
      knob(c, x + 11, cy - 4, 10.5, v, C.acc);
      txt(c, l, x + 11, cy + 14.5, C.dim, F(9.5), 'center');
      H_(x - 5, 2, 34, 40, 'master', {
        p: k,
        cur: 'ns-resize',
        tip: {
          warm: 'Darker, softer top end',
          wobble: 'Slow tape drift',
        }[k],
      });
      x += 42;
    }
  let rx = W - 10,
    by = 8;
  if (!V) {
    const B = (l, k, on, tip) => {
      c.font = F(12, 600);
      const w = c.measureText(l).width + 22;
      rx -= w;
      c.fillStyle = on ? C.acc : '#4a565e';
      rr(c, rx, by, w, 28, 4);
      c.fill();
      txt(c, l, rx + w / 2, by + 14.5, on ? '#1a1205' : C.text, F(12, 600), 'center');
      H_(rx, by, w, 28, k, { cur: 'pointer', tip });
      rx -= 6;
    };
    B(S.busy || (L.narrow ? 'MP4' : 'Export MP4'), 'export', true);
    if (!L.narrow) B('Start over', 'reset', false, 'Back to the first version of this remix');
    if (L.two) {
      B('Songs', 'songs');
      rx = W - 10;
      by = 47;
    } else B('‹ Songs', 'songs', false, 'Back to the songs and their tracks');
    B('Sounds', 'sounds', S.panel && !L.narrow, 'Hear every sound, and switch it on');
  }
  if (rx - x > 60 && !L.two) txt(c, p.title, V ? W - 14 : rx - 6, cy, C.text, F(V ? 14 : 13, 600), 'right', rx - x - 12);
  // playlist
  const P = L.play;
  c.fillStyle = C.panel;
  rr(c, P.x, P.y, P.w, P.h, 5);
  c.fill();
  c.fillStyle = C.deep;
  c.fillRect(L.gx, P.y, L.gw, P.h);
  c.save();
  c.beginPath();
  c.rect(L.gx, P.y, L.gw, P.h);
  c.clip();
  const b0 = Math.floor(S.scroll),
    b1 = Math.ceil(barAt(S, L, L.gx + L.gw)),
    nT = R.length + 1;
  for (let b = b0; b <= b1; b++)
    if (((b - 1) >> 2) & 1) {
      c.fillStyle = 'rgba(255,255,255,.022)';
      c.fillRect(xOf(S, L, b), L.gy, S.zoom, P.h);
    }
  for (let i = 0; i <= nT; i++) {
    c.fillStyle = C.bar;
    c.fillRect(L.gx, L.gy + i * L.rowH - 0.5, L.gw, 1);
  }
  const step = S.zoom > 90 ? 0.25 : 1;
  for (let b = b0; b <= b1; b += step) {
    c.fillStyle = b % 1 ? 'rgba(18,23,26,.45)' : (b - 1) % 4 ? C.line : '#0f1417';
    c.fillRect(xOf(S, L, b), L.gy, 1, P.h);
  }
  c.fillStyle = C.head;
  c.fillRect(L.gx, P.y, L.gw, RUL);
  if (p.loop.on || S.marking) {
    c.fillStyle = hex(C.acc, 0.4);
    c.fillRect(xOf(S, L, p.loop.a), P.y, (p.loop.b - p.loop.a) * S.zoom, RUL);
  }
  const ev = S.zoom < 14 ? 4 : S.zoom < 34 ? 2 : 1;
  for (let b = Math.max(1, b0); b <= b1; b++)
    if ((b - 1) % ev === 0) txt(c, String(b), xOf(S, L, b) + 3, P.y + 17.5, C.dim, F(8.5));
  H_(L.gx, P.y, L.gw, RUL, 'ruler', { cur: 'pointer' });
  p.sections.forEach((s, i) => {
    const X = xOf(S, L, s.at),
      e = xOf(S, L, p.sections[i + 1]?.at ?? p.end);
    c.fillStyle = 'rgba(255,157,60,.8)';
    c.fillRect(X, P.y, 2, RUL);
    txt(c, s.name, X + 6, P.y + 7.5, C.acc, F(9.5, 650), 'left', e - X - 8);
  });
  H_(L.gx, L.gy, L.gw, P.h - RUL, 'grid');
  for (const k of p.clips) clip(c, S, L, k, hits);
  // filter sweep row
  {
    const y = L.gy + R.length * L.rowH + 2,
      h = L.rowH - 4,
      Y = (v) => y + h - v * h,
      f = p.filter;
    c.beginPath();
    c.moveTo(xOf(S, L, p.from), Y(f[0][1]));
    f.forEach(([b, v]) => c.lineTo(xOf(S, L, b), Y(v)));
    c.lineTo(xOf(S, L, p.end), Y(f.at(-1)[1]));
    c.strokeStyle = C.acc;
    c.lineWidth = 1.6;
    c.stroke();
    c.lineTo(xOf(S, L, p.end), y + h);
    c.lineTo(xOf(S, L, p.from), y + h);
    c.fillStyle = hex(C.acc, 0.16);
    c.fill();
    H_(L.gx, y, L.gw, h, 'fgrid', { y0: y, h0: h, cur: 'copy' });
    f.forEach(([b, v], i) => {
      c.fillStyle = C.acc;
      c.beginPath();
      c.arc(xOf(S, L, b), Y(v), 3, 0, 7);
      c.fill();
      H_(xOf(S, L, b) - 7, Y(v) - 7, 14, 14, 'fpt', { i, y0: y, h0: h, cur: 'move' });
    });
  }
  c.restore();
  for (let i = 0; i < nT; i++) {
    const t = R[i],
      y = L.gy + i * L.rowH;
    c.fillStyle = i % 2 ? '#2b343a' : '#2e383f';
    c.fillRect(P.x, y, LW, L.rowH - 1);
    const col = t ? t.color : C.acc,
      m = t && p.tracks[t.id];
    c.fillStyle = col;
    c.fillRect(P.x, y, 4, L.rowH - 1);
    const tall = t && L.rowH >= 62, // room for its own controls
      ny = tall ? 14 : L.rowH / 2;
    txt(c, t ? called(p, t.id) : 'Filter sweep', P.x + 11, y + ny, m?.mute ? C.dim : C.text, F(11, 550), 'left', LW - 48);
    if (t) {
      const yy = y + ny;
      txt(c, 'S', P.x + LW - 27, yy, m.solo ? C.acc : '#5d6a73', F(10.5, 800), 'center');
      c.fillStyle = m.mute ? '#3d474e' : C.led;
      c.beginPath();
      c.arc(P.x + LW - 11, yy, 4, 0, 7);
      c.fill();
      H_(P.x + LW - 36, y, 17, L.rowH, 'solo', { t: t.id, cur: 'pointer', tip: 'Hear only this' });
      H_(P.x + LW - 19, y, 19, L.rowH, 'mute', { t: t.id, cur: 'pointer', tip: 'On or off' });
      H_(P.x, y, LW - 36, L.rowH, 'pick', { t: t.id, cur: 'pointer' });
      if (tall) {
        const list = [
          ...(t.id === 'vocals' ? [['key', 'Pitch']] : []),
          ['vol', 'Volume', (m.vol + 36) / 42, -36, 6],
          ['rev', 'Reverb', m.rev / 0.8, 0, 0.8],
          ['dly', 'Echo', m.dly / 0.8, 0, 0.8],
        ].slice(0, Math.floor((L.rowH - 26) / 20));
        list.forEach(([k, l, v, lo, hi], j) => {
          const Y = y + 38 + j * 20,
            X = P.x + 56,
            w = LW - 68;
          txt(c, l, P.x + 11, Y, C.dim, F(10));
          if (k === 'key') {
            txt(c, sg(p.key), X + w / 2, Y, C.acc, MONO(12), 'center');
            for (const [d, s, bx, tip] of [
              [-1, '−', X, 'Lower'],
              [1, '+', X + w - 24, 'Higher'],
            ]) {
              c.fillStyle = '#4a565e';
              rr(c, bx, Y - 8.5, 24, 17, 4);
              c.fill();
              txt(c, s, bx + 12, Y, C.text, F(13, 700), 'center');
              H_(bx - 2, Y - 10, 28, 20, 'nudge', { p: 'key', d, cur: 'pointer', tip });
            }
            return;
          }
          v = Math.max(0, Math.min(1, v));
          c.fillStyle = '#11161a';
          rr(c, X, Y - 2, w, 4, 2);
          c.fill();
          c.fillStyle = v ? C.acc : '#5d6a73';
          rr(c, X, Y - 2, w * v, 4, 2);
          c.fill();
          c.beginPath();
          c.arc(X + w * v, Y, 5, 0, 7);
          c.fill();
          H_(X - 7, Y - 10, w + 14, 20, 'slide', {
            t: t.id,
            p: k,
            x0: X,
            w0: w,
            lo,
            hi,
            cur: 'ew-resize',
            tip: k === 'vol' ? 'Louder or quieter' : 'All the way left is off',
          });
        });
      }
    }
  }
  c.fillStyle = C.head;
  rr(c, P.x, P.y, LW, RUL, [5, 0, 0, 0]);
  c.fill();
  txt(c, 'Playlist', P.x + 10, P.y + RUL / 2, C.text, F(11.5, 600));
  if (L.tabs) {
    const ts = [
        ['hear', 'Sounds'],
        ['rack', L.hear ? 'Beat' : 'Channel rack'],
        ['roll', 'Piano roll'],
        ['mix', 'Mixer'],
      ].filter(([k]) => L[k]),
      w = L.tabs.w / ts.length;
    ts.forEach(([k, l], i) => {
      const on = S.tab === k;
      c.fillStyle = on ? C.head : '#1f262b';
      rr(c, L.tabs.x + i * w, L.tabs.y, w - 3, 26, 4);
      c.fill();
      txt(c, l, L.tabs.x + i * w + w / 2, L.tabs.y + 13, on ? C.text : C.dim, F(11.5, 600), 'center');
      H_(L.tabs.x + i * w, L.tabs.y, w - 3, 26, 'tab', { t: k, cur: 'pointer' });
    });
  }
  const show = (k) => L[k] && (!L.tabs || S.tab === k);
  const chips = (r, list, cur, k, x0) => {
    let X = x0;
    for (const [id, pt] of list) {
      c.font = F(10, 600);
      const w = c.measureText(pt.name).width + 13;
      if (X + w > r.x + r.w - 4) break;
      const on = id === cur;
      c.fillStyle = on ? T[pt.tr].color : '#48545c';
      rr(c, X, r.y + 4, w, 16, 3);
      c.fill();
      txt(c, pt.name, X + w / 2, r.y + 12.5, on ? '#12171a' : C.text, F(10, 600), 'center');
      H_(X, r.y + 2, w, 20, k, { id, cur: 'pointer' });
      X += w + 4;
    }
  };
  if (show('rack')) {
    const r = L.rack;
    panel(c, r, 'Channel rack');
    const used = new Set(p.clips.filter((k) => !p.tracks[k.tr].hide).map((k) => k.pat));
    chips(
      r,
      Object.entries(p.pats)
        .filter(([k, v]) => v.kind === 'steps' && (v.kit ? used.has(k) : !p.tracks.kit.hide))
        .sort(([a], [b]) => used.has(b) - used.has(a)), // the ones on the timeline first
      S.beat,
      'beat',
      r.x + 96,
    );
    const B = p.pats[S.beat],
      nx = B?.kit ? 74 : 58,
      sx = r.x + nx,
      sw = (r.w - nx - 10) / 16,
      y0 = r.y + 32,
      foot = 40,
      kit = kitOf(B),
      rh = Math.min(38, (r.h - 32 - foot) / kit.length);
    S.rackG = { sx, sw, y0, rh, n: kit.length };
    kit.forEach((k, j) => {
      const y = y0 + j * rh;
      txt(c, stepName(k), r.x + 10, y + rh / 2 - 2, C.text, F(11));
      for (let i = 0; i < 16; i++) {
        const v = B?.rows[k]?.[i] || 0,
          X = sx + i * sw,
          q = (i >> 2) & 1;
        c.fillStyle = q ? '#5a4146' : '#48545c';
        rr(c, X + 1, y, sw - 2, rh - 5, 3);
        c.fill();
        if (v) {
          c.fillStyle = hex(q ? '#ffb27a' : '#f2f5f6', 0.35 + 0.65 * v);
          rr(c, X + 1, y, sw - 2, rh - 5, 3);
          c.fill();
        }
        H_(X, y - 2, sw, rh, 'step', { row: k, i, cur: 'pointer' });
      }
    });
    const ky = r.y + r.h - 23;
    knob(c, r.x + 22, ky, 9, p.swing, C.acc);
    txt(c, 'Swing', r.x + 38, ky, C.dim, F(10.5));
    H_(r.x + 6, ky - 16, 72, 32, 'glob', { p: 'swing', cur: 'ns-resize' });
    knob(c, r.x + 104, ky, 9, B?.dip ?? p.pump, C.acc);
    txt(c, 'Pump', r.x + 120, ky, C.dim, F(10.5));
    H_(r.x + 88, ky - 16, 72, 32, 'glob', { p: 'pump', cur: 'ns-resize', tip: 'How hard the kick ducks the music' });
  }
  if (show('roll')) {
    const r = L.roll;
    panel(c, r, 'Piano roll');
    const pt = rollPat(S),
      tr = pt?.tr;
    if (!V || r.w > 200) {
      const kinds = [
        'vocals',
        ...SLOTS,
        'keys',
        'gtr',
        'oth',
        'ebass',
        'line',
        'hold',
        'strings',
        'zither',
        'pad',
        'saw',
        'pluck',
        'chops',
        'bells',
        'sub',
        'bounce',
        'hichop',
      ];
      let X = r.x + 74;
      for (const k of kinds.filter((k) => S.row[k] != null && (k !== 'vocals' || S.song.notes?.vocals))) {
        if (X > r.x + r.w - 60) break;
        const on = tr === k;
        c.fillStyle = on ? T[k].color : '#48545c';
        const nm = k === 'chops' ? 'Chops' : k === 'saw' ? 'Saw' : called(p, k);
        c.font = F(10, 600);
        const w = c.measureText(nm).width + 11;
        rr(c, X, r.y + 4, w, 16, 3);
        c.fill();
        txt(c, nm, X + w / 2, r.y + 12.5, on ? '#12171a' : C.text, F(10, 600), 'center');
        H_(X, r.y + 2, w, 20, 'rolltr', { t: k, cur: 'pointer' });
        X += w + 4;
      }
      if (pt && r.x + r.w - X > 60) txt(c, pt.name, r.x + r.w - 10, r.y + 12.5, C.dim, F(10.5), 'right', r.x + r.w - X - 16);
    }
    if (pt) {
      const gx = r.x + 34,
        gy = r.y + 25,
        gw = r.w - 36,
        gh = r.h - 28,
        z = (S.rv ??= {}); // what part of the pattern is in view
      let lo = 127,
        hi = 0;
      for (const n of pt.notes) {
        lo = Math.min(lo, Math.floor(n[2]));
        hi = Math.max(hi, Math.ceil(n[2]));
      }
      if (lo > hi) [lo, hi] = [60, 72];
      lo -= 5;
      hi += 5;
      if (z.pat !== S.pat || V !== z.V)
        Object.assign(z, {
          pat: S.pat,
          V,
          x: pt.notes.length ? Math.floor(Math.min(...pt.notes.map((q) => q[0]))) : 0,
          bars: Math.min(pt.len, gw > 700 ? 4 : 2),
          top: null,
        });
      z.bars = Math.max(0.5, Math.min(pt.len, z.bars));
      z.x = Math.max(0, Math.min(pt.len - z.bars, z.x));
      const n = Math.min(hi - lo + 1, Math.max(8, Math.floor(gh / (L.narrow ? 11 : 10)))),
        kh = gh / n;
      if (z.top == null) {
        const see = pt.notes.filter((q) => q[0] + q[1] > z.x && q[0] < z.x + z.bars).map((q) => q[2]),
          mid = see.length ? (Math.min(...see) + Math.max(...see)) / 2 : (lo + hi) / 2;
        z.top = Math.round(mid + n / 2);
      }
      z.top = Math.max(lo + n - 1, Math.min(hi, z.top));
      z.n = n;
      const top = z.top,
        bw = gw / z.bars,
        X0 = gx - z.x * bw;
      S.rollG = { gx, gy, gw, gh, kh, bw, X0, hi: top, len: pt.len };
      c.save();
      c.beginPath();
      c.rect(r.x + 2, gy, r.w - 4, gh);
      c.clip();
      for (let m = top - n; m <= top; m++) {
        const y = gy + (top - m) * kh,
          bk = NN[((m % 12) + 12) % 12].includes('#');
        c.fillStyle = bk ? '#1b2227' : '#222a30';
        c.fillRect(gx, y, gw, kh - 0.5);
      }
      const fine = bw > 150 ? 16 : bw > 60 ? 8 : 4;
      for (let i = Math.ceil(z.x * fine); i <= (z.x + z.bars) * fine; i++) {
        c.fillStyle = i % fine ? (i % (fine / 4) ? 'rgba(255,255,255,.03)' : 'rgba(255,255,255,.07)') : 'rgba(255,255,255,.2)';
        c.fillRect(X0 + (i * bw) / fine, gy, 1, gh);
      }
      H_(gx, gy, gw, gh, 'roll', { cur: pt.sung ? 'default' : 'copy', tip: pt.sung ? null : 'Click to add a note' });
      pt.notes.forEach(([t, d, m, v, , e], i) => {
        const X = X0 + t * bw,
          y = gy + (top - m) * kh,
          w = Math.max(3, d * bw - 1);
        if (X + w < gx || X > gx + gw || y + kh < gy || y > gy + gh) return;
        c.fillStyle = e === null ? hex(T[tr].color, 0.15) : hex(T[tr].color, 0.45 + 0.55 * v);
        rr(c, X + 0.5, y + 0.3, w, Math.max(2, kh - 1.2), 2);
        c.fill();
        if (e || e === null) {
          c.strokeStyle = e ? '#fff' : hex(T[tr].color, 0.6);
          c.lineWidth = 1;
          c.stroke();
        }
        if (w > 22 && kh >= 9)
          txt(c, NN[((Math.round(m) % 12) + 12) % 12], X + 5, y + kh / 2, '#12171a', F(Math.min(9.5, kh - 1), 650));
        const hx = Math.max(X, gx);
        H_(hx, y, Math.min(X + w, gx + gw) - hx, Math.max(4, kh), 'note', {
          i,
          x1: X + w,
          wide: w,
          cur: pt.sung ? 'ns-resize' : 'move',
          tip: pt.sung
            ? 'Drag up or down. Right-click to silence it.'
            : 'Drag to move, pull its end to stretch, right-click to delete',
        });
      });
      for (let m = top - n; m <= top; m++) {
        const y = gy + (top - m) * kh,
          k = ((m % 12) + 12) % 12,
          bk = NN[k].includes('#');
        c.fillStyle = bk ? '#1a1f23' : '#d9dfe2';
        c.fillRect(r.x + 2, y, 31, kh - 0.5);
        if (k === 0 && kh > 5) txt(c, `C${m / 12 - 1}`, r.x + 30, y + kh / 2, '#39434a', F(Math.min(9, kh), 600), 'right');
      }
      c.restore();
    }
  }
  if (show('mix')) {
    const r = L.mix;
    panel(c, r, 'Mixer');
    const n = R.length + 1,
      sw = (r.w - 8) / n,
      top = r.y + 28;
    S.mixG = [];
    const kr = Math.min(8.5, sw * 0.26),
      rowk = kr * 2 + 14;
    if (!V)
      txt(
        c,
        'top knob: reverb  ·  middle: echo  ·  bottom: brightness',
        r.x + r.w - 10,
        r.y + 12.5,
        C.dim,
        F(9.5),
        'right',
        r.w - 70,
      );
    for (let i = 0; i < n; i++) {
      const t = R[i],
        X = r.x + 4 + i * sw,
        m = t ? p.tracks[t.id] : p.master,
        cx = X + sw / 2,
        on = t && S.track === t.id && !V;
      c.fillStyle = on ? '#3b474f' : i % 2 ? '#2b343a' : '#2f3940';
      rr(c, X + 1, top, sw - 2, r.h - 32, 3);
      c.fill();
      c.fillStyle = t ? t.color : C.acc;
      c.fillRect(X + 1, top, sw - 2, 3);
      txt(c, t ? called(p, t.id) : 'Master', cx, top + 12, C.text, F(Math.min(9.5, sw / 4.1), 600), 'center', sw - 3);
      let y = top + 24 + kr;
      if (t)
        for (const [k, v] of [
          ['rev', m.rev],
          ['dly', m.dly],
          ['lp', m.lp],
        ]) {
          knob(c, cx, y, kr, v, k === 'rev' ? '#6fc3e8' : k === 'dly' ? '#c78bd0' : '#e6c35c');
          H_(X, y - kr - 3, sw, kr * 2 + 7, 'knob', {
            t: t.id,
            p: k,
            cur: 'ns-resize',
            tip: { rev: 'Reverb', dly: 'Echo', lp: 'Brightness' }[k],
          });
          y += rowk - 6;
        }
      const fy = top + 24 + kr + 3 * (rowk - 6) - 2,
        fh = r.y + r.h - 24 - fy,
        v2y = (d) => fy + fh * (1 - (d + 36) / 42);
      c.fillStyle = '#10161a';
      c.fillRect(cx - 7, fy, 3, fh);
      c.fillRect(cx + 3, fy, 6, fh);
      S.mixG[t ? t.i : TRACKS.length] = { x: cx + 3, y: fy, h: fh };
      const hy = v2y(Math.max(-36, m.vol));
      c.fillStyle = m.mute ? '#59666e' : '#dfe6ea';
      rr(c, cx - 12, hy - 4.5, 13, 9, 2);
      c.fill();
      c.fillStyle = '#39434a';
      c.fillRect(cx - 12, hy - 0.5, 13, 1);
      H_(X, fy - 5, sw, fh + 8, 'fader', { t: t?.id, h0: fh, cur: 'ns-resize', tip: 'Volume' });
      txt(c, m.vol <= -36 ? 'off' : m.vol.toFixed(0), cx, r.y + r.h - 12, C.dim, F(9.5, 600), 'center');
    }
  }
}

export function overlay(c, S, L) {
  // what moves: playhead, clock, lit steps, meters
  const p = S.p,
    b = S.bar,
    TOP = 48,
    P = L.play,
    x = xOf(S, L, b),
    sec = Math.max(0, (b - p.from) * barSec(p)),
    tot = (p.end - p.from) * barSec(p),
    f = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`,
    cy = (TOP - 4) / 2;
  txt(c, f(sec), S.lcd.x + 9, cy, C.led, MONO(17));
  if (S.lcd.w > 120) txt(c, `/ ${f(tot)}`, S.lcd.x + S.lcd.w - 9, cy + 0.5, C.dim, F(11, 600), 'right');
  else if (S.lcd.w > 90) txt(c, f(tot), S.lcd.x + S.lcd.w - 8, cy, C.dim, F(10.5, 600), 'right');
  if (x >= L.gx - 1 && x <= L.gx + L.gw) {
    c.fillStyle = C.acc;
    c.fillRect(x - 0.75, P.y + 14, 1.5, P.h - 14);
    c.beginPath();
    c.moveTo(x - 6, P.y + 11);
    c.lineTo(x + 6, P.y + 11);
    c.lineTo(x, P.y + 20);
    c.fill();
  }
  if (S.playing || L.video)
    for (const k of p.clips) {
      if (b < k.at || b >= k.at + k.len) continue;
      const y = L.gy + S.row[k.tr] * L.rowH;
      if (S.row[k.tr] == null) continue;
      if (!p.tracks[k.tr].mute) {
        c.fillStyle = T[k.tr].color;
        c.fillRect(P.x, y, 7, L.rowH - 1);
      }
      if (S.rollG && (!L.tabs || S.tab === 'roll') && (k.pat === S.pat || `voice:${k.id}` === S.pat)) {
        const g = S.rollG,
          q = k.pat ? (b - k.at + (k.src || 0)) % g.len : b - k.at,
          X = g.X0 + q * g.bw;
        if (X >= g.gx && X <= g.gx + g.gw) {
          c.fillStyle = C.acc;
          c.fillRect(X, g.gy, 1.5, g.gh);
        }
      }
      const pt = p.pats[k.pat];
      if (!pt) continue;
      const q = (((b - k.at + (k.src || 0)) % pt.len) + pt.len) % pt.len;
      if (L.rack && k.pat === S.beat && (!L.tabs || S.tab === 'rack')) {
        const g = S.rackG,
          i = Math.floor(q * stepsPer(pt));
        c.fillStyle = 'rgba(255,157,60,.28)';
        c.fillRect(g.sx + i * g.sw, g.y0 - 4, g.sw, g.rh * g.n + 3);
      }
    }
  if (S.mixG && S.lev && (!L.tabs || S.tab === 'mix'))
    S.mixG.forEach((g, i) => {
      const d = 20 * Math.log10((S.lev[i] || 0) + 1e-5),
        v = Math.max(0, Math.min(1, (d + 42) / 44));
      if (v <= 0) return;
      const h = g.h * v;
      c.fillStyle = d > -1 && i < TRACKS.length ? C.red : d > -9 ? '#e9d25a' : C.led;
      c.fillRect(g.x, g.y + g.h - h, 6, h);
    });
}
