#!/usr/bin/env bash
# Umbriel-only idle transitions using secure Quickshell WlSessionLock.
set -euo pipefail

[[ "${XDG_CURRENT_DESKTOP,,}" == umbriel && -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'An active Umbriel session is required\n' >&2
    exit 1
}
config="${XDG_CONFIG_HOME:-$HOME/.config}"
trial="$config/umbriel/awtarchy/scripts"
lock="${AWTARCHY_UMBRIEL_LOCK_SCRIPT:-$trial/lock.sh}"
inhibitor="${AWTARCHY_UMBRIEL_INHIBITOR_SCRIPT:-$config/awtarchy/scripts/idle_inhibitor_global.sh}"
obs="${AWTARCHY_UMBRIEL_OBS_SCRIPT:-$config/awtarchy/scripts/obs_output_active.sh}"
umbriel="${AWTARCHY_UMBRIEL_BIN:-umbriel}"
systemctl="${AWTARCHY_UMBRIEL_SYSTEMCTL:-systemctl}"

media_guard="${AWTARCHY_UMBRIEL_MEDIA_GUARD:-$config/awtarchy/scripts/idle_media_guard.py}"
ai_guard="${AWTARCHY_UMBRIEL_AI_GUARD:-$config/awtarchy/scripts/ai_activity_guard.py}"

# Guards other than the manual idle inhibitor. The display power-off action
# may proceed under the manual inhibitor alone only when these active-media
# protections are also clear (issue #70).
other_guard_reason() {
    # Shared OBS detector checks real recording/streaming/replay activity,
    # not merely whether OBS is open. No Hyprland files or IPC required.
    # Issue #108: fail closed like the media guard — a missing or symlinked
    # detector defers suspend instead of silently clearing. Issue #86: rc 2
    # (OBS running but activity unverifiable) also defers; only a definitive
    # inactive verdict (rc 1) lets the chain continue.
    local obs_rc=0
    if [[ ! -f "$obs" || -L "$obs" ]]; then
        printf 'idle OBS guard unavailable\n'
        return 0
    fi
    bash "$obs" obs-active >/dev/null 2>&1 || obs_rc=$?
    case "$obs_rc" in
        0)
            printf 'active OBS output\n'
            return 0
            ;;
        1)
            :
            ;;
        *)
            printf 'idle OBS state unavailable\n'
            return 0
            ;;
    esac
    # Teams for Linux can legitimately hold a systemd inhibitor during a call.
    if command -v systemd-inhibit >/dev/null 2>&1 &&
       systemd-inhibit --list --no-pager 2>/dev/null |
           grep -Eqi '(teams[-_ ]?for[-_ ]?linux|Microsoft Teams)'; then
        printf 'Teams inhibitor\n'
        return 0
    fi
    # Explicitly protect windowed/Xwayland games and visible video even when
    # the application did not acquire a native Wayland idle inhibitor.
    local media_reason rc=0
    if [[ ! -f "$media_guard" || -L "$media_guard" ]]; then
        printf 'idle media guard unavailable\n'
        return 0
    fi
    media_reason="$(python3 "$media_guard" umbriel)" || rc=$?
    case "$rc" in
        0) printf '%s\n' "$media_reason"; return 0 ;;
        1) return 1 ;;
        *) printf 'idle media state unavailable\n'; return 0 ;;
    esac
}

# Issue #80: suspend-only AI activity guard. A local backend reporting active
# work (or an unverifiable probe state) defers automatic suspend; a running,
# listening or model-resident backend alone does not. Deliberately kept out of
# guard_reason/other_guard_reason so display power-off, session lock and the
# four-hour safety stay independent, and no logind lock is taken, so explicit
# user sleep/shutdown decisions are never delayed or refused.
ai_guard_reason() {
    if [[ ! -f "$ai_guard" || -L "$ai_guard" ]]; then
        # Feature not staged on this system; normal idle policy applies.
        return 1
    fi
    local reason rc=0
    reason="$(python3 "$ai_guard" check)" || rc=$?
    case "$rc" in
        0) printf 'AI sleep guard: %s\n' "$reason"; return 0 ;;
        1) return 1 ;;
        *) printf 'AI sleep guard unavailable\n'; return 0 ;;
    esac
}

