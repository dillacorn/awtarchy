#!/usr/bin/env bash
# Sway Quickshell VPN privacy gate. Sway has no tested layer-shell
# capture-exclusion mechanism, so every lock request MUST fail closed.
set -euo pipefail

if [[ $# -ne 2 || "$1" != network || ( "$2" != lock && "$2" != unlock ) ]]; then
    printf 'Usage: sensitive-capture.sh network lock|unlock\n' >&2
    exit 2
fi

desktop="\${XDG_CURRENT_DESKTOP:-}"
if [[ "\${desktop,,}" != sway || -z "\${WAYLAND_DISPLAY:-}" ]]; then
    printf 'Sway VPN privacy gate requires an active Sway Wayland session.\n' >&2
    exit 1
fi

if [[ "$2" == unlock ]]; then
    # This backend never grants a privacy lock. The Quickshell startup
    # cleanup can safely succeed without issuing an unsupported unprotect.
    exit 0
fi

printf 'Sway cannot currently exclude Quickshell layer-shell VPN panels from screenshots or screen shares. VPN panel stays closed.\n' >&2
exit 1
