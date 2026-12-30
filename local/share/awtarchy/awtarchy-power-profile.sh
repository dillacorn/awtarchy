#!/usr/bin/env bash
# github.com/dillacorn/awtarchy
# Reconcile Awtarchy laptop power-profile support without stacking power managers.

set -Eeuo pipefail
IFS=$'\n\t'
umask 022

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/../../.." && pwd -P)"
MANAGED_FILE="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
POWER_PROFILE_HELPER_SOURCE="${REPO_ROOT}/local/libexec/awtarchy/power-profile-helper"
POWER_PROFILE_HELPER_DESTINATION="/usr/local/libexec/awtarchy/power-profile-helper"
BATTERY_STATUS_HELPER_SOURCE="${REPO_ROOT}/local/libexec/awtarchy/battery-status-helper"
BATTERY_STATUS_HELPER_DESTINATION="/usr/local/libexec/awtarchy/battery-status-helper"
SUDOERS_DIR="/etc/sudoers.d"
BATTERY_STATUS_POLICY_MARKER='# Managed by Awtarchy: read-only Battery Care TLP status.'

log()  { printf '[awtarchy-power] %s\n' "$*"; }
warn() { printf '[awtarchy-power] WARN: %s\n' "$*" >&2; }
die()  { printf '[awtarchy-power] ERROR: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

is_laptop() {
  if [[ -d /sys/class/power_supply ]] \
    && find /sys/class/power_supply -maxdepth 1 \( -type l -o -type d \) \
      -name 'BAT*' -print -quit 2>/dev/null | grep -q .;
  then
    return 0
  fi

  case "$(cat /sys/class/dmi/id/chassis_type 2>/dev/null || true)" in
    8|9|10|14|30|31|32) return 0 ;;
    *) return 1 ;;
  esac
}

run_root() {
  if [[ ${EUID} -eq 0 ]]; then
    "$@"
    return
  fi
  have sudo || die "sudo is required to reconcile laptop power management."
  sudo -v || die "sudo authentication failed."
  sudo "$@"
}

package_installed() {
  pacman -Qq 2>/dev/null | grep -Fx -- "$1" >/dev/null
}

managed_package() {
  local pkg="$1"
  [[ -r $MANAGED_FILE ]] && grep -Fxq "$pkg" "$MANAGED_FILE"
}

