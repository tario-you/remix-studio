# /// script
# requires-python = ">=3.10,<3.13"
# dependencies = ["torch","torchaudio","soundfile","librosa","safetensors","einops","rotary-embedding-torch","soxr",
#  "demucs @ git+https://github.com/adefossez/demucs@829d21890023800713e5dd231c67e43ecc06069b","beat_this @ git+https://github.com/CPJKU/beat_this@b95c8ab0c58c2d9fcfd40508ae8dffbc05ac4f5c"]
# ///
"""song file -> stems, fixed grid, chords, sections, hook, waveform peaks.  prep.py SONG OUTDIR [TITLE]"""

import sys, os, json, subprocess
import numpy as np, soundfile as sf

src, out = sys.argv[1], sys.argv[2]
title = sys.argv[3] if len(sys.argv) > 3 else os.path.splitext(os.path.basename(src))[0]
os.makedirs(out, exist_ok=True)
SR = 44100
STEMS = ["vocals", "piano", "guitar", "other", "bass", "drums"]


def say(m):
    print(m, flush=True)


def finish():
    if not os.environ.get("ECHO_LATER"):  # the slowest step; the studio does it once the song is on the page
        say("Taking the echo out of the voice")
        subprocess.run(
            ["uv", "run", "-q", os.path.join(os.path.dirname(os.path.abspath(__file__)), "dry.py"), out]
        )  # if this fails the voice just keeps its echo
    say("Reading the notes")
    subprocess.run(
        ["uv", "run", "-q", os.path.join(os.path.dirname(os.path.abspath(__file__)), "notes.py"), out]
    )  # if this fails the parts stay recordings
    say("Done")


if os.path.exists(f"{out}/song.json"):  # stopped after the layers were done last time
    finish()
    sys.exit()
wav = f"{out}/src.wav"
if not os.path.exists(wav):
    say("Reading the song")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:a:0", "-ar", str(SR), "-ac", "2", wav], check=True)
dur = sf.info(wav).duration


def split():
    # a real voice stem may be here already; otherwise a model made for voices takes it out first, and Demucs only
    # gets what is left to share out
    if not os.path.exists(f"{out}/vocals.wav"):
        say("Taking the voice out")
        here = os.path.dirname(os.path.abspath(__file__))
        subprocess.run(["uv", "run", "-q", os.path.join(here, "voice.py"), wav, f"{out}/vocals.wav"], check=True)
    say("Splitting into stems")
    import torch

    torch.set_num_threads(2)
    from demucs.pretrained import get_model
    from demucs.apply import apply_model

    dev = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    mix = sf.read(wav, dtype="float32", always_2d=True)[0].T
    sung = np.zeros_like(mix)
    v = sf.read(f"{out}/vocals.wav", dtype="float32", always_2d=True)[0].T[:, : mix.shape[1]]
    sung[:, : v.shape[1]] = v  # one channel fills both
    sf.write(f"{out}/vocals.wav", sung.T, SR, subtype="FLOAT")
    x = torch.tensor(mix - sung)
    r = x.mean(0)
    m, s = r.mean(), r.std() + 1e-8
    R = {}
    for n in ["htdemucs", "htdemucs_6s"]:
        M = get_model(n)
        y = apply_model(M, ((x - m) / s)[None], device=dev, shifts=1, overlap=0.25, split=True)[0] * s + m
        want = ("drums", "bass") if n == "htdemucs" else ("guitar", "piano")
        R.update({k: v.copy() for k, v in zip(M.sources, y.cpu().numpy()) if k in want})
        del M, y
        if dev == "mps":
            torch.mps.empty_cache()
    st = R
    st["other"] = mix - sung - sum(st.values())
    for k, v in st.items():
        sf.write(f"{out}/{k}.part.wav", v.T, SR, subtype="FLOAT")
        os.replace(f"{out}/{k}.part.wav", f"{out}/{k}.wav")


def beat():
    say("Finding the beat")
    import torch

    torch.set_num_threads(2)
    from beat_this.inference import File2Beats

    b, d = File2Beats(checkpoint_path="final0", device="cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu", dbn=False)(wav)
    json.dump(dict(beats=[float(v) for v in b], down=[float(v) for v in d]), open(f"{out}/beats.json", "w"))


# the two models each run in a process of their own, which hands its memory back before the next step starts
if len(sys.argv) > 4:
    dict(split=split, beat=beat)[sys.argv[4]]()
    sys.exit()
