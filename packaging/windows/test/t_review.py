"""What a review of 2.4.2 found, one check or more for each finding. Every one of them fails with the version that was
reviewed: a track that did not answer was taken for deleted, an agreed deletion took more than was agreed to, an export
emptied the file it was to replace, a restore could put an index in place that cannot be opened, and so on. Everything in
throwaway folders; the sound goes nowhere."""
import array, contextlib, json, math, os, shutil, sqlite3, sys, tarfile, threading, time, wave, zlib
import wintest as W
from wintest import ok, group

WIN = os.name == "nt"
R = W.fresh("review")
DATA = os.path.join(R, "data"); os.makedirs(DATA)
os.environ["MEWSIC_DATA"] = DATA; os.environ["MEWSIC_BACKUPS"] = os.path.join(R, "backups")
os.environ["MEWSIC_TEST_SINK"] = "fakesink sync=true"
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GLib, Gst
from mew import backup as B, config, core as CORE, loudness as L, plat, player as P, plfiles, scanner as S
from mew.db import Database


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:600] if extra or not cond else "")


def part(title):
    """One finding: an exception in it counts as a failed check, and the next one goes on."""
    def go(fn):
        group(title)
        try:
            fn()
        except Exception as e:
            import traceback; traceback.print_exc()
            ok(False, title, f"{type(e).__name__}: {e}")
        return fn
    return go


@contextlib.contextmanager
def put(obj, name, value):
    old = getattr(obj, name)
    setattr(obj, name, value)
    try:
        yield value
    finally:
        setattr(obj, name, old)


def sound(path, sec=0.2, hz=440.0, amp=8000, rate=44100):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(array.array("h", (int(amp * math.sin(2 * math.pi * hz * i / rate)) for i in range(int(sec * rate)))).tobytes())
    return path


def scan(db, dirs, forget=None):
    done, out = threading.Event(), {}
    s = S.Scanner(db)
    told = lambda d: (out.update(d), done.set())
    try:
        s.start(dirs, done=told, forget=forget)
    except TypeError:                       # the version that was reviewed
        s.start(dirs, done=told, force=bool(forget))
    assert done.wait(60), "the check did not finish"
    return out


def world(name, tracks):
    """A music folder with these files in it ('album/01.wav'), and an index that knows them. -> (folder, index, {name: id})"""
    lib = os.path.join(R, name, "music")
    for t in tracks:
        sound(os.path.join(lib, *t.split("/")))
    db = Database(os.path.join(R, name, "library.db"))
    scan(db, [lib])
    return lib, db, ids(db, lib)


def ids(db, lib):
    return {os.path.relpath(p, lib).replace("\\", "/"): v[0] for p, v in db.existing_files().items()}


def row(i, album="A", artist="X", year=0, no=0, disc=0, d="/m/a", added=1.0, **k):
    return dict(id=i, path=f"{d}/{i}.flac", dir=d, album=album, albumartist=artist, artist=artist, year=year, genre="", duration=60, added=added, has_art=0, trackno=no, discno=disc, **k)


# ====================================================================================================== the library check
class Entry:
    """A directory entry that is there but does not say what it is, as on a drive that is failing or a share that went away."""
    def __init__(self, e):
        self.name, self.path = e.name, e.path
        self._e = e

    def is_dir(self, follow_symlinks=True):
        return self._e.is_dir(follow_symlinks=follow_symlinks)

    def is_symlink(self):
        return self._e.is_symlink()

    def is_junction(self):
        return False

    def is_file(self, **_k):
        raise OSError(5, "Input/output error")

    def stat(self, **_k):
        raise OSError(5, "Input/output error")


@contextlib.contextmanager
def silent(*names):
    real = os.scandir

    @contextlib.contextmanager
    def listing(d):
        with real(d) as it:
            yield iter([Entry(e) if e.name in names else e for e in it])
    with put(S.os, "scandir", listing):
        yield


@part("1: a file that is there but does not answer")
def _():
    lib, db, t = world("silent", ["a/01.wav", "a/02.wav", "a/03.wav"])
    pid = db.create_playlist("Mine"); db.set_playlist_items(pid, [t["a/02.wav"], t["a/01.wav"]])
    with silent("01.wav"):
        s = scan(db, [lib])
    check("it stays in the library, under the same number", ids(db, lib) == t, s)
    check("... and in its playlist, at its place", db.playlist_track_ids(pid) == [t["a/02.wav"], t["a/01.wav"]], db.playlist_track_ids(pid))
    check("the check says that it could not be read", s.get("unread") == 1 and s["closed"] == [os.path.join(lib, "a", "01.wav")], s)
    s = scan(db, [lib])
    check("the next one finds all of it again and has nothing to say", s.get("unread") == 0 and not s["removed"] and len(ids(db, lib)) == 3, s)
    with silent("01.wav"):
        m = S.missing_now(db, [lib])
    check("the question before Forget missing tracks does not count it", not m["gone"] and sum(m["spared"].values()) == 1, m)
    os.remove(os.path.join(lib, "a", "03.wav"))
    s = scan(db, [lib])
    check("a file that was really deleted still leaves the library", s["removed"] == 1 and "a/03.wav" not in ids(db, lib), s)
    db.con.close()


@part("1: a folder that is a link to another drive, and that drive is not there")
def _():
    lib, db, t = world("linked", ["a/01.wav"])
    other = os.path.join(R, "linked", "other drive"); sound(os.path.join(other, "b", "01.wav")); sound(os.path.join(other, "b", "02.wav"))
    try:
        os.symlink(other, os.path.join(lib, "more"), target_is_directory=True)
    except OSError as e:
        return print("NOTE links cannot be made here:", e)
    scan(db, [lib]); t = ids(db, lib)
    check("its songs are in the library", set(t) == {"a/01.wav", "more/b/01.wav", "more/b/02.wav"}, t)
    os.rename(other, other + " unplugged")
    s = scan(db, [lib])
    check("without the drive they stay", ids(db, lib) == t, s)
    check("... and the check names the link", s.get("closed") == [os.path.join(lib, "more")], s)
    os.rename(other + " unplugged", other)
    os.unlink(os.path.join(lib, "more")) if not WIN else os.rmdir(os.path.join(lib, "more"))
    s = scan(db, [lib])
    check("the link itself taken away: they go", set(ids(db, lib)) == {"a/01.wav"}, s)
    db.con.close()


