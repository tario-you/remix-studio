# /// script
# requires-python = ">=3.10"
# ///
"""fill.py LIBRARY  -> finds and downloads every song of LIBRARY/lists.json that is not there yet, four at a time.
The studio starts it by itself. A site that asks for a rest gets one, while the others are asked.
LIBRARY/src/KEY.json says what was found; LIBRARY/missing.json names what no site had, which is looked for again after a week."""

import fcntl, json, os, subprocess, sys, threading, time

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
tried = set()  # asked of the other sites while Bilibili's search rests
linked = set()  # songs whose known copy was tried
busy = set()
lock_ = threading.Lock()


def one():
    """Takes the next song and looks for it. False when there is none left, None when all wait for the rest to end."""
    global rest_until, rests
    with lock_:
        missing = {k: v for k, v in read(MISSING, {}).items() if isinstance(v, dict) and time.time() - v["at"] < 7 * 86400}
        todo = {x["key"]: x for l in read(os.path.join(L, "lists.json"), []) for x in l["songs"] if not have(x["key"]) and x["key"] not in missing}
        if not todo:
            return False
        resting = time.time() < rest_until  # its search, that is: a video with a link still comes
        free = [x for k, x in todo.items() if k not in busy]
        x = link = next((x for x in free if x.get("url") and x["key"] not in linked), None)
        x = x or next((x for x in free if not resting or x["key"] not in tried), None)
        if not x:
            return None
        k = x["key"]
        busy.add(k)
        (linked if link else tried).add(k)
    r = known(x) if link else ask(x, "--rest" if resting else "--near")
    searched = not link and not resting
    with lock_:
        busy.discard(k)
        if "error" not in r:
            r["file"] = os.path.basename(r["file"])
            write(card(k), r)
        elif searched and r.get("limited"):
            if time.time() >= rest_until:
                rests += 1
                rest_until = time.time() + min(900, 150 * rests)
        elif searched:
            rests = 0
            write(MISSING, {**{k: v for k, v in read(MISSING, {}).items() if isinstance(v, dict)}, k: dict(error=r["error"], at=time.time())})
    print(f"{len(todo)} to go |", x["title"][:40], "/", (x.get("artist") or "")[:16].replace("\n", " "), "->", r.get("near") or r.get("error") or "found", "|", (r.get("name") or "")[:60], r.get("sec") or "", "| known copy" if link else "| resting" if resting else "", flush=True)
    return True


def seat():
    while (r := one()) is not False:
        time.sleep(1 if r else 10)


T = [threading.Thread(target=seat) for _ in range(4)]
for t in T:
    t.start()
for t in T:
    t.join()
