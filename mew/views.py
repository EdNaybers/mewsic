"""Pages: album and artist grids, album and artist pages, track lists (playlists, auto playlists, search), the queue."""
import random
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib, Gio
from .widgets import (seen, mark_on, named, named_choice, wrap_row, PairLayout, label, button, icon, Cover, Item, TrackList, bind_album_cover, bind_album_cover_sized, bind_artist_cover, unbind_cover, fmt_long, fmt_format, clear, Menu,
                      chip_button, set_heart)
from .core import SMART
from . import genres
from .genrepick import GenrePicker, PickChips

SORTS = [("artist", "By artist"), ("title", "By title"), ("year", "Newest release first"), ("newest", "Recently added"), ("played", "Most played"), ("random", "Random order")]


def head(title, sub=""):
    box = Gtk.Box(spacing=12); box.add_css_class("page-head")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
    t = label(title, css="h1"); s = label(sub, css="dim")
    v.append(t); v.append(s); box.append(v)
    box.title, box.sub = t, s
    return box


def scrolled(w):
    """A message page that scrolls where the window is too small for it."""
    return Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=w, vexpand=True)


TILE_ROOM = 42         # what a tile on a wall takes beside its picture


class AlbumGrid(Gtk.ScrolledWindow):
    """Wall of album covers. Click opens the album, the round button on a cover plays it, the heart in its corner hearts it.
    kind 'artist' or 'composer' makes it a wall of people instead (one picture stands for each)."""
    def __init__(self, app, kind="album"):
        # EXTERNAL: like NEVER there is no bar at the foot, but the wall does not insist on the width of the columns it has now;
        # a narrower window, or larger tiles, simply means fewer columns
        super().__init__(hscrollbar_policy=Gtk.PolicyType.EXTERNAL, vexpand=True, hexpand=True)
        self.kind = kind
        self.app, self.round = app, kind != "album"
        self.store = Gio.ListStore(item_type=Item)
        f = Gtk.SignalListItemFactory(); f.connect("setup", self._setup); f.connect("bind", self._bind); f.connect("unbind", self._unbind)
        self.bound = set()          # tiles that currently show an item
        self.release_after = 45     # seconds a hidden wall keeps its pictures before letting them go
        self._released = False
        self._timer = 0
        # GTK keeps (max_columns x 30 rows) tiles alive, so the column count is pinned to what actually fits the window
        self.grid = Gtk.GridView(model=Gtk.NoSelection(model=self.store), factory=f, max_columns=6, min_columns=1, single_click_activate=True)
        self.grid.connect("activate", lambda _g, pos: self._open(self.store.get_item(pos).d))
        self.set_child(self.grid)
        self.set_size_request(-1, 170)         # some of the wall stays in sight however low the window is
        self._cols = 0
        # GTK keeps some 30 rows of tiles alive around the part of the wall that is visible. Only the tiles on screen, and a
        # little beyond, are given their pictures; the rest get theirs when they scroll into reach.
        self._scan_id = 0
        self.get_vadjustment().connect("value-changed", lambda *_: self._want_scan(30))
        self.connect("map", lambda *_: self._want_scan())

    def do_size_allocate(self, width, height, baseline):
        Gtk.ScrolledWindow.do_size_allocate(self, width, height, baseline)
        cols = max(1, min(16, int((width - 10) / (self.app.tile() + TILE_ROOM))))
        if cols != self._cols:
            self._cols = cols
            GLib.idle_add(self._apply_cols, cols)

    def _apply_cols(self, cols):
        if cols == self._cols:
            if cols > self.grid.get_min_columns():
                self.grid.set_max_columns(cols); self.grid.set_min_columns(cols)
            else:
                self.grid.set_min_columns(cols); self.grid.set_max_columns(cols)
        return False

    def recolumn(self):
        self._cols = 0
        self.queue_allocate()

    def set_items(self, rows, top=False):
        """top: start again from the top of the wall (a different set was chosen). A mere refresh of the same set stays where it is."""
        self.store.splice(0, self.store.get_n_items(), [Item(r) for r in rows])
        if top:
            self.get_vadjustment().set_value(0)
        self._want_scan()

    def _want_scan(self, delay=0):
        if not self._scan_id:
            self._scan_id = GLib.timeout_add(delay, self._scan) if delay else GLib.idle_add(self._scan, priority=GLib.PRIORITY_DEFAULT_IDLE + 10)

    def _scan(self):
        """Give the tiles in and near the visible part their pictures; take them back from tiles that are far out of sight."""
        self._scan_id = 0
        h = self.get_height()
        if self._released or not seen(self) or h <= 0:
            return False
        reach = max(160.0, h * 0.5)
        again = False
        for tile in list(self.bound):
            ok, r = tile.compute_bounds(self)
            if not ok or r.get_height() < 2:
                again = True
                continue
            top = r.get_y(); bottom = top + r.get_height()
            if bottom > -reach and top < h + reach:
                if not tile.painted:
                    self._paint(tile)
            elif tile.painted and (bottom < -2.5 * h or top > 3.5 * h):
                self._unpaint(tile)
        if again:
            self._want_scan(60)
        return False

    # A wall of covers is the heaviest thing in the app. A wall that has been out of sight for a while drops its
    # pictures and gets them back (from the thumbnail files) when it is shown again.
    def hidden(self):
        if not self._timer and not self._released:
            self._timer = GLib.timeout_add_seconds(self.release_after, self._release)

    def shown(self):
        if self._timer:
            GLib.source_remove(self._timer); self._timer = 0
        self._released = False
        self._want_scan()

    def _release(self):
        self._timer = 0
        self._released = True
        for tile in self.bound:
            self._unpaint(tile)
        return False

    def _unpaint(self, tile):
        unbind_cover(tile.cover)
        tile.cover.set_texture(self.app.art.loading())
        tile.painted = False

    def _unbind(self, _f, li):
        tile = li.get_child()
        self.bound.discard(tile)
        unbind_cover(tile.cover); tile.cover.set_texture(None)
        tile.painted = False
        tile.d = None

    def _open(self, d):
        if self.kind == "composer":
            self.app.nav("composer", key=d["key"])
        elif self.round:
            self.app.nav("artist", name=d["name"])
        else:
            self.app.nav("album", id=d["id"])

    def set_loved(self, aid, at):
        """An album's heart changed somewhere: update this wall's copy and the tile showing it."""
        if self.round:
            return
        for i in range(self.store.get_n_items()):
            d = self.store.get_item(i).d
            if d.get("id") == aid:
                d["loved"] = at
        for tile in self.bound:
            if tile.d is not None and tile.d.get("id") == aid:
                set_heart(self._heart(tile), at is not None, "album")

    def _heart(self, tile):
        """The heart in a cover's corner. It is made when first needed (pointer over the tile, or a hearted album showing):
        a wall keeps a couple of hundred tiles alive, and most of them never need one."""
        if tile.heart is None:
            b = tile.heart = button("heart", css=("tile-heart", "heart"), size=14)
            b.set_halign(Gtk.Align.START); b.set_valign(Gtk.Align.START)
            b.connect("clicked", lambda *_: tile.d and self.app.core.set_loved("album", tile.d["id"], not tile.d.get("loved")))
            tile.ov.add_overlay(b)
            set_heart(b, bool(tile.d and tile.d.get("loved")), "album")
        return tile.heart

    def _corners(self, tile):
        """The small buttons in the upper corners, made when the tile first needs them: the heart on an album, the + on every tile."""
        if not self.round:
            self._heart(tile)
        if tile.addb is None:
            b = tile.addb = button("plus", tip="Add to a playlist or to the queue", css="tile-add", size=14)
            b.set_halign(Gtk.Align.END); b.set_valign(Gtk.Align.START)
            b.connect("clicked", lambda *_: tile.d and self._add(tile))
            tile.ov.add_overlay(b)
            self._name_adder(tile)

    def _name_adder(self, tile):
        if tile.addb is not None and tile.d is not None:
            named(tile.addb, f"Add {'everything by ' if self.round else ''}{tile.title.get_label()} to a playlist or to the queue")

    def _add(self, tile):
        self.app.add_menu(tile.addb, self.kind, tile.d).hold(tile.addb)

    def _setup(self, _f, li):
        size = self.app.tile()
        tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, halign=Gtk.Align.CENTER); tile.add_css_class("tile")      # titles stay under their picture when the columns are wider
        ov = Gtk.Overlay(halign=Gtk.Align.CENTER)
        tile.cover = Cover(size, area=None)
        ov.set_child(tile.cover)
        play = button("play", tip={"artist": "Play all of this artist's albums", "composer": "Play everything by this composer, work by work"}.get(self.kind, "Play this album now"),
                      css=("fab", "tile-play"), size=16)
        play.set_halign(Gtk.Align.END); play.set_valign(Gtk.Align.END)
        play.connect("clicked", lambda *_: tile.d and self._play(tile.d))
        ov.add_overlay(play)
        tile.ov, tile.heart, tile.addb, tile.playb = ov, None, None, play
        for c in (Gtk.EventControllerMotion(), Gtk.EventControllerFocus()):         # the pointer is over the tile, or the keyboard has come to it
            c.connect("enter", lambda *_: self._corners(tile))
            tile.add_controller(c)
        tile.title = label("", css="title", xalign=0.5 if self.round else 0.0); tile.sub = label("", css="sub", xalign=0.5 if self.round else 0.0)
        for l in (tile.title, tile.sub):
            l.set_max_width_chars(1); l.set_size_request(size, -1)
        tile.append(ov); tile.append(tile.title); tile.append(tile.sub)
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda g, n, x, y: tile.d and self._menu(tile, tile.d, x, y))
        tile.add_controller(g)
        tile.d = None
        tile.painted = False
        li.set_child(tile)

    def _play(self, d):
        if self.kind == "composer":
            self.app.core.play_tracks(self.app.composer_rows(d["key"]))
        elif self.round:
            self.app.core.play_tracks(self.app.artist_tracks(d["name"]))
        else:
            self.app.core.play_album(d["id"])

    def _menu(self, tile, d, x, y):
        if self.kind == "composer":
            self.app.menu_composer(tile, d, x, y)
        elif self.round:
            self.app.menu_artist(tile, d, x, y)
        else:
            self.app.menu_album(tile, d, x, y)

    def _bind(self, _f, li):
        tile, d = li.get_child(), li.get_item().d
        tile.d = d
        self.bound.add(tile)
        self._fit(tile)
        if self.kind == "composer":
            tile.title.set_label(d["name"])
            tile.sub.set_label(f"{d['n']} track{'s' if d['n'] != 1 else ''} · {d['nalbums']} album{'s' if d['nalbums'] != 1 else ''}")
            tile.set_tooltip_text(f"{d['name']}" + (f"\n{d['era']}" if d.get("era") else "") + f"\n{d['n']} tracks on {d['nalbums']} albums, {fmt_long(d['duration'])}\nClick to see the works, right-click for more")
        elif self.round:
            tile.title.set_label(d["name"])
            tile.sub.set_label(f"{d['nalbums']} album{'s' if d['nalbums'] != 1 else ''}")
            tile.set_tooltip_text(f"{d['name']}\n{d['nalbums']} albums, {d['ntracks']} tracks\nClick to open, right-click for more")
        else:
            tile.title.set_label(d["title"])
            tile.sub.set_label(d["artist"] + (f" · {d['year']}" if d.get("year") else ""))
            g = genres.label(d.get("family"), d.get("styles"))
            tile.set_tooltip_text(f"{d['title']}\n{d['artist']}" + (f" · {d['year']}" if d.get("year") else "") + (f"\n{g}" if g else "") + f"\n{d['ntracks']} tracks, {fmt_long(d['duration'])}\nClick to open, right-click for more")
            if d.get("loved"):
                set_heart(self._heart(tile), True, "album")
            elif tile.heart is not None:
                set_heart(tile.heart, False, "album")
        named(tile.playb, "Play " + ("everything by " if self.kind == "composer" or self.round else "") + (tile.title.get_label() or ""))
        self._name_adder(tile)
        li.set_accessible_label(f"{tile.title.get_label()}, {tile.sub.get_label().replace(' · ', ', ')}" + (", favorite" if d.get("loved") and not self.round else ""))
        # the picture comes when the tile is on screen or near it (see _scan); one that is in memory already is shown at once
        tile.painted = False
        tex = None if self.round else self.app.art.get_cached(self.app.art.album_key(d))
        if tex is not None:
            tile.cover.key = self.app.art.album_key(d); tile.cover.set_texture(tex); tile.painted = True
        else:
            tile.cover.set_texture(self.app.art.loading())
            self._want_scan()

    def _fit(self, tile):
        size = self.app.tile()
        if tile.cover.size != size:
            tile.cover.resize(size)
            for l in (tile.title, tile.sub):
                l.set_size_request(size, -1)

    def retile(self):
        """The tiles became larger or smaller: the ones on the wall follow at once, with the pictures they have."""
        for tile in self.bound:
            self._fit(tile)
        self.recolumn()

    def _paint(self, tile):
        d = tile.d
        if d is None:
            return
        tile.painted = True
        if self.round:
            bind_artist_cover(tile.cover, self.app.art, d)
        else:
            bind_album_cover(tile.cover, self.app.art, d)


