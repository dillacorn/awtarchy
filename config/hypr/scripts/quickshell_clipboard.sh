#!/usr/bin/env bash
# Awtarchy Quickshell clipboard backend.
# Provides the cliphist data model and thumbnail cache without a dmenu launcher.

set -euo pipefail
export LC_ALL=C

RUNTIME_BASE="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
RUNTIME_DIR="${RUNTIME_BASE}/awtarchy-quickshell"
RAW_FILE="${RUNTIME_DIR}/clipboard.raw"
THUMB_DIR="${RUNTIME_DIR}/clipboard-thumbs"
LIST_LIMIT="${LIST_LIMIT:-60}"
PREVIEW_WIDTH="${PREVIEW_WIDTH:-1000}"
THUMB_SIZE="${THUMB_SIZE:-512}"
DECODE_TIMEOUT="${DECODE_TIMEOUT:-0.70s}"
THUMB_TIMEOUT="${THUMB_TIMEOUT:-2s}"
LIST_PRODUCER_PID=""
LIST_PRODUCER_FD=""

mkdir -p "$RUNTIME_DIR" "$THUMB_DIR"

need() {
    command -v "$1" >/dev/null 2>&1 || {
        printf 'quickshell_clipboard: missing dependency: %s\n' "$1" >&2
        exit 127
    }
}

need cliphist
need wl-copy
need jq
need sha1sum
need timeout
need sed

cleanup_list_producer() {
    local attempt producer_pid="${LIST_PRODUCER_PID:-}"

    trap - EXIT HUP INT TERM
    if [[ -n "${LIST_PRODUCER_FD:-}" ]]; then
        exec {LIST_PRODUCER_FD}<&- 2>/dev/null || true
        LIST_PRODUCER_FD=""
    fi

    if [[ -n "$producer_pid" ]] && kill -0 "$producer_pid" 2>/dev/null; then
        kill -TERM "$producer_pid" 2>/dev/null || true
        for (( attempt = 0; attempt < 20; attempt += 1 )); do
            kill -0 "$producer_pid" 2>/dev/null || break
            sleep 0.01
        done
        kill -KILL "$producer_pid" 2>/dev/null || true
    fi
    if [[ -n "$producer_pid" ]]; then
        wait "$producer_pid" 2>/dev/null || true
    fi
    LIST_PRODUCER_PID=""
}

arm_list_producer_cleanup() {
    trap cleanup_list_producer EXIT
    trap 'cleanup_list_producer; exit 129' HUP
    trap 'cleanup_list_producer; exit 130' INT
    trap 'cleanup_list_producer; exit 143' TERM
}

