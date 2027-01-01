"""What must not be lost, tried at the moments it could be: a restore that fails or is cut short at any step, music whose
drive is not connected, playlists and tracks when a write fails, the settings when their file is damaged, missing or cut
short, and the file a playlist names when the library has another one of the same name. Everything in throwaway folders."""
import json, os, shutil, sqlite3, sys, threading, time
import wintest as W
from wintest import ok, group

R = W.fresh("keep")
os.environ["MEWSIC_DATA"] = os.path.join(R, "unused-data"); os.environ["MEWSIC_BACKUPS"] = os.path.join(R, "unused-backups")
os.makedirs(os.environ["MEWSIC_DATA"])
from mew import backup as B, config, plat, plfiles as P, loudness
from mew.db import Database
from mew.scanner import Scanner, missing_now, keep_back
import soundkit


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:700] if extra or not cond else "")


def fails(fn):
    try:
        fn()
    except Exception as e:
        return type(e).__name__
    return ""


def patient(fn, *a):
    """On Windows a folder cannot be moved or removed during the moment something still holds it open: try for a while."""
    for i in range(60):
        try:
            return fn(*a)
        except PermissionError:
            if i == 59:
                raise
            time.sleep(0.05)


class Cut(BaseException):
    """The power going off: nothing after it runs."""


# ====================================================================================================== restore
group("a restore, and everything that can go wrong with one")


