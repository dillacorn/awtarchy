#!/usr/bin/env bash
# Awtarchy Quick Settings entrypoint.
# The existing UI implementation is kept in hypr_quicksettings_core.sh while
# this entrypoint wires Quickshell-specific controls into it.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
CORE_SCRIPT="${SCRIPT_DIR}/hypr_quicksettings_core.sh"
BAR_SETTINGS_SCRIPT="${SCRIPT_DIR}/quickshell_bar_settings.sh"

[[ -r "$CORE_SCRIPT" ]] || {
  printf 'missing: %s\n' "$CORE_SCRIPT" >&2
  exit 1
}

# Load the established Quick Settings implementation without executing its
# final main call. Overrides below remain small and isolated.
# shellcheck disable=SC1090
source <(sed '/^main "\$@"$/d' "$CORE_SCRIPT")

SCHED_EXT_AUTH_STATE_FILE="${STATE_DIR}/scxctl_authorized"

scxctl_auth_state_cached() {
  [[ -f "$SCHED_EXT_AUTH_STATE_FILE" && ! -L "$SCHED_EXT_AUTH_STATE_FILE" ]] \
    && grep -Fxq 'authorized' "$SCHED_EXT_AUTH_STATE_FILE" 2>/dev/null
}

scxctl_auth_state_mark() {
  local tmp="${SCHED_EXT_AUTH_STATE_FILE}.tmp.$$"

  mkdir -p -- "$STATE_DIR" 2>/dev/null || return 1
  (
    umask 077
    printf '%s\n' 'authorized' >"$tmp"
  ) || {
    rm -f -- "$tmp"
    return 1
  }
  if ! mv -fT -- "$tmp" "$SCHED_EXT_AUTH_STATE_FILE"; then
    rm -f -- "$tmp"
    return 1
  fi
}

scxctl_auth_state_clear() {
  rm -f -- "$SCHED_EXT_AUTH_STATE_FILE" 2>/dev/null || true
}

# scxctl get/list are read-only D-Bus queries and do not require root. Keep
# privileged scheduler mutations on the inherited restricted sudo helper path.
scxctl_run_capture() {
  local out rc=0

  scxctl_helper_is_safe || return 1
  case "${1:-}" in
    get|list)
      out="$(run_capture "$SCXCTL_HELPER" "$@")" || rc=$?
      printf '%s' "$out"
      return "$rc"
      ;;
  esac

  if (( EUID == 0 )); then
    out="$(run_capture "$SCXCTL_HELPER" "$@")" || rc=$?
    printf '%s' "$out"
    return "$rc"
  fi

  if ! sudo_can_run_scxctl_noninteractive; then
    return 1
  fi

  out="$(run_capture sudo -n "$SCXCTL_HELPER" "$@")" || rc=$?
  printf '%s' "$out"
  return "$rc"
}

MENU_ITEMS=(
  "Brightness"
  "Display"
  "Bar"
  "Night Light"
  "Vibrance"
  "Submap"
  "Wallpaper Picker"
  "sched-ext"
  "Stop sched-ext"
)

launch_terminal() {
  local self
  local toggle_rc=0
  self="$(readlink -f "${BASH_SOURCE[0]}")"

  # Tri-state contract from the core script: 0 closed, 1 no match,
  # 2 query/close failure (never launch a duplicate on 2; issue #111).
  close_existing_quicksettings || toggle_rc=$?
  case "$toggle_rc" in
    0)
      return 0
      ;;
    1)
      ;;
    *)
      hypr_notify 'Quick Settings: window state unavailable; not launching a duplicate'
      printf '%s\n' \
        'quick settings: could not verify existing windows; not launching a duplicate' >&2
      return 2
      ;;
  esac

  if [[ -t 1 ]]; then
    exec "$self" --ui
  fi

  if have_cmd foot; then
    exec foot --app-id="$TERM_CLASS" "$self" --ui
  fi

  printf '%s\n' 'Foot is required for the Awtarchy terminal interface.' >&2
  exit 127
}

select_bar() {
  if [[ ! -x "$BAR_SETTINGS_SCRIPT" ]]; then
    MSG="bar settings: missing $BAR_SETTINGS_SCRIPT"
    return 1
  fi

  if "$BAR_SETTINGS_SCRIPT" --embedded; then
    MSG='bar settings updated'
  else
    MSG='bar settings closed'
  fi
}

