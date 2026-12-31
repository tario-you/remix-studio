// The song library: what is hot, what he likes, and what is ready to remix. One row a song: hear it, hear its stems, remix it.
import { T } from './engine.js';
import { inside, isMix, stemName, wave } from './stempanel.js';
export function songLibrary({ mk, J, open, current, file, box, pause, silent, say, lyrics }) {
  const S = { lists: [], ready: [], jobs: {}, have: [], near: {}, tab: null, q: '', shown: false, timer: 0, want: null };
  let on = null, // { id, part, at, pad } what is playing
    spread = null, // the song whose stems are listed
    shown = [];
  const info = {}; // song id -> its stems
  let sung = {}, // song id -> its first line with what is typed
    typed = 0;
  const halt = () => {
    const pad = on?.pad;
    on = null;
    if (!pad) return;
    pad.pause();
    pad.removeAttribute('src'); // lets go of the line, so the server stops too
    pad.load();
  };
  const quiet = () => on && (halt(), rows());
  // a song, or one stem of it, from its best part or from a second of it
  const hear = (id, part, at) => {
    const same = at == null && on?.id === id && on.part === part;
    halt();
    if (!same) {
      pause();
      const from = S.ready.find((s) => s.id === id)?.start;
      if (at == null && part === 'song' && from != null) at = from;
      const pad = new Audio(
        `/api/songs/${id}/preview?part=${encodeURIComponent(part)}${at == null ? '' : `&at=${at.toFixed(2)}`}`,
      );
      pad.volume = silent ? 0 : 1;
      on = { id, part, at, pad };
      pad.onended = () => on?.pad === pad && quiet();
      pad.play().catch(() => {
        if (on?.pad !== pad) return;
        quiet();
        say('That did not play');
        setTimeout(() => say(''), 5000);
      });
    }
    rows();
  };
  // which song can be heard here, and the second of it
  const where = () =>
    on?.at != null
      ? { id: on.id, sec: on.at + on.pad.currentTime }
      : on
        ? { id: on.id, sec: (info[on.id]?.start ?? 0) + on.pad.currentTime }
        : null;
  const hearing = (id, part, name) => {
    const live = on?.id === id && on.part === part,
      b = mk('button', live ? 'hear on' : 'hear', live ? 'Stop' : 'Play');
    b.dataset.i = live ? '■' : '▶';
    b.dataset.k = `hear ${id} ${part}`;
    b.setAttribute('aria-label', `${live ? 'Stop' : 'Play'} ${name}`);
    b.onclick = () => hear(id, part);
    return b;
  };
  const own = (x) => ({ ...x, part: x.file, dur: x.sec, color: x.voice ? T.vocals.color : '#8aa0ac' });
  const spreadOut = async (id) => {
    spread = spread === id ? null : id;
    if (on && on.part !== 'song') halt();
    rows();
    if (!spread) return;
    try {
      const [d, p] = await Promise.all([
        J(`/api/songs/${id}/stems`),
        fetch(`/songs/${id}/peaks.bin`, { cache: 'no-store' }).then((r) => (r.ok ? r.arrayBuffer() : new ArrayBuffer(0))),
      ]);
      const all = new Uint8Array(p);
      info[id] = {
        from: d.from,
        start: d.start,
        real: d.real.map(own),
        songs: d.songs.map((x) => ({ ...x, rows: x.stems.map(own) })),
        cut: d.stems.map((s, i) => ({
          part: s,
          name: stemName(s),
          color: T[s].color,
          dur: d.dur,
          peaks: all.subarray(i * d.n, (i + 1) * d.n),
        })),
      };
    } catch (e) {
      spread = null;
      say(e.message);
      setTimeout(() => say(''), 5000);
    }
    rows();
  };
  const now = (x) =>
    on?.id === x.id && on.part === x.part ? ((on.at ?? Math.min(info[x.id].start, x.dur - 5)) + on.pad.currentTime) / x.dur : -1;
  const stems = (id, title) => {
    const w = mk('div', 'parts'),
      d = info[id];
    if (!d) return (w.append(mk('p', 'lead', 'Loading')), w);
    const one = (x) => {
      const r = mk('div', on?.id === id && on.part === x.part ? 'r on' : 'r'),
        t = mk('div', 't'),
        cv = mk('canvas', 'wave');
      t.append(mk('b', '', x.name));
      if (x.why) t.append(mk('p', '', x.why));
      cv.title = 'Click to play from there';
      cv.onclick = (e) => hear(id, x.part, (e.offsetX / cv.clientWidth) * x.dur);
      r.append(hearing(id, x.part, `${x.name} of ${title}`), t, cv);
      shown.push(Object.assign(x, { id, cv }));
      return r;
    };
    if (d.from) w.append(mk('p', 'lead', d.from));
    if (d.real.length) w.append(mk('h2', '', 'Real recordings'), ...d.real.map(one));
    for (const x of d.songs) w.append(...inside(mk, x, d.from), ...x.rows.map(one));
    if (d.real.length || d.songs.length)
      w.append(mk('h2', '', d.songs.length && isMix(d.from) ? 'This mix split into layers' : 'Split into layers'));
    w.append(...d.cut.map(one));
    return w;
  };
  const move = () => {
    const x = on && shown.find((x) => x.id === on.id && x.part === on.part);
    if (x?.cv.isConnected) wave(x.cv, x, now(x));
    requestAnimationFrame(move);
  };
  move();
  const read = async () => {
    Object.assign(S, await J('/api/library'));
    S.tab ??= S.lists[0]?.id || 'ready';
  };
  // a song still being split opens by itself the moment it is whole
  const get = async (x) => {
    S.want = x.key;
    await J(`/api/library/${x.key}`, { method: 'POST' });
    await tick();
  };
  const go = (id) => {
    hide();
    open(id);
  };
  const row = (x, id) => {
    const r = mk('div', id === current() ? 'r on' : 'r'),
      t = mk('div', 't'),
      j = S.jobs[x.key],
      ready = S.ready.some((s) => s.id === id);
    t.append(
      mk('b', '', x.title),
      mk(
        'p',
        '',
        [x.artist, x.plays && `${x.plays} views`, S.near[x.key] && `This is ${S.near[x.key]}`].filter(Boolean).join(' · '),
      ),
    );
    const l = sung[x.key];
    if (l && ready) {
      const b = mk('button', 'line');
      b.append(mk('i', '', '▶'), l.t);
      b.setAttribute('aria-label', `Play from: ${l.t}`);
      b.onclick = () => hear(id, 'song', Math.max(0, l.a - 0.25));
      t.append(b);
    }
    if (x.rank) r.append(mk('span', 'rank', x.rank));
    if (ready) r.append(hearing(id, 'song', x.title));
    r.append(t);
    const have = ready || S.have.includes(x.key),
      lost = j?.error && !have;
    if (!ready) {
      const soon = S.want === x.key ? 'Opens by itself in a few minutes' : '',
        said = lost
          ? 'Not found on any open site'
          : [j && !j.error ? j.step : have ? '' : 'Finding it', soon].filter(Boolean).join('. ');
      if (said) t.append(mk('p', lost ? '' : 'of', said));
    }
    if (have && S.want !== x.key) {
      const b = mk('button', ready ? 'use on' : 'use', id === current() ? 'Open now' : 'Remix');
      b.setAttribute('aria-label', `${b.textContent} ${x.title}`);
      b.onclick = () => (ready ? go(id) : get(x));
      if (ready) {
        const w = mk('button', 'use', 'Lyrics');
        w.dataset.k = `lyrics ${id}`;
        w.setAttribute('aria-label', `Lyrics of ${x.title}`);
        w.onclick = () => lyrics.show({ id, title: x.title }, sung[id]?.i ?? null);
        if (S.ready.find((s) => s.id === id)?.sung) r.append(w);
        const s = mk('button', spread === id ? 'use on' : 'use', 'Stems');
        s.dataset.k = `stems ${id}`;
        s.setAttribute('aria-expanded', spread === id);
        s.setAttribute('aria-label', `Stems of ${x.title}`);
        s.onclick = () => spreadOut(id);
        r.append(s);
      }
      b.dataset.k = `go ${id}`;
      r.append(b);
      if (ready && spread === id) r.append(stems(id, x.title));
    }
    if (lost) r.classList.add('gone');
    return r;
  };
  const rows = () => {
    const w = box.querySelector('.rows');
    if (!w) return;
    const focus = w.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    shown = [];
    const l = S.tab === 'ready' ? S.ready.map((s) => ({ ...s, key: s.id })) : S.lists.find((x) => x.id === S.tab)?.songs || [],
      q = S.q.toLowerCase().trim(),
      f = l.filter((x) => !q || sung[x.key] || `${x.title} ${x.artist || ''} ${x.album || ''}`.toLowerCase().includes(q));
    // what no site has goes to the end
    const lost = (x) => !!S.jobs[x.key]?.error && !S.have.includes(x.key) && !S.ready.some((s) => s.id === x.key);
    f.sort((a, b) => lost(a) - lost(b));
    w.replaceChildren(
      ...f.map((x) => row(x, x.key)),
      ...(f.length ? [] : [mk('p', 'lead', q ? 'Nothing matches.' : 'No songs yet.')]),
    );
    for (const x of shown) wave(x.cv, x, now(x));
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  };
  const draw = () => {
    const tabs = mk('div', 'sides'),
      q = mk('input', 'find'),
      add = mk('button', '', 'Add a file'),
      x = mk('button', '', 'Close'),
      top = mk('div', 'top'),
      w = mk('div', 'rows');
    for (const [k, l] of [
      ...S.lists.map((l) => [l.id, `${l.name} ${l.songs.length}`]),
      ['ready', `Ready to remix ${S.ready.length}`],
    ]) {
      const b = mk('button', S.tab === k ? 'on' : '', l);
      b.onclick = () => ((S.tab = k), draw());
      tabs.append(b);
    }
    Object.assign(q, { type: 'search', placeholder: 'Search the song, the singer or the lyrics', value: S.q });
    q.setAttribute('aria-label', 'Search songs');
    q.oninput = () => {
      S.q = q.value;
      rows();
      const me = ++typed;
      setTimeout(async () => {
        if (me !== typed) return;
        const l = S.q.trim() ? await J(`/api/lyrics?q=${encodeURIComponent(S.q)}`).catch(() => []) : [];
        if (me !== typed) return;
        sung = Object.fromEntries(l.map((x) => [x.id, x.lines[0]]));
        rows();
      }, 140);
    };
    add.onclick = () => (hide(), file());
    x.onclick = hide;
    top.append(q, add, x);
    box.replaceChildren(tabs, top, w);
    rows();
  };
  const tick = async () => {
    clearTimeout(S.timer);
    const was = S.ready.length;
    await read().catch(() => {});
    if (S.want && S.ready.some((s) => s.id === S.want)) {
      const k = S.want;
      S.want = null;
      return go(k);
    }
    if (!S.shown) return;
    // a new one is ready: the counts change too
    if (S.ready.length !== was && document.activeElement !== box.querySelector('.find')) draw();
    else rows();
    S.timer = setTimeout(tick, S.want || Object.values(S.jobs).some((j) => !j.error) ? 2000 : 15000);
  };
  const hide = () => {
    S.shown = false;
    halt();
    clearTimeout(S.timer);
    box.hidden = true;
  };
  const show = async () => {
    S.shown = true;
    await read();
    box.hidden = false;
    draw();
    tick();
  };
  return { S, show, hide, quiet, hear, where, playing: () => on, toggle: () => (S.shown ? hide() : show()) };
}
