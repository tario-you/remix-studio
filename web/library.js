// The songs: what is hot, what he likes, and all that can be remixed. A list with covers, and beside it the song that is
// picked: play it, remix it, hear its stems, read its lyrics. A DJ mix shows the songs it is made of.
import { begins, best, cover, layer, loop, madeOf, recording, ringing, stem, wave } from './stemview.js';
import { desk } from './desk.js';
import { editor, levels, model } from './tracks.js';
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
    page = 'tracks',
    rest = null, // { id, sec } where the song was stopped
    ed = null, // the editor of the song on the right
    shown = [], // the stems drawn now
    opened = new Set(), // which songs inside the mix are open
    sung = {}, // song id -> its first line with what is typed
    typed = 0;
  const info = {}, // song id -> its stems
    decks = {}, // song id -> its tracks, as the editor shows them
    set = {}; // song id -> how loud each of its tracks is
  const setOf = (id) => (set[id] ??= levels(id));
  const halt = () => {
    const pad = on?.pad;
    if (on && on.part === whole(on.id)) rest = where();
    on = null;
    if (!pad) return;
    pad.pause();
    pad.removeAttribute('src'); // lets go of the line, so the server stops too
    pad.load();
  };
  const quiet = () => on && (halt(), draw());
  // a song, or one stem of it, from its best part or from a second of it; with an end too, that piece round and round.
  // The song itself plays as its tracks, all at once, so each can be turned up and down on the way.
  const hear = (id, part, at, to) => {
    const same = (at == null || to) && on?.id === id && on.part === part && on.to === to && (!to || on.at === at);
    halt();
    if (!same) {
      pause();
      const all = part === whole(id) && !to;
      if (at == null && all) at = rest?.id === id ? rest.sec : (isReady(id)?.start ?? 0);
      if (at < 0) at = 0;
      const src = `/api/songs/${id}/preview?part=${encodeURIComponent(part)}${at == null ? '' : `&at=${at.toFixed(3)}`}`,
        pad = all
          ? desk(`/api/songs/${id}/play`, at, { silent, level: setOf(id).of, loud: setOf(id).loud, split: (k, a, b) => decks[id]?.m.split(k, a, b) || [[k, a, b]] })
          : to
            ? loop(`${src}&to=${to.toFixed(3)}`, silent, to - at)
            : new Audio(src);
      pad.volume = silent ? 0 : 1;
      on = { id, part, at, to, pad };
      if (!to)
        pad.onended = () => {
          if (on?.pad !== pad) return;
          quiet();
          if (all) rest = null; // from its best part again the next time
          drawSide();
        };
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
  const space = () => (on ? quiet() : pick && hear(pick, whole(pick)));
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
    const [d, p] = await Promise.all([
      songOf(id),
      fetch(`/songs/${id}/peaks.bin`, { cache: 'no-store' }).then((r) => (r.ok ? r.arrayBuffer() : new ArrayBuffer(0))),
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
      real: d.real.map(own),
      songs: d.songs.map((x) => ({ ...x, use: was.find((y) => y.title === x.title)?.use, rows: x.stems.map((r) => ({ ...own(r), inner: true })) })),
      little: d.little,
    };
    if (pick === id) drawSide();
    // its tracks take a moment longer the first time, while their loudness is read
    const t = await J(`/api/songs/${id}/tracks`);
    decks[id] = { m: model(t, info[id]), n: t.tracks.length };
  };
  const choose = async (id) => {
    if (on && on.id !== id) halt();
    if (pick !== id) {
      const old = pick;
      pick = id;
      if (old && renew(S.first)) return; // whoever listens all day gets the new page between two songs
      opened = new Set();
      page = 'tracks';
    }
    localStorage.setItem('song', id);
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
      if (pick !== id) choose(id);
      hear(id, whole(id));
    };
    return b;
  };
  // the editor stays as it is while the page around it is drawn again: its levels, its place in the words
  const editorOf = (id) => {
    const deck = decks[id],
      s = setOf(id);
    if (ed?.deck === deck) return ed;
    const go = (sec) => hear(id, whole(id), sec);
    ed = editor(mk, {
      m: deck.m,
      set: s,
      play: go,
      toggle: () => (on?.id === id ? quiet() : hear(id, whole(id))),
      levels: () => on?.id === id && on.pad.levels?.(),
      live: (r) => on?.id === id && on.part === r.clip,
      // alone: from where it is heard next, or else from its first place
      alone: (r) => {
        if (r.clip) return on?.id === id && on.part === r.clip ? quiet() : hear(id, r.clip);
        const mine = on?.id === id && on.part === whole(id) && s.solo.size === 1 && s.solo.has(r.id);
        s.solo.clear();
        if (mine) return quiet();
        s.solo.add(r.id);
        const t = (on ? where() : rest)?.id === id ? (on ? where() : rest).sec : 0,
          at = r.at?.length ? r.at : [[r.peaks.findIndex((v) => v > r.top * 0.1) / deck.m.fine, deck.m.dur]],
          next = at.find(([, b]) => b > t + 0.2) || at[0];
        go(Math.max(0, t > next[0] && t < next[1] ? t : next[0] - 0.05));
      },
    });
    ed.deck = deck;
    ed.id = id;
    return ed;
  };
  const side = () => box.querySelector('.side');
  const drawSide = () => {
    const w = side();
    if (!w) return;
    const focus = w.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    shown = [];
    if (!pick) return void w.replaceChildren(mk('p', 'lead none', 'Pick a song to hear its parts and read its lyrics.'));
    const a = about(pick),
      d = info[pick],
      deck = decks[pick],
      top = mk('div', 'head'),
      t = mk('div', 'nm'),
      go = mk('button', 'go', pick === current() ? 'Back to your remix' : 'Remix this song'),
      back = mk('button', 'back', '‹ Songs');
    back.onclick = () => (box.classList.remove('picked'), halt(), draw());
    go.dataset.k = 'go';
    go.title = 'Opens it in the playground, where you make your own version';
    go.onclick = () => remix(pick);
    t.append(mk('h1', '', a.title), mk('p', '', a.artist.replaceAll('/', ', ')));
    const n = deck?.m.rows.length;
    if (a.mix) t.append(mk('p', 'tag', `DJ mix made of ${a.mix} ${a.mix === 1 ? 'song' : 'songs'}${n ? `, taken apart into ${n} tracks` : ''}`));
    else if (a.near && !/^(the original song|DJ version)/.test(a.near)) t.append(mk('p', 'tag', `The original is ${a.near}`));
    top.append(play(pick, a.title, a.cover), t, go);
    const tabs = mk('div', 'tabs');
    for (const [k, l, yes] of [
      ['tracks', 'Tracks', true],
      ['made', 'The original songs in it', a.mix],
      ['real', 'Real recordings', !a.mix && d?.real.length],
    ]) {
      if (!yes) continue;
      const b = mk('button', page === k ? 'on' : '', l);
      b.dataset.k = `page ${k}`;
      b.setAttribute('aria-pressed', page === k);
      b.onclick = () => ((page = k), drawSide());
      tabs.append(b);
    }
    const body = mk('div', 'body');
    if (!d || (page === 'tracks' && !deck)) body.append(mk('p', 'lead', 'Loading'));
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
          hear: (s) => hear(pick, whole(pick), s),
          little: [],
        }),
      );
    else if (page === 'real') body.append(...d.real.map((x) => one(x)));
    else body.append(editorOf(pick).el);
    w.replaceChildren(back, top, ...(tabs.children.length > 1 ? [tabs] : []), body);
    for (const x of shown) wave(x.cv, x, now(x));
    if (page === 'tracks' && deck) ed.back();
    if (focus) w.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
  };
  // what plays moves: along its stem, along the mix, and through the tracks and the words
  const move = () => {
    if (S.shown && pick) {
      const x = on && shown.find((x) => x.part === on.part),
        w = where(),
        all = w?.id === pick && on.part === whole(pick);
      if (x?.cv?.isConnected && on.id === pick) wave(x.cv, x, now(x));
      const h = side()?.querySelector('.strip .head');
      if (h) {
        h.style.left = all ? `${(w.sec / (info[pick].mix || info[pick].dur)) * 100}%` : '-9px';
        ringing(side(), all ? w.sec : null);
      }
      if (page === 'tracks' && ed?.id === pick && ed.el.isConnected) ed.tick(all ? w.sec : rest?.id === pick ? rest.sec : null, !!all);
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
      b.onclick = async () => {
        await choose(id);
        // the same words where they are sung in what plays, which may be a mix of that song
        const x = decks[id]?.m.lines.find((x) => x.t === l.t);
        if (pick === id) hear(id, whole(id), Math.max(0, (x || l).a - 0.2));
      };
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
      x = mk('button', 'x', 'Back to your remix'),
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
    add.onclick = file;
    x.onclick = hide;
    top.append(mk('h1', '', 'Songs'), q, add, ...(current() ? [x] : []));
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
    if (pick) localStorage.setItem('song', pick);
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
  const show = async (id) => {
    S.shown = true;
    await read();
    box.hidden = false;
    box.classList.remove('picked');
    build();
    // the song asked for, or the one that was shown last, or the first of the list
    const last = [pick, current(), localStorage.getItem('song')].find(isReady),
      first = box.querySelector('.rows .row .name:not(:disabled)')?.dataset.k?.slice(4);
    if (id || (innerWidth >= 900 && (last || first))) choose(id || last || first);
    tick();
  };
  return { S, show, hide, quiet, hear, space, where, choose, desk: () => ed, levels: setOf, playing: () => on, toggle: () => (S.shown ? hide() : show()) };
}
