"""Favorite visualizers of either kind: MilkDrop presets and the built-in scenes.

'♥ Favorites' at the top of the scene list shows one of them and moves to another by the same rule as MilkDrop's own menu
(never, every song, or every album). This class does the choosing; the Now Playing page does the showing. It offers the same
few calls as the MilkDrop control, so the one menu serves both.
"""
import random
from .viz import SCENES


class FavControl:
    def __init__(self, page):
        self.page = page
        self.app, self.s = page.app, page.app.core.settings
        self.listeners = []          # called with the key of the favorite now showing
        self.key = None              # track or album the current pick was made for
        self.lib = self              # the menu asks `lib` for its rows
        self.groups = []

    # ---- the list, as the menu wants it: (name, where, more, key), key being 'milk:<preset file>' or 'scene:<scene id>'
    def load(self):
        pass

    def entries(self):
        out = []
        mc = self.page.mc
        if mc and self.page.milk_usable():
            mc.lib.load()
            bad = set(self.s.get("milk_bad") or ())
            for rel in mc.favs():
                e = mc.lib.by_rel.get(rel)
                if e and rel not in bad:
                    out.append((e[0], "MilkDrop · " + e[1], e[2], "milk:" + rel))
        names = {x[0]: x[1] for x in SCENES}
        for sid in self.s.get("viz_favs") or []:
            if sid in names:
                out.append((names[sid], "Built-in scene", "", "scene:" + sid))
        out.sort(key=lambda e: e[0].lower())
        return out

    @property
    def items(self):
        return self.entries()

    def select(self, group=None, favs=None, bad=(), text=""):
        words = (text or "").lower().split()
        return [e for e in self.entries() if all(w in (e[0] + " " + e[1] + " " + e[2]).lower() for w in words)]

    def favs(self):
        return [e[3] for e in self.entries()]

    def is_fav(self, key):
        return bool(key) and any(e[3] == key for e in self.entries())

    def toggle_fav(self, key=None):
        key = key or self.current()
        if not key:
            return False
        return self.page.toggle_fav(*key.split(":", 1))

    # ---- which one is showing
    def current(self):
        cur = self.s.get("viz_fav_cur") or ""
        return cur if self.is_fav(cur) else ""

    def name(self, key=None):
        key = self.current() if key is None else key
        return next((e[0] for e in self.entries() if e[3] == key), "")

    def set(self, key, smooth=True):
        if not self.is_fav(key):
            return
        self.s.set("viz_fav_cur", key, save=False)
        self.page.fav_show(key, smooth)
        for fn in list(self.listeners):
            fn(key)

    def random(self, smooth=True):
        items = self.entries()
        if not items:
            return
        cur = self.current()
        self.set(random.choice([e for e in items if e[3] != cur] or items)[3], smooth)

    def step(self, d, smooth=True):
        keys = self.favs()
        if not keys:
            return
        cur = self.current()
        i = keys.index(cur) if cur in keys else -1
        self.set(keys[(i + d) % len(keys)], smooth)

    # ---- changing by itself: the same rule, and the same setting, as MilkDrop's menu
    def _key_for(self, track):
        mode = self.s.get("milk_change")
        if not track or mode not in ("track", "album"):
            return None
        return ("a", track.get("album_id") or track.get("id")) if mode == "album" else ("t", track.get("id"))

    def on_track(self, track, live):
        k = self._key_for(track)
        if k is None or k == self.key or not live:
            return
        first = self.key is None
        self.key = k
        if not first:
            self.random()

    def ensure(self, track):
        """Favorites just came on screen: show the one that was showing, or a new one if a change was due meanwhile."""
        k = self._key_for(track)
        due = k is not None and self.key is not None and k != self.key
        if k is not None:
            self.key = k
        if due or not self.current():
            self.random(smooth=False)
        else:
            self.set(self.current(), smooth=False)
