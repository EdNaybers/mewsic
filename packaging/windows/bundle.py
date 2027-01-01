#!/usr/bin/env python3
r"""Puts Mewsic for Windows together: one folder that holds everything it needs, so that nothing has to be installed
beside it. Run by MSYS2's UCRT64 Python (the same Python that ends up inside), after packaging/windows/build-deps.sh:

    python packaging/windows/bundle.py --own _own --out build/Mewsic --report build/report

The folder it makes:

    Mewsic.exe, mewsic-console.exe   the launcher (launcher.c), with and without a console
    bin\      the libraries (DLL files) and two helper programs: ffmpeg and ffprobe
    lib\      Python and its modules, GStreamer's plugins, the descriptions GTK and GStreamer are used through (typelibs)
    share\    settings descriptions of GTK, and the license texts of everything in here
    etc\      the list of certificate authorities for https
    app\      Mewsic itself: mewsic.py, mew\, art\, lib\ (the MilkDrop engine), presets\, its license and texts

Where the parts come from: MSYS2's packages (only the files that are needed, found by following what each library asks
for), and the "own" folder for FFmpeg, its GStreamer plugin and projectM. Three libraries that MSYS2's packages would pull
in are under the GPL, which Mewsic's own license does not go together with: JBIG-KIT, LZO and libimagequant. They are
not taken. In their place go stand-ins of a few lines (see STUBS), so that the libraries which name them still load.

The script checks its own work and writes down what it did: every file that went in, the package it belongs to and that
package's license (report/inventory.txt, and app\THIRD-PARTY.txt for the user). It stops with an error when a library
is missing, when something under a license that was not looked at would go in, or when the FFmpeg inside is not the
LGPL one from the own folder.

Copyright (c) 2026 Ed Naybers. PolyForm Noncommercial License 1.0.0: see LICENSE."""
import argparse, compileall, glob, hashlib, json, os, py_compile, re, shutil, subprocess, sys, tarfile, time, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
PKG = "mingw-w64-ucrt-x86_64-"

# ----------------------------------------------------------------------------------------------------------------- choices
GI_NAMESPACES = [("Gtk", "4.0"), ("Gdk", "4.0"), ("GdkWin32", "4.0"), ("Gsk", "4.0"), ("Graphene", "1.0"), ("Pango", "1.0"), ("PangoCairo", "1.0"),
                 ("GdkPixbuf", "2.0"), ("Gio", "2.0"), ("GLib", "2.0"), ("GObject", "2.0"), ("Gst", "1.0"), ("GstController", "1.0")]

# GStreamer plugins, by the name in lib/gstreamer-1.0/libgst<name>.dll. Only what a music player needs.
GST_PLUGINS = ["coreelements", "playback", "typefindfunctions", "audioconvert", "audioresample", "volume", "audiotestsrc",        # the machinery
               "audioparsers", "flac", "mpg123", "ogg", "vorbis", "opus", "opusparse", "wavpack", "isomp4", "matroska", "wavparse", "aiff", "asf",   # kinds of files
               "id3demux", "apetag", "icydemux",                                                                              # tags in front of or behind the sound
               "spectrum", "equalizer", "autodetect", "wasapi2", "wasapi", "directsound"]                                                   # what the visualizers hear, and the way out
GST_OWN = ["libav"]                             # from the own folder: FFmpeg's decoders (AAC, ALAC, Monkey's Audio, WMA, DSD ...)

PIXBUF_LOADERS = re.compile(r"svg|webp|png|jpeg|gif|bmp|ico|tiff", re.I)

PY_SKIP_DIRS = {"test", "tests", "idlelib", "idle_test", "tkinter", "turtledemo", "ensurepip", "lib2to3", "pydoc_data", "venv", "__pycache__", "site-packages",
                "__phello__", "curses"}
PY_SKIP_DIR_PATTERNS = ("config-",)
PY_SKIP_MODULES = re.compile(r"^(_tkinter|_test|_ctypes_test|xx|_xx|readline|_gdbm|_dbm|_curses|_curses_panel|turtle\.py|antigravity\.py|_avif|_imagingtk|_imagingft|_imagingcms)", re.I)
SITE_PACKAGES = ["gi", "cairo", "PIL"]

# Libraries that must never be taken from MSYS2, whatever asks for them.
NEVER = {"opengl32.dll": "Windows' own OpenGL, or the graphics driver's: a copy here would switch the graphics chip off",
         "libgallium_wgl.dll": "part of Mesa, a software OpenGL"}

# Stand-ins for GPL libraries. For every function that something in the bundle asks of the library, the stand-in has a
# function of that name which does nothing and returns a fixed value ("default", unless named here). The values are chosen
# so that the caller sees a plain refusal: JBIG data in a TIFF picture cannot be read, LZO data in a cairo script neither,
# and Pillow cannot reduce colors by the libimagequant method. Mewsic uses none of the three.
STUBS = {
    "libjbig": {"what": "JBIG-KIT (GPL-2.0)", "asked by": "libtiff, for TIFF pictures with JBIG compression", "default": "0",
                "values": {"jbg_dec_in": "0x40", "jbg_strerror": '(long long)(size_t)"JBIG is not part of Mewsic"'}},
    "liblzo2": {"what": "LZO (GPL-2.0-or-later)", "asked by": "cairo, for compressed data in cairo scripts", "default": "-1",
                "values": {"__lzo_init_v2": "0", "_lzo_version_string": '(long long)(size_t)"0"', "lzo_version_string": '(long long)(size_t)"0"'}},
    "libimagequant": {"what": "libimagequant (GPL-3.0-or-later)", "asked by": "Pillow, for one way of reducing a picture to few colors", "default": "0", "values": {}},
}

