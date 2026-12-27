"""The compact player: a small window with the cover, what is playing, the progress, and the buttons to play, pause and
skip, to give a heart and to add the track to a playlist.

It is another look at the same Mewsic, not a second player: the same queue, the same sound engine, the same settings.
While it shows, the big window is hidden, and nothing in that one is drawn or kept up to date (see App.set_compact)."""
import time
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
from . import widgets, sleepui
from .widgets import label, button, set_icon, set_heart, Cover, NoticeBar, bind_album_cover_sized, unbind_cover, fmt_time

WIDE, COVER = 322, 112          # the column beside the cover, and the cover, in pixels


class Wide(Gtk.LayoutManager):
    """One child at exactly this width, and as high as it needs to be at that width. The window is as large as what is in
    it, so without this a long title, or a long notice, would make it wider."""
    __gtype_name__ = "MewWideLayout"

    def __init__(self, width):
        super().__init__()
        self.width = width

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, w, orientation, _for_size):
        c = w.get_first_child()
        if c is None or not c.should_layout():
            return 0, 0, -1, -1
        if orientation == Gtk.Orientation.HORIZONTAL:
            return self.width, self.width, -1, -1
        low, nat = c.measure(Gtk.Orientation.VERTICAL, self.width)[:2]
        return low, nat, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        c = w.get_first_child()
        if c is not None and c.should_layout():
            c.allocate(width, height, -1, None)


