"""python3 align.py on a computer with an Nvidia card (pip install qwen-asr): every mix's words in lines/KEY.json (as words.py --out
writes them) and its voice in in/KEY.flac -> times/KEY.json, the second each line really starts (x) and ends (y), for words.py
--times. A passage of lines goes in at a time, so that each line is held by its neighbours: alone, a line sticks to where its
window starts."""
import glob, json, os, re, subprocess, time, numpy as np, torch
from qwen_asr import Qwen3ForcedAligner
R = 16000; os.makedirs("times", exist_ok=True); t0 = time.time()
M = Qwen3ForcedAligner.from_pretrained("Qwen/Qwen3-ForcedAligner-0.6B", dtype=torch.bfloat16, device_map="cuda:0")
NAME = dict(zh="Chinese", yue="Cantonese", en="English", ko="Korean", ja="Japanese", pt="Portuguese", es="Spanish", ru="Russian", it="Italian", fr="French", de="German")
bare = lambda t: re.sub(r"[^\w]", "", t).lower()
for f in sorted(glob.glob("lines/*.json")):
    k = os.path.basename(f)[:-5]; L = json.load(open(f))["lines"]; G, J = [], []
    x = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-i", f"in/{k}.flac", "-ac", "1", "-ar", str(R), "-f", "f32le", "-"], capture_output=True, check=True).stdout, "f4")
    r = np.sqrt((x[: len(x) // 800 * 800].reshape(-1, 800) ** 2).mean(1)); on = r > np.percentile(r, 95) * 0.05 if len(r) else r  # 20 a second
    for i, l in enumerate(L):
        l["x"] = l["y"] = None
        if G and l["a"] - L[G[-1][-1]]["b"] < 1.2 and l["b"] - L[G[-1][0]]["a"] < 18 and l["lang"] == L[G[-1][0]]["lang"]: G[-1].append(i)
        else: G.append([i])
    for n, g in enumerate(G):
        p = L[G[n - 1][-1]]["b"] if n else 0; q = L[G[n + 1][0]]["a"] if n + 1 < len(G) else len(x) / R; a0, b0 = L[g[0]]["a"], L[g[-1]]["b"]
        a = max(0, min(p, a0), a0 - 0.8); b = min(max(q, b0), b0 + 0.8); s = np.flatnonzero(on[int(a * 20) : int(b * 20)])
        if len(s): a, b = max(a, a + s[0] / 20 - 0.05), min(b, a + s[-1] / 20 + 0.15)  # from where the voice starts to where it stops
        J.append((a, max(b, a + 0.4)))
    for i in range(0, len(G), 12):
        try: Z = M.align(audio=[(x[int(a * R) : int(b * R)].copy(), R) for a, b in J[i : i + 12]], text=[" ".join(L[j]["t"] for j in g) for g in G[i : i + 12]], language=[NAME.get(L[g[0]]["lang"], "English") for g in G[i : i + 12]])
        except Exception as e: print("BAD", k, i, repr(e)[:160]); continue
        for (a, _), g, z in zip(J[i : i + 12], G[i : i + 12], Z):
            z = [(bare(w.text), a + w.start_time, a + w.end_time) for w in z]; m = 0
            for j in g:
                need, w = len(bare(L[j]["t"])), []
                while m < len(z) and need > 0: w.append(z[m]); need -= len(z[m][0]); m += 1
                if w: L[j]["x"], L[j]["y"] = round(w[0][1], 2), round(w[-1][2], 2)
    json.dump(L, open(f"times/{k}.json", "w"), ensure_ascii=False); print("OK", k, len(L), "lines", len(G), "passages", round(time.time() - t0), flush=True)
