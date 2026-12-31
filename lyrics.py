# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pypinyin", "zhconv"]
# ///
"""uv run -q lyrics.py HEARD [KEY ...] [--ask]

Every song's lyrics, line by line, with the second each line is sung: songs/KEY/lyrics.json. HEARD is the folder hear.py
filled: what a speech model heard in each voice, character by character. A speech model mishears singing, so what it heard is
only used to find the published lyric and the times. The sheet is picked by what is sung, not by the song's name, so a medley
gets the sheets of all its songs. A DJ repeats, cuts and slows lines: each line of a sheet is looked for everywhere in the song.
What no sheet has stays as it was heard, and is marked (h). Where nobody sings clearly a model makes words up, other ones each time, so
songs/_library/again.json has what was heard when those places were listened to again, {KEY: [[from, to, [text ...]]]}, and what
was not heard again is left out.
--ask then looks for the sheets that are still missing on NetEase and lrclib, by the song's name and by the words heard, and
does it again; --find only looks. --jobs=N shares the work among N processors."""
import bisect, collections, difflib, functools, html, json, multiprocessing, os, re, sqlite3, subprocess, sys, time, urllib.parse, urllib.request
import numpy as np, zhconv
from pypinyin import lazy_pinyin

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
L = S + "_library/"
KEPT = L + "sheets.json"  # sheets asked for here
HAN = "\u3400-\u9fff"
WORD = re.compile(rf"[{HAN}]|[\u3040-\u30ff]|[\uac00-\ud7af]|[a-z0-9à-ÿ]+(?:'[a-z]+)?")
NOTICE = r"^.{0,14}[:：]|未经|著作权|许可|QQ音乐|酷狗|纯音乐|没有填词|无歌词|正版授权|版权|^【.*】$|^[^\n]{1,60} - [^\n]{1,60}$|^(end|music|solo|rap)$"
simple = lambda t: zhconv.convert(t, "zh-cn")
sounds = {}


def sound(w):
    """A word as it sounds, and roughly: singing blurs zh and z, n and l, ing and in."""
    if w not in sounds:
        p = lazy_pinyin(w)[0] if re.match(f"[{HAN}]", w) else w
        q = re.sub(r"^([zcs])h", r"\1", p)
        sounds[w] = p, re.sub(r"ng$", "n", re.sub(r"^n(?=[aeiouv])", "l", re.sub(r"^h(?=u)", "f", q))) if p != w else p
    return sounds[w]


words = lambda t: WORD.findall(simple(t).lower().replace("’", "'"))
num = collections.defaultdict(lambda: len(num))


def coded(ws):
    return np.array([[num[w], num["~" + sound(w)[0]], num["≈" + sound(w)[1]]] for w in ws], int).reshape(-1, 3)


def sheet(t):
    """The sung lines of a lyric, in order, with their own times where it has them."""
    out = []
    for l in html.unescape(t or "").replace("\ufeff", "").split("\n"):
        at = re.findall(r"\[(\d+):(\d+(?:[.:]\d+)?)\]", l)
        x = re.sub(r"\[[^\]]*\]|<[^>]*>", "", l).strip()
        if x and not re.search(NOTICE, x, re.I) and words(x):
            out += [(int(m) * 60 + float(s.replace(":", ".")), x) for m, s in at] or [(None, x)]
    return [x for x in sorted(out, key=lambda x: x[0] or 0)]


def shelf():
    """Every lyric the studio has read so far: [{title, artist, lines}]."""
    db, names, out = sqlite3.connect(f"file:{L}origin.db?mode=ro", uri=True), {}, []
    for k, v in db.execute("select k, v from kept where k glob 'ne[01]:*' or k glob 'kg:*' or k glob 'll:*' or k glob 'by:*'"):
        for x in json.loads(v) or []:
            names.setdefault((x["at"], str(x["id"])), (x["title"], x["artist"], bool(x.get("cover")), x.get("love") or 0))
    for k, v in db.execute("select k, v from kept where k glob 'ly:*' or k glob 'qq:*'"):
        t = json.loads(v)
        if not isinstance(t, str) or len(t) < 60:
            continue
        kind, a, b = (k.split(":", 2) + [""])[:3]
        if kind == "qq":
            a, b = k[3:].partition("|")[::2]
            title, artist, cover, love = a, b.replace("\n", "/"), True, 0
        else:
            title, artist, cover, love = names.get((a, b), ("", "", True, 0))
        out.append(dict(title=title, artist=artist, cover=cover, love=love, lines=sheet(t)))
    for x in read(KEPT, {"sheets": []})["sheets"]:
        out.append(dict(title=x["title"], artist=x["artist"], cover=False, love=0, lines=sheet(x["lyric"])))
    return [x for x in out if len(x["lines"]) > 2]


