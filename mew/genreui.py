"""The Genres page (overview, lookup results to review, artists without a genre) and the small window for setting a genre by hand."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib, Pango
from . import genres
from .widgets import mark_on, named, named_choice, wrap_row, CardsLayout, zpx, label, button, clear, chip_button
from .views import head

TABS = [("overview", "Overview"), ("review", "To review"), ("open", "Without a genre")]


class GenreDialog:
    """Set the genre of one album or of every album by an artist. Kept in Mewsic's index only."""
    def __init__(self, app, kind, target):
        self.app, db = app, app.core.db
        if kind == "album":
            self.album = target
            self.artist = target["artist"] if genres.artist_key(target["artist"]) else None
            name = target["title"]
            fam, sts = target.get("family") or "", genres.split(target.get("styles"))
        else:
            self.album, self.artist, name = None, target, target
            rows = db.q("SELECT family, styles FROM albums WHERE artist=? AND family<>''", (target,))
            best = max(set((r["family"], r["styles"]) for r in rows), key=lambda fs: sum(1 for r in rows if (r["family"], r["styles"]) == fs)) if rows else ("", "")
            fam, sts = best[0], genres.split(best[1])
        self.n_artist = db.val("SELECT COUNT(*) FROM albums WHERE artist=?", (self.artist,)) if self.artist else 0
        w, box = app.dialog("Set the genre", 560)
        self.w = w
        box.append(label(f"Genre for {name}", css="h2", wrap=True))
        box.append(label("Kept in Mewsic's index. Your music files are not changed, and you can take the setting back at any time.", css=("dim", "small"), wrap=True))
        self.scope = None
        if self.album is not None and self.artist:
            self.scope = Gtk.DropDown.new_from_strings([f"This album only", f"All {self.n_artist} album{'s' if self.n_artist != 1 else ''} by {self.artist}"])
            named_choice(self.scope, "Applies to")
            self.scope.set_tooltip_text("An album's own setting beats the artist's, so one odd album can differ from the rest.")
            self.scope.connect("notify::selected", lambda *_: self._sync_remove())
            self._row(box, "Applies to", self.scope)
        elif self.artist:
            box.append(label(f"Applies to all {self.n_artist} album{'s' if self.n_artist != 1 else ''} by this artist, whatever their files' tags say. "
                             "One album can still be set differently from its own page.", css=("dim", "small"), wrap=True))
        self.fams = genres.families()
        self.family = Gtk.DropDown.new_from_strings(["Choose a family"] + self.fams)
        self.family.set_selected(self.fams.index(fam) + 1 if fam in self.fams else 0)
        self.family.connect("notify::selected", lambda *_: self._suggest())
        self._row(box, "Family", self.family)
        self.styles = Gtk.Entry(text=", ".join(sts[:5]), placeholder_text="Styles, with commas: Doom Metal, Gothic Metal", activates_default=True, hexpand=True)
        self.styles.add_css_class("boxy")
        named_choice(self.family, "Genre family"); named(self.styles, "Styles")
        self.styles.set_tooltip_text("Up to five styles inside the family, most fitting first. Leave empty for the family alone.\nSpellings are tidied: 'goth metal' becomes Gothic Metal.")
        self._row(box, "Styles", self.styles)
        self.hint = label("Click a style to add it or take it away. The first ones are those your library already uses.", css=("dim", "small"), wrap=True)
        box.append(self.hint)
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=5, min_children_per_line=2, row_spacing=6, column_spacing=6, homogeneous=False)
        self.sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, min_content_height=150, max_content_height=210, propagate_natural_height=True, child=self.flow)
        box.append(self.sc)
        row = Gtk.Box(spacing=8)
        self.remove = button("trash", "Remove my setting", tip="Take the hand-made setting back. The genre is then worked out again from the tags, the artist's other albums or an online lookup.",
                             cb=self._clear)
        row.append(self.remove)
        sp = Gtk.Box(hexpand=True); row.append(sp)
        row.append(button(text="Cancel", cb=w.close))
        okb = button(text="Save", css="go", cb=self._save); row.append(okb)
        box.append(row)
        w.set_default_widget(okb)
        self._suggest(); self._sync_remove()
        w.present()

    def _row(self, box, text, widget):
        r = Gtk.Box(spacing=12)
        l = label(text); l.set_size_request(90, -1)
        r.append(l); widget.set_hexpand(True); r.append(widget); box.append(r)

    def _for_artist(self):
        return self.album is None or (self.scope is not None and self.scope.get_selected() == 1)

    def _sync_remove(self):
        db = self.app.core.db
        if self._for_artist():
            has = bool(self.artist and db.q1("SELECT 1 FROM artist_genre WHERE akey=? AND src='manual'", (genres.artist_key(self.artist),)))
        else:
            has = bool(db.q1("SELECT 1 FROM album_genre WHERE key=? AND src='manual'", (self.album["key"],)))
        self.remove.set_visible(has)

    def _fam(self):
        i = self.family.get_selected()
        return self.fams[i - 1] if i > 0 else ""

    def _current(self):
        return genres.parse_styles(self.styles.get_text(), self._fam())

    def _suggest(self):
        clear(self.flow)
        fam = self._fam()
        self.hint.set_visible(bool(fam)); self.sc.set_visible(bool(fam))
        if not fam:
            return
        have = [s["name"] for s in self.app.core.db.styles(fam)]              # the ones your library already uses come first
        names = have + [s for s in genres.styles_of(fam) if s not in have]
        for st in names[:60]:
            c = chip_button(st, "In your library already" if st in have else None, css="alt" if st in have else "plain", cb=lambda st=st: self._toggle(st))
            c.set_halign(Gtk.Align.START)
            self.flow.append(c)

    def _toggle(self, st):
        cur = self._current()
        (cur.remove(st) if st in cur else cur.append(st))
        self.styles.set_text(", ".join(cur[:5]))

    def _save(self):
        fam = self._fam()
        if not fam:
            return self.app.core.notify("Choose a family first, for example Metal or Classical.", "warn", line=True)
        sts = self._current()
        self.w.close()
        if self._for_artist():
            self.app.core.set_genre("artist", self.artist, fam, sts)
        else:
            self.app.core.set_genre("album", self.album, fam, sts)

    def _clear(self):
        self.w.close()
        if self._for_artist():
            self.app.core.set_genre("artist", self.artist, None, None)
        else:
            self.app.core.set_genre("album", self.album, None, None)


