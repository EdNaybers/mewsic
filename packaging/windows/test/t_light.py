"""Lighter, and one clock: which playlists a track is in (an index for that), reading playlist files without reading the
whole library for each, "Gentle" measuring that is never faster than "Normal", and the wait for a Mewsic that is closing,
tried with the answers Windows would give (the real thing is in t_onlyone.py)."""
import os, sqlite3, sys, time
import wintest as W
from wintest import ok, group

R = W.fresh("light")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
from mew import db as DB, loudness as L, plfiles, plat, onlyone


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:600] if extra != "" else "")


def clock(fn, times=1):
    t = time.perf_counter()
    for _ in range(times):
        fn()
    return (time.perf_counter() - t) * 1000


def library(path, n, lists=()):
    """An index with n tracks (no files behind them) and playlists of the given lengths."""
    d = DB.Database(path)
    root = os.path.join(R, "Music")
    d.many("INSERT INTO tracks(path, dir, title, artist, albumartist, album, duration, size, trackno) VALUES(?,?,?,?,?,?,?,?,?)",
           [(os.path.join(root, f"Artist {i // 120}", f"Album {i // 12}", f"{i % 12 + 1:02} Song {i}.flac"), os.path.join(root, f"Artist {i // 120}", f"Album {i // 12}"),
             f"Song {i}", f"Artist {i // 120}", f"Artist {i // 120}", f"Album {i // 12}", 180.0 + i % 60, 20_000_000 + i, i % 12 + 1) for i in range(n)])
    ids = [r["id"] for r in d.q("SELECT id FROM tracks ORDER BY id")]
    for k, m in enumerate(lists):
        pid = d.create_playlist(f"List {k}")
        d.set_playlist_items(pid, ids[(k * 37) % max(1, n - m):][:m])
    return d, ids


group("which playlists a track is in")
d, ids = library(os.path.join(R, "a.db"), 25000, [25000] + [500] * 20)
have = [r[1] for r in d.con.execute("PRAGMA index_list(playlist_items)")]
check("a new index has the list of playlists by track", "pl_by_track" in have, have)
plan = lambda sql, args=(): " | ".join(r[3] for r in d.con.execute("EXPLAIN QUERY PLAN " + sql, args))
p1, p2 = plan("DELETE FROM playlist_items WHERE track_id=?", (1,)), plan("SELECT playlist_id AS p, COUNT(DISTINCT track_id) AS n FROM playlist_items WHERE track_id IN (?,?) GROUP BY playlist_id", (1, 2))
check("removing a track's playlist places, and asking which playlists hold a track, go by it instead of reading every entry of every playlist", "pl_by_track" in p1 and "pl_by_track" in p2, f"{p1} || {p2}")
pages = lambda x: x.val("PRAGMA page_count") * x.val("PRAGMA page_size")
want_with = d.playlists_with(ids[100:140])
t_ask_with = clock(lambda: d.playlists_with(ids[5000:5001]), 200)
t_set_with = min(clock(lambda: d.set_playlist_items(1, ids)) for _ in range(3))
gone = ids[2000:3000]
t_del_with = clock(lambda: d.delete_tracks(gone))
left_with = d.val("SELECT COUNT(*) FROM playlist_items")
d.con.close()
# the same without it, as 2.1 had it
d2, ids2 = library(os.path.join(R, "b.db"), 25000, [25000] + [500] * 20)
d2.x("VACUUM"); size_with = pages(d2)
d2.x("DROP INDEX pl_by_track"); d2.x("VACUUM"); size_without = pages(d2)
want_without = d2.playlists_with(ids2[100:140])
t_ask_without = clock(lambda: d2.playlists_with(ids2[5000:5001]), 200)
t_set_without = min(clock(lambda: d2.set_playlist_items(1, ids2)) for _ in range(3))
t_del_without = clock(lambda: d2.delete_tracks(ids2[2000:3000]))
left_without = d2.val("SELECT COUNT(*) FROM playlist_items")
print(f"25,000 tracks, one playlist of 25,000 and twenty of 500 (35,000 entries). With the index / without it:\n"
      f"  1,000 tracks leave the library: {t_del_with:.0f} ms / {t_del_without:.0f} ms\n"
      f"  which playlists hold this track, asked 200 times: {t_ask_with:.0f} ms / {t_ask_without:.0f} ms\n"
      f"  a playlist of 25,000 written anew: {t_set_with:.0f} ms / {t_set_without:.0f} ms\n"
      f"  the size of the index file: {size_with / 1e6:.2f} MB / {size_without / 1e6:.2f} MB", flush=True)