def read(f, no):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return no


def write(f, x):
    with open(f + ".part", "w") as o:
        json.dump(x, o, ensure_ascii=False, separators=(",", ":"))
    os.replace(f + ".part", f)


def trios(ws):
    s = [sound(w)[1] for w in ws]
    return [tuple(s[i : i + 3]) for i in range(len(s) - 2)]


def found(q, c, at):
    """Everywhere a line (coded q) is sung in the song (coded c, its words' times at): [(first word, last word, how badly)]."""
    m, n = len(q), len(c)
    if m < 2 or not n:
        return []
    idx, D = np.arange(n + 1) * 0.8, np.zeros((m + 1, n + 1))
    for i in range(m):
        same = np.where(c[:, 0] == q[i, 0], 0, np.where(c[:, 1] == q[i, 1], 0.1, np.where(c[:, 2] == q[i, 2], 0.25, 1)))
        r = D[i] + 1
        r[1:] = np.minimum(r[1:], D[i, :-1] + same)
        D[i + 1] = np.minimum.accumulate(r - idx) + idx
    most = (0.44 if m > 6 else 0.36 if m > 4 else 0.22 if m > 2 else 0.05) * m
    out, e = [], D[m]
    for j in np.flatnonzero(e <= most):
        if e[j] > e[max(0, j - 2) : j + 3].min() or j and e[j] == e[j - 1]:
            continue
        i, k = m, j
        while i and k:  # back to where the line begins
            same = 0 if c[k - 1, 0] == q[i - 1, 0] else 0.1 if c[k - 1, 1] == q[i - 1, 1] else 0.25 if c[k - 1, 2] == q[i - 1, 2] else 1
            if abs(D[i, k] - D[i - 1, k - 1] - same) < 1e-6:
                i, k = i - 1, k - 1
            elif abs(D[i, k] - D[i - 1, k] - 1) < 1e-6:
                i -= 1
            else:
                k -= 1
        a, b = at[k : j, 0], at[k : j, 1]
        if j - k >= max(2, m * 0.5) and (a[1:] - b[:-1]).max(initial=0) < 3.5 and b[-1] - a[0] < 1.3 * m + 4:
            out.append((int(k), int(j), float(e[j])))
    return out


def placed(lines, c, at, free):
    """The lines of one sheet laid over the free parts of the song so that the most is covered and nothing overlaps."""
    hits, seen = [], set()
    for t in lines:
        k = " ".join(words(t))
        if k in seen:
            continue
        seen.add(k)
        q = coded(words(t))
        hits += [(b, a, len(q) - 1.6 * bad, t) for a, b, bad in found(q, c, at) if free[a:b].all()]
    hits = sorted(h for h in hits if h[2] > 0)
    ends, best = [h[0] for h in hits], [(0, None, None)]
    for i, (b, a, v, t) in enumerate(hits):
        j = bisect.bisect_right(ends, a, 0, i)
        best.append(max(best[i], (best[j][0] + v, i, j), key=lambda x: x[0]))
    out, i = [], len(hits)
    while i and best[i][1] is not None:
        _, h, j = best[i]
        out.append(hits[h])
        i = j
    return out[::-1], best[-1][0]


