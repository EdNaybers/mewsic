"""Choosing several genres at once: a list of families, each opening to its styles, with 'Include' and 'Leave out' on every line."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, GLib
from . import genres
from .widgets import named, pressed, label, button, clear, chip_button, kept_popover, open_popover, wrap_row

MAX = genres.PICK_MAX
FOUND = 60           # lines a search shows at most


class GenrePicker:
    """The list in a pop-up on `anchor`. get() gives (include, leave out); set(include, leave out) is called after every click,
    so what is behind the pop-up follows along. special: offer 'No genre yet' and the like too."""
    def __init__(self, app, anchor, get, set_, special=False, owner=None):
        self.app, self.get, self.set, self.special = app, get, set_, special
        self.anchor = anchor
        self.owner = owner if owner is not None else self
        self.open_fams = set()
        self.pop = None

    def open(self):
        if self.pop is None:
            self._build()
        self._load()
        self.find.set_text("")
        self._fill()
        open_popover(self.pop)
        self.find.grab_focus()

    def _build(self):
        self.pop = kept_popover(self.owner, "genres", self.anchor)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8); box.set_size_request(400, -1)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(6)
        top = Gtk.Box(spacing=8)
        self.count = label("", css="dim"); self.count.set_hexpand(True); top.append(self.count)
        self.b_clear = button("clear", "Clear", tip="Take every choice back", css="pill", cb=lambda: self._change([], [])); top.append(self.b_clear)
        box.append(top)
        self.find = Gtk.SearchEntry(placeholder_text="Find a genre or style")
        self.find.connect("search-changed", lambda *_: self._fill())
        self.find.connect("stop-search", lambda *_: self.pop.popdown())
        box.append(self.find)
        self.lines = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        sc = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=self.lines, min_content_height=330, max_content_height=330)
        box.append(sc)
        self.hint = label("", css=("dim", "small"), wrap=True); box.append(self.hint)
        self.pop.set_child(box)

    def _load(self):
        db = self.app.core.db
        self.fams = [(f["name"], f["nalbums"], [(s["name"], s["nalbums"]) for s in db.styles(f["name"])]) for f in db.families()]
        self.extra = []
        if self.special:
            src = db.genre_sources()
            n = {"x:none": src.get("", 0), "x:guess": src.get("guess", 0), "x:artist": src.get("artist", 0) + src.get("artist1", 0)}
            self.extra = [(k, text, n[k]) for k, text in genres.SPECIAL if n[k]]
        inc, exc = self.get()
        for k in list(inc) + list(exc):             # a family whose styles are chosen is shown open
            if k.startswith("s:"):
                self.open_fams.add(k[2:].partition("/")[0])

    def _fill(self):
        clear(self.lines)
        self.marks = {}
        q = self.find.get_text().strip().lower()
        if q:
            n = 0
            for fam, cnt, sts in self.fams:
                hits = [(s, c) for s, c in sts if q in s.lower()]
                if q in fam.lower() or hits:
                    if n >= FOUND:
                        break
                    self._line("f:" + fam, fam, cnt); n += 1
                    for s, c in hits[:FOUND - n]:
                        self._line(f"s:{fam}/{s}", s, c, True); n += 1
            for k, text, cnt in self.extra:
                if q in text.lower():
                    self._line(k, text, cnt); n += 1
            if not n:
                self.lines.append(label("No genre or style in your library matches that.", css=("dim", "small")))
        else:
            for fam, cnt, sts in self.fams:
                self._line("f:" + fam, fam, cnt, sts=sts)
            for k, text, cnt in self.extra:
                self._line(k, text, cnt)
            if not self.fams:
                self.lines.append(label("No genres yet. The Genres page in the side panel shows how to get them.", css=("dim", "small"), wrap=True))
        self._sync()

    def _line(self, key, text, cnt, style=False, sts=None):
        r = Gtk.Box(spacing=6); r.add_css_class("genre-line")
        if style:
            r.add_css_class("style")
        nm = label(text, css="name"); nm.set_hexpand(True); r.append(nm)
        r.append(label(str(cnt), css=("dim", "small")))
        yes = Gtk.Button(label="Include"); no = Gtk.Button(label="Leave out")
        for b, tip in ((yes, f"Show {text}"), (no, f"Never show {text}, whatever else is included")):
            b.add_css_class("pick"); named(b, f"{b.get_label()} {text}"); b.set_tooltip_text(tip); b.set_valign(Gtk.Align.CENTER); r.append(b)
        yes.connect("clicked", lambda *_: self._toggle(key, 0)); no.connect("clicked", lambda *_: self._toggle(key, 1))
        self.marks[key] = (yes, no)
        outer = r
        if sts is not None:
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            b = button("down", tip=f"{len(sts)} styles inside {text}" if sts else "No styles known inside this family", css="tiny", size=12)
            b.set_valign(Gtk.Align.CENTER); b.set_sensitive(bool(sts))
            r.prepend(b)
            sub = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            outer.append(r); outer.append(sub)
            def show(on):
                b.get_child().set_from_icon_name(f"mew-{'up' if on else 'down'}-symbolic")
                sub.set_visible(on)
                if on and sub.get_first_child() is None:        # a family's styles are only made when it is opened
                    keep, self.lines = self.lines, sub
                    for s, c in sts:
                        self._line(f"s:{text}/{s}", s, c, True)
                    self.lines = keep
            def flip(*_):
                on = text not in self.open_fams
                (self.open_fams.add if on else self.open_fams.discard)(text)
                show(on); self._sync()
            b.connect("clicked", flip)
            show(text in self.open_fams and bool(sts))
        self.lines.append(outer)

    def _toggle(self, key, side):
        picks = [list(x) for x in self.get()]
        mine, other = picks[side], picks[1 - side]
        if key in mine:
            mine.remove(key)
        else:
            if len(mine) >= MAX:
                return self._sync(f"{MAX} is the most you can {'leave out' if side else 'include'}. Take one back first.")
            if key in other:
                other.remove(key)
            mine.append(key)
        self._change(*picks)

    def _change(self, inc, exc):
        self.set(inc, exc)
        self._sync()

    def _sync(self, said=None):
        inc, exc = self.get()
        for k, (yes, no) in self.marks.items():
            (yes.add_css_class if k in inc else yes.remove_css_class)("yes")
            (no.add_css_class if k in exc else no.remove_css_class)("no")
            pressed(yes, k in inc); pressed(no, k in exc)
        self.count.set_label(f"Include {len(inc)} of {MAX}  ·  Leave out {len(exc)} of {MAX}")
        self.b_clear.set_sensitive(bool(inc or exc))
        self.hint.set_label(said or ("An album is shown if it is any of the included ones and none of those left out." if inc else
                                     ("Everything except what is left out." if exc else "Include as many as you like: an album of any of them is shown. Leaving out always wins.")))


class PickChips(Gtk.ScrolledWindow):
    """The chosen genres as small labels under the wall's controls. A click takes one back."""
    def __init__(self, get, set_):
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True, max_content_height=104, visible=False)
        self.get, self.set = get, set_
        self.flow = wrap_row(6); self.flow.set_valign(Gtk.Align.START)
        self.flow.set_margin_start(12); self.flow.set_margin_end(12); self.flow.set_margin_bottom(8)
        self.set_child(self.flow)
        self._shown = None

    def sync(self, on=True):
        inc, exc = self.get()
        self.set_visible(on and bool(inc or exc))
        if self._shown == (inc, exc):
            return
        self._shown = (list(inc), list(exc))
        clear(self.flow)
        for keys, css, side in ((inc, "", 0), (exc, "not", 1)):
            for k in keys:
                n = genres.pick_name(k)
                fam = k[2:].partition("/")[0] if k.startswith("s:") else ""
                c = chip_button(("no " if side else "") + n, (f"{fam}: " if fam else "") + n + ("\nLeft out." if side else "\nIncluded.") + " Click to take this back.", css=css)
                c.connect("clicked", lambda _b, k=k, side=side: GLib.idle_add(self._drop, k, side))
                self.flow.append(c)

    def _drop(self, key, side):
        picks = [list(x) for x in self.get()]
        if key in picks[side]:
            picks[side].remove(key)
            self.set(*picks)
        return False
