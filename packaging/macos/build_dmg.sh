#!/bin/sh
# Build the .dmg from the SageBox.app that PyInstaller wrote.
#
#   packaging/macos/build_dmg.sh <version> [dist-dir]
#
# Output: <dist-dir>/SageBox-<version>-macos-arm64.dmg, a disk image with the app and a link to /Applications to drag it onto.
# The app is not signed or notarized yet (docs/packaging.md); the dmg is the one thing that needs hdiutil, so this runs on macOS.
set -eu

version="${1:?usage: build_dmg.sh <version> [dist-dir]}"
dist="${2:-dist}"

[ -d "$dist/SageBox.app" ] || { echo "build_dmg: $dist/SageBox.app is missing; run PyInstaller first" >&2; exit 1; }

stage="$(mktemp -d)"
trap 'rm -rf "$stage"' EXIT
cp -R "$dist/SageBox.app" "$stage/"
ln -s /Applications "$stage/Applications"

out="$dist/SageBox-${version}-macos-arm64.dmg"
rm -f "$out"
hdiutil create -volname "SageBox $version" -srcfolder "$stage" -ov -format UDZO "$out"
echo "$out"