RANDOM_N = 12          # how many a wall shows when it opens
SET_LIMIT = 48         # how many the "recently" and "most" sets show


class LetterPicker(Gtk.DropDown):
    """Pick a letter from a list, or just type it: a letter key jumps straight to that letter, whether the list is open or not."""
    def __init__(self, on_pick, tip):
        super().__init__(model=Gtk.StringList.new([]))
        self.set_valign(Gtk.Align.CENTER)
        self.letters = []
        self.on_pick = on_pick
        self._block = False
        named_choice(self, "First letter")
        self.set_tooltip_text(tip + "\nClick to choose from the list, or simply type the letter.")
        self.connect("notify::selected", lambda *_: not self._block and self.on_pick(self.letter()))
        # keys reach the picker itself while its list is closed, and only the list's own pop-up while it is open: listen in both
        targets = [self]
        c = self.get_first_child()
        while c is not None:
            if isinstance(c, Gtk.Popover):
                targets.append(c)
            c = c.get_next_sibling()
        for w in targets:
            keys = Gtk.EventControllerKey(); keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            keys.connect("key-pressed", self._key)
            w.add_controller(keys)

    def letter(self):
        i = self.get_selected()
        return self.letters[i] if 0 <= i < len(self.letters) else ""

    def fill(self, pairs, current):
        """pairs: [(letter, count)]. Returns the letter now selected."""
        self._block = True
        self.letters = [l for l, _n in pairs]
        self.set_model(Gtk.StringList.new([f"{l}   ({n})" for l, n in pairs]))
        if current not in self.letters:
            current = self.letters[0] if self.letters else ""
        if current:
            self.set_selected(self.letters.index(current))
        self._block = False
        return current

    def _key(self, _c, keyval, _code, state):
        if state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK):
            return False
        ch = Gdk.keyval_to_unicode(keyval)
        if not ch:
            return False
        from .db import letter_of
        c = chr(ch)
        if not c.isprintable() or c.isspace():
            return False
        l = letter_of(c)
        if l in self.letters:
            self.set_selected(self.letters.index(l))
            btn = self.get_first_child()        # typed with the list open: the letter is chosen, so the list can go
            if isinstance(btn, Gtk.ToggleButton) and btn.get_active():
                btn.set_active(False)
        return True