suspend_guard_reason() {
    other_guard_reason && return 0
    ai_guard_reason
}

guard_reason() {
    # Keep Awake and Always Awake from the existing Awtarchy bar apply in Umbriel.
    if [[ -f "$inhibitor" ]] &&
       bash "$inhibitor" is-active >/dev/null 2>&1; then
        printf 'manual idle inhibitor\n'
        return 0
    fi
    other_guard_reason
}

# Issue #70: persistent "Allow screen timeout while idle inhibitor is on"
# preference owned by the shared idle inhibitor backend. Only an explicit "on"
# opts in; a missing backend or malformed state fails closed.
display_timeout_allowed() {
    [[ -f "$inhibitor" ]] || return 1
    [[ "$(bash "$inhibitor" display-timeout 2>/dev/null || true)" == "on" ]]
}

# Hardened manual-inhibitor verdict for automatic suspend: an intentionally
# inactive inhibitor ("off") is the only state that may proceed. An active or
# unverifiable state fails closed instead of being mistaken for permission.
manual_guard_state() {
    if [[ ! -f "$inhibitor" ]]; then
        printf 'unavailable\n'
        return 0
    fi
    local state
    state="$(bash "$inhibitor" guard-state 2>/dev/null)" || state=''
    state="${state//[[:space:]]/}"
    case "$state" in
        keep-awake|always-awake|off)
            printf '%s\n' "$state"
            ;;
        *)
            printf 'unavailable\n'
            ;;
    esac
    return 0
}

# Timestamped journal forensics for idle-safety decisions. Best effort only;
# logging must never change a guard decision.
idle_journal() {
    local message="${1:-}"
    [[ -n "$message" ]] || return 0
    if command -v systemd-cat >/dev/null 2>&1; then
        printf '%s\n' "$message" |
            systemd-cat --identifier=awtarchy-idle 2>/dev/null || true
    fi
}

output_power() {
    local target="$1" answer
    # Umbriel IPC indicates success through its exit status, with empty stdout.
    # DPMS does not disable outputs or reassign their workspaces.
    case "$target" in off) "$umbriel" msg dpms-off ;; on) "$umbriel" msg dpms-on ;; *) return 2 ;; esac
}

