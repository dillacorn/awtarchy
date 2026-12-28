#!/usr/bin/env bash
# github.com/dillacorn/awtarchy
# Reconcile current Awtarchy package requirements and retired replacements.

set -Eeuo pipefail
IFS=$'\n\t'
umask 022

RUNTIME="${AWTARCHY_RUNTIME:-${HOME}/.local/share/awtarchy/awtarchy-runtime.sh}"
STATE_DIR="${XDG_STATE_HOME:-${HOME}/.local/state}/awtarchy"
HARDWARE_FILE="${AWTARCHY_HARDWARE_FILE:-${STATE_DIR}/hardware-state}"
MANAGED_PACKAGES_FILE="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
REVIEW_ONLY=0
MIGRATE_REPLACEMENTS_ONLY=0
MIGRATE_LOCKSCREEN_RETIREMENT_ONLY=0
NEEDS_ACTION_ONLY=0
PACMAN_RECOVERY_CHECK_ONLY=0
PACMAN_RECOVERY_RUN_ONLY=0
PACMAN_MIRROR_CHECK_ONLY=0
PACMAN_MIRROR_REPORT_ONLY=0
PACMAN_MIRROR_REPORT_PACKAGE=""
PACMAN_MIRROR_REPAIR_ONLY=0
PACMAN_MIRROR_REPAIR_REPO=""
NVIDIA_ROLLBACK_ONLY=0
HYPRLAND_UPGRADE_ONLY=0
UMBRIEL_STABLE_ONLY=0
KERNEL_ACTION=""
KERNEL_TARGET=""
NVIDIA_ROLLBACK_PICK=0
NVIDIA_ROLLBACK_LIST=0
NVIDIA_ROLLBACK_VERSION=""
NVIDIA_ROLLBACK_ROOT="/var/lib/awtarchy"
NVIDIA_ROLLBACK_DIR="${NVIDIA_ROLLBACK_ROOT}/nvidia-driver-rollback"
NVIDIA_ROLLBACK_PENDING=""
NVIDIA_ROLLBACK_COMPLETE=0
PACMAN_CACHE_DIR="/var/cache/pacman/pkg"
ARCH_PACKAGE_ARCHIVE_BASE="https://archive.archlinux.org/packages"
CACHY_PACKAGE_ARCHIVE_BASE="https://archive.cachyos.org/archive"
declare -a PACMAN_RECOVERY_RUN_ARGS=()

# Packages required by currently exposed Awtarchy shell/runtime features.
# Keep this list small. The full installer catalog remains authoritative for
# optional package selection below.
declare -a REQUIRED_ARCH=(
  quickshell
  wl-clipboard
  cliphist
  yazi
  fd
  7zip
  upower
  playerctl
  hyprland-qt-support
  polkit
  python-gobject
  jq
)

# Explicit replacements retired by the Quickshell migration. An installed
# package is preselected for removal only when Awtarchy recorded ownership.
declare -a RETIRED_ARCH=(
  waybar
  waybar-git
  fuzzel
  wlogout
  mako
  wofi
  network-manager-applet
  blueman
  termdown
  qemu-guest-agent
)

declare -a ARCH_CATALOG=()
declare -a OPTIONAL_ARCH_CATALOG=()
declare -a REQUIRED_AUR_CATALOG=()
declare -a AUR_CATALOG=()
declare -a OPTIONAL_AUR_CATALOG=()
declare -a FLATPAK_IDS=()
declare -a FLATPAK_NAMES=()
declare -a OPTIONAL_FLATPAK_IDS=()
declare -a OPTIONAL_FLATPAK_NAMES=()
declare -a MISSING_REQUIRED=()
declare -a MISSING_ARCH=()
declare -a MISSING_OPTIONAL_ARCH=()
declare -a MISSING_REQUIRED_AUR=()
declare -a MISSING_AUR=()
declare -a MISSING_OPTIONAL_AUR=()
declare -a MISSING_FLATPAK_IDS=()
declare -a MISSING_FLATPAK_NAMES=()
declare -a MISSING_OPTIONAL_FLATPAK_IDS=()
declare -a MISSING_OPTIONAL_FLATPAK_NAMES=()
declare -a RETIRED_MANAGED=()
declare -a RETIRED_UNOWNED=()
declare -a FAILED_AUR=()
SYSTEM_TYPE="unknown"
LY_STATUS="not installed"
CHEESE_REPLACEMENT_NEEDED=0
AUR_SUDO_KEEPALIVE_PID=""
AUR_SCAN_BIN="/usr/bin/aur-scan"
if [[ ${AWTARCHY_TEST_MODE:-0} == 1 && -n ${AWTARCHY_AUR_SCAN_BIN:-} ]]; then
  AUR_SCAN_BIN="$AWTARCHY_AUR_SCAN_BIN"
fi

log()  { printf '%s\n' "$*"; }
warn() { printf 'WARN: %s\n' "$*" >&2; }
die()  { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

usage() {
  cat <<'EOF'
Usage:
  awtarchy packages
  awtarchy packages --review
  awtarchy kernels [status]
  awtarchy packages --hyprland-upgrade  # internal, approved update path
  awtarchy packages --umbriel-stable    # internal, approved install/migration path
  awtarchy nvidia-rollback [--pick | --list | --version <driver-version>]

Without options, opens an installer-style package reconciliation UI.

The reconciler:
  - installs missing dependencies required by current Awtarchy features;
  - offers other missing current Arch/AUR/Flatpak catalog entries;
  - optionally installs/enables Ly on tty2;
  - offers removal of explicitly retired/replaced shell packages;
  - preselects retired package removal only for Awtarchy-owned packages.

Deselecting a current package never uninstalls it.

On systems with NVIDIA drivers, a full system upgrade requires confirmation.
Awtarchy saves a rollback point from the currently cached NVIDIA/kernel
packages when possible so the last driver update can be restored later.
Use --pick to choose a previous NVIDIA driver release from the official Arch
Linux Archive. Modern-driver rollback uses the matching nvidia-open-dkms stack
against the kernels already installed on the machine instead of forcing an old
kernel. Before switching, Awtarchy stages a complete return point for the current
NVIDIA package set. --list inspects available releases and --version selects one
directly. Failed switches are restored automatically when the return point is
available.
EOF
}

while (( $# )); do
  case "$1" in
    --review)
      REVIEW_ONLY=1
      ;;
    --migrate-replacements)
      MIGRATE_REPLACEMENTS_ONLY=1
      ;;
    --migrate-lockscreen-retirement)
      MIGRATE_LOCKSCREEN_RETIREMENT_ONLY=1
      ;;
    --needs-action)
      NEEDS_ACTION_ONLY=1
      ;;
    --nvidia-rollback)
      NVIDIA_ROLLBACK_ONLY=1
      ;;
    --hyprland-upgrade)
      HYPRLAND_UPGRADE_ONLY=1
      ;;
    --umbriel-stable)
      UMBRIEL_STABLE_ONLY=1
      ;;
    --kernel-status)
      [[ -z "$KERNEL_ACTION" ]] || die "Choose one kernel action."
      KERNEL_ACTION=status
      ;;
    --kernel-install)
      [[ -z "$KERNEL_ACTION" ]] || die "Choose one kernel action."
      shift
      (( $# )) || die "Kernel target is required."
      KERNEL_ACTION=install
      KERNEL_TARGET="$1"
      ;;
    --pick)
      NVIDIA_ROLLBACK_PICK=1
      ;;
    --list)
      NVIDIA_ROLLBACK_LIST=1
      ;;
    --version)
      shift
      (( $# > 0 )) || die "--version requires an NVIDIA driver version."
      NVIDIA_ROLLBACK_VERSION="$1"
      ;;
    --version=*)
      NVIDIA_ROLLBACK_VERSION="${1#*=}"
      [[ -n "$NVIDIA_ROLLBACK_VERSION" ]] || die "--version requires an NVIDIA driver version."
      ;;
    --pacman-recovery-check)
      PACMAN_RECOVERY_CHECK_ONLY=1
      ;;
    --mirror-check)
      PACMAN_MIRROR_CHECK_ONLY=1
      ;;
    --mirror-report)
      PACMAN_MIRROR_REPORT_ONLY=1
      ;;
    --mirror-repair)
      shift
      (( $# > 0 )) || die "--mirror-repair requires the name of a configured repository."
      [[ $1 =~ ^[a-zA-Z0-9@._+-]+$ ]] || die "Invalid repository name."
      PACMAN_MIRROR_REPAIR_ONLY=1
      PACMAN_MIRROR_REPAIR_REPO="$1"
      ;;
    --mirror-report-package)
      shift
      (( $# > 0 )) || die "--mirror-report-package needs a pending package name."
      [[ $1 =~ ^[A-Za-z0-9@._+-]+$ ]] || die "Invalid package name for read-only mirror diagnostic."
      PACMAN_MIRROR_REPORT_ONLY=1
      PACMAN_MIRROR_REPORT_PACKAGE="$1"
      ;;
    --pacman-recovery-run)
      PACMAN_RECOVERY_RUN_ONLY=1
      shift
      [[ ${1:-} == -- ]] || die "--pacman-recovery-run requires -- before pacman arguments."
      shift
      (( $# > 0 )) || die "--pacman-recovery-run requires pacman arguments."
      PACMAN_RECOVERY_RUN_ARGS=("$@")
      break
      ;;
    -h|--help|help)
      usage
      exit 0
      ;;
    *)
      die "Unknown packages option: $1"
      ;;
  esac
  shift
done

if (( NVIDIA_ROLLBACK_ONLY == 0 )); then
  if (( NVIDIA_ROLLBACK_PICK == 1 || NVIDIA_ROLLBACK_LIST == 1 )) || [[ -n "$NVIDIA_ROLLBACK_VERSION" ]]; then
    die "--pick, --list, and --version are valid only with --nvidia-rollback."
  fi
fi
if (( NVIDIA_ROLLBACK_PICK == 1 && NVIDIA_ROLLBACK_LIST == 1 )) \
  || { (( NVIDIA_ROLLBACK_PICK == 1 || NVIDIA_ROLLBACK_LIST == 1 )) && [[ -n "$NVIDIA_ROLLBACK_VERSION" ]]; };
then
  die "Choose only one NVIDIA rollback mode: --pick, --list, or --version."
fi
if [[ -n "$NVIDIA_ROLLBACK_VERSION" && ! "$NVIDIA_ROLLBACK_VERSION" =~ ^[0-9]+([.][0-9]+)+$ ]]; then
  die "NVIDIA driver version must look like 610.57.04."
fi

if (( PACMAN_RECOVERY_CHECK_ONLY == 0 && PACMAN_RECOVERY_RUN_ONLY == 0 && PACMAN_MIRROR_CHECK_ONLY == 0 && PACMAN_MIRROR_REPORT_ONLY == 0 && PACMAN_MIRROR_REPAIR_ONLY == 0 )); then
  [[ -r "$RUNTIME" && ! -L "$RUNTIME" ]] \
    || die "Awtarchy runtime is unavailable or unsafe: ${RUNTIME}"
  have pacman || die "pacman is required for package reconciliation."
fi

strip_outer_quotes() {
  local value="$1"
  if [[ ${#value} -ge 2 && ${value:0:1} == '"' && ${value: -1} == '"' ]]; then
    value="${value:1:${#value}-2}"
  fi
  printf '%s\n' "$value"
}

runtime_array_lines() {
  local name="$1"
  awk -v name="$name" '
    $0 ~ "^declare -a " name "=\\(" {
      line=$0
      sub("^.*=\\(", "", line)
      if (line ~ /\)[[:space:]]*$/) {
        sub(/\)[[:space:]]*$/, "", line)
        sub(/^[[:space:]]+/, "", line)
        sub(/[[:space:]]+$/, "", line)
        if (line != "" && line !~ /^#/) print line
        exit
      }
      inside=1
      next
    }
    inside && /^[[:space:]]*\)[[:space:]]*$/ { exit }
    inside {
      line=$0
      sub(/^[[:space:]]+/, "", line)
      sub(/[[:space:]]+$/, "", line)
      if (line != "" && line !~ /^#/) print line
    }
  ' "$RUNTIME"
}

sort_unique_array() {
  local -n target="$1"
  local tmp
  (( ${#target[@]} )) || return 0
  tmp="$(mktemp)"
  printf '%s\n' "${target[@]}" | LC_ALL=C sort -u >"$tmp"
  mapfile -t target <"$tmp"
  rm -f -- "$tmp"
}

array_contains() {
  local needle="$1" item
  shift || true
  for item in "$@"; do
    [[ $item == "$needle" ]] && return 0
  done
  return 1
}

load_catalogs() {
  local raw entry package_text pkg selected friendly app_id
  local -a words=()

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    [[ $entry == *:* ]] || continue
    package_text="${entry#*:}"
    words=()
    IFS=' ' read -r -a words <<<"$package_text"
    for pkg in "${words[@]}"; do
      [[ -n $pkg ]] && ARCH_CATALOG+=("$pkg")
    done
  done < <(runtime_array_lines PKG_GROUPS)

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    [[ $entry =~ ^[A-Za-z0-9@._+:-]+$ ]] || continue
    OPTIONAL_ARCH_CATALOG+=("$entry")
  done < <(runtime_array_lines OPTIONAL_ARCH_PACKAGES)

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    [[ $entry =~ ^[A-Za-z0-9@._+:-]+$ ]] || continue
    REQUIRED_AUR_CATALOG+=("$entry")
  done < <(runtime_array_lines REQUIRED_AUR_PACKAGES)

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    [[ $entry =~ ^[A-Za-z0-9@._+:-]+$ ]] || continue
    AUR_CATALOG+=("$entry")
  done < <(runtime_array_lines PACKAGES_AUR)

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    [[ $entry =~ ^[A-Za-z0-9@._+:-]+$ ]] || continue
    OPTIONAL_AUR_CATALOG+=("$entry")
  done < <(runtime_array_lines OPTIONAL_AUR_PACKAGES)

  while IFS= read -r raw; do
    [[ -n $raw ]] || continue
    entry="$(strip_outer_quotes "$raw")"
    IFS='|' read -r selected friendly app_id <<<"$entry"
    [[ -n ${friendly:-} && -n ${app_id:-} ]] || continue
    if [[ $selected == 0 ]]; then
      OPTIONAL_FLATPAK_NAMES+=("$friendly")
      OPTIONAL_FLATPAK_IDS+=("$app_id")
    else
      FLATPAK_NAMES+=("$friendly")
      FLATPAK_IDS+=("$app_id")
    fi
  done < <(runtime_array_lines FLATPAK_CATALOG)

  sort_unique_array ARCH_CATALOG
  sort_unique_array OPTIONAL_ARCH_CATALOG
  sort_unique_array REQUIRED_AUR_CATALOG
  sort_unique_array AUR_CATALOG
  sort_unique_array OPTIONAL_AUR_CATALOG
}

package_installed() {
  pacman -Q "$1" >/dev/null 2>&1
}

package_satisfied() {
  local pkg="$1"
  package_installed "$pkg" && return 0
  # pacman -T also recognizes dependency providers, including CachyOS alternatives.
  pacman -T "$pkg" >/dev/null 2>&1 && return 0

  case "$pkg" in
    zathura-pdf-mupdf)
      package_installed zathura-pdf-poppler
      ;;
    zathura-pdf-poppler)
      package_installed zathura-pdf-mupdf
      ;;
    gamescope|gamescope-git)
      package_installed gamescope || package_installed gamescope-git
      ;;
    *)
      return 1
      ;;
  esac
}

obs_pipewire_audio_capture_user_plugin_installed() {
  [[ -f "${HOME}/.config/obs-studio/plugins/linux-pipewire-audio/bin/64bit/linux-pipewire-audio.so" ]]
}

aur_package_satisfied() {
  local pkg="$1" alt=""

  case "$pkg" in
    qimgv|qimgv-git)
      for alt in qimgv qimgv-git; do
        package_installed "$alt" && return 0
      done
      return 1
      ;;
    ripdrag|ripdrag-git)
      for alt in ripdrag ripdrag-git; do
        package_installed "$alt" && return 0
      done
      return 1
      ;;
    hyprmoncfg|hyprmoncfg-bin|hyprmoncfg-git)
      for alt in hyprmoncfg hyprmoncfg-bin hyprmoncfg-git; do
        package_installed "$alt" && return 0
      done
      return 1
      ;;
    vesktop|vesktop-bin)
      for alt in vesktop vesktop-bin; do
        package_installed "$alt" && return 0
      done
      return 1
      ;;
    obs-pipewire-audio-capture|obs-pipewire-audio-capture-bin)
      for alt in obs-pipewire-audio-capture obs-pipewire-audio-capture-bin; do
        package_installed "$alt" && return 0
      done
      obs_pipewire_audio_capture_user_plugin_installed
      ;;
    *)
      package_installed "$pkg"
      ;;
  esac
}

managed_package() {
  [[ -r "$MANAGED_PACKAGES_FILE" ]] || return 1
  grep -Fxq -- "$1" "$MANAGED_PACKAGES_FILE"
}

flatpak_app_installed() {
  local app="$1"
  have flatpak || return 1
  flatpak --user list --app --columns=application 2>/dev/null | grep -Fxq -- "$app" \
    && return 0
  flatpak --system list --app --columns=application 2>/dev/null | grep -Fxq -- "$app"
}

detect_system_type() {
  local saved="" chassis=""
  if [[ -r "$HARDWARE_FILE" ]]; then
    saved="$(sed -n 's/^is_laptop=//p' "$HARDWARE_FILE" | head -n1)"
    case "$saved" in
      true) SYSTEM_TYPE="laptop"; return 0 ;;
      false) SYSTEM_TYPE="desktop"; return 0 ;;
    esac
  fi

  shopt -s nullglob
  local batteries=(/sys/class/power_supply/BAT*)
  shopt -u nullglob
  if (( ${#batteries[@]} )); then
    SYSTEM_TYPE="laptop"
    return 0
  fi

  if [[ -r /sys/class/dmi/id/chassis_type ]]; then
    chassis="$(tr -d '\r\n' </sys/class/dmi/id/chassis_type)"
    case "$chassis" in
      8|9|10|11|14|30|31|32) SYSTEM_TYPE="laptop"; return 0 ;;
      3|4|5|6|7|13|15|16|17|23|24|35|36) SYSTEM_TYPE="desktop"; return 0 ;;
    esac
  fi

  SYSTEM_TYPE="unknown"
}

detect_ly_status() {
  if ! package_installed ly; then
    LY_STATUS="not installed"
    return 0
  fi
  if have systemctl && systemctl is-enabled --quiet ly@tty2.service 2>/dev/null; then
    LY_STATUS="installed and enabled on tty2"
  else
    LY_STATUS="installed, not enabled on tty2"
  fi
}

collect_state() {
  local pkg i
  load_catalogs
  detect_system_type
  detect_ly_status
  package_installed cheese && CHEESE_REPLACEMENT_NEEDED=1

  for pkg in "${REQUIRED_ARCH[@]}"; do
    package_installed "$pkg" || MISSING_REQUIRED+=("$pkg")
  done

  for pkg in "${ARCH_CATALOG[@]}"; do
    package_satisfied "$pkg" && continue
    array_contains "$pkg" "${REQUIRED_ARCH[@]}" && continue
    [[ $pkg == ly ]] && continue
    MISSING_ARCH+=("$pkg")
  done

  for pkg in "${OPTIONAL_ARCH_CATALOG[@]}"; do
    package_satisfied "$pkg" || MISSING_OPTIONAL_ARCH+=("$pkg")
  done

  for pkg in "${REQUIRED_AUR_CATALOG[@]}"; do
    aur_package_satisfied "$pkg" || MISSING_REQUIRED_AUR+=("$pkg")
  done

  for pkg in "${AUR_CATALOG[@]}"; do
    array_contains "$pkg" "${REQUIRED_AUR_CATALOG[@]}" && continue
    aur_package_satisfied "$pkg" || MISSING_AUR+=("$pkg")
  done

  for pkg in "${OPTIONAL_AUR_CATALOG[@]}"; do
    aur_package_satisfied "$pkg" || MISSING_OPTIONAL_AUR+=("$pkg")
  done

  for i in "${!FLATPAK_IDS[@]}"; do
    flatpak_app_installed "${FLATPAK_IDS[$i]}" && continue
    MISSING_FLATPAK_IDS+=("${FLATPAK_IDS[$i]}")
    MISSING_FLATPAK_NAMES+=("${FLATPAK_NAMES[$i]}")
  done

  for i in "${!OPTIONAL_FLATPAK_IDS[@]}"; do
    flatpak_app_installed "${OPTIONAL_FLATPAK_IDS[$i]}" && continue
    MISSING_OPTIONAL_FLATPAK_IDS+=("${OPTIONAL_FLATPAK_IDS[$i]}")
    MISSING_OPTIONAL_FLATPAK_NAMES+=("${OPTIONAL_FLATPAK_NAMES[$i]}")
  done

  for pkg in "${RETIRED_ARCH[@]}"; do
    package_installed "$pkg" || continue
    if managed_package "$pkg"; then
      RETIRED_MANAGED+=("$pkg")
    else
      RETIRED_UNOWNED+=("$pkg")
    fi
  done
}

