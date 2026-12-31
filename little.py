# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "soundfile"]
# ///
"""little.py KEY SPEC.json SOUND.flac [voices|sounds]  -> the little bits a DJ laid over the songs of a mix, each cut out on its own

SPEC.json: [{"id": "v1", "t": "what it says or is", "at": [[from, to]...] in seconds of the mix, "from": {"title", "artist"} if proven,
"sure": 0 to 1, "best": which of "at" to cut, else the loudest, "layer": the file to cut from, else SOUND}]. SOUND.flac is a layer of the mix.
Writes songs/KEY/little/ID.flac and songs/_library/orig/KEY/little-voices.json (or little-sounds.json), which the page reads."""

import json, os, sys
import numpy as np, soundfile as sf

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
LOUD, PEAK = 0.12, 0.9  # every clip about as loud as the others, and never clipping


def cut(x, r, a, b, before=0.03, after=0.06):
    """a to b, its ends moved to the quietest spot near by, so no word is clipped and no click is heard"""
    h = max(1, int(r * 0.005))
    e = np.sqrt((x[: len(x) // h * h].reshape(-1, h, x.shape[1]) ** 2).mean((1, 2)))
    near = lambda t, p, q: (lambda i: i + int(np.argmin(e[i : max(i + 1, min(len(e), int((t + q) * r / h)))])))(max(0, min(len(e) - 1, int((t - p) * r / h))))
    i, j = near(a, before, 0.01) * h, near(b, 0.01, after) * h
    y = x[i : max(j, i + h)].copy()
    n = min(len(y) // 4, int(r * 0.008))
    f = np.linspace(0, 1, n)[:, None] if n else 0
    if n:
        y[:n] *= f
        y[-n:] *= f[::-1]
    on = np.abs(y).max(1) > np.abs(y).max() * 0.1
    g = LOUD / (np.sqrt((y[on] ** 2).mean()) + 1e-9) if on.any() else 1
    return y * min(g, PEAK / (np.abs(y).max() + 1e-9))


def main(k, spec, sound, kind="voices"):
    had = {}
    to = f"{S}{k}/little"
    os.makedirs(to, exist_ok=True)
    out = []
    for s in json.load(open(spec)):
        at = [[round(a, 2), round(b, 2)] for a, b in s["at"]]
        f = s.get("layer", sound)
        x, r = had[f] = had.get(f) or sf.read(f, dtype="float32", always_2d=True)
        loud = lambda i: float((x[int(at[i][0] * r) : int(at[i][1] * r)] ** 2).mean())
        i = s.get("best", max(range(len(at)), key=loud))
        f = f"little/{s['id']}.flac"
        sf.write(f"{S}{k}/{f}", cut(x, r, *at[i]), r, subtype="PCM_16")
        out.append({"id": s["id"], "t": s["t"], "at": at, "file": f, "sure": s.get("sure", 1)} | ({"from": s["from"]} if s.get("from") else {}))
    out.sort(key=lambda s: s["at"][0][0])
    for f in os.listdir(to):  # those of the last run that are no longer there
        if f[0] == {"voices": "v", "sounds": "s"}[kind] and f"little/{f}" not in {s["file"] for s in out}:
            os.remove(f"{to}/{f}")
    p = f"{S}_library/orig/{k}/little-{kind}.json"
    json.dump(out, open(p + ".part", "w"), ensure_ascii=False)
    os.rename(p + ".part", p)
    print(k, len(out), kind, "at", sum(len(s["at"]) for s in out), "places")


if __name__ == "__main__":
    main(*sys.argv[1:5])
