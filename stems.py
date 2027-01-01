# /// script
# requires-python = ">=3.12,<3.14"
# dependencies = ["yt-dlp[default]", "numpy", "scipy", "av", "soundfile", "zhconv", "faster-whisper"]
# ///
"""a real song's files -> its cleanest sources: every real stem that exists, and the original recording.
stems.py --judge DIR [DIR...] [--jobs N]  measures what gather.py downloaded into each DIR, on any computer: no network
stems.py --title T --artist A [--sec LENGTH] [--mix OUR_COPY] --out DIR  one song from its name: gather, measure, put in place
Writes card.json, and voice.flac where the original minus its instrumental is a stem, into the folder it measured; gather.py
puts the files that won in place, as orig.*, inst.* and each other real stem under its own name. card.stems lists them;
card.voice is the proven best way to the voice: "acapella", "subtract" (use voice.flac) or "split" (nothing real was found).
card.rough is a voice with too much of the band left in it to be called a stem, -8 to -15 dB.
Nothing is taken at its word: every file is lined up with the original and measured, and the original itself with the label's
own 30-second sample. What a splitter made is named as that and not kept, and so is a shop's sample of an instrumental: a voice in
it says every minute or so that it is for sale, and that voice would end up in the song's."""

import argparse, glob, json, os, re, sys, time
from concurrent.futures import ProcessPoolExecutor

os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("VECLIB_MAXIMUM_THREADS", "1")
import bits
import numpy as np
from scipy import signal
from subtract import SPLIT, band, check, db, line_up, load, phase, stft, tone, voice

Q = 16000  # the rate the checks are made at
LOSSLESS = {"flac", "alac", "wavpack", "ape", "pcm_s16le", "pcm_s24le"}


