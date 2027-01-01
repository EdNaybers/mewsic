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
import os, io, re, json, time, shutil, sqlite3, tarfile, threading, datetime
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
    d = (config.read_settings(os.path.join(data_dir or config.DATA, "settings.json"))[0] or {}).get("backup_dir")
    return os.path.expanduser(d) if d and isinstance(d, str) else default_folder()


def folder(settings=None):
    d = (settings.get("backup_dir") if settings else "") or default_folder()
    return os.path.expanduser(d)


def _when(name):
    try:
        return datetime.datetime.strptime(name[len(PREFIX):len(PREFIX) + 15], "%Y-%m-%d_%H%M").timestamp()
    except ValueError:
        return None


def _label(name):
    """(what it was made for, which one of that minute): 'manual', 2 for the second one made by hand at 3:30."""
    m = re.fullmatch(r"(?:-(.*?))??(?:-(\d+))?", name[len(PREFIX) + 15:-len(SUFFIX)])
    return (m.group(1) if m else "") or "daily", int(m.group(2) or 1) if m else 1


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
                st = os.stat(p)
            except OSError:
                continue
            lab, nth = _label(n)
            out.append({"path": p, "name": n, "when": _when(n), "size": st.st_size, "label": lab, "special": lab.startswith("before"), "made": (_when(n), st.st_mtime, nth, n)})
    return sorted(out, key=lambda b: b["made"], reverse=True)          # (the name tells the minute; within one, the file's own date does)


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


def _read_only(path, more="", timeout=10):
    """Opens an index for reading. SQLite takes that wish as part of an address, and in an address a #, a ? or a % in the name
    of a folder means something else, so they are written the way addresses write them."""
    p = os.path.abspath(path).replace("\\", "/").replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    return sqlite3.connect("file://" + ("" if p.startswith("/") else "/") + p + "?mode=ro" + more, uri=True, timeout=timeout)


def _snapshot(src, dst):
    """A consistent copy of the index, taken while it is in use, then checked."""
    s = _read_only(src, timeout=30)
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
        info["pruned"] = prune(d, never=info["name"])
        return info


def prune(d, now=None, never=""):
    """Thin out old backups by the keeping rule. never: the one that was made just now. Returns the names removed."""
    now = now or time.time()
    allb = list_backups(d)
    special = [b for b in allb if b["special"]]
    normal = [b for b in allb if not b["special"]]
    keep = {never} | {b["name"] for b in special[:KEEP_SPECIAL]}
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
        c = _read_only(src)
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


def _try_out(path):
    """Opens the unpacked index as Mewsic will at its next start (an older one gets the newer columns then, so it has them from
    here on) and reads from every part of it. What fails now fails here, and not when the library has been replaced by it.
    Returns how many tracks it holds."""
    from .db import Database
    try:
        db = Database(path)
        try:
            n = db.counts()["tracks"]
            db.albums(limit=1); db.artists(limit=1); db.smart_tracks("most", 1); db.smart_tracks("never", 1); db.loved_tracks(); db.families(); db.genre_sources()
            db.loudness_left(1); db.headroom_rows(); db.existing_files(); db.cover_sources(); db.meta("first_scan_done")
            for p in db.playlists():
                db.tracks_by_ids(db.playlist_track_ids(p["id"])[:500])
            for table in ("artist_art", "artist_genre", "album_genre", "genre_lookup", "lost_hearts"):
                db.q(f"SELECT * FROM {table} LIMIT 1")
            return n
        finally:
            db.close()
            db.con.execute("PRAGMA journal_mode=DELETE")        # one file again, with nothing beside it
            db.con.close()
    except (sqlite3.Error, ValueError, TypeError, KeyError) as e:
        raise RuntimeError(f"its index is not one that Mewsic can open ({e})")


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
            meta["schema"] = c.execute("PRAGMA user_version").fetchone()[0]
        finally:
            c.close()
        from .db import SCHEMA_VER
        if meta["schema"] > SCHEMA_VER:
            raise RuntimeError("this backup was made by a newer Mewsic than this one")
        meta["tracks"] = _try_out(db)
        with open(os.path.join(stage, "restore.json"), "w") as f:
            json.dump({"from": os.path.basename(path), "when": _when(os.path.basename(path)), "with_settings": bool(with_settings), "tracks": meta["tracks"]}, f)
        final = os.path.join(data_dir, PENDING)
        shutil.rmtree(final, ignore_errors=True)
        plat.replace(stage, final)
        return meta
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


