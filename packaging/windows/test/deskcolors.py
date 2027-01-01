"""Windows only: dark or light and the accent color, changed the way Windows' own Settings change them, and put back.
Writing both into the registry is not the same. Windows 10 (and Server 2022) writes its own accent color over it when light
turns to dark, so a test that only wrote there would see a color come and go that nobody picked. What the Settings call for
an accent color is not documented (uxtheme, number 122); where it is missing or does nothing, the registry has to do."""
import ctypes, time, winreg
from ctypes import wintypes

MODE = (r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", "AppsUseLightTheme")
ACCENT = (r"Software\Microsoft\Windows\DWM", "AccentColor")
Pair = wintypes.DWORD * 2               # the color of the start menu, the accent color: 0x00BBGGRR


def read(place):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, place[0]) as k:
            return winreg.QueryValueEx(k, place[1])[0]
    except OSError:
        return None


def write(place, value):
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, place[0]) as k:
        if value is not None:
            winreg.SetValueEx(k, place[1], 0, winreg.REG_DWORD, value)
        elif read(place) is not None:
            winreg.DeleteValue(k, place[1])


class Desktop:
    def __init__(self):
        self.had = [(place, read(place)) for place in (MODE, ACCENT)]
        self.first, self.notes = None, []
        try:
            ux = ctypes.WinDLL("uxtheme")
            get, self.pick = ux.GetUserColorPreference, ux[122]
            for f in (get, self.pick):
                f.argtypes, f.restype = (ctypes.c_void_p, ctypes.c_bool), ctypes.c_long
            now = Pair()
            if get(now, False) == 0:
                self.first = tuple(now)
        except (AttributeError, OSError):
            pass

    def set(self, dark, accent):
        """accent: #rrggbb. Comes back when it stands in the registry, where programs read it."""
        r, g, b = (int(accent[i:i + 2], 16) for i in (1, 3, 5))
        want = b << 16 | g << 8 | r
        there = lambda: (read(ACCENT) or 0) & 0xFFFFFF == want
        t = time.monotonic()
        write(MODE, 0 if dark else 1)
        if self.first is not None:
            self.pick(Pair(self.first[0], want), True)
            while not there() and time.monotonic() - t < 2:
                time.sleep(0.01)
        how = "Windows wrote it"
        if not there():
            write(ACCENT, 0xFF000000 | want); how = "the test wrote it"
        self.notes.append(f"{accent}: {how} after {1000 * (time.monotonic() - t):.0f} ms")
        self.at = time.monotonic()

    def says(self):
        """(dark, accent) as the registry has it now."""
        c = read(ACCENT)
        return read(MODE) == 0, None if c is None else "#%02x%02x%02x" % (c & 255, c >> 8 & 255, c >> 16 & 255)

    def still(self, dark, accent):
        """Is it still what was picked? If Windows has written something else since, it is picked again, and noted."""
        if self.says() == (dark, accent):
            return True
        if time.monotonic() - self.at > 1.5:
            self.notes.append(f"Windows has made it {self.says()} since, picked again")
            self.set(dark, accent)
        return False

    def back(self):
        if self.first is not None:
            self.pick(Pair(*self.first), True); time.sleep(0.5)
        for place, value in self.had:
            write(place, value)
        print("MEASURED the desktop's colors: it had", self.had[0][1], self.had[1][1] is not None and hex(self.had[1][1]), "and", self.first and [hex(x) for x in self.first], "|", "; ".join(self.notes), flush=True)
