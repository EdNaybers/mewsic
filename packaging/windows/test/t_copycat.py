"""Copycat, the themes that take their colors from the cover that plays: the rules by themselves, without a window.
What a cover is like (its main color, how much of the cover has it, how strong it is, and its second color), the
colors a theme is made of for that, and the promises: whatever the cover, the theme is dark, nothing in it is the
color of mud, and everything that is read against something keeps its contrast."""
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
check("a red cover: red, all of the cover, as strong as it gets, and no second color", t is not None and near(t[0], 28) and t[1] == 1.0 and t[2] == 1.0 and t[3] is None, t)
t = tone(lambda x, y: (30, 60, 220))
check("a blue cover: blue", t is not None and near(t[0], 264) and t[1] == 1.0 and t[2] > 0.9, t)
t = tone(lambda x, y: (240, 200, 30))
check("a yellow cover: yellow", t is not None and near(t[0], 95, 14) and t[1] == 1.0, t)
t = tone(lambda x, y: (40, 170, 80))
check("a green cover: green", t is not None and near(t[0], 150, 14), t)
t = tone(lambda x, y: (14, 22, 56))
check("a navy cover, dark as it is: blue", t is not None and near(t[0], 268, 12) and t[1] > 0.9, t)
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
check("a sepia photograph, with nothing else in it: its warm cast, quiet", t is not None and near(t[0], 78, 16) and t[2] < 0.6 and t[3] is None, t)

group("two colors on one cover")
t = tone(lambda x, y: (40, 70, 200) if y < 22 else (230, 60, 40))
check("two strong colors: the one there is more of is the main one, the other the second", t is not None and near(t[0], 266, 14) and t[3] is not None and near(t[3], 29, 14) and t[4] > 0.8, t)
t = tone(lambda x, y: (90, 100, 120) if y < 28 else (240, 40, 40))
check("a strong color wins over a faint one that has more room", t is not None and near(t[0], 27, 14), t)
t = tone(lambda x, y: (190, 160, 120) if y < 22 else (40, 80, 190) if y < 27 else (90, 90, 90))
check("tan over most of a cover does not outvote a clear blue on a sixth of it (earth colors count for little)", t is not None and near(t[0], 265, 14), t)
t = tone(lambda x, y: (110, 80, 50) if y < 27 else (40, 120, 130))
check("nor does brown outvote a clear teal", t is not None and near(t[0], 207, 16), t)
t = tone(lambda x, y: (235, 200, 40) if x < 16 else (40, 70, 200))
check("yellow and blue, half and half: blue is the main one (it makes the handsomer dark theme), yellow the second", t is not None and near(t[0], 266, 14) and t[3] is not None and near(t[3], 95, 14), t)
t = tone(lambda x, y: (235, 140, 30) if x < 24 else (40, 70, 200))
check("orange on three quarters of the cover is the main one all the same, with blue second", t is not None and near(t[0], 62, 14) and t[3] is not None and near(t[3], 266, 14), t)
t = tone(lambda x, y: (235, 140, 30) if 12 <= y < 15 and 6 <= x < 26 else (18, 28, 70))
check("orange lettering on navy: navy is the main one, orange the second", t is not None and near(t[0], 268, 14) and t[3] is not None and near(t[3], 62, 14), t)
t = tone(lambda x, y: (150, 200, 60) if y < 20 else (150, 30, 90) if y < 26 else (20, 20, 20))
check("yellow-green with magenta (a painting like the cover of Icon): green the main one, magenta the second", t is not None and near(t[0], 127, 14) and t[3] is not None and near(t[3], 356, 14), t)
t = tone(lambda x, y: (220, 40, 40) if x < 16 else (240, 140, 30))
check("red beside orange: one color, not two (they are neighbors on the circle)", t is not None and t[3] is None, t)
t = tone(lambda x, y: (220, 40, 40) if (x + y) % 2 else (40, 170, 80))
check("red and green pixel by pixel: red or green, and never the brown the two would mix to", t is not None and (near(t[0], 27, 12) or near(t[0], 149, 12)) and t[3] is not None, t)
p4, e, _e, stride, _n = picture(lambda x, y: (30, 60, 220))
rgba = bytearray()
for y in range(e):
    for x in range(e):
        rgba += p4[y * stride + x * 3:y * stride + x * 3 + 3] + b"\xff"
check("a picture with a fourth channel reads the same", C.tone(bytes(rgba), e, e, e * 4, 4) == C.tone(p4, e, e, stride, 3))
check("an empty picture has no color", C.tone(b"", 0, 0, 0, 3) is None)
check("the answer has six parts: hue, amount, strength, second hue, its strength, how much is black", len(tone(lambda x, y: (30, 60, 220))) == 6)