is_binary_row() {
    local row="${1:-}"
    # Same case-insensitive classification without spawning grep for each row.
    [[ ${row,,} =~ (\[image\]|\[binary\]|\[\[[[:space:]]*(binary|image)[[:space:]]+data) ]]
}

make_thumb() {
    local raw="$1" key="${2:-}" png tmp

    command -v magick >/dev/null 2>&1 || return 1

    if [[ -z "$key" ]]; then
        key="$(printf '%s' "$raw" | sha1sum | awk '{print $1}')"
    fi
    [[ "$key" =~ ^[0-9a-f]{40}$ ]] || return 2
    png="${THUMB_DIR}/${key}.png"
    [[ -s "$png" ]] && { printf '%s\n' "$png"; return 0; }

    tmp="${THUMB_DIR}/${key}.tmp"
    rm -f -- "$tmp"

    if timeout "$DECODE_TIMEOUT" cliphist decode <<<"$raw" >"$tmp" 2>/dev/null \
        && [[ -s "$tmp" ]] \
        && timeout --kill-after=1s "$THUMB_TIMEOUT" magick \
            -limit memory 256MiB -limit map 256MiB -limit disk 512MiB \
            "${tmp}[0]" -thumbnail "${THUMB_SIZE}x${THUMB_SIZE}>" "png:$png" >/dev/null 2>&1; then
        rm -f -- "$tmp"
        printf '%s\n' "$png"
        return 0
    fi

    rm -f -- "$tmp" "$png"
    return 1
}

list_items() {
    local raw label id binary key digest thumb index=0 list_status=0

    : >"$RAW_FILE"
    arm_list_producer_cleanup
    coproc AWTARCHY_CLIPHIST_LIST {
        export CLIPHIST_PREVIEW_WIDTH="$PREVIEW_WIDTH"
        exec cliphist list
    }
    LIST_PRODUCER_PID="$AWTARCHY_CLIPHIST_LIST_PID"
    exec {LIST_PRODUCER_FD}<&"${AWTARCHY_CLIPHIST_LIST[0]}"

    while (( index < LIST_LIMIT )) \
            && IFS= read -r raw <&"$LIST_PRODUCER_FD"; do
        id="${raw%%$'\t'*}"
        [[ "$raw" == *$'\t'* && "$id" =~ ^[0-9]+$ ]] || continue
        printf '%s\n' "$raw" >>"$RAW_FILE"
        label="${raw#*$'\t'}"
        binary=false
        digest=-
        thumb=""
        if is_binary_row "$raw"; then
            binary=true
            digest="$(printf '%s' "$raw" | sha1sum | awk '{print $1}')"
            if [[ -s "$THUMB_DIR/$digest.png" ]]; then
                thumb="$THUMB_DIR/$digest.png"
            fi
        fi
        key="id:$id:$digest"

        jq -cn \
            --argjson index "$index" \
            --arg key "$key" \
            --arg label "$label" \
            --arg thumb "$thumb" \
            --argjson binary "$binary" \
            '{index:$index,key:$key,label:$label,thumb:$thumb,binary:$binary}'

        ((index += 1)) || true
    done

    exec {LIST_PRODUCER_FD}<&-
    LIST_PRODUCER_FD=""
    if (( index >= LIST_LIMIT )) \
            && kill -0 "$LIST_PRODUCER_PID" 2>/dev/null; then
        cleanup_list_producer
        return 0
    fi

    wait "$LIST_PRODUCER_PID" || list_status=$?
    LIST_PRODUCER_PID=""
    trap - EXIT HUP INT TERM
    return "$list_status"
}

# Native cliphist IDs survive changes to positional history indexes. The
# optional cache digest is not clipboard content. Older index callers remain
# supported against their captured raw list.
resolve_item() {
    local token="${1:-}"
    ITEM_RAW=""
    ITEM_THUMB_KEY=""
    ITEM_BINARY=false

    if [[ "$token" =~ ^id:([0-9]+):([0-9a-f]{40}|-)$ ]]; then
        # Cliphist decodes the complete input and splits at the first tab.
        # A bare ID followed by a here-string newline is not a valid integer.
        ITEM_RAW="${BASH_REMATCH[1]}"$'\t'
        if [[ "${BASH_REMATCH[2]}" != - ]]; then
            ITEM_BINARY=true
            ITEM_THUMB_KEY="${BASH_REMATCH[2]}"
        fi
        return 0
    fi

    [[ "$token" =~ ^[0-9]+$ ]] || return 2
    [[ -r "$RAW_FILE" ]] || return 1
    ITEM_RAW="$(sed -n "$((token + 1))p" "$RAW_FILE")"
    [[ -n "$ITEM_RAW" ]] || return 1
    if is_binary_row "$ITEM_RAW"; then
        ITEM_BINARY=true
    fi
    ITEM_THUMB_KEY="$(printf '%s' "$ITEM_RAW" | sha1sum | awk '{print $1}')"
}

decode_item() {
    resolve_item "${1:-}" || return $?
    [[ "$ITEM_BINARY" == false ]] || return 3
    cliphist decode <<<"$ITEM_RAW"
}

thumbnail_item() {
    resolve_item "${1:-}" || return $?
    [[ "$ITEM_BINARY" == true ]] || return 3
    make_thumb "$ITEM_RAW" "$ITEM_THUMB_KEY"
}

select_item() (
    local decoded decoded_write decoded_read
    resolve_item "${1:-}" || return $?
    # An expired ID must not clear the current clipboard. Buffer in an
    # unlinked, private runtime file so no payload remains on disk after exit.
    umask 077
    decoded="$(mktemp "$RUNTIME_DIR/clipboard-decode.XXXXXXXX")"
    trap 'rm -f -- "$decoded"' EXIT
    exec {decoded_write}>"$decoded"
    exec {decoded_read}<"$decoded"
    rm -f -- "$decoded"
    trap - EXIT
    cliphist decode <<<"$ITEM_RAW" >&"$decoded_write" {decoded_write}>&- {decoded_read}<&- || return $?
    exec {decoded_write}>&-
    wl-copy -n <&"$decoded_read" {decoded_read}<&-
)

delete_item() {
    resolve_item "${1:-}" || return $?
    cliphist delete <<<"$ITEM_RAW"
    if [[ -n "$ITEM_THUMB_KEY" ]]; then
        rm -f -- "${THUMB_DIR}/${ITEM_THUMB_KEY}.png" "${THUMB_DIR}/${ITEM_THUMB_KEY}.tmp"
    fi
}

case "${1:-list}" in
    list) list_items ;;
    decode) decode_item "${2:-}" ;;
    thumb) thumbnail_item "${2:-}" ;;
    select) select_item "${2:-}" ;;
    delete) delete_item "${2:-}" ;;
    *)
        printf 'usage: %s [list|decode ITEM|thumb ITEM|select ITEM|delete ITEM]\n' "$0" >&2
        exit 2
        ;;
esac