class WallPage(Gtk.Box):
    """A wall of covers that opens on a small random pick and shows larger sets only when asked for one.
    The sets are in the 'Show' list; some have a second list beside it (which letter, which genre, which decade)."""
    SETS = ()
    WHAT = "albums"
    LETTER_TIP = "The letter the band or artist is filed under (\"The\" is skipped; # is for names that start with a number or sign)."

    def __init__(self, app, title):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.head = head(title)
        self.append(self.head)
        self.bar = wrap_row(); self.bar.add_css_class("setbar")
        self.bar.append(label("Show", css=("dim", "small")))
        self.pick = Gtk.DropDown.new_from_strings([t for _k, t, _tip in self.SETS]); self.pick.set_valign(Gtk.Align.CENTER)
        named_choice(self.pick, "Show")
        self.pick.set_tooltip_text("Which " + self.WHAT + " the wall shows. It opens on 12 picked at random when Mewsic starts, so nothing more is loaded than you look at.\n"
                                   + "\n".join(f"{t}: {tip}" for _k, t, tip in self.SETS))
        self.bar.append(self.pick)
        self.letters = LetterPicker(self._pick_letter, self.LETTER_TIP); self.bar.append(self.letters)
        self.genre = button("genre", "Choose genres", css="pill", cb=lambda: self.picker.open()); self.genre.set_valign(Gtk.Align.CENTER)
        self.genre.set_tooltip_text(f"Include up to {genres.PICK_MAX} genres or styles and leave out up to {genres.PICK_MAX}.\nThe Genres page in the side panel shows where each album's genre comes from.")
        self.bar.append(self.genre)
        self.picker = GenrePicker(app, self.genre, self.picks, self.set_picks, special=self.WHAT == "albums")
        self.again = button("dice", "Another 12", tip="Pick another 12 at random.\nWithout this the same 12 stay until Mewsic is started again.", css="pill", cb=self._again)
        self.again.set_valign(Gtk.Align.CENTER); self.bar.append(self.again)
        self.append(self.bar)
        self.chosen = PickChips(self.picks, self.set_picks); self.append(self.chosen)
        self.grid = AlbumGrid(app, kind=self.WHAT[:-1])
        # In the lowest window the wall gives up height before the page as a whole has to be scrolled: one scrollbar, not two.
        self.grid.set_size_request(-1, 96)
        self.empty = app.empty_state()
        self.nothing = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        self.nothing_text = label("", css="dim", wrap=True, xalign=0.5); self.nothing.append(self.nothing_text)
        self.nothing.append(button("dice", "Back to 12 random", css="pill", cb=lambda: self.set_view("random")))
        self.nothing.get_last_child().set_halign(Gtk.Align.CENTER)
        self.stack = Gtk.Stack(vhomogeneous=False)
        self.stack.add_named(self.grid, "grid"); self.stack.add_named(scrolled(self.empty), "empty"); self.stack.add_named(scrolled(self.nothing), "nothing")
        self.append(self.stack)
        self.view = "random"
        self.letter = ""
        self.inc, self.exc = genres.clean_picks(app.core.settings.get("genres_" + self.WHAT))      # genres to include and to leave out
        self._sig = None              # which set the wall last showed, to tell a new choice from a refresh
        self.picked = None            # the random pick of this session
        self.rows = []
        self._block = False
        self._gen_timer = 0
        self.pick.connect("notify::selected", lambda *_: not self._block and self._later(self._pick_set))

    # ---- the controls
    def _keys(self):
        return [k for k, _t, _tip in self.SETS]

    def _later(self, fn):
        """Act outside a dropdown's own signal: a dropdown must not have its list replaced while it reports a pick."""
        GLib.idle_add(lambda: fn() and False)

    def _pick_set(self):
        i = self.pick.get_selected()
        key = self._keys()[i] if 0 <= i < len(self.SETS) else "random"
        if key != self.view:
            self.set_view(key, focus=True)

    def _pick_letter(self, letter):
        if letter and letter != self.letter:
            self.letter = letter
            self._later(lambda: self.refresh(lists=False))

    def picks(self):
        return self.inc, self.exc

    def set_picks(self, inc, exc):
        """The genres were changed by hand: remember them and let the wall follow (once, when clicks come quickly)."""
        self.inc, self.exc = genres.clean_picks((inc, exc))
        self.app.core.settings.set("genres_" + self.WHAT, [self.inc, self.exc])
        self.chosen.sync(self.view == "genre")
        if self._gen_timer:
            GLib.source_remove(self._gen_timer)
        def go():
            self._gen_timer = 0
            self.refresh(lists=False)
            return False
        self._gen_timer = GLib.timeout_add(180, go)

    def _again(self):
        self.picked = None
        self.refresh(lists=False)
        self.app.core.perf_note(f"{self.WHAT}: another {RANDOM_N if self.view == 'random' else SET_LIMIT} at random")

    def set_view(self, key, focus=False, **params):
        if key not in self._keys():
            key = "random"
        self.view = key
        for k, v in params.items():
            setattr(self, k, v)
        self.refresh()
        if focus and key == "letter":
            self.letters.grab_focus()
        elif focus and key == "genre" and not (self.inc or self.exc):
            self.picker.open()

    LIVE = ("loved", "recent", "played", "never")         # sets that change with what is played and hearted

    def show(self, **_):
        if self.grid.store.get_n_items() == 0 and not self.rows:
            self.refresh()
        elif self.view in self.LIVE:
            self.refresh(lists=False)

    def _sync_bar(self):
        self._block = True
        self.pick.set_selected(self._keys().index(self.view))
        self._block = False
        self.letters.set_visible(self.view == "letter")
        self.genre.set_visible(self.view == "genre")
        self.genre.get_child().get_last_child().set_label("Change genres" if self.inc or self.exc else "Choose genres")
        self.chosen.sync(self.view == "genre")
        self.again.set_visible(self.view in ("random", "never"))
        n = RANDOM_N if self.view == "random" else SET_LIMIT
        self.again.get_child().get_last_child().set_label(f"Another {n}")

    def redo(self):
        """Build the tiles afresh at the next refresh even if the rows are the same (the theme or the cover size changed)."""
        self._sig = None

    def _put(self, rows, sig):
        """Show these rows. Nothing is rebuilt when they are what the wall shows already (a library check that found no change)."""
        new_set = sig != self._sig
        if new_set or rows != self.rows or self.grid.store.get_n_items() != len(rows):
            self.grid.set_items(rows, top=new_set and self._sig is not None)
        self.rows = rows
        self._sig = sig
        return new_set

    def _state(self, rows, total, nothing_text, log=True):
        if not (total and rows):            # the wall goes away: the focus goes to the 'Show' list, not wherever GTK would send it
            f = self.app.win.get_focus()
            if f is not None and f.is_ancestor(self.grid):
                self.pick.grab_focus()
        if not total:
            self.stack.set_visible_child_name("empty")
        elif not rows:
            self.nothing_text.set_label(nothing_text)
            self.stack.set_visible_child_name("nothing")
        else:
            self.stack.set_visible_child_name("grid")
        if log:
            self.app.core.perf_note(f"wall {self.WHAT}: {self.view}" + (f" {self.letter}" if self.view == "letter" else "") + (f" {genres.describe(self.inc, self.exc)}" if self.view == "genre" else "") + f", {len(rows)} shown")