group("the colors of a theme: always dark, always readable")
GROUNDS = ("bg0", "bg1", "bg2", "bg3", "line")
chroma = lambda p, k: C.lch(C.unhex(p[k]))[1]
hue = lambda p, k: C.lch(C.unhex(p[k]))[2]
L = lambda p, k: C.lch(C.unhex(p[k]))[0]
bad, n, lightest, least, far, mud, pale, pea, rust = [], 0, 0.0, {}, [], [], [], [], []
for v in C.LEVELS:
    for two in (False, True):
        for h in range(0, 360, 2):
            for am in (0.0, 0.5, 1.0):
                for st in (0.0, 0.5, 1.0):
                    for h2, s2 in ((None, 0.0), ((h + 120) % 360, 1.0), ((h + 200) % 360, 0.3)):
                        if two is False and h2 is not None and (am, st) != (1.0, 1.0):
                            continue                # (with one color the second is not used: tried once per hue)
                        p = C.palette((h, am, st, h2, s2), v, two); n += 1
                        mk = C.pair((h, am, st, h2, s2))[1][0] if two else h       # the hue of what is highlighted
                        c = {k: C.unhex(x) for k, x in p.items()}
                        wrong = C.check(p)
                        if wrong:
                            bad.append((v, two, h, am, st, h2, wrong))
                        lightest = max(lightest, max(C.lch(c[k])[0] for k in GROUNDS))
                        for a, b, need in C.NEED:
                            least[(a, b)] = min(least.get((a, b), 99), C.contrast(c[a], c[b]))
                        la, ld = C.lch(c["accent_text"]), C.lch(c["dim"])
                        if (la[0] < ld[0] + 0.012 and la[1] < ld[1] + 0.07) or la[1] < ld[1] + 0.015:
                            far.append((v, two, h, am, st, h2, la, ld))
                        for k in ("bg1", "bg3"):        # mud: a ground that is noticeably red-orange, orange, yellow or yellow-green
                            gl, gc, gh = C.lch(c[k])
                            if gc / gl > 0.045 and 22 <= gh <= 128:
                                mud.append((v, h, am, k, round(gc / gl, 3), round(gh)))
                        if 50 <= mk <= 120 and (C.lch(c["accent"])[0] < C.LEVELS[v]["accent"] + 0.03 or C.lch(c["fill"])[0] < 0.70):
                            pale.append((v, two, h, h2, round(C.lch(c["accent"])[0], 3), round(C.lch(c["fill"])[0], 3)))
                        for k in ("fill", "fill2"):     # the buttons: nothing between gold and leaf green, and nothing deep in a hue that is rust or brown when deep
                            fl, fc, fhue = C.lch(c[k])
                            if fc > 0.03 and 97 < fhue < 126:
                                pea.append((v, two, h, h2, k, p[k], round(fhue)))
                            if C.lch(c["on_fill"])[0] > 0.9 and fc > 0.03 and 31.5 <= fhue < 205:
                                rust.append((v, two, h, h2, k, p[k], round(fhue)))
check(f"{n:,} covers of every color, amount and strength, with and without a second color, in all four themes: every pair that is read together keeps its contrast", not bad, bad[:3])
for v in C.LEVELS:
    q = C.palette(None, v, True)
    if C.check(q):
        bad.append((v, True, None, C.check(q)))
check("... and so do the two-color themes with no cover at all", not bad, bad[:3])
check("... and no ground or line is lighter than the ceiling, which is far from light", lightest <= C.CEILING < 0.5, lightest)
check("the least contrast found anywhere: writing 7 or more, dim writing 4 or more, writing in the accent 4.6 or more",
      least[("text", "bg3")] >= 6.95 and least[("dim", "bg3")] >= 3.95 and least[("accent_text", "bg3")] >= 4.55 and least[("accent_text", "bg2")] >= 5.55 and least[("on_fill", "fill")] >= 4.55,
      {f"{a}/{b}": round(x, 2) for (a, b), x in least.items()})
check("writing in the accent can be told from the dim writing: more colorful and a little lighter, or (a deep red) much more colorful", not far, far[:2])
check("no mud: no ground is brown, olive or khaki, whatever the cover (no ground has a hue between wine red and pine green, unless it is next to gray)", not mud, mud[:4])
check("gold, yellow and lime are light enough to be themselves, in what is marked and on the buttons (darker they are tan, mustard and olive)", not pale, pale[:4])
check("no button is in the stretch between gold and leaf green, where a button is mustard or pea green", not pea, pea[:4])
check("no button is deep (under light writing) in orange, yellow or green: deep, those are rust, brown and olive", not rust, rust[:4])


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


def on_second_washes(t):
    """The same for the second accent: a small label written in it on its own wash (on the window's ground and on a
    card), the writing of a notice at the foot of the window, a window button under the pointer."""
    c = {k: C.unhex(x) for k, x in t.items() if isinstance(x, str) and x.startswith("#")}
    return {"second label": C.contrast(c["accent2"], blend(c["bg0"], c["accent2"], 0.15)), "second label on a card": C.contrast(c["accent2"], blend(c["bg2"], c["accent2"], 0.15)),
            "notice": C.contrast(c["text"], blend(c["bg0"], c["accent2"], 0.22)), "window button": C.contrast(c["text"], blend(c["bg0"], c["accent2"], 0.35))}


worst, worst2, heads = {}, {}, 99
for v in C.LEVELS:
    for two in (False, True):
        for t in [None] + [(h, am, st, h2, 1.0) for h in range(0, 360, 2) for am in (0.0, 0.5, 1.0) for st in (0.0, 0.5, 1.0) for h2 in ((h + 150) % 360,) + ((None,) if two else ())]:
            p = C.palette(t, v, two)
            if two:         # the headings of the two-color themes: the highlights' color at 85 in 100, on the side panel and on the window's ground
                c = {k: C.unhex(p[k]) for k in ("bg0", "bg1", "accent_text")}
                heads = min(heads, C.contrast(blend(c["bg1"], c["accent_text"], 0.85), c["bg1"]), C.contrast(blend(c["bg0"], c["accent_text"], 0.85), c["bg0"]))
            for k, x in on_washes(p).items():
                worst[k] = min(worst.get(k, 99), x)
            for k, x in on_second_washes(p).items():
                worst2[k] = min(worst2.get(k, 99), x)
hand_worst = {}
for k_, t in themes.THEMES.items():
    if t["dark"] and not t.get("follows"):
        for k, x in on_washes(t).items():
            hand_worst[k] = min(hand_worst.get(k, 99), x)
