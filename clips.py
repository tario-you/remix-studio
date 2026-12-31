# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["numpy", "scipy", "soundfile", "pyloudnorm"]
# ///
"""clips.py cut SPEC.json [ID ...]  -> songs/_clips/ID.flac for each line, and the line listed in songs/_clips/hunt.json
clips.py same COPY SAMPLE         -> is this copy the real recording? Its likeness to the label's own 30 s sample, and its speed

SPEC.json: {"ID": {"src": "voice.flac", "a": 1.84, "b": 2.90, "text": "the line", "zh": "", "kind": "std", "from": "Singer, Song, Year",
"url": "https://...", "seen": "which mixes use it", "find": "how people would type it"}}. src is the bare voice of the original song (voice.py
makes one); a and b are the seconds the line starts and ends. The ends move to the quietest spot near by, so no word is clipped."""

import json, os, subprocess, sys
import numpy as np

R = 44100
LOUD, PEAK = -14.0, 0.86  # every clip as loud as the others, and never near clipping
HOME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs", "_clips")
SHOWN = ("text", "zh", "kind", "from", "url", "seen", "find")


def quiet(e, i, before, after):
    lo, hi = max(0, i - before), min(len(e), i + after)
    return lo + int(np.argmin(e[lo:hi])) if hi > lo else max(0, min(i, len(e) - 1))


def cut(c):
    import soundfile as sf, pyloudnorm as pl
    from scipy.signal import butter, resample_poly, sosfiltfilt

    x, r = sf.read(c["src"], always_2d=True, dtype="float64")
    x = np.repeat(x, 2, 1) if x.shape[1] == 1 else x[:, :2]
    if r != R:
        x = resample_poly(x, R, r, axis=0)
    h = int(0.005 * R)  # loudness every 5 ms
    n = len(x) // h
    e = np.convolve((x[: n * h].reshape(n, -1) ** 2).mean(1), np.ones(3) / 3, "same")
    i = quiet(e, int(c["a"] / 0.005), c.get("la", 12), c.get("ha", 5))
    j = quiet(e, int(c["b"] / 0.005), c.get("lb", 5), c.get("hb", 20))
    if j <= i:
        raise SystemExit(f"{c['text']}: b has to come after a, inside the recording")
    on = np.where(e[i:j] > np.percentile(e[i:j], 95) * 10**-4.2)[0]  # silence before and after comes off, 25 ms stay
    i, j = max(i, i + on[0] - 5), min(j, i + on[-1] + 8)
    y = sosfiltfilt(butter(2, 70, "highpass", fs=R, output="sos"), x[i * h : j * h], axis=0)
    a, b = int(0.006 * R), int(0.03 * R)
    y[:a] *= np.sin(np.linspace(0, np.pi / 2, a))[:, None] ** 2
    y[-b:] *= np.cos(np.linspace(0, np.pi / 2, b))[:, None] ** 2
    for _ in range(4):  # up to the same loudness; a peak is turned down smoothly, not cut off
        full = np.vstack([y, np.zeros((max(0, int(0.45 * R) - len(y)), 2))])
        y *= 10 ** ((LOUD - pl.Meter(R).integrated_loudness(full)) / 20)
        p, w = np.abs(y).max(1), int(0.004 * R)
        top = np.maximum.reduceat(p, np.arange(0, len(p), w))
        top = np.maximum(top, np.maximum(np.r_[top[1:], 0], np.r_[0, top[:-1]]))
        g = np.convolve(np.pad(np.minimum(1, PEAK / np.maximum(top, 1e-9)), 2, mode="edge"), np.ones(5) / 5, "valid")
        y *= np.interp(np.arange(len(p)), np.arange(len(g)) * w + w / 2, g)[:, None]
    return np.clip(y, -0.891, 0.891)


def cut_all(spec, ids):
    import soundfile as sf

    S = json.load(open(spec, encoding="utf-8"))
    book = os.path.join(HOME, "hunt.json")
    os.makedirs(HOME, exist_ok=True)
    new = []
    for k, c in S.items():
        if ids and k not in ids:
            continue
        y = cut(c)
        out = os.path.join(HOME, k + ".flac")
        sf.write(out + ".part", y, R, format="FLAC", subtype="PCM_16")
        os.replace(out + ".part", out)
        new.append({"id": k, **{f: c.get(f, "") for f in SHOWN}, "sec": round(len(y) / R, 3)})
        print(f"{k}  {len(y) / R:.2f} s")
    # read last, so what another job listed meanwhile stays; a line cut again keeps its place
    old = json.load(open(book, encoding="utf-8")) if os.path.exists(book) else []
    again = {a["id"]: a for a in new}
    have = {a["id"] for a in old}
    J = [a for a in new if a["id"] not in have] + [again.get(a["id"], a) for a in old]
    with open(book + ".part", "w", encoding="utf-8") as f:
        json.dump(J, f, ensure_ascii=False, indent=1)
    os.replace(book + ".part", book)


def picture(f):
    """Loudness of 60 half-step bands, 80 times a second, each against its own last second."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ar", "16000", "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True)
    x = np.frombuffer(raw.stdout, "f4")
    N = 2048
    S = np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(np.pad(x, N // 2), N)[::200] * np.hanning(N), axis=1)) ** 2
    k = 110 * 2 ** (np.arange(61) / 12) * N / 16000
    lo = np.floor(k[:-1]).astype(int)
    hi = np.maximum(np.ceil(k[1:]).astype(int), lo + 1)
    C = np.pad(np.cumsum(S, 1), ((0, 0), (1, 0)))
    M = np.log(C[:, hi] - C[:, lo] + 1e-6 * S.mean() * N / 60 + 1e-9)
    M -= np.apply_along_axis(lambda c: np.convolve(c, np.ones(80) / 80, "same"), 0, M)
    return M - M.mean(1, keepdims=True)


def same(copy, sample):
    from scipy.signal import fftconvolve

    A, B0 = picture(copy), picture(sample)
    power = np.pad(np.cumsum((A**2).sum(1)), (1, 0))
    best = (-1.0, 0.0, 1.0)
    for speed in np.arange(0.96, 1.0401, 0.002):
        t = np.arange(0, len(B0) - 1, speed)
        i = t.astype(int)
        B = (B0[i] * (1 - (t - i))[:, None] + B0[i + 1] * (t - i)[:, None])[: len(A) - 1]
        c = sum(fftconvolve(A[:, j], B[::-1, j], "valid") for j in range(60))
        r = c / np.sqrt((power[len(B) :] - power[: -len(B)]) * (B**2).sum() + 1e-9)
        best = max(best, (float(r.max()), int(r.argmax()) / 80, float(speed)))
    print(f"likeness {best[0]:.2f} from {best[1]:.1f} s, speed {best[2]:.3f}. The same recording scores 0.3 or more, another song about 0.1.")


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 2 and a[0] == "cut":
        cut_all(a[1], a[2:])
    elif len(a) == 3 and a[0] == "same":
        same(a[1], a[2])
    else:
        sys.exit(__doc__)