for part, done in (("split", [f"{out}/{s}.wav" for s in STEMS]), ("beat", [f"{out}/beats.json"])):
    if not all(map(os.path.exists, done)):
        subprocess.run([sys.executable, os.path.abspath(__file__), src, out, title, part], check=True)
S = {k: sf.read(f"{out}/{k}.wav", dtype="float32", always_2d=True)[0].T for k in STEMS}
B = json.load(open(f"{out}/beats.json"))
b, d = np.array(B["beats"]), np.array(B["down"])
c = 60 / np.median(np.diff(b))
best = None
for bpm in np.arange(c * 0.95, c * 1.05, 0.005):
    p = 60 / bpm
    ph = np.angle(np.exp(2j * np.pi * b / p).mean()) / (2 * np.pi) * p
    e = np.abs((b - ph + p / 2) % p - p / 2)
    k = (np.mean(e < 0.04), -np.median(e))
    if best is None or k > best[0]:
        best = (k, bpm, ph)
(fit, _), bpm, ph = best
if abs(bpm - round(bpm)) < 0.02:  # studio tempo: snap, then refit phase
    bpm = float(round(bpm))
    p = 60 / bpm
    ph = np.angle(np.exp(2j * np.pi * b / p).mean()) / (2 * np.pi) * p
p = 60 / bpm
bar = 4 * p
t0 = ph + np.bincount(np.round((d - ph) / p).astype(int) % 4, minlength=4).argmax() * p
while t0 >= bar:
    t0 -= bar
while t0 < 0:
    t0 += bar
