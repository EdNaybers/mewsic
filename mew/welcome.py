"""The first start: where the music is, a look, and a few choices, in three steps. It comes by itself once, on a computer where Mewsic
has not been used before. Settings, under About, opens it again. Nothing here is final: everything it asks is in Settings too."""
import os, threading
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, Gsk, Gio, GLib, GdkPixbuf, Graphene
from . import config, plat, themes, defaultapp, uiscale
from .scanner import walk
from .widgets import label, button, clear, named, described, mark_on

WIDE, HIGH, TOP = 704, 770, 186


def wanted(core):
    """Show it by itself? Where nobody has used Mewsic before, until it was finished or closed."""
    s = core.settings
    return not s.get("welcomed") and s.get("library_dirs") is None


def count_music(path, stop):
    """How many music files are in this folder and below it, counted the way the library check finds them."""
    n = len(walk([path], stop, count=True)[0])
    return None if stop.is_set() else n


class Small(Gtk.Widget):
    """A picture of a fixed size with round corners, whatever the size of the file."""
    def __init__(self, w, h, r=9):
        super().__init__(); self.w, self.h, self.r, self.tx = w, h, r, None
        self.set_halign(Gtk.Align.CENTER)

    def do_measure(self, orientation, _for):
        n = self.w if orientation == Gtk.Orientation.HORIZONTAL else self.h
        return n, n, -1, -1

    def show(self, texture):
        self.tx = texture; self.queue_draw()

    def do_snapshot(self, s):
        if self.tx is not None:
            r = Graphene.Rect().init(0, 0, self.w, self.h); rr = Gsk.RoundedRect(); rr.init_from_rect(r, self.r)
            s.push_rounded_clip(rr); s.append_texture(self.tx, r); s.pop()


class Tile(Gtk.Button):
    """A theme: its picture on its own ground, and its name."""
    W, H = 110, 55

    def __init__(self, key, cb):
        super().__init__(); self.add_css_class("look"); self.key = key
        self.pic = Small(self.W, self.H)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); v.append(self.pic); v.append(label(themes.short(key), css="small", xalign=0.5))
        self.set_child(v)
        self.set_tooltip_text(f"{themes.short(key)}: {themes.tagline(key)}"); named(self, f"{themes.short(key)}: {themes.tagline(key)}")
        self.connect("clicked", lambda _b: cb(key))


def scene(key, width):
    """The theme's picture, drawn this wide."""
    data = Gio.MemoryInputStream.new_from_bytes(GLib.Bytes.new(themes.picture(key, config.ART)))
    return GdkPixbuf.Pixbuf.new_from_stream_at_scale(data, width, -1, True, None)


def tile_picture(key, scale=2):
    """The theme's picture on the color of its side menu, small. Made away from the window's thread."""
    t = themes.get(key)
    w, h = Tile.W * scale, Tile.H * scale
    c = [int(t["bg1"][i:i + 2], 16) for i in (1, 3, 5)]
    out = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h); out.fill((c[0] << 24) | (c[1] << 16) | (c[2] << 8) | 255)
    pb = scene(key, int(w * 1.12))
    x, y = -int(w * 0.06), h - pb.get_height()
    pb.composite(out, 0, max(0, y), w, h - max(0, y), x, y, 1.0, 1.0, GdkPixbuf.InterpType.BILINEAR, 255)
    return out


