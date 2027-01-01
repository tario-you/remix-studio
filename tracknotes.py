# /// script
# requires-python = ">=3.10,<3.12"
# dependencies = ["numpy<2", "scipy", "soundfile", "soxr", "librosa", "numba<0.61", "scikit-learn==1.7.2"]  # a newer numba crashed the pitch meter; trust.pkl is of that scikit-learn
# ///
"""tracknotes.py STEP DIR [KEY ...]  -> what is played in every track of a DJ mix: the notes of each tune, chord part and bass line, the notes
sung, and every hit of the drums
gather DIR  the tracks of each mix (songs/KEY/tracks) and its list of them, taken to DIR
listen DIR  two models write down what they hear, on a computer with an NVIDIA card: Basic Pitch and YourMT3. The drums are split into kick,
            snare, toms and cymbals. Needs DIR/ymt3 (the YourMT3 space with its weights), DIR/msst and DIR/ck/drums.* (DrumSep by inagoy)
write DIR   the notes (DIR/out/KEY.json) and how well they hold (DIR/out/KEY-check.json)
learn DIR   how far to trust the models (DIR/trust.pkl, before write): made-up mixes whose notes are known, from madeup.py; prints how many of their
            notes come out right
put DIR     into songs/_library/orig/KEY/track-notes.json: {ID: {"notes": [[start, end, midi, loudness 0..1]]}, ID: {"hits": [[time, "kick",
            loudness]]}}, in seconds of the DJ's own file. "voice" is the singer
A note is kept only if the sound itself has it: its pitch stands out from the ones beside it, and it starts when the note does. Nothing is moved
to a grid."""

import glob, hashlib, json, os, re, shutil, sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

for v in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(v, "1")
import numpy as np, soundfile as sf

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
SR, HOP = 22050, 256  # what the models hear, and a row every 12 ms
TUNED = "Lead melody|Synth chords?|Synth swell|Plucked melody|Bright synth riff|Melody|Music loop|Piano|Guitar|Bells|Flute|Horn|Brass"
TUNED += "|(Bright|Synth|Off-beat) stab|Fast plucks|Falling notes|Ringing note|Chimes|Ding|Beep"  # short, but they have a pitch
HITS = "Beat|Drum fill|Drum roll|Other drums"
KINDS = ("kick", "snare", "clap", "hat", "other")
GOOD = 0.9  # of ten notes written down nine have to be right
HELD, ALONE, BRIDGE = 0.8, (0.95, 0.8), 5  # how sure it has to be that a pitch sounds: to make a note longer, and to start one (a tune, a bass)
read = lambda f, d=None: json.load(open(f)) if os.path.exists(f) else d


def write_json(f, x):
    json.dump(x, open(f + ".part", "w"))
    os.replace(f + ".part", f)


def what(x):
    """how a track is read: a row of any other name goes by its kind, but for a single hit and for what is left over"""
    t, kind = re.sub(r"[ \d]+$", "", x["t"]), x.get("kind")
    if x["id"] == "voice":
        return "voice"
    for way, names in (("bass", "Bass line"), ("drums", HITS), ("tune", TUNED)):
        if re.fullmatch(names, t) or (kind == way and not re.search("^Other |(hit|Hit|boom|Boom)$", t)):
            return way


def mixes(W, keys):
    return keys or sorted(f[:-5] for f in os.listdir(f"{W}/tracks") if f.endswith(".json"))


def gather(W, keys):
    for k in keys or sorted(k for k in os.listdir(S + "_library/orig") if os.path.exists(f"{S}_library/orig/{k}/tracks.json")):
        t = [x for x in read(f"{S}_library/orig/{k}/tracks.json")["tracks"] if what(x)]
        os.makedirs(f"{W}/tracks/{k}", exist_ok=True)
        for x in t:
            shutil.copy2(f"{S}{k}/tracks/{x['id']}.flac", f"{W}/tracks/{k}/{x['id']}.flac")
            x["size"] = os.path.getsize(f"{W}/tracks/{k}/{x['id']}.flac")  # so that a track made again is heard again
        write_json(f"{W}/tracks/{k}.json", t)
        print(k, len(t), "tracks")


# ---- listen


def rows_of(W, k):
    return hashlib.md5(open(f"{W}/tracks/{k}.json", "rb").read()).hexdigest()


def heard(W, k):
    """was this mix heard as it is now?"""
    f = f"{W}/ears/{k}/done"
    return os.path.exists(f) and open(f).read().strip() in ("", rows_of(W, k))


