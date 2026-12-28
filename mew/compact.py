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


def shown(w, then, late=None, most=300):
    """Call then() once what the window `w` draws next is on the screen: its next frame has been drawn and handed over,
    and the desktop has asked for the one after it, which it does when it has put the first on the screen. Should
    that not come about within `most` milliseconds (a window that is not drawn at all), late() is called instead."""
    st = {"drawn": False, "done": False}
    def fin(f):
        if not st["done"]:
            st["done"] = True
            if f is not None:
                f()
        return False
    clock = w.get_frame_clock() if w.get_realized() else None
    if clock is None:
        w.connect("realize", lambda *_: st["done"] or shown(w, lambda: fin(then), None, most))
        GLib.timeout_add(most, fin, late or then)
        return
    hid = clock.connect("after-paint", lambda *_: st.__setitem__("drawn", True))
    def tick(*_):
        if st["done"] or st["drawn"]:
            clock.disconnect(hid)
            fin(then)
            return False
        return True
    w.add_tick_callback(tick)
    w.queue_draw()                  # (so that there is a frame to wait for)
    GLib.timeout_add(most, fin, late or then)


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
        self._panel = self._veil = None
        self._pin_skip = False          # ... the press that is under way went down on a button: no drag comes of it
        self.drags = []                 # ... what the last few drags did, the latest last (for the log, and for the tests)
        if self.pinned:
            saved = core.settings.get("compact_pin") or [pin.GAP, pin.GAP, 0]
            self._pin = [int(saved[0]), int(saved[1]), int(saved[2])]
            pin.make(self, self._pin[0], self._pin[1], pin.screen_named(core.settings.get("compact_pin_screen")))
            self.add_css_class("pinned")
        # no title bar: the window is moved by dragging it anywhere that is not a button. (What is hidden is whatever the window
        # holds as its title bar afterwards: on a Windows screen set to 125 % or more that is the wrapper uiscale puts around it.)
        self.set_titlebar(Gtk.Box())
        self.get_titlebar().set_visible(False)
        self._ptr = None                # where GTK was last told the pointer is, in the window's own measure (None: not on it)
        self._stale = 0.0               # ... and by how much that has been wrong since, because the window's upper edge moved under it (see _press_check)
        self._stale_at = 0.0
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
        self.next = button("next", tip="Next track (Ctrl+Right)", css="transport", cb=core.next, size=16)
        self.leap = button("leap", tip=widgets.LEAP_TIP, css=("transport", "leap"), cb=app.next_album, size=16)
        tr = Gtk.Box(spacing=6, valign=Gtk.Align.CENTER)
        for w in (self.prev, self.play, self.next, self.leap):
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
        self._body, self._notice_above = body, False
        if self.pinned:
            self.notice.text.set_selectable(False)      # the panel is dragged by its notice as by any other place that is not a button (its hover text still has all of it)
        self.notice.connect("notify::reveal-child", self._notice_side)
        fixed = Gtk.Box(); fixed.append(root); fixed.set_layout_manager(Wide(COVER + 14 + WIDE + 26))
        if self.pinned:
            # Nothing moves a panel but the program it belongs to: dragged anywhere that is not a button, it follows.
            fixed.add_css_class("pin-body"); fixed.set_overflow(Gtk.Overflow.HIDDEN)
            self._panel = fixed                                 # what is seen: this is what the picture shows while it is dragged ...
            self._veil = Gtk.Box(); self._veil.append(fixed)    # ... and what holds it: this is what turns see-through then (see _dragged)
            self.set_child(self._veil)
            d = Gtk.GestureDrag(button=1)
            self._drag_g = d
            d.connect("drag-begin", self._pressed)
            # (When the desktop takes the pointer away in the middle of a drag, GTK ends the drag as if the button had been
            # let go there, "drag-end" included: the panel then goes to where it had been dragged so far.)
            d.connect("drag-update", self._dragged); d.connect("drag-end", self._dropped)
            fixed.add_controller(d)
            # the panel itself went in the middle of one (made anew, or back to the big window): the press that began it is over for GTK too
            self.connect("unmap", lambda *_: (self._drag_off(), self._drag_g.reset()))
            m = Gtk.GestureClick(button=3)
            m.connect("pressed", lambda g, _n, x, y: (g.set_state(Gtk.EventSequenceState.CLAIMED), self._pin_menu(x, y + self._stale)))
            fixed.add_controller(m)
        else:
            self.set_child(Gtk.WindowHandle(child=fixed))
        # where the pointer is, as far as GTK has been told, and a look at each press before it is acted on (see _press_check)
        mo = Gtk.EventControllerMotion(); mo.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        mo.connect("enter", lambda _c, x, y: self._pointer_at(x, y)); mo.connect("motion", lambda _c, x, y: self._pointer_at(x, y))
        mo.connect("leave", lambda *_: self._pointer_at(None, None))
        self.add_controller(mo)
        pr = Gtk.GestureClick(button=1); pr.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        pr.connect("pressed", self._press_check)
        self.add_controller(pr)
        self.set_focus(self.play)
        keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", lambda _c, keyval, _code, state: app.common_key(keyval, state, self))
        self.add_controller(keys)
        self.connect("close-request", self._closing)
        self.connect("notify::visible", lambda *_: self._run())
        if self.find_property("suspended") is not None:         # minimized or fully covered: the clock rests
            self.connect("notify::suspended", lambda *_: self._run())

    def _notice_side(self, *_):
        """A notice is about to come. It opens on the side the window grows to, so that the buttons stay where they are
        under the pointer: above them where the window is held by its lower edge (down on the screen it grows upwards),
        below them everywhere else. (Below them always, a second press on a button would land on the notice.)"""
        if not self.notice.get_reveal_child():
            return
        above = False
        if self.pinned:
            above = not self._pin_upper
        elif place.kind():
            r = self._rect or place.rect(self)
            scr = place.screen_of(r) if r else None
            above = bool(scr) and r[1] + r[3] / 2 > scr[1][1] + scr[1][3] / 2
        if above == self._notice_above:
            return
        self._notice_above = above
        self.notice.get_parent().reorder_child_after(self.notice, None if above else self._body)
        self.notice.set_transition_type(Gtk.RevealerTransitionType.SLIDE_DOWN if above else Gtk.RevealerTransitionType.SLIDE_UP)
        (self.notice.box.add_css_class if above else self.notice.box.remove_css_class)("above")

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
        elif self._ptr is not None:
            self._stale += h - h0                           # its upper edge moved, the pointer did not: see _press_check
            self._stale_at = time.monotonic()
        self._pin_set(r, b, rest=False)
        self._pin[2] = h

    # GTK knows where the pointer is as counted from the window's upper left corner, and it is told when the pointer moves.
    # Down on the screen the compact player is held by its lower edge: when it gets higher or lower (a notice, a track
    # with fewer lines of text) its upper edge moves, and so the pointer, which has not moved, is somewhere else as
    # counted from that corner. Nothing tells GTK so until the mouse really moves (sway does tell it; COSMIC, X11
    # and Windows do not), and until then GTK sends a click to whatever now lies where the pointer used to be
    # counted: a second click on a button, without the mouse moving in between, would miss it. So Mewsic keeps count
    # of how far the upper edge has moved since the pointer was last heard of, and a press that comes while that is
    # not nought goes to the button that really lies under the pointer.
    def _pointer_at(self, x, y):
        if x is None:
            self._ptr, self._stale = None, 0.0
            return
        if self._stale and self._ptr is not None:
            if (x, y) == self._ptr:
                return              # GTK asking itself anew what lies under the pointer, with the place it knew: nothing new about where it is
            was = self._ptr[1]
            # told anew after the change (nearer to where it must be now than to where it was counted), or told well after it
            if abs(y - (was + self._stale)) <= abs(y - was) or time.monotonic() - self._stale_at > 0.15:
                self._stale = 0.0
        self._ptr = (x, y)

    def _control_at(self, x, y):
        """The button or slider at this place of the window, or None."""
        w = self.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and not isinstance(w, (Gtk.Button, Gtk.MenuButton, Gtk.Range, Gtk.Editable)):
            w = w.get_parent()
        return w

    def _press_check(self, g, _n, _x, _y):
        if not self._stale or self._ptr is None:
            return
        ev = g.get_current_event()
        if ev is not None and ev.get_surface() is not self.get_surface():      # a press in a menu that hangs on the window: not this window's
            return
        x, y = self._ptr                                    # where GTK counts the pointer (what a press itself reports differs between desktops)
        real, counted = self._control_at(x, y + self._stale), self._control_at(x, y)
        if real is None and counted is None:
            return                                          # no button either way: the panel's own to deal with (a drag)
        g.set_state(Gtk.EventSequenceState.CLAIMED)         # what lies where the pointer was counted does not get this press ...
        if isinstance(real, (Gtk.Button, Gtk.MenuButton)) and real.get_sensitive():
            GLib.idle_add(lambda: real.activate() and False)        # ... the button that is under the pointer does

    # Dragging it. A program is told where the pointer is only as counted from its own panel's corner, and desktops differ
    # in what that means once the panel moves under a pointer that holds it (counted from where the panel is now, or from
    # where it was taken hold of). So the panel does not move while it is dragged. A see-through sheet over the whole
    # screen comes up, a picture of the panel on it at the same place, and the panel itself turns invisible where it
    # is; the picture follows the pointer, which is exact on every desktop and as smooth as anything GTK draws. On
    # letting go the panel is sent to where the picture is, shown again, and the sheet goes. The sheet takes no clicks
    # and no keys, and exists only for as long as the mouse button is held down.
    #
    # All of that is made ready when the button goes down on the panel, not when the pointer has moved far enough to
    # count as a drag: by then (a tenth of a second later, as hands go) the picture stands, and moves with the first
    # step. Each stage waits until the one before it is on the screen (see `shown`), so at no moment is the panel
    # to be seen twice, or not at all.
    #
    # Two things GTK does decide how the panel is made invisible. A widget at opacity 0 has no picture of itself any
    # more, so the picture on the sheet would be empty; and a window with nothing at all to draw is not drawn again,
    # so what it showed last stays on the screen. (Both together were 2.2.1's mistake: the panel stayed where it was
    # for the whole drag and jumped at the end.) So it is not the panel that turns see-through but the box around it,
    # and not to nothing but to one part in 255, which no eye sees and GTK still draws.
    UNSEEN = 0.004

    def _on_control(self, x, y):
        """Whether this place on the panel belongs to something that is pressed for its own sake: a button, the seek bar."""
        w = self._panel.pick(x, y, Gtk.PickFlags.DEFAULT)
        while w is not None and w is not self._panel:
            if isinstance(w, (Gtk.Button, Gtk.MenuButton, Gtk.Range, Gtk.Editable)):
                return True
            w = w.get_parent()
        return False

    def _pressed(self, g, x, y):
        self._drag_off()
        # a button is pressed, not dragged by: the panel has no part in such a press. (Noted here, not refused to GTK:
        # a press that is refused stays with the gesture as refused, and the next ones on the panel would be too.)
        self._pin_skip = self._on_control(x, y + self._stale)
        if self._pin_skip:
            return
        self._pin_new = d = {"from": (self._pin[0], self._pin[1]), "at": (self._pin[0], self._pin[1]), "moving": False, "ready": False, "clear": False,
                             "t0": time.monotonic(), "reports": 0, "steps": 0, "up": None, "by": ""}
        sheet = d["sheet"] = Gtk.Window(application=self.app, title="Mewsic", can_focus=False, can_target=False)
        sheet.add_css_class("mew-sheet")
        pin.make(sheet, 0, 0, pin.screen_of(self), whole=True)
        pic = d["pic"] = Gtk.Picture(paintable=Gtk.WidgetPaintable.new(self._panel), can_shrink=False, halign=Gtk.Align.END, valign=Gtk.Align.END, can_target=False)
        pic.set_margin_end(d["at"][0]); pic.set_margin_bottom(d["at"][1])
        sheet.set_child(pic)
        def through(*_):
            import cairo
            sf = sheet.get_surface()
            if sf is not None:
                sf.set_input_region(cairo.Region())             # every click goes through it to what lies beneath
        def clear():
            # ... and the panel is gone from the screen: its picture is all there is of it, and can move
            if self._pin_new is d:
                d["clear"] = True
                self._drag_step(d)
        def up(by):
            # its picture is on the screen, exactly over the panel: now the panel can go ...
            if d["ready"] or self._pin_new is not d:
                return
            through()
            d["ready"], d["up"], d["by"] = True, time.monotonic() - d["t0"], by
            self._pin_room = (sheet.get_width(), sheet.get_height())        # the room the desktop's own bars leave on this screen
            self._veil.set_opacity(self.UNSEEN)
            shown(self, clear, clear, most=200)
        sheet.connect("map", through)
        sheet.present()
        shown(sheet, lambda: up("drawn"), lambda: up("time"), most=400)

    def _dragged(self, g, ox, oy):
        d = self._pin_new
        if d is None:
            if self._pin_skip:                              # this press went down on a button
                return
            ok, x, y = g.get_start_point()                  # (a press GTK did not report as the beginning of one)
            if ok:
                self._pressed(g, x, y)
            d = self._pin_new
            if d is None:
                return
        if not d["moving"]:
            if not self.drag_check_threshold(0, 0, int(ox), int(oy)):       # a click with an unsteady hand is not a drag
                return
            g.set_state(Gtk.EventSequenceState.CLAIMED)
            d["moving"], d["t1"] = True, time.monotonic()
        d["offset"] = (ox, oy); d["reports"] += 1
        self._drag_step(d)

    def _drag_step(self, d):
        """The picture goes to where the pointer has taken it (once it is the only one of the two on the screen)."""
        off = d.get("offset")
        if off is None or not d["clear"]:
            return
        sheet = d["sheet"]
        w, h = self._pin_size()
        at = (max(0, min(d["from"][0] - int(round(off[0])), sheet.get_width() - w)), max(0, min(d["from"][1] - int(round(off[1])), sheet.get_height() - h)))
        if at != d["at"]:
            d["at"] = at; d["steps"] += 1
            d["pic"].set_margin_end(at[0]); d["pic"].set_margin_bottom(at[1])

    def _drag_off(self):
        """Whatever a press or a drag had put up goes, without the panel having been let go somewhere (a new press comes, or
        the panel itself went): the panel is where it was, and visible."""
        d, self._pin_new = self._pin_new, None
        if self._veil is not None:
            self._veil.set_opacity(1)
        if d is not None:
            d["sheet"].destroy()

    def _dropped(self, *_):
        d, self._pin_new = self._pin_new, None
        self._pin_skip = False
        if d is None:
            return
        def gone():
            d["sheet"].destroy()                            # ... and the picture goes
        def show():
            if self._pin_new is None and self._veil is not None:
                self._veil.set_opacity(1)                   # ... shows itself under its picture ...
            shown(self, gone, gone, most=300)
        off = d.get("offset")
        if not d["moving"] or off is None:                  # a click, not a drag: nothing moves
            return show() if d["ready"] else self._drag_off_one(d)
        w, h = self._pin_size()
        if d["ready"]:
            d["clear"] = True
            self._drag_step(d)                              # the picture is where it was let go ...
        else:                                               # let go before its picture was up: by the room last seen, or by the screen's size
            right, bottom = d["from"][0] - int(round(off[0])), d["from"][1] - int(round(off[1]))
            room = self._pin_room
            d["at"] = (max(0, min(right, room[0] - w)), max(0, min(bottom, room[1] - h))) if room and room[0] and room[1] else pin.fit(right, bottom, (w, h), pin.screen_of(self))
        self._pin_set(*d["at"])                             # ... the panel goes there, still invisible ...
        self.app.core.settings.set("compact_pin", list(self._pin))
        now = time.monotonic()
        k = {"from": d["from"], "to": tuple(self._pin[:2]), "reports": d["reports"], "steps": d["steps"], "took": now - d["t1"], "held": now - d["t0"], "up": d["up"], "by": d["by"]}
        self.drags = self.drags[-9:] + [k]
        if len(self.drags) <= 3 or not d["ready"] or not d["steps"]:           # (the first few of a run, and any that did not go as it should)
            print(f"compact player: dragged from {k['from'][0]},{k['from'][1]} to {k['to'][0]},{k['to'][1]} (from the right, from the bottom) in {k['took']:.2f} s: "
                  + (f"its picture was up {k['up'] * 1000:.0f} ms after the button went down ({k['by']}) and moved {k['steps']} times for {k['reports']} reports of the pointer" if d["ready"]
                     else f"let go before its picture was up ({k['reports']} reports of the pointer)"), flush=True)
        if d["ready"]:
            shown(self, show, show, most=300)
        else:
            self._drag_off_one(d)

    def _drag_off_one(self, d):
        """This press never had its picture up: the sheet goes at once, the panel was visible all along."""
        d["sheet"].destroy()
        if self._pin_new is None and self._veil is not None:
            self._veil.set_opacity(1)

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
        widgets.Menu(self._panel, rows, x, y, above=True)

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
        if y != old[1] and self._ptr is not None:           # its upper edge moves, the pointer does not: see _press_check
            self._stale += (old[1] - y) / max(1, self.get_scale_factor())
            self._stale_at = time.monotonic()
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
        if getattr(self.b_top, "_shown_on", None) != on:
            set_icon(self.b_top, "pin-on" if on else "pin", 13)     # filled while it holds, an outline while it does not
            self.b_top._shown_on = on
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
