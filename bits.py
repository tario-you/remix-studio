# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "pypinyin", "zhconv"]
# ///
"""bits.py [KEY ...] [--song=TITLE] [--tmp=DIR]  -> which exact pieces of each original a DJ took, for every song inside the mix KEY.
Lays the mix's voice over the original's at every speed and pitch, and follows the mix moment by moment at the likeliest ones:
which second of the original is heard now, with a price on every jump, so a loop comes out as the same piece again and again. The
speed whose path holds best wins. What is found waits in DIR; the same with --put puts it in songs/_library/orig/KEY/songs.json
as "bits" (the few worth a button) and "every" (all of them): [{from, to (seconds of the original), speed, pitch (the mix against the original), at: [[a, b] ...] (seconds of the
mix), part, t (what is sung, from --words), sure}], which real.py passes on to the page.
--gaps afterwards: names come from voices, so a song that plays on without its singer is missing there. Every stretch of the mix
that no song is marked in is laid over each song of the mix at the speed and pitch its pieces were found at; where the recording
holds as it does in its known part, "at" grows to it.
--words=HEARD last: a piece says what its own song sings there, never what the mix sings meanwhile. HEARD is a json of
{"KEY|song|piece": [what each speech model heard in the original at that piece]}. The lines of the published lyric
that sound like it are its words; a sheet that does not (some are nonsense, or another version's) is left, and the piece says what
was heard, marked "h", where two of them heard the same, else nothing."""

import collections, difflib, json, os, re, subprocess, sys
import numpy as np

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
O = S + "_library/orig/"
SR, HOP, WIN, PER, BINS = 16000, 320, 2048, 24, 120  # a row every 20 ms, 24 bins an octave, five octaves up from 110 Hz
FPS = SR / HOP
HOLDS = {"voice": 0.12, "music": 0.3}  # the best of 28 wrong songs held at 0.084; a tune repeats itself, so it has to hold better
SAME, HEARD = 0.7, 0.77  # like(): the same words, as sung and as written, and as two models heard them
GOES_ON = 0.1  # at a speed and pitch already proven; wrong songs reach 0.09 there


def sound(f, a=0, b=None):
    cut = ["-ss", str(a)] + (["-t", str(b - a)] if b else [])
    read = lambda *way: subprocess.run(["ffmpeg", "-v", "error", *way, "-map", "0:a:0", "-ar", str(SR), "-ac", "1", "-f", "f32le", "-"], capture_output=True).stdout
    x = read(*cut, "-i", f) or read("-i", f, *cut)  # no jumping into a flac that is silent for long: then it is read from the start
    return np.frombuffer(x, "f4")


