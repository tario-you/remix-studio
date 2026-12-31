# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pypinyin", "zhconv"]
# ///
"""uv run -q lyrics.py HEARD [KEY ...] [--ask]

Every song's lyrics, line by line, with the second each line is sung: songs/KEY/lyrics.json. HEARD is the folder hear.py
filled: what a speech model heard in each voice, character by character. A speech model mishears singing, so what it heard is
only used to find the published lyric and the times. The sheet is picked by what is sung, not by the song's name, so a medley
gets the sheets of all its songs. A DJ repeats, cuts and slows lines: each line of a sheet is looked for everywhere in the song.
What no sheet has stays as it was heard, and is marked (h).
--ask looks for the sheets that are still missing on NetEase and lrclib, by the words that were heard."""
import bisect, collections, html, json, os, re, sqlite3, sys, time, urllib.parse, urllib.request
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


def song(key, heard, sheets, index):
    w = [(x[0], x[1], re.sub(r"[^\w']", "", x[2]), n) for n, p in enumerate(heard) for x in p["chars"]]
    w = [(a, b, t, n) for a, b, z, n in w for t in (re.findall(rf"[{HAN}\u3040-\u30ff\uac00-\ud7af]|[^{HAN}\u3040-\u30ff\uac00-\ud7af]+", z))]
    w = [(a, b, t, n, (words(t) or [""])[0]) for a, b, t, n in w]
    w = [x for x in w if x[4]]
    if not w:
        return dict(lines=[], sheets=[], sung=0, known=0)
    at, part, plain = np.array([x[:2] for x in w], float), [x[3] for x in w], [x[4] for x in w]
    c, free, out, used = coded(plain), np.ones(len(w), bool), [], []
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
        hits = hits + between(hits, [t for _, t in sheets[i]["lines"]], at, free)
        for b, a, _, t in hits:
            free[a:b] = False
            out.append((a, b, t, 0))
    known = int((~free).sum())
    edge = np.flatnonzero(np.diff(np.concatenate([[0], free.astype(int), [0]])))
    out += [(a, b, t, 1) for a, b, t in as_heard([x[2] for x in w], at, part, list(zip(edge[::2], edge[1::2])))]
    lines = []
    for a, b, t, h in sorted(out):
        s, p = simple(t), " ".join(sound(x)[0] for x in words(t))
        lines.append({"a": round(float(at[a, 0]), 2), "b": round(float(at[b - 1, 1]), 2), "t": t, **({"s": s} if s != t else {}), "p": p, **({"h": 1} if h else {})})
    return dict(lines=lines, sheets=[dict(title=sheets[i]["title"], artist=sheets[i]["artist"]) for i in used], sung=len(w), known=known)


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
        names = [f"{t} {a}".strip() for t, a in called(key)[:5]]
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


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    H, keys = a[0].rstrip("/") + "/", a[1:]
    keys = keys or sorted(f[:-5] for f in os.listdir(H) if f.endswith(".json"))
    keys = [k for k in keys if os.path.exists(f"{H}{k}.json") and os.path.isdir(S + k)]
    heard = {k: read(f"{H}{k}.json", []) for k in keys}
    done, todo = {}, keys
    for turn in range(2 if "--ask" in sys.argv else 1):
        sheets, index = shelf(), collections.defaultdict(set)
        for i, x in enumerate(sheets):
            for _, t in x["lines"]:
                for g in trios(words(t)):
                    index[g].add(i)
        for k in todo:
            done[k] = song(k, heard[k], sheets, index)
        todo = [k for k in todo if done[k]["sung"] >= 20 and done[k]["known"] < 0.8 * done[k]["sung"]]
        if turn or "--ask" not in sys.argv or not ask([(k, done[k]) for k in todo]):
            break
    for k, r in done.items():
        write(f"{S}{k}/lyrics.json", r)
        if len(done) < 12:
            print(k, r["known"], "of", r["sung"], "words on a sheet;", " + ".join(f"{x['title']} / {x['artist']}" for x in r["sheets"]))
    n = [r for r in done.values() if r["lines"]]
    print(len(done), "songs,", len(n), "with lyrics,", sum(len(r["lines"]) for r in n), "lines;", sum(r["known"] >= 0.7 * r["sung"] for r in n), "mostly from a published sheet,", sum(r["known"] < 0.3 * r["sung"] for r in n), "mostly as heard")