check("writing on a wash of the accent (the marked page, labels, selected text) keeps 4.5 or more", min(worst.values()) >= 4.5, {k: round(x, 2) for k, x in worst.items()})
check("... which in every such place is more than the hand-made dark theme that is hardest to read there", all(worst[k] > hand_worst[k] for k in worst), {k: (round(worst[k], 2), round(hand_worst[k], 2)) for k in worst})
check("writing on a wash of the second accent (small labels, notices, a window button under the pointer) keeps 4.5 or more, whether that accent is silver or the ground's own color made light", min(worst2.values()) >= 4.5,
      {k: round(x, 2) for k, x in worst2.items()})
check("the headings of the two-color themes, written in the highlights' color, keep 4.5 or more on the side panel and on the window's ground", heads >= 4.5, round(heads, 2))
for v in C.LEVELS:
    p = C.palette(None, v)
    check(f"no cover ({v}): reads well, and is charcoal and silver, with next to no color in it", C.check(p) == [] and all(C.lch(C.unhex(p[k]))[1] < 0.02 for k in GROUNDS + ("accent2", "text", "dim", "fill")),
          (C.check(p), [round(C.lch(C.unhex(p[k]))[1], 3) for k in GROUNDS]))
    q = C.palette(None, v, True)
    check(f"... with two colors asked for: the same charcoal, and gold in everything that is highlighted", all(q[k] == p[k] for k in GROUNDS + ("text", "dim", "accent2")) and all(near(hue(q, k), 84, 8) for k in ("accent", "accent_text", "heart", "fill", "fill2"))
          and chroma(q, "accent") > 0.08 and L(q, "on_fill") < 0.3, (q["accent"], q["fill"], q["bg1"]))
BLUE = (264, 1.0, 1.0, None, 0.0)
dark, dusk = C.palette(BLUE, "dark"), C.palette(BLUE, "dusk")
check("the lighter version is a shade lighter in every ground, and still a dark theme", all(L(dusk, k) > L(dark, k) + 0.05 for k in GROUNDS) and L(dusk, "text") > 0.9 and max(L(dusk, k) for k in GROUNDS) < 0.5,
      [(round(L(dark, k), 3), round(L(dusk, k), 3)) for k in GROUNDS])
hand = [t for k, t in themes.THEMES.items() if t["dark"] and not t.get("follows")]
light = [t for k, t in themes.THEMES.items() if not t["dark"]]
lo, hi = min(L(t, "bg1") for t in hand), max(L(t, "bg1") for t in hand)
check("the deep version's side menu is as deep as the hand-made dark themes'", lo <= L(dark, "bg1") <= hi, (round(lo, 3), round(L(dark, "bg1"), 3), round(hi, 3)))
check("the lighter version's is lighter than any of them, and less than half as light as the darkest ground of a light theme", hi < L(dusk, "bg1") and max(L(dusk, k) for k in GROUNDS[:4]) < 0.5 * min(min(L(t, k) for k in GROUNDS[:4]) for t in light),
      (round(hi, 3), round(L(dusk, "bg1"), 3), round(min(min(L(t, k) for k in GROUNDS[:4]) for t in light), 3)))
check("a white cover and a black one give the same depth: the cover never sets how light the theme is",
      [round(L(C.palette((90, 1.0, 1.0)), k), 2) for k in GROUNDS] == [round(L(C.palette(None), k), 2) for k in GROUNDS] == [round(L(C.palette((300, 0.0, 0.0)), k), 2) for k in GROUNDS])
check("the more of the cover has the color, the more of it the ground takes on", chroma(C.palette((285, 0.0, 1.0)), "bg1") < chroma(C.palette((285, 0.5, 1.0)), "bg1") < chroma(C.palette((285, 1.0, 1.0)), "bg1"),
      [round(chroma(C.palette((285, a, 1.0)), "bg1"), 3) for a in (0, 0.5, 1)])
check("the stronger the color, the stronger the accent", chroma(C.palette((285, 1.0, 0.0)), "accent") < chroma(C.palette((285, 1.0, 0.5)), "accent") < chroma(C.palette((285, 1.0, 1.0)), "accent"),
      [round(chroma(C.palette((285, 1, s)), "accent"), 3) for s in (0, 0.5, 1)])
check("one color (Prowl, Pounce): ground, accent, writing and buttons all have the cover's hue, and the second accent is a quiet silver, also when the cover has a second color",
      all(near(hue(dark, k), 264, 10) for k in ("bg1", "bg3", "line", "accent", "accent_text", "fill", "fill2", "dim")) and chroma(dark, "accent2") < 0.02 and L(dark, "accent2") > 0.75
      and C.palette((264, 1.0, 1.0, 30, 1.0)) == dark, [round(hue(dark, k)) for k in ("bg1", "accent", "fill", "dim")])
PINNED = {((264, 1.0, 1.0), 'dark'): ('#0a142a', '#1a2a4e', '#739efc', '#3a65c7'), ((85, 0.6, 0.7), 'dusk'): ('#2e2c29', '#494641', '#f7c656', '#dbb255'),
          ((20, 1.0, 1.0), 'dark'): ('#280a0e', '#4b191f', '#fc3650', '#b63943'), ((150, 0.4, 0.5), 'dusk'): ('#253027', '#3c4b3f', '#87ca95', '#82b58c'), (None, 'dark'): ('#141519', '#292c31', '#a7bacd', '#a5acb2')}
