# /// script
# requires-python = ">=3.10"
# dependencies = ["numpy", "scipy", "soundfile", "pypinyin", "zhconv"]
# ///
"""tracks.py STEP DIR [KEY ...]  -> one audio file for every track of a mix: each shout, effect, drum part, bass and tune of little-voices.json and
little-sounds.json, the singing, and the rest. All tracks of a mix add up to the DJ's file, sample for sample, so muting one takes exactly that away.
pack DIR   the DJ files that play (the one songs/_library/src/KEY.json names) and the lists of their sounds, gathered in DIR, to take to a big computer
split DIR  every mix into voice, drums, bass and other (DIR/parts), which add up to it. Needs an NVIDIA card, Music-Source-Separation-Training in
           DIR/msst, and in DIR/ck the weights of the voice model (voice.*) and of the 6-part model BS-Roformer-SW (sw.*); demucs for a mix
           whose bass that one takes for the tail of the kick. 0.15 s for each second of a mix. DIR/vl/KEY-voice.flac and KEY-lead.flac, if
           they are there, are used as the voice and as the voice in front
fine DIR   the music of every mix in up to 53 instruments (DIR/fine), for the songs whose own band plays on under the DJ; weights mega.*
whose DIR  which proven songs play their own drums under the DJ, against the drums of the original (DIR/orig-drums/KEY-I.flac)
rows DIR   a row in DIR/lists/KEY/little-sounds.json for all bass and music that none covers, and for a song's own drums: under a song that DIR/under.json (the band.json of
           sounds.py band) proves, one for its bass and for each of its instruments; else it goes with the row it sounds like, bar by bar
make DIR   the tracks (DIR/out/KEY). A track takes its layer in its places. Where two share a layer: hiss goes to risers and crashes, what does
           not come back in the bars around to fills and stabs, and between two tunes the overtones of their notes decide, if
           track-notes.json has them. A row can say itself how it is taken (see `what`). DIR/voices.json {KEY: {id: "lead" | "other"}} tells which little
           voices are the voice in front, or behind
check DIR  adds the tracks up against the DJ's file, and measures each track's places before and after it is muted (DIR/out/KEY/check.json)
put DIR    the new rows into songs/_library/orig/KEY/little-sounds.json, the tracks into songs/KEY/tracks/, then
           songs/_library/orig/KEY/tracks.json: {file, dur, tracks: [{id, t, kind, file, at}]}"""

import collections, json, os, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor

import numpy as np, soundfile as sf
from scipy import ndimage, signal
import little, sounds as L

SR, HOP, N, F, S, O = L.SR, L.HOP, L.N, L.F, L.S, L.O
LAYERS = ("drums", "bass", "other", "voice")
# what a row of little-sounds.json is, by its name: its kind on the page, and how it is taken. A name that is not here was placed by hand
BY = dict.fromkeys(("Beat", "Kick only", "Half-time beat", "Hats only", "Claps only", "Claps and hats", "Kick and claps"), ("drums", "drums")) | {"Bass line": ("bass", "bass"), "Bouncing bass": ("bass", "bass")}
BY |= dict.fromkeys(("Lead melody", "Synth chords", "Music loop", "Plucked melody", "Piano", "Guitar", "Brass", "Flute", "Bells", "Melody"), ("tune", "other"))
BY |= dict.fromkeys(("Riser", "Quick riser", "Crash", "Whoosh", "Sweep", "Falling whoosh", "Rising whoosh", "Noise hit", "Reverse cymbal", "Rising sweep", "Falling sweep"), ("effect", "hiss"))
BY |= dict.fromkeys(("Drum fill", "Drum roll", "Hit", "Low hit", "Boom", "Big boom", "Snare roll", "Kick roll", "Clap roll"), ("drums", "hits"))
BY |= dict.fromkeys(("Bright stab", "Synth stab", "Off-beat stab", "Short hit", "Fast plucks", "Stutter"), ("effect", "stab"))
BY |= dict.fromkeys(("Synth chord", "Synth swell"), ("tune", "stab")) | {"Bright synth riff": ("tune", "riff")}
ORDER = {"hiss": 0, "heard": 1, "hits": 1, "stab": 1, "riff": 2}  # who takes first; of the same, the shorter
name = lambda t: t.rstrip("0123456789").strip()
db = lambda p: float(10 * np.log10(p + 1e-12))
power = lambda y: float((y.astype("f8") ** 2).mean())
secs = lambda x: sum(b - a for a, b in x["at"])
sound = lambda f, **a: sf.read(f, dtype="f4", always_2d=True, **a)[0]
whole = lambda f: sf.read(f, dtype="i2", always_2d=True)[0].astype("i4")


# ---- pack, split: getting the layers


def pack(W, keys):
    os.makedirs(W + "/mixes", exist_ok=True)
    files = {}
    for k in keys or sorted(k for k in os.listdir(O) if os.path.exists(f"{O}{k}/little-sounds.json")):
        files[k] = L.read(f"{S}_library/src/{k}.json")["file"]
        subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-y", "-i", f"{S}_library/src/{files[k]}", "-map", "0:a:0", "-ar", "44100", "-ac", "2", "-sample_fmt", "s16", f"{W}/mixes/{k}.flac"], check=True)
        os.makedirs(f"{W}/lists/{k}", exist_ok=True)
        for n in ("little-sounds", "little-voices", "track-notes"):
            if os.path.exists(f"{O}{k}/{n}.json"):
                L.write(f"{W}/lists/{k}/{n}.json", L.read(f"{O}{k}/{n}.json"))
    L.write(W + "/files.json", L.read(W + "/files.json", {}) | files)


