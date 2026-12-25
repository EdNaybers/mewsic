"""Tag reading. FLAC is parsed here (fast: embedded pictures are skipped, not loaded), the other common kinds by TinyTag (tinytag.py, MIT license),
and what neither knows (Monkey's Audio, WavPack, DSF, Matroska, bare AAC) by ffprobe and ffmpeg, which are separate programs. Files are only read."""
import os, re, json, shutil, struct, base64, subprocess

AUDIO_EXT = {".flac", ".mp3", ".ogg", ".oga", ".opus", ".m4a", ".mp4", ".aac", ".wav", ".aiff", ".aif", ".wv", ".ape", ".wma", ".dsf", ".mka"}
IMG_EXT = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
VER = 2                    # raised when the reader learns something new: files it may now read better are read again, once
_num = re.compile(r"\d+")
_fname = re.compile(r"^\s*(?:(\d{1,2})[-.](\d{1,3})|(\d{1,3}))(?:\s*[-._)]+\s*|\s+)(.+)$")          # a number set off from the name: "03 - Song", not "1979"


_ctl = re.compile(r"[\x00-\x1f\x7f\u2028\u2029]+")          # line breaks, tabs and other control signs: a title is one line


def _int(v, default=0):
    if v is None:
        return default
    m = _num.search(str(v))
    n = int(m.group()) if m and len(m.group()) < 9 else default
    return n if n < 100000 else default           # a track number like 20240101123 is not one, and too large a number does not fit the index


def _year(v):
    m = re.search(r"(1[5-9]\d\d|20\d\d)", str(v or ""))
    return int(m.group(1)) if m else 0


def _skip_id3(f):
    head = f.read(10)
    if head[:3] == b"ID3":
        size = (head[6] & 0x7F) << 21 | (head[7] & 0x7F) << 14 | (head[8] & 0x7F) << 7 | (head[9] & 0x7F)
        f.seek(10 + size)
    else:
        f.seek(0)


def _flac_blocks(path, want):
    """Yield (type, data) for wanted block types; other blocks are seeked past."""
    with open(path, "rb") as f:
        _skip_id3(f)
        if f.read(4) != b"fLaC":
            raise ValueError("not flac")
        last = False
        while not last:
            hdr = f.read(4)
            if len(hdr) < 4:
                break
            last = bool(hdr[0] & 0x80)
            btype = hdr[0] & 0x7F
            ln = int.from_bytes(hdr[1:], "big")
            if btype in want:
                yield btype, f.read(ln)
            else:
                if btype == 6:
                    yield 6, None
                f.seek(ln, 1)


def _vorbis(data, keep=()):
    out = {}
    try:
        n = struct.unpack_from("<I", data, 0)[0]
        pos = 4 + n
        count = struct.unpack_from("<I", data, pos)[0]
        pos += 4
        for _ in range(count):
            ln = struct.unpack_from("<I", data, pos)[0]
            pos += 4
            item = data[pos:pos + ln]
            pos += ln
            k, _, v = item.partition(b"=")
            k = k.decode("ascii", "replace").lower()
            if k in ("lyrics", "unsyncedlyrics", "unsynced lyrics", "metadata_block_picture", "coverart") and k not in keep:
                out.setdefault("_has_" + ("lyrics" if "lyric" in k else "pic"), True)
                continue
            v = v.decode("utf-8", "replace").strip()
            if v and k not in out:
                out[k] = v
            elif v and k in ("artist", "genre", "composer"):
                out[k] = out[k] + "; " + v
    except Exception:
        pass
    return out


def _finish(path, t):
    name = _ctl.sub(" ", os.path.splitext(os.path.basename(path))[0])
    if not _ctl.sub(" ", t.get("title") or "").strip():
        m = _fname.match(name)
        t["title"] = (m.group(4) if m else name).replace("_", " ").strip() or name
        if m and not t.get("trackno"):
            t["trackno"] = int(m.group(2) or m.group(3) or 0)
            if m.group(1):
                t.setdefault("discno", int(m.group(1)))
    for k in ("title", "artist", "albumartist", "album", "genre", "composer"):
        t[k] = _ctl.sub(" ", t.get(k) or "").strip()
    t.setdefault("trackno", 0)
    t.setdefault("discno", 0)
    t.setdefault("year", 0)
    for k in ("duration", "samplerate", "bits", "channels", "bitrate"):
        t.setdefault(k, 0)
    t.setdefault("has_art", 0)
    return t


