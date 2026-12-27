"""Windows: one Mewsic at a time, and files handed to the one that runs.

On a Linux desktop the session's message bus sees to this. Windows has no such bus. GTK can bring one along, as a helper
program that stays in the background; Mewsic uses what Windows itself offers instead, a "named pipe". The first Mewsic
opens the pipe and listens at it. Every later start finds the pipe, writes into it what it was asked to open, and ends.

The pipe's name carries the user's name and the number of the Windows session, so two people at one computer each have
their own. Windows lets only the same user write into it, and nothing from another computer.

    start(paths)   "handed": a Mewsic that runs took them, this process is done.  "first": this is the one, and it listens.
                   "stuck": one is there and does not answer.                     "deaf": this is the one, but it could not listen.
                   "closing": one is closing and has not gone in time.            "taken": one that cannot be reached has the data folder.
    attach(sink)   the app is ready: sink(paths) is called for everything that has arrived and arrives (on the listening thread)
    closing()      from now on a newcomer is told to wait until this Mewsic has gone, and then starts as the first itself
"""
import ctypes, json, os, re, threading, time
from ctypes import wintypes

PIPE_ACCESS_DUPLEX, FILE_FLAG_FIRST_PIPE_INSTANCE = 0x00000003, 0x00080000
PIPE_TYPE_MESSAGE, PIPE_READMODE_MESSAGE, PIPE_REJECT_REMOTE_CLIENTS = 0x00000004, 0x00000002, 0x00000008
GENERIC_READ, GENERIC_WRITE, OPEN_EXISTING = 0x80000000, 0x40000000, 3
ERROR_FILE_NOT_FOUND, ERROR_ACCESS_DENIED, ERROR_PIPE_BUSY, ERROR_PIPE_CONNECTED, ERROR_MORE_DATA = 2, 5, 231, 535, 234
INVALID = ctypes.c_void_p(-1).value
LIMIT = 8_000_000                 # bytes in one message: thousands of long paths fit many times over

_lock = threading.Lock()
_pending, _sink = [], None
_closing = False
_api = None


def _k():
    global _api
    if _api is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        H, D, B, P = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, ctypes.c_void_p
        for name, res, args in (("CreateNamedPipeW", H, [wintypes.LPCWSTR, D, D, D, D, D, D, P]), ("ConnectNamedPipe", B, [H, P]), ("DisconnectNamedPipe", B, [H]),
                                ("PeekNamedPipe", B, [H, P, D, P, ctypes.POINTER(D), P]), ("ReadFile", B, [H, P, D, ctypes.POINTER(D), P]),
                                ("WriteFile", B, [H, P, D, ctypes.POINTER(D), P]), ("CloseHandle", B, [H]),
                                ("CreateFileW", H, [wintypes.LPCWSTR, D, D, P, D, D, H]), ("WaitNamedPipeW", B, [wintypes.LPCWSTR, D]),
                                ("GetNamedPipeServerProcessId", B, [H, ctypes.POINTER(wintypes.ULONG)]), ("ProcessIdToSessionId", B, [D, ctypes.POINTER(D)])):
            f = getattr(k, name); f.restype = res; f.argtypes = args
        _api = k
    return _api


def pipe_name():
    session = wintypes.DWORD(0)
    _k().ProcessIdToSessionId(os.getpid(), ctypes.byref(session))
    user = re.sub(r"[^A-Za-z0-9._-]", "_", os.environ.get("USERNAME") or "user")[:64]
    return rf"\\.\pipe\io.github.ednaybers.Mewsic.{session.value}.{user}"


def _good(h):
    return h is not None and h != INVALID and h != 0


def _read(h, patience):
    """One message from the pipe, or None when none came in time or the other side has gone."""
    k = _k()
    end = time.monotonic() + patience
    avail = wintypes.DWORD(0)
    while True:
        if not k.PeekNamedPipe(h, None, 0, None, ctypes.byref(avail), None):
            return None
        if avail.value:
            break
        if time.monotonic() > end:
            return None
        time.sleep(0.01)
    data = b""
    while len(data) < LIMIT:
        buf = ctypes.create_string_buffer(65536)
        n = wintypes.DWORD(0)
        ok = k.ReadFile(h, buf, len(buf), ctypes.byref(n), None)
        data += buf.raw[:n.value]
        if ok:
            return data
        if ctypes.get_last_error() != ERROR_MORE_DATA:
            return None
    return None


def _write(h, data):
    n = wintypes.DWORD(0)
    return bool(_k().WriteFile(h, data, len(data), ctypes.byref(n), None)) and n.value == len(data)


# ---------------------------------------------------------------------------------------------- the Mewsic that runs
def _deliver(paths):
    with _lock:
        if _sink is None:
            _pending.append(paths)
            return
        sink = _sink
    sink(paths)


def attach(sink):
    global _sink
    with _lock:
        _sink = sink
        waiting = list(_pending)
        del _pending[:]
    for paths in waiting:
        sink(paths)


def closing():
    global _closing
    _closing = True


