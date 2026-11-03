#!/bin/sh
# Starts SageBox from /opt/sagebox (the .deb) or from an AppImage. See docs/packaging.md.
#
# Chromium's sandbox needs unprivileged user namespaces. Ubuntu 24.04 restricts them with AppArmor, and without them the web
# view cannot start. SageBox shows only its own page from 127.0.0.1, so in that one case the sandbox is switched off rather
# than the app failing to open; set SAGEBOX_KEEP_SANDBOX=1 to refuse that.
here="$(dirname "$(readlink -f "$0")")"
if [ -z "$SAGEBOX_KEEP_SANDBOX" ] && [ "$(sysctl -n kernel.apparmor_restrict_unprivileged_userns 2>/dev/null)" = "1" ]; then
    export QTWEBENGINE_DISABLE_SANDBOX=1
fi
exec "$here/SageBox" "$@"