@part("2: Forget missing tracks drops what was shown, and nothing else")
def _():
    lib, db, t = world("agreed", ["a/01.wav", "a/02.wav", "b/01.wav", "b/02.wav"])
    pid = db.create_playlist("Mine"); db.set_playlist_items(pid, list(t.values()))
    os.rename(os.path.join(lib, "a", "01.wav"), os.path.join(R, "agreed", "moved.wav"))
    m = S.missing_now(db, [lib])
    check("one is missing, and the question says one", sum(m["gone"].values()) == 1, m)
    shutil.move(os.path.join(lib, "b"), os.path.join(R, "agreed", "b away")); os.remove(os.path.join(lib, "a", "02.wav"))      # while the question was on screen
    s = scan(db, [lib], forget=m.get("which") or m["gone"])
    left = ids(db, lib)
    check("the answer is for that one: the three that went since are still there", set(left) == set(t) - {"a/01.wav"} and s["removed"] == 1, f"{left} {s}")
    check("... with their places in the playlist", db.playlist_track_ids(pid) == [i for n, i in t.items() if n != "a/01.wav"], db.playlist_track_ids(pid))
    db.con.close()
    # as many missing as agreed to, but another one
    lib, db, t = world("swapped", ["a/01.wav", "a/02.wav", "a/03.wav"])
    os.rename(os.path.join(lib, "a", "01.wav"), os.path.join(R, "swapped", "x.wav"))
    m = S.missing_now(db, [lib])
    os.rename(os.path.join(R, "swapped", "x.wav"), os.path.join(lib, "a", "01.wav")); os.rename(os.path.join(lib, "a", "02.wav"), os.path.join(R, "swapped", "x.wav"))
    s = scan(db, [lib], forget=m.get("which") or m["gone"])
    check("one that came back stays, and so does one that is missing in its stead", ids(db, lib) == t, f"{ids(db, lib)} {s}")
    db.con.close()


@part("21: a picture that was replaced under its old name")
def _():
    lib, db, t = world("picture", ["a/01.wav", "b/01.wav"])
    def draw(d, n, when):
        p = os.path.join(lib, d, "cover.jpg")
        open(p, "wb").write(b"\xff\xd8" + bytes([n]) * 400); os.utime(p, (when, when))
    draw("a", 1, 1_700_000_000); draw("b", 2, 1_700_000_000)
    scan(db, [lib])
    ver = lambda: {a["dir"][-1]: a["art_ver"] for a in db.albums()}
    v0 = ver()
    s = scan(db, [lib])
    check("nothing changed: nothing is done again", s.get("unchanged") and ver() == v0, s)
    time.sleep(0.01); draw("a", 3, 1_700_000_500)
    s = scan(db, [lib]); v1 = ver()
    check("a new picture of the same size: that cover is made anew, the other one is not", v1["a"] != v0["a"] and v1["b"] == v0["b"], f"{v0} {v1} {s}")
    if "art_sig" in db.albums()[0]:
        db.x("UPDATE albums SET art_sig=NULL"); db.set_meta("images_sig", "as an older version wrote it")
        s = scan(db, [lib])
        check("the first check after the update does not take every cover for a new one", ver() == v1 and not s.get("unchanged") and all(a["art_sig"] for a in db.albums()), s)
    db.con.close()


@part("22: two copies of an album are two albums")
def _():
    g = lambda rows: sorted((len(x["track_ids"]), x["year"], x["dir"]) for x in S.group_albums(rows))
    a = [row(i, year=1989, no=i, d="/m/x/89") for i in range(1, 11)]
    b = [row(20 + i, year=1991, no=i, disc=1, d="/m/x/91") for i in range(1, 10)]
    check("the same title from two years, in two folders", g(a + b) == [(9, 1991, "/m/x/91"), (10, 1989, "/m/x/89")], g(a + b))
    c = [row(40 + i, year=1989, no=i, d="/m/x/again") for i in range(1, 11)]
    check("the very same album twice", g(a + c) == [(10, 1989, "/m/x/89"), (10, 1989, "/m/x/again")], g(a + c))
    guests = [row(1, no=1, d="/m/x/main"), row(3, no=3, d="/m/x/main"), row(4, no=4, d="/m/x/main"), row(2, no=2, d="/m/x feat y/main"), row(5, no=5, year=1999, d="/m/x feat z/main")]
    check("an album whose songs lie in folders by who sings along stays one", g(guests) == [(5, 1999, "/m/x/main")], g(guests))
    discs = [row(d * 20 + i, no=i, disc=d, d=f"/m/x/box/CD{d}") for d in (1, 2) for i in range(1, 9)] + [row(90 + i, no=i, disc=3, d="/m/x/box 3") for i in range(1, 9)]
    check("so does one with a folder for every disc", g(discs) == [(24, 0, "/m/x/box")] , g(discs))
    slip = a + [row(60, no=4, year=1989, d="/m/x feat y/89")]
    check("one number twice is a slip in the tags, not another copy", len(g(slip)) == 1, g(slip))
    bare = [row(i, d="/m/x/one") for i in range(1, 6)] + [row(10 + i, d="/m/x/two") for i in range(1, 6)]
    check("without track numbers there is nothing to tell by, and it is as before", len(g(bare)) == 1, g(bare))
    half = [row(70 + i, no=i, d="/m/x feat y/again") for i in (11, 12)] + [row(80 + i, no=i, d="/m/x/89 b") for i in range(1, 11)]
    got = g(a + [row(11, no=11, d="/m/x feat y/89"), row(12, no=12, d="/m/x feat y/89")] + half)
    check("two copies that are both spread over folders are put together each for itself", [n for n, _y, _d in got] == [12, 12], got)

    db = Database(os.path.join(R, "copies.db"))
    def into(rows):
        db.upsert_tracks([{**r, "title": str(r["id"]), "mtime": 1, "size": 1} for r in rows])
    into([{**r, "added": 100.0} for r in a]); db.replace_albums(S.group_albums(db.grouping_rows()))
    first = db.albums()[0]["id"]
    db.set_loved("album", first, True)
    db.x("UPDATE tracks SET lufs=-10, peak=-1, scan_ver=3"); db.set_album_loudness(first, -10.0, -1.0)
    into([{**r, "added": 200.0} for r in b]); db.replace_albums(S.group_albums(db.grouping_rows()))
    al = {x["year"]: x for x in db.albums()}
    check("when a second one comes, the first keeps its number, its heart and its loudness", al[1989]["id"] == first and al[1989]["loved"] and al[1989]["lufs"] == -10.0 and al[1991]["id"] != first, al)
    before = {x["id"]: x["key"] for x in db.albums()}
    db.replace_albums(S.group_albums(db.grouping_rows()))
    check("and nothing moves when it is sorted again", {x["id"]: x["key"] for x in db.albums()} == before, before)
    # an index from before, where both were one
    db.x("UPDATE tracks SET album_id=?", (first,)); db.x("DELETE FROM albums WHERE id<>?", (first,)); db.x("UPDATE tracks SET play_count=2 WHERE year=1991")
    db.replace_albums(S.group_albums(db.grouping_rows())); al = {x["year"]: x for x in db.albums()}
    check("an index in which they were one: the heart was for both, and the plays go with their songs", al[1991]["loved"] and al[1989]["loved"] and al[1991]["play_count"] == 18, al)
    db.con.close()