def between(hits, lines, at, free):
    """Two lines of the sheet were found and the ones between them were not, but something is sung there: it is those lines,
    misheard. They share what was heard by their length."""
    order, out = [" ".join(words(t)) for t in lines], []
    for (b0, _, _, t0), (_, a1, _, t1) in zip(hits, hits[1:]):
        n, x, y = a1 - b0, " ".join(words(t0)), " ".join(words(t1))
        ways = [(j - i, i, j) for i in range(len(order)) if order[i] == x for j in range(i + 2, min(i + 6, len(order))) if order[j] == y]
        if n < 2 or not ways or not free[b0:a1].all():
            continue
        _, i, j = min(ways)
        m = [len(words(t)) for t in lines[i + 1 : j]]
        if not 0.45 <= n / sum(m) <= 1.7 or at[a1 - 1, 1] - at[b0, 0] > 1.2 * sum(m) + 4:
            continue
        cut = [b0 + round(n * sum(m[:k]) / sum(m)) for k in range(len(m) + 1)]
        out += [(q, p, 0, t) for p, q, t in zip(cut, cut[1:], lines[i + 1 : j]) if q - p >= 1]
    return out


def in_step(hits, sheet_, at):
    """Where a sheet has times and the song runs through it once, without cuts: (speed, start), so that second = speed * the
    sheet's second + start. None for a mix that jumps about."""
    when = collections.defaultdict(list)
    for s, t in sheet_:
        if s is not None:
            when[t].append(s)
    P = [(at[a, 0], when[t]) for _, a, _, t in hits if t in when]
    if len(P) < 8:
        return None
    best = 0, 1, 0
    for i in range(len(P)):
        for j in range(i + 4, len(P), 3):
            for x in P[i][1]:
                for y in P[j][1]:
                    v = (P[j][0] - P[i][0]) / (y - x) if y - x > 15 else 0
                    if 0.6 < v < 1.7:
                        m = P[i][0] - v * x
                        n = sum(min(abs(a - v * s - m) for s in l) < 0.8 for a, l in P)
                        if n > best[0]:
                            best = n, v, m
    return best[1:] if best[0] >= max(8, 0.75 * len(P)) else None


