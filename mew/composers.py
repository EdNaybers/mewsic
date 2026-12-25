"""Composers: who wrote what, read from the composer tag, with one name per person and tracks gathered into works.

"Pyotr Illitch Tchaïkovski", "Pyotr Ilyich Tchaikovsky" and "P. I. Tchaikovsky" are one person here; "Rachmaninoff" alone is
Sergei Rachmaninoff. Tracks named "Piano Sonata No. 10 in C Major, K. 330: I. Allegro moderato" are movements of one work.
Nothing is written anywhere: this is all worked out from the index when a composer page is opened.
"""
import re
from collections import Counter, defaultdict
from .db import norm, letter_of, letter_order, genre_where

ERAS = {"E": "Early Music", "B": "Baroque", "C": "Classical Period", "R": "Romantic", "I": "Impressionism", "M": "Modern Classical"}
# At home in two periods. Their albums are not given a period by themselves (Person.era is empty), but the composers' wall lists them in both.
BETWEEN = {"Ludwig van Beethoven": "CR", "Carl Czerny": "CR", "Alexander Scriabin": "RM", "Ferruccio Busoni": "RM", "Joseph-Marie-Clément Dall'Abaco": "BC"}
_PARTICLES = {"van", "von", "de", "di", "da", "del", "della", "der", "den", "des", "du", "la", "le", "af", "zu", "y", "e"}
_SKIP = {"", "traditional", "trad", "anonymous", "anon", "unknown", "various", "various artists", "none", "n a", "na", "public domain", "unknown composer", "composer"}

