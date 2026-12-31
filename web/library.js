// The songs: what is hot, what he likes, and all that can be remixed. A list with covers, and beside it the song that is
// picked: play it, remix it, hear its stems, read its lyrics. A DJ mix shows the songs it is made of.
import { begins, best, clock, cover, layer, loop, madeOf, recording, ringing, stem, wave } from './stemview.js';
export function songLibrary({ mk, J, open, current, file, box, pause, silent, say }) {
  const S = {
    lists: [],
    ready: [],
    jobs: {},
    have: [],
    near: {},
    covers: {},
    tab: null,
    q: '',
    shown: false,
    timer: 0,
    want: null,
  };
  let on = null, // { id, part, at, to, pad } what is playing
    pick = null, // the song on the right
    page = 'stems',
    goal = null, // the line of its lyrics to bring into view
    lit = -1,
    shown = [], // the stems drawn now
    opened = new Set(), // which songs inside the mix are open
    sung = {}, // song id -> its first line with what is typed
    typed = 0;
  const info = {}, // song id -> its stems
    words = {}; // song id -> its lyrics
  const halt = () => {
    const pad = on?.pad;
    on = null;
    if (!pad) return;
    pad.pause();
    pad.removeAttribute('src'); // lets go of the line, so the server stops too
    pad.load();
  };
  const quiet = () => on && (halt(), draw());
  // a song, or one stem of it, from its best part or from a second of it; with an end too, that piece round and round
  const hear = (id, part, at, to) => {
    const same = (at == null || to) && on?.id === id && on.part === part && on.to === to && (!to || on.at === at);
    halt();
    if (!same) {
      pause();
      const from = S.ready.find((s) => s.id === id)?.start;
      if (at == null && part === whole(id) && from != null) at = from;
      const src = `/api/songs/${id}/preview?part=${encodeURIComponent(part)}${at == null ? '' : `&at=${at.toFixed(3)}`}`,
        pad = to ? loop(`${src}&to=${to.toFixed(3)}`, silent, to - at) : new Audio(src);
      pad.volume = silent ? 0 : 1;
      on = { id, part, at, to, pad };
      if (!to) pad.onended = () => on?.pad === pad && quiet();
      pad.play().catch(() => {
        if (on?.pad !== pad) return;
        quiet();
        say('That did not play');
        setTimeout(() => say(''), 5000);
      });
    }
    draw();
  };
  // which song can be heard here, and the second of it
  const where = () => (on ? { id: on.id, sec: (on.at ?? info[on.id]?.start ?? 0) + on.pad.currentTime } : null);
  const isReady = (id) => S.ready.find((s) => s.id === id);
  // the song as it plays from its cover, from its bars and with the space bar: always the same recording
  const whole = (id) => isReady(id)?.whole || 'song';
  let rest = null; // where the space bar stopped it
  const space = () => {
    if (on) {
      const w = where();
      rest = on.part === whole(on.id) ? w : null;
      return quiet();
    }
    if (pick) hear(pick, whole(pick), rest?.id === pick ? rest.sec : undefined);
  };
  // what is known of a song, from whichever list has it
  const about = (id) => {
    const x = S.lists.flatMap((l) => l.songs).find((x) => x.key === id),
      r = isReady(id);
    return {
      id,
      title: x?.title || r?.title || '',
      artist: x?.artist || '',
      cover: S.covers[id],
      mix: r?.mix || 0,
      near: S.near[id],
    };
  };
  const seen = {}, // song id -> its stems as last read, to tell when they change
    songOf = (id) => J(`/api/songs/${id}/stems`);
  const load = async (id) => {
    const [d, p, l] = await Promise.all([
      songOf(id),
      fetch(`/songs/${id}/peaks.bin`, { cache: 'no-store' }).then((r) => (r.ok ? r.arrayBuffer() : new ArrayBuffer(0))),
      fetch(`/songs/${id}/lyrics.json`, { cache: 'no-store' })
        .then((r) => (r.ok ? r.json() : null))
        .catch(() => null),
    ]);
    const all = new Uint8Array(p),
      own = (x) => ({ ...recording(x), part: x.file }),
      was = info[id]?.songs || [],
      cut = d.stems.map((s, i) => ({ ...layer(s), part: s, dur: d.dur, peaks: all.subarray(i * d.n, (i + 1) * d.n) }));
    seen[id] = JSON.stringify(d);
    info[id] = {
      from: d.from,
      start: d.start,
      dur: d.dur,
      mix: d.mix, // seconds of the DJ's own file, where what plays is an original
      stems: best(d.real.map(own), cut),
      songs: d.songs.map((x) => ({ ...x, use: was.find((y) => y.title === x.title)?.use, rows: x.stems.map((r) => ({ ...own(r), inner: true })) })),
      little: d.little,
    };
    words[id] = l?.lines?.length ? l : null;
  };
  const choose = async (id, line = null) => {
    if (on && on.id !== id) halt();
    if (pick !== id) {
      pick = id;
      opened = new Set();
      page = line != null ? 'lyrics' : isReady(id)?.mix ? 'made' : 'stems';
    } else if (line != null) page = 'lyrics';
    goal = line;
    box.classList.add('picked');
    draw();
    side().scrollTop = 0;
    try {
      await load(id);
    } catch (e) {
      say(e.message);
      setTimeout(() => say(''), 5000);
    }
    if (pick === id) drawSide();
  };
  const now = (x) =>
    on?.id === pick && on.part === x.part ? ((on.at ?? Math.min(info[pick].start, x.dur - 5)) + on.pad.currentTime) / x.dur : -1;
  const one = (x, bit) => {
    x.bit = bit?.to ? bit : null;
    shown.push(x);
    const live = on?.id === pick && on.part === x.part;
    return stem(mk, x, {
      live,
      play: () =>
        x.bit ? hear(pick, x.part, x.bit.from, x.bit.to) : live ? quiet() : hear(pick, x.part, x.inner ? begins(x) : undefined),
      seek: (s) => hear(pick, x.part, s),
      key: `hear ${x.part}`,
    });
  };
  const play = (id, title, c) => {
    const live = on?.id === id && on.part === whole(id),
      b = mk('button', live ? 'art on' : 'art');
    b.dataset.k = `play ${id}`;
    b.setAttribute('aria-label', `${live ? 'Stop' : 'Play'} ${title}`);
    b.append(cover(mk, c, title), mk('i', '', live ? '■' : '▶'));
    b.onclick = (e) => {
      e.stopPropagation();
      hear(id, whole(id));
    };
    return b;
  };
  const lines = (id) => {
    const l = words[id],
      from = (l.sheets || []).filter((x) => x.title);
    return [
      ...l.lines.map((x, i) => {
        const b = mk('button', x.h ? 'ln h' : 'ln');
        b.dataset.i = i;
        b.setAttribute('aria-label', `Play from ${clock(x.a)}: ${x.t}`);
        b.append(mk('i', '', clock(x.a)), mk('span', '', x.t));
        b.onclick = () => {
          const w = where();
          if (w?.id === id && w.sec >= x.a - 0.6 && w.sec < x.b) quiet();
          else hear(id, 'song', Math.max(0, x.a - 0.25));
        };
        return b;
      }),
      ...(l.lines.some((x) => x.h)
        ? [
            mk(
              'p',
              'lead',
              from.length
                ? 'Grey lines are written down by ear and can be wrong.'
                : 'Written down by ear, so words can be wrong.',
            ),
          ]
        : []),
    ];
  };
  const side = () => box.querySelector('.side');
  const drawSide = () => {
    const w = side();
    if (!w) return;
    const focus = w.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    shown = [];
    lit = -1;
    if (!pick) return void w.replaceChildren(mk('p', 'lead none', 'Pick a song to hear its parts and read its lyrics.'));
    const a = about(pick),
      d = info[pick],
      top = mk('div', 'head'),
      t = mk('div', 'nm'),
      go = mk('button', 'go', pick === current() ? 'Back to your remix' : 'Remix this song'),
      back = mk('button', 'back', '‹ Songs');
    back.onclick = () => (box.classList.remove('picked'), halt(), draw());
    go.dataset.k = 'go';
    go.onclick = () => remix(pick);
    t.append(mk('h1', '', a.title), mk('p', '', a.artist.replaceAll('/', ', ')));
    if (a.mix) t.append(mk('p', 'tag', `DJ mix made of ${a.mix} ${a.mix === 1 ? 'song' : 'songs'}${d?.little.length ? ` and ${d.little.length} little bits` : ''}`));
    else if (a.near && !/^(the original song|DJ version)/.test(a.near)) t.append(mk('p', 'tag', `The original is ${a.near}`));
    t.append(go);
    top.append(play(pick, a.title, a.cover), t);
    const tabs = mk('div', 'tabs');
    for (const [k, l, yes] of [
      ['made', 'Songs in this mix', a.mix],
      ['stems', a.mix ? 'Parts of the whole mix' : 'Parts', true],
      ['lyrics', 'Lyrics', isReady(pick)?.sung],
    ]) {
      if (!yes) continue;
      const b = mk('button', page === k ? 'on' : '', l);
      b.dataset.k = `page ${k}`;
      b.setAttribute('aria-pressed', page === k);
      b.onclick = () => ((page = k), drawSide());
      tabs.append(b);
    }
    const body = mk('div', 'body');
    if (!d) body.append(mk('p', 'lead', 'Loading'));
    else if (page === 'lyrics' && words[pick]) body.append(...lines(pick));
    else if (page === 'made' && d.songs.length)
      body.append(
        madeOf(mk, {
          songs: d.songs,
          dur: d.mix || d.dur,
          open: opened,
          flip: (i) => (opened.delete(i) || opened.add(i), drawSide()),
          row: one,
          pick: (x, n) => {
            x.use = n;
            const part = on?.id === pick && x.rows.find((r) => r.part === on.part);
            halt();
            const b = x.bits[n],
              r = part || x.rows.find((r) => r.voice === (b?.part !== 'music')) || x.rows[0];
            if (b) hear(pick, r.part, b.from, b.to);
            else hear(pick, r.part, begins(r));
          },
          hear: (s) => hear(pick, d.mix ? 'mix' : 'song', s),
          little: d.little,
          alone: (x) => (on?.id === pick && on.part === x.file ? quiet() : hear(pick, x.file)),
          live: (x) => on?.id === pick && on.part === x.file,
        }),
      );
    else body.append(...d.stems.map((x) => one(x)));
    w.replaceChildren(back, top, tabs, body);
    for (const x of shown) wave(x.cv, x, now(x));
    if (goal != null && page === 'lyrics' && d) {
      w.querySelector(`.ln[data-i="${goal}"]`)?.scrollIntoView({ block: 'center' });
      goal = null;
    }
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  };
  // what plays moves: along its stem, along the mix, and from line to line
  const move = () => {
    if (S.shown && pick) {
      const x = on && shown.find((x) => x.part === on.part),
        w = where(),
        sec = w?.id === pick && on.part === 'song' ? w.sec : null;
      if (x?.cv?.isConnected && on.id === pick) wave(x.cv, x, now(x));
      const h = side()?.querySelector('.strip .head');
      if (h) {
        const { mix, dur } = info[pick],
          t = w?.id === pick && on.part === (mix ? 'mix' : 'song') ? w.sec : null;
        h.style.left = t == null ? '-9px' : `${(t / (mix || dur)) * 100}%`;
        ringing(side(), t);
      }
      const l = page === 'lyrics' && words[pick]?.lines;
      if (l) {
        const i = sec == null ? -1 : l.findLastIndex((x) => x.a - 0.25 <= sec);
        if (i !== lit) {
          side().querySelector('.ln.lit')?.classList.remove('lit');
          const n = i < 0 ? null : side().querySelector(`.ln[data-i="${i}"]`);
          n?.classList.add('lit');
          if (n && !side().matches(':hover')) n.scrollIntoView({ block: 'center', behavior: 'smooth' });
          lit = i;
        }
      }
    }
    requestAnimationFrame(move);
  };
  move();
  const read = async () => {
    Object.assign(S, await J('/api/library'));
    S.tab ??= 'ready';
  };
  // a song still being split opens by itself the moment it is whole
  const get = async (x) => {
    S.want = x.key;
    await J(`/api/library/${x.key}`, { method: 'POST' });
    await tick();
  };
  const remix = (id) => {
    hide();
    if (id !== current()) open(id);
  };
  const row = (x) => {
    const id = x.key,
      a = about(id),
      ready = isReady(id),
      j = S.jobs[id],
      have = ready || S.have.includes(id),
      lost = j?.error && !have,
      r = mk('div', `row${id === pick ? ' on' : ''}${ready ? '' : ' wait'}${lost ? ' gone' : ''}`),
      t = mk('button', 'name'),
      l = sung[id];
    t.dataset.k = `row ${id}`;
    t.disabled = !ready;
    t.setAttribute('aria-label', `${a.title}${a.artist ? ` by ${a.artist}` : ''}`);
    t.onclick = () => choose(id);
    t.append(mk('b', '', a.title));
    const soon = S.want === id ? 'Opens by itself in a few minutes' : '';
    t.append(
      mk(
        'span',
        '',
        ready
          ? [a.artist.replaceAll('/', ', '), x.plays && `${x.plays} views`].filter(Boolean).join(' · ')
          : lost
            ? 'Not found on any open site'
            : [j && !j.error ? j.step : have ? a.artist : 'Finding it', soon].filter(Boolean).join('. '),
      ),
    );
    if (x.rank) r.append(mk('em', 'rank', x.rank));
    if (ready) r.append(play(id, a.title, a.cover));
    else {
      const c = mk('span', 'art');
      c.append(cover(mk, a.cover, a.title));
      r.append(c);
    }
    r.append(t);
    if (l && ready) {
      const b = mk('button', 'said', l.t);
      b.setAttribute('aria-label', `Show in the lyrics: ${l.t}`);
      b.onclick = () => (choose(id, l.i), hear(id, 'song', Math.max(0, l.a - 0.25)));
      r.append(b);
    }
    if (a.mix) r.append(mk('span', 'pill', `Mix of ${a.mix}`));
    if (id === current()) r.append(mk('span', 'pill open', 'Your remix'));
    if (!ready && have && S.want !== id) {
      const b = mk('button', 'get', 'Get it ready');
      b.onclick = () => get(x);
      r.append(b);
    }
    return r;
  };
  const rows = () => {
    const w = box.querySelector('.rows');
    if (!w) return;
    const focus = w.contains(document.activeElement) ? document.activeElement.dataset.k : null,
      l = S.tab === 'ready' ? S.ready.map((s) => ({ ...s, key: s.id })) : S.lists.find((x) => x.id === S.tab)?.songs || [],
      q = S.q.toLowerCase().trim(),
      hit = (x) => {
        const a = about(x.key);
        return `${a.title} ${a.artist} ${x.album || ''} ${a.near || ''}`.toLowerCase().includes(q);
      },
      f = l.filter((x) => !q || sung[x.key] || hit(x)),
      // the most stems first, but a top ten keeps its own order; what no site has goes to the end
      lost = (x) => !!S.jobs[x.key]?.error && !S.have.includes(x.key) && !isReady(x.key),
      stems = (x) => (x.rank ? 0 : isReady(x.key)?.stems || 0);
    f.sort((a, b) => lost(a) - lost(b) || stems(b) - stems(a));
    w.replaceChildren(...f.map(row), ...(f.length ? [] : [mk('p', 'lead', q ? 'Nothing matches.' : 'No songs yet.')]));
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  };
  const draw = () => (rows(), drawSide());
  const build = () => {
    const top = mk('div', 'top'),
      tabs = mk('div', 'tabs'),
      q = mk('input', 'find'),
      add = mk('button', '', 'Add a file'),
      x = mk('button', 'x', 'Close'),
      list = mk('div', 'list'),
      w = mk('div', 'rows');
    for (const [k, l, n] of [['ready', 'All songs', S.ready.length], ...S.lists.map((l) => [l.id, l.name, l.songs.length])]) {
      const b = mk('button', S.tab === k ? 'on' : '', l);
      b.append(mk('small', '', n));
      b.onclick = () => ((S.tab = k), build());
      tabs.append(b);
    }
    Object.assign(q, { type: 'search', placeholder: 'Search a song, a singer or a line of the lyrics', value: S.q });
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
    top.append(mk('h1', '', 'Songs'), q, add, x);
    list.append(tabs, w);
    box.replaceChildren(top, list, mk('div', 'side'));
    draw();
  };
  // what was found for the open song since it was read shows by itself, in place
  const fresh = async () => {
    const id = pick;
    if (!id || !seen[id] || JSON.stringify(await songOf(id)) === seen[id]) return;
    await load(id);
    if (pick !== id) return;
    const y = side().scrollTop;
    drawSide();
    side().scrollTop = y;
  };
  // an old page takes the new code once nothing plays and nobody types, and opens on the same song
  const renew = (was) => {
    if (!was || was === S.code || on || S.want || S.q) return false;
    sessionStorage.setItem('song', pick || current());
    location.reload();
    return true;
  };
  const tick = async () => {
    clearTimeout(S.timer);
    const code = S.code;
    const was = JSON.stringify([S.ready, S.jobs, S.have, S.covers]);
    await read().catch(() => {});
    if (S.want && isReady(S.want)) {
      const k = S.want;
      S.want = null;
      return remix(k);
    }
    if (!S.shown) return;
    if (renew(S.first ??= code)) return;
    await fresh().catch(() => {});
    if (JSON.stringify([S.ready, S.jobs, S.have, S.covers]) !== was) rows();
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
    box.classList.remove('picked');
    build();
    const back = sessionStorage.getItem('song');
    sessionStorage.removeItem('song');
    if (back || innerWidth >= 900) choose(back || pick || current());
    tick();
  };
  return { S, show, hide, quiet, hear, space, where, choose, playing: () => on, toggle: () => (S.shown ? hide() : show()) };
}
