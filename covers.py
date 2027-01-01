"""python3 covers.py [KEY ...]  -> songs/_library/covers.json and covers/: the cover art of every song in the library, and of every
song heard inside a mix. Looked up by name and singer on QQ Music, NetEase, Deezer and iTunes, which show it to anybody; a remix
nobody has a cover for gets the one of the song it was made from. Run again for new songs; what was found is kept."""
import concurrent.futures as cf, glob, hashlib, json, os, re, sys, threading, time, urllib.parse, urllib.request

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
L, OUT = S + "_library/", S + "_library/covers/"
turn, last = {s: threading.Lock() for s in ("qq", "netease", "deezer", "itunes")}, {}
PACE = dict(qq=0.7, netease=0.8, deezer=0.3, itunes=3.2)  # seconds between two questions to one site
off = set()


def read(f, no):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return no


def get(site, url, raw=False, **h):
    with turn[site]:
        if site in off:
            raise ValueError(f"{site} wants a rest")
        time.sleep(max(0, last.get(site, 0) + PACE[site] - time.time()))
        last[site] = time.time()
    try:
        b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", **h}), timeout=12).read()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 412):
            off.add(site)
            print(site, "wants a rest", flush=True)
        raise
    return b if raw else json.loads(b)


fold = lambda t: re.sub(r"[\W_]+", "", (t or "").lower())
bare = lambda t: re.sub(r"[(（\[【].*?[)）\]】]|-\s*(live|remix|dj).*$", " ", t or "", flags=re.I).strip()
people = lambda a: [x for x in (fold(p) for p in re.split(r"[/、,&;，]|\bfeat\.?|\bft\.?|\band\b", a or "", flags=re.I)) if len(x) > 1 and x != "dj"]
q = lambda **k: urllib.parse.urlencode(k)


def near(title, artist, t, a):
    """0: not this song. More for the very same name, and for the same singer."""
    x, y, one, two = fold(title), fold(t), people(artist), people(a)
    same = 3 if x == y else 2 if fold(bare(title)) == fold(bare(t)) and fold(bare(t)) else 0
    who = any(p in r or r in p for p in one for r in two)
    return same + 2 * who if same and (who or not one or same == 3 and not people(artist)) else 0


def art(x):  # the album's cover, or for a song on no album the singer's picture, as QQ Music shows it
    m, who = x["album"].get("mid"), (x.get("singer") or [{}])[0].get("mid")
    return f"https://y.gtimg.cn/music/photo_new/T00{2 if m else 1}R300x300M000{m or who}.jpg" if m or who else None


def qq(t, a):
    for s in get("qq", "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg?" + q(format="json", key=f"{t} {a}".strip()), Referer="https://y.qq.com/")["data"].get("song", {}).get("itemlist", []):
        yield s["name"], s["singer"], lambda s=s: art(get("qq", "https://c.y.qq.com/v8/fcg-bin/fcg_play_single_song.fcg?" + q(format="json", songmid=s["mid"]), Referer="https://y.qq.com/")["data"][0])


def netease(t, a):
    r = {"Referer": "https://music.163.com/"}
    for s in (get("netease", "https://music.163.com/api/search/get?" + q(s=f"{t} {a}".strip(), type=1, limit=6), **r).get("result") or {}).get("songs") or []:
        yield s["name"], "/".join(x["name"] for x in s["artists"]), lambda s=s: (lambda u: u and u.replace("http:", "https:") + "?param=300y300")(
            get("netease", f"https://music.163.com/api/song/detail?id={s['id']}&ids=[{s['id']}]", **r)["songs"][0]["album"].get("picUrl")
        )


def deezer(t, a):
    for s in get("deezer", "https://api.deezer.com/search?" + q(q=f"{t} {a}".strip(), limit=6)).get("data", []):
        yield s["title"], s["artist"]["name"], lambda s=s: s["album"].get("cover_big")


def itunes(t, a):
    for s in get("itunes", "https://itunes.apple.com/search?" + q(term=f"{t} {a}".strip(), entity="song", limit=6)).get("results", []):
        yield s.get("trackName"), s.get("artistName"), lambda s=s: s.get("artworkUrl100", "").replace("100x100", "300x300")


def cover(title, artist):
    han = re.search(r"[\u3400-\u9fff]", f"{title}{artist}")
    first = (artist or "").split("/")[0]
    for t, a in dict.fromkeys([(title, first), (bare(title) or title, first)]):
        for site in (qq, netease, deezer, itunes) if han else (deezer, qq, netease, itunes):
            try:
                hits = [(near(title, artist, n, w), -i, u) for i, (n, w, u) in enumerate(site(t, a))]
                for n, _, u in sorted((h for h in hits if h[0]), key=lambda h: h[:2], reverse=True)[:2]:
                    url = u()
                    b = url and urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=12).read()
                    if b and len(b) > 1500 and b[:3] in (b"\xff\xd8\xff", b"\x89PN", b"RIF"):
                        f = hashlib.sha1(b).hexdigest()[:14] + ".jpg"
                        if not os.path.exists(OUT + f):
                            open(OUT + f + ".part", "wb").write(b)
                            os.replace(OUT + f + ".part", OUT + f)
                        return dict(file=f, site=site.__name__)
            except Exception as e:
                if "rest" not in str(e):
                    print("  ", site.__name__, title[:24], str(e)[:70], flush=True)
    return None


def main(only):
    os.makedirs(OUT, exist_ok=True)
    C, o, X = read(L + "covers.json", {"songs": {}, "inside": {}}), read(L + "origin.json", {}), {}
    for l in read(L + "lists.json", []):
        for x in l["songs"]:
            X.setdefault(x["key"], (x["title"], x.get("artist") or ""))
    for f in glob.glob(S + "*/song.json"):
        X.setdefault(f.split("/")[-2], (read(f, {}).get("title", ""), ""))
    jobs = [("songs", k, [v, (o.get(k, {}).get("title"), o.get(k, {}).get("artist"))]) for k, v in X.items() if k not in C["songs"]]
    for f in glob.glob(L + "orig/*/songs.json"):
        jobs += [("inside", f"{x['title']}|{x['artist']}", [(x["title"], x["artist"])]) for x in read(f, []) if f"{x['title']}|{x['artist']}" not in C["inside"]]
    jobs = [j for j in {j[:2]: j for j in jobs}.values() if not only or j[1] in only]
    done, hold = [0, 0], threading.Lock()

    def one(j):
        r = next((c for t, a in j[2] if t and (c := cover(t, a))), None)
        with hold:
            done[0] += 1
            done[1] += bool(r)
            if r:
                C[j[0]][j[1]] = r
                json.dump(C, open(L + "covers.json.part", "w"), ensure_ascii=False)
                os.replace(L + "covers.json.part", L + "covers.json")
            if not r or done[0] % 25 == 0 or only:
                print(done[0], "of", len(jobs), j[1][:40], j[2][0][0][:30], r or "NO COVER", flush=True)

    with cf.ThreadPoolExecutor(4) as p:
        list(p.map(one, jobs))
    print(done[1], "found of", done[0], "|", len(C["songs"]), "songs and", len(C["inside"]), "songs inside mixes have a cover")


if __name__ == "__main__":
    main(set(sys.argv[1:]))
