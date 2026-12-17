#!/usr/bin/env bash
# Historical keybinding entry point; dispatch only to the current compositor.
set -euo pipefail
bash "${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/theme_select.sh" "$@"
