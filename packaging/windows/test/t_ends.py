"""Quiet passages and the end of a file. The lift (Gentle, Strong) works from a loudness and peak profile of the whole
track, one point per half second. That profile has to reach the last sample: where it stopped short, a loud ending after
a quiet passage was lifted past full scale. Here: bursts at every distance from the end of files of every length, profiles
as 2.1 made them (guarded as they are, exact once their end has been looked at), and the measuring that runs in the
background: nothing measured twice, files that are away left unmeasured, and off meaning off."""
import importlib.util, os, shutil, struct, subprocess, sys, threading, time, zlib
import wintest as W
from wintest import ok, group

R = W.fresh("ends")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
from mew import loudness as L
from mew.db import Database
from mew.scanner import Scanner
import soundkit as K


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:700] if extra or not cond else "")


old = None
OLD = os.environ.get("MEWSIC_OLD_CODE") or ""
if OLD and os.path.exists(os.path.join(OLD, "mew", "loudness.py")):          # 2.1's own measuring, where a copy of 2.1 is at hand
    spec = importlib.util.spec_from_file_location("mew.loudness_old", os.path.join(OLD, "mew", "loudness.py"))
    old = importlib.util.module_from_spec(spec); old.__package__ = "mew"; spec.loader.exec_module(old)
TOL = 0.02          # the curve's points are rounded to a hundredth of a dB


def track(path, m, **kw):
    return dict({"id": 1, "path": path, "outside": True, "lufs": m["lufs"], "peak": m["peak"], "prof": m["prof"], "scan_ver": m.get("ver", L.SCAN_VER), "album_id": None}, **kw)


def plan(path, m, dyn, target=-14.0):
    return L.plan(None, track(path, m), "track", target, True, dyn, False)


def as_21(m):
    """The same measurement with the profile as 2.1 stored it: without the last point."""
    raw = zlib.decompress(m["prof"]); n = struct.unpack_from("<I", raw, 0)[0]
    return dict(m, ver=L.SCAN_VER, prof=zlib.compress(struct.pack("<I", n - 1) + raw[4:4 + n - 1] + raw[4 + n:4 + 2 * n - 1], 6))


def lift_21(m, dyn, target=-14.0):
    """The plan 2.1 made from its profile: the same sums, without a guard for the end."""
    s, p = L.unpack_prof(m["prof"])
    g = target - m["lufs"]
    return {"gain_db": g, "lift": L.lift_curve(s, p, m["lufs"], g, dyn)}


def held(p, pl):
    """Whether the plan keeps the file's peaks where they belong: under the ceiling, or, where the file is not turned up at
    all, no higher than they are. Returns (yes or no, the peak, when)."""
    pk, when = K.peak_after(p, pl)
    if pk <= L.CEILING + TOL:
        return True, pk, when
    return pk <= K.peak_after(p, {"gain_db": min(0.0, pl["gain_db"]), "lift": None})[0] + 1e-6, pk, when


group("a burst at the very end of a file")
check("this ffmpeg can add the closing silence the meter needs to report a file's last fraction", L.can_pad())
bad, worst, cases, lifted = [], (-200.0, ""), 0, 0
for dur in (12.0, 12.05, 12.19, 12.3, 12.49):
    for back in (0.004, 0.02, 0.05, 0.09, 0.1, 0.11, 0.2, 0.3, 0.4, 0.49, 0.5, 0.51, 0.6):
        p = os.path.join(R, "b.wav")
        K.wav(p, dur, bursts=[(dur - back, dur, -0.2)])
        m = L.measure(p, nice=False)
        for dyn in ("gentle", "strong"):
            for target in (-14.0, -5.0):
                pl = plan(p, m, dyn, target)
                fine, pk, when = held(p, pl)
                cases += 1; lifted += bool(pl["lift"]) and max(v for _, v in pl["lift"]) > 4
                said = f"{dur} s file, burst in its last {back} s, {dyn}, target {target}: {pk:+.2f} dBFS at {when:.3f} s"
                worst = max(worst, (pk, said))
                if not fine:
                    bad.append(said)
