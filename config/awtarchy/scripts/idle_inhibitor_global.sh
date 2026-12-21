#!/usr/bin/env bash
# Global Awtarchy idle inhibitor used by Quickshell and hypridle guards.

set -euo pipefail
export LC_ALL=C

WHY="${AWTARCHY_IDLE_WHY:-Awtarchy global idle inhibitor}"
WHO="${AWTARCHY_IDLE_WHO:-awtarchy}"
PROC_NAME="${AWTARCHY_IDLE_PROC_NAME:-awtarchy-global-idle-inhibitor}"

uid="$(id -u)"
RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/${uid}}"
PID_FILE="${RUNTIME_DIR}/awtarchy-global-idle-inhibitor.pid"
MODE_FILE="${RUNTIME_DIR}/awtarchy-global-idle-inhibitor.mode"
CONTROL_LOCK="${RUNTIME_DIR}/awtarchy-global-idle-inhibitor.lock"
STATE_HOME="${XDG_STATE_HOME:-${HOME}/.local/state}"
PERSISTENT_DIR="${AWTARCHY_IDLE_STATE_DIR:-${STATE_HOME}/awtarchy}"
ALWAYS_AWAKE_LOCK_FILE="${PERSISTENT_DIR}/always-awake.locked"
DISPLAY_TIMEOUT_FILE="${PERSISTENT_DIR}/idle-display-timeout"
SYSTEMD_INHIBIT_BIN="${AWTARCHY_IDLE_SYSTEMD_INHIBIT_BIN:-systemd-inhibit}"

mkdir -p "$RUNTIME_DIR"

lock_control() {
    if command -v flock >/dev/null 2>&1; then
        exec 9>"$CONTROL_LOCK"
        flock -x 9
    fi
}

# Timestamped journal forensics for idle-safety transitions. Best effort only:
# logging must never change inhibitor behavior or block a transition.
journal_log() {
    local message="${1:-}"
    [[ -n "$message" ]] || return 0
    if command -v systemd-cat >/dev/null 2>&1; then
        printf '%s\n' "$message" |
            systemd-cat --identifier=awtarchy-idle 2>/dev/null || true
    fi
}


persistent_always_awake_locked() {
    [[ -r "$ALWAYS_AWAKE_LOCK_FILE" ]]         && grep -Fxq locked "$ALWAYS_AWAKE_LOCK_FILE"
}

lock_persistent_always_awake() {
    local tmp
    [[ "$(current_mode)" == always-awake ]] || {
        printf '%s\n' 'Always Awake must be enabled before it can be locked persistently.' >&2
        return 1
    }
    mkdir -p -- "$PERSISTENT_DIR"
    tmp="${ALWAYS_AWAKE_LOCK_FILE}.tmp.$"
    printf '%s\n' locked >"$tmp"
    chmod 0600 "$tmp"
    mv -f -- "$tmp" "$ALWAYS_AWAKE_LOCK_FILE"
}

clear_persistent_always_awake() {
    rm -f -- "$ALWAYS_AWAKE_LOCK_FILE"
}

restore_persistent_always_awake() {
    persistent_always_awake_locked || return 0
    [[ "$(current_mode)" == always-awake ]] && return 0

    lock_control
    persistent_always_awake_locked || return 0
    start_inhibitor always-awake
}

# Issue #70: persistent "Allow screen timeout while idle inhibitor is on"
# preference. Independent of the inhibitor mode; missing or malformed state
# fails closed to the current default behavior (off).
read_display_timeout() {
    local value
    [[ -r "$DISPLAY_TIMEOUT_FILE" ]] || {
        printf '%s\n' off
        return 0
    }
    value="$(tr -d '[:space:]' <"$DISPLAY_TIMEOUT_FILE" 2>/dev/null || true)"
    case "$value" in
        on)
            printf '%s\n' on
            ;;
        *)
            printf '%s\n' off
            ;;
    esac
}

write_display_timeout() {
    local value="${1:-}" temporary
    case "$value" in
        on|off)
            ;;
        *)
            printf 'usage: %s set-display-timeout {on|off}\n' "${0##*/}" >&2
            return 2
            ;;
    esac
    mkdir -p -- "$PERSISTENT_DIR"
    temporary="${DISPLAY_TIMEOUT_FILE}.tmp.$$"
    printf '%s\n' "$value" >"$temporary"
    chmod 0600 "$temporary"
    mv -f -- "$temporary" "$DISPLAY_TIMEOUT_FILE"
}

