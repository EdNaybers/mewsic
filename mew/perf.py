"""What Mewsic costs on this machine, second by second, written to data/perf.log.

Why it exists: a slow or stuttering desktop cannot be judged from the code alone. It depends on the graphics chip, the
screen, the compositor and what else is running. This keeps a plain record of what Mewsic itself was doing (frames drawn,
time spent drawing, how long the window went without answering, processor time, covers loaded) next to what the graphics
chip reported (how busy it was and how much of that was Mewsic), so a complaint can be traced to a cause instead of a guess.

It is cheap by construction, and it only runs while the log is switched on or a visualizer is drawing; otherwise its thread sleeps. All reading of /proc and /sys happens in one background thread: Mewsic's own figures and the
chip's load figure, nothing of any other program. While Mewsic sits still that is one small file a second and the chip's
figure four times a minute. The window's own thread only counts frames. Nothing here writes anything except the log.

The same readings feed the visualizer's governor (governor.py), which backs off when the graphics chip is saturated.
"""
import os, time, threading, glob, json
from . import config, plat

MAX_BYTES = 1_500_000
COMPOSITORS = ("cosmic-comp", "gnome-shell", "kwin_wayland", "kwin_x11", "sway", "Hyprland", "labwc", "weston", "river", "niri", "mutter")
TICK = 0.2            # the sampling thread wakes five times a second; a line is written once a second
try:
    HZ = os.sysconf("SC_CLK_TCK") or 100
except (ValueError, OSError, AttributeError):
    HZ = 100


def _read(path, limit=65536):
    try:
        with open(path, "rb") as f:
            return f.read(limit).decode("utf-8", "replace")
    except OSError:
        return None


def _int(path):
    s = _read(path, 64)
    try:
        return int(s.strip()) if s else None
    except ValueError:
        return None


def parse_fdinfo(text):
    """The DRM lines of one /proc/<pid>/fdinfo/<fd>: {'driver', 'pdev', 'client', 'engine_ns', 'mem_kb'} or None."""
    if not text or "drm-driver" not in text:
        return None
    out = {"driver": "", "pdev": "", "client": "", "engine_ns": 0, "mem_kb": 0}
    resident = total = legacy = 0
    for line in text.splitlines():
        if not line.startswith("drm-"):
            continue
        k, _, v = line.partition(":")
        v = v.strip()
        if k == "drm-driver":
            out["driver"] = v
        elif k == "drm-pdev":
            out["pdev"] = v
        elif k == "drm-client-id":
            out["client"] = v
        elif k.startswith("drm-engine-") and not k.startswith("drm-engine-capacity"):
            try:
                out["engine_ns"] += int(v.split()[0])
            except (ValueError, IndexError):
                pass
        elif k.startswith(("drm-resident-", "drm-total-", "drm-memory-")):
            try:
                n = int(v.split()[0]); unit = (v.split() + ["KiB"])[1]
                n = n * {"KiB": 1, "MiB": 1024, "GiB": 1048576}.get(unit, 1) if unit != "B" else n // 1024
            except (ValueError, IndexError):
                continue
            if k.startswith("drm-resident-"):
                resident += n
            elif k.startswith("drm-total-"):
                total += n
            else:
                legacy += n
    out["mem_kb"] = resident or total or legacy
    return out


class DrmClient:
    """Graphics-chip time and memory of one process, from the kernel's per-file accounting (fdinfo). Not every driver has it."""
    def __init__(self, pid="self"):
        self.pid = pid
        self.fds = []           # fd numbers that are DRM files
        self.scanned = 0.0
        self.prev = None        # (monotonic, total engine ns)
        self.pdev = ""; self.driver = ""

    def _scan(self):
        self.fds = []
        d = f"/proc/{self.pid}/fdinfo"
        try:
            names = os.listdir(d)
        except OSError:
            return
        for n in names:
            info = parse_fdinfo(_read(f"{d}/{n}", 4096))
            if info:
                self.fds.append(n)
                if info["pdev"] and not self.pdev:
                    self.pdev, self.driver = info["pdev"], info["driver"]
        self.scanned = time.monotonic()

    def sample(self):
        """(percent of the chip's time used since the last call or None, memory in MB or None)."""
        now = time.monotonic()
        if now - self.scanned > 10 or not self.scanned:     # which of the open files are graphics ones is looked up every ten seconds, not every time
            self._scan()
        seen, ns, kb = set(), 0, 0
        for n in list(self.fds):
            info = parse_fdinfo(_read(f"/proc/{self.pid}/fdinfo/{n}", 4096))
            if not info:
                continue
            key = (info["pdev"], info["client"] or n)
            if key in seen:         # several handles on one client report the same counters
                continue
            seen.add(key)
            ns += info["engine_ns"]; kb += info["mem_kb"]
        if not seen:
            self.prev = None
            return None, None
        pct = None
        if self.prev and now > self.prev[0] and ns >= self.prev[1]:
            pct = (ns - self.prev[1]) / 1e9 / (now - self.prev[0]) * 100.0
        self.prev = (now, ns)
        return pct, kb / 1024.0


