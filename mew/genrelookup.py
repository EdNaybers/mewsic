"""Looks artists up at MusicBrainz to learn their genres. Runs when asked for on the Genres page, and, for whoever has switched
that on there, ten artists at a time while Mewsic is open.

Per artist, two requests, never more than one a second (MusicBrainz's rule):
  1. a search for the artist by name;
  2. the list of that artist's releases there, with the genres MusicBrainz users gave each one.
An artist counts as surely the right one when at least one album of yours appears in that list. Otherwise the result is
marked unsure. Only artist names are sent. Nothing found here changes any album until it is accepted in the review list.
"""
import threading, urllib.parse, urllib.error, re, os
from collections import Counter
from . import online, genres
from .db import norm, sort_name

MB = os.environ.get("MEWSIC_MB_URL") or "https://musicbrainz.org/ws/2"
_LUCENE = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')


def _votes(items):
    """[{name, count}] from MusicBrainz -> Counter of term: votes. Terms voted down to zero or below are left out."""
    c = Counter()
    for it in items or ():
        if not isinstance(it, dict):
            continue
        name = (it.get("name") or "").strip()
        try:
            n = int(it.get("count", 1))
        except (TypeError, ValueError):
            n = 1
        if name and n > 0:
            c[name] += n
    return c


def _genre(votes):
    """Family and styles from voted terms. Terms that are not genres ('seen live', 'british') do not take part."""
    ok = {t: n for t, n in votes.items() if genres.classify(t)}
    return genres.from_counts(ok, relative="max") if ok else None


def _same_name(a, b):
    return norm(sort_name(a)) == norm(sort_name(b))


def _first(name):
    """'Frédéric Chopin; Antoni Wit; Olga Kern' is looked up as its first name."""
    return (name or "").split(";")[0].strip()


def lookup_artist(name, albums, fetch=None):
    """albums: [(album key, title)] of yours by this artist. Returns a dict:
    state 'found' | 'none' | 'error', sure (bool), mbid, mb_name, note, family, styles, tags (the raw terms, for showing),
    albums {album key: [family, [styles]]} for albums of yours that MusicBrainz lists with genres of their own."""
    fetch = fetch or online._mb
    who = _first(name)
    q = urllib.parse.quote(f'artist:"{_LUCENE.sub(lambda m: chr(92) + m.group(1), who)}"')
    data = fetch(f"{MB}/artist/?query={q}&fmt=json&limit=8")
    if not isinstance(data, dict) or "artists" not in data:        # not "nobody by that name" but an answer of another shape altogether
        raise ValueError("MusicBrainz answered in a form Mewsic does not know")
    found = [a for a in (data.get("artists") or []) if isinstance(a, dict) and a.get("id") and a.get("name")]

    def score(a):
        try:
            return int(a.get("score") or 0)
        except (TypeError, ValueError):
            return 0

    def same(a):
        return _same_name(a["name"], who) or any(isinstance(al, dict) and _same_name(al.get("name") or "", who) for al in a.get("aliases") or ())
    exact = sorted([a for a in found if same(a)], key=lambda a: -score(a))
    cands = exact[:2] or [a for a in found[:1] if score(a) >= 90 and online.sim(a["name"], who) >= 0.85]
    if not cands:
        return {"state": "none", "note": "MusicBrainz lists no artist by this name"}
    best = None
    for a in cands:
        got = fetch(f"{MB}/release-group?artist={urllib.parse.quote(a['id'])}&limit=100&inc=genres+tags&fmt=json")
        if not isinstance(got, dict) or "release-groups" not in got:
            raise ValueError("MusicBrainz answered in a form Mewsic does not know")
        groups = [g for g in (got.get("release-groups") or []) if isinstance(g, dict) and g.get("title")]
        hits = {}
        for key, title in albums:
            m = max(groups, key=lambda g: online.sim(title, g["title"]), default=None)
            if m is not None and online.sim(title, m["title"]) >= 0.86:
                hits[key] = m
        rec = (a, groups, hits)
        if hits:
            best = rec
            break
        best = best or rec
    a, groups, hits = best
    votes = _votes(a.get("tags"))
    for g in groups:                                   # each release that carries a genre adds one vote for it
        for term in set(_votes(g.get("genres"))) | set(_votes(g.get("tags"))):
            votes[term] += 1
    res = _genre(votes)
    per_album = {}
    for key, g in hits.items():
        r = _genre(_votes(g.get("genres")) | _votes(g.get("tags")))
        if r and r[1]:
            per_album[key] = [r[0], r[1]]
    about = ", ".join(x for x in (a.get("disambiguation"), a.get("type"), a.get("country")) if x)
    out = {"mbid": a["id"], "mb_name": a["name"], "sure": bool(hits) and bool(exact),
           "tags": ", ".join(t for t, _n in votes.most_common(8)), "albums": per_album,
           "note": (f"{a['name']}" + (f" ({about})" if about else "") + ": "
                    + (f"{len(hits)} of your {len(albums)} album{'s' if len(albums) != 1 else ''} found there" if hits else "none of your albums found there, so it may be a different artist of the same name"))}
    if not res and not per_album:
        out.update(state="none", note=out["note"] + "; no genres listed for it")
        return out
    out.update(state="found", family=res[0] if res else per_album[next(iter(per_album))][0], styles=res[1] if res else [])
    return out


