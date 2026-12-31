# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["yt-dlp[default]", "av", "zhconv"]
# ///
"""a real song's name -> everything the open sites have that could be its original, its instrumental or a real stem.
gather.py --title T --artist A [--sec LENGTH] [--mix OUR_COPY] --out DIR
gather.py --library LIB [--ways N] [--wait SECONDS] [--again [KEY...]]  every song of LIB/origin.json, three at a time, as they are
named; --again also looks once more for those whose voice was not found yet, or for these of them
gather.py --settle LIB  puts what stems.py has measured in its place, LIB/orig/KEY
Only looks and downloads, so it is light. Each song goes to LIB/orig/.in/NAME with job.json, which says what each file claims to
be; stems.py measures them, here or on another computer, and only then is anything believed. Only what a site gives away without
a login is taken, and a site that asks for a rest gets one."""

import argparse, filecmp, json, os, re, shutil, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode
import zhconv
from yt_dlp import YoutubeDL
from yt_dlp.networking import Request

HERE = os.path.dirname(os.path.abspath(__file__))
ACA = r"干声|清唱|人声|分轨|acapp?ell?a|a cappella|vocals? only|vocal track|isolated|multitrack|(?<![a-z])stems?(?![a-z])"
INST = r"伴奏|伴唱|无人声|消音|instrumental|off ?vocal|karaoke|ktv|卡拉|backing track|(?<![a-z])inst(?![a-z])|纯音乐"
SHOW = r"装备|大声听|录音棚|试听|环绕|车载|耳机|沉浸|hi-?fi|音响|全景声|8d|3d"  # played through somebody's effects
KEYS = r"降\s*[\d一二三四五六]|升\s*[\d一二三四五六]|[+-]\d\s*(key|调)|变调|降调|升调|男调|女调|男版|女版|dj|remix|慢速|0\.\d+x|1\.\d+x|倍速|钢琴|吉他|piano|guitar|教学|鼓谱|萨克斯|古筝|八音盒"
LIVE = r"歌切|切片|歌回|直播|翻唱|翻自|弹唱|cover|originally performed|in the style of|made (famous|popular) by|tribute|remake|re-?creat"  # sung again by somebody else
ONLY = r"only|(?<![a-z])stems?(?![a-z])|isolated|分轨|单轨|音轨|multitrack|干声"
KINDS = (  # what a title says a file is, the first that fits
    ("instrumental-with-backing-voices", r"(?<!无)和声伴奏|(?<!不)带和声|有和声|(?<!无)和声版伴奏|with backing"),
    ("instrumental", INST),
    ("backing-voices", r"和声|和音|backing vocals?|harmon(y|ies)"),
    ("drums", rf"^(?=.*({ONLY}))(?=.*(鼓|drums?))"),
    ("bass", rf"^(?=.*({ONLY}))(?=.*(贝斯|贝司|(?<![a-z])bass))"),
    ("synths", rf"^(?=.*({ONLY}))(?=.*(合成器|synth))"),
    ("guitar", rf"^(?=.*({ONLY}))(?=.*(吉他|guitar))"),
    ("lead-voice", ACA),
)
lock = threading.Lock()
say = lambda *x: print(*x, file=sys.stderr, flush=True)


class Rests:
    """Beside the shared pace of Bilibili's search: site -> when it may be asked again, kept between runs."""

    file = "rests.json"

    def all(r):
        try:
            return json.load(open(r.file))
        except (OSError, ValueError):
            return {}

    def tired(r, site, e):
        if re.search(r"\b(412|429)\b|not a bot|频繁", str(e)):
            with lock:
                x = r.all() | {site: time.time() + 3600}
                write(r.file, x)
            say(f"{site} asks for a rest")

    over = lambda r, site: time.time() >= r.all().get(site, 0)


rests = Rests()


