#!/bin/bash
# Builds what a release offers for download, into dist/:
#   mewsic-player_<version>_amd64.deb     the package for Ubuntu, Pop!_OS, Mint and Debian
#   mewsic-<version>.tar.xz               the folder version, for everything else (install.sh inside)
#   projectm-4.1.8-for-mewsic-source.tar.xz   the source of the MilkDrop engine that is inside both
# Needs only what a Debian-like system has: dpkg-deb, tar, xz, gzip. Run it from anywhere.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
PKG=mewsic-player; ID=io.github.ednaybers.Mewsic; ARCH=amd64; LIBARCH=x86_64-linux-gnu
VER="$(sed -n 's/^VERSION = "\(.*\)"/\1/p' mew/config.py)"
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct 2>/dev/null || date +%s)}"        # the same files give the same package
STAMP="@$SOURCE_DATE_EPOCH"
D="$(mktemp -d)"; trap 'chmod -R u+w "$D"; find "$D" -mindepth 1 -delete; rmdir "$D"' EXIT
mkdir -p dist
grep -q "<release version=\"$VER\"" packaging/$ID.metainfo.xml || { echo "packaging/$ID.metainfo.xml has no entry for $VER"; exit 1; }
grep -q "^## $VER\b" CHANGELOG.md || { echo "CHANGELOG.md has no entry for $VER"; exit 1; }

# ---- the package
P="$D/deb"; S="$P/usr/share/$PKG"
install -d "$P/DEBIAN" "$P/usr/bin" "$S" "$P/usr/lib/$LIBARCH/$PKG" "$P/usr/share/applications" "$P/usr/share/metainfo" "$P/usr/share/man/man1" "$P/usr/share/doc/$PKG" "$P/usr/share/python3/runtime.d"
cp -r mewsic.py mew art "$S/"
find "$S" -name __pycache__ -prune -exec rm -r {} +
mv "$S/art/fonts/OFL-license.txt" "$P/usr/share/doc/$PKG/"
tar -xJf presets/milkdrop-presets.tar.xz -C "$S"
install -m 644 lib/libprojectM-4.so lib/libprojectM-4-gles.so lib/libgtk4-layer-shell.so.0 "$P/usr/lib/$LIBARCH/$PKG/"
install -m 755 packaging/mewsic-player.sh "$P/usr/bin/$PKG"
install -m 644 packaging/$ID.desktop "$P/usr/share/applications/"
install -m 644 packaging/$ID.metainfo.xml "$P/usr/share/metainfo/"
install -Dm 644 art/icon.svg "$P/usr/share/icons/hicolor/scalable/apps/$ID.svg"
for s in 48 64 128 256 512; do install -Dm 644 packaging/icons/$s.png "$P/usr/share/icons/hicolor/${s}x$s/apps/$ID.png"; done
gzip -9nc packaging/mewsic-player.1 > "$P/usr/share/man/man1/$PKG.1.gz"
install -m 644 THIRD-PARTY.txt LICENSE lib/LGPL-2.1.txt lib/MIT-gtk4-layer-shell.txt "$P/usr/share/doc/$PKG/"
install -m 644 lib/README.txt "$P/usr/share/doc/$PKG/README.projectM.txt"
cat packaging/copyright > "$P/usr/share/doc/$PKG/copyright"
{ echo "$PKG ($VER) unstable; urgency=medium"; echo; echo "  * See https://github.com/EdNaybers/mewsic/blob/main/CHANGELOG.md"; echo; echo " -- $(sed -n 's/^Maintainer: //p' packaging/control)  $(LC_ALL=C date -u -d "$STAMP" '+%a, %d %b %Y %H:%M:%S +0000')"; } | gzip -9nc > "$P/usr/share/doc/$PKG/changelog.gz"
sed "s/@PKG@/$PKG/g" packaging/rtupdate > "$P/usr/share/python3/runtime.d/$PKG.rtupdate"
for f in postinst prerm; do sed "s/@PKG@/$PKG/g" packaging/$f > "$P/DEBIAN/$f"; chmod 755 "$P/DEBIAN/$f"; done
find "$P" -type d -exec chmod 755 {} +
find "$P/usr" -type f -exec chmod 644 {} +
chmod 755 "$P/usr/bin/$PKG" "$P/usr/share/python3/runtime.d/$PKG.rtupdate"
sed -e "s/@VERSION@/$VER/" -e "s/@SIZE@/$(du -k -s --apparent-size "$P/usr" | cut -f1)/" packaging/control > "$P/DEBIAN/control"
(cd "$P" && find usr -type f -print0 | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums)
find "$P" -exec touch -h -d "$STAMP" {} +
dpkg-deb --root-owner-group -Zxz --build "$P" "dist/${PKG}_${VER}_${ARCH}.deb"

# ---- the folder version
F="$D/mewsic-$VER"; mkdir -p "$F"
cp -r mewsic.py mew art lib presets install.sh uninstall.sh LICENSE THIRD-PARTY.txt README.md GUIDE.md CHANGELOG.md "$F/"
find "$F" -name __pycache__ -prune -exec rm -r {} +
rm "$F"/lib/*-source.tar.xz
find "$F" -exec touch -h -d "$STAMP" {} +
tar --sort=name --owner=0 --group=0 --numeric-owner -cJf "dist/mewsic-$VER.tar.xz" -C "$D" "mewsic-$VER"
cp lib/projectm-4.1.8-for-mewsic-source.tar.xz dist/
(cd dist && sha256sum "${PKG}_${VER}_${ARCH}.deb" "mewsic-$VER.tar.xz" projectm-4.1.8-for-mewsic-source.tar.xz > SHA256SUMS)
ls -l dist
