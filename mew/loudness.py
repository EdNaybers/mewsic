"""Loudness leveling.

Every track is measured once with the EBU R128 meter built into ffmpeg (one decode pass, files are only read).
Stored per track: integrated loudness, true peak, loudness range, a histogram of the 400 ms loudness blocks
(so album loudness can be computed exactly without decoding again), and a half-second loudness and peak profile
(so quiet passages can be lifted with a look-ahead gain curve instead of a pumping compressor).
"""
import os, re, zlib, math, struct, array, subprocess, threading, time, shutil
from collections import deque
from . import plat

SCAN_VER = 2            # measurements from this version on are used as they are
FULL_VER = 3            # ... and from this one on, the half-second profile reaches the very end of the file (see measure and end_peak)
CEILING = -1.0          # dBTP that leveling never pushes peaks above
HBINS, HMIN = 800, -70.0  # histogram: 0.1 LU bins from -70 LUFS
_frame = re.compile(r"\bt:\s*([\d.]+)\s+TARGET:\S+ LUFS\s+M:\s*(-?[\d.]+|-?inf|nan)\s+S:\s*(-?[\d.]+|-?inf|nan).*?FTPK:\s*((?:-?[\d.]+|-?inf|nan)(?:\s+(?:-?[\d.]+|-?inf|nan))*)\s+dBFS")
_summary = {"I": re.compile(r"^\s*I:\s+(-?[\d.]+|-?inf|nan) LUFS"), "LRA": re.compile(r"^\s*LRA:\s+(-?[\d.]+|-?inf|nan) LU"), "Peak": re.compile(r"^\s*Peak:\s+(-?[\d.]+|-?inf|nan) dBFS")}
FFMPEG = shutil.which("ffmpeg")
LIFT = {"gentle": (0.5, 8.0), "strong": (0.75, 14.0)}  # (ratio, maximum boost in dB)
_pad = None


def _f(s, default=-120.0):
    try:
        v = float(s)
        return v if math.isfinite(v) else default
    except ValueError:
        return default


# ---------------------------------------------------------------- measuring
def can_pad():
    """Whether this ffmpeg can add silence after the last sample (its apad filter; every ordinary build has it). The meter only
    reports whole tenths of a second, so without that the last fraction of a file would go unseen."""
    global _pad
    if _pad is None:
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-h", "filter=apad"], capture_output=True, text=True, errors="replace", timeout=15)
            _pad = "pad_dur" in (r.stdout or "")
        except (OSError, subprocess.SubprocessError, TypeError):
            _pad = False
    return _pad


def _meter(path, stop=None, nice=True, last=0.0):
    """Runs the meter over a file, or over only its last `last` seconds. Yields ("f", t, momentary, short-term, true peak) for
    every tenth of a second it reports, ("s", name, value) for the lines of its summary, and first of all ("pad", yes or no):
    whether a tenth of a second of silence is added at the end, which makes the meter report the file's last fraction too
    (the last frame it reports is then that fraction, filled up with silence, or all silence). ("stopped",) ends it early."""
    pad = can_pad()
    cmd = ([FFMPEG, "-hide_banner", "-nostats", "-nostdin"] + (["-sseof", f"-{last:g}"] if last else []) +
           ["-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", ("apad=pad_dur=0.1," if pad else "") + "ebur128=peak=true", "-f", "null", "-"])
    extra = {}
    if nice:
        cmd, extra = plat.low_priority(cmd)
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", **extra)
    except OSError:
        return
    yield ("pad", pad)
    in_summary, through = False, False
    try:
        for line in proc.stderr:
            if stop is not None and stop.is_set():
                yield ("stopped",)
                return
            if "TARGET:" in line:
                m = _frame.search(line)
                if m:
                    yield ("f", float(m.group(1)), _f(m.group(2)), _f(m.group(3)), max(_f(x) for x in m.group(4).split()))
            elif "Summary:" in line:
                in_summary = True
            elif in_summary:
                for k, rx in _summary.items():
                    m = rx.match(line)
                    if m:
                        yield ("s", k, _f(m.group(1), -70.0 if k != "Peak" else -120.0))
        through = True
    finally:
        if not through and proc.poll() is None:         # stopped, or whoever was reading gave up: the helper is not left running
            proc.kill()
        try:
            proc.stderr.close()
        except OSError:
            pass
        proc.wait()


