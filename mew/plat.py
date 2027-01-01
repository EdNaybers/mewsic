"""What differs between Linux and Windows, kept in one place. The rest of Mewsic asks here and is the same program on both.

Nothing in here needs GTK, so the helpers and the tests can use it as well."""
import os, shutil, sys, time, subprocess

WIN = os.name == "nt"
SYSTEM = "Windows" if WIN else "Linux"
FILES = "File Explorer" if WIN else "the file manager"        # as said in sentences on screen
EXE = os.environ.get("MEWSIC_EXE") or ""        # set by Mewsic.exe, the Windows launcher: its own path
HOME = os.environ.get("MEWSIC_HOME") or ""      # ... and the folder it is in (bin, lib, share and app are beside it)
BIN = os.path.join(HOME, "bin") if HOME else os.path.dirname(sys.executable)

if WIN:
    # A window program has no console. Without this, every helper program it starts (ffmpeg, ffprobe) would flash one up.
    _popen = subprocess.Popen.__init__

    def _quiet(self, *a, **k):
        k.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
        _popen(self, *a, **k)
    subprocess.Popen.__init__ = _quiet
    try:
        os.add_dll_directory(BIN)                # libraries Mewsic loads by path (MilkDrop's engine) find what they need there
    except (OSError, AttributeError):
        pass


def places(root, env):
    """(data, cache, backups, portable) when nothing else says where Mewsic keeps its things: the places the system means for that."""
    if WIN:
        base = env.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
        data = os.path.join(base, "Mewsic")
        return data, os.path.join(data, "Cache"), env.get("MEWSIC_BACKUPS") or os.path.join(base, "Mewsic Backups"), False

    def xdg(var, default):                # the rules say: only absolute paths count
        d = env.get(var) or ""
        return d if os.path.isabs(d) else os.path.expanduser(default)
    data = os.path.join(xdg("XDG_DATA_HOME", "~/.local/share"), "mewsic")
    return data, os.path.join(xdg("XDG_CACHE_HOME", "~/.cache"), "mewsic"), env.get("MEWSIC_BACKUPS") or data + "-backups", False


def inside(path, folder):
    """Is path the folder itself or something in it? Windows does not tell A from a and has two kinds of slashes."""
    a, b = os.path.normcase(os.path.normpath(path)), os.path.normcase(os.path.normpath(folder))
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


def other_computer(path):
    """Windows: the name of the computer whose shared folder this path is in (\\\\name\\folder), or "". Merely asking whether such
    a file is there calls that computer, and signs in to it."""
    p = os.path.normpath(path).replace("/", "\\") if WIN else ""
    if p[:4] in ("\\\\?\\", "\\\\.\\"):                 # (the long way of writing a path: \\?\UNC\name\folder, and \\?\C:\folder on this one)
        p = "\\\\" + p[8:] if p[4:8].upper() == "UNC\\" else ""
    return p[2:].split("\\")[0].casefold() if p.startswith("\\\\") else ""


def short_home(path):
    """A path as people write it: ~ for the home folder on Linux, the full path on Windows."""
    home = os.path.expanduser("~")
    return path if WIN or not path.startswith(home) else "~" + path[len(home):]


def strftime(fmt, when=None):
    """time.strftime that understands %-d and %-I (no leading zero) on Windows as well, where the same is written %#d."""
    return time.strftime(fmt.replace("%-", "%#") if WIN else fmt, *(() if when is None else (when,)))


def replace(src, dst):
    """os.replace, patient on Windows: there a file cannot be replaced during the moment a virus scanner or a reader holds it."""
    if not WIN:
        return os.replace(src, dst)
    for i in range(40):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if i == 39:
                raise
            time.sleep(0.025 + 0.005 * i)


def write_whole(path, text):
    """Write a file so that it is either all there or was not touched: beside its place first, and then into it."""
    tmp = os.path.join(os.path.dirname(path), f".mewsic-{os.getpid()}.part")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if os.path.exists(path):
            shutil.copymode(path, tmp)
        replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- other programs
