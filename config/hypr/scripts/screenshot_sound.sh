#!/usr/bin/env bash
# Legacy compositor-local entrypoint. The sound settings implementation is
# shared by Hyprland, Sway and Umbriel under ~/.config/awtarchy/scripts/.
set -euo pipefail
helper="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/screenshot_sound.sh"
if [[ ! -f "$helper" || -L "$helper" ]]; then
  printf 'Missing safe shared Awtarchy screenshot sound helper: %s\n' "$helper" >&2
  exit 1
fi
exec bash "$helper" "$@"