idle_policy_ipc() {
    timeout 2 qs -c awtarchy-umbriel ipc call idlepolicy "$1" 2>/dev/null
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
            # Issue #70: the manual inhibitor alone can be bypassed for display
            # power-off when the user explicitly allowed the screen timeout;
            # system idle sleep stays inhibited. Active OBS, Teams, game or
            # video protection still defers display power-off.
            if [[ "$reason" == 'manual idle inhibitor' ]] &&
               display_timeout_allowed; then
                if other_reason="$(other_guard_reason)"; then
                    printf 'Display power-off deferred: %s\n' "$other_reason"
                    exit 0
                fi
                printf 'Display timeout allowed while inhibitor active; powering off displays\n'
            else
                printf 'Display power-off deferred: %s\n' "$reason"
                exit 0
            fi
        fi
        # Never turn displays off without verifying the secure Quickshell lock.
        bash "$lock" lock && output_power off
        ;;
    dpms-on|resume)
        output_power on
        ;;
    cancel-suspend)
        idle_policy_ipc cancelSuspend >/dev/null || true
        ;;
    suspend|retry-suspend)
        retry=false
        [[ "${1:-}" != retry-suspend ]] || retry=true
        if $retry && [[ "$(idle_policy_ipc canRetry || true)" != true ]]; then
            exit 76
        fi
        # Automatic suspend requires positive confirmation that the manual
        # inhibitor is intentionally off. An active or unverifiable state
        # fails closed; a failed check is never treated as permission.
        manual_state="$(manual_guard_state)"
        if [[ "$manual_state" != off ]]; then
            if [[ "$manual_state" == unavailable ]]; then
                printf 'Idle suspend deferred: idle inhibitor state unavailable\n'
            else
                printf 'Idle suspend deferred: manual idle inhibitor (%s)\n' "$manual_state"
            fi
            $retry || idle_journal "idle suspend deferred: manual inhibitor state=$manual_state"
            if $retry; then exit 75; fi
            # The normal swayidle callback must return immediately; the shell
            # rechecks only while its independent native idle monitor is idle.
            idle_policy_ipc deferSuspend >/dev/null || true
            exit 0
        fi
        if reason="$(suspend_guard_reason)"; then
            printf 'Idle suspend deferred: %s\n' "$reason"
            $retry || idle_journal "idle suspend deferred: $reason"
            if $retry; then exit 75; fi
            idle_policy_ipc deferSuspend >/dev/null || true
            exit 0
        fi
        $retry || idle_journal 'idle suspend proceeding: inhibitor confirmed off, no other guards'
        bash "$lock" lock || {
            printf 'Refusing to suspend without verified Quickshell session lock\n' >&2
            idle_journal 'idle suspend aborted: secure lock failed'
            exit 1
        }
        # Revalidate after the potentially slow secure-lock step. A retry must
        # not suspend after activity resumes or the desktop is restarted, and
        # the first attempt must not suspend if the inhibitor became active
        # while locking.
        if $retry; then
            [[ "$(idle_policy_ipc canRetry || true)" == true ]] || exit 76
        fi
        manual_state="$(manual_guard_state)"
        if [[ "$manual_state" != off ]]; then
            if [[ "$manual_state" == unavailable ]]; then
                printf 'Idle suspend aborted after lock: idle inhibitor state unavailable\n'
            else
                printf 'Idle suspend aborted after lock: manual idle inhibitor (%s)\n' "$manual_state"
            fi
            idle_journal "idle suspend aborted after lock: manual inhibitor state=$manual_state"
            if $retry; then exit 75; fi
            exit 0
        fi
        if reason="$(suspend_guard_reason)"; then
            printf 'Idle suspend aborted after lock: %s\n' "$reason"
            idle_journal "idle suspend aborted after lock: $reason"
            if $retry; then exit 75; fi
            exit 0
        fi
        if $retry; then
            [[ "$(idle_policy_ipc canRetry || true)" == true ]] || exit 76
        fi
        # Do not use -i or --force: respect logind sleep inhibitors.
        # Nonblocking avoids stalling swayidle -w before-sleep event handling.
        idle_journal 'idle suspend: requesting system suspend'
        "$systemctl" --no-block suspend
        ;;
    protected-safety)
        # Input-only four-hour notification. Do not treat unknown guard
        # state as permission to power off, and never suspend here.
        [[ "$(idle_policy_ipc safetyIdle || true)" == true ]] || exit 76
        if [[ -f "$inhibitor" ]] && bash "$inhibitor" is-always-awake >/dev/null 2>&1; then
            exit 76
        fi
        reason="$(guard_reason)" || exit 76
        case "$reason" in
            'manual idle inhibitor'|'active OBS output'|'Teams inhibitor'|'game active'|'visible video playback active') ;;
            *) exit 76 ;;
        esac
        bash "$lock" lock || exit 1
        [[ "$(idle_policy_ipc safetyIdle || true)" == true ]] || exit 76
        if [[ -f "$inhibitor" ]] && bash "$inhibitor" is-always-awake >/dev/null 2>&1; then
            exit 76
        fi
        output_power off
        ;;
    pre-sleep)
        # Lock even for an external/manual system sleep request. The journal
        # entry distinguishes external sleep requests from idle-action ones.
        idle_journal 'sleep transition: locking session for system sleep request'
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
        printf 'Usage: idle-action.sh lock|dpms-off|dpms-on|resume|suspend|retry-suspend|cancel-suspend|protected-safety|pre-sleep|check\n' >&2
        exit 2
        ;;
esac
