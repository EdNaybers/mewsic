"""Cover art: where each cover comes from, the small copies Mewsic keeps of them, and how they reach the screen.

The originals are never touched: a cover stays where it is (inside the music file, in the album folder, or among the
covers Mewsic fetched). For the walls and lists Mewsic keeps one small copy per cover in data/thumbs/, made at exactly the
size a tile has on this screen, plus a tiny one for list rows. Making a copy means reading the original and shrinking it;
that is done by a separate low-priority helper process (coverd.py), never by the player itself. The player only opens the
small files, off the window's thread, and only for covers that are actually on screen.
"""
import os, sys, threading, colorsys, hashlib, json, subprocess, time
from collections import OrderedDict, deque
import cairo
import gi
gi.require_version("Gdk", "4.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib
from . import config, plat, tags, catart, copycat

SMALL = 112      # edge of the little copies used in lists
THUMB = 352      # default edge of a wall copy in pixels; the app sets the real value from cover size x screen scale
CACHE_VER = 2    # 2 (Mewsic 1.4): made by the helper with careful scaling and full color resolution
SETS_KEPT = 6         # sizes whose copies are kept: the four the main area's - and + use, and two more from the cover size slider
QUALITY = 92


def pixbuf_from_bytes(data):
    loader = GdkPixbuf.PixbufLoader()
    loader.write(data)
    loader.close()
    return loader.get_pixbuf()


def square(pb, size):
    w, h = pb.get_width(), pb.get_height()
    s = min(w, h)
    if w != h:
        pb = pb.new_subpixbuf((w - s) // 2, (h - s) // 2, s, s)
    if s != size:
        pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.BILINEAR)
    return pb


def texture_from_surface(surf):
    surf.flush()
    return Gdk.MemoryTexture.new(surf.get_width(), surf.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, GLib.Bytes.new(bytes(surf.get_data())), surf.get_stride())


SOON = object()         # album_tone's answer while a cover is still being read


def vivid_pair(pb):
    """Two lively colors and a dark base taken from a picture (for the visualizer and now-playing tint)."""
    small = pb.scale_simple(24, 24, GdkPixbuf.InterpType.BILINEAR)
    px, n, rs = small.get_pixels(), small.get_n_channels(), small.get_rowstride()
    bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(12)]
    avg = [0.0, 0.0, 0.0]
    for y in range(24):
        for x in range(24):
            i = y * rs + x * n
            r, g, b = px[i] / 255, px[i + 1] / 255, px[i + 2] / 255
            avg[0] += r; avg[1] += g; avg[2] += b
            h, s, v = colorsys.rgb_to_hsv(r, g, b)
            w = s * s * v
            k = bins[int(h * 12) % 12]
            k[0] += w; k[1] += r * w; k[2] += g * w; k[3] += b * w
    order = sorted(range(12), key=lambda i: -bins[i][0])
    def col(i):
        k = bins[i]
        if k[0] < 0.5:
            return None
        h, s, v = colorsys.rgb_to_hsv(k[1] / k[0], k[2] / k[0], k[3] / k[0])
        return colorsys.hsv_to_rgb(h, max(0.45, min(0.9, s * 1.1)), max(0.85, v))
    c1 = col(order[0])
    c2 = next((col(i) for i in order[1:] if min((i - order[0]) % 12, (order[0] - i) % 12) >= 2 and col(i)), None)
    if c1 is None:
        return None
    if c2 is None:
        h, s, v = colorsys.rgb_to_hsv(*c1); c2 = colorsys.hsv_to_rgb((h + 0.12) % 1, s * 0.8, v)
    bg = tuple(max(0.02, min(0.10, c / 576 * 0.5)) for c in avg)
    return [list(c1), list(c2), list(bg)]


