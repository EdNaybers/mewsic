"""New in 2.4, the parts without a window: the lines behind the paw, the tone controls (measured on the real element and
through the real engine), a pause in the instant a track starts, the check for a new version, the check-up's list."""
import math, os, struct, sys, tempfile, time
import wintest as W
from wintest import ok, group

R = W.fresh("v24")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import soundkit as K
LIB = os.path.join(R, "music")
K.album(LIB, "Alpha", "First", 3, 5.0, 1991, base=300)
K.album(LIB, "Beta", "Second", 2, 5.0, 1995, base=400)
import gi
gi.require_version("Gst", "1.0"); gi.require_version("Gtk", "4.0")
from gi.repository import GLib, Gst
from mew import core as CORE, lately, tone, update, checkup, loudness, config
c = CORE.Core(); db, s, p = c.db, c.settings, c.player
loop = GLib.MainLoop()


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:600] if extra or not cond else "")


def run(ms):
    GLib.timeout_add(int(ms), loop.quit); loop.run()


def until(cond, limit=15.0, step=30):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < limit:
        run(step)
    return bool(cond())


group("the lines behind the paw")
L = lately.Log(); texts = lambda: [e["text"] for e in L.lines]
for i in range(8):
    L.add(f"line {i}", "ok")
check("the last six are kept, the newest first", texts() == [f"line {i}" for i in (7, 6, 5, 4, 3, 2)] and not L.dot(), texts())
L.add("a problem", "warn"); check("a problem puts the dot on the paw", L.dot())
L.seen(); check("opening the list takes it away", not L.dot())
L.add("Checking...", "busy", key="scan"); n = len(L.lines); L.add("other", "ok"); L.add("Checking 5 of 9", "busy", key="scan")
check("work under way is one line that follows along where it stands", texts()[:2] == ["other", "Checking 5 of 9"] and len(L.lines) == n, texts())
for i in range(7):
    L.add(f"more {i}", "ok")
check("... and is not pushed out by newer ones", L.under_way("scan") and len(L.lines) == 6, texts())
L.add("Checked", "ok", key="scan"); check("the result takes its place, on top", texts()[0] == "Checked" and not L.under_way("scan") and texts().count("Checking 5 of 9") == 0, texts())
L.add("Checked again", "ok", key="scan"); check("a finished line stays when the next one comes", texts()[:2] == ["Checked again", "Checked"])
L.add("Busy", "busy", key="x"); L.over("x"); check("work that ends without a word leaves no line", "Busy" not in texts())
L.add("Yes or no?", "info", [("Yes", lambda: None), ("No", lambda: None)], asks=True)
for i in range(9):
    L.add(f"later {i}", "ok")
check("a question waits until it is answered", "Yes or no?" in texts() and L.dot(), texts())
live = [True]
e = {"actions": [("Undo", lambda: None, lambda: live[0]), ("Always", lambda: None)]}
a = [x[0] for x in L.offers(e)]; live[0] = False
check("a button goes when what it does cannot be done any more", a == ["Undo", "Always"] and [x[0] for x in L.offers(e)] == ["Always"])
check("ages", [lately.age(x) for x in (5, 59, 61, 3599, 7300)] == ["now", "now", "1 min", "59 min", "2 h"])

group("the tone controls: how much louder a setting can make a note")
check("the equalizer is there", tone.there())


def loudest(bands, rate=44100, n=16384):
    """The highest gain in dB the element has with these bands, from its answer to a single click."""
    a, z = (os.path.join(tempfile.gettempdir(), "mewsic-tone-" + x).replace("\\", "/") for x in ("in.wav", "out.raw"))        # (the Windows version has no appsrc)
    d = struct.pack(f"<{n}f", 0.5, *([0.0] * (n - 1)))
    with open(a, "wb") as f:
        f.write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(d), b"WAVE", b"fmt ", 16, 3, 1, rate, rate * 4, 4, 32, b"data", len(d)) + d)
    pipe = Gst.parse_launch(f'filesrc location="{a}" ! wavparse ! equalizer-10bands name=e ! filesink location="{z}"')
    for i, x in enumerate(bands):
        pipe.get_by_name("e").set_property(f"band{i}", float(x))
    pipe.set_state(Gst.State.PLAYING)
    pipe.get_bus().timed_pop_filtered(20 * Gst.SECOND, Gst.MessageType.EOS | Gst.MessageType.ERROR)
    pipe.set_state(Gst.State.NULL)
    out = open(z, "rb").read()
    y = struct.unpack(f"<{len(out) // 4}f", out)
    best = -99.0
    for j in range(64):
        w = 2 * math.pi * 18 * (18000 / 18) ** (j / 63) / rate
        co, s1, s2 = 2 * math.cos(w), 0.0, 0.0
        for v in y:
            s1, s2 = v + co * s1 - s2, s1
        best = max(best, 10 * math.log10(max(1e-12, s1 * s1 + s2 * s2 - co * s1 * s2)) + 6.0206)
    return best


worst = []
for b in [x[1] for x in tone.PRESETS] + [[12] * 10, [12, 0, 0, 0, 0, 0, 0, 0, 0, 12], [-11, 0, 0, 0, -10, 0, 0, 0, 0, 0], [-12, 9, 0, 3, -2, -3, 8, 0, 4, 0], [11, 0, 0, 0, 0, 0, -12, 0, 10, 0], [0, 0, 0, 0, 7, 0, 0, 0, 0, 0]]:
    worst.append((round(tone.boost([float(x) for x in b]) - loudest(b), 2), b))