print_list() {
  local heading="$1"
  shift || true
  printf '%s\n' "$heading"
  if (( $# == 0 )); then
    printf '  (none)\n'
    return 0
  fi
  printf '  - %s\n' "$@"
}

print_review() {
  printf '%s\n' 'Awtarchy package reconciliation review'
  printf 'System type: %s\n' "$SYSTEM_TYPE"
  printf 'Arch catalog packages: %d (%d default, %d optional)\n'     "$(( ${#ARCH_CATALOG[@]} + ${#OPTIONAL_ARCH_CATALOG[@]} ))"     "${#ARCH_CATALOG[@]}" "${#OPTIONAL_ARCH_CATALOG[@]}"
  printf 'AUR catalog packages: %d (%d required, %d default, %d optional)\n' \
    "$(( ${#REQUIRED_AUR_CATALOG[@]} + ${#AUR_CATALOG[@]} + ${#OPTIONAL_AUR_CATALOG[@]} ))" \
    "${#REQUIRED_AUR_CATALOG[@]}" "${#AUR_CATALOG[@]}" "${#OPTIONAL_AUR_CATALOG[@]}"
  printf 'Flatpak catalog apps: %d (%d default, %d optional)\n'     "$(( ${#FLATPAK_IDS[@]} + ${#OPTIONAL_FLATPAK_IDS[@]} ))"     "${#FLATPAK_IDS[@]}" "${#OPTIONAL_FLATPAK_IDS[@]}"
  printf 'Ly TTY login manager: %s\n' "$LY_STATUS"
  printf '\n'
  printf '%s\n' 'Required package replacements:'
  if (( CHEESE_REPLACEMENT_NEEDED == 1 )); then
    printf '  - cheese -> snapshot\n'
  else
    printf '  (none)\n'
  fi
  printf '\n'
  print_list 'Missing required Awtarchy packages:' "${MISSING_REQUIRED[@]}"
  printf '\n'
  print_list 'Other missing current Arch catalog packages:' "${MISSING_ARCH[@]}"
  printf '\n'
  print_list 'Optional Arch packages not installed:' "${MISSING_OPTIONAL_ARCH[@]}"
  printf '\n'
  print_list 'Missing required Awtarchy AUR dependencies:' "${MISSING_REQUIRED_AUR[@]}"
  printf '\n'
  print_list 'Missing current AUR catalog packages:' "${MISSING_AUR[@]}"
  printf '\n'
  print_list 'Optional AUR packages not installed:' "${MISSING_OPTIONAL_AUR[@]}"
  printf '\n'
  if (( ${#MISSING_FLATPAK_IDS[@]} )); then
    printf '%s\n' 'Missing current Flatpak catalog apps:'
    local i
    for i in "${!MISSING_FLATPAK_IDS[@]}"; do
      printf '  - %s (%s)\n' "${MISSING_FLATPAK_NAMES[$i]}" "${MISSING_FLATPAK_IDS[$i]}"
    done
  else
    printf '%s\n' 'Missing current Flatpak catalog apps:' '  (none)'
  fi
  printf '\n'
  if (( ${#MISSING_OPTIONAL_FLATPAK_IDS[@]} )); then
    printf '%s\n' 'Optional Flatpak apps not installed:'
    local i
    for i in "${!MISSING_OPTIONAL_FLATPAK_IDS[@]}"; do
      printf '  - %s (%s)\n' "${MISSING_OPTIONAL_FLATPAK_NAMES[$i]}" "${MISSING_OPTIONAL_FLATPAK_IDS[$i]}"
    done
  else
    printf '%s\n' 'Optional Flatpak apps not installed:' '  (none)'
  fi
  printf '\n'
  print_list 'Retired Awtarchy-owned packages eligible for removal:' "${RETIRED_MANAGED[@]}"
  printf '\n'
  print_list 'Retired packages installed but not Awtarchy-owned (kept by default):' "${RETIRED_UNOWNED[@]}"
}

read_key() {
  local key rest
  IFS= read -rsn1 key </dev/tty || return 1
  if [[ $key == $'\033' ]]; then
    IFS= read -rsn2 -t 0.03 rest </dev/tty || true
    key+="$rest"
  fi
  printf '%s' "$key"
}

multi_select() {
  local title="$1" labels_name="$2" defaults_name="$3"
  local -n labels="$labels_name"
  local -n selected="$defaults_name"
  local current=0 key rows page start end i marker pointer

  (( ${#labels[@]} )) || return 0
  [[ -r /dev/tty && -w /dev/tty ]] || die "Interactive package reconciliation requires a terminal."

  while true; do
    rows="$(tput lines 2>/dev/null || printf '24')"
    [[ $rows =~ ^[0-9]+$ ]] || rows=24
    page=$(( rows - 8 ))
    (( page < 5 )) && page=5
    (( page > 18 )) && page=18
    start=$(( current - page / 2 ))
    (( start < 0 )) && start=0
    if (( start + page > ${#labels[@]} )); then
      start=$(( ${#labels[@]} - page ))
      (( start < 0 )) && start=0
    fi
    end=$(( start + page ))
    (( end > ${#labels[@]} )) && end=${#labels[@]}

    printf '\033[H\033[2J' >/dev/tty
    printf '%s\n\n' "$title" >/dev/tty
    printf '%s\n\n' 'Arrow keys move, Space toggles, A selects all, C clears all, Enter accepts, Esc cancels.' >/dev/tty
    for (( i=start; i<end; i++ )); do
      pointer=' '
      (( i == current )) && pointer='>'
      marker=' '
      (( selected[i] == 1 )) && marker='x'
      printf '%s [%s] %s\n' "$pointer" "$marker" "${labels[$i]}" >/dev/tty
    done
    if (( ${#labels[@]} > page )); then
      printf '\n%d-%d of %d\n' "$((start + 1))" "$end" "${#labels[@]}" >/dev/tty
    fi

    key="$(read_key)" || return 1
    case "$key" in
      $'\033[A'|k)
        if (( current > 0 )); then
          ((current--))
        else
          current=$((${#labels[@]} - 1))
        fi
        ;;
      $'\033[B'|j)
        if (( current + 1 < ${#labels[@]} )); then
          ((current++))
        else
          current=0
        fi
        ;;
      ' ')
        if (( selected[current] == 1 )); then selected[current]=0; else selected[current]=1; fi
        ;;
      a|A)
        for i in "${!selected[@]}"; do selected[i]=1; done
        ;;
      c|C)
        for i in "${!selected[@]}"; do selected[i]=0; done
        ;;
      ''|$'\n'|$'\r')
        return 0
        ;;
      $'\033'|q|Q)
        return 1
        ;;
    esac
  done
}

confirm_yes_no() {
  local prompt="$1" default_yes="${2:-0}" answer=""
  local suffix='[y/N]'
  (( default_yes == 1 )) && suffix='[Y/n]'
  printf '%s %s ' "$prompt" "$suffix" >/dev/tty
  IFS= read -r answer </dev/tty || return 1
  case "$answer" in
    y|Y|yes|YES) return 0 ;;
    n|N|no|NO) return 1 ;;
    '') (( default_yes == 1 )) ;;
    *) return 1 ;;
  esac
}


nvidia_rollback_package_name() {
  case "$1" in
    nvidia|nvidia-*|lib32-nvidia-*|opencl-nvidia*|lib32-opencl-nvidia*|libva-nvidia-driver|linux-*-nvidia*)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

installed_nvidia_package_names() {
  local pkg
  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    nvidia_rollback_package_name "$pkg" && printf '%s\n' "$pkg"
  done < <(pacman -Qq 2>/dev/null || true)
}

current_kernel_package_names() {
  local pkgbase_file pkg

  shopt -s nullglob
  for pkgbase_file in /usr/lib/modules/*/pkgbase; do
    [[ -r "$pkgbase_file" ]] || continue
    pkg="$(tr -d '\r\n' <"$pkgbase_file")"
    [[ -n "$pkg" ]] && printf '%s\n' "$pkg"
  done
  shopt -u nullglob
}

nvidia_rollback_candidate_packages() {
  local pkg
  local -a packages=()

  mapfile -t packages < <(installed_nvidia_package_names)
  (( ${#packages[@]} )) || return 1

  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    packages+=("$pkg")
    package_installed "${pkg}-headers" && packages+=("${pkg}-headers")
  done < <(current_kernel_package_names)

  printf '%s\n' "${packages[@]}" | sed '/^$/d' | LC_ALL=C sort -u
}

package_version() {
  pacman -Q "$1" 2>/dev/null | awk 'NR == 1 { print $2 }'
}

root_owned_nonwritable_path() {
  local path="$1" owner="" mode=""

  [[ -e "$path" && ! -L "$path" ]] || return 1
  owner="$(/usr/bin/stat -Lc '%u' -- "$path" 2>/dev/null)" || return 1
  mode="$(/usr/bin/stat -Lc '%a' -- "$path" 2>/dev/null)" || return 1
  [[ "$owner" == 0 && "$mode" =~ ^[0-7]{3,4}$ ]] || return 1
  (( (8#$mode & 0022) == 0 ))
}

trusted_nvidia_cache_archive() {
  local archive="$1"
  [[ -f "$archive" && ! -L "$archive" ]] || return 1
  root_owned_nonwritable_path "$archive"
}

find_cached_package_archive() {
  local pkg="$1" version="$2" candidate
  local -a matches=()

  shopt -s nullglob
  matches=(
    "${PACMAN_CACHE_DIR}/${pkg}-${version}-"*.pkg.tar.*
  )
  shopt -u nullglob

  for candidate in "${matches[@]}"; do
    [[ "$candidate" != *.sig ]] || continue
    trusted_nvidia_cache_archive "$candidate" || continue
    printf '%s\n' "$candidate"
    return 0
  done
  return 1
}

valid_archive_package_component() {
  [[ "$1" =~ ^[A-Za-z0-9@._+:-]+$ ]]
}

archive_url_exists() {
  local url="$1"
  have curl || return 1
  curl --fail --silent --show-error --location --head \
    --connect-timeout 4 --max-time 12 -- "$url" >/dev/null 2>&1
}

find_archlinux_archive_package_url() {
  local pkg="$1" version="$2" first="" arch="" extension="" filename="" url=""

  valid_archive_package_component "$pkg" || return 1
  valid_archive_package_component "$version" || return 1
  first="${pkg:0:1}"
  [[ "$first" =~ ^[A-Za-z0-9]$ ]] || return 1

  for arch in x86_64 any; do
    for extension in pkg.tar.zst pkg.tar.xz pkg.tar.gz; do
      filename="${pkg}-${version}-${arch}.${extension}"
      url="${ARCH_PACKAGE_ARCHIVE_BASE}/${first}/${pkg}/${filename}"
      if archive_url_exists "$url"; then
        printf '%s\n' "$url"
        return 0
      fi
    done
  done
  return 1
}

find_cachyos_archive_package_url() {
  local pkg="$1" version="$2" repo="" arch="" extension="" filename="" url=""
  local -a repo_arch_pairs=(
    "cachyos|x86_64"
    "cachyos-v3|x86_64_v3"
    "cachyos-v4|x86_64_v4"
  )

  valid_archive_package_component "$pkg" || return 1
  valid_archive_package_component "$version" || return 1

  local pair
  for pair in "${repo_arch_pairs[@]}"; do
    repo="${pair%%|*}"
    arch="${pair#*|}"
    for extension in pkg.tar.zst pkg.tar.xz pkg.tar.gz; do
      filename="${pkg}-${version}-${arch}.${extension}"
      url="${CACHY_PACKAGE_ARCHIVE_BASE}/${repo}/${filename}"
      if archive_url_exists "$url"; then
        printf '%s\n' "$url"
        return 0
      fi
    done
  done
  return 1
}

trusted_nvidia_history_source() {
  local source="$1"

  if [[ "$source" == "${PACMAN_CACHE_DIR}/"* ]]; then
    trusted_nvidia_cache_archive "$source"
    return $?
  fi

  if [[ "$source" == "${ARCH_PACKAGE_ARCHIVE_BASE}/"* \
    || "$source" == "${CACHY_PACKAGE_ARCHIVE_BASE}/"* ]];
  then
    [[ "$source" != *$'\n'* && "$source" != *$'\r'* && "$source" != *' '* ]]
    return $?
  fi
  return 1
}

find_historical_package_source() {
  local pkg="$1" version="$2" source=""

  source="$(find_cached_package_archive "$pkg" "$version" 2>/dev/null || true)"
  if [[ -n "$source" ]]; then
    printf '%s\n' "$source"
    return 0
  fi

  if [[ "$pkg" == linux-cachyos* ]]; then
    source="$(find_cachyos_archive_package_url "$pkg" "$version" 2>/dev/null || true)"
    if [[ -n "$source" ]]; then
      printf '%s\n' "$source"
      return 0
    fi
  fi

  source="$(find_archlinux_archive_package_url "$pkg" "$version" 2>/dev/null || true)"
  if [[ -n "$source" ]]; then
    printf '%s\n' "$source"
    return 0
  fi

  source="$(find_cachyos_archive_package_url "$pkg" "$version" 2>/dev/null || true)"
  [[ -n "$source" ]] || return 1
  printf '%s\n' "$source"
}

nvidia_driver_version_from_package_version() {
  local version="${1#*:}"
  version="${version%-*}"
  [[ "$version" =~ ^[0-9]+([.][0-9]+)+$ ]] || return 1
  printf '%s\n' "$version"
}

installed_nvidia_driver_version() {
  local version=""
  version="$(package_version nvidia-utils || true)"
  [[ -n "$version" ]] || return 1
  nvidia_driver_version_from_package_version "$version"
}

nvidia_module_package_name() {
  case "$1" in
    nvidia|nvidia-lts|nvidia-dkms|nvidia-open|nvidia-open-lts|nvidia-lts-open|nvidia-open-dkms|linux-*-nvidia|linux-*-nvidia-open)
      return 0
      ;;
    *)
      return 1
      ;;
  esac
}

nvidia_driver_switch_package_name() {
  case "$1" in
    nvidia-utils|lib32-nvidia-utils|opencl-nvidia|lib32-opencl-nvidia)
      return 0
      ;;
    *)
      nvidia_module_package_name "$1"
      ;;
  esac
}

installed_nvidia_driver_switch_packages() {
  local pkg
  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    nvidia_driver_switch_package_name "$pkg" && printf '%s\n' "$pkg"
  done < <(pacman -Qq 2>/dev/null || true)
}

archlinux_archive_package_versions() {
  local pkg="$1" first="" index_url="" pattern=""

  valid_archive_package_component "$pkg" || return 1
  have curl || return 1
  first="${pkg:0:1}"
  [[ "$first" =~ ^[A-Za-z0-9]$ ]] || return 1
  index_url="${ARCH_PACKAGE_ARCHIVE_BASE}/${first}/${pkg}/"
  pattern="${pkg}-[^\"<>[:space:]]+-x86_64\\.pkg\\.tar\\.(zst|xz|gz)"

  curl --fail --silent --show-error --location \
    --connect-timeout 4 --max-time 25 -- "$index_url" \
    | grep -oE "$pattern" \
    | sed -E "s#^${pkg}-##; s#-x86_64\\.pkg\\.tar\\.(zst|xz|gz)\$##" \
    | LC_ALL=C sort -Vu
}

archlinux_archive_version_for_driver() {
  local pkg="$1" driver="$2" version="" parsed=""
  local -a matches=()

  while IFS= read -r version; do
    [[ -n "$version" ]] || continue
    parsed="$(nvidia_driver_version_from_package_version "$version" 2>/dev/null || true)"
    [[ "$parsed" == "$driver" ]] || continue
    matches+=("$version")
  done < <(archlinux_archive_package_versions "$pkg" 2>/dev/null || true)

  (( ${#matches[@]} > 0 )) || return 1
  printf '%s\n' "${matches[@]}" | LC_ALL=C sort -V | tail -n1
}

driver_version_is_older() {
  local candidate="$1" current="$2" first=""
  [[ "$candidate" != "$current" ]] || return 1
  first="$(printf '%s\n%s\n' "$candidate" "$current" | LC_ALL=C sort -V | head -n1)"
  [[ "$first" == "$candidate" ]]
}

available_nvidia_driver_releases() {
  local current_driver="" version="" driver=""
  local module_versions="" utils_versions="" common_versions=""
  local module_drivers="" utils_drivers=""

  current_driver="$(installed_nvidia_driver_version)" || return 1
  module_versions="$(mktemp)"
  utils_versions="$(mktemp)"
  module_drivers="$(mktemp)"
  utils_drivers="$(mktemp)"
  common_versions="$(mktemp)"

  if ! archlinux_archive_package_versions nvidia-open-dkms >"$module_versions" \
    || ! archlinux_archive_package_versions nvidia-utils >"$utils_versions";
  then
    rm -f -- "$module_versions" "$utils_versions" "$module_drivers" "$utils_drivers" "$common_versions"
    return 1
  fi

  while IFS= read -r version; do
    driver="$(nvidia_driver_version_from_package_version "$version" 2>/dev/null || true)"
    [[ -n "$driver" ]] && printf '%s\n' "$driver" >>"$module_drivers"
  done <"$module_versions"
  while IFS= read -r version; do
    driver="$(nvidia_driver_version_from_package_version "$version" 2>/dev/null || true)"
    [[ -n "$driver" ]] && printf '%s\n' "$driver" >>"$utils_drivers"
  done <"$utils_versions"

  awk 'NR == FNR { available[$0] = 1; next } available[$0]' \
    "$module_drivers" "$utils_drivers" \
    | LC_ALL=C sort -u >"$common_versions"

  local older_versions=""
  local driver_major=0 count=0
  older_versions="$(mktemp)"
  while IFS= read -r driver; do
    [[ -n "$driver" ]] || continue
    driver_major="${driver%%.*}"
    [[ "$driver_major" =~ ^[0-9]+$ ]] || continue
    (( driver_major >= 590 )) || continue
    driver_version_is_older "$driver" "$current_driver" || continue
    printf '%s\n' "$driver" >>"$older_versions"
  done <"$common_versions"

  while IFS= read -r driver; do
    [[ -n "$driver" ]] || continue
    printf '%s\n' "$driver"
    (( ++count >= 20 )) && break
  done < <(LC_ALL=C sort -Vr "$older_versions")

  rm -f -- "$module_versions" "$utils_versions" "$module_drivers" "$utils_drivers" "$common_versions" "$older_versions"
}

build_nvidia_release_bundle() {
  local target_driver="$1" output="$2"
  local pkg="" target_version="" current_version="" source=""
  local -a packages=(nvidia-utils nvidia-open-dkms)

  for pkg in lib32-nvidia-utils opencl-nvidia lib32-opencl-nvidia; do
    package_installed "$pkg" && packages+=("$pkg")
  done

  : >"$output"
  for pkg in "${packages[@]}"; do
    target_version="$(archlinux_archive_version_for_driver "$pkg" "$target_driver" 2>/dev/null || true)"
    [[ -n "$target_version" ]] || return 1
    source="$(find_archlinux_archive_package_url "$pkg" "$target_version" 2>/dev/null || true)"
    [[ -n "$source" ]] || return 1
    current_version="$(package_version "$pkg" || true)"
    [[ -n "$current_version" ]] || current_version='(not installed)'
    printf '%s\t%s\t%s\t%s\n' \
      "$pkg" "$current_version" "$target_version" "$source" >>"$output"
  done
}

ensure_nvidia_dkms_kernel_headers() {
  local kernel_pkg="" kernel_version="" header_pkg="" header_version="" source=""
  local -a sources=()

  while IFS= read -r kernel_pkg; do
    [[ -n "$kernel_pkg" ]] || continue
    kernel_version="$(package_version "$kernel_pkg" || true)"
    [[ -n "$kernel_version" ]] \
      || die "Cannot determine installed kernel package version for ${kernel_pkg}."

    [[ "$kernel_pkg" != linux-cachyos-eac ]] || continue
    header_pkg="${kernel_pkg}-headers"
    header_version="$(package_version "$header_pkg" || true)"
    if [[ "$header_version" == "$kernel_version" ]]; then
      continue
    fi

    source="$(find_historical_package_source "$header_pkg" "$kernel_version" 2>/dev/null || true)"
    [[ -n "$source" ]] \
      || die "Matching headers are unavailable for ${kernel_pkg} ${kernel_version}; refusing an NVIDIA DKMS switch."
    trusted_nvidia_history_source "$source" \
      || die "Kernel header source is not trusted: ${source}"
    sources+=("$source")
  done < <(current_kernel_package_names)

  if (( ${#sources[@]} > 0 )); then
    log 'Installing exact kernel headers required for the NVIDIA DKMS rollback...'
    as_root pacman -U --needed --noconfirm "${sources[@]}" \
      || die "Could not install matching kernel headers required for NVIDIA DKMS."
  fi
}

remove_nvidia_module_conflicts_for_dkms() {
  local pkg
  local -a conflicts=()

  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    nvidia_module_package_name "$pkg" || continue
    [[ "$pkg" == nvidia-open-dkms ]] && continue
    conflicts+=("$pkg")
  done < <(pacman -Qq 2>/dev/null || true)

  (( ${#conflicts[@]} > 0 )) || return 0
  log "Temporarily replacing NVIDIA module packages with nvidia-open-dkms: ${conflicts[*]}"
  as_root pacman -R --noconfirm -- "${conflicts[@]}"
}

refresh_nvidia_initramfs() {
  if have mkinitcpio; then
    as_root mkinitcpio -P
  elif have dracut; then
    as_root dracut --regenerate-all --force
  fi
}

verify_nvidia_dkms_release() {
  local target_driver="$1" status=""

  [[ "$(installed_nvidia_driver_version 2>/dev/null || true)" == "$target_driver" ]] || return 1
  [[ "$(nvidia_driver_version_from_package_version "$(package_version nvidia-open-dkms || true)" 2>/dev/null || true)" == "$target_driver" ]] \
    || return 1

  if have dkms; then
    status="$(dkms status -m nvidia -v "$target_driver" 2>/dev/null || true)"
    [[ "$status" == *installed* ]] || return 1
  fi
}

prepare_nvidia_driver_switch_snapshot() {
  local tmp=""
  local -a candidates=()

  mapfile -t candidates < <(installed_nvidia_driver_switch_packages)
  candidates+=(nvidia-open-dkms)
  tmp="$(mktemp)"
  printf '%s\n' "${candidates[@]}" | sed '/^$/d' | LC_ALL=C sort -u >"$tmp"
  mapfile -t candidates <"$tmp"
  rm -f -- "$tmp"

  prepare_nvidia_rollback_snapshot "${candidates[@]}"
}

restore_failed_nvidia_switch() {
  local reason="$1"

  if finalize_nvidia_rollback_snapshot; then
    warn "${reason}; restoring the pre-switch NVIDIA package set now."
    apply_nvidia_rollback 1
    refresh_nvidia_initramfs || true
    die "${reason}; the previous NVIDIA package set was restored."
  fi

  cleanup_nvidia_pending_snapshot
  NVIDIA_ROLLBACK_PENDING=""
  die "${reason}; Awtarchy could not finalize the return point, so automatic recovery was unavailable."
}

print_recoverable_nvidia_versions() {
  local current_driver="" version=""
  local -a versions=()

  current_driver="$(installed_nvidia_driver_version)" \
    || die "nvidia-utils is not installed; no NVIDIA driver version can be selected."
  mapfile -t versions < <(available_nvidia_driver_releases)

  printf 'Current NVIDIA driver: %s\n' "$current_driver"
  printf 'Available previous NVIDIA driver releases (Arch Linux Archive):\n'
  if (( ${#versions[@]} == 0 )); then
    printf '  (none)\n'
    return 1
  fi
  for version in "${versions[@]}"; do
    printf '  %s\n' "$version"
  done
}

apply_nvidia_history_version() {
  if package_installed linux-cachyos-eac; then
    die "Historical NVIDIA driver switching is not safe with the signed EAC kernel installed; follow CachyOS module compatibility guidance."
  fi
  local target_driver="$1" assume_yes="${2:-0}"
  local current_driver="" bundle="" pkg="" current_version="" target_version="" source=""
  local snapshot_rc=0 verification_failed=0 source_invalid=0
  local -a sources=()

  current_driver="$(installed_nvidia_driver_version)" \
    || die "nvidia-utils is not installed; no NVIDIA driver version can be selected."
  [[ "${current_driver%%.*}" =~ ^[0-9]+$ && "${current_driver%%.*}" -ge 590 ]] \
    || die "Archived release switching is supported only for the modern NVIDIA 590+ open-module stack."
  [[ "${target_driver%%.*}" =~ ^[0-9]+$ && "${target_driver%%.*}" -ge 590 ]] \
    || die "NVIDIA driver ${target_driver} predates Awtarchy's supported open-module rollback range."
  if [[ "$current_driver" == "$target_driver" ]]; then
    log "NVIDIA driver ${target_driver} is already installed."
    return 0
  fi

  bundle="$(mktemp)"
  if ! build_nvidia_release_bundle "$target_driver" "$bundle"; then
    rm -f -- "$bundle"
    die "NVIDIA driver ${target_driver} is not available as a complete nvidia-open-dkms/userspace release in the official Arch Linux Archive."
  fi

  if [[ ${AWTARCHY_TEST_MODE:-0} != 1 ]]; then
    printf '\nNVIDIA driver rollback plan:\n' >/dev/tty
    while IFS=$'\t' read -r pkg current_version target_version source; do
      printf '  %s: %s -> %s\n' "$pkg" "$current_version" "$target_version" >/dev/tty
    done <"$bundle"
    printf '\nCurrent kernels stay installed; Awtarchy will use nvidia-open-dkms for the selected release.\n' >/dev/tty
    printf 'A complete return point for the current NVIDIA package set is staged before anything is removed.\n' >/dev/tty
    printf 'If installation or verification fails, Awtarchy attempts to restore that return point automatically.\n' >/dev/tty
    printf 'A reboot is required before judging the selected driver.\n\n' >/dev/tty
  fi

  if (( assume_yes == 0 )); then
    confirm_yes_no "Switch NVIDIA driver from ${current_driver} to ${target_driver}?" 0 \
      || { rm -f -- "$bundle"; log 'NVIDIA driver version switch canceled.'; return 0; }
  fi

  prepare_nvidia_driver_switch_snapshot || snapshot_rc=$?
  case "$snapshot_rc" in
    0)
      ;;
    1)
      cleanup_nvidia_pending_snapshot
      NVIDIA_ROLLBACK_PENDING=""
      rm -f -- "$bundle"
      die "A complete return point for the current NVIDIA package set could not be staged. No packages were changed."
      ;;
    2)
      NVIDIA_ROLLBACK_PENDING=""
      rm -f -- "$bundle"
      die "No installed NVIDIA package set is available to protect before the version switch."
      ;;
    *)
      cleanup_nvidia_pending_snapshot
      NVIDIA_ROLLBACK_PENDING=""
      rm -f -- "$bundle"
      die "Could not prepare the NVIDIA return point. No packages were changed."
      ;;
  esac

  ensure_nvidia_dkms_kernel_headers

  while IFS=$'\t' read -r pkg current_version target_version source; do
    if ! trusted_nvidia_history_source "$source"; then
      source_invalid=1
      break
    fi
    sources+=("$source")
  done <"$bundle"
  if (( source_invalid == 1 )); then
    rm -f -- "$bundle"
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    die "Historical NVIDIA source validation failed. No NVIDIA packages were changed."
  fi

  if ! remove_nvidia_module_conflicts_for_dkms; then
    rm -f -- "$bundle"
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    die "Could not replace the current NVIDIA kernel-module package. No driver release was installed."
  fi

  if ! as_root pacman -U --needed --noconfirm "${sources[@]}"; then
    rm -f -- "$bundle"
    restore_failed_nvidia_switch "NVIDIA ${target_driver} package transaction failed"
  fi

  if have dkms; then
    if ! as_root dkms autoinstall -m nvidia -v "$target_driver"; then
      rm -f -- "$bundle"
      restore_failed_nvidia_switch "NVIDIA ${target_driver} DKMS build failed"
    fi
  fi

  while IFS=$'\t' read -r pkg current_version target_version source; do
    if [[ "$(package_version "$pkg" || true)" != "$target_version" ]]; then
      verification_failed=1
      warn "NVIDIA version switch verification failed for ${pkg}; expected ${target_version}."
    fi
  done <"$bundle"
  verify_nvidia_dkms_release "$target_driver" || verification_failed=1

  if (( verification_failed == 1 )); then
    rm -f -- "$bundle"
    restore_failed_nvidia_switch "NVIDIA ${target_driver} verification failed"
  fi

  if ! finalize_nvidia_rollback_snapshot; then
    rm -f -- "$bundle"
    die "NVIDIA ${target_driver} was installed, but Awtarchy could not preserve the pre-switch return point."
  fi

  refresh_nvidia_initramfs \
    || warn "NVIDIA ${target_driver} is installed, but initramfs refresh failed; inspect the system before rebooting."
  rm -f -- "$bundle"

  log "NVIDIA driver ${target_driver} is installed through nvidia-open-dkms."
  log "The previous NVIDIA package set is saved as the rollback point."
  log "Reboot before judging the selected driver."
}

pick_nvidia_history_version() {
  local current_driver="" answer="" i="" selected_driver=""
  local -a versions=()

  [[ -r /dev/tty && -w /dev/tty ]] \
    || die "NVIDIA driver version selection requires an interactive terminal."
  current_driver="$(installed_nvidia_driver_version)" \
    || die "nvidia-utils is not installed; no NVIDIA driver version can be selected."
  mapfile -t versions < <(available_nvidia_driver_releases)
  (( ${#versions[@]} > 0 )) \
    || die "No previous nvidia-open-dkms releases were found in the official Arch Linux Archive."

  printf '\nCurrent NVIDIA driver: %s\n' "$current_driver" >/dev/tty
  printf 'Available previous NVIDIA driver releases:\n' >/dev/tty
  for i in "${!versions[@]}"; do
    printf '  %d. %s\n' "$((i + 1))" "${versions[$i]}" >/dev/tty
  done
  printf '  q. Cancel\n\nChoose a driver version: ' >/dev/tty
  IFS= read -r answer </dev/tty || answer=q
  case "$answer" in
    q|Q|'')
      log 'NVIDIA driver version selection canceled.'
      return 0
      ;;
  esac
  [[ "$answer" =~ ^[0-9]+$ ]] || die "Invalid NVIDIA driver selection."
  (( answer >= 1 && answer <= ${#versions[@]} )) || die "Invalid NVIDIA driver selection."
  selected_driver="${versions[answer-1]}"
  apply_nvidia_history_version "$selected_driver" 0
}

validate_nvidia_rollback_storage() {
  root_owned_nonwritable_path "$NVIDIA_ROLLBACK_ROOT" \
    && [[ -d "$NVIDIA_ROLLBACK_ROOT" ]] \
    && root_owned_nonwritable_path "$NVIDIA_ROLLBACK_DIR" \
    && [[ -d "$NVIDIA_ROLLBACK_DIR" ]] \
    && root_owned_nonwritable_path "$NVIDIA_ROLLBACK_DIR/packages" \
    && [[ -d "$NVIDIA_ROLLBACK_DIR/packages" ]] \
    && root_owned_nonwritable_path "$NVIDIA_ROLLBACK_DIR/metadata" \
    && [[ -f "$NVIDIA_ROLLBACK_DIR/metadata" ]] \
    && root_owned_nonwritable_path "$NVIDIA_ROLLBACK_DIR/changes.tsv" \
    && [[ -f "$NVIDIA_ROLLBACK_DIR/changes.tsv" ]]
}

cleanup_nvidia_pending_snapshot() {
  if [[ -n "${NVIDIA_ROLLBACK_PENDING:-}" && -e "$NVIDIA_ROLLBACK_PENDING" ]]; then
    as_root rm -rf -- "$NVIDIA_ROLLBACK_PENDING" \
      || warn "Could not remove pending NVIDIA rollback state: $NVIDIA_ROLLBACK_PENDING"
  fi
}

stage_nvidia_rollback_archive() {
  local pkg="$1" version="$2" source="" archive_name="" sig_name="" tmp=""

  source="$(find_cached_package_archive "$pkg" "$version" 2>/dev/null || true)"
  if [[ -n "$source" ]]; then
    archive_name="$(basename -- "$source")"
    as_root install -m 0644 -- \
      "$source" "$NVIDIA_ROLLBACK_PENDING/packages/$archive_name" || return 1
    if [[ -f "${source}.sig" && ! -L "${source}.sig" ]]; then
      as_root install -m 0644 -- \
        "${source}.sig" "$NVIDIA_ROLLBACK_PENDING/packages/${archive_name}.sig" || return 1
    fi
    printf '%s\n' "$archive_name"
    return 0
  fi

  source="$(find_historical_package_source "$pkg" "$version" 2>/dev/null || true)"
  [[ -n "$source" ]] || return 1
  trusted_nvidia_history_source "$source" || return 1
  have curl || return 1
  have pacman-key || return 1

  archive_name="$(basename -- "$source")"
  sig_name="${archive_name}.sig"
  tmp="$(mktemp -d)"
  if ! curl --fail --silent --show-error --location \
      --connect-timeout 4 --max-time 180 --output "$tmp/$archive_name" -- "$source" \
    || ! curl --fail --silent --show-error --location \
      --connect-timeout 4 --max-time 30 --output "$tmp/$sig_name" -- "${source}.sig" \
    || ! as_root pacman-key --verify "$tmp/$sig_name" "$tmp/$archive_name" >/dev/null 2>&1 \
    || ! as_root install -m 0644 -- "$tmp/$archive_name" "$NVIDIA_ROLLBACK_PENDING/packages/$archive_name" \
    || ! as_root install -m 0644 -- "$tmp/$sig_name" "$NVIDIA_ROLLBACK_PENDING/packages/$sig_name";
  then
    rm -rf -- "$tmp"
    return 1
  fi
  rm -rf -- "$tmp"

  printf '%s\n' "$archive_name"
}

prepare_nvidia_rollback_snapshot() {
  local pkg="" version="" archive_name="" missing=0 metadata_tmp="" before_tmp=""
  local -a candidates=() missing_packages=()

  if (( $# > 0 )); then
    candidates=("$@")
  else
    mapfile -t candidates < <(nvidia_rollback_candidate_packages) || return 2
  fi
  (( ${#candidates[@]} )) || return 2

  NVIDIA_ROLLBACK_PENDING="${NVIDIA_ROLLBACK_DIR}.pending.$$"
  if ! as_root rm -rf -- "$NVIDIA_ROLLBACK_PENDING" \
    || ! as_root install -d -m 0755 -- \
      "$NVIDIA_ROLLBACK_ROOT" \
      "$NVIDIA_ROLLBACK_PENDING" \
      "$NVIDIA_ROLLBACK_PENDING/packages";
  then
    NVIDIA_ROLLBACK_PENDING=""
    return 3
  fi

  metadata_tmp="$(mktemp)"
  before_tmp="$(mktemp)"
  {
    printf 'created_at=%s\n' "$(date -Iseconds)"
    printf 'status=pending\n'
  } >"$metadata_tmp"
  : >"$before_tmp"

  for pkg in "${candidates[@]}"; do
    [[ -n "$pkg" ]] || continue
    version="$(package_version "$pkg" || true)"
    archive_name=""

    if [[ -z "$version" ]]; then
      printf '%s\t%s\t%s\n' "$pkg" '(not installed)' '' >>"$before_tmp"
      continue
    fi

    archive_name="$(stage_nvidia_rollback_archive "$pkg" "$version" 2>/dev/null || true)"
    if [[ -z "$archive_name" ]]; then
      missing=1
      missing_packages+=("$pkg")
    fi
    printf '%s\t%s\t%s\n' "$pkg" "$version" "$archive_name" >>"$before_tmp"
  done

  if (( missing == 1 )); then
    printf 'snapshot_complete=0\n' >>"$metadata_tmp"
  else
    printf 'snapshot_complete=1\n' >>"$metadata_tmp"
  fi

  if ! as_root install -m 0644 -- "$metadata_tmp" "$NVIDIA_ROLLBACK_PENDING/metadata" \
    || ! as_root install -m 0644 -- "$before_tmp" "$NVIDIA_ROLLBACK_PENDING/before.tsv";
  then
    rm -f -- "$metadata_tmp" "$before_tmp"
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    return 3
  fi
  rm -f -- "$metadata_tmp" "$before_tmp"

  if (( missing == 1 )); then
    warn "NVIDIA rollback point could not stage trusted package archives for: ${missing_packages[*]}"
    return 1
  fi

  return 0
}

finalize_nvidia_rollback_snapshot() {
  local pkg="" old_version="" archive_name="" current_version="" complete=1 changed=0
  local changes_tmp="" metadata_tmp=""

  [[ -n "$NVIDIA_ROLLBACK_PENDING" && -d "$NVIDIA_ROLLBACK_PENDING" ]] || return 1

  changes_tmp="$(mktemp)"
  metadata_tmp="$(mktemp)"
  : >"$changes_tmp"

  while IFS=$'\t' read -r pkg old_version archive_name; do
    [[ -n "$pkg" && -n "$old_version" ]] || continue
    current_version="$(package_version "$pkg" || true)"
    [[ -n "$current_version" ]] || current_version='(not installed)'
    [[ "$current_version" != "$old_version" ]] || continue

    changed=1
    if [[ "$old_version" != '(not installed)' ]]; then
      if [[ -z "$archive_name" || ! -f "$NVIDIA_ROLLBACK_PENDING/packages/$archive_name" ]]; then
        complete=0
      fi
    fi
    printf '%s\t%s\t%s\t%s\n' "$pkg" "$old_version" "$current_version" "$archive_name" >>"$changes_tmp"
  done <"$NVIDIA_ROLLBACK_PENDING/before.tsv"

  if (( changed == 0 )); then
    rm -f -- "$changes_tmp" "$metadata_tmp"
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    NVIDIA_ROLLBACK_COMPLETE=0
    return 1
  fi

  NVIDIA_ROLLBACK_COMPLETE="$complete"
  if ! cat -- "$NVIDIA_ROLLBACK_PENDING/metadata" >"$metadata_tmp"; then
    rm -f -- "$changes_tmp" "$metadata_tmp"
    die "Could not read pending NVIDIA rollback metadata."
  fi
  {
    printf 'status=available\n'
    printf 'finalized_at=%s\n' "$(date -Iseconds)"
    printf 'rollback_complete=%s\n' "$complete"
  } >>"$metadata_tmp"

  if ! as_root install -m 0644 -- "$changes_tmp" "$NVIDIA_ROLLBACK_PENDING/changes.tsv" \
    || ! as_root install -m 0644 -- "$metadata_tmp" "$NVIDIA_ROLLBACK_PENDING/metadata";
  then
    rm -f -- "$changes_tmp" "$metadata_tmp"
    die "Could not finalize the NVIDIA rollback point."
  fi
  rm -f -- "$changes_tmp" "$metadata_tmp"

  if ! as_root rm -rf -- "${NVIDIA_ROLLBACK_DIR}.previous"; then
    die "Could not clear the previous NVIDIA rollback staging path."
  fi
  if [[ -e "$NVIDIA_ROLLBACK_DIR" ]]; then
    if ! as_root mv -- "$NVIDIA_ROLLBACK_DIR" "${NVIDIA_ROLLBACK_DIR}.previous"; then
      die "Could not preserve the previous NVIDIA rollback point."
    fi
  fi
  if ! as_root mv -- "$NVIDIA_ROLLBACK_PENDING" "$NVIDIA_ROLLBACK_DIR"; then
    if [[ -e "${NVIDIA_ROLLBACK_DIR}.previous" ]]; then
      as_root mv -- "${NVIDIA_ROLLBACK_DIR}.previous" "$NVIDIA_ROLLBACK_DIR" \
        || warn "Could not restore the previous NVIDIA rollback point after persistence failure."
    fi
    die "Could not save the NVIDIA rollback point."
  fi
  if ! as_root rm -rf -- "${NVIDIA_ROLLBACK_DIR}.previous"; then
    warn "Saved the new NVIDIA rollback point, but could not remove the previous snapshot staging directory."
  fi
  NVIDIA_ROLLBACK_PENDING=""
  return 0
}

print_nvidia_rollback_changes() {
  local pkg="" old_version="" current_version="" archive_name=""

  [[ -r "$NVIDIA_ROLLBACK_DIR/changes.tsv" ]] || return 1
  printf '%s\n' 'NVIDIA/kernel packages changed:' >/dev/tty
  while IFS=$'\t' read -r pkg old_version current_version archive_name; do
    [[ -n "$pkg" ]] || continue
    printf '  %s: %s -> %s\n' "$pkg" "$old_version" "$current_version" >/dev/tty
  done <"$NVIDIA_ROLLBACK_DIR/changes.tsv"
}

apply_nvidia_rollback() {
  local assume_yes="${1:-0}" complete="" pkg="" old_version="" saved_current_version="" archive_name="" installed_version=""
  local metadata_tmp=""
  local changed=0
  local -a removals=() archives=()

  [[ -r "$NVIDIA_ROLLBACK_DIR/metadata" && -r "$NVIDIA_ROLLBACK_DIR/changes.tsv" ]] \
    || die "No saved NVIDIA rollback point is available."
  validate_nvidia_rollback_storage \
    || die "Saved NVIDIA rollback state is not root-owned and immutable enough for privileged package restore."

  complete="$(sed -n 's/^rollback_complete=//p' "$NVIDIA_ROLLBACK_DIR/metadata" | tail -n1)"
  [[ "$complete" == 1 ]] \
    || die "The saved NVIDIA rollback point is incomplete; refusing an automatic partial driver rollback."

  if [[ ${AWTARCHY_TEST_MODE:-0} != 1 ]]; then
    print_nvidia_rollback_changes
    printf '\nRollback restores the saved package versions and removes NVIDIA packages that were added by the switch.\n' >/dev/tty
    printf 'A reboot is recommended after rollback.\n\n' >/dev/tty
  fi

  while IFS=$'\t' read -r pkg old_version saved_current_version archive_name; do
    [[ -n "$pkg" && -n "$old_version" && -n "$saved_current_version" ]] || continue
    installed_version="$(package_version "$pkg" || true)"
    [[ -n "$installed_version" ]] || installed_version='(not installed)'
    if [[ "$installed_version" != "$old_version" && "$installed_version" != "$saved_current_version" ]]; then
      die "Saved NVIDIA rollback point no longer matches ${pkg}: expected ${saved_current_version} (or already-restored ${old_version}), found ${installed_version}. Refusing an automatic rollback after later package changes."
    fi
  done <"$NVIDIA_ROLLBACK_DIR/changes.tsv"

  if (( assume_yes == 0 )); then
    confirm_yes_no 'Restore the saved NVIDIA package state now?' 0 \
      || { log 'NVIDIA rollback canceled.'; return 0; }
  fi

  while IFS=$'\t' read -r pkg old_version saved_current_version archive_name; do
    [[ -n "$pkg" && -n "$old_version" ]] || continue
    installed_version="$(package_version "$pkg" || true)"
    [[ -n "$installed_version" ]] || installed_version='(not installed)'
    [[ "$installed_version" != "$old_version" ]] || continue

    if [[ "$old_version" == '(not installed)' ]]; then
      [[ "$installed_version" == '(not installed)' ]] || removals+=("$pkg")
      continue
    fi

    [[ -n "$archive_name" && "$archive_name" == "$(basename -- "$archive_name")" ]] \
      || die "Rollback archive name is invalid for ${pkg} ${old_version}."
    [[ -f "$NVIDIA_ROLLBACK_DIR/packages/$archive_name" && ! -L "$NVIDIA_ROLLBACK_DIR/packages/$archive_name" ]] \
      || die "Rollback archive is missing for ${pkg} ${old_version}."
    root_owned_nonwritable_path "$NVIDIA_ROLLBACK_DIR/packages/$archive_name" \
      || die "Rollback archive is not trusted for privileged restore: ${archive_name}."
    archives+=("$NVIDIA_ROLLBACK_DIR/packages/$archive_name")
  done <"$NVIDIA_ROLLBACK_DIR/changes.tsv"

  if (( ${#removals[@]} > 0 )); then
    if ! as_root pacman -R --noconfirm -- "${removals[@]}"; then
      die "NVIDIA rollback could not remove packages introduced by the driver switch."
    fi
    changed=1
  fi

  if (( ${#archives[@]} > 0 )); then
    if ! as_root pacman -U --needed --noconfirm "${archives[@]}"; then
      die "NVIDIA rollback package transaction failed."
    fi
    changed=1
  fi

  if (( changed == 0 )); then
    log 'Saved NVIDIA package state is already restored.'
    return 0
  fi

  while IFS=$'\t' read -r pkg old_version saved_current_version archive_name; do
    [[ -n "$pkg" && -n "$old_version" ]] || continue
    installed_version="$(package_version "$pkg" || true)"
    [[ -n "$installed_version" ]] || installed_version='(not installed)'
    if [[ "$installed_version" != "$old_version" ]]; then
      die "NVIDIA rollback verification failed for ${pkg}; expected ${old_version}, found ${installed_version}."
    fi
  done <"$NVIDIA_ROLLBACK_DIR/changes.tsv"

  refresh_nvidia_initramfs \
    || warn "NVIDIA packages were restored, but initramfs refresh failed; inspect the system before rebooting."

  metadata_tmp="$(mktemp)"
  if ! cat -- "$NVIDIA_ROLLBACK_DIR/metadata" >"$metadata_tmp"; then
    rm -f -- "$metadata_tmp"
    die "NVIDIA packages were restored, but rollback metadata could not be read for status update."
  fi
  {
    printf 'restored_at=%s\n' "$(date -Iseconds)"
    printf 'status=restored\n'
  } >>"$metadata_tmp"
  if ! as_root install -m 0644 -- "$metadata_tmp" "$NVIDIA_ROLLBACK_DIR/metadata"; then
    rm -f -- "$metadata_tmp"
    die "NVIDIA packages were restored, but rollback metadata could not be updated."
  fi
  rm -f -- "$metadata_tmp"

  log 'NVIDIA rollback completed. Reboot before judging the restored driver.'
}

confirm_nvidia_system_upgrade() {
  local snapshot_rc=0
  local -a nvidia_packages=()

  mapfile -t nvidia_packages < <(installed_nvidia_package_names)
  (( ${#nvidia_packages[@]} )) || return 0

  printf '\nNVIDIA drivers are installed on this system.\n' >/dev/tty
  printf 'This package plan requires a full system upgrade, which may update the NVIDIA driver and kernel.\n' >/dev/tty
  printf 'Awtarchy will save the currently cached driver/kernel packages first so they can be restored later.\n\n' >/dev/tty
  printf 'Current NVIDIA packages:\n' >/dev/tty
  pacman -Q "${nvidia_packages[@]}" 2>/dev/null | sed 's/^/  /' >/dev/tty || true
  printf '\n' >/dev/tty

  confirm_yes_no 'Allow the full system upgrade, including any available NVIDIA update?' 0 \
    || { log 'Package reconciliation canceled before NVIDIA/system upgrade.'; return 1; }

  prepare_nvidia_rollback_snapshot || snapshot_rc=$?
  case "$snapshot_rc" in
    0)
      log 'Saved a complete pre-upgrade NVIDIA/kernel rollback snapshot.'
      ;;
    1)
      printf '\nAwtarchy could not cache every currently installed NVIDIA/kernel package.\n' >/dev/tty
      printf 'A one-command rollback may be unavailable if one of those uncached packages changes.\n' >/dev/tty
      confirm_yes_no 'Continue with the NVIDIA/system upgrade anyway?' 0 \
        || {
          cleanup_nvidia_pending_snapshot
          NVIDIA_ROLLBACK_PENDING=""
          log 'Package reconciliation canceled because a complete rollback point was unavailable.'
          return 1
        }
      ;;
    2)
      NVIDIA_ROLLBACK_PENDING=""
      ;;
    *)
      die 'Could not prepare the NVIDIA rollback point.'
      ;;
  esac
  return 0
}

offer_nvidia_post_upgrade_choice() {
  [[ -n "$NVIDIA_ROLLBACK_PENDING" ]] || return 0

  if ! finalize_nvidia_rollback_snapshot; then
    log 'NVIDIA/kernel package versions did not change during the system upgrade.'
    return 0
  fi

  printf '\n' >/dev/tty
  print_nvidia_rollback_changes
  printf '\n' >/dev/tty

  if (( NVIDIA_ROLLBACK_COMPLETE == 1 )); then
    printf 'Rollback point saved. If a problem appears after reboot, run: awtarchy nvidia-rollback\n' >/dev/tty
    printf 'Some NVIDIA problems only appear after reboot or when launching a game.\n' >/dev/tty
    if ! confirm_yes_no 'Keep the new NVIDIA/kernel versions for now?' 1; then
      apply_nvidia_rollback 1
      return 20
    fi
  else
    warn 'NVIDIA/kernel packages changed, but the saved rollback point is incomplete.'
    warn 'Awtarchy will not attempt an unsafe partial automatic rollback.'
  fi
}

choose_ly_action() {
  install_ly=0
  enable_ly=0

  case "$LY_STATUS" in
    'not installed')
      if confirm_yes_no 'Install and enable Ly on tty2?' 0; then
        install_ly=1
        enable_ly=1
      fi
      ;;
    'installed, not enabled on tty2')
      if confirm_yes_no 'Enable installed Ly on tty2?' 0; then
        enable_ly=1
      fi
      ;;
    'installed and enabled on tty2')
      printf '\nLy is already installed and enabled on tty2; leaving it unchanged.\n' >/dev/tty
      ;;
    *)
      printf '\nLy state is %s; leaving it unchanged.\n' "$LY_STATUS" >/dev/tty
      ;;
  esac
}

selected_values() {
  local values_name="$1" flags_name="$2" output_name="$3"
  local -n values="$values_name"
  local -n flags="$flags_name"
  local -n output="$output_name"
  local i
  output=()
  for i in "${!values[@]}"; do
    (( flags[i] == 1 )) && output+=("${values[$i]}")
  done
}

root_free_mib() {
  local available_kib=""
  available_kib="$(/usr/bin/df -Pk / 2>/dev/null | awk 'NR == 2 { print $4 }')"
  [[ $available_kib =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' "$(( available_kib / 1024 ))"
}

recover_package_disk_headroom() {
  local preferred_mib="${AWTARCHY_UPDATE_PREFERRED_FREE_MIB:-4096}"
  local required_mib="${AWTARCHY_UPDATE_REQUIRED_FREE_MIB:-1024}"
  local free_mib="" paccache_bin=""

  [[ $preferred_mib =~ ^[0-9]+$ && $required_mib =~ ^[0-9]+$ ]] \
    || die "Invalid update disk-space threshold override."
  (( preferred_mib >= required_mib )) \
    || die "Preferred update disk-space threshold cannot be below the required threshold."

  free_mib="$(root_free_mib)" \
    || die "Could not determine free space on the root filesystem."
  (( free_mib >= preferred_mib )) && return 0

  for paccache_bin in /usr/bin/paccache /usr/sbin/paccache; do
    [[ -x $paccache_bin ]] && break
    paccache_bin=""
  done

  if [[ -n $paccache_bin ]]; then
    log "Root filesystem has ${free_mib} MiB free; pruning old pacman cache entries while keeping two package versions..."
    if ! as_root "$paccache_bin" -rk2; then
      die "Automatic pacman cache pruning failed."
    fi
    free_mib="$(root_free_mib)" \
      || die "Could not re-check free space after pacman cache pruning."
  fi

  (( free_mib >= required_mib )) \
    || die "Root filesystem has only ${free_mib} MiB free; at least ${required_mib} MiB is required before continuing package installation."

  if (( free_mib < preferred_mib )); then
    warn "Root filesystem has ${free_mib} MiB free; continuing above the ${required_mib} MiB hard minimum."
  fi
}

as_root() {
  if (( EUID == 0 )); then
    "$@"
  else
    sudo -- "$@"
  fi
}

stop_aur_sudo_keepalive() {
  local pid="${AUR_SUDO_KEEPALIVE_PID:-}"
  AUR_SUDO_KEEPALIVE_PID=""
  [[ "$pid" =~ ^[0-9]+$ ]] || return 0
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}

start_aur_sudo_keepalive() {
  local owner_pid="$$"

  (( EUID == 0 )) && return 0
  stop_aur_sudo_keepalive
  (
    while kill -0 "$owner_pid" 2>/dev/null; do
      sleep 30
      kill -0 "$owner_pid" 2>/dev/null || break
      /usr/bin/sudo -n -v >/dev/null 2>&1 || break
    done
  ) &
  AUR_SUDO_KEEPALIVE_PID=$!
}

pacman_recovery_supported_runtime() {
  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    return 0
  fi
  # Always invoke the absolute pacman binary below. PATH shims, aliases or
  # a /usr/sbin preference must not make genuine Arch installations fail.
  [[ -x /usr/bin/pacman ]]
}

pacman_recovery_configure() {
  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    PACMAN_RECOVERY_PACMAN="${AWTARCHY_PACMAN_BIN:?test mode requires AWTARCHY_PACMAN_BIN}"
    PACMAN_RECOVERY_PACMAN_CONF_BIN="${AWTARCHY_PACMAN_CONF_BIN:-/nonexistent/pacman-conf}"
    PACMAN_RECOVERY_CONF="${AWTARCHY_PACMAN_CONF:?test mode requires AWTARCHY_PACMAN_CONF}"
    PACMAN_RECOVERY_SYNC_DIR="${AWTARCHY_PACMAN_SYNC_DIR:?test mode requires AWTARCHY_PACMAN_SYNC_DIR}"
    PACMAN_RECOVERY_CACHY_RATE="${AWTARCHY_CACHY_RATE_BIN:-/nonexistent/cachyos-rate-mirrors}"
    PACMAN_RECOVERY_REFLECTOR="${AWTARCHY_REFLECTOR_BIN:-/nonexistent/reflector}"
    PACMAN_RECOVERY_CURL="${AWTARCHY_CURL_BIN:-/nonexistent/curl}"
    PACMAN_RECOVERY_SKIP_MIRROR_REFRESH="${AWTARCHY_SKIP_MIRROR_REFRESH:-0}"
  else
    PACMAN_RECOVERY_PACMAN=/usr/bin/pacman
    PACMAN_RECOVERY_PACMAN_CONF_BIN=/usr/bin/pacman-conf
    PACMAN_RECOVERY_CONF=/etc/pacman.conf
    PACMAN_RECOVERY_SYNC_DIR=/var/lib/pacman/sync
    PACMAN_RECOVERY_CACHY_RATE=/usr/bin/cachyos-rate-mirrors
    PACMAN_RECOVERY_REFLECTOR=/usr/bin/reflector
    PACMAN_RECOVERY_CURL=/usr/bin/curl
    PACMAN_RECOVERY_SKIP_MIRROR_REFRESH=0
  fi

  [[ -x $PACMAN_RECOVERY_PACMAN ]] \
    || { warn "Pacman recovery binary is unavailable: ${PACMAN_RECOVERY_PACMAN}"; return 1; }
  [[ -r $PACMAN_RECOVERY_CONF ]] \
    || { warn "Pacman recovery configuration is unavailable: ${PACMAN_RECOVERY_CONF}"; return 1; }
}

pacman_recovery_as_root() {
  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    "$@"
  else
    as_root "$@"
  fi
}

# Only the two explicitly requested Umbriel replacements are preapproved.
# Keep other pacman questions, sudo authentication, progress and Ctrl-C live.
umbriel_pacman_capture() {
  local raw_file="$1"
  shift
  LC_ALL=C python3 -c '
import fcntl
import os
import pty
import re
import struct
import sys
import termios

pairs = (b"umbriel", b"xdg-desktop-portal-umbriel")
version = rb"(?:-[0-9][A-Za-z0-9._:+~\-]*)?"
patterns = {}
for stable in pairs:
    old = stable + b"-git"
    patterns[old] = (
        re.compile(rb":: " + stable + version + rb" and " + old + version
                   + rb" are in conflict(?: \([^()\r\n]+\))?\. Remove "
                   + old + rb"\? \[y/N\] *"),
        re.compile(rb":: Replace " + old + rb" with extra/" + stable
                   + rb"\? \[Y/n\] *"),
    )
ansi = re.compile(rb"\x1b\[[0-?]*[ -/]*[@-~]")
pending = b""
answered = set()
approval_open = True
first_read = True
with open(sys.argv[1], "wb") as log:
    def read_output(fd):
        global pending, approval_open, first_read
        if first_read:
            first_read = False
            try:
                size = os.get_terminal_size(0)
                fcntl.ioctl(fd, termios.TIOCSWINSZ,
                            struct.pack("HHHH", size.lines, size.columns, 0, 0))
            except OSError:
                pass
        data = os.read(fd, 65536)
        log.write(data)
        log.flush()
        if approval_open:
            combined = pending + data
            clean = ansi.sub(b"", combined)
            if (b":: Proceed with installation?" in clean
                    or b":: Processing package changes" in clean):
                approval_open = False
            else:
                pending = re.split(rb"[\r\n]", combined)[-1][-4096:]
                line = ansi.sub(b"", pending)
                for old, allowed in patterns.items():
                    if old not in answered and any(p.fullmatch(line) for p in allowed):
                        answered.add(old)
                        pending = b""
                        os.write(fd, b"y\n")
                        break
        return data

    status = os.waitstatus_to_exitcode(pty.spawn(sys.argv[2:], master_read=read_output))
sys.exit(status if status >= 0 else 128 - status)
' "$raw_file" "$@"
}

pacman_recovery_run_capture() {
  local root_mode="$1" error_file="$2"
  shift 2
  local rc=0

  : >"$error_file"
  # Pacman sends dependency details to stdout and preparation errors to
  # stderr. On an interactive full upgrade, keep all three child descriptors
  # attached to a real PTY; a pipe suppresses pacman's download progress.
  # Capture only terminal output (never input), then normalize terminal
  # control sequences for the existing recovery parsers.
  if [[ $root_mode == root && ( ${1:-} == -Syu || ${1:-} == -Syyu ) ]]; then
    local raw_file="" command=""
    local -a statuses=() argv=("$PACMAN_RECOVERY_PACMAN" "$@")
    if [[ -t 0 && -t 1 ]]; then
      [[ -x /usr/bin/script && -x /bin/bash ]] || {
        warn "Interactive pacman capture requires util-linux script; no upgrade started."
        return 1
      }
      raw_file="$(mktemp)" || return 1
      if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} != 1 && $EUID -ne 0 ]]; then
        argv=(/usr/bin/sudo -- "${argv[@]}")
      fi
      # script accepts a shell command, not argv. Quote each argument for the
      # fixed Bash interpreter; never evaluate caller-supplied shell syntax.
      printf -v command '%q ' "${argv[@]}"
      if [[ ${UMBRIEL_STABLE_ONLY:-0} == 1 &&
            $# -eq 4 && $2 == --needed &&
            $3 == extra/umbriel && $4 == extra/xdg-desktop-portal-umbriel ]]; then
        # Preserve the normal transaction review; accept only the two
        # requested package replacements without an additional question.
        umbriel_pacman_capture "$raw_file" "${argv[@]}" || rc=$?
      elif SHELL=/bin/bash BASH_ENV=/dev/null ENV=/dev/null \
          /usr/bin/script --quiet --return --flush --echo never \
          --command "$command" "$raw_file"; then
        rc=0
      else
        rc=$?
      fi
      if ! LC_ALL=C tr '\r' '\n' <"$raw_file" |
          LC_ALL=C sed -E $'s/\033\\[[0-?]*[ -/]*[@-~]//g' >"$error_file"; then
        rm -f -- "$raw_file"
        : >"$error_file"
        warn "Could not normalize upgrade output; automatic recovery is disabled for this attempt."
        return 1
      fi
      rm -f -- "$raw_file"
    else
      # CI and other noninteractive callers have no terminal to preserve.
      if pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" "$@" 2>&1 | tee "$error_file"; then
        return 0
      else
        statuses=("${PIPESTATUS[@]}")
      fi
      rc="${statuses[0]}"
      if (( statuses[1] != 0 )); then
        : >"$error_file"
        if (( rc >= 128 || statuses[1] >= 128 )); then
          return 130
        fi
        warn "Could not capture full upgrade output; automatic recovery is disabled for this attempt."
        return 1
      fi
    fi
    # Ctrl-C must never trigger another upgrade or a removal, even if pacman
    # uses an ordinary failure status for an interrupted transaction.
    if (( rc >= 128 )) ||
        { (( rc != 0 )) && grep -Eiq 'interrupt signal received|aborted by user|interrupted by user' "$error_file"; }; then
      : >"$error_file"
      return 130
    fi
    return "$rc"
  fi
  if [[ $root_mode == root ]]; then
    if pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" "$@" 2>"$error_file"; then
      rc=0
    else
      rc=$?
    fi
  else
    if "$PACMAN_RECOVERY_PACMAN" "$@" 2>"$error_file"; then
      rc=0
    else
      rc=$?
    fi
  fi

  if [[ -s $error_file ]]; then
    cat -- "$error_file" >&2
  fi
  return "$rc"
}

pacman_recovery_parse_repos() {
  local error_file="$1" line
  local saw_sync_failure=0
  local -a repos=()

  grep -Fq 'failed to synchronize all databases' "$error_file" \
    && saw_sync_failure=1

  while IFS= read -r line; do
    if [[ $line =~ ^error:\ database\ \'([A-Za-z0-9@._+:-]+)\'\ is\ not\ valid\ \(invalid\ or\ corrupted\ database\ \(PGP\ signature\)\)$ ]]; then
      repos+=("${BASH_REMATCH[1]}")
      continue
    fi
    if (( saw_sync_failure == 1 )) \
      && [[ $line =~ ^error:\ ([A-Za-z0-9@._+:-]+):\ signature\ from\ .+\ is\ invalid$ ]]; then
      repos+=("${BASH_REMATCH[1]}")
    fi
  done <"$error_file"

  (( ${#repos[@]} > 0 )) || return 1
  printf '%s\n' "${repos[@]}" | LC_ALL=C sort -u
}

pacman_recovery_repo_is_cachyos() {
  [[ $1 == cachyos || $1 == cachyos-* ]]
}

pacman_recovery_repo_is_arch() {
  [[ $1 =~ ^(core|extra|multilib)(-testing|-staging)?$ ]]
}

pacman_recovery_repo_in_list() {
  local needle="$1" item
  shift
  for item in "$@"; do
    [[ $item == "$needle" ]] && return 0
  done
  return 1
}

pacman_recovery_write_config_without_repos() {
  local destination="$1"
  shift
  local -a blocked=("$@")
  local line section="" skip=0

  : >"$destination"
  while IFS= read -r line || [[ -n $line ]]; do
    if [[ $line =~ ^\[([A-Za-z0-9@._+:-]+)\][[:space:]]*$ ]]; then
      section="${BASH_REMATCH[1]}"
      if pacman_recovery_repo_in_list "$section" "${blocked[@]}"; then
        skip=1
      else
        skip=0
      fi
    fi
    (( skip == 1 )) || printf '%s\n' "$line" >>"$destination"
  done <"$PACMAN_RECOVERY_CONF"
}

pacman_recovery_bootstrap_tool() {
  local kind="$1"
  shift
  local -a repos=("$@")
  local tmp_conf

  tmp_conf="$(mktemp)"
  pacman_recovery_write_config_without_repos "$tmp_conf" "${repos[@]}"

  case "$kind" in
    cachyos)
      log "CachyOS mirror tool is missing; bootstrapping rate-mirrors and cachyos-rate-mirrors without the broken repository."
      if ! pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" \
        --config "$tmp_conf" -S --needed --noconfirm rate-mirrors cachyos-rate-mirrors; then
        rm -f -- "$tmp_conf"
        warn "Could not bootstrap cachyos-rate-mirrors; continuing with targeted database resync only."
        return 1
      fi
      ;;
    arch)
      log "Arch mirror tool is missing; trying to bootstrap reflector without the broken repository."
      if ! pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" \
        --config "$tmp_conf" -S --needed --noconfirm reflector; then
        rm -f -- "$tmp_conf"
        warn "Could not bootstrap reflector; continuing with targeted database resync only."
        return 1
      fi
      ;;
    *)
      rm -f -- "$tmp_conf"
      return 1
      ;;
  esac

  rm -f -- "$tmp_conf"
}

pacman_recovery_refresh_mirrors() {
  local -a repos=("$@")
  local repo need_cachy=0 need_arch=0

  [[ $PACMAN_RECOVERY_SKIP_MIRROR_REFRESH == 1 ]] && return 0

  for repo in "${repos[@]}"; do
    pacman_recovery_repo_is_cachyos "$repo" && need_cachy=1
    pacman_recovery_repo_is_arch "$repo" && need_arch=1
  done

  if (( need_cachy == 1 )); then
    if [[ ! -x $PACMAN_RECOVERY_CACHY_RATE ]]; then
      pacman_recovery_bootstrap_tool cachyos "${repos[@]}" || true
    fi
    if [[ -x $PACMAN_RECOVERY_CACHY_RATE ]]; then
      log "Refreshing CachyOS mirrors before retrying pacman..."
      pacman_recovery_as_root "$PACMAN_RECOVERY_CACHY_RATE" \
        || warn "CachyOS mirror refresh failed; continuing with targeted database resync only."
    fi
  fi

  if (( need_arch == 1 )); then
    if [[ ! -x $PACMAN_RECOVERY_REFLECTOR ]]; then
      pacman_recovery_bootstrap_tool arch "${repos[@]}" || true
    fi
    if [[ -x $PACMAN_RECOVERY_REFLECTOR ]]; then
      log "Refreshing standard Arch mirrors before retrying pacman..."
      pacman_recovery_as_root "$PACMAN_RECOVERY_REFLECTOR" \
        --verbose --latest 5 --sort rate --save /etc/pacman.d/mirrorlist \
        || warn "Arch mirror refresh failed; continuing with targeted database resync only."
    fi
  fi
}

pacman_recovery_confirm() {
  local answer=""
  local -a repos=("$@")

  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    case "${AWTARCHY_ASSUME_PACMAN_REPAIR:-no}" in
      y|Y|yes|YES) return 0 ;;
      *) return 1 ;;
    esac
  fi

  if [[ ! -r /dev/tty || ! -w /dev/tty ]]; then
    warn "Pacman has an invalid signed repository database, but no interactive terminal is available for repair approval."
    return 1
  fi

  printf '\nAwtarchy detected an invalid signed pacman repository database:\n' >/dev/tty
  printf '  - %s\n' "${repos[@]}" >/dev/tty
  printf '\nAwtarchy can refresh supported mirrors, remove only the affected cached\n' >/dev/tty
  printf 'repository database/signature files, force a fresh sync, and retry once.\n' >/dev/tty
  printf 'It will not disable signature checking or reset your pacman keyring.\n\n' >/dev/tty
  printf 'Attempt this repair? [y/N] ' >/dev/tty
  IFS= read -r answer </dev/tty || answer=''
  case "$answer" in
    y|Y|yes|YES) return 0 ;;
    *)
      printf 'Pacman repository repair skipped.\n' >/dev/tty
      return 1
      ;;
  esac
}

pacman_recovery_clear_sync_databases() {
  local repo
  for repo in "$@"; do
    pacman_recovery_as_root rm -f -- \
      "${PACMAN_RECOVERY_SYNC_DIR}/${repo}.db" \
      "${PACMAN_RECOVERY_SYNC_DIR}/${repo}.db.sig"
  done
}

pacman_recovery_repair() {
  local -a repos=("$@")
  local error_file rc=0

  (( ${#repos[@]} > 0 )) || return 1
  pacman_recovery_confirm "${repos[@]}" || return 1

  pacman_recovery_refresh_mirrors "${repos[@]}"
  pacman_recovery_clear_sync_databases "${repos[@]}"

  error_file="$(mktemp)"
  log "Forcing a fresh pacman database sync..."
  if pacman_recovery_run_capture root "$error_file" -Syy; then
    rm -f -- "$error_file"
    log "Pacman repository database recovery completed."
    return 0
  else
    rc=$?
  fi
  rm -f -- "$error_file"
  warn "Pacman database resync still failed; no signature checks were bypassed and no keyring changes were made."
  return "$rc"
}

pacman_sync_db_preflight() {
  local error_file rc=0
  local -a repos=()

  pacman_recovery_supported_runtime || return 0
  pacman_recovery_configure || return 1

  error_file="$(mktemp)"
  if pacman_recovery_run_capture user "$error_file" -Slq >/dev/null; then
    rm -f -- "$error_file"
    return 0
  else
    rc=$?
  fi

  mapfile -t repos < <(pacman_recovery_parse_repos "$error_file" || true)
  rm -f -- "$error_file"
  (( ${#repos[@]} > 0 )) || return "$rc"
  pacman_recovery_repair "${repos[@]}"
}


# Print queries can return file:// paths for cached archives, even when
# Pacman still needs signatures from an HTTP(S) mirror. Use pacman-conf
# to resolve Includes and repository mirror variables.
pacman_mirror_online_url() {
  local repo="$1" file="$2" location="$3" server=""
  if [[ $location == https://* || $location == http://* ]]; then
    printf '%s\n' "$location"
    return 0
  fi
  [[ $location == file://* && -n $file && $file != */* ]] || return 1
  [[ -x $PACMAN_RECOVERY_PACMAN_CONF_BIN ]] || return 1
  while IFS= read -r server; do
    [[ $server == https://* || $server == http://* ]] || continue
    printf '%s/%s\n' "${server%/}" "$file"
    return 0
  done < <("$PACMAN_RECOVERY_PACMAN_CONF_BIN" -r "$repo" Server 2>/dev/null)
  return 1
}

# Print-only operations never refresh databases or install packages.
pacman_mirror_upgrade_urls() {
  local printed_urls="" repo="" file="" url="" resolved=""
  if (( $# )); then
    printed_urls="$("$PACMAN_RECOVERY_PACMAN" "$@" --print --print-format $'%r\t%f\t%l' 2>/dev/null)" || return 1
  else
    printed_urls="$("$PACMAN_RECOVERY_PACMAN" -Sup --print-format $'%r\t%f\t%l' 2>/dev/null)" || return 1
  fi
  [[ -n $printed_urls ]] || return 0
  while IFS=$'\t' read -r repo file url; do
    resolved="$(pacman_mirror_online_url "$repo" "$file" "$url")" || continue
    printf '%s\t%s\n' "$repo" "$resolved"
  done <<<"$printed_urls"
}
pacman_mirror_known_repo() {
  pacman_recovery_repo_is_arch "$1" || pacman_recovery_repo_is_cachyos "$1"
}
# A failed full-upgrade --print preview can omit the stalled archive or be
# unavailable. Resolve an exact archive via the read-only sync database rather
# than guessing the repository from a shared mirror's hostname.
pacman_mirror_repo_from_archive() {
  local filename="${1%.sig}" package_name="" name="" repo="" file="" location=""
  local archive_listing="" verified=""
  [[ $filename != */* ]] || return 1
  # Arch archive: name-version-release-architecture.pkg.tar.extension.
  # Require an explicit numeric version while allowing hyphenated names.
  if [[ ! $filename =~ ^([A-Za-z0-9@._+-]+)-([0-9][A-Za-z0-9.+_:~]*-[0-9][A-Za-z0-9.+_]*-[A-Za-z0-9_]+)\.pkg\.tar\.(zst|xz|gz|bz2|lz4)$ ]]; then
    return 1
  fi
  package_name="${BASH_REMATCH[1]}"
  archive_listing="$("$PACMAN_RECOVERY_PACMAN" -Sp --print-format $'%n\t%r\t%f\t%l' -- "$package_name" 2>/dev/null)" || return 1
  while IFS=$'\t' read -r name repo file location; do
    [[ $name == "$package_name" && $file == "$filename" ]] || continue
    pacman_mirror_known_repo "$repo" || continue
    verified="$(pacman_mirror_online_url "$repo" "$file" "$location")" || continue
    [[ $verified == http://* || $verified == https://* ]] || continue
    printf '%s\n' "$repo"
    return 0
  done <<<"$archive_listing"
  return 1
}


# In failure mode match the exact missing archive; in probe mode sample at
# most six package signatures to keep startup bounded (not exhaustive).
pacman_mirror_find_failed_repo() {
  local errors="$1" mode="$2" file="" line repo url code index=0
  shift 2
  local -a urls=()
  if [[ $mode == failure || $mode == slow ]]; then
    while IFS= read -r line; do
      if [[ $mode == failure &&
            $line =~ ^error:\ failed\ retrieving\ file\ \'([^\']+)\'\ from\ .*:\ The\ requested\ URL\ returned\ error:\ 404$ ]]; then
        file="${BASH_REMATCH[1]}"
        break
      fi
      # Only the exact libalpm low-speed error authorizes this recovery.
      # An unrelated DNS/TLS/signature failure never changes mirrors.
      if [[ $mode == slow &&
            $line == *'Operation too slow. Less than 1 bytes/sec transferred the last 10 seconds'* &&
            $line =~ ^error:\ failed\ retrieving\ file\ \'([^\']+)\'\ from\  ]]; then
        file="${BASH_REMATCH[1]}"
        break
      fi
    done <"$errors"
    [[ -n $file ]] || return 1
  fi
  mapfile -t urls < <(pacman_mirror_upgrade_urls "$@")
  local step=1
  if [[ $mode == probe ]]; then
    (( ${#urls[@]} > 0 )) || return 1
    step=$(( (${#urls[@]} + 5) / 6 ))
    [[ -x $PACMAN_RECOVERY_CURL ]] || return 1
  fi
  for (( index=0; index<${#urls[@]}; index+=step )); do
    IFS=$'\t' read -r repo url <<<"${urls[index]}"
    pacman_mirror_known_repo "$repo" || continue
    [[ $url == http://* || $url == https://* ]] || continue
    if [[ $mode == failure || $mode == slow ]]; then
      [[ $url == */"$file" || $url == */"${file%.sig}" ]] || continue
    else
      [[ $url == *.pkg.tar.* ]] || continue
      code="$("$PACMAN_RECOVERY_CURL" -LI --silent --connect-timeout 1 \
        --max-time 2 --output /dev/null --write-out '%{http_code}' \
        -- "${url}.sig" 2>/dev/null || true)"
      if [[ ${PACMAN_MIRROR_REPORT_VERBOSE:-0} == 1 ]]; then
        printf '  %s: HTTP %s (%s)\n' "$repo" "${code:-unavailable}" "${url}.sig" >&2
      fi
      [[ $code == 404 ]] || continue
    fi
    printf '%s\n' "$repo"
    return 0
  done
  if [[ $mode == failure || $mode == slow ]]; then
    pacman_mirror_repo_from_archive "$file"
    return $?
  fi
  return 1
}

pacman_mirror_repair_404() {
  local repo="$1" manual="${2:-0}" reason="${3:-404}" answer="" backup=""
  [[ $reason == 404 || $reason == slow ]] || return 1
  pacman_mirror_known_repo "$repo" || return 1
  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    [[ ${AWTARCHY_ASSUME_PACMAN_REPAIR:-no} == yes ]] || return 1
  else
    [[ -r /dev/tty && -w /dev/tty ]] || return 1
    if [[ $manual == 1 ]]; then
      printf '\nAwtarchy manual mirror recovery requested (%s).\n' "$repo" >/dev/tty
    elif [[ $reason == slow ]]; then
      printf '\nAwtarchy detected a stalled pacman mirror download (%s).\n' "$repo" >/dev/tty
    else
      printf '\nAwtarchy detected a package mirror HTTP 404 (%s).\n' "$repo" >/dev/tty
    fi
    printf 'Refreshing mirrors also performs a full system upgrade, potentially\n' >/dev/tty
    printf 'including the kernel and GPU drivers. Signatures remain verified.\n' >/dev/tty
    printf 'Repair mirror and upgrade the system? [y/N] ' >/dev/tty
    IFS= read -r answer </dev/tty || answer=""
    [[ $answer == y || $answer == Y || $answer == yes || $answer == YES ]] || return 1
  fi
  if pacman_recovery_repo_is_arch "$repo"; then
    [[ -x $PACMAN_RECOVERY_REFLECTOR ]] || { warn "reflector is unavailable"; return 1; }
    if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} != 1 && -f /etc/pacman.d/mirrorlist && ! -L /etc/pacman.d/mirrorlist ]]; then
      backup="/etc/pacman.d/mirrorlist.awtarchy-$(date -u +%Y%m%dT%H%M%SZ).bak"
      pacman_recovery_as_root cp -p -- /etc/pacman.d/mirrorlist "$backup" || return 1
    fi
    pacman_recovery_as_root "$PACMAN_RECOVERY_REFLECTOR" \
      --protocol https --age 12 --latest 20 --sort rate --save /etc/pacman.d/mirrorlist \
      || return 1
  else
    [[ -x $PACMAN_RECOVERY_CACHY_RATE ]] || { warn "cachyos-rate-mirrors is unavailable"; return 1; }
    pacman_recovery_as_root "$PACMAN_RECOVERY_CACHY_RATE" || return 1
  fi
  log "Resynchronizing databases and upgrading installed packages..."
  pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" -Syyu
}

# Public, non-interactive diagnostic. It cannot trigger sudo or mirror writes.
pacman_mirror_report() {
  printf '%s\n' 'Awtarchy package mirror diagnostic (read-only)'
  pacman_recovery_supported_runtime \
    || { printf '%s\n' 'SKIP: /usr/bin/pacman is missing or not executable'; return 0; }
  pacman_recovery_configure \
    || { printf '%s\n' 'SKIP: Pacman configuration unavailable'; return 0; }
  if [[ ! -x $PACMAN_RECOVERY_CURL ]]; then
    printf '%s\n' 'SKIP: /usr/bin/curl is not installed'
    return 0
  fi

  local pending_urls="" repo=""
  if [[ -n $PACMAN_MIRROR_REPORT_PACKAGE ]]; then
    local package_name package_repo package_file package_url remote_url="" status="" matched=0 named_urls=""
    # An explicit sync target is valid even when it isn't a pending upgrade.
    # Pacman's %n identifies an exact package, not a filename prefix.
    if ! named_urls="$("$PACMAN_RECOVERY_PACMAN" -Sp --print-format $'%n\t%r\t%f\t%l' \
      "$PACMAN_MIRROR_REPORT_PACKAGE" 2>/dev/null)"; then
      printf 'NOT FOUND IN SYNC DATABASE: %s\n' "$PACMAN_MIRROR_REPORT_PACKAGE"
      return 0
    fi
    printf 'Checking exact repository package: %s\n' "$PACMAN_MIRROR_REPORT_PACKAGE"
    while IFS=$'\t' read -r package_name package_repo package_file package_url; do
      [[ $package_name == "$PACMAN_MIRROR_REPORT_PACKAGE" ]] || continue
      pacman_mirror_known_repo "$package_repo" || continue
      matched=1
      remote_url="$(pacman_mirror_online_url "$package_repo" "$package_file" "$package_url")" || {
        printf 'NO NETWORK URL: %s (%s)\n' "$package_name" "$package_url"
        break
      }
      status="$("$PACMAN_RECOVERY_CURL" -LI --silent --connect-timeout 3 \
        --max-time 6 --output /dev/null --write-out '%{http_code}' \
        -- "${remote_url}.sig" 2>/dev/null || true)"
      printf 'Selected package: %s\n' "$package_name"
      printf 'Repository: %s\n' "$package_repo"
      printf 'Signature URL: %s.sig\n' "$remote_url"
      printf 'HTTP status: %s\n' "${status:-unavailable}"
      if [[ $status == 404 ]]; then
        printf 'DETECTED: HTTP 404 for repository %s\n' "$package_repo"
      elif [[ $status == 200 ]]; then
        printf '%s\n' 'HTTP 200: Signature available at tested URL'
      else
        printf '%s\n' 'INCONCLUSIVE: Could not confirm signature availability'
      fi
      break
    done <<<"$named_urls"
    if (( matched == 0 )); then
      printf 'NO EXACT PACKAGE URL: %s\n' "$PACMAN_MIRROR_REPORT_PACKAGE"
    fi
    printf '%s\n' 'No sudo, package upgrades, database changes, or mirrorlist edits were performed.'
    return 0
  fi

  if ! pending_urls="$(pacman_mirror_upgrade_urls)"; then
    printf '%s\n' 'SKIP: Could not read pending upgrades from local Pacman databases'
    return 0
  fi
  if [[ -z $pending_urls ]]; then
    printf '%s\n' 'NO PENDING UPGRADES: Nothing to probe using current sync databases'
    return 0
  fi
  printf 'Pending upgrade URLs: %s\n' "$(printf '%s\n' "$pending_urls" | wc -l)"
  printf '%s\n' 'Testing up to six pending package signatures:'
  if repo="$(PACMAN_MIRROR_REPORT_VERBOSE=1 pacman_mirror_find_failed_repo "" probe)"; then
    printf 'DETECTED: HTTP 404 for repository %s\n' "$repo"
  else
    printf '%s\n' 'NO CONFIRMED 404 in sample (does not guarantee all mirrors are healthy)'
  fi
  printf '%s\n' 'No sudo, package upgrades, database changes, or mirrorlist edits were performed.'
}
pacman_mirror_menu_check() {
  [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 || ( -t 0 && -t 1 && -r /dev/tty && -w /dev/tty ) ]] || return 0
  pacman_recovery_supported_runtime || return 0
  pacman_recovery_configure || return 0
  local repo=""
  repo="$(pacman_mirror_find_failed_repo "" probe)" || return 0
  pacman_mirror_repair_404 "$repo" || true
  return 0
}

# Only recover exact-version failures from the retired multilib family.
# A fresh full sync gets the first chance to resolve a stale repository.
pacman_multilib_conflict_targets() {
  local errors="$1" line="" package="" dependency="" blocker=""
  local pattern="^:: installing ([a-z0-9@._+-]+) \([^()]+\) breaks dependency '([a-z0-9@._+-]+)=[^']+' required by (lib32-[a-z0-9@._+-]+)$"
  local -a targets=()
  grep -Fq 'failed to prepare transaction (could not satisfy dependencies)' "$errors" || return 1
  while IFS= read -r line; do
    [[ $line == *'breaks dependency'* ]] || continue
    [[ $line =~ $pattern ]] || return 1
    package="${BASH_REMATCH[1]}"
    dependency="${BASH_REMATCH[2]}"
    blocker="${BASH_REMATCH[3]}"
    [[ $package == "$dependency" && $blocker == "lib32-$package" ]] || return 1
    case "$blocker" in
      lib32-audit|lib32-libcap|lib32-libpcap|lib32-expat) ;;
      *) return 1 ;;
    esac
    targets+=("$blocker")
  done <"$errors"
  (( ${#targets[@]} > 0 )) || return 1
  printf '%s\n' "${targets[@]}" | sort -u
}

pacman_multilib_removal_plan() {
  local output="" pkg="" foreign="" deps="" check=""
  local -a plan=()
  # Cascade is used for a read-only preview only. Never execute cascade removal.
  output="$("$PACMAN_RECOVERY_PACMAN" -Rc --print --print-format '%n' -- "$@")" || return 1
  [[ -n $output ]] || return 1
  mapfile -t plan <<<"$output"
  (( ${#plan[@]} <= 12 )) || return 1
  foreign="$("$PACMAN_RECOVERY_PACMAN" -Qmq)" || return 1
  deps="$("$PACMAN_RECOVERY_PACMAN" -Qdq)" || return 1
  for pkg in "${plan[@]}"; do
    # Limit cleanup to known retired 32-bit libraries; never remove a game,
    # driver, native library, or a still-repository-managed package.
    case "$pkg" in
      lib32-audit|lib32-libcap|lib32-libpcap|lib32-expat|lib32-pam|lib32-libnsl|lib32-libtirpc|lib32-libvdpau|lib32-gstreamer|lib32-gst-plugins-base-libs) ;;
      *) return 1 ;;
    esac
    grep -Fxq -- "$pkg" <<<"$foreign" && grep -Fxq -- "$pkg" <<<"$deps" || return 1
  done
  for pkg in "$@"; do
    grep -Fxq -- "$pkg" <<<"$output" || return 1
  done
  # A non-cascading preview must accept the exact same closed removal set.
  check="$("$PACMAN_RECOVERY_PACMAN" -R --print --print-format '%n' -- "${plan[@]}")" || return 1
  [[ "$(sort -u <<<"$output")" == "$(sort -u <<<"$check")" ]] || return 1
  printf '%s\n' "${plan[@]}" | sort -u
}

pacman_multilib_recover() {
  local error_file="$1" targets="" plan="" verified="" arg="" rc=0 pkg=""
  shift
  local -a args=("$@") refresh=("$@") blockers=() removal=()
  [[ ${args[0]:-} == -Syu ]] || return 1
  # Only the normal full-upgrade shape is eligible. No ignore, overwrite,
  # alternate root/config, dependency bypass, or arbitrary pacman flags.
  for arg in "${args[@]:1}"; do
    case "$arg" in
      --needed|--noconfirm) ;;
      -*) return 1 ;;
      *) [[ $arg =~ ^[a-zA-Z0-9@._+-]+$ ]] || return 1 ;;
    esac
  done
  targets="$(pacman_multilib_conflict_targets "$error_file")" || return 1
  refresh[0]=-Syyu
  log "Detected a version-locked multilib dependency. Refreshing all repository databases and retrying the full upgrade once..."
  if pacman_recovery_run_capture root "$error_file" "${refresh[@]}"; then
    return 0
  else
    rc=$?
  fi
  (( rc < 128 )) || return "$rc"
  rc=0
  targets="$(pacman_multilib_conflict_targets "$error_file")" || return 1
  mapfile -t blockers <<<"$targets"
  if ! plan="$(pacman_multilib_removal_plan "${blockers[@]}")"; then
    warn "Multilib conflict persists; a dependency-safe removal plan for obsolete foreign libraries could not be verified. No packages removed."
    return 1
  fi
  mapfile -t removal <<<"$plan"
  # Never remove an explicit installation target from the original request.
  for arg in "${args[@]:1}"; do
    if grep -Fxq -- "$arg" <<<"$plan"; then
      warn "An explicitly requested package is part of the removal plan; no packages removed."
      return 1
    fi
  done
  log "Obsolete foreign multilib dependencies blocking the full upgrade:"
  printf '  %s\n' "${removal[@]}"
  warn "These libraries may still be used by software outside pacman's dependency records."
  if [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 ]]; then
    [[ ${AWTARCHY_ASSUME_MULTILIB_REMOVAL:-no} == yes ]] || return 1
  else
    [[ -t 0 && -t 1 && -r /dev/tty && -w /dev/tty ]] || return 1
    confirm_yes_no 'Remove only these obsolete libraries and retry the full system upgrade?' 0 || return 1
  fi
  verified="$(pacman_multilib_removal_plan "${blockers[@]}")" || return 1
  [[ $verified == "$plan" ]] || { warn "Removal plan changed; no packages removed."; return 1; }
  # Normal removal rechecks hard dependencies, and preserves .pacsave files.
  if ! pacman_recovery_as_root "$PACMAN_RECOVERY_PACMAN" -R --noconfirm -- "${removal[@]}"; then
    warn "Obsolete library removal failed; stopping before another upgrade."
    return 1
  fi
  for pkg in "${removal[@]}"; do
    if "$PACMAN_RECOVERY_PACMAN" -Qq -- "$pkg" >/dev/null 2>&1; then
      warn "Expected removed library $pkg is still installed; stopping."
      return 1
    fi
  done
  log "Retrying the approved full system upgrade after obsolete library removal..."
  pacman_recovery_run_capture root "$error_file" "${args[@]}" || rc=$?
  if (( rc != 0 )); then
    warn "The retry failed after obsolete libraries were removed; the error is shown above. No further recovery attempted."
  fi
  return "$rc"
}

pacman_recovery_run_command() {
  local error_file rc=0 retry_rc=0
  local -a repos=() args=("$@")
  local mirror_repo=""

  pacman_recovery_supported_runtime || {
    as_root pacman "${args[@]}"
    return $?
  }
  pacman_recovery_configure || return 1

  error_file="$(mktemp)"
  if pacman_recovery_run_capture root "$error_file" "${args[@]}"; then
    rm -f -- "$error_file"
    return 0
  else
    rc=$?
  fi

  if (( rc >= 128 )); then
    rm -f -- "$error_file"
    return "$rc"
  fi

  # This is a distinct preparation failure, not a corrupt DB or mirror 404.
  if [[ ${args[0]:-} == -Syu ]] && pacman_multilib_conflict_targets "$error_file" >/dev/null; then
    local multilib_rc=0
    pacman_multilib_recover "$error_file" "${args[@]}" || multilib_rc=$?
    rm -f -- "$error_file"
    return "$multilib_rc"
  fi

  mapfile -t repos < <(pacman_recovery_parse_repos "$error_file" || true)
  local mirror_failure=""
  if (( ${#repos[@]} == 0 )); then
    if grep -Fq 'The requested URL returned error: 404' "$error_file"; then
      mirror_failure=404
      mirror_repo="$(pacman_mirror_find_failed_repo "$error_file" failure "${args[@]}" || true)"
    elif grep -Fq 'Operation too slow. Less than 1 bytes/sec transferred the last 10 seconds' "$error_file"; then
      mirror_failure=slow
      mirror_repo="$(pacman_mirror_find_failed_repo "$error_file" slow "${args[@]}" || true)"
    fi
  fi
  rm -f -- "$error_file"
  if (( ${#repos[@]} == 0 )); then
    if [[ -z $mirror_repo ]]; then
      [[ $mirror_failure != slow ]] ||
        warn "Pacman download stalled, but its repository could not be verified. No mirrors were changed."
      return "$rc"
    fi
    pacman_mirror_repair_404 "$mirror_repo" 0 "$mirror_failure" || return "$rc"
  elif ! pacman_recovery_repair "${repos[@]}"; then
    return "$rc"
  fi

  error_file="$(mktemp)"
  log "Retrying the original pacman command once..."
  if pacman_recovery_run_capture root "$error_file" "${args[@]}"; then
    retry_rc=0
  else
    retry_rc=$?
  fi
  rm -f -- "$error_file"
  return "$retry_rc"
}

pacman_install_with_recovery() {
  pacman_recovery_run_command "$@"
}

ensure_aur_scanner() {
  if [[ -x "$AUR_SCAN_BIN" ]] && "$AUR_SCAN_BIN" --version >/dev/null 2>&1; then
    return 0
  fi

  if [[ "$AUR_SCAN_BIN" != /usr/bin/aur-scan ]]; then
    warn "Configured aur-scan test binary is unavailable: ${AUR_SCAN_BIN}"
    return 1
  fi

  if [[ ! -x /usr/bin/yay ]] || ! /usr/bin/yay --version >/dev/null 2>&1; then
    warn "aur-scanner is missing and a usable /usr/bin/yay is unavailable for the one-time bootstrap."
    return 1
  fi

  if (( EUID != 0 )) && [[ ${AWTARCHY_TEST_MODE:-0} != 1 ]]; then
    /usr/bin/sudo -k
    if ! /usr/bin/sudo -v; then
      warn "sudo authentication failed before the aur-scanner bootstrap."
      return 1
    fi
    start_aur_sudo_keepalive
  fi

  log "Installing stable aur-scanner through yay for the one-time bootstrap..."
  if ! /usr/bin/yay -S --noconfirm --pgpfetch aur-scanner; then
    stop_aur_sudo_keepalive
    warn "Failed to bootstrap stable aur-scanner."
    return 1
  fi
  stop_aur_sudo_keepalive

  if [[ ! -x /usr/bin/aur-scan ]] || ! /usr/bin/aur-scan --version >/dev/null 2>&1; then
    warn "aur-scanner installed without a usable /usr/bin/aur-scan."
    return 1
  fi

  AUR_SCAN_BIN="/usr/bin/aur-scan"
}

install_selected_aur_packages() {
  local pkg marker="$HOME/.local/state/awtarchy/vaur-advisory.enabled"
  local -a pending=()
  if [[ -e "$marker" || -L "$marker" ]]; then
    for pkg in "$@"; do
      aur_package_satisfied "$pkg" || pending+=("$pkg")
    done
    if (( ${#pending[@]} )) &&
       ! /usr/bin/python3 "$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py" gate "${pending[@]}"; then
      warn "VAUR advisory deferred the AUR package group; remaining non-AUR actions can continue."
      FAILED_AUR+=("${pending[@]}")
      return 0
    fi
  fi

  for pkg in "$@"; do
    if aur_package_satisfied "$pkg"; then
      log "${pkg} or an equivalent installation is already present; skipping."
      continue
    fi

    if (( EUID != 0 )) && [[ ${AWTARCHY_TEST_MODE:-0} != 1 ]]; then
      /usr/bin/sudo -k
      if ! /usr/bin/sudo -v; then
        warn "sudo authentication failed before AUR package install: ${pkg}"
        FAILED_AUR+=("$pkg")
        continue
      fi
      start_aur_sudo_keepalive
    fi
    log "Installing AUR package through upstream aur-scanner: ${pkg}"
    if ! "$AUR_SCAN_BIN" install "$pkg" --noconfirm; then
      stop_aur_sudo_keepalive
      warn "AUR package failed: ${pkg}. Continuing with remaining package actions."
      FAILED_AUR+=("$pkg")
      continue
    fi
    stop_aur_sudo_keepalive

    if ! aur_package_satisfied "$pkg"; then
      warn "aur-scanner returned success but ${pkg} is still not detected. Continuing with remaining package actions."
      FAILED_AUR+=("$pkg")
      continue
    fi

    if ! record_managed_packages "$pkg"; then
      warn "${pkg} installed, but Awtarchy could not update its managed-package ledger."
    fi
  done

  return 0
}

record_managed_packages() {
  local -a add=("$@")
  local tmp pkg
  (( ${#add[@]} )) || return 0
  tmp="$(mktemp)"
  if [[ -r "$MANAGED_PACKAGES_FILE" ]]; then
    cat -- "$MANAGED_PACKAGES_FILE" >"$tmp"
  else
    : >"$tmp"
  fi
  for pkg in "${add[@]}"; do
    package_installed "$pkg" && printf '%s\n' "$pkg" >>"$tmp"
  done
  LC_ALL=C sort -u -o "$tmp" "$tmp"
  as_root install -d -m 0755 -- "$(dirname -- "$MANAGED_PACKAGES_FILE")"
  as_root install -m 0644 -- "$tmp" "$MANAGED_PACKAGES_FILE"
  rm -f -- "$tmp"
}

forget_managed_packages() {
  local -a remove=("$@")
  local tmp pkg
  (( ${#remove[@]} )) || return 0
  [[ -r "$MANAGED_PACKAGES_FILE" ]] || return 0
  tmp="$(mktemp)"
  cat -- "$MANAGED_PACKAGES_FILE" >"$tmp"
  for pkg in "${remove[@]}"; do
    sed -i "/^$(printf '%s' "$pkg" | sed 's/[][\\.^$*+?{}|()]/\\&/g')$/d" "$tmp"
  done
  LC_ALL=C sort -u -o "$tmp" "$tmp"
  as_root install -m 0644 -- "$tmp" "$MANAGED_PACKAGES_FILE"
  rm -f -- "$tmp"
}

apply_cheese_snapshot_replacement() {
  (( CHEESE_REPLACEMENT_NEEDED == 1 )) || return 0

  log "Replacing retired Cheese camera app with Snapshot..."
  if ! package_installed snapshot; then
    pacman_install_with_recovery -S --needed --noconfirm snapshot
  fi
  record_managed_packages snapshot
  as_root pacman -R --noconfirm cheese
  forget_managed_packages cheese
  CHEESE_REPLACEMENT_NEEDED=0
  log "Replaced Cheese with Snapshot."
}

apply_bibata_cursor_replacement() {
  array_contains bibata-cursor-theme-bin "${AUR_CATALOG[@]}" || return 0

  if ! aur_package_satisfied bibata-cursor-theme-bin; then
    if [[ ! -x "$AUR_SCAN_BIN" ]] || ! "$AUR_SCAN_BIN" --version >/dev/null 2>&1; then
      warn "Bibata cursor migration requires a usable aur-scan; leaving the existing cursor package untouched."
      return 0
    fi
    log "Installing Bibata cursor theme through upstream aur-scanner..."
    install_selected_aur_packages bibata-cursor-theme-bin
  fi

  if ! aur_package_satisfied bibata-cursor-theme-bin; then
    warn "Bibata cursor theme is not installed; leaving the existing cursor package untouched."
    return 0
  fi

  package_installed xcursor-comix || return 0
  local ownership_recorded=0
  managed_package xcursor-comix && ownership_recorded=1
  log "Removing retired xcursor-comix package after Bibata replacement..."

  if ! as_root pacman -R --noconfirm xcursor-comix; then
    warn "Could not remove retired xcursor-comix; leaving it installed for a later retry."
    return 0
  fi
  if package_installed xcursor-comix; then
    warn "xcursor-comix is still detected after package removal."
    return 0
  fi
  if (( ownership_recorded == 1 )); then
    if ! forget_managed_packages xcursor-comix; then
      warn "xcursor-comix was removed, but Awtarchy could not update its managed-package ledger."
      return 0
    fi
  fi
  log "Replaced retired xcursor-comix with Bibata."
}

migrate_lockscreen_retirement() {
  [[ "${AWTARCHY_LOCKSCREEN_RETIRE_CONFIRMED:-0}" == 1 ]] \
    || die "Lockscreen retirement requires an explicitly confirmed target."

  if array_contains hyprlock "${ARCH_CATALOG[@]}"; then
    die "Target runtime still requires Hyprlock; refusing package retirement."
  fi

  package_installed hyprlock || return 0
  local ownership_recorded=0
  managed_package hyprlock && ownership_recorded=1
  log "Removing retired Hyprlock package after Quickshell lockscreen cutover..."

  if ! as_root pacman -R --noconfirm hyprlock; then
    warn "Could not remove retired Hyprlock; leaving it installed for a later retry."
    return 0
  fi
  if package_installed hyprlock; then
    warn "hyprlock is still detected after package removal."
    return 0
  fi
  if (( ownership_recorded == 1 )); then
    if ! forget_managed_packages hyprlock; then
      warn "Hyprlock was removed, but Awtarchy could not update its managed-package ledger."
      return 0
    fi
  fi
  log "Removed retired Hyprlock package."
}

flatpak_scope() {
  local fs=""
  if have findmnt; then
    fs="$(findmnt -n -o FSTYPE / 2>/dev/null || true)"
  fi
  if [[ $fs == btrfs ]]; then printf '%s\n' system; else printf '%s\n' user; fi
}

install_flatpak_apps() {
  local scope="$1"
  shift
  local -a apps=("$@") cmd=()
  (( ${#apps[@]} )) || return 0

  if [[ $scope == user ]]; then
    cmd=(flatpak --user)
  else
    cmd=(as_root flatpak --system)
  fi

  if ! "${cmd[@]}" remotes --columns=name 2>/dev/null | grep -Fxq flathub; then
    "${cmd[@]}" remote-add --if-not-exists flathub https://flathub.org/repo/flathub.flatpakrepo
  fi
  "${cmd[@]}" install -y flathub "${apps[@]}"
}

package_reconciliation_needs_action() {
  (( CHEESE_REPLACEMENT_NEEDED == 1 )) && return 0
  (( ${#MISSING_REQUIRED[@]} > 0 )) && return 0
  (( ${#MISSING_ARCH[@]} > 0 )) && return 0
  (( ${#MISSING_REQUIRED_AUR[@]} > 0 )) && return 0
  (( ${#MISSING_AUR[@]} > 0 )) && return 0
  (( ${#MISSING_FLATPAK_IDS[@]} > 0 )) && return 0
  (( ${#RETIRED_MANAGED[@]} > 0 )) && return 0
  return 1
}

# Install or migrate the optional Umbriel compositor and its matching portal
# together. Never remove the legacy packages in a separate transaction.
# Only the approved updater can request the single-current-session migration.
# Direct install/removal and unrelated or multiple sessions remain guarded.
umbriel_migration_session_guard() {
  local desktop="${XDG_CURRENT_DESKTOP:-}" expected="${AWTARCHY_UMBRIEL_MIGRATION_PID:-}"
  local pids="" rc=0 owner="" running_inode="" installed_inode=""
  have pgrep || die "Cannot check whether Umbriel is running."
  pids="$(pgrep -x umbriel)" || rc=$?
  if (( rc == 1 )) && [[ -z "$expected" && ":${desktop,,}:" != *:umbriel:* ]]; then
    return 0
  fi
  if (( rc == 0 )) && [[ "$expected" =~ ^[1-9][0-9]*$ && "$pids" == "$expected" &&
        "${desktop,,}" == umbriel && -n ${WAYLAND_DISPLAY:-} ]] && (( EUID != 0 )); then
    owner="$(stat -c %u -- "/proc/$expected")" ||
      die "Cannot verify the running Umbriel owner."
    running_inode="$(stat -Lc '%d:%i' -- "/proc/$expected/exe")" ||
      die "Cannot verify the running Umbriel executable."
    installed_inode="$(stat -Lc '%d:%i' -- /usr/bin/umbriel)" ||
      die "Cannot verify the installed Umbriel executable."
    if [[ "$owner" == "$EUID" && "$running_inode" =~ ^[0-9]+:[0-9]+$ &&
          "$running_inode" == "$installed_inode" ]]; then
      return 0
    fi
  fi
  die "Cannot safely migrate Umbriel while another or unverified session is running. Close all Umbriel sessions and retry from a local TTY or another compositor."
}

install_umbriel_stable() {
  local upgrade_rc=0 inventory
  # Do not mistake an AUR package providing the stable name for that package.
  inventory="$(pacman -Qq)" || die "Cannot read installed package names."
  if grep -Fxq umbriel <<<"$inventory" && grep -Fxq xdg-desktop-portal-umbriel <<<"$inventory" &&
     ! grep -Fxq umbriel-git <<<"$inventory" && ! grep -Fxq xdg-desktop-portal-umbriel-git <<<"$inventory"; then
    log "Umbriel stable packages already installed."
    return 0
  fi
  [[ -r /dev/tty && -w /dev/tty && -t 0 && -t 1 ]] ||
    die "Umbriel package installation or migration requires an interactive terminal."
  umbriel_migration_session_guard
  recover_package_disk_headroom
  confirm_nvidia_system_upgrade || return 1
  log "Installing official Umbriel and portal together with a full system upgrade..."
  log "The two Umbriel Git replacements are automatic. Review the full system transaction before confirming."
  if ! pacman_install_with_recovery -Syu --needed extra/umbriel extra/xdg-desktop-portal-umbriel; then
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    die "Umbriel stable package transaction failed or was canceled."
  fi
  offer_nvidia_post_upgrade_choice || upgrade_rc=$?
  (( upgrade_rc == 0 )) || return "$upgrade_rc"
  inventory="$(pacman -Qq)" || die "Cannot verify installed package names after Umbriel replacement."
  if ! grep -Fxq umbriel <<<"$inventory" || ! grep -Fxq xdg-desktop-portal-umbriel <<<"$inventory" ||
     grep -Fxq umbriel-git <<<"$inventory" || grep -Fxq xdg-desktop-portal-umbriel-git <<<"$inventory"; then
    die "Umbriel stable package replacement could not be verified."
  fi
  log "Verified stable Umbriel and portal package names. Start a fresh session."
}

# Kernel management uses normal package hooks and the existing package recovery
# path. The user retains control of firmware and boot-manager changes.
kernel_distro() {
  local id
  id="$(sed -n 's/^ID=//p' /etc/os-release | head -n 1)"
  id="${id//\"/}"
  case "$id" in arch|cachyos) printf '%s\n' "$id" ;; *) return 1 ;; esac
}

kernel_target_allowed() {
  case "$1:$2" in
    arch:linux|arch:linux-lts|arch:linux-cachyos|arch:linux-cachyos-eac|cachyos:linux-cachyos|cachyos:linux-cachyos-eac) return 0 ;;
    *) return 1 ;;
  esac
}

kernel_repo_target() {
  local pkg="$1" info repo
  case "$pkg" in
    linux|linux-headers|linux-lts|linux-lts-headers)
      LC_ALL=C pacman -Si "core/$pkg" >/dev/null 2>&1 || return 1
      printf '%s\n' "core/$pkg"
      return ;;
    linux-cachyos*|cachyos-settings|nvidia|nvidia-lts|nvidia-open|nvidia-open-lts|nvidia-lts-open) ;;
    *) return 1 ;;
  esac
  info="$(LC_ALL=C pacman -Si "$pkg" 2>/dev/null)" || return 1
  repo="$(awk -F: '/^Repository[[:space:]]*:/ {gsub(/^[[:space:]]+|[[:space:]]+$/, "", $2); print $2; exit}' <<<"$info")"
  case "$repo" in
    cachyos|cachyos-v3|cachyos-v4|cachyos-znver4|cachyos-core-v3|cachyos-core-v4|cachyos-core-znver4|cachyos-extra-v3|cachyos-extra-v4|cachyos-extra-znver4) ;;
    core|extra) [[ "$pkg" == nvidia* ]] || return 1 ;;
    *) return 1 ;;
  esac
  printf '%s/%s\n' "$repo" "$pkg"
}

kernel_boot_mounts_ready() {
  local mount expected actual free
  have findmnt || { warn "findmnt is required to verify boot mounts."; return 1; }
  [[ -d /boot ]] || { warn "No /boot directory found."; return 1; }
  for mount in /boot /boot/efi /efi; do
    expected="$(findmnt --fstab --evaluate -rn -o SOURCE --mountpoint "$mount" 2>/dev/null || true)"
    if [[ -n "$expected" ]]; then
      actual="$(findmnt -rn -o SOURCE --mountpoint "$mount" 2>/dev/null || true)"
      if [[ -z "$actual" || "$actual" != "$expected" ]]; then
        warn "Mount $mount from its configured fstab device before continuing."
        return 1
      fi
    fi
    if [[ -d "$mount" ]] && findmnt -rn --mountpoint "$mount" >/dev/null 2>&1; then
      free="$(df -Pk "$mount" | awk 'NR == 2 {print $4}')"
      [[ "$free" =~ ^[0-9]+$ ]] && (( free >= 262144 )) ||
        { warn "$mount has less than 256 MiB verified free space. Free space without removing working boot files."; return 1; }
    fi
  done
  return 0
}

# Identify the current boot loader using runtime evidence, not package presence.
# EFI BootCurrent is weaker than LoaderInfo: its executable can chainload.
kernel_bootloader_product() {
  awk '
    /^Current Boot Loader:/ { current=1; next }
    /^[^[:space:]]/ { current=0 }
    current && /^[[:space:]]*Product:/ {
      sub(/^[[:space:]]*Product:[[:space:]]*/, "")
      print; exit
    }'
}

kernel_bootloader_kind() {
  case "${1,,}" in
    limine|limine\ *) printf '%s\n' limine ;;
    systemd-boot|systemd-boot\ *) printf '%s\n' systemd-boot ;;
    grub|grub\ *|grub2|grub2\ *) printf '%s\n' grub ;;
    refind|refind\ *) printf '%s\n' refind ;;
    *) return 1 ;;
  esac
}

kernel_bootloader_firmware_path() {
  awk '
    /^BootCurrent: [0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]$/ {
      current=toupper($2); next
    }
    current != "" && toupper(substr($0,1,8)) == "BOOT" current &&
      substr($0,9,1) ~ /[ *]/ {
      line=tolower($0)
      if (match(line, /file\([^)]*\)/))
        print substr(line,RSTART+5,RLENGTH-6)
      else if (match(line, /\/\\efi\\[^[:space:]]+\.efi/))
        print substr(line,RSTART+1,RLENGTH-1)
      exit
    }'
}

kernel_bootloader_probe() {
  local status product kind path
  if have bootctl; then
    status="$(LC_ALL=C timeout 5 bootctl --no-pager status 2>/dev/null || true)"
    product="$(kernel_bootloader_product <<<"$status")"
    if kind="$(kernel_bootloader_kind "$product")"; then
      printf '%s:interface\n' "$kind"; return 0
    fi
    # An explicit different product (including a direct UKI) is not evidence
    # for any of the four loaders even if they are installed.
    if [[ -n "$product" && "$product" != n/a ]]; then
      printf 'unknown:unverified\n'; return 0
    fi
  fi
  if have efibootmgr; then
    status="$(LC_ALL=C timeout 5 efibootmgr -v 2>/dev/null || true)"
    path="$(kernel_bootloader_firmware_path <<<"$status")"
    path="${path//\\/\/}"
    case "${path##*/}" in
      limine.efi|liminex64.efi|limineaa64.efi|limine_x64.efi|limine_aa64.efi) kind=limine ;;
      systemd-bootx64.efi|systemd-bootaa64.efi) kind=systemd-boot ;;
      grubx64.efi|grubaa64.efi|grub.efi) kind=grub ;;
      refind_x64.efi|refind_aa64.efi|refind.efi) kind=refind ;;
      *) kind="" ;;
    esac
    if [[ -n "$kind" ]]; then
      printf '%s:firmware\n' "$kind"; return 0
    fi
  fi
  printf 'unknown:unverified\n'
}

# Look only at kernel/EFI path directives, not titles, comments, initramfs
# names or command lines. A matching reference is evidence, not boot proof.
kernel_boot_reference_matches() {
  local target="$1" release="${2:-}" path base
  while IFS= read -r path; do
    path="${path%%#*}"
    base="${path##*/}"
    case "$base" in
      "vmlinuz-$target"|"$target.efi"|"$target-uki.efi") return 0 ;;
    esac
    [[ "$path" == */"$target"/vmlinuz ]] && return 0
    if [[ -n "$release" ]]; then
      case "$base" in
        "vmlinuz-$release"|"$release.efi"|*-"$release".efi) return 0 ;;
      esac
      [[ "$path" == */"$release"/linux || "$path" == */"$release"/vmlinuz ]] && return 0
    fi
  done
  return 1
}

kernel_boot_reference_paths() {
  case "$1" in
    limine)
      awk 'tolower($1) ~ /^(kernel_path|path):$/ {print $2}' ;;
    grub)
      awk '$1 ~ /^(linux|linuxefi|linux16)$/ {print $2}' ;;
    systemd-boot)
      awk '$1 ~ /^(linux:|uki:|efi:)$/ && $0 !~ /\(No such file or directory\)/ {print $2}' ;;
    *) return 1 ;;
  esac
}

kernel_boot_release() {
  local target="$1" file
  for file in /usr/lib/modules/*/pkgbase; do
    [[ -r "$file" && "$(<"$file")" == "$target" ]] || continue
    [[ -s "${file%/pkgbase}/vmlinuz" ]] || continue
    printf '%s\n' "${file%/pkgbase}"
  done
}

kernel_boot_reference_report() {
  local kind="$1" target="$2" root file entries release directory
  local -a candidates=()
  # Versioned kernel-install paths are accepted only when the installed
  # package maps to one module release. Multiple versions are ambiguous.
  entries="$(kernel_boot_release "$target")"
  if [[ -n "$entries" && "$entries" != *$'\n'* ]]; then
    directory="${entries%/}"
    release="${directory##*/}"
  else
    release=""
  fi
  case "$kind" in
    limine)
      for root in /boot /efi /boot/efi; do
        candidates+=("$root/limine.conf" "$root/limine/limine.conf" "$root/EFI/BOOT/limine.conf" "$root/EFI/limine/limine.conf")
      done ;;
    grub)
      candidates+=(/boot/grub/grub.cfg /boot/grub2/grub.cfg) ;;
    systemd-boot)
      if have bootctl; then
        entries="$(LC_ALL=C timeout 5 bootctl --no-pager list 2>/dev/null || true)"
        if kernel_boot_reference_matches "$target" "$release" < <(kernel_boot_reference_paths "$kind" <<<"$entries"); then
          log "Matching $target kernel/EFI path reported by bootctl list."
          return 0
        fi
      fi
      return 1 ;;
    *) return 1 ;;
  esac
  for file in "${candidates[@]}"; do
    [[ -f "$file" && -r "$file" && ! -L "$file" ]] || continue
    if kernel_boot_reference_matches "$target" "$release" < <(kernel_boot_reference_paths "$kind" <"$file"); then
      log "Matching $target kernel/EFI reference in $file (candidate configuration)."
      return 0
    fi
  done
  return 1
}

kernel_boot_grub_hook_present() {
  local file override
  for file in /usr/share/libalpm/hooks/*.hook /etc/pacman.d/hooks/*.hook; do
    [[ -f "$file" && -r "$file" ]] || continue
    override="/etc/pacman.d/hooks/${file##*/}"
    if [[ "$file" == /usr/share/libalpm/hooks/* && ( -e "$override" || -L "$override" ) ]]; then
      continue
    fi
    grep -Eq '^[[:space:]]*Exec[[:space:]]*=[[:space:]]*([^[:space:]]*/)?grub-mkconfig([[:space:]]|$)' "$file" && return 0
  done
  return 1
}

kernel_boot_report() {
  local phase="$1" target="$2" inventory="$3" probe kind evidence
  probe="$(kernel_bootloader_probe)"
  kind="${probe%%:*}"
  evidence="${probe#*:}"
  printf '\nBootloader guidance (%s):\n' "$phase"
  case "$evidence" in
    interface) printf '  Current bootloader reports: %s\n' "$kind" ;;
    firmware) printf '  Current EFI entry points to: %s (chainloading may differ).\n' "$kind" ;;
    *) printf '  Active bootloader could not be identified. Installed packages alone do not prove which one boots.\n' ;;
  esac
  if [[ "$target" == linux-cachyos-eac ]]; then
    printf '  The official EAC setup owns the separate signed entry. Do not regenerate it using normal kernel-entry tools.\n'
    printf '  Follow https://wiki.cachyos.org/configuration/easy_anti_cheat/ and verify the ordinary fallback entry.\n'
    return 0
  fi
  case "$kind" in
    limine)
      if grep -Fxq limine-mkinitcpio-hook <<<"$inventory" && have limine-entry-tool; then
        printf '  Limine hook package and entry tool detected; existing hooks should generate entries. No extra regeneration by Awtarchy.\n'
      else
        printf '  Limine automatic mkinitcpio integration not confirmed. Check the installed boot configuration and entry-tool setup.\n'
      fi
      printf '  If the native hook failed, inspect its output and use the configured Limine regeneration procedure; CachyOS documents sudo limine-mkinitcpio.\n'
      printf '  Guide: https://wiki.cachyos.org/configuration/boot_manager_configuration/#limine\n' ;;
    systemd-boot)
      if grep -Fxq systemd-boot-manager <<<"$inventory" && have sdboot-manage; then
        printf '  CachyOS systemd-boot-manager detected; use its existing hooks. If an entry is missing, review its configuration before sudo sdboot-manage gen.\n'
      elif have kernel-install; then
        printf '  kernel-install is available; this alone does not establish automatic deployment. Check kernel-install inspect and your configured BLS/UKI hooks.\n'
      else
        printf '  Automatic entry management not confirmed; a manual loader entry or UKI deployment may be required.\n'
      fi
      printf '  Inspect entries with bootctl list. Guide: https://wiki.archlinux.org/title/Systemd-boot\n' ;;
    grub)
      if kernel_boot_grub_hook_present; then
        printf '  A GRUB regeneration hook was found; check transaction output and the actual generated grub.cfg.\n'
      else
        printf '  No direct grub-mkconfig hook found in standard hook directories. Manual regeneration may be needed.\n'
      fi
      printf '  If missing, verify the active grub.cfg path and use grub-mkconfig -o with that exact path (commonly /boot/grub/grub.cfg).\n'
      printf '  Guide: https://wiki.archlinux.org/title/GRUB\n' ;;
    refind)
      printf '  rEFInd can discover kernels and UKIs automatically; custom scan rules can prevent this. Check filesystem drivers, initramfs and refind_linux.conf or manual stanzas.\n'
      printf '  Guide: https://wiki.archlinux.org/title/REFInd\n' ;;
    *)
      # A package can be left behind after switching boot managers. Treat
      # these as clues only, including on legacy BIOS and generic EFI paths.
      if grep -Fxq limine-mkinitcpio-hook <<<"$inventory"; then
        printf '  Installed clue: Limine hook package. If Limine is your actual loader, review its normal hook output.\n'
      fi
      if grep -Fxq systemd-boot-manager <<<"$inventory"; then
        printf '  Installed clue: CachyOS systemd-boot-manager. If active, inspect its configured entry generation.\n'
      fi
      if grep -Fxq grub <<<"$inventory"; then
        printf '  Installed clue: GRUB. Confirm the actual boot configuration before regenerating anything.\n'
      fi
      if grep -Fxq refind <<<"$inventory"; then
        printf '  Installed clue: rEFInd. Confirm its actual scan configuration.\n'
      fi
      printf '  Identify your active boot manager before rebooting. Standard guides:\n'
      printf '  https://wiki.cachyos.org/configuration/boot_manager_configuration/\n'
      printf '  https://wiki.archlinux.org/title/Arch_boot_process\n' ;;
  esac
  if [[ "$phase" == after && "$target" != linux-cachyos-eac ]]; then
    if [[ "$kind" == refind ]]; then
      printf '  rEFInd discovery takes place at boot; static entry files are not required. Verify the actual kernel/initramfs or UKI and scan rules manually.\n'
    elif kernel_boot_reference_report "$kind" "$target"; then
      printf '  A matching reference was found; regenerate only if the actual entry or referenced files fail verification.\n'
    else
      printf '  No matching boot entry reference was verified. This may be a custom/UKI layout, restricted read access or a missing entry. Verify manually before rebooting.\n'
    fi
  fi
  printf '  Verify the actual new and fallback entries, image/initramfs paths and Secure Boot signatures. Awtarchy does not rewrite bootloaders or firmware settings here.\n'
}

kernel_status() {
  local distro base inventory
  distro="$(kernel_distro)" || { warn "Unsupported distribution."; return 1; }
  printf 'Distribution: %s\nRunning kernel: %s\nInstalled kernel packages:\n' "$distro" "$(uname -r)"
  while IFS= read -r base; do
    [[ -n "$base" ]] || continue
    pacman -Q "$base" 2>/dev/null || printf '%s (package not verified)\n' "$base"
  done < <(current_kernel_package_names | sort -u)
  inventory="$(pacman -Qq 2>/dev/null || true)"
  kernel_boot_report status '' "$inventory"
  printf '\nKeep a known-good kernel and boot entry. Verify your boot menu before restarting.\n'
  if package_installed linux-cachyos-eac; then
    printf 'EAC kernel installed; this alone does not establish EAC readiness.\n'
    printf 'After booting through the signed EAC entry, run: sudo eac-status\n'
  fi
}

kernel_normal_module_plan() {
  local target="$1" inventory="$2" pkg open=0 closed=0 dkms_driver=0 legacy=0
  while IFS= read -r pkg; do
    case "$pkg" in
      linux-cachyos-eac-*) ;;
      nvidia-open-dkms|nvidia-dkms|nvidia-[0-9]*xx-dkms) dkms_driver=1 ;;
      nvidia-open|nvidia-open-lts|nvidia-lts-open|linux-cachyos*-nvidia-open) open=1 ;;
      nvidia|nvidia-lts|linux-cachyos*-nvidia) closed=1 ;;
      linux-cachyos*-nvidia-*|nvidia-[0-9]*xx) legacy=1 ;;
      linux-cachyos*-zfs|linux-cachyos*-r8125|linux-cachyos*-broadcom-wl|zfs-linux|zfs-linux-lts|broadcom-wl)
        warn "Kernel-specific module $pkg is installed. Review a compatible module for $target before continuing."
        return 1 ;;
    esac
  done <<<"$inventory"
  if (( legacy || (open && closed) || (dkms_driver && (open || closed)) )); then
    warn "NVIDIA module family is mixed or unsupported; resolve the driver plan before adding a kernel."
    return 1
  fi
  if (( dkms_driver )); then
    return 0
  elif (( open )); then
    case "$target" in
      linux) printf '%s\n' nvidia-open ;;
      linux-lts) if pacman -Si nvidia-open-lts >/dev/null 2>&1; then printf '%s\n' nvidia-open-lts; else printf '%s\n' nvidia-lts-open; fi ;;
      linux-cachyos) printf '%s\n' linux-cachyos-nvidia-open ;;
    esac
  elif (( closed )); then
    case "$target" in
      linux) printf '%s\n' nvidia ;;
      linux-lts) printf '%s\n' nvidia-lts ;;
      linux-cachyos) printf '%s\n' linux-cachyos-nvidia ;;
    esac
  elif grep -Eq '^nvidia(-[0-9]+xx)?-utils$' <<<"$inventory"; then
    warn "NVIDIA userspace is installed but a compatible ordinary-kernel module provider could not be identified."
    return 1
  fi
  return 0
}

