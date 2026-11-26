#!/usr/bin/env bash
# Native Sway cursor selector; shared settings are managed without Hyprland.
set -euo pipefail
script="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/cursor-theme.py"
[[ -f "$script" && ! -L "$script" ]] || {
    printf 'Sway cursor backend missing or unsafe\n' >&2
    exit 1
}
python3 "$script" "$@"
