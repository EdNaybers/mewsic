"""Housecat: the theme that takes its colors from the desktop it lives on.

A desktop tells programs three things about its looks: its accent color, whether it is dark or light, and whether it is
set to high contrast. On Linux it does so through the settings portal (the same one on COSMIC, GNOME, KDE and others), on
Windows through the registry. Both also say when one of the three changes. So nothing here ever goes and looks: while
the theme is in use Mewsic is told, and while it is not, it does not listen.

  Desktop      asks the desktop, and listens to it
  palette()    the named colors of the theme (see themes.py) for what the desktop says

The rules for the colors: grounds are the plain grays desktops use, never tinted. The accent is the desktop's own, and
only its lightness is moved, only as far as it takes to be seen on those grays (NEED). A desktop without an accent color,
or with a gray one, gives steel and silver.
"""
import sys
from gi.repository import Gio, GLib
from .copycat import oklch, lch, hexof, unhex, contrast

WINDOWS = sys.platform == "win32"
NOTHING = (True, None, False)            # (dark, accent, high contrast) as long as the desktop has said nothing: Mewsic is a dark program

# ---------------------------------------------------------------- the colors
# How light the four grounds, the lines and the writing are (OKLCH: 0 black, 1 white). Dark: COSMIC's own window gray,
# and up from there. Light: a soft gray with lighter panels; nothing is white.
LEVELS = {True: {"bg": (0.222, 0.266, 0.309, 0.358), "line": 0.420, "text": 0.955, "dim": 0.775, "silver": 0.825},
          False: {"bg": (0.930, 0.968, 0.896, 0.850), "line": 0.790, "text": 0.240, "dim": 0.455, "silver": 0.430}}
STEEL = {True: (0.800, 0.035, 250), False: (0.460, 0.040, 255)}         # what is marked, where there is no accent color
GRAY = 0.030                             # an accent less colorful than this is a gray
# The least contrast between colors that are read against each other, and what it is on a desktop set to high contrast.
# (WCAG asks 4.5 for writing and 3 for shapes. Writing in the accent color stands on the window and its panels, bg0 and
# bg1; on cards and lit rows, bg2 and bg3, only in bold.)
NEED = (("text", "bg3", 7.0, 10.0), ("dim", "bg2", 4.8, 7.0), ("dim", "bg3", 4.0, 5.6),
        ("accent_text", "bg0", 4.5, 7.0), ("accent_text", "bg1", 4.5, 7.0), ("accent_text", "bg2", 4.0, 7.0), ("accent_text", "bg3", 3.3, 5.6),
        ("accent", "bg2", 3.0, 4.5), ("accent2", "bg2", 5.5, 7.0), ("heart", "bg2", 4.0, 7.0), ("on_fill", "fill", 4.6, 4.6),
        ("on_fill", "fill2", 4.2, 4.2), ("fill", "bg1", 1.9, 3.0), ("line", "bg1", 1.25, 3.0))


def _shown(L, C, hue):
    """A color as the screen will have it: in steps of 1/255."""
    return unhex(hexof(oklch(L, C, hue)))


def _moved(c, up, ok, lo=0.0, hi=0.985, step=0.006):
    """The color (L, C, hue) made lighter (up) or darker until it will do, and left alone if it does as it is. Two hues do
    not survive the way: a red made lighter turns into a salmon and a yellow made darker into olive, so the one gets
    fuller as it goes and the other golden."""
    L, C, hue = c
    at = L
    while True:
        hue_, C_ = hue, C
        if up and (hue < 40 or hue > 345) and C > 0.08:
            far = min(1.0, (at - L) / 0.12)
            C_ = C + (max(C, 0.22) - C) * far
            hue_ = hue + (25 - hue) * far if 25 < hue < 35 else hue       # (... and not orange either)
        elif not up and 68 < hue < 115:
            hue_ = hue + (68 - hue) * min(1.0, (L - at) / 0.22)
        out = _shown(at, C_, hue_)
        if ok(out) or not lo < at + (step if up else -step) < hi:
            return out
        at += step if up else -step


