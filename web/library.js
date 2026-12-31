// The song library: what is hot, what he likes, and what is ready to remix. One row a song, one button on it.
export function songLibrary({ mk, J, open, current, file, box }) {
  const S = { lists: [], ready: [], jobs: {}, have: [], near: {}, tab: null, q: '', shown: false, timer: 0, want: null };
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
    if (x.rank) r.append(mk('span', 'rank', x.rank));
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
      r.append(b);
    }
    if (lost) r.classList.add('gone');
    return r;
  };
  const rows = () => {
    const w = box.querySelector('.rows');
    if (!w) return;
    const l = S.tab === 'ready' ? S.ready.map((s) => ({ ...s, key: s.id })) : S.lists.find((x) => x.id === S.tab)?.songs || [],
      q = S.q.toLowerCase().trim(),
      f = l.filter((x) => !q || `${x.title} ${x.artist || ''} ${x.album || ''}`.toLowerCase().includes(q));
    // what no site has goes to the end
    const lost = (x) => !!S.jobs[x.key]?.error && !S.have.includes(x.key) && !S.ready.some((s) => s.id === x.key);
    f.sort((a, b) => lost(a) - lost(b));
    w.replaceChildren(
      ...f.map((x) => row(x, x.key)),
      ...(f.length ? [] : [mk('p', 'lead', q ? 'Nothing matches.' : 'No songs yet.')]),
    );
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
    Object.assign(q, { type: 'search', placeholder: 'Search the song or the singer', value: S.q });
    q.setAttribute('aria-label', 'Search songs');
    q.oninput = () => ((S.q = q.value), rows());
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
  return { S, show, hide, toggle: () => (S.shown ? hide() : show()) };
}