def _serve(h):
    k = _k()
    while True:
        if not k.ConnectNamedPipe(h, None) and ctypes.get_last_error() != ERROR_PIPE_CONNECTED:
            k.DisconnectNamedPipe(h)
            time.sleep(0.05)
            continue
        try:
            data = _read(h, 3.0)
            if data:
                msg = json.loads(data.decode("utf-8"))
                paths = [p for p in (msg.get("open") or []) if isinstance(p, str)]
                if _closing:
                    _write(h, json.dumps({"closing": os.getpid()}).encode())
                else:
                    _deliver(paths)
                    _write(h, b'{"ok": true}')
                _read(h, 2.0)             # wait for the other side to have read the answer and hung up (it sends nothing more)
        except Exception as e:
            print("handing over:", e)
        k.DisconnectNamedPipe(h)


def _listen():
    """Open the pipe and start listening. True: this is the first Mewsic. False: another one got there a moment before.
    None: Windows would not open a pipe at all."""
    if os.environ.get("MEWSIC_TEST_NO_PIPE"):
        return None                           # (a test: as if Windows would not open one)
    h = _k().CreateNamedPipeW(pipe_name(), PIPE_ACCESS_DUPLEX | FILE_FLAG_FIRST_PIPE_INSTANCE, PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_REJECT_REMOTE_CLIENTS,
                              1, 65536, 65536, 0, None)
    if not _good(h):
        err = ctypes.get_last_error()
        if err in (ERROR_ACCESS_DENIED, ERROR_PIPE_BUSY):
            return False
        print(f"handing over: no pipe could be opened (Windows error {err}); later starts will not find this Mewsic")
        return None
    threading.Thread(target=_serve, args=(h,), daemon=True, name="hand-over").start()
    return True


# ---------------------------------------------------------------------------------------------- a later start
def _hand_over(paths, patience):
    """True: taken. False: no Mewsic runs. None: one is there and does not answer. A number: one is closing (its process number)."""
    if os.environ.get("MEWSIC_TEST_NO_PIPE"):
        return False                          # (a test: as if there were no pipe to find)
    k = _k()
    name = pipe_name()
    end = time.monotonic() + patience
    while True:
        h = k.CreateFileW(name, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None)
        if _good(h):
            break
        err = ctypes.get_last_error()
        if err == ERROR_FILE_NOT_FOUND:
            return False
        if err != ERROR_PIPE_BUSY or time.monotonic() > end:
            return None
        k.WaitNamedPipeW(name, 300)           # it is talking to another start just now: wait for our turn
    try:
        pid = wintypes.ULONG(0)
        if k.GetNamedPipeServerProcessId(h, ctypes.byref(pid)) and pid.value:
            try:
                ctypes.windll.user32.AllowSetForegroundWindow(pid.value)       # it may bring its window to the front: the person just asked for it
            except Exception:
                pass
        if not _write(h, json.dumps({"open": paths}).encode("utf-8")):
            return None
        answer = _read(h, patience)
        if not answer:
            return None
        msg = json.loads(answer.decode("utf-8"))
        if msg.get("closing"):
            return int(msg["closing"])
        return True if msg.get("ok") else None
    except Exception as e:
        print("handing over:", e)
        return None
    finally:
        k.CloseHandle(h)


def start(paths, patience=15.0, limit=45.0, lock_wait=10.0):
    """One clock runs for all of it: `limit` seconds after this start began, a Mewsic that is still closing counts as one
    that will not go ("closing"). Before, each answer "I am closing" was given another half minute, up to 200 times."""
    from . import plat
    end = time.monotonic() + limit
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return "closing"
        r = _hand_over(paths, min(patience, max(1.0, left)))
        if r is True:
            return "handed"
        if r is None:
            return "stuck"
        if r is not False:                    # a Mewsic that is closing: when it has gone, this one takes its place
            plat.wait_gone(r, max(0.0, min(30.0, end - time.monotonic())))
            time.sleep(0.05)
            continue
        mine = _listen()
        if mine or mine is None:
            # This is the Mewsic that runs. If another one has the data folder all the same (one that could not open a pipe
            # and so could not be found), two would write one index, one queue and one settings file: this start ends.
            if not own_data(wait=lock_wait):
                return "taken"
            return "first" if mine else "deaf"
        time.sleep(0.05)                      # another start became the first in this very moment: hand over to that one


_owned = None


def own_data(folder=None, wait=10.0):
    """The Mewsic that runs holds a lock in its data folder for as long as it lives; Windows gives the lock back when the
    process ends, however it ends. False: another process still holds it after `wait` seconds (one that is on its way
    out lets go within moments). Any other trouble with the lock, on a drive that knows no locks, is no reason not to
    start."""
    global _owned
    if _owned is not None or os.name != "nt":
        return True
    try:
        import msvcrt
        from . import config
        f = open(os.path.join(folder, "running.lock") if folder else config.data_path("running.lock"), "a+b")
    except Exception as e:
        print("data folder lock:", e)
        return True
    end = time.monotonic() + wait
    while True:
        try:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            break
        except OSError as e:
            if not isinstance(e, PermissionError) and e.errno not in (13, 36):     # not "locked by someone else"
                print("data folder lock:", e)
                break
            if time.monotonic() >= end:
                f.close()
                return False
            time.sleep(0.2)
    _owned = f
    return True
