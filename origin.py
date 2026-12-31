# /// script
# requires-python = "==3.12.*"
# dependencies = ["av", "numpy", "pypinyin", "shazamio", "mlx-audio==0.6.11"]
# ///
"""a DJ mix, remix, sped-up or renamed clip -> the original song it was made from.
origin.py --title T --artist A [--file AUDIO] [--voice SPLIT_VOICE] [--sec N]
The last line printed is JSON: {"title","artist","sec","line","how":[...],"sure":0-1,"ways":0-7,"proof":[...], "first_known":true|false, "parts":[...], "same_recording"} or {"error"}.
"parts" is every original heard in the mix, with its role and from and to in seconds: a mix can be made of several.
origin.py --library SONGS_DIR [--only KEY ...]  names a whole library into SONGS_DIR/_library/origin.json, a song at a time.

Two ways that do not lean on each other prove a name; "proof" says which ones a song has:
sound    Kugou, NetEase and Shazam name the same song over several windows
words    what a local speech model hears is in that song's lyric, word for word or, from a rough hearing, sound by sound
page     the lyric on the clip's own QQ Music, Kugou or NetEase page is that song's (one word, however many shops repeat it)
writer   the page credits who wrote that song; name: the page has the song's words, and the clip its name as well
people   someone under the clip's page says which song it is; credit: NetEase names the song it was made from
videos   YouTube titles with the clip's line in them name the song; title: that line is in no other song;
catalog  a catalog marks this very recording an original
"own_version": true marks a whole song in another singer's voice, no DJ's cut (恋人 by 李荣浩), or
one version of a song that four or more singers are each marked first for (Jingle Bells): keep that voice.
"stand_in" is the length of the file listened to when it is not his clip but another version found by the clip's title;
all that is heard in it is one way, "stand-in".
"file_is" is set when the audio we hold is some other song than the clip it stands for. The clip's own name alone only says
where to look. Which recording came first is what the catalogs say of it: Kugou and NetEase mark originals."""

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


def is_edit(title, artist):
    """Does the name say it is somebody's edit? 吉他 in a title is a guitar version, and in 吉他张 a man's name."""
    return bool(re.search(EDITED, low(title)) or re.search(r"dj|(?<![a-z])(?:re)?mix(?![a-z])|版|旋律|慢摇", low(artist)))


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


@lru_cache(1500)
def tokens(text):
    out = []
    for w in re.findall(r"[\u4e00-\u9fff]+|[a-zа-яё\u00c0-\u024f']+|[\u3040-\u30ff\uac00-\ud7af\u0e00-\u0e7f]|\d+", low(text)):
        out += [syllable(p) for p in lazy_pinyin(w)] if "\u4e00" <= w[0] <= "\u9fff" else [w.strip("'")]
    return tuple(t for t in out if t)


