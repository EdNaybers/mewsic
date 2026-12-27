"""Playing, with the real engine (the sound goes nowhere). Removing the track that Repeat one is repeating (playing,
paused, the only one, and after its repeat was handed to the sound engine), a queue of files that are not there,
Shuffle and lists of whole albums, switching the output (playing and paused), a gain plan that changes while its track
plays, an output that does not take the sound, measuring that stays off, files that are away while it runs, the ends
of tracks measured before 2.1.1, a restore left half done, and settings that are gone for good."""
import json, os, shutil, struct, subprocess, sys, time, zlib
import wintest as W
from wintest import ok, group

R = W.fresh("queue")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import soundkit as K
LIB = os.path.join(R, "music")
A = K.album(LIB, "Alpha", "First", 3, 5.0, 2001)
B = K.album(LIB, "Beta", "Second", 3, 5.0, 2002, base=500)
C_ = K.album(LIB, "Gamma", "Third", 3, 5.0, 2003, base=700)
os.makedirs(os.path.join(LIB, "Delta", "Quiet Ends"))
for i in (1, 2):                # loud, then a long quiet passage to the end: the lift has work to do, right up to the last sample
    w = os.path.join(LIB, "Delta", "Quiet Ends", f"{i:02} Fade {i}.wav"); K.wav(w, 14.3 + i * 0.07)
    K.tag(w, title=f"Fade {i}", artist="Delta", album="Quiet Ends", track=i, year=2004, genre="Ambient")
import gi
gi.require_version("Gst", "1.0"); gi.require_version("GstController", "1.0")
from gi.repository import GLib, Gst
from mew import core as CORE, loudness as L, plat
c = CORE.Core(); db, s, p = c.db, c.settings, c.player
loop = GLib.MainLoop()
SEC = Gst.SECOND


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:700] if extra or not cond else "")


def run(ms):
    GLib.timeout_add(int(ms), loop.quit); loop.run()


def until(cond, limit=15.0, step=40):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < limit:
        run(step)
    return bool(cond())


notes, started = [], []
c.connect("notice", lambda _c, text, kind: notes.append((kind, text)))
c.connect("track", lambda _c, it: started.append(it["t"]["title"] if it else None))
measured = []
real_measure = L.measure


def counting(path, stop=None, nice=True):
    measured.append(path); return real_measure(path, stop, nice)


L.measure = counting
s.set("leveling_mode", "track"); s.set("leveling_target", -14.0); s.set("dynamics", "natural"); s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off")
s.set("library_dirs", [LIB]); c.rescan(quiet=True)
group("the collection")
check("it is read and measured", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 11 and not db.loudness_left(L.SCAN_VER) and not c.loud.running, 120),
      f"{db.val('SELECT COUNT(*) FROM tracks')} tracks, {db.loudness_left(L.SCAN_VER)} to measure")
check("each file was measured once, and its profile reaches its end", len(measured) == 11 == len(set(measured)) and db.val("SELECT COUNT(*) FROM tracks WHERE scan_ver=?", (L.FULL_VER,)) == 11, sorted(os.path.basename(x) for x in measured))


def tracks(album):
    return db.album_tracks(db.q1("SELECT id FROM albums WHERE title=?", (album,))["id"])


TA, TB, TC, TD = tracks("First"), tracks("Second"), tracks("Third"), tracks("Quiet Ends")
plays = lambda t: db.val("SELECT play_count FROM tracks WHERE id=?", (t["id"],)) or 0
qid = lambda t: next(i["qid"] for i in c.items if i["t"]["id"] == t["id"])
now = lambda: c.current()["t"]["title"] if c.current() else None
titles = lambda: [i["t"]["title"] for i in c.items]
playing = lambda title: now() == title and p.state == "playing" and p.position() > 0.15


def part(title, fn):
    """One group of checks. An exception in it is a failure of that group, and the groups after it still run."""
    group(title)
    try:
        fn()
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok(False, title, f"stopped by {type(e).__name__}: {e}")
    try:
        s.set("repeat", "off"); s.set("shuffle", False)
        p.exclusive, p.output_lost = False, False
        os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
    except Exception:
        pass


