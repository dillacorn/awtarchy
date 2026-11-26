#!/usr/bin/env bash
# Per-output brightness module for the Awtarchy Quickshell bar.
# Internal panels use brightnessctl; external monitors use DDC/CI.
# Cached state and Linux inotify avoid background hardware polling.

set -euo pipefail
export LC_ALL=C

BRIGHTNESS_SCRIPT="${HYPR_BRIGHTNESS_SCRIPT:-${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/hypr-ddc-brightness.sh}"
CACHE_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/hypr-ddc-brightness"
CACHE_MAX_AGE_MS="${AWTARCHY_DDC_CACHE_MAX_AGE_MS:-30000}"
PREVIEW_MAX_AGE_MS="${AWTARCHY_DDC_PREVIEW_MAX_AGE_MS:-10000}"
STEP="${AWTARCHY_DDC_STEP:-5}"
SCROLL_DEBOUNCE_MS="${AWTARCHY_DDC_SCROLL_DEBOUNCE_MS:-0}"
SCROLL_MAX_WAIT_MS="${AWTARCHY_DDC_SCROLL_MAX_WAIT_MS:-500}"
QUERY_LOCK_TIMEOUT="${AWTARCHY_DDC_QUERY_LOCK_TIMEOUT:-5}"
WATCH_STARTUP_ATTEMPTS="${AWTARCHY_DDC_WATCH_STARTUP_ATTEMPTS:-5}"
WATCH_STARTUP_INTERVAL="${AWTARCHY_DDC_WATCH_STARTUP_INTERVAL:-1}"

[[ $WATCH_STARTUP_ATTEMPTS =~ ^[1-9][0-9]*$ ]] \
  || WATCH_STARTUP_ATTEMPTS=5
[[ $WATCH_STARTUP_INTERVAL =~ ^[0-9]+([.][0-9]+)?$ ]] \
  || WATCH_STARTUP_INTERVAL=1

now_ms() {
  if date +%s%3N >/dev/null 2>&1; then
    date +%s%3N
  else
    printf '%s\n' "$(( $(date +%s) * 1000 ))"
  fi
}

focused_monitor() {
  hyprctl -j monitors 2>/dev/null | jq -r '
    .[] | select(.focused == true or .focused == "yes") | .name
  ' | head -n 1
}

