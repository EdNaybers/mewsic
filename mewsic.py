#!/usr/bin/python3
"""Mewsic: a music player. Start it from the app launcher, or run this file.

Copyright (c) 2026 Ed Naybers. PolyForm Noncommercial License 1.0.0: see LICENSE."""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _log_to_file():
    """When not started from a terminal, keep messages in mewsic.log among its data (kept under 2 MB) so problems can be looked up."""
    try:
        if sys.stderr is not None and sys.stderr.isatty():
            return
    except Exception:
        pass
    try:
        from mew import config
        path = config.data_path("mewsic.log")
        try:
            if os.path.exists(path) and os.path.getsize(path) > 2_000_000:
                os.replace(path, path + ".old")
        except OSError:
            pass                    # held by a Mewsic that is running: it goes on being written to
        if os.name == "nt":
            # A window program on Windows has no output at all. Its own messages and those of GTK and GStreamer (which write through
            # the C library, not through Python) are both pointed at the log.
            import ctypes
            crt = ctypes.CDLL("ucrtbase")
            crt.__acrt_iob_func.restype = ctypes.c_void_p; crt.__acrt_iob_func.argtypes = [ctypes.c_uint]
            crt._wfreopen.restype = ctypes.c_void_p; crt._wfreopen.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p]
            crt._fileno.argtypes = [ctypes.c_void_p]; crt.setvbuf.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_size_t]
            fds = []
            for n in (1, 2):
                f = crt.__acrt_iob_func(n)
                if not crt._wfreopen(path, "a", f):
                    return
                crt.setvbuf(f, None, 4, 0)            # _IONBF: every message reaches the file at once
                fds.append(crt._fileno(f))
            try:                                      # the helper programs Mewsic starts write their messages there as well
                import msvcrt
                k = ctypes.windll.kernel32
                k.SetStdHandle.argtypes = [ctypes.c_uint32, ctypes.c_void_p]
                k.SetStdHandle(0xFFFFFFF5, msvcrt.get_osfhandle(fds[0])); k.SetStdHandle(0xFFFFFFF4, msvcrt.get_osfhandle(fds[1]))
            except Exception:
                pass
            sys.stdout = os.fdopen(fds[0], "w", buffering=1, encoding="utf-8", errors="replace", newline="\n", closefd=False)
            sys.stderr = os.fdopen(fds[1], "w", buffering=1, encoding="utf-8", errors="replace", newline="\n", closefd=False)
        else:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
            os.dup2(fd, 1); os.dup2(fd, 2)
            sys.stdout = os.fdopen(1, "w", buffering=1); sys.stderr = os.fdopen(2, "w", buffering=1)
        import time
        print(f"\n--- Mewsic started {time.strftime('%Y-%m-%d %I:%M %p')} ---")
        import faulthandler
        faulthandler.enable(sys.stderr)          # should Mewsic ever go down hard, the log says where it was
    except Exception:
        pass


def _name(text):
    """What a list of running programs shows for this one: 'mewsic', not 'python3' (Linux; Windows shows Mewsic.exe). The kernel
    keeps 15 letters. The command line stays as it is: the installer finds a running Mewsic by that."""
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL(None).prctl(15, text.encode()[:15], 0, 0, 0)          # PR_SET_NAME
        except Exception:
            pass


def _could_not_start():
    """Windows: a window program that fails before it has a window would simply not appear. Say so, and where the details are."""
    import traceback
    text = traceback.format_exc()
    try:
        print(text, file=sys.stderr, flush=True)             # into mewsic.log
    except Exception:
        pass
    if os.environ.get("MEWSIC_QUIET_FAILURE"):               # tests: no window that waits for a click
        return 1
    try:
        import ctypes
        from mew import config
        last = text.strip().splitlines()[-1][:300]
        ctypes.windll.user32.MessageBoxW(None, f"Mewsic could not start.\n\n{last}\n\nThe whole message is in:\n{config.data_path('mewsic.log')}\n\n"
                                         "Installing Mewsic again repairs most of this. If it does not, please report it:\n"
                                         "https://github.com/EdNaybers/mewsic/issues", "Mewsic", 0x10)
    except Exception:
        pass
    return 1


USAGE = """Mewsic, a music player.

  mewsic-player                     open it
  mewsic-player song.flac folder/   open it and play these files, folders or playlist files
  mewsic-player --check             say whether everything it needs is there (put this into a problem report)
  mewsic-player --version           say which version this is
"""