valid_scheduler() {
  local candidate="$1" scheduler
  for scheduler in "${SCHED_EXT_ITEMS[@]}"; do
    [[ "$candidate" == "$scheduler" ]] && return 0
  done
  return 1
}

valid_scheduler_profile() {
  local scheduler="$1" candidate="$2" profile
  while IFS= read -r profile; do
    [[ "$candidate" == "$profile" ]] && return 0
  done < <(sched_ext_profiles_for "$scheduler")
  return 1
}

machine_status() {
  local panel_monitor="${1:-}" brightness_monitor="${2:-}" monitors_json schedulers_json scheduler_authorized
  local BRIGHTNESS_STATUS_MODE=status
  local HYPR_DDC_STATUS_COALESCE_MS=0
  case "${3:-}" in
    cached-brightness) BRIGHTNESS_STATUS_MODE=cached-status ;;
    refresh-brightness) HYPR_DDC_STATUS_COALESCE_MS=500 ;;
  esac
  export HYPR_DDC_STATUS_COALESCE_MS
  local scheduler profiles_json profile custom autopower summary sun_temp sunset_status
  local scheduler_last_selected scheduler_restore_enabled
  local NLS_schedule_enabled="0" NLS_schedule_start="20:00" NLS_schedule_end="07:00"
  local NLS_schedule_temperature="N/A" NLS_schedule_next_day="0"

  command -v jq >/dev/null 2>&1 || {
    printf 'hypr_quicksettings: jq is required\n' >&2
    return 127
  }

  if [[ -n "$brightness_monitor" && "$brightness_monitor" != "Focused display" ]]; then
    BRIGHTNESS_MONITOR="$brightness_monitor"
  else
    BRIGHTNESS_MONITOR=""
  fi

  sched_ext_state_load
  scheduler_last_selected="$SCHED_EXT_LAST_SELECTED"
  scheduler_restore_enabled="$SCHED_EXT_RESTORE_ENABLED"
  refresh_all

  sunset_status="$(run_capture "$SUNSET_SCRIPT" status || true)"
  if [[ -n "$sunset_status" ]]; then
    parse_kv_into "$sunset_status" NLS
  fi

  scheduler_authorized=false
  if (( EUID == 0 )) || scxctl_auth_state_cached; then
    scheduler_authorized=true
  fi

  BAR_AUTO_HIDE="false"
  if [[ -n "$panel_monitor" && -x "$QUICKSHELL_SCRIPT" ]]; then
    BAR_MONITOR="$panel_monitor"
    BAR_POSITION="$(run_capture "$QUICKSHELL_SCRIPT" getpos "$panel_monitor" || true)"
    BAR_ENABLED="$(run_capture "$QUICKSHELL_SCRIPT" getenabled "$panel_monitor" || true)"
    BAR_AUTO_HIDE="$(run_capture "$QUICKSHELL_SCRIPT" getautohide "$panel_monitor" || true)"
  fi

  monitors_json='[]'
  if have_cmd hyprctl; then
    monitors_json="$(hyprctl -j monitors 2>/dev/null | jq -c '
      [ .[]
        | select((.disabled // false) == false)
        | {
            name:(.name // ""),
            description:(.description // ""),
            focused:(.focused // false),
            width:(.width // 0),
            height:(.height // 0),
            refresh_rate:((.refreshRate // 0) | round)
          }
      ]
    ' 2>/dev/null || printf '[]')"
  fi

  schedulers_json='[]'
  for scheduler in "${SCHED_EXT_ITEMS[@]}"; do
    profiles_json="$(sched_ext_profiles_for "$scheduler" | jq -Rsc 'split("\n") | map(select(length > 0))')"
    profile="${SCHED_EXT_PROFILE_MAP[$scheduler]:-Default}"
    custom="$(sched_ext_normalize_args "${SCHED_EXT_CUSTOM_ARGS_MAP[$scheduler]:-}")"
    autopower="${SCHED_EXT_LAVD_AUTOPOWER_MAP[$scheduler]:-0}"
    summary="$(sched_ext_config_summary "$scheduler")"
    schedulers_json="$(jq -c \
      --arg scheduler "$scheduler" \
      --arg profile "$profile" \
      --arg custom "$custom" \
      --arg autopower "$autopower" \
      --arg summary "$summary" \
      --argjson profiles "$profiles_json" '
        . + [{
          name:$scheduler,
          profile:$profile,
          profiles:$profiles,
          custom_args:$custom,
          autopower:($autopower == "1"),
          summary:$summary
        }]
      ' <<<"$schedulers_json")"
  done

  sun_temp="${SUN_TEMP%K}"
  jq -cn \
    --arg brightness_target "${BRIGHTNESS_MONITOR:-Focused display}" \
    --arg brightness_connector "$BR_CONN" \
    --arg brightness_current "$BR_CUR" \
    --arg brightness_max "$BR_MAX" \
    --arg bar_monitor "$BAR_MONITOR" \
    --arg bar_position "$BAR_POSITION" \
    --arg bar_enabled "$BAR_ENABLED" \
    --arg bar_auto_hide "$BAR_AUTO_HIDE" \
    --arg sun_temperature "$sun_temp" \
    --arg sun_identity "$SUN_IDENTITY" \
    --arg sun_enabled "$SUN_ENABLED" \
    --arg sun_schedule_enabled "$NLS_schedule_enabled" \
    --arg sun_schedule_start "$NLS_schedule_start" \
    --arg sun_schedule_end "$NLS_schedule_end" \
    --arg sun_schedule_temperature "$NLS_schedule_temperature" \
    --arg sun_schedule_next_day "$NLS_schedule_next_day" \
    --arg vibrance_value "$VIB_VAL" \
    --arg vibrance_enabled "$VIB_ENABLED" \
    --arg submap "$SUBMAP_CURRENT" \
    --arg scheduler_running "$SCHED_EXT_RUNNING" \
    --arg scheduler_mode "$SCHED_EXT_MODE" \
    --arg scheduler_enabled "$SCHED_EXT_ENABLED" \
    --arg scheduler_last_selected "$scheduler_last_selected" \
    --arg scheduler_restore_enabled "$scheduler_restore_enabled" \
    --arg scheduler_available "$(have_cmd scxctl && printf true || printf false)" \
    --arg scheduler_authorized "$scheduler_authorized" \
    --argjson monitors "$monitors_json" \
    --argjson schedulers "$schedulers_json" '
      def number_or_null: try tonumber catch null;
      {
        monitors:$monitors,
        brightness:{
          target:$brightness_target,
          connector:$brightness_connector,
          current:($brightness_current | number_or_null),
          max:($brightness_max | number_or_null)
        },
        bar:{
          monitor:$bar_monitor,
          position:$bar_position,
          enabled:($bar_enabled == "true"),
          auto_hide:($bar_auto_hide == "true")
        },
        night_light:{
          temperature:($sun_temperature | number_or_null),
          identity:$sun_identity,
          enabled:(($sun_identity == "false") or ($sun_enabled == "1")),
          schedule_enabled:($sun_schedule_enabled == "1"),
          schedule_start:$sun_schedule_start,
          schedule_end:$sun_schedule_end,
          schedule_temperature:($sun_schedule_temperature | number_or_null),
          schedule_next_day:($sun_schedule_next_day == "1")
        },
        vibrance:{
          value:($vibrance_value | number_or_null),
          supported:true,
          available:(($vibrance_value | number_or_null) != null and ($vibrance_enabled == "0" or $vibrance_enabled == "1")),
          enabled:($vibrance_enabled == "1")
        },
        submap:$submap,
        sched_ext:{
          running:$scheduler_running,
          mode:$scheduler_mode,
          enabled:($scheduler_enabled == "1"),
          last_selected:$scheduler_last_selected,
          restore_enabled:($scheduler_restore_enabled == "1"),
          available:($scheduler_available == "true"),
          authorized:($scheduler_authorized == "true"),
          schedulers:$schedulers
        }
      }
    '
}

machine_brightness_adjust() {
  local monitor="$1" delta="$2" current_percent target_percent target
  [[ "$delta" =~ ^-?[0-9]+$ ]] || return 2
  BRIGHTNESS_MONITOR="$monitor"
  refresh_brightness
  [[ "$BR_CUR" =~ ^[0-9]+$ && "$BR_MAX" =~ ^[1-9][0-9]*$ ]] || return 1

  current_percent=$(( (BR_CUR * 100 + BR_MAX / 2) / BR_MAX ))
  target_percent=$(( current_percent + delta ))
  (( target_percent < 0 )) && target_percent=0
  (( target_percent > 100 )) && target_percent=100
  target=$(( (BR_MAX * target_percent + 50) / 100 ))

  brightness_quiet set "$target"
}

machine_brightness_percent() {
  local monitor="$1" percent="$2"
  [[ "$percent" =~ ^[0-9]+$ ]] || return 2
  (( percent > 100 )) && percent=100
  BRIGHTNESS_MONITOR="$monitor"
  brightness_quiet set-percent "$percent"
}

machine_scheduler_authorize_stdin() {
  if (( EUID != 0 )) && [[ -t 0 ]]; then
    printf 'sched-ext authorization must be submitted from Quick Settings\n' >&2
    return 4
  fi

  if ! ensure_scxctl_nopasswd_rule stdin 1; then
    scxctl_auth_state_clear
    printf '%s\n' "${MSG:-sched-ext authorization failed}" >&2
    return 1
  fi

  if (( EUID != 0 )) && ! scxctl_auth_state_mark; then
    printf 'sched-ext authorization succeeded but UI state could not be saved\n' >&2
    return 1
  fi

  printf '%s\n' "${MSG:-sched-ext authorization complete}"
}

machine_scheduler_start() {
  local scheduler="$1"
  valid_scheduler "$scheduler" || return 2
  sched_ext_state_load
  refresh_sched_ext
  sched_ext_deps_ok || return 1
  if (( EUID != 0 )) && ! sudo_can_run_scxctl_noninteractive; then
    scxctl_auth_state_clear
    printf 'sched-ext authorization has not been configured\n' >&2
    return 3
  fi
  if (( EUID != 0 )); then
    scxctl_auth_state_mark || true
  fi
  sched_ext_switch_or_start "$scheduler"
}

machine_scheduler_stop() {
  refresh_sched_ext
  if (( EUID != 0 )) && ! sudo_can_run_scxctl_noninteractive; then
    scxctl_auth_state_clear
    printf 'sched-ext authorization has not been configured\n' >&2
    return 3
  fi
  if (( EUID != 0 )); then
    scxctl_auth_state_mark || true
  fi
  sched_ext_stop
}

machine_scheduler_restore() {
  sched_ext_state_load
  [[ "$SCHED_EXT_RESTORE_ENABLED" == '1' ]] || return 0
  valid_scheduler "$SCHED_EXT_LAST_SELECTED" || return 0

  refresh_sched_ext
  # A running scheduler may have been started by CachyOS or another service.
  # Passive Awtarchy session restore must never replace it.
  [[ "$SCHED_EXT_RUNNING" == "$SCHED_EXT_LAST_SELECTED" ]] && return 0
  [[ "$SCHED_EXT_ENABLED" == '1' ]] && return 0
  sched_ext_deps_ok || return 0

  if (( EUID != 0 )) && ! sudo_can_run_scxctl_noninteractive; then
    return 0
  fi
  if (( EUID != 0 )); then
    scxctl_auth_state_mark || true
  fi

  sched_ext_switch_or_start "$SCHED_EXT_LAST_SELECTED"
}

machine_scheduler_reapply_if_running() {
  local scheduler="$1"
  refresh_sched_ext
  [[ "$SCHED_EXT_ENABLED" == '1' && "$SCHED_EXT_RUNNING" == "$scheduler" ]] || return 0
  sched_ext_deps_ok || return 1

  if (( EUID != 0 )) && ! sudo_can_run_scxctl_noninteractive; then
    scxctl_auth_state_clear
    printf 'sched-ext authorization has not been configured\n' >&2
    return 3
  fi
  if (( EUID != 0 )); then
    scxctl_auth_state_mark || true
  fi

  sched_ext_switch_or_start "$scheduler"
}

machine_action() {
  local action="${1:-}" monitor value scheduler profile custom
  shift || true
  case "$action" in
    brightness-adjust)
      [[ -n ${1:-} && -n ${2:-} ]] || return 2
      machine_brightness_adjust "$1" "$2"
      ;;
    brightness-percent)
      [[ -n ${1:-} && -n ${2:-} ]] || return 2
      machine_brightness_percent "$1" "$2"
      ;;
    bar-enabled)
      monitor="${1:-}"; value="${2:-}"
      [[ -n "$monitor" && "$value" =~ ^(true|false)$ ]] || return 2
      "$QUICKSHELL_SCRIPT" setenabled "$monitor" "$value"
      ;;
    bar-auto-hide)
      monitor="${1:-}"; value="${2:-}"
      [[ -n "$monitor" && "$value" =~ ^(true|false)$ ]] || return 2
      "$QUICKSHELL_SCRIPT" setautohide "$monitor" "$value"
      ;;
    bar-position)
      monitor="${1:-}"; value="${2:-}"
      [[ -n "$monitor" && "$value" =~ ^(top|bottom|left|right)$ ]] || return 2
      "$QUICKSHELL_SCRIPT" setpos "$monitor" "$value"
      ;;
    night-light)
      value="${1:-}"
      [[ "$value" =~ ^(toggle|up|down|on|off)$ ]] || return 2
      "$SUNSET_SCRIPT" "$value"
      ;;
    night-light-schedule)
      value="${1:-}"
      case "$value" in
        set)
          [[ $# -eq 4 ]] || return 2
          "$SUNSET_SCRIPT" schedule set "$2" "$3" "$4"
          ;;
        enable|disable)
          [[ $# -eq 1 ]] || return 2
          "$SUNSET_SCRIPT" schedule "$value"
          ;;
        *) return 2 ;;
      esac
      ;;
    vibrance)
      value="${1:-}"
      if [[ "$value" == set ]]; then
        [[ $# -eq 2 && "$2" =~ ^0\.(00|15|25|35|45|55|65|75|85|95)$ ]] || return 2
      else
        [[ $# -eq 1 && "$value" =~ ^(toggle|up|down|off)$ ]] || return 2
      fi
      "$VIBRANCE_SCRIPT" "$@"
      ;;
    submap)
      value="${1:-}"
      [[ "$value" =~ ^(reset|noalt|mouse|vm)$ ]] || return 2
      set_submap "$value"
      ;;
    wallpaper)
      launch_awtwall
      ;;
    scheduler-start)
      machine_scheduler_start "${1:-}"
      ;;
    scheduler-stop)
      machine_scheduler_stop
      ;;
    scheduler-profile)
      scheduler="${1:-}"; profile="${2:-}"
      valid_scheduler "$scheduler" && valid_scheduler_profile "$scheduler" "$profile" || return 2
      sched_ext_state_load
      SCHED_EXT_PROFILE_MAP["$scheduler"]="$profile"
      sched_ext_state_save
      machine_scheduler_reapply_if_running "$scheduler"
      ;;
    scheduler-args)
      scheduler="${1:-}"; custom="${2:-}"
      valid_scheduler "$scheduler" || return 2
      sched_ext_state_load
      SCHED_EXT_CUSTOM_ARGS_MAP["$scheduler"]="$(sched_ext_normalize_args "$custom")"
      sched_ext_state_save
      machine_scheduler_reapply_if_running "$scheduler"
      ;;
    scheduler-autopower)
      scheduler="${1:-}"; value="${2:-}"
      [[ "$scheduler" == scx_lavd && "$value" =~ ^(true|false)$ ]] || return 2
      sched_ext_state_load
      SCHED_EXT_LAVD_AUTOPOWER_MAP["$scheduler"]=$([[ "$value" == true ]] && printf 1 || printf 0)
      sched_ext_state_save
      machine_scheduler_reapply_if_running "$scheduler"
      ;;
    scheduler-reset)
      scheduler="${1:-}"
      valid_scheduler "$scheduler" || return 2
      sched_ext_state_load
      sched_ext_reset_config "$scheduler"
      machine_scheduler_reapply_if_running "$scheduler"
      ;;
    *)
      printf 'unknown Quick Settings action: %s\n' "$action" >&2
      return 2
      ;;
  esac
}

case "${1:-}" in
  --status-json)
    shift
    machine_status "${1:-}" "${2:-}" "${3:-}"
    ;;
  --authorize-scheduler-stdin)
    machine_scheduler_authorize_stdin
    ;;
  --restore-scheduler)
    machine_scheduler_restore
    ;;
  --action)
    shift
    machine_action "$@"
    ;;
  *)
    main "$@"
    ;;
esac
