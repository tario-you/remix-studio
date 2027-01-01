# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile", "pypinyin", "zhconv"]
# ///
"""sounds.py STEP DIR [KEY ...]  -> every small sound a DJ laid on the songs of a mix: risers, crashes, whooshes, drum fills, stabs, the
beat, the bass line and the tunes that are the DJ's own.
pack DIR   the mixes that have orig/KEY/songs.json and the bands of the songs in them, gathered in DIR, to take to a big computer
split DIR  every mix into its layers (DIR/parts). Needs an NVIDIA card, demucs, and Music-Source-Separation-Training in DIR/msst with the
           weights of KimberleyJensen's voice model and of the 53-part model (voice.*, mega.*) in DIR/ck. 0.3 s for each second of a mix
band DIR   where the band of an original plays in the mix (DIR/band.json): its music followed through the mix's, as bits.py does with
           voices. Where it does it fits 0.55 to 0.96, elsewhere 0.35 to 0.45
find DIR   the sounds (DIR/out/KEY): little-sounds.json, [{id, t: its name, at: [[from, to] ...] in seconds of the DJ's file, file, sure}], and
           each sound cut out, little/ID.flac. DIR/heard.json, if it is there, names odd sounds heard once, like a coin: {KEY: [{t, at:
           [from, to], layer, sure}]}; find looks for every other place where that very recording plays, or takes those of "also", for one that
           comes back changed. "lo" is the lowest pitch to keep in the cut
put DIR    what was found into songs/, the json last. Only what was cut from the file that plays, the one songs/_library/src/KEY.json names
A mix repeats itself every bar. What comes back at the same place of the bars around is the beat; what does not is a little sound. Its shape
names it: hiss that grows into a hit is a riser, hiss that starts on a hit, bright, and dies away is a crash."""

import json, os, subprocess, sys, tempfile, threading, queue
from concurrent.futures import ProcessPoolExecutor

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
    os.environ.setdefault(v, "1")
import numpy as np, soundfile as sf
from scipy import ndimage, signal
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import squareform
import little

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
O = S + "_library/orig/"
SR, HOP, N = 44100, 441, 2048  # a row every hundredth of a second
F = np.fft.rfftfreq(N, 1 / SR)
LONG = ("tune", "beat", "bass", "riff")  # parts that play on
NEAR, FAR = (-4, -3, -2, -1, 1, 2, 3, 4), [n for n in range(-8, 9) if n]  # the bars around
db = lambda P: 10 * np.log10(P + 1e-12)
read = lambda f, d=None: json.load(open(f)) if os.path.exists(f) else d


def write(f, x):
    json.dump(x, open(f + ".part", "w"), ensure_ascii=False, indent=1)
    os.replace(f + ".part", f)


# ---- pack, split, band, put: getting the layers


def pack(W, keys):
    """the originals' music goes along whole for find, and small for band"""
    for d in ("mixes", "bands", "low"):
        os.makedirs(f"{W}/{d}", exist_ok=True)
    ff = lambda f, *a: os.path.exists(f) or subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-threads", "1", *a, "-sample_fmt", "s16", f], check=True)
    jobs, files = [], read(f"{W}/files.json", {})
    for k in keys or sorted(k for k in os.listdir(O) if os.path.exists(f"{O}{k}/songs.json")):
        now = read(f"{S}_library/src/{k}.json")["file"]  # the one that plays: there can be another download of the same name beside it
        if files.get(k) != now:
            for f in (f"{W}/mixes/{k}.flac", f"{W}/parts/{k}/done"):
                if os.path.exists(f):
                    os.remove(f)  # of another recording, or nobody knows of which
            if os.path.exists(W + "/band.json"):
                write(W + "/band.json", [r for r in read(W + "/band.json") if r["k"] != k])
        ff(f"{W}/mixes/{k}.flac", "-i", f"{S}_library/src/{now}", "-map", "0:a:0", "-ar", "44100", "-ac", "2")
        files[k] = now
        write(f"{W}/files.json", files)
        for i, x in enumerate(read(f"{O}{k}/songs.json")):
            d = f"{O}{k}/{x['unit']}" if x.get("unit") else O + k
            c = read(d + "/card.json", {})
            d = O + c["same"] if isinstance(c.get("same"), str) else d
            inst = [q["file"] for q in read(d + "/card.json", {}).get("stems", []) if q["kind"].startswith("instrumental") and q.get("real")]
            if os.path.exists(d + "/split/music.flac"):
                a = [y for n in ("music", "drums", "bass") for y in ("-i", f"{d}/split/{n}.flac")] + ["-filter_complex", "amix=inputs=3:normalize=0,volume=0.5"]
            elif inst:
                a = ["-i", f"{d}/{inst[0]}", "-map", "0:a:0", "-af", "volume=0.5"]
            if x.get("unit") is None or not (inst or os.path.exists(d + "/split/music.flac")):
                continue
            ff(f"{W}/bands/{k}-{i}.flac", *a, "-ac", "1", "-ar", "44100")
            ff(f"{W}/low/{k}-{i}.flac", "-i", f"{d}/split/music.flac" if os.path.exists(d + "/split/music.flac") else f"{d}/{inst[0]}", "-map", "0:a:0", "-ac", "1", "-ar", "16000")
            jobs.append(dict(k=k, i=i, t=x["title"], known=[(b["speed"], b["pitch"]) for b in x.get("bits", [])]))
    write(f"{W}/jobs.json", jobs)


# the fine layers that tell which instrument plays
FINE = {"pluck": ["banjo", "harp", "mandolin", "dobro", "ukulele", "sitar", "harpsichord"], "piano": ["piano"], "guitar": ["guitar"], "brass": ["brass"], "wind": ["wind", "flute"], "bells": ["bells", "glockenspiel", "marimba"]}


def nets(W):
    """what runs the splitting models: the function that splits, and the one that loads a model of W/ck"""
    from unittest.mock import MagicMock

    for n in ("torchaudio", "torchaudio.transforms", "torchaudio.functional", "openunmix", "openunmix.filtering"):
        sys.modules.setdefault(n, MagicMock())  # demucs only names them
    os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
    sys.path.insert(0, W + "/msst")
    os.chdir(W + "/msst")
    import torch
    from utils.model_utils import demix
    from utils.settings import get_model_from_config

    def net(name, kind, overlap):
        m, c = get_model_from_config(kind, f"{W}/ck/{name}.yaml")
        w = torch.load(f"{W}/ck/{name}.ckpt", map_location="cpu", weights_only=True)
        m.load_state_dict(w.get("state_dict", w.get("state", w)))
        with c.ignore_type():
            c.inference.num_overlap = overlap
        return m.cuda().eval(), c

    return demix, net