def split(W, keys):
    demix, net = L.nets(W)
    import torch

    (V, Vc), D = net("voice", "mel_band_roformer", 2), None
    sw = os.path.exists(W + "/ck/sw.ckpt") and os.path.getsize(W + "/ck/sw.ckpt") > 1e6  # its page can be closed; demucs then does its part
    if sw:
        G, Gc = net("sw", "bs_roformer", 2)
    n, h, win = 4096, 1024, torch.hann_window(4096).cuda()
    st = lambda x: torch.stft(torch.as_tensor(x, dtype=torch.float32).cuda(), n, h, window=win, return_complex=True)
    back = lambda Z, x: torch.istft(Z, n, h, window=win, length=x.shape[1]).cpu().numpy()
    loud = lambda y: torch.nn.functional.avg_pool2d((abs(st(y)) ** 2).sum(0)[None, None], (3, 5), 1, (1, 2))[0, 0]
    for k in keys or sorted(f[:-5] for f in os.listdir(W + "/mixes")):
        o, had = f"{W}/parts/{k}/", lambda n: f"{W}/vl/{k}-{n}.flac"
        if os.path.exists(o + "done"):
            continue
        os.makedirs(o, exist_ok=True)
        x = sound(f"{W}/mixes/{k}.flac").T
        like = lambda y: np.pad(y[:, : x.shape[1]], ((0, 0), (0, max(0, x.shape[1] - y.shape[1]))))
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
            v = like(sound(had("voice")).T) if os.path.exists(had("voice")) else demix(Vc, V, x, "cuda", "mel_band_roformer")["vocals"]
            m = x - v
            g = {q: np.nan_to_num(y) for q, y in demix(Gc, G, m, "cuda", "bs_roformer").items()} if sw else None
        if not sw:
            from demucs.apply import apply_model
            from demucs.pretrained import get_model

            D = D or get_model("htdemucs_ft").cuda().eval()
            with torch.inference_mode():
                r = torch.tensor(m).cuda()
                e = r.std() + 1e-8
                g = {q: z.cpu().numpy() for q, z in zip(D.sources, apply_model(D, (r / e)[None], device="cuda", shifts=0, overlap=0.25)[0] * e)}
            g |= {"guitar": g.pop("vocals"), "piano": 0}  # what it takes for a voice in music that has none is a tune
        y = {"drums": g["drums"], "bass": g["bass"], "other": g["other"] + g["guitar"] + g["piano"], "voice": v}
        with torch.inference_mode():
            lost = st(m - y["drums"] - y["bass"] - y["other"])  # what was dropped goes to each layer by how loud it is at that pitch and moment
            P = {q: loud(z) for q, z in y.items()}
            y = {q: z + back(lost * (P[q] / (sum(P.values()) + 1e-9)), x) for q, z in y.items()}
            if power(y["bass"]) < 1e-4 * power(x) and any(name(r["t"]) == "Bass line" for r in L.read(f"{W}/lists/{k}/little-sounds.json", [])):
                from demucs.apply import apply_model
                from demucs.pretrained import get_model

                D = D or get_model("htdemucs_ft").cuda().eval()
                r = torch.tensor(m).cuda()
                s = r.std() + 1e-8
                P = {q: loud(z) for q, z in zip(D.sources, apply_model(D, (r / s)[None], device="cuda", shifts=0, overlap=0.15)[0] * s)}
                R = P["bass"] / (sum(P.values()) + 1e-9) * (torch.linspace(0, SR / 2, n // 2 + 1).cuda()[:, None] < 1500)
                for q in ("drums", "other"):
                    b = back(st(y[q]) * R, x)
                    y[q], y["bass"] = y[q] - b, y["bass"] + b
        torch.cuda.empty_cache()
        y |= {"music": x - y["voice"], "lead": like(sound(had("lead")).T) if os.path.exists(had("lead")) else y["voice"]}
        for q, z in y.items():
            sf.write(f"{o}{q}.flac", np.clip(z.T, -1, 0.99997), SR, subtype="PCM_24")
        open(o + "done", "w").close()
        print("split", k, {q: round(db(power(z) / power(x)), 1) for q, z in y.items()}, flush=True)


def fine(W, keys):
    demix, net = L.nets(W)
    import torch

    G, Gc = net("mega", "bs_roformer", 1.25)
    for k in keys or sorted(f[:-5] for f in os.listdir(W + "/mixes")):
        o = f"{W}/fine/{k}/"
        if os.path.exists(o + "done"):
            continue
        os.makedirs(o, exist_ok=True)
        least = power(sound(f"{W}/mixes/{k}.flac")) * 10**-4.5
        with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
            got = demix(Gc, G, sound(f"{W}/parts/{k}/music.flac").T, "cuda", "bs_roformer")
        for n, y in got.items():
            y = np.nan_to_num(y)
            if power(y) > least:
                sf.write(f"{o}{n}.flac", np.clip(y.T, -1, 0.99997), SR, subtype="PCM_16")
        open(o + "done", "w").close()
        torch.cuda.empty_cache()
        print("fine", k, flush=True)


# ---- rows: what no row covers gets one

HEARD = {"synth": ["synth"], "piano": ["piano"], "keys": ["keys"], "guitar": ["guitar"], "strings": ["strings"], "flute": ["wind"], "brass": ["brass"], "plucks": ["harp", "banjo", "mandolin", "dobro", "sitar", "harpsichord"], "bells": ["bells", "glockenspiel", "marimba"]}


def under(W, k, T):
    """for every hundredth of a second the song whose own band plays under the DJ, as sounds.py band found it (its band.json, here under.json)"""
    at = np.full(T, "", object)
    for x in sorted((x for x in L.read(W + "/under.json", []) if x["k"] == k), key=lambda x: sum((b - a) * f for a, b, _, f in x["runs"] if f >= 0.5)):
        for a, b, _, fit in x["runs"]:
            if fit >= 0.5:
                at[int(a * 100) : int(b * 100)] = x["t"]
    for a, b in L.spans(at == "", 0, 1):  # a short gap between two places of one song is that song too
        if b - a < 800 and b - a < T and (not a or b == T or at[a - 1] == at[b]):
            at[a:b] = at[b] if b < T else at[a - 1]
    return at


def whose(W, k):
    """are the drums under a proven song its own? They are laid over the drums of the original (DIR/orig-drums/KEY-I.flac), two seconds at a time: the
    jumps in four bands, and as a measure of chance the same with the original moved 3.8 s. What is proven gets "drums" in DIR/under.json"""
    edge = [(40, 150), (150, 800), (800, 3500), (3500, 12000)]

    def jumps(f):
        Z = abs(signal.stft(sound(f).mean(1), SR, "hann", 1024, 1024 - HOP)[2]) ** 2
        e = np.sqrt(np.array([Z[int(a * 1024 / SR) : int(b * 1024 / SR) + 1].sum(0) for a, b in edge]).T)
        return np.maximum(e - ndimage.uniform_filter1d(e, 15, axis=0), 0)

    M, out = None, []
    near = lambda x, y: float((x * y).sum() / np.sqrt((x**2).sum() * (y**2).sum() + 1e-12))
    for u in (u for u in L.read(W + "/under.json", []) if u["k"] == k and os.path.exists(f"{W}/orig-drums/{k}-{u['i']}.flac")):
        M, D, got = jumps(f"{W}/parts/{k}/drums.flac") if M is None else M, jumps(f"{W}/orig-drums/{k}-{u['i']}.flac"), []
        for a, b, o, fit in u["runs"]:
            x, t = M[int(a * 100) : int(b * 100)], o * 100 + np.arange(-30, (b - a) * 100 + 30) * u["speed"]
            at = lambda by: np.array([np.interp(t + by, np.arange(len(D)), D[:, q], 0, 0) for q in range(4)]).T
            y, z = at(0), at(377)
            mid = max(range(60), key=lambda l: near(x[: len(y) - 60], y[l : l + len(x[: len(y) - 60])]))  # the run as a whole; each piece within 0.12 s of it
            for i in range(0, len(x) - 50, 200) if fit >= 0.5 else ():
                p = x[i : i + 200]
                if p.sum() > 0.1 * 200 * M.sum() / len(M):
                    got.append([max(near(p, w[i + l : i + l + len(p)]) for l in range(max(0, mid - 12), min(60, mid + 13)) if len(w) >= i + l + len(p)) for w in (y, z)])
        if got:
            m, by = np.median(got, 0)
            out.append(f"{u['t']} {m:.2f}, by chance {by:.2f}" + (", its own" if m > 0.5 and m > by + 0.25 else ""))
            J = L.read(W + "/under.json")
            next(x for x in J if (x["k"], x["i"]) == (k, u["i"]))["drums"] = bool(m > 0.5 and m > by + 0.25)
            L.write(W + "/under.json", J)
    return f"{k} " + "; ".join(out)


def rowsof(W, k):
    """the list of the mix k with a row for all bass and music that had none. What sounds like a row that is there goes with it"""
    m, J = L.Mix(W, k), L.read(f"{W}/lists/{k}/little-sounds.json", [])
    last, song = max([int(x["id"][1:]) for x in J] + [0]), under(W, k, m.T)
    P = {q: m.part(q) for q in LAYERS[:3]}
    tot = L.db(ndimage.uniform_filter1d(sum(Q.sum(1) for Q in P.values()), 25))
    least = np.percentile(tot, 90) - 40
    secs_ = lambda sp: [[round(a / 100, 2), round(min(b / 100, m.T / 100), 2)] for a, b in sp]

    def join(at):
        out = []
        for a, b in sorted(at):
            if out and a <= out[-1][1] + 0.02:
                out[-1][1] = max(out[-1][1], b)
            else:
                out.append([a, b])
        return out

    def add(t, at, **more):
        nonlocal last
        last += 1
        n = sum(name(x["t"]) == t for x in J)
        J.append(dict(id=f"s{last}", t=t if not n else f"{t} {n + 1}", at=join(at), file=f"little/s{last}.flac", sure=0.6, new=True, **more))
        return J[-1]

    drums = {x["t"] for x in L.read(W + "/under.json", []) if x["k"] == k and x.get("drums")}
    for q in ("drums", "bass", "other"):
        have = [x for x in J if what(x)[1] == q and not x.get("part")]
        on = np.zeros(m.T, bool)
        for x in have:
            for a, b in x["at"]:
                on[int(a * 100) : int(b * 100) + 1] = True
        y = L.db(ndimage.uniform_filter1d(P[q][:, F > 30].sum(1), 15))
        act = (y > tot - 27) & (y > least) & ~on
        act = ndimage.binary_closing(np.pad(act, 80), np.ones(80))[80:-80] & ~on
        act = ndimage.binary_dilation(act, np.ones(9)) & ~on
        for t in sorted({t for t in song if t and (q != "drums" or t in drums)}):
            sp = [(a, b) for a, b in L.spans(act & (song == t)) if b - a >= 12]
            if sum(b - a for a, b in sp) < 300:
                continue
            for a, b in sp:
                act[a:b] = False
            if q != "other":
                add(f"{t}: {q}", secs_(sp), layer=q)
                continue
            # its instruments, each where it is heard; the loudest has what is left
            free = np.zeros(m.T, bool)
            for a, b in sp:
                free[a:b] = True
            lev = {}
            for n, parts in HEARD.items():
                f = [p for p in parts if os.path.exists(f"{W}/fine/{k}/{p}.flac")]
                if f:
                    x = sum(sound(f"{W}/fine/{k}/{p}.flac") for p in f)
                    e = np.pad((x**2).mean(1)[: len(x) // HOP * HOP].reshape(-1, HOP).mean(1), (0, m.T))[: m.T]
                    lev[n] = (f, ndimage.uniform_filter1d(e, 60))
            if "keys" in lev and "piano" in lev:  # the piano is one of the keys
                one = lev["piano"][1][free].sum() > 0.4 * lev["keys"][1][free].sum()
                lev.pop("keys" if one else "piano")
            loud = sorted(lev, key=lambda n: -lev[n][1][free].sum())
            loud = [n for n in loud if lev[n][1][free].sum() > 0.02 * sum(lev[n][1][free].sum() for n in loud)][:6]
            all_ = sum(lev[n][1] for n in loud) + 1e-12 if loud else 1
            for n in loud[1:]:
                here = [(a, b) for a, b in L.spans((lev[n][1] > 0.02 * all_) & free, 100, 60) ]
                here = [(x[0], x[1]) for a, b in here for x in [(a + i, a + j) for i, j in L.spans(free[a:b])] if x[1] - x[0] >= 30]
                if sum(b - a for a, b in here) > 200:
                    add(f"{t}: {n}", secs_(here), layer="other", part=lev[n][0])
            add(f"{t}: {loud[0] if loud else 'music'}", secs_(sp), layer="other")
        sp = [(a, b) for a, b in L.spans(act) if b - a >= 12]
        if not sp or q == "drums":  # the DJ's drums are found and named by sounds.py
            continue
        if q == "bass":  # one bass line plays on through a mix
            own = next((x for x in have if name(x["t"]) == "Bass line"), None)
            if own:
                own["at"], own["new"] = join(own["at"] + secs_(sp)), True
            else:
                add("Bass line", secs_(sp))
            continue
        bits = []  # bar by bar: a run can hold more than one tune
        for a, b in sp:
            cuts = [a] + [int(i * m.bar) for i in range(int(m.T / m.bar) + 2) if a + 40 < i * m.bar < b - 40] + [b]
            bits += list(zip(cuts, cuts[1:]))
        col = lambda at: np.mean([np.maximum(L.db((P[q][a:b] @ L.MEL**2).mean(0))[6:] - m.ref[a:b].mean(), -45) for a, b in at], 0)
        rows_ = [(x, col([(int(a * 100), max(int(a * 100) + 2, int(b * 100))) for a, b in x["at"]])) for x in have if secs(x) > 1]
        far, alone = lambda c, d: float(np.sqrt(((c - d) ** 2).mean())), []
        for z in bits:
            c = col([z])
            d = min(((far(c, e), i) for i, (_, e) in enumerate(rows_)), default=(99, 0))
            if d[0] < 7.5 or (rows_ and z[1] - z[0] < 100):  # as alike as two bars of one tune, or too short to tell
                rows_[d[1]][0]["at"], rows_[d[1]][0]["new"] = join(rows_[d[1]][0]["at"] + secs_([z])), True
            else:
                alone.append((z, c))
        if alone:
            lab = L.groups(np.array([[far(c, d) for _, d in alone] for _, c in alone]), 7.5)
            loud = L.db(P[q][:, F > 150].sum(1)) - m.ref
            for g in sorted(set(lab)):
                z = [x for (x, _), l in zip(alone, lab) if l == g]
                if sum(b - a for a, b in z) < 60:
                    continue  # a crumb
                add("Lead melody" if np.mean([loud[a:b].mean() for a, b in z]) > -9 else "Synth chords", secs_(z))
    L.write(f"{W}/lists/{k}/little-sounds.json", J)
    return f"{k} " + "; ".join(f"{x['id']} {x['t']} {secs(x):.0f} s in {len(x['at'])}" for x in J if x.get("new"))


# ---- make: each layer shared out


def gate(at, n, before, after):
    """1 in the places, with short slopes outside them"""
    g = np.zeros(n, "f4")
    for a, b in at:
        i, j = max(0, int(a * SR)), min(n, int(b * SR))
        p, q = min(i, int(before * SR)), max(0, min(n - j, int(after * SR)))
        g[i:j] = 1
        g[i - p : i] = np.maximum(g[i - p : i], 0.5 - 0.5 * np.cos(np.pi * np.arange(p) / max(p, 1)))
        g[j : j + q] = np.maximum(g[j : j + q], 0.5 + 0.5 * np.cos(np.pi * np.arange(q) / max(q, 1)))
    return g


def masked(x, g, n, hop):
    """x with each pitch and moment turned down to its share; g has a row for each moment"""
    y = np.zeros_like(x)
    for c in range(x.shape[1]):
        Z = signal.stft(x[:, c], SR, "hann", n, n - hop)[2]
        g2 = np.pad(g.T, ((0, 0), (0, max(0, Z.shape[1] - len(g)))))[:, : Z.shape[1]]
        r = signal.istft(Z * g2, SR, "hann", n, n - hop)[1][: len(x)]
        y[: len(r), c] = r
    return y


def hiss(P, w, sure=3.5):
    """how much of each pitch and moment is rushing air: what the pitches around hold all the time, not a note and not a hit"""
    Q = ndimage.median_filter(P, (1, 61)) / 0.69
    Q = ndimage.percentile_filter(ndimage.uniform_filter1d(Q, 3, axis=0), 40, (w, 1))
    return np.minimum(1, sure * Q / (P + 1e-12))


def comb(notes, a, n, hop, T):
    """where the overtones of these notes lie, 1 on them and 0 a quarter tone off, from the second a on"""
    f, C = np.fft.rfftfreq(n, 1 / SR), np.zeros((T, n // 2 + 1), "f4")
    for t0, t1, p in notes:
        i, j = max(0, int((t0 - a) * SR / hop)), min(T, int((t1 - a + 0.15) * SR / hop) + 1)  # a note rings on a little
        if j <= i:
            continue
        h = 440 * 2 ** ((p - 69) / 12) * np.arange(1, 41)
        h = h[h < 12000]
        at = np.maximum(h * 0.0146, 1.6 * SR / n)  # a quarter tone, or as fine as the window hears
        row = np.zeros(len(f), "f4")
        for c, w in zip(h, at):
            k = slice(max(0, int((c - w) * n / SR)), int((c + w) * n / SR) + 2)
            row[k] = np.maximum(row[k], np.clip(1.5 - 1.5 * abs(f[k] - c) / w, 0, 1))
        C[i:j] = np.maximum(C[i:j], row)
    return C


def by_notes(x, a, notes):
    """two or more tunes that sound at once, told apart by their notes: a pitch only one of them plays is its own, one they share or nobody plays
    goes to each by how loud its own pitches near it are"""
    n, hop = 4096, 1024
    P = sum(abs(signal.stft(x[:, c], SR, "hann", n, n - hop)[2].T) ** 2 for c in range(2))
    C = [comb(z, a, n, hop, len(P)) for z in notes]
    tot, size = sum(C), (5, 61)
    own = [ndimage.uniform_filter(P * c * np.clip(1 - (tot - c), 0, 1), size) / (ndimage.uniform_filter(c * np.clip(1 - (tot - c), 0, 1), size) + 1e-3) for c in C]
    all_ = sum(own) + 1e-12
    G = [(c + 0.02) * (o + 1e-3 * all_) for c, o in zip(C, own)]
    tot = sum(G)
    return [masked(x, g / tot, n, hop) for g in G]


class Shares:
    """the layers of a mix, from which each track takes its share; what is taken is gone from there, so nothing is heard twice"""

    def __init__(s, W, k):
        s.m, s.T = L.Mix(W, k), 0
        s.all = {q: s.m.sound(q) for q in LAYERS}
        s.left = {q: y.copy() for q, y in s.all.items()}
        s.n, s.T = len(s.all["voice"]), s.m.T
        s.P = {q: s.m.part(q) for q in LAYERS[:3]}
        s.on = {q: np.zeros(s.T, bool) for q in LAYERS}  # where a part that plays on has the layer
        s.free = {q: np.ones((s.T, len(F)), "f4") for q in LAYERS[:3]}  # how much of each pitch and moment is not taken yet

    def take(s, q, G, at, before=0.012, after=0.05):
        """of the layer q in its places the share G(i, j) of the frames i to j, 0 to 1"""
        out = np.zeros((s.n, 2), "f4")
        for a, b in at:
            i, j = max(0, int(a * 100) - 6), min(s.T, int(b * 100) + 10)
            if j - i < 4:
                continue
            g, i0, w = np.clip(G(i, j), 0, 1).astype("f4") * s.free[q][i:j], i * HOP, gate([[a, b]], s.n, before, after)
            s.free[q][i:j] -= g * w[np.minimum(np.arange(i, j) * HOP, s.n - 1)][:, None]
            x = s.all[q][i0 : min(s.n, (j - 1) * HOP + N)]
            out[i0 : i0 + len(x)] += masked(x, g, N, HOP) * w[i0 : i0 + len(x), None]
        s.left[q] -= out
        return out

    def new(s, q, i, j):
        """what does not come back in the bars around; all of it where no part plays on"""
        return np.where(s.on[q][i:j, None], s.m.part(q, 1.6)[i:j] / (s.P[q][i:j] + 1e-12), 1)

    def air(s, q, w, glides=False):
        def G(i, j):
            a, b = max(0, i - 60), min(s.T, j + 60)
            g = hiss(s.P[q][a:b], w)
            if glides:  # a band of it that moves, or faint: whatever is new over several pitches at once, and stays for a moment
                E = ndimage.median_filter(s.m.part(q, 1.6)[a:b] / (s.P[q][a:b] + 1e-12), (1, 9))
                g = np.maximum(g, 1.2 * ndimage.percentile_filter(E, 40, (11, 1)))
            return g[i - a : j - a] * (F >= (150 if q == "other" else 300))

        return G

    def faint(s, y, at):
        """is what was taken next to nothing of what is new and bright in these places?"""
        new = took = 1e-12
        for a, b in at:
            i, j = int(a * 100), int(b * 100)
            new += sum(s.m.part(q, 1.6)[i:j, F > 1000].sum() for q in LAYERS[:3])
            took += L.spec(y[i * HOP : j * HOP].mean(1))[:, F > 1000].sum() if j - i > 4 else 0
        return took < 0.2 * new

    def jumps(s):
        """bright chords over a tune: what jumps up while they sound"""
        R = np.sqrt(s.P["other"][:, (F > 2500) & (F < 9000)])
        held = ndimage.median_filter(R, (9, 1))
        y = L.db(ndimage.uniform_filter1d(((held * (held > 1.6 * ndimage.median_filter(R, (1, 31)))) ** 2).sum(1), 5)) - s.m.ref
        y = ndimage.uniform_filter1d(ndimage.maximum_filter1d((y > max(np.median(y) + 6, -34)).astype("f4"), 9), 5)

        def G(i, j):
            a, b = max(0, i - 80), min(s.T, j + 80)
            Q = s.P["other"][a:b]
            U = ndimage.percentile_filter(Q, 30, (int(s.m.b) | 1, 1))
            g = np.where(F > 2500, 1, np.maximum(Q - 1.6 * U, 0) / (Q + 1e-12)) * y[a:b, None]
            return np.where(s.on["other"][i:j, None], g[i - a : j - a], 1)

        return G


def what(x):
    """a row's kind on the page, and how it is taken: by its name, or as it says itself. "how" is the layer it plays on in ("drums", "bass", "other"),
    or "hits", "hiss", "stab", "riff" or "heard" for what sounds on top; "layer" alone means it plays on there. A row with "mark" has no sound of its
    own, so no file ("none"): it says what happens there"""
    kind, by = BY.get(name(x["t"]), ("", ""))
    how = x.get("how") or x.get("layer") or ("none" if x.get("mark") else by)
    if not how:
        how = "drums" if re.search(r"(?i)\b(beat|break|groove)\b", x["t"]) else "heard"
    return ("drums" if how == "hits" and x.get("layer") != "bass" else {"drums": "drums", "bass": "bass", "hits": "bass", "other": "tune", "none": "none"}.get(how) or kind or "effect"), how


def rows(W, k):
    out = [dict(x, kind=what(x)[0], how=what(x)[1]) for x in L.read(f"{W}/lists/{k}/little-sounds.json", []) if what(x)[1] != "none"]
    return out, [dict(x, kind="shout") for x in L.read(f"{W}/lists/{k}/little-voices.json", [])]


def shared(W, k, s):
    """every track of the mix k as sound, and what its row says"""
    m, n = s.m, s.n
    snd, voc = rows(W, k)
    row = {x["id"]: x for x in snd + voc}
    got = {i: np.zeros((n, 2), "f4") for i in row}
    lo = {h["t"]: h.get("lo", 0) for h in L.read(W + "/heard.json", {}).get(k, [])}
    for x in snd:
        if x["how"] in LAYERS:
            for p, q in x["at"]:
                s.on[x["how"]][int(p * 100) : int(q * 100)] = True
    for x in sorted((x for x in snd if x["how"] in ORDER), key=lambda x: (ORDER[x["how"]], max(b - a for a, b in x["at"]))):
        t, y = name(x["t"]), got[x["id"]]
        if x["how"] == "hiss":
            w = 15 if t in ("Crash", "Noise hit") else int(m.b) | 1
            for q in LAYERS[:3]:
                y += s.take(q, s.air(q, w), x["at"])
            if s.faint(y, x["at"]):
                for q in LAYERS[:3]:
                    y += s.take(q, s.air(q, w, True), x["at"])
        elif x["how"] == "riff":
            y += s.take("other", s.jumps(), x["at"])
        else:
            least = lo.get(x["t"], 0) or (150 if x["how"] == "stab" else 0)
            for q in {"heard": LAYERS[:3], "stab": ("other",), "hits": ("bass",) if x.get("layer") == "bass" else ("drums", "bass") if "fill" not in t and "roll" not in t else ("drums",)}[x["how"]]:
                y += s.take(q, lambda i, j: s.new(q, i, j) * (F > least), x["at"])
    # the parts that play on have the rest of their layer in their places
    notes = told(L.read(f"{W}/lists/{k}/track-notes.json"))
    instruments(W, k, s, [x for x in snd if x.get("part")], got)
    snd = [x for x in snd if not x.get("part")]
    for q in LAYERS[:3]:
        r = sorted((x for x in snd if x["how"] == q or (x["how"] == "riff" and q == "other")), key=secs)
        known = [x for x in r if notes.get(x["id"])]
        for a, b, here in together(known):  # two or more at once whose notes are known
            i, j = max(0, int((a - 0.2) * SR)), min(n, int((b + 0.2) * SR))
            pool = s.left[q][i:j] + sum(got[x["id"]][i:j] for x in here if x["how"] == "riff")
            w = gate([[a, b]], n, 0.02, 0.02)[i:j, None]
            for x, y in zip(here, by_notes(pool, i / SR, [notes[x["id"]] for x in here])):
                if x["how"] == "riff":
                    s.left[q][i:j] += got[x["id"]][i:j] * w
                    got[x["id"]][i:j] *= 1 - w
                got[x["id"]][i:j] += y * w
                s.left[q][i:j] -= y * w
                x.setdefault("done", []).append([a, b])
        r = [x for x in r if x["how"] == q]
        for i, x in enumerate(r):  # of two at once whose notes nobody knows, the shorter has what does not come back
            x["done"] = x.get("done", [])
            both = [[max(a, c), min(b, d)] for a, b in x["at"] for y in r[i + 1 :] for c, d in y["at"] if min(b, d) - max(a, c) > 0.1]
            both = [[a, b] for a, b in both if not any(c <= a + 0.05 and b <= d + 0.05 for c, d in x["done"])]
            if both:
                got[x["id"]] += s.take(q, lambda i, j: s.new(q, i, j), both)
                x["done"] += both
        g = [gate(x["at"], n, 0.02, 0.02) * (1 - gate(x["done"], n, 0.012, 0.05)) for x in r]
        if g:
            tot = np.maximum(sum(g), 1)
            for x, y in zip(r, g):
                got[x["id"]] += s.left[q] * (y / tot)[:, None]
            s.left[q] -= s.left[q] * np.minimum(sum(g), 1)[:, None]
    mix = sum(power(y) for y in s.all.values())
    for q in LAYERS[:3]:
        for i, a, b, y in crumbs(s.left[q], q, snd, mix * 10**-3.5):
            got[i][a:b] += y
            s.left[q][a:b] -= y
    for q, i, t, kind in (("drums", "rest-drums", "Other drums", "drums"), ("bass", "rest-bass", "Other bass", "bass"), ("other", "rest-music", "Other music", "tune")):
        y = s.left[q]  # where no row has this layer, most of all where a whole song plays on under the DJ
        at = heard(y, mix * 10**-3.5, 60, 4, 0.05, 0.1)
        if at and power(y) > mix * 10**-3.5:
            got[i], row[i] = y * gate(at, n, 0.02, 0.02)[:, None], dict(id=i, t=t, kind=kind, at=at)
    # the voices: each little one has the voice in its places, or only the one in front or behind it where that is known
    V, lead, which = s.all["voice"], m.sound("lead"), L.read(W + "/voices.json", {}).get(k, {})
    g = {x["id"]: gate(x["at"], n, 0.03, 0.06) for x in voc}
    for part, y in (("lead", lead), ("other", V - lead)):
        r = [x["id"] for x in voc if which.get(x["id"], "voice") in (part, "voice")]
        tot = np.maximum(sum(g[i] for i in r), 1) if r else 1
        for i in r:
            got[i] += y * (g[i] / tot)[:, None]
    sung = V - sum((got[x["id"]] for x in voc), np.zeros_like(V))
    at = heard(sung, np.percentile(ndimage.uniform_filter1d((V**2).mean(1), int(0.05 * SR))[::HOP], 98) * 10**-4.5, 40, 8, 0.12, 0.2)
    if at and power(sung) > mix * 10**-4.5:
        got["voice"], row["voice"] = sung * gate(at, n, 0.03, 0.06)[:, None], dict(id="voice", t="Singing", kind="voice", at=at)
    return got, row


def crumbs(y, q, r, least):
    """a hit or a note left over at the seam of two rows goes with the row beside it, best one of its own layer; a longer stretch is no crumb"""
    r = [(x, {"hits": "drums"}.get(x["how"], x["how"])) for x in r if x["how"] in (*LAYERS[:3], "hits")]
    far = lambda x, a, b: min(max(0, c - b, a - d) for c, d in x[0]["at"]) + 0.25 * (x[1] != q)
    for a, b in heard(y, least, 10, 1, 0.03, 0.08):
        b += 0.03 * (b * SR > len(y) - 0.02 * SR)  # up to the very end of the file
        x = min(r, key=lambda x: far(x, a, b), default=None)
        if x and b - a < 1.3 and far(x, a, b) < 0.5:
            i, j = max(0, int((a - 0.02) * SR)), min(len(y), int((b + 0.02) * SR))
            yield x[0]["id"], i, j, y[i:j] * gate([[a - i / SR, b - i / SR]], j - i, 0.02, 0.02)[:, None]


def instruments(W, k, s, r, got):
    """the parts of a song that play at once: each has what the 53-part model hears as its instruments, out of the music layer"""
    n, hop = 4096, 1024
    for a, b, here in together(r, 1):
        i, j = max(0, int((a - 0.2) * SR)), min(s.n, int((b + 0.2) * SR))
        pool, w = s.left["other"][i:j].copy(), gate([[a, b]], s.n, 0.02, 0.02)[i:j, None]
        st = lambda x: [signal.stft(x[:, c], SR, "hann", n, n - hop)[2].T for c in (0, 1)]
        Z = [st(sum(sound(f"{W}/fine/{k}/{p}.flac", start=i, stop=j) for p in x["part"])) for x in here]
        P, left = [sum(abs(c) ** 2 for c in z) for z in Z], [c - sum(z[e] for z in Z) for e, c in enumerate(st(pool))]
        tot = sum(P) + sum(abs(c) ** 2 for c in left) + 1e-12
        for x, p in zip(here, P):
            y = masked(pool, (p / tot).astype("f4"), n, hop) * w
            got[x["id"]][i:j] += y
            s.left["other"][i:j] = s.left["other"][i:j] - y


def heard(y, least, gap, short, before, after):
    """the places where a sound is louder than that"""
    e = ndimage.uniform_filter1d((y**2).mean(1), int(0.05 * SR))[::HOP]
    return [[round(max(0, a / 100 - before), 2), round(min(len(y) / SR, b / 100 + after), 2)] for a, b in L.spans(e > least, gap, short)]


def together(r, least=2):
    """[from, to, who] for every stretch where two or more of them play"""
    t = sorted({z for x in r for p in x["at"] for z in p})
    out = [[a, b, [x for x in r if any(p <= a and b <= q for p, q in x["at"])]] for a, b in zip(t, t[1:])]
    return [z for z in out if len(z[2]) >= least and z[1] - z[0] > (0.1 if least > 1 else 0)]


def told(J):
    """{id: [(from, to, pitch)]} of track-notes.json: {id: {"notes": [[from, to, midi, loudness]]}}"""
    return {i: [n[:3] for n in x.get("notes", [])] for i, x in (J or {}).items() if isinstance(x, dict)}


def make(W, k):
    s = Shares(W, k)
    got, row = shared(W, k, s)
    x = whole(f"{W}/mixes/{k}.flac")
    o = f"{W}/out/{k}"
    os.makedirs(o + "/tracks", exist_ok=True)
    # as the numbers a file holds; the difference to the DJ's file is the last track
    z = {i: np.clip(np.round(y * 32768), -32768, 32767).astype("i4") for i, y in got.items()}
    rest = x - sum(z.values())
    for i, a, b, y in crumbs(rest.astype("f4") / 32768, "", rows(W, k)[0], power(x / 32768) * 10**-3.5):
        y = np.clip(z[i][a:b] + np.round(y * 32768).astype("i4"), -32768, 32767) - z[i][a:b]
        z[i][a:b] += y
        rest[a:b] -= y
    for i in sorted(z, key=lambda i: -power(z[i])):  # too loud for a file: the loudest tracks take that back
        over = np.where(rest > 32767, rest - 32767, np.where(rest < -32768, rest + 32768, 0))
        if not over.any():
            break
        y = np.clip(z[i] + over, -32768, 32767)
        rest, z[i] = rest + z[i] - y, y
    z["rest"], row["rest"] = rest, dict(id="rest", t="Everything else", kind="rest", at=[[0, round(s.n / SR, 2)]])
    for f in os.listdir(o + "/tracks"):
        if f[:-5] not in z:
            os.remove(f"{o}/tracks/{f}")
    for i, y in z.items():
        sf.write(f"{o}/tracks/{i}.flac", y.astype("i2"), SR, subtype="PCM_16")
    for r in [x for x in rows(W, k)[0] if x.get("part")]:  # an instrument nobody would miss goes with the loudest of its song
        main = next((x for x in rows(W, k)[0] if x.get("layer") == "other" and not x.get("part") and x["t"].split(": ")[0] == r["t"].split(": ")[0]), None)
        if main and mute(W, k, r | {"file": f"tracks/{r['id']}.flac"})["falls"] < 3 and abs(both := z[main["id"]] + z[r["id"]]).max() < 32767:
            z[main["id"]] = both
            sf.write(f"{o}/tracks/{main['id']}.flac", both.astype("i2"), SR, subtype="PCM_16")
            os.remove(f"{o}/tracks/{r['id']}.flac")
            del z[r["id"]]
            f = f"{W}/lists/{k}/little-sounds.json"
            L.write(f, [x for x in L.read(f) if x["id"] != r["id"]])
    for r in rows(W, k)[0]:  # a row that is new has no sound of its own on the page yet: its longest place, 15 s of it
        if r.get("new"):
            a, b = max(r["at"], key=lambda p: p[1] - p[0])
            i, j = int(a * SR), int(min(b, a + 15) * SR)
            os.makedirs(o + "/little", exist_ok=True)
            sf.write(f"{o}/{r['file']}", little.cut(z[r["id"]][i:j].astype("f4") / 32768, SR, 0, (j - i) / SR), SR, subtype="PCM_16")
    L.write(o + "/tracks.json", dict(file=L.read(W + "/files.json", {}).get(k), dur=round(s.n / SR, 3), tracks=[dict(id=i, t=row[i]["t"], kind=row[i]["kind"], file=f"tracks/{i}.flac", at=row[i]["at"]) for i in z]))
    return f"{k} {len(z)} tracks, the rest {db(power(rest) / power(x)):.1f} dB"


# ---- check, put


def mute(W, k, r):
    """a track's places in the mix with it and without it: its own pitches and moments, and for rushing air the level between the notes"""
    f = f"{W}/out/{k}/{r['file']}"
    n, own, air = sf.info(f).frames, np.zeros(4), np.zeros(2)
    for p, q in r["at"]:
        i, j = max(0, int(p * SR)), min(n, int(q * SR))
        if j - i < 2048:
            continue
        x, y = (sound(g, start=i, stop=j).mean(1) for g in (f"{W}/mixes/{k}.flac", f))
        X, Y, Z = (abs(signal.stft(v, SR, "hann", 2048, 1024)[2]) ** 2 for v in (x, y, x - y))
        u = Y > 0.5 * X
        own += X[u].sum(), Z[u].sum(), X.sum(), Z.sum()
        a, b, w = (ndimage.percentile_filter(np.median(Q[116:510], 0), 40, 11) for Q in (X, Z, Y))
        u = w > 0.3 * a
        air += a[u].sum(), b[u].sum()
    y, g = abs(whole(f)).max(1), np.ones(n, bool)
    for p, q in r["at"]:
        g[max(0, int((p - 0.035) * SR)) : int((q + 0.065) * SR)] = False
    out = dict(id=r["id"], t=r["t"], falls=round(db(own[0]) - db(own[1]), 1), mix=round(db(own[2]) - db(own[3]), 1), outside=int(y[g].max()) if g.any() else 0)
    return out | (dict(air=round(db(air[0]) - db(air[1]), 1)) if BY.get(name(r["t"]), "  ")[1] == "hiss" else {})


def check(W, k):
    J, x = L.read(f"{W}/out/{k}/tracks.json"), whole(f"{W}/mixes/{k}.flac")
    off = int((sum(whole(f"{W}/out/{k}/{r['file']}") for r in J["tracks"]) != x).sum())
    out = dict(k=k, off=off, rest=round(db(power(whole(f"{W}/out/{k}/tracks/rest.flac")) / power(x)), 1), tracks=[mute(W, k, r) for r in J["tracks"]])
    L.write(f"{W}/out/{k}/check.json", out)
    return f"{k} {off} samples off, the rest {out['rest']} dB; muted, a track's own sound falls by " + ", ".join(f"{r['id']} {r.get('air', r['falls'])}" for r in out["tracks"] if r["id"] != "rest") + " dB"


def put(W, k):
    d, J = f"{S}{k}/", L.read(f"{W}/out/{k}/tracks.json")
    if J["file"] != L.read(f"{S}_library/src/{k}.json")["file"]:
        return f"{k} left alone: not made from the file that plays"
    f = f"{O}{k}/little-sounds.json"
    now, mine = L.read(f, []), [{a: b for a, b in x.items() if a != "new"} for x in L.read(f"{W}/lists/{k}/little-sounds.json", []) if x.get("new")]
    ids, cut = {x["id"]: x for x in now}, {r["id"]: r["at"] for r in J["tracks"]}
    if any(cut.get(i, x["at"]) != x["at"] for i, x in ids.items() if i not in {y["id"] for y in mine} and not x.get("part")):
        return f"{k} left alone: its rows changed since"
    os.makedirs(d + "tracks", exist_ok=True)
    for x in mine:
        if x["id"] in ids:
            ids[x["id"]]["at"] = x["at"]
        else:
            os.makedirs(d + "little", exist_ok=True)
            subprocess.run(["cp", f"{W}/out/{k}/{x['file']}", d + x["file"]], check=True)
            now.append(x)
    gone = {x["id"] for x in now if x.get("part")} - set(cut)
    if mine or gone:
        L.write(f, [x for x in now if x["id"] not in gone])
    for r in J["tracks"]:
        subprocess.run(["cp", f"{W}/out/{k}/{r['file']}", f"{d}{r['file']}.part"], check=True)
        os.replace(f"{d}{r['file']}.part", d + r["file"])
    L.write(f"{O}{k}/tracks.json", J)
    for f in set(os.listdir(d + "tracks")) - {os.path.basename(r["file"]) for r in J["tracks"]}:
        if f.endswith(".flac"):  # of the last run
            os.remove(f"{d}tracks/{f}")
    return f"{k} {len(J['tracks'])} tracks"


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] not in ("pack", "split", "fine", "whose", "rows", "make", "check", "put"):
        sys.exit(__doc__)
    step, W, keys = globals()[{"rows": "rowsof"}.get(sys.argv[1], sys.argv[1])], os.path.abspath(sys.argv[2]), sys.argv[3:]
    if sys.argv[1] in ("pack", "split", "fine"):
        step(W, keys)
    else:
        keys = keys or sorted(k for k in os.listdir(W + ("/parts" if step in (make, rowsof, whose) else "/out")) if os.path.exists(f"{W}/parts/{k}/done") or step is put)
        with ProcessPoolExecutor(1 if step in (put, whose) else max(1, os.cpu_count() * 5 // 8)) as p:
            for t in p.map(step, [W] * len(keys), keys):
                print(t, flush=True)
