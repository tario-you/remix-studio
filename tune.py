# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "praat-parselmouth"]
# ///
"""tune.py SONGDIR OUT < [[from s, to s, half steps or null], ...]  -> the voice with those sung notes moved, or silent"""

import sys, os, json, shutil, subprocess
import numpy as np, parselmouth
from parselmouth.praat import call

d, out = sys.argv[1:3]
SR = 44100
edits = sorted(json.load(sys.stdin))
src = f"{d}/vocals.pcm"
os.makedirs(os.path.dirname(out), exist_ok=True)
tmp = out + ".new"
if subprocess.run(["cp", "-c", src, tmp], stderr=subprocess.DEVNULL).returncode:
    shutil.copyfile(src, tmp)
x = np.memmap(src, "<i2", "r").reshape(-1, 2)
y = np.memmap(tmp, "<i2", "r+").reshape(-1, 2)
runs = []  # notes close together are moved in one go, so the join between them is smooth
for e in edits:
    if runs and e[0] - runs[-1][-1][1] < 0.6:
        runs[-1].append(e)
    else:
        runs.append([e])
F = int(0.015 * SR)
for run in runs:
    a, b = max(0, int((run[0][0] - 0.4) * SR)), min(len(x), int((run[-1][1] + 0.4) * SR))
    z = np.array(x[a:b], "f8") / 32768
    move = [e for e in run if e[2]]
    if move:
        s = parselmouth.Sound(z.mean(1), SR)
        m = call(s, "To Manipulation", 0.01, 110, 700)
        p = call(m, "Extract pitch tier")
        for e in move:
            call(p, "Multiply frequencies", e[0] - a / SR, e[1] - a / SR, 2 ** (e[2] / 12))
        call([m, p], "Replace pitch tier")
        t = call(m, "Get resynthesis (overlap-add)").values[0][: len(z)]
        t = np.pad(t, (0, len(z) - len(t)))
        g = np.zeros(len(z))
        for e in move:  # only the moved notes come from the re-made voice
            i, j = int(e[0] * SR) - a, int(e[1] * SR) - a
            r = np.clip((np.arange(len(z)) - i) / F + 0.5, 0, 1) * np.clip((j - np.arange(len(z))) / F + 0.5, 0, 1)
            g = np.maximum(g, r)
        z = z * (1 - g[:, None]) + t[:, None] * g[:, None]
    for e in run:
        if e[2] is None:
            i, j = int(e[0] * SR) - a, int(e[1] * SR) - a
            k = np.arange(len(z))
            z *= 1 - (np.clip((k - i) / F + 0.5, 0, 1) * np.clip((j - k) / F + 0.5, 0, 1))[:, None]
    y[a:b] = (np.clip(z, -1, 1) * 32767).astype("<i2")
y.flush()
os.replace(tmp, out)