class AlbumsPage(WallPage):
    """The album wall. It opens on 12 albums picked at random; every other set is one pick away in the 'Show' list."""
    SETS = (("random", "12 random", "12 albums picked at random when Mewsic starts; the same 12 until the next start, or until you ask for another 12"),
            ("letter", "By letter", "every album by the bands filed under one letter"),
            ("genre", "By genre", f"any mix of genres and styles: include up to {genres.PICK_MAX}, leave out up to {genres.PICK_MAX}"),
            ("decade", "By decade", "albums released in one decade"),
            ("loved", "Hearted", "the albums you gave a heart"),
            ("added", "Recently added", f"the {SET_LIMIT} albums added last"),
            ("recent", "Recently played", f"the {SET_LIMIT} albums played last"),
            ("played", "Most played", f"the {SET_LIMIT} albums played most"),
            ("never", "Not played yet", f"{SET_LIMIT} albums picked at random from those never played"),
            ("hires", "Hi-res (24-bit)", "albums with 24-bit tracks"),
            ("all", "All albums", "the whole library. Loads every cover you scroll past: the heavy one, for when you want the full wall"))
    WHAT = "albums"
    SORTED = ("letter", "genre", "decade", "loved", "hires", "all")       # sets that follow the order list

    def __init__(self, app):
        super().__init__(app, "Albums")
        self.decades = Gtk.DropDown.new_from_strings(["-"]); self.decades.set_valign(Gtk.Align.CENTER)
        named_choice(self.decades, "Decade")
        self.decades.set_tooltip_text("Albums released in this decade")
        self.bar.insert_child_after(self.decades, self.genre)
        self.sort = Gtk.DropDown.new_from_strings([s[1] for s in SORTS]); self.sort.set_valign(Gtk.Align.CENTER)
        named_choice(self.sort, "Order")
        self.sort.set_tooltip_text("Order of the album wall")
        self.bar.append(self.sort)
        self.rnd = button("dice", "Random albums", css=("go", "pill"), cb=self._random)
        self.rnd.set_valign(Gtk.Align.CENTER)
        self.head.append(self.rnd)
        self._decs = []
        self.decade = None
        self.never = None             # the current draw of albums not played yet
        self.decades.connect("notify::selected", lambda *_: not self._block and self._pick_decade())
        self.sort.connect("notify::selected", lambda *_: not self._block and self._later(lambda: self.refresh(lists=False)))

    # kept for the pages that send people here: a genre chip, the Genres page, the Favorites entry
    @property
    def loved(self):
        return self.view == "loved"

    def _pick_decade(self):
        i = self.decades.get_selected()
        d = self._decs[i] if 0 <= i < len(self._decs) else None
        if d != self.decade:
            self.decade = d
            self._later(lambda: self.refresh(lists=False))

    def _again(self):
        self.never = None
        super()._again()

    def filtered(self):
        """True when the wall shows a real subset (so 'Random albums' picks from it)."""
        return self.view in ("letter", "genre", "decade", "loved", "hires", "never")

    def _what(self):
        v = self.view
        if v == "letter":
            return f"bands under {self.letter}"
        if v == "genre":
            return genres.describe(self.inc, self.exc) or "all genres"
        if v == "decade":
            return f"the {self.decade}s" if self.decade else "albums without a year"
        return {"loved": "hearted", "hires": "hi-res", "never": "not played yet"}.get(v, "")

    def _pool(self):
        """Every album of the set that is showing (the wall itself may show only some of them)."""
        if self.view == "never":
            return self.app.core.db.albums(never=True)
        return self.rows

    def narrowed(self):
        """Whether the page is set to a part of the library that random picks are taken from: 'Random albums' here, and
        'Next album' in the player."""
        return self.filtered() and not (self.view == "genre" and not (self.inc or self.exc))

    def _random(self):
        if self.narrowed():
            self.app.core.play_random_from(self._pool(), f" from {self._what()}")
        else:
            self.app.core.play_random_albums()

    def random_source(self):
        """For 'Next album': (the albums to pick one from, which those are in words); (None, "") for the whole library.
        It is what this page is set to. A set it shows that is a real part of the library (a letter, a decade, the hearted
        ones ...) counts while it shows. The genres chosen under 'By genre' count whenever any are chosen, also while the
        page shows something else that is no such set (12 random, as after every start, or all albums): they are kept from
        one start to the next, and are what a listener means by 'the genres I have set'."""
        v = self.view
        if self.narrowed() and v != "genre":
            words = (f"the albums by bands under {self.letter}" if v == "letter" else
                     (f"the albums of the {self.decade}s" if self.decade else "the albums without a year") if v == "decade" else
                     {"loved": "the hearted albums", "hires": "the hi-res albums", "never": "the albums not played yet"}.get(v, "the albums shown on the Albums page"))
            return self._pool(), words
        if self.inc or self.exc:
            rows = self.rows if v == "genre" else self.app.core.db.albums(genre=self.inc or None, exclude_genre=self.exc or None)
            d = genres.describe(self.inc, self.exc)
            return rows, (f"the albums in {d}" if self.inc else "the albums " + d.replace("everything ", "", 1))
        return None, ""

    def show(self, family=None, style=None, loved=None, view=None, letter=None, decade=None, **_):
        """Called with no arguments, the wall keeps what it shows. A family, and a style in it, switches it to that one
        genre (the choice made by hand comes back when Mewsic starts again); family='' with nothing else means all albums."""
        if view is not None:
            return self.set_view(view, **({"letter": letter} if letter else {}), **({"decade": decade} if decade is not None else {}))
        if loved:
            return self.set_view("loved")
        if family is not None or style is not None:
            if not family:
                return self.set_view("all")
            self.inc, self.exc = [family if family.startswith("x:") else (f"s:{family}/{style}" if style else f"f:{family}")], []
            return self.set_view("genre")
        if loved is not None:
            return self.set_view("all")
        super().show()

    def refresh(self, lists=True, **_):
        db = self.app.core.db
        v = self.view
        self._sync_bar()
        self.decades.set_visible(v == "decade"); self.sort.set_visible(v in self.SORTED)
        self._block = True
        if v == "letter" and (lists or not self.letters.letters):
            self.letter = self.letters.fill(db.letters(), self.letter)
        if v == "decade" and (lists or not self._decs):
            decs = db.decades()
            self._decs = [d for d, _n in decs]
            self.decades.set_model(Gtk.StringList.new([(f"{d}s" if d else "No year") + f"   ({n})" for d, n in decs]))
            if self.decade not in self._decs:
                self.decade = self._decs[0] if self._decs else None
            if self._decs:
                self.decades.set_selected(self._decs.index(self.decade))
        self._block = False
        order = SORTS[self.sort.get_selected()][0]
        c = db.counts()
        nothing = "No albums here."
        if v == "random":
            if not self.picked:
                self.picked = db.random_ids(RANDOM_N)
            by = {a["id"]: a for a in db.albums(ids=self.picked)}
            rows = [by[i] for i in self.picked if i in by]
            sub = f"{len(rows)} picked at random from {c['albums']} albums · {c['tracks']} tracks · {fmt_long(c['duration'])} of music"
        elif v == "letter":
            rows = db.albums(order=order, letter=self.letter)
            sub = f"{len(rows)} albums by bands under {self.letter}"
        elif v == "genre":
            on = bool(self.inc or self.exc)
            rows = db.albums(order=order, genre=self.inc or None, exclude_genre=self.exc or None) if on else []
            sub = f"{len(rows)} albums · {self._what()}" if on else "Choose the genres to show"
            nothing = "No albums match these genres." if on else "Choose genres with the button above."
        elif v == "decade":
            rows = db.albums(order=order, decade=self.decade) if self.decade is not None else []
            sub = f"{len(rows)} albums from {self._what()}"
        elif v == "loved":
            rows = db.albums(order=order, loved=True)
            sub = f"{len(rows)} hearted albums"
            nothing = "No album has a heart yet.\nHover over a cover and click the heart in its corner, or use the heart on an album's page."
        elif v == "added":
            rows = db.albums(order="newest", limit=SET_LIMIT)
            sub = f"The {len(rows)} albums added last"
        elif v == "recent":
            rows = db.albums(order="recent", limit=SET_LIMIT)
            sub = f"The {len(rows)} albums played last" if rows else "None yet"; nothing = "Nothing has been played yet."
        elif v == "played":
            rows = db.albums(order="played", limit=SET_LIMIT)
            sub = f"The {len(rows)} albums played most" if rows else "None yet"; nothing = "Nothing has been played yet."
        elif v == "never":
            if not self.never:
                self.never = [a["id"] for a in db.albums(order="random", never=True, limit=SET_LIMIT)]
            by = {a["id"]: a for a in db.albums(ids=self.never)}
            rows = [by[i] for i in self.never if i in by and not by[i].get("play_count")]
            left = db.val("SELECT COUNT(*) FROM albums WHERE play_count IS NULL OR play_count=0")
            sub = f"{len(rows)} picked at random from {left} albums not played yet"; nothing = "Every album has been played at least once."
        elif v == "hires":
            rows = db.albums(order=order, hires=True)
            sub = f"{len(rows)} albums with 24-bit tracks"; nothing = "No album has 24-bit tracks."
        else:
            rows = db.albums(order=order)
            sub = f"All {len(rows)} albums · {c['tracks']} tracks · {fmt_long(c['duration'])} of music"
        new = self._put(rows, (v, self.letter, tuple(self.inc), tuple(self.exc), self.decade, order, tuple(self.picked or ()) if v == "random" else tuple(self.never or ()) if v == "never" else ()))
        self.rnd.set_tooltip_text((f"Play a few whole albums picked at random from {self._what()}, each in track order." if (self.filtered() and self._what() != "all genres")
                                   else "Play a few whole albums picked at random from the whole library, each in track order.") + "\nHow many is set in Settings.")
        self.head.sub.set_label(sub if c["tracks"] else "Nothing in the library yet")
        self._state(rows, c["albums"], nothing, log=new)


