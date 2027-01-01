// A song taken apart, as a small editor: every track in a row of its own, to hear alone, mute or turn up and down while it
// plays, its notes, and above them the words of whatever is sung or said right now.
import { layer, TINT, clock } from './stemview.js';
const VOICE = '#f0b35a',
  COLOR = { shout: VOICE, effect: '#62b6e8', drums: '#e08a5f', bass: '#8d7be0', tune: '#6fbf8f', rest: '#8f9ba3', echo: '#9fc4c0' },
  ORDER = ['voice', 'echo', 'shout', 'effect', 'drums', 'bass', 'tune', 'rest'],
  NO_WORDS = /\b(shouts?|chops?|voice|voices|vocal|vocals|choir|breath|laugh|words not clear|hum)\b|人声|切片/i,
  words = (s) => s.toLowerCase().match(/[\p{sc=Han}\p{sc=Hiragana}\p{sc=Katakana}\p{sc=Hangul}]|[\p{L}\p{N}']+/gu) || [],
  // the line already says what is shouted; one word chopped more often than it is sung is a line of its own
  same = (line, shout) => {
    const p = new Set(words(line)),
      q = new Set(words(shout));
    if (q.size === 1 && words(shout).length > words(line).filter((x) => q.has(x)).length) return false;
    return [...q].filter((x) => p.has(x)).length >= Math.min(p.size, q.size) * 0.5;
  },
  bytes = (s) => Uint8Array.from(atob(s || ''), (c) => c.charCodeAt(0)),
  top = (p) => p.reduce((a, b) => Math.max(a, b), 0);
// where a little bit is from, or how fast a beat is
const from = (x) => [x?.from?.title, x?.from?.artist, x?.bpm && `${Math.round(x.bpm)} beats a minute`].filter(Boolean).join(', ');

// what the server says of the tracks, and what is known of the songs and little bits in it, as rows and lines
export function model(d, { songs = [], little = [] }) {
  little = little.filter((x) => !(x.mark && /^(silence|no drums)$/i.test(x.t))); // a gap is no track: it plays nothing
  const raw = d.tracks.map((x) => ({ ...x, peaks: bytes(x.peaks) })),
    voice = raw.find((x) => x.kind === 'voice'),
    bit = (id) => little.find((x) => x.id.split(':')[1] === id),
    cells = new Int16Array(Math.ceil(d.dur * 100) + 1), // whose voice it is, each hundredth of a second: 0 nobody known
    who = [voice?.id],
    paint = (id, at) => {
      const n = who.push(id) - 1;
      for (const [a, b] of at) cells.fill(n, Math.round(a * 100), Math.round(b * 100));
    },
    rows = [];
  // where a voice can be heard: a breath between two lines is no gap
  const heard = (peaks, least = 3) => {
    const at = [];
    peaks.forEach((v, i) => {
      if (v < least) return;
      const a = i / d.fine,
        last = at.at(-1);
      if (last && a - last[1] < 1) last[1] = a + 1 / d.fine;
      else at.push([a, a + 1 / d.fine]);
    });
    return inside(at.filter(([a, b]) => b - a > 0.1));
  };
  const inside = (at) => (at || []).map(([a, b]) => [Math.max(0, a), Math.min(b, d.dur)]).filter(([a, b]) => b > a);
  // a marked place begins and ends where its track can be heard, and one with no sound is left out
  const loud = (id, at) => {
    const p = d.cut && raw.find((r) => r.id === id.split(':').at(-1))?.peaks;
    return inside(at).flatMap(([a, b]) => {
      if (!p) return [[a, b]];
      let i = Math.floor(a * d.fine),
        j = Math.min(p.length, Math.ceil(b * d.fine) + 1);
      while (i < j && p[i] < 2) i++;
      while (j > i && p[j - 1] < 2) j--;
      return i < j ? [[Math.max(a, i / d.fine - 0.04), Math.min(b, j / d.fine + 0.04)]] : [];
    });
  };
  if (voice) {
    const mine = songs.map((x, i) => ({ x, i, at: inside(x.at) })).filter(({ x, at }) => at.length && !(x.bits?.length && x.bits.every((b) => b.part === 'music')));
    for (const { i, at } of [...mine].reverse()) paint(`song:${i}`, at);
    // where one song is laid over another, the voice is the one whose words are sung
    const on = (i, t) => mine.some((m) => m.i === i && m.at.some(([a, b]) => t >= a && t < b)),
      sung = d.lines
        .filter((l) => l.song && !l.shout)
        .map((l) => ({ a: l.a, b: l.b, i: (mine.find(({ x, i }) => x.title === l.song && on(i, (l.a + l.b) / 2)) || mine.find(({ x }) => x.title === l.song))?.i }))
        .filter((l) => l.i != null)
        .sort((p, q) => p.a - q.a);
    sung.forEach((l, k) => {
      const from = k ? Math.min(l.a, (sung[k - 1].b + l.a) / 2) : l.a,
        to = sung[k + 1] ? Math.max(l.b, (l.b + sung[k + 1].a) / 2) : l.b,
        n = who.indexOf(`song:${l.i}`);
      for (let c = Math.round(from * 100); c < to * 100 && c < cells.length; c++) if ((c >= l.a * 100 && c < l.b * 100) || on(l.i, c / 100)) cells[c] = n;
    });
    for (const { x, i, at } of mine)
      rows.push({ id: `song:${i}`, kind: 'voice', t: x.title, says: `${(x.artist || '').replaceAll('/', ', ')} · voice`, color: TINT[i % 8], at, src: voice });
    // a shout without an audio track of its own yet is still in the voice, and is taken out of it here
    for (const x of little.filter((x) => x.voice && !(d.cut && raw.some((r) => r.id === x.id.split(':')[1])))) {
        paint(x.id, inside(x.at));
        rows.push({ id: x.id, kind: 'shout', t: x.t, says: from(x), color: COLOR.shout, at: inside(x.at), src: voice });
      }
  }
  const parts = []; // [from, to, whose], end to end
  for (let i = 1, a = 0; i <= cells.length; i++)
    if (i === cells.length || cells[i] !== cells[a]) {
      parts.push([a / 100, i === cells.length ? Infinity : i / 100, who[cells[a]]]);
      a = i;
    }
  // the notes of the voice go to whoever sings them
  const sings = (id) => d.notes[voice?.id] && { ...d.notes[voice.id], notes: d.notes[voice.id].notes?.filter((n) => who[cells[Math.min(cells.length - 1, Math.round((n[0] + n[1]) * 50))]] === id) };
  for (const r of rows) {
    r.peaks = r.src.peaks.map((v, i) => (who[cells[Math.min(cells.length - 1, i * (100 / d.fine))]] === r.id ? v : 0));
    r.notes = sings(r.id);
    if (r.kind === 'voice') r.at = heard(r.peaks);
    delete r.src;
  }
  for (const x of raw) {
    const known = d.cut ? bit(x.id) : null,
      plain = d.cut || x.id === 'mix' ? null : layer(x.id),
      left = x === voice && rows.some((r) => r.kind === 'voice'),
      own = x === voice ? x.peaks.map((v, i) => (who[cells[Math.min(cells.length - 1, i * (100 / d.fine))]] === x.id ? v : 0)) : x.peaks;
    rows.push({
      id: x.id,
      kind: x.kind,
      t: left ? 'Other singing' : known?.t || x.t || plain?.name,
      says: from(known) || (left ? '' : plain?.says) || '',
      color: x === voice ? '#e0705f' : plain?.color || COLOR[x.kind],
      at: x.kind === 'rest' ? heard(own, 6) : x === voice && d.cut ? heard(own) : x.at ? loud(x.id, x.at) : null,
      peaks: own,
      notes: x === voice ? sings(x.id) : d.notes[x.id],
      spare: left || x.kind === 'rest',
    });
  }
  // cut out of the mix, but not yet apart from it: to hear alone only
  for (const x of little)
    if (!rows.some((r) => r.id === x.id || (d.cut && r.id === x.id.split(':')[1])))
      rows.push({ id: x.id, kind: x.voice ? 'shout' : 'effect', t: x.t, says: from(x), color: x.voice ? COLOR.shout : COLOR.effect, at: inside(x.at), clip: x.file, notes: d.notes[x.id.split(':')[1]] });
  const show = rows
    .filter((r) => r.clip || (r.at ? r.at.length : top(r.peaks) > (r.spare ? 5 : 0))) // what is left over counts only when it can be heard
    .map((r, i) => ({ ...r, top: Math.max(8, r.peaks ? top(r.peaks) : 0), i }))
    .sort((a, b) => ORDER.indexOf(a.kind) - ORDER.indexOf(b.kind) || a.i - b.i);
  const colour = (l) => {
      if (l.shout) return { c: COLOR.shout, who: l.shout }; // a sampled voice, not the song under it
      const i = songs.findIndex((x) => x.title === l.song),
        j = i >= 0 ? i : songs.findIndex((x) => (x.at || []).some(([a, b]) => (l.a + l.b) / 2 >= a && (l.a + l.b) / 2 < b));
      return j < 0 ? {} : { c: TINT[j % 8], who: songs[j].title };
    },
    sung = d.lines.map((l) => ({ ...l, ...colour(l) })),
    said = little
      .filter((x) => x.voice && !NO_WORDS.test(x.t))
      .flatMap((x) => loud(x.id, x.at).map(([a, b]) => ({ a, b, t: x.t, c: COLOR.shout, who: x.from?.title || 'Shout' })))
      .filter((s) => !sung.some((l) => l.a < s.b && l.b > s.a && same(l.t, s.t)));
  return {
    dur: d.dur,
    fine: d.fine,
    rows: show,
    lines: [...sung, ...said].sort((a, b) => a.a - b.a || a.b - b.b),
    split: (id, a, b) => (id !== voice?.id || parts.length < 2 ? [[id, a, b]] : parts.filter(([p, q]) => p < b && q > a).map(([p, q, w]) => [w, Math.max(a, p), Math.min(b, q)])),
  };
}
const DRUM = ['hat', 'other', 'clap', 'snare', 'kick'];
// one track over the seconds in view: where it is, how loud, and up close its notes
function lane(cv, r, m, [a, b]) {
  const px = devicePixelRatio,
    w = (cv.width = Math.max(1, cv.clientWidth * px)),
    h = (cv.height = Math.max(1, cv.clientHeight * px)),
    g = cv.getContext('2d'),
    X = (t) => ((t - a) / (b - a)) * w;
  g.fillStyle = r.color;
  g.globalAlpha = 0.2;
  for (const [p, q] of r.at || []) if (q > a && p < b) g.fillRect(X(p), 0, Math.max(3 * px, X(q) - X(p)), h);
  const close = b - a <= 30,
    notes = close && r.notes?.notes?.filter((n) => n[1] > a && n[0] < b && (!r.at || r.at.some(([p, q]) => n[1] > p && n[0] < q))),
    hits = close && r.notes?.hits?.filter((n) => n[0] >= a && n[0] < b);
  if (r.peaks) {
    g.globalAlpha = notes?.length || hits?.length ? 0.22 : 0.95;
    const step = 2 * px;
    for (let x = 0; x < w; x += step) {
      let v = 0;
      const i = Math.floor((a + (x / w) * (b - a)) * m.fine),
        j = Math.max(i + 1, Math.floor((a + ((x + step) / w) * (b - a)) * m.fine));
      for (let k = i; k < j; k++) v = Math.max(v, r.peaks[k] || 0);
      const y = (v / r.top) * h * 0.92;
      if (y > 0.5) g.fillRect(x, (h - y) / 2, step - px * 0.5, y);
    }
  } else if (!close) {
    g.globalAlpha = 0.9;
    for (const [p, q] of r.at || []) g.fillRect(X(p), h * 0.25, Math.max(3 * px, X(q) - X(p)), h * 0.5);
  }
  if (notes?.length) {
    const all = r.notes.notes.map((n) => n[2]),
      lo = (r.lo ??= Math.min(...all)),
      hi = (r.hi ??= Math.max(...all)),
      u = Math.min(5 * px, (h - 4 * px) / (hi - lo + 1)),
      y = (n) => h - 2 * px - u - ((n - lo) / Math.max(1, hi - lo)) * (h - 4 * px - u);
    for (const [p, q, n, v] of notes) {
      g.globalAlpha = 0.55 + 0.45 * Math.min(1, v || 0);
      g.fillRect(X(p), y(n), Math.max(2 * px, X(q) - X(p) - px), Math.max(2.5 * px, u));
    }
  }
  for (const [t, k, v] of hits || []) {
    const n = Math.max(0, DRUM.indexOf(k)),
      u = h / DRUM.length;
    g.globalAlpha = 0.55 + 0.45 * Math.min(1, v || 0);
    g.fillRect(X(t), n * u + px, 4 * px, u - 2 * px);
  }
}
// how the tracks of a song are set: kept from one visit to the next, but for what is heard alone
export const levels = (id) => {
  const key = `tracks:${id}`,
    s = JSON.parse(localStorage.getItem(key) || '{}'),
    x = { mute: new Set(s.mute), vol: s.vol || {}, solo: new Set() };
  const keep = () => (x.mute.size || Object.keys(x.vol).length ? localStorage.setItem(key, JSON.stringify({ mute: [...x.mute], vol: x.vol })) : localStorage.removeItem(key));
  return Object.assign(x, {
    keep,
    of: (t) => (x.solo.size ? x.solo.has(t) : !x.mute.has(t)) ? (x.vol[t] ?? 1) : 0,
    loud: () => Object.values(x.vol).some((v) => v > 1),
    changed: () => x.mute.size + x.solo.size + Object.keys(x.vol).length > 0,
    reset: () => (x.mute.clear(), x.solo.clear(), (x.vol = {}), keep()),
  });
};
// The editor. s: { m: model, set: levels, play(sec), stop(), alone(row), live(row), heard() }
export function editor(mk, s) {
  const { m, set } = s,
    el = mk('div', 'desk'),
    bar = mk('div', 'bar'),
    big = mk('button', 'big'),
    time = mk('b', 'time'),
    zoom = mk('div', 'seg2'),
    reset = mk('button', 'reset', 'Reset'),
    feed = mk('div', 'feed'),
    body = mk('div', 'tracks'),
    needle = mk('i', 'needle'),
    has = m.rows.some((r) => r.notes?.notes?.length || r.notes?.hits?.length),
    SPAN = 12;
  let view = [0, m.dur],
    close = false,
    sec = null,
    last = -1,
    seen = 0, // how far the words are scrolled: lost each time the page around them is drawn again
    playing = false;
  const btn = (c, t, label) => {
    const b = mk('button', c, t);
    b.setAttribute('aria-label', label);
    return b;
  };
  const drawAll = () => m.rows.forEach((r) => r.cv.isConnected && lane(r.cv, r, m, view));
  const look = (a) => {
    const n = Math.max(0, Math.min(a, m.dur - SPAN));
    if (close && n !== view[0]) ((view = [n, n + SPAN]), drawAll(), place());
  };
  const place = () => {
    const p = sec == null ? -1 : (sec - view[0]) / (view[1] - view[0]);
    needle.hidden = p < 0 || p > 1;
    needle.style.setProperty('--p', p);
  };
  const setZoom = (on) => {
    close = on;
    view = on ? [Math.max(0, Math.min((sec ?? 0) - 0.5, m.dur - SPAN)), 0] : [0, m.dur];
    if (on) view[1] = view[0] + Math.min(SPAN, m.dur);
    el.classList.toggle('close', on);
    [...zoom.children].forEach((b, i) => (b.classList.toggle('on', !!i === on), b.setAttribute('aria-pressed', !!i === on)));
    drawAll();
    place();
  };
  zoom.append(btn('', 'Whole song', 'Show the whole song'), btn('', has ? 'Notes' : 'Up close', 'Show twelve seconds up close, with the notes'));
  [...zoom.children].forEach((b, i) => (b.onclick = () => setZoom(!!i)));
  big.onclick = () => s.toggle();
  reset.onclick = () => (set.reset(), s.levels(), sync());
  bar.append(big, time, zoom, reset);
  // the words
  for (const [i, l] of m.lines.entries()) {
    const b = mk('button', l.h ? 'fl h' : 'fl'),
      t = mk('span', 'w', l.t);
    if (l.en) t.append(mk('small', '', l.en));
    b.dataset.i = i;
    b.style.setProperty('--c', l.c || '#a3b0b8');
    b.setAttribute('aria-label', `Play from ${clock(l.a)}: ${l.t}`);
    b.append(mk('i', '', clock(l.a)), t, mk('em', '', l.who || ''));
    b.onclick = () => s.play(Math.max(0, l.a - 0.2));
    feed.append(b);
  }
  feed.onscroll = () => el.isConnected && (seen = feed.scrollTop);
  if (!m.lines.length) feed.append(mk('p', 'lead', 'No words found in this one.'));
  // the tracks
  for (const r of m.rows) {
    const w = mk('div', 'trk'),
      one = btn('pl', '▶', `Play ${r.t} alone`),
      nm = mk('div', 'nm'),
      cv = mk('canvas', 'lane');
    w.style.setProperty('--c', r.color);
    w.dataset.id = r.id;
    nm.append(mk('b', '', r.t));
    if (r.says) nm.append(mk('span', '', r.says));
    nm.title = [r.t, r.says].filter(Boolean).join(', ');
    one.title = 'Hear it alone';
    one.onclick = () => s.alone(r);
    w.append(one, nm);
    if (r.clip) w.append(mk('span', 'gap'));
    else {
      const mute = btn('mu', 'Mute', `Mute ${r.t}`),
        solo = btn('so', 'Solo', `Hear only ${r.t}`),
        v = mk('input', 'vol'),
        flip = (x) => () => (x.delete(r.id) || x.add(r.id), set.keep(), s.levels(), sync());
      Object.assign(v, { type: 'range', min: 0, max: 150, step: 5, value: Math.round((set.vol[r.id] ?? 1) * 100) });
      v.setAttribute('aria-label', `Volume of ${r.t}`);
      v.oninput = () => {
        if (+v.value === 100) delete set.vol[r.id];
        else set.vol[r.id] = v.value / 100;
        set.keep();
        s.levels();
        sync();
      };
      v.ondblclick = () => ((v.value = 100), v.oninput());
      mute.onclick = flip(set.mute);
      solo.onclick = flip(set.solo);
      w.append(mute, solo, v);
      Object.assign(r, { mute, solo, v });
    }
    cv.onclick = (e) => s.play(view[0] + (e.offsetX / cv.clientWidth) * (view[1] - view[0]));
    cv.title = 'Press to play from there';
    w.append(cv);
    Object.assign(r, { cv, w, one });
    body.append(w);
  }
  body.append(needle);
  body.addEventListener(
    'wheel',
    (e) => {
      if (!close || Math.abs(e.deltaX) <= Math.abs(e.deltaY)) return;
      e.preventDefault();
      look(view[0] + (e.deltaX / 500) * SPAN);
    },
    { passive: false },
  );
  const stick = mk('div', 'stick');
  stick.append(bar, feed);
  el.append(stick, body);
  // the buttons as things stand
  const sync = () => {
    big.textContent = playing ? '■' : '▶';
    big.setAttribute('aria-label', playing ? 'Stop' : 'Play');
    reset.hidden = !set.changed();
    for (const r of m.rows) {
      const only = r.clip ? s.live(r) : playing && set.solo.size === 1 && set.solo.has(r.id);
      r.one.textContent = only ? '■' : '▶';
      r.w.classList.toggle('only', only);
      if (r.clip) continue;
      r.w.classList.toggle('off', set.of(r.id) === 0);
      for (const [b, on] of [
        [r.mute, set.mute.has(r.id)],
        [r.solo, set.solo.has(r.id)],
      ])
        (b.classList.toggle('on', on), b.setAttribute('aria-pressed', on));
      const v = Math.round((set.vol[r.id] ?? 1) * 100);
      if (+r.v.value !== v) r.v.value = v;
      r.v.title = `${v}%`;
    }
  };
  // t: the second that is heard, or where it was stopped
  const tick = (t, on) => {
    if (on !== playing) ((playing = on), sync());
    if (t === sec) return;
    sec = t;
    time.textContent = `${clock(t ?? 0)} / ${clock(m.dur)}`;
    if (close && on && t != null && (t < view[0] || t > view[1] - 0.4)) look(t - 0.6);
    place();
    const k = t == null ? -1 : Math.floor(t * m.fine);
    for (const r of m.rows) {
      const now = t != null && (r.peaks ? Math.max(r.peaks[k] || 0, r.peaks[k + 1] || 0, r.peaks[k - 2] || 0) > r.top * 0.08 : r.at.some(([a, b]) => t >= a - 0.05 && t < b + 0.05));
      if (now !== r.now) ((r.now = now), r.w.classList.toggle('now', now));
    }
    let i = -1;
    m.lines.forEach((l, n) => {
      const b = feed.children[n],
        lit = t != null && t >= l.a - 0.15 && t < Math.max(l.b + 0.1, l.a + 0.7);
      if (lit !== !!l.lit) ((l.lit = lit), b.classList.toggle('lit', lit));
      if (t != null && l.a - 0.15 <= t) i = n;
    });
    if (i !== last) {
      last = i;
      const b = feed.children[Math.max(0, i)];
      if (b && !feed.matches(':hover')) feed.scrollTo({ top: b.offsetTop - (feed.clientHeight - b.offsetHeight) / 2, behavior: on ? 'smooth' : 'instant' });
    }
  };
  new ResizeObserver(() => el.isConnected && drawAll()).observe(body);
  setZoom(false);
  sync();
  time.textContent = `${clock(0)} / ${clock(m.dur)}`;
  const back = () => ((feed.scrollTop = seen), drawAll(), sync()); // on the page again
  return { el, tick, back };
}
