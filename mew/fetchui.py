"""Finding cover art and artist pictures online: a picker with candidates, and a bulk run for albums that have no cover."""
import os, hashlib, threading, urllib.error
import gi
gi.require_version("Gtk", "4.0")
from gi.repository import Gtk, Gdk, GLib, GdkPixbuf
from . import config, online, plat, uiscale
from .art import pixbuf_from_bytes
from .widgets import named, label, button, Cover, clear


def picture_kind(data):
    """'.jpg', '.png' or '.webp' for bytes that are one of those, else None."""
    if data[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return None


def _readable(data):
    """(width, height) if the bytes really are a whole picture that opens, else None."""
    try:                        # Pillow first, where it is installed: it refuses a picture that was cut off, and opens WebP everywhere
        import io
        from PIL import Image, UnidentifiedImageError
    except Exception:
        Image = None
    if Image is not None:
        try:
            im = Image.open(io.BytesIO(data)); im.load()
            return im.size
        except UnidentifiedImageError:
            pass                # a kind Pillow does not know: GdkPixbuf may
        except Exception:
            return None         # damaged or cut off
    try:
        pb = pixbuf_from_bytes(data)
        if pb is not None:
            return pb.get_width(), pb.get_height()
    except Exception:
        pass
    return None


def _save_image(data, base, tidy=True):
    """Keep a picture exactly as it came. base: where to put it, without the ending. Returns the file written, or None when the
    bytes are not a readable picture.
    A JPEG, PNG or WebP is written byte for byte, so nothing is lost and the file is what was downloaded or chosen. Anything
    else (rare) is stored as a PNG, which loses nothing either. tidy: remove an earlier picture of another kind at the same place."""
    size = _readable(data)
    if not size or min(size) < 64:
        return None
    ext = picture_kind(data)
    payload = data
    if ext is None:
        pb = pixbuf_from_bytes(data)
        ok, buf = pb.save_to_bufferv("png", [], [])
        if not ok:
            return None
        payload, ext = bytes(buf), ".png"
    path = base + ext
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        f.write(payload)
    plat.replace(tmp, path)
    if tidy:
        for other in (".jpg", ".png", ".webp"):
            if other != ext:
                try:
                    os.unlink(base + other)
                except OSError:
                    pass
    return path


def has_named_cover(folder):
    """True when the album folder already holds a picture under one of the usual cover names, in any of the usual kinds (WebP included)."""
    from .scanner import ART_NAMES
    try:
        low = {n.lower() for n in os.listdir(folder)}
    except OSError:
        return True             # cannot tell: leave the folder alone
    return any(base + ext in low for base in ART_NAMES for ext in (".jpg", ".jpeg", ".png", ".webp"))


def store_album_art(app, album, data):
    path = _save_image(data, config.data_path("art", f"album_{album['id']}"))
    if not path:
        return False
    app.core.db.set_album_art(album["id"], "fetched", path)
    if app.core.settings.get("art_save_to_folder") and album.get("dir") and os.path.isdir(album["dir"]):
        if not has_named_cover(album["dir"]):
            try:
                _save_image(data, os.path.join(album["dir"], "cover"), tidy=False)      # nothing in a music folder is ever removed
            except Exception as e:
                print("cover in the album folder:", e)
    return True


def store_artist_art(app, name, data):
    path = _save_image(data, config.data_path("art", "artist_" + hashlib.md5(name.encode("utf-8", "replace")).hexdigest()[:16]))
    if not path:
        return False
    app.core.db.set_artist_art(name, path)
    return True


class ArtPicker(Gtk.Window):
    """Shows what the online sources offer for one album or artist. Nothing is saved until a picture is clicked."""
    def __init__(self, app, album=None, artist=None):
        what = f"{album['title']} by {album['artist']}" if album else artist
        wide, high = uiscale.fit(760, 560, app.win)
        super().__init__(transient_for=app.win, modal=True, title="Find a picture", default_width=wide, default_height=high)
        self.add_css_class("mew-dialog")
        self.app, self.album, self.artist = app, album, artist
        self.closed = False
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        for m in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{m}")(18)
        box.append(label(("Cover for " if album else "Picture of ") + what, css="h2", wrap=True))
        self.status = label("Searching...", css="dim", wrap=True); box.append(self.status)
        self.flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=6, homogeneous=True, row_spacing=8, column_spacing=8, valign=Gtk.Align.START)
        box.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, vexpand=True, child=self.flow))
        row = Gtk.Box(spacing=8)
        row.append(button("folder", "Use a picture file...", tip="Pick an image from your computer instead", cb=self._pick_file))
        if album and album.get("art_src") == "fetched":
            row.append(button("trash", "Remove fetched cover", tip="Go back to the cover found in the album's folder or files, if there is one", cb=self._remove))
        sp = Gtk.Box(hexpand=True); row.append(sp)
        row.append(button(text="Close", cb=self.close))
        box.append(row)
        self.set_child(box)
        self.connect("close-request", lambda *_: setattr(self, "closed", True))
        k = Gtk.EventControllerKey(); k.connect("key-pressed", lambda _c, kv, *_: kv == Gdk.KEY_Escape and (self.close() or True)); self.add_controller(k)
        self.present()
        threading.Thread(target=self._search, daemon=True).start()

    def _search(self):
        errs = []
        try:
            if self.album:
                c = online.search_album_art(self.album["artist"], self.album["title"], on_error=lambda n, e: errs.append(f"{n}: {e}"))
                if not c:
                    tr = self.app.core.db.album_tracks(self.album["id"])
                    if tr:
                        c = online.search_track_art(tr[0].get("artist") or self.album["artist"], tr[0].get("title") or "", on_error=lambda n, e: errs.append(f"{n}: {e}"))
            else:
                c = online.search_artist_art(self.artist, on_error=lambda n, e: errs.append(f"{n}: {e}"))
        except Exception as e:
            c, errs = [], errs + [str(e)]
        if c:
            GLib.idle_add(self._say, f"{len(c)} match{'es' if len(c) != 1 else ''} by name. Looking which of them have a picture...")
        n = 0
        for cand in c[:18]:
            if self.closed:
                return
            try:
                pb = pixbuf_from_bytes(online.http(cand["thumb"], timeout=12))
            except urllib.error.HTTPError as e:           # 404: known, but nobody has added its picture yet
                if e.code != 404:
                    errs.append(f"{cand['source']}: {e}")
                continue
            except Exception as e:
                errs.append(f"{cand['source']}: {e}")
                continue
            if pb is not None:
                n += 1
                GLib.idle_add(self._add, cand, pb)
        GLib.idle_add(self._found, n, len(c), errs)

    def _say(self, text):
        if not self.closed:
            self.status.set_label(text)
        return False

    def _found(self, n, names, errs):
        gone = ", ".join(sorted({e.split(":")[0] for e in errs}))
        if n:
            return self._say(f"{n} picture{'s' if n != 1 else ''}, best match first. Click one to use it." + (f" (Not everything could be reached: {gone}.)" if gone else ""))
        if gone:
            return self._say(f"Nothing found, because this could not be reached: {gone}. Check the internet connection, or use a picture file.")
        return self._say(("The archive knows this name but has no picture for it yet." if names else "Nothing found.") + " Try 'Use a picture file' instead.")

    def _add(self, cand, pb):
        if self.closed or pb is None:
            return False
        b = named(Gtk.Button(), f"{cand['title']} by {cand['artist']}, from {cand['source']}, {int(cand['score'] * 100)} percent match"); b.add_css_class("flat")
        b.set_tooltip_text(f"{cand['title']}\n{cand['artist']}\nFrom {cand['source']}, name match {int(cand['score'] * 100)}%\nClick to use this picture")
        v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        c = Cover(150, area=None); c.set_texture(Gdk.Texture.new_for_pixbuf(pb)); v.append(c)
        v.append(label(cand["title"], css="title", xalign=0.5, width_chars=16)); v.append(label(f"{cand['source']} · {int(cand['score'] * 100)}%", css=("dim", "small"), xalign=0.5, width_chars=18))
        b.set_child(v); b.connect("clicked", lambda *_: self._use(cand))
        self.flow.append(b)
        return False

    def _use(self, cand):
        self.status.set_label("Downloading the full-size picture...")
        def work():
            ok, err = False, ""
            try:
                data = online.http(cand["full"], timeout=30)
                ok = store_album_art(self.app, self.album, data) if self.album else store_artist_art(self.app, self.artist, data)
            except Exception as e:
                err = str(e)
            GLib.idle_add(self._done, ok, err)
        threading.Thread(target=work, daemon=True).start()

    def _done(self, ok, err):
        if ok:
            self.app.core.emit("art", "album" if self.album else "artist", self.album["id"] if self.album else self.artist)
            self.app.core.notify(f"New {'cover' if self.album else 'picture'} saved for {self.album['title'] if self.album else self.artist}", "ok")
            self.close()
        else:
            self.status.set_label("That picture could not be downloaded" + (f": {err}" if err else "") + ". Try another one.")
        return False

    def _pick_file(self):
        d = Gtk.FileDialog(title="Choose a picture")
        def done(dlg, res):
            try:
                f = dlg.open_finish(res)
            except GLib.Error:
                return
            try:
                data = open(f.get_path(), "rb").read()
                ok = store_album_art(self.app, self.album, data) if self.album else store_artist_art(self.app, self.artist, data)
            except Exception:
                ok = False
            self._done(ok, "not a readable picture file")
        d.open(self, None, done)

    def _remove(self):
        old = self.app.core.db.album(self.album["id"]) or {}
        self.app.core.db.x("UPDATE albums SET art_src=NULL, art_path=NULL, art_ver=art_ver+1 WHERE id=?", (self.album["id"],))
        p = old.get("art_path") or ""
        if old.get("art_src") == "fetched" and os.path.dirname(os.path.abspath(p)) == os.path.abspath(config.data_path("art", "")).rstrip(os.sep):
            try:
                os.unlink(p)        # the fetched picture itself, in Mewsic's own folder; never anything in a music folder
            except OSError:
                pass
        # the library check skips looking at the albums when no file changed; this asks it to look, so the album's own cover comes back
        self.app.core.db.set_meta("regroup", True)
        self.app.core.emit("art", "album", self.album["id"])
        self.app.core.rescan(quiet=True)
        self.app.core.notify("Fetched cover removed", "ok")
        self.close()