def read_tags(path):
    """Return a dict of tags and stream facts for one audio file. Never raises: unreadable files get filename-derived tags."""
    ext = os.path.splitext(path)[1].lower()
    t = {"codec": ext[1:]}
    try:
        if ext == ".flac":
            for btype, data in _flac_blocks(path, {0, 4}):
                if btype == 0 and len(data) >= 18:
                    x = int.from_bytes(data[10:18], "big")
                    t["samplerate"] = x >> 44
                    t["channels"] = ((x >> 41) & 7) + 1
                    t["bits"] = ((x >> 36) & 31) + 1
                    total = x & ((1 << 36) - 1)
                    t["duration"] = total / t["samplerate"] if t["samplerate"] else 0
                elif btype == 4:
                    v = _vorbis(data)
                    t.update(title=v.get("title"), artist=v.get("artist"), album=v.get("album"),
                             albumartist=v.get("albumartist") or v.get("album artist") or v.get("album_artist"),
                             genre=v.get("genre"), composer=v.get("composer"),
                             trackno=_int(v.get("tracknumber")), discno=_int(v.get("discnumber")),
                             year=_year(v.get("date")) or _year(v.get("year")) or _year(v.get("originaldate")))
                elif btype == 6:
                    t["has_art"] = 1
            size = os.path.getsize(path)
            t["bitrate"] = int(size * 8 / t["duration"] / 1000) if t.get("duration") else 0
        else:
            _other(path, t)
    except ValueError:                             # called .flac, but something else inside
        try:
            _other(path, t)
        except Exception:
            pass
    except Exception:
        pass
    return _finish(path, t)


_TINY = {".mp3", ".m4a", ".mp4", ".ogg", ".oga", ".opus", ".wav", ".aif", ".aiff", ".wma", ".flac"}


class _Finite:
    """A file that comes to its end early for a reader that got lost in it. An unfinished download is mostly zeros, and TinyTag would go through
    all of them four bytes at a time, for minutes. The longest honest file that was tried, 2.5 hours of Ogg, takes 18,000 reads."""
    READS, BYTES = 100_000, 1 << 26

    def __init__(self, path):
        self.f = open(path, "rb")
        self.name, self.left = path, self.READS
        self.seek, self.tell, self.close = self.f.seek, self.f.tell, self.f.close

    def read(self, n=-1):
        self.left -= 1
        if self.left < 0:
            return b""
        return self.f.read(n if n is not None and 0 <= n <= self.BYTES else self.BYTES)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _tiny(path, image=False, duration=True):
    """What TinyTag finds: by the ending of the name, or by the first bytes when that leads nowhere (a file with the wrong ending)."""
    from .tinytag import TinyTag
    g = None
    if os.path.splitext(path)[1].lower() not in _TINY:
        return None
    for name in (path, None):
        try:
            with _Finite(path) as f:
                got = TinyTag.get(name, file_obj=f, image=image, duration=duration)
        except Exception:
            continue
        if got.duration or not duration:
            return got
        g = g or got
    return g


def _other(path, t):
    """Everything that is not a FLAC."""
    g = _tiny(path, image=True)
    if g is None or not g.duration or (g.duration < 1 and os.path.getsize(path) > 500_000):         # nothing found, or something that cannot be right
        return _probe(path, t)
    def texts(field, first):
        return [x for x in (_ctl.sub(" ", str(v)).strip() for v in [first, *(g.other.get(field) or [])] if v is not None) if x]
    for field in ("title", "artist", "album", "albumartist", "genre", "composer"):
        vals = texts(field, getattr(g, field))
        if vals:
            t[field] = "; ".join(dict.fromkeys(vals)) if field in ("artist", "genre", "composer") else vals[0]
    t["trackno"], t["discno"], t["year"] = _int(g.track), _int(g.disc), _year(g.year)
    t["duration"], t["samplerate"], t["channels"] = float(g.duration), int(g.samplerate or 0), int(g.channels or 0)
    t["bitrate"] = int(g.bitrate or 0) or int(os.path.getsize(path) * 8 / t["duration"] / 1000)
    kind = g.mime_type or ""
    if "mp4" in kind:
        t["codec"] = "alac" if "alac" in kind else "aac"
    elif "flac" in kind and "ogg" not in kind:
        t["codec"] = "flac"
    elif "mpeg" in kind:
        t["codec"] = "mp3"
    t["bits"] = int(g.bitdepth or 0) if g.is_lossless else 0            # a lossy file has no bit depth, whatever its header says
    t["has_art"] = int(g.images.any is not None or (path.lower().endswith(".wma") and any(_is_picture(x) for x in _ask(path)[0])))


def _ask(path):
    """(streams, format) as ffprobe tells them. It comes with ffmpeg."""
    exe = shutil.which("ffprobe")
    if not exe or os.path.getsize(path) < 64:
        return [], {}
    out = subprocess.run([exe, "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", "file:" + path], capture_output=True, timeout=20, stdin=subprocess.DEVNULL).stdout
    d = json.loads(out or b"{}")
    return d.get("streams") or [], d.get("format") or {}


