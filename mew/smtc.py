"""Windows' own media controls ("System Media Transport Controls"): what makes the keyboard's media keys, the panel beside
the volume and the lock screen able to see and control Mewsic. It is to Windows what MPRIS (mpris.py) is to a Linux desktop.

Windows offers this only as "WinRT" objects. They are used here directly, by the position of each function in an object's
table of functions, so nothing has to be added to Mewsic for it. Those positions are part of Windows' published interface
and never change. Every call is checked, and when anything is missing Mewsic simply runs without the controls."""
import ctypes, os, uuid
from ctypes import POINTER, byref, c_void_p, c_long, c_ulong, c_int, c_uint, c_uint32, c_ubyte, c_ushort, c_wchar_p, c_char_p
from gi.repository import GLib
from . import plat

E_NOINTERFACE = -2147467262        # 0x80004002
PLAY, PAUSE, STOP, NEXT, PREVIOUS = 0, 1, 2, 6, 7          # SystemMediaTransportControlsButton
CLOSED, STOPPED, PLAYING, PAUSED = 0, 2, 3, 4              # MediaPlaybackStatus
MUSIC = 1                                                   # MediaPlaybackType


class GUID(ctypes.Structure):
    _fields_ = [("a", c_ulong), ("b", c_ushort), ("c", c_ushort), ("d", c_ubyte * 8)]


def _guid(text):
    u = uuid.UUID(text)
    g = GUID(u.time_low, u.time_mid, u.time_hi_version)
    ctypes.memmove(g.d, u.bytes[8:], 8)
    return g


IID_UNKNOWN = _guid("00000000-0000-0000-C000-000000000046")
IID_AGILE = _guid("94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90")            # "may be called from any thread"
IID_INTEROP = _guid("DDB0472D-C911-4A1F-86D9-DC3D71A95F5A")          # ISystemMediaTransportControlsInterop
IID_CONTROLS = _guid("99FA3FF4-1742-42A6-902E-087D41F965EC")         # ISystemMediaTransportControls
IID_PRESSED = _guid("0557E996-7B23-5BAE-AA81-EA0D671143A4")          # the handler for its ButtonPressed event
IID_MUSIC = _guid("6BBF0C59-D0A0-4D26-92A0-F978E1D18E7B")            # IMusicDisplayProperties
IID_MUSIC2 = _guid("00368462-97D3-44B9-B00F-008AFCEFAF18")           # IMusicDisplayProperties2
IID_STREAMREF = _guid("857309DC-3FBF-4E7D-986F-EF3B1A07A964")        # IRandomAccessStreamReferenceStatics
IID_RASTREAM = _guid("905A0FE1-BC53-11DF-8C49-001E4FC686DA")         # IRandomAccessStream

# Positions in the tables of functions. The first six of every WinRT object are the same (three of IUnknown, three of IInspectable).
RELEASE, CLASS_NAME = 2, 4
INTEROP_GET_FOR_WINDOW = 6
C_GET_STATUS, C_PUT_STATUS, C_GET_UPDATER = 6, 7, 8
C_PUT_ENABLED, C_PUT_PLAY, C_PUT_STOP, C_PUT_PAUSE, C_PUT_PREVIOUS, C_PUT_NEXT = 11, 13, 15, 17, 25, 27
C_GET_NEXT = 26
C_ADD_PRESSED = 32
U_PUT_TYPE, U_PUT_THUMBNAIL, U_GET_MUSIC, U_CLEAR, U_UPDATE = 7, 11, 12, 16, 17
M_GET_TITLE, M_PUT_TITLE, M_PUT_ALBUM_ARTIST, M_GET_ARTIST, M_PUT_ARTIST = 6, 7, 9, 10, 11
M2_PUT_ALBUM, M2_PUT_TRACK_NUMBER = 7, 9
ARGS_GET_BUTTON = 6
STREAMREF_FROM_STREAM = 8