check("the room kept is never less than what the element really adds (half a dB allowed: a whole one is kept free anyway)", min(w[0] for w in worst) > -0.5, sorted(worst, key=lambda w: w[0])[:3])
check("and seldom much more", max(w[0] for w in worst) < 6.0, sorted(worst, key=lambda w: -w[0])[:2])
check("flat, or only cuts at the top: no room needed", tone.boost([0.0] * 10) == 0 and tone.boost([0.0] * 8 + [-5.0, -6.0]) == 0)
t0 = {"id": 0, "peak": -0.5, "lufs": None, "scan_ver": 0}
check("leveling off: the track is turned down by what the boost needs, and by nothing without one",
      loudness.plan(db, t0, "off", -16, True, "natural", False)["gain_db"] == 0.0 and loudness.plan(db, t0, "off", -16, True, "natural", False, 6.0)["gain_db"] == -5.5)
t1 = {"id": 0, "peak": -0.5, "lufs": -8.0, "scan_ver": 9}
g = [loudness.plan(db, t1, "track", -16.0, True, "natural", False, x)["gain_db"] for x in (0.0, 6.0, 9.0)]
check("leveled down by 8 dB there is room for 6 already, and for 9 it goes a little further", g[0] == g[1] == -8.0 and abs(g[2] + 9.5) < 0.01, g)

group("through the engine")
s.set("leveling_mode", "off"); s.set("volume", 1.0); s.set("library_dirs", [LIB]); c.rescan(quiet=True)
check("the collection is read", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 5 and not c.scanner.running, 60))
A = {r["title"]: r for r in db.albums()}
T = db.album_tracks(A["First"]["id"])
starts = []; p.connect("track-started", lambda _p, plan: starts.append(plan["track"]["title"]))
c.play_tracks(T); check("it plays", until(lambda: p.state == "playing" and p.position() > 0.5))
check("off: no equalizer in the path of the sound", p.eq is None and p.pipe.get_by_name("eq") is None)
del starts[:]; at = p.position(); s.set("tone_bands", [6.0] + [0.0] * 9); s.set("tone_on", True)
check("switched on: it is in the path, and the track goes on where it was", until(lambda: p.state == "playing" and p.position() > at) and p.eq is not None and p.position() < at + 3.0, (at, p.position()))
run(400); check("without counting as a new play", not starts, starts)
s.set("tone_bands", [0.0] * 9 + [4.0]); check("moved: the element follows at once", p.eq.get_property("band9") == 4.0 and p.eq.get_property("band0") == 0.0)
s.set("tone_on", False); check("off again: out of the path", until(lambda: p.state == "playing" and p.eq is None))
c.stop()

group("a pause in the instant a track starts")
bad = []
for k in range(12):
    c.play_tracks(T, start=k % 3); run([0, 1, 5, 20, 60, 120][k % 6]) if k % 6 else None
    if p.state != "paused":
        p.pause()
    run(500)
    if p.state != "paused" or c.current()["t"]["id"] != T[k % 3]["id"]:
        bad.append((k, p.state, p.position()))
    q = p.position(); run(200)
    if abs(p.position() - q) > 0.01:
        bad.append((k, "moves", q, p.position()))
check("twelve times, from at once to an eighth of a second after: paused each time, and it stays put", not bad, bad)
c.toggle(); check("Play goes on from there", until(lambda: p.state == "playing" and p.position() > 0.3), (p.state, p.position()))
c.next(); c.toggle(); run(700); check("Next and then Space at once: the next track, paused", p.state == "paused" and p.position() < 0.4, (p.state, p.position()))
c.stop(); c.toggle(); run(20); c.toggle(); run(600); check("Play and then Pause from a standstill", p.state == "paused", p.state)
c.stop()

group("is there a newer version")
check("versions are compared by their numbers", update.newer("2.4.1", "2.4") and update.newer("v2.10", "2.9.3") and update.newer("3", "2.99") and not any(update.newer(a, "2.4") for a in ("2.4.0", "v2.4", "2.3.9", "", None, "beta")))
check("the address is the one of the releases", update.API == "https://api.github.com/repos/EdNaybers/mewsic/releases/latest", update.API)
asked = []; update.ask = lambda then: asked.append(then)
d = update.Daily(c); d.look(); check("switched off, nothing is asked", s.get("update_check") is False and not asked)
s.set("update_check", True); d.look(); d.look(); check("switched on: asked once a day", len(asked) == 1, len(asked))
said = []; c.connect("notice", lambda _c, t, _k: said.append(t)); c.open_releases = lambda: None
asked[0](None, "no network"); asked[0](config.VERSION, ""); check("no answer, or the same version: not a word", not said, said)
asked[0]("99.1", ""); asked[0]("99.1", ""); check("a newer one is told of, once", len(said) == 1 and said[0].startswith("Mewsic 99.1 is out."), said)

group("the check-up")
db.x("UPDATE albums SET year=NULL, family='Metal' WHERE id=?", (A["Second"]["id"],)); db.x("UPDATE albums SET art_src='folder', family='' WHERE id=?", (A["First"]["id"],))
check("each album with what it lacks", {a["title"]: l for a, l in checkup.gaps(db)} == {"First": ["genre"], "Second": ["cover", "year"]}, [(a["title"], l) for a, l in checkup.gaps(db)])

group("the icons")
icons = {n: open(os.path.join(dp, n), encoding="utf-8").read() for dp, _d, fs in os.walk(config.ART) for n in fs if n.endswith("-symbolic.svg")}
check("all are filled shapes, none is drawn with strokes: newer GTKs fill those, and a ring becomes a disc", len(icons) > 50 and not [n for n, t in icons.items() if "stroke" in t], [n for n, t in icons.items() if "stroke" in t] or len(icons))

group("closing")
c.shutdown()
check("Mewsic closes", True)
W.done()