def hear(e, d):
    """Its sound at the low rate, and the highest pitch really there: a lossless file that stops at 16 kHz was an mp3 once."""
    x = load(f"{d}/{e['file']}", 3 * Q, 1)[:, 0]
    e["low"] = signal.resample_poly(x, 1, 3).astype("f4")[:, None]
    x = x[len(x) // 4 : len(x) // 4 + 3 * Q * 60]
    p = np.abs(np.fft.rfft(x[: len(x) // 4096 * 4096].reshape(-1, 4096) * np.hanning(4096), axis=1)) ** 2
    p = db(np.percentile(p, 95, axis=0))[: 2048 // 8 * 8].reshape(-1, 8).mean(1)
    on = np.where(p > p.max() - 85)[0]
    e["top_hz"] = int(round((on[-1] + 1) * 48000 / 4096 * 8, -2))


FOR_SALE = r"试听|試聽|视听|視聽", r"购买|購買", r"广告|廣告", r"客服", r"免费下载|免費下載|full version|purchase|buy this"
ears = []


def for_sale(e):
    """What a voice in this instrumental says of buying it, or None. Two different words of a shop are needed, since a listener
    makes up a line here and there where nobody speaks."""
    if "said" not in e:
        from faster_whisper import WhisperModel

        ears[:] = ears or [WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=4)]
        e["said"] = " ".join(x.text for x in ears[0].transcribe(e["low"][:, 0], language="zh", beam_size=1, vad_filter=True, condition_on_previous_text=False)[0])
    return e["said"][:160].strip() if sum(bool(re.search(w, e["said"])) for w in FOR_SALE) >= 2 else None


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
    if abs(l[1].get("ppm") or 0) > 20:
        return how | dict(real=False, why="it runs on another clock: played or programmed again, not taken from the recording")
    if ph is None or ph > SPLIT:
        return how | dict(real=False, why="a splitter made it" if ph else "too little of it to tell")
    return how | dict(real=True, why="lines up, and its waves are its own")


def same_as(mix, low):
    """How like our own copy of the mix this original is, 0 to 1, by a minute of its middle. Above 0.95 it is the same recording,
    not a cleaner original."""
    m = load(mix, Q, 1)
    m = m[max(0, len(m) // 2 - 30 * Q) :][: 60 * Q]
    return round(max(0.0, 1 - 10 ** (alike(m, low) / 10)) ** 0.5, 3)


clean = lambda h: h["stem"] and h["left_db"] < -20


FILE = ("url", "title", "by", "site", "codec", "kbps", "top_hz", "official")
NUMBERS = ("left_db", "left_by_hz", "phase", "share", "still_sec", "sung_sec", "offset", "ppm")
row = lambda kind, name, e, **more: dict(file=name + os.path.splitext(e["file"])[1], kind=kind, real=True, came=e["file"], **{k: e[k] for k in FILE}, sec=e["real_sec"], **more)


def judge(d):
    """Measures the folder d that gather.py filled: its card, which is also written there."""
    t0, job = time.time(), json.load(open(f"{d}/job.json"))
    card = {k: job.get(k) for k in ("title", "artist", "sec", "sample")} | dict(voice="split", orig=None, stems=[], seen=[])
    turned = lambda e, **more: card["seen"].append({k: v for k, v in dict(kind=e["kind"], title=e["title"], by=e["by"], url=e["url"], **more).items() if v is not None})
    of_kind = lambda *k: [e for e in job["have"] if e["kind"] in k and "low" in e]
    for i, e in enumerate(job["have"]):
        e["n"] = i
        try:
            hear(e, d)
        except Exception as x:
            turned(e, why=str(x)[:120])
    for e in job["refused"]:
        turned(e, why=e["bad"])

    # the original recording first, since everything else is measured against it
    ref = load(f"{d}/{job['sample']['file']}", Q, 1) if job.get("sample") else None
    have = of_kind("orig")
    for e in have:
        e["match_db"] = alike(ref, e["low"]) if ref is not None else min([alike(x["low"][Q * 20 : Q * 80], e["low"]) for x in have if x is not e and len(x["low"]) > Q * 90] or [0.0])
    good = [e for e in have if e["match_db"] <= -12 or ref is None and e["listed"]]
    proof = f"lines up with {job['sample']['by']}'s own sample of it" if ref is not None else "listed by the shop under the singer's name, as long as it should be" if any(e["listed"] for e in good) else "two or more copies are the same recording"
    proven = bool(good)
    if not good and have and ref is None:
        good, proof = ([e for e in have if e.get("own")] or have)[:1], "by its name and length only"
    elif not good:
        good, proof = [e for e in have if e["listed"] and e["theirs"]][:1], f"under the singer's name in the shop's list and as long, but not the recording in {job['sample']['by']}'s sample" if ref is not None else ""
    # sung again by the same singer, perhaps, with an instrumental of its own; a fan's upload may be a cover sung over the same band,
    # which cancels just as well and gives somebody else's voice
    # and the singer may have another song of the same title
    others = [e for e in have if e not in good and e.get("own") and (not good or bits.same_song(good[0]["low"][:, 0], e["low"][:, 0]))]
    # the cleanest copy: closest to the label's sample, then the one with more in it
    good.sort(key=lambda e: (e["codec"] in LOSSLESS and e["top_hz"] >= 19000, min(-e["match_db"], 24) + min(e["top_hz"], 20000) / 2000 + min(e["kbps"], 320) / 80 + 1.5 * e["official"]), reverse=True)
    if good:
        o, pairs = good[0], []
        for e in of_kind("instrumental", "instrumental-with-backing-voices"):
            if any(clean(h) and i["top_hz"] >= 19000 for _, _, i, _, h in pairs):
                turned(e, why="not measured: a clean one was found already")
                continue
            # each version of the song, the single's, the album's, may be the one it was made with: the pair that cancels best
            tries = []
            for x in [x for x in good if proven or x["listed"] or x.get("own")] + others:
                if any(clean(h) or h["stem"] and x in others for _, h in tries):
                    break
                tries.append((x, check(x["low"], e["low"], Q)))
            if not tries:
                turned(e, why="not measured: nothing proves whose voice is in the copy of the song that there is")
                continue
            x, h = min(tries, key=lambda t: (not t[1]["stem"], t[1].get("left_db", 0), t[0]["n"]))
            if h.get("phase") is not None and h["phase"] <= SPLIT and h.get("sung_sec", 0) > 5 and h["left_db"] < -6:
                if ad := for_sale(e):
                    turned(e, why=f"a shop's sample with a spoken ad: {ad}")
                    continue
                pairs.append((h["left_db"] - min(e["top_hz"], 20000) / 4000 + 20 * (x in others), e["n"], e, x, h))  # 4 kHz more is worth a decibel
            else:
                turned(e, why=h["why"], left_db=h.get("left_db"), phase=h.get("phase"), made="with a splitter" if (h.get("phase") or 0) > SPLIT else None)
        pairs.sort(key=lambda p: p[:2])
        # the voices themselves, at full quality: their own reading decides, so where the best pair falls short the next one is tried
        voices, used, made = [], {}, False
        for kind, name in (("instrumental", "inst"), ("instrumental-with-backing-voices", "inst-with-backing-voices")):
            tries = []
            for _, n, e, x, h in [p for p in pairs if p[2]["kind"] == kind and (p[3] is o or not made)][:3]:
                f = f"try-{n}.flac"
                h = voice(f"{d}/{x['file']}", f"{d}/{e['file']}", f"{d}/{f}") if x in good or h["stem"] else h
                tries.append((not h["stem"], h.get("left_db", 0), n, e, x, h, f))
                if h["stem"]:
                    break
            tries = [t for t in tries if (t[5].get("phase") or 0) <= SPLIT]
            if tries:
                *_, e, x, h, f = min(tries, key=lambda t: t[:3])
                if x in good and not made or h["stem"]:
                    o = x
                used[kind] = row(kind, name, e, why=h["why"], cancels=h["stem"], against=x["url"], **{k: h[k] for k in NUMBERS if k in h})
                card["stems"].append(used[kind])
                voices.append((kind, x, h, f))
                made = made or h["stem"]
        for *_, e, x, h in pairs:
            if not any(t["url"] == e["url"] for t in card["stems"]):
                turned(e, why="real, and a cleaner one is kept", left_db=h["left_db"], phase=h["phase"])
        # its other parts: voices, drums, bass
        for e in job["have"]:
            if "low" in e and e["kind"] != "orig" and not e["kind"].startswith("instrumental"):
                h = piece(o["low"], e["low"])
                if h["real"] and not any(t["kind"] == e["kind"] for t in card["stems"]):
                    card["stems"].append(row(e["kind"], e["kind"], e, why=h["why"], **{k: h[k] for k in NUMBERS if k in h}))
                else:
                    turned(e, why=h["why"], phase=h.get("phase"), made="with a splitter" if (h.get("phase") or 0) > SPLIT else None)
        card["orig"] = row("orig", "orig", o, proof="another recording by the same singer, proven by its own instrumental" if o in others else proof, proven=proven or o in others, match_db=o["match_db"], listed=o["listed"])
        if o in others:
            card["stems"].append(row("orig-as-first-listed", "orig-as-first-listed", good[0], proof=proof, match_db=good[0]["match_db"], listed=good[0]["listed"]))
        # our own copy of the mix, and of the other mixes that have this song in them
        for f in sorted(glob.glob(f"{d}/mix*")):
            key = os.path.basename(f).split(".")[0][4:]
            m = same_as(f, o["low"])
            if key:
                card.setdefault("mixes", {})[key] = m
            else:
                card |= dict(mix_match=m, same_recording=m > 0.95)
    for e in have:
        if e not in good and (not good or e is not o):
            turned(e, why=f"not the recording: {e['match_db']} dB")
    if good:
        plain, both = (used.get(k, {}) for k in ("instrumental", "instrumental-with-backing-voices"))
        sung = lambda f, name, kind, a, b, h: card["stems"].append(dict(file=name, kind=kind, made=f"{a['file']} minus {b['file']}", came=f, **{k: a[k] for k in ("url", "title", "by", "sec")}, top_hz=h["reach_hz"], real=True, middle_only=h.get("middle_only", False), left_db=h["left_db"], after_db=h["after_db"]))
        for kind, x, h, f in voices:
            if h["stem"]:
                what = "lead-voice" if kind != "instrumental" else "lead-and-backing-voices" if both.get("cancels") else "voice"
                sung(f, "voice.flac" if not any(t["file"] == "voice.flac" for t in card["stems"]) else f"{what}.flac", what, card["orig"], used[kind], h)
            elif not made and "rough" not in card and x is o and h.get("left_db", 0) < -8 and (h.get("phase") or 1) <= SPLIT:
                # real, but with some of the band still in it: not a stem, and said to be so, yet the singer's own voice
                card["rough"] = dict(file="voice-rough.flac", came=f, made=f"{card['orig']['file']} minus {used[kind]['file']}", **{k: h[k] for k in ("left_db", "left_by_hz", "after_db", "phase")})
        if plain.get("cancels") and both.get("cancels") and not any(t["kind"] == "backing-voices" for t in card["stems"]):
            h = voice(f"{d}/{both['came']}", f"{d}/{plain['came']}", f"{d}/backing.flac")
            if h["stem"]:
                sung("backing.flac", "backing-voices.flac", "backing-voices", both, plain, h)
    for f in glob.glob(f"{d}/*.flac"):  # the tries that did not win
        if os.path.basename(f) not in [t["came"] for t in card["stems"] + [card["orig"] or {}, card.get("rough", {})] if "came" in t]:
            os.remove(f)
    card["voice"] = "subtract" if any(t["file"] == "voice.flac" for t in card["stems"]) else "acapella" if any(t["kind"] == "lead-voice" and "made" not in t for t in card["stems"]) else "split"
    if job["missed"]:
        card["missed"] = job["missed"]  # sites that did not answer: worth asking again
    card["took"] = round(time.time() - t0)
    with open(f"{d}/card.new", "w") as f:
        json.dump(card, f, ensure_ascii=False, indent=1)
    os.replace(f"{d}/card.new", f"{d}/card.json")
    print(os.path.basename(os.path.abspath(d)), card["title"], "/", card["artist"][:20], "->", card["voice"], "|", ", ".join(f"{t['kind']} {t.get('left_db', '')}" for t in card["stems"]) or ("orig" if card["orig"] else "nothing"), "|", "same recording" if card.get("same_recording") else "", card["took"], "s", flush=True)
    return card


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    for k in ("title", "artist", "out", "mix"):
        ap.add_argument(f"--{k}", default="")
    ap.add_argument("--judge", nargs="+")
    ap.add_argument("--sec", type=float, default=0)
    ap.add_argument("--jobs", type=int, default=1)
    p = ap.parse_args()
    if p.judge:
        with ProcessPoolExecutor(p.jobs) as pool:
            list(pool.map(judge, p.judge))
    elif p.title and p.out:
        from gather import gather, place

        out = os.path.abspath(p.out)
        src = os.path.join(os.path.dirname(os.path.dirname(out)), "src")  # Bilibili's shared pace is kept there
        gather(p.title, p.artist, p.sec, out + ".in", src if os.path.isdir(src) else os.path.dirname(out), p.mix)
        judge(out + ".in")
        c = place(out + ".in", out)
        print(json.dumps(c, ensure_ascii=False))
        sys.exit(0 if c["orig"] else 1)
    else:
        ap.error("--judge, or --title and --out")
