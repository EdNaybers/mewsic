"""The visualizer menu: search, pick one (it shows at once and the menu closes), mark favorites, and choose whether it changes
by itself. One menu serves both MilkDrop's presets and the mixed list behind '♥ Favorites' (favs=True)."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
from . import milkdrop as MD
from .widgets import mark_on, named, named_choice, label, button, icon, open_popover

CHANGE = [("never", "Never"), ("track", "Every song"), ("album", "Every album")]


class MilkMenu:
    """Built once for each place it opens from and then reused: open() refreshes it and shows it. It is never destroyed when it
    closes, because GTK 4.14 can crash if a popover is torn down right after the pointer was on it (see widgets.kept_popover)."""
    def __init__(self, app, control, parent, view_fn, at=None, favs=False):
        self.app, self.c, self.view_fn, self.favs = app, control, view_fn, favs
        self.s = app.core.settings
        self.rows = {}
        self.shown = []
        self._timer = 0
        self._quiet = False
        lib = control.lib; lib.load()
        pop = self.pop = Gtk.Popover(); pop.add_css_class("mew-pop"); pop.set_parent(parent); pop.set_has_arrow(at is None)
        if at is not None:
            pop.set_position(Gtk.PositionType.TOP)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); box.set_size_request(560, -1)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(8)

        top = Gtk.Box(spacing=8)
        top.append(icon("heart" if favs else "sparkle", 16))
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        v.append(label("Showing from your favorites" if favs else "MilkDrop is showing", css=("dim", "small")))
        self.cur = label("", css="title"); v.append(self.cur)
        top.append(v)
        self.heart = button("heart", tip="Add this one to your favorites, or take it out", css=("flat", "round", "heart"), cb=self._fav_current)
        top.append(self.heart)
        box.append(top)

        row = Gtk.Box(spacing=8)
        self.entry = Gtk.SearchEntry(placeholder_text="Search your favorites" if favs else f"Search {len(lib.items):,} presets by name, author or style", hexpand=True)
        named(self.entry, "Search the presets")
        self.entry.set_tooltip_text("Type any words. Names usually start with the author; style folders such as Glowsticks or Fractal match too.\nClick a result to show it; the menu closes.")
        self.entry.connect("search-changed", lambda *_: self._quiet or self._fill())
        row.append(self.entry)
        self.groups = [("favs", "Favorites")] if favs else [("all", f"Everything ({len(lib.items):,})"), ("favs", "Favorites")] + [(g, f"{g} ({n:,})") for g, n in lib.groups]
        self.gdd = Gtk.DropDown.new_from_strings([g[1] for g in self.groups])
        self.gdd.set_visible(not favs)
        named_choice(self.gdd, "Group of presets")
        self.gdd.set_tooltip_text("Which group the list shows. Random changes pick from this group too.")
        cur = self.s.get("milk_pool") or "all"
        ids = [g[0] for g in self.groups]
        self.gdd.set_selected(ids.index(cur) if cur in ids else 0)
        if not favs:
            self.gdd.connect("notify::selected", lambda d, _p: self._quiet or (self.s.set("milk_pool", self.groups[d.get_selected()][0]), self._fill()))
        row.append(self.gdd)
        box.append(row)

        self.sl = Gtk.StringList()
        f = Gtk.SignalListItemFactory(); f.connect("setup", self._setup); f.connect("bind", self._bind); f.connect("unbind", self._unbind)
        self.list = Gtk.ListView(model=Gtk.NoSelection(model=self.sl), factory=f, single_click_activate=True)
        self.list.connect("activate", lambda _l, pos: self._pick(pos))
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.list); sc.set_size_request(-1, 380)
        box.append(sc)
        self.count = label("", css=("dim", "small")); box.append(self.count)

        row = Gtk.Box(spacing=8)
        row.append(label("Change at random", css="title"))
        self.cdd = Gtk.DropDown.new_from_strings([c[1] for c in CHANGE])
        named_choice(self.cdd, "Change by itself")
        self.cdd.set_tooltip_text("Never: the one you pick stays.\nEvery song: a new random one each time a track starts.\nEvery album: a new random one when the album changes.\n" +
                                  ("Picks come from your favorites. MilkDrop's own menu shares this setting." if favs else "Picks come from the group chosen above. '♥ Favorites' shares this setting."))
        cv = [c[0] for c in CHANGE]; cm = self.s.get("milk_change")
        self.cdd.set_selected(cv.index(cm) if cm in cv else 0)
        self.cdd.connect("notify::selected", lambda d, _p: self._quiet or self.s.set("milk_change", CHANGE[d.get_selected()][0]))
        row.append(self.cdd)
        row.append(label("from your favorites" if favs else "from the group above", css=("dim", "small")))
        row.append(Gtk.Box(hexpand=True))
        # these three show the next one at once and leave the menu open, for flicking through
        row.append(button("up", tip="Previous one in this list (Up arrow when fullscreen). The menu stays open.", css=("flat", "round"), cb=lambda: self.c.step(-1, False)))
        row.append(button("down", tip="Next one in this list (Down arrow when fullscreen). The menu stays open.", css=("flat", "round"), cb=lambda: self.c.step(1, False)))
        row.append(button("dice", "Random now", tip="Jump to a random one from this list (R when fullscreen). The menu stays open.", css="pill", cb=lambda: self.c.random(False)))
        box.append(row)
        self.info = label("", css=("dim", "small"), wrap=True); box.append(self.info)

        pop.set_child(box)
        pop.connect("closed", self._closed)
        self.open(at)

    def open(self, at=None):
        """Show the menu, brought up to date: the list, the current one, and the two choices the other menu may have changed."""
        if self.pop.get_visible():
            return
        if at is not None:
            r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = int(at[0]), int(at[1]), 1, 1
            self.pop.set_pointing_to(r)
        self._quiet = True                           # setting the widgets below must not count as the user choosing
        if self.entry.get_text():
            self.entry.set_text("")
        if not self.favs:
            ids = [g[0] for g in self.groups]; cur = self.s.get("milk_pool") or "all"
            self.gdd.set_selected(ids.index(cur) if cur in ids else 0)
        cv = [c[0] for c in CHANGE]; cm = self.s.get("milk_change")
        self.cdd.set_selected(cv.index(cm) if cm in cv else 0)
        self._quiet = False
        if self._changed not in self.c.listeners:
            self.c.listeners.append(self._changed)
        if not self._timer:
            self._timer = GLib.timeout_add(1000, self._tick)
        self._fill(); self._changed(self.c.current()); self._tick()
        open_popover(self.pop)
        self.entry.grab_focus()
        # bring the one that is showing into view; the list may not have its size on the first try, so ask again shortly after
        GLib.idle_add(self._reveal, 4)
        for ms in (120, 400):
            GLib.timeout_add(ms, self._reveal, 4)
        GLib.timeout_add(700, self._reveal, 0)

    # ---- list
    def _group(self):
        return self.groups[min(self.gdd.get_selected(), len(self.groups) - 1)][0]

    def _pick(self, pos):
        """A click on a row: show it right away (no slow blend), and close the menu."""
        if pos < len(self.shown):
            rel = self.shown[pos][3]
            if rel != self.c.current():
                self.c.set(rel, False)
            self.pop.popdown()

    def _fill(self):
        self.shown = self.c.lib.select(self._group(), self.c.favs(), text=self.entry.get_text())
        self.rows.clear()
        self.sl.splice(0, self.sl.get_n_items(), [e[0] for e in self.shown])
        n = len(self.shown)
        if self.favs:
            self.count.set_label((f"{n:,} favorite{'s' if n != 1 else ''}" + (" match" if self.entry.get_text().strip() else "")) if n or self.entry.get_text().strip() else
                                 "No favorites yet. Click the heart beside the scene list while something you like is showing.")
        else:
            self.count.set_label(f"{n:,} preset{'s' if n != 1 else ''}" + (" match" if self.entry.get_text().strip() else " in this group") +
                                 ("" if n or self._group() != "favs" else ". Click the heart on any preset to keep it here."))

    def _reveal(self, ahead=0):
        """Scroll the list so the one that is showing is in view. `ahead` aims a few rows past it, so that it lands inside
        the list rather than on its bottom edge; the last call aims at the row itself, which changes nothing if it is in view."""
        if not self.pop.get_visible() or self.entry.get_text():
            return False
        cur = self.c.current()
        for i, e in enumerate(self.shown):
            if e[3] == cur:
                try:
                    self.list.scroll_to(min(i + ahead, len(self.shown) - 1), Gtk.ListScrollFlags.NONE, None)
                except Exception:
                    pass
                break
        return False

    def _setup(self, _f, li):
        row = Gtk.Box(spacing=10); row.add_css_class("milk-row")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        row.title = label("", css="title"); row.sub = label("", css=("dim", "small"))
        v.append(row.title); v.append(row.sub); row.append(v)
        row.heart = button("heart", tip="Favorite", css=("flat", "round", "heart"), size=13)
        row.heart.connect("clicked", lambda _b, row=row: self._fav_row(row))
        row.append(row.heart)
        row.e = None
        li.set_child(row)

    def _bind(self, _f, li):
        row, pos = li.get_child(), li.get_position()
        if pos >= len(self.shown):
            return
        e = row.e = self.shown[pos]
        li.set_accessible_label(e[0] + (", favorite" if self.c.is_fav(e[3]) else ""))
        row.title.set_label(e[0]); row.sub.set_label(e[1] + (" · " + e[2] if e[2] else ""))
        row.set_tooltip_text(e[0] + "\n" + e[1] + (" · " + e[2] if e[2] else "") + "\nClick to show it now")
        mark_on(row.heart, self.c.is_fav(e[3]))
        (row.add_css_class if e[3] == self.c.current() else row.remove_css_class)("playing")
        self.rows.setdefault(e[3], set()).add(row)

    def _unbind(self, _f, li):
        row = li.get_child()
        if row.e is not None:
            s = self.rows.get(row.e[3])
            if s:
                s.discard(row)
            row.e = None

    # ---- actions
    def _fav_row(self, row):
        if row.e is None:
            return
        on = self.c.toggle_fav(row.e[3])
        mark_on(row.heart, on)
        if row.e[3] == self.c.current():
            mark_on(self.heart, on)
        if self._group() == "favs":
            self._fill()

    def _fav_current(self):
        rel = self.c.current()
        if not rel:
            return
        on = self.c.toggle_fav(rel)
        mark_on(self.heart, on)
        for row in self.rows.get(rel, ()):
            mark_on(row.heart, on)
        if self._group() == "favs":
            self._fill()

    def _changed(self, rel):
        self.cur.set_label(self.c.name(rel) or "Nothing yet"); self.cur.set_tooltip_text(self.c.name(rel))
        mark_on(self.heart, self.c.is_fav(rel))
        for k, rows in self.rows.items():
            for row in rows:
                (row.add_css_class if k == rel else row.remove_css_class)("playing")

    def _tick(self):
        v = self.view_fn()
        if v is not None and v.inner[0] and self.app.core.player.state != "playing":
            self.info.set_label(f"Drawn at {v.inner[0]} x {v.inner[1]}. Nothing is playing, so the picture drifts along slowly until the music is back.")
        elif v is not None and v.inner[0]:
            self.info.set_label(f"Drawn at {v.inner[0]} x {v.inner[1]}, {v.fps_now or '...'} frames a second. Settings has 'Visualizer detail' if it stutters.")
        else:
            self.info.set_label("")
        return True

    def _closed(self, pop):
        if self._timer:
            GLib.source_remove(self._timer); self._timer = 0
        if self._changed in self.c.listeners:
            self.c.listeners.remove(self._changed)