monitor_under_cursor() {
  local cursor x y

  cursor="$(hyprctl -j cursorpos 2>/dev/null)" || return 1
  x="$(jq -r '.x // empty' <<<"$cursor")"
  y="$(jq -r '.y // empty' <<<"$cursor")"

  [[ "$x" =~ ^-?[0-9]+([.][0-9]+)?$ ]] || return 1
  [[ "$y" =~ ^-?[0-9]+([.][0-9]+)?$ ]] || return 1

  hyprctl -j monitors 2>/dev/null | jq -r \
    --argjson x "$x" \
    --argjson y "$y" '
      def rotated:
        ((.transform // 0) % 2) == 1;

      def logical_width:
        if rotated then
          (.height / (.scale // 1))
        else
          (.width / (.scale // 1))
        end;

      def logical_height:
        if rotated then
          (.width / (.scale // 1))
        else
          (.height / (.scale // 1))
        end;

      .[]
      | select(
          $x >= .x
          and $x < (.x + logical_width)
          and $y >= .y
          and $y < (.y + logical_height)
        )
      | .name
    ' | head -n 1
}

resolve_monitor() {
  local monitor="${AWTARCHY_OUTPUT_NAME:-}"

  if [[ -z "$monitor" ]]; then
    monitor="$(monitor_under_cursor || true)"
  fi

  if [[ -z "$monitor" ]]; then
    monitor="$(focused_monitor || true)"
  fi

  [[ "$monitor" =~ ^[A-Za-z0-9._:-]+$ ]] || return 1
  printf '%s\n' "$monitor"
}

state_file() {
  printf '%s/state_%s.tsv\n' "$CACHE_DIR" "$1"
}

preview_file() {
  printf '%s/preview_%s.tsv\n' "$CACHE_DIR" "$1"
}

safe_name() {
  printf '%s' "$1" | tr '/[:space:]' '_'
}

read_status_record() {
  local file="$1"
  local cur max timestamp

  [[ -r "$file" ]] || return 1
  read -r cur max timestamp <"$file" || return 1

  [[ "$cur" =~ ^[0-9]+$ ]] || return 1
  [[ "$max" =~ ^[1-9][0-9]*$ ]] || return 1
  [[ "$timestamp" =~ ^[0-9]+$ ]] || return 1

  printf '%s %s %s\n' "$cur" "$max" "$timestamp"
}

read_cached_status() {
  local monitor="$1"
  local cur max timestamp current age

  read -r cur max timestamp < <(read_status_record "$(state_file "$monitor")") || return 1

  current="$(now_ms)"
  age=$((current - timestamp))

  (( age >= 0 && age <= CACHE_MAX_AGE_MS )) || return 1
  printf '%s %s\n' "$cur" "$max"
}

adjustment_outstanding() (
  local monitor="$1" pending="" queue_fd worker_fd rc=0
  local runtime
  runtime="${XDG_RUNTIME_DIR:-/tmp}/hypr-ddc-brightness-$(id -u)" || return 1
  local lock="$runtime/worker_${monitor}.lock" queue="$runtime/queue_${monitor}.lock"
  [[ -d "$runtime" && ! -L "$runtime" && -O "$runtime" ]] || return 1

  # Probe worker ownership only while holding the queue lock. Otherwise a
  # client could mistake this short-lived probe for a worker and leave its
  # request stranded. A busy queue is itself evidence of active work.
  if [[ -f "$queue" && ! -L "$queue" && -O "$queue" ]]; then
    exec {queue_fd}<"$queue" || return 1
    flock -n -E 75 "$queue_fd" || rc=$?
    [[ "$rc" != 75 ]] || return 0
    [[ "$rc" == 0 ]] || return 1
  fi

  # A queued request may precede worker startup; an in-flight write has
  # already drained the queue but still owns the per-connector worker lock.
  if [[ -f "$runtime/pending_${monitor}.txt" && ! -L "$runtime/pending_${monitor}.txt" ]]; then
    IFS= read -r pending <"$runtime/pending_${monitor}.txt" || true
    if [[ "$pending" =~ ^-?[0-9]+$ && "$pending" != 0 ]]; then
      return 0
    fi
  fi
  [[ -f "$queue" && -n "${queue_fd:-}" &&
     -f "$lock" && ! -L "$lock" && -O "$lock" ]] || return 1
  exec {worker_fd}<"$lock" || return 1
  flock -n -E 75 "$worker_fd" || rc=$?
  [[ "$rc" == 75 ]]
)

read_preview_status() {
  local monitor="$1"
  local cur max timestamp state_cur state_max state_timestamp current age

  read -r cur max timestamp < <(read_status_record "$(preview_file "$monitor")") || return 1

  current="$(now_ms)"
  age=$((current - timestamp))
  (( age >= 0 && age <= PREVIEW_MAX_AGE_MS )) || return 1

  if read -r state_cur state_max state_timestamp < <(read_status_record "$(state_file "$monitor")"); then
    if (( state_timestamp >= timestamp )); then
      # A changed range invalidates a preview. An acknowledged target is
      # no longer pending, and an unrelated newer hardware value wins once
      # the queue/worker is idle. Do not use a fixed one-second deadline
      # while a real adjustment is still outstanding.
      [[ "$max" == "$state_max" && "$cur" != "$state_cur" ]] || return 1
      adjustment_outstanding "$monitor" || return 1
    fi
  fi

  printf '%s %s\n' "$cur" "$max"
}

write_preview_status() {
  local monitor="$1" cur="$2" max="$3" timestamp file tmp

  mkdir -p "$CACHE_DIR"
  timestamp="$(now_ms)"
  file="$(preview_file "$monitor")"
  tmp="${file}.tmp.$$"

  printf '%s\t%s\t%s\n' "$cur" "$max" "$timestamp" >"$tmp"
  mv -f "$tmp" "$file"
}

query_status_unlocked() {
  local monitor="$1" fresh="${2:-0}"
  local output cur max coalesce_ms=0
  if [[ "$fresh" == 1 ]]; then coalesce_ms=500; fi

  output="$(
    HYPR_DDC_NOTIFY=0 HYPR_DDC_STATUS_COALESCE_MS="$coalesce_ms" \
      "$BRIGHTNESS_SCRIPT" --monitor "$monitor" status 2>/dev/null
  )" || return 1

  cur="$(awk -F= '$1 == "cur" {print $2; exit}' <<<"$output")"
  max="$(awk -F= '$1 == "max" {print $2; exit}' <<<"$output")"

  [[ "$cur" =~ ^[0-9]+$ ]] || return 1
  [[ "$max" =~ ^[1-9][0-9]*$ ]] || return 1

  printf '%s %s\n' "$cur" "$max"
}

query_status() {
  local monitor="$1" fresh="${2:-0}" lock_file lock_fd result rc=0

  mkdir -p "$CACHE_DIR"
  lock_file="${CACHE_DIR}/query_$(safe_name "$monitor").lock"

  if ! command -v flock >/dev/null 2>&1; then
    query_status_unlocked "$monitor" "$fresh"
    return $?
  fi

  exec {lock_fd}>"$lock_file"
  if ! flock -w "$QUERY_LOCK_TIMEOUT" "$lock_fd"; then
    exec {lock_fd}>&-
    return 1
  fi

  # Another bar instance may have refreshed this display while we waited.
  if [[ "$fresh" == 1 ]]; then
    # Coalesce closely spaced hover/open requests, not the regular 30s TTL.
    result="$(CACHE_MAX_AGE_MS=500 read_cached_status "$monitor" || true)"
  else
    result="$(read_cached_status "$monitor" || true)"
  fi
  if [[ -n "$result" ]]; then
    exec {lock_fd}>&-
    printf '%s\n' "$result"
    return 0
  fi

  result="$(query_status_unlocked "$monitor" "$fresh")" || rc=$?
  exec {lock_fd}>&-

  (( rc == 0 )) || return "$rc"
  printf '%s\n' "$result"
}

print_status_for_monitor() {
  local monitor="$1" mode="${2:-0}" cur max percent tooltip preview=false fresh=0
  if [[ "$mode" == 1 ]]; then fresh=1; fi
  # A valid live reply means startup succeeded even if the backend has not
  # published a readable state cache yet.
  DDC_LAST_STATUS_OK=false

  if { [[ "$fresh" != 1 ]] || adjustment_outstanding "$monitor"; } &&
      read -r cur max < <(read_preview_status "$monitor"); then
    preview=true
  else
    if [[ "$mode" == cached ]]; then
      if ! read -r cur max _ < <(read_status_record "$(state_file "$monitor")"); then
        cur="" max=""
      fi
    elif [[ "$fresh" == 1 ]] || ! read -r cur max < <(read_cached_status "$monitor"); then
      if ! read -r cur max < <(query_status "$monitor" "$fresh"); then
        cur="" max=""
      fi
    fi
    if [[ -z "$cur" || -z "$max" ]]; then
        jq -cn \
          --arg monitor "$monitor" \
          '{
            text:"",
            tooltip:("Brightness " + $monitor + ": unavailable"),
            class:["error"]
          }'
        return 0
    fi
  fi

  percent=$(((cur * 100 + max / 2) / max))
  if [[ "$preview" == true ]]; then
    tooltip="Brightness ${monitor}: ${percent}% target (pending)"
  else
    tooltip="Brightness ${monitor}: ${percent}%"
  fi
  tooltip+="
Hover briefly, then scroll to adjust this display
Left/right click to toggle Quick Settings"

  jq -cn \
    --arg text " ${percent}%" \
    --arg tooltip "$tooltip" \
    --argjson percentage "$percent" \
    --argjson pending "$preview" \
    '{
      text:$text,
      tooltip:$tooltip,
      class:(["ddc-brightness"] + (if $pending then ["pending"] else [] end)),
      percentage:$percentage,
      pending:$pending
    }'
  DDC_LAST_STATUS_OK=true
}

print_status() {
  local monitor

  monitor="$(resolve_monitor)" || {
    jq -cn \
      '{text:"",tooltip:"No Hyprland monitor found",class:["error"]}'
    return 0
  }

  print_status_for_monitor "$monitor" "${1:-0}"
}

watch_state_events() {
  local monitor="$1" state_name preview_name

  state_name="$(basename "$(state_file "$monitor")")"
  preview_name="$(basename "$(preview_file "$monitor")")"
  mkdir -p "$CACHE_DIR"

  python3 - "$CACHE_DIR" "$state_name" "$preview_name" \
    "$PREVIEW_MAX_AGE_MS" "$$" <<'PY'
import ctypes
import os
import select
import struct
import sys
import signal
import time

signal.signal(signal.SIGPIPE, signal.SIG_DFL)

watch_dir = os.fsencode(sys.argv[1])
state_target = sys.argv[2]
preview_target = sys.argv[3]
preview_max_age_ms = int(sys.argv[4])
owner_pid = int(sys.argv[5])
targets = {state_target, preview_target}
preview_path = os.path.join(sys.argv[1], preview_target)

def owner_is_alive():
    try:
        os.kill(owner_pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

IN_CLOSE_WRITE = 0x00000008
IN_MOVED_TO = 0x00000080
IN_DELETE = 0x00000200
# IN_CREATE fires before the writer has finished the record. Reading at
# creation can falsely retry DDC while the startup status is being written.
# IN_CLOSE_WRITE and IN_MOVED_TO cover completed writes (direct or atomic).
mask = IN_CLOSE_WRITE | IN_MOVED_TO | IN_DELETE

libc = ctypes.CDLL(None, use_errno=True)
init = libc.inotify_init1
init.argtypes = [ctypes.c_int]
init.restype = ctypes.c_int
add_watch = libc.inotify_add_watch
add_watch.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32]
add_watch.restype = ctypes.c_int

fd = init(os.O_CLOEXEC)
if fd < 0:
    raise OSError(ctypes.get_errno(), "inotify_init1 failed")

wd = add_watch(fd, watch_dir, mask)
if wd < 0:
    raise OSError(ctypes.get_errno(), "inotify_add_watch failed")

print("ready", flush=True)

header = struct.Struct("iIII")
while True:
    if not owner_is_alive():
        break

    readable, _, _ = select.select([fd], [], [], 0.25)

    if not owner_is_alive():
        break

    if not readable:
        try:
            with open(preview_path, "r", encoding="utf-8") as preview:
                fields = preview.readline().split()
            if len(fields) >= 3:
                timestamp = int(fields[2])
                age = int(time.time() * 1000) - timestamp
                if age > preview_max_age_ms:
                    os.unlink(preview_path)
        except (FileNotFoundError, PermissionError, ValueError, OSError):
            pass
        continue

    data = os.read(fd, 65536)
    offset = 0
    changed = False

    while offset + header.size <= len(data):
        _wd, event_mask, _cookie, name_len = header.unpack_from(data, offset)
        offset += header.size
        raw_name = data[offset:offset + name_len]
        offset += name_len
        name = raw_name.split(b"\0", 1)[0].decode(errors="replace")
        if name in targets and event_mask & mask:
            changed = True

    if changed:
        print("changed", flush=True)
PY
}

print_startup_status_for_monitor() {
  local monitor="$1" attempt

  # Display controllers can appear shortly after the bar starts at login.
  for ((attempt = 1; attempt <= WATCH_STARTUP_ATTEMPTS; attempt += 1)); do
    print_status_for_monitor "$monitor"

    if [[ ${DDC_LAST_STATUS_OK:-false} == true ]] \
      || read_preview_status "$monitor" >/dev/null \
      || read_cached_status "$monitor" >/dev/null; then
      return 0
    fi

    if (( attempt < WATCH_STARTUP_ATTEMPTS )); then
      sleep "$WATCH_STARTUP_INTERVAL"
    fi
  done

  return 0
}

watch_status() {
  local monitor event

  monitor="$(resolve_monitor)" || {
    print_status
    exec sleep infinity
  }

  if ! command -v python3 >/dev/null 2>&1; then
    print_status_for_monitor "$monitor"
    exec sleep infinity
  fi

  while IFS= read -r event; do
    case "$event" in
      ready)
        print_startup_status_for_monitor "$monitor"
        ;;
      changed)
        print_status_for_monitor "$monitor"
        ;;
    esac
  done < <(watch_state_events "$monitor")

  exec sleep infinity
}

update_preview_for_adjustment() {
  local monitor="$1" direction="$2" cur="$3" max="$4" delta current_percent target_percent target

  delta="$STEP"
  [[ "$direction" == "down" ]] && delta=$((-STEP))

  current_percent=$(( (cur * 100 + max / 2) / max ))
  target_percent=$((current_percent + delta))
  (( target_percent < 0 )) && target_percent=0
  (( target_percent > 100 )) && target_percent=100
  target=$(( (max * target_percent + 50) / 100 ))

  write_preview_status "$monitor" "$target" "$max"
}

adjust() (
  local direction="$1"
  local monitor cur="" max="" _timestamp lock_file lock_fd

  # Bar.qml supplies the exact output that received the wheel event. Honor it
  # first to avoid extra Hyprland queries and prevent pointer movement between
  # the QML event and this detached helper from changing the target display.
  monitor="$(resolve_monitor)" || return 1

  # Concurrent bar clients must not both advance the same previous preview.
  # Hold this lock only for read/enqueue/publish; close it in the controller
  # so the detached hardware worker cannot inherit bar-client ownership.
  (umask 077; mkdir -p -- "$CACHE_DIR") || return 1
  lock_file="$CACHE_DIR/preview_${monitor}.lock"
  [[ ! -L "$lock_file" ]] || return 1
  if [[ -e "$lock_file" ]]; then
    [[ -f "$lock_file" && -O "$lock_file" ]] || return 1
  fi
  exec {lock_fd}>>"$lock_file" || return 1
  flock -w 5 "$lock_fd" || return 1

  # Snapshot before dispatch: a fast worker may otherwise publish the
  # increment before this client reads state, causing a double preview step.
  if ! read -r cur max < <(read_preview_status "$monitor"); then
    if ! read -r cur max _timestamp < <(read_status_record "$(state_file "$monitor")"); then
      cur=""
      max=""
    fi
  fi

  HYPR_DDC_NOTIFY=0 \
    HYPR_DDC_DEBOUNCE_MS="$SCROLL_DEBOUNCE_MS" \
    HYPR_DDC_MAX_WAIT_MS="$SCROLL_MAX_WAIT_MS" \
    "$BRIGHTNESS_SCRIPT" --monitor "$monitor" "$direction" "$STEP" {lock_fd}>&- || return 1

  if [[ -n "$cur" && -n "$max" ]]; then
    update_preview_for_adjustment "$monitor" "$direction" "$cur" "$max"
  fi
)

toggle_quick_settings() {
  local quickshell_manager profile
  if [[ "${XDG_CURRENT_DESKTOP:-}" == "sway" && -n "${SWAYSOCK:-}" ]]; then
    quickshell_manager="${XDG_CONFIG_HOME:-$HOME/.config}/sway/awtarchy/scripts/quickshell.sh"
    profile="awtarchy-sway"
  else
    quickshell_manager="${XDG_CONFIG_HOME:-$HOME/.config}/hypr/scripts/quickshell.sh"
    profile="awtarchy"
  fi

  if qs -c "$profile" ipc call quicksettings toggle >/dev/null 2>&1; then
    return 0
  fi

  "$quickshell_manager" start >/dev/null 2>&1 || true
  qs -c "$profile" ipc call quicksettings toggle >/dev/null
}

case "${1:-status}" in
  status|"")
    print_status
    ;;
  refresh)
    print_status 1
    ;;
  cached)
    print_status cached
    ;;
  watch)
    watch_status
    ;;
  up)
    adjust up
    ;;
  down)
    adjust down
    ;;
  menu)
    toggle_quick_settings
    ;;
  *)
    printf 'Usage: %s {status|refresh|cached|watch|up|down|menu}\n' "$0" >&2
    exit 2
    ;;
esac
