# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["numpy", "soundfile", "audio-separator[cpu]==0.49.2", "numba>=0.61"]
# [tool.uv]
# override-dependencies = ["diffq ; sys_platform == 'never'"]  # it wants a compiler, and only other models use it
# ///
"""voice.py SONG.wav OUT.wav  -> only the singing, by a model made for voices: far less of the music is left in it than with Demucs"""

import sys, os, glob, tempfile
import soundfile as sf
import torch
from audio_separator.separator import Separator

src, out = sys.argv[1], sys.argv[2]
torch.backends.mps.is_available = lambda: False  # on the processor: the graphics chip would make the screen stutter
torch.set_num_threads(4)
with tempfile.TemporaryDirectory(prefix="voice-") as t:
    m = Separator(
        output_dir=t,
        model_file_dir=os.path.expanduser("~/.cache/audio-separator"),
        output_format="WAV",
        output_single_stem="vocals",
        normalization_threshold=1.0,
        log_level=40,
        use_autocast=torch.cuda.is_available(),
    )
    m.load_model("vocals_mel_band_roformer.ckpt")
    m.separate(src)
    y, sr = sf.read(glob.glob(f"{t}/*ocals*.wav")[0], dtype="float32", always_2d=True)
n = sf.info(src).frames
y = y[:n] if len(y) >= n else __import__("numpy").pad(y, ((0, n - len(y)), (0, 0)))
sf.write(out + ".part.wav", y, sr, subtype="FLOAT")
os.replace(out + ".part.wav", out)
