"""Windows, on screens set to 125, 150 or 175 %.

GTK draws in whole steps only there: once, twice or three times the size. At 150 % it draws once, and everything comes
out at two thirds of the size it should have. Mewsic makes up the difference itself. What is inside each of its windows
and popovers is laid out at its design size and then shown larger by the missing factor (1.5 at 150 %). GTK draws the
letters, lines and pictures at their final size while it does so; nothing is stretched from a smaller picture.

None of this runs on Linux, or on Windows at 100, 200 or 300 %: there the factor is 1 and setup() changes nothing."""
import math
from gi.repository import Gtk, Gsk

F = 1.0                 # the missing factor. 1.0: GTK draws at the right size by itself


NAME = "mewscaled"      # what the stylesheet would call a wrapper (no rule does: it is there to be told apart)


class Layout(Gtk.LayoutManager):
    """Lays a widget's one child out at its design size and shows it F times as large. The child never knows."""
    __gtype_name__ = "MewScaleLayout"

    def do_get_request_mode(self, widget):
        child = widget.get_first_child()
        return child.get_request_mode() if child is not None else Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, widget, orientation, for_size):
        child = widget.get_first_child()
        if child is None or not child.should_layout():
            return 0, 0, -1, -1
        low, natural, _lb, _nb = child.measure(orientation, -1 if for_size < 0 else int(for_size / F))
        return math.ceil(low * F), math.ceil(natural * F), -1, -1

    def do_allocate(self, widget, width, height, _baseline):
        child = widget.get_first_child()
        if child is not None and child.should_layout():
            child.allocate(max(1, round(width / F)), max(1, round(height / F)), -1, Gsk.Transform.new().scale(F, F))


def is_wrapper(widget):
    return isinstance(widget, Gtk.Box) and widget.get_css_name() == NAME


def wrap(child):
    """The child inside a wrapper that shows it larger. The wrapper is one of GTK's own boxes with the layout above: GTK
    itself then lets go of the child when the wrapper goes, whenever that is."""
    if F == 1.0 or child is None or is_wrapper(child):
        return child
    box = Gtk.Box(css_name=NAME)
    box.set_layout_manager(Layout())
    box.append(child)
    return box


def unwrap(widget):
    return widget.get_first_child() if widget is not None and is_wrapper(widget) else widget


def sharp(widget):
    """How many picture dots one design pixel of this widget covers: GTK's own scale times Mewsic's."""
    return widget.get_scale_factor() * F


def css():
    """Rules for the few things that are not inside one of Mewsic's own windows or popovers: tooltips, and the lists that
    drop down from a choice. Their letters and their room are made larger in the stylesheet instead."""
    if F == 1.0:
        return ""
    p = lambda n: f"{n * F:.2f}px"
    return (f"tooltip label {{ font-size: {p(12)}; }} tooltip, tooltip.background {{ border-radius: {p(10)}; padding: {p(6)} {p(10)}; }}\n"
            f"dropdown popover {{ font-size: {p(14)}; }}\n"
            f"dropdown popover contents, popover.mew-pop > contents, popover > contents {{ border-radius: {p(16)}; padding: {p(6)}; }}\n"
            f"dropdown popover listview > row {{ border-radius: {p(10)}; padding: {p(4)} {p(10)}; }}\n"
            f"dropdown popover listview > row image {{ margin-left: {p(8)}; -gtk-icon-size: {p(16)}; }}\n"
            f"dropdown popover scrollbar slider {{ min-width: {p(6)}; min-height: {p(6)}; border-width: {p(3)}; }}\n"
            f"dropdown popover scrollbar.vertical slider {{ min-height: {p(30)}; }}\n")


def setup():
    """Find the factor, once, when the first window is about to be built. Returns it."""
    global F
    import os
    from . import plat
    if getattr(setup, "done", False):
        return F
    setup.done = True
    try:
        if os.environ.get("MEWSIC_UI_SCALE"):                 # for trying this out, on any system
            f = float(os.environ["MEWSIC_UI_SCALE"])
        elif plat.WIN:
            # GTK's own account of it: the dots per inch Windows states, divided by the whole step GTK draws at
            f = Gtk.Settings.get_default().get_property("gtk-xft-dpi") / 1024 / 96
        else:
            return F
    except Exception as e:
        print("screen scaling:", e)
        return F
    if not 1.05 <= f <= 1.95:
        return F
    F = round(f * 20) / 20              # 1.25, 1.5, 1.75 (and whatever else Windows is set to, in steps of 5 %)
    _install()
    print(f"screen scaling: Windows asks for {F:g} times the size GTK draws at; Mewsic makes up the difference")
    return F


def _install():
    """From here on, whatever is put into a window or a popover is wrapped, and the sizes windows are asked to open at
    are meant at design size."""
    def patch_child(cls):
        set_child, get_child = cls.set_child, cls.get_child
        cls.set_child = lambda self, child: set_child(self, wrap(child))
        cls.get_child = lambda self: unwrap(get_child(self))
    patch_child(Gtk.Window)
    patch_child(Gtk.Popover)
    set_titlebar = Gtk.Window.set_titlebar
    Gtk.Window.set_titlebar = lambda self, bar: set_titlebar(self, wrap(bar))
    set_default_size = Gtk.Window.set_default_size
    Gtk.Window.set_default_size = lambda self, w, h: set_default_size(self, round(w * F) if w > 0 else w, round(h * F) if h > 0 else h)
    _install.device_size = set_default_size

    def patch_init(cls, window):
        init = cls.__init__

        def scaled_init(self, *a, **k):
            if k.get("child") is not None:
                k["child"] = wrap(k["child"])
            if window:
                if k.get("titlebar") is not None:
                    k["titlebar"] = wrap(k["titlebar"])
                for key in ("default_width", "default_height"):
                    if isinstance(k.get(key), (int, float)) and k[key] > 0:
                        k[key] = round(k[key] * F)
            init(self, *a, **k)
            if window and k.get("titlebar") is None and k.get("decorated", True):
                # GTK draws the bar with the title and the X itself on Windows, at its own size. One put there by hand is
                # shown larger like everything else. (The main window replaces it with its own.)
                try:
                    self.set_titlebar(Gtk.HeaderBar())
                except Exception as e:
                    print("title bar:", e)
        cls.__init__ = scaled_init
    patch_init(Gtk.Window, True)
    patch_init(Gtk.Popover, False)


def open_at(window, width, height):
    """Give a window the size it had on screen last time (in the screen's own dots, not at design size)."""
    fn = getattr(_install, "device_size", None)
    (fn or Gtk.Window.set_default_size)(window, width, height)


def fit(width, height, window=None):
    """The size a window opens at (at design size), made smaller where its screen has less room than that: a laptop at
    1920 x 1080 set to 150 % has the room of 1280 x 672. `window`: the one it belongs to, which tells the screen."""
    from . import plat
    room = plat.work_area(window, framed=True)
    if not room:
        return width, height
    return max(320, min(width, int(room[0] / F))), max(300, min(height, int(room[1] / F)))
