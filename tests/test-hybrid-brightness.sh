#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
CONTROLLER_SOURCE="${ROOT}/config/hypr/scripts/hypr-ddc-brightness.sh"
BAR_MODULE_SOURCE="${ROOT}/config/hypr/scripts/ddc_brightness.sh"
QUICKSETTINGS_CORE="${ROOT}/config/hypr/scripts/hypr_quicksettings_core.sh"
QUICKSETTINGS_BACKEND="${ROOT}/config/hypr/scripts/hypr_quicksettings.sh"
QUICK_SETTINGS="${ROOT}/config/quickshell/awtarchy/QuickSettings.qml"
AUDIO_LIMIT_STATE="${ROOT}/config/quickshell/awtarchy/AudioLimitState.qml"
BAR_QML="${ROOT}/config/quickshell/awtarchy/Bar.qml"
HYPR_CONFIG="${ROOT}/config/hypr/hyprland.lua"
TMP="$(mktemp -d)"
CONTROLLER="${TMP}/hypr-ddc-brightness.sh"
BAR_MODULE="${TMP}/ddc_brightness.sh"

cleanup() {
  # The final external-monitor test also launches an asynchronous worker.
  # Wait for all processes using this test's unique copied controller, not
  # just one connector's stale PID file. Never signal an unrelated PID.
  if ! python3 - "$CONTROLLER" <<'PY'
import os
from pathlib import Path
import sys
import time

controller = os.fsencode(sys.argv[1])
deadline = time.monotonic() + 12
quiet = 0
while time.monotonic() < deadline:
    active = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit() or int(entry.name) == os.getpid():
            continue
        try:
            if entry.stat().st_uid != os.getuid():
                continue
            argv = (entry / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if controller in argv:
            active.append(entry.name)
    quiet = 0 if active else quiet + 1
    if quiet >= 3:
        sys.exit(0)
    time.sleep(0.05)
print("Brightness test workers did not settle:", active, file=sys.stderr)
sys.exit(1)
PY
  then
    printf 'Preserving brightness test evidence: %s\n' "$TMP" >&2
    return 1
  fi
  rm -rf -- "$TMP"
}
trap cleanup EXIT
# Preserve the failed command and line number if an early assertion exits silently.
report_hybrid_error() {
  local code="$1" line="$2" failed_command="$3"
  printf 'FAIL: hybrid brightness at line %s (status %s): %s\\n' \
    "$line" "$code" "$failed_command" >&2
}
trap 'report_hybrid_error "$?" "$LINENO" "$BASH_COMMAND"' ERR

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

command -v jq >/dev/null 2>&1 || fail "jq is required"
install -m 0755 "$CONTROLLER_SOURCE" "$CONTROLLER"
install -m 0755 "$BAR_MODULE_SOURCE" "$BAR_MODULE"

fakebin="${TMP}/fakebin"
config_home="${TMP}/config"
cache_home="${TMP}/cache"
runtime_dir="${TMP}/runtime"
backlight_root="${TMP}/sys/class/backlight"
backlight_target="${TMP}/sys/devices/pci0000:00/0000:00:02.0/drm/card2/card2-LVDS-1/intel_backlight"
monitor_json="${TMP}/monitors.json"
brightness_state="${TMP}/brightness.state"
brightness_log="${TMP}/brightness.log"
notify_log="${TMP}/notify.log"
ddc_state="${TMP}/ddc.state"
ddc_log="${TMP}/ddc.log"

mkdir -p \
  "$fakebin" \
  "$config_home/hypr" \
  "$cache_home" \
  "$runtime_dir" \
  "$backlight_root" \
  "$backlight_target"
ln -s "$backlight_target" "$backlight_root/intel_backlight"

printf '%s\n' '2458 4710' >"$brightness_state"
printf '%s\n' '40 100' >"$ddc_state"
: >"$brightness_log"
: >"$notify_log"
: >"$ddc_log"

cat >"${fakebin}/hyprctl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ $* == '-j monitors' ]]; then
  cat "${AWTARCHY_TEST_MONITOR_JSON:?}"
  exit 0
fi
exit 2
EOF

cat >"${fakebin}/brightnessctl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"${AWTARCHY_TEST_BRIGHTNESS_LOG:?}"

device=""
operation=""
value=""
while (( $# )); do
  case "$1" in
    -c|--class|-d|--device)
      [[ "$1" == -d || "$1" == --device ]] && device="${2:-}"
      shift 2
      ;;
    -q|--quiet|-m|--machine-readable)
      shift
      ;;
    info|get|max)
      operation="$1"
      shift
      ;;
    set)
      operation="$1"
      value="${2:-}"
      shift 2
      ;;
    *)
      shift
      ;;
  esac
done

