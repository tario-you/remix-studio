# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["yt-dlp", "numpy", "scipy", "av", "soundfile", "zhconv"]
# ///
"""a real song's name -> its cleanest sources: every real stem that exists, and the original recording.
stems.py --title T --artist A [--sec LENGTH] [--mix OUR_COPY] --out DIR
stems.py --library LIB [--wait SECONDS]  every song of LIB/origin.json (and of LIB/orig/more.json, for others), two at a time,
as they are named: into LIB/orig/KEY, or LIB/orig/KEY/0, /1... where the row has "parts", a mix made of several songs.
What a resting site could not answer is asked again after its rest.
Fills DIR with orig.*, each real stem under its own name (instrumental.*, lead-voice.*, backing-voices.*, drums.*...), voice.flac
where the original minus its instrumental is a stem, and card.json, which is also the last line printed. card.stems lists them;
card.voice is the proven best way to the voice: "acapella", "subtract" (use voice.flac) or "split" (nothing real was found).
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
LIVE = r"歌切|切片|歌回|直播|翻唱|翻自|弹唱|cover"  # sung again by somebody else
ONLY = r"only|(?<![a-z])stems?(?![a-z])|isolated|分轨|单轨|音轨|multitrack|干声"
KINDS = (  # what a title says a file is, the first that fits; it is believed once measured
    ("instrumental-with-backing-voices", r"和声伴奏|带和声|有和声|和声版伴奏|with backing"),
    ("instrumental", INST),
    ("backing-voices", r"和声|和音|backing vocals?|harmon(y|ies)"),
    ("drums", rf"^(?=.*({ONLY}))(?=.*(鼓|drums?))"),
    ("bass", rf"^(?=.*({ONLY}))(?=.*(贝斯|贝司|(?<![a-z])bass))"),
    ("synths", rf"^(?=.*({ONLY}))(?=.*(合成器|synth))"),
    ("guitar", rf"^(?=.*({ONLY}))(?=.*(吉他|guitar))"),
    ("lead-voice", ACA),
)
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
            YouTube=(f["youtube"], [bare, band_, sung, f"{A} {T} stems isolated drums bass"]),
            Bilibili=(f["bilibili"], [f"{bare} 无损", f"{A} {T} 原版伴奏", *([f"{A} {T} 干声 分轨"] if not west else [sung])]),
            SoundCloud=(f["soundcloud"], [bare, f"{A} {T} acapella" if west else band_]),
            Kugou=(s.kugou, [bare, f"{T} {A} 伴奏"]),
            Kuwo=(f["kuwo"], [bare, f"{T} 伴奏"]),
            NetEase=(s.netease, [bare, f"{T} 伴奏 {A}"]),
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

    def netease(s, q):
        """NetEase's whole list for this name, the paid ones too: its song page plays what is free. An instrumental there is often
        the same release as the song, by the same names and as long to the millisecond."""
        with YoutubeDL(s.find["quiet"]) as y:
            r = json.load(y.urlopen(Request("https://music.163.com/api/search/get?" + urlencode(dict(s=q, type=1, limit=30)), headers={"Referer": "https://music.163.com/"})))
        for x in (r.get("result") or {}).get("songs") or []:
            yield dict(title=x["name"], channel="/".join(n["name"] for n in x["artists"]), duration=x["duration"] / 1000, url=f"https://music.163.com/song?id={x['id']}")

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
            return t[0] in s.names and any(x in s.flat(by) or s.flat(by) in x for x in s.by if by) and (not s.sec or abs(n - s.sec) <= 4) and not re.search(INST + "|" + KEYS + "|" + LIVE + "|live|现场", t[1].lower())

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
def piece(a, v):
    """Is v one part of the song a, a voice, drums, a bass? Real, a splitter's, or neither."""
    l = line_up(a, v, Q)
    if not l:
        return dict(real=False, why="does not line up: sung or played again, or another cut")
    A, V = stft(a, Q), stft(l[0], Q)
    k = band(215, 4950)
    mv = np.abs(V[k])
    top = mv > np.percentile(mv, 98)
    V *= float(np.median(np.abs(A[k])[top] / mv[top]))
    ev = db((np.abs(V[k]) ** 2).sum((0, 1)))
    on = ev > np.percentile(ev, 95) - 20
    left = float(db((np.abs((A - V)[k]) ** 2).sum() / (np.abs(A[k]) ** 2).sum()))
    ph = phase(A, V, on)
    how = l[1] | dict(phase=ph, heard_sec=round(float(on.sum() / len(on) * len(a) / Q), 1))
    if left < -10:
        return how | dict(real=False, why="it is the whole song, not a part of it")
    if ph is None or ph > SPLIT:
        return how | dict(real=False, why="a splitter made it" if ph else "too little of it to tell")
    return how | dict(real=True, why="lines up, and its waves are its own")


