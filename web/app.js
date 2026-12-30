import { TRACKS, T, SR, FPS, Assets, Player, renderMix, barSec, variant } from './engine.js';
import { build } from './remix.js';
import { layout, paint, overlay, barAt, xOf, rows } from './view.js';
import { LAYERS, EFFECTS } from './sounds.js';
const $ = (s) => document.querySelector(s),
  cv = $('#c'),
  cx = cv.getContext('2d', { alpha: false }),
  back = document.createElement('canvas'),
  q = new URLSearchParams(location.search),
  silent = q.has('silent');
const S = {
  tab: 'rack',
  scroll: 0,
  zoom: 20,
  bar: 0,
  playing: false,
  lev: new Float32Array(TRACKS.length + 1),
  beat: 'beat-full',
};
let L,
  hits = [],
  dirty = true,
  id,
  player,
  undo = [],
  redo = [],
  saveT,
  fitted = true;
const clamp = (v, a, b) => Math.max(a, Math.min(b, v)),
  J = (u, o) =>
    fetch(u, o).then((r) => {
      if (!r.ok) throw new Error('That did not work');
      return r.json();
    }),
  snap = (b, e) => (e?.altKey ? b : Math.round(b * 4) / 4);
const say = (t, btn, fn) => {
  const n = $('#note');
  n.textContent = t;
  n.style.display = t ? 'block' : 'none';
  if (btn) {
    const b = document.createElement('button');
    b.textContent = btn;
    b.onclick = fn;
    n.append(b);
  }
};
const setFit = () => {
  if (!L) return;
  S.scroll = Math.max(0, S.p.from - 0.3);
  S.zoom = (L.gw - 8) / (S.p.end - S.scroll + 0.3);
};
const size = () => {
  const d = devicePixelRatio || 1;
  for (const c of [cv, back]) {
    c.width = innerWidth * d;
    c.height = innerHeight * d;
  }
  L = layout(innerWidth, innerHeight, false, S.p ? rows(S.p).length + 1 : 16);
  if (S.p && fitted) setFit();
  dirty = true;
};
const save = () => {
  clearTimeout(saveT);
  saveT = setTimeout(() => fetch(`/api/songs/${id}/remix`, { method: 'PUT', body: JSON.stringify(S.p) }), 500);
};
const mark = () => {
  undo.push(JSON.stringify(S.p));
  if (undo.length > 80) undo.shift();
  redo = [];
};
const stretched = async () => {
  // stems in this tempo, key and voice; made once, then kept
  const p = S.p,
    v = variant(p);
  if (player.A.v === v && player.A.regions.length) return true;
  const sb = 240 / S.song.bpm,
    use = p.clips
      .filter((c) => T[c.tr].kind === 'audio')
      .map(
        (c) =>
          `${T[c.tr].stem}:${Math.max(0, S.song.t0 + c.src * sb).toFixed(1)}:${(S.song.t0 + (c.src + c.len) * sb).toFixed(1)}`,
      );
  if (S.song.chop) use.push(`vocals:${S.song.chop.a}:${S.song.chop.a + S.song.chop.d}`);
  const [b, k, o] = v.split('_'),
    r = await fetch(`/api/songs/${id}/stretch?bpm=${b}&key=${k}&voice=${o}&use=${use.join(',')}`, { method: 'POST' }),
    rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let all = '';
  for (;;) {
    const { done, value } = await rd.read();
    if (done) break;
    all += value;
    const m = all.match(/Stretching \d+%/g);
    if (m && variant(S.p) === v) {
      S.busy = m.at(-1);
      dirty = true;
    }
  }
  S.busy = null;
  dirty = true;
  if (variant(S.p) !== v) return false;
  if (!/Ready/.test(all)) throw new Error('The new tempo or key did not render');
  return true;
};
const retune = async () => {
  const on = player.playing,
    at = player.bar();
  if (on) player.stop();
  S.playing = false;
  dirty = true;
  save();
  try {
    if (await stretched()) {
      await player.A.ensure(S.p);
      player.p = S.p;
      if (on) {
        player.pos = at;
        await play();
      }
    }
  } catch (e) {
    S.busy = null;
    say(e.message);
  }
};
const touched = (hard = true) => {
  dirty = true;
  save();
  if (player.A.v !== variant(S.p)) {
    retune();
    return;
  }
  player.refresh(S.p, hard).catch((e) => say(e.message));
};
const swap = (a, b) => {
  if (!a.length) return;
  b.push(JSON.stringify(S.p));
  S.p = JSON.parse(a.pop());
  resized();
  touched();
};
const resized = () => {
  L = layout(innerWidth, innerHeight, false, rows(S.p).length + 1);
  if (fitted) setFit();
  dirty = true;
  list();
};
const pickPats = () => {
  const k = Object.keys(S.p.pats);
  if (!S.p.pats[S.beat]) S.beat = k.find((x) => S.p.pats[x].kind === 'steps');
  if (!S.p.pats[S.pat]) S.pat = k.find((x) => S.p.pats[x].tr === 'bells') || k.find((x) => S.p.pats[x].kind === 'notes');
};
const newId = () => `u${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

async function open(song) {
  player?.stop();
  id = song;
  const b = `songs/${id}`;
  S.song = await J(`${b}/song.json`);
  S.peaks = new Uint8Array(await (await fetch(`${b}/peaks.bin`)).arrayBuffer());
  S.stemPeak = S.song.stems.map((_, i) => {
    const a = Array.from(S.peaks.subarray(i * S.song.peaks, (i + 1) * S.song.peaks)).sort((x, y) => x - y);
    return a[Math.floor(a.length * 0.995)];
  });
  const have = await fetch(`${b}/remix.json`);
  S.p = have.ok ? await have.json() : null;
  if (S.p?.v !== 2) S.p = build(S.song, S.peaks.subarray(0, S.song.peaks));
  if (S.p.loop.b - S.p.loop.a < 1) S.p.loop = { on: false, a: 1, b: 9 };
  undo = [];
  redo = [];
  S.sel = null;
  pickPats();
  S.bar = S.p.from;
  fitted = true;
  document.title = S.p.title;
  size();
  const A = new Assets(S.song, b);
  player = new Player(S.song, A, (m) => {
    for (let i = 0; i < m.p.length; i++) S.lev[i] = Math.max(m.p[i], S.lev[i] * 0.82);
  });
  player.pos = S.p.from;
  player.onEnd = () => {
    S.playing = false;
    dirty = true;
  };
  list();
  if (await stretched()) await A.ensure(S.p);
  dirty = true;
}
async function play() {
  if (S.busy && !S.playing) return;
  if (S.playing) player.stop();
  else {
    try {
      await player.play(S.p, player.pos >= S.p.end ? S.p.from : player.pos, silent);
    } catch (e) {
      say(e.message);
    }
  }
  S.playing = player.playing;
  if (!S.playing) S.lev.fill(0);
  dirty = true;
}

// ---- MP4: the mix rendered offline, the picture is this same screen with the playhead running
async function encoder(W, H, sink) {
  const mk = (cfg, kind) => {
    const e = new VideoEncoder({
      output: (ch) => {
        const d = new Uint8Array(ch.byteLength);
        ch.copyTo(d);
        if (kind === 'ivf') {
          const h = new DataView(new ArrayBuffer(12));
          h.setUint32(0, d.length, true);
          h.setUint32(4, Math.round((ch.timestamp * FPS) / 1e6), true);
          sink.push(h.buffer);
        }
        sink.push(d);
      },
      error: (x) => {
        e.bad = x;
      },
    });
    e.configure(cfg);
    return e;
  };
  const base = { width: W, height: H, framerate: FPS, bitrate: 12e6 },
    a = { ...base, codec: 'avc1.640028', avc: { format: 'annexb' }, latencyMode: 'realtime' }; // realtime: no B-frames, so raw H.264 muxes in order
  if ((await VideoEncoder.isConfigSupported(a).catch(() => ({}))).supported && !q.has('ivf')) return [mk(a, 'h264'), 'h264'];
  const h = new DataView(new ArrayBuffer(32));
  [68, 75, 73, 70].forEach((v, i) => h.setUint8(i, v));
  h.setUint16(6, 32, true);
  [86, 80, 56, 48].forEach((v, i) => h.setUint8(8 + i, v));
  h.setUint16(12, W, true);
  h.setUint16(14, H, true);
  h.setUint32(16, FPS, true);
  h.setUint32(20, 1, true);
  sink.push(h.buffer);
  return [mk({ ...base, codec: 'vp8', bitrate: 8e6 }, 'ivf'), 'ivf'];
}
export async function exportMp4() {
  if (S.busy) return;
  const prog = (t) => {
    S.busy = t;
    dirty = true;
  };
  prog('Mixing');
  say('');
  try {
    if (S.playing) await play();
    const p = { ...structuredClone(S.p), loop: { on: false, a: 1, b: 9 } },
      { out, meters, sec } = await renderMix(p, S.song, player.A, (f) => prog(`Mixing ${Math.round(f * 100)}%`));
    const W = 1920,
      H = 1080,
      k = 1.5,
      still = new OffscreenCanvas(W, H),
      fr = new OffscreenCanvas(W, H),
      sc = still.getContext('2d', { alpha: false }),
      fc = fr.getContext('2d', { alpha: false }),
      l = layout(W / k, H / k, true, rows(p).length + 1),
      bs = barSec(p),
      V = { ...S, p, playing: true, busy: null, sel: null, lev: new Float32Array(TRACKS.length + 1) };
    V.scroll = Math.max(0, p.from - 0.2);
    V.zoom = (l.gw - 4) / (p.end - V.scroll + 0.15);
    const sink = [],
      [enc, kind] = await encoder(W, H, sink),
      n = Math.floor(sec * FPS);
    let key = '';
    for (let i = 0; i < n; i++) {
      V.bar = Math.min(p.end, p.from + Math.max(0, i / FPS - 0.02) / bs);
      const on = (tr) => p.clips.findLast((c) => c.tr === tr && V.bar >= c.at && V.bar < c.at + c.len)?.pat;
      V.beat = on('kit') || V.beat;
      V.pat = on('chops') || on('pluck') || on('bells') || on('sub') || V.pat;
      const kk = `${V.beat}|${V.pat}`;
      if (kk !== key) {
        key = kk;
        sc.setTransform(k, 0, 0, k, 0, 0);
        paint(sc, V, l);
      }
      const m = meters[i];
      for (let j = 0; j < V.lev.length; j++) V.lev[j] = Math.max(m?.p[j] || 0, V.lev[j] * 0.82);
      fc.setTransform(1, 0, 0, 1, 0, 0);
      fc.drawImage(still, 0, 0);
      fc.setTransform(k, 0, 0, k, 0, 0);
      overlay(fc, V, l);
      const f = new VideoFrame(fr, { timestamp: Math.round((i * 1e6) / FPS), duration: Math.round(1e6 / FPS) });
      enc.encode(f, { keyFrame: i % 120 === 0 });
      f.close();
      if (enc.bad) throw enc.bad;
      if (enc.encodeQueueSize > 12 || i % 30 === 0) {
        prog(`Video ${Math.round((100 * i) / n)}%`);
        while (enc.encodeQueueSize > 6) await new Promise((r) => setTimeout(r, 2));
        await new Promise((r) => {
          const c = new MessageChannel();
          c.port1.onmessage = r;
          c.port2.postMessage(0);
        });
      }
    }
    await enc.flush();
    enc.close();
    prog('Saving');
    const a = new Float32Array(out.length * 2),
      x = out.getChannelData(0),
      y = out.getChannelData(1);
    for (let i = 0; i < x.length; i++) {
      a[2 * i] = x[i];
      a[2 * i + 1] = y[i];
    }
    const r = await J(`/api/songs/${id}/mp4?v=${kind}&audio=${a.byteLength}&name=${encodeURIComponent(p.title)}`, {
      method: 'POST',
      body: new Blob([a, ...sink]),
    });
    prog(null);
    say(`Saved ${r.file}`, 'Show it', () => {
      fetch(`/api/reveal?f=${encodeURIComponent(r.file)}`, { method: 'POST' });
      say('');
    });
    return { ...r, kind, frames: n, sec };
  } catch (e) {
    prog(null);
    console.error(e);
    say(`Export stopped: ${e.message}`);
    return { error: String(e) };
  }
}
async function addSong(f) {
  try {
    say('Sending the song');
    const r = await fetch(`/api/import?name=${encodeURIComponent(f.name)}`, { method: 'POST', body: f }),
      rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
    let all = '';
    for (;;) {
      const { done, value } = await rd.read();
      if (done) break;
      all += value;
      say(
        all
          .trim()
          .split('\n')
          .at(-1)
          .replace(/^(OK|ERR) .*/, ''),
      );
    }
    const m = all.match(/^OK (\S+)/m);
    if (!m) throw new Error(all.match(/^ERR (.*)/m)?.[1] || 'That song could not be added');
    say('');
    await open(m[1]);
    save();
  } catch (e) {
    say(e.message);
    setTimeout(() => say(''), 5000);
  }
}
// ---- Sounds: the words, what each does, and a switch to hear it
function list() {
  const n = $('#sounds');
  if (n.hidden || !S.p || n.matches(':active')) return;
  const p = S.p,
    el = (t, c, x) => {
      const e = document.createElement(t);
      if (c) e.className = c;
      if (x != null) e.textContent = x;
      return e;
    },
    keep = n.scrollTop;
  const row = (name, why, on, flip, v) => {
    const r = el('div', 'r'),
      l = el('label'),
      i = el('input');
    i.type = 'checkbox';
    i.checked = on;
    i.onchange = () => {
      flip(i.checked);
      resized();
      touched();
    };
    l.append(i, el('b', '', name));
    r.append(l, el('p', '', why));
    if (v) {
      const s = el('input');
      s.type = 'range';
      s.min = v.lo;
      s.max = v.hi;
      s.step = v.st || 0.01;
      s.value = v.get();
      s.setAttribute('aria-label', name);
      s.onpointerdown = mark;
      s.oninput = () => {
        v.set(+s.value);
        i.checked = v.get() > v.lo;
        touched(false);
      };
      r.append(s);
    }
    return r;
  };
  const x = el('button', 'x', 'Close');
  x.onclick = () => {
    n.hidden = true;
  };
  n.replaceChildren(
    x,
    el('h2', '', 'Layers'),
    ...LAYERS.map((a) => {
      const t = p.tracks[a.id];
      return row(a.name, a.why, !t.hide && !t.mute, (v) => {
        mark();
        t.mute = !v;
        if (v) t.hide = false;
      });
    }),
    el('h2', '', 'Effects'),
    ...EFFECTS.map((a) => {
      const o = a.at === 'master' ? p.master : p;
      return row(
        a.name,
        a.why,
        o[a.id] > 0,
        (v) => {
          mark();
          o[a.id] = v ? a.on : 0;
        },
        {
          lo: 0,
          hi: a.max || 1,
          get: () => o[a.id],
          set: (v) => {
            o[a.id] = v;
          },
        },
      );
    }),
  );
  n.scrollTop = keep;
}
async function songs() {
  const m = $('#menu');
  if (m.style.display === 'block') {
    m.style.display = 'none';
    return;
  }
  const l = await J('/api/songs');
  m.replaceChildren(
    ...l
      .map((s) => [s.title + (s.id === id ? '  ✓' : ''), () => open(s.id)])
      .concat([['Add a song…', () => $('#file').click()]])
      .map(([t, f]) => {
        const b = document.createElement('button');
        b.textContent = t;
        b.role = 'menuitem';
        b.onclick = () => {
          m.style.display = 'none';
          f();
        };
        return b;
      }),
  );
  m.style.display = 'block';
  m.querySelector('button').focus();
}

// ---- hands on
const at = (e) => {
  for (let i = hits.length - 1; i >= 0; i--) {
    const h = hits[i];
    if (e.offsetX >= h.x && e.offsetX < h.x + h.w && e.offsetY >= h.y && e.offsetY < h.y + h.h) return h;
  }
};
const vdrag = (e, get, set, range, lo, hi, hard) => {
  const y = e.offsetY,
    v = get();
  mark();
  return {
    move: (m) => {
      set(clamp(v + ((y - m.offsetY) / (m.shiftKey ? 600 : 150)) * range, lo, hi));
      dirty = true;
      touched(hard);
    },
  };
};
const showPat = (k) => {
  if (!k) return;
  if (S.p.pats[k].kind === 'steps') {
    S.beat = k;
    if (L.tabs) S.tab = 'rack';
  } else {
    S.pat = k;
    if (L.tabs) S.tab = 'roll';
  }
};
const mutate = (fn, hard = true) => {
  mark();
  fn();
  touched(hard);
};
let drag;
const down = {
  play,
  stop() {
    player.stop();
    player.pos = S.p.from;
    S.playing = false;
    S.lev.fill(0);
  },
  loop: () =>
    mutate(() => {
      S.p.loop.on = !S.p.loop.on;
    }),
  songs,
  export: exportMp4,
  tab: (h) => {
    S.tab = h.t;
  },
  async reset() {
    const r = await fetch(`songs/${id}/remix.default.json`);
    mark();
    S.p = r.ok ? await r.json() : build(S.song, S.peaks.subarray(0, S.song.peaks));
    pickPats();
    resized();
    touched();
  },
  tune: (h, e) => {
    const [a, lo, hi, st] = { bpm: [60, 40, 160, 1], key: [12, -8, 10, 1], voice: [8, -5, 7, 0.5] }[h.p],
      y = e.offsetY,
      v = S.p[h.p];
    mark();
    return {
      move: (m) => {
        S.p[h.p] = clamp(Math.round((v + ((y - m.offsetY) / 150) * a) / st) * st, lo, hi);
        list();
        dirty = true;
      },
      up: () => {
        if (S.p[h.p] === v) undo.pop();
        else touched();
      },
    };
  },
  sounds: () => {
    const n = $('#sounds');
    n.hidden = !n.hidden;
    list();
  },
  master: (h, e) =>
    vdrag(
      e,
      () => S.p.master[h.p],
      (v) => {
        S.p.master[h.p] = v;
      },
      1,
      0,
      h.p === 'room' ? 1.1 : h.p === 'echo' ? 2 : 1,
    ),
  glob: (h, e) =>
    vdrag(
      e,
      () => S.p[h.p],
      (v) => {
        S.p[h.p] = v;
      },
      1,
      0,
      1,
      true,
    ),
  knob: (h, e) => {
    S.track = h.t;
    return vdrag(
      e,
      () => S.p.tracks[h.t][h.p],
      (v) => {
        S.p.tracks[h.t][h.p] = v;
      },
      1,
      0,
      1,
    );
  },
  fader: (h, e) => {
    S.track = h.t;
    const o = h.t ? S.p.tracks[h.t] : S.p.master,
      y = e.offsetY,
      v = o.vol;
    mark();
    return {
      move: (m) => {
        o.vol = clamp(v + ((y - m.offsetY) / h.h0) * 42, -36, 6);
        touched(false);
      },
    };
  },
  mute: (h) =>
    mutate(() => {
      const t = S.p.tracks[h.t];
      t.mute = !t.mute;
    }, false),
  solo: (h) =>
    mutate(() => {
      const t = S.p.tracks[h.t];
      t.solo = !t.solo;
    }, false),
  pick: (h) => {
    S.track = h.t;
    showPat(S.p.clips.find((c) => c.tr === h.t)?.pat);
    if (L.tabs && T[h.t].kind !== 'notes' && T[h.t].kind !== 'steps') S.tab = 'mix';
  },
  beat: (h) => {
    S.beat = h.id;
  },
  rolltr: (h) => {
    const l = Object.keys(S.p.pats).filter((k) => S.p.pats[k].tr === h.t);
    if (l.length) S.pat = l[(l.indexOf(S.pat) + 1) % l.length];
  },
  step: (h, e) => {
    const r = S.p.pats[S.beat].rows[h.row],
      v = r[h.i] ? 0 : 0.85;
    mark();
    r[h.i] = v;
    touched();
    return {
      move: (m) => {
        const k = at(m);
        if (k?.k === 'step' && !!S.p.pats[S.beat].rows[k.row][k.i] !== !!v) {
          S.p.pats[S.beat].rows[k.row][k.i] = v;
          touched();
        }
      },
    };
  },
  ruler: (h, e) => {
    const B = (m) => clamp(barAt(S, L, m.offsetX), S.p.from, S.p.end),
      b = B(e);
    if (!e.shiftKey) {
      player.seek(b);
      let to = null;
      return {
        move: (m) => {
          to = B(m);
          if (!S.playing) player.seek(to);
        },
        up: () => {
          if (to != null && S.playing) player.seek(to);
        },
      };
    }
    mark();
    return {
      move: (m) => {
        const c = B(m),
          lo = Math.max(1, Math.floor(Math.min(b, c) + 0.25));
        S.marking = true;
        Object.assign(S.p.loop, { on: true, a: lo, b: Math.max(lo + 1, Math.round(Math.max(b, c))) });
        dirty = true;
      },
      up: () => {
        if (S.marking) {
          S.marking = false;
          touched();
        }
      },
    };
  },
  grid: () => {
    S.sel = null;
  },
  clip: (h, e) => {
    let k = S.p.clips.find((c) => c.id === h.id);
    S.sel = k.id;
    S.track = k.tr;
    showPat(k.pat);
    const o = { ...k },
      x = e.offsetX,
      wide = h.x1 - h.x0 > 18,
      ed = wide && x - h.x0 < 6 ? 'l' : wide && h.x1 - x < 6 ? 'r' : 'm';
    let go = false;
    return {
      move: (m) => {
        const d = (m.offsetX - x) / S.zoom;
        if (!go && Math.abs(m.offsetX - x) < 3) return;
        if (!go) {
          go = true;
          mark();
          if (e.shiftKey && ed === 'm') {
            k = { ...k, id: newId() };
            S.p.clips.push(k);
            S.sel = k.id;
          }
        }
        const max = S.song.bars;
        if (ed === 'm') k.at = Math.max(S.p.from, o.at + snap(d, m));
        else if (ed === 'r') {
          k.len = Math.max(0.25, o.len + snap(d, m));
          if (o.src != null && !o.pat) k.len = Math.min(k.len, max - o.src);
        } else {
          let s = clamp(snap(d, m), o.src != null ? -o.src : -o.at, o.len - 0.25);
          if (o.at + s < S.p.from) s = S.p.from - o.at;
          k.at = o.at + s;
          k.len = o.len - s;
          if (o.src != null || o.pat) k.src = (o.src || 0) + s;
        }
        dirty = true;
      },
      up: () => {
        if (go) {
          grow();
          touched();
        }
      },
    };
  },
  fpt: (h) => {
    mark();
    const f = S.p.filter,
      o = f[h.i];
    return {
      move: (m) => {
        o[0] = clamp(barAt(S, L, m.offsetX), (f[h.i - 1]?.[0] ?? 0) + 0.01, (f[h.i + 1]?.[0] ?? S.p.end) - 0.01);
        o[1] = clamp(1 - (m.offsetY - h.y0) / h.h0, 0, 1);
        dirty = true;
      },
      up: () => touched(),
    };
  },
  fgrid: (h, e) => {
    mark();
    const b = barAt(S, L, e.offsetX),
      f = S.p.filter;
    let i = f.findIndex((v) => v[0] > b);
    if (i < 0) i = f.length;
    f.splice(i, 0, [b, clamp(1 - (e.offsetY - h.y0) / h.h0, 0, 1)]);
    touched();
    undo.pop();
    return down.fpt({ ...h, i });
  },
  roll: (h, e) => {
    const g = S.rollG,
      P = S.p.pats[S.pat],
      t = Math.floor(((e.offsetX - g.gx) / g.bw) * 8) / 8,
      m = g.hi - Math.floor((e.offsetY - g.gy) / g.kh);
    mark();
    const n = [t, 0.125, m, 0.7];
    P.notes.push(n);
    player.preview(S.p, P.tr, m);
    touched();
    return {
      move: (v) => {
        n[1] = Math.max(0.0625, Math.ceil(((v.offsetX - g.gx) / g.bw - t) * 16) / 16);
        dirty = true;
      },
      up: () => touched(),
    };
  },
  note: (h, e) => {
    const g = { ...S.rollG },
      P = S.p.pats[S.pat],
      n = P.notes[h.i],
      o = [...n],
      end = h.w > 8 && h.x1 - e.offsetX < 5;
    let go = false;
    player.preview(S.p, P.tr, n[2]);
    return {
      move: (m) => {
        const dx = (m.offsetX - e.offsetX) / g.bw,
          dy = Math.round((e.offsetY - m.offsetY) / g.kh);
        if (!go) {
          if (Math.hypot(m.offsetX - e.offsetX, m.offsetY - e.offsetY) < 3) return;
          go = true;
          mark();
        }
        if (end) n[1] = Math.max(0.0625, Math.round((o[1] + dx) * 16) / 16);
        else {
          n[0] = clamp(Math.round((o[0] + dx) * 16) / 16, 0, P.len - 0.0625);
          n[2] = clamp(o[2] + dy, 12, 115);
        }
        dirty = true;
      },
      up: () => {
        if (go) touched();
      },
    };
  },
};
const grow = () => {
  S.p.end = Math.max(1, ...S.p.clips.filter((c) => T[c.tr].kind !== 'tex').map((c) => c.at + c.len));
};
const del = (h) => {
  if (h.k === 'clip')
    mutate(() => {
      S.p.clips = S.p.clips.filter((c) => c.id !== h.id);
    });
  else if (h.k === 'note') mutate(() => S.p.pats[S.pat].notes.splice(h.i, 1));
  else if (h.k === 'step')
    mutate(() => {
      S.p.pats[S.beat].rows[h.row][h.i] = 0;
    });
  else if (h.k === 'fpt' && S.p.filter.length > 1) mutate(() => S.p.filter.splice(h.i, 1));
};
cv.addEventListener('contextmenu', (e) => e.preventDefault());
cv.addEventListener('pointerdown', (e) => {
  cv.focus();
  $('#menu').style.display = 'none';
  $('#tip').style.opacity = 0;
  if (!S.p) return;
  const h = at(e);
  if (!h) return;
  if (e.button === 2) {
    del(h);
    return;
  }
  if (e.button) return;
  try {
    cv.setPointerCapture(e.pointerId);
  } catch {}
  const d = down[h.k]?.(h, e);
  drag = d && d.move ? d : null;
  dirty = true;
});
cv.addEventListener('pointermove', (e) => {
  if (drag) {
    drag.move(e);
    return;
  }
  const h = S.p && at(e);
  let c = h?.cur || 'default';
  if (h?.k === 'clip') c = h.x1 - h.x0 > 18 && (e.offsetX - h.x0 < 6 || h.x1 - e.offsetX < 6) ? 'ew-resize' : 'grab';
  cv.style.cursor = c;
  const t = $('#tip');
  clearTimeout(t.t);
  t.style.opacity = 0;
  if (h?.tip)
    t.t = setTimeout(() => {
      t.textContent = h.tip;
      t.style.left = `${Math.min(innerWidth - 250, e.clientX + 10)}px`;
      t.style.top = `${Math.min(innerHeight - 40, e.clientY + 18)}px`;
      t.style.opacity = 1;
    }, 450);
});
const upd = () => {
  drag?.up?.();
  drag = null;
};
cv.addEventListener('pointerup', upd);
cv.addEventListener('pointercancel', upd);
cv.addEventListener('dblclick', (e) => {
  const h = at(e);
  if (h?.k !== 'grid') return;
  const t = rows(S.p)[Math.floor((e.offsetY - L.gy) / L.rowH)];
  if (!t || t.kind === 'fx') return;
  const b = Math.floor(barAt(S, L, e.offsetX));
  mutate(() => {
    const near = S.p.clips.filter((c) => c.tr === t.id).sort((x, y) => Math.abs(x.at - b) - Math.abs(y.at - b))[0],
      k = { id: newId(), tr: t.id, at: Math.max(S.p.from, b), len: 4 };
    if (t.kind === 'audio') k.src = clamp(near ? near.src + b - near.at : b, 0, S.song.bars - 4);
    else if (t.kind !== 'tex')
      k.pat =
        t.kind === 'steps'
          ? S.beat
          : S.p.pats[S.pat].tr === t.id
            ? S.pat
            : near?.pat || Object.keys(S.p.pats).find((x) => S.p.pats[x].tr === t.id);
    S.p.clips.push(k);
    S.sel = k.id;
    grow();
  });
});
cv.addEventListener(
  'wheel',
  (e) => {
    e.preventDefault();
    if (!S.p) return;
    if (e.ctrlKey || e.metaKey) {
      const b = barAt(S, L, e.offsetX);
      S.zoom = clamp(S.zoom * Math.exp(-e.deltaY * 0.01), (L.gw - 8) / (S.p.end + 1), 400);
      S.scroll = b - (e.offsetX - L.gx) / S.zoom;
    } else S.scroll += (e.deltaX || (e.shiftKey ? e.deltaY : 0)) / S.zoom;
    S.scroll = clamp(S.scroll, 0, Math.max(0, S.p.end - 2));
    fitted = false;
    dirty = true;
  },
  { passive: false },
);
addEventListener('keydown', (e) => {
  if (!S.p || (e.target.closest?.('#menu,#note,#sounds') && e.code !== 'Escape')) return;
  const m = e.metaKey || e.ctrlKey,
    k = S.p.clips.find((c) => c.id === S.sel);
  if (e.code === 'Space') {
    e.preventDefault();
    play();
  } else if (m && e.code === 'KeyZ') {
    e.preventDefault();
    e.shiftKey ? swap(redo, undo) : swap(undo, redo);
  } else if (e.code === 'Escape') {
    $('#menu').style.display = 'none';
    S.sel = null;
  } else if (k && (e.code === 'Backspace' || e.code === 'Delete'))
    mutate(() => {
      S.p.clips = S.p.clips.filter((c) => c !== k);
    });
  else if (k && m && e.code === 'KeyD') {
    e.preventDefault();
    mutate(() => {
      const n = { ...k, id: newId(), at: k.at + k.len };
      S.p.clips.push(n);
      S.sel = n.id;
      grow();
    });
  } else if (k && !m && e.code === 'KeyS') {
    const b = Math.round(player.bar() * 16) / 16;
    if (b > k.at && b < k.at + k.len)
      mutate(() => {
        const n = { ...k, id: newId(), at: b, len: k.at + k.len - b, fi: 0 };
        if (k.src != null || k.pat) n.src = (k.src || 0) + b - k.at;
        if (k.rev) {
          n.src = k.src;
          k.src += n.len;
        }
        k.len = b - k.at;
        k.fo = 0;
        S.p.clips.push(n);
      });
  }
  dirty = true;
});
$('#file').onchange = (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  if (f) addSong(f);
};
addEventListener('dragover', (e) => e.preventDefault());
addEventListener('drop', (e) => {
  e.preventDefault();
  const f = e.dataTransfer.files[0];
  if (f) addSong(f);
});
addEventListener('resize', size);
size();
let lastBar = -1;
function frame() {
  requestAnimationFrame(frame);
  if (!S.p || !L) return;
  S.playing = player.playing;
  S.bar = player.bar();
  if (!dirty && S.bar === lastBar && !S.playing) return;
  lastBar = S.bar;
  const d = devicePixelRatio || 1;
  if (S.playing && !fitted && !drag) {
    const x = xOf(S, L, S.bar);
    if (x > L.gx + L.gw || x < L.gx) {
      S.scroll = Math.max(0, S.bar - 0.5);
      dirty = true;
    }
  }
  if (dirty) {
    dirty = false;
    hits = [];
    const c = back.getContext('2d', { alpha: false });
    c.setTransform(d, 0, 0, d, 0, 0);
    paint(c, S, L, hits);
  }
  cx.setTransform(1, 0, 0, 1, 0, 0);
  cx.drawImage(back, 0, 0);
  cx.setTransform(d, 0, 0, d, 0, 0);
  overlay(cx, S, L);
}
const all = await J('/api/songs');
if (all.length) await open(q.get('song') && all.some((s) => s.id === q.get('song')) ? q.get('song') : all[0].id);
else (($('#menu').style.display = 'none'), say('Drop a song here'));
requestAnimationFrame(frame);
window.studio = {
  S,
  exportMp4,
  render: (o) => renderMix(o || S.p, S.song, player.A),
  get player() {
    return player;
  },
  get hits() {
    return hits;
  },
  get L() {
    return L;
  },
  ready: true,
};
