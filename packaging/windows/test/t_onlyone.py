"""One Mewsic at a time, and files handed to the one that runs (mew/onlyone.py): tried with real processes, the way
Windows starts them. Several starts in the same moment, names in other scripts, thousands of files at once, a start
that says nothing, a Mewsic that is just closing, one that is closing and does not go, and two that cannot find each
other. Windows only."""
import os, sys, json, time, subprocess
import wintest as W
from wintest import ok, group, attempt
from mew import plat

if not W.WIN:
    print("NOTE this test is about Windows' way of handing files over; nothing to try here")
    W.done()
from mew import onlyone

ME = os.path.abspath(__file__)
ODD = [r"C:\Music\a b.flac", "D:\\\u65e5\u672c\u8a9e\\\u66f2 \u2713.flac", "\\\\server\\share\\" + "long " * 60 + ".mp3"]


def child(*args):
    return subprocess.Popen(plat.helper_command(ME) + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def result(p, limit=40):
    try:
        out, err = p.communicate(timeout=limit)
    except subprocess.TimeoutExpired:
        p.kill(); out, err = p.communicate()
        return {"how": "no end", "err": err.decode("utf-8", "replace")[-400:]}
    line = next((l for l in reversed(out.decode("utf-8", "replace").splitlines()) if l.startswith("{")), "")
    try:
        r = json.loads(line)
    except ValueError:
        r = {"how": "no answer", "out": out.decode("utf-8", "replace")[-300:]}
    r["exit"] = p.returncode
    if err.strip():
        r["err"] = err.decode("utf-8", "replace")[-400:]
    return r


if len(sys.argv) > 1:                       # ---- one of the helpers this test starts
    mode = sys.argv[1]
    if mode == "--hand":
        print(json.dumps({"how": onlyone.start(json.loads(sys.argv[2]), 10)}), flush=True)
    elif mode == "--raw":
        print(json.dumps({"how": "raw", "r": onlyone._hand_over(json.loads(sys.argv[2]), 6)}), flush=True)
    elif mode == "--slow":                  # a start with a short clock, while the Mewsic that runs keeps saying that it is closing
        t = time.time()
        how = onlyone.start([], 4, limit=float(sys.argv[2]))
        print(json.dumps({"how": how, "took": round(time.time() - t, 1)}), flush=True)
    elif mode == "--deaf":                  # a Mewsic that could not open a pipe: it runs, holds its data folder, and cannot be found
        t = time.time()
        how = onlyone.start([], 4, lock_wait=float(sys.argv[3]))
        if how == "deaf":
            open(sys.argv[4], "w").close()
            time.sleep(float(sys.argv[2]))
        print(json.dumps({"how": how, "took": round(time.time() - t, 1)}), flush=True)
    elif mode == "--race":
        how = onlyone.start([f"from {os.getpid()}"], 10)
        got = []
        if how == "first":
            onlyone.attach(got.append)
            time.sleep(float(sys.argv[2]))
        print(json.dumps({"how": how, "got": got, "pid": os.getpid()}), flush=True)
    sys.stdout.flush()
    os._exit(0)

group("several starts in the same moment, and no Mewsic running yet")
print("pipe:", onlyone.pipe_name(), flush=True)
r0 = attempt("asking when nothing runs", onlyone._hand_over, [], 3)
ok(r0 is False, "with no Mewsic running, a start finds none", repr(r0))
kids = [child("--race", "5") for _ in range(5)]
res = [result(k) for k in kids]
firsts = [r for r in res if r.get("how") == "first"]
handed = [r for r in res if r.get("how") == "handed"]
ok(len(firsts) == 1 and len(handed) == 4, "of five starts at once, exactly one becomes the Mewsic that runs, and four hand over to it", str([(r.get("how"), r.get("exit"), r.get("err", "")[:200]) for r in res]))
if firsts:
    got = sorted(p[0] for p in firsts[0]["got"] if p)
    want = sorted(f"from {r['pid']}" for r in handed)
    ok(got == want, "and what the four brought has all arrived at the one", f"{got} / {want}")

group("the Mewsic that runs, and later starts")
t0 = time.time()
how = attempt("becoming the first", onlyone.start, [])
ok(how == "first", "this process becomes the Mewsic that runs", f"{how!r} after {time.time() - t0:.2f} s")
ok(onlyone._listen() is False, "a second one cannot take its place")
early = result(child("--hand", json.dumps(ODD)))
ok(early.get("how") == "handed" and early.get("exit") == 0, "a start that comes before the window is ready is taken all the same", str(early))
got = []
onlyone.attach(got.append)
ok(got == [ODD], "and what it brought is passed on as soon as the app is ready: spaces, Japanese, a network path, a very long name", str(got)[:300])
del got[:]
t0 = time.time()
r = result(child("--hand", json.dumps(ODD[:1])))
ok(r.get("how") == "handed" and got == [ODD[:1]], "a later start hands its file over and ends", f"{r} {time.time() - t0:.2f} s")
del got[:]
r = result(child("--hand", "[]"))
ok(r.get("how") == "handed" and got == [[]], "a start without files arrives too (it only brings the window to the front)", f"{r} {got}")
del got[:]
kids = [child("--hand", json.dumps([f"file {i}.flac"])) for i in range(6)]
res = [result(k) for k in kids]
ok(all(x.get("how") == "handed" for x in res) and sorted(p[0] for p in got) == [f"file {i}.flac" for i in range(6)], "six starts at once, one file each: all six arrive", f"{[x.get('how') for x in res]} {got}")
del got[:]
many = [f"C:\\Music\\Some Artist\\Some Album ({i})\\" + "a rather long name of a song " * 5 + f"{i}.flac" for i in range(4000)]
r = attempt("thousands of files", lambda: result(child("--hand", json.dumps(many[:120]))))       # about as many as Windows lets one start carry
ok(r and r.get("how") == "handed" and got == [many[:120]], "120 long names in one start arrive whole", str(r)[:200])
del got[:]
r3 = attempt("a very large message", onlyone._hand_over, many, 10)          # straight through the pipe: 4,000 names, about 700,000 letters
ok(r3 is True and got == [many], "4,000 names in one message arrive whole", f"{r3!r}, {len(got[0]) if got else 0} names")

def raw_pipe():
    """The pipe, opened the plain way. While Mewsic is still finishing with the start before, Windows says "busy": try again."""
    end = time.time() + 6
    while True:
        try:
            return open(onlyone.pipe_name(), "r+b", buffering=0)
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.05)


