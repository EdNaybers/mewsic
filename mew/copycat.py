"""Copycat: the themes that take their colors from the cover of the album that plays.

Two steps, both small enough to run when an album starts (a thousand pixels, a few dozen colors):

  tone(pixels)    what a cover is like: its liveliest color, how much of the cover has that color, how strong it is
  palette(tone)   the named colors a theme is made of (see themes.py), all built on that one color

The rules of the second step are fixed, so that whatever the cover, the result is a dark theme that reads well:

  - The ground is dark, always. How dark is set by the version (LEVELS) and never by the cover: a white cover gives the
    same depth as a black one. "dark" is as deep as the hand-made dark themes, "dusk" a shade lighter, and neither
    comes near a light theme.
  - One color per album. The ground is tinted with it, the more of the cover has it; the accent is that color, lifted
    until it stands clear of the ground; the second accent is a quiet silver.
  - A cover with no color to speak of (black and white, gray) gives charcoal and silver. So does no cover at all.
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
EDGE = 32          # the cover is looked at as a copy of this many pixels a side


def tone(px, width, height, rowstride, channels):
    """(hue, amount, strength) of a picture's liveliest color, or None for a picture without one.
    hue: in degrees around the OKLCH circle (30 red, 90 yellow, 145 green, 265 blue, 330 pink).
    amount: how much of the picture is in that color, 0 (a spot) to 1 (awash with it).
    strength: how lively the color is where it shows, 0 (a cast) to 1 (as strong as colors get).
    `px` is the picture's bytes, 8 bits a channel, as GdkPixbuf hands them out. Meant for a copy of EDGE x EDGE."""
    w = [0.0] * BINS; cs = [0.0] * BINS; ax = [0.0] * BINS; ay = [0.0] * BINS; area = [0] * BINS
    colored = []                                    # (hue, colorfulness) of every pixel that has a color
    n = 0
    for y in range(height):
        row = y * rowstride
        for x in range(width):
            i = row + x * channels
            L, a, b = rgb_to_oklab(px[i] / 255, px[i + 1] / 255, px[i + 2] / 255)
            n += 1
            C = math.hypot(a, b)
            if C < 0.025 or L < 0.10 or L > 0.97:           # gray, or so dark or so light that its color is anybody's guess
                continue
            h = math.degrees(math.atan2(b, a)) % 360
            k = int(h / (360 / BINS)) % BINS
            wt = C ** 1.5 * min(1.0, (L - 0.10) / 0.15)       # lively counts for more than murky
            w[k] += wt; cs[k] += C * wt; ax[k] += a * wt; ay[k] += b * wt; area[k] += 1
            colored.append((h, C))
    if not n or not colored:
        return None
    smooth = [0.25 * w[k - 1] + 0.5 * w[k] + 0.25 * w[(k + 1) % BINS] for k in range(BINS)]
    k = max(range(BINS), key=lambda i: smooth[i])
    near = [(k + d) % BINS for d in (-2, -1, 0, 1, 2)]     # the peak and its neighbors: fifty degrees of the circle
    wt = sum(w[i] for i in near)
    spot = sum(area[i] for i in near) / n
    if wt <= 0 or spot < 0.012:                             # a dozen stray pixels of a color are not the cover's color
        return None
    hue = math.degrees(math.atan2(sum(ay[i] for i in near), sum(ax[i] for i in near))) % 360
    lively = sum(cs[i] for i in near) / wt
    if lively < 0.032:                                      # a breath of color over a gray picture
        return None
    wash = sum(min(1.0, C / 0.10) for h, C in colored if abs((h - hue + 180) % 360 - 180) <= 40) / n
    amount = max(0.0, min(1.0, (wash - 0.02) / 0.38))
    strength = max(0.0, min(1.0, (lively - 0.028) / 0.105)) * min(1.0, spot / 0.03) ** 0.5
    return (round(hue, 1), round(amount, 3), round(strength, 3))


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
BRIGHT_FILL = (38, 205)    # hues between these (orange, gold, green, sea green) make bright buttons with dark writing
# How colorful a ground may get, as a share of its lightness, around the circle. Dark blue, violet and wine red stay
# handsome when they are strong; dark yellow and orange turn to mud, so they are kept quiet (the hand-made themes do the same).
_TINT = ((0, 0.25), (20, 0.26), (40, 0.17), (60, 0.125), (80, 0.10), (100, 0.09), (125, 0.10), (150, 0.14), (180, 0.14),
         (215, 0.15), (240, 0.18), (262, 0.23), (285, 0.30), (310, 0.30), (335, 0.28), (360, 0.25))
# The least contrast between colors that are read against each other. (WCAG asks 4.5 for writing and 3 for shapes.)
NEED = (("text", "bg3", 7.0), ("dim", "bg2", 4.8), ("dim", "bg3", 4.0), ("accent_text", "bg2", 5.6), ("accent_text", "bg3", 4.6),
        ("accent", "bg2", 4.5), ("accent2", "bg2", 6.0), ("heart", "bg2", 4.5), ("on_accent", "accent", 5.0),
        ("on_fill", "fill", 4.6), ("on_fill", "fill2", 4.2), ("fill", "bg1", 2.2), ("line", "bg1", 1.3))


