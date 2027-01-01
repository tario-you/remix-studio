import { createHash } from 'node:crypto';
// node server.mjs [port]  -> the studio, on this computer only
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import { spawn } from 'node:child_process';
import { pipeline } from 'node:stream/promises';
import { fileURLToPath } from 'node:url';
const ROOT = path.dirname(fileURLToPath(import.meta.url)),
  SONGS = path.join(ROOT, 'songs'),
  WEB = path.join(ROOT, 'web'),
  OUT = path.join(ROOT, 'exports'),
  PORT = +(process.argv[2] || process.env.PORT || 4317);
process.env.PATH += `:/opt/homebrew/bin:/usr/local/bin:${os.homedir()}/.local/bin`; // where Homebrew and uv put things, for launches without a shell
for (const d of [SONGS, OUT]) fs.mkdirSync(d, { recursive: true });
const MIME = {
  html: 'text/html; charset=utf-8',
  jpg: 'image/jpeg',
  js: 'text/javascript',
  json: 'application/json',
  mp4: 'video/mp4',
  flac: 'audio/flac',
};
const run = (cmd, a, on, env) =>
  new Promise((ok, no) => {
    const p = spawn(cmd, a, { stdio: ['ignore', 'pipe', 'pipe'], env: { ...process.env, ...env } });
    let o = '';
    for (const s of [p.stdout, p.stderr])
      s.on('data', (d) => {
        o += d;
        on?.(String(d));
      });
    p.on('error', no);
    p.on('close', (c) => (c === 0 ? ok(o) : no(Object.assign(new Error(o.slice(-600) || 'stopped early'), { code: c }))));
  });
const J = (r, v, c = 200) => {
  r.writeHead(c, { 'content-type': MIME.json, 'cache-control': 'no-store' });
  r.end(JSON.stringify(v));
};
const body = async (q, max = 4e6) => {
  const c = [];
  let n = 0;
  for await (const d of q) {
    n += d.length;
    if (n > max) throw new Error('too big');
    c.push(d);
  }
  return Buffer.concat(c);
};
const dir = (id) => {
  const d = path.join(SONGS, path.basename(id));
  if (!fs.existsSync(d)) throw new Error('No such song');
  return d;
};
const clean = (s) =>
  s
    .replace(/[\/\\:*?"<>|\x00-\x1f]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 80) || 'remix';
async function toMp4(q, r, u) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'remix-')),
    vc = u.searchParams.get('v'),
    v = path.join(tmp, vc === 'ivf' ? 'v.ivf' : 'v.h264'),
    a = path.join(tmp, 'a.f32'),
    all = path.join(tmp, 'all');
  try {
    await pipeline(q, fs.createWriteStream(all));
    const n = +u.searchParams.get('audio');
    await pipeline(fs.createReadStream(all, { end: n - 1 }), fs.createWriteStream(a));
    await pipeline(fs.createReadStream(all, { start: n }), fs.createWriteStream(v));
    fs.rmSync(all);
    const ain = ['-f', 'f32le', '-ar', '44100', '-ac', '2', '-i', a],
      m = await run('ffmpeg', ['-hide_banner', ...ain, '-af', 'ebur128=peak=true', '-f', 'null', '-']),
      I = +m.match(/Integrated loudness:\s+I:\s+(-?[\d.]+)/)[1],
      g = Math.max(-20, Math.min(20, -13 - I));
    const f = path.join(OUT, `${clean(u.searchParams.get('name') || 'remix')}.mp4`),
      part = path.join(tmp, 'o.mp4');
    await run('nice', [
      '-n',
      '10',
      'ffmpeg',
      '-v',
      'error',
      '-y',
      '-fflags',
      '+genpts',
      '-r',
      '30',
      '-i',
      v,
      ...ain,
      '-map',
      '0:v',
      '-map',
      '1:a',
      '-c:v',
      'libx264',
      '-preset',
      'veryfast',
      '-crf',
      '24',
      '-tune',
      'animation',
      '-g',
      '150',
      '-threads',
      '2',
      '-pix_fmt',
      'yuv420p',
      '-af',
      `volume=${g.toFixed(2)}dB,alimiter=limit=0.87:attack=3:release=80:level=false`,
      '-c:a',
      'aac',
      '-b:a',
      '256k',
      '-movflags',
      '+faststart',
      part,
    ]);
    fs.copyFileSync(part, f);
    J(r, { file: path.basename(f), path: f, bytes: fs.statSync(f).size, lufsIn: I, gain: +g.toFixed(2) });
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}
async function importSong(q, r, u) {
  const name = clean(path.parse(u.searchParams.get('name') || 'song').name),
    id = `${Date.now().toString(36)}`,
    d = path.join(SONGS, id),
    ext = path.extname(u.searchParams.get('name') || '').replace(/[^.\w]/g, '') || '.mp3';
  fs.mkdirSync(d, { recursive: true });
  const f = path.join(d, `source${ext}`);
  r.writeHead(200, { 'content-type': 'text/plain; charset=utf-8' });
  try {
    await pipeline(q, fs.createWriteStream(f));
    await run('uv', ['run', '-q', path.join(ROOT, 'prep.py'), f, d, name], (s) => {
      for (const l of s.split('\n')) if (/^(Reading|Splitting|Finding|Drawing|Taking)/.test(l)) r.write(l + '\n');
    });
    r.end(`OK ${id}\n`);
  } catch (e) {
    fs.rmSync(d, { recursive: true, force: true });
    console.error(e);
    r.end(`ERR That file could not be read as a song\n`);
  }
}
// The library: songs/_library/lists.json names songs (hot ones, liked ones). Asked for, a song is found, downloaded and
// split into layers, one at a time, out of sight in _library/work until it is whole.
const LIB = path.join(SONGS, '_library'),
  QUEUE = path.join(LIB, 'queue.json'),
  read = (f, or) => {
    try {
      return JSON.parse(fs.readFileSync(f, 'utf8'));
    } catch {
      return or;
    }
  },
  lib = { queue: read(QUEUE, []), now: null, bad: {}, tries: {}, dry: false, wet: new Set() },
  lists = () => read(path.join(LIB, 'lists.json'), []),
  ready = () =>
    fs
      .readdirSync(SONGS)
      .filter((s) => fs.existsSync(path.join(SONGS, s, 'song.json')))
      .map((s) => {
        const x = read(path.join(SONGS, s, 'song.json'), {});
        return {
          id: s,
          title: x.title,
          start: best(x),
          sung: fs.existsSync(path.join(SONGS, s, 'lyrics.json')),
          stems: x.stems?.length || 0,
        };
      }),
  MISSING = path.join(LIB, 'missing.json'),
  keep = () => {
    fs.mkdirSync(LIB, { recursive: true });
    fs.writeFileSync(QUEUE, JSON.stringify(lib.queue));
  };
