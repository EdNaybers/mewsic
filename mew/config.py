"""Paths and settings. Settings are only ever written by the app (atomic write, one backup kept)."""
import os, re, json, threading, copy, shutil
from . import plat

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ART = os.path.join(ROOT, "art")
VERSION = "2.4.2"
AUTHOR = "Ed Naybers"
PACKAGE = "mewsic-player"             # the name of the .deb: another program has "mewsic"
HOMEPAGE = "https://github.com/EdNaybers/mewsic"
ISSUES = HOMEPAGE + "/issues"
RELEASES = HOMEPAGE + "/releases"
APP_ID = "io.github.ednaybers.Mewsic"
if os.path.exists(os.path.join(ROOT, "app.mewsic.Mewsic.desktop")):
    APP_ID = "app.mewsic.Mewsic"          # a copy installed before 2.0 keeps the id it had: its place in the dock and the files it opens hang on it


def _places():
    """(data, cache, backups, portable). Two ways of being installed:
    a folder of its own (install.sh): everything Mewsic stores stays inside that folder, in data/ and backups/;
    a package of the system: the program is read-only, and what it stores goes where the desktop's rules put it, in the user's home."""
    env = os.environ.get("MEWSIC_DATA")
    if env:
        return env, env, os.environ.get("MEWSIC_BACKUPS") or env.rstrip("/\\") + "-backups", True
    own = os.path.join(ROOT, "data")
    if os.path.isdir(own) and os.access(own, os.W_OK):
        return own, own, os.environ.get("MEWSIC_BACKUPS") or os.path.join(ROOT, "backups"), True
    return plat.places(ROOT, os.environ)


DATA, CACHE, BACKUPS, PORTABLE = _places()


def data_path(*parts):
    p = os.path.join(DATA, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def cache_path(*parts):
    """For what can be made again at any time (the small copies of covers)."""
    p = os.path.join(CACHE, *parts)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


def default_library():
    """The folder the desktop calls Music, if there is one."""
    try:
        from gi.repository import GLib
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_MUSIC)
    except Exception:
        d = None
    d = d or os.path.join(os.path.expanduser("~"), "Music")
    return [d] if os.path.isdir(d) and os.path.realpath(d) != os.path.realpath(os.path.expanduser("~")) else []


