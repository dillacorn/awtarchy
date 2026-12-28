#!/usr/bin/env bash
# Prefer the packaged Awtwall if a user-local binary shadows it.
# The custom user-local executable must remain untouched.
# Release compatibility contract consumed by the Awtarchy updater.
# AWTARCHY_AWTWALL_MIN_VERSION=3.1.1
set -euo pipefail

# Awtarchy terminals use Nerd Font Mono; callers may override the style.
export WALLPICKER_ICONS="${WALLPICKER_ICONS:-nerd}"

if [[ -x /usr/bin/awtwall ]]; then
    /usr/bin/awtwall "$@"
elif command -v awtwall >/dev/null 2>&1; then
    awtwall "$@"
else
    printf 'Awtwall is not installed.\n' >&2
    false
fi