got = {k: tuple(C.palette(k[0], k[1])[c] for c in ("bg1", "bg3", "accent", "fill")) for k in PINNED}
check("Prowl and Pounce give the colors they gave in 2.3.1 (five covers, written down from it; the red one with the redder red of 2.4)", got == PINNED, {str(k): v for k, v in got.items() if v != PINNED[k]})
check("a blue cover: deep buttons with light writing; a golden one: bright buttons with dark writing", L(dark, "fill") < 0.6 and L(dark, "on_fill") > 0.9 and L(C.palette((85, 1.0, 1.0)), "fill") > 0.62 and L(C.palette((85, 1.0, 1.0)), "on_fill") < 0.3,
      (round(L(dark, "fill"), 2), round(L(C.palette((85, 1.0, 1.0)), "fill"), 2)))

group("black counts on a red and black cover (2.4)")
bars = lambda a, b, k: (lambda x, y: a if (y * 7 + x) % 16 < k else b)
RED, BLACK, INK = (232, 58, 38), (4, 3, 3), (60, 8, 8)
t = tone(bars(RED, BLACK, 10))
check("a red and black cover: red, and the share of it that is black", near(t[0], 30) and 0.3 <= t[5] <= 0.45, t)
check("a red cover without black has none, and a dark maroon is not black", tone(lambda x, y: RED)[5] == 0.0 and tone(bars(RED, INK, 10))[5] < 0.05, (tone(lambda x, y: RED), tone(bars(RED, INK, 10))))
gray = lambda p: all(chroma(p, k) < 0.018 for k in ("bg0", "bg1", "bg2", "bg3"))
FOUR_ = [(v, two) for v in ("dark", "dusk") for two in (False, True)]
check("all four themes: a black ground, and what is highlighted in the cover's red", all(gray(C.palette(t, v, two)) and near(hue(C.palette(t, v, two), "accent"), 30, 6) and near(hue(C.palette(t, v, two), "fill"), 30, 6) for v, two in FOUR_),
      [C.palette(t, v, two)["accent"] for v, two in FOUR_])
check("less than a fifth of black, or a faint red: a wine ground, as before", all(not gray(C.palette((25, 1.0, st, None, 0.0, bk), "dark", True)) for st, bk in ((1.0, 0.19), (0.45, 0.6))))
check("blue, violet and green keep their dark ground, however black the cover", all(C.palette((h, 0.8, 1.0, None, 0.0, 0.8), v, two) == C.palette((h, 0.8, 1.0, None, 0.0, 0.0), v, two) for h in (150, 250, 280, 320) for v, two in FOUR_))
check("with a second color on the cover, Calico and Tabby show the two colors and not the black", C.palette((20, 1.0, 1.0, 150, 0.6, 0.5), "dark", True) == C.palette((20, 1.0, 1.0, 150, 0.6, 0.0), "dark", True))
check("a red mark is a red, not a salmon: on black and on wine", chroma(C.palette(t), "accent") > 0.19 and chroma(C.palette((25, 1.0, 1.0)), "accent") > 0.19, (C.palette(t)["accent"], C.palette((25, 1.0, 1.0))["accent"]))
bad = [(h, st, bk, v, two, C.check(C.palette((h, am, st, None, 0.0, bk), v, two))) for h in list(range(0, 36, 3)) + [346, 353] for am in (0.0, 1.0) for st in (0.5, 0.75, 1.0) for bk in (0.0, 0.2, 1.0) for v, two in FOUR_
       if C.check(C.palette((h, am, st, None, 0.0, bk), v, two))]
check("every red, with and without black: every pair that is read together keeps its contrast", not bad, bad[:3])
leaf, rose = (50, 77, 62), (200, 40, 60)
t = tone(bars(rose, leaf, 8))
check("roses with dull green leaves: the green counts as a second color", t[3] is not None and near(t[3], 155, 20), t)
t = tone(lambda x, y: (200, 45, 40) if (x < 5 and y < 7) else (30, 110, 170))
check("a small red ship on a blue sea: the red counts, being strong", t[3] is not None and near(t[3], 28, 14), t)
t = tone(lambda x, y: (190, 130, 105) if (x < 7 and y < 8) else (30, 80, 190))
check("... a face as large does not: skin is no strong color", t[3] is None, t)

group("no mud")
gold, orange, lime = C.palette((90, 1.0, 1.0)), C.palette((60, 1.0, 1.0)), C.palette((115, 1.0, 1.0))
check("a yellow cover: the ground stays next to charcoal (less tinted than with no cover at all), and the yellow is in what is marked, light enough to be gold", chroma(gold, "bg1") < chroma(C.palette(None), "bg1") and L(gold, "accent") > 0.78 and chroma(gold, "accent") > 0.12 and near(hue(gold, "accent"), 90, 8),
      (gold["bg1"], gold["accent"], round(chroma(gold, "bg1"), 3)))
check("an orange cover: charcoal and amber, not brown", chroma(orange, "bg1") < chroma(C.palette(None), "bg1") and chroma(orange, "accent") > 0.12 and near(hue(orange, "accent"), 60, 8), (orange["bg1"], orange["accent"]))
check("a yellow-green cover: the ground leans to pine green (dark yellow-green would be olive), the accent a little way to green",
      130 <= hue(lime, "bg1") <= 150 and 118 <= hue(lime, "accent") <= 128 and L(lime, "accent") > 0.76, (lime["bg1"], round(hue(lime, "bg1")), lime["accent"], round(hue(lime, "accent"))))
