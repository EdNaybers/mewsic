"""Playlist files made by other players: .m3u, .m3u8, .pls and .xspf. Reading them, and finding their tracks in the library, also when
the music has moved to another folder or computer since the file was written. The playlist files are only read."""
import os, re, unicodedata
import xml.etree.ElementTree as ET
from collections import defaultdict
from .db import norm
from .opened import local_path
from . import plat

MAX_SIZE = 30_000_000
_scheme = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]+://")


def _text(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")            # what older Windows players wrote


def _sec(v):
    try:
        v = float(str(v).strip())
        return v if v > 0 else 0
    except ValueError:
        return 0


def _split(name):
    """'Artist - Title' as (artist, title)."""
    a, sep, t = (" " + (name or "").strip()).partition(" - ")
    return (a.strip(), t.strip()) if sep else ("", (name or "").strip())


def _m3u(text):
    out, title, info = [], "", {}
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            k, _, v = s.partition(":")
            k = k.upper()
            if k == "#EXTINF":
                m = re.match(r"\s*(-?\d+(?:\.\d+)?)\s*(?:[^,\"]|\"[^\"]*\")*,(.*)$", v)
                if m:
                    a, t = _split(m.group(2).strip())
                    info.update(duration=_sec(m.group(1)), artist=a, title=t)
            elif k == "#PLAYLIST":
                title = v.strip()
            elif k == "#EXTALB":
                info["album"] = v.strip()
            elif k == "#EXTART":
                info["albumartist"] = v.strip()
            continue
        out.append({**info, "path": s}); info = {}
    return title, out


def _pls(text):
    rows = defaultdict(dict)
    for line in text.splitlines():
        m = re.match(r"\s*(File|Title|Length)(\d+)\s*=\s*(.*?)\s*$", line, re.I)
        if m:
            rows[int(m.group(2))][m.group(1).lower()] = m.group(3)
    out = []
    for n in sorted(rows):
        r = rows[n]
        if r.get("file"):
            a, t = _split(r.get("title"))
            out.append({"path": r["file"], "artist": a, "title": t, "duration": _sec(r.get("length") or 0)})
    return "", out


def _xspf(data):
    if b"<!ENTITY" in data[:4000].upper():
        raise ValueError("it contains definitions a playlist has no use for")
    root = ET.fromstring(data)
    tag = lambda e: e.tag.rpartition("}")[2].lower()
    title, out = "", []
    for e in root:
        if tag(e) == "title":
            title = (e.text or "").strip()
        elif tag(e) == "tracklist":
            for tr in e:
                if tag(tr) != "track":
                    continue
                f = {}
                for x in tr:
                    f.setdefault(tag(x), (x.text or "").strip())
                loc = f.get("location", "")
                if loc and not _scheme.match(loc):            # the format asks for addresses, so a relative one is percent-coded as well
                    from urllib.parse import unquote
                    loc = unquote(loc) if "%" in loc else loc
                if loc or f.get("title"):
                    out.append({"path": loc, "title": f.get("title", ""), "artist": f.get("creator", ""), "album": f.get("album", ""), "duration": _sec(f.get("duration") or 0) / 1000})
    return title, out


def read(path):
    """(name, [entry]) of a playlist file. An entry has path (as written there), title, artist, album, duration; any may be empty.
    Raises OSError or ValueError (with words for the user) when it cannot be read."""
    if os.path.getsize(path) > MAX_SIZE:
        raise ValueError("it is far too large for a playlist")
    with open(path, "rb") as f:
        data = f.read()
    ext = os.path.splitext(path)[1].lower()
    if ext == ".xspf":
        try:
            title, out = _xspf(data)
        except ET.ParseError:
            raise ValueError("it is damaged or not an XSPF playlist")
    elif ext == ".pls":
        title, out = _pls(_text(data))
    else:
        if b"\0" in data[:2000] and data[:2] not in (b"\xff\xfe", b"\xfe\xff"):
            raise ValueError("it is not a playlist")
        title, out = _m3u(_text(data))
    return title or os.path.splitext(os.path.basename(path))[0], out


def full_path(entry, base):
    """Where an entry points on this computer, or None (an internet address, a Windows drive, nothing at all)."""
    p = entry.get("path") or ""
    if not p:
        return None
    if _scheme.match(p):
        p = local_path(p)
        if not p:
            return None
    if re.match(r"^/?[a-zA-Z]:[\\/]", p):
        if not plat.WIN:
            return None                       # a drive letter means nothing here
        p = p.lstrip("/")
    if "\\" in p and "/" not in p:
        p = p.replace("\\", "/")
    return os.path.normpath(os.path.join(base, os.path.expanduser(p)))


def is_stream(entry):
    m = _scheme.match(entry.get("path") or "")
    return bool(m) and not (entry["path"].lower().startswith("file:"))


def _parts(p):
    """A path's pieces from any system, in one spelling, for comparing."""
    p = unicodedata.normalize("NFC", (p or "")).casefold().replace("\\", "/")
    return [x for x in p.split("/") if x not in ("", ".", "..")]


def _tail(a, b):
    n = 0
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            break
        n += 1
    return n


class Matcher:
    """Finds playlist entries in the library. Surest way first: the very path; the same file name in the same folder(s) somewhere
    else; the same name with another ending (an MP3 that has since been replaced by a FLAC); the artist and title."""
    COLS = "id, path, title, artist, albumartist, album, duration, size"

    def __init__(self, db, roots=()):
        # An entry that names a library file by its very path is found by asking the index for that path. Only when an
        # entry is not found that way is the whole library read and sorted for the other ways, once, and kept for the
        # rest of the playlists read with this Matcher. (Before, every playlist file read all of it, used or not.)
        # roots: the music folders (see may_ask).
        self.db, self.rows = db, None
        self.hosts = {plat.other_computer(d) for d in roots} | {""}
        self.loads = 0
        self.low, self.name, self.stem, self.tag = {}, defaultdict(list), defaultdict(list), defaultdict(list)

    def may_ask(self, p, base):
        """May the system be asked about this file? Not about one on another computer (Windows: \\\\name\\folder), unless it is the
        computer the music or the playlist itself is on: whoever wrote the playlist could name any computer in it, and only
        looking whether the file is there would call that one and sign in to it."""
        return plat.other_computer(p) in self.hosts | {plat.other_computer(base)}

    def _exact(self, p):
        return self.db.q1(f"SELECT {self.COLS} FROM tracks WHERE path=?", (p,))

    def _all(self):
        if self.rows is not None:
            return
        self.rows = self.db.q(f"SELECT {self.COLS} FROM tracks")
        self.loads += 1
        for r in self.rows:
            parts = _parts(r["path"])
            r["_p"] = parts
            self.low.setdefault("/".join(parts), r)
            self.name[parts[-1]].append(r)
            self.stem[parts[-1].rpartition(".")[0]].append(r)
            for a in {norm(r["artist"]), norm(r["albumartist"])}:
                self.tag[(a, norm(r["title"]))].append(r)

    @staticmethod
    def _near(e, r, within):
        """True, False, or None when a length is not known."""
        if not e.get("duration") or not r["duration"]:
            return None
        return abs(e["duration"] - r["duration"]) <= within

    def find(self, e, base):
        """(library row or None, how: 'path' | 'moved' | 'tags')"""
        p = full_path(e, base)
        own = None
        if p:
            r = self._exact(p)
            if not r:
                self._all()
                r = self.low.get("/".join(_parts(p)))
            if r:
                return r, "path"
            # The entry names a file that is there, outside the library. That file is what the list means, so nothing is
            # guessed from its name or tags: a library track stands in for it only when it is a copy of that very file
            # (found the usual ways, and of the same size to the byte). Otherwise it is reported as outside the library.
            try:
                own = os.path.getsize(p) if self.may_ask(p, base) and os.path.isfile(p) else None
            except OSError:
                own = None
        self._all()
        raw = e.get("path") or ""
        if raw.lower().startswith("file:"):
            raw = local_path(raw) or raw
        parts = _parts(raw)
        if parts and not is_stream(e):
            for table, key in ((self.name, parts[-1]), (self.stem, parts[-1].rpartition(".")[0])):
                want = parts[:-1] + [key]
                best = []
                for r in table.get(key, ()):
                    if own is not None and r["size"] != own:
                        continue
                    have = r["_p"][:-1] + [key]
                    best.append((_tail(want, have), r))
                if not best:
                    continue
                top = max(n for n, _r in best)
                hits = [r for n, r in best if n == top and self._near(e, r, 4) is not False]
                # one folder up has to agree as well, or else the title or the length: '01.flac' alone says nothing
                hits = [r for r in hits if top >= 2 or (e.get("title") and norm(e["title"]) == norm(r["title"])) or (self._near(e, r, 2) and len(key) > 6)]
                if len(hits) == 1:
                    return hits[0], "moved"
                if hits:
                    e = {**e, "_among": {r["id"] for r in hits}}
        title, artist = norm(e.get("title")), norm(e.get("artist"))
        if title:
            hits = list(self.tag.get((artist, title), ())) if artist else []
            if not hits and e.get("albumartist"):
                hits = list(self.tag.get((norm(e["albumartist"]), title), ()))
            hits = list({r["id"]: r for r in hits if self._near(e, r, 6) is not False and (own is None or r["size"] == own)}.values())
            if e.get("_among"):
                hits = [r for r in hits if r["id"] in e["_among"]] or hits
            if len(hits) > 1:
                al = norm(e.get("album"))
                hits.sort(key=lambda r: (norm(r["album"]) != al if al else 0, r["title"] != e.get("title"), abs((e.get("duration") or 0) - (r["duration"] or 0)) if e.get("duration") else 0, r["id"]))
            if hits:
                return hits[0], "tags"
        return None, ""


def say(e):
    """An entry in words, for the list of what was not found."""
    who, what = e.get("artist") or "", e.get("title") or ""
    name = " - ".join(x for x in (who, what) if x)
    return name + (f"   ({e['path']})" if name and e.get("path") else (e.get("path") or ""))


def match(db, path, matcher=None):
    """Read a playlist file and look its tracks up. {name, path, ids, total, moved, tags, streams, outside: [paths], missing: [text],
    found: [library id | path of a file outside the library | None], one for every entry}. matcher: the one Matcher of a batch
    of playlist files, so that the library is read for it once at most."""
    name, entries = read(path)
    base = os.path.dirname(os.path.abspath(path))
    m = matcher or Matcher(db)
    out = {"name": name.strip()[:120] or "Imported playlist", "path": path, "ids": [], "total": len(entries), "moved": 0, "tags": 0, "streams": 0, "outside": [], "missing": [], "found": []}
    for e in entries:
        r, how = m.find(e, base)
        if r:
            out["ids"].append(r["id"]); out["found"].append(r["id"])
            if how != "path":
                out[how] += 1
            continue
        if is_stream(e):
            out["streams"] += 1; out["found"].append(None); out["missing"].append("Internet address: " + say(e))
            continue
        p = full_path(e, base)
        if p and not m.may_ask(p, base):
            out["found"].append(None); out["missing"].append("On another computer, which was not asked: " + say(e))
        elif p and os.path.isfile(p):
            out["outside"].append(p); out["found"].append(p); out["missing"].append("Not in your music folders: " + say(e))
        else:
            out["found"].append(None); out["missing"].append(say(e))
    return out
