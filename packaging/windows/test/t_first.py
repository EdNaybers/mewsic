"""The very first start of Mewsic on a computer: nothing stored yet. The welcome comes up, proposes the Music folder,
takes the folder it is given, shows the looks and the few choices, and after "Start listening" the library is read in.
Pictures of every page are taken. Runs on Windows (inside Mewsic's own Python) and on Linux."""
import os, sys, json, time
import wintest as W
from wintest import ok, group

DATA = os.environ.get("MEWSIC_DATA") or W.fresh("first-data")
os.environ["MEWSIC_DATA"] = DATA
os.makedirs(DATA, exist_ok=True)
ok(not os.path.exists(os.path.join(DATA, "settings.json")), "this is a first start: nothing is stored yet", DATA)
E = W.expected()
SHOTS = os.path.join(W.RESULTS, "shots"); os.makedirs(SHOTS, exist_ok=True)

import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gtk, Gdk
from mew import app as A, config, plat, themes

app = A.App()
todo, shot_n, notes = [], [0], []
core = lambda: app.core


def shot(name):
    shot_n[0] += 1
    base = os.path.join(SHOTS, f"{shot_n[0]:02d}_{name}")
    try:
        if W.WIN:
            from PIL import ImageGrab
            im = ImageGrab.grab(all_screens=False).convert("RGB")
            if im.width > 1600:
                im = im.resize((1600, int(im.height * 1600 / im.width)))
            im.save(base + ".jpg", quality=82)
        else:
            w = app.welcome if getattr(app, "welcome", None) is not None else app.win
            sn = Gtk.Snapshot()
            Gtk.WidgetPaintable.new(w).snapshot(sn, w.get_width(), w.get_height())
            w.get_renderer().render_texture(sn.to_node(), None).save_to_png(base + ".png")
        print("shot", os.path.basename(base), flush=True)
    except Exception as e:
        print("picture:", e, flush=True)


def step(delay_ms):
    def deco(fn):
        todo.append(("do", delay_ms, fn)); return fn
    return deco


def until(label, cond, timeout_ms=20000):
    todo.append(("until", timeout_ms, (label, cond)))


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


def texts(w):
    out = []
    def walk(x):
        if isinstance(x, Gtk.Label) and x.get_mapped():
            out.append(x.get_label() or "")
        c = x.get_first_child()
        while c is not None:
            walk(c); c = c.get_next_sibling()
    walk(w)
    return out


until("the welcome comes up by itself", lambda: getattr(app, "welcome", None) is not None and app.welcome.get_visible(), 20000)


@step(1500)
def page_music():
    group("where is the music")
    o = core().notify
    core().notify = lambda text, kind="info", *a, **k: (notes.append((kind, text)), o(text, kind, *a, **k))[1]
    w = app.welcome
    t = texts(w)
    print("proposed:", w.dirs, "| default:", config.default_library(), flush=True)
    home_music = os.path.join(os.path.expanduser("~"), "Music")
    if os.path.isdir(home_music):
        ok(len(w.dirs) == 1 and os.path.normcase(os.path.normpath(w.dirs[0])) == os.path.normcase(os.path.normpath(config.default_library()[0])) and os.path.isdir(w.dirs[0]),
           "it proposes the folder this system calls Music", str(w.dirs))
    else:
        ok(w.dirs == [], "with no Music folder on this system, it proposes none", str(w.dirs))
    ok(any("only reads your music" in x for x in t), "and says that the music is only read")
    where = plat.short_home(config.DATA)
    ok(any(where in x for x in t), "and where it keeps its own things", where)
    shot("welcome_music")
    w.dirs = []
    w.add(os.path.join(W.SAMPLES, "Music"))


until("the folder it is given is counted", lambda: any(str(len(E["tracks"])) in x or "music file" in x or "track" in x for x in texts(app.welcome)), 15000)


@step(700)
def page_music_2():
    print("the page says:", [x for x in texts(app.welcome) if x][:8], flush=True)
    shot("welcome_music_folder_added")
    app.welcome.go(1)


@step(1500)
def page_look():
    group("a look")
    w = app.welcome
    ok(w.at == 1, "the looks are the second step")
    w._try("synthwave")


@step(900)
def page_look_2():
    ok(themes.canonical(app.theme) == "synthwave", "a look that is clicked is tried on at once", str(app.theme))
    shot("welcome_look")
    app.welcome._try("aurora")
    app.welcome.go(1)


@step(1200)
def page_choices():
    group("a few choices")
    w = app.welcome
    t = texts(w)
    ok(w.at == 2 and any("Even out the loudness" in x for x in t), "the choices are the third step")
    if W.WIN:
        ok(w.w_open is None and not any("double-click" in x for x in t), "it does not offer to become the app that opens music files (on Windows that is the person's own choice, in Windows' settings)")
        ok(not any("file manager" in x or "PipeWire" in x for x in t), "and uses no word that belongs to Linux", str([x[:60] for x in t if "file manager" in x]))
    ok(w.b_next.get_label() == "Start listening", "the last button says Start listening", w.b_next.get_label())
    shot("welcome_choices")
    ok(not w.w_art.get_active() and not w.w_lyrics.get_active() and any("track's length" in x for x in t), "covers and lyrics are asked about one by one, both are off to begin with, and what goes to the lyrics service is named in full")
    w.w_lyrics.set_active(True)
    w.go(1)


until("after Start listening the folder is read in", lambda: getattr(app, "welcome", None) is None and not core().scanner.running and core().db.val("SELECT COUNT(*) FROM tracks") == len(E["tracks"]), 60000)


@step(2500)
def after():
    group("afterwards")
    s = core().settings
    ok(s.get("welcomed") is True and [os.path.normpath(d) for d in s.get("library_dirs")] == [os.path.normpath(os.path.join(W.SAMPLES, "Music"))], "the choice is kept", str(s.get("library_dirs")))
    ok(s.get("lyrics_auto") is True and s.get("art_auto") is False, "so are the two about going online, each for itself", f"{s.get('art_auto')} {s.get('lyrics_auto')}")
    s.set("lyrics_auto", False)
    ok(core().db.val("SELECT COUNT(*) FROM albums") >= len(E["albums"]) if isinstance(E.get("albums"), list) else core().db.val("SELECT COUNT(*) FROM albums") >= 6, "the albums are there")
    shot("after_welcome")
    bad = [n for n in notes if n[0] == "warn"]
    ok(not bad, "nothing went wrong along the way", str(bad[:3]))


app.connect_after("activate", lambda a: GLib.timeout_add(700, run_next))
plat.mark_running(); plat.app_identity(config.APP_ID)
rc = app.run([sys.argv[0]])
ok(rc == 0, "Mewsic closed in the ordinary way", f"return value {rc}")
st = {}
try:
    st = json.load(open(os.path.join(DATA, "settings.json"), encoding="utf-8"))
except Exception as e:
    print("settings:", e)
ok(st.get("welcomed") is True, "and a second start will not ask again")
W.done()
