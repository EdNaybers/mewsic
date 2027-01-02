"""The tone controls on screen (what they do to the sound: tone.py)."""
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, GLib, Graphene
from .tone import BANDS, MOST, PRESETS, there, bands, boost
from .widgets import label, button, mark_on, named, wrap_row, wheel_passes

STEP = 0.5              # dB: a click, a notch of the wheel, an arrow key, and what a drawn slider comes to rest on
SLIP = 4                # pixels a hand may move and still have clicked


def half(x):
    return round(x / STEP) * STEP


class Band(Gtk.Box):
    """One band: what it adds, its slider, and where in the sound it lies. The whole column takes the mouse, and the slider does
    what the hand does. Drawn, it goes exactly as far as the hand goes, from wherever it was taken. A click above or below it is
    half a decibel, and so is a notch of the wheel.
    Why not GTK's own way with a slider: it jumps to where it is clicked, hardly follows any more once it was held for a moment
    (its way to fine steps: measured, 1.4 dB where the hand went 8), and a notch of the wheel is 5 dB. That is made for long
    ones, and this one holds 24 dB in the height of a thumb."""
    def __init__(self, hz, moved):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.add_css_class("band")
        self.moved = moved
        self.says = label("0", css=("dim", "small"), xalign=0.5)
        sc = self.sc = named(Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -MOST, MOST, STEP), f"{hz} hertz")
        sc.set_inverted(True); sc.set_draw_value(False); sc.set_size_request(-1, 132); sc.set_halign(Gtk.Align.CENTER)
        sc.connect("value-changed", self._changed)
        wheel_passes(sc)
        for w in (self.says, sc, label(hz, css=("dim", "small"), xalign=0.5)):
            self.append(w)
        d = Gtk.GestureDrag(button=1, propagation_phase=Gtk.PropagationPhase.CAPTURE)        # (before GTK's slider sees any of it)
        d.connect("drag-begin", self._take); d.connect("drag-update", self._draw); d.connect("drag-end", self._let_go); d.connect("cancel", lambda *_: self._rest())
        self.add_controller(d)
        F = Gtk.EventControllerScrollFlags          # (physical, in newer GTKs: up is up with "natural scrolling" as well)
        w = Gtk.EventControllerScroll(flags=F.VERTICAL | F.DISCRETE | getattr(F, "PHYSICAL_DIRECTION", F.NONE))
        w.connect("scroll", self._wheel); self.add_controller(w)

    @property
    def value(self):
        return half(self.sc.get_value())

    def _changed(self, _sc):
        self.says.set_label(f"{self.value:+g}" if self.value else "0")
        self.moved(self)

    def _handle(self):
        """The slider's upper and lower edge, in this column."""
        ok, p = self.sc.compute_point(self, Graphene.Point().init(0, 0))
        a, b = self.sc.get_slider_range()
        return p.y + a, p.y + b

    def _take(self, g, _x, y):
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        a, b = self._handle()
        self._side = 1 if y < a else -1 if y > b else 0         # clicked above it, below it, or the slider itself taken
        self._was, self._from = self.sc.get_value(), None
        self._px = (self.sc.get_range_rect().height - 4) / (2 * MOST)       # pixels to a decibel (4: the slider's size less its margins, see style.css)

    def _draw(self, _g, _dx, dy):
        if self._from is None:
            if abs(dy) < (SLIP if self._side else 1):
                return
            self._from = dy if self._side else 0        # taken beside the slider: it sets out from where it is, without a jump
            self.add_css_class("held")
        self.sc.set_value(self._was - (dy - self._from) / self._px)

    def _let_go(self, _g, _dx, _dy):
        if self._from is None:
            self.sc.set_value(self.value + STEP * self._side)
        self._rest()

    def _rest(self):
        self.remove_css_class("held")
        self.sc.set_value(self.value)

    def _wheel(self, _c, _dx, dy):
        around = self.get_ancestor(Gtk.ScrolledWindow)
        v = around.get_vadjustment() if around is not None else None
        if not dy or (v is not None and v.get_upper() > v.get_page_size() + 1):
            return False                # there is something to scroll around it (Settings, a low window): then that is what the wheel does
        self.sc.set_value(self.value - STEP * (1 if dy > 0 else -1))
        return True


