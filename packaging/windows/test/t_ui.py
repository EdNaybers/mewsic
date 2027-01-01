"""Mewsic's window, driven from inside: start with the small test collection, look at the walls, put on random albums,
change themes, open the visualizers and the settings, search, and close. Pictures of the real screen are taken along the
way. On Windows it also tries what only Windows has: its media controls, a real mouse click and real key presses."""
import os, sys, json, threading, time, subprocess
import wintest as W
from wintest import ok, group, attempt

DATA = os.environ.get("MEWSIC_DATA") or W.fresh("ui-data")
os.environ["MEWSIC_DATA"] = DATA
os.makedirs(DATA, exist_ok=True)
E = W.expected()
if not os.path.exists(os.path.join(DATA, "settings.json")):
    json.dump({"library_dirs": [os.path.join(W.SAMPLES, "Music")], "welcomed": True, "starts": 5, "default_asked": True, "scan_on_start": True, "theme": "aurora",
               "window": [1380, 880, False], "art_auto": False, "lyrics_auto": False, "covers_ahead": True, "resume_play": False},
              open(os.path.join(DATA, "settings.json"), "w"))
SHOTS = os.path.join(W.RESULTS, "shots"); os.makedirs(SHOTS, exist_ok=True)
NEED_GL = bool(os.environ.get("MEWSIC_TEST_NEED_GL"))

import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0"); gi.require_version("Graphene", "1.0")
gi.require_version("Pango", "1.0")
from gi.repository import GLib, Gtk, Gdk, Gio, Graphene, Pango
from mew import app as A, config, plat, themes

app = A.App()
shot_n = [0]
black = [None]


def shot(name):
    """A picture of the real screen (what a person would see), smaller, as a JPEG; and where that is not possible, GTK's own drawing of the window."""
    shot_n[0] += 1
    base = os.path.join(SHOTS, f"{shot_n[0]:02d}_{name}")
    done = False
    if W.WIN and black[0] is not True:
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab(all_screens=False).convert("RGB")
            if black[0] is None:
                ex = im.resize((64, 36)).getextrema()
                black[0] = max(hi for _lo, hi in ex) < 12
                print("screen pictures:", "black (no visible desktop): using GTK's own drawing instead" if black[0] else f"{im.size[0]}x{im.size[1]}", flush=True)
            if not black[0]:
                if im.width > 1600 and not os.environ.get("MEWSIC_TEST_SCALED"):
                    im = im.resize((1600, int(im.height * 1600 / im.width)))
                im.save(base + ".jpg", quality=86 if os.environ.get("MEWSIC_TEST_SCALED") else 82); done = True
        except Exception as e:
            print("screen picture:", e, flush=True); black[0] = True
    if not done and not W.WIN and os.environ.get("MEWSIC_TEST_GRAB"):
        try:
            subprocess.run(["import", "-window", "root", base + ".png"], timeout=20, check=True); done = True
        except Exception as e:
            print("screen picture:", e, flush=True)
    if not done:
        try:
            w, h = app.win.get_width(), app.win.get_height()
            sn = Gtk.Snapshot()
            Gtk.WidgetPaintable.new(app.win).snapshot(sn, w, h)
            node = sn.to_node()
            tex = app.win.get_renderer().render_texture(node, None)
            tex.save_to_png(base + ".png"); done = True
        except Exception as e:
            print("window picture:", e, flush=True)
    print("shot", os.path.basename(base), done, flush=True)


# ---------------------------------------------------------------- a list of things to do, one after the other, while the window lives
todo = []


def step(delay_ms):
    def deco(fn):
        todo.append(("do", delay_ms, fn)); return fn
    return deco


def until(label, cond, timeout_ms=20000, why=lambda: ""):
    """why: what to say when it does not come about."""
    todo.append(("until", timeout_ms, (label, cond, why)))


def run_next():
    if not todo:
        app.win.close(); return False
    kind, ms, what = todo.pop(0)
    if kind == "do":
        def go():
            try:
                what()
            except Exception as e:
                import traceback; traceback.print_exc()
                ok(False, f"step {getattr(what, '__name__', '?')}", f"{type(e).__name__}: {e}")
            run_next(); return False
        GLib.timeout_add(ms, go)
    else:
        label, cond, why = what
        t0 = time.time()
        def poll():
            try:
                good = bool(cond())
            except Exception as e:
                good = False; print("  waiting:", e, flush=True)
            if good or (time.time() - t0) * 1000 > ms:
                ok(good, label, f"{time.time() - t0:.1f} s" + ("" if good else f" {why()}"))
                run_next(); return False
            return True
        GLib.timeout_add(120, poll)
    return False


N = lambda: app.pages["now"]
core = lambda: app.core
notes = []


def point_on_screen(widget):
    """Where the middle of a widget is on the real screen, in the screen's own pixels."""
    import ctypes
    from ctypes import wintypes
    okp, p = widget.compute_point(app.win, Graphene.Point().init(widget.get_width() / 2, widget.get_height() / 2))
    sx, sy = app.win.get_surface_transform()
    surf = app.win.get_surface()
    scale = surf.get_scale() if hasattr(surf, "get_scale") else surf.get_scale_factor()
    pt = wintypes.POINT(int((p.x + sx) * scale), int((p.y + sy) * scale))
    hwnd = plat.window_handle(app.win)
    ctypes.windll.user32.ClientToScreen(wintypes.HWND(hwnd), ctypes.byref(pt))
    return pt.x, pt.y


def click(widget):
    import ctypes
    u = ctypes.windll.user32
    x, y = point_on_screen(widget)
    u.SetForegroundWindow(ctypes.c_void_p(plat.window_handle(app.win)))
    u.SetCursorPos(x, y); time.sleep(0.12)
    u.mouse_event(2, 0, 0, 0, 0); time.sleep(0.05); u.mouse_event(4, 0, 0, 0, 0)
    return x, y


def key(vk):
    import ctypes
    u = ctypes.windll.user32
    u.keybd_event(vk, 0, 0, 0); time.sleep(0.04); u.keybd_event(vk, 0, 2, 0)