class Helper:
    """The cover helper process (coverd.py) and the two pipes to it. Started when first needed, restarted if it dies."""
    def __init__(self, on_answer):
        self.on_answer = on_answer
        self.proc = None
        self.lock = threading.Lock()
        self.pil = None
        self.pid = None
        self.starts = 0
        self.closed = False             # set when Mewsic is closing: no helper is started after that, whatever is still in flight

    def _start(self):
        if self.starts > 5:
            return False
        self.starts += 1
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "coverd.py")
        try:
            self.proc = subprocess.Popen(plat.helper_command(script), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, close_fds=True)
        except OSError as e:
            print("cover helper did not start:", e)
            self.proc = None
            return False
        self.pid = self.proc.pid
        threading.Thread(target=self._read, args=(self.proc,), name="cover-helper", daemon=True).start()
        return True

    def _read(self, proc):
        try:
            for line in proc.stdout:
                try:
                    ans = json.loads(line)
                except ValueError:
                    continue
                if ans.get("hello"):
                    self.pil = bool(ans.get("pil"))
                    continue
                self.on_answer(ans)
        except (OSError, ValueError):
            pass
        self.on_answer({"gone": True, "proc": proc})

    def send(self, job):
        with self.lock:
            if self.closed:
                return False
            for _ in range(2):
                if self.proc is None or self.proc.poll() is not None:
                    if not self._start():
                        return False
                try:
                    self.proc.stdin.write(json.dumps(job) + "\n"); self.proc.stdin.flush()
                    return True
                except (BrokenPipeError, OSError, ValueError):
                    self.proc = None
            return False

    def stop(self):
        with self.lock:
            self.closed = True
            p, self.proc = self.proc, None
        if p is not None:
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(timeout=1.5)
            except Exception:
                try:
                    p.kill(); p.wait(timeout=1.0)
                except Exception:
                    pass


