"""The tone controls on screen (what they do to the sound: tone.py)."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
from .tone import BANDS, MOST, PRESETS, there, bands, boost
from .widgets import label, button, mark_on, named, wrap_row


class ToneBox(Gtk.Box):
    """The switch, the ready-made settings and the ten sliders. In the player's leveling pop-up and in Settings."""
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.app, self.s = app, app.core.settings
        self.add_css_class("tone")
        top = Gtk.Box(spacing=10)
        h = label("Tone", css="h2"); h.set_hexpand(True); top.append(h)
        self.sw = named(Gtk.Switch(valign=Gtk.Align.CENTER, active=bool(self.s.get("tone_on"))), "Tone controls")
        self.sw.connect("notify::active", lambda w, _p: self.s.set("tone_on", w.get_active()))
        top.append(self.sw); self.append(top)
        if not there():
            self.sw.set_sensitive(False)
            self.append(label("The sound system's equalizer is not installed (GStreamer's \"good\" plugins).", css=("dim", "small"), wrap=True))
        row = wrap_row(6); self.picks = {}
        for name, b, tip in PRESETS:
            w = button(text=name, tip=tip, css="when", cb=lambda b=b: self.put(b)); self.picks[b] = w; row.append(w)
        self.append(row)
        cols = Gtk.Box(spacing=2, homogeneous=True); self.sliders = []
        for i, hz in enumerate(BANDS):
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            v = label("0", css=("dim", "small"), xalign=0.5)
            sc = Gtk.Scale.new_with_range(Gtk.Orientation.VERTICAL, -MOST, MOST, 0.5)
            sc.set_inverted(True); sc.set_draw_value(False); sc.set_size_request(-1, 132); sc.add_mark(0, Gtk.PositionType.RIGHT, None); sc.set_halign(Gtk.Align.CENTER)
            named(sc, f"{hz} hertz")
            sc.connect("value-changed", lambda _s, i=i: self._moved(i))
            c.append(v); c.append(sc); c.append(label(hz, css=("dim", "small"), xalign=0.5))
            self.sliders.append((sc, v)); cols.append(c)
        self.append(cols)
        self.note = label("", css=("dim", "small"), wrap=True); self.note.set_max_width_chars(44); self.append(self.note)
        self._busy, self._later = False, 0
        self.load()

    def load(self):
        self._busy = True
        for (sc, _v), x in zip(self.sliders, bands(self.s)):
            sc.set_value(x)
        self.sw.set_active(bool(self.s.get("tone_on")))
        self._busy = False
        self._say()

    def put(self, b):
        """A ready-made setting. It also switches the tone controls on: whoever picks one wants to hear it."""
        self._busy = True
        for (sc, _v), x in zip(self.sliders, b):
            sc.set_value(x)
        self._busy = False
        self.s.set("tone_bands", [float(x) for x in b])
        if there() and any(b):
            self.sw.set_active(True)
        self._say()

    def _moved(self, _i):
        if self._busy:
            return
        self.s.set("tone_bands", [round(sc.get_value() * 2) / 2 for sc, _v in self.sliders], save=False)
        if self._later:
            GLib.source_remove(self._later)
        self._later = GLib.timeout_add(500, self._keep)      # written down once the slider rests
        self._say()

    def _keep(self):
        self._later = 0
        self.s.save()
        return False

    def _say(self):
        b = bands(self.s)
        for (_sc, v), x in zip(self.sliders, b):
            v.set_label(f"{x:+g}" if x else "0")
        for k, w in self.picks.items():
            mark_on(w, [float(x) for x in k] == b)
        up = boost(b)
        self.note.set_label("Off: the equalizer is taken out of the path of the sound altogether." if not self.s.get("tone_on") else
                            f"So that nothing distorts, a track whose loudest moments leave less than {up:.0f} dB of room plays that much quieter." if up >= 0.5 else
                            "Only cuts, or nothing: no track gets quieter for it as a whole.")
