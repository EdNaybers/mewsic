"""Online lookups: cover art, artist pictures and lyrics. All sources work without an account or key.

Only artist, album and track names (plus track length for lyrics) are sent, and only when a lookup is asked for
or the matching automatic option is switched on in Settings.
"""
import os, re, json, time, threading, urllib.parse, urllib.error, difflib
from .db import norm
from .config import VERSION, HOMEPAGE
from . import plat

UA = f"Mewsic/{VERSION} ( {HOMEPAGE} )"          # the form MusicBrainz and LRCLIB ask for: who is asking, and where to complain
_TEST_GAP = float(os.environ.get("MEWSIC_MB_GAP") or 1.1)     # for the test rig's stand-in server only; the real one always gets 1.1 s
_mb_lock = threading.Lock()
_mb_last = [0.0]
MB_SLOWEST = 4.0
_mb_pace = {"gap": 1.1, "calm": 0}      # seconds between requests now, and good answers in a row since the last refusal


class Busy(Exception):
    """The service refused because it, or the network on the way to it, is busy: worth asking again later."""
    def __init__(self, text, wait=0.0):
        super().__init__(text)
        self.wait = wait


class Stopped(Exception):
    """The user asked to stop while a request was waiting its turn."""


_tls = []


def _context():
    """Whom to trust for https. Linux: what the system trusts (None means exactly that). Windows: what Windows trusts,
    together with the list of certificate authorities that comes with Mewsic there, because the Python Mewsic runs on
    cannot always read Windows' own list."""
    if not _tls:
        ctx = None
        if plat.WIN:
            try:
                import ssl
                ctx = ssl.create_default_context()
                for p in (os.path.join(plat.HOME, "etc", "ssl", "cert.pem"), os.path.join(plat.HOME, "etc", "ssl", "certs", "ca-bundle.crt")):
                    if plat.HOME and os.path.isfile(p):
                        ctx.load_verify_locations(cafile=p)
                        break
            except Exception as e:
                print("https:", e)
                ctx = None
        _tls.append(ctx)
    return _tls[0]


MOST = 60_000_000         # the largest answer that is taken: more than any cover


