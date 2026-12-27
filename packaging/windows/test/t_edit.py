"""Editing the queue, with the real engine (the sound goes nowhere): moving tracks, with Shuffle off (the queue itself
changes) and on (only the shuffled order does), and Undo for moves, removals, additions, Clear and the one-time
shuffles, while what plays goes on playing."""
import os, sys, time
import wintest as W
from wintest import ok, group

R = W.fresh("edit")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import soundkit as K
LIB = os.path.join(R, "music")
K.album(LIB, "Alpha", "First", 4, 6.0, 2001)
K.album(LIB, "Beta", "Second", 3, 6.0, 2002, base=500)
K.album(LIB, "Gamma", "Third", 3, 6.0, 2003, base=700)
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst
from mew import core as CORE
c = CORE.Core(); db, s, p = c.db, c.settings, c.player
loop = GLib.MainLoop()


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:700] if extra or not cond else "")


def run(ms):
    GLib.timeout_add(int(ms), loop.quit); loop.run()


def until(cond, limit=15.0, step=30):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < limit:
        run(step)
    return bool(cond())


notes, acts, shown, sounded = [], [], [], []


def on_notice(_c, text, kind):
    notes.append(text); acts.append([a[0] for a in c.notice_actions])


c.connect("notice", on_notice)
c.connect("track", lambda _c, it: shown.append(it["t"]["title"] if it else None))
p.connect("track-started", lambda _p, plan: sounded.append(plan["track"]["title"]))
s.set("leveling_mode", "off"); s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off")
s.set("library_dirs", [LIB]); c.rescan(quiet=True)
group("the collection")
check("it is read", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 10 and not c.scanner.running, 60), db.val("SELECT COUNT(*) FROM tracks"))


def tracks(album):
    return db.album_tracks(db.q1("SELECT id FROM albums WHERE title=?", (album,))["id"])


TA, TB, TC = tracks("First"), tracks("Second"), tracks("Third")
qid = lambda title: next(i["qid"] for i in c.items if i["t"]["title"] == title)
now = lambda: c.current()["t"]["title"] if c.current() else None
own = lambda: [i["t"]["title"] for i in c.items]                    # the queue's own order
seen = lambda: [i["t"]["title"] for i in c.shown()]                 # the order the Queue page shows, which is the order it plays in
plays = lambda: [c.item(q)["t"]["title"] for q in c.order]
upnext = lambda: [x["track"]["title"] for x in p.waiting()]
playing = lambda title, at=0.15: now() == title and p.state == "playing" and p.position() > at
F = ["First 1", "First 2", "First 3", "First 4"]
S2 = ["Second 1", "Second 2", "Second 3"]


def fresh(play=True, shuffle=False):
    s.set("repeat", "off"); s.set("shuffle", shuffle); s.set("endless", "off")
    c.set_queue(TA + TB, play=play); run(100)
    if play:
        until(lambda: p.state == "playing" and p.position() > 0.3, 8)
    del notes[:], acts[:], shown[:], sounded[:]


def part(title, fn, **kw):
    group(title)
    try:
        fresh(**kw); fn()
    except Exception as e:
        import traceback
        traceback.print_exc()
        ok(False, title, f"stopped by {type(e).__name__}: {e}")


