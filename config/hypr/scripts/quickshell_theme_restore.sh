#!/usr/bin/env bash
# Legacy entrypoint for theme restore. Hyprland, Sway and Umbriel now use
# one compositor-aware implementation in ~/.config/awtarchy/scripts/.
set -euo pipefail

helper="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/quickshell_theme_restore.sh"
if [[ ! -f "$helper" || -L "$helper" ]]; then
    printf 'Missing safe shared Awtarchy theme restore helper: %s\n' "$helper" >&2
    exit 1
fi
bash "$helper" "$@"
