"""Next album, with the real engine (the sound goes nowhere): on to the first track ahead in the queue that is from
another album; if there is none, an album is put at the end of the queue and played, picked at random from the albums
it is given (what the Albums page is set to show) or from the whole library."""
import os, sys, time
import wintest as W
from wintest import ok, group

R = W.fresh("next")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import soundkit as K
LIB = os.path.join(R, "music")
LEN = 4.0
NAMES = [("Alpha", "First", 1991), ("Beta", "Second", 1995), ("Gamma", "Third", 2003), ("Delta", "Fourth", 2007), ("Epsilon", "Fifth", 2012), ("Zeta", "Sixth", 2018)]
for i, (artist, name, year) in enumerate(NAMES):
    K.album(LIB, artist, name, 3 if i < 2 else 2, LEN, year, base=300 + 60 * i)
OUT = os.path.join(R, "loose")
K.tone(os.path.join(OUT, "one", "a.wav"), LEN, 500, title="Loose a", album="Loose Album", artist="Nobody", track=1)
K.tone(os.path.join(OUT, "one", "b.wav"), LEN, 520, title="Loose b", album="Loose Album", artist="Nobody", track=2)
K.tone(os.path.join(OUT, "one", "c.wav"), LEN, 540, title="Loose c")              # no album tag: an album by itself
K.tone(os.path.join(OUT, "two", "d.wav"), LEN, 560, title="Loose d", album="Loose Album", artist="Nobody", track=1)       # the same name in another folder: another album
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


notes = []
c.connect("notice", lambda _c, text, kind: notes.append(text))
s.set("leveling_mode", "off"); s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off"); s.set("volume", 1.0)
s.set("library_dirs", [LIB]); c.rescan(quiet=True)
group("the collection")
check("it is read", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 14 and not c.scanner.running, 60), db.val("SELECT COUNT(*) FROM tracks"))
A = {name: db.q1("SELECT * FROM albums WHERE title=?", (name,)) for _a, name, _y in NAMES}
T = {name: db.album_tracks(A[name]["id"]) for name in A}
ID = {name: A[name]["id"] for name in A}
aid = lambda: c.current()["t"].get("album_id") if c.current() else None
tid = lambda: c.current()["t"]["id"] if c.current() else None
in_queue = lambda: list(dict.fromkeys(i["t"].get("album_id") for i in c.shown()))
sounding = lambda: p.state == "playing" and p.position() > 0.1


def fresh(tracks, start=0):
    s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off"); c.cancel_sleep(quiet=True)
    c.set_queue(list(tracks), start=start)
    until(sounding, 8)
    del notes[:]


group("another album is ahead in the queue")
fresh(T["First"] + T["Second"] + T["Third"])
n = len(c.items)
c.next_album()
check("from the first album's first track: the second album's first track plays", until(lambda: tid() == T["Second"][0]["id"] and sounding(), 8), (aid(), tid()))
check("nothing is added and nothing is said", len(c.items) == n and not notes, (len(c.items), notes))
c.play_qid(c.items[4]["qid"]); until(lambda: tid() == T["Second"][1]["id"] and sounding(), 8)
c.next_album()
check("from the middle of the second album: the third album's first track", until(lambda: tid() == T["Third"][0]["id"] and sounding(), 8), (aid(), tid()))

group("no other album is ahead: one is added, from the whole library")
c.next_album()
check("an album that was not in the queue plays from its first track", until(lambda: aid() not in (ID["First"], ID["Second"], ID["Third"]) and sounding(), 8) and tid() == db.album_tracks(aid())[0]["id"], aid())
new = c.items[n:]
check("it stands whole and in order at the end of the queue", [i["t"]["id"] for i in new] == [t["id"] for t in db.album_tracks(aid())], len(new))
check("the notice names it and says it was picked at random", len(notes) == 1 and notes[0].startswith("Next album: " + db.album(aid())["title"]) and notes[0].endswith("picked at random and added to the queue"), notes)
check("its tracks count as put in by Mewsic, and there is nothing to undo", all(i.get("auto") for i in new) and c.undo_what() == "", c.undo_what())
seen = [aid()]
for k in range(2):
    c.next_album(); until(lambda: aid() not in seen and sounding(), 8); seen.append(aid())
