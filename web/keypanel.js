// The Keyboards page of the Sounds panel: every sound with a play button and keys to try it on,
// and the riffs. Add puts one on the timeline as notes, on a track of its own.
import { lib, sound, loadKeys, middle, phraseOf, fit, Pad, SLOTS, SOUND_KINDS, RIFF_KINDS } from './keys.js';
const WHITE = [0, 2, 4, 5, 7, 9, 11],
  LETTERS = 'AWSEDFTGYHUJKOLP', // one computer key per note, laid out like a piano
  NAMES = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
export const homeOf = (name) => Math.max(0, NAMES.indexOf(name));
export function keyPanel({ S, mk, sides, mutate, player, grow, size, say, silent, newId, pause, cv }) {
  const pad = new Pad(silent),
    K = { tab: 'sounds', kind: { sounds: '', riffs: '' }, q: '', id: null, riff: null, with: {}, base: 60 };
  const now = () => sound(K.id || lib.sounds[0]?.id),
    plays = (r) => sound(K.with[r.id] || r.sound),
    base = (lo) => (K.base = Math.max(12, Math.min(96, 12 * Math.floor(lo / 12)))), // the C the keys start on
    tune = () => (S.p?.key || 0) + (S.song?.tune || 0),
    choose = (s) => {
      if (K.id === s.id) return;
      K.id = s.id;
      base(middle(s) - 6);
    };
  const trouble = (e) => (say(e.message), setTimeout(() => say(''), 5000));
  const hear = async (id, s, r) => {
    const same = pad.on?.id === id;
    choose(s);
    if (same) pad.stop();
    else {
      pause();
      base(Math.min(...r.notes.map((n) => n[2]))); // so the keys that light up are on screen
      pad.play(id, s, { ...r, show: light }, rows).catch((e) => (pad.stop(), trouble(e)));
    }
    top();
    rows();
  };
  // the song's own key where this lands, so the notes fit it
  const homeAt = (at) => {
    const c = S.p.clips.find((c) => c.src != null && !c.pat && !c.shot && at >= c.at && at < c.at + c.len),
      bar = c ? c.src + at - c.at : at;
    return homeOf((S.song.keys || []).findLast?.((k) => k[0] <= bar + 0.01)?.[1] ?? S.song.keys?.[0]?.[1]);
  };
  const put = (kind, x, bar) => {
    const s = kind === 'riff' ? plays(x) : x,
      r = kind === 'riff' ? x : phraseOf(x),
      at = Math.max(S.p.from, bar),
      f = fit(r, S.p.bpm, homeAt(at)),
      on = (k) => S.p.clips.filter((c) => c.tr === k),
      tr =
        SLOTS.find(
          (k) =>
            S.p.tracks[k].inst === s.id &&
            on(k).length &&
            on(k).every((c) => c.at >= at + f.bars - 1e-6 || c.at + c.len <= at + 1e-6),
        ) || SLOTS.find((k) => !on(k).length);
    if (!tr) return trouble(new Error('All eight keyboard tracks are in use'));
    pad.stop();
    mutate(() => {
      const pat = `k-${newId()}`,
        clip = { id: newId(), tr, at, len: f.bars, pat, src: 0 };
      S.p.pats[pat] = { name: r.name, tr, kind: 'notes', len: f.bars, notes: f.notes };
      S.p.clips.push(clip);
      Object.assign(S.p.tracks[tr], { inst: s.id, hide: false, mute: false });
      Object.assign(S, { sel: clip.id, track: tr, pat });
      grow();
      size();
    });
    rows();
  };
  const bar = () => Math.round(player().bar() * 4) / 4,
    // the keyboard track you last clicked, if it has notes
    picked = () => SLOTS.includes(S.track) && !S.p.tracks[S.track].hide && S.p.clips.some((c) => c.tr === S.track) && S.track;
  const swap = (s) => {
    const k = picked();
    if (k) mutate(() => (S.p.tracks[k].inst = s.id));
    rows();
  };

  // ---- the keys
  const down = (key, m) => {
      choose(now());
      pad.down(now(), key, m, tune()).catch(trouble);
      light();
    },
    up = (key) => (pad.up(key), light()),
    light = () => {
      const on = new Set([...pad.lit, ...[...pad.held.keys()].map((k) => k.m ?? held.get(k))]);
      for (const e of document.querySelectorAll('#keys i')) e.classList.toggle('lit', on.has(+e.dataset.m));
    },
    held = new Map(); // computer key -> its note
  const top = () => {
    const w = document.querySelector('#keytop');
    if (!w) return;
    const s = now(),
      oct = (d, l) => {
        const b = mk('button', '', d < 0 ? '−' : '+');
        b.setAttribute('aria-label', l);
        b.onclick = () => (base(K.base + 12 * d), top());
        return b;
      },
      h = mk('div', 'kname'),
      keys = mk('div');
    h.append(mk('b', '', s.name), oct(-1, 'Lower octave'), mk('span', '', `C${K.base / 12 - 1}`), oct(1, 'Higher octave'));
    keys.id = 'keys';
    keys.setAttribute('role', 'group');
    keys.setAttribute('aria-label', `Keys playing ${s.name}`);
    const whites = 15;
    let n = 0;
    for (let i = 0; i < 25; i++) {
      const white = WHITE.includes(i % 12),
        e = mk('i', white ? '' : 'bk', LETTERS[i] || '');
      e.dataset.m = K.base + i;
      e.style.left = `${((white ? n : n - 0.3) / whites) * 100}%`;
      e.style.width = `${((white ? 1 : 0.6) / whites) * 100}%`;
      if (white) n++;
      keys.append(e);
    }
    const touch = {}; // one finger or the mouse: slides from key to key
    const over = (e) => {
      const t = document.elementFromPoint(e.clientX, e.clientY)?.closest('#keys i'),
        m = t && +t.dataset.m,
        o = touch[e.pointerId];
      if (!o || o.m === m) return;
      if (o.key) up(o.key);
      Object.assign(o, { m, key: m == null ? null : { m } });
      if (o.key) down(o.key, m);
    };
    keys.onpointerdown = (e) => {
      e.preventDefault();
      keys.setPointerCapture(e.pointerId);
      touch[e.pointerId] = {};
      over(e);
    };
    keys.onpointermove = over;
    keys.onpointerup = keys.onpointercancel = (e) => {
      if (touch[e.pointerId]?.key) up(touch[e.pointerId].key);
      delete touch[e.pointerId];
    };
    w.replaceChildren(h, keys);
    light();
  };
  const typing = () => document.activeElement?.matches?.('input[type=search], select');
  addEventListener('keydown', (e) => {
    if (S.side !== 'keys' || document.querySelector('#sounds').hidden || typing() || e.metaKey || e.ctrlKey || e.altKey) return;
    if (e.code === 'KeyS' && S.sel && document.activeElement === cv) return; // splits the clip
    const i = LETTERS.indexOf(e.code.replace('Key', ''));
    if (e.code === 'KeyZ' || e.code === 'KeyX') {
      if (!e.repeat) (base(K.base + (e.code === 'KeyZ' ? -12 : 12)), top());
    } else if (e.code.startsWith('Key') && i >= 0) {
      if (!e.repeat && !held.has(e.code)) (held.set(e.code, K.base + i), down(e.code, K.base + i));
    } else return;
    e.preventDefault();
  });
  addEventListener('keyup', (e) => held.has(e.code) && (up(e.code), held.delete(e.code), light()));
  addEventListener('blur', () => ([...pad.held.keys()].forEach(up), held.clear(), light()));

  // ---- the rows
  const row = (kind, x) => {
    const s = kind === 'riff' ? plays(x) : x,
      id = `${kind}:${x.id}`,
      on = pad.on?.id === id,
      r = mk('div', on ? 'r on' : 'r'),
      h = mk('button', on ? 'hear on' : 'hear', on ? 'Stop' : 'Play'),
      t = mk('div', 't'),
      why = mk('p', '', x.zh ? `${x.zh} · ` : ''),
      a = mk('a', '', x.from),
      u = mk('button', 'use', 'Add'),
      ends = mk('div', 'ends');
    h.dataset.i = on ? '■' : '▶';
    h.setAttribute('aria-label', `${on ? 'Stop' : 'Hear'} ${x.name}`);
    h.onclick = () => {
      if (kind === 'riff') K.riff = x.id;
      hear(id, s, kind === 'riff' ? x : phraseOf(x));
    };
    Object.assign(a, { target: '_blank', rel: 'noreferrer' });
    if (x.url) a.href = x.url;
    why.append(a, ` · ${kind === 'riff' ? `${x.bars} bars, ${Math.round(x.bpm)} BPM` : x.how}`);
    t.append(mk('b', '', x.name), why);
    if (x.of) t.append(mk('p', 'of', [`${x.of} of 58 songs`, ...(lib.like[x.id] || []).slice(0, 2)].join(' · ')));
    if (kind === 'sound') t.onclick = (e) => e.target !== a && (choose(x), top(), rows());
    u.setAttribute('aria-label', `Add ${x.name} at the playhead`);
    u.onclick = () => put(kind, x, bar());
    if (kind === 'sound' && picked()) {
      const w = mk('button', S.p.tracks[picked()].inst === x.id ? 'on' : '', 'Swap');
      w.setAttribute('aria-label', `Play the selected track with ${x.name}`);
      w.onclick = () => swap(x);
      ends.append(w);
    }
    ends.append(u);
    r.draggable = true;
    r.ondragstart = (e) => e.dataTransfer.setData('text/x-keys', id);
    r.dataset.id = id;
    r.append(h, t, ends);
    if (kind === 'riff' && K.riff === x.id) {
      const l = mk('label', 'amt', 'Played on'),
        c = mk('select');
      c.append(
        ...lib.sounds.map((o) => {
          const p = mk('option', '', o.name);
          p.value = o.id;
          p.selected = o.id === s.id;
          return p;
        }),
      );
      c.onchange = () => {
        K.with[x.id] = c.value;
        pad.stop();
        c.blur();
        hear(id, sound(c.value), x);
      };
      l.append(c);
      r.append(l);
    }
    if (kind === 'sound' && now().id === x.id) r.classList.add('cur');
    return r;
  };
  const rows = () => {
    const w = document.querySelector('#keyrows');
    if (!w) return;
    const q = K.q.toLowerCase().trim(),
      all = lib[K.tab],
      l = all.filter(
        (x) =>
          (!K.kind[K.tab] || x.kind === K.kind[K.tab]) &&
          (!q ||
            `${x.name} ${x.zh || ''} ${x.from || ''} ${x.kind} ${(lib.like[x.id] || []).join(' ')}`.toLowerCase().includes(q)),
      ),
      focus = document.activeElement?.getAttribute?.('aria-label');
    w.replaceChildren(
      ...l.map((x) => row(K.tab === 'riffs' ? 'riff' : 'sound', x)),
      ...(l.length ? [] : [mk('p', 'lead', all.length ? 'Nothing matches.' : 'No riffs yet.')]),
    );
    if (focus && document.activeElement === document.body)
      w.querySelector(
        `[aria-label="${CSS.escape(focus.replace(/^(Hear|Stop) /, (m) => (m === 'Hear ' ? 'Stop ' : 'Hear ')))}"]`,
      )?.focus({
        preventScroll: true,
      });
  };
  const list = (n) => {
    if (!document.querySelector('#keyrows')) {
      const q = mk('input', 'find'),
        t = mk('div'),
        w = mk('div');
      Object.assign(q, { type: 'search', placeholder: 'Search the sound or the song', value: K.q });
      q.setAttribute('aria-label', 'Search keyboards');
      q.oninput = () => ((K.q = q.value), rows());
      t.id = 'keytop';
      w.id = 'keyrows';
      n.replaceChildren(mk('div'), t, mk('div'), q, mk('div', 'kinds'), w);
    }
    if (K.id == null && lib.sounds.length) choose(lib.sounds[0]);
    n.children[0].replaceWith(sides(mk));
    const seg = mk('div', 'sides');
    seg.append(
      ...[
        ['sounds', 'Sounds'],
        ['riffs', 'Riffs'],
      ].map(([k, l]) => {
        const b = mk('button', K.tab === k ? 'on' : '', `${l} ${lib[k].length}`);
        b.onclick = () => ((K.tab = k), list(n));
        return b;
      }),
    );
    n.children[2].replaceWith(seg);
    n.children[4].replaceChildren(
      ...(K.tab === 'riffs' ? RIFF_KINDS : SOUND_KINDS).flatMap(([k, l]) => {
        const m = lib[K.tab].filter((x) => !k || x.kind === k).length;
        if (!m) return [];
        const b = mk('button', K.kind[K.tab] === k ? 'on' : '', `${l} ${m}`);
        b.onclick = () => ((K.kind[K.tab] = k), list(n));
        return [b];
      }),
    );
    top();
    rows();
  };
  const find = (id) => {
    const [kind, ...x] = id.split(':');
    return [kind, lib[`${kind}s`]?.find((a) => a.id === x.join(':'))];
  };
  setInterval(async () => {
    if (document.visibilityState === 'visible' && S.side === 'keys' && (await loadKeys()))
      list(document.querySelector('#sounds'));
  }, 15000);
  return { K, lib, pad, list, rows, put, swap, find, load: loadKeys, stop: () => pad.stop() };
}