def moving():
    check("a queue that was just started has nothing to undo", c.undo_what() == "" and own() == F + S2, own())
    r = c.move(qid("First 4"), 1)
    check("Shuffle off: moving a track changes the queue itself, and the play order with it", r and own() == plays() == seen() == ["First 1", "First 4", "First 2", "First 3"] + S2, own())
    check("... the notice says where it is now, and that it is the queue that changed, and offers Undo",
          notes[-1] == "First 4 is at place 2 of 7 in the queue now." and acts[-1] == ["Undo"] and c.undo_what() == "the move of First 4", (notes[-1:], acts[-1:]))
    check("... the track that plays goes on, and the track lined up behind it is the new neighbour", playing("First 1") and upnext()[:1] == ["First 4"] and sounded == [], (now(), p.state, upnext()))
    pos = p.position()
    c.undo(); run(60)
    check("Undo: the queue is as it was, the music never stopped, and the old neighbour is lined up again",
          own() == plays() == F + S2 and playing("First 1") and p.position() >= pos and upnext()[:1] == ["First 2"] and notes[-1] == "Undone: the move of First 4." and c.undo_what() == "", (own(), notes[-1:], upnext()))
    check("moving to the place it is at, or a track that is not in the queue, does nothing and leaves nothing to undo",
          not c.move(qid("First 2"), 1) and not c.move(99999, 0) and c.undo_what() == "" and own() == F + S2, (own(), c.undo_what()))
    c.move_before(qid("First 1"), qid("Second 1"))
    check("dropped in front of another track, further down: it lands right before that one", own() == ["First 2", "First 3", "First 4", "First 1"] + S2 and notes[-1].startswith("First 1 is at place 4 of 7"), (own(), notes[-1:]))
    c.move_before(qid("Second 3"), qid("First 2"))
    check("... further up: the same", own() == ["Second 3", "First 2", "First 3", "First 4", "First 1", "Second 1", "Second 2"], own())
    c.move_before(qid("Second 3"), None)
    check("... below the last track: it goes to the end", own() == ["First 2", "First 3", "First 4", "First 1", "Second 1", "Second 2", "Second 3"], own())
    n = len(c._undo)
    check("... dropped where it was (in front of the track behind it, or of itself): nothing moves", not c.move_before(qid("First 2"), qid("First 3")) and not c.move_before(qid("First 2"), qid("First 2")) and len(c._undo) == n, own())
    c.move(qid("Second 2"), -5); c.move(qid("First 2"), 99)
    check("a place before the first or past the last is the first or the last", own()[0] == "Second 2" and own()[-1] == "First 2", own())
    for _ in range(5):
        c.undo()
    check("five edits, undone one by one, the latest first: the queue is as it was at the start", own() == plays() == F + S2 and c.undo_what() == "" and playing("First 1"), own())
    k = len(notes); c.undo()
    check("with nothing left to undo it says so, and nothing changes", notes[k:] == ["There is nothing to undo in the queue."] and own() == F + S2, notes[k:])
    c.move(qid("First 3"), 0, say="First 3 plays first.")
    check("a caller's own notice takes the place of the usual one, with Undo", notes[-1] == "First 3 plays first." and acts[-1] == ["Undo"], notes[-1:])


def moving_shuffled():
    before, order = own(), seen()
    check("Shuffle on: the Queue page shows the shuffled order, which starts with the track that plays", before == F + S2 and order[0] == now() and sorted(order) == sorted(before), order)
    t = order[5]
    c.move(qid(t), 1)
    want = [order[0], t] + order[1:5] + order[6:]
    check("moving a track changes the shuffled order only: the queue's own order underneath is as it was", seen() == plays() == want and own() == before, (seen(), own()))
    check("... and the notice says exactly that",
          notes[-1] == f"{t} is at place 2 of 7 in the shuffled order now. The queue's own order, the one that comes back when Shuffle goes off, is as it was." and acts[-1] == ["Undo"], notes[-1:])
    check("... what is lined up behind the playing track follows the shuffled order", upnext()[:1] == [t], upnext())
    c.undo()
    check("Undo brings the shuffled order back as it was", seen() == plays() == order and own() == before, seen())
    c.move(qid(t), 1); c.set_shuffle(False)
    check("Shuffle switched off: the queue's own order is back, untouched by the move", seen() == plays() == own() == before, seen())
    c.undo()
    check("... and undoing the move now leaves it so", seen() == plays() == own() == before and notes[-1] == f"Undone: the move of {t}.", (seen(), notes[-1:]))
    c.set_shuffle(True); order = seen(); t = order[4]
    c.move(qid(t), 2); moved = seen()
    c.keep_order()
    check("Keep this order: the shuffled order as it shows becomes the queue's own, and Shuffle is off", not s.get("shuffle") and own() == plays() == seen() == moved, (own(), s.get("shuffle")))
    check("... the notice says that moving now changes the queue itself", "This order is the queue's own now, and Shuffle is off" in notes[-1] and acts[-1] == ["Undo"], notes[-1:])
    c.undo()
    check("... Undo: Shuffle is on again, with the same shuffled order over the queue's own", s.get("shuffle") and seen() == plays() == moved and own() == before, (s.get("shuffle"), seen(), own()))
    c.keep_order(); c.keep_order()
    check("... asked twice, it is done once", own() == moved and len([u for u in c._undo if u["what"] == "keeping the shuffled order"]) == 1, [u["what"] for u in c._undo])


