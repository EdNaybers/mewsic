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
            # never drop tracks because a whole library folder is unplugged or unmounted
            alive_roots = tuple(os.path.join(d, "") for d in dirs if os.path.isdir(d))
            all_roots = tuple(os.path.join(d, "") for d in dirs)
            unread_roots = tuple(os.path.join(d, "") for d in unread)       # ... nor because a folder would not open this time
            gone = [v[0] for p, v in have.items() if p not in seen and (p.startswith(alive_roots) or not p.startswith(all_roots))
                    and not (unread_roots and p.startswith(unread_roots))]
            summary["unread"] = len(unread); summary["closed"] = sorted(unread)[:50]
            # A large part of the library vanishing at once is far more often a drive that was not ready than a real clear-out.
            # Those tracks carry loudness measurements, play counts and playlist places, so they stay until the user says otherwise.
            if gone and not getattr(self, "force", False) and len(gone) > max(200, len(have) // 5):
                summary["held"] = len(gone)
                gone = []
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
