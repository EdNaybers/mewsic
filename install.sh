#!/bin/bash
# Installs Mewsic from this folder, for the user who runs it. Safe to run again at any time: it installs anything missing, refreshes the
# launcher entry and restarts Mewsic so that an update takes effect right away. Outside this folder it only makes one launcher link in
# ~/.local/share/applications. (There is also a .deb package for Ubuntu, Pop!_OS, Mint and Debian, which needs none of this.)
set -u
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APPID="io.github.ednaybers.Mewsic"
[ -e "$HERE/app.mewsic.Mewsic.desktop" ] && APPID="app.mewsic.Mewsic"      # installed before 2.0: it keeps the name the desktop knows it by
PY="${MEWSIC_PYTHON:-/usr/bin/python3}"   # the system's Python on purpose: pyenv or conda Pythons do not have the GTK bindings
# What Mewsic stores stays in data/ beside this file when that folder exists, otherwise it goes where the desktop's rules put it.
if [ -d "$HERE/data" ]; then DATA="$HERE/data"; else DATA="${XDG_DATA_HOME:-$HOME/.local/share}/mewsic"; fi
if command -v apt-get >/dev/null 2>&1 && command -v dpkg >/dev/null 2>&1; then
  PKGS="python3-gi python3-gi-cairo gir1.2-gtk-4.0 gir1.2-gstreamer-1.0 gir1.2-gdkpixbuf-2.0 gir1.2-graphene-1.0 gstreamer1.0-plugins-base gstreamer1.0-plugins-good gstreamer1.0-libav gstreamer1.0-pulseaudio gstreamer1.0-alsa ffmpeg librsvg2-common pulseaudio-utils libgl1 xz-utils"
  need=()
  for p in $PKGS; do dpkg -s "$p" >/dev/null 2>&1 || need+=("$p"); done
  if [ ${#need[@]} -gt 0 ]; then
    echo "Mewsic needs these packages from your system's own sources: ${need[*]}"
    sudo apt-get install -y "${need[@]}" || { echo "PROBLEM: the packages could not be installed. Nothing else was changed."; exit 1; }
  else
    echo "All needed system packages are already installed."
  fi
else
  echo "This is not a Debian-like system, so the packages Mewsic needs have to be installed by hand if they are missing:"
  echo "  Fedora: sudo dnf install python3-gobject python3-cairo gtk4 gstreamer1-plugins-base gstreamer1-plugins-good gstreamer1-plugin-libav ffmpeg-free librsvg2 pulseaudio-utils"
  echo "  Arch:   sudo pacman -S --needed python-gobject python-cairo gtk4 gst-plugins-base gst-plugins-good gst-libav ffmpeg librsvg libpulse"
fi
mkdir -p "$DATA" "$HOME/.local/share/applications"
chmod +x "$HERE/mewsic.py" "$HERE/install.sh" "$HERE/uninstall.sh" 2>/dev/null
# The MilkDrop presets come as one archive and are unpacked here, once per version of the archive.
PACK="$HERE/presets/milkdrop-presets.tar.xz"
if [ -f "$PACK" ]; then
  SUM="$(sha256sum "$PACK" | cut -d' ' -f1)"
  if [ "$(cat "$HERE/presets/.unpacked" 2>/dev/null)" != "$SUM" ]; then
    echo "Unpacking the MilkDrop presets into $HERE/presets (about 140 MB, a few seconds)..."
    if tar -xJf "$PACK" -C "$HERE"; then
      echo "$SUM" > "$HERE/presets/.unpacked"
      echo "MilkDrop presets ready: $(find "$HERE/presets/milkdrop" -name '*.milk' | wc -l) of them."
    else
      echo "NOTE: the MilkDrop presets could not be unpacked. Everything else still works; MilkDrop will be missing from the scene list."
    fi
  fi
fi
rm -f "$HERE/art/mewsic.svg"   # the 1.0 app icon; since 1.1 it is art/icon.svg so the dock picks up the new colors at once
# Which app opens a FLAC on a double-click. Being able to open music files must not quietly change that, so it is compared below.
opens() { "$PY" -c 'import sys; from gi.repository import Gio; a = Gio.AppInfo.get_default_for_type("audio/flac", False); print((a.get_id() if sys.argv[1] == "id" else a.get_name()) if a else "")' "$1" 2>/dev/null; }
OPENS_BEFORE="$(opens name)"; OPENS_BEFORE_ID="$(opens id)"
cat > "$HERE/$APPID.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=Mewsic
GenericName=Music Player
Comment=Put on whole albums at random, with big covers, even loudness, lyrics and visualizers
Exec=$PY "$HERE/mewsic.py" %U
Icon=$HERE/art/icon.svg
Terminal=false
Categories=AudioVideo;Audio;Player;Music;GTK;
Keywords=music;player;audio;flac;mp3;album;random;shuffle;playlist;visualizer;milkdrop;lyrics;
StartupWMClass=$APPID
MimeType=audio/flac;audio/x-flac;audio/mpeg;audio/mp3;audio/x-mp3;audio/ogg;audio/x-vorbis+ogg;audio/x-opus+ogg;audio/opus;audio/mp4;audio/x-m4a;audio/aac;audio/wav;audio/x-wav;audio/vnd.wave;audio/aiff;audio/x-aiff;audio/x-wavpack;audio/x-ape;audio/x-ms-wma;audio/x-dsf;audio/x-matroska;audio/x-mpegurl;audio/mpegurl;application/vnd.apple.mpegurl;audio/x-scpls;application/xspf+xml;
StartupNotify=true
DESK
ln -sf "$HERE/$APPID.desktop" "$HOME/.local/share/applications/$APPID.desktop"
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
ERRF="$DATA/install-check.log"
CHECK=$("$PY" - "$HERE" <<'PY' 2>"$ERRF"
import gi
gi.require_version("Gtk", "4.0"); gi.require_version("Gst", "1.0"); gi.require_version("GstController", "1.0")
from gi.repository import Gtk, Gst
import cairo, shutil
Gst.init(None)
missing = [e for e in ("playbin3", "flacdec", "spectrum", "volume", "audioconvert", "pulsesink") if not Gst.ElementFactory.find(e)]
if not shutil.which("ffmpeg"): missing.append("ffmpeg")
if (Gtk.get_major_version(), Gtk.get_minor_version()) < (4, 12): missing.append(f"GTK-4.12-or-newer(found-{Gtk.get_major_version()}.{Gtk.get_minor_version()})")
import ctypes, os, sys
lib = os.path.join(sys.argv[1], "lib", "libprojectM-4.so")
try:
    ctypes.CDLL(lib); print("MILKDROP engine loads")
except OSError as e:
    print("MILKDROP engine does not load:", e)
print("OK" if not missing else "MISSING " + " ".join(missing))
PY
)
if [ "$(echo "$CHECK" | tail -1)" != "OK" ]; then echo "PROBLEM: Mewsic cannot run here yet. ${CHECK:-Python could not load GTK 4 and GStreamer:}"; tail -5 "$ERRF"; exit 1; fi
echo "$CHECK" | grep -q "does not load" && echo "NOTE: $(echo "$CHECK" | grep 'does not load'). Everything else works; MilkDrop will say so if you pick it."
RUNNING="python3[0-9.]* $HERE/mewsic.py"
if pgrep -f "$RUNNING" >/dev/null 2>&1; then
  pkill -f "$RUNNING"                       # asks it to close; Mewsic saves its queue and position on the way out
  for i in $(seq 1 30); do pgrep -f "$RUNNING" >/dev/null 2>&1 || break; sleep 0.2; done
  if pgrep -f "$RUNNING" >/dev/null 2>&1; then pkill -9 -f "$RUNNING"; sleep 0.5; fi
  echo "Mewsic was running and has been restarted."
fi
OPENS_NOW="$(opens name)"
if [ "$OPENS_NOW" = "Mewsic" ] && [ "$OPENS_BEFORE" != "Mewsic" ]; then
  echo "NOTE: a double-click on a FLAC file now opens Mewsic${OPENS_BEFORE:+ (it was $OPENS_BEFORE, which the system had picked by itself). To give them back: Settings, Opening music files}."
  [ -n "$OPENS_BEFORE_ID" ] && echo "$OPENS_BEFORE_ID" > "$DATA/opened-before.txt"
elif [ -n "$OPENS_NOW" ] && [ "$OPENS_NOW" != "Mewsic" ]; then
  echo "Music files still open in $OPENS_NOW on a double-click. To have them open in Mewsic: Settings, Opening music files."
fi
setsid -f "$PY" "$HERE/mewsic.py" >/dev/null 2>&1 < /dev/null
VER="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' "$HERE/mew/config.py" 2>/dev/null)"
echo "DONE: Mewsic ${VER:-} is installed and starting. It is in your app launcher as Mewsic."