class Song:
    def __init__(s, title, artist, sec, src):
        # find.py's own searches and its idea of other people's versions, for this song
        with lock:
            code, mark, _ = open(os.path.join(HERE, "find.py")).read().partition("\nboth = [")
            assert mark, "find.py has changed: its searches end elsewhere now"
            old, sys.argv = sys.argv, ["find.py", "--title", title, "--artist", artist, "--sec", str(sec or 0), "--out", os.path.join(src, "_")]
            s.find = {"__file__": os.path.join(HERE, "find.py"), "__name__": "find"}
            try:
                exec(compile(code, "find.py", "exec"), s.find)
            finally:
                sys.argv = old
        s.title, s.artist, s.sec = title, artist, sec or 0
        s.low = s.find["low"]
        s.flat = lambda x: zhconv.convert(s.find["flat"](x), "zh-cn")
        plain = [re.sub(r"[(（\[【].*?[)）\]】]", "", x) for x in title.split("/")]
        s.names = [x for x in dict.fromkeys(s.flat(y) for t in plain for y in (t, re.sub(r"(19|20)\d\d\s*$", "", t))) if x] or [s.flat(title)]
        s.by = [x for x in (s.flat(y) for y in re.split(r"[&/,、()（）;+]|\bft\.?|\bfeat\.?", artist)) if x and x not in ("variousartists", "群星", "未知歌手")]
        s.ask = plain[0].strip() or title
        s.star = re.split(r"[/、,(（;]", artist)[0].strip()

    def named(s, e):
        """Is this title the song's? 你 is in the name of a thousand songs, some by the same singer: a shop's title must be the
        name and nothing more, and in a video's a short name must stand by itself."""
        t = zhconv.convert(s.low(e["title"]), "zh-cn")
        for x in set(s.by) - set(s.names):
            t = t.replace(x, " ")
        if e["site"] in ("NetEase", "Kugou", "Kuwo"):
            bare = lambda x: re.sub(r"(19|20)\d\d\s*$", "", re.sub(INST + r"|[无不带有]*和声|(完整|正式|官方|原|纯|单曲|专辑)?版本?|(feat|ft)\..*", "", x))
            inside = re.findall(r"[(（\[【](.*?)[)）\]】]", t)
            return any(s.flat(bare(x)) in s.names for x in [re.sub(r"[(（\[【].*?[)）\]】]", " ", t), *inside])
        t = re.sub(INST + r"|和声|完整|正式|官方|原版|纯|无损|高清|歌词|动态|[男女]?版", " ", t)
        alone = lambda n: re.search(rf"(?<![\u4e00-\u9fff]){re.escape(n)}(?![\u4e00-\u9fff])", t)
        return any(alone(n) if re.fullmatch("[\u4e00-\u9fff]{1,3}", n) else n in s.flat(e["title"]) for n in s.names)

    theirs = lambda s, e: any(n in s.flat(e["title"]) + s.flat(e["by"]) for n in s.by)
    own = lambda s, e: any(n in s.flat(e["by"]) for n in s.by)  # put there by the singer or the label, not by a fan or a cover's singer

    def look(s):
        """Everything the open sites have under this name: [{title, by, sec, url, site}]."""
        f, west = s.find, s.ask.isascii()
        T, A = s.ask, s.star
        sung, band_, bare = (f"{A} {T} studio acapella", f"{A} {T} official instrumental", f"{A} {T}") if west else (f"{A} {T} 干声 清唱", f"{A} {T} 伴奏", f"{A} {T}")
        # one thread a site, so that no site is asked two things at once
        asks = dict(
            NetEase=(s.netease, [bare, f"{T} 伴奏 {A}", f"{T} 伴奏"]),
            # "Topic" brings what the labels put there themselves, instrumentals too
            YouTube=(f["youtube"], [f"{bare} Topic", f"{A} {T} (Instrumental) Topic" if west else f"{A} {T} (伴奏) Topic", band_, bare, sung, f"{A} {T} stems isolated drums bass"]),
            Bilibili=(f["bilibili"], [f"{bare} 无损", f"{A} {T} 原版伴奏", f"{A} {T} 干声 分轨" if not west else sung]),
            SoundCloud=(f["soundcloud"], [bare, f"{A} {T} acapella" if west else band_]),
            Kugou=(s.kugou, [bare, f"{T} {A} 伴奏"]),
            Kuwo=(f["kuwo"], [bare, f"{T} 伴奏"]),
        )
        got = {}

        def site(name):
            fn, qs = asks[name]
            for q in qs:
                if not rests.over(name):
                    s.missed.append(name)
                    return
                try:
                    for e in fn(q):
                        if e and e.get("url") and e.get("duration"):
                            got.setdefault(e["url"], dict(title=e.get("title") or "", by=e.get("channel") or e.get("uploader") or "", sec=float(e["duration"]), url=e["url"], site=name, **({"paid": True} if e.get("paid") else {})))
                except Exception as x:
                    rests.tired(name, x)
                    s.missed.append(name)

        s.missed = []
        with ThreadPoolExecutor(6) as p:
            list(p.map(site, asks))
        out = list(got.values())
        # an album of instrumentals on Bilibili: its tracks one by one
        for e in [e for e in out if e["site"] == "Bilibili" and e["sec"] > 900 and re.search(INST + "|" + ACA, e["title"].lower()) and s.theirs(e)][:3]:
            try:
                f["pace"]()
                with YoutubeDL(f["quiet"]) as y:
                    r = json.load(y.urlopen(Request("https://api.bilibili.com/x/web-interface/view?bvid=" + e["url"].split("/")[-1], headers={"Referer": "https://www.bilibili.com/"})))
                for p in r["data"]["pages"]:
                    if any(n in s.flat(p["part"]) for n in s.names) and p["duration"] < 900:
                        out.append(e | dict(title=p["part"] + " | " + e["title"], sec=float(p["duration"]), url=f"{e['url']}?p={p['page']}"))
            except Exception as x:
                rests.tired("Bilibili", x)
        for i, e in enumerate(out):
            e["n"], t = i, s.low(e["title"])
            e["kind"] = next((k for k, r in KINDS if re.search(r, t)), "orig")
            e["more"] = t.replace(s.low(s.title), " ").replace(s.low(s.ask), " ")  # what the title says beyond the song's name
        return [e for e in out if s.named(e) and not re.search(LIVE, e["more"])]

    def netease(s, q):
        """NetEase's whole list for this name. An instrumental there is often the same release as the song, by the same names and
        as long to the millisecond; its song page plays the free ones."""
        with YoutubeDL(s.find["quiet"]) as y:
            r = json.load(y.urlopen(Request("https://music.163.com/api/search/get?" + urlencode(dict(s=q, type=1, limit=30)), headers={"Referer": "https://music.163.com/"})))
        for x in (r.get("result") or {}).get("songs") or []:
            yield dict(title=x["name"], channel="/".join(n["name"] for n in x["artists"]), duration=x["duration"] / 1000, url=f"https://music.163.com/song?id={x['id']}", paid=x.get("fee") == 1)

    def kugou(s, q):
        """Kugou's phone page plays what it gives away for free; the rest answers 需要付费 (to be paid for) and is left alone."""
        with YoutubeDL(s.find["quiet"]) as y:
            r = json.load(y.urlopen(Request("http://mobilecdn.kugou.com/api/v3/search/song?" + urlencode(dict(format="json", keyword=q, page=1, pagesize=20, showtype=1)))))
        for x in r["data"]["info"]:
            by, _, t = re.sub(r"<[^>]+>", "", x["filename"]).partition(" - ")
            yield dict(title=t or by, channel=by if t else "", duration=x["duration"], url="kugou:" + x["hash"], paid=(x.get("privilege") or 0) >= 10)

    def opened(s, url):
        if url.startswith("kugou:"):
            with YoutubeDL(s.find["quiet"]) as y:
                r = json.load(y.urlopen(Request("http://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash=" + url[6:])))
            if not r.get("url"):  # to be paid for, or 您操作太频繁了: asked too often, which is a rest and says nothing of the song
                raise ValueError(f"Kugou does not give this one away: {r.get('error') or 'no reason given'}")
            return r["url"]
        return s.find["opened"](url)

    def fetch(s, e, d):
        """Downloads a candidate into d. e gains file, or bad: why not."""
        import av

        try:
            if e.get("paid"):
                raise ValueError(f"{e['site']} has it, to be paid for")
            if not rests.over(e["site"]):
                raise ValueError(f"{e['site']} is resting")
            if e["site"] == "Bilibili":
                s.find["pace"]()
            for kind in ("bestaudio/best", "bestaudio[ext=m4a]/worst"):  # a video whose one file is refused may give its other
                try:
                    with YoutubeDL({**s.find["quiet"], "extract_flat": False, "ignoreerrors": False, "noplaylist": True, "fixup": "never", "format": kind, "outtmpl": os.path.join(d, f"{e['kind']}-{e['n']}.%(ext)s"), "overwrites": True}) as y:
                        r = y.extract_info(s.opened(e["url"]), download=True)
                        r = r["entries"][0] if r.get("entries") else r
                        f = y.prepare_filename(r)
                    break
                except Exception as x:
                    if "403" not in str(x) or kind.endswith("worst"):
                        raise
            with av.open(f) as c:
                a = c.streams.audio[0]
                n = float(c.duration or 0) / 1e6 or float((a.duration or 0) * a.time_base)
                e |= dict(codec=a.codec_context.name.replace("mp3float", "mp3"), kbps=round(os.path.getsize(f) * 8 / 1000 / max(n, 1)), real_sec=round(n, 1))
            if n and abs(n - e["sec"]) > 8:
                os.remove(f)
                raise ValueError("only a piece of it")
            e["file"] = os.path.basename(f)
        except Exception as x:
            rests.tired(e["site"], x)
            e["bad"] = re.sub(r"\x1b\[[\d;]*m", "", str(x))[:140]
        return "file" in e

    def some(s, l, n, d):
        """The first n of a list that can be had."""
        got = []
        for e in l:
            if len(got) == n:
                break
            if s.fetch(e, d):
                got.append(e)
        return got

    def sample(s):
        """The label's own 30 seconds of the song, from Apple's or Deezer's open search: what the original must match."""

        def ok(t, by, n):
            bare = s.flat(re.sub(r"[(（\[【].*?[)）\]】]", "", t))
            return bare in s.names and any(x in s.flat(by) or s.flat(by) in x for x in s.by if by) and (not s.sec or abs(n - s.sec) <= 4) and not re.search(INST + "|" + KEYS + "|" + LIVE + "|live|现场", s.flat(t))

        with YoutubeDL(s.find["quiet"]) as y:
            for where in ("us", "tw", "hk") if not s.ask.isascii() else ("us", "gb"):
                try:
                    u = "https://itunes.apple.com/search?" + urlencode(dict(term=f"{s.ask} {s.star}", country=where, media="music", entity="song", limit=15))
                    for x in json.load(y.urlopen(Request(u)))["results"]:
                        if x.get("previewUrl") and ok(x["trackName"], x["artistName"], x.get("trackTimeMillis", 0) / 1000):
                            return dict(by="Apple", url=x["previewUrl"], title=x["trackName"], artist=x["artistName"], sec=round(x["trackTimeMillis"] / 1000))
                except Exception as x:
                    say("Apple", str(x)[:80])
            try:
                for x in json.load(y.urlopen(Request("https://api.deezer.com/search?" + urlencode(dict(q=f"{s.star} {s.ask}")))))["data"]:
                    if x.get("preview") and ok(x["title"], x["artist"]["name"], x["duration"]):
                        return dict(by="Deezer", url=x["preview"], title=x["title"], artist=x["artist"]["name"], sec=x["duration"])
            except Exception as x:
                say("Deezer", str(x)[:80])


