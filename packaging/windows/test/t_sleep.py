"""The sleep timer, with the real engine (the sound goes nowhere): the music stops by itself after the track that is
playing, after its album, or after a set time. It stops there with Repeat or Keep going on as well, the track after it
does not sound, Play goes on from there, and the timed kind turns the music down first and keeps the place."""
import os, sys, time
import wintest as W
from wintest import ok, group

R = W.fresh("sleep")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import soundkit as K
LIB = os.path.join(R, "music")
LEN = 4.0
K.album(LIB, "Alpha", "First", 3, LEN, 2001)
K.album(LIB, "Beta", "Second", 3, LEN, 2002, base=500)
K.album(LIB, "Gamma", "Third", 2, LEN, 2003, base=700)
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst
from mew import core as CORE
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


notes, shown, sounded, sleeps = [], [], [], []
c.connect("notice", lambda _c, text, kind: notes.append(text))
c.connect("track", lambda _c, it: shown.append(it["t"]["title"] if it else None))        # what the window is told is current
p.connect("track-started", lambda _p, plan: sounded.append(plan["track"]["title"]))      # what really began to sound
c.connect("sleep", lambda _c: sleeps.append(dict(c.sleep) if c.sleep else None))
s.set("leveling_mode", "off"); s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off"); s.set("volume", 1.0)
s.set("library_dirs", [LIB]); c.rescan(quiet=True)
group("the collection")
check("it is read", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 8 and not c.scanner.running, 60), db.val("SELECT COUNT(*) FROM tracks"))


def tracks(album):
    return db.album_tracks(db.q1("SELECT id FROM albums WHERE title=?", (album,))["id"])


TA, TB, TC = tracks("First"), tracks("Second"), tracks("Third")
plays = lambda t: db.val("SELECT play_count FROM tracks WHERE id=?", (t["id"],)) or 0
skips = lambda t: db.val("SELECT skip_count FROM tracks WHERE id=?", (t["id"],)) or 0
qid = lambda t: next(i["qid"] for i in c.items if i["t"]["id"] == t["id"])
now = lambda: c.current()["t"]["title"] if c.current() else None
titles = lambda: [i["t"]["title"] for i in c.items]
playing = lambda title, at=0.15: now() == title and p.state == "playing" and p.position() > at
vol = lambda: p.pipe.get_property("volume")
said = lambda text, since=0: any(text in n for n in notes[since:])


def fresh():
    """Everything off and stopped, as before a part."""
    c.cancel_sleep(quiet=True)
    s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off")
    c.set_queue([], play=False); run(150)
    del notes[:], shown[:], sounded[:], sleeps[:]


def part(title, fn):
    group(title)
    try:
        fresh(); fn()
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok(False, title, f"stopped by {type(e).__name__}: {e}")


def stopped_after(title, nxt, limit=LEN + 4):
    """The music stops by itself while `title` is the last thing that sounded, and the queue stands at `nxt`."""
    until(lambda: p.state == "stopped" and c.sleep is None, limit)
    run(700)                                    # ... and stays stopped
    return p.state == "stopped" and c.sleep is None and sounded[-1] == title and now() == nxt


def after_track():
    c.play_tracks(TA); until(lambda: playing("First 1", 0.6))
    before = plays(TA[0])
    pv = c.sleep_preview()
    check("the menu can say what it would mean: the time left of this track, and of its album with two more tracks",
          abs(pv["track"] - (LEN - p.position())) < 0.5 and abs(pv["album"] - pv["track"] - 2 * LEN) < 0.3 and pv["more"] == 2, pv)
    c.set_sleep("track")
    check("set while a track plays: it says when the music stops, and offers to turn it off",
          c.sleep == {"mode": "track"} and said("the music stops when this track ends, in less than a minute") and sleeps == [{"mode": "track"}] and c.sleep_state()["left"] < LEN, (notes[-1:], sleeps))
    check("... and nothing is lined up behind the track", p.waiting() == [], [x["track"]["title"] for x in p.waiting()])
    good = stopped_after("First 1", "First 2")
    check("After this track: the music stops when the track ends, and the next one does not sound", good and sounded == ["First 1"], f"state {p.state}, sounded {sounded}, queue at {now()}, timer {c.sleep}")
    check("... the track that ended counts as played, the queue stands at the next one, at its start, and the window was told", plays(TA[0]) == before + 1 and shown[-1] == "First 2" and c.resume_pos == 0.0 and sleeps[-1] is None,
          f"plays {plays(TA[0])} (was {before}), shown {shown}, resume {c.resume_pos}")
    check("... and a notice says why it is quiet and what Play does", said("Sleep timer: First 1 has ended, and the music has stopped. Play goes on with First 2."), notes[-1:])
    c.toggle(); until(lambda: playing("First 2", 0.3), 6)
    check("Play goes on with the next track, from its start", playing("First 2", 0.3) and p.position() < 2.5 and sounded == ["First 1", "First 2"], f"{now()} {p.state} at {p.position():.2f}, sounded {sounded}")
    until(lambda: playing("First 3", 0.3), LEN + 3)
    check("... and the timer has done its work: the queue plays on after that", playing("First 3", 0.3) and c.sleep is None, f"{now()} {p.state}")


