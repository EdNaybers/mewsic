"""Copycat: the themes that take their colors from the cover of the album that plays.

Two steps, both small enough to run when an album starts (a thousand pixels, a few dozen colors):

  tone(pixels)    what a cover is like: its main color, how much of the cover has that color, how strong it is, and
                  its second color if it has a clear one
  palette(tone)   the named colors a theme is made of (see themes.py), built on those

The rules of the second step are fixed, so that whatever the cover, the result is a dark theme that reads well:

  - The ground is dark, always. How dark is set by the version (LEVELS) and never by the cover: a white cover gives the
    same depth as a black one. "dark" is as deep as the hand-made dark themes, "dusk" a shade lighter, and neither
    comes near a light theme.
  - No mud. Dark orange is brown, dark yellow is olive, dark yellow-green is khaki: the ground never takes those hues.
    There it stays next to charcoal, or leans to the handsome neighbor (pine green, wine red), and the cover's color
    is left to what is light enough to carry it: gold, amber, lime.
  - One color (Prowl, Pounce): the ground is tinted with the cover's main color, what is marked is in it, and so are
    the buttons; the second accent is a quiet silver.
  - Two colors (Calico, Tabby): the ground is in one color and everything that is highlighted (what is marked, the play
    button, the sliders, the switches, the hearts) is in another, on every cover, as a calico cat is never of one color.
    The cover's own two where it has two; where it has one, that one and a metal that goes with it (see pair()).
  - Black is a color where it matters: a red and black cover has a black ground and red highlights in all four themes. And
    a red is shown as red as the ground lets it be read, not as a salmon.
  - A cover with no color to speak of (black and white, gray) gives charcoal and silver, or charcoal and gold in the
    two-color themes. So does no cover at all.
  - Everything is worked out in OKLCH, where equal numbers look equally light whatever the color, and is then checked
    as contrast the way WCAG counts it: NEED lists the pairs that are read against each other and the least contrast
    each must keep, and lightness is moved until it is there.
"""
import math


# ---------------------------------------------------------------- color arithmetic
def _lin(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c):
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def rgb_to_oklab(r, g, b):
    r, g, b = _lin(r), _lin(g), _lin(b)
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def _oklab_to_linear(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def _fits(rgb):
    return all(-0.0005 <= v <= 1.0005 for v in rgb)


def room(L, h):
    """The most colorfulness a screen can show at this lightness and hue."""
    a, b = math.cos(math.radians(h)), math.sin(math.radians(h))
    lo, hi = 0.0, 0.4
    for _ in range(16):
        mid = (lo + hi) / 2
        if _fits(_oklab_to_linear(L, a * mid, b * mid)):
            lo = mid
        else:
            hi = mid
    return lo


def oklch(L, C, h):
    """The sRGB color (r, g, b in 0..1) for this lightness, colorfulness and hue (degrees). Where a screen cannot show
    it, the colorfulness is brought down until it can; the lightness and the hue stay."""
    L = max(0.0, min(1.0, L))
    a, b = math.cos(math.radians(h)), math.sin(math.radians(h))
    rgb = _oklab_to_linear(L, a * C, b * C)
    if not _fits(rgb):
        C = room(L, h)
        rgb = _oklab_to_linear(L, a * C, b * C)
    return tuple(max(0.0, min(1.0, _gam(max(0.0, v)))) for v in rgb)


def lch(rgb):
    L, a, b = rgb_to_oklab(*rgb)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def hexof(rgb):
    return "#%02x%02x%02x" % tuple(int(round(max(0.0, min(1.0, v)) * 255)) for v in rgb)


def unhex(h):
    h = h.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255)


