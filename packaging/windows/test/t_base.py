"""The parts of Mewsic that need no window: its paths, reading tags and covers, measuring loudness, the library check,
backups, the cover helper, https, and the preset pack. On Windows this is the first proof that the Python, the libraries
and the helper programs inside Mewsic's folder work together."""
import os, sys, json, time, threading, subprocess, shutil
import wintest as W
from wintest import ok, group, attempt

group("where things are")
from mew import config, plat
print("Python", sys.version.split()[0], "| platform", sys.platform, "| os.sep", repr(os.sep), "| utf8 mode", sys.flags.utf8_mode, "| exe", sys.executable)
print("ROOT", config.ROOT, "| DATA", config.DATA, "| CACHE", config.CACHE, "| BACKUPS", config.BACKUPS, "| portable", config.PORTABLE)
ok(os.path.isfile(os.path.join(config.ROOT, "mewsic.py")) and os.path.isdir(os.path.join(config.ROOT, "art")), "Mewsic finds its own files")
if W.WIN:
    ok(os.sep == "\\", "paths are written the Windows way", repr(os.sep))
    ok(sys.flags.utf8_mode == 1, "text is UTF-8 everywhere (Python's UTF-8 mode)")
    ok(bool(plat.EXE) and os.path.isfile(plat.EXE) and os.path.isdir(plat.BIN), "the launcher said where it is", f"{plat.EXE} {plat.BIN}")
    ok(not any(k.upper() == "MSYSTEM" for k in os.environ), "no trace of the build environment in the settings handed down")
    ok(subprocess.Popen(["cmd", "/c", "exit 0"]).wait() == 0, "starting another program works")
    import inspect
    ok("CREATE_NO_WINDOW" in inspect.getsource(plat), "helper programs are started without a console window")

group("small things that differ between Linux and Windows")
ok(plat.inside(os.path.join(W.SAMPLES, "Music", "x"), os.path.join(W.SAMPLES, "Music")) and not plat.inside(W.SAMPLES + "2", W.SAMPLES), "inside(): a folder and what is in it")
if W.WIN:
    ok(plat.inside(r"C:\Music\A\b.flac", "c:/music/a") and plat.inside("C:\\Music", "C:\\Music\\"), "inside(): capital letters and both kinds of slashes")
t = time.localtime(1767337500)       # some afternoon in January 2026
s = attempt("date formats", plat.strftime, "%a %b %-d, %-I:%M %p", t)
ok(bool(s) and "%" not in s and " 0" not in s, "dates without leading zeros", s)
d = W.fresh("replace")
a, b = os.path.join(d, "a.txt"), os.path.join(d, "b.txt")
open(a, "w").write("new"); open(b, "w").write("old")
held = open(b, "rb")
threading.Timer(0.25, held.close).start()
t0 = time.time()
attempt("replacing a file that is being read", plat.replace, a, b)
ok(open(b).read() == "new", "a file is replaced even while something reads it", f"{time.time() - t0:.2f} s")
ok(plat.alive(os.getpid()), "alive(): this process")
p = subprocess.Popen([sys.executable, "-c", "pass"] if not plat.EXE else ["cmd", "/c", "exit 0"]); p.wait()
ok(not plat.alive(p.pid) or not W.WIN, "alive(): a process that has ended")
from mew import opened, plfiles
if W.WIN:
    ok(opened.local_path("file:///C:/Music/a%20b.flac") == r"C:\Music\a b.flac", "file:///C:/... becomes a Windows path", str(opened.local_path("file:///C:/Music/a%20b.flac")))
    ok(opened.local_path("file://server/share/x.flac") == r"\\server\share\x.flac", "file://server/share becomes a network path", str(opened.local_path("file://server/share/x.flac")))
    ok(plfiles.full_path({"path": r"D:\Tunes\x.mp3"}, r"C:\lists") == r"D:\Tunes\x.mp3", "a playlist line with a drive letter", str(plfiles.full_path({"path": r"D:\Tunes\x.mp3"}, r"C:\lists")))
ok(opened.local_path("https://example.org/x.mp3") is None, "an internet address is not a file")