class BulkArt:
    """Fetch covers for every album that has none. Only confident name matches are taken."""
    running = None

    def __init__(self, app):
        self.app = app
        self.stop = threading.Event()
        BulkArt.running = self
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        app = self.app
        albums = [a for a in app.core.db.albums() if not a.get("art_src") and a["artist"] not in ("Unknown artist",)]
        got, dead = 0, 0
        for n, a in enumerate(albums, 1):
            if self.stop.is_set():
                break
            if dead >= 3:            # three albums in a row without an answer: the connection is down, stop asking
                self.stop.set(); self.offline = True
                break
            GLib.idle_add(app.core.notify, f"Finding covers: {n} of {len(albums)} ({a['title']}). {got} found so far.", "busy")
            try:
                errs = []
                cands = online.search_album_art(a["artist"], a["title"], on_error=lambda name, e: errs.append(name))
                dead = dead + 1 if errs else 0
                best = next((c for c in cands if c["score"] >= 0.9), None)
                if best:
                    for c in [best] + [c for c in cands if c is not best and c["score"] >= 0.9][:2]:
                        try:
                            if store_album_art(app, a, online.http(c["full"], timeout=30)):
                                got += 1
                                break
                        except Exception:
                            continue
            except Exception as e:
                print("bulk art:", e)
        BulkArt.running = None
        def fin():
            app.core.emit("art", "album", None)
            app.core.notify(("Cover search stopped: the online sources cannot be reached right now. " if getattr(self, "offline", False) else f"Cover search {'stopped' if self.stop.is_set() else 'finished'}: ") + f"{got} of {len(albums)} albums without a cover now have one." + (" The rest had no confident match; use 'Find a cover online' on an album to choose by hand." if got < len(albums) else ""), "ok")
            return False
        GLib.idle_add(fin)
