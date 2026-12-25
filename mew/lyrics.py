"""Lyrics: from a file next to the track, from the track's own tags, from Mewsic's cache, or (if allowed) looked up online."""
import os, re, hashlib
from . import config, tags

_stamp = re.compile(r"\[(\d{1,3}):(\d{1,2}(?:[.:]\d{1,3})?)\]")
_meta = re.compile(r"^\[[a-zA-Z]+:.*\]$")


def parse_lrc(text):
    """[(seconds, line)] if the text carries time stamps, else None."""
    out = []
    for raw in (text or "").splitlines():
        raw = raw.strip()
        if not raw or _meta.match(raw):
            continue
        stamps = list(_stamp.finditer(raw))
        if not stamps:
            continue
        line = _stamp.sub("", raw).strip()
        for m in stamps:
            out.append((int(m.group(1)) * 60 + float(m.group(2).replace(":", ".")), line))
    out.sort(key=lambda x: x[0])
    return out if len(out) >= 2 else None


def plain_text(text):
    return "\n".join(_stamp.sub("", l).strip() for l in (text or "").splitlines() if not _meta.match(l.strip()))


def cache_file(t):
    key = hashlib.md5(f"{t.get('artist', '')}|{t.get('title', '')}|{int(t.get('duration') or 0)}".encode("utf-8", "replace")).hexdigest()[:20]
    return config.data_path("lyrics", key + ".txt")


def local(t):
    """(text, where) from disk, or (None, None)."""
    base = os.path.splitext(t["path"])[0]
    for ext in (".lrc", ".txt"):
        p = base + ext
        if os.path.exists(p):
            try:
                return open(p, encoding="utf-8", errors="replace").read(), "file next to the track"
            except OSError:
                pass
    emb = tags.read_embedded_lyrics(t["path"])
    if emb:
        return emb, "the track's own tags"
    c = cache_file(t)
    if os.path.exists(c):
        text = open(c, encoding="utf-8", errors="replace").read()
        if text.strip() == "#none":
            return "", "none found online earlier"
        return text, "saved from an earlier online lookup"
    return None, None


def save(t, text):
    with open(cache_file(t), "w", encoding="utf-8") as f:
        f.write(text if text else "#none")


def forget(t):
    try:
        os.remove(cache_file(t))
    except OSError:
        pass