// With nothing waiting, the echo comes out of the voices, song by song. The result waits in the song's dry folder until
// the song is next opened, so nothing changes under a page that has it open.
function takeEcho() {
  if (lib.dry || fs.existsSync(path.join(LIB, 'away'))) return; // away: another machine is on it
  const id = lists()
    .flatMap((l) => l.songs.map((x) => x.key))
    .find((k) => {
      const d = path.join(SONGS, k);
      return (
        !lib.wet.has(k) &&
        !fs.existsSync(path.join(d, 'dry')) &&
        read(path.join(d, 'song.json'), {}).stems?.includes('air') === false
      );
    });
  if (!id) return;
  lib.dry = true;
  run('nice', ['-n', '15', 'uv', 'run', '-q', path.join(ROOT, 'dry.py'), path.join(SONGS, id), 'later'])
    .catch((e) => {
      console.error(e);
      if ([null, 137, 143].includes(e.code)) return new Promise((ok) => setTimeout(ok, 9e4));
      lib.wet.add(id); // this voice keeps its echo
    })
    .then(() => ((lib.dry = false), nextSong()));
}
function dryNow(d) {
  const w = path.join(d, 'dry');
  if (!fs.existsSync(w)) return;
  // what was slowed from the old voice is made again
  for (const f of fs.readdirSync(d))
    if (/^[\d.]+_-?[\d.]+_-?[\d.]+$/.test(f)) fs.rmSync(path.join(d, f), { recursive: true, force: true });
  if (fs.existsSync(path.join(w, 'vocals.flac'))) fs.rmSync(path.join(d, 'vocals.pcm'), { force: true });
  for (const f of fs.readdirSync(w)) fs.renameSync(path.join(w, f), path.join(d, f));
  fs.rmSync(w, { recursive: true, force: true });
}
// A song can have two voices: the one split out of it and the real recording. The one not in use waits in voice/, and
// voice/using says which is in. What was slowed or tuned from the old one is made again.
function voice(id, use) {
  const d = dir(id),
    w = path.join(d, 'voice'),
    now = path.join(w, 'using');
  if (!['real', 'split'].includes(use) || !fs.existsSync(now)) throw new Error('This song has one voice');
  if (fs.readFileSync(now, 'utf8').trim() === use) return;
  if (jobs.has(id)) throw new Error('A new speed or pitch is still being made. Try again in a moment');
  const files = ['vocals.pcm', 'air.pcm', 'peaks.bin'];
  if (!files.every((f) => fs.existsSync(path.join(w, f)) && fs.existsSync(path.join(d, f))))
    throw new Error('That voice is not here');
  for (const f of files) {
    fs.renameSync(path.join(d, f), path.join(w, `${f}.old`));
    fs.renameSync(path.join(w, f), path.join(d, f));
    fs.renameSync(path.join(w, `${f}.old`), path.join(w, f));
  }
  fs.writeFileSync(now, use);
  for (const f of fs.readdirSync(d))
    if (/^[\d.]+_-?[\d.]+_-?[\d.]+$/.test(f) || f === 'tuned' || f === 'takes')
      fs.rmSync(path.join(d, f), { recursive: true, force: true });
}
// Every song's lyrics, kept in memory and read again when one changes. What is typed is looked for as it is written, then by
// how it sounds: in pinyin, or in characters that sound the same or nearly so, because some lines are only written down by ear.
const sheets = new Map(),
  spoken = new Map(); // a character -> its pinyin, learned from the lyrics themselves