[[ "$device" == intel_backlight ]] || exit 3
read -r current maximum <"${AWTARCHY_TEST_BRIGHTNESS_STATE:?}"
percent=$(( (current * 100 + maximum / 2) / maximum ))

case "$operation" in
  info)
    printf 'intel_backlight,backlight,%s,%s%%,%s\n' "$current" "$percent" "$maximum"
    ;;
  get)
    printf '%s\n' "$current"
    ;;
  max)
    printf '%s\n' "$maximum"
    ;;
  set)
    [[ "$value" =~ ^[0-9]+%$ ]] || exit 4
    percent="${value%%%}"
    (( percent >= 0 && percent <= 100 )) || exit 5
    current=$(( (maximum * percent + 50) / 100 ))
    # The fake sysfs state is a regular file. Atomic replacement prevents
    # readers from seeing a truncated file during concurrent worker writes.
    state_tmp="$(mktemp "${AWTARCHY_TEST_BRIGHTNESS_STATE:?}.tmp.XXXXXXXX")"
    printf '%s %s\n' "$current" "$maximum" >"$state_tmp"
    mv -f -- "$state_tmp" "${AWTARCHY_TEST_BRIGHTNESS_STATE:?}"
    ;;
  *)
    exit 6
    ;;
esac
EOF

cat >"${fakebin}/ddcutil" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"${AWTARCHY_TEST_DDC_LOG:?}"
args=("$@")

for index in "${!args[@]}"; do
  case "${args[$index]}" in
    getvcp)
      read -r current maximum <"${AWTARCHY_TEST_DDC_STATE:?}"
      printf 'VCP code 0x10 (Brightness): current value = %s, max value = %s\n' \
        "$current" "$maximum"
      exit 0
      ;;
    setvcp)
      target="${args[$((index + 2))]:-}"
      [[ "$target" =~ ^[0-9]+$ ]] || exit 7
      read -r _current maximum <"${AWTARCHY_TEST_DDC_STATE:?}"
      state_tmp="$(mktemp "${AWTARCHY_TEST_DDC_STATE:?}.tmp.XXXXXXXX")"
      printf '%s %s\n' "$target" "$maximum" >"$state_tmp"
      mv -f -- "$state_tmp" "${AWTARCHY_TEST_DDC_STATE:?}"
      exit 0
      ;;
  esac
done

exit 8
EOF

cat >"${fakebin}/notify-send" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"${AWTARCHY_TEST_NOTIFY_LOG:?}"
EOF

chmod 0755 "${fakebin}/"*

write_monitor() {
  local connector="$1" make="$2" model="$3" serial="$4"
  jq -cn \
    --arg connector "$connector" \
    --arg make "$make" \
    --arg model "$model" \
    --arg serial "$serial" \
    '[{
      name:$connector,
      make:$make,
      model:$model,
      serial:$serial,
      description:($make + " " + $model),
      focused:true
    }]' >"$monitor_json"
}

run_controller_mode() {
  local notify_mode="$1" debounce_ms="$2" max_wait_ms="$3"
  shift 3
  env \
    PATH="${fakebin}:$PATH" \
    HOME="$TMP" \
    XDG_CONFIG_HOME="$config_home" \
    XDG_CACHE_HOME="$cache_home" \
    XDG_RUNTIME_DIR="$runtime_dir" \
    HYPR_BACKLIGHT_SYSFS_DIR="$backlight_root" \
    HYPR_DDC_NOTIFY="$notify_mode" \
    HYPR_DDC_DEBOUNCE_MS="$debounce_ms" \
    HYPR_DDC_MAX_WAIT_MS="$max_wait_ms" \
    AWTARCHY_TEST_MONITOR_JSON="$monitor_json" \
    AWTARCHY_TEST_BRIGHTNESS_STATE="$brightness_state" \
    AWTARCHY_TEST_BRIGHTNESS_LOG="$brightness_log" \
    AWTARCHY_TEST_NOTIFY_LOG="$notify_log" \
    AWTARCHY_TEST_DDC_STATE="$ddc_state" \
    AWTARCHY_TEST_DDC_LOG="$ddc_log" \
    "$CONTROLLER" "$@"
}

run_controller() {
  run_controller_mode 0 10 100 "$@"
}

write_monitor "LVDS-1" "AU Optronics" "0x203E" ""
internal_status="$(run_controller --monitor LVDS-1 status)"
grep -Fxq 'conn=LVDS-1' <<<"$internal_status" || fail "internal connector was not selected"
grep -Fxq 'cur=52' <<<"$internal_status" || fail "internal raw brightness was not normalized"
grep -Fxq 'max=100' <<<"$internal_status" || fail "internal brightness maximum was not normalized"
grep -Fxq 'backend=backlight' <<<"$internal_status" || fail "LVDS did not use the backlight backend"
grep -Fxq 'device=intel_backlight' <<<"$internal_status" || fail "LVDS did not map to intel_backlight"
[[ ! -s "$ddc_log" ]] || fail "internal brightness invoked ddcutil"