kernel_verify_normal() {
  local target="$1" inventory="$2" file release found=0 version headers
  version="$(package_version "$target")"
  headers="$(package_version "$target-headers")"
  [[ -n "$version" && "$headers" == "$version" ]] ||
    { warn "Kernel and headers are missing or do not match; do not reboot yet."; return 1; }
  for file in /usr/lib/modules/*/pkgbase; do
    [[ -r "$file" && "$(<"$file")" == "$target" ]] || continue
    release="${file%/pkgbase}"
    release="${release##*/}"
    [[ -s "${file%/pkgbase}/vmlinuz" ]] || continue
    found=1
    if grep -Eq '^nvidia(-[0-9]+xx)?-utils$' <<<"$inventory"; then
      have modinfo && modinfo -k "$release" nvidia >/dev/null 2>&1 ||
        { warn "NVIDIA module missing for $release. Do not boot this kernel until corrected."; return 1; }
    fi
  done
  (( found )) || { warn "No verified installed kernel image for $target. Do not reboot yet."; return 1; }
}

kernel_normal_install() {
  local target="$1" inventory="$2" pkg resolved module_plan rc=0
  local -a targets=()
  printf '\nBefore installation:\n'
  printf '  Keep recovery media, a known-good boot entry and disk recovery credentials available.\n'
  printf '  Mount all configured boot partitions. Check custom storage/network/DKMS module support.\n'
  printf '  This is a full system upgrade. Review package conflicts and replacements; keep your existing kernels.\n'
  printf '  Package hooks may regenerate or reorder boot entries.\n'
  printf '\nAfter installation (manual verification required):\n'
  printf '  Check package hook/initramfs output. Bootloader-specific guidance follows.\n'
  printf '  Secure Boot: verify that the new kernel/UKI is signed by your existing trusted key.\n'
  printf '  Reboot manually into the new entry, then verify uname -r and graphics/storage/network devices.\n'
  kernel_boot_report before "$target" "$inventory"
  module_plan="$(kernel_normal_module_plan "$target" "$inventory")" || return 1
  for pkg in "$target" "$target-headers"; do
    resolved="$(kernel_repo_target "$pkg")" || {
      warn "$pkg is not available in the expected enabled repository."
      if [[ "$target" == linux-cachyos ]]; then
        log "On Arch, configure the official CachyOS repositories first:"
        log "https://wiki.cachyos.org/features/optimized_repos/"
        log "Adding these repositories may replace other Arch packages. Awtarchy will not change repositories or trust keys automatically."
      fi
      return 1
    }
    targets+=("$resolved")
  done
  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    resolved="$(kernel_repo_target "$pkg")" || { warn "Matching module package $pkg is unavailable; no installation attempted."; return 1; }
    targets+=("$resolved")
  done <<<"$module_plan"
  printf '\nPackages:\n'; printf '  %s\n' "${targets[@]}"
  kernel_boot_mounts_ready || return 1
  confirm_yes_no "Install $target with a full system upgrade?" 0 || { log "Kernel installation canceled."; return 0; }
  recover_package_disk_headroom
  confirm_nvidia_system_upgrade || return 1
  if ! pacman_install_with_recovery -Syu --needed "${targets[@]}"; then
    if [[ -n "$NVIDIA_ROLLBACK_PENDING" ]]; then finalize_nvidia_rollback_snapshot || true; fi
    warn "Kernel transaction failed or was canceled. Inspect pacman output and boot entries before rebooting."
    return 1
  fi
  offer_nvidia_post_upgrade_choice || rc=$?
  (( rc == 0 )) || return "$rc"
  kernel_verify_normal "$target" "$inventory" || return 1
  log "Kernel package, matching headers and applicable NVIDIA module verified."
  inventory="$(pacman -Qq 2>/dev/null || true)"
  kernel_boot_report after "$target" "$inventory"
  log "Other module, boot-entry and Secure Boot checks remain; no reboot was performed."
}