record_managed() {
  local tmp pkg
  (( $# )) || return 0
  tmp="$(mktemp)"
  if [[ -r $MANAGED_FILE ]]; then
    cat "$MANAGED_FILE" >"$tmp"
  else
    : >"$tmp"
  fi
  for pkg in "$@"; do
    package_installed "$pkg" && printf '%s\n' "$pkg" >>"$tmp"
  done
  LC_ALL=C sort -u -o "$tmp" "$tmp"
  run_root install -d -m 0755 "$(dirname "$MANAGED_FILE")"
  run_root install -m 0644 "$tmp" "$MANAGED_FILE"
  rm -f -- "$tmp"
}

forget_managed() {
  local pkg="$1" tmp
  [[ -r $MANAGED_FILE ]] || return 0
  tmp="$(mktemp)"
  grep -Fxv "$pkg" "$MANAGED_FILE" >"$tmp" || true
  run_root install -m 0644 "$tmp" "$MANAGED_FILE"
  rm -f -- "$tmp"
}

trusted_power_directory() {
  local directory="$1" create="${2:-no}" parent metadata mode
  [[ $directory == /* ]] || return 1
  if [[ $directory != / ]]; then
    parent="${directory%/*}"
    trusted_power_directory "${parent:-/}" "$create" || return 1
  fi
  run_root /usr/bin/test ! -L "$directory" || return 1
  if ! run_root /usr/bin/test -e "$directory"; then
    [[ $create == yes ]] || return 1
    run_root /usr/bin/install -d -m 0755 -o root -g root -- "$directory" || return 1
  fi
  run_root /usr/bin/test -d "$directory" && run_root /usr/bin/test ! -L "$directory" || return 1
  metadata="$(run_root /usr/bin/stat -c '%u:%g:%a' -- "$directory")" || return 1
  mode="${metadata##*:}"
  [[ $metadata =~ ^0:0:[0-7]{3,4}$ ]] && (( (8#$mode & 8#022) == 0 ))
}

power_helper_matches() {
  local destination="$1" expected="$2" mode="$3" actual metadata
  run_root /usr/bin/test -f "$destination" && run_root /usr/bin/test ! -L "$destination" || return 1
  metadata="$(run_root /usr/bin/stat -c '%u:%g:%a' -- "$destination")" || return 1
  [[ $metadata == "0:0:$mode" ]] || return 1
  actual="$(run_root /usr/bin/sha256sum -- "$destination")" || return 1
  [[ ${actual%% *} == "$expected" ]]
}

install_power_helper() {
  local source="$1" destination="$2" temporary expected
  [[ -f $source && ! -L $source ]] || die "Missing trusted power helper: $source"
  trusted_power_directory "${destination%/*}" yes ||
    die "Unsafe power helper directory: ${destination%/*}"
  expected="$(/usr/bin/sha256sum -- "$source")"
  expected="${expected%% *}"
  power_helper_matches "$destination" "$expected" 755 && return 0
  if run_root /usr/bin/test -e "$destination" || run_root /usr/bin/test -L "$destination"; then
    if ! run_root /usr/bin/test -f "$destination" || ! run_root /usr/bin/test ! -L "$destination"; then
      die "Unsafe existing power helper: $destination"
    fi
  fi
  temporary="$(run_root /usr/bin/mktemp "${destination%/*}/.${destination##*/}.XXXXXX")"
  if ! /usr/bin/cat -- "$source" | run_root /usr/bin/tee -- "$temporary" >/dev/null ||
     ! power_helper_matches "$temporary" "$expected" 600 ||
     [[ $(run_root /usr/bin/head -n1 -- "$temporary") != '#!/usr/bin/bash -p' ]] ||
     ! run_root /usr/bin/bash -p -n "$temporary" ||
     ! run_root /usr/bin/chmod 0755 -- "$temporary" ||
     ! power_helper_matches "$temporary" "$expected" 755 ||
     ! run_root /usr/bin/mv -Tf -- "$temporary" "$destination"; then
    run_root /usr/bin/rm -f -- "$temporary"
    die "Could not verify and activate trusted power helper: $destination"
  fi
  power_helper_matches "$destination" "$expected" 755 ||
    die "Trusted power helper verification failed: $destination"
}

install_power_profile_helper() {
  install_power_helper "$POWER_PROFILE_HELPER_SOURCE" "$POWER_PROFILE_HELPER_DESTINATION"
}

install_battery_status_helper() {
  install_power_helper "$BATTERY_STATUS_HELPER_SOURCE" "$BATTERY_STATUS_HELPER_DESTINATION"
}

battery_status_policy_user() {
  local candidate="" passwd_entry="" account="" uid="" invoking_uid=""

  if [[ ${EUID} -eq 0 ]]; then
    candidate="${SUDO_USER:-}"
    invoking_uid="${SUDO_UID:-}"
  else
    candidate="$(/usr/bin/id -un 2>/dev/null || true)"
    invoking_uid="$(/usr/bin/id -u 2>/dev/null || true)"
  fi

  [[ -n $candidate && $candidate != root \
    && $candidate =~ ^[a-z_][a-z0-9_-]*[$]?$ && $invoking_uid =~ ^[0-9]+$ ]] \
    || die "Could not validate a non-root user for the Battery Care status policy."

  passwd_entry="$(/usr/bin/getent passwd "$candidate" 2>/dev/null || true)"
  IFS=: read -r account _ uid _ _ _ _ <<<"$passwd_entry"
  [[ $account == "$candidate" && $uid =~ ^[0-9]+$ && $uid -ne 0 && $uid == "$invoking_uid" ]] \
    || die "Could not validate the Battery Care status policy account: $candidate"

  printf '%s\n' "$candidate"
}

battery_status_policy_content() {
  local policy_file="$1"
  run_root /usr/bin/cat -- "$policy_file"
}

battery_status_policy_directory_safe() {
  trusted_power_directory "$SUDOERS_DIR"
}

battery_status_policy_file_safe() {
  local path="$1" metadata
  run_root /usr/bin/test -f "$path" || return 1
  if run_root /usr/bin/test -L "$path"; then
    return 1
  fi
  metadata="$(run_root /usr/bin/stat -c '%u:%g:%a' -- "$path")" || return 1
  [[ $metadata == 0:0:440 ]]
}

battery_status_policy_expected() {
  local user="$1"
  printf '%s\n' "$BATTERY_STATUS_POLICY_MARKER" \
    "${user} ALL=(root) NOPASSWD: ${BATTERY_STATUS_HELPER_DESTINATION} \"\""
}

battery_status_policy_hash_matches() {
  local path="$1" expected="$2" actual
  actual="$(run_root /usr/bin/sha256sum -- "$path")" || return 1
  [[ ${actual%% *} == "$expected" ]]
}

battery_status_policy_is_current() {
  local user="$1" policy_file expected_hash
  policy_file="${SUDOERS_DIR}/awtarchy-battery-status-${user}"
  battery_status_policy_directory_safe || return 1
  battery_status_policy_file_safe "$policy_file" || return 1
  expected_hash="$(battery_status_policy_expected "$user" | /usr/bin/sha256sum)" || return 1
  expected_hash="${expected_hash%% *}"
  battery_status_policy_hash_matches "$policy_file" "$expected_hash" || return 1
  run_root /usr/sbin/visudo -cf "$policy_file" >/dev/null 2>&1
}

install_battery_status_policy() {
  local user policy_file temporary content expected_hash
  user="$(battery_status_policy_user)"
  policy_file="${SUDOERS_DIR}/awtarchy-battery-status-${user}"

  battery_status_policy_directory_safe \
    || die "Unsafe or missing sudoers directory: $SUDOERS_DIR"
  battery_status_policy_is_current "$user" && return 0

  if run_root /usr/bin/test -e "$policy_file" || run_root /usr/bin/test -L "$policy_file"; then
    battery_status_policy_file_safe "$policy_file" \
      || die "Refusing unsafe Battery Care sudoers policy: $policy_file"
    content="$(battery_status_policy_content "$policy_file")" \
      || die "Cannot read existing Battery Care sudoers policy: $policy_file"
    [[ ${content%%$'\n'*} == "$BATTERY_STATUS_POLICY_MARKER" ]] \
      || die "Refusing to replace non-Awtarchy sudoers policy: $policy_file"
  fi

  expected_hash="$(battery_status_policy_expected "$user" | /usr/bin/sha256sum)"
  expected_hash="${expected_hash%% *}"
  temporary="$(run_root /usr/bin/mktemp "${SUDOERS_DIR}/.awtarchy-battery-status.XXXXXX")"
  if ! battery_status_policy_expected "$user" | run_root /usr/bin/tee -- "$temporary" >/dev/null \
    || ! run_root /usr/bin/chown root:root "$temporary" \
    || ! run_root /usr/bin/chmod 0440 "$temporary" \
    || ! battery_status_policy_file_safe "$temporary" \
    || ! battery_status_policy_hash_matches "$temporary" "$expected_hash" \
    || ! run_root /usr/sbin/visudo -cf "$temporary" >/dev/null \
    || ! battery_status_policy_hash_matches "$temporary" "$expected_hash"; then
    run_root /usr/bin/rm -f -- "$temporary"
    die "Generated Battery Care status sudoers policy is invalid or unverified."
  fi

  if ! run_root /usr/bin/mv -Tf -- "$temporary" "$policy_file"; then
    run_root /usr/bin/rm -f -- "$temporary"
    die "Could not publish the Battery Care status sudoers policy."
  fi
  battery_status_policy_is_current "$user" \
    || die "Battery Care status sudoers policy verification failed after install."
}

ask_replace_ppd() {
  local answer=""
  if [[ ! -t 0 || ! -t 1 ]]; then
    return 1
  fi
  printf 'TLP and power-profiles-daemon conflict. Replace power-profiles-daemon with tlp-pd? [Y/n] '
  IFS= read -r answer || return 1
  case "$answer" in
    ""|y|Y|yes|YES) return 0 ;;
    *) return 1 ;;
  esac
}

remove_ppd_for_tlp() {
  package_installed power-profiles-daemon || return 0

  if managed_package power-profiles-daemon; then
    log "Replacing Awtarchy-owned power-profiles-daemon with tlp-pd."
  elif ! ask_replace_ppd; then
    warn "Leaving user-owned power-profiles-daemon installed. Power Mode remains disabled until the TLP/PPD conflict is resolved."
    return 1
  fi

  run_root systemctl disable --now power-profiles-daemon.service 2>/dev/null || true
  run_root pacman -Rns --noconfirm power-profiles-daemon
  forget_managed power-profiles-daemon
}

install_laptop_backend() {
  local -a newly_managed=()

  install_power_profile_helper
  install_battery_status_helper
  install_battery_status_policy

  if package_installed power-profiles-daemon; then
    remove_ppd_for_tlp || return 0
  fi

  if ! package_installed tlp; then
    newly_managed+=(tlp)
  fi
  if ! package_installed tlp-pd; then
    newly_managed+=(tlp-pd)
  fi
  if ! package_installed tlpui; then
    newly_managed+=(tlpui)
  fi

  if (( ${#newly_managed[@]} )); then
    log "Installing laptop power-profile backend: ${newly_managed[*]}"
    run_root pacman -S --needed --noconfirm "${newly_managed[@]}"
    record_managed "${newly_managed[@]}"
  fi

  if package_installed tlp && package_installed tlp-pd; then
    run_root systemctl enable --now tlp.service tlp-pd.service
  fi
}

cleanup_desktop_backend() {
  if managed_package tlp-pd && package_installed tlp-pd; then
    log "Removing Awtarchy-owned tlp-pd from non-laptop hardware."
    run_root systemctl disable --now tlp-pd.service 2>/dev/null || true
    run_root pacman -Rns --noconfirm tlp-pd
    forget_managed tlp-pd
  fi
}

main() {
  have pacman || return 0
  have systemctl || return 0

  if is_laptop; then
    install_laptop_backend
  else
    cleanup_desktop_backend
  fi
}

main "$@"