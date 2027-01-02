"""2.2 in the window, with a real mouse and real key presses: the sleep timer's button and list, moving tracks in the
queue (drag, Alt+Up and Alt+Down, Delete, Undo), a click right after a menu was used, and the compact player.

On Windows the windows are also looked at the way Windows sees them (which one is on screen, which one is in front), and
its media controls are asked whether they still know Mewsic while only the compact player shows.

  t_compact.py           the tour; it ends by closing Mewsic from the compact player
  t_compact.py --start   afterwards, with the same data folder: Mewsic starts as the compact player
  t_compact.py --menu    only the clicks after a menu (run.ps1 uses it to measure with MEWSIC_QUIET_POPOVERS=1)"""
import os, sys, json, re, time, subprocess, threading
import wintest as W
from wintest import ok, group, attempt

START = "--start" in sys.argv
MENU_ONLY = "--menu" in sys.argv
DATA = os.environ.get("MEWSIC_DATA") or (os.path.join(os.path.dirname(W.fresh("compact-probe")), "compact-data") if START or MENU_ONLY else W.fresh("compact-data"))
os.environ["MEWSIC_DATA"] = DATA
os.makedirs(DATA, exist_ok=True)
E = W.expected()
if not os.path.exists(os.path.join(DATA, "settings.json")):
    json.dump({"library_dirs": [os.path.join(W.SAMPLES, "Music")], "welcomed": True, "starts": 5, "default_asked": True, "scan_on_start": True, "theme": "aurora",
               "window": [1380, 880, False], "art_auto": False, "lyrics_auto": False, "covers_ahead": True, "resume_play": False, "compact": START},
              open(os.path.join(DATA, "settings.json"), "w"))
SHOTS = os.path.join(W.RESULTS, "shots"); os.makedirs(SHOTS, exist_ok=True)
X11 = (not W.WIN) and bool(os.environ.get("DISPLAY")) and os.environ.get("GDK_BACKEND", "x11") != "wayland"
REAL = W.WIN or (X11 and subprocess.run(["which", "xdotool"], capture_output=True).returncode == 0)       # a real mouse and keyboard can be had

import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0"); gi.require_version("Graphene", "1.0")
from gi.repository import GLib, Gtk, Gdk, Gio, Graphene
from mew import app as A, config, place, plat, uiscale, widgets as MW
from mew.widgets import fmt_time

app = A.App()
shot_n = [0]


def shot(name, win=None):
    """A picture of the real screen where there is one to take; else GTK's own drawing of the window."""
    shot_n[0] += 1
    base = os.path.join(SHOTS, f"c{shot_n[0]:02d}_{name}")
    if W.WIN:
        try:
            from PIL import ImageGrab
            im = ImageGrab.grab(all_screens=False).convert("RGB")
            if max(hi for _lo, hi in im.resize((64, 36)).getextrema()) >= 12:
                if im.width > 1600 and not os.environ.get("MEWSIC_TEST_SCALED"):
                    im = im.resize((1600, int(im.height * 1600 / im.width)))
                im.save(base + ".jpg", quality=84); return
        except Exception as e:
            print("screen picture:", e, flush=True)
    elif X11 and os.environ.get("MEWSIC_TEST_GRAB"):
        try:
            subprocess.run(["import", "-window", "root", base + ".png"], timeout=20, check=True); return
        except Exception as e:
            print("screen picture:", e, flush=True)
    try:
        w = win or app.top()
        sn = Gtk.Snapshot()
        Gtk.WidgetPaintable.new(w).snapshot(sn, w.get_width(), w.get_height())
        w.get_renderer().render_texture(sn.to_node(), None).save_to_png(base + ".png")
    except Exception as e:
        print("picture:", e, flush=True)


todo = []


def step(delay_ms):
    def deco(fn):
        todo.append(("do", delay_ms, fn)); return fn
    return deco


def until(label, cond, timeout_ms=20000):
    todo.append(("until", timeout_ms, (label, cond)))


def run_next():
    if not todo:
        if not getattr(app, "_gone", False):
            app.shut()
        return False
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
        label, cond = what
        t0 = time.time()
        def poll():
            try:
                good = bool(cond())
            except Exception as e:
                good = False; print("  waiting:", e, flush=True)
            if good or (time.time() - t0) * 1000 > ms:
                ok(good, label, f"{time.time() - t0:.1f} s")
                run_next(); return False
            return True
        GLib.timeout_add(120, poll)
    return False


core = lambda: app.core
C = lambda: app.compact
Q = lambda: app.pages["queue"]
L = lambda: Q().list
S = {}


# ---------------------------------------------------------------- a real mouse and keyboard
def hwnd(native):
    return plat.window_handle(native, hidden=True) if W.WIN else 0


def screen_xy(widget, fx=0.5, fy=0.5):
    """Where a place in a widget is on the real screen, in the screen's own pixels. The widget may be in a window or in a
    popover: a popover's surface has its place in the surface it hangs on, and so on up to the window's."""
    native, root = widget.get_native(), widget.get_root()
    _okp, p = widget.compute_point(native, Graphene.Point().init(widget.get_width() * fx, widget.get_height() * fy))
    x, y = p.x, p.y
    while True:
        sx, sy = native.get_surface_transform()
        x += sx; y += sy
        if native is root:
            break
        surf = native.get_surface()
        x += surf.get_position_x(); y += surf.get_position_y()
        native = native.get_parent().get_native()
        psx, psy = native.get_surface_transform()   # (the place of a surface is counted from its parent surface's corner, not from the parent's widgets)
        x -= psx; y -= psy
    surf = root.get_surface()
    if W.WIN:
        import ctypes
        from ctypes import wintypes
        scale = surf.get_scale() if hasattr(surf, "get_scale") else surf.get_scale_factor()
        pt = wintypes.POINT(int(x * scale), int(y * scale))
        ctypes.windll.user32.ClientToScreen(wintypes.HWND(hwnd(root)), ctypes.byref(pt))
        return pt.x, pt.y
    gi.require_version("GdkX11", "4.0")
    from gi.repository import GdkX11
    out = subprocess.run(["xwininfo", "-id", str(GdkX11.X11Surface.get_xid(surf))], capture_output=True, text=True).stdout
    g = lambda k: int(re.search(k + r":\s+(-?\d+)", out).group(1))
    return int(g("Absolute upper-left X") + x), int(g("Absolute upper-left Y") + y)


