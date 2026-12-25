"""The composers' wall and one composer's page: their works, with the parts of a work gathered under its name."""
import random
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
from . import composers, genres
from .widgets import named, named_choice, wrap_row, flex, label, button, Cover, TrackList, fmt_long, clear, chip_button, bind_artist_cover
from .views import WallPage, RANDOM_N, SET_LIMIT

WHO = [("classical", "Classical composers"), ("scores", "Classical and soundtrack composers"), ("all", "Everyone with a composer credit")]
NO_ERA = "Period not known"


class ComposersPage(WallPage):
    """The composers' wall: 12 at random when it opens, the same sets as the other walls, and a list for who counts as a composer."""
    SETS = (("random", "12 random", "12 composers picked at random when Mewsic starts; the same 12 until the next start, or until you ask for another 12"),
            ("letter", "By letter", "everyone whose surname starts with one letter"),
            ("genre", "By genre", f"any mix of genres and styles: include up to {genres.PICK_MAX}, leave out up to {genres.PICK_MAX}. A composer with music on an album in a genre you leave out is not shown"),
            ("era", "By period", "the composers of one period, from Early Music to Modern Classical. Those at home in two periods, like Beethoven, are in both"),
            ("loved", "With hearts", "composers with a hearted track, or with music on a hearted album"),
            ("added", "Recently added", f"the {SET_LIMIT} composers whose albums were added last"),
            ("recent", "Recently played", f"the {SET_LIMIT} composers played last"),
            ("played", "Most played", f"the {SET_LIMIT} composers played most"),
            ("all", "All composers", "everyone, those with the most music first. Loads every picture you scroll past"))
    WHAT = "composers"
    LETTER_TIP = "The letter the surname starts with (# is for names that start with a number or sign)."

    def __init__(self, app):
        super().__init__(app, "Composers")
        self.find = Gtk.SearchEntry(placeholder_text="Find a composer")
        named(self.find, "Find a composer")
        self.find.set_tooltip_text("Type part of a name: looks through everyone the last list below allows, whatever the wall shows. Escape clears it.")
        self.find.connect("search-changed", lambda *_: self.refresh(lists=False))
        self.find.connect("stop-search", lambda e: e.set_text(""))
        self.head.append(flex(self.find, 110, 220, valign=Gtk.Align.CENTER))
        self.periods = Gtk.DropDown.new_from_strings(["-"]); self.periods.set_valign(Gtk.Align.CENTER)
        named_choice(self.periods, "Period")
        self.periods.set_tooltip_text("Composers of this period")
        self.bar.insert_child_after(self.periods, self.genre)
        self.who = Gtk.DropDown.new_from_strings([w[1] for w in WHO]); self.who.set_valign(Gtk.Align.CENTER)
        named_choice(self.who, "Who counts as a composer")
        self.who.set_tooltip_text("Who the wall picks from.\nClassical composers: the well-known ones, and anyone whose credited tracks are mostly on Classical albums.\n"
                                  "Soundtrack composers: whoever wrote at least half of a Soundtrack album.\n"
                                  "Everyone: every name in a composer tag, songwriters of rock albums included.")
        cur = app.core.settings.get("composer_view")
        self.who.set_selected(next((i for i, w in enumerate(WHO) if w[0] == cur), 0))
        self.bar.append(self.who)
        self._eras, self.era = [], None
        self._stale = True
        self.periods.connect("notify::selected", lambda *_: not self._block and self._pick_era())
        self.who.connect("notify::selected", lambda *_: self._later(self._pick_who))

    def _pick_era(self):
        i = self.periods.get_selected()
        e = self._eras[i] if 0 <= i < len(self._eras) else None
        if e != self.era:
            self.era = e
            self._later(lambda: self.refresh(lists=False))

    def _pick_who(self):
        self.app.core.settings.set("composer_view", WHO[self.who.get_selected()][0])
        self.picked = None                 # the 12 come from the people chosen now
        self.refresh()

    def show(self, **_):
        if self._stale:
            self._fill()
        elif self.view in self.LIVE:
            self._fill(lists=False)

    def refresh(self, lists=True, **_):
        if self.app.stack.get_visible_child() is self:
            self._fill(lists)
        else:
            self._stale = True             # worked out when the page is opened, not on every library change

    def _row(self, p, art):
        a = art.get(p["name"])
        return {"key": p["key"], "name": p["name"], "n": p["n"], "nalbums": p["nalbums"], "duration": p["duration"], "era": " and ".join(composers.eras_of(p)),
                "first_album": p["first_album"], "art_path": a["path"] if a else None, "art_ver": a["ver"] if a else 0}

    def _fill(self, lists=True):
        self._stale = False
        core, v = self.app.core, self.view
        db, ix = core.db, core.composers()
        who = WHO[self.who.get_selected()][0]
        text = self.find.get_text().strip()
        everyone = ix.list(who)
        self._sync_bar()
        self.again.set_visible(v == "random"); self.periods.set_visible(v == "era")
        for w in (self.pick, self.letters, self.genre, self.periods, self.again):
            w.set_sensitive(not text)      # a search looks through everyone
        self._block = True
        if v == "letter" and (lists or not self.letters.letters):
            self.letter = self.letters.fill(ix.letters(everyone), self.letter, "composers")
        if v == "era" and (lists or not self._eras):
            es = ix.eras(everyone)
            self._eras = [e for e, _n in es]
            self.periods.set_model(Gtk.StringList.new([f"{e or NO_ERA}   ({n})" for e, n in es]))
            if self.era not in self._eras:
                self.era = max(es, key=lambda x: (bool(x[0]), x[1]))[0] if es else None       # the period with the most to show
            if self._eras:
                self.periods.set_selected(self._eras.index(self.era))
        self._block = False
        nothing, total = "No composers here.", len(everyone)
        kind = {"classical": "classical ", "scores": "classical and soundtrack "}.get(who, "")
        if text:
            ps = ix.list(who, text)
            sub = f"{len(ps)} matching '{text}'"; nothing = f"No composer matches '{text}'."
        elif v == "random":
            by = {p["key"]: p for p in everyone}
            if not self.picked or not any(k in by for k in self.picked):
                self.picked = random.sample(list(by), min(RANDOM_N, len(by)))
            ps = [by[k] for k in self.picked if k in by]
            sub = f"{len(ps)} picked at random from {total} {kind}composers"
        elif v == "letter":
            ps = ix.under(everyone, self.letter); sub = f"{len(ps)} composers under {self.letter}"
        elif v == "genre":
            on = bool(self.inc or self.exc)
            ps = ix.of_genres(everyone, db, self.inc, self.exc) if on else []
            sub = f"{len(ps)} composers · {genres.describe(self.inc, self.exc)}" if on else "Choose the genres to show"
            nothing = "No composers match these genres." if on else "Choose genres with the button above."
        elif v == "era":
            ps = ix.of_era(everyone, self.era) if self.era is not None else []
            sub = f"{len(ps)} composers · {self.era or NO_ERA}"
        elif v == "loved":
            ps = ix.loved(everyone, db); sub = f"{len(ps)} composers with a hearted track or album"
            nothing = "Nothing has a heart yet.\nGive an album or a track a heart and its composer shows up here."
        elif v in ("added", "recent", "played"):
            ps = ix.ranked(everyone, db, v)[:SET_LIMIT]
            sub = f"The {len(ps)} composers " + {"added": "whose albums were added last", "recent": "played last", "played": "played most"}[v] if ps else "None yet"
            nothing = "Nothing by these composers has been played yet."
        else:
            ps = everyone; sub = f"All {total} {kind}composers, most music first"
        names = ix.counts()["all"]
        if not total:
            nothing = ("No classical composers found.\nComposers come from the composer tag of your files. Try 'Everyone with a composer credit' above." if names
                       else "None of your files carries a composer tag.")
        art = {r["name"]: r for r in db.q("SELECT name, path, ver FROM artist_art")}
        rows = [self._row(p, art) for p in ps]
        new = self._put(rows, (v, who, text, self.letter, self.era, tuple(self.inc), tuple(self.exc), tuple(self.picked or ()) if v == "random" else ()))
        tracks = db.counts()["tracks"]
        self.head.sub.set_label(sub if tracks else "Nothing in the library yet")
        self.nothing.get_last_child().set_visible(bool(total) and not text and v != "random")
        self._state(rows, tracks, nothing, log=new)