# ---------------------------------------------------------------- the steps
@step(800)
def start():
    group("start")
    o = core().notify
    core().notify = lambda text, kind="info", *a, **k: (notes.append((kind, text)), o(text, kind, *a, **k))[1]
    d = Gdk.Display.get_default(); r = app.win.get_renderer()
    print("display", type(d).__name__, "| renderer", type(r).__name__ if r else None, "| GTK", f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
          "| window", app.win.get_width(), "x", app.win.get_height(), "| scale", app.win.get_scale_factor(), flush=True)
    ok(app.win.get_visible() and app.win.get_width() > 600, "the window is up")
    # The typefaces: every weight has to come with the letter widths it was drawn with. (Windows' text system gives a variable
    # font's bold letters the widths of its thinnest weight, which is why the Windows version carries one file per weight.)
    designed = {"Nunito Semi-Bold": 136, "Nunito Bold": 139, "Nunito Ultra-Bold": 146, "Quicksand Bold": 147}
    wide = {}
    for face in designed:
        lay = app.win.create_pango_layout("Forget missing tracks")
        lay.set_font_description(Pango.FontDescription.from_string(face + " 14px"))
        wide[face] = lay.get_pixel_size()[0]
    print("text widths:", ", ".join(f"{k}: {wide[k]} (drawn for {designed[k]})" for k in designed), flush=True)
    ok(all(abs(wide[k] - designed[k]) <= designed[k] * 0.035 for k in designed), "bold words are as wide as their letters were drawn, not squeezed", str(wide))
    if W.WIN:
        import ctypes
        aw = ctypes.c_int(-1)
        try:
            ctypes.windll.shcore.GetProcessDpiAwareness(None, ctypes.byref(aw))
        except Exception as e:
            print("dpi awareness:", e, flush=True)
        dpi = ctypes.windll.user32.GetDpiForSystem()
        xft = Gtk.Settings.get_default().get_property("gtk-xft-dpi") / 1024
        print(f"Windows' scaling: {dpi} dots per inch ({round(dpi / 96 * 100)} %) | awareness {aw.value} | GTK draws at scale {app.win.get_scale_factor()} | text at {xft:.0f} dots per inch", flush=True)
        ok(aw.value in (1, 2), "Windows lets Mewsic draw at the screen's own sharpness, instead of blowing up a smaller picture", f"{aw.value} (0 would be: blown up)")
        want = os.environ.get("MEWSIC_TEST_SCALED")
        from mew import uiscale
        if want:
            ok(round(dpi / 96 * 100) == int(want), f"this run is on a screen set to {want} %", f"{dpi} dots per inch")
            step = app.win.get_scale_factor()
            ok(abs(step * uiscale.F - int(want) / 100) < 0.03, f"everything is shown {int(want) / 100:g} times as large: GTK's whole step ({step}) times what Mewsic adds ({uiscale.F:g})", f"{step} x {uiscale.F}")
        else:
            ok(uiscale.F == 1.0 or dpi != 96, "at 100 % nothing is made larger", f"factor {uiscale.F} at {dpi} dots per inch")
        import ctypes.wintypes as wt
        hwnd = plat.window_handle(app.win)
        cls = ctypes.create_unicode_buffer(64); ctypes.windll.user32.GetClassNameW(wt.HWND(hwnd), cls, 64)
        ok(bool(hwnd) and cls.value == "gdkSurfaceToplevel", "Mewsic knows its own window among those Windows lists for it", f"{hwnd} {cls.value!r}")
    ok(getattr(app, "welcome", None) is None, "no first-start setup, since settings were there")


until("the test collection is read in", lambda: not core().scanner.running and core().db.val("SELECT COUNT(*) FROM tracks") == len(E["tracks"]), 60000)


@step(1500)
def looks():
    group("looks")
    try:
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import PangoCairo
        fams = {f.get_name() for f in PangoCairo.FontMap.get_default().list_families()}
        ok({"Nunito", "Quicksand"} <= fams, "Mewsic's own typefaces are in use", f"{len(fams)} families; Nunito {'Nunito' in fams}, Quicksand {'Quicksand' in fams}")
    except Exception as e:
        ok(False, "typefaces", str(e))
    icons = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
    ok(icons.has_icon("mew-play-symbolic") and icons.has_icon("mew-dice-symbolic"), "Mewsic's own icons are found")
    ok(core().db.val("SELECT COUNT(*) FROM albums") >= E["albums"], "the albums are there", str(core().db.val("SELECT COUNT(*) FROM albums")))
    app.nav("albums") if "albums" in app.pages else None
    shot("albums")


until("small copies of the covers have been made by the helper", lambda: len([f for f in os.listdir(app.art.dir) if f.endswith(".jpg")]) >= 2, 25000)


@step(600)
def random_albums():
    group("random albums")
    ok(app.art.helper.pil is True, "the cover helper runs, with Pillow", str(app.art.helper.pil))
    shot("albums_with_covers")
    core().play_random_albums(3)


until("random albums: something is playing", lambda: core().player.state == "playing" and core().current() is not None, 15000)


@step(1200)
def after_random():
    by_qid = {i["qid"]: i for i in core().items}
    q = [by_qid[x] for x in core().order if x in by_qid]
    albums = []
    for it in q:
        a = it["t"].get("album")
        if not albums or albums[-1] != a:
            albums.append(a)
    ok(len(set(albums)) == len(albums) and 2 <= len(albums) <= 3, "the queue holds whole albums, each one in one piece", f"{albums}")
    by_album = {}
    for it in q:
        by_album.setdefault(it["t"].get("album"), []).append(it["t"].get("trackno"))
    ok(all(v == sorted(v) for v in by_album.values()), "and every album runs from its first song to its last", str(by_album))
    ok(core().player.position() > 0.3, "sound is running", f"{core().player.position():.2f} s")
    print("notices so far:", notes[-3:], flush=True)
    app.nav("queue") if "queue" in app.pages else None


@step(900)
def queue_shot():
    shot("queue_after_random_albums")
    app.nav("now")


@step(1500)
def now_playing():
    group("now playing")
    shot("now_playing")
    t = core().current()["t"]
    ok(app.win.get_title().startswith(t.get("title", "")), "the window's title names the song", app.win.get_title())