def palette(look=NOTHING):
    """The named colors (hex strings) for a desktop's look: (dark, accent "#rrggbb" or None, high contrast)."""
    dark, accent, high = look
    lv, need = LEVELS[bool(dark)], {(a, b): (n2 if high else n1) for a, b, n1, n2 in NEED}
    own = lch(unhex(accent)) if accent else None
    if own and own[1] < GRAY:
        own = None
    c = {f"bg{i}": _shown(L, 0.0, 0.0) for i, L in enumerate(lv["bg"])}
    far = (lambda k, *on: lambda col: all(contrast(col, c[g]) >= need[k, g] for g in on))         # far enough from these grounds
    c["line"] = _moved((lv["line"], 0.0, 0.0), dark, far("line", "bg1"))
    c["text"] = _moved((lv["text"], 0.0, 0.0), dark, far("text", "bg3"), hi=1.0)
    c["dim"] = _moved((lv["dim"], 0.0, 0.0), dark, far("dim", "bg2", "bg3"))
    c["accent2"] = _moved((lv["silver"], 0.006, 255), dark, far("accent2", "bg2"))
    c["accent"] = _moved(own or STEEL[bool(dark)], dark, far("accent", "bg2"))
    c["accent_text"] = _moved(own or STEEL[bool(dark)], dark, far("accent_text", "bg0", "bg1", "bg2", "bg3"))
    c["heart"] = c["accent_text"]
    c["knob"] = c["text"] if dark else c["accent"]                     # what slides on a slider: in the dark, the accent mixed with white would be a pastel
    black, white = _shown(0.17, 0.0, 0.0), _shown(0.985, 0.0, 0.0)
    # the large buttons and the sliders: the accent itself, light enough or dark enough to be seen on a panel, with
    # white on it if it takes no more than a shade to read white there, otherwise with black
    base = _moved(own or ((0.740, 0.012, 250) if dark else (0.500, 0.020, 255)), dark, far("fill", "bg1"))
    L, C, hue = lch(base)
    deep = _moved((L, C, hue), False, lambda f: contrast(white, f) >= 4.6)
    if L - lch(deep)[0] <= 0.055 and contrast(deep, c["bg1"]) >= need["fill", "bg1"]:
        c["on_fill"], c["fill"], c["fill2"] = white, deep, _moved((lch(deep)[0] - 0.045, C, hue), False, lambda f: True)
    else:
        c["on_fill"], c["fill"] = black, _moved((L, C, hue), True, lambda f: contrast(black, f) >= 4.6)
        c["fill2"] = _moved((lch(c["fill"])[0] - 0.045, C, hue), True, lambda f: contrast(black, f) >= 4.2)
    return {k: hexof(v) for k, v in c.items()}


def check(p, high=False):
    """What is wrong with a set of colors, as a list of lines: the pairs of NEED that are too close. [] when all is well."""
    c = {k: unhex(v) for k, v in p.items() if isinstance(v, str) and v.startswith("#")}
    return [f"{a} on {b}: {contrast(c[a], c[b]):.2f}, less than {n2 if high else n1}" for a, b, n1, n2 in NEED if contrast(c[a], c[b]) < (n2 if high else n1)]


