# /// script
# requires-python = "==3.12.*"
# dependencies = ["av", "numpy", "pypinyin", "shazamio", "mlx-audio==0.6.11"]
# ///
"""a DJ mix, remix, sped-up or renamed clip -> the original song it was made from.
origin.py --title T --artist A [--file AUDIO] [--voice SPLIT_VOICE] [--sec N]
The last line printed is JSON: {"title","artist","sec","line","how":[...],"sure":0-1,"ways":0-5, "parts":[...], "same_recording"} or {"error"}.
"parts" is every original heard in the mix, with its role and from and to in seconds: a mix can be made of several.
origin.py --library SONGS_DIR [--only KEY ...]  names a whole library into SONGS_DIR/_library/origin.json, a song at a time.

Two ways that do not lean on each other prove a name: the sound (Kugou, NetEase and Shazam name the same song over
several windows) and the words (what a local speech model hears is in that song's published lyric). The clip's own name
only says where to look. Which recording came first is what the catalogs say of it: Kugou and NetEase mark originals."""

import os

for k in ("VECLIB_MAXIMUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ.setdefault(k, "1")  # one core is enough, and leaves the rest
import argparse, asyncio, base64, fcntl, glob, hashlib, html, io, json, math, random, re, sqlite3, subprocess, sys, tempfile, threading, time, unicodedata, wave
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import numpy as np
from pypinyin import lazy_pinyin

ap = argparse.ArgumentParser()
for k in ("title", "artist", "file", "voice", "library"):
    ap.add_argument(f"--{k}", default="")
ap.add_argument("--sec", type=float, default=0)
ap.add_argument("--only", nargs="*", default=[])
ap.add_argument("--heard", default=os.environ.get("REMIX_HEARD", ""))  # a node module with neteaseName(pcm), if there is one
ap.add_argument("--again", action="store_true")  # look again at songs already named
a = ap.parse_args()
note = lambda *x: print(*x, file=sys.stderr, flush=True)

# ---------------------------------------------------------------- names
low = lambda s: unicodedata.normalize("NFKC", s or "").lower()
flat = lambda s: re.sub(r"[\W_]+", "", low(s))
# what an edit adds to a song's name
WORDS = r"(?:氛围|旋律|降调|降速|加速|慢速|变速|混搭|混音|慢摇|动感|高燃|女声|男声|女版|男版|纯享|温柔|破碎|失速|卡点|进行曲|硬曲|节奏|说唱|抒情|伤感|热播|抖音|完整|现场|伴奏|乐器|笛子|尾奏|小八|心动|弹鼓|鼓)+[^\s()|,，]{0,4}?(?:版|dj|remix|混音)?"
LATIN = r"(?<![a-z])(?:(?:single|reset|radio|extended|original|club) (?:version|ver|mix|edit)|explicit|remix(?:ed)?|mix|edit|slowed|sped(?: up| ver\w*)?|reverb|version|ver|live|cover|bootleg|flip|prod[. ][^()]*|feat[. ][^()]*|ft[. ].*|mashup|instrumental|dj[a-z0-9]*)(?![a-z])"
OUT = rf"(?:dj)?{WORDS}|(?:dj)?[ ]*[\d.]+x(?![a-z])|dj[^\s()|,，]{{0,6}}版|dj(?=$|\s)|版本|{LATIN}"
IN = rf"(?:dj|mc)?[ ·.]*[^\s()|,，]{{0,6}}?{WORDS}|(?:dj)?[ ]*[\d.]+x[^\s()|,，]*|dj[^\s()|,，]{{0,6}}版|^[^\s()|,，]{{0,6}}版$|[^\s()|,，]{{0,5}}摇(?:版|dj)?$|dj$|版本|{LATIN}"  # in brackets the words before it belong to the edit too
EDITED = r"(?<![a-z])(?:dj|remix|mix|slowed|sped|nightcore|reverb|cover|live|instrumental|beat|bootleg|flip|edit)(?![a-z])|dj|\d\.\d+x|版|伴奏|慢摇|旋律|翻唱|翻自|现场|串烧|混音|进行曲|纯音乐|片段|铃声|合唱|钢琴|吉他|教学"


def names_in(title):
    """The names a title may hold, the likeliest first: outside its brackets, then inside, edit words taken off."""
    t = low(title).replace("（", "(").replace("）", ")").replace("【", "(").replace("】", ")").replace("[", "(").replace("]", ")")
    out = []
    for cut, p in [(OUT, re.sub(r"\([^)]*\)?", " ", t))] + [(IN, x) for x in re.findall(r"\(([^)]*)\)?", t)]:
        for q in [p] + re.split(r"[|/]|\s\+\s|＋|\+|(?<=[\u4e00-\u9fff])x(?=[\u4e00-\u9fff])", p):
            q = re.sub(r"\s+", " ", re.sub(cut, " ", q)).strip(" -·.~|,，")
            han = bool(re.search(r"[^\x00-\x7f]", q))
            if cut is IN and re.search(r"dj|remix", p) and len(flat(q)) < 5:
                continue  # whose edit it is, not what it is of
            if len(flat(q)) >= (1 if han and cut is OUT else 2 if han else 3) and flat(q) not in map(flat, out):
                out.append(q)
        if cut is OUT and len(l := re.sub(cut, " ", p).split()) >= 3 and all(re.fullmatch(r"[\u4e00-\u9fff]{2,6}", x) for x in l):
            out += l  # three songs in a row
    return out




def joined(title):
    """The songs a title joins with an x or a plus: 幻昼X海誓山盟, 虚拟＋鲸落."""
    t = re.sub(r"[(（\[【].*", "", low(title)).strip()
    l = [x.strip() for x in re.split(r"\s*[+＋]\s*|(?<=[\u4e00-\u9fff])\s*x\s*(?=[\u4e00-\u9fff])", t)]
    l = l if len(l) > 1 else x if len(x := re.sub(OUT, " ", t).split()) > 2 and all(re.fullmatch(r"[\u4e00-\u9fff]{2,6}", y) for y in x) and len({y[0] for y in x}) > 1 else []
    return [x for x in l if re.search(r"[^\W\d]{2}", x)]


core = lambda t: flat((names_in(t) or [t])[0])
who = lambda s: [flat(x) for x in re.split(r"[&/,、\n+]|\bft\.?|\bfeat\.?|\band\b|\(|\)|（|）", low(s)) if flat(x)]
same_who = lambda x, y: any(p == q or (min(len(p), len(q)) > 1 and (p in q or q in p)) for p in who(x) for q in who(y))

# ---------------------------------------------------------------- words, compared by sound: 天份 and 天分 are one
FOLD = [(r"^([zcs])h", r"\1"), (r"ng$", "n"), (r"^l", "n"), (r"^r", "n"), (r"^hu(?=.)", "f"), (r"^ue$|^ve$", "yue")]


def syllable(p):
    for x, y in FOLD:
        p = re.sub(x, y, p)
    return p


@lru_cache(8192)
def tokens(text):
    out = []
    for w in re.findall(r"[\u4e00-\u9fff]+|[a-zа-яё\u00c0-\u024f']+|[\u3040-\u30ff\uac00-\ud7af\u0e00-\u0e7f]|\d+", low(text)):
        out += [syllable(p) for p in lazy_pinyin(w)] if "\u4e00" <= w[0] <= "\u9fff" else [w.strip("'")]
    return tuple(t for t in out if t)


@lru_cache(8192)
def grams(t, n=4):
    # a run said over and over (啊啊啊啊, la la la la) says nothing about which song it is
    return {t[i : i + n] for i in range(len(t) - n + 1) if len(set(t[i : i + n])) > n // 2}


def share(heard, sheet):
    """How much of what is heard is in the sheet: 0 to 1."""
    h, s = grams(tokens(heard)), grams(tokens(sheet))
    # a line or two is a notice or a sample, not a lyric: "instrumental, please enjoy" is on thousands of pages
    return len(h & s) / len(h) if len(h) >= 12 and len(s) >= 20 else 0.0


def named_after(title, sheet):
    """Is the clip named after a line of this lyric? 我能嘤嘤嘤也能冷冰冰 is one of 恋爱吗弟弟."""
    s = " ".join(tokens(sheet))
    return any(len(set(t := tokens(n))) >= 6 and " ".join(t) in s for n in [title] + names_in(title))


def sung(heard, sheet):
    """The line of the sheet that is most clearly heard."""
    h, best = grams(tokens(heard), 3), (0, "")
    for l in sheet.split("\n"):
        g = grams(tokens(l), 3)
        if len(g) >= 3 and not re.search(r"[:：]", l):
            best = max(best, (len(g & h) / len(g) * min(1, len(g) / 5), l.strip()), key=lambda x: x[0])
    return best[1] if best[0] >= 0.5 else ""


# ---------------------------------------------------------------- the open catalogs, each asked gently
db = None  # answers kept, so a second look costs the sites nothing
dbl = threading.Lock()


class Unsure(Exception):
    """An answer to use now and not to keep: some of what it asked went unanswered."""


def kept(key, make):
    if db and not key.endswith(":"):
        with dbl:
            r = db.execute("select v from kept where k=?", (key,)).fetchone()
        if r:
            return json.loads(r[0])
    try:
        v = make()
    except Unsure as e:
        return e.args[0]
    if db and v is not None and not key.endswith(":"):
        with dbl:
            db.execute("insert or replace into kept values(?,?)", (key, json.dumps(v, ensure_ascii=False)))
            db.commit()
    return v


GAP = {"netease": 0.15, "kugou": 0.1, "kugou-sound": 0.12, "netease-sound": 0.25, "lrclib": 0.5, "shazam": 2.5, "qq": 0.4, "apple": 3.2}  # seconds between two asks
turn, locks, rest = {}, {k: threading.Lock() for k in GAP}, {}


def ask(site, url, data=None, **head):
    """One question to a site, in its turn. A site that asks for a pause gets ten minutes of it."""
    if rest.get(site, 0) > time.time():
        return None
    with locks[site]:
        time.sleep(max(0, turn.get(site, 0) + GAP[site] - time.time()))
        turn[site] = time.time()
    for n in range(2):
        try:
            r = urlopen(Request(url, data=data, headers={"User-Agent": "Mozilla/5.0", **{k.replace("_", "-"): v for k, v in head.items()}}), timeout=10).read().decode("utf8", "ignore")
            r = json.loads(re.sub(r"^\w+\(|\);?$", "", r) if r[:1] not in "[{" else r)
            if isinstance(r, dict) and r.get("code") in (-460, -447, 405, 406, 412, 429):
                raise PermissionError(r.get("code"))
            return r
        except Exception as e:
            if isinstance(e, PermissionError) or getattr(e, "code", 0) in (403, 412, 429):
                rest[site] = time.time() + 600
                note(site, "asks for a pause:", e)
                return None
            time.sleep(1 + n)
    return None


def netease(q, lyric=False):
    def make():
        r = ask("netease", "https://music.163.com/api/cloudsearch/pc?" + urlencode(dict(s=q, type=1006 if lyric else 1, limit=15)), Referer="https://music.163.com/")
        if r is None:
            return None
        out = []
        for x in (r.get("result") or {}).get("songs") or []:
            o = x.get("originSongSimpleData")
            out.append(dict(at="netease", id=x["id"], title=x["name"], artist="/".join(n["name"] or "" for n in x["ar"]), sec=round(x["dt"] / 1000), first=x.get("originCoverType") == 1, cover=x.get("originCoverType") in (2, 3), of=o and dict(title=o["name"], artist="/".join(n["name"] for n in o["artists"]), id=o["songId"]), when=x.get("publishTime") or 0, love=(x.get("pop") or 0) / 20, lyric=re.sub(r"<[^>]+>", "", "\n".join(x.get("lyrics") or []))))
        return out

    return kept(f"ne{lyric:d}:{q}", make) or []


def kugou(q, lyric=False):
    def make():
        r = ask("kugou", "http://mobilecdn.kugou.com/api/v3/search/song?" + urlencode(dict(format="json", keyword=q, page=1, pagesize=20)))
        if r is None:
            return None
        out = []
        for x in (r.get("data") or {}).get("info") or []:
            t = x.get("trans_param") or {}
            day = re.search(r"/(20\d{6})", t.get("union_cover") or "")
            out.append(dict(at="kugou", id=x["hash"], title=re.sub(r"<[^>]+>", "", x["songname"]), artist=re.sub(r"<[^>]+>", "", x["singername"]), sec=x["duration"], first=t.get("is_original") == 1, cover=t.get("is_original") == 2, of=None, when=0, day=day and day[1], love=math.log10(1 + (x.get("ownercount") or 0)), lyric=""))
        return out

    return kept(f"kg:{q}", make) or []


def lrclib(q):
    def make():
        r = ask("lrclib", "https://lrclib.net/api/search?" + urlencode(dict(q=q)))
        return None if r is None else [dict(at="lrclib", id=x["id"], title=x["trackName"], artist=x["artistName"], sec=round(x["duration"] or 0), first=False, cover=False, of=None, when=0, love=0, lyric=x.get("plainLyrics") or "") for x in r[:12]]

    return kept(f"ll:{q}", make) or []


def words_of(t):
    """The sung lines of a lyric sheet: no times, no credits, no notices."""
    l = [re.sub(r"\[[^\]]*\]", "", l).strip() for l in html.unescape(t).split("\n")]
    return "\n".join(x for x in l if x and not re.search(r"^.{0,14}[:：]|未经|著作权|许可|QQ音乐|酷狗|纯音乐|没有填词|无歌词|正版授权|版权|^【.*】$|^[^\n]{1,60} - [^\n]{1,60}$", x))


def writers(t):
    """Who wrote the words and the tune, as the sheet credits them."""
    out = set()
    for l in re.findall(r"(?:^|\])\s*(?:原?作?[词曲詞]|词曲|作词作曲|lyrics by|composed by|written by|原唱)\s*(?:/\s*[词曲])?\s*[:：]\s*(.+)", html.unescape(t), re.M | re.I):
        l = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])|\s+(?=[A-Za-z][\w.]*\s*$)", "/", l) if re.search(r"[\u4e00-\u9fff]", l) else l
        out |= {w for w in who(l) if 1 < len(w) < 30 and w not in ("佚名", "网络", "未知")}
    return sorted(out)


