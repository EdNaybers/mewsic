"""The compact player pinned to the screen, on a Wayland desktop.

A Wayland desktop places every window itself: a program can neither say where its window goes nor keep it above the
others, and is not told where it is (see place.py for the desktops where it can). But most Wayland desktops (COSMIC,
KDE Plasma, Sway, Hyprland and others; not GNOME) let a program put a panel on the screen: something that is no
window, is fastened to a corner of a screen at a distance the program names, and lies above the windows. The name of
that is "layer shell". Pinned, the compact player is such a panel: down in the right corner at first, wherever it is
dragged afterwards, there again the next time, and on top.

GTK cannot do this by itself. A small library, gtk4-layer-shell, teaches it (see lib/README.txt in Mewsic's folder). It works by standing
between GTK and the Wayland library, so it has to be in the program before GTK brings that library in: load() is
called first thing when Mewsic starts, before anything of GTK is imported. Nothing here imports GTK before then."""
import os, sys, ctypes

RIGHT, BOTTOM, LEFT, TOP = 1, 3, 0, 2        # the library's numbers for the edges of a screen
GAP = 20                                     # how far from the corner it sits at first, in GTK's units
BUNDLED_KNOWS = 20                           # the newest GTK 4 the copy of the library in Mewsic's own folder was made for (4.20)

_lib = None             # the library, once load() has found it
which = ""              # ... and the file it came from (a bare name: the system's own copy)
_can = None             # can() answered once per run
why = "not asked for"   # in words, why there is no pinning (for --check and the log)