def with_repeat_and_keep_going():
    s.set("repeat", "one"); c.play_tracks(TA); until(lambda: playing("First 1", 0.5))
    c.set_sleep("track")
    check("with Repeat on, the notice says that the music stops all the same", said("Repeat is on, and the music stops there all the same."), notes[-1:])
    good = stopped_after("First 1", "First 1")
    check("Repeat one: the track is not played again", good and sounded == ["First 1"], f"state {p.state}, sounded {sounded}, queue at {now()}")
    check("... and the notice says what Play will do", said("Play starts it again, because Repeat is on."), notes[-1:])
    fresh()
    s.set("repeat", "all"); c.play_tracks(TA, start=2); until(lambda: playing("First 3", 0.5))
    c.set_sleep("track")
    good = stopped_after("First 3", "First 1")
    check("Repeat all, at the last track of the queue: it does not start over; the queue stands at its first track", good and sounded == ["First 3"], f"state {p.state}, sounded {sounded}, queue at {now()}")
    fresh()
    s.set("endless", "album"); c.play_tracks(TC, start=1); until(lambda: playing("Third 2", 0.5) and len(c.items) > 2, 6)
    n = len(c.items)
    c.set_sleep("track")
    check("with Keep going on, the notice says so too", said("Keep going is on, and the music stops there all the same."), notes[-1:])
    until(lambda: p.state == "stopped" and c.sleep is None, LEN + 4); run(700)
    check("Keep going: an album was added behind the last track, and the music still stops when that track ends",
          n > 2 and p.state == "stopped" and sounded == ["Third 2"] and c.current() is not None and c.current().get("auto") and c.index_of(c.cur) == 2,
          f"queue of {n}: {titles()}, state {p.state}, sounded {sounded}, queue at {now()}")
    fresh()
    s.set("endless", "album"); c.play_tracks(TC[:1]); until(lambda: playing("Third 1", 0.3), 6)
    c.items[1:] = []; c.order = [c.items[0]["qid"]]; c.refresh_upcoming()          # as if nothing had been added yet
    s.set("endless", "off"); c.set_sleep("track"); s.d["endless"] = "album"
    until(lambda: p.state == "stopped" and c.sleep is None, LEN + 4); run(500)
    check("... and when the queue has nothing behind that track yet, Keep going adds it then, without playing it",
          p.state == "stopped" and sounded == ["Third 1"] and len(c.items) > 1 and c.index_of(c.cur) == 1, f"queue {titles()}, state {p.state}, sounded {sounded}, queue at {now()}")


def last_moment():
    c.play_tracks(TA); until(lambda: playing("First 1"))
    handed = until(lambda: p.handed(), LEN + 2, step=15); at = p.position()
    c.set_sleep("track"); run(60)
    check("set in a track's last two seconds, when the next one has been given to the sound engine already: that is taken back",
          handed and not p.handed() and p.waiting() == [] and p.state in ("playing", "paused") and now() == "First 1", f"given over: {handed} at {at:.2f} s; now {p.state}, handed {p.handed()}, waiting {len(p.waiting())}")
    until(lambda: p.state == "stopped" and c.sleep is None, 6); run(900)
    check("... the track plays to its end from where it was, the next one does not sound, and the queue stands at it",
          p.state == "stopped" and sounded == ["First 1"] and now() == "First 2" and plays(TA[0]) >= 1, f"state {p.state}, sounded {sounded}, queue at {now()}")