class Shelf:
    """An index with albums in it, for what becomes of them when their files change. Every folder is one album or a copy of one."""
    made = 0

    def __init__(self, **folders):
        Shelf.made += 1
        self.db = Database(os.path.join(R, f"shelf{Shelf.made}.db"))
        for d, k in folders.items():
            self.put(d, **k)

    def put(self, d, n=10, album="White", year=1991, added=1.0, ext="flac", **k):
        self.db.upsert_tracks([dict(path=f"/m/{d}/{i:02}.{ext}", dir=f"/m/{d}", title=f"song {i}", artist="X", album=album, year=year, trackno=i, discno=1, duration=200.0, added=added, mtime=1, size=1, **k) for i in range(1, n + 1)])
        self.sort()

    def sort(self):
        self.db.replace_albums(S.group_albums(self.db.grouping_rows()))

    def drop(self, d, more=""):
        self.db.delete_tracks([r["id"] for r in self.db.q(f"SELECT id FROM tracks WHERE dir=? {more}", (f"/m/{d}",))])

    def tag(self, d, **k):
        for c, v in k.items():
            self.db.x(f"UPDATE tracks SET {c}=? WHERE dir=?", (v, f"/m/{d}"))

    def album(self, d):
        return self.db.q1("SELECT * FROM albums WHERE id=(SELECT album_id FROM tracks WHERE dir=? LIMIT 1)", (f"/m/{d}",))

    def give(self, d, plays=3):
        """A heart, a cover that was fetched, a genre set by hand, and some plays."""
        a = self.album(d)
        self.db.set_loved("album", a["id"], True); self.db.set_album_art(a["id"], "fetched", f"/covers/{d}.jpg")
        self.db.x("INSERT INTO album_genre(key, family, styles, src, updated) VALUES(?,?,'','manual',1)", (a["key"], d))
        self.play(d, plays)

    def play(self, d, times):
        t = self.db.q1("SELECT id, album_id FROM tracks WHERE dir=? LIMIT 1", (f"/m/{d}",))
        for _n in range(times):
            self.db.mark_played(t["id"], t["album_id"])

    def has(self, d):
        a = self.album(d)
        g = self.db.q1("SELECT family FROM album_genre WHERE key=?", (a["key"],))
        return dict(id=a["id"], heart=bool(a["loved"]), cover=a["art_path"], plays=a["play_count"], genre=g and g["family"])


@part("22, and after: what an album was given stays with its songs")
def _():
    both = dict(one=dict(added=1.0), two=dict(added=5.0, year=2021))
    s = Shelf(**both); s.give("two"); s.play("one", 1); was = s.has("two")
    s.drop("one"); s.sort()
    check("the first of two copies is deleted: the other one keeps number, heart, cover, plays and genre", s.has("two") == was, f"{was} {s.has('two')}")
    s = Shelf(**both); s.give("two"); s.play("one", 2); one, two = s.has("one"), s.has("two")
    s.tag("one", album="White (early mix)"); s.sort()
    check("the first one gets another title: both are what they were", (s.has("one"), s.has("two")) == (one, two), f"{one} {s.has('one')} {two} {s.has('two')}")
    s = Shelf(one=dict(n=12), two=dict(year=2021)); s.give("two"); one, two = s.has("one"), s.has("two")
    s.drop("one", "AND trackno>6"); s.sort()
    check("of two that came at the same moment, the longer one becomes the shorter one", (s.has("one"), s.has("two")) == (one, two), f"{one} {s.has('one')} {two} {s.has('two')}")
    s = Shelf(**both); s.give("two"); two = s.has("two")
    s.drop("two"); s.put("two, new name", added=9.0, year=2021)
    check("the folder of a copy is renamed", s.has("two, new name") == two, f"{two} {s.has('two, new name')}")
    s = Shelf(one=dict(ext="mp3")); s.give("one"); one = s.has("one")
    s.drop("one"); s.put("one", added=9.0)
    check("every file of an album is replaced by a better one", s.has("one") == one, f"{one} {s.has('one')}")
    s = Shelf(one=dict(album="Black"), two=dict(album="White")); s.give("two"); s.play("one", 1); one, two = s.has("one"), s.has("two")
    s.tag("one", album="White"); s.tag("two", album="Black"); s.sort()
    check("two albums trade their titles", (s.has("one"), s.has("two")) == (one, two), f"{one} {s.has('one')} {two} {s.has('two')}")
    s = Shelf(**both); s.give("two"); s.play("one", 2)
    s.tag("two", discno=2); s.sort(); got = s.has("one")
    check("two that were no copies after all (their disc numbers are set right): one album, with the heart and all plays", s.has("two") == got and got["heart"] and got["plays"] == 5, got)
    s = Shelf(**both); s.play("one", 3); s.play("two", 1); a, b = s.album("one"), s.album("two")
    s.db.x("UPDATE tracks SET album_id=?", (a["id"],)); s.db.x("DELETE FROM albums WHERE id=?", (b["id"],)); s.db.x("UPDATE albums SET play_count=5 WHERE id=?", (a["id"],))
    s.sort(); got = s.has("one")["plays"], s.has("two")["plays"]
    check("an index in which two copies were one album: the plays go with their songs, and one of a song that is gone stays", got == (4, 1), got)


@part("discs in folders of their own, without disc numbers in the tags")
def _():
    names = {"CD1": 1, "CD 2": 2, "cd02 - Live": 2, "Disc 2": 2, "Disk_3": 3, "Volume 2": 2, "Side 2": 2, "The Wall (Disc 2)": 2, "The Wall [CD1]": 1, "The Wall CD1 (Remaster)": 1,
             "Deluxe Edition (2014) [2CD] Flac": 0, "CD 1990": 0, "Discovery": 0, "Disco 99": 0, "Discipline 10": 0, "Record 12": 0, "ABCD 12": 0, "Hits, Vol. 1": 0, "311": 0}
    got = {n: S.disc_of(os.path.join(R, n)) for n in names}
    check("which disc a folder holds, by its name", got == names, {n: (got[n], names[n]) for n in names if got[n] != names[n]})
    lib, db, n = world("discs", [f"Box/{d}/{i:02}.wav" for d in ("CD1", "CD2") for i in (1, 2, 3)])
    a = db.albums()
    order = [os.path.relpath(t["path"], lib).replace("\\", "/") for t in db.album_tracks(a[0]["id"])]
    check("one album, which plays disc by disc", len(a) == 1 and order == sorted(n) and [t["discno"] for t in db.album_tracks(a[0]["id"])] == [1, 1, 1, 2, 2, 2], order)
    db.con.close()


@part("30: the tags of a large library are read in portions")
def _():
    seen = []
    class Pool(S.ThreadPoolExecutor):
        def map(self, fn, items, **k):
            items = list(items); seen.append(len(items))
            return super().map(fn, items, **k)
    lib = os.path.join(R, "many", "music")
    one = sound(os.path.join(lib, "seed.wav"))
    for i in range(900):
        d = os.path.join(lib, f"{i // 30:02}"); os.makedirs(d, exist_ok=True); shutil.copyfile(one, os.path.join(d, f"{i:04}.wav"))
    db = Database(os.path.join(R, "many", "library.db"))
    with put(S, "ThreadPoolExecutor", Pool):
        s = scan(db, [lib])
    check("never more than 400 at a time, and all of them arrive", max(seen) <= 400 and s["added"] == 901 == db.counts()["tracks"], f"{seen} {s['added']}")
    db.con.close()