const fold = (t) => t.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
// gen for geng, si for shi: how it is often said, and often typed
const near = (p) => p.replace(/([aei]n)g+/g, '$1').replace(/([zcs])h/g, '$1');
const WORDS = /[\u3400-\u9fff]|[\u3040-\u30ff]|[\uac00-\ud7af]|[a-z0-9à-ÿ]+(?:'[a-z]+)?/g;
function sung() {
  const have = new Set();
  for (const { id, title } of ready()) {
    const f = path.join(SONGS, id, 'lyrics.json'),
      at = fs.statSync(f, { throwIfNoEntry: false })?.mtimeMs;
    if (!at) continue;
    have.add(id);
    if (sheets.get(id)?.at === at) continue;
    const lines = read(f, {}).lines || [];
    for (const l of lines) {
      l.f = fold(l.t);
      l.g = l.s ? fold(l.s) : l.f;
      l.q = fold(l.p);
      l.e = near(l.q);
      const w = (l.s || l.t).toLowerCase().replace(/’/g, "'").match(WORDS) || [],
        p = l.p.split(' ');
      if (w.length === p.length) w.forEach((c, i) => /[\u3400-\u9fff]/.test(c) && spoken.set(c, p[i]));
    }
    sheets.set(id, { at, title, lines });
  }
  for (const k of sheets.keys()) if (!have.has(k)) sheets.delete(k);
  return sheets;
}
function inLyrics(text) {
  const q = fold(text),
    all = sung(),
    look = (key, q) => {
      const out = [];
      for (const [id, { title, lines }] of all) {
        const l = [];
        lines.forEach((x, i) => {
          // in one line, or begun in it and ended in the next
          const a = key(x),
            b = lines[i + 1] && lines[i + 1].a - x.b < 4 ? key(lines[i + 1]) : '';
          if (a.some((s) => s.includes(q)) || (b && a.some((s, k) => (s + b[k]).includes(q) && !b[k].includes(q))))
            l.push({ i, a: x.a, b: x.b, t: x.t, h: x.h });
        });
        if (l.length) out.push({ id, title, n: l.length, lines: l.slice(0, 3) });
      }
      return out.sort((a, b) => b.n - a.n);
    };
  if (!q) return [];
  const by = look((x) => [x.f, x.g], q);
  if (by.length) return by;
  const p = [...q].map((c) => spoken.get(c) ?? c).join('');
  if (p.length < 4) return [];
  const said = look((x) => [x.q], p);
  return said.length ? said : look((x) => [x.e], near(p));
}
// A song that is not open can be heard too, whole or one stem at a time. It plays from its best part on, or from a second
// of it, and its layers stay packed.
const best = (s) => Math.max(0, (s.t0 || 0) + ((s.hook?.[0] ?? 0) * 240) / s.bpm);
// The DJ's own file. The page of a mix whose main song was found plays that song's original, but the times of the songs in
// the mix are seconds of this file.
const djs = (id) => {
  const c = still(path.join(LIB, 'src', `${id}.json`), {}),
    f = path.join(LIB, 'src', path.basename(c.file || '-'));
  return fs.existsSync(f) ? { f, sec: c.sec } : null;
};
const byOriginal = (from, songs) => songs.length > 0 && !/^Split from (the|a) DJ mix/.test(from);
// the song whose original it is, of those in the mix
const mainOf = (from, songs) => songs.find((x) => from?.includes(x.title)) || songs[0];
// a second of the original, on the clock of the DJ's file: where he plays it, or else where the mix is fullest
const inMix = (main, sec, id) => {
  for (const b of main?.bits || []) if (b.at?.length && sec >= b.from && sec < b.to) return b.at[0][0] + (sec - b.from) / (b.speed || 1);
  // else where the mix first sings the line the original has there, or the next one that the DJ kept
  const { lines: mix = [] } = still(path.join(LIB, 'orig', id, 'mix-lyrics.json'), {}),
    { lines = [] } = still(path.join(dir(id), 'lyrics.json'), {});
  for (const l of lines.filter((l) => l.b > sec && l.t.length > 3).slice(0, 8)) for (const m of mix) if (m.t === l.t) return m.a;
  return full(id) ?? [...(main?.at || [])].sort((a, b) => b[1] - b[0] - (a[1] - a[0]))[0]?.[0] ?? 0;
};
// else the second from which most of its tracks play for a while: where the DJ lets everything in
const fullest = new Map();
const full = (id) => {
  const f = path.join(LIB, 'orig', id, 'tracks.json'),
    at = fs.statSync(f, { throwIfNoEntry: false })?.mtimeMs;
  if (!at) return;
  if (fullest.get(id)?.at !== at) {
    const on = (read(f, {}).tracks || []).filter((t) => t.id !== 'rest').flatMap((t) => t.at),
      much = (s) => on.reduce((n, [a, b]) => n + Math.max(0, Math.min(b, s + 16) - Math.max(a, s)), 0),
      all = [...new Set(on.map(([a]) => a))].map((s) => [much(s), s]).sort(([m, s], [n, t]) => n - m || s - t);
    fullest.set(id, { at, is: all[0]?.[1] });
  }
  return fullest.get(id).is;
};
const parts = (id) => {
  const d = dir(id),
    s = read(path.join(d, 'song.json'), null);
  if (!s) throw new Error('This song is not ready');
  const { from, real = [], songs = [], swap } = read(path.join(d, 'stems.json'), {}),
    c = covers().inside;
  for (const x of songs) x.cover = coverOf(c[`${x.title}|${x.artist}`]);
  const mix = byOriginal(from, songs) ? djs(id)?.sec : 0; // else what plays is the mix itself
  // the shouts, chops and effects a DJ lays over the songs, each cut out: [{id, t, at: [[from, to]...] in the mix, file, from}]
  const little = ['voices', 'sounds'].flatMap((k) =>
    read(path.join(LIB, 'orig', id, `little-${k}.json`), []).map((x) => ({ ...x, id: `${k}:${x.id}`, voice: k === 'voices' })),
  );
  return { dur: s.dur, start: mix ? inMix(mainOf(from, songs), best(s), id) : best(s), stems: s.stems, n: s.peaks, from, real, songs, swap, mix, little };
};
function preview(q, r, id, u) {
  const d = dir(id),
    { start, stems, real, songs, little } = parts(id),
    part = u.searchParams.get('part') || 'song',
    inner = [...songs.flatMap((x) => x.stems), ...little].find((x) => x.file === part), // not this song itself, so its best second says nothing
    dj = part === 'mix' && djs(id),
    own = inner || real.find((x) => x.file === part) || dj,
    at = Math.max(
      0,
      Math.min(u.searchParams.has('at') ? +u.searchParams.get('at') || 0 : inner ? 0 : start, (own?.sec ?? 1e9) - 0.5),
    ),
    to = +u.searchParams.get('to') || 0, // only this far: a bit that is played round and round
    whole = to > at && to - at <= 20, // a short one is loaded whole, to repeat without a gap; a long one streams
    use = part === 'song' ? stems : stems.filter((s) => s === part);
  if (!own && !use.length) throw new Error('No such stem');
  const from = (f) => ['-ss', at.toFixed(3), ...(to > at ? ['-t', (to - at).toFixed(3)] : []), '-i', f],
    ins = own
      ? from(dj ? dj.f : path.join(d, own.file))
      : use.flatMap((s) => {
          const f = path.join(d, `${s}.pcm`);
          return fs.existsSync(f) ? ['-f', 's16le', '-ar', '44100', '-ac', '2', ...from(f)] : from(path.join(d, `${s}.flac`));
        }),
    mix = use.length > 1 ? ['-filter_complex', `amix=inputs=${use.length}:normalize=0`] : ['-map', '0:a:0'],
    out = whole ? ['-c:a', 'pcm_s16le', '-f', 'wav', '-'] : ['-c:a', 'libmp3lame', '-b:a', '192k', '-f', 'mp3', '-'],
    p = spawn('ffmpeg', ['-v', 'error', '-nostdin', ...ins, ...mix, ...out], { stdio: ['ignore', 'pipe', 'inherit'] });
  p.on('error', () => r.destroy());
  r.on('close', () => p.kill('SIGKILL')); // stopped, or another one was pressed
  r.writeHead(200, { 'content-type': whole ? 'audio/wav' : 'audio/mpeg', 'cache-control': 'no-store' });
  p.stdout.pipe(r);
}
// ---- the tracks of a song, each a file as long as the song. Together they are what is heard, to the sample, so turning
// one off takes out just that. A DJ mix has those cut from the DJ's file, any other song its split layers.
const KIND = { vocals: 'voice', air: 'echo', drums: 'drums', bass: 'bass' };
const tracks = (id) => {
  const d = dir(id),
    { dur, stems, mix } = parts(id),
    { dur: sec, tracks: cut = [] } = still(path.join(LIB, 'orig', id, 'tracks.json'), {}),
    own = cut.map((x) => ({ ...x, f: path.join(d, 'tracks', path.basename(x.file)) }));
  if (own.length && own.every((x) => fs.existsSync(x.f))) return { dur: sec, cut: true, tracks: own };
  if (mix) return { dur: mix, tracks: [{ id: 'mix', t: 'The whole mix', kind: 'rest', f: djs(id).f }] };
  return {
    dur,
    tracks: stems.map((s, i) => {
      const f = path.join(d, `${s}.pcm`);
      return { id: s, kind: KIND[s] || 'tune', i, f: fs.existsSync(f) ? f : path.join(d, `${s}.flac`) };
    }),
  };
};
const RAW = ['-f', 's16le', '-ar', '44100', '-ac', '2'],
  AT_ONCE = 10; // tracks in one stream
// all of them side by side from a second on, for the page to turn up and down
function playTracks(r, id, u) {
  const { dur, tracks: all } = tracks(id),
    g = Math.max(0, +u.searchParams.get('g') || 0),
    t = all.slice(g * AT_ONCE, (g + 1) * AT_ONCE),
    at = Math.max(0, Math.min(+u.searchParams.get('at') || 0, dur - 0.2)),
    ins = t.flatMap((x) => [...(x.f.endsWith('.pcm') ? RAW : []), '-ss', at.toFixed(3), '-i', x.f]),
    same = t.map((_, i) => `[${i}:a:0]aresample=44100,aformat=sample_fmts=s16:channel_layouts=stereo,apad[a${i}]`),
    join = `${t.map((_, i) => `[a${i}]`).join('')}${t.length > 1 ? `amerge=inputs=${t.length}` : 'anull'}[o]`;
  if (!t.length) throw new Error('No such tracks');
  const p = spawn(
    'ffmpeg',
    ['-v', 'error', '-nostdin', ...ins, '-filter_complex', [...same, join].join(';'), '-map', '[o]', '-t', (dur - at).toFixed(3)].concat(
      ['-f', 's16le', '-c:a', 'pcm_s16le', '-'],
    ),
    { stdio: ['ignore', 'pipe', 'inherit'] },
  );
  p.on('error', () => r.destroy());
  r.on('close', () => p.kill('SIGKILL'));
  r.writeHead(200, {
    'content-type': 'application/octet-stream',
    'cache-control': 'no-store',
    'x-tracks': t.map((x) => encodeURIComponent(x.id)).join(' '),
    'x-groups': Math.ceil(all.length / AT_ONCE),
  });
  p.stdout.pipe(r);
}
// how loud each track is, 25 times a second, 0 to 255. Read once, then kept beside the tracks.
const FINE = 25,
  loudness = new Map();
const loudOf = (f) =>
  new Promise((ok) => {
    const p = spawn('ffmpeg', ['-v', 'error', '-nostdin', '-i', f, '-ac', '1', '-ar', '4000', '-f', 's16le', '-'], {
        stdio: ['ignore', 'pipe', 'ignore'],
      }),
      all = [];
    p.stdout.on('data', (b) => all.push(b));
    p.on('error', () => ok(''));
    p.on('close', () => {
      const b = Buffer.concat(all),
        step = 4000 / FINE,
        o = Buffer.alloc(Math.ceil(b.length / 2 / step));
      for (let i = 0; i * 2 + 1 < b.length; i++) {
        const v = Math.abs(b.readInt16LE(i * 2)) >> 7,
          k = Math.floor(i / step);
        if (v > o[k]) o[k] = Math.min(255, v);
      }
      ok(o.toString('base64'));
    });
  });
async function loud(id, all) {
  const d = dir(id),
    key = all.map((x) => `${x.id} ${fs.statSync(x.f, { throwIfNoEntry: false })?.mtimeMs}`).join('|'),
    f = path.join(LIB, 'orig', id, 'loud.json');
  if (all[0]?.i != null) {
    // the split layers were measured when the song came in, 100 times a second
    const b = fs.readFileSync(path.join(d, 'peaks.bin')),
      n = Math.floor(b.length / all.length);
    return Object.fromEntries(
      all.map((x) => {
        const o = Buffer.alloc(Math.ceil(n / 4));
        for (let i = 0; i < n; i++) o[i >> 2] = Math.max(o[i >> 2], b[x.i * n + i]);
        return [x.id, o.toString('base64')];
      }),
    );
  }
  const kept = still(f, {});
  if (kept.key === key) return kept.of;
  if (!loudness.has(key))
    loudness.set(
      key,
      (async () => {
        const of = {},
          left = [...all];
        await Promise.all([0, 1, 2].map(async () => { for (let x; (x = left.shift()); ) of[x.id] = await loudOf(x.f); }));
        fs.writeFileSync(`${f}.part`, JSON.stringify({ key, of }));
        fs.renameSync(`${f}.part`, f);
        return of;
      })().finally(() => loudness.delete(key)),
    );
  return loudness.get(key);
}
// every note of every track: [start, end, pitch, loudness] and hits [time, drum, loudness], in seconds
const notesOf = (id, cut) => {
  if (cut) return still(path.join(LIB, 'orig', id, 'track-notes.json'), {});
  const d = dir(id),
    { t0, bpm } = read(path.join(d, 'song.json'), {}),
    bar = 240 / bpm;
  return Object.fromEntries(
    Object.entries(read(path.join(d, 'notes.json'), {})).map(([k, l]) => [
      k,
      { notes: l.map(([a, n, m, v]) => [+(t0 + a * bar).toFixed(3), +(t0 + (a + n) * bar).toFixed(3), Math.round(m), v]) },
    ]),
  );
};
// all that is sung and said, on the clock of what plays
const wordsOf = (id) => {
  const { lines } = still(path.join(LIB, 'orig', id, 'mix-lyrics.json'), {});
  if (lines) return lines;
  const { from, songs = [] } = read(path.join(dir(id), 'stems.json'), {}),
    l = read(path.join(dir(id), 'lyrics.json'), {}).lines || [];
  if (!byOriginal(from, songs)) return l.map(({ a, b, t, h }) => ({ a, b, t, h }));
  // these are on the clock of the original, so each goes to where the DJ plays it
  const main = mainOf(from, songs);
  return (main.bits || [])
    .filter((x) => x.part !== 'music')
    .flatMap(({ from, to, speed = 1, at = [] }) =>
      at.flatMap(([s]) =>
        l
          .filter((x) => x.b > from + 0.3 && x.a < to - 0.3)
          .map((x) => ({
            a: +(s + (Math.max(x.a, from) - from) / speed).toFixed(2),
            b: +(s + (Math.min(x.b, to) - from) / speed).toFixed(2),
            t: x.t,
            h: x.h,
            song: main.title,
          })),
      ),
    )
    .sort((a, b) => a.a - b.a);
};
const deskOf = async (id) => {
  const { dur, cut, tracks: all } = tracks(id),
    peaks = await loud(id, all);
  return {
    dur,
    cut,
    fine: FINE,
    tracks: all.map(({ id, t, kind, at }) => ({ id, t, kind, at, peaks: peaks[id] })),
    notes: notesOf(id, cut),
    lines: wordsOf(id),
  };
};
// changes when any of these does, so an open page reads them again
const stamp = (id) =>
  ['tracks', 'track-notes', 'mix-lyrics'].map((k) => fs.statSync(path.join(LIB, 'orig', id, `${k}.json`), { throwIfNoEntry: false })?.mtimeMs || 0).join();
// Songs split on another machine arrive packed, at a third of the size, and are unpacked the first time they are opened.
const opening = new Map();
const unpack = (d) => {
  if (!opening.has(d))
    opening.set(
      d,
      Promise.all(
        fs
          .readdirSync(d)
          .filter((f) => f.endsWith('.flac'))
          .map(async (f) => {
            const a = path.join(d, f),
              b = path.join(d, `${path.parse(f).name}.pcm`);
            await run('ffmpeg', ['-v', 'error', '-y', '-i', a, '-f', 's16le', '-ar', '44100', '-ac', '2', `${b}.part`]);
            fs.renameSync(`${b}.part`, b);
            fs.rmSync(a);
          }),
      ).finally(() => opening.delete(d)),
    );
  return opening.get(d);
};
// Every song of the lists is found and downloaded by itself, before anyone presses it.
let filling = null;
const fill = () => {
  if (filling || !fs.existsSync(path.join(LIB, 'lists.json'))) return;
  const log = fs.openSync(path.join(LIB, 'fill.log'), 'a');
  filling = spawn('nice', ['-n', '10', 'uv', 'run', '-q', path.join(ROOT, 'fill.py'), LIB], { stdio: ['ignore', log, log] });
  filling.on('error', () => {});
  filling.on('close', () => {
    fs.closeSync(log);
    setTimeout(() => (filling = null), 6e4); // looked at again the next time the page asks, a minute later at the soonest
  });
};
async function nextSong() {
  if (lib.now) return;
  if (!lib.queue.length) return takeEcho();
  const key = lib.queue[0],
    x = lists()
      .flatMap((l) => l.songs)
      .find((y) => y.key === key),
    src = path.join(LIB, 'src'),
    work = path.join(LIB, 'work', key),
    step = (s) => (lib.now = { key, step: s, since: lib.now?.since || Date.now() });
  step('Finding the song');
  try {
    if (!x) throw new Error('That song is not in the lists');
    fs.mkdirSync(src, { recursive: true });
    const card = path.join(src, `${key}.json`);
    let got = read(card, null);
    if (!got || !fs.existsSync(path.join(src, got.file))) {
      const a = [
        '--title',
        x.title,
        '--artist',
        x.artist || '',
        '--sec',
        `${x.sec || 0}`,
        '--out',
        path.join(src, key),
        '--near',
        ...(x.url ? ['--url', x.url] : []),
      ];
      let o = '';
      await run('uv', ['run', '-q', path.join(ROOT, 'find.py'), ...a], (s) => {
        o += s;
        if (/^Downloading/m.test(s)) step('Downloading');
      }).catch((e) => {
        throw new Error(o.match(/"error": "([^"]+)"/)?.[1] || 'The song could not be downloaded', { cause: e });
      });
      got = JSON.parse(o.split('\n').findLast((l) => l.startsWith('{')));
      got.file = path.basename(got.file);
      fs.writeFileSync(card, JSON.stringify(got));
    }
    step('Splitting into layers');
    // while another machine splits the list, this song goes to its front; if it takes too long, it is done here
    const whole = () => fs.existsSync(path.join(SONGS, key, 'song.json'));
    for (let i = 0; i < 300 && !whole() && fs.existsSync(path.join(LIB, 'away')); i++)
      await new Promise((r) => setTimeout(r, 2000));
    if (!whole()) {
      // stopped half way through the layers last time: start them again
      if (!fs.existsSync(path.join(work, 'beats.json'))) fs.rmSync(work, { recursive: true, force: true });
      await run(
        'nice',
        ['-n', '10', 'uv', 'run', '-q', path.join(ROOT, 'prep.py'), path.join(src, got.file), work, x.title],
        (s) => {
          const l = s.split('\n').findLast((y) => /^(Reading|Splitting|Finding|Drawing|Taking)/.test(y));
          if (l) step(l.replace('stems', 'layers'));
        },
        { ECHO_LATER: '1' },
      );
      fs.renameSync(work, path.join(SONGS, key));
    }
  } catch (e) {
    // stopped from outside, as a computer short of memory does: it keeps its place and goes on later
    if ([null, 137, 143].includes(e.code) && (lib.tries[key] = (lib.tries[key] || 0) + 1) < 20) {
      step('Waiting for free memory');
      return setTimeout(() => ((lib.now = null), nextSong()), 9e4);
    }
    console.error(e);
    lib.bad[key] = /^(That|The|No) /.test(e.message) ? e.message : 'This song could not be split into layers';
  }
  lib.queue = lib.queue.filter((k) => k !== key);
  lib.now = null;
  keep();
  nextSong();
}
function askSong(key) {
  if (!lists().some((l) => l.songs.some((s) => s.key === key))) throw new Error('unknown song');
  delete lib.bad[key];
  // what he asks for now goes ahead of what is waiting
  lib.queue = [...(lib.now ? [lib.now.key] : []), key, ...lib.queue].filter((k, i, a) => a.indexOf(k) === i);
  keep();
  nextSong();
}
// what is downloaded, and which of it is another version than the one asked for
const cards = new Map(),
  found = () => {
    const d = path.join(LIB, 'src'),
      have = (fs.existsSync(d) ? fs.readdirSync(d) : []).filter((f) => f.endsWith('.json')).map((f) => f.slice(0, -5));
    for (const k of have) {
      const f = path.join(d, `${k}.json`),
        at = fs.statSync(f, { throwIfNoEntry: false })?.mtimeMs;
      if (cards.get(k)?.at !== at) cards.set(k, { at, near: read(f, {}).near });
    }
    return { have, near: Object.fromEntries(have.filter((k) => cards.get(k)?.near).map((k) => [k, cards.get(k).near])) };
  };
// a file of the library, read again only once it has changed
const seen = new Map();
const still = (f, no, take = (x) => x) => {
  const at = fs.statSync(f, { throwIfNoEntry: false })?.mtimeMs;
  if (!at) return no;
  if (seen.get(f)?.at !== at) seen.set(f, { at, is: take(read(f, no)) });
  return seen.get(f).is;
};
const covers = () => still(path.join(LIB, 'covers.json'), { songs: {}, inside: {} });
const coverOf = (c) => (c ? `/songs/_library/covers/${c.file}` : undefined);
// how many songs a mix is made of, and how many stems there are to hear beside the split layers: those of the songs in it,
// and the real recordings, where a real voice stands in for the split one
const inIt = (id) =>
  still(path.join(SONGS, id, 'stems.json'), { mix: 0, more: 0 }, ({ from, songs = [], real = [] }) => ({
    mix: songs.length,
    dj: byOriginal(from, songs) ? mainOf(from, songs) : null,
    more:
      songs.reduce((n, x) => n + x.stems.length, 0) + real.length - (real.some((x) => x.voice && x.name === 'Voice') ? 1 : 0),
  }));
// when the page's own code last changed, so an open page knows it is old
const code = () => Math.max(...fs.readdirSync(path.join(ROOT, 'web')).map((f) => fs.statSync(path.join(ROOT, 'web', f)).mtimeMs));
const library = () => ({
  code: code(),
  lists: lists(),
  ready: ready().map((s) => {
    const { mix, more, dj } = inIt(s.id);
    // whole: what plays when the song is played, the DJ's own file or the stems, and from which second
    return { ...s, mix, stems: s.stems + more, ...(dj ? { whole: 'mix', start: inMix(dj, s.start, s.id) } : { whole: 'song' }) };
  }),
  covers: Object.fromEntries(Object.entries(covers().songs).map(([k, c]) => [k, coverOf(c)])),
  ...found(),
  jobs: {
    ...Object.fromEntries(lib.queue.map((k, i) => [k, { step: i ? `Waiting, ${i} ahead` : 'Next' }])),
    ...Object.fromEntries(Object.entries({ ...read(MISSING, {}), ...lib.bad }).map(([k, e]) => [k, { error: e.error || e }])),
    ...(lib.now ? { [lib.now.key]: lib.now } : {}),
  },
});
// Making a tempo, key and voice. What was asked for comes first; then, while nothing else is asked, the pitches
// either side of it, so the next click on Lower or Higher is instant.
const jobs = new Map(); // song id -> the one running
const made = (d, t) => {
  const f = path.join(d, `${t.bpm}_${t.key}_${t.voice}`, 'made');
  const l = fs.existsSync(f) ? fs.readFileSync(f, 'utf8').split('\n') : [];
  return t.now.every((s) => l.includes(t.parts(s)));
};
function make(id, d, t, nice, next) {
  const dirOf = path.join(d, `${t.bpm}_${t.key}_${t.voice}`),
    p = spawn(
      'nice',
      [
        '-n',
        nice,
        'uv',
        'run',
        '-q',
        path.join(ROOT, 'stretch.py'),
        d,
        `${t.bpm}`,
        `${t.key}`,
        `${t.voice}`,
        ...t.use,
        `now=${t.now}`,
      ],
      { stdio: ['ignore', 'pipe', 'inherit'] },
    ),
    j = { p, t, to: new Set() };
  jobs.set(id, j);
  p.stdout.on('data', (b) => j.to.forEach((x) => x.write(b)));
  p.on('close', (c) => {
    if (c === 0) fs.appendFileSync(path.join(dirOf, 'made'), t.now.map((s) => t.parts(s) + '\n').join(''));
    for (const x of j.to) x.end(c ? 'ERR\n' : 'Ready\n');
    if (jobs.get(id) !== j) return;
    jobs.delete(id);
    if (c === 0) next?.();
  });
  return j;
}
function stretch(r, id, u) {
  const d = dir(id),
    n = (k, lo, hi) => {
      const v = Number(u.searchParams.get(k));
      if (!Number.isFinite(v)) throw new Error('bad number');
      return Math.max(lo, Math.min(hi, v));
    },
    l = (k, re) => (u.searchParams.get(k) || '').split(',').filter((x) => re.test(x)),
    use = l('use', /^\w+:[\d.]+:[\d.]+$/),
    t = {
      bpm: n('bpm', 30, 220),
      key: n('key', -12, 12),
      voice: n('voice', -8, 8),
      use,
      now: l('now', /^\w+$/),
      parts: (s) => use.filter((x) => x.startsWith(`${s}:`)).join(',') || `${s}:all`,
    },
    same = (a) =>
      a &&
      a.bpm === t.bpm &&
      a.key === t.key &&
      a.voice === t.voice &&
      t.now.every((s) => a.now.includes(s) && a.parts(s) === t.parts(s)),
    near = () => {
      const k = [-1, 1, -2, 2, -3].map((x) => t.key + x).filter((x) => x >= -8 && x <= 10),
        next = k.map((key) => ({ ...t, key })).find((x) => !made(d, x));
      if (next && !jobs.has(id)) make(id, d, next, '15', near);
    };
  r.writeHead(200, { 'content-type': 'text/plain; charset=utf-8', 'cache-control': 'no-store' });
  let j = jobs.get(id);
  const done = made(d, t);
  if (j && !(same(j.t) && !done)) {
    jobs.delete(id);
    j.p.kill();
    j = null;
  }
  if (done) {
    r.end('Ready\n');
    fs.utimesSync(path.join(d, `${t.bpm}_${t.key}_${t.voice}`), new Date(), new Date());
    return near();
  }
  if (!j) {
    const old = fs
      .readdirSync(d)
      .filter((x) => /^[\d.]+_-?[\d.]+_-?[\d.]+$/.test(x))
      .map((x) => [fs.statSync(path.join(d, x)).mtimeMs, x])
      .sort((a, b) => b[0] - a[0])
      .slice(12);
    for (const [, x] of old) fs.rmSync(path.join(d, x), { recursive: true, force: true });
    j = make(id, d, t, '5', near);
  }
  j.to.add(r);
  r.on('close', () => j.to.delete(r));
}
async function take(r, id, u) {
  // a few seconds of the voice in another size, for listening only
  const d = dir(id),
    n = ['bpm', 'key', 'voice', 'a', 'b'].map((k) => Number(u.searchParams.get(k)));
  if (n.some((v) => !Number.isFinite(v)) || n[4] - n[3] > 30 || n[4] <= n[3]) throw new Error('bad number');
  const f = path.join(d, 'takes', `${n.join('_')}.pcm`);
  if (!fs.existsSync(f)) {
    const [bpm, key, voice, a, b] = n.map(String);
    await run('nice', ['-n', '5', 'uv', 'run', '-q', path.join(ROOT, 'stretch.py'), d, bpm, key, voice, '--take', a, b, f]);
  }
  r.writeHead(200, { 'content-type': 'application/octet-stream', 'cache-control': 'no-store' });
  fs.createReadStream(f).pipe(r);
}
async function tune(q, r, id) {
  // her voice with some notes moved
  const d = dir(id),
    e = JSON.parse(await body(q));
  if (!Array.isArray(e) || e.some((x) => !(x[1] > x[0]) || !(x[2] === null || Math.abs(x[2]) <= 24)))
    throw new Error('bad notes');
  const n = createHash('sha1').update(JSON.stringify(e)).digest('hex').slice(0, 16),
    t = path.join(d, 'tuned'),
    f = path.join(t, `${n}.pcm`);
  if (!fs.existsSync(f)) {
    await new Promise((ok, no) => {
      const p = spawn('uv', ['run', '-q', path.join(ROOT, 'tune.py'), d, f], { stdio: ['pipe', 'ignore', 'inherit'] });
      p.on('close', (c) => (c ? no(new Error('That note did not move')) : ok()));
      p.stdin.end(JSON.stringify(e));
    });
    const old = fs
      .readdirSync(t)
      .map((x) => [fs.statSync(path.join(t, x)).mtimeMs, x])
      .sort((a, b) => b[0] - a[0])
      .slice(8);
    for (const [, x] of old) fs.rmSync(path.join(t, x));
  }
  return J(r, { file: n });
}
http
  .createServer(async (q, r) => {
    try {
      const u = new URL(q.url, `http://${q.headers.host}`),
        ok = /^(localhost|127\.0\.0\.1)(:\d+)?$/;
      if (!ok.test(q.headers.host || '') || (q.headers.origin && !ok.test(new URL(q.headers.origin).host))) {
        r.writeHead(403);
        return r.end();
      }
      const m = u.pathname.match(/^\/api\/(\w+)(?:\/([^/]+))?(?:\/(\w+))?$/);
      if (m) {
        const [, a, id, act] = m;
        if (a === 'songs' && !id) return J(r, ready());
        if (a === 'lyrics') return J(r, inLyrics(u.searchParams.get('q') || ''));
        if (a === 'library' && !id) {
          fill();
          return J(r, library());
        }
        if (a === 'library' && q.method === 'POST') return (askSong(id), J(r, { ok: 1 }));
        if (a === 'songs' && act === 'remix' && q.method === 'PUT') {
          const b = await body(q);
          JSON.parse(b);
          fs.writeFileSync(path.join(dir(id), 'remix.json'), b);
          return J(r, { ok: 1 });
        }
        if (a === 'songs' && act === 'mp4' && q.method === 'POST') {
          dir(id);
          return await toMp4(q, r, u);
        }
        if (a === 'songs' && act === 'stretch' && q.method === 'POST') return stretch(r, id, u);
        if (a === 'songs' && act === 'tune' && q.method === 'POST') return await tune(q, r, id);
        if (a === 'songs' && act === 'stems') return J(r, { ...parts(id), stamp: stamp(id) });
        if (a === 'songs' && act === 'tracks') return J(r, await deskOf(id));
        if (a === 'songs' && act === 'play') return playTracks(r, id, u);
        if (a === 'songs' && act === 'preview') return preview(q, r, id, u);
        if (a === 'songs' && act === 'voice' && q.method === 'POST')
          return (voice(id, u.searchParams.get('use')), J(r, { ok: 1 }));
        if (a === 'songs' && act === 'take' && q.method === 'POST') return await take(r, id, u);
        if (a === 'import' && q.method === 'POST') return await importSong(q, r, u);
        if (a === 'reveal' && q.method === 'POST') {
          const f = path.join(OUT, path.basename(u.searchParams.get('f') || ''));
          if (f.endsWith('.mp4') && fs.existsSync(f))
            spawn(...(process.platform === 'darwin' ? ['open', ['-R', f]] : ['xdg-open', [OUT]])).on('error', () => {});
          return J(r, { ok: 1 });
        }
        return J(r, { error: 'unknown' }, 404);
      }
      const w = decodeURIComponent(u.pathname),
        base = w.startsWith('/songs/') ? SONGS : WEB,
        p = path.normalize(path.join(base, w === '/' ? 'index.html' : w.replace(/^\/songs\//, '/')));
      if (base === SONGS && /^\/songs\/\w+\/song\.json$/.test(w)) {
        // a song is being opened
        dryNow(path.dirname(p));
        await unpack(path.dirname(p));
      }
      if (!p.startsWith(base + path.sep) || !fs.existsSync(p) || !fs.statSync(p).isFile()) {
        r.writeHead(404);
        return r.end();
      }
      const size = fs.statSync(p).size,
        h = {
          'content-type': MIME[path.extname(p).slice(1)] || 'application/octet-stream',
          // a cover is named after what is in it, so it never changes
          'cache-control': w.startsWith('/songs/_library/covers/') ? 'max-age=31536000, immutable' : 'no-store',
          'accept-ranges': 'bytes',
        },
        g = /bytes=(\d+)-(\d*)/.exec(q.headers.range || '');
      if (g) {
        const a = +g[1],
          b = Math.min(size - 1, g[2] ? +g[2] : size - 1);
        if (a > b) {
          r.writeHead(416);
          return r.end();
        }
        r.writeHead(206, { ...h, 'content-range': `bytes ${a}-${b}/${size}`, 'content-length': b - a + 1 });
        return fs.createReadStream(p, { start: a, end: b }).pipe(r);
      }
      r.writeHead(200, { ...h, 'content-length': size });
      fs.createReadStream(p).pipe(r);
    } catch (e) {
      console.error(e);
      if (!r.headersSent) J(r, { error: String(e.message || e) }, 500);
      else r.end();
    }
  })
  .listen(PORT, '127.0.0.1', () => {
    console.log(`Remix studio: http://localhost:${PORT}`);
    nextSong();
    fill();
    setInterval(fill, 6e5);
  });
