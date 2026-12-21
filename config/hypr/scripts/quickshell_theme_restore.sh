#!/usr/bin/env bash
# Legacy entrypoint for theme restore. Hyprland, Sway and Umbriel now use
# one compositor-aware implementation in ~/.config/awtarchy/scripts/.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
[[ "$config_home" == /* ]] || {
  printf 'Awtarchy theme restore: expected absolute XDG_CONFIG_HOME\n' >&2
  exit 1
}
for directory in "$config_home" "$config_home/awtarchy" "$config_home/awtarchy/scripts"; do
  [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || {
    printf 'Awtarchy theme restore: missing or unsafe shared scripts directory: %s\n' "$directory" >&2
    exit 1
  }
done
helper="$config_home/awtarchy/scripts/quickshell_theme_restore.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
  printf 'Awtarchy theme restore: missing or unsafe shared theme restore helper: %s\n' "$helper" >&2
  exit 1
}
exec bash "$helper" "$@"
