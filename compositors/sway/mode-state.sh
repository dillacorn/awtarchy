#!/usr/bin/env bash
# Sway owns the native mode; publish only confirmed IPC state to Quickshell.
# Persist all native submaps independently of the other compositors on login.
set -euo pipefail

[[ "${XDG_CURRENT_DESKTOP:-}" == sway && -n "${WAYLAND_DISPLAY:-}" ]] || {
    printf 'Sway mode-state requires Sway Wayland session\n' >&2
    exit 1
}
[[ $# -eq 1 ]] || {
    printf 'usage: mode-state.sh sync|save|restore|default|noalt|mouse|vm\n' >&2
    exit 2
}

valid_mode() {
    case "$1" in default|noalt|mouse|vm) return 0 ;; *) return 1 ;; esac
}

mode_now() {
    [[ -n "${SWAYSOCK:-}" ]] || { printf 'Missing Sway socket\n' >&2; return 1; }
    local value
    value="$(swaymsg -r -t get_binding_state | jq -er '.name | select(type == "string")')" || return 1
    valid_mode "$value" || { printf 'Invalid native Sway mode: %s\n' "$value" >&2; return 1; }
    printf '%s\n' "$value"
}

check_file() {
    local path="$1"
    [[ ! -L "$path" && ( ! -e "$path" || ( -f "$path" && -O "$path" ) ) ]] || {
        printf 'Refusing linked, nonregular or unowned mode state: %s\n' "$path" >&2
        return 1
    }
}

atomic_write() {
    local target="$1" value="$2" temp
    check_file "$target" || return 1
    temp="$(mktemp "$(dirname "$target")/.awtarchy-submap.XXXXXXXX")" || return 1
    if ! ( umask 077; printf '%s' "$value" >"$temp" && chmod 0600 -- "$temp" && mv -f -- "$temp" "$target" ); then
        rm -f -- "$temp"
        return 1
    fi
}

runtime_file() {
    local root="${XDG_RUNTIME_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}}"
    [[ -d "$root" && ! -L "$root" && -O "$root" ]] || {
        printf 'Unsafe Sway runtime directory\n' >&2; return 1;
    }
    printf '%s/awtarchy-sway-submap\n' "$root"
}

preference_file() {
    local base="${XDG_STATE_HOME:-$HOME/.local/state}" dir
    [[ "$base" == /* && ! -L "$base" ]] || {
        printf 'Unsafe Sway state home\n' >&2; return 1;
    }
    mkdir -p -- "$base" || return 1
    [[ -d "$base" && ! -L "$base" && -O "$base" ]] || {
        printf 'Unsafe Sway state home\n' >&2; return 1;
    }
    dir="$base/awtarchy"
    mkdir -m 0700 -p -- "$dir" || return 1
    [[ -d "$dir" && ! -L "$dir" && -O "$dir" ]] || {
        printf 'Unsafe Sway preference directory\n' >&2; return 1;
    }
    printf '%s/sway-submap\n' "$dir"
}

publish() {
    local file value
    file="$(runtime_file)" || return 1
    value="$1"
    [[ "$value" == default ]] && value=""
    [[ -z "$value" ]] || value="$value"$'\n'
    atomic_write "$file" "$value"
}

save_preference() {
    local file value="$1"
    file="$(preference_file)" || return 1
    valid_mode "$value" || return 2
    [[ "$value" == default ]] && value="" || value="$value"
    atomic_write "$file" "$value"
}

read_preference() {
    local file value=""
    file="$(preference_file)" || return 1
    check_file "$file" || return 1
    if [[ -e "$file" && -s "$file" ]]; then
        value="$(cat -- "$file")" || return 1
        if [[ "$value" != noalt && "$value" != mouse && "$value" != vm ]] ||
            { ! cmp -s -- "$file" <(printf '%s\n' "$value") &&
              ! cmp -s -- "$file" <(printf '%s' "$value"); }; then
            printf 'Ignoring malformed Sway submap preference\n' >&2
            value=""
        fi
    fi
    printf '%s' "$value"
}

sync_native() {
    local actual
    actual="$(mode_now)" || return 1
    publish "$actual"
}

restore() {
    local saved current response
    saved="$(read_preference)" || return 1
    current="$(mode_now)" || return 1
    # Do not override a native mode already selected by the user or config.
    if [[ -n "$saved" && "$current" == default ]]; then
        response="$(swaymsg -r -t command "mode \"$saved\"")" || {
            publish "$current"; return 1;
        }
        if ! jq -e 'type == "array" and length > 0 and all(.[]; .success == true)' \
                >/dev/null <<< "$response"; then
            publish "$current"
            printf 'Sway refused saved %s mode\n' "$saved" >&2
            return 1
        fi
        current="$(mode_now)" || return 1
        publish "$current" || return 1
        [[ "$current" == "$saved" ]] || {
            printf 'Sway did not confirm restored %s\n' "$saved" >&2; return 1;
        }
        return 0
    fi
    publish "$current"
}

case "$1" in
    sync) sync_native ;;
    save)
        current="$(mode_now)"
        publish "$current"
        save_preference "$current"
        ;;
    restore) restore ;;
    default|noalt|mouse|vm)
        current="$(mode_now)"
        [[ "$current" == "$1" ]] || {
            printf 'Sway mode does not match native IPC\n' >&2
            exit 1
        }
        publish "$current"
        ;;
    *) printf 'Invalid Sway mode action\n' >&2; exit 2 ;;
esac
\n'
    atomic_write "$file" "$value"
}

read_preference() {
    local file value=""
    file="$(preference_file)" || return 1
    check_file "$file" || return 1
    if [[ -e "$file" ]]; then
        value="$(cat -- "$file")"
        if [[ -n "$value" && "$value" != noalt ]] || [[ "$(wc -c < "$file")" -gt 16 ]]; then
            printf 'Ignoring malformed Sway submap preference\n' >&2
            value=""
        fi
    fi
    printf '%s' "$value"
}

sync_native() {
    local actual
    actual="$(mode_now)" || return 1
    publish "$actual"
}

restore() {
    local saved current response
    saved="$(read_preference)" || return 1
    current="$(mode_now)" || return 1
    # Do not override a native mode already selected by the user or config.
    if [[ "$saved" == noalt && "$current" == default ]]; then
        response="$(swaymsg -r -t command 'mode "noalt"')" || {
            publish "$current"; return 1;
        }
        if ! jq -e 'type == "array" and length > 0 and all(.[]; .success == true)' \
                >/dev/null <<< "$response"; then
            publish "$current"
            printf 'Sway refused saved noalt mode\n' >&2
            return 1
        fi
        current="$(mode_now)" || return 1
        publish "$current" || return 1
        [[ "$current" == noalt ]] || {
            printf 'Sway did not confirm restored noalt\n' >&2; return 1;
        }
        return 0
    fi
    publish "$current"
}

case "$1" in
    sync) sync_native ;;
    save)
        current="$(mode_now)"
        publish "$current"
        save_preference "$current"
        ;;
    restore) restore ;;
    default|noalt|mouse|vm)
        current="$(mode_now)"
        [[ "$current" == "$1" ]] || {
            printf 'Sway mode does not match native IPC\n' >&2
            exit 1
        }
        publish "$current"
        ;;
    *) printf 'Invalid Sway mode action\n' >&2; exit 2 ;;
esac
