"""Housecat, the theme that takes its colors from the desktop: without a window.
The promises: an accent color that can be seen on the theme's grays is left exactly as it is, one that cannot is only made
lighter or darker, and whatever a desktop is set to, everything that is read against something keeps its contrast.
Then the real thing: Mewsic asks the desktop, listens to it, hears of a change once, and hears nothing when it does not
want to. On Windows the registry is changed for that (and put back), on Linux a stand-in answers on a bus of its own."""
import colorsys, os, sys, threading, time, xml.dom.minidom
import wintest as W
from wintest import ok, group

R = W.fresh("housecat")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib
from mew import housecat as H, themes, config
from mew.copycat import lch, unhex, contrast

WIN = os.name == "nt"
loop = GLib.MainLoop()


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:600] if extra or not cond else "")


def run(ms):
    GLib.timeout_add(int(ms), loop.quit); loop.run()


def until(cond, limit=10.0):
    t = time.monotonic()
    while not cond() and time.monotonic() - t < limit:
        run(30)
    return bool(cond())


L = lambda p, k: lch(unhex(p[k]))[0]
hue = lambda p, k: lch(unhex(p[k]))[2] % 360
GROUNDS = ("bg0", "bg1", "bg2", "bg3", "line")
RED, CYAN = "#850000", "#63d0df"

group("the colors")
bad, n = [], 0
for h in range(0, 360, 10):
    for s in (0.05, 0.35, 0.7, 1.0):
        for v in (0.02, 0.2, 0.45, 0.7, 1.0):
            a = "#%02x%02x%02x" % tuple(round(255 * x) for x in colorsys.hsv_to_rgb(h / 360, s, v))
            for dark in (True, False):
                for high in (False, True):
                    n += 1; bad += [(a, dark, high, w) for w in H.check(H.palette((dark, a, high)), high)]
check(f"{n:,} desktops (accents of every color, dark and light, usual and high contrast): every pair that is read together keeps its contrast", not bad, bad[:4])
check("... and a desktop without an accent color too", not [w for d in (True, False) for hi in (False, True) for w in H.check(H.palette((d, None, hi)), hi)])
p = H.palette((True, CYAN, False))
check("an accent that can be seen on dark gray as it is stays exactly as it is, in everything that is in it", {p[k] for k in ("accent", "accent_text", "heart", "fill")} == {CYAN}, p)
p = H.palette((False, RED, False))
check("... and so does a deep red on light gray", {p[k] for k in ("accent", "accent_text", "heart", "fill")} == {RED}, p)
p = H.palette((True, RED, False))
check("the same red on dark gray is made lighter, and is still a red: not a pink, not an orange", all(20 <= hue(p, k) <= 30 and lch(unhex(p[k]))[1] > 0.15 for k in ("accent", "accent_text", "fill"))
      and L(p, "fill") < L(p, "accent") < L(p, "accent_text"), {k: p[k] for k in ("fill", "accent", "accent_text")})
check("its button is the nearest to the desktop's own red, with light writing on it", L(p, "fill") - lch(unhex(RED))[0] < 0.10 and L(p, "on_fill") > 0.9, p["fill"])
p = H.palette((False, "#ffe600", False))
check("a bright yellow on light gray goes golden, not olive", all(60 <= hue(p, k) <= 100 for k in ("accent", "accent_text", "fill")), {k: p[k] for k in ("fill", "accent", "accent_text")})
for d in (True, False):
    p = H.palette((d, CYAN, False))
    check(f"{'dark' if d else 'light'}: the grounds are plain grays", all(len({p[k][i:i + 2] for i in (1, 3, 5)}) == 1 for k in GROUNDS), [p[k] for k in GROUNDS])
check("dark begins with COSMIC's own window gray, and light has no white in it", H.palette()["bg0"] == "#1b1b1b" and max(L(p, k) for k in GROUNDS) < 0.975, [p[k] for k in GROUNDS])
check("a gray accent counts as none: steel and silver", H.palette((True, "#808080", False)) == H.palette((True, None, False)))
hi, lo = H.palette((True, RED, True)), H.palette((True, RED, False))
check("high contrast: lighter writing, stronger lines", all(contrast(unhex(hi[k]), unhex(hi["bg1"])) > contrast(unhex(lo[k]), unhex(lo["bg1"])) for k in ("dim", "line", "accent_text")))