# ====================================================================================================== numbers, loudness, search
@part("9: a track's number is never given to another one")
def _():
    db = Database(os.path.join(R, "numbers.db"))
    add = lambda n: db.upsert_tracks([dict(path=f"/m/{n}", dir="/m", title=n, album="A", artist="X", mtime=1, size=1)])
    num = lambda n: db.track_by_path(f"/m/{n}")["id"]
    add("a"); add("b"); gone = num("b")
    db.delete_tracks([gone]); add("x")
    check("the next one gets a new number", num("x") > gone and db.track(gone) is None, f"{gone} {num('x')}")
    high = num("x"); db.delete_tracks([num("a"), high]); add("y")
    check("also when the library was empty in between", num("y") > high, f"{high} {num('y')}")
    keep = num("y"); add("y")
    check("a file that is read again keeps its own", num("y") == keep)
    db.con.close()


def blocks(lufs, n=100):
    """What the measurement keeps of a piece that is as loud as this from beginning to end."""
    bins = array.array("I", [0] * L.HBINS)
    bins[round((lufs - L.HMIN) * 10)] = n
    return zlib.compress(bins.tobytes())


@part("16: the loudness of an album is that of the songs it has")
def _():
    db = Database(os.path.join(R, "albumloud.db"))
    song = lambda i, album="A", size=1: dict(path=f"/m/{i}", dir="/m", title=str(i), album=album, artist="X", trackno=i, mtime=size, size=size, duration=60)
    sum_up = getattr(L, "sum_up", lambda db: None)
    regroup = lambda: (db.replace_albums(S.group_albums(db.grouping_rows())), sum_up(db))
    db.upsert_tracks([song(i) for i in (1, 2, 3)]); regroup(); aid = db.albums()[0]["id"]
    for i, v, pk in ((1, -28.0, -12.0), (2, -27.0, -11.0), (3, -20.0, -4.0)):
        db.set_loudness(i, v, pk, 1.0, blocks(v), None, 3)
    db.set_album_loudness(aid, *L.album_loudness(db.album_hists(aid)))
    now = lambda a=aid: tuple(db.q1("SELECT lufs, peak FROM albums WHERE id=?", (a,)).values())
    near = lambda got, lufs, peak: got[0] is not None and abs(got[0] - lufs) < 0.7 and got[1] == peak
    first = now()
    db.delete_tracks([3]); regroup()
    check("its loudest song was deleted", near(now(), -27.5, -11.0), f"{first} {now()}")
    db.upsert_tracks([song(2, size=77)]); regroup()
    check("one was replaced by another file and is not measured yet: until it is, nothing is said about the album", now() == (None, None), now())
    plan = L.plan(db, db.track(2), "album", -18.0, True, "natural", True)
    check("... the new one is not turned up by what was known of the old one", plan["gain_db"] <= 0 and plan.get("pending"), plan)
    plan = L.plan(db, db.track(1), "album", -18.0, True, "natural", True)
    check("... and the other one goes by its own loudness", plan["gain_db"] == 10.0, plan)
    db.set_loudness(2, -25.0, -9.0, 1.0, blocks(-25.0), None, 3); sum_up(db)
    check("once it is measured, the album has a loudness again", near(now(), -26.3, -9.0), now())
    db.upsert_tracks([song(2, "B", 77)]); regroup()
    b = next(a["id"] for a in db.albums() if a["title"] == "B")
    check("one went to another album: both have the loudness of what is in them now", near(now(), -28.0, -12.0) and near(now(b), -25.0, -9.0), f"{now()} {now(b)}")
    db.con.close()


@part("17: a file that was replaced while it was being measured")
def _():
    db = Database(os.path.join(R, "late.db"))
    f = sound(os.path.join(R, "late", "a.wav"))
    add = lambda size: db.upsert_tracks([dict(path=f, dir=os.path.dirname(f), title="a", album="A", artist="X", mtime=size, size=size, duration=60)])
    add(10); db.replace_albums(S.group_albums(db.grouping_rows()))
    res = dict(lufs=-12.0, peak=-3.0, lra=1.0, hist=None, prof=None, ver=3)
    runs = []
    def measure(*_a):
        if not runs:
            add(100)                        # a library check finds the new file in the middle of it
        runs.append(1)
        return dict(res, lufs=-12.0 if len(runs) == 1 else -7.0)
    m = L.LoudnessScanner(db); m.n = 1
    with put(L, "measure", measure), put(L, "FFMPEG", L.FFMPEG or "ffmpeg"):
        ended = threading.Event(); m.ended = lambda away: ended.set()
        m.start(); ended.wait(20)
    t = db.q1("SELECT size, scan_ver, lufs FROM tracks")
    check("what was heard of the old one is not written to the new one, which is measured itself", t == {"size": 100, "scan_ver": 3, "lufs": -7.0} and len(runs) == 2, f"{t} {len(runs)}")
    db.con.close()


@part("26: %, _ and \\ in a search are themselves")
def _():
    db = Database(os.path.join(R, "signs.db"))
    names = ["100% Pure", "1000 Pure", "snake_case", "snakes case", "back\\slash", "backslash"]
    db.upsert_tracks([dict(path=f"/m/{i}", dir=f"/m/{i}", title=n, album=n, artist=n, albumartist=n, mtime=1, size=1) for i, n in enumerate(names)])
    db.replace_albums(S.group_albums(db.grouping_rows()))
    got = {q: (sorted(t["title"] for t in db.search_tracks(q)), sorted(a["title"] for a in db.albums(search=q)), sorted(a["name"] for a in db.artists(search=q))) for q in ("100%", "e_c", "k\\s", "%", "pure")}
    want = {"100%": names[:1], "e_c": names[2:3], "k\\s": names[4:5], "%": names[:1], "pure": sorted(names[:2])}
    check("in tracks, albums and artists", got == {k: (v, v, v) for k, v in want.items()}, got)
    db.con.close()


