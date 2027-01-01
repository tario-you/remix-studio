// How a stem looks, and the songs inside a DJ mix: the same in the song list and in the Stems page of the open song.
import { T } from './engine.js';
export const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// a stem's name and what is in it, in plain words
const PLAIN = {
    vocals: ['Voice', 'just the singing'],
    air: ['Echo', 'around the voice'],
    piano: ['Piano', ''],
    guitar: ['Guitar', ''],
    other: ['Strings and synths', ''],
    bass: ['Bass', 'the low notes'],
    drums: ['Drums', 'the beat'],
  },
  FOUND = {
    Voice: ['Voice', 'just the singing', 'vocals'],
    'Lead voice': ['Voice', 'the main singer', 'vocals'],
    'Backing voices': ['Backing voices', 'the harmonies', 'air'],
    Instrumental: ['Music', 'everything but the voice', 'other'],
    'Instrumental with backing voices': ['Music', 'everything but the main voice', 'other'],
    Music: ['Instruments', 'everything but voice, drums and bass', 'other'],
    Drums: ['Drums', 'the beat', 'drums'],
    Bass: ['Bass', 'the low notes', 'bass'],
  };
export const layer = (s) => ({ name: PLAIN[s]?.[0] || T[s].name, says: PLAIN[s]?.[1] || '', color: T[s].color });
// the parts of a song in the mix: its own files, or, where the page's layers were split from that very song, those layers: from
// its original, or from this file, which is the song itself (x.self)
// (x: the song, from: what the page was split from, own: a file as a part, cut: the page's layers as parts)
export const inside = (x, from, own, cut) => {
  if (x.stems.length) return x.stems.map((r) => ({ ...own(r), inner: true }));
  const its = `Split from the original recording: ${x.title} by ${(x.artist || '').split('/')[0]}`;
  return x.self || (x.artist && from?.startsWith(its))
    ? cut.filter((c) => c.peaks.some((v) => v > 7)).map((c) => ({ ...c, inner: true, voice: c.name === 'Voice' }))
    : [];
};
export const recording = (x) => {
  const [name, says, like] = FOUND[x.name] || [x.name, '', x.voice ? 'vocals' : 'other'];
  return { ...x, name, says, color: T[like].color, dur: x.sec };
};
// what there is to hear of a song: the real recordings, and of the split layers what those do not already give
export const best = (real, cut) => {
  const main = real.some((x) => x.voice && x.name === 'Voice');
  return [...real.filter((x) => x.voice), ...cut.filter((x) => x.name !== 'Voice' || !main), ...real.filter((x) => !x.voice)];
};
// the cover of a song, or its first letter on a colour of its own
const had = new Set();
export const cover = (mk, src, title) => {
  const c = mk('span', 'cover');
  if (src) {
    const i = new Image();
    // one that was shown before is there at once, or it would blink each time the list is drawn again
    const quick = had.has(src);
    Object.assign(i, { alt: '', loading: quick ? 'eager' : 'lazy', decoding: quick ? 'sync' : 'auto', draggable: false, src });
    i.onload = () => had.add(src);
    i.onerror = () => i.remove();
    c.append(i);
  }
  let h = 0;
  for (const x of title || '') h = (h * 31 + x.codePointAt(0)) % 360;
  c.style.setProperty('--h', h);
  c.dataset.t = [...(title || '?').replace(/^[^\p{L}\p{N}]+/u, '')][0]?.toUpperCase() || '♪';
  return c;
};
// the shape of a stem, and how far it has played (now: 0 to 1, or -1)
export function wave(cv, x, now) {
  const w = (cv.width = Math.max(1, cv.clientWidth * devicePixelRatio)),
    h = (cv.height = Math.max(1, cv.clientHeight * devicePixelRatio)),
    g = cv.getContext('2d'),
    step = 3 * devicePixelRatio,
    p = x.peaks || [],
    top = (x.top ||= Math.max(
      8,
      p.reduce((a, b) => Math.max(a, b), 0),
    ));
  for (let i = 0; i * step < w; i++) {
    const a = Math.floor(((i * step) / w) * p.length),
      z = Math.max(a + 1, Math.floor((((i + 1) * step) / w) * p.length));
    let m = 0;
    for (let k = a; k < z; k++) m = Math.max(m, p[k] || 0);
    const y = Math.max(devicePixelRatio, (m / top) * h);
    const f = (i * step) / w;
    g.globalAlpha = x.bit ? (f >= x.bit.from / x.dur - 0.004 && f <= x.bit.to / x.dur ? 1 : 0.16) : f <= now ? 1 : 0.5;
    g.fillStyle = x.color;
    g.fillRect(i * step, (h - y) / 2, step - devicePixelRatio, y);
  }
  if (now >= 0) {
    g.globalAlpha = 1;
    g.fillStyle = '#fff';
    g.fillRect(now * w, 0, 2 * devicePixelRatio, h);
  }
}
// one stem: play it, see its shape, press the shape to jump there. right: what else can be done with it.
export function stem(mk, x, { live, play, seek, right, key }) {
  const r = mk('div', live ? 'stem on' : 'stem'),
    b = mk('button', 'pl', live ? '■' : '▶'),
    n = mk('div', 'nm'),
    cv = mk('canvas', 'wave');
  b.dataset.k = key;
  b.setAttribute('aria-label', `${live ? 'Stop' : 'Play'} ${x.name}`);
  b.onclick = play;
  n.append(mk('b', '', x.name));
  if (x.says) n.append(mk('span', '', x.says));
  cv.title = 'Press to play from there';
  cv.onclick = (e) => seek((e.offsetX / cv.clientWidth) * x.dur);
  r.style.setProperty('--c', x.color);
  r.append(b, n, cv);
  if (right) r.append(right);
  x.cv = cv;
  return r;
}
// a bit of a stem, round and round without a gap; as much of an Audio element as is needed here
export function loop(src, silent, sec) {
  let c, n, t0, off;
  if (sec > 20) {
    // too long to wait for: it streams, and starts over at its end
    const pad = new Audio(src);
    pad.volume = silent ? 0 : 1;
    pad.addEventListener('ended', () => (pad.load(), pad.play().catch(() => {})));
    return pad;
  }
  return {
    async play() {
      c = new AudioContext();
      const b = await fetch(src).then((r) => (r.ok ? r.arrayBuffer() : Promise.reject(new Error())));
      if (off) return;
      const d = await c.decodeAudioData(b),
        g = c.createGain();
      if (off) return;
      n = new AudioBufferSourceNode(c, { buffer: d, loop: true });
      g.gain.value = silent ? 0 : 1;
      n.connect(g).connect(c.destination);
      n.start();
      t0 = c.currentTime;
    },
    pause() {
      off = true;
      n?.stop();
      c?.close();
    },
    get currentTime() {
      return n ? (c.currentTime - t0) % n.buffer.duration : 0;
    },
    removeAttribute() {},
    load() {},
  };
}
// where a stem begins to be heard
export const begins = (x) => {
  const p = x.peaks || [],
    top = p.reduce((a, b) => Math.max(a, b), 0),
    i = p.findIndex((v) => v > top * 0.3);
  return i > 0 ? Math.max(0, (i / p.length) * x.dur - 0.3) : 0;
};
export const TINT = ['#e0705f', '#5fa8d3', '#d9a24b', '#6fbf8f', '#8d7be0', '#d77fb4', '#7fb8b0', '#c4b454'];
// The songs a DJ mix is made of: a strip that shows when each is heard, then one card a song, which opens to its stems.
// With bits, the exact pieces of the original the DJ took, its stems play just that piece, round and round.
// s: { songs, dur (of the mix), open: Set of the open ones, flip(i), row(stem, bit), hear(sec), pick(song, n) }
export function madeOf(mk, s) {
  const w = mk('div', 'made'),
    lanes = [],
    strip = mk('div', 'strip');
  s.songs.forEach((x, i) =>
    (x.at || []).forEach(([a, end]) => {
      const b = Math.min(end, s.dur); // its seconds are rounded, and may reach past the end
      let n = lanes.findIndex((z) => z <= a + 0.3);
      if (n < 0) n = lanes.push(0) - 1;
      lanes[n] = b;
      const p = mk('button', 'seg', (b - a) / s.dur > 0.13 ? x.title : '');
      p.style.cssText = `left:${(a / s.dur) * 100}%;width:${((b - a) / s.dur) * 100}%;top:${n * 24}px;--c:${TINT[i % 8]}`;
      p.title = `${x.title}, ${clock(a)} to ${clock(b)}`;
      p.setAttribute('aria-label', `Play the mix from ${x.title}, ${clock(a)}`);
      p.onclick = () => s.hear(a);
      strip.append(p);
    }),
  );
  // the little bits, thinner, in lanes of their own under the songs
  const low = lanes.length * 24,
    thin = [],
    long = [],
    bits = (s.little || []).map((x) => ({ ...x, kind: kind(x) }));
  // his beat, bass and tunes run for long, so they lie at the bottom, each in a lane of its own
  for (const [x, a, b] of bits.flatMap((x) => x.at.map(([a, b]) => [x, a, b])).sort((p, q) => (p[0].kind > 1) - (q[0].kind > 1) || p[1] - q[1])) {
    const wide = Math.max(b, a + s.dur / 220); // a clap is short, and still has to be seen
    const on = x.kind > 1 ? long : thin;
    let n = on.findIndex((z) => z <= a);
    if (n < 0) n = on.push(0) - 1;
    on[n] = wide;
    const p = mk('button', x.kind < 2 ? 'seg thin' : 'seg thin long');
    p.style.cssText = `left:${(a / s.dur) * 100}%;width:${((wide - a) / s.dur) * 100}%;top:${low + (x.kind > 1 ? thin.length * 11 + n * 16 : n * 11)}px;--c:${KINDS[x.kind][1]}`;
    if (x.kind > 1 && (b - a) / s.dur > 0.08) p.textContent = x.t;
    p.title = `${x.t}, ${clock(a)}`;
    p.dataset.bit = x.id;
    p.dataset.a = a;
    p.dataset.b = b;
    p.setAttribute('aria-label', `Play the mix from ${x.t}, ${clock(a)}`);
    p.onclick = () => s.hear(Math.max(0, a - 0.4));
    strip.append(p);
  }
  if (lanes.length || bits.length) {
    strip.style.height = `${low - 2 + (bits.length ? thin.length * 11 + long.length * 16 + 2 : 0)}px`;
    strip.append(mk('i', 'head'));
    w.append(strip);
  }
  s.songs.forEach((x, i) => {
    const open = s.open.has(i),
      c = mk('div', open ? 'song open' : 'song'),
      h = mk('button', 'name'),
      t = mk('div', 'nm'),
      when = (x.at || []).map(([a, b]) => `${clock(a)}–${clock(b)}`).join(', ');
    c.style.setProperty('--c', TINT[i % 8]);
    t.append(mk('b', '', x.title), mk('span', '', (x.artist || '').replaceAll('/', ', ')));
    if (when) t.append(mk('em', '', when));
    h.append(cover(mk, x.cover, x.title), t, mk('span', 'more', x.rows.length ? `${x.rows.length} part${x.rows.length > 1 ? 's' : ''}` : 'Not found yet'));
    if (x.rows.length) h.append(mk('i', 'arrow', '›'));
    h.disabled = !x.rows.length;
    h.dataset.k = `inside ${i}`;
    h.setAttribute('aria-expanded', open);
    h.onclick = () => s.flip(i);
    c.append(h);
    if (open) {
      const n = x.use ?? 0,
        bit = x.bits?.[n],
        w = mk('div', 'bits');
      for (const [i, q] of (x.bits || []).entries()) {
        const b = mk('button', i === n ? 'bit on' : 'bit'),
          many = q.at?.length || 1;
        b.append(mk('b', '', q.t || (q.part === 'music' ? 'The tune' : `Bit ${i + 1}`)));
        b.append(
          mk('span', '', `${clock(q.from)}–${clock(q.to)} of the original${many > 1 ? `, ${many} times in the mix` : ''}`),
        );
        b.dataset.k = `bit ${i}`;
        b.setAttribute('aria-pressed', i === n);
        b.onclick = () => s.pick(x, i);
        w.append(b);
      }
      if (x.bits?.length) {
        const b = mk('button', n < 0 ? 'bit on' : 'bit');
        b.append(mk('b', '', 'Whole song'));
        b.dataset.k = 'bit whole';
        b.setAttribute('aria-pressed', n < 0);
        b.onclick = () => s.pick(x, -1);
        w.append(b);
      } else w.append(mk('p', 'lead', 'The exact bit the DJ used is not found yet, so this is the whole song.'));
      c.append(w, ...x.rows.map((r) => s.row(r, bit)));
    }
    w.append(c);
  });
  KINDS.forEach(([name, color], k) => {
    const some = bits.filter((x) => x.kind === k);
    if (some.length) w.append(mk('h2', '', name), rows(mk, s, some, color));
  });
  return w;
}
// what a DJ lays over and under the songs, in three groups, each with its colour
const KINDS = [
    ['Shouts and voices', '#f0b35a'],
    ['Effects and hits', '#62b6e8'],
    ['Beat and melodies', '#8f9ba3'],
  ],
  kind = (x) => (x.voice ? 0 : x.at.reduce((n, [a, b]) => n + b - a, 0) / x.at.length > 8 ? 2 : 1);
