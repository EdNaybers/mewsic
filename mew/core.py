"""The player's brain, free of any interface code: queue, play order, leveling decisions, scans, playlists, session."""
import os, json, random, time, itertools, threading
import gi
gi.require_version("Gst", "1.0")
from gi.repository import GObject, GLib, Gst
from . import config, plat, loudness, backup, genres, opened, tone
from .db import Database, SCHEMA_VER
from .scanner import Scanner
from .player import Player

SMART = [  # built-in auto playlists: (id, name, hint)
    ("loved", "Favorites", "Every track you gave a heart, and all tracks of the albums you gave one"),
    ("random_albums", "Random albums", "Whole albums picked at random, each in track order"),
    ("random", "Random tracks", "A fresh shuffle of single tracks from the whole library"),
    ("newest", "Newest tracks", "The tracks most recently added to your music folder"),
    ("newest_albums", "Newest albums", "The albums most recently added, each in track order"),
    ("recent", "Recently played", "What you listened to last"),
    ("most", "Most played", "Your most played tracks"),
    ("never", "Never played", "Tracks Mewsic has not played yet"),
    ("forgotten", "Long time no hear", "Played before, but not for the longest time"),
]
_qid = itertools.count(1)


def in_words(seconds, about=False):
    """A stretch of time for a sentence: 'less than a minute', '17 minutes', '1 hour 20 minutes'. about: 'about 17 minutes'."""
    m = int(round(max(0.0, float(seconds)) / 60.0))
    if m < 1:
        return "less than a minute"
    h, m = divmod(m, 60)
    parts = ([f"{h} hour{'s' if h != 1 else ''}"] if h else []) + ([f"{m} minute{'s' if m != 1 else ''}"] if m else [])
    return ("about " if about else "") + " ".join(parts)