group("what a desktop says")
say = H.look
check("dark, with an accent color", say({"color-scheme": 1, "accent-color": (133 / 255, 0.0, 0.0), "contrast": 0}) == (True, RED, False))
check("the color as a list (COSMIC announces it like that)", say({"color-scheme": 1, "accent-color": [133 / 255, 0.0, 0.0]}) == (True, RED, False))
check("light, high contrast, and a color out of range, which means none", say({"color-scheme": 2, "accent-color": (-1.0, -1.0, -1.0), "contrast": 1}) == (False, None, True))
check("no preference is light, unless the GTK theme is a dark one", say({"color-scheme": 0}, "Adwaita") == (False, None, False) and say({"color-scheme": 0}, "Yaru-dark") == (True, None, False))
check("nothing at all: dark, without a color", say({}) == (True, None, False) == H.NOTHING)
check("nonsense is not taken for a color", all(say({"color-scheme": 1, "accent-color": x})[1] is None for x in ("red", (1, 2), (0.1, 0.2, "x"), None, (9, 9, 9), 5)))
reg = lambda *v: H.look(H.from_registry(v))
check("Windows: dark, and its color, which is written back to front", reg(0, 0xFF000085, "126") == (True, RED, False), reg(0, 0xFF000085, "126"))
check("Windows: light when nothing is written down, and high contrast when its first bit is set", reg(None, None, None) == (False, None, False) and reg(1, 0xFFD77800, "127") == (False, "#0078d7", True))

group("the theme")
other = {k: themes.css_colors(k) for k in ("aurora", "parchment", "copycat")}
check("before anything is known: dark, steel and silver, with the picture of the night", themes.get("housecat")["dark"] and themes.get("housecat")["scene"] == "housecat" and themes.get("housecat")["bg0"] == "#1b1b1b")
check("it is told apart from the themes that follow the cover", themes.at_home("housecat") and not themes.follows("housecat") and not any(themes.at_home(k) for k in themes.ORDER if k != "housecat"))
check("new colors are news once", themes.set_house([True, RED, False]) and not themes.set_house((True, RED, False)))
check("a light desktop: the light look and the picture of the day", themes.set_house((False, "#3584e4", False)) and not themes.get("housecat")["dark"] and themes.get("housecat")["scene"] == "housecat-day")
t = themes.get("housecat"); svg = themes.picture("housecat", config.ART)
check("the desktop's color is in the picture, and nothing is left of the one that stood for it", svg.count(t["fill"].encode()) > 5 and t["tint"].encode() not in svg, svg.count(t["fill"].encode()))
for look in ((True, RED, False), (False, CYAN, False)):
    themes.set_house(look); xml.dom.minidom.parseString(themes.picture("housecat", config.ART))
check("both pictures are sound", True)
check("the other themes are what they were", other == {k: themes.css_colors(k) for k in other})
check("all themes have a picture, and the same names for their colors", all(themes.picture(k, config.ART).lstrip().startswith(b"<svg") for k in themes.ORDER)
      and len({tuple(sorted(x.split()[1] for x in themes.css_colors(k).splitlines())) for k in themes.ORDER}) == 1, {k: len(themes.css_colors(k).splitlines()) for k in themes.ORDER})
S = config.Settings(os.path.join(R, "s.json"))
fits = lambda v: config._fits("desktop_look", v)
check("only a sound look is taken from the settings file", fits(None) and fits([True, RED, False]) and fits([False, None, True]) and not any(fits(v) for v in ([True, "red", False], [1, RED, False], [True, RED], "x", [True, 5, False])))

group("asking the real desktop, and listening to it")
if WIN:
    import winreg
    KEYS = [(path, name) for path, name in H.REGISTRY[:2]]
    had = []
    for path, name in KEYS:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as k:
                had.append(winreg.QueryValueEx(k, name)[0])
        except OSError:
            had.append(None)

    def desktop(dark, accent):
        r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
        for (path, name), v in zip(KEYS, (0 if dark else 1, 0xFF000000 | b << 16 | g << 8 | r)):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
                winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, v)

    def put_back():
        for (path, name), v in zip(KEYS, had):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, path) as k:
                winreg.DeleteValue(k, name) if v is None else winreg.SetValueEx(k, name, 0, winreg.REG_DWORD, v)
    there = True
