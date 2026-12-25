"""Files handed to Mewsic from outside: opened from the file manager, or dropped on the window. A file that is in the library is
played as the library's own track. Any other file is played as it is, without being added to the library: it gets a negative id,
its tags and cover are read from the file itself, and it lives in the queue only. The files are only read."""
import os, re, hashlib, itertools
from urllib.parse import urlparse, unquote
from . import tags, plat
from .scanner import walk, ART_NAMES

LIST_EXT = {".m3u", ".m3u8", ".pls", ".xspf"}
FIELDS = {"dir": "", "title": "", "artist": "", "albumartist": "", "album": "", "album_id": None, "trackno": 0, "discno": 0, "year": 0, "genre": "", "composer": "",
          "duration": 0, "samplerate": 0, "bits": 0, "channels": 0, "codec": "", "bitrate": 0, "added": None, "play_count": 0, "last_played": None,
          "lufs": None, "peak": None, "lra": None, "scan_ver": 0, "loved": None}
_ids = itertools.count(-1, -1)
_digits = re.compile(r"(\d+)")


def natural(s):
    """Sort key that puts 'Track 2' before 'Track 10'."""
    return [int(x) if i % 2 else x.casefold() for i, x in enumerate(_digits.split(s))]


def local_path(uri):
    """The path of a file:// address or plain path; None for anything that is not on this computer's disks."""
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]+://", uri):
        u = urlparse(uri)
        if u.scheme.lower() != "file":
            return None
        p = unquote(uri.split("://", 1)[1][len(u.netloc):])           # not u.path: a '#' or '?' in a file name belongs to it
        if plat.WIN:
            if u.netloc not in ("", "localhost"):                     # a folder shared by another computer: \\name\folder
                return os.path.normpath("//" + u.netloc + p) if p else None
            return os.path.normpath(re.sub(r"^/+(?=[a-zA-Z]:)", "", p)) if p else None       # file:///C:/Music -> C:\Music
        return (p or None) if u.netloc in ("", "localhost") else None
    return uri


def collect(paths):
    """Sort what was handed over into (music files, playlist files, how many were neither, folders looked through)."""
    files, lists, other, folders = [], [], 0, 0
    loose = []
    for p in paths:
        p = os.path.abspath(p)
        ext = os.path.splitext(p)[1].lower()
        if os.path.isdir(p):
            folders += 1
            files += sorted((f for f, _m, _s in walk([p])[0]), key=natural)
        elif ext in LIST_EXT:
            lists.append(p)
        elif ext in tags.AUDIO_EXT and os.path.isfile(p):
            files.append(p); loose.append(p)
        else:
            other += 1
    return list(dict.fromkeys(files)), lists, other, folders


def library_track(db, path, roots=()):
    """The library's own row for this file, also when it was reached by another way (a link, a second mount of the same folder)."""
    t = db.track_by_path(path)
    if t is None:
        real = os.path.realpath(path)
        if real != path:
            t = db.track_by_path(real)
        for d in roots if t is None else ():
            r = os.path.realpath(d)
            if plat.inside(real, r) and real != r:
                t = db.track_by_path(os.path.join(d, os.path.relpath(real, r)))
                if t:
                    break
    return t


def _cover(path):
    """(kind, path, version) of the picture for a file that is not in the library: the one inside it, else one named like a cover
    beside it. Other pictures are left alone: in a folder such as Downloads they have nothing to do with the music."""
    try:
        if tags.has_embedded_art(path):
            return "embedded", path, int(os.path.getmtime(path))
        d = os.path.dirname(path)
        names = {n.lower(): n for n in os.listdir(d) if os.path.splitext(n)[1].lower() in tags.IMG_EXT}
        for base in ART_NAMES:
            for ext in (".jpg", ".jpeg", ".png", ".webp"):
                if base + ext in names:
                    p = os.path.join(d, names[base + ext])
                    return "folder", p, int(os.path.getmtime(p))
    except Exception:
        pass
    return None, None, 0


def outside_track(path, albums):
    """A track dict like the library's for a file that is not in it. albums: {album id: album row}, filled in as needed."""
    t = dict(FIELDS)
    got = tags.read_tags(path)
    t.update({k: got[k] for k in FIELDS if k in got})
    t.update(id=next(_ids), path=path, dir=os.path.dirname(path), outside=True)
    name = t["album"] or os.path.basename(path)
    who = t["albumartist"] or t["artist"]
    aid = "x" + hashlib.md5("\0".join((t["dir"], name, who if not t["album"] else "")).encode("utf-8", "surrogateescape")).hexdigest()[:14]
    t["album_id"] = aid
    a = albums.get(aid)
    if a is None or not a.get("art_src"):
        src, art, ver = _cover(path)
        albums[aid] = {"id": aid, "key": aid, "title": t["album"] or t["title"], "artist": who, "year": t["year"], "dir": t["dir"], "ntracks": 1, "duration": t["duration"],
                       "art_src": src, "art_path": art, "art_ver": ver, "loved": None, "family": "", "styles": "", "outside": True}
    return t


def after(ids):
    """New ids start below these (ids of files that were in the queue when Mewsic closed)."""
    global _ids
    _ids = itertools.count(min([0, *ids]) - 1, -1)


def in_order(tracks):
    """Files of one folder that all carry a track number play in that order; anything else stays in the order it came."""
    if len(tracks) > 1 and len({t["dir"] for t in tracks}) == 1 and len({t["album"] for t in tracks}) == 1 and all(t.get("trackno") for t in tracks):
        return sorted(tracks, key=lambda t: (t.get("discno") or 0, t["trackno"], natural(t["path"])))
    return tracks