if W.WIN:
    @step(300)
    def smtc_song():
        group("Windows' media controls")
        # an album whose songs have a cover, so that the picture can be looked for as well
        app.open_given([Gio.File.new_for_path(W.music(x["rel"])) for x in E["tracks"] if x["album"] == "Harbor Lights"])

    until("an album with a cover is put on for this", lambda: core().current() is not None and core().current()["t"].get("title") == "Low Tide" and core().player.state == "playing", 12000)
    # (the cover's small copy may still be in the making when the song starts: Mewsic hands it over when it is there)
    until("Mewsic hands Windows the song's cover as well", lambda: bool(getattr(app, "smtc", None) and app.smtc.shown and app.smtc.shown[4] and os.path.isfile(app.smtc.shown[4])), 9000)

    @step(600)
    def smtc_inside():
        s = getattr(app, "smtc", None)
        if not ok(s is not None and bool(s.ctl), "Mewsic is connected to Windows' media controls", getattr(s, "error", "no object") if s is not None else "not created"):
            return
        rb = attempt("reading back", s.read_back)
        t = core().current()["t"]
        if rb:
            print("read back:", rb, flush=True)
            ok(rb["status"] == 3 and rb["title"] == t.get("title") and rb["artist"] == t.get("artist") and rb["next"] == 1 and rb["updater"].endswith("DisplayUpdater"),
               "Windows holds the song's title and artist, and that it is playing", str(rb))
        core().toggle()

    until("pausing in Mewsic is seen by Windows", lambda: core().player.state == "paused" and app.smtc.ctl and app.smtc.read_back()["status"] == 4, 6000)

    @step(300)
    def smtc_outside():
        # Mewsic stays paused while the other program looks: the songs are a few seconds long and would change by themselves
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "smtc_check.ps1")
        out = os.path.join(W.RESULTS, "smtc_outside.txt")
        app._ps = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script, "-Out", out], creationflags=0x08000000)
        app._title_then = core().current()["t"].get("title")
        app._ps_out = out
        app._before = (core().player.state, core().current()["qid"])

    until("the outside check of the media controls has finished", lambda: app._ps.poll() is not None, 60000)

    @step(500)
    def smtc_result():
        txt = open(app._ps_out, encoding="utf-8", errors="replace").read() if os.path.exists(app._ps_out) else ""
        print("--- what another program sees of Mewsic through Windows' media controls ---\n" + txt + "---", flush=True)
        t_now = core().current()
        if "NOAPI" in txt:
            print("NOTE this Windows has no interface for looking at media sessions from outside; the inside check above stands alone", flush=True)
            return
        import re
        lines = [l.strip() for l in txt.splitlines()]
        ok(any(l.startswith("FOUND session") for l in lines), "another program finds Mewsic among Windows' media sessions")
        if any(l.startswith("UNNAMED") for l in lines):
            print("NOTE on this Windows the media controls name the song but not the app it comes from (Windows 11 says Mewsic)", flush=True)
        ok(f"TITLE={app._title_then}" in lines and "ARTIST=Ada Quill" in lines and "ALBUM=Harbor Lights" in lines, "and reads title, artist and album there",
           "; ".join(l for l in lines if l.startswith(("TITLE", "ARTIST", "ALBUM", "STATUS"))))
        m = re.search(r"^THUMB=(\d+) bytes (\w+)", txt, re.M)
        ok(bool(m) and int(m.group(1)) > 500 and m.group(2) in ("jpeg", "png"), "and gets the cover as a picture", "; ".join(l for l in lines if l.startswith("THUMB")))
        late = re.search(r"^THUMBWAIT=(\d+)", txt, re.M)
        if late and int(late.group(1)) > 0:
            print(f"NOTE the cover was not in Windows' media panel at the other program's first look; it was {int(late.group(1))} ms later" if m else
                  f"NOTE the cover did not reach Windows' media panel within {int(late.group(1))} ms of the other program's first look", flush=True)
        ok("PAUSED-BY-KEY ok" in lines, "a press of 'pause' from outside pauses Mewsic")
        ok("PLAYING-BY-KEY ok" in lines, "a press of 'play' starts it again")
        ok("NEXT-BY-KEY ok" in lines and t_now and t_now["t"].get("title") == "Salt and Rope", "a press of 'next' goes to the next song", f"{app._before} -> {(core().player.state, t_now and t_now['t'].get('title'))}")
        ok(app.smtc.handler.calls >= 3, "Mewsic counted those presses", str(app.smtc.handler.calls))

    @step(300)
    def music_on_again():
        core().play_random_albums(5)          # enough music for the rest of the tour

    until("random albums are on again", lambda: core().player.state == "playing" and len(core().items) > 8, 15000)

    @step(400)
    def mouse():
        group("a real mouse click and real key presses")
        before = core().player.state
        b = app.bar.play if hasattr(app.bar, "play") else None
        if b is None:
            print("NOTE the play button was not found under the name this test knows", [n for n in dir(app.bar) if not n.startswith("_")][:40], flush=True)
            return
        app._click_at = click(b); app._state_before = before

    until("a click on the play button, made with the real mouse, pauses or plays", lambda: getattr(app, "_state_before", None) is None or core().player.state != app._state_before, 5000)

    @step(300)
    def space():
        app.win.set_focus(None)
        app._state_before = core().player.state
        key(0x20)

    until("the space bar, pressed for real, does the same", lambda: core().player.state != app._state_before, 5000)

    @step(300)
    def media_key():
        if core().player.state != "playing":
            core().toggle()
        app._presses = app.smtc.handler.calls if getattr(app, "smtc", None) else 0
        app._state_before = "playing"

    @step(700)
    def media_key2():
        key(0xB3)                    # the keyboard's play/pause key

    @step(1500)
    def media_key3():
        got = (app.smtc.handler.calls if getattr(app, "smtc", None) else 0) > app._presses
        if got:
            ok(core().player.state == "paused", "the keyboard's own play/pause key reaches Mewsic", core().player.state)
        else:
            print("NOTE the keyboard's play/pause key did not arrive here: on this machine nothing routes media keys (Windows Server); the outside check above covers the same path", flush=True)
        if core().player.state != "playing":
            core().toggle()


def icons_in(w):
    """The names of the icons in it that can be seen."""
    out, kids = [], [w]
    while kids:
        k = kids.pop(0)
        if isinstance(k, Gtk.Image) and k.get_icon_name() and k.get_mapped():
            out.append(k.get_icon_name())
        k = k.get_first_child()
        while k is not None:
            kids.append(k); k = k.get_next_sibling()
    return out


@step(500)
def sound_button():
    group("the sound button")
    th = Gtk.IconTheme.get_for_display(app.win.get_display())
    ok(all(th.has_icon(f"mew-{n}-symbolic") for n in ("tone", "level", "viz")), "its icons and the visualizer's are there")
    app._lev, app._tone = core().settings.get("leveling_mode"), core().settings.get("tone_on")
    core().settings.set("leveling_mode", "auto"); core().settings.set("tone_on", False)


@step(500)
def sound_leveled():
    b = app.bar.sound
    ok(icons_in(b.get_child()) == ["mew-tone-symbolic", "mew-level-symbolic"] and "dB" not in b.get_tooltip_text(), "leveling on: the bars, and the icon for leveling beside them; no number", str(icons_in(b.get_child())))
    b.emit("clicked")


@step(900)
def sound_menu():
    pop = app._kept_pops["sound"][0]
    ok(pop.get_visible() and app._gain_note.get_mapped() and app._gain_note.get_label() == ((core().player.current or {}).get("note") or "Nothing playing"), "its menu opens, and says there what leveling does to this song", app._gain_note.get_label())
    shot("sound_menu"); pop.popdown(); core().settings.set("leveling_mode", "off")