def _peak_byte(db):
    """A peak as one byte of a profile (quarter dB steps from -60), rounded up: what is stored is never below what was measured."""
    return max(0, min(255, int(math.ceil((db + 60.0) * 4 - 1e-6))))


def measure(path, stop=None, nice=True):
    """Run the meter on one file. Returns dict(lufs, peak, lra, hist, prof, ver) or None if the file could not be decoded.

    The profile is one loudness and one peak value per half second. Its last point is the rest of the file after the last
    whole half second, down to the last sample: ver is FULL_VER when that is certain (see _meter), else SCAN_VER."""
    if not FFMPEG:
        return None
    hist = [0] * HBINS
    s_prof, p_prof = bytearray(), bytearray()
    out = {}
    half, pk_acc, sht, loose, held, pad = 0, -120.0, -120.0, False, None, False
    for ev in _meter(path, stop, nice):
        if ev[0] == "stopped":
            return None
        if ev[0] == "pad":
            pad = ev[1]
        elif ev[0] == "s":
            out.setdefault(ev[1], ev[2])
        else:
            _, t, mom, sht, pk = ev
            if held is not None:            # the frame before this one was not the last: its 400 ms block counts
                hist[held] += 1
                held = None
            pk_acc = max(pk_acc, pk)
            if t >= 0.39:
                b = int(round((mom - HMIN) * 10))
                if b >= 0:
                    held = min(b, HBINS - 1)
            k = int(t * 2 + 0.01)
            loose = True
            if k > half:  # one profile point per half second
                half = k
                s_prof.append(max(0, min(255, int(round((sht + 70) * 2)))))
                p_prof.append(_peak_byte(pk_acc))
                pk_acc, loose = -120.0, False
    if held is not None and not pad:        # with silence added, the last block is not one of the file's own: the standard leaves
        hist[held] += 1                     # out a block that is not whole, and so does the meter without the silence
    if "I" not in out:
        return None
    if loose:                               # what came after the last whole half second
        s_prof.append(max(0, min(255, int(round((sht + 70) * 2)))))
        p_prof.append(_peak_byte(pk_acc))
    lufs = integrated(hist)
    if lufs is None:
        lufs = out["I"]
    return {"lufs": lufs, "peak": out.get("Peak", 0.0), "lra": out.get("LRA", 0.0), "ver": FULL_VER if pad else SCAN_VER,
            "hist": zlib.compress(array.array("I", hist).tobytes(), 6),
            "prof": zlib.compress(struct.pack("<I", len(s_prof)) + bytes(s_prof) + bytes(p_prof), 6)}


def end_peak(path, stop=None, nice=True):
    """The true peak (dBTP) of the last moments of a file: what a profile measured before 2.1.1 lacks, since those stopped at
    the last whole half second the meter reported, up to 0.6 s before the end. None when it cannot be told this way: the file
    cannot be read, this ffmpeg cannot add the closing silence, or less than 0.7 s came back (ffmpeg did not land where it
    meant to; measuring the whole file tells then). More than was asked for coming back does no harm: the peak of a longer
    stretch is never lower."""
    if not FFMPEG or not can_pad():
        return None
    n, top, pad = 0, -120.0, False
    for ev in _meter(path, stop, nice, last=1.5):
        if ev[0] == "stopped":
            return None
        if ev[0] == "pad":
            pad = ev[1]
        elif ev[0] == "f":
            n += 1
            top = max(top, ev[4])
    return top if pad and n >= 8 else None    # 8 tenths, at most one of them the added silence


def with_end(blob, peak):
    """A profile from before 2.1.1 with the point it lacks: the peak of the file's last moments. None for a profile without points."""
    raw = zlib.decompress(blob)
    n = struct.unpack_from("<I", raw, 0)[0]
    if not n or len(raw) < 4 + 2 * n:
        return None
    s, p = raw[4:4 + n], raw[4 + n:4 + 2 * n]
    return zlib.compress(struct.pack("<I", n + 1) + s + s[-1:] + p + bytes([_peak_byte(peak)]), 6)


def unpack_hist(blob):
    a = array.array("I")
    a.frombytes(zlib.decompress(blob))
    return a


def unpack_prof(blob):
    raw = zlib.decompress(blob)
    n = struct.unpack_from("<I", raw, 0)[0]
    s = [b / 2.0 - 70.0 for b in raw[4:4 + n]]
    p = [b / 4.0 - 60.0 for b in raw[4 + n:4 + 2 * n]]
    return s, p


