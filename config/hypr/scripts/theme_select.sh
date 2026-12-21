#!/usr/bin/env bash
# Historical keybinding entry point; dispatch only to the current compositor.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
[[ "$config_home" == /* ]] || {
  printf 'Awtarchy theme select: expected absolute XDG_CONFIG_HOME\n' >&2
  exit 1
}
for directory in "$config_home" "$config_home/awtarchy" "$config_home/awtarchy/scripts"; do
  [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || {
    printf 'Awtarchy theme select: missing or unsafe shared scripts directory: %s\n' "$directory" >&2
    exit 1
  }
done
helper="$config_home/awtarchy/scripts/theme_select.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
  printf 'Awtarchy theme select: missing or unsafe shared theme select helper: %s\n' "$helper" >&2
  exit 1
}
exec bash "$helper" "$@"
