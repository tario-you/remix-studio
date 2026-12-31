# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["yt-dlp", "numpy", "scipy", "av", "soundfile", "zhconv"]
# ///
"""a real song's name -> its cleanest sources: real vocals, the official instrumental, the original recording.
stems.py --title T --artist A [--sec LENGTH] --out DIR
stems.py --library LIB [--wait SECONDS]  every song of LIB/origin.json (and of LIB/orig/more.json, for others), into
LIB/orig/KEY, two at a time, as they are named; what a resting site could not answer is asked again after its rest
Fills DIR with orig.*, inst.*, acapella.* (what really exists), voice.flac where orig minus inst is a stem, and card.json, which is also the last line printed.
card.voice is the proven best way to the voice: "acapella", "subtract" (orig minus inst, see subtract.py) or "split".
Nothing is taken at its word: every file is lined up with the original and measured, and the original itself with the label's
own 30-second sample. What a splitter made is named as that and not kept. Only what a site gives away without a login is used."""

import argparse, json, os, re, shutil, sys, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
import numpy as np
import zhconv
from scipy import signal
from yt_dlp import YoutubeDL
from yt_dlp.networking import Request
from subtract import SPLIT, band, check, db, line_up, load, phase, stft, tone, voice

HERE = os.path.dirname(os.path.abspath(__file__))
Q = 16000  # the rate the checks are made at
ACA = r"干声|清唱|人声|分轨|acapp?ell?a|a cappella|vocals? only|vocal track|isolated|multitrack|(?<![a-z])stems?(?![a-z])"
INST = r"伴奏|伴唱|无人声|消音|instrumental|off ?vocal|karaoke|ktv|卡拉|backing track|(?<![a-z])inst(?![a-z])|纯音乐"
SHOW = r"装备|大声听|录音棚|试听|环绕|车载|耳机|沉浸|hi-?fi|音响|全景声|8d|3d"  # played through somebody's effects
KEYS = r"降\s*[\d一二三四五六]|升\s*[\d一二三四五六]|[+-]\d\s*(key|调)|变调|降调|升调|男调|女调|男版|女版|dj|remix|慢速|0\.\d+x|1\.\d+x|倍速|钢琴|吉他|piano|guitar|教学|鼓谱|萨克斯|古筝|八音盒"
LOSSLESS = {"flac", "alac", "wavpack", "ape", "pcm_s16le", "pcm_s24le"}
RESTS = "rests.json"  # beside the shared pace of Bilibili's search: site -> when it may be asked again, kept between runs
lock = threading.Lock()
one = threading.Lock()  # one measurement at a time, so that the Mac stays free for its owner
say = lambda *x: print(*x, file=sys.stderr, flush=True)


def rests():
    try:
        return json.load(open(RESTS))
    except (OSError, ValueError):
        return {}


def tired(site, e):
    """A site that asks for a pause, or wants to see a person, gets its rest; the others are asked."""
    if re.search(r"\b(412|429)\b|not a bot", str(e)):
        with lock:
            r = rests() | {site: time.time() + 1200}
            with open(RESTS, "w") as f:
                json.dump(r, f)
        say(f"{site} asks for a rest")


