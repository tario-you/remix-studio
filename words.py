# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pypinyin", "zhconv"]
# ///
"""uv run -q words.py HEARD [KEY ...] [--voice=DIR] [--times=DIR] [--out=DIR] [--jobs=N] [--draft]

The words of everything sung or said in a DJ mix, on the mix's own clock: songs/_library/orig/KEY/mix-lyrics.json, so that the
page has a line on screen whenever somebody sings. lyrics.py does one song; a mix is several, each cut, looped and sped up.
HEARD is what hear.py heard in each mix's voice. For every song that songs.json says is in the mix, three ways, best first:
  its lines where they were laid by hand;
  its published sheet, laid over what is heard while that song plays (lyrics.py does the laying);
  the lines of its sheet that nobody made out, moved here from the original through the exact pieces the DJ took ("bits"), if
  most of what was made out agrees with them.
Shouts keep their words in little-voices.json and are not repeated.

What was settled by hand is in songs/_library/orig/KEY/words.json, and wins. Words no sheet has are written there by ear, never
from the speech model alone, since it makes words up:
  "add": [[a, b, line, song, lang, by ear 0/1]] and "drop": [[a, b]];
  "ear": {song: [line, ...]} for a song with no published lyric, laid like a sheet and marked h;
  "lang": {song: language} and "en": {line: what it means in English};
  "clock": {song: [speed, start]} where a sheet belongs as it stands, "fresh": [song, ...] to lay one anew, not as in songs.json;
  "also": {song: [title, ...]}, other songs with the same words; "skip": [song, ...], not sung here; "held": [[a, b], ...], where the line before goes on, by its original;
  "trust": [song, ...], whose moved lines are right though no ear makes the voice out.

Then it looks at the voice itself (DIR/KEY-voice.flac, else the mix's own vocals) and prints the seconds where somebody sings and
no line is up. --times=DIR puts each line where align.py found it. --draft writes nothing and prints every line, and what was
heard in every hole. --out=DIR writes there instead."""
import collections, difflib, multiprocessing, os, re, subprocess, sys
import numpy as np
import lyrics as Y

O = Y.L + "orig/"
flat = lambda t: "".join(Y.words(t))
title = lambda t: flat(re.sub(r"[(（\[【].*", "", t))