def integrated(hist):
    """Gated integrated loudness (EBU R128 / ITU BS.1770) from a histogram of 400 ms block loudness."""
    tot, pw = 0, 0.0
    powers = [10 ** ((HMIN + i / 10.0) / 10.0) for i in range(len(hist))]
    for i, c in enumerate(hist):
        if c:
            tot += c; pw += c * powers[i]
    if not tot:
        return None
    gate = 10 * math.log10(pw / tot) - 10.0
    tot2, pw2 = 0, 0.0
    start = max(0, int(math.ceil((gate - HMIN) * 10 - 1e-9)))
    for i in range(start, len(hist)):
        c = hist[i]
        if c:
            tot2 += c; pw2 += c * powers[i]
    if not tot2:
        return None
    return round(10 * math.log10(pw2 / tot2), 2)


def album_loudness(rows):
    """rows: tracks of one album with lufs, peak, hist. Returns (lufs, peak) once every track is measured, else None."""
    total = [0] * HBINS
    peak = -120.0
    for r in rows:
        if not r["scan_ver"] or r["scan_ver"] < SCAN_VER:
            return None
        if r["hist"] is None:
            continue
        for i, c in enumerate(unpack_hist(r["hist"])):
            if c:
                total[i] += c
        peak = max(peak, r["peak"] if r["peak"] is not None else -120.0)
    lufs = integrated(total)
    return (lufs, peak) if lufs is not None else None


# ---------------------------------------------------------------- deciding gain
def auto_target(rows):
    """Loudness that about nine tracks in ten can reach without their peaks passing the ceiling. rows: lufs, peak."""
    reach = sorted(r["lufs"] + (CEILING - r["peak"]) for r in rows if r["lufs"] is not None and r["peak"] is not None)
    if len(reach) < 20:
        return -18.0
    v = reach[int(len(reach) * 0.10)]
    return max(-23.0, min(-16.0, math.floor(v * 2) / 2.0))


def lift_curve(s_prof, p_prof, ref, base_gain, mode, open_end=None):
    """Look-ahead gain riding for quiet passages. Returns [(seconds, extra_dB)] or None when nothing would change.

    s_prof: 3-second loudness every half second; p_prof: true peak per half second; ref: the loudness this track is leveled by.
    Passages more than 4 LU below ref are raised part of the way back. Gain moves slowly (seconds), drops before loud entries
    because it is computed from the whole track in advance, is kept off near-silence, and never pushes a peak past the ceiling.

    open_end: for a profile from before 2.1.1, which stops up to 0.6 s before the end of the file, the highest peak those last
    moments can have (the track's own peak). Until they have been looked at (end_peak), they are taken to be that loud, so
    the lift is down in time for whatever may be there.
    """
    if mode not in LIFT or not s_prof:
        return None
    if open_end is not None:
        s_prof, p_prof = list(s_prof) + [s_prof[-1]], list(p_prof) + [open_end]
    ratio, max_boost = LIFT[mode]
    n = len(s_prof)
    c = [s_prof[min(n - 1, i + 3)] for i in range(n)]            # center the 3 s window on each point
    raw = []
    for v in c:
        deficit = (ref - 4.0) - v
        b = min(max_boost, ratio * deficit) if deficit > 0 else 0.0
        if v < -50.0:                                            # fade the lift out toward silence and noise floor
            b *= max(0.0, (v + 62.0) / 12.0)
        raw.append(b)
    w = 3
    lo = [min(raw[max(0, i - w):i + w + 1]) for i in range(n)]    # shrink boosts 1.5 s before and after louder moments
    sm = lo
    for _ in range(2):                                           # two passes of a 4 s average: smooth, slow fader moves
        k = 4
        acc = [0.0]
        for v in sm:
            acc.append(acc[-1] + v)
        sm = [(acc[min(n, i + k + 1)] - acc[max(0, i - k)]) / (min(n, i + k + 1) - max(0, i - k)) for i in range(n)]
    out = []
    for i in range(n):
        allowed = min(CEILING - (p + base_gain) for p in p_prof[max(0, i - 2):i + 3])
        out.append(max(0.0, min(sm[i], allowed)))
    if max(out) < 0.5:
        return None
    if n == 1:
        return [(0.0, round(out[0], 2))]
    pts = [(0.0, out[0])]
    for i in range(1, n - 1):                                    # drop points that sit on a straight line
        t0, v0 = pts[-1]
        t1, v1 = (i + 1) * 0.5, out[i + 1]
        t, v = i * 0.5, out[i]
        if abs(v - (v0 + (v1 - v0) * (t - t0) / (t1 - t0))) > 0.08 or t - t0 >= 8:
            pts.append((t, v))
    pts.append(((n - 1) * 0.5, out[-1]))
    return [(t, round(v, 2)) for t, v in pts]