check("pressed twice more: the two albums that were left, each once", set(seen) == {ID["Fourth"], ID["Fifth"], ID["Sixth"]}, seen)
before = len(c.items)
c.next_album()
check("every album is in the queue now: one of them again, not the one playing", until(lambda: aid() != seen[-1] and sounding(), 8) and len(c.items) > before, (seen[-1], aid()))

group("the pick follows the albums it is given")
nineties = [a for a in db.albums() if 1990 <= (a.get("year") or 0) < 2000]
fresh(T["Third"], start=1)
c.next_album(nineties, "the albums of the 1990s")
check("given the albums of the 1990s: one of the two", until(lambda: aid() in (ID["First"], ID["Second"]) and sounding(), 8), aid())
check("the notice says where from", notes and "picked at random from the albums of the 1990s and added" in notes[-1], notes)
first = aid()
c.next_album(nineties, "the albums of the 1990s")
check("again: the other one", until(lambda: aid() in (ID["First"], ID["Second"]) and aid() != first and sounding(), 8), (first, aid()))
c.next_album(nineties, "the albums of the 1990s")
check("again, with both in the queue: the first of them once more", until(lambda: aid() == first and sounding(), 8), (first, aid()))
fresh(T["Fifth"])
cur, n, k = c.cur, len(c.items), len(notes)
c.next_album([A["Fifth"]], "the hearted albums"); run(400)
check("given nothing but the album playing: nothing is added, the music stays, the notice says why",
      c.cur == cur and len(c.items) == n and len(notes) == k + 1 and "no other album among the hearted albums" in notes[-1] and p.state == "playing", notes[-1:])
c.next_album([], "the albums in Jazz"); run(300)
check("given no album at all: the same", c.cur == cur and len(c.items) == n and "no other album among the albums in Jazz" in notes[-1], notes[-1:])
gone = dict(A["Sixth"], id=987654)
c.next_album([gone, A["First"]], "the albums shown"); 
check("an album of the list that is no longer in the library is passed over", until(lambda: aid() == ID["First"] and sounding(), 8), aid())

group("Shuffle, Repeat, the sleep timer, a playlist, an empty queue")
fresh(T["First"]); c.set_shuffle(True); run(200)
was, order0 = c.cur, list(c.order)
c.next_album([A["Fourth"]], "x")
check("Shuffle on: the new album's tracks stand straight after the track that played, and one of them plays", until(lambda: aid() == ID["Fourth"] and sounding(), 8) and
      [c.item(q)["t"].get("album_id") for q in c.order[c.order.index(was) + 1:c.order.index(was) + 3]] == [ID["Fourth"]] * 2, [c.item(q)["t"].get("album_id") for q in c.order])
check("Shuffle stays on, and what was left of the first album is still in the queue", s.get("shuffle") is True and set(order0) <= set(c.order))
fresh(T["First"] + T["Second"], start=4); s.set("repeat", "all"); n = len(c.items)
c.next_album()
check("Repeat on the whole queue, its last album playing: round to its first album, nothing added", until(lambda: tid() == T["First"][0]["id"] and sounding(), 8) and len(c.items) == n, (aid(), len(c.items)))
fresh(T["Third"]); s.set("repeat", "one")
c.next_album([A["Sixth"]], "x")
check("Repeat on one track: the next album all the same", until(lambda: aid() == ID["Sixth"] and sounding(), 8), aid())
fresh(T["Fifth"]); c.set_sleep("album"); run(200)
c.next_album([A["Second"]], "x")
check("the sleep timer on 'after this album' stays set and now means the album gone on to", until(lambda: aid() == ID["Second"] and sounding(), 8) and c.sleep is not None and c.sleep["mode"] == "album" and len(c._album_run(c.cur)) == 3, c.sleep)
c.cancel_sleep(quiet=True)
c.play_tracks(T["Third"], source="smart:loved"); until(sounding, 8)
src = c.playing_from()
c.next_album([A["First"]], "x"); until(lambda: aid() == ID["First"] and sounding(), 8)
check("a queue started from a playlist: the album gone on to is not from that playlist", src == "smart:loved" and c.playing_from() == "", (src, c.playing_from()))
p.pause(); run(200)
c.next_album([A["Fourth"]], "x")
check("pressed while paused: the next album plays", until(lambda: aid() == ID["Fourth"] and sounding(), 8), p.state)
c.set_queue([], play=False); run(300)
c.next_album([A["Sixth"]], "x")
check("with an empty queue: the album is put in and played", until(lambda: aid() == ID["Sixth"] and sounding(), 8) and [i["t"]["id"] for i in c.items] == [t["id"] for t in T["Sixth"]], len(c.items))