@step(700)
def sound_plain():
    b = app.bar.sound
    ok(icons_in(b.get_child()) == ["mew-tone-symbolic"] and "on" not in b.get_css_classes(), "leveling off: the bars alone, not lit", str(icons_in(b.get_child())))
    core().settings.set("leveling_mode", app._lev); core().settings.set("tone_on", app._tone)


@step(500)
def themes_():
    group("themes")
    app._themes = ["winterbirch", "synthwave", "serotonin", "deepwood", "parchment"]


for name in ["winterbirch", "synthwave", "serotonin", "deepwood", "parchment"]:
    def make(name=name):
        def apply():
            app.nav("albums") if "albums" in app.pages and name in ("winterbirch", "deepwood") else None
            app.pick_theme(name)                 # as the palette button does it: the theme of the person, which stays when the song changes
        apply.__name__ = "theme_" + name
        def picture():
            ok(themes.canonical(app.theme) == name, f"theme {name} is on")
            shot("theme_" + name)
        picture.__name__ = "shot_" + name
        return apply, picture
    a, p = make()
    todo.append(("do", 350, a)); todo.append(("do", 900, p))


# ---- the themes that take their colors from the cover that plays (2.3)
def css_color(name, w=None):
    """A named color as the stylesheet has it now; None where this GTK cannot be asked that way."""
    try:
        found, c = (w or app.win).get_style_context().lookup_color("mew_" + name)
    except Exception:
        return None
    return "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255)) if found else None


def written(w=None):
    """The color of the window's writing as GTK works it out from the stylesheet."""
    c = (w or app.win).get_color()
    return "#%02x%02x%02x" % (round(c.red * 255), round(c.green * 255), round(c.blue * 255))


def cover_albums():
    """(ids of the albums that have a cover, in the files or beside them; ids of those that have none)"""
    rows = core().db.q("SELECT id, art_src FROM albums ORDER BY id")
    return [r["id"] for r in rows if r["art_src"]], [r["id"] for r in rows if not r["art_src"]]


# ---- the theme that takes its colors from the desktop (2.4.2)
def desktop_is(dark, accent):
    """Windows: changed as its own Settings do it. Elsewhere Mewsic is told as if the desktop had answered."""
    if W.WIN:
        app._desk.set(dark, accent)
    else:
        app._on_desktop((dark, accent, False))


def dressed(dark, accent):
    from mew import housecat
    if W.WIN and not app._desk.still(dark, accent):
        return False
    want = housecat.palette((dark, accent, False))
    return written() == want["text"] and css_color("fill") in (None, want["fill"]) and css_color("bg0") in (None, want["bg0"])


def sides():
    """What the desktop says, and what Mewsic has heard."""
    return f"| the desktop: {app._desk.says() if W.WIN else '-'} | Mewsic: {core().settings.get('desktop_look')}, text {written()}, listening {bool(app.desktop and app.desktop.listening)}"


@step(500)
def housecat_on():
    group("the theme that follows the desktop")
    if W.WIN:
        import deskcolors
        app._desk = deskcolors.Desktop()
    app.pick_theme("housecat")


@step(900)
def housecat_asked():
    ok(app.theme == "housecat" and app.desktop.wanted and (app.desktop.listening or not W.WIN), "Housecat is on, and listens to the desktop")
    desktop_is(False, "#0078d7")


until("the desktop turns light and blue, and the window with it", lambda: dressed(False, "#0078d7"), 8000, sides)


@step(900)
def housecat_light():
    shot("housecat_light"); desktop_is(True, "#850000")


until("the desktop turns dark and red, and the window with it", lambda: dressed(True, "#850000"), 8000, sides)


@step(900)
def housecat_dark():
    shot("housecat_dark"); app.pick_theme("aurora")


@step(500)
def housecat_off():
    ok(not app.desktop.wanted and app.desktop.listening is None, "another theme: it does not listen any more")
    if W.WIN:
        app._desk.back()


@step(500)
def copycat_start():
    group("the themes that follow the cover")
    from mew import copycat
    app._cc = {"have": cover_albums()[0], "none": cover_albums()[1], "rest": copycat.palette(None), "n": getattr(app, "recolored", 0)}
    ok(len(app._cc["have"]) >= 2 and len(app._cc["none"]) >= 1, "(the collection has albums with a cover and without)", f"{len(app._cc['have'])} with, {len(app._cc['none'])} without")
    core().settings.set("shuffle", False)
    core().play_tracks(core().db.album_tracks(app._cc["none"][0]))
    app.pick_theme("copycat")


until("Copycat Prowl is on, and with an album that has no cover it is charcoal and silver", lambda: app.theme == "copycat" and themes.tone() is None and themes.get("copycat")["bg1"] == app._cc["rest"]["bg1"], 6000)


@step(300)
def copycat_first():
    c = css_color("bg1")
    ok(written() == app._cc["rest"]["text"], "the window is written in those colors", f"{written()} for {app._cc['rest']['text']}")
    if c is None:
        print("NOTE this GTK does not let a stylesheet color be asked for by name: the colors are checked through the writing only", flush=True)
    else:
        ok(c == app._cc["rest"]["bg1"], "and the stylesheet has them", f"{c} for {app._cc['rest']['bg1']}")
    app._cc["css"] = app.css; app._cc["epoch"] = app.art.epoch
    core().play_tracks(core().db.album_tracks(app._cc["have"][0]))


until("an album with a cover is put on: the theme takes a color from it", lambda: themes.tone() is not None and core().current() is not None, 15000)


@step(500)
def copycat_colored():
    from mew import copycat
    t, th = themes.tone(), themes.get("copycat")
    app._cc["first"] = dict(th)
    ok(th["bg1"] == copycat.palette(t)["bg1"] and th["bg1"] != app._cc["rest"]["bg1"], "the theme has the colors the rules give for that cover", f"tone {t}, side menu {th['bg1']}")
    ok(copycat.check(th) == [], "they read well", "; ".join(copycat.check(th)))
    ok(written() == th["text"] and css_color("bg1") in (None, th["bg1"]), "the window is drawn in them", f"{written()} for {th['text']}, {css_color('bg1')} for {th['bg1']}")
    ok(app.css is app._cc["css"] and app.art.epoch == app._cc["epoch"] and getattr(app, "recolored", 0) > app._cc["n"], "only the colors were handed over: the rules were not read again, no stand-in cover drawn again",
       f"handed over {getattr(app, 'recolored', 0) - app._cc['n']} time(s)")
    shot("copycat")
    app._cc["left"] = list(app._cc["have"][1:]); app._cc["since"] = 0.0