bar_json="$(
  env \
    PATH="${fakebin}:$PATH" \
    HOME="$TMP" \
    XDG_CONFIG_HOME="$config_home" \
    XDG_CACHE_HOME="$cache_home" \
    XDG_RUNTIME_DIR="$runtime_dir" \
    HYPR_BRIGHTNESS_SCRIPT="$CONTROLLER" \
    HYPR_BACKLIGHT_SYSFS_DIR="$backlight_root" \
    HYPR_DDC_NOTIFY=0 \
    AWTARCHY_OUTPUT_NAME=LVDS-1 \
    AWTARCHY_TEST_MONITOR_JSON="$monitor_json" \
    AWTARCHY_TEST_BRIGHTNESS_STATE="$brightness_state" \
    AWTARCHY_TEST_BRIGHTNESS_LOG="$brightness_log" \
    AWTARCHY_TEST_DDC_STATE="$ddc_state" \
    AWTARCHY_TEST_DDC_LOG="$ddc_log" \
    "$BAR_MODULE" status
)"
[[ $(jq -r '.percentage' <<<"$bar_json") == 52 ]] \
  || fail "bar did not expose internal-panel percentage"
[[ $(jq -r '.tooltip' <<<"$bar_json") != *DDC* ]] \
  || fail "bar still described the internal panel as DDC"

run_controller --monitor LVDS-1 set 40
grep -Fq 'set 40%' "$brightness_log" || fail "internal set did not use a logical percentage"
internal_status="$(run_controller --monitor LVDS-1 status)"
grep -Fxq 'cur=40' <<<"$internal_status" || fail "internal set did not update brightness"

run_controller --monitor LVDS-1 up 5
for _ in {1..100}; do
  IFS=' ' read -r raw maximum <"$brightness_state"
  [[ $raw == 2120 && $maximum == 4710 ]] && break
  sleep 0.05
done
[[ $raw == 2120 && $maximum == 4710 ]] \
  || fail "debounced internal adjustment did not apply five percentage points"

# A bar request must be able to make an already-running, slower keybind worker
# write immediately. Worker timing is batch metadata, not inherited forever from
# whichever input source happened to spawn the worker.
: >"$notify_log"
run_controller_mode 1 500 1000 --monitor LVDS-1 up 5
sleep 0.05
run_controller_mode 0 0 500 --monitor LVDS-1 up 5
active_scroll_applied=false
for _ in {1..12}; do
  IFS=' ' read -r raw maximum <"$brightness_state"
  if [[ $raw == 2591 && $maximum == 4710 ]]; then
    active_scroll_applied=true
    break
  fi
  sleep 0.02
done
[[ "$active_scroll_applied" == true ]] \
  || fail "bar brightness request did not lower an existing worker batch to immediate write timing"
for _ in {1..100}; do
  if grep -Fq 'Brightness LVDS-1' "$notify_log"; then
    break
  fi
  sleep 0.02
done
grep -Fq 'Brightness LVDS-1' "$notify_log" \
  || fail "keybind-style timing batch did not finish its expected notification"

# A silent bar-style adjustment followed by a notifying keybind-style adjustment
# can share one worker. Notification intent must be accumulated per batch rather
# than inherited from whichever request happened to create the worker.
: >"$notify_log"
run_controller_mode 0 250 500 --monitor LVDS-1 up 5
sleep 0.05
run_controller_mode 1 250 500 --monitor LVDS-1 up 5
for _ in {1..100}; do
  if grep -Fq 'Brightness LVDS-1' "$notify_log"; then
    break
  fi
  sleep 0.05
done
grep -Fq 'Brightness LVDS-1' "$notify_log" \
  || fail "keybind-style brightness feedback was lost when a silent request started the worker"

: >"$notify_log"
run_controller_mode 0 80 200 --monitor LVDS-1 up 5
sleep 0.4
[[ ! -s "$notify_log" ]] \
  || fail "silent brightness adjustment emitted a routine notification"

# Wait for kernel ownership to become available, not for a diagnostic
# PID that may be stale or reused by another process.
preview_runtime="$runtime_dir/hypr-ddc-brightness-$(id -u)"
preview_worker_lock="$preview_runtime/worker_LVDS-1.lock"
for _ in {1..120}; do
  if flock -n "$preview_worker_lock" true; then break; fi
  sleep 0.05
