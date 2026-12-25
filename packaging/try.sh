#!/bin/bash
# Tries a finished build on this system, the way a person would use it: installs it, starts it, plays a song, closes it, removes it.
# The screen and the sound card are pretend ones, and the song is made on the spot. For throwaway systems only, because it installs
# packages and adds a user: the release workflow runs it in containers.    Run as root:  packaging/try.sh dist [folder]
# With "folder" it tries the folder version on a system that would normally get the package.
set -euo pipefail
D="$(cd "${1:-dist}" && pwd)"; HOW="${2:-}"; . /etc/os-release; NAME="${PRETTY_NAME:-$ID}"
[ ! -r /etc/linuxmint/info ] || { NAME="$(. /etc/linuxmint/info; echo "${DESCRIPTION:-Linux Mint}")"; ID=linuxmint; VERSION_ID=""; }
grep -qs "packages.linuxmint.com" -r /etc/apt/sources.list /etc/apt/sources.list.d && NAME="$NAME, with Linux Mint's packages"
OUT="$D/try-${ID}${VERSION_ID:+-$VERSION_ID}${HOW:+-$HOW}"
T="$(mktemp -d)"; chmod 755 "$T"; mkdir -p /tmp/.X11-unix; chmod 1777 /tmp/.X11-unix
say() { echo "$*"; [ -z "${GITHUB_ACTIONS:-}" ] || echo "::notice title=$NAME::$*"; }
fail() { echo "FAILED on $NAME: $*"; { tail -n 25 "$OUT.log" 2>/dev/null || true; } | tee "$T/tail"; [ -z "${GITHUB_ACTIONS:-}" ] || { printf '::error title=%s::%s' "$NAME" "$*%0A"; sed 's/%/%25/g' "$T/tail" | awk '{printf "%s%%0A", $0}'; echo; }; exit 1; }
quiet() { "$@" > "$OUT.log" 2>&1 || fail "$1 $2"; }

# ---- install
if command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  quiet apt-get update
  if [ "$HOW" = folder ]; then
    WHAT=folder
    quiet apt-get install -y xz-utils tar
    tar -xJf "$D"/mewsic-[0-9]*.tar.xz -C "$T"
    # shellcheck disable=SC2046
    quiet apt-get install -y $(sed -n 's/^ *PKGS="\(.*\)"$/\1/p' "$T"/mewsic-*/install.sh)
  else
    WHAT=package
    quiet apt-get install -y "$D"/mewsic-player_*_amd64.deb
  fi
  quiet apt-get install -y xvfb dbus pulseaudio libglib2.0-bin procps
else
  if command -v dnf >/dev/null; then
    quiet dnf install -y xz tar
    tar -xJf "$D"/mewsic-[0-9]*.tar.xz -C "$T"
    # shellcheck disable=SC2046
    quiet dnf install -y --allowerasing $(sed -n 's/^ *echo " *Fedora: sudo dnf install \(.*\)"$/\1/p' "$T"/mewsic-*/install.sh) xorg-x11-server-Xvfb dbus-daemon pulseaudio procps-ng desktop-file-utils util-linux
  else
    quiet pacman -Syu --noconfirm --needed xz tar
    tar -xJf "$D"/mewsic-[0-9]*.tar.xz -C "$T"
    # shellcheck disable=SC2046
    quiet pacman -S --noconfirm --needed $(sed -n 's/^ *echo " *Arch: *sudo pacman -S --needed \(.*\)"$/\1/p' "$T"/mewsic-*/install.sh) xorg-server-xvfb dbus pulseaudio procps-ng desktop-file-utils
  fi
  WHAT=folder
fi
id tester >/dev/null 2>&1 || useradd -m tester
H=/home/tester; F=""
if [ $WHAT = folder ]; then F="$H/mewsic"; mv "$T"/mewsic-[0-9]* "$F"; chown -R tester "$F"; fi

