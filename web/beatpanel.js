// The TikTok beats page of the Sounds panel: whole beats and single sounds, played over the song before you add them.
// Add puts the drums on the timeline as steps and the bass as notes.
import { BEATS, SINGLES, KINDS, STEP, kicks } from './beats.js';
export const OWN = ['tk', 'bounce', 'hichop']; // tracks only this page fills
const near = (pc, c) => Math.round(c) - 6 + ((((pc - Math.round(c) + 6) % 12) + 12) % 12);
export function beatPanel({ S, mk, sides, mutate, hear, only, player, grow, size, newId }) {
  const B = { q: '', kind: '', mine: [], like: {} },
    swap = {}; // a recorded sound on this computer that stands in for a made one
  // recordings and song names kept in songs/_beats, if there are any
  const load = async () => {
    const d = await fetch('/songs/_beats/beats.json', { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : {}))
      .catch(() => ({}));
    B.like = d.like || {};
    B.mine = d.sounds || [];
    for (const s of B.mine) {
      const like = STEP[s.for] || {};
      STEP[s.id] = { name: s.row || s.name, file: true, hold: like.hold, dips: like.dips };
      if (s.for && !swap[s.for]) swap[s.for] = s.id;
    }
  };
  const singles = () => [...B.mine, ...SINGLES],
    all = () => [...BEATS.map((b) => ({ ...b, kind: 'beat' })), ...singles()],
    find = (id) => all().find((x) => (x.kind === 'beat' ? `beat:${x.id}` : x.id) === id),
    key = (x) => (x.kind === 'beat' ? `beat:${x.id}` : x.id),
    real = (k) => swap[k] || k;

  // the chord the song has at this bar of the remix, as a pitch class
  const root = (p, bar) => {
    const over = (c) => bar >= c.at - 1e-6 && bar < c.at + c.len - 1e-6,
      c = p.clips.find((c) => c.band != null && over(c)) || p.clips.find((c) => c.tr === 'vocals' && !c.rev && over(c)),
      at = c ? (c.band ?? 0) + (c.src || 0) + bar - c.at : bar,
      l = S.song.chords;
    return l[Math.max(0, Math.min(l.length - 1, Math.floor(at * 2 + 0.02)))]?.[0] ?? 0;
  };
  const pat = (p, tr, name, x) => {
    const id = `${tr}-${newId()}`,
      used = Object.entries(p.pats).filter(([k, v]) => v.tr === tr && p.clips.some((c) => c.pat === k)),
      taken = new Set(used.map(([, v]) => v.name));
    let n = 1;
    while (tr === 'tk' && taken.has(n > 1 ? `${name} ${n}` : name)) n++;
    for (const [k, v] of Object.entries(p.pats))
      if (OWN.includes(v.tr) && !p.clips.some((c) => c.pat === k)) delete p.pats[k]; // nothing plays it any more
    p.pats[id] = { name: n > 1 ? `${name} ${n}` : name, tr, ...x };
    return id;
  };
  const show = (p, tr) => Object.assign(p.tracks[tr], { hide: false, mute: false });
  // make room on a track, so two beats never play at once
  const clear = (p, tr, a, b) => {
    for (const c of p.clips.filter((c) => c.tr === tr && c.at < b - 1e-6 && c.at + c.len > a + 1e-6)) {
      const end = c.at + c.len;
      if (end > b + 1e-6) p.clips.push({ ...c, id: newId(), at: b, len: end - b, src: (c.src || 0) + b - c.at });
      if (c.at < a - 1e-6) c.len = a - c.at;
      else p.clips = p.clips.filter((k) => k !== c);
    }
  };
  const clip = (p, tr, at, len, x) => {
    const c = { id: newId(), tr, at, len, src: 0, ...x };
    p.clips.push(c);
    show(p, tr);
    return c;
  };
  const steps = (p, name, rows, at, len) => {
    const res = 4 * kicks(p),
      r = Object.fromEntries(Object.entries(rows).map(([k, v]) => [real(k), [...v]]));
    clear(p, 'tk', at, at + len);
    return clip(p, 'tk', at, len, {
      pat: pat(p, 'tk', name, { kind: 'steps', len: 16 / res, res, dip: 0.8, kit: Object.keys(r), rows: r }),
    });
  };
  const bass = (p, name, l, at, len) => {
    const res = 4 * kicks(p),
      notes = [];
    for (let j = 0; j * (16 / res) < len - 1e-6; j++)
      for (const [s, d, up, v] of l) {
        const t = (j * 16 + s) / res;
        if (t < len - 1e-6) notes.push([t, d / res, near(root(p, at + t), 43 - p.key) + up, v]);
      }
    clear(p, 'bounce', at, at + len);
    return clip(p, 'bounce', at, len, { pat: pat(p, 'bounce', name, { kind: 'notes', len, notes }) });
  };
  const on = (l, v = 0.8) => Array.from({ length: 16 }, (_, i) => (l.includes(i) ? v * (l.length > 8 && i % 2 ? 0.55 : 1) : 0));
  // puts x into project p at bar `at`. Returns the clip to select
  const into = (p, x, at, len) => {
    const beat = 1 / kicks(p);
    if (x.kind === 'beat') {
      if (x.bass) bass(p, x.name, x.bass, at, len);
      else clear(p, 'bounce', at, at + len);
      return steps(p, x.name, x.rows, at, len);
    }
    if (x.bass) return bass(p, x.name, x.bass, at, len);
    if (x.fx) {
      const l = x.beats * beat,
        a = x.fx === 'air-up' ? Math.max(p.from, at - l) : at;
      return clip(p, 'fx', a, x.fx === 'air-up' ? Math.max(beat, at - a) : l, { fx: x.fx, src: undefined });
    }
    if (x.chop) {
      const z = S.song.chop?.midi ?? 64,
        res = 4 * kicks(p),
        notes = [];
      for (let j = 0; j * (16 / res) < len - 1e-6; j++)
        for (const [s, d, up, v] of x.chop) {
          const t = (j * 16 + s) / res;
          if (t < len - 1e-6) notes.push([t, d / res, near(root(p, at + t) + up, z + 12), v]);
        }
      clear(p, 'hichop', at, at + len);
      return clip(p, 'hichop', at, len, { pat: pat(p, 'hichop', 'High chop', { kind: 'notes', len, notes }) });
    }
    // one drum: into the beat that is already there, or a beat of its own
    const c = p.clips.find((c) => c.tr === 'tk' && !p.tracks.tk.hide && at >= c.at - 1e-6 && at < c.at + c.len - 1e-6),
      P = c && p.pats[c.pat];
    if (!P) return steps(p, x.name, { [x.id]: on(x.steps) }, at, len);
    if (P.rows[x.id]) return c;
    const kindOf = (k) => singles().find((s) => s.id === k)?.kind,
      was = x.kind !== 'hat' && P.kit.find((k) => kindOf(k) === x.kind); // a new kick or clap takes the old one's steps
    if (was) {
      P.kit[P.kit.indexOf(was)] = x.id;
      P.rows = { ...P.rows, [x.id]: P.rows[was] };
      delete P.rows[was];
    } else {
      P.kit.push(x.id);
      P.rows[x.id] = on(x.steps);
    }
    return c;
  };
  const put = (x, bar) => {
    const at = Math.max(1, Math.round(bar * 2) / 2);
    mutate(() => {
      const c = into(S.p, x, at, Math.max(1, Math.min(4, S.p.end - at)));
      Object.assign(S, { sel: c.id, track: c.tr });
      if (c.tr === 'tk') S.beat = c.pat;
      else if (c.pat) S.pat = c.pat;
      grow();
      size();
    });
    rows();
  };
  // the song as it is now, from the playhead, with this on it
  const over = (x) => () => {
    const p = structuredClone(S.p),
      air = x.fx === 'air-up' ? x.beats / kicks(p) : 0,
      len = x.kind === 'beat' || x.bass || x.chop ? 4 : 2,
      at = Math.max(1, Math.min(Math.floor(S.keep + 0.01), Math.floor(p.end) - len)) + air;
    into(p, x, at, len);
    if (p.loop) p.loop.on = false;
    return only(p, Math.max(p.from, at - air - (air ? 0.25 : 0)), at + (air ? 1 : len));
  };

  // a beat drawn small: kick, clap, hat, then the bass as bars
  const picture = (x) => {
    const e = mk('div', 'steps'),
      l = [...Object.values(x.rows).map((r) => r.map((v, i) => (v ? [i, 1] : null)).filter(Boolean)), x.bass || []];
    e.setAttribute('aria-hidden', 'true');
    e.append(
      ...l
        .filter((r) => r.length)
        .flatMap((r, j) =>
          r.map(([s, d]) => {
            const i = mk('i', r === x.bass ? 'lo' : '');
            i.style.cssText = `left:${(s / 16) * 100}%;width:${(d / 16) * 100}%;top:${j * 6}px`;
            return i;
          }),
        ),
    );
    e.style.height = `${l.filter((r) => r.length).length * 6}px`;
    return e;
  };
  const row = (x) => {
    const id = `tk:${key(x)}`,
      now = S.demo === id,
      r = mk('div', now ? 'r on' : 'r'),
      h = mk('button', now ? 'hear on' : 'hear', now ? (S.wait ? 'Loading' : 'Stop') : 'Play'),
      t = mk('div', 't'),
      u = mk('button', 'use', 'Add');
    h.dataset.i = now ? (S.wait ? '…' : '■') : '▶';
    h.dataset.k = id;
    h.setAttribute('aria-label', `${now ? 'Stop' : 'Hear'} ${x.name}`);
    h.onclick = () => hear(id, over(x));
    t.append(mk('b', '', x.name), mk('p', '', x.why));
    if (x.of) t.append(mk('p', 'of', [`${x.of} of 58 songs`, ...(B.like[x.id] || []).slice(0, 2)].join(' · ')));
    if (x.rows) t.append(picture(x));
    u.setAttribute('aria-label', `Add ${x.name} at the playhead`);
    u.onclick = () => put(x, player().bar());
    r.draggable = true;
    r.ondragstart = (e) => e.dataTransfer.setData('text/x-beat', key(x));
    r.dataset.id = key(x);
    r.append(h, t, u);
    return r;
  };
  const rows = () => {
    const w = document.querySelector('#beatrows');
    if (!w) return;
    const q = B.q.toLowerCase().trim(),
      focus = document.activeElement?.dataset?.k,
      l = all().filter(
        (x) =>
          (!B.kind || x.kind === B.kind) &&
          (!q || `${x.name} ${x.zh || ''} ${x.why} ${x.kind} ${(B.like[x.id] || []).join(' ')}`.toLowerCase().includes(q)),
      );
    w.replaceChildren(...l.map(row), ...(l.length ? [] : [mk('p', 'lead', 'Nothing matches.')]));
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  };
  const list = (n) => {
    if (!document.querySelector('#beatrows')) {
      const q = mk('input', 'find'),
        w = mk('div');
      Object.assign(q, { type: 'search', placeholder: 'Search beats and sounds', value: B.q });
      q.setAttribute('aria-label', 'Search beats and sounds');
      q.oninput = () => ((B.q = q.value), rows());
      w.id = 'beatrows';
      n.replaceChildren(mk('div'), q, mk('div', 'kinds'), w);
    }
    n.children[0].replaceWith(sides(mk));
    n.children[2].replaceChildren(
      ...KINDS.map(([k, l]) => {
        const b = mk('button', B.kind === k ? 'on' : '', `${l} ${all().filter((x) => !k || x.kind === k).length}`);
        b.onclick = () => ((B.kind = k), list(n));
        return b;
      }),
    );
    rows();
  };
  return { B, all, find, load, list, rows, put, over };
}