def luminance(rgb):
    r, g, b = (_lin(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    """How far apart two colors are for the eye, the way WCAG counts it: 1 (the same) to 21 (black on white)."""
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


# ---------------------------------------------------------------- what a cover is like
BINS = 36          # of the color circle, ten degrees each
SECOND_LIVELY = 0.040      # how lively a second color must be to count as one (0.045 until 2.3.2: the green of dark leaves fell just short)
SECOND_BESIDE = 0.065      # how much a second color must weigh beside the first
SECOND_BESIDE_STRONG = 0.055    # ... and a strong one: a red ship on a blue sea is seen though it is small. Skin beside blue is not strong.
SECOND_STRONG = 0.10
EDGE = 32          # the cover is looked at as this many pixels a side, picked out of its small copy unmixed


def _ramp(x, a, b):
    """0 at a, 1 at b, straight in between (a may be the larger one)."""
    return max(0.0, min(1.0, (x - a) / (b - a)))


def earth(h):
    """How much a hue is one of the earth's: orange, straw, yellow, where a color that is not strong is brown, tan,
    beige, skin or sepia, which nobody calls the color of a cover. 1 from 30 to 110 degrees, 0 before 15 and after 130."""
    return _ramp(h, 15, 30) if h < 30 else 1.0 if h <= 110 else _ramp(h, 130, 110)


def murk(h):
    """How much a hue turns to mud when it is made dark: orange to brown, yellow to olive, yellow-green to khaki.
    1 from 45 to 115 degrees, 0 before 32 and after 135."""
    return _ramp(h, 32, 45) if h < 45 else 1.0 if h <= 115 else _ramp(h, 135, 115)


def _apart(h1, h2):
    return abs((h1 - h2 + 180) % 360 - 180)


def tone(px, width, height, rowstride, channels):
    """(hue, amount, strength, second hue, its strength, black) of a picture's main color, or None for a picture without one.
    hue: in degrees around the OKLCH circle (30 red, 90 yellow, 145 green, 265 blue, 330 pink).
    amount: how much of the picture is in that color, 0 (a spot) to 1 (awash with it).
    strength: how lively the color is where it shows, 0 (a cast) to 1 (as strong as colors get).
    second hue: the picture's other clear color, a good way round the circle from the first, or None; with its strength.

    black: how much of the picture is black, 0 to 1.

    The main color is the one that the most of the picture has, with these weights: a lively pixel counts for more than
    a faint one; an earth color (brown, tan, beige, skin, sepia) counts only as far as it is stronger than those are;
    and of two colors that have about as much of the picture, the one that makes the handsomer dark theme wins.
    `px` is the picture's bytes, 8 bits a channel, as GdkPixbuf hands them out. Meant for EDGE x EDGE unmixed pixels."""
    area = [0.0] * BINS; live = [0.0] * BINS; cs = [0.0] * BINS; ax = [0.0] * BINS; ay = [0.0] * BINS; raw = [0.0] * BINS; count = [0] * BINS
    colored = []                                    # (hue, how much of a color the pixel is) for every pixel that has one
    n = 0
    night = 0.0                                     # how much of the picture is black: all that is very dark, and dark gray
    for y in range(height):
        row = y * rowstride
        for x in range(width):
            i = row + x * channels
            L, a, b = rgb_to_oklab(px[i] / 255, px[i + 1] / 255, px[i + 2] / 255)
            n += 1
            C = math.hypot(a, b)
            if L < 0.32:                                    # black: very dark, and gray rather than a dark color (a maroon is no black)
                dk = 1.0 if L <= 0.22 else (0.32 - L) / 0.10
                night += dk if L <= 0.10 else dk * (1 - _ramp(C, 0.035, 0.075))
            if C < 0.022 or L < 0.08 or L > 0.97:           # gray, or so dark or so light that its color is anybody's guess
                continue
            h = math.degrees(math.atan2(b, a)) % 360
            k = int(h / (360 / BINS)) % BINS
            e = earth(h)
            floor = 0.022 + 0.030 * e                         # less colorful than this, and it is no color at all
            dark = min(1.0, (L - 0.08) / 0.12)                # (the darkest count for less: their hue is shaky)
            g = min(1.0, max(0.0, C - floor) / 0.06) * dark   # how much of a color this pixel is, 0 to 1
            wt = C ** 1.5 * dark                              # how lively it is
            area[k] += g * (1 + 5 * C); live[k] += max(0.0, C - 0.030 * e) ** 1.5 * dark
            raw[k] += wt; cs[k] += C * wt; ax[k] += a * wt; ay[k] += b * wt; count[k] += 1
            if g > 0:
                colored.append((h, g))
    if not n or not sum(count):
        return None
    def around(v, k):
        return sum(v[(k + d) % BINS] for d in (-2, -1, 0, 1, 2))        # a bin and its neighbors: fifty degrees of the circle
    def smooth(v):
        return [0.25 * v[k - 1] + 0.5 * v[k] + 0.25 * v[(k + 1) % BINS] for k in range(BINS)]
    def peaks(v):
        s = smooth(v)
        return [k for k in range(BINS) if s[k] > 0 and s[k] >= s[k - 1] and s[k] > s[(k + 1) % BINS]]
    def measure(k):
        """(hue, how lively, share of the picture's pixels) of the color around bin k."""
        wt = around(raw, k)
        if wt <= 0:
            return None
        return (math.degrees(math.atan2(around(ay, k), around(ax, k))) % 360, around(cs, k) / wt, around(count, k) / n)
    # the main color: the most of the picture, handsome hues before muddy ones; a picture of earth colors only has its cast
    best, top = None, 0.0
    for k in peaks(area):
        m = measure(k)
        if m is None or m[2] < 0.012:               # a dozen stray pixels of a color are not the cover's color
            continue
        score = around(area, k) * (1 - 0.45 * murk(m[0]))
        if score > top:
            best, top = k, score
    if best is None:
        k = max(range(BINS), key=lambda i: smooth(raw)[i])
        m = measure(k)
        if m is None or m[2] < 0.012:
            return None
        best = k
    hue, lively, spot = measure(best)
    if lively < 0.032:                                      # a breath of color over a gray picture
        return None
    wash = sum(g for h, g in colored if _apart(h, hue) <= 40) / n
    amount = max(0.0, min(1.0, (wash - 0.02) / 0.38))
    strength = max(0.0, min(1.0, (lively - 0.028) / 0.105)) * min(1.0, spot / 0.03) ** 0.5
    # the second color: the liveliest of the others that is a clear color and has a place of its own on the circle
    # (a peak of its own, a good way from the first, in a fiftieth of the picture or more, and not next to nothing beside
    # the first). How much there is of a color is taken where it is fullest, one bin to either side included, so that a
    # cover does not change its mind over a pixel.
    def fullest(k):
        return max(around(live, (k + d) % BINS) for d in (-1, 0, 1))
    hue2, strength2, top = None, 0.0, 0.0
    for k in peaks(live):
        m = measure(k)
        if m is None or _apart(m[0], hue) < 55 or m[2] < 0.02 or m[1] < SECOND_LIVELY:
            continue
        if fullest(k) > top and fullest(k) >= (SECOND_BESIDE_STRONG if m[1] >= SECOND_STRONG else SECOND_BESIDE) * fullest(best):
            top = fullest(k)
            hue2, strength2 = m[0], max(0.0, min(1.0, (m[1] - 0.028) / 0.105)) * min(1.0, m[2] / 0.03) ** 0.5
    return (round(hue, 1), round(amount, 3), round(strength, 3), None if hue2 is None else round(hue2, 1), round(strength2, 3), round(night / n, 3))


# ---------------------------------------------------------------- the colors of a theme
# How light the four grounds, the lines and the writing are (OKLCH lightness: 0 black, 1 white). The hand-made dark
# themes have their grounds between 0.14 and 0.35 and their lines up to 0.42; the light ones start at 0.77.
LEVELS = {
    "dark": {"bg": (0.160, 0.197, 0.241, 0.293), "line": 0.352, "text": 0.940, "dim": 0.725, "accent": 0.710, "steel": 0.780, "silver": 0.810, "tint": 1.0},
    "dusk": {"bg": (0.255, 0.295, 0.340, 0.395), "line": 0.455, "text": 0.955, "dim": 0.800, "accent": 0.760, "steel": 0.830, "silver": 0.860, "tint": 0.82},
}
CEILING = 0.47             # no ground or line of any version is lighter than this
NEUTRAL_HUE = 262          # the cast of charcoal and silver: a cool gray
STEEL_HUE = 250            # ... and of what is marked in it (the place you are, the track that plays): steel, a touch bluer
BRIGHT_FILL = (31.5, 205)   # hues between these (orange, gold, green, sea green) make bright buttons with dark writing
YELLOW_ENDS = 112          # up to here a hue is yellow, past it yellow-green (the purest yellow a screen has is at 110)
# How colorful a ground may get, as a share of its lightness, around the circle. Dark blue, violet, wine red and pine
# green stay handsome when they are strong. Dark orange is brown, dark yellow is olive, dark yellow-green is khaki: there
# the ground stays next to charcoal and the color is left to what is light enough to carry it (see murk()).
_TINT = ((0, 0.25), (18, 0.27), (28, 0.20), (38, 0.09), (46, 0.035), (60, 0.03), (112, 0.03), (116, 0.10), (125, 0.125), (140, 0.14), (180, 0.14),
         (215, 0.15), (240, 0.18), (262, 0.23), (285, 0.30), (310, 0.30), (335, 0.28), (360, 0.25))
# How much lighter than elsewhere the accent is, around the circle: gold, yellow and lime are themselves only when light
# (the same colors a little darker are tan, mustard and olive).
_LIFT = ((0, 0.0), (30, 0.0), (50, 0.035), (70, 0.075), (95, 0.10), (118, 0.085), (135, 0.05), (150, 0.02), (200, 0.02), (225, 0.0), (360, 0.0))
# The least contrast between colors that are read against each other. (WCAG asks 4.5 for writing and 3 for shapes.)
NEED = (("text", "bg3", 7.0), ("dim", "bg2", 4.8), ("dim", "bg3", 4.0), ("accent_text", "bg2", 5.6), ("accent_text", "bg3", 4.6),
        ("accent", "bg2", 4.5), ("accent2", "bg2", 6.0), ("heart", "bg2", 4.5), ("on_accent", "accent", 5.0),
        ("on_fill", "fill", 4.6), ("on_fill", "fill2", 4.2), ("fill", "bg1", 2.2), ("line", "bg1", 1.3))


def _table(t, hue):
    for (h0, s0), (h1, s1) in zip(t, t[1:]):
        if h0 <= hue <= h1:
            return s0 + (s1 - s0) * (hue - h0) / (h1 - h0)
    return t[0][1]


def tint_room(hue):
    return _table(_TINT, hue)


def ground_hue(hue):
    """The hue the ground is tinted with for a cover of this hue. The same, except where a neighbor is the handsomer
    dark color: red and red-orange lean to wine red (a dark red with any orange in it is brown, the more so the fainter
    it is), yellow-green leans to pine green."""
    if 16 < hue < 46:
        return 16 - (hue - 16) * 0.1
    if YELLOW_ENDS < hue < 150:
        return 150 - (150 - hue) * 0.4
    return hue


def accent_hue(hue):
    """The hue of what is marked for a cover of this hue. The same, except between gold and green, where a color
    reads as neither: yellow is kept on the golden side, yellow-green is taken a little way to green."""
    if 92 < hue <= YELLOW_ENDS:
        return 92 + (hue - 92) * 0.35
    if YELLOW_ENDS < hue < 135:
        return hue + (135 - hue) * 0.35
    return hue


def fill_hue(hue):
    """The hue of the play button and the sliders. They are larger and darker than writing, and there the stretch
    between gold and green turns to mustard and pea green: yellow gives a golden button, yellow-green a leaf green one."""
    if 86 < hue <= YELLOW_ENDS:
        return 86 + (hue - 86) * 0.3
    if YELLOW_ENDS < hue < 140:
        return 140 - (140 - hue) * 0.35
    return hue


def _deep(hue):
    """How much a highlight of this hue gains from being deeper and fuller: all for the reds (lighter, a red is a salmon
    or a pink), nothing from orange on (lighter, those are gold) and nothing for the cool colors."""
    hue %= 360
    return 1.0 if hue <= 30 or hue >= 350 else _ramp(hue, 44, 30) if hue < 180 else _ramp(hue, 330, 350)


def _clear(L, C, hue, grounds, need, step=0.006, stop=0.985):
    """The color (L, C, hue) made lighter, if it must be, until it has this much contrast with every ground."""
    while True:
        c = oklch(L, C, hue)
        if all(contrast(c, g) >= need for g in grounds) or L >= stop:
            return c
        L += step


# ---------------------------------------------------------------- two colors (Calico, Tabby)
# A ground takes a cover's hue where that hue stays a color when it is dark (carries): not from orange-red through orange
# and yellow to where yellow ends, where a dark ground is cocoa, brown or olive. The two tables say what goes with a
# color the cover has only one of: a metal for the highlights over a ground that has the cover's color (gold; copper
# where gold would be too near the cover's own color or sits badly, over yellow-green and sea green), and a night blue
# for the ground under a cover's orange, gold or yellow.
GOLDEN = (34.0, YELLOW_ENDS)
_METAL = ((0, 82), (20, 84), (34, 86), (112, 66), (135, 72), (152, 80), (168, 80), (182, 66), (212, 66), (236, 84), (275, 86), (310, 88), (345, 84), (360, 82))
_NIGHT = ((0, 232), (34, 232), (60, 250), (85, 262), (112, 272), (360, 272))
GOLD = (84.0, 0.35)        # ... and the metal that goes with charcoal
BLACK_ENOUGH = 0.20        # this much of a red cover black (see tone), and black is one of its colors: the ground is black, not wine
BLACK_CLEAR = 0.50         # ... if its red is at least this strong
NIGHT_SHOWS = 0.9          # how much of the color it may have a night ground has


def carries(hue):
    """Whether a dark ground can have this hue and be a color (see GOLDEN)."""
    return not GOLDEN[0] < hue % 360 <= GOLDEN[1]


def _grounded(hue):
    """A cover's hue as the ground of the two-color themes takes it. The same, except at the two edges of what a ground
    can carry, where the one-color themes let the ground fade toward gray: a scarlet is taken as the red beside it and
    the first yellow-greens as the next ones, so that the ground has room to show its color (see _TINT)."""
    return 28.0 if 28 < hue <= GOLDEN[0] else 116.0 if GOLDEN[1] < hue < 116 else hue


def _vivid(hue, strength):
    """How colorful what is highlighted is, in a color of this hue and strength."""
    return 0.060 + 0.085 * strength + 0.020 * murk(hue)


def _between(h1, s1, h2, s2):
    """How far two highlight colors are from each other on the color plane (0.09: told apart at a glance)."""
    v1, v2 = _vivid(h1, s1), _vivid(h2, s2)
    return math.sqrt((v1 - v2) ** 2 + 4 * v1 * v2 * math.sin(math.radians(_apart(accent_hue(h1), accent_hue(h2))) / 2) ** 2)


def pair(t):
    """((hue, amount) of the ground, (hue, strength) of what is highlighted) of the two-color themes for a cover's tone.
    The two are always different colors:
      the cover has two colors      the ground has the main one, the highlights the second (the other way round where
                                    only the second can be a ground). Not where the second is a faint color near the
                                    first: there the cover counts as having one color.
      the cover has one color       the ground has it and the highlights are a metal that goes with it: gold, or copper.
                                    An orange, golden or yellow cover has its color in the highlights, over a night blue.
      ... and that color is a red,  black, with the cover's own red in the highlights: a red and black cover is a red and
      over a good part of black     black window, without a gold that is not on it (black_ground)
      the cover has none (or no     charcoal and gold
      cover)
    The ground of these themes shows its color even where little of the cover has it, as long as the color is a clear
    one: a black cover with a red figure gives a red ground here (and red marks on charcoal in the one-color themes)."""
    if not t:
        return None, GOLD
    hue, amount, strength, hue2, strength2, night = (tuple(t) + (None, 0.0, 0.0)[len(t) - 3:])[:6]
    hue %= 360
    seen = max(amount, (0.5 + 0.5 * amount) * _ramp(strength, 0.10, 0.40))
    if hue2 is not None:
        hue2 %= 360
        if carries(hue) and _between(hue, strength, hue2, max(strength2, 0.25)) >= 0.09:
            return (_grounded(hue), seen), (hue2, max(strength2, 0.25))
        # the second color as the ground: where it makes a clear ground (a yellow-green makes a faint one) that is not
        # the ground the one-color themes have for this cover
        if not carries(hue) and carries(hue2) and not YELLOW_ENDS < hue2 < 140 and (tint_room(hue) < 0.05 or _apart(ground_hue(hue2), ground_hue(hue)) >= 50):
            return (_grounded(hue2), NIGHT_SHOWS), (hue, strength)
    if carries(hue):
        if black_ground(hue, strength, night):
            return (_grounded(hue), 0.0, "black"), (hue, strength)
        return (_grounded(hue), seen), (_table(_METAL, hue), 0.28 + 0.22 * strength)
    return (_table(_NIGHT, hue), NIGHT_SHOWS), (hue, strength)


def is_red(hue):
    """From crimson to scarlet: the colors whose dark ground is a wine red or a maroon, not the color itself."""
    return hue % 360 <= GOLDEN[0] or hue % 360 >= 345


def black_ground(hue, strength, night):
    """Whether a cover of this color and this much black has black for its ground: a clear red with a good part of black.
    Only the reds: dark blue, violet and green still look like the cover, a dark red is wine or maroon, which it may not have."""
    return night >= BLACK_ENOUGH and strength >= BLACK_CLEAR and is_red(hue)


def palette(t, version="dark", two=False):
    """The named colors of a theme (hex strings) for a cover's tone, or for none (None).
    One color (two=False): the ground is tinted with the cover's main color, what is marked is in it and so are the
    buttons; the second accent is a quiet silver. No cover, or a cover without a color: charcoal and silver.
    Two colors (two=True): the ground is in one color and everything that is highlighted (what is marked, the play
    button, the sliders, the switches, the hearts) is in another, see pair(); the second accent is the ground's color
    made light."""
    if two:
        ground, mark = pair(t)
    else:
        hue, amount, strength = (t[0] % 360, t[1], t[2]) if t else (0.0, 0.0, 0.0)
        ground, mark = ((hue, amount), (hue, strength)) if t else (None, None)
        if t and black_ground(hue, strength, t[5] if len(t) > 5 else 0.0):
            ground = (hue, 0.0, "black")
    return _colors(version, ground, mark, two)


def _colors(version, ground, mark, two=False):
    """The named colors for a ground of (hue, amount) and highlights of (hue, strength). None for the ground is
    charcoal, None for the highlights is steel and silver."""
    lv = LEVELS[version]
    black = bool(ground) and len(ground) > 2
    hue, amount = ground[:2] if ground else (NEUTRAL_HUE, 0.0)
    hg, m = (ground_hue(hue), murk(hue)) if ground else (hue, murk(hue))
    most = tint_room(hue) * lv["tint"]
    least = 0.04 - 0.02 * m                                             # (where a hue turns to mud, the ground starts nearer to gray)
    tint = (least + max(0.0, most - least) * amount) if ground else 0.035     # the ground's colorfulness, as a share of its lightness
    c = {}
    for i, L in enumerate(lv["bg"]):
        c[f"bg{i}"] = oklch(L, tint * L, hg)
    c["line"] = oklch(lv["line"], tint * lv["line"] * 1.1, hg)
    c["text"] = _clear(lv["text"], 0.008 + 0.012 * amount * (1 - m), hg, (c["bg3"],), 7.0)
    c["dim"] = oklch(lv["dim"], (0.016 + 0.024 * amount * min(1.0, most / 0.24)) if ground else 0.012, hg)
    c["dim"] = _clear(*lch(c["dim"])[:2], hg, (c["bg2"],), 4.8); c["dim"] = _clear(*lch(c["dim"])[:2], hg, (c["bg3"],), 4.0)
    # what is marked, for shapes and for writing. Writing is lifted a little further than shapes: it is told from the
    # dim writing by its color and by being a little lighter.
    knob, strength = (mark[0] % 360, mark[1]) if mark else (0.0, 0.0)
    vivid, ah = (_vivid(knob, strength), accent_hue(knob)) if mark else (0.035, STEEL_HUE)
    deep = 0.0
    if mark and (black or (ground and not two and is_red(hue))):
        deep = _deep(knob) * strength
    vivid += 0.085 * deep            # on black, and on its own dark red, a red is as red as the cover's: deeper and fuller, no salmon
    c["accent"] = _clear((lv["accent"] + _table(_LIFT, ah) - 0.085 * deep) if mark else lv["steel"], vivid, ah, (c["bg2"],), 4.5)
    La = max(lch(c["accent"])[0], lch(c["dim"])[0] + 0.02 - 0.12 * deep)       # (a red is told from gray writing by its color alone)
    c["accent_text"] = _clear(lch(_clear(La, vivid, ah, (c["bg2"],), 5.6))[0], vivid, ah, (c["bg3"],), 4.6)
    c["on_accent"] = oklch(0.20 - 0.05 * deep, min(0.04, vivid), ah)       # (a deeper mark has darker writing on it)
    c["heart"] = c["accent_text"]
    # the second accent: a quiet silver; in the two-color themes, the ground's own color made light
    if two and ground:
        c["accent2"] = _clear(lv["silver"] - 0.02, 0.030 + 0.030 * amount * (1 - m), hg, (c["bg2"],), 6.0)
    else:
        c["accent2"] = _clear(lv["silver"], 0.014 if ground else 0.008, hg, (c["bg2"],), 6.0)
    # the large buttons and the sliders: a deep fill under light writing where the color is at its best when deep (blue,
    # violet, a strong red), a bright one under dark writing where it is at its best when light (gold, green, sea green,
    # and a red or orange that is not strong: deep, that one is rust, light it is copper)
    fh = fill_hue(knob) if mark else ah
    if not mark:
        fl, f2, fc, light = 0.740, 0.630, 0.012, False                      # a silver button
    elif not (BRIGHT_FILL[0] <= knob < BRIGHT_FILL[1] or (knob < BRIGHT_FILL[0] and strength < 0.9 * earth(knob))):
        fl, f2, fc, light = 0.530, 0.450, 0.050 + 0.110 * strength, True
    else:
        base, up = (0.680 if version == "dark" else 0.710), 0.8 * _table(_LIFT, fh)
        fl, f2, fc, light = base + up, base - 0.08 + up, 0.040 + 0.080 * strength + 0.025 * murk(fh), False
    c["fill"], c["fill2"] = oklch(fl, fc, fh), oklch(f2, fc * 0.92, fh)
    c["on_fill"] = oklch(0.975, 0.008, fh) if light else oklch(0.17, 0.02 if mark else 0.006, fh)
    for k, need in (("fill", 4.6), ("fill2", 4.2)):                         # the button gives way to its writing, not the other way round
        L, C, _ = lch(c[k])
        while contrast(c["on_fill"], c[k]) < need and 0.30 < L < 0.90:
            L += -0.006 if light else 0.006
            c[k] = oklch(L, C, fh)
    return {k: hexof(v) for k, v in c.items()}


def check(p):
    """What is wrong with a set of colors, as a list of lines: pairs of NEED that are too close, a ground that is too
    light. [] when all is well."""
    c = {k: unhex(v) for k, v in p.items() if isinstance(v, str) and v.startswith("#")}
    bad = [f"{a} on {b}: {contrast(c[a], c[b]):.2f}, less than {need}" for a, b, need in NEED if contrast(c[a], c[b]) < need - 0.05]
    bad += [f"{k} is as light as {lch(c[k])[0]:.3f}" for k in ("bg0", "bg1", "bg2", "bg3", "line") if lch(c[k])[0] > CEILING]
    return bad