def mouse_to(x, y):
    if W.WIN:
        import ctypes
        ctypes.windll.user32.SetCursorPos(int(x), int(y))
    else:
        subprocess.run(["xdotool", "mousemove", str(int(x)), str(int(y))])


def mouse_btn(down, which="left"):
    if W.WIN:
        import ctypes
        flags = {("left", True): 2, ("left", False): 4, ("right", True): 8, ("right", False): 16}[(which, down)]
        ctypes.windll.user32.mouse_event(flags, 0, 0, 0, 0)
    else:
        subprocess.run(["xdotool", "mousedown" if down else "mouseup", "1" if which == "left" else "3"])


def later(*ops):
    """The mouse and the keys worked the way a hand works them: one thing after another with the short pauses in between,
    while Mewsic goes on running and draws what it draws in those pauses. (Done at once inside a step, a movement, a press and
    a release would reach Mewsic as one bundle, and that is not what a person's click looks like to it.) A thread of its own:
    nothing in it touches a window; the places were worked out beforehand."""
    def run():
        for op in ops:
            if op[0] == "sleep":
                time.sleep(op[1])
            elif op[0] == "to":
                mouse_to(op[1], op[2])
            elif op[0] in ("down", "up"):
                mouse_btn(op[0] == "down", op[1])
            elif op[0] == "keys":
                keys_now(op[1])
    threading.Thread(target=run, daemon=True).start()


def click(widget, which="left", fx=0.5, fy=0.5, front=True):
    """Go to the widget, rest a moment as a hand does, press and let go. (It happens over the next quarter of a second.)"""
    x, y = screen_xy(widget, fx, fy)
    if W.WIN and front:
        import ctypes
        ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(hwnd(widget.get_root())))
    later(("to", x, y), ("sleep", 0.18), ("down", which), ("sleep", 0.07), ("up", which))
    return x, y


def click_here(which="left", after=0.0):
    later(("sleep", after), ("down", which), ("sleep", 0.07), ("up", which))


VK = {"ctrl": 0x11, "alt": 0x12, "shift": 0x10, "space": 0x20, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "delete": 0x2E, "escape": 0x1B, "return": 0x0D}
XK = {"ctrl": "ctrl", "alt": "alt", "shift": "shift", "space": "space", "up": "Up", "down": "Down", "left": "Left", "right": "Right", "delete": "Delete", "escape": "Escape", "return": "Return"}


def keys(combo):
    """Press a key for real: 'space', 'ctrl+z', 'alt+down', 'ctrl+m'. (It happens over the next tenth of a second.)"""
    later(("keys", combo))


def keys_now(combo):
    parts = combo.split("+")
    if W.WIN:
        import ctypes
        u = ctypes.windll.user32
        codes = [VK.get(p) or ord(p.upper()) for p in parts]
        ext = lambda c: 1 if c in (0x25, 0x26, 0x27, 0x28, 0x2E) else 0            # the arrow keys and Delete of the main block
        for c in codes:
            u.keybd_event(c, 0, ext(c), 0); time.sleep(0.03)
        time.sleep(0.03)
        for c in reversed(codes):
            u.keybd_event(c, 0, 2 | ext(c), 0); time.sleep(0.03)
    else:
        subprocess.run(["xdotool", "key", "--delay", "60", "+".join(XK.get(p, p) for p in parts)])


# ---------------------------------------------------------------- reading the windows
def kids(w):
    c = w.get_first_child()
    while c is not None:
        yield c; c = c.get_next_sibling()


def walk(w):
    yield w
    for c in kids(w):
        yield from walk(c)


def label_of(b):
    c = b.get_child()
    if isinstance(c, Gtk.Label):
        return c.get_label()
    l = c.get_last_child() if c is not None else None
    return l.get_label() if isinstance(l, Gtk.Label) else (b.get_label() or "")


def kept(win, name):
    return win.__dict__.get("_kept_pops", {}).get(name, (None, None))[0]


def entry(win, text, name="menu"):
    pop = kept(win, name)
    if pop is None or not pop.get_mapped():
        return None
    for b in walk(pop.get_child()):
        if isinstance(b, Gtk.Button) and (label_of(b).startswith(text) or any(isinstance(x, Gtk.Label) and x.get_label().startswith(text) for x in walk(b))):
            return b
    return None


def rows():
    out = {r for rs in L().rows.values() for r in rs if r.item is not None and r.get_mapped()}
    return sorted(out, key=lambda r: r.compute_point(app.win, Graphene.Point().init(0, 0))[1].y)


def seen():
    return [i["t"]["title"] for i in core().shown()]


def selected():
    it = L().sel.get_selected_item()
    return it.d["title"] if it is not None else None


def note(w=None):
    """The newest line behind the paw (2.4: both windows show the same list)."""
    return app.lately.lines[0]["text"] if app.lately.lines else ""


def lately_buttons(w):
    """The buttons in the open list of a window: {label: button}."""
    out, todo = {}, [w.paw.box]
    while todo:
        x = todo.pop()
        for c in kids(x):
            if isinstance(c, Gtk.Button) and c.get_label():
                out[c.get_label()] = c
            else:
                todo.append(c)
    return out


def word(btn):
    l = btn.get_child().get_last_child()
    return l.get_label() if l.get_visible() else ""


def under_pointer(win):
    """The widget of this window that lies under the mouse right now, or None."""
    sf = win.get_surface(); seat = win.get_display().get_default_seat()
    inside, x, y, _m = sf.get_device_position(seat.get_pointer())
    if not inside:
        return None
    tx, ty = win.get_surface_transform()
    return win.pick(x - tx, y - ty, Gtk.PickFlags.DEFAULT)


def row_of(w):
    while w is not None:
        if getattr(w, "item", None) is not None and w.has_css_class("trow"):
            return w
        w = w.get_parent()
    return None


def visible_to_windows(win):
    """Windows: whether the system has this window on screen. Elsewhere: whether GTK has it mapped."""
    if not W.WIN:
        return win.get_mapped()
    import ctypes
    h = hwnd(win)
    return bool(h) and bool(ctypes.windll.user32.IsWindowVisible(ctypes.c_void_p(h)))


def in_front(win):
    if not W.WIN:
        return True
    import ctypes
    u = ctypes.windll.user32
    u.GetForegroundWindow.restype = ctypes.c_void_p
    return (u.GetForegroundWindow() or 0) == hwnd(win)


def all_tracks():
    c = core()
    return [t for a in c.db.q("SELECT id FROM albums ORDER BY id") for t in c.db.album_tracks(a["id"])]


