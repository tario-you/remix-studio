# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile"]
# ///
"""beats.py STEP DIR [KEY ...]  -> every beat, beat change, drum fill and silence of a mix, and proof that none is missing from the page.
find DIR   the drums of each mix as a score (DIR/beats/KEY.json): one grid follows the kicks through the whole mix, each sixteenth is a kick, a
           clap, a hat or nothing, and a new section starts where the drums change their sound, their tempo or stop. Two sections with the same
           letter sound alike. Also where the whole mix, and where only its music, falls silent. A first draft of the rows: over a steady kick it
           holds, over soft or broken drums read it beside the sound
check DIR  the rows of songs/_library/orig/KEY/little-sounds.json against the layers: seconds no beat, fill or quiet row covers, loud drums where
           a row says there are none, and silences without a row. Nothing printed under a mix means every moment of it has its row
DIR/parts/KEY holds drums.flac, music.flac and voice.flac, as tracks.py split leaves them. 1 to 5 s for each mix."""

import json, os, re, sys
from concurrent.futures import ProcessPoolExecutor

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(v, "1")
import numpy as np, soundfile as sf
from scipy import ndimage

O = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/_library/orig/")
N = 1024
BANDS = ((30, 120), (120, 500), (500, 2000), (2000, 6000), (7000, 16000))
BEAT = {"Beat", "Kick and claps", "Kick and hats", "Kick only", "Half-time beat", "Broken beat", "Claps and hats", "Claps only", "Hats only", "Soft beat", "Tick", "Finger snaps", "Bounce beat, no kick"}
FILL = {"Drum fill", "Snare roll", "Drum roll", "Clap roll", "Kick roll", "Hat roll", "Drum break", "Bass roll", "Hit", "Low hit", "Boom", "Big boom", "Echoing clap"}
QUIET = {"No drums", "Silence", "Music stops"}
name = lambda t: t.rstrip("0123456789").strip()
loud = lambda E: 10 * np.log10((10 ** (E / 10)).sum(1) + 1e-9)
top, low = ndimage.maximum_filter1d, ndimage.minimum_filter1d


