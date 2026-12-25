"""Handles along the window's own edges, so it can be made larger or smaller by dragging on any desktop.

GTK brings such handles too, but it keeps them outside the visible window, in its shadow. Not every desktop passes a click out there
on to the app, and then a window with its own title bar cannot be resized at all. COSMIC's own apps have their handles inside the
window, and so does Mewsic: in the few pixels of margin that run around everything, so they cover no button and no scrollbar.
They are empty widgets. Nothing is drawn but the small grip in the corner, and nothing runs until one is dragged; the desktop does the
rest, exactly as it does for its own windows."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk
from .widgets import icon

E, F, S, C = Gtk.Align.END, Gtk.Align.FILL, Gtk.Align.START, Gdk.SurfaceEdge
SIDE, TOP, CORNER = 9, 5, 26           # pixels: along the sides and the foot, along the top, and the square at each lower corner


class Edge(Gtk.Box):
    """One handle: a strip or a corner that starts a resize when it is pressed."""
    def __init__(self, win, edge, cursor, halign, valign, w, h):
        super().__init__(halign=halign, valign=valign, accessible_role=Gtk.AccessibleRole.PRESENTATION)
        self.win, self.edge = win, edge
        self.set_size_request(w, h)
        self.set_cursor(Gdk.Cursor.new_from_name(cursor, None))
        g = Gtk.GestureClick(button=1)
        g.connect("pressed", self._press)
        self.add_controller(g)

    def _press(self, g, _n, _x, _y):
        ev, surface = g.get_current_event(), self.win.get_surface()
        if ev is None or surface is None:
            return
        at = ev.get_position()                      # in the window surface's own pixels, which is what the desktop wants
        x, y = (at[1], at[2]) if len(at) == 3 else at
        g.set_state(Gtk.EventSequenceState.CLAIMED)
        surface.begin_resize(self.edge, g.get_device(), 1, x, y, ev.get_time())
        g.reset()                                   # the desktop has the mouse from here on; no release will come


class Edges:
    """Puts the handles on a window: `content` and `title` are overlays around the window's content and its title bar. Without `title`
    (a window with the plain title bar GTK makes) the sides start below it, and there is no handle along the top."""
    def __init__(self, win, content, title=None):
        self.win = win
        corner = Edge(win, C.SOUTH_EAST, "nwse-resize", E, E, CORNER, CORNER)
        grip = icon("grip", 12); grip.set_halign(E); grip.set_valign(E); grip.set_hexpand(True); grip.set_vexpand(True)
        grip.set_margin_end(3); grip.set_margin_bottom(3)
        corner.append(grip); corner.add_css_class("grip"); corner.set_tooltip_text("Drag to change the size of the window. Every edge works too.")
        self.grip = corner
        self.all = [(ov, e) for ov, e in [(content, Edge(win, C.WEST, "ew-resize", S, F, SIDE, -1)), (content, Edge(win, C.EAST, "ew-resize", E, F, SIDE, -1)),
                    (content, Edge(win, C.SOUTH, "ns-resize", F, E, -1, SIDE)), (content, Edge(win, C.SOUTH_WEST, "nesw-resize", S, E, CORNER, CORNER)), (content, corner),
                    (title, Edge(win, C.WEST, "ew-resize", S, F, SIDE, -1)), (title, Edge(win, C.EAST, "ew-resize", E, F, SIDE, -1)),
                    (title, Edge(win, C.NORTH, "ns-resize", F, S, -1, TOP)), (title, Edge(win, C.NORTH_WEST, "nwse-resize", S, S, 16, 12)), (title, Edge(win, C.NORTH_EAST, "nesw-resize", E, S, 16, 12))] if ov is not None]
        for ov, e in self.all:
            ov.add_overlay(e)
        for p in ("maximized", "fullscreened"):
            win.connect("notify::" + p, lambda *_: self.sync())
        self.sync()

    def sync(self):
        """A window that fills the screen has no edges to drag."""
        on = not (self.win.is_maximized() or self.win.is_fullscreen())
        for _ov, e in self.all:
            e.set_visible(on)
