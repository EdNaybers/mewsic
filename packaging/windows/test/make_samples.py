#!/usr/bin/env python3
"""Makes the small music collection that the Windows tests play: a few seconds of plain tones in every kind of file Mewsic
reads, with tags and covers, in folders whose names have letters from several alphabets.

    python3 make_samples.py <folder>

Needs ffmpeg (any ordinary build), and the program "mac" for the one Monkey's Audio file (left out without it).
Writes <folder>/Music/..., <folder>/Playlists/... and <folder>/expected.json, which says what the tests should find.
Nothing here is anybody's music: every sound is a sine tone made on the spot."""
import json, os, shutil, struct, subprocess, sys

OUT = os.path.abspath(sys.argv[1])
MUSIC = os.path.join(OUT, "Music")
expected = {"tracks": [], "albums": 0, "skipped": []}


def ff(*args):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("ffmpeg " + " ".join(args) + "\n" + r.stderr[-2000:])


def tone(path, hz, seconds, rate=44100, db=-14.0, bits=16, extra=()):
    """A stereo sine tone with a short fade at both ends, as a WAV file."""
    vol = 8 * 10 ** (db / 20)               # ffmpeg's sine source is at one eighth of full scale; after this its peak is at `db`
    ff("-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate={rate}:duration={seconds}", "-af",
       f"volume={vol:.5f},afade=t=in:d=0.02,afade=t=out:st={seconds - 0.05}:d=0.05,pan=stereo|c0=c0|c1=c0", "-c:a", "pcm_s24le" if bits == 24 else "pcm_s16le", *extra, path)


def cover(path, color, size=600):
    ff("-f", "lavfi", "-i", f"gradients=s={size}x{size}:c0={color}:c1=black:x0=0:y0=0:x1={size}:y1={size}", "-frames:v", "1", "-q:v", "3", path)


def tagargs(t):
    a = []
    for k, v in (("title", t["title"]), ("artist", t["artist"]), ("album", t["album"]), ("album_artist", t.get("albumartist") or t["artist"]),
                 ("track", str(t["trackno"])), ("date", str(t.get("year") or "")), ("genre", t.get("genre") or "")):
        if v:
            a += ["-metadata", f"{k}={v}"]
    return a


def apev2(path, t):
    """Monkey's Audio files carry their tags at the end, in a simple form (APEv2). Written here by hand."""
    items = b""
    fields = {"Title": t["title"], "Artist": t["artist"], "Album": t["album"], "Track": str(t["trackno"]), "Year": str(t.get("year") or ""), "Genre": t.get("genre") or ""}
    n = 0
    for k, v in fields.items():
        if v:
            val = v.encode("utf-8"); items += struct.pack("<II", len(val), 0) + k.encode("ascii") + b"\0" + val; n += 1
    size = len(items) + 32
    head = b"APETAGEX" + struct.pack("<IIII", 2000, size, n, 0xA0000000) + b"\0" * 8
    foot = b"APETAGEX" + struct.pack("<IIII", 2000, size, n, 0x80000000) + b"\0" * 8
    with open(path, "ab") as f:
        f.write(head + items + foot)


def id3v23(t):
    def frame(fid, text):
        data = b"\x01" + text.encode("utf-16")
        return fid.encode() + struct.pack(">I", len(data)) + b"\0\0" + data
    body = frame("TIT2", t["title"]) + frame("TPE1", t["artist"]) + frame("TALB", t["album"]) + frame("TRCK", str(t["trackno"]))
    n = len(body)
    return b"ID3\x03\x00\x00" + bytes([(n >> 21) & 127, (n >> 14) & 127, (n >> 7) & 127, n & 127]) + body