# Name | surname spellings | given names that identify the person (empty: any of the name's own) | era
# "!" in front: the surname alone is not enough (Glass, Cage, Wolf: too many other people carry it).
KNOWN = """
Hildegard von Bingen | bingen | | E
Josquin des Prez | prez, josquin | | E
Giovanni Pierluigi da Palestrina | palestrina | | E
Thomas Tallis | tallis | | E
!William Byrd | byrd | william | E
John Dowland | dowland | | E
Claudio Monteverdi | monteverdi | | B
Johann Sebastian Bach | bach | sebastian | B
Carl Philipp Emanuel Bach | bach | emanuel, philipp | C
Johann Christian Bach | bach | christian | C
Wilhelm Friedemann Bach | bach | friedemann | C
George Frideric Handel | handel, haendel | george, georg | B
Antonio Vivaldi | vivaldi | | B
Domenico Scarlatti | scarlatti | domenico | B
Alessandro Scarlatti | scarlatti | alessandro | B
Georg Philipp Telemann | telemann | | B
Henry Purcell | purcell | | B
Arcangelo Corelli | corelli | | B
Jean-Philippe Rameau | rameau | | B
François Couperin | couperin | francois | B
Johann Pachelbel | pachelbel | | B
Tomaso Albinoni | albinoni | | B
Dieterich Buxtehude | buxtehude | | B
Jean-Baptiste Lully | lully | | B
Giuseppe Tartini | tartini | | B
Marin Marais | marais | | B
Heinrich Schütz | schutz | heinrich | B
Joseph-Marie-Clément Dall'Abaco | abaco | joseph |
Joseph Haydn | haydn | joseph | C
Michael Haydn | haydn | michael | C
Wolfgang Amadeus Mozart | mozart | wolfgang, amadeus | C
Leopold Mozart | mozart | leopold | C
Ludwig van Beethoven | beethoven | |
Christoph Willibald Gluck | gluck | | C
Luigi Boccherini | boccherini | | C
Muzio Clementi | clementi | | C
Antonio Salieri | salieri | | C
Johann Nepomuk Hummel | hummel | | C
Carl Czerny | czerny | |
Franz Schubert | schubert | franz | R
Frédéric Chopin | chopin | frederic, fryderyk, frederick | R
Robert Schumann | schumann | robert | R
Clara Schumann | schumann | clara | R
Franz Liszt | liszt | franz, ferenc | R
Felix Mendelssohn | mendelssohn, bartholdy | felix | R
Fanny Mendelssohn | mendelssohn, hensel | fanny | R
Johannes Brahms | brahms | | R
Pyotr Ilyich Tchaikovsky | tchaikovsky, tchaikovski, tschaikowsky, tschaikowski, chaikovsky, tchaikowsky, cajkovskij, tjajkovskij | pyotr, peter, piotr, petr | R
Antonín Dvořák | dvorak | antonin, anton | R
Edvard Grieg | grieg | | R
Richard Wagner | wagner | richard | R
Giuseppe Verdi | verdi | | R
Giacomo Puccini | puccini | | R
Hector Berlioz | berlioz | | R
Camille Saint-Saëns | saens | camille | R
Gabriel Fauré | faure | gabriel | R
!César Franck | franck | cesar | R
Anton Bruckner | bruckner | | R
Gustav Mahler | mahler | gustav | R
Modest Mussorgsky | mussorgsky, moussorgsky, musorgsky, mussorgski | modest, modeste | R
Nikolai Rimsky-Korsakov | korsakov, korsakoff | nikolai, nikolay | R
Alexander Borodin | borodin | | R
Mikhail Glinka | glinka | | R
Mily Balakirev | balakirev | | R
Anatoly Lyadov | lyadov, liadov | | R
Alexander Glazunov | glazunov, glazounov | | R
Sergei Rachmaninoff | rachmaninoff, rachmaninov, rakhmaninov, rachmaninow | sergei, sergey, serge | R
Alexander Scriabin | scriabin, skrjabin, skryabin, scriabine | alexander, aleksandr, alexandre |
Charles-Valentin Alkan | alkan | | R
Niccolò Paganini | paganini | | R
!Carl Maria von Weber | weber | maria | R
Gioachino Rossini | rossini | | R
Gaetano Donizetti | donizetti | | R
Vincenzo Bellini | bellini | vincenzo | R
Georges Bizet | bizet | | R
Jacques Offenbach | offenbach | | R
!Johann Strauss II | strauss | johann | R
!Richard Strauss | strauss | richard | R
Bedřich Smetana | smetana | | R
Jean Sibelius | sibelius | | R
Edward Elgar | elgar | | R
!Hugo Wolf | wolf | hugo | R
Moritz Moszkowski | moszkowski | | R
Leopold Godowsky | godowsky | | R
Nikolai Medtner | medtner, metner | | R
!Anton Rubinstein | rubinstein | anton | R
Isaac Albéniz | albeniz | | R
Enrique Granados | granados | enrique | R
!Josef Suk | suk | josef | R
Max Bruch | bruch | max | R
!Reynaldo Hahn | hahn | reynaldo | R
Ferruccio Busoni | busoni | |
!John Field | field | john | R
Claude Debussy | debussy | | I
Maurice Ravel | ravel | maurice | I
Erik Satie | satie | | M
Igor Stravinsky | stravinsky, strawinsky | | M
Sergei Prokofiev | prokofiev, prokofieff, prokofjew | sergei, sergey, serge | M
Dmitri Shostakovich | shostakovich, schostakowitsch, chostakovitch | | M
Béla Bartók | bartok | bela | M
Arnold Schoenberg | schoenberg, schonberg | arnold | M
!Alban Berg | berg | alban | M
Anton Webern | webern | | M
Paul Hindemith | hindemith | | M
Olivier Messiaen | messiaen | | M
Benjamin Britten | britten | benjamin | M
!Ralph Vaughan Williams | williams | vaughan | M
Gustav Holst | holst | gustav | M
Aaron Copland | copland | aaron | M
!Samuel Barber | barber | samuel | M
!Leonard Bernstein | bernstein | leonard | M
George Gershwin | gershwin | george | M
!Charles Ives | ives | charles | M
!John Cage | cage | john | M
!Philip Glass | glass | philip | M
!Steve Reich | reich | steve | M
!Arvo Pärt | part | arvo | M
Henryk Górecki | gorecki | | M
György Ligeti | ligeti | | M
Krzysztof Penderecki | penderecki | | M
Karlheinz Stockhausen | stockhausen | | M
Kaikhosru Sorabji | sorabji | | M
Federico Mompou | mompou | | M
Francis Poulenc | poulenc | | M
Darius Milhaud | milhaud | | M
Manuel de Falla | falla | manuel | M
Heitor Villa-Lobos | lobos | heitor | M
Ottorino Respighi | respighi | | M
Leoš Janáček | janacek | | M
Bohuslav Martinů | martinu | bohuslav | M
Zoltán Kodály | kodaly | | M
Carl Orff | orff | | M
Aram Khachaturian | khachaturian, chatschaturjan | | M
Dmitry Kabalevsky | kabalevsky | | M
Alfred Schnittke | schnittke | | M
Sofia Gubaidulina | gubaidulina | | M
Valentin Silvestrov | silvestrov | | M
Tigran Mansurian | mansurian | | M
John Rutter | rutter | | M
Eric Whitacre | whitacre | | M
!Max Richter | richter | max | M
Ludovico Einaudi | einaudi | | M
Ólafur Arnalds | arnalds | | M
Nils Frahm | frahm | | M
Michael Nyman | nyman | | M
!John Adams | adams | john | M
John Tavener | tavener | | M
Einojuhani Rautavaara | rautavaara | | M
Astor Piazzolla | piazzolla | | M
"""


