# /// script
# requires-python = ">=3.10"
# dependencies = ["yt-dlp"]
# ///
"""song name -> its original recording, audio only.
find.py --title T --artist A [--sec OFFICIAL_LENGTH] --out FILE_WITHOUT_EXTENSION
The last line printed is JSON: {"file","url","name","by","sec"} or {"error"}."""

import argparse, ast, fcntl, html, json, os, re, subprocess, sys, time, unicodedata
from urllib.parse import urlencode
from yt_dlp import YoutubeDL

ap = argparse.ArgumentParser()
for k in ("title", "artist", "out"):
    ap.add_argument(f"--{k}", required=True)
ap.add_argument("--sec", type=float, default=0)
ap.add_argument("--rest", action="store_true")  # let Bilibili rest, and look on the others
ap.add_argument("--loose", action="store_true")  # the usual search was done before: go straight to the wider ones
ap.add_argument("--near", action="store_true")  # take another version when this one is nowhere
ap.add_argument("--url", default="")  # a copy already known to be right
a = ap.parse_args()
# other people's versions; skipped unless the title asked for names one
OTHER = (
    r"歌切|现场|現場|演唱会|演唱會|音乐会|翻唱|翻自|卡拉|伴奏|纯音乐|教学|教程|钢琴|吉他|dj版|慢摇|加速|降调|0\.8x|一小时|循环|合集|串烧|女声|男声|女版|男版|童声|铃声|片段|预告|合唱|练习室|舞蹈"
    r"|(?<![a-z])(?:live|cover|karaoke|ktv|instrumental|reaction|tutorial|lesson|guitar|piano|dj|remix|slowed|sped|nightcore|8d|1 hour|playlist|mashup|ai|teaser|choir|concert|acoustic|tabs?|playalong|edit|extended|bootleg|flip|rework|mix|phonk|hardstyle|techno|house|type beat|demo|loop|looped|reverb|sub|transition)(?![a-z])"
)
low = lambda s: unicodedata.normalize("NFKC", s or "").lower()
flat = lambda s: re.sub(r"[\W_]+", "", low(s))
bare = flat(re.sub(r"[(（\[【].*?[)）\]】]", "", a.title)) or flat(a.title)
names = [flat(x) for x in re.split(r"[&/,、\n]|\bft\.?|\bfeat\.?|\band\b", low(a.artist)) if flat(x)]
asked = set(re.findall(OTHER, low(a.title)))


def score(e):
    t, by, n = low(e.get("title")), low(e.get("channel") or e.get("uploader")), e.get("duration") or 0
    if n < 45 or n > 900:  # a half minute is a preview
        return None
    s = 0.0
    s += 4 if bare and bare in flat(t) else -4
    s += 3 if any(x in flat(t) + flat(by) for x in names) else -1
    if re.match("kuwo:|https://music.163", e.get("url") or "") and not any(x in flat(by) or flat(by) in x for x in names if by):
        s -= 6  # these name the singer, and it is another one
    s -= 8 * len(set(re.findall(OTHER, t)) - asked)
    s += 2 * len(asked & set(re.findall(OTHER, t)))
    if asked and not asked & set(re.findall(OTHER, t)) and not any(x in flat(t) + flat(by) for x in names):
        s -= 4  # a DJ's version was asked for, and this is somebody's plain one
    if a.sec:
        d = abs(n - a.sec)
        s += 4 if d <= 3 else 2 if d <= 10 else 0 if d <= 35 else -5
    if re.search(r"- topic$|official|官方", by + " " + t):
        s += 1.5
    return s + min(2, len(str(int(e.get("view_count") or 0))) / 5) - e["at"] * 0.05


limited = lambda: "412" in why or "429" in why  # the site asks for a pause
got, why = [], ""  # why: the last thing that went wrong; a pause asked for stays
quiet = dict(quiet=True, no_warnings=True, noprogress=True, socket_timeout=20, retries=2, extract_flat=True, ignoreerrors=True)