check("the answers are the same with it and without it", want_with == want_without and left_with == left_without and len(want_with) > 1, (len(want_with), left_with, left_without))
check("1,000 tracks leaving the library: many times faster", t_del_with * 5 < t_del_without, f"{t_del_with:.0f} ms against {t_del_without:.0f} ms")
check("asking which playlists hold a track (done at every start of a track): many times faster", t_ask_with * 5 < t_ask_without, f"{t_ask_with:.0f} ms against {t_ask_without:.0f} ms for 200")
check("its price: writing a playlist of 25,000 anew stays a matter of a moment (under a third of a second), and the index file grows by less than a megabyte",
      t_set_with < 330.0 and 0 < size_with - size_without < 1_000_000, f"{t_set_with:.0f} ms against {t_set_without:.0f} ms; {size_with - size_without:+,} bytes for 35,000 playlist entries")
d2.con.close()
old = os.path.join(R, "old.db")
d3, _ = library(old, 200, [50]); d3.x("DROP INDEX pl_by_track"); d3.con.close()
d3 = DB.Database(old)
check("an index made by an earlier Mewsic gets it when it is opened, and loses nothing by that",
      "pl_by_track" in [r[1] for r in d3.con.execute("PRAGMA index_list(playlist_items)")] and d3.val("SELECT COUNT(*) FROM playlist_items") == 50 and d3.val("SELECT COUNT(*) FROM tracks") == 200)
d3.con.close()

group("reading playlist files")
d, ids = library(os.path.join(R, "c.db"), 25000)
rows = d.q("SELECT id, path, title, artist FROM tracks ORDER BY id")
PL = os.path.join(R, "lists"); os.makedirs(PL)