def same_as(mix, low):
    """How like our own copy of the mix this original is, 0 to 1. Above 0.95 it is the same recording, not a cleaner original."""
    return round(max(0.0, 1 - 10 ** (alike(load(mix, Q, 1), low) / 10)) ** 0.5, 3)


FILE = ("url", "title", "by", "site", "codec", "kbps", "top_hz")
NUMBERS = ("left_db", "left_by_hz", "phase", "still_sec", "offset", "ppm")


def stems(title, artist, sec, out, src, mix=""):
    global RESTS
    t0, RESTS = time.time(), os.path.join(src, "rests.json")
    s = Song(title, artist, sec, src)
    os.makedirs(out, exist_ok=True)
    for f in os.listdir(out):  # of a run that was stopped
        if f.startswith("part-"):
            shutil.rmtree(os.path.join(out, f))
    card = dict(title=title, artist=artist, sec=sec, voice="split", orig=None, stems=[], seen=[])
    with tempfile.TemporaryDirectory(prefix="part-", dir=out) as d, ThreadPoolExecutor(3) as pool:
        ref = pool.submit(s.sample)
        every = s.look()
        ref, ref_low = ref.result(), None
        if ref:
            try:
                with YoutubeDL({**s.find["quiet"], "outtmpl": f"{d}/ref.%(ext)s", "fixup": "never", "extract_flat": False, "ignoreerrors": False}) as y:
                    ref_low = load(y.prepare_filename(y.extract_info(ref["url"], download=True)), Q, 1)
                card["sample"] = ref
            except Exception as x:
                say("sample", str(x)[:100])
        for i, e in enumerate(every):
            e["n"], e["low_title"] = i, s.find["low"](e["title"])
            e["kind"] = next((k for k, r in KINDS if re.search(r, e["low_title"])), None)
            # what the title says beyond the song's own name
            e["more"] = e["low_title"].replace(s.find["low"](title), " ").replace(s.find["low"](s.ask), " ")
        named = [e for e in every if s.named(e) and not re.search(LIVE, e["more"])]
        far = lambda e, n=0: abs(e["sec"] - (n or s.sec)) if n or s.sec else 0
        official = lambda e: bool(re.search(r"- topic$|official|官方|原版", (e["by"] + " " + e["title"]).lower()))
        listed = lambda e: e["site"] == "NetEase" and s.theirs(e) and far(e) <= 2  # under the singer's name in a shop's own list
        get = lambda l: list(pool.map(lambda e: s.fetch(e, d, f"{e['n']}"), l))
        turned = lambda e, **more: card["seen"].append({k: v for k, v in dict(kind=e["kind"] or "orig", title=e["title"], by=e["by"], url=e["url"], **more).items() if v is not None})

        # the original recording first, since everything else is measured against it
        def rank(e):
            if e["kind"] or set(re.findall(s.find["OTHER"], e["low_title"])) - s.find["asked"] or far(e) > 15 or not 45 < e["sec"] < 900:
                return None
            r = 3 * s.theirs(e) + 2 * official(e) + 3 * listed(e) - far(e) / 5 - 4 * bool(re.search(SHOW, e["more"])) + 1.5 * bool(re.search("无损|flac|hi-?res", e["low_title"]))
            return r + dict(YouTube=1.5, Bilibili=1, SoundCloud=0.5).get(e["site"], 0) if s.theirs(e) or r > 1.5 else None

        pick, count = [], {}
        for _, _, e in sorted([(rank(e), -e["n"], e) for e in named if rank(e) is not None], key=lambda x: x[:2], reverse=True):
            if count.setdefault(e["site"], 0) < 2:  # not all from one site, which may have one bad copy many times over
                count[e["site"]] += 1
                pick.append(e)
        good = []
        for group in (pick[:2], pick[2:5]):
            get(group)
            have = [e for e in pick if "low" in e]
            for e in have:
                if "match_db" not in e or ref_low is None:
                    e["match_db"] = alike(ref_low, e["low"]) if ref_low is not None else min([alike(x["low"][Q * 20 : Q * 80], e["low"]) for x in have if x is not e and len(x["low"]) > Q * 90] or [0.0])
            good = [e for e in have if e["match_db"] <= -6 or ref_low is None and listed(e)]
            if any(e["match_db"] <= -15 and (e["kbps"] >= 250 or e["top_hz"] >= 19000) for e in good):
                break
        have = [e for e in pick if "low" in e]
        proof = f"lines up with {ref['by']}'s own sample of it" if ref_low is not None else "listed by NetEase under the singer's name, as long as it should be" if any(map(listed, good)) else "two or more copies are the same recording"
        if not good and have and ref_low is None:
            good, proof = have[:1], "by its name and length only"
        for e in have:
            if e not in good:
                turned(e, why=f"not the recording: {e['match_db']} dB")
        # the cleanest copy: closest to the label's sample, then the one with more in it
        good.sort(key=lambda e: (e["codec"] in LOSSLESS and e["top_hz"] >= 19000, min(-e["match_db"], 24) + min(e["top_hz"], 20000) / 2000 + min(e["kbps"], 320) / 80 + 1.5 * official(e)), reverse=True)
        if good:
            o = good[0]
            # its instrumentals: first those as long as the song itself and by the same names, which are of the same release
            twin = lambda e: s.theirs(e) and far(e, o["real_sec"]) < 0.3
            l = [e for e in named if (e["kind"] or "").startswith("instrumental") and not re.search(KEYS, e["more"]) and far(e, o["real_sec"]) <= 25 and 45 < e["sec"] < 900 and (s.theirs(e) or far(e, o["real_sec"]) <= 4)]
            l.sort(key=lambda e: -(5 * twin(e) + 3 * s.theirs(e) + 2 * official(e) - far(e, o["real_sec"]) / 6 - 2 * bool(re.search("消音|去人声|去除人声|ai", e["more"]))))
            pairs = []
            for group in (l[:2], l[2:5], l[5:8]):
                get(group)
                for e in group:
                    if "low" not in e:
                        turned(e, why=e.get("bad"))
                        continue
                    # each version of the song, the single's, the album's, may be the one it was made with: the pair that cancels best
                    tries = []
                    for x in good[:3]:
                        h = check(x["low"], e["low"], Q)
                        tries.append((h.get("left_db", 0), x["n"], x, h))
                        if h["stem"] and h["left_db"] < -20 or (h.get("phase") or 0) > SPLIT:
                            break
                    _, _, x, h = min(tries, key=lambda t: (not t[3]["stem"], *t[:2]))
                    if h.get("phase") is not None and h["phase"] <= SPLIT and h.get("sung_sec", 0) > 5 and h["left_db"] < -6:
                        pairs.append((h["left_db"] - min(e["top_hz"], 20000) / 4000, e["n"], e, x, h))  # 4 kHz more is worth a decibel
                    else:
                        turned(e, why=h.get("why"), left_db=h.get("left_db"), phase=h.get("phase"), made="with a splitter" if (h.get("phase") or 0) > SPLIT else None)
                if any(p[4]["stem"] and p[4]["left_db"] < -17 for p in pairs):
                    break
            pairs.sort(key=lambda p: p[:2])
            for kind in ("instrumental", "instrumental-with-backing-voices"):
                p = next((p for p in pairs if p[2]["kind"] == kind), None)
                if p:
                    _, _, e, x, h = p
                    if kind == "instrumental" or not card["stems"]:
                        o = x
                    put(card, kind, e, out, why=h["why"], cancels=h["stem"], against=x["url"], **{k: h[k] for k in NUMBERS if k in h})
            for p in pairs:
                if not any(t["url"] == p[2]["url"] for t in card["stems"]):
                    turned(p[2], why="real, and a cleaner one is kept", left_db=p[4]["left_db"], phase=p[4]["phase"])
            # its other parts: voices, drums, bass
            l = sorted([e for e in named if e["kind"] and not e["kind"].startswith("instrumental") and s.theirs(e) and not re.search("remix|dj|cover|教学|伴奏", e["more"]) and far(e, o["real_sec"]) <= 40], key=lambda e: far(e, o["real_sec"]))
            few = {}
            l = [e for e in l if few.setdefault(e["kind"], []).append(e) or len(few[e["kind"]]) <= 2][:8]
            get(l)
            for e in l:
                h = piece(o["low"], e["low"]) if "low" in e else dict(real=False, why=e.get("bad"))
                if h["real"] and not any(t["kind"] == e["kind"] for t in card["stems"]):
                    put(card, e["kind"], e, out, why=h["why"], **{k: h[k] for k in NUMBERS if k in h})
                else:
                    turned(e, why=h["why"], phase=h.get("phase"), made="with a splitter" if (h.get("phase") or 0) > SPLIT else None)
            card["orig"] = put({"stems": []}, "orig", o, out, proof=proof, match_db=o["match_db"], official=official(o) or listed(o))
            if mix:
                card["mix_match"] = same_as(mix, o["low"])
                card["same_recording"] = card["mix_match"] > 0.95
    # the voices themselves, at full quality: their own reading decides
    of = {t["kind"]: t for t in card["stems"]}
    plain, both = of.get("instrumental"), of.get("instrumental-with-backing-voices")
    for kind, a, b in (("lead-and-backing-voices" if both else "voice", card["orig"], plain), ("lead-voice", card["orig"], both), ("backing-voices", both, plain)):
        if a and b and b.get("cancels") and kind not in of:
            f = "voice.flac" if a is card["orig"] and (b is plain or not plain) else f"{kind}.flac"
            h = voice(f"{out}/{a['file']}", f"{out}/{b['file']}", f"{out}/{f}")
            b |= {k: h[k] for k in NUMBERS if k in h} if a is card["orig"] else {}
            if h["stem"]:
                card["stems"].append(dict(file=f, kind=kind, made=f"{a['file']} minus {b['file']}", url=a["url"], title=a["title"], by=a["by"], sec=a["sec"], top_hz=h["reach_hz"], real=True, left_db=h["left_db"], after_db=h["after_db"]))
            else:
                b |= dict(cancels=False, why=h["why"])
                if os.path.exists(f"{out}/{f}"):
                    os.remove(f"{out}/{f}")
    card["voice"] = "acapella" if "lead-voice" in of else "subtract" if any(t["file"] == "voice.flac" for t in card["stems"]) else "split"
    if s.missed:
        card["missed"] = sorted(set(s.missed))  # sites that did not answer: worth asking again
    card["took"] = round(time.time() - t0)
    keep(card, out)
    return card


