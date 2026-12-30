"""Lately: the last few things Mewsic did, is doing or could not do, behind a paw button in both windows.

Nothing of it takes room in a window. A line is kept until six newer ones have come, or until Mewsic closes.
  - A line with something to press (Undo, Turn it off) keeps it for as long as it can still be done.
  - Work that is under way has one line, which follows along and turns into the result.
  - A dot on the paw: something worth reading that has not been seen, that is a problem, a press that could not do
    anything, or a question. It stays until the list is opened. For anything else the paw only lights up for a moment.
  - A press that could not do anything is also answered in the big window itself, in a line over the foot of the page (Say),
    which goes by itself after eight seconds. The compact player never shows it: it keeps its size and its dot."""
import time
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib, Pango
from . import widgets
from .widgets import label, button, icon, clear, kept_popover, open_popover

KEEP = 6
SAY_FOR = 8                 # seconds
SIGNS = {"ok": "check", "warn": "warn", "busy": "clock"}
TIP = "Lately: the last things Mewsic did, is doing or could not do (Ctrl+L)"


def age(seconds):
    m = int(seconds // 60)
    return "now" if m < 1 else f"{m} min" if m < 60 else f"{m // 60} h"


class Log:
    """The lines, newest first, and who wants to know when they change."""
    def __init__(self):
        self.lines, self.watch = [], []

    def add(self, text, kind="info", actions=(), key="", asks=False, worth=False):
        """Returns True for a line that is new, False for one that only took the place of an earlier one in passing."""
        old = next((e for e in self.lines if key and e["key"] == key and e["live"]), None)
        e = {"text": text, "kind": kind, "actions": list(actions), "key": key, "at": time.monotonic(),
             "live": kind == "busy" or key == "zoom", "asks": asks, "seen": not (asks or worth or kind == "warn")}
        if old is not None and e["live"]:           # still under way: the same line, where it stands
            e["seen"] = old["seen"] and e["seen"]
            self.lines[self.lines.index(old)] = e
        else:
            if old is not None:
                self.lines.remove(old)
            self.lines.insert(0, e)
            self._trim()
        self.changed()
        return old is None or not e["live"]

    def _trim(self):
        """A question that waits for its answer, and work that is under way, are not pushed out by newer lines."""
        i = len(self.lines) - 1
        while len(self.lines) > KEEP and i > 0:
            if not (self.lines[i]["live"] and self.lines[i]["kind"] == "busy") and not (self.lines[i]["asks"] and self.lines[i]["actions"]):
                del self.lines[i]
            i -= 1

    def over(self, key):
        n = len(self.lines)
        self.lines = [e for e in self.lines if not (e["key"] == key and e["live"])]
        if len(self.lines) != n:
            self.changed()

    def under_way(self, key):
        return any(e["key"] == key and e["live"] for e in self.lines)

    def dot(self):
        return any(not e["seen"] for e in self.lines)

    def seen(self):
        if self.dot():
            for e in self.lines:
                e["seen"] = True
            self.changed()

    def changed(self):
        for fn in list(self.watch):
            fn()

    @staticmethod
    def offers(e):
        """What can still be pressed at a line: [(label, what to do)]."""
        out = []
        for name, fn, *still in e["actions"]:
            try:
                if not still or still[0]():
                    out.append((name, fn))
            except Exception as x:
                print("lately:", x)
        return out


class Paw(Gtk.Button):
    """The button, and the list that opens at it."""
    def __init__(self, log, size=16, css=("flat", "round"), wide=470):
        super().__init__()
        self.log, self.wide = log, wide
        for c in css:
            self.add_css_class(c)
        self.add_css_class("paw")
        self.set_child(icon("paw", size))       # (the dot is drawn by the stylesheet: an overlay here would upset the row it stands in)
        self._flash = self._clock = 0
        self.pop = self.box = None
        self.connect("clicked", lambda *_: self.open())
        self._sync()
        log.watch.append(self._changed)
        self.connect("destroy", lambda *_: self._changed in log.watch and log.watch.remove(self._changed))

    def leave(self):
        """Its window goes for good."""
        if self._changed in self.log.watch:
            self.log.watch.remove(self._changed)

    def is_open(self):
        return self.pop is not None and self.pop.get_visible()

    def _changed(self):
        if self.is_open():
            if self.log.dot():
                return self.log.seen()          # read as it comes; that calls here again
            self._fill()
        self._sync()

    def _sync(self):
        on = self.log.dot()
        (self.add_css_class if on else self.remove_css_class)("new")
        self.set_tooltip_text(TIP + ("\nThere is something you have not seen yet." if on else ""))
        widgets.named(self, "Lately" + (", something new to read" if on else ""))

    def flash(self):
        """Lit for a moment: something was done."""
        self.add_css_class("lit")
        if self._flash:
            GLib.source_remove(self._flash)
        def off():
            self._flash = 0
            self.remove_css_class("lit")
            return False
        self._flash = GLib.timeout_add(1000, off)

    def open(self):
        if self.is_open():
            return self.pop.popdown()
        self.pop = kept_popover(self.get_root() or self, "lately", self)
        self.pop.set_position(Gtk.PositionType.BOTTOM)
        self.box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, focusable=True); self.box.add_css_class("lately"); self.box.set_size_request(self.wide, -1)
        self.pop.set_child(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.box, propagate_natural_height=True, max_content_height=440))
        self.log.seen()
        self._fill()
        open_popover(self.pop)
        self.box.grab_focus()                   # (not the first line, whose words would show up selected)
        if not self._clock:                     # the ages, while the list is looked at
            self._clock = GLib.timeout_add_seconds(20, self._tick)

    def _tick(self):
        if not self.is_open():
            self._clock = 0
            return False
        self._ages()
        return True

    def _ages(self):
        now = time.monotonic()
        for l, e in self._age:
            l.set_label("under way" if e["kind"] == "busy" and e["live"] else age(now - e["at"]))

    def _fill(self):
        box = self.box
        clear(box); self._age = []
        top = Gtk.Box(spacing=10)
        h = label("LATELY", css="section-head"); h.set_hexpand(True); h.set_valign(Gtk.Align.CENTER); top.append(h)
        w = label("the last six, until Mewsic closes", css=("dim", "small")); w.set_valign(Gtk.Align.CENTER); top.append(w)
        box.append(top)
        if not self.log.lines:
            l = label("Nothing yet. What Mewsic does, and what it could not do, is noted here.", css="dim", wrap=True)
            l.set_margin_start(10); l.set_margin_top(6); l.set_margin_bottom(10); box.append(l)
        for e in self.log.lines:
            box.append(self._row(e))
        self._ages()

    def _row(self, e):
        r = Gtk.Box(spacing=11); r.add_css_class("lately-row")
        if e["kind"] == "warn":
            r.add_css_class("warn")
        r.append(icon("ask" if e["asks"] else SIGNS.get(e["kind"], "sparkle"), 16))
        t = label(e["text"], wrap=True, selectable=True); t.set_hexpand(True); t.set_max_width_chars(30); t.set_valign(Gtk.Align.CENTER)
        r.append(t)
        for name, fn in self.log.offers(e):
            def go(fn=fn, e=e):
                e["actions"] = []
                fn()
                self.log.changed()
            b = button(text=name, css=("pill", "notice-act"), cb=go); b.set_valign(Gtk.Align.CENTER)
            r.append(b)
        a = label("", css=("dim", "small")); a.set_valign(Gtk.Align.CENTER); r.append(a); self._age.append((a, e))
        return r


