"""Where Mewsic's windows stand on the screen: reading it, setting it, and keeping a window above the others.

Windows, and Linux desktops that run on X11, leave this to the program. A Wayland desktop does not: only the desktop knows
where a window is there, and only it can move one or keep it on top. There kind() is None, every question here is answered
with "cannot be told", and Mewsic's windows stay where the desktop puts them (see pin.py for what the compact player does
about that).

Every place is in the screen's own dots, counted from the top left corner of the whole desktop, and means the part of a
window that can be seen: GTK's windows carry an unseen margin around that for their shadow, which is left out here."""
import os
from . import plat

_kind = False           # False: not asked yet
_x = None               # the X11 connection of this module (its own, beside GTK's)
_hop = {}               # id(window) -> (dx, dy): how far a desktop sets this window off from where it was asked to be (its frame)
_want = {}              # id(window) -> (x, y): where it was last asked to be


def kind():
    """"win", "x11", or None on a desktop that keeps the placing of windows to itself."""
    global _kind, _x
    if _kind is False:
        _kind = None
        if os.environ.get("MEWSIC_NO_PLACE"):           # for trying out how Mewsic behaves where none of this can be done
            pass
        elif plat.WIN:
            _kind = "win"
        else:
            try:
                from gi.repository import Gdk
                d = Gdk.Display.get_default()
                if d is not None and "X11" in type(d).__name__:
                    _x = _X(d.get_name())
                    _kind = "x11"
            except Exception as e:
                print("window places:", e)
    return _kind