rested = lambda site: time.time() >= rests().get(site, 0)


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
        s.flat = lambda x: zhconv.convert(s.find["flat"](x), "zh-cn")
        plain = [re.sub(r"[(（\[【].*?[)）\]】]", "", x) for x in title.split("/")]
        s.names = [x for x in dict.fromkeys(s.flat(y) for t in plain for y in (t, re.sub(r"(19|20)\d\d\s*$", "", t))) if x] or [s.flat(title)]
        s.by = [x for x in (s.flat(y) for y in re.split(r"[&/,、()（）;+]|\bft\.?|\bfeat\.?", artist)) if x]
        s.ask = plain[0].strip() or title
        s.star = re.split(r"[/、,(（;]", artist)[0].strip()

    named = lambda s, e: any(n in s.flat(e["title"]) for n in s.names)
    theirs = lambda s, e: any(n in s.flat(e["title"]) + s.flat(e["by"]) for n in s.by)

    def look(s):
        """Everything the open sites have under this name: [{title, by, sec, url, site}]."""
        f, west = s.find, s.ask.isascii()
        T, A = s.ask, s.star
        sung, band_, bare = (f"{A} {T} studio acapella", f"{A} {T} official instrumental", f"{A} {T}") if west else (f"{A} {T} 干声 清唱", f"{A} {T} 伴奏", f"{A} {T}")
        # one thread a site, so that no site is asked two things at once
        asks = dict(
            YouTube=(f["youtube"], [bare, band_, sung]),
            Bilibili=(f["bilibili"], [f"{bare} 无损", f"{A} {T} 原版伴奏", *([f"{A} {T} 干声 分轨"] if not west else [sung])]),
            SoundCloud=(f["soundcloud"], [bare, f"{A} {T} acapella" if west else band_]),
            Kugou=(s.kugou, [bare, f"{T} {A} 伴奏"]),
            Kuwo=(f["kuwo"], [bare, f"{T} 伴奏"]),
            NetEase=(f["netease"], [bare, f"{T} 伴奏"]),
        )
        got = {}

        def site(name):
            fn, qs = asks[name]
            for q in qs:
                if not rested(name):
                    s.missed.append(name)
                    return
                try:
                    for e in fn(q):
                        if e and e.get("url") and e.get("duration"):
                            got.setdefault(e["url"], dict(title=e.get("title") or "", by=e.get("channel") or e.get("uploader") or "", sec=float(e["duration"]), url=e["url"], site=name))
                except Exception as x:
                    tired(name, x)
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
                tired("Bilibili", x)
        return out

    def kugou(s, q):
        """Kugou's phone page plays what it gives away for free; the rest answers 需要付费 (to be paid for) and is left alone."""
        with YoutubeDL(s.find["quiet"]) as y:
            r = json.load(y.urlopen(Request("http://mobilecdn.kugou.com/api/v3/search/song?" + urlencode(dict(format="json", keyword=q, page=1, pagesize=20, showtype=1)))))
        for x in r["data"]["info"]:
            if (x.get("privilege") or 0) < 10:
                by, _, t = re.sub(r"<[^>]+>", "", x["filename"]).partition(" - ")
                yield dict(title=t or by, channel=by if t else "", duration=x["duration"], url="kugou:" + x["hash"])

    def opened(s, url):
        if url.startswith("kugou:"):
            with YoutubeDL(s.find["quiet"]) as y:
                u = json.load(y.urlopen(Request("http://m.kugou.com/app/i/getSongInfo.php?cmd=playInfo&hash=" + url[6:]))).get("url")
            if not u:
                raise ValueError("Kugou does not give this one away")
            return u
        return s.find["opened"](url)

    def fetch(s, e, d, n):
        """Downloads a candidate, once. e gains file, codec, kbps, top_hz and its sound at the low rate."""
        if "file" in e or "bad" in e:
            return "file" in e
        try:
            if not rested(e["site"]):
                raise ValueError(f"{e['site']} is resting")
            for kind in ("bestaudio/best", "bestaudio[ext=m4a]/worst"):  # a video whose one file is refused may give its other
                try:
                    with YoutubeDL({**s.find["quiet"], "extract_flat": False, "ignoreerrors": False, "noplaylist": True, "fixup": "never", "format": kind, "outtmpl": os.path.join(d, f"{n}.%(ext)s"), "overwrites": True}) as y:
                        r = y.extract_info(s.opened(e["url"]), download=True)
                        r = r["entries"][0] if r.get("entries") else r
                        e["file"] = y.prepare_filename(r)
                    break
                except Exception as x:
                    if "403" not in str(x) or kind.endswith("worst"):
                        raise
            with one:
                facts(e)
            if e["site"] in ("Kugou", "Kuwo", "NetEase") and abs(e["real_sec"] - e["sec"]) > 8:
                raise ValueError("only a preview")
            return True
        except Exception as x:
            tired(e["site"], x)
            e.pop("file", None)
            e["bad"] = str(x)[:120]
            return False

    def sample(s):
        """The label's own 30 seconds of the song, from Apple's or Deezer's open search: what the original must match."""
        def ok(t, by, n):
            t = s.flat(re.sub(r"[(（\[【].*?[)）\]】]", "", t)), t
            return t[0] in s.names and any(x in s.flat(by) or s.flat(by) in x for x in s.by if by) and (not s.sec or abs(n - s.sec) <= 4) and not re.search(INST + "|" + KEYS + "|live|现场", t[1].lower())

        with YoutubeDL(s.find["quiet"]) as y:
            for where in ("us", "tw", "hk", "cn") if not s.ask.isascii() else ("us", "gb"):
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