group("starts that misbehave")
del got[:]
try:
    with raw_pipe() as f:
        f.write(b"this is not what Mewsic sends")
        time.sleep(0.3)
    r = result(child("--hand", json.dumps(["after the nonsense.flac"])))
    ok(r.get("how") == "handed" and got == [["after the nonsense.flac"]], "nonsense written into the pipe does no harm: the next start is served", f"{r} {got}")
except OSError as e:
    ok(False, "nonsense written into the pipe does no harm: the next start is served", str(e))
del got[:]
t0 = time.time()
try:
    f = raw_pipe()       # connects and then says nothing
    r = result(child("--hand", json.dumps(["after the silent one.flac"])))
    f.close()
    ok(r.get("how") == "handed" and got == [["after the silent one.flac"]], "a start that connects and says nothing holds the others up for a few seconds only", f"{r} after {time.time() - t0:.1f} s")
except OSError as e:
    ok(False, "a start that connects and says nothing holds the others up for a few seconds only", str(e))

group("a Mewsic that is closing")
onlyone.closing()
del got[:]
r = result(child("--raw", "[]"))
ok(r.get("r") == os.getpid() and got == [], "a start that arrives while Mewsic closes is told to wait for it to end, and then starts itself", str(r))

group("a Mewsic that is closing and does not go")
# this process goes on saying "I am closing" and stays: a later start must give up by its one clock (here 6 seconds, 45 in real use)
r = result(child("--slow", "6"), limit=60)
ok(r.get("how") == "closing" and 5.0 <= (r.get("took") or 0) <= 14.0, "a later start waits by one clock and then says that the first one will not go (2.1 gave it another half minute after every answer, up to 200 times)", str(r))

group("two that cannot find each other")
# as if Windows would open no pipe: neither can ask the other. The data folder's lock keeps the second from running beside the first.
D = W.fresh("onlyone-lock")
env = dict(os.environ, MEWSIC_TEST_NO_PIPE="1", MEWSIC_DATA=D)
def lone(*args):
    return subprocess.Popen(plat.helper_command(ME) + list(args), stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
mark = os.path.join(D, "first-is-up")
a = lone("--deaf", "12", "3", mark)
end = time.time() + 30
while not os.path.exists(mark) and time.time() < end and a.poll() is None:
    time.sleep(0.1)
ok(os.path.exists(mark), "the first one runs (without a pipe) and holds its data folder", f"running: {a.poll() is None}")
rb = result(lone("--deaf", "0", "2", mark + "-b"))
ok(rb.get("how") == "taken" and 1.5 <= (rb.get("took") or 0) <= 8.0, "a second one finds the data folder taken, waits a moment for it, and ends instead of running beside the first", str(rb))
ra = result(a)
ok(ra.get("how") == "deaf", "the first one was not disturbed", str(ra))
rc = result(lone("--deaf", "0", "2", mark + "-c"))
ok(rc.get("how") == "deaf" and (rc.get("took") or 0) < 2.0, "once the first one has gone, the next start runs at once", str(rc))
ok(os.path.exists(os.path.join(D, "running.lock")), "the lock is a file in the data folder of that Mewsic", str(os.listdir(D)))
W.done()