class ArtistsPage(WallPage):
    SETS = (("random", "12 random", "12 artists picked at random when Mewsic starts; the same 12 until the next start, or until you ask for another 12"),
            ("letter", "By letter", "everyone filed under one letter"),
            ("genre", "By genre", f"any mix of genres and styles: include up to {genres.PICK_MAX}, leave out up to {genres.PICK_MAX}. An artist with an album in a genre you leave out is not shown"),
            ("loved", "With hearts", "artists with a hearted album or track"),
            ("added", "Recently added", f"the {SET_LIMIT} artists whose albums were added last"),
            ("recent", "Recently played", f"the {SET_LIMIT} artists played last"),
            ("played", "Most played", f"the {SET_LIMIT} artists played most"),
            ("all", "All artists", "everyone. Loads every picture you scroll past"))
    WHAT = "artists"

    def __init__(self, app):
        super().__init__(app, "Artists")

    def refresh(self, lists=True, **_):
        db = self.app.core.db
        v = self.view
        self._sync_bar()
        self.again.set_visible(v == "random")
        total = db.val("SELECT COUNT(DISTINCT artist) FROM albums") or 0
        nothing = "No artists here."
        self._block = True
        if v == "letter" and (lists or not self.letters.letters):
            self.letter = self.letters.fill(db.letters(artists=True), self.letter)
        self._block = False
        if v == "random":
            if not self.picked:
                self.picked = db.random_ids(RANDOM_N, artists=True)
            by = {a["name"]: a for a in db.artists(names=self.picked)}
            rows = [by[n] for n in self.picked if n in by]
            sub = f"{len(rows)} picked at random from {total} artists"
        elif v == "letter":
            rows = db.artists(letter=self.letter)
            sub = f"{len(rows)} artists under {self.letter}"
        elif v == "genre":
            on = bool(self.inc or self.exc)
            rows = db.artists(genre=self.inc or None, exclude_genre=self.exc or None) if on else []
            sub = f"{len(rows)} artists · {genres.describe(self.inc, self.exc)}" if on else "Choose the genres to show"
            nothing = "No artists match these genres." if on else "Choose genres with the button above."
        elif v == "loved":
            rows = db.artists(loved=True)
            sub = f"{len(rows)} artists with a hearted album or track"; nothing = "Nothing has a heart yet.\nGive an album or a track a heart and its artist shows up here."
        elif v == "added":
            rows = db.artists(order="newest", limit=SET_LIMIT); sub = f"The {len(rows)} artists whose albums were added last"
        elif v == "recent":
            rows = db.artists(order="recent", limit=SET_LIMIT); sub = f"The {len(rows)} artists played last" if rows else "None yet"; nothing = "Nothing has been played yet."
        elif v == "played":
            rows = db.artists(order="played", limit=SET_LIMIT); sub = f"The {len(rows)} artists played most" if rows else "None yet"; nothing = "Nothing has been played yet."
        else:
            rows = db.artists(); sub = f"All {len(rows)} artists"
        new = self._put(rows, (v, self.letter, tuple(self.inc), tuple(self.exc), tuple(self.picked or ()) if v == "random" else ()))
        self.head.sub.set_label(sub if total else "Nothing in the library yet")
        self._state(rows, total, nothing, log=new)


class AlbumPage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.app = app
        self.album = None
        self.cover = Cover(210, "big"); self.cover.least = 84; self.cover.set_margin_bottom(18); self.cover.set_margin_start(8); self.cover.set_margin_top(6)
        top = Gtk.Box(); top.add_css_class("page-head")
        top.set_layout_manager(PairLayout(92, lambda: self.cover.size + 8, 0.34, 22, picture=True))      # the cover gives way in a small window
        top.append(self.cover)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, hexpand=True, valign=Gtk.Align.CENTER)
        self.kind = label("ALBUM", css=("dim", "small"))
        self.title = label("", css="h1", wrap=True, selectable=True)
        self.artist = button(text="", tip="Open this artist", css=("flat", "pill"), cb=lambda: self.album and app.nav("artist", name=self.album["artist"]))
        self.artist.set_halign(Gtk.Align.START); self.artist.set_can_shrink(True)
        self.meta = label("", css="dim")
        self.chips = wrap_row(6)
        acts = wrap_row(); acts.set_margin_top(8)
        acts.append(button("play", "Play", tip="Play this album from the first track", css=("go", "pill"), cb=lambda: app.core.play_album(self.album["id"])))
        acts.append(button("next", "Play next", tip="Put this album right after the track that is playing", css="pill", cb=lambda: app.core.queue_album(self.album["id"], True)))
        acts.append(button("plus", "Add to queue", tip="Put this album at the end of the queue", css="pill", cb=lambda: app.core.queue_album(self.album["id"])))
        self.heart = button("heart", css=("round", "heart"), cb=lambda: app.core.set_loved("album", self.album["id"], not self.album.get("loved")))
        acts.append(self.heart)
        more = button("more", tip="More: add to a playlist, set the genre, find a cover, open the folder", css=("round",))
        more.connect("clicked", lambda b: app.menu_album(b, self.album, None, None, on_page=True))
        acts.append(more)
        for w in (self.kind, self.title, self.artist, self.meta, self.chips, acts):
            v.append(w)
        top.append(v); self.append(top)
        self.list = TrackList(app, kind="album", show_album=False, on_activate=lambda pos, it: app.core.play_album(self.album["id"], start=pos),
                              menu_fn=lambda w, it, x, y: app.menu_tracks(w, [it.d], x, y))
        self.append(self.list)

    def show(self, id=None, **_):
        db = self.app.core.db
        a = db.album(id)
        if not a:
            return self.app.back()
        self.album = a
        tracks = db.album_tracks(id)
        discs = {t["discno"] for t in tracks if t["discno"]}
        for t in tracks:
            t["_hide_sub"] = (t["artist"] == a["artist"]) or not t["artist"]
            if len(discs) > 1 and t["discno"]:
                t["_num"] = f"{t['discno']}-{t['trackno']}"
        bind_album_cover_sized(self.cover, self.app.art, a)
        self.title.set_label(a["title"]); self.artist.set_label(a["artist"])
        bits = [str(a["year"])] if a["year"] else []
        bits += [f"{len(tracks)} tracks", fmt_long(a["duration"])]
        self.meta.set_label(" · ".join(bits))
        set_heart(self.heart, bool(a.get("loved")), "album")
        clear(self.chips)
        how = genres.SOURCES.get(a.get("gsrc") or "", "") + ".\nClick to see every album of this kind. To change it: the ... button, Set the genre."
        if a.get("family"):
            self.chips.append(chip_button(a["family"], f"Genre family: {a['family']}. {how}", cb=lambda: self.app.nav("albums", family=a["family"], style="")))
            for st in genres.split(a.get("styles"))[:3]:
                self.chips.append(chip_button(st, f"Style: {st}. {how}", css="alt", cb=lambda st=st: self.app.nav("albums", family=a["family"], style=st)))
        else:
            self.chips.append(chip_button("No genre yet", "Mewsic found no genre for this album in its tags or from the artist's other albums.\nClick to set one, for this album or for the artist.",
                                          css="plain", cb=lambda: self.app.genre_dialog("album", a)))
        fmts = sorted({fmt_format(t) for t in tracks})
        if fmts:
            c = label(fmts[0] if len(fmts) == 1 else "Mixed formats", css=("chip", "plain")); c.set_tooltip_text("File format of this album's tracks:\n" + "\n".join(fmts)); self.chips.append(c)
        if a.get("lufs") is not None:
            c = label(f"{a['lufs']:.1f} LUFS", css="chip"); c.set_tooltip_text(f"Measured loudness of the whole album: {a['lufs']:.1f} LUFS, loudest peak {a['peak']:.1f} dB.\nLeveling uses this to play albums at matching volume while keeping the quiet-to-loud balance inside the album.")
            self.chips.append(c)
        elif self.app.core.settings.get("leveling_mode") != "off":
            c = label("Loudness not measured yet", css=("chip", "plain")); c.set_tooltip_text("Mewsic measures loudness in the background. Until then this album plays at its original level."); self.chips.append(c)
        self.list.set_tracks(tracks)
        self.mark()

    def mark(self):
        it = self.app.core.current()
        self.list.set_current(it["t"]["id"] if it else None)

    def set_loved(self, kind, id_, at):
        if kind == "album" and self.album and self.album["id"] == id_:
            self.album["loved"] = at
            set_heart(self.heart, at is not None, "album")
        elif kind == "track":
            self.list.set_loved(id_, at)

    def refresh(self):
        if self.album:
            self.show(id=self.album["id"])


