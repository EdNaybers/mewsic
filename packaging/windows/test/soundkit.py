"""Sound files made to order for the tests, and what a gain plan does to their samples. Plain Python and nothing else (the
files are WAV, tags included), so it runs on the Python inside Mewsic for Windows as it does on Linux."""
import array, bisect, math, os, struct, wave

_bases = {}


def wav(path, dur, loud=3.0, bursts=(), rate=44100, ch=1, quiet=-38.0, loud_db=-8.0, burst_ch=None):
    """A WAV file of dur seconds: `loud` seconds of a tone at loud_db dBFS, then a quiet tone to the end, with bursts
    [(start, end, dBFS)] laid over it (burst_ch: only in that channel). Returns its exact length in seconds."""
    n = int(round(dur * rate))
    two_pi = 2 * math.pi
    a_l, a_q = 10 ** (loud_db / 20), 10 ** (quiet / 20)
    k_l, k_q, k_b = two_pi * 997.0 / rate, two_pi * 440.0 / rate, two_pi * 1499.0 / rate
    nl = int(round(min(loud, dur) * rate))
    key = (n, nl, rate, quiet, loud_db)
    if key not in _bases:
        if len(_bases) > 8:
            _bases.clear()
        base = array.array("h", [int(round(32767 * a_l * math.sin(k_l * i))) for i in range(nl)])
        base.extend(int(round(32767 * a_q * math.sin(k_q * i))) for i in range(nl, n))
        _bases[key] = base
    chans = [array.array("h", _bases[key]) for _ in range(ch)]
    for s, e, db in bursts:
        a = 10 ** (db / 20)
        i0, i1 = max(0, int(round(s * rate))), min(n, int(round(e * rate)))
        for c in range(ch):
            if burst_ch is None or c == burst_ch:
                col = chans[c]
                for i in range(i0, i1):
                    col[i] = max(-32768, min(32767, int(round(32767 * a * math.sin(k_b * i)))))
    inter = array.array("h", bytes(2 * n * ch))
    for c in range(ch):
        inter[c::ch] = chans[c]
    with wave.open(path, "wb") as w:
        w.setnchannels(ch); w.setsampwidth(2); w.setframerate(rate); w.writeframes(inter.tobytes())
    return n / rate


def samples(path):
    with wave.open(path, "rb") as w:
        ch, rate, n = w.getnchannels(), w.getframerate(), w.getnframes()
        a = array.array("h"); a.frombytes(w.readframes(n))
    return a, ch, rate


def curve_of(plan):
    """[(seconds, linear gain)] as the player lays it out: straight lines between the points, flat before the first and after the last."""
    base = 10 ** ((plan.get("gain_db") or 0.0) / 20)
    lift = plan.get("lift")
    return [(0.0, base)] if not lift else [(t, base * 10 ** (db / 20)) for t, db in lift]


def gain_at(pts, t):
    if t <= pts[0][0]:
        return pts[0][1]
    if t >= pts[-1][0]:
        return pts[-1][1]
    i = bisect.bisect_right([p[0] for p in pts], t) - 1
    (t0, g0), (t1, g1) = pts[i], pts[min(i + 1, len(pts) - 1)]
    return g0 + (g1 - g0) * ((t - t0) / (t1 - t0) if t1 > t0 else 1.0)


def peak_after(path, plan, step=0.005):
    """The highest sample (dBFS) of the file played through the plan's gain curve, and when it comes (seconds). Looked at in
    stretches of `step` seconds; a stretch that could hold the highest is gone through sample by sample, so the answer is exact."""
    a, ch, rate = samples(path)
    pts = curve_of(plan)
    times = [p[0] for p in pts]
    n = len(a) // ch
    blk = max(1, int(step * rate))
    cand = []
    for i0 in range(0, n, blk):
        i1 = min(n, i0 + blk)
        seg = a[i0 * ch:i1 * ch]
        top = max(max(seg), -min(seg))
        t0, t1 = i0 / rate, (i1 - 1) / rate
        g = max(gain_at(pts, t0), gain_at(pts, t1), *[pts[j][1] for j in range(bisect.bisect_left(times, t0), bisect.bisect_right(times, t1))])
        cand.append((top * g, i0, i1))
    best, when = 0.0, 0.0
    for bound, i0, i1 in sorted(cand, reverse=True):
        if bound <= best:
            break
        for i in range(i0, i1):
            g = gain_at(pts, i / rate)
            for c in range(ch):
                v = abs(a[i * ch + c]) * g
                if v > best:
                    best, when = v, i / rate
    return (20 * math.log10(best / 32768.0) if best > 0 else -120.0), when


def lift_at(plan, t):
    """The lift in dB the plan applies at t seconds."""
    lift = plan.get("lift")
    if not lift:
        return 0.0
    return 20 * math.log10(gain_at([(x, 10 ** (db / 20)) for x, db in lift], t))


def tag(path, **tags):
    """Writes tags into a WAV file made here (an INFO list at its end): title, artist, album, track, year, genre."""
    ids = {"title": b"INAM", "artist": b"IART", "album": b"IPRD", "track": b"ITRK", "year": b"ICRD", "genre": b"IGNR"}
    body = b"INFO"
    for k, v in tags.items():
        if v in ("", None, 0):
            continue
        d = str(v).encode("utf-8") + b"\x00"
        d += b"\x00" * (len(d) % 2)
        body += ids[k] + struct.pack("<I", len(d)) + d
    with open(path, "r+b") as f:
        f.seek(0, 2)
        f.write(b"LIST" + struct.pack("<I", len(body)) + body)
        size = f.tell() - 8
        f.seek(4); f.write(struct.pack("<I", size))
    return path


def tone(path, seconds=5.0, freq=440, level=-14.0, rate=22050, **tags):
    """A WAV file with tags: a plain tone at `level` dBFS."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    n = int(round(seconds * rate))
    k, a = 2 * math.pi * freq / rate, 32767 * 10 ** (level / 20)
    data = array.array("h", [int(round(a * math.sin(k * i))) for i in range(n)])
    fade = min(n // 2, int(0.02 * rate))
    for i in range(fade):                       # no click at either end
        data[i] = data[i] * i // fade; data[n - 1 - i] = data[n - 1 - i] * i // fade
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(data.tobytes())
    return tag(path, **tags) if tags else path


def album(root, artist, name, n, seconds=5.0, year=2001, base=300):
    """n tracks of an album in root/artist/name. Returns their paths in track order."""
    return [tone(os.path.join(root, artist, name, f"{i:02} Song {i}.wav"), seconds, base + 40 * i, title=f"{name} {i}", artist=artist, album=name, track=i, year=year, genre="Rock")
            for i in range(1, n + 1)]