group("files from outside the library")
loose = c._tracks_for([os.path.join(OUT, "one", "a.wav"), os.path.join(OUT, "one", "b.wav"), os.path.join(OUT, "one", "c.wav"), os.path.join(OUT, "two", "d.wav")])
check("four loose files are read", len(loose) == 4 and all(t.get("outside") for t in loose), [t.get("title") for t in loose])
check("two files of one album in one folder are one album; a file without an album tag is one by itself; the same album name in another folder is another",
      c._album_of(loose[0]) == c._album_of(loose[1]) and len({c._album_of(t) for t in loose}) == 3, [t.get("album_id") for t in loose])
fresh(loose)
c.next_album()
check("from the first file: past the second, on to the third, nothing added", until(lambda: tid() == loose[2]["id"] and sounding(), 8) and len(c.items) == 4, (c.current()["t"].get("title"), len(c.items)))
c.next_album()
check("on to the fourth", until(lambda: tid() == loose[3]["id"] and sounding(), 8) and len(c.items) == 4, c.current()["t"].get("title"))
c.next_album()
check("from there, with nothing ahead: an album of the library is added and plays", until(lambda: isinstance(aid(), int) and sounding(), 8) and len(c.items) > 4 and not c.current()["t"].get("outside"), aid())

group("another album like this one (2.4: a right-click on the cat)")
EXTRA = [r for r in db.albums()]
db.x("UPDATE albums SET family='Metal', styles='Doom Metal; Gothic Metal' WHERE id=?", (ID["First"],)); db.x("UPDATE albums SET family='Metal', styles='Gothic Metal' WHERE id=?", (ID["Third"],))
db.x("UPDATE albums SET family='Metal', styles='Thrash Metal' WHERE id=?", (ID["Fourth"],)); db.x("UPDATE albums SET artist='Alpha' WHERE id=?", (ID["Sixth"],))
fresh(T["First"] + T["Fifth"])
kin = c.kin_of_playing()
check("offered: the artist, the style, the decade", [kin[k]["say"] for k in ("artist", "style", "decade")] == ["Another by Alpha", "The same style: Doom Metal, Gothic Metal", "The same decade: the 1990s"], {k: v["say"] for k, v in kin.items()})
c.leap_to(kin["style"])
check("the same style: the one other album with a style in common plays", until(lambda: aid() == ID["Third"] and sounding(), 8), (aid(), notes))
check("it stands behind the album that played, and the queue goes on after it", in_queue() == [ID["First"], ID["Third"], ID["Fifth"]], in_queue())
check("which is said, with Undo", "picked at random from the albums in Doom Metal or Gothic Metal" in notes[-1], notes[-1:])
c.undo()
check("Undo takes it out again", in_queue() == [ID["First"], ID["Fifth"]], in_queue())
fresh(T["First"])
c.leap_to(c.kin_of_playing()["artist"])
check("the same artist", until(lambda: aid() == ID["Sixth"] and sounding(), 8), aid())
fresh(T["First"]); c.leap_to(c.kin_of_playing()["decade"])
check("the same decade", until(lambda: aid() == ID["Second"] and sounding(), 8), aid())
fresh(T["Fifth"])
db.x("UPDATE albums SET family='', styles='' WHERE id=?", (ID["Fifth"],))
check("only what there are other albums for is offered", list(c.kin_of_playing()) == ["decade"], list(c.kin_of_playing()))
fresh(loose)
check("a file from outside the library offers nothing", c.kin_of_playing() == {})

group("closing")
c.shutdown()
check("Mewsic closes", True)
W.done()
