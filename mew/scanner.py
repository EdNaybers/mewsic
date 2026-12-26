"""Library scan: walk the music folders, read tags of new or changed files, group tracks into albums. The library is only ever read."""
import os, stat, hashlib, re, time, threading
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from . import tags, plat
from .db import norm

DISC_DIR = re.compile(r"^(cd|disc|disk|vol|volume|side)[ ._-]*\d{1,2}\b.*$", re.I)
ART_NAMES = ("cover", "folder", "front", "album", "albumart", "albumartsmall", "thumb", "art")
NOT_MUSIC = {"$recycle.bin", "system volume information", "@eadir", "#recycle", "#snapshot"}       # what Windows and network drives keep for themselves, deleted songs among it


KERNEL = ("/proc", "/sys", "/dev")          # no drives at all, but endless webs of links
SAME_LINK = 8                               # how often one folder may be reached through links


def skip(name):
    """Folders and files that are not looked at: hidden ones, and those of the drive itself."""
    return name.startswith(".") or name.lower() in NOT_MUSIC


def _changed(then, now):
    """Has a file's date moved? On Windows, drives in the FAT formats (most USB sticks) keep local time, so every date on them jumps
    by an hour, or half of one, when the clocks change. That is not a changed file."""
    d = abs(then - now)
    return d > 1 and not (plat.WIN and (abs(d - 3600) <= 2 or abs(d - 1800) <= 2))


def _above(a, b):
    """Is folder a the same as b, or somewhere above it?"""
    return plat.inside(b, a)


def walk(dirs, stop=None, odd=None, count=False):
    """(path, mtime, size) for every audio file, the image files per directory, and the folders that could not be read.
    odd: a list that receives names that are not valid text (written in an old encoding); those files and folders are left out.
    count: only how many there are is wanted, so the files themselves are not asked for their size and date (quicker on a network drive)."""
    images = defaultdict(list)
    files = []
    unread = []
    stack = [(d, os.path.realpath(d), ()) for d in dirs if os.path.isdir(d)]      # each folder with where it really is, and the real folders that links were followed from
    linked = Counter()
    while stack:
        if stop and stop.is_set():
            break
        d, real, chain = stack.pop()
        if real in KERNEL:
            continue
        try:
            with os.scandir(d) as it:
                for e in it:
                    name = e.name
                    if skip(name):
                        continue
                    try:
                        try:
                            name.encode("utf-8")
                        except UnicodeEncodeError:
                            if odd is not None and (e.is_dir() or os.path.splitext(name)[1].lower() in tags.AUDIO_EXT):
                                odd.append(e.path)
                            continue
                        if e.is_dir(follow_symlinks=True):
                            if not e.is_symlink() and not (plat.WIN and e.is_junction()):
                                stack.append((e.path, os.path.join(real, name), chain))
                                continue
                            # A link that leads back to where we came from would be walked round and round (a game's z: drive is one, to /),
                            # and folders that all link to each other would be walked in every order there is.
                            to = os.path.realpath(e.path)
                            linked[to] += 1
                            if linked[to] <= SAME_LINK and not any(_above(to, c) for c in chain + (real,)):
                                stack.append((e.path, to, chain + (real,)))
                            continue
                        ext = os.path.splitext(name)[1].lower()
                        if ext in tags.AUDIO_EXT:
                            if count:
                                if e.is_file():
                                    files.append(None)
                                continue
                            st = e.stat()
                            if stat.S_ISREG(st.st_mode):          # not a pipe or a device that only looks like a song: reading one never ends
                                files.append((e.path, st.st_mtime, st.st_size))
                        elif ext in tags.IMG_EXT:
                            images[d].append(name)
                    except OSError:
                        continue
        except OSError:
            if os.path.basename(d) != "lost+found":       # every Linux drive has one, and only the system may look into it
                unread.append(d)
            continue
    return files, images, unread


def pick_folder_art(d, names):
    """Best cover image in a folder: known names first, otherwise the only (or largest) image."""
    if not names:
        return None
    low = {n.lower(): n for n in names}
    for base in ART_NAMES:
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            if base + ext in low:
                return os.path.join(d, low[base + ext])
    for n in names:
        if any(k in n.lower() for k in ("cover", "front", "folder")):
            return os.path.join(d, n)
    if len(names) <= 3:
        try:
            return max((os.path.join(d, n) for n in names), key=os.path.getsize)
        except OSError:
            return None
    return None