class Person:
    __slots__ = ("name", "key", "given", "initials", "bare", "era")


_BY_SURNAME = defaultdict(list)


def _load():
    for line in KNOWN.strip().splitlines():
        parts = [p.strip() for p in line.split("|")]
        p = Person()
        p.bare = not parts[0].startswith("!")
        p.name = parts[0].lstrip("!")
        words = norm(p.name).split()
        own = [w for w in words[:-1] if w not in _PARTICLES]
        p.key = "c:" + norm(p.name)
        p.given = {g.strip() for g in parts[2].split(",") if g.strip()} or set(own)
        p.initials = "".join(w[0] for w in own)
        p.era = ERAS.get(parts[3], "") if len(parts) > 3 else ""
        for s in parts[1].split(","):
            _BY_SURNAME[s.strip()].append(p)


_load()
_role = re.compile(r"\([^)]*\)|\[[^\]]*\]")
_lead = re.compile(r"^\s*(?:arr(?:anged)?\.?\s+by|arr\.|composed\s+by|music\s+by|written\s+by|words\s+and\s+music\s+by|lyrics\s+by|by)\s+", re.I)


_suffix = {"jr", "sr", "ii", "iii", "iv"}


def split_names(text):
    """The separate people in one composer tag."""
    out = []
    for part in re.split(r"\s*;\s*|\s*/\s*|\s+&\s+|\s+and\s+", text or "", flags=re.I):
        part = _lead.sub("", _role.sub("", part)).strip(" ,.;")
        if not part:
            continue
        bits = [b.strip() for b in part.split(",") if b.strip()]
        if len(bits) == 2 and len(bits[0].split()) == 1 and known(bits[1] + " " + bits[0]) and not known(bits[1]):
            out.append(bits[1] + " " + bits[0])              # "Chopin, Frédéric"
            continue
        for b in bits:
            if norm(b) in _suffix and out:
                out[-1] += ", " + b                           # "Cornell Haynes, Jr."
            else:
                out.append(b)
    return out


def known(name):
    """The well-known composer this name stands for, or None."""
    words = norm(name).split()
    if not words:
        return None
    given = [w for w in words[:-1] if w not in _PARTICLES]
    for p in _BY_SURNAME.get(words[-1], ()):
        if not given:
            if p.bare:
                return p
            continue
        if all(len(g) == 1 for g in given):                  # initials only: "J. S. Bach"
            ini = "".join(given)
            if p.initials.startswith(ini) or ini.startswith(p.initials):
                return p
            continue
        if any(g in p.given for g in given):
            return p
    return None


def surname(name):
    """What a person is filed under: the last word of the name, without Jr., III and the like, or the number at the end of a band's name."""
    if name.endswith("Vaughan Williams"):
        return "Vaughan Williams"
    words = [w for w in re.split(r"[\s,]+", name) if w]
    while len(words) > 1 and (norm(words[-1]) in _suffix or not any(c.isalpha() for c in words[-1])):
        words.pop()
    return words[-1] if words else name


def eras_of(p):
    """The periods one entry of the index belongs to; none for anyone who is not among the well-known composers."""
    return [ERAS[c] for c in BETWEEN.get(p["name"], "")] if p["known"] and not p["era"] else [p["era"]] if p["era"] else []


def person(name):
    """(key, display name, era) for one name from a composer tag; None for 'Traditional', 'Anonymous' and the like."""
    k = norm(name)
    if k in _SKIP:
        return None
    p = known(name)
    return (p.key, p.name, p.era) if p else (k, name.strip(), "")


def credits(track):
    """Everyone credited as composer of one track: [(key, name, era, the name as written)], no repeats."""
    out, seen = [], set()
    for n in split_names(track.get("composer")):
        p = person(n)
        if p and p[0] not in seen:
            seen.add(p[0]); out.append(p + (n.strip(),))
    return out


def known_in(text, with_names=False):
    """Well-known composers named in a text such as a track's artist list (full names only, not a bare surname)."""
    out, raws = [], []
    for n in split_names(text):
        p = known(n)
        if p and all(len(w) > 1 for w in norm(n).split()[:1]) and len(norm(n).split()) >= 2 and p not in out:
            out.append(p); raws.append(n.strip())
    return list(zip(out, raws)) if with_names else out


def has_known(composer_text):
    return any(known(n) for n in split_names(composer_text))


