"""Now Playing: big cover, what the sound path is doing, lyrics (with the current line lit when timed) and the visualizer."""
import os, threading, time, bisect, math
from collections import deque
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, GLib, Graphene
from . import lyrics as L, online, plat, player as P
from .widgets import watched, mark_on, set_heart, add_button, allow_add, named_choice, PairLayout, zpx, wrap_row, label, button, Cover, bind_album_cover_sized, unbind_cover, fmt_format, clear
from .viz import VizWidget, Shape, SCENES
from . import milkdrop as MD
from .milkmenu import MilkMenu
from .vizfav import FavControl

FAVS = "favs"       # the '♥ Favorites' choice in the scene list


class NowPlaying(Gtk.Box):
    def __init__(self, app):
        super().__init__(spacing=26)
        self.app = app
        self.s = app.core.settings
        self.track = None
        self.synced = None; self._still = 0
        self.line_widgets = []
        self.cur_line = -1
        self._lyr_token = 0
        self._full = False
        self.dev_rate = 0
        # left column
        self.col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER)
        # the column does not insist on its height: the cover takes the room the window leaves for it (see _room)
        self.left = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vscrollbar_policy=Gtk.PolicyType.EXTERNAL, child=self.col); self.left.set_margin_start(20)
        # the column with the cover takes up to 380 pixels, but never more than its share of a small window
        self.set_layout_manager(PairLayout(180, lambda: zpx(380, most=125) + 20, 0.45, 26, on_width=lambda _w: GLib.idle_add(self._room)))
        self.left.get_child().set_vscroll_policy(Gtk.ScrollablePolicy.NATURAL)
        self._cover_id = self._again_id = 0
        self.left.get_vadjustment().connect("changed", self._room)
        self.cover = Cover(340, "big", area=None); self.cover.least = 100; self.cover.set_margin_bottom(22); self.cover.set_margin_top(8)
        self.title = label("Nothing playing", css="np-title", wrap=True, xalign=0.5); self.title.set_justify(Gtk.Justification.CENTER); self.title.set_max_width_chars(24)
        # beside the name: the heart on one side, the way into a playlist on the other
        self.love = button("heart", css=("flat", "round", "heart"), cb=self._love, size=18); self.addb = add_button(lambda b: self.track and app.add_track_menu(b, self.track), size=18)
        self.name_row = Gtk.Box(spacing=6, halign=Gtk.Align.CENTER)
        for w in (self.love, self.title, self.addb):
            w.set_valign(Gtk.Align.CENTER); self.name_row.append(w)
        self.artist = button(text="", tip="Open this artist", css=("flat", "pill"), cb=self._go_artist); self.artist.add_css_class("np-artist"); self.artist.set_halign(Gtk.Align.CENTER)
        self.album = button(text="", tip="Open this album", css=("flat", "pill"), cb=lambda: self.track and self.track.get("album_id") and not self.track.get("outside") and app.nav("album", id=self.track["album_id"])); self.album.set_halign(Gtk.Align.CENTER)
        self.artist.set_can_shrink(True); self.album.set_can_shrink(True)
        self.chips = wrap_row(6, center=True); self.chips.set_margin_top(6)
        self.gain_note = label("", css=("dim", "small"), xalign=0.5, wrap=True); self.gain_note.set_justify(Gtk.Justification.CENTER)
        for w in (self.cover, self.name_row, self.artist, self.album, self.chips, self.gain_note):
            self.col.append(w)
        self.append(self.left)
        # right column
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, hexpand=True)
        self.tools = wrap_row(6, spread=True); tl, tr = wrap_row(6), wrap_row(6, end=True); self.tools.append(tl); self.tools.append(tr); self.tools.set_margin_top(4)
        self.b_lyr = button("lyrics", "Lyrics", tip="Show the lyrics", css="pill", cb=lambda: self.set_tab("lyrics"))
        self.b_viz = button("viz", "Visualizer", tip="Show the visualizer", css="pill", cb=lambda: self.set_tab("viz"))
        tl.append(self.b_lyr); tl.append(self.b_viz)
        self.milk = None            # the OpenGL view, made when MilkDrop is chosen
        self._milk_err = None
        self._menu = None
        self._menus = {}
        self._cap_timer = 0
        self.mc = MD.Control(app) if MD.available() else None
        if self.mc and self.mc.crashed:
            rel, n = self.mc.crashed
            if n >= 3:    # three starts in a row found MilkDrop had taken Mewsic down: leave it off until asked
                self._milk_err = "MilkDrop is switched off: Mewsic closed unexpectedly three times in a row while it was drawing.\nSettings, under Look, has a button to try it again."
            GLib.timeout_add(2500, lambda: app.core.notify(
                (f"Last time, Mewsic closed unexpectedly while MilkDrop was setting up '{os.path.splitext(os.path.basename(rel))[0] or rel}'. That preset is now left out." if n < 3 else
                 "MilkDrop has been switched off after three unexpected closes in a row. Settings, under Look, has a button to try it again."), "warn") and False)
        self.fc = FavControl(self)
        self._milk_fixed = None     # the preset the favorites list wants MilkDrop to show
        self.scenes = [(FAVS, "♥ Favorites")] + ([("milk", "MilkDrop")] if self.mc else []) + [(s[0], s[1]) for s in SCENES]
        self.scene_ids = [s[0] for s in self.scenes]
        self.scene = Gtk.DropDown.new_from_strings([s[1] for s in self.scenes])
        named_choice(self.scene, "Visualizer scene")
        self.scene.set_tooltip_text("Which visualization to show.\n♥ Favorites plays the ones you have hearted, of any kind.\nMilkDrop is the classic Winamp one, with its own Presets menu.\nThe others are drawn by Mewsic itself and need next to nothing.")
        self.viz = VizWidget(app)
        sid = app.core.settings.get("viz_scene")
        self.scene_id = sid if sid in self.scene_ids else self.viz.scene
        self.scene.set_selected(self.scene_ids.index(self.scene_id))
        self.scene.connect("notify::selected", lambda d, _p: self._set_scene(self.scene_ids[d.get_selected()]))
        self.b_heart = button("heart", tip="Add what is showing to your favorites", css=("flat", "round", "heart"), cb=self._heart)
        self.b_milk = button("sparkle", "Presets", tip="", css="pill", cb=self._milk_menu)
        if self.mc:
            self.mc.fav_listeners.append(lambda *_: self._favs_changed())
            self.mc.on_failed = self._milk_preset_failed
        self.b_full = button("fullscreen", tip="Fullscreen visualizer (F11). Escape leaves it, Left and Right change the scene, F hearts what is showing.\nWith MilkDrop or Favorites: Up and Down step through the list, R picks a random one, M opens the menu.", css="round", cb=lambda: self.set_fullscreen(True))
        self.b_find = button("search", "Look up online", tip="Search LRCLIB, a free lyrics database, for this track. Sends the artist, title, album and length.", css="pill", cb=lambda: self._load_lyrics(force_online=True))
        for w in (self.scene, self.b_heart, self.b_milk, self.b_full, self.b_find):
            w.set_valign(Gtk.Align.CENTER); tr.append(w)
        right.append(self.tools)
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=160, vexpand=True)
        self.lyr_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); self.lyr_box.set_margin_top(30); self.lyr_box.set_margin_bottom(200); self.lyr_box.set_margin_end(20)
        g = Gtk.GestureClick(); g.connect("released", self._line_clicked); self.lyr_box.add_controller(g)
        self.lyr_scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.lyr_box)
        self.stack.add_named(self.lyr_scroll, "lyrics")
        self.vstack = Gtk.Stack(hexpand=True, vexpand=True)
        self.vstack.add_named(self.viz, "cairo")
        self.milk_msg = label(self._milk_err or "", css="empty", wrap=True, xalign=0.5); self.milk_msg.set_justify(Gtk.Justification.CENTER); self.milk_msg.set_valign(Gtk.Align.CENTER)
        self.milk_msg.set_margin_start(40); self.milk_msg.set_margin_end(40)
        self.vstack.add_named(self.milk_msg, "msg")
        ov = Gtk.Overlay(child=self.vstack, hexpand=True, vexpand=True)
        self.cap = label("", css="viz-caption"); self.cap.set_halign(Gtk.Align.START); self.cap.set_valign(Gtk.Align.END)
        self.cap.set_margin_start(18); self.cap.set_margin_bottom(14); self.cap.set_margin_end(18); self.cap.set_can_target(False); self.cap.set_visible(False)
        ov.add_overlay(self.cap)
        frame = Gtk.Box(); frame.add_css_class("viz-frame"); frame.set_overflow(Gtk.Overflow.HIDDEN); frame.append(ov)
        # the picture keeps a shape between a square and a wide screen's, in the middle of whatever room the window leaves it
        room = Gtk.Box(hexpand=True, vexpand=True); room.add_css_class("viz-room"); room.set_layout_manager(Shape()); room.append(frame)
        room.set_margin_end(10); room.set_margin_bottom(4)
        self.viz_frame = frame; self.viz_room = room; self.viz_over = ov
        if self.mc:
            self.mc.listeners.append(lambda rel: (self.scene_id == "milk" and self._caption(self.mc.name(rel), 3.5), self._heart_sync()))
        self.stack.add_named(room, "viz")
        right.append(self.stack)
        self.lyr_src = label("", css=("dim", "small")); self.lyr_src.set_margin_bottom(4); right.append(self.lyr_src)
        self.append(right)
        g = Gtk.GestureClick(); g.connect("pressed", lambda g, n, x, y: n == 2 and self.set_fullscreen(not self._full)); self.viz_over.add_controller(g)
        self.tab = "lyrics"
        self._sync_tools()
        self._timer = 0          # follows timed lyrics; runs only while this page is the one on screen
        self.connect("map", lambda *_: self.wake())       # (it stops when the page is not on screen: see _tick)

    # ---- page plumbing
    COVER, COVER_LEAST = 340, 150

    def _room(self, *_):
        """The column's height or width, or what it holds, changed: the cover takes the room that is left."""
        height, width = int(self.left.get_vadjustment().get_page_size()), self.left.get_width()
        if self.left.get_visible() and height > 1 and width > 1:
            (self.col.add_css_class if width < zpx(330) else self.col.remove_css_class)("narrow")        # smaller letters for the names
            rest = self.col.measure(Gtk.Orientation.VERTICAL, width)[1] - self.cover.size
            size = max(self.COVER_LEAST, min(zpx(self.COVER, most=125), height - rest, width - 40))
            if abs(size - self.cover.size) > 1 and not self._cover_id:
                self._cover_id = GLib.idle_add(self._fit_cover, size, priority=GLib.PRIORITY_DEFAULT)
        return False

    def _fit_cover(self, size):
        """At once, by stretching the picture that is there. It is read again at the new size when that has rested, once."""
        self._cover_id = 0
        self.cover.resize(size)
        if self._again_id:
            GLib.source_remove(self._again_id)
        def again():
            self._again_id = 0
            self.cover_again(keep=True)
            return False
        self._again_id = GLib.timeout_add(300, again)
        return False

    def cover_again(self, keep=False):
        """The big cover's place changed size: read the picture again at exactly that size."""
        a = self.app.album_row(self.track.get("album_id")) if self.track else None
        if a and (getattr(self, "_visible", False) or self._full):
            bind_album_cover_sized(self.cover, self.app.art, a, keep=keep)

    def show(self, tab=None, **_):
        if tab:
            self.set_tab(tab)
        self._visible = True
        self.wake()
        self.set_track(self.app.core.current(), force=True)
        if self.tab == "viz":
            self._viz_on()

    def wake(self):
        """The clock that follows timed lyrics: it runs only while there are lines to follow (see _tick)."""
        self._still = 0
        if not self._timer and getattr(self, "_visible", False):
            self._timer = GLib.timeout_add(180, self._tick)

    def hidden(self):
        self._visible = False
        if self._timer:
            GLib.source_remove(self._timer); self._timer = 0
        if not self._full:
            self._viz_off()

    def stop(self):
        self._viz_off(drop=True)

    def mark(self):
        pass

    def set_tab(self, tab):
        self.tab = tab
        self.stack.set_visible_child_name(tab)
        self.wake()
        if tab == "viz" and getattr(self, "_visible", False):
            self._viz_on()
        else:
            self._viz_off()
        self._sync_tools()

    def _sync_tools(self):
        for b, on in ((self.b_lyr, self.tab == "lyrics"), (self.b_viz, self.tab == "viz")):
            mark_on(b, on)
        self.scene.set_visible(self.tab == "viz"); self.b_full.set_visible(self.tab == "viz")
        favs = self.scene_id == FAVS
        self.b_milk.set_visible(self.tab == "viz" and (favs or (self.scene_id == "milk" and self._milk_err is None)))
        self.b_milk.get_child().get_last_child().set_label("List" if favs else "Presets")
        self.b_milk.get_child().get_first_child().set_from_icon_name("mew-playlist-symbolic" if favs else "mew-sparkle-symbolic")
        self.b_milk.set_tooltip_text("Your favorite visualizers: pick one (it shows at once), take some out, and choose whether it changes every song or every album" if favs else
                                     "MilkDrop menu: search the presets, pick one (it shows at once), keep favorites, and choose whether it changes every song or every album")
        self._heart_sync()
        self.b_find.set_visible(self.tab == "lyrics" and self.track is not None)
        self.lyr_src.set_visible(self.tab == "lyrics")

    def _go_artist(self):
        if self.track:
            a = self.app.album_row(self.track.get("album_id"))
            self.app.nav("artist", name=(a or {}).get("artist") or self.track.get("artist"))

    # ---- which visualizer runs
    def viz_wanted(self):
        return self._viz_live()

    def _viz_live(self):
        return self.tab == "viz" and (getattr(self, "_visible", False) or self._full)

    def _viz_running(self):
        return self.viz.running or (self.milk is not None and self.milk.running)

    # ---- for the performance log and the governor (plain values, no drawing)
    def viz_live(self):
        """A visualizer is drawing frames right now."""
        return bool((getattr(self, "_visible", False) or self._full) and self._viz_running())

    def viz_name(self):
        return "milk" if (self.milk is not None and self.milk.running) else str(getattr(self, "scene_id", "scene"))

    def viz_rates(self):
        """(frames a second drawn, frames a second that were due, screen refreshes a second seen), over the last two seconds.
        Due allows for the screen: a frame is drawn on a refresh, so 60 a second on a 144 Hz screen comes out as every third one, 48.
        (0, 0, 0) while there is not enough to go on."""
        v = self.milk if (self.milk is not None and self.milk.running) else self.viz
        now = time.monotonic()
        hist = getattr(self, "_rates", None)
        if hist is None or hist[0] is not v:
            hist = self._rates = (v, deque())
        q = hist[1]
        q.append((now, v.drawn, v.ticks, v.asked))
        while len(q) > 2 and now - q[1][0] >= 2.0:
            q.popleft()
        t0, d0, k0, _a0 = q[0]
        span = now - t0
        if span < 1.5 or v.asked <= 0 or any(e[3] != v.asked for e in q):      # too short yet, or the target changed inside the two seconds
            return 0.0, 0.0, 0.0
        wanted = float(v.asked)
        hz = self._refresh_hz()
        if hz > 0:
            wanted = hz / max(1, math.ceil((1.0 / wanted - 0.002) * hz - 1e-6))
        return (v.drawn - d0) / span, wanted, (v.ticks - k0) / span

    def _refresh_hz(self):
        try:
            mon = self.get_display().get_monitor_at_surface(self.get_native().get_surface())
            return mon.get_refresh_rate() / 1000.0
        except Exception:
            return 0.0

    def milk_usable(self):
        return self.mc is not None and self._milk_err is None

    def _shown(self):
        """What is on screen (or would be): ('milk', preset file) or ('scene', scene id)."""
        if self.scene_id == FAVS:
            cur = self.fc.current()
            return tuple(cur.split(":", 1)) if cur else ("scene", "")
        if self.scene_id == "milk":
            return ("milk", self.mc.current() if self.milk_usable() else "")
        return ("scene", self.scene_id)

    def _shown_name(self):
        kind, ident = self._shown()
        if not ident:
            return ""
        return self.mc.name(ident) if kind == "milk" else next((x[1] for x in self.scenes if x[0] == ident), ident)

    def _viz_on(self):
        self.app.viz_wakes()
        if self.scene_id == FAVS:
            if not self.fc.entries():        # nothing hearted (any more): fall back to an ordinary scene
                return self.scene.set_selected(self.scene_ids.index(self.viz.scene))
            return self.fc.ensure(self.track)        # picks one, or brings back the one that was showing; fav_show does the rest
        if self.scene_id == "milk" and self.mc:
            self.viz.stop()
            self._milk_on()
        else:
            self._milk_off(drop=True)
            self.vstack.set_visible_child_name("cairo")
            self.viz.start()

    def _viz_off(self, drop=False):
        self.viz.stop()
        self._milk_off(drop)

    def _set_scene(self, sid):
        if sid == self.scene_id:
            return
        if sid == FAVS and not self.fc.entries():
            self.app.core.notify("No favorites yet. Click the heart beside this list while something you like is showing, then choose ♥ Favorites.", "info", line=True)
            return self.scene.set_selected(self.scene_ids.index(self.scene_id))
        self.scene_id = sid
        self.cap.set_visible(False)
        self.s.set("viz_scene", sid, save=False)
        if sid not in (FAVS, "milk"):
            self.viz.set_scene(sid)
        if self._viz_live():
            self._viz_on()
        self._sync_tools()

    def _step_scene(self, d):
        i = self.scene_ids.index(self.scene_id)
        for _ in range(len(self.scene_ids)):
            i = (i + d) % len(self.scene_ids)
            if self.scene_ids[i] != FAVS or self.fc.entries():
                break
        sid = self.scene_ids[i]
        self.scene.set_selected(i)      # the dropdown's handler does the switch
        if sid not in (FAVS, "milk"):
            self._caption(next(x[1] for x in self.scenes if x[0] == sid), 2.5)

    # ---- favorites of either kind
    def fav_show(self, key, smooth=True):
        """Put one favorite on screen. Called by the favorites control whenever it picks one."""
        kind, ident = key.split(":", 1)
        if self.scene_id == FAVS and self._viz_live():
            if kind == "milk" and self.milk_usable():
                self.viz.stop()
                self._milk_fixed = ident
                self._milk_on(smooth)
            else:
                self._milk_off()                 # kept ready for the next MilkDrop favorite
                self.viz.set_scene(ident)
                self.vstack.set_visible_child_name("cairo")
                self.viz.start()
            self._caption(self.fc.name(key), 3.5)
        self._heart_sync()

    def _is_fav(self, kind, ident):
        if not ident:
            return False
        return self.mc.is_fav(ident) if kind == "milk" and self.mc else ident in (self.s.get("viz_favs") or [])

    def toggle_fav(self, kind=None, ident=None):
        """Heart or un-heart a visualizer of either kind (by default the one showing). True if it is now a favorite."""
        if kind is None:
            kind, ident = self._shown()
        if not ident:
            return False
        if kind == "milk":
            return bool(self.mc) and self.mc.toggle_fav(ident)       # its listener calls _favs_changed
        f = list(self.s.get("viz_favs") or [])
        on = ident not in f
        (f.append if on else f.remove)(ident)
        self.s.set("viz_favs", f)
        self._favs_changed()
        return on

    def _favs_changed(self):
        """The favorites list changed. If the one showing from it was just taken out, move on, or leave Favorites when none are left."""
        if self.scene_id == FAVS and not self.fc.current():
            if self.fc.entries():
                self.fc.random(smooth=False)
            else:
                if self.menu_open():
                    self._menu.pop.popdown()
                showing = "milk" if self.vstack.get_visible_child_name() == "milk" and self.mc else self.viz.scene
                self.scene.set_selected(self.scene_ids.index(showing))
                self.app.core.notify("That was the last favorite, so the list went back to an ordinary choice.", "info")
        self._heart_sync()

    def _heart(self):
        kind, ident = self._shown()
        name = self._shown_name()
        if not ident:
            return
        on = self.toggle_fav(kind, ident)
        self.app.core.notify(("Added to your favorites: " if on else "Taken out of your favorites: ") + name +
                             (". Choose ♥ Favorites at the top of the list to play only those." if on and self.scene_id != FAVS else ""), "ok")

    def _heart_sync(self):
        self.b_heart.set_visible(self.tab == "viz")
        if self.tab != "viz":
            return
        kind, ident = self._shown()
        name = self._shown_name()
        on = self._is_fav(kind, ident)
        self.b_heart.set_sensitive(bool(ident))
        mark_on(self.b_heart, on)
        if not ident:
            return self.b_heart.set_tooltip_text("Nothing is showing yet")
        if kind == "milk":
            e = self.mc.lib.by_rel.get(ident)
            what = "MilkDrop preset" + (" · " + e[1] + (" · " + e[2] if e[2] else "") if e else "")
        else:
            what = "Built-in scene"
        self.b_heart.set_tooltip_text(f"{name}\n{what}\n\n" + ("In your favorites. Click to take it out." if on else "Click to add it to your favorites.") +
                                      "\n♥ Favorites at the top of the list plays the ones you keep. F does this when fullscreen.")

    def _milk_preset_failed(self, rel):
        """A MilkDrop preset would not load. While Favorites is choosing, the replacement must come from the favorites too."""
        if self.scene_id != FAVS:
            return False
        self._favs_changed()
        return True

    def _caption(self, text, seconds=6.0):
        if self.vstack.get_visible_child_name() != "milk":
            self.cap.set_visible(False)
            return self.viz.show_caption(text, seconds)
        if self._cap_timer:
            GLib.source_remove(self._cap_timer)
        self.cap.set_label(text); self.cap.set_visible(bool(text))
        def hide():
            self._cap_timer = 0; self.cap.set_visible(False)
            return False
        self._cap_timer = GLib.timeout_add(int(seconds * 1000), hide)

    # ---- MilkDrop
    def _milk_on(self, smooth=False):
        fixed = self._milk_fixed if self.scene_id == FAVS else None     # Favorites names the preset; otherwise MilkDrop chooses
        if self.milk is None and self._milk_err is None:
            self._milk_make(False)
        elif self.milk is not None and fixed:
            self.mc.set(fixed, smooth)                   # ignored by the view when that one is already showing
        if self.milk is not None:
            self.vstack.set_visible_child_name("milk")
            self.milk.start()
            if not fixed:
                self.mc.on_track(self.track, live=True)  # catch up if the song or album changed while it was out of sight
        else:
            self.vstack.set_visible_child_name("msg")

    def _milk_make(self, gles):
        v = MD.MilkView(self.app, self.mc, gles, on_fail=self._milk_fail)
        self.vstack.add_named(v, "milk")
        self.milk = self.mc.view = v
        self.mc.ensure(self.track, self._milk_fixed if self.scene_id == FAVS else None)

    def _milk_off(self, drop=False):
        if self.milk is None:
            return
        self.milk.stop()
        if drop:
            self.vstack.remove(self.milk)
            self.milk = self.mc.view = None

    def _milk_fail(self, why, gles):
        """The graphics side said no. Try the OpenGL ES build once, then explain."""
        self._milk_off(drop=True)
        if not gles and os.path.isfile(os.path.join(MD.LIBDIR, "libprojectM-4-gles.so")):
            self._milk_why = why
            self._milk_make(True)
            if self.scene_id in ("milk", FAVS) and self._viz_live():
                self._milk_on()
            return
        first = getattr(self, "_milk_why", None)
        why = why if not first else f"With desktop OpenGL: {first}\nWith OpenGL ES: {why}"
        short = why.replace("\n", "; ")
        if plat.WIN:
            short = "the driver of the graphics chip does not offer OpenGL 3.3 here."
            why = ("It needs OpenGL 3.3 from the driver of the graphics chip, and Windows did not offer that here.\nA current driver from the chip's "
                   f"maker usually helps. Remote desktop sessions and virtual machines often have none.\n(Windows said: {why})")
        self._milk_err = why
        self.milk_msg.set_label("MilkDrop could not start on this graphics setup.\n" + why + "\n\nEvery other scene still works: pick one from the list above.")
        self.vstack.set_visible_child_name("msg")
        self._sync_tools()
        self.app.core.notify("MilkDrop could not start: " + short, "warn", line=True)
        if self.scene_id == FAVS:            # the MilkDrop favorites cannot be shown: carry on with the built-in ones, if any
            self._favs_changed()

    def milk_retry(self):
        """Settings button: forget earlier trouble and let MilkDrop start again."""
        if not self.mc:
            return
        self.app.core.settings.set("milk_crashes", 0)
        self._milk_err = None; self._milk_why = None
        self._sync_tools()
        if self.scene_id in ("milk", FAVS) and self._viz_live():
            self._viz_on()

    def _milk_menu(self):
        favs = self.scene_id == FAVS
        ctl = self.fc if favs else self.mc
        if not ctl or self.menu_open():
            return
        view = lambda: self.milk if self.vstack.get_visible_child_name() == "milk" else None
        at = (300, max(60, self.viz_frame.get_height() - 30)) if self._full else None
        key = (favs, self._full)                     # one menu for each place it opens from, built once and reused
        m = self._menus.get(key)
        if m is None:
            m = self._menus[key] = MilkMenu(self.app, ctl, self.viz_frame if self._full else self.b_milk, view, at=at, favs=favs)
            m.pop.connect("closed", lambda *_: self.b_milk.set_has_tooltip(True))
        else:
            m.open(at)
        self._menu = m
        # the button's own tooltip would otherwise pop up over the top of the open menu while the pointer rests on the button
        self.b_milk.set_has_tooltip(False)

    def menu_open(self):
        return self._menu is not None and self._menu.pop.get_visible()

    # ---- fullscreen visualizer
    def is_fullscreen(self):
        return self._full

    def set_fullscreen(self, on):
        if on == self._full:
            return
        self._full = on
        app = self.app
        for w in (app.side, app.bar, self.left, self.tools, self.lyr_src):
            w.set_visible(not on)
        self.viz.fullscreen = on
        for w in (self.viz_frame, self.viz_room):
            (w.add_css_class if on else w.remove_css_class)("full")
        self.get_layout_manager().gap = 0 if on else 26
        for m in ("set_margin_end", "set_margin_bottom"):
            getattr(self.viz_room, m)(0 if on else (10 if m == "set_margin_end" else 4))
        (app.stack.remove_css_class if on else app.stack.add_css_class)("content")
        (app.room.add_css_class if on else app.room.remove_css_class)("full")
        if on:
            app.say.hide(); self.set_tab("viz"); self._viz_on(); app.win.fullscreen()
            t = self.track
            if t:
                self._caption(f"{t.get('title', '')}  ·  {t.get('artist', '')}")
        else:
            app.win.unfullscreen(); self._sync_tools()

    def key(self, keyval):
        """Keys while fullscreen. Returns True if used."""
        if keyval in (Gdk.KEY_Right, Gdk.KEY_n, Gdk.KEY_N):
            self._step_scene(1)
        elif keyval in (Gdk.KEY_Left, Gdk.KEY_p, Gdk.KEY_P):
            self._step_scene(-1)
        elif keyval in (Gdk.KEY_f, Gdk.KEY_F):
            name = self._shown_name()
            if name:
                on = self.toggle_fav()
                self._caption(("Added to favorites: " if on else "Taken out of favorites: ") + name, 3.0)
        elif keyval in (Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_r, Gdk.KEY_R, Gdk.KEY_m, Gdk.KEY_M) and (self.scene_id == FAVS or (self.scene_id == "milk" and self.milk_usable())):
            ctl = self.fc if self.scene_id == FAVS else self.mc      # picked by hand: shown at once, no slow blend
            if keyval == Gdk.KEY_Down:
                ctl.step(1, False)
            elif keyval == Gdk.KEY_Up:
                ctl.step(-1, False)
            elif keyval in (Gdk.KEY_r, Gdk.KEY_R):
                ctl.random(False)
            else:
                self._milk_menu()
        else:
            return False
        return True

    # ---- track info
    def set_state(self, st):
        self.wake()
        if st == "playing" and self._viz_live():
            self.app.viz_wakes()
        if st == "playing":          # a visualizer that slowed down while nothing played picks up at once
            self.viz.wake()
            if self.milk is not None:
                self.milk.wake()

    def _live(self):
        """The track shown, as the queue has it: the queue reads a track from the index again before it plays (with repeat on also the
        one that is playing), so the copy this page got when it started can be behind on its heart."""
        it, t = self.app.core.current(), self.track
        return it["t"] if it and t and it["t"]["id"] == t["id"] else t

    def _love(self):
        t = self._live()
        if t:
            self.app.core.set_loved("track", t["id"], not t.get("loved"))

    def sync_heart(self):
        """The two buttons beside the track's name."""
        t = self._live()
        self.love.set_visible(bool(t)); self.addb.set_visible(bool(t))
        self.love.set_sensitive(bool(t) and not t.get("outside")); set_heart(self.love, bool(t and t.get("loved")))
        allow_add(self.addb, t)

    def set_gain(self, plan):
        self.gain_note.set_label((plan or {}).get("note") or "")

    def set_track(self, it, force=False):
        t = it["t"] if it else None
        same = t and self.track and t["id"] == self.track["id"]
        self.track = t
        if t and self.scene_id == FAVS:
            self.fc.on_track(t, live=self._viz_running())
        elif t and self.mc:
            self.mc.on_track(t, live=self.milk is not None and self.milk.running)
        if not getattr(self, "_visible", False) and not self._full:
            return
        if same and not force:
            return
        self.sync_heart()
        if not t:
            self.title.set_label("Nothing playing"); self.artist.set_label(""); self.album.set_label("")
            unbind_cover(self.cover); self.cover.set_texture(self.app.art.placeholder("mewsic")); clear(self.chips); self._show_message("Play something and its lyrics show up here."); self._sync_tools()
            return
        self.title.set_label(t.get("title") or ""); self.artist.set_label(t.get("artist") or ""); self.album.set_label(t.get("album") or "")
        self.album.set_visible(bool(t.get("album")))
        a = self.app.album_row(t.get("album_id"))
        if a:
            # the wall copy at once, then the cover read from the original at exactly the size it has on this screen
            bind_album_cover_sized(self.cover, self.app.art, a)
        else:
            unbind_cover(self.cover); self.cover.set_texture(self.app.art.placeholder(t.get("title") or "?"))
        self.set_gain(self.app.core.player.current)
        self._chips(t)
        if self._full and not same:
            self._caption(f"{t.get('title', '')}  ·  {t.get('artist', '')}")
        self._load_lyrics()
        self._sync_tools()
        threading.Thread(target=self._probe_output, args=(t["id"],), daemon=True).start()

    def _chips(self, t):
        clear(self.chips)
        c = label(fmt_format(t), css=("chip", "plain")); c.set_tooltip_text("Format of the file being played"); self.chips.append(c)
        p = self.app.core.player
        s = self.app.core.settings
        rate = t.get("samplerate") or 0
        card = "this output" if plat.WIN else "the sound card"
        converted = False       # the sample rate is changed on the way out, by Mewsic's resampler or by the sound system
        if p.exclusive and self.dev_rate and rate:
            converted = self.dev_rate != rate
            text = f"Exclusive output at {self.dev_rate / 1000:g} kHz"
            tip = (f"Mewsic has {card} to itself and plays the track at its own sample rate: nothing is converted. Other apps are silent while it plays." if not converted else
                   f"Mewsic has {card} to itself. The device does not take {rate / 1000:g} kHz, so Mewsic converts to {self.dev_rate / 1000:g} kHz with its best resampler. Other apps are silent while it plays.")
        elif p.exclusive:
            text, tip = "Exclusive output", "Mewsic has the sound card to itself. Other apps are silent while it plays."
        elif self.dev_rate and rate:
            if self.dev_rate == rate:
                text, tip = f"Sound system at {rate / 1000:g} kHz", "The sound system runs at this track's own sample rate: no resampling."
            else:
                converted = True
                text, tip = f"Resampled to {self.dev_rate / 1000:g} kHz", f"The track is {rate / 1000:g} kHz, the sound system is running at {self.dev_rate / 1000:g} kHz, so it converts.\n" + ("Windows runs each output at one rate: Sound settings, the output's properties, Advanced." if plat.WIN else "Turn on 'Follow each track's sample rate' in Settings to avoid that.")
        else:
            text, tip = "", ""
        if text:
            c = label(text, css=("chip", "plain" if "Resampled" in text else "")); c.set_tooltip_text(tip); self.chips.append(c)
        if p.eq is not None:
            c = label("Tone controls on", css=("chip", "")); c.set_tooltip_text("The equalizer changes the balance of lows and highs. Its switch is in the list at the level button, and in Settings."); self.chips.append(c)
        level = s.get("leveling_mode") == "off" and p.volume >= 0.999 and p.eq is None      # Mewsic leaves the level alone
        exact = level and not converted
        c = label("Untouched samples" if exact else "Level untouched" if level else ("Leveled" if s.get("leveling_mode") != "off" else "Volume below 100%" if p.volume < 0.999 else "Not leveled"), css=("chip", "alt" if exact else "plain"))
        c.set_tooltip_text("Leveling is off and volume is at 100%: Mewsic passes the decoded samples on bit for bit." if exact else
                           "Leveling is off and volume is at 100%: Mewsic does not change the level. The samples that reach the sound card are still not the file's own, "
                           "because the sample rate is converted on the way (the chip beside this one says to what)." if level else
                           "Mewsic is changing the level, so samples are no longer bit-identical. The math is done in floating point, so nothing audible is lost.")
        self._chip_state = (level, converted, s.get("leveling_mode") != "off", p.eq is not None)
        self.chips.append(c)

    def refresh_chips(self, probe=False):
        """The chips say what happens to the sound right now, so they follow the volume, leveling and the output as well as the
        track. probe: the output itself changed, so the rate it runs at is asked for again."""
        if not self.track or not (getattr(self, "_visible", False) or self._full):
            return                  # set_track draws them when the page is opened
        if probe:
            self.dev_rate = 0
            threading.Thread(target=self._probe_output, args=(self.track["id"],), daemon=True).start()
        p, s = self.app.core.player, self.app.core.settings
        was = getattr(self, "_chip_state", None)
        if probe or was is None or (was[0], was[2], was[3]) != (s.get("leveling_mode") == "off" and p.volume >= 0.999 and p.eq is None, s.get("leveling_mode") != "off", p.eq is not None):
            self._chips(self.track)

    def _probe_output(self, tid):
        time.sleep(1.5)
        try:
            p = self.app.core.player
            rate = (p.sink_rate() if plat.WIN or p.exclusive else           # exclusive: what the sound card itself is being fed
                    P.device_rate(self.app.core.settings.get("output_device") if self.app.core.settings.get("output_mode") == "device" else None))
        except Exception:
            rate = 0
        def upd():
            if self.track and self.track["id"] == tid and rate != self.dev_rate:
                self.dev_rate = rate; self._chips(self.track)
            return False
        GLib.idle_add(upd)

    # ---- lyrics
    def _show_message(self, text):
        clear(self.lyr_box); self.line_widgets = []; self.synced = None
        l = label(text, css=("lyrics", "plain"), wrap=True); l.set_margin_top(60); l.set_xalign(0.5); l.set_justify(Gtk.Justification.CENTER)
        self.lyr_box.append(l)
        self.lyr_src.set_label("")

    def _show_lyrics(self, text, where):
        clear(self.lyr_box); self.line_widgets = []; self.cur_line = -1
        self.synced = L.parse_lrc(text)
        self.sync_times = [x[0] for x in self.synced] if self.synced else []
        self.wake()
        if self.synced:
            for _t, line in self.synced:
                l = label(line or "♪", css="lyric-line", wrap=True); l.set_xalign(0.0); l.set_cursor_from_name("pointer")
                self.lyr_box.append(l); self.line_widgets.append(l)
        else:
            l = label(L.plain_text(text), css=("lyrics", "plain"), wrap=True, selectable=True); l.set_xalign(0.0)
            self.lyr_box.append(l)
        self.lyr_src.set_label(f"Lyrics from {where}" + (" · timed: the current line lights up, a click on a line goes there" if self.synced else ""))
        self.lyr_scroll.get_vadjustment().set_value(0)

    def _load_lyrics(self, force_online=False):
        t = self.track
        if not t:
            return
        self._lyr_token += 1
        token = self._lyr_token
        auto = self.app.core.settings.get("lyrics_auto")
        if force_online:
            self._show_message("Looking for lyrics...")
        def work():
            text, where = (None, None) if force_online else L.local(t)
            err = None
            if text is None and (auto or force_online):
                try:
                    r = online.lrclib(t.get("artist") or "", t.get("title") or "", t.get("album") or "", t.get("duration") or 0)
                    if r and (r["synced"] or r["plain"]):
                        text, where = (r["synced"] or r["plain"]), "LRCLIB (saved for next time)"
                        L.save(t, text)
                    elif r and r.get("instrumental"):
                        text, where = "", "LRCLIB, which lists this track as instrumental"; L.save(t, "")
                    else:
                        text, where = "", "nowhere: LRCLIB has none for this track"; L.save(t, "")
                except Exception as e:
                    err = str(e)
            def done():
                if token != self._lyr_token:
                    return False
                if err:
                    self._show_message("Could not reach the lyrics service.\n" + err)
                elif text is None:
                    self._show_message("No lyrics came with this track.\n\nUse 'Look up online' above to search for them,\nor turn on automatic lyrics lookup in Settings.")
                elif text == "":
                    self._show_message("No lyrics found for this track." if "instrumental" not in (where or "") else "This one is instrumental.")
                    self.lyr_src.set_label(f"Checked {where}" if where else "")
                else:
                    self._show_lyrics(text, where)
                return False
            GLib.idle_add(done)
        threading.Thread(target=work, daemon=True).start()

    def _line_clicked(self, _g, _n, x, y):
        """A click on a timed line plays from there."""
        w = self.lyr_box.pick(x, y, Gtk.PickFlags.DEFAULT) if self.synced else None
        while w is not None and w not in self.line_widgets:
            w = w.get_parent() if w is not self.lyr_box else None
        if w is not None and self.app.core.player.state in ("playing", "paused"):
            self.app.core.player.seek(self.sync_times[self.line_widgets.index(w)])
            self._peek = 5                   # look again a few times, also while paused

    def _tick(self):
        if not self.synced or self.tab != "lyrics" or not getattr(self, "_visible", False) or not watched(self):
            self._timer = 0                  # wake() starts it again
            return False
        peek = getattr(self, "_peek", 0)
        if peek:
            self._peek = peek - 1
        elif self.app.core.player.state != "playing" and getattr(self, "_scroll_to", None) is None:
            if self._still < 3:
                self._still += 1             # (a jump while paused arrives a moment later)
            else:                            # paused or stopped and already in place: nothing can change
                self._timer = 0
                return False
        else:
            self._still = 0
        pos = self.app.core.player.position() + 0.15
        i = bisect.bisect_right(self.sync_times, pos) - 1
        if i != self.cur_line:
            for w in self.line_widgets[max(0, i):] if i < self.cur_line else ():
                w.remove_css_class("past")   # gone back: those lines are still to come
            for n, wdg in ((self.cur_line, None), (i, "now")):
                if 0 <= n < len(self.line_widgets):
                    w = self.line_widgets[n]
                    w.remove_css_class("now"); w.remove_css_class("past")
                    if wdg or n < i:
                        w.add_css_class("now" if wdg else "past")
            self.cur_line = i
            if 0 <= i < len(self.line_widgets):
                w = self.line_widgets[i]
                ok, pt = w.compute_point(self.lyr_box, Graphene.Point().init(0, 0))
                if ok:
                    adj = self.lyr_scroll.get_vadjustment()
                    self._scroll_to = max(0, pt.y - adj.get_page_size() * 0.38)
        target = getattr(self, "_scroll_to", None)
        if target is not None:
            adj = self.lyr_scroll.get_vadjustment()
            v = adj.get_value()
            target = min(target, max(0, adj.get_upper() - adj.get_page_size()))      # the last lines: there is no more to scroll
            if abs(target - v) < 2:
                self._scroll_to = None
            else:
                adj.set_value(v + (target - v) * 0.35)
        return True
