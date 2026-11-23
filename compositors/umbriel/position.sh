#!/usr/bin/env bash
# Umbriel XDG flyout sizes are bound in the rendered Quickshell QML.
# Capture-protected compositor placement is handled separately.
set -euo pipefail
[[ -n "${WAYLAND_DISPLAY:-}" ]] || { printf 'Umbriel Wayland session required\n' >&2; false; }
[[ $# -ge 1 ]] || { printf 'No flyout action\n' >&2; false; }
case "$1" in
    prepare|spawn|resize|resize-compact|clamp|position)
        # Geometry updates stay in QML; never move the focused window here.
        ;;
    *)
        printf 'Unsupported Umbriel flyout positioning action: %s\n' "$1" >&2
        false ;;
esac