def repeat_one():
    s.set("repeat", "one"); c.play_tracks(TA); until(lambda: playing("First 1"))
    c.remove([qid(TA[0])]); until(lambda: playing("First 2"), 8)
    check("Repeat one: taking the playing track out of the queue moves on to the next one (2.1 went on playing the one that was taken out)",
          playing("First 2") and titles() == ["First 2", "First 3"], f"playing {now()}, state {p.state}, queue {titles()}")
    c.play_tracks(TA); until(lambda: playing("First 1") and p.position() > 0.6)
    c.toggle(); until(lambda: p.state == "paused", 5); n0 = len(started)
    c.remove([qid(TA[0])]); run(500)
    check("... while paused: playback stops, nothing stays on as 'playing', and the rest of the queue is there",
          p.state == "stopped" and c.current() is None and p.current is None and started[n0:] == [None] and titles() == ["First 2", "First 3"], f"state {p.state}, current {now()}, queue {titles()}, announced {started[n0:]}")
    c.play_tracks(TA[:1]); until(lambda: playing("First 1") and p.position() > 0.6); n0 = len(started)
    c.remove([qid(TA[0])]); run(500)
    check("... the only track of the queue: playback stops, and the queue is empty",
          p.state == "stopped" and c.current() is None and p.current is None and started[n0:] == [None] and not c.items, f"state {p.state}, current {now()}, queue {titles()}, announced {started[n0:]}")


def last_moment():
    """About two seconds before a track ends, the next one is given to the sound engine so that the change has no gap.
    Taking a track out of the queue after that must still keep it from playing."""
    s.set("repeat", "one"); c.play_tracks(TA); until(lambda: playing("First 1"))
    handed = until(lambda: bool(p._handed), 8, step=20); at, n0 = p.position(), len(started)
    c.remove([qid(TA[0])]); until(lambda: playing("First 2"), 8); run(2500)
    check("Repeat one, the repeat already given to the sound engine, and the track is taken out of the queue: the next one plays, the repeat does not",
          handed and playing("First 2") and started[n0:] == ["First 2"] and titles() == ["First 2", "First 3"], f"given over: {handed} at {at:.2f} s; now {now()} {p.state}, announced {started[n0:]}")
    s.set("repeat", "off"); c.play_tracks(TA); until(lambda: playing("First 1"))
    handed = until(lambda: bool(p._handed), 8, step=20); at, n0 = p.position(), len(started)
    given = [x["track"]["title"] for x in p.committed()]
    c.remove([qid(TA[1])]); until(lambda: now() == "First 3" and p.state == "playing" and p.position() > 0.4, 10)
    check("the next track, already given to the sound engine, is taken out of the queue: it does not play, the one after it does",
          handed and given == ["First 2"] and playing("First 3") and started[n0:] == ["First 3"] and (p.current or {}).get("track", {}).get("title") == "First 3" and titles() == ["First 1", "First 3"],
          f"given over: {given} at {at:.2f} s; now {now()} {p.state}, announced {started[n0:]}, the engine plays {(p.current or {}).get('track', {}).get('title')}")


def missing_files():
    c.play_tracks(TA); until(lambda: playing("First 1"))
    for t in TB:
        os.rename(t["path"], t["path"] + ".away")
    n0 = len(notes); c.play_tracks(TB); until(lambda: p.state == "stopped", 8); run(200)
    said = [x[1] for x in notes[n0:]]
    check("a queue of nothing but missing files: playback stops, nothing stale stays on as 'playing', and one notice says how many are missing",
          p.state == "stopped" and c.current() is None and started[-1] is None and any("3 files in a row are missing" in x for x in said), f"state {p.state}, current {now()}, said: {said[-1:]}")
    n0 = len(notes); c.toggle(); run(300)
    check("... Play pressed again tries again and says so again, it does not go silent", bool(notes[n0:]) and "files in a row are missing" in notes[-1][1], notes[n0:][-1:])
    os.rename(TB[1]["path"] + ".away", TB[1]["path"])
    s.set("repeat", "one"); c.play_tracks(TB); until(lambda: playing("Second 2"), 8)
    check("Repeat one on a file that is missing goes on to the next track instead of trying the same file again", playing("Second 2"), f"{now()} {p.state}")
    s.set("repeat", "off")
    for t in (TB[0], TB[2]):
        os.rename(t["path"] + ".away", t["path"])