class GenresPage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app, core = app, app.core
        self.head = head("Genres")
        self.head.sub.set_wrap(True); self.head.sub.set_ellipsize(Pango.EllipsizeMode.NONE); self.head.sub.set_xalign(0)
        self.b_look = button("search", "Look up online", css=("go", "pill"), cb=self._look)
        self.b_look.set_valign(Gtk.Align.CENTER)
        self.b_more = button("more", tip="More: look again for the artists that were not found, work all genres out again", css="round")
        self.b_more.set_valign(Gtk.Align.CENTER)
        self.b_more.connect("clicked", lambda b: self._more(b))
        self.b_look.get_child().get_last_child().set_ellipsize(Pango.EllipsizeMode.END)
        self.head.sub.set_lines(3); self.head.sub.set_ellipsize(Pango.EllipsizeMode.END)         # in a small window the hover text has the rest
        self.head.append(self.b_look); self.head.append(self.b_more)
        self.append(self.head)
        tabs = wrap_row(); tabs.set_margin_start(12); tabs.set_margin_end(12); tabs.set_margin_bottom(8)
        self.tabs = {}
        for key, text in TABS:
            b = button(text=text, css="pill", cb=lambda key=key: self.set_tab(key))
            self.tabs[key] = b; tabs.append(b)
        self.append(tabs)
        self.progress = named(Gtk.ProgressBar(visible=False), "Progress of the genre lookup"); self.progress.set_margin_start(14); self.progress.set_margin_end(14); self.progress.set_margin_bottom(6)
        self.append(self.progress)
        self.stack = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        # overview: family cards
        self.cards = Gtk.Box(valign=Gtk.Align.START); self.cards.set_layout_manager(CardsLayout(lambda: zpx(300)))
        for m in ("start", "end", "bottom"):
            getattr(self.cards, f"set_margin_{m}")(12)
        self.stack.add_named(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.cards), "overview")
        # review: lookup results
        rv = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        bar = Gtk.Box(spacing=8); bar.set_margin_start(12); bar.set_margin_end(12)
        self.rv_text = label("", css="dim", wrap=True); self.rv_text.set_hexpand(True); bar.append(self.rv_text)
        self.b_all = button(text="Tick all", tip="Tick every result, the unsure ones too", css="pill", cb=lambda: self._tick(True))
        bar.set_valign(Gtk.Align.START)
        acts = wrap_row(end=True); acts.set_valign(Gtk.Align.CENTER); acts.append(self.b_all)
        self.b_none = button(text="Untick all", css="pill", cb=lambda: self._tick(False)); acts.append(self.b_none)
        self.b_drop = button("trash", "Discard the unticked", tip="Throw away the results that are not ticked. Those artists stay as they are and are not offered again.", css="pill", cb=lambda: self._decide(False)); acts.append(self.b_drop)
        self.b_save = button("check", "Save the ticked", tip="Give the ticked artists' albums the genres shown. Kept in Mewsic's index; your music files are not changed.", css=("go", "pill"), cb=lambda: self._decide(True)); acts.append(self.b_save)
        bar.append(acts)
        for w in (self.b_all, self.b_none, self.b_drop, self.b_save):
            w.set_valign(Gtk.Align.CENTER)
        rv.append(bar)
        self.rv_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE); self.rv_list.add_css_class("plainlist")
        self.rv_empty = label("", css="empty", xalign=0.5, wrap=True); self.rv_empty.set_justify(Gtk.Justification.CENTER); self.rv_empty.set_vexpand(True)
        self.rv_stack = Gtk.Stack(vexpand=True, hhomogeneous=False, vhomogeneous=False)
        self.rv_stack.add_named(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.rv_list, vexpand=True), "list"); self.rv_stack.add_named(self.rv_empty, "empty")
        rv.append(self.rv_stack)
        self.stack.add_named(rv, "review")
        # without a genre
        op = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        self.op_text = label("", css="dim", wrap=True); self.op_text.set_margin_start(12); self.op_text.set_margin_end(12); op.append(self.op_text)
        self.op_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.NONE); self.op_list.add_css_class("plainlist")
        op.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.op_list, vexpand=True))
        self.stack.add_named(op, "open")
        self.append(self.stack)
        self.tab = "overview"
        self.checks = {}
        self._stale = True
        self._tabs_css()

    # ---- plumbing
    def show(self, tab=None, **_):
        if tab:
            self.tab = tab
        self._fill()

    def refresh(self):
        if self.app.stack.get_visible_child() is self:
            self._fill()
        else:
            self._stale = True

    def on_genres(self):
        """The lookup moved on or its results changed."""
        if self.app.stack.get_visible_child() is self:
            at = self.app.core.lookup_at
            self._head()
            if at is None:                     # finished or results decided: the lists changed
                self._fill()

    def set_tab(self, key):
        self.tab = key
        self._fill()

    def _tabs_css(self):
        for k, b in self.tabs.items():
            mark_on(b, k == self.tab)

    # ---- actions
    def _look(self):
        core = self.app.core
        if core.lookup and core.lookup.running:
            return core.stop_genre_lookup()
        cands = genres.lookup_candidates(core.db)
        n = len(cands)
        if not n:
            return core.notify("No artists left to look up. The ... button beside this one can look again for the ones not found before.", "ok", line=True)
        late = sum(1 for c in cands if c["late"])
        w, box = self.app.dialog("Look up genres online", 480)
        self._last_look = w
        box.append(label(f"Look up {n} artist{'s' if n != 1 else ''} at MusicBrainz?", css="h2"))
        box.append(label((f"{late} of them come{'s' if late == 1 else ''} first: MusicBrainz was too busy to answer for {'it' if late == 1 else 'them'} last time. " if late else "")
                         + "MusicBrainz allows one request a second, and turns requests away when it is overloaded. Mewsic keeps to that limit, slows down when it is turned away, "
                         "and tries those artists again at the end.\n\nOnly the artist names are sent. You can keep using Mewsic and stop at any time; what was found so far is kept. "
                         "Nothing is saved until you tick results on the 'To review' tab.", wrap=True))
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        def go(**k):
            w.close(); core.start_genre_lookup(**k)
        def few():
            w.close(); core.settings.set("lookup_few", True)
            core.notify("Mewsic now asks about ten artists every half hour while it is open, beginning with the first ten. What it finds collects on the 'To review' tab. Switch it off with the ... button on this page or in Settings.", "ok")
        first = None
        for text, tip, cb, on in ((f"All {n} now, about {genres.lookup_minutes(n)} min" if n > 1 else "Look it up now", "One long run in the background", lambda: go(), True),
                                  (f"Only the {late} that failed before, about {genres.lookup_minutes(late)} min", "Leaves the others for later", lambda: go(only_late=True), 0 < late < n),
                                  (f"The first 25, about {genres.lookup_minutes(25)} min", "A short run. Press the button again for the next 25.", lambda: go(limit=25), n > 25),
                                  ("A few at a time, by itself", "Ten artists every half hour while Mewsic is open, until none are left", few, n > 10 and not core.settings.get("lookup_few"))):
            if on:
                b = button(text=text, tip=tip, css="go" if first is None else (), cb=cb); first = first or b; col.append(b)
        col.append(button(text="Cancel", cb=w.close))
        box.append(col); w.set_default_widget(first); w.present(); first.grab_focus()

    def _more(self, b):
        from .widgets import Menu
        core = self.app.core
        c = genres.lookup_counts(core.db)
        few = core.settings.get("lookup_few")
        e = []
        if c["failed"] and not (core.lookup and core.lookup.running):
            e.append((f"Try the {c['failed']} artist{'s' if c['failed'] != 1 else ''} again that failed", "clock", lambda: core.start_genre_lookup(only_late=True)))
        e.append((f"Look again for the {c['unknown'] + c['failed'] + c['rejected']} artists not found or discarded before", "refresh", lambda: core.start_genre_lookup(again=True)))
        e.append(("Stop looking up a few at a time by itself" if few else "Look up a few at a time, by itself", "clock", lambda: (core.settings.set("lookup_few", not few),
                  core.notify("Mewsic no longer looks genres up by itself." if few else "Mewsic now asks about ten artists every half hour while it is open. What it finds waits on the 'To review' tab.", "ok"))))
        e.append(("Work all genres out again from tags and settings", "sparkle", lambda: core.refresh_genres(then=lambda n: core.notify(f"Genres worked out again: {n} album{'s' if n != 1 else ''} changed.", "ok"))))
        Menu(b, e, None, None)

    def _tick(self, on):
        for c in self.checks.values():
            c.set_active(on)

    def _decide(self, accept):
        keys = [k for k, c in self.checks.items() if c.get_active() == accept]
        if not keys:
            return self.app.core.notify("Nothing is ticked." if accept else "Everything is ticked, so there is nothing to discard.", "info", line=True)
        self.app.core.decide_lookups(keys, accept)

    # ---- content
    def _head(self):
        core, db = self.app.core, self.app.core.db
        src = db.genre_sources(); total = sum(src.values()); have = total - src.get("", 0)
        parts = [f"{src.get('tags', 0)} from your files' tags", f"{src.get('artist', 0) + src.get('artist1', 0)} filled in from the same artist's other albums"]
        if src.get("online"):
            parts.append(f"{src['online']} looked up online")
        if src.get("guess"):
            parts.append(f"{src['guess']} guessed classical")
        if src.get("manual"):
            parts.append(f"{src['manual']} set by you")
        self.head.sub.set_label((f"{have} of {total} albums have a genre ({round(100 * have / total) if total else 0}%): " + ", ".join(parts) + f". {src.get('', 0)} have none yet. "
                                 "All of this lives in Mewsic's index; your music files are not changed.") if total else "Nothing in the library yet")
        at = core.lookup_at
        running = bool(core.lookup and core.lookup.running)
        n = len(genres.lookup_candidates(db)) if not running else 0
        lab, ico = self.b_look.get_child().get_last_child(), self.b_look.get_child().get_first_child()
        if running:
            lab.set_label("Stop the lookup"); ico.set_from_icon_name("mew-close-symbolic")
            self.b_look.set_tooltip_text("Stop after the artist being asked about now. What was found so far is kept for review.")
            self.b_look.remove_css_class("go")
        else:
            lab.set_label(f"Look up {n} artist{'s' if n != 1 else ''} online" if n else "Nothing left to look up"); ico.set_from_icon_name("mew-search-symbolic")
            self.b_look.set_tooltip_text("Ask MusicBrainz for the genres of artists whose albums have no genre, a genre resting on a single tagged album, or a family without styles.\n"
                                         "Only artist names are sent. Results are shown for review first; nothing is saved until you tick it.")
            (self.b_look.add_css_class if n else self.b_look.remove_css_class)("go")
        self.progress.set_visible(running)
        if running and at:
            self.progress.set_fraction(at[0] / max(1, at[1]))
            self.progress.set_tooltip_text(f"{at[0]} of {at[1]} artists asked" + (f"; now: {at[2]}" if at[2] else "") + (f". {core.lookup_note}" if core.lookup_note else ""))
        w = genres.lookup_counts(db)["waiting"]
        no = len(genres.open_artists(db))
        for key, text in TABS:
            n_ = {"review": w, "open": no}.get(key)
            self.tabs[key].get_child().set_label(text + (f"  ({n_})" if n_ else ""))
        self._tabs_css()

    def _fill(self):
        self._stale = False
        self._head()
        self.stack.set_visible_child_name(self.tab)
        getattr(self, "_fill_" + self.tab)()

    def _fill_overview(self):
        db = self.app.core.db
        clear(self.cards)
        for f in db.families():
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); card.add_css_class("card"); card.add_css_class("genre-card")
            top = Gtk.Button(); top.add_css_class("flat"); top.add_css_class("card-title")
            tb = Gtk.Box(spacing=8)
            tb.append(label(f["name"], css="h2")); cnt = label(f"{f['nalbums']} album{'s' if f['nalbums'] != 1 else ''}", css="dim"); cnt.set_hexpand(True); cnt.set_xalign(1.0); tb.append(cnt)
            top.set_child(tb); top.set_tooltip_text(f"Show the {f['nalbums']} {f['name']} albums on the album wall")
            top.connect("clicked", lambda _b, fam=f["name"]: self.app.nav("albums", family=fam, style=""))
            card.append(top)
            sts = db.styles(f["name"])
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=2, min_children_per_line=1, row_spacing=5, column_spacing=5, homogeneous=False, valign=Gtk.Align.START)
            for st in sts[:8]:
                c = chip_button(f"{st['name']}  {st['nalbums']}", f"Show the {st['nalbums']} albums of the style {st['name']}", css="alt",
                                cb=lambda fam=f["name"], st=st["name"]: self.app.nav("albums", family=fam, style=st))
                c.set_halign(Gtk.Align.START)
                flow.append(c)
            if len(sts) > 8:
                more = label(f"and {len(sts) - 8} more styles", css=("dim", "small")); more.set_tooltip_text(", ".join(f"{s['name']} {s['nalbums']}" for s in sts[8:]))
                flow.append(more)
            if not sts:
                flow.append(label("No styles known, only the family", css=("dim", "small")))
            card.append(flow)
            self.cards.append(card)
        src = db.genre_sources()
        if src.get("", 0):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); card.add_css_class("card"); card.add_css_class("genre-card")
            card.append(label("No genre yet", css="h2"))
            card.append(label(f"{src['']} albums. Their files carry no genre tag and no other album by the same artist does either.", css=("dim", "small"), wrap=True))
            r = wrap_row(6)
            r.append(chip_button("Show them", "Show these albums on the album wall", css="plain", cb=lambda: self.app.nav("albums", family="x:none", style="")))
            r.append(chip_button("By artist", "List the artists, to set genres by hand", css="plain", cb=lambda: self.set_tab("open")))
            card.append(r)
            self.cards.append(card)
        filled = src.get("artist", 0) + src.get("artist1", 0)
        if filled or src.get("guess", 0):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6); card.add_css_class("card"); card.add_css_class("genre-card")
            card.append(label("Worked out by Mewsic", css="h2"))
            said = []
            if filled:
                said.append(f"{filled} albums without a usable genre tag took the genre of the same artist's tagged albums"
                            + (f" ({src['artist1']} of them from an artist's single tagged album, which the online lookup can check)" if src.get("artist1") else "") + ".")
            if src.get("guess"):
                said.append(f"{src['guess']} albums are marked Classical because their tracks credit composers and read like works (Op. 9: No. 2).")
            card.append(label(" ".join(said) + " Set a genre by hand wherever one is off.", css=("dim", "small"), wrap=True))
            r = wrap_row(6)
            if filled:
                r.append(chip_button("Show the filled-in ones", "Show these albums on the album wall", css="plain", cb=lambda: self.app.nav("albums", family="x:artist", style="")))
            if src.get("guess"):
                r.append(chip_button("Show the guessed ones", "Show these albums on the album wall", css="plain", cb=lambda: self.app.nav("albums", family="x:guess", style="")))
            card.append(r)
            self.cards.append(card)

    def _fill_review(self):
        core, db = self.app.core, self.app.core.db
        clear(self.rv_list)
        self.checks = {}
        rows = genres.pending(db)
        c = genres.lookup_counts(db)
        running = bool(core.lookup and core.lookup.running)
        for w in (self.b_all, self.b_none, self.b_drop, self.b_save):
            w.set_sensitive(bool(rows))
        if not rows:
            self.rv_text.set_label("")
            said = ("The lookup is running. Results appear here when it finishes or is stopped." if running else
                    "No lookup results are waiting.\n" + (f"So far: {c['accepted']} saved, {c['rejected']} discarded, {c['unknown']} artists MusicBrainz does not list or has no genres for"
                                                           + (f", {c['failed']} failed" if c["failed"] else "") + "." if sum(c.values()) else
                                                           "Use 'Look up online' above: Mewsic asks MusicBrainz about the artists whose albums have no genre, and shows what it found here before anything is saved."))
            self.rv_empty.set_label(said)
            return self.rv_stack.set_visible_child_name("empty")
        self.rv_stack.set_visible_child_name("list")
        sure = sum(1 for r in rows if r["sure"])
        unsure = len(rows) - sure
        self.rv_text.set_label(f"{len(rows)} result{'s' if len(rows) != 1 else ''} from MusicBrainz. {sure} {'is' if sure == 1 else 'are'} ticked, because at least one of your albums is listed under that artist there. "
                               + (f"{unsure} {'is' if unsure == 1 else 'are'} unsure (a same-named artist, perhaps) and left unticked. " if unsure else "")
                               + "Nothing is saved until you press 'Save the ticked'.")
        now = {}
        for a in db.q("SELECT artist, family, styles, gsrc FROM albums"):
            k = genres.artist_key(a["artist"])
            if k:
                now.setdefault(k, []).append(a)
        for r in rows:
            row = Gtk.Box(spacing=12); row.add_css_class("lookup-row")
            chk = named(Gtk.CheckButton(active=bool(r["sure"])), f"Save for {r['name']}: {genres.label(r['family'], r['styles']) or 'no genre'}"); chk.set_valign(Gtk.Align.CENTER)
            chk.set_tooltip_text("Ticked: these genres are saved for this artist when you press 'Save the ticked'")
            self.checks[r["akey"]] = chk
            row.append(chk)
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            t = Gtk.Box(spacing=8)
            nm = Gtk.Button(label=r["name"]); nm.add_css_class("flat"); nm.add_css_class("linkish"); nm.set_tooltip_text("Open this artist")
            nm.connect("clicked", lambda _b, name=r["name"]: self.app.nav("artist", name=name))
            t.append(nm)
            if not r["sure"]:
                u = label("unsure", css=("chip", "plain")); u.set_tooltip_text("None of your albums by this artist is listed under the artist MusicBrainz found. It may be someone else of the same name. Check before ticking.")
                t.append(u)
            t.append(label("→", css="dim"))
            t.append(label(r["family"], css="chip"))
            for st in genres.split(r["styles"])[:4]:
                t.append(label(st, css=("chip", "alt")))
            v.append(t)
            mine = now.get(r["akey"], [])
            cur = {}
            for a in mine:
                lab = genres.label(a["family"], a["styles"]) or "no genre"
                cur[lab] = cur.get(lab, 0) + 1
            was = ", ".join(f"{n} x {lab}" if len(cur) > 1 else lab for lab, n in sorted(cur.items(), key=lambda kv: -kv[1])[:3])
            own = len(r["albums"])
            line = f"Your {len(mine)} album{'s' if len(mine) != 1 else ''} now: {was or 'no genre'}.  MusicBrainz: {r['note'] or ''}" + (f"; {own} of them with styles of their own" if own else "") + "."
            d = label(line, css=("dim", "small"), wrap=True); d.set_xalign(0)
            if r["tags"]:
                d.set_tooltip_text("What MusicBrainz users tagged this artist with, most voted first:\n" + r["tags"])
            v.append(d)
            row.append(v)
            self.rv_list.append(row); named(row.get_parent(), r["name"])

    def _fill_open(self):
        db = self.app.core.db
        clear(self.op_list)
        arts = genres.open_artists(db)
        lone = db.q("SELECT id, title, artist FROM albums WHERE family='' ORDER BY title COLLATE NOCASE")
        lone = [a for a in lone if not genres.artist_key(a["artist"])]
        n_alb = sum(o["n"] for o in arts)
        self.op_text.set_label((f"{len(arts)} artist{'s' if len(arts) != 1 else ''} with {n_alb} album{'s' if n_alb != 1 else ''} that have no genre, biggest first. "
                                "'Set genre' applies to every album by that artist. The online lookup above can fill many of these in one go.") if arts or lone else
                               "Every album has a genre.")
        for o in arts[:400]:
            row = Gtk.Box(spacing=12); row.add_css_class("lookup-row")
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            nm = Gtk.Button(label=o["name"]); nm.add_css_class("flat"); nm.add_css_class("linkish"); nm.set_halign(Gtk.Align.START); nm.set_tooltip_text("Open this artist")
            nm.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            nm.connect("clicked", lambda _b, name=o["name"]: self.app.nav("artist", name=name))
            v.append(nm)
            what = f"{o['n']} album{'s' if o['n'] != 1 else ''}: " + ", ".join(o["albums"][:4]) + (f" and {o['n'] - 4} more" if o["n"] > 4 else "")
            d = label(what, css=("dim", "small")); d.set_xalign(0); d.set_tooltip_text("\n".join(o["albums"][:40]))
            v.append(d)
            row.append(v)
            b = button("genre", "Set genre", tip=f"Choose a family and styles for all albums by {o['name']}", css="pill", cb=lambda name=o["name"]: self.app.genre_dialog("artist", name))
            b.set_valign(Gtk.Align.CENTER); row.append(b)
            self.op_list.append(row); named(row.get_parent(), o["name"])
        if len(arts) > 400:
            self.op_list.append(label(f"... and {len(arts) - 400} more artists with one album each. The lookup or the album wall's 'No genre yet' filter reaches them.", css=("dim", "small")))
        for a in lone[:200]:
            row = Gtk.Box(spacing=12); row.add_css_class("lookup-row")
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True)
            nm = Gtk.Button(label=a["title"]); nm.add_css_class("flat"); nm.add_css_class("linkish"); nm.set_halign(Gtk.Align.START); nm.set_tooltip_text("Open this album")
            nm.connect("clicked", lambda _b, aid=a["id"]: self.app.nav("album", id=aid))
            v.append(nm); v.append(label(f"{a['artist']}: one album, set by itself", css=("dim", "small")))
            row.append(v)
            b = button("genre", "Set genre", tip="Choose a family and styles for this album", css="pill", cb=lambda aid=a["id"]: self.app.genre_dialog("album", db.album(aid)))
            b.set_valign(Gtk.Align.CENTER); row.append(b)
            self.op_list.append(row); named(row.get_parent(), a["title"])