def voiced(key):
    """Is there any voice between two seconds of the song? A line that was not made out by ear may not be put on silence."""
    f = next((f"{S}{key}/vocals{e}" for e in (".flac", ".pcm") if os.path.exists(f"{S}{key}/vocals{e}")), None)
    if not f:
        return lambda a, b: True
    raw = ["-f", "s16le", "-ar", "44100", "-ac", "2"] if f.endswith(".pcm") else []
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", *raw, "-i", f, "-ac", "1", "-ar", "2000", "-f", "s16le", "-"], capture_output=True).stdout, np.int16) / 32768
    r = np.sqrt((x[: len(x) // 200 * 200].reshape(-1, 200) ** 2).mean(1))  # ten a second
    if not (r > 1e-3).any():
        return lambda a, b: True
    low = np.percentile(r[r > 1e-3], 70) * 0.06

    def on(a, b):
        w = r[max(0, int(a * 10) - 3) : max(int(b * 10), int(a * 10) + 3) + 3]
        return len(w) > 0 and np.percentile(w, 85) >= low

    return on


def fill(lines, sheet_, step, at, free, end, on):
    """The lines of a timed sheet that were not made out by ear, put where the sheet says they are sung, if anybody sings there."""
    v, m = step
    L = [(v * s + m, t) for s, t in sheet_ if s is not None]
    out = []
    for (a, t), (z, _) in zip(L, L[1:] + [(1e9, "")]):
        n = len(words(t))
        b = min(z - 0.05, a + v * max(1.6, 0.42 * n))
        if n < 2 or a < 0 or b > end or b - a < 0.5 or not on(a, b) or any(min(b, y) - max(a, x) > 0.4 * min(b - a, y - x) or t == u and abs(a - x) < 3 for x, y, u, _ in lines + out):
            continue
        mine = (at[:, 0] >= a - 0.6) & (at[:, 1] <= z + 0.3) & free
        free[mine] = False
        out.append((round(float(at[mine, 0].min() if mine.any() else a), 2), round(float(max(b, at[mine, 1].max()) if mine.any() else b), 2), t, 0))
    return out


def as_heard(w, at, part, runs):
    """What no sheet has, cut into lines where the singer breathes."""
    out = []
    for a, b in runs:
        cut = [a] + [i for i in range(a + 1, b) if part[i] != part[i - 1] or at[i, 0] - at[i - 1, 1] > 0.55] + [b]
        i = 0
        while i < len(cut) - 1:
            x, y = cut[i], cut[i + 1]
            if y - x > 16:  # too long for one line: at its longest gap
                m = x + 5 + int(np.argmax(at[x + 5 : y - 4, 0] - at[x + 4 : y - 5, 1]))
                cut.insert(i + 1, m)
                continue
            i += 1
            if y - x < 2 or not re.sub(r"[嗯啊哦呃喔噢哎诶oh ahuhmye]+", "", "".join(w[x:y]).lower()):
                continue
            t = ""
            for z in w[x:y]:
                t += (" " if t and re.match(r"[A-Za-zÀ-ÿ0-9']", z) or re.search(r"[A-Za-zÀ-ÿ0-9']$", t) else "") + z
            out.append((x, y, t))
    return out


@functools.cache
def again():
    return read(L + "again.json", {})


def twice(key, a, b, t):
    """Whether a line written by ear was heard again; where nobody listened again it stays."""
    flat = lambda t: " ".join(sound(w)[1] for w in words(t))
    s, H = flat(t), [flat(x) for p, q, l in again().get(key, []) if min(b, q) - max(a, p) > 0.5 * (b - a) for x in l]
    in_it = lambda h: sum(m.size for m in difflib.SequenceMatcher(None, s, h, autojunk=False).get_matching_blocks() if m.size > 2) / len(s)
    return not H or any(s in h if len(s) < 8 else in_it(h) >= 0.6 for h in H)


def song(key, heard, sheets, index):
    w = [(x[0], x[1], re.sub(r"[^\w']", "", x[2]), n) for n, p in enumerate(heard) for x in p["chars"]]
    w = [(a, b, t, n) for a, b, z, n in w for t in (re.findall(rf"[{HAN}\u3040-\u30ff\uac00-\ud7af]|[^{HAN}\u3040-\u30ff\uac00-\ud7af]+", z))]
    w = [(a, b, t, n, (words(t) or [""])[0]) for a, b, t, n in w]
    w = [x for x in w if x[4]]
    if not w:
        return dict(lines=[], sheets=[], sung=0, known=0)
    at, part, plain = np.array([x[:2] for x in w], float), [x[3] for x in w], [x[4] for x in w]
    c, free, out, used = coded(plain), np.ones(len(w), bool), [], []
    on, said = voiced(key), collections.defaultdict(set)
    end = max(p["b"] for p in heard)
    # the songs known to be in a medley, each in its own stretch: its lines where they were laid by hand, else a few words are enough
    own = []
    mix = read(f"{S}{key}/stems.json", {})
    for x in mix.get("songs", []) if (mix.get("from") or "").startswith("Split from the DJ mix") else []:  # else its main song's original is what plays
        if x.get("lines"):
            own.append(dict(title=x["title"], artist=x["artist"]))
            for l in x["lines"]:
                free[(at[:, 1] > l["a"]) & (at[:, 0] < l["b"])] = False
                out.append((l["a"], l["b"], l["t"], l.get("h", 0)))  # h: no published lyric fits, so by ear
            continue
        here = free & np.any([(at[:, 0] >= a - 1) & (at[:, 1] <= b + 1) for a, b in x["at"]], axis=0)
        name = "".join(words(x["title"]))
        tries = [(placed([t for _, t in s["lines"]], c, at, here), i) for i, s in enumerate(sheets) if name and "".join(words(re.sub(r"[(（\[【].*", "", s["title"]))) == name and i not in used]
        (hits, v), i = max(tries, key=lambda x: x[0][1], default=(([], 0), 0))
        if v < 2.5:
            continue
        used.append(i)
        said[i] |= {" ".join(words(t)) for *_, t in hits}
        rest = free & ~here
        free &= here  # between and fill may only take what is heard where this song plays
        hits = hits + between(hits, [t for _, t in sheets[i]["lines"]], at, free)
        for b, a, _, t in hits:
            free[a:b] = False
            out.append((float(at[a, 0]), float(at[b - 1, 1]), t, 0))
        step = in_step(hits, sheets[i]["lines"], at) if len(said[i]) >= 4 else None
        if step:
            inside = lambda a, b: on(a, b) and any(p - 1 <= a and b <= q + 1 for p, q in x["at"])
            out += fill(out, sheets[i]["lines"], step, at, free, end + 3, inside)
        free |= rest
    for _ in range(6):  # a medley has a sheet for each of its songs
        n = collections.Counter()
        for i, g in enumerate(trios(plain)):
            if free[i : i + 3].all():
                n.update(index.get(g, ()))
        tries = [(placed([t for _, t in sheets[i]["lines"]], c, at, free), i) for i, m in n.most_common(14) if m >= 4 and i not in used]
        if not tries:
            break
        top = max(v for (_, v), _ in tries)
        if top < 9:
            break
        # of sheets that fit as well, the one with a name that is no cover and is best loved
        (hits, v), i = max((x for x in tries if x[0][1] > top * 0.97), key=lambda x: (bool(sheets[x[1]]["title"]), not sheets[x[1]]["cover"], sheets[x[1]]["love"], x[0][1]))
        used.append(i)
        said[i] |= {" ".join(words(t)) for *_, t in hits}
        hits = hits + between(hits, [t for _, t in sheets[i]["lines"]], at, free)
        for b, a, _, t in hits:
            free[a:b] = False
            out.append((float(at[a, 0]), float(at[b - 1, 1]), t, 0))
        # one line sung again and again is in many songs, and says nothing of where the others are
        step = in_step(hits, sheets[i]["lines"], at) if len({" ".join(words(t)) for *_, t in hits}) >= 4 else None
        if step:
            out += fill(out, sheets[i]["lines"], step, at, free, end + 3, on)
    known = int((~free).sum())
    # a song with nothing here that is not in another one's sheet too is not here
    whole = {i: f" {' '.join(' '.join(words(t)) for _, t in sheets[i]['lines'])} " for i in used}
    for i in sorted(used, key=lambda i: len(said[i])):
        if len(said[i]) < 4 and any(j != i and all(f" {x} " in whole[j] for x in said[i]) for j in used):
            used.remove(i)
    edge = np.flatnonzero(np.diff(np.concatenate([[0], free.astype(int), [0]])))
    ear = [(float(at[a, 0]), float(at[b - 1, 1]), t, 1) for a, b, t in as_heard([x[2] for x in w], at, part, list(zip(edge[::2], edge[1::2])))]
    out += [x for x in ear if twice(key, *x[:3])]
    lines = []
    for a, b, t, h in sorted(out):
        s, p = simple(t), " ".join(sound(x)[0] for x in words(t))
        lines.append({"a": round(a, 2), "b": round(b, 2), "t": t, **({"s": s} if s != t else {}), "p": p, **({"h": 1} if h else {})})
    return dict(lines=lines, sheets=own + [dict(title=sheets[i]["title"], artist=sheets[i]["artist"]) for i in used], sung=len(w), known=known)


def called(key):
    """What a song may be called: its real name, the songs inside it, and what the list calls it."""
    r, x = read(L + "origin.json", {}).get(key, {}), next((x for l in read(L + "lists.json", []) for x in l["songs"] if x["key"] == key), {})
    inside = read(f"{S}{key}/stems.json", {}).get("songs", [])
    l = [(p.get("title"), p.get("artist")) for p in [*inside, r, *(r.get("parts") or [])]] + [(x.get("title"), x.get("artist"))]
    clean = lambda t: re.sub(r"[(（\[【].*?[)）\]】]|\b(dj|remix)\b", " ", t or "", flags=re.I).strip()
    return list(dict.fromkeys((clean(t), re.split(r"[/、,&\n]", a or "")[0].strip()) for t, a in l if clean(t)))


def ask(todo):
    """The sheets still missing, by the song's name and by the words heard: NetEase, and lrclib for the rest of the world."""
    kept = read(KEPT, {"asked": [], "sheets": []})
    asked, have, got = set(kept["asked"]), {(x["title"], x["artist"]) for x in kept["sheets"]}, 0
    ref = dict(Referer="https://music.163.com/")

    def get(u, **h):
        time.sleep(1.1)
        return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0", **h}), timeout=10))

    def add(title, artist, lyric):
        nonlocal got
        if len(lyric or "") > 80 and (title, artist) not in have:
            kept["sheets"].append(dict(title=title, artist=artist, lyric=lyric))
            got += 1
        have.add((title, artist))

    def netease(q, kind):
        f = get("https://music.163.com/api/search/get?" + urllib.parse.urlencode(dict(s=q, type=kind, limit=6)), **ref)
        for s in ((f.get("result") or {}).get("songs") or [])[:3]:
            n = s["name"], "/".join(a["name"] for a in s["artists"])
            if n not in have:
                add(*n, (get(f"https://music.163.com/api/song/lyric?id={s['id']}&lv=1&kv=1&tv=-1", **ref).get("lrc") or {}).get("lyric"))

    def lrclib(q):
        for s in get("https://lrclib.net/api/search?" + urllib.parse.urlencode(dict(q=q)))[:3]:
            add(s["trackName"], s["artistName"], s.get("syncedLyrics") or s.get("plainLyrics"))

    for key, r in todo:
        names = [f"{t} {a}".strip() for t, a in called(key)[:9]]
        l = [x["t"] for x in r["lines"] if x.get("h")]
        l = sorted({" ".join(l[i : i + 2]) for i in range(len(l))}, key=lambda t: -min(len(words(t)), 14))[:3]
        han = lambda t: re.search(f"[{HAN}]", t)
        for fn, q in [(lambda q: netease(q, 1), n) for n in names] + [(lrclib, n) for n in names if not han(n)] + [(lambda q: netease(q, 1006), simple(x)) if han(x) else (lrclib, x) for x in l]:
            if q in asked:
                continue
            asked.add(q)
            try:
                fn(q)
            except Exception as e:
                print("ask", key, str(e)[:90])
                if re.search(r"\b(403|412|429)\b", str(e)):  # it wants a rest
                    asked.discard(q)
                    write(KEPT, kept | {"asked": sorted(asked)})
                    return got
        write(KEPT, kept | {"asked": sorted(asked)})
    return got


def lay(k):
    return k, song(k, read(f"{H}{k}.json", []), SHEETS, INDEX)


def match(keys, jobs):
    """Lays every sheet over these songs and writes what came out."""
    global SHEETS, INDEX
    SHEETS, INDEX = shelf(), collections.defaultdict(set)
    for i, x in enumerate(SHEETS):
        for _, t in x["lines"]:
            for g in trios(words(t)):
                INDEX[g].add(i)
    if jobs > 1:
        with multiprocessing.get_context("fork").Pool(jobs) as p:
            done = dict(p.imap_unordered(lay, keys))
    else:
        done = dict(map(lay, keys))
    for k, r in done.items():
        if r["lines"]:
            write(f"{S}{k}/lyrics.json", r)
        elif os.path.exists(f"{S}{k}/lyrics.json"):  # nobody sings in it
            os.remove(f"{S}{k}/lyrics.json")
        if len(done) < 12:
            print(k, r["known"], "of", r["sung"], "words on a sheet;", " + ".join(f"{x['title']} / {x['artist']}" for x in r["sheets"]))
    n = [r for r in done.values() if r["lines"]]
    print(len(done), "songs,", len(n), "with lyrics,", sum(len(r["lines"]) for r in n), "lines,", sum(not x.get("h") for r in n for x in r["lines"]), "of them published;", sum(r["known"] >= 0.7 * r["sung"] for r in n), "songs mostly from a sheet,", sum(r["known"] < 0.3 * r["sung"] for r in n), "mostly as heard", flush=True)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    jobs = next((int(x[7:]) for x in sys.argv if x.startswith("--jobs=")), 1)
    H = a[0].rstrip("/") + "/"
    keys = [k for k in a[1:] or sorted(f[:-5] for f in os.listdir(H) if f.endswith(".json")) if os.path.exists(f"{H}{k}.json") and os.path.isdir(S + k)]
    if "--find" not in sys.argv:
        match(keys, jobs)
    if "--ask" in sys.argv or "--find" in sys.argv:
        r = {k: read(f"{S}{k}/lyrics.json", dict(lines=[], sung=0, known=0)) for k in keys}
        got = ask([(k, x) for k, x in r.items() if x["sung"] >= 20 and x["known"] < 0.8 * x["sung"]])
        print(got, "new sheets", flush=True)
        if got and "--ask" in sys.argv:
            match(keys, jobs)