done
# Hold ownership ourselves so both requests are deterministically queued.
# No scheduler timing or arbitrary debounce delay decides this fixture.
exec {preview_worker_fd}>>"$preview_worker_lock"
flock -w 5 "$preview_worker_fd" || fail "previous brightness worker did not settle before preview test"

# Bar preview must advance even when a pending worker has not yet applied
# its previous request. Keep the production timing defaults unchanged.
env \
  PATH="${fakebin}:$PATH" \
  HOME="$TMP" \
  XDG_CONFIG_HOME="$config_home" \
  XDG_CACHE_HOME="$cache_home" \
  XDG_RUNTIME_DIR="$runtime_dir" \
  HYPR_BRIGHTNESS_SCRIPT="$CONTROLLER" \
  HYPR_BACKLIGHT_SYSFS_DIR="$backlight_root" \
  AWTARCHY_OUTPUT_NAME=LVDS-1 \
  AWTARCHY_DDC_SCROLL_DEBOUNCE_MS=3000 \
  AWTARCHY_DDC_SCROLL_MAX_WAIT_MS=4000 \
  AWTARCHY_TEST_MONITOR_JSON="$monitor_json" \
  AWTARCHY_TEST_BRIGHTNESS_STATE="$brightness_state" \
  AWTARCHY_TEST_BRIGHTNESS_LOG="$brightness_log" \
  AWTARCHY_TEST_NOTIFY_LOG="$notify_log" \
  AWTARCHY_TEST_DDC_STATE="$ddc_state" \
  AWTARCHY_TEST_DDC_LOG="$ddc_log" \
  "$BAR_MODULE" up {preview_worker_fd}>&-
preview_file="$cache_home/hypr-ddc-brightness/preview_LVDS-1.tsv"
read -r preview_once preview_max _preview_ts <"$preview_file"
# Reproduce the reported CI race: a previous asynchronous hardware-cache write
# can land after the first optimistic wheel target but still represent an older
# brightness value. The next scroll must advance from the live preview.
state_file="$cache_home/hypr-ddc-brightness/state_LVDS-1.tsv"
read -r previous_cur previous_max _previous_ts <"$state_file"
# Simulate a delayed second event without sleeping or depending on CI load.
# The previous fixed 1s window drops this preview even with work pending.
printf '%s\t%s\t%s\n' "$preview_once" "$preview_max" "$((_preview_ts - 1500))" >"$preview_file"
printf '%s\t%s\t%s\n' "$previous_cur" "$previous_max" "$((_preview_ts + 1))" >"$state_file"
env \
  PATH="${fakebin}:$PATH" \
  HOME="$TMP" \
  XDG_CONFIG_HOME="$config_home" \
  XDG_CACHE_HOME="$cache_home" \
  XDG_RUNTIME_DIR="$runtime_dir" \
  HYPR_BRIGHTNESS_SCRIPT="$CONTROLLER" \
  HYPR_BACKLIGHT_SYSFS_DIR="$backlight_root" \
  AWTARCHY_OUTPUT_NAME=LVDS-1 \
  AWTARCHY_DDC_SCROLL_DEBOUNCE_MS=3000 \
  AWTARCHY_DDC_SCROLL_MAX_WAIT_MS=4000 \
  AWTARCHY_TEST_MONITOR_JSON="$monitor_json" \
  AWTARCHY_TEST_BRIGHTNESS_STATE="$brightness_state" \
  AWTARCHY_TEST_BRIGHTNESS_LOG="$brightness_log" \
  AWTARCHY_TEST_NOTIFY_LOG="$notify_log" \
  AWTARCHY_TEST_DDC_STATE="$ddc_state" \
  AWTARCHY_TEST_DDC_LOG="$ddc_log" \
  "$BAR_MODULE" up {preview_worker_fd}>&-
read -r preview_twice preview_max _preview_ts <"$preview_file"
(( preview_twice == preview_once + 5 )) \
  || fail "bar brightness preview did not advance for consecutive wheel events: first=$preview_once second=$preview_twice"
[[ "$preview_max" == 100 ]] \
  || fail "bar brightness preview lost the logical maximum"

[[ $(<"$preview_runtime/pending_LVDS-1.txt") == 10 ]] ||
  fail "bar did not queue exactly two five-point adjustments"
flock -u "$preview_worker_fd"
exec {preview_worker_fd}>&-
# Start the real worker only after both previews have been checked.
run_controller_mode 0 0 500 --worker LVDS-1 &
preview_worker_pid=$!

state_file="$cache_home/hypr-ddc-brightness/state_LVDS-1.tsv"
settled=false
for _ in {1..160}; do
  if [[ -r "$state_file" ]]; then
    read -r settled_cur _settled_max _settled_ts <"$state_file" || true
    if [[ "${settled_cur:-}" == "$preview_twice" ]]; then
      settled=true
      break
    fi
  fi
  sleep 0.05