def gather(title, artist, sec, d, src, mix="", **more):
    """Fills the folder d and writes job.json there."""
    rests.file = os.path.join(src, "rests.json")
    t0, s = time.time(), Song(title, artist, sec, src)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    with ThreadPoolExecutor(3) as pool:
        ref, all_ = pool.submit(s.sample), s.look()
        ref = ref.result()
        if ref:
            try:
                with YoutubeDL({**s.find["quiet"], "outtmpl": f"{d}/sample.%(ext)s", "fixup": "never", "extract_flat": False, "ignoreerrors": False}) as y:
                    ref["file"] = os.path.basename(y.prepare_filename(y.extract_info(ref["url"], download=True)))
            except Exception as x:
                say("sample", str(x)[:100])
                ref = None
        far = lambda e, n=0: abs(e["sec"] - (n or s.sec)) if n or s.sec else 0
        official = lambda e: bool(re.search(r"- topic$|official|官方|原版", (e["by"] + " " + e["title"]).lower()))
        listed = lambda e: e["site"] in ("NetEase", "Kugou") and s.theirs(e) and far(e) <= 2  # under the singer's name in a shop's own list

        def rank(e):
            if e["kind"] != "orig" or set(re.findall(s.find["OTHER"], s.low(e["title"]))) - s.find["asked"] or far(e) > 15 or not 45 < e["sec"] < 900:
                return None
            r = 3 * s.theirs(e) + 2 * official(e) + (3 if e["site"] == "NetEase" else 1) * listed(e) - far(e) / 5 - 4 * bool(re.search(SHOW, e["more"])) + 1.5 * bool(re.search("无损|flac|hi-?res", s.low(e["title"])))
            return r + dict(YouTube=1.5, Bilibili=1, SoundCloud=0.5).get(e["site"], 0) if s.theirs(e) or r > 1.5 else None

        l = sorted([e for e in all_ if rank(e) is not None], key=lambda e: (-rank(e), e["n"]))
        count, spread = {}, []
        for e in l:  # not all from one site, which may have one bad copy many times over
            count[e["site"]] = count.get(e["site"], 0) + 1
            spread.append((count[e["site"]] > 1, len(spread), e))
        origs = s.some([e for *_, e in sorted(spread, key=lambda x: x[:2])], 2, d)
        n = origs[0]["real_sec"] if origs else s.sec
        # its instrumentals: first those as long as the song itself and by the same names, which are of the same release, and then
        # those as long by another name: a cover is often sung over the very same band
        twin = lambda e: s.theirs(e) and far(e, n) < 0.6
        l = [e for e in all_ if e["kind"].startswith("instrumental") and not re.search(KEYS, e["more"]) and far(e, n) <= 25 and 45 < e["sec"] < 900 and (s.theirs(e) or far(e, n) <= 4)]
        # or as long as another version he sang and gives away: then that version comes too
        pair = lambda e: next((x for x in all_ if x["kind"] == "orig" and x["site"] == e["site"] and s.own(x) and s.own(e) and far(x, e["sec"]) < 0.3 and not x.get("paid")), None) if e["site"] in ("NetEase", "Kugou") and not e.get("paid") else None
        l.sort(key=lambda e: (-(5 * twin(e) + 3 * bool(pair(e)) + 3 * s.theirs(e) + 2.5 * (far(e, n) < 0.6) + 2 * official(e) - far(e, n) / 6 - 2 * bool(re.search("消音|去人声|去除人声|ai", e["more"]))), e["n"]))
        free_twins = [e for e in l if twin(e) and not e.get("paid")]
        insts = s.some(l, 3 if free_twins else 4, d) if origs else []
        origs += s.some([x for x in {x["url"]: x for x in map(pair, insts) if x}.values() if "file" not in x and "bad" not in x], 2, d)
        # its other parts: voices, drums, bass
        p = sorted([e for e in all_ if e["kind"] != "orig" and not e["kind"].startswith("instrumental") and s.theirs(e) and not re.search("remix|dj|cover|教学|伴奏", e["more"]) and far(e, n) <= 40], key=lambda e: far(e, n))
        parts = [e for k in dict.fromkeys(e["kind"] for e in p) for e in s.some([e for e in p if e["kind"] == k][:3], 2, d)] if origs else []
    for e in all_:
        e["listed"], e["official"], e["theirs"] = bool(listed(e)), official(e), s.theirs(e)
        e["own"] = s.own(e)
    keep = ("file", "kind", "title", "by", "url", "site", "sec", "real_sec", "codec", "kbps", "listed", "official", "theirs", "own", "bad", "paid")
    slim = lambda e: {k: e[k] for k in keep if k in e}
    job = dict(title=title, artist=artist, sec=sec, sample=ref, have=[slim(e) for e in origs + insts + parts], refused=[slim(e) for e in all_ if "bad" in e], missed=sorted(set(s.missed)), took=round(time.time() - t0), **more)
    if mix:
        job["mix"] = "mix" + os.path.splitext(mix)[1]
        shutil.copyfile(mix, os.path.join(d, job["mix"]))
    write(f"{d}/job.json", job)
    return job


