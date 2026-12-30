"""Copycat, the themes that take their colors from the cover that plays: the rules by themselves, without a window.
What a cover is like (its liveliest color, how much of the cover has it, how strong it is), the colors a theme is made
of for that, and the two promises: whatever the cover, the theme is dark, and everything that is read against something
keeps its contrast."""
import math, os, random, sys, xml.dom.minidom
import wintest as W
from wintest import ok, group

R = W.fresh("copycat")
os.environ["MEWSIC_DATA"] = os.path.join(R, "data"); os.makedirs(os.environ["MEWSIC_DATA"])
from mew import copycat as C, themes, config


def check(name, cond, extra=""):
    return ok(cond, name, str(extra)[:600] if extra != "" else "")


def picture(fn, edge=C.EDGE):
    """edge x edge pixels as GdkPixbuf would hand them out (3 bytes each, rows padded to 4), colored by fn(x, y) -> (r, g, b) 0..255."""
    stride = (edge * 3 + 3) // 4 * 4
    b = bytearray(stride * edge)
    for y in range(edge):
        for x in range(edge):
            b[y * stride + x * 3:y * stride + x * 3 + 3] = bytes(fn(x, y))
    return bytes(b), edge, edge, stride, 3


def tone(fn):
    return C.tone(*picture(fn))


def near(h, want, by=12):
    return abs((h - want + 180) % 360 - 180) <= by


group("color arithmetic")
worst = 0.0
for h in range(0, 360, 15):
    for L in (0.3, 0.5, 0.8):
        rgb = C.oklch(L, 0.02, h)
        l2, c2, h2 = C.lch(rgb)
        worst = max(worst, abs(l2 - L), abs(c2 - 0.02), abs((h2 - h + 180) % 360 - 180) / 360)
check("a color goes into OKLCH and comes back the same", worst < 0.003, worst)
check("a color no screen can show is brought into range by its colorfulness alone", all(0 <= v <= 1 for v in C.oklch(0.5, 0.4, 150)) and abs(C.lch(C.oklch(0.5, 0.4, 150))[0] - 0.5) < 0.004 and near(C.lch(C.oklch(0.5, 0.4, 150))[2], 150, 3),
      C.lch(C.oklch(0.5, 0.4, 150)))
check("contrast as WCAG counts it: black on white 21, a color on itself 1", abs(C.contrast((0, 0, 0), (1, 1, 1)) - 21) < 0.01 and C.contrast((0.3, 0.4, 0.5), (0.3, 0.4, 0.5)) == 1.0)
check("hex and back", C.hexof(C.unhex("#1b0d2b")) == "#1b0d2b" and C.hexof((1, 0, 0.5)) == "#ff0080")

group("what a cover is like")
check("a gray cover has no color", tone(lambda x, y: (120, 120, 120)) is None)
check("a black cover has none", tone(lambda x, y: (0, 0, 0)) is None)
check("a white cover has none", tone(lambda x, y: (255, 255, 255)) is None)
check("a black and white photograph has none", tone(lambda x, y: ((x * 8) % 256,) * 3) is None)
rnd = random.Random(5)
check("nor has gray with the grain of a JPEG in it", tone(lambda x, y: tuple(max(0, min(255, 128 + rnd.randint(-5, 5))) for _ in range(3))) is None)
t = tone(lambda x, y: (220, 30, 30))
check("a red cover: red, all of the cover, as strong as it gets", t is not None and near(t[0], 28) and t[1] == 1.0 and t[2] == 1.0, t)
t = tone(lambda x, y: (30, 60, 220))
check("a blue cover: blue", t is not None and near(t[0], 264) and t[1] == 1.0 and t[2] > 0.9, t)
t = tone(lambda x, y: (240, 200, 30))
check("a yellow cover: yellow", t is not None and near(t[0], 95, 14) and t[1] == 1.0, t)
t = tone(lambda x, y: (40, 170, 80))
check("a green cover: green", t is not None and near(t[0], 150, 14), t)
t = tone(lambda x, y: (235, 140, 30) if (x - 16) ** 2 + (y - 16) ** 2 < 36 else (4, 4, 4))
check("a black cover with an orange moon: orange, strong, but little of the cover", t is not None and near(t[0], 62, 14) and t[2] > 0.8 and 0.05 < t[1] < 0.45, t)
t = tone(lambda x, y: (200, 20, 30) if x < 2 and y < 2 else (128, 128, 128))
check("four stray red pixels on a gray cover are not its color", t is None, t)
t = tone(lambda x, y: (200, 20, 30) if x < 7 and y < 7 else (128, 128, 128))
check("a red mark of a twentieth of a gray cover is: red, on a ground that stays gray", t is not None and near(t[0], 25, 14) and t[1] < 0.1 and t[2] > 0.8, t)
check("a breath of blue over a gray cover is not a color yet", tone(lambda x, y: (118, 123, 132)) is None)
t = tone(lambda x, y: (100, 118, 150))
check("a cover with a blue cast: blue, but faint", t is not None and near(t[0], 258, 16) and t[2] < 0.3, t)
tb = tone(lambda x, y: (70, 100, 160))
check("the stronger the color, the higher its strength", tb is not None and t is not None and tb[2] > t[2] + 0.2, (t, tb))
t = tone(lambda x, y: (200, 170, 120))
check("a sepia photograph: warm, quiet", t is not None and near(t[0], 75, 16) and t[2] < 0.6, t)
t = tone(lambda x, y: (40, 70, 200) if y < 22 else (230, 60, 40))
check("two colors: the one there is more of, when both are strong", t is not None and near(t[0], 264, 14) and 0.9 < t[1], t)
t = tone(lambda x, y: (90, 100, 120) if y < 28 else (240, 40, 40))
check("... but a strong color wins over a faint one that has more room", t is not None and near(t[0], 27, 14), t)
p4, e, _e, stride, _n = picture(lambda x, y: (30, 60, 220))
rgba = bytearray()
for y in range(e):
    for x in range(e):
        rgba += p4[y * stride + x * 3:y * stride + x * 3 + 3] + b"\xff"
