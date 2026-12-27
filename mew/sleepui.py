"""The sleep timer on screen: the moon button with a word beside it while the timer is set, and its list of choices."""
import math
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk
from .widgets import label, button, mark_on, named, kept_popover, open_popover, fmt_time, wrap_row

TIMES = [(15, "15 min"), (30, "30 min"), (45, "45 min"), (60, "1 hour"), (90, "1½ hours"), (120, "2 hours")]
IDLE_TIP = "Sleep timer: have the music stop by itself, after this track, after this album, or after a while"
FINISH_TIP = ("Off: the music is turned down over the last eight seconds and stops on time, in the middle of a track if need be. Play goes on from there.\n"
              "On: nothing is turned down. When the time is up, the track that is playing is played to its end, and then the music stops.")


def short(st):
    """The timer in a word or two, for beside its button: 'Track', 'Album', '17 min', '1:05 h'."""
    if not st:
        return ""
    if st["mode"] != "time":
        return "Track" if st["mode"] == "track" else "Album"
    m = max(1, int(math.ceil((st["left"] or 0.0) / 60.0 - 1e-6)))
    return f"{m} min" if m < 60 else f"{m // 60}:{m % 60:02d} h"


def sentence(core):
    s = core.sleep_said()
    return s[:1].upper() + s[1:]


def sync(btn, core):
    """Light the moon button and put the timer's word beside it. Returns the word ("" while the timer is off)."""
    st = core.sleep_state()
    text = short(st)
    lab = btn.get_child().get_last_child()
    if lab.get_label() != text:
        lab.set_label(text)
    lab.set_visible(bool(text))
    if bool(st) != btn.has_css_class("on"):
        mark_on(btn, bool(st))
    tip = ("Sleep timer: " + core.sleep_said() + "\nClick to change it or to turn it off.") if st else IDLE_TIP
    if btn.get_tooltip_text() != tip:
        btn.set_tooltip_text(tip)
    return text


def make_button(app, below=False):
    """The moon. It opens the list; while the timer is set it is lit and says what it waits for. below: the list opens
    downwards (in the compact player; at the foot of the big window it opens upwards)."""
    b = button("sleep", "", tip=IDLE_TIP, css=("toggle", "sleep"))
    b.get_child().get_last_child().set_visible(False)
    b.connect("clicked", lambda btn: popover(app, btn, below))
    return b


def popover(app, parent, below=False):
    """The list at the moon: the three ways the music can stop by itself, and Off."""
    core, s = app.core, app.core.settings
    pop = kept_popover(parent.get_root() or app, "sleep", parent)
    pop.set_position(Gtk.PositionType.BOTTOM if below else Gtk.PositionType.TOP)
    st, pv = core.sleep_state(), core.sleep_preview()
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5); box.set_size_request(322, -1); box.add_css_class("sleep-pop")
    box.append(label("Sleep timer", css="h2"))
    intro = label("Have the music stop by itself. It stops there with Repeat or Keep going on as well.", css=("dim", "small"), wrap=True)
    intro.set_max_width_chars(42); intro.set_margin_bottom(4); box.append(intro)

    def choose(mode, minutes=0):
        pop.popdown()
        core.set_sleep(mode, minutes, finish=bool(s.get("sleep_finish")))

    def row(mode, title, sub, can):
        b = Gtk.Button(); b.add_css_class("pick-row")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        v.append(label(title, css="name")); v.append(label(sub, css=("dim", "small")))
        b.set_child(v); named(b, f"{title}: {sub}")
        b.set_sensitive(can)
        mark_on(b, bool(st and st["mode"] == mode))
        b.connect("clicked", lambda _b: choose(mode))
        box.append(b)
        return b

    live, more = pv["track"] is not None, pv["more"]
    nothing = "Nothing is there to play"
    row("track", "After this track", f"{fmt_time(pv['track'])} to go" if live else nothing, live)
    last = "No more of it follows in the shuffled order" if s.get("shuffle") else "This is its last track"
    row("album", "After this album", ((f"{more} more track{'s' if more != 1 else ''}" if more else last) + f", {fmt_time(pv['album'])} to go") if live else nothing, live)
    box.append(label("IN A WHILE", css="section-head"))
    times = wrap_row(6); times.set_margin_start(10)
    for m, text in TIMES:
        b = button(text=text, css="when", cb=lambda m=m: choose("time", m))
        mark_on(b, bool(st and st["mode"] == "time" and abs((core.sleep or {}).get("minutes", 0) - m) < 0.01))
        times.append(b)
    box.append(times)
    other = Gtk.Box(spacing=8); other.set_margin_start(10); other.set_margin_top(4)
    spin = Gtk.SpinButton.new_with_range(1, 720, 1); spin.set_value(float(s.get("sleep_minutes") or 20)); spin.set_width_chars(3)
    named(spin, "Minutes until the music stops")

    def start():
        m = int(spin.get_value())
        s.set("sleep_minutes", m)
        choose("time", m)

    other.append(label("or in")); other.append(spin); other.append(label("minutes"))
    go = button(text="Start", css="when", cb=start); go.set_valign(Gtk.Align.CENTER); other.append(go)
    box.append(other)
    finish = Gtk.CheckButton(label="When the time is up, let the track finish first"); finish.set_active(bool(s.get("sleep_finish")))
    finish.set_tooltip_text(FINISH_TIP); finish.set_margin_start(6); finish.set_margin_top(2)
    finish.connect("toggled", lambda c: s.set("sleep_finish", bool(c.get_active())))
    box.append(finish)
    if st:
        box.append(Gtk.Separator())
        r = Gtk.Box(spacing=8); r.set_margin_start(10); r.set_margin_top(2)
        now = label(sentence(core), css="small", wrap=True); now.set_hexpand(True); now.set_max_width_chars(28)
        off = button(text="Turn it off", css="when", cb=lambda: (pop.popdown(), core.cancel_sleep())); off.set_valign(Gtk.Align.CENTER)
        r.append(now); r.append(off); box.append(r)
    pop.set_child(box)
    open_popover(pop)
    return pop
