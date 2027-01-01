"""Mewsic's window: header, sidebar, pages, player bar, menus and dialogs."""
import os, sys, glob, time, random, signal, locale
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gsk", "4.0")
from gi.repository import Gtk, Gdk, Gio, GLib, GObject, Pango
from . import config, plat, themes, housecat, update, backup, uiscale, place, pin
from .core import Core, SMART
from .art import ArtStore, SOON
from .perf import Perf
from .governor import Governor
from .widgets import mark_on, label, button, icon, set_icon, Cover, Menu, CatWidget, bind_album_cover, fmt_time, fmt_long, clear, kept_popover, open_popover, set_heart
from . import views, widgets, sleepui, lately, tone, toneui
from .edges import Edges

# Starting GTK switched this process to the desktop's language. Two things of it do not fit here. Where decimals are written with a comma, the
# MilkDrop engine would read the 0.98 of a preset as 0; and where text runs from right to left the window would be mirrored, though Mewsic speaks English.
locale.setlocale(locale.LC_NUMERIC, "C")
Gtk.Widget.set_default_direction(Gtk.TextDirection.LTR)


def load_fonts():
    """Make the bundled fonts available to this app only (nothing is installed system-wide)."""
    d = os.path.join(config.ART, "fonts")
    files = sorted(glob.glob(os.path.join(d, "*.ttf")))
    if plat.WIN:
        # These are variable fonts: one file, every weight. Windows' text system, as GTK uses it, gives all weights the
        # letter widths of the thinnest, and bold words come out squeezed. The Windows version carries one file per weight.
        files = sorted(glob.glob(os.path.join(d, "static", "*.ttf"))) or files
    plat.load_fonts(files)


class PlayerBar(Gtk.Box):
    def __init__(self, app):
        super().__init__(spacing=14)
        self.add_css_class("playerbar")
        self.app, core = app, app.core
        self._drag_until = 0.0
        # left: what is playing
        left = Gtk.Button(tooltip_text="Open Now Playing: big cover, lyrics and the visualizer"); left.add_css_class("flat"); left.add_css_class("now")
        lb = Gtk.Box(spacing=12)
        self.cover = Cover(self.COVER, "mini", area=None); lb.append(self.cover)        # as high as the bar has room for (see fit)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
        self.title = label("Nothing playing", css="title"); self.sub = label("Pick an album, or press Play for random albums", css=("dim", "small"))
        v.append(self.title); v.append(self.sub); lb.append(v)
        left.set_child(lb); left.connect("clicked", lambda *_: app.nav("now"))
        lead = Gtk.Box(spacing=6); lead.append(widgets.flex(left, 142, 330)); self.append(widgets.flex(lead, 0, None)); self.left = left         # gives way in a small window; so do the seek bar, the volume and the shortcuts
        widgets.named(left, "Nothing playing"); widgets.described(left, left.get_tooltip_text())
        self.heart = button("heart", css=("flat", "round", "heart"), cb=self._love)
        self.heart.set_valign(Gtk.Align.CENTER); self.heart.set_sensitive(False)
        set_heart(self.heart, False)
        self.addb = widgets.add_button(lambda b: core.current() and app.add_track_menu(b, core.current()["t"], above=True))
        pair = Gtk.Box(valign=Gtk.Align.CENTER); pair.append(self.heart); pair.append(self.addb)
        lead.append(pair)
        # center: transport and seek
        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True, valign=Gtk.Align.CENTER)
        tr = Gtk.Box(spacing=8, halign=Gtk.Align.CENTER)
        self.shuffle = button("shuffle", css=("toggle", "mode"), cb=lambda: core.set_shuffle(not core.settings.get("shuffle")))
        self.prev = button("prev", tip="Previous track (or back to the start of this one)", css="transport", cb=core.prev, size=18)
        self.play = button("play", tip="Play (Space)", css="play-main", cb=core.toggle, size=20)
        self.next = button("next", tip="Next track (Ctrl+Right)", css="transport", cb=core.next, size=18)
        self.leap = button("leap", tip=widgets.LEAP_TIP, css=("transport", "leap"), cb=app.next_album, size=18); app.leap_menu_at(self.leap, above=True)
        self.repeat = button("repeat", tip="Repeat: off, whole queue, this track", css=("toggle", "mode"), cb=self._cycle_repeat)
        for w in (self.shuffle, self.prev, self.play, self.next, self.leap, self.repeat):
            w.set_valign(Gtk.Align.CENTER); tr.append(w)
        tr.set_layout_manager(widgets.RowLayout(8, spare=(self.leap,)))      # in the narrowest window the row does without the cat
        mid.append(tr)
        sk = Gtk.Box(spacing=8)
        self.pos = label("0:00", css="timelabel", xalign=1.0); self.dur = label("0:00", css="timelabel")
        self.seek = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 1)
        self.seek.set_draw_value(False); self.seek.set_hexpand(True); self.seek.set_tooltip_text("Drag or click to jump within the track")
        widgets.named(self.seek, "Position in the track")
        self.seek.connect("change-value", self._on_seek)
        sk.append(self.pos); sk.append(self.seek); sk.append(self.dur)
        mid.append(sk); self.append(widgets.flex(mid, 214, 330, hexpand=True))
        # right: what is done to the sound, volume, shortcuts
        right = Gtk.Box(spacing=4, valign=Gtk.Align.CENTER)
        # one button with two signs: the bars for the tone controls, and beside them, while leveling is on, the one for that
        self.tone_sign, self.level_sign, signs = icon("tone"), icon("level"), Gtk.Box(spacing=6)
        signs.append(self.tone_sign); signs.append(self.level_sign)
        self.sound = button(css=("toggle", "sound"), cb=lambda: app.sound_popover(self.sound)); self.sound.set_child(signs)
        right.append(self.sound)
        self.vol_icon = button("volume", tip="Mute or unmute", css="toggle", cb=self._mute)
        self.vol = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 1, 0.01)
        self.vol.set_draw_value(False); self.vol.set_value(core.settings.get("volume"))
        self.vol.set_tooltip_text("Volume. At 100% with leveling off, samples go to the sound system untouched.")
        widgets.named(self.vol, "Volume")
        self.vol.connect("value-changed", lambda s: (core.settings.set("volume", round(s.get_value(), 3), save=False), self._vol_icon()))
        right.append(self.vol_icon); right.append(widgets.flex(self.vol, 44, 96))
        self.sleep = sleepui.make_button(app); right.append(self.sleep)
        self._sleep_word = ""
        # three shortcuts to pages that are in the side menu as well: the first thing a small window does without
        short = Gtk.Box(valign=Gtk.Align.CENTER); short.set_layout_manager(widgets.SpareLayout(4))
        short.append(button("lyrics", tip="Lyrics", css="toggle", cb=lambda: app.nav("now", tab="lyrics")))
        short.append(button("viz", tip="Visualizer", css="toggle", cb=lambda: app.nav("now", tab="viz")))
        short.append(button("queue", tip="Queue: what plays next", css="toggle", cb=lambda: app.nav("queue")))
        right.append(short)
        self.append(right)
        self._muted = None
        self._settle = 3; self._pos_text = None; self._pos_set = -9.0
        self.sync_modes()
        self._timer = 0
        self.connect("map", lambda *_: self.wake())
        self.wake()

    def wake(self):
        """The clock of the bar runs while there is something for it to move: music that plays in a window that can be seen."""
        if not self._timer:
            self._timer = GLib.timeout_add(250, self._tick)

    COVER, COVER_SMALL, WIDE = 70, 50, 900

    def fit(self, width):
        """The cover fills the height of the bar. In a small window it is a small one, so that the title keeps its room."""
        size = self.COVER if width >= self.WIDE else self.COVER_SMALL
        if size != self.cover.size:
            self.cover.resize(size)
            (self.left.remove_css_class if size == self.COVER else self.left.add_css_class)("small")
            it = self.app.core.current()
            a = self.app.album_row(it["t"].get("album_id")) if it else None
            if a:
                bind_album_cover(self.cover, self.app.art, a)

    def _love(self):
        it = self.app.core.current()
        if it:
            self.app.core.set_loved("track", it["t"]["id"], not it["t"].get("loved"))

    def sync_heart(self):
        it = self.app.core.current()
        self.heart.set_sensitive(bool(it) and not it["t"].get("outside"))
        set_heart(self.heart, bool(it and it["t"].get("loved")))
        widgets.allow_add(self.addb, it["t"] if it else None)

    def _cycle_repeat(self):
        s = self.app.core.settings
        s.set("repeat", {"off": "all", "all": "one", "one": "off"}[s.get("repeat")])
        self.sync_modes()

    def sync_modes(self):
        s = self.app.core.settings
        mark_on(self.shuffle, s.get("shuffle"))
        self.shuffle.set_tooltip_text("Shuffle is ON: tracks play in random order.\nClick to switch it off and play in normal order." if s.get("shuffle") else
                                      "Shuffle is OFF: tracks play in normal order.\nClick to switch it on. It stays on until you click again, or until you play whole albums (Random albums, Shuffle albums).")
        rep = s.get("repeat")
        set_icon(self.repeat, "repeat-one" if rep == "one" else "repeat")
        mark_on(self.repeat, rep != "off")
        self.repeat.set_tooltip_text({"off": "Repeat is off. Click to repeat the whole queue.", "all": "Repeating the whole queue. Click to repeat just this track.", "one": "Repeating this track. Click to turn repeat off."}[rep])
        mode, tone_on = s.get("leveling_mode"), tone.on(s)
        leveled = mode != "off"
        self.level_sign.set_visible(leveled); (self.sound.add_css_class if leveled else self.sound.remove_css_class)("leveled")
        (self.tone_sign.add_css_class if tone_on else self.tone_sign.remove_css_class)("lit")
        mark_on(self.sound, leveled or tone_on)
        self.sound.set_tooltip_text("Leveling and tone controls.\n" + {"off": "Leveling is off: every track plays at its original volume.", "track": "Leveling is on: every track matched.",
                                     "album": "Leveling is on: albums matched, balance inside an album kept.",
                                     "auto": "Leveling is on, automatic: album balance when an album plays in order, track by track otherwise."}[mode] +
                                    f"\nThe tone controls are {'on' if tone_on else 'off'}.\nClick to change.")

    def _mute(self):
        s = self.app.core.settings
        if self._muted is None:
            self._muted = s.get("volume"); self.vol.set_value(0)
        else:
            self.vol.set_value(self._muted or 0.6); self._muted = None

    def _vol_icon(self):
        set_icon(self.vol_icon, "mute" if self.vol.get_value() <= 0.001 else "volume")

    def _on_seek(self, _s, _scroll, value):
        self._drag_until = time.monotonic() + 0.6
        self._settle = 3; self.wake()
        self.app.core.player.seek(value)
        self.pos.set_label(fmt_time(value))
        return False

    def sync_sleep(self):
        self._sleep_word = sleepui.sync(self.sleep, self.app.core)
        self._sleep_at = time.monotonic()
        self.wake()

    def rest(self):
        """Nothing plays: show the place Play will go on from (the start of the track, or where the music was stopped)."""
        core = self.app.core
        if core.player.state == "stopped" and core.current() is not None:
            pos = max(0.0, float(core.resume_pos or 0.0))
            self._pos_set = pos; self.seek.set_value(pos)
            self._pos_text = fmt_time(pos); self.pos.set_label(self._pos_text)

    def _tick(self):
        p = self.app.core.player
        # Nobody can see the bar (the compact player is showing, or the window is minimized or covered), or nothing in it moves:
        # the clock stops. App._main_wakes, the window coming back, a new state or track, or a jump in the track wind it up again.
        if not widgets.watched(self) or (p.state != "playing" and self._settle <= 0 and not self._sleep_word):
            self._timer = 0
            return False
        if self._sleep_word and time.monotonic() - self._sleep_at >= 1.0:        # the timer's word counts down by the minute
            self.sync_sleep()
        # while paused the position cannot move: look once more after the state changed, then leave the engine alone
        moving = p.state == "playing" or (p.state == "paused" and self._settle > 0)
        self._settle = 3 if p.state == "playing" else max(0, self._settle - 1)
        if moving:
            d = p.duration()
            if d > 0 and abs(self.seek.get_adjustment().get_upper() - d) > 0.05:
                self.seek.set_range(0, d); self.dur.set_label(fmt_time(d))
            if time.monotonic() > self._drag_until:
                pos = min(p.position(), d) if d > 0 else p.position()       # the engine can be a moment ahead at the very end
                # move the slider only when it would move by about a pixel: on a long track that is once a second, not four times
                step = min(1.0, max(0.25, d / max(200, self.seek.get_width()))) if d > 0 else 0.25
                if abs(pos - self._pos_set) >= step or self._settle < 3:
                    self._pos_set = pos; self.seek.set_value(pos)
                text = fmt_time(pos)
                if text != self._pos_text:
                    self._pos_text = text; self.pos.set_label(text)
        return True

    def set_track(self, it):
        self._settle = 3; self.wake()
        if not it:
            self.title.set_label("Nothing playing"); self.sub.set_label("Pick an album, or press Play for random albums")
            self.cover.key = None; self.cover.set_texture(self.app.art.placeholder("mewsic")); self.seek.set_value(0); self.pos.set_label("0:00"); self.dur.set_label("0:00")
            widgets.named(self.left, "Nothing playing")
            self.sync_heart()
            return
        t = it["t"]
        widgets.named(self.left, "Now playing: " + (t.get("title") or "") + (f" by {t['artist']}" if t.get("artist") else ""))
        self.sync_heart()
        self.title.set_label(t.get("title") or ""); self.sub.set_label(" · ".join(x for x in (t.get("artist"), t.get("album")) if x))
        d = t.get("duration") or 1
        self.seek.set_range(0, d); self.dur.set_label(fmt_time(d))
        a = self.app.album_row(t.get("album_id"))
        if a:
            bind_album_cover(self.cover, self.app.art, a)
        else:
            self.cover.key = None; self.cover.set_texture(self.app.art.placeholder(t.get("title") or "?"))

    def set_state(self, st):
        self._settle = 3; self.wake()
        set_icon(self.play, "pause" if st == "playing" else "play", 20)
        self.play.set_tooltip_text("Pause (Space)" if st == "playing" else "Play (Space)")


class Pages(dict):
    """The main window's pages by name. Those listed as lazy are built the first time they are opened, so pages that are
    not visited cost nothing at start-up. 'name in pages' tells whether a page exists yet without building it."""
    def __init__(self, stack, lazy):
        super().__init__()
        self.stack, self.lazy = stack, lazy

    def __missing__(self, key):
        page = self.lazy[key]()
        self[key] = page
        self.stack.add_named(page, key)
        return page

    def built(self, *keys):
        return [self[k] for k in keys if k in self]


