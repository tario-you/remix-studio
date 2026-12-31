import { songLibrary } from './library.js';
import { lyricPanel } from './lyrics.js';
import { TRACKS, T, SR, FPS, Assets, Player, renderMix, barSec, variant, linked, recorded } from './engine.js';
import { FEELS, feel, stutter, unstutter, putFx, beat } from './remix.js';
import { layout, paint, overlay, barAt, xOf, rows, rollPat, sung } from './view.js';
import { DJ, SOUNDS, MORE } from './sounds.js';
import { SLOTS } from './keys.js';
import { keyPanel } from './keypanel.js';
import { beatPanel, OWN } from './beatpanel.js';
import { stemPanel } from './stempanel.js';
const $ = (s) => document.querySelector(s),
  cv = $('#c'),
  cx = cv.getContext('2d', { alpha: false }),
  back = document.createElement('canvas'),
  q = new URLSearchParams(location.search),
  silent = q.has('silent');
const S = {
  tab: 'hear',
  panel: true,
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
const DOCK = 340,
  docked = () => S.panel && innerWidth >= 1000, // wide windows keep the panel at the side, narrow ones give it a tab
  measure = () => {
    const w = innerWidth - (docked() ? DOCK : 0);
    document.documentElement.style.setProperty('--dock', docked() ? `${DOCK}px` : '0px');
    L = layout(w, innerHeight, false, S.p, innerWidth < 1000);
    if (!L[S.tab]) S.tab = L.hear ? 'hear' : 'roll';
    place();
    return w;
  };
const fresh = (id, keep) => feel(id, S.song, S.peaks.subarray(0, S.song.peaks), S.plans, keep);
const setFit = () => {
  if (!L) return;
  S.scroll = Math.max(0, S.p.from - 0.3);
  S.zoom = (L.gw - 8) / (S.p.end - S.scroll + 0.3);
};
const size = () => {
  const d = devicePixelRatio || 1,
    w = measure();
  for (const c of [cv, back]) {
    c.width = w * d;
    c.height = innerHeight * d;
  }
  cv.style.width = `${w}px`;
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
// which 12 s pieces of which stems this project plays, in its tempo, key and voice
const wants = (p) => {
  const sb = 240 / S.song.bpm,
    on = new Set(['vocals']),
    use = new Set(),
    span = (stem, a, b) => {
      on.add(stem);
      for (let i = Math.max(0, Math.floor((a - 3) / 12)); i * 12 < Math.min(S.song.dur, b + 3); i++)
        use.add(`${stem}:${i * 12}:${i * 12 + 12}`);
    };
  for (const c of p.clips) {
    const r = recorded(c);
    if (r && !p.tracks[c.tr].hide) span(r.stem, S.song.t0 + r.src * sb, S.song.t0 + (r.src + c.len) * sb);
  }
  if (S.song.chop && (!p.tracks.chops.hide || !p.tracks.hichop.hide))
    span('vocals', S.song.chop.a, S.song.chop.a + S.song.chop.d);
  return `use=${[...use].sort()}&now=${[...on].sort()}`;
};
const asked = new Set();
// her moved notes, in seconds of the song
const moved = (p) => {
  if (!p.tape || !p.tune) return '';
  const sb = 240 / S.song.bpm,
    e = [];
  for (const n of S.song.notes?.vocals || []) {
    const v = p.tune[n[0].toFixed(4)];
    if (v || v === null) e.push([+(S.song.t0 + n[0] * sb).toFixed(3), +(S.song.t0 + (n[0] + n[1]) * sb).toFixed(3), v]);
  }
  return e.length ? JSON.stringify(e) : '';
};
const tuned = new Map([['', null]]);
const retuned = async (p) => {
  const k = moved(p);
  if (!tuned.has(k)) tuned.set(k, (await J(`/api/songs/${id}/tune`, { method: 'POST', body: k })).file);
  const A = player.A;
  if (A.tuned === tuned.get(k)) return;
  A.tuned = tuned.get(k);
  A.regions = A.regions.filter((r) => r.stem !== 'vocals');
  A.rev.clear();
};
const ready = (p) => asked.has(`${id} ${variant(p)} ${wants(p)}`) && player.A.tuned === tuned.get(moved(p));
const stretched = async (p) => {
  // made once, then kept
  const v = variant(p),
    w = wants(p),
    k = `${id} ${v} ${w}`;
  if (asked.has(k)) return;
  if (p.tape && !w.includes('harmony')) return void asked.add(k); // the recording as it is
  const [b, key, o] = p.tape ? [S.song.bpm, 0, 0] : v.split('_'),
    r = await fetch(`/api/songs/${id}/stretch?bpm=${b}&key=${key}&voice=${o}&${w}`, { method: 'POST' }),
    rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
  let all = '';
  for (;;) {
    const { done, value } = await rd.read();
    if (done) break;
    all += value;
    const m = all.match(/Stretching \d+%/g);
    if (m && variant(S.p) === v) {
      S.busy = m.at(-1).replace('Stretching', 'Changing');
      dirty = true;
    }
  }
  if (variant(S.p) === v) S.busy = null;
  dirty = true;
  if (!/Ready\n$/.test(all)) {
    if (variant(S.p) !== v || (p === S.p && wants(p) !== w)) return; // changed again meanwhile
    throw new Error('That change did not render');
  }
  asked.add(k);
  if (player.A.v === v) ((player.A.regions = []), player.A.rev.clear()); // what was read before may have gaps where the new parts are
};
let speedT = null,
  resume = null, // the bar to carry on from once the new pitch or speed is ready
  tuneT;
const retune = () => {
  if (player.playing) {
    resume = player.bar();
    player.stop();
  }
  S.playing = false;
  S.tuning = true;
  S.busy = 'Changing';
  dirty = true;
  save();
  clearTimeout(tuneT);
  tuneT = setTimeout(async () => {
    try {
      const v = variant(S.p);
      await player.A.ensure(S.p);
      if (variant(S.p) !== v || !ready(S.p)) return; // changed again meanwhile: that one finishes the job
      S.busy = null;
      player.p = S.p;
      S.tuning = false;
      if (resume != null) {
        player.pos = resume;
        resume = null;
        await play();
      }
    } catch (e) {
      S.tuning = false;
      S.busy = null;
      say(e.message);
    }
  }, 350); // several quick clicks make one change
};
const touched = (hard = true) => {
  // a DJ clip lasts as long as it was said, whatever the tempo
  for (const c of S.p.clips) if (c.shot && c.sec) c.len = c.sec / barSec(S.p);
  if (S.demo) hush();
  dirty = true;
  save();
  if (S.tuning || player.A.v !== variant(S.p) || !ready(S.p)) {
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
  measure();
  if (fitted) setFit();
  dirty = true;
  list();
};
const pickPats = () => {
  const k = Object.keys(S.p.pats),
    find = (tr) => !S.p.tracks[tr].hide && k.find((x) => S.p.pats[x].tr === tr);
  if (!S.p.pats[S.beat]) S.beat = k.find((x) => S.p.pats[x].kind === 'steps');
  const now = rollPat(S);
  if (!now || S.p.tracks[now.tr].hide)
    S.pat =
      find('gtr') ||
      find('keys') ||
      find('line') ||
      find('hold') ||
      find('strings') ||
      find('bells') ||
      find('pad') ||
      find('sub') ||
      k.find((x) => S.p.pats[x].kind === 'notes');
};
const newId = () => `u${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;

async function open(song) {
  await Promise.all([loadShots(), keys.load(), beats.load()]);
  S.side ??= 'stems';
  lyrics.opened();
  player?.stop();
  id = song;
  const b = `songs/${id}`;
  S.song = await J(`${b}/song.json`);
  S.peaks = new Uint8Array(await (await fetch(`${b}/peaks.bin`)).arrayBuffer());
  S.stemPeak = S.song.stems.map((_, i) => {
    const a = Array.from(S.peaks.subarray(i * S.song.peaks, (i + 1) * S.song.peaks)).sort((x, y) => x - y);
    return a[Math.floor(a.length * 0.995)];
  });
  const plan = await fetch(`${b}/plan.json`);
  S.plans = plan.ok ? await plan.json() : null;
  const read = await fetch(`${b}/notes.json`);
  if (read.ok) S.song.notes = await read.json();
  const have = await fetch(`${b}/remix.json`);
  S.p = have.ok ? await have.json() : null;
  if (S.p?.v !== 2) S.p = fresh('real');
  const n = fresh('real'),
    add = TRACKS.map((t) => t.id).filter((k) => !S.p.tracks[k]);
  if (add.length) {
    // saved before these sounds existed: add them, switched off
    for (const k of add) S.p.tracks[k] = { ...n.tracks[k], hide: true, mute: true };
    S.p.clips.push(...n.clips.filter((c) => add.includes(c.tr)).map((c) => ({ ...c, id: `n${c.id}` })));
    S.p.pats = { ...n.pats, ...S.p.pats };
  }
  // the echo was still in the voice when this remix was made: its layer comes in switched off, over the same stretches
  if (S.song.stems.includes('air') && !S.p.clips.some((c) => c.tr === 'air')) {
    S.p.clips.push(...S.p.clips.filter((c) => c.tr === 'vocals').map((c) => ({ ...c, id: `e${c.id}`, tr: 'air' })));
    Object.assign(S.p.tracks.air, { hide: true, mute: true });
  }
  if (S.p.master.room !== 1 || S.p.master.echo !== 1) {
    // saved when one knob scaled every track's effect: keep the sound, let each slider stand for itself
    for (const t of Object.values(S.p.tracks)) ((t.rev *= S.p.master.room), (t.dly *= S.p.master.echo));
    Object.assign(S.p.master, { room: 1, echo: 1 });
  }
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
    if (S.demo) hush();
    S.playing = false;
    dirty = true;
  };
  list();
  A.tuned = null;
  A.make = async (p) => {
    await stretched(p);
    if (p.tape) await retuned(p);
  };
  S.ready = A.ensure(S.p).catch((e) => {
    S.busy = null;
    say(e.message);
  });
  dirty = true;
}
async function play() {
  library.quiet();
  keys.stop();
  stems.stop();
  if (S.demo) return hush();
  if (S.tuning) {
    resume = resume == null ? player.pos : null; // starts, or doesn't, when the new pitch is ready
    return;
  }
  if (!S.playing) await S.ready;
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
      l = layout(W / k, H / k, true, p),
      bs = barSec(p),
      V = { ...S, p, playing: true, busy: null, sel: null, rv: {}, rollG: null, lev: new Float32Array(TRACKS.length + 1) };
    V.scroll = Math.max(0, p.from - 0.2);
    V.zoom = (l.gw - 4) / (p.end - V.scroll + 0.15);
    const sink = [],
      [enc, kind] = await encoder(W, H, sink),
      n = Math.floor(sec * FPS);
    let key = '';
    for (let i = 0; i < n; i++) {
      V.bar = Math.min(p.end, p.from + Math.max(0, i / FPS - 0.02) / bs);
      const on = (tr) => !p.tracks[tr].hide && p.clips.findLast((c) => c.tr === tr && V.bar >= c.at && V.bar < c.at + c.len)?.pat;
      V.beat = on('tk') || on('kit') || V.beat;
      V.pat =
        SLOTS.map(on).find(Boolean) ||
        on('keys') ||
        on('gtr') ||
        on('line') ||
        on('chops') ||
        on('pluck') ||
        on('bells') ||
        on('hold') ||
        on('strings') ||
        on('pad') ||
        on('hichop') ||
        on('bounce') ||
        V.pat;
      if (V.rollG) follow(V, V.bar);
      const kk = `${V.beat}|${V.pat}|${V.rv.x}`;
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
// ---- the panel: press play to hear a sound on this song's chorus, switch it on to keep it
function hush() {
  if (!S.demo) return;
  player.stop();
  player.pos = S.keep;
  S.demo = null;
  S.lev.fill(0);
  dirty = true;
  list();
}
async function hear(key, make) {
  const same = S.demo === key;
  library.quiet();
  hush();
  keys.stop();
  stems.stop();
  if (same) return;
  if (player.playing) player.stop();
  S.keep = player.pos;
  S.demo = key;
  S.wait = true;
  list();
  try {
    await S.ready;
    const p = await make();
    if (S.demo !== key) return;
    await player.play(p, p.from, silent);
    if (S.demo !== key) return hush();
  } catch (e) {
    S.demo = null;
    say(e.message);
    setTimeout(() => say(''), 5000);
  }
  S.wait = false;
  list();
}
const only = (p, a, b) => {
  // keep just bars a..b
  p.clips = p.clips
    .filter((c) => c.at < b && c.at + c.len > a)
    .map((c) => {
      const s = Math.max(c.at, a),
        e = Math.min(c.at + c.len, b);
      return {
        ...c,
        at: s,
        len: e - s,
        src: c.src == null ? c.src : c.rev ? c.src : c.src + s - c.at,
        fo: e < c.at + c.len ? 0.06 : c.fo,
      };
    });
  Object.assign(p, { from: a, end: b, tail: 0.35, loop: { on: false, a: 1, b: 9 } });
  return p;
};
const hearFeel = (id) => () => {
  const p = fresh(id, S.p);
  const at = id === 'real' ? 1 : (p.sections.find((s) => s.name === 'Last hook')?.at ?? 1); // the same chorus each time
  return only(p, at - 0.3, at + 4);
};
const example = (row, fn) => async () => {
  const p = fresh('one', S.p),
    sec = p.sections.find((s) => s.name === 'Last hook') || p.sections[0],
    a = sec.at,
    b = a + 2,
    name = sec.name.toLowerCase().replace(/\s+/g, '-'),
    show = (tr, vol) => Object.assign(p.tracks[tr], { hide: false, mute: false, ...(vol == null ? {} : { vol }) });
  only(p, a - (row.lead || 0.3), b);
  const x = {
    a,
    b,
    song: S.song,
    voice: S.peaks.subarray(0, S.song.peaks),
    show,
    fx: (n) => putFx(p, n, true, 14),
    beat: () => {
      beat(p, true);
      p.clips = p.clips.filter((c) => c.tr !== 'kit').concat({ id: 'xk', tr: 'kit', at: a, len: b - a, pat: 'beat-dj', src: 0 });
    },
    mute: (tr) => {
      p.tracks[tr].mute = true;
    },
    put(tr, vol) {
      show(tr, vol);
      p.duck = 8;
      const pat = tr === 'kit' ? 'beat-full' : `${tr}-${name}`;
      if (!p.pats[pat]) return;
      p.clips = p.clips.filter((c) => c.tr !== tr).concat({ id: `x${tr}`, tr, at: a, len: b - a, pat, src: 0 });
    },
    riser() {
      show('fx', -4);
      const n = p.pats[`pad-${name}`].notes[0][2] + 12;
      p.clips = p.clips
        .filter((c) => c.tr !== 'fx')
        .concat(
          { id: 'xr', tr: 'fx', at: a - 1, len: 1, fx: 'riser', note: n },
          { id: 'xh', tr: 'fx', at: a, len: 1, fx: 'hit' },
        );
    },
    async take(by) {
      // the same words sung by a bigger or smaller person
      const c = p.clips.find((c) => c.tr === 'vocals'),
        sb = 240 / S.song.bpm,
        R = p.tape ? 1 : S.song.bpm / p.bpm,
        [bpm, key] = p.tape ? [S.song.bpm, 0] : [p.bpm, p.key],
        lo = +(S.song.t0 + c.src * sb - 0.1).toFixed(2),
        hi = +(S.song.t0 + (c.src + c.len) * sb + 0.1).toFixed(2),
        stem = `take${by}`;
      player.A.use(p);
      if (!player.A.find(stem, lo * R, hi * R)) {
        const r = await fetch(`/api/songs/${id}/take?bpm=${bpm}&key=${key}&voice=${p.voice + by}&a=${lo}&b=${hi}`, {
          method: 'POST',
        });
        if (!r.ok) throw new Error('That voice did not render');
        player.A.add(stem, lo * R, await r.arrayBuffer());
      }
      c.stem = stem;
    },
  };
  await fn(p, x);
  return p;
};
// ---- DJ clips: the shouts and hooks in songs/_clips, one row each
const KINDS = [
  ['', 'All'],
  ['std', 'TikTok vocals'],
  ['film', 'Movie lines'],
  ['spoken', 'Spoken'],
  ['anime', 'Anime and games'],
  ['hook', 'Hooks'],
  ['shot', 'One-shots'],
  ['hype', 'Hype'],
  ['mc', 'MC 喊麦'],
  ['tag', 'Tags'],
];
const shots = { all: [], q: '', kind: '', pad: null, on: null };
const mk = (t, c, x) => {
  const e = document.createElement(t);
  if (c) e.className = c;
  if (x != null) e.textContent = x;
  return e;
};
const loadShots = async () => {
  // any list in the clips folder; one caught half written is picked up at the next look
  const l = (
    await Promise.all(
      ['hunt', 'songs', 'packs'].map((f) =>
        fetch(`/songs/_clips/${f}.json`, { cache: 'no-store' })
          .then((r) => (r.ok ? r.json() : []))
          .catch(() => shots.all.filter((a) => a.list === f))
          .then((x) => x.map((a) => ({ ...a, list: f }))),
      ),
    )
  ).flat();
  const have = new Set(),
    all = l.filter((a) => !have.has(a.id) && have.add(a.id));
  const now = JSON.stringify(all);
  if (now === shots.was) return;
  shots.was = now;
  // the lines TikTok and Douyin remixes keep using come first
  shots.all = all.sort((a, b) => (b.kind === 'std') - (a.kind === 'std'));
  if (S.side === 'clips') list();
};
const sides = (el) => {
  const w = el('div', 'sides');
  for (const [k, l] of [
    ['stems', 'Stems'],
    ['lyrics', 'Lyrics'],
    ['clips', 'DJ clips'],
    ['keys', 'Keyboards'],
    ['beats', 'TikTok beats'],
    ['sounds', 'Sounds and effects'],
  ]) {
    const b = el('button', (S.side || 'sounds') === k ? 'on' : '', l);
    b.dataset.k = `side${k}`;
    b.onclick = () => {
      S.side = k;
      keys.stop();
      stems.stop();
      $('#sounds').scrollTop = 0;
      list();
    };
    w.append(b);
  }
  return w;
};
const hearShot = (a) => {
  const same = shots.on === a.id;
  shots.pad?.pause();
  shots.on = null;
  if (!same) {
    // on top of the song if it is playing, like a DJ hitting a pad
    const x = (shots.pad = new Audio(`/songs/_clips/${a.id}.flac`));
    x.volume = silent ? 0 : 1;
    shots.on = a.id;
    x.onended = x.onerror = () => {
      if (shots.pad === x) ((shots.on = null), shotRows());
    };
    x.play().catch(() => {});
  }
  shotRows();
};
const putShot = (a, at) =>
  mutate(() => {
    const bs = barSec(S.p),
      k = {
        id: newId(),
        tr: 'shout',
        at: Math.max(S.p.from, at),
        len: a.sec / bs,
        sec: a.sec,
        all: a.sec,
        shot: a.id,
        name: a.text,
      };
    S.p.clips.push(k);
    Object.assign(S.p.tracks.shout, { hide: false, mute: false });
    S.sel = k.id;
    S.track = 'shout';
    grow();
    size();
  });
// Every word typed has to be in the clip, in any order and without its apostrophes. A clip's `find` holds how people hear it.
const plain = (t) =>
  t
    .toLowerCase()
    .replace(/['’]/g, '')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
const shotRows = () => {
  const w = $('#shots');
  if (!w) return;
  const q = plain(shots.q).split(' '),
    l = shots.all.filter((a) => {
      const has = plain(`${a.text} ${a.zh || ''} ${a.from || ''} ${a.find || ''}`);
      return (!shots.kind || a.kind === shots.kind) && q.every((x) => has.includes(x));
    });
  w.replaceChildren(
    ...l.map((a) => {
      const on = shots.on === a.id,
        r = mk('div', on ? 'r on' : 'r'),
        h = mk('button', on ? 'hear on' : 'hear', on ? 'Stop' : 'Play'),
        t = mk('div', 't'),
        u = mk('button', 'use', 'Add');
      h.dataset.i = on ? '■' : '▶';
      h.setAttribute('aria-label', `${on ? 'Stop' : 'Hear'} ${a.text}`);
      h.onclick = () => hearShot(a);
      t.append(mk('b', '', a.text), mk('p', '', [a.zh, a.from].filter(Boolean).join(' · ')));
      u.setAttribute('aria-label', `Add ${a.text} at the playhead`);
      u.onclick = () => putShot(a, Math.round(player.bar() * 4) / 4);
      r.draggable = true;
      r.ondragstart = (e) => e.dataTransfer.setData('text/x-clip', a.id);
      r.append(h, t, u);
      return r;
    }),
    ...(l.length ? [] : [mk('p', 'lead', shots.all.length ? 'Nothing matches.' : 'No clips yet.')]),
  );
};
const clipList = (n) => {
  if (!$('#shots')) {
    const q = mk('input', 'find'),
      c = mk('div', 'kinds');
    Object.assign(q, { type: 'search', placeholder: 'Search the words or the song', value: shots.q });
    q.setAttribute('aria-label', 'Search DJ clips');
    q.oninput = () => ((shots.q = q.value), shotRows());
    const w = mk('div');
    w.id = 'shots';
    n.replaceChildren(mk('div'), q, c, w);
  }
  n.children[0].replaceWith(sides(mk));
  n.children[2].replaceChildren(
    ...KINDS.flatMap(([k, l]) => {
      const m = shots.all.filter((a) => !k || a.kind === k).length,
        b = mk('button', shots.kind === k ? 'on' : '', `${l} ${m}`);
      if (!m && shots.kind !== k) return [];
      b.onclick = () => ((shots.kind = k), clipList(n));
      return b;
    }),
  );
  shotRows();
};
setInterval(() => document.visibilityState === 'visible' && S.side === 'clips' && loadShots(), 15000);
function list() {
  const n = $('#sounds');
  if (!S.p || n.contains(document.activeElement?.matches?.('input[type=range]:active') ? document.activeElement : null)) return;
  const p = S.p,
    keep = n.scrollTop,
    focus = document.activeElement?.dataset?.k;
  if (S.side === 'clips') return clipList(n);
  if (S.side === 'keys') return keys.list(n);
  if (S.side === 'beats') return beats.list(n);
  if (S.side === 'stems') return stems.list(n);
  if (S.side === 'lyrics') return lyrics.list(n);
  const el = (t, c, x) => {
    const e = document.createElement(t);
    if (c) e.className = c;
    if (x != null) e.textContent = x;
    return e;
  };
  const btn = (key, label, name, make) => {
    const on = S.demo === key,
      b = el('button', on ? 'hear on' : 'hear', on ? (S.wait ? 'Loading' : 'Stop') : label);
    b.dataset.k = key;
    b.dataset.i = on ? (S.wait ? '…' : '■') : '▶';
    b.setAttribute('aria-label', on ? `Stop ${name}` : `Hear ${name}${label === 'Play' ? '' : `, ${label.toLowerCase()}`}`);
    b.onclick = () => hear(key, make);
    return b;
  };
  const line = (key, name, why, plays, right, below) => {
    const r = el('div', S.demo?.startsWith(`${key}:`) ? 'r on' : 'r'),
      t = el('div', 't');
    t.append(el('b', '', name), el('p', '', why));
    const h = el('div', 'h');
    h.append(...plays);
    r.append(h, t);
    if (right) r.append(right);
    if (below) r.append(below);
    return r;
  };
  const sound = (a) => {
    const plays = a.hear.map(([l, fn], i) => btn(`${a.name}:${i}`, l, a.name, example(a, fn)));
    if (a.amount) {
      const o = a.amount.at === 'master' ? p.master : a.amount.at === 'vocals' ? p.tracks.vocals : p,
        s = el('input');
      Object.assign(s, { type: 'range', min: a.amount.min ?? 0, max: a.amount.max, step: a.amount.step || 0.01 });
      s.value = o[a.amount.id] || 0;
      s.setAttribute('aria-label', `${a.name} in the remix`);
      s.onpointerdown = mark;
      s.oninput = () => {
        o[a.amount.id] = +s.value;
        dirty = true;
        if (!a.amount.late) touched(a.amount.id === 'pump');
      };
      if (a.amount.late) s.onchange = () => touched();
      const w = el('label', 'amt');
      w.append(el('span', '', 'In remix'), s);
      return line(a.name, a.name, a.why, plays, null, w);
    }
    const w = el('label', 'sw'),
      i = el('input');
    i.type = 'checkbox';
    i.setAttribute('role', 'switch');
    i.setAttribute('aria-label', `${a.name} in the remix`);
    const t = p.tracks[a.track];
    i.checked = a.stutter
      ? p.clips.some((c) => c.st)
      : a.fx
        ? p.clips.some((c) => c.fx === a.fx)
        : a.beat
          ? !p.tracks.kit.hide && !p.tracks.kit.mute && p.clips.some((c) => c.pat === 'beat-dj')
          : !t.hide && !t.mute;
    i.onchange = () => {
      mark();
      if (a.stutter) i.checked ? stutter(p, S.song, S.peaks.subarray(0, S.song.peaks)) : unstutter(p);
      else if (a.fx) putFx(p, a.fx, i.checked, a.fx === 'riser' ? 0 : 6);
      else if (a.beat) beat(p, i.checked);
      else Object.assign(t, { mute: !i.checked, hide: !i.checked });
      pickPats();
      touched();
      resized();
    };
    w.append(i);
    return line(a.name, a.name, a.why, plays, w);
  };
  // the few things worth reaching for first
  const row = (name, why, ...ctl) => {
      const r = el('div', 'r adj'),
        t = el('div', 't');
      t.append(el('b', '', name), el('p', '', why));
      r.append(t, ...ctl);
      return r;
    },
    stepper = (key, down, up, shown) => {
      const w = el('div', 'st'),
        b = (l, d) => {
          const e = el('button', '', l);
          e.dataset.k = `${key}${d}`;
          e.onclick = () => nudge(key, d);
          return e;
        };
      w.append(b(down, -1), el('output', '', shown), b(up, 1));
      return w;
    },
    slider = (name, o, key, lo, hi) => {
      const w = el('label', 'amt'),
        s = el('input'),
        v = el('output'),
        off = el('button', '', 'Off'),
        show = () => {
          v.textContent = lo < 0 ? `${o[key] > 0 ? '+' : ''}${Math.round(o[key])} dB` : `${Math.round((o[key] / hi) * 100)}%`;
          off.className = o[key] < 0.005 ? 'on' : '';
        };
      Object.assign(s, { type: 'range', min: lo, max: hi, step: 0.01 });
      s.value = o[key];
      s.setAttribute('aria-label', name);
      s.onpointerdown = mark;
      s.oninput = () => {
        o[key] = +s.value;
        show();
        touched(false);
      };
      off.dataset.k = `${name}off`;
      off.setAttribute('aria-label', `${name} off`);
      off.onclick = () => {
        mark();
        o[key] = 0;
        s.value = 0;
        show();
        touched(false);
      };
      show();
      w.append(s, v, ...(lo < 0 ? [] : [off]));
      return w;
    },
    speed = () => {
      const w = el('label', 'amt'),
        s = el('input'),
        v = el('output', 'wide'),
        show = () => {
          const d = Math.abs(p.key).toFixed(1);
          v.textContent = `${Math.round((p.bpm / S.song.bpm) * 100)}%${d === '0.0' ? '' : `, ${d} ${p.key < 0 ? 'lower' : 'higher'}`}`;
        };
      Object.assign(s, { type: 'range', min: 60, max: 110, step: 0.5 });
      s.value = (p.bpm / S.song.bpm) * 100;
      s.setAttribute('aria-label', 'Speed and pitch');
      s.onpointerdown = mark;
      s.oninput = () => {
        linked(p, S.song, (S.song.bpm * s.value) / 100);
        show();
        dirty = true;
        speedT ??= setTimeout(() => {
          speedT = null;
          touched();
        }, 90); // heard while you drag
      };
      show();
      w.append(s, v);
      return w;
    },
    apart = (() => {
      const w = el('label', 'sw'),
        i = el('input');
      Object.assign(i, { type: 'checkbox', checked: !p.tape });
      i.setAttribute('role', 'switch');
      i.setAttribute('aria-label', 'Pitch on its own');
      i.onchange = () => {
        mark();
        p.tape = !i.checked;
        if (p.tape) linked(p, S.song, clamp(p.bpm, ...speeds()));
        else Object.assign(p, { bpm: Math.round(p.bpm), key: Math.round(p.key), voice: 0 });
        touched();
        list();
      };
      w.append(i);
      return w;
    })(),
    V = p.tracks.vocals,
    k = p.key,
    air = S.song.stems.includes('air') && p.tracks.air,
    adjust = [
      el('h2', '', 'Adjust'),
      ...(p.tape
        ? [row('Speed and pitch', 'Slower is also lower, like a record.', speed())]
        : [
            row(
              'Pitch',
              'The voice and the notes together.',
              stepper('key', 'Lower', 'Higher', k ? `${k > 0 ? '+' : '−'}${Math.abs(k)}` : 'Original'),
            ),
            row(
              'Tone',
              'Same notes, deeper or lighter voice.',
              stepper('voice', 'Deeper', 'Lighter', p.voice ? `${p.voice > 0 ? '+' : '−'}${Math.abs(p.voice)}` : 'Original'),
            ),
            row(
              'Speed',
              'Compared with the real song.',
              stepper('bpm', 'Slower', 'Faster', `${Math.round((p.bpm / S.song.bpm) * 100)}%`),
            ),
          ]),
      row('Pitch on its own', 'Change speed and pitch apart. Makes the voice a bit blurry.', apart),
    ];
  const parts = p.clips.filter((c) => c.band != null && !p.tracks[c.tr].hide);
  if (parts.length) {
    const w = el('label', 'sw'),
      i = el('input');
    Object.assign(i, { type: 'checkbox', checked: parts.every((c) => c.real) });
    i.setAttribute('role', 'switch');
    i.setAttribute('aria-label', 'Real instruments');
    i.onchange = () => {
      mark();
      for (const c of parts)
        if (i.checked) c.real = true;
        else delete c.real;
      touched();
      list();
    };
    w.append(i);
    adjust.push(row('Real instruments', 'On: the recording. Off: every part plays from its notes.', w));
  }
  if (air) {
    const w = el('label', 'sw'),
      i = el('input');
    Object.assign(i, { type: 'checkbox', checked: !air.hide && !air.mute });
    i.setAttribute('role', 'switch');
    i.setAttribute('aria-label', 'Echo in the song');
    i.onchange = () => {
      mark();
      Object.assign(air, { hide: !i.checked, mute: !i.checked });
      touched();
      resized();
    };
    w.append(i);
    adjust.push(row('Echo in the song', 'The dreamy echo recorded with the voice.', w));
  }
  adjust.push(
    row('Reverb', 'Adds space. Dreamy.', slider('Reverb', V, 'rev', 0, 0.8)),
    row('Echo', 'Words repeat and fade.', slider('Echo', V, 'dly', 0, 0.8)),
    row('Voice volume', '', slider('Voice volume', V, 'vol', -36, 6)),
  );
  if (!p.tracks.line.hide) adjust.push(row('Low note volume', '', slider('Low note volume', p.tracks.line, 'vol', -36, 6)));
  n.replaceChildren(
    sides(el),
    ...adjust,
    el('h2', '', 'Pick the feel'),
    ...FEELS.map((f) => {
      const u = el('button', p.feel === f.id ? 'use on' : 'use', p.feel === f.id ? 'In use' : 'Use this');
      u.setAttribute('aria-label', `Use ${f.name}`);
      u.onclick = () => {
        mark();
        // DJ clips, keyboards and TikTok beats stay when the feel changes
        const own = ['shout', ...SLOTS, ...OWN],
          was = S.p;
        S.p = fresh(f.id, was);
        for (const c of was.clips.filter((c) => own.includes(c.tr))) {
          S.p.clips.push(c);
          if (c.pat) S.p.pats[c.pat] = was.pats[c.pat];
        }
        for (const k of own) if (was.tracks[k]) S.p.tracks[k] = was.tracks[k];
        grow();
        S.sel = null;
        pickPats();
        player.pos = S.p.from;
        touched();
        resized();
      };
      return line(f.id, f.name, f.why, [btn(`${f.id}:0`, 'Play', f.name, hearFeel(f.id))], u);
    }),
    el('h2', '', 'From Chinese DJ songs'),
    el('p', 'lead', 'Play it on your chorus. Switch it on to put it in the remix.'),
    ...DJ.map(sound),
    el('h2', '', 'Hear a sound'),
    el('p', 'lead', 'Play it on your chorus. Switch it on or slide it up to put it in the remix.'),
    ...SOUNDS.map(sound),
    el('h2', '', 'More'),
    ...MORE.map(sound),
  );
  n.scrollTop = keep;
  if (focus) n.querySelector(`[data-k="${CSS.escape(focus)}"]`)?.focus({ preventScroll: true });
}
function place() {
  const n = $('#sounds'),
    r = L.hear;
  n.hidden = r ? S.tab !== 'hear' : !docked();
  Object.assign(
    n.style,
    r
      ? { left: `${r.x}px`, top: `${r.y}px`, width: `${r.w}px`, height: `${r.h}px` }
      : { left: `${innerWidth - DOCK}px`, top: '0', width: `${DOCK}px`, height: '100%' },
  );
}
const library = songLibrary({
  mk,
  J,
  open,
  current: () => id,
  file: () => $('#file').click(),
  box: $('#library'),
  silent,
  say,
  lyrics: { show: (...a) => lyrics.show(...a) },
  pause: () => {
    hush();
    keys.stop();
    stems.stop();
    if (S.playing) play();
  },
});
const songs = () => library.toggle();
const lyrics = lyricPanel({
  mk,
  J,
  sides,
  library,
  open: (k) => {
    library.hide();
    open(k);
  },
  id: () => id,
  title: () => S.song?.title || '',
  // the second of the open song that her voice is at, where the remix is playing
  remixAt: () => {
    if (!S.playing || !S.p) return null;
    const b = player.pos,
      c = S.p.clips.find((c) => c.tr === 'vocals' && c.src != null && b >= c.at && b < c.at + c.len);
    return c && !S.p.tracks.vocals.mute ? S.song.t0 + ((c.src + b - c.at) * 240) / S.song.bpm : null;
  },
  redraw: () => {
    S.side = 'lyrics';
    if (!S.panel) S.panel = true;
    size();
    list();
  },
});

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
const showPat = (k, c) => {
  if (!k && !(c && sung(S, c))) return;
  const steps = k && S.p.pats[k].kind === 'steps';
  if (steps) S.beat = k;
  else S.pat = k || `voice:${c.id}`;
  if (L.tabs) S.tab = steps ? 'rack' : 'roll';
  place(); // the Sounds panel lies over the tabs, so it has to make way
};
const mutate = (fn, hard = true) => {
  mark();
  fn();
  touched(hard);
};
// from the first edit on, a part plays its notes instead of the recording
const mine = () => {
  const l = S.p.clips.filter((c) => c.pat === S.pat && c.real);
  if (!l.length) return;
  l.forEach((c) => delete c.real);
  say(`${T[l[0].tr].name} in ${S.p.pats[S.pat].name} now plays your notes. Undo brings the recording back.`);
  setTimeout(() => say(''), 5000);
  list();
};
// one of her notes to another pitch, or silent (null). Kept by where it is in the song, so moving a clip keeps it.
const moveSung = (n, to) => {
  if (!S.p.tape) return say('Turn off “Pitch on its own” to move her notes', 'OK', () => say(''));
  mark();
  S.p.tune = { ...S.p.tune, [n[4]]: n[5] === null && to === null ? 0 : to };
  if (!S.p.tune[n[4]] && S.p.tune[n[4]] !== null) delete S.p.tune[n[4]];
  touched();
};
const TUNE = { bpm: [40, 160, 3], key: [-8, 10, 1], voice: [-5, 7, 0.5] };
const speeds = () => [S.song.bpm * 0.6, S.song.bpm * 1.1];
const nudge = (k, d) => {
  const [lo, hi, st] = TUNE[k],
    v = clamp(S.p[k] + d * st, lo, hi);
  if (v === S.p[k]) return;
  mark();
  if (S.p.tape) linked(S.p, S.song, clamp(k === 'key' ? S.song.bpm * 2 ** ((S.p.key + d / 2) / 12) : v, ...speeds()));
  else S.p[k] = v;
  touched();
  list();
};
let drag;
const down = {
  nudge: (h) => nudge(h.p, h.d),
  slide: (h, e) => {
    const o = S.p.tracks[h.t],
      set = (m) => {
        o[h.p] = h.lo + clamp((m.offsetX - h.x0) / h.w0, 0, 1) * (h.hi - h.lo);
        touched(false);
      };
    mark();
    set(e);
    return { move: set, up: list };
  },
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
    place();
  },
  async reset() {
    const r = await fetch(`songs/${id}/remix.default.json`);
    mark();
    S.p = r.ok ? await r.json() : fresh('real');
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
        const w = clamp(Math.round((v + ((y - m.offsetY) / 150) * a) / st) * st, lo, hi);
        if (S.p.tape) linked(S.p, S.song, clamp(h.p === 'key' ? S.song.bpm * 2 ** (w / 12) : w, ...speeds()));
        else S.p[h.p] = w;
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
    if (innerWidth < 1000) S.tab = 'hear';
    else S.panel = !S.panel;
    size();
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
      () => (h.p === 'pump' ? S.p.pats[S.beat]?.dip : null) ?? S.p[h.p],
      (v) => {
        if (h.p === 'pump' && S.p.pats[S.beat]?.dip != null) S.p.pats[S.beat].dip = v;
        else S.p[h.p] = v;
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
    const c = S.p.clips.filter((c) => c.tr === h.t).sort((a, b) => a.at - b.at);
    const k = c.find((c) => S.bar < c.at + c.len) || c[0];
    showPat(k?.pat, k);
    if (L.tabs && T[h.t].kind !== 'notes' && T[h.t].kind !== 'steps' && S.tab !== 'roll') S.tab = 'mix';
    place();
  },
  beat: (h) => {
    S.beat = h.id;
  },
  rolltr: (h) => {
    if (h.t === 'vocals') {
      const c = S.p.clips.filter((c) => c.tr === 'vocals').sort((a, b) => a.at - b.at),
        i = c.findIndex((c) => S.pat === `voice:${c.id}`),
        k = i < 0 ? c.find((c) => S.bar < c.at + c.len) || c[0] : c[(i + 1) % c.length];
      if (k) S.pat = `voice:${k.id}`;
      return;
    }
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
    showPat(k.pat, k);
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
          if (k.shot) k.sec = Math.min(k.len * barSec(S.p), k.all - (k.src || 0) * barSec(S.p));
          if (o.src != null && !o.pat) k.len = Math.min(k.len, max - o.src);
        } else {
          let s = clamp(snap(d, m), o.src != null ? -o.src : -o.at, o.len - 0.25);
          if (o.at + s < S.p.from) s = S.p.from - o.at;
          k.at = o.at + s;
          k.len = o.len - s;
          if (o.src != null || o.pat || o.shot) k.src = Math.max(0, (o.src || 0) + s);
          if (k.shot) k.sec = k.len * barSec(S.p);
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
    if (rollPat(S)?.sung) return;
    const g = S.rollG,
      P = rollPat(S),
      t = Math.floor(((e.offsetX - g.X0) / g.bw) * 16) / 16,
      m = g.hi - Math.floor((e.offsetY - g.gy) / g.kh);
    mark();
    const n = [t, 0.125, m, 0.7];
    P.notes.push(n);
    mine();
    player.preview(S.p, P.tr, m);
    touched();
    return {
      move: (v) => {
        n[1] = Math.max(0.0625, Math.ceil(((v.offsetX - g.X0) / g.bw - t) * 16) / 16);
        dirty = true;
      },
      up: () => touched(),
    };
  },
  note: (h, e) => {
    const g = { ...S.rollG },
      P = rollPat(S),
      n = P.notes[h.i],
      o = [...n],
      end = h.wide > 8 && h.x1 - e.offsetX < 6;
    if (P.sung) {
      let d = 0;
      return {
        move: (m) => {
          d = clamp(Math.round((e.offsetY - m.offsetY) / g.kh), -12, 12);
          S.p.tune = { ...S.p.tune, [n[4]]: (n[5] || 0) + d }; // shown while dragging, made when let go
          dirty = true;
        },
        up: () => {
          const to = (n[5] || 0) + d;
          S.p.tune = { ...S.p.tune, [n[4]]: n[5] };
          if (n[5] === undefined) delete S.p.tune[n[4]];
          if (d) moveSung(n, to);
        },
      };
    }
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
          mine();
        }
        const by = Math.round(dx * 16) / 16; // by whole steps, so a note between steps keeps its place
        if (end) n[1] = Math.max(0.03125, o[1] + by);
        else {
          n[0] = clamp(o[0] + by, 0, P.len - 0.03125);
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
  else if (h.k === 'note' && rollPat(S).sung) moveSung(rollPat(S).notes[h.i], null);
  else if (h.k === 'note')
    mutate(() => {
      S.p.pats[S.pat].notes.splice(h.i, 1);
      mine();
    });
  else if (h.k === 'step')
    mutate(() => {
      S.p.pats[S.beat].rows[h.row][h.i] = 0;
    });
  else if (h.k === 'fpt' && S.p.filter.length > 1) mutate(() => S.p.filter.splice(h.i, 1));
};
cv.addEventListener('contextmenu', (e) => e.preventDefault());
cv.addEventListener('pointerdown', (e) => {
  cv.focus();
  library.hide();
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
  if (!t || t.kind === 'fx' || t.kind === 'shot') return;
  const b = Math.floor(barAt(S, L, e.offsetX));
  mutate(() => {
    const near = S.p.clips.filter((c) => c.tr === t.id).sort((x, y) => Math.abs(x.at - b) - Math.abs(y.at - b))[0],
      k = { id: newId(), tr: t.id, at: Math.max(S.p.from, b), len: 4 };
    if (t.kind === 'audio') k.src = clamp(near ? near.src + b - near.at : b, 0, S.song.bars - 4);
    else if (t.kind !== 'tex')
      k.pat =
        t.kind === 'steps'
          ? S.beat
          : S.p.pats[S.pat]?.tr === t.id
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
    const g = S.rollG,
      z = S.rv;
    if (
      g &&
      L.roll &&
      (!L.tabs || S.tab === 'roll') &&
      e.offsetY > g.gy &&
      e.offsetY < g.gy + g.gh &&
      e.offsetX > g.gx - 34 &&
      e.offsetX < g.gx + g.gw
    ) {
      if (e.ctrlKey || e.metaKey) {
        const at = (e.offsetX - g.X0) / g.bw;
        z.bars = clamp(z.bars * Math.exp(e.deltaY * 0.01), 0.5, g.len);
        z.x = at - ((e.offsetX - g.gx) / g.gw) * z.bars;
      } else {
        z.x += (e.shiftKey ? e.deltaY : e.deltaX) / g.bw;
        if (!e.shiftKey) {
          z.dy = (z.dy || 0) - e.deltaY / g.kh;
          const k = Math.trunc(z.dy);
          z.top += k;
          z.dy -= k;
        }
      }
      dirty = true;
      return;
    }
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
// on the song page the space bar is for the song shown there, whatever was clicked last, and never for the remix behind it
const onSongs = (e) => e.code === 'Space' && library.S.shown && !e.target.closest?.('input:not([type=range]),textarea');
addEventListener('keydown', (e) => {
  if (!onSongs(e)) return;
  e.preventDefault();
  if (!e.repeat) library.space();
});
addEventListener('keyup', (e) => onSongs(e) && e.preventDefault()); // or the button in focus is pressed as well
addEventListener('keydown', (e) => {
  if (!S.p || ((library.S.shown || e.target.closest?.('#library,#note,#sounds')) && e.code !== 'Escape')) return;
  const m = e.metaKey || e.ctrlKey,
    k = S.p.clips.find((c) => c.id === S.sel);
  if (e.code === 'Space') {
    e.preventDefault();
    play();
  } else if (m && e.code === 'KeyZ') {
    e.preventDefault();
    e.shiftKey ? swap(redo, undo) : swap(undo, redo);
  } else if (e.code === 'Escape') {
    library.hide();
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
        if (k.src != null || k.pat || k.shot) n.src = (k.src || 0) + b - k.at;
        if (k.shot) ((n.sec = n.len * barSec(S.p)), (k.sec = (b - k.at) * barSec(S.p)));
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
  const f = e.dataTransfer.files[0],
    a = shots.all.find((x) => x.id === e.dataTransfer.getData('text/x-clip')),
    k = e.dataTransfer.getData('text/x-keys'),
    tk = beats.find(e.dataTransfer.getData('text/x-beat')),
    b = Math.round(barAt(S, L, e.offsetX) * 4) / 4;
  if (tk && e.target === cv) beats.put(tk, b);
  else if (k && e.target === cv) keys.put(...keys.find(k), b);
  else if (a && e.target === cv) putShot(a, b);
  else if (f) addSong(f);
});
addEventListener('resize', size);
const keys = keyPanel({
  S,
  mk,
  sides,
  mutate,
  player: () => player,
  grow,
  size,
  say,
  silent,
  newId,
  cv,
  pause: () => {
    hush();
    if (S.playing) play();
  },
});
const beats = beatPanel({ S, mk, sides, mutate, hear, only, player: () => player, grow, size, newId });
// the real recording of the voice instead of the one split out of the song, or back
const revoice = async (use) => {
  hush();
  if (S.playing) await play();
  await J(`/api/songs/${id}/voice?use=${use}`, { method: 'POST' });
  S.peaks = new Uint8Array(await (await fetch(`songs/${id}/peaks.bin`, { cache: 'no-store' })).arrayBuffer());
  asked.clear();
  tuned.clear();
  tuned.set('', null);
  Object.assign(player.A, { regions: [], tuned: null });
  player.A.rev.clear();
  S.ready = player.A.ensure(S.p);
  await S.ready;
  dirty = true;
};
const stems = stemPanel({
  revoice,
  S,
  mk,
  sides,
  mutate,
  id: () => id,
  size,
  silent,
  say,
  newId,
  pause: () => {
    library.quiet();
    hush();
    if (S.playing) play();
  },
});
size();
// the piano roll keeps up with the song: same track, whichever clip is playing, the page the playhead is on
const follow = (S, b) => {
  const P = rollPat(S);
  if (!P) return;
  const k = S.p.clips.find((c) => c.tr === P.tr && b >= c.at && b < c.at + c.len);
  if (!k) return;
  const want = P.sung ? `voice:${k.id}` : k.pat;
  if (want !== S.pat) ((S.pat = want), (dirty = true));
  const z = S.rv,
    g = S.rollG;
  if (!z || !g || z.pat !== S.pat) return;
  const x = P.sung ? b - k.at : (b - k.at + (k.src || 0)) % P.len;
  if (x < z.x || x > z.x + z.bars) ((z.x = Math.floor(x)), (z.top = null), (dirty = true));
};
let lastBar = -1;
function frame() {
  requestAnimationFrame(frame);
  if (!S.p || !L) return;
  S.playing = player.playing && !S.demo;
  S.bar = S.demo ? S.keep : player.bar();
  if (!dirty && S.bar === lastBar && !player.playing) return;
  lastBar = S.bar;
  const d = devicePixelRatio || 1;
  if (S.playing && !fitted && !drag) {
    const x = xOf(S, L, S.bar);
    if (x > L.gx + L.gw || x < L.gx) {
      S.scroll = Math.max(0, S.bar - 0.5);
      dirty = true;
    }
  }
  if (S.playing && !drag && L.roll && (!L.tabs || S.tab === 'roll')) follow(S, S.bar);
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
if (!all.length || sessionStorage.getItem('song')) library.show(); // the second: the page took new code by itself
requestAnimationFrame(frame);
window.studio = {
  example,
  hearFeel,
  sounds: [...DJ, ...SOUNDS, ...MORE],
  S,
  exportMp4,
  shots,
  loadShots,
  library,
  keys,
  beats,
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