red = C.palette((29, 1.0, 1.0))
check("a red cover: the ground is wine red (a dark red with orange in it would be brown) and strongly so", 11 <= hue(red, "bg1") <= 18 and chroma(red, "bg1") / L(red, "bg1") > 0.15, (red["bg1"], round(hue(red, "bg1"))))
faint = C.palette((31, 0.2, 0.35), "dusk")
check("a cover with a little faint red-orange (skin, rust, firelight): the ground is a wine gray, not cocoa", hue(faint, "bg1") <= 19 and chroma(faint, "bg1") / L(faint, "bg1") < 0.08, (faint["bg1"], round(hue(faint, "bg1"))))
check("a crimson cover keeps its own hue in the ground", near(hue(C.palette((15, 1.0, 1.0)), "bg1"), 15, 3), round(hue(C.palette((15, 1.0, 1.0)), "bg1")))
check("blue, violet, pink and green grounds keep the cover's own hue", all(near(hue(C.palette((h, 1.0, 1.0)), "bg1"), h, 4) for h in (160, 200, 264, 300, 340, 5)), [round(hue(C.palette((h, 1.0, 1.0)), "bg1")) for h in (160, 200, 264, 300, 340, 5)])
lemon, chartreuse = C.palette((105, 1.0, 1.0)), C.palette((118, 1.0, 1.0))
check("a lemon yellow cover gives yellow and gold, never green: what is marked stays on the golden side, the button is golden", 92 <= hue(lemon, "accent") <= 100 and 86 <= hue(lemon, "fill") <= 95 and chroma(lemon, "bg1") < chroma(C.palette(None), "bg1"),
      (lemon["accent"], round(hue(lemon, "accent")), lemon["fill"], round(hue(lemon, "fill"))))
check("a yellow-green cover gives lime writing and a leaf green button", 118 <= hue(chartreuse, "accent") <= 128 and 128 <= hue(chartreuse, "fill") <= 140, (chartreuse["accent"], chartreuse["fill"], round(hue(chartreuse, "fill"))))
check("the hues on both sides of where yellow ends are told apart as yellow and yellow-green", C.accent_hue(C.YELLOW_ENDS) < 100 < 118 < C.accent_hue(C.YELLOW_ENDS + 1) and C.fill_hue(C.YELLOW_ENDS) < 95 < 128 < C.fill_hue(C.YELLOW_ENDS + 1)
      and C.ground_hue(C.YELLOW_ENDS) == C.YELLOW_ENDS)
strong_red, weak_red, orange_red, middling = C.palette((29, 1.0, 1.0)), C.palette((29, 0.3, 0.3)), C.palette((36, 1.0, 1.0)), C.palette((28, 0.5, 0.6))
check("a strong red: a deep red button with light writing", L(strong_red, "fill") < 0.58 and L(strong_red, "on_fill") > 0.9 and chroma(strong_red, "fill") > 0.14, strong_red["fill"])
check("a red that is not strong (skin, old paper, a faded photograph): a light copper button with dark writing, not a rust one", L(weak_red, "fill") > 0.64 and L(weak_red, "on_fill") < 0.3, weak_red["fill"])
check("a red of middling strength: a salmon button with dark writing (deep, it would be brick)", L(middling, "fill") > 0.64 and L(middling, "on_fill") < 0.3, middling["fill"])
check("an orange-red: a coral button with dark writing", L(orange_red, "fill") > 0.64 and L(orange_red, "on_fill") < 0.3 and chroma(orange_red, "fill") > 0.1, orange_red["fill"])
check("the measures behind it: orange to yellow-green turn to mud when dark, red, green and blue do not; brown and tan are earth colors, blue is not",
      C.murk(60) == C.murk(100) == 1.0 and C.murk(20) == C.murk(140) == C.murk(264) == 0.0 and C.earth(70) == 1.0 and C.earth(264) == 0.0 and 0 < C.murk(38) < 1)

group("two colors (Calico, Tabby)")


def apart(a, b):
    return abs((a - b + 180) % 360 - 180)


def de(p, q, k):
    """How far the color named k is in one set from the same in another (OKLab, times a hundred: 2 can be seen side by side)."""
    return 100 * math.dist(C.rgb_to_oklab(*C.unhex(p[k])), C.rgb_to_oklab(*C.unhex(q[k])))


SOIL = GROUNDS + ("text", "dim")                            # the ground and the plain writing on it
LIT = ("accent", "accent_text", "heart", "fill", "fill2")   # everything that is highlighted
for v in C.LEVELS:
    one, two_ = C.palette(BLUE, v), C.palette(BLUE, v, True)
    check(f"a cover with one color, blue ({v}): the ground and the plain writing are what the one-color theme has, to the last color", all(two_[k] == one[k] for k in SOIL), [(k, one[k], two_[k]) for k in SOIL if two_[k] != one[k]])
    check("... and everything that is highlighted is gold: what is marked, the hearts, the play button and the sliders, under dark writing", all(near(hue(two_, k), 85, 8) for k in LIT) and chroma(two_, "accent") > 0.09
          and L(two_, "fill") > 0.7 and L(two_, "on_fill") < 0.3 and two_["heart"] == two_["accent_text"], [(k, two_[k], round(hue(two_, k))) for k in LIT])
    check("... the second accent is the ground's blue made light, where the one-color theme has silver", near(hue(two_, "accent2"), 264, 12) and L(two_, "accent2") > 0.75 and 0.03 < chroma(two_, "accent2") < 0.09 and chroma(one, "accent2") < 0.02,
          (two_["accent2"], one["accent2"]))
    check("... and it reads well", C.check(two_) == [], C.check(two_))
metal = {h: C.pair((h, 1.0, 1.0, None, 0.0)) for h in (5, 20, 30, 120, 150, 195, 230, 264, 300, 340)}
check("red, green, sea green, blue, violet and pink covers: the ground has the cover's color and the highlights a metal, between copper and gold, a good way from that color",
      all(g[0] == C._grounded(h) and g[1] == 1.0 and 60 <= m[0] <= 90 and apart(m[0], h) >= 45 for h, (g, m) in metal.items()), {h: (g[0], round(m[0])) for h, (g, m) in metal.items()})