def split(W, keys):
    demix, net = nets(W)
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    (V, Vc), (G, Gc), D = net("voice", "mel_band_roformer", 2), net("mega", "bs_roformer", 1.25), get_model("htdemucs_ft").cuda().eval()
    q = queue.Queue(60)

    def save():
        while True:
            f, x = q.get()
            sf.write(f, np.clip(x.T, -1, 0.99997), SR, subtype="PCM_16")
            q.task_done()

    for _ in range(6):
        threading.Thread(target=save, daemon=True).start()
    for f in sorted(os.listdir(W + "/mixes"), key=lambda f: os.path.getsize(f"{W}/mixes/{f}")):
        k, o = f[:-5], f"{W}/parts/{f[:-5]}/"
        if os.path.exists(o + "done") or (keys and k not in keys):
            continue
        os.makedirs(o, exist_ok=True)
        x = sf.read(f"{W}/mixes/{f}", dtype="f4", always_2d=True)[0].T
        out = lambda n, y: q.put((f"{o}{n}.flac", y)) if n in ("voice", "music") or (y**2).mean() > (x**2).mean() * 1e-4 else None
        with torch.inference_mode():
            with torch.autocast("cuda", dtype=torch.float16):
                v = demix(Vc, V, x, "cuda", "mel_band_roformer")["vocals"]
            m = x - v
            r = torch.tensor(m).cuda()
            s = r.std() + 1e-8
            d = (apply_model(D, (r / s)[None], device="cuda", shifts=0, overlap=0.15)[0] * s).cpu().numpy()
            torch.cuda.empty_cache()
            with torch.autocast("cuda", dtype=torch.float16):
                g = demix(Gc, G, m, "cuda", "bs_roformer")
            torch.cuda.empty_cache()
        for n, y in [("voice", v), ("music", m), *((n, y) for n, y in zip(D.sources, d) if n != "vocals"), *((n, sum(g[j] for j in w)) for n, w in FINE.items())]:
            out(n, y)
        q.join()
        open(o + "done", "w").close()
        print("split", k, flush=True)


def follow(a):
    """one original's band through one mix: the long steady stretches of the best speed and pitch"""
    W, j = a
    import bits as B

    snd = lambda f, up, down: signal.resample_poly(sf.read(f, dtype="f4", always_2d=True)[0].mean(1), up, down).astype("f4")
    m, ml = B.look(snd(f"{W}/parts/{j['k']}/music.flac", 160, 441))
    o, ol = B.look(snd(f"{W}/low/{j['k']}-{j['i']}.flac", 1, 1))
    known = {(s, round(p * 2)) for s, p in j["known"]}
    if known:
        speeds, halves = sorted({round(s + d, 3) for s, _ in known for d in np.arange(-0.03, 0.031, 0.01)} | {1.0}), sorted({h + d for _, h in known for d in (-1, 0, 1)} | {0})
    else:
        speeds, halves = np.arange(0.78, 1.42, 0.01).round(2), range(-8, 9)
    pick, best = [], (0, 1, 0, [])
    for _, s, h in B.tempo(m, ml, o, ol, speeds, halves, 14):
        if len(pick) < 4 and all(abs(s - p[0]) > 0.015 or h != p[1] for p in pick):
            pick.append((s, h))
    for s, h in ((s + d, h) for s, h in pick for d in (-0.005, 0, 0.005)):
        path, fit, _ = B.follow(m, ml, o, ol, s, h, jump=14.0)
        cut = np.flatnonzero(np.diff(path, prepend=-9) != 1).tolist() + [len(path)]
        r = [[x / 50, y / 50, float(path[x]) * s / 50, float(fit[x:y].mean())] for x, y in zip(cut, cut[1:]) if path[x] >= 0 and y - x >= 250]
        best = max(best, (sum((y - x) * f for x, y, _, f in r), s, h, r), key=lambda q: q[0])
    return dict(k=j["k"], i=j["i"], t=j["t"], speed=float(best[1]), half=int(best[2]), runs=best[3])


def band(W, keys):
    done = read(W + "/band.json", [])
    todo = [(W, j) for j in read(W + "/jobs.json") if not any((r["k"], r["i"]) == (j["k"], j["i"]) for r in done) and (not keys or j["k"] in keys) and os.path.exists(f"{W}/parts/{j['k']}/done")]
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as p:
        for r in p.map(follow, todo):
            done.append(r)
            write(W + "/band.json", done)
            print(r["k"], r["t"], [[round(x, 2) for x in q] for q in r["runs"]], flush=True)


def put(W, keys):
    for k in keys or sorted(os.listdir(W + "/out")):
        d, r = f"{S}{k}/little/", read(f"{W}/out/{k}/little-sounds.json")
        if not r:
            continue
        if read(f"{W}/files.json", {}).get(k) != read(f"{S}_library/src/{k}.json")["file"]:
            print(k, "left alone: not cut from the file that plays. Run pack again")
            continue
        os.makedirs(d, exist_ok=True)
        for x in r:
            subprocess.run(["cp", f"{W}/out/{k}/{x['file']}", f"{S}{k}/{x['file']}.part"], check=True)
            os.replace(f"{S}{k}/{x['file']}.part", f"{S}{k}/{x['file']}")
        write(f"{O}{k}/little-sounds.json", r)
        for f in set(os.listdir(d)) - {os.path.basename(x["file"]) for x in r}:
            if f[0] == "s":  # those of the last run; the voices are little.py's
                os.remove(d + f)
        print(k, len(r), "sounds at", sum(len(x["at"]) for x in r), "places")


# ---- find: tempo, and what does not come back