done
[[ "$settled" == true ]] \
  || fail "hardware brightness state did not converge to the optimistic bar target"
wait "$preview_worker_pid" || fail "preview worker did not exit cleanly"
[[ ! -s "$notify_log" ]] \
  || fail "bar brightness scrolling emitted a routine notification"

# A backend that completes immediately must not cause the bar to add the
# same increment a second time. Use an isolated connector/cache record.
fast_backend="$TMP/fast-brightness-backend"
cat >"$fast_backend" <<'SH'
#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == --monitor && "$2" == DP-preview && "$3" == up ]] || exit 2
[[ "$4" == 5 ]] || exit 2
file="$XDG_CACHE_HOME/hypr-ddc-brightness/state_DP-preview.tsv"
read -r cur max _ <"$file"
if [[ "${AWTARCHY_TEST_FAST_FAIL:-0}" == 1 ]]; then exit 71; fi
tmp="$(mktemp "$file.tmp.XXXXXX")"
printf '%s\t%s\t%s\n' "$((cur + 5))" "$max" "$(date +%s%3N)" >"$tmp"
mv -f -- "$tmp" "$file"
SH
chmod 0755 "$fast_backend"
fast_cache="$cache_home/hypr-ddc-brightness"
printf '40\t100\t%s\n' "$(date +%s%3N)" >"$fast_cache/state_DP-preview.tsv"
run_fast_bar() {
  env HOME="$TMP" XDG_CACHE_HOME="$cache_home" XDG_RUNTIME_DIR="$runtime_dir" \
    HYPR_BRIGHTNESS_SCRIPT="$fast_backend" AWTARCHY_OUTPUT_NAME=DP-preview \
    AWTARCHY_TEST_FAST_FAIL="${1:-0}" "$BAR_MODULE" up
}
run_fast_bar
read -r fast_preview _ _ <"$fast_cache/preview_DP-preview.tsv"
[[ "$fast_preview" == 45 ]] || fail "fast hardware write double-counted preview"
run_fast_bar &
fast_client_a=$!
run_fast_bar &
fast_client_b=$!
wait "$fast_client_a" || fail "first concurrent bar request failed"
wait "$fast_client_b" || fail "second concurrent bar request failed"
read -r fast_preview _ _ <"$fast_cache/preview_DP-preview.tsv"
read -r fast_actual _ _ <"$fast_cache/state_DP-preview.tsv"
[[ "$fast_preview" == 55 && "$fast_actual" == 55 ]] ||
  fail "concurrent bar clients failed to serialize preview and hardware requests"
cp -- "$fast_cache/preview_DP-preview.tsv" "$TMP/preview-before-failure"
if run_fast_bar 1; then fail "failed backend reported success"; fi
cmp -s -- "$TMP/preview-before-failure" "$fast_cache/preview_DP-preview.tsv" ||
  fail "failed backend published an optimistic preview"

edp_target="${TMP}/sys/devices/pci0000:00/0000:00:02.0/drm/card2/card2-eDP-1/intel_backlight"
mkdir -p "$edp_target"
ln -sfn "$edp_target" "$backlight_root/intel_backlight"
write_monitor "eDP-1" "Internal" "Panel" ""
edp_status="$(run_controller --monitor eDP-1 status)"
grep -Fxq 'backend=backlight' <<<"$edp_status" || fail "eDP did not use the backlight backend"
grep -Fxq 'device=intel_backlight' <<<"$edp_status" || fail "eDP did not map to intel_backlight"

printf '%s\n' 'DP-1=7' >"$config_home/hypr/ddcutil-bus-map.conf"
write_monitor "DP-1" "Dell Inc." "U2720Q" "ABC123"
brightness_calls_before="$(wc -l <"$brightness_log")"
external_status="$(run_controller --monitor DP-1 status)"
grep -Fxq 'conn=DP-1' <<<"$external_status" || fail "external connector was not selected"
grep -Fxq 'cur=40' <<<"$external_status" || fail "external DDC brightness changed unexpectedly"
grep -Fxq 'max=100' <<<"$external_status" || fail "external DDC maximum changed unexpectedly"
grep -Fxq 'backend=ddc' <<<"$external_status" || fail "external monitor did not use DDC"
grep -Fxq 'bus=7' <<<"$external_status" || fail "external monitor lost its configured DDC bus"

run_controller --monitor DP-1 set 45
IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
[[ $ddc_current == 45 && $ddc_maximum == 100 ]] || fail "external DDC write failed"
[[ $(wc -l <"$brightness_log") == "$brightness_calls_before" ]] \
  || fail "external DDC brightness invoked brightnessctl"
