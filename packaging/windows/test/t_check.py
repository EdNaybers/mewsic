"""Mewsic.exe --check started by a program that has no terminal (an installer, a scheduled task): it must still check, and
its exit code must say what it found. Tried on the installed Mewsic and on a copy of it with a needed part taken out.
Windows only."""
import json, os, shutil, subprocess, sys
import wintest as W
from wintest import ok, group

if not W.WIN:
    print("NOTE this test is about a window program without a terminal on Windows; nothing to try here")
    W.done()
ROOT = os.environ.get("MEWSIC_HOME") or os.path.dirname(W.CODE)
R = W.fresh("check")
DETACHED = 0x00000008
INNER = os.path.join(R, "inner.py")
with open(INNER, "w", encoding="utf-8") as f:
    f.write('''import json, os, subprocess, sys
jobs = json.load(open(sys.argv[1], encoding="utf-8")); res = {"had_output": sys.stdout is not None}
for j in jobs:
    try:
        res[j["name"]] = subprocess.run(j["cmd"], env=dict(os.environ, MEWSIC_DATA=j["data"]), timeout=300, creationflags=0x00000008).returncode
    except Exception as e:
        res[j["name"]] = type(e).__name__ + ": " + str(e)
json.dump(res, open(sys.argv[2], "w", encoding="utf-8"))
''')


def link_or_copy(src, dst):
    try:
        os.link(src, dst)                   # the same file under a second name: no time, no room
    except OSError:
        shutil.copy2(src, dst)


def text(folder):
    try:
        return open(os.path.join(folder, "check.txt"), encoding="utf-8", errors="replace").read()
    except OSError:
        return ""


def with_console(root, data):
    r = subprocess.run([os.path.join(root, "mewsic-console.exe"), "--check"], env=dict(os.environ, MEWSIC_DATA=data), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    return r.returncode, r.stdout


group("a copy of Mewsic with a needed part taken out")
BROKEN = os.path.join(R, "broken")
shutil.copytree(ROOT, BROKEN, copy_function=link_or_copy, ignore=shutil.ignore_patterns("data", "backups", "unins*"))
plugs = [os.path.join(d, f) for d, _dn, fs in os.walk(os.path.join(BROKEN, "lib", "gstreamer-1.0")) for f in fs if "spectrum" in f.lower()]
for p in plugs:
    os.remove(p)
ok(len(plugs) == 1 and os.path.exists(os.path.join(BROKEN, "Mewsic.exe")), "the copy is made, and the part that gives Mewsic its spectrum is taken out of it", str([os.path.basename(p) for p in plugs]))
D = {k: os.path.join(R, "data-" + k) for k in ("whole", "whole-seen", "broken", "broken-seen", "version")}
for d in D.values():
    os.makedirs(d)
code_w, out_w = with_console(ROOT, D["whole-seen"])
code_b, out_b = with_console(BROKEN, D["broken-seen"])
ok(code_w == 0 and "MISSING" not in out_w, "asked in a terminal, the installed Mewsic says that all is there", f"exit {code_w}")
ok(code_b == 1 and "MISSING" in out_b and "spectrum" in out_b, "asked in a terminal, the copy says what is missing", f"exit {code_b}: " + " | ".join(l for l in out_b.splitlines() if "MISSING" in l)[:300])

group("the same question from a program without a terminal")
jobs, res = os.path.join(R, "jobs.json"), os.path.join(R, "res.json")
json.dump([{"name": "whole", "cmd": [os.path.join(ROOT, "Mewsic.exe"), "--check"], "data": D["whole"]},
           {"name": "broken", "cmd": [os.path.join(BROKEN, "Mewsic.exe"), "--check"], "data": D["broken"]},
           {"name": "version", "cmd": [os.path.join(ROOT, "Mewsic.exe"), "--version"], "data": D["version"]}], open(jobs, "w", encoding="utf-8"))
try:
    rc = subprocess.run([os.path.join(ROOT, "Mewsic.exe"), "--helper", INNER, jobs, res], timeout=900, creationflags=DETACHED).returncode
    got = json.load(open(res, encoding="utf-8"))
except Exception as e:
    rc, got = None, {"error": f"{type(e).__name__}: {e}"}
ok(got.get("had_output") is False, "the program that asks has no terminal and no output of its own", f"exit {rc}: {got}")
tw, tb = text(D["whole"]), text(D["broken"])
ok(got.get("whole") == 0 and "Mewsic " in tw and "MISSING" not in tw and "ok " in tw, "the installed Mewsic: the check is made all the same, its findings are in check.txt among Mewsic's data, and it ends with 0",
   f"exit {got.get('whole')}; check.txt: {len(tw.splitlines())} lines")
ok(got.get("broken") == 1 and "MISSING" in tb and "spectrum" in tb, "the copy with the part taken out ends with 1, and check.txt names the part (2.1 ended with 0 and had checked nothing)",
   f"exit {got.get('broken')}; " + " | ".join(l for l in tb.splitlines() if "MISSING" in l)[:300])
ok(got.get("version") == 0 and not os.path.exists(os.path.join(D["version"], "check.txt")), "--version from such a program has nobody to tell: it ends quietly and writes nothing", f"exit {got.get('version')}, {os.listdir(D['version'])}")
shutil.rmtree(BROKEN, ignore_errors=True)
W.done()