def after_album():
    c.play_tracks(TA + TB, start=1); until(lambda: playing("First 2", 0.5))
    c.set_sleep("album")
    st = c.sleep_state()
    check("After this album, from its second track: one more track to come, and the time it gives is the rest of the album",
          st["mode"] == "album" and st["more"] == 1 and LEN < st["left"] < 2 * LEN and said("the music stops when this album ends, after 1 more track, in"), (st, notes[-1:]))
    check("... the album's next track is lined up as always (no gap inside the album)", [x["track"]["title"] for x in p.waiting()][:1] == ["First 3"], [x["track"]["title"] for x in p.waiting()])
    until(lambda: playing("First 3", 0.4), LEN + 3)
    check("... and behind the album's last track, nothing is", playing("First 3", 0.4) and p.waiting() == [] and c.sleep_state()["more"] == 0, f"{now()}, waiting {[x['track']['title'] for x in p.waiting()]}")
    good = stopped_after("First 3", "Second 1")
    check("the music stops at the end of the album; the next album does not begin, and the queue stands at its first track", good and sounded == ["First 2", "First 3"], f"state {p.state}, sounded {sounded}, queue at {now()}")
    check("... and the notice names the album", said("Sleep timer: the album First has ended, and the music has stopped. Play goes on with Second 1."), notes[-1:])
    fresh()
    c.play_tracks(TA + TB, start=2); until(lambda: playing("First 3", 0.5))
    c.set_sleep("album")
    check("set on an album's last track: it says that this is the one", c.sleep_state()["more"] == 0 and said("when this album ends, which is after this track"), notes[-1:])
    c.play_qid(qid(TB[1])); until(lambda: playing("Second 2", 0.5), 6)
    check("something else is started meanwhile: the timer is about the album that plays now", c.sleep == {"mode": "album"} and c.sleep_state()["more"] == 1 and [x["track"]["title"] for x in p.waiting()][:1] == ["Second 3"], c.sleep_state())
    good = stopped_after("Second 3", "Second 3", limit=2 * LEN + 4)
    check("... and stops the music at its end, which here is the end of the queue", good and sounded[-2:] == ["Second 2", "Second 3"] and said("That was the end of the queue."), f"state {p.state}, sounded {sounded}, queue at {now()}, {notes[-1:]}")
    fresh()
    s.set("shuffle", True); c.play_tracks(TA + TB); until(lambda: p.state == "playing" and p.position() > 0.4, 6)
    run_ = c._album_run(c.cur); first = now()
    c.set_sleep("album")
    by = {i["qid"]: i["t"]["title"] for i in c.items}
    until(lambda: p.state == "stopped" and c.sleep is None, len(run_) * LEN + 5); run(500)
    check("with Shuffle on, 'this album' is what follows of it in the shuffled order: the music stops before the first track of another album",
          p.state == "stopped" and sounded == [by[q] for q in run_] and sounded[0] == first, f"run {[by[q] for q in run_]}, sounded {sounded}")
    fresh()
    s.set("repeat", "one"); c.play_tracks(TA); until(lambda: playing("First 1", 0.5))
    c.set_sleep("album")
    good = stopped_after("First 1", "First 1")
    check("with Repeat one, the album that plays is the one track: the music stops at its end", good and sounded == ["First 1"], f"state {p.state}, sounded {sounded}")


