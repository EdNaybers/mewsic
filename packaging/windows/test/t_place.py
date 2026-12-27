"""2.2.1: where Mewsic's windows stand. On Windows, and on a Linux desktop that runs on X11, both windows come back
where they stood, the compact player starts down in the right corner of the screen and keeps that corner when a notice
makes it higher, and it stays on top of other windows while its pin is lit.

  t_place.py           the tour; it ends by closing Mewsic from the big window
  t_place.py --start   afterwards, with the same data folder: the big window comes up where it stood
  t_place.py --small   afterwards again: Mewsic starts as the compact player, where that stood

On Linux this wants an X11 screen with a window manager on it (Xvfb with openbox will do)."""
import os, sys, json, time
import wintest as W
from wintest import ok, group

START, SMALL = "--start" in sys.argv, "--small" in sys.argv
DATA = os.environ.get("MEWSIC_DATA") or (os.path.join(os.path.dirname(W.fresh("place-probe")), "place-data") if START or SMALL else W.fresh("place-data"))
os.environ["MEWSIC_DATA"] = DATA
os.makedirs(DATA, exist_ok=True)
SET = os.path.join(DATA, "settings.json")
if not os.path.exists(SET):
    # (no music folder: nothing is found, measured or reported while the windows are looked at, so no notice comes that the test did not send)
    json.dump({"library_dirs": [], "welcomed": True, "starts": 5, "default_asked": True, "scan_on_start": False, "theme": "aurora",
               "window": [1000, 680, False], "art_auto": False, "lyrics_auto": False, "covers_ahead": False, "resume_play": False}, open(SET, "w"))
if SMALL:
    s = json.load(open(SET)); s["compact"] = True; json.dump(s, open(SET, "w"))
BEFORE = json.load(open(SET))
SHOTS = os.path.join(W.RESULTS, "shots"); os.makedirs(SHOTS, exist_ok=True)

import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gtk
from mew import app as A, config, plat, place, uiscale

app = A.App()
S = {}
todo = []
core = lambda: app.core
C = lambda: app.compact
near = lambda a, b, by=2: a is not None and b is not None and all(abs(p - q) <= by for p, q in zip(a, b))


def shot(name):
    if not W.WIN:
        return
    try:
        from PIL import ImageGrab
        im = ImageGrab.grab(all_screens=False).convert("RGB")
        if im.width > 1600:
            im = im.resize((1600, int(im.height * 1600 / im.width)))
        im.save(os.path.join(SHOTS, f"p_{name}.jpg"), quality=84)
    except Exception as e:
        print("screen picture:", e, flush=True)


def step(delay_ms):
    def deco(fn):
        todo.append((delay_ms, fn)); return fn
    return deco


def run_next():
    if not todo:
        if not getattr(app, "_gone", False):
            app.shut()
        return False
    ms, what = todo.pop(0)

    def go():
        try:
            what()
        except Exception as e:
            import traceback; traceback.print_exc()
            ok(False, f"step {getattr(what, '__name__', '?')}", f"{type(e).__name__}: {e}")
        run_next(); return False
    GLib.timeout_add(ms, go)
    return False


unit = place.unit


def room():
    return place.screen_of(place.rect(app.top()))[1]


NOTE = "Sleep timer: the music stops when this album ends. Repeat and Keep going are on, and the music stops there all the same."