@lru_cache(1500)
def grams(t, n=4):
    # a run said over and over (啊啊啊啊, la la la la) says nothing about which song it is
    return {t[i : i + n] for i in range(len(t) - n + 1) if len(set(t[i : i + n])) > n // 2}


def share(heard, sheet):
    """How much of what is heard is in the sheet: 0 to 1."""
    h, s = grams(tokens(heard)), grams(tokens(sheet))
    # a line or two is a notice or a sample, not a lyric: "instrumental, please enjoy" is on thousands of pages
    return len(h & s) / len(h) if len(h) >= 12 and len(s) >= 20 else 0.0


START, SOFT = re.compile(r"[bpmfdtngkhjqxzcsryw]?"), dict(zip("bpdtgkjqxzcsfhmn", "pbtdkgqjqczchfnm"))
sounds = {}


@lru_cache(4096)
def spelled(text):
    """Every different line of a text as three rows of numbers: the syllable, its start, its end. And the starts next to each."""
    out, seen = [], set()
    for l in text.split("\n"):
        t = tokens(l)
        if t and t not in seen and not re.search(r"[:：]", l):
            seen.add(t)
            out += t
    n = lambda x: sounds.setdefault(x, len(sounds))
    cut = [(START.match(t)[0], t) for t in out]
    return np.array([[n(t), n("^" + i), n("$" + t[len(i) :]), n("^" + SOFT.get(i, "~"))] for i, t in cut]).reshape(-1, 4).T


def pile(sheets):
    """Many lyrics end to end, four empty places between them, so that a thousand are gone through as one."""
    l = [spelled(x) for x in sheets]
    gap = np.full((4, 4), -1)
    at = np.cumsum([0] + [x.shape[1] + 4 for x in l[:-1]])
    return np.concatenate([y for x in l for y in (x, gap)], axis=1).astype("i4"), at


def runs(q, on):
    """The best stretch of q found in each lyric, sound by sound, near sounds and gaps of up to three allowed."""
    s, at = on
    had, top = np.zeros(s.shape[1] + 1, "f4"), np.zeros(len(at), "f4")
    none = s[0] < 0
    for a0, i, e, near in q.T:
        x = np.full(s.shape[1], -1, "f4")
        x[s[1] == i] = -0.4
        x[s[2] == e] = 0.3
        x[(s[2] == e) & (s[1] == near)] = 0.8
        x[s[0] == a0] = 1.5
        t = np.maximum(0, np.maximum(had[:-1] + x, had[1:] - 1))
        t[none] = 0
        for _ in range(3):
            t[1:] = np.maximum(t[1:], t[:-1] - 1)
        t[none] = 0
        top = np.maximum(top, np.maximum.reduceat(t, at))
        had = np.concatenate([[0], t]).astype("f4")
    return top


strangers, shelf, piles = [], [], {}  # lyrics of other songs, to see what a wrong song gives by chance; every lyric read so far, with its song


def said_in(heard):
    q = [x for p in heard.split("\n") if (x := spelled(p)).shape[1] >= 8]
    return q if sum(x.shape[1] for x in q) >= 40 else []


@lru_cache(64)
def chance(heard):
    q, on = said_in(heard), piles.get("strangers") or piles.setdefault("strangers", pile(strangers))
    got = sum(runs(x, on) for x in q)
    mid = float(np.median(got))  # a copy of the song itself among them moves neither the middle nor the spread
    return mid, max(1.4826 * float(np.median(np.abs(got - mid))), 0.04 * sum(x.shape[1] for x in q), 1.0)


@lru_cache(2048)
def aligned(heard, sheet):
    """How far a rough transcript fits this lyric better than it fits other songs' lyrics, in standard deviations.
    A voice sped up or buried in drums is written down wrong in half its words, and its order of sounds still holds.
    26 songs known by other ways: 7.9 to 29.9 on their own lyric, and 3.9 at most on 60 lyrics of other songs."""
    q = said_in(heard)
    if not q or spelled(sheet).shape[1] < 40 or len(strangers) < 60:
        return 0.0
    mid, wide = chance(heard)
    return (float(sum(runs(x, pile([sheet])) for x in q)[0]) - mid) / wide


@lru_cache(64)
def shelved(heard):
    """The songs on the shelf whose lyric fits what is heard."""
    q = said_in(heard)
    if not q or len(strangers) < 60:
        return []
    mid, wide = chance(heard)
    got = (sum(runs(x, piles.get("shelf") or piles.setdefault("shelf", pile([c["lyric"] for c in shelf]))) for x in q) - mid) / wide
    return [shelf[i] for i in np.argsort(-got)[:6] if got[i] >= ROUGH + 2]  # the best of thousands needs more


ROUGH = 6  # aligned() from here on is the song


def fit(heard, sheet):
    """How well what is heard fits a lyric, 0 to 1: the words where they are written down right, else their sounds."""
    much = share(heard, sheet)
    if much >= 0.12 or not sheet:
        return much
    z = aligned(heard, sheet)
    return max(much, min(0.6, z / 50)) if z >= ROUGH else much


def nearest(heard, sheet):
    """The line of the sheet that sounds most like something heard, for a transcript too rough for sung()."""
    on, best = pile([heard.replace("\n", " ")]), (0, "")
    for l in sheet.split("\n"):
        q = spelled(l)
        if q.shape[1] >= 5:
            best = max(best, (float(runs(q, on)[0]) / q.shape[1], l.strip()), key=lambda x: x[0])
    return best[1] if best[0] > 0.6 else ""


def named_after(title, sheet):
    """Is the clip named after a line of this lyric? 我能嘤嘤嘤也能冷冰冰 is one of 恋爱吗弟弟."""
    s = " ".join(tokens(sheet))
    # 感情是世界最粘的胶水 is sung 感情是世界上最粘的胶水: a sound or two may differ in a line of eight or more
    return any(len(set(t := tokens(n))) >= 6 and (" ".join(t) in s or (len(t) >= 8 and len(s) > 40 and float(runs(spelled(n), pile([sheet]))[0]) >= 1.3 * len(t))) for n in [title] + names_in(title))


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


swapped = set()  # songs whose files were fetched by the name found here: to hear that name in them proves nothing


def kept(key, make):
    if db and not key.endswith(":"):
        with dbl:
            r = db.execute("select v from kept where k=?", (key,)).fetchone()
        if r:
            return json.loads(r[0])
    kind, of = (key.split(":") + [""])[:2]
    if of in swapped and kind in ("heard", "sung", "apart", "same"):
        return [None, ""] if kind == "same" else []
    try:
        v = make()
    except Unsure as e:
        return e.args[0]
    if db and v is not None and not key.endswith(":"):
        with dbl:
            db.execute("insert or replace into kept values(?,?)", (key, json.dumps(v, ensure_ascii=False)))
            db.commit()
    return v


GAP = {"netease": 0.15, "kugou": 0.1, "kugou-sound": 0.12, "netease-sound": 0.25, "lrclib": 0.5, "shazam": 2.5, "qq": 0.4, "apple": 3.2, "youtube": 1.5}  # seconds between two asks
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


def credited(i):
    """The recording a cover is credited to, by its number: some are in no search."""

    def make():
        r = ask("netease", f"https://music.163.com/api/song/detail?ids=[{i}]", Referer="https://music.163.com/")
        return None if r is None else [dict(at="netease", id=x["id"], title=x["name"], artist="/".join(n["name"] for n in x["artists"]), sec=round(x["duration"] / 1000), first=True, cover=False, of=None, when=(x.get("album") or {}).get("publishTime") or 0, love=(x.get("popularity") or 0) / 20, lyric="") for x in r.get("songs") or []]

    return kept(f"by:{i}", make) or []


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


def length(path):
    import av

    with av.open(path) as c:
        return (c.duration or 0) / 1e6


def talk(title, artist):
    """What people wrote under the clip's own QQ Music page. The page's robot (元宝) only reads the credits back, so it is left out."""

    def make():
        a1 = re.split(r"[\n/、,&]", artist)[0].strip()
        t1 = re.sub(r"[(（].*", "", title).strip()
        for q in dict.fromkeys((f"{title} {a1}", f"{t1} {a1}", t1)):
            r = ask("qq", "https://c.y.qq.com/splcloud/fcgi-bin/smartbox_new.fcg?" + urlencode(dict(format="json", key=q)), Referer="https://y.qq.com/")
            if r is None:
                return None
            l = [x for x in ((r.get("data") or {}).get("song") or {}).get("itemlist") or [] if same_who(x["singer"], artist) and core(x["name"]) == core(title)]
            if l:
                break
        else:
            return []
        out = []
        for n in range(4):
            r = ask("qq", "https://c.y.qq.com/base/fcgi-bin/fcg_global_comment_h5.fcg?" + urlencode(dict(biztype=1, topid=l[0]["id"], cmd=8, needcommentcrit=0, pagenum=n, pagesize=25, format="json", outCharset="utf-8", reqtype=2, platform="yqq", g_tk=5381, loginUin=0)), Referer="https://y.qq.com/")
            if r is None:
                return None
            new = [x for k in (("comment", "hot_comment") if not n else ("comment",)) for x in (r.get(k) or {}).get("commentlist") or []]
            for x in new:
                out.append((x.get("nick") or "", x.get("rootcommentcontent") or ""))
                out += [(y.get("subcommentnick") or "", y.get("subcommentcontent") or "") for y in x.get("middlecommentcontent") or []]
            if len(new) < 20:
                break
        return list(dict.fromkeys(t.replace("\\n", " ").strip() for w, t in out if t and "元宝" not in w + t))

    return kept(f"talk:{title}|{artist}", make) or []


def videos(title):
    """What people call their videos of a clip named after a sung line: 江辰 - 成全『我愛上一張臉失去所有底線』. Titles only."""
    line = next((n for n in names_in(title) if len(tokens(n)) >= 5), "")

    def make():
        with locks["youtube"]:
            time.sleep(max(0, turn.get("youtube", 0) + GAP["youtube"] - time.time()))
            turn["youtube"] = time.time()
        if rest.get("youtube", 0) > time.time():
            return None
        try:
            h = urlopen(Request("https://www.youtube.com/results?" + urlencode(dict(search_query=line, hl="zh-CN")), headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "zh-CN"}), timeout=10).read().decode("utf8", "ignore")
        except Exception as e:
            if getattr(e, "code", 0) in (403, 429):
                rest["youtube"] = time.time() + 1800
            return None
        got = [json.loads('"' + x + '"') for x in re.findall(r'"videoRenderer":\{.*?"title":\{"runs":\[\{"text":"((?:[^"\\]|\\.)*)"', h)]
        return got if "ytInitialData" in h else None

    want = tokens(line)
    # 不想删去又不敢想 is 不舍删去又不敢想 to others: one sound of eight may differ
    has = lambda t: f" {' '.join(want)} " in f" {' '.join(tokens(t))} " or (len(want) >= 8 and len(tokens(t)) >= 8 and float(runs(spelled(line), pile([t]))[0]) >= 1.15 * len(want))
    return [t for t in kept(f"yt:{line}", make) or [] if has(t)] if line else []