group("tags and covers of every kind of file")
from mew import tags
E = W.expected()
for x in E["tracks"]:
    p = W.music(x["rel"])
    if not ok(os.path.isfile(p), f"{x['kind']}: the file is there", p):
        continue
    t = tags.read_tags(p)
    want_title = os.path.splitext(os.path.basename(p))[0] if x.get("tagless") else x["title"]
    got = (t.get("title"), t.get("artist"), t.get("album"), t.get("trackno"))
    if x.get("tagless"):
        ok(bool(t.get("title")) and abs((t.get("duration") or 0) - x["seconds"]) < 0.6, f"{x['kind']}: no tags, so the name stands in, and the length is read", f"{t.get('title')!r} {t.get('duration')}")
    else:
        ok(got == (x["title"], x["artist"], x["album"], x["trackno"]), f"{x['kind']}: title, artist, album, number", f"{got}")
        ok(abs((t.get("duration") or 0) - x["seconds"]) < 0.6, f"{x['kind']}: length {x['seconds']} s", f"{t.get('duration')}")
    if x.get("cover"):
        art = tags.read_art(p)
        ok(bool(art) and len(art) > 2000 and art[:2] in (b"\xff\xd8", b"\x89P"), f"{x['kind']}: the cover inside the file", f"{len(art) if art else 0} bytes")
    if x.get("rate") and x["kind"] == "flac":
        ok(t.get("samplerate") == x["rate"] and (not x.get("bits") or t.get("bits") == x["bits"]), f"flac {x['rate']} Hz: sample rate and bits", f"{t.get('samplerate')} {t.get('bits')}")

group("measuring loudness (ffmpeg)")
from mew import loudness
print("ffmpeg:", loudness.FFMPEG)
ok(bool(loudness.FFMPEG), "ffmpeg is found")
quiet = next(x for x in E["tracks"] if x.get("db") == -20); loud = next(x for x in E["tracks"] if x.get("db") == -8)
mq = attempt("measuring", loudness.measure, W.music(quiet["rel"]), None, False); ml = attempt("measuring", loudness.measure, W.music(loud["rel"]), None, True)
ok(bool(mq) and bool(ml) and 10.5 < ml["lufs"] - mq["lufs"] < 13.5, "a tone 12 dB louder measures 12 dB louder", f"{mq and mq.get('lufs')} {ml and ml.get('lufs')}")
ok(bool(ml) and -9.5 < ml.get("peak", -99) < -6.5 and -10.5 < ml["lufs"] < -7.0, "its peak and loudness are where they were put (-8)", f"peak {ml and ml.get('peak')}, {ml and ml.get('lufs')} LUFS")
for kind in ("mp3", "AAC", "WMA", "WavPack", "Matroska", "Opus", "APE", "ALAC"):
    x = next((x for x in E["tracks"] if x["kind"] == kind), None)
    if x:
        m = attempt(f"measuring {kind}", loudness.measure, W.music(x["rel"]), None, False)
        ok(bool(m) and -16.5 < m["lufs"] < -13.0, f"{kind}: loudness measured (about -14.7)", f"{m and m.get('lufs')}")

group("the library check")
from mew import db as D, scanner as S
data = W.fresh("data")
db = D.Database(os.path.join(data, "library.db"))
sc = S.Scanner(db)
def scan():
    out, ev = {}, threading.Event()
    sc.start([os.path.join(W.SAMPLES, "Music")], done=lambda s: (out.update(s), ev.set()))
    ev.wait(120); sc.thread.join(10)
    return out
s = attempt("first check", scan) or {}
n, na = db.val("SELECT COUNT(*) FROM tracks"), db.val("SELECT COUNT(*) FROM albums")
ok(n == len(E["tracks"]) and na in (E["albums"], E["albums"] + 1), f"{len(E['tracks'])} tracks found, in {E['albums']} albums (and one more for the file without tags)", f"{n} {na} {dict((k, v) for k, v in s.items() if k in ('added', 'seconds', 'unread', 'odd'))}")
rows = {r["path"]: r for r in db.q("SELECT path, title, artist, album FROM tracks")}
jp = next(x for x in E["tracks"] if x["artist"].startswith("日本"))
r = rows.get(W.music(jp["rel"]))
ok(bool(r) and r["title"] == jp["title"] and r["artist"] == jp["artist"], "Japanese names come through whole", f"{r and dict(r)}")
ac = next(x for x in E["tracks"] if "Smörgåsbord" in x["title"])
ok(W.music(ac["rel"]) in rows, "a path with accents, a dash and a check mark", W.music(ac["rel"]))
s2 = attempt("second check", scan) or {}
ok(bool(s2.get("unchanged")), "a second check finds nothing changed", str({k: s2.get(k) for k in ("unchanged", "seconds", "total")}))

group("playlist files")
m = attempt("reading the playlist", plfiles.match, db, os.path.join(W.SAMPLES, *E["playlist"]["file"].split("/")))
if m:
    found = [f for f in m["found"] if f is not None]
    ok(len(found) == len(E["playlist"]["found"]) and len(m["found"]) - len(found) == E["playlist"]["lost"], "lines written the Windows way and the Linux way both find their songs", f"{len(found)} found, {len(m['found']) - len(found)} lost")
    ok(all(isinstance(f, int) for f in found), "and they are the library's own entries", str(found)[:120])

