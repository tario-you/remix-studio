// How a stem looks, and the songs inside a DJ mix: the same in the song list and in the Stems page of the open song.
import { T } from './engine.js';
export const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// what plays is the DJ mix itself, or, once that was found, the original of its main song
export const isMix = (from) => /^Split from the DJ mix/.test(from || '');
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
const TINT = ['#e0705f', '#5fa8d3', '#d9a24b', '#6fbf8f', '#8d7be0', '#d77fb4', '#7fb8b0', '#c4b454'];
// The songs a DJ mix is made of: a strip that shows when each is heard, then one card a song, which opens to its stems.
// With bits, the exact pieces of the original the DJ took, its stems play just that piece, round and round.
// s: { songs, mix (its seconds are those of what plays), dur, open: Set of the open ones, flip(i), row(stem, bit), hear(sec), pick(song, n) }
export function madeOf(mk, s) {
  const w = mk('div', 'made'),
    lanes = [],
    strip = mk('div', 'strip');
  if (s.mix)
    s.songs.forEach((x, i) =>
      (x.at || []).forEach(([a, b]) => {
        let n = lanes.findIndex((end) => end <= a + 0.3);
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
  if (lanes.length) {
    strip.style.height = `${lanes.length * 24 - 2}px`;
    strip.append(mk('i', 'head'));
    w.append(strip);
  }
  s.songs.forEach((x, i) => {
    const open = s.open.has(i),
      c = mk('div', open ? 'song open' : 'song'),
      h = mk('button', 'name'),
      t = mk('div', 'nm'),
      when = (x.at || []).map(([a, b]) => `${clock(a)}–${clock(b)}`).join(', ');
    c.style.setProperty('--c', s.mix ? TINT[i % 8] : 'transparent');
    t.append(mk('b', '', x.title), mk('span', '', (x.artist || '').replaceAll('/', ', ')));
    if (when) t.append(mk('em', '', s.mix ? when : `${when} in the DJ mix`));
    h.append(cover(mk, x.cover, x.title), t, mk('span', 'more', x.rows.length ? `${x.rows.length} parts` : 'Not found yet'));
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
  return w;
}
