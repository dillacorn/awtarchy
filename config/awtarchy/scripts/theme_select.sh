#!/usr/bin/env bash
# Open or toggle the current compositor's native Awtarchy theme manager.
set -euo pipefail
config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
desktop="${XDG_CURRENT_DESKTOP:-}"
[[ -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'Themes requires an active Wayland session.\n' >&2
    exit 1
}
method=toggle
case "${1:-}" in
    "") ;;
    --open) method=open ;;
    *) printf 'Usage: theme_select.sh [--open]\n' >&2; exit 2 ;;
esac
[[ $# -le 1 ]] || exit 2
case "${desktop,,}" in
    hyprland*) instance=awtarchy; manager="$config_home/hypr/scripts/quickshell.sh" ;;
    sway) instance=awtarchy-sway; manager="$config_home/sway/awtarchy/scripts/quickshell.sh" ;;
    umbriel) instance=awtarchy-umbriel; manager="$config_home/umbriel/awtarchy/scripts/quickshell.sh" ;;
    *) printf 'Unsupported active compositor: %s\n' "$desktop" >&2; exit 1 ;;
esac
ping() {
    [[ "$(qs -c "$instance" ipc call control ping 2>/dev/null)" == ok ]]
}
if ! ping; then
    [[ -f "$manager" && ! -L "$manager" ]] || {
        printf 'Theme manager unavailable for %s\n' "$desktop" >&2
        exit 1
    }
    bash "$manager" start >/dev/null
    ping || { printf 'Theme manager IPC unavailable.\n' >&2; exit 1; }
fi
response="$(qs -c "$instance" ipc call themes "$method" 2>&1)" || {
    printf '%s\n' "$response" >&2
    exit 1
}
case "$response" in
    *"Target not found."*|*"Function not found."*|*"Too few arguments."*|*"Too many arguments."*)
        printf '%s\n' "$response" >&2
        exit 1 ;;
esac
[[ -z "$response" ]] || printf '%s\n' "$response"
