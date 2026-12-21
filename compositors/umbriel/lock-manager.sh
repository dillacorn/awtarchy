#!/usr/bin/env bash
# Umbriel private copy of Awtarchy's secure Quickshell lock manager.
# Refuse sleep until WlSessionLock reports secure; never fall back to an insecure lock.

set -euo pipefail
export LC_ALL=C.UTF-8

CONFIG_NAME="awtarchy-lock"
QS_BIN="${QS_BIN:-qs}"
SYSTEMCTL_BIN="${SYSTEMCTL_BIN:-systemctl}"
LOGINCTL_BIN="${LOGINCTL_BIN:-loginctl}"
POLL_INTERVAL="${AWTARCHY_LOCK_POLL_INTERVAL:-0.05}"
CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
LOG_DIR="${CACHE_HOME}/awtarchy"
LOG_FILE="${AWTARCHY_LOCK_LOG:-${LOG_DIR}/lockscreen.log}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
CAPTURE_HELPER="${SCRIPT_DIR}/lock-capture.sh"
# Tell the shared WlSessionLock QML which private compositor capture to clean up.
export AWTARCHY_LOCK_CAPTURE_HELPER="$CAPTURE_HELPER"

usage() {
    cat <<'EOF'
Usage: awtarchy_lock.sh <command>

Commands:
  lock                 Start the dedicated Awtarchy session locker with a fresh capture.
  lock-prepared        Start the locker using only the staged SUPER+P capture.
  status               Print unlocked, starting, or secure.
  wait-secure [secs]   Wait until the compositor confirms the lock is secure.
  hibernate            Lock securely, then hibernate.
  suspend              Lock securely, then suspend.
  stop-test            Stop only a non-secure development lock instance.
EOF
}

need_qs() {
    command -v "$QS_BIN" >/dev/null 2>&1 || {
        printf 'awtarchy_lock.sh: missing command: %s\n' "$QS_BIN" >&2
        return 127
    }
}

ipc_state() {
    local state

    state="$(
        "$QS_BIN" -c "$CONFIG_NAME" ipc call lock state 2>/dev/null |
            tail -n1
    )" || return 1

    case "$state" in
        unlocked|starting|secure)
            printf '%s\n' "$state"
            ;;
        *)
            return 1
            ;;
    esac
}

status_lock() {
    local state

    state="$(ipc_state 2>/dev/null || true)"
    case "$state" in
        unlocked|starting|secure)
            printf '%s\n' "$state"
            ;;
        *)
            printf '%s\n' unlocked
            ;;
    esac
}

cleanup_capture() {
    local capture_dir="$1"

    [[ -n "$capture_dir" && -f "$CAPTURE_HELPER" ]] || return 0
    bash "$CAPTURE_HELPER" cleanup "$capture_dir" >>"$LOG_FILE" 2>&1 || true
}


