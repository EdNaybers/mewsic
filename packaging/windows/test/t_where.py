"""Says where this Mewsic keeps its things, as one line of JSON (used to check the portable kind and the installed kind)."""
import json, os, sys
import wintest as W
from mew import config, plat
print(json.dumps({"root": config.ROOT, "data": config.DATA, "cache": config.CACHE, "backups": config.BACKUPS, "portable": config.PORTABLE, "exe": plat.EXE, "home": plat.HOME,
                  "version": config.VERSION, "registry": os.environ.get("GST_REGISTRY_1_0", "")}))