def pace(every=4):
    """However many songs are looked for at once, Bilibili's search is asked once in four seconds."""
    with open(os.path.join(os.path.dirname(os.path.abspath(a.out)), "bilibili.last"), "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        time.sleep(min(every, max(0, os.path.getmtime(f.name) + every - time.time())) if f.tell() else 0)
        f.write(".")
        f.flush()


def bilibili(q):
    pace()
    with YoutubeDL(quiet) as y:
        from yt_dlp.networking import Request

        y.urlopen(Request("https://www.bilibili.com/", headers={"Referer": "https://www.bilibili.com/"})).read()  # its search wants a visit first
        u = "https://api.bilibili.com/x/web-interface/search/type?" + urlencode(dict(search_type="video", keyword=q, page=1))
        r = json.load(y.urlopen(Request(u, headers={"Referer": "https://search.bilibili.com/"})))
    for v in (r.get("data") or {}).get("result") or []:
        m = [int(x) for x in str(v.get("duration") or "0").split(":")]
        yield dict(title=re.sub(r"<[^>]+>", "", v["title"]), channel=v.get("author"), view_count=v.get("play"), url=f"https://www.bilibili.com/video/{v['bvid']}", duration=sum(x * 60**k for k, x in enumerate(reversed(m))))


def youtube(q):
    with YoutubeDL(quiet) as y:
        yield from (y.extract_info(f"ytsearch12:{q}", download=False) or {}).get("entries") or []


def soundcloud(q):
    with YoutubeDL(quiet) as y:
        yield from (y.extract_info(f"scsearch12:{q}", download=False) or {}).get("entries") or []


def netease(q):
    # its public player link plays the songs it gives away; the rest answer with a page, and are left alone
    from yt_dlp.networking import Request

    h = {"Referer": "https://music.163.com/"}
    with YoutubeDL(quiet) as y:
        r = json.load(y.urlopen(Request("https://music.163.com/api/search/get?" + urlencode(dict(s=q, type=1, limit=10)), headers=h)))
        l = [dict(title=x["name"], channel="/".join(n["name"] for n in x["artists"]), duration=round(x["duration"] / 1000), url=f"https://music.163.com/song/media/outer/url?id={x['id']}.mp3") for x in (r.get("result") or {}).get("songs") or []]
        for e in sorted(l, key=lambda e: abs(e["duration"] - a.sec))[:3]:
            if y.urlopen(Request(e["url"], headers=h)).headers.get("content-type", "").startswith("audio"):
                yield e


def kuwo(q):
    # shares its songs with QQ Music, the small DJ edits too; only what it gives away free is taken
    from yt_dlp.networking import Request

    with YoutubeDL(quiet) as y:
        u = "http://search.kuwo.cn/r.s?" + urlencode(dict(all=q, ft="music", itemset="web_2013", client="kt", pn=0, rn=25, rformat="json", encoding="utf8"))
        r = ast.literal_eval(y.urlopen(Request(u)).read().decode("utf8", "ignore"))
    clean = lambda t: html.unescape(t.replace("\\u0026", "&")).replace("\xa0", " ")
    for x in r["abslist"]:
        if str(x.get("PAY")) == "0":
            yield dict(title=clean(x["NAME"]), channel=clean(x["ARTIST"]), duration=int(x["DURATION"] or 0), url="kuwo:" + x["MUSICRID"])


def opened(url):
    """Kuwo's player link for a song, which is made when asked for."""
    if not url.startswith("kuwo:"):
        return url
    with YoutubeDL(quiet) as y:
        u = y.urlopen(f"http://antiserver.kuwo.cn/anti.s?type=convert_url&rid={url[5:]}&format=mp3&response=url").read().decode("utf8", "ignore").strip()
    if not u.startswith("http"):
        raise ValueError("Kuwo does not give this one away")
    return u


both = [f"{a.title} {a.artist}", f"{a.artist} {re.sub(r"^(the|a|an) ", "", a.title, flags=re.I)} 无损"]
if a.url:
    got.append((99, a.url, dict(title=a.title, channel=a.artist)))
for name, where, ask in (("Kuwo", kuwo, both[:1]), ("Bilibili", bilibili, both[:1]), ("Bilibili", bilibili, both[1:]), ("SoundCloud", soundcloud, both[:1]), ("NetEase", netease, both[:1]), ("YouTube", youtube, both[:1])):
    if a.url or a.loose:
        break
    if name == "Bilibili" and (a.rest or limited()):
        continue
    print(f"Looking on {name}", file=sys.stderr, flush=True)
    try:
        for i, e in enumerate(x for q in ask for x in where(q)):
            if e and (s := score({**e, "at": i})) is not None:
                got.append((s, e["url"], e))
    except Exception as x:
        why = why if limited() else str(x)
    got.sort(key=lambda g: -g[0])
    if got and got[0][0] >= 7:
        break
shut = False


def fetch(got, least, near=""):
    global shut, why
    for s, url, e in got[:20]:
        if s < least:
            break
        if shut and "youtu" in url:
            continue
        print(f"Downloading ({s:.1f}) {e.get('title')}", file=sys.stderr, flush=True)
        try:
            with YoutubeDL({**quiet, "extract_flat": False, "ignoreerrors": False, "noplaylist": True, "format": "bestaudio/best", "outtmpl": a.out + ".%(ext)s", "overwrites": True}) as y:
                r = y.extract_info(opened(url), download=True)
                if not r:
                    continue
                if re.match("kuwo:|https://music.163", url):  # a preview or a spoken notice instead of the song
                    n = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", y.prepare_filename(r)], capture_output=True, text=True).stdout or 0)
                    if abs(n - e["duration"]) > 8:
                        why = why or "only a preview"
                        continue
                known = any(x in flat(e.get("title")) + flat(e.get("channel")) for x in names)
                loose = "" if s == 99 or known or not a.sec or abs((e.get("duration") or 0) - a.sec) <= 2 else "a close match, maybe another cut"
                print(json.dumps(dict(file=y.prepare_filename(r), url=url if url.startswith("kuwo:") else r.get("webpage_url") or url, name=e.get("title"), by=e.get("channel") or e.get("uploader") or r.get("uploader"), sec=r.get("duration") or e.get("duration"), sure=round(s, 1), **({"near": near or loose} if near or loose else {})), ensure_ascii=False))
                sys.exit(0)
        except Exception as x:
            why = why if limited() else str(x)
            shut = shut or "not a bot" in why  # it wants a person: leave it be, and look at the others


fetch(got, 6.5)
# A short plain name, "Memory" or "Slow Motion", belongs to many songs, so only a telling one is looked for without its singer.
telling = len(bare) >= (12 if bare.isascii() else 3)
# Small uploads leave the singer out: the same name at the same length, to the second or two, is the song.
if a.near and a.sec and telling:
    l = []
    for where in (kuwo, bilibili, soundcloud, netease):
        if where is bilibili and limited():
            continue
        try:
            for e in where(re.sub(r"[(（\[【|].*", "", a.title).strip() or a.title):
                t, by, d = low((e or {}).get("title")), low((e or {}).get("channel")), abs(((e or {}).get("duration") or 0) - a.sec)
                if d <= 2 and bare == flat(re.sub(r"[(（\[【].*?[)）\]】]", "", t)) and not set(re.findall(OTHER, t)) - asked:
                    l.append((9 - d + (4 if any(x in flat(t) + flat(by) for x in names) else 0) + 2 * len(asked & set(re.findall(OTHER, t))) + (1 if flat(t) == bare else 0), e["url"], e))
        except Exception as x:
            why = why if limited() else str(x)
    l.sort(key=lambda g: -g[0])
    for g in l[:4]:
        fetch([g], 0, "" if g[0] >= 11 else "the same name and length, maybe another singer")
# A DJ's edit that no open site has: another DJ version of the same song, and if there is none, the song itself
EDIT = r"dj|remix|mix|慢摇|摇|氛围|旋律|降调|降速|加速|动感|混搭|纯享|语录|女声|男声|温柔|0\.\d|1\.\d|x\b|版"
if a.near and telling and not limited() and (re.search(EDIT, low(a.title)) or "dj" in low(a.artist)):
    song = re.sub(r"[(（\[【|].*", "", a.title).strip() or a.title
    song = re.sub(r"(?i)\s*(dj|remix|版)+\s*$", "", song).strip()
    key = flat(song)
    bad = r"歌切|伴奏|纯音乐|教学|教程|翻唱|翻自|cover|钢琴|吉他|合集|串烧|循环|一小时|1 hour|reaction|练习室|舞蹈|铃声|片段|ktv|卡拉|合唱|现场|(?<![a-z])live(?![a-z])"
    for near, ask in (("another DJ version", f"{song} DJ版"), ("the original song", f"{song} 原唱 无损")):
        l = []
        for where in (kuwo, bilibili, soundcloud, netease):
            try:
                for i, e in enumerate(where(ask)):
                    t, n = low((e or {}).get("title")), (e or {}).get("duration") or 0
                    if len(key) < 2 or key not in flat(t) or not 60 <= n <= 420 or re.search(bad, t):
                        continue
                    dj = bool(re.search(r"dj|remix|慢摇|氛围|旋律|降调|0\.\d+x|1\.\d+x|倍速", t))
                    if dj == near.startswith("another"):
                        l.append((10 - i * 0.3 + min(3, len(str(int(e.get("view_count") or 0))) / 2) + (1 if f"《{song}" in t else 0) + (9 if n >= 0.7 * (a.sec or 0) else 0), e["url"], e))  # a whole one before a clip
            except Exception as x:
                why = why if limited() else str(x)
        fetch(sorted(l, key=lambda g: -g[0]), 0, near)
print(json.dumps(dict(error="No original recording of this song was found" if not why else "The song was found but could not be downloaded", **({"limited": True} if limited() else {})), ensure_ascii=False))
print(why[:300], file=sys.stderr)
sys.exit(1)
