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
        if os.path.exists(path) and os.path.getsize(path) > 2_000_000:
            os.replace(path, path + ".old")
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
        os.dup2(fd, 1); os.dup2(fd, 2)
        sys.stdout = os.fdopen(1, "w", buffering=1); sys.stderr = os.fdopen(2, "w", buffering=1)
        import time
        print(f"\n--- Mewsic started {time.strftime('%Y-%m-%d %I:%M %p')} ---")
        import faulthandler
        faulthandler.enable(2)          # should Mewsic ever go down hard, the log says where it was
    except Exception:
        pass


USAGE = """Mewsic, a music player.

  mewsic-player                     open it
  mewsic-player song.flac folder/   open it and play these files, folders or playlist files
  mewsic-player --check             say whether everything it needs is there (put this into a problem report)
  mewsic-player --version           say which version this is
"""


def check():
    """What Mewsic needs from the system, one line each. The exit code is 0 when it can run."""
    import platform, shutil, ctypes
    from mew import config
    print(f"Mewsic {config.VERSION}  |  Python {platform.python_version()}  |  {platform.freedesktop_os_release().get('PRETTY_NAME', '') if hasattr(platform, 'freedesktop_os_release') else ''}")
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
        import cairo
        Gst.init(None)
        say(True, Gst.version_string())
        from mew import player
        for e in ("playbin3", "flacdec", "spectrum", "volume", "audioconvert"):
            if not Gst.ElementFactory.find(e):
                say(False, f"GStreamer's {e}")
        say(bool(Gst.ElementFactory.find("pulsesink")), "sound output through PipeWire or PulseAudio", False)
        for ext in (".mp3", ".m4a", ".aac", ".ape", ".aiff", ".wma"):
            lack = player.lacking({"track": {"path": "x" + ext}})
            say(not lack, f"{ext[1:].upper()} files" + (f": package {player._READERS[ext][1]}" if lack else ""), False)
    except Exception as e:
        say(False, f"GTK 4 and GStreamer for Python: {type(e).__name__}: {e}")
    say(bool(shutil.which("ffmpeg")), "ffmpeg (measures loudness)", False)
    try:
        from mew import milkdrop
        ctypes.CDLL(os.path.join(milkdrop.LIBDIR, milkdrop.LIB))
        say(os.path.isdir(milkdrop.PRESET_ROOT), "MilkDrop engine and presets", False)
    except Exception as e:
        say(False, f"MilkDrop: {e}", False)
    return 0 if good else 1


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] in ("--version", "-v", "--help", "-h", "--check"):
        if sys.argv[1] == "--check":
            sys.exit(check())
        from mew import config
        print(f"Mewsic {config.VERSION}" if sys.argv[1] in ("--version", "-v") else USAGE, end="\n" if "v" in sys.argv[1] else "")
        sys.exit(0)
    _log_to_file()
    from mew import config
    from gi.repository import GLib
    GLib.set_prgname(config.APP_ID); GLib.set_application_name("Mewsic")     # before GTK: taskbars, sound mixers and screen readers go by these
    from mew.app import main
    sys.exit(main())