def shown_in(films, c, title, artist):
    """A video title with the clip's line in it that names this song and its singer, or two that name either."""
    own, got = " ".join(tokens(title + " " + artist)), []
    has = lambda n, t: len(tokens(n)) >= 2 and " ".join(tokens(n)) not in own and f" {' '.join(tokens(n))} " in f" {' '.join(tokens(t))} "
    for t in films:
        song, singer = any(has(n, t) for n in aka(c["title"])), any(has(w, t) for w in who(c["artist"]))
        if song or singer:
            got.append((song + singer, t))
    got.sort(key=lambda x: -x[0])
    return got[0][1][:90] if got and (got[0][0] == 2 or len(got) >= 2) else ""


def aka(title):
    """Every name in a title: 사랑을 했다 (LOVE SCENARIO) has two."""
    return {n.strip() for n in names_in(title) + re.findall(r"[(（]([^()（）]+)[)）]", title) if len(flat(n)) >= 2 and not re.search(EDITED, low(n))}


def said_by(people, c, title, artist):
    """The comment that names this song or its singer, and not only the clip itself."""
    own = flat(title + artist)
    names = {n for n in aka(c["title"]) if flat(n) not in own}
    singers = [flat(w) for w in who(c["artist"]) if (len(tokens(w)) >= 2 or len(flat(w)) >= 4) and flat(w) not in own]
    for t in people:
        x = low(t)
        if len(t) > 45 or re.search("(?<!好)像|不是|误导|同名", x):  # an advert, or "sounds like"
            continue
        for n in names:
            han = re.search(r"[\u4e00-\u9fff]", n)
            sure = len(tokens(n)) >= 4 if han else len(flat(n)) >= 8  # a short name is also a plain word
            if (f"《{low(n).strip()}》" in x and len(flat(t)) < len(flat(n)) + 14) or (flat(n) in flat(t) and (sure or (re.search("原曲|原版|原唱|原歌|歌名|原名|这是|就是", x) and len(flat(t)) < len(flat(n)) + 10))):
                return t[:80]
        if any(w in flat(t) for w in singers):
            return t[:80]
    return ""