until("the test collection is read in", lambda: app.core is not None and not app.core.scanner.running and app.core.db.val("SELECT COUNT(*) FROM tracks") == len(E["tracks"]), 60000)

if START:
    # ------------------------------------------------------------ Mewsic was closed as the compact player
    @step(1200)
    def began():
        group("started as the compact player")
        c, w = core(), C()
        print("this machine:", "a real mouse and keyboard" if REAL else "no real mouse here: buttons are pressed from inside", "| display", type(app.win.get_display()).__name__, flush=True)
        ok(c.settings.get("compact") is True, "the settings say the compact player was showing when Mewsic was closed")
        ok(w is not None and w.get_mapped() and not app.win.get_visible() and app.win.get_realized(), "Mewsic has started as the compact player; the big window is made, and not shown")
        if W.WIN:
            ok(visible_to_windows(w) and not visible_to_windows(app.win) and bool(hwnd(app.win)), "Windows has the small window on screen, and not the big one", f"compact {hwnd(w)}, big {hwnd(app.win)}")
        it = c.current()
        ok(it is not None and w.title.get_label() == it["t"]["title"] and w.play.get_tooltip_text() == "Play (Space)", "it shows the track that was current, ready to play", w.title.get_label())
        ok(abs(w.seek.get_value() - float(c.resume_pos or 0.0)) < 0.3 and w.pos.get_label() == fmt_time(float(c.resume_pos or 0.0)), "and the place Play goes on from", f"{w.pos.get_label()} / {c.resume_pos}")
        shot("start_compact")
        S["at"] = float(c.resume_pos or 0.0)
        if REAL:
            click(w.play)
        else:
            w.play.emit("clicked")

    until("Play, clicked there, plays on from that place", lambda: core().player.state == "playing" and core().player.position() >= S["at"] - 0.3, 8000)

    if W.WIN:
        @step(500)
        def smtc_start():
            s = getattr(app, "smtc", None)
            if not ok(s is not None and bool(s.ctl), "Windows' media controls are connected, although the big window was never shown", getattr(s, "error", "no object") if s is not None else "not created"):
                return
            rb = attempt("reading back", s.read_back)
            if rb:
                ok(rb["title"] == core().current()["t"].get("title") and rb["status"] == 3, "and Windows holds the song and that it is playing", str(rb))

    @step(600)
    def to_big():
        core().player.pause()
        if REAL:
            if W.WIN:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(hwnd(C())))
            C().set_focus(C().play); keys("ctrl+m")
        else:
            app.set_compact(False)

    until("Ctrl+M: the big window comes up for the first time in this run", lambda: app.win.get_mapped() and not C().get_visible(), 8000)

    @step(1200)
    def big_there():
        c = core()
        ok(app.bar.get_mapped() and app.bar.title.get_label() == c.current()["t"]["title"] and app.stack.get_visible_child() is not None and app.stack.get_visible_child().get_mapped(),
           "complete: its bar shows the track, a page is showing", f"{app.bar.title.get_label()} / {app.stack.get_visible_child_name()}")
        want = c.settings.get("window") or [0, 0, False]
        ok(abs(app.win.get_width() - want[0]) <= 60 and abs(app.win.get_height() - want[1]) <= 60, "at its remembered size", f"{app.win.get_width()}x{app.win.get_height()} / {want}")
        if W.WIN:
            ok(visible_to_windows(app.win) and not visible_to_windows(C()), "Windows has the big window on screen now, and not the small one")
        ok(c.settings.get("compact") is False, "and the setting follows")
        shot("start_big")

