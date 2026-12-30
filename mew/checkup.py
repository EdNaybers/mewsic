"""Library check-up: the albums that lack a cover, a year or a genre, in one list, each with the way to put it right."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gio, GLib, GObject, Gdk
from . import plat
from .views import head
from .widgets import label, button, mark_on, wrap_row, Cover, bind_album_cover, unbind_cover, named

KINDS = (("all", "Everything"), ("cover", "No cover"), ("year", "No year"), ("genre", "No genre"))
WORDS = {"cover": "no cover", "year": "no year", "genre": "no genre"}


def gaps(db):
    """[(album, what it lacks)] for every album that lacks something, by artist."""
    out = []
    for a in db.q("SELECT * FROM albums WHERE art_src IS NULL OR year IS NULL OR year<1000 OR family IS NULL OR family='' ORDER BY sort COLLATE NOCASE, year, title COLLATE NOCASE"):
        out.append((a, [k for k, lacks in (("cover", a["art_src"] is None), ("year", not a["year"] or a["year"] < 1000), ("genre", not a["family"])) if lacks]))
    return out


class Gap(GObject.GObject):
    def __init__(self, album, lacks):
        super().__init__()
        self.album, self.lacks = album, lacks


class CheckupPage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app, core = app, app.core
        self.kind, self.rows = "all", []
        self.head = head("Library check-up")
        self.head.sub.set_wrap(True); self.head.sub.set_ellipsize(0); self.append(self.head)
        bar = wrap_row(); bar.set_margin_start(12); bar.set_margin_end(12); bar.set_margin_bottom(8)
        self.tabs = {}
        for k, text in KINDS:
            b = button(text=text, css="pill", cb=lambda k=k: self.pick(k)); self.tabs[k] = b; bar.append(b)
        self.b_covers = button("download", "Look for all missing covers", tip="Search online for a cover for every album that has none. Only artist and album names are sent, and only confident matches are used.", css="pill", cb=self._covers)
        self.b_genres = button("search", "Look genres up online", tip="Opens the Genres page, where the lookup for albums without a genre is started and reviewed", css="pill", cb=lambda: app.nav("genres", tab="open"))
        bar.append(self.b_covers); bar.append(self.b_genres); self.append(bar)
        self.store = Gio.ListStore(item_type=Gap)
        f = Gtk.SignalListItemFactory(); f.connect("setup", self._setup); f.connect("bind", self._bind); f.connect("unbind", self._unbind)
        self.view = Gtk.ListView(model=Gtk.NoSelection(model=self.store), factory=f, single_click_activate=True)
        self.view.connect("activate", lambda _v, i: app.nav("album", id=self.store.get_item(i).album["id"]))
        self.none = label("", css="empty", xalign=0.5, wrap=True); self.none.set_justify(Gtk.Justification.CENTER); self.none.set_vexpand(True)
        self.stack = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.stack.add_named(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.view, vexpand=True), "list"); self.stack.add_named(self.none, "none")
        self.append(self.stack)
        self._due = 0
        for sig in ("library", "art", "genres"):
            core.connect(sig, lambda *_: self.refresh())

    def show(self, kind=None, **_):
        if kind:
            self.kind = kind
        self._read()

    def pick(self, kind):
        self.kind = kind
        self._fill()

    def refresh(self):
        """Something was put right, here or elsewhere: read again in a moment, if this page is what is looked at."""
        if self.app.stack.get_visible_child() is self and not self._due:
            def go():
                self._due = 0
                self._read()
                return False
            self._due = GLib.timeout_add(250, go)

    def redo(self):
        self.refresh()

    def _read(self):
        self.rows = gaps(self.app.core.db)
        self._fill()

    def _fill(self):
        n = {k: sum(k in l for _a, l in self.rows) for k in WORDS}
        total = self.app.core.db.val("SELECT COUNT(*) FROM albums") or 0
        self.head.sub.set_label(f"{total:,} albums looked at. " + (f"{len(self.rows):,} lack something: {n['cover']:,} a cover, {n['year']:,} a year, {n['genre']:,} a genre." if self.rows else "None lacks a cover, a year or a genre."))
        for k, text in KINDS:
            b = self.tabs[k]; b.set_label(f"{text}  {len(self.rows) if k == 'all' else n[k]:,}"); mark_on(b, k == self.kind)
        self.b_covers.set_visible(n["cover"] > 0 and self.kind in ("all", "cover")); self.b_genres.set_visible(n["genre"] > 0 and self.kind in ("all", "genre"))
        want = [Gap(a, l) for a, l in self.rows if self.kind == "all" or self.kind in l]
        # only what changed is replaced, so that the list stays where it was scrolled to while its rows are put right one by one
        have = [self.store.get_item(i) for i in range(self.store.get_n_items())]
        same = lambda x, y: x.album["id"] == y.album["id"] and x.lacks == y.lacks and x.album["title"] == y.album["title"] and x.album["art_ver"] == y.album["art_ver"]
        i = 0
        while i < min(len(have), len(want)) and same(have[i], want[i]):
            i += 1
        j = 0
        while j < min(len(have), len(want)) - i and same(have[-1 - j], want[-1 - j]):
            j += 1
        self.store.splice(i, len(have) - i - j, want[i:len(want) - j])
        self.none.set_label("Nothing here: " + ("every album has a cover, a year and a genre." if self.kind == "all" else f"every album has a {self.kind}."))
        self.stack.set_visible_child_name("list" if want else "none")

    def _covers(self):
        from .fetchui import BulkArt
        if not BulkArt.running:
            BulkArt(self.app)

    # ---- rows
    def _setup(self, _f, li):
        r = Gtk.Box(spacing=12); r.add_css_class("gap-row")
        r.cover = Cover(44, "mini"); r.append(r.cover)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, valign=Gtk.Align.CENTER, hexpand=True)
        r.title = label("", css="title"); r.sub = label("", css=("dim", "small")); v.append(r.title); v.append(r.sub); r.append(v)
        r.chip = label("", css=("chip", "plain")); r.chip.set_valign(Gtk.Align.CENTER); r.append(r.chip)
        app, core = self.app, self.app.core
        r.b = {"cover": button("image", tip="Find a cover online", css=("flat", "round"), cb=lambda: app.fetch_album_art(r.gap.album)),
               "genre": button("genre", tip="Give it a genre", css=("flat", "round"), cb=lambda: app.genre_dialog("album", r.gap.album)),
               "year": button("folder", tip=f"Show its files in {plat.FILES}. Mewsic reads the year from the files' tags and never writes to them: add it there with a tag editor, and it shows here after the next library check.",
                              css=("flat", "round"), cb=lambda: self._files(r.gap.album))}
        for b in r.b.values():
            b.set_valign(Gtk.Align.CENTER); r.append(b)
        li.set_child(r)

    def _files(self, a):
        p = self.app.core.db.val("SELECT path FROM tracks WHERE album_id=? ORDER BY discno, trackno LIMIT 1", (a["id"],))
        if p:
            self.app.open_folder(p, reveal=True)

    def _bind(self, _f, li):
        r, g = li.get_child(), li.get_item()
        r.gap, a = g, g.album
        r.title.set_label(a["title"] or ""); r.sub.set_label(" · ".join(x for x in (a["artist"], str(a["year"]) if a["year"] else "", f"{a['ntracks']} track{'s' if a['ntracks'] != 1 else ''}") if x))
        r.chip.set_label(", ".join(WORDS[k] for k in g.lacks))
        for k, b in r.b.items():
            b.set_visible(k in g.lacks)
        li.set_accessible_label(f"{a['title']} by {a['artist']}: {r.chip.get_label()}")
        bind_album_cover(r.cover, self.app.art, a)

    def _unbind(self, _f, li):
        unbind_cover(li.get_child().cover)
