"""python3 hear.py on a computer with an Nvidia card (pip install qwen-asr): every voice in in/KEY.flac -> out/KEY.json, what is
sung and when, character by character. lyrics.py turns that into the published lyrics."""
import glob, json, os, sys, time, subprocess, numpy as np, torch
from qwen_asr import Qwen3ASRModel
R = 16000; os.makedirs("out", exist_ok=True); g = dict(dtype=torch.bfloat16, device_map="cuda:0")
M = Qwen3ASRModel.from_pretrained("Qwen/Qwen3-ASR-1.7B", **g, max_inference_batch_size=24, max_new_tokens=320, forced_aligner="Qwen/Qwen3-ForcedAligner-0.6B", forced_aligner_kwargs=g)
def pieces(x):
    """Cuts at the quietest places: 5 to 22 s each, and nothing where nobody sings."""
    h = 800; e = np.sqrt((x[:len(x) // h * h].reshape(-1, h) ** 2).mean(1) + 1e-12); db = 20 * np.log10(e); top = np.percentile(db, 97); on = db > max(top - 32, -52); out = []; i = 0; n = len(on)
    if top < -45: return []
    while i < n:
        if not on[i]: i += 1; continue
        a = i; b = i; quiet = 0
        while b < n and b - a < 440:
            quiet = 0 if on[b] else quiet + 1; b += 1
            if quiet >= 14 and b - a > 100 or quiet >= 40: break
        if b - a >= 440: b = a + 240 + int(np.argmin(np.convolve(db[a + 240:a + 440], np.ones(5) / 5, "same")))
        if on[a:b].sum() >= 8: out.append((max(0, a - 4) * h, min(n, b + 2) * h))
        i = b
    return out
todo = sorted(glob.glob("in/*.flac")); t0 = time.time(); audio = 0
for f in todo:
    k = os.path.basename(f)[:-5]
    if os.path.exists(f"out/{k}.json"): continue
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f, "-ar", str(R), "-ac", "1", "-f", "f32le", "-"], capture_output=True, check=True).stdout, "f4"); P = pieces(x); L = []
    try:
        if P:
            for (a, b), r in zip(P, M.transcribe(audio=[(x[a:b].copy(), R) for a, b in P], language=None, return_time_stamps=True)):
                c = [[round(a / R + w.start_time, 2), round(a / R + w.end_time, 2), w.text] for w in (r.time_stamps or [])]
                if r.text.strip(): L.append(dict(a=round(a / R, 2), b=round(b / R, 2), lang=r.language, text=r.text, chars=c))
    except Exception as e:
        print("BAD", k, repr(e)[:200], flush=True); torch.cuda.empty_cache(); continue
    json.dump(L, open(f"out/{k}.part", "w"), ensure_ascii=False); os.rename(f"out/{k}.part", f"out/{k}.json"); audio += len(x) / R
    print("OK", k, len(L), "of", len(P), "pieces", round(len(x) / R), "s", (L[0]["text"][:24] if L else "-"), round(audio / (time.time() - t0)), "x", flush=True)
print("ALL DONE", flush=True); open("out/DONE", "w").close()
