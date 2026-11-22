#!/usr/bin/env bash
# Native compositor login-sound adapter; preference and audio logic is shared.
set -euo pipefail
helper="${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/login_sound.sh"
[[ -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
    printf "Unavailable shared Awtarchy login sound helper: %s\n" "$helper" >&2
    exit 0
}
bash "$helper" umbriel
