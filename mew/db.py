"""SQLite library. One connection shared across threads behind a lock; rows come back as plain dicts."""
import sqlite3, threading, time, json, re, unicodedata, contextlib
from collections import Counter, defaultdict

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks(
  id INTEGER PRIMARY KEY, path TEXT UNIQUE, dir TEXT, mtime REAL, size INTEGER,
  title TEXT, artist TEXT, albumartist TEXT, album TEXT, album_id INTEGER,
  trackno INTEGER, discno INTEGER, year INTEGER, genre TEXT, composer TEXT,
  duration REAL, samplerate INTEGER, bits INTEGER, channels INTEGER, codec TEXT, bitrate INTEGER,
  added REAL, play_count INTEGER DEFAULT 0, last_played REAL, skip_count INTEGER DEFAULT 0,
  has_art INTEGER DEFAULT 0,
  lufs REAL, peak REAL, lra REAL, hist BLOB, prof BLOB, scan_ver INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS tracks_album ON tracks(album_id);
CREATE INDEX IF NOT EXISTS tracks_scan ON tracks(scan_ver);
CREATE TABLE IF NOT EXISTS albums(
  id INTEGER PRIMARY KEY, key TEXT UNIQUE, title TEXT, artist TEXT, sort TEXT, year INTEGER, genre TEXT,
  dir TEXT, ntracks INTEGER, duration REAL, added REAL, art_src TEXT, art_path TEXT, art_ver INTEGER DEFAULT 0,
  lufs REAL, peak REAL, last_played REAL, play_count INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS artist_art(name TEXT PRIMARY KEY, path TEXT, ver INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS playlists(id INTEGER PRIMARY KEY, name TEXT, kind TEXT, rule TEXT, created REAL, pos INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS playlist_items(playlist_id INTEGER, pos INTEGER, track_id INTEGER);
CREATE INDEX IF NOT EXISTS pl_items ON playlist_items(playlist_id, pos);
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS artist_genre(akey TEXT PRIMARY KEY, name TEXT, family TEXT, styles TEXT, src TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS album_genre(key TEXT PRIMARY KEY, family TEXT, styles TEXT, src TEXT, updated REAL);
CREATE TABLE IF NOT EXISTS genre_lookup(akey TEXT PRIMARY KEY, name TEXT, state TEXT, sure INTEGER DEFAULT 0, decided TEXT DEFAULT '',
  mbid TEXT, mb_name TEXT, note TEXT, family TEXT, styles TEXT, tags TEXT, albums TEXT, fetched REAL);
CREATE TABLE IF NOT EXISTS lost_hearts(key TEXT PRIMARY KEY, at REAL);
"""
SCHEMA_VER = 13          # 13 = Mewsic 1.3: hearts, genre families and styles
# columns added after 1.0; each is added to an older index when it is first opened
ADDED_COLS = (("tracks", "loved", "REAL"), ("albums", "loved", "REAL"), ("albums", "family", "TEXT DEFAULT ''"),
              ("albums", "styles", "TEXT DEFAULT ''"), ("albums", "gsrc", "TEXT DEFAULT ''"),
              ("albums", "art_sig", "TEXT"))            # 2.4.2: size and date of the picture that is the cover, to see when it was replaced
ADDED_INDEXES = ("CREATE INDEX IF NOT EXISTS albums_family ON albums(family)", "CREATE INDEX IF NOT EXISTS albums_artist ON albums(artist)",
                 "CREATE INDEX IF NOT EXISTS tracks_loved ON tracks(loved) WHERE loved IS NOT NULL",
                 # which playlists a track is in: asked at every start of a track (the sign beside the heart) and for every track
                 # that leaves the library. Without it each of those read through every entry of every playlist.
                 "CREATE INDEX IF NOT EXISTS pl_by_track ON playlist_items(track_id, playlist_id)")
TRACK_COLS = ("path dir mtime size title artist albumartist album trackno discno year genre composer duration "
              "samplerate bits channels codec bitrate added has_art").split()
TRACK_SELECT = ("id, path, dir, title, artist, albumartist, album, album_id, trackno, discno, year, genre, composer, duration, "
                "samplerate, bits, channels, codec, bitrate, added, play_count, last_played, lufs, peak, lra, scan_ver, loved")
ALBUM_ORDERS = {
    "artist": "sort COLLATE NOCASE, year, title COLLATE NOCASE",
    "title": "title COLLATE NOCASE",
    "year": "year DESC, sort COLLATE NOCASE",
    "newest": "added DESC",
    "played": "play_count DESC, last_played DESC",
    "recent": "last_played DESC",
    "random": "RANDOM()",
}


def norm(s):
    s = unicodedata.normalize("NFKD", s or "").casefold()
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", s)).strip()


def sort_name(s):
    n = (s or "").strip()
    return re.sub(r"^(the|a|an)\s+", "", n, flags=re.I) or n


def letter_of(s):
    """The letter a name is filed under: its first character without accents, upper case; '#' for digits and signs."""
    for c in unicodedata.normalize("NFKD", (s or "").strip()):
        if unicodedata.combining(c) or c.isspace():
            continue
        return c.upper() if c.isalpha() else "#"
    return "#"


def letter_order(letter):
    return (2, letter) if letter == "#" else ((0, letter) if letter.isascii() else (1, letter))


def heart_key(t):
    """What a hearted track is remembered by when its file goes away."""
    return "\x1f".join(norm(t.get(k) or "") for k in ("artist", "album", "title"))


def holds(text):
    """The pattern for 'has this in it', for LIKE ? ESCAPE '\\'. The signs % and _ stand for themselves: in a LIKE they mean
    'anything', and a search for 100% found everything with 100 in it."""
    return "%" + text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def title_key(key):
    """The artist and the title in an album's key, without what tells two copies of it apart (see scanner.group_albums)."""
    return "\x1f".join(key.split("\x1f")[:2])


def same_albums(groups, old, came, left):
    """Which album of before (old: {id: row}) is which of these groups? {place in the list of groups: id}.
    came: for every group, how many of its songs come from which album. left: how many songs each album of before still has.
    The songs decide. A name can pass to another album, as when the first of two copies is deleted, or two trade titles."""
    by_key, wishes, got = {o["key"]: a for a, o in old.items()}, [], {}
    for g, c in zip(groups, came):
        # A group would be the album that had its name, if any of its songs are from there; or else the one that is the bigger
        # part of it, and has the bigger part of its songs here.
        own = by_key.get(g["key"])
        wishes.append(sorted((a == own, many, a) for a, many in c.items() if a == own or 2 * many > max(left[a], len(g["track_ids"]))))
    ask = list(range(len(groups)))
    while ask:
        n = ask.pop()
        while wishes[n]:
            own, many, a = wishes[n].pop()
            if a not in got or (many, own) > got[a][:2]:        # where two want the same one, it is the one with more of its songs
                if a in got:
                    ask.append(got[a][2])
                got[a] = (many, own, n)
                break
    same = {n: a for a, (_many, _own, n) in got.items()}
    # The songs say nothing when every file was replaced by another one. Then the name does, or else the artist with the title,
    # or else the folder: where one album went and one came, and not more, it is the same one.
    for look in (lambda x: x["key"], lambda x: title_key(x["key"]), lambda x: x["dir"]):
        went, arrived, there = defaultdict(list), defaultdict(list), set(same.values())
        for a, o in old.items():
            if a not in there:
                went[look(o)].append(a)
        for n, g in enumerate(groups):
            if n not in same:
                arrived[look(g)].append(n)
        same.update((ns[0], went[k][0]) for k, ns in arrived.items() if len(ns) == len(went.get(k, ())) == 1)
    return same


def genre_where(genre, col=""):
    """SQL for 'this album is of that genre'. A plain name may be a family (Metal) or a style (Doom Metal). A list is any of
    several exact picks: 'f:Metal' a family, 's:Metal/Doom Metal' one style inside it, 'x:none' no genre yet, 'x:guess' guessed
    classical, 'x:artist' filled in from the artist's other albums."""
    if isinstance(genre, (list, tuple)):
        fams, out, args = [], [], []
        src = {"x:none": ("",), "x:guess": ("guess",), "x:artist": ("artist", "artist1")}
        for k in genre:
            if k.startswith("f:"):
                fams.append(k[2:])
            elif k.startswith("s:"):
                fam, _, st = k[2:].partition("/")
                out.append(f"({col}family=? AND ('; ' || {col}styles || '; ') LIKE ? ESCAPE '\\')")
                args += [fam, holds(f"; {st}; ")]
            elif k in src:
                if k == "x:none":
                    out.append(f"{col}family=''")
                else:
                    out.append(f"{col}gsrc IN ({','.join('?' * len(src[k]))})"); args += src[k]
        if fams:
            out.insert(0, f"{col}family IN ({','.join('?' * len(fams))})"); args = fams + args
        return "(" + (" OR ".join(out) or "0") + ")", args
    return f"({col}family=? COLLATE NOCASE OR ('; ' || {col}styles || '; ') LIKE ? ESCAPE '\\')", [genre, holds(f"; {genre}; ")]


class Database:
    def __init__(self, path):
        self.lock = threading.RLock()
        self._tx = False            # inside tx(): a transaction is open (always with the lock held)
        self.con = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.con.row_factory = sqlite3.Row
        try:
            self._open()
        except BaseException:
            self.con.close()            # (Windows cannot remove a file that is still open)
            raise

    def _open(self):
        with self.lock:
            self.con.execute("PRAGMA journal_mode=WAL")
            self.con.execute("PRAGMA synchronous=NORMAL")
            self.opened_ver = self.con.execute("PRAGMA user_version").fetchone()[0]
            self.con.create_function("letter", 1, letter_of, deterministic=True)
            self.con.executescript(SCHEMA)
            for table, col, decl in ADDED_COLS:
                if col not in {r[1] for r in self.con.execute(f"PRAGMA table_info({table})")}:
                    self.con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
            for sql in ADDED_INDEXES:
                self.con.execute(sql)
            if self.opened_ver < SCHEMA_VER:
                self.con.execute(f"PRAGMA user_version={SCHEMA_VER}")

    # ---- plumbing
    def close(self):
        """Tidy up on the way out: refresh the query planner's notes if they are stale and fold the write-ahead log back into
        the main file. (The connection itself is left for the process to drop: a background job may still be finishing.)"""
        with self.lock:
            try:
                self.con.execute("PRAGMA optimize")
                self.con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error as e:
                print("library close:", e)

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.con.execute(sql, args).fetchall()]

    def q1(self, sql, args=()):
        r = self.q(sql, args)
        return r[0] if r else None

    def val(self, sql, args=()):
        with self.lock:
            r = self.con.execute(sql, args).fetchone()
            return r[0] if r else None

    def x(self, sql, args=()):
        with self.lock:
            return self.con.execute(sql, args)

    def many(self, sql, rows):
        with self.tx() as con:
            con.executemany(sql, rows)

    @contextlib.contextmanager
    def tx(self):
        """Several writes that stand or fall together: `with db.tx() as con:` and then con.execute(...). If anything in the
        block fails, nothing of it is kept, and no other thread reads or writes in between. One inside another is part of
        the outer one."""
        with self.lock:
            if self._tx:
                yield self.con
                return
            self.con.execute("BEGIN IMMEDIATE")
            self._tx = True
            try:
                yield self.con
                self.con.execute("COMMIT")
            except BaseException:
                try:
                    self.con.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
            finally:
                self._tx = False

    def meta(self, key, default=None):
        v = self.val("SELECT value FROM meta WHERE key=?", (key,))
        return default if v is None else json.loads(v)

    def set_meta(self, key, value):
        self.x("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)", (key, json.dumps(value)))

    # ---- scanning
    def existing_files(self):
        with self.lock:
            return {r[0]: (r[1], r[2], r[3]) for r in self.con.execute("SELECT path, id, mtime, size FROM tracks")}

    def upsert_tracks(self, rows):
        cols = ",".join(TRACK_COLS)
        sets = ",".join(f"{c}=excluded.{c}" for c in TRACK_COLS if c not in ("path", "added"))
        # a changed file gets re-measured: its loudness data is cleared. One that is only read again keeps it.
        same = "abs(tracks.mtime - excluded.mtime) <= 1 AND tracks.size = excluded.size"
        keep = ", ".join(f"{c}=CASE WHEN {same} THEN tracks.{c} ELSE {empty} END" for c, empty in (("lufs", "NULL"), ("peak", "NULL"), ("lra", "NULL"), ("hist", "NULL"), ("prof", "NULL"), ("scan_ver", "0")))
        # A number that a track once had is never given to another one: the queue, its Undo and the session know tracks by it.
        # (Left to itself, SQLite hands the highest number out again as soon as the track that had it is gone.)
        free = "(SELECT MAX(COALESCE((SELECT MAX(id) FROM tracks), 0), COALESCE((SELECT CAST(value AS INTEGER) FROM meta WHERE key='top_id'), 0)) + 1)"
        sql = (f"INSERT INTO tracks(id,{cols}) VALUES({free},{','.join('?' * len(TRACK_COLS))}) "
               f"ON CONFLICT(path) DO UPDATE SET {sets}, {keep}")
        with self.tx() as con:
            # the loudness of an album is that of its songs: with another song in one's place it says nothing any more
            con.executemany("UPDATE albums SET lufs=NULL, peak=NULL WHERE id=(SELECT album_id FROM tracks WHERE path=? AND (abs(mtime-?)>1 OR size<>?))",
                            [(r.get("path"), r.get("mtime"), r.get("size")) for r in rows])
            con.executemany(sql, [tuple(r.get(c) for c in TRACK_COLS) for r in rows])

    def delete_tracks(self, ids):
        ids = list(ids)
        # A heart on a track that vanishes is remembered by artist, album and title, so a file that was only moved or renamed
        # gets its heart back when it turns up again (see reclaim_hearts).
        lost = []
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            lost += self.q(f"SELECT artist, album, title, loved FROM tracks WHERE loved IS NOT NULL AND id IN ({','.join('?' * len(chunk))})", chunk)
        with self.tx() as con:              # a track never goes without its places in playlists going too, or the other way round
            if lost:
                con.executemany("INSERT OR REPLACE INTO lost_hearts(key, at) VALUES(?,?)", [(heart_key(t), t["loved"]) for t in lost])
            self.set_meta("top_id", max(con.execute("SELECT COALESCE(MAX(id), 0) FROM tracks").fetchone()[0], int(self.meta("top_id", 0) or 0)))       # (see upsert_tracks)
            con.executemany("UPDATE albums SET lufs=NULL, peak=NULL WHERE id=(SELECT album_id FROM tracks WHERE id=?)", [(i,) for i in ids])
            con.executemany("DELETE FROM tracks WHERE id=?", [(i,) for i in ids])
            con.executemany("DELETE FROM playlist_items WHERE track_id=?", [(i,) for i in ids])

    def reclaim_hearts(self, paths):
        """Give newly added files the hearts their earlier copies had. Returns how many came back."""
        if not paths or not self.val("SELECT COUNT(*) FROM lost_hearts"):
            return 0
        lost = {r["key"]: r["at"] for r in self.q("SELECT key, at FROM lost_hearts")}
        back = []
        paths = list(paths)
        for i in range(0, len(paths), 500):
            chunk = paths[i:i + 500]
            for t in self.q(f"SELECT id, artist, album, title FROM tracks WHERE loved IS NULL AND path IN ({','.join('?' * len(chunk))})", chunk):
                k = heart_key(t)
                if k in lost:
                    back.append((lost.pop(k), t["id"], k))
        if back:
            self.many("UPDATE tracks SET loved=? WHERE id=?", [(at, tid) for at, tid, _k in back])
            self.many("DELETE FROM lost_hearts WHERE key=?", [(k,) for _a, _t, k in back])
        return len(back)

    def grouping_rows(self):
        return self.q("SELECT id, path, dir, album, albumartist, artist, year, genre, duration, added, has_art, discno, trackno FROM tracks")

    def set_discs(self, pairs):
        """pairs: [(the number of the disc, track id)]"""
        self.many("UPDATE tracks SET discno=? WHERE id=?", pairs)

    def replace_albums(self, groups):
        """groups: all albums as they are now, list of dict(key,title,artist,year,genre,dir,ntracks,duration,added,track_ids).
        One that was there before (see same_albums) keeps its id, and with it its heart, its plays, a cover that was fetched
        for it and a genre it was given by hand."""
        with self.lock:
            old = {r["id"]: r for r in self.q("SELECT * FROM albums")}
            songs = {r["id"]: r for r in self.q("SELECT id, album_id, play_count, last_played FROM tracks")}
            left, plays = Counter(), Counter()          # of every album of before: how many of its songs are there, and their plays
            for s in songs.values():
                left[s["album_id"]] += 1; plays[s["album_id"]] += s["play_count"] or 0
            came = [Counter(a for a in (songs[t]["album_id"] for t in g["track_ids"]) if a in old) for g in groups]
            same = same_albums(groups, old, came, left)
            there = set(same.values())
            by_hand = {r["key"]: r for r in self.q("SELECT * FROM album_genre")}
            con = self.con
            con.execute("BEGIN")
            try:
                con.executemany("DELETE FROM albums WHERE id=?", [(a,) for a in old if a not in there])
                renamed = [(old[a]["key"],) for n, a in same.items() if old[a]["key"] != groups[n]["key"]]
                con.executemany("UPDATE albums SET key=NULL WHERE key=?", renamed)          # (all of them first: two can trade their names)
                con.executemany("DELETE FROM album_genre WHERE key=?", renamed)
                for n, g in enumerate(groups):
                    aid, ts = same.get(n), [songs[t] for t in g["track_ids"]]
                    was = old.get(aid)
                    vals = (g["key"], g["title"], g["artist"], sort_name(g["artist"]), g["year"], g["dir"], g["ntracks"], g["duration"], g["added"])
                    if was:
                        con.execute("UPDATE albums SET key=?, title=?, artist=?, sort=?, year=?, dir=?, ntracks=?, duration=?, added=? WHERE id=?", vals + (aid,))
                    else:
                        aid = con.execute("INSERT INTO albums(key,title,artist,sort,year,dir,ntracks,duration,added,genre) VALUES(?,?,?,?,?,?,?,?,?,'')", vals).lastrowid
                    g["id"] = aid
                    before = [was] if was else []           # whose heart and genre it has
                    if not was or not came[n][aid] == left[aid] == len(ts):
                        # Songs came or went. An album that they were a part of until now counts as well, when it is gone and most
                        # of it is here, or when this is another copy of it: what it was given was given to these songs, too.
                        before += [old[a] for a, many in came[n].most_common() if a != aid and
                                   (2 * many >= left[a] if a not in there else not was and title_key(old[a]["key"]) == title_key(g["key"]))]
                        con.executemany("UPDATE tracks SET album_id=? WHERE id=?", [(aid, s["id"]) for s in ts if s["album_id"] != aid])
                        # Plays go with their songs; those of songs that were deleted stay with the album.
                        count, last = sum(s["play_count"] or 0 for s in ts), max(s["last_played"] or 0 for s in ts)
                        if was:
                            count += max(0, (was["play_count"] or 0) - plays[aid])
                            if came[n][aid] == left[aid] or (count and not last):
                                last = max(last, was["last_played"] or 0)
                        # (its loudness is worked out anew from the songs it has now, see loudness.sum_up)
                        con.execute("UPDATE albums SET loved=?, play_count=?, last_played=?, lufs=NULL, peak=NULL WHERE id=?",
                                    (next((o["loved"] for o in before if o["loved"]), None), count, last or None, aid))
                    hand = next((by_hand[k] for k in ([] if was else [g["key"]]) + [o["key"] for o in before] if k in by_hand), None)
                    if hand and hand["key"] != g["key"]:
                        con.execute("INSERT OR REPLACE INTO album_genre(key, family, styles, src, updated) VALUES(?,?,?,?,?)", (g["key"], hand["family"], hand["styles"], hand["src"], hand["updated"]))
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

    # ---- browsing
    def counts(self):
        return {"tracks": self.val("SELECT COUNT(*) FROM tracks"), "albums": self.val("SELECT COUNT(*) FROM albums"),
                "artists": self.val("SELECT COUNT(DISTINCT artist) FROM albums"),
                "scanned": self.val("SELECT COUNT(*) FROM tracks WHERE scan_ver>0"),
                "duration": self.val("SELECT SUM(duration) FROM tracks") or 0}

    def albums(self, order="artist", artist=None, genre=None, search=None, limit=None, family=None, style=None, loved=False, source=None,
               letter=None, decade=None, hires=False, never=False, ids=None, exclude_genre=None):
        """genre: a family or a style by name, or a list of picks (see genre_where), any of which will do. exclude_genre: the same, none of which may apply. family: exactly that family ('' = albums with no genre yet). style: one style.
        letter: the letter the artist is filed under. decade: 1990 for the 1990s, 0 for albums without a year. hires: has 24-bit tracks.
        never: not played yet. ids: exactly these albums."""
        where, args = [], []
        if artist is not None:
            where.append("artist=?"); args.append(artist)
        if ids is not None:
            where.append(f"id IN ({','.join(str(int(i)) for i in ids) or 'NULL'})")
        if letter:
            where.append("letter(sort)=?"); args.append(letter)
        if decade is not None:
            if decade:
                where.append("year>=? AND year<?"); args += [int(decade), int(decade) + 10]
            else:
                where.append("(year IS NULL OR year<1000)")
        if hires:
            where.append("id IN (SELECT album_id FROM tracks WHERE bits>=24)")
        if never:
            where.append("(play_count IS NULL OR play_count=0)")
        if genre:
            w, a = genre_where(genre); where.append(w); args += a
        if exclude_genre:
            w, a = genre_where(exclude_genre); where.append("NOT " + w); args += a
        if family is not None:
            where.append("family=?"); args.append(family)
        if style:
            where.append("('; ' || styles || '; ') LIKE ? ESCAPE '\\'"); args.append(holds(f"; {style}; "))
        if loved:
            where.append("loved IS NOT NULL")
        if source:
            where.append(f"gsrc IN ({','.join('?' * len(source))})"); args += list(source)
        if search:
            where.append("(title LIKE ? ESCAPE '\\' OR artist LIKE ? ESCAPE '\\')"); args += [holds(search)] * 2
        if order in ("played", "recent"):
            where.append("play_count>0")
        sql = "SELECT * FROM albums" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY " + ALBUM_ORDERS.get(order, ALBUM_ORDERS["artist"])
        if limit:
            sql += f" LIMIT {int(limit)}"
        return self.q(sql, args)

    def album(self, aid):
        return self.q1("SELECT * FROM albums WHERE id=?", (aid,))

    def album_tracks(self, aid):
        return self.q(f"SELECT {TRACK_SELECT} FROM tracks WHERE album_id=? ORDER BY discno, trackno, path", (aid,))

    ARTIST_ORDERS = {"name": "a.sort COLLATE NOCASE", "played": "plays DESC, last_played DESC", "recent": "last_played DESC", "newest": "added DESC", "random": "RANDOM()"}

    def artists(self, search=None, letter=None, family=None, loved=False, order="name", limit=None, names=None, genre=None, exclude_genre=None):
        """One row per album artist. letter: filed under that letter. family: has albums of that genre family.
        genre: a list of picks (see genre_where): has an album of any of them. exclude_genre: has no album of any of these. loved: has a hearted album or track.
        order 'played' and 'recent' leave out artists never played. Each row carries 'cover': the album whose cover stands for the artist."""
        where, args, having, hargs = [], [], [], []
        if search:
            where.append("a.artist LIKE ? ESCAPE '\\'"); args.append(holds(search))
        if letter:
            where.append("letter(a.sort)=?"); args.append(letter)
        if names is not None:
            where.append(f"a.artist IN ({','.join('?' * len(names)) or 'NULL'})"); args += list(names)
        if family:
            having.append("SUM(CASE WHEN a.family=? THEN 1 ELSE 0 END)>0"); hargs.append(family)
        if genre:
            w, a = genre_where(genre, "a."); having.append(f"SUM(CASE WHEN {w} THEN 1 ELSE 0 END)>0"); hargs += a
        if exclude_genre:
            w, a = genre_where(exclude_genre, "a."); having.append(f"SUM(CASE WHEN {w} THEN 1 ELSE 0 END)=0"); hargs += a
        if loved:
            having.append("(SUM(CASE WHEN a.loved IS NOT NULL THEN 1 ELSE 0 END)>0 OR a.artist IN (SELECT b.artist FROM tracks t JOIN albums b ON b.id=t.album_id WHERE t.loved IS NOT NULL))")
        if order in ("played", "recent"):
            having.append("SUM(a.play_count)>0")
        sql = ("SELECT a.artist AS name, COUNT(*) AS nalbums, SUM(a.ntracks) AS ntracks, MIN(a.id) AS first_album, "
               "MIN(CASE WHEN a.art_src IS NOT NULL THEN a.id END) AS cover_id, SUM(a.play_count) AS plays, MAX(a.last_played) AS last_played, MAX(a.added) AS added, "
               "(SELECT path FROM artist_art x WHERE x.name=a.artist) AS art_path, (SELECT ver FROM artist_art x WHERE x.name=a.artist) AS art_ver "
               "FROM albums a " + ("WHERE " + " AND ".join(where) + " " if where else "") + "GROUP BY a.artist "
               + ("HAVING " + " AND ".join(having) + " " if having else "") + "ORDER BY " + self.ARTIST_ORDERS.get(order, self.ARTIST_ORDERS["name"]))
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = self.q(sql, args + hargs)
        ids = [r["cover_id"] for r in rows if r["cover_id"]]
        covers = {}
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            covers.update({c["id"]: c for c in self.q(f"SELECT id, art_src, art_path, art_ver FROM albums WHERE id IN ({','.join(str(int(x)) for x in chunk)})")})
        for r in rows:
            r["cover"] = covers.get(r["cover_id"])
        return rows

    def artist_cover_album(self, name):
        """The album whose cover stands for an artist that has no picture of their own (their earliest album that has one)."""
        return self.q1("SELECT id, art_src, art_path, art_ver FROM albums WHERE artist=? AND art_src IS NOT NULL ORDER BY id LIMIT 1", (name,))

    def letters(self, artists=False):
        """[(letter, how many albums or artists are filed under it)], A to Z, then other alphabets, then '#' for digits and signs."""
        sql = "SELECT letter(sort) AS l, COUNT(" + ("DISTINCT artist" if artists else "*") + ") AS n FROM albums GROUP BY l"
        return sorted(((r["l"], r["n"]) for r in self.q(sql)), key=lambda x: letter_order(x[0]))

    def decades(self):
        """[(decade, albums)], newest first; decade 0 collects the albums without a year."""
        rows = self.q("SELECT CASE WHEN year IS NULL OR year<1000 THEN 0 ELSE (year/10)*10 END AS d, COUNT(*) AS n FROM albums GROUP BY d")
        return sorted(((r["d"], r["n"]) for r in rows), key=lambda x: (x[0] == 0, -x[0]))

    def random_ids(self, n=12, artists=False):
        """n albums (ids) or artists (names) picked at random."""
        if artists:
            return [r["artist"] for r in self.q("SELECT artist FROM albums GROUP BY artist ORDER BY RANDOM() LIMIT ?", (n,))]
        return [r["id"] for r in self.q("SELECT id FROM albums ORDER BY RANDOM() LIMIT ?", (n,))]

    def cover_sources(self):
        """Every album that has a cover: what the background run needs to make the small copies."""
        return self.q("SELECT id, art_src, art_path, art_ver FROM albums WHERE art_src IS NOT NULL ORDER BY sort COLLATE NOCASE, year")

    def genres(self):
        """Every family and style that has albums, as one flat list (families first), for pickers."""
        fams = self.families()
        return fams + [s for f in fams for s in self.styles(f["name"])]

    def families(self):
        return self.q("SELECT family AS name, COUNT(*) AS nalbums FROM albums WHERE family<>'' GROUP BY family ORDER BY nalbums DESC, family")

    def styles(self, family=None):
        """Styles with how many albums carry each, most common first."""
        n = {}
        for r in self.q("SELECT styles FROM albums WHERE styles<>''" + (" AND family=?" if family else ""), (family,) if family else ()):
            for st in r["styles"].split("; "):
                n[st] = n.get(st, 0) + 1
        return [{"name": k, "nalbums": v} for k, v in sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))]

    def genre_sources(self):
        """How many albums got their genre from where: {'tags': n, 'artist': n, 'online': n, 'manual': n, 'guess': n, '': n}."""
        return {r["gsrc"] or "": r["n"] for r in self.q("SELECT gsrc, COUNT(*) AS n FROM albums GROUP BY gsrc")}

    def track(self, tid):
        return self.q1(f"SELECT {TRACK_SELECT} FROM tracks WHERE id=?", (tid,))

    def track_by_path(self, path):
        return self.q1(f"SELECT {TRACK_SELECT} FROM tracks WHERE path=?", (path,))

    def tracks_by_ids(self, ids):
        out = {}
        ids = list(ids)
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            for r in self.q(f"SELECT {TRACK_SELECT} FROM tracks WHERE id IN ({','.join('?' * len(chunk))})", chunk):
                out[r["id"]] = r
        return [out[i] for i in ids if i in out]

    def search_tracks(self, text, limit=300):
        like = holds(text)
        return self.q(f"SELECT {TRACK_SELECT} FROM tracks WHERE title LIKE ? ESCAPE '\\' OR artist LIKE ? ESCAPE '\\' OR album LIKE ? ESCAPE '\\' "
                      "ORDER BY artist COLLATE NOCASE, album, album_id, discno, trackno LIMIT ?", (like, like, like, limit))

    # ---- smart lists
    def smart_tracks(self, kind, n=100, genre=None, exclude_genre=None):
        where, args = ["1=1"], []
        if genre:
            w, a = genre_where(genre); where.append(f"album_id IN (SELECT id FROM albums WHERE {w})"); args += a
        if exclude_genre:
            w, a = genre_where(exclude_genre); where.append(f"album_id NOT IN (SELECT id FROM albums WHERE {w})"); args += a
        order = {"random": "RANDOM()", "newest": "added DESC, album_id, discno, trackno", "recent": "last_played DESC", "most": "play_count DESC, last_played DESC",
                 "never": "RANDOM()", "forgotten": "last_played ASC"}[kind]
        if kind in ("recent", "most", "forgotten"):
            where.append("play_count>0")
        if kind == "never":
            where.append("play_count=0")
        return self.q(f"SELECT {TRACK_SELECT} FROM tracks WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ?", args + [n])

    def random_albums(self, n=5, genre=None, exclude_genre=None, min_tracks=2, exclude_ids=()):
        where, args = ["ntracks>=?"], [min_tracks]
        if genre:
            w, a = genre_where(genre); where.append(w); args += a
        if exclude_genre:
            w, a = genre_where(exclude_genre); where.append("NOT " + w); args += a
        if exclude_ids:
            where.append(f"id NOT IN ({','.join(str(int(i)) for i in exclude_ids)})")
        rows = self.q(f"SELECT * FROM albums WHERE {' AND '.join(where)} ORDER BY RANDOM() LIMIT ?", args + [n])
        if not rows and min_tracks > 1:
            return self.random_albums(n, genre, exclude_genre, 1, exclude_ids)
        return rows

    # ---- hearts
    def set_loved(self, kind, id_, on):
        """kind: 'track' or 'album'. Returns the time stored (None when the heart was removed)."""
        at = time.time() if on else None
        self.x(f"UPDATE {'albums' if kind == 'album' else 'tracks'} SET loved=? WHERE id=?", (at, id_))
        return at

    def loved_counts(self):
        return {"tracks": self.val("SELECT COUNT(*) FROM tracks WHERE loved IS NOT NULL"), "albums": self.val("SELECT COUNT(*) FROM albums WHERE loved IS NOT NULL")}

    def loved_tracks(self, genre=None, exclude_genre=None):
        """Hearted tracks and every track of a hearted album, newest heart first; a hearted album stays together in track order."""
        where, args = ["1=1"], []
        if genre:
            w, a = genre_where(genre); where.append(f"album_id IN (SELECT id FROM albums WHERE {w})"); args += a
        if exclude_genre:
            w, a = genre_where(exclude_genre); where.append(f"album_id NOT IN (SELECT id FROM albums WHERE {w})"); args += a
        albums = {r["id"]: r["loved"] for r in self.q("SELECT id, loved FROM albums WHERE loved IS NOT NULL")}
        rows = self.q(f"SELECT {TRACK_SELECT} FROM tracks WHERE (loved IS NOT NULL OR album_id IN (SELECT id FROM albums WHERE loved IS NOT NULL)) AND {' AND '.join(where)} "
                      "ORDER BY album_id, discno, trackno, path", args)
        units = {}
        for t in rows:
            if t["album_id"] in albums:
                units.setdefault(("a", t["album_id"]), [albums[t["album_id"]], []])[1].append(t)
            else:
                units[("t", t["id"])] = [t["loved"], [t]]
        return [t for _when, ts in sorted(units.values(), key=lambda u: -(u[0] or 0)) for t in ts]

    # ---- stats
    def mark_played(self, tid, album_id=None):
        now = time.time()
        self.x("UPDATE tracks SET play_count=play_count+1, last_played=? WHERE id=?", (now, tid))
        if album_id:
            self.x("UPDATE albums SET play_count=play_count+1, last_played=? WHERE id=?", (now, album_id))

    def mark_skipped(self, tid):
        self.x("UPDATE tracks SET skip_count=skip_count+1 WHERE id=?", (tid,))

    # ---- loudness
    def loudness_todo(self, ver, limit=200, first_ids=(), offset=0):
        rows = []
        if first_ids:
            ids = ",".join(str(int(i)) for i in first_ids)
            rows = self.q(f"SELECT id, path, album_id, duration, mtime, size FROM tracks WHERE scan_ver<? AND id IN ({ids})", (ver,))
        if len(rows) < limit:
            rows += self.q("SELECT id, path, album_id, duration, mtime, size FROM tracks WHERE scan_ver<? ORDER BY album_id, discno, trackno, id LIMIT ? OFFSET ?", (ver, limit, offset))
        return rows

    def loudness_left(self, ver):
        return self.val("SELECT COUNT(*) FROM tracks WHERE scan_ver<?", (ver,))

    def set_loudness(self, tid, lufs, peak, lra, hist, prof, ver, of=None):
        """of: the track as it was when measuring it began (its mtime and size). A file that was replaced since, and found by a
        library check in the meantime, is not taken for measured: False then, and nothing is written."""
        same, args = (" AND mtime IS ? AND size IS ?", (of["mtime"], of["size"])) if of is not None and "size" in of else ("", ())
        return self.x("UPDATE tracks SET lufs=?, peak=?, lra=?, hist=?, prof=?, scan_ver=? WHERE id=?" + same, (lufs, peak, lra, hist, prof, ver, tid) + args).rowcount > 0

    def set_profile(self, tid, prof, ver, was):
        """A profile that got its last point: only for a track that still has the measurement it was made from."""
        self.x("UPDATE tracks SET prof=?, scan_ver=? WHERE id=? AND scan_ver=?", (prof, ver, tid, was))

    def loudness_blobs(self, tid):
        return self.q1("SELECT lufs, peak, lra, hist, prof, scan_ver FROM tracks WHERE id=?", (tid,))

    def album_hists(self, aid):
        return self.q("SELECT id, lufs, peak, hist, scan_ver FROM tracks WHERE album_id=?", (aid,))

    def albums_to_sum(self):
        """Albums without a loudness of their own that have measured songs in them (see replace_albums)."""
        return [r["id"] for r in self.q("SELECT DISTINCT a.id FROM albums a JOIN tracks t ON t.album_id=a.id WHERE a.lufs IS NULL AND t.scan_ver>0 AND t.lufs IS NOT NULL")]

    def set_album_loudness(self, aid, lufs, peak):
        self.x("UPDATE albums SET lufs=?, peak=? WHERE id=?", (lufs, peak, aid))

    def headroom_rows(self):
        return self.q("SELECT lufs, peak FROM tracks WHERE scan_ver>0 AND lufs IS NOT NULL AND lufs>-70")

    # ---- art
    def set_album_art(self, aid, src, path, sig=None):
        """A cover's version is the moment it was set, in milliseconds: it names the small copies kept of that cover, and a
        counter that starts over could give a new album the copies of a removed one that had the same number."""
        self.x("UPDATE albums SET art_src=?, art_path=?, art_sig=?, art_ver=MAX(COALESCE(art_ver, 0) + 1, CAST((julianday('now') - 2440587.5) * 86400000 AS INTEGER)) WHERE id=?", (src, path, sig, aid))

    def note_album_art(self, aid, sig):
        """The cover is the one it was. Only what its file looks like from outside is written down, for the next look at it."""
        self.x("UPDATE albums SET art_sig=? WHERE id=?", (sig, aid))

    def set_artist_art(self, name, path):
        self.x("INSERT INTO artist_art(name,path,ver) VALUES(?,?,1) ON CONFLICT(name) DO UPDATE SET path=excluded.path, ver=ver+1", (name, path))

    # ---- playlists
    def playlists(self):
        return self.q("SELECT p.*, (SELECT COUNT(*) FROM playlist_items i WHERE i.playlist_id=p.id) AS n FROM playlists p ORDER BY pos, created")

    def playlist(self, pid):
        return self.q1("SELECT * FROM playlists WHERE id=?", (pid,))

    def create_playlist(self, name, kind="manual", rule=None):
        return self.x("INSERT INTO playlists(name,kind,rule,created,pos) VALUES(?,?,?,?,(SELECT COALESCE(MAX(pos),0)+1 FROM playlists))",
                      (name, kind, json.dumps(rule) if rule else None, time.time())).lastrowid

    def rename_playlist(self, pid, name):
        self.x("UPDATE playlists SET name=? WHERE id=?", (name, pid))

    def delete_playlist(self, pid):
        with self.tx() as con:
            con.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
            con.execute("DELETE FROM playlists WHERE id=?", (pid,))

    def playlist_track_ids(self, pid):
        with self.lock:
            return [r[0] for r in self.con.execute("SELECT track_id FROM playlist_items WHERE playlist_id=? ORDER BY pos", (pid,))]

    def set_playlist_items(self, pid, track_ids):
        """Puts this list in the place of what the playlist holds: all of it, or, if it cannot be written, nothing, and the
        playlist is as it was."""
        rows = [(pid, i, t) for i, t in enumerate(track_ids)]
        with self.tx() as con:
            con.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
            con.executemany("INSERT INTO playlist_items(playlist_id,pos,track_id) VALUES(?,?,?)", rows)

    def add_to_playlist(self, pid, track_ids):
        """At its end. Returns the position of the first one."""
        with self.tx() as con:
            start = con.execute("SELECT COALESCE(MAX(pos),-1) FROM playlist_items WHERE playlist_id=?", (pid,)).fetchone()[0] + 1
            con.executemany("INSERT INTO playlist_items(playlist_id,pos,track_id) VALUES(?,?,?)", [(pid, start + i, t) for i, t in enumerate(track_ids)])
        return start

    def take_from_playlist(self, pid, start, track_ids):
        """Takes back what add_to_playlist put in, as far as it is still where it was put."""
        self.many("DELETE FROM playlist_items WHERE playlist_id=? AND pos=? AND track_id=?", [(pid, start + i, t) for i, t in enumerate(track_ids)])

    def playlists_with(self, track_ids):
        """{playlist id: how many of these tracks are in it}"""
        ids, out = list(dict.fromkeys(track_ids)), {}
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for r in self.q(f"SELECT playlist_id AS p, COUNT(DISTINCT track_id) AS n FROM playlist_items WHERE track_id IN ({','.join('?' * len(part))}) GROUP BY playlist_id", part):
                out[r["p"]] = out.get(r["p"], 0) + r["n"]
        return out