def dsf(path, t, seconds=4):
    """A DSD file (Sony's DSF form) of silence, written by hand: no free program makes them."""
    rate, block = 2822400, 4096
    per_ch = -(-(rate * seconds // 8) // block) * block
    data = bytes([0x69]) * (per_ch * 2)                    # the bit pattern of DSD silence
    tag = id3v23(t)
    fmt = b"fmt " + struct.pack("<QIIIIIIQII", 52, 1, 0, 2, 2, rate, 1, rate * seconds, block, 0)
    dat = b"data" + struct.pack("<Q", 12 + len(data)) + data
    total = 28 + len(fmt) + len(dat)
    with open(path, "wb") as f:
        f.write(b"DSD " + struct.pack("<QQQ", 28, total + len(tag), total) + fmt + dat + tag)


def add(folder, name, t, make, **kw):
    path = os.path.join(MUSIC, folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        make(path)
    except Exception as e:
        expected["skipped"].append({"file": name, "why": str(e)[:300]})
        print("left out:", name, str(e)[:200])
        return
    expected["tracks"].append({"rel": os.path.join(folder, name).replace(os.sep, "/"), **t, **kw})


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(MUSIC)
    tmp = os.path.join(OUT, "_tmp"); os.makedirs(tmp)
    wav = lambda n: os.path.join(tmp, f"{n}.wav")
    cov = os.path.join(tmp, "cover.jpg")

    # 1. an ordinary FLAC album with covers inside the files and beside them
    A = dict(artist="Ada Quill", album="Harbor Lights", year=2019, genre="Folk")
    d = "Ada Quill/Harbor Lights (2019)"
    cover(cov, "0x2a6f97")
    for i, (title, hz, db) in enumerate((("Low Tide", 220, -12), ("Salt and Rope", 277, -20), ("The Lamp Room", 330, -8)), 1):
        tone(wav("a"), hz, 8, db=db)
        t = dict(A, title=title, trackno=i, seconds=8, hz=hz, db=db)
        add(d, f"{i:02d} {title}.flac", t, lambda p, t=t: ff("-i", wav("a"), "-i", cov, "-map", "0:a", "-map", "1:v", "-c:a", "flac", "-c:v", "copy", "-disposition:v", "attached_pic", *tagargs(t), p),
            kind="flac", cover=True, rate=44100)
    shutil.copy(cov, os.path.join(MUSIC, d, "cover.jpg"))

    # 2. MP3s in a folder with accents, a dash and a check mark in its name
    B = dict(artist="Björk Ünïcode Ensemble", album="Ça va – Ünïcode ✓", year=2021, genre="Electronic")
    d = "Björk Ünïcode Ensemble/Ça va – Ünïcode ✓"
    cover(cov, "0x8f3f71")
    for i, (title, hz) in enumerate((("Déjà vu", 392), ("Smörgåsbord", 440)), 1):
        tone(wav("b"), hz, 7)
        t = dict(B, title=title, trackno=i, seconds=7, hz=hz, db=-14)
        add(d, f"{i:02d} {title}.mp3", t, lambda p, t=t: ff("-i", wav("b"), "-i", cov, "-map", "0:a", "-map", "1:v", "-c:a", "libmp3lame", "-b:a", "192k", "-c:v", "copy", "-id3v2_version", "3",
                                                             "-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)", "-disposition:v", "attached_pic", *tagargs(t), p),
            kind="mp3", cover=True, rate=44100)

    # 3. one of every other kind
    Z = dict(artist="The Format Zoo", album="Every Kind", year=2022, genre="Test Tones")
    d = "The Format Zoo/Every Kind (2022)"
    cover(cov, "0x4f8f3f")
    kinds = [("ogg", "Vorbis", ["-c:a", "libvorbis", "-q:a", "5"]), ("opus", "Opus", ["-c:a", "libopus", "-b:a", "128k"]), ("m4a", "AAC", ["-c:a", "aac", "-b:a", "192k"]),
             ("m4a", "ALAC", ["-c:a", "alac"]), ("wav", "WAV", ["-c:a", "pcm_s16le"]), ("aiff", "AIFF", ["-c:a", "pcm_s16be", "-write_id3v2", "1"]), ("wv", "WavPack", ["-c:a", "wavpack"]),
             ("wma", "WMA", ["-c:a", "wmav2", "-b:a", "192k"]), ("mka", "Matroska", ["-c:a", "flac"]), ("aac", "bare AAC", ["-c:a", "aac", "-b:a", "192k", "-f", "adts"])]
    n = 0
    for ext, name, enc in kinds:
        n += 1
        hz = 300 + 40 * n
        tone(wav("z"), hz, 6)
        t = dict(Z, title=f"{name} tone", trackno=n, seconds=6, hz=hz, db=-14)
        tagless = ext in ("aac",)                      # a bare AAC stream has no place for tags: Mewsic goes by the file name
        add(d, f"{n:02d} {name} tone.{ext}", t, lambda p, t=t, enc=enc: ff("-i", wav("z"), *enc, *([] if tagless else tagargs(t)), p), kind=name, cover=False, rate=44100, tagless=tagless)
    n += 1
    tone(wav("z"), 300 + 40 * n, 6)
    t = dict(Z, title="Monkey's Audio tone", trackno=n, seconds=6, hz=300 + 40 * n, db=-14)

    def ape(p):
        if not shutil.which("mac"):
            raise RuntimeError("the program mac (Monkey's Audio) is not installed")
        plain = os.path.join(tmp, "z.ape")           # a plain name beside the WAV file: the encoder may be running inside a container
        r = subprocess.run(["mac", wav("z"), plain, "-c2000"], capture_output=True, text=True)
        if r.returncode or not os.path.exists(plain):
            raise RuntimeError("mac: " + (r.stdout + r.stderr)[-300:])
        shutil.move(plain, p)
        apev2(p, t)
    add(d, f"{n:02d} Monkey's Audio tone.ape", t, ape, kind="APE", cover=False, rate=44100)
    n += 1
    t = dict(Z, title="DSD silence", trackno=n, seconds=4, hz=0, db=-99)
    add(d, f"{n:02d} DSD silence.dsf", t, lambda p: dsf(p, t), kind="DSF", cover=False, rate=2822400, silent=True)
    shutil.copy(cov, os.path.join(MUSIC, d, "folder.jpg"))

    # 4. other sample rates and 24 bits
    H = dict(artist="Hi-Res Trio", album="Ninety-Six", year=2023, genre="Jazz")
    d = "Hi-Res Trio/Ninety-Six"
    for i, (rate, bits) in enumerate(((96000, 24), (48000, 24), (88200, 16)), 1):
        tone(wav("h"), 500 + 50 * i, 6, rate=rate, bits=bits)
        t = dict(H, title=f"{rate // 1000} kHz, {bits} bit", trackno=i, seconds=6, hz=500 + 50 * i, db=-14)
        add(d, f"{i:02d} {rate}.flac", t, lambda p, t=t: ff("-i", wav("h"), "-c:a", "flac", *tagargs(t), p), kind="flac", cover=False, rate=rate, bits=bits)

    # 5. three parts of one rising tone, to be played without a gap
    G = dict(artist="Gapless Works", album="One Long Rise", year=2020, genre="Classical")
    d = "Gapless Works/One Long Rise"
    ff("-f", "lavfi", "-i", "aevalsrc=0.2*sin(2*PI*(200*t+10*t*t)):s=44100:d=15", "-af", "pan=stereo|c0=c0|c1=c0", "-c:a", "pcm_s16le", wav("g"))
    for i in range(3):
        t = dict(G, title=f"Rise, part {i + 1}", trackno=i + 1, seconds=5, hz=0, db=-14)
        add(d, f"{i + 1:02d} Rise part {i + 1}.flac", t, lambda p, i=i, t=t: ff("-ss", str(i * 5), "-t", "5", "-i", wav("g"), "-c:a", "flac", *tagargs(t), p), kind="flac", cover=False, rate=44100)

    # 6. names in Japanese
    J = dict(artist="日本語アーティスト", album="アルバム", year=2018, genre="J-Pop")
    d = "日本語アーティスト/アルバム"
    tone(wav("j"), 660, 6)
    t = dict(J, title="曲のタイトル", trackno=1, seconds=6, hz=660, db=-14)
    add(d, "01 曲.flac", t, lambda p: ff("-i", wav("j"), "-c:a", "flac", *tagargs(t), p), kind="flac", cover=False, rate=44100)

    # playlists, written the way Windows programs write them and the way Linux ones do
    pl = os.path.join(OUT, "Playlists"); os.makedirs(pl)
    first = [x["rel"] for x in expected["tracks"] if x["kind"] in ("flac", "mp3")][:5]
    with open(os.path.join(pl, "mix.m3u8"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("#EXTM3U\n")
        for i, rel in enumerate(first):
            f.write(f"#EXTINF:-1,{os.path.basename(rel)}\n")
            f.write(("..\\Music\\" + rel.replace("/", "\\") if i % 2 == 0 else "../Music/" + rel) + "\n")
        f.write("..\\Music\\nowhere\\missing.flac\n")
    expected["playlist"] = {"file": "Playlists/mix.m3u8", "found": first, "lost": 1}
    expected["albums"] = len({(x["artist"], x["album"]) for x in expected["tracks"]})
    shutil.rmtree(tmp)
    json.dump(expected, open(os.path.join(OUT, "expected.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _d, fs in os.walk(OUT) for f in fs)
    print(f"{len(expected['tracks'])} tracks in {expected['albums']} albums, {size / 1e6:.1f} MB; left out: {[s['file'] for s in expected['skipped']]}")


main()