def whole_albums():
    whole = TA + TB + TC
    in_order = lambda: c.order == [i["qid"] for i in c.items]
    s.set("shuffle", True); c.play_tracks(whole, source="smart:random_albums"); run(200)
    check("Random albums played with Shuffle on: Shuffle goes off and the albums stay whole (2.1 shuffled their tracks)", s.get("shuffle") is False and in_order() and now() == "First 1", f"shuffle {s.get('shuffle')}")
    pid = db.create_playlist("Fresh ones", kind="smart", rule={"kind": "newest_albums", "n": 2})
    s.set("shuffle", True); c.play_tracks(TB + TC, start=4, source=f"pl:{pid}"); run(200)
    check("the same for an auto playlist of whole albums, started from a row in its middle", s.get("shuffle") is False and in_order() and now() == "Third 2")
    s.set("shuffle", True); c.play_tracks(whole, source="smart:random"); run(200)
    check("a list of single tracks keeps Shuffle", s.get("shuffle") is True and not in_order())
    mine = db.create_playlist("Mine"); db.set_playlist_items(mine, [t["id"] for t in whole])
    c.play_tracks(whole, source=f"pl:{mine}"); run(200)
    check("... and so does a playlist of the user's own", s.get("shuffle") is True)
    # an album of two discs (the test's files carry no disc number, so it is set in the index), in a list that has its own theme
    was = db.q("SELECT id, discno, trackno FROM tracks WHERE album='Second'")
    for title, disc, no in (("Second 1", 2, 1), ("Second 2", 1, 1), ("Second 3", 1, 2)):
        db.x("UPDATE tracks SET discno=?, trackno=? WHERE title=?", (disc, no, title))
    two = tracks("Second")
    s.set("playlist_themes", {f"pl:{pid}": "study"})
    s.set("shuffle", True); c.play_tracks(two + TC, start=1, source=f"pl:{pid}"); run(200)
    check("an album of two discs in such a list plays disc by disc, and the list is still the one that is playing (its own theme goes by that)",
          [t["title"] for t in two] == ["Second 2", "Second 3", "Second 1"] and s.get("shuffle") is False and in_order() and now() == "Second 3" and c.playing_from() == f"pl:{pid}",
          f"{[t['title'] for t in two]}, shuffle {s.get('shuffle')}, now {now()}, playing from {c.playing_from()!r}")
    for r in was:
        db.x("UPDATE tracks SET discno=?, trackno=? WHERE id=?", (r["discno"], r["trackno"], r["id"]))
    s.set("playlist_themes", {}); s.set("shuffle", False)