# ------------------------------------------------------------ X11
class _X:
    """The few X11 requests needed, on a connection of their own. Through xcb and not Xlib: an Xlib error handler is one for
    the whole program, GTK's included, while xcb hands a failed request back to whoever made it (a window that is just
    being closed is the usual one), where it is dropped."""

    def __init__(self, name):
        import ctypes
        from ctypes import c_void_p, c_char_p, c_int, c_uint, c_uint8, c_uint16, c_uint32, c_int16, POINTER, Structure
        L = ctypes.CDLL("libxcb.so.1")
        self.free = ctypes.CDLL(None).free
        self.free.argtypes = [c_void_p]

        class Cookie(Structure):
            _fields_ = [("sequence", c_uint)]

        class ScreenIter(Structure):
            _fields_ = [("data", c_void_p), ("rem", c_int), ("index", c_int)]

        class Moved(Structure):         # the answer to xcb_translate_coordinates
            _fields_ = [("response_type", c_uint8), ("same_screen", c_uint8), ("sequence", c_uint16), ("length", c_uint32),
                        ("child", c_uint32), ("x", c_int16), ("y", c_int16)]

        class Atom(Structure):          # the answer to xcb_intern_atom
            _fields_ = [("response_type", c_uint8), ("pad", c_uint8), ("sequence", c_uint16), ("length", c_uint32), ("atom", c_uint32)]

        class Prop(Structure):          # the head of the answer to xcb_get_property
            _fields_ = [("response_type", c_uint8), ("format", c_uint8), ("sequence", c_uint16), ("length", c_uint32),
                        ("type", c_uint32), ("bytes_after", c_uint32), ("value_len", c_uint32)]
        self.Moved, self.Atom, self.Prop = Moved, Atom, Prop
        L.xcb_connect.restype = c_void_p; L.xcb_connect.argtypes = [c_char_p, POINTER(c_int)]
        L.xcb_connection_has_error.argtypes = [c_void_p]
        L.xcb_get_setup.restype = c_void_p; L.xcb_get_setup.argtypes = [c_void_p]
        L.xcb_setup_roots_iterator.restype = ScreenIter; L.xcb_setup_roots_iterator.argtypes = [c_void_p]
        L.xcb_flush.argtypes = [c_void_p]
        L.xcb_poll_for_event.restype = c_void_p; L.xcb_poll_for_event.argtypes = [c_void_p]
        L.xcb_translate_coordinates.restype = Cookie; L.xcb_translate_coordinates.argtypes = [c_void_p, c_uint32, c_uint32, c_int16, c_int16]
        L.xcb_translate_coordinates_reply.restype = POINTER(Moved); L.xcb_translate_coordinates_reply.argtypes = [c_void_p, Cookie, c_void_p]
        L.xcb_configure_window.restype = Cookie; L.xcb_configure_window.argtypes = [c_void_p, c_uint32, c_uint16, c_void_p]
        L.xcb_intern_atom.restype = Cookie; L.xcb_intern_atom.argtypes = [c_void_p, c_uint8, c_uint16, c_char_p]
        L.xcb_intern_atom_reply.restype = POINTER(Atom); L.xcb_intern_atom_reply.argtypes = [c_void_p, Cookie, c_void_p]
        L.xcb_send_event.restype = Cookie; L.xcb_send_event.argtypes = [c_void_p, c_uint8, c_uint32, c_uint32, c_char_p]
        L.xcb_get_property.restype = Cookie; L.xcb_get_property.argtypes = [c_void_p, c_uint8, c_uint32, c_uint32, c_uint32, c_uint32, c_uint32]
        L.xcb_get_property_reply.restype = POINTER(Prop); L.xcb_get_property_reply.argtypes = [c_void_p, Cookie, c_void_p]
        L.xcb_get_property_value.restype = c_void_p; L.xcb_get_property_value.argtypes = [POINTER(Prop)]
        self.L, self.ct = L, ctypes
        n = c_int(0)
        self.c = L.xcb_connect((name or "").encode() or None, ctypes.byref(n))
        if not self.c or L.xcb_connection_has_error(self.c):
            raise OSError("no second connection to the X server")
        it = L.xcb_setup_roots_iterator(L.xcb_get_setup(self.c))
        L.xcb_screen_next.argtypes = [POINTER(ScreenIter)]
        for _ in range(n.value):                    # the screen GTK's display name points at (nearly always the only one)
            L.xcb_screen_next(ctypes.byref(it))
        self.root = ctypes.cast(it.data, POINTER(c_uint32))[0]
        self.atoms = {}

    def _done(self):
        """Send what is waiting, and throw away whatever came back unasked (a failed request's report)."""
        self.L.xcb_flush(self.c)
        while True:
            e = self.L.xcb_poll_for_event(self.c)
            if not e:
                break
            self.free(e)

    def atom(self, name):
        if name not in self.atoms:
            r = self.L.xcb_intern_atom_reply(self.c, self.L.xcb_intern_atom(self.c, 0, len(name), name.encode()), None)
            self.atoms[name] = r.contents.atom if r else 0
            if r:
                self.free(r)
        return self.atoms[name]

    def origin(self, xid):
        r = self.L.xcb_translate_coordinates_reply(self.c, self.L.xcb_translate_coordinates(self.c, xid, self.root, 0, 0), None)
        self._done()
        if not r:
            return None
        at = (r.contents.x, r.contents.y)
        self.free(r)
        return at

    def move(self, xid, x, y):
        v = (self.ct.c_uint32 * 2)(x & 0xFFFFFFFF, y & 0xFFFFFFFF)
        self.L.xcb_configure_window(self.c, xid, 1 | 2, v)          # x and y, nothing else
        self._done()

    def state(self, xid, name, on):
        """Ask the desktop to add or take away one of a window's states (the way any program may: a message to the root window)."""
        import struct
        ev = struct.pack("=BBHII5I", 33, 32, 0, xid, self.atom("_NET_WM_STATE"), 1 if on else 0, self.atom(name), 0, 1, 0)
        self.L.xcb_send_event(self.c, 0, self.root, 0x80000 | 0x100000, ev)         # to whoever manages the windows
        self._done()

    def cardinals(self, xid, name, most=64):
        """A property made of whole numbers, as a list (empty: the window has none of that name)."""
        r = self.L.xcb_get_property_reply(self.c, self.L.xcb_get_property(self.c, 0, xid, self.atom(name), 0, 0, most), None)
        self._done()
        if not r:
            return []
        out = []
        if r.contents.format == 32 and r.contents.value_len:
            p = self.ct.cast(self.L.xcb_get_property_value(r), self.ct.POINTER(self.ct.c_uint32))
            out = [p[i] for i in range(r.contents.value_len)]
        self.free(r)
        return out


def _xid(window):
    import gi
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11
    s = window.get_surface()
    return GdkX11.X11Surface.get_xid(s) if s is not None else 0


# ------------------------------------------------------------ Windows
def _user32():
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    if not getattr(_user32, "typed", False):
        u.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.RECT)]
        u.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
        u.IsIconic.argtypes = [ctypes.c_void_p]; u.IsZoomed.argtypes = [ctypes.c_void_p]
        u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]; u.GetWindowLongW.restype = ctypes.c_long
        _user32.typed = True
    return u