def bands(f):
    """how loud each of five bands is, every hundredth of a second"""
    x, r = sf.read(f, dtype="f4", always_2d=True)
    x, h, w, fq = np.pad(x.mean(1), (N // 2, N)), r // 100, np.hanning(N).astype("f4"), np.fft.rfftfreq(N, 1 / r)
    v = np.lib.stride_tricks.sliding_window_view(x, N)[::h]
    P = (np.abs(np.fft.rfft(v[i : i + 3000] * w)) ** 2 for i in range(0, len(v), 3000))
    return 10 * np.log10(np.concatenate([np.stack([p[:, (fq >= a) & (fq < b)].sum(1) for a, b in BANDS], 1) for p in P]) + 1e-5)


def layers(W, k):
    E = [bands(f"{W}/parts/{k}/{q}.flac") for q in ("drums", "music", "voice")]
    n = min(map(len, E))
    return [e[:n] for e in E]


def spans(on, least, gap=0):
    if gap:
        on = ndimage.binary_closing(np.pad(on, gap), np.ones(gap))[gap:-gap]
    return [(s[0].start, s[0].stop) for s in ndimage.find_objects(ndimage.label(on)[0]) if s[0].stop - s[0].start >= least]


def jumps(e, least, rise):
    """moments where a band gets loud at once"""
    up, out = top(np.roll(e, -2), 3) - low(np.roll(e, 3), 4), []
    for i in np.flatnonzero((up == top(up, 17)) & (top(np.roll(e, -2), 5) > np.percentile(e, 96) - least) & (up > rise)):
        if not out or i - out[-1] > 8:
            out.append(int(i))
    return np.array(out, int)


def hits(D):
    """kicks, claps and the other bright hits. A kick also clicks; a clap rings on longer than a hat"""
    up = lambda b: top(np.roll(D[:, b], -3), 5) - low(np.roll(D[:, b], 4), 5)
    click, n = np.maximum(up(1), up(2)), len(D)
    k = [i for i in jumps(D[:, 0], 12, 9) if click[max(0, i - 4) : i + 5].max() > 7]
    c = jumps(D[:, 3], 14, 8)
    tail = np.array([D[min(n - 1, i + 5) : i + 12, 3].mean() for i in c])
    s = [i for i, t in zip(c, tail) if t > np.percentile(tail, 92) - 8 and t > D[max(0, i - 7) : max(1, i - 2), 3].mean() + 4]
    return np.array(k, float), np.array(s, float), np.sort(np.r_[c, jumps(D[:, 4], 18, 7)]).astype(float)


def follow(k, n):
    """stretches of steady kicks: [[beat ...] ...] in hundredths of a second, each beat on its kick or, where one is left out, where it would be"""
    out, i = [], 0
    while i < len(k) - 3:
        d = np.diff(k[i : i + 9])
        d = d[(d > 28) & (d < 85)]
        p = float(np.median(d)) if len(d) > 1 else 0
        d = d[abs(d / p - 1) < 0.06] if p else d
        if not p or len(d) < 2:
            i += 1
            continue
        p, T, miss = float(d.mean()), [k[i]], 0
        while True:
            e = T[-1] + p
            j = int(np.argmin(abs(k - e)))
            if abs(k[j] - e) < max(3, 0.09 * p):
                T.append(k[j])
                miss = 0
                q = [v for v in np.diff(T[-9:]) if abs(v / p - 1) < 0.1]
                p = 0.5 * p + 0.5 * float(np.mean(q)) if len(T) > 4 and q else p
                continue
            T.append(e)
            miss += 1
            if miss >= 8 or e > n:
                break
            nx = k[k > e + 0.09 * p][:4]  # a new tempo or a new start
            if miss >= 2 and len(nx) > 3:
                dn, off = np.diff(nx), (nx[0] - T[-1]) / p
                if dn.std() < 2.5 and 28 < dn.mean() < 85 and (abs(dn.mean() / p - 1) > 0.025 or abs(off - round(off)) > 0.12):
                    break
        T = T[: len(T) - miss]
        if len(T) >= 4:
            out.append(T)
        i = max(i + 1, int(np.searchsorted(k, T[-1] + 1)))
    return out


def beats(k, s, h, n):
    """one grid through the whole mix: [time of each beat], its last end at the end"""
    G = follow(k, n)
    if not G:  # no steady kick at all: the step that fits the claps, or else the hats
        t = next((x for x in (s, h) if len(x) > 3), np.array([0.0, 50.0]))
        fit = lambda p: abs(np.exp(2j * np.pi * t / p).sum())
        p = max(np.arange(33, 70, 0.1), key=fit)
        return list(np.arange((np.angle(np.exp(2j * np.pi * t / p).sum()) / 2 / np.pi * p) % p, n, p)) + [n]
    step = lambda T: (T[-1] - T[0]) / (len(T) - 1)
    B = list(np.arange(G[0][0] - step(G[0]), -step(G[0]) / 2, -step(G[0])))[::-1]
    for T, last in zip(G, [None] + G):
        if last and T[0] - B[-1] > 1.5 * step(last):
            c = max(1, round((T[0] - B[-1]) / step(last)))
            B += list(np.linspace(B[-1], T[0], c + 1)[1:-1])
        B += [t for t in T if not B or t - B[-1] > 0.5 * step(T)]
    return B + list(np.arange(B[-1] + step(G[-1]), n - 5, step(G[-1]))) + [n]


def find(W, k):
    D, M, V = layers(W, k)
    n, (K, S, H) = len(D), hits(D)
    B = beats(K, S, H, n)
    E, dl = np.clip(top(D, 5, axis=0) - np.percentile(D, 97, 0), -30, 0), loud(D)
    near = lambda L, a, b: bool(np.any((L >= a) & (L < b)))
    F, C, Q = [], [], []
    for t, e in zip(B, B[1:]):
        q = (e - t) / 4
        F.append([E[int(np.clip(t + q * u + 1, 0, n - 1))] for u in range(4)])
        C.append("".join("B" if near(K, a, b) and near(S, a, b) else "K" if near(K, a, b) else "S" if near(S, a, b) else "h" if near(H, a, b) else "." for a, b in ((t + q * (u - 0.5), t + q * (u + 0.5)) for u in range(4))))
        Q.append(C[-1] == "...." or dl[int(max(0, t)) : int(max(1, e))].max() < np.percentile(dl, 90) - 22)
    F, far = np.array(F), lambda u, v: float(np.sqrt(((u - v) ** 2).mean()))

    def mean(a, b):  # the sound of a beat with and without a clap
        f = F[a:b]
        p = max((0, 1), key=lambda z: f[z::2, 0:2, 2:4].mean() if len(f[z::2]) else -99)
        return np.stack([f[p::2].mean(0), f[1 - p :: 2].mean(0) if len(f) > 1 else f.mean(0)])

    steady = np.array([c[0] in "KB" for c in C])
    cut, kind = [], []
    for a, b in (r := spans(steady, 6, 2)):
        d = np.array([far(mean(max(a, i - 12), i), mean(i, min(b, i + 12))) if i - a >= 8 and b - i >= 8 else 0 for i in range(a, b)])
        c = [a] + [a + i for i in range(len(d)) if d[i] > 3.6 and d[i] == d[max(0, i - 8) : i + 9].max()] + [b]
        cut += [(u, v, "beat") for u, v in zip(c, c[1:])]
    e = 0
    for a, b in r + [(len(C), len(C))]:  # between the steady ones: silent drums apart from busy ones
        while e < a:
            j = next((j for j in range(e, a) if Q[j] != Q[e]), a)
            cut.append((e, j, "no drums" if Q[e] else "fill" if j - e <= 8 else "beat"))
            e = j
        e = b
    out, known = [], []
    for a, b, w in sorted(cut):
        x = dict(at=[round(B[a] / 100, 2), round(B[b] / 100, 2)], kind=w, bpm=round(6000 / float(np.median(np.diff(B[a : b + 1]))), 1), pattern=" ".join(C[a:b]))
        if w == "beat":
            v = mean(a, b)
            d, i = min(((far(v, u), i) for i, u in enumerate(known)), default=(99, 0))
            if d > (3.3 if b - a >= 16 else 4.2):
                known.append(v)
                i = len(known) - 1
            x["sound"] = chr(65 + i)
        out.append(x)
    m, a = loud(M), loud(np.stack([loud(M), loud(V)], 1))
    still = [[i / 100, j / 100] for i, j in spans(a < np.percentile(a, 90) - 38, 10)]
    stops = [[i / 100, j / 100] for i, j in spans(m < np.percentile(a, 90) - 38, 12) if not any(p <= i / 100 + 0.04 and q >= j / 100 - 0.04 for p, q in still)]
    os.makedirs(W + "/beats", exist_ok=True)
    json.dump(dict(sections=out, silence=still, music_stops=stops), open(f"{W}/beats/{k}.json", "w"), indent=1)
    L = [f"{k} {n / 100:.1f} s"] + [f"{x['at'][0]:8.2f} {x['at'][1]:7.2f}  {x['kind']:8} {x.get('sound', ' ')} {x['bpm']:6}  {x['pattern'][:79]}" for x in out]
    return "\n".join(L + [f"   silent {still}", f"   music stops {stops}"])


def check(W, k):
    rows = json.load(open(f"{O}{k}/little-sounds.json"))
    D, M, V = map(loud, layers(W, k))
    A, n, out = loud(np.stack([M, V], 1)), len(D), []
    on, hard, still = np.zeros(n, int), np.percentile(D, 95), np.percentile(A, 90) - 45
    for r in rows:
        t = name(r["t"])
        for a, b in r["at"]:
            on[int(a * 100) : int(b * 100)] |= 1 if t in BEAT else 2 if t in FILL else 4 if t in QUIET else 0
    for a, b in spans(on == 0, 35):
        out.append((a, b, f"no row for the drums, which reach {D[a:b].max() - hard:+.0f} dB"))
    for r in rows:
        for a, b in (r["at"] if name(r["t"]) == "No drums" else []):
            x = D[int(a * 100) + 25 : int(b * 100)]  # the last hit before it may ring on
            c = sum(x[i : i + 8].max() > hard - 9 for i in range(0, len(x), 8))
            if c > max(1, b - a):
                out.append((a * 100, b * 100, f'"{r["t"]}" has {c} loud hits'))
    for e, least, w in ((A, 12, "silent"), (M, 12, "the music stops")):
        out += [(a, b, w + ", no row says so") for a, b in spans(e < still, least) if 20 < a and b < n - 20 and not (on[a:b] & 4).any()]
    return "\n".join([f"{k} {n / 100:.1f} s, {sum(name(r['t']) in BEAT | FILL | QUIET for r in rows)} drum and quiet rows"] + [f"   {a / 100:.2f}-{b / 100:.2f} {t}" for a, b, t in sorted(out)])


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("find", "check"):
        sys.exit(__doc__)
    step, W = globals()[sys.argv[1]], os.path.abspath(sys.argv[2])
    keys = sys.argv[3:] or sorted(k for k in os.listdir(W + "/parts") if re.fullmatch(r"[\w-]+", k))
    with ProcessPoolExecutor(max(1, os.cpu_count() // 2)) as p:
        for t in p.map(step, [W] * len(keys), keys):
            print(t, flush=True)