DEFAULTS = {
    "library_dirs": None,            # None = not chosen yet: the first-start setup proposes default_library()
    "theme": "aurora",
    "desktop_look": None,            # what the desktop looked like when it was last asked: [dark, accent color or None, high contrast], see housecat.py
    "playlist_themes": {},           # playlists that bring their own theme while they play: {"pl:12": "study", "smart:loved": "wisteria"}
    "side_closed": [],               # parts of the side menu that are folded away: auto, lists
    "volume": 1.0,
    "cover_size": 176,
    "zoom_main": 100,                # the main area's text, icons and pictures, in per cent
    "zoom_side": 100,                # the side panel's
    "resizing": "ask",               # larger and smaller in the main area: ask (first time) | sharp (copies for each size) | soft (no new files) | off
    "copies_base": 0,                # soft: the size whose copies serve every other size, in window pixels
    "covers_ahead": True,            # make the small copies of covers in the background before they are looked at
    "genres_albums": [[], []],       # the album wall's 'By genre' choice: [include, leave out], see db.genre_where
    "genres_artists": [[], []],
    "genres_composers": [[], []],
    "pl_recent": [],                # playlists something was added to, the latest first: the order of the lists that offer them
    "leveling_mode": "auto",         # off | track | album | auto
    "leveling_target": "auto",       # "auto" or a number in LUFS
    "leveling_prevent_clip": True,
    "dynamics": "natural",           # natural | gentle | strong  (quiet-passage lift)
    "tone_on": False,                # the ten-band equalizer (tone.py)
    "tone_bands": [0.0] * 10,        # its bands in dB, lowest first
    "output_mode": "auto",           # auto | device | exclusive
    "output_device": "",
    "output_label": "",              # that device as the list named it when it was chosen
    "native_rate": False,
    "shuffle": False,
    "repeat": "off",                 # off | all | one
    "endless": "off",                # off | album | tracks
    "random_album_count": 5,
    "sleep_minutes": 20,             # the sleep timer's own number of minutes, as it was set last
    "sleep_finish": False,           # the timed sleep timer lets the track that is playing finish first
    "compact": False,                # the compact player was showing when Mewsic closed
    "compact_top": True,             # the compact player stays above other windows (where the desktop lets a program ask for that)
    "compact_pos": None,             # Windows, X11: where the compact player stood, [x, y, width, height] in the screen's dots (place.py)
    "window_pos": None,              # Windows, X11: where the big window stood while it did not fill the screen, [x, y]
    "compact_pin": None,             # Wayland: where the pinned compact player is, [from the right edge, from the bottom edge, its height then] (pin.py)
    "compact_pin_screen": "",        # ... and on which screen (its connector's name; "": the one in use)
    "wake_failed": "",               # COSMIC: the version of its window manager that did not bring the minimized big window back (App._aside_way)
    "resume_play": False,
    "viz_scene": "warp",
    "viz_quality": 720,
    "viz_fps": 60,
    "viz_colors": "cover",           # cover | theme
    "lookup_few": False,             # look genres up online by itself, ten artists every half hour
    "starts": 0,                     # how often Mewsic was started, counted up to 2
    "welcomed": False,               # the first-start setup was shown
    "default_asked": False,          # whether it has offered to open music files for the file manager
    "open_before": {},               # which app opened each kind of music file before Mewsic was made the default
    "viz_yield": True,               # the visualizer draws lighter while the graphics chip is nearly full
    "perf_log": False,               # keep the performance log (data/perf.log)
    "animations": False,             # fades and slides; off, because every step of a fade is a redraw for the graphics chip
    "cat_dance": True,               # the header cat moves with the music
    "viz_favs": [],                  # hearted built-in scenes (MilkDrop's hearts are milk_favs)
    "viz_fav_cur": "",               # which favorite '♥ Favorites' is showing: 'milk:<file>' or 'scene:<id>'
    "milk_preset": "",               # MilkDrop preset showing now (path inside presets/milkdrop)
    "milk_change": "track",          # never | track | album  (pick a new random preset then)
    "milk_pool": "all",              # all | favs | a group folder: where random picks come from
    "milk_favs": [],
    "milk_bad": [],                  # presets that failed to load, left out of random picks
    "milk_crashes": 0,               # starts in a row that found MilkDrop had taken Mewsic down
    "art_auto": False,
    "lyrics_auto": False,
    "art_save_to_folder": False,
    "update_check": False,           # ask GitHub once a day whether there is a newer Mewsic (update.py)
    "update_last": 0,                # when it last asked by itself
    "update_told": "",               # the version it has told of
    "scan_on_start": True,
    "backup_auto": True,             # one backup of the index and settings a day
    "backup_dir": "",                # "" = config.BACKUPS
    "composer_view": "classical",    # classical | scores | all
    "loudness_workers": 0,           # 0 = automatic
    "window": [1280, 820, False],
    "window_at": 1.0,                # Windows: the screen scaling the window's size was noted at (uiscale.py)
}


def _read(path):
    """The settings in a file, or None when it is not there or does not hold settings (damaged, cut short, or something
    else than a list of settings, such as the word null)."""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) else None


def read_settings(path):
    """(settings as they stand in the file or None, where they came from). Where from: "" is the file itself. Without one,
    "newer" is what was being written when Mewsic was cut off between setting the old file aside and putting the new one in
    its place, as versions before 2.1.1 did (only a complete one reads); "backup" is the copy of the settings as they were
    before the last change; "lost" means that there were settings and none of them can be read; "new" that there never were any."""
    if not any(os.path.exists(path + x) for x in ("", ".bak", ".tmp")):
        return None, "new"
    d = _read(path)
    if d is not None:
        return d, ""
    for name, how in ((".tmp", "newer"), (".bak", "backup")):
        if name == ".tmp" and os.path.exists(path):
            continue                    # the file is there but damaged: a half-written newer one is no better
        d = _read(path + name)
        if d is not None:
            return d, how
    return None, "lost"


_ALSO = {"leveling_target": (int, float), "copies_base": (int, float)}       # settings that are a word or a number