def m3u(name, lines):
    p = os.path.join(PL, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write("#EXTM3U\n" + "\n".join(lines) + "\n")
    return p


exact = m3u("exact.m3u8", [r["path"] for r in rows[100:150]])
m = plfiles.Matcher(d)
got = plfiles.match(d, exact, m)
check("fifty entries that name library files by their very paths: all found, and the library was not read through for it (2.1 read all of it for every playlist file)",
      got["ids"] == [r["id"] for r in rows[100:150]] and m.loads == 0 and got["moved"] == 0 and not got["missing"], (len(got["ids"]), m.loads))
moved = rows[777]["path"].replace(os.path.join(R, "Music"), os.path.join(R, "Old place"))
mixed = m3u("mixed.m3u8", [rows[5]["path"], moved, f"#EXTINF:180,{rows[900]['artist']} - {rows[900]['title']}", os.path.join(R, "nowhere", "x.flac"), os.path.join(R, "nowhere", "Nobody - Nothing.flac")])
got = plfiles.match(d, mixed, m)
check("a file that has moved and one known by artist and title only are still found the other ways, for which the library is read once",
      got["found"][:3] == [rows[5]["id"], rows[777]["id"], rows[900]["id"]] and got["found"][3] is None and got["moved"] == 1 and got["tags"] == 1 and m.loads == 1, (got["found"], got["moved"], got["tags"], m.loads))
for k in range(6):
    plfiles.match(d, m3u(f"more{k}.m3u8", [rows[k * 11]["path"], rows[k * 13 + 1]["path"].replace(os.path.join(R, "Music"), os.path.join(R, "Elsewhere"))]), m)
check("... and not again for the six playlist files that follow in the same import", m.loads == 1, m.loads)
alone = plfiles.match(d, mixed)
check("a playlist file read by itself gives the same answer", alone["found"] == got["found"] and alone["missing"] == got["missing"])
one = [m3u(f"one{k}.m3u8", [rows[k * 101]["path"]]) for k in range(6)]


def eager():
    for p in one:
        x = plfiles.Matcher(d); x._all(); plfiles.match(d, p, x)


def lazy():
    x = plfiles.Matcher(d)
    for p in one:
        plfiles.match(d, p, x)


t_eager, t_lazy = clock(eager), clock(lazy)
print(f"six playlist files of one entry each, 25,000 tracks in the library: {t_lazy:.0f} ms (reading the whole library for each, as before: {t_eager:.0f} ms)", flush=True)
check("six small playlist files are read many times faster", t_lazy * 5 < t_eager, f"{t_lazy:.0f} ms against {t_eager:.0f} ms")
d.con.close()

group("measuring speed")
real = os.cpu_count
rows_ = []
try:
    bad = []
    for n in (1, 2, 4, 6, 8, 12, 16, 32, 64):
        os.cpu_count = lambda n=n: n
        normal, gentle, fast, paused = (L.LoudnessScanner.workers_for(v) for v in (0, 2, 16, -1))
        rows_.append((n, normal, gentle))
        if not (1 <= gentle <= normal and gentle <= 2 and fast == 16 and paused == 0 and normal == L.LoudnessScanner.auto_workers()):
            bad.append((n, normal, gentle, fast, paused))
    check("Gentle measures at most as many tracks at once as Normal, on 1 to 64 processors (with fewer than eight, 2.1's Gentle measured two and its Normal one)", not bad, bad or rows_)
    os.cpu_count = lambda: 4
    s = L.LoudnessScanner(None, 2)
    check("on four processors, a measuring set to Gentle works on one track at a time", s.n == 1 and L.LoudnessScanner(None, 0).n == 1 and L.LoudnessScanner(None, 16).n == 16, s.n)
finally:
    os.cpu_count = real

group("a Mewsic that says it is closing, and does not go")
waits, asks = [], []
real_hand, real_wait, real_listen = onlyone._hand_over, plat.wait_gone, onlyone._listen
real_mono = time.monotonic
now = [1000.0]
try:
    time.monotonic = lambda: now[0]                       # the test's own clock: it runs only while something waits
    def hand(paths, patience):
        asks.append(patience); now[0] += 0.01
        return 4242                                       # "I am closing", every time, and it never goes
    def wait(pid, limit=30.0):
        waits.append(limit); now[0] += limit
    onlyone._hand_over, plat.wait_gone = hand, wait
    real_sleep, time.sleep = time.sleep, (lambda s: now.__setitem__(0, now[0] + s))
    try:
        how = onlyone.start(["x.flac"])
    finally:
        time.sleep = real_sleep
    check("a later start gives up after its 45 seconds and says that the first one will not go (2.1: another half minute after every answer, 200 times over, an hour and forty minutes)",
          how == "closing" and 44.0 <= sum(waits) <= 46.0 and len(asks) <= 4, (how, [round(w, 1) for w in waits], len(asks)))
    waits.clear(); asks.clear(); now[0] = 5000.0; state = {"n": 0}
    def hand2(paths, patience):
        state["n"] += 1; now[0] += 0.01
        return 4242 if state["n"] == 1 else False         # closing, then gone: no Mewsic runs
    onlyone._hand_over = hand2
    onlyone._listen = lambda: True
    how = onlyone.start(["x.flac"], lock_wait=0.0)
    check("one that is closing and then goes: the start waits for it and becomes the Mewsic that runs", how == "first" and len(waits) == 1 and waits[0] <= 30.0, (how, waits))
finally:
    time.monotonic = real_mono
    onlyone._hand_over, plat.wait_gone, onlyone._listen = real_hand, real_wait, real_listen
W.done()
