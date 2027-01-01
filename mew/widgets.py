"""Reusable interface pieces: buttons, covers, the track list, menus and Mew the cat."""
import os, re, math, time, random, weakref
import cairo
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, Gsk, Graphene, GObject, GLib, Pango, Gio
from . import catart, themes, uiscale


def spoken_time(sec):
    """A length in words: 4 minutes 5 seconds."""
    m, s = divmod(int(max(0, sec or 0)), 60)
    return " ".join(x for x in (f"{m} minute{'s' if m != 1 else ''}" if m else "", f"{s} second{'s' if s != 1 else ''}" if s else "") if x)


def fmt_time(sec):
    sec = int(max(0, sec or 0))
    h, m, s = sec // 3600, (sec % 3600) // 60, sec % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_long(sec):
    sec = int(sec or 0)
    h, m = sec // 3600, (sec % 3600) // 60
    return f"{h} h {m} min" if h else f"{max(1, m)} min"


def fmt_format(t):
    """'FLAC 44.1 kHz 16-bit' style summary of a track."""
    parts = [(t.get("codec") or "").upper()]
    if t.get("samplerate"):
        parts.append(f"{t['samplerate'] / 1000:g} kHz")
    if t.get("bits"):
        parts.append(f"{t['bits']}-bit")
    elif t.get("bitrate"):
        parts.append(f"{t['bitrate']} kbps")
    return " ".join(p for p in parts if p)


# ---- sizes: the main area and the side panel can each be shown larger or smaller. Text and icons follow the stylesheet
# (themes.zoom_css); what is sized in code is kept in this list and resized from here.
ZOOM = {"main": 100, "side": 100}
_lists = weakref.WeakSet()         # track lists with an album column, which depends on the size as well
_sized = weakref.WeakSet()


def zpx(n, area="main", most=200):
    """n pixels at the size the area is shown at now (at most `most` per cent)."""
    return round(n * min(most, ZOOM.get(area, 100)) / 100)


def sized(widget, width, area="main", most=200):
    """Give a widget a width that follows the area's size."""
    widget._zoomed = (width, area, most)
    widget.set_size_request(zpx(width, area, most), -1)
    _sized.add(widget)
    return widget


def rezoom():
    for w in list(_sized):
        n, area, most = w._zoomed
        if isinstance(w, Cover):
            w.resize(zpx(n, area, most))
        else:
            w.set_size_request(zpx(n, area, most), -1)
    for l in list(_lists):
        l.fit_later()


def label(text="", css=(), xalign=0.0, ellipsize=True, wrap=False, width_chars=-1, selectable=False):
    l = Gtk.Label(label=text, xalign=xalign)
    if ellipsize and not wrap:
        l.set_ellipsize(Pango.EllipsizeMode.END)
    if wrap:
        l.set_wrap(True); l.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    if width_chars > 0:
        l.set_width_chars(width_chars); l.set_max_width_chars(width_chars)
    l.set_selectable(selectable)
    if selectable:
        # A text that gets the focus without a click (the page that had it was hidden) selects all of itself, which looks like a
        # fault and makes GTK complain once the focus is gone again. Selecting with the mouse works as ever.
        def tidy(w, _p):
            GLib.idle_add(lambda: w.select_region(0, 0), priority=GLib.PRIORITY_HIGH)
        l.connect("notify::has-focus", tidy)
    for c in ([css] if isinstance(css, str) else css):
        if c:
            l.add_css_class(c)
    return l


def icon(name, size=16):
    im = Gtk.Image.new_from_icon_name(f"mew-{name}-symbolic")
    im.add_css_class(f"ic{size}")          # the size itself is in the stylesheet, so an area can be shown larger or smaller
    return im


def named(w, text):
    """Tell screen readers what this control is called. Returns the widget."""
    w.update_property([Gtk.AccessibleProperty.LABEL], [text or ""])
    return w


def described(w, text):
    """What a screen reader may add after the name: the longer explanation that sighted users get as hover text."""
    w.update_property([Gtk.AccessibleProperty.DESCRIPTION], [text or ""])
    return w


def pressed(w, on):
    """Tell screen readers whether a button that switches something is on."""
    w.update_state([Gtk.AccessibleState.PRESSED], [1 if on else 0])          # the plain number: PyGObject hands an enum over in a form GTK refuses
    return w


def seen(widget):
    """Can this widget be looked at? It is on screen, and not in the big window while that has stepped aside for the compact
    player: minimized, a window still counts as on screen for GTK."""
    return widget.get_mapped() and not getattr(widget.get_root(), "mew_aside", False)


def watched(widget):
    """Can this widget be seen this moment? As seen(), and its window is neither minimized nor wholly covered, where the desktop says so."""
    root = widget.get_root()
    return seen(widget) and not (hasattr(root, "is_suspended") and root.is_suspended())


def mark_on(b, on):
    """Show a button that switches something, or one of several choices, as on or off: to the eye and to screen readers."""
    (b.add_css_class if on else b.remove_css_class)("on")
    pressed(b, bool(on))


def named_choice(dd, what):
    """A drop-down list is called what it chooses, with the present choice: 'Leveling: Auto'. (Every drop-down list in Mewsic comes
    through here, so this is also where its list learns to keep still while it is closed: see quiet_when_closed.)"""
    k = dd.get_first_child()
    while k is not None:
        if isinstance(k, Gtk.Popover):
            quiet_when_closed(k)
        k = k.get_next_sibling()
    def say(*_):
        it = dd.get_selected_item()
        dd.reset_relation(Gtk.AccessibleRelation.LABELLED_BY)            # GTK names the list by its choice alone, which says nothing about what is chosen
        named(dd, what + (f": {it.get_string()}" if it is not None and hasattr(it, "get_string") else ""))
    dd.connect("notify::selected-item", say)
    say()
    return dd


def short_name(tip):
    """The first few words of a hover text, up to where the explaining begins: 'Queue: what plays next' is called 'Queue'."""
    s = (tip or "").split("\n", 1)[0]
    return re.split(r": |\. | \(|, for example", s, maxsplit=1)[0].strip().rstrip(".")


def _tip_changed(b, _p=None):
    tip = b.get_tooltip_text() or ""
    if b._icon_only:
        named(b, short_name(tip))
    described(b, " ".join(tip.split("\n")))


def button(icon_name=None, text=None, tip=None, cb=None, css=(), size=16):
    b = Gtk.Button()
    if icon_name and text is not None:
        box = Gtk.Box(spacing=8); box.append(icon(icon_name, size)); box.append(Gtk.Label(label=text)); b.set_child(box)
    elif icon_name:
        b.set_child(icon(icon_name, size))
    else:
        b.set_label(text or "")
    b._icon_only = not text
    b.connect("notify::tooltip-text", _tip_changed)          # hover texts change with what the button would do next; the spoken name follows
    if tip:
        b.set_tooltip_text(tip)
    for c in ([css] if isinstance(css, str) else css):
        if c:
            b.add_css_class(c)
    if cb:
        b.connect("clicked", lambda *_: cb())
    return b


