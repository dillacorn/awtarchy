#!/usr/bin/env bash
# CPU temperature helper for the Awtarchy Quickshell bar.

set -euo pipefail
export LC_ALL=C

PREF_CHIPS=(k10temp coretemp zenpower cpu_thermal x86_pkg_temp)
# Test hooks mirror system_temperatures.sh; production always uses real sysfs.
HWMON_ROOT="${AWTARCHY_HWMON_ROOT:-/sys/class/hwmon}"
THERMAL_ROOT="${AWTARCHY_THERMAL_ROOT:-/sys/class/thermal}"
# Thermal zones whose type verifiably identifies a CPU package/SoC sensor.
# Other zones (ACPI/EC, chassis, board) are plausible-but-wrong "CPU" values
# and must never be reported (issue #88).
CPU_THERMAL_TYPES=(x86_pkg_temp cpu_thermal soc_thermal k10temp coretemp zenpower)

trim() { sed -e 's/^[[:space:]]\+//' -e 's/[[:space:]]\+$//'; }

zone_is_cpu() {
  local d="$1" t want
  [[ -r "$d/type" ]] || return 1
  t="$(tr -d '\0\r\n' < "$d/type")"
  for want in "${CPU_THERMAL_TYPES[@]}"; do
    [[ "$t" == "$want" ]] && return 0
  done
  return 1
}

pick_hwmon_dir() {
  local d name want
  for d in "$HWMON_ROOT"/*; do
    [[ -r "$d/name" ]] || continue
    name="$(<"$d/name")"
    for want in "${PREF_CHIPS[@]}"; do
      [[ "$name" == "$want" ]] && { echo "$d"; return 0; }
    done
  done
  return 1
}

read_hwmon_celsius() {
  local d="$1"
  declare -A map=()
  shopt -s nullglob
  local f lbl inp val

  for f in "$d"/temp*_label; do
    lbl="$(tr -d '\0\r' < "$f" | trim)"
    inp="${f/_label/_input}"
    [[ -r "$inp" ]] || continue
    map["$lbl"]="$inp"
  done

  local prefs=("Tdie" "Tctl/Tdie" "Package id 0" "Package" "CPU Temp" "Core 0" "Tctl")
  local p
  for p in "${prefs[@]}"; do
    if [[ -n "${map[$p]:-}" ]]; then
      val="$(<"${map[$p]}")"
      [[ "$val" =~ ^[0-9]+$ ]] && { printf '%d\n' "$((val/1000))"; return 0; }
    fi
  done

  for inp in "$d"/temp*_input; do
    [[ -r "$inp" ]] || continue
    val="$(<"$inp")"
    [[ "$val" =~ ^[0-9]+$ ]] && { printf '%d\n' "$((val/1000))"; return 0; }
  done
  return 1
}

get_temp() {
  local d t v
  if d="$(pick_hwmon_dir)"; then
    read_hwmon_celsius "$d" && return 0
  fi
  for d in "$THERMAL_ROOT"/thermal_zone*; do
    t="$d/temp"
    [[ -r "$t" ]] || continue
    zone_is_cpu "$d" || continue
    v="$(<"$t")"
    [[ "$v" =~ ^[0-9]+$ ]] || continue
    if (( v >= 1000 )); then
      printf '%d\n' "$((v/1000))"
    else
      printf '%d\n' "$v"
    fi
    return 0
  done
  printf 'N/A\n'
}

main() {
  local temp icon
  temp="$(get_temp)"
  if [[ "$temp" == "N/A" ]]; then
    echo "N/A"
    exit 0
  fi

  if (( temp < 40 )); then
    icon=""
  elif (( temp < 70 )); then
    icon=""
  else
    icon=""
  fi

  echo "$temp°$icon"
}

main