class ComposerPage(Gtk.Box):
    def __init__(self, app):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.app = app
        self.key = None
        self.person = None
        top = Gtk.Box(spacing=18); top.add_css_class("page-head")
        self.pic = Cover(96); top.append(self.pic)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True, valign=Gtk.Align.CENTER)
        self.kind = label("COMPOSER", css=("dim", "small"))
        self.title = label("", css="h1"); self.meta = label("", css="dim")
        self.chips = wrap_row(6)
        acts = wrap_row(); acts.set_margin_top(6)
        acts.append(button("play", "Play all", tip="Play everything by this composer in the order shown: work by work, each from its first part to its last", css=("go", "pill"),
                           cb=lambda: app.core.play_tracks(self.list.tracks())))
        acts.append(button("shuffle-albums", "Shuffle works", tip="Play now: the works in random order, each one whole, from its first part to its last", css="pill", cb=self._shuffle_works))
        acts.append(button("shuffle", "Shuffle tracks", tip="Play now: every track by this composer, all mixed together", css="pill", cb=self._shuffle))
        acts.append(button("image", "Find a picture", tip="Look up a picture of this composer online and choose one", css="pill", cb=lambda: self.person and app.fetch_artist_art(self.person["name"])))
        for w in (self.kind, self.title, self.meta, self.chips, acts):
            v.append(w)
        top.append(v); self.append(top)
        self.list = TrackList(app, kind="work", show_album=False, on_activate=lambda pos, it: app.core.play_tracks(self.list.tracks(), start=pos),
                              menu_fn=lambda w, it, x, y: app.menu_tracks(w, [it.d], x, y))
        self.append(self.list)

    def _units(self):
        """The list cut into works: a work in several parts stays together, anything else is a unit of its own."""
        units = []
        for t in self.list.tracks():
            if t.get("_head") or not t.get("_num"):
                units.append([])
            units[-1].append(t)
        return units

    def _shuffle_works(self):
        u = self._units()
        random.shuffle(u)
        tracks = [t for unit in u for t in unit]
        if tracks:
            if self.app.core.settings.get("shuffle"):          # whole works in order is the point here
                self.app.core.settings.set("shuffle", False)
            self.app.core.play_tracks(tracks)
            self.app.core.notify(f"Playing {len(u)} works by {self.person['name']} in random order, each from start to finish.", "ok")

    def _shuffle(self):
        tracks = list(self.list.tracks())
        random.shuffle(tracks)
        self.app.core.play_tracks(tracks)

    def show(self, key=None, **_):
        self.key = key
        ix = self.app.core.composers()
        p = self.person = ix.get(key)
        if not p:
            return self.app.back()
        rows = self.app.composer_rows(key)
        works = sum(1 for t in rows if t.get("_head") or not t.get("_num"))
        self.title.set_label(p["name"])
        self.meta.set_label(" · ".join(x for x in (f"{works} work{'s' if works != 1 else ''} and pieces", f"{p['n']} track{'s' if p['n'] != 1 else ''} on {p['nalbums']} album{'s' if p['nalbums'] != 1 else ''}",
                                                    fmt_long(p["duration"])) if x))
        clear(self.chips)
        if p.get("era"):
            self.chips.append(chip_button(p["era"], f"{p['name']} belongs to the {p['era']} period. Click to see the albums marked {p['era']}.", css="alt",
                                          cb=lambda: self.app.nav("albums", family="Classical", style=p["era"])))
        spell = [n for n, _c in p["names"].most_common() if n != p["name"]]
        if spell:
            c = label("Also written: " + ", ".join(spell[:4]), css=("chip", "plain"))
            c.set_tooltip_text("Spellings of this composer's name found in your files' tags. Mewsic treats them as one person.")
            self.chips.append(c)
        art = self.app.core.db.q1("SELECT path, ver FROM artist_art WHERE name=?", (p["name"],))
        d = {"name": p["name"], "first_album": p["first_album"], "art_path": art["path"] if art else None, "art_ver": art["ver"] if art else 0}
        bind_artist_cover(self.pic, self.app.art, d)
        self.list.set_tracks(rows)
        self.mark()

    def mark(self):
        it = self.app.core.current()
        self.list.set_current(it["t"]["id"] if it else None)

    def refresh(self):
        if self.key and self.app.stack.get_visible_child() is self:
            self.show(key=self.key)