grep -Fq -- '--bus 7' "$ddc_log" || fail "external DDC command did not retain its bus selection"

# Simulate a monitor profile change within the ordinary cache lifetime.
printf '%s\n' '65 100' >"$ddc_state"
printf '45\t100\t%s\n' "$(( $(date +%s%3N) - 1000 ))" >"$cache_home/hypr-ddc-brightness/state_DP-1.tsv"
run_external_bar() {
  env PATH="${fakebin}:$PATH" HOME="$TMP" XDG_CONFIG_HOME="$config_home" \
    XDG_CACHE_HOME="$cache_home" XDG_RUNTIME_DIR="$runtime_dir" \
    HYPR_BRIGHTNESS_SCRIPT="$CONTROLLER" HYPR_BACKLIGHT_SYSFS_DIR="$backlight_root" \
    AWTARCHY_OUTPUT_NAME=DP-1 AWTARCHY_TEST_MONITOR_JSON="$monitor_json" \
    AWTARCHY_TEST_DDC_STATE="$ddc_state" AWTARCHY_TEST_DDC_LOG="$ddc_log" \
    "$BAR_MODULE" "$@"
}
[[ $(run_external_bar status | jq -r '.percentage') == 45 ]] ||
  fail "ordinary status did not use the cached value"
[[ $(run_external_bar cached | jq -r '.percentage') == 45 ]] ||
  fail "cached status did not use the cached value"
reads_before_cached="$(grep -c getvcp "$ddc_log")"
run_external_bar cached >/dev/null
cached_controller="$(run_controller --monitor DP-1 cached-status)"
grep -Fxq 'cur=45' <<<"$cached_controller" || fail "cached controller state missing"
[[ $(grep -c getvcp "$ddc_log") == "$reads_before_cached" ]] ||
  fail "cached status unexpectedly polled physical brightness"
[[ $(run_external_bar refresh | jq -r '.percentage') == 65 ]] ||
  fail "interaction refresh did not discover physical brightness within TTL"
reads_before_coalesce="$(grep -c getvcp "$ddc_log")"
run_external_bar refresh >/dev/null
[[ $(grep -c getvcp "$ddc_log") == "$reads_before_coalesce" ]] ||
  fail "adjacent interaction refresh duplicated physical query"
run_controller --monitor DP-1 set 45

# Scroll/keybind steps are percentage points, even when the monitor exposes a
# native DDC range other than 0-100.
printf '%s\n' '80 200' >"$ddc_state"
rm -f "$cache_home/hypr-ddc-brightness/state_DP-1.tsv"
external_scaled_status="$(run_controller --monitor DP-1 status)"
grep -Fxq 'cur=80' <<<"$external_scaled_status" || fail "scaled DDC test did not start at raw 80"
grep -Fxq 'max=200' <<<"$external_scaled_status" || fail "scaled DDC test did not expose native max 200"

run_controller --monitor DP-1 set-percent 45
IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
[[ $ddc_current == 90 && $ddc_maximum == 200 ]] \
  || fail "cached percentage DDC write did not scale 45 percent to the native range"

run_controller --monitor DP-1 up 5
for _ in {1..100}; do
  IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
  [[ $ddc_current == 100 && $ddc_maximum == 200 ]] && break
  sleep 0.05
done
[[ $ddc_current == 100 && $ddc_maximum == 200 ]] \
  || fail "five-point DDC brightness step did not scale against the monitor native range"

# Real worker lifecycle: ignore an obsolete PID even if it points to a
# live unrelated process, and serialize a burst of simultaneous requests.
worker_dir="$runtime_dir/hypr-ddc-brightness-$(id -u)"
worker_lock="$worker_dir/worker_DP-1.lock"
for _ in {1..120}; do
  if flock -n "$worker_lock" true; then break; fi
  sleep 0.05
done
flock -n "$worker_lock" true || fail "external worker did not settle"
# First scroll after idle must read actual hardware even with fresh cache.
printf '%s\n' '120 200' >"$ddc_state"
run_controller --monitor DP-1 up 5
for _ in {1..100}; do
  IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
  [[ $ddc_current == 130 && $ddc_maximum == 200 ]] && break
  sleep 0.05
done
[[ $ddc_current == 130 && $ddc_maximum == 200 ]] ||
  fail "first scroll used stale brightness"
for _ in {1..120}; do
  if flock -n "$worker_lock" true; then break; fi
  sleep 0.05
done
flock -n "$worker_lock" true || fail "external refresh worker did not settle"
run_controller --monitor DP-1 set 100
reads_before_burst="$(grep -c getvcp "$ddc_log")"
printf '%s\n' "$$" >"$worker_dir/worker_DP-1.pid"
mkdir -p "$worker_dir/lock_DP-1.d" # legacy orphan mkdir lock
clients=()
for _ in {1..8}; do
  run_controller_mode 0 500 2000 --monitor DP-1 up 1 &
  clients+=("$!")