# Issue #79: edit only the native, managed DPMS listener. Native policy remains
# the source of truth (including manual edits); no second idle timer is started.
display_duration() {
    python3 - "$@" <<'AWTARCHY_DISPLAY_DURATION_PY'
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

PREFIX = "# awtarchy-display-timeout-disabled: "


def native_policy():
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP", "").lower()
    if desktop == "hyprland":
        path = config / "hypr/hypridle.conf"
        override = os.environ.get("HYPRIDLE_CONFIG")
        if override and Path(override) != path:
            raise ValueError("Custom Hypridle config; edit its timeout directly.")
        restart = ["bash", str(config / "hypr/scripts/hypridle_restart.sh")]
        return desktop, path, restart
    if desktop in ("sway", "umbriel"):
        scripts = config / desktop / "awtarchy/scripts"
        return desktop, scripts / "swayidle.conf", ["python3", str(scripts / "idle-manager.py"), "start"]
    raise ValueError("No supported desktop session detected.")


def safe_read(path):
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Linked idle configuration; edit the target directly.")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError("Idle configuration is not a regular user-owned file.")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def listener(desktop, source):
    # Only the stock DPMS callback is editable. An ambiguous/custom listener
    # stays user-owned instead of guessing which native actions to remove.
    if desktop == "hyprland":
        pattern = (
            r"(?m)^listener[ \t]*\{[ \t]*\n"
            r"[ \t]*timeout[ \t]*=[ \t]*(?P<seconds>[0-9]+)[ \t]*(?:#[^\n]*)?\n"
            r"[ \t]*on-timeout[ \t]*=[ \t]*~/.config/hypr/scripts/hypridle_action\.sh dpms-off[ \t]*\n"
            r"[ \t]*on-resume[ \t]*=[ \t]*hyprctl dispatch 'hl\.dsp\.dpms\(\{ action = \"enable\" \}\)'[ \t]*\n"
            r"[ \t]*ignore_inhibit[ \t]*=[ \t]*false[ \t]*\n[ \t]*\}[ \t]*\n"
        )
    else:
        callback = r'bash "\$\{XDG_CONFIG_HOME:-\$HOME/\.config\}/' + desktop + r'/awtarchy/scripts/idle-action\.sh"'
        pattern = r"(?m)^timeout[ \t]+(?P<seconds>[0-9]+)[ \t]+'" + callback + r" dpms-off'[ \t]+resume[ \t]+'" + callback + r" dpms-on'[ \t]*\n"
    marked = list(re.finditer(r"(?m)(?:^" + re.escape(PREFIX) + r"[^\n]*\n)+", source))
    if len(marked) > 1:
        raise ValueError("Multiple disabled display listeners.")
    active = list(re.finditer(pattern, source))
    if marked:
        if active:
            raise ValueError("Multiple display listeners.")
        region = marked[0]
        original = "".join(line[len(PREFIX):] for line in region.group().splitlines(keepends=True))
        parsed = re.fullmatch(pattern, original)
        if not parsed:
            raise ValueError("Custom disabled display listener; edit it directly.")
        span = region.span()
        disabled = True
    else:
        if len(active) != 1:
            raise ValueError("Display listener missing or customized; edit it directly.")
        parsed = active[0]
        original = parsed.group()
        span = parsed.span()
        disabled = False
        # The native timeout must be the only managed DPMS-off callback.
    if source.count(" dpms-off") != 1:
        raise ValueError("Multiple or customized display callbacks.")
    number = int(parsed.group("seconds"))
    if number <= 0:
        raise ValueError("Unsupported native timeout.")
    offset = parsed.start("seconds") - parsed.start()
    return span, original, offset, len(parsed.group("seconds")), number, disabled


def atomic_write(path, data, mode):
    fd, name = tempfile.mkstemp(prefix=".awtarchy-display-timeout-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def running(desktop, restart):
    if not os.environ.get("WAYLAND_DISPLAY"):
        return False
    if desktop == "hyprland":
        result = subprocess.run(["pgrep", "-u", str(os.getuid()), "-x", "hypridle"],
                                capture_output=True, text=True, timeout=5)
        if result.returncode == 1:
            return False
        if result.returncode or len(result.stdout.splitlines()) != 1:
            raise ValueError("Cannot identify one active Hypridle process.")
        pid = result.stdout.strip()
        if not pid.isdigit():
            raise ValueError("Invalid Hypridle process identity.")
        proc = Path("/proc") / pid
        args = (proc / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        environ = (proc / "environ").read_bytes().split(b"\0")
        if os.fsencode("WAYLAND_DISPLAY=" + os.environ["WAYLAND_DISPLAY"]) not in environ:
            raise ValueError("Hypridle belongs to a different Wayland session.")
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "hypr/hypridle.conf"
        if len(args) != 1 and args[1:] != [b"-c", os.fsencode(config)]:
            raise ValueError("Custom Hypridle launch; edit its native policy directly.")
        return True
    result = subprocess.run(restart[:-1] + ["status"], capture_output=True, text=True, timeout=12)
    if result.returncode == 0 and result.stdout.strip() == "running":
        return True
    if result.returncode == 1 and result.stdout.strip() == "inactive":
        return False
    raise ValueError("Cannot verify the active idle manager.")


def apply(restart):
    result = subprocess.run(restart, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise ValueError("Idle manager rejected the updated policy.")


def main(args):
    if not args or args[0] not in ("get", "set") or len(args) != (1 if args[0] == "get" else 2):
        raise ValueError("Use display-duration or set-display-duration SECONDS|never.")
    target = args[1] if len(args) == 2 else None
    if target is not None and target != "never" and (
            not re.fullmatch(r"[1-9][0-9]{0,4}", target) or int(target) > 86400):
        raise ValueError("Enter a duration from 1 to 86400 seconds, or never.")
    desktop, path, restart = native_policy()
    data, mode = safe_read(path)
    source = data.decode("utf-8")
    span, original, offset, length, number, disabled = listener(desktop, source)
    current = "never" if disabled else str(number)
    if target is None:
        print(current)
        return
    if target == current:
        print("Unchanged")
        return
    if target == "never":
        replacement = "".join(PREFIX + line for line in original.splitlines(keepends=True))
    else:
        replacement = original[:offset] + target + original[offset + length:]
        if desktop == "hyprland":
            replacement = re.sub(r"(?m)(timeout[ \t]*=[ \t]*[0-9]+)[ \t]+# 4 minutes$", r"\1 # display timeout (seconds)", replacement)
    updated = (source[:span[0]] + replacement + source[span[1]:]).encode("utf-8")
    listener(desktop, updated.decode("utf-8"))
    if (Path.home() / ".local/state/awtarchy/compositor-transaction").exists():
        raise ValueError("A compositor update is pending; finish it before editing idle policy.")
    live = running(desktop, restart)
    if safe_read(path)[0] != data:
        raise ValueError("Native config changed; retry.")
    atomic_write(path, updated, mode)
    if live:
        try:
            apply(restart)
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            # Restore only our own write; never clobber a concurrent native edit.
            if safe_read(path)[0] != updated:
                raise ValueError("Apply failed; native config changed concurrently, inspect it.") from exc
            atomic_write(path, data, mode)
            try:
                apply(restart)
            except (OSError, ValueError, subprocess.TimeoutExpired) as rollback_error:
                raise ValueError("Previous config restored, but idle manager restart failed; inspect it.") from rollback_error
            raise ValueError("Apply failed; previous policy restored.") from exc
    print("Applied" if live else "Saved for next login")


try:
    main(sys.argv[1:])
except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
    print(str(exc), file=sys.stderr)
    sys.exit(1)
AWTARCHY_DISPLAY_DURATION_PY
}

read_pid_file() {
    [[ -r "$PID_FILE" ]] || return 1
    tr -d '[:space:]' <"$PID_FILE"
}

valid_pid() {
    local pid="${1:-}"
    [[ "$pid" =~ ^[0-9]+$ ]] && kill -0 "$pid" 2>/dev/null
}

inhibit_query_available() {
    if [[ "$SYSTEMD_INHIBIT_BIN" == */* ]]; then
        [[ -x "$SYSTEMD_INHIBIT_BIN" ]]
    else
        command -v "$SYSTEMD_INHIBIT_BIN" >/dev/null 2>&1
    fi
}

filter_managed_inhibit_lines() {
    awk -v why="$WHY" '
        index($0, why) && $0 ~ /(^|[[:space:]])idle([[:space:]]|$)/ && $NF == "block" { print }
    '
}

inhibitor_lines() {
    inhibit_query_available || return 0
    "$SYSTEMD_INHIBIT_BIN" --list --no-pager 2>/dev/null |
        filter_managed_inhibit_lines
}

real_inhibitor_active() {
    [[ -n "$(inhibitor_lines)" ]]
}

inhibitor_pids() {
    inhibitor_lines | awk '{ print $4 }' | grep -E '^[0-9]+$' || true
}

pid_command_line() {
    local pid="${1:-}"
    [[ "$pid" =~ ^[0-9]+$ ]] || return 1
    # Guard the redirect so a PID that vanished between the liveness check
    # and this read cannot leak a shell redirection error (the recycle race
    # this validation exists to survive).
    [[ -r "/proc/${pid}/cmdline" ]] || return 1
    tr '\0' ' ' <"/proc/${pid}/cmdline" 2>/dev/null | sed 's/[[:space:]]*$//'
}

pid_is_managed() {
    local pid="${1:-}"
    valid_pid "$pid" || return 1
    inhibitor_pids | grep -qx "$pid" && return 0
    [[ "$(pid_command_line "$pid")" == "$PROC_NAME infinity" ]]
}

matching_inhibitor_pids() {
    local pid
    {
        pid="$(read_pid_file 2>/dev/null || true)"
        pid_is_managed "$pid" && printf '%s\n' "$pid"
        inhibitor_pids
        pgrep -u "$uid" -f "^${PROC_NAME} infinity$" 2>/dev/null || true
    } | awk '/^[0-9]+$/ && !seen[$0]++'
}

managed_process_active() {
    local pid
    pid="$(read_pid_file 2>/dev/null || true)"
    pid_is_managed "$pid" && return 0
    matching_inhibitor_pids | grep -qE '^[0-9]+$'
}

is_active() {
    real_inhibitor_active
}

read_mode_file() {
    local mode
    [[ -r "$MODE_FILE" ]] || return 1
    mode="$(tr -d '[:space:]' <"$MODE_FILE")"
    case "$mode" in
        keep-awake|always-awake)
            printf '%s\n' "$mode"
            ;;
        *)
            return 1
            ;;
    esac
}

current_mode() {
    local mode
    if ! is_active; then
        printf '%s\n' off
        return 0
    fi

    mode="$(read_mode_file 2>/dev/null || true)"
    case "$mode" in
        always-awake)
            printf '%s\n' always-awake
            ;;
        *)
            # Legacy/manual active locks predate the mode file. Treat them as
            # normal Keep Awake so the four-hour display safeguard still works.
            printf '%s\n' keep-awake
            ;;
    esac
}

# Hardened state for automatic idle suspend. Distinguishes an intentionally
# inactive inhibitor from a state check that cannot be verified, so callers
# can fail closed instead of treating an unverifiable inhibitor as off.
# Prints exactly one verdict; exit 3 marks "unavailable" (reason on stderr).
guard_state() {
    restore_persistent_always_awake || true
    if ! inhibit_query_available; then
        printf 'unavailable\n'
        printf '%s\n' 'systemd-inhibit is unavailable' >&2
        return 3
    fi
    local output rc=0 matching mode
    output="$("$SYSTEMD_INHIBIT_BIN" --list --no-pager 2>/dev/null)" || rc=$?
    if (( rc != 0 )); then
        printf 'unavailable\n'
        printf 'systemd-inhibit query failed with status %s\n' "$rc" >&2
        return 3
    fi
    matching="$(filter_managed_inhibit_lines <<<"$output")"
    if [[ -n "$matching" ]]; then
        mode="$(read_mode_file 2>/dev/null || true)"
        if [[ "$mode" == always-awake ]]; then
            printf 'always-awake\n'
        else
            printf 'keep-awake\n'
        fi
        return 0
    fi
    printf 'off\n'
}

write_mode() {
    local mode="$1" temporary
    temporary="${MODE_FILE}.tmp.$$"
    printf '%s\n' "$mode" >"$temporary"
    mv -f -- "$temporary" "$MODE_FILE"
}

kill_pid_and_group() {
    local pid="${1:-}"
    [[ "$pid" =~ ^[0-9]+$ ]] || return 0
    [[ "$pid" == "$$" ]] && return 0
    kill -- "-$pid" 2>/dev/null || true
    kill "$pid" 2>/dev/null || true
}

stop_managed_processes() {
    local pid
    pid="$(read_pid_file 2>/dev/null || true)"
    # Kill the pid-file PID only while it still belongs to a managed
    # inhibitor. A recycled PID must never receive SIGTERM (especially not
    # as a process group); genuinely managed processes are also covered by
    # the validated matching_inhibitor_pids sweeps below.
    if pid_is_managed "$pid"; then
        kill_pid_and_group "$pid"
    fi

    while read -r pid; do
        kill_pid_and_group "$pid"
    done < <(matching_inhibitor_pids | sort -u)

    sleep 0.15

    while read -r pid; do
        [[ "$pid" =~ ^[0-9]+$ ]] || continue
        [[ "$pid" == "$$" ]] && continue
        kill -9 -- "-$pid" 2>/dev/null || true
        kill -9 "$pid" 2>/dev/null || true
    done < <(matching_inhibitor_pids | sort -u)

    rm -f "$PID_FILE"
}

start_inhibitor() {
    local requested_mode="${1:-keep-awake}"
    local pid holder_pid

    case "$requested_mode" in
        keep-awake|always-awake) ;;
        *)
            printf 'Unknown idle inhibitor mode: %s\n' "$requested_mode" >&2
            return 2
            ;;
    esac

    if [[ "$SYSTEMD_INHIBIT_BIN" == */* ]]; then
        [[ -x "$SYSTEMD_INHIBIT_BIN" ]] || {
            journal_log "idle inhibitor activation FAILED: $requested_mode (systemd-inhibit not found)"
            printf '%s\n' 'systemd-inhibit not found' >&2
            return 1
        }
    elif ! command -v "$SYSTEMD_INHIBIT_BIN" >/dev/null 2>&1; then
        journal_log "idle inhibitor activation FAILED: $requested_mode (systemd-inhibit not found)"
        printf '%s\n' 'systemd-inhibit not found' >&2
        return 1
    fi

    [[ "$requested_mode" == always-awake ]] || clear_persistent_always_awake

    if is_active; then
        write_mode "$requested_mode"
        journal_log "idle inhibitor mode set: $requested_mode"
        return 0
    fi

    stop_managed_processes

    # shellcheck disable=SC2016
    setsid "$SYSTEMD_INHIBIT_BIN" \
        --what=idle \
        --who="$WHO" \
        --why="$WHY" \
        --mode=block \
        bash -c 'trap "exit 0" TERM INT HUP; exec -a "$0" sleep infinity' "$PROC_NAME" \
        9>&- >/dev/null 2>&1 &

    pid="$!"
    printf '%s\n' "$pid" >"$PID_FILE"

    for _ in {1..40}; do
        if is_active; then
            holder_pid="$(inhibitor_pids | sed -n '1p')"
            valid_pid "$holder_pid" && printf '%s\n' "$holder_pid" >"$PID_FILE"
            write_mode "$requested_mode"
            journal_log "idle inhibitor activated: $requested_mode"
            return 0
        fi
        sleep 0.05
    done

    stop_managed_processes
    rm -f "$MODE_FILE"
    journal_log "idle inhibitor activation FAILED: $requested_mode (no real systemd idle lock acquired)"
    printf '%s\n' 'Failed to acquire a real systemd idle inhibitor lock' >&2
    return 1
}

stop_inhibitor() {
    clear_persistent_always_awake
    stop_managed_processes
    for _ in {1..20}; do
        if ! real_inhibitor_active; then
            rm -f "$MODE_FILE"
            journal_log 'idle inhibitor released'
            return 0
        fi
        sleep 0.05
    done
    journal_log 'idle inhibitor release FAILED: lock still held'
    printf '%s\n' 'Failed to release the systemd idle inhibitor lock' >&2
    return 1
}

set_mode() {
    local mode="${1:-}"
    case "$mode" in
        off)
            stop_inhibitor
            ;;
        keep-awake|always-awake)
            start_inhibitor "$mode"
            ;;
        *)
            printf 'usage: %s set-mode {off|keep-awake|always-awake}\n' "${0##*/}" >&2
            return 2
            ;;
    esac
}