# ====================================================================================================== playlist files
@part("8: a playlist cannot make Mewsic call other computers")
def _():
    db = Database(os.path.join(R, "lists.db")); base = os.path.join(R, "lists"); os.makedirs(base)
    f = os.path.join(base, "list.m3u8")
    far = ["\\\\evil\\share\\song.flac", "//evil/share/song2.flac", "file://evil/share/song3.flac", "\\\\?\\UNC\\evil\\share\\song4.flac"]
    open(f, "w", encoding="utf-8").write("\n".join(["#EXTM3U"] + far + ["here.flac", "\\\\nas\\music\\own.flac"]) + "\n")
    asked = []
    real = os.path.isfile
    who = (lambda: put(plat, "other_computer", lambda p: p[2:].split("/")[0] if p.startswith("//") else "")) if not WIN and hasattr(plat, "other_computer") else contextlib.nullcontext
    roots = ["\\\\nas\\music"] if WIN else ["//nas/music"]
    with who(), put(os.path, "isfile", lambda p: (asked.append(str(p)), real(p) if "evil" not in str(p) and "nas" not in str(p) else False)[1]):
        try:
            m = plfiles.match(db, f, plfiles.Matcher(db, roots))
        except TypeError:
            m = plfiles.match(db, f, plfiles.Matcher(db))
    calls = [p for p in asked if "evil" in p and (WIN or p.startswith("//"))]
    check("none of the files on a computer nobody knows is asked for", not calls, calls)
    check("... they are in the list of what was not found, with the reason", sum(x.startswith("On another computer") for x in m["missing"]) >= (4 if WIN else 2) and m["total"] == 6, m["missing"])
    check("a file beside the playlist, and one on the computer the music is on, are asked for as before", any(p.endswith("here.flac") for p in asked) and any("nas" in p for p in asked), asked)
    if WIN:
        got = [plat.other_computer(p) for p in ("C:\\Music\\a.flac", "\\\\NAS\\m\\a.flac", "//nas/m/a.flac", "\\\\?\\C:\\m\\a.flac", "\\\\?\\UNC\\Nas\\m\\a.flac", "m\\a.flac")]
        check("which paths are on another computer", got == ["", "nas", "nas", "", "nas", ""], got)
    db.con.close()


# ====================================================================================================== backups
def index(path, n, name="T"):
    db = Database(path)
    db.upsert_tracks([dict(path=f"/m/{i}", dir="/m", title=f"{name}{i}", album="A", artist="X", mtime=1, size=1) for i in range(n)])
    db.replace_albums(S.group_albums(db.grouping_rows()))
    db.close(); db.con.close()


def house(name, n=3):
    d = os.path.join(R, name); data, bk = os.path.join(d, "data"), os.path.join(d, "backups")
    os.makedirs(data); os.makedirs(bk); index(os.path.join(data, "library.db"), n)
    return data, bk


