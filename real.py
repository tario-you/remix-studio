# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy"]
# ///
"""real.py [SONG ...]  -> songs/SONG/stems.json for the Stems page: what the song was split from, and the real recordings found for it.
Reads the cards stems.py leaves in songs/_library/orig. Run again after a card changes."""

import json, os, shutil, subprocess, sys
import numpy as np

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
O = S + "_library/orig/"
KINDS = {
    "voice": "Voice",
    "lead-voice": "Lead voice",
    "instrumental": "Instrumental",
    "instrumental-with-backing-voices": "Instrumental with backing voices",
}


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


def song(k, unit=None):
    apart = unit is not None  # SONG=CARD: the card belongs to this song, but its layers were not made from it
    c = read(f"{O}{unit or k}/card.json")
    if c and isinstance(c.get("same"), str):
        unit = c["same"]
        c = read(f"{O}{unit}/card.json")
    src = read(f"{S}_library/src/{k}.json", {})
    by = f"{c['title']} by {str(c['artist']).split('/')[0]}" if c else ""
    here = bool(c) and (apart or by in (src.get("near") or "")) and not c.get("same_recording")
    out = dict(from_=None, real=[])
    if here:
        out["from_"] = f"Split from the original recording: {by}."
        d = f"{S}{k}/real"
        shutil.rmtree(d, ignore_errors=True)
        for s in c.get("stems", []):
            f = f"{O}{unit or k}/{s['file']}"
            if not s.get("real") or s["kind"] not in KINDS or not os.path.exists(f):
                continue
            voice = "voice" in s["kind"].split("-")
            os.makedirs(d, exist_ok=True)
            subprocess.run(["cp", "-c", f, d] if sys.platform == "darwin" else ["cp", f, d], check=True)
            p, sec = shape(f)
            why = "The song minus its instrumental" if voice and s["file"] == "voice.flac" else " · ".join(x for x in (s.get("site"), s.get("by")) if x)
            out["real"].append(dict(file=f"real/{s['file']}", name=KINDS[s["kind"]], voice=voice, why=why, sec=sec, peaks=p))
        out["real"].sort(key=lambda r: not r["voice"])
        if apart:
            out["from_"] = "Split from the song itself." + (" Its real voice and instrumental are here too." if out["real"] else "")
        elif c.get("voice") == "subtract" and any(r["voice"] for r in out["real"]):
            out["from_"] = f"{by}. The voice is the real recording."
    elif "DJ version" in (src.get("near") or ""):
        out["from_"] = "Split from a DJ mix. Its original has not been found yet."
    else:
        out["from_"] = "Split from the song itself."
    out["from"] = out.pop("from_")
    out["swap"] = os.path.exists(f"{S}{k}/voice/using")  # both voices are here, to change between
    json.dump(out, open(f"{S}{k}/stems.json.part", "w"), ensure_ascii=False)
    os.replace(f"{S}{k}/stems.json.part", f"{S}{k}/stems.json")
    return out


if __name__ == "__main__":
    a = sys.argv[1:] or [k for k in sorted(os.listdir(S)) if k[0] == "s" and os.path.exists(f"{S}{k}/song.json")]
    for q in a:
        k, _, u = q.partition("=")
        o = song(k, u or None)
        print(k, o["from"], [r["name"] for r in o["real"]], flush=True)
