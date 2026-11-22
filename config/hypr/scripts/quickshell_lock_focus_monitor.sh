#!/usr/bin/env bash
# Resolve the focused output before acquiring Quickshell's secure session lock.
# Advisory UI preference only; lock security never depends on this IPC query.
set -euo pipefail

[[ $# -eq 0 ]] || { printf 'Unexpected lock monitor arguments\n' >&2; exit 2; }
[[ -n "${WAYLAND_DISPLAY:-}" ]] || exit 1

desktop="${XDG_CURRENT_DESKTOP:-}"
case "${desktop,,}" in
    sway)
        [[ -n "${SWAYSOCK:-}" ]] || exit 1
        command -v swaymsg >/dev/null 2>&1 || exit 1
        output_json="$(swaymsg -r -t get_outputs)"
        ;;
    umbriel)
        command -v umbriel >/dev/null 2>&1 || exit 1
        output_json="$(umbriel outputs --json)"
        ;;
    *)
        exit 0
        ;;
esac

# Require an unambiguous, active focused output. Missing focus is handled by
# the locker itself, never by choosing a different compositor or unlocking.
monitor="$(jq -er '
    if type != "array" then empty
    else [ .[] | select(.focused == true and
                        (.active // true) != false and
                        (.enabled // true) != false) |
           .name | select(type == "string") ]
        | if length == 1 then .[0] else empty end
    end
' <<<"$output_json")" || exit 1

[[ "$monitor" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || exit 1
printf '%s\n' "$monitor"