class WrapLayout(Gtk.LayoutManager):
    """Children side by side as long as they fit, then on a next line. end: lines are pushed to the right-hand side. spread: the last
    one of a line with several is pushed to the right-hand side, the others stay on the left. center: every line in the middle."""
    __gtype_name__ = "MewWrapLayout"

    def __init__(self, gap=8, end=False, spread=False, center=False):
        super().__init__()
        self.gap, self.end, self.spread, self.center = gap, end, spread, center

    def _kids(self, w):
        c = w.get_first_child()
        while c is not None:
            if c.should_layout():
                yield c
            c = c.get_next_sibling()

    def _lines(self, w, width):
        """[(line height, line width, [(child, its width)])] for this much room."""
        lines, row, x, h = [], [], 0, 0
        for c in self._kids(w):
            mn, nat = c.measure(Gtk.Orientation.HORIZONTAL, -1)[:2]
            cw = max(mn, min(nat, width))
            if row and x + self.gap + cw > width:
                lines.append((h, x, row)); row, x, h = [], 0, 0
            x += (self.gap if row else 0) + cw
            h = max(h, c.measure(Gtk.Orientation.VERTICAL, cw)[1])
            row.append((c, cw))
        if row:
            lines.append((h, x, row))
        return lines

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            ms = [c.measure(orientation, -1)[:2] for c in self._kids(w)]
            return max([m[0] for m in ms] or [0]), sum(m[1] for m in ms) + self.gap * max(0, len(ms) - 1), -1, -1
        lines = self._lines(w, for_size if for_size >= 0 else 1 << 20)
        h = sum(x[0] for x in lines) + self.gap * max(0, len(lines) - 1)
        return h, h, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        y = 0
        for h, lw, row in self._lines(w, width):
            x = max(0, width - lw) if self.end else max(0, width - lw) // 2 if self.center else 0
            for c, cw in row:
                if self.spread and len(row) > 1 and c is row[-1][0]:
                    x = max(x, width - cw)
                r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = x, y, cw, h
                c.size_allocate(r, -1)
                x += cw + self.gap
            y += h + self.gap


class FlexLayout(Gtk.LayoutManager):
    """One child that is `usual` pixels wide while there is room and gives way down to `least` in a small window, whatever width it
    would ask for itself. So a long title or a wide field never decides how small the window can be. usual None: its own width and a
    little slack, which a text with letter spacing needs (at exactly its own width it already counts as cut off)."""
    __gtype_name__ = "MewFlexLayout"

    def __init__(self, least, usual):
        super().__init__()
        self.least, self.usual = least, usual

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, w, orientation, _for_size):
        c = w.get_first_child()
        if not c.should_layout():
            return 0, 0, -1, -1
        if orientation == Gtk.Orientation.HORIZONTAL:
            mn, nat = c.measure(orientation, -1)[:2]
            least = max(self.least, mn)
            return least, max(least, nat + 3 if self.usual is None else self.usual), -1, -1
        mn, nat = c.measure(orientation, -1)[:2]
        return mn, nat, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        c = w.get_first_child()
        if c.should_layout():
            r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = 0, 0, width, height
            c.size_allocate(r, -1)


def flex(child, least, usual, **props):
    b = Gtk.Box(**props)
    b.append(child)
    b.set_layout_manager(FlexLayout(least, usual))
    return b


