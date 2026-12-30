# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "soundfile", "soxr", "librosa"]
# ///
"""stretch.py SONGDIR BPM KEY VOICE [STEM:FROM:TO ...] [now=STEM,...]  -> SONGDIR/BPM_KEY_VOICE/*.pcm : new tempo, new key, and a voice whose size moves on its own
stretch.py SONGDIR BPM KEY VOICE --take FROM TO OUT  -> just those source seconds of the voice, as one file"""

import sys, os, json, signal, subprocess, tempfile, shutil, threading
import numpy as np, soundfile as sf, soxr
from concurrent.futures import ThreadPoolExecutor

d, bpm, key, voice = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), float(sys.argv[4])
SR = 44100
song = json.load(open(f"{d}/song.json"))
R = song["bpm"] / bpm
out = f"{d}/{bpm:g}_{key:g}_{voice:g}"
tmp = tempfile.mkdtemp(prefix="stretch-")
CUT = 12 * SR
PAD = SR  # long stems go through in overlapping pieces, side by side


def thirds(y, t0):
    """a harmony line: the note two scale steps above what is sung, held steady through each note"""
    import librosa

    m = librosa.resample(y.mean(1), orig_sr=SR, target_sr=16000)
    f0, _, _ = librosa.pyin(m, fmin=90, fmax=700, sr=16000, frame_length=1024, hop_length=320, resolution=0.25, n_thresholds=20)
    n = np.round(69 + 12 * np.log2(f0 / 440) - song.get("tune", 0))
    names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
    keys = [(song["t0"] + b * 240 / song["bpm"], names.index(k)) for b, k in song.get("keys", [[0, "C"]])]
    out, last = [], 4
    for i, v in enumerate(n):
        if v == v:
            root = [k for t, k in keys if t <= t0 + i * 0.02 or t == keys[0][0]][-1]
            deg = [0, 2, 4, 5, 7, 9, 11]
            pc = int(v - root) % 12
            d = min(range(7), key=lambda q: min(abs(deg[q] - pc), 12 - abs(deg[q] - pc)))
            last = (deg[(d + 2) % 7] - deg[d]) % 12
        out.append(last)
    o = np.array(out)
    return np.array([np.bincount(o[max(0, i - 6) : i + 7]).argmax() for i in range(len(o))])


def render(y, s, name, t0=0.0):
    p = f"{tmp}/{name}"
    if np.abs(y).max() < 1e-4:
        return np.zeros((int(len(y) * R) + 1, 2), "f4")
    sung = s in ("vocals", "harmony", "air")
    r = 2 ** (voice / 12) if sung else 1.0
    k = 0 if s == "drums" else key
    up = thirds(y, t0) if s == "harmony" else None
    if r != 1:
        y = soxr.resample(y, SR * r, SR, quality="VHQ")  # moves pitch and formants together ...
    sf.write(p + "i.wav", y, SR, subtype="FLOAT")
    pitch = ["-p", f"{k - (voice if sung else 0):.6f}"]
    if up is not None:
        at = [i for i in range(len(up)) if i == 0 or up[i] != up[i - 1]]
        open(p + ".map", "w").writelines(f"{int(i * 0.02 * SR / r)} {k - voice + up[i]:.4f}\n" for i in at)
        pitch = ["--pitchmap", p + ".map"]
    engine = ["-2", "-c", "6" if s == "drums" else "4"] if s in ("drums", "bass", "guitar", "other") else ["-3"]
    cmd = ["rubberband", "-q", *engine, *(["-F"] if sung else []), "-t", f"{R * r:.9f}", *pitch, p + "i.wav", p + "o.wav"]
    subprocess.run(cmd, check=True, stderr=subprocess.DEVNULL)  # ... then pitch alone the rest of the way
    z = sf.read(p + "o.wav", dtype="float32", always_2d=True)[0]
    os.remove(p + "i.wav")
    os.remove(p + "o.wav")
    return z


def job(a):
    s, i, x, n = a
    st = max(0, i * CUT - PAD)
    return s, i, st, render(x[st : min(n, (i + 1) * CUT + PAD)].astype("f4") / 32768, s, f"{s}{i}", st / SR)


if "--take" in sys.argv:
    a, b, f = float(sys.argv[6]), float(sys.argv[7]), sys.argv[8]
    lo = max(0, int((a - 1) * SR))
    x = np.fromfile(f"{d}/vocals.pcm", "<i2", count=int((b + 1) * SR - lo) * 2, offset=lo * 4).reshape(-1, 2)
    z = render(x.astype("f4") / 32768, "vocals", "take")[int((a * SR - lo) * R) :][: int((b - a) * SR * R)]
    os.makedirs(os.path.dirname(f), exist_ok=True)
    (np.clip(z, -1, 1) * 32767).astype("<i2").tofile(f)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit()

# every stem is made in 12 s pieces, each noted in `pieces` when it is in, so a stopped run is picked up and nothing is made twice
X = {s: np.memmap(f"{d}/{s}.pcm", "<i2", "r").reshape(-1, 2) for s in song["stems"]}
X["harmony"] = X["vocals"]
use = {}  # STEM:FROM:TO in source seconds, the parts the remix plays; now=STEM,STEM is what is switched on
for a in sys.argv[5:]:
    if ":" in a:
        k, lo, hi = a.split(":")
        use.setdefault(k, []).append((float(lo), float(hi)))
want = [s for a in sys.argv[5:] if a.startswith("now=") for s in a[4:].split(",") if s in X] or [s for s in X if s != "harmony"]
F = int(0.05 * SR)
now = lambda s, i: any(lo * SR < (i + 1) * CUT and hi * SR > i * CUT for lo, hi in use[s]) if s in use else True
os.makedirs(out, exist_ok=True)
log = f"{out}/pieces"
have = set(open(log).read().split()) if os.path.exists(log) else set()
jobs = [
    (s, i, X[s], len(X[s])) for s in want for i in range(int(np.ceil(len(X[s]) / CUT))) if now(s, i) and f"{s}:{i}" not in have
]
Y, busy = {}, threading.Lock()
for s in want:
    n = int(len(X[s]) * R)
    f = f"{out}/{s}.pcm"
    Y[s] = np.memmap(f, "<i2", "r+" if os.path.exists(f) else "w+", shape=(n, 2))


def leave(*_):
    if busy.acquire(timeout=2):  # never halfway through writing a piece
        shutil.rmtree(tmp, ignore_errors=True)
        os._exit(1)


signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=leave).start())
with ThreadPoolExecutor(4) as ex:
    for done, (s, i, st, z) in enumerate(ex.map(job, jobs), 1):
        y = Y[s]
        a, b = int(i * CUT * R), min(len(y), int((i + 1) * CUT * R) + F)
        o = int(st * R)
        g = z[a - o : b - o]
        w = np.ones(len(g), "f4")
        t = np.arange(F) / F
        if i:
            w[:F] *= np.sin(t * np.pi / 2) ** 2
        if b < len(y):
            w[-F:] *= np.cos(t * np.pi / 2)[: len(w[-F:])] ** 2
        with busy:
            y[a : a + len(g)] += (np.clip(g * w[:, None], -1, 1) * 32767).astype("<i2")
            with open(log, "a") as f:
                f.write(f"{s}:{i}\n")
        print(f"Stretching {100 * done // len(jobs)}%", flush=True)
[v.flush() for v in Y.values()]
shutil.rmtree(tmp, ignore_errors=True)
print("Ready", flush=True)