check("a picture with a fourth channel reads the same", C.tone(bytes(rgba), e, e, e * 4, 4) == C.tone(p4, e, e, stride, 3))
check("an empty picture has no color", C.tone(b"", 0, 0, 0, 3) is None)

group("the colors of a theme: always dark, always readable")
GROUNDS = ("bg0", "bg1", "bg2", "bg3", "line")
bad, n, lightest, least = [], 0, 0.0, {}
far = []
for v in C.LEVELS:
    for h in range(0, 360, 2):
        for am in (0.0, 0.25, 0.5, 0.75, 1.0):
            for st in (0.0, 0.33, 0.66, 1.0):
                p = C.palette((h, am, st), v); n += 1
                c = {k: C.unhex(x) for k, x in p.items()}
                wrong = C.check(p)
                if wrong:
                    bad.append((v, h, am, st, wrong))
                lightest = max(lightest, max(C.lch(c[k])[0] for k in GROUNDS))
                for a, b, need in C.NEED:
                    least[(a, b)] = min(least.get((a, b), 99), C.contrast(c[a], c[b]))
                la, ld = C.lch(c["accent_text"]), C.lch(c["dim"])
                if la[0] < ld[0] + 0.012 or la[1] < ld[1] + 0.015:
                    far.append((v, h, am, st, la, ld))
check(f"{n:,} covers of every color, amount and strength, in both versions: every pair that is read together keeps its contrast", not bad, bad[:3])
check("... and no ground or line is lighter than the ceiling, which is far from light", lightest <= C.CEILING < 0.5, lightest)
check("the least contrast found anywhere: writing 7 or more, dim writing 4 or more, writing in the album's color 4.6 or more",
      least[("text", "bg3")] >= 6.95 and least[("dim", "bg3")] >= 3.95 and least[("accent_text", "bg3")] >= 4.55 and least[("accent_text", "bg2")] >= 5.55 and least[("on_fill", "fill")] >= 4.55,
      {f"{a}/{b}": round(x, 2) for (a, b), x in least.items()})
check("writing in the album's color can be told from the dim writing: more colorful, and a little lighter", not far, far[:2])
def blend(bg, fg, a):
    """A see-through color over a ground, as the screen mixes them."""
    return tuple(b * (1 - a) + f * a for b, f in zip(bg, fg))


def on_washes(t):
    """The contrast of writing where a wash of the accent lies under it (the stylesheet's own numbers): the marked page in
    the side menu, the small rounded labels on the window's ground and on a card, a switch that is on, selected text."""
    c = {k: C.unhex(x) for k, x in t.items() if isinstance(x, str) and x.startswith("#")}
    c.setdefault("accent_text", c["accent"])
    return {"marked page": C.contrast(c["accent_text"], blend(c["bg1"], c["accent"], 0.20)), "label": C.contrast(c["accent_text"], blend(c["bg0"], c["accent"], 0.13)),
            "label on a card": C.contrast(c["accent_text"], blend(c["bg2"], c["accent"], 0.13)), "switch": C.contrast(c["accent_text"], blend(c["bg1"], c["accent"], 0.14)),
            "selected text": C.contrast(c["text"], blend(c["bg0"], c["accent"], 0.35))}