class ArtistPage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.name = None
        top = Gtk.Box(spacing=18); top.add_css_class("page-head")
        self.pic = Cover(96); top.append(self.pic)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        self.title = label("", css="h1"); self.meta = label("", css="dim")
        acts = wrap_row(); acts.set_margin_top(6)
        acts.append(button("play", "Play all", tip="Play every album by this artist, oldest first", css=("go", "pill"), cb=lambda: self._play(False)))
        acts.append(button("shuffle", "Shuffle tracks", tip="Play now: every track by this artist, all mixed together", css="pill", cb=lambda: self._play(True)))
        acts.append(button("shuffle-albums", "Shuffle albums", tip="Play now: this artist's albums in random order, each one whole, from its first track to its last", css="pill", cb=lambda: self.app.core.play_albums_shuffled(self.app.core.db.albums(artist=self.name), f" by {self.name}")))
        acts.append(button("image", "Find a picture", tip="Look up a picture of this artist online and choose one", css="pill", cb=lambda: app.fetch_artist_art(self.name)))
        acts.append(button("genre", "Genre", tip="Set the genre for all albums by this artist. It is kept in Mewsic's index; your music files are not changed.", css="pill",
                           cb=lambda: app.genre_dialog("artist", self.name)))
        self.chips = wrap_row(6)
        for w in (self.title, self.meta, self.chips, acts):
            v.append(w)
        top.append(v); self.append(top)
        self.grid = AlbumGrid(app); self.append(self.grid)

    def _tracks(self):
        db = self.app.core.db
        return [t for a in db.albums(artist=self.name, order="year")[::-1] for t in db.album_tracks(a["id"])]

    def _play(self, shuffled):
        tr = self._tracks()
        if shuffled:
            random.shuffle(tr)
        self.app.core.play_tracks(tr)

    def show(self, name=None, **_):
        self.name = name
        db = self.app.core.db
        albums = db.albums(artist=name, order="year")[::-1]
        self.title.set_label(name)
        self.meta.set_label(f"{len(albums)} album{'s' if len(albums) != 1 else ''} · {sum(a['ntracks'] for a in albums)} tracks · {fmt_long(sum(a['duration'] for a in albums))}")
        clear(self.chips)
        fams, sts = {}, {}
        for a in albums:
            if a.get("family"):
                fams[a["family"]] = fams.get(a["family"], 0) + 1
                for st in genres.split(a.get("styles")):
                    sts[(a["family"], st)] = sts.get((a["family"], st), 0) + 1
        for fam in sorted(fams, key=lambda f: -fams[f])[:2]:
            self.chips.append(chip_button(fam, f"{fams[fam]} of this artist's {len(albums)} albums are {fam}. Click to see every {fam} album.", cb=lambda fam=fam: self.app.nav("albums", family=fam, style="")))
        for (fam, st) in sorted(sts, key=lambda k: -sts[k])[:4]:
            self.chips.append(chip_button(st, f"{sts[(fam, st)]} of this artist's albums carry the style {st}. Click to see every album of that style.", css="alt",
                                          cb=lambda fam=fam, st=st: self.app.nav("albums", family=fam, style=st)))
        if not fams:
            self.chips.append(chip_button("No genre yet", "Click to set a genre for this artist", css="plain", cb=lambda: self.app.genre_dialog("artist", self.name)))
        ar = next(iter(db.artists(names=[name])), None)
        if ar:
            bind_artist_cover(self.pic, self.app.art, ar)
        self.grid.set_items(albums)

    def refresh(self):
        if self.name:
            self.show(name=self.name)