# Packages whose license line names the GPL, or does not say what the license is, looked at one by one: why what is taken
# from them may go in.
REVIEWED = {
    "gcc-libs": "GCC's runtime libraries: GPL-3.0 with the GCC Runtime Library Exception, which allows use in any program",
    "cc-libs": "GCC's runtime libraries: GPL-3.0 with the GCC Runtime Library Exception, which allows use in any program",
    "libwinpthread": "MIT and BSD",
    "libwinpthread-git": "MIT and BSD",
    "libiconv": "the library is LGPL-2.1-or-later; the GPL in the package covers the iconv program, which is not taken",
    "gettext-runtime": "libintl is LGPL-2.1-or-later; the GPL in the package covers programs that are not taken",
    "libintl": "LGPL-2.1-or-later",
    "xz": "liblzma is in the public domain / 0BSD; the GPL in the package covers scripts that are not taken",
    "liblzma": "public domain / 0BSD",
    "zstd": "offered under BSD-3-Clause or GPL-2.0: taken under BSD-3-Clause",
    "freetype": "offered under the FreeType License or GPL-2.0: taken under the FreeType License",
    "graphite2": "offered under LGPL-2.1-or-later, MPL or GPL: taken under LGPL",
    "libidn2": "offered under LGPL-3.0-or-later or GPL-2.0-or-later: taken under LGPL",
    "libunistring": "offered under LGPL-3.0-or-later or GPL-2.0-or-later: taken under LGPL",
    "gmp": "offered under LGPL-3.0-or-later or GPL-2.0-or-later: taken under LGPL",
    "nettle": "offered under LGPL-3.0-or-later or GPL-2.0-or-later: taken under LGPL",
    "flac": "libFLAC is BSD-3-Clause; the GPL in the package covers the flac programs, which are not taken",
    "glew": "Modified BSD and MIT; the GPL in the package covers scripts that generate it, which are not taken",
    "ca-certificates": "the list of certificate authorities is Mozilla's, MPL-2.0; the GPL in the package covers scripts that are not taken",
    "libogg": "BSD-3-Clause", "libvorbis": "BSD-3-Clause", "opus": "BSD-3-Clause",
    "wavpack": "BSD-3-Clause",
    "bzip2": "bzip2 license (BSD-like)",
    "fontconfig": "the license of fontconfig itself (as the one of X11: use, change and pass on, with its notice)",
    "libpng": "PNG Reference Library License, version 2 (permissive)",
    "orc": "BSD-2-Clause",
    "libjpeg-turbo": "the license of the Independent JPEG Group, and BSD-3-Clause",
    "ncurses": "MIT",
    "libffi": "MIT",
    "pcre2": "BSD-3-Clause",
    "python": "PSF-2.0",
    "gobject-introspection-runtime": "the description files (typelibs) and the library are LGPL-2.0-or-later; the GPL in the package covers tools that are not taken",
    "gobject-introspection": "the description files (typelibs) and the library are LGPL-2.0-or-later; the GPL in the package covers tools that are not taken",
}
# The licenses that may go in without a second look, by their full names (SPDX, and the older ways MSYS2 writes some).
OK_LICENSE = re.compile(r"LGPL(-\d(\.\d)?(-only|-or-later)?)?|MIT(-0|-CMU|-Modern-Variant)?|0BSD|BSD(-[123]-Clause)?|ISC|Apache-2\.0|MPL-[12]\.[01]|PSF-2\.0|Python-2\.0(\.1)?|Zlib|libpng(-2\.0)?|IJG|"
                        r"OFL-1\.1|Unlicense|CC0-1\.0|public[ -]?domain|HPND|FTL|OpenSSL|curl|X11|Unicode-(3\.0|DFS-\d{4})|BSL-1\.0|blessing|TCL|Info-ZIP|libtiff|NTP|W3C(-\d+)?|bzip2-1\.0\.[56]", re.I)


def may_go_in(line):
    """Whether a package's license line allows what is taken from it, all of it read and not only a part that is known: where
    licenses are joined by AND (or stand side by side, as older packages write it) each of them has to be on the list; where
    there is a choice (OR) one is enough, which is then the one it is taken under. An exception (WITH) only allows more. A
    line that does not say ("custom", or nothing at all) allows nothing: that package is looked at, and goes on the list above."""
    def either(words):                          # OR binds less than AND
        ok = every(words)
        while words and words[0].upper() == "OR":
            words.pop(0)
            ok = every(words) or ok
        return ok

    def every(words):
        ok = one(words)
        while words and words[0].upper() == "AND":
            words.pop(0)
            ok = one(words) and ok
        return ok

    def one(words):
        w = words.pop(0) if words else ""
        if w == "(":
            ok = either(words)
            return words.pop(0) == ")" and ok if words else False
        if len(words) > 1 and words[0].upper() == "WITH":
            del words[:2]
        return OK_LICENSE.fullmatch(w) is not None

    parts = [x for x in re.split(r"\s{2,}", line.strip()) if x]
    for p in parts:
        words = re.findall(r"[()]|[^\s()]+", re.sub(r"^spdx:", "", p))
        if not either(words) or words:          # (something left over: not a line this can read)
            return False
    return bool(parts)

problems, notes = [], []


def problem(text):
    problems.append(text); print("PROBLEM:", text, flush=True)


def note(text):
    notes.append(text); print(text, flush=True)


