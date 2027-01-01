# /// script
# requires-python = ">=3.10,<3.12"
# dependencies = ["numpy<2", "scipy", "soundfile", "mido", "torch", "demucs"]
# ///
"""madeup.py DIR [N]  -> DIR/made: N mixes (48) like a DJ's whose every note and hit is known, for tracknotes.py learn
Riffs from songs/_keys if there are any, played by a synth like those of DJ versions or by FluidSynth's instruments, with chords, a bass, drums,
the music ducking under the kick, echo, and the whole off concert pitch as a slowed song is. Then each is split into layers as real mixes are,
and its bass is kept a second time without its root, as many a bass is. Needs FluidSynth with a General MIDI sound font (SF2), and is slow
without an NVIDIA card.
Run `tracknotes.py listen DIR` after it."""

import json, os, random, subprocess, sys, tempfile
from concurrent.futures import ProcessPoolExecutor

import mido, numpy as np, soundfile as sf
from scipy import signal

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "songs/")
SR = 44100
RIFF = [r for r in (json.load(open(S + "_keys/keys.json"))["riffs"] if os.path.exists(S + "_keys/keys.json") else []) if len(r["notes"]) > 14]
SF2 = os.environ.get("SF2", "/usr/share/sounds/sf2/FluidR3_GM.sf2")
LEAD = [80, 81, 82, 73, 75, 10, 11, 12, 45, 46, 104, 98, 0, 4, 26, 5]
CHORD = [0, 4, 24, 48, 50, 51, 62, 63, 81, 90, 89, 25]
BASS = [38, 39, 33, 87, 34]
PROG = [[0, 7, 9, 5], [9, 5, 0, 7], [5, 7, 4, 9], [5, 7, 9, 9], [0, 9, 5, 7], [9, 7, 5, 7]]
RHY = [
    [(0, 16)],
    [(2, 2), (6, 2), (10, 2), (14, 2)],
    [(0, 3), (3, 3), (6, 2), (8, 3), (11, 3), (14, 2)],
    [(0, 2), (2, 2), (4, 3), (8, 2), (10, 2), (12, 2), (14, 2)],
    [(0, 8), (8, 8)],
    [(0, 6), (6, 6), (12, 4)],
]
BRHY = [[(0, 3), (3, 3), (6, 2), (8, 3), (11, 3)], [(2, 2), (6, 2), (10, 2), (14, 2)], [(i, 2) for i in range(0, 16, 2)], [(0, 14)], [(0, 6), (6, 4), (10, 6)]]


def gm(notes, prog, drum=False):
    m = mido.MidiFile(ticks_per_beat=480)
    t = mido.MidiTrack()
    m.tracks.append(t)
    ch = 9 if drum else 0
    t.append(mido.MetaMessage("set_tempo", tempo=500000))
    t.append(mido.Message("program_change", program=0 if drum else prog, channel=ch))
    ev = sorted([(a, 1, p, v) for a, b, p, v in notes] + [(b, 0, p, v) for a, b, p, v in notes])
    last = 0
    for s, on, p, v in ev:
        k = int(round(s * 960))
        t.append(mido.Message("note_on" if on else "note_off", note=int(p), velocity=int(30 + 95 * v) if on else 0, time=k - last, channel=ch))
        last = k
    with tempfile.TemporaryDirectory() as d:
        m.save(d + "/a.mid")
        subprocess.run(["fluidsynth", "-ni", "-q", "-r", "44100", "-g", "0.5", "-R", "0", "-C", "0", "-F", d + "/a.wav", SF2, d + "/a.mid"], check=True, capture_output=True)
        return sf.read(d + "/a.wav", dtype="f4", always_2d=True)[0].mean(1)


def synth(notes, n, rng, kind):
    x = np.zeros(n + SR, "f4")
    cut0 = rng.choice([1500, 3000, 6000])
    plk = kind == "pluck"
    for a, b, p, v in notes:
        L = int((b - a + 0.12) * SR)
        t = np.arange(L) / SR
        f = 440 * 2 ** ((p - 69) / 12)
        y = 0
        for c in [0] if kind == "square" else rng.sample(range(-14, 15), 5):
            ph = (t * f * 2 ** (c / 1200) + rng.random()) % 1
            y = y + (np.sign(ph - 0.5) if kind == "square" else 2 * ph - 1)
        y = y * v * np.minimum(t / 0.004, 1) * np.clip((b - a + 0.1 - t) / 0.1, 0, 1) * (np.exp(-t * 7) if plk else 1)
        i = int(a * SR)
        x[i : i + L] += y[: len(x) - i]
    return signal.sosfilt(signal.butter(2, cut0, fs=SR, output="sos"), x)[:n].astype("f4")


def kick():
    t = np.arange(int(0.24 * SR)) / SR
    f = np.interp(t, [0, 0.008, 0.025, 0.06, 0.13, 0.24], [400, 195, 93, 60, 46, 44])
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.interp(t, [0, 0.002, 0.12, 0.24], [0, 1, 0.8, 0])