def qq(title, artist):
    """The clip's own page in QQ Music, by its very name and singer: (its lyric, who wrote it)."""

    def make():
        a1 = re.split(r"[\n/、,&]", artist)[0].strip()
        for q in (f"{title} {a1}", f"{re.sub(r'[(（].*', '', title).strip()} {a1}"):
            r = ask("qq", "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg?" + urlencode(dict(format="json", key=q)), Referer="https://y.qq.com/")
            if r is None:
                return None
            l = [x for x in ((r.get("data") or {}).get("song") or {}).get("itemlist") or [] if same_who(x["singer"], artist)]
            l = [x for x in l if flat(x["name"]) == flat(title)] or [x for x in l if core(x["name"]) == core(title)]
            if l:
                r = ask("qq", "https://c.y.qq.com/lyric/fcgi-bin/fcg_query_lyric_new.fcg?" + urlencode(dict(songmid=l[0]["mid"], format="json", nobase64=1, g_tk=5381)), Referer="https://y.qq.com/")
                return None if r is None else r.get("lyric") or ""
        return ""

    t = kept(f"qq:{title}|{artist}", make) or ""
    lines = [(int(m) * 60 + float(x), w) for m, x, l in re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\](.*)", t) if (w := words_of(l))]
    return words_of(t), writers(t), lines