def _is_picture(stream):
    return bool((stream.get("disposition") or {}).get("attached_pic"))


def _probe(path, t):
    """The kinds TinyTag does not know."""
    streams, fm = _ask(path)
    st = next((x for x in streams if x.get("codec_type") == "audio"), None)
    if not st:
        return
    t["has_art"] = int(any(map(_is_picture, streams)))
    tg = {k.lower(): str(v) for x in (fm.get("tags"), st.get("tags")) for k, v in (x or {}).items()}
    t.update({k: v for k, v in (("title", tg.get("title")), ("artist", tg.get("artist")), ("album", tg.get("album")), ("albumartist", tg.get("album_artist") or tg.get("album artist") or tg.get("albumartist")), ("genre", tg.get("genre")),
                                ("composer", tg.get("composer"))) if v})
    t["trackno"], t["discno"], t["year"] = _int(tg.get("track") or tg.get("part_number")), _int(tg.get("disc")), _year(tg.get("date") or tg.get("date_released") or tg.get("year"))
    num = lambda v: float(v) if re.fullmatch(r"\d+(\.\d+)?", str(v or "")) else 0.0
    t["duration"] = num(fm.get("duration")) or num(st.get("duration"))
    t["samplerate"], t["channels"], t["bitrate"] = int(num(st.get("sample_rate"))), int(num(st.get("channels"))), int(num(fm.get("bit_rate")) / 1000)
    name = st.get("codec_name") or ""
    t["bits"] = int(num(st.get("bits_per_raw_sample")) or num(st.get("bits_per_sample"))) if name in ("flac", "alac", "wavpack") or name.startswith("pcm") else 0
    if name and not name.startswith("pcm"):        # "PCM_S16LE" tells nobody anything: those stay WAV and AIFF
        t["codec"] = name


def _flac_picture(data):
    try:
        ptype, mlen = struct.unpack_from(">II", data, 0)
        pos = 8 + mlen
        dlen = struct.unpack_from(">I", data, pos)[0]
        pos += 4 + dlen + 16
        ilen = struct.unpack_from(">I", data, pos)[0]
        return ptype, data[pos + 4:pos + 4 + ilen]
    except Exception:
        return None, None


def read_art(path):
    """Embedded cover image bytes, or None."""
    ext = os.path.splitext(path)[1].lower()
    try:
        if ext == ".flac":
            best = None
            for btype, data in _flac_blocks(path, {6}):
                if data:
                    ptype, img = _flac_picture(data)
                    if img and (ptype == 3 or best is None):
                        best = img
                        if ptype == 3:
                            break
            return best
    except ValueError:
        pass                                       # called .flac, but something else inside
    except Exception:
        return None
    g = _tiny(path, image=True, duration=False)
    if g is not None:
        img = g.images.front_cover or g.images.any
        if img is not None and img.data:
            return bytes(img.data)
        if ext != ".wma":
            return None
    exe = shutil.which("ffmpeg")
    if not exe:
        return None
    try:
        return subprocess.run([exe, "-v", "quiet", "-i", "file:" + path, "-an", "-map", "0:v:0", "-c", "copy", "-frames:v", "1", "-f", "image2pipe", "-"], capture_output=True, timeout=20, stdin=subprocess.DEVNULL).stdout or None
    except Exception:
        return None


def read_embedded_lyrics(path):
    """The words kept inside the file, or None."""
    names = ("lyrics", "unsyncedlyrics", "unsynced lyrics")
    try:
        if path.lower().endswith(".flac"):
            try:
                for _b, data in _flac_blocks(path, {4}):
                    if data:
                        got = _vorbis(data, keep=names)
                        return next((got[k] for k in names if got.get(k)), None)
                return None
            except ValueError:
                pass
        g = _tiny(path, duration=False)
        if g is not None:
            for k in names:
                if g.other.get(k):
                    return "\n".join(str(x) for x in g.other[k][:1]).strip() or None
        if os.path.splitext(path)[1].lower() not in _TINY:
            tg = {k.lower(): str(v) for k, v in (_ask(path)[1].get("tags") or {}).items()}
            return next((v.strip() for k, v in tg.items() if k.startswith(names) and v.strip()), None)
    except Exception:
        pass
    return None


def has_embedded_art(path):
    if path.lower().endswith(".flac"):
        try:
            return any(b == 6 for b, _ in _flac_blocks(path, set()))
        except ValueError:
            pass
        except Exception:
            return False
    return read_art(path) is not None