def _fits(key, v):
    """Whether a value read from the file is of the kind the setting has. One that is not (a file edited by hand, or damaged
    in a way that still reads) is left out, and the setting keeps its default, instead of tripping Mewsic up somewhere later."""
    d = DEFAULTS[key]
    if key == "library_dirs":
        return v is None or (isinstance(v, list) and all(isinstance(x, str) for x in v))
    if key in ("window_pos", "compact_pos", "compact_pin"):
        return v is None or (isinstance(v, list) and len(v) == {"window_pos": 2, "compact_pos": 4, "compact_pin": 3}[key] and all(isinstance(x, int) and not isinstance(x, bool) and abs(x) < 1000000 for x in v))
    if key == "desktop_look":
        return v is None or (isinstance(v, list) and len(v) == 3 and isinstance(v[0], bool) and isinstance(v[2], bool)
                             and (v[1] is None or (isinstance(v[1], str) and re.fullmatch("#[0-9a-f]{6}", v[1]) is not None)))
    if key == "window":
        return isinstance(v, list) and len(v) == 3 and all(isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 100000 for x in v[:2]) and isinstance(v[2], bool)
    if isinstance(v, (int, float)) and not -1e15 < v < 1e15:        # (a file can also say Infinity, or not a number)
        return False
    if isinstance(v, _ALSO.get(key, ())) and not isinstance(v, bool):
        return True
    if isinstance(d, bool):
        return isinstance(v, bool)
    if isinstance(d, (int, float)):
        return isinstance(v, (int, float)) and not isinstance(v, bool)
    return d is None or isinstance(v, type(d))


class Settings:
    def __init__(self, path=None):
        self.path = path or data_path("settings.json")
        self._lock = threading.RLock()
        self._listeners = []
        self.d = copy.deepcopy(DEFAULTS)
        loaded, how = read_settings(self.path)
        self.fresh = how == "new"                           # nobody has used Mewsic here before
        self.recovered = "" if self.fresh else how          # "", "newer", "backup" or "lost" (see read_settings): for a word to the user
        loaded = loaded or {}
        self.dropped = sorted(k for k, v in loaded.items() if k in DEFAULTS and not _fits(k, v))       # values of the wrong kind: left at their defaults
        self.d.update({k: v for k, v in loaded.items() if k not in self.dropped})
        if loaded and "resizing" not in loaded:        # up to 1.7 sizes could simply be changed: whoever has done so is not asked about it now
            self.d["resizing"] = "sharp" if self.d.get("zoom_main", 100) != 100 or self.d.get("cover_size", 176) != 176 else "ask"
        if how == "lost":
            # No guess at the music folders: a library check with other folders than the library's own takes every track for
            # removed. Core looks the folders up in the index (Core._settings_check); failing that, the user is asked.
            self.d["library_dirs"] = []
        elif self.d.get("library_dirs") is None and not self.fresh and "welcomed" not in loaded:        # settings from before 2.0, never changed
            self.d["library_dirs"] = default_library()
        if self.d.get("theme") == "sakura":      # 1.1: the pink theme became the purple one
            self.d["theme"] = "wisteria"

    def get(self, key):
        with self._lock:
            return self.d.get(key, DEFAULTS.get(key))

    def set(self, key, value, save=True):
        with self._lock:
            if self.d.get(key) == value:
                return
            self.d[key] = value
            if save:
                self.save()
        for fn in list(self._listeners):
            try:
                fn(key, value)
            except Exception as e:  # a listener must never break a settings change
                print("settings listener:", e)

    def on_change(self, fn):
        self._listeners.append(fn)

    def save(self):
        """Written beside the file and put in its place in one step, so there is never a moment without a settings file. What
        was there before is kept as a copy (.bak), but only if it reads: a damaged file never takes the place of a good copy."""
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.d, f, indent=1, sort_keys=True)
            if _read(tmp) is None:              # verify it reads before it replaces anything
                raise OSError(f"the settings could not be written to {tmp}")
            if _read(self.path) is not None:
                try:
                    shutil.copyfile(self.path, self.path + ".bak.tmp")
                    plat.replace(self.path + ".bak.tmp", self.path + ".bak")
                except OSError:
                    pass
            plat.replace(tmp, self.path)