bars = int((dur - t0) // bar)

say("Reading the chords")
import librosa

harm = (S["piano"] + S["guitar"] + S["other"]).mean(0)
H = 2048
tune = float(librosa.estimate_tuning(y=harm, sr=SR))
ch = librosa.feature.chroma_cqt(y=harm, sr=SR, hop_length=H, tuning=tune)
cb = librosa.feature.chroma_cqt(y=S["bass"].mean(0), sr=SR, hop_length=H, tuning=tune, fmin=librosa.note_to_hz("C1"), n_octaves=4)
cv = librosa.feature.chroma_cqt(y=S["vocals"].mean(0), sr=SR, hop_length=H, tuning=tune)
fr = lambda t: int(t * SR / H)


def win(C, a, z):
    v = C[:, fr(a) : max(fr(a) + 1, fr(z))].mean(1)
    return v / (np.linalg.norm(v) + 1e-9)


NM = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
# chords and key are read together: 12 key signatures x 24 triads, a key change costs a lot
T = []
for r_ in range(12):
    for q, iv in (("", (0, 4, 7)), ("m", (0, 3, 7))):
        v = np.zeros(12)
        v[[(r_ + i) % 12 for i in iv]] = (1, 0.8, 0.9)
        T.append((r_, q, v / np.linalg.norm(v)))
DIA = {(0, ""), (2, "m"), (4, "m"), (5, ""), (7, ""), (9, "m")}
bonus = np.array([[0.14 if ((r_ - k) % 12, q) in DIA else 0 for r_, q, _ in T] for k in range(12)])
half = bars * 2
D = None
bp = []
for i in range(half):
    a = t0 + i * bar / 2
    h, l = win(ch, a, a + bar / 2), win(cb, a, a + bar / 2)
    sc = np.array([h @ v + 0.45 * l[r_] for r_, q, v in T])[None] + bonus
    if D is None:
        D = sc
        continue
    stay = D
    sw = D.max(1, keepdims=True) - (0.10 if i % 2 else 0.02)
    mod = D.max() - 1.2
    c_ = np.stack([stay, np.broadcast_to(sw, D.shape), np.full(D.shape, mod)])
    w = c_.argmax(0)
    kk, jj = np.indices(D.shape)
    g = np.unravel_index(D.argmax(), D.shape)
    bp.append((np.where(w == 2, g[0], kk), np.where(w == 0, jj, np.where(w == 1, D.argmax(1)[:, None], g[1]))))
    D = c_.max(0) + sc
st_ = tuple(int(x) for x in np.unravel_index(D.argmax(), D.shape))
pth = [st_]
for k_, j_ in bp[::-1]:
    st_ = (int(k_[st_]), int(j_[st_]))
    pth.append(st_)
pth = pth[::-1]
path = [j for _, j in pth]
keys = [k for k, _ in pth]
key = int(np.bincount(keys, minlength=12).argmax())
mode = "major"
chords = [[T[j][0], T[j][1]] for j in path]

say("Finding the hook")


def db(v):
    return 20 * np.log10(np.sqrt((v**2).mean()) + 1e-6)


E = {
    k: [round(float(db(v[:, int((t0 + i * bar) * SR) : int((t0 + (i + 1) * bar) * SR)])), 1) for i in range(bars)]
    for k, v in S.items()
}
q = p / 2
F = np.array([np.concatenate([win(cv, t0 + i * bar + j * q, t0 + i * bar + (j + 1) * q) for j in range(8)]) for i in range(bars)])
F -= F.mean(0)
F /= np.linalg.norm(F, axis=1, keepdims=True) + 1e-9
von = np.array(E["vocals"]) > -30
F[~von] = 0
sim = F @ F.T
L = 8
hooks = []
for i in range(max(1, bars - L)):
    rep = sorted(((np.mean([sim[i + n, j + n] for n in range(L)]), j) for j in range(bars - L) if abs(j - i) >= L), reverse=True)
    pick = []
    for v, j in rep:
        if v > 0.45 and all(abs(j - k) >= L for _, k in pick):
            pick.append((v, j))
    hooks.append((sum(v for v, _ in pick) + 0.5 * von[i : i + L].mean(), i, [j for _, j in pick]))
hk = max(hooks)
hook = sorted([hk[1]] + hk[2])
# sung phrases, so vocal clips cut in the gaps
v = S["vocals"].mean(0)
h_ = 441
env = np.sqrt(np.convolve((v[: len(v) // h_ * h_].reshape(-1, h_) ** 2).mean(1), np.ones(5) / 5, "same"))
on = env > 0.012
ph_ = []
i = 0
while i < len(on):
    if on[i]:
        j = i
        while j < len(on) and on[j : j + 18].any():
            j += 1
        if j - i > 15:
            ph_.append([round(i / 100, 2), round(j / 100, 2)])
        i = j
    else:
        i += 1

# one steady held vowel, the instrument behind the vocal chops
vm = librosa.resample(v, orig_sr=SR, target_sr=16000)
# twenty seconds at a time: the whole song at once takes gigabytes
f0 = np.concatenate(
    [
        librosa.pyin(vm[i : i + 320000], fmin=110, fmax=700, sr=16000, frame_length=1024, hop_length=160)[0][:2000]
        for i in range(0, len(vm) - 1600, 320000)
    ]
)
mi = 69 + 12 * np.log2(f0 / 440)
chop = None
W = 42
for i in range(10, len(mi) - W - 10, 3):
    w = mi[i : i + W]
    if np.isnan(w).any():
        continue
    a = np.abs(vm[i * 160 : (i + W) * 160])
    e = np.sqrt((a[: len(a) // 6 * 6].reshape(6, -1) ** 2).mean(1))
    c_ = (
        w.std() * 3
        + abs(np.median(w) - 65) * 0.05
        + np.std(20 * np.log10(e + 1e-5)) * 0.25
        + abs(20 * np.log10(e.mean() + 1e-5) + 13) * 0.06
    )
    if chop is None or c_ < chop[0]:
        chop = (c_, dict(a=round(i / 100, 2), d=W / 100, midi=round(float(np.median(w)), 2)))
chop = chop and chop[1]
say("Drawing the waveforms")
pk = np.stack(
    [
        (np.clip(np.abs(S[k][:, : S[k].shape[1] // 441 * 441]).max(0).reshape(-1, 441).max(1), 0, 1) * 255).astype(np.uint8)
        for k in STEMS
    ]
)
pk.tofile(f"{out}/peaks.bin")
for k in STEMS:
    (np.clip(S[k], -1, 1) * 32767).astype("<i2").T.tofile(f"{out}/{k}.pcm")  # the studio reads slices of these
json.dump(
    dict(
        title=title,
        dur=round(dur, 3),
        bpm=bpm,
        fit=round(float(fit), 3),
        t0=round(float(t0), 4),
        bars=bars,
        key=NM[key] + " " + mode,
        keyRoot=int(key),
        mode=mode,
        chop=chop,
        tune=round(tune, 3),
        keys=[[i / 2, NM[k]] for i, k in enumerate(keys) if i == 0 or keys[i - 1] != k],
        chords=chords,
        energy=E,
        hook=hook,
        phrases=ph_,
        stems=STEMS,
        peaks=pk.shape[1],
    ),
    open(f"{out}/song.json", "w"),
    ensure_ascii=False,
)
for f in ["src"] + STEMS:
    os.remove(f"{out}/{f}.wav")
finish()