def read(f):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return {}


def write(f, x):
    with open(f + ".new", "w") as o:
        json.dump(x, o, ensure_ascii=False, indent=1)
    os.replace(f + ".new", f)


song = lambda r: (r.get("title"), r.get("artist") or "")


def jobs(L, ways=0):
    """[(folder under LIB/orig, the mix it is for, song)]: the main song of a mix in KEY, the others it uses in KEY/1, KEY/2..."""
    out, sure = [], {}
    for k, r in (read(f"{L}/orig/more.json") | {k: r for k, r in read(f"{L}/origin.json").items() if (r.get("ways") or 0) >= ways and r.get("same") is not True}).items():
        sure[k] = r.get("ways", 9) or 0
        for n, p in enumerate(r.get("parts") or [r]):
            p = r if n == 0 and r.get("title") else p
            if p.get("title") and not p.get("uncertain"):
                out.append((f"{k}/{n}" if n else k, k, dict(title=p["title"], artist=p.get("artist") or "", sec=p.get("sec") or 0)))
    return sorted(out, key=lambda j: ("/" in j[0], -min(sure[j[1]], 2)))  # what is sung first, the borrowed pieces after, and the surest names first


def owed(card):
    """The sites that did not answer while this song was looked for, or that found it and then asked for a rest."""
    return set(card.get("missed", [])) | {t["why"].split()[0] for t in card.get("seen", []) if "is resting" in (t.get("why") or "")}


