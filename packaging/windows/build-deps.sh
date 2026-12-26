#!/bin/bash
# Builds the three parts of Mewsic for Windows that MSYS2's ready-made packages cannot supply, into the folder given
# as the first argument (the "own" folder):
#
#   FFmpeg       MSYS2's FFmpeg is built with GPL parts, which Mewsic's license does not allow inside it. This is the
#                plain LGPL FFmpeg, without any outside library, and only the audio side of it: what is needed to read
#                music files (through GStreamer), to measure loudness and to read tags and covers of a few formats.
#   gst-libav    GStreamer's plugin that uses FFmpeg, built against the FFmpeg above instead of MSYS2's.
#   projectM     The MilkDrop engine, version 4.1.8 with Mewsic's two small changes: the same source as for Linux
#                (lib/projectm-4.1.8-for-mewsic-source.tar.xz).
#
# Run in an MSYS2 UCRT64 shell from the top of the repository:  packaging/windows/build-deps.sh _own
# The sources that were used are kept in <own>/sources, to be offered with a release (the LGPL asks for that).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
REPO="$PWD"
OWN="$(mkdir -p "$1" && cd "$1" && pwd)"
WORK="$REPO/_work"; SRC="$OWN/sources"
mkdir -p "$WORK" "$SRC"
JOBS="$(nproc)"
export GIT_DIR=/dev/null                      # version scripts of the sources must not find Mewsic's repository
say() { echo; echo "=== $*"; }

# MSYS2's own FFmpeg must not be around: then there is exactly one FFmpeg that anything built here can be made for.
if pacman -Q mingw-w64-ucrt-x86_64-ffmpeg >/dev/null 2>&1; then echo "::error::MSYS2's FFmpeg package is installed. Remove it: Mewsic's own LGPL build must be the only one."; exit 1; fi

pkgver() { pacman -Si "mingw-w64-ucrt-x86_64-$1" | sed -n 's/^Version *: *//p' | sed -n 1p | sed 's/-[0-9]*$//'; }
# The checksum MSYS2 itself records for a source, when its recipe is for the same version (else nothing).
recorded_sum() {      # package folder name, version
    local f="$WORK/PKGBUILD.$1"
    curl -fsSL --retry 3 "https://raw.githubusercontent.com/msys2/MINGW-packages/master/mingw-w64-$1/PKGBUILD" -o "$f" || return 0
    [ "$(sed -n 's/^pkgver=//p' "$f" | sed -n 1p)" = "$2" ] || return 0
    sed -n "/^sha256sums=/,/)/p" "$f" | grep -o "[0-9a-f]\{64\}" | sed -n 1p
}
fetch() {             # url, file name, recipe name, version
    if [ ! -s "$SRC/$2" ]; then curl -fL --retry 3 "$1" -o "$SRC/$2.part" && mv "$SRC/$2.part" "$SRC/$2"; fi
    local got want; got="$(sha256sum "$SRC/$2" | cut -d' ' -f1)"; want="$(recorded_sum "$3" "$4")"
    if [ -n "$want" ] && [ "$got" != "$want" ]; then echo "::error::$2 is not the file MSYS2 recorded (sha256 $got, expected $want)"; exit 1; fi
    echo "$got  $2  $1  $([ -n "$want" ] && echo 'matches the checksum MSYS2 recorded' || echo 'no recorded checksum to compare with')" >> "$SRC/SOURCES.txt.new"
}
rm -f "$SRC/SOURCES.txt.new"

