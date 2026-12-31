# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = ["numpy", "scipy", "av", "soundfile"]
# ///
"""the original minus its official instrumental -> the true voice.
subtract.py --orig A --inst B --out vocals.wav
Lines the two up to a fraction of a sample (offset, drift, polarity, tone, and the level as the mix pushes the band down under
the voice), subtracts, and turns down what little stays of the band. The last line printed is JSON: {"left_db", "phase", "stem", "why", ...}. left_db is how loud the
leftover is, against the song itself, where nobody sings, before that turning down: -20 is a tenth of it. Above -15 it is not a stem, and "stem" is false.
phase tells a real instrumental from the original with its voice taken out by a splitter: see phase()."""

import argparse, json, os, sys
import numpy as np
from scipy import fft, ndimage, signal

SR = 44100
FLOOR = -15  # dB: a leftover louder than this is not a stem
SPLIT = 0.15  # phase() above this: a splitter made it, or nothing tells. Real ones read up to 0.12, splitters 0.23 to 0.85
SHARE = 0.6  # share() under this: phase() cannot be believed
PAD = 4096
BASE = SR / 4096  # Hz from one pitch to the next
BEAT = SR / 1024  # moments in a second
db = lambda x: 10 * np.log10(np.maximum(x, 1e-12))
band = lambda lo, hi: slice(int(lo / BASE), int(hi / BASE))


def load(f, sr=SR, ch=2):
    import av

    out = []
    with av.open(f) as c:
        r = av.AudioResampler("fltp", "stereo" if ch == 2 else "mono", sr)
        for x in c.decode(audio=0):
            out += [y.to_ndarray() for y in r.resample(x)]
        out += [y.to_ndarray() for y in r.resample(None)]
    x = np.concatenate(out, 1).T.astype("f4") if out else np.zeros((0, ch), "f4")
    if len(x) < sr:
        raise ValueError("no sound in " + os.path.basename(f))
    return x


def lag(a, b):
    """How many samples later b's sound is than a's, to a fraction of one, and how clearly (-1 to 1)."""
    N = fft.next_fast_len(len(a) + len(b), True)
    c = fft.irfft(fft.rfft(b, N) * np.conj(fft.rfft(a, N)), N)
    i = int(np.argmax(np.abs(c)))
    y0, y1, y2 = abs(c[i - 1]), abs(c[i]), abs(c[(i + 1) % N])
    d = 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2 - 1e-20)
    return (i if i < len(b) else i - N) + float(d), float(c[i] / (np.sqrt((a @ a) * (b @ b)) + 1e-12))


