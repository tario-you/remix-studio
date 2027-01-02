// The Stems page of the Sounds panel: every stem of the open song on its own, exactly as it was recorded or split.
// Real recordings that were found for the song (its voice, its instrumental) are listed first, from songs/ID/stems.json.
import { AS_NOTES } from './engine.js';
import { begins, inside, layer, loop, madeOf, recording, ringing, stem, wave } from './stemview.js';
const SR = 44100;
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
export function stemPanel({ revoice, S, mk, sides, mutate, id, pause, size, silent, say, newId }) {
  let on = null, // { key, pad, at0, url } the one that is playing
    info = {},
    of = null,
    wait = false,
    page = null, // which songs inside the mix, or its stems
    opened = new Set(),
    ask = 0;
  const load = async () => {
    of = id();
    info = await fetch(`/api/songs/${of}/stems`, { cache: 'no-store' })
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
  // from a second of it, or with a bit, that piece round and round
  const play = async (x, sec, bit) => {
    stop();
    pause();
    const me = ask,
      a = Math.max(0, Math.min(sec, x.dur - 1));
    try {
      let src = x.mix ? `/api/songs/${id()}/preview?part=mix&at=${a.toFixed(3)}` : `songs/${id()}/${x.file}`,
        url = null;
      if (x.pcm) {
        const r = await fetch(src, { headers: { Range: `bytes=${Math.floor(a * SR) * 4}-` } });
        if (!r.ok) throw new Error('That stem did not load');
        src = url = URL.createObjectURL(wav(await r.arrayBuffer()));
      }
      if (me !== ask) return url && URL.revokeObjectURL(url);
      const pad = bit
        ? loop(
            `/api/songs/${id()}/preview?part=${encodeURIComponent(x.stem || x.file)}&at=${bit.from.toFixed(3)}&to=${bit.to.toFixed(3)}`,
            silent,
            bit.to - bit.from,
          )
        : new Audio(src);
      pad.volume = silent ? 0 : 1;
      if (!x.pcm && !x.mix && !bit) pad.currentTime = a;
      on = { key: x.key, pad, url, at0: bit ? bit.from : x.pcm || x.mix ? a : 0 };
      if (!bit) pad.onended = () => on?.pad === pad && (stop(), rows());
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
      own = (r) => ({ ...recording(r), key: `real:${r.file}` }),
      real = (info.real || []).map(own),
      cut = S.song.stems.map((s, i) => ({
        ...layer(s),
        key: s,
        stem: s,
        pcm: true,
        file: `${s}.pcm`,
        dur: S.song.dur,
        peaks: S.peaks.subarray(i * n, (i + 1) * n),
      })),
      songs = (info.songs || []).map((x) => ({ ...x, rows: inside(x, info.from, own, cut) }));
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
  // what can be done with a stem: put it in the remix or take it out, or sing it in the real voice
  const button = (x) => {
    const swap = x.voice && !x.inner && info.swap;
    if (!x.stem && !swap) return null;
    const u = swap ? info.using === 'real' : used(x.stem),
      b = mk('button', u ? 'on' : '', swap && wait ? 'Changing' : u ? 'In remix' : 'Add');
    b.dataset.k = swap ? 'realvoice' : `use${x.key}`;
    b.setAttribute('aria-pressed', u);
    b.setAttribute('aria-label', u ? `Take ${x.name} out of the remix` : `Add ${x.name} to the remix`);
    if (!swap) b.onclick = () => (use(x.stem), rows());
    else {
      b.disabled = wait;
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
    }
    return b;
  };
  let shown = [];
  const row = (x, bit) => {
    x.bit = bit?.to ? bit : null;
    shown.push(x);
    const live = on?.key === x.key;
    return stem(mk, x, {
      live,
      play: () => (live ? (stop(), rows()) : play(x, x.inner ? begins(x) : hook(), x.bit)),
      seek: (s) => play(x, s),
      right: button(x),
      key: `stem${x.key}`,
    });
  };
  const rows = () => {
    const w = document.querySelector('#stems');
    if (!w) return;
    const { real, cut, songs } = list(),
      focus = document.activeElement?.dataset?.k,
      twice = real.some((x) => x.voice);
    shown = [];
    page = songs.length ? (page ?? 'made') : 'stems';
    const tabs = mk('div', 'kinds');
    if (songs.length)
      for (const [k, l] of [
        ['made', `${songs.length} song${songs.length > 1 ? 's' : ''} in this mix`],
        ['stems', 'Parts of the whole mix'],
      ]) {
        const b = mk('button', page === k ? 'on' : '', l);
        b.dataset.k = `page ${k}`;
        b.setAttribute('aria-pressed', page === k);
        b.onclick = () => ((page = k), rows());
        tabs.append(b);
      }
    w.replaceChildren(
      ...(songs.length ? [tabs] : []),
      ...(page === 'made'
        ? [
            madeOf(mk, {
              songs,
              dur: info.mix || S.song.dur,
              open: opened,
              flip: (i) => (opened.delete(i) || opened.add(i), rows()),
              row,
              pick: (x, n) => {
                info.songs[songs.indexOf(x)].use = n;
                const b = x.bits[n],
                  r = x.rows.find((r) => r.key === on?.key) || x.rows.find((r) => r.voice === (b?.part !== 'music')) || x.rows[0];
                play(r, begins(r), b);
              },
              hear: (s) =>
                info.mix
                  ? play({ key: 'mix', mix: true, dur: info.mix }, s)
                  : play(cut.find((x) => x.stem === 'vocals') || cut[0], s),
              little: info.little,
              alone: (x) => (on?.key === x.file ? (stop(), rows()) : play({ key: x.file, file: x.file, dur: 1e4 }, 0)),
              live: (x) => on?.key === x.file,
            }),
          ]
        : [
            ...real.filter((x) => x.voice).map((x) => row({ ...x, says: 'the original recording' })),
            ...cut.map((x) => row(twice && x.stem === 'vocals' ? { ...x, says: 'split out of the song' } : x)),
            ...real.filter((x) => !x.voice).map((x) => row(x)),
          ]),
    );
    for (const x of shown) draw(x.cv, x);
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus();
  };
  const tick = () => {
    const x = on && shown.find((x) => x.key === on.key);
    if (x?.cv.isConnected) draw(x.cv, x);
    const w = document.querySelector('#stems .made');
    if (w) ringing(w, on && (info.mix ? on.key === 'mix' : on.key === 'vocals') ? at() : null);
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
        page = null;
        opened = new Set();
        load().then(rows);
      }
      rows();
    },
  };
}
