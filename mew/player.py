"""Audio engine. GStreamer does all decoding and output on its own threads; Python only steers.

Signal path:  decoder -> [convert] -> gain -> spectrum tap -> [convert] -> sound card
  - Leveling off: the gain stage sits at exactly 1.0 and the path is format-transparent (bit-exact up to the sound system).
  - Leveling on: samples are converted to floating point first, so gain changes cost no precision.
  - Gain is driven by a control curve keyed to track position, swapped at the exact sample where the next track begins (gapless-safe).
"""
import warnings
import os, json, math, re, subprocess, threading, shlex, time, ctypes
from collections import deque
import gi
gi.require_version("Gst", "1.0")
gi.require_version("GstController", "1.0")
from gi.repository import Gst, GstController, GObject, GLib
from . import config, plat, tone

Gst.init(None)
SEC = Gst.SECOND
warnings.filterwarnings("ignore", message=".*ValueArray.*")     # the one call used to read a few spectrum values quickly
SPEC_BINS = 513          # linear bins from the spectrum element: a 1024-point transform, the size a browser analyzer gives Wave.js
WAVE_BYTES = 131072
_PCM = {"S16LE": ("h", 32768.0, 2), "S24LE": ("3", 32768.0, 3), "S24_32LE": ("i", 8388608.0, 4), "S32LE": ("i", 2147483648.0, 4), "F32LE": ("f", 1.0, 4), "F64LE": ("d", 1.0, 8)}


# What reads each kind of file: GStreamer elements, any one of which will do, and the package that brings them on Ubuntu, Debian and their relatives.
_BASE, _GOOD, _BAD, _UGLY, _AV = ("gstreamer1.0-plugins-base", "gstreamer1.0-plugins-good", "gstreamer1.0-plugins-bad", "gstreamer1.0-plugins-ugly", "gstreamer1.0-libav")
_READERS = {".flac": (("flacparse",), _GOOD), ".mp3": (("mpg123audiodec", "avdec_mp3float", "avdec_mp3", "mad"), _GOOD), ".ogg": (("oggdemux",), _BASE), ".oga": (("oggdemux",), _BASE), ".opus": (("oggdemux",), _BASE),
            ".m4a": (("qtdemux",), _GOOD), ".mp4": (("qtdemux",), _GOOD), ".aac": (("avdec_aac", "faad", "fdkaacdec"), _AV), ".wav": (("wavparse",), _GOOD), ".aif": (("aiffparse",), _BAD), ".aiff": (("aiffparse",), _BAD),
            ".wv": (("wavpackdec", "avdec_wavpack"), _GOOD), ".ape": (("avdemux_ape",), _AV), ".wma": (("asfdemux",), _UGLY), ".dsf": (("avdemux_dsf",), _AV), ".mka": (("matroskademux",), _GOOD)}
_readable = {}


def lacking(plan):
    """None when this kind of file can be read here; otherwise what to tell the user."""
    ext = os.path.splitext((plan.get("track") or {}).get("path") or "")[1].lower()
    if ext not in _readable:
        els, pkg = _READERS.get(ext, ((), ""))
        _readable[ext] = None if not els or any(Gst.ElementFactory.find(e) for e in els) else (
            f"this Mewsic cannot read {ext[1:].upper()} files." if plat.WIN else
            f"nothing on this computer reads {ext[1:].upper()} files yet. On Ubuntu, Pop!_OS, Mint and Debian the package {pkg} brings that; start Mewsic again after installing it.")
    return _readable[ext]


def db_to_lin(db):
    return 10 ** (db / 20.0)