def facts(e):
    """Codec, bit rate, its sound at the low rate, and the highest pitch really there: a lossless file that stops at 16 kHz was an mp3 once."""
    import av

    with av.open(e["file"]) as c:
        a = c.streams.audio[0]
        n = float(c.duration or 0) / 1e6 or float((a.duration or 0) * a.time_base)
        e |= dict(codec=a.codec_context.name.replace("mp3float", "mp3"), kbps=round(os.path.getsize(e["file"]) * 8 / 1000 / max(n, 1)), real_sec=round(n, 1))
    x = load(e["file"], 3 * Q, 1)[:, 0]
    e["low"] = signal.resample_poly(x, 1, 3).astype("f4")[:, None]
    x = x[len(x) // 4 : len(x) // 4 + 3 * Q * 60]
    p = np.abs(np.fft.rfft(x[: len(x) // 4096 * 4096].reshape(-1, 4096) * np.hanning(4096), axis=1)) ** 2
    p = db(np.percentile(p, 95, axis=0))[: 2048 // 8 * 8].reshape(-1, 8).mean(1)
    on = np.where(p > p.max() - 85)[0]
    e["top_hz"] = int(round((on[-1] + 1) * 48000 / 4096 * 8, -2))


def alone(f):
    def g(*a):
        with one:
            return f(*a)

    return g


check, voice = alone(check), alone(voice)


@alone
def alike(a, b):
    """How little is left, in dB, of a when b, moved onto its clock, is taken away: two copies of one recording. 0: not alike."""
    l = line_up(a, b, Q)
    if not l:
        return 0.0
    A, B = stft(a, Q), stft(l[0], Q)
    on = np.abs(B).sum((0, 1)) > 0
    if on.sum() < 50:
        return 0.0
    R = A - tone(A, B, on) * B
    return round(float(db((np.abs(R[:, :, on]) ** 2).sum() / (np.abs(A[:, :, on]) ** 2).sum())), 1)


@alone
def sung(a, v):
    """Is v the voice alone, out of the song a? Real, a splitter's, or neither."""
    l = line_up(a, v, Q)
    if not l:
        return dict(real=False, why="does not line up: sung again, or another cut")
    A, V = stft(a, Q), stft(l[0], Q)
    k = band(215, 4950)
    mv = np.abs(V[k])
    top = mv > np.percentile(mv, 98)
    V *= float(np.median(np.abs(A[k])[top] / mv[top]))
    ev = db((np.abs(V[k]) ** 2).sum((0, 1)))
    on = ev > np.percentile(ev, 95) - 20
    left = float(db((np.abs((A - V)[k]) ** 2).sum() / (np.abs(A[k]) ** 2).sum()))
    ph = phase(A, V, on)
    how = l[1] | dict(phase=ph, sung_sec=round(float(on.sum() / len(on) * len(a) / Q), 1))
    if left < -10:
        return how | dict(real=False, why="it is the whole song, not the voice alone")
    if ph is None or ph > SPLIT:
        return how | dict(real=False, why="a splitter made it" if ph else "too little voice to tell")
    return how | dict(real=True, why="lines up, and its waves are its own")


FILE = ("url", "title", "by", "site", "codec", "kbps", "top_hz")


def stems(title, artist, sec, out, src):
    global RESTS
    t0, RESTS = time.time(), os.path.join(src, "rests.json")
    s = Song(title, artist, sec, src)
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):  # of a run that was stopped
        if f.startswith("part-"):
            shutil.rmtree(os.path.join(out, f))
    card = dict(title=title, artist=artist, sec=sec, files={}, voice="split", seen=[])
    with tempfile.TemporaryDirectory(prefix="part-", dir=out) as d, ThreadPoolExecutor(3) as pool:
        ref = pool.submit(s.sample)
        every = s.look()
        ref = ref.result()
        if ref:
            e = dict(url=ref["url"])
            try:
                with YoutubeDL({**s.find["quiet"], "outtmpl": f"{d}/ref.%(ext)s", "fixup": "never", "extract_flat": False, "ignoreerrors": False}) as y:
                    e["file"] = y.prepare_filename(y.extract_info(ref["url"], download=True))
                e["low"] = load(e["file"], Q, 1)
                card["sample"] = ref
            except Exception as x:
                say("sample", str(x)[:100])
                ref = None
        low = lambda e: s.find["low"](e["title"])
        other = lambda e: set(re.findall(s.find["OTHER"], low(e))) - s.find["asked"]
        named = [e for e in every if s.named(e)]
        far = lambda e: abs(e["sec"] - s.sec) if s.sec else 0
        official = lambda e: bool(re.search(r"- topic$|official|官方|原版", (e["by"] + " " + e["title"]).lower()))

        # 3 first, since everything else is measured against it: the original recording
        def rank(e):
            if re.search(ACA + "|" + INST, low(e)) or other(e) or far(e) > 15 or e["sec"] < 45:
                return None
            r = 3 * s.theirs(e) + 2 * official(e) - far(e) / 5 - 4 * bool(re.search(SHOW, low(e))) + 1.5 * bool(re.search("无损|flac|hi-?res", low(e)))
            return r + dict(YouTube=1.5, Bilibili=1, SoundCloud=0.5).get(e["site"], 0) if s.theirs(e) or r > 1.5 else None

        l = sorted([(rank(e), i, e) for i, e in enumerate(named) if rank(e) is not None], key=lambda x: -x[0])
        # not all from one site, which may have one bad copy many times over
        pick, count = [], {}
        for _, _, e in l:
            if count.setdefault(e["site"], 0) < 2:
                count[e["site"]] += 1
                pick.append(e)
        pick = pick[:5]
        list(pool.map(lambda x: s.fetch(x[1], d, f"o{x[0]}"), enumerate(pick)))
        have = [e for e in pick if "file" in e]
        for e in have:
            if ref:
                e["match_db"] = alike(load_ref(ref, d), e["low"])
            else:
                e["match_db"] = min([alike(x["low"][Q * 20 : Q * 80], e["low"]) for x in have if x is not e and len(x["low"]) > Q * 90] or [0.0])
        good = [e for e in have if e["match_db"] <= -6]
        if ref:
            proof = f"lines up with {ref['by']}'s own sample of it"
        else:
            proof = "two or more copies are the same recording"
            if not good and have:
                good, proof = have[:1], "by its name and length only"
        for e in have:
            if e not in good:
                card["seen"].append(dict(kind="orig", title=e["title"], url=e["url"], why=f"not the recording: {e['match_db']} dB"))
        # the cleanest copy: closest to the label's sample, and where two are as close, the one that reaches higher
        clean = lambda e: (e["codec"] in LOSSLESS and e["top_hz"] >= 19000, min(-e["match_db"], 24) + min(e["top_hz"], 20000) / 2000 + 1.5 * official(e))
        good.sort(key=clean, reverse=True)
        if good:
            o = good[0]
            insts = sorted([e for e in named if re.search(INST, low(e)) and not re.search(KEYS, re.sub("|".join(map(re.escape, [title.lower()])), "", low(e))) and far(e) <= 25 and 45 < e["sec"] < 900 and (s.theirs(e) or far(e) <= 4)],
                key=lambda e: -(3 * s.theirs(e) + 2 * official(e) - far(e) / 6 - 2 * bool(re.search("消音|去人声|去除人声|ai", low(e)))))[:7]
            acas = sorted([e for e in named if re.search(ACA, low(e)) and not re.search(r"伴奏|cover|翻唱|dj|remix", low(e)) and far(e) <= 40 and s.theirs(e)], key=lambda e: far(e))[:3]
            list(pool.map(lambda x: s.fetch(x[1], d, x[0]), [(f"i{i}", e) for i, e in enumerate(insts)] + [(f"a{i}", e) for i, e in enumerate(acas)]))
            for e in insts:
                if "file" in e:
                    e["how"] = check(o["low"], e["low"], Q)
            fine = sorted([e for e in insts if e.get("how", {}).get("stem")], key=lambda e: e["how"]["left_db"] - min(e["top_hz"], 20000) / 4000)  # 4 kHz more is worth a decibel
            if fine:  # the pair that cancels best, among the clean copies of the original
                best = fine[0]
                for x in good[1:3]:
                    h = check(x["low"], best["low"], Q)
                    if h["stem"] and h["left_db"] < best["how"]["left_db"] - 0.7:
                        o, best["how"] = x, h
                card["voice"] = "subtract"
                put(card, "inst", best, d, out, kind="official", why="cancels, and is no splitter's work", **{k: best["how"][k] for k in ("left_db", "phase", "still_sec", "offset", "ppm")})
            for e in insts:
                if not (fine and e is fine[0]):
                    h = e.get("how", {})
                    kind = "fan-made with a splitter" if (h.get("phase") or 0) > SPLIT else None
                    card["seen"].append(dict(kind="inst", title=e["title"], by=e["by"], url=e["url"], why=h.get("why") or e.get("bad"), **{k: h[k] for k in ("left_db", "phase") if h.get(k) is not None}, **({"made": kind} if kind else {})))
            for e in acas:
                if "file" in e:
                    e["how"] = sung(o["low"], e["low"])
                h = e.get("how", {})
                if h.get("real") and "acapella" not in card["files"]:
                    card["voice"] = "acapella"
                    put(card, "acapella", e, d, out, kind="real", why=h["why"], phase=h["phase"], offset=h["offset"], ppm=h["ppm"])
                else:
                    card["seen"].append(dict(kind="acapella", title=e["title"], by=e["by"], url=e["url"], why=h.get("why") or e.get("bad"), **({"phase": h["phase"]} if h.get("phase") is not None else {})))
            put(card, "orig", o, d, out, proof=proof, match_db=o["match_db"], official=official(o))
    if "inst" in card["files"]:  # the voice itself, at full quality: its own reading decides
        h = voice(*(f"{out}/{card['files'][f]['file']}" for f in ("orig", "inst")), f"{out}/voice.flac")
        card["files"]["inst"] |= {k: h[k] for k in ("left_db", "left_by_hz", "phase", "still_sec") if k in h}
        if h["stem"]:
            card["files"]["voice"] = dict(file="voice.flac", made="orig minus inst", left_db=h["left_db"], after_db=h["after_db"], reach_hz=h["reach_hz"])
        else:
            card |= dict(voice="acapella" if "acapella" in card["files"] else "split", why=h["why"])
            if os.path.exists(f"{out}/voice.flac"):
                os.remove(f"{out}/voice.flac")
    if s.missed:
        card["missed"] = sorted(set(s.missed))  # sites that did not answer: worth asking again
    card["took"] = round(time.time() - t0)
    with open(f"{out}/card.json.new", "w") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(f"{out}/card.json.new", f"{out}/card.json")
    return card


def load_ref(ref, d):
    if "low" not in ref:
        ref["low"] = load(next(os.path.join(d, f) for f in os.listdir(d) if f.startswith("ref.")), Q, 1)
    return ref["low"]


def put(card, part, e, d, out, **more):
    """Keeps a file as DIR/part.*, in the place of an older one."""
    for f in os.listdir(out):
        if f.startswith(part + "."):
            os.remove(os.path.join(out, f))
    name = part + os.path.splitext(e["file"])[1]
    shutil.copyfile(e["file"], os.path.join(out, name))
    card["files"][part] = dict(file=name, **{k: e[k] for k in FILE}, sec=e["real_sec"], **more)


def library(L, wait):
    global RESTS
    RESTS, asked = f"{L}/src/rests.json", {}
    read = lambda f: json.load(open(f)) if os.path.exists(f) else {}
    end, busy, mine = time.time() + wait, set(), threading.Lock()

    song = lambda r: r and (r.get("title"), r.get("artist"))

    def todo():
        """The next song without a card, or else one that a site still owes an answer."""
        try:
            rows = read(f"{L}/origin.json") | read(f"{L}/orig/more.json")
        except ValueError:  # being written
            return None
        again = None
        for k, r in rows.items():
            if k in busy or not r.get("title") or any(song(rows.get(q)) == song(r) for q in busy):
                continue
            c = read(f"{L}/orig/{k}/card.json")
            if not c or (c["title"], c["artist"]) != (r["title"], r.get("artist") or ""):
                return k, r, rows
            if not again and c.get("missed") and c["voice"] == "split" and asked.get(k, 0) < 2 and all(map(rested, c["missed"])):
                again = k, r, rows
        if again:
            asked[again[0]] = asked.get(again[0], 0) + 1
        return again

    def seat():
        while True:
            with mine:
                x = todo()
                if x:
                    busy.add(x[0])
            if not x:
                if time.time() > end:
                    return
                time.sleep(15)
                continue
            k, r, rows = x
            out = f"{L}/orig/{k}"
            try:
                # the same song under another mix: one folder, and a card that points to it
                twin = next((q for q, c in rows.items() if q != k and song(c) == song(r) and os.path.exists(f"{L}/orig/{q}/card.json") and "same" not in read(f"{L}/orig/{q}/card.json")), None)
                if twin:
                    os.makedirs(out, exist_ok=True)
                    json.dump(dict(title=r["title"], artist=r.get("artist") or "", same=twin), open(f"{out}/card.json", "w"), ensure_ascii=False)
                    say(k, r["title"], "-> the same as", twin)
                else:
                    c = stems(r["title"], r.get("artist") or "", r.get("sec") or 0, out, f"{L}/src")
                    i = c["files"].get("inst") or {}
                    print(time.strftime("%-I:%M %p"), k, r["title"], "/", (r.get("artist") or "")[:20], "->", c["voice"], "|", ", ".join(c["files"]) or "nothing", "|", i.get("left_db", ""), "|", c["took"], "s", *c.get("missed", []), flush=True)
            except Exception as e:
                print(time.strftime("%-I:%M %p"), k, r["title"], "!!", type(e).__name__, str(e)[:200], flush=True)
            finally:
                if os.path.exists(f"{out}/card.json"):
                    busy.discard(k)

    T = [threading.Thread(target=seat) for _ in range(2)]
    for t in T:
        t.start()
    for t in T:
        t.join()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("title", "artist", "out", "library"):
        ap.add_argument(f"--{k}", default="")
    ap.add_argument("--sec", type=float, default=0)
    ap.add_argument("--wait", type=float, default=0)
    p = ap.parse_args()
    if p.library:
        library(os.path.abspath(p.library), p.wait)
    elif p.title and p.out:
        src = os.path.abspath(os.path.join(p.out, "..", "..", "src"))  # Bilibili's shared pace is kept there
        c = stems(p.title, p.artist, p.sec, p.out, src if os.path.isdir(src) else p.out)
        print(json.dumps(c, ensure_ascii=False))
        sys.exit(0 if c["files"] else 1)
    else:
        ap.error("--title and --out, or --library")
