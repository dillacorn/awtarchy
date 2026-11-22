#!/usr/bin/env bash
# Umbriel-only idle transitions using secure Quickshell WlSessionLock.
set -euo pipefail

[[ "${XDG_CURRENT_DESKTOP,,}" == umbriel && -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'An active Umbriel session is required\n' >&2
    exit 1
}
config="${XDG_CONFIG_HOME:-$HOME/.config}"
trial="$config/umbriel/awtarchy"
lock="${AWTARCHY_UMBRIEL_LOCK_SCRIPT:-$trial/lock.sh}"
inhibitor="${AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT:-$config/hypr/scripts/idle_inhibitor_global.sh}"
obs="${AWTARCHY_UMBRIEL_OBS_SCRIPT:-$config/hypr/scripts/hypridle_action.sh}"
video="${AWTARCHY_UMBRIEL_VIDEO_SCRIPT:-$config/awtarchy/scripts/video_activity.py}"
umbriel="${AWTARCHY_UMBRIEL_BIN:-umbriel}"
systemctl="${AWTARCHY_UMBRIEL_SYSTEMCTL:-systemctl}"

guard_reason() {
    # Keep Awake and Always Awake from the existing Awtarchy bar apply in Umbriel.
    if [[ -f "$inhibitor" ]] &&
       bash "$inhibitor" is-active >/dev/null 2>&1; then
        printf 'manual idle inhibitor\n'
        return 0
    fi
    # Shared OBS detector checks real recording/streaming/replay activity,
    # not merely whether OBS is open. It does not require Hyprland IPC.
    if [[ -f "$obs" ]] && bash "$obs" obs-active >/dev/null 2>&1; then
        printf 'active OBS output\n'
        return 0
    fi
    # Firefox and some other players route wake locks through a desktop
    # portal instead of Wayland idle-inhibit. Check real playing video on a
    # visible Umbriel window only at timeout, not through a polling daemon.
    if [[ -f "$video" && ! -L "$video" ]] &&
       python3 "$video" >/dev/null 2>&1; then
        printf 'visible video playback\n'
        return 0
    fi
    # Teams for Linux can legitimately hold a systemd inhibitor during a call.
    if command -v systemd-inhibit >/dev/null 2>&1 &&
       systemd-inhibit --list --no-pager 2>/dev/null |
           grep -Eqi '(teams[-_ ]?for[-_ ]?linux|Microsoft Teams)'; then
        printf 'Teams inhibitor\n'
        return 0
    fi
    return 1
}

output_power() {
    local target="$1" answer
    # Umbriel IPC indicates success through its exit status, with empty stdout.
    # DPMS does not disable outputs or reassign their workspaces.
    case "$target" in off) "$umbriel" msg dpms-off ;; on) "$umbriel" msg dpms-on ;; *) return 2 ;; esac
}

case "${1:-}" in
    lock)
        if reason="$(guard_reason)"; then
            printf 'Idle lock deferred: %s\n' "$reason"
            exit 0
        fi
        bash "$lock" lock
        ;;
    dpms-off)
        if reason="$(guard_reason)"; then
            printf 'Display power-off deferred: %s\n' "$reason"
            exit 0
        fi
        # Never turn displays off without verifying the secure Quickshell lock.
        bash "$lock" lock && output_power off
        ;;
    dpms-on|resume)
        output_power on
        ;;
    suspend)
        if reason="$(guard_reason)"; then
            printf 'Idle suspend deferred: %s\n' "$reason"
            exit 0
        fi
        bash "$lock" lock || {
            printf 'Refusing to suspend without verified Quickshell session lock\n' >&2
            exit 1
        }
        # Do not use -i or --force: respect logind sleep inhibitors.
        # Nonblocking avoids stalling swayidle -w before-sleep event handling.
        "$systemctl" --no-block suspend
        ;;
    pre-sleep)
        # Lock even for an external/manual system sleep request.
        bash "$lock" lock
        ;;
    check)
        if reason="$(guard_reason)"; then
            printf 'protected: %s\n' "$reason"
        else
            printf 'eligible (subject to native Umbriel idle inhibitors)\n'
        fi
        ;;
    *)
        printf 'Usage: idle-action.sh lock|dpms-off|dpms-on|resume|suspend|pre-sleep|check\n' >&2
        exit 2
        ;;
esac