start_lock() {
    local capture_mode="${1:-fresh}"
    local state capture_dir="" capture_helper="$CAPTURE_HELPER"

    need_qs || return $?

    state="$(status_lock)"
    case "$state" in
        starting|secure)
            return 0
            ;;
    esac

    # Do not carry a synthetic modifier into the managed secure lock.
    local desktop="${XDG_CURRENT_DESKTOP:-}"
    if [[ "${desktop,,}" == umbriel && -f "$SCRIPT_DIR/mouse_modifier.py" &&
          ! -L "$SCRIPT_DIR/mouse_modifier.py" ]]; then
        if ! timeout 12 python3 "$SCRIPT_DIR/mode-control.py" reset-mouse; then
            timeout 5 python3 "$SCRIPT_DIR/mouse_modifier.py" stop || true
            printf "Umbriel mouse mode release needs review; continuing secure lock.\n" >&2
        fi
    fi
    mkdir -p -- "$LOG_DIR"

    if [[ -f "$capture_helper" ]]; then
        case "$capture_mode" in
            fresh)
                capture_dir="$(bash "$capture_helper" prepare 2>>"$LOG_FILE")" || capture_dir=""
                ;;
            prepared)
                capture_dir="$(bash "$capture_helper" consume-prepared 2>>"$LOG_FILE")" || capture_dir=""
                ;;
            *)
                printf 'awtarchy_lock.sh: invalid capture mode: %s\n' "$capture_mode" >&2
                return 2
                ;;
        esac
    fi

    # Snapshot the compositor's active output before the session lock takes
    # over keyboard focus. Failure never prevents the secure lock from starting.
    # The compositor-neutral shared helper is authoritative; the historical
    # Hyprland-tree copy remains a compatibility fallback for installs that
    # have not been re-provisioned yet (issue #107).
    local focus_helper=""
    local focus_candidate
    for focus_candidate in \
        "${XDG_CONFIG_HOME:-$HOME/.config}/awtarchy/scripts/quickshell_lock_focus_monitor.sh" \
        "${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/quickshell_lock_focus_monitor.sh"; do
        if [[ -f "$focus_candidate" && ! -L "$focus_candidate" ]]; then
            focus_helper="$focus_candidate"
            break
        fi
    done
    local preferred_monitor=""
    if [[ -n "$focus_helper" ]]; then
        preferred_monitor="$(timeout 1 bash "$focus_helper" 2>>"$LOG_FILE")" || preferred_monitor=""
    fi
    [[ "$preferred_monitor" =~ ^[A-Za-z0-9._-]{1,128}$ ]] || preferred_monitor=""

    if [[ -n "$capture_dir" ]]; then
        AWTARCHY_LOCK_CAPTURE_DIR="$capture_dir" \
            AWTARCHY_LOCK_PREFERRED_MONITOR="$preferred_monitor" \
            nohup "$QS_BIN" -c "$CONFIG_NAME" >>"$LOG_FILE" 2>&1 &
    else
        env -u AWTARCHY_LOCK_CAPTURE_DIR \
            AWTARCHY_LOCK_PREFERRED_MONITOR="$preferred_monitor" \
            nohup "$QS_BIN" -c "$CONFIG_NAME" >>"$LOG_FILE" 2>&1 &
    fi
    disown 2>/dev/null || true

    for _ in {1..100}; do
        state="$(status_lock)"
        case "$state" in
            starting|secure)
                return 0
                ;;
        esac
        sleep "$POLL_INTERVAL"
    done

    cleanup_capture "$capture_dir"
    printf 'awtarchy_lock.sh: awtarchy-lock did not become reachable; see %s\n' \
        "$LOG_FILE" >&2
    return 1
}

wait_secure() {
    local timeout_seconds="${1:-5}"
    local start_seconds state

    need_qs || return $?
    [[ "$timeout_seconds" =~ ^[1-9][0-9]*$ ]] || {
        printf 'awtarchy_lock.sh: wait-secure timeout must be a positive integer.\n' >&2
        return 2
    }

    start_seconds=$SECONDS
    while (( SECONDS - start_seconds < timeout_seconds )); do
        state="$(status_lock)"
        if [[ "$state" == secure ]]; then
            return 0
        fi
        sleep "$POLL_INTERVAL"
    done

    [[ "$(status_lock)" == secure ]] && return 0

    printf 'awtarchy_lock.sh: compositor did not confirm a secure lock within %s second(s).\n' \
        "$timeout_seconds" >&2
    return 1
}

secure_then_power() {
    local action="$1"

    start_lock || return $?
    wait_secure 5 || return $?

    case "$action" in
        hibernate)
            "$SYSTEMCTL_BIN" hibernate || "$LOGINCTL_BIN" hibernate
            ;;
        suspend)
            "$SYSTEMCTL_BIN" suspend -i
            ;;
        *)
            return 2
            ;;
    esac
}

stop_test() {
    local state response

    need_qs || return $?
    state="$(status_lock)"

    if [[ "$state" == secure ]]; then
        printf 'awtarchy_lock.sh: refusing to stop a compositor-secure lock.\n' >&2
        return 1
    fi

    if [[ "$state" == unlocked ]]; then
        return 0
    fi

    response="$(
        "$QS_BIN" -c "$CONFIG_NAME" ipc call lock stopTest 2>/dev/null |
            tail -n1
    )" || return 1

    [[ "$response" == true ]]
}

command_name="${1:-}"
case "$command_name" in
    lock)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        start_lock fresh
        ;;
    lock-prepared)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        start_lock prepared
        ;;
    status)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        need_qs || exit $?
        status_lock
        ;;
    wait-secure)
        [[ $# -le 2 ]] || { usage >&2; exit 2; }
        wait_secure "${2:-5}"
        ;;
    hibernate)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        secure_then_power hibernate
        ;;
    suspend)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        secure_then_power suspend
        ;;
    stop-test)
        [[ $# -eq 1 ]] || { usage >&2; exit 2; }
        stop_test
        ;;
    -h|--help|help)
        usage
        ;;
    *)
        usage >&2
        exit 2
        ;;
esac