check(f"a burst in the last moments of a file is never lifted past the ceiling ({cases} cases, more than 4 dB of lift at work in every one)", not bad and m["ver"] == L.FULL_VER and lifted == cases,
      "highest: " + worst[1] + (" | " + "; ".join(bad[:3]) if bad else ""))

group("profiles as 2.1 made them")
worst_old, bad_guard, bad_done, n = (-200.0, ""), [], [], 0
for dur, back in ((12.19, 0.05), (12.19, 0.15), (12.3, 0.25), (12.49, 0.45), (12.05, 0.04), (12.5, 0.09), (12.0, 0.3), (12.45, 0.44), (12.3, 0.0)):
    p = os.path.join(R, "o.wav")
    K.wav(p, dur, bursts=[(dur - back, dur, -0.2)] if back else [])
    m = L.measure(p, nice=False); mo = as_21(m)
    for dyn in ("gentle", "strong"):
        n += 1
        pk = K.peak_after(p, lift_21(mo, dyn))[0]
        worst_old = max(worst_old, (pk, f"{dur} s, last {back} s, {dyn}: {pk:+.2f} dBFS"))
        fine, pk, when = held(p, plan(p, mo, dyn))
        if not fine:
            bad_guard.append(f"{dur} s, last {back} s, {dyn}: {pk:+.2f} dBFS")
        e = L.end_peak(p, nice=False)
        fine, pk, when = held(p, plan(p, dict(mo, ver=L.FULL_VER, prof=L.with_end(mo["prof"], e)), dyn))
        if not fine:
            bad_done.append(f"{dur} s, last {back} s, {dyn}: {pk:+.2f} dBFS (end peak {e})")
check("without its last point, as in 2.1, the profile let such a burst be lifted past full scale (the fault this is about)", worst_old[0] > 3.0, worst_old[1])
check(f"a profile from 2.1, used as it is: its end is taken to be as loud as the track's loudest moment, and nothing passes the ceiling ({n} cases)", not bad_guard, "; ".join(bad_guard[:3]))
check("... and with its last moments looked at and added: nothing passes the ceiling either", not bad_done, "; ".join(bad_done[:3]))
if old is not None:
    same = []
    for dur, back in ((12.19, 0.05), (12.3, 0.25), (12.5, 0.09), (12.0, 0.3), (12.3, 0.0), (12.0, 0.0), (7.77, 0.0)):
        p = os.path.join(R, "o.wav")
        K.wav(p, dur, bursts=[(dur - back, dur, -0.2)] if back else [])
        mo = old.measure(p, nice=False); m = L.measure(p, nice=False)
        so, po = old.unpack_prof(mo["prof"]); s, q = L.unpack_prof(m["prof"])
        if not (mo["lufs"] == m["lufs"] and mo["hist"] == m["hist"] and s[:len(so)] == so and all(0 <= b - a <= 0.25 for a, b in zip(po, q)) and len(s) == len(so) + 1
                and mo["peak"] <= m["peak"] <= mo["peak"] + 1.2 and (back or mo["peak"] == m["peak"])):
            same.append(f"{dur} s, last {back} s: loudness {mo['lufs']} / {m['lufs']}, peak {mo['peak']} / {m['peak']}, points {len(so)} / {len(s)}")
    check("measured by 2.1's own code and by this one: the same loudness and histogram, the same profile plus its last point, the same peak unless the file ends in mid-burst", not same, "; ".join(same[:3]))
else:
    print("(2.1's own code is not at hand here: its profiles are made by taking the last point off a new one)")