class Say(Gtk.Box):
    """The answer to a press that could not do anything: a line over the foot of the page. It lies over what is there, moves
    nothing, and goes by itself, or when it is clicked."""
    def __init__(self):
        super().__init__(valign=Gtk.Align.END, visible=False); self.add_css_class("say")
        self.box = Gtk.Box(spacing=10, hexpand=True); self.box.add_css_class("notice")
        self.img = icon("sparkle", 16)
        self.text = label("", wrap=True); self.text.set_hexpand(True); self.text.set_valign(Gtk.Align.CENTER); self.text.set_lines(3); self.text.set_ellipsize(Pango.EllipsizeMode.END)
        self.box.append(self.img); self.box.append(self.text)
        self.box.append(button("close", tip="Close this line. It stays in Lately, behind the paw.", css=("flat", "round"), cb=self.hide, size=12))
        self.append(self.box)
        g = Gtk.GestureClick(button=1); g.connect("released", lambda *_: self.hide()); self.box.add_controller(g)
        self._timer = 0

    def show(self, text, kind="info"):
        self.text.set_label(text); self.text.set_tooltip_text(text)
        self.img.set_from_icon_name("mew-%s-symbolic" % ("warn" if kind == "warn" else "sparkle"))
        (self.box.add_css_class if kind == "warn" else self.box.remove_css_class)("warn")
        self.set_visible(True)
        if self._timer:
            GLib.source_remove(self._timer)
        self._timer = GLib.timeout_add(SAY_FOR * 1000, self._over)

    def _over(self):
        self._timer = 0
        self.set_visible(False)
        return False

    def hide(self):
        if self._timer:
            GLib.source_remove(self._timer)
        self._over()