class ArtStore:
    def __init__(self, db, palette_fn, perf=None):
        self.db = db
        self.palette_fn = palette_fn            # () -> (accent, accent2, bg) as rgba tuples, from the theme
        self.perf = perf
        self.px = 0                     # set by set_thumb_px once the screen's scale is known
        self.dir = ""
        self.have = set()               # names of the small copies that exist (the cache folder is read once, not asked per cover)
        self.cache = OrderedDict()      # recently used textures (tiles on screen keep their own reference as well)
        self.max = 64
        self.big = OrderedDict()        # the last few screen-sized covers (album page, now playing)
        self.ph = OrderedDict()         # generated stand-in covers, small
        self.lock = threading.RLock()
        self.cv = threading.Condition(self.lock)
        self.req = {}                   # key -> request waiting for its texture
        self.load_q = deque()           # keys whose small copy exists and only has to be opened (newest first)
        self.make_q = deque()           # keys whose small copy has to be made first (newest first)
        self.making = {}                # job id -> what the helper is working on
        self.names_busy = {}            # name being made -> keys waiting for exactly that file
        self.bg = deque()               # albums nobody is waiting for whose copies are still to be made, one at a time
        self.bg_total = 0; self.bg_done = 0; self.bg_ok = 0
        self.on_bg = None               # (done, total) from the helper's thread
        self.on_colors = None           # a cover's colors became known (the visualizer's palette may change)
        self.tones = {}                 # what each cover is like, for the themes that follow the cover (copycat.tone). The cover's own: a new theme leaves it alone
        self.on_tone = None             # a cover that was asked about is there now
        self.done = deque()             # (key, texture or None) on their way to the window's thread
        self._draining = False
        self.colors = {}
        self.epoch = 0
        self._loading = None
        self._job = 0
        self._closing = False
        self.helper = Helper(self._on_answer)
        self.workers = [threading.Thread(target=self._decode_loop, name=f"cover-open-{i}", daemon=True) for i in range(2)]
        for w in self.workers:
            w.start()

    # ---- the cache folder
    def _subfolders(self):
        """The folders directly inside Mewsic's own thumbs/, and never anything else."""
        base = os.path.normpath(config.cache_path("thumbs", ""))
        if os.path.basename(base) != "thumbs" or os.path.dirname(base) != os.path.normpath(config.CACHE):
            return []
        try:
            return [e.path for e in os.scandir(base) if e.is_dir(follow_symlinks=False)]
        except OSError:
            return []

    @staticmethod
    def _is_set(path):
        """Is this a set of copies of the present make? Its folder is named after their size: 472v2."""
        px, _, ver = os.path.basename(path).partition("v")
        return px.isdigit() and ver == str(CACHE_VER)

    def drop_sets(self):
        """Throw away every set of copies, and start on the one in use from nothing."""
        import shutil
        for p in self._subfolders():
            shutil.rmtree(p, ignore_errors=True)
        px, self.px = self.px, 0
        self.set_thumb_px(px)

    def _set_dir(self, px):
        import shutil
        first, self.px = not self.dir, px
        keep = f"{px}v{CACHE_VER}"
        self.dir = config.cache_path("thumbs", keep, "")
        # Sets of other sizes stay on disk, also across starts, so going back to a size never means making its copies again.
        # At start-up only: sets of an older make go, and beyond SETS_KEPT the ones not used for longest.
        try:
            os.utime(self.dir)          # used now
        except OSError:
            pass
        if first:
            old = [p for p in self._subfolders() if not self._is_set(p)]
            sets = sorted((p for p in self._subfolders() if self._is_set(p) and os.path.basename(p) != keep), key=lambda p: os.stat(p).st_mtime, reverse=True)
            for p in old + sets[SETS_KEPT - 1:]:
                shutil.rmtree(p, ignore_errors=True)
        self.have = set()
        try:
            for e in os.scandir(self.dir):
                if e.name.endswith(".jpg"):
                    self.have.add(e.name[:-4])
                elif e.name.endswith(".tmp") and e.is_file(follow_symlinks=False):
                    os.unlink(e.path)       # a copy that was being written when Mewsic was last cut off
        except OSError:
            pass
        shutil.rmtree(os.path.join(self.dir, ".big"), ignore_errors=True)       # screen-sized ones are made on demand and not kept

    def set_thumb_px(self, px):
        """Small copies are stored at exactly the size they are shown at (cover size x screen scale): sharpest and smallest."""
        px = max(128, min(640, int(px)))
        if px != self.px or not self.dir:
            with self.lock:
                self.bg.clear(); self.bg_total = self.bg_done = self.bg_ok = 0
                self.cache.clear(); self.big.clear()
            self._set_dir(px)
            self.invalidate()

    def loading(self):
        """Flat tile shown for the moment a cover takes to load."""
        if self._loading is None or self._loading[0] != self.epoch:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, 4, 4)
            c = cairo.Context(s); bg = self.palette_fn()[2]; c.set_source_rgb(min(1, bg[0] + 0.06), min(1, bg[1] + 0.07), min(1, bg[2] + 0.12)); c.paint()
            self._loading = (self.epoch, texture_from_surface(s))
        return self._loading[1]

    # ---- sources
    def album_source(self, a):
        """('embedded' | 'file', path) for the album's cover, or None."""
        src, path = a.get("art_src"), a.get("art_path")
        if not src or not path:
            return None
        return ("embedded" if src == "embedded" else "file", path)

    @staticmethod
    def album_name(a):
        return f"a{a['id']}_{a.get('art_ver') or 0}"

    def album_key(self, a, small=False):
        return ("a", a["id"], a.get("art_ver") or 0) + (("s",) if small else ())

    # ---- textures in memory
    def _put(self, key, tex):
        store, cap = (self.big, 4) if len(key) > 3 and key[3] == "px" else (self.cache, self.max)
        store[key] = tex
        store.move_to_end(key)
        while len(store) > cap:
            store.popitem(last=False)

    def get_cached(self, key):
        store = self.big if len(key) > 3 and key[3] == "px" else self.cache
        t = store.get(key)
        if t is not None:
            store.move_to_end(key)
        return t

    def pending(self):
        return len(self.req)

    # ---- asking for a cover
    def request(self, key, name, src, px, callback, temp=False):
        """Deliver a texture for key to callback(key, texture_or_None) on the window's thread. Returns the texture now if it is in memory.
        name: the small copy's file name without .jpg. src: ('embedded'|'file', path) or None. px: its edge."""
        if not self.dir:
            self.set_thumb_px(THUMB)
        t = self.get_cached(key)
        if t is not None:
            return t
        fail = False
        with self.lock:
            r = self.req.get(key)
            if r is not None:
                r["cbs"].append(callback)
                for q in (self.load_q, self.make_q):      # asked for again: it is wanted now, so it goes to the front
                    if key in q:
                        q.remove(key); q.appendleft(key)
                return None
            # a small copy is a JPEG that is kept; the one big cover on screen is a lossless PNG that is opened once and removed
            r = self.req[key] = {"name": name, "path": os.path.join(self.dir, name + (".png" if temp else ".jpg")), "src": src, "px": px, "cbs": [callback], "state": "", "temp": temp, "retried": False}
            if name in self.have:
                r["state"] = "load"; self.load_q.appendleft(key); self.cv.notify()
            elif name in self.names_busy:
                r["state"] = "wait"; self.names_busy[name].append(key)
            elif src:
                r["state"] = "make"; self.make_q.appendleft(key)
            else:
                fail = True
        if fail:
            self._finish(key, None)
        else:
            self._pump()
        return None

    def cancel(self, key, callback):
        """The asker no longer wants it (its tile scrolled away). Work that has not started is dropped."""
        with self.lock:
            r = self.req.get(key)
            if r is None:
                return
            try:
                r["cbs"].remove(callback)
            except ValueError:
                return
            if r["cbs"]:
                return
            if r["state"] == "load":
                self.load_q.remove(key); del self.req[key]
            elif r["state"] == "make":
                self.make_q.remove(key); del self.req[key]
            elif r["state"] == "wait":
                waiting = self.names_busy.get(r["name"], [])
                if key in waiting:
                    waiting.remove(key)
                del self.req[key]

    def request_album(self, a, callback, small=False):
        """small: the little copy for list rows and the player bar, so a long list does not hold wall-sized pictures."""
        name = self.album_name(a) + ("_s" if small else "")
        return self.request(self.album_key(a, small), name, self.album_source(a), SMALL if small else self.px, callback)

    def request_album_sized(self, a, px, callback):
        """The cover at a size for one place on screen (album page, now playing): made from the original when asked, with nothing
        lost on the way (the original's own pixels when it is smaller than that place), and not kept on disk."""
        px = max(64, min(2048, int(px)))
        key = self.album_key(a) + ("px", px)
        return self.request(key, os.path.join(".big", f"{self.album_name(a)}_{px}"), self.album_source(a), px, callback, temp=True)

    def artist_cover(self, ar):
        """(key, name, src) of the picture that stands for an artist: their own if one was set, else the cover of one of their albums."""
        p = ar.get("art_path")
        if p:
            name = "r" + hashlib.md5(ar["name"].encode()).hexdigest()[:16] + f"_{ar.get('art_ver') or 0}"
            return ("r", ar["name"], ar.get("art_ver") or 0), name, ("file", p)
        a = ar.get("cover")
        if a is None and "cover" not in ar:         # not a row from the artist list (a composer, say): the album it names, else any with a cover
            first = ar.get("first_album")
            a = self.db.album(first) if first else None
            if not a or not a.get("art_src"):
                a = self.db.artist_cover_album(ar["name"])
        if a:
            return self.album_key(a), self.album_name(a), self.album_source(a)
        return None, None, None

    def request_artist(self, ar, callback):
        key, name, src = self.artist_cover(ar)
        if key is None:
            GLib.idle_add(lambda: callback(None, None) and False)
            return None
        return self.request(key, name, src, self.px, callback)

    # ---- the helper
    def _job_for(self, key, r):
        """One job makes every copy of that cover that is missing: the source is read once."""
        outs = [{"path": r["path"], "px": r["px"], **({"fmt": "png"} if r["temp"] else {})}]
        names = [r["name"]]
        if not r["temp"] and key[0] == "a":
            base = r["name"][:-2] if r["name"].endswith("_s") else r["name"]
            for other, px in ((base, self.px), (base + "_s", SMALL)):
                if other != r["name"] and other not in self.have and other not in self.names_busy:
                    outs.append({"path": os.path.join(self.dir, other + ".jpg"), "px": px}); names.append(other)
        self._job += 1
        return {"id": self._job, "kind": r["src"][0], "path": r["src"][1], "outs": outs, "q": QUALITY}, names

    def _pump(self):
        """Hand the helper its next job: a cover someone is waiting for first, otherwise the next one of the background run."""
        send = []
        with self.lock:
            if self._closing:
                return
            while len(self.making) < 2:
                if self.make_q:
                    key = self.make_q.popleft()
                    r = self.req.get(key)
                    if r is None:
                        continue
                    if r["name"] in self.have:
                        r["state"] = "load"; self.load_q.appendleft(key); self.cv.notify(); continue
                    if r["name"] in self.names_busy:
                        r["state"] = "wait"; self.names_busy[r["name"]].append(key); continue
                    job, names = self._job_for(key, r)
                    r["state"] = "making"
                    for n in names:
                        self.names_busy.setdefault(n, [])
                    self.making[job["id"]] = ("req", key, names)
                    send.append(job)
                elif self.bg and not any(m[0] == "bg" for m in self.making.values()):
                    name, src = self.bg.popleft()
                    outs, names = [], []
                    for other, px in ((name, self.px), (name + "_s", SMALL)):
                        if other not in self.have and other not in self.names_busy:
                            outs.append({"path": os.path.join(self.dir, other + ".jpg"), "px": px}); names.append(other)
                    if not outs:
                        self.bg_done += 1; self.bg_ok += 1
                        continue
                    self._job += 1
                    for n in names:
                        self.names_busy.setdefault(n, [])
                    self.making[self._job] = ("bg", None, names)
                    send.append({"id": self._job, "kind": src[0], "path": src[1], "outs": outs, "q": QUALITY})
                else:
                    break
        for job in send:
            if not self.helper.send(job):
                self._on_answer({"id": job["id"], "ok": False, "err": "the cover helper is not running"})
        if self.perf is not None and self.helper.pid:
            self.perf.helper_pid = self.helper.pid

    def _on_answer(self, ans):
        """From the helper's reading thread."""
        if ans.get("gone"):
            if self.helper.proc is not None and ans.get("proc") is not self.helper.proc:
                return              # an earlier helper finishing up; the current one is at work
            with self.lock:         # the helper ended: whatever it was working on failed; the next job starts a new one
                lost = list(self.making.items()); self.making.clear()
            for jid, _what in lost:
                self._settle(jid, _what, False)
            if lost:
                self._pump()
            return
        with self.lock:
            what = self.making.pop(ans.get("id"), None)
        if what is None:
            return
        self._settle(ans.get("id"), what, bool(ans.get("ok")))
        if what[0] == "bg":
            with self.lock:
                self.bg_done += 1
                self.bg_ok += 1 if ans.get("ok") else 0
                urgent = bool(self.make_q)
            if self.perf is not None:
                self.perf.count("made_bg" if ans.get("ok") else "missed_bg")
            if self.on_bg:
                self.on_bg(self.bg_done, self.bg_total)
            if not urgent:
                time.sleep(0.03)        # the background run takes a breath between covers: it is in no hurry
        elif self.perf is not None:
            self.perf.count("made" if ans.get("ok") else "missed")
        self._pump()

    def _settle(self, _jid, what, ok):
        failed = []
        with self.lock:
            kind, key, names = what
            waiting = []
            for n in names:
                waiting += self.names_busy.pop(n, [])
                if ok and not n.startswith(".big"):     # screen-sized ones are opened once and deleted, so they are never "there"
                    self.have.add(n)
            if kind == "req":
                waiting.append(key)
            for k in waiting:
                r = self.req.get(k)
                if r is None:
                    continue
                if (ok and (k == key or r["name"] in names)) or r["name"] in self.have:
                    r["state"] = "load"; self.load_q.appendleft(k); self.cv.notify()
                else:
                    failed.append(k)
        for k in failed:
            self._finish(k, None)

    # ---- opening the small copies (two threads; decoding does not hold up the window)
    def _decode_loop(self):
        while True:
            with self.cv:
                while not self.load_q and not self._closing:
                    self.cv.wait()
                if self._closing:
                    return
                key = self.load_q.popleft()
                r = self.req.get(key)
                if r is None:
                    continue
                r["state"] = "opening"
                path, temp = r["path"], r["temp"]
            tex = None
            try:
                with open(path, "rb") as f:
                    data = f.read()
                tex = Gdk.Texture.new_from_bytes(GLib.Bytes.new(data))
            except Exception:
                tex = None
            if temp:
                try:
                    os.unlink(path)
                except OSError:
                    pass
            if tex is None and not temp:
                with self.lock:         # the file is gone or damaged: make it again, once
                    self.have.discard(r["name"])
                    again = r["src"] and not r["retried"] and key in self.req
                    if again:
                        r["retried"] = True; r["state"] = "make"; self.make_q.appendleft(key)
                if again:
                    self._pump()
                    continue
            self._finish(key, tex)
            tex = data = None           # the window's thread owns the picture now: its last release must not happen here while GTK may be drawing it

    def _finish(self, key, tex):
        with self.lock:
            self.done.append((key, tex))
            start = not self._draining
            self._draining = True
        if start:
            GLib.idle_add(self._drain, priority=GLib.PRIORITY_DEFAULT_IDLE)
            GLib.timeout_add(100, self._drain_late)

    def _drain_late(self):
        """A visualizer on a busy machine can leave no quiet moment at all: then the covers get a turn ten times a second anyway."""
        with self.lock:
            if not self.done:
                return False
        self._drain()
        return True

    def _drain(self):
        """On the window's thread: hand finished textures to whoever asked, a few per turn so a burst never holds the window up."""
        t0 = time.perf_counter()
        n = 0
        while n < 8 and time.perf_counter() - t0 < 0.004:
            with self.lock:
                if not self.done:
                    self._draining = False
                    return False
                key, tex = self.done.popleft()
                r = self.req.pop(key, None)
            n += 1
            if tex is not None:
                self._put(key, tex)
                if self.perf is not None:
                    self.perf.count("shown")
            for cb in (r["cbs"] if r else ()):
                try:
                    cb(key, tex)
                except Exception as e:
                    print("cover callback:", e)
        return True

    # ---- the background run: make the copies nobody has asked for yet, so later nothing has to be made on the spot
    def prebuild(self, albums, artists=()):
        """albums: rows with id, art_ver, art_src, art_path. Returns how many covers still need copies."""
        if not self.dir:
            self.set_thumb_px(THUMB)
        todo = deque()
        for a in albums:
            src = self.album_source(a)
            name = self.album_name(a)
            if src and (name not in self.have or name + "_s" not in self.have):
                todo.append((name, src))
        n = len(todo)
        with self.lock:
            self.bg = todo; self.bg_total = n; self.bg_done = 0; self.bg_ok = 0
        if n:
            self._pump()
        return n

    def stop_ahead(self):
        """Leave the rest to be made when it is looked at."""
        with self.lock:
            self.bg.clear(); self.bg_total = self.bg_done = self.bg_ok = 0

    def tidy(self, albums):
        """Remove the small copies that belong to no album any more: an album that is gone, or an earlier cover of one that is
        still there. albums: every album that has a cover (the same rows as for prebuild). Returns how many files went."""
        if not self.dir:
            return 0
        keep = set()
        for a in albums:
            n = self.album_name(a)
            keep.add(n); keep.add(n + "_s")
        with self.lock:
            stale = [n for n in self.have if n[:1] == "a" and (n[1:2].isdigit() or n[1:2] == "x") and n not in keep and n not in self.names_busy]
            for n in stale:
                self.have.discard(n)
        folder = self.dir
        here = os.path.normpath(folder)
        others = [p for p in self._subfolders() if self._is_set(p) and os.path.normpath(p) != here] if keep else []
        if stale or others:
            def work():
                gone = [os.path.join(folder, n + ".jpg") for n in stale]
                for p in others:            # the sets of other sizes, kept for when that size is used again
                    try:
                        gone += [e.path for e in os.scandir(p) if e.name.endswith(".jpg") and e.name[:1] == "a" and (e.name[1:2].isdigit() or e.name[1:2] == "x") and e.name[:-4] not in keep]
                    except OSError:
                        pass
                for p in gone:
                    try:
                        os.unlink(p)
                    except OSError:
                        pass
            threading.Thread(target=work, name="cover-tidy", daemon=True).start()
        return len(stale)

    def bg_left(self):
        with self.lock:
            return len(self.bg) + sum(1 for m in self.making.values() if m[0] == "bg")

    def copies(self):
        """(how many small copies there are, their bytes on disk, in how many sizes) for Settings."""
        n = size = sets = 0
        for p in self._subfolders():
            m = n
            try:
                for e in os.scandir(p):
                    if e.name.endswith(".jpg"):
                        n += 1; size += e.stat().st_size
            except OSError:
                pass
            sets += n > m
        return n, size, sets

    @staticmethod
    def kept():
        return SETS_KEPT

    def _others(self):
        here = os.path.normpath(self.dir) if self.dir else ""
        return [p for p in self._subfolders() if os.path.normpath(p) != here]

    @staticmethod
    def _bytes(folder):
        try:
            return sum(e.stat().st_size for e in os.scandir(folder) if e.is_file(follow_symlinks=False))
        except OSError:
            return 0

    def unused(self):
        """(sets of copies for sizes that are not in use, their bytes)"""
        o = self._others()
        return len(o), sum(self._bytes(p) for p in o)

    def drop_unused(self):
        """Remove those. Returns the bytes that were freed."""
        import shutil
        n = 0
        for p in self._others():
            n += self._bytes(p)
            shutil.rmtree(p, ignore_errors=True)
        return n

    def estimate(self, px, n):
        """About how many bytes a set of copies of n covers takes at this size, going by the set in use."""
        have = [0, 0]
        try:
            for i, e in enumerate(os.scandir(self.dir or ".")):
                if i > 800:
                    break
                if e.name.endswith(".jpg") and not e.name.endswith("_s.jpg"):
                    have[0] += 1; have[1] += e.stat().st_size
        except OSError:
            pass
        each = have[1] / have[0] / self.px ** 2 if have[0] >= 20 and self.px else 0.46         # bytes per pixel of a copy
        return int(n * (each * (px or self.px) ** 2 + 4000))

    # ---- colors for the visualizer
    def album_colors(self, a):
        """[c1, c2, bg] from the cover, or None (also while the small copy is still being made; on_colors fires when it is there)."""
        key = self.album_key(a)
        if key in self.colors:
            return self.colors[key]
        name = self.album_name(a)
        if name in self.have:
            try:
                pb = GdkPixbuf.Pixbuf.new_from_file(os.path.join(self.dir, name + ".jpg"))
                c = vivid_pair(pb)
            except Exception:
                c = None
            self.colors[key] = c
            return c
        if self.album_source(a) is None:
            self.colors[key] = None
            return None
        def ready(_k, tex):
            if tex is not None and self.on_colors:
                self.on_colors()
        self.request_album(a, ready)
        return None

    # ---- what a cover is like, for the themes that take their colors from it
    def album_tone(self, a):
        """copycat.tone of an album's cover; None for an album without a cover and for a cover without a color. SOON while
        the small copy of a cover that was never shown is still being made: on_tone fires when the answer is there.
        A thousand pixels are looked at, once per cover."""
        key = self.album_key(a)
        if key in self.tones:
            return self.tones[key]
        if not self.dir:                # asked before the window has told what size of copies it uses: ask again then
            return SOON
        name = self.album_name(a)
        for n in (name + "_s", name):
            if n in self.have:
                try:
                    pb = GdkPixbuf.Pixbuf.new_from_file(os.path.join(self.dir, n + ".jpg"))
                    e = copycat.EDGE
                    s = pb.scale_simple(e, e, GdkPixbuf.InterpType.NEAREST)        # pixels picked out, not blended: two colors side by side mix to mud
                    t = copycat.tone(s.get_pixels(), e, e, s.get_rowstride(), s.get_n_channels())
                except Exception:
                    t = None
                self.tones[key] = t
                return t
        if self.album_source(a) is None:
            self.tones[key] = None
            return None
        def ready(_k, tex):
            if tex is None or name + "_s" not in self.have:
                self.tones[key] = None              # a cover that cannot be read is no cover
            if self.on_tone:
                self.on_tone()
        if self.request_album(a, ready, small=True) is not None:      # in memory, and yet no file of it: nothing to read
            self.tones[key] = None
            return None
        return SOON

    # ---- placeholders
    def placeholder(self, text, size=176):
        """Stand-in cover for something that has no picture: a theme-colored tile with Mew on it."""
        key = (text, size, self.epoch)
        t = self.ph.get(key)
        if t is None:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
            catart.placeholder(cairo.Context(s), size, text, self.palette_fn())
            t = texture_from_surface(s)
            self.ph[key] = t
            while len(self.ph) > 400:
                self.ph.popitem(last=False)
        else:
            self.ph.move_to_end(key)
        return t

    def invalidate(self):
        """The theme changed: stand-in covers and the loading tile carry its colors and are made anew. Real covers stay."""
        self.ph.clear()
        self.colors.clear()
        self.epoch += 1

    def close(self):
        with self.cv:
            self._closing = True
            self.bg.clear()
            self.cv.notify_all()
        self.helper.stop()
