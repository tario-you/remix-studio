# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "soundfile", "soxr"]
# ///
"""stretch.py SONGDIR BPM KEY VOICE  -> SONGDIR/BPM_KEY_VOICE/*.pcm : new tempo, new key, and a voice whose size moves on its own"""

import sys, os, json, subprocess, tempfile, shutil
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


def job(a):
    s, i, x, n = a
    p = f"{tmp}/{s}{i}"
    st = max(0, i * CUT - PAD)
    y = x[st : min(n, (i + 1) * CUT + PAD)]
    if np.abs(y).max() < 1e-4:
        return s, i, st, np.zeros((int(len(y) * R) + 1, 2), "f4")
    r = 2 ** (voice / 12) if s == "vocals" else 1.0
    k = 0 if s == "drums" else key
    if r != 1:
        y = soxr.resample(y, SR * r, SR, quality="VHQ")  # moves pitch and formants together ...
    sf.write(p + "i.wav", y, SR, subtype="FLOAT")
    subprocess.run(
        [
            "rubberband",
            "-q",
            *(["-2", "-c", "6" if s == "drums" else "4"] if s in ("drums", "bass", "guitar", "other") else ["-3"]),
            *(["-F"] if s == "vocals" else []),
            "-t",
            f"{R * r:.9f}",
            "-p",
            f"{k - (voice if s == 'vocals' else 0):.6f}",
            p + "i.wav",
            p + "o.wav",
        ],
        check=True,
        stderr=subprocess.DEVNULL,
    )  # ... then pitch alone the rest of the way
    z = sf.read(p + "o.wav", dtype="float32", always_2d=True)[0]
    os.remove(p + "i.wav")
    os.remove(p + "o.wav")
    return s, i, st, z


X = {s: np.fromfile(f"{d}/{s}.pcm", "<i2").reshape(-1, 2).astype("f4") / 32768 for s in song["stems"]}
use = {}  # STEM:FROM:TO in source seconds, the parts the remix plays
for a in sys.argv[5:]:
    k, lo, hi = a.split(":")
    use.setdefault(k, []).append((float(lo) - 3, float(hi) + 3))
N = {s: int(len(x) * R) for s, x in X.items()}
F = int(0.05 * SR)
now = lambda s, i: any(lo * SR < (i + 1) * CUT and hi * SR > i * CUT for lo, hi in use.get(s, [])) if use else True
jobs = sorted(
    [(s, i, x, len(x)) for s, x in X.items() for i in range(int(np.ceil(len(x) / CUT)))], key=lambda j: not now(j[0], j[1])
)
first = sum(now(j[0], j[1]) for j in jobs)
shutil.rmtree(out, ignore_errors=True)
os.makedirs(out)
Y = {s: np.memmap(f"{out}/{s}.pcm", "<i2", "w+", shape=(N[s], 2)) for s in X}
with ThreadPoolExecutor(2) as ex:
    for done, (s, i, st, z) in enumerate(ex.map(job, jobs), 1):
        y = Y[s]
        a, b = int(i * CUT * R), min(N[s], int((i + 1) * CUT * R) + F)
        o = int(st * R)
        g = z[a - o : b - o]
        w = np.ones(len(g), "f4")
        t = np.arange(F) / F
        if i:
            w[:F] *= np.sin(t * np.pi / 2) ** 2
        if b < N[s]:
            w[-F:] *= np.cos(t * np.pi / 2)[: len(w[-F:])] ** 2
        y[a : a + len(g)] += (np.clip(g * w[:, None], -1, 1) * 32767).astype("<i2")
        if done <= first:
            print(f"Stretching {100 * done // first}%", flush=True)
        if done == first:
            [v.flush() for v in Y.values()]
            open(f"{out}/ready", "w").write("part")
            print("Ready", flush=True)
[v.flush() for v in Y.values()]
open(f"{out}/ready", "w").write("all")
shutil.rmtree(tmp, ignore_errors=True)
print("Done", flush=True)
