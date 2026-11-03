#!/bin/sh
# Build the AppImage from the PyInstaller output.
#
#   packaging/linux/build_appimage.sh <version> <appimagetool> [dist-dir]
#
# <appimagetool> is the path of appimagetool-x86_64.AppImage (CI downloads a pinned version and checks its SHA-256). It is run with
# --appimage-extract-and-run, so FUSE is not needed. Output: <dist-dir>/SageBox-<version>-linux-x86_64.AppImage
set -eu

version="${1:?usage: build_appimage.sh <version> <appimagetool> [dist-dir]}"
tool="${2:?usage: build_appimage.sh <version> <appimagetool> [dist-dir]}"
dist="${3:-dist}"
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here/../.." && pwd)"
appdir="$dist/SageBox.AppDir"

[ -x "$dist/SageBox/SageBox" ] || { echo "build_appimage: $dist/SageBox/SageBox is missing; run PyInstaller first" >&2; exit 1; }

rm -rf "$appdir"
install -d "$appdir/usr/lib"
cp -a "$dist/SageBox" "$appdir/usr/lib/sagebox"
install -m 755 "$here/sagebox.sh" "$appdir/usr/lib/sagebox/sagebox"
cat > "$appdir/AppRun" <<'EOF'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
exec "$here/usr/lib/sagebox/sagebox" "$@"
EOF
chmod 755 "$appdir/AppRun"
install -m 644 "$here/sagebox.desktop" "$appdir/sagebox.desktop"
install -m 644 "$root/packaging/icons/sagebox.png" "$appdir/sagebox.png"

out="$dist/SageBox-${version}-linux-x86_64.AppImage"
ARCH=x86_64 "$tool" --appimage-extract-and-run "$appdir" "$out"
echo "$out"