if not START and not SMALL:
    @step(2500)
    def a0():
        group("the big window")
        ok(place.kind() == ("win" if W.WIN else "x11"), "this desktop lets a program place its windows", str(place.kind()))
        sc = place.screens(); S["sc"] = sc
        ok(len(sc) >= 1 and sc[0][0][2] >= 800 and sc[0][1][2] <= sc[0][0][2] and sc[0][1][3] <= sc[0][0][3], "the screen, and the room the taskbar leaves on it, are known", str(sc[:2]))
        r = place.rect(app.win); S["r0"] = r
        w, h = app.win.get_width(), app.win.get_height()
        ok(r is not None and near(r[2:], (w * place._scale(app.win), h * place._scale(app.win)), 2) and place.seen(r), "the big window's place and size can be read", f"{r}, GTK says {w} x {h}, margin {place._margin(app.win)}")
        ok(place.is_above(app.win) is False, "it is not kept on top")
        rm = sc[0][1]
        S["want"] = (rm[0] + 120, rm[1] + 70)
        ok(place.put(app.win, *S["want"]), "it can be asked to move")

    @step(900)
    def a1():
        r = place.rect(app.win)
        ok(near(r[:2], S["want"]), "and it is where it was sent", f"{r} for {S['want']}")
        ok(near(r[2:], S["r0"][2:]), "at the size it had", f"{r}")
        shot("main_moved")
        app.set_compact(True)

    @step(1600)
    def a2():
        group("the compact player")
        c = C(); r = place.rect(c); S["c0"] = r
        u = unit(c); rm = room()
        ok(c.get_visible() and not app.win.get_visible(), "the compact player shows, the big window is off the screen")
        ok(not c.notice.get_reveal_child(), "with no notice in it", c.notice.text.get_label())
        ok(near((r[0] + r[2], r[1] + r[3]), (rm[0] + rm[2] - round(20 * u), rm[1] + rm[3] - round(20 * u)), 3), "it comes up down in the right corner of the screen, clear of the taskbar",
           f"{r} in the room {rm}, one unit is {u} dots")
        ok(core().settings.get("window_pos") == [int(S["want"][0]), int(S["want"][1])] or near(core().settings.get("window_pos"), S["want"]), "where the big window stood has been noted", str(core().settings.get("window_pos")))
        ok(place.tops() and place.is_above(c) is True and c.b_top.get_visible() and c.b_top.has_css_class("on"), "it is kept on top of other windows, and its pin is lit", f"tops {place.tops()}, above {place.is_above(c)}")
        if W.WIN:
            hm, hc = plat.window_handle(app.win, hidden=True), plat.window_handle(c, hidden=True)
            ok(bool(hm) and bool(hc) and hm != hc, "Windows knows the two windows apart", f"{hm}, {hc}")
        shot("compact_corner")
        core().notify(NOTE, "info")

    @step(1500)
    def a3():
        c = C(); r = place.rect(c); c0 = S["c0"]
        ok(r[3] > c0[3] + 20, "a notice makes it higher", f"{c0} -> {r}")
        ok(near((r[0] + r[2], r[1] + r[3]), (c0[0] + c0[2], c0[1] + c0[3])), "and it grows upwards: its lower edge stays where it was (it does not slide under the taskbar)", f"{c0} -> {r}")
        shot("compact_notice")
        c.notice.set_reveal_child(False)

    @step(1500)
    def a4():
        r = place.rect(C())
        ok(near(r, S["c0"]), "the notice gone: it is back at its place exactly", f"{S['c0']} -> {r}")
        if W.WIN:
            print("NOTE the window got lower again:", getattr(app, "compact_lowered", None), flush=True)
        rm = room()
        S["c1want"] = (rm[0] + 60, rm[1] + 80)
        place.put(C(), *S["c1want"])

    @step(1800)
    def a5():
        r = place.rect(C()); S["c1"] = r
        ok(near(r[:2], S["c1want"]), "moved up to the left", f"{r}")
        core().notify(NOTE, "info")

    @step(1500)
    def a6():
        r = place.rect(C())
        ok(near(r[:2], S["c1"][:2]) and r[3] > S["c1"][3] + 20, "up there a notice makes it grow downwards: its upper edge stays", f"{S['c1']} -> {r}")
        C().notice.set_reveal_child(False)

    @step(1200)
    def a7():
        C().b_top.emit("clicked")

    @step(800)
    def a8():
        ok(place.is_above(C()) is False and not C().b_top.has_css_class("on") and core().settings.get("compact_top") is False, "the pin clicked: other windows may cover it now", str(place.is_above(C())))
        C().b_top.emit("clicked")

    @step(800)
    def a9():
        ok(place.is_above(C()) is True and C().b_top.has_css_class("on") and core().settings.get("compact_top") is True, "clicked again: on top", str(place.is_above(C())))
        app.set_compact(False)

    @step(1600)
    def a10():
        group("back and forth")
        r = place.rect(app.win)
        ok(app.win.get_visible() and near(r[:2], S["want"]), "back to the big window: it stands where it stood", f"{r} for {S['want']}")
        ok(near(core().settings.get("compact_pos"), S["c1"]), "the compact player's place has been noted", str(core().settings.get("compact_pos")))
        ok(place.is_above(app.win) is False, "the big window is not kept on top")
        shot("main_back")
        app.set_compact(True)

    @step(1600)
    def a11():
        r = place.rect(C())
        ok(near(r, S["c1"]), "the compact player again: where it stood last", f"{S['c1']} -> {r}")
        ok(place.is_above(C()) is True, "and on top again")
        app.set_compact(False)

    @step(1200)
    def a12():
        core().settings.set("compact_pos", [90000, 70000, 474, 148])            # a screen that is not there any more
        app.set_compact(True)

    @step(1600)
    def a13():
        c = C(); r = place.rect(c); u = unit(c); rm = room()
        ok(near((r[0] + r[2], r[1] + r[3]), (rm[0] + rm[2] - round(20 * u), rm[1] + rm[3] - round(20 * u)), 3), "a noted place on a screen that is gone: the corner again", f"{r}")
        app.set_compact(False)

    @step(1200)
    def a14():
        rm = room()
        S["last"] = (rm[0] + 200, rm[1] + 40)
        place.put(app.win, *S["last"])

    @step(900)
    def a15():
        ok(near(place.rect(app.win)[:2], S["last"]), "the big window moved once more, for the next start", str(place.rect(app.win)))
        json.dump({"last": S["last"], "size": place.rect(app.win)[2:]}, open(os.path.join(DATA, "place-test.json"), "w"))