def sheet(c):
    """A song's published lyric."""
    if len(tokens(c["lyric"])) > 30:
        return c["lyric"]

    def make():
        if c["at"] == "netease":
            r = ask("netease", f"https://music.163.com/api/song/lyric?id={c['id']}&lv=1&kv=1&tv=-1", Referer="https://music.163.com/")
            return None if r is None else (r.get("lrc") or {}).get("lyric") or ""
        if c["at"] == "kugou":
            r = ask("kugou", "http://krcs.kugou.com/search?" + urlencode(dict(ver=1, man="yes", client="mobi", keyword="", duration="", hash=c["id"])))
            if r is None:
                return None
            for l in (r.get("candidates") or [])[:1]:
                r = ask("kugou", "http://lyrics.kugou.com/download?" + urlencode(dict(ver=1, client="pc", id=l["id"], accesskey=l["accesskey"], fmt="lrc", charset="utf8")))
                return None if r is None else base64.b64decode(r.get("content") or "").decode("utf8", "ignore")
        return ""

    t = kept(f"ly:{c['at']}:{c['id']}", make) or ""
    c["by"] = writers(t)
    c["lyric"] = words_of(t) or c["lyric"]
    return c["lyric"]


# ---------------------------------------------------------------- the sound
def samples(path, rate):
    """A song as mono floats; .pcm is 16-bit stereo at 44.1 kHz."""
    import av

    if isinstance(path, str) and path.endswith(".pcm"):
        x = np.fromfile(path, "<i2")
        x = x[: len(x) // 2 * 2].reshape(-1, 2).mean(1).astype("f4") / 32768
        return resample(x, 44100 / rate)
    out = []
    with av.open(path) as c:
        r = av.AudioResampler(format="flt", layout="mono", rate=rate)
        for f in c.decode(audio=0):
            out += [g.to_ndarray()[0] for g in r.resample(f)]
        out += [g.to_ndarray()[0] for g in r.resample(None)]
    return np.concatenate(out)


def resample(x, step):
    """Every step-th sample, what would fold back taken off first. A step under 1 slows the sound and lowers it."""
    if step > 1:
        n = 32 * int(math.ceil(step)) + 1
        k = np.sinc((np.arange(n) - n // 2) / step) * np.hanning(n)
        m = len(x) + n
        m = 1 << (m - 1).bit_length()
        x = np.fft.irfft(np.fft.rfft(x, m) * np.fft.rfft(k / k.sum(), m), m)[n // 2 : n // 2 + len(x)]
    return np.interp(np.arange(0, len(x) - 1, step), np.arange(len(x)), x).astype("f4")


def stretch(x, rate, slow):
    """Slower, the pitch left where it is: overlapping pieces laid down further apart where they fit best."""
    w, hop = int(rate * 0.06), int(rate * 0.03)
    win, out, look = np.hanning(w), np.zeros(int(len(x) / slow) + 2 * w), int(rate * 0.012)
    at = 0
    for i in range(int((len(x) - w - 2 * look) / slow / hop)):
        p = int(i * hop * slow) + look
        if i:
            want = x[at + hop : at + hop + w]
            c = np.correlate(x[p - look : p + look + w], want, "valid")
            p += int(np.argmax(c)) - look
        out[i * hop : i * hop + w] += x[p : p + w] * win
        at = p
    return out[: int(len(x) / slow)].astype("f4")


raw16 = lambda x: (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()


def kugou_hears(x8):
    """Kugou's own listener, asked as its Android app asks (MakcRe/KuGouMusicApi, MIT): 4 s at 8 kHz."""
    pcm, now = raw16(x8), int(time.time() * 1000)
    p = dict(dfid="-", mid="undefined", uuid="-", appid=1005, clientver=20489, clienttime=now // 1000, fpid=now, area_code=1, include_unpublish=1, useid=0, multi_result=1)
    salt = b"OIlwieks28dk2k092lksi2UIkp"
    p["signature"] = hashlib.md5(salt + "".join(f"{k}={p[k]}" for k in sorted(p)).encode() + pcm + salt).hexdigest()
    head = {"content-type": "application/octet-stream", "User-Agent": "KuGou/11490 (Android)", "dfid": "-", "mid": "undefined", "clienttime": str(p["clienttime"]), "kg-rc": "1", "kg-thash": "5d816a0", "kg-rec": "1", "kg-rf": "B9EDA08A64250DEFFBCADDEE00F8F25F"}
    r = ask("kugou-sound", "https://gateway.kugou.com/fingerprint.service/v1/music_trackid_mulit?" + urlencode(p), pcm, **head)
    if r is None:
        return "no answer"
    d = ((r or {}).get("data") or [None])[0] if isinstance((r or {}).get("data"), list) else None
    return dict(at="kugou", title=d["songname"], artist=d.get("singername") or "") if d and d.get("songname") else None


NODE = """import {createInterface} from 'node:readline'; const {neteaseName} = await import(process.argv[2]);
for await (const l of createInterface({input: process.stdin})) { const {i, pcm} = JSON.parse(l);
neteaseName(Buffer.from(pcm, 'base64')).catch(() => null).then(r => console.log(JSON.stringify({i, r}))) }
process.exit(0);"""
node, waits, nl, two = None, {}, threading.Lock(), threading.Semaphore(3)  # more at once and it runs out of its own time


def netease_hears(x8):
    with two:
        return netease_asked(x8)


def netease_asked(x8):
    """NetEase's listener wants its own fingerprint, which a small node module makes; without one it is left out."""
    global node
    if not a.heard:
        return None
    with nl:
        if node is None:
            f = tempfile.NamedTemporaryFile("w", suffix=".mjs", delete=False)  # a file: its worker thread will not start under -e
            f.write(NODE)
            f.close()
            node = subprocess.Popen(["node", f.name, os.path.realpath(a.heard)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)

            def read():
                for l in node.stdout:
                    r = json.loads(l)
                    waits.pop(r["i"], []).append(r["r"])

            threading.Thread(target=read, daemon=True).start()
        i, got = random.getrandbits(48), []
        waits[i] = got
        node.stdin.write(json.dumps(dict(i=i, pcm=base64.b64encode(raw16(x8)).decode())) + "\n")
        node.stdin.flush()
    for _ in range(140):
        if got:
            break
        time.sleep(0.05)
    r = got[0] if got else None
    return dict(at="netease", title=r["title"], artist=r.get("by") or "", id=None) if r else None


def shazam_hears(clips):
    """Shazam answers a crowd with silence, so it is asked one clip at a time, and left alone once it stops answering."""
    from shazamio import Shazam

    async def one(x):
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
            w.writeframes(raw16(x))
        t = (await asyncio.wait_for(Shazam().recognize(b.getvalue()), 8)).get("track")
        return dict(at="shazam", title=t["title"], artist=t["subtitle"]) if t else None

    out = []
    for x in clips:
        with locks["shazam"]:
            if rest.get("shazam", 0) > time.time():
                break
            time.sleep(max(0, turn.get("shazam", 0) + GAP["shazam"] - time.time()))
            try:
                out.append(asyncio.run(one(x)))
            except Exception as e:
                rest["shazam"] = time.time() + 3600
                note("shazam does not answer:", type(e).__name__)
            turn["shazam"] = time.time()
    return out


many = ThreadPoolExecutor(24)


def listen(path, key=""):
    """What the listeners name over the song: [{"at","title","artist","n","of"}], the most often named first."""

    def make():
        x8 = samples(path, 8000)
        n = len(x8) / 8000
        starts = [n * (i + 0.5) / 8 for i in range(8)] if n > 40 else [max(0, n * (i + 0.5) / 4 - 2) for i in range(4)]
        clips = [x8[int(s * 8000) :][:32000] for s in starts]
        k, m = [many.submit(kugou_hears, c) for c in clips], [many.submit(netease_hears, c) for c in clips[::2]]
        tally(got := {}, k := [j.result() for j in k], len(clips))
        tally(got, [j.result() for j in m], len(clips[::2]))
        most = lambda: max((g["n"] for g in got.values()), default=0)
        if most() < 2:  # not in the Chinese catalogs
            x16 = samples(path, 16000) if rest.get("shazam", 0) < time.time() else []
            tally(got, shazam_hears([x16[int(s * 16000) :][: 12 * 16000] for s in starts[1::3]]) if len(x16) else [], len(starts[1::3]))
        # a sped-up copy of a song no catalog holds: ask again with it slowed back, with and without its pitch
        if most() < 2:
            back = [("pitch", r, resample(c, r)) for r in (0.95, 0.9, 0.85, 0.8) for c in clips[1:7:2]] + [("speed", r, stretch(c, 8000, r)) for r in (0.95, 0.9, 0.85, 0.8) for c in clips[1:7:2]]
            for how in {(m, r) for m, r, _ in back}:
                tally(got, [j.result() for j in [many.submit(kugou_hears, c[:32000]) for m, r, c in back if (m, r) == how]], 3, f"slowed to {how[1]}" + (" with its pitch" if how[0] == "pitch" else ""))
        got = sorted(got.values(), key=lambda g: -g["n"])
        if k.count("no answer") > 2:
            raise Unsure(got)
        return got

    return kept(f"heard:{key}", make)


def listen_apart(voice, key=""):
    """The voice alone and the music alone (no drums), window by window: [[second, "voice" or "music", who says, title, artist]]."""

    def make():
        near = lambda n: next((p for e in ("flac", "pcm") if os.path.exists(p := os.path.join(os.path.dirname(voice), f"{n}.{e}"))), None)
        v, rest_ = samples(voice, 8000), [samples(p, 8000) for n in ("other", "guitar", "piano", "bass") if (p := near(n))]
        n = min(map(len, rest_), default=0)
        both = {"voice": v, **({"music": sum(x[:n] for x in rest_)} if n else {})}
        T = len(v) / 8000
        jobs = []
        for t in np.arange(1, max(2, T - 4), min(14, max(5, T / 14))):
            for name, x in both.items():
                c = x[int(t * 8000) :][:32000]
                if len(c) > 16000 and float(np.sqrt((c**2).mean())) > 0.004:
                    jobs += [(round(float(t)), name, many.submit(f, c)) for f in (kugou_hears, netease_hears)]
        got = [(t, name, j.result()) for t, name, j in jobs]
        hits = [[t, name, r["at"], r["title"], r["artist"]] for t, name, r in got if isinstance(r, dict)]
        if sum(r == "no answer" for _, _, r in got) > len(got) / 8:
            raise Unsure(hits)
        return hits

    return kept(f"apart:{key}", make)


def tally(got, named, of, back=""):
    for r in named:
        if isinstance(r, dict):
            g = got.setdefault((r["at"], flat(r["title"]), flat(r["artist"]), back), dict(r, n=0, of=of, back=back))
            g["n"] += 1


# 12 voices against 705 lyrics of other songs: 0.065 at most by chance, 0.20 at least on their own song. A voice with few
# words matches a wrong song now and then (0.26 once), so it has to match far more.
enough = lambda text: 0.12 if len(grams(tokens(text))) >= 40 else 0.35
model, speech = None, ThreadPoolExecutor(1)  # the model stays on the thread it was loaded on


def transcribe(path, key="", most=6):
    """What is sung, one piece of at most 20 s to a line. One speech model at a time, on the processor: the screen stays smooth."""

    def make():
        global model
        with open(os.path.join(tempfile.gettempdir(), "origin-speech.lock"), "w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            import mlx.core as mx

            mx.set_default_device(mx.cpu)
            if model is None:
                from mlx_audio.stt.utils import load_model

                model = load_model("mlx-community/SenseVoiceSmall")
            x16, size, out = samples(path, 16000), 20 * 16000, []
            loud = {i: float(np.sqrt((x16[i : i + size] ** 2).mean())) for i in range(0, len(x16) - 3 * 16000, size)}
            for i in sorted(sorted(loud, key=lambda i: -loud[i])[:most]):  # two minutes hold every verse and chorus of an edit
                p = x16[i : i + size]
                if loud[i] > 0.004:
                    out.append([i // 16000, re.sub(r"<\|[^|]*\|>", "", model.generate(mx.array(p), verbose=False).text).strip()])
            return out

    return (kept(f"sung:{key}", lambda: speech.submit(make).result()) if key else speech.submit(make).result()) or []


# ---------------------------------------------------------------- one song
def lines(heard, n=4):
    """A few telling phrases to look for: not too short, not said twice, from all over the song."""
    out = []
    for p in heard:
        for l in re.split(r"[，。？！,.?!、;；\n]+", p):
            l, k = l.strip(), len(tokens(l))
            if 6 <= k <= 16 and len(set(tokens(l))) > k * 0.6 and l not in out:
                out.append(l)
    for p in heard:
        if len(tokens(p)) > 16:
            han = re.sub(r"[^\u4e00-\u9fff]", "", p)
            out += [han[i : i + 9] for i in range(2, len(han) - 9, 23)] if len(han) > 20 else [" ".join(p.split()[i : i + 8]) for i in range(1, len(p.split()) - 8, 20)]
    step = max(1, len(out) / n)
    return [out[int(i * step)] for i in range(min(n, len(out)))]


def find(heard, marks, title, artist, sec):
    """The best song for what is heard: (candidate, share of the words, every candidate of the same song)."""
    text, got, jobs = "\n".join(heard), {}, []
    # a song not named as an edit is first of all itself
    its = lambda c: not re.search(EDITED, low(title + " " + artist)) and same_who(c["artist"], artist) and core(c["title"]) == core(title)
    from_sound = [m["title"] for m in marks if m["n"] >= 2][:3]
    names = list(dict.fromkeys(n for t in [title] + from_sound for n in names_in(t)))[:6]
    western = not re.search(r"[\u4e00-\u9fff]", title + text)
    for n in names:
        jobs += [many.submit(netease, n), many.submit(kugou, n)]
    for n in names[:2]:
        jobs += [many.submit(netease, f"{n} {artist.split(chr(10))[0]}"), many.submit(kugou, f"{n} {artist.split(chr(10))[0]}")]
    for l in [n for n in names[:4] if len(set(tokens(n))) >= 5]:  # clips are often named after a line instead of the song
        jobs.append(many.submit(netease, l, True))
    for l in lines(heard):
        jobs += [many.submit(netease, l, True), many.submit(kugou, l)]
    if western:
        jobs += [many.submit(lrclib, f"{n} {artist.split(chr(10))[0]}") for n in names[:1]] + [many.submit(lrclib, l) for l in lines(heard, 2)]
    add = lambda l: [got.setdefault((c["at"], c["id"]), c) for c in l]
    for j in jobs:
        add(j.result())
    if not got or not any(core(c["title"]) for c in got.values()):
        return None, 0, []
    # which song: the words decide; one or two lyrics are read for each name that came up
    byname = {}
    for c in got.values():
        byname.setdefault(core(c["title"]), []).append(c)
    named = {core(n) for n in names}
    order = sorted(byname, key=lambda n: -(len(byname[n]) + 6 * (n in named) + 3 * any(c["first"] for c in byname[n])))[:14]
    trust = lambda c: 3 * c["first"] - 2 * c["cover"] - 3 * bool(re.search(EDITED, low(c["title"] + " " + c["artist"]))) + c["love"] / 2
    look = [c for c in got.values() if len(tokens(c["lyric"])) > 30]
    for batch in (order[:3], order[3:7], order[7:]):  # the likeliest names first; the rest only while none fits
        new = [c for n in batch for c in sorted(byname[n], key=lambda c: -trust(c))[:2] if c not in look]
        look += new
        if text:
            list(many.map(sheet, new))
            for c in look:
                c["share"] = share(text, c["lyric"])
            if max((c["share"] for c in look), default=0) >= 0.3:
                break
    if text:
        if not look:
            return None, 0, []
        top = max(look, key=lambda c: (c["share"] + 0.02 * trust(c)))
        most = top["share"]
    else:
        l = [c for c in look if core(c["title"]) in named or named_after(title, c["lyric"])]
        if not l:
            return None, 0, []
        top, most = max(l, key=lambda c: (its(c), named_after(title, c["lyric"]), core(c["title"]) == core(title), trust(c))), 0
    # the same song by everyone who sang it: the same words, whatever the name
    if text and most < 0.12:
        l = [c for c in look if core(c["title"]) in named or named_after(title, c["lyric"])]
        if not l:
            return None, most, []
        top = max(l, key=lambda c: (its(c), named_after(title, c["lyric"]), core(c["title"]) in {core(t) for t in from_sound}, trust(c)))
    n = (names_in(top["title"]) or [top["title"]])[0]
    for j in [many.submit(netease, n), many.submit(kugou, n), many.submit(netease, n + " 原唱"), many.submit(kugou, n + " 原唱")]:
        add(j.result())
    if top["of"]:
        add(netease(f"{top['of']['title']} {top['of']['artist']}"))
    own = sheet(top)
    kin = [c for c in got.values() if core(c["title"]) == core(top["title"]) or (c.get("share", 0) > 0.7 * most > 0.1)]
    kin = [top] + [c for c in sorted(kin, key=lambda c: -trust(c)) if c is not top][:7]
    list(many.map(sheet, kin))
    for c in kin:
        c["share"] = share(text, c["lyric"]) if text else 0
        c["like"] = max(share(own, c["lyric"]), share(c["lyric"], own)) if own and c["lyric"] else 0
    kin = [c for c in kin if c is top or c["like"] > 0.35 or (not c["lyric"] and core(c["title"]) == core(top["title"]) and not own)]
    votes = Counter(core(c["of"]["title"]) + "|" + flat(c["of"]["artist"]) for c in kin if c["of"])
    firsts = Counter(w for c in kin if c["first"] for w in set(who(c["artist"])))
    wrote = {w for c in kin for w in c.get("by") or []}
    days = sorted(c["day"] for c in kin if c.get("day"))
    whens = sorted(c["when"] for c in kin if c["when"] and (not text or c["share"] > 0.85 * most))

    def rank(c):
        s = trust(c) + 2 * votes[core(c["title"]) + "|" + flat(c["artist"])] + 1.5 * max((firsts[w] for w in who(c["artist"])), default=0)
        if text and most > 0.1:
            s += 5 * min(1, c["share"] / most)
        if whens and c["when"] == whens[0]:
            s += 1.5
        if re.search(r"20[12]\d|demo|片段|试听|remaster", low(c["title"])) or c["sec"] < 60:  # a later year's cut, a sketch, a piece
            s -= 2.5
        if any(w in wrote for w in who(c["artist"])):  # sung by who wrote it
            s += 2
        if c.get("day") and days and c["day"] == days[0]:
            s += 0.7
        return s

    best = max(kin, key=rank)
    return best, best.get("share", 0), kin


def page_of(m):
    """A release a listener named, in the catalogs, with its lyric read."""
    l = [c for c in netease(f"{m['title']} {m['artist']}") + kugou(f"{m['title']} {m['artist']}") if flat(c["title"]) == flat(m["title"]) and same_who(c["artist"], m["artist"])]
    return next((c for c in l if sheet(c)), l[0] if l else None)


def fits(m, kin, lyric):
    """Is what a listener named this same song? Two songs can share a name, so their words are compared where both have them."""
    kins = {core(c["title"]) for c in kin}
    named = any(core(n) in kins for n in [m["title"]] + names_in(m["title"])) or named_after(m["title"], lyric)
    if any(same_who(m["artist"], c["artist"]) and core(c["title"]) == core(m["title"]) for c in kin):
        return True
    l = page_of(m)
    if l and len(tokens(l["lyric"])) > 30 and len(tokens(lyric)) > 30:
        return max(share(l["lyric"], lyric), share(lyric, l["lyric"])) > (0.1 if named else 0.35)
    return named


def origin(title, artist, sec=0, file="", voice="", key="", card=""):
    """The sound and the clip's own pages first. Only a song these two do not settle has its words written down."""
    marks, pieces, hits = [], [], []
    own, by, timed = qq(title, artist)
    if len(grams(tokens(own))) < 12:
        own, timed = "", []
    edited = bool(re.search(EDITED, low(title + " " + artist)))
    if file:
        marks = listen(file, key)
        pieces = (kept(f"sung:{key}", lambda: None) if key else None) or []
    look = lambda: judge(title, artist, sec, marks + layered(hits), [p[1] if isinstance(p, list) else p for p in pieces], own, by)
    out, best, kin = look()
    if voice and (edited or (out["ways"] < 2 and not out.get("same"))):  # an edit can hold several songs
        hits = listen_apart(voice, key)
        out, best, kin = look()
    if file and not pieces and (out["ways"] < 2 or not any(h.startswith("sound") for h in out["how"])) and not out.get("same"):
        pieces = transcribe(voice or file, key, 3 if own else 6)
        out, best, kin = look()
    out["parts"] = parts(out, best, kin, hits, pieces, timed, artist, card, title)
    if file:
        same_recording(out, best, kin, marks, file, key)
    return out


def layered(hits):
    """The hits on the voice alone and the music alone, counted as one listener each."""
    got = {}
    asked = Counter((h[1], h[0]) for h in hits)
    for t, name, at, title, artist in hits:
        g = got.setdefault((name, at, flat(title), flat(artist)), dict(at=f"{at} on the {name} alone", title=title, artist=artist, n=0, of=sum(k[0] == name for k in asked), back=""))
        g["n"] += 1
    return sorted(got.values(), key=lambda g: -g["n"])


def parts(out, best, kin, hits, pieces, timed, artist, card, title):
    """Every original heard in the mix, with where: the main song, and each other one the layers or the words give away."""
    main = out if out["ways"] else None
    lyric = sheet(best) if best else ""
    at, groups = [], []
    many_ = Counter((h[3], h[4]) for h in hits)
    list(many.map(page_of, [dict(title=t, artist=w) for t, w in many_]))  # all at once; what comes back is kept
    for (t, w), n in many_.most_common():
        mine = [h for h in hits if (h[3], h[4]) == (t, w)]
        m = dict(title=t, artist=w)
        if core(t) == core(title) and same_who(w, artist):  # the mix itself, under its own name
            continue
        if main and fits(m, kin, lyric):
            at += mine
            continue
        near = next((g for g in groups if core(t) in {core(x) for x in g["names"]}), None)
        if not near and len(groups) < 12:
            words = sheet(c) if (c := page_of(m)) else ""
            near = next((g for g in groups if words and g["words"] and max(share(words, g["words"]), share(g["words"], words)) >= 0.35), None)
            if not near:
                near = dict(names=[], hits=[], words=words, m=m)
                groups.append(near)
        if near:
            near["names"].append(t)
            near["hits"] += mine
    got = []
    span = lambda l: (min(h[0] for h in l), max(h[0] for h in l) + 4) if l else (None, None)
    if main:
        a1, b1 = span([h for h in at if h[1] == "voice"] or at)
        got.append(dict(title=main["title"], artist=main["artist"], sec=main["sec"], role="voice", **{"from": a1, "to": b1}, how=main["how"], sure=main["sure"]))
    tagged = lambda g: any(len(core(x)) > 2 and core(x) in flat(card) for x in g["names"])
    # one window alone is noise, and so are two that are far apart
    beside = lambda l: any(0 <= y[0] - x[0] <= 15 for i, x in enumerate(l) for y in l[i + 1 :])
    groups = [g for g in groups if beside(sorted(g["hits"])) or tagged(g)]

    def trace(g):
        page, by, _ = qq(g["m"]["title"], g["m"]["artist"])
        return judge(g["m"]["title"], g["m"]["artist"], 0, [], [], page if len(grams(tokens(page))) >= 12 else "", by)

    with ThreadPoolExecutor(4) as few:
        traced = list(few.map(trace, groups))
    for g, (r, b2, _) in zip(groups, traced):
        n, tag = len(g["hits"]), tagged(g)
        heard_on = {h[1] for h in g["hits"]}
        voice = "voice" in heard_on
        if r["ways"] and main and (core(r["title"]) == core(main["title"]) or max(share(sheet(b2), lyric), share(lyric, sheet(b2))) >= 0.35):
            continue  # the main song under another name
        first = r if r["ways"] else r.get("maybe") or dict(title=g["m"]["title"], artist=g["m"]["artist"], sec=(page_of(g["m"]) or {}).get("sec"))
        edit = bool(re.search(EDITED, low(g["m"]["title"] + " " + g["m"]["artist"])))
        role = "voice" if voice else "beat" if edit else "melody"
        if role == "beat":  # another edit over the same beat: its beat is here, its song is not
            first = dict(title=g["m"]["title"], artist=g["m"]["artist"], sec=(page_of(g["m"]) or {}).get("sec"))
        sure = min(0.95, (0.5 if n == 1 else 0.6 if n < 4 else 0.8) + 0.15 * tag + 0.05 * (len({h[2] for h in g["hits"]}) > 1)) * (1 if r["ways"] else 0.7) * (0.6 if role == "beat" else 1)
        there = {(h[0], h[1]) for h in at}
        double = role != "beat" and sum((h[0], h[1]) in there for h in g["hits"]) > len(g["hits"]) / 2
        sure *= 0.6 if double else 1
        a1, b1 = span(g["hits"])
        how = [f"sound: {n} windows of the {' and the '.join(sorted(heard_on, reverse=True))} alone name {' and '.join(dict.fromkeys(g['names'][:3]))}"]
        how += ["the upload's own title names it"] * tag + [h for h in r["how"] if not h.startswith("name")]
        how += ["heard in the same seconds as the main song: maybe only another name for it"] * double
        got.append(dict(title=first["title"], artist=first["artist"], sec=first["sec"], role=role, **{"from": a1, "to": b1}, how=how, sure=round(sure, 2)))
    for i, x in enumerate(got):  # two names that lead to one song are one part
        for y in [y for y in got[i + 1 :] if core(y["title"]) == core(x["title"]) and y["role"] == x["role"]]:
            x["from"], x["to"] = min(x["from"] or 0, y["from"]), max(x["to"] or 0, y["to"])
            x["how"] += [h for h in y["how"] if h not in x["how"]]
            x["sure"] = max(x["sure"], y["sure"])
            got.remove(y)
    # words that are not the main song's: from the clip's page, which has their times, or as written down
    text = timed or [(p[0], p[1]) if isinstance(p, list) else (None, p) for p in pieces]
    for _ in range(3):
        if not lyric or not text:
            break
        known, run, runs = grams(tokens(lyric), 3), [], []
        for t, l in text:
            g3 = grams(tokens(l), 3)
            if g3 and len(g3 & known) / len(g3) < 0.15:
                run.append((t, l))
            elif g3:
                runs, run = runs + [(run, t)], []
        run, end = max(runs + [(run, None)], key=lambda r: sum(len(tokens(l)) for _, l in r[0]))
        left = [l for _, l in run]
        if len(grams(tokens("\n".join(left)))) < 16:
            break
        b2, m2, _ = find(left, [], " ", "", 0)
        text = [x for x in text if x not in run]
        if b2 and m2 >= 0.35 and (line := sung("\n".join(left), sheet(b2))) and max(share(b2["lyric"], lyric), share(lyric, b2["lyric"])) < 0.35:
            old = next((x for x in got if core(x["title"]) == core(b2["title"])), None)
            why = f"words: {m2:.0%} of what is sung there is in its lyric" + (", by the clip's QQ Music page" if timed else "")
            if old:
                old["how"].append(why)
                old["sure"] = max(old["sure"], 0.95)
            else:
                got.append(dict(title=b2["title"], artist=b2["artist"].replace("、", "/"), sec=b2["sec"], role="voice", **{"from": run[0][0] and round(run[0][0]), "to": end and round(end)}, line=line, how=[why], sure=0.8))
    for n in joined(title):  # the title names the songs it joins: where nothing was heard of one, it is a lead
        if not any(core(n) == core(x["title"]) or core(n) in core(x["title"]) for x in got):
            r, b2, k2 = judge(n, "", 0, [], [], "", [])
            if not b2 or not b2["first"] or core(b2["title"]) != core(n) or re.search(EDITED + "|phonk", low(b2["title"])):
                got.append(dict(title=n, artist=None, sec=None, role="voice", **{"from": None, "to": None}, how=["the mix's own title names it; whose song it is was not found"], sure=0.3))
            else:
                got.append(dict(title=b2["title"], artist=b2["artist"].replace("、", "/"), sec=b2["sec"], role="voice", **{"from": None, "to": None}, how=["the mix's own title names it", "first recording: a catalog says so"], sure=0.5))
    for x in got:
        if x["sure"] < 0.75:
            x["uncertain"] = True
    return got[:1] + sorted(got[1:], key=lambda x: x["from"] if x["from"] is not None else 1e9)  # the main song, then in order


def recording(c):
    """What anybody may hear of a recording: NetEase's own player link where it is given away, else Apple's half minute."""
    for i in [c["id"]] if c.get("at") == "netease" else []:
        try:
            r = urlopen(Request(f"https://music.163.com/song/media/outer/url?id={i}.mp3", headers={"User-Agent": "Mozilla/5.0", "Referer": "https://music.163.com/"}), timeout=20)
            if r.headers.get("content-type", "").startswith("audio"):
                return samples(io.BytesIO(r.read()), 11025), "NetEase's file"
        except Exception:
            pass
    q = f"{(names_in(c['title']) or [c['title']])[0]} {re.split(r'[/、,&]', c['artist'])[0]}"
    said = lambda t: " ".join(tokens(t))  # its Taiwan shop writes 夠 for 够 and has what its China shop shows nobody
    r = ask("apple", "https://itunes.apple.com/search?" + urlencode(dict(term=q, country="TW" if re.search(r"[\u4e00-\u9fff]", q) else "US", entity="song", limit=8)))
    for x in (r or {}).get("results") or []:
        if x.get("previewUrl") and said(core(x["trackName"])) == said(core(c["title"])) and abs(x["trackTimeMillis"] / 1000 - c["sec"]) <= 3 and any(said(w) in said(x["artistName"]) or said(x["artistName"]) in said(w) for w in who(c["artist"])):
            try:
                return samples(io.BytesIO(urlopen(x["previewUrl"], timeout=20).read()), 11025), "Apple's preview"
            except Exception:
                pass
    return None, ""


def alike(ours, theirs):
    """The best match of 8 s pieces of theirs anywhere in ours, 1 being the very same sound; the middle one of three."""
    n, m, got = 8 * 11025, 1 << (len(ours) + 8 * 11025).bit_length(), []
    if len(ours) < n or len(theirs) < n:
        return None
    F = np.fft.rfft(ours, m)
    e = np.concatenate([[0], np.cumsum(ours.astype("f8") ** 2)])
    e = np.sqrt(np.maximum(e[n:] - e[:-n], 1e-9))
    for f in (0.2, 0.5, 0.8):
        x = theirs[int(f * (len(theirs) - n)) :][:n]
        c = np.fft.irfft(F * np.conj(np.fft.rfft(x, m)), m)[: len(e)]
        got.append(float(np.max(np.abs(c) / e) / (np.sqrt((x.astype("f8") ** 2).sum()) + 1e-9)))
    return sorted(got)[1]


def same_recording(out, best, kin, marks, file, key=""):
    """Is the named recording the very file we have? Then it is no cleaner source. The release the listeners name is checked too."""
    ours = []

    def test(c):
        def make():
            x, src = recording(c)
            if x is None:
                return [None, ""]
            if not ours:
                ours.append(samples(file, 11025))
            v = alike(ours[0], x)
            return [None if v is None else round(v, 3), src]

        return kept(f"same:{key}:{c['at']}:{c['id']}" if key else ":", make)

    v, src = None, ""
    if best and out["ways"]:
        for c in sorted([c for c in kin if same_who(c["artist"], best["artist"]) and abs(c["sec"] - best["sec"]) <= 3 and c["at"] != "lrclib"], key=lambda c: c["at"] != "netease")[:2]:
            v, src = test(c)
            if v is not None:
                break
    out["same_recording"] = None if v is None else v > 0.95
    if v is not None:
        out["how"].append(f"recording: {v} alike with {src} (1 is the very same sound)")
    # the release the listeners name; NetEase's first, whose file is the likelier to be open
    clear = [m for m in marks if m["n"] >= max(2, m["of"] / 2) and not m["back"]]
    top = next(iter(sorted(clear, key=lambda m: (m["at"] != "netease", -m["n"]))), None)
    if top and best and not (same_who(top["artist"], best["artist"]) and core(top["title"]) == core(best["title"])) and (c := page_of(top)):
        v, src = test(c)
        out["release"] = dict(title=c["title"], artist=c["artist"], sec=c["sec"], same_recording=None if v is None else v > 0.95, alike=v)
        if v is not None and v > 0.95 and out["same_recording"] is None and not same_who(c["artist"], best["artist"]):
            out["same_recording"] = False
            out["how"].append(f"recording: the file here is {c['artist']}'s release ({v} alike with {src}), not this one")


def judge(title, artist, sec, marks, heard, own, by):
    edited = bool(re.search(EDITED, low(title + " " + artist)))
    heard = [h for h in heard if len(tokens(h)) >= 5]
    best, much, kin = find(own.split("\n") if own else heard, marks, title, artist, sec)
    if own and heard and (not best or much < 0.3 or share("\n".join(heard), sheet(best)) < 0.05):  # its page says something else than is sung
        b2, m2, k2 = find(heard, marks, title, artist, sec)
        # what is sung decides, unless the audio is plainly some other song than the one asked for
        if b2 and m2 >= 0.15 and (not best or much < 0.3 or core(b2["title"]) in {core(n) for n in names_in(title)} or named_after(title, sheet(b2))):
            best, much, kin, own, by = b2, m2, k2, "", []
    how, ways = [], 0
    # the sound: a window alone is noise
    clear = [m for m in marks if m["n"] >= 2]
    if not best:
        if clear:
            how.append("sound: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" for m in clear[:3]))
        return dict(error="No original was found", sure=0, ways=0, how=how, heard=" ".join(heard)[:200]), None, []
    lyric = sheet(best)

    good = [m for m in clear if fits(m, kin, lyric)]
    named = core(best["title"]) in {core(n) for n in names_in(title)}
    lined = named_after(title, lyric)
    # two windows of eight are thin: they count beside a name that fits, or beside another listener
    if good and (named or lined or sum(m["n"] for m in good) >= 3):
        ways += 1
        how.append("sound: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" + (f" ({m['back']})" if m["back"] else "") for m in good[:3]))
    elif clear:
        how.append("the listeners name another song: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" for m in clear[:3]))
    text = "\n".join(heard)
    much = share(text, lyric)
    line = sung(text, lyric) if text else ""
    if much >= enough(text) and line:
        ways += 1
        how.append(f"words: {much:.0%} of what is sung is in its lyric")
    elif text:
        how.append(f"words: only {much:.0%} of what is sung is in its lyric")
    page, both = share(own, lyric), sorted(set(by) & (set(best.get("by") or []) | {w for w in who(best["artist"])}))
    if same_who(best["artist"], artist) and not (named or lined):  # another track of the same uploader, with the same notice under it
        page, both = 0, []
    if page >= 0.35 or (both and core(best["title"]) in {core(n) for n in names_in(title)}):
        ways += 1
        line = line or sung(own, lyric)
        how.append("its QQ Music page: " + " and ".join(([f"{page:.0%} of its lyric is this song's"] if page >= 0.35 else []) + ([f"written by {', '.join(both[:3])}, as this song"] if both else [])))
    # NetEase keeps its own pages: the clip's one there is a second book that can say the same
    for c in kin + netease(f"{title} {re.split(r'[/、,&\s]', artist.strip())[0]}"):
        if c["at"] == "netease" and c["id"] != best["id"] and same_who(c["artist"], artist) and core(c["title"]) == core(title) and (not sec or abs(c["sec"] - sec) <= 3):
            of = c["of"] and core(c["of"]["title"]) == core(best["title"]) and same_who(c["of"]["artist"], best["artist"])
            his = share(sheet(c), lyric)
            if of or his >= 0.35:
                ways += 1
                how.append("its NetEase page: " + ("names this song as its original" if of else f"{his:.0%} of its lyric is this song's"))
                break
    if named:
        how.append("name: the clip's own name without the edit's words")
    if lined:
        # 你偷走我习惯的世界怎么还 is in 左转灯 and nowhere else; 你的眼眸才是真迹 is in four songs, and proves none
        n = next(n for n in [title] + names_in(title) if named_after(n, lyric))
        with_it = [c for q in [n] + names_in(n)[:1] for c in netease(q, True) if named_after(n, c["lyric"])]
        its = [c for c in with_it if max(share(c["lyric"], lyric), share(lyric, c["lyric"])) >= 0.35]
        if len(set(tokens(n))) >= 7 and len(its) >= 3 and len(its) >= 0.9 * len(with_it):
            ways += 1
            how.append(f"title: the clip is named after a line only this song has ({len(its)} of {len(with_it)} lyrics with it)")
        else:
            how.append("name: the clip is named after a line of its lyric")
        line = line or sung(n, lyric)
    first = sorted({c["at"] for c in kin if c["first"] and same_who(c["artist"], best["artist"])})
    if any(c["of"] and same_who(c["of"]["artist"], best["artist"]) for c in kin):
        first.append("a cover's credit")
    how.append(("first recording: " + " and ".join(first) + " say so") if first else "first recording: no catalog says whose it is")
    out = dict(title=re.sub(r"\s+", " ", best["title"]).strip(), artist=best["artist"].replace("、", "/"), sec=best["sec"], line=line, how=how, ways=ways)
    out["sure"] = round((0.3, 0.8, 0.95, 0.98, 0.99)[min(ways, 4)] * (1 if first else 0.8), 2)
    if same_who(best["artist"], artist) and core(best["title"]) == core(title):
        out["same"] = True
        if not edited and (l := sorted({c["at"] for c in kin if c["first"] and same_who(c["artist"], artist) and core(c["title"]) == core(title) and (not sec or abs(c["sec"] - sec) <= 3)})):
            ways += 1
            how.append(f"catalog: {' and '.join(l)} list this very song, singer and length as an original")
            out["ways"], out["sure"] = ways, round((0.3, 0.8, 0.95, 0.98, 0.99)[min(ways, 4)], 2)
        if edited and not best["first"]:  # the search came back to the edit itself, which is no original
            ways = 0
    out["ids"] = {c["at"]: c["id"] for c in reversed(kin) if same_who(c["artist"], best["artist"]) and abs(c["sec"] - best["sec"]) <= 3 and c["at"] != "lrclib"}
    others = {}  # 年轮 has two: the one who wrote it and the one it was written for
    for c in kin:
        if c["first"] and not same_who(c["artist"], best["artist"]) and not re.search(EDITED, low(c["title"])):
            others.setdefault(flat(c["artist"]), {k: c[k] for k in ("title", "artist", "sec")})
    if others:
        out["others"] = list(others.values())[:3]
    if not ways:  # a name alone proves nothing: it is only a place to look
        own_name = edited and core(best["title"]) == core(title) and (len(tokens(core(title))) >= 3 or len(core(title)) >= 9)
        maybe = {k: out[k] for k in ("title", "artist", "sec")} if own_name or (lined and not out.get("same")) else None
        return dict(error="Not proven", **({"maybe": maybe, "sure": 0.5 if lined else 0.3} if maybe else {"sure": 0}), ways=0, how=how, heard=" ".join(heard)[:200]), best, kin
    return out, best, kin


# ---------------------------------------------------------------- run
def library(root):
    global db
    lib = os.path.join(root, "_library")
    db = sqlite3.connect(os.path.join(lib, "origin.db"), check_same_thread=False, timeout=30)
    db.execute("create table if not exists kept(k text primary key, v text)")
    link = os.path.join(lib, "heard.mjs")
    a.heard = a.heard or (link if os.path.exists(link) else "")
    songs = {}
    for l in json.load(open(os.path.join(lib, "lists.json"))):
        for s in l["songs"]:
            songs.setdefault(s["key"], s)
    out = os.path.join(lib, "origin.json")
    done = json.load(open(out)) if os.path.exists(out) else {}
    wl = threading.Lock()

    def paths(k):
        f = [p for p in glob.glob(f"{lib}/src/{k}.*") if re.search(r"\.(m4a|mp3|webm|opus|flac|wav|ogg|mp4|aac)$", p)]
        v = [p for p in (f"{root}/{k}/vocals.flac", f"{root}/{k}/vocals.pcm") if os.path.exists(p)]
        return (f or v or [""])[0], (v or [""])[0]

    edited = lambda s: bool(re.search(EDITED, low(s["title"] + " " + s["artist"])))
    todo = [songs[k] for k in a.only] if a.only else sorted(songs.values(), key=lambda s: (not edited(s), not paths(s["key"])[1], not paths(s["key"])[0]))
    todo = [s for s in todo if a.again or a.only or s["key"] not in done]

    def one(s):
        t, (f, v) = time.time(), paths(s["key"])
        try:
            card = f"{lib}/src/{s['key']}.json"
            card = json.load(open(card)).get("name") or "" if os.path.exists(card) else ""
            r = origin(s["title"], s["artist"], s.get("sec") or 0, f, v, s["key"], card)
        except Exception as e:
            note(s["key"], "failed:", type(e).__name__, e)
            return
        if not f:
            r["how"] = ["no audio: by its name only"] + r.get("how", [])
        with wl, open(out + ".lock", "w") as held:  # two runs may write side by side
            fcntl.flock(held, fcntl.LOCK_EX)
            now = json.load(open(out)) if os.path.exists(out) else {}
            now[s["key"]] = r
            with open(out + ".new", "w") as w:
                json.dump(now, w, ensure_ascii=False, indent=1)
            os.replace(out + ".new", out)
            note(f"{len(now)}/{len(songs)} {time.time() - t:.0f}s {s['title']} | {s['artist']!r} -> {r.get('title') or r.get('error')} | {r.get('artist', '')} {r.get('ways', '-')} ways {r.get('sure', '')}")

    # songs with no audio only need looking up, so they go beside the ones that are listened to
    with ThreadPoolExecutor(5) as ex, ThreadPoolExecutor(3) as ex2:
        for s in todo:
            (ex if paths(s["key"])[0] else ex2).submit(one, s)
    now = json.load(open(out))
    n = Counter(r["ways"] for r in now.values())
    print(json.dumps({"songs": len(now), "two ways or more": sum(n[k] for k in n if k > 1), "one": n[1], "none": n[0], "file": out}))


if a.library:
    library(os.path.abspath(a.library))
elif not a.title:
    print(json.dumps({"error": "A title is needed"}))
    sys.exit(1)
else:
    r = origin(a.title, a.artist, a.sec, a.file, a.voice)
    print(json.dumps(r, ensure_ascii=False))
    sys.stdout.flush()
if node:
    node.kill()
sys.stdout.flush()
os._exit(0)