def card_for(pdev):
    """/sys/class/drm/cardN/device for a PCI address, or None."""
    if not pdev:
        return None
    for c in sorted(glob.glob("/sys/class/drm/card[0-9]*")):
        if "-" in os.path.basename(c):
            continue
        try:
            if os.path.realpath(c + "/device").endswith(pdev):
                return c + "/device"
        except OSError:
            pass
    return None


def any_busy_card():
    """A card that reports how busy it is, when exactly one does (used only when our own card is unknown)."""
    found = [c + "/device" for c in sorted(glob.glob("/sys/class/drm/card[0-9]*")) if "-" not in os.path.basename(c) and os.path.exists(c + "/device/gpu_busy_percent")]
    return found[0] if len(found) == 1 else None


def find_pids(names):
    out = []
    try:
        me = os.getuid()
        for p in os.listdir("/proc"):
            if not p.isdigit():
                continue
            try:
                if os.stat(f"/proc/{p}").st_uid != me:
                    continue
            except OSError:
                continue
            comm = (_read(f"/proc/{p}/comm", 64) or "").strip()
            if comm in names:
                out.append((int(p), comm))
    except OSError:
        pass
    return out


def cpu_ticks(path):
    """utime + stime in clock ticks from a /proc stat file, and the task's name."""
    s = _read(path, 1024)
    if not s:
        return None, ""
    try:
        name = s[s.index("(") + 1:s.rindex(")")]
        rest = s[s.rindex(")") + 2:].split()
        return int(rest[11]) + int(rest[12]), name
    except (ValueError, IndexError):
        return None, ""