class ListPage(Gtk.Box):
    """Any flat list of tracks: an auto playlist, one of your playlists, or search results."""
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.args = {}
        self.head = head("")
        self.acts = wrap_row(end=True); self.acts.set_valign(Gtk.Align.CENTER); self.head.append(self.acts)
        self.append(self.head)
        self.list = TrackList(app, kind="plain", show_cover=True, on_activate=lambda pos, it: app.core.play_tracks(self.list.tracks(), start=pos, source=self.key()), menu_fn=self._menu)
        self.b_theme = None
        # search results: artists and albums wrap into as many rows as they need and scroll together with the songs under them
        self.slist = TrackList(app, kind="plain", show_cover=True, header=True, on_activate=lambda pos, it: app.core.play_tracks(self.slist.tracks(), start=pos), menu_fn=self._menu)
        for l in (self.list, self.slist):
            l.set_size_request(-1, 88)         # in the lowest window the list gives up height before the page as a whole has to be scrolled
        self.only = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True)      # results that have no songs: the top section alone
        self.body = Gtk.Stack(vexpand=True)
        for name, w in (("list", self.list), ("slist", self.slist), ("only", self.only)):
            self.body.add_named(w, name)
        self.cur = self.list
        self.append(self.body)

    @staticmethod
    def _flow():
        f = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, min_children_per_line=1, max_children_per_line=12, column_spacing=6, row_spacing=6)
        f.set_margin_start(8); f.set_margin_end(8); f.set_valign(Gtk.Align.START)
        return f

    def _card(self, cover, title, sub, tip, cb, menu):
        b = Gtk.Button(tooltip_text=tip); b.add_css_class("flat"); b.add_css_class("result")
        hb = Gtk.Box(spacing=10); hb.append(cover)
        vb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        vb.append(label(title, css="title", width_chars=20)); vb.append(label(sub, css=("dim", "small"), width_chars=20)); hb.append(vb)
        b.set_child(hb); b.connect("clicked", lambda _b: cb())
        g = Gtk.GestureClick(button=3); g.connect("pressed", lambda _g, _n, x, y: menu(b, x, y)); b.add_controller(g)
        return b

    def _add_cards(self, flow, cards):
        for c in cards:
            flow.append(c); flow.get_last_child().set_focusable(False)

    def _album_card(self, a):
        c = Cover(52, "mini"); bind_album_cover(c, self.app.art, a)
        return self._card(c, a["title"], a["artist"] + (f" · {a['year']}" if a.get("year") else ""), f"{a['title']}\n{a['artist']}" + (f" · {a['year']}" if a.get("year") else "") + f"\n{a['ntracks']} tracks\nClick to open this album, right-click for more", lambda i=a["id"]: self.app.nav("album", id=i),
                          lambda w, x, y: self.app.menu_album(w, a, x, y))

    def _artist_card(self, ar):
        c = Cover(52)
        bind_artist_cover(c, self.app.art, ar)
        n = ar["nalbums"]
        return self._card(c, ar["name"], f"{n} album{'s' if n != 1 else ''}", f"{ar['name']}\n{n} albums, {ar['ntracks']} tracks\nClick to open this artist, right-click for more", lambda nm=ar["name"]: self.app.nav("artist", name=nm),
                          lambda w, x, y: self.app.menu_artist(w, ar, x, y))

    def _results(self, artists, albums, have_songs):
        """The top of a search page: every matching artist and album, in rows that grow with the number of matches."""
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); box.set_margin_bottom(4)
        if artists:
            box.append(label(f"ARTISTS · {len(artists)}", css="section-head"))
            f = self._flow(); self._add_cards(f, [self._artist_card(a) for a in artists]); box.append(f)
        if albums:
            first = 24
            box.append(label(f"ALBUMS · {len(albums)}", css="section-head"))
            f = self._flow(); self._add_cards(f, [self._album_card(a) for a in albums[:first]]); box.append(f)
            if len(albums) > first:
                more = button("down", f"Show the other {len(albums) - first} albums", tip="Add the rest of the matching albums to the rows above", css="pill")
                more.set_halign(Gtk.Align.START); more.set_margin_start(12); more.set_margin_top(6)
                more.connect("clicked", lambda b: (self._add_cards(f, [self._album_card(a) for a in albums[first:]]), b.set_visible(False)))
                box.append(more)
        if have_songs:
            box.append(label("SONGS", css="section-head"))
        return box

    def _menu(self, w, it, x, y):
        extra = []
        if self.args.get("kind") == "playlist" and self.pl and self.pl["kind"] == "manual":
            extra = [None, ("Move up", "up", lambda: self._move(it.n, -1)), ("Move down", "down", lambda: self._move(it.n, 1)), ("Remove from this playlist", "trash", lambda: self._drop(it.n))]
        self.app.menu_tracks(w, [it.d], x, y, extra=extra)

    def _ids(self):
        return [t["id"] for t in self.cur.tracks()]

    def key(self):
        """What the playlist on this page is remembered by; '' for search results."""
        k = self.args.get("kind")
        return f"pl:{self.args['id']}" if k == "playlist" else f"smart:{self.args['id']}" if k == "smart" else ""

    def sync_theme_button(self):
        if self.b_theme is not None:
            from . import themes
            t = (self.app.core.settings.get("playlist_themes") or {}).get(self.key())
            mark_on(self.b_theme, bool(t))
            self.b_theme.set_tooltip_text((f"Theme: {themes.short(t)}. It comes on while this playlist plays. Click to change it." if t in themes.THEMES
                                           else "Give this playlist a theme of its own: it comes on while the playlist plays, and yours comes back after it"))

    def _move(self, n, d):
        ids = self._ids()
        if 0 <= n + d < len(ids):
            ids[n], ids[n + d] = ids[n + d], ids[n]
            self.app.core.db.set_playlist_items(self.pl["id"], ids); self.show(**self.args)

    def _drop(self, n):
        ids = self._ids(); ids.pop(n)
        self.app.core.db.set_playlist_items(self.pl["id"], ids); self.show(**self.args); self.app.core.emit("playlists")

    def show(self, kind="smart", id=None, q=None, reroll=False, **_):
        app, core = self.app, self.app.core
        self.args = {"kind": kind, "id": id, "q": q}
        self.pl = None
        clear(self.acts)
        self.slist.set_header(None); self.only.set_child(None)
        tracks, sub = [], ""
        self.cur = self.slist if kind == "search" else self.list
        if kind == "smart":
            sid, name, hint = next(s for s in SMART if s[0] == id)
            rule = {"kind": id, "n": core.settings.get("random_album_count") if id == "random_albums" else (12 if id == "newest_albums" else 100)}
            tracks = core.smart_tracks(rule, reroll)
            self.head.title.set_label(name); sub = hint
            if id == "loved":
                c = core.db.loved_counts()
                sub = (f"{c['tracks']} hearted track{'s' if c['tracks'] != 1 else ''}, {c['albums']} hearted album{'s' if c['albums'] != 1 else ''}" if tracks
                       else "Nothing has a heart yet. Hover over a track or a cover and click its heart, or use the heart next to the track that is playing")
            if id in ("random", "random_albums", "never"):
                self.acts.append(button("dice", "Roll again", tip="Pick a fresh random selection", css="pill", cb=lambda: self.show(kind, id, reroll=True)))
            self.acts.append(button("save", tip="Keep this exact list as one of your playlists", css="round", cb=lambda: app.save_as_playlist(self._ids(), name)))
        elif kind == "playlist":
            self.pl = core.db.playlist(id)
            if not self.pl:
                return app.back()
            tracks = core.playlist_tracks(id, reroll)
            self.head.title.set_label(self.pl["name"])
            sub = "Auto playlist" if self.pl["kind"] == "smart" else "Playlist"
            if self.pl["kind"] == "smart":
                self.acts.append(button("dice", "Roll again", tip="Fill this auto playlist again by its rule", css="pill", cb=lambda: self.show(kind, id, reroll=True)))
            self.acts.append(button("more", tip="Rename, export or delete this playlist", css="round", cb=None))
            self.acts.get_last_child().connect("clicked", lambda b: Menu(b, [
                ("Rename", "note", lambda: app.ask_text("Rename playlist", self.pl["name"], lambda n: (core.db.rename_playlist(id, n), core.emit("playlists"), self.show(**self.args)))),
                ("Save as .m3u file...", "save", lambda: app.export_m3u(self.cur.tracks(), self.pl["name"])),
                None, ("Delete this playlist", "trash", lambda: app.confirm(f"Delete the playlist {self.pl['name']}? Your music files are not touched.", lambda: (core.db.delete_playlist(id), app.forget_playlist(id), core.emit("playlists"), app.nav("albums"))))]))
        elif kind == "search":
            tracks = core.db.search_tracks(q, 300)
            albums = core.db.albums(search=q, limit=400)
            artists = core.db.artists(search=q)[:60]
            self.head.title.set_label(f"Search: {q}")
            sub = f"{len(artists)} artist{'s' if len(artists) != 1 else ''}, {len(albums)} album{'s' if len(albums) != 1 else ''}"
            res = self._results(artists, albums, bool(tracks))
            if tracks:
                self.slist.set_header(res)
            else:
                self.only.set_child(res)
        self.b_theme = None
        if kind != "search":
            self.b_theme = button("theme", tip="", css="round", cb=lambda: app.playlist_theme_popover(self.b_theme, self.key(), self.head.title.get_label()))
            last = self.acts.get_last_child()
            self.acts.insert_child_after(self.b_theme, last.get_prev_sibling() if last is not None else None)
            self.sync_theme_button()
        dur = sum(t.get("duration") or 0 for t in tracks)
        none = " · no songs match" if kind == "search" else ("" if kind == "smart" and id == "loved" else " · nothing here yet")
        self.head.sub.set_label(f"{sub} · {len(tracks)} tracks · {fmt_long(dur)}" if tracks else (sub + none if sub else "Nothing found"))
        self.acts.prepend(button("plus", tip="Add all of these to the end of the queue", css="round", cb=lambda: (core.enqueue(self.cur.tracks()), core.notify(f"Added {len(self.cur.tracks())} tracks to the queue", "ok", core.undo_offer()))))
        self.acts.prepend(button("play", "Play", tip="Play this list from the top", css=("go", "pill"), cb=lambda: core.play_tracks(self.cur.tracks(), source=self.key())))
        for w in (self.acts.get_first_child(), self.acts.get_first_child().get_next_sibling()):
            w.set_sensitive(bool(tracks))               # (the page is shown anew whenever something comes into the list or leaves it)
        self.cur.set_tracks(tracks)
        (self.slist if self.cur is self.list else self.list).set_tracks([])
        self.body.set_visible_child_name("only" if kind == "search" and not tracks else ("slist" if kind == "search" else "list"))
        if kind == "search" and q != getattr(self, "_last_q", None):    # a new search starts at its top, where the artists and albums are
            def top():
                self.slist.get_vadjustment().set_value(0)
                return False
            GLib.idle_add(top); GLib.timeout_add(60, top)
        self._last_q = q if kind == "search" else None
        self.mark()

    def mark(self):
        it = self.app.core.current()
        self.cur.set_current(it["t"]["id"] if it else None)

    def set_loved(self, kind, id_, at):
        if kind == "track":
            self.list.set_loved(id_, at); self.slist.set_loved(id_, at)
        # Favorites on screen: a new heart shows up at once. A removed one keeps its row until the list is opened again,
        # so a slip of the mouse can be undone on the spot.
        if at is not None and self.args and self.args.get("kind") == "smart" and self.args.get("id") == "loved" and self.get_mapped():
            self.show(**self.args)

    def refresh(self):
        if self.args:
            self.show(**self.args)


