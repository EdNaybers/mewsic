"""The compact player: a small window with the cover, what is playing, the progress, and the buttons to play, pause and
skip, to give a heart and to add the track to a playlist.

It is another look at the same Mewsic, not a second player: the same queue, the same sound engine, the same settings.
While it shows, the big window is hidden, and nothing in that one is drawn or kept up to date (see App.set_compact)."""
import math, time
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
from . import widgets, sleepui, place, pin, plat, uiscale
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
    def __init__(self, app, pinned=False):
        """pinned: not a window but a panel fastened to the screen, on top, at a place it keeps (Wayland desktops: pin.py)."""
        super().__init__(application=app, title="Mewsic", resizable=False)
        self.app, core = app, app.core
        self.add_css_class("mew"); self.add_css_class("compact")
        self.pinned = bool(pinned)
        self._pin = None                # pinned: [from the right edge, from the bottom edge, its height then], in GTK's units
        self._pin_new = None            # ... and while it is dragged: what is known of the drag (see _dragged)
        self._pin_upper = False         # ... it sits in the top half of its screen: a notice then makes it grow downwards
        self._pin_room = None           # ... the room panels may use on its screen, as last seen while it was dragged
        self._pin_tick = 0
        if self.pinned:
            saved = core.settings.get("compact_pin") or [pin.GAP, pin.GAP, 0]
            self._pin = [int(saved[0]), int(saved[1]), int(saved[2])]
            pin.make(self, self._pin[0], self._pin[1], pin.screen_named(core.settings.get("compact_pin_screen")))
            self.add_css_class("pinned")
        # no title bar: the window is moved by dragging it anywhere that is not a button. (What is hidden is whatever the window
        # holds as its title bar afterwards: on a Windows screen set to 125 % or more that is the wrapper uiscale puts around it.)
        self.set_titlebar(Gtk.Box())
        self.get_titlebar().set_visible(False)
        self._timer = 0
        self._drag_until = 0.0
        self._pos_text = None
        self._rect = None               # where it stands when at rest, as far as is known: (x, y, width, height) in the screen's dots (place.py)
        self._rect_at = 0.0             # when that was last looked up, or worked out
        self._watching = False          # its changes of size are being followed (placed)
        self._place_timer = 0           # ... and where it stands is looked up once a second while it shows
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
        self.b_top = button("pin", css=("flat", "round", "corner"), cb=lambda: core.settings.set("compact_top", not core.settings.get("compact_top")), size=13)
        self.b_top.set_visible(place.tops() or pin.can())       # only where the desktop lets a program keep its window on top
        self.b_min = button("minus", tip="Minimize", css=("flat", "round", "corner"), cb=self.minimize, size=13)
        self.b_min.set_visible(not self.pinned)         # a panel cannot be minimized: the desktop has that for windows only
        self.b_full = button("expand", tip="Back to the full window (Ctrl+M)", css=("flat", "round", "corner"), cb=lambda: app.set_compact(False), size=13)
        self.b_close = button("close", tip="Close Mewsic", css=("flat", "round", "corner"), cb=app.shut, size=13)
        for w in (self.title, self.b_top, self.b_min, self.b_full, self.b_close):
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
        if place.kind():                                # (where Mewsic places the window itself, a notice comes and goes in one step:
            self.notice.set_transition_duration(0)      # sliding open, the window would be resized and then moved many times over)
        if plat.WIN:
            self.notice.connect("notify::child-revealed", lambda *_: self.notice.get_child_revealed() or GLib.timeout_add(60, self._lower))
        root.append(self.notice)
        fixed = Gtk.Box(); fixed.append(root); fixed.set_layout_manager(Wide(COVER + 14 + WIDE + 26))
        if self.pinned:
            # Nothing moves a panel but the program it belongs to: dragged anywhere that is not a button, it follows.
            fixed.add_css_class("pin-body"); fixed.set_overflow(Gtk.Overflow.HIDDEN)
            self.set_child(fixed)
            d = Gtk.GestureDrag(button=1)
            d.connect("drag-begin", lambda *_: self._drag_off())
            # (When the desktop takes the pointer away in the middle of a drag, GTK ends the drag as if the button had been
            # let go there, "drag-end" included: the panel then goes to where it had been dragged so far.)
            d.connect("drag-update", self._dragged); d.connect("drag-end", self._dropped)
            fixed.add_controller(d)
            self.connect("unmap", lambda *_: self._drag_off())       # the panel itself went in the middle of one (made anew, or back to the big window)
            m = Gtk.GestureClick(button=3)
            m.connect("pressed", lambda g, _n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED), self._pin_menu(x, y)))
            fixed.add_controller(m)
        else:
            self.set_child(Gtk.WindowHandle(child=fixed))
        self.set_focus(self.play)
        keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, keyval, _code, state: app.common_key(keyval, state, self))
        self.add_controller(keys)
        self.connect("close-request", self._closing)
        self.connect("notify::visible", lambda *_: self._run())
        if self.find_property("suspended") is not None:         # minimized or fully covered: the clock rests
            self.connect("notify::suspended", lambda *_: self._run())

    # ---- pinned to the screen (Wayland desktops: see pin.py)
    def _pin_size(self):
        return self.get_width(), self.get_height()

    def _pin_set(self, right, bottom, rest=True):
        """Go to this distance from the right and the bottom edge of the screen, as far as all of it stays on the screen.
        rest: this is where it is put (and not the step a notice makes it take): which half of the screen it is in is noted."""
        w, h = self._pin_size()
        scr = pin.screen_of(self)
        right, bottom = pin.fit(right, bottom, (w, h), scr)
        if [right, bottom] != self._pin[:2] or h != self._pin[2]:
            self._pin = [right, bottom, h]
            pin.move(self, right, bottom)
        if rest and scr is not None and h:
            self._pin_upper = bottom + h / 2 > scr.get_geometry().height / 2

    def _pin_shown(self):
        """Just shown as a panel. It may be higher or lower than when its place was noted (a notice): up in the top half of
        the screen it is its upper edge that stays where it was."""
        r, b, h0 = self._pin
        w, h = self._pin_size()
        scr = pin.screen_of(self)
        if h0 and h and h != h0 and scr is not None and b + h0 / 2 > scr.get_geometry().height / 2:
            b += h0 - h
        self._pin_set(r, b)
        s = self.get_surface()
        if s is not None and not self._watching:
            self._watching = True
            s.connect("layout", lambda *_: self._pin_resized())
        if scr is not None and scr.get_connector():
            self.app.core.settings.set("compact_pin_screen", scr.get_connector(), save=False)

    def _pin_resized(self):
        """A notice came or went and the panel is higher or lower. It is fastened by its lower edge, so down on the screen it
        grows upwards by itself; up in the top half it is moved in the same step, so that its upper edge stays put."""
        if self._pin is None or self._pin_new is not None or not self.get_mapped():
            return
        r, b, h0 = self._pin
        h = self.get_height()
        if not h or not h0 or h == h0:
            self._pin[2] = h or h0
            return
        if self._pin_upper:
            b += h0 - h
        self._pin_set(r, b, rest=False)
        self._pin[2] = h

    # Dragging it. A program is told where the pointer is only as counted from its own panel's corner, and desktops differ
    # in what that means once the panel moves under a pointer that holds it (counted from where the panel is now, or from
    # where it was taken hold of). So the panel does not move while it is dragged. A see-through sheet over the whole
    # screen comes up, a picture of the panel on it at the same place, and the panel itself turns invisible where it
    # is; the picture follows the pointer, which is exact on every desktop and as smooth as anything GTK draws. On
    # letting go the panel is sent to where the picture is, shown again, and the sheet goes. The sheet takes no clicks
    # and no keys, and exists only for as long as the drag lasts.
    def _dragged(self, g, ox, oy):
        if self._pin_new is None:
            if not self.drag_check_threshold(0, 0, int(ox), int(oy)):       # a click with an unsteady hand is not a drag
                return
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            self._pin_new = d = {"from": (self._pin[0], self._pin[1]), "at": (self._pin[0], self._pin[1]), "ready": False}
            body = self.get_child()
            sheet = d["sheet"] = Gtk.Window(application=self.app, title="Mewsic", can_focus=False, can_target=False)
            sheet.add_css_class("mew-sheet")
            pin.make(sheet, 0, 0, pin.screen_of(self), whole=True)
            pic = d["pic"] = Gtk.Picture(paintable=Gtk.WidgetPaintable.new(body), can_shrink=False, halign=Gtk.Align.END, valign=Gtk.Align.END, can_target=False)
            pic.set_margin_end(d["at"][0]); pic.set_margin_bottom(d["at"][1])
            sheet.set_child(pic)
            def up(*_):
                # its picture is on the screen, exactly over the panel: now the panel can go
                import cairo
                sf = sheet.get_surface()
                if sf is not None:
                    sf.set_input_region(cairo.Region())             # every click goes through it to what lies beneath
                if self._pin_new is d:
                    d["ready"] = True
                    self._pin_room = (sheet.get_width(), sheet.get_height())        # the room the desktop's own bars leave on this screen
                    body.set_opacity(0)
                return False
            sheet.connect("map", lambda *_: GLib.timeout_add(50, up))
            sheet.present()
            self._pin_tick = self.add_tick_callback(self._follow)
        self._pin_new["offset"] = (ox, oy)

    def _follow(self, *_):
        d = self._pin_new
        if not d:
            self._pin_tick = 0
            return False
        off = d.pop("offset", None)
        if off is None or not d["ready"]:
            if off is not None:
                d["offset"] = off
            return True
        sheet = d["sheet"]
        w, h = self._pin_size()
        d["at"] = (max(0, min(d["from"][0] - int(round(off[0])), sheet.get_width() - w)), max(0, min(d["from"][1] - int(round(off[1])), sheet.get_height() - h)))
        d["pic"].set_margin_end(d["at"][0]); d["pic"].set_margin_bottom(d["at"][1])
        return True

    def _drag_off(self):
        """A drag is over without the panel having been let go somewhere (a new one begins, or the panel itself went):
        the panel is where it was, visible, and the sheet with its picture is gone."""
        d, self._pin_new = self._pin_new, None
        if self._pin_tick:
            self.remove_tick_callback(self._pin_tick); self._pin_tick = 0
        if d is None:
            return
        body = self.get_child()
        if body is not None:
            body.set_opacity(1)
        d["sheet"].destroy()

    def _dropped(self, *_):
        d, self._pin_new = self._pin_new, None
        if d is None:
            return
        if self._pin_tick:
            self.remove_tick_callback(self._pin_tick); self._pin_tick = 0
        off = d.pop("offset", None)
        if off is not None:                                 # the last report, if no frame has taken it up yet
            w, h = self._pin_size()
            right, bottom = d["from"][0] - int(round(off[0])), d["from"][1] - int(round(off[1]))
            room = (d["sheet"].get_width(), d["sheet"].get_height()) if d["ready"] else self._pin_room
            if room and room[0] and room[1]:
                d["at"] = (max(0, min(right, room[0] - w)), max(0, min(bottom, room[1] - h)))
            else:                                           # let go before its picture was up, the first time: by the screen's size
                d["at"] = pin.fit(right, bottom, (w, h), pin.screen_of(self))
            if d["ready"]:
                d["pic"].set_margin_end(d["at"][0]); d["pic"].set_margin_bottom(d["at"][1])
        body = self.get_child()
        self._pin_set(*d["at"])                             # the panel goes there, still invisible ...
        self.app.core.settings.set("compact_pin", list(self._pin))
        def show():
            body.set_opacity(1)                             # ... shows itself under its picture ...
            GLib.timeout_add(120, lambda: d["sheet"].destroy() and False)       # ... and the picture goes
            return False
        GLib.timeout_add(120 if d["ready"] else 0, show)

    def pin_home(self):
        """Back down into the right corner."""
        self._pin_set(pin.GAP, pin.GAP)
        self.app.core.settings.set("compact_pin", list(self._pin))

    def pin_next_screen(self):
        all_ = pin.screens()
        now = pin.screen_of(self)
        if len(all_) < 2:
            return
        nxt = all_[(all_.index(now) + 1) % len(all_)] if now in all_ else all_[0]
        pin.to_screen(self, nxt)
        self.app.core.settings.set("compact_pin_screen", nxt.get_connector() or "")
        GLib.timeout_add(300, lambda: self._pin_set(self._pin[0], self._pin[1]) and False)

    def _pin_menu(self, x, y):
        rows = [("Back to the bottom right corner", "compact", self.pin_home)]
        if len(pin.screens()) > 1:
            rows.append(("Move to the next screen", "expand", self.pin_next_screen))
        rows += [None, ("Unpin: an ordinary window again", "pin", lambda: self.app.core.settings.set("compact_top", False))]
        widgets.Menu(self.get_child(), rows, x, y, above=True)

    # ---- its place on the screen (Windows and X11: see place.py)
    def placed(self, at, sz):
        """It has just been shown, with the size `sz` it asked for, at `at` (None: where the desktop chose). From here on it
        keeps its corner of the screen when a notice makes it higher or lower, and stays above other windows if that is wanted."""
        self.sync_top()
        if self.pinned:
            tries = [0]
            def when_up():
                tries[0] += 1
                if self.get_mapped() and self.get_height() > 0:
                    self._pin_shown()
                    return False
                return tries[0] < 40 and self.get_visible()         # (up to four seconds, on a machine that is busy)
            GLib.timeout_add(100, when_up)
        if not place.kind():
            return
        self._rect = (at[0], at[1], sz[0], sz[1]) if at and sz else None
        self._rect_at = time.monotonic()
        s = self.get_surface()
        if s is not None and not self._watching:
            self._watching = True
            s.connect("layout", lambda *_: GLib.idle_add(self._resized))
        if not self._place_timer:
            # Nothing tells a program that its window has been dragged somewhere else. So where it stands is looked up
            # once a second while it shows (one question to the system, no drawing), for the next notice to go by.
            self._place_timer = GLib.timeout_add(1000, self._look)

    def _look(self):
        if not self.get_visible():
            self._place_timer = 0
            return False
        if time.monotonic() - self._rect_at > 0.6:      # not while it is being moved from here, step by step
            r = place.rect(self)
            if r is not None:
                self._rect = r
        return True

    def _resized(self):
        if not self.get_visible():
            return False
        sz = place.size(self)
        if self._rect is None:
            self._rect = place.rect(self)
        old = self._rect
        if old is None or (old[2], old[3]) == tuple(sz):
            return False
        # A notice came or went and the window is higher or lower for it. The corner of the screen it is nearest to stays
        # where it was: down on the right it grows upwards, and does not slide under the taskbar. Worked out from where it
        # stood, not from where it is this instant: some desktops push a window that grows past the screen's edge back
        # themselves, and several steps of one change follow each other faster than the desktop answers.
        x, y = place.held(old, sz)
        self._rect, self._rect_at = (x, y, sz[0], sz[1]), time.monotonic()
        place.put(self, x, y)
        return False

    # Windows: GTK makes a window of a fixed size higher when what is in it needs more room, but not lower again when it
    # needs less. (It takes the height the window has for the height that is wanted, and the lowest height it told
    # Windows of still stands.) Left alone, the compact player would keep an empty strip below its buttons after its
    # first notice. Letting the window be resizable for a moment makes GTK tell Windows the lowest height anew, and
    # fixed again it takes the height of what is in it. Should that ever not do it, the window is made anew.
    def _wants(self):
        """The height the window needs for what is in it now, in the window's own measure. (On a screen set to 125 % or
        more what is in it is laid out at its design size and shown larger by uiscale: the same sum as there.)"""
        c = self.get_child()
        if c is None:
            return 0
        f = uiscale.F
        return math.ceil(c.measure(Gtk.Orientation.VERTICAL, int(self.get_width() / f))[1] * f)

    def _lower(self, step=0):
        if not self.get_visible() or self.notice.get_reveal_child() or self.app.compact is not self:
            return False
        if self.get_height() <= self._wants() + 1:
            self.app.compact_lowered = "by itself" if step == 0 else "after being resizable for a moment"       # (for the tests)
            return False
        if step == 0:
            self.set_resizable(True)
            GLib.timeout_add(80, self._lower, 1)
        elif step == 1:
            self.set_resizable(False)
            GLib.timeout_add(160, self._lower, 2)
        else:
            self.app.compact_lowered = "by being made anew"
            self.app.remake_compact()
        return False

    def sync_top(self):
        on = bool(self.app.core.settings.get("compact_top"))
        widgets.mark_on(self.b_top, on)
        if pin.can():
            self.b_top.set_tooltip_text("Pinned: on top of other windows, at a place it keeps. Drag it where you want it; right-click for more.\nClick to make it an ordinary window again." if on
                                        else "Pin the compact player: on top of other windows, down in the corner or wherever you drag it, and there again next time")
            if on != self.pinned:               # a window cannot become a panel, or a panel a window: it is made anew as the other
                GLib.idle_add(lambda: self.app.remake_compact() and False)
            return
        self.b_top.set_tooltip_text("Stays on top of other windows. Click to let other windows cover it." if on else "Keep the compact player on top of other windows")
        if self.b_top.get_visible() and self.get_visible():
            place.above(self, on)

    def _closing(self, *_):
        if self.pinned:
            # A panel has nothing of the desktop's to close it with: this is the desktop taking it away, as it does when
            # the screen it is on is switched off or unplugged. It is put up again, on a screen that is there (App._repin).
            self.app._repin(400)
            return True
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