# Read the one-byte EFI state after the four-byte efivarfs attributes.
# An inaccessible or unexpected value is unknown, not a firmware diagnosis.
kernel_eac_efi_flag() {
  local root="$1" name="$2" value
  value="$(od -An -tu1 -j4 -N1 "$root/firmware/efi/efivars/$name-8be4df61-93ca-11d2-aa0d-00e098032b8c" 2>/dev/null | tr -d '[:space:]' || true)"
  case "$value" in 0) printf 'Disabled\n' ;; 1) printf 'Enabled\n' ;; *) printf 'Unknown\n' ;; esac
}

# CPU vendor and board manufacturer are separate evidence. Do not infer
# firmware menu layout or CPU vendor from a motherboard brand alone.
kernel_eac_cpu_vendor() {
  awk -F: '$1 ~ /^[[:space:]]*vendor_id[[:space:]]*$/ {
    gsub(/[[:space:]]/, "", $2)
    if ($2 == "AuthenticAMD") print "amd"
    else if ($2 == "GenuineIntel") print "intel"
    else print "unknown"
    exit
  }' "$1" 2>/dev/null
}

kernel_eac_tpm_guidance() {
  local vendor="$1" board="$2"
  case "$vendor" in
    amd)
      if [[ "${board,,}" == *gigabyte* || "${board,,}" == *aorus* ]]; then
        printf '%s' 'TPM: Enable ASP fTPM (or AMD CPU fTPM) under Trusted Platform Module.'
      else
        printf '%s' 'TPM: Enable AMD fTPM, AMD CPU fTPM or ASP fTPM.'
      fi ;;
    intel) printf '%s' 'TPM: Enable Intel Platform Trust Technology (PTT).' ;;
    *) printf '%s' 'TPM: Enable AMD fTPM or Intel PTT, as appropriate.' ;;
  esac
  printf '\n'
}

