# /// script
# requires-python = ">=3.10,<3.12"
# dependencies = ["basic-pitch[onnx]", "numpy<2", "soundfile", "soxr", "setuptools<81", "scipy<1.13", "librosa"]
# ///
"""notes.py SONGDIR  -> notes.json: the song's piano, guitar, bass and strings as notes, and the notes she sings.
Each is [bar, bars, midi, loudness 0..1]"""

import sys, os, json, tempfile
import numpy as np, soundfile as sf, soxr, librosa

d = sys.argv[1]
SR = 44100
song = json.load(open(f"{d}/song.json"))
q = song["bpm"] / 240
t0 = song["t0"]
tune = song.get("tune", 0)
names = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
keys = [(b, names.index(k)) for b, k in song.get("keys") or [[0, "C"]]]
SCALE = {0, 2, 4, 5, 7, 9, 11}
at_home = lambda bar, m: (m - [k for b, k in keys if b <= max(bar, 0)][-1]) % 12 in SCALE
load = lambda s, sr: soxr.resample(np.fromfile(f"{d}/{s}.pcm", "<i2").reshape(-1, 2).mean(1).astype("f4") / 32768, SR, sr)
# how many notes may sound at once, how short one may be (in 16ths), the quietest kept, and the range
RULE = {"piano": (5, 1, 0.38, 28, 96), "guitar": (4, 1, 0.42, 38, 80), "bass": (1, 1, 0.3, 26, 55), "other": (3, 2, 0.42, 43, 88)}


def played(s):
    from basic_pitch import build_icassp_2022_model_path, FilenameSuffix
    from basic_pitch.inference import predict

    most, least, quiet, lo, hi = RULE[s]
    with tempfile.TemporaryDirectory() as t:
        sf.write(f"{t}/a.wav", load(s, 22050), 22050)
        hz = lambda m: 440 * 2 ** ((m - 69) / 12)
        model = played.m = getattr(played, "m", None) or build_icassp_2022_model_path(FilenameSuffix.onnx)
        _, _, ev = predict(f"{t}/a.wav", model, 0.5, 0.3, 110, hz(lo - 1), hz(hi + 1))
    top = np.percentile([v for *_, v, _ in ev], 95) if ev else 1
    N = {}
    for a, b, p, v, _ in ev:
        x, v, p = (a - t0) * q, float(v / top), int(p)
        c = int(round(x * 16))
        n = max(least, int(round((b - a) * q * 16)))
        bar = int(x) if x > 0 else 0
        if x < 0 or bar >= song["bars"] or song["energy"][s][bar] < -36 or v < (quiet if at_home(x, p) else 0.75):
            continue
        if (c, p) not in N or N[c, p][1] < v:
            N[c, p] = [n, min(1, v)]
    # an overtone: an octave, a twelfth or two octaves above a louder note that starts with it
    for c, p in sorted(N, key=lambda k: -k[1]):
        v = N[c, p][1]
        if any(
            (c + j, p - o) in N and N[c + j, p - o][1] > v * (1.0 if s != "bass" else 0.6)
            for o in (12, 19, 24)
            for j in (-1, 0, 1)
        ):
            del N[c, p]
    out = []
    ends = {}
    for (c, p), (n, v) in sorted(N.items(), key=lambda k: (k[0][0], -k[1][1])):
        if p in ends and out[ends[p]][0] + out[ends[p]][1] >= c:  # the same key again: end the first where the second starts
            o = out[ends[p]]
            if c - o[0] < least + (s == "other"):
                continue
            o[1] = c - o[0]
        on = [o for o in out[-24:] if o[0] <= c < o[0] + o[1]]
        if len(on) >= most:
            w = min(on, key=lambda o: o[3] + (o[0] == c) * 9)
            if w[0] == c:
                continue
            w[1] = c - w[0]
        ends[p] = len(out)
        out.append([c, n, p, round(v, 2)])
    if s == "guitar":  # a strum rings until the next one
        starts = sorted({o[0] for o in out})
        nxt = dict(zip(starts, starts[1:]))
        for o in out:
            o[1] = max(o[1], min(4, nxt.get(o[0], o[0] + 4) - o[0]))
    return checked(s, [o for o in out if o[1] > 0])