group("a quiet ending keeps its lift")
p = os.path.join(R, "q.wav"); dur = K.wav(p, 12.3)
m = L.measure(p, nice=False)
m21 = as_21(m)
for dyn, most in (("gentle", 8.0), ("strong", 14.0)):
    full = plan(p, m, dyn, -5.0); guard = plan(p, m21, dyn, -5.0)
    done = plan(p, dict(m21, ver=L.FULL_VER, prof=L.with_end(m21["prof"], L.end_peak(p, nice=False))), dyn, -5.0)
    a, g, d = K.lift_at(full, dur - 0.05), K.lift_at(guard, dur - 0.05), K.lift_at(done, dur - 0.05)
    cap = L.CEILING - (m["peak"] + guard["gain_db"])        # what the loudest moment of the track would allow
    check(f"a quiet ending is lifted to its last sample ({dyn})", a > most - 1.0 and held(p, full)[0], f"{a:.2f} dB at the end")
    check(f"... a 2.1 profile holds the lift back there until its end has been looked at, then lifts the same ({dyn})",
          g <= cap + 0.01 < a - 3 and abs(d - a) < 0.3 and guard["open_end"] and not done["open_end"] and not full["open_end"] and held(p, guard)[0] and held(p, done)[0], f"as it is {g:.2f} dB (the cap: {cap:.2f}), completed {d:.2f} dB")

group("stereo, other sample rates, very short files, compressed files")
bad, n = [], 0
for kw, label in (({"ch": 2, "burst_ch": 1}, "stereo, burst on the right"), ({"rate": 48000}, "48 kHz"), ({"rate": 22050}, "22.05 kHz"), ({"rate": 11025}, "11.025 kHz"), ({"rate": 96000}, "96 kHz")):
    for dur, back in ((10.19, 0.07), (10.4, 0.33)):
        p = os.path.join(R, "v.wav")
        K.wav(p, dur, bursts=[(dur - back, dur, -0.2)], **kw)
        m = L.measure(p, nice=False)
        for dyn in ("gentle", "strong"):
            pl = plan(p, m, dyn); fine, pk, when = held(p, pl); n += 1
            if not fine or not pl["lift"]:
                bad.append(f"{label}, {dur} s, last {back} s, {dyn}: {pk:+.2f} dBFS, lift {bool(pl['lift'])}")
check(f"the same in stereo with the burst in one channel, and at 11 to 96 kHz ({n} cases)", not bad, "; ".join(bad[:3]))
bad, n, kinds = [], 0, set()
for dur, loud, back in ((0.05, 0.0, 0.02), (0.3, 0.0, 0.1), (0.45, 0.1, 0.05), (0.7, 0.2, 0.1), (1.2, 0.3, 0.15), (2.6, 0.6, 0.08), (3.49, 1.0, 0.4)):
    p = os.path.join(R, "s.wav")
    K.wav(p, dur, loud=loud, bursts=[(dur - back, dur, -0.2)])
    m = L.measure(p, nice=False)
    if m is None:
        kinds.add("not measurable"); continue
    s, q = L.unpack_prof(m["prof"])
    kinds.add(f"{len(s)} point{'s' if len(s) != 1 else ''}")
    for dyn in ("gentle", "strong"):
        for target in (-14.0, -5.0):
            fine, pk, when = held(p, plan(p, m, dyn, target)); n += 1
            if not fine:
                bad.append(f"{dur} s, {dyn}, target {target}: {pk:+.2f} dBFS")
    e = L.end_peak(p, nice=False)
    if (dur < 0.7) != (e is None):
        bad.append(f"the end of a {dur} s file looked at alone: {e}")