def app_command():
    """How to start Mewsic itself once more."""
    return [EXE] if EXE else [sys.executable, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mewsic.py")]


def helper_command(script):
    """How to run one of Mewsic's helper scripts with the Python Mewsic runs on."""
    return [EXE, "--helper", script] if EXE else [sys.executable, script]


def low_priority(cmd):
    """(cmd, extra arguments for Popen) to run a program without it getting in anybody's way."""
    if WIN:
        return cmd, {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS}
    import shutil
    return (["nice", "-n", "15"] + cmd if shutil.which("nice") else cmd), {}


def lowest_priority():
    """This process steps back behind everything else on the computer."""
    if WIN:
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            k.SetPriorityClass(k.GetCurrentProcess(), 0x00000040)         # IDLE_PRIORITY_CLASS
        except Exception:
            pass
        return
    try:
        os.nice(19)
    except OSError:
        pass
    try:                # "batch": never preferred over anything interactive
        os.sched_setscheduler(0, os.SCHED_BATCH, os.sched_param(0))
    except (OSError, AttributeError):
        pass


def alive(pid):
    """Is there still a process with this number?"""
    if not WIN:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except OSError:
            return True
    import ctypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    h = k.OpenProcess(0x00100000, 0, int(pid))        # SYNCHRONIZE
    if not h:
        return False
    try:
        return k.WaitForSingleObject(h, 0) == 0x102   # WAIT_TIMEOUT: it has not ended
    finally:
        k.CloseHandle(h)


def wait_gone(pid, limit=30.0):
    """Wait until the process with this number has ended (Mewsic starting again after a restore waits for the old one)."""
    end = time.time() + limit
    while alive(pid) and time.time() < end:
        time.sleep(0.2)


def restart_after(pid):
    """Start Mewsic again as soon as the process with this number has gone. Returns at once."""
    if WIN:
        subprocess.Popen(app_command() + ["--after", str(pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=subprocess.CREATE_NO_WINDOW | subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    else:
        cmd = app_command()
        subprocess.Popen(["/bin/sh", "-c", 'while kill -0 "$1" 2>/dev/null; do sleep 0.2; done; shift; exec "$@"', "sh", str(pid)] + cmd,
                         start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


_mutex = None


def mark_running():
    """Windows: a sign the installer looks for, so that it can ask for Mewsic to be closed before it replaces its files."""
    global _mutex
    if WIN and _mutex is None:
        try:
            import ctypes
            k = ctypes.windll.kernel32
            k.CreateMutexW.restype = ctypes.c_void_p
            k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
            _mutex = k.CreateMutexW(None, 0, "MewsicPlayerIsRunning")
        except Exception:
            pass


def open_path(path, reveal=False):
    """Show a folder or open a file in the desktop's own way. reveal: open the folder a file is in, with the file marked. '' or an error text."""
    try:
        if WIN:
            if reveal and os.path.exists(path) and not os.path.isdir(path):
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(os.path.normpath(os.path.dirname(path) if reveal and not os.path.isdir(path) else path))
            return ""
        from gi.repository import Gio, GLib
        Gio.AppInfo.launch_default_for_uri(GLib.filename_to_uri(os.path.dirname(path) if reveal and not os.path.isdir(path) else path), None)
        return ""
    except Exception as e:
        return str(getattr(e, "message", "") or e)


# ---------------------------------------------------------------- inside the process
def load_fonts(files):
    """Make font files available to this program only (nothing is installed on the system)."""
    if WIN:
        try:
            import ctypes
            add = ctypes.windll.gdi32.AddFontResourceExW
            add.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_void_p]
            for f in files:
                add(f, 0x10, None)               # FR_PRIVATE
        except Exception as e:
            print("fonts:", e)
        try:
            import gi
            gi.require_version("PangoCairo", "1.0")
            from gi.repository import PangoCairo
            fm = PangoCairo.FontMap.get_default()
            if hasattr(fm, "add_font_file"):
                for f in files:
                    fm.add_font_file(f)
        except Exception as e:
            print("fonts:", e)
        return
    import ctypes, ctypes.util
    try:
        fc = ctypes.CDLL(ctypes.util.find_library("fontconfig") or "libfontconfig.so.1")
        fc.FcConfigAppFontAddFile.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        for f in files:
            fc.FcConfigAppFontAddFile(None, f.encode())
    except Exception as e:
        print("fonts:", e)


def trim_memory():
    """Hand memory that was freed back to the system (Linux keeps it otherwise; Windows does this by itself)."""
    if WIN:
        return
    try:
        import ctypes
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass




_handles = {}           # Windows: id(a GTK window) -> the number the system knows it by, once found


def window_handle(window, hidden=False):
    """Windows: the number the system knows a GTK window by (its HWND), or 0 while it has none. A window that is made but
    not on screen is found only with hidden=True."""
    if not WIN:
        return 0
    try:
        s = window.get_surface()
        if s is None:
            return 0
        import gi
        gi.require_version("GdkWin32", "4.0")
        from gi.repository import GdkWin32
        for owner, name in ((GdkWin32, "win32_surface_get_handle"), (getattr(GdkWin32, "Win32Surface", None), "get_handle"), (GdkWin32, "win32_surface_get_impl_hwnd")):
            fn = getattr(owner, name, None)
            if fn is not None:
                h = fn(s)
                if h:
                    return int(h)
    except Exception:
        pass
    # GTK does not say, in the form Python gets it: ask Windows for this process's window with that title. A window that
    # shows is looked for among those on screen, and one that is hidden (when that is asked for) among the hidden: the big
    # window and the compact player carry the same title, and only one of them is on screen at a time. Once found, a
    # window's number is kept (it has the same one for as long as it lives), and no other window is taken for it: so
    # the two are told apart also while both are hidden, or both on screen for a moment as one takes over from the other.
    try:
        import ctypes
        from ctypes import wintypes
        u = ctypes.windll.user32
        pid, title, found = os.getpid(), window.get_title() or "", []
        shown = bool(window.get_visible())
        if not shown and not hidden:
            return 0
        u.IsWindow.argtypes = [wintypes.HWND]
        for k in [k for k, h in _handles.items() if not u.IsWindow(h)]:
            del _handles[k]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        if id(window) in _handles:
            if bool(u.IsWindowVisible(_handles[id(window)])) == shown:
                return _handles[id(window)]
            del _handles[id(window)]            # found while it was hidden, among others that were: look again now that it can be told apart
        taken = set(_handles.values())

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _l):
            p = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and bool(u.IsWindowVisible(hwnd)) == shown:
                # GTK gives its tooltips and menus windows of their own, of the same class as real windows, and names every
                # one of them after the app, which is also the big window's title while nothing plays. They are told apart
                # by what they are to Windows: a popup that belongs to another window. (A real window in full screen is a
                # popup as well, but belongs to none.)
                cls = ctypes.create_unicode_buffer(64)
                u.GetClassNameW(hwnd, cls, 64)
                n = u.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(n + 1)
                u.GetWindowTextW(hwnd, buf, n + 1)
                popup = bool(u.GetWindowLongW(hwnd, -16) & 0x80000000) and bool(u.GetWindow(hwnd, 4))      # WS_POPUP, and an owner
                if cls.value == "gdkSurfaceToplevel" and buf.value == title and not popup and int(hwnd) not in taken:
                    found.append(hwnd)
            return True
        u.EnumWindows.argtypes = [ctypes.c_void_p, wintypes.LPARAM]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
        u.GetClassNameW.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int]
        u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        u.GetWindow.argtypes = [wintypes.HWND, ctypes.c_uint]
        u.GetWindow.restype = ctypes.c_void_p
        u.EnumWindows(each, 0)
        if found and found[0]:
            _handles[id(window)] = int(found[0])
            return int(found[0])
        return 0
    except Exception as e:
        print("window handle:", e)
        return 0


def work_area(window=None, framed=False):
    """The room a window can take on its screen without lying under the taskbar or a panel: (width, height), in the units
    GTK measures windows in. For the screen that window is on; without one, the main screen (Windows) or the smallest
    (Linux, which does not say where its panels are, so some room is left for them). `framed`: for a window that gets
    its title bar and edges from Windows, which come on top of its own size. None: it could not be told."""
    try:
        import gi
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gdk
        d = Gdk.Display.get_default()
        ms = d.get_monitors()
        mons = [ms.get_item(i) for i in range(ms.get_n_items())]
        s = window.get_surface() if window is not None else None
        mon = d.get_monitor_at_surface(s) if s is not None else None
        if WIN:
            import ctypes
            from ctypes import wintypes

            class Info(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
            u = ctypes.windll.user32
            u.MonitorFromWindow.restype = ctypes.c_void_p
            u.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
            u.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(Info)]
            h = window_handle(window) if s is not None else 0
            hm = u.MonitorFromWindow(wintypes.HWND(h or None), 2 if h else 1)        # the screen nearest the window; without a window, the main one
            info = Info(); info.cbSize = ctypes.sizeof(Info)
            if hm and u.GetMonitorInfoW(hm, ctypes.byref(info)):
                step = max(1, (mon or mons[0]).get_scale_factor())                    # Windows counts the screen's own dots, GTK whole steps of them
                wide, high = info.rcWork.right - info.rcWork.left, info.rcWork.bottom - info.rcWork.top
                if framed:
                    edge = u.GetSystemMetrics(33) + u.GetSystemMetrics(92)              # the edge one drags, and the padding Windows adds to it
                    wide, high = wide - 2 * edge, high - 2 * edge - u.GetSystemMetrics(4)   # ... and the title bar
                return wide // step, high // step
        g = (mon or min(mons, key=lambda m: m.get_geometry().height)).get_geometry()
        return g.width - 40, g.height - 90
    except Exception as e:
        print("room on the screen:", e)
        return None


def to_front(window):
    """Windows: put the window before the others, and back on the screen if it was down in the taskbar. Windows allows a
    program this only when the person has just asked for it; a second start of Mewsic passes that permission on."""
    if not WIN or window is None:
        return
    try:
        import ctypes
        u = ctypes.windll.user32
        h = window_handle(window)
        if h:
            h = ctypes.c_void_p(h)
            if u.IsIconic(h):
                u.ShowWindow(h, 9)                # SW_RESTORE
            u.SetForegroundWindow(h)
    except Exception as e:
        print("bringing the window to the front:", e)


def app_identity(app_id):
    """Windows: tell the taskbar that this process is Mewsic (its own button, its own pin), whatever program file runs it."""
    if WIN:
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(ctypes.c_wchar_p(app_id))
        except Exception:
            pass