def removing():
    c.remove([qid("First 3")])
    check("a track taken out of the queue: the notice names it and offers Undo", own() == plays() == ["First 1", "First 2", "First 4"] + S2 and notes[-1] == "Taken out of the queue: First 3." and acts[-1] == ["Undo"], (own(), notes[-1:]))
    c.undo()
    check("Undo: it is back at its place", own() == plays() == F + S2 and notes[-1] == "Undone: the removal of First 3.", own())
    c.remove([qid("First 2"), qid("Second 1"), qid("Second 3")])
    check("several at once", own() == ["First 1", "First 3", "First 4", "Second 2"] and notes[-1] == "Taken out of the queue: 3 tracks.", (own(), notes[-1:]))
    c.undo()
    check("... and back, each at its place", own() == plays() == F + S2 and notes[-1] == "Undone: the removal of 3 tracks.", own())
    del sounded[:]
    c.remove([qid("First 1")]); until(lambda: playing("First 2"), 8)
    check("the track that plays is taken out: the next one plays", playing("First 2") and own() == F[1:] + S2 and sounded == ["First 2"], (now(), own()))
    pos = p.position(); c.undo(); run(200)
    check("Undo: it is back in the queue, in front, and what plays now goes on playing", own() == plays() == F + S2 and playing("First 2") and p.position() >= pos and sounded == ["First 2"], (own(), now(), sounded))
    c.remove([99999]); k = len(c._undo); c.remove([])
    check("taking out what is not there does nothing", own() == F + S2 and len(c._undo) == k == 0, own())
    c.remove([qid("Second 2")], quiet=True)
    check("a removal that is asked to keep quiet says nothing, and can be undone all the same", notes[-1] != "Taken out of the queue: Second 2." and c.undo_what() == "the removal of Second 2", notes[-1:])
    c.undo()


def removing_shuffled():
    order, before = seen(), own()
    t = order[3]
    c.remove([qid(t)])
    check("Shuffle on: a track taken out is gone from both orders", seen() == [x for x in order if x != t] and own() == [x for x in before if x != t], (seen(), own()))
    c.undo()
    check("... and Undo puts it back into both, each at its place", seen() == plays() == order and own() == before, (seen(), own()))
    c.remove([qid(t)]); c.set_shuffle(False); c.undo()
    check("Shuffle switched off in between: Undo puts it back into the queue's own order, which is the play order now", own() == plays() == seen() == before, own())
    c.remove([qid(t)]); c.set_shuffle(True); mixed = seen(); c.undo()
    at = seen().index(t)
    check("Shuffle switched on in between: it comes back at its own place underneath, and somewhere behind the playing track in the new shuffled order",
          own() == before and at > 0 and [x for x in seen() if x != t] == mixed and seen()[0] == now(), (seen(), mixed, own()))