class ToneBox(Gtk.Box):
    """The switch, the ready-made settings and the ten sliders. In the list of the player's sound button and in Settings."""
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.app, self.s = app, app.core.settings
        self.add_css_class("tone")
        top = Gtk.Box(spacing=10)
        h = label("Tone", css="h2"); h.set_hexpand(True); top.append(h)
        self.sw = named(Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(self.s.get("tone_on"))), "Tone controls")
        self.sw.connect("notify::active", lambda w, _p: self.s.set("tone_on", w.get_active()) or self._say())
        top.append(self.sw); self.append(top)
        if not there():
            self.sw.set_sensitive(False)
            self.append(label("The sound system's equalizer is not installed (GStreamer's \"good\" plugins).", css=("dim", "small"), wrap=True))
        row = wrap_row(6); self.picks = {}
        for name, b, tip in PRESETS:
            w = button(text=name, tip=tip, css="when", cb=lambda b=b: self.put(b)); self.picks[b] = w; row.append(w)
        self.append(row)
        cols = Gtk.Box(spacing=2, homogeneous=True)
        self.bands = [Band(hz, self._moved) for hz in BANDS]
        for b in self.bands:
            cols.append(b)
        self.append(cols)
        # (two-lines: whatever it says, it takes the same room, or the sliders would move away under the hand that draws them)
        self.note = label("", css=("dim", "small", "two-lines"), wrap=True); self.note.set_yalign(0); self.note.set_max_width_chars(44); self.append(self.note)
        self._busy, self._touched, self._soon, self._later = False, set(), 0, 0
        self.connect("map", lambda *_: self.load())     # (they may have been moved at the other place meanwhile)
        self.load()

    def _place(self, b):
        self._busy = True
        for band, x in zip(self.bands, b):
            band.sc.set_value(x)
        self._busy = False

    def load(self):
        self._place(bands(self.s))
        self.sw.set_active(bool(self.s.get("tone_on")))
        self._say()

    def put(self, b):
        """A ready-made setting. It also switches the tone controls on: whoever picks one wants to hear it."""
        self._place(b)
        self.s.set("tone_bands", [float(x) for x in b])
        if there() and any(b):
            self.sw.set_active(True)
        self._say()

    def _moved(self, band):
        """The slider itself follows the hand at once. What it does to the sound follows a moment behind it, a dozen times a second
        at most and always with what the sliders say by then: for a long piece each such change is work that the hand would feel."""
        if not self._busy:
            self._touched.add(band)
            self._soon = self._soon or GLib.timeout_add(80, self._tell)

    def _tell(self):
        self._soon = 0
        b = bands(self.s)
        for i, band in enumerate(self.bands):
            if band in self._touched:
                b[i] = band.value
        self._touched.clear()
        self.s.set("tone_bands", b, save=False)
        if self._later:
            GLib.source_remove(self._later)
        self._later = GLib.timeout_add(500, self._keep)      # written down once the sliders rest
        self._say()
        return False

    def _keep(self):
        self._later = 0
        self.s.save()
        return False

    def _say(self):
        b = bands(self.s)
        for k, w in self.picks.items():
            mark_on(w, [float(x) for x in k] == b)
        up = boost(b)
        self.note.set_label("Off: the equalizer is taken out of the path of the sound altogether." if not self.s.get("tone_on") else
                            f"So that nothing distorts, a track whose loudest moments leave less than {up:.0f} dB of room plays that much quieter." if up >= 0.5 else
                            "Only cuts, or nothing: no track gets quieter for it as a whole.")
