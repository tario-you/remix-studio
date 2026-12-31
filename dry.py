# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy", "soundfile", "audio-separator[cpu]==0.49.2", "numba>=0.61"]
# [tool.uv]
# override-dependencies = ["diffq ; sys_platform == 'never'"]  # it wants a compiler, and only other models use it
# ///
"""dry.py SONGDIR [later]  -> the echo recorded with the voice moves out of vocals.pcm into its own layer, air.pcm.
With later, the new files wait in SONGDIR/dry, for the server to put in place the next time the song is opened."""

import sys, os, json, glob, shutil, tempfile
import numpy as np, soundfile as sf

d = sys.argv[1]
SR = 44100
song = json.load(open(f"{d}/song.json"))
if "air" in song["stems"]:
    sys.exit()
import torch
from audio_separator.separator import Separator

torch.backends.mps.is_available = lambda: False  # on the processor: the graphics chip would make the screen stutter
torch.set_num_threads(4)
x = np.fromfile(f"{d}/vocals.pcm", "<i2").reshape(-1, 2)
with tempfile.TemporaryDirectory(prefix="dry-") as t:
    sf.write(f"{t}/v.wav", x, SR)
    m = Separator(
        output_dir=t,
        model_file_dir=os.path.expanduser("~/.cache/audio-separator"),
        output_format="WAV",
        output_single_stem="noreverb",
        normalization_threshold=1.0,
        log_level=40,
        use_autocast=torch.cuda.is_available(),
    )
    m.load_model("dereverb_mel_band_roformer_anvuew_sdr_19.1729.ckpt")
    m.separate(f"{t}/v.wav")
    y = sf.read(glob.glob(f"{t}/*noreverb*")[0], dtype="float32", always_2d=True)[0]
n = min(len(x), len(y))
a = np.zeros_like(x, "f4")
a[:n] = x[:n] / 32768 - y[:n]
v = x / 32768 - a
pcm = lambda z: (np.clip(z, -1, 1) * 32767).astype("<i2")
P = song["peaks"]
pk = np.abs(a[: len(a) // 441 * 441]).max(1).reshape(-1, 441).max(1)[:P]
w = f"{d}/dry.part"
shutil.rmtree(w, ignore_errors=True)
os.makedirs(w)
pcm(a).tofile(f"{w}/air.pcm")
pcm(v).tofile(f"{w}/vocals.pcm")
with open(f"{w}/peaks.bin", "wb") as f:
    f.write(open(f"{d}/peaks.bin", "rb").read())
    np.pad((np.clip(pk, 0, 1) * 255).astype(np.uint8), (0, P - len(pk))).tofile(f)
song["stems"].append("air")
json.dump(song, open(f"{w}/song.json", "w"), ensure_ascii=False)
if "later" in sys.argv:
    os.replace(w, f"{d}/dry")
else:
    for f in ("air.pcm", "vocals.pcm", "peaks.bin", "song.json"):
        os.replace(f"{w}/{f}", f"{d}/{f}")
    os.rmdir(w)