def album_root(d):
    base = os.path.basename(d)
    return os.path.dirname(d) if DISC_DIR.match(base) else d


def group_albums(rows):
    """rows: track dicts. Returns album groups. Tracks sharing a folder (disc subfolders merged) and album tag form an album."""
    first = defaultdict(list)
    for r in rows:
        root = album_root(r["dir"])
        tag = (r["album"] or "").strip()
        first[(root, norm(tag) if tag else "")].append(r)
    merged = {}
    for (root, tagkey), trs in first.items():
        tag = Counter((t["album"] or "").strip() for t in trs).most_common(1)[0][0]
        title = tag or os.path.basename(root) or "Unknown album"
        aa = Counter(t["albumartist"] for t in trs if t["albumartist"])
        if aa:
            artist = aa.most_common(1)[0][0]
        else:
            ar = Counter(t["artist"] for t in trs if t["artist"])
            if not ar:
                artist = "Unknown artist"
            elif len(ar) == 1 or ar.most_common(1)[0][1] >= 0.7 * len(trs):
                artist = ar.most_common(1)[0][0]
            else:
                artist = "Various Artists"
        key = norm(artist) + "\x1f" + (norm(title) if tag else "dir:" + root)
        g = merged.get(key)
        if g is None:
            g = merged[key] = {"key": key, "title": title, "artist": artist, "dir": root, "tracks": []}
        g["tracks"] += trs
    out = []
    for g in merged.values():
        trs = g.pop("tracks")
        years = Counter(t["year"] for t in trs if t["year"])
        genres = Counter(t["genre"].split(";")[0].strip() for t in trs if t["genre"])
        g.update(year=years.most_common(1)[0][0] if years else 0, genre=genres.most_common(1)[0][0] if genres else "",
                 ntracks=len(trs), duration=sum(t["duration"] or 0 for t in trs), added=max(t["added"] or 0 for t in trs),
                 track_ids=[t["id"] for t in trs], art_track=next((t["path"] for t in trs if t["has_art"]), None),
                 dirs=sorted({t["dir"] for t in trs}))
        out.append(g)
    return out


def root_of(path, roots):
    """The music folder a file belongs to (the innermost one, where one music folder lies inside another), or ''."""
    best = ""
    for r in roots:
        if path.startswith(r) and len(r) > len(best):
            best = r
    return best


