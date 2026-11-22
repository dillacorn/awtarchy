#!/usr/bin/env bash
# Legacy Hyprland entrypoint. The compositor-neutral implementation is shared
# by Hyprland, Sway and Umbriel under ~/.config/awtarchy/scripts/.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
[[ "$config_home" == /* ]] || {
    printf 'Awtarchy volume: expected absolute XDG_CONFIG_HOME\n' >&2
    exit 1
}
for directory in "$config_home" "$config_home/awtarchy" "$config_home/awtarchy/scripts"; do
    [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || {
        printf 'Awtarchy volume: missing or unsafe shared scripts directory: %s\n' "$directory" >&2
        exit 1
    }
done
helper="$config_home/awtarchy/scripts/quickshell_volume.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
    printf 'Awtarchy volume: missing or unsafe shared volume helper: %s\n' "$helper" >&2
    exit 1
}
bash "$helper" "$@"