else:
    # ------------------------------------------------------------ the tour
    if not MENU_ONLY:
        @step(600)
        def empty1():
            group("the compact player with nothing queued")
            S["empty"] = core().current() is None and not core().items
            if not S["empty"]:
                print("NOTE something is queued already: the empty compact player is not looked at in this run", flush=True); return
            app.set_compact(True)

        @step(1400)
        def empty2():
            if not S["empty"]:
                return
            w = C()
            says = (w.title.get_label(), w.artist.get_label(), w.album.get_label())
            cut = [l.get_layout().is_ellipsized() for l in (w.title, w.artist, w.album)]
            ok(says == ("Nothing playing", "Press Play for random albums", "or pick an album in the full window"), "it says that nothing plays, and what Play would do", str(says))
            ok(w.artist.get_mapped() and w.album.get_mapped() and not any(cut), "in two short lines, neither of them cut off", f"cut off: {cut}; {w.get_width()}x{w.get_height()}")
            shot("compact_empty")
            app.set_compact(False)

        until("and the big window comes back from it", lambda: app.win.get_mapped() and (C() is None or not C().get_visible()), 8000)

    @step(600)
    def begin():
        c = core()
        print("this machine:", "a real mouse and keyboard" if REAL else "no real mouse here: buttons are pressed from inside", "| display", type(app.win.get_display()).__name__,
              "| closed popovers kept quiet:", MW._quiet_wanted(app.win), flush=True)
        c.settings.set("repeat", "off"); c.settings.set("shuffle", False); c.settings.set("endless", "album"); c.settings.set("sleep_finish", False)
        S["tracks"] = all_tracks()
        S["pl"] = next((p["id"] for p in c.db.playlists() if p["name"] == "Evening"), None) or c.db.create_playlist("Evening")
        c.play_tracks(S["tracks"])
        app.nav("queue")

    until("music plays and the Queue page lists it", lambda: core().player.state == "playing" and L().store.get_n_items() == len(S["tracks"]) and len(rows()) >= 6, 15000)

    @step(400)
    def hold():
        core().player.pause()          # the test songs are a few seconds long; the queue is looked at with the music held

    def press(widget, **k):
        """Click it with the real mouse where there is one; else as if it had been clicked."""
        if REAL:
            return click(widget, **k)
        widget.emit("clicked")

    if not MENU_ONLY:
        # ---------------------------------------------------------- the sliders of the tone controls
        def tones():
            w = [x for x in walk(kept(app, "sound").get_child()) if type(x).__name__ == "ToneBox"]
            return w[0] if w else None

        def handle(b):
            """How far down in its column the slider's middle is, as a part of the column's height."""
            a, z = b._handle()
            return (a + z) / 2 / b.get_height()

        def knob(b):
            """Where the slider is on the real screen, found the way one finds it: by looking. (A light spot near where it should
            be. To reckon the place, as the clicks on buttons do, is not exact enough for something 14 pixels high.)"""
            x, y = screen_xy(b, 0.5, handle(b)); k = (screen_xy(b, 0.5, 1)[1] - screen_xy(b, 0.5, 0)[1]) / b.get_height()
            box = [int(v) for v in (x - 16 * k, y - 24 * k, x + 16 * k, y + 24 * k)]
            if W.WIN:
                from PIL import ImageGrab
                im = ImageGrab.grab(bbox=box)
            else:
                import io
                from PIL import Image
                im = Image.open(io.BytesIO(subprocess.run(["import", "-window", "root", "-crop", f"{box[2] - box[0]}x{box[3] - box[1]}+{box[0]}+{box[1]}", "+repage", "png:-"], capture_output=True, timeout=20).stdout))
            w, im = im.width, im.convert("RGB")
            light = [(i % w, i // w) for i, p in enumerate(zip(*[iter(im.tobytes())] * 3)) if min(p) > 150]
            if len(light) < 60 * k * k:
                print("the slider is not seen on the screen:", len(light), "light dots in", box, flush=True); return 0, 0
            dx, dy = box[0] + sum(q[0] for q in light) / len(light) - x, box[1] + sum(q[1] for q in light) / len(light) - y
            print(f"MEASURED the slider is seen {dx:+.1f}, {dy:+.1f} dots from where its place was reckoned ({len(light)} light dots, {k:g} dots to a pixel)", flush=True)
            return dx, dy

        def looking():
            if S.get("looking"):
                S["seen"].append((S["band"].sc.get_value(), kept(app, "sound").get_width(), kept(app, "sound").get_height(), S["band"].get_width()))
            return True

        @step(500)
        def tone_open():
            group("the sliders of the tone controls")
            s = core().settings
            S["tone_was"] = (s.get("tone_on"), s.get("tone_bands")); s.set("tone_bands", [0.0] * 10); s.set("tone_on", True)
            press(app.bar.sound)

        until("a click on the sound button opens the list they are in", lambda: kept(app, "sound") is not None and kept(app, "sound").get_mapped() and tones() is not None and tones().bands[3].get_height() > 100, 6000)

        @step(300)
        def straight():
            off = []
            for b in tones().bands:
                text = b.says.get_layout().get_pixel_extents()[1]
                _okp, p = b.says.compute_point(b, Graphene.Point().init(b.says.get_layout_offsets()[0] + text.x + text.width / 2, 0))
                knob_ = next(w for w in walk(b.sc) if w.get_css_name() == "slider")
                _okp, q = knob_.compute_point(b, Graphene.Point().init(knob_.get_width() / 2, 0))
                off.append(round(p.x - q.x, 1))
            ok(max(abs(x) for x in off) <= 1.5, "the numbers stand over their sliders", str(off))

        if REAL:
            def draw(name, px, n=40):
                """Take the slider with the mouse and draw it px pixels further down (up: below zero)."""
                @step(700)
                def go():
                    b = S["band"] = tones().bands[3]; f, h = handle(b), b.get_height(); S["from"], S["seen"], S["looking"] = b.sc.get_value(), [], True
                    dx, dy = knob(b)
                    way = [(round(x + dx), round(y + dy)) for x, y in (screen_xy(b, 0.5, f + px * i / n / h) for i in range(n + 1))]
                    later(("to", *way[0]), ("sleep", 0.25), ("down", "left"), ("sleep", 0.1), *[x for p in way[1:] for x in (("to", *p), ("sleep", 0.014))], ("sleep", 0.3), ("up", "left"))

                @step(n * 20 + 1700)
                def went():
                    S["looking"] = False
                    b, v = S["band"], [x[0] for x in S["seen"]]
                    want = S["from"] - px / b._px
                    against = [round(z - a, 2) for a, z in zip(v, v[1:]) if (z - a) * -px < -0.001 and abs(z - a) > 0.26]       # (0.26: it comes to rest on a half)
                    ok(b._side == 0, f"{name}: the slider is taken where one sees it", str(b._side))
                    ok(not against, f"{name}: it never goes against the hand", str(against[:5]))
                    ok(abs(b.value - want) <= 0.5 and b.value * 2 == round(b.value * 2), f"{name}: it goes as far as the hand", f"{S['from']} {b.value} {want:.2f}")
                    ok(len({x[1:] for x in S["seen"]}) == 1, f"{name}: nothing around it changes its size", str({x[1:] for x in S["seen"]}))
                    shot("tone_" + name.split()[1])

            GLib.timeout_add(10, looking)
            draw("drawn up", -40)
            draw("drawn down", 70)

            def nudge(name, px, want):
                @step(600)
                def go():
                    b = S["band"] = tones().bands[3]; S["from"] = b.value
                    click(b, fy=handle(b) + px / b.get_height(), front=False)

                until(f"a click {name}", lambda: S["band"].value == S["from"] + want, 4000)

            nudge("above it is half a decibel up", -30, 0.5)
            nudge("below it is half a decibel down", 25, -0.5)

        @step(600)
        def tone_done():
            kept(app, "sound").popdown()
            core().settings.set("tone_bands", S["tone_was"][1]); core().settings.set("tone_on", S["tone_was"][0])

        # ---------------------------------------------------------- the sleep timer
        @step(500)
        def sleep_button():
            group("the sleep timer")
            b = app.bar.sleep
            ok(b.get_mapped() and not b.has_css_class("on") and word(b) == "" and (b.get_tooltip_text() or "").startswith("Sleep timer:"), "the player bar has the moon button, dark and without a word", b.get_tooltip_text())
            press(b)

        until("a click on it opens the list", lambda: kept(app.win, "sleep") is not None and kept(app.win, "sleep").get_mapped() and entry(app.win, "After this album", "sleep") is not None, 6000)

        @step(500)
        def sleep_list():
            pop = kept(app.win, "sleep")
            t = [x.get_label() for x in walk(pop.get_child()) if isinstance(x, Gtk.Label)]
            ok(t[:1] == ["Sleep timer"] and "After this track" in t and "After this album" in t and "IN A WHILE" in t and "2 hours" in t and "Start" in t and "When the time is up, let the track finish first" in t,
               "it offers: after this track, after this album, a length of time, and whether the track may finish first", str(t[:14]))
            shot("sleep_list")
            press(entry(app.win, "After this album", "sleep"), fx=0.3)

        until("'After this album': the moon is lit and says 'Album'", lambda: app.bar.sleep.has_css_class("on") and word(app.bar.sleep) == "Album" and not kept(app.win, "sleep").get_mapped(), 6000)

        @step(400)
        def sleep_said():
            ok(note().startswith("Sleep timer: the music stops when this album ends") and "Keep going is on, and the music stops there all the same." in note(), "the notice says when the music stops, and that Keep going does not change it", note())
            app.paw.open()

        @step(700)
        def sleep_off():
            acts = lately_buttons(app)
            shot("lately")
            if ok("Turn it off" in acts, "and the list behind the paw offers 'Turn it off'", str(list(acts))):
                acts["Turn it off"].emit("clicked")
                app.paw.pop.popdown()

        until("'Turn it off' turns it off", lambda: core().sleep_state() is None and not app.bar.sleep.has_css_class("on") and word(app.bar.sleep) == "", 6000)

        # ---------------------------------------------------------- moving tracks in the queue
        @step(600)
        def drag0():
            group("moving tracks in the queue")
            t = seen(); S["t"] = t
            ok(Q().note_text.get_label().startswith("Drag a track to move it, or select it and press Alt+Up or Alt+Down. Shuffle is off"), "the page says how a track is moved, and what a move changes", Q().note_text.get_label())
            if not REAL:
                core().move_before(core().shown()[4]["qid"], core().shown()[1]["qid"]); return
            r = next(x for x in rows() if x.item.d["title"] == t[4])
            S["from"] = screen_xy(r, 0.3); S["to"] = screen_xy(next(x for x in rows() if x.item.d["title"] == t[1]), 0.3, 0.2)
            if W.WIN:
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(hwnd(app.win)))
            mouse_to(*S["from"])

        if REAL:
            @step(300)
            def drag1(): mouse_btn(True)

            @step(200)
            def drag2(): mouse_to(S["from"][0], S["from"][1] - 30)

            @step(200)
            def drag3(): mouse_to((S["from"][0] + S["to"][0]) // 2, (S["from"][1] + S["to"][1]) // 2)

            @step(200)
            def drag4(): mouse_to(*S["to"])

            @step(500)
            def drag5():
                d, mark = L()._drag, L()._mark_at
                ok(d is not None and d["on"] and mark is not None and mark[1] == "drop-before" and any(r.has_css_class("dragging") for r in rows()),
                   "a row dragged with the real mouse is taken along, and a line shows where it would land", f"{d and d['on']} / {mark and mark[1]}")
                shot("queue_drag")
                mouse_btn(False)

        until("let go: the track is where the line was, selected", lambda: seen() == [S["t"][0], S["t"][4], S["t"][1], S["t"][2], S["t"][3]] + S["t"][5:] and (not REAL or selected() == S["t"][4]), 6000)

        @step(400)
        def moved_said():
            ok(note() == f"{S['t'][4]} is at place 2 of {len(S['t'])} in the queue now.", "the notice says where it is now", note())
            ok(Q().b_undo.get_sensitive() and (Q().b_undo.get_tooltip_text() or "").startswith("Undo the move of"), "the Undo button says what it would take back", Q().b_undo.get_tooltip_text())
            ok(L()._mark_at is None and L().view.get_can_target() and not any(r.has_css_class("dragging") for r in rows()), "no line and no pale row are left")
            if REAL:
                keys("ctrl+z")
            else:
                core().undo()

        until("Ctrl+Z: the queue is as it was", lambda: seen() == S["t"], 6000)

        if REAL:
            # Three tracks dragged one after another, the pointer resting on each row until its hover text shows: under Wayland
            # the next press then went to that hover text, and Mewsic crashed (every version from 2.2 to 2.3.2).
            def again(i, j):
                @step(900)
                def g0():
                    r = rows(); S["b4"] = seen(); S["name"] = r[i].item.d["title"]
                    S["from"] = screen_xy(r[i], 0.3); S["to"] = screen_xy(r[j], 0.3, 0.2); mouse_to(*S["from"])

                @step(150)
                def g1(): mouse_btn(True)

                for k in range(1, 6):
                    @step(50)
                    def g2(k=k): mouse_to(S["from"][0], S["from"][1] + (S["to"][1] - S["from"][1]) * k // 5)

                @step(200)
                def g3(): mouse_btn(False)

                until(f"another one dragged right after it, from place {i + 1} to {j + 1}",
                      lambda: seen() != S["b4"] and seen().index(S["name"]) == (j if j < i else j - 1), 3000)

            again(4, 1); again(2, 4); again(3, 0)

            @step(300)
            def again_back():
                for _ in range(3):
                    core().undo()
                ok(seen() == S["t"], "and three times Undo: the queue is as it was", seen()[:6])

        @step(400)
        def alt_keys():
            L().select_key(core().shown()[2]["qid"])
            S["sel"] = S["t"][2]

        @step(500)
        def alt_down():
            if REAL:
                keys("alt+down")
            else:
                Q()._key(Gdk.KEY_Down, Gdk.ModifierType.ALT_MASK, L().sel.get_selected_item())

        until("Alt+Down: the selected track goes down one place, and stays selected", lambda: seen()[3] == S["sel"] and selected() == S["sel"], 6000)

        @step(400)
        def alt_up():
            if REAL:
                keys("alt+up")
            else:
                Q()._key(Gdk.KEY_Up, Gdk.ModifierType.ALT_MASK, L().sel.get_selected_item())

        until("Alt+Up: and up again", lambda: seen() == S["t"] and selected() == S["sel"], 6000)

        @step(400)
        def delete_key():
            if REAL:
                keys("delete")
            else:
                Q()._key(Gdk.KEY_Delete, 0, L().sel.get_selected_item())

        until("Delete: the selected track is taken out of the queue", lambda: S["sel"] not in seen() and len(seen()) == len(S["t"]) - 1, 6000)

        @step(400)
        def undo_button():
            ok(note().startswith("Taken out of the queue:"), "which the notice says, with Undo", note())
            press(Q().b_undo)

        until("the Undo button brings it back", lambda: seen() == S["t"], 6000)

    # -------------------------------------------------------------- a click right after a menu was used
    # A row is right-clicked, an entry of its menu is chosen, and then the mouse is clicked once more without having been moved.
    # That click has to go to what lies under the pointer in the window. Which entry: the first harmless one that lies over a
    # row of the list (where the menu reaches out of the list, what is under it is another matter: the player bar, or nothing).
    ENTRIES = ("Move down", "Move up", "Give this track a heart", "Remove the heart")

    def watch_presses():
        def seen_(ctl):
            ev = ctl.get_current_event()
            if ev is not None and ev.get_event_type() == Gdk.EventType.BUTTON_PRESS:
                S["presses"] = S.get("presses", 0) + 1
                act = [w for w in walk(app.win) if w.get_state_flags() & Gtk.StateFlags.ACTIVE]
                S["went"] = [w for w in act if not any((k.get_state_flags() & Gtk.StateFlags.ACTIVE) for k in kids(w))]       # the innermost of what counts as pressed
            return False
        c2 = Gtk.EventControllerLegacy(); c2.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        c2.connect("event", lambda ctl, _e: seen_(ctl)); app.win.add_controller(c2)

    def in_list(w):
        return w is not None and (w is L().view or w.is_ancestor(L().view))

    def what(w):
        if w is None:
            return "nothing"
        return type(w).__name__ + (f" '{w.get_label()[:20]}'" if isinstance(w, Gtk.Label) else "")

    def menu_round(n):
        @step(700)
        def open_():
            if n == 0:
                group("a click right after a menu")
                S["spot"] = []; S["presses"] = 0
                watch_presses()
                # with music playing, as it mostly is when a menu is used: the bar's clock moves, and the window is laid out anew
                # now and then while the menu is open, which is what it takes for GTK to lose track of the pointer afterwards
                core().settings.set("repeat", "all")
                if core().player.state != "playing":
                    core().toggle()
            L().get_vadjustment().set_value(0)
            S["chosen"] = None
            if REAL:
                click(rows()[1], "right", fx=0.3)

        @step(900)
        def choose():
            if not REAL:
                return
            for text in (ENTRIES if n % 2 == 0 else ENTRIES[1:] + ENTRIES[:1]):          # Move down and Move up take turns at being tried first
                b = entry(app.win, text)
                if b is None:
                    continue
                mouse_to(*screen_xy(b, 0.12))
                if in_list(under_pointer(app.win)):
                    click_here(after=0.2); S["chosen"] = text
                    return
            keys("escape")

        @step(800)
        def again():
            S["want"] = None; S["went"] = []; S["before"] = S.get("presses", 0)
            if not REAL or not S["chosen"]:
                return
            S["want"] = under_pointer(app.win)
            click_here()

        @step(600)
        def look():
            if not REAL:
                return
            if not S["chosen"]:
                print(f"  round {n + 1}: none of the menu's entries {ENTRIES} lay over the list: not tried", flush=True); return
            good = S["presses"] > S["before"] and S["want"] is not None and any(w is S["want"] for w in S["went"])
            S["spot"].append(good)
            if not good:
                print(f"  round {n + 1}: after '{S['chosen']}', under the pointer: {what(S['want'])}; the press went to: {[what(w) for w in S['went']][:3] or 'nothing in the window'}", flush=True)

    for n in range(6):
        menu_round(n)

    @step(300)
    def menu_result():
        if not REAL:
            print("NOTE no real mouse on this machine: the clicks after a menu were not tried", flush=True); return
        good, n = sum(S["spot"]), len(S["spot"])
        quiet = MW._quiet_wanted(app.win)
        print(f"MEASURED clicks on the spot after a menu entry was chosen: {good} of {n} went to what was under the pointer (closed popovers kept quiet: {quiet})", flush=True)
        if n < 4:
            print(f"NOTE the clicks after a menu could be tried only {n} times here", flush=True)
        elif quiet or not W.WIN:
            ok(good == n, "each click made right after a menu entry, without moving the mouse, went to what was under the pointer", f"{good} of {n}")
        core().settings.set("repeat", "off")
        core().player.pause()
        while core().undo_what():
            core().undo()

    if not MENU_ONLY:
        # ---------------------------------------------------------- the compact player
        @step(500)
        def compact0():
            group("the compact player")
            c = core()
            c.play_tracks(S["tracks"]); app.nav("now", tab="viz")

        until("music plays and the visualizer runs", lambda: core().player.state == "playing" and app.pages["now"].viz.running, 12000)

        @step(900)
        def compact1():
            c = core()
            S["pipe"], S["player"], S["qids"] = c.player.pipe, c.player, [i["qid"] for i in c.items]
            S["t0"], S["p0"], S["id0"] = time.monotonic(), c.player.position(), c.current()["t"]["id"]
            S["size"] = (app.win.get_width(), app.win.get_height())
            b = next(b for b in walk(app.win.get_titlebar()) if isinstance(b, Gtk.Button) and (b.get_tooltip_text() or "").startswith("Compact player"))
            ok("Ctrl+M" in b.get_tooltip_text(), "the header has the button for the compact player, and its hover text names Ctrl+M")
            press(b)

        until("a click on it: the compact player shows, the big window is hidden", lambda: C() is not None and C().get_mapped() and not app.win.get_visible(), 8000)

        @step(900)
        def compact2():
            c, w = core(), C()
            dt, pos = time.monotonic() - S["t0"], c.player.position()
            same_track = c.current()["t"]["id"] == S["id0"]
            ok(c.player.state == "playing" and c.player is S["player"] and c.player.pipe is S["pipe"] and [i["qid"] for i in c.items] == S["qids"], "the music plays on: the same sound engine, the same queue")
            if same_track:
                ok(abs((pos - S["p0"]) - dt) < 0.9, "without a break: the track is further along by the time that passed", f"{pos - S['p0']:.2f} s played in {dt:.2f} s")
            t = c.current()["t"]
            ok((w.title.get_label(), w.artist.get_label(), w.album.get_label()) == (t["title"], t["artist"], t["album"]), "it shows title, artist and album of what plays", f"{w.title.get_label()} / {w.artist.get_label()} / {w.album.get_label()}")
            ok(w.dur.get_label() == fmt_time(t["duration"]) and all(b.get_mapped() for b in (w.cover, w.prev, w.play, w.next, w.heart, w.addb, w.sleep, w.seek, w.b_min, w.b_full, w.b_close)),
               "the cover, the progress, previous / pause / next, the heart, 'add to a playlist', the sleep timer, and minimize / full window / close")
            # (on a Windows screen set to 125 % to 175 % Mewsic makes everything that much larger itself: uiscale.F)
            ok(w.get_width() < 620 * uiscale.F and w.get_height() < 260 * uiscale.F, "it is a small window", f"{w.get_width()}x{w.get_height()} beside {S['size']}, everything {uiscale.F:g} times as large")
            if W.WIN:
                ok(visible_to_windows(w) and not visible_to_windows(app.win), "Windows has the small window on screen and not the big one")
                ok(in_front(w), "and the small window is the one in front")
            ok(not app.pages["now"].viz.running and not app.cat.timer and not app.pages["now"]._timer, "nothing of the big window moves any more: no visualizer, no lyrics clock, Mew still")
            ok(c.settings.get("compact") is True, "the setting is kept at once")
            shot("compact")
            S["bar_title"] = app.bar.title.get_label()
            S["id1"] = c.current()["t"]["id"]
            press(w.next)

        until("Next, clicked in the compact player, goes to the next track", lambda: core().current()["t"]["id"] != S["id1"] and C().title.get_label() == core().current()["t"]["title"], 8000)

        @step(500)
        def compact3():
            c, w = core(), C()
            if c.current()["t"]["title"] != S["bar_title"]:
                ok(app.bar.title.get_label() == S["bar_title"], "the hidden big window is not brought up to date for it", app.bar.title.get_label())
            press(w.play)

        until("the round button pauses", lambda: core().player.state == "paused" and C().play.get_tooltip_text() == "Play (Space)", 6000)

        if W.WIN:
            @step(400)
            def smtc_compact():
                s = getattr(app, "smtc", None)
                if not ok(s is not None and bool(s.ctl), "Windows' media controls are still connected while only the compact player shows", getattr(s, "error", "no object") if s is not None else "not created"):
                    return
                rb = attempt("reading back", s.read_back)
                if rb:
                    ok(rb["title"] == core().current()["t"].get("title") and rb["status"] == 4, "and hold the song the compact player shows, paused", str(rb))

        @step(400)
        def compact4():
            w = C()
            if REAL:
                w.set_focus(w.play); keys("space")
            else:
                app.common_key(Gdk.KEY_space, 0, w)

        until("the space bar plays again", lambda: core().player.state == "playing", 6000)

        @step(400)
        def compact5():
            core().player.pause()
            S["tid"] = core().current()["t"]["id"]
            press(C().heart)

        until("the heart gives the track its heart", lambda: bool(core().is_loved("track", S["tid"])) and C().heart.has_css_class("on"), 6000)

        @step(400)
        def compact6():
            ok("heart" in note(C()).lower(), "the list says so", note(C()))
            press(C().addb)

        until("the button beside the heart opens the playlists", lambda: entry(C(), "Evening") is not None and entry(C(), "New playlist") is not None, 6000)

        @step(500)
        def compact7():
            shot("compact_playlists")
            press(entry(C(), "Evening"), fx=0.3, front=False) if REAL else entry(C(), "Evening").emit("clicked")

        until("'Evening': the track is in that playlist", lambda: S["tid"] in list(core().db.playlist_track_ids(S["pl"])) and "Evening" in note(C()), 6000)

        @step(400)
        def compact8():
            press(C().sleep)

        until("the moon opens the sleep timer's list", lambda: entry(C(), "After this track", "sleep") is not None, 6000)

        @step(500)
        def compact9():
            shot("compact_sleep")
            press(entry(C(), "After this track", "sleep"), fx=0.3, front=False) if REAL else entry(C(), "After this track", "sleep").emit("clicked")

        until("'After this track': the moon there is lit and says 'Track'", lambda: C().sleep.has_css_class("on") and word(C().sleep) == "Track", 6000)

        @step(400)
        def compact10():
            w = C()
            ok(note(w).startswith("Sleep timer: the music stops when this track ends"), "the newest line says when the music stops", note(w))
            w.paw.open()

        @step(800)
        def compact10b():
            w = C()
            acts = lately_buttons(w)
            shot("compact_lately")
            if ok("Turn it off" in acts, "and the list behind the small window's paw offers 'Turn it off'", str(list(acts))):
                acts["Turn it off"].emit("clicked")
                w.paw.pop.popdown()

        until("which turns it off", lambda: core().sleep_state() is None and not C().sleep.has_css_class("on"), 6000)

        @step(400)
        def compact11():
            w = C()
            long = "A title that goes on and on, far beyond what the little window has room for, and then some more of it"
            S["cw"] = w.get_width()
            w.title.set_label(long); w.artist.set_label(long)

        @step(500)
        def compact12():
            w = C()
            ok(w.get_width() == S["cw"] and w.title.get_layout().is_ellipsized(), "a very long title does not make the window wider", f"{w.get_width()} / {S['cw']}")
            w.set_track(core().current())
            if REAL:
                w.set_focus(w.play); keys("ctrl+m")
            else:
                app.set_compact(False)

        until("Ctrl+M: the big window is back, the compact player gone", lambda: app.win.get_mapped() and not C().get_visible(), 8000)

        @step(900)
        def compact13():
            c = core()
            ok(app.bar.title.get_label() == c.current()["t"]["title"] and c.player.pipe is S["pipe"], "its bar shows what is current now; still the same sound engine", app.bar.title.get_label())
            ok((app.win.get_width(), app.win.get_height()) == S["size"], "it is as large as it was", f"{app.win.get_width()}x{app.win.get_height()} / {S['size']}")
            ok(not app._stale and c.settings.get("compact") is False, "nothing is left to catch up on, and the setting follows")
            if W.WIN:
                ok(visible_to_windows(app.win) and not visible_to_windows(C()) and in_front(app.win), "Windows has the big window on screen and in front again")
            shot("compact_back")
            c.toggle()

        until("the music plays, and what moves in the big window moves again", lambda: core().player.state == "playing" and app.pages["now"].viz.running and bool(app.pages["now"]._timer), 8000)

        @step(500)
        def compact14():
            if REAL:
                app.win.set_focus(None); keys("ctrl+m")
            else:
                app.set_compact(True)

        until("Ctrl+M in the big window: the compact player again", lambda: C().get_mapped() and not app.win.get_visible(), 8000)

        @step(600)
        def compact15():
            if REAL:
                x, y = screen_xy(C().cover)
                later(("to", x, y), ("sleep", 0.18), ("down", "left"), ("sleep", 0.05), ("up", "left"), ("sleep", 0.09), ("down", "left"), ("sleep", 0.05), ("up", "left"))
            else:
                app.set_compact(False)

        until("a double-click on the cover brings the full window back", lambda: app.win.get_mapped() and not C().get_visible(), 8000)

        @step(600)
        def compact16():
            press(next(b for b in walk(app.win.get_titlebar()) if isinstance(b, Gtk.Button) and (b.get_tooltip_text() or "").startswith("Compact player")))

        until("and the header's button the compact player", lambda: C().get_mapped() and not app.win.get_visible(), 8000)

        @step(600)
        def compact17():
            c = core()
            c.player.pause(); c.player.seek(1.5)

        # ---------------------------------------------------------- 2.2.2: Next album, the pin's look
        @step(600)
        def leap1():
            group("Next album (the leaping cat), the window's one size, the look of the pin")
            c, w = core(), C()
            icon = lambda b: b.get_child().get_icon_name() if isinstance(b.get_child(), Gtk.Image) else None
            ok(icon(w.leap) == "mew-leap-symbolic" and w.leap.get_mapped() and icon(app.bar.leap) == "mew-leap-symbolic" and w.leap.get_prev_sibling() is w.next,
               "both players have the cat right after Next track, drawn as the leaping cat", f"{icon(w.leap)} / {icon(app.bar.leap)}")
            ok((w.leap.get_tooltip_text() or "").startswith("Next album (Ctrl+Shift+Right)") and MW.short_name(w.leap.get_tooltip_text()) == "Next album", "its hover text names what it does and its key; a screen reader calls it 'Next album'")
            on = bool(c.settings.get("compact_top"))
            ok((not w.b_top.get_visible()) or (icon(w.b_top) == ("mew-pin-on-symbolic" if on else "mew-pin-symbolic") and w.b_top.has_css_class("on") == on),
               "the pin is filled while it is on, an outline while it is off", f"shown={w.b_top.get_visible()} on={on} icon={icon(w.b_top)}")
            c.settings.set("endless", "off")
            first = c.db.albums()[0]["id"]
            c.set_queue(c.db.album_tracks(first))
            S["leap_first"] = first

        until("(one album in the queue, playing)", lambda: core().player.state == "playing" and core().current()["t"].get("album_id") == S["leap_first"], 8000)

        @step(900)
        def leap2():
            w = C()
            S["leap_h"], S["leap_at"] = w.get_height(), screen_xy(w.leap)
            r = place.rect(w) if place.kind() else None
            scr = place.screen_of(r) if r else None
            S["leap_low"] = bool(scr) and r[1] + r[3] / 2 > scr[1][1] + scr[1][3] / 2 if place.kind() else (w.pinned and not w._pin_upper)
            press(w.leap)

        until("the cat pressed with no other album in the queue: an album is added and plays, and the notice says which",
              lambda: core().current()["t"].get("album_id") != S["leap_first"] and core().player.state == "playing" and note(C()).startswith("Next album: "), 10000)

        @step(900)
        def leap3():
            c, w = core(), C()
            a = c.current()["t"].get("album_id"); S["leap_second"] = a
            new = [i for i in c.items if i["t"].get("album_id") == a]
            ok([i["t"]["id"] for i in new] == [t["id"] for t in c.db.album_tracks(a)] and c.current()["t"]["id"] == new[0]["t"]["id"] and c.items[-1] is new[-1], "the album stands whole at the end of the queue and plays from its first track")
            now = screen_xy(w.leap)
            ok(abs(now[0] - S["leap_at"][0]) <= 2 and abs(now[1] - S["leap_at"][1]) <= 2 and w.get_height() == S["leap_h"], "the window is as high as it was and the cat is where it was, under the pointer", f"{S['leap_at']} -> {now}, height {S['leap_h']} -> {w.get_height()}")
            shot("compact_next_album")
            if REAL:
                click_here()                # the pointer has not moved: a second press where it stands
            else:
                w.leap.emit("clicked")

        until("pressed again on the spot: on to yet another album", lambda: core().current()["t"].get("album_id") not in (S["leap_first"], S["leap_second"]) and core().player.state == "playing", 10000)

        @step(700)
        def leap4():
            c, w = core(), C()
            S["leap_third"] = c.current()["t"].get("album_id")
            app.pages["albums"].set_view("decade", decade=(c.db.album(S["leap_first"]).get("year") or 0) // 10 * 10)
            pool, what = app.pages["albums"].random_source()
            S["leap_pool"] = {a["id"] for a in pool or []}
            ok(pool is not None and S["leap_first"] in S["leap_pool"] and what.startswith("the albums of the "), "the Albums page set to a decade: Next album is given that decade's albums to pick from", f"{what}: {sorted(S['leap_pool'])}")
            if REAL:
                w.set_focus(None); keys("ctrl+shift+right")
            else:
                app.next_album()

        until("Ctrl+Shift+Right: an album of that decade, and the notice says where from",
              lambda: core().current()["t"].get("album_id") in S["leap_pool"] and core().current()["t"].get("album_id") != S["leap_third"] and "picked at random from the albums of the " in note(C()), 10000)

        @step(600)
        def leap5():
            c, w = core(), C()
            app.pages["albums"].set_view("random")
            ok(app.pages["albums"].random_source() == (None, ""), "the Albums page back on 12 random: the pick is from the whole library again")
            c.player.pause(); c.player.seek(1.5)

        until("and all through this the window has kept its height", lambda: abs(C().get_height() - S["leap_h"]) <= 1, 8000)

        @step(500)
        def compact18():
            group("closing from the compact player")
            S["closing"] = True
            press(C().b_close)

        until("its close button closes Mewsic", lambda: getattr(app, "_gone", False) or app.win is None or not C() or not C().get_visible(), 8000)


began_ = []


def on_activate(_a):
    if not began_:                  # (a second start of Mewsic would come by here as well)
        began_.append(1); GLib.timeout_add(700, run_next)


app.connect_after("activate", on_activate)
plat.mark_running(); plat.app_identity(config.APP_ID)
rc = app.run([sys.argv[0]])
if app.core is not None:
    scan = app.core.scanner.thread
    if scan is not None:
        scan.join(0.3)
ok(rc == 0, "Mewsic closed in the ordinary way", f"return value {rc}")
if REAL:
    mouse_to(40, 400)               # the mouse is put aside: where it was left, the next program's window would show a tooltip under it
try:
    left = json.load(open(os.path.join(DATA, "settings.json")))
except Exception as e:
    left = {"error": str(e)}
if START:
    ok(left.get("compact") is False, "closed from the big window: next time Mewsic starts as the big window", str(left.get("compact")))
elif not MENU_ONLY:
    ok(left.get("compact") is True, "closed from the compact player: the settings say so, for the next start", str(left.get("compact")))
    ok(os.path.exists(os.path.join(DATA, "session.json")), "and the queue and the place in the track were kept")
W.done()