check("... copper over sea green and over yellow-green, where gold would sit badly or too near the cover's own color; gold elsewhere", metal[195][1][0] < 70 and metal[120][1][0] < 70 and all(metal[h][1][0] >= 78 for h in (5, 20, 150, 264, 300, 340)),
      {h: round(m[0]) for h, (g, m) in metal.items()})
check("... the metal is richer on a cover of strong color than on a pale one, and never loud", C.pair((264, 1.0, 1.0))[1][1] > C.pair((264, 1.0, 0.2))[1][1] and max(chroma(C.palette((h, 1.0, 1.0), "dark", True), "accent") for h in metal) < 0.14,
      (C.pair((264, 1.0, 1.0))[1], C.pair((264, 1.0, 0.2))[1]))
for name, h, night in (("an orange", 55, 247), ("a golden", 85, 262), ("a yellow", 105, 269)):
    t = (h, 1.0, 1.0, None, 0.0)
    one, two_ = C.palette(t), C.palette(t, "dark", True)
    check(f"{name} cover: no ground can be that color, so the cover's color is in what is highlighted, as in the one-color theme, and the ground under it is a night blue",
          near(hue(two_, "bg1"), night, 8) and chroma(two_, "bg1") / L(two_, "bg1") > 0.14 and apart(hue(two_, "accent"), hue(one, "accent")) < 6 and chroma(two_, "accent") > 0.12
          and apart(hue(two_, "fill"), hue(one, "fill")) < 6 and chroma(one, "bg1") / L(one, "bg1") < 0.05 and C.check(two_) == [], (two_["bg1"], round(hue(two_, "bg1")), two_["accent"], one["bg1"]))
check("where a ground can carry a cover's color: red up to scarlet, and from yellow-green round through green, blue and violet to pink; not orange, gold or yellow",
      all(C.carries(h) for h in (0, 20, 30, 34, 113, 150, 264, 330, 359)) and not any(C.carries(h) for h in (35, 46, 60, 90, 110, 112)), [h for h in range(0, 360) if not C.carries(h)][::11])
check("a scarlet cover takes the ground of the red beside it, the first yellow-greens that of the next ones: at the edges the ground still has room to show its color", C._grounded(33) == 28 and C._grounded(114) == 116
      and C._grounded(20) == 20 and C._grounded(264) == 264 and chroma(C.palette((33, 1.0, 1.0), "dark", True), "bg1") > 1.2 * chroma(C.palette((33, 1.0, 1.0)), "bg1"),
      (C.palette((33, 1.0, 1.0), "dark", True)["bg1"], C.palette((33, 1.0, 1.0))["bg1"]))
check("no cover at all: charcoal and gold", C.pair(None) == (None, C.GOLD) and 60 <= C.GOLD[0] <= 90)

TWO = (264, 1.0, 1.0, 30.0, 0.8)
one, two_ = C.palette(TWO, "dusk"), C.palette(TWO, "dusk", True)
check("a cover with two colors, blue and red: the ground and the plain writing in its main color, as in the one-color theme", all(two_[k] == one[k] for k in SOIL))
check("... and everything that is highlighted in its second color", all(near(hue(two_, k), 30, 12) for k in LIT) and two_["heart"] == two_["accent_text"] and near(hue(two_, "accent2"), 264, 12), [(k, round(hue(two_, k))) for k in LIT])
ICON = (116.6, 0.86, 1.0, 1.9, 1.0)
icon = C.palette(ICON, "dark", True)
check("a yellow-green cover with crimson on it: a pine green ground (dark yellow-green would be olive), crimson highlights, and it reads well", 130 <= hue(icon, "bg1") <= 150 and all(near(hue(icon, k), 1.9, 14) for k in LIT) and C.check(icon) == [],
      (icon["bg1"], icon["accent"], icon["fill"]))
check("a faint second color is given enough strength to be seen as a color", C.pair((264, 1.0, 1.0, 30.0, 0.05))[1] == (30.0, 0.25) and C.pair((264, 1.0, 1.0, 30.0, 0.6))[1] == (30.0, 0.6))
for name, h2, want in (("blue", 264, 264), ("crimson", 20, 15.6), ("green", 160, 160)):
    t = (85, 1.0, 1.0, h2, 1.0)
    one, two_ = C.palette(t), C.palette(t, "dark", True)
    check(f"a golden cover with {name} on it: the other way round, since only the second color can be a ground: a {name} ground, the gold in what is highlighted", near(hue(two_, "bg1"), want, 6)
          and chroma(two_, "bg1") / L(two_, "bg1") > 0.1 and all(near(hue(two_, k), 85, 8) for k in LIT) and C.check(two_) == [], (two_["bg1"], round(hue(two_, "bg1")), two_["accent"]))
check("a golden cover with yellow-green or orange-red on it: neither makes a clear ground, so the night blue it is", near(C.pair((85, 1.0, 1.0, 125, 1.0))[0][0], 262, 4) and near(C.pair((100, 1.0, 1.0, 40, 1.0))[0][0], 267, 5)
      and C.pair((85, 1.0, 1.0, 125, 1.0))[1] == (85, 1.0), (C.pair((85, 1.0, 1.0, 125, 1.0)), C.pair((100, 1.0, 1.0, 40, 1.0))))