# ------------------------------------------------------------------ FFmpeg
FFVER="${FFMPEG_VERSION:-$(pkgver ffmpeg)}"
say "FFmpeg $FFVER (LGPL, audio only)"
fetch "https://ffmpeg.org/releases/ffmpeg-$FFVER.tar.xz" "ffmpeg-$FFVER.tar.xz" ffmpeg "$FFVER"
if [ ! -s "$OWN/bin/ffmpeg.exe" ] || [ "$(cat "$OWN/ffmpeg.version" 2>/dev/null)" != "$FFVER" ]; then
    rm -rf "$WORK/ffmpeg-$FFVER" "$WORK/ffmpeg-build"; mkdir -p "$WORK/ffmpeg-build"
    tar -xJf "$SRC/ffmpeg-$FFVER.tar.xz" -C "$WORK"
    cd "$WORK/ffmpeg-build"
    DEMUXERS="aac ac3 aiff amr ape asf au caf dff dsf dts dtshd eac3 flac loas matroska mlp mov mp3 mpc mpc8 ogg oma shorten tak truehd tta w64 wav wv xwma"
    DECODERS="aac aac_fixed aac_latm ac3 ac3_fixed adpcm_ima_qt adpcm_ima_wav adpcm_ms alac als amrnb amrwb ape atrac1 atrac3 atrac3al atrac3p atrac3pal cook dca
              dsd_lsbf dsd_lsbf_planar dsd_msbf dsd_msbf_planar dst eac3 flac gsm gsm_ms mlp mp1 mp1float mp2 mp2float mp3 mp3float mp3adu mp3adufloat mp3on4 mp3on4float
              mpc7 mpc8 opus ralf shorten speex tak truehd tta vorbis wavpack wmalossless wmapro wmav1 wmav2 wmavoice"
    PARSERS="aac aac_latm ac3 cook dca flac gsm mlp mpegaudio opus tak vorbis"
    args=(--prefix="$(cygpath -m "$OWN")" --target-os=mingw32 --arch=x86_64 --cc=gcc --cxx=g++
          --enable-shared --disable-static --enable-pic --enable-runtime-cpudetect
          --disable-debug --disable-doc --disable-ffplay --disable-avdevice --disable-network
          --disable-autodetect --enable-zlib
          --disable-everything
          --enable-protocol=file,pipe
          --enable-demuxer="$(echo $DEMUXERS | tr ' ' ,)"
          --enable-decoder="$(echo $DECODERS | tr ' ' ,),pcm*"
          --enable-parser="$(echo $PARSERS | tr ' ' ,)"
          --enable-muxer=null,image2,image2pipe
          --enable-encoder=pcm_s16le
          --enable-filter=ebur128,aresample,aformat,anull,volume,atrim,asetpts,apad
          --extra-version=mewsic-lgpl
          --logfile=config.log)
    "../ffmpeg-$FFVER/configure" "${args[@]}" || { tail -60 config.log; exit 1; }
    lic="$(sed -n 's/^#define FFMPEG_LICENSE "\(.*\)"/\1/p' config.h)"
    echo "FFmpeg license as configured: $lic"
    case "$lic" in LGPL*) ;; *) echo "::error::FFmpeg was configured as '$lic', not LGPL"; exit 1;; esac
    if grep -q "CONFIG_GPL 1\|CONFIG_NONFREE 1\|CONFIG_VERSION3 1" config.h; then echo "::error::FFmpeg was configured with GPL, version 3 or nonfree parts"; exit 1; fi
    make -j"$JOBS" >"$WORK/ffmpeg-make.log" 2>&1 || { tail -60 "$WORK/ffmpeg-make.log"; exit 1; }
    make install >>"$WORK/ffmpeg-make.log" 2>&1
    rm -f "$OWN"/bin/*.lib "$OWN"/lib/*.def
    { echo "FFmpeg $FFVER, configured for Mewsic with:"; printf '  %s\n' "${args[@]}"; } > "$OWN/ffmpeg-configure.txt"
    mkdir -p "$OWN/licenses/ffmpeg"; cp "../ffmpeg-$FFVER/COPYING.LGPLv2.1" "../ffmpeg-$FFVER/LICENSE.md" "$OWN/licenses/ffmpeg/"
    echo "$FFVER" > "$OWN/ffmpeg.version"
    cd "$REPO"
fi
"$OWN/bin/ffmpeg.exe" -hide_banner -version | sed -n 1,3p

# ------------------------------------------------------------------ gst-libav
GSTVER="$(pacman -Q mingw-w64-ucrt-x86_64-gstreamer | cut -d' ' -f2 | sed 's/-[0-9]*$//')"
say "gst-libav $GSTVER against that FFmpeg"
fetch "https://gstreamer.freedesktop.org/src/gst-libav/gst-libav-$GSTVER.tar.xz" "gst-libav-$GSTVER.tar.xz" gst-libav "$GSTVER"
if [ ! -s "$OWN/lib/gstreamer-1.0/libgstlibav.dll" ] || [ "$(cat "$OWN/gst-libav.version" 2>/dev/null)" != "$GSTVER+$FFVER" ]; then
    rm -rf "$WORK/gst-libav-$GSTVER" "$WORK/gst-libav-build"
    tar -xJf "$SRC/gst-libav-$GSTVER.tar.xz" -C "$WORK"
    # Mewsic's FFmpeg first: its headers and libraries are the ones this plugin is made for.
    PKG_CONFIG_PATH="$(cygpath -m "$OWN")/lib/pkgconfig" MSYS2_ARG_CONV_EXCL="--prefix=" meson setup "$WORK/gst-libav-build" "$WORK/gst-libav-$GSTVER" \
        --prefix="$(cygpath -m "$OWN")" --buildtype release --wrap-mode=nofallback -Ddoc=disabled -Dtests=disabled \
        -Dpackage-name="GStreamer FFmpeg plugin for Mewsic" -Dpackage-origin="https://github.com/EdNaybers/mewsic" >"$WORK/gst-libav-meson.log" 2>&1 || { tail -60 "$WORK/gst-libav-meson.log"; exit 1; }
    grep -i "libav\(codec\|format\|filter\|util\)" "$WORK/gst-libav-meson.log" | sed -n 1,8p
    meson compile -C "$WORK/gst-libav-build" >>"$WORK/gst-libav-meson.log" 2>&1 || { tail -80 "$WORK/gst-libav-meson.log"; exit 1; }
    meson install -C "$WORK/gst-libav-build" >>"$WORK/gst-libav-meson.log" 2>&1
    rm -f "$OWN"/lib/gstreamer-1.0/*.a
    mkdir -p "$OWN/licenses/gst-libav"; cp "$WORK/gst-libav-$GSTVER/COPYING" "$OWN/licenses/gst-libav/"
    echo "$GSTVER+$FFVER" > "$OWN/gst-libav.version"
fi
ls -l "$OWN/lib/gstreamer-1.0/libgstlibav.dll"
for d in $(objdump -p "$OWN/lib/gstreamer-1.0/libgstlibav.dll" | sed -n 's/.*DLL Name: \(\(av\|sw\)[a-z]*-[0-9]*\.dll\)/\1/p'); do
    [ -s "$OWN/bin/$d" ] || { echo "::error::the FFmpeg plugin asks for $d, which Mewsic's FFmpeg does not have"; exit 1; }
done

# ------------------------------------------------------------------ projectM
PMTAR="$REPO/lib/projectm-4.1.8-for-mewsic-source.tar.xz"
PMSUM="$(sha256sum "$PMTAR" | cut -d' ' -f1)-patched"
say "projectM 4.1.8 with Mewsic's changes"
if [ ! -s "$OWN/bin/libprojectM-4.dll" ] || [ "$(cat "$OWN/projectm.version" 2>/dev/null)" != "$PMSUM" ]; then
    rm -rf "$WORK/pm" "$WORK/pm-build"; mkdir -p "$WORK/pm"
    tar -xJf "$PMTAR" -C "$WORK/pm"
    PMSRC="$(dirname "$(find "$WORK/pm" -maxdepth 4 -name CMakeLists.txt -printf '%d %p\n' | sort -n | sed -n 1p | cut -d' ' -f2-)")"
    # The archive holds projectM's source as its makers released it, and Mewsic's two changes as a patch beside it.
    patch -p1 -d "$PMSRC" < "$PMSRC/mewsic-projectm-4.1.8.patch" >"$WORK/pm-patch.log" 2>&1 || { cat "$WORK/pm-patch.log"; echo "::error::Mewsic's changes could not be applied to projectM's source"; exit 1; }
    grep "projectm_opengl_render_frame_fbo" "$PMSRC/src/api/include/projectM-4/render_opengl.h" >/dev/null || { echo "::error::Mewsic's changes are not in projectM's source after patching"; exit 1; }
    MSYS2_ARG_CONV_EXCL="-DCMAKE_INSTALL_PREFIX=" cmake -Wno-dev -GNinja -S "$PMSRC" -B "$WORK/pm-build" \
        -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$(cygpath -m "$OWN")" -DBUILD_SHARED_LIBS=ON \
        -DENABLE_PLAYLIST=OFF -DENABLE_SYSTEM_PROJECTM_EVAL=OFF -DENABLE_SDL_UI=OFF -DBUILD_TESTING=OFF >"$WORK/pm-cmake.log" 2>&1 || { tail -60 "$WORK/pm-cmake.log"; exit 1; }
    cmake --build "$WORK/pm-build" >>"$WORK/pm-cmake.log" 2>&1 || { tail -80 "$WORK/pm-cmake.log"; exit 1; }
    cmake --install "$WORK/pm-build" >>"$WORK/pm-cmake.log" 2>&1
    mkdir -p "$OWN/licenses/projectm"; cp "$PMSRC/LICENSE.txt" "$PMSRC/COPYING" "$PMSRC/AUTHORS.txt" "$OWN/licenses/projectm/"
    echo "$PMSUM" > "$OWN/projectm.version"
fi
ls -l "$OWN"/bin/libprojectM*.dll
objdump -p "$OWN/bin/libprojectM-4.dll" > "$WORK/pm-exports.txt"          # into a file first: a search that stops at the first find would cut the listing off and look like a failure
grep "projectm_opengl_render_frame_fbo" "$WORK/pm-exports.txt" >/dev/null || { echo "::error::this projectM lacks projectm_opengl_render_frame_fbo (Mewsic's change is missing)"; exit 1; }
grep "projectm_load_preset_data" "$WORK/pm-exports.txt" >/dev/null || { echo "::error::this projectM lacks projectm_load_preset_data"; exit 1; }
cp "$PMTAR" "$SRC/"

mv "$SRC/SOURCES.txt.new" "$SRC/SOURCES.txt"
say "done"; cat "$SRC/SOURCES.txt"; du -sh "$OWN/bin" "$OWN/lib"