def output_switch():
    c.play_tracks(TC); until(lambda: playing("Third 1") and p.position() > 1.2)
    before, n_started, pos0 = plays(TC[0]), len(started), p.position()
    c.set_output("device", "another-output"); until(lambda: p.state == "playing" and p.position() > pos0 + 0.3, 8)
    check("switching the sound output goes on at the same spot of the same track", playing("Third 1") and pos0 < p.position() < pos0 + 3.5, f"{now()} at {p.position():.2f} s (was {pos0:.2f} s)")
    check("... and is not counted as a play, nor announced as a new track (2.1 counted one)", plays(TC[0]) == before and len(started) == n_started, f"plays {before} -> {plays(TC[0])}, announcements {started[n_started:]}")
    until(lambda: now() == "Third 2", 12)
    check("... the play is counted once, when the track has been heard", plays(TC[0]) == before + 1 and now() == "Third 2", f"{before} -> {plays(TC[0])}, now {now()}")
    c.play_tracks(TC); until(lambda: playing("Third 1") and p.position() > 1.0)
    c.toggle(); until(lambda: p.state == "paused", 5); run(200)
    before, n_started, pos0, seen = plays(TC[0]), len(started), p.position(), []
    for dev in ("a-third-output", "another-output", "a-third-output"):
        c.set_output("device", dev); run(900); seen.append((p.state, now(), round(p.position() - pos0, 2)))
    check("paused, and the output switched three times: still paused at the same spot of the same track, nothing counted, nothing announced (2.1 counted a play each time)",
          all(x[0] == "paused" and x[1] == "Third 1" and abs(x[2]) < 0.25 for x in seen) and plays(TC[0]) == before and len(started) == n_started, f"at {pos0:.2f} s; after each switch {seen}; plays {before} -> {plays(TC[0])}")
    c.toggle(); went_on = until(lambda: playing("Third 1") and pos0 + 0.3 < p.position() < pos0 + 3.0, 8)
    until(lambda: now() == "Third 2", 12)
    check("... Play goes on from there, and the play is counted once", went_on and plays(TC[0]) == before + 1 and now() == "Third 2", f"went on: {went_on}; plays {before} -> {plays(TC[0])}, now {now()}")
    c.set_output("auto", "")


def set_at(seconds):
    v = p.cs.control_source_get_value(int(seconds * SEC))
    return v[1] if isinstance(v, tuple) else v


lin = lambda db_: 10 ** (db_ / 20)


def changing_plan():
    c.play_tracks(TD); until(lambda: playing("Fade 1") and p.position() > 2.2)
    g_old = p.current["gain_db"]
    s.set("leveling_target", -20.0); run(100)
    g_new = p.current["gain_db"]
    run(1500)
    check("a new leveling target while a track plays: after the short ramp, the part already played has the new level too (in 2.1 a rewind brought the old level back)",
          abs(g_new - (g_old - 6.0)) < 0.05 and abs(set_at(0.5) - lin(g_new)) < 1e-4 and abs(p.gain_at(0.5) - lin(g_new)) < 1e-4 and abs(set_at(p.position() + 2) - lin(g_new)) < 1e-4,
          f"gain {g_old:+.2f} -> {g_new:+.2f} dB; at 0.5 s x{set_at(0.5):.4f} (new x{lin(g_new):.4f}, old x{lin(g_old):.4f})")
    s.set("leveling_target", -14.0); p.seek(0.5); run(100)
    check("... and a jump back during the ramp gets the new level at once", abs(set_at(0.6) - lin(g_old)) < 1e-4 and abs(set_at(5.0) - lin(g_old)) < 1e-4, f"x{set_at(0.6):.4f}, wanted x{lin(g_old):.4f}")


def as_21(tid):
    r = db.loudness_blobs(tid); raw = zlib.decompress(r["prof"]); n = struct.unpack_from("<I", raw, 0)[0]
    db.set_loudness(tid, r["lufs"], r["peak"], r["lra"], r["hist"], zlib.compress(struct.pack("<I", n - 1) + raw[4:4 + n - 1] + raw[4 + n:4 + 2 * n - 1], 6), L.SCAN_VER)