def tracks(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    finally:
        c.close()


@part("5: a backup whose index cannot be opened is refused before anything is replaced")
def _():
    data, bk = house("foreign")
    def archive(name, make):
        db = os.path.join(R, "foreign", "x.db")
        if os.path.exists(db):
            os.remove(db)
        c = sqlite3.connect(db); make(c); c.commit(); c.close()
        p = os.path.join(bk, B.PREFIX + name + B.SUFFIX)
        with tarfile.open(p, "w:gz") as t:
            t.add(db, arcname="library.db")
        return p
    bad = archive("2026-01-01_0000", lambda c: c.execute("CREATE TABLE tracks(id INTEGER PRIMARY KEY)"))
    said = ""
    try:
        B.prepare_restore(bad, data)
    except Exception as e:
        said = str(e)
    check("an index that is sound but not Mewsic's", "can open" in said and not os.path.isdir(os.path.join(data, B.PENDING)) and not os.path.isdir(os.path.join(data, B.PENDING + ".tmp")), said)
    check("... nothing comes at the next start, and the library is as it was", B.apply_pending(data, bk) is None and tracks(os.path.join(data, "library.db")) == 3)
    old = archive("2026-01-02_0000", lambda c: c.executescript("""CREATE TABLE tracks(id INTEGER PRIMARY KEY, path TEXT UNIQUE, dir TEXT, mtime REAL, size INTEGER, title TEXT, artist TEXT, albumartist TEXT, album TEXT,
        album_id INTEGER, trackno INTEGER, discno INTEGER, year INTEGER, genre TEXT, composer TEXT, duration REAL, samplerate INTEGER, bits INTEGER, channels INTEGER, codec TEXT, bitrate INTEGER, added REAL,
        play_count INTEGER DEFAULT 0, last_played REAL, skip_count INTEGER DEFAULT 0, has_art INTEGER DEFAULT 0, lufs REAL, peak REAL, lra REAL, hist BLOB, prof BLOB, scan_ver INTEGER DEFAULT 0);
        CREATE TABLE albums(id INTEGER PRIMARY KEY, key TEXT UNIQUE, title TEXT, artist TEXT, sort TEXT, year INTEGER, genre TEXT, dir TEXT, ntracks INTEGER, duration REAL, added REAL, art_src TEXT, art_path TEXT,
        art_ver INTEGER DEFAULT 0, lufs REAL, peak REAL, last_played REAL, play_count INTEGER DEFAULT 0);
        CREATE TABLE playlists(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, rule TEXT, created REAL, pos INTEGER DEFAULT 0); CREATE TABLE playlist_items(playlist_id INTEGER, pos INTEGER, track_id INTEGER);
        CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT); INSERT INTO tracks(path, title) VALUES('/m/old', 'Old');"""))
    info = B.prepare_restore(old, data); note = B.apply_pending(data, bk)
    db = Database(os.path.join(data, "library.db")); n = [t["title"] for t in db.q("SELECT title FROM tracks")]; db.con.close()
    check("one from the first version is restored all the same", info["tracks"] == 1 and n == ["Old"] and note.startswith("Restored"), f"{info} {note}")
    check("... as one file, with nothing beside it", not [f for f in os.listdir(os.path.join(data, B.KEPT, os.listdir(os.path.join(data, B.KEPT))[0])) if f.startswith("restore")], os.listdir(data))


@part("11: a backup without a queue does not get the queue of the library it replaces")
def _():
    data, bk = house("queueless")
    b = B.make(bk, "manual", data)
    json.dump({"ids": [1, 2]}, open(os.path.join(data, "session.json"), "w")); json.dump({"cur": 1}, open(os.path.join(data, "position.json"), "w"))
    B.prepare_restore(b["path"], data); said = B.apply_pending(data, bk)
    there = [f for f in ("session.json", "position.json") if os.path.exists(os.path.join(data, f))]
    kept = os.listdir(os.path.join(data, B.KEPT))[0]
    check("the old queue is put aside with the old index", not there and os.path.exists(os.path.join(data, B.KEPT, kept, "session.json")), f"{there} {said}")
    # and comes back if the restore does not go through
    data, bk = house("queueless2"); b = B.make(bk, "manual", data)
    json.dump({"ids": [1, 2]}, open(os.path.join(data, "session.json"), "w"))
    B.prepare_restore(b["path"], data)
    real = plat.replace
    def fail(a, z):
        if os.path.basename(z) == "library.db" and B.PENDING in a:
            raise OSError(28, "No space left on device")
        return real(a, z)
    with put(plat, "replace", fail):
        said = B.apply_pending(data, bk)
    check("a restore that fails leaves it where it was", "as it was before" in said and json.load(open(os.path.join(data, "session.json")))["ids"] == [1, 2], said)


@part("12: backups made within one minute")
def _():
    data, bk = house("minute")
    real = time.strftime
    with put(time, "strftime", lambda f, *a: real(f, *(a or (time.localtime(1_790_000_000),)))):        # the clock stands still
        made = []
        for i in range(5):
            db = Database(os.path.join(data, "library.db")); db.set_meta("which", i); db.close(); db.con.close()
            b = B.make(bk, "", data); made.append((b["name"], os.path.exists(b["path"]))); time.sleep(0.02)
    def which(p):
        with tarfile.open(p) as t:
            t.extract("library.db", os.path.join(R, "minute", "x"), **({"filter": "data"} if sys.version_info >= (3, 12) else {}))
        c = sqlite3.connect(os.path.join(R, "minute", "x", "library.db")); v = json.loads(c.execute("SELECT value FROM meta WHERE key='which'").fetchone()[0]); c.close()
        return v
    left = [which(b["path"]) for b in B.list_backups(bk)]
    check("each one is there when it is said to be made", all(x for _n, x in made), made)
    check("the newest stay, and the newest is first in the list", left[0] == 4 and left == sorted(left, reverse=True), left)
    names = [B.PREFIX + x + B.SUFFIX for x in ("2026-12-31_1530", "2026-12-31_1530-2", "2026-12-31_1530-manual-3", "2026-12-31_1530-before-2.4.2", "2026-12-31_1530-before-2.4.2-2")]
    d = os.path.join(R, "minute", "names"); os.makedirs(d); [open(os.path.join(d, n), "w").close() for n in names]
    got = sorted(b["label"] for b in B.list_backups(d))
    check("the number of one is not taken for what it was made for", got == ["before-2.4.2", "before-2.4.2", "daily", "daily", "manual"], got)


@part("13: a folder with #, % or ? in its name")
def _():
    for name in ("mix#2", "50%25 off", "a%20b") + (() if WIN else ("what?mode=rw",)):
        data, bk = house(name, 4)
        b = B.make(bk, "manual", data)
        db = sqlite3.connect(os.path.join(data, "library.db")); db.execute("PRAGMA user_version=1"); db.commit(); db.close()
        u = B.before_upgrade(data, bk, 13, "before-x")
        beside = sorted(os.listdir(os.path.join(R)))
        check(f"{name}: a backup and one before an upgrade hold what is there", b["tracks"] == 4 and u and u["tracks"] == 4 and b["measured"] == 0, f"{b} {u}")
        B.prepare_restore(b["path"], data); said = B.apply_pending(data, bk)
        check(f"{name}: and a restore works", said.startswith("Restored") and tracks(os.path.join(data, "library.db")) == 4 and sorted(os.listdir(R)) == beside, said)


@part("29: which licenses may go into the Windows build")
def _():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    import bundle
    yes = ("spdx:MIT", "spdx:LGPL-2.1-or-later OR MPL-1.1", "MIT AND BSD-3-Clause", "(MIT OR GPL-3.0-only) AND Zlib", "Apache-2.0 WITH LLVM-exception", "spdx:MIT  spdx:ISC", "PublicDomain", "LGPL")
    no = ("MIT AND LicenseRef-Unknown", "GPL-3.0-or-later", "spdx:MIT  spdx:AGPL-3.0-only", "custom", "", "MIT AND", "NOT-MIT", "(MIT AND GPL-3.0-only) OR Proprietary", "BSD-3-Clause AND GPL-2.0-or-later")
    got = [x for x in yes if not bundle.may_go_in(x)] + [x for x in no if bundle.may_go_in(x)]
    check("all of a license line counts, not only the part that is known", not got, got)


# ====================================================================================================== settings
@part("7: a saved window that is not one")
def _():
    for bad in ([1000, 700, False, 0], [1000, 700], [-5, 700, False], [1000, 10 ** 9, False], [float("nan"), 700, False], [float("inf"), 700, True]):
        p = os.path.join(R, "settings-x.json"); json.dump({"window": bad, "volume": 0.5}, open(p, "w"))
        w = config.Settings(p).get("window")
        if not check(f"{bad}: the usual size", isinstance(w, list) and len(w) == 3 and w == config.DEFAULTS["window"], w):
            break
    json.dump({"window": [1000, 700, True]}, open(p, "w"))
    check("a good one is taken", config.Settings(p).get("window") == [1000, 700, True])
    open(p, "w").write('{"volume": Infinity, "zoom_main": NaN}')
    s = config.Settings(p)
    check("no setting is endless or not a number", s.get("volume") == config.DEFAULTS["volume"] and s.get("zoom_main") == config.DEFAULTS["zoom_main"])


# ====================================================================================================== the queue and the player
LIB = os.path.join(R, "songs")
for a, (n, sec) in {"Alpha": (3, 6.0), "Beta": (2, 6.0)}.items():
    for i in range(1, n + 1):
        sound(os.path.join(LIB, a, f"{i:02}.wav"), sec, 300.0 + 50 * i, 32000)
c = CORE.Core(); db, s, p = c.db, c.settings, c.player
loop = GLib.MainLoop()
notes, lines = [], []
c.connect("notice", lambda _c, t, k: (notes.append(t), lines.append(c.notice_line)))


def run(ms):
    GLib.timeout_add(int(ms), loop.quit); loop.run()


def until(cond, limit=15.0, step=25):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < limit:
        run(step)
    return bool(cond())


s.set("leveling_mode", "off"); s.set("repeat", "off"); s.set("shuffle", False); s.set("endless", "off")
s.set("library_dirs", [LIB]); c.rescan(quiet=True)
group("the collection for the queue")
check("it is read", until(lambda: db.val("SELECT COUNT(*) FROM tracks") == 5 and not c.scanner.running, 60), db.val("SELECT COUNT(*) FROM tracks"))
TA = db.q("SELECT id FROM tracks WHERE dir=? ORDER BY path", (os.path.join(LIB, "Alpha"),)); TA = [db.track(t["id"]) for t in TA]
TB = db.q("SELECT id FROM tracks WHERE dir=? ORDER BY path", (os.path.join(LIB, "Beta"),)); TB = [db.track(t["id"]) for t in TB]
SESSION, POSITION = config.data_path("session.json"), config.data_path("position.json")


@part("23: Play on a list with nothing in it")
def _():
    c.play_tracks(TA); until(lambda: p.state == "playing"); c.remove([c.items[2]["qid"]])
    was, und = [i["qid"] for i in c.items], c.undo_what()
    del notes[:], lines[:]
    c.play_tracks([]); run(100)
    check("the queue, what plays and Undo are as they were", [i["qid"] for i in c.items] == was and p.state == "playing" and c.undo_what() == und and und, f"{len(c.items)} {p.state} {c.undo_what()!r}")
    check("and it says why nothing happens", any("nothing" in n.lower() for n in notes) and True in lines, notes)
    c.clear()
    check("Clear still clears", not c.items and p.state == "stopped" and bool(c.undo_what()))


@part("24: a song that is left for another list, or taken out of the queue, is counted like any other")
def _():
    plays = lambda i: db.track(i)["play_count"]
    def left(how, at):
        db.x("UPDATE tracks SET play_count=0, skip_count=0")
        c.play_tracks(TA); until(lambda: p.state == "playing" and c._started_at)
        with put(p, "position", lambda: at):
            how()
        return plays(TA[0]["id"])
    more = lambda: c.play_tracks(TB)
    check("another list is started after more than half of it", left(more, 4.0) == 1)
    check("... after a second of it: not a play", left(more, 1.0) == 0)
    check("the song is taken out of the queue", left(lambda: c.remove([c.cur]), 4.0) == 1)
    check("the queue is cleared", left(c.clear, 4.0) == 1)
    def undone():
        c.undo()
    db.x("UPDATE tracks SET play_count=0")
    c.play_tracks(TB[:1]); until(lambda: p.state == "playing"); c.enqueue(TA[:1]); c.play_qid(c.items[-1]["qid"]); until(lambda: c._started_at and c.current()["t"]["id"] == TA[0]["id"])
    with put(p, "position", lambda: 4.0):
        undone()
    check("its coming into the queue is undone", plays(TA[0]["id"]) == 1, plays(TA[0]["id"]))
    check("played to its end and followed by the next: once", left(lambda: c._credit_current(finished=True) or c.play_tracks(TB), 4.0) == 1)
    c.clear()


@part("19: a song that cannot be played, with Repeat one on")
def _():
    c.play_tracks(TA); until(lambda: p.state == "playing"); s.set("repeat", "one")
    bad = c.cur; started = []
    with put(p, "play", lambda plan, **k: started.append(plan["qid"])):
        c._on_error(p, "a made-up error", dict(qid=bad, track=c.current()["t"]))
    check("the next one is played, not this one again", started == [c.items[1]["qid"]], f"{started} {[i['qid'] for i in c.items]}")
    s.set("repeat", "off"); c.clear()


@part("18: an error that comes after another song was started")
def _():
    errors, hand = [], p.connect("error", lambda _p, m, plan: errors.append(plan["track"]["title"]))
    real = P.lacking
    with put(P, "lacking", lambda plan: "a made-up decoder" if plan["track"]["id"] == TA[0]["id"] else real(plan)):
        c.play_tracks(TA[:1]); c.play_tracks(TB)
        run(600)
        check("the one that was started plays on", p.state == "playing" and c.current()["t"]["id"] == TB[0]["id"] and not errors, f"{p.state} {errors}")
        c.play_tracks(TA[:1]); p.stop(); run(200)
        check("stopped at once: no error either", not errors, errors)
        c.play_tracks(TA); run(600)
        check("a song that nothing can read is still passed over", errors == [TA[0]["title"]] and c.current()["t"]["id"] == TA[1]["id"], f"{errors} {c.current()['t']['title']}")
    p.disconnect(hand); c.clear()


@part("15: the tone controls never push the loudest note over the edge")
def _():
    peaks = []
    def listen():
        def probe(_pad, info):
            b = info.get_buffer(); v = array.array("f", b.extract_dup(0, b.get_size()))
            peaks.append(max(max(v), -min(v)) if len(v) else 0.0)
            return Gst.PadProbeReturn.OK
        p.eq.get_static_pad("src").add_probe(Gst.PadProbeType.BUFFER, probe)
    flat = [0.0] * 10
    s.set("tone_bands", flat); s.set("tone_on", True)
    one = sound(os.path.join(R, "tone", "a.wav"), 30.0, 947.0, 32000)
    c.open_files([one]); until(lambda: p.state == "playing"); listen(); run(700)
    base = max(peaks); gain = lambda: p.gain_at(p.position() + 1)
    def move(*steps, every=0):
        del peaks[:]
        for b in steps:
            s.set("tone_bands", b)
            if every:
                run(every)
        run(900)
        return max(peaks)
    up = flat[:5] + [12.0] + flat[6:]
    check("the tone is there, at full scale", 0.9 < base <= 1.0, f"{base:.3f}")
    got = move(up)
    check("a band goes all the way up: it is never louder than it was", got <= base + 0.02 and gain() < 0.3, f"{got:.3f}, gain {gain():.3f}")
    got = move(flat)
    check("and down again: neither", got <= base + 0.02 and gain() > 0.95, f"{got:.3f}, gain {gain():.3f}")
    drag = [flat[:5] + [x / 2] + flat[6:] for x in range(0, 25)]
    got = move(*drag, every=16)
    check("drawn up with the mouse, a step every 16 ms: nor then", got <= base + 0.02 and p.bands_set == up and gain() < 0.3, f"{got:.3f}, gain {gain():.3f}, {p.bands_set[5]}")
    got = move(flat, up, flat, up, flat, every=40)
    check("up and down and up in quick turns: nor then, and the last word counts", got <= base + 0.02 and p.bands_set == flat and gain() > 0.95, f"{got:.3f}, gain {gain():.3f}, {p.bands_set[5]}")
    c.toggle(); until(lambda: p.state == "paused"); del peaks[:]
    s.set("tone_bands", up); run(300); c.toggle(); run(900)
    check("moved while it was paused: when it goes on, nor then", p.state == "playing" and max(peaks) <= base + 0.02 and p.bands_set == up, f"{max(peaks):.3f}")
    s.set("tone_on", False); until(lambda: p.state == "playing"); run(300)
    check("switched off: the equalizer is out of the path, and the level is back", p.eq is None and gain() > 0.95, gain())
    del peaks[:]
    s.set("tone_on", True); listen(); until(lambda: len(peaks) > 20, 5)
    check("switched on with a band up: nor then", p.eq is not None and max(peaks) <= base + 0.02 and gain() < 0.3, f"{max(peaks):.3f}, gain {gain():.3f}")
    s.set("tone_on", False); s.set("tone_bands", flat); c.clear()


@part("20: a sample rate that somebody else has asked for")
def _():
    now, wrote = ["48000"], []
    def tool(cmd, *_a, **_k):
        if len(cmd) > 2:
            wrote.append(cmd[2]); now[0] = cmd[2]
        return f"update: id:0 key:'clock.force-rate' value:'{now[0]}'"
    with put(P, "_run", tool):
        r = P.ForcedRate(os.path.join(R, "rate.json"), ["tool", "key"])
        r.set(44100, wait=5); now[0] = "96000"
        r.set(88200, wait=5); r.set(44100, wait=5)
        check("is left alone, also by the songs after that", wrote == ["44100"] and now[0] == "96000", f"{wrote} {now}")
        r.set(0, wait=5)
        check("... and when Mewsic stops", wrote == ["44100"] and not os.path.exists(r.note), wrote)
        now[0] = "0"; r.set(88200, wait=5); r.set(0, wait=5)
        check("once nobody asks for one any more, Mewsic follows its songs again and gives the rate back", wrote == ["44100", "88200", "0"], wrote)


@part("4 and 25: saving a playlist file")
def _():
    d = os.path.join(R, "saved"); os.makedirs(d); f = os.path.join(d, "mine.m3u8")
    c.export_m3u(TA, f); first = open(f, "rb").read()
    check("it is written", [e["path"] for e in plfiles.read(f)[1]] == [t["path"] for t in TA], first[:200])
    del notes[:]
    try:
        c.export_m3u([TA[0], dict(TA[1], duration=float("inf"))], f)
    except Exception as e:
        notes.append(f"{type(e).__name__} came out of it")
    check("something goes wrong halfway: the old file is as it was, and it is said", open(f, "rb").read() == first and any("could not be saved" in n for n in notes) and os.listdir(d) == ["mine.m3u8"], f"{notes} {os.listdir(d)}")
    with put(plat, "replace", lambda a, b: (_ for _ in ()).throw(OSError(28, "No space left on device"))):
        del notes[:]
        try:
            c.export_m3u(TB, f)
        except Exception as e:
            notes.append(f"{type(e).__name__} came out of it")
    check("a full disk: the same", open(f, "rb").read() == first and any("No space" in n for n in notes) and os.listdir(d) == ["mine.m3u8"], f"{notes} {os.listdir(d)}")
    song = sound(os.path.join(d, "song.wav")); size = os.path.getsize(song)
    c.export_m3u(TA, song)
    check("a song chosen by mistake is not written over", os.path.getsize(song) == size, notes[-1:])
    c.export_m3u(TB, f)
    check("a playlist that is there is replaced when all went well", [e["path"] for e in plfiles.read(f)[1]] == [t["path"] for t in TB])
    if not WIN:
        os.chmod(f, 0o640); c.export_m3u(TA, f)
        check("... and keeps its permissions", os.stat(f).st_mode & 0o777 == 0o640, oct(os.stat(f).st_mode))
        os.symlink("mine.m3u8", os.path.join(d, "link.m3u8")); c.export_m3u(TB, os.path.join(d, "link.m3u8"))
        check("a link stays a link: what it leads to is written", os.path.islink(os.path.join(d, "link.m3u8")) and len(plfiles.read(f)[1]) == len(TB))
        os.symlink("song.wav", os.path.join(d, "sly.m3u8")); c.export_m3u(TB, os.path.join(d, "sly.m3u8"))
        check("... unless that is a song", os.path.getsize(song) == size)
        odd = [os.path.join(d, n) for n in ("line\nbreak.flac", "car\rriage.flac", "space at the end.flac ", "a#b%20c.flac", "sep\u2028arator.flac")]
        c.export_m3u([dict(TA[0], path=o) for o in odd], f)
        check("names with a line break or a space at the end come back as they were", [plfiles.full_path(e, d) for e in plfiles.read(f)[1]] == odd, open(f, encoding="utf-8").read())


@part("6, 10: a queue that was saved, and what can have happened to its files")
def _():
    def load():
        c.items, c.order, c.cur, c.resume_pos, c.source = [], [], None, 0.0, ""
        c._load_session()
        return [i["t"]["id"] for i in c.items], c.current()["t"]["id"] if c.current() else None, c.resume_pos
    a, b, x = (t["id"] for t in TA)
    def save(ts, at, sec):
        c.set_queue(ts, play=False); c.cur = c.order[at]; c.resume_pos = sec; c.save_session()
    save(TA, 1, 35.0)
    check("it comes back as it was", load() == ([a, b, x], b, 35.0), load())
    old = open(POSITION, "rb").read()
    save([TA[2], TA[0], TA[1]], 0, 5.0); open(POSITION, "wb").write(old)
    check("a spot from another queue of the same length is not taken", load() == ([x, a, b], None, 0.0), load())
    json.dump({"ids": [a, b, x], "order": [2, 0, 1]}, open(SESSION, "w")); json.dump({"cur": 2, "n": 3, "pos": 7.5}, open(POSITION, "w"))
    check("the two files as versions before this one wrote them", load() == ([a, b, x], x, 7.5) and [c.item(q)["t"]["id"] for q in c.order] == [x, a, b], load())
    json.dump({"ids": [a, 999999, x], "order": [2, 1, 0]}, open(SESSION, "w")); json.dump({"cur": 2, "n": 3, "pos": 7.5}, open(POSITION, "w"))
    check("a song that has left the library since is left out, and the rest stays, in its order", load() == ([a, x], x, 7.5) and [c.item(q)["t"]["id"] for q in c.order] == [x, a], load())
    for what, text in (("a number that is far too large", json.dumps({"ids": [2 ** 64], "order": [0]})), ("an order that is none", json.dumps({"ids": [a, b], "order": [999, 1]})), ("an order with a place twice", json.dumps({"ids": [a, b], "order": [0, 0]})),
                       ("not a list", json.dumps({"ids": 7})), ("not a queue at all", "[1, 2]"), ("words for numbers", json.dumps({"ids": ["x", a], "order": ["y", 0], "auto": ["z"], "outside": [{"id": "q"}], "albums": [3]})), ("cut off", '{"ids": [1, 2'), ("empty", "")):
        open(SESSION, "w").write(text)
        try:
            load(); fine = len(c.order) == len(c.items)
            if c.items:
                c.toggle(); fine = fine and until(lambda: p.state == "playing", 5); p.stop()
            check(f"{what}: it starts, and Play works", fine, f"{len(c.items)} {len(c.order)}")
        except Exception as e:
            check(f"{what}: it starts, and Play works", False, f"{type(e).__name__}: {e}")
    json.dump({"ids": [a, b], "order": [0, 1]}, open(SESSION, "w"))
    for bad in ('{"cur": 1, "n": 2, "pos": NaN}', '{"cur": 1, "n": 2, "pos": "x"}', '{"cur": "1", "n": 2}', "[]", ""):
        open(POSITION, "w").write(bad)
        try:
            got = load()
        except Exception as e:
            got = type(e).__name__
        if not check(f"a damaged spot ({bad or 'empty'}) costs the spot and nothing else", got in (([a, b], b, 0.0), ([a, b], None, 0.0)), got):
            break
    c.set_queue([], play=False); c.save_session()


@part("14: the last music folder is taken off the list")
def _():
    s.set("library_dirs", []); c.rescan(); run(300)
    check("a check without any folder takes nothing away (the setting may have been lost)", db.counts()["tracks"] == 5 and not c.scanner.running, db.counts()["tracks"])
    c.leave_library()
    check("the user took it off and agreed: the library is empty", until(lambda: db.counts()["tracks"] == 0 and not c.scanner.running and db.counts()["albums"] == 0, 20), db.counts())
    s.set("library_dirs", [LIB]); c.rescan(quiet=True)
    check("put on the list again, all of it is back", until(lambda: db.counts()["tracks"] == 5 and not c.scanner.running, 20) and max(t["id"] for t in TA + TB) < min(t["id"] for t in db.q("SELECT id FROM tracks")), db.counts())
    old = os.path.getmtime(TA[0]["path"])
    check("... with the dates of its files, as at the first time", abs(db.track_by_path(TA[0]["path"])["added"] - old) < 2, f"{db.track_by_path(TA[0]['path'])['added']} {old}")


c.shutdown()
W.done()
