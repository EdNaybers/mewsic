"""Mew, the Mewsic mascot, drawn with cairo so one routine serves the logo, placeholder covers and the animated cat."""
import math, colorsys, hashlib


def rgb(hexstr, a=1.0):
    h = hexstr.lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)


def mix(c1, c2, t):
    return tuple(c1[i] + (c2[i] - c1[i]) * t for i in range(3)) + (1.0,)


def draw_cat(cr, cx, cy, r, fur=(0.92, 0.95, 1, 1), accent=(0.37, 0.95, 0.84, 1), accent2=(0.70, 0.55, 1.0, 1), dark=(0.04, 0.06, 0.12, 1),
             blink=0.0, ear=0.0, mood="open", phones=True, glow=0.0):
    """Cat head centered at (cx, cy), about r wide each side. blink 0..1, ear = twitch in radians, mood: open | happy | sleep."""
    cr.save()
    cr.translate(cx, cy)
    cr.scale(r, r)
    if glow > 0:
        import cairo
        g = cairo.RadialGradient(0, 0.1, 0.5, 0, 0.1, 1.9)
        g.add_color_stop_rgba(0, accent[0], accent[1], accent[2], 0.55 * glow)
        g.add_color_stop_rgba(1, accent[0], accent[1], accent[2], 0)
        cr.set_source(g); cr.arc(0, 0.1, 1.9, 0, 7); cr.fill()
    if phones:  # headband behind the head
        cr.set_source_rgba(*accent2); cr.set_line_width(0.13); cr.set_line_cap(1)
        cr.arc(0, 0.12, 1.06, math.radians(197), math.radians(343)); cr.stroke()
    for side in (-1, 1):  # ears
        cr.save(); cr.scale(side, 1); cr.translate(0.62, -0.42); cr.rotate(ear * (1 if side > 0 else 0.6)); cr.translate(-0.62, 0.42)
        cr.set_source_rgba(*fur)
        cr.move_to(0.28, -0.60); cr.curve_to(0.50, -0.86, 0.74, -1.08, 0.84, -1.06); cr.curve_to(0.93, -1.04, 0.98, -0.62, 0.95, -0.22); cr.close_path(); cr.fill()
        cr.set_source_rgba(*accent2)
        cr.move_to(0.50, -0.62); cr.curve_to(0.62, -0.78, 0.75, -0.90, 0.79, -0.88); cr.curve_to(0.84, -0.84, 0.85, -0.62, 0.83, -0.42); cr.close_path(); cr.fill()
        cr.restore()
    cr.set_source_rgba(*fur)  # head
    cr.save(); cr.translate(0, 0.12); cr.scale(1.0, 0.84); cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore(); cr.fill()
    if phones:
        for side in (-1, 1):
            cr.set_source_rgba(*accent2)
            x = side * 1.0
            _rrect(cr, x - 0.15, -0.16, 0.30, 0.60, 0.13); cr.fill()
            cr.set_source_rgba(*accent)
            _rrect(cr, x - 0.06, -0.04, 0.12, 0.36, 0.06); cr.fill()
    cr.set_source_rgba(*dark)  # eyes
    for side in (-1, 1):
        ex, ey = side * 0.40, 0.06
        if mood == "happy":
            cr.set_line_width(0.09); cr.set_line_cap(1); cr.arc(ex, ey + 0.10, 0.17, math.radians(200), math.radians(340)); cr.stroke()
        elif mood == "sleep":
            cr.set_line_width(0.08); cr.set_line_cap(1); cr.arc(ex, ey - 0.06, 0.16, math.radians(20), math.radians(160)); cr.stroke()
        else:
            h = max(0.035, 0.23 * (1 - blink))
            cr.save(); cr.translate(ex, ey); cr.scale(0.155, h); cr.arc(0, 0, 1, 0, 2 * math.pi); cr.restore(); cr.fill()
            if blink < 0.5:
                cr.set_source_rgba(1, 1, 1, 0.95); cr.arc(ex + 0.05, ey - 0.08, 0.05, 0, 7); cr.fill(); cr.set_source_rgba(*dark)
    cr.set_source_rgba(*accent2)  # nose
    cr.move_to(-0.075, 0.33); cr.line_to(0.075, 0.33); cr.line_to(0, 0.42); cr.close_path(); cr.fill()
    cr.set_source_rgba(*dark); cr.set_line_width(0.045); cr.set_line_cap(1)  # mouth
    cr.move_to(0, 0.42); cr.curve_to(0, 0.52, -0.14, 0.54, -0.17, 0.46); cr.stroke()
    cr.move_to(0, 0.42); cr.curve_to(0, 0.52, 0.14, 0.54, 0.17, 0.46); cr.stroke()
    cr.set_source_rgba(dark[0], dark[1], dark[2], 0.55); cr.set_line_width(0.03)  # whiskers
    for side in (-1, 1):
        for dy, ang in ((0.30, -0.10), (0.40, 0.04), (0.50, 0.18)):
            cr.move_to(side * 0.50, dy); cr.line_to(side * 0.82, dy + ang * 0.5); cr.stroke()
    cr.restore()


def _rrect(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0); cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi); cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2); cr.close_path()


def rrect(cr, x, y, w, h, r):
    _rrect(cr, x, y, w, h, min(r, w / 2, h / 2))


def placeholder(cr, size, text, palette):
    """Cover stand-in: a soft gradient picked from the theme by the album's name, with Mew in the middle."""
    import cairo
    hsh = hashlib.md5((text or "?").encode("utf-8", "replace")).digest()
    c1, c2, bg = palette
    t = hsh[0] / 255.0
    a = mix(c1, c2, t); b = mix(c2, c1, hsh[1] / 255.0)
    h, s, v = colorsys.rgb_to_hsv(*a[:3]); a = colorsys.hsv_to_rgb((h + (hsh[2] / 255 - 0.5) * 0.10) % 1, min(1, s * 0.9), v * 0.62)
    h, s, v = colorsys.rgb_to_hsv(*b[:3]); b = colorsys.hsv_to_rgb((h + (hsh[3] / 255 - 0.5) * 0.12) % 1, min(1, s * 0.8), v * 0.30)
    g = cairo.LinearGradient(0, 0, size * (0.4 + 0.6 * hsh[4] / 255), size)
    g.add_color_stop_rgb(0, *a); g.add_color_stop_rgb(1, *b)
    cr.set_source(g); cr.rectangle(0, 0, size, size); cr.fill()
    cr.set_source_rgba(1, 1, 1, 0.05)
    for i in range(3):
        cr.arc(size * hsh[5 + i] / 255, size * hsh[8 + i] / 255, size * (0.18 + 0.2 * hsh[11 + i] / 255), 0, 7); cr.fill()
    draw_cat(cr, size / 2, size * 0.52, size * 0.24, fur=(1, 1, 1, 0.20), accent=(1, 1, 1, 0.30), accent2=(1, 1, 1, 0.12), dark=(0, 0, 0, 0.28), mood="happy")