class QueuePage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        core = app.core
        self.head = head("Queue")
        acts = wrap_row(end=True); acts.set_valign(Gtk.Align.CENTER)
        acts.append(button("dice", "Add random albums", tip="Pick a few albums at random from your library and add them, whole, to the end of the queue", css="pill", cb=lambda: core.play_random_albums(append=True)))
        acts.append(button("shuffle", "Shuffle tracks", tip="Mix all tracks still to come, once.\nThe track playing now is not touched.", css="pill", cb=lambda: core.shuffle_queue(False)))
        acts.append(button("shuffle-albums", "Shuffle albums", tip="Put the albums still to come in a random order, once.\nEach album stays whole and plays from its first track to its last. The album playing now is finished first.", css="pill", cb=lambda: core.shuffle_queue(True)))
        self.b_undo = button("undo", tip="", css="round", cb=core.undo); acts.append(self.b_undo)
        acts.append(button("save", tip="Save the queue as a playlist", css="round", cb=lambda: app.save_as_playlist([i["t"]["id"] for i in core.shown()], "Queue")))
        acts.append(button("clear", tip="Clear the queue: takes every track off this list and stops. Nothing is deleted, your music files stay where they are, and Undo brings the list back.", css="round", cb=core.clear))
        self.endless = Gtk.DropDown.new_from_strings(["When the queue ends: stop", "When the queue ends: add a random album", "When the queue ends: add random tracks"])
        named_choice(self.endless, "Queue")
        self.endless.set_tooltip_text("Keep going: what Mewsic does when the queue runs out")
        self.endless.set_selected(["off", "album", "tracks"].index(core.settings.get("endless")))
        self.endless.connect("notify::selected", lambda d, _p: core.settings.set("endless", ["off", "album", "tracks"][d.get_selected()]))
        acts.append(self.endless)
        self.head.append(acts); self.append(self.head)
        # one line under the heading: how a track is moved, and what a move changes (the queue itself, or with Shuffle on only the shuffled order)
        self.note = Gtk.Box(spacing=8); self.note.add_css_class("queue-note")
        self.note_icon = icon("shuffle", 13); self.note_icon.set_valign(Gtk.Align.START); self.note_icon.set_margin_top(2)
        self.note_text = label("", css=("dim", "small"), wrap=True); self.note_text.set_hexpand(True)
        self.b_keep = button(text="Keep this order", tip="Make the order you see here the queue's own, and switch Shuffle off.\nNothing moves. It only stays this way, and from then on a move changes the queue itself.", cb=core.keep_order)
        self.b_keep.set_valign(Gtk.Align.CENTER)
        for w in (self.note_icon, self.note_text, self.b_keep):
            self.note.append(w)
        self.append(self.note)
        self.list = TrackList(app, kind="queue", show_cover=True, on_activate=lambda pos, it: core.play_qid(it.key), menu_fn=self._menu,
                              on_move=lambda key, before: (core.move_before(key, before), self.list.select_key(key)), on_key=self._key)
        self.list.set_size_request(-1, 88)     # in the lowest window the list gives up height before the page as a whole has to be scrolled
        self.empty = label("The queue is empty.\nPick an album, or press Play for a few random albums.", css="empty", xalign=0.5, wrap=True); self.empty.set_justify(Gtk.Justification.CENTER); self.empty.set_vexpand(True)
        self.stack = Gtk.Stack(); self.stack.add_named(self.list, "list"); self.stack.add_named(self.empty, "empty"); self.append(self.stack)
        core.connect("queue", lambda *_: self.refresh())

    def _menu(self, w, it, x, y):
        core = self.app.core
        i, c = core.shown_index(it.key), core.shown_index(core.cur)
        mixed = bool(core.settings.get("shuffle"))
        keep = lambda: self.list.select_key(it.key, focus=False)
        nxt = f"{it.d.get('title') or 'The track'} plays right after the track that is playing now." + (" That changes the shuffled order only." if mixed else "")
        self.app.menu_tracks(w, [it.d], x, y, queue=False, extra=[None, ("Play this now", "play", lambda: core.play_qid(it.key))]
            + (["SHUFFLE IS ON: A MOVE CHANGES THE SHUFFLED ORDER ONLY"] if mixed else [])
            + [("Move up  (Alt+Up)", "up", lambda: (core.move(it.key, i - 1), keep())), ("Move down  (Alt+Down)", "down", lambda: (core.move(it.key, i + 1), keep())),
               ("Play right after the current track", "next", lambda: (core.move(it.key, c + (0 if i < c else 1), say=nxt), keep())),
               ("Remove from the queue  (Delete)", "close", lambda: core.remove([it.key]))])

    def _key(self, keyval, state, it):
        """Keys in the list: Alt+Up and Alt+Down move the selected track, Delete takes it out of the queue."""
        mods = state & (Gdk.ModifierType.CONTROL_MASK | Gdk.ModifierType.ALT_MASK | Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.SUPER_MASK)
        if it is None:
            return False
        core = self.app.core
        i = core.shown_index(it.key)
        if mods == Gdk.ModifierType.ALT_MASK and keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up, Gdk.KEY_Down, Gdk.KEY_KP_Down):
            core.move(it.key, i + (-1 if keyval in (Gdk.KEY_Up, Gdk.KEY_KP_Up) else 1))
            self.list.select_key(it.key)
            return True
        if not mods and keyval in (Gdk.KEY_Delete, Gdk.KEY_KP_Delete):
            core.remove([it.key])
            self.list.select_index(i)
            return True
        return False

    def _sync_edit(self):
        """The Undo button and the line under the heading."""
        core = self.app.core
        what, mixed = core.undo_what(), bool(core.settings.get("shuffle"))
        self.b_undo.set_sensitive(bool(what))
        self.b_undo.set_tooltip_text(f"Undo {what}  (Ctrl+Z)" if what else "Undo: takes back the last change you made to the queue (a move, a removal, an addition, Clear, a shuffle).\nThere is nothing to undo right now.")
        self.note.set_visible(bool(core.items))
        self.note_icon.set_visible(mixed); self.b_keep.set_visible(mixed)
        keep_going = ["off", "album", "tracks"].index(core.settings.get("endless") or "off")
        if self.endless.get_selected() != keep_going:          # chosen in Settings meanwhile: the list here says the same
            self.endless.set_selected(keep_going)
        how = "Drag a track to move it, or select it and press Alt+Up or Alt+Down. "
        self.note_text.set_label(how + ("Shuffle is on: a move changes only this shuffled order, and the queue's own order comes back when Shuffle goes off." if mixed else
                                        "Shuffle is off: a move changes the queue itself."))

    def show(self, **_):
        GLib.idle_add(self._shown)

    def _shown(self):
        self.refresh()
        if self.app.core.cur is not None:
            GLib.idle_add(self.list.scroll_to_key, self.app.core.cur)
        return False

    def refresh(self):
        core = self.app.core
        if self.app.stack.get_visible_child() is not self:   # rebuilt when the page is opened instead
            self._stale = True
            return
        self._stale = False
        items = core.shown()
        tracks, keys = [i["t"] for i in items], [i["qid"] for i in items]
        if items and self.list.store.get_n_items():         # an edit of the list that is showing: the rows that stay keep their places on screen
            self.list.update(tracks, keys)
        else:
            self.list.set_tracks(tracks, keys=keys)
        self._sync_edit()
        dur = sum(i["t"].get("duration") or 0 for i in items)
        self.head.sub.set_label(f"{len(items)} tracks · {fmt_long(dur)}" + (" · shuffled order" if core.settings.get("shuffle") and items else "") if items else "Nothing queued")
        self.stack.set_visible_child_name("list" if items else "empty")
        self.mark()

    def mark(self):
        self.list.set_current(self.app.core.cur)

    def set_loved(self, kind, id_, at):
        if kind == "track":
            self.list.set_loved(id_, at)
