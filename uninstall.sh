#!/bin/bash
# Stops Mewsic and removes its launcher entry. Your music is never touched, and neither is what Mewsic stored: the last lines say where that is.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pkill -f "python3[0-9.]* $HERE/mewsic.py" 2>/dev/null
for id in app.mewsic.Mewsic io.github.ednaybers.Mewsic; do
  L="$HOME/.local/share/applications/$id.desktop"
  [ "$(readlink "$L" 2>/dev/null)" = "$HERE/$id.desktop" ] && rm -f "$L"
done
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
echo "DONE: launcher entry removed. Still there, for you to keep or delete:"
echo "  the program: $HERE"
if [ -d "$HERE/data" ]; then echo "  your playlists, hearts and settings: $HERE/data and $HERE/backups"
else D="${XDG_DATA_HOME:-$HOME/.local/share}/mewsic"; echo "  your playlists, hearts and settings: $D and $D-backups"; echo "  small copies of covers: ${XDG_CACHE_HOME:-$HOME/.cache}/mewsic"; fi
