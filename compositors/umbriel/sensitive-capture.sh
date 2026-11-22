#!/usr/bin/env bash
# Umbriel Quickshell VPN privacy gate.
# Umbriel block_capture protects application views, not layer-shell surfaces.
# This gate MUST NOT report success for a layer-shell VPN panel until the
# compositor provides a verified capture-exclusion mechanism for that surface.
set -euo pipefail

if [[ $# -ne 2 || "$1" != network || ( "$2" != lock && "$2" != unlock ) ]]; then
    printf 'Usage: sensitive-capture.sh network lock|unlock\n' >&2
    exit 2
fi

desktop="${XDG_CURRENT_DESKTOP:-}"
if [[ "${desktop,,}" != umbriel || -z "${WAYLAND_DISPLAY:-}" ]]; then
    printf 'Umbriel VPN privacy gate requires an active Umbriel Wayland session.\n' >&2
    exit 1
fi

if [[ "$2" == unlock ]]; then
    # No privacy lock was ever granted by this backend. Do not issue an
    # unsupported or cross-compositor unprotect request on close/startup.
    exit 0
fi

printf 'Umbriel cannot currently exclude Quickshell layer-shell VPN panels from screenshots or screen shares. VPN panel stays closed.\n' >&2
exit 1
