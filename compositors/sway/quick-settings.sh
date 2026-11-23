#!/usr/bin/env bash
set -euo pipefail
config="${XDG_CONFIG_HOME:-$HOME/.config}"
bash "$config/sway/awtarchy/scripts/ipc.sh" "quicksettings" "toggle"