def load():
    """Bring the library in, if this start is on a Wayland desktop. Before GTK. True: it is there."""
    global _lib, why, which
    if _lib is not None:
        return True
    if not sys.platform.startswith("linux"):
        why = "only on Linux"
        return False
    if os.environ.get("MEWSIC_NO_PIN"):
        why = "switched off (MEWSIC_NO_PIN)"
        return False
    if not os.environ.get("WAYLAND_DISPLAY") or os.environ.get("GDK_BACKEND", "wayland").split(",")[0] not in ("wayland", ""):
        why = "not a Wayland session"
        return False
    import glob
    name = "libgtk4-layer-shell.so.0"
    own = [os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib", name)] + sorted(glob.glob(f"/usr/lib/*/mewsic-player/{name}"))
    # The copy that came with Mewsic is version 1.3.0, which knows GTK up to 4.20. A newer GTK may have changed underneath
    # it, and the system's own copy (built for that GTK) is then the one to use; without one there is no pinning.
    # (GTK itself cannot be asked for its version here: loading it is what must not happen yet. Its file name says it.)
    minors = []
    for f in glob.glob("/usr/lib/*/libgtk-4.so.1.*") + glob.glob("/usr/lib64/libgtk-4.so.1.*") + glob.glob("/usr/lib/libgtk-4.so.1.*"):
        part = f.rsplit(".so.1.", 1)[1].split(".")[0]
        if part.isdigit():
            minors.append(int(part) // 100)
    if not minors or max(minors) > BUNDLED_KNOWS:
        own = []
    tried = []
    for path in [os.environ.get("MEWSIC_LAYER_SHELL") or "", name] + own:       # the system's own copy before the one that came with Mewsic
        if not path or (os.path.isabs(path) and not os.path.isfile(path)):
            continue
        try:
            lib = ctypes.CDLL(path)
            lib.gtk_layer_is_supported.restype = ctypes.c_int
            for name in ("gtk_layer_init_for_window", "gtk_layer_set_layer", "gtk_layer_set_anchor", "gtk_layer_set_margin", "gtk_layer_set_keyboard_mode",
                         "gtk_layer_set_namespace", "gtk_layer_set_monitor", "gtk_layer_set_exclusive_zone"):
                getattr(lib, name).restype = None
            lib.gtk_layer_is_layer_window.restype = ctypes.c_int
            _lib, why, which = lib, "", path
            return True
        except (OSError, AttributeError) as e:
            tried.append(f"{path}: {e}")
    why = ("gtk4-layer-shell is not installed on this system" + ("" if own else f", and Mewsic's own copy is for GTK up to 4.{BUNDLED_KNOWS}")
           + (" (" + "; ".join(tried)[:300] + ")" if tried else ""))
    return False


def _p(obj):
    """What the library wants of a GTK object: its address."""
    ctypes.pythonapi.PyCapsule_GetPointer.restype = ctypes.c_void_p
    ctypes.pythonapi.PyCapsule_GetPointer.argtypes = [ctypes.py_object, ctypes.c_char_p]
    return ctypes.c_void_p(ctypes.pythonapi.PyCapsule_GetPointer(obj.__gpointer__, None))


def can():
    """Can the compact player be pinned here? (The library is in, the desktop is a Wayland one and offers layer shell.)"""
    global _can, why
    if _can is None:
        _can = False
        if _lib is not None:
            try:
                from gi.repository import Gdk
                d = Gdk.Display.get_default()
                if d is None or "Wayland" not in type(d).__name__:
                    why = "not a Wayland session"
                elif not _lib.gtk_layer_is_supported():
                    why = "this desktop has no layer shell"
                else:
                    _can = True
            except Exception as e:
                why = str(e)
    return _can


def screens():
    """The screens, as GTK knows them."""
    from gi.repository import Gdk
    ms = Gdk.Display.get_default().get_monitors()
    return [ms.get_item(i) for i in range(ms.get_n_items())]


def screen_named(name):
    for m in screens():
        if name and m.get_connector() == name:
            return m
    return None


def make(window, right, bottom, screen=None, whole=False):
    """Turn a window that has not been shown yet into a panel down in the right corner of a screen, `right` and `bottom`
    away from the edges. `screen`: which one (a Gdk.Monitor); None leaves the choice to the desktop, which takes the one
    in use. `whole`: not in a corner but over all of the screen that panels may use, and never given the keyboard (the
    sheet the compact player is drawn on while it is dragged)."""
    w = _p(window)
    _lib.gtk_layer_init_for_window(w)
    _lib.gtk_layer_set_namespace(w, b"mewsic-compact-moving" if whole else b"mewsic-compact")
    _lib.gtk_layer_set_layer(w, 2)                      # "top": above the windows, below what fills the screen
    for edge, on in ((RIGHT, 1), (BOTTOM, 1), (LEFT, int(whole)), (TOP, int(whole))):
        _lib.gtk_layer_set_anchor(w, edge, on)
    _lib.gtk_layer_set_exclusive_zone(w, 0)             # it takes no room from the windows, and stays clear of the panels that do
    _lib.gtk_layer_set_keyboard_mode(w, 0 if whole else 2)      # "on demand": it has the keyboard after a click on it, like a window
    if screen is not None:
        _lib.gtk_layer_set_monitor(w, _p(screen))
    if not whole:
        move(window, right, bottom)


def move(window, right, bottom):
    w = _p(window)
    _lib.gtk_layer_set_margin(w, RIGHT, int(right))
    _lib.gtk_layer_set_margin(w, BOTTOM, int(bottom))


def to_screen(window, screen):
    _lib.gtk_layer_set_monitor(_p(window), _p(screen) if screen is not None else None)


def pinned(window):
    try:
        return _lib is not None and bool(_lib.gtk_layer_is_layer_window(_p(window)))
    except Exception:
        return False


def screen_of(window):
    """The screen a pinned window is on, or None while that cannot be told."""
    try:
        from gi.repository import Gdk
        s = window.get_surface()
        return Gdk.Display.get_default().get_monitor_at_surface(s) if s is not None else None
    except Exception:
        return None


def fit(right, bottom, size, screen):
    """The distances kept within the screen, so that all of a panel of this size is on it."""
    if screen is None:
        return max(0, int(right)), max(0, int(bottom))
    g = screen.get_geometry()
    return max(0, min(int(right), g.width - size[0])), max(0, min(int(bottom), g.height - size[1]))