# ------------------------------------------------------------ the screens
def screens():
    """Every screen as (whole, room): each (x, y, width, height), `room` being what the taskbar and panels leave free. The
    main screen first where that can be told."""
    k = kind()
    out = []
    try:
        if k == "win":
            import ctypes
            from ctypes import wintypes

            class Info(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u = ctypes.windll.user32
            u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Info)]

            @ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.LPARAM)
            def each(hm, _dc, _r, _l):
                i = Info(); i.cbSize = ctypes.sizeof(Info)
                if u.GetMonitorInfoW(hm, ctypes.byref(i)):
                    m, w = i.rcMonitor, i.rcWork
                    one = ((m.left, m.top, m.right - m.left, m.bottom - m.top), (w.left, w.top, w.right - w.left, w.bottom - w.top))
                    out.insert(0, one) if i.dwFlags & 1 else out.append(one)
                return True
            u.EnumDisplayMonitors.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, wintypes.LPARAM]
            u.EnumDisplayMonitors(None, None, each, 0)
        elif k == "x11":
            import gi
            gi.require_version("GdkX11", "4.0")
            from gi.repository import Gdk, GdkX11
            ms = Gdk.Display.get_default().get_monitors()
            for i in range(ms.get_n_items()):
                m = ms.get_item(i)
                f = max(1, m.get_scale_factor())
                g = m.get_geometry()
                try:
                    w = GdkX11.X11Monitor.get_workarea(m)
                except Exception:
                    w = g
                if w.width < 64 or w.height < 64:
                    w = g
                out.append(((g.x * f, g.y * f, g.width * f, g.height * f), (w.x * f, w.y * f, w.width * f, w.height * f)))
    except Exception as e:
        print("the screens:", e)
    return out


def _shared(a, b):
    """How much of rectangle a lies inside rectangle b: (width, height) of the part they share."""
    return (min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]), min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


def screen_of(r, all_=None):
    """The screen a rectangle is on (the one that holds most of it), as (whole, room); the main one for a rectangle that is
    on none, or for None."""
    all_ = screens() if all_ is None else all_
    if not all_:
        return None
    best, most = all_[0], 0
    if r:
        for s in all_:
            w, h = _shared(r, s[0])
            if w > 0 and h > 0 and w * h > most:
                best, most = s, w * h
    return best


def seen(r, all_=None):
    """Is enough of this rectangle on a screen that is there now, so that the window can be seen and taken hold of?"""
    if not r:
        return False
    need_w, need_h = min(r[2], 120), min(r[3], 60)
    for s in (screens() if all_ is None else all_):
        w, h = _shared(r, s[0])
        if w >= need_w and h >= need_h:
            return True
    return False


# ------------------------------------------------------------ one window
def _scale(window):
    s = window.get_surface()
    return max(1, s.get_scale_factor()) if s is not None else 1


def unit(window):
    """How many of the screen's dots one of GTK's units is in this window: 1 on most screens, 2 on one drawn double, 1.5 on
    Windows at 150 % (where Mewsic itself makes up what GTK leaves out: uiscale.py)."""
    from . import uiscale
    return _scale(window) * uiscale.F


def _margin(window):
    """How far the part that can be seen lies inside the window the system knows (the shadow's margin), in the screen's dots."""
    try:
        f = _scale(window)
        x, y = window.get_surface_transform()
        return int(round(x * f)), int(round(y * f))
    except Exception:
        return 0, 0


def size(window):
    """The size of the part of a window that can be seen, in the screen's dots; for one not on screen yet, the size it asks for."""
    f = _scale(window)
    w, h = window.get_width(), window.get_height()
    if w <= 0 or h <= 0:
        from gi.repository import Gtk
        w, h = window.get_default_size()
        c = window.get_child()
        if (w <= 0 or h <= 0) and c is not None:        # as large as what is in it (asking the window itself would count the shadow's margin in)
            w = c.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            h = c.measure(Gtk.Orientation.VERTICAL, w)[1]
    return w * f, h * f


def _origin(window):
    k = kind()
    try:
        if k == "x11":
            xid = _xid(window)
            return _x.origin(xid) if xid else None
        if k == "win":
            import ctypes
            from ctypes import wintypes
            h = plat.window_handle(window, hidden=True)
            if not h:
                return None
            u = _user32()
            if u.IsIconic(h):                   # down in the taskbar: Windows keeps it at a place far off the screen meanwhile
                return None
            r = wintypes.RECT()
            return (r.left, r.top) if u.GetWindowRect(h, ctypes.byref(r)) else None
    except Exception as e:
        print("where a window is:", e)
    return None


def rect(window):
    """(x, y, width, height) of the part of a window that can be seen, or None where that cannot be told."""
    if window is None or not kind():
        return None
    o = _origin(window)
    if o is None:
        return None
    mx, my = _margin(window)
    w, h = size(window)
    return o[0] + mx, o[1] + my, w, h