def plan(db, track, mode, target, prevent_clip, dynamics, as_album, room=0.0):
    """Gain decision for one track. Returns dict(gain_db, lift, note).
    room: how much louder the tone controls can make its loudest moment (tone.room): that much is left free above it."""
    def bare(note, **more):
        """No leveling: the track as it is, but for the room the tone controls need."""
        peak = (track or {}).get("peak")
        g = min(0.0, -room - (peak if peak is not None else 0.0)) if room else 0.0
        return {"gain_db": round(g, 2), "lift": None, "note": note + (f", {g:+.1f} dB to make room for the tone controls" if g <= -0.05 else ""), **more}
    if mode == "off" or not track:
        return bare("Leveling off")
    lufs, peak, basis = track.get("lufs"), track.get("peak"), "track"
    if as_album and track.get("album_id"):
        a = db.album(track["album_id"])
        if a and a.get("lufs") is not None:
            lufs, peak, basis = a["lufs"], a["peak"], "album"
    if lufs is None or lufs <= -69.0:
        return bare("Not measured yet" if not track.get("scan_ver") else "Silent or unreadable, left alone", pending=not track.get("scan_ver"))
    g = target - lufs
    limited = False
    if (prevent_clip or room) and peak is not None and g + peak + room > CEILING:
        g, limited = CEILING - peak - room, True
    g = max(-30.0, min(20.0, g))
    lift, open_end = None, False
    if dynamics in LIFT:
        blobs = {"prof": track.get("prof"), "scan_ver": track.get("scan_ver")} if track.get("outside") else db.loudness_blobs(track["id"])
        if blobs and blobs.get("prof"):
            s, p = unpack_prof(blobs["prof"])
            open_end = bool(s) and (blobs.get("scan_ver") or 0) < FULL_VER
            own = track.get("peak")         # the end of this file cannot be louder than the file's own loudest moment (unknown: no lift there)
            lift = lift_curve(s, [x + room for x in p] if room else p, lufs, g, dynamics, open_end=(own + room if own is not None else CEILING - g) if open_end else None)
    note = f"{g:+.1f} dB by {basis} loudness ({lufs:.1f} LUFS)" + ((", held back by its peaks" + (" and the tone controls" if room else "")) if limited else "") + (", quiet passages lifted" if lift else "")
    return {"gain_db": round(g, 2), "lift": lift, "note": note, "limited": limited, "open_end": open_end}


def sum_album(db, aid):
    """The loudness of an album, from what is measured of its songs."""
    with db.lock:                                # (so that of two that do this at once, the later one has seen the later songs)
        al = album_loudness(db.album_hists(aid))
        if al:
            db.set_album_loudness(aid, al[0], al[1])


def sum_up(db):
    """After a library check: the albums that songs came to, went from or changed in."""
    for aid in db.albums_to_sum():
        sum_album(db, aid)