done
for client in "${clients[@]}"; do wait "$client" || fail "concurrent brightness client failed"; done
for _ in {1..140}; do
  IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
  [[ $ddc_current == 116 && $ddc_maximum == 200 ]] && break
  sleep 0.05
done
[[ $ddc_current == 116 && $ddc_maximum == 200 ]] ||
  fail "concurrent brightness requests were lost or applied twice"
for _ in {1..120}; do
  if flock -n "$worker_lock" true; then break; fi
  sleep 0.05
done
flock -n "$worker_lock" true || fail "burst worker did not settle"
[[ $(grep -c getvcp "$ddc_log") == "$((reads_before_burst + 1))" ]] ||
  fail "a single wheel burst should read physical brightness once"

# Interrupt a test-owned worker before debounce drains its pending batch.
# A subsequent request must recover the queue without killing or trusting
# any unrelated process. No physical monitor or real user state is involved.
run_controller_mode 0 3000 4000 --monitor DP-1 up 1
pid=""
for _ in {1..80}; do
  if [[ -r "$worker_dir/worker_DP-1.pid" ]]; then
    read -r pid <"$worker_dir/worker_DP-1.pid" || true
    if [[ "$pid" =~ ^[0-9]+$ ]] &&
       [[ -r "/proc/$pid/cmdline" ]] &&
       tr '\0' '\n' <"/proc/$pid/cmdline" | grep -Fxq -- "$CONTROLLER"; then
      break
    fi
  fi
  sleep 0.025
done
[[ "$pid" =~ ^[0-9]+$ && -r "/proc/$pid/cmdline" ]] ||
  fail "interrupt fixture worker not found"
tr '\0' '\n' <"/proc/$pid/cmdline" | grep -Fxq -- "$CONTROLLER" ||
  fail "refusing to signal an unrelated process"
kill -TERM "$pid"
for _ in {1..120}; do
  if flock -n "$worker_lock" true; then break; fi
  sleep 0.05
done
flock -n "$worker_lock" true || fail "interrupted worker retained its lock"
run_controller_mode 0 0 500 --monitor DP-1 up 1
for _ in {1..120}; do
  IFS=' ' read -r ddc_current ddc_maximum <"$ddc_state"
  [[ $ddc_current == 120 && $ddc_maximum == 200 ]] && break
  sleep 0.05
done
[[ $ddc_current == 120 && $ddc_maximum == 200 ]] ||
  fail "interrupted debounce batch did not recover on next request"

# Issue #113: a DDC monitor reporting max 0 (or non-numeric fields) is a
# read failure, not a cacheable measurement. The status/set paths must fail
# closed and the worker must report "read failed" instead of dying silently
# on a division by zero under set -euo pipefail.
printf '%s\n' '0 0' >"$ddc_state"
rm -f "$cache_home/hypr-ddc-brightness/state_DP-1.tsv"
if status_output="$(run_controller --monitor DP-1 status 2>&1)"; then
  fail "status accepted a DDC monitor reporting max 0"
fi
grep -Fq 'brightness read failed' <<<"$status_output" \
  || fail "status did not report the DDC max 0 read failure: $status_output"
if set_output="$(run_controller --monitor DP-1 set 45 2>&1)"; then
  fail "set accepted a DDC monitor reporting max 0"
fi
grep -Fq 'brightness read failed' <<<"$set_output" \
  || fail "set did not report the DDC max 0 read failure: $set_output"

: >"$notify_log"
run_controller_mode 1 10 100 --monitor DP-1 up 5
for _ in {1..200}; do
  grep -Fq 'read failed' "$notify_log" && break
  sleep 0.05
done
grep -Fq 'read failed' "$notify_log" \
  || fail "worker did not report the DDC max 0 read failure"

# A legitimate zero current value with a valid maximum is not a failure.
printf '%s\n' '0 100' >"$ddc_state"
rm -f "$cache_home/hypr-ddc-brightness/state_DP-1.tsv"
zero_current_status="$(run_controller --monitor DP-1 status)"
grep -Fxq 'cur=0' <<<"$zero_current_status" \
  || fail "status rejected a legitimate zero DDC current value"
grep -Fxq 'max=100' <<<"$zero_current_status" \
  || fail "status lost the valid DDC maximum"

# Restore a usable fixture state for any later sections.
printf '%s\n' '40 100' >"$ddc_state"
rm -f "$cache_home/hypr-ddc-brightness/state_DP-1.tsv"

grep -Fq 'AWTARCHY_DDC_SCROLL_DEBOUNCE_MS:-0' "$BAR_MODULE_SOURCE" \
  || fail "bar brightness does not request immediate hardware writes while scrolling"