def timed():
    c.play_tracks(TA + TB); until(lambda: playing("First 1", 0.3))
    t0 = time.monotonic(); n0 = len(notes); had = (plays(TA[1]), skips(TA[1]))
    c.set_sleep("time", 0.1)                                    # six seconds
    st = c.sleep_state()
    check("In a while: it says how long, and counts down", st["mode"] == "time" and 5.0 < st["left"] <= 6.0 and not st["fading"] and said("the music stops in less than a minute.", n0), (st, notes[-1:]))
    check("... the volume is untouched until its last seconds, and the queue goes on as always", vol() == 1.0 and p.fade == 1.0 and [x["track"]["title"] for x in p.waiting()][:1] == ["First 2"], (vol(), p.fade))
    until(lambda: bool(c.sleep and c.sleep.get("fading")), 5)
    a = time.monotonic() - t0; run(900); v1 = vol(); run(900); v2 = vol()
    check("three seconds before the end (half of a time this short; eight seconds otherwise) the music is turned down, steadily",
          2.6 < a < 3.6 and 0.0 < v2 < v1 < 1.0 and c.sleep_state()["fading"] and abs(s.get("volume") - 1.0) < 1e-9, f"began after {a:.2f} s; volume {v1:.3f} then {v2:.3f}; the volume setting {s.get('volume')}")
    was, pos = now(), p.position()
    until(lambda: p.state == "stopped" and c.sleep is None, 5); b = time.monotonic() - t0
    check("when the time is up the music stops, on time", 5.7 < b < 6.9 and p.state == "stopped" and now() == was, f"stopped after {b:.2f} s, queue at {now()}")
    check("... the volume is what it was, the track counts neither as played nor as skipped, and the place is kept: a little before the turning down began",
          vol() == 1.0 and p.fade == 1.0 and (plays(TA[1]), skips(TA[1])) == had and 0.0 <= c.resume_pos < pos and said("the time was up, and the music has stopped. Play goes on with"),
          f"volume {vol()}, plays and skips {(plays(TA[1]), skips(TA[1]))} (before: {had}), resume at {c.resume_pos:.2f} (was at {pos:.2f}), {notes[-1:]}")
    keep = c.resume_pos
    c.toggle(); until(lambda: p.state == "playing" and p.position() > keep + 0.2, 6)
    check("Play goes on in the same track, from that place, at full volume", now() == was and keep < p.position() < keep + 2.0 and vol() == 1.0, f"{now()} at {p.position():.2f}, kept {keep:.2f}")
    fresh()
    c.play_tracks(TA + TB); until(lambda: playing("First 1", 0.3))
    c.set_sleep("time", 0.1); until(lambda: bool(c.sleep and c.sleep.get("fading")), 5); run(500)
    v = vol(); c.cancel_sleep()
    check("turned off while the music is being turned down: the volume is back at once, and the music plays on", v < 1.0 and vol() == 1.0 and p.state == "playing" and c.sleep is None and said("The sleep timer is off."), (v, vol(), p.state))
    run(3500)
    check("... also past the time that was set", p.state == "playing" and c.sleep is None, p.state)
    fresh()
    c.play_tracks(TA + TB); until(lambda: playing("First 1", 0.2))
    c.set_sleep("time", 2.7 / 60.0, finish=True)
    check("In a while, and let the track finish: the notice says so", said("once the track playing then has come to its end."), notes[-1:])
    until(lambda: c.sleep == {"mode": "track"}, 5)
    check("when the time is up nothing is turned down: from then on it waits for the end of the track (which had its follower lined up already, and that is taken back)",
          c.sleep == {"mode": "track"} and vol() == 1.0 and now() == "First 1" and p.state in ("playing", "paused") and said("the time is up, and the music stops when this track ends"), (c.sleep, p.state, notes[-1:]))
    until(lambda: p.state == "stopped" and c.sleep is None, 6); run(800)
    check("... and the music stops there, with the next track not begun", p.state == "stopped" and sounded == ["First 1"] and now() == "First 2", f"state {p.state}, sounded {sounded}, queue at {now()}")
    fresh()
    c.play_tracks(TA); until(lambda: playing("First 1", 0.8)); c.toggle(); until(lambda: p.state == "paused", 4); at = p.position()
    c.set_sleep("time", 0.03); until(lambda: c.sleep is None, 5)
    check("the time runs out while the music is paused: it is stopped for good, the sound card is let go, and the place is kept",
          p.state == "stopped" and abs(c.resume_pos - at) < 0.3 and now() == "First 1", f"state {p.state}, resume {c.resume_pos:.2f}, paused at {at:.2f}")
    fresh()
    c.set_sleep("time", 0.02); until(lambda: c.sleep is None, 4)
    check("... while nothing plays at all: it only says so", p.state == "stopped" and said("the time was up. Nothing was playing."), notes[-1:])


def setting_it():
    n0 = len(notes)
    r = c.set_sleep("track")
    check("After this track with nothing there to play: it is not set, and says why", c.sleep is None and not r and said("nothing is playing, so there is no track to wait for", n0), notes[-1:])
    c.play_tracks(TA + TB); until(lambda: playing("First 1", 0.3))
    c.set_sleep("time", 0.04); c.set_sleep("album")
    check("set again, it is replaced: the time that was set first no longer counts", c.sleep == {"mode": "album"} and not c._sleep_timer, c.sleep)
    run(3000)
    check("... nothing stops when that time comes", p.state == "playing" and c.sleep == {"mode": "album"}, p.state)
    c.cancel_sleep(); run(100)
    check("turned off: the queue goes on past the end of the album, without a gap", c.sleep is None and [x["track"]["title"] for x in p.waiting()][:1] in (["First 2"], ["First 3"], ["Second 1"]), [x["track"]["title"] for x in p.waiting()])
    until(lambda: playing("Second 1", 0.3), 3 * LEN + 3)
    check("... into the next album", playing("Second 1", 0.3), f"{now()} {p.state}")
    check("stretches of time in words", [CORE.in_words(x) for x in (20, 60, 1020, 3600, 4800)] == ["less than a minute", "1 minute", "17 minutes", "1 hour", "1 hour 20 minutes"] and CORE.in_words(1020, True) == "about 17 minutes",
          [CORE.in_words(x) for x in (20, 60, 1020, 3600, 4800)])
    c.set_sleep("track")


part("After this track", after_track)
part("... with Repeat, and with Keep going", with_repeat_and_keep_going)
part("... set in the track's last moment", last_moment)
part("After this album", after_album)
part("In a while", timed)
part("setting it, replacing it, turning it off", setting_it)
group("closing")
c.shutdown()
check("Mewsic closes with a timer still set", c.sleep is None and not c._sleep_timer and not c._sleep_fader)
W.done()