# ---------------------------------------------------------------- what the desktop says
PORTAL, PATH, SETTINGS = "org.freedesktop.portal.Desktop", "/org/freedesktop/portal/desktop", "org.freedesktop.portal.Settings"
SPACE = "org.freedesktop.appearance"
# Windows: where the same three things are written down, for the person who is signed in
REGISTRY = ((r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme"), (r"Software\Microsoft\Windows\DWM", "AccentColor"),
            (r"Control Panel\Accessibility\HighContrast", "Flags"))


def look(said, gtk_theme=""):
    """(dark, accent, high contrast) from what the portal says: {"color-scheme": 1 dark, 2 light, 0 no preference;
    "accent-color": (r, g, b) from 0 to 1, or anything outside of that for none; "contrast": 1 high}."""
    if not said:
        return NOTHING
    scheme, rgb = said.get("color-scheme"), said.get("accent-color")
    # No preference: a light desktop (GNOME's "Default"), unless its GTK theme is a dark one (the way desktops did it before)
    dark = scheme == 1 or (scheme != 2 and "dark" in gtk_theme.lower())
    accent = None
    if isinstance(rgb, (tuple, list)) and len(rgb) == 3 and all(isinstance(v, (int, float)) and 0 <= v <= 1 for v in rgb):
        accent = hexof(rgb)
    return dark, accent, said.get("contrast") == 1


def from_registry(values):
    """The same three things as the portal would say them, from the registry's values (None: not there)."""
    light, abgr, flags = values
    said = {"color-scheme": 1 if light == 0 else 2}                     # without a word, Windows is light
    if isinstance(abgr, int):
        said["accent-color"] = tuple((abgr >> s & 255) / 255 for s in (0, 8, 16))
    if isinstance(flags, str) and flags.isdigit():
        said["contrast"] = int(flags) & 1
    return said


class Desktop:
    """tell(look) is called in the window's thread whenever the desktop has said something."""

    def __init__(self, tell):
        self.tell = tell
        self.bus = None
        self.wanted = False
        self.listening = None       # Linux: the subscription on the bus. Windows: what stops the thread that waits
        self.soon = 0               # a change is being waited out: dark or light and the accent often change together, one after the other

    def ask(self):
        """Once. The answer comes a moment later (tell)."""
        if WINDOWS:
            GLib.idle_add(self._read_registry)
        else:
            self._with_bus(self._read_portal)

    def listen(self):
        """Ask, and go on listening. Nothing if it is listening already."""
        if self.wanted:
            return
        self.wanted = True
        if WINDOWS:
            self.listening = self._wait_for_registry()
        else:
            self._with_bus(self._subscribe)
        self.ask()

    def rest(self):
        """Nobody needs to know any more."""
        self.wanted = False
        if self.listening is not None:
            if WINDOWS:
                self.listening()
            else:
                self.bus.signal_unsubscribe(self.listening)
            self.listening = None
        if self.soon:
            GLib.source_remove(self.soon); self.soon = 0

    def _say(self, said):
        from gi.repository import Gtk
        st = Gtk.Settings.get_default()
        self.tell(look(said, st.get_property("gtk-theme-name") or "" if st else ""))

    def _changed(self, *_):
        """Something is different now. What exactly is not taken from the message: everything is read again, once it has settled."""
        if self.soon:
            GLib.source_remove(self.soon)
        def read():
            self.soon = 0
            self._read_registry() if WINDOWS else self._read_portal()
            return False
        self.soon = GLib.timeout_add(80, read)
        return False

    # ---- Linux
    def _with_bus(self, then):
        def got(_source, res):
            try:
                self.bus = Gio.bus_get_finish(res)
            except GLib.Error:                  # no session bus, so no desktop to follow
                return
            then()
        if self.bus is not None:
            then()
        else:
            Gio.bus_get(Gio.BusType.SESSION, None, got)

    def _subscribe(self):
        if self.wanted and self.listening is None:
            self.listening = self.bus.signal_subscribe(PORTAL, SETTINGS, "SettingChanged", PATH, SPACE, Gio.DBusSignalFlags.NONE, self._changed)

    def _read_portal(self):
        def got(bus, res):
            try:
                reply = bus.call_finish(res).get_child_value(0)
            except GLib.Error:                  # no portal, or one without settings: the theme stays as it is
                return
            # The same part can be in the answer twice: from the desktop's own service, and from GTK's, which stands in for
            # what the first one lacks (on COSMIC it says "no preference" and nothing else). The first one counts.
            said = {}
            for i in range(reply.n_children()):
                part = reply.get_child_value(i)
                if part.get_child_value(0).get_string() == SPACE:
                    said = {**part.get_child_value(1).unpack(), **said}
            self._say(said)
        self.bus.call(PORTAL, PATH, SETTINGS, "ReadAll", GLib.Variant("(as)", ([SPACE],)), GLib.VariantType("(a{sa{sv}})"), Gio.DBusCallFlags.NONE, 5000, None, got)

    # ---- Windows
    def _read_registry(self):
        import winreg
        values = []
        for path, name in REGISTRY:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                    values.append(winreg.QueryValueEx(k, name)[0])
            except OSError:
                values.append(None)
        self._say(from_registry(values))
        return False

    def _wait_for_registry(self):
        """A thread that sleeps until Windows says that one of the three places was written to. Returns what ends it."""
        import ctypes, threading, winreg
        from ctypes import wintypes as W
        k, a = ctypes.WinDLL("kernel32"), ctypes.WinDLL("advapi32")
        k.CreateEventW.restype = W.HANDLE; k.CreateEventW.argtypes = (ctypes.c_void_p, W.BOOL, W.BOOL, W.LPCWSTR)
        k.SetEvent.argtypes = k.CloseHandle.argtypes = (W.HANDLE,)
        k.WaitForMultipleObjects.restype = W.DWORD; k.WaitForMultipleObjects.argtypes = (W.DWORD, ctypes.POINTER(W.HANDLE), W.BOOL, W.DWORD)
        a.RegNotifyChangeKeyValue.argtypes = (W.HKEY, W.BOOL, W.DWORD, W.HANDLE, W.BOOL)
        keys = []
        for path, _name in REGISTRY:
            try:
                keys.append(winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, 0, winreg.KEY_NOTIFY))
            except OSError:
                pass
        events = (W.HANDLE * (1 + len(keys)))(*(k.CreateEventW(None, False, False, None) for _ in range(1 + len(keys))))       # the first one: stop

        def wait():
            todo = range(1, len(events))
            while True:
                for i in todo:                  # 4: when a value is written. A key has to be asked again after every answer
                    a.RegNotifyChangeKeyValue(keys[i - 1].handle, False, 4, events[i], True)
                i = k.WaitForMultipleObjects(len(events), events, False, 0xFFFFFFFF)
                if not 0 < i < len(events):
                    break
                todo = (i,)
                GLib.idle_add(self._changed)
            for key in keys:
                key.Close()
            for e in events:
                k.CloseHandle(e)
        threading.Thread(target=wait, name="desktop colors", daemon=True).start()
        return lambda: k.SetEvent(events[0])
