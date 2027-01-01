"""Visualizer. Scenes are drawn with cairo on the CPU at a modest internal size, then the graphics chip only has to
stretch one picture to the window. That keeps the load on a small integrated GPU close to nothing, even fullscreen at 4K.

First four pictures of space (warp tunnel, spectrum nebula, ringed planet, star chart), then spectrum-analyzer and shape
looks, then the ten Wave.js shapes, ported line by line from Wave.js 2.0.5 (MIT license, Austin Michaud). MilkDrop lives
in milkdrop.py.
"""
import math, random, time
import cairo
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gtk, Gdk, Gsk, Graphene, GLib
from . import catart

TAU = math.pi * 2
NB = 96


class Analyzer:
    """Smooths the engine's spectrum into what scenes use: bands f[0..95], bass/mid/high/level 0..1, a beat pulse, a waveform."""
    def __init__(self, player):
        self.p = player
        self.f = [0.0] * NB
        self.bass = self.mid = self.high = self.level = self.beat = 0.0
        self.avg = 0.0
        self.last_beat = 0.0
        self.w = []
        self.want_wave = False       # only two scenes draw the waveform
        self.want_bytes = False      # Wave.js shapes need the browser-style byte spectrum
        self.lin = [0.0] * 256
        self.bytes = [0.0] * 256

    def update(self, dt):
        new = self.p.bands(NB)
        f = self.f
        fall = 1.5 * dt
        for i in range(NB):
            v = new[i]
            f[i] = f[i] + (v - f[i]) * 0.65 if v > f[i] else max(v, f[i] - fall)
        self.bass = sum(f[0:22]) / 22
        self.mid = sum(f[22:62]) / 40
        self.high = sum(f[62:NB]) / (NB - 62)
        self.level = sum(f) / NB
        raw_bass = sum(new[0:22]) / 22
        self.avg += (raw_bass - self.avg) * min(1.0, dt * 2.5)
        now = time.monotonic()
        if raw_bass > self.avg * 1.25 + 0.04 and raw_bass > 0.22 and now - self.last_beat > 0.2:
            self.beat = 1.0; self.last_beat = now
        else:
            self.beat = max(0.0, self.beat - dt * 4.5)
        if self.want_wave:
            self.w = self.p.wave(256)
        if self.want_bytes:
            self._bytes(dt)
        return self

    def _bytes(self, dt):
        """What a browser analyzer hands Wave.js: bins as 0..255 over -100..-30 dB, smoothed in time (constant 0.85 per 60th of a second)."""
        db = self.p.spectrum_db()
        tau = 0.85 ** (dt * 60.0)
        lin, out = self.lin, self.bytes
        log10 = math.log10
        n = len(db) if db else 0
        rate = (self.p.stream_format().get("in") or (None, 44100, 2))[1] or 44100
        dec = 1 if rate < 70000 else (2 if rate < 140000 else 4)   # high-rate files: keep each bin on the pitch a browser would give it
        for i in range(256):
            j = i // dec
            x = 10.0 ** ((db[j] - 2.2) / 20.0) if j < n else 0.0     # 2.2 dB: the analyzers scale their windows differently
            v = lin[i] = lin[i] * tau + x * (1.0 - tau)
            b = (20.0 * log10(v) + 100.0) * (255.0 / 70.0) if v > 1e-5 else 0.0
            out[i] = 0.0 if b < 0.0 else (255.0 if b > 255.0 else b)


def _rgba(cr, c, a=1.0):
    cr.set_source_rgba(c[0], c[1], c[2], a)


def _band(a, x):
    """Band value at 0..1 across the spectrum."""
    i = max(0, min(NB - 1, int(x * NB)))
    return a.f[i]


# ------------------------------------------------------------------ the four of space
def warp(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    if "s" not in k:
        k["s"] = [[random.uniform(-1, 1), random.uniform(-1, 1), random.random()] for _ in range(420)]
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.35 * dt * 60)); cr.paint()
    sp = (0.004 + a.level * 0.05 + a.beat * 0.02) * dt * 60
    cx, cy = w / 2, h / 2
    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    for s in k["s"]:
        z0 = s[2]; s[2] -= sp
        if s[2] <= 0.02:
            s[0], s[1], s[2] = random.uniform(-1, 1), random.uniform(-1, 1), 1.0
            continue
        _rgba(cr, c1 if int(s[0] * 7) % 2 else c2, min(1.0, 1.2 - s[2]))
        cr.set_line_width(max(1.0, (1 - s[2]) * 3 * (w / 900)))
        cr.move_to(cx + s[0] / z0 * cx, cy + s[1] / z0 * cy); cr.line_to(cx + s[0] / s[2] * cx, cy + s[1] / s[2] * cy); cr.stroke()
    r = min(w, h) * (0.05 + a.bass * 0.12)
    g = cairo.RadialGradient(cx, cy, 0, cx, cy, r * 3)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.06 + a.beat * 0.4); g.add_color_stop_rgba(1, 1, 1, 1, 0)
    cr.set_source(g); cr.arc(cx, cy, r * 3, 0, TAU); cr.fill()


def nebula(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.22 * dt * 60)); cr.paint()
    cr.set_operator(cairo.OPERATOR_ADD)
    vals = (a.bass, a.mid, a.high, a.level, a.beat)
    for i in range(5):
        x = w * (0.5 + 0.34 * math.sin(t * 0.11 * (i + 1) + i * 2)); y = h * (0.5 + 0.3 * math.cos(t * 0.09 * (i + 2) + i))
        r = min(w, h) * (0.16 + vals[i] * 0.3)
        c = c1 if i % 2 else c2
        al = 0.10 + a.level * 0.25
        g = cairo.RadialGradient(x, y, 0, x, y, r); g.add_color_stop_rgba(0, c[0], c[1], c[2], al); g.add_color_stop_rgba(1, 0, 0, 0, 0)
        cr.set_source(g); cr.arc(x, y, r, 0, TAU); cr.fill()
    n = 96; bw = w / n / 2
    for i in range(n):
        v = _band(a, (i / n) ** 1.25)
        bh = v * v * h * 0.42
        _rgba(cr, c1 if i % 2 else c2, 0.9)
        cr.rectangle(w / 2 + i * bw, h / 2 - bh, bw * 0.7, bh * 2); cr.rectangle(w / 2 - (i + 1) * bw, h / 2 - bh, bw * 0.7, bh * 2); cr.fill()
    cr.set_operator(cairo.OPERATOR_OVER)