class Perf:
    def __init__(self, enabled=True, path=None):
        self.enabled = bool(enabled)
        self.path = path or config.data_path("perf.log")
        self.lock = threading.Lock()
        self.f = None
        self.stop = threading.Event()
        self.thread = None
        self.win = None
        # counted on the window's thread
        self.frames = 0; self.paint_ms = 0.0; self.paint_max = 0.0; self._t_paint = None
        self.stall_max = 0.0
        self.counts = {}                # name -> number since the last line (covers loaded, covers made, ...)
        self.context = lambda: {}       # set by the app: page, playing, visualizer state
        self.helper_pid = None
        # published for the governor
        self.gpu_busy = None            # percent, smoothed over a couple of seconds; None when the chip does not say
        self.gpu_me = None              # percent of the chip's time that was Mewsic
        self.gpu_raw = None
        self.gpu_at = 0.0               # when the chip was last read
        self.gpu_nonzero_at = 0.0       # when it last reported anything but zero (a reading that stays at zero while a visualizer draws is dead)
        self._fast = False; self._due = threading.Event()       # (see fast)
        self.card = ""; self._card_final = False; self._card_at = -1.0
        self.me = DrmClient("self"); self.comp = None; self.comp_name = ""
        self._active = True
        self._comp_looked = 0.0
        self._busy_file = os.environ.get("MEWSIC_GPU_BUSY_FILE") or None       # tests point this at a plain file
        self._totals = {"lines": 0, "frames": 0, "stalls50": 0, "stall_max": 0.0, "cpu_sum": 0.0, "busy_sum": 0.0, "busy_n": 0, "t0": time.time()}

    @property
    def fast(self):
        """Sample the chip twice a second: a visualizer is running."""
        return self._fast

    @fast.setter
    def fast(self, on):
        self._fast = bool(on)
        self._look()

    def _look(self):
        """The thread sleeps for good while nobody needs its readings: no log is kept and no visualizer runs."""
        (self._due.set if self.enabled or self._fast or self.stop.is_set() else self._due.clear)()

    # ------------------------------------------------------------------ log file
    def _open(self):
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > MAX_BYTES:
                os.replace(self.path, self.path + ".1")
            self.f = open(self.path, "a", buffering=1, encoding="utf-8")
        except OSError as e:
            print("performance log:", e)
            self.f = None; self.enabled = False; self._look()

    def _w(self, text):
        if not self.enabled or self.f is None:
            return
        with self.lock:
            try:
                self.f.write(text + "\n")
                if self.f.tell() > MAX_BYTES:
                    self.f.close(); os.replace(self.path, self.path + ".1"); self.f = open(self.path, "a", buffering=1, encoding="utf-8")
            except (OSError, ValueError):
                pass

    def note(self, text):
        """One line about something that happened (a wall opened, covers finished, the governor stepped)."""
        self._w(time.strftime("%I:%M:%S %p") + " # " + str(text))

    def count(self, name, n=1):
        self.counts[name] = self.counts.get(name, 0) + n

    def set_enabled(self, on):
        on = bool(on)
        if on and not self.enabled:
            self.enabled = True; self._look()
            if self.f is None:
                self._open()
            self.note("performance log switched on")
        elif not on and self.enabled:
            self.note("performance log switched off")
            self.enabled = False; self._look()

    # ------------------------------------------------------------------ start / stop
    def start(self, header):
        """header: dict of facts about this run (version, screen, settings) for the first lines."""
        if self.enabled:
            self._open()
            self._w("")
            self._w(time.strftime("=== Mewsic started %Y-%m-%d %I:%M %p === ") + json.dumps(header, ensure_ascii=False))
            self._w("# columns: pg page | pl playing | fr frames drawn | pt ms spent drawing / longest frame | st longest wait of the window's thread, ms | cpu, mt, hp: percent of one "
                    "processor core for all of Mewsic, its window thread, the cover helper | top: busiest other thread | rss MB | gb graphics chip busy % | me Mewsic's share % | "
                    "cp the compositor's share % (only when started with MEWSIC_PERF_COMPOSITOR=1) | gm Mewsic's graphics memory MB | vr, gt: the chip's own and borrowed memory in use, MB | "
                    "cov covers shown/made | viz scene@frames/lines(level)")
        if plat.WIN:
            return                    # the readings come from /proc and /sys: without them the visualizer goes by whether its frames arrive in time
        self._look()
        self.thread = threading.Thread(target=self._run, name="perf", daemon=True)
        self.thread.start()

    def attach(self, win):
        """Count the window's frames. Costs two tiny callbacks per frame drawn and nothing when no frame is drawn."""
        self.win = win
        def hook(*_):
            clock = win.get_frame_clock()
            if clock is None or getattr(self, "_clock", None) is clock:
                return
            self._clock = clock
            clock.connect("before-paint", self._before)
            clock.connect("after-paint", self._after)
        win.connect("realize", hook)
        hook()

    def _before(self, *_):
        self._t_paint = time.perf_counter()

    def _after(self, *_):
        self.frames += 1
        if self._t_paint is not None:
            ms = (time.perf_counter() - self._t_paint) * 1000.0
            self.paint_ms += ms
            if ms > self.paint_max:
                self.paint_max = ms

    def close(self):
        self.stop.set(); self._look()
        t = self._totals
        dur = max(1.0, time.time() - t["t0"])
        self.note(f"closing after {dur / 60:.1f} min: {t['frames']} frames drawn, longest wait {t['stall_max']:.0f} ms, waits over 50 ms: {t['stalls50']}, "
                  f"average processor use {t['cpu_sum'] / max(1, t['lines']):.1f}%"
                  + (f", graphics chip busy on average {t['busy_sum'] / t['busy_n']:.0f}%" if t["busy_n"] else ""))
        with self.lock:
            try:
                if self.f:
                    self.f.close()
            except OSError:
                pass
            self.f = None

    # ------------------------------------------------------------------ the sampling thread
    def _lowest_priority(self):
        """A little below normal, not the very lowest: the readings also steer the visualizer, so they must keep coming on a loaded machine."""
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 5)
        except (OSError, AttributeError, PermissionError):
            pass

    def _ping(self):
        """Ask the window's thread to answer; how long that takes is how long the window was not responding."""
        from gi.repository import GLib
        sent = time.perf_counter()
        def answer():
            ms = (time.perf_counter() - sent) * 1000.0
            if ms > self.stall_max:
                self.stall_max = ms
            return False
        try:
            GLib.idle_add(answer, priority=GLib.PRIORITY_DEFAULT)
        except Exception:
            pass

    def _busy(self):
        if self._busy_file:
            return _int(self._busy_file)
        if not self._card_final and self._card_at != self.me.scanned:
            self._card_at = self.me.scanned
            if self.me.pdev:            # the chip that really draws Mewsic: its reading or none, never another chip's
                self.card = card_for(self.me.pdev) or ""; self._card_final = True
            else:                       # not drawing through a chip yet (or ever): the only chip that reports a load, if there is one
                self.card = any_busy_card() or ""
        return _int(self.card + "/gpu_busy_percent") if self.card else None

    def _run(self):
        self._lowest_priority()
        pid = os.getpid()
        prev_cpu = {}; n = 0
        idle_lines = 0
        want_comp = bool(os.environ.get("MEWSIC_PERF_COMPOSITOR"))      # off unless asked for: see the note on the cp column below
        def pct(key, path):
            """Percent of one core used by that task since it was last looked at (whenever that was), and its name."""
            ticks, name = cpu_ticks(path)
            t = time.monotonic()
            if ticks is None:
                prev_cpu.pop(key, None); return None, name
            old = prev_cpu.get(key); prev_cpu[key] = (ticks, t)
            return (None if old is None or t <= old[1] else (ticks - old[0]) / HZ / (t - old[1]) * 100.0), name
        while not self.stop.wait(TICK):
            if not self._due.is_set():
                self._due.wait()
                prev_cpu.clear(); self.me.prev = None; self.gpu_busy = None         # what was read before the rest says nothing about now
                self.frames = 0; self.paint_ms = self.paint_max = self.stall_max = 0.0
                continue
            n += 1
            if self._active or n % 5 == 0:      # while Mewsic is doing something, check five times a second that its window answers
                self._ping()
            # The chip's load: twice a second and more while a visualizer runs (it steers the governor), once a second while Mewsic
            # is doing something else, and four times a minute while it just sits there.
            if (self.fast and n % 2 == 0) or (n % 5 == 0 and (self._active or self.fast or n % 75 == 0)):
                b = self._busy()
                self.gpu_raw = b
                self.gpu_at = time.monotonic()
                if b:
                    self.gpu_nonzero_at = self.gpu_at
                if b is None:
                    self.gpu_busy = None
                else:
                    self.gpu_busy = b if self.gpu_busy is None else self.gpu_busy + (b - self.gpu_busy) * (0.3 if self.fast else 0.5)
            if n % 5:
                continue
            # ---- once a second: first the little that tells whether anything is going on at all
            cpu, _ = pct("all", "/proc/self/stat")
            hp = None
            if self.helper_pid:
                hp, _ = pct(("h", self.helper_pid), f"/proc/{self.helper_pid}/stat")
            fr, self.frames = self.frames, 0
            pt, self.paint_ms = self.paint_ms, 0.0
            pm, self.paint_max = self.paint_max, 0.0
            st, self.stall_max = self.stall_max, 0.0
            counts, self.counts = self.counts, {}
            t = self._totals
            t["frames"] += fr
            if st > 50:
                t["stalls50"] += 1
            t["stall_max"] = max(t["stall_max"], st)
            active = fr > 0 or (cpu or 0) >= 1.5 or st > 30 or bool(counts) or (hp or 0) >= 1.0
            self._active = active
            # Mewsic's own share of the chip, from the kernel's accounting for this process: only while it is doing something
            me_pct = me_mb = None
            if active or self.fast:
                me_pct, me_mb = self.me.sample()
            else:
                self.me.prev = None
            self.gpu_me = me_pct
            if not active:
                idle_lines += 1
                if idle_lines % 15:
                    continue            # sitting still: nothing more is read, and a line is written four times a minute
            else:
                idle_lines = 0
            if not self.enabled:
                continue
            # ---- the rest is only read for a line that gets written
            now = time.monotonic()
            mt, _ = pct("main", f"/proc/self/task/{pid}/stat")
            top = ("", 0.0)
            try:
                tids = os.listdir("/proc/self/task")
                for tid in tids:
                    if int(tid) == pid:
                        continue
                    p, name = pct(("t", tid), f"/proc/self/task/{tid}/stat")
                    if p is not None and p > top[1]:
                        top = (name, p)
                if len(prev_cpu) > len(tids) + 8:       # threads come and go with every track: forget the ones that are gone
                    alive = set(tids)
                    for k in [k for k in prev_cpu if isinstance(k, tuple) and k[0] == "t" and k[1] not in alive]:
                        del prev_cpu[k]
            except (OSError, ValueError):
                pass
            # cp, the compositor's share, means reading another program's accounting. It is left alone unless Mewsic is started
            # with MEWSIC_PERF_COMPOSITOR=1; what is not Mewsic's (gb minus me) says nearly as much.
            cp_pct = None
            if want_comp and active:
                if now - self._comp_looked > 30:
                    self._comp_looked = now
                    if self.comp is None or (_read(f"/proc/{self.comp.pid}/comm", 64) or "").strip() != self.comp_name:
                        found = find_pids(COMPOSITORS)
                        self.comp, self.comp_name = (DrmClient(found[0][0]), found[0][1]) if found else (None, "")
                if self.comp:
                    cp_pct = self.comp.sample()[0]
            elif self.comp:
                self.comp.prev = None
            vr = gt = None
            if self.card:
                v = _int(self.card + "/mem_info_vram_used"); g = _int(self.card + "/mem_info_gtt_used")
                vr = v / 1048576.0 if v is not None else None
                gt = g / 1048576.0 if g is not None else None
            rss = 0
            s_ = _read("/proc/self/statm", 256)
            if s_:
                try:
                    rss = int(s_.split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1048576.0
                except (ValueError, IndexError, OSError):
                    pass
            try:
                ctx = self.context() or {}
            except Exception:
                ctx = {}
            t["lines"] += 1; t["cpu_sum"] += cpu or 0.0
            if self.gpu_raw is not None:
                t["busy_sum"] += self.gpu_raw; t["busy_n"] += 1
            f1 = lambda v: "-" if v is None else f"{v:.1f}"
            f0 = lambda v: "-" if v is None else f"{v:.0f}"
            bits = [time.strftime("%I:%M:%S %p"), f"pg={ctx.get('page', '-')}", f"pl={int(bool(ctx.get('playing')))}", f"fr={fr}", f"pt={pt:.0f}/{pm:.0f}", f"st={st:.0f}",
                    f"cpu={f1(cpu)}", f"mt={f1(mt)}", f"hp={f1(hp)}", f"top={top[0].replace(' ', '_') or '-'}:{top[1]:.0f}", f"rss={rss:.0f}",
                    f"gb={f0(self.gpu_raw)}", f"me={f1(me_pct)}", f"cp={f1(cp_pct)}", f"gm={f0(me_mb)}", f"vr={f0(vr)}", f"gt={f0(gt)}"]
            if counts:
                bits.append("cov=" + ",".join(f"{k}:{v}" for k, v in sorted(counts.items())))
            if ctx.get("viz"):
                bits.append("viz=" + str(ctx["viz"]))
            if not active:
                bits.append("(idle)")
            self._w(" ".join(bits))

    def describe_gpu(self):
        """One line for the log header and Settings: which chip draws Mewsic, and whether it reports its load."""
        if plat.WIN:
            return "no load reading on Windows"
        self.me._scan()
        card = card_for(self.me.pdev)
        if not self.me.pdev:
            return "no graphics chip accounting for this process (software drawing, or a driver that does not report it)"
        vendor = (_read(f"/sys/bus/pci/devices/{self.me.pdev}/vendor", 16) or "").strip()
        device = (_read(f"/sys/bus/pci/devices/{self.me.pdev}/device", 16) or "").strip()
        name = {"0x1002": "AMD", "0x10de": "NVIDIA", "0x8086": "Intel"}.get(vendor, vendor)
        busy = card is not None and os.path.exists(card + "/gpu_busy_percent")
        return f"{name} {device} at {self.me.pdev} (driver {self.me.driver}), load reading {'available' if busy else 'not available'}"
