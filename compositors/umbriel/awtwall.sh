#!/usr/bin/env bash
# Native compositor entrypoint retained for existing keybindings.
# Executable selection belongs to the shared Awtarchy helper.
set -euo pipefail
shared="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/awtwall.sh"
if [[ ! -f "$shared" || -L "$shared" || ! -O "$shared" ]]; then
    printf 'Missing or unsafe shared Awtwall launcher: %s\n' "$shared" >&2
    false
fi
bash "$shared" "$@"
