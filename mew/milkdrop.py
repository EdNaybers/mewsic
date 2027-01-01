"""MilkDrop visualizations, drawn by projectM (the open-source MilkDrop engine) inside a GTK OpenGL area.

projectM runs the same .milk presets as the Winamp original. It needs a graphics chip with OpenGL 3.3 (or OpenGL ES 3);
everything it does happens on that chip, drawn at a modest internal size and stretched to the window, like the other scenes.
The library file in lib/ was compiled for Mewsic from projectM 4.1.8 (LGPL 2.1); see lib/README.txt.
"""
import os, glob, ctypes, random, time
from ctypes import c_void_p, c_char_p, c_int, c_uint, c_int32, c_uint32, c_size_t, c_float, c_double, c_bool, c_int16, POINTER, CFUNCTYPE, byref
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib
from . import config, plat
from .viz import Courtesy

REST_AFTER = 2.0     # seconds without music before the picture slows down ...
REST_GAP = 0.5       # ... to one frame every this many seconds (the same figures as the hand-drawn scenes use)

LIB = "libprojectM-4.dll" if plat.WIN else "libprojectM-4.so"
LIBDIR = next((d for d in [os.path.join(config.ROOT, "lib")] + sorted(glob.glob("/usr/lib/*/mewsic-player")) if os.path.isfile(os.path.join(d, LIB))), os.path.join(config.ROOT, "lib"))
PRESET_ROOT = os.path.join(config.ROOT, "presets", "milkdrop")
PACK = os.path.join(config.ROOT, "presets", "milkdrop.zip")     # Windows: all presets in one file. Some of their names are too long for a folder there, and thousands of small files make an installer slow.
TEXTURES = os.path.join(config.ROOT, "presets", "textures")
OWN = config.data_path("milkdrop", "")          # the user's own presets, beside those that came with Mewsic; also with a program folder nobody can write to


MINE = "My presets"


def path_of(rel):
    return os.path.join(OWN, *rel[len(MINE) + 1:].split("/")) if rel.startswith(MINE + "/") else os.path.join(PRESET_ROOT, *rel.split("/"))


_pack = []


def pack():
    """The file of presets, opened once, or None where the presets are a folder."""
    if not _pack:
        zf = None
        if os.path.isfile(PACK):
            try:
                import zipfile
                zf = zipfile.ZipFile(PACK)
            except Exception as e:
                print("milkdrop presets:", e)
        _pack.append(zf)
    return _pack[0]


def preset_text(rel):
    """A preset's own text when it is to be handed to the engine as text (from the file of presets, and on Windows always:
    the engine there cannot open every path), else None: the engine reads the file itself."""
    mine = rel.startswith(MINE + "/")
    zf = None if mine else pack()
    if zf is not None:
        return zf.read(rel)
    if plat.WIN:
        with open(path_of(rel), "rb") as f:
            return f.read()
    return None


def have_presets():
    return os.path.isdir(PRESET_ROOT) or os.path.isfile(PACK)


class _WinGL:
    """OpenGL as Windows has it: the oldest functions are in opengl32.dll, everything newer has to be asked for by name
    while a drawing context is current."""
    def __init__(self):
        self._dll = ctypes.WinDLL("opengl32")
        self._ask = self._dll.wglGetProcAddress
        self._ask.restype = c_void_p; self._ask.argtypes = [c_char_p]

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        addr = self._ask(name.encode())
        fn = CFUNCTYPE(None)(addr) if addr and 3 < addr < 0xFFFFFFFFFFFFFFFF else getattr(self._dll, name)
        setattr(self, name, fn)
        return fn