class CardsLayout(Gtk.LayoutManager):
    """Cards in equal columns, as many as fit at `least()` pixels each and at most `most`; the cards of a row are equally high."""
    __gtype_name__ = "MewCardsLayout"

    def __init__(self, least, most=4, gap=12):
        super().__init__()
        self.least, self.most, self.gap = least, most, gap

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH

    def _kids(self, w):
        c = w.get_first_child()
        while c is not None:
            if c.should_layout():
                yield c
            c = c.get_next_sibling()

    def _rows(self, w, width):
        """(column width, [(row height, [cards])])"""
        kids = list(self._kids(w))
        n = max(1, min(self.most, (width + self.gap) // (max([self.least()] + [c.measure(Gtk.Orientation.HORIZONTAL, -1)[0] for c in kids]) + self.gap)))
        cw = max(1, (width - self.gap * (n - 1)) // n)
        rows = [kids[i:i + n] for i in range(0, len(kids), n)]
        return cw, [(max(c.measure(Gtk.Orientation.VERTICAL, cw)[1] for c in r), r) for r in rows]

    def do_measure(self, w, orientation, for_size):
        if orientation == Gtk.Orientation.HORIZONTAL:
            mn = max([c.measure(orientation, -1)[0] for c in self._kids(w)] or [0])
            return mn, max(mn, self.least()) * 2 + self.gap, -1, -1
        rows = self._rows(w, for_size if for_size >= 0 else 1 << 14)[1]
        h = sum(r[0] for r in rows) + self.gap * max(0, len(rows) - 1)
        return h, h, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        cw, rows = self._rows(w, width)
        y = 0
        for h, row in rows:
            for i, c in enumerate(row):
                r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = i * (cw + self.gap), y, cw, h
                c.size_allocate(r, -1)
            y += h + self.gap


class SpareLayout(Gtk.LayoutManager):
    """Children in a row that can be done without: in a small window the ones that no longer fit are not shown."""
    __gtype_name__ = "MewSpareLayout"

    def __init__(self, gap=4):
        super().__init__()
        self.gap = gap

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def _kids(self, w):
        c = w.get_first_child()
        while c is not None:
            if c.should_layout():
                yield c
            c = c.get_next_sibling()

    def do_measure(self, w, orientation, _for_size):
        ms = [c.measure(orientation, -1)[1] for c in self._kids(w)]
        if orientation == Gtk.Orientation.HORIZONTAL:
            return 0, sum(ms) + self.gap * max(0, len(ms) - 1), -1, -1
        h = max(ms or [0])
        return h, h, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        x = 0
        for c in self._kids(w):
            cw = c.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
            fits = x + cw <= width
            c.set_child_visible(fits)
            if fits:
                r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = x, 0, cw, height
                c.size_allocate(r, -1)
            x += cw + self.gap


class RowLayout(Gtk.LayoutManager):
    """Children side by side at their own widths, the row as a whole in the middle. The ones named in `spare` are the first
    to go when the row gets less room than all of them need: they are not shown then, and the others close up."""
    __gtype_name__ = "MewRowLayout"

    def __init__(self, gap=8, spare=()):
        super().__init__()
        self.gap, self.spare = gap, tuple(spare)

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def _kids(self, w):
        c = w.get_first_child()
        while c is not None:
            if c.should_layout():
                yield c
            c = c.get_next_sibling()

    def _sum(self, kids):
        return sum(c.measure(Gtk.Orientation.HORIZONTAL, -1)[1] for c in kids) + self.gap * max(0, len(kids) - 1)

    def do_measure(self, w, orientation, _for_size):
        kids = list(self._kids(w))
        if orientation == Gtk.Orientation.HORIZONTAL:
            return self._sum([c for c in kids if c not in self.spare]), self._sum(kids), -1, -1
        h = max([c.measure(orientation, -1)[1] for c in kids] or [0])
        return h, h, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        kids = list(self._kids(w))
        show = kids if self._sum(kids) <= width else [c for c in kids if c not in self.spare]
        x = max(0, (width - self._sum(show)) // 2)
        for c in kids:
            c.set_child_visible(c in show)
            if c in show:
                cw = c.measure(Gtk.Orientation.HORIZONTAL, -1)[1]
                ch = min(height, c.measure(Gtk.Orientation.VERTICAL, -1)[1])
                r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = x, (height - ch) // 2, cw, ch
                c.size_allocate(r, -1)
                x += cw + self.gap


class PairLayout(Gtk.LayoutManager):
    """Two columns: the first takes `share` of the width, between `least` and `most()` pixels, the second takes the rest. A first
    column that is hidden takes nothing. on_width is told when the first column's width changes. picture: the first column is a
    cover, which is kept square."""
    __gtype_name__ = "MewPairLayout"

    def __init__(self, least, most, share, gap, on_width=None, picture=False):
        super().__init__()
        self.least, self.most, self.share, self.gap, self.on_width, self.picture = least, most, share, gap, on_width, picture
        self._w = 0

    def _first(self, width):
        return max(self.least, min(self.most(), int(width * self.share)))

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.HEIGHT_FOR_WIDTH if self.picture else Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, w, orientation, for_size):
        a = w.get_first_child(); b = a.get_next_sibling()
        two = a.should_layout()
        if orientation == Gtk.Orientation.HORIZONTAL:
            mb = b.measure(orientation, -1)
            return (self.least + self.gap if two else 0) + mb[0], (self.most() + self.gap if two else 0) + mb[1], -1, -1
        aw, bw = -1, -1
        if self.picture and for_size >= 0:
            aw = self._first(for_size)
            bw = max(for_size - aw - self.gap, b.measure(Gtk.Orientation.HORIZONTAL, -1)[0])
        ma, mb = a.measure(orientation, aw) if two else (0, 0), b.measure(orientation, bw)
        return max(ma[0], mb[0]), max(ma[1], mb[1]), -1, -1

    def do_allocate(self, w, width, height, _baseline):
        a = w.get_first_child(); b = a.get_next_sibling()
        x = 0
        if a.should_layout():
            aw = self._first(width)
            r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = 0, 0, aw, height
            if self.picture:
                mw, mh = a.get_margin_start() + a.get_margin_end(), a.get_margin_top() + a.get_margin_bottom()
                s = max(1, min(aw - mw, height - mh))
                r.width, r.height, r.y = s + mw, s + mh, (height - mh - s) // 2
            a.size_allocate(r, -1)
            x = aw + self.gap
            if aw != self._w:
                self._w = aw
                if self.on_width is not None:
                    self.on_width(aw)
        r = Gdk.Rectangle(); r.x, r.y, r.width, r.height = x, 0, max(1, width - x), height
        b.size_allocate(r, -1)


def wrap_row(gap=8, end=False, spread=False, center=False):
    """A row of buttons that goes on on a next line where it is too narrow for all of them (a small window, or a large size)."""
    b = Gtk.Box()
    b.set_layout_manager(WrapLayout(gap, end, spread, center))
    return b


def set_icon(btn, name, size=16):
    btn.set_child(icon(name, size))


def clear(box):
    c = box.get_first_child()
    while c is not None:
        n = c.get_next_sibling()
        box.remove(c)
        c = n


class Item(GObject.Object):
    """List row payload: d is the row's dict, key identifies it (queue id or track id)."""
    def __init__(self, d, key=None, n=0):
        super().__init__()
        self.d, self.key, self.n = d, key, n


_covers = weakref.WeakSet()
_shade = [0.0]


def shade_covers(amount):
    """Draw every cover through a thin dark veil (0 for none). A theme for sensitive eyes asks for it: a wall of covers is the
    brightest thing in the window, whatever the colors around it."""
    if amount != _shade[0]:
        _shade[0] = amount
        for c in list(_covers):
            c.queue_draw()


class Cover(Gtk.Widget):
    """Square picture with rounded corners, drawn at exactly the size asked for (sharp downscaling, no layout surprises).
    area: the part of the window it belongs to, whose size it follows; None for a picture that keeps its size or is sized by its owner."""
    __gtype_name__ = "MewCover"

    def __init__(self, size, css=(), area="main", most=200):
        super().__init__()
        self.size, self.tex, self.key = size if area is None else zpx(size, area, most), None, None
        if area is not None:
            self._zoomed = (size, area, most)
            _sized.add(self)
        self.req = None             # (art store, key, callback) of the cover it is waiting for, so the wait can be called off
        css = [css] if isinstance(css, str) else list(css)
        self.radius = {"mini": 10, "big": 22}.get(next((c for c in css if c in ("mini", "big")), None), 14)
        self.add_css_class("cover")
        for c in css:
            self.add_css_class(c)
        self.big = None
        self.least = None           # a cover whose owner fits it to the window: how small it may be squeezed until it is fitted again
        _covers.add(self)
        self.set_halign(Gtk.Align.CENTER); self.set_valign(Gtk.Align.CENTER)
        self.set_overflow(Gtk.Overflow.HIDDEN)

    def do_measure(self, orientation, for_size):
        if self.least is None:
            return self.size, self.size, -1, -1
        nat = self.size if for_size < 0 or orientation == Gtk.Orientation.HORIZONTAL else min(self.size, max(1, for_size))
        return min(nat, self.least), nat, -1, -1

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        if self.tex is None or w <= 0 or h <= 0:
            return
        moved = self.least is not None and w != h
        if moved:
            s = min(w, h); snap.save(); snap.translate(Graphene.Point().init((w - s) / 2, (h - s) / 2)); w = h = s
        rect = Graphene.Rect().init(0, 0, w, h)
        rr = Gsk.RoundedRect()
        rr.init_from_rect(rect, self.radius)
        snap.push_rounded_clip(rr)
        tw, th = self.tex.get_width(), self.tex.get_height()
        f = max(w / tw, h / th)
        dw, dh = tw * f, th * f
        # A small copy is made at exactly the size it is shown at, so it goes to the screen as it is. Only a picture that is being
        # shrunk a good deal needs the more careful filter, which makes the graphics chip build a set of reduced copies of it first.
        shrink = tw / max(1.0, dw * uiscale.sharp(self))
        snap.append_scaled_texture(self.tex, Gsk.ScalingFilter.TRILINEAR if shrink > 1.3 else Gsk.ScalingFilter.LINEAR, Graphene.Rect().init((w - dw) / 2, (h - dh) / 2, dw, dh))
        if _shade[0]:
            c = Gdk.RGBA(); c.red, c.green, c.blue, c.alpha = 0.02, 0.03, 0.028, _shade[0]       # field by field: values handed to RGBA() are ignored
            snap.append_color(c, rect)
        snap.pop()
        if moved:
            snap.restore()

    def set_texture(self, tex):
        self.tex = tex
        self.queue_draw()

    def resize(self, size):
        if size != self.size:
            self.size = size
            self.queue_resize()


LITTLE = 124         # the little copies are 112 pixels; a tenth more than that still looks sharp


def unbind_cover(cover):
    """The cover is no longer wanted here (its tile scrolled away or shows something else): call off the wait for it."""
    if cover.req is not None:
        art, key, cb = cover.req
        cover.req = None
        art.cancel(key, cb)
    cover.key = None
    cover.big = None


def _await(cover, art, key, ask, ph, has_picture):
    """Show what is in memory at once; otherwise a flat tile (or the stand-in), and the real picture when it has been opened."""
    unbind_cover(cover)
    cover.key = key
    def got(k, tex):
        if cover.req is not None and cover.req[1] == k:
            cover.req = None
        if cover.key == k:
            cover.set_texture(tex or ph())
    tex = ask(got) if (key is not None and has_picture) else None
    if tex is None and key is not None and has_picture:
        cover.req = (art, key, got)
    cover.set_texture(tex or (art.loading() if (has_picture and key is not None) else ph()))
    return tex is not None


def bind_album_cover(cover, art, album):
    """Show an album's cover in a Cover widget: at once if it is in memory, otherwise a flat tile first and the cover when it is there."""
    small = cover.size * uiscale.sharp(cover) <= LITTLE       # the little copy as long as it is sharp enough for the place
    ph = lambda: art.placeholder(f"{album.get('artist', '')}|{album.get('title', '')}", 96 if small else 176)
    return _await(cover, art, art.album_key(album, small), lambda got: art.request_album(album, got, small), ph, bool(album.get("art_src")))


def bind_album_cover_sized(cover, art, album, keep=False):
    """For the one big cover of a page: the wall copy at once, then the picture at exactly this widget's size on this screen.
    keep: the cover shows this album already and only its size changed, so what is there stays until the sharper one has come."""
    if not keep or cover.tex is None:
        bind_album_cover(cover, art, album)
    cover.big = None
    if not album.get("art_src"):
        return
    px = int(cover.size * max(1, uiscale.sharp(cover)))
    if px <= art.px:
        return
    key = art.album_key(album) + ("px", px)
    def got(k, tex):
        if tex is not None and cover.big == k:
            cover.key = k
            cover.set_texture(tex)
    cover.big = key
    tex = art.request_album_sized(album, px, got)
    if tex is not None:
        got(key, tex)


def bind_artist_cover(cover, art, ar):
    """The picture that stands for an artist or composer: their own, else the cover of one of their albums, else a stand-in."""
    key, name, src = art.artist_cover(ar)
    ph = lambda: art.placeholder(ar["name"])
    return _await(cover, art, key, lambda got: art.request(key, name, src, art.px, got), ph, src is not None)


def kept_popover(owner, name, parent):
    """One popover per purpose, made once and reused, never destroyed when it closes.
    Why: GTK (4.14) can go on treating a just-closed popover as the place the pointer was last seen. If the popover is torn down at
    that moment, the next time the window lays itself out GTK asks the dead popover's surface for a pointer update and the whole
    program crashes. A closed popover that is merely hidden keeps its surface, so that cannot happen. Its contents are replaced
    each time it opens."""
    pops = owner.__dict__.setdefault("_kept_pops", {})
    pop, par = pops.get(name, (None, None))
    if pop is None or par != parent:
        pop = Gtk.Popover()
        pop.add_css_class("mew-pop")
        pop.set_parent(parent)
        pops[name] = (pop, parent)
    return pop


def wheel_passes(scale):
    """The wheel goes past this slider to what lies around it. (GTK lets every slider that the pointer happens to cross take the wheel:
    whoever scrolls down a page then moves the sliders in it.)"""
    for c in list(scale.observe_controllers()):
        if isinstance(c, Gtk.EventControllerScroll):
            c.set_propagation_phase(Gtk.PropagationPhase.NONE)


def tall(child, width, most):
    """What a popover shows, `width` wide, scrolling where it is higher than `most`. The scrollbar has room of its own beside it:
    GTK takes that room from the contents without telling them, which cut off their right side."""
    sw = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=child, propagate_natural_height=True, max_content_height=int(most))
    sw.set_size_request(width + 14, -1)
    return sw


def open_popover(pop):
    """Opens it with nothing in it looking pointed at. Why: at the moment it appears its contents have no place yet and all lie on one
    spot, and just then GTK (4.14) looks for what is under the pointer: it finds the last of them and lights it up. So they cannot be
    found until the first frame, which is also when they get their places."""
    body = pop.get_child()
    if body is not None and not pop.get_visible():
        body.set_can_target(False)
        body.add_tick_callback(lambda w, _clock: w.set_can_target(True) or False)
    quiet_when_closed(pop)
    tips_let_through(pop)
    _hears(pop, True)
    pop.popup()


# ---- a hover text and the pointer ----
# A hover text is a small surface of its own, and GTK (4.14 to 4.24 at least) lets it take the pointer. It often lies over the next
# row of a list. A hand that goes from one row to the next and stops there is then on the hover text; GTK hides it for that, but on
# Wayland the pointer is not told until it moves again, and a press goes to the hidden hover text. What GTK remembers as pressed is
# later thrown away with it, without GTK noticing, and the next movement crashes the whole program (seen when three tracks of the
# queue were dragged one after another). The cure: a hover text takes no pointer at all. What lies under it gets everything.
_TIPS = weakref.WeakSet()


def tips_let_through(native):
    """Every hover text that opens at this window or popover, now or later, lets the pointer through."""
    if native in _TIPS:
        return
    _TIPS.add(native)
    def through(w):
        surface = w.get_surface()
        if surface is not None:
            surface.set_input_region(cairo.Region())
    def look(kids, pos, _gone, new):
        for i in range(pos, pos + new):
            w = kids.get_item(i)
            if w is None or w.__gtype__.name != "GtkTooltipWindow" or w in _TIPS:
                continue
            _TIPS.add(w)
            w.connect("realize", through)
            if w.get_realized():
                through(w)
    kids = native.observe_children()
    kids.connect("items-changed", look)
    native._tip_watch = kids
    look(kids, 0, 0, kids.get_n_items())


def all_tips_let_through():
    """For every window of Mewsic, now and later (its popovers: open_popover)."""
    tops = Gtk.Window.get_toplevels()
    def look(tops, pos, _gone, new):
        for i in range(pos, pos + new):
            w = tops.get_item(i)
            if w is not None:
                tips_let_through(w)
    tops.connect("items-changed", look)
    look(tops, 0, 0, tops.get_n_items())
    return tops


# ---- a closed popover and the pointer ----
# A closed popover keeps its surface (see kept_popover; GTK's own drop-down lists do the same). On X11, GTK (4.14) goes on sending
# that hidden surface a movement of the pointer whenever one is owed to it and the pointer is where the popover used to be: which
# is where it is right after an entry was chosen. GTK then takes the hidden popover for what is under the pointer, and the next
# press goes to it: a click on the spot does nothing, until the mouse has moved twice. Measured with Xvfb: about one click in six
# after a menu. Wayland sends a hidden surface nothing, so there nothing is changed.
# The cure: while a popover is closed, what GTK listens to its surface with is switched off; it is on again before the popover can
# be seen ("map"). The one thing lost with that is the surface's own news that the pointer has left it, so GTK is asked to look
# afresh at what is under the pointer in the window.
_SURFACE_EVENT = []


def _quiet_wanted(w):
    how = os.environ.get("MEWSIC_QUIET_POPOVERS", "")
    return how == "1" or (how != "0" and "X11" in type(w.get_display()).__name__)


def _hears(pop, on):
    st = pop.__dict__.get("_ears")
    if st is None:
        return
    sf = pop.get_surface()
    if not _SURFACE_EVENT:
        _SURFACE_EVENT.append(GObject.signal_lookup("event", Gdk.Surface))
    if on:
        was, st["off"] = st["off"], None
        if was is not None and sf is not None and (was is sf or was == sf):
            GObject.signal_handlers_unblock_matched(sf, GObject.SignalMatchType.ID, _SURFACE_EVENT[0], 0, None, None, None)
    elif st["off"] is None and sf is not None:
        GObject.signal_handlers_block_matched(sf, GObject.SignalMatchType.ID, _SURFACE_EVENT[0], 0, None, None, None)
        st["off"] = sf


def quiet_when_closed(pop):
    """From now on this popover takes nothing from the pointer while it is closed (see above). Once per popover; does nothing
    where it is not needed."""
    if "_ears" in pop.__dict__:
        return
    pop.__dict__["_ears"] = None
    if not _quiet_wanted(pop):
        return
    pop.__dict__["_ears"] = {"off": None}
    def closed(p):
        _hears(p, False)
        root = p.get_root()
        if root is not None:
            look_again(root)
    pop.connect("unmap", closed)
    pop.connect("map", lambda p: _hears(p, True))
    pop.connect("unrealize", lambda p: p.__dict__["_ears"].update(off=None))       # its surface goes, and what was switched off with it
    if not pop.get_mapped() and pop.get_realized():
        _hears(pop, False)


def _pointed_right(root):
    """Whether what is under the pointer in this window is also what GTK shows as pointed at. With the pointer outside the window,
    nothing in it may look pointed at."""
    sf = root.get_surface()
    seat = root.get_display().get_default_seat()
    ptr = seat.get_pointer() if seat is not None else None
    if sf is None or ptr is None:
        return True
    inside, x, y, _mask = sf.get_device_position(ptr)
    if not inside:
        w = root
        while w is not None:                # the way down from the window to what looks pointed at
            w.unset_state_flags(Gtk.StateFlags.PRELIGHT)
            k = w.get_first_child()
            while k is not None and not (k.get_state_flags() & Gtk.StateFlags.PRELIGHT):
                k = k.get_next_sibling()
            w = k
        return True
    tx, ty = root.get_surface_transform()
    w = root.pick(x - tx, y - ty, Gtk.PickFlags.DEFAULT)
    return w is None or bool(w.get_state_flags() & Gtk.StateFlags.PRELIGHT)


def look_again(root, tries=6):
    """Has GTK find out afresh what is under the pointer in this window. GTK does so by itself each time it has laid a window out;
    so a layout is asked for, then the turn in which GTK reads the pointer, and that again until it has come out right."""
    left = [tries]
    def ask():
        if not root.get_mapped():
            return False
        root.queue_allocate()
        GLib.timeout_add(30, read)
        return False
    def read():
        clock = root.get_frame_clock() if root.get_mapped() else None
        if clock is not None:
            clock.request_phase(Gdk.FrameClockPhase.FLUSH_EVENTS)
            GLib.timeout_add(30, check)
        return False
    def check():
        left[0] -= 1
        if left[0] > 0 and root.get_mapped() and not _pointed_right(root):
            ask()
        return False
    ask()


class Menu:
    """Small popup menu built from (label, icon, callback) entries; None makes a separator, a plain text a heading, and a list of
    entries a part of the menu that scrolls once it holds more than SOME of them.
    All of them share one popover per window (see kept_popover), anchored to the window's content and pointed at the place asked for."""
    SOME = 7

    def __init__(self, parent, entries, x=None, y=None, above=False):
        """above: opens upwards, for what sits at the foot of the window."""
        root = parent.get_root()
        anchor = root.get_child() if root is not None and root.get_child() is not None else parent
        self.pop = kept_popover(root if root is not None else parent, "menu", anchor)
        self.pop.set_has_arrow(False)
        self.pop.set_position(Gtk.PositionType.TOP if above else Gtk.PositionType.BOTTOM)
        self.pop.set_halign(Gtk.Align.START)
        r = Gdk.Rectangle()
        if x is not None:
            ok, pt = parent.compute_point(anchor, Graphene.Point().init(x, y))
            r.x, r.y, r.width, r.height = (int(pt.x), int(pt.y), 1, 1) if ok else (int(x), int(y), 1, 1)
        else:                       # below the widget that opened it
            ok, b = parent.compute_bounds(anchor)
            r.x, r.y, r.width, r.height = (int(b.get_x()), int(b.get_y()), max(1, int(b.get_width())), max(1, int(b.get_height()))) if ok else (0, 0, 1, 1)
        self.pop.set_pointing_to(r)
        self.pop.set_child(self._box(entries))
        open_popover(self.pop)

    def hold(self, opener):
        """The button it was opened with stays in sight and marked for as long as the menu is there."""
        opener.add_css_class("open")
        def closed(pop):
            pop.disconnect(h)
            opener.remove_css_class("open")
        h = self.pop.connect("closed", closed)
        return self

    def _box(self, entries):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        for e in entries:
            if e is None:
                box.append(Gtk.Separator()); continue
            if isinstance(e, list):
                part = self._box(e)
                if len(e) > self.SOME:
                    part = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=part, propagate_natural_height=True, propagate_natural_width=True,
                                              max_content_height=int((self.SOME + 0.5) * 39), overlay_scrolling=False)       # half an entry shows that there are more
                box.append(part)
                if len(e) > self.SOME:
                    box.append(Gtk.Separator())
                continue
            if isinstance(e, str):
                box.append(label(e, css="menu-head", ellipsize=False)); continue
            text, ic, cb = e
            b = button(ic, text, cb=None, css=("menu",))
            if ic:                          # a playlist's name can be any length
                l = b.get_child().get_last_child(); l.set_ellipsize(Pango.EllipsizeMode.END); l.set_max_width_chars(44)
            b.get_child().set_halign(Gtk.Align.START) if ic else b.set_halign(Gtk.Align.FILL)
            b.connect("clicked", lambda _b, cb=cb: (self.pop.popdown(), cb()))
            box.append(b)
        return box


class Swatch(Gtk.DrawingArea):
    """A theme's colors in small: its ground, a panel on it, a button, and its two accents. Drawn once."""
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.set_size_request(46, 28); self.set_valign(Gtk.Align.CENTER)
        self.set_draw_func(self._draw)

    def _draw(self, _a, cr, w, h):
        c = lambda k: cr.set_source_rgba(*themes.rgba(self.name, k))
        def rr(x, y, ww, hh, r):
            cr.new_sub_path()
            for cx, cy, a in ((x + ww - r, y + r, -90), (x + ww - r, y + hh - r, 0), (x + r, y + hh - r, 90), (x + r, y + r, 180)):
                cr.arc(cx, cy, r, math.radians(a), math.radians(a + 90))
            cr.close_path()
        rr(0.5, 0.5, w - 1, h - 1, 7); c("bg0"); cr.fill_preserve(); c("line"); cr.set_line_width(1); cr.stroke()
        rr(4, 4, 13, h - 8, 3.5); c("bg2"); cr.fill()
        rr(21, 5, 20, 8, 4); c("fill"); cr.fill()
        for i, k in enumerate(("accent", "accent2", "dim")):
            cr.arc(24 + i * 7.5, h - 8.5, 2.7, 0, 2 * math.pi); c(k); cr.fill()


class CatWidget(Gtk.DrawingArea):
    """Mew. Naps when nothing plays; while music plays the ears flick with the bass and the eyes blink now and then.
    The animation runs on a slow timer (20 times a second at most) and redraws only when something visibly changed, so a
    window that is just sitting there playing music costs next to nothing. `want` tells the engine whether anyone is watching."""
    RATE = 20

    def __init__(self, size, get_theme, level_fn=None, want=None, dance=lambda: True):
        super().__init__()
        self.set_size_request(size, size)
        self.get_theme, self.level_fn, self.want, self.dance = get_theme, level_fn, want, dance
        self.playing = False
        self.timer = 0
        self.ear = 0.0; self.blink = 0.0; self.next_blink = time.monotonic() + 2
        self._shown = (None, None)
        self.set_draw_func(self._draw)
        self.connect("map", lambda *_: self.refresh()); self.connect("unmap", lambda *_: self.refresh())

    def set_playing(self, on):
        self.playing = on
        self.refresh()
        self.queue_draw()

    def refresh(self):
        """Start or stop the animation: it runs only while music plays, the window is on screen, and dancing is switched on."""
        root = self.get_root()
        hidden = bool(root is not None and hasattr(root, "is_suspended") and root.is_suspended())
        run = self.playing and seen(self) and not hidden and self.dance()
        if run and not self.timer:
            if self.want:
                self.want(self.RATE)
            self.timer = GLib.timeout_add(1000 // self.RATE, self._on_timer)
        elif not run and self.timer:
            GLib.source_remove(self.timer); self.timer = 0
            if self.want:
                self.want(0)
            self.ear = 0.0; self.blink = 0.0
            self.queue_draw()

    def _on_timer(self):
        now = time.monotonic()
        lvl = self.level_fn() if self.level_fn else 0.0
        self.ear += (min(1.0, lvl) * 0.34 - self.ear) * 0.6
        if now > self.next_blink:
            self.blink = 1.0; self.next_blink = now + random.uniform(2.5, 6)
        else:
            self.blink = max(0.0, self.blink - 0.36)
        state = (round(self.ear / 0.04), round(self.blink, 1))     # steps smaller than this move the ear by less than a pixel
        if state != self._shown:          # nothing moved enough to see: leave the picture alone
            self._shown = state
            self.queue_draw()
        return True

    def _draw(self, _a, cr, w, h):
        th = self.get_theme()
        fur = themes.rgba(th, "text"); a1 = themes.rgba(th, "accent"); a2 = themes.rgba(th, "accent2"); dark = themes.rgba(th, "bg0")
        r = min(w, h) * 0.36
        catart.draw_cat(cr, w / 2, h * 0.56, r, fur=fur, accent=a1, accent2=a2, dark=dark, blink=self.blink, ear=-self.ear,
                        mood="open" if self.playing else "sleep", glow=0.5 if self.playing else 0.0)


def chip_button(text, tip=None, cb=None, css=()):
    """A small rounded label that can be clicked (genre and style chips)."""
    b = Gtk.Button(label=text, can_shrink=True); b.add_css_class("chipbtn")
    for c in ((css,) if isinstance(css, str) else css):
        if c:
            b.add_css_class(c)
    if tip:
        b.set_tooltip_text(tip)
    if cb:
        b.connect("clicked", lambda *_: cb())
    return b


def set_heart(btn, on, what="track"):
    """Show a heart button as given or not."""
    mark_on(btn, on)
    btn.set_tooltip_text(f"Remove the heart from this {what}" if on else f"Give this {what} a heart: it goes to the Favorites auto playlist")


def add_button(cb, css=(), size=16):
    """The icon that stands beside a track's heart: put this one track into a playlist."""
    b = button("playlist-add", tip=ADD_TIP, css=("flat", "round", "add-to", *css), size=size)
    b.connect("clicked", lambda *_: cb(b))
    return b


ADD_TIP = "Add this track to a playlist"
LEAP_TIP = ("Next album (Ctrl+Shift+Right): on to the next album in the queue.\n"
            "If the queue has no other album, one is added and played, picked at random from what the Albums page is set to: "
            "the genres chosen there, or the set it shows.\n"
            "Right-click: another album by this artist, in the same style or of the same decade.")


def allow_add(btn, t):
    """Playlists hold tracks of the library only: no track, or a file from outside it, has nothing to add."""
    outside = bool(t and t.get("outside"))
    btn.set_sensitive(bool(t) and not outside)
    btn.set_tooltip_text("This file is not in your library, and playlists hold tracks of the library only" if outside else ADD_TIP)


class TrackList(Gtk.ScrolledWindow):
    """Virtualised list of tracks. kind: 'album' (track numbers), 'queue' (remove buttons), 'work' (a composer's works: the
    first row of a work in several parts carries the work's name above it), 'plain'.
    With header=True the list can carry one widget above its first row that scrolls along with it (search results use this)."""
    def __init__(self, app, kind="plain", on_activate=None, menu_fn=None, show_cover=False, show_album=True, header=False, on_move=None, on_key=None):
        """on_move(key, before): rows can be dragged to another place; called when one was let go in front of the row with
        the key `before` (None: below the last). on_key(keyval, state, selected item): keys pressed in the list, before the
        list itself sees them; returns True for the ones it has dealt with."""
        super().__init__(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, hexpand=True)
        self.app, self.kind, self.on_activate, self.menu_fn = app, kind, on_activate, menu_fn
        self.on_move, self.on_key = on_move, on_key
        self._drag = None              # while the mouse is down on a row: see _drag_begin
        self._mark_at = None           # the row that shows where a dragged one would land
        self._show_key, self._show_wait = None, False          # see _show_soon
        self.show_cover, self.show_album = show_cover, show_album
        self.store = Gio.ListStore(item_type=Item)
        model = self.store
        if header:    # one section holding every row; GTK gives each section a header, which is where the widget goes
            model = Gtk.SortListModel(model=self.store, section_sorter=Gtk.CustomSorter.new(lambda a, b, _d: 0, None))
        self.sel = Gtk.SingleSelection(model=model, autoselect=False, can_unselect=True)
        f = Gtk.SignalListItemFactory()
        f.connect("setup", self._setup); f.connect("bind", self._bind); f.connect("unbind", self._unbind)
        self.view = Gtk.ListView(model=self.sel, factory=f)
        self.header_widget = None
        self._hdr = None
        if header:
            hf = Gtk.SignalListItemFactory()
            hf.connect("setup", self._hdr_setup); hf.connect("teardown", self._hdr_teardown)
            self.view.set_header_factory(hf)
        self.view.connect("activate", lambda _v, pos: self.on_activate and self.on_activate(pos, self.store.get_item(pos)))
        self.set_child(self.view)
        self.set_size_request(-1, 150)         # a few rows stay in sight however low the window is
        self.rows = {}
        self.current_key = None
        self._built = weakref.WeakSet()        # every row there is, showing or waiting to be used again
        self._album_w, self._fit_id = None, 0
        if show_album:
            _lists.add(self)
            self.get_hadjustment().connect("notify::page-size", lambda *_: self.fit_later())
        if on_move is not None:
            # Rows are moved by a gesture of Mewsic's own, not by the desktop's drag and drop: it works the same on every
            # desktop and on Windows, and nothing can be dropped anywhere but in this list.
            # (It listens after the rows and their buttons have: a press on a row's button is the button's alone.)
            g = Gtk.GestureDrag(button=1)
            g.connect("drag-begin", self._drag_begin); g.connect("drag-update", self._drag_update)
            g.connect("drag-end", self._drag_end); g.connect("cancel", lambda *_: self._drag_over())
            self.view.add_controller(g)
            self._dragger = g
        if on_move is not None or on_key is not None:
            k = Gtk.EventControllerKey(); k.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            k.connect("key-pressed", self._key)
            self.add_controller(k)

    def fit_later(self):
        if not self._fit_id:
            self._fit_id = GLib.idle_add(self._fit_columns, priority=GLib.PRIORITY_HIGH_IDLE)

    def _fit_columns(self):
        """The album column gives way in a narrow list. First it gets narrower; then it goes, and the album is named after the artist."""
        self._fit_id = 0
        width = self.get_hadjustment().get_page_size()
        if width < 2:
            return False
        free = width - 84 - zpx(134) - ((12 + zpx(38)) if self.show_cover else 0)       # what is left for title and album beside everything else
        w = 0 if free < zpx(250) else min(zpx(230, most=125), int(free * 0.42) // 6 * 6)
        if w != self._album_w:
            swap = (w == 0) != (self._album_w == 0)
            self._album_w = w
            for row in list(self._built):
                self._fit_row(row)
                if swap and row.item is not None:
                    self._subtitle(row, row.item.d)
        return False

    def _fit_row(self, row):
        w = self._album_w
        row.album.set_visible(w != 0)
        row.album.set_size_request(zpx(230, most=125) if w is None else w, -1)

    def set_header(self, widget):
        """Put this widget above the first row (None removes it)."""
        if self._hdr is not None:
            self._hdr.set_child(None)
        self.header_widget = widget
        if self._hdr is not None and widget is not None:
            self._hdr.set_child(widget)

    def _hdr_setup(self, _f, h):
        if self._hdr is not None and self._hdr is not h:
            self._hdr.set_child(None)
        self._hdr = h
        if self.header_widget is not None:
            h.set_child(self.header_widget)

    def _hdr_teardown(self, _f, h):
        h.set_child(None)
        if self._hdr is h:
            self._hdr = None

    def set_tracks(self, tracks, keys=None):
        self.rows.clear()
        self.store.splice(0, self.store.get_n_items(), [Item(t, keys[i] if keys else t["id"], i) for i, t in enumerate(tracks)])

    def keys(self):
        return [self.store.get_item(i).key for i in range(self.store.get_n_items())]

    def update(self, tracks, keys):
        """set_tracks for a list that is on screen and has changed a little (the queue after an edit). One row moved, rows
        taken out or rows put in are done as just that, so that everything else keeps its place on screen and the list is
        not built anew; anything more is. Returns True when it was done the small way."""
        old, new = self.keys(), list(keys)
        if old == new:
            return self._renumber(tracks)
        st, have, want = self.store, set(old), set(new)
        if len(have) != len(old) or len(want) != len(new):          # a key twice: not a list this can be done for
            self.set_tracks(tracks, keys); return False
        if have == want:
            i = next(n for n, (a, b) in enumerate(zip(old, new)) if a != b)
            for k in (old[i], new[i]):                              # it went down from here, or came up to here
                if [x for x in old if x != k] == [x for x in new if x != k]:
                    it = st.get_item(old.index(k))
                    st.remove(old.index(k)); st.insert(new.index(k), it)
                    return self._renumber(tracks)
        elif want < have and new == [k for k in old if k in want]:
            for pos in [n for n, k in enumerate(old) if k not in want][::-1]:
                st.remove(pos)
            return self._renumber(tracks)
        elif have < want and old == [k for k in new if k in have]:
            for pos, k in enumerate(new):
                if k not in have:
                    st.insert(pos, Item(tracks[pos], k, pos))
            return self._renumber(tracks)
        self.set_tracks(tracks, keys)
        return False

    def _renumber(self, tracks):
        """Rows changed places: every row's number is its place again, also on the rows that are on screen (and each row
        holds the track as it is known now)."""
        for i in range(self.store.get_n_items()):
            it = self.store.get_item(i)
            it.n, it.d = i, tracks[i]
        if self.kind != "album" and self.kind != "work":
            for rows in self.rows.values():
                for row in rows:
                    if row.item is not None:
                        row.num.set_label(str(row.item.n + 1))
        return True

    def select_key(self, key, focus=True):
        """Select the row with this key and bring it into view; focus: the keyboard is on it as well."""
        for i in range(self.store.get_n_items()):
            if self.store.get_item(i).key == key:
                self.view.scroll_to(i, Gtk.ListScrollFlags.SELECT | (Gtk.ListScrollFlags.FOCUS if focus else Gtk.ListScrollFlags.NONE), None)
                self._show_soon(key)
                return i
        return -1

    def _show_soon(self, key):
        """Brings the row into view once more when the list has been laid out again. Why: a row that has only just come into the
        list (a moved one is taken out and put in) has no place yet, and GTK does not scroll to what has no place. The second
        frame from now is the first that comes after a layout."""
        self._show_key = key
        if self._show_wait:
            return
        frames = [0]
        def tick(_w, _clock):
            frames[0] += 1
            if frames[0] < 2:
                return True
            self._show_wait = False
            for i in range(self.store.get_n_items()):
                if self.store.get_item(i).key == self._show_key:
                    self.view.scroll_to(i, Gtk.ListScrollFlags.NONE, None)
                    break
            return False
        self._show_wait = True
        self.view.add_tick_callback(tick)

    def select_index(self, i):
        n = self.store.get_n_items()
        if n:
            self.view.scroll_to(max(0, min(n - 1, i)), Gtk.ListScrollFlags.SELECT | Gtk.ListScrollFlags.FOCUS, None)

    # ---- keys, and dragging a row to another place
    def _key(self, _c, keyval, _code, state):
        if keyval == Gdk.KEY_Escape and self.drag_cancel():
            return True
        return bool(self.on_key and self.on_key(keyval, state, self.sel.get_selected_item()))

    def drag_cancel(self):
        """Call off the drag that is under way (Escape). Returns whether there was one."""
        d = self._drag
        if d is None or not d["on"]:
            return False
        self._dragger.reset()                   # (its 'cancel' tidies up; once more here, in case it did not come)
        self._drag_over()
        return True

    DRAG_FROM = 8           # pixels the mouse has to travel with the button down before a row is taken along
    EDGE = 44               # pixels at the top and the foot of the list where a drag makes it scroll

    def _row_at(self, x, y):
        """The row (the box of a track) that is drawn at this place of the list, or None; and whether a button is there."""
        w = self.view.pick(x, y, Gtk.PickFlags.DEFAULT)
        button_ = False
        while w is not None and w is not self.view:
            if isinstance(w, Gtk.Button):
                button_ = True
            if getattr(w, "item", None) is not None and w.has_css_class("trow"):
                return w, button_
            w = w.get_parent()
        return None, button_

    def _drag_begin(self, g, x, y):
        self._drag = None
        dev = g.get_current_event_device()
        touch = dev is not None and dev.get_source() == Gdk.InputSource.TOUCHSCREEN          # a finger scrolls the list
        row, on_button = self._row_at(x, y)
        if touch or row is None or on_button or self.store.get_n_items() < 2:
            return
        self._drag = {"key": row.item.key, "x": x, "y": y, "at": y, "on": False, "timer": 0}

    def _drag_update(self, g, dx, dy):
        d = self._drag
        if d is None:
            return
        d["at"] = d["y"] + dy
        if not d["on"]:
            if dx * dx + dy * dy < self.DRAG_FROM ** 2:
                return
            d["on"] = True
            g.set_state(Gtk.EventSequenceState.CLAIMED)           # from here on it is a move: the click that began it selects nothing more and plays nothing
            # Nothing in the list counts as pointed at while a row is carried: no row lights up, no hover text comes. And GTK needs
            # it so: the row the button went down on leaves the screen when the list scrolls, GTK (4.14) then looks for what is
            # under the pointer instead, and at the button's coming up takes that for what was pressed ("Broken accounting of
            # active state", four times). With nothing in the list to find, it comes out right. The drag itself goes on: the
            # pointer belongs to the list for as long as the button is down.
            self.view.set_can_target(False)
            self.view.set_cursor(Gdk.Cursor.new_from_name("grabbing", None))
            for row in self.rows.get(d["key"], ()):
                row.add_css_class("dragging")
            d["timer"] = GLib.timeout_add(30, self._drag_scroll)
        self._drag_show()

    def _drag_target(self):
        """(the row the pointer is over or nearest to, True when it is over that row's lower half), or (None, False)."""
        d, best = self._drag, None
        for rows in self.rows.values():
            for row in rows:
                cell = row.get_parent()
                while cell is not None and cell.get_parent() is not self.view:        # the list's own wrapper around a row
                    cell = cell.get_parent()
                ok, b = (cell or row).compute_bounds(self.view)
                if not ok or row.item is None:
                    continue
                top, h = b.get_y(), b.get_height()
                dist = 0 if top <= d["at"] < top + h else min(abs(d["at"] - top), abs(d["at"] - top - h))
                if best is None or dist < best[0]:
                    best = (dist, row, cell or row, d["at"] >= top + h / 2)
        return (best[1], best[2], best[3]) if best else (None, None, False)

    def _drag_show(self):
        """Draw the line where the dragged row would land."""
        row, cell, below = self._drag_target()
        mark = (cell, "drop-after" if below else "drop-before") if row is not None and row.item.key != self._drag["key"] else None
        if mark != self._mark_at:
            if self._mark_at is not None:
                self._mark_at[0].remove_css_class(self._mark_at[1])
            self._mark_at = mark
            if mark is not None:
                mark[0].add_css_class(mark[1])
        self._drag["to"] = (row.item.key, below) if row is not None else None

    def _drag_scroll(self):
        """While a row is held near the top or the foot of the list, the list scrolls under it."""
        d = self._drag
        if d is None or not d["on"]:
            return False
        adj, h = self.get_vadjustment(), self.view.get_height()
        near = (self.EDGE - d["at"]) if d["at"] < self.EDGE else ((d["at"] - (h - self.EDGE)) if d["at"] > h - self.EDGE else 0)
        if near > 0:
            step = (3 + min(1.0, near / self.EDGE) * 15) * (-1 if d["at"] < self.EDGE else 1)
            to = max(adj.get_lower(), min(adj.get_upper() - adj.get_page_size(), adj.get_value() + step))
            if to != adj.get_value():
                adj.set_value(to)
                self._drag_show()
        return True

    def _drag_end(self, g, dx, dy):
        d = self._drag
        if d is None or not d["on"]:
            self._drag = None
            return
        d["at"] = d["y"] + dy
        self._drag_show()
        to, key = d.get("to"), d["key"]
        self._drag_over()
        if to is None or to[0] == key:
            return
        keys = self.keys()
        i = keys.index(to[0]) + (1 if to[1] else 0)
        # once the mouse button's coming up has been dealt with everywhere: the row it went down on is taken out of the list by this
        GLib.idle_add(lambda: self.on_move(key, keys[i] if i < len(keys) else None) and False)

    def _drag_over(self):
        """A drag has ended, one way or another: everything it changed on screen is put back."""
        d, self._drag = self._drag, None
        if self._mark_at is not None:
            self._mark_at[0].remove_css_class(self._mark_at[1]); self._mark_at = None
        if d is not None:
            if d["timer"]:
                GLib.source_remove(d["timer"])
            self.view.set_can_target(True)
            self.view.set_cursor(None)
            for rows in self.rows.values():
                for row in rows:
                    row.remove_css_class("dragging")

    def tracks(self):
        return [self.store.get_item(i).d for i in range(self.store.get_n_items())]

    def set_current(self, key):
        old, self.current_key = self.current_key, key
        for k in (old, key):
            for row in self.rows.get(k, ()):
                self._mark(row, k == key and key is not None)

    def scroll_to_key(self, key):
        for i in range(self.store.get_n_items()):
            if self.store.get_item(i).key == key:
                self.view.scroll_to(i, Gtk.ListScrollFlags.NONE, None); break

    def _mark(self, row, on):
        (row.add_css_class if on else row.remove_css_class)("playing")
        row.num_stack.set_visible_child_name("eq" if on else "num")
        self._say(row, on)

    def _say(self, row, on):
        """The row in words for screen readers."""
        t = row.item.d if row.item is not None else {}
        d = int(t.get("duration") or 0)
        row.li.set_accessible_label(", ".join(x for x in ("Playing now" if on else "", (t.get("_title") if self.kind == "work" else None) or t.get("title") or "", t.get("artist") or "",
                                                          t.get("album") if self.show_album or self.kind == "queue" else "", spoken_time(d), "favorite" if t.get("loved") else "") if x))

    def set_loved(self, tid, at):
        """A track's heart changed somewhere: bring this list's copy and any row showing it up to date."""
        for i in range(self.store.get_n_items()):
            d = self.store.get_item(i).d
            if d.get("id") == tid:
                d["loved"] = at
        for rows in self.rows.values():
            for row in rows:
                if row.item is not None and row.item.d.get("id") == tid:
                    set_heart(row.heart, at is not None)
                    self._say(row, row.item.key == self.current_key)

    def _love(self, row):
        if row.item is not None and row.item.d.get("id") is not None:
            self.app.core.set_loved("track", row.item.d["id"], not row.item.d.get("loved"))

    def _setup(self, _f, li):
        row = Gtk.Box(spacing=12); row.add_css_class("trow")
        row.num = label("", css="num", xalign=1.0); sized(row.num, 30)
        row.num_stack = Gtk.Stack(); row.num_stack.add_named(row.num, "num"); eq = icon("viz", 14); eq.add_css_class("num"); eq.set_halign(Gtk.Align.END); row.num_stack.add_named(eq, "eq")
        row.append(row.num_stack)
        if self.show_cover:
            row.cover = Cover(38, "mini"); row.append(row.cover)
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True, valign=Gtk.Align.CENTER)
        row.title = label("", css="title"); row.sub = label("", css=("dim", "small"))
        v.append(row.title); v.append(row.sub); row.append(v)
        if self.show_album:
            row.album = label("", css=("dim", "small"), width_chars=1); row.album.set_hexpand(False); row.album.set_max_width_chars(1); row.append(row.album)
            self._built.add(row); self._fit_row(row)
        row.heart = button("heart", css=("flat", "round", "rowbtn", "heart"), size=13)
        row.heart.connect("clicked", lambda b, row=row: self._love(row))
        row.append(row.heart)
        if self.kind == "queue":           # the other lists have it in the menu at the end of the row; here that place removes from the queue
            row.addb = add_button(lambda b, row=row: row.item is not None and self.app.add_track_menu(b, row.item.d), css=("rowbtn",), size=13)
            row.append(row.addb)
        row.time = label("", css="time", xalign=1.0); sized(row.time, 48); row.append(row.time)
        row.more = button("close" if self.kind == "queue" else "more", tip="Remove from the queue" if self.kind == "queue" else "More actions for this track", css=("flat", "round", "rowbtn"), size=13)
        row.more.connect("clicked", lambda b, row=row: self._more(row))
        row.append(row.more)
        g = Gtk.GestureClick(button=3)
        g.connect("pressed", lambda g, n, x, y, row=row: self.menu_fn and row.item and self.menu_fn(row, row.item, x, y))
        row.add_controller(g)
        row.item, row.li = None, li
        if self.kind == "work":            # room above the row for the name of the work it starts
            outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            row.head = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, visible=False); row.head.add_css_class("work-head")
            row.head_title = label("", css="work-title"); row.head_sub = label("", css=("dim", "small"))
            row.head.append(row.head_title); row.head.append(row.head_sub)
            outer.append(row.head); outer.append(row)
            outer.row = row
            li.set_child(outer)
        else:
            li.set_child(row)

    def _more(self, row):
        if not row.item:
            return
        if self.kind == "queue":
            self.app.core.remove([row.item.key])
        elif self.menu_fn:
            self.menu_fn(row.more, row.item, None, None)

    def _subtitle(self, row, t):
        """The small line under a track's title."""
        sub = t.get("artist") or ""
        if (not self.show_album or self._album_w == 0) and self.kind != "album" and t.get("album"):
            sub = f"{sub} · {t['album']}" if sub else t["album"]
        if self.kind == "work" and "_sub" in t:      # these keys ride along into the queue, where the full title is wanted again
            sub = t["_sub"]
        if t.get("_hide_sub"):
            sub = ""
        row.sub.set_label(sub); row.sub.set_visible(bool(sub))

    def _bind(self, _f, li):
        row, it = li.get_child(), li.get_item()
        row = getattr(row, "row", row)
        t = it.d
        row.item = it
        if self.kind == "work":
            row.num.set_label(t.get("_num") or "")
            h = t.get("_head")
            row.head.set_visible(bool(h))
            if h:
                row.head_title.set_label(h["title"])
                row.head_sub.set_label(" · ".join(x for x in (h["sub"], f"{h['n']} parts", fmt_long(h["duration"])) if x))
        else:
            row.num.set_label(str(t.get("_num") or t.get("trackno") or "") if self.kind == "album" else str(it.n + 1))
        row.title.set_label((t.get("_title") if self.kind == "work" else None) or t.get("title") or "")
        self._subtitle(row, t)
        set_heart(row.heart, bool(t.get("loved")))
        row.heart.set_sensitive(not t.get("outside")); row.heart.set_opacity(0.0 if t.get("outside") else 1.0)      # a file from outside the library has no heart to give
        if self.kind == "queue":
            allow_add(row.addb, t); row.addb.set_opacity(0.0 if t.get("outside") else 1.0)
        if self.show_album:
            row.album.set_label(t.get("album") or "")
        row.time.set_label(fmt_time(t.get("duration")))
        row.set_tooltip_text(f"{t.get('title', '')}\n{t.get('artist', '')} · {t.get('album', '')}\n{fmt_format(t)}" + (f"\nPlayed {t['play_count']} time{'s' if t['play_count'] != 1 else ''}" if t.get("play_count") else "") + "\nDouble-click to play")
        if self.show_cover:
            a = self.app.album_row(t.get("album_id"))
            if a:
                bind_album_cover(row.cover, self.app.art, a)
            else:
                unbind_cover(row.cover); row.cover.set_texture(self.app.art.placeholder(t.get("title") or "?"))
        self.rows.setdefault(it.key, set()).add(row)
        self._mark(row, it.key == self.current_key)
        if self.on_move is not None:            # a row that scrolls back into view while it is being dragged is still the dragged one; any other is not
            d = self._drag
            (row.add_css_class if d is not None and d["on"] and it.key == d["key"] else row.remove_css_class)("dragging")

    def _unbind(self, _f, li):
        row, it = li.get_child(), li.get_item()
        row = getattr(row, "row", row)
        s = self.rows.get(it.key)
        if s:
            s.discard(row)
            if not s:
                self.rows.pop(it.key, None)
        row.item = None
        if self.show_cover:
            unbind_cover(row.cover)