def checked(s, out):
    """a second look at the recording: drop notes whose pitch does not sound there, add loud held ones that were missed"""
    _, _, _, lo, hi = RULE[s]
    base, hop, T = 24, 512, int(song["bars"] * 16)
    C = np.abs(librosa.cqt(load(s, 22050), sr=22050, hop_length=hop, fmin=440 * 2 ** ((base + tune - 69) / 12), n_bins=84))
    dB = librosa.amplitude_to_db(C, ref=np.max)
    at = lambda c: int((t0 + c / 16 / q) * 22050 / hop)

    def real(o):
        i, a = o[2] - base, at(o[0])
        w = dB[:, a : max(a + 3, at(o[0] + o[1]))].mean(1)
        return w[i] > max(w[i - 1], w[i + 1])

    out = [o for o in out if at(o[0]) + 3 < dB.shape[1] and real(o)]
    G = np.full((84, T), -80.0)
    for c in range(T):
        if at(c + 1) < dB.shape[1]:
            G[:, c] = dB[:, at(c) : at(c + 1)].mean(1)
    on = np.zeros((84, T + 2), bool)  # one step of slack either side
    for c, n, p, _ in out:
        on[p - base, max(0, c) : c + n + 2] = True
    on = on[:, 1:-1] | on[:, :-2]
    top = G.max(0)
    loud = np.zeros((84, T), bool)
    for i in range(max(1, lo - base), min(83, hi - base + 1)):
        loud[i] = (top > -32) & (G[i] > top - 8) & (G[i] > np.maximum(G[i - 1], G[i + 1]) + 2) & ~on[i]
        for o in (12, 19, 24, 28):
            if i >= o:
                loud[i] &= ~on[i - o]
    ref = np.percentile(top, 95)
    add = []
    for i in range(84):  # low to high, so an overtone of an added note is not added too
        c = 0
        while c < T:
            n = 0
            while c + n < T and loud[i, c + n]:
                n += 1
            if n >= 2 and at_home(c / 16, i + base):
                add.append([c, n, i + base, round(float(np.clip(10 ** ((G[i, c : c + n].mean() - ref) / 40), 0.4, 1)), 2)])
                for o in (12, 19, 24, 28):
                    if i + o < 84:
                        loud[i + o, c : c + n] = False
            c += n + 1
    if s == "bass":  # one string at a time: only where nothing else plays
        busy = np.zeros(T + 99, bool)
        for c, n, *_ in out:
            busy[c : c + n] = True
        keep = []
        for o in add:
            if not busy[o[0] : o[0] + o[1]].any():
                busy[o[0] : o[0] + o[1]] = True
                keep.append(o)
        add = keep
    return [[c / 16, n / 16, p, v] for c, n, p, v in sorted(out + add)]


def sung():
    x = load("vocals", 16000)
    f0, _, _ = librosa.pyin(x, fmin=110, fmax=700, sr=16000, frame_length=1024, hop_length=160, resolution=0.2, n_thresholds=30)
    m = 69 + 12 * np.log2(f0 / 440) - tune
    lv = librosa.amplitude_to_db(librosa.feature.rms(y=x, frame_length=800, hop_length=160)[0][: len(m)], ref=np.max)
    m = m[: len(lv)]
    on = ~np.isnan(m) & (lv > -38)
    out, i = [], 0
    while i < len(m):
        if not on[i]:
            i += 1
            continue
        j = i
        while j < len(m) and on[j : j + 4].any():
            j += 1
        s = np.interp(np.arange(i, j), np.flatnonzero(on), m[on])
        s = np.array([np.median(s[max(0, k - 5) : k + 6]) for k in range(len(s))])
        L = lv[i:j]
        cut = [0]
        for k in range(9, len(s) - 9):
            jump = abs(np.median(s[k + 3 : k + 14]) - np.median(s[max(cut[-1], k - 12) : k - 1]))
            dip = min(L[max(0, k - 12) : k].max(), L[k : k + 12].max()) - L[k]
            if k - cut[-1] >= 14 and (jump > 0.75 or dip > 7):
                cut.append(k + (int(np.argmin(L[k : k + 8])) if dip > 7 else 0))
        for a, b in zip(cut, cut[1:] + [len(s)]):
            if b - a >= 9:
                w = s[a + (b - a) // 4 : b]
                out.append(
                    [(i + a) / 100, (i + b) / 100, round(float(np.median(w)), 2), round(float(10 ** (L[a:b].max() / 20)), 2)]
                )
        i = j
    return [[round((a - t0) * q, 4), round((b - a) * q, 4), p, v] for a, b, p, v in out if a >= t0]


N = {s: played(s) for s in RULE if s in song["stems"]}
N["vocals"] = sung()
json.dump(N, open(f"{d}/notes.json", "w"))
print({k: len(v) for k, v in N.items()})