def _fn(obj, index, *argtypes):
    """Function number `index` of a COM object, ready to be called with the object first."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    return ctypes.WINFUNCTYPE(c_long, c_void_p, *argtypes)(table[index])


def _check(hr, what):
    if hr < 0:
        raise OSError(f"{what}: Windows says 0x{hr & 0xFFFFFFFF:08X}")


def _release(obj):
    if obj:
        ctypes.WINFUNCTYPE(c_ulong, c_void_p)(ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0][RELEASE])(obj)


def _query(obj, iid):
    """The same object seen through another of its interfaces, or None."""
    out = c_void_p()
    hr = _fn(obj, 0, POINTER(GUID), POINTER(c_void_p))(obj, byref(iid), byref(out))
    return out.value if hr >= 0 and out.value else None


def clean(text, limit=400):
    """Text as Windows takes it: no half characters, no zero characters, not endless."""
    s = "".join("\ufffd" if 0xD800 <= ord(ch) <= 0xDFFF else ch for ch in str(text or "").replace("\0", ""))
    return s[:limit]


class _Api:
    """The handful of plain Windows functions all of this stands on."""
    def __init__(self):
        cb = self.cb = ctypes.WinDLL("combase")
        cb.RoInitialize.restype = c_long; cb.RoInitialize.argtypes = [c_int]
        cb.RoGetActivationFactory.restype = c_long; cb.RoGetActivationFactory.argtypes = [c_void_p, POINTER(GUID), POINTER(c_void_p)]
        cb.WindowsCreateString.restype = c_long; cb.WindowsCreateString.argtypes = [c_wchar_p, c_uint32, POINTER(c_void_p)]
        cb.WindowsDeleteString.restype = c_long; cb.WindowsDeleteString.argtypes = [c_void_p]
        cb.WindowsGetStringRawBuffer.restype = c_void_p; cb.WindowsGetStringRawBuffer.argtypes = [c_void_p, POINTER(c_uint32)]
        cb.RoInitialize(0)               # this thread already works with COM (GTK sees to that); asking again does no harm

    def string(self, text):
        """A Windows string (HSTRING) for a text. To be given back with free()."""
        text = clean(text, 100000)
        h = c_void_p()
        if text:
            _check(self.cb.WindowsCreateString(text, len(text.encode("utf-16-le")) // 2, byref(h)), "text")
        return h

    def free(self, h):
        if h:
            self.cb.WindowsDeleteString(h)

    def text(self, h):
        """The text of a Windows string that a function handed out; the string is given back."""
        try:
            n = c_uint32()
            p = self.cb.WindowsGetStringRawBuffer(h, byref(n)) if h else None
            return ctypes.wstring_at(p, n.value) if p else ""
        finally:
            self.free(h)

    def factory(self, name, iid):
        h = self.string(name)
        try:
            out = c_void_p()
            _check(self.cb.RoGetActivationFactory(h, byref(iid), byref(out)), name)
            return out.value
        finally:
            self.free(h)

    def class_name(self, obj):
        h = c_void_p()
        _check(_fn(obj, CLASS_NAME, POINTER(c_void_p))(obj, byref(h)), "class name")
        return self.text(h)


class _Handler:
    """A COM object Windows calls when a media button is pressed. It lives as long as Mewsic runs."""
    def __init__(self, on_button):
        self.on_button = on_button
        self.calls = 0
        qi = ctypes.WINFUNCTYPE(c_long, c_void_p, POINTER(GUID), POINTER(c_void_p))(self._query)
        ref = ctypes.WINFUNCTYPE(c_ulong, c_void_p)(lambda _this: 2)
        inv = ctypes.WINFUNCTYPE(c_long, c_void_p, c_void_p, c_void_p)(self._invoke)
        self._keep = (qi, ref, inv)
        self._table = (c_void_p * 4)(*(ctypes.cast(f, c_void_p).value for f in (qi, ref, ref, inv)))
        self._object = (c_void_p * 1)(ctypes.addressof(self._table))
        self.ptr = ctypes.addressof(self._object)
        self._mine = [bytes(g) for g in (IID_UNKNOWN, IID_AGILE, IID_PRESSED)]

    def _query(self, _this, iid, out):
        try:
            if out and iid and bytes(iid.contents) in self._mine:
                out[0] = self.ptr
                return 0
            if out:
                out[0] = None
        except Exception:
            pass
        return E_NOINTERFACE

    def _invoke(self, _this, _sender, args):
        """Windows calls this on a thread of its own: only note the button and hand it to the window's thread."""
        try:
            self.calls += 1
            b = c_int(-1)
            if args and _fn(args, ARGS_GET_BUTTON, POINTER(c_int))(args, byref(b)) >= 0:
                GLib.idle_add(self.on_button, b.value)
        except Exception as e:
            print("media controls:", e)
        return 0


