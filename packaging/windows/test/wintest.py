"""Shared by the tests of Mewsic for Windows. They run on the Python that is inside Mewsic's folder:

    mewsic-console.exe --helper packaging\\windows\\test\\t_base.py

with MEWSIC_TEST_SAMPLES pointing at the collection make_samples.py made and MEWSIC_TEST_RESULTS at a folder for pictures
and notes. Most of them also run on Linux against the source (MEWSIC_CODE=<the folder with mewsic.py>): that is how they
were written and tried before any Windows machine saw them."""
import json, os, sys, tempfile, time, traceback

WIN = os.name == "nt"
try:
    import faulthandler
    faulthandler.enable()               # should the program itself crash: where it was, into the errors file
except Exception:
    pass
HOME = os.environ.get("MEWSIC_HOME") or ""
CODE = os.environ.get("MEWSIC_CODE") or (os.path.join(HOME, "app") if HOME else os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))
sys.path.insert(0, CODE)
SAMPLES = os.environ.get("MEWSIC_TEST_SAMPLES") or ""
RESULTS = os.environ.get("MEWSIC_TEST_RESULTS") or os.path.join(tempfile.gettempdir(), "mewsic-test-results")
os.makedirs(RESULTS, exist_ok=True)
NAME = os.path.splitext(os.path.basename(sys.argv[0]))[0]
passed, failed = 0, []
T0 = time.time()


def ok(cond, text, detail=""):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(text)
    print(("PASS " if cond else "FAIL ") + text + (f"   [{detail}]" if detail else ""), flush=True)
    return bool(cond)


def group(title):
    print(f"\n== {title}  (+{time.time() - T0:.1f} s)", flush=True)


def attempt(text, fn, *a, **k):
    """Run fn; an exception counts as one failed check and the test goes on."""
    try:
        return fn(*a, **k)
    except Exception as e:
        traceback.print_exc()
        ok(False, text, f"{type(e).__name__}: {e}")
        return None


def expected():
    return json.load(open(os.path.join(SAMPLES, "expected.json"), encoding="utf-8"))


def music(rel):
    return os.path.normpath(os.path.join(SAMPLES, "Music", *rel.split("/")))


def fresh(name):
    """An empty folder of that name among the results' scratch space."""
    import shutil
    d = os.path.join(tempfile.gettempdir(), "mewsic-test", name)
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


def done():
    print(f"\nRESULT {NAME}: {passed} passed, {len(failed)} failed  ({time.time() - T0:.0f} s)", flush=True)
    for f in failed:
        print("  failed:", f, flush=True)
    sys.stdout.flush(); sys.stderr.flush()
    os._exit(1 if failed else 0)
