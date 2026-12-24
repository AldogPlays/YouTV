#!/usr/bin/env bash
set -euo pipefail
profile=$(mktemp -d)
trap 'rm -rf -- "$profile"' EXIT
unset WAYLAND_DISPLAY DBUS_SESSION_BUS_ADDRESS
unset YOUTV_BROADCASTER YOUTV_TEST_FEED YOUTV_TEST_DATA
export YOUTV_PRIVATE="$profile/private" YOUTV_PORT=9911
export HOME="$profile" XDG_CACHE_HOME="$profile/cache" XDG_DATA_HOME="$profile/data"
export XDG_CONFIG_HOME="$profile/config" XDG_RUNTIME_DIR="$profile"
export GDK_BACKEND=x11 GDK_SCALE=1 GDK_DPI_SCALE=1 GTK_THEME=Adwaita LIBGL_ALWAYS_SOFTWARE=1
export GST_PLUGIN_SYSTEM_PATH_1_0="$UI_GST" NO_AT_BRIDGE=1
export GIO_EXTRA_MODULES="${UI_TLS_MODULES:?use nix develop}" FONTCONFIG_FILE="${UI_FONTS:?use nix develop}"
PYTHONPATH=src xvfb-run -a -s '-screen 0 1440x1000x24 -dpi 96 -nolisten tcp' python3 -B -m smoke.ui "$@"