class CompactWindow(Gtk.Window):
    def __init__(self, app):
        super().__init__(application=app, title="Mewsic", resizable=False)
        self.app, core = app, app.core
        self.add_css_class("mew"); self.add_css_class("compact")
        # no title bar: the window is moved by dragging it anywhere that is not a button. (What is hidden is whatever the window
        # holds as its title bar afterwards: on a Windows screen set to 125 % or more that is the wrapper uiscale puts around it.)
        self.set_titlebar(Gtk.Box())
        self.get_titlebar().set_visible(False)
        self._timer = 0
        self._drag_until = 0.0
        self._pos_text = None
        body = Gtk.Box(spacing=14); body.add_css_class("compact-body")
        self.cover = Cover(COVER, area=None)
        self.cover.set_tooltip_text("Double-click for the full window")
        g = Gtk.GestureClick(button=1)
        g.connect("pressed", lambda g, n, *_: n == 2 and (g.set_state(Gtk.EventSequenceState.CLAIMED), app.set_compact(False)))
        self.cover.add_controller(g)
        body.append(self.cover)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0, valign=Gtk.Align.CENTER)
        top = Gtk.Box(spacing=2)
        self.title = label("Nothing playing", css="title"); self.title.set_hexpand(True); self.title.set_max_width_chars(1)
        self.b_min = button("minus", tip="Minimize", css=("flat", "round", "corner"), cb=self.minimize, size=13)
        self.b_full = button("expand", tip="Back to the full window (Ctrl+M)", css=("flat", "round", "corner"), cb=lambda: app.set_compact(False), size=13)
        self.b_close = button("close", tip="Close Mewsic", css=("flat", "round", "corner"), cb=app.shut, size=13)
        for w in (self.title, self.b_min, self.b_full, self.b_close):
            w.set_valign(Gtk.Align.CENTER); top.append(w)
        self.artist = label("Press Play for random albums", css="artist"); self.artist.set_max_width_chars(1)
        self.album = label("or pick an album in the full window", css=("dim", "small")); self.album.set_max_width_chars(1)
        col.append(top); col.append(self.artist); col.append(self.album)
        # the heart and the way into a playlist on one side, the sleep timer on the other, playing in the middle
        ctl = Gtk.CenterBox(); ctl.set_margin_top(3)
        self.heart = button("heart", css=("flat", "round", "heart"), cb=self._love); self.heart.set_sensitive(False); set_heart(self.heart, False)
        self.addb = widgets.add_button(lambda b: core.current() and app.add_track_menu(b, core.current()["t"]))
        pair = Gtk.Box(valign=Gtk.Align.CENTER); pair.append(self.heart); pair.append(self.addb)
        self.prev = button("prev", tip="Previous track (or back to the start of this one)", css="transport", cb=core.prev, size=16)
        self.play = button("play", tip="Play (Space)", css="play-main", cb=core.toggle, size=18)
        self.next = button("next", tip="Next track", css="transport", cb=core.next, size=16)
        tr = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        for w in (self.prev, self.play, self.next):
            w.set_valign(Gtk.Align.CENTER); tr.append(w)
        self.sleep = sleepui.make_button(app, below=True); self.sleep.set_valign(Gtk.Align.CENTER)
        ctl.set_start_widget(pair); ctl.set_center_widget(tr); ctl.set_end_widget(self.sleep)
        col.append(ctl)
        sk = Gtk.Box(spacing=6)
        self.pos = label("0:00", css="timelabel", xalign=1.0); self.dur = label("0:00", css="timelabel")
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.seek.set_draw_value(False); self.seek.set_hexpand(True); self.seek.set_tooltip_text("Drag or click to jump within the track")
        widgets.named(self.seek, "Position in the track")
        self.seek.connect("change-value", self._on_seek)
        sk.append(self.pos); sk.append(self.seek); sk.append(self.dur)
        col.append(sk)
        body.append(widgets.flex(col, WIDE, WIDE))
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        root.append(body)
        self.notice = NoticeBar()                       # what just happened, as in the full window: it stays until replaced or dismissed
        self.notice.text.set_lines(5)                   # ... in a window this narrow on up to five lines, so that the sleep timer's longest one is not cut off
        root.append(self.notice)
        fixed = Gtk.Box(); fixed.append(root); fixed.set_layout_manager(Wide(COVER + 14 + WIDE + 26))
        self.set_child(Gtk.WindowHandle(child=fixed))
        self.set_focus(self.play)
        keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, keyval, _code, state: app.common_key(keyval, state, self))
        self.add_controller(keys)
        self.connect("close-request", self._closing)
        self.connect("notify::visible", lambda *_: self._run())
        if self.find_property("suspended") is not None:         # minimized or fully covered: the clock rests
            self.connect("notify::suspended", lambda *_: self._run())

    def _closing(self, *_):
        GLib.idle_add(lambda: self.app.shut() and False)        # Mewsic closes as a whole, and saves what it has to on the way
        return True

    def _love(self):
        it = self.app.core.current()
        if it:
            self.app.core.set_loved("track", it["t"]["id"], not it["t"].get("loved"))

    def sync_heart(self):
        it = self.app.core.current()
        self.heart.set_sensitive(bool(it) and not it["t"].get("outside"))
        set_heart(self.heart, bool(it and it["t"].get("loved")))
        widgets.allow_add(self.addb, it["t"] if it else None)

    def sync_sleep(self):
        sleepui.sync(self.sleep, self.app.core)

    def _on_seek(self, _s, _scroll, value):
        self._drag_until = time.monotonic() + 0.6
        self.app.core.player.seek(value)
        self.pos.set_label(fmt_time(value)); self._pos_text = None
        return False

    def set_track(self, it):
        self.sync_heart()
        if not it:
            # (two short lines: one long one would be cut off in a window this small)
            self.title.set_label("Nothing playing"); self.artist.set_label("Press Play for random albums"); self.album.set_label("or pick an album in the full window")
            self.artist.set_visible(True); self.album.set_visible(True)
            unbind_cover(self.cover); self.cover.set_texture(self.app.art.placeholder("mewsic"))
            self.seek.set_range(0, 1); self.seek.set_value(0); self.pos.set_label("0:00"); self.dur.set_label("0:00"); self._pos_text = None
            self.title.set_tooltip_text(None)
            widgets.named(self, "Mewsic, compact player: nothing playing")
            return
        t = it["t"]
        self.title.set_label(t.get("title") or ""); self.artist.set_label(t.get("artist") or ""); self.album.set_label(t.get("album") or "")
        self.artist.set_visible(bool(t.get("artist"))); self.album.set_visible(bool(t.get("album")))
        self.title.set_tooltip_text("\n".join(x for x in (t.get("title"), t.get("artist"), t.get("album")) if x))
        d = t.get("duration") or 1
        self.seek.set_range(0, d); self.dur.set_label(fmt_time(d))
        a = self.app.album_row(t.get("album_id"))
        if a:
            bind_album_cover_sized(self.cover, self.app.art, a)
        else:
            unbind_cover(self.cover); self.cover.set_texture(self.app.art.placeholder(t.get("title") or "?"))
        self.rest()
        self._tick()

    def set_state(self, st):
        set_icon(self.play, "pause" if st == "playing" else "play", 18)
        self.play.set_tooltip_text("Pause (Space)" if st == "playing" else "Play (Space)")
        self._run()
        self._tick()

    def rest(self):
        """Nothing plays: show the place Play will go on from."""
        core = self.app.core
        if core.player.state == "stopped" and core.current() is not None:
            pos = max(0.0, float(core.resume_pos or 0.0))
            self.seek.set_value(pos); self.pos.set_label(fmt_time(pos)); self._pos_text = None

    def _watched(self):
        return self.get_visible() and not (hasattr(self, "is_suspended") and self.is_suspended())

    def _run(self):
        """The clock that moves the progress runs only while music plays and the window can be seen."""
        want = self._watched() and self.app.core.player.state == "playing"
        if want and not self._timer:
            self._timer = GLib.timeout_add(500, self._tick, True)
        elif not want and self._timer:
            GLib.source_remove(self._timer); self._timer = 0

    def _tick(self, timed=False):
        p = self.app.core.player
        if timed and (p.state != "playing" or not self._watched()):
            self._timer = 0
            return False
        if p.state in ("playing", "paused") and time.monotonic() > self._drag_until:
            d = p.duration()
            if d > 0 and abs(self.seek.get_adjustment().get_upper() - d) > 0.05:
                self.seek.set_range(0, d); self.dur.set_label(fmt_time(d))
            pos = min(p.position(), d) if d > 0 else p.position()
            text = fmt_time(pos)
            if text != self._pos_text:              # once a second: the slider moves with the number
                self._pos_text = text; self.pos.set_label(text); self.seek.set_value(pos)
        if timed and self.sleep.has_css_class("on"):
            self.sync_sleep()
        return True