def _first():
    """The group that is listed first, as presets/first.txt names it."""
    try:
        with open(os.path.join(config.ROOT, "presets", "first.txt"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


GL_FRAMEBUFFER, GL_READ_FRAMEBUFFER, GL_DRAW_FRAMEBUFFER = 0x8D40, 0x8CA8, 0x8CA9
GL_DRAW_FRAMEBUFFER_BINDING = 0x8CA6
GL_TEXTURE_2D, GL_RGBA, GL_RGBA8, GL_UNSIGNED_BYTE = 0x0DE1, 0x1908, 0x8058, 0x1401
GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T = 0x2801, 0x2800, 0x2802, 0x2803
GL_LINEAR, GL_CLAMP_TO_EDGE, GL_COLOR_ATTACHMENT0, GL_COLOR_BUFFER_BIT = 0x2601, 0x812F, 0x8CE0, 0x4000
GL_FRAMEBUFFER_COMPLETE = 0x8CD5

FAILCB = CFUNCTYPE(None, c_char_p, c_char_p, c_void_p)


def available():
    """True when the engine library and at least one preset are installed."""
    return os.path.isfile(os.path.join(LIBDIR, LIB)) and have_presets()


class Engine:
    """Thin ctypes layer over libprojectM's C interface. Every call needs the OpenGL context of the view to be current."""
    def __init__(self, gles=False):
        self.gles = gles
        if plat.WIN:
            # On Windows the engine reaches OpenGL through a library called GLEW, which the program has to wake up once.
            # It is loaded first and by its full path, so that the engine finds exactly this one.
            glew = ctypes.CDLL(os.path.join(plat.BIN, "glew32.dll"))
        L = self.lib = ctypes.CDLL(os.path.join(LIBDIR, "libprojectM-4-gles.so" if gles else LIB))
        if plat.WIN:
            G = self.gl = _WinGL()
            ctypes.c_ubyte.in_dll(glew, "glewExperimental").value = 1
            glew.glewInit.restype = c_uint
            err = glew.glewInit()
            if err:
                raise RuntimeError(f"OpenGL could not be set up for MilkDrop (GLEW says {err})")
        else:
            G = self.gl = ctypes.CDLL("libGLESv2.so.2" if gles else "libGL.so.1")
        L.projectm_create.restype = c_void_p
        for name, args in (("projectm_destroy", [c_void_p]), ("projectm_load_preset_file", [c_void_p, c_char_p, c_bool]), ("projectm_load_preset_data", [c_void_p, c_char_p, c_bool]),
                           ("projectm_set_window_size", [c_void_p, c_size_t, c_size_t]), ("projectm_opengl_render_frame_fbo", [c_void_p, c_uint32]),
                           ("projectm_pcm_add_float", [c_void_p, POINTER(c_float), c_uint, c_int]), ("projectm_pcm_add_int16", [c_void_p, POINTER(c_int16), c_uint, c_int]),
                           ("projectm_set_fps", [c_void_p, c_int32]), ("projectm_set_mesh_size", [c_void_p, c_size_t, c_size_t]),
                           ("projectm_set_soft_cut_duration", [c_void_p, c_double]), ("projectm_set_preset_duration", [c_void_p, c_double]),
                           ("projectm_set_hard_cut_enabled", [c_void_p, c_bool]), ("projectm_set_aspect_correction", [c_void_p, c_bool]),
                           ("projectm_set_beat_sensitivity", [c_void_p, c_float]), ("projectm_set_preset_locked", [c_void_p, c_bool]),
                           ("projectm_set_texture_search_paths", [c_void_p, POINTER(c_char_p), c_size_t]),
                           ("projectm_set_preset_switch_failed_event_callback", [c_void_p, FAILCB, c_void_p])):
            fn = getattr(L, name); fn.argtypes = args; fn.restype = None
        L.projectm_pcm_get_max_samples.restype = c_uint
        L.projectm_get_version_string.restype = c_void_p
        L.projectm_free_string.argtypes = [c_void_p]
        for name, args in (("glGetIntegerv", [c_uint, POINTER(c_int)]), ("glGenFramebuffers", [c_int, POINTER(c_uint)]), ("glDeleteFramebuffers", [c_int, POINTER(c_uint)]),
                           ("glBindFramebuffer", [c_uint, c_uint]), ("glGenTextures", [c_int, POINTER(c_uint)]), ("glDeleteTextures", [c_int, POINTER(c_uint)]),
                           ("glBindTexture", [c_uint, c_uint]), ("glTexImage2D", [c_uint, c_int, c_int, c_int, c_int, c_int, c_uint, c_uint, c_void_p]),
                           ("glTexParameteri", [c_uint, c_uint, c_int]), ("glFramebufferTexture2D", [c_uint, c_uint, c_uint, c_uint, c_int]),
                           ("glBlitFramebuffer", [c_int] * 8 + [c_uint, c_uint]), ("glViewport", [c_int] * 4)):
            fn = getattr(G, name); fn.argtypes = args; fn.restype = None
        G.glCheckFramebufferStatus.argtypes = [c_uint]; G.glCheckFramebufferStatus.restype = c_uint
        G.glGetError.restype = c_uint
        self.pm = None
        self.fbo = self.tex = 0
        self.size = (0, 0)
        self.failed = None           # set by the engine when a preset cannot be loaded: (path, message)
        self._cb = FAILCB(self._on_fail)

    def version(self):
        p = self.lib.projectm_get_version_string()
        try:
            return ctypes.string_at(p).decode()
        finally:
            self.lib.projectm_free_string(p)

    def create(self, fps=60, blend=2.7):
        self.pm = self.lib.projectm_create()
        if not self.pm:
            raise RuntimeError("the engine did not start (the graphics chip needs OpenGL 3.3 or OpenGL ES 3)")
        L, pm = self.lib, self.pm
        L.projectm_set_preset_switch_failed_event_callback(pm, self._cb, None)
        L.projectm_set_fps(pm, int(fps))
        L.projectm_set_mesh_size(pm, 48, 36)
        L.projectm_set_soft_cut_duration(pm, float(blend))
        L.projectm_set_preset_duration(pm, 86400.0 * 30)      # Mewsic decides when presets change, not the engine
        L.projectm_set_hard_cut_enabled(pm, False)
        L.projectm_set_aspect_correction(pm, True)
        L.projectm_set_preset_locked(pm, True)
        if os.path.isdir(TEXTURES):
            arr = (c_char_p * 1)(TEXTURES.encode("utf-8", "surrogateescape"))
            L.projectm_set_texture_search_paths(pm, arr, 1)
        self.max_samples = int(L.projectm_pcm_get_max_samples()) or 576

    def _on_fail(self, name, msg, _user):
        self.failed = ((name or b"").decode("utf-8", "replace"), (msg or b"").decode("utf-8", "replace"))

    def load(self, path, smooth=True):
        self.failed = None
        self.lib.projectm_load_preset_file(self.pm, path.encode("utf-8", "surrogateescape"), bool(smooth))
        self._drain = 2
        return self.failed is None

    def load_text(self, text, smooth=True):
        """The same from a preset's text instead of its file."""
        self.failed = None
        self.lib.projectm_load_preset_data(self.pm, bytes(text).replace(b"\0", b""), bool(smooth))
        self._drain = 2
        return self.failed is None

    def set_fps(self, fps):
        self.lib.projectm_set_fps(self.pm, int(fps))

    def feed(self, kind, arr, frames):
        if kind == "f":
            self.lib.projectm_pcm_add_float(self.pm, arr, frames, 2)
        else:
            self.lib.projectm_pcm_add_int16(self.pm, arr, frames, 2)

    def silence(self):
        z = (c_float * (self.max_samples * 2))()
        self.lib.projectm_pcm_add_float(self.pm, z, self.max_samples, 2)

    def _own_target(self, w, h):
        """A picture of the internal size to draw into, kept between frames."""
        G = self.gl
        if self.size == (w, h) and self.fbo:
            return True
        self._drop_target()
        tex = c_uint(0); fbo = c_uint(0)
        G.glGenTextures(1, byref(tex)); G.glBindTexture(GL_TEXTURE_2D, tex.value)
        G.glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        for k, v in ((GL_TEXTURE_MIN_FILTER, GL_LINEAR), (GL_TEXTURE_MAG_FILTER, GL_LINEAR), (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE), (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)):
            G.glTexParameteri(GL_TEXTURE_2D, k, v)
        G.glBindTexture(GL_TEXTURE_2D, 0)
        G.glGenFramebuffers(1, byref(fbo)); G.glBindFramebuffer(GL_FRAMEBUFFER, fbo.value)
        G.glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, tex.value, 0)
        ok = G.glCheckFramebufferStatus(GL_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE
        self.fbo, self.tex, self.size = fbo.value, tex.value, (w, h)
        if not ok:
            self._drop_target()
        return ok

    def _drop_target(self):
        G = self.gl
        if self.fbo:
            f = c_uint(self.fbo); G.glDeleteFramebuffers(1, byref(f))
        if self.tex:
            t = c_uint(self.tex); G.glDeleteTextures(1, byref(t))
        self.fbo = self.tex = 0; self.size = (0, 0)

    def render(self, out_w, out_h, in_w, in_h):
        """Draw one frame at in_w x in_h and stretch it over the out_w x out_h area GTK gave us."""
        G, L = self.gl, self.lib
        target = c_int(0)
        G.glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, byref(target))
        if (in_w, in_h) == (out_w, out_h) or not self._own_target(in_w, in_h):
            if self._win != (out_w, out_h):
                L.projectm_set_window_size(self.pm, out_w, out_h); self._win = (out_w, out_h)
            L.projectm_opengl_render_frame_fbo(self.pm, target.value)
            return self._settle()
        if self._win != (in_w, in_h):
            L.projectm_set_window_size(self.pm, in_w, in_h); self._win = (in_w, in_h)
        L.projectm_opengl_render_frame_fbo(self.pm, self.fbo)
        G.glBindFramebuffer(GL_READ_FRAMEBUFFER, self.fbo)
        G.glBindFramebuffer(GL_DRAW_FRAMEBUFFER, target.value)
        G.glBlitFramebuffer(0, 0, in_w, in_h, 0, 0, out_w, out_h, GL_COLOR_BUFFER_BIT, GL_LINEAR)
        G.glBindFramebuffer(GL_FRAMEBUFFER, target.value)
        G.glViewport(0, 0, out_w, out_h)
        self._settle()

    def _settle(self):
        """projectM raises one harmless OpenGL error flag on a preset's first frame; clear it so nothing else trips over it."""
        if self._drain:
            self._drain -= 1
            for _ in range(8):
                if not self.gl.glGetError():
                    break

    _win = (0, 0)
    _drain = 0

    def destroy(self):
        if self.pm:
            self._drop_target()
            self.lib.projectm_destroy(self.pm); self.pm = None


class Library:
    """Index of the installed .milk files: entries are (name, group, sub-folder, path relative to the preset folder)."""
    def __init__(self):
        self.items = None
        self.groups = []
        self.by_rel = {}

    def load(self):
        if self.items is not None:
            return self.items
        out = []
        zf = pack()
        for name in (zf.namelist() if zf is not None else ()):           # one file of presets: its names are the paths inside the preset folder
            if name[-5:].lower() == ".milk":
                parts = name.split("/")
                out.append((parts[-1][:-5], parts[0] if len(parts) > 1 else "", " / ".join(parts[1:-1]), name))
        for root, group in (((PRESET_ROOT, None),) if zf is None else ()) + ((OWN, MINE),):
            for dp, _dn, fn in os.walk(root):
                rel = os.path.relpath(dp, root)
                parts = ([group] if group else []) + ([] if rel == "." else rel.split(os.sep))
                for f in fn:
                    if f[-5:].lower() == ".milk":
                        out.append((f[:-5], parts[0] if parts else "", " / ".join(parts[1:]), "/".join(parts + [f])))
        out.sort(key=lambda e: e[0].lower())
        self.items = out
        self.by_rel = {e[3]: e for e in out}
        counts, first = {}, _first()
        for e in out:
            counts[e[1]] = counts.get(e[1], 0) + 1
        self.groups = sorted(((g, n) for g, n in counts.items() if g), key=lambda x: (x[0] != MINE, x[0] != first, x[0].lower()))
        return out

    def select(self, group, favs=(), bad=(), text=""):
        """Entries of one group ('all', 'favs' or a folder name), optionally narrowed by search words."""
        items = self.load()
        if group == "favs":
            fs = set(favs); items = [e for e in items if e[3] in fs]
        elif group != "all":
            items = [e for e in items if e[1] == group]
        if bad:
            bs = set(bad); items = [e for e in items if e[3] not in bs]
        words = text.lower().split()
        if words:
            items = [e for e in items if all(w in e[0].lower() or w in e[2].lower() or w in e[1].lower() for w in words)]
        return items


class Control:
    """Which preset is showing and when it changes. One per app; the view and the menu both talk to this."""
    def __init__(self, app):
        self.app, self.s = app, app.core.settings
        self.lib = Library()
        self.view = None
        self.key = None              # track or album the current preset was picked for
        self.listeners = []          # called with the new preset's relative path
        self.fav_listeners = []      # called when a preset is added to or taken out of the favorites
        self.on_failed = None        # lets the page choose the replacement when a preset will not load
        self.streak = 0              # presets in a row that would not load
        # Safety net: the preset being set up is noted in a small file and the note is removed once it has drawn a few frames.
        # If Mewsic ever dies in between, the next start finds the note and leaves that preset out from then on.
        self.marker = config.data_path("milkdrop-loading.txt")
        self.crashed = None          # (preset, how many starts in a row found a note)
        try:
            rel = open(self.marker, encoding="utf-8").read().strip()
        except OSError:
            rel = None
        if rel is not None:
            self.unmark()
            n = int(self.s.get("milk_crashes") or 0) + 1
            bad = list(self.s.get("milk_bad") or [])
            if rel and rel not in bad:
                bad.append(rel)
            self.s.set("milk_bad", bad[-400:], save=False)
            if self.s.get("milk_preset") == rel:
                self.s.set("milk_preset", "", save=False)
            self.s.set("milk_crashes", n)
            self.crashed = (rel, n)
            print(f"milkdrop: the last run ended while '{rel}' was being set up (count {n}); it is left out from now on", flush=True)

    def mark(self, rel):
        try:
            with open(self.marker, "w", encoding="utf-8") as f:
                f.write(rel)
        except OSError:
            pass

    def unmark(self):
        try:
            os.remove(self.marker)
        except OSError:
            pass

    def healthy(self):
        """Called after MilkDrop has drawn for a while without trouble."""
        if self.s.get("milk_crashes"):
            self.s.set("milk_crashes", 0)

    def current(self):
        rel = self.s.get("milk_preset") or ""
        return rel if rel in self.lib.by_rel or not self.lib.items else ""

    def name(self, rel=None):
        e = self.lib.by_rel.get(rel if rel is not None else self.current())
        return e[0] if e else ""

    def favs(self):
        return list(self.s.get("milk_favs") or [])

    def is_fav(self, rel):
        return rel in (self.s.get("milk_favs") or [])

    def toggle_fav(self, rel=None):
        rel = rel or self.current()
        if not rel:
            return False
        f = self.favs()
        on = rel not in f
        (f.append if on else f.remove)(rel)
        self.s.set("milk_favs", f)
        for fn in list(self.fav_listeners):
            fn(rel, on)
        return on

    def pool(self):
        g = self.s.get("milk_pool") or "all"
        self.lib.load()
        if g not in ("all", "favs") and g not in [x[0] for x in self.lib.groups]:
            g = "all"
        items = self.lib.select(g, self.favs(), self.s.get("milk_bad") or ())
        return items or self.lib.select("all", bad=self.s.get("milk_bad") or ())

    def set(self, rel, smooth=True):
        if rel not in self.lib.by_rel:
            return
        self.s.set("milk_preset", rel, save=False)
        if self.view is not None:
            self.view.load(rel, smooth)
        for fn in list(self.listeners):
            fn(rel)

    def random(self, smooth=True):
        items = self.pool()
        if not items:
            return
        cur = self.current()
        for _ in range(8):
            e = random.choice(items)
            if e[3] != cur or len(items) == 1:
                break
        self.set(e[3], smooth)

    def step(self, d, smooth=True):
        items = self.pool()
        if not items:
            return
        rels = [e[3] for e in items]
        cur = self.current()
        i = rels.index(cur) if cur in rels else -1
        self.set(rels[(i + d) % len(rels)], smooth)

    def _key_for(self, track):
        mode = self.s.get("milk_change")
        if not track or mode not in ("track", "album"):
            return None
        return ("a", track.get("album_id") or track.get("id")) if mode == "album" else ("t", track.get("id"))

    def on_track(self, track, live):
        """A new track started. If the menu says so, pick a new preset (only while MilkDrop is on screen)."""
        k = self._key_for(track)
        if k is None or k == self.key or not live:
            return
        first = self.key is None
        self.key = k
        if not first:
            self.random()

    def ensure(self, track, fixed=None):
        """MilkDrop just came on screen: make sure something is loaded, and catch up on a change that was due.
        `fixed` names the preset to show when something else (the favorites list) is doing the choosing."""
        self.lib.load()
        if fixed:
            return self.set(fixed, smooth=False)
        k = self._key_for(track)
        due = k is not None and self.key is not None and k != self.key
        if k is not None:
            self.key = k
        if due or not self.current():
            self.random(smooth=False)
        else:
            self.set(self.current(), smooth=False)

    def loaded(self, rel):
        self.streak = 0

    def failed(self, rel, msg):
        bad = list(self.s.get("milk_bad") or [])
        if rel and rel not in bad:
            bad.append(rel); self.s.set("milk_bad", bad[-400:])
        self.streak += 1
        if self.streak > 4:      # something bigger is wrong: stop trying, say so, and wait for the user to pick
            return self.app.core.notify("MilkDrop could not load the last five presets it tried, so it stopped trying. Pick one from the Presets menu, or choose another scene. Last reason: " + (msg or "none given")[:140], "warn")
        self.app.core.notify(f"MilkDrop could not load '{self.name(rel) or rel}', so it picked another. That preset is left out of random picks from now on.", "warn")
        if self.on_failed is not None and self.on_failed(rel):
            return
        self.random(smooth=False)


SETTLE = 0.25            # seconds a new size has to stay the same before MilkDrop is told about it: it makes all its buffers anew then


class MilkView(Gtk.GLArea, Courtesy):
    """The OpenGL area projectM draws into. Created when MilkDrop is chosen, thrown away when another scene is."""
    def __init__(self, app, control, gles=False, on_fail=None):
        super().__init__(hexpand=True, vexpand=True)
        self.app, self.control, self.gles, self.on_fail = app, control, gles, on_fail
        self.engine = None
        self.tick = None
        self.px = (0, 0)
        self._sized, self._sized_at = None, 0.0
        self.want = None             # (relative path, smooth) waiting for the next frame
        self.loaded = None
        self.last = 0.0
        self.cost = 0.0
        self.frames = 0; self.fps_t = 0.0; self.fps_now = 0; self.inner = (0, 0)
        self.drawn = 0; self.asked = 0; self.ticks = 0      # frames drawn in all, how many a second were last asked for, and screen refreshes seen (for the governor)
        self._silent = False
        self._rest = 0.0
        self._doze = 0               # the slow timer that takes over from the per-frame loop while nothing plays
        self._since = -1             # frames drawn since the last preset load (-1: nothing to watch)
        self._total = 0
        self.set_auto_render(False); self.set_has_depth_buffer(False); self.set_has_stencil_buffer(False)
        if hasattr(self, "set_allowed_apis"):
            self.set_allowed_apis(Gdk.GLAPI.GLES if gles else Gdk.GLAPI.GL)
        else:                                    # GTK older than 4.12
            self.set_use_es(1 if gles else 0)
        if not gles:
            self.set_required_version(3, 3)
        self.connect("realize", self._realize); self.connect("unrealize", self._unrealize)
        self.connect("render", self._render); self.connect("resize", self._resize)

    # ---- life cycle
    def _fail(self, why):
        self.stop()
        if self.on_fail:
            fn, self.on_fail = self.on_fail, None
            GLib.timeout_add(0, lambda: fn(why, self.gles) and False)

    def _realize(self, _a):
        self.make_current()
        err = self.get_error()
        if err is not None:
            return self._fail(err.message)
        try:
            ctx = self.get_context()
            ver = ctx.get_version()
            if (ver.major, ver.minor) < ((3, 0) if self.gles else (3, 3)):
                return self._fail(f"the graphics driver offers OpenGL {ver.major}.{ver.minor}, MilkDrop needs 3.3")
            self.engine = Engine(self.gles)
            self.engine.create(fps=int(self.app.core.settings.get("viz_fps") or 60))
            self._told_fps = int(self.app.core.settings.get("viz_fps") or 60)
        except Exception as e:
            self.engine = None
            return self._fail(str(e))

    def _unrealize(self, _a):
        self.control.unmark()
        if self.engine is not None:
            try:
                self.make_current(); self.engine.destroy()
            except Exception as e:
                print("milkdrop shutdown:", e)
            self.engine = None

    def _resize(self, _a, w, h):
        self.px = (w, h)

    def start(self):
        if not self.running:
            self.app.core.player.want_wave("milk", True)
            self.last = 0.0; self._rest = 0.0
            self.tick = self.add_tick_callback(self._on_tick)

    def stop(self):
        if self.running:
            if self.tick is not None:
                self.remove_tick_callback(self.tick); self.tick = None
            if self._doze:
                GLib.source_remove(self._doze); self._doze = 0
            self.leave_line()
            self.app.core.player.want_wave("milk", False)
            self.control.unmark(); self._since = -1

    def load(self, rel, smooth=True):
        if rel == self.loaded and self.want is None:
            return                   # already the one on screen: asking again must not restart it
        self.want = (rel, smooth and self.loaded is not None)
        if self._doze and self.get_mapped() and self.engine is not None:
            self.queue_render()      # picked while nothing plays: show it now, not at the slow timer's next turn

    def _on_doze(self):
        if self.app.core.player.state == "playing":      # the music is back: full speed again
            self._doze = 0
            self._rest = 0.0; self.last = 0.0
            self.tick = self.add_tick_callback(self._on_tick)
            return False
        if self.get_mapped() and self.engine is not None:
            self.last = time.monotonic()
            self.queue_render()
        return True

    def wake(self):
        """Playback just started: do not wait for the slow timer to notice."""
        if self._doze and self.app.core.player.state == "playing":
            GLib.source_remove(self._doze)
            self._on_doze()

    @property
    def running(self):
        return self.tick is not None or bool(self._doze)

    # ---- frames
    def _on_tick(self, _w, _clock):
        now = time.monotonic()
        fps = self.app.gov.fps(int(self.app.core.settings.get("viz_fps") or 60))      # the governor may ask for fewer while the chip is full
        self.asked = fps; self.ticks += 1
        gap = max(1.0 / fps - 0.002, self.cost * 1.6)      # a heavy preset must not starve the rest of the app
        if self.app.core.player.state == "playing":
            self._rest = 0.0
        elif not self._rest:
            self._rest = now
        elif now - self._rest > REST_AFTER:
            # Nothing is playing: leave the per-frame loop and drift along from a plain timer, so the graphics chip can rest.
            self.tick = None
            self._doze = GLib.timeout_add(int(REST_GAP * 1000), self._on_doze)
            return False
        if now - self.last >= gap and not self.line_waits(now) and self.get_mapped() and self.engine is not None:
            self.last = now
            self.queue_render()
            self.join_line(now)
        return True

    def _render(self, _a, _ctx):
        e = self.engine
        w, h = self.px
        if e is None or e.pm is None or w < 8 or h < 8:
            return True
        t0 = time.perf_counter()
        if self.want is not None:
            (rel, smooth), self.want = self.want, None
            self.control.mark(rel); self._since = 0
            print("milkdrop preset:", rel, flush=True)
            try:
                text = preset_text(rel)
            except (OSError, KeyError) as err:
                text = None; print("milkdrop preset:", err)
            if (e.load_text(text, smooth) if text is not None else e.load(path_of(rel), smooth)):
                self.loaded = rel
                self.control.loaded(rel)
            else:
                msg = (e.failed or ("", ""))[1]
                GLib.timeout_add(0, lambda: self.control.failed(rel, msg) and False)
        d = self.app.core.player.pcm(e.max_samples)
        if d is not None:
            e.feed(*d); self._silent = False
        elif not self._silent:
            e.silence(); self._silent = True
        if self.asked and self.asked != getattr(self, "_told_fps", 0):
            # presets that pace themselves by the frame rate are told the rate really in use (the Settings value, or the governor's)
            e.set_fps(self.asked); self._told_fps = self.asked
        q = self.app.gov.detail(int(self.app.core.settings.get("viz_quality") or 720))
        ih = max(16, min(q, h)); iw = max(16, int(round(ih * w / h)))
        if self.inner != (0, 0) and (iw, ih) != self.inner:      # being dragged larger or smaller: stretch what there is until the size has rested
            now = time.monotonic()
            if self._sized != (iw, ih):
                self._sized, self._sized_at = (iw, ih), now
            if now - self._sized_at < SETTLE:
                iw, ih = self.inner
        self.inner = (iw, ih)
        e.render(w, h, iw, ih)
        dt = time.perf_counter() - t0
        self.cost += (dt - self.cost) * 0.2
        self.frames += 1
        self._total += 1
        self.drawn += 1
        if self._since >= 0:
            self._since += 1
            if self._since >= 20:        # the new preset has drawn fine: stop watching it
                self._since = -1; self.control.unmark()
        if self._total == 600:
            self.control.healthy()
        now = time.monotonic()
        if now - self.fps_t >= 1.0:
            self.fps_now = int(round(self.frames / (now - self.fps_t))) if self.fps_t else 0
            self.frames = 0; self.fps_t = now
        return True