def planet(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    if "s" not in k:
        k["s"] = [(random.random(), random.random(), random.random()) for _ in range(160)]
    _rgba(cr, bg); cr.paint()
    for s in k["s"]:
        cr.set_source_rgba(1, 1, 1, min(1.0, (0.3 + 0.7 * abs(math.sin(t * (0.3 + s[2]) + s[0] * 9))) * (0.5 + a.high)))
        cr.rectangle(s[0] * w, s[1] * h, 1.6, 1.6); cr.fill()
    cx, cy = w / 2, h * 0.52
    R = min(w, h) * (0.2 + a.bass * 0.03); tilt = 0.32
    wv = a.w
    def ring(front):
        cr.set_line_width(max(1.0, w / 700))
        for j in range(5):
            rr = R * (1.45 + j * 0.16)
            _rgba(cr, c1 if j % 2 else c2, 0.85 - j * 0.12)
            N = 120
            for i in range(N + 1):
                th = (0 if front else math.pi) + i / N * math.pi
                wave = wv[(i * 2 + j * 41) % len(wv)] if wv else 0.0
                r2 = rr * (1 + wave * 0.12 * (1 + a.level * 2))
                x = cx + math.cos(th + t * 0.15) * r2; y = cy + math.sin(th + t * 0.15) * r2 * tilt
                (cr.line_to if i else cr.move_to)(x, y)
            cr.stroke()
    ring(False)
    g = cairo.RadialGradient(cx - R * 0.4, cy - R * 0.4, R * 0.1, cx, cy, R)
    g.add_color_stop_rgb(0, *c1[:3]); g.add_color_stop_rgb(0.6, *c2[:3]); g.add_color_stop_rgb(1, 0.02, 0.024, 0.047)
    cr.set_source(g); cr.arc(cx, cy, R, 0, TAU); cr.fill()
    cr.save(); cr.arc(cx, cy, R, 0, TAU); cr.clip(); cr.set_source_rgba(0, 0, 0, 0.18)
    for i in range(6):
        cr.rectangle(cx - R, cy - R + i * R / 3 + math.sin(t * 0.2 + i) * R * 0.04, R * 2, R * (0.06 + a.mid * 0.08)); cr.fill()
    cr.restore()
    ring(True)


def chart(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    if "n" not in k:
        k["n"] = [(0.06 + random.random() * 0.88, 0.1 + random.random() * 0.8, (i * 3.4 + 2) / NB) for i in range(26)]
        k["l"] = []
        for i, p in enumerate(k["n"]):
            d = sorted((math.hypot(p[0] - q[0], p[1] - q[1]), j) for j, q in enumerate(k["n"]))
            k["l"] += [(i, d[1][1]), (i, d[2][1])]
    _rgba(cr, bg); cr.paint()
    _rgba(cr, c1, 0.10); cr.set_line_width(1)
    st = w / 24
    x = (t * 6) % st
    while x < w:
        cr.move_to(x, 0); cr.line_to(x, h); x += st
    y = 0
    while y < h:
        cr.move_to(0, y); cr.line_to(w, y); y += st
    cr.stroke()
    sw = ((t * 0.12) % 1) * w
    g = cairo.LinearGradient(sw - w * 0.12, 0, sw, 0); g.add_color_stop_rgba(0, 0, 0, 0, 0); g.add_color_stop_rgba(1, c1[0], c1[1], c1[2], 0.25 + a.beat * 0.4)
    cr.set_source(g); cr.rectangle(sw - w * 0.12, 0, w * 0.12, h); cr.fill()
    cr.set_line_width(max(1.0, w / 900))
    for i, j in k["l"]:
        p, q = k["n"][i], k["n"][j]
        v = (_band(a, p[2]) + _band(a, q[2])) / 2
        _rgba(cr, c2, 0.12 + v * 0.8); cr.move_to(p[0] * w, p[1] * h); cr.line_to(q[0] * w, q[1] * h); cr.stroke()
    for p in k["n"]:
        v = _band(a, p[2]); r = (3 + v * 16) * (w / 900)
        _rgba(cr, c1, 0.25 + v * 0.75); cr.arc(p[0] * w, p[1] * h, r, 0, TAU); cr.fill()
        cr.set_source_rgb(1, 1, 1); cr.arc(p[0] * w, p[1] * h, max(1.2, r * 0.25), 0, TAU); cr.fill()


# ------------------------------------------------------------------ spectrum looks
def _grad(pal, y0, y1):
    c1, c2, _ = pal
    g = cairo.LinearGradient(0, y1, 0, y0)
    g.add_color_stop_rgb(0, 1, 1, 1); g.add_color_stop_rgb(0.35, *c1[:3]); g.add_color_stop_rgb(1, *c2[:3])
    return g


def bars(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    _rgba(cr, bg); cr.paint()
    n = 48; pk = k.setdefault("pk", [0.0] * n)
    base = h * 0.72; top = h * 0.08
    bw = w * 0.9 / n; x0 = w * 0.05
    cr.set_source(_grad(pal, base, top))
    for i in range(n):
        v = max(a.f[2 * i], a.f[2 * i + 1])
        bh = v * (base - top)
        catart.rrect(cr, x0 + i * bw + bw * 0.175, base - bh, bw * 0.65, bh + 0.01, bw * 0.3)
        pk[i] = max(v, pk[i] - dt * 0.35)
    cr.fill()
    cr.set_source_rgba(1, 1, 1, 0.9)
    for i in range(n):
        cr.rectangle(x0 + i * bw + bw * 0.175, base - pk[i] * (base - top) - 3, bw * 0.65, 2.5)
    cr.fill()
    cr.save(); cr.translate(0, base * 2 + 4); cr.scale(1, -0.38)   # mirror image under the floor
    cr.set_source(_grad(pal, base, top))
    for i in range(n):
        v = max(a.f[2 * i], a.f[2 * i + 1]); bh = v * (base - top)
        catart.rrect(cr, x0 + i * bw + bw * 0.175, base - bh, bw * 0.65, bh + 0.01, bw * 0.3)
    cr.fill_preserve(); cr.restore(); cr.new_path()
    g = cairo.LinearGradient(0, base, 0, h); g.add_color_stop_rgba(0, bg[0], bg[1], bg[2], 0.62); g.add_color_stop_rgba(1, bg[0], bg[1], bg[2], 1)
    cr.set_source(g); cr.rectangle(0, base + 4, w, h - base); cr.fill()


def led(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    n, rows = 32, 22
    bw = w * 0.9 / n; x0 = w * 0.05; y0 = h * 0.9; sh = h * 0.8 / rows
    if k.get("size") != (w, h):   # the unlit grid never changes: draw it once
        k["size"] = (w, h)
        g = cairo.ImageSurface(cairo.FORMAT_RGB24, w, h); c = cairo.Context(g); _rgba(c, bg); c.paint()
        c.set_source_rgba(c2[0], c2[1], c2[2], 0.09)
        for i in range(n):
            for r in range(rows):
                c.rectangle(x0 + i * bw + bw * 0.12, y0 - (r + 1) * sh + sh * 0.18, bw * 0.76, sh * 0.64)
        c.fill(); k["grid"] = g
    cr.set_source_surface(k["grid"], 0, 0); cr.paint()
    pk = k.setdefault("pk", [0.0] * n)
    lit = []
    for i in range(n):
        v = max(a.f[3 * i], a.f[3 * i + 1], a.f[3 * i + 2])
        pk[i] = max(v, pk[i] - dt * 0.3)
        lit.append((int(v * rows + 0.5), int(pk[i] * rows + 0.5)))
    for r in range(rows):    # one fill per row: every segment in a row shares a color
        f = r / rows
        col = (c2[0] + (c1[0] - c2[0]) * f / 0.8, c2[1] + (c1[1] - c2[1]) * f / 0.8, c2[2] + (c1[2] - c2[2]) * f / 0.8) if f < 0.8 else (1, 1, 1)
        any_ = False
        for i in range(n):
            if r < lit[i][0] or r == lit[i][1] - 1:
                cr.rectangle(x0 + i * bw + bw * 0.12, y0 - (r + 1) * sh + sh * 0.18, bw * 0.76, sh * 0.64); any_ = True
        if any_:
            cr.set_source_rgb(*col); cr.fill()


def radial(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.4 * dt * 60)); cr.paint()
    cx, cy = w / 2, h / 2
    R = min(w, h) * (0.16 + a.bass * 0.05); L = min(w, h) * 0.3
    n = 96; k["rot"] = k.get("rot", 0.0) + dt * (0.15 + a.level * 0.5)
    cr.set_line_cap(cairo.LINE_CAP_ROUND); cr.set_line_width(max(2.0, TAU * R / n * 0.55))
    for i in range(n):
        v = a.f[(i * 2) % NB] if i < n // 2 else a.f[((n - 1 - i) * 2) % NB]
        th = k["rot"] + i / n * TAU
        f = i / n
        _rgba(cr, (c1[0] + (c2[0] - c1[0]) * abs(2 * f - 1), c1[1] + (c2[1] - c1[1]) * abs(2 * f - 1), c1[2] + (c2[2] - c1[2]) * abs(2 * f - 1)), 0.95)
        r1 = R * 1.08; r2 = r1 + 4 + v * v * L
        cr.move_to(cx + math.cos(th) * r1, cy + math.sin(th) * r1); cr.line_to(cx + math.cos(th) * r2, cy + math.sin(th) * r2); cr.stroke()
    g = cairo.RadialGradient(cx, cy, 0, cx, cy, R)
    g.add_color_stop_rgba(0, c1[0], c1[1], c1[2], 0.25 + a.beat * 0.5); g.add_color_stop_rgba(1, c2[0], c2[1], c2[2], 0.04)
    cr.set_source(g); cr.arc(cx, cy, R, 0, TAU); cr.fill()


def graph(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    _rgba(cr, bg); cr.paint()
    base = h * 0.82
    for layer, (col, amp, alpha) in enumerate(((c2, 0.62, 0.35), (c1, 0.5, 0.55))):
        n = 48
        pts = [(w * i / (n - 1), base - max(a.f[2 * i], a.f[2 * i + 1]) ** (1.4 if layer else 1.0) * h * amp) for i in range(n)]
        cr.move_to(0, base); cr.line_to(*pts[0])
        for i in range(1, n):
            xm = (pts[i - 1][0] + pts[i][0]) / 2
            cr.curve_to(xm, pts[i - 1][1], xm, pts[i][1], pts[i][0], pts[i][1])
        cr.line_to(w, base); cr.close_path()
        g = cairo.LinearGradient(0, base - h * amp, 0, base)
        g.add_color_stop_rgba(0, col[0], col[1], col[2], alpha); g.add_color_stop_rgba(1, col[0], col[1], col[2], 0.02)
        cr.set_source(g); cr.fill_preserve(); _rgba(cr, col, 0.95); cr.set_line_width(max(1.5, w / 700)); cr.stroke()
    if a.w:
        _rgba(cr, (1, 1, 1), 0.5); cr.set_line_width(max(1.2, w / 900))
        n = len(a.w)
        for i, v in enumerate(a.w):
            (cr.line_to if i else cr.move_to)(w * i / (n - 1), h * 0.91 + v * h * 0.06)
        cr.stroke()


# ------------------------------------------------------------------ shapes
def flower(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.3 * dt * 60)); cr.paint()
    cx, cy = w / 2, h / 2; s = min(w, h)
    k["rot"] = k.get("rot", 0.0) + dt * 0.12
    n = 24
    for ring_, (col, scale) in enumerate(((c2, 1.0), (c1, 0.62))):
        for i in range(n):          # all petals of a ring go into one path: one fill, one outline
            v = a.f[(i * 3 + ring_ * 7) % 66]
            th = k["rot"] * (1 if ring_ else -1) + i / n * TAU
            L = s * scale * (0.12 + v * 0.26)
            co, si = math.cos(th), math.sin(th)
            def P(x, y):
                return cx + x * co - y * si, cy + x * si + y * co
            cr.move_to(cx, cy)
            cr.curve_to(*P(L * 0.35, -L * 0.28), *P(L * 0.85, -L * 0.2), *P(L, 0))
            cr.curve_to(*P(L * 0.85, L * 0.2), *P(L * 0.35, L * 0.28), cx, cy)
        cr.set_fill_rule(cairo.FILL_RULE_WINDING)
        _rgba(cr, col, 0.10 + a.level * 0.25); cr.fill_preserve()
        _rgba(cr, col, 0.85); cr.set_line_width(max(1.0, s * 0.0025)); cr.stroke()
    g = cairo.RadialGradient(cx, cy, 0, cx, cy, s * 0.08)
    g.add_color_stop_rgba(0, 1, 1, 1, 0.5 + a.beat * 0.5); g.add_color_stop_rgba(1, c1[0], c1[1], c1[2], 0)
    cr.set_source(g); cr.arc(cx, cy, s * 0.08, 0, TAU); cr.fill()


def blob(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.25 * dt * 60)); cr.paint()
    cx, cy = w / 2, h / 2; s = min(w, h)
    n = 64
    for layer, (col, base, amp, lw) in enumerate(((c2, 0.30, 0.16, 0.012), (c1, 0.24, 0.12, 0.008), ((1, 1, 1), 0.18, 0.07, 0.004))):
        pts = []
        fill_a = (0.10 + a.level * 0.12) * (0.35 if layer == 2 else 1.0)
        for i in range(n):
            v = a.f[(i if i < n // 2 else n - i) * 2 % NB]
            th = i / n * TAU + t * (0.1 + layer * 0.07)
            r = s * (base + v * amp + 0.012 * math.sin(th * 3 + t * (1 + layer)))
            pts.append((cx + math.cos(th) * r, cy + math.sin(th) * r))
        cr.move_to((pts[-1][0] + pts[0][0]) / 2, (pts[-1][1] + pts[0][1]) / 2)
        for i in range(n):
            p, q = pts[i], pts[(i + 1) % n]
            cr.curve_to(p[0], p[1], p[0], p[1], (p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        cr.close_path()
        _rgba(cr, col, fill_a); cr.fill_preserve()
        _rgba(cr, col, 0.9); cr.set_line_width(s * lw); cr.stroke()


def rings(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    cr.set_source_rgba(bg[0], bg[1], bg[2], min(1.0, 0.3 * dt * 60)); cr.paint()
    cx, cy = w / 2, h / 2; s = min(w, h)
    for i in range(9):
        v = a.f[4 + i * 8]
        r = s * (0.06 + i * 0.048 + v * 0.03)
        _rgba(cr, c1 if i % 2 else c2, 0.25 + v * 0.75)
        cr.set_line_width(max(1.5, s * (0.003 + v * 0.012)))
        cr.arc(cx, cy, r, t * (0.2 + i * 0.05), t * (0.2 + i * 0.05) + TAU * (0.55 + v * 0.45)); cr.stroke()


def mew(cr, w, h, a, t, k, pal, dt):
    c1, c2, bg = pal
    if "s" not in k:
        k["s"] = [(random.random(), random.random(), random.random()) for _ in range(120)]
        k["blink"] = 0.0; k["nb"] = t + 3
    _rgba(cr, bg); cr.paint()
    for s in k["s"]:
        cr.set_source_rgba(1, 1, 1, 0.25 + 0.6 * abs(math.sin(t * (0.4 + s[2]) + s[0] * 9)) * (0.4 + a.high))
        cr.arc(s[0] * w, s[1] * h, 1.2 + s[2] * 1.4, 0, TAU); cr.fill()
    cx, cy = w / 2, h * 0.5; s_ = min(w, h)
    n = 30; base = s_ * 0.32
    for side in (-1, 1):   # sound whiskers to both sides
        for i in range(n):
            v = a.f[i * 3]
            x = cx + side * (base + i * (w * 0.5 - base) / n)
            hh = v * v * h * 0.3 + 2
            f = i / n
            _rgba(cr, (c1[0] + (c2[0] - c1[0]) * f, c1[1] + (c2[1] - c1[1]) * f, c1[2] + (c2[2] - c1[2]) * f), 0.9 - f * 0.5)
            catart.rrect(cr, x - (w * 0.5 - base) / n * 0.3, cy - hh, (w * 0.5 - base) / n * 0.6, hh * 2, 4); cr.fill()
    if t > k["nb"]:
        k["blink"] = 1.0; k["nb"] = t + random.uniform(2.5, 6)
    k["blink"] = max(0.0, k["blink"] - dt * 7)
    r = s_ * (0.2 + a.bass * 0.025)
    catart.draw_cat(cr, cx, cy + s_ * 0.02 - a.beat * s_ * 0.012, r, fur=(0.93, 0.95, 1, 1), accent=tuple(c1[:3]) + (1,), accent2=tuple(c2[:3]) + (1,),
                    dark=(0.03, 0.04, 0.09, 1), blink=k["blink"], ear=-a.bass * 0.35, mood="happy" if a.beat > 0.5 else "open", glow=0.4 + a.level)


# ------------------------------------------------------------------ Wave.js shapes
# Ported from Wave.js 2.0.5 by Austin Michaud (MIT license, see THIRD-PARTY.txt).
# Wave.js measures loudness in screen pixels (0..255); here that is scaled to the picture, so a shape looks the same at any
# detail setting. One deliberate difference: where a shape has more rays or petals than its frequency band has values, Wave.js
# gives every one the same value (they pulse as one piece); here each gets its own.
WV_REF = 900.0


def _wv_band(a, band, mirror=False):
    b = a.bytes
    d = b[0:32] if band == "base" else (b[33:64] if band == "lows" else b[65:256])
    if mirror:
        n = len(d); m = math.ceil(n / 2)
        d = d[:m] + [d[m - 1 - j] for j in range(n - m)]
    return d


def _wv_pick(d, count, i):
    n = len(d); step = n // count
    return d[min(n - 1, step * i if step >= 1 else int(n * i / count))]


def _wv_grad(w, h, stops):
    g = cairo.LinearGradient(0, h / 2, w, h / 2)
    for i, (c, al) in enumerate(stops):
        g.add_color_stop_rgba(i / len(stops), c[0], c[1], c[2], al)
    return g


def _wv_poly(cr, pts, rounded):
    cr.move_to(*pts[0])
    for i, p in enumerate(pts):
        if not rounded:
            cr.line_to(*p); continue
        q = pts[i + 1] if i + 1 < len(pts) else p
        ex, ey = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        x0, y0 = cr.get_current_point()          # quadratic curve through p to the midpoint, written as a cubic
        cr.curve_to(x0 + (p[0] - x0) * 2 / 3, y0 + (p[1] - y0) * 2 / 3, ex + (p[0] - ex) * 2 / 3, ey + (p[1] - ey) * 2 / 3, ex, ey)
    cr.close_path()


def _wv_paint(cr, stroke, lw, fill=None, rounded=False):
    """Wave.js order: outline first, then the fill on top of its inner half."""
    cr.set_line_cap(cairo.LINE_CAP_ROUND if rounded else cairo.LINE_CAP_BUTT)
    cr.set_line_width(lw)
    if stroke is None:
        cr.set_source_rgb(0, 0, 0)
    else:
        cr.set_source(stroke)
    if fill is None:
        cr.stroke()
    else:
        cr.stroke_preserve(); cr.set_source(fill); cr.fill()


def _wv_start(cr, w, h, pal):
    c1, c2, bg = pal
    _rgba(cr, bg); cr.paint()
    s = min(w, h)
    return c1, c2, s, s / WV_REF, _wv_grad(w, h, [(c1, 1), (c2, 1)])


def wv_wave(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "mids"); count = 30
    fill = _wv_grad(w, h, [(c2, 0.4), (c1, 0.067)])
    xs = [math.floor(w / count) * l for l in range(count + 1)]
    for sign in (-1, 1):
        pts = [(0, h / 2)] + [(xs[l], h / 2 + sign * _wv_pick(d, count, l) * K) for l in range(count + 1)] + [(w, h / 2)]
        _wv_poly(cr, pts, True)
        _wv_paint(cr, line, s * 0.006, fill, True)


def wv_shine(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows"); count = 90; D = s * 0.34; cx, cy = w / 2, h / 2
    for i in range(count):
        v = _wv_pick(d, count, i) * K; th = math.radians(360 / count * i)
        co, si = math.cos(th), math.sin(th)
        cr.move_to(cx + D / 2 * co, cy + D / 2 * si); cr.line_to(cx + (D + v) / 2 * co, cy + (D + v) / 2 * si)
    _wv_paint(cr, line, s * 0.006, None, True)


def wv_flower(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows"); count = 36; D = s * 0.3; cx, cy = w / 2, h / 2; p = 360 / count
    for i in range(count):
        v = _wv_pick(d, count, i) * K
        t0, t1 = math.radians(p * i), math.radians(p * (i + 1)); R = (D + v) / 2
        cr.move_to(cx + D / 2 * math.cos(t0), cy + D / 2 * math.sin(t0)); cr.line_to(cx + R * math.cos(t0), cy + R * math.sin(t0))
        cr.line_to(cx + R * math.cos(t1), cy + R * math.sin(t1)); cr.line_to(cx + D / 2 * math.cos(t1), cy + D / 2 * math.sin(t1)); cr.close_path()
    _wv_paint(cr, line, s * 0.004, _wv_grad(w, h, [(c2, 0.33), (c1, 0.13)]))


def wv_glob(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows", True); count = 40; D = s * 0.28; cx, cy = w / 2, h / 2
    pts = []
    for i in range(count):
        R = (D + _wv_pick(d, count, i) * K) / 2; th = math.radians(360 / count * i)
        pts.append((cx + R * math.cos(th), cy + R * math.sin(th)))
    pts.append(pts[0])
    _wv_poly(cr, pts, True)
    cr.set_line_join(cairo.LINE_JOIN_ROUND)
    for i in (4, 3, 2, 1):       # the browser's soft glow, as a few wide faint outlines
        cr.set_source_rgba(c1[0], c1[1], c1[2], 0.07); cr.set_line_width(s * 0.01 + 22 * K * i * 0.55); cr.stroke_preserve()
    _wv_paint(cr, line, s * 0.01, _wv_grad(w, h, [(c2, 0.27), (c1, 0.13)]), True)


def wv_cubes(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "mids", True); count = 48; ch = s * 0.05; gap = s * 0.008
    b = max(2, math.floor((w - gap * count) / count)); rad = max(1.5, 3 * K * 1.4)
    for i in range(count):
        n = math.ceil(_wv_pick(d, count, i) * K / b); x = (gap + b) * i
        for j in range(n):
            catart.rrect(cr, x, h - j * (ch + gap), b, ch, rad)
            catart.rrect(cr, x, h / 2 - j * (ch + gap), b, ch, rad)
    _wv_paint(cr, None, 1, line)


def wv_lines(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "mids", True); count = 60
    for i in range(1, count + 1):
        x = w / count * i
        cr.move_to(x, h / 2); cr.line_to(x, h / 2 - _wv_pick(d, count, i) * K)
    _wv_paint(cr, line, s * 0.004, None, True)


def wv_circles(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows"); count = 9; D = s * 0.5
    for i in range(count):
        cr.new_sub_path(); cr.arc(w / 2, h / 2, (D + _wv_pick(d, count, i) * K) / 2, 0, TAU)
    _wv_paint(cr, line, s * 0.004)


def wv_turntable(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows"); count = 60; ch = s * 0.05; D = s * 0.22; gap = s * 0.004; cx, cy = w / 2, h / 2; p = 360 / count
    for i in range(count):
        v = _wv_pick(d, count, i) * K
        t0, t1 = math.radians(p * i + WV_REF * 0.004 / 4), math.radians(p * (i + 1))
        c0, s0, c1_, s1 = math.cos(t0), math.sin(t0), math.cos(t1), math.sin(t1)
        j = 0
        while j < v / ch:
            r0 = (D + ch * j + gap) / 2; r1 = (D + ch * (j + 1)) / 2
            cr.move_to(cx + r0 * c0, cy + r0 * s0); cr.line_to(cx + r1 * c0, cy + r1 * s0); cr.line_to(cx + r1 * c1_, cy + r1 * s1); cr.line_to(cx + r0 * c1_, cy + r0 * s1); cr.close_path()
            j += 1
    _wv_paint(cr, None, 1, line)


def wv_arcs(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "lows"); count = 8; D = s * 0.32; cy = h / 2
    def arcs(rng, right):
        for i in rng:
            v = _wv_pick(d, count, i); px = v * K
            if px < 0.5:
                continue
            half = math.radians(90 * v / 255); x = (w - D) / count * i + (D if right else 0)
            cr.new_sub_path()
            if right:
                cr.arc(x - px, cy, px, -half, half)
            else:
                cr.arc(x + px, cy, px, math.pi - half, math.pi + half)
        _wv_paint(cr, line, s * 0.01, None, True)
    arcs(range(0, count // 2 + 1), False)
    r = D * d[len(d) // 2] / 255 / 2
    if r > 0.5:
        cr.new_sub_path(); cr.arc(w / 2, cy, r, 0, TAU); cr.close_path()
        black = cairo.SolidPattern(0, 0, 0)
        _wv_paint(cr, line, s * 0.01, black, True)
    arcs(range(count // 2, count + 1), True)


def wv_square(cr, w, h, a, t, k, pal, dt):
    c1, c2, s, K, line = _wv_start(cr, w, h, pal)
    d = _wv_band(a, "mids"); count = 40; D = s / 3; n = count // 4; cx, cy = w / 2, h / 2; st = D / n
    step = len(d) // count
    for i in range(n):
        v = d[step * i] * K; x = cx - D / 2 + st * i; cr.move_to(x, cy - D / 2); cr.line_to(x, cy - D / 2 - v)
        v = d[step * 2 * i] * K; y = cy - D / 2 + st * i; cr.move_to(cx + D / 2, y); cr.line_to(cx + D / 2 + v, y)
        v = d[step * 3 * i] * K; x = cx - D / 2 + st * i; cr.move_to(x, cy + D / 2); cr.line_to(x, cy + D / 2 + v)
        v = d[min(len(d) - 1, step * 4 * i)] * K; y = cy - D / 2 + st * i; cr.move_to(cx - D / 2, y); cr.line_to(cx - D / 2 - v, y)
    _wv_paint(cr, line, s * 0.004, None, True)


SCENES = [
    ("warp", "Warp tunnel", warp, "Stars streak past, faster as the music gets louder."),
    ("nebula", "Spectrum nebula", nebula, "Glowing clouds with a mirrored spectrum through the middle."),
    ("planet", "Ringed planet", planet, "A planet whose rings ripple with the waveform."),
    ("chart", "Star chart", chart, "A star map whose stars light up by pitch."),
    ("bars", "Glowing bars", bars, "Classic spectrum bars with falling peaks and a reflection."),
    ("led", "LED meters", led, "Segmented meters, like a hi-fi rack."),
    ("radial", "Radial", radial, "The spectrum wrapped into a slowly turning sun."),
    ("graph", "Smooth graph", graph, "A flowing spectrum curve with the waveform underneath."),
    ("flower", "Petals", flower, "Petals that open with the music."),
    ("blob", "Soft blob", blob, "Soft rings that wobble with the spectrum."),
    ("rings", "Orbit arcs", rings, "Arcs that swing and thicken by pitch."),
    ("mew", "Mew", mew, "Mew listens along, ears flicking to the bass."),
    ("wv_wave", "Wave.js · Ripple lines", wv_wave, "Mirrored ripples through the middle. A Wave.js shape."),
    ("wv_shine", "Wave.js · Shine", wv_shine, "A ring of rays. A Wave.js shape."),
    ("wv_flower", "Wave.js · Flower", wv_flower, "A ring of square petals. A Wave.js shape."),
    ("wv_glob", "Wave.js · Glowing blob", wv_glob, "A glowing shape that wobbles. A Wave.js shape."),
    ("wv_cubes", "Wave.js · Pulse bars", wv_cubes, "Stacks of blocks from the floor and the middle. A Wave.js shape."),
    ("wv_lines", "Wave.js · Lines", wv_lines, "Thin lines rising from the middle. A Wave.js shape."),
    ("wv_circles", "Wave.js · Rings", wv_circles, "Nine rings that swell. A Wave.js shape."),
    ("wv_turntable", "Wave.js · Turntable", wv_turntable, "Blocks stacked around a disc. A Wave.js shape."),
    ("wv_arcs", "Wave.js · Arcs", wv_arcs, "Brackets opening to both sides of a center ring. A Wave.js shape."),
    ("wv_square", "Wave.js · Square", wv_square, "Lines growing out of a square. A Wave.js shape."),
]
SCENE_IDS = [s[0] for s in SCENES]
REST_AFTER = 2.0     # seconds without music before a visualizer slows down ...
REST_GAP = 0.5       # ... to one frame every this many seconds
SCENE_FN = {s[0]: s[2] for s in SCENES}
WAVE_SCENES = {"planet", "graph"}       # the scenes that draw the waveform itself


SETTLE = 0.25            # seconds a new size has to stay the same before the picture is made at it


WIDEST = 2.4            # the picture is never wider than this many times its height (screens sold as 21:9 are 2.37 to 2.4 times as wide as high)


def picture(width, height):
    """The size of the visualizer's picture in an area of this size: all of the area, unless that is narrower than a square
    or wider than WIDEST. Then the picture is the largest of those two shapes that fits, and the rest stays empty. The
    scenes are drawn for a screen's shape; in a tall strip or a long ribbon they are pulled out of it."""
    if width <= 0 or height <= 0:
        return width, height
    if width < height:
        return width, width
    if width > height * WIDEST:
        return int(height * WIDEST), height
    return width, height


class Shape(Gtk.LayoutManager):
    """Gives a widget's one child the picture's size (see picture), in the middle of the room there is."""
    __gtype_name__ = "MewVizShape"

    def do_get_request_mode(self, _w):
        return Gtk.SizeRequestMode.CONSTANT_SIZE

    def do_measure(self, w, orientation, _for_size):
        c = w.get_first_child()
        if c is None or not c.should_layout():
            return 0, 0, -1, -1
        low, nat = c.measure(orientation, -1)[:2]
        return low, nat, -1, -1

    def do_allocate(self, w, width, height, _baseline):
        c = w.get_first_child()
        if c is None or not c.should_layout():
            return
        pw, ph = picture(width, height)
        move = None
        if (pw, ph) != (width, height):
            move = Gsk.Transform.new().translate(Graphene.Point().init((width - pw) // 2, (height - ph) // 2))
        c.allocate(pw, ph, -1, move)


class Courtesy:
    """For what draws picture after picture. A window that takes longer to draw than the screen shows a picture draws without
    a pause, and GTK puts drawing first: the news that the next song plays, or that a cover is there, would wait for as long
    as the visualizer moves. So something is always sent to wait in line with them, and when it has waited for too long, one
    picture is left out. Where drawing is quick, that never happens."""
    _line, _line_since = 0, 0.0

    def join_line(self, now):
        """After a picture."""
        if not self._line:
            self._line, self._line_since = GLib.idle_add(self._served), now

    def line_waits(self, now):
        """Before a picture: is it time to let the others go first?"""
        return bool(self._line) and now - self._line_since > 0.08

    def _served(self):
        self._line = 0
        return False

    def leave_line(self):
        if self._line:
            GLib.source_remove(self._line); self._line = 0


class VizWidget(Gtk.Widget, Courtesy):
    __gtype_name__ = "MewViz"

    def __init__(self, app):
        super().__init__(hexpand=True, vexpand=True)
        self._sized, self._sized_at = None, 0.0        # a new size on its way, and since when it has stayed the same
        self.app = app
        self.an = Analyzer(app.core.player)
        self.surface = None
        self.tick = None
        self._rest = 0.0
        self._doze = 0               # the slow timer that takes over from the per-frame loop while nothing plays
        self.k = {}
        self.t0 = time.monotonic(); self.last = 0.0
        self.scene = app.core.settings.get("viz_scene") if app.core.settings.get("viz_scene") in SCENE_IDS else "warp"
        self._needs()
        self.ema = 0.0
        self.fullscreen = False
        self.caption = None      # (text, until)
        self._cap_fit = None
        self.frames = 0; self.cost = 0.0
        self.drawn = 0; self.asked = 0; self.ticks = 0
        self.set_overflow(Gtk.Overflow.HIDDEN)

    def do_measure(self, orientation, for_size):
        return (160, 480, -1, -1) if orientation == Gtk.Orientation.HORIZONTAL else (120, 300, -1, -1)

    def _needs(self):
        """Tell the analyzer, and while running the engine, what this scene uses, so nothing else is worked out."""
        self.an.want_bytes = self.scene.startswith("wv_")
        self.an.want_wave = self.scene in WAVE_SCENES
        if self.running:
            self.app.core.player.want_wave("viz", self.an.want_wave)

    def start(self):
        if not self.running:
            self.last = 0.0; self._rest = 0.0
            self.tick = self.add_tick_callback(self._on_tick)
            self.app.core.player.want_spectrum("viz", 60)
            self._needs()

    def stop(self):
        if self.running:
            if self.tick is not None:
                self.remove_tick_callback(self.tick); self.tick = None
            if self._doze:
                GLib.source_remove(self._doze); self._doze = 0
            self.leave_line()
            self.app.core.player.want_spectrum("viz", 0)
            self.app.core.player.want_wave("viz", False)

    def set_scene(self, sid):
        if sid in SCENE_IDS and sid != self.scene:
            self.scene = sid; self.k = {}
            self._needs()
            if self.surface is not None:
                cr = cairo.Context(self.surface); cr.set_source_rgb(*self.app.viz_palette()[2][:3]); cr.paint()

    def _fit_caption(self, cr, text, w, h):
        """(size of the letters, the words) for a line that fits into the picture: somewhat smaller if need be, and cut short if that is not enough."""
        key = (text, w, h)
        if self._cap_fit is None or self._cap_fit[0] != key:
            size, room = h * 0.04, w * 0.94
            wide = lambda t: (cr.set_font_size(size), cr.text_extents(t).x_advance)[1]
            size *= min(1.0, max(0.7, room / max(1.0, wide(text))))
            t = text
            while len(t) > 3 and wide(t if t == text else t + "…") > room:
                t = t[:-1].rstrip()
            self._cap_fit = (key, size, t if t == text else t + "…")
        return self._cap_fit[1:]

    def show_caption(self, text, seconds=6.0):
        self.caption = (text, time.monotonic() + seconds)

    def _ensure_surface(self):
        w, h = self.get_width(), self.get_height()
        if w < 8 or h < 8:
            return False
        q = self.app.gov.detail(int(self.app.core.settings.get("viz_quality") or 720))
        scale = self.get_scale_factor()
        sh = min(q, h * scale)
        sw = max(16, int(round(sh * w / h)))
        sh = max(16, int(sh))
        new = self.surface is None
        if not new and (self.surface.get_width(), self.surface.get_height()) != (sw, sh):
            # The window is being dragged larger or smaller: the picture there is gets stretched, and is only made anew once the size
            # has rested. Starting over at every step would be a blank picture and a new buffer many times a second.
            now = time.monotonic()
            if self._sized != (sw, sh):
                self._sized, self._sized_at = (sw, sh), now
            new = now - self._sized_at >= SETTLE
        if new:
            self.surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, sw, sh)
            c = cairo.Context(self.surface); c.set_source_rgb(*self.app.viz_palette()[2][:3]); c.paint()
            self.k = {}
        return True

    def _on_tick(self, _w, clock):
        now = time.monotonic()
        fps = self.app.gov.fps(int(self.app.core.settings.get("viz_fps") or 60))      # the governor may ask for fewer while the chip is full
        self.asked = fps; self.ticks += 1
        if self.app.core.player.state == "playing":
            self._rest = 0.0
        elif not self._rest:
            self._rest = now
        elif now - self._rest > REST_AFTER:
            # Nothing is playing: leave the per-frame loop and drift along from a plain timer, so neither the processor nor
            # the window's frame clock is kept busy by a picture nobody is feeding.
            self.tick = None
            self._doze = GLib.timeout_add(int(REST_GAP * 1000), self._on_doze)
            return False
        if self.line_waits(now) or (self.last and now - self.last < max(1.0 / fps - 0.002, self.ema * 1.5)):      # a slow scene must not starve the rest of the app
            return True
        self._frame(now)
        self.join_line(now)
        return True

    def _on_doze(self):
        if self.app.core.player.state == "playing":      # the music is back: full speed again
            self._doze = 0
            self._rest = 0.0; self.last = 0.0
            self.tick = self.add_tick_callback(self._on_tick)
            return False
        self._frame(time.monotonic())
        return True

    def wake(self):
        """Playback just started: do not wait for the slow timer to notice."""
        if self._doze and self.app.core.player.state == "playing":
            GLib.source_remove(self._doze)
            self._on_doze()

    @property
    def running(self):
        return self.tick is not None or bool(self._doze)

    def _frame(self, now):
        dt = min(0.1, now - self.last) if self.last else 1 / 60
        self.last = now
        if not self.get_mapped() or not self._ensure_surface():
            return
        t0 = time.perf_counter()
        a = self.an.update(dt)
        s = self.surface
        cr = cairo.Context(s)
        fn = SCENE_FN[self.scene]
        try:
            fn(cr, s.get_width(), s.get_height(), a, now - self.t0, self.k, self.app.viz_palette(), dt)
        except Exception as e:
            print("viz scene:", self.scene, e)
        if self.caption:
            text, until = self.caption
            left = until - now
            if left <= 0:
                self.caption = None
            else:
                cr.set_operator(cairo.OPERATOR_OVER)
                cr.select_font_face("Quicksand", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                size, text = self._fit_caption(cr, text, s.get_width(), s.get_height())
                cr.set_font_size(size)
                al = min(1.0, left / 0.8)
                cr.set_source_rgba(0, 0, 0, 0.55 * al); cr.move_to(s.get_width() * 0.03 + 2, s.get_height() * 0.94 + 2); cr.show_text(text)
                cr.set_source_rgba(1, 1, 1, 0.95 * al); cr.move_to(s.get_width() * 0.03, s.get_height() * 0.94); cr.show_text(text)
        s.flush()
        dt_ = time.perf_counter() - t0
        self.cost += dt_; self.frames += 1; self.drawn += 1; self.ema += (dt_ - self.ema) * 0.2
        self.queue_draw()

    def do_snapshot(self, snap):
        w, h = self.get_width(), self.get_height()
        s = self.surface
        if s is None or w <= 0 or h <= 0:
            return
        tex = Gdk.MemoryTexture.new(s.get_width(), s.get_height(), Gdk.MemoryFormat.B8G8R8A8_PREMULTIPLIED, GLib.Bytes.new(bytes(s.get_data())), s.get_stride())
        rect = Graphene.Rect().init(0, 0, w, h)
        if not self.fullscreen:
            rr = Gsk.RoundedRect(); rr.init_from_rect(rect, 22); snap.push_rounded_clip(rr)
        snap.append_scaled_texture(tex, Gsk.ScalingFilter.LINEAR, rect)
        if not self.fullscreen:
            snap.pop()
