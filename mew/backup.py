"""Backups of what Mewsic itself knows: the index (loudness measurements, play counts, playlists, hearts, genres),
the settings and the queue. Music files are never part of it; they are not Mewsic's to copy.

One backup is one file, mewsic-backup-<date>_<time>.tar.gz, about 23 MB for 23,000 tracks. The index inside is a
consistent snapshot taken through SQLite's own backup interface while Mewsic keeps running, and it is checked for
damage before the file is accepted. Covers and lyrics that were fetched online are kept beside the backups as plain
copies (covers-and-lyrics/), because they are already compressed and rarely change.

When: once a day. A backup is due when the newest one is older than the last 3 AM, so a Mewsic left running makes it
in the small hours, and one that was closed makes it a minute after its next start. Mewsic's data only changes while
Mewsic runs, so no day's changes go without a copy for longer than that.
Kept: the last 7 days, then one a week for 4 more weeks, plus the three newest made before an upgrade or a restore.
"""
import os, io, json, time, shutil, sqlite3, tarfile, threading, datetime
from . import config, plat

PREFIX, SUFFIX = "mewsic-backup-", ".tar.gz"
FILES = ("settings.json", "session.json", "position.json")
KEEP_DAYS, KEEP_WEEKS, KEEP_SPECIAL, KEEP_TODAY = 7, 4, 3, 3
HOUR = 3                               # the daily backup is the first one after 3 AM
_lock = threading.Lock()


def default_folder():
    return config.BACKUPS


def configured_folder(data_dir=None):
    """The backup folder as the settings file names it, read without loading the settings (used before anything else starts)."""
    try:
        d = json.load(open(os.path.join(data_dir or config.DATA, "settings.json"), encoding="utf-8")).get("backup_dir")
    except (OSError, ValueError, AttributeError):
        d = None
    return os.path.expanduser(d) if d else default_folder()


def folder(settings=None):
    d = (settings.get("backup_dir") if settings else "") or default_folder()
    return os.path.expanduser(d)


def _when(name):
    try:
        return datetime.datetime.strptime(name[len(PREFIX):len(PREFIX) + 15], "%Y-%m-%d_%H%M").timestamp()
    except ValueError:
        return None


def _label(name):
    rest = name[len(PREFIX) + 15:-len(SUFFIX)]
    return rest.lstrip("-") or "daily"


def list_backups(d):
    """Newest first: [{path, name, when, size, label, special}]."""
    out = []
    try:
        names = os.listdir(d)
    except OSError:
        return out
    for n in names:
        if n.startswith(PREFIX) and n.endswith(SUFFIX) and _when(n) is not None:
            p = os.path.join(d, n)
            try:
                size = os.path.getsize(p)
            except OSError:
                continue
            lab = _label(n)
            out.append({"path": p, "name": n, "when": _when(n), "size": size, "label": lab, "special": lab.startswith("before")})
    return sorted(out, key=lambda b: (-b["when"], b["name"]))


def last_3am(now=None):
    t = datetime.datetime.fromtimestamp(now or time.time())
    mark = t.replace(hour=HOUR, minute=0, second=0, microsecond=0)
    if t < mark:
        mark -= datetime.timedelta(days=1)
    return mark.timestamp()


def due(d, now=None):
    """True when no backup has been made since the last 3 AM."""
    b = list_backups(d)
    return not b or b[0]["when"] < last_3am(now)


