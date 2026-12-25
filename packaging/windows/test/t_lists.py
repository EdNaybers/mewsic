"""Says which playlists this Mewsic's index holds, as one line of JSON (used after a playlist file was handed to Mewsic.exe)."""
import json, sqlite3
import wintest as W
from mew import config
db = sqlite3.connect(config.data_path("library.db"))
rows = db.execute("SELECT p.name, p.kind, (SELECT COUNT(*) FROM playlist_items i WHERE i.playlist_id = p.id) FROM playlists p ORDER BY p.id").fetchall()
print(json.dumps({"playlists": [{"name": n, "kind": k, "tracks": c} for n, k, c in rows]}))