class Smtc:
    def __init__(self, app):
        self.app, self.core = app, app.core
        self.api = _Api()
        self.ctl = self.updater = self.music = self.music2 = None
        self.refs = None
        self.handler = _Handler(self._button)
        self.shown = None                # what the controls show now: (queue id, title, artist, album, cover file)
        self._asked = None               # the album whose cover's small copy was asked for
        self.status = None
        self.error = ""
        self._tries = 0
        if self._connect():
            GLib.idle_add(self._first)           # a song may be there already: the one Mewsic was closed with
        else:
            GLib.timeout_add(400, self._later)

    # ------------------------------------------------------------------ setting up
    def _first(self):
        self.changed()
        return False

    def _later(self):
        self._tries += 1
        if self._connect():
            self.changed()
            return False
        return self._tries < 40 and not self.error

    def _connect(self):
        """Ask Windows for the controls that belong to Mewsic's window. False: the window is not there yet (or it will never work: self.error)."""
        if self.ctl or self.error:
            return bool(self.ctl)
        # (the big window, also while it is hidden behind the compact player: it is there from start to end)
        hwnd = plat.window_handle(self.app.win, hidden=True)
        if not hwnd:
            return False
        interop = None
        try:
            interop = self.api.factory("Windows.Media.SystemMediaTransportControls", IID_INTEROP)
            out = c_void_p()
            _check(_fn(interop, INTEROP_GET_FOR_WINDOW, c_void_p, POINTER(GUID), POINTER(c_void_p))(interop, hwnd, byref(IID_CONTROLS), byref(out)), "controls for the window")
            ctl = out.value
            name = self.api.class_name(ctl)
            if name != "Windows.Media.SystemMediaTransportControls":
                raise OSError(f"unexpected object {name!r}")
            up = c_void_p()
            _check(_fn(ctl, C_GET_UPDATER, POINTER(c_void_p))(ctl, byref(up)), "display")
            self._music_fields(up.value)
            for index in (C_PUT_ENABLED, C_PUT_PLAY, C_PUT_PAUSE, C_PUT_STOP, C_PUT_NEXT, C_PUT_PREVIOUS):
                _check(_fn(ctl, index, c_ubyte)(ctl, 1), "enabling a button")
            token = ctypes.c_int64()
            _check(_fn(ctl, C_ADD_PRESSED, c_void_p, POINTER(ctypes.c_int64))(ctl, self.handler.ptr, byref(token)), "listening for buttons")
            self.ctl, self.updater = ctl, up.value
            try:
                self.refs = self.api.factory("Windows.Storage.Streams.RandomAccessStreamReference", IID_STREAMREF)
            except OSError as e:
                print("media controls: no cover pictures:", e)
            return True
        except Exception as e:
            self.error = str(e)
            print("Windows media controls unavailable:", e)
            return False
        finally:
            _release(interop)

    def _music_fields(self, up):
        """Say that what is shown is music, and get the fields music has (title, artist, album). Windows hands them out only
        while the kind is "music", and wiping the display sets the kind back: so this is done before every filling in."""
        _check(_fn(up, U_PUT_TYPE, c_int)(up, MUSIC), "kind")
        mu = c_void_p()
        _check(_fn(up, U_GET_MUSIC, POINTER(c_void_p))(up, byref(mu)), "music fields")
        music, music2 = _query(mu.value, IID_MUSIC), _query(mu.value, IID_MUSIC2)
        _release(mu.value)
        if not music:
            _release(music2)
            raise OSError("no music fields")
        _release(self.music); _release(self.music2)
        self.music, self.music2 = music, music2

    # ------------------------------------------------------------------ Windows -> Mewsic
    def _button(self, button):
        c = self.core
        try:
            if button == PLAY:
                if c.player.state != "playing":
                    c.toggle()
            elif button == PAUSE:
                if c.player.state == "playing":
                    c.player.pause()
            elif button == STOP:
                c.stop()
            elif button == NEXT:
                c.next()
            elif button == PREVIOUS:
                c.prev()
        except Exception as e:
            print("media controls:", e)
        return False

    # ------------------------------------------------------------------ Mewsic -> Windows
    def _cover(self, t):
        a = self.app.album_row(t.get("album_id"))
        if not a:
            return ""
        thumb = os.path.join(self.app.art.dir, f"a{a['id']}_{a.get('art_ver') or 0}.jpg")
        if os.path.exists(thumb):
            return thumb
        # The small copy of this cover is not made yet (they are made as covers come into view). Ask for it once, and
        # hand it to Windows when it is there.
        key = (a["id"], a.get("art_ver") or 0)
        if a.get("art_src") and key != self._asked:
            self._asked = key
            try:
                self.app.art.request_album(a, lambda *_: GLib.idle_add(self._first))
            except Exception as e:
                print("media controls: cover:", e)
        return ""

    def _put_text(self, obj, index, text):
        h = self.api.string(text)
        try:
            _check(_fn(obj, index, c_void_p)(obj, h), "text")
        finally:
            self.api.free(h)

    def _picture(self, path):
        """Hand Windows the cover as a picture held in memory, so that the file itself stays free to be replaced."""
        if not self.refs:
            return
        stream = ras = ref = None
        try:
            if path:
                with open(path, "rb") as f:
                    data = f.read(8_000_000)
                make = ctypes.WinDLL("shlwapi").SHCreateMemStream
                make.restype = c_void_p; make.argtypes = [c_char_p, c_uint]
                stream = make(data, len(data))
                over = ctypes.WinDLL("shcore").CreateRandomAccessStreamOverStream
                over.restype = c_long; over.argtypes = [c_void_p, c_int, POINTER(GUID), POINTER(c_void_p)]
                out = c_void_p()
                if stream:
                    _check(over(stream, 0, byref(IID_RASTREAM), byref(out)), "picture")
                    ras = out.value
                    out = c_void_p()
                    _check(_fn(self.refs, STREAMREF_FROM_STREAM, c_void_p, POINTER(c_void_p))(self.refs, ras, byref(out)), "picture")
                    ref = out.value
            _check(_fn(self.updater, U_PUT_THUMBNAIL, c_void_p)(self.updater, ref), "picture")
        except Exception as e:
            print("media controls: cover:", e)
        finally:
            _release(ref); _release(ras); _release(stream)

    def changed(self):
        """State or track changed: show it in Windows' controls."""
        if not self.ctl:
            return
        try:
            it = self.core.current()
            # With a song at hand that is not playing (paused, just restored at the start, or the queue's last one after its end),
            # Windows is told "paused": then it keeps the controls there, and the play key starts the song.
            st = (PLAYING if self.core.player.state == "playing" else PAUSED) if it else CLOSED
            if st != self.status:
                _check(_fn(self.ctl, C_PUT_STATUS, c_int)(self.ctl, st), "state")
                self.status = st
            if not it:
                if self.shown is not None:
                    _check(_fn(self.updater, U_CLEAR)(self.updater), "clearing")
                    _check(_fn(self.updater, U_UPDATE)(self.updater), "showing")
                    self.shown = None
                return
            t = it["t"]
            now = (it.get("qid"), t.get("title") or os.path.basename(t.get("path") or ""), t.get("artist") or "", t.get("album") or "", self._cover(t))
            if now == self.shown:
                return
            up = self.updater
            self._music_fields(up)
            self._put_text(self.music, M_PUT_TITLE, now[1])
            self._put_text(self.music, M_PUT_ARTIST, now[2])
            self._put_text(self.music, M_PUT_ALBUM_ARTIST, t.get("albumartist") or now[2])
            if self.music2:
                self._put_text(self.music2, M2_PUT_ALBUM, now[3])
                _fn(self.music2, M2_PUT_TRACK_NUMBER, c_uint32)(self.music2, max(0, min(int(t.get("trackno") or 0), 99999)))
            if self.shown is None or now[4] != self.shown[4]:
                self._picture(now[4])
            _check(_fn(up, U_UPDATE)(up), "showing")
            self.shown = now
        except Exception as e:
            print("media controls:", e)

    # ------------------------------------------------------------------ for the tests
    def read_back(self):
        """What Windows itself now holds, read through the same tables (the tests compare it with what was set)."""
        st = c_int(-1); nxt = c_ubyte(9)
        _check(_fn(self.ctl, C_GET_STATUS, POINTER(c_int))(self.ctl, byref(st)), "state")
        _check(_fn(self.ctl, C_GET_NEXT, POINTER(c_ubyte))(self.ctl, byref(nxt)), "next")
        title = c_void_p(); artist = c_void_p()
        _check(_fn(self.music, M_GET_TITLE, POINTER(c_void_p))(self.music, byref(title)), "title")
        _check(_fn(self.music, M_GET_ARTIST, POINTER(c_void_p))(self.music, byref(artist)), "artist")
        return {"status": st.value, "next": nxt.value, "title": self.api.text(title), "artist": self.api.text(artist),
                "updater": self.api.class_name(self.updater), "presses": self.handler.calls}