def _run(cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


class ForcedRate:
    """PipeWire's clock.force-rate, which "native sample rate" sets so that the sound system runs at the rate of the file.
    The rate belongs to the whole computer, so: one request at a time and in the order given, the newest one winning;
    given back as soon as no track of Mewsic's needs it; given back to what was there before Mewsic set its first one,
    not to "none"; and left alone once somebody else has changed it. A note in the data folder says that a rate of
    Mewsic's is in force, so that a run that ended without giving it back (a crash, a power cut) is made up for at the
    next start, and so that a rate nobody noted there is known to be somebody else's."""
    CMD = ["pw-metadata", "-n", "settings", "0", "clock.force-rate"]

    def __init__(self, note, cmd=None):
        self.note, self.cmd = note, list(cmd or self.CMD)
        self.ours = 0                 # the rate of ours that is in force (0: none)
        self.before = 0               # what our first one took the place of
        self.theirs = 0               # the rate somebody else has asked for while ours was in force (0: none)
        self.asked = 0                # the newest request
        self._gen = self._done = 0
        self._recover = False
        self._cv = threading.Condition()
        self._thread = None

    def read(self):
        """The rate that is forced right now (0: none), or None when that cannot be told."""
        m = re.search(r"value:'(\d+)'", _run(self.cmd))
        return int(m.group(1)) if m else None

    def _noted(self, d):
        try:
            if d is None:
                os.remove(self.note)
            else:
                with open(self.note + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(d, f)
                plat.replace(self.note + ".tmp", self.note)
        except OSError:
            pass

    def _wake(self):
        self._gen += 1
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._work, daemon=True, name="rate")
            self._thread.start()
        self._cv.notify_all()
        return self._gen

    def set(self, rate, wait=0.0):
        """Ask for this rate, or with 0 give it back. Returns at once, or with `wait` after that many seconds at most, for
        a caller that wants it in force before going on. True: done on return."""
        rate = int(rate or 0)
        with self._cv:
            self.asked = rate
            if not rate and not self.ours and self._done == self._gen:
                return True           # nothing of ours is set and nothing is under way: nothing to give back
            gen = self._wake()
            end = time.monotonic() + wait
            while self._done < gen and time.monotonic() < end:
                self._cv.wait(max(0.01, end - time.monotonic()))
            return self._done >= gen

    def recover(self):
        """At the start: if an earlier run left its note, see to it (on the worker, the window does not wait)."""
        if os.path.exists(self.note):
            with self._cv:
                self._recover = True
                self._wake()

    def _work(self):
        while True:
            with self._cv:
                while self._done == self._gen:
                    self._cv.wait()
                want, gen, rec, self._recover = self.asked, self._gen, self._recover, False
            try:
                if rec:
                    self._left_over()
                self._apply(want)
            except Exception as e:
                print("sample rate:", e)
            with self._cv:
                self._done = gen
                self._cv.notify_all()

    def _left_over(self):
        try:
            with open(self.note, encoding="utf-8") as f:
                d = json.load(f)
            was, before = int(d.get("set") or 0), int(d.get("before") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            was = before = 0
        if was and not self.ours and self.read() == was:      # still the one that run had set: back to what it had found
            _run(self.cmd + [str(before)])
        if not self.ours:
            self._noted(None)

    def _apply(self, want):
        if want == self.ours:
            return
        if want:
            now = self.read()
            if self.ours and now is not None and now != self.ours:      # somebody else has asked for a rate since: theirs counts
                self.ours = self.before = 0
                self._noted(None)
                self.theirs = now
            if now and now == self.theirs:                              # ... for as long as they want it
                return
            self.theirs = 0
            if not self.ours:
                self.before = now or 0
            self._noted({"set": want, "before": self.before})
            _run(self.cmd + [str(want)])
            self.ours = want
        else:
            now = self.read()
            if now is None or now == self.ours:               # ours still (or it cannot be told): give it back
                _run(self.cmd + [str(self.before)])
            self.ours = self.before = 0
            self._noted(None)


WIN_SINKS = ("wasapi2sink", "wasapisink", "directsoundsink")        # Windows: the newest way to the sound system first


def win_sink():
    """Name of the output element this Windows build has, or ''."""
    return next((n for n in WIN_SINKS if Gst.ElementFactory.find(n)), "")


def _win_outputs():
    """Windows' sound outputs as its sound system lists them. Where the output element can take a device for itself alone
    (GStreamer's wasapi2sink from 1.28 on), the same devices are also offered for exclusive use."""
    shared, default, want, alone = [], "", win_sink(), False
    try:
        mon = Gst.DeviceMonitor.new()
        mon.add_filter("Audio/Sink", None)
        for d in mon.get_devices() or []:
            el = d.create_element(None)
            if el is None or el.get_factory().get_name() != want:
                continue
            alone = alone or el.find_property("exclusive") is not None
            ident = el.get_property("device") or ""
            p = d.get_properties()
            is_def = bool(p and p.has_field("device.default") and p.get_value("device.default"))
            if is_def and p.has_field("device.actual-id"):
                # not a device but a stand-in for "whichever is the default one": that is what "Follow the system" means already
                default = p.get_string("device.actual-id") or default
                continue
            if ident and not any(o["name"] == ident for o in shared):
                shared.append({"name": ident, "label": d.get_display_name() or ident, "spec": "", "default": is_def, "state": ""})
                default = ident if is_def else default
        for o in shared:
            o["default"] = o["name"] == default
    except Exception as e:
        print("sound outputs:", e)
    return {"shared": shared, "exclusive": [{"name": o["name"], "label": o["label"]} for o in shared] if alone else [], "default": default}


def list_outputs():
    """Sound outputs: sound-system sinks (shared) and raw ALSA devices (exclusive)."""
    if plat.WIN:
        return _win_outputs()
    shared, exclusive, default = [], [], ""
    try:
        default = _run(["pactl", "get-default-sink"]).strip()
        for s in json.loads(_run(["pactl", "-f", "json", "list", "sinks"]) or "[]"):
            shared.append({"name": s.get("name", ""), "label": s.get("description") or s.get("name", ""), "spec": s.get("sample_specification", ""),
                           "default": s.get("name") == default, "state": s.get("state", "")})
        if shared and not any(o["default"] for o in shared):   # no named default: take the one that is running, else the first
            (next((o for o in shared if o["state"] == "RUNNING"), None) or shared[0])["default"] = True
    except Exception:
        pass
    try:
        cards = {}
        for line in open("/proc/asound/cards"):
            p = line.split("]")[0].split("[")
            if len(p) == 2 and p[0].strip().isdigit():
                cards[int(p[0])] = (p[1].strip(), line.split(":", 1)[1].strip() if ":" in line else p[1].strip())
        for line in open("/proc/asound/pcm"):
            head, *rest = [x.strip() for x in line.split(":")]
            if "playback" in line and "-" in head:
                c, d = (int(x) for x in head.split("-"))
                cid, cname = cards.get(c, (str(c), f"card {c}"))
                exclusive.append({"name": f"hw:CARD={cid},DEV={d}", "label": f"{cname.split(' - ')[-1]}: {rest[0] if rest else ''}".strip(": ")})
    except Exception:
        pass
    return {"shared": shared, "exclusive": exclusive, "default": default}


def device_rate(name=None):
    """Sample rate the sound system currently runs the given (or default) output at, or 0 if unknown."""
    o = list_outputs()
    for s in o["shared"]:
        if (name and s["name"] == name) or (not name and s["default"]):
            for part in s["spec"].replace("Hz", "").split():
                if part.isdigit() and int(part) > 8000:
                    return int(part)
    return 0


class Player(GObject.GObject):
    __gsignals__ = {
        "track-started": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "state": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "ended": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "error": (GObject.SignalFlags.RUN_FIRST, None, (str, object)),
        "want-next": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "seeked": (GObject.SignalFlags.RUN_FIRST, None, (float,)),       # a jump inside the track, to this second
    }

    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.state = "stopped"
        self.starting = False         # a track has been started and does not sound yet
        self._want = "stopped"        # what was asked for last: playing, paused or stopped (the engine follows a moment later)
        self.current = None           # plan of the audible track
        self._upnext = deque()        # the next few plans, kept ready so a gapless hand-over never waits on the interface
        self._pending = deque()       # plans whose stream has been requested but not yet reached the gain stage
        self._arrived = deque()       # plans applied at the gain stage, waiting for the main thread
        self._lock = threading.Lock()
        self.float_path = False
        self.fade = 1.0               # the sleep timer turns the music down with this before it stops it (1.0: not at all)
        self._wave = deque(maxlen=64)
        self._wave_want = set()       # who wants the last moments of sound kept (the visualizers)
        self._tap_id = 0; self._tap_pad = None
        self.rate = ForcedRate(os.path.join(config.DATA, "forced-rate.json"))
        self.spectrum_raw = None      # the latest full spectrum (while a visualizer is showing)
        self.spectrum_low = None      # the latest lowest few values only (while just the header cat listens)
        self._low_need = 12
        self._low_ok = True
        self._tabs = {}
        self._quiet_start = None      # a plan being started again after a late seek, not to be announced as a new track
        self._handed = set()          # ids of plans given to GStreamer ahead of time (gapless) that have not started yet
        self._tear = threading.Lock()  # see _down(): a tear-down and a hand-over of the next track never overlap
        self._left = []               # pipelines GStreamer got stuck in: left behind, and held on to so nothing tries to clear them away
        self._settling = 0.0          # until then (time.monotonic) the track that began last is still being set up inside playbin
        self._spec_want = {}          # who wants spectrum reports, and how many a second
        self._spec_hz = 0
        self._sf = None; self._sf_t = 0.0
        self.output_lost = False      # the last error came from the sound system, not from a file
        self.stuck = False            # it could not be stopped when Mewsic closed
        self._lack = None             # (plan, what is missing) while a missing decoder was reported and it is not clear yet what comes of it
        self._curve_lock = threading.Lock()     # the gain curve is set from the streaming thread (a new track) and from here (a new plan)
        self._curve_of = None         # the plan whose curve is in place
        self._pure = None             # that plan's own curve, while a ramp towards it is laid over it (see update_gain)
        self._ramp_n = 0
        self._build()

    # ---- pipeline
    def _make_sink(self):
        test = os.environ.get("MEWSIC_TEST_SINK")
        mode = self.settings.get("output_mode")
        dev = self.settings.get("output_device")
        self.exclusive = False
        if test:
            self.exclusive = mode == "exclusive" and bool(dev)        # (a test's stand-in output is told apart the same way)
            return Gst.parse_bin_from_description(test, True)
        if plat.WIN:
            # Windows' sound system takes one sample rate per output (the one chosen in its sound settings), so music at another rate
            # is converted here, with the resampler at its best setting, rather than by whatever stands in the way.
            name = win_sink()
            if not name:
                return Gst.ElementFactory.make("autoaudiosink", "out")
            b = Gst.parse_bin_from_description(f"audioresample quality=10 ! audioconvert ! {name} name=out", True)
            out = b.get_by_name("out")
            try:
                if mode in ("device", "exclusive") and dev:
                    out.set_property("device", dev)
                if mode == "exclusive" and dev and out.find_property("exclusive") is not None:
                    # The device for Mewsic alone: nothing of Windows' mixer in between, and each track at its own sample rate
                    # where the device takes that rate (the resampler in front does nothing then).
                    out.set_property("exclusive", True)
                    self.exclusive = True
            except Exception as e:
                print("sound output:", e)
            return b
        if mode == "exclusive" and dev:
            b = Gst.parse_bin_from_description(f"audioresample quality=10 ! audioconvert ! alsasink name=out device={shlex.quote(dev)}", True)
            self.exclusive = True
            return b
        sink = Gst.ElementFactory.make("pulsesink", "out")
        if sink is None:
            return Gst.ElementFactory.make("autoaudiosink", "out")
        sink.set_property("client-name", "Mewsic")
        props = Gst.Structure.new_empty("props")
        props.set_value("media.role", "music")
        props.set_value("application.id", config.APP_ID)
        props.set_value("application.icon-name", config.APP_ID)
        sink.set_property("stream-properties", props)
        if mode == "device" and dev:
            sink.set_property("device", dev)
        return sink

    def _build(self):
        self.pipe = Gst.ElementFactory.make("playbin3", "play") or Gst.ElementFactory.make("playbin", "play")
        self.pipe.set_property("flags", 0x02 | 0x10)  # audio only, volume handled by the sink where possible
        b = Gst.Bin.new("mewsic-audio")
        self.cin = Gst.ElementFactory.make("audioconvert", "cin")
        self.fmt = Gst.ElementFactory.make("capsfilter", "fmt")
        self.gain = Gst.ElementFactory.make("volume", "gain")
        self.spec = Gst.ElementFactory.make("spectrum", "spec")
        self.cout = Gst.ElementFactory.make("audioconvert", "cout")
        self.sink = self._make_sink()
        self.spec.set_property("bands", SPEC_BINS)
        self.spec.set_property("interval", SEC // max(1, self._spec_hz))
        self.spec.set_property("threshold", -100)
        self.spec.set_property("post-messages", self._spec_hz > 0)
        self._sf = None
        self.cout.set_property("dithering", 2)  # TPDF dither if a conversion ever has to reduce bit depth
        # the tone controls stand in the path only while they are switched on: off, the sound does not pass through them
        self.eq = Gst.ElementFactory.make("equalizer-10bands", "eq") if tone.on(self.settings) else None
        self.set_bands(tone.bands(self.settings))
        path = [e for e in (self.cin, self.fmt, self.gain, self.eq, self.spec, self.cout, self.sink) if e is not None]
        for e in path:
            b.add(e)
        for x, y in zip(path, path[1:]):
            x.link(y)
        b.add_pad(Gst.GhostPad.new("sink", self.cin.get_static_pad("sink")))
        self.pipe.set_property("audio-sink", b)
        self._apply_float_path()
        # gain automation: every gain value reaches the volume element through this curve, keyed to track position
        self.cs = GstController.InterpolationControlSource()
        self.cs.set_property("mode", GstController.InterpolationMode.LINEAR)
        self.gain.add_control_binding(GstController.DirectControlBinding.new_absolute(self.gain, "volume", self.cs))
        self._set_curve([(0, 1.0)])
        self.gain.get_static_pad("sink").add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM, self._on_event)
        self._tap_id = 0; self._tap_pad = None
        self._tap()
        self.pipe.connect("about-to-finish", self._about_to_finish)
        bus = self.pipe.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_message)
        self.set_volume(self.settings.get("volume"))

    def want_spectrum(self, who, hz):
        """Ask for spectrum reports `hz` times a second (0: no longer needed). The engine reports at the highest rate anyone
        asked for and stays silent when nobody is looking: a visualizer asks for 60, the header cat for 12."""
        if hz > 0:
            self._spec_want[who] = hz
        else:
            self._spec_want.pop(who, None)
        new = max(self._spec_want.values(), default=0)
        if new != self._spec_hz:
            self._spec_hz = new
            if new > 0:
                self.spec.set_property("interval", SEC // new)
            else:
                self.spectrum_raw = self.spectrum_low = None
            self.spec.set_property("post-messages", new > 0)

    def rebuild_output(self):
        """Switch sound output. Playback resumes at the same spot: the same track picked up again, not a new play of it."""
        plan, pos, was = self.current, self.position(), self.state
        self._renew()
        if plan and was in ("playing", "paused"):
            self.play(plan, start_at=pos, paused=(was == "paused"))
            self._quiet_start = plan                    # as in _restart_at: its start is not announced as a new track
        else:
            self._release_rate()

    def set_bands(self, bands):
        """The tone controls as they are to sound from now on (heard at once). Core._tone_moved says when."""
        self.bands_set = list(bands)
        if self.eq is not None:
            for i, x in enumerate(bands):
                self.eq.set_property(f"band{i}", x)
            if self.state == "paused":
                self._settle()              # nothing plays, so nothing is turned down little by little either

    def tone_switch(self, plan=None):
        """Were the tone controls switched on or off? Then the path of the sound is laid anew, at the same spot of the track,
        which starts at the level it has in `plan`: the one that leaves the room they need."""
        if tone.on(self.settings) == (self.eq is not None):
            return False
        if plan and self.current and plan.get("track", {}).get("id") == self.current.get("track", {}).get("id"):
            self.current.update(gain_db=plan.get("gain_db"), lift=plan.get("lift"), note=plan.get("note"))
        self.rebuild_output()
        return True

    def _apply_float_path(self):
        self._sf = None
        caps = Gst.Caps.from_string("audio/x-raw,format=F32LE,layout=interleaved") if self.float_path or self.eq is not None else Gst.Caps.new_any()
        self.fmt.set_property("caps", caps)

    def set_float_path(self, on):
        if bool(on) != self.float_path:
            self.float_path = bool(on)
            self._apply_float_path()

    # ---- gain curve
    def _set_curve(self, points):
        """points: [(seconds, linear_gain)], at least one. Held flat before the first and after the last point."""
        self.cs.unset_all()
        for t, g in points:
            self.cs.set(int(max(0.0, t) * SEC), float(g))
        self.cs.set(int(48 * 3600 * SEC), float(points[-1][1]))
        self._curve = list(points)

    def _plan_points(self, plan):
        base = db_to_lin(plan.get("gain_db") or 0.0)
        lift = plan.get("lift")
        if not lift:
            return [(0, base)]
        return [(t, base * db_to_lin(db)) for t, db in lift]

    def gain_at(self, pos):
        pts = getattr(self, "_curve", [(0, 1.0)])
        if pos <= pts[0][0]:
            return pts[0][1]
        for (t0, g0), (t1, g1) in zip(pts, pts[1:]):
            if t0 <= pos <= t1:
                return g0 + (g1 - g0) * ((pos - t0) / (t1 - t0) if t1 > t0 else 1)
        return pts[-1][1]

    def update_gain(self, plan, ramp=0.4):
        """Re-apply the gain plan of the playing track (settings changed, or its loudness just got measured), with a short ramp
        (0: at once, for a track that is paused).
        The ramp lies over the new plan only while it lasts. After it, and at once when the listener jumps to another place,
        the plan itself is in place, so that what lies before this spot plays at its own level too, not at the level from
        before the change."""
        if not self.current or plan.get("track", {}).get("id") != self.current.get("track", {}).get("id"):
            return
        self.current.update(gain_db=plan.get("gain_db"), lift=plan.get("lift"), note=plan.get("note"))
        pos = self.position()
        with self._curve_lock:
            if self._curve_of is not self.current:
                return                  # the curve in place is the next track's already (a hand-over is under way)
            now = self.gain_at(pos)
            new = self._plan_points(self.current)
            if ramp <= 0:
                self._set_curve(new); self._pure = None
                return
            self._curve = new
            target = self.gain_at(pos + ramp)
            self._set_curve([(pos, now), (pos + ramp, target)] + [(t, g) for t, g in new if t > pos + ramp])
            self._pure = new
            self._ramp_n += 1
            n = self._ramp_n
        GLib.timeout_add(int(ramp * 1000) + 400, self._settle, n)

    def _settle(self, n=None):
        """The ramp of update_gain is over (or the listener jumps elsewhere): the plan's own curve takes its place."""
        with self._curve_lock:
            if self._pure is not None and (n is None or n == self._ramp_n):
                self._set_curve(self._pure)
                self._pure = None
        return False

    # ---- streaming-thread callbacks
    def _on_event(self, pad, info):
        ev = info.get_event()
        if ev.type == Gst.EventType.STREAM_START and pad.get_parent() is self.gain:      # (not a pipeline that was left behind, see _renew)
            with self._lock:
                plan = self._pending.popleft() if self._pending else None
                self._handed.discard(id(plan))
            if plan is not None:
                with self._curve_lock:
                    self._curve_of, self._pure = plan, None
                    self._set_curve(self._plan_points(plan))
                with self._lock:
                    self._arrived.append(plan)
        return Gst.PadProbeReturn.OK

    def _on_buffer(self, pad, info):
        buf = info.get_buffer()
        ok, m = buf.map(Gst.MapFlags.READ)
        if ok:
            self._wave.append((buf.pts, bytes(m.data[:WAVE_BYTES])))
            buf.unmap(m)
        return Gst.PadProbeReturn.OK

    @property
    def wave_on(self):
        return bool(self._wave_want)

    def want_wave(self, who, on):
        """Keep the last moments of sound for a visualizer (on) or stop (off). The tap sits in the audio path only while
        someone asked for it, so ordinary listening never runs any of this."""
        if on:
            self._wave_want.add(who)
        else:
            self._wave_want.discard(who)
        self._tap()

    def _tap(self):
        need = bool(self._wave_want)
        if need and not self._tap_id:
            self._tap_pad = self.spec.get_static_pad("src")
            self._tap_id = self._tap_pad.add_probe(Gst.PadProbeType.BUFFER, self._on_buffer)
        elif not need and self._tap_id:
            self._tap_pad.remove_probe(self._tap_id)
            self._tap_id = 0; self._tap_pad = None
            self._wave.clear()

    def _down(self, state):
        """Take the pipeline down (to READY or NULL), never at the same moment as a hand-over of the next track.
        GStreamer 1.24 can lock up for good if the main thread tears the pipeline down while one of GStreamer's own threads is
        inside the 'about to finish' call giving it the next uri: each ends up waiting for a lock the other holds. So the two are
        kept apart with one lock of our own. This side waits for a hand-over in progress to finish; the other side (below) does
        not wait at all, it simply hands over nothing while a tear-down is under way.

        That lock does not cover everything. GStreamer can also lock up inside the tear-down by itself, when it meets the
        output being set up for a track that is just beginning (the last two seconds of the one before, the first moments
        of a new one): the main thread, taking the pads down, waits for the thread that carries the sound, and that one,
        inside playbin's sink, waits for a lock the tear-down holds. Random playing at speed, on tracks a few seconds long,
        ran into it in about one run in three (300 quick actions each), in 2.1 as in every version before; pressing Next in
        the wrong hundredth of a second does the same. The window then stood still for good. So every tear-down is made on a
        thread of its own and given two seconds: if it has not come back by then, this pipeline is left where it is and a
        new one takes its place. Two seconds of silence instead of a Mewsic that has to be ended by hand."""
        if not self._guarded(state):
            self._renew(stuck=True)

    def _halt(self):
        """Stop what plays, to start something else or for good.

        While a track is just beginning inside playbin (a start that has not come through yet, the hand-over to the next
        track, the half second after either) playbin is busy setting its output up on its own threads. Stopping it in that
        moment is what can lock it up (see _down), and when it does not lock up it can be left with a wrong idea of its own
        output, which GStreamer answers at the next start by ending the whole program (gstplaybin3.c, reconfigure_output:
        "assertion failed: (combine->sinkpad == NULL)"; seen once in some fifteen runs of random clicking). So a playbin
        that is stopped in such a moment is not started again: it is taken down for good and a fresh one stands in its
        place. Stopped at any other time, in the middle of a track, it is kept and used again, as before. (A fresh one for
        every start would be simpler, but GStreamer 1.24 does not give back about 8 kB of each playbin it has made.)"""
        with self._lock:
            busy = bool(self._pending or self._arrived)
        if busy or time.monotonic() < self._settling:
            self._renew()
        else:
            self._down(Gst.State.READY)

    def _about_to_finish(self, pipe):
        if pipe is not self.pipe:
            return          # a pipeline that was left behind (see _renew)
        if not self._tear.acquire(blocking=False):
            return          # the pipeline is being taken down right now: whatever comes next starts afresh anyway
        try:
            with self._lock:
                plan = self._upnext.popleft() if self._upnext else None
                if plan is not None:
                    self._pending.append(plan)
                    self._handed.add(id(plan))
            if plan is not None:
                pipe.set_property("uri", plan["uri"])
                GLib.idle_add(self.emit, "want-next")
        finally:
            self._tear.release()

    # ---- bus (main thread)
    def _on_message(self, bus, msg):
        t = msg.type
        if t == Gst.MessageType.ELEMENT:
            s = msg.get_structure()
            if s is not None and s.get_name() == "spectrum":
                self._on_spectrum(s)
            elif s is not None and s.get_name() == "missing-plugin":
                with self._lock:
                    plan = self._pending[-1] if self._pending else None          # the file asked for last: with short tracks the one before may not have begun either
                if plan is not None and (self._lack is None or self._lack[0] is not plan):
                    self._lack = (plan, s.get_string("name") or "a decoder")
                    GLib.timeout_add(700, self._still_lacking, plan, -1.0)
        elif t == Gst.MessageType.STREAM_START:
            with self._lock:
                plan = self._arrived.popleft() if self._arrived else None
            if plan is not None:
                quiet, self._quiet_start = plan is self._quiet_start, None
                self.current = plan
                self._sf = None
                self._settling = time.monotonic() + 0.5
                self._after_start(plan)
                if not quiet:                 # a quiet start is the same track picked up again after a seek (see _restart_at)
                    self.emit("track-started", plan)
        elif t == Gst.MessageType.EOS:
            self.starting, self._want = False, "stopped"
            self._halt()
            self._set_state("stopped")
            self._release_rate()
            self.emit("ended")
        elif t == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            with self._lock:
                plan = self._pending[0] if self._pending else self.current
            f = msg.src.get_factory() if isinstance(msg.src, Gst.Element) else None
            self._fail(err.message, plan, output=bool(f and "Sink" in (f.get_metadata("klass") or "")))
        elif t == Gst.MessageType.STATE_CHANGED and msg.src == self.pipe:
            old, new, pend = msg.parse_state_changed()
            if new == Gst.State.PLAYING:
                if self._want == "playing":           # (not the late news of a start that has been paused since)
                    self.starting = False
                    self._set_state("playing")
            elif new == Gst.State.PAUSED and pend == Gst.State.VOID_PENDING and self._want == "paused":
                self.starting = False
                self._set_state("paused")

    def _fail(self, message, plan, output=False):
        """output: it is not the file, the sound system did not take the sound."""
        lack, self._lack = self._lack, None
        self.starting, self._want = False, "stopped"
        self.output_lost = output
        if lack and lack[0] is plan:
            message = f"it needs a decoder that is not installed ({lack[1]})."
        with self._lock:
            self._pending.clear(); self._arrived.clear(); self._handed.clear()
        self._renew()             # (the old one's bus goes with it: one failure posts several errors, the first says the most)
        self._set_state("stopped")
        self._release_rate()                     # nothing plays: the sound system's rate is not ours to hold on to
        self.emit("error", message, plan)
        return False

    def _refuse(self, lack, plan):
        """What play() says about a file that nothing here can read, a moment later: and only if this is still the track that
        was asked for, not when another one has been started since, or all was stopped."""
        with self._lock:
            still = bool(self._pending) and self._pending[0] is plan
        return self._fail(lack, plan) if still else False

    def _guarded(self, state, limit=2.0):
        """Take the pipeline down on a thread of its own and wait for that no longer than `limit` seconds. True: it is down.
        After a failure GStreamer (1.24) can lock up in there for good: the tear-down waits for the thread that carries the
        sound, and that thread, inside playbin, waits for the tear-down. The window must not hang with them."""
        pipe, tear = self.pipe, self._tear
        def go():
            with tear:
                pipe.set_state(state)
        t = threading.Thread(target=go, daemon=True, name="teardown")
        t.start(); t.join(limit)
        return not t.is_alive()

    def _renew(self, stuck=False):
        """A new pipeline in place of this one. After a sound output has refused the sound, playbin (GStreamer 1.24) is left in
        a state in which the next start can trip it up or lock it; a fresh one has no such past. The old one is taken down
        for good if it lets itself (stuck: it has already shown that it does not), and otherwise left behind."""
        old = self.pipe
        try:
            old.get_bus().remove_signal_watch()
        except Exception as e:
            print("sound:", e)
        if stuck or not self._guarded(Gst.State.NULL):
            self._left.append(old)
            print("sound: a pipeline that would not stop was left behind")
        self._tear = threading.Lock()
        self._build()

    def _still_lacking(self, plan, before):
        """GStreamer said that a decoder is missing. An error follows as a rule and the queue moves on. Now and then none does, and
        everything would stand still for good: so once nothing moves any more and the track has not begun, it counts as an error here."""
        if self._lack is None or self._lack[0] is not plan:
            return False                          # an older question; a newer one has its own timer
        with self._lock:
            waiting = any(p is plan for p in self._pending)
        if not waiting:                           # it has begun after all: only a picture or a subtitle in it could not be read
            self._lack = None
            return False
        pos = self.position()
        if self.state != "paused" and pos == before:
            return self._fail("", plan)
        GLib.timeout_add(700, self._still_lacking, plan, pos)
        return False

    def _on_spectrum(self, s):
        if self._spec_hz < 30 and self._low_ok:
            # only the header cat is listening, and it follows the lowest notes: read those few values and nothing else.
            # (Unpacking all 513 costs about twenty times as much, and is left for when a visualizer is on screen.)
            try:
                ok, arr = s.get_list("magnitude")
                if ok:
                    self.spectrum_low = [arr.get_nth(i) for i in range(min(self._low_need, arr.n_values))]
                    self.spectrum_raw = None
                    return
            except Exception:
                self._low_ok = False
        try:
            mags = s.get_value("magnitude")
        except Exception:
            # older bindings cannot unpack the list directly: parse the serialized structure
            txt = s.to_string()
            i = txt.find("magnitude=(float){")
            if i < 0:
                return
            j = txt.find("}", i)
            mags = [float(x) for x in txt[i + 18:j].split(",")]
        ok, end = s.get_clock_time("endtime")
        delay = 0
        clock = self.pipe.get_clock() if self._spec_hz >= 30 else None     # only a visualizer needs it timed to the sound
        if ok and clock is not None:
            ok2, rt = s.get_clock_time("running-time")
            now = clock.get_time() - self.pipe.get_base_time()
            if ok2:
                delay = max(0, min(400, (rt - now) // 1000000))
        mags = list(mags)
        if delay > 4:
            GLib.timeout_add(int(delay), self._publish, mags)
        else:
            self._publish(mags)

    def _publish(self, mags):
        self.spectrum_raw = mags
        return False

    def _set_state(self, st):
        if st != self.state:
            self.state = st
            self.emit("state", st)

    # ---- sound system sample rate
    def sink_rate(self):
        """The sample rate the output is being fed right now, or 0 (Windows: the rate its sound system runs that output at)."""
        try:
            el = self.sink.get_by_name("out") if isinstance(self.sink, Gst.Bin) else self.sink
            caps = el.get_static_pad("sink").get_current_caps() if el is not None else None
            return int(caps.get_structure(0).get_value("rate")) if caps is not None and caps.get_size() else 0
        except Exception:
            return 0

    def _want_rate(self, plan):
        """The rate to ask the sound system for with this track, or 0 to leave it alone."""
        if plat.WIN:
            return 0                  # asking the sound system for a rate is a thing of PipeWire's
        rate = (plan.get("track") or {}).get("samplerate") or 0
        return rate if self.settings.get("native_rate") and not self.exclusive and rate in (44100, 48000, 88200, 96000, 176400, 192000) else 0

    def _after_start(self, plan):
        # a gapless hand-over to a track with another rate: switch as it begins. A track whose rate the sound system is not
        # asked for (an unusual one, or the setting was switched off meanwhile) gives the last one back.
        self.rate.set(self._want_rate(plan))

    def _release_rate(self):
        self.rate.set(0)

    # ---- control (main thread)
    def play(self, plan, start_at=0.0, paused=False):
        self._quiet_start = None
        self._halt()
        bus = self.pipe.get_bus()          # drop messages left over from the previous stream (a failed file posts several errors)
        bus.set_flushing(True); bus.set_flushing(False)
        with self._lock:
            self._pending.clear(); self._arrived.clear(); self._handed.clear()
            self._pending.append(plan)
            self._upnext.clear()
        self._wave.clear(); self._lack = None
        lack = lacking(plan)
        if lack:
            GLib.idle_add(self._refuse, lack, plan)
            return
        rate = self._want_rate(plan)
        if rate and rate != self.rate.asked:     # a fresh start: switch the sound system first, so the opening notes are not caught in the switch
            self.rate.set(rate, wait=2.0)
            time.sleep(0.12)
        else:
            self.rate.set(rate)                  # (with 0, as with an output of Mewsic's own: the last one is given back)
        self.pipe.set_property("uri", plan["uri"])
        if start_at > 0.5:
            self.pipe.set_state(Gst.State.PAUSED)
            self.pipe.get_state(3 * SEC)
            self.pipe.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, int(start_at * SEC))
        self.starting, self._want = True, "paused" if paused else "playing"
        if paused:
            self.pipe.set_state(Gst.State.PAUSED)
            self.state = "paused"; self.emit("state", "paused")
        else:
            if self.state == "paused":      # what was paused is not what plays now: a press of Pause means this track
                self._set_state("playing")
            self.pipe.set_state(Gst.State.PLAYING)

    def set_upcoming(self, plans):
        """The next few tracks in play order (the first one follows the current track without a gap)."""
        ready = []
        for p in plans or []:
            if lacking(p):
                break                 # a kind of file nothing here can read: the track before it plays to its end, then the queue says so and goes on
            ready.append(p)
        with self._lock:
            self._upnext = deque(ready)

    def waiting(self):
        """The plans kept ready for after the current track that have not been handed to the decoder yet."""
        with self._lock:
            return list(self._upnext)

    def committed(self):
        """Plans already handed to the decoder (current hand-over in flight). The queue must not re-offer these."""
        with self._lock:
            return list(self._pending) + list(self._arrived)

    def handed(self):
        """Whether the next track has been given to the sound engine and has not begun yet (a track's last two seconds or so)."""
        with self._lock:
            return bool(self._handed)

    def pause(self):
        """Also in the instant a track starts, before any of it is heard: it then stands at its beginning. (Until 2.3.2 a pause
        in that instant was lost: the engine had not said yet that it plays, and so there was nothing to pause.)"""
        if self.state == "playing" or (self.starting and self._want == "playing"):
            self._want = "paused"
            self.pipe.set_state(Gst.State.PAUSED)
            self._set_state("paused")

    def resume(self):
        if self.state == "paused":
            self._want = "playing"
            self.pipe.set_state(Gst.State.PLAYING)

    def toggle(self):
        self.pause() if self.state == "playing" else self.resume()

    def stop(self):
        self._halt()
        with self._lock:
            self._pending.clear(); self._arrived.clear(); self._upnext.clear(); self._handed.clear()
        self.current = None
        self.starting, self._want = False, "stopped"
        self._set_state("stopped")
        self._release_rate()

    def shutdown(self):
        """The end. With a sound system that no longer answers, GStreamer would wait here for half a minute; nobody waits that long
        for a window to close, so it gets two seconds, and main() then leaves without it."""
        self.stuck = not self._guarded(Gst.State.NULL) or bool(self._left)
        self.rate.set(0, wait=3.0)

    def position(self):
        ok, pos = self.pipe.query_position(Gst.Format.TIME)
        return pos / SEC if ok else 0.0

    def duration(self):
        ok, d = self.pipe.query_duration(Gst.Format.TIME)
        if ok and d > 0:
            return d / SEC
        return (self.current or {}).get("track", {}).get("duration") or 0.0

    def seek(self, seconds):
        if self.state not in ("playing", "paused"):
            return
        with self._lock:
            handed = bool(self._handed)         # the next track has been given to GStreamer and has not started yet
        if handed and self.current is not None:
            self._restart_at(max(0.0, seconds))
        else:
            self._settle()
            self._wave.clear()
            self.pipe.seek_simple(Gst.Format.TIME, Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE, int(max(0, seconds) * SEC))
        self.emit("seeked", float(max(0.0, seconds)))

    def _restart_at(self, seconds):
        """About two seconds before a track ends, the next one is handed to GStreamer so the change is gapless. From then on
        GStreamer (1.24) applies a seek to that next track instead of this one, so a rewind in a track's last moments jumped
        ahead a track. Instead, this track is started again at the place asked for. It is the same track, not a new play, so
        nothing is announced; the tracks after it are lined up afresh."""
        cur = self.current
        self.play(cur, start_at=seconds, paused=self.state == "paused")
        self._quiet_start = cur                     # its start is noticed later, on the main loop
        GLib.idle_add(self.emit, "want-next")

    def set_volume(self, v):
        """v: 0..1 slider position (cubic taper, so the low end is usable)."""
        v = max(0.0, min(1.0, float(v)))
        self.volume = v
        self.pipe.set_property("volume", v ** 3 * self.fade)

    def set_fade(self, f):
        """A factor on top of the volume (1.0: none), for turning the music down before it is stopped. The volume setting itself
        stays what it is, and so does the slider."""
        self.fade = max(0.0, min(1.0, float(f)))
        self.pipe.set_property("volume", self.volume ** 3 * self.fade)

    # ---- what the output is really doing
    def stream_format(self):
        """(format, rate, channels) negotiated at the gain stage and at the sound card side. Asked for many times a second by
        the visualizer feeds, so the answer is kept for half a second (and dropped when a new stream starts)."""
        now = time.monotonic()
        if self._sf is not None and now - self._sf_t < 0.5:
            return self._sf
        out = {}
        for key, el, pad in (("in", self.cin, "sink"), ("tap", self.spec, "src"), ("out", self.cout, "src")):
            caps = el.get_static_pad(pad).get_current_caps()
            if caps and caps.get_size():
                s = caps.get_structure(0)
                out[key] = (s.get_string("format"), s.get_int("rate")[1], s.get_int("channels")[1])
        if len(out) == 3:
            self._sf, self._sf_t = out, now
        return out

    # ---- visualizer feeds
    def _band_table(self, n, fmin, fmax, rate, nb):
        """Which spectrum values make up each of n log-spaced bands, and each band's tilt: worked out once, then reused."""
        key = (n, fmin, fmax, rate, nb)
        tab = self._tabs.get(key)
        if tab is None:
            hz = rate / 2 / nb
            tab = []
            for i in range(n):
                f0 = fmin * (fmax / fmin) ** (i / n)
                f1 = fmin * (fmax / fmin) ** ((i + 1) / n)
                a, b = int(f0 / hz), max(int(f0 / hz) + 1, int(f1 / hz) + 1)
                tab.append((a, min(b, nb), 3.0 * math.log2(max(1.0, (f0 + f1) / 2 / 250.0))))  # gentle tilt so highs are visible
            if len(self._tabs) > 16:
                self._tabs.clear()
            self._tabs[key] = tab
        return tab

    def bands(self, n=64, fmin=40.0, fmax=16000.0):
        """n log-spaced bands, 0..1, from the latest spectrum frame."""
        raw = self.spectrum_raw
        if not raw or self.state != "playing":
            return [0.0] * n
        rate = (self.stream_format().get("in") or (None, 44100, 2))[1] or 44100
        out = []
        for a, b, tilt in self._band_table(n, fmin, fmax, rate, len(raw)):
            if a >= b:
                out.append(0.0); continue
            v = (max(raw[a:b]) + tilt + 72) / 62
            out.append(0.0 if v < 0.0 else (1.0 if v > 1.0 else v))
        return out

    def bass(self):
        """The low end (roughly 40 to 180 Hz) as 0..1, which the header cat's ears follow. The same figure as the average of
        the first two of eight bands, but it needs only the first few spectrum values."""
        if self.state != "playing":
            return 0.0
        raw = self.spectrum_raw if self._spec_hz >= 30 or not self._low_ok else self.spectrum_low
        if not raw:
            return 0.0
        rate = (self.stream_format().get("in") or (None, 44100, 2))[1] or 44100
        tab = self._band_table(8, 40.0, 16000.0, rate, SPEC_BINS)[:2]
        self._low_need = max(4, tab[1][1])
        tot = 0.0
        for a, b, tilt in tab:
            seg = raw[a:b]
            if seg:
                v = (max(seg) + tilt + 72) / 62
                tot += 0.0 if v < 0.0 else (1.0 if v > 1.0 else v)
        return tot / 2

    def spectrum_db(self):
        """Latest spectrum frame as SPEC_BINS decibel values on a linear frequency axis (None when nothing plays)."""
        raw = self.spectrum_raw
        return raw if raw and self.state == "playing" else None

    def _locate(self, need):
        """Raw samples of the most recent frames at the spot now being heard, plus their layout. `need` counts frames at
        CD-like rates: high-rate music (88.2 kHz and up) is thinned to every 2nd or 4th frame, so a picture covers the same
        stretch of time and the same pitches whatever the file's rate."""
        if not self._wave or self.state != "playing":
            return None
        sf = self.stream_format().get("tap")
        lay = _PCM.get(sf[0]) if sf else None
        if not lay or not sf[1] or not sf[2]:
            return None
        code, scale, width = lay
        rate, ch = sf[1], sf[2]
        fsz = width * ch
        dec = 1 if rate < 70000 else (2 if rate < 140000 else 4)
        need *= dec
        now = self.pipe.query_position(Gst.Format.TIME)[1]
        bufs = list(self._wave)
        idx = None
        for i in range(len(bufs) - 1, -1, -1):
            if bufs[i][0] <= now:
                idx = i; break
        if idx is None:
            idx = len(bufs) - 1; end = len(bufs[idx][1]) // fsz
        else:
            end = min(len(bufs[idx][1]) // fsz, max(1, (now - bufs[idx][0]) * rate // SEC))
        parts = []
        while need > 0 and idx >= 0:
            data = bufs[idx][1]
            start = max(0, end - need)
            parts.append(data[start * fsz:end * fsz]); need -= end - start
            idx -= 1
            if idx >= 0:
                end = len(bufs[idx][1]) // fsz
        raw = b"".join(reversed(parts))
        if dec > 1:
            raw = b"".join(raw[i:i + fsz] for i in range((len(raw) // fsz - 1) % dec * fsz, len(raw), fsz * dec))
        if code == "3":      # packed 24-bit (24-bit files with leveling off): the top 16 bits of each sample are plenty for a picture
            b = bytearray(len(raw) // 3 * 2); b[0::2] = raw[1::3]; b[1::2] = raw[2::3]
            raw, code, width = bytes(b), "h", 2
        return raw, code, scale, width, ch, rate

    def pcm(self, frames=576):
        """The most recent stereo frames being heard, ready for the MilkDrop engine: ("f" or "h", ctypes array, frame count)."""
        r = self._locate(frames)
        if not r:
            return None
        raw, code, scale, width, ch, _rate = r
        n = len(raw) // (width * ch)
        if n < 16:
            return None
        if ch == 2 and code == "f":
            return "f", (ctypes.c_float * (n * 2)).from_buffer_copy(raw), n
        if ch == 2 and code == "h":
            return "h", (ctypes.c_int16 * (n * 2)).from_buffer_copy(raw), n
        mv = memoryview(raw).cast(code)
        k = 1.0 / scale
        if ch == 2:
            vals = [v * k for v in mv]
        elif ch == 1:
            vals = [v * k for v in mv for _ in (0, 1)]
        else:
            vals = [mv[i * ch + c] * k for i in range(n) for c in (0, 1)]
        return "f", (ctypes.c_float * (n * 2))(*vals), n

    def wave(self, n=256, span=2048):
        """Recent waveform, n mono samples -1..1 ending at the spot now being heard (empty when unavailable)."""
        r = self._locate(span)
        if not r:
            return []
        raw, code, scale, width, ch, _rate = r
        mv = memoryview(raw).cast(code)
        frames = len(mv) // ch
        if frames < 2:
            return []
        step = max(1, frames // n)
        return [mv[i * step * ch] / scale for i in range(min(n, frames // step))]