def place(d, out):
    """Moves what won in the measured folder d into out, its card last. What is there already stays, since somebody may be reading
    it: a better find comes beside it, under a name of its own."""
    os.makedirs(out, exist_ok=True)
    card, old, name = read(f"{d}/card.json"), read(f"{out}/card.json"), {}
    if song(old) != song(card):  # the mix was taken for another song before
        old = {}
    good = lambda c: (("split", "subtract", "acapella").index(c.get("voice", "split")), len([t for t in c.get("stems", []) if t["kind"] != "orig-as-first-listed"]), "rough" in c, bool(c.get("orig")))
    card = {k: old[k] for k in ("mix_match", "same_recording", "mixes", "taken_back") if k in old} | card
    card["seen"] += [t for t in old.get("seen", []) if "is resting" not in (t.get("why") or "") and t["url"] not in {x.get("url") for x in card["seen"] + card["stems"] + [card["orig"] or {}]}]
    if old.get("ready") and good(card) <= good(old):
        shutil.rmtree(d)
        write(f"{out}/card.json", old | dict(missed=card.get("missed", []), seen=card["seen"]))
        return old
    for t in [card["orig"] or {}] + card["stems"] + [card.get("rough", {})]:
        if t:
            stem, ext = os.path.splitext(t["file"])
            came = f"{d}/{t.pop('came')}"
            free = next(x for x in [stem + ext] + [f"{stem}-{n}{ext}" for n in range(2, 99)] if not os.path.exists(f"{out}/{x}") or filecmp.cmp(came, f"{out}/{x}", False))
            if not os.path.exists(f"{out}/{free}"):
                os.replace(came, f"{out}/{free}")
            name[t["file"]] = t["file"] = free
    for t in card["stems"] + [card.get("rough", {})]:
        if "made" in t:
            t["made"] = " ".join(name.get(w, w) for w in t["made"].split())
    write(f"{out}/card.json", card | dict(ready=True))
    shutil.rmtree(d)
    return card