def tracks(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    finally:
        c.close()


def world(tag, old=7, new=5, bk=None):
    """A data folder whose index holds `old` tracks, and a backup made when it held `new`."""
    base = os.path.join(R, tag); data = os.path.join(base, "data"); bk = bk or os.path.join(base, "backups")
    shutil.rmtree(base, ignore_errors=True); shutil.rmtree(bk, ignore_errors=True); os.makedirs(data); os.makedirs(bk)
    db = Database(os.path.join(data, "library.db"))
    rows = lambda a, b: [{"path": f"/music/a/{i:03}.flac", "dir": "/music/a", "title": f"T{i}", "artist": "A", "album": "X", "mtime": 1, "size": 1, "added": 1} for i in range(a, b)]
    db.upsert_tracks(rows(0, new))
    json.dump({"ids": [1, 2], "order": [0, 1]}, open(os.path.join(data, "session.json"), "w")); json.dump({"theme": "then"}, open(os.path.join(data, "settings.json"), "w"))
    info = B.make(bk, "manual", data)
    db.upsert_tracks(rows(new, old))
    json.dump({"ids": [3], "order": [0]}, open(os.path.join(data, "session.json"), "w")); json.dump({"theme": "now"}, open(os.path.join(data, "settings.json"), "w"))
    db.close(); db.con.close()
    return data, bk, info["path"]


def state_of(data):
    return (tracks(os.path.join(data, "library.db")) if os.path.exists(os.path.join(data, "library.db")) else None,
            json.load(open(os.path.join(data, "session.json")))["ids"] if os.path.exists(os.path.join(data, "session.json")) else None,
            json.load(open(os.path.join(data, "settings.json")))["theme"] if os.path.exists(os.path.join(data, "settings.json")) else None)


OLD, NEW, NEW_S = (7, [3], "now"), (5, [1, 2], "now"), (5, [1, 2], "then")
kept = lambda data: sorted(os.listdir(os.path.join(data, B.KEPT))) if os.path.isdir(os.path.join(data, B.KEPT)) else []
where_of = lambda said: said.split("kept in ")[-1].split(". Some fetched")[0].rstrip(".")

# what a restore tidies away
data, bk, path = world("tidy")
foreign = ("replaced-000-photos", "replaced-ancient-notes", "replaced-archive", "replaced-2020-01-01_000000")
for name in foreign:
    os.makedirs(os.path.join(bk, name)); open(os.path.join(bk, name, "mine.txt"), "w").write("not Mewsic's")
os.makedirs(os.path.join(data, B.KEPT, "holiday-pictures")); open(os.path.join(data, B.KEPT, "holiday-pictures", "a.jpg"), "w").write("x")
os.makedirs(os.path.join(data, B.KEPT, "2019-01-01_000000")); open(os.path.join(data, B.KEPT, "2019-01-01_000000", "library.db"), "w").write("someone's own copy, without Mewsic's note")
notes, held = [], []
for i in range(4):                                  # four restores in a row, as fast as they go: several within one second
    B.prepare_restore(path, data); notes.append(B.apply_pending(data, bk))
    where = where_of(notes[-1])
    held.append(os.path.isdir(where) and tracks(os.path.join(where, "library.db")) == (7 if i == 0 else 5))
check("folders in the backup folder whose names begin with 'replaced-' are left alone (2.1 deleted all but the newest two of them)", all(os.path.exists(os.path.join(bk, n, "mine.txt")) for n in foreign), os.listdir(bk))
check("so is everything in the folder of replaced files that Mewsic did not put there itself", os.path.exists(os.path.join(data, B.KEPT, "holiday-pictures", "a.jpg")) and os.path.exists(os.path.join(data, B.KEPT, "2019-01-01_000000", "library.db")), kept(data))
mine = [x for x in kept(data) if os.path.exists(os.path.join(data, B.KEPT, x, B.OURS))]
check("four restores within moments of each other: each one's folder was there with the index it replaced, and two are kept in the end", all(held) and len(mine) == 2, f"{held} {mine}")
last = where_of(notes[-1])
check("the folder the last message names is there and holds the index that was replaced", os.path.isdir(last) and tracks(os.path.join(last, "library.db")) == 5 and notes[-1].startswith("Restored"), notes[-1])
check("no folder of replaced files is made in the backup folder any more", not [x for x in os.listdir(bk) if x.startswith("replaced") and x not in foreign] and state_of(data) == NEW, os.listdir(bk))

# a failure at every single step, with and without the settings
real_replace = plat.replace


def run(tag, at, with_settings, kind):
    data, bk, path = world(tag)
    B.prepare_restore(path, data, with_settings=with_settings)
    n = [0]

    def stepping(a, b):
        if not a.endswith(".json.tmp"):                         # the moves of the files themselves, not the notes written beside them
            n[0] += 1
            if n[0] == at:
                raise (OSError(28, "No space left on device") if kind == "fail" else Cut())
        return real_replace(a, b)
    plat.replace = stepping
    try:
        said = B.apply_pending(data, bk)
    except Cut:
        said = None
    finally:
        plat.replace = real_replace
    return data, bk, said, n[0]


for with_settings in (False, True):
    want_new = NEW_S if with_settings else NEW
    data, bk, said, steps = run("count", 10 ** 6, with_settings, "fail")
    check(f"a restore {'with' if with_settings else 'without'} its settings goes through ({steps} moves)", state_of(data) == want_new and said.startswith("Restored") and not os.path.exists(os.path.join(data, B.STATE)), f"{state_of(data)} {said}")
    bad = []
    for at in range(1, steps + 1):
        data, bk, said, _n = run("fail", at, with_settings, "fail")
        st = state_of(data)
        if not (st == OLD and "as it was before" in said and not os.path.exists(os.path.join(data, B.STATE)) and not os.path.isdir(os.path.join(data, B.PENDING)) and not kept(data)):
            bad.append((at, st, said, kept(data)))
        else:
            db = Database(os.path.join(data, "library.db")); good = db.val("SELECT COUNT(*) FROM tracks") == 7 and db.val("PRAGMA integrity_check") == "ok"; db.con.close()
            if not good:
                bad.append((at, "the index does not open as it was"))
    check(f"... a failure at any of its {steps} moves leaves the old library whole, says so, and leaves nothing lying about (2.1 could leave no index at all and say 'Nothing was changed')", not bad, bad[:2])
    bad = []
    for at in range(1, steps + 1):
        data, bk, said, _n = run("cut", at, with_settings, "cut")
        mid = state_of(data)
        said2 = B.apply_pending(data, bk)                      # the next start
        st = state_of(data)
        if not (st == OLD and said2 and "cut short" in said2 and "as it was before" in said2 and not os.path.exists(os.path.join(data, B.STATE)) and not os.path.isdir(os.path.join(data, B.PENDING))):
            bad.append((at, mid, st, said2))
        elif B.apply_pending(data, bk) is not None:
            bad.append((at, "the start after that still found something to do"))
    check("... and cut short at any of them (a power cut), the next start puts the old library back and says what happened", not bad, bad[:2])

# cut short after everything was in place, before the tidying up
data, bk, path = world("late")
B.prepare_restore(path, data)
real_finish = B._finish


def cut(*a, **k):
    raise Cut()


B._finish = cut
try:
    B.apply_pending(data, bk)
except Cut:
    pass
B._finish = real_finish
check("cut short after the last file was in place: the note says that the restore was done", json.load(open(os.path.join(data, B.STATE)))["phase"] == "done" and state_of(data) == NEW, state_of(data))
said = B.apply_pending(data, bk)
check("... and the next start finishes it instead of undoing it", bool(said) and said.startswith("Restored") and state_of(data) == NEW and not os.path.exists(os.path.join(data, B.STATE)) and tracks(os.path.join(where_of(said), "library.db")) == 7, said)

# the index that arrives is not the one that was checked
data, bk, path = world("wrong")
B.prepare_restore(path, data)
note = json.load(open(os.path.join(data, B.PENDING, "restore.json"))); note["tracks"] = 999; json.dump(note, open(os.path.join(data, B.PENDING, "restore.json"), "w"))
said = B.apply_pending(data, bk)
check("an index that does not hold what the backup said is not kept: the old one comes back", state_of(data) == OLD and "as it was before" in said and "999" in said, said)

# putting back fails too
data, bk, path = world("stuck")
B.prepare_restore(path, data)
n = [0]


def from_four(a, b):
    if not a.endswith(".json.tmp"):
        n[0] += 1
        if n[0] >= 4:                                         # from the first new file on, nothing moves any more
            raise OSError(13, "Permission denied")
    return real_replace(a, b)


plat.replace = from_four
said = B.apply_pending(data, bk)
plat.replace = real_replace
aside = os.path.join(data, B.KEPT, json.load(open(os.path.join(data, B.STATE)))["aside"]) if os.path.exists(os.path.join(data, B.STATE)) else ""
check("when the old files cannot be put back either, the message names what is missing and where it is, and the note stays for the next start", "could not be put back" in said and bool(aside) and aside in said and "library.db" in said and tracks(os.path.join(aside, "library.db")) == 7, said)
check("... and Mewsic is told not to open a library in that state", B.in_limbo(data))
said2 = B.apply_pending(data, bk)
check("... the next start puts them back, and the library may be opened again", state_of(data) == OLD and "as it was before" in said2 and not os.path.exists(os.path.join(data, B.STATE)) and not B.in_limbo(data), f"{state_of(data)} {said2}")

# cut short, and the data folder is somewhere else by the next start (the portable kind, carried on a stick)
data, bk, said, _n = run("moved", 4, False, "cut")
there = data + "-elsewhere"; shutil.rmtree(there, ignore_errors=True); patient(os.rename, data, there)
said2 = B.apply_pending(there, bk)
check("cut short, and the data folder has been moved before the next start: put back all the same", state_of(there) == OLD and "as it was before" in said2 and not os.path.exists(os.path.join(there, B.STATE)), f"{state_of(there)} {said2}")
data, bk, said, _n = run("vanished", 4, False, "cut")
st = json.load(open(os.path.join(data, B.STATE)))
os.remove(os.path.join(data, B.KEPT, st["aside"], "library.db")); os.remove(os.path.join(data, "library.db"))
said2 = B.apply_pending(data, bk)
check("cut short, and the old index is nowhere to be found afterwards: that is what it says, not 'as it was before'", "could not be put back" in said2 and "library.db" in said2 and "as it was before" not in said2, said2)

# cut short, and the note about it cannot be read afterwards
for at, want, what in ((2, OLD, "the old index was on its way out"), (4, (5, [3], "now"), "the new index was in, its queue not yet")):
    data, bk, said, _n = run("garbled", at, False, "cut")
    open(os.path.join(data, B.STATE), "w").write("{{{ not what was written")
    said2 = B.apply_pending(data, bk)
    check(f"cut short while {what}, and the note about it cannot be read: whatever is missing from the data folder is put back, and that is said",
          state_of(data) == want and "cannot be read" in said2 and "put back from" in said2 and not B.in_limbo(data) and "as it was before" not in said2, f"{state_of(data)} {said2}")

# covers that cannot be copied back do not undo the restore
data, bk, path = world("covers")
os.makedirs(os.path.join(bk, "covers-and-lyrics", "art")); open(os.path.join(bk, "covers-and-lyrics", "art", "album_1.jpg"), "wb").write(b"x" * 100)
B.prepare_restore(path, data)
real_copy = shutil.copy2


def nocopy(*a, **k):
    raise OSError(28, "No space left on device")


shutil.copy2 = nocopy
said = B.apply_pending(data, bk)
shutil.copy2 = real_copy
check("covers that cannot be copied back: the index is restored all the same, and the message says where the covers still are", state_of(data) == NEW and said.startswith("Restored") and "could not be copied back" in said and os.path.join(bk, "covers-and-lyrics") in said, said)

# the backups on another drive than the data
other = "/dev/shm/mewsic-keep-backups" if os.path.isdir("/dev/shm") and os.stat("/dev/shm").st_dev != os.stat(R).st_dev else None
if other:
    data, bk, path = world("drive", bk=other)
    B.prepare_restore(path, data); said = B.apply_pending(data, bk)
    check("backups on another drive: what is replaced stays on the data's own drive", state_of(data) == NEW and os.stat(where_of(said)).st_dev == os.stat(data).st_dev and not [x for x in os.listdir(bk) if x.startswith("replaced")], said)
    shutil.rmtree(other, ignore_errors=True)
else:
    print("(no second drive here to put the backups on: that part is left out)")

# nothing prepared, and a prepared restore without its index
data, bk, path = world("none")
check("nothing prepared: nothing happens", B.apply_pending(data, bk) is None and state_of(data) == OLD)
B.prepare_restore(path, data); os.remove(os.path.join(data, B.PENDING, "library.db"))
said = B.apply_pending(data, bk)
check("a prepared restore that has lost its index: nothing is touched, and that is what it says", state_of(data) == OLD and said.endswith("Nothing was changed.") and not kept(data) and not os.path.isdir(os.path.join(data, B.PENDING)), said)

# ====================================================================================================== music that is not there
group("music that is not there at the library check")
SEED = soundkit.tone(os.path.join(R, "seed.wav"), 0.3, title="Seed", artist="S", album="One")


def fill(folder, n, tag="t"):
    for i in range(n):
        d = os.path.join(folder, f"album{i // 12:03}"); os.makedirs(d, exist_ok=True)
        shutil.copyfile(SEED, os.path.join(d, f"{tag}{i:04}.wav"))


def shown(m):
    """What the question says: everything but the list of exactly which ones."""
    return {k: v for k, v in m.items() if k != "which"}


def scan(db, dirs, agreed=False):
    """agreed: as after the question before Forget missing tracks, with what it has just shown."""
    done = threading.Event(); out = {}
    Scanner(db).start(dirs, done=lambda s: (out.update(s), done.set()), forget=missing_now(db, dirs)["which"] if agreed else None)
    assert done.wait(180), "the check did not finish"
    return out


def count(db, folder):
    return db.val("SELECT COUNT(*) FROM tracks WHERE substr(path, 1, ?) = ?", (len(os.path.join(folder, "")), os.path.join(folder, "")))


AWAY = os.path.join(R, "away"); os.makedirs(AWAY)
away_name = lambda folder: os.path.join(AWAY, "".join(c if c.isalnum() else "_" for c in folder))


def unplug(folder):
    """What a drive that is not connected leaves behind: the folder itself, with nothing in it. (Its music goes where no music folder is.)"""
    patient(os.rename, folder, away_name(folder)); os.makedirs(folder)


def plug(folder):
    patient(os.rmdir, folder); patient(os.rename, away_name(folder), folder)


for n in (1, 200, 201):
    base = os.path.join(R, f"one{n}"); root = os.path.join(base, "music"); os.makedirs(root); fill(root, n)
    db = Database(os.path.join(base, "library.db")); scan(db, [root])
    ids = [r["id"] for r in db.q("SELECT id FROM tracks ORDER BY path")]
    pid = db.create_playlist("Mine"); db.add_to_playlist(pid, list(reversed(ids)))
    db.x("UPDATE tracks SET play_count=3, lufs=-14.5, scan_ver=?", (loudness.SCAN_VER,))
    unplug(root); s = scan(db, [root])
    was_kept = count(db, root) == n and db.playlist_track_ids(pid) == list(reversed(ids)) and s.get("held") == n and s.get("held_empty") == [root] and s["removed"] == 0
    plug(root); s2 = scan(db, [root])
    back = [r["id"] for r in db.q("SELECT id FROM tracks ORDER BY path")] == ids and db.playlist_track_ids(pid) == list(reversed(ids)) and db.val("SELECT COUNT(*) FROM tracks WHERE play_count=3 AND lufs=-14.5") == n and not s2.get("held")
    check(f"{n} track{'s' if n != 1 else ''} in a folder whose drive is not connected: kept with playlist places and play counts, and all as before once it is back" + (" (2.1 dropped them)" if n <= 200 else ""),
          was_kept and back, f"{s.get('held')} held, {s['removed']} removed, empty {s.get('held_empty')}; after: {count(db, root)} tracks, held {s2.get('held')}")
    db.con.close()

base = os.path.join(R, "two"); big, small = os.path.join(base, "big"), os.path.join(base, "small"); os.makedirs(big); os.makedirs(small); fill(big, 1200, "b"); fill(small, 60, "s")
db = Database(os.path.join(base, "library.db")); scan(db, [big, small])
pid = db.create_playlist("Small ones"); sids = [r["id"] for r in db.q("SELECT id FROM tracks WHERE title IS NOT NULL ORDER BY path") if True]
sids = [r["id"] for r in db.q("SELECT id, path FROM tracks ORDER BY path") if r["path"].startswith(os.path.join(small, ""))]; db.add_to_playlist(pid, sids)
unplug(small); s = scan(db, [big, small])
check("a 60-track second folder in a 1,260-track library, empty: its tracks are kept", count(db, small) == 60 and db.playlist_track_ids(pid) == sids and s.get("held") == 60 and s.get("held_empty") == [small], {k: s.get(k) for k in ("held", "held_empty", "removed")})
m = missing_now(db, [big, small])
check("the question before forgetting names that folder, its number, and that it is empty", shown(m) == {"gone": {small: 60}, "empty": [small], "spared": {}}, m)
s = scan(db, [big, small], agreed=True)
check("Forget missing tracks drops them", count(db, small) == 0 and s["removed"] == 60 and db.playlist_track_ids(pid) == [] and count(db, big) == 1200, s.get("removed"))
plug(small)
patient(shutil.rmtree, os.path.join(big, "album000")); patient(shutil.rmtree, os.path.join(big, "album001"))          # 24 of 1,200
s = scan(db, [big, small])
check("two albums deleted from a folder: dropped at the next check, as before", s["removed"] == 24 and not s.get("held") and count(db, big) == 1176, {k: s.get(k) for k in ("held", "removed")})
for i in range(2, 30):
    patient(shutil.rmtree, os.path.join(big, f"album{i:03}"))                                                 # 336 more: over 200 and over a fifth
s = scan(db, [big, small])
check("336 of a folder's 1,176 tracks missing at once: kept, and not called an empty folder", s.get("held") == 336 and s.get("held_empty") == [] and s["removed"] == 0 and count(db, big) == 1176, {k: s.get(k) for k in ("held", "held_empty", "removed")})
s = scan(db, [big, small], agreed=True)
check("... until Forget missing tracks says they are gone for good", s["removed"] == 336 and count(db, big) == 840)
s = scan(db, [small])
check("a folder taken off the list of music folders: its 840 tracks leave the library at the next check", s["removed"] == 840 and not s.get("held") and count(db, big) == 0 and count(db, small) == 60, {k: s.get(k) for k in ("held", "removed")})
db.con.close()

base = os.path.join(R, "three"); a, b, c = (os.path.join(base, x) for x in "abc"); inner = os.path.join(a, "inner")
for x in (a, b, c):
    os.makedirs(x); fill(x, 300, os.path.basename(x))
os.makedirs(inner); fill(inner, 30, "i")
db = Database(os.path.join(base, "library.db")); scan(db, [a, b, c, inner])
patient(os.rename, b, b + ".away"); s = scan(db, [a, b, c, inner])
check("a music folder that is not there at all: nothing of it is dropped", count(db, b) == 300 and s["removed"] == 0 and s.get("missing_dirs") == [b], {k: s.get(k) for k in ("held", "removed", "missing_dirs")})
os.remove(os.path.join(a, "album000", "a0000.wav"))
m = missing_now(db, [a, b, c, inner])
check("... and the question before forgetting says so: its 300 stay, the one file deleted elsewhere would go", shown(m) == {"gone": {a: 1}, "empty": [], "spared": {b: 300}}, m)
s = scan(db, [a, b, c, inner], agreed=True)
check("... which is exactly what forgetting then does", s["removed"] == 1 and count(db, b) == 300 and count(db, a) == 329, {k: s.get(k) for k in ("held", "removed")})
shutil.copyfile(SEED, os.path.join(a, "album000", "a0000.wav")); scan(db, [a, b, c, inner])
patient(os.rename, b + ".away", b)
unplug(inner); s = scan(db, [a, b, c, inner])
check("a music folder inside another one, empty: its own 30 tracks are kept, judged on its own", s.get("held") == 30 and s.get("held_empty") == [inner] and count(db, inner) == 30 and count(db, a) == 330, {k: s.get(k) for k in ("held", "held_empty", "removed")})
plug(inner)
for x in (a, b, c):
    for i in range(13):
        patient(shutil.rmtree, os.path.join(x, f"album{i:03}"))                                               # 156 of each folder's 300: under 200 each, 468 together
s = scan(db, [a, b, c, inner])
check("three folders each losing 156 tracks at once (468 of 930): kept, as a large part of the whole library", s.get("held") == 468 and s["removed"] == 0, {k: s.get(k) for k in ("held", "removed")})
db.con.close()

base = os.path.join(R, "four"); a, b = os.path.join(base, "a"), os.path.join(base, "b")
os.makedirs(a); os.makedirs(b); fill(a, 260, "a"); fill(b, 40, "b")
db = Database(os.path.join(base, "library.db")); scan(db, [a, b])
os.makedirs(os.path.join(b, "from-a"))
for d in sorted(os.listdir(a)):
    patient(os.rename, os.path.join(a, d), os.path.join(b, "from-a", d))                             # everything from one music folder into the other
s = scan(db, [a, b])
check("a music folder emptied into another one: that is a move, not a missing drive, so its old entries go and the new ones come, with no doubles left behind",
      not s.get("held") and s["removed"] == 260 and s["added"] == 260 and count(db, a) == 0 and count(db, b) == 300, {k: s.get(k) for k in ("held", "held_empty", "removed", "added")})
for d in sorted(os.listdir(os.path.join(b, "from-a")))[:12]:
    patient(shutil.rmtree, os.path.join(b, "from-a", d))                                                      # 144 of them deleted, and the rest
os.makedirs(os.path.join(b, "kept"))
for d in sorted(os.listdir(os.path.join(b, "from-a"))):
    patient(os.rename, os.path.join(b, "from-a", d), os.path.join(b, "kept", d))                     # ... moved one folder over
s = scan(db, [a, b])
check("half of a folder's missing tracks found elsewhere, half nowhere: that could be a drive after all, they are kept", s.get("held") == 260 and s["removed"] == 0, {k: s.get(k) for k in ("held", "removed", "added")})
db.con.close()

have = {f"/m/x/{i}.flac": (i, 0, 0) for i in range(10)}; have.update({f"/old/{i}.flac": (100 + i, 0, 0) for i in range(5)})
keep, empty = keep_back(have, {f"/m/x/{i}.flac" for i in range(8)}, {8, 9, 100, 101, 102, 103, 104}, ("/m/",))
check("two of ten gone from a folder that still holds music, and five that are in no music folder any more: none of them kept", keep == set() and empty == [], f"{keep} {empty}")

# ====================================================================================================== playlists and tracks
group("playlists and tracks: all of a change or none of it")
db = Database(os.path.join(R, "library.db"))
db.upsert_tracks([{"path": f"/m/a/{i:02}.flac", "dir": "/m/a", "title": f"T{i}", "artist": "A", "album": "X", "mtime": 1, "size": 100 + i, "added": 1} for i in range(1, 9)])
ids = [r["id"] for r in db.q("SELECT id FROM tracks ORDER BY path")]
pid = db.create_playlist("Mine"); db.set_playlist_items(pid, ids[:5])
why = fails(lambda: db.set_playlist_items(pid, [ids[7], ids[6], object(), ids[5]]))
check("a new list that cannot be written leaves the playlist as it was (2.1 left it empty)", bool(why) and db.playlist_track_ids(pid) == ids[:5], f"{why}: {db.playlist_track_ids(pid)}")
db.set_playlist_items(pid, [ids[4], ids[0], ids[0], ids[2]])
check("a new list that can be written replaces it, in order, repeats included", db.playlist_track_ids(pid) == [ids[4], ids[0], ids[0], ids[2]])
db.set_playlist_items(pid, ids[:5])
db.x(f"CREATE TRIGGER boom BEFORE DELETE ON playlist_items WHEN old.track_id = {ids[2]} BEGIN SELECT RAISE(ABORT, 'no'); END")
why = fails(lambda: db.delete_tracks([ids[0], ids[2]]))
check("tracks whose playlist places cannot be removed are not removed either", bool(why) and db.val("SELECT COUNT(*) FROM tracks") == 8 and db.playlist_track_ids(pid) == ids[:5], f"{why}: {db.val('SELECT COUNT(*) FROM tracks')} tracks, list {db.playlist_track_ids(pid)}")
why = fails(lambda: db.delete_playlist(pid))
check("a playlist whose entries cannot be removed is not removed either", bool(why) and bool(db.playlist(pid)) and db.playlist_track_ids(pid) == ids[:5], why)
db.x("DROP TRIGGER boom")
db.x("UPDATE tracks SET loved=5 WHERE id=?", (ids[0],))
db.delete_tracks([ids[0], ids[2]])
check("... and when everything can be done, it is: the tracks, their playlist places, and the heart kept for a return", db.val("SELECT COUNT(*) FROM tracks") == 6 and db.playlist_track_ids(pid) == [ids[1], ids[3], ids[4]] and db.val("SELECT COUNT(*) FROM lost_hearts") == 1)


def both():
    with db.tx():
        db.add_to_playlist(pid, [ids[5]])
        db.many("UPDATE tracks SET title=? WHERE id=?", [("changed", ids[5])])
        raise RuntimeError("stop")


why = fails(both)
check("several writes made as one: a failure after them takes them all back", why == "RuntimeError" and db.playlist_track_ids(pid) == [ids[1], ids[3], ids[4]] and db.val("SELECT title FROM tracks WHERE id=?", (ids[5],)) == "T6")
start = db.add_to_playlist(pid, [ids[5], ids[6]])
check("adding to a playlist goes on as before: at its end", start == 5 and db.playlist_track_ids(pid) == [ids[1], ids[3], ids[4], ids[5], ids[6]], f"from place {start}: {db.playlist_track_ids(pid)}")
seen = []
reader = threading.Thread(target=lambda: seen.append(db.playlist_track_ids(pid)))
with db.tx() as con:
    con.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
    reader.start(); reader.join(0.3)
    half = list(seen)
    con.executemany("INSERT INTO playlist_items(playlist_id,pos,track_id) VALUES(?,?,?)", [(pid, 0, ids[1])])
reader.join(5)
check("nobody reads a playlist while it is half replaced", half == [] and seen == [[ids[1]]], f"{half} {seen}")
db.delete_playlist(pid)
check("deleting a playlist removes it and its entries", db.playlist(pid) is None and db.val("SELECT COUNT(*) FROM playlist_items") == 0)
db.con.close()

# ====================================================================================================== settings
group("the settings file: damaged, missing, cut short")
S = os.path.join(R, "s"); os.makedirs(S)


def put(name, text):
    with open(os.path.join(S, name), "w", encoding="utf-8") as f:
        f.write(text if isinstance(text, str) else json.dumps(text))


def wipe():
    for n in os.listdir(S):
        os.remove(os.path.join(S, n))


path = os.path.join(S, "settings.json")
good_old = {"theme": "birch", "library_dirs": ["/music/old"], "welcomed": True, "volume": 0.5}
good_new = {"theme": "study", "library_dirs": ["/music/new"], "welcomed": True, "volume": 0.7}
wipe(); s = config.Settings(path)
check("no settings at all: a first start", s.fresh and s.recovered == "" and s.get("library_dirs") is None)
wipe(); put("settings.json", good_new); s = config.Settings(path)
check("the file as it should be", not s.fresh and s.recovered == "" and s.get("theme") == "study" and s.get("library_dirs") == ["/music/new"] and not s.dropped)
wipe(); put("settings.json.bak", good_old); s = config.Settings(path)
check("the file is gone and its copy is there: the copy is used (2.1 started from scratch here, music folders and all)", s.recovered == "backup" and s.get("theme") == "birch" and s.get("library_dirs") == ["/music/old"] and not s.fresh)
wipe(); put("settings.json.bak", good_old); put("settings.json.tmp", good_new); s = config.Settings(path)
check("cut off between setting the old file aside and putting the new one in its place, as 2.1 saved: the new one is used", s.recovered == "newer" and s.get("theme") == "study" and s.get("library_dirs") == ["/music/new"])
wipe(); put("settings.json.bak", good_old); put("settings.json.tmp", json.dumps(good_new)[:25]); s = config.Settings(path)
check("... and if the new one was not finished, the copy", s.recovered == "backup" and s.get("theme") == "birch")
for label, text in (("the word null", "null"), ("a list", "[1, 2]"), ("half of itself", json.dumps(good_new)[:30]), ("nothing", ""), ("no text at all", "\x00\x01\ufffd{{{")):
    wipe(); put("settings.json", text); put("settings.json.bak", good_old)
    why = fails(lambda: config.Settings(path))
    s = config.Settings(path) if not why else None
    check(f"a settings file holding {label}: Mewsic starts, with the copy" + (" (2.1 did not start)" if label == "the word null" else ""), s is not None and s.recovered == "backup" and s.get("theme") == "birch", why)
    if s is not None and label == "the word null":
        s.set("theme", "aurora")
        check("... the next save puts a good file in place and does not let the damaged one replace the good copy", json.load(open(path))["theme"] == "aurora" and json.load(open(path + ".bak"))["theme"] == "birch")
wipe(); put("settings.json", "null"); put("settings.json.bak", "{{{")
why = fails(lambda: config.Settings(path)); s = config.Settings(path) if not why else None
check("neither the file nor its copy can be read: defaults, said to be lost, and no guess at the music folders", s is not None and s.recovered == "lost" and s.get("library_dirs") == [] and s.get("theme") == config.DEFAULTS["theme"] and not s.fresh, why)
wipe(); put("settings.json", {"theme": 5, "volume": "loud", "window": [1], "library_dirs": "/music", "leveling_target": -16, "copies_base": 1.5, "shuffle": 1, "cover_size": 200.0,
                              "zoom_main": True, "playlist_themes": [], "repeat": "all", "added_by_a_later_version": {"a": 1}, "welcomed": True})
why = fails(lambda: config.Settings(path)); s = config.Settings(path) if not why else None
check("values of the wrong kind are left at their defaults, and named; the rest is kept",
      s is not None and s.dropped == ["library_dirs", "playlist_themes", "shuffle", "theme", "volume", "window", "zoom_main"] and s.get("theme") == config.DEFAULTS["theme"] and s.get("volume") == 1.0
      and s.get("window") == config.DEFAULTS["window"] and s.get("leveling_target") == -16 and s.get("copies_base") == 1.5 and s.get("cover_size") == 200.0 and s.get("repeat") == "all"
      and s.get("added_by_a_later_version") == {"a": 1} and s.get("shuffle") is False, f"{why} {s.dropped if s else ''}")
wipe(); put("settings.json", good_old); s = config.Settings(path)
gaps = []


def watching(a, b):
    if not os.path.exists(path):
        gaps.append((a, b))
    r = real_replace(a, b)
    if not os.path.exists(path):
        gaps.append(("after", a, b))
    return r


plat.replace = watching
s.set("theme", "study"); s.set("volume", 0.25)
plat.replace = real_replace
check("while settings are saved there is no moment without a settings file", not gaps and json.load(open(path))["volume"] == 0.25 and json.load(open(path + ".bak"))["theme"] == "study" and json.load(open(path + ".bak"))["volume"] == 0.5, gaps)
bad = []
for at in (1, 2):
    wipe(); put("settings.json", good_old); s = config.Settings(path)
    s.set("theme", "study")                         # one good save, so there is a copy as well
    n = [0]

    def cutting(a, b):
        n[0] += 1
        if n[0] == at:
            raise Cut()
        return real_replace(a, b)
    plat.replace = cutting
    try:
        s.set("theme", "orchestra")
    except Cut:
        pass
    plat.replace = real_replace
    t = config.Settings(path)
    if t.recovered or t.get("theme") not in ("study", "orchestra") or t.get("library_dirs") != ["/music/old"]:
        bad.append((at, t.recovered, t.get("theme")))
check("a save cut off at either of its two steps: the next start reads the settings from the file itself, old or new", not bad, bad)
wipe(); put("settings.json", good_old); s = config.Settings(path)
real_dump = json.dump


def half_written(obj, f, **k):
    f.write('{"theme": "stu')


json.dump = half_written
why = fails(lambda: s.set("theme", "study"))
json.dump = real_dump
check("a save that cannot be written whole (a full disk) changes nothing in the file and says so", why == "OSError" and json.load(open(path))["theme"] == "birch", why)
wipe(); put("settings.json.bak", {"backup_dir": os.path.join(R, "somewhere else")})
check("the backup folder is still found when only the copy of the settings is there", B.configured_folder(S) == os.path.join(R, "somewhere else"), B.configured_folder(S))

# ====================================================================================================== playlist files
group("playlist files: the file an entry names, not a guess")
L = os.path.join(R, "lib"); O = os.path.join(R, "elsewhere")


def music(p, size):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(b"fLaC" + bytes(size - 4))


db2 = Database(os.path.join(R, "library2.db"))
rows = []
for album, title, size in (("Live 1999", "Anthem", 5000), ("Greatest", "Ballad", 6000), ("Greatest", "Closer", 7000)):
    p = os.path.join(L, "Band", album, f"01 {title}.flac"); music(p, size)
    rows.append({"path": p, "dir": os.path.dirname(p), "title": title, "artist": "Band", "album": album, "duration": 200.0, "mtime": 1, "size": size, "added": 1})
db2.upsert_tracks(rows)
by = {r["title"]: r["id"] for r in db2.q("SELECT id, title FROM tracks")}
studio = os.path.join(O, "Band", "Studio", "01 Anthem.flac"); music(studio, 4321)            # the studio take: another recording of the same name
copy = os.path.join(O, "Band", "Greatest", "01 Ballad.flac"); music(copy, 6000)              # a copy of a file the library has
gone = os.path.join(O, "Band", "Greatest", "01 Closer.flac")                                 # not there any more: the library's own is meant
pl = os.path.join(R, "list.m3u8")
open(pl, "w", encoding="utf-8").write("#EXTM3U\n" + "".join(f"#EXTINF:200,Band - {t}\n{p}\n" for t, p in (("Anthem", studio), ("Ballad", copy), ("Closer", gone))))
m = P.match(db2, pl)
check("an entry naming a file that exists outside the library is not swapped for a library track of the same name (2.1 played the other recording)",
      m["found"][0] == studio and m["outside"] == [studio] and by["Anthem"] not in m["ids"], f"found {m['found']}")
check("... unless the library holds a copy of that very file", m["found"][1] == by["Ballad"], f"found {m['found']}")
check("... and an entry whose file is gone is still found in the library, as before", m["found"][2] == by["Closer"] and m["ids"] == [by["Ballad"], by["Closer"]], f"found {m['found']}, moved {m['moved']}, by tags {m['tags']}")
db2.con.close()
W.done()