else:
    XML = ("<node><interface name='%s'><method name='ReadAll'><arg type='as' direction='in'/><arg type='a{sa{sv}}' direction='out'/></method>"
           "<signal name='SettingChanged'><arg type='s'/><arg type='s'/><arg type='v'/></signal></interface></node>" % H.SETTINGS)
    now = {}
    entry = lambda space, values: GLib.Variant.new_dict_entry(GLib.Variant("s", space), GLib.Variant("a{sv}", values))

    def answer(_con, _who, _path, _iface, _method, _params, inv):
        b = GLib.VariantBuilder(GLib.VariantType("a{sa{sv}}"))          # twice, as on COSMIC: its own values, then those of GTK's service behind it
        b.add_value(entry(H.SPACE, now)); b.add_value(entry("org.gnome.desktop.interface", {"font-name": GLib.Variant("s", "Cantarell 11")})); b.add_value(entry(H.SPACE, {"color-scheme": GLib.Variant("u", 0)}))
        inv.return_value(GLib.Variant.new_tuple(b.end()))

    def desktop(dark, accent):
        now.update({"color-scheme": GLib.Variant("u", 1 if dark else 2), "accent-color": GLib.Variant("(ddd)", unhex(accent)), "contrast": GLib.Variant("u", 0)})
        for key, v in (("accent-color", GLib.Variant("ad", list(unhex(accent)))), ("color-scheme", now["color-scheme"])):
            con.emit_signal(None, H.PATH, H.SETTINGS, "SettingChanged", GLib.Variant("(ssv)", (H.SPACE, key, v)))
    put_back = lambda: None
    there = bool(GLib.find_program_in_path("dbus-daemon"))
    if there:
        bus = Gio.TestDBus.new(Gio.TestDBusFlags.NONE); bus.up()
        con = Gio.DBusConnection.new_for_address_sync(bus.get_bus_address(), Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        con.register_object(H.PATH, Gio.DBusNodeInfo.new_for_xml(XML).interfaces[0], answer, None, None)
        owned = []; Gio.bus_own_name_on_connection(con, H.PORTAL, Gio.BusNameOwnerFlags.NONE, lambda *_: owned.append(1), None); until(lambda: owned)
if not there:
    print("no dbus-daemon here: this part is left out")
else:
    try:
        heard = []; D = H.Desktop(heard.append)
        desktop(True, RED); run(300); D.ask()
        check("asked, it says what it looks like", until(lambda: heard) and heard == [(True, RED, False)], heard)
        desktop(False, CYAN); run(700)
        check("nobody listens, so nothing is heard of a change", len(heard) == 1, heard)
        D.listen(); D.listen()
        check("listening begins with an answer, and with one", until(lambda: len(heard) > 1) and (run(400) or heard[1:] == [(False, CYAN, False)]), heard)
        del heard[:]; desktop(True, RED)
        check("dark and the color change together: heard once, and both", until(lambda: heard) and (run(600) or heard == [(True, RED, False)]), heard)
        del heard[:]
        for i in range(6):
            desktop(i % 2 == 0, "#3584e4" if i < 5 else CYAN); run(15)
        check("somebody tries one color after another: what counts is where it ends", until(lambda: heard and heard[-1] == (False, CYAN, False)) and (run(600) or len(heard) <= 2), heard)
        del heard[:]; D.rest(); run(200); desktop(True, "#3584e4"); run(700)
        check("at rest, nothing is heard", not heard, heard)
        check("... and nothing waits any more", until(lambda: not [x for x in threading.enumerate() if x.name == "desktop colors"]) and D.listening is None and not D.soon)
        D.listen()
        check("listening again works", until(lambda: heard) and heard[-1] == (True, "#3584e4", False), heard)
        del heard[:]; desktop(True, RED)
        check("... and hears the next change", until(lambda: heard) and heard[-1] == (True, RED, False), heard)
        D.rest()
    finally:
        put_back()
W.done()