def look(x):
    """what is heard, row by row, and how loud: harmonics and vowels, whatever the volume"""
    x = np.pad(x, WIN // 2)
    n = max(1, (len(x) - WIN) // HOP + 1)
    w = np.hanning(WIN).astype("f4")
    M = np.concatenate([np.abs(np.fft.rfft(np.stack([x[i * HOP : i * HOP + WIN] for i in range(a, min(n, a + 2000))]) * w)).astype("f4") for a in range(0, n, 2000)])
    f = 110 * 2 ** (np.arange(BINS) / PER) * WIN / SR
    i = f.astype(int)
    F = M[:, i] * (1 - (f - i)) + M[:, i + 1] * (f - i)
    loud = np.sqrt((F**2).mean(1))
    F = np.log1p(F / (np.percentile(loud, 95) + 1e-9) * 30)
    F = F - F.mean(1, keepdims=True)
    k = np.ones(PER + 1) / (PER + 1)
    F = F - 0.7 * np.apply_along_axis(lambda r: np.convolve(r, k, "same"), 1, F)
    F = F / (np.linalg.norm(F, axis=1, keepdims=True) + 1e-6)
    return F.astype("f4"), loud / (np.percentile(loud, 95) + 1e-9)


def scaled(F, L, speed):
    """the original as it goes by at another speed"""
    p = np.arange(0, len(F) - 1, speed)
    i = np.minimum(p.astype(int), len(F) - 2)
    r = (p - i)[:, None].astype("f4")
    return F[i] * (1 - r) + F[i + 1] * r, L[i]


def moved(F, half):
    """half: how many half semitones up"""
    G = np.zeros_like(F)
    if half >= 0:
        G[:, half:] = F[:, : BINS - half]
    else:
        G[:, :half] = F[:, -half:]
    return G


def on_a_line(F, L, a, b, Z):
    """How much of a piece (seconds a to b of F) runs on one straight line through the recording Z, at its best speed and pitch:
    about 1 where the same thing is sung or played, 0.1 to 0.5 by chance, however alike two songs sound."""
    i, j, best = int(a * 50), int(b * 50), (0,)
    for s in np.arange(0.88, 1.13, 0.02):
        m = int(round((j - i) * s))
        at = np.linspace(0, j - i - 1, m).round().astype(int)
        if len(Z) - m < 2:
            continue
        w = (np.clip(L[i:j], 0, 1) ** 0.5 + 1e-3)[at]
        for p in range(-7, 8):
            T = Z @ (moved(F[i:j][at], p) * (w / w.sum())[:, None]).T
            fit = np.lib.stride_tricks.as_strided(T, (len(Z) - m, m), (T.strides[0], sum(T.strides))).sum(1)
            best = max(best, (float(fit.max()), int(fit.argmax()), float(s), p))
    if len(best) < 2:
        return 0.0
    (_, q0, s, p), off = best, []
    for c in range(i + 6, j - 5, 3):
        X = moved(F[np.linspace(c - 6, c + 6, int(round(12 * s)) + 1).round().astype(int)], p)
        near = [(float((Z[q : q + len(X)] * X).sum()), d) for d in range(-8, 9) if 0 <= (q := int(round(q0 + (c - 6 - i) * s + d))) <= len(Z) - len(X)]
        off += [max(near)[1]] if near else []
    return float((np.abs(np.array(off) - np.median(off)) <= 1).mean()) if off else 0.0


def same_song(x, y, n=8):
    """Is y the song x, sung again perhaps? Two recordings of one song share whole pieces; another song under the same title has none."""
    (F, L), (Z, _) = look(x), look(y)
    return sum(on_a_line(F, L, a, a + 3, Z) >= 0.8 for a in np.linspace(0.2, 0.85, n) * len(F) / 50) >= 2


def tempo(m, ml, o, ol, speeds, halves, n):
    """(score, speed, half semitones) at which windows of the mix agree best with some place in the original"""
    w = int(2.4 * FPS)
    c = np.convolve(ml > 0.12, np.ones(w), "valid") if len(m) > w else np.ones(1)
    at = []
    for i in np.argsort(-c):
        if all(abs(i - j) > w * 0.6 for j in at):
            at.append(int(i))
        if len(at) == n:
            break
    W = [m[i : i + w] * np.minimum(1, ml[i : i + w] / 0.3)[:, None] for i in at]
    out = []
    for s in speeds:
        g, gl = scaled(o * np.minimum(1, ol / 0.3)[:, None], ol, s)
        if len(g) <= w:
            continue
        N = 1 << int(np.ceil(np.log2(len(g) + w)))
        G = np.fft.rfft(g, N, axis=0)
        e = np.concatenate([[0], np.cumsum((g**2).sum(1))])
        e = np.sqrt(e[w:] - e[:-w]) + 0.35 * np.sqrt(w)
        Q = [np.conj(np.fft.rfft(x, N, axis=0)) for x in W]
        for h in halves:  # the original moved up by h
            a, b = (slice(h, BINS), slice(0, BINS - h)) if h >= 0 else (slice(0, BINS + h), slice(-h, BINS))
            t = [np.fft.irfft((q[:, a] * G[:, b]).sum(1), N)[: len(e)] / e / (np.linalg.norm(x[:, a]) + 0.2 * np.sqrt(w)) for q, x in zip(Q, W)]
            out.append((float(np.mean(sorted((float(c.max()) for c in t), reverse=True)[: max(1, len(t) * 2 // 3)])), float(s), h))
    return sorted(out, reverse=True)


def follow(m, ml, o, ol, speed, half, jump=9.0, base=0.32):
    """for each row of the mix the row of the original (at the mix's speed) that is heard, or -1; and how well each agrees"""
    g, gl = scaled(moved(o, half), ol, speed)
    e = m @ g.T  # rows of the mix by rows of the original
    e *= np.minimum(1, ml / 0.25)[:, None]
    e = e - base * np.minimum(1, ml / 0.25)[:, None] - 0.15 * (np.minimum(1, gl / 0.3)[None, :] - np.minimum(1, ml / 0.3)[:, None]) ** 2
    T, K = e.shape
    best = np.zeros(K, "f4")
    none, back, hop = 0.0, np.zeros((T, K), "bool"), np.zeros(T, "i4")
    src = np.zeros(T, "bool")  # into "not here" from the best place
    for t in range(T):
        go = np.empty(K, "f4")
        go[0], go[1:] = -1e9, best[:-1]  # the next moment of the same piece
        top = int(best.argmax())
        jumped = max(float(best[top]), none) - jump * (1 if best[top] >= none else 0.5)
        hop[t] = top if best[top] >= none else -1
        back[t] = go < jumped
        new = np.maximum(go, jumped) + e[t]
        src[t] = best[top] - jump * 0.5 > none
        none = max(none, float(best[top]) - jump * 0.5)
        best = new
    gain = max(float(best.max()), none)
    path, k = np.full(T, -1), int(best.argmax()) if best.max() > none else -1
    for t in range(T - 1, -1, -1):
        path[t] = k
        if k >= 0:
            k = int(hop[t]) if back[t, k] else k - 1
        elif src[t]:
            k = int(hop[t]) if hop[t] >= 0 else int(-1)
    fit = np.array([float(m[t] @ g[k]) if k >= 0 else 0 for t, k in enumerate(path)])
    return path, fit, gain


def pieces(path, fit, ml, speed, a0):
    """runs of the path: [mix from, mix to, original from, original to, how sure]"""
    out, t = [], 0
    while t < len(path):
        if path[t] < 0:
            t += 1
            continue
        u = t
        while u + 1 < len(path) and path[u + 1] == path[u] + 1:
            u += 1
        on = ml[t : u + 1] > 0.12
        if on.sum() * 1 / FPS > 0.25:
            lo, hi = t + int(on.argmax()), u - int(on[::-1].argmax())
            out.append([a0 + lo / FPS, a0 + (hi + 1) / FPS, path[lo] * speed / FPS, (path[hi] + 1) * speed / FPS, float(fit[t : u + 1][on].mean())])
        t = u + 1
    return out


def align(mix, orig, spans, log=print, also=()):
    """(speed, pitch, how well it holds, pieces). How well: what the whole path earns a voiced moment, jumps paid; crumbs earn little"""
    o, ol = look(sound(orig))
    M = [(a, *look(sound(mix, a, b))) for a, b in spans]
    long = max(M, key=lambda x: (x[2] > 0.12).sum())
    n = min(5, 2 + len(long[1]) // 1000)
    tried, best = [], None
    N = max(50, sum((ml[:1500] > 0.12).sum() for _, _, ml in M[:2]))

    def holds(s, h):
        return sum(follow(m[:1500], ml[:1500], o, ol, s, h)[2] for _, m, ml in M[:2]) / N

    for score, s, h in [(9, *a) for a in also] + tempo(long[1], long[2], o, ol, np.arange(0.64, 1.72, 0.03), range(-15, 16), n):
        if any(abs(s - q) < 0.05 and abs(h - w) < 2 for q, w in tried):
            continue
        tried.append((s, h))
        _, s, h = tempo(long[1], long[2], o, ol, np.arange(s - 0.03, s + 0.0301, 0.005), range(max(-16, h - 1), min(16, h + 1) + 1), n)[0]
        q = holds(s, h)
        log(f"   speed {s:.3f} pitch {h / 2:+} score {score:.2f} holds {q:.3f}")
        if best is None or q > best[0]:
            best = q, s, h
        if len(tried) == 6 + len(also) or q > 0.25:
            break
    # a window of 2.4 s bears a speed that is a little off; the whole path does not
    for d, up in ((0.02, 0), (0, 1), (0.01, 0), (0.005, 0), (0, 1)):
        for way in (1, -1):
            while best[0] > 0.02 and abs(best[2] + way * up) < 17:
                q = holds(best[1] + way * d, best[2] + way * up)
                if q <= best[0]:
                    break
                best = q, best[1] + way * d, best[2] + way * up
    q, s, h = best
    log(f"   best: speed {s:.3f} pitch {h / 2:+} holds {q:.3f}")
    out, gain, voiced = [], 0, 0
    for a, m, ml in M:
        path, fit, g = follow(m, ml, o, ol, s, h)
        # a chorus sung twice in the original is there twice, and the path hops between them: with a higher price on a jump
        # it stays in one, and that is better wherever it explains the mix nearly as well
        far = follow(m, ml, o, ol, s, h, jump=36.0)
        well = lambda f: ((f - 0.32) * (ml > 0.12) * (f != 0)).sum()
        if well(far[1]) > 0.88 * well(fit):
            path, fit = far[:2]
        out += pieces(path, fit, ml, s, a)
        gain, voiced = gain + g, voiced + (ml > 0.12).sum()
    return s, h / 2, gain / max(50, voiced), out


def fits(m, ml, g):
    on = ml > 0.12
    return float((m * g).sum(1)[on].mean()) if on.any() and len(g) == len(m) else 0.0


def bits(mix, orig, spans, part, log=lambda *x: None, also=()):
    """the pieces of orig heard in the mix, each once, with every place it is heard"""
    speed, pitch, score, P = align(mix, orig, spans, log, also)
    o, ol = look(sound(orig))
    g = scaled(moved(o, round(pitch * 2)), ol, speed)[0]
    row = lambda x: int(round(x * FPS / speed))
    # small slips of a long run are one run
    R = []
    for p in P:
        q = R and R[-1]
        if q and p[0] - q[1] < 1.5 and abs((p[2] - q[3]) - (p[0] - q[1]) * speed) < 0.2:
            n, w = q[1] - q[0], p[1] - p[0]
            R[-1] = [q[0], p[1], q[2], p[3], (q[4] * n + p[4] * w) / (n + w)]
        else:
            R.append(list(p))
    R = [p for p in R if (p[1] - p[0]) * FPS * (p[4] - 0.32) > 16]  # less than that a wrong song gives too
    # a chorus is often the same recording twice: heard as well in a place already taken, it is that place
    own = {a: look(sound(mix, a, b)) for a, b in spans}
    R.sort(key=lambda p: p[0] - p[1])
    out = []
    for p in R:
        a0 = max(a for a in own if a <= p[0] + 0.1)
        m, ml = (x[int(round((p[0] - a0) * FPS)) : int(round((p[1] - a0) * FPS))] for x in own[a0])
        for b in out:
            # where in that place it would be: the same words, so within it
            best = max(((fits(m, ml, g[k : k + len(m)]), k) for k in range(max(0, row(b["from"]) - 6), max(1, row(b["to"]) - len(m) + 8))), default=(0, 0))
            if best[0] > p[4] - 0.05:
                b["at"].append([p[0], p[1]])
                b["w"].append((p[4], p[1] - p[0]))
                break
        else:
            out.append(dict({"from": p[2], "to": p[3]}, speed=speed, pitch=pitch, at=[[p[0], p[1]]], part=part, w=[(p[4], p[1] - p[0])]))
    for b in out:
        b["at"].sort()
        # heard again straight after itself: the piece ends exactly where it starts over
        again = [y[0] - x[0] for x, y in zip(b["at"], b["at"][1:]) if abs(y[0] - x[1]) < 0.25 and abs((x[1] - x[0]) - (b["to"] - b["from"]) / speed) < 0.3]
        if again:
            b["to"] = b["from"] + float(np.median(again)) * speed
        w = b.pop("w")
        b["sure"] = round(sum(f * s for f, s in w) / sum(s for _, s in w), 2)
        b["from"], b["to"] = round(b["from"], 2), round(b["to"], 2)
        b["at"] = [[round(x, 2), round(y, 2)] for x, y in b["at"]]
        b["speed"] = round(b["speed"], 3)
    return sorted(out, key=lambda b: b["at"][0][0]), score


def main_ones(B, most=6):
    """the pieces worth a button: nearly the same one twice is one, and the few that are heard the longest"""
    out = []
    for q in sorted(B, key=lambda q: q["from"] - q["to"]):
        for w in out:
            if min(q["to"], w["to"]) - max(q["from"], w["from"]) > 0.7 * (q["to"] - q["from"]):
                w["at"] = sorted(w["at"] + q["at"])
                break
        else:
            out.append(q | {"at": list(q["at"])})
    out = sorted(out, key=lambda q: -sum(b - a for a, b in q["at"]))[:most]
    return sorted(out, key=lambda q: q["at"][0][0])


def flat(t):
    from lyrics import sound, words as split

    return " ".join(re.sub(r"(.)\1", r"\1", sound(w)[1].replace("'", "")) for w in split(t or ""))


def like(a, b):
    """how alike two texts sound, 0 to 1. Right words were at 0.79 or more, a wrong sheet's at 0.62 or less"""
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return 2 * sum(x.size for x in m if x.size > 1) / max(1, len(a) + len(b))


def inside(a, b):
    """how much of a is in b: a label says a line once that is sung again and again"""
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return sum(x.size for x in m if x.size > 1) / max(1, len(a)) if len(a) > 9 else 0


def said(title, heard, sheets, old=None):
    """the words of a piece: (text, whether only by ear). What it says already stays where the voice bears it out as well as any sheet"""
    from lyrics import words as split

    name = lambda t: "".join(split(re.sub(r"[(（\[【].*", "", t or "")))
    ears, best = [flat(h) for h in heard if flat(h)], (0, None)
    if not ears:
        return None, 0
    three = lambda t: collections.Counter(t[i : i + 3] for i in range(len(t) - 2))
    sung, seen, L = [three(e) for e in ears], set(), []
    for s in sheets:
        F = [flat(t) for _, t in s["lines"]] if name(title) and name(s["title"]) == name(title) else []
        if not F or tuple(F) in seen:
            continue
        seen.add(tuple(F))
        n = [three(f + " ") for f in F]
        ends = [i for i, c in enumerate(n) if any((c & e).total() >= 0.4 * c.total() for e in sung)]  # it begins and ends with a line that is heard
        for a in ends:
            c = collections.Counter()
            for b in range(a, len(F)):
                c += n[b]
                if b in ends:
                    L.append((max(2 * (c & e).total() / (c.total() + e.total()) for e in sung), a, -b, s, F))
    for _, a, b, s, F in sorted(L, key=lambda x: x[:3], reverse=True)[:16]:  # the likeliest by their sounds, then in order
        v = max(like(" ".join(F[a : 1 - b]), e) for e in ears)
        if v > best[0] + 0.005:
            best = v, [t for _, t in s["lines"][a : 1 - b]]
    if old and (max(like(flat(old), e) for e in ears) >= max(SAME, best[0] - 0.02) or best[0] < SAME and max(inside(flat(old), e) for e in ears) > 0.9):
        return old, 0
    if best[0] >= SAME:
        return " / ".join(list(dict.fromkeys(t.strip() for t in best[1]))[:8]), 0  # how it begins is enough of a long one
    # no sheet fits, so what two of them heard, if it is more than a word or two: the one most like the rest
    alike = [max([like(a, b) for j, b in enumerate(ears) if j != i], default=0) if len(a) > 9 else 0 for i, a in enumerate(ears)]
    if max(alike) >= HEARD:
        t = [h for h in heard if flat(h)][alike.index(max(alike))]
        return " / ".join(dict.fromkeys(x.strip(" ,，") for x in re.split(r"[.!?。！？]+", t) if x.strip(" ,，"))), 1
    return None, 0


def reword(k, H, sheets):
    f = f"{O}{k}/songs.json"
    J = read(f)
    for i, x in enumerate(J):
        for n, q in enumerate(x.get("bits") or []):
            if f"{k}|{i}|{n}" not in H:
                continue
            old = q.pop("t", None)
            t, h = said(x["title"], H[f"{k}|{i}|{n}"], sheets, None if q.pop("h", None) else old)
            q |= ({"t": t} if t else {}) | ({"h": 1} if h else {})
            if t != old:
                print(k, x["title"], q["from"], "|", old, "->", "(by ear)" if h else "", t, flush=True)
    json.dump(J, open(f + ".part", "w"), ensure_ascii=False, indent=1)
    os.replace(f + ".part", f)


def put(k, T):
    """what was found, into songs.json"""
    f = f"{O}{k}/songs.json"
    got, J = read(f"{T}/{k}.json"), read(f)
    for x in J:
        b = got.get(f"{x['title']}|{x['artist']}")
        if b is None:
            continue
        for n in ("bits", "every"):
            x.pop(n, None)
        if b:
            x["bits"], x["every"] = main_ones(b), b  # the page shows the few that count, words.py lays the lines by all of them
    json.dump(J, open(f + ".part", "w"), ensure_ascii=False, indent=1)
    os.replace(f + ".part", f)
    print(k, [len(x.get("bits", [])) for x in J], flush=True)


def read(f, no=None):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return no


def mixfiles(k, T):
    """the mix's voice, and its music without the voice"""
    d = f"{S}{k}/"
    n = lambda s: d + s + (".flac" if os.path.exists(d + s + ".flac") else ".pcm")
    raw = lambda f: ["-f", "s16le", "-ar", "44100", "-ac", "2", "-i", f] if f.endswith(".pcm") else ["-i", f]
    v, m = f"{T}/{k}-voice.flac", f"{T}/{k}-music.flac"
    if not os.path.exists(m):
        subprocess.run(["ffmpeg", "-v", "error", "-y", *raw(n("vocals")), "-ar", "16000", "-ac", "1", v], check=True)
        P = [n(s) for s in ("piano", "guitar", "other", "bass") if os.path.exists(n(s))]
        subprocess.run(["ffmpeg", "-v", "error", "-y", *sum((raw(f) for f in P), []), "-filter_complex", f"amix=inputs={len(P)}:normalize=0", "-ar", "16000", "-ac", "1", m], check=True)
    return v, m


def hold(m, ml, o, ol, speed, half):
    """how well a recording holds at a known speed and pitch, and the stretches of the mix it is in"""
    path, fit, gain = follow(m, ml, o, ol, speed, half)
    return gain / max(50, (ml > 0.12).sum()), pieces(path, fit, ml, speed, 0)


def gaps(k, T):
    """songs of the mix that go on where nothing is marked"""
    f = f"{O}{k}/songs.json"
    J, st = read(f), read(f"{S}{k}/stems.json", {})
    v, m = mixfiles(k, T)
    long = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v], capture_output=True, text=True).stdout)
    holes, p = [], 0
    for a, b in sorted(a for x in J for a in x["at"]) + [(long, long)]:
        if a - p >= 3:
            holes.append((p, a))
        p = max(p, b)
    fit = {}  # (stretch, part) -> the song that holds best there
    for x in st["songs"] if holes else []:
        y = next((y for y in J if y["title"] == x["title"] and y.get("bits")), None)
        F = {("voice" if s["voice"] else "music"): f"{S}{k}/{s['file']}" for s in reversed(x["stems"]) if s["voice"] or s["name"] in ("Music", "Instrumental")}
        for part, src in (("voice", v), ("music", m)) if y else ():
            if part not in F:
                continue
            how = y["bits"][0]["speed"], round(y["bits"][0]["pitch"] * 2)
            o = look(sound(F[part]))
            a, b = max(y["at"], key=lambda a: a[1] - a[0])
            known = hold(*look(sound(src, a, min(b, a + 30))), *o, *how)[0]
            for a, b in holes:
                q, P = hold(*look(sound(src, a, b)), *o, *how)
                P = [p for p in P if p[1] - p[0] > 1.5]
                if P and q >= max(GOES_ON, 0.6 * known, fit.get((a, part), [0])[0]):
                    lo, hi = a + P[0][0], a + P[-1][1]
                    fit[a, part] = q, x["title"], [a if lo - a < 2 else round(lo, 1), b if b - hi < 2 else round(hi, 1)], known
    new = {}
    for (_, part), (q, title, at, known) in sorted(fit.items()):
        new.setdefault(title, []).append(at)
        print(f"{k} | {title} | {part} goes on {at[0]:.0f}-{at[1]:.0f}: holds {q:.3f}, {known:.3f} in its known part", flush=True)
    for y in J:
        at = []
        for a, b in sorted(y["at"] + new.get(y["title"], [])):
            if at and a <= at[-1][1] + 0.5:
                at[-1][1] = max(at[-1][1], b)
            else:
                at.append([a, b])
        y["at"] = at
    if new:
        json.dump(J, open(f + ".part", "w"), ensure_ascii=False, indent=1)
        os.replace(f + ".part", f)


def main(k, T, only=None):
    st = read(f"{S}{k}/stems.json", {})
    own = (st.get("from") or "").startswith("Split from the DJ mix")
    dj = f"{S}{k}/tracks/voice.flac"  # a page that opens its song's original has the DJ's own voice among its tracks
    if not own and not os.path.exists(f"{T}/{k}-music.flac") and not os.path.exists(dj):
        return print(k, "opens an original: split its mix into", f"{T}/{k}-voice.flac and -music.flac first", flush=True)
    v, m = (dj, None) if not own and os.path.exists(dj) else mixfiles(k, T)
    also = read(f"{T}/also.json", {})  # speeds and pitches (in half semitones) somebody else measured, tried too: {"KEY|title": [[1.27, 2]]}
    got = {}
    for x in st["songs"]:
        if only and x["title"] != only:
            continue
        F = {("voice" if s["voice"] else "music"): f"{S}{k}/{s['file']}" for s in reversed(x["stems"]) if s["voice"] or s["name"] in ("Music", "Instrumental")}
        if not own and x["title"] in (st.get("from") or "") and os.path.exists(f"{S}{k}/vocals.flac"):  # the page's own layers are that original
            F.setdefault("voice", f"{S}{k}/vocals.flac")
        best = []
        for part, src in (("voice", v), ("music", m)):
            if src and part in F and not (part == "music" and best):
                try:
                    b, score = bits(src, F[part], [tuple(a) for a in x["at"]], part, lambda s: print(k, x["title"], part, s, flush=True), also.get(f"{k}|{x['title']}", ()))
                except Exception as e:
                    print(k, x["title"], part, "FAILED", repr(e)[:120], flush=True)
                    continue
                heard = sum(z - a for q in b for a, z in q["at"])
                print(f"{k} | {x['title']} | {part} HOLDS {score:.3f} | {heard:.0f} s of {sum(z - a for a, z in x['at']):.0f}", flush=True)
                for q in b:
                    print("     ", {a: c for a, c in q.items() if a != "at"}, "x", len(q["at"]), q["at"][:5], flush=True)
                best = b if score >= HOLDS[part] else []
        got[f"{x['title']}|{x['artist']}"] = best
    json.dump(got, open(f"{T}/{k}.json", "w"), ensure_ascii=False)


if __name__ == "__main__":
    A = [a for a in sys.argv[1:] if a[0] != "-"]
    T = next((a[6:] for a in sys.argv if a.startswith("--tmp=")), "/tmp/bits")
    os.makedirs(T, exist_ok=True)
    only = next((a[7:] for a in sys.argv if a.startswith("--song=")), None)
    H = next((json.load(open(a[8:])) for a in sys.argv if a.startswith("--words=")), None)
    if H is not None:
        from lyrics import shelf

        sheets = shelf()
    for k in A or sorted(d for d in os.listdir(O) if os.path.exists(f"{O}{d}/songs.json")):
        reword(k, H, sheets) if H is not None else put(k, T) if "--put" in sys.argv else gaps(k, T) if "--gaps" in sys.argv else main(k, T, only)