def keep_back(have, seen, gone, roots, arrived=()):
    """Which of the tracks that were not found this time stay in the index all the same. have: {path: (id, mtime, size)} as
    indexed; seen: paths found now; gone: ids not found; roots: the music folders, each ending in a separator; arrived:
    (path, size) of the files found now that the index does not know yet. Returns (ids to keep, [folders that hold no music
    at all right now]).

    Each music folder is judged on its own. A folder that is there but holds no music at all is what a drive that is not
    connected looks like (its mount point stays behind, empty), however few tracks it had: they are all kept. So are a folder's
    missing tracks when they are more than a fifth of it and more than 200, and all missing tracks when together they are that
    large a part of the whole library. Two kinds are never kept. Tracks that are in no music folder any more: their folder
    was taken off the list in Settings, and that was the user's word. And a folder's missing tracks when nine in ten of them
    have turned up somewhere else under the same file name and size: those were moved, which no missing drive looks like."""
    had, found, lost = {}, {}, {}
    for p, v in have.items():
        r = root_of(p, roots)
        had[r] = had.get(r, 0) + 1
        if v[0] in gone:
            lost.setdefault(r, []).append((v[0], os.path.basename(p), v[2]))
    for p in seen:
        r = root_of(p, roots)
        found[r] = found.get(r, 0) + 1
    inside = sum(len(ids) for r, ids in lost.items() if r)
    whole = inside > max(200, sum(n for r, n in had.items() if r) // 5)
    pool = {}
    for p, size in arrived:
        k = (os.path.basename(p), size)
        pool[k] = pool.get(k, 0) + 1
    keep, empty = set(), []
    for r, rows in lost.items():
        if not r:
            continue
        if not (whole or not found.get(r) or len(rows) > max(200, had[r] // 5)):
            continue
        twins = 0
        for _i, name, size in rows:
            if pool.get((name, size), 0) > 0:
                pool[(name, size)] -= 1
                twins += 1
        if twins * 10 >= len(rows) * 9:
            continue                    # moved to another place in the library
        if not found.get(r):
            empty.append(r.rstrip(os.sep) or r)
        keep.update(i for i, _n, _s in rows)
    return keep, sorted(empty)


def gone_tracks(have, seen, dirs, unread):
    """(ids, music folders each ending in a separator): the indexed tracks that a look through the music folders did not
    find, as far as that says they are gone. Never a track of a music folder that is not there at all (unplugged, not
    mounted), nor one below a folder that would not open this time. A track that is in no music folder any more does count."""
    alive_roots = tuple(os.path.join(d, "") for d in dirs if os.path.isdir(d))
    all_roots = tuple(os.path.join(d, "") for d in dirs)
    unread_roots = tuple(os.path.join(d, "") for d in unread)
    gone = [v[0] for p, v in have.items() if p not in seen and (p.startswith(alive_roots) or not p.startswith(all_roots))
            and not (unread_roots and p.startswith(unread_roots))]
    return gone, all_roots


def missing_now(db, dirs, stop=None):
    """For the question before 'Forget missing tracks': what a library check told to forget would drop right now, found the
    way that check finds it. Returns {"gone": {music folder or '': how many}, "empty": [music folders that are there but hold
    no music at all], "spared": {folder: how many are missing there but stay, because the folder itself is not there or
    would not open}}, or None when it was stopped."""
    stop = stop or threading.Event()
    files, _images, unread = walk(dirs, stop, [])
    if stop.is_set():
        return None
    have = db.existing_files()
    seen = {p for p, _m, size in files if size > 0 or p in have}
    gone, roots = gone_tracks(have, seen, dirs, unread)
    gone = set(gone)
    name = lambda r: (r.rstrip(os.sep) or r) if r else ""
    out, left, spared = {}, {}, {}
    for p, v in have.items():
        r = root_of(p, roots)
        if v[0] in gone:
            out[name(r)] = out.get(name(r), 0) + 1
        elif p in seen:
            left[r] = left.get(r, 0) + 1
        else:
            spared[name(r)] = spared.get(name(r), 0) + 1
    return {"gone": out, "empty": sorted(name(r) for r in roots if name(r) in out and not left.get(r)), "spared": spared}


class Scanner:
    """Runs one scan at a time on a worker thread. progress(text) and done(summary) are called from that thread."""

    def __init__(self, db):
        self.db = db
        self.stop = threading.Event()
        self.thread = None

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, dirs, progress=None, done=None, force=False):
        """force: also drop tracks when a large part of the library is missing (asked for by hand in Settings)."""
        if self.running:
            return False
        self.force = force
        self.stop.clear()
        self.thread = threading.Thread(target=self._run, args=(list(dirs), progress or (lambda s: None), done or (lambda s: None)), daemon=True, name="scan")
        self.thread.start()
        return True

    def _run(self, dirs, progress, done):
        summary = {"added": 0, "changed": 0, "removed": 0, "total": 0, "albums": 0, "error": None, "missing_dirs": [d for d in dirs if not os.path.isdir(d)]}
        try:
            t0 = time.time()
            progress("Looking through your music folders...")
            odd = []
            files, images, unread = walk(dirs, self.stop, odd)
            summary["odd"] = [os.fsencode(p).decode("utf-8", "replace") for p in odd]
            if self.stop.is_set():
                # half a look says nothing about what is gone: change nothing (Mewsic is closing, or the scan was canceled)
                summary["error"] = "stopped"
                return done(summary)
            have = self.db.existing_files()
            files = [f for f in files if f[2] > 0 or f[0] in have]         # an empty file is not music (yet)
            first_scan = not self.db.meta("first_scan_done", False)
            todo = [(p, m, s) for p, m, s in files if p not in have or _changed(have[p][1], m) or have[p][2] != s]
            fresh = {p for p, _, _ in todo}
            if have and int(self.db.meta("tags_ver", 1) or 1) < tags.VER:          # since 2.0 covers inside MP3, M4A, Ogg and other files are seen as well
                todo += [f for f in files if f[0] not in fresh and not f[0].lower().endswith(".flac")]
            seen = {p for p, _, _ in files}
            # never drop tracks because a whole library folder is unplugged or unmounted, nor because a folder would not open this time
            gone, all_roots = gone_tracks(have, seen, dirs, unread)
            summary["unread"] = len(unread); summary["closed"] = sorted(unread)[:50]
            # Music vanishing in bulk is far more often a drive that was not ready than a real clear-out. Those tracks carry
            # loudness measurements, play counts and playlist places, so they stay until the user says otherwise (keep_back).
            if gone and not getattr(self, "force", False):
                keep, empty = keep_back(have, seen, set(gone), all_roots, [(p, s) for p, _m, s in files if p not in have])
                if keep:
                    summary["held"] = len(keep); summary["held_empty"] = empty
                    gone = [i for i in gone if i not in keep]
            # Nothing added, changed or removed, and the same cover image files as last time: the albums cannot have changed
            # either, so the regrouping (about a second of work on a large library, at every start) is skipped.
            sig = hashlib.sha1(repr(sorted((d, sorted(n)) for d, n in images.items())).encode("utf-8", "replace")).hexdigest()
            if not todo and not gone and not first_scan and not self.db.meta("regroup", False) and self.db.meta("images_sig") == sig:
                summary.update(total=len(files), albums=self.db.val("SELECT COUNT(*) FROM albums"), unchanged=True, seconds=round(time.time() - t0, 1))
                self.db.set_meta("last_scan", time.time())
                return done(summary)
            self.db.set_meta("regroup", True)      # cleared once the albums are rebuilt, so an interrupted scan is finished next time
            now = time.time()

            def one(item):
                if self.stop.is_set():
                    return None
                p, m, s = item
                t = tags.read_tags(p)
                t.update(path=p, dir=os.path.dirname(p), mtime=m, size=s, added=(min(m, now) if first_scan and m > 0 else now))       # a file dated tomorrow is not the newest for ever
                return t

            batch, n = [], 0
            with ThreadPoolExecutor(max_workers=8) as pool:
                for t in pool.map(one, todo):
                    if self.stop.is_set():
                        break
                    batch.append(t)
                    n += 1
                    if len(batch) >= 400:
                        self.db.upsert_tracks(batch); batch = []
                        progress(f"Reading tags: {n} of {len(todo)} files")
            if batch:
                self.db.upsert_tracks(batch)
            if self.stop.is_set():
                summary["error"] = "stopped"       # the next scan picks up where this one left off
                return done(summary)
            if gone:
                self.db.delete_tracks(gone)
            back = self.db.reclaim_hearts([p for p, _, _ in todo if p not in have])      # a moved or renamed file keeps its heart
            if back:
                summary["hearts_back"] = back
            summary.update(added=sum(1 for p, _, _ in todo if p not in have), changed=sum(1 for p, _, _ in todo if p in have and p in fresh), removed=len(gone), total=len(files))
            progress("Sorting tracks into albums...")
            groups = group_albums(self.db.grouping_rows())
            self.db.replace_albums(groups)
            # cover source per album: folder image, else embedded picture; fetched covers are left alone
            current = {a["id"]: a for a in self.db.albums()}
            rewritten = {p for p, _, _ in todo if p in have}        # files that changed on disk: a picture inside one may have changed with it
            for g in groups:
                a = current.get(g["id"])
                if a and a["art_src"] == "fetched" and a["art_path"] and os.path.exists(a["art_path"]):
                    continue
                art = None
                for d in [g["dir"]] + g["dirs"]:
                    art = pick_folder_art(d, images.get(d))
                    if art:
                        break
                src, path = ("folder", art) if art else (("embedded", g["art_track"]) if g["art_track"] else (None, None))
                if a and ((a["art_src"], a["art_path"]) != (src, path) or (src == "embedded" and path in rewritten)):
                    self.db.set_album_art(g["id"], src, path)
            from . import genres
            genres.apply(self.db)                  # genres follow the albums: tags, fills from the same artist, anything set by hand
            self.db.set_meta("first_scan_done", True)
            self.db.set_meta("last_scan", time.time())
            self.db.set_meta("images_sig", sig)
            self.db.set_meta("tags_ver", tags.VER)
            self.db.set_meta("regroup", False)
            summary["albums"] = len(groups)
            summary["seconds"] = round(time.time() - t0, 1)
        except Exception as e:
            import traceback; traceback.print_exc()
            summary["error"] = str(e)
        done(summary)