print_status() {
    local mode persistent=false display_timeout
    restore_persistent_always_awake || true
    mode="$(current_mode)"
    display_timeout="$(read_display_timeout)"
    if [[ "$mode" == always-awake ]] && persistent_always_awake_locked; then
        persistent=true
    fi

    if [[ "$mode" == always-awake ]]; then
        printf '{"text":"","mode":"always-awake","persistent":%s,"displayTimeout":"%s","tooltip":"Always Awake: activated\\nAll idle actions, including the 4-hour display safeguard, are blocked\\nClick the bar eye to deactivate","class":["activated","always-awake"]}\n' "$persistent" "$display_timeout"
    elif [[ "$mode" == keep-awake ]]; then
        printf '{"text":"","mode":"keep-awake","persistent":false,"displayTimeout":"%s","tooltip":"Keep Awake: activated\\nSleep is blocked; after 4 hours idle Awtarchy may lock and turn displays off\\nClick to deactivate","class":["activated","keep-awake"]}\n' "$display_timeout"
    elif managed_process_active; then
        printf '{"text":"","mode":"off","persistent":false,"displayTimeout":"%s","tooltip":"Idle inhibitor: broken state\\nProcess exists without a real idle lock","class":["error"]}\n' "$display_timeout"
    elif ! inhibit_query_available; then
        # Never show a plain "deactivated" when the state cannot be verified:
        # automatic idle suspend fails closed in this condition.
        printf '{"text":"","mode":"off","persistent":false,"displayTimeout":"%s","tooltip":"Idle inhibitor: state check unavailable\nsystemd-inhibit cannot be queried\nAutomatic idle suspend stays deferred until this is resolved","class":["error"]}\n' "$display_timeout"
    else
        printf '{"text":"","mode":"off","persistent":false,"displayTimeout":"%s","tooltip":"Idle inhibitor: deactivated\\nClick to activate Keep Awake","class":["deactivated"]}\n' "$display_timeout"
    fi
}

