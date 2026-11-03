#!/bin/sh
# Build the .deb from the PyInstaller output.
#
#   packaging/linux/build_deb.sh <version> [dist-dir]
#
# <version> is the release version, for example 0.1.0-alpha.1. Debian sorts a pre-release before the release with a tilde, so
# the package version is 0.1.0~alpha.1; the file keeps the plain version. Needs dpkg-deb. Output: <dist-dir>/sagebox_<version>_amd64.deb
set -eu

version="${1:?usage: build_deb.sh <version> [dist-dir]}"
dist="${2:-dist}"
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
deb_version="$(printf '%s' "$version" | sed 's/-/~/')"
stage="$dist/deb/sagebox_${version}_amd64"

[ -x "$dist/SageBox/SageBox" ] || { echo "build_deb: $dist/SageBox/SageBox is missing; run PyInstaller first" >&2; exit 1; }

rm -rf "$stage"
install -d "$stage/DEBIAN" "$stage/opt/sagebox" "$stage/usr/bin" "$stage/usr/share/applications" \
    "$stage/usr/share/icons/hicolor/512x512/apps" "$stage/usr/share/doc/sagebox"
cp -a "$dist/SageBox/." "$stage/opt/sagebox/"
install -m 755 "$here/sagebox.sh" "$stage/opt/sagebox/sagebox"
ln -s /opt/sagebox/sagebox "$stage/usr/bin/sagebox"
install -m 644 "$here/sagebox.desktop" "$stage/usr/share/applications/sagebox.desktop"
install -m 644 "$root/packaging/icons/sagebox.png" "$stage/usr/share/icons/hicolor/512x512/apps/sagebox.png"
install -m 644 "$root/LICENSE" "$stage/usr/share/doc/sagebox/copyright"

installed_size="$(du -sk "$stage" | cut -f1)"
cat > "$stage/DEBIAN/control" <<EOF
Package: sagebox
Version: ${deb_version}
Section: net
Priority: optional
Architecture: amd64
Installed-Size: ${installed_size}
Maintainer: WireSage <sir.jeff.nasseri@gmail.com>
Homepage: https://github.com/wiresage/sagebox
Depends: libc6 (>= 2.34), libgl1, libegl1, libglib2.0-0, libnss3, libnspr4, libdbus-1-3, libfontconfig1, libxkbcommon0, libxkbcommon-x11-0, libx11-xcb1, libxcomposite1, libxdamage1, libxrandr2, libxtst6, libxi6, libxcursor1, libxfixes3, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0, libxcb-xkb1, libxkbfile1, libxcb-randr0, libxcb-sync1, libxcb-xfixes0, libxcb-shm0, libxrender1, libxext6, libasound2 | libasound2t64, libcups2 | libcups2t64
Description: AI-native desktop manager for MikroTik RouterOS
 SageBox does what WinBox does for everyday work and adds a built-in assistant, views the
 assistant generates, many routers in one window, and a change workflow with preview,
 approval, RouterOS Safe Mode and history. Secrets stay in the OS keychain.
EOF

out="$dist/sagebox_${version}_amd64.deb"
dpkg-deb --root-owner-group --build "$stage" "$out"
echo "$out"