def keep(card, out):
    x = json.dumps(card, ensure_ascii=False, indent=1)
    with open(f"{out}/card.json.new", "w") as f:
        f.write(x)
    os.replace(f"{out}/card.json.new", f"{out}/card.json")


def put(card, part, e, out, **more):
    """Keeps a file as DIR/part.*, in the place of an older one, and lists it."""
    for f in os.listdir(out):
        if f.startswith(part + "."):
            os.remove(os.path.join(out, f))
    name = part + os.path.splitext(e["file"])[1]
    shutil.copyfile(e["file"], os.path.join(out, name))
    card["stems"].append(dict(file=name, kind=part, real=True, **{k: e[k] for k in FILE}, sec=e["real_sec"], **more))
    return card["stems"][-1]


def library(L, wait):
    global RESTS
    RESTS, asked = f"{L}/src/rests.json", {}
    read = lambda f: json.load(open(f)) if os.path.exists(f) else {}
    end, busy, mine = time.time() + wait, {}, threading.Lock()
    song = lambda r: (r.get("title"), r.get("artist") or "")
    card = lambda where: read(f"{L}/orig/{where}/card.json")

    def jobs():
        """[(folder, the mix it is for, song)]: a mix of several songs has a folder for each."""
        try:
            rows = read(f"{L}/orig/more.json") | read(f"{L}/origin.json")
        except ValueError:  # being written
            return []
        return [(f"{k}/{n}" if r.get("parts") else k, k, p) for k, r in rows.items() for n, p in enumerate(r.get("parts") or [r]) if p.get("title")]

    def todo(l):
        """The next song without a card, or else one that a site still owes an answer."""
        again = None
        for j in l:
            where, _, r = j
            if where in busy or asked.get(where, 0) > 2 or song(r) in busy.values():
                continue
            c = card(where)
            if song(c) != song(r):
                return j
            if not again and c.get("missed") and c.get("voice") == "split" and all(map(rested, c["missed"])):
                again = j
        return again

    def work(where, key, r, l):
        out = f"{L}/orig/{where}"
        mix = next((f"{L}/src/{f}" for f in os.listdir(f"{L}/src") if f.startswith(key + ".") and not f.endswith((".json", ".part"))), "")
        old = card(key)
        if where == f"{key}/0" and song(old) == song(r):  # it was found before the mix turned out to have more songs in it
            os.makedirs(out, exist_ok=True)
            for f in os.listdir(f"{L}/orig/{key}"):
                if os.path.isfile(f"{L}/orig/{key}/{f}"):
                    os.replace(f"{L}/orig/{key}/{f}", f"{out}/{f}")
            return "moved", card(where)
        # the same song in another mix: one folder, and a card that points to it
        for w, _, q in l:
            c = card(w) if w != where and song(q) == song(r) else {}
            if song(c) == song(r) and "same" not in c and not c.get("missed"):
                os.makedirs(out, exist_ok=True)
                p = dict(title=r["title"], artist=r.get("artist") or "", same=w, voice=c["voice"])
                if c.get("orig") and mix:
                    p["mix_match"] = same_as(mix, load(f"{L}/orig/{w}/{c['orig']['file']}", Q, 1))
                    p["same_recording"] = p["mix_match"] > 0.95
                keep(p, out)
                return f"the same as {w}", c
        return "", stems(r["title"], r.get("artist") or "", r.get("sec") or 0, out, f"{L}/src", mix)

    def seat():
        while True:
            with mine:
                l = jobs()
                j = todo(l)
                if j:
                    busy[j[0]] = song(j[2])
                    asked[j[0]] = asked.get(j[0], 0) + 1
            if not j:
                if time.time() > end:
                    return
                time.sleep(15)
                continue
            where, key, r = j
            now = lambda: time.strftime("%-I:%M %p")
            try:
                how, c = work(where, key, r, l)
                print(now(), where, r["title"], "/", (r.get("artist") or "")[:20], "->", how or c["voice"], "|", ", ".join(f"{t['kind']} {t.get('left_db', '')}" for t in c["stems"]) or ("orig" if c["orig"] else "nothing"), "|", "same recording" if c.get("same_recording") else "", c.get("took"), "s", *c.get("missed", []), flush=True)
                if where != key:
                    parts = [p | dict(n=n, **{k: card(f"{key}/{n}").get(k) for k in ("voice", "same", "same_recording")}, stems=[t["kind"] for t in card(f"{key}/{n}").get("stems", [])]) for n, p in enumerate(q for w, k, q in l if k == key)]
                    keep(dict(parts=parts), f"{L}/orig/{key}")
            except Exception as e:
                print(now(), where, r["title"], "!!", type(e).__name__, str(e)[:200], flush=True)
            finally:
                busy.pop(where, None)

    T = [threading.Thread(target=seat) for _ in range(2)]
    for t in T:
        t.start()
    for t in T:
        t.join()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("title", "artist", "out", "library", "mix"):
        ap.add_argument(f"--{k}", default="")
    ap.add_argument("--sec", type=float, default=0)
    ap.add_argument("--wait", type=float, default=0)
    p = ap.parse_args()
    if p.library:
        library(os.path.abspath(p.library), p.wait)
    elif p.title and p.out:
        src = os.path.abspath(os.path.join(p.out, "..", "..", "src"))  # Bilibili's shared pace is kept there
        c = stems(p.title, p.artist, p.sec, p.out, src if os.path.isdir(src) else p.out, p.mix)
        print(json.dumps(c, ensure_ascii=False))
        sys.exit(0 if c["orig"] else 1)
    else:
        ap.error("--title and --out, or --library")
