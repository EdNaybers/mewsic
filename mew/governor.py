"""Keeps the visualizer from crowding the rest of the desktop off the graphics chip.

A visualizer is the one part of Mewsic that draws all the time. On a small graphics chip that also draws the desktop, a
heavy MilkDrop preset at 60 frames a second can fill the chip, and then everything on screen, the mouse pointer included,
starts to stutter. The governor watches how busy the chip is and, when it is nearly full, makes the visualizer draw fewer
frames and fewer lines; when there is room again it goes back up, carefully, so it does not swing back and forth.

Where the chip reports its load (AMD's driver does, in /sys/class/drm/card*/device/gpu_busy_percent) that reading is used,
together with Mewsic's own share of the chip's time when the kernel accounts for it. Where it does not, or where the
reading is plainly dead (zero while a visualizer is drawing), the governor falls back to noticing that frames arrive late.

Pure logic, no GTK: the views ask it for a frame-rate cap and a detail factor and feed it readings.
"""
import time

# steps, lightest work last: (fraction of the chosen detail, frames per second at most)
LADDER = ((1.0, 60), (1.0, 30), (0.75, 30), (0.5, 30), (0.5, 20), (0.375, 15))
HIGH = 80.0             # percent busy at which the visualizer gives way
ROOM = 66.0             # a step back up must leave the chip at or under this, by estimate
LATE = 0.80             # without a load reading: fewer than this share of the frames that were due counts as late
ON_TIME = 0.93          # ... and at least this share as on time (between the two nothing changes)
DOWN_AFTER = 2.0        # seconds over HIGH before a step down
UP_AFTER = 6.0          # seconds of room before a step up
FIRST_HOLD = 30.0       # after a step up that had to be taken back, wait this long before trying again; doubles each time
MAX_HOLD = 600.0


def cost(level):
    f, fps = LADDER[level]
    return f * f * fps


class Governor:
    def __init__(self, enabled=True, on_change=None):
        self.enabled = enabled
        self.on_change = on_change or (lambda gov, why: None)
        self.level = 0
        self.changed = -1e9           # when the level last changed
        self.last_dir = 0             # +1 the last change made the work lighter, -1 heavier
        self.over_since = None
        self.room_since = None
        self.late_since = None
        self.hold_until = 0.0
        self.hold = 0.0
        self.why = ""
        self.seen = None              # last reading, for Settings: (busy, me)
        self.steps = 0                # how often it gave way this session

    # ---- what the views ask
    def fps(self, wanted):
        return min(int(wanted), LADDER[self.level][1]) if self.enabled else int(wanted)

    def detail(self, wanted):
        if not self.enabled:
            return int(wanted)
        return max(120, int(round(wanted * LADDER[self.level][0] / 8.0)) * 8)

    def describe(self, wanted_fps, wanted_detail):
        if not self.enabled:
            return "off"
        s = f"{self.fps(wanted_fps)} frames a second at {self.detail(wanted_detail)} lines"
        if self.level:
            s += " (giving way to the desktop)"
        if self.seen and self.seen[0] is not None:
            s += f"; graphics chip {self.seen[0]:.0f}% busy"
            if self.seen[1] is not None:
                s += f", of which Mewsic {self.seen[1]:.0f}"
        return s

    def reset(self):
        self.level = 0; self.over_since = self.room_since = self.late_since = None; self.hold_until = 0.0; self.hold = 0.0; self.last_dir = 0

    def pause(self):
        """Nothing can be judged right now (the window is hidden, say): forget the running clocks, keep the level."""
        self.over_since = self.room_since = self.late_since = None

    # ---- readings
    def _set(self, level, now, why):
        level = max(0, min(len(LADDER) - 1, level))
        if level == self.level:
            return
        lighter = level > self.level
        if lighter and self.last_dir == -1 and now - self.changed < 12.0:
            # the step up just taken did not hold: do not try again for a while, and longer each time
            self.hold = min(MAX_HOLD, max(FIRST_HOLD, self.hold * 2))
            self.hold_until = now + self.hold
        if lighter:
            self.steps += 1
        self.level, self.changed, self.last_dir, self.why = level, now, (1 if lighter else -1), why
        self.over_since = self.room_since = self.late_since = None
        self.on_change(self, why)

    def feed(self, busy, me=None, now=None):
        """busy: how full the chip is, percent, smoothed over a second or two. me: Mewsic's own share of that, percent, if known."""
        if not self.enabled or busy is None:
            return
        now = time.monotonic() if now is None else now
        self.seen = (busy, me)
        if busy >= HIGH:
            self.room_since = None
            self.over_since = self.over_since if self.over_since is not None else now
            if now - self.over_since >= DOWN_AFTER and now - self.changed >= 2.5 and self.level < len(LADDER) - 1:
                self._set(self.level + 1, now, f"graphics chip {busy:.0f}% busy")
            return
        self.over_since = None
        if self.level == 0 or now < self.hold_until or now - self.changed < UP_AFTER:
            self.room_since = None
            return
        r = cost(self.level - 1) / cost(self.level)
        if me is not None and me >= 0:
            est = max(0.0, busy - min(me, busy)) + min(me, busy) * r
        else:
            est = busy * (1 + (r - 1) * 0.6)        # share unknown: assume most of the load is the visualizer's
        if est <= ROOM:
            self.room_since = self.room_since if self.room_since is not None else now
            if now - self.room_since >= UP_AFTER:
                self._set(self.level - 1, now, f"room again (chip {busy:.0f}% busy)")
        else:
            self.room_since = None

    def feed_frames(self, got, wanted, now=None):
        """For chips that do not report a load: frames a second drawn, and frames a second that were due, over the last couple of seconds."""
        if not self.enabled or wanted <= 0:
            return
        now = time.monotonic() if now is None else now
        self.seen = (None, None)
        if got < wanted * LATE:
            self.room_since = None
            self.late_since = self.late_since if self.late_since is not None else now
            if now - self.late_since >= 3.0 and now - self.changed >= 3.0 and self.level < len(LADDER) - 1:
                self._set(self.level + 1, now, f"frames arriving late ({got:.0f} of {wanted:.0f} a second)")
            return
        self.late_since = None
        if self.level == 0 or now < self.hold_until or now - self.changed < 20.0:
            self.room_since = None
            return
        if got >= wanted * ON_TIME:
            self.room_since = self.room_since if self.room_since is not None else now
            if now - self.room_since >= 10.0:
                self._set(self.level - 1, now, "frames on time again")
        else:
            self.room_since = None