def other_colors():
    """Put on the albums that have a cover, one after the other, until one brings other colors (two albums can share a picture)."""
    cc = app._cc
    if themes.tone() is not None and themes.get("copycat")["bg1"] != cc["first"]["bg1"]:
        return True
    if cc["left"] and time.time() - cc["since"] > 3.0:
        cc["since"] = time.time(); core().play_tracks(core().db.album_tracks(cc["left"].pop(0)))
    return False


until("an album with another cover gives other colors", other_colors, 20000)


@step(500)
def copycat_second():
    th = themes.get("copycat")
    ok(written() == th["text"] and css_color("bg1") in (None, th["bg1"]), "and the window is drawn in them", f"{written()} for {th['text']}")
    shot("copycat_next_album")
    app.pick_theme("copycatdusk")


@step(900)
def copycat_dusk():
    from mew import copycat
    th = themes.get("copycatdusk")
    L = lambda k: copycat.lch(copycat.unhex(th[k]))[0]
    ok(app.theme == "copycatdusk" and th["bg1"] == copycat.palette(themes.tone(), "dusk")["bg1"] and written() == th["text"], "Copycat Pounce: the same cover's colors, a shade lighter", f"side menu {th['bg1']}")
    ok(max(L(k) for k in ("bg0", "bg1", "bg2", "bg3", "line")) <= copycat.CEILING and L("text") > 0.9 and copycat.check(th) == [], "still dark, with light writing that reads well",
       f"lightest ground {max(L(k) for k in ('bg0', 'bg1', 'bg2', 'bg3', 'line')):.3f}")
    shot("copycat_pounce")
    # A cover with two clear colors, whatever the samples have: the small copy of the playing cover is replaced by a
    # picture that is blue with a third of red, and the cover is read again, the way it is read when an album starts.
    from gi.repository import GdkPixbuf
    a = app.album_row(core().current()["t"]["album_id"])
    name = app.art.album_name(a) + "_s"
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 112, 112)
    pb.fill(0x1f5fd0ff); pb.new_subpixbuf(0, 76, 112, 36).fill(0xd8283cff)
    pb.savev(os.path.join(app.art.dir, name + ".jpg"), "jpeg", ["quality"], ["95"])
    app.art.have.add(name); app.art.tones.pop(app.art.album_key(a), None)
    app.sync_theme()


until("the cover is read again, and it has two colors now", lambda: themes.tone() is not None and len(themes.tone()) >= 5 and themes.tone()[3] is not None, 6000)


@step(400)
def copycat_two_colors():
    from mew import copycat
    t, th = themes.tone(), themes.get("copycatdusk")
    hue = lambda x: copycat.lch(copycat.unhex(x))[2]
    ok(abs(t[0] - 262) < 14 and abs((t[3] - 22 + 180) % 360 - 180) < 14, "blue is its main color (there is more of it), red its second", f"tone {t}")
    ok(th == {**th, **copycat.palette(t, "dusk")} and abs(hue(th["fill"]) - t[0]) < 14 and copycat.lch(copycat.unhex(th["accent2"]))[1] < 0.02 and written() == th["text"],
       "Copycat Pounce takes one color from it: blue all through, with silver beside it", f"button {th['fill']}, second accent {th['accent2']}")
    app._cc["pounce"] = dict(th)
    app.pick_theme("copycattabby")


@step(900)
def copycat_tabby():
    from mew import copycat
    th, t, one = themes.get("copycattabby"), themes.tone(), app._cc["pounce"]
    hue = lambda x: copycat.lch(copycat.unhex(x))[2]
    off = lambda x, h: abs((hue(x) - h + 180) % 360 - 180)
    want = copycat.palette(t, "dusk", True)
    ok(app.theme == "copycattabby" and all(th[k] == want[k] for k in want) and written() == th["text"] and css_color("fill") in (None, th["fill"]),
       "Copycat Tabby: the colors the rules give for this cover with two colors, and the window is drawn in them", f"tone {t}, button {th['fill']}")
    ok(all(th[k] == one[k] for k in ("bg0", "bg1", "bg2", "bg3", "line", "text", "dim")), "its ground and its plain writing are Pounce's: the cover's main color, blue")
    ok(all(th[k] != one[k] and off(th[k], t[3]) < 14 for k in ("accent", "accent_text", "heart", "fill")) and off(th["accent2"], t[0]) < 14,
       "everything that is highlighted is in its second color, red: what is marked, the hearts, the play button and the sliders", f"marked {th['accent']} in place of {one['accent']}, button {th['fill']} in place of {one['fill']}")
    ok(copycat.check(th) == [], "it reads well", "; ".join(copycat.check(th)))
    shot("copycat_tabby")
    app.pick_theme("copycatcalico")


@step(900)
def copycat_calico():
    from mew import copycat
    th = themes.get("copycatcalico")
    want = copycat.palette(themes.tone(), "dark", True)
    ok(app.theme == "copycatcalico" and all(th[k] == want[k] for k in want) and written() == th["text"] and copycat.check(th) == [], "Copycat Calico: the same on the deeper ground", f"side menu {th['bg1']}")
    names = [themes.short(k) for k in themes.ORDER[:4]]
    ok(names == ["Copycat Prowl", "Copycat Pounce", "Copycat Calico", "Copycat Tabby"] and all(themes.follows(k) for k in themes.ORDER[:4]), "the four are first in the list of themes, under their names", ", ".join(names))
    shot("copycat_calico")
    # A cover with one color only: the same small copy, all blue now.
    from gi.repository import GdkPixbuf
    a = app.album_row(core().current()["t"]["album_id"])
    name = app.art.album_name(a) + "_s"
    pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 112, 112)
    pb.fill(0x1f5fd0ff)
    pb.savev(os.path.join(app.art.dir, name + ".jpg"), "jpeg", ["quality"], ["95"])
    app.art.tones.pop(app.art.album_key(a), None)
    app.sync_theme()


until("the cover is read again, and it has one color now", lambda: themes.tone() is not None and themes.tone()[3] is None and abs(themes.tone()[0] - 262) < 14, 6000)


