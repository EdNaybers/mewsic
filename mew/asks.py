"""The two things Mewsic asks about before it does them, each of them once: making copies of the covers for another size, and
opening music files for the whole desktop. Both can be changed in Settings at any time."""
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
from . import backup, config
from .widgets import label, button


def choice(title, text, cb):
    """A wide button with a line that says what it is and a few words about it."""
    b = Gtk.Button(); b.add_css_class("choice")
    v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    v.append(label(title, css="name", wrap=True)); v.append(label(text, css=("dim", "small"), wrap=True))
    b.set_child(v)
    b.update_property([Gtk.AccessibleProperty.LABEL, Gtk.AccessibleProperty.DESCRIPTION], [title, text])
    b.connect("clicked", lambda _b: cb())
    return b


def resizing(app, then, parent=None, px=0):
    """Covers of another size are new files on this computer. Say so before the first ones are made, let people choose, and then go
    on with what they asked for. px: the size the copies would have."""
    s = app.core.settings
    if getattr(app, "_asking", None) is not None:          # a slider being dragged asks at every step
        return
    n = app.core.db.val("SELECT COUNT(*) FROM albums WHERE art_src IS NOT NULL") or 0
    w, box = app.dialog("Larger and smaller", 500, parent)
    app._asking = w
    w.connect("close-request", lambda *_: setattr(app, "_asking", None) and False)
    box.append(label("Larger and smaller covers", css="h2", wrap=True))
    box.append(label("Mewsic shows covers from small copies, made at exactly the size they have on your screen. That is what keeps them sharp and "
                     "the walls quick. For another size there are no copies yet. What should it do?", wrap=True))
    def pick(mode):
        w.close()
        s.set("resizing", mode)
        then()
    size = f"about {backup.fmt_size(app.art.estimate(px, n))} for your {n:,} covers" if n else "about 60 kB for every cover"
    box.append(choice("Make copies for each size I use", f"Sharp at every size. A size takes {size}. The last {app.art.kept()} sizes are kept, so going back to one is immediate. They are in {config.cache_path('thumbs')}", lambda: pick("sharp")))
    box.append(choice("Use the copies there are", "No new files. Covers look a little softer the larger they are shown.", lambda: pick("soft")))
    box.append(label("Your music files and your covers themselves are not changed either way. Settings, under Look, has this choice too.", css=("dim", "small"), wrap=True))
    row = Gtk.Box(halign=Gtk.Align.END); row.append(button(text="Leave the size as it is", cb=w.close)); box.append(row)
    w.present()
    return w


def default_player(app):
    """Offer to open music files for the file manager: once ever, as a line in Lately with a dot on its paw, while something plays, and not on the
    first day. Whatever the answer, or if there is none, it is not asked again."""
    from . import defaultapp
    s = app.core.settings
    if s.get("default_asked") or (s.get("starts") or 0) < 2 or app.core.player.state != "playing" or app.lately.dot() or not defaultapp.installed():
        return False
    s.set("default_asked", True)
    if defaultapp.is_mewsic():
        return False
    was = defaultapp.current()[1]
    def yes():
        err = defaultapp.take(s)
        app.core.notify(err or "Double-clicking a music file opens it in Mewsic from now on." + (f" Settings, under Opening music files, gives them back to {was}." if was else ""), "warn" if err else "ok")
    app.core.notify("Open music files in Mewsic when you double-click them?" + (f" At the moment {was} opens them." if was else ""), "info", [("Yes", yes), ("No", lambda: None)])
    return True