kernel_eac_iommu_guidance() {
  case "$1" in
    amd) printf '%s\n' 'IOMMU: Enable IOMMU / AMD-Vi.' ;;
    intel) printf '%s\n' 'IOMMU: Enable Intel VT-d (not just VT-x).' ;;
    *) printf '%s\n' 'IOMMU: Enable AMD-Vi / Intel VT-d.' ;;
  esac
}

kernel_eac_platform_ready() {
  # Optional roots are only for isolated regression fixtures. Production
  # calls use the real kernel interfaces, never environment overrides.
  local root="${1:-/sys}" cmdline="${2:-/proc/cmdline}" cpuinfo="${3:-/proc/cpuinfo}"
  local model tpm probe kind evidence secure setup vendor board
  local -a actions=() firmware=()
  local tpm_missing=0 step=0 action
  vendor="$(kernel_eac_cpu_vendor "$cpuinfo" || true)"
  board="$(cat "$root/class/dmi/id/board_vendor" 2>/dev/null || true)"
  case "$vendor" in amd|intel) ;; *) vendor=unknown ;; esac
  printf '\nCachyOS EACv2 - system check\n'
  if [[ -d "$root/firmware/efi" ]]; then
    printf '  UEFI          Detected\n'
    if [[ ! -d "$root/firmware/efi/efivars" ]]; then
      actions+=("EFI variables unavailable. Boot with accessible EFI variables.")
    fi
  else
    printf '  UEFI          Not detected\n'
    actions+=("Boot the installed system in UEFI mode.")
  fi
  model="$(cat "$root/class/dmi/id/product_name" 2>/dev/null || true)"
  case "${model,,}" in *steam*deck*|jupiter|galileo)
    actions+=("Steam Deck is unsupported. Do not enroll Secure Boot keys.")
    ;;
  esac
  tpm="$(cat "$root/class/tpm/tpm0/tpm_version_major" 2>/dev/null || true)"
  if [[ "$tpm" == 2 ]]; then
    printf '  TPM 2.0       Detected\n'
  else
    printf '  TPM 2.0       Not detected\n'
    tpm_missing=1
    firmware+=("$(kernel_eac_tpm_guidance "$vendor" "$board")")
    firmware+=("Trusted Computing: Enable Security Device Support, if available.")
  fi
  # Match the upstream firmware-table check, rather than relying on
  # populated IOMMU groups on a normal kernel (Intel may default to off).
  if [[ -d "$root/firmware/acpi/tables" && ( ! -r "$root/firmware/acpi/tables" || ! -x "$root/firmware/acpi/tables" ) ]]; then
    printf '  IOMMU         Official setup will verify (restricted access)\n'
  elif compgen -G "$root/firmware/acpi/tables/DMAR*" >/dev/null ||
       compgen -G "$root/firmware/acpi/tables/IVRS*" >/dev/null; then
    printf '  IOMMU         Firmware table detected\n'
  else
    printf '  IOMMU         Firmware table not detected\n'
    firmware+=("$(kernel_eac_iommu_guidance "$vendor")")
  fi
  if [[ -r "$cmdline" ]] && grep -q '\.snapshots' "$cmdline"; then
    actions+=("Boot your normal system, not a filesystem snapshot.")
  fi
  probe="$(kernel_bootloader_probe)"
  kind="${probe%%:*}"
  evidence="${probe#*:}"
  case "$evidence" in
    interface) printf '  Bootloader    %s\n' "$kind" ;;
    firmware) printf '  Bootloader    %s (EFI entry)\n' "$kind" ;;
    *) printf '  Bootloader    Official setup will verify\n' ;;
  esac
  if [[ -d "$root/firmware/efi" ]]; then
    secure="$(kernel_eac_efi_flag "$root" SecureBoot)"
    setup="$(kernel_eac_efi_flag "$root" SetupMode)"
    printf '  Secure Boot   %s\n  Setup Mode    %s\n' "$secure" "$setup"
  fi
  if (( ${#actions[@]} )); then
    printf '\nAction required:\n'
    printf '  - %s\n' "${actions[@]}"
  fi
  if (( ${#firmware[@]} )); then
    printf '\nFirmware changes required:\n'
    firmware+=("Save firmware settings and reboot.")
    for action in "${firmware[@]}"; do
      printf '  %d. %s\n' "$((++step))" "$action"
    done
    printf '\nFirmware menu names vary. If already enabled, consult the guide.\n'
    if (( tpm_missing )); then
      printf 'Use dTPM only with a physical TPM module.\n'
      printf 'Do not clear or switch an existing TPM without checking recovery keys.\n'
    fi
    printf 'Guide: https://wiki.cachyos.org/configuration/easy_anti_cheat/#setup-with-eac-setup\n'
  fi
  if (( ${#actions[@]} || ${#firmware[@]} )); then
    printf '\nNo installation attempted. Return after resolving the checks above.\n'
    return 1
  fi
  printf '\nNo blockers detected. The official setup verifies remaining requirements.\n'
}

kernel_eac_mark_pending() {
  local dir="$STATE_DIR" marker="$STATE_DIR/eac-setup-pending" pending
  [[ $EUID -ne 0 && "$dir" == /* && ! -L "$dir" ]] || return 1
  mkdir -p -- "$dir" || return 1
  [[ -d "$dir" && -O "$dir" && ! -L "$dir" ]] || return 1
  if [[ -e "$marker" || -L "$marker" ]]; then
    [[ -f "$marker" && -O "$marker" && ! -L "$marker" &&
       "$(stat -c '%h' -- "$marker" 2>/dev/null)" == 1 &&
       "$(stat -c '%s' -- "$marker" 2>/dev/null)" == 11 &&
       "$(cat -- "$marker")" == pending-v1 ]] || return 1
  fi
  pending="$(umask 077; mktemp "$dir/.eac-setup-pending.XXXXXXXX")" || return 1
  if ! printf '%s\n' pending-v1 >"$pending" || ! mv -Tf -- "$pending" "$marker"; then
    rm -f -- "$pending"
    return 1
  fi
}

kernel_eac_install() {
  local distro="$1" inventory="$2" settings version rc=0 probe
  kernel_eac_platform_ready || return 1
  if ! grep -Eq '^(linux|linux-lts|linux-zen|linux-hardened|linux-cachyos|linux-cachyos-lts|linux-cachyos-bore|linux-cachyos-rc)$' <<<"$inventory"; then
    warn "No supported ordinary fallback kernel detected. Install and verify a normal kernel first."
    return 1
  fi
  kernel_repo_target linux-cachyos-eac >/dev/null || { warn "Official EAC kernel unavailable. Configure official CachyOS repositories and refresh the full system: https://wiki.cachyos.org/features/optimized_repos/"; return 1; }
  settings="$(kernel_repo_target cachyos-settings)" || { warn "Official cachyos-settings unavailable: https://wiki.cachyos.org/features/optimized_repos/"; return 1; }
  if package_installed linux-cachyos-eac-headers; then
    warn "EAC headers are installed. Follow upstream guidance to resolve this manually; no packages were removed."
    return 1
  fi
  kernel_boot_mounts_ready || return 1
  printf '\nBefore setup:\n'
  printf '  - Keep a working fallback kernel and recovery media.\n'
  printf '  - If using disk encryption, have your recovery key or passphrase.\n'
  printf '  - Unsigned DKMS modules cannot load in the EAC session.\n'
  probe="$(kernel_bootloader_probe)"
  if [[ "${probe%%:*}" == grub ]]; then
    printf 'GRUB support is experimental; encrypted GRUB /boot is unsupported.\n'
  fi
  if [[ "$distro" == arch ]]; then
    printf 'Arch: upstream targets CachyOS; cachyos-settings may change distro settings.\n'
  fi
  printf 'Guide: https://wiki.cachyos.org/configuration/easy_anti_cheat/#setup-with-eac-setup\n'
  confirm_yes_no "Prepare EACv2 setup (full system upgrade)?" 0 ||
    { log "EAC preparation canceled."; return 0; }
  recover_package_disk_headroom
  confirm_nvidia_system_upgrade || return 1
  if ! pacman_install_with_recovery -Syu --needed "$settings"; then
    if [[ -n "$NVIDIA_ROLLBACK_PENDING" ]]; then finalize_nvidia_rollback_snapshot || true; fi
    warn "Could not prepare the official EAC setup tool. No setup command was run."
    return 1
  fi
  offer_nvidia_post_upgrade_choice || rc=$?
  (( rc == 0 )) || return "$rc"
  version="$(package_version cachyos-settings)"
  [[ -n "$version" ]] && have vercmp && (( $(vercmp "$version" 1.4.5) >= 0 )) ||
    { warn "cachyos-settings >= 1.4.5 is required for current setup support."; return 1; }
  root_owned_nonwritable_path /usr/bin/eac-setup &&
    [[ -x /usr/bin/eac-setup && "$(pacman -Qoq /usr/bin/eac-setup)" == cachyos-settings ]] ||
    { warn "Could not verify the packaged EAC setup executable."; return 1; }
  printf '\nOfficial setup: signed kernel, boot entries and Secure Boot keys.\n'
  printf 'Follow its firmware and key-enrollment prompts; do not bypass them.\n'
  confirm_yes_no "Run the official interactive EAC setup now?" 0 ||
    { log "Setup deferred. When ready, return to Kernel Management or run sudo eac-setup."; return 0; }
  if ! as_root /usr/bin/eac-setup; then
    warn "EAC setup stopped. Follow its instructions above, then rerun it. Do not assume the new entry is bootable."
    return 1
  fi
  package_installed linux-cachyos-eac ||
    { warn "EAC setup returned without a verified installed EAC kernel."; return 1; }
  printf '\nOfficial setup completed; EAC readiness is not yet verified.\n'
  printf 'Follow any firmware instructions above, then reboot your normal kernel.\n'
  if kernel_eac_mark_pending; then
    printf 'At your next desktop login, Awtarchy guides the remaining EACv2 setup.\n'
  else
    warn "Could not save the login continuation preference; use manual continuation."
  fi
  printf 'Manual continuation: awtarchy eac-continue\n'
}

kernel_install() {
  local target="$1" distro inventory
  distro="$(kernel_distro)" || { warn "Kernel management supports Arch and CachyOS."; return 1; }
  kernel_target_allowed "$distro" "$target" || { warn "Kernel is not offered for this distribution."; return 1; }
  [[ -t 0 && -t 1 && -r /dev/tty && -w /dev/tty ]] ||
    { warn "Kernel installation requires an interactive terminal."; return 1; }
  inventory="$(pacman -Qq)" || { warn "Cannot read installed package inventory."; return 1; }
  [[ -n "$inventory" ]] || return 1
  if [[ "$target" == linux-cachyos-eac ]]; then
    kernel_eac_install "$distro" "$inventory"
  else
    kernel_normal_install "$target" "$inventory"
  fi
}

if [[ -n "$KERNEL_ACTION" ]]; then
  (( UMBRIEL_STABLE_ONLY == 0 && HYPRLAND_UPGRADE_ONLY == 0 && NVIDIA_ROLLBACK_ONLY == 0
    && REVIEW_ONLY == 0 && NEEDS_ACTION_ONLY == 0 && MIGRATE_REPLACEMENTS_ONLY == 0
    && MIGRATE_LOCKSCREEN_RETIREMENT_ONLY == 0 && PACMAN_RECOVERY_CHECK_ONLY == 0
    && PACMAN_RECOVERY_RUN_ONLY == 0 && PACMAN_MIRROR_CHECK_ONLY == 0
    && PACMAN_MIRROR_REPORT_ONLY == 0 && PACMAN_MIRROR_REPAIR_ONLY == 0 )) ||
      die "Kernel actions cannot be combined with other package actions."
  if [[ "$KERNEL_ACTION" == status ]]; then
    kernel_status
  else
    kernel_install "$KERNEL_TARGET"
  fi
  exit $?
fi

if (( UMBRIEL_STABLE_ONLY == 1 )); then
  (( HYPRLAND_UPGRADE_ONLY == 0 && NVIDIA_ROLLBACK_ONLY == 0 && REVIEW_ONLY == 0 && NEEDS_ACTION_ONLY == 0
    && MIGRATE_REPLACEMENTS_ONLY == 0 && MIGRATE_LOCKSCREEN_RETIREMENT_ONLY == 0
    && PACMAN_RECOVERY_CHECK_ONLY == 0 && PACMAN_RECOVERY_RUN_ONLY == 0
    && PACMAN_MIRROR_CHECK_ONLY == 0 && PACMAN_MIRROR_REPORT_ONLY == 0
    && PACMAN_MIRROR_REPAIR_ONLY == 0 )) ||
    die "--umbriel-stable cannot be combined with other package actions."
  install_umbriel_stable
  exit 0
fi

# Only the updater invokes this explicit, already-approved full-upgrade mode.
# Keep the same NVIDIA/kernel rollback policy used by package reconciliation.
if (( HYPRLAND_UPGRADE_ONLY == 1 )); then
  (( NVIDIA_ROLLBACK_ONLY == 0 && REVIEW_ONLY == 0 && NEEDS_ACTION_ONLY == 0
    && MIGRATE_REPLACEMENTS_ONLY == 0 && MIGRATE_LOCKSCREEN_RETIREMENT_ONLY == 0
    && PACMAN_RECOVERY_CHECK_ONLY == 0 && PACMAN_RECOVERY_RUN_ONLY == 0
    && PACMAN_MIRROR_CHECK_ONLY == 0 && PACMAN_MIRROR_REPORT_ONLY == 0
    && PACMAN_MIRROR_REPAIR_ONLY == 0 )) ||
    die "--hyprland-upgrade cannot be combined with other package actions."
  [[ -r /dev/tty && -w /dev/tty && -t 0 && -t 1 ]] ||
    die "Hyprland full system upgrade requires an interactive terminal."
  pacman -Qq hyprland >/dev/null 2>&1 ||
    die "Cannot upgrade a missing or custom Hyprland package."
  recover_package_disk_headroom
  confirm_nvidia_system_upgrade || exit 1
  log "Upgrading installed packages with pacman -Syu (including Hyprland if available)..."
  if ! pacman_install_with_recovery -Syu --noconfirm; then
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    die "Full system upgrade failed; resolve the pacman error before applying new managed configs."
  fi
  local_nvidia_rc=0
  offer_nvidia_post_upgrade_choice || local_nvidia_rc=$?
  exit "$local_nvidia_rc"
fi

if (( NVIDIA_ROLLBACK_ONLY == 1 )); then
  if (( NVIDIA_ROLLBACK_LIST == 1 )); then
    print_recoverable_nvidia_versions
    exit $?
  fi

  if [[ -n "$NVIDIA_ROLLBACK_VERSION" ]]; then
    if [[ ${AWTARCHY_TEST_MODE:-0} == 1 && ${AWTARCHY_NVIDIA_ROLLBACK_ASSUME_YES:-0} == 1 ]]; then
      apply_nvidia_history_version "$NVIDIA_ROLLBACK_VERSION" 1
    else
      [[ -r /dev/tty && -w /dev/tty ]] || die "NVIDIA driver version switching requires an interactive terminal."
      apply_nvidia_history_version "$NVIDIA_ROLLBACK_VERSION" 0
    fi
    exit $?
  fi

  if (( NVIDIA_ROLLBACK_PICK == 1 )); then
    pick_nvidia_history_version
    exit $?
  fi

  if [[ ${AWTARCHY_TEST_MODE:-0} == 1 && ${AWTARCHY_NVIDIA_ROLLBACK_ASSUME_YES:-0} == 1 ]]; then
    apply_nvidia_rollback 1
  else
    [[ -r /dev/tty && -w /dev/tty ]] || die "NVIDIA rollback requires an interactive terminal."
    apply_nvidia_rollback 0
  fi
  exit $?
fi

if (( PACMAN_MIRROR_REPAIR_ONLY == 1 )); then
  pacman_recovery_supported_runtime || die "Standard Pacman installation is unavailable."
  pacman_recovery_configure || die "Pacman configuration is unavailable."
  pacman_mirror_known_repo "$PACMAN_MIRROR_REPAIR_REPO" || die "Not an official Arch/CachyOS repository."
  [[ ${AWTARCHY_PACMAN_RECOVERY_TEST_MODE:-0} == 1 || ( -t 0 && -t 1 && -r /dev/tty && -w /dev/tty ) ]] || die "Manual repair requires an interactive terminal."
  pacman_mirror_repair_404 "$PACMAN_MIRROR_REPAIR_REPO" 1
  exit $?
fi

if (( PACMAN_MIRROR_REPORT_ONLY == 1 )); then
  pacman_mirror_report
  exit $?
fi

if (( PACMAN_MIRROR_CHECK_ONLY == 1 )); then
  pacman_mirror_menu_check
  exit $?
fi

if (( PACMAN_RECOVERY_CHECK_ONLY == 1 )); then
  pacman_sync_db_preflight
  exit $?
fi

if (( PACMAN_RECOVERY_RUN_ONLY == 1 )); then
  pacman_recovery_run_command "${PACMAN_RECOVERY_RUN_ARGS[@]}"
  exit $?
fi

if (( NEEDS_ACTION_ONLY == 1 )); then
  pacman_sync_db_preflight || true
fi

collect_state

if (( NEEDS_ACTION_ONLY == 1 )); then
  if package_reconciliation_needs_action; then
    exit 10
  fi
  exit 0
fi

if (( MIGRATE_REPLACEMENTS_ONLY == 1 )); then
  apply_cheese_snapshot_replacement
  apply_bibata_cursor_replacement
  exit 0
fi

if (( MIGRATE_LOCKSCREEN_RETIREMENT_ONLY == 1 )); then
  migrate_lockscreen_retirement
  exit 0
fi

if (( REVIEW_ONLY == 1 )); then
  print_review
  exit 0
fi

[[ -r /dev/tty && -w /dev/tty ]] || die "Interactive package reconciliation requires a terminal."

print_review >/dev/tty
printf '\nOptional choices are listed first and start unchecked.\n' >/dev/tty
printf 'Required feature dependencies are installed automatically.\n' >/dev/tty
printf 'Missing default packages start selected; Space opts out.\n' >/dev/tty
printf 'Installed current packages are preserved even when not selected here.\n\n' >/dev/tty
confirm_yes_no 'Continue to package choices?' 1 || { log 'Package reconciliation canceled.'; exit 0; }

# Optional Arch packages are shown first and unchecked; missing defaults follow selected.
declare -a arch_labels=()
declare -a arch_values=()
declare -a arch_flags=()
declare -a selected_arch=()
for pkg in "${MISSING_OPTIONAL_ARCH[@]}"; do
  arch_labels+=("${pkg} (optional)")
  arch_values+=("$pkg")
  arch_flags+=(0)
done
for pkg in "${MISSING_ARCH[@]}"; do
  arch_labels+=("$pkg")
  arch_values+=("$pkg")
  arch_flags+=(1)
done
if (( ${#arch_labels[@]} )); then
  multi_select 'Arch packages to install' arch_labels arch_flags \
    || { log 'Package reconciliation canceled.'; exit 0; }
fi
selected_values arch_values arch_flags selected_arch

# Optional AUR packages are shown first and unchecked; missing defaults follow selected.
declare -a aur_labels=()
declare -a aur_values=()
declare -a aur_flags=()
declare -a selected_aur=()
for pkg in "${MISSING_OPTIONAL_AUR[@]}"; do
  aur_labels+=("${pkg} (optional)")
  aur_values+=("$pkg")
  aur_flags+=(0)
done
for pkg in "${MISSING_AUR[@]}"; do
  aur_labels+=("$pkg")
  aur_values+=("$pkg")
  aur_flags+=(1)
done
if (( ${#aur_labels[@]} )); then
  multi_select 'AUR packages to install' aur_labels aur_flags \
    || { log 'Package reconciliation canceled.'; exit 0; }
fi
selected_values aur_values aur_flags selected_aur
selected_aur=("${MISSING_REQUIRED_AUR[@]}" "${selected_aur[@]}")
sort_unique_array selected_aur

# Optional Flatpaks are shown first and unchecked; missing defaults follow selected.
declare -a flatpak_labels=()
declare -a flatpak_values=()
declare -a flatpak_flags=()
declare -a selected_flatpak=()
for i in "${!MISSING_OPTIONAL_FLATPAK_IDS[@]}"; do
  flatpak_labels+=("${MISSING_OPTIONAL_FLATPAK_NAMES[$i]} (${MISSING_OPTIONAL_FLATPAK_IDS[$i]}) (optional)")
  flatpak_values+=("${MISSING_OPTIONAL_FLATPAK_IDS[$i]}")
  flatpak_flags+=(0)
done
for i in "${!MISSING_FLATPAK_IDS[@]}"; do
  flatpak_labels+=("${MISSING_FLATPAK_NAMES[$i]} (${MISSING_FLATPAK_IDS[$i]})")
  flatpak_values+=("${MISSING_FLATPAK_IDS[$i]}")
  flatpak_flags+=(1)
done
if (( ${#flatpak_labels[@]} )); then
  multi_select 'Flatpak apps to install' flatpak_labels flatpak_flags \
    || { log 'Package reconciliation canceled.'; exit 0; }
fi
selected_values flatpak_values flatpak_flags selected_flatpak

install_ly=0
enable_ly=0
choose_ly_action

# Retired packages: Awtarchy-owned defaults selected; unowned defaults kept.
declare -a retired_labels=()
declare -a retired_values=()
declare -a retired_flags=()
declare -a selected_retired=()
for pkg in "${RETIRED_MANAGED[@]}"; do
  retired_labels+=("${pkg} (Awtarchy-owned, replaced)")
  retired_values+=("$pkg")
  retired_flags+=(1)
done
for pkg in "${RETIRED_UNOWNED[@]}"; do
  retired_labels+=("${pkg} (not Awtarchy-owned, keep unless selected)")
  retired_values+=("$pkg")
  retired_flags+=(0)
done
if (( ${#retired_labels[@]} )); then
  multi_select 'Retired/replaced packages to remove' retired_labels retired_flags \
    || { log 'Package reconciliation canceled.'; exit 0; }
fi
selected_values retired_values retired_flags selected_retired

if (( CHEESE_REPLACEMENT_NEEDED == 1 )); then
  array_contains cheese "${selected_retired[@]}" || selected_retired+=(cheese)
fi

install_arch=("${MISSING_REQUIRED[@]}" "${selected_arch[@]}")
if array_contains ripdrag "${selected_aur[@]}"; then
  package_installed rust || install_arch+=(rust)
  package_installed gtk4 || install_arch+=(gtk4)
fi
if (( CHEESE_REPLACEMENT_NEEDED == 1 )) && ! package_installed snapshot; then
  install_arch+=(snapshot)
fi
sort_unique_array install_arch
if (( install_ly == 1 )); then install_arch+=(ly); fi
if (( ${#selected_flatpak[@]} )) && ! have flatpak; then
  install_arch+=(flatpak)
fi
sort_unique_array install_arch

printf '\033[H\033[2J' >/dev/tty
printf '%s\n\n' 'Awtarchy package reconciliation plan' >/dev/tty
print_list 'Install from Arch repositories:' "${install_arch[@]}" >/dev/tty
printf '\n' >/dev/tty
print_list 'Install from AUR:' "${selected_aur[@]}" >/dev/tty
printf '\n' >/dev/tty
print_list 'Install Flatpak apps:' "${selected_flatpak[@]}" >/dev/tty
printf '\n' >/dev/tty
print_list 'Remove retired/replaced packages:' "${selected_retired[@]}" >/dev/tty
if (( enable_ly == 1 )); then printf '\nLy: enable ly@tty2.service and disable getty@tty2.service\n' >/dev/tty; fi
printf '\nNo current installed package will be removed merely because it was not selected; explicit replacements may be migrated.\n\n' >/dev/tty

if (( ${#install_arch[@]} == 0 && ${#selected_aur[@]} == 0 && ${#selected_flatpak[@]} == 0 && ${#selected_retired[@]} == 0 && enable_ly == 0 )); then
  log 'No package changes selected.'
  exit 0
fi

confirm_yes_no 'Apply this package plan?' 0 || { log 'Package reconciliation canceled.'; exit 0; }
if (( ${#selected_aur[@]} )); then
  vaur_helper="$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py"
  if [[ -t 0 && -f "$vaur_helper" && ! -L "$vaur_helper" &&
        ! -e "$HOME/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -L "$HOME/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -e "$HOME/.local/state/awtarchy/vaur-advisory.disabled" &&
        ! -L "$HOME/.local/state/awtarchy/vaur-advisory.disabled" ]]; then
    /usr/bin/python3 "$vaur_helper" offer-existing || {
      offer_rc=$?
      (( offer_rc != 130 )) || exit 130
      warn "VAUR preference could not be recorded. Local aur-scanner remains mandatory."
    }
  fi
fi
recover_package_disk_headroom

if (( ${#install_arch[@]} )); then
  confirm_nvidia_system_upgrade || exit 0
  log "Installing Arch packages with a full system upgrade: ${install_arch[*]}"
  if ! pacman_install_with_recovery -Syu --needed --noconfirm "${install_arch[@]}"; then
    cleanup_nvidia_pending_snapshot
    NVIDIA_ROLLBACK_PENDING=""
    die "Arch package transaction failed."
  fi
  # Finalize/offer NVIDIA recovery before bookkeeping so a ledger failure cannot
  # strand a successful driver upgrade without its rollback point.
  nvidia_post_rc=0
  offer_nvidia_post_upgrade_choice || nvidia_post_rc=$?
  record_managed_packages "${install_arch[@]}"
  case "$nvidia_post_rc" in
    0) ;;
    20)
      log 'NVIDIA/kernel rollback completed; stopping package reconciliation so the system can be rebooted cleanly.'
      exit 0
      ;;
    *)
      exit "$nvidia_post_rc"
      ;;
  esac
fi

if (( enable_ly == 1 )); then
  have systemctl || die "Ly is installed but systemctl is unavailable for tty2 setup."
  as_root systemctl disable getty@tty2.service >/dev/null 2>&1 || true
  as_root systemctl enable ly@tty2.service
  log 'Ly enabled on tty2; getty@tty2 disabled.'
fi

if (( ${#selected_aur[@]} )); then
  log 'AUR build privilege isolation enabled; makepkg may request sudo independently.'
  if ensure_aur_scanner; then
    install_selected_aur_packages "${selected_aur[@]}"
  else
    warn 'aur-scanner is unavailable; recording selected AUR packages as failed and continuing with remaining package actions.'
    FAILED_AUR+=("${selected_aur[@]}")
  fi
fi

if (( ${#selected_flatpak[@]} )); then
  have flatpak || die "Flatpak installation was selected but flatpak is unavailable after package installation."
  scope="$(flatpak_scope)"
  log "Installing Flatpak apps in ${scope} scope: ${selected_flatpak[*]}"
  install_flatpak_apps "$scope" "${selected_flatpak[@]}"
fi

if (( ${#selected_retired[@]} )); then
  log "Removing selected retired packages: ${selected_retired[*]}"
  as_root pacman -R --noconfirm "${selected_retired[@]}"
  forget_managed_packages "${selected_retired[@]}"
fi

if (( ${#FAILED_AUR[@]} )); then
  sort_unique_array FAILED_AUR
  printf '\n'
  print_list 'AUR packages that could not be installed:' "${FAILED_AUR[@]}"
  warn 'AUR failures do not stop package reconciliation; all other selected package actions were still processed.'
  log 'Package reconciliation completed with AUR package failures.'
else
  log 'Package reconciliation complete.'
fi
