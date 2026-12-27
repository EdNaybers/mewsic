"""Random playing at speed, with the real engine and no window: albums of tracks a few seconds long, so that most of the
time one track is being handed over to the next, and every few hundredths of a second something is asked of the engine
(another album, Next, a jump, pause, leveling, Repeat, Shuffle, volume). GStreamer can lock up for good when a track is
stopped in the wrong moment of such a hand-over; Mewsic used to stand still with it. Each run is its own process, with
a clock: one that stands still is ended and says where it stood."""
import json, os, random, subprocess, sys, time
import wintest as W
from wintest import ok, group
from mew import plat

ME = os.path.abspath(__file__)
LIMIT = 150                      # seconds a run may take (it needs about thirty)

if len(sys.argv) > 1 and sys.argv[1] == "--run":            # ---- one run
    import faulthandler
    seed, n, root, music = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4], sys.argv[5]
    faulthandler.dump_traceback_later(LIMIT, exit=True)     # still going then: where every thread is, and out
    os.environ["MEWSIC_DATA"] = os.path.join(root, "data"); os.makedirs(os.environ["MEWSIC_DATA"], exist_ok=True)
    os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
    import gi
    gi.require_version("Gst", "1.0")
    from gi.repository import GLib
    from mew import core as CORE
    c = CORE.Core(); p, s, db = c.player, c.settings, c.db
    loop = GLib.MainLoop()

    def run(ms):
        GLib.timeout_add(int(ms), loop.quit); loop.run()

    for k, v in (("leveling_mode", "off"), ("repeat", "off"), ("shuffle", False), ("endless", "off"), ("library_dirs", [music])):
        s.set(k, v)
    c.rescan(quiet=True)
    t = time.time()
    while (db.val("SELECT COUNT(*) FROM tracks") < 18 or c.scanner.running) and time.time() - t < 60:
        run(50)
    albums = [r["id"] for r in db.q("SELECT id FROM albums")]
    R, done, errors = random.Random(seed), {}, []
    c.connect("notice", lambda _c, text, kind: kind == "warn" and errors.append(text[:80]))

    def play(): c.play_tracks(db.album_tracks(R.choice(albums)) + db.album_tracks(R.choice(albums)))
    def nxt(): c.next()
    def lev(): s.set("leveling_mode", R.choice(("off", "auto", "track")))
    def rep(): s.set("repeat", R.choice(("off", "one", "all"))); c.refresh_upcoming()
    def pause(): c.toggle()
    def jump():
        if p.state in ("playing", "paused"):
            p.seek(R.random() * max(0.1, p.duration()))
    def shuf(): c.set_shuffle(R.random() < 0.5)
    def vol(): s.set("volume", round(R.random(), 2))
    def idle(): pass

    acts = [(play, 12), (nxt, 8), (lev, 5), (rep, 4), (pause, 4), (jump, 4), (shuf, 2), (vol, 2), (idle, 30)]
    play()
    for i in range(n):
        f = R.choices([a for a, _ in acts], [w for _, w in acts])[0]
        done[f.__name__] = done.get(f.__name__, 0) + 1
        f(); run(R.choice((1, 5, 20, 60, 120, 300)))
    # and after all that it still plays
    c.set_shuffle(False); s.set("repeat", "off"); c.play_tracks(db.album_tracks(albums[0]))
    t = time.time()
    while not (p.state == "playing" and p.position() > 0.2) and time.time() - t < 10:
        run(40)
    out = {"done": n, "plays": p.state == "playing" and p.position() > 0.2, "left": len(getattr(p, "_left", [])), "acts": done, "said": errors[-3:]}
    faulthandler.cancel_dump_traceback_later()
    print("RUN " + json.dumps(out), flush=True)
    c.shutdown()
    sys.stdout.flush()
    os._exit(0)

import soundkit as K

R = W.fresh("stress")
MUSIC = os.path.join(R, "music")
rnd = random.Random(7)
for a in range(6):
    for i in range(1, 4):
        K.tone(os.path.join(MUSIC, f"Band {a}", f"Album {a}", f"{i:02} Song.wav"), rnd.choice((1.2, 2.0, 2.6, 3.4)), 300 + 50 * i + 10 * a, rate=rnd.choice((22050, 44100, 48000)),
               title=f"S{a}-{i}", artist=f"Band {a}", album=f"Album {a}", track=i)

group("random playing at speed")
SEEDS, N = (101, 103, 105, 106), 300
kids = []
for seed in SEEDS:               # one after the other: each has the computer to itself, as a person at the keys would
    d = os.path.join(R, f"run-{seed}"); os.makedirs(d)
    t0 = time.time()
    try:
        r = subprocess.run(plat.helper_command(ME) + ["--run", str(seed), str(N), d, MUSIC], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=LIMIT + 60)
        line = next((l for l in reversed(r.stdout.splitlines()) if l.startswith("RUN ")), "")
        res = json.loads(line[4:]) if line else {}
        res.update(exit=r.returncode, took=round(time.time() - t0),
                   where=" < ".join(l.strip().split(" in ")[-1] for l in r.stderr.splitlines() if l.strip().startswith("File ") and "mew" in l)[:300] if not line else "",
                   err=" | ".join(l for l in r.stderr.splitlines() if "ERROR" in l or "assert" in l.lower())[:300])
    except subprocess.TimeoutExpired:
        res = {"exit": "no end", "took": round(time.time() - t0)}
    kids.append((seed, res))
    print(f"seed {seed}: {res}", flush=True)
ended = [s for s, r in kids if r.get("done") == N and r.get("exit") == 0]
stood = [(s, r.get("where") or r.get("exit")) for s, r in kids if r.get("done") != N and r.get("exit") in (1, "no end")]
fell = [(s, r.get("exit"), r.get("err")) for s, r in kids if r.get("done") != N and r.get("exit") not in (1, "no end")]
left = sum(r.get("left") or 0 for _s, r in kids)
ok(not stood, f"{len(SEEDS)} runs of {N} quick actions: none stands still (2.1 and every version before it could, for good: the window froze and Mewsic had to be ended by hand)", str(stood)[:600] if stood else "")
ok(not fell, "... and none falls over", str(fell)[:600] if fell else "")
fine = len(ended) == len(SEEDS) and all(r.get("plays") for _s, r in kids)
ok(fine, "... and after each of them, an album started the ordinary way plays", "" if fine else str([(s, r.get("plays"), r.get("said")) for s, r in kids])[:600])
print(f"tear-downs that did not come back within their two seconds and were left behind, in all {len(SEEDS)} runs: {left}", flush=True)
W.done()