def _snapshot(src, dst):
    """A consistent copy of the index, taken while it is in use, then checked."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    try:
        t = sqlite3.connect(dst)
        try:
            s.backup(t, pages=-1)
            ok = t.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise RuntimeError(f"the copy of the index did not pass its check ({ok})")
            cols = {r[1] for r in t.execute("PRAGMA table_info(tracks)")}
            acols = {r[1] for r in t.execute("PRAGMA table_info(albums)")}
            info = {"tracks": t.execute("SELECT COUNT(*) FROM tracks").fetchone()[0], "albums": t.execute("SELECT COUNT(*) FROM albums").fetchone()[0],
                    "measured": t.execute("SELECT COUNT(*) FROM tracks WHERE lufs IS NOT NULL").fetchone()[0],
                    "playlists": t.execute("SELECT COUNT(*) FROM playlists").fetchone()[0],
                    "hearts": (t.execute("SELECT COUNT(*) FROM tracks WHERE loved IS NOT NULL").fetchone()[0] if "loved" in cols else 0)
                              + (t.execute("SELECT COUNT(*) FROM albums WHERE loved IS NOT NULL").fetchone()[0] if "loved" in acols else 0),
                    "schema": t.execute("PRAGMA user_version").fetchone()[0]}
            t.execute("PRAGMA journal_mode=DELETE")
        finally:
            t.close()
    finally:
        s.close()
    return info


def _mirror(src, dst):
    """Copy files that are new or changed; nothing is ever removed from the copy."""
    n = 0
    for root, _dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        for f in files:
            a, b = os.path.join(root, f), os.path.join(dst, rel, f)
            try:
                sa = os.stat(a)
                if not os.path.exists(b) or os.path.getsize(b) != sa.st_size or os.path.getmtime(b) < sa.st_mtime - 1:
                    os.makedirs(os.path.dirname(b), exist_ok=True)
                    shutil.copy2(a, b)
                    n += 1
            except OSError:
                continue
    return n


def make(d, label="", data_dir=None):
    """Make one backup now. Returns {path, size, seconds, tracks, albums, measured, ...}. Raises when it cannot be made."""
    data_dir = data_dir or config.DATA
    src = os.path.join(data_dir, "library.db")
    if not os.path.exists(src):
        raise RuntimeError("there is no index to back up yet")
    with _lock:
        t0 = time.time()
        os.makedirs(d, exist_ok=True)
        tmp = os.path.join(d, f".making-{os.getpid()}")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        try:
            info = _snapshot(src, os.path.join(tmp, "library.db"))
            info.update(version=config.VERSION, made=time.time(), label=label or "daily")
            stamp = time.strftime("%Y-%m-%d_%H%M")
            name = f"{PREFIX}{stamp}{'-' + label if label else ''}{SUFFIX}"
            n = 2
            while os.path.exists(os.path.join(d, name)):            # a second one in the same minute
                name = f"{PREFIX}{stamp}-{(label + '-') if label else ''}{n}{SUFFIX}"; n += 1
            part = os.path.join(d, name + ".part")
            with tarfile.open(part, "w:gz", compresslevel=6) as tar:
                blob = json.dumps(info, indent=1).encode()         # the note goes first, so it can be read without unpacking the rest
                ti = tarfile.TarInfo("info.json"); ti.size = len(blob); ti.mtime = int(time.time())
                tar.addfile(ti, io.BytesIO(blob))
                tar.add(os.path.join(tmp, "library.db"), arcname="library.db")
                for f in FILES:
                    p = os.path.join(data_dir, f)
                    if os.path.exists(p):
                        tar.add(p, arcname=f)
            with tarfile.open(part, "r:gz") as tar:                 # read it back before trusting it
                names = tar.getnames()
                if "library.db" not in names or tar.getmember("library.db").size != os.path.getsize(os.path.join(tmp, "library.db")):
                    raise RuntimeError("the backup file did not read back correctly")
            plat.replace(part, os.path.join(d, name))
            kept = 0
            for sub in ("art", "lyrics"):
                if os.path.isdir(os.path.join(data_dir, sub)):
                    kept += _mirror(os.path.join(data_dir, sub), os.path.join(d, "covers-and-lyrics", sub))
            info.update(path=os.path.join(d, name), name=name, size=os.path.getsize(os.path.join(d, name)), seconds=round(time.time() - t0, 2), copied=kept)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
            for f in os.listdir(d):
                if f.endswith(".part") and f.startswith(PREFIX):
                    try:
                        os.remove(os.path.join(d, f))
                    except OSError:
                        pass
        info["pruned"] = prune(d)
        return info


def prune(d, now=None):
    """Thin out old backups by the keeping rule. Returns the names removed."""
    now = now or time.time()
    allb = list_backups(d)
    special = [b for b in allb if b["special"]]
    normal = [b for b in allb if not b["special"]]
    keep = {b["name"] for b in special[:KEEP_SPECIAL]}
    by_day = {}
    for b in normal:                                   # newest first, so the first seen of a day is that day's newest
        by_day.setdefault(time.strftime("%Y-%m-%d", time.localtime(b["when"])), []).append(b)
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    days = sorted(by_day, reverse=True)
    weeks = []
    for i, day in enumerate(days):
        bs = by_day[day]
        if i < KEEP_DAYS:
            keep.update(b["name"] for b in (bs[:KEEP_TODAY] if day == today else bs[:1]))
            continue
        wk = datetime.date.fromisoformat(day).isocalendar()[:2]
        if wk not in weeks and len(weeks) < KEEP_WEEKS:
            weeks.append(wk)
            keep.add(bs[0]["name"])
    gone = []
    for b in allb:
        if b["name"] not in keep:
            try:
                os.remove(b["path"]); gone.append(b["name"])
            except OSError:
                pass
    return gone


def info(path):
    """What a backup holds, read from the note at its very start (quick: the index itself is not unpacked)."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            m = tar.next()
            if m is not None and m.name == "info.json":
                return json.load(tar.extractfile(m))
    except Exception:
        pass
    return {}