def loud(f):
    """Ten times a second, is anybody singing (within 26 dB of the loud moments); and the seconds where a voice sets in: up 9 dB
    within a fifth of a second, after a dip."""
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True, check=True).stdout, np.int16) / 32768
    level = lambda n: 10 * np.log10((x[: len(x) // n * n].reshape(-1, n) ** 2).mean(1) + 1e-12)
    r, d = level(800), level(160)  # 10 and 50 a second
    d = np.convolve(d, np.ones(3) / 3, "same")
    top, before = np.percentile(d, 95), np.array([d[max(0, i - 15) : i + 1].min() for i in range(len(d))])
    up = (d > top - 20) & (d - before > 9)
    return r > np.percentile(r, 95) - 26, np.flatnonzero(up[1:] & ~up[:-1]) / 50


def tongue(t):
    """What language a line is in, by its letters; what Latin letters hide, words.json says."""
    n = {k: len(re.findall(p, t)) for k, p in dict(ko="[\uac00-\ud7af]", ja="[\u3040-\u30ff]", zh="[\u3400-\u9fff]", ru="[\u0400-\u04ff]", en="[A-Za-z]+").items()}
    if n["ko"] or n["ja"] or n["ru"]:
        return max(("ko", "ja", "ru"), key=n.get)
    return "zh" if n["zh"] and n["zh"] >= n["en"] * 0.5 else "en"


HEAD = re.compile(r"[\[【(（]?\s*(intro|verse|hook|chorus|pre-?chorus|bridge|interlude|outro|drop)\s*\d*\s*[\]】)）]?\s*([(（].*[)）])?\s*[:：]?", re.I)  # a part's name, not sung


def plain(lines):
    """A sheet as it is sung: without bare numbers, and without the translation or the note somebody glued behind a line."""
    tail = re.compile(r"^([^\u3400-\u9fff]*[A-Za-z][^\u3400-\u9fff]*?)\s+([\u3400-\u9fff].*)$")
    glued = sum(bool(tail.match(t)) for _, t in lines) > 0.4 * len(lines)
    cut = lambda t: m[1] if (m := tail.match(t)) and (glued or len(m[2]) > 16) else t
    return [(a, cut(t)) for a, t in lines if not re.fullmatch(r"[\d\s.zZeE]+", t) and not HEAD.fullmatch(t.strip())]


def moved(x, sheet):
    """The timed lines of the original, each where the DJ's pieces of it lie in the mix: [(a, b, line)]."""
    T, out = [(s, t) for s, t in sheet if s is not None], []
    for b in x.get("every") or x.get("bits") or []:
        if b["part"] != "voice":
            continue
        for a, z in b["at"]:
            for (s, t), (e, _) in zip(T, T[1:] + [(1e9, "")]):
                e = min(e, s + max(1.6, 0.42 * len(Y.words(t))))
                p, q = (a + (s - b["from"]) / b["speed"], a + (e - b["from"]) / b["speed"])
                if min(q, z) - max(p, a) > 0.45 * (q - p):
                    out.append((max(p, a), min(q, z), t))
    return out


def mix(key, heard, sheets, on, hand):
    """Every line of one mix: [(a, b, line, song, by ear)], and the words heard as (a, b, word)."""
    rows = Y.read(f"{O}{key}/songs.json", [])
    w = [(a, b, y) for p in heard for a, b, t in p["chars"] for y in Y.words(t)]
    at, c = np.array([x[:2] for x in w], float).reshape(-1, 2), Y.coded([x[2] for x in w])
    free, out, near = np.ones(len(w), bool), [], []
    said_ = lambda t: [Y.sound(z)[1] for z in Y.words(t)]
    sung = lambda a, b: on[int(a * 10) : max(int(b * 10), int(a * 10) + 1)].mean() if int(a * 10) < len(on) else 0
    clear = lambda a, b: all(min(b, y) - max(a, x) < 0.35 * min(b - a, y - x) for x, y, *_ in out)

    def put(a, b, t, song, h):
        out.append((round(float(a), 2), round(float(b), 2), t, song, h))
        if len(at):
            free[(at[:, 1] > a + 0.05) & (at[:, 0] < b - 0.05)] = False

    def tails():
        """A word or two left over right behind a line, and among its last ones, are its tail."""
        for i, l in enumerate(out):
            for p, q, z in w:
                if 0 <= p - out[i][1] < 1 and q - p < 3 and Y.sound(z)[1] in said_(l[2])[-3:] and clear(p, q):
                    out[i] = (l[0], round(max(q, p + 0.3), 2), *l[2:])
                    free[(at[:, 0] >= p - 0.01) & (at[:, 1] <= q + 0.01)] = False

    for a, b, t, song, lang, h in hand.get("add", []):
        put(a, b, t, song, h)
    for a, b in hand.get("drop", []) + [z for v in Y.read(f"{O}{key}/little-voices.json", []) for z in v["at"] if worded(v["t"])]:
        if len(at):
            free[(at[:, 0] >= a - 0.1) & (at[:, 1] <= b + 0.1)] = False
    for x in rows:
        for l in (x.get("lines") or []) if x["title"] not in hand.get("fresh", []) else []:
            if clear(l["a"], l["b"]) and x["title"] not in hand.get("skip", []):
                put(l["a"], l["b"], l["t"], x["title"], l.get("h", 0))
    for x, (v, m) in ((x, hand["clock"][x["title"]]) for x in rows if x["title"] in hand.get("clock", {})):  # a sheet written for this very mix
        T = [(v * z + m, t) for z, t in min((s["lines"] for s in sheets if title(s["title"]) == title(x["title"]) and flat(s["artist"]) == flat(x["artist"])), key=lambda L: sum(len(t) for _, t in L)) if z is not None]
        for (a, t), (z, _) in zip(T, T[1:] + [(1e9, "")]):
            b = min(z, a + max(1.6, 0.42 * len(Y.words(t))))
            if clear(a, b) and sung(a, b) > 0.35:
                put(a, b, t, x["title"], 0)
    for x in rows:
        if x["title"] in hand.get("skip", []):
            continue
        name, who = title(x["title"]), [flat(p) for p in re.split(r"[/、,&]", x["artist"]) if flat(p)]
        own = [s for s in sheets if title(s["title"]) in [name, *(title(t) for t in hand.get("also", {}).get(x["title"], []))]]
        ear = hand.get("ear", {}).get(x["title"])
        if ear:
            own = [dict(lines=[(None, t) for t in ear])]
        here = free & np.any([(at[:, 0] >= a - 1.5) & (at[:, 1] <= b + 1.5) for a, b in x["at"]], axis=0) if len(at) else free
        his = lambda s: 1.15 if any(p in flat(s.get("artist", "")) for p in who) else 1
        said = set(Y.trios([z for (_, _, z), f in zip(w, here) if f]))
        like = {id(s): len(said & {g for _, t in s["lines"] for g in Y.trios(Y.words(t))}) for s in own}
        own = sorted({"|".join(t for _, t in s["lines"]): s for s in own}.values(), key=lambda s: (-like[id(s)] * his(s), -his(s)))[:5]
        if not own:
            continue
        part = np.flatnonzero(here)
        p, q = (part[0], part[-1] + 1) if len(part) else (0, 0)  # only where this song plays
        tries = [(Y.placed([t for _, t in s["lines"]], c[p:q], at[p:q], here[p:q]), s) for s in own]
        tries = [(([(b + p, a + p, z, t) for b, a, z, t in hits], v), s) for (hits, v), s in tries]
        (hits, v), s = max(tries, key=lambda y: (y[0][1] * his(y[1]), his(y[1])))
        if v >= (6 if x.get("lines") else 2):
            keep = free.copy()
            free &= here
            # a line that lies between two found ones is here if as much of it was heard, or enough of it; one word is a tail
            heard_ = lambda b, a, t: sum(z.size for z in difflib.SequenceMatcher(None, [Y.sound(q[2])[1] for q in w[a:b]], said_(t), autojunk=False).get_matching_blocks())
            hits = hits + [h for h in Y.between(hits, [t for _, t in s["lines"]], at, free) if h[0] - h[1] >= 0.6 * len(said_(h[3])) or heard_(h[0], h[1], h[3]) >= max(2, 0.34 * len(said_(h[3])))]
            free[:] = keep
            for q, p, _, t in hits:
                if clear(at[p, 0], at[q - 1, 1]):
                    put(at[p, 0], at[q - 1, 1], t, x["title"], 1 if ear else 0)
        tails()
        near += [(x, z["lines"], 1 if ear else 0) for z in own]
        # the lines nobody made out, by the original's clock: the sheet's own times, or those lyrics.json heard in the original
        main, mixed = Y.read(f"{Y.S}{key}/lyrics.json", {}), (Y.read(f"{Y.S}{key}/stems.json", {}).get("from") or "").startswith("Split from the DJ mix")
        clocks = [z["lines"] for z in own if his(z) > 1] + ([plain([(l["a"], l["t"]) for l in main.get("lines", []) if not l.get("h")])] if not mixed and main.get("sheets") and title(main["sheets"][0]["title"]) == name else [])
        lay = [[l for l in moved(x, T) if sung(*l[:2]) > 0.35] for T in clocks]
        if mixed and len(rows) == 1 and main.get("sheets") and title(main["sheets"][0]["title"]) == name:  # the page's own file is this mix, so its lines are on this clock already
            lay.append([(l["a"], l["b"], l["t"]) for l in main["lines"] if not l.get("h") and not HEAD.fullmatch(l["t"].strip()) and sung(l["a"], l["b"]) > 0.35])
        # only a clock that the lines found by ear agree with: another version's sheet has other times
        mine = [(l[0], l[2]) for l in out if l[3] == x["title"] and any(p <= l[0] <= q for y in x.get("every") or x.get("bits") or [] if y["part"] == "voice" for p, q in y["at"])]
        fit = lambda L: np.mean([any(t == u and abs(a - p) < 1.2 for a, _, t in L) for p, u in mine]) if len(mine) > 2 and x["title"] not in hand.get("trust", []) else 1
        for a, b, t in max(lay, key=lambda L: (fit(L), len(L)), default=[]) if max(map(fit, lay), default=0) >= 0.5 else []:
            if clear(a, b):
                put(a, b, t, x["title"], 0)
    # what is still bare and was heard: a DJ cuts a line anywhere, so its head or its tail is enough
    f = [i for i in range(len(w)) if free[i] and clear(at[i, 0], at[i, 1])]
    runs = [r for r in np.split(f, [i for i in range(1, len(f)) if f[i] - f[i - 1] > 1 or at[f[i], 0] - at[f[i - 1], 1] > 1.2]) if len(r) > 1]
    for r in runs:
        a, b, heard_ = at[r[0], 0], at[r[-1], 1], [Y.sound(w[i][2])[1] for i in r]
        best = (0,)
        for x, sheet, h in near:
            if not any(p - 1.5 < b and q + 1.5 > a for p, q in x["at"]):
                continue
            for _, t in sheet:
                line = [Y.sound(z)[1] for z in Y.words(t)]
                m = sum(z.size for z in difflib.SequenceMatcher(None, heard_, line, autojunk=False).get_matching_blocks())
                if m >= max(2, 0.6 * min(len(line), len(r))) and (m >= 3 or m == len(r)):
                    best = max(best, (m - 0.25 * abs(len(line) - m), t, x["title"], h), key=lambda z: z[0])
        if best[0] > 0:
            put(a, b, *best[1:])
    tails()
    loudly = [(p, q, [Y.sound(z)[1] for z in Y.words(v["t"])]) for v in Y.read(f"{O}{key}/little-voices.json", []) if worded(v["t"]) for p, q in v["at"]]
    same = lambda a, b, t: any(min(b, q) - max(a, p) > 0.5 * (b - a) and sum(z.size for z in difflib.SequenceMatcher(None, said_(t), v, autojunk=False).get_matching_blocks()) >= 0.6 * len(said_(t)) for p, q, v in loudly)
    out = [l for l in out if not same(*l[:3])]
    gone = lambda a, b: any(min(b, y) - max(a, x) > 0.5 * (b - a) for x, y in hand.get("drop", []))
    byhand = {(a, t) for a, b, t, *_ in hand.get("add", [])}
    return sorted(l for l in out if (l[0], l[2]) in byhand or not gone(l[0], l[1]) and sung(l[0], l[1]) >= 0.3), w


def held(lines, on, w, spans):
    """A line stays up while its last note is held: to where the voice stops, if no other word comes, 2.5 s at most."""
    starts = sorted([l["a"] for l in lines] + [a for a, _ in spans])
    for l in lines:
        z = min([a for a in starts if a > l["a"] + 0.05] + [p for p, _, _ in w if p > l["b"] + 0.15] + [l["b"] + 2.5, len(on) / 10])
        b = l["b"]
        while b + 0.1 <= z and on[int(b * 10) : int(b * 10) + 4].any():
            b += 0.1
        l["b"] = round(max(l["b"], min(b, z)), 2)


def worded(t):
    """Whether a shout's name is what is said, not a description of it."""
    return not re.search(r"not clear|^(Quick|Short|Soft|Fast|Slowed|Stuttered|Big, short|Cough)\b", t)


def holes(on, spans):
    """The stretches of singing with no line up: [(a, b)]. A breath, or the tail of a word, is no hole."""
    up = np.zeros(len(on), bool)
    for a, b in spans:
        up[max(0, int(a * 10) - 4) : int(b * 10) + 5] = True
    e = np.flatnonzero(np.diff(np.concatenate([[0], (on & ~up).astype(int), [0]])))
    out = []
    for a, b in zip(e[::2] / 10, e[1::2] / 10):
        if out and a - out[-1][1] < 0.5:
            out[-1][1] = b
        else:
            out.append([a, b])
    return [(a, b) for a, b in out if b - a >= 0.4]


def settled(lines, times, sets):
    """When each line starts and ends. The aligner is good but errs where a voice is chopped, so where it moves a line, the voice
    decides: the start nearer to where a voice sets in."""
    by, out = {(x["t"], round(x["a"], 1)): (x["x"], x["y"]) for x in times if x.get("x") is not None}, []
    off = lambda s: np.abs(sets - s).min(initial=9)
    for l in lines:
        a, b = l["a"], l["b"]
        x, y = by.get((l["t"], round(a, 1)), (a, b))
        fits = abs(x - a) < 1.5 and 0.4 * (b - a) < y - x < 1.6 * (b - a) + 1
        if fits and (abs(x - a) <= 0.25 or off(x) + 0.08 < off(a)):
            a, b = x, y if abs(y - b) < 1.2 else max(b, x + 0.3)
        out.append([a, b])
    for p, q, l in zip(out, out[1:], lines):  # two lines of one singer do not overlap, nor start as one
        if q[0] - p[0] < 0.3 < q[0] - l["a"]:
            p[:] = l["a"], l["b"]
        if p[1] > q[0] > p[0]:
            p[1] = q[0]
    return [(round(x, 2), round(max(y, x + 0.2), 2)) for x, y in out]


def one(k):
    """One mix, written; what it came to, as text and in numbers."""
    heard, hand = Y.read(f"{H}{k}.json", []), Y.read(f"{O}{k}/words.json", {})
    on, sets = loud(f"{V}/{k}-voice.flac" if V else f"{Y.S}{k}/vocals.flac")
    L, w = mix(k, heard, SHEETS, on, hand)
    langs, speaks, lines = {(x[0], x[2]): x[4] for x in hand.get("add", []) if x[4]}, hand.get("lang", {}), []
    for p, q, t, song, h in L:
        g = langs.get((p, t)) or speaks.get(song) or tongue(t)
        t = re.sub("著(?![名作者称述])", "着", Y.simple(t)) if g == "zh" else t
        en = hand.get("en", {}).get(t)
        lines.append({"a": p, "b": q, "t": t, "song": song, "lang": g, **({"en": en} if en and g != "en" else {}), **({"h": 1} if h else {})})
    for l, (x, y) in zip(lines, settled(lines, Y.read(f"{T}/{k}.json", []) if T else [], sets)):
        l["a"], l["b"] = x, y
    lines.sort(key=lambda l: l["a"])
    shouts = [(*z, v["t"]) for v in Y.read(f"{O}{k}/little-voices.json", []) for z in v["at"]]
    held(lines, on, w, [z[:2] for z in shouts])
    for a, b in hand.get("held", []):
        l = max((l for l in lines if l["a"] < a), key=lambda l: l["a"], default=None)
        if l and a - l["b"] < 1.5:
            l["b"] = max(l["b"], b)
    gap = holes(on, [(l["a"], l["b"]) for l in lines] + [z[:2] for z in shouts])
    lost = sorted({l["t"] for l in lines if l["lang"] != "en" and "en" not in l})
    dumb = [l for l in lines if on[int(l["a"] * 10) : int(l["b"] * 10) + 1].mean() < 0.3]  # a line where the voice is silent
    near = sorted(np.abs(sets - l["a"]).min(initial=9) for l in lines) or [0]  # how far each line starts from where a voice sets in
    n = dict(sung=round(on.sum() / 10, 1), bare=round(sum(b - a for a, b in gap), 1), lines=len(lines), ear=sum("h" in l for l in lines), shouts=len(shouts), noEnglish=len(lost), silent=len(dumb), off=round(float(near[len(near) // 2]), 2))
    show = [(l["a"], l["b"], ("h " if "h" in l else "  ") + f"[{l['song'][:8]}|{l['lang']}] {l['t']}") for l in lines] + [(x, y, "  SHOUT " + t) for x, y, t in shouts]
    show += [(x, y, "  ----- HOLE: " + " ".join(z for p, q, z in w if q > x - 0.2 and p < y + 0.2)) for x, y in gap]
    if not DRAFT:
        Y.write(f"{OUT}/{k}.json" if OUT else f"{O}{k}/mix-lyrics.json", {"lines": lines})
    told = " ".join([k, *(f"{a} {b}" for a, b in n.items()), "| holes", *(f"{a:.1f}-{b:.1f}" for a, b in gap), *(["| on silence"] if dumb else []), *(f"{l['a']:.1f}" for l in dumb)])
    return n, told, "\n".join(f"{x:7.2f} {y:7.2f} {t}" for x, y, t in sorted(show))


if __name__ == "__main__":
    a, given = [x for x in sys.argv[1:] if not x.startswith("--")], dict(x[2:].split("=", 1) for x in sys.argv if x.startswith("--") and "=" in x)
    H, V, T, OUT, DRAFT = a[0].rstrip("/") + "/", given.get("voice"), given.get("times"), given.get("out"), "--draft" in sys.argv
    keys, SHEETS, tot = a[1:] or sorted(k for k in os.listdir(O) if os.path.exists(f"{O}{k}/little-sounds.json")), [dict(s, lines=plain(s["lines"])) for s in Y.shelf()], collections.Counter()
    with multiprocessing.get_context("fork").Pool(int(given.get("jobs", 1))) as p:
        for n, told, show in p.imap(one, keys):  # as they come, in order
            tot.update({a: b for a, b in n.items() if a != "off"})
            print(*([show] if DRAFT else []), told, sep="\n", flush=True)
            if OUT:
                open(f"{OUT}/{told.split()[0]}.txt", "w").write(show)
    print(len(keys), "mixes", " ".join(f"{a} {round(b, 1)}" for a, b in tot.items()))