def check():
    """What Mewsic needs from the system, one line each. The exit code is 0 when it can run."""
    import platform, shutil, ctypes
    from mew import config, pin
    pinned = pin.load()         # (before GTK, as at a real start)
    try:
        system = platform.freedesktop_os_release().get("PRETTY_NAME", "")
    except (OSError, AttributeError):
        system = platform.platform()
    print(f"Mewsic {config.VERSION}  |  Python {platform.python_version()}  |  {system}")
    good = True
    def say(ok, what, needed=True):
        nonlocal good
        good = good and (ok or not needed)
        print(("ok       " if ok else "MISSING  " if needed else "absent   ") + what)
    try:
        import gi
        gi.require_version("Gtk", "4.0"); gi.require_version("Gst", "1.0"); gi.require_version("GstController", "1.0")
        from gi.repository import Gtk, Gst
        v = (Gtk.get_major_version(), Gtk.get_minor_version(), Gtk.get_micro_version())
        say(v >= (4, 12), "GTK " + ".".join(map(str, v)) + ("" if v >= (4, 12) else ", but 4.12 or newer is needed"))
        import cairo                # noqa: F401  (nothing here uses it: this asks whether it is installed. Mewsic draws with it.)
        Gst.init(None)
        say(True, Gst.version_string())
        from mew import player
        for e in ("playbin3", "flacdec", "spectrum", "volume", "audioconvert"):
            if not Gst.ElementFactory.find(e):
                say(False, f"GStreamer's {e}")
        if os.name == "nt":
            say(bool(player.win_sink()), "sound output through Windows' sound system" + (f" ({player.win_sink()})" if player.win_sink() else ""))
        else:
            say(bool(Gst.ElementFactory.find("pulsesink")), "sound output through PipeWire or PulseAudio", False)
        for ext in (".mp3", ".m4a", ".aac", ".ape", ".aiff", ".wma") + ((".ogg", ".opus", ".wav", ".wv", ".dsf", ".mka") if os.name == "nt" else ()):
            lack = player.lacking({"track": {"path": "x" + ext}})
            say(not lack, f"{ext[1:].upper()} files" + (f": package {player._READERS[ext][1]}" if lack and os.name != "nt" else ""), os.name == "nt")
    except Exception as e:
        say(False, f"GTK 4 and GStreamer for Python: {type(e).__name__}: {e}")
    say(bool(shutil.which("ffmpeg")), "ffmpeg (measures loudness)", False)
    try:
        from mew import milkdrop
        ctypes.CDLL(os.path.join(milkdrop.LIBDIR, milkdrop.LIB))
        say(milkdrop.have_presets(), "MilkDrop engine and presets", False)
    except Exception as e:
        say(False, f"MilkDrop: {e}", False)
    if os.environ.get("WAYLAND_DISPLAY") and os.name != "nt":
        say(pinned, "gtk4-layer-shell (pins the compact player to the screen on Wayland desktops)" + ("" if pinned else f": {pin.why}"), False)
    return 0 if good else 1


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in ("--version", "-v", "--help", "-h", "--check"):
        if os.name == "nt" and sys.stdout is None:
            # Mewsic.exe is a window program and has no output of its own. Asked from a terminal, it has joined that terminal
            # (the launcher did), and the answer is written there. Without a terminal there is nowhere to answer.
            try:
                sys.stdout = sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
                print()
            except OSError:
                # No terminal either (started by an installer, a scheduled task, another program without one). --version and
                # --help have nobody to tell. --check is still made: what it finds goes into check.txt among Mewsic's data,
                # and its result is the exit code. (Before, it ended here with "all is well" and had checked nothing.)
                if sys.argv[1] != "--check":
                    sys.exit(0)
                try:
                    from mew import config
                    sys.stdout = sys.stderr = open(config.data_path("check.txt"), "w", encoding="utf-8", errors="replace")
                except Exception:
                    sys.stdout = sys.stderr = open(os.devnull, "w")
        if sys.argv[1] == "--check":
            sys.exit(check())
        from mew import config
        print(f"Mewsic {config.VERSION}" if sys.argv[1] in ("--version", "-v") else USAGE, end="\n" if "v" in sys.argv[1] else "")
        sys.exit(0)
    if os.name == "nt":
        # Mewsic.exe told the Python inside it where its own files are. Programs Mewsic starts later (a browser for a link, an
        # editor for a text) must not inherit that: with it, another program written in Python would look for its files here.
        for name in [k for k in os.environ if k.upper().startswith("PYTHON")]:
            os.environ.pop(name, None)
    if "--after" in sys.argv[1:-1]:          # started by a Mewsic that is closing (after a restore): wait until it has gone
        i = sys.argv.index("--after")
        from mew import plat
        try:
            plat.wait_gone(int(sys.argv[i + 1]))
        except ValueError:
            pass
        del sys.argv[i:i + 2]
    if os.name == "nt":
        # One Mewsic at a time. If one is running, it gets what this start was asked to open, and this start is over.
        from mew import onlyone
        how = onlyone.start([a if "://" in a else os.path.abspath(a) for a in sys.argv[1:] if not a.startswith("--")])
        if how == "handed":
            sys.exit(0)
        if how in ("stuck", "closing", "taken"):
            _log_to_file()
            print({"stuck": "Another Mewsic is running and did not answer, so this start ends here.",
                   "closing": "A Mewsic that was closing has not gone after 45 seconds, so this start ends here.",
                   "taken": "Another Mewsic has the data folder open and cannot be reached, so this start ends here."}[how], flush=True)
            if not os.environ.get("MEWSIC_QUIET_FAILURE"):
                try:
                    import ctypes
                    ctypes.windll.user32.MessageBoxW(None, ("Mewsic was closing when it was started again, and it has still not finished.\n\nEnd it in Task Manager "
                                                            "(Ctrl+Shift+Esc), then start Mewsic again." if how == "closing" else
                                                            "Mewsic is running already, but it is not answering.\n\nIf its window does not react either, end it in Task Manager "
                                                            "(Ctrl+Shift+Esc), then start Mewsic again."), "Mewsic", 0x30)
                except Exception:
                    pass
            sys.exit(1)
    _name("mewsic")
    from mew import pin
    pin.load()                  # Wayland: what lets the compact player be pinned to the screen has to be in before GTK is (see pin.py)
    _log_to_file()
    try:
        from mew import config
        from gi.repository import GLib
        GLib.set_prgname(config.APP_ID); GLib.set_application_name("Mewsic")     # before GTK: taskbars, sound mixers and screen readers go by these
        from mew.app import main
        rc = main()
    except Exception:
        if os.name != "nt":
            raise
        rc = _could_not_start()
    sys.exit(rc)