def hints(people, title, films=()):
    """Song names people give under the clip or over their videos of it, to look at first."""
    got = Counter()
    for t in films:
        for m in re.findall(r"《([^》]{1,24})》", t) + re.findall(r"^[^-–『「]{1,20}\s*[-–]\s*([^-–『「【(（|]{1,24}?)\s*[『「【(（|]", t):
            got[m.strip()] += 1
    for t in people:
        if len(t) <= 45:
            for m in re.findall(r"^.{0,12}《([^》]{1,24})》.{0,6}$", t) + re.findall(r"(?:原曲|原版|原歌|歌名)名?(?:应该|好像|就)?(?:是|叫|[:：])\s*([^，。,!！?？《》\[]{2,40})", t) + re.findall(r"^(?:@\S+[:：]?)?\s*([^，。,!！?？《》\[]{2,40}?)\s*原曲$", t):
                got[re.sub(r"[吧吗么嘛啊呀]+$", "", m).strip()] += 1
    return [n for n, _ in got.most_common() if len(flat(n)) > 1 and core(n) != core(title) and not re.search("什么|啥|哪|有没有|求", n)][:3]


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

    out = []
    if isinstance(path, str) and path.endswith(".pcm"):  # three seconds at a time: five whole stems at once are 2 GB
        r, x = av.AudioResampler(format="flt", layout="mono", rate=rate), np.memmap(path, "<i2", "r")
        for i in range(0, len(x) // 2 * 2, 1 << 18):
            y = np.array(x[i : i + (1 << 18)])
            f = av.AudioFrame.from_ndarray(y[: len(y) // 2 * 2].reshape(1, -1), format="s16", layout="stereo")
            f.sample_rate = 44100
            out += [g.to_ndarray()[0] for g in r.resample(f)]
        return np.concatenate(out + [g.to_ndarray()[0] for g in r.resample(None)])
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


def find(heard, marks, title, artist, sec, told=()):
    """The best song for what is heard: (candidate, share of the words, every candidate of the same song)."""
    text, got, jobs = "\n".join(heard), {}, []
    # a song not named as an edit is first of all itself
    its = lambda c: not is_edit(title, artist) and same_who(c["artist"], artist) and core(c["title"]) == core(title)
    from_sound = [m["title"] for m in marks if m["n"] >= 2][:3]
    names = list(dict.fromkeys(n for t in [title] + from_sound + list(told) for n in names_in(t)))[:8]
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
    trust = lambda c: 3 * c["first"] - 2 * c["cover"] - 3 * is_edit(c["title"], c["artist"]) + c["love"] / 2
    look = [c for c in got.values() if len(tokens(c["lyric"])) > 30]
    if not text and (more := [c for c in got.values() if c not in look and c["lyric"] and named_after(title, c["lyric"])][:6]):
        list(many.map(sheet, more))
        look += more
    for batch in (order[:3], order[3:7], order[7:]):  # the likeliest names first; the rest only while none fits
        new = [c for n in batch for c in sorted(byname[n], key=lambda c: -trust(c))[:2] if c not in look]
        look += new
        if text:
            list(many.map(sheet, new))
            for c in look:
                c["share"] = share(text, c["lyric"])
            if max((c["share"] for c in look), default=0) >= 0.3:
                break
    if text and max((c["share"] for c in look), default=0) < 0.12:  # written down too roughly for its words: by their sounds
        for c in look + [dict(c) for c in shelved(text)]:
            c["share"] = fit(text, c["lyric"])
            if c["share"] >= 0.12 and c not in look:
                look.append(c)
                got.setdefault((c["at"], c["id"]), c)
    if text:
        if not look:
            return None, 0, []
        top = max(look, key=lambda c: (c["share"] + 0.02 * trust(c)))
        most = top["share"]
    else:
        l = [c for c in look if core(c["title"]) in named or named_after(title, c["lyric"])]
        if not l:
            return None, 0, []
        # seven sounds in a row out of another song's lyric are no accident, whoever sells the clip under that line
        line = lambda c: len(tokens(core(title))) >= 7 and core(c["title"]) != core(title) and named_after(title, c["lyric"])
        top, most = max(l, key=lambda c: (tokens(core(c["title"])) in {tokens(core(t)) for t in told} and line(c), line(c), its(c), tokens(core(c["title"])) in {tokens(core(t)) for t in told}, named_after(title, c["lyric"]), core(c["title"]) == core(title), trust(c))), 0
    # the same song by everyone who sang it: the same words, whatever the name
    if text and most < 0.12:
        l = [c for c in look if core(c["title"]) in named or named_after(title, c["lyric"])]
        if not l:
            return None, most, []
        top = max(l, key=lambda c: (its(c), named_after(title, c["lyric"]), core(c["title"]) in {core(t) for t in from_sound}, trust(c)))
    # the best fit is often the clip's own page; the song under another name with nearly its words is looked up as well
    tops = [top] + sorted([c for c in look if text and c["share"] >= 0.35 and core(c["title"]) != core(top["title"])], key=lambda c: -trust(c))[:1]
    for n in dict.fromkeys((names_in(c["title"]) or [c["title"]])[0] for c in tops):
        for j in [many.submit(netease, n), many.submit(kugou, n), many.submit(netease, n + " 原唱"), many.submit(kugou, n + " 原唱")]:
            add(j.result())
    # who the covers say they are of, 把回忆拼好给你 by 王贰浪, even when no search for the name shows that recording
    names_of = {core(c["title"]) for c in tops}
    said_of = Counter((c["of"]["title"], c["of"]["artist"], c["of"]["id"]) for c in got.values() if c["of"] and (c is top or core(c["title"]) in names_of) and not is_edit(c["of"]["title"], c["of"]["artist"]))
    for t, w, i in [k for k, _ in said_of.most_common(2)]:
        add(netease(f"{t} {w}"))
        if not any(same_who(c["artist"], w) and flat(c["title"]) == flat(t) for c in got.values()):
            add(credited(i))
    own = sheet(top)
    known = {flat(n) for c in tops for n in aka(c["title"])} | {core(c["title"]) for c in tops}
    kin = [c for c in got.values() if core(c["title"]) in known or known & {flat(n) for n in aka(c["title"])} or (c.get("share", 0) > 0.7 * most > 0.1)]
    kin = [top] + [c for c in sorted(kin, key=lambda c: -trust(c)) if c is not top][:9]
    list(many.map(sheet, kin))
    for c in kin:
        c["share"] = fit(text, c["lyric"]) if text else 0
        c["like"] = max(share(own, c["lyric"]), share(c["lyric"], own)) if own and c["lyric"] else 0
    kin = [c for c in kin if c is top or c["like"] > 0.35 or (not c["lyric"] and core(c["title"]) == core(top["title"]) and not own)]
    votes = Counter(core(c["of"]["title"]) + "|" + flat(c["of"]["artist"]) for c in kin if c["of"])
    firsts = Counter(w for _, w in {(c["at"], w) for c in kin if c["first"] for w in who(c["artist"])})  # each shop has one say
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
        if re.search(r"[(（]", c["title"]) and any(flat(k["title"]) == core(c["title"]) and same_who(k["artist"], c["artist"]) for k in kin):  # 晚安 before 晚安 (%歌手)
            s -= 2
        if any(w in wrote for w in who(c["artist"])):  # sung by who wrote it
            s += 2
        if c.get("day") and days and c["day"] == days[0]:
            s += 0.7
        return s

    again = lambda c: sec and abs(c["sec"] - float(sec)) <= 1 and not c["first"] and c.get("share", 0) > 0.9 and not same_who(c["artist"], artist)
    for c in kin:
        c["again"] = bool(again(c))
    best = max([c for c in kin if not c["again"]] or kin, key=rank)
    return best, best.get("share", 0), kin


def page_of(m):
    """A release a listener named, in the catalogs, with its lyric read."""
    l = [c for c in netease(f"{m['title']} {m['artist']}") + kugou(f"{m['title']} {m['artist']}") if flat(c["title"]) == flat(m["title"]) and same_who(c["artist"], m["artist"])]
    return next((c for c in l if sheet(c)), l[0] if l else None)


def fits(m, kin, lyric, title="", artist=""):
    """Is what a listener named this same song? Two songs can share a name, so their words are compared where both have them."""
    kins = {core(c["title"]) for c in kin} | {flat(n) for c in kin for n in aka(c["title"])}  # 幻昼 is also Illusionary Daytime
    names = [m["title"]] + names_in(m["title"])
    named = any(core(n) in kins for n in names) or named_after(m["title"], lyric)
    # "dj－眼嘴鼻눈, 코, 입（环绕）" has the song's whole name in it
    named = named or any(k in flat(m["title"]) for k in kins if len(tokens(k)) >= 3 or len(k) >= 8)
    if any(same_who(m["artist"], c["artist"]) and core(c["title"]) == core(m["title"]) for c in kin):
        return True
    # asked for 幻昼, NetEase answers first with Shirfine's Illusionary Daytime: the name everybody calls it by
    if kin and (l := netease(names[-1])[:1]) and l[0]["first"] and l[0]["love"] >= 4 and core(l[0]["title"]) == core(kin[0]["title"]) and same_who(l[0]["artist"], kin[0]["artist"]):
        return True
    l = page_of(m)
    if l and len(tokens(l["lyric"])) > 30 and len(tokens(lyric)) > 30:
        return max(share(l["lyric"], lyric), share(lyric, l["lyric"])) > (0.1 if named else 0.35)
    # no words to compare: a name of one or two words (Summer) is on many songs, and counts only when it is the clip's own
    return named and (any(len(tokens(n)) >= 4 for n in names) or (is_edit(title, artist) and core(m["title"]) in {core(n) for n in names_in(title)}))


def origin(title, artist, sec=0, file="", voice="", key="", card=""):
    """The sound and the clip's own pages first. Only a song these two do not settle has its words written down."""
    marks, pieces, hits = [], [], []
    own, by, timed = qq(title, artist)
    if len(grams(tokens(own))) < 12:
        own, timed = "", []
    shop, people, films = "QQ Music", [], []
    if not own:
        a1 = re.split(r"[\n/、,&]", artist)[0].strip()
        for c in [c for q in (title, (names_in(title) or [title])[0]) for c in kugou(f"{q} {a1}") if same_who(c["artist"], artist) and core(c["title"]) == core(title) and (not sec or abs(c["sec"] - sec) <= 3)][:2]:
            if len(grams(tokens(t := sheet(c)))) >= 12:
                own, by, shop = t, by or c.get("by") or [], "Kugou"
                break
    edited = is_edit(title, artist)
    if file:
        marks = listen(file, key)
        pieces = (kept(f"sung:{key}", lambda: None) if key else None) or []

    def look():
        words = [p[1] if isinstance(p, list) else p for p in pieces]
        got = judge(title, artist, sec, marks + layered(hits), words, own, by, shop, people, films)
        if got[0]["ways"] < 2 and words and marks:  # a sample said over it can be another song's words: then its name and its sound
            other = judge(title, artist, sec, marks + layered(hits), [], own, by, shop, people, films)
            mine = lambda r: (r[0]["ways"], bool(r[1]) and core(r[1]["title"]) in {core(n) for n in names_in(title)})
            if mine(other) > mine(got):
                other[0]["how"].append("words: what is sung in it is from " + (f"{got[1]['title']} / {got[1]['artist']}" if got[0]["ways"] else "no song found"))
                return other
        return got

    out, best, kin = look()
    if voice and (edited or (out["ways"] < 2 and not out.get("same"))):  # an edit can hold several songs
        hits = listen_apart(voice, key)
        out, best, kin = look()
    if file and not pieces and (out["ways"] < 2 or not any(h.startswith("sound") for h in out["how"])) and (not out.get("same") or "name another" in " ".join(out["how"])):
        pieces = transcribe(voice or file, key, 3 if own else 6)
        out, best, kin = look()
    # what is heard in a stand-in says less, so then the comments and the video titles are asked as well
    long = length(file) if file and file != voice and sec else 0
    other = bool(long) and abs(long - float(sec)) > 6
    thin = lambda: out["ways"] - (len({"sound", "words"} & set(out.get("proof") or [])) if other else 0) < 2 and not out.get("same")
    if thin() and (people := talk(title, artist)):
        out, best, kin = look()
    if thin() and (films := videos(title)):
        out, best, kin = look()
    if other:
        out["stand_in"] = round(long)
        if not out.get("same") and {"sound", "words"} & set(out.get("proof") or []):  # Superstar (DJ版) can be S.H.E's or Joe Stone's: the title found the file, so it is one way
            out["proof"] = [p for p in out["proof"] if p not in ("sound", "words")] + ["stand-in"]
            out["ways"] = len(out["proof"])
            out["sure"] = sure_of(out["ways"], out.get("first_known"))
            out["how"].append(f"stand-in: the file is not his clip but a version found by its title, {long:.0f} s long, so all that is heard in it is one way")
    if told := [t for t in people if len(t) <= 45 and re.search("《|(?:原曲|原版|伴奏|旋律|原名|歌名)(?:名)?(?:应该|好像|就)?(?:是|[:：])|原曲$", t) and not re.search("什么|啥|哪|有没有|求|吗", t)][:6]:
        out["people"] = told  # what they say of it, for whoever checks by hand: "the beat is 一格格"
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
        edit = is_edit(g["m"]["title"], g["m"]["artist"])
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
            lead = b2 and b2["first"] and core(b2["title"]) == core(n) and not re.search(EDITED + "|phonk", low(b2["title"]))
            got.append(dict(title=n, artist=None, sec=None, role="voice", **{"from": None, "to": None}, how=["the mix's own title names it; whose song it is is not proven"], sure=0.3, **({"maybe": dict(title=b2["title"], artist=b2["artist"].replace("、", "/"), sec=b2["sec"])} if lead else {})))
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


sure_of = lambda ways, first: round((0.3, 0.8, 0.95, 0.98, 0.99)[min(ways, 4)] * (1 if first else 0.8), 2)  # first: a catalog says who sang it first


def judge(title, artist, sec, marks, heard, own, by, shop="QQ Music", people=(), films=()):
    edited = is_edit(title, artist)
    heard = [h for h in heard if len(tokens(h)) >= 5]
    told = hints(people, title, films)
    best, much, kin = find(own.split("\n") if own else heard, marks, title, artist, sec, told)
    if own and heard and (not best or much < 0.3 or fit("\n".join(heard), sheet(best)) < 0.05):  # its page says something else than is sung
        b2, m2, k2 = find(heard, marks, title, artist, sec, told)
        # what is sung decides, unless the audio is plainly some other song than the one asked for
        if b2 and m2 >= 0.15 and (not best or much < 0.3 or core(b2["title"]) in {core(n) for n in names_in(title)} or named_after(title, sheet(b2))):
            best, much, kin, own, by = b2, m2, k2, "", []
    how, proof = [], []  # each kind of proof counts once
    if best and own and not edited and set(by) & set(who(artist)) and is_edit(best["title"], best["artist"]):  # his own song, and the best found is a DJ's cut of it
        best = next((c for c in kin if same_who(c["artist"], artist) and core(c["title"]) == core(title)), None) or dict(best, at="qq", id="", title=title, artist=re.sub(r"[\n、]", "/", artist), sec=round(float(sec or 0)), lyric=own, by=list(by), of=None)
        kin = [best] + [c for c in kin if c is not best]
    # the sound: a window alone is noise
    clear = [m for m in marks if m["n"] >= 2]
    if best and best.get("again") and (c := next((c for m in clear if core(m["title"]) == core(best["title"]) and not same_who(m["artist"], best["artist"]) and (c := page_of(m)) and not is_edit(c["title"], c["artist"])), None)):
        best, kin = c, [c] + kin
    if best and best.get("again") and not edited:  # his own song, sold a second time under another account
        best = dict(best, at="qq", id="", title=title, artist=re.sub(r"[\n、]", "/", artist), again=False)
        kin = [best] + kin
    if not best:
        if clear:
            how.append("sound: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" for m in clear[:3]))
        return dict(error="No original was found", sure=0, ways=0, how=how, heard=" ".join(heard)[:200]), None, []
    lyric = sheet(best)
    kin = [best] + [c for c in kin if c is not best]

    # a listener that names the clip itself says which file this is, and nothing about the song it was made from
    itself = lambda t, w: core(t) == core(title) and same_who(w, artist)
    good = [m for m in clear if (not itself(m["title"], m["artist"]) or itself(best["title"], best["artist"])) and fits(m, kin, lyric, title, artist)]
    named = core(best["title"]) in {core(n) for n in names_in(title)}
    lined = named_after(title, lyric) or any(named_after(title, c["lyric"]) for c in kin if c.get("like", 0) > 0.35)  # one singer's sheet writes a line otherwise
    # two windows of eight are thin: they count beside a name that fits, or beside another listener
    if good and (named or lined or sum(m["n"] for m in good) >= 3):
        proof.append("sound")
        how.append("sound: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" + (f" ({m['back']})" if m["back"] else "") for m in good[:3]))
    elif others_ := [m for m in clear if not itself(m["title"], m["artist"])]:
        how.append("the listeners name another song: " + "; ".join(f"{m['at']} {m['n']}/{m['of']} {m['title']} / {m['artist']}" for m in others_[:3]))
    elif clear:
        how.append(f"the listeners name the clip itself: {clear[0]['at']} {clear[0]['n']}/{clear[0]['of']}")
    text = "\n".join(heard)
    much = share(text, lyric)
    line = sung(text, lyric) if text else ""
    if much >= enough(text) and line:
        proof.append("words")
        how.append(f"words: {much:.0%} of what is sung is in its lyric")
    elif text and (z := aligned(text, lyric)) >= ROUGH:
        proof.append("words")
        line = line or nearest(text, lyric)
        how.append(f"words: written down roughly, and their sounds fit its lyric {z:.0f} deviations better than other songs' (4 is the most a wrong song gave)")
    elif text:
        how.append(f"words: only {much:.0%} of what is sung is in its lyric")
    page, both = share(own, lyric), sorted(set(by) & (set(best.get("by") or []) | {w for w in who(best["artist"])}))
    if same_who(best["artist"], artist) and not (named or lined):  # another track of the same uploader, with the same notice under it
        page, both = 0, []
    both = [w for w in both if w not in who(artist)]  # an uploader who credits himself says nothing
    if page >= 0.35:
        proof.append("page")
        line = line or sung(own, lyric)
        how.append(f"its {shop} page: {page:.0%} of its lyric is this song's")
    if both and (page >= 0.35 or named):
        proof.append("writer")
        how.append(f"writer: its {shop} page credits {', '.join(both[:3])}, who wrote this song")
    if page >= 0.5 and named and len(tokens(own)) >= 40:
        proof.append("name")  # the words alone would have found the song, so that its name agrees is a second sign
    # NetEase keeps its own pages: the clip's one there is a second book that can say the same
    for c in kin + netease(f"{title} {re.split(r'[/、,&\s]', artist.strip())[0]}"):
        if c["at"] == "netease" and c["id"] != best["id"] and same_who(c["artist"], artist) and core(c["title"]) == core(title) and (not sec or abs(c["sec"] - sec) <= 3):
            of = c["of"] and core(c["of"]["title"]) == core(best["title"]) and same_who(c["of"]["artist"], best["artist"])
            his = share(sheet(c), lyric)
            if of or his >= 0.35:
                proof += ["credit" if of else "page"]  # the same label pastes the same lyric in every shop: one word, said twice
                how.append("its NetEase page: " + ("names this song as its original" if of else f"{his:.0%} of its lyric is this song's"))
                break
    if said := said_by(people, best, title, artist):
        proof.append("people")
        how.append(f"people: under its page someone wrote “{said}”")
    if film := shown_in(films, best, title, artist):
        proof.append("videos")
        how.append(f"videos: one with the clip's line is titled “{film}”")
    if named:
        how.append("name: the clip's own name without the edit's words")
    if lined:
        # 你偷走我习惯的世界怎么还 is in 左转灯 and nowhere else; 你的眼眸才是真迹 is in four songs, and proves none
        n = next(n for n in [title] + names_in(title) if any(named_after(n, c["lyric"]) for c in [best] + kin))
        with_it = {flat(c["title"] + c["artist"]): c for q in dict.fromkeys([n] + names_in(n)[:1]) for c in netease(q, True) if named_after(n, c["lyric"])}
        with_it = [c for c, _ in zip(with_it.values(), range(10))]
        list(many.map(sheet, with_it))
        its = [c for c in with_it if max(share(c["lyric"], lyric), share(lyric, c["lyric"])) >= 0.35]
        if len(tokens(n)) >= 7 and len(its) >= 3 and len(its) >= 0.9 * len(with_it):
            proof.append("title")
            how.append(f"title: the clip is named after a line only this song has ({len(its)} of {len(with_it)} lyrics with it)")
        else:
            how.append("name: the clip is named after a line of its lyric")
        line = line or sung(n, lyric)
    first = sorted({c["at"] for c in kin if c["first"] and same_who(c["artist"], best["artist"])})
    if any(c["of"] and same_who(c["of"]["artist"], best["artist"]) for c in kin):
        first.append("a cover's credit")
    how.append(("first recording: " + " and ".join(first) + " say so") if first else "first recording: no catalog says whose it is")
    out = dict(title=re.sub(r"\s+", " ", best["title"]).strip(), artist=best["artist"].replace("、", "/"), sec=best["sec"], line=line, how=how)
    # the ways prove the song; who sang it first is a second question, and "first_known" says whether a catalog answers it
    count = lambda known: out.update(proof=(l := list(dict.fromkeys(proof))), ways=len(l), sure=sure_of(len(l), known), first_known=bool(known))
    count(first)
    if best.get("again"):  # its words are the clip's own, written down by a machine for both
        proof = [p for p in proof if p not in ("page", "name", "writer")]
        count(first)
    alike = not edited and core(best["title"]) == core(title) and sec
    # HYUKOH & 落日飛車 in one shop is 落日飞车 in another: one title, one length to the second, one name inside the other
    inside = lambda a, b: f" {' '.join(tokens(a))} " in f" {' '.join(tokens(b))} "
    one = alike and abs(best["sec"] - float(sec)) <= 1 and (inside(best["artist"], artist) or inside(artist, best["artist"]))
    if one or (same_who(best["artist"], artist) and core(best["title"]) == core(title) and not edited):
        out["same"] = True
        proof = [p for p in proof if p not in ("page", "name")]  # it is itself, which says nothing
        if set(by) & set(who(artist)):
            proof.append("writer")
            how.append(f"writer: its {shop} page says its own singer wrote it")
        if l := sorted({c["at"] for c in kin if c["first"] and same_who(c["artist"], artist) and core(c["title"]) == core(title) and (not sec or abs(c["sec"] - sec) <= 3)}):
            proof.append("catalog")
            how.append(f"catalog: {' and '.join(l)} list this very song, singer and length as an original")
        if not proof and len(grams(tokens(own))) >= 40:
            proof.append("page")
            how.append(f"its {shop} page: no other song has its words")
        count(first or "catalog" in proof)
    elif same_who(best["artist"], artist) and core(best["title"]) == core(title) and not best["first"] and (re.search(EDITED, low(best["title"])) or abs(best["sec"] - float(sec or 0)) <= 1):
        proof = []  # the search came back to the edit itself, which is no original
    elif alike and float(sec) >= 0.75 * best["sec"]:
        out["own_version"] = True  # 恋人 by 李荣浩: a whole song in another singer's voice and no DJ's cut, so the voice he liked is this one
    out["ids"] = {c["at"]: c["id"] for c in reversed(kin) if same_who(c["artist"], best["artist"]) and abs(c["sec"] - best["sec"]) <= 3 and c["at"] != "lrclib"}
    # the audio came from a search by name and can be some other song: its page says one thing, the sound of the file another
    far = max((m for m in clear if not itself(m["title"], m["artist"]) and m["n"] >= m["of"] / 2 and "music alone" not in m["at"]), key=lambda m: m["n"] / m["of"], default=None)
    if far and not good and page >= 0.35 and fit(text, lyric) < 0.05 and (c := page_of(far)) and (fit(text, sheet(c)) >= 0.12 or far["n"] >= 0.7 * far["of"]):
        out["file_is"] = {k: c[k] for k in ("title", "artist", "sec")}
        how.append(f"the file here is another song: {c['title']} / {c['artist']}")
    others = {}  # 年轮 has two: the one who wrote it and the one it was written for
    for c in kin:
        if c["first"] and not same_who(c["artist"], best["artist"]) and not re.search(EDITED, low(c["title"])):
            others.setdefault(flat(c["artist"]), {k: c[k] for k in ("title", "artist", "sec")})
    if others:
        out["others"] = list(others.values())[:3]
    if alike and not one and len(others) >= 3 and "sound" not in proof:
        out["own_version"], out["first_known"] = True, False  # Jingle Bells: four singers are each marked first, so it is nobody's
    # a rapper's own track no catalog marks: its page credits its own singer, and no other song has its words
    if not proof and not edited and not told and set(by) & set(who(artist)) and len(grams(tokens(own))) >= 40 and share(own, lyric) < 0.2:
        how.append(f"its {shop} page: written by its own singer, and no other song has its words")
        return dict(title=title, artist=re.sub(r"[\n、]", "/", artist), sec=sec, line=lines([own], 1)[0] if lines([own], 1) else "", how=how, ways=1, proof=["page"], sure=0.8, same=True), None, []
    if not proof:  # a name alone proves nothing: it is only a place to look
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
    song_of = {}
    for (v,) in db.execute("select v from kept where k like 'ne_:%' or k like 'kg:%'"):
        for c in json.loads(v) or []:
            song_of.setdefault(f"ly:{c['at']}:{c['id']}", c)
    seen = set()
    for k, v in db.execute("select k,v from kept where k like 'ly:%' order by k"):
        t = words_of(json.loads(v) or "")
        if k in song_of and len(tokens(t)) > 60 and t[:40] not in seen:
            seen.add(t[:40])
            shelf.append(dict(song_of[k], lyric=t, by=writers(json.loads(v))))
    strangers.extend(c["lyric"] for c in random.Random(7).sample(shelf, min(240, len(shelf))))
    link = os.path.join(lib, "heard.mjs")
    a.heard = a.heard or (link if os.path.exists(link) else "")
    songs = {}
    for l in json.load(open(os.path.join(lib, "lists.json"))):
        for s in l["songs"]:
            songs.setdefault(s["key"], s)
    for k in songs:
        card = f"{lib}/src/{k}.json"
        if os.path.exists(card) and " by " in (json.load(open(card)).get("near") or ""):
            swapped.add(k)
    out = os.path.join(lib, "origin.json")
    done = json.load(open(out)) if os.path.exists(out) else {}
    wl = threading.Lock()

    def paths(k):
        f = [p for p in glob.glob(f"{lib}/src/{k}.*") if re.search(r"\.(m4a|mp3|webm|opus|flac|wav|ogg|mp4|aac)$", p)]
        v = [p for p in (f"{root}/{k}/vocals.flac", f"{root}/{k}/vocals.pcm") if os.path.exists(p)]
        return (f or v or [""])[0], (v or [""])[0]

    edited = lambda s: is_edit(s["title"], s["artist"])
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
        if not f or (s["key"] in swapped and not any(kept(f"{x}:{s['key']}", list) for x in ("heard", "sung", "apart"))):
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
    with ThreadPoolExecutor(1) as ex, ThreadPoolExecutor(1) as ex2:  # the Mac is shared, and a narrow job gets its turn sooner
        for s in todo:
            (ex if paths(s["key"])[0] else ex2).submit(one, s)
    now = json.load(open(out))
    # two clips of his that were filled with the same file are one mix: what proves the one proves the other
    files = {}
    for k in now:
        card = f"{lib}/src/{k}.json"
        if os.path.exists(card) and (u := json.load(open(card)).get("url")):
            files.setdefault(u, []).append(k)
    for l in files.values():
        for k in l:
            for t in l:
                r, o = now[k], now[t]
                if t != k and not r.get("stand_in") and not o.get("stand_in") and r.get("title") and o.get("title") and core(r["title"]) == core(o["title"]) and same_who(r["artist"], o["artist"]) and (new := [p for p in o.get("proof", []) if p not in r.get("proof", [])]):
                    r["how"] += [f"its twin {songs[t]['title']}, the same file: {h}" for h in o["how"] if any(p in h.split(":")[0] for p in new)]
                    r["proof"] = r.get("proof", []) + new
                    r["ways"], r["sure"] = len(r["proof"]), sure_of(len(r["proof"]), "no catalog" not in " ".join(r["how"]))
    with open(out + ".lock", "w") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        with open(out + ".new", "w") as w:
            json.dump(json.load(open(out)) | {k: now[k] for l in files.values() if len(l) > 1 for k in l}, w, ensure_ascii=False, indent=1)
        os.replace(out + ".new", out)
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