# ---------------------------------------------------------------- the list of composers
class Index:
    """Built from the whole index in one pass (a few hundredths of a second); rebuilt when the library changes."""
    def __init__(self, db):
        from . import genres
        fam = {a["id"]: a["family"] or "" for a in db.q("SELECT id, family FROM albums")}
        size = {a["id"]: a["ntracks"] or 1 for a in db.q("SELECT id, ntracks FROM albums")}
        self.people = {}
        per_album = defaultdict(Counter)
        rows = db.q("SELECT id, album_id, title, artist, composer, duration FROM tracks WHERE composer<>'' OR album_id IN (SELECT id FROM albums WHERE family='Classical')")
        for t in rows:
            f = fam.get(t["album_id"], "")
            cr = credits(t)
            if not cr and f == "Classical":                   # no composer tag, but the composer is named as an artist: "Fryderyk Chopin; Arthur Rubinstein"
                cr = [(p.key, p.name, p.era, raw) for p, raw in known_in(t["artist"], True)]
            for key, name, era, raw in cr:
                p = self.people.get(key)
                if p is None:
                    p = self.people[key] = {"key": key, "name": name, "era": era, "known": key.startswith("c:"), "ids": [], "albums": set(), "names": Counter(),
                                            "classical": 0, "score": 0, "duration": 0.0}
                p["ids"].append(t["id"]); p["albums"].add(t["album_id"]); p["names"][raw] += 1
                p["duration"] += t["duration"] or 0
                if f == "Classical" or (p["known"] and genres.work_like(t["title"])):
                    p["classical"] += 1
                elif f == "Soundtrack":
                    per_album[t["album_id"]][key] += 1
        for aid, c in per_album.items():                      # a soundtrack counts as someone's score when they wrote at least half of it
            for key, n in c.items():
                if n >= max(2, size.get(aid, 1) / 2):
                    self.people[key]["score"] += n
        for p in self.people.values():
            if not p["known"]:
                p["name"] = p["names"].most_common(1)[0][0]
            p["n"] = len(p["ids"]); p["nalbums"] = len(p["albums"]); p["first_album"] = min(a for a in p["albums"] if a is not None) if any(a is not None for a in p["albums"]) else None
            p["is_classical"] = p["classical"] >= 1 and (p["known"] or p["classical"] * 2 >= p["n"])
            p["is_score"] = p["score"] >= 3

    def list(self, view="classical", search=None):
        """view: classical | scores (classical and soundtracks) | all. Most music first."""
        ps = [p for p in self.people.values() if view == "all" or p["is_classical"] or (view == "scores" and p["is_score"])]
        if search:
            s = norm(search)
            ps = [p for p in ps if s in norm(p["name"])]
        return sorted(ps, key=lambda p: (-(p["classical"] + (p["score"] if view != "classical" else 0)) if view != "all" else -p["n"], norm(p["name"])))

    def get(self, key):
        return self.people.get(key)

    # ---- the sets of the composers' wall; each takes the people to choose from and gives back some of them
    @staticmethod
    def letters(people):
        """[(letter, how many surnames start with it)], in the order of the albums' and artists' letters."""
        c = Counter(letter_of(surname(p["name"])) for p in people)
        return sorted(c.items(), key=lambda x: letter_order(x[0]))

    @staticmethod
    def under(people, letter):
        ps = [(norm(surname(p["name"])), norm(p["name"]), p) for p in people if letter_of(surname(p["name"])) == letter]
        return [p for _s, _n, p in sorted(ps, key=lambda x: x[:2])]

    @staticmethod
    def eras(people):
        """[(period, how many)] in order of time; '' stands for everyone whose period is not known."""
        c = Counter(e for p in people for e in (eras_of(p) or [""]))
        return [(e, c[e]) for e in list(ERAS.values()) + [""] if c[e]]

    @staticmethod
    def of_era(people, era):
        return [p for p in people if era in (eras_of(p) or [""])]

    @staticmethod
    def of_genres(people, db, include, exclude):
        """Music on an album of any of these genres, and none on an album of the ones left out (see db.genre_where)."""
        def albums(picks):
            w, a = genre_where(picks)
            return {r["id"] for r in db.q("SELECT id FROM albums WHERE " + w, a)}
        yes, no = albums(include) if include else None, albums(exclude) if exclude else set()
        return [p for p in people if (yes is None or not yes.isdisjoint(p["albums"])) and no.isdisjoint(p["albums"])]

    @staticmethod
    def loved(people, db):
        """Anyone with a hearted track, or with music on a hearted album."""
        ts, al = ({r["id"] for r in db.q(f"SELECT id FROM {t} WHERE loved IS NOT NULL")} for t in ("tracks", "albums"))
        return [p for p in people if not ts.isdisjoint(p["ids"]) or not al.isdisjoint(p["albums"])]

    @staticmethod
    def ranked(people, db, by):
        """'added' newest album first, 'recent' played last, 'played' played most. Nobody unplayed in the last two."""
        if by == "added":
            v = {r["id"]: r["added"] for r in db.q("SELECT id, added FROM albums")}
            worth = lambda p: max((v.get(a) or 0 for a in p["albums"]), default=0)
        else:
            v = {r["id"]: (r["last_played"] or 0) if by == "recent" else r["play_count"] for r in db.q("SELECT id, play_count, last_played FROM tracks WHERE play_count>0")}
            worth = lambda p: (max if by == "recent" else sum)([v[i] for i in p["ids"] if i in v] or [0])
        ps = [(-worth(p), norm(p["name"]), p) for p in people]
        return [p for w, _n, p in sorted(ps, key=lambda x: x[:2]) if w]

    def counts(self):
        return {"classical": sum(1 for p in self.people.values() if p["is_classical"]), "scores": sum(1 for p in self.people.values() if p["is_classical"] or p["is_score"]),
                "all": len(self.people)}