# ---- use, as an ordinary user
cat > "$T/use.sh" <<'IN'
set -u
WHAT=$1; F=$2; export HOME=$3 XDG_RUNTIME_DIR="$3/run" DISPLAY=:77; cd "$HOME"; mkdir -p -m 700 "$XDG_RUNTIME_DIR"; mkdir -p Music
Xvfb :77 -screen 0 1440x900x24 -nolisten tcp >/dev/null 2>&1 & X=$!
trap 'pkill -f mewsic.py; pulseaudio --kill 2>/dev/null; kill $X' EXIT
pulseaudio -n --daemonize=yes --exit-idle-time=-1 --load=module-native-protocol-unix --load="module-null-sink sink_name=pretend" >/dev/null 2>&1
ffmpeg -v error -y -f lavfi -i "sine=frequency=440:duration=60" -metadata title="A long note" -metadata artist="The Testers" -metadata album="Tried" Music/note.flac
ask() { gdbus call --session --timeout 5 --dest org.mpris.MediaPlayer2.mewsic --object-path /org/mpris/MediaPlayer2 --method org.freedesktop.DBus.Properties.Get org.mpris.MediaPlayer2.Player "$1" 2>/dev/null; }
at() { ask Position | sed -n 's/.*int64 \([0-9]*\).*/\1/p'; }
if [ "$WHAT" = package ]; then RUN=mewsic-player; else RUN="/usr/bin/python3 $F/mewsic.py"; "$F/install.sh" || exit 3; sleep 5; fi
$RUN --check || exit 4
$RUN "$HOME/Music/note.flac" >/dev/null 2>&1 &
for _ in $(seq 1 60); do ask PlaybackStatus | grep -q Playing && break; sleep 1; done
sleep 4; A=$(at); sleep 5; B=$(at)
ffmpeg -v error -y -f x11grab -video_size 1440x900 -i :77 -frames:v 1 "$HOME/shot.png"
echo "position after a few seconds: ${A:-none}, five seconds later: ${B:-none} (microseconds)"
gdbus call --session --timeout 5 --dest org.mpris.MediaPlayer2.mewsic --object-path /org/mpris/MediaPlayer2 --method org.mpris.MediaPlayer2.Quit >/dev/null 2>&1
for _ in $(seq 1 20); do pgrep -f mewsic.py >/dev/null || break; sleep 0.5; done
pgrep -f mewsic.py >/dev/null && { echo "it does not close"; exit 5; }
L="$HOME/.local/share/mewsic/mewsic.log"; echo "--- its own log"; cat "$L"
grep -q "Traceback\|CRITICAL" "$L" && exit 6
[ -n "${A:-}" ] && [ -n "${B:-}" ] && [ $((B - A)) -gt 3500000 ] && [ $((B - A)) -lt 8000000 ] || { echo "the song did not play"; exit 7; }
if [ "$WHAT" = folder ]; then "$F/uninstall.sh"; [ -z "$(ls -A "$HOME/.local/share/applications" | grep -i mewsic)" ] || exit 8; fi
exit 0
IN
chmod 755 "$T/use.sh"
RC=0; su tester -s /bin/bash -c "dbus-run-session -- bash '$T/use.sh' $WHAT '$F' $H" > "$OUT.log" 2>&1 || RC=$?
cp "$H/shot.png" "$OUT.png" 2>/dev/null || true
[ $RC = 0 ] || fail "using it (step $RC)"
sed '/its own log/q' "$OUT.log"

# ---- remove
if [ $WHAT = package ]; then
  apt-get remove -y mewsic-player > "$T/remove.log" 2>&1 || { cp "$T/remove.log" "$OUT.log"; fail "removing it"; }
  if [ -e /usr/share/mewsic-player ] || [ -e /usr/bin/mewsic-player ]; then fail "something stayed behind after removing it"; fi
fi
say "The $WHAT installs, starts, plays a song, closes and goes away again. $(grep -m1 '^GTK\|GTK ' "$OUT.log" | sed 's/^ok *//'), $(grep -m1 -o 'GStreamer [0-9.]*' "$OUT.log")."