def put(window, x, y):
    """Move a window so that the part of it that can be seen has its top left corner at (x, y). True: the request went out."""
    k = kind()
    if window is None or not k:
        return False
    mx, my = _margin(window)
    dx, dy = _hop.get(id(window), (0, 0))
    _want[id(window)] = (int(x), int(y))
    x, y = int(x) - mx - dx, int(y) - my - dy
    try:
        if k == "x11":
            xid = _xid(window)
            if not xid:
                return False
            _x.move(xid, x, y)
            return True
        h = plat.window_handle(window, hidden=True)
        if not h:
            return False
        u = _user32()
        if u.IsIconic(h) or u.IsZoomed(h):
            return False
        return bool(u.SetWindowPos(h, None, x, y, 0, 0, 0x0001 | 0x0004 | 0x0010 | 0x0200))      # no new size, no new order, not made the active window
    except Exception as e:
        print("placing a window:", e)
        return False


def tops():
    """Can a window be kept above the others here? (Windows: always. X11: where the desktop's window manager says it knows how.)"""
    k = kind()
    try:
        if k == "x11":
            return _x.atom("_NET_WM_STATE_ABOVE") in _x.cardinals(_x.root, "_NET_SUPPORTED", 2048)
    except Exception as e:
        print("can a window be kept on top:", e)
        return False
    return k == "win"


def above(window, on):
    """Keep a window above the others, or let it go back among them. True: the request went out."""
    k = kind()
    if window is None or not k:
        return False
    try:
        if k == "x11":
            xid = _xid(window)
            if not xid:
                return False
            _x.state(xid, "_NET_WM_STATE_ABOVE", on)
            return True
        h = plat.window_handle(window, hidden=True)
        if not h:
            return False
        return bool(_user32().SetWindowPos(h, -1 if on else -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010))       # topmost or not; place, size and focus as they are
    except Exception as e:
        print("keeping a window on top:", e)
        return False


def is_above(window):
    """Does the system say this window is kept above the others? None where that cannot be told."""
    k = kind()
    try:
        if k == "x11":
            xid = _xid(window)
            return bool(xid) and _x.atom("_NET_WM_STATE_ABOVE") in _x.cardinals(xid, "_NET_WM_STATE")
        if k == "win":
            h = plat.window_handle(window, hidden=True)
            return bool(h) and bool(_user32().GetWindowLongW(h, -20) & 0x8)         # the extended style "topmost"
    except Exception as e:
        print("is a window on top:", e)
    return None


def show_at(window, at, show, after=True):
    """Bring a window on screen with its top left corner at `at` (None: wherever the desktop puts it). `show` is what makes
    it appear. `after` False: only before it shows, for a window that comes up filling the screen (it then fills the
    screen that place is on)."""
    from gi.repository import Gdk, GLib
    k = kind()
    if at and k == "win":
        window.realize()
        put(window, *at)                # while it is still hidden, so it appears where it belongs
    show()
    if not at or not k or not after:
        return
    if k == "x11":
        d = Gdk.Display.get_default()
        d.sync()                        # the request to show it has to be ahead of the one that moves it
    put(window, *at)
    GLib.timeout_add(160, lambda: _settle(window, 2) and False)


def _settle(window, tries):
    """A moment after a window was shown at a place: is it where it was last asked to be? Some desktops place a new window
    their own way first, or put a frame around it and count the place from the frame."""
    try:
        if not window.get_visible() or window.is_maximized() or window.is_fullscreen():
            return
    except Exception:
        return
    r, at = rect(window), _want.get(id(window))
    if r is None or at is None:
        return
    dx, dy = r[0] - at[0], r[1] - at[1]
    if (abs(dx) <= 1 and abs(dy) <= 1) or tries <= 0:
        return
    from gi.repository import GLib
    if abs(dx) <= 80 and abs(dy) <= 80 and id(window) not in _hop:
        _hop[id(window)] = (dx, dy)             # a frame: aim that much further up and left, this time and from now on
    put(window, *at)
    GLib.timeout_add(160, lambda: _settle(window, tries - 1) and False)


def forget(window):
    _hop.pop(id(window), None); _want.pop(id(window), None)


# ------------------------------------------------------------ corners
def corner(sz, near=None, gap=20):
    """The place for a window of size `sz` in the bottom right corner of a screen, clear of the taskbar: the screen
    rectangle `near` is on, else the main one. None where places cannot be set."""
    s = screen_of(near)
    if s is None:
        return None
    x, y, w, h = s[1]
    return x + w - sz[0] - gap, y + h - sz[1] - gap


def held(r, sz, all_=None):
    """Where a window that stood at rectangle `r` goes now that its size is `sz`: the corner of its screen it was nearest
    to stays where it was. A window down on the right grows upwards and to the left, one up on the left the other way."""
    s = screen_of(r, all_)
    x, y = r[0], r[1]
    if s is not None:
        ax, ay, aw, ah = s[1]
        if r[0] + r[2] / 2 > ax + aw / 2:
            x = r[0] + r[2] - sz[0]
        if r[1] + r[3] / 2 > ay + ah / 2:
            y = r[1] + r[3] - sz[1]
    return int(x), int(y)