class App(Gtk.Application):
    def __init__(self):
        # One Mewsic at a time: on Linux the session's message bus sees to it (that is what GTK does here unless told otherwise).
        # Windows has no such bus; there onlyone.py does it with Windows' own means, before this object exists.
        super().__init__(application_id=config.APP_ID, flags=Gio.ApplicationFlags.HANDLES_OPEN | (Gio.ApplicationFlags.NON_UNIQUE if plat.WIN else 0))
        # GTK looks for a message bus all the same when the app starts. On Windows there is none to find, and none is wanted:
        # for that one moment it is told so (and no longer afterwards, so that programs Mewsic starts later do not inherit it).
        self._no_bus = plat.WIN and "DBUS_SESSION_BUS_ADDRESS" not in os.environ
        if self._no_bus:
            os.environ["DBUS_SESSION_BUS_ADDRESS"] = "disabled:"
        self.win = None
        self._search_wait = 0       # a two-letter search that has not been made yet
        self.compact = None         # the compact player's window, once it has been asked for
        self._aside = None          # how the big window has stepped aside for it: "hide", "minimize", or None while it has not
        self._aside_at = 0.0
        self._wake_failed = False   # this desktop did not bring the minimized big window back when asked (this run)
        self._opening = False       # files opened from outside are being taken in (do_open)
        self._rescreen = 0          # the pinned compact player is about to be put up anew (_repin)
        self._repin_at = 0.0        # ... and when that was last done
        self._stale = set()         # what the big window was not told while the compact player stood in for it (see set_compact)
        self._gone = False          # the window has closed: nothing more is taken from outside
        self.core = None            # stays so in a second Mewsic, which only hands its files to the first one
        self.lately = lately.Log()  # what the paw button lists
        self.history = []
        self._albums = {}
        self.css = None
        self.css_colors = None
        self.zcss = None
        self.desktop = None        # what asks the desktop for its colors, once somebody wants to know (housecat.Desktop)
        self.welcome = None        # the first start's window, while it is open
        self.house_swatch = None   # Housecat's patch in the list of themes
        self.sizers = {}
        self._viz_since = None
        self._gain_note = None     # the line in the sound button's list that says what leveling does to the song that plays

    # ------------------------------------------------------------ files from the file manager
    def do_open(self, files, _n=0, _hint=""):
        """Music files, folders or playlist files opened with Mewsic, whether it was running already or not."""
        self._opening = True
        try:
            self.activate()
        finally:
            self._opening = False
        if plat.WIN:
            # Windows starts Mewsic once for every file of a selection, so they arrive one by one, a moment apart.
            # They are collected until none has come for a good half second, and then opened together, in their order.
            self._open_wait = getattr(self, "_open_wait", []) + list(files)
            if getattr(self, "_open_timer", 0):
                GLib.source_remove(self._open_timer)
            self._open_timer = GLib.timeout_add(600, self._open_collected)
            return
        self.open_given(files)

    def _open_collected(self):
        files, self._open_wait, self._open_timer = self._open_wait, [], 0
        self.open_given(files)
        return False

    def from_outside(self, paths):
        """Windows: another start of Mewsic handed this over and ended (onlyone.py). No paths: it only wants the window in front."""
        if self._gone:
            return False
        if paths:
            self.do_open([Gio.File.new_for_commandline_arg(p) for p in paths])
        else:
            self.activate()
        plat.to_front(self.top())
        return False

    def open_given(self, files, play=True):
        paths = [p for p in (f.get_path() for f in files) if p]
        if len(paths) < len(files):
            self.core.notify("That is an address on the network or the internet. Mewsic plays files on this computer's drives.", "warn", line=True)
        if paths:
            self.core.open_files(paths, play=play, on_lists=self.import_playlist_files)

    def _drop_zone(self, root):
        """The whole window takes files dropped on it. While something hangs over it, a line says what letting go will do."""
        ov = Gtk.Overlay(child=root)
        hint = Gtk.Label(label="Let go to add this to the queue\nPlaylist files (.m3u, .m3u8, .pls, .xspf) are imported as playlists", justify=Gtk.Justification.CENTER, wrap=True,
                         halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER, visible=False, can_target=False)
        hint.add_css_class("drop-hint"); ov.add_overlay(hint)
        dt = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY)
        show = hint.set_visible
        def dropped(_t, value, _x, _y):
            show(False)
            files = value.get_files() if value is not None else []
            if not files:
                return False
            self.open_given(files, play=False)
            return True
        dt.connect("enter", lambda *_: (show(True), Gdk.DragAction.COPY)[1])
        dt.connect("leave", lambda *_: show(False))
        dt.connect("drop", dropped)
        ov.add_controller(dt)
        self._drop, self._drop_hint = dropped, hint
        return ov

    # ------------------------------------------------------------ start-up
    def do_activate(self):
        if self.win:
            # Started again while it runs (a click on its launcher, say): the window that shows comes forward. A pinned
            # compact player is in front already and cannot come any further forward, so then it is the big window
            # that is wanted. (Not when files were opened from outside: those go to whichever of the two is showing.)
            if self.compact_on() and self.compact.pinned and not self._opening:
                return self.set_compact(False)
            return self.top().present()
        if self._no_bus:
            self._no_bus = False
            os.environ.pop("DBUS_SESSION_BUS_ADDRESS", None)
        uiscale.setup()                 # Windows at 125, 150 or 175 %: see uiscale.py. Before anything is built.
        # Scrollbars stay where they are. GTK's own way is to fade them in over the list when the pointer moves and out
        # again two seconds later, whether the pointer is still moving or not; the next movement brings them back. On
        # Wayland GTK also takes every new layout of the window for a movement, and a playing song's clock makes four
        # a second. So with the mouse on a wall of covers, moving or lying still, the bar went away and came back
        # every two seconds or so.
        Gtk.Settings.get_default().set_property("gtk-overlay-scrolling", False)
        load_fonts()
        try:
            self.core = Core()
        except backup.Unfinished as e:
            return self._not_started(str(e))
        self.perf = Perf(enabled=bool(self.core.settings.get("perf_log")) and not plat.WIN)       # it reads what Linux tells about a process
        self.core.perf = self.perf
        self.gov = Governor(enabled=bool(self.core.settings.get("viz_yield")), on_change=self._on_governor)
        self.apply_animations()
        self._by_hand = None
        themes.set_house(self.core.settings.get("desktop_look"))
        self.theme = self._wanted_theme()           # with the queue restored, a playlist that brings its own theme has it from the start
        self._read_zoom()
        self.art = ArtStore(self.core.db, self.palette, perf=self.perf)
        self.art.on_colors = lambda: setattr(self, "_viz_pal", None)
        self.art.on_tone = lambda: None if self._gone else self.sync_theme()
        self.art.on_bg = self._covers_progress
        icons = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        icons.add_search_path(os.path.join(config.ART, "icons"))
        if "X11" in type(Gdk.Display.get_default()).__name__ and icons.has_icon(config.APP_ID):
            Gtk.Window.set_default_icon_name(config.APP_ID)     # older desktops show this one when switching windows
        self.apply_theme(self.theme)
        w, h, mx = self.core.settings.get("window")
        at = self.core.settings.get("window_at") or 1.0
        if at != uiscale.F:                      # the screen's scaling is not what it was when the size was noted: the window keeps its design size
            w, h = round(w * uiscale.F / at), round(h * uiscale.F / at)
        if at != uiscale.F or plat.WIN:          # ... and is not larger than the screen has room for (on Linux the desktop sees to that itself)
            room = plat.work_area()
            if room and w >= room[0] and h >= room[1]:
                # it would cover the whole screen anyway: then the way the desktop means that, maximized
                mx, w, h = True, int(room[0] * 0.86), int(room[1] * 0.86)
            elif room:
                w, h = min(w, room[0]), min(h, room[1])
        self._tops = widgets.all_tips_let_through()
        self.win = Gtk.ApplicationWindow(application=self, title="Mewsic")
        uiscale.open_at(self.win, w, h)
        self.win.add_css_class("mew")
        if mx:
            self.win.maximize()
        self._fit_thumbs()
        self.sync_theme()           # a theme that follows the cover could not look at one before: the small copies are found now
        self._build()
        self._wire()
        self.win.connect("close-request", self._on_close)
        if self.win.find_property("suspended") is not None:       # minimized or fully covered, or back from it: the cat and the clocks stop and go on
            self.win.connect("notify::suspended", self._suspended)
        from . import welcome
        small = bool(self.core.settings.get("compact")) and not welcome.wanted(self.core)       # the compact player was showing when Mewsic closed
        self.win.connect("notify::is-active", self._main_active)
        Gdk.Display.get_default().get_monitors().connect("items-changed", self._screens_changed)
        if small:
            self.win.realize()          # made, so that all of Mewsic can count on it, but not shown: the compact player comes up instead
            self._aside = "hide"
            plat.window_handle(self.win, hidden=True)       # (Windows: its number is learned while it is the only window there is)
        else:
            self._show_main()
        starts = self.core.settings.get("starts") or 0
        if starts < 2:
            self.core.settings.set("starts", starts + 1)
        self._start_perf()
        self.nav("albums")
        # small copies of the covers nobody has looked at yet are made in the background, once the start-up rush is over
        GLib.timeout_add_seconds(12, lambda: self._prebuild_covers() and False)
        c = self.core.db.counts()
        if welcome.wanted(self.core):
            GLib.idle_add(lambda: welcome.show(self) and False)
        elif not self.core.settings.get("library_dirs"):
            self.core.notify("Welcome to Mewsic. Choose your music folder to get started.", "info")
        elif not c["tracks"]:
            self.core.rescan()
        elif self.core.settings.get("scan_on_start"):
            # the routine check waits until the window is up and its covers are loading, instead of competing with them
            GLib.timeout_add(1500, lambda: self.core.rescan(quiet=True) and False)
            self.core.start_loudness()
        else:
            self.core.start_loudness()
        self.bar.set_track(self.core.current()); self.bar.rest()
        if self.core.restore_note:
            self.core.notify(self.core.restore_note, "ok" if self.core.restore_note.startswith("Restored") else "warn")
        elif self.core.settings_note:
            self.core.notify(self.core.settings_note, "warn")
        if not plat.WIN:              # the media keys and the desktop's sound applet, by way of the session's message bus (MPRIS)
            try:
                from .mpris import Mpris
                self.mpris = Mpris(self)
                self.core.player.connect("seeked", lambda _p, sec: self.mpris.seeked(sec))
            except Exception as e:
                print("media keys unavailable:", e)
        if plat.WIN:                  # Windows' own media controls: the keys, the panel beside the volume, the lock screen
            try:
                from .smtc import Smtc
                self.smtc = Smtc(self)
            except Exception as e:
                print("Windows media controls unavailable:", e)
        if not plat.WIN and "Wayland" in type(Gdk.Display.get_default()).__name__:
            # (for the log: on a Wayland desktop it is not a matter of course that the compact player can be pinned)
            print("compact player:", f"can be pinned to the screen (layer shell, by way of {pin.which})" if pin.can() else f"cannot be pinned on this desktop ({pin.why})", flush=True)
        if small:
            self.set_compact(True)
        if self.core.current() and self.core.settings.get("resume_play"):
            self.core.toggle()

    # ------------------------------------------------------------ the compact player
    def compact_on(self):
        return self.compact is not None and self.compact.get_visible()

    def top(self):
        """The window that is showing: the compact player, or the big one."""
        return self.compact if self.compact_on() else self.win

    # Where the windows stand. Windows and X11 desktops leave that to the program, so there Mewsic notes it when a window
    # goes away and puts the window back there when it returns; on a Wayland desktop place.kind() is None and none of this
    # does anything (the desktop places every window itself, and tells no program where).
    def _note_place(self, which):
        """Remember where the big window ("main") or the compact player stands. Written with the next save of the settings."""
        if not place.kind() or self.win is None:
            return
        s = self.core.settings
        if which == "main":
            w = self.win
            if not w.get_visible() or w.is_maximized() or w.is_fullscreen():
                return                  # the place to keep is the one it has while it does not fill the screen
            r = place.rect(w)
            if r and place.seen(r):
                s.set("window_pos", [int(r[0]), int(r[1])], save=False)
        elif self.compact is not None and self.compact.get_visible():
            r = place.rect(self.compact)
            if r and place.seen(r):
                s.set("compact_pos", [int(v) for v in r], save=False)

    def _show_main(self, show=None):
        """Bring the big window on screen: where it stood last time, on a desktop that lets a program say so."""
        at = self.core.settings.get("window_pos") if place.kind() else None
        if at and not place.seen((at[0], at[1]) + tuple(place.size(self.win))):
            at = None                   # the screen it was on is gone, or the screens are arranged differently now
        place.show_at(self.win, at, show or self.win.present, after=not self.win.is_maximized())

    def _show_compact(self):
        """Bring the compact player on screen: where it stood last time, or the first time down in the right corner of the
        screen the big window is on. (On a Wayland desktop: wherever the desktop puts it.)"""
        c, at, sz = self.compact, None, None
        if place.kind():
            c.realize()
            sz = place.size(c)
            saved = self.core.settings.get("compact_pos")
            if saved and place.seen(saved):
                at = place.held(saved, sz)              # by the corner of the screen it is nearest to: it may be higher now than it was then
            if at is None:
                at = place.corner(sz, near=place.rect(self.win), gap=round(20 * place.unit(c)))
        place.show_at(c, at, c.present)
        c.placed(at, sz)

    def remake_compact(self, taken=False):
        """Pinned or not has been changed while the compact player shows: it is made anew as the other kind.
        taken: the desktop took the pinned one away (see _repin): made anew whether or not GTK still counts it as showing."""
        if self.compact is None or self._gone or not (self.compact_on() or (taken and self._aside is not None)):
            return
        self._note_place("compact")             # (while it is still there to be asked: the new one comes up at the same place)
        old, self.compact = self.compact, None
        old.paw.leave(); old.destroy()
        from .compact import CompactWindow
        c = self.compact = CompactWindow(self, pinned=pin.can() and bool(self.core.settings.get("compact_top")))
        c.set_track(self.core.current()); c.set_state(self.core.player.state); c.sync_sleep()
        c.set_title(self.win.get_title() or "Mewsic")
        self._show_compact()

    # The big window out of the way, and back. Hidden, a window is gone for the desktop, and shown again it is a new one:
    # the desktop puts it where it puts new windows. Windows and X11 let Mewsic put it back itself (see above). A Wayland
    # desktop does not, but minimized instead of hidden the window keeps its place there, if the desktop then brings it
    # back when Mewsic asks. COSMIC does (from late 2026 on); where it turns out not to, the window is shown anew as before.
    def _aside_way(self):
        forced = os.environ.get("MEWSIC_ASIDE")
        if forced in ("hide", "minimize"):
            return forced
        if plat.WIN or place.kind() or self._wake_failed:
            return "hide"
        d = Gdk.Display.get_default()
        if "Wayland" not in type(d).__name__ or "COSMIC" not in (os.environ.get("XDG_CURRENT_DESKTOP") or "").upper():
            return "hide"               # (minimizing is nothing every Wayland desktop does: a tiling one leaves the window where it is)
        stamp = self._desktop_stamp()
        return "hide" if stamp and self.core.settings.get("wake_failed") == stamp else "minimize"

    @staticmethod
    def _desktop_stamp():
        """What tells one installed version of COSMIC's window manager from the next: after an update the question whether it
        brings a minimized window back is open again."""
        try:
            import shutil
            path = shutil.which("cosmic-comp")
            st = os.stat(path) if path else None
            return f"{path}:{int(st.st_mtime)}:{st.st_size}" if st else ""
        except OSError:
            return ""

    @staticmethod
    def _desktop_said(stamp):
        """For the log: which COSMIC that was, as far as a program can tell (the date its window manager was built)."""
        try:
            path, mtime, size = stamp.rsplit(":", 2)
            return f" ({path} of {time.strftime('%Y-%m-%d', time.localtime(int(mtime)))}, {int(size):,} bytes)"
        except (ValueError, AttributeError, OverflowError, OSError):
            return ""

    def _main_aside(self):
        self._aside = self._aside_way()
        self._aside_at = time.monotonic()
        if self._aside == "minimize" and not getattr(self, "_aside_said", False):
            self._aside_said = True
            print("compact player: the big window is minimized while it shows (COSMIC), to come back where it stood", flush=True)
        if self._aside == "minimize":
            # It stays a window of the desktop's, but for Mewsic it is as good as hidden: nothing in it is drawn, measured
            # or kept up to date while it is down there (widgets.seen).
            self._aside_real = self.win.get_mapped()        # (started as the compact player, it has not been on the screen yet)
            self.win.mew_aside = True
            self.cat.refresh()
            self.win.minimize()
        else:
            self.win.set_visible(False)

    def _main_active(self, *_):
        """The big window has become the active one. While the compact player shows, that was the desktop's doing: someone
        clicked Mewsic in the dock or picked it in the window switcher. Then the big window is what is wanted."""
        if (self._aside == "minimize" and self.win is not None and self.win.is_active() and self.compact_on()
                and time.monotonic() - self._aside_at > 0.7):
            self.set_compact(False, by_desktop=True)

    def _main_came(self, look=0):
        """The minimized big window was asked back: is it there? Looked at every 150 ms, for a second and a half at most."""
        if self._gone or self.win is None or self.compact_on() or not getattr(self, "_aside_real", True):
            return False                # (a window that had not been on the screen yet came up as any new window does: nothing learned)
        s = self.win.get_surface()
        front = self.win.is_active() or (s is not None and bool(s.get_state() & Gdk.ToplevelState.FOCUSED))
        if not front and look < 9:
            GLib.timeout_add(150, self._main_came, look + 1)
            return False
        stamp = self._desktop_stamp()
        if front:
            if self.core.settings.get("wake_failed"):
                self.core.settings.set("wake_failed", "")
            if not getattr(self, "_came_said", False):
                self._came_said = True
                print("compact player: asked back, the minimized big window came" + self._desktop_said(stamp), flush=True)
            return False
        # This desktop does not bring a minimized window back for a program. Shown anew, it comes up (where the desktop puts
        # new windows), and from now on it is hidden instead of minimized, until the desktop has been updated.
        print("compact player: the minimized big window did not come back when asked: shown anew, and hidden instead of minimized from here on"
              + self._desktop_said(stamp), flush=True)
        self._wake_failed = True
        if stamp:
            self.core.settings.set("wake_failed", stamp)
        self.win.set_visible(False)
        self.win.set_visible(True)
        self.win.present()
        return False

    def _screens_changed(self, *_):
        """A screen was plugged in, unplugged, switched on or off. A pinned compact player is fastened to one screen, and the
        desktop takes it away with that screen: it is put up again, on its own screen if that is still there."""
        self._repin(800)

    def _repin(self, wait=400):
        """Put the pinned compact player up anew a moment from now, once however often this is asked meanwhile. While there
        is no screen at all (the only monitor switched off, or asleep in a way that looks like unplugged) nothing is done:
        the next screen that comes asks again. And never twice within two seconds, whatever the desktop does."""
        c = self.compact
        if c is None or not c.pinned or self._aside is None or self._gone or self._rescreen:
            return
        def again():
            self._rescreen = 0
            c = self.compact
            if c is None or not c.pinned or self._aside is None or self._gone or not pin.screens():
                return False
            self._repin_at = time.monotonic()
            self.remake_compact(taken=True)
            return False
        since = time.monotonic() - self._repin_at
        self._rescreen = GLib.timeout_add(max(wait, 0 if since >= 2 else int((2 - since) * 1000)), again)

    def set_compact(self, on, by_desktop=False):
        """Show the compact player in place of the big window, or the big window again.

        Both are looks at the same Mewsic: one queue, one sound engine, and what plays goes on playing through the change.
        While the compact player shows, the big window is hidden, and what only it shows is neither drawn nor kept up to
        date: the visualizer and the lyrics that follow the song stop, Mew holds still, the walls let go of their
        pictures, small copies of covers are not made ahead, and a new track, a new cover, a library check or another
        theme are noted in self._stale instead of being worked into pages nobody sees. Coming back brings it up to date."""
        on = bool(on)
        if self.win is None or self.core is None or self._gone or on == self.compact_on():
            return
        if on:
            now = self.pages["now"]
            if now.is_fullscreen():
                now.set_fullscreen(False)
            w = getattr(self, "_settings_win", None)
            if w is not None and w.get_visible():
                w.close()
            if self.stack.get_visible_child_name() == "now":
                now.hidden()
            for k in ("albums", "artists", "artist", "composers"):
                if k in self.pages:
                    self.pages[k].grid.hidden()
            if self.art.bg_left():
                self.art.stop_ahead(); self._stale.add("covers"); self.core.over("covers")
            want = pin.can() and bool(self.core.settings.get("compact_top"))
            if self.compact is not None and self.compact.pinned != want:
                c, self.compact = self.compact, None
                c.paw.leave(); c.destroy()
            if self.compact is None:
                from .compact import CompactWindow
                self.compact = CompactWindow(self, pinned=want)
            c = self.compact
            c.set_track(self.core.current()); c.set_state(self.core.player.state); c.sync_sleep()
            c.set_title(self.win.get_title() or "Mewsic")
            self._note_place("main")
            self._show_compact()
            self._main_aside()
        else:
            self._note_place("compact")
            way, self._aside = self._aside, None
            if way == "minimize":
                self.compact.set_visible(False)
                self.win.mew_aside = False
                self.win.unminimize()           # (GTK would otherwise minimize it again whenever it is shown anew)
                self.cat.refresh()
                self._main_wakes()
                if not by_desktop:              # (when the desktop brought it back, it is there already)
                    if not os.environ.get("MEWSIC_TEST_NOWAKE"):        # (tests: a desktop that does not bring it back)
                        self.win.present()
                    GLib.timeout_add(150, self._main_came)
            else:
                self._show_main(lambda: (self.compact.set_visible(False), self.win.set_visible(True)))
                self._main_wakes()
                self.win.present()
        self.core.settings.set("compact", on)

    def _main_wakes(self):
        """The big window is back: it is told what it missed, and what it shows is drawn again."""
        stale, self._stale = self._stale, set()
        if "theme" in stale:
            self._theme_pages()
        else:
            if "library" in stale:
                self._on_library()
            if "art" in stale:
                self._on_art(None, "", None)
        it = self.core.current()
        self.bar.set_track(it); self.bar.set_state(self.core.player.state); self.bar.sync_modes()
        self.bar.sync_sleep(); self.bar.rest()
        self.cat.set_playing(self.core.player.state == "playing")
        page = self.stack.get_visible_child_name()
        for k in ("album", "list", "queue", "now", "composer"):
            if k in self.pages:
                p = self.pages[k]
                (p.set_track(it) if k == "now" else p.mark())
        if page in ("albums", "artists", "artist", "composers") and page in self.pages:
            self.pages[page].grid.shown()
        if page == "now":
            self.pages["now"].show()
        if "covers" in stale:
            self._prebuild_covers()

    def shut(self):
        """Close Mewsic, whichever of its windows is showing."""
        if self.win is None:
            return self.quit()
        if self.win.get_realized():
            self.win.close()            # asks the big window to close, shown or not: _on_close saves, and Mewsic ends with its windows
        elif not self._on_close():
            self.win.destroy()

    def next_album(self, *_):
        """The leaping cat in both players: on to the next album (Core.next_album). When the queue has no other album
        ahead, the one that is added comes from what the Albums page is set to show, as its own 'Random albums' does."""
        page = self.pages["albums"] if getattr(self, "pages", None) is not None else None
        pool, what = page.random_source() if page is not None else (None, "")
        self.core.next_album(pool, what)

    def leap_menu_at(self, btn, above=False):
        """A right-click on the leaping cat (or the menu key while it has the keyboard): which album to go on to."""
        def show():
            widgets.Menu(btn, self.leap_entries(), above=above).hold(btn)
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda g, *_: (g.set_state(Gtk.EventSequenceState.CLAIMED), show()))
        btn.add_controller(g)
        k = Gtk.EventControllerKey()
        k.connect("key-pressed", lambda _c, kv, _code, st: (kv == Gdk.KEY_Menu or (kv == Gdk.KEY_F10 and bool(st & Gdk.ModifierType.SHIFT_MASK))) and (show() or True))
        btn.add_controller(k)

    def leap_entries(self):
        core = self.core
        e = ["Next album, picked at random"]
        kin = core.kin_of_playing()
        for key, icon_ in (("artist", "artist"), ("style", "genre"), ("decade", "clock")):
            k = kin.get(key)
            if k:
                e.append((k["say"], icon_, lambda k=k: core.leap_to(k)))
        if not kin:
            e.append(("Start an album first, then this offers more like it", None, lambda: None))
        return e + [None, ("What the Albums page is set to (as a click does)", "leap", self.next_album)]

    def common_key(self, keyval, state, win):
        """Keys that mean the same in the big window and in the compact player. Returns True for one that was dealt with."""
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK); alt = bool(state & Gdk.ModifierType.ALT_MASK)
        if ctrl and not alt and keyval in (Gdk.KEY_m, Gdk.KEY_M):
            self.set_compact(not self.compact_on()); return True
        if plat.WIN and not (getattr(self, "smtc", None) and self.smtc.ctl):
            # Windows' media controls could not be had: the media keys still work while Mewsic's window is the one in front
            act = {Gdk.KEY_AudioPlay: self.core.toggle, Gdk.KEY_AudioPause: self.core.toggle, Gdk.KEY_AudioNext: self.core.next,
                   Gdk.KEY_AudioPrev: self.core.prev, Gdk.KEY_AudioStop: self.core.stop}.get(keyval)
            if act:
                act(); return True
        if ctrl and not alt and keyval in (Gdk.KEY_l, Gdk.KEY_L):
            (self.compact.paw if self.compact_on() else self.paw).open(); return True
        if isinstance(win.get_focus(), Gtk.Editable) or isinstance(win.get_focus(), Gtk.Text):
            return False
        if keyval == Gdk.KEY_space:
            self.core.toggle(); return True
        if ctrl and state & Gdk.ModifierType.SHIFT_MASK and keyval == Gdk.KEY_Right:
            self.next_album(); return True
        if ctrl and keyval == Gdk.KEY_Right:
            self.core.next(); return True
        if ctrl and keyval == Gdk.KEY_Left:
            self.core.prev(); return True
        return False

    def _suspended(self, win, _p):
        self.cat.refresh()
        if not win.is_suspended():
            self.bar.wake()
            now = dict.get(self.pages, "now")
            if now is not None:
                now.wake()

    # ------------------------------------------------------------ what it costs (perf.py) and giving way (governor.py)
    def _start_perf(self):
        s = self.core.settings
        mons = []
        try:
            ms = Gdk.Display.get_default().get_monitors()
            for i in range(ms.get_n_items()):
                m = ms.get_item(i); g = m.get_geometry()
                mons.append(f"{g.width}x{g.height}@{m.get_scale_factor()}x {m.get_refresh_rate() / 1000:.0f}Hz")
        except Exception:
            pass
        r = self.win.get_renderer()
        header = {"version": config.VERSION, "gtk": f"{Gtk.get_major_version()}.{Gtk.get_minor_version()}.{Gtk.get_micro_version()}",
                  "display": type(Gdk.Display.get_default()).__name__, "renderer": type(r).__name__ if r is not None else "-", "screens": mons,
                  "window": s.get("window"), "cover_px": self.art.px, "theme": s.get("theme"), "cat_dance": s.get("cat_dance"), "animations": s.get("animations"),
                  "viz": f"{s.get('viz_scene')}@{s.get('viz_fps')}/{s.get('viz_quality')} yield={s.get('viz_yield')}",
                  "tracks": self.core.db.val("SELECT COUNT(*) FROM tracks"), "albums": self.core.db.val("SELECT COUNT(*) FROM albums")}
        self.perf.context = self._perf_context
        self.perf.start(header)
        self.perf.attach(self.win)
        GLib.timeout_add_seconds(4, lambda: self.perf.note("drawn by: " + self.perf.describe_gpu() + (f"; compositor {self.perf.comp_name}" if self.perf.comp_name else "")) or False)
        self._gov_timer = 0
        self.viz_wakes()

    def viz_wakes(self):
        """A visualizer may be drawing from now on: the governor is fed for as long as one does."""
        if hasattr(self, "_gov_timer") and not self._gov_timer:
            self._gov_timer = GLib.timeout_add(500, self._feed_governor)

    def _perf_context(self):
        """Read from the log's own thread: plain values only, nothing that touches the window."""
        return {"page": getattr(self, "_page_name", "-"), "playing": self.core.player.state == "playing", "viz": getattr(self, "_viz_ctx", "")}

    def _feed_governor(self):
        """Twice a second while a visualizer is drawing: tell the governor how full the graphics chip is."""
        now = dict.get(self.pages, "now") if hasattr(self, "pages") else None
        drawing = bool(now is not None and now.viz_live())
        s = self.core.settings
        self._viz_ctx = (f"{now.viz_name()}@{self.gov.fps(int(s.get('viz_fps') or 60))}/{self.gov.detail(int(s.get('viz_quality') or 720))}(L{self.gov.level})" if drawing else "")
        live = drawing and self.core.player.state == "playing"
        t = time.monotonic()
        if not live:
            self._viz_since = None
            self.perf.fast = False
            if now is not None and now.viz_wanted() and self.core.player.state == "playing":
                return True                 # it is still being made ready
            self._gov_timer = 0
            return False
        if self._viz_since is None:
            self._viz_since = t
        got, wanted, ticks = now.viz_rates()
        hidden = bool(wanted) and ticks < 5     # the window is minimized or covered: no screen refreshes reach it, nothing is drawn
        self.perf.fast = not hidden
        if hidden:
            self.gov.pause()
        elif self.gov.enabled:
            p = self.perf
            # a load reading counts while it is fresh and alive: one that stays at zero for ten seconds of drawing is not measuring anything
            reading = p.gpu_busy is not None and t - p.gpu_at < 3.0 and t - max(p.gpu_nonzero_at, self._viz_since) < 10.0
            if reading:
                self.gov.feed(p.gpu_busy, p.gpu_me)
            elif wanted:
                self.gov.feed_frames(got, wanted)
        return True

    def apply_animations(self):
        """Fades and slides on or off, for everything GTK animates by itself (hover fades)."""
        Gtk.Settings.get_default().set_property("gtk-enable-animations", bool(self.core.settings.get("animations")))

    def _on_governor(self, gov, why):
        s = self.core.settings
        fps, lines = gov.fps(int(s.get("viz_fps") or 60)), gov.detail(int(s.get("viz_quality") or 720))
        self.perf.note(f"governor: level {gov.level} = {fps} fps at {lines} lines ({why})")
        if gov.last_dir == 1 and gov.steps == 1:        # the first time in a session it gives way, say so; after that it works quietly
            what = "Frames are arriving late" if why.startswith("frames") else "The graphics chip is nearly full"
            self.core.notify(f"{what}, so the visualizer is drawing lighter for now: fewer frames a second first, then fewer lines if that is not enough. "
                             "It goes back up by itself when there is room. Settings, Look, \"Give way to the desktop\" shows what it is doing and switches this off.", "info")

    # ------------------------------------------------------------ small copies of covers
    COVERS_NOTE = "Making small copies of"

    def _prebuild_covers(self):
        if self.compact_on():                   # nobody is looking at the walls: when the big window is back
            self._stale.add("covers")
            return
        if self.core.scanner.running:           # the library is being looked through: come back when the albums are settled
            GLib.timeout_add_seconds(20, lambda: self._prebuild_covers() and False)
            return
        rows = self.core.db.cover_sources()
        gone = self.art.tidy(rows + list(self.core.outside_albums.values()))      # copies of covers that were replaced, or of albums that are no longer there
        if gone:
            self.perf.note(f"covers: {gone} small copies of replaced or removed covers cleared away")
        if not self.core.settings.get("covers_ahead"):
            return
        n = self.art.prebuild(rows)
        self._bg_shown = 0.0
        self._bg_total = n
        self._bg_said = n >= 25         # a handful (a few new albums) is done in a second or two and not worth a line
        if n:
            self.perf.note(f"covers: {n} small copies to make in the background")
        if self._bg_said:
            self.core.notify(f"{self.COVERS_NOTE} {n} covers so the walls open at once. This runs in the background at the lowest priority, about a minute per 1,000 covers.", "busy", key="covers")

    def _covers_progress(self, done, total):
        """From the helper's thread, once per cover."""
        now = time.monotonic()
        if done >= total:
            GLib.idle_add(lambda: self._covers_done(total) and False)
        elif getattr(self, "_bg_said", False) and now - getattr(self, "_bg_shown", 0.0) > 3.0:
            self._bg_shown = now
            def show():
                if self.lately.under_way("covers"):
                    self.core.notify(f"{self.COVERS_NOTE} covers for the walls: {done:,} of {total:,} done (background, lowest priority).", "busy", key="covers")
                return False
            GLib.idle_add(show)

    def _covers_done(self, total):
        if getattr(self, "_bg_total", 0):
            self._bg_total = 0
            made = self.art.bg_ok; missed = max(0, total - made)
            self.perf.note(f"covers: background run finished, {made} made" + (f", {missed} could not be read" if missed else ""))
            if getattr(self, "_bg_said", False) or missed >= 25:
                if not missed:
                    self.core.notify(f"Small copies of all covers are ready ({made} made just now). Walls and lists now only open those.", "quiet", key="covers")
                elif made:
                    self.core.notify(f"Small copies made for {made} covers. {missed} could not be read (the picture is damaged, or its file is not there right now); those are tried again at the next start.", "info", key="covers")
                else:
                    self.core.notify(f"None of {missed} covers could be read just now. If the music is on a drive that is not connected, they are made at the next start with the drive there.", "warn", key="covers")

    @staticmethod
    def _screen_scale():
        try:
            mons = Gdk.Display.get_default().get_monitors()
            return max([mons.get_item(i).get_scale_factor() for i in range(mons.get_n_items())] or [1]) * uiscale.F
        except Exception:
            return 2

    def _copies_size(self, zoom=None, cover=None):
        """How large the small copies of covers should be for a size of the main area (now: the one in use), in window pixels."""
        s = self.core.settings
        if zoom is None and cover is None and s.get("resizing") == "soft" and s.get("copies_base"):
            return s.get("copies_base")                 # no new files: the copies there are serve every size
        # Four sizes of copies serve all eight sizes of the main area: a picture a little larger than its place is shrunk by the
        # graphics chip as it is drawn, so most steps of + and - need no new copies at all.
        z = zoom or widgets.ZOOM["main"]
        return (cover or s.get("cover_size")) * (0.8 if z <= 80 else 1.0 if z <= 100 else 1.25 if z <= 125 else 1.6)

    def _fit_thumbs(self):
        self.art.set_thumb_px(self._copies_size() * self._screen_scale())

    def allow_resize(self, then, parent=None, zoom=None, cover=None):
        """Go on with a change of size in the main area if that is allowed. The first time it is asked about, because it makes files."""
        mode = self.core.settings.get("resizing")
        if mode == "off":
            self.core.notify("Changing the size of the main area is switched off: Settings, under Look, Larger and smaller.", "info", line=True)
        elif mode == "ask":
            from . import asks
            asks.resizing(self, then, parent, int(self._copies_size(zoom, cover) * self._screen_scale()))
        else:
            then()

    def tile(self):
        """Edge of a picture on the walls, in window pixels: the size from Settings times the main area's own size."""
        return widgets.zpx(self.core.settings.get("cover_size"))

    def viz_palette(self):
        """(color 1, color 2, background) for the visualizer: from the playing album's cover, or from the theme."""
        it = self.core.current()
        aid = it["t"].get("album_id") if it else None
        key = (self.theme, self.core.settings.get("viz_colors"), aid)
        if getattr(self, "_viz_pal", None) and self._viz_pal[0] == key:
            return self._viz_pal[1]
        bg = (0.008, 0.016, 0.047)
        pal = (themes.rgba(self.theme, "accent")[:3], themes.rgba(self.theme, "accent2")[:3], bg)
        if key[1] == "cover" and aid:
            a = self.album_row(aid)
            c = self.art.album_colors(a) if a else None
            if c:
                pal = (tuple(c[0]), tuple(c[1]), bg)
        self._viz_pal = (key, pal)
        return pal

    def palette(self):
        """The stand-in covers' colors. Under a theme that follows the cover they are that theme's charcoal and silver
        whatever plays: stand-in covers are drawn once, not anew for every album."""
        c = themes.rgba_at_rest
        return (c(self.theme, "accent"), c(self.theme, "accent2"), c(self.theme, "bg0"))

    def _cover_tone(self):
        """What the playing album's cover is like, for the themes that follow it. None with nothing playing and without a
        cover; art.SOON while a cover that was never shown is being read (sync_theme is called when it has been)."""
        it = self.core.current()
        a = self.album_row(it["t"].get("album_id")) if it else None
        return self.art.album_tone(a) if a else None

    def _wanted_theme(self):
        """The theme of the playlist that is playing, if it brings one, otherwise the one from Settings. A theme picked by hand
        while the playlist plays wins until something is started again."""
        s, k = self.core.settings, self.core.playing_from()
        t = (s.get("playlist_themes") or {}).get(k) if k and self._by_hand != self.core.started else None
        return t if t in themes.THEMES else themes.canonical(s.get("theme"))

    def sync_theme(self):
        want = self._wanted_theme()
        if want != self.theme:
            self._show_theme(want)
        elif themes.follows(self.theme):
            t = self._cover_tone()      # the same theme, the next album: its colors and nothing else. While its cover is
            if t is not SOON and themes.set_tone(t):        # still being read, the colors stay as they are
                self._recolor()

    def pick_theme(self, k):
        """Picked by hand, from the palette button."""
        self._by_hand = self.core.started
        if self.core.settings.get("theme") == k:
            self.sync_theme()
        else:
            self.core.settings.set("theme", k)

    def set_playlist_theme(self, key, name, k):
        """Give a playlist a theme of its own (k None takes it away)."""
        own = dict(self.core.settings.get("playlist_themes") or {})
        own.pop(key, None)
        if k:
            own[key] = k
        self.core.settings.set("playlist_themes", own)
        if self._by_hand == self.core.started:
            self._by_hand = None
        self.sync_theme()
        now = self.core.playing_from() == key
        self.core.notify(f"{name} has the theme {themes.short(k)} now. It comes on whenever this playlist plays, and your own theme comes back after it." if k
                         else f"{name} no longer has a theme of its own" + (", so yours is back." if now else "."), "ok")

    def forget_playlist(self, pid):
        """A playlist was deleted: its theme goes with it."""
        own = dict(self.core.settings.get("playlist_themes") or {})
        if own.pop(f"pl:{pid}", None):
            self.core.settings.set("playlist_themes", own)
            self.sync_theme()

    def ask_desktop(self):
        """Read the desktop's colors for the theme that follows them; _on_desktop gets the answer. While that theme is in
        use, go on listening for changes. As long as it is neither used nor looked at, nobody asks."""
        if self.desktop is None:
            self.desktop = housecat.Desktop(self._on_desktop)
        if themes.at_home(self.theme):
            self.desktop.listen()
        else:
            self.desktop.ask()

    def _on_desktop(self, look):
        if self._gone or not themes.set_house(look):
            return
        self.core.settings.set("desktop_look", list(look))         # the next start begins with these colors, and asks again
        if themes.at_home(self.theme):
            self._show_theme(self.theme)
        if self.house_swatch is not None:
            self.house_swatch.queue_draw()
        if self.welcome is not None:
            self.welcome.desktop_changed()

    def apply_theme(self, name):
        self.theme = themes.canonical(name)
        if themes.at_home(self.theme):
            self.ask_desktop()
        elif self.desktop is not None:
            self.desktop.rest()
        if themes.follows(self.theme) and getattr(self, "art", None):
            t = self._cover_tone()
            themes.set_tone(None if t is SOON else t)
        st, dark = Gtk.Settings.get_default(), themes.get(self.theme)["dark"]
        if st.find_property("gtk-interface-color-scheme") is not None:           # GTK from 4.20 on; the older way is on its way out there
            st.set_property("gtk-interface-color-scheme", Gtk.InterfaceColorScheme.DARK if dark else Gtk.InterfaceColorScheme.LIGHT)
        else:
            st.set_property("gtk-application-prefer-dark-theme", dark)
        # the colors are one sheet and everything written against them another, so that a theme that follows the cover can
        # hand over new colors at every album without the rules (and the side menu's picture) being read again
        css = open(os.path.join(config.ART, "style.css"), encoding="utf-8").read() + themes.extra_css(self.theme, config.ART) + uiscale.css()
        disp = Gdk.Display.get_default()
        if self.css is not None:
            Gtk.StyleContext.remove_provider_for_display(disp, self.css)
        self._load_colors()
        self.css = Gtk.CssProvider()
        self.css.load_from_string(css)
        Gtk.StyleContext.add_provider_for_display(disp, self.css, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)
        widgets.shade_covers(themes.get(self.theme).get("shade", 0.0))
        if getattr(self, "art", None):
            self.art.invalidate()

    def _load_colors(self):
        disp = Gdk.Display.get_default()
        if getattr(self, "css_colors", None) is not None:
            Gtk.StyleContext.remove_provider_for_display(disp, self.css_colors)
        self.css_colors = Gtk.CssProvider()
        self.css_colors.load_from_string(themes.css_colors(self.theme))
        Gtk.StyleContext.add_provider_for_display(disp, self.css_colors, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    def _recolor(self):
        """A theme that follows the cover has new colors. The stylesheet stays; the colors are handed over, and the few
        things that are drawn by hand are drawn again: Mew, the visualizer, the theme's own patch in the list of themes."""
        self._load_colors()
        self._viz_pal = None
        self.recolored = getattr(self, "recolored", 0) + 1
        if getattr(self, "cat", None) is not None:
            self.cat.queue_draw()
        for k, b in getattr(self, "theme_rows", {}).items():
            if k and themes.follows(k) and b.get_child() is not None:
                b.get_child().get_first_child().queue_draw()

    # ------------------------------------------------------------ larger and smaller
    AREA_NAME = {"main": "Main area", "side": "Side menu"}

    def _read_zoom(self):
        for area in ("main", "side"):
            st = themes.STEPS[area]
            try:
                v = int(self.core.settings.get("zoom_" + area))
            except (TypeError, ValueError):
                v = 100
            widgets.ZOOM[area] = min(st, key=lambda x: abs(x - v))

    def _apply_zoom(self):
        disp = Gdk.Display.get_default()
        if self.zcss is None:
            self.zcss = Gtk.CssProvider()
            Gtk.StyleContext.add_provider_for_display(disp, self.zcss, Gtk.STYLE_PROVIDER_PRIORITY_USER + 2)
        with open(os.path.join(config.ART, "style.css"), encoding="utf-8") as f:
            self.zcss.load_from_string(themes.zoom_css(f.read(), widgets.ZOOM["main"], widgets.ZOOM["side"]))
        widgets.rezoom()

    @staticmethod
    def _page_room():
        """The least room there is for a page, whichever it is: this is what decides how small the window can be."""
        z = widgets.ZOOM["main"] / 100
        return int(round(430 * max(1.0, z / 1.25))), int(round(290 * max(1.0, z / 1.25)))

    def zoom(self, area, d):
        """One size up (1), down (-1) or back to 100% (0)."""
        now = widgets.ZOOM[area]
        new = 100 if d == 0 else themes.step(area, now, d)
        if new == now:
            return self.core.notify(f"{self.AREA_NAME[area]} is at {new}%" + (", its " + ("largest" if d > 0 else "smallest") + " size." if d else " size already."), "ok", line=True)
        def go():
            self.core.settings.set("zoom_" + area, new)
            self.core.notify(f"{self.AREA_NAME[area]} at {new}% size.", "ok", key="zoom")
        if area == "main":
            self.allow_resize(go, zoom=new)
        else:                       # the side menu has no covers, so there is nothing to make
            go()

    def _on_zoom(self, area):
        self._read_zoom()
        self._apply_zoom()
        self._sync_sizers()
        if area == "side":
            self._sync_folds()
            return
        for p in self.pages.built("albums", "artists", "artist", "composers"):
            p.grid.retile()
        for p in self.pages.built("genres"):
            p.cards.queue_resize()
        self.room.set_size_request(*self._page_room())
        if getattr(self, "_cs_timer", 0):
            GLib.source_remove(self._cs_timer)
        self._cs_timer = GLib.timeout_add(450, self._size_settled)

    def _size_settled(self):
        """The covers' size has come to rest: fetch copies of the right size, and make them if there are none yet."""
        self._cs_timer = 0
        before = self.art.px
        self._fit_thumbs()
        for p in self.pages.built("albums", "artists", "artist", "composers"):
            if self.art.px != before and hasattr(p, "redo"):
                p.redo()
            p.grid.recolumn()
            if self.art.px != before:
                p.refresh()
        if self.art.px != before:
            self._prebuild_covers()
        # the one big cover of a page is read at exactly its size
        name = self.stack.get_visible_child_name()
        if name == "album":
            self.pages["album"].refresh()
        elif name == "now":
            self.pages["now"].cover_again()
        return False

    def _sizer(self, area):
        """The small - and + for one area."""
        what = "side menu" if area == "side" else "main area"
        keys = {-1: "  (Ctrl and -)", 1: "  (Ctrl and +)"} if area == "main" else {-1: "", 1: ""}
        box = Gtk.Box(spacing=1, valign=Gtk.Align.CENTER); box.add_css_class("sizer")
        box.less = button("minus", tip=f"Smaller text and pictures in the {what}{keys[-1]}", css="tiny", size=11, cb=lambda: self.zoom(area, -1))
        box.more = button("plus", tip=f"Larger text and pictures in the {what}{keys[1]}", css="tiny", size=11, cb=lambda: self.zoom(area, 1))
        box.append(box.less); box.append(box.more)
        self.sizers[area] = box
        return box

    def _sync_sizers(self):
        for area, box in self.sizers.items():
            st, now = themes.STEPS[area], widgets.ZOOM[area]
            box.less.set_sensitive(now > st[0]); box.more.set_sensitive(now < st[-1])

    # ------------------------------------------------------------ the theme list
    def theme_popover(self, parent):
        """The palette button's list."""
        own = self._wanted_theme() != themes.canonical(self.core.settings.get("theme"))
        self.theme_rows = {}
        self._theme_list("theme", parent, self.theme_rows, lambda: self.theme, self.pick_theme,
                         note="This playlist brought its own theme. A pick here changes yours, and shows it until something else is started." if own else "")

    def playlist_theme_popover(self, parent, key, name):
        """The same list for one playlist, with 'none of its own' on top."""
        rows = {}
        self._theme_list("listtheme", parent, rows, lambda: (self.core.settings.get("playlist_themes") or {}).get(key), lambda k: (self.set_playlist_theme(key, name, k), self.pages["list"].sync_theme_button()),
                         note=f"The theme {name} brings along. It comes on while this playlist plays; after it, yours comes back.", none="No theme of its own", anchor=self.pages["list"])

    def _theme_list(self, pop_name, parent, rows, current, pick, note="", none=None, anchor=None):
        pop = widgets.kept_popover(self, pop_name, anchor or parent)
        if anchor is not None:                  # a button that is made anew with its page cannot carry a list that is kept: the page does
            ok, b = parent.compute_bounds(anchor)
            if ok:
                r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = int(b.get_x()), int(b.get_y()), max(1, int(b.get_width())), max(1, int(b.get_height()))
                pop.set_pointing_to(r)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1); box.set_size_request(350, -1)
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        def mark():
            for k, b in rows.items():
                mark_on(b, k == (current() or ""))
        def add(k, title, text, swatch):
            b = Gtk.Button(); b.add_css_class("theme-row")
            r = Gtk.Box(spacing=10); r.append(swatch)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER)
            v.append(label(title, css="name"))
            if text:
                v.append(label(text, css=("dim", "small")))
            r.append(v); b.set_child(r)
            widgets.named(b, f"{title}: {text}" if text else title)
            b.connect("clicked", lambda _b: (pick(k or None), mark()))
            rows[k] = b; box.append(b)
            return b
        if note:
            l = label(note, css=("dim", "small"), wrap=True); l.set_max_width_chars(44)
            for m in ("start", "end", "top", "bottom"):
                getattr(l, f"set_margin_{m}")(9)
            outer.append(l)                          # stays above the list, which scrolls
        if none:
            empty = Gtk.Box(); empty.add_css_class("no-theme"); empty.set_size_request(46, 28)
            add("", none, "", empty)
        for kind, title in (("cover", "FROM THE COVER"), ("desktop", "FROM THE DESKTOP"), (True, "DARK"), (False, "LIGHT")):
            box.append(label(title, css="section-head"))
            first = True
            for k in themes.ORDER:
                if ("cover" if themes.follows(k) else "desktop" if themes.at_home(k) else themes.THEMES[k]["dark"]) != kind:
                    continue
                sw = widgets.Swatch(k)
                if themes.at_home(k):
                    self.house_swatch = sw
                    self.ask_desktop()         # its patch shows the desktop's colors, also when another theme is in use
                b = add(k, themes.short(k), themes.tagline(k), sw)
                if any(k == g[0] for g in themes.GROUPS) and not first:
                    b.set_margin_top(9)               # a little air where the next base color starts
                first = False
        mark()
        h = min(640, max(260, self.win.get_height() / uiscale.F - 150))
        box.set_margin_end(12)          # the scrollbar takes its room from here (see widgets.tall)
        sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=box, max_content_height=h, propagate_natural_height=True, propagate_natural_width=True)       # as wide as its longest line
        outer.append(sw); pop.set_child(outer)
        open_popover(pop)
        def show_current():                           # the one that is chosen is in sight when the list opens
            b = rows.get(current() or "")
            ok, r = b.compute_bounds(box) if b is not None else (False, None)
            if ok:
                adj = sw.get_vadjustment(); adj.set_value(max(0, r.get_y() + r.get_height() / 2 - adj.get_page_size() / 2))
            return False
        GLib.idle_add(show_current)

    def _mark_theme(self):
        for k, b in getattr(self, "theme_rows", {}).items():
            mark_on(b, k == themes.canonical(self.theme))

    def _build(self):
        core = self.core
        hb = Gtk.HeaderBar(show_title_buttons=False); hb.add_css_class("top")
        # The window's own buttons are placed here: left to the bar, GTK from 4.20 on stretches them over its whole height.
        for side, pack in ((Gtk.PackType.START, hb.pack_start), (Gtk.PackType.END, hb.pack_end)):
            wc = Gtk.WindowControls(side=side, valign=Gtk.Align.CENTER)
            wc.bind_property("empty", wc, "visible", GObject.BindingFlags.SYNC_CREATE | GObject.BindingFlags.INVERT_BOOLEAN)
            pack(wc)
        logo = Gtk.Box(spacing=6)
        self.cat = CatWidget(42, lambda: self.theme, level_fn=core.player.bass,
                             want=lambda hz: core.player.want_spectrum("cat", hz), dance=lambda: bool(core.settings.get("cat_dance")))
        self.cat.set_tooltip_text("Mew naps while it is quiet and bops along when music plays")
        wm = Gtk.Label(); wm.set_markup('Mew<span alpha="100%">sic</span>'); wm.add_css_class("wordmark")
        logo.append(self.cat); logo.append(wm)
        self.back_btn = button("back", tip="Back (Alt+Left)", css=("flat", "round"), cb=self.back); self.back_btn.set_sensitive(False)
        hb.pack_start(logo); hb.pack_start(self.back_btn)
        self.paw = lately.Paw(self.lately); hb.pack_start(self.paw)
        self.search = Gtk.SearchEntry(placeholder_text="Search artists, albums, tracks  (Ctrl+F)")
        widgets.named(self.search, "Search the library")
        self.search.set_tooltip_text("Type to search the whole library. Escape clears it.")
        self.search.connect("search-changed", self._on_search)
        self.search.connect("stop-search", lambda e: e.set_text(""))
        hb.set_title_widget(widgets.flex(self.search, 120, 420))
        hb.pack_end(button("compact", tip="Compact player: a small window with just the cover, what is playing and the buttons to play (Ctrl+M).\nThe same queue and the same sound; this window comes back with the button there, or Ctrl+M again.",
                           css=("flat", "round"), cb=lambda: self.set_compact(True)))
        hb.pack_end(button("settings", tip="Settings: music folder, sound output, leveling, look, online lookups", css=("flat", "round"), cb=self.open_settings))
        self.theme_btn = button("theme", tip="Change the theme. The list stays open, so you can try several.", css=("flat", "round"), cb=lambda: self.theme_popover(self.theme_btn))
        hb.pack_end(self.theme_btn)
        hb.pack_end(self._sizer("main"))
        title = Gtk.Overlay(child=hb)
        self.win.set_titlebar(title)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        mid = Gtk.Box(vexpand=True)
        # sidebar
        side = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); side.add_css_class("sidebar"); side.set_size_request(226, -1); side.set_hexpand(False)
        self.side = side
        self.navbtns = {}
        def nav_btn(key, ic, text, tip, cb):
            b = button(ic, text, tip=tip, css="nav", cb=cb); b.get_child().get_last_child().set_ellipsize(Pango.EllipsizeMode.END)
            self.navbtns[key] = b
            return b
        lrow = Gtk.Box()
        lrow.append(label("LIBRARY", css="section")); lrow.get_first_child().set_hexpand(True)
        lrow.append(self._sizer("side"))
        side.append(lrow)
        lib = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)        # as high as it needs to be; in a very low window it scrolls
        side.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=lib, propagate_natural_height=True, min_content_height=108))
        lib.append(nav_btn("albums", "album", "Albums", "Your album wall", lambda: self.nav("albums")))
        lib.append(nav_btn("artists", "artist", "Artists", "Everyone in your library", lambda: self.nav("artists")))
        lib.append(nav_btn("composers", "composer", "Composers", "Who wrote the music: classical composers and their works, gathered from the composer tags", lambda: self.nav("composers")))
        lib.append(nav_btn("genres", "genre", "Genres", "Families and styles, where each album's genre comes from, and the online lookup for albums without one", lambda: self.nav("genres")))
        lib.append(nav_btn("now", "wave", "Now playing", "Big cover, lyrics and the visualizer", lambda: self.nav("now")))
        lib.append(nav_btn("queue", "queue", "Queue", "What plays next", lambda: self.nav("queue")))
        scroller_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); scroller_box.add_css_class("lists")
        self.folds = {}
        arow = Gtk.Box()
        self.auto_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        arow.append(self._fold_head("auto", "AUTO PLAYLISTS", self.auto_box))
        aadd = button("plus", tip="New auto playlist with your own rule, for example random Classical albums or the newest Metal tracks", css=("flat", "round", "head-btn"), cb=self.new_auto_playlist, size=12)
        aadd.set_valign(Gtk.Align.CENTER); aadd.set_margin_top(10); arow.append(aadd)
        scroller_box.append(arow); scroller_box.append(self.auto_box)
        icons = {"loved": "heart", "random_albums": "dice", "random": "shuffle", "newest": "star", "newest_albums": "sparkle", "recent": "clock", "most": "repeat", "never": "note", "forgotten": "refresh"}
        for sid, name, hint in SMART:
            self.auto_box.append(nav_btn(("smart", sid), icons[sid], name, hint + ". Fills itself.", lambda sid=sid: self.nav("list", kind="smart", id=sid)))
        row = Gtk.Box()
        self.pl_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        row.append(self._fold_head("lists", "PLAYLISTS", self.pl_box))
        add = button("plus", tip="New empty playlist", css=("flat", "round", "head-btn"), cb=lambda: self.ask_text("New playlist", "", lambda n: (core.db.create_playlist(n), self.fold("lists", False), core.emit("playlists"))), size=12)
        imp = button("download", tip="Import playlist files from another player (.m3u, .m3u8, .pls, .xspf)", css=("flat", "round", "head-btn"), cb=self.choose_playlist_files, size=12)
        for b in (imp, add):
            b.set_valign(Gtk.Align.CENTER); b.set_margin_top(10); row.append(b)
        scroller_box.append(row)
        scroller_box.append(self.pl_box)
        side.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=scroller_box, min_content_height=76))
        self.scan_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3, visible=False); self.scan_box.set_margin_start(8); self.scan_box.set_margin_end(8); self.scan_box.set_margin_top(6)
        self.scan_label = label("", css=("dim", "small")); self.scan_bar = widgets.named(Gtk.ProgressBar(), "Measuring loudness")
        self.scan_box.append(self.scan_label); self.scan_box.append(self.scan_bar)
        self.scan_box.set_tooltip_text("Mewsic measures how loud each track is, once, in the background at low priority.\nYour files are only read, never changed. Leveling uses the results.")
        side.append(self.scan_box)
        mid.append(widgets.flex(side, 226, 226))         # one width, however long a playlist's name or the line about loudness is
        # pages
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=140, hhomogeneous=False, vhomogeneous=False); self.stack.add_css_class("content")
        # The pages' place asks for the same small room whichever page is showing. So no page decides how small the window can be, and
        # changing pages never changes the window's size. A page that needs more than there is can be scrolled.
        self.room = Gtk.ScrolledWindow(child=self.stack, hexpand=True); self.room.set_size_request(*self._page_room()); self.room.add_css_class("pages")
        from .nowplaying import NowPlaying
        def lazy(module, cls):
            return lambda: getattr(__import__("mew." + module, fromlist=[cls]), cls)(self)
        self.pages = Pages(self.stack, {"composers": lazy("composerui", "ComposersPage"), "composer": lazy("composerui", "ComposerPage"), "genres": lazy("genreui", "GenresPage"),
                                         "checkup": lazy("checkup", "CheckupPage")})
        for k, p in {"albums": views.AlbumsPage(self), "artists": views.ArtistsPage(self), "album": views.AlbumPage(self), "artist": views.ArtistPage(self),
                     "list": views.ListPage(self), "queue": views.QueuePage(self), "now": NowPlaying(self)}.items():
            self.pages[k] = p
            self.stack.add_named(p, k)
        self.say = lately.Say()
        over = Gtk.Overlay(child=self.room, hexpand=True); over.add_overlay(self.say)      # it lies over the foot of the page: nothing moves for it
        mid.append(over)
        root.append(mid)
        self.bar = PlayerBar(self); root.append(self.bar)
        def follow(*_):
            s = self.win.get_surface()
            if s is not None:
                s.connect("layout", lambda _s, w, _h: GLib.idle_add(lambda: self.bar.fit(self.win.get_width() / uiscale.F) and False))
        self.win.connect("realize", follow)
        content = self._drop_zone(root)
        self.win.set_child(content)
        self.edges = Edges(self.win, content, title)
        self._apply_zoom(); self._sync_sizers()
        self.sizers["main"].set_visible(core.settings.get("resizing") != "off")
        self._refresh_playlists()
        keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        keys.connect("key-pressed", self._on_key)
        self.win.add_controller(keys)

    def _fold_head(self, key, text, box):
        """The heading of a part of the side menu. A click folds the part away and back; it stays that way until the next click."""
        b = Gtk.Button(hexpand=True); b.add_css_class("fold")
        r = Gtk.Box(spacing=0); b.set_child(r)
        r.append(widgets.flex(label(text, css="section"), 60, None)); mark = icon("open", 11); mark.add_css_class("fold-mark"); r.append(mark)
        n = label("", css=("fold-n",)); r.append(n)
        b.connect("clicked", lambda _b: self.fold(key, box.get_visible()))
        self.folds[key] = (b, box, mark, n, text.capitalize())
        box.set_visible(key not in (self.core.settings.get("side_closed") or []))
        return b

    def fold(self, key, closed):
        shut = [k for k in (self.core.settings.get("side_closed") or []) if k != key] + ([key] if closed else [])
        self.core.settings.set("side_closed", shut)
        self.folds[key][1].set_visible(not closed)
        self._sync_folds()

    def _sync_folds(self):
        for key, (b, box, mark, n, name) in self.folds.items():
            on = box.get_visible()
            count = len(SMART) if key == "auto" else len(self.core.db.playlists())
            mark.set_from_icon_name(f"mew-{'open' if on else 'closed'}-symbolic")
            n.set_label(str(count)); n.set_visible(not on and count > 0 and widgets.ZOOM["side"] < 125)          # what is folded away is still counted, where there is room for it
            b.set_tooltip_text(f"{'Hide' if on else 'Show'} the {name.lower()}")
            widgets.named(b, name); b.update_state([Gtk.AccessibleState.EXPANDED], [1 if on else 0])

    def _wire(self):
        c = self.core
        c.connect("notice", self._on_notice)
        c.player.connect("seeked", self._seeked)
        c.connect("notice-over", lambda _c, key: self.lately.over(key))
        c.connect("track", self._on_track)
        c.connect("state", self._on_state)
        c.connect("gain", self._on_gain)
        c.connect("library", self._on_library)
        c.connect("playlists", lambda *_: self._refresh_playlists())
        c.connect("queue", lambda *_: self.bar.sync_modes())
        c.connect("sleep", self._on_sleep)
        c.connect("loudness", self._on_loudness)
        c.connect("loudness-idle", lambda *_a: self.scan_box.set_visible(False))
        c.connect("output", lambda *_a: "now" in self.pages and self.pages["now"].refresh_chips(probe=True))
        c.connect("art", self._on_art)
        c.connect("loved", self._on_loved)
        c.connect("genres", lambda *_: "genres" in self.pages and self.pages["genres"].on_genres())
        c.settings.on_change(self._on_setting)
        c.open_releases = lambda: self.open_uri(config.RELEASES)
        self.daily = update.Daily(c)

    # ------------------------------------------------------------ events
    def _on_notice(self, _c, text, kind):
        """A line for the list behind the paw (lately.py). 'quiet': it happened by itself in the background."""
        c = self.core
        asks = any(a[0] == "Yes" for a in c.notice_actions) or c.notice_key == "update"
        new = self.lately.add(text, kind, c.notice_actions, c.notice_key, asks=asks, worth=c.notice_line)
        small = self.compact_on()
        paw = self.compact.paw if small else self.paw
        if new and kind != "quiet":
            paw.flash()
        if c.notice_line and not small and not self.pages["now"].is_fullscreen():
            self.say.show(text, kind)
        # GTK 4.14: a screen reader reads the line out without moving there. Not on Windows: no screen reader hears GTK there, and
        # once the paw's list had been open, GTK crashed in this call (measured on Windows Server 2022 and 2025).
        if new and not plat.WIN and hasattr(paw, "announce"):
            paw.announce(text, Gtk.AccessibleAnnouncementPriority.MEDIUM)

    def _on_sleep(self, *_):
        """The sleep timer was set, changed or called off, or it has stopped the music."""
        for w in (self.bar, self.compact):
            if w is not None:
                w.sync_sleep(); w.rest()

    def _on_track(self, _c, it):
        self.sync_theme()
        if self.compact_on():               # the big window hears of it when it is back (_main_wakes)
            self.compact.set_track(it)
        else:
            self.bar.set_track(it)
            for k in ("album", "list", "queue", "now", "composer"):
                if k in self.pages:
                    p = self.pages[k]
                    (p.set_track(it) if k == "now" else p.mark())
        if it and not self.core.settings.get("default_asked"):
            from . import asks
            GLib.timeout_add_seconds(6, lambda: asks.default_player(self) and False)
        if it:
            for w in (self.win, self.compact):
                if w is not None:
                    w.set_title(f"{it['t'].get('title', '')} · {it['t'].get('artist', '')} · Mewsic")
        self._remotes_changed()

    def _remotes_changed(self):
        """Tell the desktop's media controls what plays now."""
        for name in ("mpris", "smtc"):
            r = getattr(self, name, None)
            if r:
                r.changed()

    def _seeked(self, *_):
        """A jump in the track, also a paused one: the clocks look where it is now."""
        self.bar._settle = 3; self.bar.wake()
        now = dict.get(self.pages, "now")
        if now is not None:
            now.wake()

    def _on_state(self, _c, st):
        self.bar.set_state(st)
        self.cat.set_playing(st == "playing")
        self.pages["now"].set_state(st)
        if self.compact is not None:
            self.compact.set_state(st)
        self._remotes_changed()

    def _cover_news(self):
        """The album that plays may have another cover now (its picture was replaced, or one was found for it): the player bar
        and the page with the lyrics show it at once, not at the next track."""
        it = self.core.current()
        a = self.album_row(it["t"].get("album_id")) if it else None
        if a and (self.bar.cover.key or ())[:3] != self.art.album_key(a):
            self.bar.set_track(it); self.pages["now"].cover_again()

    def _on_library(self, *_):
        self._albums.clear()
        self.sync_theme()                   # (a theme that follows the cover: it may be another one, see _cover_news)
        if self.compact_on():               # the pages are brought up to date when they can be seen again
            self._stale.add("library")
            return self.compact.set_track(self.core.current())
        if self.core.settings.get("art_auto") and not getattr(self, "_theme_refresh", False):
            from .fetchui import BulkArt
            if not BulkArt.running and self.core.db.val("SELECT COUNT(*) FROM albums WHERE art_src IS NULL"):
                BulkArt(self)
        for p in self.pages.built("albums", "artists", "album", "artist", "list", "composers", "composer", "genres"):
            p.refresh()
        self._cover_news()

    def _on_loved(self, _c, kind, id_, on):
        at = self.core.db.val(f"SELECT loved FROM {'albums' if kind == 'album' else 'tracks'} WHERE id=?", (id_,)) if on else None
        if kind == "album":
            self._albums.pop(id_, None)
            for k in ("albums", "artist"):
                self.pages[k].grid.set_loved(id_, at)
        else:
            self.bar.sync_heart(); self.pages["now"].sync_heart()
            if self.compact is not None:
                self.compact.sync_heart()
            for p in self.pages.built("composer"):
                p.list.set_loved(id_, at)
        for k in ("album", "list", "queue"):
            self.pages[k].set_loved(kind, id_, at)

    def _on_art(self, _c, kind, key):
        self._albums.clear(); self._viz_pal = None
        self.art.invalidate()
        self.sync_theme()                   # a theme that follows the cover follows the new one
        if self.compact_on():
            self._stale.add("art")
            return self.compact.set_track(self.core.current())
        for p in self.pages.built("albums", "artists", "album", "artist", "composers", "composer"):
            p.refresh()
        self._cover_news()
        self.bar.set_track(self.core.current()); self.pages["now"].set_track(self.core.current())

    def _on_loudness(self, _c, done, left):
        total = done + left
        if left <= 0:
            self.scan_box.set_visible(False)
            if done:
                t = self.core.target()
                self.core.notify(f"Loudness measured for all tracks. Leveling target: {t:.1f} LUFS" + (" (chosen to fit your library)" if self.core.settings.get("leveling_target") == "auto" else "") + ".", "quiet")
            return
        now = time.monotonic()
        if self.scan_box.get_visible() and now - getattr(self, "_loud_shown", 0.0) < 1.0:
            return              # one redraw a second is plenty for a count that runs for hours; every redraw is work for the whole desktop
        self._loud_shown = now
        self.scan_box.set_visible(True)
        rate = done / max(1.0, time.time() - self.core.loud.started)
        eta = left / rate if rate > 0 else 0
        self.scan_label.set_label(f"Loudness: {left:,} left" + (f", about {fmt_long(eta)}" if done > 20 else ""))
        self.scan_bar.set_fraction(done / total if total else 0)

    def _on_setting(self, key, value):
        if key in ("volume", "leveling_mode", "native_rate", "tone_on") and "now" in self.pages:
            self.pages["now"].refresh_chips(probe=key == "native_rate")      # what the chips say depends on these
        if key in ("volume", "shuffle", "repeat") and not plat.WIN and not getattr(self, "_remotes_due", 0):
            # the Linux desktop's media controls show these too (Windows' panel has none of the three); a volume slider being
            # dragged is one message, not fifty
            self._remotes_due = GLib.timeout_add(150, lambda: setattr(self, "_remotes_due", 0) or self._remotes_changed() or False)
        if key == "compact_top" and self.compact is not None:
            self.compact.sync_top()
        if key == "theme":
            self._by_hand = self.core.started
            w = getattr(self, "_settings_win", None)
            if w is not None and w.get_visible():           # changed from the top bar while Settings is open: its list follows
                w.theme_dd.set_selected(themes.ORDER.index(themes.canonical(value)))
            self.sync_theme()
        elif key == "cover_size":
            # the slider reports every step of a drag; the walls follow at once, the small copies (a new size means new copies) once it rests
            for p in self.pages.built("albums", "artists", "artist", "composers"):
                p.grid.recolumn()
            if getattr(self, "_cs_timer", 0):
                GLib.source_remove(self._cs_timer)
            def settle():
                for p in self.pages.built("albums", "artists", "artist", "composers"):
                    p.grid.retile()
                return self._size_settled()
            self._cs_timer = GLib.timeout_add(450, settle)
        elif key in ("zoom_main", "zoom_side"):
            self._on_zoom(key[5:])
        elif key == "resizing":
            # the copies in use now are the ones that go on serving every size; with 'sharp' each size gets its own again
            self.core.settings.set("copies_base", self.art.px / self._screen_scale() if value == "soft" else 0)
            self.sizers["main"].set_visible(value != "off")
            if self.art.px and value != "soft":
                self._size_settled()
        elif key == "covers_ahead":
            if value:
                self._prebuild_covers()
            else:
                self.art.stop_ahead(); self.core.over("covers")
        elif key in ("leveling_mode", "tone_on", "shuffle", "repeat"):
            if key == "leveling_mode" and value == "off":
                self.scan_box.set_visible(False)        # measuring stops as well: only leveling uses it
            self.bar.sync_modes()
        elif key == "animations":
            self.apply_animations()
        elif key == "cat_dance":
            self.cat.refresh()
        elif key == "perf_log":
            self.perf.set_enabled(value)
        elif key == "viz_yield":
            self.gov.enabled = bool(value)
            if not value:
                self.gov.reset()

    def _show_theme(self, name):
        self.apply_theme(name)
        self._mark_theme()
        if self.compact_on():               # the colors are in place for every window; the big one's pictures are made anew when it is back
            self._stale.add("theme")
            return self.compact.set_track(self.core.current())
        self._theme_pages()

    def _theme_pages(self):
        for p in self.pages.values():
            if hasattr(p, "redo"):
                p.redo()            # stand-in covers carry the theme's colors: the walls build their tiles again
            p.queue_draw()
        self._theme_refresh = True; self._on_library(); self._theme_refresh = False
        self._viz_pal = None; self.cat.queue_draw(); self.bar.set_track(self.core.current()); self.pages["now"].set_track(self.core.current(), force=True)

    def _on_search(self, e, waited=False):
        """Two letters find half the library, and most who type them are on their way to a third: that search waits a moment."""
        if self._search_wait:
            GLib.source_remove(self._search_wait); self._search_wait = 0
        q = e.get_text().strip()
        if len(q) == 2 and not waited:
            def late():
                self._search_wait = 0
                self._on_search(e, waited=True)
                return False
            self._search_wait = GLib.timeout_add(250, late)
        elif len(q) >= 2:
            if self.history and self.history[-1][0] == "list" and self.history[-1][1].get("kind") == "search":
                self.history.pop()
            self.nav("list", kind="search", q=q)
        elif not q and self.history and self.history[-1][0] == "list" and self.history[-1][1].get("kind") == "search":
            self.back()

    def _on_key(self, _c, keyval, _code, state):
        ctrl = bool(state & Gdk.ModifierType.CONTROL_MASK); alt = bool(state & Gdk.ModifierType.ALT_MASK)
        editing = isinstance(self.win.get_focus(), Gtk.Editable) or isinstance(self.win.get_focus(), Gtk.Text)
        now = self.pages["now"]
        if now.is_fullscreen() and not now.menu_open():
            if keyval == Gdk.KEY_Escape:
                now.set_fullscreen(False); return True
            if not ctrl and not alt and now.key(keyval):
                return True
        if keyval == Gdk.KEY_F11:
            self.nav("now", tab="viz"); now.set_fullscreen(not now.is_fullscreen()); return True
        if ctrl and keyval in (Gdk.KEY_f, Gdk.KEY_F):
            self.search.grab_focus(); return True
        if ctrl and not alt and not now.is_fullscreen():
            d = {Gdk.KEY_plus: 1, Gdk.KEY_equal: 1, Gdk.KEY_KP_Add: 1, Gdk.KEY_minus: -1, Gdk.KEY_underscore: -1, Gdk.KEY_KP_Subtract: -1, Gdk.KEY_0: 0, Gdk.KEY_KP_0: 0}.get(keyval)
            if d is not None:
                self.zoom("main", d); return True
        if keyval == Gdk.KEY_Escape and "queue" in self.pages and self.pages["queue"].list.drag_cancel():
            return True
        if self.common_key(keyval, state, self.win):
            return True
        if editing:
            return False
        if alt and keyval == Gdk.KEY_Left:
            self.back(); return True
        if ctrl and not alt and keyval in (Gdk.KEY_z, Gdk.KEY_Z) and getattr(self, "_page_name", "") == "queue":
            self.core.undo(); return True
        return False

    def _on_close(self, *_):
        if getattr(self, "_closed", False):
            return False
        self._closed = self._gone = True
        self._note_place("compact" if self.compact_on() else "main")
        if self.compact is not None:
            c, self.compact = self.compact, None
            c.destroy()
        if self.desktop is not None:
            self.desktop.rest()
        if plat.WIN:
            from . import onlyone
            onlyone.closing()           # a start that arrives from now on waits until this Mewsic has ended, and then takes its place
        s = self.core.settings
        if not self.pages["now"].is_fullscreen():
            w, h = self.win.get_default_size()         # GTK keeps this at the size the window has when it is not filling the screen
            s.set("window", [w if w > 0 else self.win.get_width(), h if h > 0 else self.win.get_height(), self.win.is_maximized()], save=False)
            s.set("window_at", uiscale.F, save=False)
        self.pages["now"].stop()
        self.art.close()
        self.perf.close()
        self.core.shutdown()
        return False

    # ------------------------------------------------------------ navigation
    def nav(self, page, **args):
        if self.history and self.history[-1] == (page, args):
            pass
        else:
            self.history.append((page, args))
            del self.history[:-40]
        self._show(page, args)

    def back(self):
        if len(self.history) > 1:
            self.history.pop()
            page, args = self.history[-1]
            self._show(page, args)

    def _show(self, page, args):
        prev = self.stack.get_visible_child_name()
        if prev == "now" and page != "now":
            self.pages["now"].hidden()
        for k in ("albums", "artists", "artist", "composers"):
            if k in self.pages:
                g = self.pages[k].grid
                (g.shown if k == page else g.hidden)()
        self.pages[page].show(**args)
        self.stack.set_visible_child_name(page)
        self._page_name = page
        self.back_btn.set_sensitive(len(self.history) > 1)
        active = ("smart", args.get("id")) if page == "list" and args.get("kind") == "smart" else (("pl", args.get("id")) if page == "list" and args.get("kind") == "playlist" else page)
        for k, b in self.navbtns.items():
            (b.add_css_class if k == active else b.remove_css_class)("active")

    def album_row(self, aid):
        if not aid:
            return None
        if isinstance(aid, str):                  # a file played from outside the library
            return self.core.outside_albums.get(aid)
        if aid not in self._albums:
            self._albums[aid] = self.core.db.album(aid)
        return self._albums[aid]

    def _refresh_playlists(self):
        for k in [k for k in self.navbtns if isinstance(k, tuple) and k[0] == "pl"]:
            del self.navbtns[k]
        clear(self.pl_box)
        pls = self.core.db.playlists()
        for p in pls:
            b = button("sparkle" if p["kind"] == "smart" else "playlist", p["name"], tip=f"{p['name']}\n{p['n']} tracks" if p["kind"] != "smart" else f"{p['name']}\nAuto playlist", css="nav", cb=lambda pid=p["id"]: self.nav("list", kind="playlist", id=pid))
            b.get_child().set_halign(Gtk.Align.START); b.get_child().get_last_child().set_ellipsize(Pango.EllipsizeMode.END)
            self.navbtns[("pl", p["id"])] = b
            self.pl_box.append(b)
        if not pls:
            self.pl_box.append(label("None yet. Use + to make one, the arrow to import some from another player, or right-click any track.", css=("dim", "small"), wrap=True))
            self.pl_box.get_last_child().set_margin_start(10)
        self._sync_folds()
        p = self.pages["list"] if self.stack.get_visible_child_name() == "list" else None        # the playlist on screen may have got longer
        if p is not None and p.pl and p.pl["kind"] == "manual" and self.core.db.playlist(p.pl["id"]) and self.core.db.playlist_track_ids(p.pl["id"]) != p._ids():
            p.show(**p.args)

    # ------------------------------------------------------------ menus
    def _playlist_entries(self, track_ids_fn, look=None):
        """The part of a menu that puts tracks into a playlist: all playlists, the ones used last first. A tick marks the ones that
        hold all of it already. look: a quicker way to the same track ids, in any order, for the ticks."""
        core = self.core
        new = lambda: self.save_as_playlist(track_ids_fn(), "")
        lists = core.playlists_by_use()
        if not lists:
            return [("Add to a new playlist...", "plus", new)]
        ids = {i for i in (look or track_ids_fn)() if i is not None}
        have = core.db.playlists_with(ids)
        return ["ADD TO A PLAYLIST", [(p["name"], "check" if ids and have.get(p["id"], 0) == len(ids) else "playlist", lambda p=p: core.add_to_playlist(p["id"], track_ids_fn())) for p in lists],
                ("New playlist...", "plus", new)]

    def artist_tracks(self, name):
        """Everything by an artist, oldest album first."""
        db = self.core.db
        return [t for a in db.albums(artist=name, order="year")[::-1] for t in db.album_tracks(a["id"])]

    def _of(self, kind, d):
        """(all tracks of what a tile stands for, in playing order; their ids in any order, quickly; what it is called)"""
        db = self.core.db
        if kind == "album":
            return (lambda: db.album_tracks(d["id"])), None, d["title"]
        if kind == "artist":
            return (lambda: self.artist_tracks(d["name"])), None, d["name"]
        return (lambda: self.composer_rows(d["key"])), (lambda: (self.core.composers().get(d["key"]) or {"ids": []})["ids"]), d["name"]

    def add_menu(self, widget, kind, d):
        """The + on a cover: put this album, or everything by this artist or composer, into a playlist or the queue."""
        core = self.core
        tracks, look, name = self._of(kind, d)
        def queue(first):
            if kind == "album":
                return core.queue_album(d["id"], first)
            ts = tracks()
            core.enqueue(ts, first)
            core.notify(f"{'Playing next' if first else 'Added to the queue'}: {len(ts):,} track{'s' if len(ts) != 1 else ''} by {name}", "ok", core.undo_offer())
        return Menu(widget, self._playlist_entries(lambda: [t["id"] for t in tracks()], look) + [None, ("Play next", "next", lambda: queue(True)), ("Add to queue", "queue", lambda: queue(False))])

    def add_track_menu(self, widget, t, above=False):
        """The icon beside a track's heart (player bar, queue, Now playing): put this one track into a playlist."""
        return Menu(widget, self._playlist_entries(lambda: [t["id"]]), above=above).hold(widget)

    def menu_album(self, widget, a, x, y, on_page=False):
        core = self.core
        ids = lambda: [t["id"] for t in core.db.album_tracks(a["id"])]
        e = [] if on_page else [("Play this album", "play", lambda: core.play_album(a["id"])), ("Play next", "next", lambda: core.queue_album(a["id"], True)), ("Add to queue", "plus", lambda: core.queue_album(a["id"])), None]
        loved = core.is_loved("album", a["id"])
        e += self._playlist_entries(ids) + [None, ("Remove the heart" if loved else "Give this album a heart", "heart", lambda: core.set_loved("album", a["id"], not loved)),
              ("Set the genre...", "genre", lambda: self.genre_dialog("album", core.db.album(a["id"]) or a)),
              ("Find a cover online...", "image", lambda: self.fetch_album_art(a)),
              ("Open the album's folder", "folder", lambda: self.open_folder(a["dir"]))]
        if not on_page:
            e.insert(3, ("Open artist", "artist", lambda: self.nav("artist", name=a["artist"])))
        Menu(widget, e, x, y)

    def menu_artist(self, widget, ar, x, y):
        db, core, name = self.core.db, self.core, ar["name"]
        tracks = lambda: self.artist_tracks(name)
        def shuffled():
            tr = tracks(); random.shuffle(tr); core.play_tracks(tr)
        Menu(widget, [("Open artist", "artist", lambda: self.nav("artist", name=name)),
                      ("Play all", "play", lambda: core.play_tracks(tracks())),
                      ("Shuffle tracks", "shuffle", shuffled),
                      ("Shuffle albums", "shuffle-albums", lambda: core.play_albums_shuffled(db.albums(artist=name), f" by {name}")), None]
             + self._playlist_entries(lambda: [t["id"] for t in tracks()])
             + [None, ("Set the genre...", "genre", lambda: self.genre_dialog("artist", name)),
                ("Find a picture online...", "image", lambda: self.fetch_artist_art(name))], x, y)

    def composer_rows(self, key):
        """A composer's tracks in the order of the works list."""
        from . import composers
        p = self.core.composers().get(key)
        if not p:
            return []
        tracks = self.core.db.tracks_by_ids(p["ids"])
        albums = {a["id"]: a for a in (self.album_row(i) for i in {t["album_id"] for t in tracks}) if a}
        return composers.works(tracks, albums, key)

    def menu_composer(self, widget, p, x, y):
        core = self.core
        def shuffled():
            rows = self.composer_rows(p["key"]); random.shuffle(rows); core.play_tracks(rows)
        Menu(widget, [("Open composer", "composer", lambda: self.nav("composer", key=p["key"])),
                      ("Play all, work by work", "play", lambda: core.play_tracks(self.composer_rows(p["key"]))),
                      ("Shuffle tracks", "shuffle", shuffled), None]
             + self._playlist_entries(lambda: [t["id"] for t in self.composer_rows(p["key"])], self._of("composer", p)[1])
             + [None, ("Find a picture online...", "image", lambda: self.fetch_artist_art(p["name"]))], x, y)

    def genre_dialog(self, kind, target):
        from .genreui import GenreDialog
        self._last_genre_dialog = GenreDialog(self, kind, target)

    def restart(self):
        """Close properly and start again (used after a restore was prepared). The new Mewsic waits until this one has gone."""
        plat.restart_after(os.getpid())
        self.shut()

    def menu_tracks(self, widget, tracks, x, y, extra=(), queue=True):
        core = self.core
        t = tracks[0]
        e = []
        heart = []
        outside = bool(t.get("outside"))
        if outside:
            heart = [("Open the folder this file is in", "folder", lambda: self.open_folder(t["path"], reveal=True))]
        elif len(tracks) == 1 and t.get("id") is not None:
            loved = core.is_loved("track", t["id"])
            heart = [("Remove the heart" if loved else "Give this track a heart", "heart", lambda: core.set_loved("track", t["id"], not loved))]
        if queue:
            e += [("Play next", "next", lambda: (core.enqueue(tracks, True), core.notify(f"Playing next: {t['title']}", "ok", core.undo_offer()))),
                  ("Add to queue", "plus", lambda: (core.enqueue(tracks), core.notify(f"Added to the queue: {t['title']}", "ok", core.undo_offer()))), None]
        if t.get("album_id") and not outside:
            e.append(("Go to album", "album", lambda: self.nav("album", id=t["album_id"])))
        a = self.album_row(t.get("album_id")) if not outside else None
        if a:
            e.append(("Go to artist", "artist", lambda: self.nav("artist", name=a["artist"])))
        if t.get("composer"):
            from . import composers
            who = composers.credits(t)
            if who and self.core.composers().get(who[0][0]):
                e.append((f"Go to composer: {who[0][1]}", "composer", lambda: self.nav("composer", key=who[0][0])))
        e += [None] + heart + ([] if outside else ([None] if heart and core.playlists_by_use() else []) + self._playlist_entries(lambda: [x_["id"] for x_ in tracks])) + list(extra)
        Menu(widget, e, x, y)

    # ------------------------------------------------------------ dialogs
    def dialog(self, title, width=420, parent=None):
        w = Gtk.Window(transient_for=parent or self.top(), modal=True, title=title, default_width=width, resizable=False)
        w.add_css_class("mew-dialog")
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(18)
        w.set_child(box)
        k = Gtk.EventControllerKey(); k.connect("key-pressed", lambda _c, kv, *_: kv == Gdk.KEY_Escape and (w.close() or True)); w.add_controller(k)
        return w, box

    def ask_text(self, title, initial, cb):
        w, box = self.dialog(title)
        box.append(label(title, css="h2"))
        e = widgets.named(Gtk.Entry(text=initial or "", activates_default=True), title); e.add_css_class("boxy"); box.append(e)
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        def ok(*_):
            text = e.get_text().strip()
            w.close()
            if text:
                cb(text)
        row.append(button(text="Cancel", cb=w.close)); okb = button(text="OK", css="go", cb=ok); row.append(okb)
        box.append(row); w.set_default_widget(okb); w.present(); e.grab_focus()

    def confirm(self, text, cb, yes="Yes, do it"):
        w, box = self.dialog("Please confirm")
        box.append(label(text, wrap=True))
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        row.append(button(text="Cancel", cb=w.close)); row.append(button(text=yes, css="go", cb=lambda: (w.close(), cb())))
        box.append(row); w.present()

    def save_as_playlist(self, ids, default):
        ids, left = self.core.library_ids(ids)
        if not ids:
            return self.core.notify("There is nothing to put in a playlist." + left, "info", line=True)
        def make(name):
            pid = self.core.db.create_playlist(name)
            self.fold("lists", False)
            self.core.db.set_playlist_items(pid, ids)
            self.core.used_playlist(pid)
            self.core.emit("playlists"); self.core.notify(f"Saved the playlist {name} with {len(ids)} track{'s' if len(ids) != 1 else ''}." + left, "ok")
        self.ask_text("Name for the new playlist", default, make)

    def new_auto_playlist(self):
        """Small form for a self-filling playlist: what to fill it with, how many, and optional genre limits."""
        core = self.core
        w, box = self.dialog("New auto playlist", 460)
        box.append(label("New auto playlist", css="h2"))
        box.append(label("It fills itself by this rule every time you open it or roll again.", css=("dim", "small"), wrap=True))
        name = Gtk.Entry(placeholder_text="Name, for example Classical evening"); name.add_css_class("boxy"); widgets.named(name, "Name of the auto playlist"); box.append(name)
        kinds = [(k, n) for k, n, _h in SMART]
        kind = Gtk.DropDown.new_from_strings([n for _k, n in kinds])
        widgets.named_choice(kind, "Fill with")
        count = widgets.named(Gtk.SpinButton.new_with_range(1, 500, 1), "How many albums or tracks"); count.set_value(5)
        kind.connect("notify::selected", lambda d, _p: count.set_value(5 if "albums" in kinds[d.get_selected()][0] else 100))
        from . import genres
        from .genrepick import GenrePicker, PickChips
        picks = [[], []]                      # genres to include and to leave out
        gbtn = button("genre", "Any genre", css="pill")
        def set_picks(inc, exc):
            picks[0], picks[1] = genres.clean_picks((inc, exc))
            gbtn.get_child().get_last_child().set_label("Change genres" if picks[0] or picks[1] else "Any genre")
            chips.sync()
        chips = PickChips(lambda: picks, set_picks)
        picker = GenrePicker(self, gbtn, lambda: picks, set_picks)
        gbtn.connect("clicked", lambda *_: picker.open())
        self._last_playlist_form = (w, picker, picks, name)
        for text, wdg, tip in (("Fill with", kind, "What kind of selection"), ("How many (albums or tracks)", count, "Albums for the album kinds, tracks otherwise"),
                               ("Genres", gbtn, f"Include up to {genres.PICK_MAX} genres or styles, and leave out up to {genres.PICK_MAX}, for example no Classical in a workout mix")):
            r = Gtk.Box(spacing=12); l = label(text); l.set_hexpand(True); r.append(l); wdg.set_tooltip_text(tip); r.append(wdg); box.append(r)
        box.append(chips)
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        def ok():
            k = kinds[kind.get_selected()][0]
            rule = {"kind": k, "n": int(count.get_value()), "genre": picks[0] or None, "exclude_genre": picks[1] or None}
            if k == "loved":
                rule["limit"] = True
            title = name.get_text().strip() or (kinds[kind.get_selected()][1] + (f": {genres.describe(picks[0], picks[1], 2)}" if picks[0] or picks[1] else ""))
            pid = core.db.create_playlist(title, "smart", rule)
            w.close(); core.emit("playlists"); self.nav("list", kind="playlist", id=pid)
            core.notify(f"Auto playlist {title} created", "ok")
        row.append(button(text="Cancel", cb=w.close)); row.append(button(text="Create", css="go", cb=ok))
        box.append(row); w.present(); name.grab_focus()

    def choose_playlist_files(self):
        d = Gtk.FileDialog(title="Choose playlist files to import")
        f = Gtk.FileFilter(); f.set_name("Playlists (.m3u, .m3u8, .pls, .xspf)")
        for e in ("m3u", "m3u8", "pls", "xspf"):
            f.add_suffix(e)
        fs = Gio.ListStore(item_type=Gtk.FileFilter); fs.append(f); d.set_filters(fs)
        def done(dlg, res):
            try:
                files = dlg.open_multiple_finish(res)
            except GLib.Error:
                return
            self.import_playlist_files([p for p in (files.get_item(i).get_path() for i in range(files.get_n_items())) if p])
        d.open_multiple(self.win, None, done)

    def import_playlist_files(self, paths):
        if paths:
            self.core.import_playlists(paths, self._imported)

    def _imported(self, good, bad):
        """Say what came of an import: a line in Lately, and a window with the tracks that were not found, if any."""
        made = [m for m in good if m["pid"]]
        lines = []
        for m in good:
            n, got = m["total"], len(m["ids"])
            if not n:
                lines.append(f"{os.path.basename(m['path'])} is an empty playlist, so nothing was made from it.")
            elif not got:
                lines.append(f"{m['name']}: none of its {n} tracks were found in your library, so no playlist was made.")
            else:
                how = [f"{m['moved']} in another folder than the file says" if m["moved"] else "", f"{m['tags']} by artist and title" if m["tags"] else ""]
                how = " and ".join(h for h in how if h)
                lines.append(f"{m['name']}: " + (f"all {n} tracks found" if got == n and n > 1 else (f"{got} of {n} tracks found")) + (f" ({how})" if how else "") + ".")
        missing = [m for m in good if m["missing"]]
        head = (f"Imported {len(made)} playlist{'s' if len(made) != 1 else ''}. " if made else "") + " ".join(lines[:3]) + (f" And {len(lines) - 3} more." if len(lines) > 3 else "")
        if missing:
            head += " What was not found is listed in the window that just opened."
        self.core.notify(" ".join([head.strip()] + bad).strip(), "warn" if bad or missing else "ok", key="lists")
        if len(made) == 1 and not missing:
            self.nav("list", kind="playlist", id=made[0]["pid"])
        if missing:
            self._import_report(lines + bad, missing, made)

    def _import_report(self, lines, missing, made):
        w, box = self.dialog("Playlist import", 640)
        self._last_import = w
        box.append(label("Playlist import", css="h2"))
        box.append(label("\n".join(lines[:12]) + (f"\nand {len(lines) - 12} more playlists" if len(lines) > 12 else ""), wrap=True))
        text = "\n\n".join(m["name"] + "\n" + "\n".join("   " + x for x in m["missing"]) for m in missing)
        n = sum(len(m["missing"]) for m in missing)
        box.append(label(f"Not found ({n})", css="set-section"))
        shown = text if len(text) < 60_000 else text[:60_000] + "\n..."
        l = label(shown, css="small", wrap=True, selectable=True); l.set_xalign(0); l.set_valign(Gtk.Align.START)
        box.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=min(320, 60 + 20 * n), max_content_height=320, propagate_natural_height=True, child=l))
        out = sum(len(m["outside"]) for m in missing)
        box.append(label((f"{out} of them {'are' if out != 1 else 'is'} on this computer, but not in a folder Mewsic knows. Add that folder under Settings, Music library, then import the playlist again. " if out else "")
                         + "The others may have been deleted or renamed, or were never in your library.", css=("dim", "small"), wrap=True))
        row = Gtk.Box(spacing=8, halign=Gtk.Align.END)
        row.append(button("save", "Copy the list", tip="Copy the names of what was not found, to paste them somewhere", cb=lambda: (self.win.get_clipboard().set(text), self.core.notify("The list of tracks that were not found is on the clipboard.", "ok"))))
        if len(made) == 1:
            row.append(button("playlist", "Open the playlist", cb=lambda: (w.close(), self.nav("list", kind="playlist", id=made[0]["pid"]))))
        row.append(button(text="Close", css="go", cb=w.close))
        box.append(row); w.present()

    def export_m3u(self, tracks, name):
        d = Gtk.FileDialog(title="Save playlist file", initial_name=f"{name}.m3u8")
        def done(dlg, res):
            try:
                f = dlg.save_finish(res)
            except GLib.Error:
                return
            if f.get_path():
                self.core.export_m3u(tracks, f.get_path())
            else:
                self.core.notify("Mewsic cannot write to that place. Choose a folder on this computer.", "warn", line=True)
        d.save(self.win, None, done)

    def choose_folder(self, cb, title="Choose your music folder"):
        d = Gtk.FileDialog(title=title)
        def done(dlg, res):
            try:
                f = dlg.select_folder_finish(res)
            except GLib.Error:
                return
            cb(f.get_path())
        d.select_folder(self.win, None, done)

    def open_uri(self, uri):
        """A web page or a file, in the app the desktop uses for it."""
        if plat.WIN:
            try:
                return os.startfile(GLib.filename_from_uri(uri)[0] if uri.startswith("file:") else uri)
            except (OSError, GLib.Error) as e:
                return self.core.notify(f"That could not be opened: {uri} ({e})", "warn", line=True)
        def done(l, res):
            try:
                l.launch_finish(res)
            except GLib.Error as e:
                self.core.notify(f"That could not be opened: {uri}" + (f" ({e.message})" if e.message else ""), "warn", line=True)
        Gtk.UriLauncher(uri=uri).launch(self.win, None, done)

    def open_folder(self, path, reveal=False):
        """A folder in the file manager; reveal: the folder a file is in."""
        err = plat.open_path(path, reveal)
        if err:
            self.core.notify(f"That folder could not be opened: {path} ({err})", "warn", line=True)

    def open_text(self, name):
        """One of the texts that come with Mewsic."""
        for p in (os.path.join(config.ROOT, name), os.path.join(config.ROOT, name + ".txt"), os.path.join("/usr/share/doc", config.PACKAGE, name)):
            if os.path.isfile(p):
                return self.open_uri(GLib.filename_to_uri(p))
        self.core.notify(f"{name} was not found. It is also on {config.HOMEPAGE}", "warn", line=True)

    def add_library_folder(self, path):
        dirs = list(self.core.settings.get("library_dirs") or [])
        if path and path not in dirs:
            dirs.append(path)
            self.core.settings.set("library_dirs", dirs)
            self.core.rescan()

    def empty_state(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        box.append(CatWidget(150, lambda: self.theme))
        box.append(label("No music here yet", css="h1", xalign=0.5))
        box.append(label("Point Mewsic at the folder that holds your music. It only reads your files.", css="empty", xalign=0.5))
        b = button("folder", "Choose music folder", tip="Pick the folder that holds your music", css=("go", "pill"), cb=lambda: self.choose_folder(self.add_library_folder)); b.set_halign(Gtk.Align.CENTER)
        box.append(b)
        return box

    def _on_gain(self, _c, plan):
        """What leveling does to the song that plays is written in one place, in the sound button's list. It follows while that is open."""
        if self._gain_note is not None:
            self._gain_note.set_label((plan or {}).get("note") or "Nothing playing")

    def sound_popover(self, parent):
        """What the button with the bars opens: leveling, and the tone controls."""
        s = self.core.settings
        pop = kept_popover(self, "sound", parent)        # reused, never destroyed on close (see kept_popover)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); box.set_size_request(330, -1)
        box.append(label("Leveling", css="h2"))
        def group(key, options):
            row = Gtk.Box(spacing=4, homogeneous=True)
            btns = {}
            def pick(v):
                s.set(key, v)
                for k, b in btns.items():
                    mark_on(b, k == v)
            for v, text, tip in options:
                b = button(text=text, tip=tip, cb=lambda v=v: pick(v)); btns[v] = b
                mark_on(b, s.get(key) == v)
                row.append(b)
            return row
        box.append(group("leveling_mode", [("off", "Off", "Play every track at its original volume. Samples reach the sound system untouched."),
                                           ("track", "Track", "Every track at the same loudness. Best for shuffled listening."),
                                           ("album", "Album", "Albums matched to each other. Quiet movements stay quiet relative to loud ones in the same album."),
                                           ("auto", "Auto", "Album balance when an album plays in order, track by track otherwise.")]))
        box.append(label("Quiet passages", css=("dim", "small")))
        box.append(group("dynamics", [("natural", "Natural", "Leave the quiet-to-loud range of each recording as it is."),
                                      ("gentle", "Gentle lift", "Raise quiet passages a little (up to 8 dB) with slow, look-ahead gain riding. Handy for classical at low volume."),
                                      ("strong", "Strong lift", "Raise quiet passages more (up to 14 dB). Changes the feel of very dynamic recordings.")]))
        self._gain_note = label(css=("dim", "small", "two-lines"), wrap=True); self._gain_note.set_yalign(0); self._on_gain(None, self.core.player.current); box.append(self._gain_note)
        t = self.core.target()
        box.append(label(f"Target loudness: {t:.1f} LUFS" + (" (automatic)" if s.get("leveling_target") == "auto" else "") + ". Change it in Settings.", css=("dim", "small"), wrap=True))
        w, h = self.win.get_width(), self.win.get_height()
        side = h < 760 and w >= 800             # a low window: the tone controls stand beside the leveling, and nothing has to scroll
        both = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL if side else Gtk.Orientation.VERTICAL, spacing=16 if side else 8)
        tone_ = toneui.ToneBox(self); tone_.set_size_request(330, -1)
        for x in (box, Gtk.Separator(orientation=Gtk.Orientation.VERTICAL if side else Gtk.Orientation.HORIZONTAL), tone_):
            both.append(x)
        pop.set_child(widgets.tall(both, 693 if side else 330, max(300, h - 150))); open_popover(pop)

    # ------------------------------------------------------------ filled in by other modules
    def open_settings(self):
        """The button opens Settings, and closes it when it is open."""
        from .settingsui import SettingsWindow
        w, self._settings_win = getattr(self, "_settings_win", None), None
        if w is not None and w.get_visible():
            w.close()
            return
        self._settings_win = SettingsWindow(self)
        self._settings_win.present()

    def fetch_album_art(self, album):
        from .fetchui import ArtPicker
        ArtPicker(self, album=album)

    def fetch_artist_art(self, name):
        from .fetchui import ArtPicker
        ArtPicker(self, artist=name)

    def _not_started(self, text):
        """A restore is half in place and could not be undone (see backup.Unfinished). Mewsic says so and opens nothing: with
        the index missing it would make an empty one and read the whole collection anew, and the next start would then put
        the old one back over it."""
        print("not started:", text, flush=True)
        self._gone = True
        # Mewsic's own colours come from the settings, which are not opened either: GTK's dark look, so that this is not a
        # white window on a dark desktop
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
        w = self.win = Gtk.ApplicationWindow(application=self, title="Mewsic", default_width=600, resizable=False)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(24)
        said = Gtk.Label(label=text + "\n\nMewsic has not opened your library, so that nothing is written over what is there. Close this window and start Mewsic again: "
                         "it then tries once more to put the files back. If this message keeps coming back, something keeps Mewsic from writing in its data folder "
                         f"({config.DATA}): a full disk, a folder that may not be written to, or another program holding the files.\n\nYour music files are not involved.",
                         wrap=True, xalign=0, selectable=True, max_width_chars=72)
        b = Gtk.Button(label="Close", halign=Gtk.Align.END)
        b.connect("clicked", lambda *_: w.close())
        box.append(said); box.append(b); w.set_child(box)
        w.set_focus(b)                          # (not the text, which would show up selected from end to end)
        w.present()

    def screenshot(self, path, widget=None):
        w = widget or self.win
        pa = Gtk.WidgetPaintable.new(w); sn = Gtk.Snapshot()
        pa.snapshot(sn, w.get_width(), w.get_height())
        node = sn.to_node()
        if node is None:
            return False
        w.get_native().get_renderer().render_texture(node, None).save_to_png(path)
        return True


def main():
    app = App()
    def bye():
        """Asked to stop from outside (the installer restarting Mewsic, a logout): close properly, so the session is saved
        and the sound system gets its sample rate back."""
        app.shut()
        return False
    if not plat.WIN:
        for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
            GLib.unix_signal_add(GLib.PRIORITY_HIGH, sig, bye)
    plat.mark_running(); plat.app_identity(config.APP_ID)
    if plat.WIN:
        from . import onlyone
        onlyone.attach(lambda paths: GLib.idle_add(app.from_outside, paths))        # what later starts hand over, passed to the window's thread
    rc = app.run(sys.argv)
    if app.core is not None:
        scan = app.core.scanner.thread
        if scan is not None:
            scan.join(0.3)           # the few files being read just now
        if app.core.player.stuck or (scan is not None and scan.is_alive()):
            sys.stdout.flush(); sys.stderr.flush()
            os._exit(rc)             # everything is saved; only a sound system or a drive that no longer answers is still being waited for
    return rc
