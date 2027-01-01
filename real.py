# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""real.py [SONG ...]  -> songs/SONG/stems.json for the Stems page: what the song was split from, and the real recordings found for it.
Reads the cards stems.py leaves in songs/_library/orig. Run again after a card changes.
A mix of several songs also has orig/SONG/songs.json, every song heard in it: [{title, artist, at: [[from, to]...] in seconds of the
mix, ways, proof, unit}]. unit is that song's folder under orig/SONG, 0 for orig/SONG itself. Its real stems come from its card,
and what has none comes from orig/SONG/UNIT/split: the layers of its own recording, never of the mix. self: true says that this
file is that song, so the page's own layers are its parts."""

import filecmp, json, os, shutil, subprocess, sys
import numpy as np

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
O = S + "_library/orig/"
KINDS = {
    "voice": "Voice",
    "lead-voice": "Lead voice",
    "instrumental": "Instrumental",
    "instrumental-with-backing-voices": "Instrumental with backing voices",
}
LAYERS = {"voice": "Voice", "music": "Music", "drums": "Drums", "bass": "Bass"}


def read(f, d=None):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return d


def shape(f):
    """its waveform in 600 steps, and its length"""
    r = 8000
    x = subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-map", "0:a:0", "-ar", str(r), "-ac", "1", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.abs(np.frombuffer(x, "<i2").astype("f4"))
    p = np.array([c.max() for c in np.array_split(x, 600)])
    return (p / max(1, p.max()) * 255).astype(int).tolist(), round(len(x) / r, 2)


def row(k, f, to, had, name, voice, real, why):
    """f copied to songs/k/to, and what the page says of it. had: the rows of the last run, whose waveforms still hold"""
    d = f"{S}{k}/{to}"
    os.makedirs(os.path.dirname(d), exist_ok=True)
    if not (to in had and os.path.exists(d) and filecmp.cmp(f, d)):
        subprocess.run(["cp", "-cp", f, d] if sys.platform == "darwin" else ["cp", "-p", f, d], check=True)
        had.pop(to, None)
    p, sec = (had[to]["peaks"], had[to]["sec"]) if to in had else shape(f)
    return dict(file=to, name=name, voice=voice, real=real, why=why, sec=sec, peaks=p)


def found(k, d, to, had):
    """the real recordings on the card of folder d, the voice first"""
    out = []
    for s in (read(d + "/card.json") or {}).get("stems", []):
        f = f"{d}/{s['file']}"
        if not s.get("real") or s["kind"] not in KINDS or not os.path.exists(f):
            continue
        voice = "voice" in s["kind"].split("-")
        why = "The song minus its instrumental" if voice and s["file"] == "voice.flac" else " · ".join(x for x in (s.get("site"), s.get("by")) if x)
        out.append(row(k, f, f"{to}/{s['file']}", had, KINDS[s["kind"]], voice, True, why))
    return sorted(out, key=lambda r: not r["voice"])


def medley(k, had):
    """every song heard in the mix k, each with its own stems; None when k is one song"""
    out = []
    for x in read(f"{O}{k}/songs.json") or []:
        u = x.pop("unit", None)
        x.pop("every", None)  # all its pieces are for words.py
        d = f"{O}{k}/{u}" if u else O + k
        same = (read(d + "/card.json") or {}).get("same")
        d = O + same if isinstance(same, str) else d
        r = found(k, d, f"real/{u}", had) if u is not None else []
        for n, name in LAYERS.items():
            f = f"{d}/split/{n}.flac"
            if u is not None and os.path.exists(f) and not any(q["voice"] if n == "voice" else n == "music" and not q["voice"] for q in r):
                r.append(row(k, f, f"real/{u}/split-{n}.flac", had, name, n == "voice", False, "Split from the original recording"))
        out.append(x | dict(stems=sorted(r, key=lambda q: not q["voice"])))
    return out or None


def song(k, unit=None):
    apart = unit is not None  # SONG=CARD: the card belongs to this song, but its layers were not made from it
    old = read(f"{S}{k}/stems.json", {})
    had = {r["file"]: r for r in old.get("real", []) + [r for x in old.get("songs", []) for r in x["stems"]]}
    songs = medley(k, had) or old.get("songs")
    c = read(f"{O}{unit or k}/card.json")
    if c and isinstance(c.get("same"), str):
        unit = c["same"]
        c = read(f"{O}{unit}/card.json")
    src = read(f"{S}_library/src/{k}.json", {})
    by = f"{c['title']} by {str(c['artist']).split('/')[0]}" if c else ""
    here = bool(c) and (apart or by in (src.get("near") or "")) and not c.get("same_recording")
    out = {"from": None, "real": []}
    if here:
        out["from"] = f"Split from the original recording: {by}."
        out["real"] = [{q: v for q, v in r.items() if q != "real"} for r in found(k, O + (unit or k), "real", had)]
        if apart:
            out["from"] = "Split from the song itself." + (" Its real voice and instrumental are here too." if out["real"] else "")
        elif c.get("voice") == "subtract" and any(r["voice"] for r in out["real"]):
            out["from"] = f"{by}. The voice is the real recording."
    elif any(x["stems"] or x.get("self") for x in songs or []):
        out["from"] = "Split from the DJ mix. The songs in it have their own stems here."
    elif "DJ version" in (src.get("near") or ""):
        out["from"] = "Split from a DJ mix. Its original has not been found yet."
    else:
        out["from"] = "Split from the DJ mix. The songs in it have their own stems here." if songs else "Split from the song itself."
    out["swap"] = os.path.exists(f"{S}{k}/voice/using")  # both voices are here, to change between
    if songs:
        out["songs"] = songs
    json.dump(out, open(f"{S}{k}/stems.json.part", "w"), ensure_ascii=False)
    os.replace(f"{S}{k}/stems.json.part", f"{S}{k}/stems.json")
    keep = {r["file"] for r in out["real"] + [r for x in songs or [] for r in x["stems"]]}
    for d, _, fs in os.walk(f"{S}{k}/real", topdown=False):
        for f in fs:
            if os.path.relpath(f"{d}/{f}", S + k) not in keep:
                os.remove(f"{d}/{f}")
        if not os.listdir(d):
            os.rmdir(d)
    return out


if __name__ == "__main__":
    a = sys.argv[1:] or [k for k in sorted(os.listdir(S)) if k[0] == "s" and os.path.exists(f"{S}{k}/song.json")]
    for q in a:
        k, _, u = q.partition("=")
        o = song(k, u or None)
        print(k, o["from"], [r["name"] for r in o["real"]], *[f"\n    {x['title']} / {x['artist']} {x['at']} {[r['name'] + ('' if r['real'] else ' (split)') for r in x['stems']]}" for x in o.get("songs", [])], flush=True)