class Welcome(Gtk.Window):
    def __init__(self, app):
        super().__init__(transient_for=app.win, modal=True, title="Welcome to Mewsic", default_width=WIDE, default_height=min(HIGH, self._room(app.win)), resizable=True)
        self.add_css_class("mew-dialog"); self.add_css_class("welcome")
        self.app, self.s = app, app.core.settings
        self.stop = threading.Event()
        again = self.s.get("library_dirs")
        self.dirs = list(again) if again else config.default_library()
        self.counts = {}
        self.done = False
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        # the theme's picture, with the title in its sky
        self.banner = Gtk.Picture(content_fit=Gtk.ContentFit.COVER, can_shrink=True, valign=Gtk.Align.END); self.banner.set_size_request(-1, TOP)
        top = Gtk.Overlay(child=self.banner); top.add_css_class("welcome-top"); top.set_overflow(Gtk.Overflow.HIDDEN)
        self.head = label("", css="h1", wrap=True); self.sub = label("", wrap=True)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, valign=Gtk.Align.START); words.add_css_class("words"); words.append(self.head); words.append(self.sub)
        top.add_overlay(words)
        root.append(top)
        self.stack = Gtk.Stack(vexpand=True, transition_type=Gtk.StackTransitionType.NONE)
        for name, page in (("music", self._music()), ("look", self._look()), ("choices", self._choices())):
            self.stack.add_named(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=page, vexpand=True), name)
        root.append(self.stack)
        foot = Gtk.Box(spacing=8, margin_start=20, margin_end=20, margin_top=10, margin_bottom=16)
        self.dots = [Gtk.Box(valign=Gtk.Align.CENTER) for _ in range(3)]
        dots = Gtk.Box(spacing=7, hexpand=True, valign=Gtk.Align.CENTER)
        for d in self.dots:
            d.add_css_class("dot"); dots.append(d)
        foot.append(dots)
        self.b_back = button(text="Back", cb=lambda: self.go(-1)); self.b_next = button(text="Next", css="go", cb=lambda: self.go(1))
        foot.append(self.b_back); foot.append(self.b_next)
        root.append(foot)
        self.set_child(root)
        self.at = 0
        self._show_theme(themes.canonical(self.s.get("theme")))
        self.go(0)
        k = Gtk.EventControllerKey(); k.connect("key-pressed", self._key); self.add_controller(k)
        self.connect("close-request", self._closed)
        threading.Thread(target=self._paint, daemon=True).start()
        app.ask_desktop()

    @staticmethod
    def _room(win=None):
        """The height the screen has room for."""
        return max(420, uiscale.fit(WIDE, HIGH, win)[1])

    def _key(self, _c, kv, *_):
        if kv == Gdk.KEY_Escape:
            self.close(); return True
        return False

    # ---- steps
    TEXTS = [("Welcome to Mewsic", "A music player for the music you own. First: where is it?"),
             ("Pick a look", "Click one to try it on. The palette button at the top right has them all, any time."),
             ("A few choices", "Each of them is in Settings as well, so nothing here is final.")]

    def go(self, d):
        if d > 0 and self.at == 2:
            return self.finish()
        self.at = max(0, min(2, self.at + d))
        self.stack.set_visible_child_name(("music", "look", "choices")[self.at])
        self.banner.set_size_request(-1, TOP if self.at != 1 else TOP - 72)            # room for every row of looks
        self.head.set_label(self.TEXTS[self.at][0]); self.sub.set_label(self.TEXTS[self.at][1])
        for i, x in enumerate(self.dots):
            (x.add_css_class if i == self.at else x.remove_css_class)("on")
        self.b_back.set_visible(self.at > 0)
        self._say_next()
        self.b_next.grab_focus()

    def _say_next(self):
        self.b_next.set_label(("Next" if self.dirs else "Skip for now") if self.at == 0 else ("Next" if self.at == 1 else "Start listening" if self.dirs else "Done"))

    def _page(self):
        p = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for m, n in (("top", 14), ("bottom", 8), ("start", 22), ("end", 22)):
            getattr(p, f"set_margin_{m}")(n)
        return p

    # ---- 1: folders
    def _music(self):
        p = self._page()
        self.rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); p.append(self.rows)
        b = button("plus", "Add a folder", tip="Pick a folder that holds music. Folders inside it are included.", cb=lambda: self._pick()); b.set_halign(Gtk.Align.START); p.append(b)
        p.append(label("Mewsic only reads your music. It never changes, renames or moves a file. What it keeps (its index, playlists, hearts and settings) is in "
                       + plat.short_home(config.DATA) + ".", css=("dim", "small"), wrap=True))
        self._folders()
        return p

    def _folders(self):
        clear(self.rows)
        for d in self.dirs:
            r = Gtk.Box(spacing=10); r.add_css_class("card"); r.add_css_class("bk-row")
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            v.append(label(d, css="name", wrap=True)); n = label(self._count_text(d), css=("dim", "small")); v.append(n)
            r.append(v)
            x = button("close", tip=f"Leave this folder out: {d}", css=("flat", "round"), cb=lambda d=d: self._drop(d)); x.set_valign(Gtk.Align.CENTER); r.append(x)
            self.rows.append(r)
            if d not in self.counts:
                self.counts[d] = ""
                threading.Thread(target=self._count, args=(d,), daemon=True).start()
        if not self.dirs:
            self.rows.append(label("No folder yet. Pick the one that holds your music; you can add more than one.", css="dim", wrap=True))
        if hasattr(self, "b_next"):
            self._say_next()

    def _count_text(self, d):
        n = self.counts.get(d, "")
        if n == "" or n is None:
            return "Looking inside..."
        return "No music files in here yet" if n == 0 else f"{n:,} music file{'s' if n != 1 else ''}"

    def _count(self, d):
        n = count_music(d, self.stop)
        def show():
            if n is not None and not self.stop.is_set():
                self.counts[d] = n; self._folders()
            return False
        GLib.idle_add(show)

    def _pick(self):
        dlg = Gtk.FileDialog(title="Choose a music folder")
        if self.dirs:
            dlg.set_initial_folder(Gio.File.new_for_path(os.path.dirname(self.dirs[-1]) or "/"))
        def got(dl, res):
            try:
                f = dl.select_folder_finish(res)
            except GLib.Error:
                return
            self.add(f.get_path())
        dlg.select_folder(self, None, got)

    def add(self, path):
        """A folder inside one that is there already is part of it; one that holds others takes their place."""
        if not path:
            return
        path = os.path.normpath(path)
        inside = plat.inside
        if any(inside(path, d) for d in self.dirs):
            return
        self.dirs = [d for d in self.dirs if not inside(d, path)] + [path]
        self._folders()

    def _drop(self, d):
        self.dirs = [x for x in self.dirs if x != d]; self._folders()

    # ---- 2: the look
    def _look(self):
        p = self._page()
        self.tiles = {}
        flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=2, max_children_per_line=5, homogeneous=True, row_spacing=8, column_spacing=8, valign=Gtk.Align.START)
        for k in themes.ORDER:
            t = Tile(k, self._try); self.tiles[k] = t; flow.append(t); t.get_parent().set_focusable(False)
        p.append(flow)
        return p

    def _paint(self, keys=themes.ORDER):
        for k in keys:
            if self.stop.is_set():
                return
            try:
                pb = tile_picture(k)
            except Exception as e:
                print("theme picture:", k, e); continue
            GLib.idle_add(lambda k=k, pb=pb: self.tiles[k].pic.show(Gdk.Texture.new_for_pixbuf(pb)) or False)

    def desktop_changed(self):
        """The desktop's colors came in, or changed. Housecat's pictures have them in them."""
        self._paint(("housecat",))
        if themes.at_home(self.app.theme):
            self._show_theme(self.app.theme)

    def _try(self, k):
        self.app.pick_theme(k); self._show_theme(k)

    def _show_theme(self, k):
        for key, t in self.tiles.items():
            mark_on(t, key == k)
        try:
            pb = scene(k, int(WIDE * max(1, uiscale.sharp(self))))
            self.banner.set_paintable(Gdk.Texture.new_for_pixbuf(pb))
        except Exception as e:
            print("theme picture:", k, e)

    # ---- 3: choices
    def _choices(self):
        p = self._page()
        def row(title, text, on):
            r = Gtk.Box(spacing=14); r.add_css_class("set-row")
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
            v.append(label(title, css="name", wrap=True)); v.append(label(text, css="desc", wrap=True)); r.append(v)
            w = Gtk.Switch(active=on, valign=Gtk.Align.CENTER); named(w, title); described(w, text); r.append(w); p.append(r)
            return w
        s = self.s
        self.w_level = row("Even out the loudness", "Quiet and loud recordings play at the same level, and albums keep their own ups and downs. Mewsic measures every track for it once, "
                           "in the background and at the lowest priority. With a large library that takes a while.", s.get("leveling_mode") != "off")
        self.w_ahead = row("Have covers ready", "Makes small copies of all covers in the background, so the walls open at once. About 60 kB for every cover, in Mewsic's own folder.", bool(s.get("covers_ahead")))
        self.w_art = row("Look up missing covers", "Asks MusicBrainz and the Cover Art Archive, by the names of the artist and the album. Off, it asks only when you press a button for it.", bool(s.get("art_auto")))
        self.w_lyrics = row("Look up missing lyrics", "Asks LRCLIB, by the names of the artist, the album and the track, and the track's length. Off, it asks only when you press a button for it.", bool(s.get("lyrics_auto")))
        self.w_open = None
        if defaultapp.installed() and not defaultapp.is_mewsic():
            was = defaultapp.current()[1]
            self.w_open = row("Open music files in Mewsic", "When you double-click them in the file manager." + (f" Now they open in {was}. Settings can give them back." if was else ""), False)
        return p

    # ---- the end
    def finish(self):
        s, app = self.s, self.app
        self.done = True
        new = self.dirs != (s.get("library_dirs") or [])
        s.set("library_dirs", list(self.dirs))
        s.set("leveling_mode", ("auto" if s.get("leveling_mode") == "off" else s.get("leveling_mode")) if self.w_level.get_active() else "off")
        s.set("covers_ahead", self.w_ahead.get_active())
        s.set("art_auto", self.w_art.get_active()); s.set("lyrics_auto", self.w_lyrics.get_active())
        s.set("default_asked", True)
        err = defaultapp.take(s) if self.w_open is not None and self.w_open.get_active() else ""
        self.close()
        if self.dirs and new:
            app.core.rescan()
        elif err:
            app.core.notify(err, "warn")
        elif not self.dirs:
            app.core.notify("No music folder yet. Choose one here or in Settings whenever you like; files dropped on the window play too.", "info")

    def _closed(self, *_):
        self.stop.set()
        self.s.set("welcomed", True)
        if not self.done and self.s.get("library_dirs") is None:
            self.s.set("library_dirs", [])            # closed without an answer: nothing is searched, the empty page offers to choose a folder
        self.app.welcome = None
        return False


def show(app):
    if app.welcome is None:
        app.welcome = Welcome(app)
    app.welcome.present()
    return app.welcome