def lean(x):
    """for every second an arrow: which way the pitches lie from concert pitch, and how plainly"""
    from scipy import signal

    f, t, Z = signal.stft(x, SR, "hann", 8192, 8192 - SR // 4, boundary=None)
    A = np.abs(Z).T
    A[:, (f < 90) | (f > 2500)] = 0
    p = A[:, 1:-1]
    top = (p > A[:, :-2]) & (p > A[:, 2:]) & (p > 0.05 * p.max(1, keepdims=True) + 1e-6)
    l, r = np.log(A[:, :-2] + 1e-9), np.log(A[:, 2:] + 1e-9)
    c = np.log(p + 1e-9)
    d = np.where(top, 0.5 * (l - r) / (l - 2 * c + r + 1e-9), 0)
    m = 69 + 12 * np.log2((np.arange(1, len(f) - 1) + d) * SR / 8192 / 440 + 1e-9)
    v = np.where(top, np.sqrt(p) * np.exp(2j * np.pi * m), 0).sum(1)
    return v[: len(v) // 4 * 4].reshape(-1, 4).sum(1)


def off_pitch(v):
    """how far the music lies from concert pitch, in half tones, for every second"""
    from scipy import ndimage

    all_ = np.angle(v.sum()) / 2 / np.pi
    near = ndimage.uniform_filter1d(v.real, 15) + 1j * ndimage.uniform_filter1d(v.imag, 15)
    d = np.angle(near * np.exp(-2j * np.pi * all_)) / 2 / np.pi  # each stretch, the short way round from the whole
    return (all_ + d).round(3)


def cut(a):
    """the files the models listen to, one or two for every track. Music that lies between two pitches is heard a second time, half a half tone
    lower. A track that sounds as it did the last time keeps what was heard in it"""
    import soxr

    W, k = a
    o, meta, was = f"{W}/ears/{k}", {}, rows_of(W, k)
    os.makedirs(o, exist_ok=True)
    rows, way = [x for x in read(f"{W}/tracks/{k}.json") if what(x)], 0
    full = {x["id"]: sf.read(f"{W}/tracks/{k}/{x['id']}.flac", dtype="f4", always_2d=True)[0].mean(1) for x in rows}
    low = {i: soxr.resample(x, 44100, SR) for i, x in full.items()}
    for x in rows:  # a mix is sped up or slowed as a whole, so all its tracks tell its pitch together
        if what(x) != "drums":
            way = way + lean(low[x["id"]]) * (0.3 if what(x) == "voice" else 1)
    t = off_pitch(way) if np.ndim(way) else np.zeros(1)
    half = np.abs(t) > 0.25

    def keep(f, y, sr, old):
        """writes it, unless it is there already, a hundredth off at most"""
        if os.path.exists(f):
            z = sf.read(f, dtype="f4")[0]
            if len(z) == len(y) and np.sqrt(((z - y) ** 2).mean()) < max(1e-4, 0.01 * np.sqrt((z**2).mean())):
                return
        for g in old:
            os.remove(g)
        sf.write(f, y, sr, subtype="PCM_16")

    for x in rows:
        kind, y = what(x), low[x["id"]]
        n = f"{kind}-{x['id']}"
        if kind == "drums":
            keep(f"{o}/{n}-full.flac", full[x["id"]], 44100, glob.glob(f"{o}/{n}-*"))
        runs = [0] if kind == "drums" else [r for r, on in ((0, (~half).mean() > 0.02), (1, half.mean() > 0.02)) if on]
        for r in {0, *runs}:
            keep(f"{o}/{n}-{r}.wav", soxr.resample(y, SR, SR * 2 ** (0.5 / 12)) if r else y, SR, glob.glob(f"{o}/{n}-{r}-*") + ([] if r else glob.glob(f"{o}/{n}-f0.npy")))
        meta[n] = dict(kind=kind, ids=[x["id"]], tune=t.tolist(), runs=runs, sec=len(y) / SR)
    write_json(o + "/meta.json", meta)
    for f in os.listdir(o):
        if f not in ("meta.json", "done") and not any(f.startswith(n + "-") for n in meta):
            os.remove(f"{o}/{f}")
    return k, meta, was


def basic(a):
    """Basic Pitch: how sure it is of every key at every moment, and the notes it makes of that"""
    f, r = a
    if os.path.exists(f[:-4] + "-bp.npz"):
        return
    import functools, onnxruntime

    if not hasattr(basic, "m"):  # one thread each: there is one of these for every core
        o = onnxruntime.SessionOptions()
        o.intra_op_num_threads = 1
        onnxruntime.InferenceSession = functools.partial(onnxruntime.InferenceSession, sess_options=o)
    from basic_pitch import FilenameSuffix, build_icassp_2022_model_path
    from basic_pitch.inference import Model, predict

    basic.m = getattr(basic, "m", None) or Model(build_icassp_2022_model_path(FilenameSuffix.onnx))
    o, _, ev = predict(f, basic.m, 0.4, 0.25, 60)
    np.savez_compressed(f[:-4] + "-bp.npz", note=o["note"].astype("f2"), onset=o["onset"].astype("f2"), ev=np.array([[a, b, p, v] for a, b, p, v, _ in ev]).reshape(-1, 4))
    return f


def listen(W, keys):
    W = os.path.abspath(W)
    with ProcessPoolExecutor(max(1, os.cpu_count() - 4)) as p:
        got = list(p.map(cut, [(W, k) for k in mixes(W, keys)]))
        f = [(f"{W}/ears/{k}/{n}-{r}.wav", x["kind"]) for k, m, _ in got for n, x in m.items() for r in x["runs"]]
        soft = [p.submit(basic, (g, 0)) for g, kind in f if kind in ("tune", "bass")]
        import multiprocessing as mp

        def run(what, lists):  # each in a process of its own, which gives the card back when it ends
            some = [mp.get_context("spawn").Process(target=what, args=(W, x)) for x in lists if x]
            [q.start() for q in some]
            [q.join() for q in some]
            if any(q.exitcode for q in some):
                sys.exit(what.__name__ + " stopped early")

        run(drums, [[f"{W}/ears/{k}/{n}" for k, m, _ in got for n, x in m.items() if x["kind"] == "drums"]])
        run(words, [[g for g, _ in f][i::4] for i in range(4)])  # YourMT3 mostly waits for itself
        [s.result() for s in soft]
    for k, _, was in got:
        open(f"{W}/ears/{k}/done", "w").write(was)
        print("heard", k, flush=True)


def drums(W, files):
    import torch
    from unittest.mock import MagicMock

    for n in ("openunmix", "openunmix.filtering"):
        sys.modules.setdefault(n, MagicMock())  # only named there
    sys.path.insert(0, W + "/msst")
    here = os.getcwd()
    os.chdir(W + "/msst")
    from utils.model_utils import demix
    from utils.settings import get_model_from_config

    m, c = get_model_from_config("htdemucs", W + "/ck/drums.yaml")
    w = torch.load(W + "/ck/drums.th", map_location="cpu", weights_only=False)
    m.load_state_dict(w.get("state", w.get("state_dict", w)))
    m = m.cuda().eval()
    with c.ignore_type() if hasattr(c, "ignore_type") else open(os.devnull):
        c.inference.batch_size = 2
    for f in files:
        torch.cuda.empty_cache()
        if os.path.exists(f + "-toms.flac"):
            continue
        x = np.repeat(sf.read(f + "-full.flac", dtype="f4", always_2d=True)[0], 2, 1).T
        on = np.repeat([np.abs(x[0, i : i + 88200]).max() > 1e-3 for i in range(0, x.shape[1], 44100)], 44100)[: x.shape[1]]  # not the silence
        on[:-44100] |= on[44100:].copy()
        on[44100:] |= on[:-44100].copy()
        with torch.inference_mode():
            for n, y in demix(c, m, x[:, on], "cuda", "htdemucs").items() if on.any() else [(n, x[:, :0]) for n in ("kick", "snare", "cymbals", "toms")]:
                z = np.zeros(x.shape[1], "f4")
                z[on] = np.clip(y.mean(0), -1, 1)
                sf.write(f"{f}-{n}.flac", z, 44100, subtype="PCM_16")
    os.chdir(here)
    for n in [n for n in sys.modules if n.split(".")[0] in ("utils", "models")]:
        del sys.modules[n]  # YourMT3 has its own "utils"
    sys.path.remove(W + "/msst")


def words(W, files):
    """YourMT3: [program, drum or not, from, to, pitch] of each file, heard twice, half a window apart: a note that a window cuts is whole in the
    other"""
    files = [f for f in files if not os.path.exists(f[:-4] + "-mt.json")]
    if not files:
        return
    import torch, torchaudio

    sys.path[:0] = [f"{W}/ymt3", f"{W}/ymt3/amt/src"]
    os.chdir(f"{W}/ymt3")
    from model_helper import load_model_checkpoint, merge_zipped_note_events_and_ties_to_notes, mix_notes, slice_padded_array

    m = load_model_checkpoint(
        args="mc13_256_g4_all_v7_mt3f_sqr_rms_moe_wf4_n8k2_silu_rope_rp_b36_nops@last.ckpt -p 2024 -tk mc13_full_plus_256 -dec multi-t5 -nl 26 -enc perceiver-tf -sqr 1 -ff moe -wf 4 -nmoe 8 -kmoe 2 -act silu -epe rope -rp 1 -ac spec -hop 300 -atc 1 -pr bf16-mixed".split(),
        device="cuda",
    )
    sr, n = m.audio_cfg["sample_rate"], m.audio_cfg["input_frames"]
    for f in files:
        if os.path.exists(f[:-4] + "-mt.json"):
            continue
        torch.cuda.empty_cache()  # four of these share the card
        x = torchaudio.functional.resample(torch.tensor(sf.read(f, dtype="f4")[0])[None], SR, sr).numpy()
        out = []
        for sh in (0, n // 2):
            s = slice_padded_array(np.pad(x, ((0, 0), (sh, 0))), n, n).astype("f4")
            loud = np.abs(s).reshape(len(s), -1).max(1) > 1e-3
            go = np.flatnonzero(loud | np.r_[False, loud[:-1]])  # not the silence, but for its first window, where held notes end
            if not len(go):
                out.append([])
                continue
            s = s[go]
            with torch.inference_mode(), torch.autocast("cuda", dtype=torch.bfloat16):
                tok, _ = m.inference_file(bsz=16, audio_segments=torch.from_numpy(s).cuda().unsqueeze(1))
            per = []
            for ch in range(m.task_manager.num_decoding_channels):
                z = m.task_manager.detokenize_list_batches([t[:, ch, :] for t in tok], [n * i / sr for i in go], return_events=True)[0]
                per.append(merge_zipped_note_events_and_ties_to_notes(z)[0])
            out.append([[int(q.program), bool(q.is_drum), round(float(q.onset) - sh / sr, 3), round(float(q.offset) - sh / sr, 3), int(q.pitch)] for q in mix_notes(per)])
        write_json(f[:-4] + "-mt.json", out)
        print(f.split("/ears/")[1], [len(q) for q in out], flush=True)


# ---- write: which of the notes the sound itself has


UP = 2 ** (0.5 / 12)
FPS = SR / HOP
LOW = 21  # the lowest pitch looked at
row = lambda t: (np.asarray(t) / (172 * HOP / SR - 0.0103) * 172).round().astype(int)  # Basic Pitch hears in windows that overlap a little


def looks(x):
    """how loud every pitch is at every moment, in dB, three rows to a half tone: once sharp in pitch, once sharp in time"""
    import librosa

    f = lambda s: (
        20 * np.log10(np.abs(librosa.cqt(x, sr=SR, hop_length=HOP, fmin=440 * 2 ** ((LOW - 69) / 12), n_bins=288, bins_per_octave=36, filter_scale=s)).T.astype("f4") + 1e-5)
    )
    return f(1.0), f(0.5)


class Heard:
    """what the two models heard of one file, on one clock and at the true pitch"""

    def __init__(h, d, n, m):
        h.d, h.n, h.m, h.tune = d, n, m, np.array(m["tune"])
        h.x = sf.read(f"{d}/{n}-0.wav", dtype="f4")[0]
        h.bp, h.mt = {}, {}
        for r in m["runs"]:
            f = f"{d}/{n}-{r}"
            if os.path.exists(f + "-bp.npz"):
                h.bp[r] = np.load(f + "-bp.npz")
                h.bp[r] = {q: h.bp[r][q].astype("f4") for q in ("note", "onset", "ev")}
            h.mt[r] = read(f + "-mt.json")
        h.f0 = h.swing() if m["kind"] == "bass" else None

    def swing(h):
        """how fast the wave of a bass repeats, for every row: many a bass has next to no root in its sound, only what rings above it"""
        import librosa

        f = f"{h.d}/{h.n}-f0.npy"
        if not os.path.exists(f):
            f0, on, _ = librosa.pyin(h.x, fmin=27.5, fmax=220, sr=SR, frame_length=3072, hop_length=HOP, resolution=0.2, n_thresholds=30)
            np.save(f, 69 + 12 * np.log2(np.where(on, f0, np.nan) / 440))
        return np.load(f)

    def steady(h):
        """the stretches where that stays on one pitch, cut where the sound swells again"""
        w = 20 * np.log10(np.sqrt(np.convolve(h.x**2, np.ones(512) / 512, "same")[::HOP]) + 1e-5)
        up = np.pad(w, (0, 3), mode="edge")[3:] - np.pad(w, (3, 0), mode="edge")[:-3]
        p, out, i = h.f0[: len(up)], [], 0  # the pitch meter gives one row more when the length divides evenly
        while i < len(p):
            j = i
            while j < len(p) and not np.isnan(p[j]) and abs(p[j] - np.median(p[i : j + 1])) < 0.6 and not (j > i + 7 and up[j] > 6 and up[j] == up[max(0, j - 3) : j + 4].max()):
                j += 1
            if j - i >= 6:
                out.append([i / FPS, j / FPS, float(np.median(p[i:j]))])
            i = max(j, i + 1)
        return out

    def off(h, t):
        return h.tune[np.clip(np.asarray(t).astype(int), 0, len(h.tune) - 1)]

    def run(h, t):
        r = (np.abs(h.off(t)) > 0.25).astype(int)
        return np.where(np.isin(r, h.m["runs"]), r, h.m["runs"][0])

    def notes(h, keep=lambda p, d: not d and p < 100):
        """[from, to, pitch in steps from the mix's own tuning, Basic Pitch 1 or 0, YourMT3 0 to 2, run]"""
        out = []
        for r in h.m["runs"]:
            k = UP if r else 1
            some = [[a, b, p, 1, 0] for a, b, p, _ in h.bp[r]["ev"]] if r in h.bp else []
            for one in h.mt[r]:
                some += [[a, b, p, 0, 1] for g, d, a, b, p in one if keep(g, d) and b > a]
            for a, b, p, i, j in some:
                a, b = max(0, a / k), b / k
                if h.run(a) == r:
                    out.append([a, b, int(round(p + 0.5 * r - float(h.off(a)))), i, j, r])
        if h.f0 is not None:
            out += [[a, b, int(round(p - float(h.off(a)))), 0, 0, int(h.run(a))] for a, b, p in h.steady()]
        # the same note heard by both is one
        out.sort(key=lambda e: (e[2], e[0]))
        one = []
        for e in out:
            q = one[-1] if one else None
            if q and q[2] == e[2] and e[0] - q[0] < 0.075:
                q[6].append(e)
                q[3], q[4] = max(q[3], e[3]), q[4] + e[4]
            else:
                one.append(e + [[]])
                one[-1][6].append(list(e))
        for q in one:
            z = [e for e in q[6] if e[4]] or [e for e in q[6] if e[3]] or q[6]
            q[0], q[1], q[4] = float(np.median([e[0] for e in z])), float(np.median([e[1] for e in z])), min(q[4], 2)
        if h.f0 is not None:  # of a bass with no root the octave above it is heard, or the fifth above that, so what lies below each is looked at too
            have = {}
            for q in one:
                have.setdefault(q[2], []).append(q[0])
            for d in (12, 19):
                for q in list(one):
                    if q[2] - d >= LOW + 2 and not any(abs(t - q[0]) < 0.075 for t in have.get(q[2] - d, [])):
                        have.setdefault(q[2] - d, []).append(q[0])
                        one.append([*q[:2], q[2] - d, 0, 0, q[5]])
        return [q[:6] for q in one]


def facts(h, C):
    """what the sound says about each note"""
    L, Q = looks(h.x)
    n, X = len(L), []
    top = L.max(1)
    loud = np.percentile(top[top > top.max() - 60], 95)
    at = lambda M, i, j, p: M[max(0, i) : max(i + 1, j), np.clip(int(round((p - LOW) * 3)) + np.arange(-1, 2), 0, 287)].max(1) if i < n else np.array([-100.0])
    starts = np.array([c[0] for c in C])
    said = np.array([c[4] > 0 for c in C])  # where YourMT3 hears nothing for seconds, its silence says nothing about a note
    near = lambda s, p: float(at(Q, s - 1, s + 6, p).max() - at(Q, s - 9, s - 2, p).mean()) if s > 9 and p < LOW + 95 else 0.0
    step = np.pad(Q, ((0, 5), (0, 0)), mode="edge")[5:] - np.pad(Q, ((5, 0), (0, 0)), mode="edge")[:-5]
    strong = np.argsort(-Q[:, ::3], 1)[:, :10] * 3
    swell = np.median(np.take_along_axis(step, strong, 1), 1)  # everything getting louder at once is the music coming back after a kick
    before = {}
    for c in C:
        before.setdefault(c[2], []).append(c)
    for a, b, m, i, j, r in C:
        p = m + float(h.off(a))
        s, e = int(a * FPS), int(min(b, a + 0.4) * FPS) + 1
        lv = lambda q: float(at(L, s + 2, e, q).mean()) if LOW < q < LOW + 95 else -100.0
        v = lv(p)
        z = h.bp.get(r)
        g, w = (int(row(a * (UP if r else 1))), int(round(p - 0.5 * r)) - 21) if z else (0, 0)
        on = float(z["onset"][max(0, g - 4) : g + 5, w].max()) if z and 0 <= w < 88 and g < len(z["onset"]) else 0
        held = float(z["note"][g : max(g + 3, int(row(min(b, a + 0.3) * (UP if r else 1)))), w].mean()) if z and 0 <= w < 88 and g < len(z["note"]) else 0
        rise = float(at(Q, s - 1, s + 6, p).max() - at(Q, s - 9, s - 2, p).mean()) if s > 9 else 20.0
        past = [c for c in before[m] if c[0] < a - 0.02]
        ago, still = (a - past[-1][0], past[-1][1] - a) if past else (3.0, -3.0)
        u = at(Q, s - 16, s + 8, p) if s >= 16 else np.zeros(1)
        new = [
            near(s, p + 12) / 10,
            near(s, p + 19) / 10,
            float(swell[max(0, s - 2) : s + 5].max()) / 10 if s < n else 0,
            min(ago, 3.0),
            np.clip(still, -1, 1),
            float(u[:12].max() - u[8:18].min()) / 10 if len(u) > 20 else 0,
            float(u[-8:].max() - u[:8].max()) / 10 if len(u) > 20 else 2,
            float(z["onset"][max(0, g - 4) : g + 5, max(0, w - 1) : w + 2].mean()) if z and 0 <= w < 88 and g < len(z["onset"]) else 0,
        ]
        around = np.abs(starts - a) < 1.5
        X.append(
            [
                *new,
                on,
                held,
                i,
                j / 2,
                float(i and j),
                np.clip(v - max(lv(p - 1), lv(p + 1)), -10, 15) / 10,
                np.clip(rise, -5, 25) / 10,
                np.clip(v - top[s:e].mean() if s < n else -40, -40, 0) / 10,
                np.clip(v - loud, -50, 0) / 10,
                *(np.clip(v - lv(p - o), -20, 20) / 10 for o in (12, 19, 24)),
                np.clip(v - lv(p + 12), -20, 20) / 10,
                np.log(max(b - a, 0.03)),
                min(6, (abs(starts - a) < 0.04).sum()) / 3,
                (m - 60) / 12,
                said[around].mean(),
                float((abs(h.f0[s : e + 1] - p) < 0.6).mean()) if h.f0 is not None and s < len(h.f0) else 0,
                # what rings at 3 and 5 times the octave below, but not above this pitch; and the same of this pitch and the octave above
                np.clip(max(lv(p + 7), lv(p + 16)) - max(v, lv(p + 12)), -30, 10) / 10,
                np.clip(max(lv(p + 19), lv(p + 28)) - max(lv(p + 12), lv(p + 24)), -20, 20) / 10,
                np.clip(max(lv(p - 7), lv(p + 5)) - max(v, lv(p + 12)), -30, 10) / 10,  # twice and four times what this may be three times of
            ]
        )
    X = np.nan_to_num(np.array(X, "f8").reshape(-1, 29))
    # Basic Pitch is less sure of some sounds than of others: a track's own plain notes say how sure it can be there
    plain = (X[:, 13] > 1.2) & (X[:, 14] > 1.5) & (X[:, 15] > -0.15) & (X[:, 17] > 1.5) & (X[:, 10] > 0)
    for j, usual in ((8, 0.84), (9, 0.6)):
        X[:, j] = np.minimum(X[:, j] * usual / ((X[plain, j].sum() + 5 * usual) / (plain.sum() + 5)), 1.3)
    return X, Q


def life(h, Q, a, m, low):
    """how loud a note gets, when its sound began and when it is over. The kick pushes the music down for a moment, which is no end"""
    from scipy import ndimage

    i, c = int(a * FPS), np.clip(int(round((m + float(h.off(a)) - LOW) * 3)) + np.arange(-1, 2), 0, 287)
    j = max(0, i - 130)
    y = Q[j : i + 900, c].max(1)
    if len(y) < i - j + 2:
        return -100.0, a, a + 0.05
    top = float(y[i - j : i - j + 10].max())
    z, down = (y, 8) if low else (ndimage.grey_closing(y, BRIDGE), 12)
    gone = np.flatnonzero(z[i - j + 8 :] < top - down)
    z = ndimage.grey_closing(y, 18)[: i - j]
    still = np.flatnonzero(z < top - 12)
    return top, (j + still[-1] + 1) / FPS if len(still) else j / FPS, a + (8 + (gone[0] if len(gone) else len(y))) / FPS


def choose(h, C, sure, least, Q, low):
    """the notes that are sure enough, [from, to, midi, dB]; of a bass one at a time. sure: [wrong, a note held on, a note that starts]. What is
    held on makes the note before it longer; with no note before it, it is one whose start the kick hid, and it began where its sound did"""
    N, last, all_ = [], {}, sorted(zip(C, sure), key=lambda e: e[0][0])
    then = {}
    for c, _ in all_:
        then.setdefault(c[2], []).append(c[0])
    for (a, _, m, *_), (_, on, new) in all_:
        if on + new < HELD and new < least:
            continue
        v, began, over = life(h, Q, a, m, low)
        over = min([over] + [t for t in then[m] if t > a + 0.03][:1])  # the next time this key may be struck, it is over, if it is not held on
        q = last.get(m)
        if new >= least:
            N.append([a, max(over, a + 0.05), m, v, float(new)])
        elif q and a < q[1] + 0.12:
            q[1] = max(q[1], over)
            continue
        elif on + new < ALONE[low]:
            continue
        else:
            N.append([max(began, a - 0.6, q[1] if q else 0), max(over, a + 0.05), m, v, float(on + new) / 2])
        last[m] = N[-1]
    N.sort(key=lambda e: (e[0], -e[4]))
    out = []
    for e in N:
        for q in reversed(out[-24:]):
            if q[1] <= e[0] or not (low or q[2] == e[2]):
                continue
            if e[0] - q[0] < 0.06:  # the same moment: the surer one stays
                if e[4] > q[4]:
                    q[:] = e
                e = None
                break
            q[1] = e[0]
        if e:
            out.append(e)
    return out


def ringing(x, off):
    """the plain lines of a short sound: what rings for a quarter of a second as loud as the loudest of it, and the same key again. [from, to, midi, dB]"""
    from scipy.ndimage import median_filter, uniform_filter1d

    Q = looks(x)[0]
    R = Q - median_filter(Q, size=(1, 19))
    N = []
    for m in range(40, 100):
        c = int(round((m + off - LOW) * 3))
        top = Q[:, c - 1 : c + 2].max(1)
        on = (uniform_filter1d(top, 5) > Q.max() - 12) & (uniform_filter1d(R[:, c - 1 : c + 2].max(1), 5) > 5) & (top >= np.maximum(Q[:, c - 3], Q[:, c + 3]))
        runs = []
        for s, e in np.flatnonzero(np.diff(np.r_[0, on.astype(int), 0])).reshape(-1, 2):
            if runs and s - runs[-1][1] < 0.06 * FPS:
                runs[-1][1] = e
            else:
                runs.append([s, e])
        for s, e in runs:
            v = float(top[s:e].mean())
            over = any(m - q[2] in (12, 19, 24, 28) and min(e / FPS, q[1]) - max(s / FPS, q[0]) > 0.5 * (e - s) / FPS and q[3] > v + 2 for q in N)
            if e - s >= 0.25 * FPS and not over:
                N.append([s / FPS, e / FPS, m, v])
    loud = {e[2] for e in N if e[3] > Q.max() - 5}
    return [e for e in N if e[2] in loud and e[3] > Q.max() - 8]


def graded(a):
    """finished notes against the known ones: how many are right in pitch and start, how many known ones are there, and how much of the time the
    written pitch sounds and the sounding pitch is written"""
    h, C, Q, p, least, t, low = a
    N = choose(h, C, p, least, Q, low)
    r = [(e[0], e[1], e[2] + float(h.off(e[0]))) for e in N]
    same = lambda x, y: abs(x[0] - y[0]) < 0.06 and abs(x[2] - y[2]) < 0.5
    both = lambda x, Y: min(x[1] - x[0], sum(max(0, min(x[1], y[1]) - max(x[0], y[0])) for y in Y if abs(x[2] - y[2]) < 0.5))
    return [
        len(r),
        sum(any(same(x, y) for y in t) for x in r),
        len(t),
        sum(any(same(x, y) for x in r) for y in t),
        sum(x[1] - x[0] for x in r),
        sum(both(x, t) for x in r),
        sum(y[1] - y[0] for y in t),
        sum(both(y, r) for y in t),
        sum(any(abs(x[0] - y[0]) < 0.06 and abs(abs(x[2] - y[2]) - 12) < 0.5 for y in t) and not any(same(x, y) for y in t) for x in r),
    ]


# the drums

BANDS = ((30, 120), (120, 300), (300, 1000), (1000, 3000), (3000, 7000), (7000, 16000))
GM = {**dict.fromkeys((35, 36), "kick"), **dict.fromkeys((37, 38, 40), "snare"), 39: "clap", **dict.fromkeys((42, 44, 46), "hat")}


def levels(d, n):
    """how loud a drum track is, 200 times a second: in six ranges of pitch, as a whole, and its kick, snare, cymbals and toms, in dB"""
    from scipy import signal

    f = f"{d}/{n}-levels.npy"
    if os.path.exists(f):
        return np.load(f).astype("f8")

    def env(x):
        Z = np.abs(signal.stft(x, 44100, "hann", 882, 882 - 220, 2048)[2]).T ** 2
        f = np.fft.rfftfreq(2048, 1 / 44100)
        return 10 * np.log10(np.stack([Z[:, (f >= a) & (f < b)].sum(1) for a, b in BANDS] + [Z.sum(1)], 1) + 1e-9)

    full = env(sf.read(f"{d}/{n}-full.flac", dtype="f4")[0])
    M = np.column_stack([full] + [env(sf.read(f"{d}/{n}-{q}.flac", dtype="f4")[0])[:, -1] for q in ("kick", "snare", "cymbals", "toms")])
    with open(f"{f}.{os.getpid()}", "wb") as o:
        np.save(o, M.astype("f4"))
    os.replace(f"{f}.{os.getpid()}", f)
    return M


def strikes(d, n):
    """every moment something is hit, and what the sound is like there. How loud is loud, all drum tracks of a mix say together: in one that has no
    kick, what is left of it there is faint"""
    from scipy import signal

    hop = 220 / 44100
    M = levels(d, n)
    T = len(M)
    every = [levels(d, q) for q, m in read(d + "/meta.json").items() if m["kind"] == "drums"]
    top = np.max([np.percentile(x[x[:, 6] > x[:, 6].max() - 60], 97, axis=0) for x in every], 0)  # of what is not silence, in the loudest
    was = np.array([np.pad(M, ((w, 0), (0, 0)), mode="edge")[:T] for w in (4, 6, 8)]).mean(0)
    now = np.maximum(M, np.pad(M, ((0, 2), (0, 0)), mode="edge")[2:])
    rise = np.clip(now - was, 0, 40) * (now > top - 36)
    flux = rise.mean(1)
    peaks = signal.find_peaks(flux, height=2.5, distance=7)[0]
    mt = [[(a, GM.get(p, "other")) for g, dr, a, b, p in one if dr] for one in read(f"{d}/{n}-0-mt.json")]
    t = sorted([(i * hop, 0) for i in peaks] + [(a, 1) for one in mt for a, _ in one])
    times = []
    for a, who in t:
        if times and a - times[-1][0] < 0.03:
            times[-1] = (times[-1][0] if who else a, 0)
        else:
            times.append((a, who))
    times = np.array([a for a, _ in times])
    X = []
    for a in times:
        i = int(round(a / hop))
        w = slice(max(0, i - 3), i + 5)
        if i >= T - 4:
            X.append(np.zeros(3 * M.shape[1] + 12))
            continue
        pk = M[w].max(0)
        later = M[min(T - 1, i + 16) : i + 22].mean(0) if i + 16 < T else pk
        said = [sum(any(k == q and abs(b - a) < 0.045 for b, k in one) for one in mt) / 2 for q in KINDS]
        X.append(np.concatenate([(pk - top) / 10, rise[w].max(0) / 10, np.clip(pk - later, -5, 40) / 10, said, [flux[w].max() / 10], (pk[:6] - pk[6]) / 10]))
    return times, np.nan_to_num(np.array(X).reshape(len(times), 3 * M.shape[1] + 12)), M - top, rise


def when(rise, t, kind, hop=220 / 44100):
    """the moment the hit starts, by the part of the sound it lives in"""
    col = {"kick": [0, 7], "snare": [2, 3, 8], "clap": [3, 4, 8], "hat": [5, 9], "other": [1, 2, 10, 9]}[kind]
    i = int(round(t / hop))
    w = rise[max(0, i - 6) : i + 8][:, col].mean(1)
    return (max(0, i - 6) + int(w.argmax())) * hop if len(w) and w.max() > 0 else t


# the clearer the sound has it, the surer: facts that may only speak for a note. The first two are about its start
FOR = [1, 1, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 1, -1, 0, -1]


class Sure:
    """how sure a note is: [wrong, held on, starting], or a hit: [no, yes]"""

    def __init__(s, X, y, w=None):
        from sklearn.ensemble import HistGradientBoostingClassifier as Trees

        new = lambda way: Trees(max_iter=150, learning_rate=0.06, max_leaf_nodes=12, min_samples_leaf=25, l2_regularization=2.0, random_state=0, monotonic_cst=way)
        if X.shape[1] == len(FOR):
            s.sounds, s.starts = new([0, 0, *FOR[2:14], 0, *FOR[15:]]).fit(X, y > 0, w), new(FOR).fit(X, y > 1, w)
        else:
            s.sounds, s.starts = new(None).fit(X, y > 0, w), None

    def __call__(s, X):
        if not len(X):
            return np.zeros((0, 3 if s.starts else 2))
        a = s.sounds.predict_proba(X)[:, 1]
        if not s.starts:
            return np.column_stack([1 - a, a])
        b = np.minimum(a, s.starts.predict_proba(X)[:, 1])
        return np.column_stack([1 - a, a - b, b])


def judged(a):
    """each mix judged by what the others taught"""
    X, y, fold, w, f = a
    return Sure(X[fold != f], y[fold != f], w[fold != f])(X[fold == f])


def like_real(a):
    """made-up mixes are busier than real ones: how much each of their notes counts, so that together they look like those of the real tracks"""
    from sklearn.ensemble import HistGradientBoostingClassifier as Trees

    X, real, fold = a
    rng = np.random.default_rng(0)
    real = real[rng.permutation(len(real))[: 3 * len(X)]]
    w, rf = np.zeros(len(X)), rng.integers(0, 6, len(real))
    for f in range(6):
        A, B = X[fold != f], real[rf != f]
        m = Trees(max_iter=60, learning_rate=0.1, max_leaf_nodes=8, min_samples_leaf=60, l2_regularization=5.0, random_state=0)
        m.fit(np.concatenate([A, B]), np.r_[np.zeros(len(A)), np.ones(len(B))], np.r_[np.full(len(A), 1 / len(A)), np.full(len(B), 1 / len(B))] * len(A))
        q = m.predict_proba(X[fold == f])[:, 1]
        w[fold == f] = np.clip(q / (1 - q + 1e-3), 0.1, 8)
    return w / w.mean()


def seen(a):
    """the facts of one real mix: of its tunes and its basses"""
    W, k = a
    d, out = f"{W}/ears/{k}", {}
    for n, m in read(d + "/meta.json").items():
        if m["kind"] in ("tune", "bass"):
            h = Heard(d, n, m)
            out.setdefault(m["kind"], []).append(facts(h, h.notes())[0])
    return out


def learn(W, keys):
    """what the made-up mixes teach: how sure a note is, given what the sound says about it"""
    import pickle

    ks = sorted(k for k in os.listdir(W + "/made") if k.endswith(".json"))
    ks = [k[:-5] for k in ks if os.path.exists(f"{W}/ears/{k[:-5]}/done")]
    with ProcessPoolExecutor(max(1, os.cpu_count() - 4)) as p:
        got, trust = list(p.map(lesson, [(W, k) for k in ks])), {}
        real = list(p.map(seen, [(W, k) for k in sorted(os.listdir(W + "/ears")) if k not in ks and not os.path.exists(f"{W}/made/{k}.json") and heard(W, k)]))
        real = {q: np.concatenate([x for r in real for x in r.get(q, [])] or [np.zeros((0, 1))]) for q in ("tune", "bass")}

        def teach(kind):
            g = [(i, *r[kind]) for i, r in enumerate(got) if kind in r]
            X, y, fold = np.concatenate([a[1] for a in g]), np.concatenate([a[2] for a in g]), np.concatenate([np.full(len(a[2]), int(ks[a[0]][1:]) % 6) for a in g])
            total, n = sum(a[3] for a in g), len(y)
            if kind in ("tune", "bass"):  # YourMT3 knows the instruments of made-up mixes and is deaf to many a real synth: once more without it
                deaf = X[X[:, 10] > 0].copy()
                deaf[:, [11, 12, 24]] = 0
                y, fold, X = np.r_[y, y[X[:, 10] > 0]], np.r_[fold, fold[X[:, 10] > 0]], np.concatenate([X, deaf])
            full, s, line = y.max(), np.zeros((len(y), int(y.max()) + 1)), []
            w = p.submit(like_real, (X, real[kind], fold)).result() if len(real.get(kind, [])) > 500 else np.ones(len(y))
            for f, r in enumerate(p.map(judged, [(X, y, fold, w, f) for f in range(6)])):
                s[fold == f] = r
            for c in np.arange(0.2, 0.96, 0.05):
                on = s[:, -1] >= c
                much = lambda q: float(w[on & q].sum() / (w[on].sum() + 1e-9))
                line.append([round(v, 3) for v in (float(c), much(y == full), float(w[on & (y == full)].sum() / w[y == full].sum()), much(y > 0))])
            best = next((q for q in line if q[1] >= GOOD), line[-1])
            say = f"{kind}: {int(total)} known, a cut at {best[0]}: {best[1]:.0%} of those kept are right ({best[3]:.0%} have the right pitch), {best[2]:.0%} of those heard are found; heard at all {(y[:n] == full).sum() / total:.0%}; {[tuple(q[:3]) for q in line[::3]]}"
            model = p.submit(Sure, X, y, w)
            if kind in ("tune", "bass"):
                at = np.cumsum([0] + [len(a[2]) for a in g])
                e = np.sum(
                    list(p.map(graded, [(*r["all"][kind][:3], s[i:j], best[0], r["all"][kind][3], kind == "bass") for r, i, j in zip([r for r in got if kind in r], at, at[1:])])),
                    0,
                )
                say += f"\n   written down: {e[1] / e[0]:.0%} right in pitch and start, {e[8] / e[0]:.1%} an octave off, {e[3] / e[2]:.0%} of all found; {e[5] / e[4]:.0%} of the written time that pitch sounds, {e[7] / e[6]:.0%} of the sounding time is written"
            return kind, (model.result(), best[0]), say

        with ThreadPoolExecutor(7) as t:
            for kind, model, say in t.map(teach, ("tune", "bass", *KINDS)):
                trust[kind] = model
                print(say, flush=True)
    for kind in ("tune", "bass"):
        e = np.concatenate([r["late"][kind] for r in got if kind in r["late"]])
        print(
            kind, "starts", np.percentile(e[:, 0] * 1000, (5, 25, 50, 75, 95)).round(), "ms after the true ones, ends", np.percentile(e[:, 1] * 1000, (5, 25, 50, 75, 95)).round()
        )
    e = {q: np.concatenate([r["late"][q] for r in got if len(r["late"].get(q, []))]) for q in KINDS}
    print("hits", {q: np.percentile(v * 1000, (5, 50, 95)).round().tolist() for q, v in e.items()}, "ms after")
    pickle.dump(trust, open(W + "/trust.pkl", "wb"))


def lesson(a):
    W, k = a
    d, T, out = f"{W}/ears/{k}", read(f"{W}/made/{k}.json"), {"late": {}, "all": {}}
    meta = read(d + "/meta.json")
    for kind, name in (("tune", "other"), ("bass", "bass")):
        n = next((n for n, m in meta.items() if m["kind"] == kind), None)
        if not n:
            continue
        h = Heard(d, n, meta[n])
        C = h.notes()
        X, Q = facts(h, C)
        t = np.array([[q[0], q[1], q[2] + T["cents"] / 100] for q in T[name]])
        y, late = np.zeros(len(C)), []
        for i, c in enumerate(C):
            j = np.flatnonzero((abs(t[:, 0] - c[0]) < 0.06) & (abs(t[:, 2] - c[2] - h.off(c[0])) < 0.5))
            if len(j):
                y[i] = 2
                late.append([c[0] - t[j[0], 0], life(h, Q, c[0], c[2], kind == "bass")[2] - t[j[0], 1]])
            elif ((t[:, 0] - 0.06 < c[0]) & (c[0] < t[:, 1] + 0.06) & (abs(t[:, 2] - c[2] - h.off(c[0])) < 0.5)).any():
                y[i] = 1  # held on
        out[kind] = (X, y, len({(round(q[0], 2), q[2]) for q in T[name]}))
        h.x = h.bp = h.mt = None
        out["late"][kind], out["all"][kind] = np.array(late).reshape(-1, 2), (h, C, Q, t.tolist())
    n = next((n for n, m in meta.items() if m["kind"] == "drums"), None)
    if not n:
        return out
    times, X, M, rise = strikes(d, n)
    for kind in KINDS:
        t = np.array([q[0] for q in T["drums"] if (q[1] if q[1] in KINDS else "other") == kind])
        y = np.array([len(t) > 0 and abs(t - a).min() < 0.04 for a in times], float)
        out[kind] = (X, y, len(t))
        out["late"][kind] = np.array([(lambda e: e[abs(e).argmin()])(when(rise, a, kind) - t) for a, v in zip(times, y) if v])
    return out


# the singer


def sung(h):
    """the tune of the voice: where the model that knows singing and a plain pitch meter agree, and long steady tones of the meter alone"""
    import librosa

    hop = 220
    f0, _, sure = librosa.pyin(h.x, fmin=90, fmax=900, sr=SR, frame_length=1410, hop_length=hop, resolution=0.2, n_thresholds=30)
    lv = 20 * np.log10(librosa.feature.rms(y=h.x, frame_length=882, hop_length=hop)[0][: len(f0)] + 1e-6)
    f0 = f0[: len(lv)]
    t = np.arange(len(f0)) * hop / SR
    p = 69 + 12 * np.log2(f0 / 440) - h.off(t)
    on = ~np.isnan(p) & (lv > np.percentile(lv[lv > lv.max() - 60], 98) - 38)
    N = []
    for a, b, m, _, j, _ in h.notes(lambda g, d: not d and g in (100, 101)):
        i = slice(int((a + 0.02) * SR / hop), int((b - 0.01) * SR / hop) + 1)
        q = p[i][on[i]]
        if len(q) >= 4 and len(q) > 0.45 * len(p[i]) and abs(np.median(q) - m) < 0.6:
            N.append([a, b, m, float(lv[i].max()), 0.5 + j / 4])
    N.sort()
    one = []
    for e in N:  # one voice: a note ends where the next begins
        if one and e[0] < one[-1][1]:
            if e[0] - one[-1][0] < 0.05:
                if e[4] > one[-1][4] or (e[4] == one[-1][4] and e[1] - e[0] > one[-1][1] - one[-1][0]):
                    one[-1] = e
                continue
            one[-1][1] = e[0]
        one.append(e)
    busy = np.zeros(len(p), bool)
    for e in one:
        busy[int(e[0] * SR / hop) : int(e[1] * SR / hop) + 1] = True
    i = 0
    while i < len(p):
        j = i
        while j < len(p) and on[j] and not busy[j] and abs(p[j] - np.median(p[i : j + 1])) < 0.45:
            j += 1
        if (j - i) * hop / SR >= 0.14:
            m = float(np.median(p[i:j]))
            if abs(m - round(m)) < 0.35 and p[i:j].std() < 0.25:
                one.append([t[i], t[j - 1], int(round(m)), float(lv[i:j].max()), 0.5])
        i = max(j, i + 1)
    return sorted(one)


# ---- write


def inside(N, at):
    """only what starts in the places of the track, and ends there"""
    out = []
    for e in N:
        for a, b in at:
            if a - 0.04 <= e[0] < b - 0.02:
                out.append([max(a, e[0]), min(b, e[1]), *e[2:]])
                break
    return out


def one(a):
    """the notes of one track, and how well they hold"""
    import pickle

    W, k, n = a
    d, trust = f"{W}/ears/{k}", pickle.load(open(W + "/trust.pkl", "rb"))
    m, rows = read(d + "/meta.json")[n], {x["id"]: x for x in read(f"{W}/tracks/{k}.json")}
    out, how = {}, {}
    if m["kind"] == "drums":
        times, X, M, rise = strikes(d, n)
        H = []
        loud = lambda t, c: float(M[max(0, round(t * 44100 / 220) - 3) : round(t * 44100 / 220) + 8, c].max())
        for kind, col in dict(kick=7, snare=8, clap=8, hat=9, other=6).items():
            clf, least = trust[kind]
            p, got = clf(X)[:, 1], []
            for t in sorted(when(rise, t, kind) for t, v in zip(times, p) if v >= least):
                if not got or t - got[-1][0] > 0.04:  # two moments that lead to the same hit are one hit
                    got.append([t, kind, loud(t, col)])
            top = np.percentile([e[2] for e in got], 95) if got else 0
            H += [[t, kind, float(np.clip(10 ** ((v - top) / 40), 0.05, 1))] for t, _, v in got]
        H.sort()
        for i in m["ids"]:
            h = [[round(t, 3), q, round(v, 2)] for t, q, v in H if any(a - 0.02 <= t < b for a, b in rows[i]["at"])]
            kicks = [t for t, q, _ in h if q == "kick"]
            # a clap has a low thump too: where every kick is faint beside the rest of the row, there is none
            if kicks and max(np.median([loud(t, c) for t in kicks]) for c in (0, 7)) < np.percentile([loud(t, 6) for t, *_ in h], 95) - 10:
                h = [e for e in h if e[1] != "kick"]
            out[i] = {"hits": h}
            how[i] = dict(t=rows[i]["t"], n=len(h), **proof_hits(rise, h, rows[i]["at"]))
    else:
        h = Heard(d, n, m)
        if m["kind"] == "voice":
            N, Q = sung(h), None
        else:
            C = h.notes()
            X, Q = facts(h, C)
            clf, least = trust[m["kind"]]
            p = clf(X)
            N = choose(h, C, p, least, Q, m["kind"] == "bass")
        for i in m["ids"]:
            g = sorted(inside(N, rows[i]["at"]))
            if not g and m["kind"] == "tune":  # no model hears a tune of a second or two
                for a, b in rows[i]["at"]:
                    x = h.x[int(a * SR) : int(b * SR)]
                    if b - a < 4 and len(x) > SR / 2 and level(h.x, [(a, b)]) > FAINT:
                        g += [[a + e[0], min(b, a + e[1]), *e[2:]] for e in ringing(x, float(h.off(a)))]
                g.sort()
            top = np.percentile([e[3] for e in g], 95) if g else 0
            g = [[e[0], e[1], e[2], float(np.clip(10 ** ((e[3] - top) / 40), 0.05, 1))] for e in g if e[1] - e[0] > 0.03]
            out[i] = {"notes": [[round(a, 3), round(b, 3), int(p), round(v, 2)] for a, b, p, v in g]}
            how[i] = dict(t=rows[i]["t"], n=len(g), **proof(h, g, rows[i]["at"]))
    for i, h in how.items():  # what does not hold is left out
        if "hits" in h:
            h["out"] = holds(h)
            out[i]["hits"] = [e for e in out[i]["hits"] if e[1] not in h["out"]]
        elif not holds(h):
            h["out"] = len(out[i]["notes"])
            out[i]["notes"] = []
    return out, how


FAINT = -40  # dB: what is quieter than this all along is what the split left behind
STEPS = (-6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6)
MOVES = (-0.35, -0.23, -0.16, -0.11, -0.07, 0.07, 0.11, 0.16, 0.23, 0.35)


def level(x, at):
    """how loud a sound is in its places, in dB"""
    return float(10 * np.log10((np.concatenate([x[int(a * SR) : int(b * SR)] for a, b in at] + [np.zeros(1)]) ** 2).mean() + 1e-12))


def proof(h, g, at):
    """the notes played back as plain tones, against the track itself: how alike the two are, and how alike when the same notes are moved by a few
    half tones or by a moment"""
    import librosa

    if not g:
        return {}
    n = len(h.x)
    y = np.zeros(n + SR, "f4")
    for a, b, m, v in g:
        t = np.arange(int((b - a + 0.05) * SR)) / SR
        f = 440 * 2 ** ((m + float(h.off(a)) - 69) / 12)
        w = sum(np.sin(2 * np.pi * f * o * t) / o for o in (1, 2, 3)) * v**2 * np.minimum(1, t / 0.005) * np.clip((b - a + 0.05 - t) / 0.05, 0, 1) * np.exp(-t)
        i = int(a * SR)
        y[i : i + len(w)] += w[: len(y) - i]
    c = lambda z: np.abs(librosa.cqt(z, sr=SR, hop_length=512, fmin=32.703, n_bins=84, bins_per_octave=12, tuning=float(np.median(h.tune)))).T
    A, B = c(h.x), c(y[:n])
    T = min(len(A), len(B))
    on = np.zeros(T, bool)
    for a, b, *_ in g:
        on[int(a * SR / 512) : int(b * SR / 512) + 1] = True
    fold = lambda Z: np.sqrt(Z[:T].reshape(T, 7, 12).sum(1))
    norm = lambda Z: (Z - Z.mean(1, keepdims=True)) / (np.linalg.norm(Z - Z.mean(1, keepdims=True), axis=1, keepdims=True) + 1e-6)
    a, b = norm(fold(A)), norm(fold(B))
    like = lambda s: float((a * np.roll(b, s, 1)).sum(1)[on].mean())
    steps = {s: like(s) for s in STEPS}
    # where notes start, the sound gets louder at those very pitches
    _, Q = looks(h.x)
    Q = np.maximum(Q, Q.max() - 60)
    up = np.maximum(np.pad(Q, ((0, 3), (0, 0)), mode="edge")[3:] - np.pad(Q, ((3, 0), (0, 0)), mode="edge")[:-3], 0)
    r = np.array([[q[0], (q[2] + float(h.off(q[0])) - LOW) * 3] for q in g])
    if h.m["kind"] == "bass":  # one note at a time, and so low that its pitch takes half a second to tell: how loud it is says when
        w = np.sqrt(np.convolve(h.x**2, np.ones(512) / 512, "same")[::HOP]) + 1e-5
        w = np.maximum(20 * np.log10(w), 20 * np.log10(w.max()) - 40)
        up = np.repeat(np.maximum(np.pad(w, (0, 3), mode="edge")[3:] - np.pad(w, (3, 0), mode="edge")[:-3], 0)[:, None], 288, 1)
    start = lambda mv: float(up[np.clip(((r[:, 0] + mv) * FPS).round().astype(int), 0, len(up) - 1), np.clip(r[:, 1].round().astype(int), 0, 287)].mean())
    move = {m: start(m) for m in MOVES}
    fine = {f: start(f / 1000) for f in range(-60, 61, 10)}
    play = np.zeros(T, bool)
    for p, q in at:
        play[int(p * SR / 512) : int(q * SR / 512) + 1] = True
    loud = A[:T].sum(1)
    again = twice(a, g, at)
    return dict(
        **({"twice": again} if again else {}),
        **({"pitch_far": round(max(v for s, v in steps.items() if abs(s) > 1), 3)} if h.m["kind"] == "bass" else {}),
        pitch=round(like(0), 3),
        pitch_moved=round(max(steps.values()), 3),
        by=max(steps, key=steps.get),
        start=round(start(0), 2),
        start_moved=round(max(move.values()), 2),
        best_ms=max(fine, key=fine.get),
        covers=round(float(loud[on & play].sum() / (loud[play].sum() + 1e-9)), 2),
        db=round(level(h.x, at)),
    )


def twice(a, g, at):
    """a track that comes back with the same music is read twice, each time on its own: [seconds, how many of the notes are the same]"""
    sec = same = every = 0
    for i, (p, q) in enumerate(at):
        for u, v in at[:i]:
            n = min(q - p, v - u)
            j, k, w = int(p * SR / 512), int(u * SR / 512), int(n * SR / 512)
            if n < 3 or abs((q - p) - (v - u)) > 0.2 or min(len(a) - j, len(a) - k) < w:
                continue
            near = max(range(-4, 5), key=lambda s: (a[max(0, j + s) : j + s + w - 9] * a[k : k + w][: len(a[max(0, j + s) : j + s + w - 9])]).sum() if j + s >= 0 else -1)
            if j + near < 0 or (a[j + near : j + near + w - 9] * a[k : k + w - 9]).sum(1).mean() < 0.85:
                continue
            x, y = ([(e[0] - z, e[2]) for e in g if z <= e[0] < z + n] for z in (p + near * 512 / SR, u))
            hit = lambda x, y: sum(any(abs(s - t) < 0.06 and m == o for t, o in y) for s, m in x)
            sec, same, every = sec + n, same + hit(x, y) + hit(y, x), every + len(x) + len(y)
    return [round(sec, 1), round(same / every, 2)] if every else None


def proof_hits(rise, g, at, hop=220 / 44100):
    """how much louder the sound gets at the hits, in the pitches that kind of hit lives in, and the same hits moved by a moment"""
    out = {}
    for kind, col in dict(kick=[0, 7], snare=[2, 3, 8], clap=[3, 4, 8], hat=[5, 9], other=[2, 6]).items():
        t = np.array([a for a, q, _ in g if q == kind])
        if len(t) < 3:
            continue
        r = rise[:, col].mean(1)
        s = lambda mv: float(r[np.clip(((t + mv) / hop).round().astype(int), 0, len(r) - 1)].mean())
        out[kind] = [len(t), round(s(0), 1), round(max(s(m) for m in MOVES), 1)]
    on = np.zeros(len(rise), bool)
    for a, b in at:
        on[int(a / hop) : int(b / hop)] = True
    from scipy import signal

    f = rise[:, :6].mean(1)
    pk = signal.find_peaks(f, height=8, distance=12)[0]
    pk = pk[on[np.minimum(pk, len(on) - 1)]]
    t = np.array([a for a, *_ in g] or [-9])
    return dict(hits=out, heard=round(float(np.mean([abs(t - i * hop).min() < 0.05 for i in pk])), 2) if len(pk) else None)


def holds(h):
    """do the notes fit the track better where they are than moved, both by half tones and by moments?"""
    if "hits" in h:
        return [q for q, (n, here, moved) in h["hits"].items() if here <= moved * 1.1 or here < 6]
    if not h["n"]:
        return False
    # the thump of a low note smears it over the next key too, so a bass has to beat that one only by a little
    lead = h["pitch"] - h.get("pitch_far", h["pitch_moved"])
    if h["pitch"] > h["pitch_moved"] and lead > 0.08 and h["start"] > h["start_moved"]:
        return True
    # of a few notes that start softly, one move in ten fits by chance: there the pitch has to be plain, most of the time the track sounds
    return h["n"] < 20 and h["pitch"] > 0.7 and h["pitch"] - h["pitch_moved"] > 0.2 and h["covers"] > 0.5 and h["db"] > FAINT


def write(W, keys):
    ks = [k for k in mixes(W, keys) if heard(W, k) and not os.path.exists(f"{W}/made/{k}.json")]
    os.makedirs(W + "/out", exist_ok=True)
    with ProcessPoolExecutor(max(1, os.cpu_count() // 2)) as p:
        every = {k: [p.submit(one, (W, k, n)) for n in read(f"{W}/ears/{k}/meta.json")] for k in ks}
        for k, tracks in every.items():
            out, how = ({i: v for t in tracks for i, v in t.result()[z].items()} for z in (0, 1))
            write_json(f"{W}/out/{k}-check.json", how)
            write_json(f"{W}/out/{k}.json", out)
            print(k)
            for i, h in how.items():
                print("  ", i, *(f"{a}={b}" for a, b in h.items()), flush=True)


def put(W, keys):
    for k in keys or sorted(f[:-5] for f in os.listdir(W + "/out") if f.endswith(".json") and not f.endswith("-check.json")):
        x = read(f"{W}/out/{k}.json")
        ids = {r["id"] for r in read(f"{S}_library/orig/{k}/tracks.json")["tracks"]} | {"voice"}
        assert set(x) <= ids, k
        write_json(f"{S}_library/orig/{k}/track-notes.json", x)
        print(k, {i: len(v.get("notes", v.get("hits"))) for i, v in x.items()})
        bare = [r["t"] for r in read(f"{S}_library/orig/{k}/tracks.json")["tracks"] if what(r) and not any(x.get(r["id"], {}).values())]
        if bare:
            print(k, "has rows with no notes:", bare)


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("gather", "listen", "write", "learn", "put"):
        sys.exit(__doc__)
    globals()[sys.argv[1]](os.path.abspath(sys.argv[2]), sys.argv[3:])