elif START:
    @step(2200)
    def b0():
        group("the next start")
        want = json.load(open(os.path.join(DATA, "place-test.json")))
        r = place.rect(app.win)
        ok(BEFORE.get("window_pos") is not None and near(BEFORE.get("window_pos"), want["last"]), "closing Mewsic had noted where the big window stood", str(BEFORE.get("window_pos")))
        ok(near(r[:2], want["last"]), "the big window comes up where it stood", f"{r} for {want['last']}")
        ok(near(r[2:], want["size"], 3), "at the size it had", f"{r} for {want['size']}")
        shot("start_main")
        rm = room()
        S["cwant"] = (rm[0] + 300, rm[1] + 200)
        app.set_compact(True)

    @step(1500)
    def b1():
        place.put(C(), *S["cwant"])

    @step(1800)
    def b2():
        r = place.rect(C())
        ok(near(r[:2], S["cwant"]), "the compact player is put somewhere, and Mewsic is closed from it", str(r))
        json.dump({"compact": list(r)}, open(os.path.join(DATA, "place-test2.json"), "w"))
else:
    @step(2200)
    def c0():
        group("started as the compact player")
        want = json.load(open(os.path.join(DATA, "place-test2.json")))["compact"]
        c = C()
        ok(c is not None and c.get_visible() and not app.win.get_visible(), "Mewsic starts as the compact player")
        r = place.rect(c)
        ok(near(BEFORE.get("compact_pos"), want), "closing Mewsic had noted where the compact player stood", str(BEFORE.get("compact_pos")))
        ok(near(r, want), "it comes up where it stood", f"{r} for {want}")
        ok(place.is_above(c) is True, "on top")
        if W.WIN:
            hm, hc = plat.window_handle(app.win, hidden=True), plat.window_handle(c, hidden=True)
            ok(bool(hm) and bool(hc) and hm != hc, "Windows knows the two windows apart, though the big one was never on screen", f"{hm}, {hc}")
        shot("start_compact")
        app.set_compact(False)

    @step(1600)
    def c1():
        want = json.load(open(os.path.join(DATA, "place-test.json")))
        r = place.rect(app.win)
        ok(app.win.get_visible() and near(r[:2], want["last"]), "the full window comes up where it stood two starts ago", f"{r} for {want['last']}")
        ok(place.is_above(app.win) is False, "and is not kept on top")

began_ = []


def on_activate(_a):
    if not began_:
        began_.append(1); GLib.timeout_add(700, run_next)


app.connect_after("activate", on_activate)
plat.mark_running(); plat.app_identity(config.APP_ID)
rc = app.run([sys.argv[0]])
ok(rc == 0, "Mewsic closed in the ordinary way", f"return value {rc}")
try:
    left = json.load(open(SET))
except Exception as e:
    left = {"error": str(e)}
if not START and not SMALL:
    ok(near(left.get("window_pos"), S.get("last")), "closed from the big window: its place is in the settings", str(left.get("window_pos")))
elif START:
    ok(left.get("compact") is True and near((left.get("compact_pos") or [0, 0])[:2], S.get("cwant")), "closed from the compact player: its place is in the settings", str(left.get("compact_pos")))
W.done()