check(f"files from a twentieth of a second to three and a half seconds ({n} cases; under 0.7 s the end cannot be looked at alone and the whole file is measured)", not bad, "; ".join(bad[:3]) + " | " + ", ".join(sorted(kinds)))
p = os.path.join(R, "c.wav"); K.wav(p, 9.31, bursts=[(9.31 - 0.2, 9.31, -3.0)])
q_ = os.path.join(R, "cq.wav"); K.wav(q_, 9.31)
bad, kinds = [], []
for ext, args in (("flac", []), ("mp3", ["-q:a", "2"]), ("m4a", ["-c:a", "aac", "-b:a", "192k"]), ("ogg", ["-c:a", "libvorbis", "-q:a", "5"]), ("opus", ["-c:a", "libopus", "-b:a", "128k"]), ("wv", [])):
    made = []
    for src, name in ((p, "burst"), (q_, "quiet")):
        out = os.path.join(R, f"{name}.{ext}")
        r = subprocess.run([L.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-i", src] + args + [out], capture_output=True, text=True)
        made.append(out if r.returncode == 0 else None)
    if None in made:
        print(f"(this ffmpeg writes no .{ext}: left out)"); continue
    kinds.append(ext)
    e_b, e_q = L.end_peak(made[0], nice=False), L.end_peak(made[1], nice=False)
    m = L.measure(made[0], nice=False)
    last = L.unpack_prof(m["prof"])[1][-1] if m else None
    if e_b is None or e_q is None or not (-5.5 < e_b < 0.5) or not (-45 < e_q < -30) or m is None or m["ver"] != L.FULL_VER or not (-5.5 < last < 0.5):
        bad.append(f".{ext}: end with a burst {e_b}, quiet end {e_q}, last point of a whole measurement {last}")
if kinds:
    check(f"compressed files made here ({', '.join(kinds)}): a look at the end alone gives the burst's peak, or the quiet of a quiet end", not bad, "; ".join(bad))
else:
    print("(this ffmpeg writes no compressed files, as the one inside Mewsic for Windows does not: that part is left out)")
if W.SAMPLES and os.path.exists(os.path.join(W.SAMPLES, "expected.json")):
    # the test collection: steady tones in every kind of file Mewsic reads, so the end of each is about as loud as the whole
    bad, n = [], 0
    for x in W.expected()["tracks"]:
        f = W.music(x["rel"])
        m = L.measure(f, nice=False)
        if m is None:
            continue
        e = L.end_peak(f, nice=False); n += 1
        s_, q = L.unpack_prof(m["prof"])
        if m["ver"] != L.FULL_VER or (e is None) != (len(s_) < 2) or (e is not None and m["peak"] > -40 and not (m["peak"] - 3.0 <= e <= m["peak"] + 1.0)):      # (one of them is silence)
            bad.append(f"{x['rel']}: whole file peak {m['peak']}, end alone {e}, {len(s_)} points, version {m['ver']}")
    check(f"the test collection's {n} files, every kind Mewsic reads: each is measured to its end, and its end alone can be looked at too", not bad and n >= 8, "; ".join(bad[:4]))

group("the measuring that runs in the background")
seed = K.tone(os.path.join(R, "seed.wav"), 0.8, title="Seed", artist="S", album="One")


def library(tag, n):
    """A collection of n short files in an index of its own, read but not measured."""
    root = os.path.join(R, tag, "music"); os.makedirs(root)
    for i in range(n):
        shutil.copyfile(seed, os.path.join(root, f"t{i:04}.wav"))
    db = Database(os.path.join(R, tag, "library.db"))
    done = threading.Event(); Scanner(db).start([root], done=lambda s: done.set()); assert done.wait(180)
    order = [r["id"] for r in db.q("SELECT id FROM tracks ORDER BY album_id, discno, trackno, id")]
    return db, root, order


calls = []
real_measure, real_end = L.measure, L.end_peak


def counting(path, stop=None, nice=True):
    calls.append(path); return real_measure(path, stop, nice)


def scanner(db, workers=1):
    st = {"ended": [], "measured": []}
    return L.LoudnessScanner(db, workers=workers, measured=st["measured"].append, ended=st["ended"].append), st


def patient(fn, *a):
    """On Windows a file cannot be moved during the moment something still holds it open: try for a while."""
    for i in range(60):
        try:
            return fn(*a)
        except PermissionError:
            if i == 59:
                raise
            time.sleep(0.05)


def wait(cond, limit=90):
    t = time.time()
    while not cond() and time.time() - t < limit:
        time.sleep(0.02)
    return cond()


db, root, order = library("twice", 40)
sc, st = scanner(db)
last = order[-1]
asked = []


def asking(path, stop=None, nice=True):
    if not asked:
        asked.append(1); sc.prioritize([last])            # while the first file is being measured, the last one is asked for by name
    return counting(path, stop, nice)


L.measure = asking
del calls[:]; sc.start()
wait(lambda: st["ended"] and not sc.running)
last_path = db.val("SELECT path FROM tracks WHERE id=?", (last,))
check("a track asked for by name while it also waits its turn is measured once (2.1 measured it twice)",
      calls.count(last_path) == 1 and len(calls) == 40 == len(set(calls)) and calls[1] == last_path and db.loudness_left(L.SCAN_VER) == 0 and st["ended"] == [0], f"{calls.count(last_path)} times, {len(calls)} measurements for 40 files, ended {st['ended']}")
L.measure = counting
db.con.close()

db, root, order = library("away", 340)
paths = {r["id"]: r["path"] for r in db.q("SELECT id, path FROM tracks")}
gone = order[:320]
os.makedirs(os.path.join(R, "away", "elsewhere"))
for i in gone:
    patient(os.rename, paths[i], os.path.join(R, "away", "elsewhere", os.path.basename(paths[i])))
sc, st = scanner(db, workers=2)
del calls[:]; sc.start()
fine = wait(lambda: st["ended"] and not sc.running)
check("320 files that are away, at the head of the list: the 20 that are there are measured, the run ends, and nothing was run on the missing ones",
      fine and st["ended"] == [320] and len(calls) == 20 and db.val("SELECT COUNT(*) FROM tracks WHERE scan_ver=?", (L.FULL_VER,)) == 20 and db.loudness_left(L.SCAN_VER) == 320,
      f"ended {st['ended']}, {len(calls)} measurements, {db.loudness_left(L.SCAN_VER)} left")
check("... they are not filed as unreadable (2.1 did, for good: they were never leveled again)", db.val("SELECT COUNT(*) FROM tracks WHERE scan_ver>0 AND lufs IS NULL") == 0)
for i in gone:
    patient(os.rename, os.path.join(R, "away", "elsewhere", os.path.basename(paths[i])), paths[i])
del calls[:]; st["ended"].clear(); sc.start()
fine = wait(lambda: st["ended"] and not sc.running, 240)
check("... and are measured at the next run, when they are back", fine and st["ended"] == [0] and len(calls) == 320 and db.loudness_left(L.SCAN_VER) == 0 and db.val("SELECT COUNT(*) FROM tracks WHERE lufs IS NOT NULL") == 340, f"ended {st['ended']}, {len(calls)} measurements")
db.con.close()

db, root, order = library("half", 6)
paths = {r["id"]: r["path"] for r in db.q("SELECT id, path FROM tracks")}
open(paths[order[1]], "wb").write(b"this is not music" * 50)


def vanishing(path, stop=None, nice=True):
    if path == paths[order[0]]:
        patient(os.rename, path, path + ".away"); return None        # the drive went away while this one was being read
    return counting(path, stop, nice)


L.measure = vanishing
sc, st = scanner(db)
sc.start(); wait(lambda: st["ended"] and not sc.running)
L.measure = counting
row = lambda i: db.q1("SELECT scan_ver, lufs FROM tracks WHERE id=?", (i,))
check("a file that goes away while it is being measured stays unmeasured; one that is there but cannot be read is filed as unreadable, as before",
      row(order[0]) == {"scan_ver": 0, "lufs": None} and row(order[1]) == {"scan_ver": L.SCAN_VER, "lufs": None} and st["ended"] == [1] and sc.failed == 1 and db.val("SELECT COUNT(*) FROM tracks WHERE lufs IS NOT NULL") == 4,
      f"{row(order[0])} {row(order[1])} ended {st['ended']}")
db.con.close()

db, root, order = library("off", 12)
sc, st = scanner(db, workers=3)                              # (three: "2" is the setting's Gentle, which is one at a time on a small computer)
slow = []


def slowly(path, stop=None, nice=True):
    slow.append(path)
    while not stop.is_set():
        time.sleep(0.01)
    time.sleep(0.4)                                          # a helper that takes its time to go
    return None


L.measure = slowly
sc.start(); wait(lambda: len(slow) == 3, 20)
sc.set_workers(4)                                            # stops the three, and means to start four once they are gone
time.sleep(0.05); sc.halt()                                  # leveling is switched off before that has happened
time.sleep(1.5)
n = len(slow)
check("measuring switched off while a change of workers was still restarting it: it stays off (2.1 started it again)", not sc.running and n == 3 and db.loudness_left(L.SCAN_VER) == 12, f"running {sc.running}, files begun {n}")
L.measure = counting
sc.set_workers(2); fine = wait(lambda: st["ended"] and not sc.running)
check("... and a later order to measure is obeyed", fine and db.loudness_left(L.SCAN_VER) == 0)
db.con.close()

db, root, order = library("ends", 5)
sc, st = scanner(db)
sc.start(); wait(lambda: st["ended"] and not sc.running)
full = {i: db.loudness_blobs(i) for i in order}
for i in order:
    r = full[i]
    db.set_loudness(i, r["lufs"], r["peak"], r["lra"], r["hist"], as_21(r)["prof"], L.SCAN_VER)
del calls[:]; st["measured"].clear(); st["ended"].clear()
ends = []


def end_counting(path, stop=None, nice=True):
    ends.append(path); return real_end(path, stop, nice)


L.end_peak = end_counting
sc.prioritize([order[0], order[1]])
wait(lambda: len(st["measured"]) == 2 and not sc.running, 30)
after = {i: db.loudness_blobs(i) for i in order}
check("asked for by name, two 2.1 profiles get their last point from a look at the end of the file alone",
      sorted(st["measured"]) == sorted(order[:2]) and len(ends) == 2 and not calls and all(after[i]["scan_ver"] == L.FULL_VER and L.unpack_prof(after[i]["prof"])[0] == L.unpack_prof(full[i]["prof"])[0] and after[i]["hist"] == full[i]["hist"] for i in order[:2]),
      f"measured {st['measured']}, looks at an end {len(ends)}, whole measurements {len(calls)}")
check("... the others are not touched, and nothing is reported as a finished measuring run", all(after[i]["scan_ver"] == L.SCAN_VER for i in order[2:]) and sc.done_count == 0, f"{[after[i]['scan_ver'] for i in order]} done {sc.done_count}")
L.end_peak = lambda path, stop=None, nice=True: None         # ffmpeg cannot jump to the end of this one
del calls[:]; st["measured"].clear()
sc.prioritize([order[2]]); wait(lambda: len(st["measured"]) == 1 and not sc.running, 30)
check("where the end cannot be looked at alone, the whole file is measured instead", len(calls) == 1 and db.loudness_blobs(order[2])["scan_ver"] == L.FULL_VER and db.loudness_blobs(order[2])["prof"] == full[order[2]]["prof"])
L.measure = lambda path, stop=None, nice=True: None          # ... and this one cannot be read at all right now
sc.prioritize([order[3]]); time.sleep(0.6); wait(lambda: not sc.running, 20)
b = db.loudness_blobs(order[3])
sc.prioritize([order[3]]); time.sleep(0.3)
check("where that fails too, the old measurement stays as it is, and it is not asked for over and over", b["scan_ver"] == L.SCAN_VER and b["lufs"] == full[order[3]]["lufs"] and order[3] in sc.no_end and not sc.running and not sc.urgent)
L.measure, L.end_peak = real_measure, real_end
db.con.close()
W.done()
