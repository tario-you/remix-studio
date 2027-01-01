// Plays all tracks of a song at once, each through a level of its own, so one can be muted or turned down while the rest
// go on. The server sends them side by side as they were recorded; here they are cut into half seconds and set in line.
// It answers to as much of an Audio element as the song page needs: play, pause, currentTime, onended.
const SR = 44100,
  STEP = SR / 2,
  AHEAD = 4; // seconds that lie ready
const nap = (ms) => new Promise((r) => setTimeout(r, ms));
// level(id): how loud a track is, 0 to 1.5. loud(): whether one is turned up past what it was. split(id, a, b): a track that
// is shown as several (the voice of each song in a mix) says which one has which seconds: [[id, from, to]...]
export function desk(url, at, { level, loud, split, silent }) {
  const stop = new AbortController(),
    gains = new Map();
  const gain = (id) => {
    if (!gains.has(id)) {
      const g = c.createGain();
      g.gain.value = level(id);
      g.connect(out);
      gains.set(id, g);
    }
    return gains.get(id);
  };
  let c,
    out,
    lim,
    t0 = null,
    off = false;
  // one stream carries up to thirty tracks; this hands it over half a second at a time
  const open = async (g) => {
    const r = await fetch(`${url}?at=${at.toFixed(3)}&g=${g}`, { signal: stop.signal });
    if (!r.ok) throw new Error('That did not play');
    const ids = r.headers.get('x-tracks').split(' ').map(decodeURIComponent),
      rd = r.body.getReader(),
      size = STEP * 4 * ids.length;
    let n = 0,
      buf = new Uint8Array(size),
      left = null;
    const next = async () => {
      while (n < size) {
        const p = left || (await rd.read()).value;
        left = null;
        if (!p) break;
        const k = Math.min(p.length, size - n);
        buf.set(p.subarray(0, k), n);
        n += k;
        if (k < p.length) left = p.subarray(k);
      }
      if (n < 4 * ids.length) return null;
      const s = new Int16Array(buf.buffer, 0, n >> 1);
      n = 0;
      buf = new Uint8Array(size);
      return s;
    };
    return { ids, next, groups: +r.headers.get('x-groups') };
  };
  const lay = (s, ids, t, sec) => {
    const n = ids.length * 2,
      len = Math.floor(s.length / n);
    ids.forEach((id, i) => {
      let some = false;
      for (let j = i * 2; j < s.length && !some; j += n) some = !!(s[j] || s[j + 1]);
      if (!some) return; // nothing to hear of it here
      for (const [who, from, to] of split(id, sec, sec + len / SR)) {
        const p = Math.max(0, Math.round((from - sec) * SR)),
          q = Math.min(len, Math.round((to - sec) * SR));
        if (q <= p) continue;
        const b = c.createBuffer(2, q - p, SR),
          L = b.getChannelData(0),
          R = b.getChannelData(1);
        for (let k = p, j = p * n + i * 2; k < q; k++, j += n) {
          L[k - p] = s[j] / 32768;
          R[k - p] = s[j + 1] / 32768;
        }
        const a = new AudioBufferSourceNode(c, { buffer: b });
        a.connect(gain(who));
        a.start(t + p / SR);
      }
    });
  };
  const run = async (all) => {
    for (let k = 0; !off; k++) {
      const got = await Promise.all(all.map((x) => x.next()));
      if (off) return;
      if (got.every((s) => !s)) {
        while (!off && c.currentTime < (t0 ?? 0) + (k * STEP) / SR) await nap(100);
        if (off) return;
        pad.ended = true;
        return pad.onended?.();
      }
      const soon = Math.ceil((c.currentTime + 0.08) * SR) / SR;
      t0 ??= soon;
      let t = t0 + (k * STEP) / SR;
      if (t < c.currentTime + 0.01) {
        t0 += soon - t; // it came late, so all that follows moves along
        t = soon;
      }
      got.forEach((s, g) => s && lay(s, all[g].ids, t, at + (k * STEP) / SR));
      while (!off && t - c.currentTime > AHEAD) await nap(120);
    }
  };
  // louder than it was recorded would crackle, so then the top is held down
  const route = () => {
    out.disconnect();
    out.connect(loud() ? lim : c.destination);
  };
  const pad = {
    ended: false,
    onended: null,
    async play() {
      c = new AudioContext({ sampleRate: SR });
      out = c.createGain();
      out.gain.value = silent ? 0 : 1;
      lim = new DynamicsCompressorNode(c, { threshold: -1.5, knee: 0, ratio: 20, attack: 0.002, release: 0.12 });
      lim.connect(c.destination);
      route();
      const one = await open(0),
        all = [one, ...(await Promise.all(Array.from({ length: one.groups - 1 }, (_, i) => open(i + 1))))];
      if (off) return;
      run(all).catch(() => off || pad.onended?.());
    },
    // the levels were changed
    levels() {
      if (!c || off) return;
      route();
      for (const [id, g] of gains) g.gain.setTargetAtTime(level(id), c.currentTime, 0.02);
    },
    gains,
    pause() {
      if (off) return;
      off = true;
      stop.abort();
      c?.close();
    },
    get currentTime() {
      return t0 == null ? 0 : Math.max(0, c.currentTime - t0);
    },
    removeAttribute() {},
    load() {},
  };
  return pad;
}