KEPT = "replaced"                       # in the data folder: what restores have replaced, the newest two
STATE = "restore-state.json"            # there while a restore is being put in place: what it takes to undo it
OURS = "mewsic-replaced.json"           # inside every folder of replaced files: only a folder with this note is Mewsic's to tidy up


class Unfinished(Exception):
    """A restore is half in place and could not be undone. The library must not be opened as it stands: an index would be
    made from nothing, or a new index would run with an old queue, and the next start would swap them again."""


def in_limbo(data_dir=None):
    """After apply_pending: is a restore still neither done nor undone?"""
    return os.path.exists(os.path.join(data_dir or config.DATA, STATE))


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
        f.flush()
        try:
            os.fsync(f.fileno())
        except OSError:
            pass
    plat.replace(tmp, path)
    if not plat.WIN:                    # the new name itself is on the disk too before anything that relies on it is done
        try:
            fd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        except OSError:
            pass


def _refill(data_dir):
    """A restore was cut short and its note cannot be read, so there is no telling what it had moved. What can be told:
    files that are missing from the data folder and lie in the newest folder of replaced files belong back. Returns that
    folder if anything was put back from it, else ''."""
    base, newest = os.path.join(data_dir, KEPT), None
    try:
        for x in os.listdir(base):
            try:
                made = float(json.load(open(os.path.join(base, x, OURS), encoding="utf-8")).get("made") or 0)
            except (OSError, ValueError, TypeError, AttributeError):
                continue
            if newest is None or made > newest[0]:
                newest = (made, os.path.join(base, x))
    except OSError:
        return ""
    back = False
    if newest:
        for f in sorted(os.listdir(newest[1]), key=lambda f: f != "library.db"):
            if f != OURS and not os.path.lexists(os.path.join(data_dir, f)) and ("library.db" not in f or f == "library.db" or back):
                try:
                    plat.replace(os.path.join(newest[1], f), os.path.join(data_dir, f)); back = True
                except OSError as e:
                    print("restore, putting back", f, ":", e)
    return newest[1] if back else ""