@step(500)
def copycat_one_color():
    from mew import copycat
    t, th = themes.tone(), themes.get("copycatcalico")
    hue = lambda x: copycat.lch(copycat.unhex(x))[2]
    one, want = copycat.palette(t, "dark"), copycat.palette(t, "dark", True)
    ok(app.theme == "copycatcalico" and all(th[k] == want[k] for k in want) and written() == th["text"] and css_color("accent") in (None, th["accent"]),
       "a cover with one color, in Copycat Calico: the colors the rules give for it, and the window is drawn in them", f"tone {t}, marked {th['accent']}")
    ok(all(th[k] == one[k] for k in ("bg0", "bg1", "bg2", "bg3", "line", "text", "dim")) and all(th[k] != one[k] and 60 <= hue(th[k]) <= 95 for k in ("accent", "accent_text", "heart", "fill")),
       "it is not Copycat Prowl again: the ground is the cover's blue as there, and everything that is highlighted is gold", f"marked {th['accent']} (Prowl has {one['accent']}), button {th['fill']} (Prowl has {one['fill']})")
    ok(copycat.check(th) == [], "it reads well", "; ".join(copycat.check(th)))
    silver = copycat.unhex(copycat.palette(None, "dark")["accent"])
    ok(all(abs(a - b) < 0.002 for a, b in zip(app.palette()[0][:3], silver)), "stand-in covers stay charcoal and silver under Calico (in its gold they would be tan tiles)", str(tuple(round(v, 3) for v in app.palette()[0][:3])))
    shot("copycat_calico_one_color")
    app.pick_theme("copycat")


@step(900)
def copycat_prowl_again():
    from mew import copycat
    t, th = themes.tone(), themes.get("copycat")
    hue = lambda x: copycat.lch(copycat.unhex(x))[2]
    ok(app.theme == "copycat" and th == {**th, **copycat.palette(t)} and abs(hue(th["accent"]) - t[0]) < 14 and abs(hue(th["fill"]) - t[0]) < 14 and written() == th["text"],
       "Copycat Prowl on the same cover: blue all through", f"marked {th['accent']}, button {th['fill']}")


class Mail:
    """News for the window from another thread, ten times a second, as the player and the scanner send it: how long does it
    take to get through while something draws all the time?"""

    def __init__(self):
        self.on, self.sent, self.took = True, 0, {"low": [], "normal": []}
        threading.Thread(target=self._send, daemon=True).start()

    def _send(self):
        while self.on:
            self.sent += 1
            for kind, prio in (("low", GLib.PRIORITY_DEFAULT_IDLE), ("normal", GLib.PRIORITY_DEFAULT)):
                GLib.idle_add(lambda kind=kind, t=time.monotonic(): self.took[kind].append(time.monotonic() - t) and False, priority=prio)
            time.sleep(0.1)

    def arrived(self, who):
        self.on = False
        low, normal = (max(self.took[k] or [99.0]) for k in ("low", "normal"))
        ok(len(self.took["low"]) >= self.sent - 5 and low < normal + 1.0, f"news gets through while {who} moves",
           f"{len(self.took['low'])} of {self.sent}, the slowest after {low * 1000:.0f} ms (at normal priority {normal * 1000:.0f} ms)")


@step(300)
def viz():
    group("visualizers")
    app.pick_theme("aurora")
    app.nav("now", tab="viz")
    first = next(s[0] for s in N().scenes if s[0] not in ("favs", "milk"))
    N()._set_scene(first)
    app._scene = first


@step(600)
def viz_count():
    N().viz_rates()                  # from here on its frames are counted
    app._mail = Mail()


@step(2500)
def viz_shot():
    r = N().viz_rates()
    ok(N().viz_live(), f"the visualizer '{app._scene}' is drawing", str(r))
    app._mail.arrived(f"the visualizer '{app._scene}'")
    if r[1] > 0:
        print(f"drawing speed: {r[0]:.0f} of the {r[1]:.0f} pictures a second that were due, in a window of {app.win.get_width()} x {app.win.get_height()} dots ({type(app.win.get_renderer()).__name__})", flush=True)
    shot("visualizer")
    if N().mc is None:
        ok(False, "MilkDrop is available") if (W.WIN or NEED_GL) else print("NOTE MilkDrop is not part of this run", flush=True)
        return
    N()._set_scene("milk")


@step(6000)
def milk_shot():
    n = N()
    if n.mc is None:
        return
    err = n._milk_err
    eng = n.milk.engine if n.milk is not None else None
    print("MilkDrop:", "error: " + str(err) if err else "", "| view", n.milk is not None, "| engine", eng is not None, "| running", bool(n.milk and n.milk.running),
          "| preset", n.mc.name(n.mc.current()) if n.mc else "", flush=True)
    good = err is None and eng is not None and bool(n.milk.running)
    if good or NEED_GL:
        ok(good, "MilkDrop draws (the engine started in Mewsic's window and a preset is running)", str(err or ""))
        if good:
            try:
                ver = eng.lib.projectm_get_version_string(); import ctypes
                print("projectM", ctypes.string_at(ver).decode() if ver else "?", flush=True)
            except Exception as e:
                print("projectM version:", e, flush=True)
    else:
        print("NOTE MilkDrop could not start on this machine (no usable OpenGL here):", err, flush=True)
    shot("milkdrop")
    if good:
        n.mc.next() if hasattr(n.mc, "next") else None


@step(2500)
def milk_shot2():
    n = N()
    if n.mc is not None and n.milk is not None and n._milk_err is None:
        ok(n.milk.engine is not None and n.milk.engine.failed is None, "another preset loads from the pack", f"{n.mc.name(n.mc.current())}; {n.milk.engine.failed if n.milk.engine else ''}")
        shot("milkdrop_next_preset")
    first = next(s[0] for s in n.scenes if s[0] not in ("favs", "milk"))
    n._set_scene(first)
    app.nav("now")


def find_all(x, cls, out=None):
    out = [] if out is None else out
    if isinstance(x, cls):
        out.append(x)
    c = x.get_first_child()
    while c is not None:
        find_all(c, cls, out); c = c.get_next_sibling()
    return out


@step(500)
def lists_and_hints():
    group("what opens over the window: the theme list, a hint")
    app.nav("albums")
    app.theme_popover(app.theme_btn)


@step(900)
def theme_list_shot():
    pops = [x for x in find_all(app.win, Gtk.Popover) if x.get_visible()]
    ok(bool(pops), "the palette button's list of themes opens")
    shot("theme_list")
    if pops:
        sf = pops[0].get_surface()          # a list like this is a small window of its own, placed against the main one
        px, py, pw, ph = sf.get_position_x(), sf.get_position_y(), sf.get_width(), sf.get_height()
        print(f"theme list: {pw} x {ph} at {px}, {py} against a window of {app.win.get_width()} x {app.win.get_height()}", flush=True)
        ok(pw > 200 and ph > 150 and -40 <= px <= app.win.get_width() and -40 <= py <= app.win.get_height(), "and sits against the window, at a size one can read", f"{pw}x{ph} at {px},{py}")
        ok(ph <= app.win.get_height() + 40, "and is not taller than the window", f"{ph} in {app.win.get_height()}")
        for x in pops:
            x.popdown()