# ---------------------------------------------------------------- works
_part = re.compile(r"^(?P<work>.{3,}?)(?::\s+|\s+[-–—]\s+)(?P<part>(?:[IVXLC]+\.|\d+[.)]|(?:No|Nr|Var|Variation|Act|Scene|Part|Pt|Book|Tableau)\.?\s*\d).*)$")
_colon = re.compile(r"^(?P<work>.{3,}?):\s+(?P<part>\S.*)$")


def _nat(s):
    """Sort key that puts 'No. 2' before 'No. 10' and ignores accents, quotes and case."""
    return [int(x) if x.isdigit() else x for x in re.findall(r"\d+|[a-z]+", norm(s))]


def _candidate(title):
    m = _part.match(title or "") or _colon.match(title or "")
    return (m.group("work").strip(), m.group("part").strip()) if m else None


def performers(track, album_artist, composer_keys):
    """Who plays: the track's artists without the composer; the album's artists when that leaves nobody."""
    def others(text):
        out = []
        for n in split_names(text):
            p = person(n)
            if p and p[0] not in composer_keys and n not in out:
                out.append(n)
        return out
    return ", ".join(others(track.get("artist")) or others(album_artist))


def works(tracks, album_of, composer_key=None):
    """tracks: one composer's tracks. album_of: {album id: album row}. Returns the rows for the works list, in order:
    every row is a track dict with _title (what to show), _sub, _num and, on the first row of a work in several parts, _head."""
    by_run = defaultdict(list)
    for t in tracks:
        by_run[(t["album_id"], t.get("discno") or 0)].append(t)
    units = []            # (sort key, [rows])
    for (aid, _disc), ts in by_run.items():
        ts.sort(key=lambda t: (t.get("trackno") or 0, t["path"]))
        album = album_of.get(aid) or {}
        ck = {composer_key} if composer_key else set()
        i = 0
        while i < len(ts):
            c = _candidate(ts[i]["title"])
            j = i + 1
            if c:
                wkey = norm(c[0])
                while j < len(ts):
                    c2 = _candidate(ts[j]["title"])
                    if not c2 or norm(c2[0]) != wkey:
                        break
                    j += 1
            who = performers(ts[i], album.get("artist"), ck)
            where = " · ".join(x for x in (who, album.get("title")) if x)
            if c and j - i >= 2:                              # one work in several parts
                rows = []
                for n, t in enumerate(ts[i:j]):
                    r = dict(t)
                    r["_title"] = _candidate(t["title"])[1]
                    r["_sub"] = ""
                    r["_num"] = str(n + 1)
                    rows.append(r)
                dur = sum(r.get("duration") or 0 for r in rows)
                rows[0]["_head"] = {"title": c[0], "sub": where, "n": len(rows), "duration": dur}
                units.append((_nat(c[0]) + ["", 0] + _nat(album.get("title") or ""), rows))
            else:
                for t in ts[i:j]:
                    r = dict(t)
                    r["_title"] = t["title"]; r["_sub"] = where; r["_num"] = ""
                    units.append((_nat(t["title"]) + ["", 0] + _nat(album.get("title") or ""), [r]))
            i = j
    units.sort(key=lambda u: [(0, x) if isinstance(x, int) else (1, x) for x in u[0]])
    return [r for _k, rows in units for r in rows]