def tint_room(hue):
    for (h0, s0), (h1, s1) in zip(_TINT, _TINT[1:]):
        if h0 <= hue <= h1:
            return s0 + (s1 - s0) * (hue - h0) / (h1 - h0)
    return _TINT[0][1]


def _clear(L, C, hue, grounds, need, step=0.006, stop=0.985):
    """The color (L, C, hue) made lighter, if it must be, until it has this much contrast with every ground."""
    while True:
        c = oklch(L, C, hue)
        if all(contrast(c, g) >= need for g in grounds) or L >= stop:
            return c
        L += step


def palette(t, version="dark"):
    """The named colors of a theme (hex strings) for a cover's tone, or for none (None: charcoal and silver)."""
    lv = LEVELS[version]
    hue, amount, strength = t if t else (NEUTRAL_HUE, 0.0, 0.0)
    hue %= 360
    most = tint_room(hue) * lv["tint"]
    tint = (0.04 + max(0.0, most - 0.04) * amount) if t else 0.035        # the ground's colorfulness, as a share of its lightness
    c = {}
    for i, L in enumerate(lv["bg"]):
        c[f"bg{i}"] = oklch(L, tint * L, hue)
    c["line"] = oklch(lv["line"], tint * lv["line"] * 1.1, hue)
    c["text"] = _clear(lv["text"], 0.008 + 0.012 * amount, hue, (c["bg3"],), 7.0)
    c["dim"] = oklch(lv["dim"], (0.016 + 0.024 * amount * min(1.0, most / 0.24)) if t else 0.012, hue)
    c["dim"] = _clear(*lch(c["dim"])[:2], hue, (c["bg2"],), 4.8); c["dim"] = _clear(*lch(c["dim"])[:2], hue, (c["bg3"],), 4.0)
    # the accent: the cover's color; writing in it is lifted a little further than shapes
    # (it is told from the dim writing by its color and by being a little lighter)
    vivid, ah = ((0.060 + 0.085 * strength), hue) if t else (0.035, STEEL_HUE)
    c["accent"] = _clear(lv["accent"] if t else lv["steel"], vivid, ah, (c["bg2"],), 4.5)
    La = max(lch(c["accent"])[0], lch(c["dim"])[0] + 0.02)
    c["accent_text"] = _clear(La, vivid, ah, (c["bg2"],), 5.6); c["accent_text"] = _clear(lch(c["accent_text"])[0], vivid, ah, (c["bg3"],), 4.6)
    c["heart"] = c["accent_text"]
    c["accent2"] = _clear(lv["silver"], 0.014 if t else 0.008, hue, (c["bg2"],), 6.0)        # silver, with a cast of the same color
    c["on_accent"] = oklch(0.20, min(0.04, vivid), ah)
    # the large buttons and the sliders: a deep fill under light writing where the color is at its best when deep (blue,
    # violet, red), a bright one under dark writing where it is at its best when light (gold, green, sea green)
    if not t:
        fl, f2, fc, light = 0.740, 0.630, 0.012, False                      # a silver button
    elif not BRIGHT_FILL[0] <= hue < BRIGHT_FILL[1]:
        fl, f2, fc, light = 0.530, 0.450, 0.050 + 0.110 * strength, True
    else:
        fl, f2, fc, light = 0.680 if version == "dark" else 0.710, 0.600 if version == "dark" else 0.630, 0.040 + 0.080 * strength, False
    c["fill"], c["fill2"] = oklch(fl, fc, hue), oklch(f2, fc * 0.92, hue)
    c["on_fill"] = oklch(0.975, 0.008, hue) if light else oklch(0.17, 0.02 if t else 0.006, hue)
    for k, need in (("fill", 4.6), ("fill2", 4.2)):                         # the button gives way to its writing, not the other way round
        L, C, _ = lch(c[k])
        while contrast(c["on_fill"], c[k]) < need and 0.30 < L < 0.90:
            L += -0.006 if light else 0.006
            c[k] = oklch(L, C, hue)
    return {k: hexof(v) for k, v in c.items()}


def check(p):
    """What is wrong with a set of colors, as a list of lines: pairs of NEED that are too close, a ground that is too
    light. [] when all is well."""
    c = {k: unhex(v) for k, v in p.items() if isinstance(v, str) and v.startswith("#")}
    bad = [f"{a} on {b}: {contrast(c[a], c[b]):.2f}, less than {need}" for a, b, need in NEED if contrast(c[a], c[b]) < need - 0.05]
    bad += [f"{k} is as light as {lch(c[k])[0]:.3f}" for k in ("bg0", "bg1", "bg2", "bg3", "line") if lch(c[k])[0] > CEILING]
    return bad