if W.WIN:
    @step(500)
    def hint():
        import ctypes
        x, y = point_on_screen(app.theme_btn)
        ctypes.windll.user32.SetCursorPos(x, y - 3); time.sleep(0.15); ctypes.windll.user32.SetCursorPos(x, y)

    @step(1800)
    def hint_shot():
        import ctypes
        shot("hint_under_the_mouse")
        ctypes.windll.user32.SetCursorPos(40, 400)


@step(400)
def bars_begin():
    group("scrollbars stay where they are")
    core().play_random_albums(5)
    app.nav("queue")


@step(1200)
def bars_place():
    """The mouse is put on the queue's list while a song plays: first it lies still, then it moves about. GTK's own scrollbars fade
    in when the pointer moves and out again two seconds later, whether it is still moving or not, and are back at the next movement.
    On Wayland GTK also takes every new layout of the window for a movement, and a playing song's clock makes four a second. Either
    way they come and go every two seconds or so. Mewsic's have to stay put. Afterwards the same is watched with GTK's own."""
    import math
    sws = [x for x in find_all(app.win, Gtk.ScrolledWindow)
           if x.get_mapped() and x.get_vscrollbar().get_mapped() and x.get_vadjustment().get_upper() > x.get_vadjustment().get_page_size() + 1]
    app._watch = None
    if not sws:
        print("NOTE nothing scrolls on the queue's page here, so its scrollbar could not be watched", flush=True)
        return
    sw = max(sws, key=lambda x: x.get_width() * x.get_height())
    w = app._watch = {"bar": sw.get_vscrollbar(), "seen": [], "moves": 0, "unmapped": 0, "wander": False, "n": 0, "t0": time.monotonic(), "o0": 1.0}
    m = Gtk.EventControllerMotion(); m.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    m.connect("motion", lambda *_: w.__setitem__("moves", w["moves"] + 1))
    app.win.add_controller(m)
    w["bar"].connect("unmap", lambda *_: w["seen"].append((time.monotonic(), 0.0)) or w.__setitem__("unmapped", w["unmapped"] + 1))
    w["bar"].connect("map", lambda b: w["seen"].append((time.monotonic(), b.get_opacity())))
    w["bar"].connect("notify::opacity", lambda b, _p: w["seen"].append((time.monotonic(), b.get_opacity())))      # every change, however short

    def begin():
        w["seen"] = []; w["t0"] = time.monotonic(); w["o0"] = w["bar"].get_opacity() if w["bar"].get_mapped() else 0.0

    def rest():
        """The real mouse comes to lie on the list. What it took to get there is not counted."""
        w["wander"] = False
        if W.WIN:
            import ctypes
            x, y = point_on_screen(sw)
            ctypes.windll.user32.SetCursorPos(x - 6, y - 6); time.sleep(0.1); ctypes.windll.user32.SetCursorPos(x, y)
        GLib.timeout_add(500, lambda: (begin(), w.__setitem__("moves", 0)) and False)

    def move():
        """The real mouse goes round and round on the list, a little at a time."""
        w["wander"] = True; w["moves"] = 0
        begin()
        if not W.WIN:
            return
        import ctypes
        cx, cy = point_on_screen(sw)

        def one():
            if not w["wander"]:
                return False
            w["n"] += 1
            ctypes.windll.user32.SetCursorPos(int(cx + 16 * math.cos(w["n"] * 0.3)), int(cy + 10 * math.sin(w["n"] * 0.3)))
            return True
        GLib.timeout_add(50, one)
    w["rest"], w["move"] = rest, move
    rest()


def bars_seen(w):
    """What the bar did since the watch began: how often it went away (began to fade, or was taken off), how often it came back,
    the longest time it was less than fully there in milliseconds, and how long the watch was in seconds."""
    now = time.monotonic(); went = back = 0; longest = 0.0; since = None if w["o0"] >= 0.99 else w["t0"]; o = w["o0"]
    for t, v in w["seen"]:
        if o >= 0.99 > v:
            went += 1; since = t
        elif v >= 0.99 > o:
            back += 1
            if since is not None:
                longest = max(longest, t - since); since = None
        o = v
    if since is not None and went:
        longest = max(longest, now - since)
    return went, back, round(longest * 1000), now - w["t0"]


@step(6800)
def bars_still():
    w = getattr(app, "_watch", None)
    if not w:
        return
    went, _back, _ms, secs = bars_seen(w)
    w["still"] = secs
    ok(core().player.state == "playing", "a song is playing meanwhile", core().player.state)
    ok(went == 0 and w["o0"] >= 0.99 and w["unmapped"] == 0 and w["bar"].get_mapped(), "with the mouse lying still on a list, the list's scrollbar stays where it is",
       f"went away {went} times in {secs:.0f} s, taken off {w['unmapped']} times")
    w["move"]()


@step(6500)
def bars_moving():
    w = getattr(app, "_watch", None)
    if not w:
        return
    went, _back, _ms, secs = bars_seen(w)
    ok(went == 0 and w["o0"] >= 0.99 and w["unmapped"] == 0 and w["bar"].get_mapped(), "with the mouse moving over the list, it stays where it is as well",
       f"went away {went} times in {secs:.0f} s, taken off {w['unmapped']} times, {w['moves']} pointer motions")
    print(f"scrollbar: there for all of {w['still']:.0f} s with the mouse lying still on the list, and for all of {secs:.0f} s with it moving there"
          f" ({w['moves']} pointer motions)", flush=True)
    # the same once more with GTK's own fading scrollbars, to see what they do here
    Gtk.Settings.get_default().set_property("gtk-overlay-scrolling", True)
    w["rest"]()


@step(9000)
def bars_compare_still():
    w = getattr(app, "_watch", None)
    if not w:
        return
    went, back, ms, secs = bars_seen(w)
    print(f"for comparison: GTK's own fading scrollbar, mouse lying still: went away {went} times and came back {back} times in {secs:.0f} s"
          f" ({w['moves']} pointer motions arrived while it lay still)", flush=True)
    w["move"]()


@step(8500)
def bars_compare_moving():
    w = getattr(app, "_watch", None)
    if not w:
        return
    went, back, ms, secs = bars_seen(w)
    print(f"for comparison: GTK's own fading scrollbar, mouse moving: went away {went} times and came back {back} times in {secs:.0f} s,"
          f" for {ms} ms at the longest ({w['moves']} pointer motions)", flush=True)
    w["wander"] = False
    Gtk.Settings.get_default().set_property("gtk-overlay-scrolling", False)
    if W.WIN:
        import ctypes
        ctypes.windll.user32.SetCursorPos(40, 400)