def old_ends():
    full = {t["id"]: db.loudness_blobs(t["id"])["prof"] for t in TD}
    c.stop(); run(200)
    for t in TD:
        as_21(t["id"])
    s.set("leveling_target", -5.0); s.set("dynamics", "gentle")
    plan = lambda t: L.plan(db, db.track(t["id"]), "track", -5.0, True, "gentle", False)
    guarded = plan(TD[0])
    ver = lambda t: db.val("SELECT scan_ver FROM tracks WHERE id=?", (t["id"],))
    n_meas = len(measured)
    c.play_tracks(TD); until(lambda: playing("Fade 1") and ver(TD[0]) == L.FULL_VER and ver(TD[1]) == L.FULL_VER and not (p.current or {}).get("open_end", True), 10); run(300)
    exact = plan(TD[0])
    end = TD[0]["duration"] - 0.05
    cap = L.CEILING - (db.track(TD[0]["id"])["peak"] + guarded["gain_db"])          # what the track's loudest moment would allow
    check("a track measured by 2.1 is first planned with its end guarded: no more lift there than its loudest moment would allow",
          guarded["open_end"] and K.lift_at(guarded, end) <= cap + 0.01 < K.lift_at(exact, end) - 2, f"{K.lift_at(guarded, end):.2f} dB at its end (the cap: {cap:.2f} dB); with the end known {K.lift_at(exact, end):.2f} dB")
    check("... its last moments are looked at as it starts (a twentieth of a second of work, not a new measurement) and the plan is made exact while it plays",
          ver(TD[0]) == L.FULL_VER and len(measured) == n_meas and not exact["open_end"] and p.current["lift"] == exact["lift"] and K.lift_at(exact, end) > 7.0
          and L.unpack_prof(db.loudness_blobs(TD[0]["id"])["prof"])[0] == L.unpack_prof(full[TD[0]["id"]])[0],
          f"version {ver(TD[0])}, lift at its end {K.lift_at(p.current, end):.2f} dB, measured anew: {measured[n_meas:]}")
    check("... and so is the next track's, before its turn comes", ver(TD[1]) == L.FULL_VER and [x.get("open_end") for x in p.waiting()] == [False], f"version {ver(TD[1])}, waiting {[x.get('open_end') for x in p.waiting()]}")
    until(lambda: playing("Fade 2"), 25)
    check("the next track then plays with its exact plan", playing("Fade 2") and not p.current.get("open_end") and p.current["lift"] == plan(TD[1])["lift"])
    s.set("dynamics", "natural"); s.set("leveling_target", -14.0)


def refusing_output():
    c.play_tracks(TA); until(lambda: playing("First 1"))
    cur, n0 = c.cur, len(notes)
    p.exclusive, p.output_lost = True, True
    c._on_error(p, "Device or resource busy", p.current); run(300)
    check("exclusive output that is busy or unplugged: the queue stays where it is (2.1 went through four tracks as if their files were broken)",
          c.cur == cur and notes[-1][1].startswith("Nothing can play right now") and "Exclusive" in notes[-1][1] and len(notes) == n0 + 1, notes[-1])
    p.exclusive, p.output_lost = False, False
    if plat.WIN or not Gst.ElementFactory.find("alsasink"):
        print("(the part with a real sound card that is not there needs ALSA: left out here)")
        return
    del os.environ["MEWSIC_TEST_SINK"]
    n0, n_started = len(notes), len(started)
    c.set_output("exclusive", "hw:CARD=NoSuchCard", "No Such Card"); until(lambda: p.state == "stopped" and len(notes) > n0, 10); run(300)
    check("... the same with a real sound card that is not there", c.cur == cur and p.state == "stopped" and any(x[1].startswith("Nothing can play right now") for x in notes[n0:]) and len(started) == n_started
          and not any(x[1].startswith("Could not play") for x in notes[n0:]), [x[1][:90] for x in notes[n0:]])
    for k in range(3):
        n1 = len(notes); c.toggle(); until(lambda: len(notes) > n1, 8); run(200)       # Play pressed again, and again
    still = (p.state, now(), c.cur == cur)
    os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
    c.set_output("auto", ""); run(200)
    c.toggle(); until(lambda: playing("First 1"), 8)
    check("... Play pressed three more times fails the same way, nothing hangs or falls over (2.1 fell over here), and with a working output the same track plays",
          still == ("stopped", "First 1", True) and playing("First 1"), f"{still}, then {p.state} {now()} at {p.position():.1f} s; pipelines left behind: {len(p._left)}")