def whiten(x):
    """The same sound with every pitch as loud as the next, so that the beat of the bass does not decide the match."""
    N = fft.next_fast_len(len(x), True)
    f = fft.rfft(x, N)
    s = np.sqrt(ndimage.uniform_filter1d(f.real**2 + f.imag**2, max(3, len(f) // 400)).clip(0))
    return fft.irfft(f / (s + s.max() * 1e-4 + 1e-20), N)[: len(x)]


def moved(x, c, s, n):
    """x read at c + (1 + s) * t for each of n samples t: at places between its own samples."""
    out = np.empty((n, x.shape[1]), "f4")
    i, m = int(np.floor(c)), int(n * (1 + max(s, 0))) + 2 * PAD
    lo, hi = max(0, i - PAD), min(len(x), i - PAD + m)
    for k in range(x.shape[1]):
        y = np.zeros(m, "f4")
        if lo < hi:
            y[lo - i + PAD : hi - i + PAD] = x[lo:hi, k]
        if s:  # eight times the rate first, so that a straight line between two samples is close enough
            y = signal.resample_poly(y, 8, 1, window=("kaiser", 9.0)).astype("f4")
            out[:, k] = np.interp((np.arange(n) * (1 + s) + c - i + PAD) * 8, np.arange(len(y)), y)
        else:
            f = fft.rfft(y)
            f *= np.exp(2j * np.pi * (c - i) / m * np.arange(len(f))).astype("c8")
            out[:, k] = fft.irfft(f, m)[PAD : PAD + n]
    return out


def line(a, b, sr):
    """Where a's sound is in b: at c + (1 + s) * t, in samples. Returns c, s and {offset, ppm, match, flip}, or None when the two
    are not the same recording."""
    small = lambda x: whiten(signal.resample_poly(x.mean(1), 1, max(1, sr // 8000)).astype("f4"))
    k0 = lag(small(a), small(b))[0] * max(1, sr // 8000)
    # the place again in short windows along the song: the line through them is the offset and the drift
    sos = signal.butter(4, [150, min(9000, sr * 0.45)], "band", fs=sr, output="sos")
    ma, mb = (signal.sosfilt(sos, x.mean(1)).astype("f4") for x in (a, b))
    W, P = min(sr * 6, len(a) // 5), sr // 4
    hx, hy = np.hanning(W).astype("f4"), np.hanning(W + 2 * P).astype("f4")
    pts = []
    for t in np.linspace(0, len(ma) - W, min(40, max(5, len(ma) // (sr * 4)))).astype(int):
        s = int(t + k0) - P
        if s < 0 or s + W + 2 * P > len(mb) or ma[t : t + W].std() < 1e-4:
            continue
        k, m = lag(whiten(ma[t : t + W] * hx), whiten(mb[s : s + W + 2 * P] * hy))
        pts.append((t + W / 2, k + s - t, m))
    if len(pts) < 5:
        return None
    T, K, M = map(np.array, zip(*pts))
    best = (0, 0.0, 0.0)  # the line most windows agree on
    for i in range(len(T)):
        for j in range(i + 1, len(T)):
            s = (K[j] - K[i]) / (T[j] - T[i])
            n = ((np.abs(K - K[i] - s * (T - T[i])) < 4) * np.abs(M)).sum() if abs(s) < 0.003 else 0
            best = max(best, (n, s, K[i] - s * T[i]))
    on = np.abs(K - best[2] - best[1] * T) < 4
    if on.sum() < max(5, 0.25 * len(T)):  # one place alone proves nothing: a beat repeats
        return None
    s, c = np.polyfit(T[on], K[on], 1, w=np.abs(M[on]))
    if abs(s) * len(a) < 0.2:  # the same clock
        s, c = 0.0, np.average(K[on], weights=np.abs(M[on]))
    how = dict(offset=round(float(c) / sr, 5), ppm=round(float(s) * 1e6, 1), match=round(float(on.mean()), 2), flip=bool(np.median(M[on]) < 0))
    return float(c), float(s), how


def line_up(a, b, sr):
    """b -> b on a's clock, and the facts of line(). None when the two are not the same recording."""
    l = line(a, b, sr)
    return l and (moved(b, *l[:2], len(a)), l[2])


def stft(x, sr):  # pitch, channel, time; 93 ms at a time
    n = 4096 * sr // SR
    return signal.stft(x, sr, "hann", n, n - n // 4, axis=0, padded=True)[2]


def still(A, R):
    """The stretches where nobody sings: where the leftover R is at its lowest against the song A, two seconds or more on end."""
    ea, er = (db(ndimage.uniform_filter1d((np.abs(X[band(200, 7500)]) ** 2).sum((0, 1)), int(BEAT))) for X in (A, R))
    heard = ea > np.percentile(ea, 95) - 25
    if heard.sum() < 4 * BEAT:
        return heard, 0.0
    low = heard & (er - ea < np.percentile((er - ea)[heard], 8) + 3)
    lab, n = ndimage.label(low)
    for i, s in enumerate(ndimage.find_objects(lab)):
        if s[0].stop - s[0].start < 2 * BEAT:
            low[s[0]] &= lab[s[0]] != i + 1
    return low, float(low.sum() / BEAT)


def phase(A, B, sung):
    """Is B, a piece of the song A, real? Where the other piece is far louder a real B moves on its own, so its waves agree with
    the song's by little more than chance. A splitter cuts B out of the song, so they still agree, even after a poor copy. Read
    where B is 2 to 12 % of the song: that tells them apart best."""
    a, b = (X[band(215, 4950)][:, :, sung] for X in (A, B))
    ma, mb = np.abs(a), np.abs(b)
    on = (mb > 0.02 * ma) & (mb < 0.12 * ma) & (ma > np.percentile(ma, 70)) if ma.size else np.zeros(0, bool)
    return round(float(((a[on] * np.conj(b[on])).real / (ma[on] * mb[on])).mean()), 2) if on.sum() > 1000 else None


def share(A, B, sung):
    """How much of B, at A's level, is in A where B is under a tenth of A: about 1 for a real piece, 0.86 to 1.56. Well under that,
    B holds something that A does not, noise or other sounds, and that is also what makes phase() read a splitter's B as real."""
    k, s = band(215, 4950), lambda X: ndimage.uniform_filter(X, (7, 5))
    a, b = (X[k].mean(1) for X in (A, B))
    pa, pb = s(np.abs(a) ** 2), s(np.abs(b) ** 2)
    on = (pb < 0.1 * pa) & (pa > np.percentile(pa, 60)) & sung
    return round(float((a[on] * np.conj(b[on])).real.sum() / ((np.abs(b[on]) ** 2).sum() + 1e-20)), 2) if on.sum() > 1000 else None


def curve(ab, bb):
    """The level and tone that turn B into its part of A, from the sums of A times B and of B squared where nobody sings: a smooth
    curve over the pitches."""
    i = np.arange(len(bb))
    w = np.maximum(3, i // 12)
    lo, hi = np.maximum(0, i - w), np.minimum(len(bb), i + w + 1)
    m = lambda x: (lambda c: c[hi] - c[lo])(np.concatenate([[0], np.cumsum(x)]))
    return (m(ab) / (m(bb) + bb.max() * 1e-9 + 1e-20)).astype("c8")


def tone(A, B, low):
    A, B = A[:, :, low], B[:, :, low]
    return curve((A * np.conj(B)).sum((1, 2)), (np.abs(B) ** 2).sum((1, 2)))[:, None, None]


def ride(A, B, R):
    """How far the finished mix pushes the band B down, moment by moment, read at the pitches with the least voice in them."""
    k = band(60, 16000)
    p = np.abs(B[k]) ** 2
    w = 1 / (ndimage.uniform_filter1d(np.abs(R[k]) ** 2, 17, axis=2) + p.mean() * 1e-3)
    m = lambda x: ndimage.uniform_filter1d((x * w).sum((0, 1)), 17)
    q = m(p)
    return np.clip((m((A[k] * np.conj(B[k])).real) + q.max() * 1e-6) / (q + q.max() * 1e-6), 0.5, 1.15).astype("f4")


def hush(R, B, rho):
    """Turns down what the leftover R owes to the band B: rho is how much of B stays at each pitch where nobody sings. A voice well
    above that passes as it is. On a mix made for the test, it took the voice from 17 dB to 24 dB of the true one."""
    near = lambda X: ndimage.uniform_filter(np.abs(X) ** 2, (9, 1, 3))
    return np.clip(1 - 1.5 * rho * near(B) / (near(R) + 1e-20), 0.01, 1).astype("f4")


def compare(a, b, sr):
    """How well b, an instrumental, goes out of a, the original; b is on a's clock already. Returns the facts, the moments where
    nobody sings, and the level of b in a from moment to moment."""
    A, B = stft(a, sr), stft(b, sr)
    low = np.ones(A.shape[2], bool)
    for turn in range(3):  # the tone from where nobody sings, and where nobody sings from what is left
        H = tone(A, B, low)
        R = A - H * B
        low, sec = still(A, R)
        if sec < 2:
            return dict(stem=False, why="lines up, but never cancels"), low, None
    B *= H
    g = ride(A, B, R)
    B *= g
    R = A - B
    e = lambda X, on: (np.abs(X[band(30, 16000)][:, :, on]) ** 2).sum()
    left = round(float(db(e(R, low) / e(A, low))), 1)
    m = lambda X: db(ndimage.uniform_filter1d((np.abs(X[band(200, 5000)]) ** 2).sum((0, 1)), 9))
    sung = (m(R) - m(A) > max(-9, left + 6)) & (m(A) > np.percentile(m(A), 90) - 20)
    how = dict(left_db=left, phase=phase(A, B, sung), share=share(A, B, ~low), still_sec=round(sec, 1), sung_sec=round(float(sung.sum() / BEAT), 1), pushed=round(float(np.median(g[sung])), 2) if sung.any() else 1.0)
    if sung.sum() < 0.08 * len(sung):
        return how | dict(stem=False, why="the two are the same all through: it has the voice in it too" if left < -8 else "never cancels: another recording or a changed copy"), low, g
    if (how["phase"] or 0) > SPLIT:
        return how | dict(stem=False, why="a splitter made this instrumental, so what is left is only the splitter's voice"), low, g
    if how["share"] is not None and how["share"] < SHARE:
        return how | dict(stem=False, why="too noisy a copy, or a changed one, to tell from a splitter's"), low, g
    return how | verdict(left), low, g


verdict = lambda left: dict(stem=True, why="cancels") if left <= FLOOR else dict(stem=False, why=f"the leftover is {left:.1f} dB where nobody sings, louder than {FLOOR}: not a stem")


def check(a, b, sr):
    """The facts alone, at a low rate."""
    l = line_up(a, b, sr)
    return l[1] | compare(a, l[0], sr)[0] if l else dict(stem=False, why="does not line up: another recording")


def voice(orig, inst, out):
    """Writes the voice at full quality, 40 seconds at a time so that it stays small. The middle of the stereo and its sides are
    taken apart: a karaoke copy may have its sides swapped, or none at all, and then the voice is taken from the middle alone."""
    import soundfile as sf

    l = line(load(orig, SR // 2, 1), load(inst, SR // 2, 1), SR // 2)
    if not l:
        return dict(stem=False, why="does not line up: another recording")
    at, slope, how = l[0] * 2, l[1], l[2]
    a, b = load(orig, 16000, 1), load(inst, 16000, 1)
    facts, low, g = compare(a, moved(b, l[0] * 32000 / SR, slope, len(a)), 16000)
    how |= facts
    if not low.any() or "left_db" not in how:
        return how
    a, b = (load(f) @ np.array([[0.5, 0.5], [0.5, -0.5]], "f4") for f in (orig, inst))
    beat = 16000 / (4096 * 16000 // SR // 4)
    quiet = lambda t: low[np.minimum((t * beat).astype(int), len(low) - 1)]
    level = lambda t: np.interp(t * beat, np.arange(len(g)), g).astype("f4")
    n, size, side = 4096, 40 * SR, 2 * SR
    x = np.zeros_like(a)
    parts = []
    for c in (0, 1):

        def blocks():
            for t in range(0, len(a), size):
                s = max(0, t - side)
                part = a[s : t + size + side, c : c + 1]
                A, B = stft(part, SR), stft(moved(b[:, c : c + 1], at + (1 + slope) * s, slope, len(part)), SR)
                at_ = s / SR + np.arange(A.shape[2]) / BEAT
                yield t, s, A, B * level(at_), quiet(at_)

        ab, aa, bb = np.zeros(n // 2 + 1, "c16"), np.zeros(n // 2 + 1), np.zeros(n // 2 + 1)
        for t, s, A, B, on in blocks():
            A, B = A[:, 0, on], B[:, 0, on]
            ab += (A * np.conj(B)).sum(1)
            aa += (np.abs(A) ** 2).sum(1)
            bb += (np.abs(B) ** 2).sum(1)
        H = curve(ab, bb)
        hb = np.abs(H) ** 2 * bb
        left = np.maximum(aa + hb - 2 * (np.conj(H) * ab).real, 0)
        p = lambda q: ndimage.uniform_filter1d(q, 41)
        rho = (p(left) / (p(hb) + 1e-20))[:, None, None].astype("f4")
        top = int(np.where((p(hb) > 0.03 * p(aa)) & (p(aa) > p(aa).max() * 1e-8))[0].max(initial=0)) + 1  # where the instrumental ends, an old mp3 at 16 kHz say, the voice does too
        k = band(30, 16000)
        after = 0.0
        for t, s, A, B, on in blocks():
            B *= H[:, None, None]
            A -= B
            A *= hush(A, B, rho)
            A[top:] = 0
            after += (np.abs(A[k][:, :, on]) ** 2).sum() * size / (size + 2 * side)
            y = signal.istft(A[:, 0], SR, "hann", n, n - n // 4)[1][t - s : t - s + size]
            y = y[: len(a) - t]
            x[t : t + len(y), c] = y
        parts.append((left, aa, after, top))
    d = lambda q, w: float(db(q.sum() / (w.sum() + 1e-12)))
    (left, aa, after, top), side_ = parts
    if d((left + side_[0])[k], (aa + side_[1])[k]) > max(d(left[k], aa[k]) + 2, -20):
        how["middle_only"] = True
        x[:, 1] = 0
    else:
        left, aa, after = left + side_[0], aa + side_[1], after + side_[2]
    x = x @ np.array([[1, 1], [1, -1]], "f4")
    bands = ((60, 1000), (1000, 4000), (4000, 8000), (8000, 16000))
    how |= dict(left_db=round(d(left[k], aa[k]), 1), left_by_hz={str(f): round(d(left[band(f, z)], aa[band(f, z)])) for f, z in bands}, after_db=round(d(np.array(after), aa[k]), 1), reach_hz=int(round(top * BASE, -2)))
    if how["stem"]:
        how |= verdict(how["left_db"])
    sf.write(out, np.clip(x, -1, 32767 / 32768), SR, subtype="PCM_16")
    return how | dict(file=out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("orig", "inst", "out"):
        ap.add_argument(f"--{k}", required=True)
    p = ap.parse_args()
    how = voice(p.orig, p.inst, p.out)
    print(json.dumps(how, ensure_ascii=False))
    sys.exit(0 if how["stem"] else 1)