# These assertions intentionally search for literal shell syntax in managed
# source files; the single quotes are not meant to expand here.
# shellcheck disable=SC2016
# shellcheck disable=SC2016
grep -Fq 'debounce_file="$rundir/debounce_${conn}.txt"' "$CONTROLLER_SOURCE" \
  || fail "brightness worker does not track debounce timing per input batch"
# shellcheck disable=SC2016
grep -Fq 'batch_debounce="$(read_uint_file "$debounce_file" "$DEBOUNCE_MS")"' "$CONTROLLER_SOURCE" \
  || fail "brightness worker does not honor source-aware batch timing"
grep -Fq 'AWTARCHY_DDC_SCROLL_MAX_WAIT_MS:-500' "$BAR_MODULE_SOURCE" \
  || fail "bar brightness still allows long continuous-scroll latency"
grep -Fq 'HYPR_DDC_NOTIFY=0' "$BAR_MODULE_SOURCE" \
  || fail "bar brightness adjustments do not suppress routine notifications"
# shellcheck disable=SC2016
grep -Fq 'HYPR_DDC_NOTIFY=0 run_quiet "$BRIGHTNESS_SCRIPT"' "$QUICKSETTINGS_CORE" \
  || fail "Quick Settings brightness adjustments do not suppress routine notifications"
# shellcheck disable=SC2016
grep -Fq 'brightness_quiet set-percent "$percent"' "$QUICKSETTINGS_BACKEND" \
  || fail "Quick Settings brightness drag does not use the cached percentage write path"
grep -Fq 'property int brightnessPreviewPercent: -1' "$QUICK_SETTINGS" \
  || fail "Quick Settings brightness lacks immediate optimistic feedback"
grep -Fq 'property int brightnessRequestedValue: -1' "$BAR_QML" \
  || fail "bar brightness lacks a local optimistic target"
grep -Fq 'brightnessDisplayValue + direction * brightnessStep' "$BAR_QML" \
  || fail "bar brightness does not update the visible value directly from the wheel event"
grep -Fq 'label: bar.brightnessDisplayText' "$BAR_QML" \
  || fail "horizontal bar brightness does not render the immediate optimistic value"
grep -Fq 'bar.brightnessDisplayValue + "%"' "$BAR_QML" \
  || fail "vertical bar brightness does not render the immediate optimistic value"
grep -Fq 'setBrightnessPercent(base + delta);' "$QUICK_SETTINGS" \
  || fail "Quick Settings +/- brightness does not route through the optimistic percentage setter"
grep -Fq 'brightnessPreviewPercent = next;' "$QUICK_SETTINGS" \
  || fail "Quick Settings brightness track does not update its visible target immediately"
grep -Fq 'if (pressed)' "$QUICK_SETTINGS" \
  || fail "Quick Settings tracks do not support held left-button dragging"
grep -Fq 'root.setBrightnessPercent(root.brightnessHoverPercent);' "$QUICK_SETTINGS" \
  || fail "Quick Settings brightness does not adjust continuously while dragging"
grep -Fq 'item.args[0] === "brightness-percent"' "$QUICK_SETTINGS" \
  || fail "Quick Settings brightness drag does not coalesce superseded hardware writes"
grep -Fq 'AudioLimitState.previewLimit(root.outputVolumeHoverPercent);' "$QUICK_SETTINGS" \
  || fail "Quick Settings maximum volume does not preview continuously while dragging"
grep -Fq 'AudioLimitState.setLimit(root.outputVolumeHoverPercent);' "$QUICK_SETTINGS" \
  || fail "Quick Settings maximum volume does not commit the dragged value on release"
grep -Fq 'function previewLimit(value)' "$AUDIO_LIMIT_STATE" \
  || fail "maximum volume state has no lightweight drag preview path"
# shellcheck disable=SC2016
grep -Fq '[[ "${HYPR_DDC_NOTIFY:-1}" == "0" ]] && return 0' "$CONTROLLER_SOURCE" \
  || fail "brightness controller no longer defaults notifications on for direct calls"
grep -Fq 'hl.bind("SUPER + ALT + equal", hl.dsp.exec_cmd(hypr_ddc_brightness .. " up 5"), {})' "$HYPR_CONFIG" \
  || fail "brightness increase keybind no longer calls the notifying controller directly"
grep -Fq 'hl.bind("SUPER + ALT + minus", hl.dsp.exec_cmd(hypr_ddc_brightness .. " down 5"), {})' "$HYPR_CONFIG" \
  || fail "brightness decrease keybind no longer calls the notifying controller directly"

printf '%s\n' "Hybrid brightness backend tests passed."
