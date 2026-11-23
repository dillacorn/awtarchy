#!/usr/bin/env bash
# Share Awtarchy's saved UI settings, with Umbriel-specific shell lifecycle.
set -euo pipefail
config="${XDG_CONFIG_HOME:-$HOME/.config}"
shared="$config/awtarchy/scripts/quickshell_application_state.sh"
manager="$config/umbriel/awtarchy/scripts/quickshell.sh"
[[ -f "$shared" && ! -L "$shared" && -f "$manager" && ! -L "$manager" ]] || {
    printf 'Umbriel: shared state backend missing or linked\n' >&2; exit 1;
}
HYPR_QUICKSHELL_SCRIPT="$manager" bash "$shared" "$@"
