#!/bin/sh
# Rehearse the Linux release build in an Ubuntu 22.04 container, the way the release workflow does it on a runner.
#
#   docker run --rm -v "$PWD:/src:ro" ubuntu:22.04 sh /src/packaging/linux/rehearse.sh [version]
#
# It copies the repository (without .git, node_modules and build output), installs what a runner has, freezes the app, runs the
# frozen self-test, builds the .deb and the AppImage, and installs the .deb with apt to check its dependencies. The web UI and the
# bundled skills must already exist in the source tree (frontend build, scripts/sync_skills.py), because there is no Node here.
set -eu

version="${1:-0.0.0-rehearsal}"
export DEBIAN_FRONTEND=noninteractive

apt-get update -qq
apt-get install -y -qq --no-install-recommends \
    ca-certificates curl binutils dpkg-dev file \
    libgl1 libegl1 libglib2.0-0 libnss3 libnspr4 libdbus-1-3 libfontconfig1 libxkbcommon0 libxkbcommon-x11-0 libx11-xcb1 \
    libxcomposite1 libxdamage1 libxrandr2 libxtst6 libxi6 libxcursor1 libxfixes3 libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
    libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libasound2 libcups2 libxkbfile1 libxcb-randr0 libxcb-sync1 libxcb-xfixes0 libxcb-shm0 libxrender1 libxext6 >/dev/null

mkdir -p /work
tar -C /src --exclude=.git --exclude=.venv --exclude=node_modules --exclude=dist --exclude=build --exclude=__pycache__ -cf - . | tar -C /work -xf -
cd /work

curl -LsSf https://astral.sh/uv/0.13.6/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
export UV_PROJECT_ENVIRONMENT=/opt/venv
export UV_PYTHON=3.12
uv sync --frozen --extra desktop --group packaging

uv run --no-sync python packaging/make_icons.py
uv run --no-sync pyinstaller packaging/sagebox.spec --noconfirm --distpath dist --workpath build/pyi

echo "--- system libraries the bundle still needs (GTK, Wayland and PulseAudio plugins of Qt may be listed; they are optional)"
export LD_LIBRARY_PATH="$PWD/dist/SageBox/_internal:$PWD/dist/SageBox/_internal/PySide6/Qt/lib"
find dist/SageBox -name '*.so*' -o -name QtWebEngineProcess | xargs ldd 2>/dev/null | grep "not found" | sort -u || true
unset LD_LIBRARY_PATH

echo "--- frozen self-test"
dist/SageBox/sagebox-cli self-test --no-sandbox

echo "--- .deb"
sh packaging/linux/build_deb.sh "$version"
dpkg-deb -I "dist/sagebox_${version}_amd64.deb" | head -12
apt-get install -y -qq --no-install-recommends "./dist/sagebox_${version}_amd64.deb" >/dev/null
test -x /usr/bin/sagebox
echo "--- self-test of the installed package"
/opt/sagebox/sagebox-cli self-test --no-sandbox

echo "--- AppImage"
curl -LsSf -o /tmp/appimagetool https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
echo "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0  /tmp/appimagetool" | sha256sum -c -
chmod +x /tmp/appimagetool
sh packaging/linux/build_appimage.sh "$version" /tmp/appimagetool
ls -la dist/*.deb dist/*.AppImage
echo "rehearsal ok"
