// The Stems page of the Sounds panel: every stem of the open song on its own, exactly as it was recorded or split.
// Real recordings that were found for the song (its voice, its instrumental) are listed first, from songs/ID/stems.json.
import { T, AS_NOTES } from './engine.js';
const SR = 44100,
  NAMES = { vocals: 'Vocals', air: 'Echo on the vocals', other: 'Strings and synths' };
const wav = (b) => {
  const h = new DataView(new ArrayBuffer(44)),
    s = (o, t) => [...t].forEach((c, i) => h.setUint8(o + i, c.charCodeAt(0)));
  s(0, 'RIFF');
  h.setUint32(4, 36 + b.byteLength, true);
  s(8, 'WAVEfmt ');
  h.setUint32(16, 16, true);
  h.setUint16(20, 1, true);
  h.setUint16(22, 2, true);
  h.setUint32(24, SR, true);
  h.setUint32(28, SR * 4, true);
  h.setUint16(32, 4, true);
  h.setUint16(34, 16, true);
  s(36, 'data');
  h.setUint32(40, b.byteLength, true);
  return new Blob([h, b], { type: 'audio/wav' });
};
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
// the heading of one song inside a mix of several, and where it is heard
// what plays is the DJ mix itself, or, once that was found, the original of its main song
export const isMix = (from) => /^Split from the DJ mix/.test(from || '');
export const inside = (mk, x, from) => {
  const h = mk('h2', '', x.artist ? `${x.title} by ${x.artist}` : x.title),
    at = (x.at || []).map(([a, b]) => `${clock(a)} to ${clock(b)}`).join(', ');
  return [
    h,
    ...(at ? [mk('p', 'lead', `${isMix(from) ? 'Heard' : 'In the DJ mix'} at ${at}`)] : []),
    ...(x.stems?.length ? [] : [mk('p', 'lead', 'No stems yet: no open copy of this song found.')]),
  ];
};
export const stemName = (s) => NAMES[s] || T[s].name.replace(' (real)', '');
// the shape of a stem, and how far it has played (now: 0 to 1, or -1)
export function wave(cv, x, now) {
  const w = (cv.width = Math.max(1, cv.clientWidth * devicePixelRatio)),
    h = (cv.height = 34 * devicePixelRatio),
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
    g.globalAlpha = (i * step) / w <= now ? 1 : 0.55;
    g.fillStyle = x.color;
    g.fillRect(i * step, (h - y) / 2, step - devicePixelRatio, y);
  }
  if (now >= 0) {
    g.globalAlpha = 1;
    g.fillStyle = '#ff9d3c';
    g.fillRect(now * w, 0, 2 * devicePixelRatio, h);
  }
}
export function stemPanel({ revoice, S, mk, sides, mutate, id, pause, size, silent, say, newId }) {
  let on = null, // { key, pad, at0, url } the one that is playing
    info = {},
    of = null,
    wait = false,
    ask = 0;
  const load = async () => {
    of = id();
    info = await fetch(`songs/${of}/stems.json`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}));
    if (info.swap) info.using = (await fetch(`songs/${of}/voice/using`, { cache: 'no-store' }).then((r) => r.text())).trim();
  };
  const hook = () => Math.max(0, S.song.t0 + ((S.song.hook?.[0] ?? 0) * 240) / S.song.bpm);
  const at = () => (on ? on.at0 + on.pad.currentTime : null);
  const stop = () => {
    ask++;
    if (!on) return;
    on.pad.pause();
    if (on.url) URL.revokeObjectURL(on.url);
    on = null;
  };
  const play = async (x, sec) => {
    stop();
    pause();
    const me = ask,
      a = Math.max(0, Math.min(sec, x.dur - 1));
    try {
      let src = `songs/${id()}/${x.file}`,
        url = null;
      if (x.pcm) {
        const r = await fetch(src, { headers: { Range: `bytes=${Math.floor(a * SR) * 4}-` } });
        if (!r.ok) throw new Error('That stem did not load');
        src = url = URL.createObjectURL(wav(await r.arrayBuffer()));
      }
      if (me !== ask) return url && URL.revokeObjectURL(url);
      const pad = new Audio(src);
      pad.volume = silent ? 0 : 1;
      if (!x.pcm) pad.currentTime = a;
      on = { key: x.key, pad, url, at0: x.pcm ? a : 0 };
      pad.onended = () => on?.pad === pad && (stop(), rows());
      await pad.play();
    } catch (e) {
      if (me !== ask) return;
      stop();
      say(e.message);
      setTimeout(() => say(''), 5000);
    }
    rows();
  };
  const list = () => {
    const n = S.song.peaks,
      own = (r) => ({ ...r, key: `real:${r.file}`, dur: r.sec, color: r.voice ? T.vocals.color : '#8aa0ac' }),
      real = (info.real || []).map(own),
      songs = (info.songs || []).map((x) => ({ ...x, rows: x.stems.map(own) })),
      cut = S.song.stems.map((s, i) => ({
        key: s,
        stem: s,
        pcm: true,
        file: `${s}.pcm`,
        name: stemName(s),
        color: T[s].color,
        dur: S.song.dur,
        peaks: S.peaks.subarray(i * n, (i + 1) * n),
      }));
    return { real, cut, songs };
  };
  const draw = (cv, x) => wave(cv, x, on?.key === x.key ? at() / x.dur : -1);
  // a part drawn as notes still plays the stem itself, until a note in it is changed: then it counts as in the remix too
  const lane = (s) => {
      const k = AS_NOTES[s];
      return k && S.p.clips.some((c) => c.tr === k && c.real) ? k : s;
    },
    heard = (k) => !S.p.tracks[k].hide && !S.p.tracks[k].mute && S.p.clips.some((c) => c.tr === k),
    used = (s) => heard(s) || (lane(s) !== s && heard(lane(s)));
  const use = (s) =>
    mutate(() => {
      const p = S.p,
        yes = !used(s),
        k = lane(s),
        notes = p.tracks[AS_NOTES[s]];
      if (!yes) for (const q of new Set([s, k])) p.tracks[q].mute = true;
      else {
        Object.assign(p.tracks[k], { hide: false, mute: false });
        if (k === s && notes) notes.mute = true; // your own notes for this part go quiet, so it is not heard twice
        if (!p.clips.some((c) => c.tr === k)) {
          const seen = new Set();
          for (const c of p.clips.filter((c) => c.band != null && !seen.has(c.at) && seen.add(c.at)))
            p.clips.push({ id: newId(), tr: k, at: c.at, len: c.len, src: c.band + (c.src || 0) });
        }
      }
      size();
    });
  const row = (x) => {
    const live = on?.key === x.key,
      r = mk('div', live ? 'r on' : 'r'),
      h = mk('button', live ? 'hear on' : 'hear', live ? 'Stop' : 'Play'),
      t = mk('div', 't'),
      cv = mk('canvas', 'wave');
    h.dataset.i = live ? '■' : '▶';
    h.dataset.k = `stem${x.key}`;
    h.setAttribute('aria-label', `${live ? 'Stop' : 'Play'} ${x.name} on its own`);
    h.onclick = () => (on?.key === x.key ? (stop(), rows()) : play(x, hook()));
    t.append(mk('b', '', x.name));
    if (x.why) t.append(mk('p', '', x.why));
    r.append(h, t);
    if (x.stem) {
      const u = used(x.stem),
        b = mk('button', u ? 'use on' : 'use', u ? 'In the remix' : 'Add');
      b.dataset.k = `use${x.key}`;
      b.setAttribute('aria-label', u ? `Take ${x.name} out of the remix` : `Add ${x.name} to the remix`);
      b.onclick = () => (use(x.stem), rows());
      r.append(b);
    }
    if (x.voice && info.swap) {
      const u = info.using === 'real',
        b = mk('button', u ? 'use on' : 'use', wait ? 'Changing' : u ? 'In the remix' : 'Use this');
      b.dataset.k = 'realvoice';
      b.disabled = wait;
      b.setAttribute('aria-label', u ? 'Go back to the voice split out of the song' : 'Use the real voice in the remix');
      b.onclick = async () => {
        stop();
        wait = true;
        rows();
        try {
          await revoice(u ? 'split' : 'real');
          info.using = u ? 'split' : 'real';
        } catch (e) {
          say(e.message);
          setTimeout(() => say(''), 5000);
        }
        wait = false;
        rows();
      };
      r.append(b);
    }
    cv.title = 'Click to play from there';
    cv.onclick = (e) => play(x, (e.offsetX / cv.clientWidth) * x.dur);
    r.append(cv);
    x.cv = cv;
    return r;
  };
  let shown = [];
  const rows = () => {
    const w = document.querySelector('#stems');
    if (!w) return;
    const { real, cut, songs } = list(),
      focus = document.activeElement?.dataset?.k;
    shown = [...real, ...songs.flatMap((x) => x.rows), ...cut];
    w.replaceChildren(
      ...(info.from ? [mk('p', 'lead', info.from)] : []),
      ...(real.length ? [mk('h2', '', 'Real recordings'), ...real.map(row)] : []),
      ...songs.flatMap((x) => [...inside(mk, x, info.from), ...x.rows.map(row)]),
      ...(real.length || songs.length
        ? [mk('h2', '', songs.length && isMix(info.from) ? 'This mix split into layers' : 'Split into layers')]
        : []),
      ...cut.map(row),
    );
    for (const x of shown) draw(x.cv, x);
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus();
  };
  const tick = () => {
    const x = on && shown.find((x) => x.key === on.key);
    if (x?.cv.isConnected) draw(x.cv, x);
    requestAnimationFrame(tick);
  };
  tick();
  return {
    stop() {
      if (!on) return void ask++;
      stop();
      rows();
    },
    list(n) {
      if (!n.querySelector('#stems')) {
        const w = mk('div');
        w.id = 'stems';
        n.replaceChildren(mk('div'), w);
      }
      n.children[0].replaceWith(sides(mk));
      if (of !== id()) {
        stop();
        info = {};
        load().then(rows);
      }
      rows();
    },
  };
}