check("an orange-red cover with raspberry on it: that ground would be the one-color theme's wine red again, so the night blue it is", near(C.pair((40, 1.0, 1.0, 345, 1.0))[0][0], 236, 5), C.pair((40, 1.0, 1.0, 345, 1.0)))
figure, cast = (28, 0.05, 1.0, None, 0.0), (264, 0.0, 0.1, None, 0.0)
check("a black cover with a red figure: red marks on next to charcoal in the one-color theme, a red ground with gold here: the ground shows a clear color however little of the cover has it",
      chroma(C.palette(figure), "bg1") / L(C.palette(figure), "bg1") < 0.07 and chroma(C.palette(figure, "dark", True), "bg1") / L(C.palette(figure, "dark", True), "bg1") > 0.11, (C.palette(figure)["bg1"], C.palette(figure, "dark", True)["bg1"]))
check("... but a breath of color over a gray cover does not make a colored ground", C.palette(cast, "dark", True)["bg1"] == C.palette(cast)["bg1"] and chroma(C.palette(cast), "bg1") / L(C.palette(cast), "bg1") < 0.06, C.palette(cast, "dark", True)["bg1"])
check("the more of the cover has the color, the more of it the ground takes on, here too", chroma(C.palette((285, 0.0, 0.15), "dark", True), "bg1") < chroma(C.palette((285, 0.6, 1.0), "dark", True), "bg1") < chroma(C.palette((285, 1.0, 1.0), "dark", True), "bg1"))
check("a faint second color near the first (a pale teal on a pale blue cover) could not be told from it at a glance: there the cover counts as having one color, and the highlights are the metal",
      60 <= C.pair((245, 0.1, 0.07, 186, 0.2))[1][0] <= 90 and C.pair((245, 1.0, 1.0, 186, 0.6))[1][0] == 186 and C.pair((245, 0.1, 0.07, 60, 0.2))[1][0] == 60, (C.pair((245, 0.1, 0.07, 186, 0.2)), C.pair((245, 1.0, 1.0, 186, 0.6))))
# never the one-color theme again: for every cover, either what is highlighted or the ground is plainly another color
n2, same, least_marks, least_ground = 0, [], (99, None), (99, None)
for v in C.LEVELS:
    for t in [None] + [(h, am, st, None, 0.0) for h in range(0, 360, 2) for am in (0.0, 0.5, 1.0) for st in (0.0, 0.1, 0.5, 1.0)] + \
             [(h, am, st, (h + d) % 360, s2) for h in range(0, 360, 5) for am in (0.0, 1.0) for st in (0.2, 1.0) for d in range(55, 306, 25) for s2 in (0.1, 1.0)]:
        p1, p2 = C.palette(t, v), C.palette(t, v, True); n2 += 1
        marks, ground = de(p1, p2, "accent"), de(p1, p2, "bg1")
        if marks < 8.0 and ground < 2.0:
            same.append((v, t, round(marks, 1), round(ground, 1)))
        if ground < 1.0:
            least_marks = min(least_marks, (round(marks, 1), (v, t)))
        if marks < 3.0:
            least_ground = min(least_ground, (round(ground, 1), (v, t)))
check(f"{n2:,} covers, with one color, with two and with none: the two-color theme is never the one-color theme again: what is highlighted or the ground is plainly another color", not same, same[:4])
check("... how near they come: where the ground is the same, what is highlighted is 8 or more apart (2 can be seen side by side); where the highlights are the same, the grounds are 2 or more apart",
      least_marks[0] >= 8.0 and least_ground[0] >= 2.0, (least_marks, least_ground))
keys = set(themes.THEMES["aurora"]) - {"label", "dark", "scene", "extra"}
dark = C.palette(BLUE, "dark")
check("every color a hand-made theme names is there", keys <= set(dark) and keys <= set(two_) and set(dark) == set(two_), sorted(keys - set(dark)))
check("the same cover gives the same colors every time", C.palette((123.4, 0.5, 0.5, 300.0, 0.4), "dusk", True) == C.palette((123.4, 0.5, 0.5, 300.0, 0.4), "dusk", True))
check("a tone of three parts, as 2.3 had it, still gives colors, of both kinds", C.check(C.palette((264, 1.0, 1.0))) == [] and C.palette((264, 1.0, 1.0)) == dark and C.palette((264, 1.0, 1.0), "dark", True) == C.palette(BLUE, "dark", True))

group("the four themes")
FOUR = ["copycat", "copycatdusk", "copycatcalico", "copycattabby"]
check("the four are themes, first in the order, and nothing else follows the cover", themes.ORDER[:4] == FOUR and [k for k in themes.ORDER if themes.follows(k)] == FOUR, themes.ORDER[:5])
check("their names: Prowl and Pounce (one color), Calico and Tabby (two)", [themes.short(k) for k in FOUR] == ["Copycat Prowl", "Copycat Pounce", "Copycat Calico", "Copycat Tabby"], [themes.short(k) for k in FOUR])
check("... and the line about each says which it is", "one color" in themes.tagline("copycat") and "two colors" in themes.tagline("copycatcalico") and "lighter" in themes.tagline("copycatdusk") and "lighter" in themes.tagline("copycattabby")
      and max(len(themes.tagline(k)) for k in FOUR) <= 40, [themes.tagline(k) for k in FOUR])
check("the two of 2.3 keep the names settings have saved for them, so a saved choice still holds", themes.canonical("copycat") == "copycat" and themes.canonical("copycatdusk") == "copycatdusk"
      and themes.THEMES["copycat"]["follows"] == "dark" and themes.THEMES["copycatdusk"]["follows"] == "dusk" and not themes.THEMES["copycat"]["two"] and themes.THEMES["copycattabby"]["two"])