def clearing():
    until(lambda: p.position() > 1.2, 5); pos = p.position()
    c.clear(); run(150)
    check("Clear: the queue is empty, the music stops, and the notice offers Undo",
          own() == [] and p.state == "stopped" and c.cur is None and notes[-1] == "The queue is empty: 7 tracks taken off the list. Nothing was deleted." and acts[-1] == ["Undo"], (own(), p.state, notes[-1:]))
    c.undo(); run(100)
    check("Undo: the queue is back, standing at the track that played, at the place it was at; nothing plays by itself",
          own() == plays() == F + S2 and now() == "First 1" and p.state == "stopped" and abs(c.resume_pos - pos) < 0.5 and shown[-1] == "First 1" and "Press Play to go on with First 1 where it was." in notes[-1],
          (own(), now(), p.state, round(c.resume_pos, 2), round(pos, 2), notes[-1:]))
    c.toggle(); until(lambda: p.state == "playing" and p.position() > pos + 0.2, 8)
    check("... and Play goes on from there", playing("First 1") and pos < p.position() < pos + 2.5, (now(), round(p.position(), 2)))
    k = len(c._undo); c.clear(); c.clear()
    check("clearing a queue that is empty does nothing", len(c._undo) == k + 1 and own() == [], len(c._undo))
    c.undo()
    c.play_tracks(TC); until(lambda: playing("Third 1"), 8)
    check("something new is started: the edits of the queue before it can no longer be undone", c.undo_what() == "" and own() == ["Third 1", "Third 2", "Third 3"], c.undo_what())


def adding():
    c.enqueue(TC[:1])
    check("a track added to the end: Undo knows it by name", own() == F + S2 + ["Third 1"] and c.undo_what() == "adding Third 1 to the queue", (own(), c.undo_what()))
    c.enqueue(TC[1:], next_up=True)
    check("two more, to play next", own() == ["First 1", "Third 2", "Third 3"] + F[1:] + S2 + ["Third 1"] and upnext()[:1] == ["Third 2"] and c.undo_what() == "adding 2 tracks to the queue", (own(), upnext()))
    c.undo()
    check("Undo takes those two out again, and the old neighbour is lined up", own() == F + S2 + ["Third 1"] and upnext()[:1] == ["First 2"] and notes[-1] == "Undone: adding 2 tracks to the queue.", (own(), upnext()))
    c.undo()
    check("... and once more, the first one", own() == plays() == F + S2 and playing("First 1"), own())
    a = db.q1("SELECT id FROM albums WHERE title='Third'")["id"]
    c.queue_album(a, next_up=True)
    check("an album queued from its cover: the notice offers Undo", own()[:4] == ["First 1", "Third 1", "Third 2", "Third 3"] and notes[-1] == "Playing next: Third" and acts[-1] == ["Undo"], (own(), notes[-1:], acts[-1:]))
    c.play_qid(qid("Third 2")); until(lambda: playing("Third 2"), 8); del sounded[:]
    c.undo(); until(lambda: playing("First 2"), 8)
    check("... undone while one of its tracks plays: they leave, and the music goes on with the track that follows them", own() == plays() == F + S2 and playing("First 2") and sounded == ["First 2"], (own(), now(), sounded))
    s.set("endless", "album"); c.play_tracks(TC, start=2); until(lambda: playing("Third 3") and len(c.items) > 3, 8)
    check("Keep going adds an album by itself: that is not an edit, and there is nothing to undo", c.undo_what() == "" and all(i.get("auto") for i in c.items[3:]), (c.undo_what(), own()))
    grown = own()
    c.remove([qid("Third 1")]); c.undo()
    check("... and an edit undone afterwards leaves what Keep going added where it is", own() == grown, own())
    s.set("endless", "off")
    c.set_queue([], play=False); c.set_queue(TA, play=False); c.enqueue(TB[:1]); c.undo()
    check("with nothing playing: added and undone", own() == F and p.state == "stopped", (own(), p.state))
    c.set_queue([], play=False); c.enqueue(TB); until(lambda: playing("Second 1"), 8)
    c.undo(); run(200)
    check("tracks added to an empty queue start to play; undone, the queue is empty again and the music stops", own() == [] and p.state == "stopped" and c.cur is None and shown[-1] is None, (own(), p.state))