worst = {}
for v in C.LEVELS:
    for t in [None] + [(h, am, st) for h in range(0, 360, 2) for am in (0.0, 0.5, 1.0) for st in (0.0, 0.5, 1.0)]:
        for k, x in on_washes(C.palette(t, v)).items():
            worst[k] = min(worst.get(k, 99), x)
hand_worst = {}
for k_, t in themes.THEMES.items():
    if t["dark"] and not t.get("follows"):
        for k, x in on_washes(t).items():
            hand_worst[k] = min(hand_worst.get(k, 99), x)
check("writing on a wash of the album's color (the marked page, labels, selected text) keeps 4.8 or more", min(worst.values()) >= 4.8, {k: round(x, 2) for k, x in worst.items()})
check("... which in every such place is more than the hand-made dark theme that is hardest to read there", all(worst[k] > hand_worst[k] for k in worst), {k: (round(worst[k], 2), round(hand_worst[k], 2)) for k in worst})
for v in C.LEVELS:
    p = C.palette(None, v)
    check(f"no cover ({v}): reads well, and is charcoal and silver, with next to no color in it", C.check(p) == [] and all(C.lch(C.unhex(p[k]))[1] < 0.02 for k in GROUNDS + ("accent2", "text", "dim", "fill")),
          (C.check(p), [round(C.lch(C.unhex(p[k]))[1], 3) for k in GROUNDS]))
dark, dusk = C.palette((264, 1.0, 1.0), "dark"), C.palette((264, 1.0, 1.0), "dusk")
L = lambda p, k: C.lch(C.unhex(p[k]))[0]
check("the second version is a shade lighter in every ground, and still a dark theme", all(L(dusk, k) > L(dark, k) + 0.05 for k in GROUNDS) and L(dusk, "text") > 0.9 and max(L(dusk, k) for k in GROUNDS) < 0.5,
      [(round(L(dark, k), 3), round(L(dusk, k), 3)) for k in GROUNDS])
hand = [t for k, t in themes.THEMES.items() if t["dark"] and not t.get("follows")]
light = [t for k, t in themes.THEMES.items() if not t["dark"]]
lo, hi = min(L(t, "bg1") for t in hand), max(L(t, "bg1") for t in hand)
check("Copycat's side menu is as deep as the hand-made dark themes'", lo <= L(dark, "bg1") <= hi, (round(lo, 3), round(L(dark, "bg1"), 3), round(hi, 3)))
check("Copycat Dusk's is lighter than any of them, and less than half as light as the darkest ground of a light theme", hi < L(dusk, "bg1") and max(L(dusk, k) for k in GROUNDS[:4]) < 0.5 * min(min(L(t, k) for k in GROUNDS[:4]) for t in light),
      (round(hi, 3), round(L(dusk, "bg1"), 3), round(min(min(L(t, k) for k in GROUNDS[:4]) for t in light), 3)))
check("a white cover and a black one give the same depth: the cover never sets how light the theme is",
      [round(L(C.palette((90, 1.0, 1.0)), k), 2) for k in GROUNDS] == [round(L(C.palette(None), k), 2) for k in GROUNDS] == [round(L(C.palette((300, 0.0, 0.0)), k), 2) for k in GROUNDS])
chroma = lambda p, k: C.lch(C.unhex(p[k]))[1]
hue = lambda p, k: C.lch(C.unhex(p[k]))[2]
check("the more of the cover has the color, the more of it the ground takes on", chroma(C.palette((285, 0.0, 1.0)), "bg1") < chroma(C.palette((285, 0.5, 1.0)), "bg1") < chroma(C.palette((285, 1.0, 1.0)), "bg1"),
      [round(chroma(C.palette((285, a, 1.0)), "bg1"), 3) for a in (0, 0.5, 1)])
check("the stronger the color, the stronger the accent", chroma(C.palette((285, 1.0, 0.0)), "accent") < chroma(C.palette((285, 1.0, 0.5)), "accent") < chroma(C.palette((285, 1.0, 1.0)), "accent"),
      [round(chroma(C.palette((285, 1, s)), "accent"), 3) for s in (0, 0.5, 1)])
check("a yellow ground is kept quieter than a violet one (dark yellow turns to mud)", chroma(C.palette((95, 1.0, 1.0)), "bg2") < 0.5 * chroma(C.palette((285, 1.0, 1.0)), "bg2"),
      (round(chroma(C.palette((95, 1.0, 1.0)), "bg2"), 3), round(chroma(C.palette((285, 1.0, 1.0)), "bg2"), 3)))