def clap(r):
    n = int(0.2 * SR)
    t = np.arange(n) / SR
    e = sum(np.where(t >= d, np.exp(-(t - d) * (160 if d < 0.02 else 28)), 0) for d in (0, 0.01, 0.02))
    return signal.sosfilt(signal.butter(2, [900, 6000], "band", fs=SR, output="sos"), r.standard_normal(n)) * e


def hat(r, L):
    n = int(L * SR)
    return signal.sosfilt(signal.butter(4, 7500, "high", fs=SR, output="sos"), r.standard_normal(n)) * np.exp(-np.arange(n) / SR * 4 / L)


def walk(rng):
    """a made-up riff, where there are none in songs/_keys"""
    n, m, t = [], 72, 0.0
    while t < 4:
        d = rng.choice([0.0625, 0.125, 0.125, 0.25])
        m = min(84, max(64, m + rng.choice([-5, -3, -2, -1, 0, 1, 2, 3, 5])))
        n.append([t, d, m, rng.uniform(0.6, 0.9)])
        t += d + rng.choice([0, 0, 0.0625])
    return dict(bars=4, notes=[e for e in n if e[0] < 4])


def one(a):
    W, i = a
    rng, r = random.Random(i), np.random.default_rng(i)
    bpm, bars = rng.uniform(98, 136), 12
    s = 15 / bpm
    n = int(bars * 16 * s * SR) + SR // 2
    q = lambda c: c * s
    ri = RIFF[i % len(RIFF)] if RIFF else walk(rng)
    key = rng.randrange(-4, 5)
    home = (ri.get("home") or 0) + key
    lead = [
        [q((b + k * ri["bars"]) * 16), q((b + d + k * ri["bars"]) * 16) - 0.01, m + key, v]
        for k in range(bars // ri["bars"] + 1)
        for b, d, m, v in ri["notes"]
        if b + k * ri["bars"] < bars
    ]
    P, R, B, ch, ba = rng.choice(PROG), rng.choice(RHY), rng.choice(BRHY), [], []
    for b in range(bars):
        root = P[b % 4]
        tri = [root, root + (3 if root in (2, 4, 9) else 4), root + 7]
        voic = [48 + (x + home) % 12 for x in tri] + ([60 + (tri[rng.randrange(3)] + home) % 12] if i % 3 else []) + ([36 + (root + home) % 12] if i % 4 == 0 else [])
        for c, d in R:
            ch += [[q(b * 16 + c), q(b * 16 + c + d) - 0.02, m, rng.uniform(0.5, 0.8)] for m in sorted(set(voic))]
        for c, d in B:
            ba.append([q(b * 16 + c), q(b * 16 + c + d) - 0.02, 28 + (root + home - 4) % 12 + (12 if rng.random() < 0.15 else 0), 0.8])
    # where each part plays: alone, and together
    on = lambda N, z: [e for e in N if any(q(a * 16) <= e[0] < q(b * 16) for a, b in z)]
    lead, ch, ba = on(lead, [(0, 8)]), on(ch, [(4, 12)]), on(ba, [(2, 12)])

    def voice(N, progs, own):
        if rng.random() < own:
            return synth(N, n, rng, rng.choice(["saw", "saw", "pluck", "square"]))
        y = gm(N, rng.choice(progs))
        return np.pad(y, (0, max(0, n - len(y))))[:n]

    def norm(y):
        return y / (np.sqrt((y[np.abs(y) > 1e-4] ** 2).mean()) + 1e-9)

    mus = norm(voice(lead, LEAD, 0.45)) * rng.uniform(0.6, 1.2) + norm(voice(ch, CHORD, 0.4)) * rng.uniform(0.4, 1)
    bs = norm(voice(ba, BASS, 0.3)) * rng.uniform(0.6, 1.1)
    ir = r.standard_normal(int(1.2 * SR)) * np.exp(-np.arange(int(1.2 * SR)) / SR * 5)
    mus = mus + rng.uniform(0, 0.5) * norm(signal.fftconvolve(mus, ir)[:n]) * 0.6
    D, dr, duck = [], np.zeros(n + SR, "f4"), np.ones(n, "f4")
    K, C = kick(), clap(r)
    kit = i % 4
    openh, back, roll = rng.random() < 0.5, rng.choice(["clap", "clap", "snare"]), rng.choice(["snare", "tom", "clap", "kick"])
    for b in range(1, bars):
        if b in (1, 4, 8):
            D.append([q(b * 16), "crash", 0.8])
        for c in range(16):
            t = q(b * 16 + c)
            fill = b % 4 == 3 and c >= 12
            if c % 4 == 0 and not fill:
                D.append([t, "kick", 1.0])
            if c in (4, 12) and not fill:
                D.append([t, back, 0.8])
            if (c % 4 == 2 and openh) or (not openh and c % 2 == 0 and b > 5):
                D.append([t, "hat", 0.5])
            if fill:
                D.append([t, roll, 0.6 + 0.1 * (c - 12)])
        if b in (5, 9):
            for h in range(4):
                D.append([q(b * 16 + 15 + h / 4), roll, 0.5])
    D.sort(key=lambda e: e[0])
    GMK = {"kick": 36, "clap": 39, "hat": 46 if openh else 42, "snare": 38, "tom": 45, "crash": 49}
    if kit in (0, 1):
        y = gm([[t, t + 0.1, GMK[k] - (k in ("kick", "tom") and kit), v] for t, k, v in D], 0, True)
        dr[: min(len(y), n)] += norm(y)[: min(len(y), n)] * 1.1
    else:
        sn = clap(r) * 0.6
        sn[: int(0.12 * SR)] += np.sin(2 * np.pi * 190 * np.arange(int(0.12 * SR)) / SR) * np.exp(-np.arange(int(0.12 * SR)) / SR * 30)
        tt = np.arange(int(0.3 * SR)) / SR
        tom = np.sin(2 * np.pi * np.cumsum(90 + 70 * np.exp(-tt * 20)) / SR) * np.exp(-tt * 12)
        cr = hat(r, 1.2) * 0.7
        if kit == 3 and os.path.exists(S + "_beats/my-kick.flac"):  # a kick and a clap cut from real songs
            one_ = lambda f: (lambda z: z / np.abs(z).max())(sf.read(f"{S}_beats/{f}.flac", dtype="f4", always_2d=True)[0].mean(1)[: int(0.3 * SR)])
            K, C = one_("my-kick"), one_("my-clap")
        for t, k, v in D:
            y = {"kick": K * 3.2, "clap": C * 1.4, "snare": sn * 1.6, "hat": hat(r, 0.1 if openh else 0.04) * 0.9, "tom": tom * 2, "crash": cr}[k] * v
            j = int(t * SR)
            y = y[: max(0, len(dr) - j)]
            dr[j : j + len(y)] += y
    for t, k, _ in D:
        if k == "kick":
            j, L = int(t * SR), int(q(2) * SR)
            g = np.linspace(rng.uniform(0.25, 0.6), 1, L)
            duck[j : j + L] = g[: len(duck[j : j + L])]
    x = (mus + bs) * duck + dr[:n]
    x = x / np.abs(x).max() * 0.9
    cents = rng.uniform(-50, 50)  # the whole thing off pitch, as a slowed song is
    f = 2 ** (cents / 1200)
    y = np.interp(np.arange(int(n / f)) * f, np.arange(n), x).astype("f4")
    st = lambda N: [[round(a / f, 4), round(b / f, 4), int(p), v] for a, b, p, v in N]
    sf.write(f"{W}/made/m{i:02d}.flac", np.stack([y, y], 1), SR, subtype="PCM_16")
    json.dump({"cents": cents, "other": st(lead) + st(ch), "bass": st(ba), "drums": [[round(t / f, 4), k, v] for t, k, v in D]}, open(f"{W}/made/m{i:02d}.json", "w"))
    return i, len(y) / SR


def split(W):
    """as the real mixes are split; what is left for the voice is music here"""
    import torch
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    dev = "cuda" if torch.cuda.is_available() else "cpu"
    D = get_model("htdemucs_ft").to(dev).eval()
    for f in sorted(f for f in os.listdir(W + "/made") if f.endswith(".flac")):
        k = f[:-5]
        r = torch.tensor(sf.read(f"{W}/made/{f}", dtype="f4")[0].T)
        with torch.inference_mode():
            d = dict(zip(D.sources, (apply_model(D, (r / r.std())[None], device=dev, shifts=0, overlap=0.15)[0] * r.std()).cpu().numpy()))
        t = {"t": ("Lead melody", d["other"] + d["vocals"]), "b": ("Bass line", d["bass"]), "d": ("Beat", d["drums"])}
        known = json.load(open(f"{W}/made/{k}.json"))
        keep(W, k, {i: (n, y.T) for i, (n, y) in t.items()})
        low = signal.butter(3, [75, 95, 115][int(k[1:]) % 3], "high", fs=SR, output="sos")
        keep(W, "h" + k[1:], {"b": ("Bass line", signal.sosfiltfilt(low, d["bass"]).T.astype("f4"))})
        json.dump({q: known[q] for q in ("cents", "bass")}, open(f"{W}/made/h{k[1:]}.json", "w"))


def keep(W, k, t):
    os.makedirs(f"{W}/tracks/{k}", exist_ok=True)
    for i, (_, y) in t.items():
        sf.write(f"{W}/tracks/{k}/{i}.flac", np.clip(y, -1, 1), SR, subtype="PCM_16")
    json.dump([dict(id=i, t=n, at=[[0, round(len(y) / SR, 2)]]) for i, (n, y) in t.items()], open(f"{W}/tracks/{k}.json", "w"))


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    W = os.path.abspath(sys.argv[1])
    os.makedirs(W + "/made", exist_ok=True)
    with ProcessPoolExecutor(max(1, os.cpu_count() - 2)) as p:
        list(p.map(one, [(W, i) for i in range(int(sys.argv[2]) if len(sys.argv) > 2 else 48)]))
    split(W)