PAUSES = (20, 60, 180)           # seconds before each new round for the artists that were put aside
BUSY_RUN = 3                     # so many refusals in a row: do not go on down the list, wait first
_UNIT = 1.0                      # the tests shorten the pauses


class Lookup:
    """Works through a list of artists in the background. One at a time, stoppable; every result is stored as it arrives,
    so a stopped run is picked up where it left off. An artist MusicBrainz was too busy for is put aside and asked about again at
    the end of the run, in up to three more rounds with longer and longer pauses before them."""
    def __init__(self, db, on_progress=None, on_done=None, fetch=None):
        self.db, self.on_progress, self.on_done = db, on_progress or (lambda *a: None), on_done or (lambda s: None)
        self.stop = threading.Event()
        self.thread = None
        self.fetch = fetch or (lambda url: online._mb(url, self.stop))

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, candidates):
        if self.running:
            return False
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, args=(list(candidates),), daemon=True, name="genre-lookup")
        self.thread.start()
        return True

    def _run(self, cands):
        s = {"asked": 0, "found": 0, "unsure": 0, "none": 0, "failed": 0, "total": len(cands), "stopped": False, "error": None, "again": 0}
        try:
            self._rounds(cands, s)
        except online.Stopped:
            s["stopped"] = True
        except Exception as e:                      # nothing here may leave the page saying "running" for ever
            import traceback; traceback.print_exc()
            s["error"] = str(e) or type(e).__name__
        self.on_done(s)

    def _rounds(self, cands, s):
        total, done, todo = len(cands), 0, list(cands)
        for round_ in range(len(PAUSES) + 1):
            aside, msg, broken, in_row, longest = [], "", 0, 0, 0.0
            for n, c in enumerate(todo):
                if self.stop.is_set():
                    raise online.Stopped()
                self.on_progress(done, total, c["name"], f"trying again, round {round_ + 1}" if round_ else "")
                try:
                    r = lookup_artist(c["name"], c["albums"], fetch=self.fetch)
                except online.Busy as e:
                    msg = str(e); in_row += 1; longest = max(longest, e.wait)
                    print(f"genre lookup: {c['name']}: MusicBrainz is busy ({msg}), put aside for later")
                    aside.append(c)
                    if in_row >= BUSY_RUN:          # it refuses everything just now: leave it in peace, the rest waits with these
                        aside += todo[n + 1:]
                        break
                    continue
                except online.Stopped:
                    raise
                except Exception as e:
                    msg = f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else (str(getattr(e, "reason", "") or e) or type(e).__name__)
                    print(f"genre lookup: {c['name']}: {type(e).__name__}: {e}")
                    broken += 1
                    if broken >= 3:                 # not busy but broken (no network, say): waiting would not help
                        s["error"] = msg
                        s["failed"] += 1
                        return
                    s["failed"] += 1; done += 1
                    genres.store_lookup(self.db, c["key"], c["name"], {"state": "error", "note": msg})
                    continue
                broken = in_row = 0
                s["asked"] += 1; done += 1
                if round_:
                    s["again"] += 1
                if r["state"] == "found":
                    s["found" if r.get("sure") else "unsure"] += 1
                else:
                    s["none"] += 1
                genres.store_lookup(self.db, c["key"], c["name"], r)
            if not aside:
                return
            if round_ == len(PAUSES):
                for c in aside:                     # they stay on the list, and come first the next time
                    genres.store_lookup(self.db, c["key"], c["name"], {"state": "error", "note": msg})
                s["failed"] += len(aside)
                s["busy"] = msg
                return
            pause = max(PAUSES[round_], longest)
            self.on_progress(done, total, "", f"MusicBrainz is busy. Waiting {_span(pause)}, then trying the {len(aside)} left again")
            print(f"genre lookup: {len(aside)} artists put aside; waiting {pause:g} s before round {round_ + 2}")
            if self.stop.wait(pause * _UNIT):
                raise online.Stopped()
            todo = aside


def _span(sec):
    return f"{sec:g} seconds" if sec < 60 else (f"{sec / 60:g} minute" + ("s" if sec > 60 else ""))