check("every theme is in the order once", sorted(themes.ORDER) == sorted(themes.THEMES) and len(set(themes.ORDER)) == len(themes.ORDER))
check("all are dark themes with a name and a line about them", all(themes.THEMES[k]["dark"] is True and themes.short(k) and themes.tagline(k) for k in FOUR), [themes.tagline(k) for k in FOUR])
themes.set_tone(None)
check("with nothing playing all four are charcoal: Prowl and Pounce with silver, Calico and Tabby with gold", all(themes.THEMES[k]["bg1"] == C.palette(None, themes.THEMES[k]["follows"])["bg1"] for k in FOUR)
      and all(chroma(themes.THEMES[k], "accent") < 0.05 for k in FOUR[:2]) and all(chroma(themes.THEMES[k], "accent") > 0.08 and near(hue(themes.THEMES[k], "accent"), 84, 8) for k in FOUR[2:]), [themes.THEMES[k]["accent"] for k in FOUR])
TWO = (264, 1.0, 1.0, 30.0, 0.8)
check("told a cover, all four change, each in its own depth and kind", themes.set_tone(TWO) is True and themes.tone() == TWO
      and all({c: x for c, x in themes.THEMES[k].items() if isinstance(x, str) and x.startswith("#")} == C.palette(TWO, themes.THEMES[k]["follows"], themes.THEMES[k]["two"]) for k in FOUR)
      and themes.THEMES["copycat"]["fill"] != themes.THEMES["copycatcalico"]["fill"] and themes.THEMES["copycat"]["accent"] != themes.THEMES["copycatcalico"]["accent"]
      and themes.THEMES["copycat"]["bg1"] == themes.THEMES["copycatcalico"]["bg1"] != themes.THEMES["copycattabby"]["bg1"], [(themes.THEMES[k]["accent"], themes.THEMES[k]["fill"]) for k in FOUR])
check("told the same cover again, nothing changes and they say so", themes.set_tone(TWO) is False and themes.set_tone(list(TWO)) is False)
dark, dusk = C.palette(TWO, "dark"), C.palette(TWO, "dusk")
check("the hand-made themes are left alone", themes.THEMES["aurora"]["bg1"] == "#0f152c" and themes.rgba("aurora", "bg1") == themes.rgba_at_rest("aurora", "bg1"))
check("their colors with nothing playing can still be asked for (stand-in covers are drawn in them)", themes.rgba_at_rest("copycat", "bg1")[:3] == C.unhex(C.palette(None)["bg1"]) and themes.rgba("copycat", "bg1")[:3] == C.unhex(dark["bg1"]))
check("stand-in covers are charcoal and silver under all four, whatever plays: under Calico and Tabby too (in their gold they would be tan tiles)",
      all(themes.rgba_at_rest(k, c)[:3] == C.unhex(C.palette(None, themes.THEMES[k]["follows"])[c]) for k in FOUR for c in ("accent", "accent2", "bg0"))
      and themes.rgba("copycatcalico", "accent")[:3] != themes.rgba_at_rest("copycatcalico", "accent")[:3], [themes.rgba_at_rest(k, "accent")[:3] for k in FOUR])
css = themes.css_colors("copycat")
check("the stylesheet gets every color by name and nothing that is not a color", all(f"@define-color mew_{k} " in css for k in ("bg0", "bg3", "line", "text", "dim", "accent", "accent2", "accent3", "accent_text", "heart", "fill", "fill2", "on_fill", "knob"))
      and "follows" not in css and "scene" not in css and "mew_two" not in css and dark["accent"] in css)
check("told no cover, they are as with nothing playing again", themes.set_tone(None) is True and themes.THEMES["copycat"]["bg1"] == C.palette(None)["bg1"] and themes.THEMES["copycatcalico"]["accent"] == C.palette(None, "dark", True)["accent"] and themes.tone() is None)
one_css, two_css = themes.extra_css("copycat", config.ART), themes.extra_css("copycatcalico", config.ART)
check("the two-color themes keep each color to its place: the glow in the corner is the ground's own color, the edge of the panels and their headings are the highlights'",
      "radial-gradient(ellipse at 90% -10%, alpha(@mew_accent2," in two_css and "alpha(@mew_accent," in two_css and ".section-head { color: alpha(@mew_accent_text" in two_css
      and "radial-gradient(ellipse at 90% -10%, alpha(@mew_accent," in one_css and "section-head" not in one_css.split("themes/copycat.svg")[1].split("headerbar.top")[1]
      and themes.extra_css("copycattabby", config.ART).split(".svg")[1] == two_css.split(".svg")[1] and themes.extra_css("copycatdusk", config.ART).split(".svg")[1] == one_css.split(".svg")[1])
PICS = {"copycat": "copycat", "copycatdusk": "copycat-pounce", "copycatcalico": "copycat-calico", "copycattabby": "copycat-tabby"}
check("each has a picture of its own for the side menu, named in its rules", all(os.path.isfile(os.path.join(config.ART, "themes", f + ".svg")) and f"themes/{f}.svg" in themes.extra_css(k, config.ART) for k, f in PICS.items())
      and len({open(os.path.join(config.ART, "themes", f + ".svg"), encoding="utf-8").read() for f in PICS.values()}) == 4)
for k, f in PICS.items():
    try:
        doc = xml.dom.minidom.parse(os.path.join(config.ART, "themes", f + ".svg")).documentElement
        shades = {e.getAttribute(a).lower() for e in doc.getElementsByTagName("*") for a in ("fill", "stroke", "stop-color") if e.getAttribute(a) and not e.getAttribute(a).startswith("url(")}
        check(f"{themes.short(k)}: a picture of the size of the others, in white and black only (the ground shows through, whatever its color)", doc.getAttribute("viewBox") == "0 0 480 200" and shades <= {"#fff", "#000", "none"}, sorted(shades))
    except Exception as e:
        check(f"{themes.short(k)}: the picture can be read", False, e)
W.done()