def off_is_off():
    c.stop(); run(200)
    s.set("leveling_mode", "off"); run(300)
    db.x("UPDATE tracks SET scan_ver=0, lufs=NULL, peak=NULL, prof=NULL, hist=NULL WHERE album='First'")
    n_meas = len(measured)
    s.set("loudness_workers", 2); run(1500)
    check("leveling off: changing the number of measuring workers starts no measuring (2.1 began to measure)", len(measured) == n_meas and not c.loud.running and db.loudness_left(L.SCAN_VER) == 3, f"measured: {[os.path.basename(x) for x in measured[n_meas:]]}")
    s.set("leveling_mode", "track"); s.set("leveling_mode", "off"); run(1500)
    left = db.loudness_left(L.SCAN_VER)
    run(1200)
    check("leveling switched on and off again at once: nothing goes on measuring afterwards", not c.loud.running and db.loudness_left(L.SCAN_VER) == left, f"{left} left, then {db.loudness_left(L.SCAN_VER)}")
    s.set("loudness_workers", 0)


def away_files():
    db.x("UPDATE tracks SET scan_ver=0, lufs=NULL, peak=NULL, prof=NULL, hist=NULL WHERE album IN ('First', 'Second')")
    for t in TB:
        os.rename(t["path"], t["path"] + ".away")
    n0 = len(notes); idle = []
    c.connect("loudness-idle", lambda _c, n: idle.append(n))
    s.set("leveling_mode", "track")
    until(lambda: idle and not c.loud.running, 60); run(300)
    check("files that are not there while measuring runs stay unmeasured (2.1 filed them as unreadable for good), and it is said once",
          db.val("SELECT COUNT(*) FROM tracks WHERE album='Second' AND scan_ver=0") == 3 and db.val("SELECT COUNT(*) FROM tracks WHERE album='First' AND scan_ver=?", (L.FULL_VER,)) == 3
          and idle == [3] and sum("could not be measured for leveling" in x[1] for x in notes[n0:]) == 1, f"idle {idle}; said {[x[1][:70] for x in notes[n0:]]}")
    for t in TB:
        os.rename(t["path"] + ".away", t["path"])
    c.rescan(quiet=True)
    check("... and they are measured once they are back", until(lambda: db.loudness_left(L.SCAN_VER) == 0 and not c.loud.running, 60) and db.val("SELECT COUNT(*) FROM tracks WHERE lufs IS NOT NULL") == 11)
    check("the index knows the music folders too", db.meta("library_dirs") == [LIB])


part("Repeat one, and the repeated track is taken out of the queue", repeat_one)
part("taken out of the queue at the last moment", last_moment)
part("files that are not there", missing_files)
part("Shuffle and lists made of whole albums", whole_albums)
part("switching the output while a track plays", output_switch)
part("a gain plan that changes while its track plays", changing_plan)
part("the ends of tracks measured before 2.1.1", old_ends)
part("an output that does not take the sound", refusing_output)
part("measuring stays off while leveling is off", off_is_off)
part("files that are away while measuring runs", away_files)
c.shutdown()

SUB = r'''
import json, os, sys, time
sys.path.insert(0, os.environ["MEWSIC_TEST_CODE"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib
from mew import core as CORE
c = CORE.Core(); loop = GLib.MainLoop()
out = {"recovered": c.settings.recovered, "dirs": c.settings.get("library_dirs"), "note": c.settings_note, "before": c.db.val("SELECT COUNT(*) FROM tracks"), "said": []}
c.connect("notice", lambda _c, text, kind: out["said"].append(text))
c.rescan(quiet=True)
t = time.time()
while time.time() - t < 4 or c.scanner.running:
    GLib.timeout_add(100, loop.quit); loop.run()
out.update(after=c.db.val("SELECT COUNT(*) FROM tracks"), lists=c.db.val("SELECT COUNT(*) FROM playlist_items"), file=json.load(open(c.settings.path, encoding="utf-8")).get("library_dirs"))
c.shutdown()
with open(os.environ["MEWSIC_TEST_OUT"], "w", encoding="utf-8") as f:
    json.dump(out, f)
os._exit(0)
'''


