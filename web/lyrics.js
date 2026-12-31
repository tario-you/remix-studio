// The Lyrics page of the Sounds panel: what is sung in a song, line by line, and a search through the lyrics of every song.
// It shows the open song, or the one picked in the song list. songs/ID/lyrics.json holds the lines: a and b are the seconds
// a line is sung at, t its words, h: 1 where they are only what was heard, because no published lyric has them.
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export function lyricPanel({ mk, J, sides, id, title, library, remixAt, open, redraw }) {
  let pick = null, // { id, title } picked in the song list
    of = null,
    data = null,
    q = '',
    hits = null,
    ask = 0,
    wait = 0,
    goal = null, // the line to bring into view
    lit = -1;
  const song = () => pick || { id: id(), title: title() };
  const load = async () => {
    const s = song();
    of = s.id;
    data = null;
    const d = await fetch(`/songs/${s.id}/lyrics.json`, { cache: 'no-store' })
      .then((r) => (r.ok ? r.json() : null))
      .catch(() => null);
    if (of !== s.id) return;
    data = d || { lines: [], none: true };
    lit = -1;
    rows();
  };
  const find = (v) => {
    q = v;
    clearTimeout(wait);
    if (!q.trim()) {
      ask++;
      hits = null;
      return rows();
    }
    wait = setTimeout(async () => {
      const me = ++ask,
        r = await J(`/api/lyrics?q=${encodeURIComponent(q)}`).catch(() => []);
      if (me !== ask) return;
      hits = r;
      rows();
    }, 140);
  };
  // the second of the shown song that can be heard right now
  const at = () => {
    const w = library.where();
    if (w) return w.id === of ? w.sec : null;
    return of === id() ? remixAt() : null;
  };
  const press = (s, l) => {
    const w = library.where();
    if (w?.id === s && w.sec >= l.a - 0.6 && w.sec < l.b) library.quiet();
    else library.hear(s, 'song', Math.max(0, l.a - 0.25));
  };
  const marked = (t) => {
    const n = mk('span'),
      i = t.toLowerCase().indexOf(q.trim().toLowerCase());
    if (i < 0) return (n.append(t), n);
    n.append(t.slice(0, i), mk('mark', '', t.slice(i, i + q.trim().length)), t.slice(i + q.trim().length));
    return n;
  };
  const line = (s, l, i, found) => {
    const b = mk('button', l.h ? 'ln h' : 'ln');
    b.dataset.i = i;
    b.setAttribute('aria-label', `Play from ${clock(l.a)}: ${l.t}`);
    b.append(mk('i', '', clock(l.a)), found ? marked(l.t) : mk('span', '', l.t));
    b.onclick = () => press(s, l);
    return b;
  };
  const rows = () => {
    const w = document.querySelector('#lyrics');
    if (!w) return;
    if (hits) {
      const n = hits.reduce((a, h) => a + h.n, 0);
      w.replaceChildren(
        mk(
          'p',
          'lead',
          n
            ? `${n} ${n === 1 ? 'line' : 'lines'} in ${hits.length} ${hits.length === 1 ? 'song' : 'songs'}`
            : 'Nobody sings that.',
        ),
        ...hits.slice(0, 60).map((h) => {
          const r = mk('div', 'found'),
            b = mk('button', 'name', h.title);
          b.setAttribute('aria-label', `All the lyrics of ${h.title}`);
          b.onclick = () => show(h, h.lines[0].i);
          r.append(b, ...h.lines.map((l) => line(h.id, l, l.i, true)));
          if (h.n > h.lines.length) r.append(mk('p', '', `${h.n - h.lines.length} more in this song`));
          return r;
        }),
      );
      return;
    }
    const s = song(),
      top = mk('div', 'who');
    top.append(mk('b', '', s.title));
    if (s.id !== id()) {
      const b = mk('button', 'use on', 'Remix');
      b.setAttribute('aria-label', `Remix ${s.title}`);
      b.onclick = () => ((pick = null), open(s.id));
      top.append(b);
    }
    if (!data || of !== s.id) return w.replaceChildren(top, mk('p', 'lead', 'Loading'));
    const L = data.lines,
      from = (data.sheets || []).filter((x) => x.title).map((x) => (x.artist ? `${x.title} by ${x.artist}` : x.title));
    w.replaceChildren(
      top,
      mk(
        'p',
        'lead',
        data.none
          ? 'Not written down yet.'
          : L.length
            ? from.length
              ? `Lyrics of ${from.join(', ')}`
              : 'Written down by ear'
            : 'Nobody sings in this one.',
      ),
      ...L.map((l, i) => line(s.id, l, i)),
      ...(from.length && L.some((l) => l.h) ? [mk('p', 'lead', 'Grey lines are written down by ear and can be wrong.')] : []),
    );
    lit = -1;
    if (goal != null) {
      w.querySelector(`.ln[data-i="${goal}"]`)?.scrollIntoView({ block: 'center' });
      goal = null;
    }
  };
  const show = (s, i = null) => {
    pick = s.id === id() ? null : { id: s.id, title: s.title };
    q = '';
    hits = null;
    goal = i;
    ask++;
    redraw();
    const f = document.querySelector('#lyricfind');
    if (f) f.value = '';
    if (of === s.id && data) rows();
  };
  // the line being sung lights up, and stays in view
  const tick = () => {
    const w = document.querySelector('#lyrics');
    if (w && !hits && data && of === song().id) {
      const t = at(),
        L = data.lines;
      let i = -1;
      if (t != null)
        for (let k = 0; k < L.length && L[k].a - 0.25 <= t; k++)
          if (t < Math.max(L[k].b, Math.min(L[k + 1]?.a ?? 1e9, L[k].b + 1.5))) i = k;
      if (i !== lit) {
        w.querySelector('.ln.lit')?.classList.remove('lit');
        const n = i < 0 ? null : w.querySelector(`.ln[data-i="${i}"]`);
        n?.classList.add('lit');
        lit = i;
        const box = document.querySelector('#sounds');
        if (n && box && !w.matches(':hover')) {
          const r = n.getBoundingClientRect(),
            v = box.getBoundingClientRect();
          if (r.top < v.top + 120 || r.bottom > v.bottom - 60) box.scrollTop += r.top - v.top - v.height * 0.4;
        }
      }
    }
    requestAnimationFrame(tick);
  };
  tick();
  return {
    show,
    // another song was opened: its own lyrics again
    opened() {
      pick = null;
    },
    picked: () => pick?.id,
    list(n) {
      if (!n.querySelector('#lyrics')) {
        const w = mk('div'),
          f = mk('input', 'find');
        w.id = 'lyrics';
        f.id = 'lyricfind';
        Object.assign(f, { type: 'search', placeholder: 'Search the lyrics of every song', value: q });
        f.setAttribute('aria-label', 'Search the lyrics of every song');
        f.oninput = () => find(f.value);
        n.replaceChildren(mk('div'), f, w);
      }
      n.children[0].replaceWith(sides(mk));
      if (of !== song().id) load();
      rows();
    },
  };
}