case "${1:-status}" in
    toggle)
        lock_control
        if is_active; then stop_inhibitor; else start_inhibitor keep-awake; fi
        ;;
    on)
        lock_control
        start_inhibitor keep-awake
        ;;
    off)
        lock_control
        stop_inhibitor
        ;;
    set-mode)
        lock_control
        set_mode "${2:-}"
        ;;
    mode)
        restore_persistent_always_awake || true
        current_mode
        ;;
    is-active)
        restore_persistent_always_awake || true
        is_active
        ;;
    is-always-awake)
        restore_persistent_always_awake || true
        [[ "$(current_mode)" == always-awake ]]
        ;;
    guard-state)
        guard_state
        ;;
    lock-always-awake)
        lock_control
        lock_persistent_always_awake
        ;;
    unlock-always-awake)
        lock_control
        clear_persistent_always_awake
        ;;
    is-persistent)
        persistent_always_awake_locked
        ;;
    display-duration)
        [[ $# -eq 1 ]] || exit 2
        display_duration get
        ;;
    set-display-duration)
        [[ $# -eq 2 ]] || exit 2
        lock_control
        display_duration set "${2:-}"
        ;;
    display-timeout)
        read_display_timeout
        ;;
    set-display-timeout)
        lock_control
        write_display_timeout "${2:-}"
        ;;
    diagnose)
        printf 'mode=%s\n' "$(current_mode)"
        gs="$(guard_state 2>/dev/null)" || true
        printf 'guard_state=%s\n' "${gs:-unavailable}"
        printf 'real_idle_lock=%s\n' "$(is_active && printf yes || printf no)"
        printf 'managed_process=%s\n' "$(managed_process_active && printf yes || printf no)"
        printf 'pid_file=%s\n' "$(read_pid_file 2>/dev/null || printf none)"
        printf 'mode_file=%s\n' "$(read_mode_file 2>/dev/null || printf none)"
        printf 'display_timeout=%s\n' "$(read_display_timeout)"
        printf 'hypridle_processes=%s\n' "$(pgrep -u "$uid" -x hypridle 2>/dev/null | wc -l)"
        printf '%s\n' 'matching_inhibitors:'
        inhibitor_lines
        ;;
    status|"")
        print_status
        ;;
    *)
        printf '{"text":"","mode":"off","tooltip":"Unknown idle inhibitor command: %s","class":["error"]}\n' "${1:-}"
        exit 1
        ;;
esac