def settle(L):
    """Puts every song measured so far in its place, and beside each other mix with the same song a card that points to it."""
    l = jobs(L)
    for d in sorted(os.listdir(f"{L}/orig/.in")) if os.path.isdir(f"{L}/orig/.in") else []:
        d = f"{L}/orig/.in/{d}"
        if read(d + "/card.json"):
            where = read(d + "/job.json")["where"]
            c = place(d, f"{L}/orig/{where}")
            print(time.strftime("%-I:%M %p"), where, c["title"], "->", c["voice"], flush=True)
    home = {song(c): (w, c) for w, _, _ in l for c in [read(f"{L}/orig/{w}/card.json")] if c.get("ready") and "same" not in c}
    for where, key, r in l:
        w, c = home.get(song(r), ("", {}))
        mine = read(f"{L}/orig/{where}/card.json")
        if mine.get("same") and song(read(f"{L}/orig/{mine['same']}/card.json")) != song(mine):  # that mix has another name now
            os.remove(f"{L}/orig/{where}/card.json")
            mine = {}
        if c and (not mine or mine.get("same") == w and mine.get("voice") != c["voice"]):
            os.makedirs(f"{L}/orig/{where}", exist_ok=True)
            m = c.get("mixes", {}).get(key)
            write(f"{L}/orig/{where}/card.json", dict(title=r["title"], artist=r["artist"], same=w, voice=c["voice"], ready=True) | ({} if m is None else dict(mix_match=m, same_recording=m > 0.95)))


