# /// script
# requires-python = ">=3.10"
# ///
"""fill.py LIBRARY  -> finds and downloads every song of LIBRARY/lists.json that is not there yet, one at a time.
The studio starts it by itself. A site that asks for a rest gets one, while the others are asked.
LIBRARY/src/KEY.json says what was found; LIBRARY/missing.json names what no site had, which is looked for again after a week."""

import fcntl, json, os, subprocess, sys, time

L = os.path.abspath(sys.argv[1])
HERE = os.path.dirname(os.path.abspath(__file__))
SRC, MISSING = os.path.join(L, "src"), os.path.join(L, "missing.json")
os.makedirs(SRC, exist_ok=True)
lock = open(os.path.join(L, "fill.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit()  # one is at work already


def read(f, other):
    try:
        return json.load(open(f))
    except (OSError, ValueError):
        return other


def write(f, x):
    json.dump(x, open(f + ".new", "w"), ensure_ascii=False)
    os.replace(f + ".new", f)


card = lambda k: os.path.join(SRC, k + ".json")
have = lambda k: os.path.exists(card(k)) or os.path.exists(os.path.join(L, "..", k, "song.json"))


def ask(x, *more):
    a = ["uv", "run", "-q", os.path.join(HERE, "find.py"), "--title", x["title"], "--artist", x.get("artist") or "", "--sec", str(x.get("sec") or 0), "--out", os.path.join(SRC, x["key"]), *more]
    try:
        return json.loads(subprocess.run(a, capture_output=True, text=True, timeout=240).stdout.strip().split("\n")[-1])
    except Exception as e:
        return {"error": type(e).__name__}


def known(x):  # a copy already known to be right
    r = ask(x, "--url", x["url"])
    if "error" not in r and x.get("sec") and abs((r.get("sec") or 0) - x["sec"]) > 12:
        r = r | {"near": "a cut of a different length"} if (r.get("sec") or 0) > 0.7 * x["sec"] else {"error": "only a piece of the song"}
    return r


rest_until = rests = 0
tried = set()  # asked of the other sites while Bilibili rests
linked = set()  # songs whose known copy was tried
while True:
    missing = {k: v for k, v in read(MISSING, {}).items() if isinstance(v, dict) and time.time() - v["at"] < 7 * 86400}
    todo = {x["key"]: x for l in read(os.path.join(L, "lists.json"), []) for x in l["songs"] if not have(x["key"]) and x["key"] not in missing}
    if not todo:
        break
    resting = time.time() < rest_until  # its search, that is: a video with a link still comes
    if x := next((x for k, x in todo.items() if x.get("url") and k not in linked), None):
        linked.add(x["key"])
        r, searched = known(x), False
        if "error" in r:
            continue
    else:
        x = next((x for k, x in todo.items() if not resting or k not in tried), None)
        if not x:
            time.sleep(10)
            continue
        r, searched = ask(x, "--rest" if resting else "--near"), not resting
        tried.add(x["key"])
    if "error" not in r:
        r["file"] = os.path.basename(r["file"])
        write(card(x["key"]), r)
    elif searched and r.get("limited"):
        rests += 1
        rest_until = time.time() + min(900, 150 * rests)
    elif searched:
        rests = 0
        write(MISSING, {**missing, x["key"]: dict(error=r["error"], at=time.time())})
    print(f"{len(todo)} to go |", x["title"][:40], "/", (x.get("artist") or "")[:16], "->", r.get("near") or r.get("error") or "found", "|", (r.get("name") or "")[:60], r.get("sec") or "", "" if searched else "| known copy" if r.get("sure") == 99 else "| resting", flush=True)
    time.sleep(8 if searched else 2)