class Core(GObject.GObject):
    __gsignals__ = {
        "notice": (GObject.SignalFlags.RUN_FIRST, None, (str, str)), "notice-over": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "track": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "state": (GObject.SignalFlags.RUN_FIRST, None, (str,)),
        "queue": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "library": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "loudness": (GObject.SignalFlags.RUN_FIRST, None, (int, int)),
        "loudness-idle": (GObject.SignalFlags.RUN_FIRST, None, (int,)),      # measuring stopped with this many tracks left whose files are away
        "output": (GObject.SignalFlags.RUN_FIRST, None, ()),                 # the sound goes somewhere else now
        "art": (GObject.SignalFlags.RUN_FIRST, None, (str, object)),
        "playlists": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "gain": (GObject.SignalFlags.RUN_FIRST, None, (object,)),
        "loved": (GObject.SignalFlags.RUN_FIRST, None, (str, object, bool)),      # 'track' | 'album', id, hearted
        "genres": (GObject.SignalFlags.RUN_FIRST, None, ()),                       # the online lookup moved on, or its results changed
        "backup": (GObject.SignalFlags.RUN_FIRST, None, ()),
        "sleep": (GObject.SignalFlags.RUN_FIRST, None, ()),                        # the sleep timer was set, changed, called off, or has done its work
    }

    def __init__(self):
        super().__init__()
        self.restore_note = backup.apply_pending(d=backup.configured_folder())      # a restore asked for before the restart
        if backup.in_limbo():                   # neither done nor undone: nothing is opened, so that nothing is made worse
            raise backup.Unfinished(self.restore_note or "A restore is half done.")
        self.settings = config.Settings()
        # an older index is about to get new columns: keep a copy of it as it was (once per upgrade, about a second)
        self.upgrade_backup = backup.before_upgrade(d=backup.folder(self.settings), schema_ver=SCHEMA_VER, label=f"before-{config.VERSION}")
        self.db = Database(config.data_path("library.db"))
        self.settings_note = self._settings_check()
        self.scanner = Scanner(self.db)
        self.player = Player(self.settings)
        self.loud = loudness.LoudnessScanner(self.db, self.settings.get("loudness_workers"),
                                             progress=lambda d, l: GLib.idle_add(self._loud_progress, d, l),
                                             measured=lambda tid: GLib.idle_add(self._measured, tid),
                                             ended=lambda away: GLib.idle_add(self._loud_ended, away))
        self._away_told, self._drive_trouble = 0, False
        self.items, self.order, self.cur = [], [], None
        self._undo = []              # the queue as it was before each of the last edits made by hand (see _keep_for_undo)
        self.sleep = None            # the sleep timer while it is set (see set_sleep)
        self._sleep_timer = self._sleep_fader = 0
        self.perf = None             # the performance log, set by the app
        self.resume_pos = 0.0
        self._user_jump = False
        self._errors = 0
        self._started_at = 0.0
        self._smart_cache = {}
        self._session_dirty = False
        self.outside_albums = {}     # album rows for files played from outside the library (see opened.py)
        self._outside = {}           # their tracks by path, so a file opened twice is one track
        self._opening = 0
        self._few_at = time.monotonic() + 180        # when the 'a few at a time' genre lookup is next due
        self._composers = None
        self._genre_job = False
        self._backup_job = False
        self.lookup = None
        self.lookup_note, self._lookup_quiet = "", False
        self.lookup_at = None            # (done, total, name) while an online genre lookup runs
        self.connect("library", lambda *_: setattr(self, "_composers", None))
        self.player.set_float_path(self.settings.get("leveling_mode") != "off")
        self.player.connect("track-started", self._on_started)
        self.player.connect("want-next", lambda *_: (self.refresh_upcoming(), self._fill_endless()))
        self.player.connect("ended", self._on_ended)
        self.player.connect("error", self._on_error)
        self.player.connect("state", lambda _p, st: self.emit("state", st))
        self.settings.on_change(self._on_setting)
        self._load_session()
        self.player.rate.recover()      # an earlier run that ended without giving the sound system's rate back left a note of it
        GLib.timeout_add_seconds(10, self._tick)
        GLib.timeout_add_seconds(75, lambda: self._backup_tick() and False)      # the daily backup, once the start-up rush is over
        GLib.timeout_add_seconds(20 * 60, self._backup_tick)
        GLib.timeout_add_seconds(60, self._few_tick)
        if genres.needs_apply(self.db):
            GLib.idle_add(lambda: self.refresh_genres(then=self._genres_first) and False)

    # ------------------------------------------------------------ helpers
    def perf_note(self, text):
        """A line for the performance log (perf.py), when it is on."""
        if self.perf is not None:
            self.perf.note(text)

    notice_actions, notice_key, notice_line = (), "", False

    def _settings_check(self):
        """What to tell the user when the settings did not come from the settings file as it should be: "" when all is well.
        The music folders are also noted in the index, because they are the one setting whose loss would cost more than
        setting it again: a library check with other folders takes every track for removed. So when the settings are gone
        altogether, the folders come back from there."""
        s, note = self.settings, ""
        dirs = s.get("library_dirs")
        kept = self.db.meta("library_dirs")
        known = isinstance(kept, list) and all(isinstance(x, str) for x in kept)
        if s.recovered == "lost":
            if known and kept:
                s.d["library_dirs"] = kept
                note = ("The settings file could not be read, and neither could the copy Mewsic keeps of it, so the settings are back at their defaults. "
                        "The music folders were noted in the index and are in place again: your library, playlists and play counts are as they were.")
            else:
                note = ("The settings file could not be read, and neither could the copy Mewsic keeps of it, so the settings are back at their defaults. "
                        "Mewsic no longer knows your music folders: add them again in Settings. Until then the library is left exactly as it is.")
        elif s.recovered == "backup":
            note = "The settings file could not be read. Mewsic went back to its copy of the settings as they were before the last change."
            if known and isinstance(dirs, list):
                s.d["library_dirs"] = kept              # (if that last change was to the music folders, the index has it)
        elif isinstance(dirs, list) and dirs != kept:
            self.db.set_meta("library_dirs", dirs)
        if s.dropped:
            k = len(s.dropped)
            note += (" " if note else "") + (f"{k} setting{'s' if k != 1 else ''} in the settings file had a value Mewsic cannot use and {'are' if k != 1 else 'is'} "
                                             f"back at {'their' if k != 1 else 'its'} default: {', '.join(s.dropped[:6])}{'...' if k > 6 else ''}.")
        if s.recovered or s.dropped:
            try:
                s.save()                    # a file that reads is in place again
            except OSError as e:
                print("settings:", e)
        return note

    def notify(self, text, kind="info", actions=(), key="", line=False):
        """One line about what has been done, what is under way or what could not be done. The windows keep the last few of
        them behind the paw button (lately.py).
        kind: ok, info, warn (a problem), busy (under way), quiet (happened by itself in the background).
        actions: [(label, what to do, whether it still can be done)], small buttons beside the line such as Undo; the third
          is a function, and a button for which it says no is not shown any more.
        key: what is under way. The next line with the same key takes the place of the one that said so.
        line: the answer to a press that could not do anything: the big window also shows it for a few seconds."""
        self.notice_actions, self.notice_key, self.notice_line = actions, key, line
        self.emit("notice", text, kind)
        self.notice_actions, self.notice_key, self.notice_line = (), "", False
        return False

    def over(self, key):
        """What was under way under this key has ended and there is nothing to say about it."""
        self.emit("notice-over", key)
        return False

    def target(self):
        t = self.settings.get("leveling_target")
        if isinstance(t, (int, float)):
            return float(t)
        return float(self.db.meta("auto_target", -18.0))

    def item(self, qid):
        return next((i for i in self.items if i["qid"] == qid), None)

    def current(self):
        return self.item(self.cur) if self.cur is not None else None

    def index_of(self, qid):
        return next((n for n, i in enumerate(self.items) if i["qid"] == qid), -1)

    def _wrap(self, tracks):
        return [{"qid": next(_qid), "t": t} for t in tracks]

    # ------------------------------------------------------------ queue editing
    def _changed(self):
        self._session_dirty = True
        self.refresh_upcoming()
        self.emit("queue")

    source = ""             # the playlist the queue was started from ("pl:12", "smart:loved"); "" for anything else
    started = 0             # counts the times something new was started
    UNDO_MOST = 30          # so many edits of the queue can be taken back, the latest first

    def _keep_for_undo(self, what, added=(), mode=False):
        """Before an edit of the queue that is made by hand: keep the queue as it is, so that the edit can be taken back.
        what: the edit in a few words, as in 'Undone: the move of ...'. added: the entries the edit puts in, which undoing
        takes out again. mode: the edit switches Shuffle itself, so undoing switches it back."""
        self._undo.append({"what": what, "items": list(self.items), "order": list(self.order), "shuffle": bool(self.settings.get("shuffle")), "mode": mode,
                           "cur": self.cur, "pos": self.player.position() if self.player.state != "stopped" else self.resume_pos, "source": self.source, "added": set(added)})
        del self._undo[:-self.UNDO_MOST]

    def undo_what(self):
        """What Undo would take back, in a few words; "" when there is nothing."""
        return self._undo[-1]["what"] if self._undo else ""

    def undo_offer(self):
        """The Undo button for the line about an edit of the queue that was just made. It is there for as long as that edit is
        the last one: an older line's button would take back something else than the line says."""
        rec = self._undo[-1] if self._undo else None
        return [("Undo", self.undo, lambda: rec is not None and bool(self._undo) and self._undo[-1] is rec)]

    def _sleep_offer(self):
        z = self.sleep
        return [("Turn it off", self.cancel_sleep, lambda: self.sleep is z and z is not None)]

    def undo(self):
        """Take back the last edit of the queue that was made by hand: a move, a removal, an addition, Clear, a one-time
        shuffle. What plays goes on playing. Whatever came into the queue after that edit stays in it, right behind the
        track it follows now."""
        if not self._undo:
            return self.notify("There is nothing to undo in the queue.", "info", line=True)
        u = self._undo.pop()
        added = u["added"]
        pool = {i["qid"]: i for i in u["items"]}
        pool.update({i["qid"]: i for i in self.items})

        def back(was, now):
            keep, out, prev = set(was), list(was), None
            for q in now:
                if q in keep:
                    prev = q
                elif q not in added:
                    out.insert(out.index(prev) + 1 if prev is not None else 0, q)
                    prev = q
            return out

        items = back([i["qid"] for i in u["items"]], [i["qid"] for i in self.items])
        on = bool(self.settings.get("shuffle"))
        if u["mode"] or on == u["shuffle"]:
            order = back(u["order"], self.order)
        elif not on:                # Shuffle was switched off since: the play order is the list's own
            order = list(items)
        else:                       # ... or on: what comes back goes somewhere behind the track that is playing
            order = [q for q in self.order if q not in added]
            have, p = set(order), (order.index(self.cur) if self.cur in order else -1)
            for q in items:
                if q not in have:
                    order.insert(random.randint(p + 1, len(order)), q)
        gone = self.cur is not None and self.cur not in items         # what plays is itself being taken out again
        nxt = self._next_qids(self.cur, 1, skip=added) if gone else []
        if gone:
            self._credit_current()
        if u["mode"] and on != u["shuffle"]:
            self.settings.set("shuffle", u["shuffle"])
        self.items, self.order = [pool[q] for q in items], order
        said = ""
        if gone:
            if nxt and self.player.state == "playing":
                self.play_qid(nxt[0])
            else:
                self.cur = None; self.player.stop(); self.emit("track", None)
        elif self.cur is None and self.player.state == "stopped" and u["cur"] in pool and u["cur"] in items:
            self.cur, self.resume_pos, self.source = u["cur"], float(u["pos"] or 0.0), u["source"]
            self.emit("track", self.current())
            said = f" Press Play to go on with {self.current()['t'].get('title') or 'the track'} where it was."
        self._changed()
        self.notify(f"Undone: {u['what']}.{said}", "ok")

    def playing_from(self):
        """The playlist the music comes from. Not once the queue has run out and goes on by itself with something else."""
        it = self.current()
        return "" if it is None or it.get("auto") else self.source

    def set_queue(self, tracks, start=0, play=True, start_at=0.0, source="", fresh=True):
        """fresh: something new is started, and the edits of the queue before it can no longer be taken back."""
        self._credit_current()          # (while it is still known what has been playing)
        if fresh:
            self._undo.clear()
        self.source, self.started = source, self.started + 1
        self.items = self._wrap(tracks)
        self.order = [i["qid"] for i in self.items]
        if self.settings.get("shuffle") and self.items:
            first = self.items[min(start, len(self.items) - 1)]["qid"]
            rest = [q for q in self.order if q != first]
            random.shuffle(rest)
            self.order = [first] + rest
        self.cur = None
        if not self.items:
            self.player.stop(); self.emit("track", None); self._changed(); return
        if play:
            self.play_qid(self.items[min(start, len(self.items) - 1)]["qid"], start_at)
        self._changed()

    def enqueue(self, tracks, next_up=False, auto=False):
        """auto: put in by Mewsic itself (Keep going), not by hand, so there is nothing to undo."""
        new = self._wrap(tracks)
        if not new:
            return
        qids = [i["qid"] for i in new]
        if not auto:
            self._keep_for_undo("adding " + (new[0]["t"].get("title") or "a track" if len(new) == 1 else f"{len(new):,} tracks") + " to the queue", added=qids)
        ci = self.index_of(self.cur)
        if next_up and ci >= 0:
            self.items[ci + 1:ci + 1] = new
            p = self.order.index(self.cur)
            self.order[p + 1:p + 1] = qids
        else:
            self.items += new
            if self.settings.get("shuffle") and self.cur in self.order:
                p = self.order.index(self.cur)
                for q in qids:
                    self.order.insert(random.randint(p + 1, len(self.order)), q)
            else:
                self.order += qids
        self._changed()
        if self.cur is None and self.player.state == "stopped" and len(self.items) == len(new):
            self.play_qid(self.order[0])

    def remove(self, qids, quiet=False):
        qids = {i["qid"] for i in self.items} & set(qids)
        if not qids:
            return
        out = [i["t"].get("title") or "a track" for i in self.items if i["qid"] in qids]
        self._keep_for_undo(f"the removal of {out[0]}" if len(out) == 1 else f"the removal of {len(out):,} tracks")
        was_current = self.cur in qids
        nxt = self._next_qids(self.cur, 1, skip=qids) if was_current else []
        if was_current:
            self._credit_current()
        self.items = [i for i in self.items if i["qid"] not in qids]
        self.order = [q for q in self.order if q not in qids]
        if was_current:
            if nxt and self.player.state == "playing":
                self.play_qid(nxt[0])
            else:
                self.cur = None; self.player.stop(); self.emit("track", None)
        self._changed()
        if not quiet:
            self.notify(f"Taken out of the queue: {out[0] if len(out) == 1 else f'{len(out):,} tracks'}.", "ok", self.undo_offer())

    def clear(self):
        n = len(self.items)
        if not n:
            return
        self._keep_for_undo("clearing the queue")
        self.set_queue([], play=False, fresh=False)
        self.notify(f"The queue is empty: {n:,} track{'s' if n != 1 else ''} taken off the list. Nothing was deleted.", "ok", self.undo_offer())

    def shown(self):
        """The queue in the order it really plays: what the Queue page lists. With shuffle on that is the shuffled order."""
        if not self.settings.get("shuffle"):
            return self.items
        by = {i["qid"]: i for i in self.items}
        return [by[q] for q in self.order if q in by]

    def shown_index(self, qid):
        return next((n for n, i in enumerate(self.shown()) if i["qid"] == qid), -1)

    def move(self, qid, to_index, say=None):
        """Move a track to a place in the list as it is shown (to_index: where it stands afterwards, counted from 0).
        With Shuffle on, the list that is shown is the shuffled order, and only that changes: the queue's own order stays
        as it is underneath and comes back when Shuffle goes off. With Shuffle off it is the queue itself that changes.
        say: the notice, where the caller has a better one. Returns whether anything moved."""
        i, n = self.shown_index(qid), len(self.items)
        to = max(0, min(n - 1, int(to_index)))
        if i < 0 or to == i:
            return False
        title = self.item(qid)["t"].get("title") or "The track"
        self._keep_for_undo(f"the move of {title}")
        shuffled = bool(self.settings.get("shuffle"))
        if shuffled:
            self.order = [x["qid"] for x in self.shown()]
            self.order.insert(to, self.order.pop(i))
        else:
            self.items.insert(to, self.items.pop(i))
            self.order = [x["qid"] for x in self.items]
        self._changed()
        self.notify(say or (f"{title} is at place {to + 1} of {n} in the shuffled order now. The queue's own order, the one that comes back when Shuffle goes off, is as it was." if shuffled
                            else f"{title} is at place {to + 1} of {n} in the queue now."), "ok", self.undo_offer())
        return True

    def move_before(self, qid, before=None):
        """Put a track in front of another one of the list as it is shown (before: that one's queue id; None: at the end)."""
        i, j = self.shown_index(qid), (self.shown_index(before) if before is not None else len(self.items))
        if i < 0 or j < 0:
            return False
        return self.move(qid, j if j <= i else j - 1)

    def keep_order(self):
        """With Shuffle on: make the order that is showing the queue's own and switch Shuffle off. Nothing moves; the
        list simply stays the way it looks, and there is no other order underneath any more."""
        if not self.settings.get("shuffle") or not self.items:
            return
        self._keep_for_undo("keeping the shuffled order", mode=True)
        self.items = list(self.shown())
        self.order = [i["qid"] for i in self.items]
        self.settings.set("shuffle", False)
        self._changed()
        self.notify("This order is the queue's own now, and Shuffle is off: what you see is what plays, and moving a track changes the queue itself.", "ok", self.undo_offer())

    def shuffle_queue(self, by_album=False):
        """Mix what is still to come, once. by_album: whole albums change places, each keeps its track order, and the rest of the
        album that is playing stays first."""
        on = self.settings.get("shuffle")
        base = list(self.shown())
        ci = self.shown_index(self.cur)
        head, tail = base[:ci + 1], base[ci + 1:]
        if len(tail) < 2:
            return self.notify("There is nothing to shuffle: fewer than two tracks are still to come in the queue.", "info", line=True)
        keep = lambda: self._keep_for_undo("the shuffle of the albums still to come" if by_album else "the shuffle of the tracks still to come", mode=True)
        if by_album:
            groups, seen = [], {}
            for it in tail:
                k = it["t"].get("album_id") or ("solo", it["qid"])
                if k not in seen:
                    seen[k] = []; groups.append(seen[k])
                seen[k].append(it)
            now = head[-1]["t"].get("album_id") if head else None
            first = [seen[now]] if now in seen else []
            rest = [g for g in groups if not first or g is not first[0]]
            if len(rest) < 2:
                return self.notify("There is nothing to shuffle: fewer than two other albums are still to come in the queue.", "info", line=True)
            keep()
            random.shuffle(rest)
            tail = [it for g in first + rest for it in sorted(g, key=lambda x: (x["t"].get("discno") or 0, x["t"].get("trackno") or 0))]
            said = f"{len(rest)} albums still to come were put in a new random order. Each plays from its first track to its last" + (", after the rest of the album playing now." if first else ".")
            if on:
                self.settings.set("shuffle", False)
                said += " Shuffle in the player bar was on and is off now, because it would mix the tracks again."
        else:
            keep()
            random.shuffle(tail)
            said = f"{len(tail)} tracks still to come were put in a new random order."
            if on:
                said += " Shuffle is on, so this is a new shuffled order; the queue's own order is as it was."
        if by_album or not on:
            self.items = head + tail
        self.order = [x["qid"] for x in head + tail]
        self._changed()
        self.notify(said, "ok", self.undo_offer())

    def set_shuffle(self, on):
        """The mode in the player bar: stays as it is until it is changed, also for what is played later."""
        self.settings.set("shuffle", bool(on))
        self.order = [i["qid"] for i in self.items]
        if on and self.order:
            rest = [q for q in self.order if q != self.cur]
            random.shuffle(rest)
            self.order = ([self.cur] if self.cur in self.order else []) + rest
        self._changed()
        self.notify("Shuffle is on: tracks play in random order from now on, in this queue and in what you play next. Click it again to switch it off." if on else
                    "Shuffle is off: tracks play in their normal order again.", "ok")

    # ------------------------------------------------------------ play order
    def _next_qids(self, base, n, skip=()):
        rep = self.settings.get("repeat")
        order = [q for q in self.order if q not in skip or q == base]
        if not order:
            return []
        if base not in order:
            return order[:n]
        if rep == "one" and base not in skip:      # (a track that is being taken out of the queue does not repeat: the next one follows)
            return [base] * n
        p = order.index(base)
        out = order[p + 1:p + 1 + n]
        if rep == "all" and len(out) < n:
            out += order[:n - len(out)]
        return [q for q in out if q not in skip]

    def _album_context(self, it):
        if self.settings.get("shuffle"):
            return False
        aid = it["t"].get("album_id")
        i = self.index_of(it["qid"])
        if not aid or i < 0:
            return False
        return any(0 <= j < len(self.items) and self.items[j]["t"].get("album_id") == aid for j in (i - 1, i + 1))

    def make_plan(self, it):
        t = self.db.track(it["t"]["id"]) or it["t"]
        it["t"] = t
        mode = self.settings.get("leveling_mode")
        as_album = mode == "album" or (mode == "auto" and self._album_context(it))
        room = tone.room(self.settings)
        p = loudness.plan(self.db, t, mode, self.target(), self.settings.get("leveling_prevent_clip"), self.settings.get("dynamics"), as_album, room)
        p.update(uri=Gst.filename_to_uri(t["path"]), qid=it["qid"], track=t, room=room)
        if p.get("pending") or p.get("open_end"):       # not measured yet, or measured before 2.1.1: its last moments still to be looked at
            self.loud.prioritize([t if t.get("outside") else t["id"]])
        return p

    def refresh_upcoming(self):
        committed = self.player.committed()
        base = committed[-1]["qid"] if committed else self.cur
        if base is None or self._sleep_ends(base):      # (the sleep timer has the music stop after that one: nothing is lined up behind it)
            self.player.set_upcoming([]); return
        plans = [self.make_plan(self.item(q)) for q in self._next_qids(base, 2) if self.item(q)]
        self.player.set_upcoming(plans)

    def _fill_endless(self):
        mode = self.settings.get("endless")
        if mode == "off" or not self.items or self.settings.get("repeat") != "off":
            return False
        committed = self.player.committed()
        base = committed[-1]["qid"] if committed else self.cur
        if base is None or len(self._next_qids(base, 2)) >= 2:
            return False
        if mode == "album":
            have = {i["t"].get("album_id") for i in self.items[-60:] if i["t"].get("album_id") and not i["t"].get("outside")}
            albums = self.db.random_albums(1, exclude_ids=have) or self.db.random_albums(1)
            tracks = [t for a in albums for t in self.db.album_tracks(a["id"])]
            if albums:
                self.notify(f"Keep going: added the album {albums[0]['title']} by {albums[0]['artist']}", "info")
        else:
            tracks = self.db.smart_tracks("random", 10)
        if tracks:
            n = len(self.items)
            self.enqueue(tracks, auto=True)
            for i in self.items[n:]:
                i["auto"] = True            # not from the playlist that was started
        return bool(tracks)

    # ------------------------------------------------------------ transport
    def play_qid(self, qid, start_at=0.0, paused=False):
        it = self.item(qid)
        if not it:
            return
        if not os.path.exists(it["t"]["path"]):
            self._errors += 1
            nxt = self._next_qids(qid, 1, skip={qid})       # (with Repeat one as well: on to the next, not this one again)
            if nxt and self._errors < 4:
                self.notify(f"File is missing: {it['t']['path']}", "warn")
                return self.play_qid(nxt[0])
            k, self._errors = self._errors, 0               # given up: the next press of Play starts counting afresh
            self.notify(f"File is missing: {it['t']['path']}" if k < 2 else
                        f"{k} files in a row are missing, the last of them {it['t']['path']}. Is their drive connected?", "warn")
            if self.item(self.cur) is None:                 # nothing of this queue is playing: whatever still sounds is from an earlier one
                self.cur = None
                self.player.stop()
                self.emit("track", None)
            return
        self._user_jump = True
        self._credit_current()
        self.player.play(self.make_plan(it), start_at=start_at, paused=paused)
        self.cur = qid
        self.refresh_upcoming()

    def toggle(self):
        st = self.player.state
        if st == "playing" or (st == "stopped" and self.player.starting):
            self.player.pause()
        elif st == "paused":
            self.player.resume()
        elif self.current():
            self.play_qid(self.cur, self.resume_pos)
            self.resume_pos = 0.0
        elif self.items:
            self.play_qid(self.order[0])
        else:
            self.play_random_albums()

    def next(self):
        nxt = self._next_qids(self.cur, 1) if self.settings.get("repeat") != "one" else self._order_step(1)
        if not nxt and self._fill_endless():
            nxt = self._next_qids(self.cur, 1)
        if nxt:
            self.play_qid(nxt[0])
        else:
            self.notify("That was the last track in the queue", "info", line=True)

    def _album_of(self, t):
        """What a track belongs to when the queue is stepped through album by album: its album. (A file from outside the
        library has one too: the album its tags name, within its folder; without such a tag it is an album by itself.)"""
        a = t.get("album_id")
        return ("album", a) if a is not None else ("file", t.get("path") or t.get("id"))

    def next_album(self, pool=None, what=""):
        """On to the next album. That is the first track ahead in the queue, in the order it plays, that is from another
        album than the one playing. If none is ahead, an album is put at the end of the queue and played: one picked at
        random out of `pool` (the albums the Albums page is set to show; `what` says which, in words), or out of the
        whole library when pool is None. Albums that are in the queue already are passed over while there are others."""
        cur = self.current()
        if cur is None and self.items and self.order:
            return self.play_qid(self.order[0])
        if cur is not None and self.cur in self.order:
            here = self._album_of(cur["t"])
            p = self.order.index(self.cur)
            by = {i["qid"]: i for i in self.items}
            for q in self.order[p + 1:] + (self.order[:p] if self.settings.get("repeat") == "all" else []):
                if q in by and self._album_of(by[q]["t"]) != here:
                    return self.play_qid(q)
        now = cur["t"].get("album_id") if cur and not cur["t"].get("outside") else None
        have = []                                           # the library's albums that are in the queue, those nearest its end first
        for i in reversed(self.items):
            a = i["t"].get("album_id")
            if a is not None and not i["t"].get("outside") and a not in have:
                have.append(a)
                if len(have) >= 2000:
                    break
        album, tracks = None, []
        if pool is None:
            for a in self.db.random_albums(1, exclude_ids=have) or self.db.random_albums(1, exclude_ids=[now] if now is not None else ()):
                album, tracks = a, self.db.album_tracks(a["id"])
        else:
            rows = [a for a in pool if a.get("ntracks")]
            fresh = [a for a in rows if a["id"] not in have] or [a for a in rows if a["id"] != now]
            random.shuffle(fresh)
            for a in fresh[:6]:                             # (the page's list can be older than the library: an album that has gone since is passed over)
                tracks = self.db.album_tracks(a["id"])
                if tracks:
                    album = a
                    break
        if not tracks:
            return self.notify((f"Next album: there is no other album among {what}. What it picks from is what the Albums page is set to." if pool is not None
                                else "Next album: there is no other album in the library to go on to."), "warn", line=True)
        if not self.items:
            self.set_queue(tracks)
        else:
            new = self._wrap(tracks)
            for i in new:
                i["auto"] = True                            # not from the playlist that was started
            qids = [i["qid"] for i in new]
            self.items += new
            if self.settings.get("shuffle") and self.cur in self.order:
                random.shuffle(qids)                        # (Shuffle is on: the album's tracks in any order, straight after the one playing)
                p = self.order.index(self.cur)
                self.order[p + 1:p + 1] = qids
            else:
                self.order += qids
            self._changed()
            self.play_qid(qids[0])
        self.notify(f"Next album: {album['title']} by {album['artist']}, picked at random" + (f" from {what}" if what else "") + " and added to the queue", "info")

    # ---- another album like the one that plays (a right-click on the leaping cat)
    def kin_of_playing(self):
        """What the album that plays has in common with others: {'artist' | 'style' | 'decade': {'say': the menu's words,
        'what': where the pick comes from, in words, 'find': gives the albums}}. Only what there are other albums for."""
        it = self.current()
        a = self.db.album(it["t"].get("album_id")) if it is not None and not it["t"].get("outside") and it["t"].get("album_id") else None
        if not a:
            return {}
        out = {}
        def add(key, say, what, find):
            if any(r["id"] != a["id"] and r.get("ntracks") for r in find()):
                out[key] = {"say": say, "what": what, "find": find}
        if a.get("artist"):
            add("artist", f"Another by {a['artist']}", f"the albums by {a['artist']}", lambda: self.db.albums(artist=a["artist"]))
        styles, fam = [s for s in (a.get("styles") or "").split("; ") if s], a.get("family") or ""
        if styles or fam:
            names = styles or [fam]
            def alike():
                rows = {}
                for s in names:
                    for r in (self.db.albums(style=s) if styles else self.db.albums(family=fam)):
                        rows[r["id"]] = r
                return list(rows.values())
            words = ", ".join(names[:2]) + (" ..." if len(names) > 2 else "")
            add("style", f"The same style: {words}", f"the albums in {' or '.join(names[:3])}" + (" and the like" if len(names) > 3 else ""), alike)
        y = a.get("year") or 0
        if y >= 1000:
            d = y // 10 * 10
            add("decade", f"The same decade: the {d}s", f"the albums of the {d}s", lambda: self.db.albums(decade=d))
        return out

    def leap_to(self, kin):
        """Play another album of this kind now. It goes in behind the album that plays, and the queue goes on after it."""
        cur = self.current()
        now = cur["t"].get("album_id") if cur else None
        have = {i["t"].get("album_id") for i in self.items}
        rows = [r for r in kin["find"]() if r.get("ntracks") and r["id"] != now]
        fresh = [r for r in rows if r["id"] not in have] or rows
        random.shuffle(fresh)
        for a in fresh[:6]:
            tracks = self.db.album_tracks(a["id"])
            if tracks:
                break
        else:
            return self.notify(f"Next album: there is no other album among {kin['what']}.", "warn", line=True)
        self._keep_for_undo(f"adding the album {a['title']}")
        new = self._wrap(tracks)
        for i in new:
            i["auto"] = True
        qids = [i["qid"] for i in new]
        by = {i["qid"]: i for i in self.items}
        def after(seq):
            """The place behind the album that plays, in a list of entries: behind its last track that follows without a break."""
            p = seq.index(self.cur) if self.cur in seq else len(seq) - 1
            here = self._album_of(by[seq[p]]["t"]) if seq else None
            while p + 1 < len(seq) and self._album_of(by[seq[p + 1]]["t"]) == here:
                p += 1
            return p + 1
        own = [i["qid"] for i in self.items]
        at = after(own)
        if self.settings.get("shuffle") and self.cur in self.order:
            random.shuffle(qids)
            p = self.order.index(self.cur) + 1
        else:
            p = after(self.order)
        self.items[at:at] = new
        self.order[p:p] = qids
        self._undo[-1]["added"] = set(qids)
        self._changed()
        self.play_qid(qids[0])
        self.notify(f"Next album: {a['title']} by {a['artist']}, picked at random from {kin['what']}", "info", self.undo_offer())

    def _order_step(self, d):
        if self.cur not in self.order:
            return []
        p = self.order.index(self.cur) + d
        return [self.order[p]] if 0 <= p < len(self.order) else []

    def prev(self):
        if self.player.position() > 3.0 or self.cur not in self.order:
            self.player.seek(0); return
        p = self._order_step(-1)
        if p:
            self.play_qid(p[0])
        else:
            self.player.seek(0)

    def stop(self):
        self._credit_current()
        self.player.stop()

    # ------------------------------------------------------------ sleep timer
    SLEEP_FADE = 8.0        # the timed kind turns the music down over this many seconds before it stops it

    def set_sleep(self, mode, minutes=0.0, finish=False):
        """Have the music stop by itself.
          'track': when the track that is playing ends;
          'album': when the album that is playing ends, that is after the first track that is followed by a track of
                   another album, or by nothing (see _album_run);
          'time':  in so many minutes, turned down over its last seconds. finish: the track that is playing when the time
                   is up is played to its end instead.
        It stops there whatever would have come next: more of the queue, Repeat, Keep going. 'track' and 'album' are about
        what is playing when a track ends, so they follow along when something else is started in the meantime. Setting
        the timer again replaces what was set. It is not kept when Mewsic closes."""
        if mode not in ("track", "album", "time"):
            return False
        if mode != "time" and self.current() is None:
            return self.notify("Sleep timer: nothing is playing, so there is no track to wait for. Start some music first, or choose a time instead.", "info", line=True)
        self._sleep_drop()
        if mode == "time":
            secs = max(1.0, float(minutes) * 60.0)
            self.sleep = {"mode": "time", "at": time.monotonic() + secs, "minutes": float(minutes), "finish": bool(finish), "fading": 0.0}
            lead = 0.0 if finish else min(self.SLEEP_FADE, secs / 2)
            self._sleep_timer = GLib.timeout_add(int((secs - lead) * 1000), self._sleep_time_up)
        else:
            self.sleep = {"mode": mode}
        self._sleep_applies()
        self.emit("sleep")
        on = [x for x, k in (("Repeat", self.settings.get("repeat") != "off"), ("Keep going", self.settings.get("endless") != "off")) if k]
        self.notify("Sleep timer: " + self.sleep_said() + (f" {' and '.join(on)} {'are' if len(on) > 1 else 'is'} on, and the music stops there all the same." if on else ""),
                    "ok", self._sleep_offer())
        return True

    def cancel_sleep(self, quiet=False):
        if not self.sleep:
            return
        self._sleep_drop()
        self.refresh_upcoming()
        self.emit("sleep")
        if not quiet:
            self.notify("The sleep timer is off. The music plays on.", "ok")

    def _sleep_drop(self):
        for name in ("_sleep_timer", "_sleep_fader"):
            if getattr(self, name):
                GLib.source_remove(getattr(self, name)); setattr(self, name, 0)
        self.sleep = None
        if self.player.fade != 1.0:
            self.player.set_fade(1.0)

    def _sleep_applies(self):
        """The timer was set or has changed. The next tracks are lined up again (none, if the one playing is the last). If
        the next one was given to the sound engine already, which happens about two seconds before a track ends, that is
        taken back: the track playing is picked up again at the place it is at, with nothing behind it."""
        self.refresh_upcoming()
        if self.cur is not None and self.player.state in ("playing", "paused") and self.player.handed() and self._sleep_ends(self.cur):
            self.player.seek(self.player.position())

    def _album_run(self, qid):
        """The tracks from this one on that count as 'this album' for the sleep timer: in playing order, up to the first
        one that is followed by a track of another album or by nothing. With Repeat one it is the one track that plays."""
        it = self.item(qid)
        if it is None:
            return []
        out, a = [qid], it["t"].get("album_id")
        if a is None or qid not in self.order or self.settings.get("repeat") == "one":
            return out
        for q in self.order[self.order.index(qid) + 1:]:
            n = self.item(q)
            if n is None or n["t"].get("album_id") != a:
                break
            out.append(q)
        return out

    def _sleep_ends(self, qid):
        """Whether the sleep timer has the music stop when this track ends."""
        z = self.sleep
        if not z or z["mode"] == "time" or self.item(qid) is None:
            return False
        return z["mode"] == "track" or len(self._album_run(qid)) <= 1

    def sleep_preview(self):
        """What 'after this track' and 'after this album' would mean right now: {'track': seconds until the track playing
        ends (None when nothing is there to play), 'album': seconds until its album ends, 'more': how many tracks of the
        album are still to come after this one}."""
        it = self.current()
        if it is None:
            return {"track": None, "album": None, "more": 0}
        live = self.player.state in ("playing", "paused")
        dur = (self.player.duration() if live else 0.0) or it["t"].get("duration") or 0.0
        left = max(0.0, dur - (self.player.position() if live else self.resume_pos))
        run = self._album_run(self.cur)
        rest = sum((self.item(q)["t"].get("duration") or 0.0) for q in run[1:])
        return {"track": left, "album": left + rest, "more": len(run) - 1}

    def sleep_state(self):
        """The timer for whoever shows it: None while it is off, else {'mode': 'track' | 'album' | 'time', 'left': seconds
        until the music stops as far as that can be told now (None: it cannot), 'more': tracks of the album still to come
        after this one, 'finish': the timed kind lets the track end first, 'fading': it is being turned down right now}."""
        z = self.sleep
        if not z:
            return None
        out = {"mode": z["mode"], "finish": bool(z.get("finish")), "fading": bool(z.get("fading")), "more": 0, "left": None}
        if z["mode"] == "time":
            out["left"] = max(0.0, z["at"] - time.monotonic())
        else:
            p = self.sleep_preview()
            out["left"], out["more"] = p[z["mode"]], p["more"]
        return out

    def sleep_said(self):
        """The timer in a sentence, as it stands now."""
        st = self.sleep_state()
        if not st:
            return "The sleep timer is off."
        left = f", in {in_words(st['left'], about=True)}" if st["left"] is not None else ""
        if st["mode"] == "track":
            return f"the music stops when this track ends{left}."
        if st["mode"] == "album":
            n = st["more"]
            return "the music stops when this album ends, " + (f"after {n} more track{'s' if n != 1 else ''}" if n else "which is after this track") + f"{left}."
        return f"the music stops in {in_words(st['left'])}" + (", once the track playing then has come to its end." if st["finish"] else ".")

    def _sleep_time_up(self):
        """The timed kind: it is time to turn the music down, or (finish) the time itself is up."""
        self._sleep_timer = 0
        z = self.sleep
        if not z or z["mode"] != "time":
            return False
        if self.player.state != "playing":              # nothing sounds: there is nothing to turn down or to wait for
            self._sleep_stop_here()
        elif z["finish"]:
            self.sleep = {"mode": "track"}
            self._sleep_applies()
            self.emit("sleep")
            self.notify("Sleep timer: the time is up, and " + self.sleep_said(), "ok", self._sleep_offer())
        else:
            z["fading"] = max(0.05, z["at"] - time.monotonic())
            self._sleep_fader = GLib.timeout_add(50, self._sleep_fade_step)
            self.emit("sleep")
        return False

    def _sleep_fade_step(self):
        z = self.sleep
        if not z or not z.get("fading"):
            self._sleep_fader = 0
            return False
        left = z["at"] - time.monotonic()
        if left <= 0:
            self._sleep_fader = 0
            self._sleep_stop_here()
            return False
        self.player.set_fade((left / z["fading"]) ** 2)
        return True

    def _sleep_stop_here(self):
        """The time is up. The music stops where it is, and the sound card is let go. Play goes on from this place: from a
        little before it, so that what was turned down is heard again."""
        z, self.sleep = self.sleep or {}, None
        st, it = self.player.state, self.current()
        if st in ("playing", "paused") and it is not None:
            back = (z.get("fading") or 0.0) + 2.0 if st == "playing" else 0.0
            self.resume_pos = max(0.0, self.player.position() - back)
            self._started_at = 0.0                      # neither played through nor skipped: it is picked up again later
            self.player.stop()
            self._session_dirty = True
            said = f"Sleep timer: the time was up, and the music has stopped. Play goes on with {it['t'].get('title') or 'the track'} where it left off."
        else:
            said = "Sleep timer: the time was up. Nothing was playing."
        self.player.set_fade(1.0)
        self.emit("sleep")
        self.notify(said, "ok")

    def _sleep_done(self, was, here=None):
        """The track the sleep timer waited for has ended, and the music has stopped. The queue moves on to the track
        after it without playing it, so that Play goes on from there. was: the track that ended. here: the track that had
        begun already (see _on_started); without it, the one that would have followed."""
        mode, self.sleep = (self.sleep or {}).get("mode"), None
        nxt = [here] if here is not None else self._next_qids(self.cur, 1)
        if not nxt and self._fill_endless():
            nxt = self._next_qids(self.cur, 1)
        self.resume_pos = 0.0
        if nxt and nxt[0] != self.cur:
            self.cur = nxt[0]
            self.emit("track", self.current())
        self._session_dirty = True
        self.emit("sleep")
        t, n = (was or {}).get("t") or {}, self.current()
        what = f"the album {t.get('album')}" if mode == "album" and t.get("album") else (t.get("title") or "the track")
        after = (f" Play goes on with {n['t'].get('title') or 'the next track'}." if n is not None and n is not was else
                 (" Play starts it again, because Repeat is on." if self.settings.get("repeat") != "off" else " That was the end of the queue."))
        self.notify(f"Sleep timer: {what} has ended, and the music has stopped.{after}", "ok")

    # ------------------------------------------------------------ player events
    def _credit_current(self, finished=False):
        it = self.current()
        if not it or not self._started_at:
            return
        if it["t"].get("outside"):                   # not in the library: there is nowhere to count it
            self._started_at = 0.0
            return
        dur = it["t"].get("duration") or 0
        pos = dur if finished else self.player.position()
        if finished or (dur and pos >= min(dur * 0.5, 240)):
            self.db.mark_played(it["t"]["id"], it["t"].get("album_id"))
        elif pos > 2:
            self.db.mark_skipped(it["t"]["id"])
        self._started_at = 0.0

    def _on_started(self, _p, plan):
        natural = not self._user_jump               # the track before it played to its end, and this one followed by itself
        if natural:
            self._credit_current(finished=True)
        self._user_jump = False
        self._errors = 0
        it = self.item(plan["qid"])
        if natural and self.cur is not None and self._sleep_ends(self.cur):
            # The sleep timer has the music stop after the track that has just ended, and this one had been given to the
            # sound engine before that was known (the timer was set in that track's very last moment).
            was = self.current()
            self.player.stop()
            return self._sleep_done(was, here=plan["qid"] if it is not None else None)
        if it is None:  # removed from the queue while its hand-over was already under way
            nxt = self._next_qids(self.cur, 1)
            return self.play_qid(nxt[0]) if nxt else self.player.stop()
        self.cur = plan["qid"]
        self._started_at = time.time()
        self._session_dirty = True
        self.emit("track", it)
        self.emit("gain", plan)
        self.refresh_upcoming()
        self._fill_endless()
        if plan.get("pending") or plan.get("open_end"):     # planned before it was measured, or before its last moments were looked at:
            self._measured(it["t"]["id"])                   # that may have arrived while it waited its turn
        if plan.get("room") != tone.room(self.settings):    # the tone controls were moved when this track was on its way already
            self._tone_moved()

    def _on_ended(self, _p):
        """The stream ran out. Normally that means the queue is finished; if tracks remain (a hand-over was missed), carry on."""
        self._credit_current(finished=True)
        if self.cur is not None and self._sleep_ends(self.cur):
            return self._sleep_done(self.current())
        nxt = self._next_qids(self.cur, 1)
        if not nxt and self._fill_endless():
            nxt = self._next_qids(self.cur, 1)
        if nxt:
            return self.play_qid(nxt[0])
        self.resume_pos = 0.0
        self._session_dirty = True

    def _on_error(self, _p, message, plan):
        if self.player.output_lost:
            # It is not the file: the next one would fail the same way. The queue stays where it is, whichever kind of output it is.
            if self.player.exclusive:
                return self.notify(f"Nothing can play right now: the sound card does not take the sound ({message.rstrip('. ')}). Exclusive output needs the card to itself and connected: "
                                   "is another app playing sound, or is the device unplugged? Press Play again when it is free, or switch the output back in Settings.", "warn", line=True)
            return self.notify(f"Nothing can play right now: {'Windows sound' if plat.WIN else 'the sound system (PipeWire or PulseAudio)'} does not take the sound ({message.rstrip('. ')}). Press Play again when it is back, or pick another output in Settings.", "warn", line=True)
        name = (plan or {}).get("track", {}).get("title", "this track")
        hint = " Exclusive output needs the sound card to itself: is another app playing sound? You can switch the output back in Settings." if self.player.exclusive else ""
        self.notify(f"Could not play {name}: {message}{hint}", "warn")
        self._errors += 1
        base = (plan or {}).get("qid", self.cur)
        nxt = self._next_qids(base, 1, skip={base})         # (with Repeat one as well: on to the next, not this one again)
        if nxt and self._errors < 4:
            self.play_qid(nxt[0])

    def _measured(self, tid):
        it = self.current()
        if it and it["t"]["id"] == tid and self.player.state in ("playing", "paused"):
            plan = self.make_plan(it)
            self.player.update_gain(plan, ramp=1.5)
            self.emit("gain", self.player.current)
        elif any(p.get("track", {}).get("id") == tid for p in self.player.waiting()):
            self.refresh_upcoming()             # one of the next tracks, not handed to the sound system yet: it gets its new plan
        return False

    def _loud_ended(self, away):
        """A run of measuring has nothing more to do. Tracks whose files were not there are still unmeasured: the count comes
        off the screen, and it is said once (not when the library check has just said that a drive is not there)."""
        if away:
            self.emit("loudness-idle", away)
            if away != self._away_told and not self._drive_trouble:
                self.notify(f"{away:,} track{'s' if away != 1 else ''} could not be measured for leveling: {'their files are' if away != 1 else 'its file is'} not there right now. "
                            "Mewsic tries again at the next library check.", "warn")
            self._away_told = away
        else:
            self._away_told = 0
        return False

    def _loud_progress(self, done, left):
        self.emit("loudness", done, left)
        if left == 0:
            self.db.set_meta("auto_target", loudness.auto_target(self.db.headroom_rows()))
            self.refresh_upcoming()
        return False

    def _on_setting(self, key, value):
        if key == "lookup_few" and value:
            GLib.idle_add(lambda: self.few_soon() and False)
        if key == "library_dirs" and isinstance(value, list):
            self.db.set_meta("library_dirs", value)         # see _settings_check
        if key in ("tone_on", "tone_bands"):
            if key == "tone_on" or self.settings.get("tone_on"):
                self._tone_moved()
                if key == "tone_on":
                    self.refresh_upcoming()
                else:                       # the next tracks' plans: once the sliders rest, not at every step of a drag
                    if self._resting:
                        GLib.source_remove(self._resting)
                    self._resting = GLib.timeout_add(300, self._rested)
        elif key in ("leveling_mode", "leveling_target", "leveling_prevent_clip", "dynamics"):
            self.player.set_float_path(self.settings.get("leveling_mode") != "off")
            it = self.current()
            if it and self.player.state in ("playing", "paused"):
                self.player.update_gain(self.make_plan(it), ramp=0.5)
                self.emit("gain", self.player.current)
            self.refresh_upcoming()
            if key == "leveling_mode":
                if value == "off":
                    self.loud.halt()            # off means off: nothing is read for leveling, and nothing that was on its way starts it again
                elif self.db.loudness_left(loudness.SCAN_VER) and (self.loud.stop.is_set() or not self.loud.running):
                    self.loud.set_workers(self.settings.get("loudness_workers"))
        elif key == "volume":
            self.player.set_volume(value)
        elif key == "loudness_workers":
            self.loud.set_workers(value, then_start=self.settings.get("leveling_mode") != "off" and bool(self.db.loudness_left(loudness.SCAN_VER)))
        elif key == "native_rate" and not value:
            self.player._release_rate()
        elif key in ("repeat", "endless"):
            self.refresh_upcoming(); self._fill_endless()

    def _tone_moved(self):
        """The tone controls were switched on or off, or moved. What they add needs room, and the room has to be there first,
        or the loudest notes are cut off for as long as it takes: so the track goes down (within an eighth of a second), and
        then the band goes up. The other way round, the band goes down first. While a slider is being drawn, one such step
        follows the other, each with what the sliders say by then."""
        p, it = self.player, self.current()
        plan = self.make_plan(it) if it and p.state in ("playing", "paused") else None
        if p.tone_switch(plan):
            return self.emit("gain", p.current) if plan else None
        if self._toning:
            return                          # the step that is under way looks at the sliders again when it is through
        want = tone.bands(self.settings)
        first = plan is not None and p.state == "playing" and tone.boost(want) > tone.boost(p.bands_set)
        if not first:
            p.set_bands(want)
        if plan:
            p.update_gain(plan, ramp=(0.12 if first else 0.3) if p.state == "playing" else 0)
            self.emit("gain", p.current)
        if first:
            def then():
                self._toning = 0
                p.set_bands(want)
                if tone.bands(self.settings) != want and self.settings.get("tone_on"):
                    self._tone_moved()
                return False
            self._toning = GLib.timeout_add(170, then)

    def _rested(self):
        self._resting = 0
        self.refresh_upcoming()
        return False

    _toning = 0             # the timer of a step of the tone controls that is under way
    _resting = 0            # ... and the one that waits for their sliders to rest

    def set_output(self, mode, device, label=""):
        """Switch the sound output (one rebuild of the audio path; playback carries on at the same spot). label: the device's
        name as the list shows it, kept so that Settings can still name it on a day it is not connected."""
        if (mode, device) == (self.settings.get("output_mode"), self.settings.get("output_device")):
            return
        self.settings.d["output_mode"], self.settings.d["output_device"], self.settings.d["output_label"] = mode, device, label
        self.settings.save()
        self.player.rebuild_output()
        self.player.set_float_path(self.settings.get("leveling_mode") != "off")
        self.refresh_upcoming()
        self.emit("output")

    # ------------------------------------------------------------ library actions
    def by_album(self, source):
        """Whether a list ("smart:random_albums", "pl:12") is made of whole albums, each in track order: Random albums, Newest
        albums and the auto playlists of those two kinds. Shuffle would take the albums apart."""
        kind = ""
        try:
            if source.startswith("smart:"):
                kind = source[6:]
            elif source.startswith("pl:"):
                p = self.db.playlist(int(source[3:]))
                if p and p["kind"] == "smart":
                    kind = json.loads(p["rule"] or "{}").get("kind") or ""
        except (ValueError, TypeError, AttributeError):
            pass
        return kind in ("random_albums", "newest_albums")

    def play_tracks(self, tracks, start=0, source=""):
        if not tracks:                  # (an empty list in the queue's place would take away what is in it)
            return self.notify("There is nothing in this list to play.", "info", line=True)
        if self.settings.get("shuffle") and self.by_album(source):
            self.settings.set("shuffle", False)          # as with the Random albums button: whole albums in order is the point of such a list
            self.notify("Shuffle is switched off: this list is whole albums, each in track order.", "info")
        self.set_queue(list(tracks), start=start, source=source)

    def play_album(self, aid, start=0):
        self.play_tracks(self.db.album_tracks(aid), start=start)

    def queue_album(self, aid, next_up=False):
        a = self.db.album(aid)
        self.enqueue(self.db.album_tracks(aid), next_up)
        if a:
            self.notify(f"{'Playing next' if next_up else 'Added to the queue'}: {a['title']}", "ok", self.undo_offer())

    def random_album_tracks(self, n=None, genre=None, exclude_genre=None):
        n = n or self.settings.get("random_album_count")
        albums = self.db.random_albums(n, genre=genre, exclude_genre=exclude_genre)
        return albums, [t for a in albums for t in self.db.album_tracks(a["id"])]

    def play_random_albums(self, n=None, append=False):
        albums, tracks = self.random_album_tracks(n)
        if not tracks:
            return self.notify("No albums in the library yet. Add your music folder in Settings.", "warn", line=True)
        if append:                          # (kept as it is before Shuffle is touched, so that undoing brings that back too)
            self._keep_for_undo(f"adding {len(albums)} random album{'s' if len(albums) != 1 else ''} to the queue", mode=True)
        if self.settings.get("shuffle"):    # whole albums in order is the point here; what is queued already keeps the order it has now
            self.items = list(self.shown())
            self.settings.set("shuffle", False)
        if append:
            n = len(self.items)
            self.enqueue(tracks, auto=True)
            self._undo[-1]["added"] = {i["qid"] for i in self.items[n:]}
        else:
            self.set_queue(tracks)
        self.notify(f"{'Added' if append else 'Playing'} {len(albums)} random album{'s' if len(albums) != 1 else ''}: " + ", ".join(a["title"] for a in albums[:4]) + ("..." if len(albums) > 4 else ""), "ok",
                    self.undo_offer() if append else ())

    def play_albums_shuffled(self, albums, what=""):
        """Random by album: the albums in random order, each one from its first track to its last."""
        albums = list(albums)
        random.shuffle(albums)
        tracks = [t for a in albums for t in self.db.album_tracks(a["id"])]
        if not tracks:
            return self.notify("No albums to play here.", "warn", line=True)
        if self.settings.get("shuffle"):  # whole albums in order is the point here
            self.settings.set("shuffle", False)
        self.set_queue(tracks)
        self.notify(f"Playing {len(albums)} album{'s' if len(albums) != 1 else ''}{what} in random order, each from start to finish. First up: {albums[0]['title']}", "ok")

    def play_random_from(self, albums, what=""):
        """Random albums out of a given set (the album wall while a filter is on), each in track order."""
        albums = [a for a in albums if a.get("ntracks")]
        if not albums:
            return self.notify("No albums to pick from here.", "warn", line=True)
        pick = random.sample(albums, min(len(albums), self.settings.get("random_album_count")))
        tracks = [t for a in pick for t in self.db.album_tracks(a["id"])]
        if self.settings.get("shuffle"):
            self.settings.set("shuffle", False)
        self.set_queue(tracks)
        self.notify(f"Playing {len(pick)} random album{'s' if len(pick) != 1 else ''}{what}: " + ", ".join(a["title"] for a in pick[:4]) + ("..." if len(pick) > 4 else ""), "ok")

    # ------------------------------------------------------------ hearts
    def set_loved(self, kind, id_, on, quiet=False):
        if isinstance(id_, str) or (kind == "track" and id_ < 0):
            return self.notify("This file is not in your library, so it cannot be given a heart. Add its folder under Settings, Music library, if you want to keep it here.", "info", line=True)
        at = self.db.set_loved(kind, id_, on)
        if kind == "track":
            for it in self.items:
                if it["t"]["id"] == id_:
                    it["t"]["loved"] = at
        self.emit("loved", kind, id_, bool(on))
        if not quiet:
            if kind == "album":
                a = self.db.album(id_) or {}
                name = a.get("title", "this album")
            else:
                name = (self.db.track(id_) or {}).get("title", "this track")
            self.notify(f"{name}: heart given. It is in Favorites now." if on else f"{name}: heart removed.", "ok")
        return at

    def is_loved(self, kind, id_):
        return self.db.val(f"SELECT loved FROM {'albums' if kind == 'album' else 'tracks'} WHERE id=?", (id_,)) is not None

    # ------------------------------------------------------------ genres
    def refresh_genres(self, then=None):
        """Work every album's genre out again in the background; pages redraw if anything changed."""
        if self._genre_job:
            return
        self._genre_job = True
        def work():
            try:
                n = genres.apply(self.db)
            except Exception as e:
                print("genres:", type(e).__name__, e); n = 0
            def fin():
                self._genre_job = False
                if n:
                    self.emit("library")
                self.emit("genres")
                if then:
                    then(n)
                return False
            GLib.idle_add(fin)
        threading.Thread(target=work, daemon=True, name="genres").start()

    def _genres_first(self, n):
        """Genres were worked out for the first time (the first start of a version that brings them, or a new vocabulary)."""
        src = self.db.genre_sources()
        total = sum(src.values()); have = total - src.get("", 0)
        if not total or self.restore_note:
            return
        b = self.upgrade_backup
        self.notify((f"Welcome to Mewsic {config.VERSION}. " if self.db.opened_ver < SCHEMA_VER else "")
                    + (f"The index as it was before is kept in {os.path.dirname(b['path'])} ({backup.fmt_size(b['size'])}). " if b else "")
                    + f"Genres are worked out for {have} of {total} albums: see Genres in the side panel, which can also look up the rest.", "ok")

    def set_genre(self, kind, target, family, styles):
        """kind 'artist' (target: name) or 'album' (target: album row). family None clears the hand-made setting."""
        if kind == "artist":
            (genres.set_artist(self.db, target, family, styles) if family else genres.clear_artist(self.db, target))
            what = target
        else:
            (genres.set_album(self.db, target, family, styles) if family else genres.clear_album(self.db, target))
            what = target["title"]
        said = f"{what}: genre set to {genres.label(family, styles)}." if family else f"{what}: your genre setting was removed."
        self.refresh_genres(then=lambda n: self.notify(said + f" {n} album{'s' if n != 1 else ''} updated. Your music files are not changed.", "ok"))

    def start_genre_lookup(self, again=False, limit=None, only_late=False):
        """limit: only the first so many artists. only_late: just the ones MusicBrainz was too busy for before."""
        if self.lookup and self.lookup.running:
            return
        if again:
            genres.forget_lookups(self.db)
        cands = genres.lookup_candidates(self.db)
        if only_late:
            cands = [c for c in cands if c["late"]]
        if not cands:
            return self.notify("No artists left to look up. Use 'Look again for the ones not found' on the Genres page to retry earlier misses.", "ok", line=True)
        left = len(cands)
        cands = cands[:limit] if limit else cands
        self._run_lookup(cands)
        self.notify(f"Looking up genres for {len(cands)} artist{'s' if len(cands) != 1 else ''}" + (f" of the {left}" if left > len(cands) else "") + f" at MusicBrainz, about {genres.lookup_minutes(len(cands))} min at their limit of one request a second. "
                    "If MusicBrainz is busy, Mewsic waits and tries those artists again. Keep using Mewsic meanwhile; nothing is saved until you review the results on the Genres page.", "busy", key="genres")

    def _run_lookup(self, cands, quiet=False):
        from . import genrelookup
        self._lookup_quiet = quiet
        self.lookup_note = ""
        self.lookup = genrelookup.Lookup(self.db, on_progress=lambda *a: GLib.idle_add(self._lookup_progress, *a), on_done=lambda s: GLib.idle_add(self._lookup_done, s))
        self.lookup_at = (0, len(cands), "")
        self.lookup.start(cands)
        self.emit("genres")

    FEW, FEW_EVERY = 10, 30 * 60          # 'a few at a time': so many artists, every so many seconds

    def _few_tick(self):
        """With 'Look genres up a few at a time' on: ten artists every half hour while Mewsic is open, until none are left."""
        if not self.settings.get("lookup_few") or time.monotonic() < self._few_at or (self.lookup and self.lookup.running):
            return True
        self._few_at = time.monotonic() + self.FEW_EVERY
        now = time.time()
        cands = [c for c in genres.lookup_candidates(self.db) if now - c["late"] > 6 * 3600]        # refused earlier today: not again just yet
        if cands:
            self._run_lookup(cands[:self.FEW], quiet=True)
        return True

    def few_soon(self):
        """The switch was just turned on: begin within a minute rather than in half an hour."""
        self._few_at = time.monotonic()
        self._few_tick()

    def stop_genre_lookup(self):
        if self.lookup and self.lookup.running:
            self.lookup.stop.set()
            self.notify("Stopping the genre lookup after the current artist...", "busy", key="genres")

    def _lookup_progress(self, i, n, name, note=""):
        self.lookup_at = (i, n, name)
        if note != self.lookup_note:
            self.lookup_note = note
            if note.startswith("MusicBrainz") and not self._lookup_quiet:
                self.notify(f"{note}. {i} of {n} artists are done. Nothing is needed from you.", "busy", key="genres")
        self.emit("genres")
        return False

    def _lookup_done(self, s):
        self.lookup_at = None
        self.lookup_note = ""
        w = genres.lookup_counts(self.db)["waiting"]
        review = f" {w} result{'s' if w != 1 else ''} wait{'s' if w == 1 else ''} for your review on the Genres page." if w else ""
        if self._lookup_quiet and not s["stopped"]:
            if s["found"] + s["unsure"]:
                left = len(genres.lookup_candidates(self.db))
                self.notify(f"Genre lookup, a few at a time: {s['found'] + s['unsure']} more artist{'s' if s['found'] + s['unsure'] != 1 else ''} found.{review} " + (f"{left} artists are left to ask about." if left else "That was the last of them."), "quiet")
            self.emit("genres")
            return False
        head = "Genre lookup stopped" if s["stopped"] else ("Genre lookup could not go on" if s["error"] else "Genre lookup finished")
        why = f" MusicBrainz could not be reached ({s['error']}); try again later." if s["error"] else ""
        late = f" {s['again']} of them answered only on a later try." if s["again"] else ""
        busy = (f" MusicBrainz stayed too busy for {s['failed']} artist{'s' if s['failed'] != 1 else ''}, even after three more tries over several minutes. They stay on the list and come first next time." if s.get("busy") else
                (f" {s['failed']} failed." if s["failed"] and not s["error"] else ""))
        self.notify(f"{head}: {s['asked']} of {s['total']} artists asked, {s['found']} found, {s['unsure']} found but unsure, {s['none']} not listed there.{late}{busy}{why}{review}", "warn" if s["error"] or s.get("busy") else "ok", key="genres")
        self.emit("genres")
        return False

    def decide_lookups(self, keys, accept):
        keys = list(keys)
        genres.decide(self.db, keys, accept)
        if accept:
            self.refresh_genres(then=lambda n: self.notify(f"Saved the genres of {len(keys)} artist{'s' if len(keys) != 1 else ''}: {n} album{'s' if n != 1 else ''} updated. "
                                                           "They are kept in Mewsic's index; your music files are not changed.", "ok"))
        else:
            self.notify(f"Discarded {len(keys)} lookup result{'s' if len(keys) != 1 else ''}.", "ok")
            self.emit("genres")

    # ------------------------------------------------------------ composers
    def composers(self):
        if self._composers is None:
            from . import composers
            self._composers = composers.Index(self.db)
        return self._composers

    # ------------------------------------------------------------ backups
    def backup_folder(self):
        return backup.folder(self.settings)

    def backup_now(self, label="", quiet=False):
        if self._backup_job:
            return
        self._backup_job = True
        d = self.backup_folder()
        if not quiet:
            self.notify("Making a backup of Mewsic's index and settings...", "busy", key="backup")
        def work():
            try:
                r, err = backup.make(d, label), None
            except Exception as e:
                r, err = None, f"{e}" or type(e).__name__
                print("backup:", type(e).__name__, e)
            def fin():
                self._backup_job = False
                if err:
                    self.notify(f"The backup could not be made: {err}. Folder: {d}", "warn", key="backup")
                elif not quiet:
                    self.notify(f"Backup made: {r['tracks']} tracks, {r['measured']} loudness measurements, {backup.fmt_size(r['size'])}, in {d}", "ok", key="backup")
                else:
                    print(f"backup: {r['name']} ({backup.fmt_size(r['size'])}, {r['seconds']} s)")
                self.emit("backup")
                return False
            GLib.idle_add(fin)
        threading.Thread(target=work, daemon=True, name="backup").start()

    def _backup_tick(self):
        try:
            if self.settings.get("backup_auto") and not self._backup_job and self.db.val("SELECT COUNT(*) FROM tracks") and backup.due(self.backup_folder()):
                self.backup_now(quiet=True)
        except Exception as e:
            print("backup check:", e)
        return True

    # ------------------------------------------------------------ playlists
    def smart_tracks(self, rule, reroll=False):
        """rule: dict(kind, n, genre, exclude_genre); the last two a name (rules made before 1.5) or a list of picks. Random lists stay put until rerolled."""
        key = json.dumps(rule, sort_keys=True)
        kind, n = rule.get("kind", "random"), int(rule.get("n") or 100)
        if kind in ("random", "random_albums", "never") and not reroll and key in self._smart_cache:
            return self.db.tracks_by_ids(self._smart_cache[key])
        if kind == "loved":
            tracks = self.db.loved_tracks(rule.get("genre"), rule.get("exclude_genre"))
            return tracks[:n] if rule.get("limit") else tracks
        if kind == "random_albums":
            _, tracks = self.random_album_tracks(int(rule.get("n") or self.settings.get("random_album_count")), rule.get("genre"), rule.get("exclude_genre"))
        elif kind == "newest_albums":
            tracks = [t for a in self.db.albums(order="newest", genre=rule.get("genre"), exclude_genre=rule.get("exclude_genre"), limit=int(rule.get("n") or 12)) for t in self.db.album_tracks(a["id"])]
        else:
            tracks = self.db.smart_tracks(kind if kind in ("random", "newest", "recent", "most", "never", "forgotten") else "random", n, rule.get("genre"), rule.get("exclude_genre"))
        self._smart_cache[key] = [t["id"] for t in tracks]
        return tracks

    def playlist_tracks(self, pid, reroll=False):
        p = self.db.playlist(pid)
        if not p:
            return []
        if p["kind"] == "smart":
            return self.smart_tracks(json.loads(p["rule"] or "{}"), reroll)
        return self.db.tracks_by_ids(self.db.playlist_track_ids(pid))

    def export_m3u(self, tracks, path):
        """Saves a list as a playlist file. The file is complete before it takes the place of one that is there already, and
        the only kind of file whose place it takes is a playlist."""
        real = os.path.realpath(path)               # (a link stays one: what it leads to is written)
        if os.path.exists(real) and not (os.path.isfile(real) and {os.path.splitext(x)[1].lower() for x in (path, real)} <= {".m3u", ".m3u8"}):
            return self.notify(f"{os.path.basename(path)} is there already and is not a playlist file (.m3u8 or .m3u), so it was left alone. Choose another name.", "warn", line=True)
        try:
            lines = ["#EXTM3U"]
            for t in tracks:
                p = t["path"]
                if p != p.strip() or len(p.splitlines()) != 1:      # a line break in the name of a file, or a space at its end: as an address
                    p = Gst.filename_to_uri(p)
                lines += [f"#EXTINF:{int(t.get('duration') or 0)},{t.get('artist', '')} - {t.get('title', '')}", p]
            plat.write_whole(real, "\n".join(lines) + "\n")
        except Exception as e:
            return self.notify(f"The playlist could not be saved to {path}: {getattr(e, 'strerror', None) or e}. " + ("What was there is as it was." if os.path.exists(real) else "Nothing was written."), "warn", line=True)
        self.notify(f"Playlist saved to {path}", "ok")

    # ------------------------------------------------------------ files from outside, playlist files
    def _tracks_for(self, paths, progress=None):
        """Track dicts for these files: the library's own rows where there are any. Runs in a worker thread."""
        roots = self.settings.get("library_dirs") or []
        out, told = [], time.monotonic()
        for n, p in enumerate(paths):
            t = opened.library_track(self.db, p, roots) or self._outside.get(p)
            if t is None:
                t = self._outside[p] = opened.outside_track(p, self.outside_albums)
            out.append(t)
            if progress and time.monotonic() - told > 1.0:
                told = time.monotonic(); progress(n + 1, len(paths))
        return out

    def open_files(self, paths, play=True, on_lists=None):
        """Files, folders and playlist files handed over by the file manager (play=True: they start at once, and what was in the queue
        stays behind them) or dropped on the window (play=False: they go to the end of the queue). on_lists: takes the playlist files
        that were dropped; opened ones are simply played."""
        self._opening += 1
        self.notify("Opening what you gave Mewsic..." if play else "Looking at what was dropped...", "busy", key="open")
        def work():
            res = {"tracks": [], "lists": [], "other": 0, "bad": [], "lost": 0, "error": None}
            try:
                files, lists, res["other"], _folders = opened.collect(paths)
                tell = lambda n, of: GLib.idle_add(self.notify, f"Reading the files: {n} of {of}...", "busy", (), "open")
                res["tracks"] = opened.in_order(self._tracks_for(files, tell))
                if play or on_lists is None:
                    from . import plfiles
                    finder = plfiles.Matcher(self.db, self.settings.get("library_dirs") or [])
                    for l in lists:
                        try:
                            m = plfiles.match(self.db, l, finder)
                        except (OSError, ValueError) as e:
                            res["bad"].append(f"{os.path.basename(l)} could not be read: {getattr(e, 'strerror', None) or e}.")
                            continue
                        rows = {t["id"]: t for t in self.db.tracks_by_ids(m["ids"])}
                        for f in m["found"]:                 # in the order of the file; tracks outside the library play from where they are
                            if f is None:
                                res["lost"] += 1
                            else:
                                res["tracks"] += [dict(rows[f])] if isinstance(f, int) else self._tracks_for([f])
                else:
                    res["lists"] = lists
            except Exception as e:
                import traceback; traceback.print_exc()
                res["error"] = str(e) or type(e).__name__
            GLib.idle_add(self._opened, res, play, on_lists)
        threading.Thread(target=work, daemon=True, name="open-files").start()

    def _opened(self, res, play, on_lists):
        self._opening -= 1
        tracks, lists = res["tracks"], res["lists"]
        if res["error"]:
            return self.notify(f"That could not be opened: {res['error']}", "warn", key="open", line=True)
        rest = " ".join(res["bad"] + ([f"{res['lost']} track{'s' if res['lost'] != 1 else ''} of the playlist could not be found."] if res["lost"] else [])
                        + ([f"{res['other']} other file{'s were' if res['other'] != 1 else ' was'} not music and left alone."] if res["other"] else []))
        if not tracks:
            if lists:
                self.over("open")
                return on_lists(lists)
            return self.notify(rest if res["bad"] else ("None of the tracks in that playlist could be found." if res["lost"] else "There was no music in that. Mewsic plays FLAC, MP3, Ogg, Opus, M4A, WAV, AIFF, WavPack, APE, WMA and DSF files."), "warn", key="open", line=True)
        name = tracks[0].get("title") or os.path.basename(tracks[0]["path"])
        n, out = len(tracks), sum(1 for t in tracks if t.get("outside"))
        idle = self.cur is None and self.player.state == "stopped"
        had = bool(self.items)
        if play:
            i = self.index_of(self.cur)
            at = i + 1 if i >= 0 else len(self.items)
            self.enqueue(tracks, True)
            if self.cur != self.items[at]["qid"]:
                self.play_qid(self.items[at]["qid"])
            said = f"Playing {name}" + (f" and {n - 1} more" if n > 1 else "") + (". Your queue goes on after " + ("them." if n > 1 else "it.") if at + n < len(self.items) else ".")
        else:
            self.enqueue(tracks)
            said = f"Added {name}" + (f" and {n - 1} more tracks" if n > 1 else "") + (" and started playing." if idle and not had else " to the end of the queue.")
        if out:
            said += (" It is" if n == 1 else (" They are" if out == n else f" {out} of them are")) + " not in your library, so Mewsic plays " + ("it" if out == 1 else "them") + " from where " + ("it is" if out == 1 else "they are") + " and does not add " + ("it." if out == 1 else "them.")
        self.notify(said + (" " + rest if rest else ""), "warn" if res["bad"] or res["lost"] else "ok", self.undo_offer(), key="open")
        if lists:
            on_lists(lists)
        return False

    def library_ids(self, ids):
        """Only the ids a playlist can hold, and a word about the ones it cannot."""
        ids = list(ids)
        keep = [i for i in ids if i is not None and i > 0]
        n = len(ids) - len(keep)
        return keep, (f" {n} file{'s' if n != 1 else ''} from outside your library {'were' if n != 1 else 'was'} left out, because playlists hold library tracks only." if n else "")

    def playlists_by_use(self):
        """The playlists something can be added to: the ones used last first, then the others in the side panel's order."""
        last = {pid: i for i, pid in enumerate(self.settings.get("pl_recent") or [])}
        return sorted([p for p in self.db.playlists() if p["kind"] == "manual"], key=lambda p: last.get(p["id"], len(last)))

    def used_playlist(self, pid):
        self.settings.set("pl_recent", [pid] + [i for i in (self.settings.get("pl_recent") or []) if i != pid][:29])

    def add_to_playlist(self, pid, ids, again=False):
        """Add tracks to the end of a playlist and say so, with a way back. What is in it already is not put in twice unless asked for."""
        p = self.db.playlist(pid)
        ids, left = self.library_ids(ids)
        if not p or not ids:
            return self.notify("Nothing was added." + left, "info", line=True)
        name, tracks = p["name"], lambda n: f"{n:,} track{'s' if n != 1 else ''}"
        one = (self.db.track(ids[0]) or {}).get("title") if len(ids) == 1 else None         # a single track is named: the next one may be playing by now
        old = self.db.playlist_track_ids(pid)
        have = set() if again else set(old)
        new = ids if again else [i for i in dict.fromkeys(ids) if i not in have]
        self.used_playlist(pid)
        if not new:
            return self.notify(f"{one or ('This track' if len(ids) == 1 else 'All ' + tracks(len(ids)))} {'is' if len(ids) == 1 else 'are'} in the playlist {name} already.", "info",
                               ([("Take it out", lambda: self.drop_from_playlist(pid, ids[0]), lambda: ids[0] in self.db.playlist_track_ids(pid))] if len(ids) == 1 else []) +
                               [("Add again", lambda: self.add_to_playlist(pid, ids, True), lambda: bool(self.db.playlist(pid)))], line=True)
        start = self.db.add_to_playlist(pid, new)
        self.emit("playlists")
        def undo():
            self.db.take_from_playlist(pid, start, new)
            self.emit("playlists"); self.notify(f"Taken out of the playlist {name} again: {tracks(len(new))}.", "ok")
        there = len(set(ids)) - len(new) if not again else 0
        self.notify((f"{one}: added to the playlist {name}, now {tracks(len(old) + 1)}." if one else f"Added {tracks(len(new))} to the playlist {name}.") + (f" The other {there:,} {'was' if there == 1 else 'were'} in it already." if there else "") + left, "ok",
                    [("Undo", undo, lambda: self.db.playlist_track_ids(pid)[len(old):] == list(new))])

    def drop_from_playlist(self, pid, tid):
        """Take one track out of a playlist, wherever it stands in it, with a way back."""
        p, old = self.db.playlist(pid), self.db.playlist_track_ids(pid)
        new = [i for i in old if i != tid]
        if not p or new == old:
            return
        def put(ids):
            self.db.set_playlist_items(pid, ids); self.emit("playlists")
        put(new)
        name = (self.db.track(tid) or {}).get("title") or "The track"
        def undo():
            if not self.db.playlist(pid):
                return self.notify(f"The playlist {p['name']} is not there any more.", "info", line=True)
            if self.db.playlist_track_ids(pid) != new:              # changed since: put it back at the end instead of undoing that too
                return self.add_to_playlist(pid, [tid])
            put(old); self.notify(f"{name} is back in the playlist {p['name']}.", "ok")
        self.notify(f"{name}: taken out of the playlist {p['name']}, now {len(new):,} track{'s' if len(new) != 1 else ''}.", "ok",
                    [("Undo", undo, lambda: bool(self.db.playlist(pid)) and tid not in self.db.playlist_track_ids(pid))])

    def import_playlists(self, paths, done):
        """Read playlist files and save each as a playlist. done(results, problems) runs in the window's thread."""
        self.notify("Reading the playlist" + ("s" if len(paths) != 1 else "") + " and finding the tracks in your library...", "busy", key="lists")
        def work():
            from . import plfiles
            good, bad = [], []
            finder = plfiles.Matcher(self.db, self.settings.get("library_dirs") or [])
            for p in paths:
                try:
                    good.append(plfiles.match(self.db, p, finder))
                except (OSError, ValueError) as e:
                    bad.append(f"{os.path.basename(p)} could not be read: {getattr(e, 'strerror', None) or e}.")
                except Exception as e:
                    import traceback; traceback.print_exc()
                    bad.append(f"{os.path.basename(p)} could not be read: {type(e).__name__}.")
            GLib.idle_add(fin, good, bad)
        def fin(good, bad):
            taken = {p["name"].casefold() for p in self.db.playlists()}
            for m in good:
                m["pid"] = None
                if not m["ids"]:
                    continue
                name, k = m["name"], 2
                while name.casefold() in taken:
                    name = f"{m['name']} ({k})"; k += 1
                taken.add(name.casefold())
                m["name"] = name
                m["pid"] = self.db.create_playlist(name)
                self.db.set_playlist_items(m["pid"], m["ids"])
            if any(m["pid"] for m in good):
                self.emit("playlists")
            done(good, bad)
            return False
        threading.Thread(target=work, daemon=True, name="playlist-import").start()

    # ------------------------------------------------------------ scans
    def leave_library(self):
        """The last music folder was taken off the list, and the user has agreed that its tracks leave the library."""
        if self.scanner.running:            # with the folder it was started with: it stops, and then it is this one's turn
            self.scanner.stop.set()
            GLib.timeout_add(200, lambda: self.leave_library() and False)
        elif not self.settings.get("library_dirs") and self.db.val("SELECT 1 FROM tracks LIMIT 1"):       # (no folder was added in the meantime)
            self.rescan(forget={p: v[0] for p, v in self.db.existing_files().items()})

    def rescan(self, quiet=False, forget=None):
        """forget: {path: id} of the tracks without a file that the user was shown and agreed to drop (see Scanner.start)."""
        dirs = self.settings.get("library_dirs") or []
        if not dirs and not forget:         # (never taken for "everything is gone": the setting may have been lost)
            return self.notify("No music folder set yet. Open Settings and add one.", "warn", line=True)
        if self.scanner.running:
            if forget:              # said, because the user has just agreed to something that now does not happen
                self.notify("The library is being checked right now. Press Forget missing tracks again when that has finished.", "info", line=True)
            return
        def done(s):
            def fin():
                if s.get("error") == "stopped":
                    return self.over("scan")
                self._drive_trouble = bool(s.get("held") or s.get("missing_dirs") or s.get("unread"))
                if s.get("error"):
                    self.notify(f"Library scan stopped: {s['error']}", "warn", key="scan")
                else:
                    miss = f" Not found right now: {', '.join(s['missing_dirs'])}." if s.get("missing_dirs") else ""
                    if s["added"] or s["changed"] or s["removed"] or not quiet or miss:
                        todo = self.db.loudness_left(loudness.SCAN_VER)
                        more = f" Measuring the loudness of {todo} tracks now, in the background (progress is at the bottom of the sidebar)." if todo > 20 and loudness.FFMPEG and self.settings.get("leveling_mode") != "off" else ""
                        n_ = lambda n, what: f"{n:,} {what}{'' if n == 1 else 's'}"
                        self.notify(f"Library checked: {n_(s['total'], 'track')} in {n_(s['albums'], 'album')} ({s['added']:,} new, {s['changed']:,} changed, {s['removed']:,} gone).{miss}{more}", "warn" if miss else "ok", key="scan")
                    if s.get("held"):
                        e = s.get("held_empty") or []
                        why = (f"The folder {e[0]} holds no music right now" if len(e) == 1 else f"{len(e)} music folders, {e[0]} among them, hold no music right now") if e else "That is a large part of a music folder"
                        self.notify(f"{s['held']:,} track{'s' if s['held'] != 1 else ''} could not be found this time. {why}, so {'they are' if s['held'] != 1 else 'it is'} kept, with loudness "
                                    "measurements and playlist places, in case a drive was not ready. If you did remove them: Settings, Music library, Forget missing tracks.", "warn")
                    elif s.get("odd") and (not quiet or s["added"]):
                        k = len(s["odd"]); print("names that are not valid text, left out:", *s["odd"][:200], sep="\n  ")
                        self.notify(f"{k} file{'s' if k != 1 else ''} or folder{'s' if k != 1 else ''} left out, because the name is not valid text (it was written in an old encoding), for example "
                                    f"{os.path.basename(s['odd'][0])}. Rename {'them' if k != 1 else 'it'} in {plat.FILES} and Mewsic finds {'them' if k != 1 else 'it'} at the next check.", "warn")
                    elif s.get("unread"):
                        if not quiet or s["closed"] != self.db.meta("closed_told", []):          # said once, not at every start
                            self.db.set_meta("closed_told", s["closed"])
                            one = s["unread"] == 1
                            self.notify((s["closed"][0] if one else f"{s['unread']} files or folders, {s['closed'][0]} among them,") +
                                        f" could not be read during the library check, so what the library has from {'there' if one else 'them'} was left as it is.", "warn")
                    elif self.db.meta("closed_told", []):
                        self.db.set_meta("closed_told", [])
                if s.get("unchanged"):
                    self.start_loudness()
                    return False             # nothing moved: no need to rebuild every page
                now = {t["id"]: t for t in self.db.tracks_by_ids([i["t"]["id"] for i in self.items])}
                for i in self.items:         # the queue knows its tracks as they are now: another title, another album
                    i["t"] = now.get(i["t"]["id"], i["t"])
                self.emit("library")
                self.start_loudness()
                return False
            GLib.idle_add(fin)
        if not quiet:
            self.notify("Checking your music folders...", "busy", key="scan")
        self.scanner.start(dirs, progress=(lambda t: GLib.idle_add(self.notify, t, "busy", (), "scan")) if not quiet else None, done=done, forget=forget)

    def start_loudness(self):
        """Measure what has not been measured. Only leveling uses the results, so while that is off nothing is read for it."""
        if self.settings.get("leveling_mode") == "off":
            return
        if self.db.loudness_left(loudness.SCAN_VER) and not self.loud.running:
            if not loudness.FFMPEG:
                return self.notify("Leveling needs ffmpeg, which is not installed. Run the installer again.", "warn")
            self.loud.start()

    # ------------------------------------------------------------ session
    def _tick(self):
        self._ticks = getattr(self, "_ticks", 0) + 1
        if self._ticks % 6 == 0:       # once a minute: hand memory that was freed back to the system
            plat.trim_memory()
        if self._session_dirty:
            self._session_dirty = False
            self.save_session()
        elif self.player.state == "playing":
            self.save_session(position_only=True)
        return True

    def save_session(self, position_only=False):
        """The queue goes to session.json when it changes; the spot in it goes to position.json every few seconds."""
        try:
            if not position_only or not os.path.exists(config.data_path("session.json")):
                idx = {i["qid"]: n for n, i in enumerate(self.items)}
                mark = time.time_ns()           # in both files: a spot belongs to the queue it was written with, and to no other
                outside = {i["t"]["id"]: {k: v for k, v in i["t"].items() if k != "prof"} | {"lufs": None, "peak": None, "scan_ver": 0} for i in self.items if i["t"].get("outside")}
                data = {"ids": [i["t"]["id"] for i in self.items], "order": [idx[q] for q in self.order if q in idx], "of": mark}
                if self.source:
                    data["source"], data["auto"] = self.source, [n for n, i in enumerate(self.items) if i.get("auto")]
                if outside:
                    used = {t["album_id"] for t in outside.values()}
                    data["outside"] = list(outside.values()); data["albums"] = [a for k, a in self.outside_albums.items() if k in used]
                self._write_json("session.json", data)
                self._session_id = mark
            self._write_json("position.json", {"cur": self.index_of(self.cur), "n": len(self.items), "of": self._session_id,
                                               "pos": self.player.position() if self.player.state != "stopped" else self.resume_pos})
        except Exception as e:
            print("session:", e)

    def _write_json(self, name, data):
        p = config.data_path(name)
        with open(p + ".tmp", "w") as f:
            json.dump(data, f)
        plat.replace(p + ".tmp", p)

    _session_id = None

    def _load_session(self):
        """The queue as it was when Mewsic closed. Whatever is wrong with the two files, Mewsic starts: nothing of them is
        taken over before all of it has been looked at."""
        try:
            with open(config.data_path("session.json"), encoding="utf-8") as f:
                data = json.load(f)
            number = lambda x: isinstance(x, int) and not isinstance(x, bool) and abs(x) < 2 ** 63
            ids = [i if number(i) else 0 for i in data.get("ids") or []]
            out = {t["id"]: t for t in data.get("outside") or [] if isinstance(t, dict) and number(t.get("id")) and t["id"] < 0 and isinstance(t.get("path"), str)}
            albums = {a["id"]: a for a in data.get("albums") or [] if isinstance(a, dict) and a.get("id")}
            files = {}
            for k, t in out.items():
                mine = opened.library_track(self.db, t["path"], self.settings.get("library_dirs") or [])        # its folder was added to the library since
                files[k] = mine or t
            by = {t["id"]: t for t in self.db.tracks_by_ids([i for i in ids if i > 0])}
            # A track that has left the library since leaves its place in the queue empty. (No other one can have its number.)
            there = [(n, t) for n, t in ((n, files.get(i) if i < 0 else by.get(i)) for n, i in enumerate(ids)) if t]
            items = self._wrap([t for _n, t in there])
            at = {n: i for (n, _t), i in zip(there, items)}
            auto, order = data.get("auto") or [], data.get("order") or []
            if not isinstance(order, list) or not all(number(n) for n in order) or sorted(order) != list(range(len(ids))):
                order = range(len(ids))
            order = [at[n]["qid"] for n in order if n in at]
            auto = [at[n] for n in auto if number(n) and n in at]
            source, mark = str(data.get("source") or ""), data.get("of")
        except FileNotFoundError:
            return
        except Exception as e:
            return print("session, the queue:", type(e).__name__, e)
        opened.after(out)
        self.outside_albums.update(albums)
        self._outside.update({t["path"]: t for t in files.values() if t.get("outside")})
        self.items, self.order, self.source, self._session_id = items, order, source, mark
        for i in auto:
            i["auto"] = True
        try:
            with open(config.data_path("position.json"), encoding="utf-8") as f:
                pos = json.load(f)
            here = at.get(pos["cur"]) if pos.get("n") == len(ids) and pos.get("of") == mark and number(pos["cur"]) else None
            sec = float(pos.get("pos") or 0)
            if here is not None:
                self.cur, self.resume_pos = here["qid"], sec if 0 <= sec < 1e7 else 0.0
        except FileNotFoundError:
            pass
        except Exception as e:
            print("session, the spot in it:", type(e).__name__, e)

    def shutdown(self):
        self._sleep_drop()
        self._credit_current()
        self.save_session()
        self.loud.halt()
        self.scanner.stop.set()
        if self.lookup:
            self.lookup.stop.set()
        if self.loud.running:
            time.sleep(0.3)      # give the measuring workers a moment to stop their helper processes
        self.player.shutdown()
        self.settings.save()
        self.db.close()