def kept_through():
    """What comes into the queue after an edit stays when that edit is undone."""
    c.move(qid("First 4"), 0)                       # First 4, First 1, First 2, First 3, Second ...
    c.enqueue(TC[:1], next_up=True)                 # ... Third 1 right behind the playing First 1
    c._undo.pop()                                   # (as if Mewsic had put it there itself: not on the list of edits)
    check("before", own() == ["First 4", "First 1", "Third 1", "First 2", "First 3"] + S2, own())
    c.undo()
    check("the move is undone; the track that came in since stays right behind the one it follows", own() == plays() == ["First 1", "Third 1", "First 2", "First 3", "First 4"] + S2, own())


def one_time_shuffles():
    c.shuffle_queue(False); mixed = own()
    check("Shuffle tracks, once: the tracks still to come are mixed, the notice offers Undo", mixed[0] == "First 1" and sorted(mixed) == sorted(F + S2) and acts[-1] == ["Undo"] and c.undo_what() == "the shuffle of the tracks still to come", (mixed, acts[-1:]))
    c.undo()
    check("... Undo: back in order", own() == plays() == F + S2, own())
    c.set_queue(TA + TB + TC); until(lambda: playing("First 1"), 8)
    c.shuffle_queue(True); c.undo()
    check("Shuffle albums, once, and Undo", own() == plays() == F + S2 + ["Third 1", "Third 2", "Third 3"] and notes[-1] == "Undone: the shuffle of the albums still to come.", (own(), notes[-1:]))
    c.set_shuffle(True); order, before = seen(), own()
    c.shuffle_queue(True)
    check("Shuffle albums with Shuffle on switches Shuffle off, as before", not s.get("shuffle") and own() == plays(), (s.get("shuffle"), own()))
    c.undo()
    check("... Undo: Shuffle is on again, with the shuffled order and the queue's own order both as they were", s.get("shuffle") and seen() == plays() == order and own() == before, (s.get("shuffle"), seen(), own()))
    c.shuffle_queue(False); again = seen()
    check("Shuffle tracks with Shuffle on makes a new shuffled order, and says that the queue's own order is as it was", again != order and own() == before and "the queue's own order is as it was" in notes[-1], (again, notes[-1:]))
    c.undo()
    check("... Undo: the shuffled order from before", seen() == plays() == order and own() == before, seen())
    s.set("shuffle", False)
    c.set_queue([], play=False); c.set_queue(TA, play=False); c.enqueue(TB + TC)
    c.play_random_albums(n=1, append=True)
    added = own()[10:]
    check("Add random albums: the notice offers Undo", len(added) >= 3 and acts[-1] == ["Undo"] and c.undo_what() == "adding 1 random album to the queue", (own(), acts[-1:]))
    c.undo()
    check("... and Undo takes the album out again", own() == F + S2 + ["Third 1", "Third 2", "Third 3"], own())


def many():
    for i in range(40):
        c.move(qid("First 1"), 1 + i % 5)
    check("the last thirty edits can be undone, not more", len(c._undo) == c.UNDO_MOST == 30, len(c._undo))
    for _ in range(30):
        c.undo()
    check("... each of them", c.undo_what() == "" and sorted(own()) == sorted(F + S2), own())


part("moving a track, with Shuffle off", moving)
part("moving a track, with Shuffle on", moving_shuffled, shuffle=True)
part("taking tracks out", removing)
part("taking tracks out, with Shuffle on", removing_shuffled, shuffle=True)
part("Clear", clearing)
part("adding", adding)
part("what came in since stays", kept_through)
part("the one-time shuffles", one_time_shuffles)
part("many edits", many)
group("closing")
c.shutdown()
W.done()
