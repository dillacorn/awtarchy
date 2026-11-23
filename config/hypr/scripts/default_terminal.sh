#!/usr/bin/env bash
# Compatibility entrypoint. The shared Foot helper is the canonical source.
set -euo pipefail
helper="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/default_terminal.sh"
if [[ ! -f "$helper" || -L "$helper" ]]; then
  printf 'Missing safe shared Awtarchy terminal helper: %s\n' "$helper" >&2
  exit 1
fi
exec bash "$helper" "$@"
