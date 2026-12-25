"""Loudness leveling.

Every track is measured once with the EBU R128 meter built into ffmpeg (one decode pass, files are only read).
Stored per track: integrated loudness, true peak, loudness range, a histogram of the 400 ms loudness blocks
(so album loudness can be computed exactly without decoding again), and a half-second loudness and peak profile
(so quiet passages can be lifted with a look-ahead gain curve instead of a pumping compressor).
"""
import os, re, zlib, math, struct, array, subprocess, threading, time, shutil
from collections import deque
from . import plat

SCAN_VER = 2
CEILING = -1.0          # dBTP that leveling never pushes peaks above
HBINS, HMIN = 800, -70.0  # histogram: 0.1 LU bins from -70 LUFS
_frame = re.compile(r"\bt:\s*([\d.]+)\s+TARGET:\S+ LUFS\s+M:\s*(-?[\d.]+|-?inf|nan)\s+S:\s*(-?[\d.]+|-?inf|nan).*?FTPK:\s*((?:-?[\d.]+|-?inf|nan)(?:\s+(?:-?[\d.]+|-?inf|nan))*)\s+dBFS")
_summary = {"I": re.compile(r"^\s*I:\s+(-?[\d.]+|-?inf|nan) LUFS"), "LRA": re.compile(r"^\s*LRA:\s+(-?[\d.]+|-?inf|nan) LU"), "Peak": re.compile(r"^\s*Peak:\s+(-?[\d.]+|-?inf|nan) dBFS")}
FFMPEG = shutil.which("ffmpeg")
LIFT = {"gentle": (0.5, 8.0), "strong": (0.75, 14.0)}  # (ratio, maximum boost in dB)


def _f(s, default=-120.0):
    try:
        v = float(s)
        return v if math.isfinite(v) else default
    except ValueError:
        return default


# ---------------------------------------------------------------- measuring
def measure(path, stop=None, nice=True):
    """Run the meter on one file. Returns dict(lufs, peak, lra, hist, prof) or None if the file could not be decoded."""
    if not FFMPEG:
        return None
    cmd = [FFMPEG, "-hide_banner", "-nostats", "-nostdin", "-i", path, "-map", "0:a:0", "-vn", "-sn", "-dn", "-af", "ebur128=peak=true", "-f", "null", "-"]
    extra = {}
    if nice:
        cmd, extra = plat.low_priority(cmd)
    hist = [0] * HBINS
    s_prof, p_prof = bytearray(), bytearray()
    out = {}
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace", **extra)
    except OSError:
        return None
    half, pk_acc, in_summary = 0, -120.0, False
    try:
        for line in proc.stderr:
            if stop is not None and stop.is_set():
                proc.kill()
                return None
            if "TARGET:" in line:
                m = _frame.search(line)
                if not m:
                    continue
                t, mom, sht = float(m.group(1)), _f(m.group(2)), _f(m.group(3))
                pk_acc = max(pk_acc, max(_f(x) for x in m.group(4).split()))
                if t >= 0.39:
                    b = int(round((mom - HMIN) * 10))
                    if 0 <= b < HBINS:
                        hist[b] += 1
                    elif b >= HBINS:
                        hist[HBINS - 1] += 1
                k = int(t * 2 + 0.01)
                if k > half:  # one profile point per half second
                    half = k
                    s_prof.append(max(0, min(255, int(round((sht + 70) * 2)))))
                    p_prof.append(max(0, min(255, int(round((pk_acc + 60) * 4)))))
                    pk_acc = -120.0
            elif "Summary:" in line:
                in_summary = True
            elif in_summary:
                for k, rx in _summary.items():
                    m = rx.match(line)
                    if m and k not in out:
                        out[k] = _f(m.group(1), -70.0 if k != "Peak" else -120.0)
    finally:
        proc.wait()
    if "I" not in out:
        return None
    lufs = integrated(hist)
    if lufs is None:
        lufs = out["I"]
    return {"lufs": lufs, "peak": out.get("Peak", 0.0), "lra": out.get("LRA", 0.0),
            "hist": zlib.compress(array.array("I", hist).tobytes(), 6),
            "prof": zlib.compress(struct.pack("<I", len(s_prof)) + bytes(s_prof) + bytes(p_prof), 6)}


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


def lift_curve(s_prof, p_prof, ref, base_gain, mode):
    """Look-ahead gain riding for quiet passages. Returns [(seconds, extra_dB)] or None when nothing would change.

    s_prof: 3-second loudness every half second; p_prof: true peak per half second; ref: the loudness this track is leveled by.
    Passages more than 4 LU below ref are raised part of the way back. Gain moves slowly (seconds), drops before loud entries
    because it is computed from the whole track in advance, is kept off near-silence, and never pushes a peak past the ceiling.
    """
    if mode not in LIFT or not s_prof:
        return None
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
    pts = [(0.0, out[0])]
    for i in range(1, n - 1):                                    # drop points that sit on a straight line
        t0, v0 = pts[-1]
        t1, v1 = (i + 1) * 0.5, out[i + 1]
        t, v = i * 0.5, out[i]
        if abs(v - (v0 + (v1 - v0) * (t - t0) / (t1 - t0))) > 0.08 or t - t0 >= 8:
            pts.append((t, v))
    pts.append(((n - 1) * 0.5, out[-1]))
    return [(t, round(v, 2)) for t, v in pts]