def before_upgrade(data_dir=None, d=None, schema_ver=0, label="before-upgrade"):
    """Called at start-up, before the index is opened: when a newer Mewsic is about to change the index's layout, keep a copy
    of it as it was. Returns the backup's info, or None when there was nothing to do."""
    data_dir = data_dir or config.DATA
    src = os.path.join(data_dir, "library.db")
    if not os.path.exists(src):
        return None
    try:
        c = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=10)
        try:
            ver = c.execute("PRAGMA user_version").fetchone()[0]
            has = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='tracks'").fetchone()[0] and c.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
        finally:
            c.close()
        if ver >= schema_ver or not has:
            return None
        return make(d or default_folder(), label, data_dir)
    except Exception as e:
        print("backup before upgrade:", type(e).__name__, e)
        return None


# ---------------------------------------------------------------- restore
PENDING = "restore-pending"


def prepare_restore(path, data_dir=None, with_settings=False):
    """Unpack a backup next to the live data and check it. Nothing live is touched: the swap happens at the next start
    (apply_pending), before the index is opened. Returns the backup's info."""
    data_dir = data_dir or config.DATA
    stage = os.path.join(data_dir, PENDING + ".tmp")
    shutil.rmtree(stage, ignore_errors=True)
    os.makedirs(stage)
    try:
        with tarfile.open(path, "r:gz") as tar:
            wanted = ["library.db"] + (list(FILES) if with_settings else ["session.json", "position.json"])
            for m in tar.getmembers():
                if m.name in wanted and m.isfile():
                    with tar.extractfile(m) as f, open(os.path.join(stage, m.name), "wb") as out:
                        shutil.copyfileobj(f, out, 1 << 20)
            try:
                meta = json.load(tar.extractfile("info.json"))
            except (KeyError, ValueError):
                meta = {}
        db = os.path.join(stage, "library.db")
        if not os.path.exists(db):
            raise RuntimeError("this backup holds no index")
        c = sqlite3.connect(db)
        try:
            ok = c.execute("PRAGMA integrity_check").fetchone()[0]
            if ok != "ok":
                raise RuntimeError(f"the index in this backup is damaged ({ok})")
            meta["tracks"] = c.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
            meta["schema"] = c.execute("PRAGMA user_version").fetchone()[0]
        finally:
            c.close()
        from .db import SCHEMA_VER
        if meta["schema"] > SCHEMA_VER:
            raise RuntimeError("this backup was made by a newer Mewsic than this one")
        with open(os.path.join(stage, "restore.json"), "w") as f:
            json.dump({"from": os.path.basename(path), "when": _when(os.path.basename(path)), "with_settings": bool(with_settings), "tracks": meta["tracks"]}, f)
        final = os.path.join(data_dir, PENDING)
        shutil.rmtree(final, ignore_errors=True)
        plat.replace(stage, final)
        return meta
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def apply_pending(data_dir=None, d=None):
    """At start-up, before anything is opened: if a restore was prepared, put it in place. What it replaces is moved to
    <backups>/replaced-<time>/ rather than deleted. Returns a sentence about what happened, or None."""
    data_dir = data_dir or config.DATA
    pend = os.path.join(data_dir, PENDING)
    if not os.path.isdir(pend):
        return None
    try:
        note = json.load(open(os.path.join(pend, "restore.json")))
        if not os.path.exists(os.path.join(pend, "library.db")):
            raise RuntimeError("the prepared restore is incomplete")
        d = d or default_folder()
        aside = os.path.join(d, "replaced-" + time.strftime("%Y-%m-%d_%H%M%S"))
        os.makedirs(aside, exist_ok=True)
        moving = [f for f in os.listdir(pend) if f != "restore.json"]
        for f in moving + ["library.db-wal", "library.db-shm"]:
            cur = os.path.join(data_dir, f)
            if os.path.exists(cur):
                shutil.move(cur, os.path.join(aside, f))
        for f in moving:
            plat.replace(os.path.join(pend, f), os.path.join(data_dir, f))
        mirror = os.path.join(d, "covers-and-lyrics")
        for sub in ("art", "lyrics"):                            # fetched covers and lyrics that have gone missing come back too
            if os.path.isdir(os.path.join(mirror, sub)):
                for root, _dirs, files in os.walk(os.path.join(mirror, sub)):
                    for f in files:
                        dst = os.path.join(data_dir, sub, os.path.relpath(os.path.join(root, f), os.path.join(mirror, sub)))
                        if not os.path.exists(dst):
                            os.makedirs(os.path.dirname(dst), exist_ok=True)
                            shutil.copy2(os.path.join(root, f), dst)
        shutil.rmtree(pend, ignore_errors=True)
        olds = sorted(x for x in os.listdir(d) if x.startswith("replaced-"))
        for x in olds[:-2]:                                      # keep the two newest "replaced" folders
            shutil.rmtree(os.path.join(d, x), ignore_errors=True)
        when = plat.strftime("%b %-d, %-I:%M %p", time.localtime(note["when"])) if note.get("when") else note.get("from", "")
        return f"Restored the backup from {when}: {note.get('tracks', '?')} tracks" + (", with its settings" if note.get("with_settings") else "") + \
               f". What it replaced is kept in {aside}."
    except Exception as e:
        print("restore:", type(e).__name__, e)
        shutil.rmtree(pend, ignore_errors=True)
        return f"The restore could not be completed ({e}). Nothing was changed."


def fmt_size(n):
    return f"{n / 1e6:.1f} MB" if n >= 1e5 else f"{max(1, round(n / 1e3))} kB"


def fmt_when(ts, now=None):
    """'today 9:02 AM', 'yesterday 3:00 AM', 'Tue Dec 15, 3:00 AM'."""
    now = now or time.time()
    day = lambda t: time.strftime("%Y-%m-%d", time.localtime(t))
    clock = plat.strftime("%-I:%M %p", time.localtime(ts))
    if day(ts) == day(now):
        return f"today {clock}"
    if day(ts) == day(now - 86400):
        return f"yesterday {clock}"
    return plat.strftime("%a %b %-d", time.localtime(ts)) + f", {clock}"
