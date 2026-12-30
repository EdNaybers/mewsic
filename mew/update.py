"""Is there a newer Mewsic? Asked of GitHub, where the releases are: only when the button is pressed, or once a day if that has
been switched on (Settings, About; it is off to begin with). Nothing is downloaded and nothing is installed: a newer
version is told of once, with a button that opens its page."""
import os, re, threading, time
from gi.repository import GLib
from . import config, online

API = os.environ.get("MEWSIC_UPDATE_URL") or config.HOMEPAGE.replace("https://github.com/", "https://api.github.com/repos/") + "/releases/latest"
EVERY = 24 * 3600


def number(v):
    """'v2.3.2' -> (2, 3, 2), for comparing. Whatever stands behind the numbers is left aside."""
    m = re.match(r"\s*v?(\d+(?:\.\d+)*)", str(v or ""))
    n = tuple(int(x) for x in m.group(1).split(".")) if m else ()
    while n and n[-1] == 0:
        n = n[:-1]
    return n


def newer(there, here=config.VERSION):
    return number(there) > number(here)


def latest():
    """The number of the newest published version, such as '2.4'. Raises what the network raises."""
    d = online.http_json(API, timeout=12)
    tag = d.get("tag_name") if isinstance(d, dict) else None
    if not number(tag):
        raise ValueError("no version in the answer")
    return str(tag).strip().lstrip("vV")


def ask(then):
    """then(version or None, what went wrong or "") in the window's thread."""
    def work():
        try:
            v, err = latest(), ""
        except Exception as e:
            v, err = None, str(getattr(e, "reason", "") or e) or type(e).__name__
        GLib.idle_add(lambda: then(v, err) and False)
    threading.Thread(target=work, daemon=True, name="update").start()


class Daily:
    """The check by itself, while it is switched on: a while after the start, then once a day. Trouble with the network is not worth a word."""
    def __init__(self, core):
        self.core = core
        GLib.timeout_add_seconds(40, lambda: self.look() and False)
        GLib.timeout_add_seconds(3600, lambda: self.look() or True)

    def look(self):
        s = self.core.settings
        now = time.time()
        if not s.get("update_check") or 0 <= now - (s.get("update_last") or 0) < EVERY:
            return
        s.set("update_last", now)
        ask(self._got)

    def _got(self, v, err):
        if err:
            print("newer version?", err, flush=True)
        elif newer(v) and self.core.settings.get("update_told") != v:
            self.core.settings.set("update_told", v)
            tell(self.core, v)


def tell(core, v):
    core.notify(f"Mewsic {v} is out. This is {config.VERSION}.", "info", [("See what is new", core.open_releases)], key="update")