def http(url, timeout=15, accept_json=False):
    import urllib.request              # here and not above: with everything it brings along it is a fifth of what a start loads, and most starts ask nothing
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json" if accept_json else "*/*"})
    with urllib.request.urlopen(req, timeout=timeout, context=_context()) as r:
        got = r.read(MOST + 1)
    if len(got) > MOST:
        raise ValueError("the answer is far too large")
    return got


def http_json(url, timeout=15):
    return json.loads(http(url, timeout, True).decode("utf-8", "replace"))


def _refused(e):
    """(seconds the server asks us to wait or 0, which of its limits was hit or '') from a refusal."""
    h = e.headers or {}
    try:
        wait = float(h.get("Retry-After") or 0)
    except ValueError:
        wait = 0.0                     # the header may also be a date; the normal waits do then
    return max(0.0, min(120.0, wait)), (h.get("X-RateLimit-Zone") or "")


def _mb(url, stop=None):
    """One request at a time to MusicBrainz, never more than its limit of one a second. It answers 503 both when asked too fast and
    when it is overloaded, so a refusal makes the gap longer for a while and the request is repeated twice, each time after a longer
    wait. If it is still refused: Busy, for the caller to put aside and try later. stop: an Event that ends the waiting."""
    real = "musicbrainz.org" in url
    unit = 1.0 if real else _TEST_GAP / 1.1           # the rig's stand-in server does not need real waits

    def rest(sec):
        if stop is not None:
            if stop.wait(max(0.0, sec)):
                raise Stopped()
        elif sec > 0:
            time.sleep(sec)

    with _mb_lock:
        for turn in range(3):
            rest(_mb_pace["gap"] * unit - (time.time() - _mb_last[0]))
            try:
                got = http_json(url)
                _mb_pace["calm"] += 1
                if _mb_pace["calm"] >= 15 and _mb_pace["gap"] > 1.1:        # it copes again: back toward the normal pace
                    _mb_pace.update(gap=max(1.1, _mb_pace["gap"] / 1.5), calm=0)
                return got
            except urllib.error.HTTPError as e:
                if e.code not in (429, 500, 502, 503, 504):
                    raise
                asked, zone = _refused(e)
                _mb_pace.update(gap=min(MB_SLOWEST, _mb_pace["gap"] * 1.5), calm=0)
                print(f"MusicBrainz: HTTP {e.code}" + (f", limit '{zone}'" if zone else "") + (f", asks to wait {asked:g} s" if asked else "")
                      + f"; now {_mb_pace['gap']:.1f} s between requests")
                if turn == 2 or asked > 30:
                    raise Busy(f"HTTP {e.code}", asked)
                wait = max(asked, 3.0 * (turn + 1))
            except (TimeoutError, ConnectionResetError) as e:
                if turn == 2:
                    raise Busy(str(e) or type(e).__name__)
                wait = 3.0 * (turn + 1)
            finally:
                _mb_last[0] = time.time()
            rest(wait * unit)


_edition = re.compile(r"\s*[\(\[][^\)\]]*[\)\]]|\s+-\s+(\d{4}\s+)?(remaster(ed)?|deluxe|expanded|anniversary|bonus|special|reissue|mono|stereo)\b.*$", re.I)


def clean_title(t):
    """Drop edition notes such as '(2016 Remaster)' or '[Deluxe Edition]' so names can be compared fairly."""
    return _edition.sub("", t or "").strip() or (t or "")


def sim(a, b):
    a, b = norm(clean_title(a)), norm(clean_title(b))
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def _score(artist, album, cand_artist, cand_title):
    s = 0.55 * sim(album, cand_title) + 0.45 * sim(artist, cand_artist)
    if norm(artist) in ("various artists", "unknown artist", ""):
        s = sim(album, cand_title)
    return round(s, 3)


# ---------------------------------------------------------------- album covers
# Covers come from the Cover Art Archive, the open collection that belongs to MusicBrainz, and pictures of artists from Wikimedia
# Commons. Shops and streaming services have more of them, but their rules do not let a player keep copies.
def _phrase(s):
    """For MusicBrainz's search: these words, in this order."""
    return '"' + (s or "").replace("\\", "\\\\").replace('"', '\\"') + '"'


def _words(s):
    """For MusicBrainz's search: these words, in any order and with a slip or two."""
    return "(" + " ".join(w for w in re.sub(r"[^\w\s]", " ", s or "").split()[:12]) + ")"


def _nobody(artist):
    return norm(artist) in ("various artists", "unknown artist", "")


def _group(rg, who, score):
    base = f"https://coverartarchive.org/release-group/{rg['id']}/front-"
    return {"source": "Cover Art Archive", "title": rg.get("title", ""), "artist": who, "thumb": base + "250", "full": base + "1200", "score": round(score, 3), "id": rg["id"]}


def _credit(x):
    return ", ".join(c.get("name", "") for c in x.get("artist-credit", []) or [] if isinstance(c, dict))


def search_album_art(artist, album, on_error=None):
    """Candidates, best match first. Each: source, title, artist, thumb, full, score. Not every one of them has a picture: that shows
    when it is asked for."""
    out, seen, plain = [], set(), clean_title(album)
    by = "" if _nobody(artist) else " AND artist:"
    tries = [f"releasegroup:{_phrase(album)}" + (by and by + _phrase(artist))]
    if norm(plain) != norm(album):
        tries.append(f"releasegroup:{_phrase(plain)}" + (by and by + _phrase(artist)))
    if len(_words(plain)) > 2:
        tries.append(f"releasegroup:{_words(plain)}" + (by and by + _words(artist)))
    try:
        for q in tries:
            data = _mb(f"https://musicbrainz.org/ws/2/release-group/?query={urllib.parse.quote(q)}&fmt=json&limit=8")
            for rg in (data.get("release-groups") or [])[:8]:
                if rg.get("id") and rg["id"] not in seen:
                    seen.add(rg["id"]); who = _credit(rg)
                    out.append(_group(rg, who, _score(artist, album, who, rg.get("title", ""))))
            if any(c["score"] >= 0.85 for c in out):
                break                               # the wider searches are for when the narrow one has nothing good
    except Exception as e:
        if on_error:
            on_error("MusicBrainz", e)
    out.sort(key=lambda c: -c["score"])
    return out


def search_track_art(artist, title, on_error=None):
    """Cover candidates when only a track name is known (no album tag): the albums and singles that hold a recording of this name."""
    out, seen = [], set()
    if not norm(title):
        return out
    q = f"recording:{_phrase(clean_title(title))}" + ("" if _nobody(artist) else f" AND artist:{_phrase(artist)}")
    try:
        data = _mb(f"https://musicbrainz.org/ws/2/recording/?query={urllib.parse.quote(q)}&fmt=json&limit=10")
        for rec in (data.get("recordings") or [])[:10]:
            who = _credit(rec)
            s = 0.6 * sim(title, rec.get("title", "")) + 0.4 * (1.0 if _nobody(artist) else sim(artist, who))
            for rel in (rec.get("releases") or [])[:6]:
                rg = rel.get("release-group") or {}
                if rg.get("id") and rg["id"] not in seen:
                    seen.add(rg["id"])
                    mixed = 0.12 if rg.get("secondary-types") else 0.0          # compilations and live albums after the album itself
                    out.append(_group({"id": rg["id"], "title": rg.get("title") or rel.get("title", "")}, who, s - mixed))
    except Exception as e:
        if on_error:
            on_error("MusicBrainz", e)
    out.sort(key=lambda c: -c["score"])
    return out[:12]


# ---------------------------------------------------------------- artist pictures
def _commons(filename, artist, note, score):
    base = "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(filename.replace(" ", "_"))
    return {"source": "Wikimedia Commons", "title": artist, "artist": note, "thumb": base + "?width=300", "full": base + "?width=1200", "score": round(score, 3)}


def search_artist_art(name, on_error=None):
    """MusicBrainz knows which picture on Wikimedia Commons belongs to an artist, or which entry of Wikidata, which knows it."""
    out, seen = [], set()
    try:
        data = _mb(f"https://musicbrainz.org/ws/2/artist/?query={urllib.parse.quote('artist:' + _phrase(name))}&fmt=json&limit=4")
        for ar in (data.get("artists") or [])[:3]:
            s = sim(name, ar.get("name", ""))
            if s < 0.85 or not ar.get("id"):
                continue
            rel = _mb(f"https://musicbrainz.org/ws/2/artist/{ar['id']}?inc=url-rels&fmt=json")
            urls = [(r.get("type"), (r.get("url") or {}).get("resource", "")) for r in rel.get("relations") or []]
            files = [urllib.parse.unquote(u.split("File:", 1)[1]) for t, u in urls if t == "image" and "commons.wikimedia.org/wiki/File:" in u]
            for t, u in urls:
                q = u.rstrip("/").rsplit("/", 1)[-1]
                if t == "wikidata" and re.fullmatch(r"Q\d+", q):
                    try:
                        ent = http_json(f"https://www.wikidata.org/wiki/Special:EntityData/{q}.json").get("entities") or {}
                        for e in ent.values():
                            for c in ((e.get("claims") or {}).get("P18") or [])[:3]:
                                v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                                if isinstance(v, str):
                                    files.append(v)
                    except Exception as e:
                        if on_error:
                            on_error("Wikidata", e)
            for f in files:
                k = f.replace("_", " ")
                if k not in seen:
                    seen.add(k); out.append(_commons(f, ar.get("name", ""), ar.get("disambiguation", ""), s))
    except Exception as e:
        if on_error:
            on_error("MusicBrainz", e)
    out.sort(key=lambda c: -c["score"])
    return out


# ---------------------------------------------------------------- lyrics
def lrclib(artist, title, album="", duration=0):
    """LRCLIB, a free open lyrics database. Returns dict(plain, synced) or None."""
    p = {"artist_name": artist, "track_name": title}
    if album:
        p["album_name"] = album
    if duration:
        p["duration"] = int(round(duration))
    try:
        d = http_json("https://lrclib.net/api/get?" + urllib.parse.urlencode(p), timeout=12)
        if d and (d.get("plainLyrics") or d.get("syncedLyrics")):
            return {"plain": d.get("plainLyrics") or "", "synced": d.get("syncedLyrics") or "", "instrumental": bool(d.get("instrumental"))}
        if d and d.get("instrumental"):
            return {"plain": "", "synced": "", "instrumental": True}
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
    res = http_json("https://lrclib.net/api/search?" + urllib.parse.urlencode({"artist_name": artist, "track_name": title}), timeout=12)
    best = None
    for d in res if isinstance(res, list) else []:
        s = 0.6 * sim(title, d.get("trackName", "")) + 0.4 * sim(artist, d.get("artistName", ""))
        if duration and d.get("duration") and abs(d["duration"] - duration) > 6:
            s -= 0.25
        if s >= 0.8 and (best is None or s > best[0]) and (d.get("plainLyrics") or d.get("syncedLyrics")):
            best = (s, d)
    if best:
        d = best[1]
        return {"plain": d.get("plainLyrics") or "", "synced": d.get("syncedLyrics") or "", "instrumental": False}
    return None