def library(L, ways, wait, again=None):
    end, taken, mine = time.time() + wait, {}, threading.Lock()
    rests.file = f"{L}/src/rests.json"
    settle(L)
    inbox = lambda where: f"{L}/orig/.in/" + where.replace("/", "-")

    def next_():
        l = jobs(L, ways)
        for where, key, r in l:
            if where in taken or song(r) in taken.values():
                continue
            # done, or on its way, for this mix or another: stems.py points the others to it
            if any(song(read(f"{L}/orig/{w}/card.json")) == song(r) or song(read(inbox(w) + "/job.json")) == song(r) for w, _, q in l if song(q) == song(r)):
                continue
            taken[where] = song(r)
            return where, key, r
        for where, key, r in l:  # then those that a site still owes an answer, once it has had its rest
            c = read(f"{L}/orig/{where}/card.json")
            if where not in taken and c.get("ready") and c.get("voice") == "split" and "same" not in c and (again == [] or where in (again or []) or owed(c) and all(map(rests.over, owed(c)))) and not os.path.exists(inbox(where) + "/job.json"):
                taken[where] = song(r)
                return where, key, r

    def seat():
        while True:
            with mine:
                j = next_()
            if not j:
                if time.time() > end:
                    return
                time.sleep(15)
                continue
            where, key, r = j
            mix = next((f"{L}/src/{f}" for f in sorted(os.listdir(f"{L}/src")) if f.startswith(key + ".") and not f.endswith((".json", ".part"))), "")
            try:
                g = gather(r["title"], r["artist"], r["sec"], inbox(where), f"{L}/src", mix, where=where)
                kinds = [e["kind"] for e in g["have"]]
                print(time.strftime("%-I:%M %p"), where, r["title"], "/", r["artist"][:18], "->", {k: kinds.count(k) for k in dict.fromkeys(kinds)} or "nothing", "| sample" if g["sample"] else "|", g["took"], "s", *g["missed"], flush=True)
            except Exception as e:
                print(time.strftime("%-I:%M %p"), where, r["title"], "!!", type(e).__name__, str(e)[:200], flush=True)

    T = [threading.Thread(target=seat) for _ in range(3)]
    for t in T:
        t.start()
    for t in T:
        t.join()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("title", "artist", "out", "library", "settle", "mix"):
        ap.add_argument(f"--{k}", default="")
    for k in ("sec", "wait", "ways"):
        ap.add_argument(f"--{k}", type=float, default=0)
    ap.add_argument("--again", nargs="*")
    p = ap.parse_args()
    if p.library:
        library(os.path.abspath(p.library), p.ways, p.wait, p.again)
    elif p.settle:
        settle(os.path.abspath(p.settle))
    elif p.title and p.out:
        print(json.dumps(gather(p.title, p.artist, p.sec, p.out, os.path.dirname(os.path.abspath(p.out)), p.mix), ensure_ascii=False))
    else:
        ap.error("--title and --out, --library or --settle")
