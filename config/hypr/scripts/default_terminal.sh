#!/usr/bin/env bash
# Compatibility entrypoint. The shared Foot helper is the canonical source.
set -euo pipefail

config_home="${XDG_CONFIG_HOME:-$HOME/.config}"
[[ "$config_home" == /* ]] || {
  printf 'Awtarchy terminal: expected absolute XDG_CONFIG_HOME\n' >&2
  exit 1
}
for directory in "$config_home" "$config_home/awtarchy" "$config_home/awtarchy/scripts"; do
  [[ -d "$directory" && ! -L "$directory" && -O "$directory" ]] || {
    printf 'Awtarchy terminal: missing or unsafe shared scripts directory: %s\n' "$directory" >&2
    exit 1
  }
done
helper="$config_home/awtarchy/scripts/default_terminal.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
  printf 'Awtarchy terminal: missing or unsafe shared terminal helper: %s\n' "$helper" >&2
  exit 1
}
exec bash "$helper" "$@"
