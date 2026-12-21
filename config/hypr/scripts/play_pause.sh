#!/usr/bin/env bash
# Legacy Hyprland entrypoint. The compositor-neutral player routing is shared
# by Hyprland, Sway and Umbriel under ~/.config/awtarchy/scripts/.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
[[ "$config_home" == /* ]] || {
  printf 'Awtarchy play/pause: expected absolute XDG_CONFIG_HOME\n' >&2
  exit 1
}
for directory in "$config_home" "$config_home/awtarchy" "$config_home/awtarchy/scripts"; do
  [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || {
    printf 'Awtarchy play/pause: missing or unsafe shared scripts directory: %s\n' "$directory" >&2
    exit 1
  }
done
helper="$config_home/awtarchy/scripts/play_pause.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
  printf 'Awtarchy play/pause: missing or unsafe shared play/pause helper: %s\n' "$helper" >&2
  exit 1
}
exec bash "$helper" hyprland