group("backup and restore")
from mew import backup
bdir = W.fresh("backups")
open(os.path.join(data, "settings.json"), "w").write(json.dumps({"theme": "birch"}))
info = attempt("making a backup", backup.make, data_dir=data, d=bdir) if "data_dir" in backup.make.__code__.co_varnames else attempt("making a backup", backup.make, data, bdir)
print("backup:", info and {k: info.get(k) for k in ("name", "size", "seconds")})
ok(bool(info) and os.path.isfile(info.get("path", "")) and ":" not in os.path.basename(info["path"]), "a backup file is written, with a name Windows allows", str(info and info.get("name")))

group("the cover helper")
from mew import coverd
script = os.path.abspath(coverd.__file__)
cmd = plat.helper_command(script)
print("helper command:", cmd)
out1 = os.path.join(W.fresh("covers"), "small.jpg"); out2 = out1.replace("small.jpg", "big.png")
src = W.music(E["tracks"][0]["rel"])
try:
    hp = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    hello = json.loads(hp.stdout.readline())
    ok(hello.get("hello") is True, "the helper starts and answers", str(hello))
    ok(bool(hello.get("pil")), "it has Pillow, for sharp small covers")
    print("job kinds in coverd:", [n for n in dir(coverd) if not n.startswith("_")][:30])
    hp.stdin.write(json.dumps({"id": 1, "kind": "embedded", "path": src, "outs": [{"path": out1, "px": 200}, {"path": out2, "px": 400, "fmt": "png"}], "q": 92}) + "\n"); hp.stdin.flush()
    ans = json.loads(hp.stdout.readline())
    ok(ans.get("ok") and os.path.getsize(out1) > 1000 and open(out1, "rb").read(2) == b"\xff\xd8" and open(out2, "rb").read(4) == b"\x89PNG", "it makes a small JPEG and a larger PNG from a cover inside a file", str(ans))
    hp.stdin.close()
    ok(hp.wait(10) == 0, "and ends when Mewsic lets go of it")
except Exception as e:
    import traceback; traceback.print_exc()
    ok(False, "the cover helper", f"{type(e).__name__}: {e}")

group("the preset pack")
from mew import milkdrop as MD
print("engine library:", os.path.join(MD.LIBDIR, MD.LIB), os.path.isfile(os.path.join(MD.LIBDIR, MD.LIB)), "| pack file:", MD.PACK, os.path.isfile(MD.PACK), "| folder:", os.path.isdir(MD.PRESET_ROOT))
ok(MD.available(), "the MilkDrop engine and presets are there")
names = None
if MD.pack() is not None:
    names = MD.pack().namelist()
    ok(len(names) > 8000, "the presets are one file with thousands inside", str(len(names)))
    odd = [n for n in names if not n.isascii()]
    longest = max(names, key=len)
    ok(len(MD.preset_text(longest)) > 100 and all(len(MD.preset_text(n)) > 20 for n in odd), "the longest name and the names with unusual letters can be read", f"{len(longest)} characters; {len(odd)} unusual")
elif W.WIN:
    ok(False, "on Windows the presets should be one file")

group("https")
from mew import online
ctx = attempt("trust", online._context)
if W.WIN:
    import ssl
    ok(ctx is not None, "Mewsic knows whom to trust")
    if ctx is not None:
        st = ctx.cert_store_stats()
        ok(st.get("x509_ca", 0) > 50, "with a list of certificate authorities", str(st))
        print("Windows' own store readable:", hasattr(ssl, "enum_certificates"), "| bundled list:", os.path.isfile(os.path.join(plat.HOME, "etc", "ssl", "cert.pem")))
    import urllib.error

    def asked(fetch=online.http):
        """What came back from a real server. The address is GitHub's, which lets one address ask only so often in an
        hour, and the test machines share theirs with many others: now and then the answer is a refusal ("403: rate
        limit exceeded"). A refusal is an answer all the same, and it came over a connection whose certificate was
        checked, which is the whole point here. Anything that is not an answer (no connection, a certificate that is
        not trusted, a timeout) is still an error and fails."""
        try:
            return "answered", fetch("https://api.github.com/zen", 20)
        except urllib.error.HTTPError as e:
            return "refused", f"HTTP {e.code} {e.reason}"

    how, body = attempt("a real https request", asked) or ("", None)
    ok(how == "refused" or (how == "answered" and bool(body) and len(body) > 5), "a real https request is answered and verified", f"{how} {body!r}"[:100])
    print("https:", how, repr(body)[:100])

W.done()