p = C.palette((264, 1.0, 1.0))
check("one color: ground, accent, writing and buttons all have the cover's hue", all(near(hue(p, k), 264, 10) for k in ("bg1", "bg3", "line", "accent", "accent_text", "fill", "fill2", "dim")), [round(hue(p, k)) for k in ("bg1", "accent", "fill", "dim")])
check("the second accent is a quiet silver", chroma(p, "accent2") < 0.02 and L(p, "accent2") > 0.75, (round(chroma(p, "accent2"), 3), round(L(p, "accent2"), 3)))
check("a blue cover: deep buttons with light writing; a golden one: bright buttons with dark writing", L(p, "fill") < 0.6 and L(p, "on_fill") > 0.9 and L(C.palette((85, 1.0, 1.0)), "fill") > 0.62 and L(C.palette((85, 1.0, 1.0)), "on_fill") < 0.3,
      (round(L(p, "fill"), 2), round(L(C.palette((85, 1.0, 1.0)), "fill"), 2)))
keys = set(themes.THEMES["aurora"]) - {"label", "dark", "scene", "extra"}
check("every color a hand-made theme names is there", keys <= set(p), sorted(keys - set(p)))
check("the same cover gives the same colors every time", C.palette((123.4, 0.5, 0.5)) == C.palette((123.4, 0.5, 0.5)))

group("the two themes")
check("Copycat and Copycat Dusk are themes, first in the order, and nothing else follows the cover", themes.ORDER[:2] == ["copycat", "copycatdusk"] and [k for k in themes.ORDER if themes.follows(k)] == ["copycat", "copycatdusk"], themes.ORDER[:3])
check("every theme is in the order once", sorted(themes.ORDER) == sorted(themes.THEMES) and len(set(themes.ORDER)) == len(themes.ORDER))
check("both are dark themes with a name and a line about them", all(themes.THEMES[k]["dark"] is True and themes.short(k) and themes.tagline(k) for k in ("copycat", "copycatdusk")), (themes.short("copycat"), themes.tagline("copycatdusk")))
themes.set_tone(None)
check("with nothing playing they are charcoal and silver", all(themes.THEMES[k]["bg1"] == C.palette(None, themes.THEMES[k]["follows"])["bg1"] for k in ("copycat", "copycatdusk")))
check("told a cover, both change, each in its own depth", themes.set_tone((264, 1.0, 1.0)) is True and themes.THEMES["copycat"]["bg1"] == dark["bg1"] and themes.THEMES["copycatdusk"]["bg1"] == dusk["bg1"] and themes.tone() == (264, 1.0, 1.0),
      (themes.THEMES["copycat"]["bg1"], themes.THEMES["copycatdusk"]["bg1"]))
check("told the same cover again, nothing changes and they say so", themes.set_tone((264, 1.0, 1.0)) is False and themes.set_tone([264, 1.0, 1.0]) is False)
check("the hand-made themes are left alone", themes.THEMES["aurora"]["bg1"] == "#0f152c" and themes.rgba("aurora", "bg1") == themes.rgba_at_rest("aurora", "bg1"))
check("their colors with nothing playing can still be asked for (stand-in covers are drawn in them)", themes.rgba_at_rest("copycat", "bg1")[:3] == C.unhex(C.palette(None)["bg1"]) and themes.rgba("copycat", "bg1")[:3] == C.unhex(dark["bg1"]))
css = themes.css_colors("copycat")
check("the stylesheet gets every color by name and nothing that is not a color", all(f"@define-color mew_{k} " in css for k in ("bg0", "bg3", "line", "text", "dim", "accent", "accent2", "accent3", "accent_text", "heart", "fill", "fill2", "on_fill", "knob"))
      and "follows" not in css and "scene" not in css and dark["accent"] in css)
check("told no cover, they are charcoal and silver again", themes.set_tone(None) is True and themes.THEMES["copycat"]["bg1"] == C.palette(None)["bg1"] and themes.tone() is None)
f = os.path.join(config.ART, "themes", "copycat.svg")
check("their picture for the side menu is there and named in their rules", os.path.isfile(f) and "themes/copycat.svg" in themes.extra_css("copycat", config.ART) and "themes/copycat.svg" in themes.extra_css("copycatdusk", config.ART))
try:
    doc = xml.dom.minidom.parse(f).documentElement
    shades = {e.getAttribute(a).lower() for e in doc.getElementsByTagName("*") for a in ("fill", "stroke", "stop-color") if e.getAttribute(a) and not e.getAttribute(a).startswith("url(")}
    check("it is a picture of the size of the others, in white and black only (the ground shows through, whatever its color)", doc.getAttribute("viewBox") == "0 0 480 200" and shades <= {"#fff", "#000", "none"}, sorted(shades))
except Exception as e:
    check("the picture can be read", False, e)
W.done()
