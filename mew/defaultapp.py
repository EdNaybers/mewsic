"""Which app opens music files when they are double-clicked in the file manager, and changing that. Only on request: see Settings."""
from gi.repository import Gio
from . import config

TYPES = ["audio/flac", "audio/x-flac", "audio/mpeg", "audio/mp3", "audio/x-mp3", "audio/ogg", "audio/x-vorbis+ogg", "audio/x-opus+ogg", "audio/opus", "audio/mp4", "audio/x-m4a",
         "audio/aac", "audio/wav", "audio/x-wav", "audio/vnd.wave", "audio/aiff", "audio/x-aiff", "audio/x-wavpack", "audio/x-ape", "audio/x-ms-wma", "audio/x-dsf", "audio/x-matroska",
         "audio/x-mpegurl", "audio/mpegurl", "application/vnd.apple.mpegurl", "audio/x-scpls", "application/xspf+xml"]
MAIN = "audio/flac"
DESKTOP = config.APP_ID + ".desktop"


def _get(kind):
    try:
        return Gio.AppInfo.get_default_for_type(kind, False)
    except Exception:
        return None


def current(kind=MAIN):
    """(desktop file id, name) of the app that opens this kind of file, or ('', '')."""
    a = _get(kind)
    return (a.get_id() or "", a.get_name() or "") if a else ("", "")


def _app(entry):
    """The app with this launcher entry, or None."""
    try:
        return Gio.DesktopAppInfo.new(entry) if entry else None
    except TypeError:                   # that is how PyGObject says 'no such entry'
        return None
    except AttributeError:              # Windows has no launcher entries: there the installer puts Mewsic into 'Open with', and Windows keeps the choice to the user
        return None


def installed():
    """Is there a launcher entry of Mewsic's own the system could open files with?"""
    return _app(DESKTOP) is not None


def is_mewsic():
    return current()[0] == DESKTOP


def earlier(settings):
    """{kind: desktop file id} of what opened music files before Mewsic did: noted by take(), or by the installer when the system made
    Mewsic its pick without anyone choosing (it does that when no app was ever chosen for a kind of file)."""
    before = dict(settings.get("open_before") or {})
    if not before.get(MAIN):
        try:
            with open(config.data_path("opened-before.txt"), encoding="utf-8") as f:
                old = _app(f.read().strip())
            can = set(old.get_supported_types() or ()) if old is not None else ()
            for k in TYPES:
                if k in can or k == MAIN:
                    before.setdefault(k, old.get_id())
        except Exception:
            pass
    return before


def take(settings):
    """Make Mewsic the app that opens music files. What opened each kind before is kept, for give_back(). Returns an error text or ''."""
    me = _app(DESKTOP)
    if me is None:
        return "Mewsic's launcher entry was not found. Run the installer again."
    before = dict(settings.get("open_before") or {})
    try:
        for k in TYPES:
            was = current(k)[0]
            if was and was != DESKTOP:
                before[k] = was
            me.set_as_default_for_type(k)
    except Exception as e:
        return str(e)
    settings.set("open_before", before)
    return "" if is_mewsic() else f"The system still opens them with {current()[1] or 'something else'}. Your desktop's own settings (Default Applications) decide here."


def give_back(settings):
    """Undo take(): each kind of file goes back to the app that opened it before."""
    before = earlier(settings)
    try:
        me = _app(DESKTOP)
        for k in TYPES:
            old = _app(before.get(k))
            if old is not None:
                old.set_as_default_for_type(k)
            elif me is not None and current(k)[0] == DESKTOP:
                Gio.AppInfo.reset_type_associations(k)
    except Exception as e:
        return str(e)
    settings.set("open_before", {})
    return ""
