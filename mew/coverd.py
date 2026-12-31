#!/usr/bin/env python3
"""The cover helper: a separate, low-priority process that makes Mewsic's small copies of covers.

Why a separate process: reading a cover out of a music file and shrinking a 1400 or 3000 pixel picture is real work.
Done inside the player it competes with the window for the same Python interpreter, and done in a burst it loads the
machine. Here it runs on its own, one cover at a time, at the lowest priority the system offers, and the player only ever
opens the small finished files.

It reads one job per line on its input and answers one line per job on its output (both JSON):
  job:    {"id": 7, "kind": "embedded" | "file", "path": "...", "outs": [{"path": "...", "px": 328}, ...], "q": 92}
  answer: {"id": 7, "ok": true, "ms": 12.4, "src": [1400, 1400]}    or    {"id": 7, "ok": false, "err": "..."}
Every out is a square picture, cut from the middle of the original and never enlarged: a JPEG, or with "fmt": "png" a PNG
(lossless: for the one big cover on screen, which is opened once and not kept). Music files are only read.
It ends when its input closes, which happens when Mewsic exits for any reason. As a second line of defence it also looks
every few seconds whether Mewsic is still its parent, and ends if not.
"""
import os, sys, io, json, time, threading

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = 200_000_000
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


def lowest_priority():
    from mew import plat
    plat.lowest_priority()


def source_bytes(kind, path):
    if kind == "embedded":
        from mew import tags
        return tags.read_art(path)
    with open(path, "rb") as f:
        return f.read()


def write_atomic(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    from mew import plat
    plat.replace(tmp, path)


def make_pil(data, outs, q):
    im = Image.open(io.BytesIO(data))
    biggest = max(o["px"] for o in outs)
    if im.format == "JPEG":             # let the decoder itself skip detail far beyond what is needed: several times faster for big covers
        im.draft("RGB", (biggest * 2, biggest * 2))
    src = im.size
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (16, 16, 20)); bg.paste(im, mask=im.split()[-1]); im = bg
    else:
        im = im.convert("RGB")
    w, h = im.size
    s = min(w, h)
    sq = im.crop(((w - s) // 2, (h - s) // 2, (w - s) // 2 + s, (h - s) // 2 + s))
    cur = sq
    for o in sorted(outs, key=lambda o: -o["px"]):
        px = min(int(o["px"]), s)       # never enlarge
        if cur.size[0] != px:
            # from the full square for the largest, then each smaller one from the one before (already clean, so quick)
            cur = (sq if cur is sq else cur).resize((px, px), Image.LANCZOS)
        b = io.BytesIO()
        if o.get("fmt") == "png":
            cur.save(b, "PNG", compress_level=1)                # nothing lost; quick to write, and the file is not kept
        else:
            cur.save(b, "JPEG", quality=int(q), subsampling=0)  # full color resolution: colored lettering stays crisp
        write_atomic(o["path"], b.getvalue())
    return src


def make_pixbuf(data, outs, q):
    """Without Pillow: the same job with GdkPixbuf (color detail is halved by its JPEG writer)."""
    import gi
    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf
    loader = GdkPixbuf.PixbufLoader()
    loader.write(data); loader.close()
    pb = loader.get_pixbuf()
    w, h = pb.get_width(), pb.get_height()
    s = min(w, h)
    sq = pb.new_subpixbuf((w - s) // 2, (h - s) // 2, s, s)
    for o in sorted(outs, key=lambda o: -o["px"]):
        px = min(int(o["px"]), s)
        out = sq if px == s else sq.scale_simple(px, px, GdkPixbuf.InterpType.BILINEAR)
        if o.get("fmt") == "png":
            ok, buf = out.save_to_bufferv("png", ["compression"], ["1"])
        else:
            ok, buf = out.save_to_bufferv("jpeg", ["quality"], [str(int(q))])
        write_atomic(o["path"], bytes(buf))
    return (w, h)


def do(job):
    t0 = time.perf_counter()
    data = source_bytes(job["kind"], job["path"])
    if not data:
        return {"id": job["id"], "ok": False, "err": "no picture found"}
    src = (make_pil if HAVE_PIL else make_pixbuf)(data, job["outs"], job.get("q", 92))
    return {"id": job["id"], "ok": True, "ms": round((time.perf_counter() - t0) * 1000, 1), "src": list(src)}


def watch_parent(every=5.0):
    """End when Mewsic is gone, even if the input should somehow stay open or a job hang: nothing of Mewsic outlives its window."""
    from mew import plat
    parent = os.getppid()
    def loop():
        while True:
            time.sleep(every)
            if os.getppid() != parent or (plat.WIN and not plat.alive(parent)):       # Windows keeps the number of a parent that has gone
                os._exit(0)
    threading.Thread(target=loop, name="parent-watch", daemon=True).start()


def main():
    if sys.platform.startswith("linux"):
        try:
            import ctypes
            ctypes.CDLL(None).prctl(15, b"mewsic-covers", 0, 0, 0)          # its name in a list of running programs
        except Exception:
            pass
    lowest_priority()
    watch_parent()
    out = sys.stdout
    out.write(json.dumps({"hello": True, "pil": HAVE_PIL, "pid": os.getpid()}) + "\n"); out.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            job = json.loads(line)
        except ValueError:
            continue
        if job.get("quit"):
            break
        try:
            ans = do(job)
        except Exception as e:
            ans = {"id": job.get("id"), "ok": False, "err": f"{type(e).__name__}: {e}"[:300]}
        try:
            out.write(json.dumps(ans) + "\n"); out.flush()
        except (BrokenPipeError, OSError):
            break


if __name__ == "__main__":
    main()