@step(600)
def settings():
    group("settings")
    app.open_settings()


@step(1200)
def settings_shot():
    w = next((x for x in Gtk.Window.list_toplevels() if x is not app.win and x.get_visible()), None)
    ok(w is not None, "the Settings window opens")
    shot("settings")
    if w is not None:
        texts = []
        def walk(x):
            if isinstance(x, Gtk.Label):
                texts.append(x.get_label() or "")
            c = x.get_first_child()
            while c is not None:
                walk(c); c = c.get_next_sibling()
        walk(w)
        allt = "\n".join(texts)
        if W.WIN:
            ok("Windows decides which app opens a music file" in allt, "it explains opening music files the Windows way")
            ok("PipeWire" not in allt and "EasyEffects" not in allt and "pactl" not in allt and "mimeapps" not in allt, "and says nothing about Linux's sound system",
               str([t[:60] for t in texts if "PipeWire" in t or "EasyEffects" in t][:3]))
            ok("If something feels slow" not in allt, "the Linux-only performance log is not offered")
            ok("File Explorer" in allt and "file manager" not in allt, "it says File Explorer, not file manager", str([t[:70] for t in texts if "file manager" in t][:3]))
        dds = [d for d in find_all(w, Gtk.DropDown) if d.get_mapped() and d.get_sensitive()]      # (the list of outputs opens once the sound system has answered)
        app._set_win = w
        if dds:
            app._dd = dds[0]
            dds[0].grab_focus()           # brings it into view, as scrolling to it would
            return
    app._dd = None


@step(700)
def settings_list_open():
    if getattr(app, "_dd", None) is not None:
        app._dd.activate()


@step(900)
def settings_list_shot():
    w = getattr(app, "_set_win", None)
    if getattr(app, "_dd", None) is not None:
        pops = [x for x in find_all(app._dd, Gtk.Popover) if x.get_visible()]
        ok(bool(pops), "a list of choices in Settings drops down")
        shot("settings_list_open")
        for x in pops:
            x.popdown()
    if w is not None:
        w.close()


def own_dialogs():
    """Windows' own dialog windows that belong to this process and can be seen (the folder chooser is one)."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _l):
        pid = wintypes.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid() and u.IsWindowVisible(hwnd):
            cls = ctypes.create_unicode_buffer(64); u.GetClassNameW(hwnd, cls, 64)
            if cls.value == "#32770":
                n = u.GetWindowTextLengthW(hwnd); t = ctypes.create_unicode_buffer(n + 1); u.GetWindowTextW(hwnd, t, n + 1)
                found.append((int(hwnd), t.value))
        return True
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.IsWindowVisible.argtypes = [wintypes.HWND]; u.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
    u.GetWindowTextLengthW.argtypes = [wintypes.HWND]; u.GetWindowTextW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
    u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
    u.EnumWindows(each, 0)
    return found


if W.WIN:
    @step(600)
    def chooser():
        group("Windows' own folder chooser")
        app._picked = []
        app._folders_before = list(core().settings.get("library_dirs") or [])
        app.choose_folder(lambda p: app._picked.append(p), "Choose your music folder")

    until("asking for a music folder opens Windows' folder chooser", lambda: bool(own_dialogs()), 10000)

    @step(1200)
    def chooser_shot():
        import ctypes
        from ctypes import wintypes
        d = own_dialogs()
        print("chooser:", d, flush=True)
        shot("folder_chooser")
        ctypes.windll.user32.PostMessageW.argtypes = [wintypes.HWND, ctypes.c_uint, wintypes.WPARAM, wintypes.LPARAM]
        for hwnd, _t in d:
            ctypes.windll.user32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE: as if its Cancel had been pressed

    until("closed without a choice, it goes away", lambda: not own_dialogs(), 8000)

    @step(500)
    def chooser_after():
        ok(app._picked == [] and list(core().settings.get("library_dirs") or []) == app._folders_before and app.win.get_visible(), "and nothing has changed: Mewsic carries on", str(app._picked))


@step(600)
def search():
    group("search")
    app.search.set_text("Smör")


@step(1200)
def search_shot():
    shot("search")
    app.search.set_text("")
    f = Gio.File.new_for_path(W.music(next(x for x in E["tracks"] if x["title"] == "曲のタイトル")["rel"]))
    app.open_given([f])


until("a file handed to Mewsic plays at once", lambda: core().current() is not None and core().current()["t"].get("title") == "曲のタイトル" and core().player.state == "playing", 12000)


@step(300)
def rest_play():
    group("nothing runs when nothing moves")
    core().play_tracks([t for t in core().db.q("SELECT * FROM tracks ORDER BY duration DESC") if t["duration"]])


@step(1200)
def rest_on():
    ok(core().player.state == "playing" and app.bar._timer != 0, "while music plays, the bar's clock runs", f"{core().player.state}, {app.bar._timer}")
    core().toggle()


@step(2500)
def rest_off():
    ok(core().player.state == "paused" and app.bar._timer == 0, "paused, it stands still", f"{core().player.state}, {app.bar._timer}")
    core().toggle()


@step(900)
def rest_on_again():
    ok(app.bar._timer != 0, "and goes on with the music", f"{core().player.state}, {app.bar._timer}")


@step(800)
def last():
    group("closing")
    shot("opened_file")
    bad = [n for n in notes if n[0] == "warn"]
    if not NEED_GL and N()._milk_err is not None:
        # a machine without a graphics chip: that MilkDrop cannot start there is said once, and that is as it should be
        said = [n for n in bad if n[1].startswith("MilkDrop could not start")]
        ok(len(said) == 1 and "\n" not in said[0][1] and (not W.WIN or "OpenGL 3.3" in said[0][1]), "without a graphics chip, Mewsic says once and plainly why MilkDrop stays off", str(said))
        print("the page says:", (N().milk_msg.get_label() or "").replace("\n", " | "), flush=True)
        bad = [n for n in bad if n not in said]
    ok(not bad, "Mewsic had nothing to complain about along the way", str(bad[:3]))


app.connect_after("activate", lambda a: GLib.timeout_add(700, run_next))
plat.mark_running(); plat.app_identity(config.APP_ID)
t_run = time.time()
rc = app.run([sys.argv[0]])
t_close = time.time()
if app.core is not None:
    scan = app.core.scanner.thread
    if scan is not None:
        scan.join(0.3)
ok(rc == 0, "Mewsic closed in the ordinary way", f"return value {rc}")
ok(os.path.exists(os.path.join(DATA, "session.json")) or os.path.exists(os.path.join(DATA, "settings.json")), "and left its settings and session behind for next time")
W.done()