def run(cmd, check=True, **kw):
    r = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **kw)
    if check and r.returncode:
        raise RuntimeError(f"{cmd[0]} failed ({r.returncode}): {' '.join(map(str, cmd))[:300]}\n{r.stdout[-3000:]}")
    return r.stdout


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def copy(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(src, dst)
    return dst


def tree_size(path):
    return sum(os.path.getsize(os.path.join(d, f)) for d, _s, fs in os.walk(path) for f in fs)


# ----------------------------------------------------------------------------------------------------------------- libraries
_imports = {}


def imports(path, objdump="objdump"):
    """{library name in lower case: [names of the functions asked of it]} for a program or library file."""
    key = os.path.normcase(os.path.abspath(path))
    if key not in _imports:
        out, cur = {}, None
        for line in run([objdump, "-p", path]).splitlines():
            m = re.match(r"\s*DLL Name:\s*(\S+)", line)
            if m:
                cur = out.setdefault(m.group(1).lower(), [])
            elif cur is not None:
                t = line.split()
                if not t:
                    cur = None
                elif not t[0].startswith("vma") and re.fullmatch(r"[A-Za-z_?@$][\w?@$.]*", t[-1]) and len(t) >= 2 and t[-1] not in ("<none>",):
                    cur.append(t[-1])
        _imports[key] = out
    return _imports[key]


def is_pe(path):
    return path.lower().endswith((".dll", ".exe", ".pyd"))


class Bundle:
    def __init__(self, a):
        self.out = os.path.abspath(a.out); self.own = os.path.abspath(a.own); self.report = os.path.abspath(a.report)
        self.prefix = os.path.abspath(a.prefix or sys.prefix)
        self.bin = os.path.join(self.out, "bin"); self.app = os.path.join(self.out, "app")
        self.pyver = f"python{sys.version_info.major}.{sys.version_info.minor}"
        self.pylib = os.path.join(self.out, "lib", self.pyver)
        self.windir = os.environ.get("SystemRoot") or r"C:\Windows"
        self.taken = {}                 # file in the bundle (relative, with /) -> the file it was copied from
        self.stub_wants = {}            # stub key -> {dll name as asked for: set of functions}
        self.version = re.search(r'^VERSION = "(.+)"', open(os.path.join(REPO, "mew", "config.py"), encoding="utf-8").read(), re.M).group(1)

    def rel(self, path):
        return os.path.relpath(path, self.out).replace("\\", "/")

    def take(self, src, dst):
        copy(src, dst)
        self.taken[self.rel(dst)] = os.path.abspath(src)
        return dst

    # ------------------------------------------------------------------ Mewsic itself
    def app_files(self):
        a = self.app
        copy(os.path.join(REPO, "mewsic.py"), os.path.join(a, "mewsic.py"))
        for d in ("mew", "art"):
            shutil.copytree(os.path.join(REPO, d), os.path.join(a, d), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        # GTK looks icons up through a list of the folders an icon theme has. On Linux the system has that list; here Mewsic's own icons bring it.
        with open(os.path.join(a, "art", "icons", "hicolor", "index.theme"), "w", encoding="utf-8", newline="\n") as f:
            f.write("[Icon Theme]\nName=Hicolor\nComment=Mewsic's own icons\nHidden=true\nDirectories=scalable/actions,scalable/apps\n\n"
                    "[scalable/actions]\nSize=16\nMinSize=8\nMaxSize=512\nContext=Actions\nType=Scalable\n\n"
                    "[scalable/apps]\nSize=48\nMinSize=8\nMaxSize=512\nContext=Applications\nType=Scalable\n")
        # The fonts as one file per weight: Windows' text system gives a variable font's bold letters the widths of its
        # thinnest weight (make_fonts.py says more). Mewsic loads these when they are there.
        static = sorted(glob.glob(os.path.join(HERE, "fonts", "*.ttf")))
        if len(static) < 5:
            problem("the single-weight font files (packaging/windows/fonts) are missing")
        for f in static:
            copy(f, os.path.join(a, "art", "fonts", "static", os.path.basename(f)))
        copy(os.path.join(REPO, "LICENSE"), os.path.join(a, "LICENSE.txt"))
        for f in ("README.md", "GUIDE.md", "CHANGELOG.md"):
            copy(os.path.join(REPO, f), os.path.join(a, f))
        os.makedirs(os.path.join(a, "lib"), exist_ok=True)
        pm = os.path.join(self.own, "bin", "libprojectM-4.dll")
        self.take(pm, os.path.join(a, "lib", "libprojectM-4.dll"))
        copy(os.path.join(REPO, "lib", "LGPL-2.1.txt"), os.path.join(a, "lib", "LGPL-2.1.txt"))
        copy(os.path.join(REPO, "lib", "mewsic-projectm-4.1.8.patch"), os.path.join(a, "lib", "mewsic-projectm-4.1.8.patch"))
        with open(os.path.join(a, "lib", "README.txt"), "w", encoding="utf-8", newline="\r\n") as f:
            f.write("libprojectM-4.dll is projectM 4.1.8, the open-source engine that draws MilkDrop presets, built for Mewsic with its two small\n"
                    "changes (mewsic-projectm-4.1.8.patch: a function that lets Mewsic say which picture buffer to draw into, and a guard so that\n"
                    "a faulty preset cannot close the player). License: GNU Lesser General Public License 2.1 (LGPL-2.1.txt). You may replace\n"
                    "the file with your own build.\n\nThe source it was built from is offered with every release of Mewsic:\n"
                    "https://github.com/EdNaybers/mewsic/releases (projectm-4.1.8-for-mewsic-source.tar.xz). How it is built for Windows:\n"
                    "packaging/windows/build-deps.sh in Mewsic's repository.\n")
        self.presets()

    def presets(self):
        """The presets as one file (their names are too long for folders on Windows, and thousands of small files make installing slow);
        the pictures presets use, and the two short texts, as they are."""
        pdir = os.path.join(self.app, "presets"); os.makedirs(pdir, exist_ok=True)
        n = bytes_ = tex = 0
        with tarfile.open(os.path.join(REPO, "presets", "milkdrop-presets.tar.xz")) as tar, \
                zipfile.ZipFile(os.path.join(pdir, "milkdrop.zip"), "w", zipfile.ZIP_STORED) as z:
            members = sorted((m for m in tar if m.isfile()), key=lambda m: m.name)
            for m in members:
                parts = m.name.split("/")
                if parts[0] != "presets" or len(parts) < 2 or ".." in parts:
                    continue
                data = tar.extractfile(m).read()
                if parts[1] == "milkdrop":
                    info = zipfile.ZipInfo("/".join(parts[2:]), date_time=(2026, 1, 1, 0, 0, 0))
                    info.external_attr = 0o644 << 16
                    z.writestr(info, data); n += 1; bytes_ += len(data)
                elif parts[1] == "textures" and len(parts) == 3:
                    os.makedirs(os.path.join(pdir, "textures"), exist_ok=True)
                    open(os.path.join(pdir, "textures", parts[2]), "wb").write(data); tex += 1
                elif len(parts) == 2:
                    open(os.path.join(pdir, parts[1]), "wb").write(data)
        note(f"presets: {n} in one file ({bytes_ / 1e6:.0f} MB), {tex} pictures for them")
        if n < 1000 or not tex:
            problem("the preset pack looks incomplete")

    # ------------------------------------------------------------------ Python
    def python(self):
        src = os.path.join(self.prefix, "lib", self.pyver)

        def skip(d, names):
            out = []
            for n in names:
                p = os.path.join(d, n)
                if os.path.isdir(p):
                    if n in PY_SKIP_DIRS or n.startswith(PY_SKIP_DIR_PATTERNS):
                        out.append(n)
                elif n.endswith((".pyc", ".pyo", ".a", ".lib")) or PY_SKIP_MODULES.match(n):
                    out.append(n)
            return out
        shutil.copytree(src, self.pylib, ignore=skip)
        for d, _s, fs in os.walk(self.pylib):
            for f in fs:
                p = os.path.join(d, f)
                self.taken[self.rel(p)] = os.path.join(src, os.path.relpath(p, self.pylib))
        sp_src = os.path.join(src, "site-packages"); sp = os.path.join(self.pylib, "site-packages")
        os.makedirs(sp, exist_ok=True)
        for name in SITE_PACKAGES:
            s = os.path.join(sp_src, name)
            if not os.path.isdir(s):
                problem(f"Python package {name} is not installed in MSYS2")
                continue
            shutil.copytree(s, os.path.join(sp, name), ignore=lambda d, names: [n for n in names if n == "__pycache__" or n.endswith((".pyc", ".a", ".h")) or PY_SKIP_MODULES.match(n)
                                                                                   or (os.path.isdir(os.path.join(d, n)) and n in ("tests", "test", "include"))])
            for d, _s, fs in os.walk(os.path.join(sp, name)):
                for f in fs:
                    p = os.path.join(d, f)
                    self.taken[self.rel(p)] = os.path.join(s, os.path.relpath(p, os.path.join(sp, name)))
        dll = glob.glob(os.path.join(self.prefix, "bin", f"lib{self.pyver}*.dll"))
        if len(dll) != 1:
            problem(f"expected one Python library in MSYS2's bin, found {dll}")
            return
        self.pydll = os.path.basename(dll[0])
        self.take(dll[0], os.path.join(self.bin, self.pydll))

    # ------------------------------------------------------------------ GTK, GStreamer and what they are used through
    def typelibs(self):
        import gi
        for ns, ver in GI_NAMESPACES:
            try:
                gi.require_version(ns, ver)
                __import__("gi.repository." + ns)
            except Exception as e:
                problem(f"{ns} {ver} cannot be used from this Python: {e}")
        repo = gi.Repository.get_default()
        names = sorted(repo.get_loaded_namespaces())
        dst = os.path.join(self.out, "lib", "girepository-1.0")
        self.typelib_dlls = set()
        for ns in names:
            p = repo.get_typelib_path(ns)
            if not p or not os.path.isfile(p):
                problem(f"no description file (typelib) for {ns}")
                continue
            self.take(p, os.path.join(dst, os.path.basename(p)))
            for m in re.findall(rb"[A-Za-z0-9_.+-]+\.dll", open(p, "rb").read()):
                self.typelib_dlls.add(m.decode().lower())
        note(f"typelibs: {len(names)} ({', '.join(names)})")
        note(f"libraries named by them: {', '.join(sorted(self.typelib_dlls))}")

    def gstreamer(self):
        dst = os.path.join(self.out, "lib", "gstreamer-1.0")
        for name in GST_PLUGINS:
            p = os.path.join(self.prefix, "lib", "gstreamer-1.0", f"libgst{name}.dll")
            if os.path.isfile(p):
                self.take(p, os.path.join(dst, os.path.basename(p)))
            else:
                problem(f"GStreamer plugin {name} is not in MSYS2 ({p})")
        for name in GST_OWN:
            p = os.path.join(self.own, "lib", "gstreamer-1.0", f"libgst{name}.dll")
            if os.path.isfile(p):
                self.take(p, os.path.join(dst, os.path.basename(p)))
            else:
                problem(f"GStreamer plugin {name} was not built ({p})")

    def pixbuf_loaders(self):
        """The readers of picture kinds that gdk-pixbuf loads on demand, and its list of them cut down to those taken."""
        base = glob.glob(os.path.join(self.prefix, "lib", "gdk-pixbuf-2.0", "*", "loaders"))
        if not base:
            note("gdk-pixbuf has no loaders folder here (all its readers are built in)")
            return
        ldir = base[0]; vdir = os.path.dirname(ldir)
        rel = os.path.relpath(vdir, self.prefix)
        took = []
        for f in sorted(os.listdir(ldir)):
            if f.lower().endswith(".dll") and PIXBUF_LOADERS.search(f):
                self.take(os.path.join(ldir, f), os.path.join(self.out, rel, "loaders", f)); took.append(f.lower())
        cache = os.path.join(vdir, "loaders.cache")
        if os.path.isfile(cache):
            text = open(cache, encoding="utf-8", errors="replace").read().replace("\r\n", "\n")
            head = "\n".join(line for line in text.split("\n\n")[0].split("\n") if line.startswith("#"))
            keep = []
            for block in text.split("\n\n"):
                lines = [line for line in block.split("\n") if line and not line.startswith("#")]
                if lines and any(t in lines[0].lower().replace("\\\\", "/").replace("\\", "/").rsplit("/", 1)[-1] for t in took):
                    first = lines[0].strip().strip('"').replace("\\\\", "/").replace("\\", "/")
                    i = first.lower().find("lib/gdk-pixbuf-2.0/")
                    if i >= 0:
                        lines[0] = '"' + first[i:].replace("/", "\\\\") + '"'       # relative to the installation, wherever that is
                    keep.append("\n".join(lines))
            with open(os.path.join(self.out, rel, "loaders.cache"), "w", encoding="utf-8", newline="\n") as f:
                f.write(head + "\n\n" + "\n\n".join(keep) + "\n\n")
            note(f"picture readers: {', '.join(took)}; listed in loaders.cache: {len(keep)}")
            if len(keep) != len(took):
                problem(f"gdk-pixbuf's list names {len(keep)} of the {len(took)} readers that were taken")
        elif took:
            problem("gdk-pixbuf has readers but no loaders.cache")

    def programs(self):
        # GLib's message bus for Windows (gdbus.exe, a program that stays in the background) is left out on purpose: Mewsic
        # does not use a message bus on Windows (mew/onlyone.py and mew/smtc.py do with Windows' own means what it would be for).
        for name, where, needed in (("gspawn-win64-helper.exe", self.prefix, False), ("gspawn-win64-helper-console.exe", self.prefix, False),
                                    ("ffmpeg.exe", self.own, True), ("ffprobe.exe", self.own, True), ("glew32.dll", self.prefix, True)):
            p = os.path.join(where, "bin", name)
            if os.path.isfile(p):
                self.take(p, os.path.join(self.bin, name))
            elif needed:
                problem(f"{name} is missing ({p})")
        # Mewsic's own FFmpeg libraries go in before anything is followed, so that nothing else can come in under their names.
        self.own_ffmpeg = {}
        for p in glob.glob(os.path.join(self.own, "bin", "*.dll")):
            n = os.path.basename(p)
            if re.match(r"(av|sw)[a-z]+-\d+\.dll$", n, re.I):
                self.take(p, os.path.join(self.bin, n)); self.own_ffmpeg[n.lower()] = sha256(p)
        if len(self.own_ffmpeg) < 4:
            problem(f"Mewsic's own FFmpeg libraries are incomplete: {sorted(self.own_ffmpeg)}")

    def data(self):
        # settings descriptions of GTK 4 (the color and file choosers store their state through them)
        sdir = os.path.join(self.out, "share", "glib-2.0", "schemas"); os.makedirs(sdir, exist_ok=True)
        got = 0
        for p in glob.glob(os.path.join(self.prefix, "share", "glib-2.0", "schemas", "org.gtk.gtk4.*.gschema.xml")):
            self.take(p, os.path.join(sdir, os.path.basename(p))); got += 1
        if got:
            run([os.path.join(self.prefix, "bin", "glib-compile-schemas.exe"), sdir])
        else:
            problem("GTK 4's settings descriptions were not found")
        ca = next((p for p in (os.path.join(self.prefix, "etc", "ssl", "cert.pem"), os.path.join(self.prefix, "etc", "ssl", "certs", "ca-bundle.crt")) if os.path.isfile(p)), None)
        if ca:
            # made on the build machine by MSYS2's ca-certificates package from Mozilla's list, so it belongs to no package as a file
            copy(ca, os.path.join(self.out, "etc", "ssl", "cert.pem"))
            self.ca_version = run(["pacman", "-Q", PKG + "ca-certificates"], check=False).strip()
        else:
            problem("the list of certificate authorities (ca-certificates) was not found")

    # ------------------------------------------------------------------ following what each library asks for
    def is_system(self, name):
        return name.startswith(("api-ms-win-", "ext-ms-")) or os.path.isfile(os.path.join(self.windir, "System32", name))

    def stub_for(self, name):
        stem = name.lower()
        return next((k for k in STUBS if stem.startswith(k)), None)

    def closure(self):
        have = {f.lower(): os.path.join(self.bin, f) for f in os.listdir(self.bin)}
        todo = [os.path.join(d, f) for d, _s, fs in os.walk(self.out) for f in fs if is_pe(f)]
        for n in sorted(self.typelib_dlls):
            p = os.path.join(self.prefix, "bin", n)
            if n in have:
                continue
            if os.path.isfile(p):
                have[n] = self.take(p, os.path.join(self.bin, os.path.basename(p))); todo.append(have[n])
            else:
                problem(f"a typelib names {n}, which is not in MSYS2's bin")
        seen, missing = set(), {}
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            seen.add(f)
            for dll, funcs in imports(f).items():
                if dll in have:
                    continue
                k = self.stub_for(dll)
                if k:
                    self.stub_wants.setdefault(k, {}).setdefault(dll, set()).update(funcs)
                    if not funcs:
                        problem(f"{self.rel(f)} asks for {dll} by number, not by name: a stand-in cannot be made")
                    continue
                if dll in NEVER:
                    if not self.is_system(dll):
                        problem(f"{self.rel(f)} asks for {dll}, which Windows should have and does not")
                    continue
                p = os.path.join(self.prefix, "bin", dll)
                if os.path.isfile(p):
                    real = next((x for x in os.listdir(os.path.dirname(p)) if x.lower() == dll), dll)
                    have[dll] = self.take(os.path.join(self.prefix, "bin", real), os.path.join(self.bin, real)); todo.append(have[dll])
                elif not self.is_system(dll):
                    missing.setdefault(dll, []).append(self.rel(f))
        for dll, who in sorted(missing.items()):
            problem(f"{dll} is asked for by {', '.join(who[:4])} and is neither in MSYS2 nor part of Windows")
        self.make_stubs()

    def make_stubs(self):
        work = os.path.join(self.report, "stubs"); os.makedirs(work, exist_ok=True)
        self.stubs = {}
        for key, per_dll in sorted(self.stub_wants.items()):
            spec = STUBS[key]
            for dll, funcs in sorted(per_dll.items()):
                real = next((x for x in os.listdir(os.path.join(self.prefix, "bin")) if x.lower() == dll), dll)
                c = os.path.join(work, os.path.splitext(real)[0] + ".c")
                with open(c, "w", encoding="utf-8", newline="\n") as f:
                    f.write(f"/* {real}: a stand-in written for Mewsic. It is NOT {spec['what']}, and contains nothing of it.\n"
                            f"   {spec['what']} is under a license that does not go together with Mewsic's, so it is left out. This file exists\n"
                            f"   only so that the library which names it ({spec['asked by']}) can be loaded: every function answers with a refusal. */\n#include <stddef.h>\n")
                    for fn in sorted(funcs):
                        f.write(f"__declspec(dllexport) long long {fn}(void) {{ return {spec['values'].get(fn, spec['default'])}; }}\n")
                out = os.path.join(self.bin, real)
                run(["gcc", "-O1", "-shared", "-s", "-nostartfiles", "-Wl,--entry,0", "-o", out, c])
                self.stubs[real] = sorted(funcs)
                note(f"stand-in {real}: {len(funcs)} functions ({', '.join(sorted(funcs))})")
                copy(c, os.path.join(self.out, "share", "licenses", "mewsic-stand-ins", os.path.basename(c)))
        for k in STUBS:
            if k not in self.stub_wants:
                note(f"no stand-in needed for {k}: nothing asks for it")

    # ------------------------------------------------------------------ the launcher
    def launcher(self):
        v = [int(x) for x in (self.version.split(".") + ["0", "0", "0"])[:4]]
        work = os.path.join(self.report, "launcher"); os.makedirs(work, exist_ok=True)
        man = open(os.path.join(HERE, "mewsic.manifest"), encoding="utf-8").read().replace("@VERSION4@", ".".join(map(str, v)))
        open(os.path.join(work, "mewsic.manifest.out"), "w", encoding="utf-8", newline="\n").write(man)
        copy(os.path.join(HERE, "mewsic.ico"), os.path.join(work, "mewsic.ico"))
        for exe, flags in (("Mewsic.exe", ["-mwindows"]), ("mewsic-console.exe", ["-DCONSOLE", "-mconsole"])):
            rc = open(os.path.join(HERE, "mewsic.rc"), encoding="utf-8").read()
            rc = rc.replace("@VERSIONC@", ",".join(map(str, v))).replace("@VERSION@", self.version).replace("@EXENAME@", exe)
            rcf = os.path.join(work, exe + ".rc"); open(rcf, "w", encoding="utf-8", newline="\n").write(rc)
            res = os.path.join(work, exe + ".res.o")
            run(["windres", "-i", os.path.basename(rcf), "-o", res, "--include-dir", work], cwd=work)
            run(["gcc", "-O2", "-Wall", "-municode", *flags, f'-DPYDLL=L"{self.pydll}"', os.path.join(HERE, "launcher.c"), res, "-o", os.path.join(self.out, exe), "-s"])

    # ------------------------------------------------------------------ making it start quickly
    def compile_python(self):
        """Python normally keeps a ready-to-run copy of every module it has read. Mewsic's folder is never written to, so those
        copies are made here. For Python's own modules they are taken as they are; for Mewsic's own code they are checked against
        the source at every start, so that someone who changes a .py file sees the change."""
        mode = py_compile.PycInvalidationMode
        for d, m in ((self.pylib, mode.UNCHECKED_HASH), (self.app, mode.CHECKED_HASH)):
            ok = compileall.compile_dir(d, quiet=2, force=True, invalidation_mode=m, workers=1)
            if not ok:
                note(f"some files in {self.rel(d)} did not compile (templates and examples that are not Python 3 are expected among them)")

    def strip_own(self):
        for rel, src in list(self.taken.items()):
            if is_pe(rel) and os.path.abspath(src).startswith(self.own):
                run(["strip", "--strip-unneeded", os.path.join(self.out, rel)], check=False)

    # ------------------------------------------------------------------ what is inside, and may it be
    def inventory(self):
        files = sorted(f for f in self.taken if os.path.abspath(self.taken[f]).startswith(self.prefix))
        owner, info = {}, {}
        msys = lambda p: "/" + os.path.relpath(p, os.path.dirname(self.prefix)).replace("\\", "/")
        paths = [msys(self.taken[f]) for f in files]
        for i in range(0, len(paths), 200):
            out = run(["pacman", "-Qo", *paths[i:i + 200]], check=False, env={**os.environ, "LC_ALL": "C"})
            for line in out.splitlines():
                m = re.match(r"(.+?) is owned by (\S+) (\S+)\s*$", line)
                if m:
                    owner[m.group(1)] = (m.group(2), m.group(3))
        pkgs = sorted({v[0] for v in owner.values()})
        for i in range(0, len(pkgs), 50):
            cur = None
            for line in run(["pacman", "-Qi", *pkgs[i:i + 50]], check=False, env={**os.environ, "LC_ALL": "C"}).splitlines():
                m = re.match(r"(\w[\w ]*?)\s*:\s*(.*)", line)
                if not m:
                    continue
                k, v = m.group(1), m.group(2)
                if k == "Name":
                    cur = info.setdefault(v, {})
                elif cur is not None and k in ("Version", "Licenses", "URL", "Description"):
                    cur[k] = v
        self.packages = {}
        unowned = []
        for f, p in zip(files, paths):
            o = owner.get(p)
            if o:
                self.packages.setdefault(o[0], []).append(f)
            else:
                unowned.append(f)
        if unowned:
            problem(f"{len(unowned)} files taken from MSYS2 belong to no package, for example {unowned[:5]}")
        # license texts of every package something was taken from
        ldir = os.path.join(self.out, "share", "licenses")
        for pkg in sorted(self.packages):
            got = 0
            for line in run(["pacman", "-Qlq", pkg], check=False).splitlines():
                line = line.strip()
                if "/share/licenses/" in line and not line.endswith("/"):
                    src = os.path.join(os.path.dirname(self.prefix), line.lstrip("/").replace("/", os.sep))
                    if os.path.isfile(src):
                        copy(src, os.path.join(ldir, line.split("/share/licenses/", 1)[1].replace("/", os.sep))); got += 1
            if not got:
                # the package brings no license text: the standard text of the license it states, kept in packaging/windows/licenses
                short = pkg[len(PKG):] if pkg.startswith(PKG) else pkg
                lic = info.get(pkg, {}).get("Licenses", "")
                name = ("libvorbis-COPYING.txt" if short == "libvorbis" else "LGPL-2.1.txt" if "LGPL-2.1" in lic else "LGPL-2.0.txt" if "LGPL-2.0" in lic or lic.strip() == "LGPL"
                        else "MPL-2.0.txt" if short == "ca-certificates" else None)
                if name:
                    copy(os.path.join(HERE, "licenses", name), os.path.join(ldir, short, name))
                    with open(os.path.join(ldir, short, "NOTE.txt"), "w", encoding="utf-8", newline="\r\n") as f:
                        f.write(f"{short} {info.get(pkg, {}).get('Version', '')}: license as MSYS2 states it: {lic}\nThe package itself brings no license text; {name} beside this note is that license's text.\n")
                    got = 1
                else:
                    problem(f"{short} ({lic}) comes without a license text, and none is kept for it in packaging/windows/licenses")
            info.setdefault(pkg, {})["license files"] = got
        if os.path.exists(os.path.join(self.out, "etc", "ssl", "cert.pem")):
            copy(os.path.join(HERE, "licenses", "MPL-2.0.txt"), os.path.join(ldir, "ca-certificates", "MPL-2.0.txt"))
        self.info = info
        # the gate
        # the three parts built for Mewsic: their own license files, as build-deps.sh kept them
        own_lic = os.path.join(self.own, "licenses")
        for name in ("ffmpeg", "gst-libav", "projectm"):
            d = os.path.join(own_lic, name)
            if os.path.isdir(d) and os.listdir(d):
                shutil.copytree(d, os.path.join(ldir, name), dirs_exist_ok=True)
            else:
                copy(os.path.join(HERE, "licenses", "LGPL-2.1.txt"), os.path.join(ldir, name, "LGPL-2.1.txt"))
        for pkg in sorted(self.packages):
            short = pkg[len(PKG):] if pkg.startswith(PKG) else pkg
            lic = info.get(pkg, {}).get("Licenses", "")
            if "GCC-exception" in lic and short.startswith(("libgcc", "libstdc++", "libgomp", "libatomic", "libquadmath", "libssp", "gcc-libs", "cc-libs")):
                REVIEWED.setdefault(short, "GCC's runtime library: GPL-3.0 with the GCC Runtime Library Exception, which allows its use in any program")
            if short == "ffmpeg":
                problem(f"files of MSYS2's own FFmpeg (GPL) were taken: {self.packages[pkg][:6]}")
            elif short not in REVIEWED and not may_go_in(lic):
                problem(f"{short} has a license that has not been looked at ({lic or 'it states none'}): {', '.join(self.packages[pkg][:6])}")

    def check_ffmpeg(self):
        for n, h in sorted(self.own_ffmpeg.items()):
            p = os.path.join(self.bin, n)
            src = self.taken.get(self.rel(p), "")
            if not os.path.abspath(src).startswith(self.own):
                problem(f"bin/{n} did not come from Mewsic's own FFmpeg")
        out = run([os.path.join(self.bin, "ffmpeg.exe"), "-hide_banner", "-version"], check=False, env={**os.environ, "PATH": self.bin + os.pathsep + os.path.join(self.windir, "System32")})
        self.ffmpeg_version = out.splitlines()[0] if out else "?"
        conf = next((line for line in out.splitlines() if line.startswith("configuration:")), "")
        if not conf:
            problem(f"the bundled ffmpeg.exe does not start: {out[:300]}")
        if re.search(r"--enable-(gpl|nonfree|version3)", conf):
            problem("the bundled FFmpeg was built with GPL, version 3 or nonfree parts")
        lic = run([os.path.join(self.bin, "ffmpeg.exe"), "-hide_banner", "-L"], check=False, env={**os.environ, "PATH": self.bin + os.pathsep + os.path.join(self.windir, "System32")})
        if "GNU Lesser General Public" not in lic:
            problem(f"the bundled FFmpeg does not say it is under the LGPL: {lic[:200]}")
        note(self.ffmpeg_version)

    def write_texts(self):
        os.makedirs(self.report, exist_ok=True)
        own_note = ""
        src_list = os.path.join(self.own, "sources", "SOURCES.txt")
        if os.path.isfile(src_list):
            own_note = open(src_list, encoding="utf-8").read()
        lines = []
        w = lines.append
        w("")
        w("")
        w("MEWSIC FOR WINDOWS: WHAT ELSE IS INSIDE")
        w("=======================================")
        w("")
        w("On Linux, Mewsic uses the GTK, GStreamer, FFmpeg and Python that the system has. Windows has none of them, so the Windows")
        w("version brings its own. All of it is other people's free software; Mewsic only uses it, unchanged, as separate library files")
        w("that you may replace with your own builds. The license texts are in the folder share\\licenses of the installation.")
        w("")
        w("Built for Mewsic from the makers' sources (packaging/windows/build-deps.sh in Mewsic's repository says how):")
        w(f"  FFmpeg ({self.ffmpeg_version}): LGPL-2.1-or-later. Only its audio side, without any GPL or outside part.")
        w("    Files: bin\\av*.dll, bin\\sw*.dll, bin\\ffmpeg.exe, bin\\ffprobe.exe. Source: https://ffmpeg.org/")
        w("  gst-libav, GStreamer's plugin that uses FFmpeg: LGPL-2.1-or-later. File: lib\\gstreamer-1.0\\libgstlibav.dll.")
        w("    Source: https://gstreamer.freedesktop.org/src/gst-libav/")
        w("  projectM 4.1.8 with two small changes: LGPL-2.1. File: app\\lib\\libprojectM-4.dll. See app\\lib\\README.txt.")
        w("  The exact source archives used for these three are attached to every release: https://github.com/EdNaybers/mewsic/releases")
        if own_note:
            w("  They were (sha256, file, where from):")
            for line in own_note.strip().splitlines():
                w("    " + line)
        w("")
        w("The typefaces, Nunito and Quicksand (SIL Open Font License 1.1, app\\art\\fonts\\OFL-license.txt), are here as one file per")
        w("weight, in app\\art\\fonts\\static. Nunito's four are not the original files: they were cut from the variable font for")
        w("Mewsic (packaging/windows/make_fonts.py). Quicksand Bold is the Quicksand project's own file, unchanged.")
        w("")
        if self.stubs:
            w("Left out on purpose, with a stand-in in their place:")
            for real, funcs in sorted(self.stubs.items()):
                spec = STUBS[self.stub_for(real)]
                w(f"  bin\\{real} is NOT {spec['what']}. That library is under the GPL, which does not go together with Mewsic's license,")
                w(f"    so it is not included. Another library names it ({spec['asked by']}) and would not load without a file of this")
                w("    name; the file here was written for Mewsic and answers every request with a refusal. Its source (a few lines) is in")
                w("    share\\licenses\\mewsic-stand-ins.")
            w("")
        w("Taken unchanged from MSYS2 (https://www.msys2.org), which builds them from the makers' sources. For each: version, license as")
        w("MSYS2 states it, and where MSYS2 keeps the source it built from.")
        w("")
        for pkg in sorted(self.packages):
            short = pkg[len(PKG):] if pkg.startswith(PKG) else pkg
            i = self.info.get(pkg, {})
            w(f"  {short} {i.get('Version', '?')}: {i.get('Licenses', '?')}")
            if short in REVIEWED and (re.search(r"(?<![LA])GPL", i.get("Licenses", "")) or not may_go_in(i.get("Licenses", ""))):
                w(f"    Note: {REVIEWED[short]}.")
            w(f"    {i.get('URL', '')}   source: https://packages.msys2.org/packages/{pkg}")
        w("")
        w(f"  The list of certificate authorities for https (etc\\ssl\\cert.pem) is Mozilla's, MPL-2.0, as put together by {getattr(self, 'ca_version', 'ca-certificates') or 'ca-certificates'}.")
        w("")
        w("If one of these links should ever be dead, ask at https://github.com/EdNaybers/mewsic/issues and the source will be provided.")
        w("")
        base = open(os.path.join(REPO, "THIRD-PARTY.txt"), encoding="utf-8").read().rstrip("\n")
        with open(os.path.join(self.app, "THIRD-PARTY.txt"), "w", encoding="utf-8", newline="\r\n") as f:
            f.write(base + "\n" + "\n".join(lines) + "\n")
        with open(os.path.join(self.report, "inventory.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write(f"Mewsic {self.version} for Windows, put together {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime())}\n")
            f.write(f"Python {sys.version.split()[0]}, MSYS2 prefix {self.prefix}\n\n")
            total = tree_size(self.out)
            f.write(f"size: {total / 1e6:.1f} MB in {sum(len(fs) for _d, _s, fs in os.walk(self.out))} files\n")
            for sub in sorted(os.listdir(self.out)):
                p = os.path.join(self.out, sub)
                f.write(f"  {sub:24} {(tree_size(p) if os.path.isdir(p) else os.path.getsize(p)) / 1e6:8.1f} MB\n")
            f.write("\nnotes:\n" + "\n".join("  " + n for n in notes) + "\n")
            f.write("\nproblems:\n" + ("\n".join("  " + p for p in problems) if problems else "  none") + "\n")
            f.write("\npackages and the files taken from each:\n")
            for pkg in sorted(self.packages):
                i = self.info.get(pkg, {})
                f.write(f"\n{pkg} {i.get('Version', '?')}  [{i.get('Licenses', '?')}]  license files copied: {i.get('license files', 0)}\n")
                fs = self.packages[pkg]
                for x in fs[:40]:
                    f.write(f"    {x}\n")
                if len(fs) > 40:
                    f.write(f"    ... and {len(fs) - 40} more\n")
            f.write("\nthe 45 largest files:\n")
            sizes = sorted(((os.path.getsize(os.path.join(d, x)), self.rel(os.path.join(d, x))) for d, _s, fs in os.walk(self.out) for x in fs), reverse=True)
            for n, x in sizes[:45]:
                f.write(f"  {n / 1e6:7.1f} MB  {x}\n")
            f.write("\nlibraries in bin and what each asks for:\n")
            for n in sorted(os.listdir(self.bin)):
                if is_pe(n):
                    f.write(f"  {n}: {', '.join(sorted(imports(os.path.join(self.bin, n))))}\n")
        json.dump({"version": self.version, "python_dll": self.pydll, "problems": problems, "size": tree_size(self.out)},
                  open(os.path.join(self.report, "bundle.json"), "w"), indent=1)

    def final_checks(self):
        for must in ("Mewsic.exe", "mewsic-console.exe", "bin/ffmpeg.exe", "bin/ffprobe.exe", "bin/glew32.dll", "app/mewsic.py", "app/mew/plat.py", "app/mew/smtc.py", "app/mew/onlyone.py",
                     "app/lib/libprojectM-4.dll", "app/presets/milkdrop.zip", "app/presets/first.txt", "app/LICENSE.txt", "app/THIRD-PARTY.txt", "etc/ssl/cert.pem",
                     "app/art/fonts/static/Nunito-SemiBold.ttf", "app/art/fonts/static/Quicksand-Bold.ttf", "app/art/fonts/OFL-license.txt",
                     "lib/girepository-1.0/Gtk-4.0.typelib", "lib/girepository-1.0/GdkWin32-4.0.typelib", "lib/girepository-1.0/Gst-1.0.typelib", "lib/gstreamer-1.0/libgstlibav.dll",
                     "lib/gstreamer-1.0/libgstwasapi2.dll", f"lib/{self.pyver}/os.py", f"lib/{self.pyver}/site-packages/gi/__init__.py"):
            if not os.path.exists(os.path.join(self.out, must)):
                problem(f"{must} is not in the bundle")
        for d, _s, fs in os.walk(self.out):
            for f in fs:
                low = f.lower()
                if low in NEVER or low.startswith(("libx264", "libx265", "libfaad", "libmad", "libdvd", "libcdio", "libxvid", "libpostproc", "libreadline", "libgdbm", "libmpeg2", "liba52", "libdca",
                                                   "libsidplay", "librubberband", "libvidstab")):
                    problem(f"{self.rel(os.path.join(d, f))} must not be in the bundle")
        py = glob.glob(os.path.join(self.out, "**", "*.py"), recursive=True)
        pyc = glob.glob(os.path.join(self.out, "**", "*.pyc"), recursive=True)
        note(f"{len(py)} Python files, {len(pyc)} of them ready-compiled")

    def build(self):
        if os.path.exists(self.out):
            shutil.rmtree(self.out)
        os.makedirs(self.bin); os.makedirs(self.report, exist_ok=True)
        for step in (self.app_files, self.python, self.typelibs, self.gstreamer, self.pixbuf_loaders, self.programs, self.data, self.closure, self.launcher,
                     self.strip_own, self.compile_python, self.inventory, self.check_ffmpeg, self.write_texts, self.final_checks, self.write_texts):
            t = time.time()
            try:
                step()
            except Exception as e:
                import traceback
                traceback.print_exc()
                problem(f"{step.__name__}: {type(e).__name__}: {str(e)[:1500]}")
            print(f"-- {step.__name__}: {time.time() - t:.1f} s", flush=True)
        try:
            if not os.path.exists(os.path.join(self.report, "inventory.txt")) or problems:
                self.packages = getattr(self, "packages", {}); self.info = getattr(self, "info", {}); self.stubs = getattr(self, "stubs", {})
                self.ffmpeg_version = getattr(self, "ffmpeg_version", "?"); self.pydll = getattr(self, "pydll", "?")
                self.write_texts()
        except Exception as e:
            print("report:", e)
        print(f"\n{len(problems)} problem(s)", *problems, sep="\n  ")
        for p in problems[:9]:
            print(f"::error::{p[:900]}")
        if not problems:
            print(f"::notice::Mewsic {self.version} for Windows put together: {tree_size(self.out) / 1e6:.0f} MB")
        return 1 if problems else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--own", required=True, help="the folder build-deps.sh built into")
    ap.add_argument("--out", required=True, help="the folder to make")
    ap.add_argument("--report", required=True, help="where to write what was done")
    ap.add_argument("--prefix", help="MSYS2's UCRT64 folder (default: where this Python is)")
    sys.exit(Bundle(ap.parse_args()).build())