def plan(db, track, mode, target, prevent_clip, dynamics, as_album):
    """Gain decision for one track. Returns dict(gain_db, lift, note)."""
    if mode == "off" or not track:
        return {"gain_db": 0.0, "lift": None, "note": "Leveling off"}
    lufs, peak, basis = track.get("lufs"), track.get("peak"), "track"
    if as_album and track.get("album_id"):
        a = db.album(track["album_id"])
        if a and a.get("lufs") is not None:
            lufs, peak, basis = a["lufs"], a["peak"], "album"
    if lufs is None or lufs <= -69.0:
        return {"gain_db": 0.0, "lift": None, "note": "Not measured yet" if not track.get("scan_ver") else "Silent or unreadable, left alone", "pending": not track.get("scan_ver")}
    g = target - lufs
    limited = False
    if prevent_clip and peak is not None and g + peak > CEILING:
        g, limited = CEILING - peak, True
    g = max(-30.0, min(20.0, g))
    lift = None
    if dynamics in LIFT:
        blobs = {"prof": track.get("prof")} if track.get("outside") else db.loudness_blobs(track["id"])
        if blobs and blobs.get("prof"):
            s, p = unpack_prof(blobs["prof"])
            lift = lift_curve(s, p, lufs, g, dynamics)
    note = f"{g:+.1f} dB by {basis} loudness ({lufs:.1f} LUFS)" + (", held back by its peaks" if limited else "") + (", quiet passages lifted" if lift else "")
    return {"gain_db": round(g, 2), "lift": lift, "note": note, "limited": limited}


# ---------------------------------------------------------------- background scan
class LoudnessScanner:
    """Measures unmeasured tracks on low-priority worker threads. progress(done, left) and measured(track_id) are called from workers."""

    def __init__(self, db, workers=0, progress=None, measured=None):
        self.db = db
        self.n = self.auto_workers() if not workers else max(0, workers)
        self.progress = progress or (lambda done, left: None)
        self.measured = measured or (lambda tid: None)
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.lock = threading.Lock()
        self.queue = deque()
        self.claimed = set()
        self.urgent = deque()
        self.only_urgent = False     # paused: measure nothing but what is about to play
        self.done_count = 0
        self.failed = 0
        self.threads = []
        self.started = 0.0

    @staticmethod
    def auto_workers():
        return max(1, min(8, (os.cpu_count() or 4) // 4))

    @property
    def running(self):
        return any(t.is_alive() for t in self.threads)

    def set_workers(self, n, then_start=True):
        """Change how many tracks are measured at once (-1 pauses). Takes effect as soon as the running files finish."""
        self.n = self.auto_workers() if not n else (0 if n < 0 else n)
        self.only_urgent = self.n <= 0
        self.stop.set()
        def restart():
            for t in self.threads:
                t.join(timeout=20)
            if then_start and self.n > 0:
                self.start()
        threading.Thread(target=restart, daemon=True).start()

    def start(self):
        if self.running or not FFMPEG or self.n <= 0:
            return False
        self.stop.clear()
        self.done_count = 0
        self.started = time.time()
        self.threads = [threading.Thread(target=self._work, daemon=True, name=f"loud{i}") for i in range(self.n)]
        for t in self.threads:
            t.start()
        return True

    def halt(self):
        self.stop.set()

    def prioritize(self, track_ids):
        """Measure these next. A file from outside the library comes as its track dict: the result is kept in that, not in the index."""
        with self.lock:
            for t in track_ids:
                if (t["id"] if isinstance(t, dict) else t) not in self.claimed:
                    self.urgent.append(t)
        if not self.running:
            if self.n <= 0:          # measuring is paused: still measure what is about to play, one at a time
                self.only_urgent = True
                self.n = 1; self.start(); self.n = 0
            else:
                self.start()

    def _take(self):
        with self.lock:
            while self.urgent:
                tid = self.urgent.popleft()
                if isinstance(tid, dict):
                    if tid["id"] in self.claimed or tid.get("scan_ver"):
                        continue
                    self.claimed.add(tid["id"])
                    return {"id": tid["id"], "path": tid["path"], "album_id": None, "duration": tid.get("duration"), "outside": tid}
                if tid in self.claimed:
                    continue
                r = self.db.q1("SELECT id, path, album_id, duration FROM tracks WHERE id=? AND scan_ver<?", (tid, SCAN_VER))
                if r:
                    self.claimed.add(tid)
                    return r
            if self.only_urgent:
                return None
            if not self.queue:
                self.queue.extend(r for r in self.db.loudness_todo(SCAN_VER, 300) if r["id"] not in self.claimed)
            while self.queue:
                r = self.queue.popleft()
                if r["id"] not in self.claimed:
                    self.claimed.add(r["id"])
                    return r
        return None

    def _work(self):
        while not self.stop.is_set():
            r = self._take()
            if r is None:
                break
            res = measure(r["path"], self.stop) if os.path.exists(r["path"]) else None
            if self.stop.is_set():
                with self.lock:
                    self.claimed.discard(r["id"])
                break
            if r.get("outside") is not None:
                r["outside"].update({k: res[k] for k in ("lufs", "peak", "lra", "prof")} if res else {}, scan_ver=SCAN_VER)
            elif res:
                self.db.set_loudness(r["id"], res["lufs"], res["peak"], res["lra"], res["hist"], res["prof"], SCAN_VER)
            else:
                self.failed += 1
                self.db.set_loudness(r["id"], None, None, None, None, None, SCAN_VER)
            if r["album_id"]:
                al = album_loudness(self.db.album_hists(r["album_id"]))
                if al:
                    self.db.set_album_loudness(r["album_id"], al[0], al[1])
            with self.lock:
                self.done_count += 1
                self.claimed.discard(r["id"])
            try:
                self.measured(r["id"])
                self.progress(self.done_count, self.db.loudness_left(SCAN_VER))
            except Exception as e:
                print("loudness callback:", e)