def _aside(data_dir, note):
    """A new folder for what a restore replaces. It is in the data folder itself, on the same drive as what goes into it, so
    moving a file there is one step that either happens or does not. Never a folder that is there already."""
    base = os.path.join(data_dir, KEPT)
    os.makedirs(base, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H%M%S")
    for n in range(10000):
        p = os.path.join(base, stamp + (f"-{n}" if n else ""))
        try:
            os.mkdir(p)
        except FileExistsError:
            continue
        try:
            _write_json(os.path.join(p, OURS), {"made": time.time(), "from": note.get("from", ""), "by": config.VERSION})
        except BaseException:
            shutil.rmtree(p, ignore_errors=True)        # no folder without its note
            raise
        return p
    raise RuntimeError("no room for another folder of replaced files")


def _tidy_kept(data_dir, keep=2, never=None):
    """Keep the newest folders of replaced files. Only folders Mewsic made itself are looked at (they carry its note);
    anything else in there, and the 'replaced-...' folders older versions left in the backup folder, is left alone."""
    base = os.path.join(data_dir, KEPT)
    mine = []
    try:
        names = os.listdir(base)
    except OSError:
        return
    for x in names:
        p = os.path.join(base, x)
        try:
            made = float(json.load(open(os.path.join(p, OURS), encoding="utf-8")).get("made") or 0)
        except (OSError, ValueError, TypeError, AttributeError):
            continue
        if os.path.isdir(p) and not os.path.islink(p):
            mine.append((made, x, p))
    mine.sort()
    for _made, _x, p in mine[:-keep] if keep else mine:
        if never and os.path.abspath(p) == os.path.abspath(never):
            continue
        shutil.rmtree(p, ignore_errors=True)


def _where(data_dir, state):
    """The folder a restore moved the replaced files to. The note names it by its name only, so that a data folder that has
    been moved since (a portable copy on a stick) is still put right."""
    return os.path.join(data_dir, KEPT, os.path.basename(state.get("aside") or "") or "-")


def _undo(data_dir, state):
    """Put everything back the way it was before the restore began. Returns the names that could not be put back."""
    aside, bad = _where(data_dir, state), []
    for f in state.get("files", ()):
        cur, old = os.path.join(data_dir, f), os.path.join(aside, f)
        try:
            if f in state.get("had", ()):
                if os.path.exists(old):                 # moved aside already: back over whatever the restore put in its place
                    plat.replace(old, cur)
                elif not os.path.lexists(cur) and not f.endswith(("-wal", "-shm")):
                    bad.append(f)                       # neither where it was nor where it was moved to
            elif os.path.lexists(cur):                  # there was none before the restore: this one came with it
                os.remove(cur)
        except OSError as e:
            print("restore, putting back", f, ":", e)
            bad.append(f)
    return bad


def _index_tracks(path):
    """The number of tracks in an index file, read without changing anything beside it."""
    c = _read_only(path, "&immutable=1")
    try:
        return c.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
    finally:
        c.close()


def _said(note):
    when = plat.strftime("%b %-d, %-I:%M %p", time.localtime(note["when"])) if note.get("when") else note.get("from", "")
    return f"Restored the backup from {when}: {note.get('tracks', '?')} tracks" + (", with its settings" if note.get("with_settings") else "")


def _finish(data_dir, d, state):
    """After the restored files are in place and checked: fetched covers and lyrics come back, the leftovers go."""
    extra = ""
    mirror = os.path.join(d, "covers-and-lyrics")
    try:
        for sub in ("art", "lyrics"):                            # fetched covers and lyrics that have gone missing come back too
            if os.path.isdir(os.path.join(mirror, sub)):
                for root, _dirs, files in os.walk(os.path.join(mirror, sub)):
                    for f in files:
                        dst = os.path.join(data_dir, sub, os.path.relpath(os.path.join(root, f), os.path.join(mirror, sub)))
                        if not os.path.exists(dst):
                            os.makedirs(os.path.dirname(dst), exist_ok=True)
                            shutil.copy2(os.path.join(root, f), dst)
    except OSError as e:                                         # the index is back all the same: say so, and where the rest is
        print("restore, covers and lyrics:", e)
        extra = f" Some fetched covers or lyrics could not be copied back ({e.strerror or e}); they are still in {mirror}."
    shutil.rmtree(os.path.join(data_dir, PENDING), ignore_errors=True)
    try:
        os.remove(os.path.join(data_dir, STATE))
    except OSError:
        pass
    aside = _where(data_dir, state)
    _tidy_kept(data_dir, never=aside)
    return _said(state.get("note") or {}) + f". What it replaced is kept in {aside}." + extra


def apply_pending(data_dir=None, d=None):
    """At start-up, before anything is opened: if a restore was prepared, put it in place. What it replaces is moved to
    <data>/replaced/<time>/ rather than deleted. If that does not go through to the end, or was cut short the last time
    (a power cut, a full disk), everything is put back as it was. Returns a sentence about what happened, or None."""
    data_dir = data_dir or config.DATA
    d = d or default_folder()
    pend = os.path.join(data_dir, PENDING)
    state_path = os.path.join(data_dir, STATE)
    if os.path.exists(state_path):                   # the last start did not get to the end of a restore
        try:
            state = json.load(open(state_path, encoding="utf-8"))
            if not isinstance(state, dict):
                raise ValueError("not a state")
        except (OSError, ValueError) as e:
            print("restore, reading what was under way:", e)
            state = None
        if state and state.get("phase") == "done":   # everything was in place already: only the tidying up was missing
            return _finish(data_dir, d, state)
        if state is None:
            back = _refill(data_dir)
            shutil.rmtree(pend, ignore_errors=True)
            try:
                os.remove(state_path)
            except OSError:
                pass
            return ("A restore was cut short, and the note Mewsic keeps about one under way cannot be read. " +
                    (f"What was missing from its data folder was put back from {back}." if back else
                     f"Nothing is missing from its data folder. If the library is not as it should be: what restores have replaced is in {os.path.join(data_dir, KEPT)}."))
        bad = _undo(data_dir, state)
        shutil.rmtree(pend, ignore_errors=True)
        if bad:
            return (f"A restore was cut short, and {', '.join(bad)} could not be put back. The files from before the restore are in "
                    f"{_where(data_dir, state)}. Mewsic tries again at its next start.")       # (the note stays: see in_limbo)
        try:
            os.remove(state_path)
        except OSError:
            pass
        return "A restore was cut short before it was finished. Your library is as it was before; the restore can be started again in Settings."
    if not os.path.isdir(pend):
        return None
    state = None
    try:
        note = json.load(open(os.path.join(pend, "restore.json"), encoding="utf-8"))
        if not os.path.exists(os.path.join(pend, "library.db")):
            raise RuntimeError("the prepared restore is incomplete")
        staged = sorted((f for f in os.listdir(pend) if f != "restore.json"), key=lambda f: f != "library.db")
        # The index and the two files that belong to it go together. So does the queue, which knows its tracks by their numbers
        # in this index: when the backup has none, the one that is there is put aside all the same.
        files = ["library.db-wal", "library.db-shm"] + staged + [f for f in ("session.json", "position.json") if f not in staged]
        aside = _aside(data_dir, note)
        state = {"phase": "swapping", "aside": os.path.basename(aside), "files": files, "staged": staged, "note": note,
                 "had": [f for f in files if os.path.lexists(os.path.join(data_dir, f))]}
        _write_json(state_path, state)                                 # from here on a start that finds this knows what to undo
        for f in files:
            cur = os.path.join(data_dir, f)
            if os.path.lexists(cur):
                plat.replace(cur, os.path.join(aside, f))
        for f in staged:
            plat.replace(os.path.join(pend, f), os.path.join(data_dir, f))
        n = _index_tracks(os.path.join(data_dir, "library.db"))        # is it really there, and is it the one that was checked?
        if note.get("tracks") is not None and n != note["tracks"]:
            raise RuntimeError(f"the index that arrived holds {n} tracks, not the {note['tracks']} of the backup")
        state["phase"] = "done"
        _write_json(state_path, state)
        return _finish(data_dir, d, state)
    except Exception as e:
        print("restore:", type(e).__name__, e)
        why = (e.strerror if isinstance(e, OSError) and e.strerror else str(e)) or type(e).__name__
        if state is None:                                # nothing had been touched yet
            shutil.rmtree(pend, ignore_errors=True)
            return f"The restore could not be completed ({why}). Nothing was changed."
        bad = _undo(data_dir, state)
        shutil.rmtree(pend, ignore_errors=True)
        if bad:                                          # the note stays, so that the next start tries once more
            return (f"The restore could not be completed ({why}), and {', '.join(bad)} could not be put back. The files from before "
                    f"the restore are in {_where(data_dir, state)}. Mewsic tries again at its next start.")
        try:
            os.remove(state_path)
        except OSError:
            pass
        shutil.rmtree(_where(data_dir, state), ignore_errors=True)   # empty again but for its note
        return f"The restore could not be completed ({why}). Your library is as it was before."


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