def spec(x):
    x = np.pad(x, N // 2)
    n = (len(x) - N) // HOP + 1
    w = np.hanning(N).astype("f4") * 4 / N
    v = np.lib.stride_tricks.sliding_window_view(x, N)
    return np.concatenate([np.abs(np.fft.rfft(v[i * HOP : min(n, i + 4000) * HOP : HOP] * w)).astype("f4") for i in range(0, n, 4000)]) ** 2


def mels(n=64, lo=40, hi=16000):
    e = 700 * (10 ** (np.linspace(*(2595 * np.log10(1 + f / 700) for f in (lo, hi)), n + 2) / 2595) - 1)
    W = np.array([np.clip(np.minimum((F - a) / (c - a), (b - F) / (b - c)), 0, None) for a, c, b in zip(e, e[1:], e[2:])], "f4").T
    W[[np.argmin(abs(F - c)) for c in e[1:-1]], range(n)] = np.maximum(W[[np.argmin(abs(F - c)) for c in e[1:-1]], range(n)], 0.01)
    return W


MEL = mels()
BEATS = np.arange(33, 75, 0.02)  # hundredths of a second: 80 to 180 beats a minute


def fits(hi):
    """how well each length of a beat fits: what comes back 1 to 16 beats later"""
    n = len(hi)
    ac = np.fft.irfft(abs(np.fft.rfft(hi, 2 * n)) ** 2)[: int(n * 0.75)] / (n - np.arange(int(n * 0.75)))
    top = ndimage.maximum_filter1d(ac, 3)
    return np.array([np.mean([top[int(round(p * m))] for m in (1, 2, 4, 8, 16) if p * m < len(ac) - 2]) for p in BEATS]) / (ac[0] + 1e-9), ac


def exact(b, ac):
    """the long repeats tell the length of a beat to a thousandth"""
    m = 16 if b * 16 < len(ac) - 12 else 8
    q = np.arange(int(b * m) - 6, int(b * m) + 7)
    q = q[(q > 0) & (q < len(ac))]
    return float(q[np.argmax(ac[q])] / m) if len(q) else float(b)


def tempo(P):
    """the beat of the whole mix, and [from, to, beat] for each stretch with its own tempo: a medley changes between its songs"""
    hi = np.maximum(np.diff(np.log(np.sqrt(P @ MEL)[:, 5:] + 1e-4), axis=0), 0).mean(1)
    hi -= ndimage.uniform_filter1d(hi, 100)
    T, (s, ac) = len(P), fits(hi)
    b0 = exact(BEATS[np.argmax(s)], ac)
    runs, near = [], abs(BEATS / b0 - 1) < 0.005
    for a in range(0, max(1, T - 900), 100):
        s, _ = fits(hi[a : a + 1000])
        b = b0 if s[near].max() > 0.85 * s.max() else BEATS[np.argmax(s)]
        t = (a + min(T, a + 1000)) // 2
        if runs and abs(b / np.median(runs[-1][2]) - 1) < 0.007:
            runs[-1][1:] = t, runs[-1][2] + [b]
        else:
            runs.append([t, t, [b]])
    out, last = [], 0
    for a, z, b in [r for r in runs if len(r[2]) >= 4] or [[0, T, [b0]]]:
        b = float(np.median(b))
        if not out or abs(out[-1][2] / b - 1) >= 0.005:
            c = (last + a) // 2 if out else 0
            if out:
                out[-1][1] = c
            out.append([c, T, b])
        last = z
    return b0, [(a, z, exact(b, fits(hi[a:z])[1]) if len(out) > 1 and z - a > 600 else b0 if len(out) == 1 else b) for a, z, b in out]


def usual(Q, secs, bars, part, wide=False):
    """for every moment the value found at the same place of the bars around it, never across a change of tempo"""
    out = np.empty_like(Q)
    for a, z, b in secs:
        Z = ndimage.maximum_filter1d(Q[a:z], 3, axis=0) if wide else Q[a:z]
        U = np.full((len(bars), *Z.shape), np.nan, "f4")
        for u, n in zip(U, bars):
            d = int(round(n * 4 * b))
            i, j = max(0, -d), min(len(Z), len(Z) - d)
            if j > i:
                u[i:j] = Z[i + d : j + d]
        U.sort(axis=0)
        k = np.maximum(0, np.round(part * (np.isfinite(U).sum(0) - 1))).astype(int)
        out[a:z] = np.nan_to_num(np.take_along_axis(U, k[None], 0)[0], nan=0.0 if Q.ndim > 1 else -120.0)
    return out


def fresh(P, secs, cut=1.6):
    """the power that does not come back"""
    return np.concatenate([np.maximum(Q - cut * usual(Q, secs, NEAR, 0.45, True), 0) for Q in (P[:, c : c + 64] for c in range(0, P.shape[1], 64))], 1)


def spans(on, gap=0, least=1):
    if gap:
        on = ndimage.binary_closing(np.pad(on, gap), np.ones(gap))[gap:-gap]
    return [(s[0].start, s[0].stop) for s in ndimage.find_objects(ndimage.label(on)[0]) if s[0].stop - s[0].start >= least]


def twin(W, k, x):
    """is one of the originals this very recording, or its whole band? Then nothing can be taken away: the sounds on it are its own, and so are
    the beat and the tunes"""
    a = signal.resample_poly(x, 1, 8)
    for r in read(W + "/band.json", []):
        if r["k"] == k and any(q[3] >= 0.8 for q in r["runs"]):
            b, n = signal.resample_poly(sf.read(f"{W}/bands/{k}-{r['i']}.flac", dtype="f4")[0], 1, 8), 5512
            c = []
            for t in range(n, min(len(a), len(b)) - 9 * n, 10 * n):  # 8 s, at most 1 s away
                h, o = a[t : t + 8 * n], b[t - n : t + 9 * n]
                v = signal.fftconvolve(o, h[::-1], "valid")
                c.append(abs(v / np.sqrt(np.maximum(signal.fftconvolve(o**2, np.ones(len(h)), "valid"), 1e-3) * (h**2).sum() + 1e-9)).max())
            if len(c) and np.mean(np.array(c) > 0.4) > 0.7:
                return r["t"]


def djs(W, k, P):
    """how much of each pitch at each moment is the DJ's, 0 to 1: what the original's band does not account for where it plays"""
    G, rise = np.ones_like(P), lambda Q: np.maximum(np.diff(np.log(Q[:, 5:400].reshape(len(Q), -1, 5).mean(2) + 1e-7), axis=0), 0)
    for r in read(W + "/band.json", []):
        for a, b, o, fit in r["runs"] if r["k"] == k else []:
            if fit < 0.5:
                continue
            o0, a, b = max(0, o - 1), int(a * 100), int(b * 100)
            x, _ = sf.read(f"{W}/bands/{k}-{r['i']}.flac", start=int(o0 * SR), stop=int((o + (b - a) / 100 * r["speed"] + 1) * SR), dtype="f4")
            with tempfile.TemporaryDirectory() as t:
                sf.write(t + "/a.wav", x, SR)
                subprocess.run(["rubberband", "-q", "-T", str(r["speed"]), "-p", str(r["half"] / 2), t + "/a.wav", t + "/b.wav"], check=True, stderr=subprocess.DEVNULL)
                Q = spec(sf.read(t + "/b.wav", dtype="f4")[0])
            M, Z, lo, at, seen = P[a:b], np.zeros((b - a, P.shape[1]), "f4")[: len(P) - a], int((o - o0) / r["speed"] * 100), None, []
            fm, fq = rise(M), rise(Q)
            for c in range(0, len(M), 250):  # 2.5 s at a time, so that a small error in the speed does not add up
                h = fm[c : c + 250]
                best = (-1, lo if at is None else at)
                for s in range(lo - 60, lo + 61) if at is None else range(at - 12, at + 13):
                    q = fq[max(0, c + s) : c + s + len(h)]
                    if len(h) > 60 and c + s >= 0 and len(q) == len(h):
                        best = max(best, (float((q * h).sum() / np.sqrt((q**2).sum() * (h**2).sum() + 1e-9)), s))
                at = best[1]
                seen += [best[0]] if best[0] >= 0 else []
                q = Q[max(0, c + at) : c + at + len(M[c : c + 250])]
                Z[c : c + len(q)] = q
            if np.median(seen or [0]) < 0.28:
                continue  # the notes agree but the hits do not: another recording
            bn = np.minimum(np.arange(P.shape[1]) // 12, 60)
            g = np.array([np.median(M[:, bn == i].sum(1) / (Z[:, bn == i].sum(1) + 1e-9)) for i in range(61)])[bn]
            G[a:b] = np.minimum(G[a:b], np.maximum(M - 1.5 * ndimage.maximum_filter(Z * g, 3), 0) / (M + 1e-12))
    return G


def mids(g):
    """where the hiss sits, in kHz, from its level in three bands"""
    p = 10 ** (g / 10)
    return float((p * np.array([[2.0], [4.3], [8.5]])).sum() / p.sum())


class Mix:
    def __init__(m, W, k):
        m.k, m.D, m.heard = k, f"{W}/parts/{k}/", read(W + "/heard.json", {}).get(k, [])
        m.x = m.sound("music").mean(1)
        full = spec(m.x)
        m.T, (m.b, m.secs) = len(full), tempo(full)
        m.bar, m.twin = 4 * m.b, twin(W, k, m.x)
        m.own = np.ones_like(full) if m.twin else djs(W, k, full)
        m.P = full * m.own
        m.E, m.all, m.layers = fresh(m.P, m.secs), full, {}
        ref = db(ndimage.uniform_filter1d(full[:, F > 150].sum(1), 800))  # how loud the music is around
        m.ref = np.maximum(ref, np.percentile(ref, 95) - 25)  # where only a voice is left, its crumbs are no sounds
        f = db(m.P[:, F > 1500].sum(1))
        m.jump = np.maximum(f - ndimage.shift(ndimage.maximum_filter1d(f, 5), 4, cval=-99), 0)  # how suddenly it gets louder up high

    def has(m, n):
        return os.path.exists(f"{m.D}{n}.flac")

    def sound(m, n, a=0, b=None):
        return sf.read(f"{m.D}{n}.flac", start=int(a * HOP), stop=b and int(b * HOP), dtype="f4", always_2d=True)[0]

    def part(m, n, cut=0):
        """a layer, and with cut only what does not come back in it"""
        if (n, cut) not in m.layers:
            m.layers[n, cut] = fresh(m.part(n), m.secs, cut) if cut else spec(m.sound(n).mean(1))[: m.T] * m.own if m.has(n) else np.zeros_like(m.P)
        return m.layers[n, cut]

    def mine(m, ev, lo=200):
        """of these the ones that are the DJ's: where an original's band was taken away, its crumbs are not"""
        return [e for e in ev if m.P[e["a"] : e["b"], F > lo].sum() > 0.35 * m.all[e["a"] : e["b"], F > lo].sum()]

    def hiss(m):
        """risers, crashes and whooshes. A note fills a few pitches and a hit a moment, hiss fills all of them all the time: its level is
        what the quiet part of every beat holds"""
        w = int(m.b) | 1
        q, sm = w // 2, lambda x: ndimage.gaussian_filter1d(ndimage.median_filter(x, w), 6)

        def level(lo, hi):
            i = np.flatnonzero((F >= lo) & (F < hi))
            Q = np.array([np.median(m.P[:, j], 1) for j in np.array_split(i, max(4, len(i) // 24))]).T
            return db(np.median(ndimage.percentile_filter(Q, 35, (w, 1)), 1))

        fl = np.array([level(1000, 3000), level(3000, 6000), level(6000, 12000)])
        lev0 = np.maximum(fl[1], fl[2] + 1)
        lev, L, L2 = ndimage.median_filter(lev0, w), sm(lev0), sm(fl[2])
        more = lev - usual(lev, m.secs, FAR, 0.4)
        on = (more > 4.5) & (lev > np.percentile(lev, 25) + 7) & (lev > np.percentile(lev, 99.5) - 15)
        br = np.pad(ndimage.median_filter(fl[2], q), w, mode="edge")
        step = br[w + q :][: m.T] - br[w - q :][: m.T]
        found, crashes = [], []
        for a, b in spans(on, int(m.b * 1.3), int(m.b * 0.8)):
            a0 = max(0, a - w)
            up = signal.find_peaks(np.pad(step[a0:b], 1, constant_values=-9), height=4, distance=int(2 * m.b))[0] - 1 + a0
            starts = []
            for t in up:
                t = max(0, t - 14) + int(np.argmax(m.jump[max(0, t - 14) : t + 14]))
                n = min([b] + [int(x) for x in up if x > t + m.b])
                y = L2[min(t + q // 2, n - 1) : n]
                k = int(np.argmax(y)) if len(y) else 0
                gone = [int(np.argmax(np.append(y[k:] < y[k] - d, True))) for d in (2.5, 7)] if len(y) else [0, 0]
                if len(y) > 0.5 * m.b and k < max(0.35 * len(y), 0.7 * m.b) and gone[0] < 0.7 * gone[1] and t < b - m.b * 0.6 and y[int(0.6 * len(y))] < y[k] - min(2, len(y) / m.b) and mids(fl[:, t : t + w]) > 4.1:
                    starts.append(t)  # a bright hit that dies away bit by bit
            crashes += starts
            prev = a
            for c, n in zip(starts, starts[1:] + [b]):
                if c - prev > 1.2 * m.b:
                    found.append((prev, c, "hiss"))
                y = L[c:n]
                p = int(np.argmax(y[: int(1.5 * m.b)]))
                low = p + int(np.argmin(y[p : p + max(1, int(0.8 * (len(y) - p)))]))
                prev = c + low + 1 if y[low:].max() - y[low] > 2.5 else n  # the next riser starts where the crash is lowest
                found.append((c, prev, "crash"))
            if b - prev > 1.2 * m.b or not starts:
                found.append((prev, b, "hiss"))
        out = []
        for a, b, kind in sorted(found):
            y = L[a:b]
            if len(y) < 0.7 * m.b:
                continue
            if kind == "hiss":
                p = int(np.argmax(y))
                grows = y[p] - y[: max(1, q)].mean() > 2 and p > 0.35 * len(y)
                kind = "riser" if len(y) > 1.5 * m.b and (grows or (len(y) > 3 * m.b and any(abs(x - b) < w for x in crashes))) else "whoosh"
                if kind == "riser":
                    b = a + p + int(np.argmax(np.append(y[p:] < y[p] - 5, True)))
            over = float(more[a:b].mean())
            if out and ((kind == out[-1]["kind"] == "riser" and a - out[-1]["b"] < m.b * 1.5) or (kind == "whoosh" and out[-1]["kind"] == "crash" and a - out[-1]["b"] < m.b * 0.5)):
                out[-1]["b"] = int(b)
            elif over > 4.5:
                out.append(dict(kind=kind, a=int(a), b=int(b), over=over))
        hi = np.flatnonzero((F > 3000) & (F < 12000))
        q = ndimage.percentile_filter(np.array([np.median(m.P[:, j], 1) for j in np.array_split(hi, 16)]).T, 35, (w, 1)).sum(1) * len(hi) / 16
        tot = ndimage.uniform_filter1d(m.P[:, hi].sum(1), w)
        loud = db(q) - m.ref
        heard = lambda s: loud[s].mean() > (-28 if q[s].sum() < 0.1 * tot[s].sum() else -36)  # fainter than that nobody hears it
        out = [e for e in out if heard(slice(e["a"], e["b"]))]
        falls = m.slides()  # the riser stops where the fall begins
        for f in falls:
            for e in out:
                if e["a"] < f["a"] < e["b"] and f["a"] - e["a"] > m.b:
                    e["b"] = f["a"]
        return [e for e in out if not any(f["a"] - 9 <= e["a"] and e["b"] <= f["b"] + 9 for f in falls)] + falls

    def slides(m):
        """a band of hiss that glides down or up"""
        w, e = int(m.b) | 1, 800 * 2 ** (np.arange(26) / 6)
        B = np.array([ndimage.percentile_filter(np.median(m.P[:, (F >= a) & (F < b)], 1), 35, w) for a, b in zip(e, e[1:])]).T
        X = ndimage.uniform_filter1d(np.maximum(B - 1.5 * usual(B, m.secs, NEAR, 0.4), 0), 9, axis=0)
        X *= X > 0.35 * X.max(1, keepdims=True)
        tot, i = X.sum(1) + 1e-12, np.arange(X.shape[1])
        c = (X * i).sum(1) / tot
        wide, lv, out = np.sqrt((X * (i - c[:, None]) ** 2).sum(1) / tot), db(tot) - m.ref, []
        for a, b in spans((wide < 3.2) & (lv > np.percentile(lv, 99.5) - 16) & (lv > -40), 25, 60):
            t = np.arange(a, b)
            move = np.polyfit(t, c[a:b], 1)[0] * (b - a) / 6  # octaves
            if abs(move) > 0.8 and abs(np.corrcoef(t, c[a:b])[0, 1]) > 0.85:
                out.append(dict(kind="fall" if move < 0 else "rise", a=a, b=b, over=9.0))
        return out

    def hits(m):
        """drum hits that are not the steady beat: fills, rolls, and single hits where no beat plays"""
        E = m.part("drums", 2.5)
        e = np.maximum(db(E[:, F > 120].sum(1)), db(E[:, F > 1500].sum(1)) + 3) - m.ref
        beat = db(ndimage.uniform_filter1d(m.part("drums").sum(1), int(m.b))) - m.ref > -12
        low = lambda P: db(P[:, (F > 25) & (F < 130)].sum(1))
        deep, out = np.percentile(low(m.P), 90), []
        p = signal.find_peaks(e, height=-4, distance=5, prominence=8)[0]
        for q in np.split(p, np.flatnonzero(np.diff(p) > 1.05 * m.b) + 1) if len(p) else []:
            t, loud, every = int(q[0]), float(np.sort(e[q])[-3:].mean()), float(np.median(np.diff(q))) / m.b if len(q) > 1 else 9
            if q[-1] - q[0] > 10 * m.b and every > 0.3:
                continue  # that long, it is the beat itself
            if len(q) >= 3 and loud > 1:
                out.append(dict(kind="roll" if every < 0.3 and len(q) > 5 else "fill", a=max(0, t - 2), b=int(q[-1] + 0.6 * m.b), loud=loud, n=len(q)))
            elif e[q].max() > 4 and beat[max(0, t - int(m.bar)) : t + int(m.bar)].mean() < 0.5:
                d = low(m.E[t : t + 130])
                out.append(dict(kind="boom" if len(d) > 110 and d[:20].max() > max(deep, 0) - 0 and d[:20].max() - np.median(d[60:110]) < 14 else "hit", a=max(0, t - 2), b=int(q[-1] + 0.8 * m.b), loud=float(e[q].max()), n=len(q)))
        return out

    def notes(m):
        """single notes and chords that do not come back"""
        R = np.sqrt(m.part("other", 1.6))
        held, hit = ndimage.median_filter(R, (19, 1)), ndimage.median_filter(R, (1, 41))
        y = db(ndimage.uniform_filter1d((R**2 * ((held > 1.8 * hit) | (hit > 1.8 * held)))[:, F > 200].sum(1), 9)) - m.ref
        out = []
        for a, b in spans(y > -15, int(m.b * 0.6), 12):
            h = (b - a) // 2
            if y[a:b].max() > -13:
                out.append(dict(kind="swell" if h > 60 and y[a + h : b].mean() - y[a : a + h].mean() > 1.5 else "stab" if h < 60 else "chord", a=a, b=b, loud=float(y[a:b].max())))
        return out

    def bright(m):
        """short chords far brighter than the ones around them"""
        R = np.sqrt(m.part("other")[:, (F > 2500) & (F < 9000)])
        held = ndimage.median_filter(R, (9, 1))
        y = db(ndimage.uniform_filter1d(((held * (held > 1.6 * ndimage.median_filter(R, (1, 31)))) ** 2).sum(1), 5)) - m.ref
        return [dict(kind="bright", a=a, b=b, loud=float(y[a:b].max())) for a, b in spans(y > max(np.median(y) + 10, -30), 6, 9) if b - a < 3 * m.b]

    def shakes(m, loud):
        """one note repeated 10 to 22 times a second"""
        x = signal.sosfilt(signal.butter(4, [700, 6000], "band", fs=SR, output="sos"), m.sound("other").mean(1))
        e = np.sqrt(np.maximum(ndimage.uniform_filter1d(x**2, 600)[::HOP], 0))[: m.T]
        e = e / (ndimage.uniform_filter1d(e, 70) + 1e-4)
        Z = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(e - 1, 32), 64) * np.hanning(64), 256))[: m.T] / 32
        f = np.fft.rfftfreq(256, 0.01)
        r, slow = Z[:, (f > 10) & (f < 22)].max(1), Z[:, (f > 2) & (f < 9)].max(1)
        return [dict(kind="shake", a=a, b=b, loud=float(loud[a:b].mean())) for a, b in spans((r > 1.15 * slow) & (r > 0.13) & (loud[: len(r)] > -18), 20, 30)]

    def tunes(m, loud):
        """stretches of the music that keep one colour and one instrument, bar by bar"""
        Q, n = m.part("other"), int(m.T / m.bar)
        g = [(int(i * m.bar), int((i + 1) * m.bar)) for i in range(n)]
        if n < 2:
            return []
        X = np.array([np.maximum(db((Q[a:b] @ MEL**2).mean(0))[6:] - m.ref[a:b].mean(), -45) for a, b in g])
        lab = groups(np.sqrt(((X[:, None] - X[None]) ** 2).mean(2)), 6.5)
        key = []
        for (a, b), x, l in zip(g, X, lab):
            r = {n: m.part(n)[a:b, F > 150].sum() / (Q[a:b, F > 150].sum() + 1e-9) for n in FINE if m.has(n)}
            top = max(r, key=r.get, default="")
            key.append(None if x.max() < -21 else (int(l), top if r.get(top, 0) > 0.25 else ""))
        for i in range(1, n - 1):  # one odd bar between two alike
            if key[i - 1] == key[i + 1]:
                key[i] = key[i - 1]
        own, out = [None] * n, []
        for c in {k for k in key if k}:
            for i, j in spans(np.array([k == c for k in key])):
                if j - i >= 2:
                    own[i:j] = [c] * (j - i)
        mid = {c: X[[o == c for o in own]].mean(0) for c in sorted(set(filter(None, own)))}
        for i in range(n):  # a bar like no other goes with the tune most like it, so that no music is left without a name
            if mid and key[i] and not own[i]:
                own[i] = min(mid, key=lambda c: ((X[i] - mid[c]) ** 2).mean())
        for c in mid:
            out.append([dict(kind="tune", how=c[1], a=g[i][0], b=g[j - 1][1], loud=float(loud[g[i][0] : g[j - 1][1]].mean())) for i, j in spans(np.array([o == c for o in own]))])
        return out


# ---- find: the same sound again is one entry; its name; the cut


def groups(D, far):
    return fcluster(linkage(squareform(D, checks=False), "average"), far, "distance") if len(D) > 1 else np.ones(len(D), int)


def few(lab):
    """a sound heard once gets no row of its own: it goes with the one of its kind heard most"""
    n = np.bincount(lab)
    return np.where(n[lab] < 2, n.argmax(), lab)


def by_look(m, ev):
    """hiss has no notes: the same colour, the same way up or down and about the same length is the same sound"""
    V = []
    for e in ev:
        Q = db(m.P[e["a"] : e["b"]] @ (MEL**2)[:, 34:])
        V.append(np.concatenate([np.percentile(q, 40, axis=0) for q in np.array_split(Q, 3)]) - np.percentile(Q, 40))
    far = lambda x, y: (5 if x["kind"] == "riser" else 1.5) * max(0, abs(np.log((x["b"] - x["a"]) / (y["b"] - y["a"]))) - 0.25)
    return few(groups(np.array([[np.sqrt(((a - b) ** 2).mean()) + far(x, y) for b, y in zip(V, ev)] for a, x in zip(V, ev)]), 10.0))


def by_notes(m, ev):
    """the picture of one against the other, from their starts"""
    V = [np.maximum((Q := db(m.part("other")[e["a"] : e["b"]] @ (MEL**2)[:, 8:])) - Q.max(), -40) for e in ev]
    D = np.zeros((len(V), len(V)))
    for i, A in enumerate(V):
        for j, B in enumerate(V[:i]):
            k, best = min(len(A), len(B)), 0
            for s in range(-10, 11, 2):
                a, b = A[max(0, s) : k + min(0, s)], B[max(0, -s) : k - max(0, s)]
                n = min(len(a), len(b))
                best = max(best, np.corrcoef(a[:n].ravel(), b[:n].ravel())[0, 1]) if n > 8 else best
            D[i, j] = D[j, i] = 1 - best + 0.15 * abs(np.log(len(A) / len(B)))
    return few(groups(D, 0.85))


def again(m, h):
    """a sound somebody heard once, wherever that very recording plays"""
    x = signal.sosfilt(signal.butter(4, 900, "high", fs=SR, output="sos"), m.sound(h["layer"]).mean(1)).astype("f4")
    a, b = (int(t * SR) for t in h["at"])
    e = np.cumsum(np.pad(x.astype("f8") ** 2, (1, 0)))
    e = np.sqrt(np.maximum(e[b - a :] - e[: a - b], 1e-4) * (e[b] - e[a]))
    c = abs(signal.fftconvolve(x, x[a:b][::-1], "valid")) / e
    p = signal.find_peaks(np.pad(c, 1), height=min(0.65, max(0.3, 3 * np.percentile(c, 99.5))), distance=(b - a) // 2)[0] - 1
    runs = np.split(p, np.flatnonzero(np.diff(p) > 1.3 * m.bar * HOP) + 1)  # one in every bar or more is a part that plays on
    return [dict(a=int(q[0] / HOP), b=int((q[-1] + b - a) / HOP)) for r in runs for q in ([r] if len(r) > 4 else [[t] for t in r])]


def entries(m):
    out = []

    def add(kind, ev, best, layer, **more):
        out.append(dict(kind=kind, at=[(e["a"], e["b"]) for e in sorted(ev, key=lambda e: e["a"])], best=best, layer=layer, **more))

    for h in m.heard:
        own = dict(a=int(h["at"][0] * 100), b=int(h["at"][1] * 100))
        also = [own] + [dict(a=int(a * 100), b=int(b * 100)) for a, b in h["also"]] if "also" in h else again(m, h)
        add("heard", also, own, h["layer"], t=h["t"], sure=h["sure"], lo=h.get("lo", 0))
    H, loudest = m.mine(m.hiss(), 2500), lambda e: e.get("loud", 0)
    for kind in ("riser", "crash", "fall", "rise", "whoosh"):
        ev = [e for e in H if e["kind"] == kind]
        lab = by_look(m, ev) if ev else []
        for c in sorted(set(lab)):
            s = [e for e, l in zip(ev, lab) if l == c]
            add(kind, s, max(s, key=lambda e: e["over"] + 2 * min(4, (e["b"] - e["a"]) / 100)), "music")
    D = m.mine(m.hits(), 60)
    for kind in ("fill", "roll", "boom", "hit"):
        ev = [e for e in D if e["kind"] == kind]
        if ev:
            add(kind, ev, max(ev, key=loudest), "drums")
    loud = db(m.part("other")[:, F > 150].sum(1)) - m.ref
    told, lead = np.zeros(m.T, bool), np.zeros(m.T, bool)
    for r in filter(None, map(m.mine, m.tunes(loud))):
        best = max(r, key=lambda e: e["loud"] + min(4, (e["b"] - e["a"]) / m.bar))
        add("tune", r, best, "other", how=best["how"], lead=best["loud"] > -9)
        for e in r:
            told[e["a"] : e["b"]] = True
            lead[e["a"] : e["b"]] |= best["loud"] > -9
    br, on = [e for e in m.mine(m.bright()) if lead[e["a"] : e["b"]].mean() < 0.5], []
    for q in np.split(np.array(br, object), [i + 1 for i, (x, y) in enumerate(zip(br, br[1:])) if y["a"] - x["b"] >= 1.3 * m.bar]) if br else []:
        if len(q) >= 5 and len(q) >= 0.8 * (q[-1]["b"] - q[0]["a"]) / m.bar:
            on.append(dict(kind="riff", a=q[0]["a"], b=q[-1]["b"]))  # one in every bar or more is a part that plays on
    if on:
        add("riff", on, max(on, key=lambda e: e["b"] - e["a"]), "other")
    clear = lambda e, z: not any(x["a"] < e["b"] and e["a"] < x["b"] for x in z)
    br = [e for e in br if clear(e, on)]
    if len(br) > 1:
        add("bright", br, max(br, key=loudest), "other")
    st = [e for e in m.mine(m.notes()) if told[e["a"] : e["b"]].mean() < 0.5 and clear(e, on + br)]
    for kind in ("stab", "chord", "swell"):
        ev = [e for e in st if e["kind"] == kind]
        lab = by_notes(m, ev) if ev else []
        for c in sorted(set(lab)):
            s = [e for e, l in zip(ev, lab) if l == c]
            add(kind, s, max(s, key=loudest), "other")
    sh = m.mine(m.shakes(loud))
    if sh:
        add("shake", sh, max(sh, key=lambda e: e["loud"] + (e["b"] - e["a"]) / 50), "other")
    for kind, layer, least in (("beat", "drums", -9), ("bass", "bass", -15)):
        e = db(ndimage.uniform_filter1d(m.part(layer).sum(1), int(m.bar))) - m.ref
        r = m.mine([dict(kind=kind, a=a, b=b) for a, b in spans(e > least, int(m.bar), int(2 * m.bar))], 40)
        if r:
            add(kind, r, max(r, key=lambda z: z["b"] - z["a"]), layer)
    return out


NAMES = {"riser": "Riser", "crash": "Crash", "fall": "Falling whoosh", "rise": "Rising whoosh", "whoosh": "Whoosh", "fill": "Drum fill", "roll": "Drum roll", "boom": "Big boom", "hit": "Hit"}
NAMES |= {"stab": "Synth stab", "chord": "Synth chord", "swell": "Synth swell", "bright": "Bright stab", "riff": "Bright synth riff", "beat": "Beat", "bass": "Bass line"}
PLAYS = {"pluck": "Plucked melody", "guitar": "Guitar", "brass": "Brass", "wind": "Flute"}  # its piano and bells were right 3 times in 9
SURE = {"beat": 0.9, "bass": 0.9, "tune": 0.75, "shake": 0.7, "riff": 0.6, "bright": 0.65, "boom": 0.65, "hit": 0.6, "stab": 0.55, "chord": 0.5, "swell": 0.55}


def named(m, e, y):
    if "t" in e:
        return e["t"]
    if e["kind"] in ("riser", "rise", "fall"):  # it has to get louder or higher, or the other way, in the cut too
        P = spec(y.mean(1))[:, F > 300]
        a, z = (P[: len(P) // 3].mean(0), P[-(len(P) // 3) - 12 : -12].mean(0))
        up = db(z.sum()) - db(a.sum()), 12 * np.log2((z @ F[F > 300]) / z.sum() / ((a @ F[F > 300]) / a.sum()))
        if not (up[0] < -1.5 or up[1] < -1 if e["kind"] == "fall" else up[0] > 1.5 or up[1] > 1):
            return "Sweep"
    n = max(b - a for a, b in e["at"])
    if e["kind"] == "riser" and n < 170:
        return "Quick riser"
    if e["kind"] == "tune":
        return PLAYS.get(e["how"]) or ("Lead melody" if e["lead"] else "Synth chords")
    if e["kind"] == "shake":
        return "Fast plucks" if m.has("pluck") else "Stutter"
    return NAMES[e["kind"]]


def sure(e):
    b, n = e["best"], len(e["at"])
    if "sure" in e:
        return e["sure"]
    if "over" in b:
        return min(0.9, 0.4 + 0.03 * b["over"] + 0.03 * min(n, 5) + (0.1 if b["b"] - b["a"] > 200 else 0))
    return SURE.get(e["kind"]) or min(0.85, 0.5 + 0.03 * b["n"])


def covered(m, out):
    """how much of the DJ's music by loudness has a name on it, how much of what is new in it does, and where it does not"""
    on = {n: np.zeros(m.T, bool) for n in ("drums", "bass", "other", "new")}
    where = {"beat": ("drums",), "bass": ("bass",), "tune": ("other",), "fill": ("drums", "new"), "roll": ("drums", "new")}
    for e in out:
        for n in where.get(e["kind"], ("drums", "other", "new")) + (("new",) if e.get("lead") else ()):
            for a, b in e["at"]:
                on[n][a:b] = True
    en = {n: m.part(n)[:, F > 60].sum(1) for n in ("drums", "bass", "other")}
    now, all_ = m.E[:, F > 1000].sum(1), m.all[:, F > 1000].sum(1)
    mean = ndimage.uniform_filter1d(all_, 800)
    new = ndimage.uniform_filter1d(np.minimum(now / np.maximum(mean, np.percentile(mean, 95) / 300), now / (all_ + 1e-12) * 2), 15) > 0.4
    left = new & ~ndimage.binary_dilation(on["new"], np.ones(31))
    return sum(en[n][on[n]].sum() for n in en) / (sum(v.sum() for v in en.values()) + 1e-9), 1 - left.sum() / max(1, new.sum()), [(a / 100, b / 100) for a, b in spans(left, 20, 12)]


def cut(m, e):
    """the cleanest take on its own. Of hiss only what every pitch around holds all the time, not a note and not a hit"""
    a, b = e["best"]["a"], e["best"]["b"]
    if e["kind"] in LONG:
        a = a if b - a <= 8 * m.bar else a + int(m.bar) * int((b - a) / m.bar / 2 - 2)
        b = min(b, a + int(8 * m.bar), a + 1500)
    else:
        a, b = max(0, a - 2), min(m.T, b + 15)
    a0, b0 = max(0, a - 40), min(m.T, b + 40)
    x, G = m.sound(e["layer"], a0, b0), m.own[a0:b0].copy()
    if "over" in e["best"]:
        P = m.P[a0:b0]
        H = np.minimum(ndimage.percentile_filter(P, 35, (1, 61)), P)
        G = G * ndimage.percentile_filter(H, 35, (int(m.b) | 1, 1)) / (P + 1e-12) * 1.5
        G[:, F < 500] = 0
    G[:, F < e.get("lo", 0)] = 0
    G, y = np.sqrt(np.clip(G, 0, 1)).T, []
    for c in x.T:
        Z = signal.stft(c, SR, "hann", N, N - HOP)[2]
        y.append(signal.istft(Z * np.pad(G, ((0, 0), (0, max(0, Z.shape[1] - G.shape[1]))), mode="edge")[:, : Z.shape[1]], SR, "hann", N, N - HOP)[1][: len(x)])
    y = np.stack(y, 1)[(a - a0) * HOP : (b - a0) * HOP]
    o = min(len(y) // 3, 5292)
    y[-o:] *= np.linspace(1, 0, o)[:, None] ** 2
    return little.cut(y, SR, 0, len(y) / SR)  # as loud as the voices


def one(a):
    W, k = a
    m, o = Mix(W, k), f"{W}/out/{k}/"
    os.makedirs(o + "little", exist_ok=True)
    out, seen, res = sorted(entries(m), key=lambda e: e["at"][0][0]), {}, []
    for i, e in enumerate((e for e in out if not (m.twin and e["kind"] in LONG)), 1):
        y = cut(m, e)
        t = named(m, e, y)
        seen[t] = seen.get(t, 0) + 1
        res.append(dict(id=f"s{i}", t=t if seen[t] == 1 else f"{t} {seen[t]}", at=[[round(x / 100, 2), round(min(y / 100, len(m.x) / SR), 2)] for x, y in e["at"]], file=f"little/s{i}.flac", sure=round(sure(e), 2)))
        sf.write(f"{o}little/s{i}.flac", y, SR, subtype="PCM_16")
    loud, new, left = covered(m, out)
    write(o + "little-sounds.json", res)
    how = dict(k=k, twin=m.twin, sounds=len(res), places=sum(len(x["at"]) for x in res), djs=round(float(m.P[:, F > 60].sum() / m.all[:, F > 60].sum()), 2), loud=round(float(loud), 2), new=round(float(new), 2), left=left)
    write(o + "how.json", how)
    return how


def find(W, keys):
    todo = [(W, k) for k in keys or sorted(os.listdir(W + "/parts")) if os.path.exists(f"{W}/parts/{k}/done")]
    with ProcessPoolExecutor(max(1, os.cpu_count() // 2)) as p:
        for h in p.map(one, todo):
            print(h["k"], h["sounds"], "sounds at", h["places"], "places;", f"the band is that of {h['twin']};" if h["twin"] else f"{h['djs']:.0%} of the music is the DJ's, {h['loud']:.0%} of that has a name,", f"{h['new']:.0%} of what is new in it; no name at", *(f"{a:.0f}" for a, _ in h["left"]), flush=True)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("pack", "split", "band", "find", "put"):
        sys.exit(__doc__)
    globals()[sys.argv[1]](os.path.abspath(sys.argv[2]), sys.argv[3:])