// a row for every little bit: play it alone, and press a block to hear the mix there
function rows(mk, s, bits, color) {
  const w = mk('div', 'few');
  w.style.setProperty('--c', color);
  for (const x of bits) {
    const r = mk('div', s.live(x) ? 'one on' : 'one'),
      b = mk('button', 'pl', s.live(x) ? '■' : '▶'),
      n = mk('div', 'nm'),
      l = mk('div', 'lane');
    b.dataset.k = `bit ${x.id}`;
    b.setAttribute('aria-label', `${s.live(x) ? 'Stop' : 'Play'} ${x.t}`);
    b.onclick = () => s.alone(x);
    n.append(mk('b', '', x.t));
    n.title = x.t;
    if (x.from) n.append(mk('span', '', [x.from.title, x.from.artist].filter(Boolean).join(', ')));
    for (const [a, z] of x.at) {
      const c = mk('button', 'blk');
      c.style.cssText = `left:${(a / s.dur) * 100}%;width:${((Math.max(z, a + s.dur / 160) - a) / s.dur) * 100}%`;
      c.title = clock(a);
      c.setAttribute('aria-label', `Play the mix from ${x.t}, ${clock(a)}`);
      c.onclick = () => s.hear(Math.max(0, a - 0.4));
      l.append(c);
    }
    r.dataset.bit = x.id;
    r.append(b, n, l);
    w.append(r);
  }
  return w;
}
// what sounds at second t of the mix lights up, on the strip and in the list
export const ringing = (w, t) => {
  const now = new Set();
  for (const p of w.querySelectorAll('.strip .thin')) {
    const yes = t != null && t >= +p.dataset.a - 0.05 && t <= +p.dataset.b + 0.1;
    p.classList.toggle('now', yes);
    if (yes) now.add(p.dataset.bit);
  }
  for (const r of w.querySelectorAll('.few .one')) r.classList.toggle('now', now.has(r.dataset.bit));
};