def lost(tag, keep_note):
    d = os.path.join(R, tag); shutil.copytree(os.path.join(R, "data"), d, ignore=shutil.ignore_patterns("thumbs", "session.json", "position.json"))
    open(os.path.join(d, "settings.json"), "w").write("null"); open(os.path.join(d, "settings.json.bak"), "w").write("{{{")
    if not keep_note:
        import sqlite3
        con = sqlite3.connect(os.path.join(d, "library.db")); con.execute("DELETE FROM meta WHERE key='library_dirs'"); con.commit(); con.close()
    script, result = os.path.join(R, tag + ".py"), os.path.join(R, tag + ".json")
    open(script, "w", encoding="utf-8").write(SUB)
    r = subprocess.run(plat.helper_command(script), env=dict(os.environ, MEWSIC_DATA=d, MEWSIC_TEST_CODE=W.CODE, MEWSIC_TEST_OUT=result), capture_output=True, text=True, timeout=180)
    try:
        return json.load(open(result, encoding="utf-8"))
    except (OSError, ValueError):
        return {"error": (r.stdout + r.stderr)[-600:]}


def settings_gone():
    o = lost("lost1", True)
    check("settings file and its copy both unreadable: Mewsic starts, says so, and has the music folders back from the index",
          o.get("recovered") == "lost" and o.get("dirs") == [LIB] and "are in place again" in (o.get("note") or "") and o.get("file") == [LIB], o)
    check("... the library check then finds everything where it was: no track and no playlist entry is dropped", o.get("before") == 11 == o.get("after") and o.get("lists") == 9, {k: o.get(k) for k in ("before", "after", "lists")})
    o = lost("lost2", False)
    check("... and without that note in the index (an index 2.1.1 has never opened): no folder is guessed, the user is asked, and the library is left as it is",
          o.get("recovered") == "lost" and o.get("dirs") == [] and "add them again in Settings" in (o.get("note") or "") and o.get("before") == 11 == o.get("after") and o.get("lists") == 9, o)


def half_restored():
    """A restore that is neither done nor undone when Mewsic starts: nothing may be opened, least of all a new, empty index."""
    from mew import backup
    d = os.path.join(R, "limbo"); shutil.copytree(os.path.join(R, "data"), d, ignore=shutil.ignore_patterns("thumbs", "session.json", "position.json"))
    for f in os.listdir(d):
        if f.startswith("library.db"):
            os.remove(os.path.join(d, f))               # the index was moved away by the restore and is not where that left it either
    json.dump({"phase": "swapping", "aside": "2026-01-01_000000", "files": ["library.db"], "staged": ["library.db"], "note": {}, "had": ["library.db"]}, open(os.path.join(d, backup.STATE), "w"))
    script, result = os.path.join(R, "limbo.py"), os.path.join(R, "limbo.json")
    open(script, "w", encoding="utf-8").write(SUB.replace("c = CORE.Core(); loop = GLib.MainLoop()", """try:
    c = CORE.Core()
except Exception as e:
    with open(os.environ["MEWSIC_TEST_OUT"], "w", encoding="utf-8") as f:
        json.dump({"stopped": type(e).__name__, "said": str(e)}, f)
    os._exit(0)
loop = GLib.MainLoop()"""))
    subprocess.run(plat.helper_command(script), env=dict(os.environ, MEWSIC_DATA=d, MEWSIC_TEST_CODE=W.CODE, MEWSIC_TEST_OUT=result), capture_output=True, text=True, timeout=180)
    try:
        o = json.load(open(result, encoding="utf-8"))
    except (OSError, ValueError) as e:
        o = {"error": str(e)}
    check("a restore that could neither be finished nor undone: Mewsic does not open the library, and no empty index is made in its place",
          o.get("stopped") == "Unfinished" and "could not be put back" in (o.get("said") or "") and not os.path.exists(os.path.join(d, "library.db")) and os.path.exists(os.path.join(d, backup.STATE)), o)


group("a restore left half done")
try:
    half_restored()
except Exception as e:
    import traceback
    traceback.print_exc()
    ok(False, "a restore left half done", f"stopped by {type(e).__name__}: {e}")

group("the settings are gone for good")
try:
    settings_gone()
except Exception as e:
    import traceback
    traceback.print_exc()
    ok(False, "the settings are gone for good", f"stopped by {type(e).__name__}: {e}")
W.done()