# ---------------------------------------------------------------- background scan
class LoudnessScanner:
    """Measures unmeasured tracks on low-priority worker threads. progress(done, left) and measured(track_id) are called from
    workers; ended(away) too, when a run has nothing more to do: away is how many tracks it could not measure because
    their files are not there right now (they stay unmeasured and are tried again in the next run)."""

    def __init__(self, db, workers=0, progress=None, measured=None, ended=None):
        self.db = db
        self.n = self.workers_for(workers)
        self.progress = progress or (lambda done, left: None)
        self.measured = measured or (lambda tid: None)
        self.ended = ended or (lambda away: None)
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.lock = threading.Lock()
        self.queue = deque()
        self.claimed = set()
        self.urgent = deque()
        self.fresh = set()           # measured since the queue was last filled: a row still waiting in it is not measured again
        self.away = set()            # files that were not there in this run
        self.broken = set()          # tracks at which the index or the disk refused in this run
        self.no_end = set()          # profiles whose last moments could not be added (not asked for again while Mewsic runs)
        self.only_urgent = False     # paused: measure nothing but what is about to play
        self.done_count = 0
        self.failed = 0
        self.threads = []
        self.started = 0.0
        self._alive = 0              # workers that have not yet decided to leave
        self._gen = 0                # counts the orders given (start, stop, another number of workers): a late restart obeys only the newest

    @staticmethod
    def auto_workers():
        return max(1, min(8, (os.cpu_count() or 4) // 4))

    @classmethod
    def workers_for(cls, setting):
        """How many tracks are measured at once for a value of the setting: 0 Normal (by the number of processors), 2 Gentle,
        16 Fast, below 0 paused. Gentle is never more than Normal: on a computer with fewer than eight processors Normal
        is one at a time, and "2 at a time" was the faster of the two there."""
        if not setting:
            return cls.auto_workers()
        if setting < 0:
            return 0
        return min(2, cls.auto_workers()) if setting == 2 else setting

    @property
    def running(self):
        return self._alive > 0

    def set_workers(self, n, then_start=True):
        """Change how many tracks are measured at once (-1 pauses). Takes effect as soon as the running files finish."""
        self.n = self.workers_for(n)
        self.only_urgent = self.n <= 0
        with self.lock:
            self._gen += 1
            gen = self._gen
        self.stop.set()
        def restart():
            for t in list(self.threads):
                t.join(timeout=20)
            if then_start and self.n > 0 and gen == self._gen:       # not when measuring was switched off, or set again, in the meantime
                self.start()
        threading.Thread(target=restart, daemon=True).start()

    def start(self):
        with self.lock:
            if self._alive > 0 or not FFMPEG or self.n <= 0:
                return False
            self._gen += 1
            self.stop.clear()
            self.done_count = 0
            self.away.clear()
            self.broken.clear()
            self.queue.clear()
            self.started = time.time()
            self._alive = self.n
            self.threads = [threading.Thread(target=self._work, daemon=True, name=f"loud{i}") for i in range(self.n)]
        for t in self.threads:
            t.start()
        return True

    def halt(self):
        with self.lock:
            self._gen += 1
        self.stop.set()

    def prioritize(self, track_ids):
        """Measure these next, or, for a track measured before 2.1.1, look at its last moments (see end_peak). A file from
        outside the library comes as its track dict: the result is kept in that, not in the index."""
        if not FFMPEG:
            return
        with self.lock:
            for t in track_ids:
                tid = t["id"] if isinstance(t, dict) else t
                if tid not in self.claimed and tid not in self.no_end and t not in self.urgent:
                    self.away.discard(tid)          # asked for by name: its file may well be back
                    self.urgent.append(t)
            if not self.urgent:
                return
        if not self.running:
            if self.n <= 0:          # measuring is paused: still measure what is about to play, one at a time
                self.only_urgent = True
                self.n = 1; self.start(); self.n = 0
            else:
                self.start()

    def _take(self):
        """The next job: (track row, "all" or "end", what was asked for by name or None). None or False: nothing (more) to
        do, and the worker that asked is from then on counted as gone, so that whoever brings work a moment later starts a
        new run. False tells the last worker to go that it is the last."""
        with self.lock:
            while self.urgent:
                tid = self.urgent.popleft()
                if isinstance(tid, dict):
                    if tid["id"] in self.claimed or tid.get("scan_ver"):
                        continue
                    self.claimed.add(tid["id"])
                    return {"id": tid["id"], "path": tid["path"], "album_id": None, "duration": tid.get("duration"), "outside": tid}, "all", tid
                if tid in self.claimed:
                    continue
                r = self.db.q1("SELECT id, path, album_id, duration, mtime, size, scan_ver, prof FROM tracks WHERE id=? AND scan_ver<?", (tid, FULL_VER))
                if not r or tid in self.no_end:
                    continue
                if r["scan_ver"] >= SCAN_VER and not (r["prof"] and can_pad()):
                    self.no_end.add(tid)        # nothing to add an end to, or no way to look at it: not asked for again
                    continue
                self.claimed.add(tid)
                return r, ("all" if r["scan_ver"] < SCAN_VER else "end"), tid
            if not self.only_urgent and not self.stop.is_set():
                if not self.queue:
                    self.fresh.clear()          # what the index hands out from here on no longer holds what this run measured
                    off = 0
                    while True:                 # past the tracks whose files are away: they stay unmeasured, at the head of the list
                        rows = self.db.loudness_todo(SCAN_VER, 300, offset=off)
                        self.queue.extend(r for r in rows if r["id"] not in self.claimed and r["id"] not in self.away and r["id"] not in self.broken)
                        if self.queue or len(rows) < 300:
                            break
                        off += 300
                while self.queue:
                    r = self.queue.popleft()
                    if r["id"] not in self.claimed and r["id"] not in self.fresh and r["id"] not in self.away and r["id"] not in self.broken:
                        self.claimed.add(r["id"])
                        return r, "all", None
            self._alive -= 1
            return None if self._alive else False

    def _work(self):
        counted = True
        try:
            while not self.stop.is_set():
                job = self._take()
                if not job:
                    counted = False
                    if job is False and not self.stop.is_set():
                        try:
                            self.ended(len(self.away))
                        except Exception as e:
                            print("loudness callback:", e)
                    break
                r, kind, asked = job
                try:
                    whole = self._end(r) if kind == "end" else self._all(r)
                except Exception as e:          # the index or the disk refused: not this track again in this run, and on with the next
                    print("loudness:", type(e).__name__, e, "at", r.get("path"))
                    with self.lock:
                        (self.no_end if kind == "end" else self.broken).add(r["id"])
                    whole = True
                finally:
                    with self.lock:
                        self.claimed.discard(r["id"])
                if not whole:                   # stopped halfway: what was asked for by name is still wanted when measuring goes on
                    if asked is not None:
                        with self.lock:
                            self.urgent.appendleft(asked)
                    break
        finally:
            if counted:
                with self.lock:
                    self._alive -= 1

    def _album(self, r):
        """The album this song is in now: a library check may have sorted it into another one while it was measured."""
        aid = self.db.val("SELECT album_id FROM tracks WHERE id=?", (r["id"],))
        if aid:
            sum_album(self.db, aid)

    def _other(self, r):
        """The file was replaced while it was being measured, and a library check has seen the new one. What was found out is
        about the old one and is dropped; the new one is next."""
        with self.lock:
            self.urgent.append(r["id"])
        return True

    def _all(self, r):
        """Measures one track from beginning to end and files the result. False: stopped before it was done."""
        there = os.path.exists(r["path"])
        res = measure(r["path"], self.stop) if there else None
        if self.stop.is_set():
            return False
        if r.get("outside") is not None:
            r["outside"].update({k: res[k] for k in ("lufs", "peak", "lra", "prof")} if res else {}, scan_ver=res["ver"] if res else SCAN_VER)
        elif res:
            if not self.db.set_loudness(r["id"], res["lufs"], res["peak"], res["lra"], res["hist"], res["prof"], res["ver"], of=r):
                return self._other(r)
        elif not there or not os.path.exists(r["path"]):
            # Not there right now: a drive that is not connected, or one that went away halfway. That says nothing about the
            # music, so nothing is written down (it would stand as "unreadable" for good) and the next run tries again.
            with self.lock:
                self.away.add(r["id"])
            return True
        else:
            self.failed += 1
            if not self.db.set_loudness(r["id"], None, None, None, None, None, SCAN_VER, of=r):
                return self._other(r)
        self._album(r)
        with self.lock:
            self.done_count += 1
            self.fresh.add(r["id"])
        try:
            self.measured(r["id"])
            self.progress(self.done_count, self.db.loudness_left(SCAN_VER))
        except Exception as e:
            print("loudness callback:", e)
        return True

    def _end(self, r):
        """Adds the last moments of the file to a profile from before 2.1.1 (a twentieth of a second of work, where measuring
        the whole file takes a second or two). False: stopped before it was done."""
        if not os.path.exists(r["path"]):
            return True                         # asked for again when it is about to play
        peak = end_peak(r["path"], self.stop)
        if self.stop.is_set():
            return False
        prof = with_end(r["prof"], peak) if peak is not None else None
        if prof is not None:
            self.db.set_profile(r["id"], prof, FULL_VER, SCAN_VER)
        else:                                   # too short, or ffmpeg could not jump to its end: the whole file, then
            res = measure(r["path"], self.stop)
            if self.stop.is_set():
                return False
            if not res or res["ver"] < FULL_VER:
                with self.lock:
                    self.no_end.add(r["id"])    # stays as it is: the lift keeps treating its end as if it were the loudest moment
                return True
            if self.db.set_loudness(r["id"], res["lufs"], res["peak"], res["lra"], res["hist"], res["prof"], res["ver"], of=r):
                self._album(r)
        try:
            self.measured(r["id"])
        except Exception as e:
            print("loudness callback:", e)
        return True
