#!/usr/bin/env bash
# github.com/dillacorn/awtarchy
# awtarchy-runtime.sh
# Internal Awtarchy install and maintenance runtime.

set -Eeuo pipefail
IFS=$'\n\t'
umask 022

# ──────────────────────────────────────────────────────────────────────────────
# Colors / logging
# ──────────────────────────────────────────────────────────────────────────────
COLOR_RED=$'\033[1;31m'
COLOR_GREEN=$'\033[1;32m'
COLOR_YELLOW=$'\033[1;33m'
COLOR_BLUE=$'\033[1;34m'
COLOR_MAGENTA=$'\033[1;35m'
COLOR_CYAN=$'\033[1;36m'
COLOR_DIM=$'\033[2m'
COLOR_RESET=$'\033[0m'

log()  { printf '%s\n' "${COLOR_BLUE}$*${COLOR_RESET}"; }
ok()   { printf '%s\n' "${COLOR_GREEN}$*${COLOR_RESET}"; }
warn() { printf '%s\n' "${COLOR_YELLOW}WARN: $*${COLOR_RESET}" >&2; }
die()  { printf '%s\n' "${COLOR_RED}ERROR: $*${COLOR_RESET}" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# ──────────────────────────────────────────────────────────────────────────────
# Package defaults
# ──────────────────────────────────────────────────────────────────────────────
declare -a PKG_GROUPS=(
  "Window Management:hyprland hyprpaper hypridle hyprpicker hyprsunset quickshell qt6-multimedia qt6-multimedia-ffmpeg grim satty slurp wl-clipboard cliphist zbar wf-recorder zenity qt5ct qt5-wayland kvantum-qt5 qt6ct qt6-wayland xdg-desktop-portal-hyprland xdg-desktop-portal-gtk libnotify nwg-look"
  "Fonts:woff2-font-awesome otf-font-awesome ttf-dejavu ttf-liberation ttf-noto-nerd ttf-jetbrains-mono-nerd noto-fonts-emoji"
  "Themes:papirus-icon-theme materia-gtk-theme kvantum-theme-materia"
  "Terminal Apps:foot nano micro yazi fastfetch btop htop curl passt devtools wget git fd ripgrep dos2unix brightnessctl ipcalc cmatrix asciiquarium figlet espeak-ng cava man-db man-pages unzip 7zip xarchiver ncdu ddcutil scx-scheds scx-tools"
  "Utilities:upower polkit python-gobject gnome-keyring networkmanager bluez bluez-utils udisks2 wiremix pcmanfm-qt gvfs gvfs-smb gvfs-mtp gvfs-afc libqalculate imagemagick pipewire pipewire-pulse pipewire-alsa ufw jq earlyoom libsixel xdg-utils python usbutils awww"
  "Multimedia:ffmpeg avahi nss-mdns mpv snapshot exiv2 zathura zathura-pdf-mupdf"
  "Development:base-devel archlinux-keyring bubblewrap gnupg coreutils clang ninja go rust dmidecode nftables"
  "Network Tools:firefox wireguard-tools wireplumber openssh iptables systemd-resolvconf dnsmasq dhcpcd inetutils openbsd-netcat"
)

# Optional Arch packages are shown first and start unchecked.
declare -a OPTIONAL_ARCH_PACKAGES=(
  moonlight-qt
  mousai
  gamemode
  gamescope
  virt-manager
  qemu
  qemu-hw-usb-host
  virt-viewer
  vde2
  libguestfs
  swtpm
)

# Selecting virt-manager toggles this explicit virtualization stack together.
declare -a VIRT_MANAGER_PACKAGES=(
  virt-manager
  qemu
  qemu-hw-usb-host
  virt-viewer
  vde2
  libguestfs
  swtpm
)

# AUR dependencies required by managed Awtarchy features are not optional.
declare -a REQUIRED_AUR_PACKAGES=(
  ripdrag
)

declare -a PACKAGES_AUR=(
  smtty
  awtwall
  hyprmoncfg-bin
  bibata-cursor-theme-bin
  mpvpaper
  qimgv
  obs-pipewire-audio-capture-bin
)

# Optional AUR packages are shown first and start unchecked.
declare -a OPTIONAL_AUR_PACKAGES=(
  vesktop-bin
)

# Format: selected|friendly name|Flathub app ID
# Flatseal is available as an opt-in Flatpak; native apps live in Arch/AUR.
declare -a FLATPAK_CATALOG=(
  "0|Flatseal|com.github.tchx84.Flatseal"
)

# ──────────────────────────────────────────────────────────────────────────────
# Install settings populated by the beginning-of-install UI
# ──────────────────────────────────────────────────────────────────────────────
TARGET_USER=""
HOME_DIR=""
REPO_DIR=""
vaur_batch_checked=0
IS_VM=false
IS_LAPTOP=false
NO_REBOOT=0
DRY_RUN=0
TOP_MENU_ACTIVE=0

INSTALL_ARCH=1
INSTALL_AUR=1
INSTALL_FLATPAK=1
INSTALL_GPU=1
INSTALL_LY=0
# Installer-selected compositor. Existing packages/sessions are never removed.
COMPOSITOR_SELECTION="hyprland"
ENABLE_KEYRING_PAM=0
ENABLE_MIC_SUPPRESSION=0
OVERWRITE_BASHRC=0
OVERWRITE_BASH_PROFILE=0

ARCH_SELECTED=()
AUR_SELECTED=()
FLATPAK_SELECTED_IDS=()
FLATPAK_SELECTED_NAMES=()
AUR_SUDO_KEEPALIVE_PID=""

stop_aur_sudo_keepalive() {
  local pid="${AUR_SUDO_KEEPALIVE_PID:-}"
  AUR_SUDO_KEEPALIVE_PID=""
  [[ "$pid" =~ ^[0-9]+$ ]] || return 0
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}

cleanup_install_temp() {
  stop_aur_sudo_keepalive
}
trap cleanup_install_temp EXIT

# ──────────────────────────────────────────────────────────────────────────────
# Generic helpers
# ──────────────────────────────────────────────────────────────────────────────
usage() {
  cat <<'EOF'
Usage:
  awtarchy.sh
  awtarchy.sh dry-run
  awtarchy.sh install [--no-reboot] [--dry-run]
  awtarchy.sh update-reset-backup [--tag <tag>] [--mode preserve|clean] [--review-only]
  awtarchy.sh update-backup-cleaner [options]
  awtarchy.sh clean-backups [options]
  awtarchy.sh troubleshoot
  awtarchy.sh help

Top-level no-arg mode opens the built-in terminal menu.
No fzf/gum/dialog/whiptail dependency is used.
EOF
}

retry_command() {
  local retries=3 count=0 exit_code=0
  until "$@"; do
    exit_code=$?
    ((count++)) || true
    printf '%s\n' "${COLOR_RED}Attempt ${count}/${retries} failed:${COLOR_RESET}"
    printf '  '
    printf '%q ' "$@"
    printf '\n'
    if (( count < retries )); then
      sleep 2
    else
      return "$exit_code"
    fi
  done
}

require_root() {
  if (( DRY_RUN == 1 )); then
    return 0
  fi
  [[ "${EUID}" -eq 0 ]] || die "Run this command with sudo/root."
}

detect_target_user_install() {
  if [[ "${EUID}" -eq 0 && -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
    TARGET_USER="${SUDO_USER}"
  elif [[ "${EUID}" -eq 0 ]]; then
    # Issue #106: never guess the install target on a multi-user machine;
    # installing for a guessed uid>=1000 account could write managed
    # configuration into the wrong user's home.
    die "Could not determine the install target user. Run with sudo from the user account to install for."
  else
    TARGET_USER="${USER:-}"
    if [[ -z "${TARGET_USER}" ]]; then
      TARGET_USER="$(id -un 2>/dev/null || true)"
    fi
  fi
  [[ -n "${TARGET_USER}" ]] || die "Could not determine target user. Run with sudo from the user account to install for."
  HOME_DIR="$(getent passwd "${TARGET_USER}" | cut -d: -f6 || true)"
  [[ -n "${HOME_DIR}" && -d "${HOME_DIR}" ]] || die "Home directory for ${TARGET_USER} not found."
  REPO_DIR="${AWTARCHY_REPO_DIR:-${HOME_DIR}/awtarchy}"
}

user_config_has_no_files() {
  local config_dir="${HOME_DIR}/.config"
  [[ -d "$config_dir" ]] || return 0

  local first_file
  first_file="$(find "$config_dir" -mindepth 1 \( -type f -o -type l \) -print -quit 2>/dev/null || true)"
  [[ -z "$first_file" ]]
}

run_as_target() {
  if [[ "${EUID}" -eq 0 ]]; then
    runuser -u "${TARGET_USER}" -- "$@"
  else
    "$@"
  fi
}

is_legacy_yazi_clipboard_plugin() {
  local plugin_dir="$1"
  local plugin_main="${plugin_dir}/main.lua"

  [[ -d "$plugin_dir" && ! -L "$plugin_dir" && -f "$plugin_main" && ! -L "$plugin_main" ]] || return 1
  grep -Fq -- '---@class ClipboardJobArgs' "$plugin_main"     && grep -Fq -- 'function M:path_to_file_uri' "$plugin_main"
}

create_directory() {
  local dir="$1"
  retry_command run_as_target install -d -m 0755 -- "$dir" \
    || die "Failed to create target-user directory: $dir"
}

pacman_install_one() {
  local package="$1" was_installed=0
  pacman -Qi "$package" >/dev/null 2>&1 && was_installed=1

  if (( was_installed == 0 )); then
    printf '%s\n' "${COLOR_CYAN}Installing ${package}...${COLOR_RESET}"
    if ! pacman -S --needed --noconfirm "$package"; then
      printf 'ERROR: Package installation failed: %s\n' "$package" >&2
      return 1
    fi
    if ! pacman -Qi "$package" >/dev/null 2>&1; then
      printf 'ERROR: Package is still missing after installation: %s\n' "$package" >&2
      return 1
    fi
    install -d -m 0755 /var/lib/awtarchy || return 1
    touch /var/lib/awtarchy/managed-packages || return 1
    if ! grep -Fxq "$package" /var/lib/awtarchy/managed-packages; then
      printf '%s\n' "$package" >>/var/lib/awtarchy/managed-packages || return 1
    fi
    LC_ALL=C sort -u -o /var/lib/awtarchy/managed-packages /var/lib/awtarchy/managed-packages || return 1
    chmod 0644 /var/lib/awtarchy/managed-packages || return 1
  else
    printf '%s\n' "${COLOR_YELLOW}${package} already installed. Skipping...${COLOR_RESET}"
  fi
  return 0
}

array_contains_exact() {
  local needle="$1" item
  shift || true
  for item in "$@"; do
    [[ "$item" == "$needle" ]] && return 0
  done
  return 1
}

migrate_cheese_to_snapshot_stage() {
  local reconciler="$1" runtime_source="$2"
  local managed_file="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"

  [[ -f "$reconciler" && ! -L "$reconciler" ]] \
    || die "Package replacement reconciler is unavailable or unsafe: ${reconciler}"
  [[ -r "$runtime_source" && ! -L "$runtime_source" ]] \
    || die "Package replacement runtime is unavailable or unsafe: ${runtime_source}"

  AWTARCHY_RUNTIME="$runtime_source" \
    AWTARCHY_MANAGED_PACKAGES_FILE="$managed_file" \
    AWTARCHY_MIGRATION_NONINTERACTIVE="${ASSUME_YES:-0}" \
  bash "$reconciler" --migrate-replacements
}

runtime_catalog_has_exact_package() {
  local runtime_source="$1" package="$2"
  awk -v package="$package" '
    /^declare -a PKG_GROUPS=\(/ {
      if (seen)
        invalid=1
      seen=1
      in_groups=1
      next
    }
    in_groups && /^[[:space:]]*\)[[:space:]]*$/ {
      closed=1
      in_groups=0
      next
    }
    in_groups {
      line=$0
      sub(/^[[:space:]]*"/, "", line)
      sub(/"[[:space:]]*$/, "", line)
      sub(/^[^:]*:/, "", line)
      count=split(line, fields, /[[:space:]]+/)
      for (i=1; i<=count; i++) {
        if (fields[i] == package)
          found=1
      }
    }
    END {
      if (!seen || !closed || in_groups || invalid)
        exit 2
      exit(found ? 0 : 1)
    }
  ' "$runtime_source"
}

lockscreen_target_retires_hyprlock() {
  local repo_dir="$1"
  local runtime_source="${repo_dir}/local/share/awtarchy/awtarchy-runtime.sh"
  local config_root="${repo_dir}/config"
  local catalog_rc scan_rc

  [[ -f "${repo_dir}/config/quickshell/awtarchy-lock/shell.qml" \
    && ! -L "${repo_dir}/config/quickshell/awtarchy-lock/shell.qml" ]] || return 1
  [[ -f "${repo_dir}/config/hypr/scripts/awtarchy_lock.sh" \
    && ! -L "${repo_dir}/config/hypr/scripts/awtarchy_lock.sh" ]] || return 1
  [[ ! -e "${repo_dir}/config/hypr/hyprlock.conf" \
    && ! -L "${repo_dir}/config/hypr/hyprlock.conf" ]] || return 1
  [[ -r "$runtime_source" && ! -L "$runtime_source" ]] || return 1
  [[ -d "$config_root" && ! -L "$config_root" ]] || return 1

  if runtime_catalog_has_exact_package "$runtime_source" hyprlock; then
    return 1
  else
    catalog_rc=$?
    [[ $catalog_rc -eq 1 ]] || return 1
  fi

  if grep -R -I -w -q -- hyprlock "$config_root"; then
    return 1
  else
    scan_rc=$?
    [[ $scan_rc -eq 1 ]] || return 1
  fi
  return 0
}

retired_hyprlock_backup_path() {
  local stamp candidate suffix=0
  stamp="$(date '+%Y%m%d-%H%M%S')"
  candidate="${HOME_DIR}/.config/hypr/hyprlock.conf.backup.${stamp}"
  while [[ -e "$candidate" || -L "$candidate" ]]; do
    ((suffix += 1))
    candidate="${HOME_DIR}/.config/hypr/hyprlock.conf.backup.${stamp}.${suffix}"
  done
  printf '%s\n' "$candidate"
}

migrate_live_hyprlock_hyprland() {
  local repo_dir="$1"
  local helper="${repo_dir}/local/share/awtarchy/awtarchy-lockscreen-hyprland-migrate.py"
  local live="${HOME_DIR}/.config/hypr/hyprland.lua"
  local dir="" tmp="" backup="" stamp="" suffix=0

  [[ -e "$live" || -L "$live" ]] || return 0
  [[ -f "$live" && ! -L "$live" ]] \
    || die "Live Hyprland config is unavailable or unsafe during Hyprlock retirement: ${live}"
  if ! grep -Fqi -- hyprlock "$live" \
    && ! grep -Fq -- 'hl.bind("SUPER + L", hl.dsp.exec_cmd("~/.config/hypr/scripts/awtarchy_lock.sh lock"), {})' "$live"; then
    return 0
  fi
  [[ -f "$helper" && ! -L "$helper" ]] \
    || die "Live Hyprland lockscreen migration helper is unavailable or unsafe: ${helper}"

  dir="$(dirname -- "$live")"
  tmp="$(run_as_target mktemp --tmpdir="$dir" '.awtarchy-hyprland-lock.tmp.XXXXXX')" \
    || die "Could not stage the personalized Hyprland lockscreen migration."

  if ! run_as_target python3 "$helper" "$live" "$tmp"; then
    run_as_target rm -f -- "$tmp" >/dev/null 2>&1 || true
    die "Personalized hyprland.lua contains an unknown Hyprlock reference; Hyprlock was not retired."
  fi

  stamp="$(date '+%Y%m%d-%H%M%S')"
  backup="${live}.backup.${stamp}"
  while [[ -e "$backup" || -L "$backup" ]]; do
    ((suffix += 1))
    backup="${live}.backup.${stamp}.${suffix}"
  done

  retry_command run_as_target cp -a -- "$live" "$backup" \
    || die "Could not back up personalized Hyprland config before lockscreen migration."
  retry_command run_as_target chmod --reference="$live" "$tmp" \
    || die "Could not preserve personalized Hyprland config permissions during lockscreen migration."
  retry_command run_as_target mv -f -- "$tmp" "$live" \
    || die "Could not install the personalized Hyprland lockscreen migration."

  log "Migrated known Hyprlock references in personalized hyprland.lua; backup: ${backup}"
}

migrate_screenshare_guard_hyprland_stage() {
  local repo_dir="$1" target_home="$2"
  local helper="${repo_dir}/local/share/awtarchy/migrate-screenshare-guard-hyprland.sh"
  local live="${HOME_DIR}/.config/hypr/hyprland.lua"
  local managed="${target_home}/.config/hypr/hyprland.lua"
  local stamp backup suffix=0

  [[ -f "$live" && ! -L "$live" ]] || return 0

  [[ -f "$helper" && ! -L "$helper" ]] \
    || die "Screen Share Guard Hyprland migration helper is unavailable or unsafe: ${helper}"
  [[ -f "$managed" && ! -L "$managed" ]] \
    || die "Managed hyprland.lua is unavailable for Screen Share Guard migration: ${managed}"

  stamp="$(date '+%Y%m%d-%H%M%S')"
  backup="${live}.backup.${stamp}"
  while [[ -e "$backup" || -L "$backup" ]]; do
    ((suffix += 1))
    backup="${live}.backup.${stamp}.${suffix}"
  done

  retry_command run_as_target bash "$helper" "$live" "$managed" "$backup" \
    || die "Could not migrate Screen Share Guard controls into personalized hyprland.lua."
}

migrate_retired_hyprlock_stage() {
  local repo_dir="$1"
  local reconciler="${repo_dir}/local/share/awtarchy/awtarchy-package-reconcile.sh"
  local runtime_source="${repo_dir}/local/share/awtarchy/awtarchy-runtime.sh"
  local managed_file="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
  local live="${HOME_DIR}/.config/hypr/hyprlock.conf" backup=""

  lockscreen_target_retires_hyprlock "$repo_dir" || return 0
  migrate_live_hyprlock_hyprland "$repo_dir"

  [[ -f "$reconciler" && ! -L "$reconciler" ]] \
    || die "Lockscreen package migration helper is unavailable or unsafe: ${reconciler}"
  [[ -r "$runtime_source" && ! -L "$runtime_source" ]] \
    || die "Lockscreen package migration runtime is unavailable or unsafe: ${runtime_source}"

  if [[ -e "$live" || -L "$live" ]]; then
    backup="$(retired_hyprlock_backup_path)"
    retry_command run_as_target mv -- "$live" "$backup" \
      || die "Could not preserve retired Hyprlock config: ${live}"
    log "Preserved retired Hyprlock config: ${backup}"
  fi

  AWTARCHY_RUNTIME="$runtime_source" \
    AWTARCHY_MANAGED_PACKAGES_FILE="$managed_file" \
    AWTARCHY_LOCKSCREEN_RETIRE_CONFIRMED=1 \
    bash "$reconciler" --migrate-lockscreen-retirement \
      || die "Could not complete the ownership-safe Hyprlock package migration."
}

# ──────────────────────────────────────────────────────────────────────────────
# Built-in raw-key terminal UI
# ──────────────────────────────────────────────────────────────────────────────
configure_mdns_stack() {
  local resolved_dir="/etc/systemd/resolved.conf.d"
  local resolved_file="${resolved_dir}/90-awtarchy-mdns.conf"
  local nsswitch="/etc/nsswitch.conf"
  local marker="# Managed by Awtarchy: Avahi owns mDNS/DNS-SD."
  local tmp="" nss_tmp="" backup="" nss_rc=0 changed=0
  local -a root_cmd=()

  if (( DRY_RUN == 1 )); then
    log "DRY-RUN: configure Avahi as the single mDNS stack and ensure nss-mdns"
    return 0
  fi

  command -v pacman >/dev/null 2>&1 || return 0
  pacman -Qq avahi >/dev/null 2>&1 || return 0
  have python3 || {
    warn "python3 is unavailable; mDNS NSS integration was not changed."
    return 0
  }

  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    root_cmd=()
  else
    have sudo || {
      warn "sudo is unavailable; mDNS system integration was not changed."
      return 0
    }
    if ! sudo -v; then
      warn "sudo authentication failed; mDNS system integration was not changed."
      return 0
    fi
    root_cmd=(sudo)
  fi

  if ! pacman -Qq nss-mdns >/dev/null 2>&1; then
    "${root_cmd[@]}" pacman -S --needed --noconfirm nss-mdns || {
      warn "Could not install nss-mdns; Avahi NSS integration was not changed."
      return 0
    }
    changed=1
    "${root_cmd[@]}" install -d -m 0755 /var/lib/awtarchy
    "${root_cmd[@]}" touch /var/lib/awtarchy/managed-packages
    if ! grep -Fxq nss-mdns /var/lib/awtarchy/managed-packages 2>/dev/null; then
      printf '%s\n' nss-mdns | "${root_cmd[@]}" tee -a /var/lib/awtarchy/managed-packages >/dev/null
    fi
    "${root_cmd[@]}" sh -c 'LC_ALL=C sort -u -o /var/lib/awtarchy/managed-packages /var/lib/awtarchy/managed-packages && chmod 0644 /var/lib/awtarchy/managed-packages'
  fi

  if "${root_cmd[@]}" test -L "$resolved_file"; then
    warn "Refusing symbolic-link resolved mDNS drop-in: ${resolved_file}"
  elif "${root_cmd[@]}" test -e "$resolved_file" \
    && ! "${root_cmd[@]}" grep -Fqx "$marker" "$resolved_file";
  then
    warn "Refusing to replace non-Awtarchy resolved mDNS drop-in: ${resolved_file}"
  else
    tmp="$(mktemp)"
    printf '%s\n' "$marker" '[Resolve]' 'MulticastDNS=no' >"$tmp"
    "${root_cmd[@]}" install -d -m 0755 "$resolved_dir"
    if ! "${root_cmd[@]}" cmp -s "$tmp" "$resolved_file" 2>/dev/null; then
      "${root_cmd[@]}" install -m 0644 "$tmp" "$resolved_file"
      changed=1
    fi
    rm -f -- "$tmp"
  fi

  if [[ -L "$nsswitch" ]]; then
    warn "Refusing symbolic-link NSS configuration: ${nsswitch}"
  elif [[ -f "$nsswitch" && -r "$nsswitch" ]]; then
    nss_tmp="$(mktemp)"
    cp -- "$nsswitch" "$nss_tmp"
    python3 - "$nss_tmp" <<'PY' || nss_rc=$?
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)
hosts = [i for i, line in enumerate(lines) if line.lstrip().startswith("hosts:")]
if len(hosts) != 1:
    raise SystemExit(3)

i = hosts[0]
line = lines[i]
newline = "\n" if line.endswith("\n") else ""
raw = line[:-1] if newline else line
prefix, rhs = raw.split(":", 1)
tokens = rhs.split()

if any(token.startswith("mdns") for token in tokens):
    raise SystemExit(0)

try:
    insert_at = tokens.index("resolve")
except ValueError:
    try:
        insert_at = tokens.index("dns")
    except ValueError:
        raise SystemExit(4)

tokens[insert_at:insert_at] = ["mdns_minimal", "[NOTFOUND=return]"]
lines[i] = f"{prefix}: {' '.join(tokens)}{newline}"
path.write_text("".join(lines), encoding="utf-8")
raise SystemExit(10)
PY
    case "$nss_rc" in
      0)
        :
        ;;
      10)
        backup="${nsswitch}.awtarchy-backup.$(date '+%Y%m%d-%H%M%S')"
        "${root_cmd[@]}" cp -a -- "$nsswitch" "$backup"
        "${root_cmd[@]}" install -m 0644 "$nss_tmp" "$nsswitch"
        changed=1
        log "Backed up NSS configuration: ${backup}"
        ;;
      3)
        warn "Expected exactly one hosts: line in ${nsswitch}; leaving it unchanged."
        ;;
      4)
        warn "No resolve/dns anchor found in ${nsswitch}; leaving hosts lookup order unchanged."
        ;;
      *)
        warn "Could not reconcile ${nsswitch}; leaving it unchanged."
        ;;
    esac
    rm -f -- "$nss_tmp"
  else
    warn "NSS configuration is unavailable: ${nsswitch}"
  fi

  if (( changed == 1 )) && have systemctl; then
    "${root_cmd[@]}" systemctl try-restart systemd-resolved.service >/dev/null 2>&1 || true
    "${root_cmd[@]}" systemctl try-restart avahi-daemon.service >/dev/null 2>&1 || true
  fi
}

clear_screen() {
  if [[ -w /dev/tty ]]; then
    if have clear; then clear >/dev/tty; else printf '\033[H\033[2J' >/dev/tty; fi
  else
    if have clear; then clear; else printf '\033[H\033[2J'; fi
  fi
}

read_key() {
  local key rest
  if [[ -r /dev/tty ]]; then
    IFS= read -rsn1 key </dev/tty || return 1
    if [[ "$key" == $'\033' ]]; then
      IFS= read -rsn2 -t 0.02 rest </dev/tty || true
      key+="${rest}"
    fi
  else
    IFS= read -rsn1 key || return 1
    if [[ "$key" == $'\033' ]]; then
      IFS= read -rsn2 -t 0.02 rest || true
      key+="${rest}"
    fi
  fi
  printf '%s' "$key"
}

prompt_line() {
  local prompt="$1" out=""
  printf '%s' "$prompt" >/dev/tty
  IFS= read -r out </dev/tty || true
  printf '%s' "$out"
}

press_any_key() {
  printf '%s' "Press any key to continue..." >/dev/tty
  read_key >/dev/null || true
}

single_select_menu() {
  local title="$1" default_index="$2"
  shift 2
  local -a items=("$@")
  local index="$default_index" key i
  (( index < 0 )) && index=0
  (( index >= ${#items[@]} )) && index=0

  while true; do
    clear_screen
    printf '%s\n\n' "${COLOR_CYAN}${title}${COLOR_RESET}" >/dev/tty
    for i in "${!items[@]}"; do
      if (( i == index )); then
        printf '  > %s\n' "${items[$i]}" >/dev/tty
      else
        printf '    %s\n' "${items[$i]}" >/dev/tty
      fi
    done
    printf '\n%s\n' "${COLOR_DIM}Up/Down = move, Enter = select, q = quit${COLOR_RESET}" >/dev/tty
    key="$(read_key || true)"
    case "$key" in
      $'\033[A')
        if (( index > 0 )); then
          ((index--)) || true
        else
          index=$((${#items[@]} - 1))
        fi
        ;;
      $'\033[B')
        if (( index + 1 < ${#items[@]} )); then
          ((index++)) || true
        else
          index=0
        fi
        ;;
      $'\n'|$'\r'|"") printf '%s\n' "$index"; return 0 ;;
      q|Q) printf '%s\n' "-1"; return 1 ;;
    esac
  done
}

yes_no_menu() {
  local title="$1" default_yes="${2:-1}"
  local idx=0 choice
  if [[ "$default_yes" == "1" ]]; then idx=0; else idx=1; fi
  choice="$(single_select_menu "$title" "$idx" "Yes" "No")" || return 1
  [[ "$choice" == "0" ]]
}

summary_toggle_menu() {
  local title="$1"
  local -n labels_ref="$2"
  local -n values_ref="$3"
  local index=0 key i
  while true; do
    clear_screen
    printf '%s\n\n' "${COLOR_CYAN}${title}${COLOR_RESET}"
    for i in "${!labels_ref[@]}"; do
      local mark='[ ]'
      [[ "${values_ref[$i]}" == "1" ]] && mark='[✓]'
      if (( i == index )); then
        printf '  > %s %s\n' "$mark" "${labels_ref[$i]}"
      else
        printf '    %s %s\n' "$mark" "${labels_ref[$i]}"
      fi
    done
    printf '\n%s\n' "${COLOR_DIM}Space = toggle, Enter = continue, b = back, Up/Down = move${COLOR_RESET}"
    key="$(read_key || true)"
    case "$key" in
      $'\033[A')
        if (( index > 0 )); then
          ((index--)) || true
        else
          index=$((${#labels_ref[@]} - 1))
        fi
        ;;
      $'\033[B')
        if (( index + 1 < ${#labels_ref[@]} )); then
          ((index++)) || true
        else
          index=0
        fi
        ;;
      ' ')
        if [[ "${values_ref[index]}" == "1" ]]; then
          values_ref[index]=0
        else
          values_ref[index]=1
        fi
        ;;
      b|B) return 2 ;;
      $'\n'|$'\r'|"") return 0 ;;
    esac
  done
}

split_pkg_words() {
  local blob="$1"
  local -a words=()
  local IFS=' '

  read -r -a words <<< "$blob"
  printf '%s\n' "${words[@]}"
}

compositor_has_hyprland() {
  [[ "${COMPOSITOR_SELECTION:-hyprland}" == hyprland || "${COMPOSITOR_SELECTION:-hyprland}" == both ]]
}

compositor_has_sway() {
  [[ "${COMPOSITOR_SELECTION:-hyprland}" == sway || "${COMPOSITOR_SELECTION:-hyprland}" == both ]]
}

is_hyprland_only_package() {
  case "${1:-}" in
    hyprland|hyprpaper|hypridle|hyprpicker|hyprsunset|xdg-desktop-portal-hyprland)
      return 0 ;;
    *) return 1 ;;
  esac
}

build_arch_picker_arrays() {
  ARCH_LABELS=()
  ARCH_VALUES=()
  ARCH_SELECTED_FLAGS=()
  ARCH_KINDS=()

  local group group_name packages pkg
  for pkg in "${OPTIONAL_ARCH_PACKAGES[@]}"; do
    ARCH_LABELS+=("${pkg}    ${COLOR_DIM}(optional)${COLOR_RESET}")
    ARCH_VALUES+=("${pkg}")
    ARCH_SELECTED_FLAGS+=("0")
    ARCH_KINDS+=("item")
  done

  while IFS= read -r group; do
    [[ -n "$group" ]] || continue
    IFS=':' read -r group_name packages <<< "$group"

    ARCH_LABELS+=("${group_name}")
    ARCH_VALUES+=("")
    ARCH_SELECTED_FLAGS+=("0")
    ARCH_KINDS+=("group")

    while IFS= read -r pkg; do
      [[ -n "$pkg" ]] || continue
      if ! compositor_has_hyprland && is_hyprland_only_package "$pkg"; then
        continue
      fi
      ARCH_LABELS+=("  ${pkg}")
      ARCH_VALUES+=("${pkg}")
      ARCH_SELECTED_FLAGS+=("1")
      ARCH_KINDS+=("item")
    done < <(split_pkg_words "$packages")
  done < <(printf '%s\n' "${PKG_GROUPS[@]}")
}

build_aur_picker_arrays() {
  AUR_LABELS=()
  AUR_VALUES=()
  AUR_SELECTED_FLAGS=()
  AUR_KINDS=()
  local pkg

  for pkg in "${OPTIONAL_AUR_PACKAGES[@]}"; do
    AUR_LABELS+=("${pkg}    ${COLOR_DIM}(optional)${COLOR_RESET}")
    AUR_VALUES+=("${pkg}")
    AUR_SELECTED_FLAGS+=("0")
    AUR_KINDS+=("item")
  done

  for pkg in "${PACKAGES_AUR[@]}"; do
    if ! compositor_has_hyprland && [[ "$pkg" == hyprmoncfg-bin ]]; then
      continue
    fi
    AUR_LABELS+=("${pkg}")
    AUR_VALUES+=("${pkg}")
    AUR_SELECTED_FLAGS+=("1")
    AUR_KINDS+=("item")
  done
}

build_flatpak_picker_arrays() {
  FLATPAK_LABELS=()
  FLATPAK_VALUES=()
  FLATPAK_SELECTED_FLAGS=()
  FLATPAK_KINDS=()
  local entry selected friendly appid
  for entry in "${FLATPAK_CATALOG[@]}"; do
    IFS='|' read -r selected friendly appid <<< "$entry"
    FLATPAK_LABELS+=("${friendly}    ${COLOR_DIM}${appid}${COLOR_RESET}")
    FLATPAK_VALUES+=("${friendly}|${appid}")
    FLATPAK_SELECTED_FLAGS+=("${selected}")
    FLATPAK_KINDS+=("item")
  done
}

sync_virt_manager_bundle_selection() {
  local trigger="$1" selected_value="$2" values_name="$3" selected_name="$4"
  [[ "$trigger" == virt-manager ]] || return 0

  local -n _values_ref="$values_name"
  local -n _selected_ref="$selected_name"
  local pkg i
  for pkg in "${VIRT_MANAGER_PACKAGES[@]}"; do
    for i in "${!_values_ref[@]}"; do
      if [[ "${_values_ref[i]}" == "$pkg" ]]; then
        _selected_ref[i]="$selected_value"
        break
      fi
    done
  done
}

group_item_bounds() {
  local group_index="$1"
  local -n _kinds_ref="$2"
  local -n _start_ref="$3"
  local -n _end_ref="$4"

  _start_ref=$((group_index + 1))
  _end_ref="${#_kinds_ref[@]}"

  local i
  for (( i = group_index + 1; i < ${#_kinds_ref[@]}; i++ )); do
    if [[ "${_kinds_ref[i]}" == "group" ]]; then
      _end_ref="$i"
      return 0
    fi
  done
}

group_selected_count() {
  local group_index="$1"
  local -n _selected_ref="$2"
  local -n _kinds_ref="$3"
  local start=0 end=0 i total=0 selected=0

  # Pass the caller-visible array name into group_item_bounds.
  # Passing _kinds_ref here makes group_item_bounds create a nameref to its own
  # local nameref name, which triggers Bash circular-name-reference errors.
  group_item_bounds "$group_index" "$3" start end
  for (( i = start; i < end; i++ )); do
    [[ "${_kinds_ref[i]}" == "item" ]] || continue
    ((total++)) || true
    if [[ "${_selected_ref[i]}" == "1" ]]; then
      ((selected++)) || true
    fi
  done

  printf '%s/%s' "$selected" "$total"
}

group_is_fully_selected() {
  local group_index="$1"
  local selected_name="$2"
  local kinds_name="$3"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  local -n _kinds_ref="$kinds_name"
  local start=0 end=0 i total=0 selected=0

  group_item_bounds "$group_index" "$kinds_name" start end
  for (( i = start; i < end; i++ )); do
    [[ "${_kinds_ref[i]}" == "item" ]] || continue
    ((total++)) || true
    if [[ "${_selected_ref[i]}" == "1" ]]; then
      ((selected++)) || true
    fi
  done

  (( total > 0 && selected == total ))
}

group_set_selection() {
  local group_index="$1"
  local selected_value="$2"
  local selected_name="$3"
  local kinds_name="$4"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  local -n _kinds_ref="$kinds_name"
  local start=0 end=0 i

  group_item_bounds "$group_index" "$kinds_name" start end
  for (( i = start; i < end; i++ )); do
    if [[ "${_kinds_ref[i]}" == "item" ]]; then
      _selected_ref[i]="$selected_value"
    fi
  done
}

edit_package_group() {
  local title="$1" group_index="$2"
  local labels_name="$3" values_name="$4" selected_name="$5" kinds_name="$6"
  local -n labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n selected_ref="$selected_name"
  local -n kinds_ref="$kinds_name"

  local start=0 end=0 index=0 filter="" key i shown_pos
  group_item_bounds "$group_index" "$kinds_name" start end

  while true; do
    local -a view_indices=()
    view_indices+=("-100")
    view_indices+=("-104")
    view_indices+=("-201")
    view_indices+=("-202")
    view_indices+=("-101")
    view_indices+=("-103")

    for (( i = start; i < end; i++ )); do
      [[ "${kinds_ref[i]}" == "item" ]] || continue
      if [[ -n "$filter" ]]; then
        local raw_label="${labels_ref[i]//$COLOR_DIM/}"
        raw_label="${raw_label//$COLOR_RESET/}"
        [[ "${raw_label,,}" == *"${filter,,}"* || "${values_ref[i],,}" == *"${filter,,}"* ]] || continue
      fi
      view_indices+=("$i")
    done

    (( index < 0 )) && index=0
    (( index >= ${#view_indices[@]} )) && index=$((${#view_indices[@]} - 1))

    local term_lines page_size total page_start end_pos count_text
    term_lines="$(tput lines 2>/dev/null || printf '30')"
    [[ "$term_lines" =~ ^[0-9]+$ ]] || term_lines=30
    page_size=$((term_lines - 9))
    (( page_size < 10 )) && page_size=10
    total="${#view_indices[@]}"
    page_start=$((index - page_size / 2))
    (( page_start < 0 )) && page_start=0
    if (( page_start + page_size > total )); then
      page_start=$((total - page_size))
      (( page_start < 0 )) && page_start=0
    fi
    end_pos=$((page_start + page_size))
    (( end_pos > total )) && end_pos=$total
    count_text="$(group_selected_count "$group_index" "$selected_name" "$kinds_name")"

    clear_screen
    printf '%s\n' "${COLOR_CYAN}${title}: ${labels_ref[group_index]}${COLOR_RESET}"
    printf '%s\n' "Selected: ${count_text}"
    [[ -n "$filter" ]] && printf '%s\n' "Filter: ${filter}"
    printf '%s\n\n' "Showing $((page_start + 1))-${end_pos} of ${total}"

    shown_pos="$page_start"
    while (( shown_pos < end_pos )); do
      i="${view_indices[shown_pos]}"
      local prefix="   "
      (( shown_pos == index )) && prefix="  >"
      case "$i" in
        -100) printf '%s [✓] Done editing category\n' "$prefix" ;;
        -104) printf '%s [<] Back to full list\n' "$prefix" ;;
        -201) printf '%s [✓] Select all in this category\n' "$prefix" ;;
        -202) printf '%s [ ] Clear all in this category\n' "$prefix" ;;
        -101) printf '%s [?] Search/filter category\n' "$prefix" ;;
        -103) printf '%s [x] Clear search/filter\n' "$prefix" ;;
        *)
          local mark='[ ]'
          [[ "${selected_ref[i]}" == "1" ]] && mark='[✓]'
          printf '%s %s %s\n' "$prefix" "$mark" "${labels_ref[i]}"
          ;;
      esac
      ((shown_pos++)) || true
    done

    printf '\n%s\n' "${COLOR_DIM}Space/Enter = activate/toggle, b = back, Up/Down = move${COLOR_RESET}"
    key="$(read_key || true)"
    case "$key" in
      $'\033[A')
        if (( index > 0 )); then
          ((index--)) || true
        else
          index=$((${#view_indices[@]} - 1))
        fi
        ;;
      $'\033[B')
        if (( index + 1 < ${#view_indices[@]} )); then
          ((index++)) || true
        else
          index=0
        fi
        ;;
      b|B)
        return 0
        ;;
      ' '|$'\n'|$'\r'|"")
        local selected_index="${view_indices[index]}"
        case "$selected_index" in
          -100|-104)
            return 0
            ;;
          -201)
            for (( i = start; i < end; i++ )); do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=1
            done
            ;;
          -202)
            for (( i = start; i < end; i++ )); do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=0
            done
            ;;
          -101)
            clear_screen
            filter="$(prompt_line "Search/filter category: ")"
            index=0
            ;;
          -103)
            filter=""
            index=0
            ;;
          *)
            if [[ "${selected_ref[selected_index]}" == "1" ]]; then
              selected_ref[selected_index]=0
            else
              selected_ref[selected_index]=1
            fi
            ;;
        esac
        ;;
    esac
  done
}


flatpak_picker_has_app() {
  local appid="$1" values_name="$2" selected_name="$3"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  local i existing_appid

  for i in "${!_values_ref[@]}"; do
    existing_appid="${_values_ref[i]#*|}"
    if [[ "$existing_appid" == "$appid" ]]; then
      _selected_ref[i]=1
      return 0
    fi
  done

  return 1
}

flatpak_picker_add_app() {
  local name="$1" appid="$2" labels_name="$3" values_name="$4" selected_name="$5" kinds_name="$6"
  # shellcheck disable=SC2178
  local -n _labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  # shellcheck disable=SC2178
  local -n _kinds_ref="$kinds_name"

  [[ -n "$appid" ]] || return 1
  [[ -n "$name" ]] || name="$appid"

  if flatpak_picker_has_app "$appid" "$values_name" "$selected_name"; then
    return 0
  fi

  _labels_ref+=("${name}    ${COLOR_DIM}${appid}${COLOR_RESET}")
  _values_ref+=("${name}|${appid}")
  _selected_ref+=("1")
  _kinds_ref+=("item")
}

api_search_tool_ready() {
  have python3 || have python || have curl
}

api_search_python_ready() {
  have python3 || have python
}

ensure_api_search_tool() {
  local purpose="${1:-search}"

  if api_search_tool_ready; then
    return 0
  fi

  if (( DRY_RUN == 1 )); then
    return 1
  fi

  if [[ "${EUID}" -ne 0 ]]; then
    return 1
  fi

  clear_screen
  printf '%s\n\n' "${COLOR_CYAN}Installing ${purpose} helper dependency...${COLOR_RESET}" >/dev/tty
  printf '%s\n' "Awtarchy needs python or curl to search online package indexes before the main install starts." >/dev/tty
  printf '%s\n\n' "Installing python, curl, and ca-certificates now." >/dev/tty

  pacman -S --needed --noconfirm python curl ca-certificates >/dev/tty
  api_search_tool_ready
}

ensure_python_api_search_tool() {
  local purpose="${1:-search}"

  if api_search_python_ready; then
    return 0
  fi

  if (( DRY_RUN == 1 )); then
    return 1
  fi

  if [[ "${EUID}" -ne 0 ]]; then
    return 1
  fi

  clear_screen
  printf '%s\n\n' "${COLOR_CYAN}Installing ${purpose} helper dependency...${COLOR_RESET}" >/dev/tty
  printf '%s\n' "Awtarchy needs python to query and parse online package indexes reliably." >/dev/tty
  printf '%s\n\n' "Installing python and ca-certificates now." >/dev/tty

  pacman -S --needed --noconfirm python ca-certificates >/dev/tty
  api_search_python_ready
}

ensure_aur_search_tool() {
  ensure_python_api_search_tool "AUR search"
}

ensure_flatpak_search_tool() {
  if have flatpak || api_search_tool_ready; then
    return 0
  fi
  ensure_api_search_tool "Flatpak search"
}

show_search_tool_missing() {
  local purpose="$1"
  clear_screen
  printf '%s\n\n' "${COLOR_YELLOW}${purpose} is unavailable.${COLOR_RESET}" >/dev/tty
  if (( DRY_RUN == 1 )); then
    printf '%s\n' "Dry-run mode does not install helper dependencies." >/dev/tty
    printf '%s\n' "Install python or curl first, or test this path during a live sudo install." >/dev/tty
  elif [[ "${EUID}" -ne 0 ]]; then
    printf '%s\n' "Run the installer with sudo so it can install python/curl for package search." >/dev/tty
  else
    printf '%s\n' "Could not install or find python/curl for package search." >/dev/tty
  fi
  printf '\n' >/dev/tty
  press_any_key
}

arch_repo_package_exists() {
  local pkg="$1"
  [[ -n "$pkg" ]] || return 1
  pacman -Si "$pkg" >/dev/null 2>&1
}

arch_picker_has_pkg() {
  local pkg="$1" values_name="$2" selected_name="$3"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  local i

  for i in "${!_values_ref[@]}"; do
    if [[ "${_values_ref[i]}" == "$pkg" ]]; then
      _selected_ref[i]=1
      return 0
    fi
  done

  return 1
}

arch_picker_add_pkg() {
  local pkg="$1" labels_name="$2" values_name="$3" selected_name="$4" kinds_name="$5"
  # shellcheck disable=SC2178
  local -n _labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  # shellcheck disable=SC2178
  local -n _kinds_ref="$kinds_name"

  [[ -n "$pkg" ]] || return 1

  if arch_picker_has_pkg "$pkg" "$values_name" "$selected_name"; then
    return 0
  fi

  _labels_ref+=("${pkg}")
  _values_ref+=("${pkg}")
  _selected_ref+=("1")
  _kinds_ref+=("item")
}

arch_search_append_result() {
  local pkg="$1" repo="$2" version="$3" description="$4" labels_name="$5" names_name="$6"
  # shellcheck disable=SC2178
  local -n _result_labels="$labels_name"
  # shellcheck disable=SC2178
  local -n _result_names="$names_name"
  local existing label

  [[ -n "$pkg" ]] || return 1
  for existing in "${_result_names[@]}"; do
    [[ "$existing" == "$pkg" ]] && return 0
  done

  label="$pkg"
  if [[ -n "$repo" || -n "$version" || -n "$description" ]]; then
    label+="    ${COLOR_DIM}"
    [[ -n "$repo" ]] && label+="${repo}"
    [[ -n "$version" ]] && label+=" ${version}"
    [[ -n "$description" ]] && label+=" - ${description}"
    label+="${COLOR_RESET}"
  fi

  _result_labels+=("$label")
  _result_names+=("$pkg")
}

arch_search_results() {
  local query="$1" labels_name="$2" names_name="$3"
  # shellcheck disable=SC2178
  local -n _result_labels="$labels_name"
  # shellcheck disable=SC2178
  local -n _result_names="$names_name"
  local pkg repo version description

  _result_labels=()
  _result_names=()

  [[ -n "$query" ]] || return 1

  # Prefer local pacman metadata on Arch systems.
  if have pacman; then
    while IFS=$'\t' read -r pkg repo version description _; do
      pkg="${pkg//$'\r'/}"
      repo="${repo//$'\r'/}"
      version="${version//$'\r'/}"
      description="${description//$'\r'/}"
      arch_search_append_result "$pkg" "$repo" "$version" "$description" "$labels_name" "$names_name"
    done < <(pacman -Si "$query" 2>/dev/null | awk -F ': *' '
      /^Repository/{repo=$2}
      /^Name/{name=$2}
      /^Version/{version=$2}
      /^Description/{desc=$2}
      END{if(name != "") print name "\t" repo "\t" version "\t" desc}
    ')

    while IFS=$'\t' read -r pkg repo version description _; do
      pkg="${pkg//$'\r'/}"
      repo="${repo//$'\r'/}"
      version="${version//$'\r'/}"
      description="${description//$'\r'/}"
      arch_search_append_result "$pkg" "$repo" "$version" "$description" "$labels_name" "$names_name"
      (( ${#_result_names[@]} >= 25 )) && break
    done < <(pacman -Ss "$query" 2>/dev/null | awk '
      /^[^[:space:]][^\/]+\/[^[:space:]]+/ {
        if (name != "") print name "\t" repo "\t" version "\t" desc
        split($1, parts, "/")
        repo=parts[1]
        name=parts[2]
        version=$2
        desc=""
        next
      }
      /^[[:space:]]/ {
        sub(/^[[:space:]]+/, "")
        desc=$0
        if (name != "") {
          print name "\t" repo "\t" version "\t" desc
          name=""; repo=""; version=""; desc=""
        }
      }
      END{if(name != "") print name "\t" repo "\t" version "\t" desc}
    ')
  fi

  # Fallback to Arch's package search JSON endpoint when pacman metadata is absent or stale.
  if (( ${#_result_names[@]} == 0 )) && api_search_tool_ready; then
    if have python3 || have python; then
      local pybin="python3"
      have python3 || pybin="python"
      while IFS=$'\t' read -r pkg repo version description _; do
        pkg="${pkg//$'\r'/}"
        repo="${repo//$'\r'/}"
        version="${version//$'\r'/}"
        description="${description//$'\r'/}"
        arch_search_append_result "$pkg" "$repo" "$version" "$description" "$labels_name" "$names_name"
      done < <("$pybin" - "$query" <<'PYARCH'
import json
import sys
import urllib.parse
import urllib.request

query = sys.argv[1]
urls = [
    "https://archlinux.org/packages/search/json/?" + urllib.parse.urlencode({"name": query}),
    "https://archlinux.org/packages/search/json/?" + urllib.parse.urlencode({"q": query}),
]
seen = set()
count = 0
for url in urls:
    request = urllib.request.Request(url, headers={"User-Agent": "awtarchy-installer"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.load(response)
    except Exception:
        continue
    rows = data.get("results", []) if isinstance(data, dict) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("pkgname") or row.get("name") or ""
        if not name or name in seen:
            continue
        seen.add(name)
        repo = row.get("repo") or row.get("repo_name") or ""
        version = row.get("pkgver") or row.get("version") or ""
        rel = row.get("pkgrel") or ""
        if version and rel:
            version = f"{version}-{rel}"
        desc = row.get("pkgdesc") or row.get("description") or ""
        print(f"{name}\t{repo}\t{version}\t{desc}")
        count += 1
        if count >= 25:
            raise SystemExit(0)
PYARCH
)
    elif have curl; then
      while IFS=$'\t' read -r pkg repo version description _; do
        pkg="${pkg//$'\r'/}"
        repo="${repo//$'\r'/}"
        version="${version//$'\r'/}"
        description="${description//$'\r'/}"
        arch_search_append_result "$pkg" "$repo" "$version" "$description" "$labels_name" "$names_name"
      done < <(
        curl -fsSL --max-time 10 --get --data-urlencode "q=${query}" 'https://archlinux.org/packages/search/json/' 2>/dev/null \
        | tr '{' '\n' \
        | sed -nE 's/.*"pkgname"[[:space:]]*:[[:space:]]*"([^"]+)".*"repo"[[:space:]]*:[[:space:]]*"([^"]+)".*"pkgver"[[:space:]]*:[[:space:]]*"([^"]+)".*"pkgdesc"[[:space:]]*:[[:space:]]*"([^"]*)".*/\1\t\2\t\3\t\4/p' \
        | awk -F '\t' '$1 != "" && !seen[$1]++ {print}' \
        | head -25
      )
    fi
  fi

  (( ${#_result_names[@]} > 0 ))
}

arch_search_add_menu() {
  local labels_name="$1" values_name="$2" selected_name="$3" kinds_name="$4"
  local query choice i
  local -a result_labels=()
  local -a result_names=()
  local -a menu_items=()

  while true; do
    clear_screen
    query="$(prompt_line "Search Arch repo package name: ")"
    [[ -z "$query" ]] && return 1

    if ! arch_search_results "$query" result_labels result_names; then
      if ! have pacman && ! ensure_api_search_tool "Arch repo search"; then
        show_search_tool_missing "Arch repo search"
        continue
      fi
      arch_search_results "$query" result_labels result_names || true
    fi

    if (( ${#result_names[@]} == 0 )); then
      clear_screen
      printf '%s\n\n' "${COLOR_YELLOW}No Arch repo search results found.${COLOR_RESET}" >/dev/tty
      printf '%s\n' "Try a different package name. Arch repo packages must exist in enabled pacman repositories or Arch package search." >/dev/tty
      printf '\n' >/dev/tty
      press_any_key
      continue
    fi

    menu_items=()
    for i in "${!result_labels[@]}"; do
      menu_items+=("${result_labels[i]}")
    done
    menu_items+=("Search again")
    menu_items+=("Back")

    choice="$(single_select_menu "Arch repo search: ${query}" 0 "${menu_items[@]}")" || continue
    if (( choice < ${#result_names[@]} )); then
      arch_picker_add_pkg "${result_names[choice]}" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
      return 0
    fi

    if (( choice == ${#result_names[@]} )); then
      continue
    fi
    return 1
  done
}

flatpak_search_results() {
  local query="$1" labels_name="$2" names_name="$3" ids_name="$4"
  # shellcheck disable=SC2178
  local -n _result_labels="$labels_name"
  # shellcheck disable=SC2178
  local -n _result_names="$names_name"
  # shellcheck disable=SC2178
  local -n _result_ids="$ids_name"
  local appid name description line_count=0

  _result_labels=()
  _result_names=()
  _result_ids=()

  [[ -n "$query" ]] || return 1

  # Prefer local Flatpak metadata when available.
  if have flatpak; then
    while IFS=$'\t' read -r appid name description _; do
      appid="${appid//$'\r'/}"
      name="${name//$'\r'/}"
      description="${description//$'\r'/}"

      [[ -n "$appid" ]] || continue
      [[ "$appid" == "Application ID" || "$appid" == "Application" ]] && continue
      [[ "$appid" == *.* ]] || continue
      [[ -n "$name" ]] || name="$appid"

      if [[ -n "$description" ]]; then
        _result_labels+=("${name}    ${COLOR_DIM}${appid} - ${description}${COLOR_RESET}")
      else
        _result_labels+=("${name}    ${COLOR_DIM}${appid}${COLOR_RESET}")
      fi
      _result_names+=("$name")
      _result_ids+=("$appid")

      ((line_count++)) || true
      (( line_count >= 25 )) && break
    done < <(flatpak search --columns=application,name,description "$query" 2>/dev/null || true)
  fi

  # Fresh installs may not have flatpak yet. Use Flathub's API directly.
  if (( ${#_result_ids[@]} == 0 )) && { have python3 || have python; }; then
    local pybin="python3"
    have python3 || pybin="python"
    while IFS=$'\t' read -r appid name description _; do
      appid="${appid//$'\r'/}"
      name="${name//$'\r'/}"
      description="${description//$'\r'/}"

      [[ -n "$appid" ]] || continue
      [[ "$appid" == *.* ]] || continue
      [[ -n "$name" ]] || name="$appid"

      if [[ -n "$description" ]]; then
        _result_labels+=("${name}    ${COLOR_DIM}${appid} - ${description}${COLOR_RESET}")
      else
        _result_labels+=("${name}    ${COLOR_DIM}${appid}${COLOR_RESET}")
      fi
      _result_names+=("$name")
      _result_ids+=("$appid")
    done < <("$pybin" - "$query" <<'PYFLATHUB'
import json
import sys
import urllib.request

query = sys.argv[1]
payload = json.dumps({"query": query, "filters": []}).encode("utf-8")
request = urllib.request.Request(
    "https://flathub.org/api/v2/search",
    data=payload,
    headers={
        "Content-Type": "application/json",
        "User-Agent": "awtarchy-installer",
    },
    method="POST",
)

try:
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.load(response)
except Exception:
    sys.exit(0)

if isinstance(data, list):
    rows = data
elif isinstance(data, dict):
    rows = data.get("hits") or data.get("results") or data.get("apps") or data.get("data") or []
else:
    rows = []

count = 0
for row in rows:
    if not isinstance(row, dict):
        continue
    appid = row.get("flatpakAppId") or row.get("id") or row.get("app_id") or row.get("appId") or row.get("application")
    name = row.get("name") or row.get("title") or appid
    description = row.get("summary") or row.get("description") or row.get("developerName") or ""
    if not appid or "." not in appid:
        continue
    print(f"{appid}\t{name}\t{description}")
    count += 1
    if count >= 25:
        break
PYFLATHUB
)
  fi

  if (( ${#_result_ids[@]} == 0 )) && have curl; then
    local escaped_query
    escaped_query="${query//\\/\\\\}"
    escaped_query="${escaped_query//\"/\\\"}"
    while IFS=$'\t' read -r appid name description _; do
      appid="${appid//$'\r'/}"
      name="${name//$'\r'/}"
      description="${description//$'\r'/}"

      [[ -n "$appid" ]] || continue
      [[ "$appid" == *.* ]] || continue
      [[ -n "$name" ]] || name="$appid"

      if [[ -n "$description" ]]; then
        _result_labels+=("${name}    ${COLOR_DIM}${appid} - ${description}${COLOR_RESET}")
      else
        _result_labels+=("${name}    ${COLOR_DIM}${appid}${COLOR_RESET}")
      fi
      _result_names+=("$name")
      _result_ids+=("$appid")
    done < <(
      curl -fsSL --max-time 10 \
        -X POST 'https://flathub.org/api/v2/search' \
        -H 'Content-Type: application/json' \
        -H 'User-Agent: awtarchy-installer' \
        --data-raw "{\"query\":\"${escaped_query}\",\"filters\":[]}" 2>/dev/null \
      | tr '{' '\n' \
      | sed -nE '
          s/.*"(flatpakAppId|id|app_id|appId|application)"[[:space:]]*:[[:space:]]*"([^"]+)".*"(name|title)"[[:space:]]*:[[:space:]]*"([^"]*)".*/\2\t\4\t/p
          s/.*"(name|title)"[[:space:]]*:[[:space:]]*"([^"]*)".*"(flatpakAppId|id|app_id|appId|application)"[[:space:]]*:[[:space:]]*"([^"]+)".*/\4\t\2\t/p
        ' \
      | awk -F '\t' '$1 ~ /\./ && !seen[$1]++ {print}' \
      | head -25
    )
  fi

  (( ${#_result_ids[@]} > 0 ))
}

flatpak_app_lookup_name() {
  local appid="$1" out_name_ref="$2"
  # shellcheck disable=SC2178
  local -n _out_name_ref="$out_name_ref"
  local -a result_labels=()
  local -a result_names=()
  local -a result_ids=()
  local i

  _out_name_ref=""
  [[ -n "$appid" && "$appid" == *.* ]] || return 1

  if ! ensure_flatpak_search_tool; then
    return 2
  fi

  flatpak_search_results "$appid" result_labels result_names result_ids || return 1
  for i in "${!result_ids[@]}"; do
    if [[ "${result_ids[i]}" == "$appid" ]]; then
      _out_name_ref="${result_names[i]}"
      [[ -n "$_out_name_ref" ]] || _out_name_ref="$appid"
      return 0
    fi
  done

  return 1
}

flatpak_manual_add_app() {
  local labels_name="$1" values_name="$2" selected_name="$3" kinds_name="$4"
  local appid name lookup_name rc

  clear_screen
  appid="$(prompt_line "Enter full Flathub app ID, example com.github.tchx84.Flatseal: ")"
  [[ -z "$appid" ]] && return 1

  lookup_name=""
  if flatpak_app_lookup_name "$appid" lookup_name; then
    name="$lookup_name"
  else
    rc=$?
    if (( rc == 2 )); then
      show_search_tool_missing "Flatpak app validation"
    else
      clear_screen
      printf '%s\n\n' "${COLOR_YELLOW}Flathub app ID not found: ${appid}${COLOR_RESET}" >/dev/tty
      printf '%s\n' "Manual Flatpak entries must be confirmed against Flathub before being added." >/dev/tty
      printf '%s\n' "Use Search Flathub by app name if you are not sure of the exact app ID." >/dev/tty
      printf '\n' >/dev/tty
      press_any_key
    fi
    return 1
  fi

  flatpak_picker_add_app "$name" "$appid" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
}

flatpak_search_add_menu() {
  local labels_name="$1" values_name="$2" selected_name="$3" kinds_name="$4"
  local query choice i
  local -a result_labels=()
  local -a result_names=()
  local -a result_ids=()
  local -a menu_items=()

  while true; do
    clear_screen
    query="$(prompt_line "Search Flathub app name or app ID: ")"
    [[ -z "$query" ]] && return 1

    if ! ensure_flatpak_search_tool; then
      show_search_tool_missing "Flatpak search"
      continue
    fi

    if ! flatpak_search_results "$query" result_labels result_names result_ids; then
      clear_screen
      printf '%s\n\n' "${COLOR_YELLOW}No Flatpak search results found.${COLOR_RESET}" >/dev/tty
      printf '%s\n' "Try a different app name or app ID. Flatpak apps must be selected from confirmed Flathub results." >/dev/tty
      printf '\n' >/dev/tty
      press_any_key
      continue
    fi

    menu_items=()
    for i in "${!result_labels[@]}"; do
      menu_items+=("${result_labels[i]}")
    done
    menu_items+=("Search again")
    menu_items+=("Back")

    choice="$(single_select_menu "Flathub search: ${query}" 0 "${menu_items[@]}")" || continue
    if (( choice < ${#result_ids[@]} )); then
      flatpak_picker_add_app "${result_names[choice]}" "${result_ids[choice]}" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
      return 0
    fi

    if (( choice == ${#result_ids[@]} )); then
      continue
    fi
    return 1
  done
}

aur_picker_has_pkg() {
  local pkg="$1" values_name="$2" selected_name="$3"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  local i

  for i in "${!_values_ref[@]}"; do
    if [[ "${_values_ref[i]}" == "$pkg" ]]; then
      _selected_ref[i]=1
      return 0
    fi
  done

  return 1
}

aur_picker_add_pkg() {
  local pkg="$1" labels_name="$2" values_name="$3" selected_name="$4" kinds_name="$5"
  # shellcheck disable=SC2178
  local -n _labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  # shellcheck disable=SC2178
  local -n _kinds_ref="$kinds_name"

  [[ -n "$pkg" ]] || return 1

  if aur_picker_has_pkg "$pkg" "$values_name" "$selected_name"; then
    return 0
  fi

  _labels_ref+=("$pkg")
  _values_ref+=("$pkg")
  _selected_ref+=("1")
  _kinds_ref+=("item")
}

aur_search_append_result() {
  local pkg="$1" description="$2" votes="$3" popularity="$4" labels_name="$5" names_name="$6"
  # shellcheck disable=SC2178
  local -n _result_labels="$labels_name"
  # shellcheck disable=SC2178
  local -n _result_names="$names_name"
  local existing

  [[ -n "$pkg" ]] || return 1
  for existing in "${_result_names[@]}"; do
    [[ "$existing" == "$pkg" ]] && return 0
  done

  if [[ -n "$description" ]]; then
    _result_labels+=("${pkg}    ${COLOR_DIM}${description} | votes: ${votes:-0} | pop: ${popularity:-0}${COLOR_RESET}")
  else
    _result_labels+=("${pkg}    ${COLOR_DIM}votes: ${votes:-0} | pop: ${popularity:-0}${COLOR_RESET}")
  fi
  _result_names+=("$pkg")
}

aur_search_results() {
  local query="$1" labels_name="$2" names_name="$3"
  # shellcheck disable=SC2178
  local -n _result_labels="$labels_name"
  # shellcheck disable=SC2178
  local -n _result_names="$names_name"
  local pkg description votes popularity

  _result_labels=()
  _result_names=()

  [[ -n "$query" ]] || return 1

  # Query the AUR RPC directly. Exact package info is checked first so exact
  # packages still show up even when the broader search endpoint misses them.
  if have python3 || have python; then
    local pybin="python3"
    have python3 || pybin="python"
    while IFS=$'\t' read -r pkg description votes popularity _; do
      pkg="${pkg//$'\r'/}"
      description="${description//$'\r'/}"
      votes="${votes//$'\r'/}"
      popularity="${popularity//$'\r'/}"
      aur_search_append_result "$pkg" "$description" "$votes" "$popularity" "$labels_name" "$names_name"
    done < <("$pybin" - "$query" <<'PYAUR'
import json
import sys
import urllib.parse
import urllib.request

query = sys.argv[1]
seen = set()

def fetch_url(url):
    request = urllib.request.Request(url, headers={"User-Agent": "awtarchy-installer"})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            data = json.load(response)
    except Exception:
        return []
    return data.get("results", []) if isinstance(data, dict) else []

base = "https://aur.archlinux.org/rpc/v5"
rows = []
# Exact lookup first.
rows.extend(fetch_url(base + "/info?" + urllib.parse.urlencode({"arg[]": [query]}, doseq=True)))
# Then normal name/description search for close matches.
rows.extend(fetch_url(base + "/search/" + urllib.parse.quote(query, safe="") + "?by=name-desc"))

count = 0
for row in rows:
    if not isinstance(row, dict):
        continue
    name = row.get("Name") or ""
    if not name or name in seen:
        continue
    seen.add(name)
    desc = row.get("Description") or ""
    votes = row.get("NumVotes") or 0
    pop = row.get("Popularity") or 0
    print(f"{name}\t{desc}\t{votes}\t{pop}")
    count += 1
    if count >= 25:
        break
PYAUR
)
  fi

  (( ${#_result_names[@]} > 0 ))
}

aur_package_exists() {
  local pkg="$1"
  [[ -n "$pkg" ]] || return 1

  if ! ensure_aur_search_tool; then
    return 2
  fi

  if have python3 || have python; then
    local pybin="python3"
    have python3 || pybin="python"
    "$pybin" - "$pkg" <<'PYAURINFO'
import json
import sys
import urllib.parse
import urllib.request

pkg = sys.argv[1]
url = "https://aur.archlinux.org/rpc/v5/info?" + urllib.parse.urlencode({"arg[]": [pkg]}, doseq=True)
request = urllib.request.Request(url, headers={"User-Agent": "awtarchy-installer"})

try:
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.load(response)
except Exception:
    sys.exit(1)

rows = data.get("results", []) if isinstance(data, dict) else []
for row in rows:
    if isinstance(row, dict) and row.get("Name") == pkg:
        sys.exit(0)
sys.exit(1)
PYAURINFO
    return $?
  fi

  return 2
}

aur_manual_add_pkg() {
  local labels_name="$1" values_name="$2" selected_name="$3" kinds_name="$4"
  local pkg rc

  clear_screen
  pkg="$(prompt_line "Enter AUR package name: ")"
  [[ -z "$pkg" ]] && return 1

  if aur_package_exists "$pkg"; then
    aur_picker_add_pkg "$pkg" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
    return 0
  fi

  rc=$?
  if (( rc == 2 )); then
    show_search_tool_missing "AUR package validation"
  else
    clear_screen
    printf '%s\n\n' "${COLOR_YELLOW}AUR package not found: ${pkg}${COLOR_RESET}" >/dev/tty
    printf '%s\n' "Manual AUR entries must be confirmed against the AUR RPC before being added." >/dev/tty
    printf '%s\n' "Use Search AUR by name/description if you are not sure of the exact package name." >/dev/tty
    printf '\n' >/dev/tty
    press_any_key
  fi

  return 1
}

aur_search_add_menu() {
  local labels_name="$1" values_name="$2" selected_name="$3" kinds_name="$4"
  local query choice i
  local -a result_labels=()
  local -a result_names=()
  local -a menu_items=()

  while true; do
    clear_screen
    query="$(prompt_line "Search AUR package name: ")"
    [[ -z "$query" ]] && return 1

    if ! ensure_aur_search_tool; then
      show_search_tool_missing "AUR search"
      continue
    fi

    if ! aur_search_results "$query" result_labels result_names; then
      clear_screen
      printf '%s\n\n' "${COLOR_YELLOW}No AUR search results found.${COLOR_RESET}" >/dev/tty
      printf '%s\n' "Try a different package name. AUR packages must be selected from confirmed AUR RPC results." >/dev/tty
      printf '\n' >/dev/tty
      press_any_key
      continue
    fi

    menu_items=()
    for i in "${!result_labels[@]}"; do
      menu_items+=("${result_labels[i]}")
    done
    menu_items+=("Search again")
    menu_items+=("Back")

    choice="$(single_select_menu "AUR search: ${query}" 0 "${menu_items[@]}")" || continue
    if (( choice < ${#result_names[@]} )); then
      aur_picker_add_pkg "${result_names[choice]}" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
      return 0
    fi

    if (( choice == ${#result_names[@]} )); then
      continue
    fi
    return 1
  done
}


add_custom_picker_item() {
  local type="$1" labels_name="$2" values_name="$3" selected_name="$4" kinds_name="$5"
  # shellcheck disable=SC2178
  local -n _labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n _values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n _selected_ref="$selected_name"
  # shellcheck disable=SC2178
  local -n _kinds_ref="$kinds_name"
  local custom

  if [[ "$type" == "Flatpak app ID" ]]; then
    flatpak_search_add_menu "$labels_name" "$values_name" "$selected_name" "$kinds_name"
    return $?
  fi

  if [[ "$type" == "AUR package" ]]; then
    aur_search_add_menu "$labels_name" "$values_name" "$selected_name" "$kinds_name"
    return $?
  fi

  if [[ "$type" == "Arch package" ]]; then
    arch_search_add_menu "$labels_name" "$values_name" "$selected_name" "$kinds_name"
    return $?
  fi

  clear_screen
  custom="$(prompt_line "Enter ${type}: ")"
  [[ -z "$custom" ]] && return 1
  _labels_ref+=("${custom}")
  _values_ref+=("${custom}")
  _selected_ref+=("1")
  _kinds_ref+=("item")
}


package_picker() {
  local title="$1" type="$2"
  local labels_name="$3" values_name="$4" selected_name="$5" kinds_name="$6"
  local -n labels_ref="$labels_name"
  # shellcheck disable=SC2178
  local -n values_ref="$values_name"
  # shellcheck disable=SC2178
  local -n selected_ref="$selected_name"
  local -n kinds_ref="$kinds_name"
  local index=0 filter="" key i shown_pos

  while true; do
    local -a view_indices=()
    view_indices+=("-100")
    view_indices+=("-104")
    view_indices+=("-201")
    view_indices+=("-202")
    view_indices+=("-101")
    view_indices+=("-102")
    view_indices+=("-103")

    for i in "${!labels_ref[@]}"; do
      # Keep the Arch package overview fast: show category rows only.
      # Individual default packages are edited inside a category screen.
      if [[ "$type" == "Arch package" && "${kinds_ref[$i]}" == "item" && "${labels_ref[$i]}" == "  "* ]]; then
        continue
      fi
      if [[ -n "$filter" ]]; then
        local raw_label="${labels_ref[$i]//$COLOR_DIM/}"
        raw_label="${raw_label//$COLOR_RESET/}"
        [[ "${raw_label,,}" == *"${filter,,}"* || "${values_ref[$i],,}" == *"${filter,,}"* ]] || continue
      fi
      view_indices+=("$i")
    done

    (( index < 0 )) && index=0
    (( index >= ${#view_indices[@]} )) && index=$((${#view_indices[@]} - 1))

    local term_lines page_size total start end_pos
    term_lines="$(tput lines 2>/dev/null || printf '30')"
    [[ "$term_lines" =~ ^[0-9]+$ ]] || term_lines=30
    page_size=$((term_lines - 8))
    (( page_size < 10 )) && page_size=10
    total="${#view_indices[@]}"
    start=$((index - page_size / 2))
    (( start < 0 )) && start=0
    if (( start + page_size > total )); then
      start=$((total - page_size))
      (( start < 0 )) && start=0
    fi
    end_pos=$((start + page_size))
    (( end_pos > total )) && end_pos=$total

    clear_screen
    printf '%s\n' "${COLOR_CYAN}${title}${COLOR_RESET}"
    [[ -n "$filter" ]] && printf '%s\n' "Filter: ${filter}"
    printf '%s\n\n' "Showing $((start + 1))-${end_pos} of ${total}"

    shown_pos="$start"
    while (( shown_pos < end_pos )); do
      i="${view_indices[$shown_pos]}"
      local prefix="   "
      (( shown_pos == index )) && prefix="  >"
      case "$i" in
        -100) printf '%s [✓] Done with this list\n' "$prefix" ;;
        -104) printf '%s [<] Back\n' "$prefix" ;;
        -201) printf '%s [✓] Select all in this list\n' "$prefix" ;;
        -202) printf '%s [ ] Clear all in this list\n' "$prefix" ;;
        -101) printf '%s [?] Search/filter list\n' "$prefix" ;;
        -102) if [[ "$type" == "Flatpak app ID" ]]; then
          printf '%s [+] Search/add Flatpak app\n' "$prefix"
        elif [[ "$type" == "AUR package" ]]; then
          printf '%s [+] Search/add AUR package\n' "$prefix"
        elif [[ "$type" == "Arch package" ]]; then
          printf '%s [+] Add verified Arch package\n' "$prefix"
        else
          printf '%s [+] Add custom %s\n' "$prefix" "$type"
        fi
        ;;
        -103) printf '%s [x] Clear search/filter\n' "$prefix" ;;
        *)
          if [[ "${kinds_ref[$i]}" == "group" ]]; then
            if [[ "$type" == "Arch package" ]]; then
              local count_text
              count_text="$(group_selected_count "$i" "$selected_name" "$kinds_name")"
              printf '%s %s%s%s %s[%s selected]%s %s(e = edit)%s\n' "$prefix" "$COLOR_MAGENTA" "${labels_ref[$i]}" "$COLOR_RESET" "$COLOR_DIM" "$count_text" "$COLOR_RESET" "$COLOR_DIM" "$COLOR_RESET"
            else
              printf '%s %s%s%s\n' "$prefix" "$COLOR_MAGENTA" "${labels_ref[$i]}" "$COLOR_RESET"
            fi
          else
            local mark='[ ]'
            [[ "${selected_ref[$i]}" == "1" ]] && mark='[✓]'
            printf '%s %s %s\n' "$prefix" "$mark" "${labels_ref[$i]}"
          fi
          ;;
      esac
      ((shown_pos++)) || true
    done

    if [[ "$type" == "Arch package" ]]; then
      printf '\n%s\n' "${COLOR_DIM}Enter/e = edit category, Space = select/clear category, b = back, Up/Down = move${COLOR_RESET}"
    elif [[ "$type" == "Flatpak app ID" ]]; then
      printf '\n%s\n' "${COLOR_DIM}Space/Enter = activate/toggle/search, b = back, Up/Down = move${COLOR_RESET}"
    else
      printf '\n%s\n' "${COLOR_DIM}Space/Enter = activate/toggle, b = back, Up/Down = move${COLOR_RESET}"
    fi
    key="$(read_key || true)"
    case "$key" in
      $'\033[A')
        if (( index > 0 )); then
          ((index--)) || true
        else
          index=$((${#view_indices[@]} - 1))
        fi
        ;;
      $'\033[B')
        if (( index + 1 < ${#view_indices[@]} )); then
          ((index++)) || true
        else
          index=0
        fi
        ;;
      e|E)
        local selected_index="${view_indices[$index]}"
        if [[ "$selected_index" != -* && "${kinds_ref[$selected_index]}" == "group" ]]; then
          edit_package_group "$title" "$selected_index" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
        fi
        ;;
      ' ')
        local selected_index="${view_indices[$index]}"
        case "$selected_index" in
          -100)
            return 0
            ;;
          -104)
            return 2
            ;;
          -201)
            for i in "${!kinds_ref[@]}"; do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=1
            done
            ;;
          -202)
            for i in "${!kinds_ref[@]}"; do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=0
            done
            ;;
          -101)
            clear_screen
            filter="$(prompt_line "Search/filter ${type}: ")"
            index=0
            ;;
          -102)
            if add_custom_picker_item "$type" "$labels_name" "$values_name" "$selected_name" "$kinds_name"; then
              filter=""
              index=$((${#labels_ref[@]} + 4))
            fi
            ;;
          -103)
            filter=""
            index=0
            ;;
          *)
            if [[ "${kinds_ref[$selected_index]}" == "group" ]]; then
              if group_is_fully_selected "$selected_index" "$selected_name" "$kinds_name"; then
                group_set_selection "$selected_index" 0 "$selected_name" "$kinds_name"
              else
                group_set_selection "$selected_index" 1 "$selected_name" "$kinds_name"
              fi
            elif [[ "${kinds_ref[$selected_index]}" == "item" ]]; then
              if [[ "${selected_ref[selected_index]}" == "1" ]]; then
                selected_ref[selected_index]=0
              else
                selected_ref[selected_index]=1
              fi
              sync_virt_manager_bundle_selection                 "${values_ref[selected_index]}" "${selected_ref[selected_index]}"                 "$values_name" "$selected_name"
            fi
            ;;
        esac
        ;;
      $'\n'|$'\r'|"")
        local selected_index="${view_indices[$index]}"
        case "$selected_index" in
          -100)
            return 0
            ;;
          -104)
            return 2
            ;;
          -201)
            for i in "${!kinds_ref[@]}"; do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=1
            done
            ;;
          -202)
            for i in "${!kinds_ref[@]}"; do
              [[ "${kinds_ref[i]}" == "item" ]] && selected_ref[i]=0
            done
            ;;
          -101)
            clear_screen
            filter="$(prompt_line "Search/filter ${type}: ")"
            index=0
            ;;
          -102)
            if add_custom_picker_item "$type" "$labels_name" "$values_name" "$selected_name" "$kinds_name"; then
              filter=""
              index=$((${#labels_ref[@]} + 4))
            fi
            ;;
          -103)
            filter=""
            index=0
            ;;
          *)
            if [[ "${kinds_ref[$selected_index]}" == "group" ]]; then
              edit_package_group "$title" "$selected_index" "$labels_name" "$values_name" "$selected_name" "$kinds_name"
            elif [[ "${kinds_ref[$selected_index]}" == "item" ]]; then
              if [[ "${selected_ref[selected_index]}" == "1" ]]; then
                selected_ref[selected_index]=0
              else
                selected_ref[selected_index]=1
              fi
              sync_virt_manager_bundle_selection                 "${values_ref[selected_index]}" "${selected_ref[selected_index]}"                 "$values_name" "$selected_name"
            fi
            ;;
        esac
        ;;
      b|B) return 2 ;;
    esac
  done
}

collect_selected_items() {
  # shellcheck disable=SC2178
  local -n values_ref="$1"
  # shellcheck disable=SC2178
  local -n selected_ref="$2"
  # shellcheck disable=SC2178
  local -n kinds_ref="$3"
  local -n out_ref="$4"
  out_ref=()
  local i
  for i in "${!values_ref[@]}"; do
    [[ "${kinds_ref[$i]}" == "item" ]] || continue
    [[ "${selected_ref[$i]}" == "1" ]] || continue
    out_ref+=("${values_ref[$i]}")
  done
}

print_dry_run_list() {
  local title="$1"
  shift || true

  printf '\n%s\n' "${COLOR_CYAN}${title}${COLOR_RESET}"
  if (( $# == 0 )); then
    printf '  - none\n'
    return 0
  fi

  local item
  for item in "$@"; do
    printf '  - %s\n' "$item"
  done
}

print_install_dry_run_plan() {
  print_install_review
  printf '\n%s\n' "${COLOR_GREEN}Dry-run complete. No changes were made.${COLOR_RESET}"
}

# ──────────────────────────────────────────────────────────────────────────────
# Up-front install questionnaire
# ──────────────────────────────────────────────────────────────────────────────
print_install_review() {
  local mode_label="LIVE INSTALL"
  local system_type="desktop"
  local gpu_enabled="no"
  local ly_enabled="no"
  local pam_enabled="no"
  local mic_suppression_enabled="no"
  local reboot_label="yes"

  (( DRY_RUN == 1 )) && mode_label="DRY-RUN"
  [[ "$IS_LAPTOP" == true ]] && system_type="laptop"
  [[ "$INSTALL_GPU" == 1 ]] && gpu_enabled="yes"
  [[ "$INSTALL_LY" == 1 ]] && ly_enabled="yes"
  [[ "$ENABLE_KEYRING_PAM" == 1 ]] && pam_enabled="yes"
  [[ "$ENABLE_MIC_SUPPRESSION" == 1 ]] && mic_suppression_enabled="yes (mono)"
  (( NO_REBOOT == 1 || DRY_RUN == 1 )) && reboot_label="no"

  clear_screen
  printf '%s\n\n' "${COLOR_CYAN}Awtarchy ${mode_label} review${COLOR_RESET}"
  printf 'Target user: %s\n' "$TARGET_USER"
  printf 'Home dir: %s\n' "$HOME_DIR"
  printf 'Repo dir: %s\n' "$REPO_DIR"
  printf 'System type: %s\n' "$system_type"
  printf 'Virtual machine/container detected: %s\n' "$IS_VM"
  printf 'Arch packages: %s\n' "${#ARCH_SELECTED[@]}"
  if compositor_has_sway; then
    printf 'Required Arch compositor: sway (official repository)\n'
  else
    printf 'Required AUR dependencies: %s\n' "${#REQUIRED_AUR_PACKAGES[@]}"
  fi
  printf 'Selected AUR packages: %s\n' "${#AUR_SELECTED[@]}"
  printf 'Flatpak apps: %s\n' "${#FLATPAK_SELECTED_IDS[@]}"
  printf 'GPU dependencies: %s\n' "$gpu_enabled"
  printf 'Ly tty2: %s\n' "$ly_enabled"
  printf 'Wayland compositor: %s\n' "$COMPOSITOR_SELECTION"
  printf 'PAM keyring: %s\n' "$pam_enabled"
  printf 'Microphone noise suppression: %s\n' "$mic_suppression_enabled"
  printf 'Reboot at end: %s\n' "$reboot_label"

  printf '\n%s\n' "${COLOR_CYAN}Planned stages${COLOR_RESET}"
  printf '  - Check disk space and install bootstrap packages\n'
  if compositor_has_sway; then printf '  - Install Sway from official Arch packages\n'; fi
  printf '  - Clone/update ~/awtarchy if missing\n'
  if (( INSTALL_ARCH == 1 )); then printf '  - Install selected Arch repo packages\n'; else printf '  - Skip additional Arch repo packages\n'; fi
  printf '  - Always ensure the selected compositor, Quickshell and Foot\n'
  printf '  - Install required AUR feature dependencies\n'
  if (( INSTALL_AUR == 1 )); then printf '  - Install selected additional AUR packages\n'; else printf '  - Skip additional AUR packages\n'; fi
  if (( INSTALL_FLATPAK == 1 )); then printf '  - Install selected Flatpak apps\n'; else printf '  - Skip Flatpak apps\n'; fi
  if [[ "$INSTALL_GPU" == 1 && "$IS_VM" == false ]]; then printf '  - Run GPU dependency automation\n'; else printf '  - Skip GPU dependency automation\n'; fi
  printf '  - Install/update Micro themes\n'
  if (( ENABLE_KEYRING_PAM == 1 )); then printf '  - Enable GNOME Keyring PAM integration\n'; else printf '  - Skip GNOME Keyring PAM integration\n'; fi
  if (( INSTALL_LY == 1 )); then printf '  - Enable Ly on tty2 for next boot only\n'; else printf '  - Skip Ly\n'; fi
  if (( ENABLE_MIC_SUPPRESSION == 1 )); then printf '  - Configure optional RNNoise microphone suppression (mono)\n'; else printf '  - Skip microphone noise suppression\n'; fi
  printf '  - Copy awtarchy-managed config files into %s/.config\n' "$HOME_DIR"
  printf '  - Apply Awtarchy desktop defaults\n'
  printf '  - Repair ownership and permissions\n'

  if (( INSTALL_ARCH == 1 )); then print_dry_run_list "Arch repo packages (${#ARCH_SELECTED[@]})" "${ARCH_SELECTED[@]}"; fi
  print_dry_run_list "Required AUR dependencies (${#REQUIRED_AUR_PACKAGES[@]})" "${REQUIRED_AUR_PACKAGES[@]}"
  if (( INSTALL_AUR == 1 )); then print_dry_run_list "Selected AUR packages (${#AUR_SELECTED[@]})" "${AUR_SELECTED[@]}"; fi
  if (( INSTALL_FLATPAK == 1 )); then print_dry_run_list "Flatpak apps (${#FLATPAK_SELECTED_IDS[@]})" "${FLATPAK_SELECTED_IDS[@]}"; fi
}

confirm_install_review() {
  local title action choice
  if (( DRY_RUN == 1 )); then
    action="Print dry-run plan"
  else
    action="Start install now"
  fi

  while true; do
    print_install_review
    title="Review complete. Choose what to do next."
    choice="$(single_select_menu "$title" 0 "$action" "Back to choices" "Cancel")" || return 2
    case "$choice" in
      0) return 0 ;;
      1) return 1 ;;
      *) return 2 ;;
    esac
  done
}

run_install_questionnaire() {
  require_root
  detect_target_user_install

  if user_config_has_no_files; then
    INSTALL_LY=1
    ENABLE_KEYRING_PAM=1
    OVERWRITE_BASHRC=1
    OVERWRITE_BASH_PROFILE=1
  fi

  if systemd-detect-virt --quiet; then IS_VM=true; else IS_VM=false; fi
  COMPOSITOR_SELECTION="hyprland"

  local step=0 rc choice
  local -a labels=()
  local -a values=()
  local -a shell_labels=()
  local -a shell_values=()

  while true; do
    case "$step" in
      0)
        local intro_title
        intro_title="Awtarchy install setup

Nothing installs yet. This first part only collects choices.

Before any changes are made, you will choose:
  - system type
  - Wayland compositor (Hyprland, Sway, or both)
  - install sections
  - Arch repo packages
  - additional AUR packages (required feature dependencies are always installed)
  - Flatpak apps
  - optional RNNoise microphone suppression
  - shell-file overwrite behavior

After that, Awtarchy shows a summary. In dry-run mode it prints the plan and exits.
In normal install mode it will overwrite awtarchy-managed config files under:
  ${HOME_DIR}"

        choice="$(single_select_menu "$intro_title" 0 "Start setup" "Back to main menu")" || return 2
        case "$choice" in
          0) step=1 ;;
          *) return 2 ;;
        esac
        ;;

      1)
        if [[ "$IS_VM" == true ]]; then
          IS_LAPTOP=false
          step=8
          continue
        fi

        choice="$(single_select_menu "System type" 1 "Laptop" "Desktop" "Back")" || { step=0; continue; }
        case "$choice" in
          0) IS_LAPTOP=true; step=8 ;;
          1) IS_LAPTOP=false; step=8 ;;
          *) step=0 ;;
        esac
        ;;

      8)
        choice="$(single_select_menu "Wayland compositor" 0 "Hyprland" "Sway" "Hyprland + Sway" "Back")" || {
          if [[ "$IS_VM" == true ]]; then step=0; else step=1; fi
          continue
        }
        case "$choice" in
          0) COMPOSITOR_SELECTION="hyprland"; step=2 ;;
          1) COMPOSITOR_SELECTION="sway"; step=2 ;;
          2) COMPOSITOR_SELECTION="both"; step=2 ;;
          *)
            if [[ "$IS_VM" == true ]]; then step=0; else step=1; fi ;;
        esac
        # Rebuild default package pickers after compositor selection changes.
        unset ARCH_LABELS ARCH_VALUES ARCH_SELECTED_FLAGS ARCH_KINDS
        unset AUR_LABELS AUR_VALUES AUR_SELECTED_FLAGS AUR_KINDS
        ;;

      2)
        labels=(
          "Arch repo packages"
          "Additional AUR packages"
          "Flatpak apps"
          "GPU dependencies"
          "Ly TTY login manager"
          "GNOME Keyring PAM integration"
          "RNNoise microphone suppression (mono, optional)"
        )
        values=("$INSTALL_ARCH" "$INSTALL_AUR" "$INSTALL_FLATPAK" "$INSTALL_GPU" "$INSTALL_LY" "$ENABLE_KEYRING_PAM" "$ENABLE_MIC_SUPPRESSION")
        if [[ "$IS_VM" == true ]]; then
          values[3]=0
          # shellcheck disable=SC2034
          labels[3]="GPU dependencies ${COLOR_DIM}(disabled in VM)${COLOR_RESET}"
        fi

        if summary_toggle_menu "Install sections" labels values; then
          INSTALL_ARCH="${values[0]}"
          INSTALL_AUR="${values[1]}"
          INSTALL_FLATPAK="${values[2]}"
          INSTALL_GPU="${values[3]}"
          INSTALL_LY="${values[4]}"
          ENABLE_KEYRING_PAM="${values[5]}"
          ENABLE_MIC_SUPPRESSION="${values[6]}"
          step=3
        else
          rc=$?
          if (( rc == 2 )); then
            step=8
          else
            return "$rc"
          fi
        fi
        ;;

      3)
        if [[ -f "${HOME_DIR}/.bashrc" || -f "${HOME_DIR}/.bash_profile" ]]; then
          shell_labels=()
          shell_values=()
          if [[ -f "${HOME_DIR}/.bashrc" ]]; then shell_labels+=("Overwrite existing ~/.bashrc"); shell_values+=("$OVERWRITE_BASHRC"); fi
          if [[ -f "${HOME_DIR}/.bash_profile" ]]; then shell_labels+=("Overwrite existing ~/.bash_profile"); shell_values+=("$OVERWRITE_BASH_PROFILE"); fi

          if summary_toggle_menu "Existing shell files" shell_labels shell_values; then
            local n=0
            if [[ -f "${HOME_DIR}/.bashrc" ]]; then OVERWRITE_BASHRC="${shell_values[$n]}"; ((n++)) || true; else OVERWRITE_BASHRC=1; fi
            if [[ -f "${HOME_DIR}/.bash_profile" ]]; then OVERWRITE_BASH_PROFILE="${shell_values[$n]}"; else OVERWRITE_BASH_PROFILE=1; fi
            step=4
          else
            rc=$?
            if (( rc == 2 )); then step=2; else return "$rc"; fi
          fi
        else
          OVERWRITE_BASHRC=1
          OVERWRITE_BASH_PROFILE=1
          step=4
        fi
        ;;

      4)
        if (( INSTALL_ARCH == 1 )); then
          if ! declare -p ARCH_LABELS ARCH_VALUES ARCH_SELECTED_FLAGS ARCH_KINDS >/dev/null 2>&1; then
            build_arch_picker_arrays
          fi

          if package_picker "Arch repo packages" "Arch package" ARCH_LABELS ARCH_VALUES ARCH_SELECTED_FLAGS ARCH_KINDS; then
            collect_selected_items ARCH_VALUES ARCH_SELECTED_FLAGS ARCH_KINDS ARCH_SELECTED
            step=5
          else
            rc=$?
            if (( rc == 2 )); then step=3; else return "$rc"; fi
          fi
        else
          ARCH_SELECTED=()
          step=5
        fi
        ;;

      5)
        if (( INSTALL_AUR == 1 )); then
          if ! declare -p AUR_LABELS AUR_VALUES AUR_SELECTED_FLAGS AUR_KINDS >/dev/null 2>&1; then
            build_aur_picker_arrays
          fi

          if package_picker "AUR packages" "AUR package" AUR_LABELS AUR_VALUES AUR_SELECTED_FLAGS AUR_KINDS; then
            collect_selected_items AUR_VALUES AUR_SELECTED_FLAGS AUR_KINDS AUR_SELECTED
            step=6
          else
            rc=$?
            if (( rc == 2 )); then step=4; else return "$rc"; fi
          fi
        else
          AUR_SELECTED=()
          step=6
        fi
        ;;

      6)
        if (( INSTALL_FLATPAK == 1 )); then
          if ! declare -p FLATPAK_LABELS FLATPAK_VALUES FLATPAK_SELECTED_FLAGS FLATPAK_KINDS >/dev/null 2>&1; then
            build_flatpak_picker_arrays
          fi

          if package_picker "Flatpak apps" "Flatpak app ID" FLATPAK_LABELS FLATPAK_VALUES FLATPAK_SELECTED_FLAGS FLATPAK_KINDS; then
            local -a flatpak_pairs=()
            collect_selected_items FLATPAK_VALUES FLATPAK_SELECTED_FLAGS FLATPAK_KINDS flatpak_pairs
            FLATPAK_SELECTED_NAMES=()
            FLATPAK_SELECTED_IDS=()
            local pair name appid
            for pair in "${flatpak_pairs[@]}"; do
              IFS='|' read -r name appid <<< "$pair"
              FLATPAK_SELECTED_NAMES+=("$name")
              FLATPAK_SELECTED_IDS+=("$appid")
            done
            step=7
          else
            rc=$?
            if (( rc == 2 )); then step=5; else return "$rc"; fi
          fi
        else
          FLATPAK_SELECTED_NAMES=()
          FLATPAK_SELECTED_IDS=()
          step=7
        fi
        ;;

      7)
        if confirm_install_review; then
          return 0
        else
          rc=$?
          case "$rc" in
            1)
              if (( INSTALL_FLATPAK == 1 )); then
                step=6
              elif (( INSTALL_AUR == 1 )); then
                step=5
              elif (( INSTALL_ARCH == 1 )); then
                step=4
              elif [[ -f "${HOME_DIR}/.bashrc" || -f "${HOME_DIR}/.bash_profile" ]]; then
                step=3
              else
                step=2
              fi
              ;;
            2) return 2 ;;
            *) return "$rc" ;;
          esac
        fi
        ;;

      *)
        return 2
        ;;
    esac
  done
}

# ──────────────────────────────────────────────────────────────────────────────
# Install stages
# ──────────────────────────────────────────────────────────────────────────────
configure_sunshine_awtarchy_hook_stage() {
  local helper="${HOME_DIR}/.config/hypr/scripts/sunshine_awtarchy_setup.sh"

  [[ -f "$helper" && ! -L "$helper" ]] || return 0

  log "Checking Sunshine integration..."
  if ! run_as_target env \
      "HOME=${HOME_DIR}" \
      "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
      bash "$helper";
  then
    warn "Could not configure the optional Awtarchy Sunshine connect hook; Sunshine service state was not changed."
  fi
}

is_cachyos_install() {
  command -v pacman-conf >/dev/null 2>&1 || return 1
  pacman-conf --repo-list 2>/dev/null | grep -Eq '^cachyos($|-)'
}

prepare_base_install() {
  local required_space_mb=1024 available_space_mb
  available_space_mb="$(df --output=avail / | tail -1)"
  available_space_mb=$((available_space_mb / 1024))
  (( available_space_mb >= required_space_mb )) || die "Not enough disk space. 1GB required."

  log "Updating package list and installing bootstrap packages..."
  if ! retry_command pacman -Syu --noconfirm; then
    if is_cachyos_install; then
      die "System update failed on CachyOS. Leaving Arch and CachyOS mirrorlists unchanged; repair the failing repositories with the appropriate CachyOS tools, then retry."
    fi
    warn "System update failed. Trying reflector mirror refresh."
    pacman -S --needed --noconfirm reflector || true
    retry_command reflector --verbose --latest 5 --sort rate --save /etc/pacman.d/mirrorlist
    retry_command pacman -Syu --noconfirm || return 1
  fi

  retry_command pacman -S --needed --noconfirm git ipcalc dos2unix reflector || exit 1
  pacman_install_one playerctl || die "Failed to install required media-control dependency: playerctl"
  pacman_install_one yazi || die "Failed to install required Yazi application: yazi"
  pacman_install_one fd || die "Failed to install required Yazi filename-search dependency: fd"
  pacman_install_one 7zip || die "Failed to install required Yazi archive dependency: 7zip"
  if compositor_has_hyprland; then
    pacman_install_one hyprland-qt-support || die "Failed to install required Hyprland Qt style provider: hyprland-qt-support"
  fi

  if [[ ! -d "$REPO_DIR" ]]; then
    if [[ -e "$HOME_DIR/.local/state/awtarchy/private-update-source.json" || -L "$HOME_DIR/.local/state/awtarchy/private-update-source.json" ]]; then
      die "Private source selected; run awtarchy-install.sh from the authenticated local checkout."
    fi
    log "Cloning awtarchy repository to ${REPO_DIR}..."
    retry_command git clone https://github.com/dillacorn/awtarchy "$REPO_DIR" || exit 1
  fi
  retry_command chown -R "${TARGET_USER}:${TARGET_USER}" "$REPO_DIR"

  log "Converting repository files to Unix line endings..."
  find "$REPO_DIR" -type f -exec dos2unix {} + 2>/dev/null || true
}

reconcile_power_profile_backend() {
  local repo_dir="$1"
  local reconciler="${repo_dir}/local/share/awtarchy/awtarchy-power-profile.sh"

  [[ -f "$reconciler" && ! -L "$reconciler" ]] \
    || die "Release is missing the power-profile reconciler: ${reconciler}"
  /usr/bin/bash -n "$reconciler" \
    || die "Release power-profile reconciler failed Bash syntax validation."

  AWTARCHY_MANAGED_PACKAGES_FILE="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}" \
    /usr/bin/bash "$reconciler"
}

install_sway_repo_dependencies_stage() {
  compositor_has_sway || return 0
  local package
  for package in sway swaybg swayidle nwg-displays xdg-desktop-portal-wlr quickshell qt6-multimedia qt6-multimedia-ffmpeg foot grim slurp satty wl-clipboard cliphist hyprpicker zbar wf-recorder ffmpeg gammastep \
      xdg-desktop-portal-gtk libnotify jq python pipewire lxqt-policykit playerctl; do
    pacman_install_one "$package" || die "Sway required Arch package failed: $package"
  done
}

install_desktop_core_dependencies_stage() {
  # The chosen compositor, Quickshell and Foot are required even when the
  # additional Arch package section is unchecked. Fail before deploying
  # desktop configuration if any required dependency is unavailable.
  local -a required=(quickshell qt6-multimedia qt6-multimedia-ffmpeg foot upower)
  if compositor_has_hyprland; then
    # The managed headless authentication agent requires Python GObject and
    # PolicyKit even when the optional Arch package group is deselected.
    required+=(hyprland hypridle hyprsunset xdg-desktop-portal-hyprland polkit python-gobject)
  fi
  if compositor_has_sway; then
    required+=(polkit python-gobject)
  fi

  local package
  for package in "${required[@]}"; do
    pacman_install_one "$package" || die "Required desktop package failed: $package"
  done
  for package in "${required[@]}"; do
    pacman -Qq "$package" >/dev/null 2>&1 ||
      die "Required desktop package is still missing: $package"
  done
}

install_arch_repo_apps_stage() {
  (( INSTALL_ARCH == 1 )) || { warn "Skipping additional Arch repo applications; required desktop packages will still install."; return 0; }

  # Require multilib only for explicitly selected multilib packages.
  # Unrelated desktop packages must not be blocked on minimal Arch installs.
  # The existing helper checks pacman's *effective* repository configuration.
  local selected_package
  for selected_package in "${ARCH_SELECTED[@]}"; do
    case "$selected_package" in
      lib32-*|steam)
        multilib_enabled || die "Selected package $selected_package requires the enabled multilib repository."
        ;;
    esac
  done

  # jack2 may be in use by applications outside Awtarchy. Never force-remove
  # it with dependency checks disabled to install the optional PipeWire JACK
  # compatibility provider.
  if pacman -Qi jack2 >/dev/null 2>&1; then
    if array_contains_exact pipewire-jack "${ARCH_SELECTED[@]}"; then
      die "Selected pipewire-jack conflicts with installed jack2. Resolve the JACK provider manually; existing jack2 was preserved."
    fi
    warn "Existing jack2 package preserved; skipping optional pipewire-jack."
  elif ! pacman_install_one pipewire-jack; then
    warn "Optional pipewire-jack installation failed; other desktop packages will continue."
  fi

  if (( ${#ARCH_SELECTED[@]} == 0 )); then
    warn "No Arch repo packages selected. Skipping package loop."
  else
    log "Updating system before Arch repo package install..."
    pacman -Syu --noconfirm || die "System update failed. Resolve and rerun."

    local group group_name packages pkg p
    for group in "${PKG_GROUPS[@]}"; do
      IFS=':' read -r group_name packages <<< "$group"
      local -a group_selected=()
      while IFS= read -r pkg; do
        [[ -n "$pkg" ]] || continue
        array_contains_exact "$pkg" "${ARCH_SELECTED[@]}" && group_selected+=("$pkg")
      done < <(split_pkg_words "$packages")
      (( ${#group_selected[@]} )) || continue
      printf '\n%s\n' "${COLOR_CYAN}Installing ${group_name}...${COLOR_RESET}"
      for pkg in "${group_selected[@]}"; do
        pacman_install_one "$pkg" || die "Selected Arch repository package failed: $pkg"
      done
    done

    local pkg
    for pkg in "${ARCH_SELECTED[@]}"; do
      local found=0
      for group in "${PKG_GROUPS[@]}"; do
        IFS=':' read -r _ packages <<< "$group"
        while IFS= read -r p; do
          [[ -n "$p" ]] || continue
          [[ "$p" == "$pkg" ]] && found=1
        done < <(split_pkg_words "$packages")
      done
      (( found == 1 )) && continue
      pacman_install_one "$pkg" || die "Selected Arch repository package failed: $pkg"
    done
  fi

  log "Configuring system services..."
  if is_cachyos_install; then
    log "CachyOS detected: preserving existing networking, DNS and mDNS services."
  else
    configure_mdns_stack
    systemctl enable --now avahi-daemon || true
    if systemctl is-active --quiet unbound; then systemctl disable --now unbound || true; fi
    systemctl enable --now systemd-resolved || true
    systemctl stop dnsmasq.service || true
    systemctl disable dnsmasq.service || true
    systemctl enable --now NetworkManager || true
  fi

  if [[ "$IS_VM" == false ]]; then
    if grep -qi Intel /proc/cpuinfo && [[ "$IS_LAPTOP" == true ]]; then
      log "Setting up Intel laptop power management..."
      if pacman_install_one thermald; then
        systemctl enable --now thermald || true
      fi
    fi

    # Do not touch existing VM networks on ordinary desktop installs.
    # Only an explicit virt-manager selection opts into libvirt setup.
    if array_contains_exact virt-manager "${ARCH_SELECTED[@]}"; then
      if pacman -Qq libvirt >/dev/null 2>&1; then
        log "Configuring selected virtualization tools..."
        if systemctl enable --now libvirtd; then
          # Never destroy or restart an already-active guest network.
          if have virsh && virsh net-info default >/dev/null 2>&1; then
            if ! virsh net-list --name | grep -Fxq default; then
              virsh net-start default || warn "Could not start the inactive default libvirt network."
            fi
            virsh net-autostart default || warn "Could not enable default libvirt network autostart."
          else
            warn "No default libvirt network found; leaving existing networks unchanged."
          fi
          if have ufw; then
            ufw allow in on virbr0 || warn "Could not allow incoming traffic on virbr0."
            ufw allow out on virbr0 || warn "Could not allow outgoing traffic on virbr0."
            ufw reload || warn "Could not reload UFW."
          fi
        else
          warn "Could not enable libvirtd for the selected virtualization stack."
        fi
      else
        warn "virt-manager was selected, but libvirt is missing; skipping service/network setup."
      fi
    fi
  fi

  if pacman -Qi earlyoom >/dev/null 2>&1; then systemctl enable --now earlyoom || true; fi
  if pacman -Qi bluez >/dev/null 2>&1; then systemctl enable --now bluetooth.service || true; fi
}

ensure_aur_sudo_access() {
  [[ -x /usr/bin/sudo ]] \
    || die "sudo is required for AUR package transactions."
  log "Confirming the target user's normal sudo authorization for AUR package installation..."
  if ! run_as_target /usr/bin/sudo -v; then
    die "AUR installation requires the target user's normal sudo authorization."
  fi
}

start_aur_sudo_keepalive() {
  local owner_pid="$$"

  (( DRY_RUN == 1 )) && return 0
  stop_aur_sudo_keepalive
  (
    while kill -0 "$owner_pid" 2>/dev/null; do
      sleep 30
      kill -0 "$owner_pid" 2>/dev/null || break
      run_as_target /usr/bin/sudo -n -v >/dev/null 2>&1 || break
    done
  ) &
  AUR_SUDO_KEEPALIVE_PID=$!
}

ensure_aur_install_requirements() {
  log "Installing AUR package build requirements..."
  pacman -S --needed --noconfirm base-devel git gnupg
}


ensure_yay() {
  local tmp pkg

  if [[ -x /usr/bin/yay ]] && run_as_target /usr/bin/yay --version >/dev/null 2>&1; then
    return 0
  fi

  warn "yay not found. Bootstrapping the standard AUR helper..."
  tmp="$(run_as_target mktemp -d)" || die "Could not create a temporary yay build directory."

  if ! run_as_target git clone --depth 1 https://aur.archlinux.org/yay.git "${tmp}/yay"; then
    rm -rf -- "$tmp"
    die "Failed to download yay from the AUR."
  fi

  if ! run_as_target bash --noprofile --norc -c \
      'cd -- "$1" && makepkg -s --noconfirm --needed' awtarchy-yay "${tmp}/yay"; then
    rm -rf -- "$tmp"
    die "Failed to build yay."
  fi

  pkg="$(find "${tmp}/yay" -maxdepth 1 -type f -name 'yay-*.pkg.tar*' ! -name '*-debug*' -print -quit)"
  if [[ -z "$pkg" ]]; then
    rm -rf -- "$tmp"
    die "Built yay package archive was not found."
  fi

  if ! pacman -U --noconfirm --needed "$pkg"; then
    rm -rf -- "$tmp"
    die "Failed to install yay."
  fi
  rm -rf -- "$tmp"

  [[ -x /usr/bin/yay ]] && run_as_target /usr/bin/yay --version >/dev/null 2>&1 \
    || die "yay bootstrap completed without a usable /usr/bin/yay."
}


ensure_aur_scanner() {
  if [[ -x /usr/bin/aur-scan ]] \
      && run_as_target /usr/bin/aur-scan --version >/dev/null 2>&1; then
    return 0
  fi

  ensure_aur_install_requirements
  ensure_aur_sudo_access
  ensure_yay

  log "Installing stable aur-scanner through yay for the initial bootstrap..."
  if ! run_as_target /usr/bin/yay -S --noconfirm --pgpfetch aur-scanner; then
    die "Failed to bootstrap stable aur-scanner."
  fi

  [[ -x /usr/bin/aur-scan ]] \
    && run_as_target /usr/bin/aur-scan --version >/dev/null 2>&1 \
    || die "aur-scanner installed without a usable /usr/bin/aur-scan."
}

install_vaur_advisory_gate() {
  local marker="$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled"
  [[ -e "$marker" || -L "$marker" ]] || return 0
  run_as_target /usr/bin/python3 -I -B "$REPO_DIR/local/share/awtarchy/awtarchy-vaur.py" gate "$@"
}

install_aur_with_scanner() {
  (( $# > 0 )) || return 0

  if (( DRY_RUN == 1 )); then
    log "DRY-RUN: would run aur-scan install for: $*"
    return 0
  fi

  if [[ ${vaur_batch_checked:-0} != 1 ]] &&
     [[ -e "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" || -L "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" ]]; then
    install_vaur_advisory_gate "$@" || return $?
  fi
  ensure_aur_scanner
  run_as_target /usr/bin/aur-scan install "$@" --noconfirm
}

obs_pipewire_audio_capture_user_plugin_installed() {
  [[ -f "${HOME_DIR}/.config/obs-studio/plugins/linux-pipewire-audio/bin/64bit/linux-pipewire-audio.so" ]]
}

aur_selected_package_installed() {
  local pkg="$1" alt=""

  case "$pkg" in
    qimgv|qimgv-git)
      for alt in qimgv qimgv-git; do
        pacman -Q "$alt" >/dev/null 2>&1 && return 0
      done
      return 1
      ;;
    ripdrag|ripdrag-git)
      for alt in ripdrag ripdrag-git; do
        pacman -Q "$alt" >/dev/null 2>&1 && return 0
      done
      return 1
      ;;
    hyprmoncfg|hyprmoncfg-bin|hyprmoncfg-git)
      for alt in hyprmoncfg hyprmoncfg-bin hyprmoncfg-git; do
        pacman -Q "$alt" >/dev/null 2>&1 && return 0
      done
      return 1
      ;;
    obs-pipewire-audio-capture|obs-pipewire-audio-capture-bin)
      for alt in         obs-pipewire-audio-capture         obs-pipewire-audio-capture-bin
      do
        pacman -Q "$alt" >/dev/null 2>&1 && return 0
      done

      obs_pipewire_audio_capture_user_plugin_installed
      ;;
    *)
      pacman -Q "$pkg" >/dev/null 2>&1
      ;;
  esac
}

obs_pipewire_audio_capture_release_url() {
  local url=""

  url="$(
    curl -fsSL --max-time 12 \
      -H "Accept: application/vnd.github+json" \
      -H "User-Agent: awtarchy-installer" \
      "https://api.github.com/repos/dimtpap/obs-pipewire-audio-capture/releases/latest" \
      | jq -r '
          .assets[]
          | select(.name | test("^linux-pipewire-audio-.*\\.tar\\.gz$"))
          | select((.name | test("flatpak|obs-27")) | not)
          | .browser_download_url
        ' \
      | head -n 1
  )" || true

  if [[ -n "$url" && "$url" != "null" ]]; then
    printf '%s\n' "$url"
    return 0
  fi

  return 1
}

install_obs_pipewire_audio_capture_user_plugin() {
  local plugin_dir="${HOME_DIR}/.config/obs-studio/plugins"
  local plugin_root="${plugin_dir}/linux-pipewire-audio"
  local tmp_dir=""
  local archive=""
  local release_url=""

  if obs_pipewire_audio_capture_user_plugin_installed; then
    printf '%s\n' "${COLOR_YELLOW}obs-pipewire-audio-capture already installed in OBS user plugins. Skipping fallback...${COLOR_RESET}"
    return 0
  fi

  log "Installing OBS PipeWire audio capture plugin with upstream per-user fallback..."

  pacman -S --needed --noconfirm \
    obs-studio wireplumber pipewire pipewire-pulse curl ca-certificates jq

  if ! release_url="$(obs_pipewire_audio_capture_release_url)"; then
    release_url="https://github.com/dimtpap/obs-pipewire-audio-capture/releases/download/1.2.1/linux-pipewire-audio-1.2.1.tar.gz"
    warn "Could not query latest OBS PipeWire audio capture release. Falling back to 1.2.1 archive."
  fi

  tmp_dir="$(run_as_target mktemp -d /tmp/awtarchy-obs-pipewire-audio.XXXXXX)"
  archive="${tmp_dir}/linux-pipewire-audio.tar.gz"

  run_as_target curl -fL --retry 3 --retry-delay 2 -o "$archive" "$release_url"

  if tar -tzf "$archive" | grep -qE '(^/|(^|/)\.\.(/|$))'; then
    run_as_target rm -rf -- "$tmp_dir"
    die "OBS PipeWire audio capture archive contains unsafe paths."
  fi

  if ! tar -tzf "$archive" | grep -q '^linux-pipewire-audio/'; then
    run_as_target rm -rf -- "$tmp_dir"
    die "OBS PipeWire audio capture archive has unexpected layout."
  fi

  run_as_target rm -rf -- "$plugin_root"
  run_as_target install -d -m 0755 "$plugin_dir"

  run_as_target tar -xzf "$archive" -C "$plugin_dir"
  run_as_target chmod -R u+rwX,go+rX "$plugin_root"

  run_as_target rm -rf -- "$tmp_dir"

  if ! obs_pipewire_audio_capture_user_plugin_installed; then
    die "OBS PipeWire audio capture fallback install did not produce the expected plugin file."
  fi

  ok "OBS PipeWire audio capture plugin installed to ${plugin_root}"
}

install_obs_pipewire_audio_capture_package() {
  local pkg="obs-pipewire-audio-capture"

  if pacman -Q "$pkg" >/dev/null 2>&1; then
    printf '%s\n' "${COLOR_YELLOW}${pkg} already installed through pacman. Skipping...${COLOR_RESET}"
    return 0
  fi

  if obs_pipewire_audio_capture_user_plugin_installed; then
    printf '%s\n' "${COLOR_YELLOW}${pkg} already installed in OBS user plugins. Skipping...${COLOR_RESET}"
    return 0
  fi

  if install_aur_with_scanner "$pkg"; then
    return 0
  fi

  warn "${pkg} failed through aur-scanner. Falling back to upstream per-user OBS plugin install."
  install_obs_pipewire_audio_capture_user_plugin
}

install_aur_repo_apps_stage() {
  local -a packages_to_install=() vaur_pending=()
  local pkg vaur_batch_checked=0

  packages_to_install+=("${REQUIRED_AUR_PACKAGES[@]}")
  if (( INSTALL_AUR == 1 )); then
    packages_to_install+=("${AUR_SELECTED[@]}")
  else
    warn "Skipping additional AUR package selections; required Awtarchy AUR dependencies will still be installed."
  fi

  if (( ${#packages_to_install[@]} == 0 )); then
    warn "No AUR packages are required or selected. Skipping AUR package stage."
    return 0
  fi

  ensure_aur_install_requirements
  ensure_aur_sudo_access
  start_aur_sudo_keepalive
  ensure_yay
  ensure_aur_scanner

  if [[ -e "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" || -L "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" ]]; then
    for pkg in "${packages_to_install[@]}"; do
      aur_selected_package_installed "$pkg" || vaur_pending+=("$pkg")
    done
    if (( ${#vaur_pending[@]} )); then
      install_vaur_advisory_gate "${vaur_pending[@]}" ||
        die "AUR package stage deferred by VAUR advisory. No selected AUR builds attempted."
    fi
    vaur_batch_checked=1
  fi
  log "Installing required/selected AUR packages through upstream aur-scanner..."
  for pkg in "${packages_to_install[@]}"; do
    if aur_selected_package_installed "$pkg"; then
      printf '%s\n' "${COLOR_YELLOW}${pkg} or an equivalent installation is already present. Skipping...${COLOR_RESET}"
      continue
    fi

    printf '%s\n' "${COLOR_CYAN}Verifying and installing ${pkg}...${COLOR_RESET}"
    if [[ "$pkg" == "ripdrag" ]]; then
      pacman_install_one rust
      pacman_install_one gtk4
    fi
    if [[ "$pkg" == "obs-pipewire-audio-capture" ]]; then
      if ! install_obs_pipewire_audio_capture_package; then
        warn "AUR package failed: ${pkg}. Continuing with remaining selections."
        continue
      fi
    else
      if ! install_aur_with_scanner "$pkg"; then
        if array_contains_exact "$pkg" "${REQUIRED_AUR_PACKAGES[@]}" \
            ; then
          die "Required AUR dependency failed to install: ${pkg}"
        fi
        warn "AUR package failed: ${pkg}. Continuing with remaining selections."
        continue
      fi
    fi

    if ! aur_selected_package_installed "$pkg"; then
      if array_contains_exact "$pkg" "${REQUIRED_AUR_PACKAGES[@]}" \
          ; then
        die "Required AUR dependency is still unavailable after installation: ${pkg}"
      fi
      warn "AUR package was not detected after installation: ${pkg}"
      continue
    fi
    printf '%s\n' "${COLOR_GREEN}${pkg} installed successfully.${COLOR_RESET}"
  done

  stop_aur_sudo_keepalive

  if pacman -Q moonlight-qt-bin >/dev/null 2>&1; then
    log "Moonlight AUR package detected. Configuring UFW rules for Moonlight..."
    if have ufw; then
      ufw allow 48010/tcp || true
      ufw allow 48000/udp || true
      ufw allow 48010/udp || true
    else
      warn "UFW is not installed. Skipping Moonlight firewall configuration."
    fi
  fi
}
flatpak_effective_scope_install() {
  local root_fs_type
  root_fs_type="$(df -T / | awk 'NR==2 {print $2}')"
  if [[ "$root_fs_type" == "btrfs" ]]; then printf '%s\n' system; else printf '%s\n' user; fi
}

run_flatpak_scope() {
  local scope="$1"
  shift
  if [[ "$scope" == "user" ]]; then
    runuser -u "$TARGET_USER" -- flatpak --user "$@"
  else
    flatpak "$@"
  fi
}

install_flatpak_apps_stage() {
  (( INSTALL_FLATPAK == 1 )) || { warn "Skipping Flatpak application install."; return 0; }
  if ! have flatpak; then
    log "Flatpak is not installed. Installing flatpak..."
    pacman -S --needed --noconfirm flatpak
  fi

  local scope remote_name remote_url
  scope="$(flatpak_effective_scope_install)"
  remote_name="flathub"
  remote_url="https://flathub.org/repo/flathub.flatpakrepo"

  if ! run_flatpak_scope "$scope" remotes --columns=name | grep -Fxq "$remote_name"; then
    run_flatpak_scope "$scope" remote-add --if-not-exists "$remote_name" "$remote_url"
  fi

  if [[ "$scope" == "user" ]]; then
    local alias_line rc_path shell_rc
    alias_line='alias flatpak="flatpak --user"'
    for shell_rc in .bashrc .zshrc; do
      rc_path="${HOME_DIR}/${shell_rc}"
      if [[ -f "$rc_path" ]] && ! grep -Fxq "$alias_line" "$rc_path"; then
        # shellcheck disable=SC2016 # Variables intentionally expand in the target-user shell.
        run_as_target bash -c '
          {
            printf "\n# Automatically apply --user flag for Flatpak on non-Btrfs or user-scope systems\n"
            printf "%s\n" "$2"
          } >>"$1"
        ' awtarchy-flatpak-alias "$rc_path" "$alias_line"
      fi
    done
  fi

  log "Updating installed Flatpak apps in ${scope} scope..."
  run_flatpak_scope "$scope" update -y || true

  local app name i other_scope
  other_scope=user
  [[ "$scope" == user ]] && other_scope=system
  for i in "${!FLATPAK_SELECTED_IDS[@]}"; do
    app="${FLATPAK_SELECTED_IDS[$i]}"
    name="${FLATPAK_SELECTED_NAMES[$i]}"
    if run_flatpak_scope "$scope" list --app --columns=application | grep -Fxq "$app"; then
      printf '%s\n' "${COLOR_YELLOW}${name} (${app}) already installed. Skipping...${COLOR_RESET}"
      continue
    fi
    if run_flatpak_scope "$other_scope" list --app --columns=application | grep -Fxq "$app"; then
      log "${name} (${app}) exists in ${other_scope} scope; keeping that installation instead of duplicating it."
      continue
    fi
    local retries=3 count=0
    until run_flatpak_scope "$scope" list --app --columns=application | grep -Fxq "$app"; do
      if (( count >= retries )); then
        warn "Failed to install ${name} (${app}) after ${retries} attempts. Skipping."
        break
      fi
      log "Installing ${name} (${app}) attempt $((count + 1))/${retries}..."
      if run_flatpak_scope "$scope" install -y "$remote_name" "$app"; then
        break
      fi
      ((count++)) || true
      sleep 2
    done
  done

  if run_flatpak_scope "$scope" list --app --columns=application | grep -Fxq dev.vencord.Vesktop; then
    log "Applying Flatpak override for Vesktop to disable X11 socket..."
    run_flatpak_scope "$scope" override --nosocket=x11 dev.vencord.Vesktop || true
  fi

  if have ufw; then
    log "Configuring UFW rules for NDI..."
    ufw allow 5353/udp || true
    ufw allow 5959:5969/tcp || true
    ufw allow 5959:5969/udp || true
    ufw allow 6960:6970/tcp || true
    ufw allow 6960:6970/udp || true
    ufw allow 7960:7970/tcp || true
    ufw allow 7960:7970/udp || true
    ufw allow 5960/tcp || true

    if run_flatpak_scope "$scope" list --app --columns=application | grep -Fxq com.moonlight_stream.Moonlight; then
      log "Moonlight Flatpak detected. Configuring UFW rules for Moonlight..."
      ufw allow 48010/tcp || true
      ufw allow 48000/udp || true
      ufw allow 48010/udp || true
    fi
  else
    warn "ufw not installed. Skipping NDI/Moonlight firewall configuration."
  fi
}


install_micro_themes_stage() {
  [[ -n "${TARGET_USER:-}" ]] || die "TARGET_USER unset."
  have git || die "git is required."

  local repo_url1="https://github.com/catppuccin/micro"
  local repo_url2="https://github.com/zyedidia/micro"
  local target_colorscheme="geany"
  local flatpak_config_root="${HOME_DIR}/.var/app/io.github.zyedidia.micro/config"
  local config_root

  if run_as_target flatpak info --user io.github.zyedidia.micro >/dev/null 2>&1 || [[ -d "$flatpak_config_root" ]]; then
    config_root="$flatpak_config_root"
  else
    config_root="${HOME_DIR}/.config"
  fi

  local micro_dir="${config_root}/micro"
  local color_dir="${micro_dir}/colorschemes"
  local settings_json="${micro_dir}/settings.json"
  local tmp1 tmp2 have_jq=0
  tmp1="$(run_as_target mktemp -d)"
  tmp2="$(run_as_target mktemp -d)"
  trap 'rm -rf "${tmp1:-}" "${tmp2:-}" 2>/dev/null || true; cleanup_install_temp' EXIT
  have jq && have_jq=1

  log "Cloning Micro theme sources..."
  run_as_target git clone --depth=1 "$repo_url1" "$tmp1" >/dev/null
  run_as_target git clone --depth=1 "$repo_url2" "$tmp2" >/dev/null

  run_as_target install -d -m 0755 "$color_dir"
  compgen -G "${tmp1}/themes/*.micro" >/dev/null && run_as_target cp -f "${tmp1}/themes/"*.micro "$color_dir/"
  compgen -G "${tmp2}/runtime/colorschemes/*.micro" >/dev/null && run_as_target cp -f "${tmp2}/runtime/colorschemes/"*.micro "$color_dir/"

  run_as_target install -d -m 0755 "$micro_dir"
  printf '{\n  "colorscheme": "%s"\n}\n' "$target_colorscheme" \
    | run_as_target tee "${settings_json}.tmp" >/dev/null
  (( have_jq == 1 )) && jq -e . "${settings_json}.tmp" >/dev/null
  run_as_target mv -f "${settings_json}.tmp" "$settings_json"

  [[ -f "$settings_json" ]] || die "Failed to create ${settings_json}"
  if [[ ! -f "${color_dir}/${target_colorscheme}.micro" ]]; then
    warn "${target_colorscheme}.micro not found in ${color_dir}"
  fi
}

cleanup_legacy_keyring_pam_stage() {
  local repo_dir="${1:-${REPO_DIR:-}}"
  local transformer="${repo_dir}/local/share/awtarchy/keyring-pam-cleanup.py"
  local pam_dir="${AWTARCHY_PAM_DIR:-/etc/pam.d}"
  local login_file="${pam_dir}/login"
  local ly_file="${pam_dir}/ly"
  local backup_file="${login_file}.awtarchy-backup"
  local cleaned="" rc=0 mode="" owner="" group=""

  if [[ -n "${AWTARCHY_PAM_DIR:-}" && "$pam_dir" != /tmp/* ]]; then
    die "AWTARCHY_PAM_DIR test override must stay under /tmp."
  fi
  [[ -f "$login_file" && ! -L "$login_file" ]] || return 0
  [[ -f "$ly_file" && ! -L "$ly_file" ]] || return 0
  grep -Fq 'pam_gnome_keyring.so' "$ly_file" || return 0
  [[ -f "$transformer" && ! -L "$transformer" ]] || {
    warn "GNOME Keyring PAM cleanup helper is missing; leaving PAM unchanged."
    return 0
  }
  have python3 || {
    warn "python3 is unavailable; leaving legacy GNOME Keyring PAM state unchanged."
    return 0
  }

  cleaned="$(mktemp)"
  if python3 "$transformer" "$login_file" "$cleaned"; then
    rc=0
  else
    rc=$?
  fi
  if (( rc == 3 )); then
    rm -f -- "$cleaned"
    return 0
  fi
  if (( rc != 0 )); then
    rm -f -- "$cleaned"
    warn "Could not validate legacy GNOME Keyring PAM state; leaving PAM unchanged."
    return 0
  fi

  mode="$(stat -c '%a' -- "$login_file" 2>/dev/null || true)"
  owner="$(stat -c '%u' -- "$login_file" 2>/dev/null || true)"
  group="$(stat -c '%g' -- "$login_file" 2>/dev/null || true)"
  if [[ ! "$mode" =~ ^[0-7]{3,4}$ || ! "$owner" =~ ^[0-9]+$ || ! "$group" =~ ^[0-9]+$ ]]; then
    rm -f -- "$cleaned"
    warn "Could not preserve /etc/pam.d/login metadata; leaving PAM unchanged."
    return 0
  fi

  if [[ -n "${AWTARCHY_PAM_DIR:-}" || "${EUID}" -eq 0 ]]; then
    if [[ -L "$login_file" ]]; then
      rm -f -- "$cleaned"
      warn "Refusing symbolic-link PAM login file: ${login_file}"
      return 0
    fi
    if [[ ! -e "$backup_file" ]]; then
      cp -a -- "$login_file" "$backup_file" || {
        rm -f -- "$cleaned"
        warn "Could not back up ${login_file}; leaving PAM unchanged."
        return 0
      }
    fi
    install -m "$mode" -o "$owner" -g "$group" -- "$cleaned" "$login_file" || {
      rm -f -- "$cleaned"
      warn "Could not remove legacy GNOME Keyring PAM duplication."
      return 0
    }
  else
    have sudo || {
      rm -f -- "$cleaned"
      warn "sudo is unavailable; legacy GNOME Keyring PAM duplication was not removed."
      return 0
    }
    if ! sudo -v; then
      rm -f -- "$cleaned"
      warn "sudo authentication failed; legacy GNOME Keyring PAM duplication was not removed."
      return 0
    fi
    if sudo test -L "$login_file" || sudo test -L "$backup_file"; then
      rm -f -- "$cleaned"
      warn "Refusing symbolic-link GNOME Keyring PAM cleanup path."
      return 0
    fi
    if ! sudo test -e "$backup_file"; then
      if ! sudo cp -a -- "$login_file" "$backup_file"; then
        rm -f -- "$cleaned"
        warn "Could not back up ${login_file}; leaving PAM unchanged."
        return 0
      fi
    fi
    if ! sudo install -m "$mode" -o "$owner" -g "$group" -- "$cleaned" "$login_file"; then
      rm -f -- "$cleaned"
      warn "Could not remove legacy GNOME Keyring PAM duplication."
      return 0
    fi
  fi

  rm -f -- "$cleaned"
  log "Removed duplicate Awtarchy GNOME Keyring hooks from ${login_file}; Ly owns keyring PAM integration."
}

enable_keyring_pam_stage() {
  if (( INSTALL_LY == 1 )); then
    log "Ly provides GNOME Keyring PAM integration; skipping duplicate /etc/pam.d/login hooks."
    return 0
  fi
  (( ENABLE_KEYRING_PAM == 1 )) || { warn "Skipping GNOME Keyring PAM change."; return 0; }

  local pam_dir="${AWTARCHY_PAM_DIR:-/etc/pam.d}"
  local login_file="${pam_dir}/login"
  local backup_file="${login_file}.awtarchy-backup"
  local staged="" staged_final="" mode="" owner="" group=""

  if [[ -n "${AWTARCHY_PAM_DIR:-}" && "$pam_dir" != /tmp/* ]]; then
    die "AWTARCHY_PAM_DIR test override must stay under /tmp."
  fi
  # Refuse symlinked login/backup paths so a crafted file can never redirect
  # the write to an unintended system target.
  if [[ -L "$login_file" || -L "$backup_file" ]]; then
    warn "Refusing symbolic-link GNOME Keyring PAM path: ${login_file}"
    return 0
  fi
  if [[ ! -f "$login_file" ]]; then
    warn "PAM login file ${login_file} is missing; leaving PAM unchanged."
    return 0
  fi

  mode="$(stat -c '%a' -- "$login_file" 2>/dev/null || true)"
  owner="$(stat -c '%u' -- "$login_file" 2>/dev/null || true)"
  group="$(stat -c '%g' -- "$login_file" 2>/dev/null || true)"
  if [[ ! "$mode" =~ ^[0-7]{3,4}$ || ! "$owner" =~ ^[0-9]+$ || ! "$group" =~ ^[0-9]+$ ]]; then
    warn "Could not read ${login_file} metadata; leaving PAM unchanged."
    return 0
  fi

  # Build the candidate in a same-directory temp file. The final write is an
  # atomic same-filesystem rename, never an in-place truncation of the live
  # PAM file: a kill or power loss mid-write would otherwise corrupt PAM and
  # can break TTY logins system-wide.
  staged="$(mktemp "${pam_dir}/.login.awtarchy.XXXXXX")" || {
    warn "Could not create a PAM staging file; leaving PAM unchanged."
    return 0
  }
  if ! cat -- "$login_file" >"$staged"; then
    rm -f -- "$staged"
    warn "Could not read ${login_file}; leaving PAM unchanged."
    return 0
  fi
  if grep -q "pam_gnome_keyring.so" "$staged"; then
    rm -f -- "$staged"
    return 0
  fi
  {
    printf '\n# GNOME Keyring Integration\n'
    printf '%s\n' 'auth       optional     pam_gnome_keyring.so'
    printf '%s\n' 'session    optional     pam_gnome_keyring.so auto_start'
  } >>"$staged"

  # Back up the live file once before the first change.
  if [[ ! -e "$backup_file" ]] && ! cp -a -- "$login_file" "$backup_file"; then
    rm -f -- "$staged"
    warn "Could not back up ${login_file}; leaving PAM unchanged."
    return 0
  fi
  # Stage a copy carrying the live file's mode/owner, then rename atomically.
  staged_final="$(mktemp "${pam_dir}/.login.awtarchy.final.XXXXXX")" || {
    rm -f -- "$staged"
    warn "Could not create a PAM replacement file; leaving PAM unchanged."
    return 0
  }
  if ! install -m "$mode" -o "$owner" -g "$group" -- "$staged" "$staged_final"; then
    rm -f -- "$staged" "$staged_final"
    warn "Could not stage the GNOME Keyring PAM change; leaving PAM unchanged."
    return 0
  fi
  if ! mv -Tf -- "$staged_final" "$login_file"; then
    rm -f -- "$staged" "$staged_final"
    warn "Could not atomically replace ${login_file}; leaving PAM unchanged."
    return 0
  fi
  rm -f -- "$staged"
  log "Enabled GNOME Keyring PAM integration in ${login_file}."
}

install_ly_stage() {
  (( INSTALL_LY == 1 )) || { warn "Skipping Ly install."; return 0; }
  local tty="tty2" existing_manager

  # Do not create a competing login manager alongside CachyOS desktop defaults.
  for existing_manager in sddm.service gdm.service lightdm.service; do
    if systemctl is-active --quiet "$existing_manager" || systemctl is-enabled --quiet "$existing_manager"; then
      warn "Existing login manager ${existing_manager} detected; leaving it in place instead of enabling Ly."
      return 0
    fi
  done

  log "Installing/enabling Ly on ${tty} for next boot only..."
  if compositor_has_hyprland && [[ ! -f /usr/share/wayland-sessions/hyprland.desktop ]]; then
    cat > /usr/share/wayland-sessions/hyprland.desktop <<'EOF'
[Desktop Entry]
Name=Hyprland
Comment=Hyprland Wayland compositor
Exec=Hyprland
Type=Application
EOF
  fi

  if ! have ly; then
    pacman -S --needed --noconfirm ly
  fi

  if [[ ! -f /etc/systemd/system/ly@.service && ! -f /usr/lib/systemd/system/ly@.service ]]; then
    cat > /etc/systemd/system/ly@.service <<'EOF'
[Unit]
Description=Ly TUI display manager (%I)
After=systemd-user-sessions.service
After=getty@%i.service

[Service]
Type=idle
ExecStart=/usr/bin/ly
StandardInput=tty
TTYPath=/dev/%I
TTYReset=yes
TTYVHangup=yes

[Install]
Alias=display-manager.service
EOF
  fi

  systemctl daemon-reload
  systemctl disable "getty@${tty}.service" 2>/dev/null || true
  systemctl enable "ly@${tty}.service"
  systemctl set-default graphical.target
}

detect_installed_release_tag() {
  local latest="" release_commit="" head_commit=""
  if [[ -e "$HOME_DIR/.local/state/awtarchy/private-update-source.json" || -L "$HOME_DIR/.local/state/awtarchy/private-update-source.json" ]]; then
    local helper="$REPO_DIR/local/share/awtarchy/awtarchy-source.py"
    if [[ -f "$helper" && ! -L "$helper" ]] &&
       latest="$(run_as_target env HOME="$HOME_DIR" python3 "$helper" latest)" &&
       release_commit="$(run_as_target env HOME="$HOME_DIR" python3 "$helper" release-commit "$latest")" &&
       head_commit="$(run_as_target git -C "$REPO_DIR" rev-parse HEAD)" &&
       [[ "$head_commit" == "$release_commit" ]]; then
      printf '%s\n' "$latest"
    else
      printf '%s\n' unreleased
    fi
    return 0
  fi

  if have curl && have python3; then
    latest="$(
      curl -fsSL --connect-timeout 5 --max-time 10 \
        -H 'Accept: application/vnd.github+json' \
        -H 'User-Agent: awtarchy-installer' \
        'https://api.github.com/repos/dillacorn/awtarchy/releases/latest' 2>/dev/null \
      | python3 -c '
import json, sys
try:
    value = json.load(sys.stdin).get("tag_name", "")
except Exception:
    value = ""
print(str(value).strip())
' 2>/dev/null
    )" || true
  fi

  if [[ -n "$latest" ]] && have git \
    && git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    release_commit="$(git -C "$REPO_DIR" rev-parse "${latest}^{commit}" 2>/dev/null || true)"
    head_commit="$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)"
    if [[ -n "$release_commit" && -n "$head_commit" ]] \
      && git -C "$REPO_DIR" merge-base --is-ancestor "$release_commit" "$head_commit" 2>/dev/null; then
      printf '%s\n' "$latest"
      return 0
    fi
  fi

  printf '%s\n' unreleased
}

# ──────────────────────────────────────────────────────────────────────────────
# Awtarchy PolicyKit authentication agent
# ──────────────────────────────────────────────────────────────────────────────
AWTARCHY_POLKIT_RUNTIME_PARENT="/usr/local/libexec/awtarchy"
AWTARCHY_POLKIT_RUNTIME_DIR="/usr/local/libexec/awtarchy/polkit-agent"
AWTARCHY_POLKIT_USER_UNIT_DIR="/usr/local/lib/systemd/user"
AWTARCHY_POLKIT_SERVICE_NAME="awtarchy-polkit-agent.service"
AWTARCHY_POLKIT_SERVICE_DEST="/usr/local/lib/systemd/user/awtarchy-polkit-agent.service"
AWTARCHY_GNOME_POLKIT_BIN="/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1"

awtarchy_polkit_root() {
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    "$@"
    return
  fi
  have sudo || { warn "sudo is required to install the Awtarchy PolicyKit agent."; return 1; }
  sudo -- "$@"
}

awtarchy_polkit_verify_source_file() {
  local path="$1"
  [[ -f "$path" && ! -L "$path" ]] || { warn "Unsafe PolicyKit source file: $path"; return 1; }
  [[ "$(stat -Lc '%F' -- "$path" 2>/dev/null)" == 'regular file' ]] \
    || { warn "PolicyKit source is not a regular file: $path"; return 1; }
}

awtarchy_polkit_verify_root_directory() {
  local path="$1" uid mode type mode_value
  awtarchy_polkit_root /usr/bin/test -d "$path" \
    && awtarchy_polkit_root /usr/bin/test ! -L "$path" \
    || { warn "Unsafe PolicyKit runtime directory: $path"; return 1; }
  IFS=' ' read -r uid mode type < <(awtarchy_polkit_root /usr/bin/stat -Lc '%u %a %F' -- "$path") || return 1
  [[ "$uid" == 0 && "$type" == directory ]] || { warn "PolicyKit runtime directory is not root-owned: $path"; return 1; }
  mode_value=$((8#$mode))
  (( (mode_value & 0022) == 0 )) || { warn "PolicyKit runtime directory is writable by group/other: $path"; return 1; }
}

awtarchy_polkit_verify_root_file() {
  local path="$1" expected_mode="$2" uid mode type
  awtarchy_polkit_root /usr/bin/test -f "$path" \
    && awtarchy_polkit_root /usr/bin/test ! -L "$path" \
    || { warn "Unsafe PolicyKit runtime file: $path"; return 1; }
  IFS=' ' read -r uid mode type < <(awtarchy_polkit_root /usr/bin/stat -Lc '%u %a %F' -- "$path") || return 1
  [[ "$uid" == 0 && "$mode" == "$expected_mode" && "$type" == 'regular file' ]] \
    || { warn "Unexpected owner/mode/type for PolicyKit runtime file: $path"; return 1; }
}

awtarchy_polkit_verify_runtime_tree() {
  local directory="$1" actual expected
  awtarchy_polkit_verify_root_directory "$directory" || return 1
  awtarchy_polkit_verify_root_file "${directory}/agent.py" 644 || return 1
  awtarchy_polkit_verify_root_file "${directory}/foot.ini" 644 || return 1
  awtarchy_polkit_verify_root_file "${directory}/launcher" 755 || return 1
  awtarchy_polkit_verify_root_file "${directory}/tui.py" 644 || return 1
  actual="$(awtarchy_polkit_root /usr/bin/find "$directory" -mindepth 1 -maxdepth 1 -printf '%f
' 2>/dev/null | LC_ALL=C sort)" || return 1
  expected=$'agent.py
foot.ini
launcher
tui.py'
  [[ "$actual" == "$expected" ]] || { warn "Unexpected files in Awtarchy PolicyKit runtime."; return 1; }
}

awtarchy_polkit_verify_runtime() {
  awtarchy_polkit_verify_runtime_tree "$AWTARCHY_POLKIT_RUNTIME_DIR" || return 1
  awtarchy_polkit_verify_root_file "$AWTARCHY_POLKIT_SERVICE_DEST" 644 || return 1
}

awtarchy_polkit_restore_install_transaction() {
  local previous_runtime="$1" failed_runtime="$2" previous_service="$3"
  if awtarchy_polkit_root /usr/bin/test -e "$AWTARCHY_POLKIT_RUNTIME_DIR"; then
    awtarchy_polkit_root /usr/bin/mv -Tf -- "$AWTARCHY_POLKIT_RUNTIME_DIR" "$failed_runtime" 2>/dev/null || true
  fi
  if [[ -n "$previous_runtime" ]] && awtarchy_polkit_root /usr/bin/test -e "$previous_runtime"; then
    awtarchy_polkit_root /usr/bin/mv -Tf -- "$previous_runtime" "$AWTARCHY_POLKIT_RUNTIME_DIR" 2>/dev/null || true
  fi
  awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$failed_runtime" 2>/dev/null || true
  if [[ -n "$previous_service" ]] && awtarchy_polkit_root /usr/bin/test -e "$previous_service"; then
    awtarchy_polkit_root /usr/bin/mv -Tf -- "$previous_service" "$AWTARCHY_POLKIT_SERVICE_DEST" 2>/dev/null || true
  fi
}

install_awtarchy_polkit_agent_runtime() {
  local repo_dir="$1"
  local source_dir="${repo_dir}/config/hypr/scripts/awtarchy-polkit-agent"
  local agent_source="${source_dir}/agent.py"
  local tui_source="${source_dir}/tui.py"
  local terminal_config_source="${source_dir}/foot.ini"
  local launcher_source="${source_dir}/launcher.sh"
  local service_source="${source_dir}/awtarchy-polkit-agent.service"
  local stage="" previous_runtime="" failed_runtime="" service_tmp="" previous_service=""

  awtarchy_polkit_verify_source_file "$agent_source" || return 1
  awtarchy_polkit_verify_source_file "$tui_source" || return 1
  awtarchy_polkit_verify_source_file "$terminal_config_source" || return 1
  awtarchy_polkit_verify_source_file "$launcher_source" || return 1
  awtarchy_polkit_verify_source_file "$service_source" || return 1
  bash -n "$launcher_source" || { warn "PolicyKit launcher failed Bash syntax validation."; return 1; }
  /usr/bin/python3 -c 'import ast,pathlib,sys; [ast.parse(pathlib.Path(p).read_text(encoding="utf-8"), filename=p) for p in sys.argv[1:]]' \
    "$agent_source" "$tui_source" || { warn "PolicyKit Python source failed syntax validation."; return 1; }

  awtarchy_polkit_root /usr/bin/install -d -m 0755 -o root -g root -- "$AWTARCHY_POLKIT_RUNTIME_PARENT" || return 1
  awtarchy_polkit_root /usr/bin/install -d -m 0755 -o root -g root -- "$AWTARCHY_POLKIT_USER_UNIT_DIR" || return 1
  awtarchy_polkit_verify_root_directory "$AWTARCHY_POLKIT_RUNTIME_PARENT" || return 1
  awtarchy_polkit_verify_root_directory "$AWTARCHY_POLKIT_USER_UNIT_DIR" || return 1

  stage="$(awtarchy_polkit_root /usr/bin/mktemp -d "${AWTARCHY_POLKIT_RUNTIME_PARENT}/.polkit-agent.stage.XXXXXX")" || return 1
  if ! awtarchy_polkit_root /usr/bin/install -m 0644 -o root -g root -- "$agent_source" "${stage}/agent.py" \
    || ! awtarchy_polkit_root /usr/bin/install -m 0644 -o root -g root -- "$tui_source" "${stage}/tui.py" \
    || ! awtarchy_polkit_root /usr/bin/install -m 0644 -o root -g root -- "$terminal_config_source" "${stage}/foot.ini" \
    || ! awtarchy_polkit_root /usr/bin/install -m 0755 -o root -g root -- "$launcher_source" "${stage}/launcher" \
    || ! awtarchy_polkit_root /usr/bin/chmod 0755 -- "$stage";
  then
    awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$stage" 2>/dev/null || true
    return 1
  fi
  awtarchy_polkit_verify_runtime_tree "$stage" || {
    awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$stage" 2>/dev/null || true
    return 1
  }

  if awtarchy_polkit_root /usr/bin/test -L "$AWTARCHY_POLKIT_RUNTIME_DIR"; then
    awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$stage" 2>/dev/null || true
    warn "Refusing symbolic-link Awtarchy PolicyKit runtime destination."
    return 1
  fi
  if awtarchy_polkit_root /usr/bin/test -e "$AWTARCHY_POLKIT_RUNTIME_DIR"; then
    [[ "$(awtarchy_polkit_root /usr/bin/stat -Lc '%F' -- "$AWTARCHY_POLKIT_RUNTIME_DIR")" == directory ]] || {
      awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$stage" 2>/dev/null || true
      return 1
    }
    previous_runtime="${AWTARCHY_POLKIT_RUNTIME_PARENT}/.polkit-agent.previous.$$"
    awtarchy_polkit_root /usr/bin/test ! -e "$previous_runtime" || return 1
    awtarchy_polkit_root /usr/bin/mv -Tf -- "$AWTARCHY_POLKIT_RUNTIME_DIR" "$previous_runtime" || return 1
  fi

  failed_runtime="${AWTARCHY_POLKIT_RUNTIME_PARENT}/.polkit-agent.failed.$$"
  if ! awtarchy_polkit_root /usr/bin/mv -Tf -- "$stage" "$AWTARCHY_POLKIT_RUNTIME_DIR"; then
    [[ -z "$previous_runtime" ]] || awtarchy_polkit_root /usr/bin/mv -Tf -- "$previous_runtime" "$AWTARCHY_POLKIT_RUNTIME_DIR" 2>/dev/null || true
    return 1
  fi

  if awtarchy_polkit_root /usr/bin/test -L "$AWTARCHY_POLKIT_SERVICE_DEST"; then
    awtarchy_polkit_restore_install_transaction "$previous_runtime" "$failed_runtime" ""
    warn "Refusing symbolic-link Awtarchy PolicyKit service destination."
    return 1
  fi
  if awtarchy_polkit_root /usr/bin/test -e "$AWTARCHY_POLKIT_SERVICE_DEST"; then
    [[ "$(awtarchy_polkit_root /usr/bin/stat -Lc '%F' -- "$AWTARCHY_POLKIT_SERVICE_DEST")" == 'regular file' ]] \
      || { awtarchy_polkit_restore_install_transaction "$previous_runtime" "$failed_runtime" ""; return 1; }
    previous_service="${AWTARCHY_POLKIT_USER_UNIT_DIR}/.awtarchy-polkit-agent.service.previous.$$"
    awtarchy_polkit_root /usr/bin/test ! -e "$previous_service" || return 1
    awtarchy_polkit_root /usr/bin/mv -Tf -- "$AWTARCHY_POLKIT_SERVICE_DEST" "$previous_service" || return 1
  fi

  service_tmp="$(awtarchy_polkit_root /usr/bin/mktemp "${AWTARCHY_POLKIT_USER_UNIT_DIR}/.awtarchy-polkit-agent.service.XXXXXX")" || {
    awtarchy_polkit_restore_install_transaction "$previous_runtime" "$failed_runtime" "$previous_service"
    return 1
  }
  if ! awtarchy_polkit_root /usr/bin/install -m 0644 -o root -g root -- "$service_source" "$service_tmp" \
    || ! awtarchy_polkit_root /usr/bin/mv -Tf -- "$service_tmp" "$AWTARCHY_POLKIT_SERVICE_DEST";
  then
    awtarchy_polkit_root /usr/bin/rm -f -- "$service_tmp" 2>/dev/null || true
    awtarchy_polkit_restore_install_transaction "$previous_runtime" "$failed_runtime" "$previous_service"
    return 1
  fi

  if ! awtarchy_polkit_verify_runtime; then
    awtarchy_polkit_restore_install_transaction "$previous_runtime" "$failed_runtime" "$previous_service"
    warn "Awtarchy PolicyKit runtime verification failed."
    return 1
  fi

  [[ -z "$previous_runtime" ]] || awtarchy_polkit_root /usr/bin/rm -rf --one-file-system -- "$previous_runtime" || return 1
  [[ -z "$previous_service" ]] || awtarchy_polkit_root /usr/bin/rm -f -- "$previous_service" || return 1
  log "Installed root-owned Awtarchy terminal PolicyKit authentication runtime."
}

migrate_awtarchy_polkit_autostart() {
  local rel=".config/hypr/hyprland.lua"
  local file="${HOME_DIR}/${rel}" tmp="" count_old count_new item already_changed=0
  local old='    hl.exec_cmd("/usr/lib/polkit-gnome/polkit-gnome-authentication-agent-1")'
  local previous='    hl.exec_cmd("/usr/bin/systemctl --user restart awtarchy-polkit-agent.service")'
  local new='    hl.exec_cmd("systemctl --user import-environment WAYLAND_DISPLAY XDG_CURRENT_DESKTOP HYPRLAND_INSTANCE_SIGNATURE XDG_SESSION_ID XDG_SESSION_TYPE && /usr/bin/systemctl --user restart awtarchy-polkit-agent.service")'

  [[ -f "$file" && ! -L "$file" ]] || { warn "Hyprland config is unavailable for PolicyKit migration: $file"; return 2; }
  count_old="$(grep -Fxc -- "$old" "$file" || true)"
  local count_previous
  count_previous="$(grep -Fxc -- "$previous" "$file" || true)"
  if (( count_old == 0 && count_previous == 1 )); then
    old="$previous"
    count_old=1
  elif (( count_previous != 0 )); then
    warn "Hyprland has multiple PolicyKit startup entries; leaving them untouched."
    return 2
  fi
  count_new="$(grep -Fxc -- "$new" "$file" || true)"

  if (( count_new == 1 && count_old == 0 )); then
    return 0
  fi
  if (( count_old != 1 || count_new != 0 )); then
    warn "Hyprland has custom PolicyKit startup; leaving that custom startup untouched."
    return 2
  fi

  tmp="$(mktemp)"
  awk -v old="$old" -v new="$new" '{ if ($0 == old) print new; else print }' "$file" >"$tmp"

  for item in "${CHANGED[@]:-}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$file" || return 1
    make_persistent_backup "$file" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  if ! validate_candidate "$tmp" "$rel" || ! atomic_copy "$tmp" "$file"; then
    rm -f -- "$tmp"
    return 1
  fi
  rm -f -- "$tmp"
  log "Migrated Hyprland to ordered Awtarchy PolicyKit service startup."
}


# A preserved pre-v4.0.0 Hyprland file can still launch Alacritty even though
# the managed release uses Foot. Migrate only exact historical Awtarchy lines;
# leave custom launchers, unrelated settings and optional Alacritty intact.
migrate_qalc_hyprland() {
  local repo_dir="$1" target_home="$2"
  local rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}" target="${target_home}/${rel}"
  local migrator="${repo_dir}/local/share/awtarchy/migrate-qalc-hyprland.py"
  local candidate="${TMPD}/migrate-qalc-hyprland.lua"
  local item already_changed=0

  [[ "$UPDATE_MODE" == "preserve" ]] || return 0
  [[ -f "$live" && ! -L "$live" ]] || return 0
  [[ -f "$target" && ! -L "$target" ]] || return 1
  [[ -f "$migrator" && ! -L "$migrator" ]] || return 1

  rm -f -- "$candidate"
  python3 "$migrator" "$live" "$target" "$candidate" || return 1
  [[ -f "$candidate" ]] || return 0

  if ! validate_candidate "$candidate" "$rel"; then
    warn "Migrated Qalc Hyprland candidate failed validation."
    return 1
  fi
  chmod --reference="$live" "$candidate" || return 1

  for item in "${ROLLBACK_PATHS[@]:-}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$live" || return 1
    make_persistent_backup "$live" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  atomic_copy "$candidate" "$live" || return 1
  log "Updated preserved Qalc calculator launcher and window rules without replacing personal Hyprland settings."
}

# Restore the Default Applications hotkey/geometry to personalized Hyprland
# configurations that predate the chooser. Only missing stock entries are added.
migrate_default_apps_hyprland() {
  local repo_dir="$1" target_home="$2"
  local rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}" target="${target_home}/${rel}"
  local migrator="${repo_dir}/local/share/awtarchy/migrate-default-apps-hyprland.py"
  local candidate="${TMPD}/migrate-default-apps-hyprland.lua"
  local item already_changed=0

  [[ "$UPDATE_MODE" == "preserve" ]] || return 0
  [[ -f "$live" && ! -L "$live" ]] || return 0
  [[ -f "$target" && ! -L "$target" ]] || return 1
  [[ -f "$migrator" && ! -L "$migrator" ]] || return 1

  rm -f -- "$candidate"
  python3 "$migrator" "$live" "$target" "$candidate" || return 1
  [[ -f "$candidate" ]] || return 0

  if ! validate_candidate "$candidate" "$rel"; then
    warn "Migrated Default Applications Hyprland candidate failed validation."
    return 1
  fi
  chmod --reference="$live" "$candidate" || return 1

  for item in "${ROLLBACK_PATHS[@]:-}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$live" || return 1
    make_persistent_backup "$live" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  atomic_copy "$candidate" "$live" || return 1
  log "Restored missing Default Applications shortcut and floating rules in preserved Hyprland settings."
}

# Restore only recognized missing OpenCode settings in preserved Hyprland Lua.
migrate_opencode_hyprland() {
  local repo_dir="$1" target_home="$2"
  local rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}" target="${target_home}/${rel}"
  local migrator="${repo_dir}/local/share/awtarchy/migrate-opencode-hyprland.py"
  local candidate="${TMPD}/migrate-opencode-hyprland.lua"
  local item already_changed=0

  [[ "$UPDATE_MODE" == "preserve" ]] || return 0
  [[ -f "$live" && ! -L "$live" ]] || return 0
  [[ -f "$target" && ! -L "$target" ]] || return 1
  [[ -f "$migrator" && ! -L "$migrator" ]] || return 1

  rm -f -- "$candidate"
  python3 "$migrator" "$live" "$target" "$candidate" || return 1
  [[ -f "$candidate" ]] || return 0

  if ! validate_candidate "$candidate" "$rel"; then
    warn "Migrated OpenCode Hyprland candidate failed validation."
    return 1
  fi
  chmod --reference="$live" "$candidate" || return 1

  for item in "${ROLLBACK_PATHS[@]:-}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$live" || return 1
    make_persistent_backup "$live" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  atomic_copy "$candidate" "$live" || return 1
  log "Restored recognized OpenCode/smtty shortcuts and floating rules in preserved Hyprland settings."
}

migrate_legacy_foot_hyprland() {
  local repo_dir="$1" target_home="$2"
  local rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}"
  local target="${target_home}/${rel}"
  local migrator="${repo_dir}/local/share/awtarchy/migrate-foot-hyprland.py"
  local candidate="${TMPD}/migrate-foot-hyprland.lua"
  local item already_changed=0

  [[ -f "$live" && ! -L "$live" ]] || return 0
  [[ -f "$target" && ! -L "$target" ]] || {
    warn "Staged Foot Hyprland configuration is missing; refusing a partial update."
    return 1
  }

  rm -f -- "$candidate"
  if [[ -f "$migrator" && ! -L "$migrator" ]]; then
    python3 "$migrator" "$live" "$target" "$candidate" || return 1
  else
    # v4.0.0 shipped this updater call without the migration helper in its
    # release archive. The updater must handle that release without fetching
    # an unpinned script or discarding preserved Hyprland customizations.
    python3 - "$live" "$target" "$candidate" <<'PY_FOOT_HYPRLAND_FALLBACK' || return 1
#!/usr/bin/env python3
"""Migrate only intact pre-Foot Awtarchy Hyprland terminal commands.

Used during a managed update after preserving/merging personalized hyprland.lua.
Unknown or customized commands are never rewritten. The staged release's
Hyprland configuration supplies the replacement commands.
"""

from pathlib import Path
import sys

# Exact shipped v3.8.9 lines. Unrelated user changes survive byte-for-byte.
LEGACY_COMMANDS = (
    ("autostart", "    hl.exec_cmd(\"sh -lc 'exec alacritty --class awtarchy-tips-tui,awtarchy-tips-tui --title awtarchy-tips-tui -e \\\"$HOME/.config/hypr/scripts/awtarchy-tips-tui.sh\\\" --autostart'\")"),
    ("terminal", "local terminal = \"alacritty\""),
    ("yazi", "local yazi = \"alacritty -o 'font.normal.family=\\\"JetBrainsMono Nerd Font Mono\\\"' -o 'font.bold.family=\\\"JetBrainsMono Nerd Font Mono\\\"' -o 'font.italic.family=\\\"JetBrainsMono Nerd Font Mono\\\"' -o 'font.bold_italic.family=\\\"JetBrainsMono Nerd Font Mono\\\"' -e yazi\""),
    ("awtarchy_tips_tui", "local awtarchy_tips_tui = \"~/.config/hypr/scripts/launch_handler.sh awtarchy-tips-tui \\\"alacritty --class awtarchy-tips-tui -e ~/.config/hypr/scripts/awtarchy-tips-tui.sh\\\"\""),
    ("wiremix", "local wiremix = \"~/.config/hypr/scripts/launch_handler.sh wiremix \\\"alacritty --class Wiremix -e wiremix\\\"\""),
    ("pulsemixer", "local pulsemixer = \"~/.config/hypr/scripts/launch_handler.sh pulsemixer \\\"alacritty --class Pulsemixer -e pulsemixer\\\"\""),
    ("wallpicker", "local wallpicker = \"~/.config/hypr/scripts/launch_handler.sh wallpicker \\\"alacritty --class wallpicker -e awtwall --resume\\\"\""),
    ("maccel", "local maccel = \"~/.config/hypr/scripts/launch_handler.sh maccel \\\"alacritty --class maccel -e maccel\\\"\""),
    ("btop", "local btop = \"~/.config/hypr/scripts/launch_handler.sh btop \\\"alacritty --class btop -e btop\\\"\""),
)


def managed_line(lines: list[str], key: str) -> str:
    if key == "autostart":
        candidates = [
            line for line in lines
            if line.lstrip().startswith('hl.exec_cmd("sh -lc ')
            and "awtarchy-tips-tui" in line and "--autostart" in line
        ]
    else:
        candidates = [
            line for line in lines
            if line.startswith(f"local {key} = ")
        ]
    if len(candidates) != 1:
        raise ValueError(f"staged Foot command is missing or ambiguous: {key}")
    line = candidates[0]
    # Newer releases delegate the terminal choice to Awtarchy's default-app launcher.
    # Older Foot-based release targets must remain valid for historical migrations.
    if key == "terminal" and line in (
        'local terminal = "python3 ~/.config/hypr/scripts/default_applications.py launch terminal"',
        'local terminal = "python3 ~/.config/awtarchy/scripts/default_applications.py launch terminal"',
    ):
        return line
    if "foot" not in line or "alacritty" in line:
        raise ValueError(f"staged command is not Foot-based: {key}")
    return line


def migrate(live: Path, target: Path, output: Path) -> int:
    original = live.read_text(encoding="utf-8")
    staged = target.read_text(encoding="utf-8").splitlines()
    result = original.splitlines(keepends=True)
    count = 0
    for key, legacy in LEGACY_COMMANDS:
        indices = [
            index for index, line in enumerate(result)
            if line.rstrip("\r\n") == legacy
        ]
        if len(indices) > 1:
            raise ValueError(f"duplicate legacy Awtarchy terminal command: {key}")
        if not indices:
            continue
        replacement = managed_line(staged, key)
        i = indices[0]
        ending = "\r\n" if result[i].endswith("\r\n") else ("\n" if result[i].endswith("\n") else "")
        result[i] = replacement + ending
        count += 1
    if count:
        output.write_text("".join(result), encoding="utf-8")
    return count


def main() -> int:
    if len(sys.argv) != 4:
        print("usage: migrate-foot-hyprland.py LIVE_HYPRLAND STAGED_HYPRLAND OUTPUT", file=sys.stderr)
        return 2
    try:
        count = migrate(*(Path(arg) for arg in sys.argv[1:]))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"Foot Hyprland migration: {exc}", file=sys.stderr)
        return 1
    if count:
        print(f"Migrated {count} known legacy Alacritty launch commands to Foot.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY_FOOT_HYPRLAND_FALLBACK
  fi
  [[ -f "$candidate" ]] || return 0

  if ! validate_candidate "$candidate" "$rel"; then
    warn "Migrated Foot Hyprland candidate failed validation."
    return 1
  fi
  chmod --reference="$live" "$candidate" || return 1

  for item in "${ROLLBACK_PATHS[@]:-}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$live" || return 1
    make_persistent_backup "$live" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  if ! atomic_copy "$candidate" "$live"; then
    return 1
  fi
  log "Updated preserved Awtarchy terminal commands to Foot without replacing personal Hyprland settings."
}

awtarchy_polkit_target_uid() {
  id -u "$TARGET_USER" 2>/dev/null
}

awtarchy_polkit_user_command() {
  local target_uid runtime_dir
  target_uid="$(awtarchy_polkit_target_uid)" || return 1
  runtime_dir="/run/user/${target_uid}"
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    runuser -u "$TARGET_USER" -- /usr/bin/env \
      HOME="$HOME_DIR" USER="$TARGET_USER" LOGNAME="$TARGET_USER" \
      XDG_RUNTIME_DIR="$runtime_dir" DBUS_SESSION_BUS_ADDRESS="unix:path=${runtime_dir}/bus" \
      "$@"
  else
    /usr/bin/env HOME="$HOME_DIR" USER="$TARGET_USER" LOGNAME="$TARGET_USER" \
      XDG_RUNTIME_DIR="$runtime_dir" DBUS_SESSION_BUS_ADDRESS="unix:path=${runtime_dir}/bus" \
      "$@"
  fi
}

awtarchy_polkit_recover_session_environment() {
  local target_uid runtime_dir line key value
  target_uid="$(awtarchy_polkit_target_uid)" || return 1
  runtime_dir="/run/user/${target_uid}"
  if [[ -z "${XDG_RUNTIME_DIR:-}" && -d "$runtime_dir" ]]; then
    export XDG_RUNTIME_DIR="$runtime_dir"
  fi
  if [[ -z "${DBUS_SESSION_BUS_ADDRESS:-}" && -S "${runtime_dir}/bus" ]]; then
    export DBUS_SESSION_BUS_ADDRESS="unix:path=${runtime_dir}/bus"
  fi

  # An optional compositor has no Hyprland signature. Do not recover one
  # left over in the user manager from a previous graphical session.
  local desktop="${XDG_CURRENT_DESKTOP:-}"
  case "${desktop,,}" in
    sway|umbriel)
      [[ -n "${WAYLAND_DISPLAY:-}" && -n "${XDG_SESSION_ID:-}" ]]
      return $?
      ;;
  esac
  if [[ -n "${WAYLAND_DISPLAY:-}" && -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" && -n "${XDG_SESSION_ID:-}" ]]; then
    return 0
  fi

  while IFS= read -r line; do
    [[ "$line" == *=* ]] || continue
    key="${line%%=*}"
    value="${line#*=}"
    [[ -n "$value" ]] || continue

    case "$key" in
      WAYLAND_DISPLAY)
        [[ -n "${WAYLAND_DISPLAY:-}" ]] || export WAYLAND_DISPLAY="$value"
        ;;
      HYPRLAND_INSTANCE_SIGNATURE)
        [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] || export HYPRLAND_INSTANCE_SIGNATURE="$value"
        ;;
      XDG_SESSION_ID)
        [[ -n "${XDG_SESSION_ID:-}" ]] || export XDG_SESSION_ID="$value"
        ;;
      XDG_CURRENT_DESKTOP)
        [[ -n "${XDG_CURRENT_DESKTOP:-}" ]] || export XDG_CURRENT_DESKTOP="$value"
        ;;
      XDG_SESSION_DESKTOP)
        [[ -n "${XDG_SESSION_DESKTOP:-}" ]] || export XDG_SESSION_DESKTOP="$value"
        ;;
      XDG_SESSION_TYPE)
        [[ -n "${XDG_SESSION_TYPE:-}" ]] || export XDG_SESSION_TYPE="$value"
        ;;
    esac
  done < <(awtarchy_polkit_user_command /usr/bin/systemctl --user show-environment 2>/dev/null || true)

  [[ -n "${WAYLAND_DISPLAY:-}" && -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" && -n "${XDG_SESSION_ID:-}" ]]
}

awtarchy_polkit_get_gnome_pids() {
  local target_uid pid resolved
  target_uid="$(awtarchy_polkit_target_uid)" || return 1
  while IFS= read -r pid; do
    [[ "$pid" =~ ^[1-9][0-9]*$ ]] || continue
    resolved="$(readlink -f -- "/proc/${pid}/exe" 2>/dev/null)" || continue
    [[ "$resolved" == "$AWTARCHY_GNOME_POLKIT_BIN" ]] || continue
    printf '%s\n' "$pid"
  done < <(pgrep -u "$target_uid" -f -- "$AWTARCHY_GNOME_POLKIT_BIN" 2>/dev/null || true)
}

awtarchy_polkit_stop_gnome() {
  local pid attempt active=""
  while IFS= read -r pid; do
    [[ -n "$pid" ]] || continue
    kill -TERM -- "$pid" 2>/dev/null || awtarchy_polkit_root /usr/bin/kill -TERM -- "$pid" 2>/dev/null || true
  done < <(awtarchy_polkit_get_gnome_pids)
  for attempt in {1..40}; do
    active="$(awtarchy_polkit_get_gnome_pids)"
    [[ -z "$active" ]] && return 0
    sleep 0.05
  done
  warn "Could not stop the exact polkit-gnome agent process."
  return 1
}

restore_legacy_polkit_gnome() {
  local target_uid runtime_dir attempt active=""
  [[ -x "$AWTARCHY_GNOME_POLKIT_BIN" && -f "$AWTARCHY_GNOME_POLKIT_BIN" && ! -L "$AWTARCHY_GNOME_POLKIT_BIN" ]] || return 1
  active="$(awtarchy_polkit_get_gnome_pids)"
  [[ -n "$active" ]] && return 0
  target_uid="$(awtarchy_polkit_target_uid)" || return 1
  runtime_dir="/run/user/${target_uid}"
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    runuser -u "$TARGET_USER" -- /usr/bin/env HOME="$HOME_DIR" USER="$TARGET_USER" LOGNAME="$TARGET_USER" \
      XDG_RUNTIME_DIR="$runtime_dir" DBUS_SESSION_BUS_ADDRESS="unix:path=${runtime_dir}/bus" \
      WAYLAND_DISPLAY="${WAYLAND_DISPLAY:-}" HYPRLAND_INSTANCE_SIGNATURE="${HYPRLAND_INSTANCE_SIGNATURE:-}" \
      /usr/bin/nohup "$AWTARCHY_GNOME_POLKIT_BIN" </dev/null >/dev/null 2>&1 &
  else
    /usr/bin/nohup "$AWTARCHY_GNOME_POLKIT_BIN" </dev/null >/dev/null 2>&1 &
  fi
  for attempt in {1..60}; do
    active="$(awtarchy_polkit_get_gnome_pids)"
    [[ -n "$active" ]] && return 0
    sleep 0.05
  done
  return 1
}

awtarchy_polkit_process_tree_has_agent() {
  local root_pid="$1" expected_python parent children_raw child child_exe
  local -a queue=() children=() argv=()
  expected_python="$(/usr/bin/readlink -f -- /usr/bin/python3 2>/dev/null)" || return 1
  queue=("$root_pid")

  while (( ${#queue[@]} > 0 )); do
    parent="${queue[0]}"
    queue=("${queue[@]:1}")
    children_raw=""
    if [[ -r "/proc/${parent}/task/${parent}/children" ]]; then
      IFS= read -r children_raw <"/proc/${parent}/task/${parent}/children" || true
    fi
    children=()
    IFS=' ' read -r -a children <<<"$children_raw"
    for child in "${children[@]}"; do
      [[ "$child" =~ ^[1-9][0-9]*$ ]] || continue
      queue+=("$child")
      child_exe="$(/usr/bin/readlink -f -- "/proc/${child}/exe" 2>/dev/null)" || continue
      [[ "$child_exe" == "$expected_python" ]] || continue
      argv=()
      mapfile -d '' -t argv <"/proc/${child}/cmdline" 2>/dev/null || continue
      if [[ "${argv[0]:-}" == /usr/bin/python3 \
        && "${argv[1]:-}" == -I \
        && "${argv[2]:-}" == "${AWTARCHY_POLKIT_RUNTIME_DIR}/agent.py" ]];
      then
        return 0
      fi
    done
  done
  return 1
}

awtarchy_polkit_verify_service_process() {
  local pid resolved expected_python
  local -a argv=()
  pid="$(awtarchy_polkit_user_command /usr/bin/systemctl --user show -p MainPID --value "$AWTARCHY_POLKIT_SERVICE_NAME" 2>/dev/null)" || return 1
  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
  expected_python="$(/usr/bin/readlink -f -- /usr/bin/python3 2>/dev/null)" || return 1
  resolved="$(/usr/bin/readlink -f -- "/proc/${pid}/exe" 2>/dev/null)" || return 1
  [[ "$resolved" == "$expected_python" ]] || return 1
  mapfile -d '' -t argv <"/proc/${pid}/cmdline" 2>/dev/null || return 1
  [[ "${argv[0]:-}" == /usr/bin/python3 \
    && "${argv[1]:-}" == -I \
    && "${argv[2]:-}" == "${AWTARCHY_POLKIT_RUNTIME_DIR}/agent.py" ]]
}

activate_awtarchy_polkit_agent() {
  local target_uid runtime_dir attempt restarts activation_rc=0
  target_uid="$(awtarchy_polkit_target_uid)" || return 1
  runtime_dir="/run/user/${target_uid}"

  # The optional compositor starts its own session-bound service at login.
  # Do not replace a running optional agent using stale Hyprland variables.
  local desktop="${XDG_CURRENT_DESKTOP:-}"
  case "${desktop,,}" in sway|umbriel) return 2 ;; esac
  awtarchy_polkit_recover_session_environment || return 2
  desktop="${XDG_CURRENT_DESKTOP:-}"
  case "${desktop,,}" in sway|umbriel) return 2 ;; esac
  [[ -S "${runtime_dir}/bus" && -n "${WAYLAND_DISPLAY:-}" && -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" && -n "${XDG_SESSION_ID:-}" ]] || return 2
  awtarchy_polkit_verify_runtime || return 1

  awtarchy_polkit_user_command /usr/bin/env \
    WAYLAND_DISPLAY="$WAYLAND_DISPLAY" \
    HYPRLAND_INSTANCE_SIGNATURE="$HYPRLAND_INSTANCE_SIGNATURE" \
    XDG_SESSION_ID="$XDG_SESSION_ID" \
    XDG_CURRENT_DESKTOP="${XDG_CURRENT_DESKTOP:-Hyprland}" \
    XDG_SESSION_TYPE="${XDG_SESSION_TYPE:-wayland}" \
    /usr/bin/systemctl --user import-environment \
    WAYLAND_DISPLAY HYPRLAND_INSTANCE_SIGNATURE XDG_SESSION_ID XDG_CURRENT_DESKTOP XDG_SESSION_TYPE >/dev/null || return 1

  awtarchy_polkit_user_command /usr/bin/systemctl --user daemon-reload || return 1
  awtarchy_polkit_user_command /usr/bin/systemctl --user disable "$AWTARCHY_POLKIT_SERVICE_NAME" >/dev/null 2>&1 || true
  awtarchy_polkit_user_command /usr/bin/systemctl --user stop "$AWTARCHY_POLKIT_SERVICE_NAME" >/dev/null 2>&1 || true
  awtarchy_polkit_user_command /usr/bin/systemctl --user reset-failed "$AWTARCHY_POLKIT_SERVICE_NAME" >/dev/null 2>&1 || true
  awtarchy_polkit_stop_gnome || return 1

  if ! awtarchy_polkit_user_command /usr/bin/systemctl --user start "$AWTARCHY_POLKIT_SERVICE_NAME"; then
    restore_legacy_polkit_gnome || true
    return 1
  fi

  for attempt in {1..25}; do
    if ! awtarchy_polkit_user_command /usr/bin/systemctl --user is-active --quiet "$AWTARCHY_POLKIT_SERVICE_NAME"; then
      activation_rc=1
      break
    fi
    sleep 0.20
  done
  restarts="$(awtarchy_polkit_user_command /usr/bin/systemctl --user show -p NRestarts --value "$AWTARCHY_POLKIT_SERVICE_NAME" 2>/dev/null || printf 'unknown')"
  if (( activation_rc != 0 )) || [[ ! "$restarts" =~ ^[0-9]+$ || "$restarts" -ne 0 ]] || ! awtarchy_polkit_verify_service_process; then
    awtarchy_polkit_user_command /usr/bin/systemctl --user stop "$AWTARCHY_POLKIT_SERVICE_NAME" >/dev/null 2>&1 || true
    restore_legacy_polkit_gnome || true
    warn "Awtarchy PolicyKit agent failed live activation; polkit-gnome was restored."
    return 1
  fi
  log "Awtarchy PolicyKit authentication agent is active."
}

remove_legacy_polkit_gnome_package() {
  local manifest tmp
  [[ -z "${TESTING_BRANCH:-}" ]] || { log "Git testing keeps polkit-gnome installed as an inactive emergency fallback."; return 0; }
  managed_package_recorded polkit-gnome || { log "polkit-gnome is not recorded as Awtarchy-owned; leaving the package installed but inactive."; return 0; }
  pacman -Qq polkit-gnome >/dev/null 2>&1 || return 0
  run_update_root /usr/bin/pacman -Rns --noconfirm polkit-gnome || { warn "Could not remove retired Awtarchy-owned polkit-gnome; leaving it installed but inactive."; return 0; }
  manifest="$(managed_packages_file)"
  [[ -r "$manifest" ]] || return 0
  tmp="$(mktemp)"
  grep -Fxv polkit-gnome "$manifest" >"$tmp" || true
  if ! cat -- "$tmp" | atomic_update_root_file_from_stdin 0644 0 0 "$manifest"; then
    rm -f -- "$tmp"
    warn "Removed polkit-gnome but could not update the Awtarchy package ownership manifest."
    return 0
  fi
  rm -f -- "$tmp"
  log "Removed retired Awtarchy-owned polkit-gnome package."
}

install_awtarchy_command_stage() {
  local install_dir="${HOME_DIR}/.local/share/awtarchy"
  local bin_dir="${HOME_DIR}/.local/bin"
  local state_dir="${HOME_DIR}/.local/state/awtarchy"
  local command_version_file="${state_dir}/command-version"
  local config_version_file="${state_dir}/config-version"
  local runtime_src="${REPO_DIR}/local/share/awtarchy/awtarchy-runtime.sh"
  local launcher_src="${REPO_DIR}/local/bin/awtarchy"
  local tag="" revision="" version_tmp=""

  [[ -f "$runtime_src" ]] || die "Missing Awtarchy runtime: ${runtime_src}"
  [[ -f "$launcher_src" ]] || die "Missing Awtarchy command: ${launcher_src}"
  bash -n "$runtime_src" || die "Awtarchy runtime failed Bash syntax validation."
  bash -n "$launcher_src" || die "Awtarchy command failed Bash syntax validation."

  create_directory "$install_dir"
  create_directory "$bin_dir"
  create_directory "$state_dir"

  local source_helper="${REPO_DIR}/local/share/awtarchy/awtarchy-source.py"
  if [[ -f "$source_helper" && ! -L "$source_helper" ]]; then
    retry_command run_as_target install -m 0644 "$source_helper" "${install_dir}/awtarchy-source.py"
  elif [[ -e "$HOME_DIR/.local/state/awtarchy/private-update-source.json" || -L "$HOME_DIR/.local/state/awtarchy/private-update-source.json" ]]; then
    die "Installer predates configured private source support."
  fi
  local vaur_helper="$REPO_DIR/local/share/awtarchy/awtarchy-vaur.py"
  if [[ -f "$vaur_helper" && ! -L "$vaur_helper" ]]; then
    retry_command run_as_target install -m 0644 "$vaur_helper" "${install_dir}/awtarchy-vaur.py"
  fi
  retry_command run_as_target install -m 0755 "$runtime_src" "${install_dir}/awtarchy-runtime.sh"
  retry_command run_as_target install -m 0755 "$launcher_src" "${bin_dir}/awtarchy"
  # Stable, published-release compositor manager for every installation.
  local stable_manager_src="${REPO_DIR}/local/share/awtarchy/awtarchy-compositor-stable.sh"
  local core_manager_src="${REPO_DIR}/local/share/awtarchy/awtarchy-compositor-manager.sh"
  for helper in "$stable_manager_src" "$core_manager_src"; do
    if [[ ! -f "$helper" || -L "$helper" ]] || ! bash -n "$helper"; then
      die "Missing or invalid stable compositor manager: $helper"
    fi
  done
  retry_command run_as_target install -m 0755 "$stable_manager_src" "${install_dir}/awtarchy-compositor-stable.sh"
  retry_command run_as_target install -m 0755 "$core_manager_src" "${install_dir}/awtarchy-compositor-core.sh"
  # A fresh Sway trial installation also receives the compositor menu.
  local compositor_helper="$REPO_DIR/local/share/awtarchy/awtarchy-compositor-manager.sh"
  local installed_helper="$install_dir/awtarchy-compositor-manager.sh"
  local compositor_branch=""
  if [[ -f "$compositor_helper" && ! -L "$compositor_helper" ]] && have git; then
    compositor_branch="$(run_as_target git -C "$REPO_DIR" branch --show-current 2>/dev/null || true)"
    if [[ "$compositor_branch" == SwayWM_Migration_Trial_Investigation ]]; then
      bash -n "$compositor_helper" || die "Sway compositor manager failed syntax validation."
      retry_command run_as_target install -m 0755 "$compositor_helper" "$installed_helper"
      printf '%s\n' "$REPO_DIR" |
        run_as_target tee "$state_dir/compositor-trial-source" >/dev/null
      run_as_target chmod 0644 "$state_dir/compositor-trial-source"
    fi
  fi

  tag="$(detect_installed_release_tag)"
  if have git && git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    revision="$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || true)"
  fi

  version_tmp="$(run_as_target mktemp --tmpdir="$state_dir" '.version.tmp.XXXXXX')"
  {
    printf 'tag=%s\n' "$tag"
    [[ -n "$revision" ]] && printf 'revision=%s\n' "$revision"
    printf 'installed_at=%s\n' "$(date -Iseconds)"
  } | run_as_target tee "$version_tmp" >/dev/null
  retry_command run_as_target install -m 0644 "$version_tmp" "$config_version_file"
  if [[ ${AWTARCHY_SKIP_SELF_UPDATE:-0} == 1 && -n $compositor_branch && $compositor_branch != main && $revision =~ ^[0-9a-f]{40}$ ]]; then
    printf 'tag=unreleased\nrevision=%s\nbranch=%s\ninstalled_at=%s\n' "$revision" "$compositor_branch" "$(date -Iseconds)" |
      run_as_target tee "$version_tmp" >/dev/null
  fi
  retry_command run_as_target install -m 0644 "$version_tmp" "$command_version_file"
  run_as_target rm -f -- "$version_tmp"

  # The remote self-updater tracks stable main. It must not silently downgrade
  # the Sway-aware installer/runtime during an unreleased compositor trial.
  if compositor_has_sway && [[ -f "${HOME_DIR}/.local/state/awtarchy/compositor-trial-source" ]]; then
    log "Existing branch-only Sway trial: leave branch updater installed until explicit stable update."
  elif [[ "${AWTARCHY_SKIP_SELF_UPDATE:-0}" != "1" ]]; then
    # Release-based Sway and Hyprland installers use the same main updater.
    log "Verifying the installed Awtarchy command against the current main updater..."
    if ! run_as_target env -u XDG_DATA_HOME -u XDG_STATE_HOME \
      HOME="$HOME_DIR" USER="$TARGET_USER" LOGNAME="$TARGET_USER" \
      "${bin_dir}/awtarchy" self-update
    then
      die "Could not verify the installed Awtarchy command against the current main updater."
    fi
  else
    log "Keeping the unreleased Quickshell conversion runtime installed for testing."
  fi

  if [[ $TARGET_USER != root ]] && grep -Fq 'ai_launchers_sync() {' "${bin_dir}/awtarchy"; then
    if ! run_as_target env -u XDG_DATA_HOME -u XDG_STATE_HOME HOME="$HOME_DIR" USER="$TARGET_USER" LOGNAME="$TARGET_USER" "${bin_dir}/awtarchy" ai launchers sync; then
      warn "AI launcher registration incomplete. Run awtarchy ai launchers sync as the desktop user."
    fi
  fi
  ok "Installed Awtarchy command: ${bin_dir}/awtarchy"
}

install_sway_session_stage() {
  compositor_has_sway || return 0
  local source="${REPO_DIR}/compositors/sway"
  local launcher="/usr/local/bin/awtarchy-sway-session"

  [[ -f "${source}/setup.sh" && ! -L "${source}/setup.sh" ]] \
    || die "Sway source unavailable in the selected checkout; refusing to substitute main or another branch."
  run_as_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    bash "${source}/setup.sh" --check \
    || die "Sway session preflight failed; existing Sway/Hyprland configs were not overwritten."

  [[ -f /usr/share/wayland-sessions/sway.desktop &&
     ! -L /usr/share/wayland-sessions/sway.desktop ]] \
    || die "Missing native Sway session from package; refusing a duplicate session."
  install -d -m 0755 -- /usr/local/bin
  if [[ ! -e "$launcher" && ! -L "$launcher" ]]; then
    install -m 0755 -- "${source}/session-launch.sh" "$launcher" \
      || die "Could not install the Sway session wrapper."
  fi
  run_as_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    bash "${source}/setup.sh" --install \
    || die "Sway session staging failed; Hyprland configuration was not removed."
  bash "${source}/legacy-session-cleanup.sh" apply "$REPO_DIR" \
    || die "Could not safely migrate the old duplicate Sway Ly entry."
  # Import explicit settings from the saved Hyprland Lua config if possible.
  # Existing Sway output rules and configs are never replaced.
  local sway_cfg="${HOME_DIR}/.config/sway/awtarchy-trial/config"
  if [[ -f "$sway_cfg" && ! -L "$sway_cfg" ]]; then
    if run_as_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 "${source}/import-hypr-monitors.py" --preview --from-saved; then
      run_as_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 "${source}/import-hypr-monitors.py" --apply --from-saved \
        || die "Saved Hyprland monitor import failed; Sway settings preserved."
    else
      log "No safe explicit saved Hyprland monitor layout to import; keeping Sway defaults."
    fi
  fi
  # Record exact managed source hashes and preserve imported Sway outputs.
  local sync_helper="${source}/sync.py"
  local sync_baseline="${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json"
  if [[ ! -e "$sync_baseline" && ! -L "$sync_baseline" ]]; then
    [[ -f "$sync_helper" && ! -L "$sync_helper" ]] ||
      die "Sway managed update helper missing from trial checkout."
    run_as_target env "HOME=${HOME_DIR}" \
      python3 "$sync_helper" record --repo "$REPO_DIR" \
      || die "Failed to record first Sway managed config baseline."
  fi
}

verify_installed_desktop_config_stage() {
  # Optional config directories may be absent from an incomplete checkout,
  # but the core desktop cannot be declared installed without these files.
  local -a required=(
    "${HOME_DIR}/.config/foot/foot.ini"
    "${HOME_DIR}/.config/quickshell/awtarchy/shell.qml"
  )
  if compositor_has_hyprland; then
    required+=("${HOME_DIR}/.config/hypr/hyprland.lua")
  fi
  if compositor_has_sway; then
    required+=("${HOME_DIR}/.config/sway/awtarchy-trial/config")
  fi

  local file
  for file in "${required[@]}"; do
    [[ -f "$file" ]] || die "Required desktop configuration was not installed: $file"
  done
}

seed_user_yazi_custom_lua() {
  # custom.lua is a one-time starter, never an Awtarchy-managed file.
  local template="$1" dir="${HOME_DIR}/.config/yazi" destination=""
  [[ -f "$template" && ! -L "$template" ]] || return 0
  [[ -d "$dir" && ! -L "$dir" ]] || return 1
  destination="$dir/custom.lua"
  [[ ! -e "$destination" && ! -L "$destination" ]] || return 0
  # No-clobber protects existing customizations, including across reinstalls.
  run_as_target cp -n -- "$template" "$destination" || return 1
  [[ -f "$destination" && ! -L "$destination" ]]
}

copy_awtarchy_configs_stage() {
  log "Copying Awtarchy configuration files..."
  create_directory "${HOME_DIR}/.config"

  local config_file
  for config_file in bashrc bash_profile; do
    local src="${REPO_DIR}/${config_file}"
    local dest="${HOME_DIR}/.${config_file}"
    [[ -f "$src" ]] || { warn "Missing ${src}. Skipping."; continue; }
    if [[ -f "$dest" ]]; then
      if [[ "$config_file" == "bashrc" && "$OVERWRITE_BASHRC" != "1" ]]; then warn "Keeping existing ${dest}"; continue; fi
      if [[ "$config_file" == "bash_profile" && "$OVERWRITE_BASH_PROFILE" != "1" ]]; then warn "Keeping existing ${dest}"; continue; fi
    fi
    retry_command run_as_target cp -- "$src" "$dest"
    if findmnt -n -o FSTYPE / | grep -qi btrfs; then
      run_as_target sed -i '/alias flatpak=.flatpak --user./ s/^/#/' "$dest" || true
    fi
    retry_command run_as_target chmod 0644 "$dest"
  done

  local -a config_dirs=(awtarchy hypr quickshell foot gtk-3.0 Kvantum fastfetch pcmanfm-qt yazi xdg-desktop-portal qt5ct qt6ct lsfg-vk wiremix cava micro ddcutil)
  local dir
  for dir in "${config_dirs[@]}"; do
    if [[ -d "${REPO_DIR}/config/${dir}" ]]; then
      if [[ "$dir" == awtarchy ]]; then
        local shared_src shared_dest directory helper
        # Shared scripts are self-contained and safe to stage for any supported
        # compositor. Never overwrite user-edited scripts or private settings.
        for directory in "${HOME_DIR}/.config/awtarchy" "${HOME_DIR}/.config/awtarchy/scripts"; do
          [[ ! -L "$directory" && ( ! -e "$directory" || -d "$directory" ) ]] ||
            die "Unsafe shared Awtarchy directory: $directory"
          create_directory "$directory"
        done
        for helper in default_applications.py default_terminal.sh screenshot_sound.sh play_pause.sh login_sound.sh foot_theme_live.py quickshell_theme_restore.sh theme_engine.py quickshell_application_state.sh idle_inhibitor_global.sh idle_media_guard.py ai_activity_guard.py obs_output_active.sh quickshell_lock_focus_monitor.sh quickshell_volume.sh awtwall.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh; do
          shared_src="${REPO_DIR}/config/awtarchy/scripts/$helper"
          shared_dest="${HOME_DIR}/.config/awtarchy/scripts/$helper"
          [[ -f "$shared_src" && ! -L "$shared_src" ]] ||
            die "Missing safe shared Awtarchy helper: $helper"
          if [[ -e "$shared_dest" || -L "$shared_dest" ]]; then
            if [[ -L "$shared_dest" || ! -f "$shared_dest" ]] ||
               ! run_as_target cmp -s -- "$shared_src" "$shared_dest"; then
              warn "PRESERVE personalized shared helper: $shared_dest"
            fi
          else
            retry_command run_as_target install -m 0755 -- "$shared_src" "$shared_dest" ||
              die "Could not install shared Awtarchy helper: $helper"
          fi
        done
      elif [[ "$dir" == hypr ]] && ! compositor_has_hyprland; then
        # Sway reuses Awtarchy desktop helpers, but Sway-only must not replace
        # existing Hyprland Lua/idle/privacy compositor configuration.
        log "Sway-only: preserving Hyprland compositor config; copying shared desktop helpers."
        create_directory "${HOME_DIR}/.config/hypr"
        local shared
        for shared in scripts themes sounds; do
          if [[ -d "${REPO_DIR}/config/hypr/${shared}" ]]; then
            retry_command run_as_target cp -r -- "${REPO_DIR}/config/hypr/${shared}" "${HOME_DIR}/.config/hypr/" || exit 1
          fi
        done
      elif [[ "$dir" == yazi ]]; then
        # Keep the tracked custom.lua starter out of normal managed copying.
        create_directory "${HOME_DIR}/.config/yazi"
        local yazi_source
        while IFS= read -r -d '' yazi_source; do
          [[ "${yazi_source##*/}" == custom.lua ]] && continue
          retry_command run_as_target cp -r -- "$yazi_source" "${HOME_DIR}/.config/yazi/" || exit 1
        done < <(find "${REPO_DIR}/config/yazi" -mindepth 1 -maxdepth 1 -print0)
      else
        retry_command run_as_target cp -r -- "${REPO_DIR}/config/${dir}" "${HOME_DIR}/.config/" || exit 1
      fi
    else
      warn "Missing config/${dir}; skipping."
    fi
  done

  if ! seed_user_yazi_custom_lua "${REPO_DIR}/config/yazi/custom.lua"; then
    warn "Could not create the optional Yazi custom.lua starter; existing personal files were preserved."
  fi

  local legacy_yazi_clipboard="${HOME_DIR}/.config/yazi/plugins/clipboard.yazi"
  if is_legacy_yazi_clipboard_plugin "$legacy_yazi_clipboard"; then
    log "Removing deprecated Awtarchy Yazi clipboard plugin..."
    run_as_target rm -rf -- "$legacy_yazi_clipboard" \
      || warn "Could not remove deprecated Yazi clipboard plugin: ${legacy_yazi_clipboard}"
  elif [[ -e "$legacy_yazi_clipboard" ]]; then
    warn "A custom Yazi clipboard.yazi plugin remains at ${legacy_yazi_clipboard}; Awtarchy left it untouched."
  fi

  if [[ -f "${HOME_DIR}/.config/yazi/package.toml" ]]; then
    if run_as_target env HOME="${HOME_DIR}" XDG_CONFIG_HOME="${HOME_DIR}/.config" sh -c 'command -v ya >/dev/null 2>&1'; then
      log "Installing Yazi plugins..."
      run_as_target env HOME="${HOME_DIR}" XDG_CONFIG_HOME="${HOME_DIR}/.config" ya pkg install \
        || warn "Could not install Yazi plugins automatically. Run 'ya pkg install' after setup."
    else
      warn "Yazi package helper 'ya' is unavailable; run 'ya pkg install' after installing Yazi."
    fi
  fi

  create_directory "${HOME_DIR}/.local/share/nwg-look"

  [[ -f "${REPO_DIR}/Xresources" ]] && retry_command run_as_target cp -- "${REPO_DIR}/Xresources" "${HOME_DIR}/.Xresources"
  [[ -f "${REPO_DIR}/config/mimeapps.list" ]] && retry_command run_as_target cp -- "${REPO_DIR}/config/mimeapps.list" "${HOME_DIR}/.config/"
  [[ -f "${REPO_DIR}/config/gamemode.ini" ]] && retry_command run_as_target cp -- "${REPO_DIR}/config/gamemode.ini" "${HOME_DIR}/.config/"
  [[ -f "${REPO_DIR}/local/share/nwg-look/gsettings" ]] && retry_command run_as_target cp -- "${REPO_DIR}/local/share/nwg-look/gsettings" "${HOME_DIR}/.local/share/nwg-look/"

  run_as_target chmod 0644 \
    "${HOME_DIR}/.Xresources" \
    "${HOME_DIR}/.config/mimeapps.list" \
    "${HOME_DIR}/.config/gamemode.ini" \
    "${HOME_DIR}/.local/share/nwg-look/gsettings" 2>/dev/null || true

  create_directory "${HOME_DIR}/.local/share/applications"
  if [[ -d "${REPO_DIR}/local/share/applications" ]]; then
    retry_command run_as_target cp -r "${REPO_DIR}/local/share/applications/." "${HOME_DIR}/.local/share/applications"
    run_as_target find "${HOME_DIR}/.local/share/applications" -type d -exec chmod 0755 {} +
    run_as_target find "${HOME_DIR}/.local/share/applications" -type f -exec chmod 0644 {} +
  fi

  local cursor_theme
  for cursor_theme in Bibata-Modern-Ice Bibata-Modern-Classic; do
    create_directory "${HOME_DIR}/.local/share/icons/${cursor_theme}"
    if [[ -d "/usr/share/icons/${cursor_theme}" ]]; then
      retry_command run_as_target cp -r "/usr/share/icons/${cursor_theme}/." "${HOME_DIR}/.local/share/icons/${cursor_theme}/"
      run_as_target find "${HOME_DIR}/.local/share/icons/${cursor_theme}" -type d -exec chmod 0755 {} +
      run_as_target find "${HOME_DIR}/.local/share/icons/${cursor_theme}" -type f -exec chmod 0644 {} +
    fi
  done

  install -d -m 755 /usr/share/icons/default
  cat > /usr/share/icons/default/index.theme <<'EOF'
[Icon Theme]
Inherits=Bibata-Modern-Classic
EOF
  chmod 644 /usr/share/icons/default/index.theme

  if have flatpak; then
    run_as_target flatpak override --user --env=GTK_CURSOR_THEME=Bibata-Modern-Classic || true
  fi

  create_directory "${HOME_DIR}/Pictures/wallpapers"
  create_directory "${HOME_DIR}/Pictures/Screenshots"
  local -a wallpapers=(awtarchy_geology.png awtarchy_space.png)
  local wallpaper
  for wallpaper in "${wallpapers[@]}"; do
    [[ -f "${REPO_DIR}/${wallpaper}" ]] || { warn "Missing ${wallpaper}; skipping."; continue; }
    retry_command run_as_target cp -- "${REPO_DIR}/${wallpaper}" "${HOME_DIR}/Pictures/wallpapers/"
    run_as_target chmod 0644 "${HOME_DIR}/Pictures/wallpapers/${wallpaper}"
  done

  for dir in "${config_dirs[@]}"; do
    # ~/.config/awtarchy contains private user preferences, including the
    # default-applications.json file. Never mass-chmod this directory.
    [[ "$dir" == awtarchy ]] && continue
    [[ -d "${HOME_DIR}/.config/${dir}" ]] || continue
    run_as_target find "${HOME_DIR}/.config/${dir}" -type d -exec chmod 0755 {} + 2>/dev/null || true
    run_as_target find "${HOME_DIR}/.config/${dir}" -type f -exec chmod 0644 {} + 2>/dev/null || true
  done
  if [[ -d "${HOME_DIR}/.config/hypr/scripts" ]]; then
    run_as_target find "${HOME_DIR}/.config/hypr/scripts" -type f -exec chmod +x {} + 2>/dev/null || true
  fi
  # Shared scripts are executable; user preferences remain private.
  local shared_helper
  for shared_helper in default_applications.py default_terminal.sh screenshot_sound.sh play_pause.sh login_sound.sh foot_theme_live.py quickshell_theme_restore.sh theme_engine.py quickshell_application_state.sh idle_inhibitor_global.sh idle_media_guard.py ai_activity_guard.py obs_output_active.sh quickshell_lock_focus_monitor.sh quickshell_volume.sh awtwall.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh; do
    if [[ -f "${HOME_DIR}/.config/awtarchy/scripts/$shared_helper" &&
          ! -L "${HOME_DIR}/.config/awtarchy/scripts/$shared_helper" ]]; then
      run_as_target chmod u+x -- "${HOME_DIR}/.config/awtarchy/scripts/$shared_helper" ||
        die "Could not set shared helper permissions: $shared_helper"
    fi
  done
  if [[ -d "${HOME_DIR}/.config/hypr/themes" ]]; then
    run_as_target find "${HOME_DIR}/.config/hypr/themes" -type f -exec chmod +x {} + 2>/dev/null || true
  fi
}


remove_legacy_shell_packages_stage() {
  local managed_file="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
  local marker="${HOME_DIR}/.local/state/awtarchy/quickshell-connectivity-migration-complete"
  local pkg tmp installed_names remaining_names cleanup_ok=1
  local -a obsolete=(waybar waybar-git fuzzel wlogout mako wofi network-manager-applet blueman)
  local -a installed=()

  if ! installed_names="$(pacman -Qq 2>/dev/null)"; then
    warn "Could not query exact installed package names; retired shell package cleanup will retry later."
    return 0
  fi
  for pkg in "${obsolete[@]}"; do
    grep -Fxq -- "$pkg" <<<"$installed_names" && installed+=("$pkg")
  done

  for pkg in "${installed[@]}"; do
    if is_cachyos_install && ! grep -Fxq -- "$pkg" "$managed_file" 2>/dev/null; then
      warn "Preserving untracked CachyOS desktop package: ${pkg}"
      continue
    fi
    log "Removing retired Awtarchy shell package: ${pkg}"
    if pacman -Rns --noconfirm "$pkg"; then
      if [[ -f "$managed_file" ]]; then
        tmp="$(mktemp)"
        grep -Fxv "$pkg" "$managed_file" >"$tmp" || true
        cat "$tmp" >"$managed_file"
        rm -f "$tmp"
      fi
    else
      cleanup_ok=0
      warn "Could not remove retired package ${pkg}; continuing conversion."
    fi
  done

  if (( cleanup_ok == 1 )); then
    if ! remaining_names="$(pacman -Qq 2>/dev/null)"; then
      cleanup_ok=0
    fi
    for pkg in "${obsolete[@]}"; do
      grep -Fxq -- "$pkg" <<<"$remaining_names" && cleanup_ok=0
    done
  fi

  if (( cleanup_ok == 1 )); then
    run_as_target install -d -m 0755 "$(dirname "$marker")"
    run_as_target touch "$marker"
    run_as_target chmod 0644 "$marker"
  fi
}


remove_legacy_shell_path_stage() {
  local dest="$1" candidate

  for candidate in "$dest" "${dest}.backup" "${dest}.backup."*; do
    [[ -e "$candidate" || -L "$candidate" ]] || continue
    run_as_target rm -rf -- "$candidate"
  done
}

remove_legacy_shell_files_stage() {
  # CachyOS may already have a user-owned desktop. Without ownership records,
  # deleting a familiar path (or its backups) is not safe.
  if is_cachyos_install; then
    log "CachyOS: preserving legacy desktop files, customizations and backups."
    return 0
  fi

  local scripts_dir="${HOME_DIR}/.config/hypr/scripts"
  local applications_dir="${HOME_DIR}/.local/share/applications"
  local obsolete

  for obsolete in \
    "${HOME_DIR}/.config/waybar" \
    "${HOME_DIR}/.config/fuzzel" \
    "${HOME_DIR}/.config/mako" \
    "${HOME_DIR}/.config/wlogout" \
    "${HOME_DIR}/.config/wofi" \
    "${HOME_DIR}/.cache/waybar" \
    "${HOME_DIR}/.cache/fuzzel" \
    "${HOME_DIR}/.cache/wofi"
  do
    remove_legacy_shell_path_stage "$obsolete"
  done

  for obsolete in "${HOME_DIR}/.cache/wofi-"*; do
    [[ -e "$obsolete" || -L "$obsolete" ]] || continue
    remove_legacy_shell_path_stage "$obsolete"
  done

  for obsolete in \
    cliphist-fuzzel.sh \
    cliphist-wofi.sh \
    fuzzel_toggle.sh \
    mako_dismiss.sh \
    waybar.sh \
    waybar_flip.sh \
    waybar_ready_sound.sh \
    waybar_restore_resume.sh \
    waybar_rotate.sh \
    waybar_toggle.sh \
    waybar_toggle_idle.sh \
    wlogout_toggle.sh
  do
    remove_legacy_shell_path_stage "${scripts_dir}/${obsolete}"
  done

  for obsolete in \
    hypr_quicksettings.desktop \
    waybar_flip.desktop \
    waybar_rotate.desktop \
    waybar_toggle.desktop
  do
    remove_legacy_shell_path_stage "${applications_dir}/${obsolete}"
  done
}

ask_optional_yes_no() {
  local prompt="$1" ans=""
  is_interactive || return 1
  while true; do
    printf '%s [y/n] ' "$prompt" >/dev/tty
    IFS= read -r ans </dev/tty || return 1
    case "$ans" in
      y|Y) return 0 ;;
      n|N) return 1 ;;
      *) printf '%s\n' 'Please answer y or n.' >/dev/tty ;;
    esac
  done
}

mic_suppression_helper_path() {
  local home="$1"
  printf '%s\n' "${home}/.config/hypr/scripts/mic_noise_suppression.sh"
}

run_mic_suppression_for_target() {
  local home="$1"
  shift
  local helper uid runtime_dir=""
  helper="$(mic_suppression_helper_path "$home")"
  [[ -x "$helper" && ! -L "$helper" ]] || {
    warn "Microphone suppression helper is unavailable: ${helper}"
    return 1
  }

  if [[ "${EUID}" -eq 0 ]]; then
    uid="$(id -u "$TARGET_USER" 2>/dev/null || true)"
    [[ "$uid" =~ ^[0-9]+$ ]] && runtime_dir="/run/user/${uid}"
    if [[ -n "$runtime_dir" && -d "$runtime_dir" ]]; then
      run_as_target env \
        "HOME=${home}" \
        "XDG_RUNTIME_DIR=${runtime_dir}" \
        "DBUS_SESSION_BUS_ADDRESS=unix:path=${runtime_dir}/bus" \
        "$helper" "$@"
    else
      run_as_target env "HOME=${home}" "$helper" "$@"
    fi
  else
    HOME="$home" "$helper" "$@"
  fi
}

configure_installer_mic_suppression_stage() {
  (( ENABLE_MIC_SUPPRESSION == 1 )) || return 0
  log "Configuring optional RNNoise microphone suppression (mono)..."
  pacman_install_one noise-suppression-for-voice \
    || die "Failed to install noise-suppression-for-voice."
  run_mic_suppression_for_target "$HOME_DIR" mono \
    || die "Could not configure RNNoise microphone suppression."
}

maybe_offer_mic_suppression_update() {
  local helper
  helper="$(mic_suppression_helper_path "$HOME_DIR")"
  [[ -x "$helper" && ! -L "$helper" ]] || return 0

  if run_mic_suppression_for_target "$HOME_DIR" is-configured >/dev/null 2>&1; then
    if ! run_mic_suppression_for_target "$HOME_DIR" ensure-default; then
      warn "RNNoise is configured, but Awtarchy could not select Noise Canceling source as the default microphone."
    fi
    log "Microphone noise suppression is already configured; skipping the optional setup prompt."
    return 0
  fi

  printf '%s\n' 'Optional microphone noise suppression is not currently configured.'
  printf '%s\n' 'RNNoise creates a virtual "Noise Canceling source" at 48 kHz; mono is recommended for normal microphones.'
  printf '%s\n' 'Applying it restarts PipeWire/WirePlumber, so active games, VOIP apps, browsers, OBS/recording software, and other audio clients may need restarting.'
  if ask_optional_yes_no "Enable RNNoise microphone suppression now?"; then
    run_mic_suppression_for_target "$HOME_DIR" mono \
      || warn "RNNoise setup did not complete. Existing audio configuration was otherwise left intact."
  fi
}
run_install() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --no-reboot) NO_REBOOT=1; shift ;;
      --dry-run|--test) DRY_RUN=1; NO_REBOOT=1; shift ;;
      -h|--help) usage; return 0 ;;
      *) die "Unknown install option: $1" ;;
    esac
  done

  local rc
  set +e
  run_install_questionnaire
  rc=$?
  set -e
  if (( rc != 0 )); then
    if (( rc == 2 )); then
      if (( TOP_MENU_ACTIVE == 0 )); then
        top_menu
      fi
      return 2
    fi
    return "$rc"
  fi
  if (( DRY_RUN == 1 )); then
    print_install_dry_run_plan
    return 0
  fi
  # Preserve an existing user's choice. A brand-new interactive setup offers
  # recommended VAUR checks with Yes as the default, never during dry-run.
  local vaur_offer=offer-fresh
  if [[ -e "$HOME_DIR/.local/state/awtarchy/config-version" ||
        -e "$HOME_DIR/.local/bin/awtarchy" ||
        -d "$HOME_DIR/.config/hypr/awtarchy" ||
        -d "$HOME_DIR/.config/sway/awtarchy" ||
        -d "$HOME_DIR/.config/umbriel/awtarchy" ]]; then
    vaur_offer=offer-existing
  fi
  prepare_base_install
  if compositor_has_sway; then
    [[ -f "${REPO_DIR}/compositors/sway/setup.sh" && ! -L "${REPO_DIR}/compositors/sway/setup.sh" ]] \
      || die "Sway selected, but selected checkout is missing the Sway trial. Use the exact Sway migration branch."
  fi
  install_arch_repo_apps_stage
  install_sway_repo_dependencies_stage
  install_desktop_core_dependencies_stage
  local vaur_helper="$REPO_DIR/local/share/awtarchy/awtarchy-vaur.py"
  if [[ -t 0 && -f "$vaur_helper" && ! -L "$vaur_helper" &&
        ! -e "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -L "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -e "$HOME_DIR/.local/state/awtarchy/vaur-advisory.disabled" &&
        ! -L "$HOME_DIR/.local/state/awtarchy/vaur-advisory.disabled" ]]; then
    run_as_target /usr/bin/python3 -I -B "$vaur_helper" "$vaur_offer" || {
      local offer_rc=$?
      (( offer_rc != 130 )) || return 130
      warn "VAUR preference could not be recorded. Local aur-scanner remains mandatory."
    }
  fi
  if [[ "$IS_LAPTOP" == true && "$IS_VM" == false ]]; then
    reconcile_power_profile_backend "$REPO_DIR"
  fi
  install_aur_repo_apps_stage
  # Fresh installs must honor the AUR picker, including a declined cursor package.
  AWTARCHY_MIGRATION_INSTALLED_ONLY=1 migrate_cheese_to_snapshot_stage \
    "${REPO_DIR}/local/share/awtarchy/awtarchy-package-reconcile.sh" \
    "${BASH_SOURCE[0]}"
  install_flatpak_apps_stage
  if [[ "$INSTALL_GPU" == 1 && "$IS_VM" == false ]]; then
    install_gpu_dependencies_main
  else
    warn "Skipping GPU driver automation."
  fi
  install_micro_themes_stage
  enable_keyring_pam_stage
  install_ly_stage
  if (( INSTALL_LY == 1 )); then
    cleanup_legacy_keyring_pam_stage "$REPO_DIR"
  fi
  copy_awtarchy_configs_stage
  install_sway_session_stage
  verify_installed_desktop_config_stage
  # Apply the GPU-specific cursor policy to the installed managed Hyprland file.
  # The installer checkout may be root-owned; pass the trusted helper via stdin.
  local gpu_cursor_helper="${REPO_DIR}/local/share/awtarchy/awtarchy-gpu-cursor.py"
  if compositor_has_hyprland && [[ -f "$gpu_cursor_helper" && ! -L "$gpu_cursor_helper" ]]; then
    run_as_target python3 - --config "${HOME_DIR}/.config/hypr/hyprland.lua" <"$gpu_cursor_helper" \
      || die "Could not apply the GPU-specific Hyprland cursor policy."
  fi
  # CachyOS sources its stock Fish greeting from the user's config.fish.
  # Respect custom greetings; adjust only the untouched distro template.
  local cachyos_fish_helper="${REPO_DIR}/local/share/awtarchy/cachyos-fish-greeting.py"
  if [[ -f "$cachyos_fish_helper" && ! -L "$cachyos_fish_helper" ]]; then
    # Read the helper as root: the installer checkout may be under a private
    # root-owned temp directory. Python and all writes still run as the user.
    run_as_target env "HOME=${HOME_DIR}" python3 - --home "$HOME_DIR" <"$cachyos_fish_helper" \
      || warn "Could not adjust CachyOS's stock Fish greeting; the existing shell config was preserved."
  fi
  if compositor_has_hyprland; then
    configure_sunshine_awtarchy_hook_stage
  fi
  configure_installer_mic_suppression_stage
  if compositor_has_hyprland || compositor_has_sway; then
    install_awtarchy_polkit_agent_runtime "$REPO_DIR" || die "Could not install the Awtarchy PolicyKit authentication runtime."
  fi
  remove_legacy_shell_files_stage
  install_awtarchy_command_stage
  remove_legacy_shell_packages_stage
  if compositor_has_hyprland; then
    migrate_retired_hyprlock_stage "$REPO_DIR"
  fi

  ok "Setup complete. Rebooting now."
  if (( NO_REBOOT == 1 )) || [[ "${AWTARCHY_NO_REBOOT:-0}" == "1" ]]; then
    warn "Reboot skipped because --no-reboot or AWTARCHY_NO_REBOOT=1 was set."
  else
    sleep 1
    reboot
  fi
}

run_backup_cleaner_entry() {
  if [[ "${EUID}" -eq 0 ]]; then
    local target=""
    if [[ -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
      target="${SUDO_USER}"
    else
      # Issue #106: fail closed instead of guessing the first uid>=1000
      # account; the cleaner deletes backups in the target user's home.
      die "Do not run the Awtarchy backup cleaner directly as root. Run awtarchy as your normal user, or via sudo from that user's account."
    fi
    [[ -n "$target" ]] || die "Could not determine normal user for backup cleaner."
    exec runuser -u "$target" -- bash "${BASH_SOURCE[0]}" __backup-cleaner "$@"
  fi
  update_backup_cleaner_main "$@"
}

top_menu() {
  local choice rc
  TOP_MENU_ACTIVE=1

  while true; do
    choice="$(single_select_menu "Awtarchy" 0 \
      "Install Awtarchy" \
      "Dry-run Awtarchy install plan" \
      "Update configs (preserve personal customizations)" \
      "Reset configs (clean-slate managed files)" \
      "Clean Awtarchy backup files" \
      "Exit")" || exit 0

    case "$choice" in
      0)
        if run_install; then
          :
        else
          rc=$?
          (( rc == 2 )) || return "$rc"
        fi
        ;;
      1)
        if run_install --dry-run; then
          :
        else
          rc=$?
          (( rc == 2 )) || return "$rc"
        fi
        ;;
      2)
        update_reset_backup_main --mode preserve
        ;;
      3)
        update_reset_backup_main --mode clean
        ;;
      4)
        run_backup_cleaner_entry
        ;;
      *)
        exit 0
        ;;
    esac
  done
}

install_gpu_dependencies_main() {
set -euo pipefail
IFS=$'\n\t'

# install_GPU_dependencies.sh
# - Safe when called from a root-run install.sh (sudo)
# - Detects AMD/Intel/NVIDIA and installs correct Vulkan stack
# - NVIDIA:
#   - Uses nvidia-open* from official repos for modern GPUs (Turing+/RTX/GTX16 and newer)
#   - Uses AUR legacy branches when NVIDIA legacy page indicates (470/390/340)
#   - Uses 580xx (AUR) for Pascal/Maxwell/Volta class GPUs (per Arch 590 transition notice)
# - Removes conflicting NVIDIA packages before switching
# - Ensures modeset:
#     * modprobe:  options nvidia_drm modeset=1
#     * bootloader cmdline: nvidia-drm.modeset=1 (adds if missing)
# - Rebuilds initramfs (mkinitcpio/dracut)
# - Patches Hyprland config NVIDIA env lines (best-effort; no cursor no_hardware_cursors edits)
# - Dry-run/testing:
#     * --dry-run/--test prints a plan + every command that would run, without changing the system
#     * --nvidia/--amd/--intel forces a GPU path (useful for testing without hardware detection)

ts(){ date +%F_%H%M%S; }
log(){ printf '%s\n' "$*"; }
warn(){ printf 'WARN: %s\n' "$*" >&2; }
die(){ printf 'ERROR: %s\n' "$*" >&2; exit 1; }
have(){ command -v "$1" >/dev/null 2>&1; }

DO_UPGRADE=0
INSTALL_LIB32=1
INSTALL_OPENCL=0
PATCH_BOOTLOADERS=0
WRITE_MODPROBE_MODESET=1
WRITE_BLACKLIST_NOUVEAU=1
PATCH_MKINITCPIO_MODULES=0

DRY_RUN=0
FORCE_GPU=""
NVIDIA_TOUCHED=0

KPARAM_A="nvidia-drm.modeset=1"
KPARAM_B="nvidia_drm.modeset=1" # accepted if user already has it, but we add hyphen form

usage(){
  cat >&2 <<'EOF'
Usage: install_GPU_dependencies.sh [options]
  --upgrade                  pacman -Syu (default: off)
  --no-lib32                 skip lib32 packages
  --opencl                   attempt OpenCL packages
  --dry-run, --test          print plan + actions; do not install/remove/write/rebuild
  --nvidia                   force NVIDIA path (skips lspci detection + legacy branch lookup)
  --amd                      force AMD path (skips lspci detection)
  --intel                    force Intel path (skips lspci detection)
  --no-bootloader-patch      do not patch systemd-boot/grub/limine cmdline
  --no-modprobe-modeset      do not write /etc/modprobe.d/nvidia-drm.conf
  --no-blacklist-nouveau     do not write /etc/modprobe.d/blacklist-nouveau.conf
  --no-mkinitcpio-modules    do not edit mkinitcpio MODULES for early NVIDIA modules
EOF
}

while (($#)); do
  case "$1" in
    -h|--help) usage; return 0 ;;
    --upgrade) DO_UPGRADE=1; shift ;;
    --no-lib32) INSTALL_LIB32=0; shift ;;
    --opencl) INSTALL_OPENCL=1; shift ;;
    --dry-run|--test) DRY_RUN=1; shift ;;
    --nvidia) FORCE_GPU="nvidia"; shift ;;
    --amd) FORCE_GPU="amd"; shift ;;
    --intel) FORCE_GPU="intel"; shift ;;
    --no-bootloader-patch) PATCH_BOOTLOADERS=0; shift ;;
    --no-modprobe-modeset) WRITE_MODPROBE_MODESET=0; shift ;;
    --no-blacklist-nouveau) WRITE_BLACKLIST_NOUVEAU=0; shift ;;
    --no-mkinitcpio-modules) PATCH_MKINITCPIO_MODULES=0; shift ;;
    *) warn "Ignoring unknown arg: $1"; shift ;;
  esac
done

print_cmd(){
  printf 'DRY-RUN: '
  printf '%q ' "$@"
  printf '\n'
}

# ---------- privilege + user context ----------
EUID_NOW="${EUID:-$(id -u)}"
RUN_USER=""
USER_HOME=""

if [[ "$EUID_NOW" -eq 0 ]]; then
  RUN_USER="${SUDO_USER:-}"
  if [[ -z "$RUN_USER" || "$RUN_USER" == "root" ]]; then
    # Issue #106: fail closed instead of guessing the first uid>=1000
    # account; AUR builds must never run in another user's home context on a
    # multi-user machine. The explicit updater test harness (root with
    # AWTARCHY_TEST_TARGET_USER=root) is the only sanctioned context.
    [[ "${AWTARCHY_TEST_TARGET_USER:-}" == "root" ]] ||
      die "Do not run Awtarchy AUR maintenance directly as root. Run awtarchy as your normal user, or via sudo from that user's account."
    RUN_USER="root"
  fi
else
  RUN_USER="${USER:-}"
fi

[[ -n "$RUN_USER" ]] || die "Unable to determine RUN_USER (non-root user) for AUR builds."

USER_HOME="$(getent passwd "$RUN_USER" | awk -F: '{print $6}')"
[[ -n "$USER_HOME" ]] || die "Unable to determine HOME for user: $RUN_USER"

as_root(){
  if (( DRY_RUN )); then
    print_cmd "$@"
    return 0
  fi
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    "$@"
  else
    have sudo || die "sudo not found"
    sudo -v
    sudo "$@"
  fi
}

as_user(){
  if (( DRY_RUN )); then
    printf 'DRY-RUN: (as_user %s) ' "${RUN_USER:-?}"
    printf '%q ' "$@"
    printf '\n'
    return 0
  fi
  if [[ "${EUID:-$(id -u)}" -eq 0 ]]; then
    have sudo || die "sudo not found (needed to run as $RUN_USER)"
    sudo -u "$RUN_USER" -H env HOME="$USER_HOME" USER="$RUN_USER" LOGNAME="$RUN_USER" "$@"
  else
    "$@"
  fi
}

backup_root_file(){
  local f
  f="$1"
  [[ -f "$f" ]] || return 0
  as_root cp -a "$f" "${f}.bak.$(ts)"
}

multilib_enabled(){
  command -v pacman-conf >/dev/null 2>&1 || return 1
  pacman-conf --repo-list 2>/dev/null | grep -Fxq multilib
}

pacman_install(){
  local -a newly_managed=()
  local package=""
  for package in "$@"; do
    pacman -Qq "$package" >/dev/null 2>&1 || newly_managed+=("$package")
  done

  as_root pacman -S --needed --noconfirm "$@"

  if (( ${#newly_managed[@]} )); then
    as_root install -d -m 0755 /var/lib/awtarchy
    as_root touch /var/lib/awtarchy/managed-packages
    for package in "${newly_managed[@]}"; do
      pacman -Qq "$package" >/dev/null 2>&1 || continue
      if ! grep -Fxq "$package" /var/lib/awtarchy/managed-packages 2>/dev/null; then
        printf '%s\n' "$package" | as_root tee -a /var/lib/awtarchy/managed-packages >/dev/null
      fi
    done
    as_root sh -c 'LC_ALL=C sort -u -o /var/lib/awtarchy/managed-packages /var/lib/awtarchy/managed-packages && chmod 0644 /var/lib/awtarchy/managed-packages'
  fi
}

pacman_remove(){
  as_root pacman -Rns --noconfirm "$@"
}

ensure_tools(){
  pacman_install git base-devel curl pciutils
}

detect_gpu_lines(){
  if [[ -n "${FORCE_GPU:-}" ]]; then
    return 0
  fi
  if ! have lspci; then
    if (( DRY_RUN )); then
      warn "lspci not found; in dry-run, use --nvidia/--amd/--intel for deterministic testing."
      return 0
    fi
    pacman_install pciutils
  fi
  lspci -nn | grep -Ei 'VGA compatible controller|3D controller|Display controller|2D controller' || true
}

extract_pci_ids_for_vendor(){
  local lines vid
  lines="$1"
  vid="$2"
  grep -Eio "\[$vid:[0-9a-fA-F]{4}\]" <<<"$lines" \
    | tr -d '[]' \
    | awk -F: '{print toupper($2)}' \
    | sort -u
}

# ---------- AUR helper bootstrap ----------
bootstrap_yay(){
  if (( DRY_RUN )); then
    log "DRY-RUN: would bootstrap yay (AUR helper) if needed"
    return 0
  fi

  have yay && return 0
  have paru && return 0

  ensure_tools

  local tmp
  tmp="$(mktemp -d)"
  as_root chown -R "$RUN_USER:$RUN_USER" "$tmp"

  as_user bash -lc "cd '$tmp' && git clone https://aur.archlinux.org/yay.git && cd yay && makepkg -s --noconfirm --needed"

  local pkg
  pkg="$(find "$tmp/yay" -maxdepth 1 -type f -name '*.pkg.tar*' ! -name '*-debug*' | head -n1 || true)"
  [[ -n "$pkg" ]] || die "Failed to build yay from AUR."

  as_root pacman -U --noconfirm --needed "$pkg"
  have yay || die "yay bootstrap failed."
  rm -rf "$tmp"
}

aur_install(){
  if (( DRY_RUN )); then
    log "DRY-RUN: would AUR install: $*"
    return 0
  fi

  local -a newly_managed=()
  local package=""
  for package in "$@"; do
    pacman -Qq "$package" >/dev/null 2>&1 || newly_managed+=("$package")
  done

  install_aur_with_scanner "$@" || return $?

  if (( ${#newly_managed[@]} )); then
    as_root install -d -m 0755 /var/lib/awtarchy
    as_root touch /var/lib/awtarchy/managed-packages
    for package in "${newly_managed[@]}"; do
      pacman -Qq "$package" >/dev/null 2>&1 || continue
      if ! grep -Fxq "$package" /var/lib/awtarchy/managed-packages 2>/dev/null; then
        printf '%s\n' "$package" | as_root tee -a /var/lib/awtarchy/managed-packages >/dev/null
      fi
    done
    as_root sh -c 'LC_ALL=C sort -u -o /var/lib/awtarchy/managed-packages /var/lib/awtarchy/managed-packages && chmod 0644 /var/lib/awtarchy/managed-packages'
  fi
}
# ---------- kernel detection (Arch + Cachy variants) ----------
detect_kernel_pkgs(){
  # Prefer real installed kernel pkgbases from /usr/lib/modules (works for Cachy variants, custom kernels).
  local -a bases=()
  if [[ -d /usr/lib/modules ]]; then
    local f b
    shopt -s nullglob
    for f in /usr/lib/modules/*/pkgbase; do
      [[ -f "$f" ]] || continue
      b="$(<"$f")"
      [[ -n "$b" ]] && bases+=("$b")
    done
    shopt -u nullglob
  fi
  if ((${#bases[@]})); then
    printf '%s\n' "${bases[@]}" | sort -u
    return 0
  fi
  # Fallback: best-effort via installed package names
  pacman -Qq 2>/dev/null | grep -E '^linux($|-lts$|-zen$|-hardened$|-cachyos($|-.*$))' | sort -u || true
}

headers_for_kernel(){
  local k
  k="$1"
  case "$k" in
    linux) echo linux-headers ;;
    linux-lts) echo linux-lts-headers ;;
    linux-zen) echo linux-zen-headers ;;
    linux-hardened) echo linux-hardened-headers ;;
    linux-cachyos) echo linux-cachyos-headers ;;
    *) echo "${k}-headers" ;;
  esac
}

install_headers_for_installed_kernels(){
  local want_dkms="${1:-1}"
  (( want_dkms )) && pacman_install dkms

  local -a kernels=()
  mapfile -t kernels < <(detect_kernel_pkgs)

  if ((${#kernels[@]}==0)); then
    pacman_install linux-headers || true
    return 0
  fi

  local k hp
  for k in "${kernels[@]}"; do
    # The signed EAC kernel must never build unsigned DKMS modules.
    [[ "$k" != linux-cachyos-eac ]] || continue
    hp="$(headers_for_kernel "$k")"
    if pacman -Si "$hp" >/dev/null 2>&1; then
      pacman_install "$hp"
    else
      warn "Headers pkg not found: $hp (kernel: $k)"
    fi
  done
}

try_install_linux_firmware_nvidia(){
  # Only installs if the package exists in enabled repos (safe on vanilla Arch).
  if pacman -Si linux-firmware-nvidia >/dev/null 2>&1; then
    pacman_install linux-firmware-nvidia || true
  fi
}

kernel_pkgbases_counts(){
  # prints: "<cachy_count> <other_count>"
  local cc=0 oc=0 k
  while IFS= read -r k; do
    [[ -n "$k" ]] || continue
    if [[ "$k" == linux-cachyos* ]]; then
      ((cc++))
    else
      ((oc++))
    fi
  done < <(detect_kernel_pkgs)
  printf '%s %s\n' "$cc" "$oc"
}


nvidia_should_defer_boot_integration(){
  local cc oc
  read -r cc oc < <(kernel_pkgbases_counts)
  (( cc == 0 && oc > 0 ))
}

cachyos_prebuilt_nvidia_open_pkgs(){
  # If Cachy repos are enabled and per-kernel packages exist for every installed Cachy kernel,
  # return the list. Otherwise return non-zero to trigger DKMS fallback.
  local -a kernels=()
  mapfile -t kernels < <(detect_kernel_pkgs | awk '/^linux-cachyos/ {print}')
  ((${#kernels[@]})) || return 1

  local -a pkgs=()
  local k p
  for k in "${kernels[@]}"; do
    p="${k}-nvidia-open"
    pacman -Si "$p" >/dev/null 2>&1 || return 1
    pkgs+=("$p")
  done
  printf '%s\n' "${pkgs[@]}"
}

# ---------- NVIDIA conflict removal ----------
nvidia_conflict_regex(){
  # Used for both listing and removal.
  printf '%s' '^(nvidia|nvidia-lts|nvidia-dkms|nvidia-open|nvidia-open-lts|nvidia-open-dkms|nvidia-lts-open|nvidia-utils|lib32-nvidia-utils|nvidia-settings|egl-wayland|opencl-nvidia|lib32-opencl-nvidia|libva-nvidia-driver|linux-cachyos[^[:space:]]*-nvidia-open|linux-cachyos[^[:space:]]*-nvidia|nvidia-[0-9]{3}xx.*|lib32-nvidia-[0-9]{3}xx.*|opencl-nvidia-[0-9]{3}xx.*|lib32-opencl-nvidia-[0-9]{3}xx.*)$'
}

list_installed_nvidia_packages(){
  local re
  re="$(nvidia_conflict_regex)"
  pacman -Qq 2>/dev/null | grep -E "$re" | sort -u || true
}

remove_all_nvidia_packages(){
  local -a pkgs=()
  mapfile -t pkgs < <(list_installed_nvidia_packages)
  ((${#pkgs[@]})) || return 0
  pacman_remove "${pkgs[@]}"
}

# ---------- modeset configuration ----------
write_blacklist_nouveau(){
  (( WRITE_BLACKLIST_NOUVEAU )) || return 0
  local f
  f="/etc/modprobe.d/blacklist-nouveau.conf"
  backup_root_file "$f"
  as_root install -d -m 0755 /etc/modprobe.d
  as_root bash -lc "cat > '$f' <<'EOF'
blacklist nouveau
options nouveau modeset=0
EOF"
}

write_modprobe_modeset(){
  (( WRITE_MODPROBE_MODESET )) || return 0
  local f
  f="/etc/modprobe.d/nvidia-drm.conf"
  backup_root_file "$f"
  as_root install -d -m 0755 /etc/modprobe.d
  as_root bash -lc "printf '%s\n' 'options nvidia_drm modeset=1' > '$f'"
}

patch_systemd_boot_entries(){
  local dir
  dir="/boot/loader/entries"
  [[ -d "$dir" ]] || return 0

  local e tmp
  shopt -s nullglob
  for e in "$dir"/*.conf; do
    backup_root_file "$e"
    tmp="$(mktemp)"
    awk -v kpA="$KPARAM_A" -v kpB="$KPARAM_B" '
      /^[[:space:]]*options[[:space:]]+/ {
        if (index($0,kpA) || index($0,kpB)) { print; next }
        print $0 " " kpA
        next
      }
      { print }
    ' "$e" >"$tmp"
    as_root install -m 0644 "$tmp" "$e"
    rm -f "$tmp"
  done
  shopt -u nullglob
}

patch_grub_default(){
  local f
  f="/etc/default/grub"
  [[ -f "$f" ]] || return 0

  backup_root_file "$f"

  local tmp line
  tmp="$(mktemp)"
  while IFS= read -r line; do
    if [[ "$line" == GRUB_CMDLINE_LINUX_DEFAULT=* ]]; then
      local v q
      v="${line#*=}"
      q=""
      if [[ "${v:0:1}" == "\"" && "${v: -1}" == "\"" ]]; then
        q="\""
        v="${v:1:${#v}-2}"
      elif [[ "${v:0:1}" == "'" && "${v: -1}" == "'" ]]; then
        q="'"
        v="${v:1:${#v}-2}"
      fi

      if [[ "$v" == *"$KPARAM_A"* || "$v" == *"$KPARAM_B"* ]]; then
        printf '%s\n' "$line" >>"$tmp"
      else
        v="${v% }"
        v="$v $KPARAM_A"
        printf 'GRUB_CMDLINE_LINUX_DEFAULT=%s%s%s\n' "$q" "$v" "$q" >>"$tmp"
      fi
    else
      printf '%s\n' "$line" >>"$tmp"
    fi
  done <"$f"

  as_root install -m 0644 "$tmp" "$f"
  rm -f "$tmp"

  if have grub-mkconfig; then
    if [[ -f /boot/grub/grub.cfg ]]; then
      as_root grub-mkconfig -o /boot/grub/grub.cfg || true
    elif [[ -f /boot/grub2/grub.cfg ]]; then
      as_root grub-mkconfig -o /boot/grub2/grub.cfg || true
    fi
  fi
}

patch_limine(){
  local f=""
  local -a candidates=(
    "/boot/limine/limine.conf"
    "/boot/limine.conf"
    "/boot/EFI/limine/limine.conf"
    "/boot/limine/limine.cfg"
    "/boot/limine.cfg"
  )

  local c
  for c in "${candidates[@]}"; do
    [[ -f "$c" ]] || continue
    f="$c"
    break
  done
  [[ -n "$f" ]] || return 0

  backup_root_file "$f"

  local tmp line
  tmp="$(mktemp)"
  while IFS= read -r line; do
    if [[ "$line" =~ ^[[:space:]]*cmdline:[[:space:]]* ]]; then
      if [[ "$line" == *"$KPARAM_A"* || "$line" == *"$KPARAM_B"* ]]; then
        printf '%s\n' "$line" >>"$tmp"
      else
        printf '%s %s\n' "$line" "$KPARAM_A" >>"$tmp"
      fi
    elif [[ "$line" =~ ^[[:space:]]*(CMDLINE|KERNEL_CMDLINE)[[:space:]]*= ]]; then
      if [[ "$line" == *"$KPARAM_A"* || "$line" == *"$KPARAM_B"* ]]; then
        printf '%s\n' "$line" >>"$tmp"
      else
        printf '%s %s\n' "$line" "$KPARAM_A" >>"$tmp"
      fi
    else
      printf '%s\n' "$line" >>"$tmp"
    fi
  done <"$f"

  as_root install -m 0644 "$tmp" "$f"
  rm -f "$tmp"
}

patch_bootloaders(){
  (( PATCH_BOOTLOADERS )) || return 0
  patch_systemd_boot_entries
  patch_grub_default
  patch_limine
}

patch_mkinitcpio_modules(){
  (( PATCH_MKINITCPIO_MODULES )) || return 0
  local f
  f="/etc/mkinitcpio.conf"
  [[ -f "$f" ]] || return 0

  backup_root_file "$f"

  local tmp line
  tmp="$(mktemp)"
  while IFS= read -r line; do
    if [[ "$line" == MODULES=\(*\) ]]; then
      local inside oldifs
      inside="${line#MODULES=(}"
      inside="${inside%)}"

      local -a mods=()
      oldifs="$IFS"
      IFS=' '
      read -r -a mods <<<"$inside"
      IFS="$oldifs"

      local -a need=(nvidia nvidia_modeset nvidia_uvm nvidia_drm)
      local n
      for n in "${need[@]}"; do
        if ! printf '%s\n' "${mods[@]}" | grep -qx "$n"; then
          mods+=("$n")
        fi
      done

      local joined
      IFS=' '
      joined="${mods[*]}"
      IFS="$oldifs"

      printf 'MODULES=(%s)\n' "$joined" >>"$tmp"
    else
      printf '%s\n' "$line" >>"$tmp"
    fi
  done <"$f"

  as_root install -m 0644 "$tmp" "$f"
  rm -f "$tmp"
}

rebuild_initramfs(){
  if (( DRY_RUN )); then
    log "DRY-RUN: would rebuild initramfs (mkinitcpio/dracut)"
    return 0
  fi
  if have mkinitcpio; then
    as_root mkinitcpio -P
    return 0
  fi
  if have dracut; then
    as_root dracut --regenerate-all --force
    return 0
  fi
  warn "No mkinitcpio/dracut found; skipping initramfs rebuild."
}

# Uncomment/enable a specific Hyprland env line if present commented, otherwise append it.
ensure_hypr_env_active(){
  local conf key val tmp
  conf="$1"
  key="$2"
  val="$3"

  if grep -qE "^[[:space:]]*env[[:space:]]*=[[:space:]]*${key}[[:space:]]*,[[:space:]]*${val}([[:space:]]*#.*)?[[:space:]]*$" "$conf"; then
    return 0
  fi

  if grep -qE "^[[:space:]]*#[[:space:]]*env[[:space:]]*=[[:space:]]*${key}[[:space:]]*,[[:space:]]*${val}([[:space:]]*#.*)?[[:space:]]*$" "$conf"; then
    tmp="$(mktemp)"
    awk -v key="$key" -v val="$val" '
      BEGIN { done=0 }
      {
        if (!done && $0 ~ "^[[:space:]]*#[[:space:]]*env[[:space:]]*=[[:space:]]*" key "[[:space:]]*,[[:space:]]*" val "([[:space:]]*#.*)?[[:space:]]*$") {
          sub(/^[[:space:]]*#[[:space:]]*/, "", $0)
          done=1
        }
        print
      }
    ' "$conf" >"$tmp"
    cat "$tmp" >"$conf"
    rm -f "$tmp"
    return 0
  fi

  printf '%s\n' "env = ${key},${val}" >>"$conf"
}

patch_hyprland_env_nvidia(){
  local conf
  conf="${USER_HOME}/.config/hypr/hyprland.conf"
  [[ -f "$conf" ]] || return 0

  if (( DRY_RUN )); then
    log "DRY-RUN: would patch Hyprland NVIDIA env lines in: $conf"
    return 0
  fi

  cp -a "$conf" "${conf}.bak.$(ts)"
  ensure_hypr_env_active "$conf" "__GLX_VENDOR_LIBRARY_NAME" "nvidia"
  ensure_hypr_env_active "$conf" "LIBVA_DRIVER_NAME" "nvidia"
  ensure_hypr_env_active "$conf" "GBM_BACKEND" "nvidia-drm"
}

# ---------- base GPU stacks ----------
install_common_base(){
  pacman_install mesa libglvnd vulkan-icd-loader
  if (( INSTALL_LIB32 )) && multilib_enabled; then
    pacman_install lib32-mesa lib32-libglvnd lib32-vulkan-icd-loader
  fi
}

install_amd(){
  pacman_install vulkan-radeon
  if (( INSTALL_LIB32 )) && multilib_enabled; then
    pacman_install lib32-vulkan-radeon
  fi
}

install_intel(){
  pacman_install vulkan-intel
  if (( INSTALL_LIB32 )) && multilib_enabled; then
    pacman_install lib32-vulkan-intel
  fi
}

# ---------- NVIDIA branch detection ----------
fetch_nvidia_legacy_html(){
  local out
  out="$1"
  curl -fsSL "https://www.nvidia.com/en-us/drivers/unix/legacy-gpu/" -o "$out"
}

legacy_branch_for_devid(){
  # returns: 470|390|340|"" based on nvidia legacy page sections
  local devid html
  devid="$1"
  html="$2"

  local needle
  needle="0x${devid}"

  awk -v IGNORECASE=1 -v needle="$needle" '
    /470\.[0-9]+/ {b="470"}
    /390\.[0-9]+/ {b="390"}
    /340\.[0-9]+/ {b="340"}
    index($0, needle) { if (b!="") {print b; exit} }
  ' "$html"
}

nvidia_model_lines(){
  local lines
  lines="$1"
  grep -Ei 'NVIDIA' <<<"$lines" || true
}

is_modern_nvidia(){
  local s
  s="$1"
  grep -qiE '(RTX|Quadro RTX|TITAN RTX|GTX[[:space:]]*16|RTX[[:space:]]*[0-9]{3,4}|A[0-9]{2,4}|H[0-9]{2,4}|L[0-9]{2,4})' <<<"$s"
}

is_preturing_nvidia(){
  local s
  s="$1"
  grep -qiE '(GTX[[:space:]]*(10|9|8|7)|Quadro[[:space:]]*(P|M|K)|Tesla[[:space:]]*(P|V|M|K)|NVS|ION)' <<<"$s"
}

select_open_pkg(){
  local -a kernels=()
  mapfile -t kernels < <(detect_kernel_pkgs)
  ((${#kernels[@]})) || die "Unable to detect installed kernels."

  local cc oc
  read -r cc oc < <(kernel_pkgbases_counts)

  # Mixed Cachy + non-Cachy kernels: avoid module-provider conflicts; prefer DKMS.
  if (( cc>0 && oc>0 )); then
    pacman -Si nvidia-open-dkms >/dev/null 2>&1 || die "Mixed Cachy/non-Cachy kernels detected but nvidia-open-dkms not available."
    printf '%s\n' "nvidia-open-dkms"
    return 0
  fi

  # Multiple kernels installed: prefer DKMS so one module provider covers all.
  if ((${#kernels[@]} != 1)); then
    pacman -Si nvidia-open-dkms >/dev/null 2>&1 || die "Multiple kernels installed but nvidia-open-dkms not available."
    printf '%s\n' "nvidia-open-dkms"
    return 0
  fi

  # No Cachy kernel installed yet: prefer DKMS so adding Cachy later does not
  # leave early NVIDIA module expectations tied to a single non-Cachy kernel.
  if (( cc == 0 )); then
    if pacman -Si nvidia-open-dkms >/dev/null 2>&1; then
      printf '%s\n' "nvidia-open-dkms"
      return 0
    fi
  fi

  case "${kernels[0]}" in
    linux)
      if pacman -Si nvidia-open >/dev/null 2>&1; then printf '%s\n' "nvidia-open"; return 0; fi
      ;;
    linux-lts)
      if pacman -Si nvidia-open-lts >/dev/null 2>&1; then printf '%s\n' "nvidia-open-lts"; return 0; fi
      if pacman -Si nvidia-lts-open >/dev/null 2>&1; then printf '%s\n' "nvidia-lts-open"; return 0; fi
      ;;
    *)
      if pacman -Si nvidia-open-dkms >/dev/null 2>&1; then printf '%s\n' "nvidia-open-dkms"; return 0; fi
      ;;
  esac

  if pacman -Si nvidia-open-dkms >/dev/null 2>&1; then printf '%s\n' "nvidia-open-dkms"; return 0; fi
  if pacman -Si nvidia-open >/dev/null 2>&1; then printf '%s\n' "nvidia-open"; return 0; fi
  die "No nvidia-open packages found in enabled repos."
}

nvidia_open_install_plan(){
  # Prints a human plan to stdout:
  #   STRATEGY=<...>
  #   INSTALL=<pkg...>
  #   NEED_HEADERS=<0|1>
  local cc oc
  read -r cc oc < <(kernel_pkgbases_counts)

  if (( cc>0 && oc==0 )); then
    local -a prebuilt=()
    if mapfile -t prebuilt < <(cachyos_prebuilt_nvidia_open_pkgs 2>/dev/null); then
      if ((${#prebuilt[@]})); then
        printf 'STRATEGY=cachy-prebuilt\n'
        printf 'NEED_HEADERS=0\n'
        printf 'INSTALL=%s\n' "${prebuilt[*]}"
        return 0
      fi
    fi
    printf 'STRATEGY=cachy-dkms-fallback\n'
  fi

  local modpkg
  modpkg="$(select_open_pkg)"
  printf 'STRATEGY=arch-open\n'
  printf 'NEED_HEADERS=%s\n' "$([[ "$modpkg" == *-dkms ]] && echo 1 || echo 0)"
  printf 'INSTALL=%s\n' "$modpkg"
}

install_nvidia_open_stack(){
  local plan strategy need_headers install_line
  plan="$(nvidia_open_install_plan)"
  strategy="$(awk -F= '$1=="STRATEGY"{print $2}' <<<"$plan")"
  need_headers="$(awk -F= '$1=="NEED_HEADERS"{print $2}' <<<"$plan")"
  install_line="$(awk -F= '$1=="INSTALL"{print $2}' <<<"$plan")"

  log "NVIDIA open strategy: $strategy"

  if [[ "$strategy" == "cachy-prebuilt" ]]; then
    local -a prebuilt=()
    # shellcheck disable=SC2206
    prebuilt=($install_line)
    pacman_install "${prebuilt[@]}" nvidia-utils nvidia-settings egl-wayland
    try_install_linux_firmware_nvidia
  else
    local modpkg
    modpkg="$install_line"
    install_headers_for_installed_kernels "$need_headers"
    pacman_install "$modpkg" nvidia-utils nvidia-settings egl-wayland
    try_install_linux_firmware_nvidia
  fi

  if (( INSTALL_LIB32 )) && multilib_enabled; then
    pacman_install lib32-nvidia-utils
  fi
  if (( INSTALL_OPENCL )); then
    pacman_install opencl-nvidia || true
    if (( INSTALL_LIB32 )) && multilib_enabled; then
      pacman_install lib32-opencl-nvidia || true
    fi
  fi
}

install_nvidia_580xx_stack(){
  install_headers_for_installed_kernels 1
  ensure_tools
  ensure_aur_scanner

  aur_install nvidia-580xx-dkms nvidia-580xx-utils nvidia-580xx-settings
  pacman_install egl-wayland
  if (( INSTALL_LIB32 )) && multilib_enabled; then
    aur_install lib32-nvidia-580xx-utils
  fi
  if (( INSTALL_OPENCL )); then
    aur_install opencl-nvidia-580xx || true
    if (( INSTALL_LIB32 )) && multilib_enabled; then
      aur_install lib32-opencl-nvidia-580xx || true
    fi
  fi
}

install_nvidia_legacy_branch(){
  local branch
  branch="$1"
  install_headers_for_installed_kernels 1
  ensure_tools
  ensure_aur_scanner

  case "$branch" in
    470)
      aur_install nvidia-470xx-dkms nvidia-470xx-utils nvidia-470xx-settings
      ;;
    390)
      aur_install nvidia-390xx-dkms nvidia-390xx-utils nvidia-390xx-settings
      ;;
    340)
      aur_install nvidia-340xx nvidia-340xx-utils || die "340xx is frequently broken on modern Arch; install failed."
      ;;
    *)
      die "Unknown legacy branch: $branch"
      ;;
  esac

  pacman_install egl-wayland
}

verify_nvidia_module_for_running_kernel(){
  local kver pb
  kver="$(uname -r)"
  pb=""
  [[ -f "/usr/lib/modules/${kver}/pkgbase" ]] && pb="$(<"/usr/lib/modules/${kver}/pkgbase")"

  if have modinfo; then
    if ! modinfo -k "$kver" nvidia >/dev/null 2>&1; then
      if [[ -n "$pb" ]]; then
        warn "nvidia kernel module not found for running kernel: $kver (pkgbase: $pb)"
      else
        warn "nvidia kernel module not found for running kernel: $kver"
      fi
      return 1
    fi
  fi
  return 0
}

configure_nvidia_boot_integration(){
  if nvidia_should_defer_boot_integration; then
    warn "No Cachy kernel detected yet. Deferring NVIDIA bootloader/mkinitcpio/initramfs changes so a later-installed Cachy kernel can generate its initramfs cleanly."
    return 0
  fi

  patch_bootloaders
  patch_mkinitcpio_modules
  rebuild_initramfs
}

configure_nvidia(){
  write_blacklist_nouveau
  write_modprobe_modeset
  configure_nvidia_boot_integration
  patch_hyprland_env_nvidia

  if (( DRY_RUN )); then
    log "DRY-RUN: would verify nvidia-smi + running-kernel module presence"
    return 0
  fi

  command -v nvidia-smi >/dev/null 2>&1 || die "nvidia-smi not present after install (nvidia-utils or legacy utils missing)."
  verify_nvidia_module_for_running_kernel || true
}

nvidia_plan_report(){
  log "---- DRY-RUN PLAN (NVIDIA) ----"
  local -a kernels=()
  mapfile -t kernels < <(detect_kernel_pkgs)
  if ((${#kernels[@]})); then
    log "Installed kernel pkgbases: ${kernels[*]}"
  else
    log "Installed kernel pkgbases: (none detected)"
  fi

  local cc oc
  read -r cc oc < <(kernel_pkgbases_counts)
  log "Kernel mix: cachy=${cc} other=${oc}"

  local -a installed=()
  mapfile -t installed < <(list_installed_nvidia_packages)
  if ((${#installed[@]})); then
    log "Installed NVIDIA-related packages that would be removed:"
    printf '  %s\n' "${installed[@]}"
  else
    log "Installed NVIDIA-related packages that would be removed: (none)"
  fi

  local plan strategy need_headers install_line
  plan="$(nvidia_open_install_plan)"
  strategy="$(awk -F= '$1=="STRATEGY"{print $2}' <<<"$plan")"
  need_headers="$(awk -F= '$1=="NEED_HEADERS"{print $2}' <<<"$plan")"
  install_line="$(awk -F= '$1=="INSTALL"{print $2}' <<<"$plan")"

  log "Selected NVIDIA module strategy: $strategy"
  if [[ "$strategy" == "cachy-prebuilt" ]]; then
    log "Would install prebuilt per-kernel module packages: $install_line"
  else
    log "Would install module package: $install_line"
    log "Would install kernel headers + dkms: $need_headers"
  fi

  log "Would install userspace: nvidia-utils nvidia-settings egl-wayland"
  if (( INSTALL_LIB32 )) && multilib_enabled; then
    log "Would install 32-bit userspace: lib32-nvidia-utils"
  fi
  if (( INSTALL_OPENCL )); then
    log "Would install OpenCL: opencl-nvidia (and lib32-opencl-nvidia if multilib enabled)"
  fi

  if pacman -Si linux-firmware-nvidia >/dev/null 2>&1; then
    log "Would install firmware: linux-firmware-nvidia"
  fi

  log "Would write nouveau blacklist: $WRITE_BLACKLIST_NOUVEAU"
  log "Would write nvidia_drm modeset modprobe: $WRITE_MODPROBE_MODESET"
  if nvidia_should_defer_boot_integration; then
    log "Would defer bootloader/mkinitcpio/initramfs changes until a Cachy kernel is installed"
  else
    log "Would patch bootloader cmdline: $PATCH_BOOTLOADERS (adds: $KPARAM_A)"
    log "Would patch mkinitcpio MODULES: $PATCH_MKINITCPIO_MODULES (adds early nvidia modules)"
    log "Would rebuild initramfs: yes (mkinitcpio/dracut if present)"
  fi
  log "Would patch Hyprland NVIDIA env lines: yes (if hyprland.conf exists)"
  log "---- END PLAN ----"
}

# NVIDIA auto path (with legacy lookup)
install_nvidia_auto(){
  local gpu_lines
  gpu_lines="$1"

  local -a ids=()
  mapfile -t ids < <(extract_pci_ids_for_vendor "$gpu_lines" "10de")
  ((${#ids[@]})) || return 0

  local models
  models="$(nvidia_model_lines "$gpu_lines")"

  log "NVIDIA detected: ${ids[*]}"
  [[ -n "$models" ]] && log "$models"

  if (( DRY_RUN )); then
    # Dry-run should not curl/download the legacy page; print the decision tree + open strategy plan.
    local class="unknown"
    if is_modern_nvidia "$models"; then
      class="modern (Turing+/RTX/GTX16+)"
    elif is_preturing_nvidia "$models"; then
      class="older (Pascal/Maxwell/Volta-style naming)"
    fi

    log "DRY-RUN: NVIDIA classification (from model string): $class"
    log "DRY-RUN: would check NVIDIA legacy GPU list for PCI IDs to select 470/390/340 if applicable"
    log "DRY-RUN: if not legacy-branch, then:"
    log "  - modern -> install nvidia-open* (Arch/Cachy strategy below)"
    log "  - older  -> install nvidia-580xx-dkms stack from AUR"
    nvidia_plan_report
    return 0
  fi

  # A working NVIDIA driver is user-owned system state, even when its packages
  # came from CachyOS instead of an Arch repository.
  if command -v nvidia-smi >/dev/null 2>&1 && timeout 5s nvidia-smi -L >/dev/null 2>&1; then
    log "Working NVIDIA driver detected; preserving installed driver packages."
    return 0
  fi

  remove_all_nvidia_packages

  local tmp branch=""
  tmp="$(mktemp)"
  if fetch_nvidia_legacy_html "$tmp"; then
    local id b
    for id in "${ids[@]}"; do
      b="$(legacy_branch_for_devid "$id" "$tmp" || true)"
      if [[ -n "$b" ]]; then
        if [[ -z "$branch" ]]; then
          branch="$b"
        elif [[ "$branch" != "$b" ]]; then
          rm -f "$tmp"
          die "Multiple NVIDIA GPUs require different legacy branches ($branch vs $b). Refusing to guess."
        fi
      fi
    done
  fi
  rm -f "$tmp"

  if [[ -n "$branch" ]]; then
    log "NVIDIA legacy branch selected: $branch"
    install_nvidia_legacy_branch "$branch"
    configure_nvidia
    return 0
  fi

  if is_modern_nvidia "$models"; then
    log "NVIDIA modern path: nvidia-open*"
    install_nvidia_open_stack
    configure_nvidia
    return 0
  fi

  if is_preturing_nvidia "$models"; then
    log "NVIDIA older path: 580xx (AUR)"
    install_nvidia_580xx_stack
    configure_nvidia
    return 0
  fi

  log "NVIDIA unknown model naming: trying nvidia-open* first"
  install_nvidia_open_stack
  configure_nvidia
}

# ---------- base plan output ----------
dry_run_banner(){
  log "DRY-RUN: enabled. No changes will be made."
  log "Options: upgrade=$DO_UPGRADE lib32=$INSTALL_LIB32 opencl=$INSTALL_OPENCL bootloader_patch=$PATCH_BOOTLOADERS modprobe_modeset=$WRITE_MODPROBE_MODESET blacklist_nouveau=$WRITE_BLACKLIST_NOUVEAU mkinitcpio_modules=$PATCH_MKINITCPIO_MODULES"
  if [[ -n "${FORCE_GPU:-}" ]]; then
    log "Forced GPU path: $FORCE_GPU"
  fi
}

gpu_dependencies_original_main(){
  if have systemd-detect-virt && systemd-detect-virt -q; then
    log "VM detected; skipping GPU driver automation."
    return 0
  fi

  have pacman || return 0

  if (( DRY_RUN )); then
    dry_run_banner
  fi

  # GPU driver packages must be installed against a consistent system. A
  # standalone `pacman -Sy` refresh would create the classic Arch partial
  # upgrade hazard (mixed old/new library ABI) that this project prohibits;
  # the 404-recovery path uses a full upgrade for the same reason. Full
  # upgrade unconditionally so the driver install can never leave the system
  # partially upgraded, regardless of the --upgrade flag.
  as_root pacman -Syu --noconfirm

  install_common_base

  if [[ -n "${FORCE_GPU:-}" ]]; then
    case "$FORCE_GPU" in
      nvidia)
        NVIDIA_TOUCHED=1
        if (( DRY_RUN )); then
          nvidia_plan_report
        fi
        remove_all_nvidia_packages
        install_nvidia_open_stack
        configure_nvidia
        ;;
      amd)
        install_amd
        ;;
      intel)
        install_intel
        ;;
      *)
        die "Unknown --gpu override: $FORCE_GPU"
        ;;
    esac

    if (( NVIDIA_TOUCHED )); then
      log "GPU install complete. Reboot recommended after NVIDIA changes."
    else
      log "GPU install complete."
    fi
    return 0
  fi

  local lines
  lines="$(detect_gpu_lines)"
  [[ -n "$lines" ]] || return 0

  log "GPU(s):"
  log "$lines"

  local amd_ids intel_ids nvidia_ids
  amd_ids="$(extract_pci_ids_for_vendor "$lines" "1002" || true)"
  intel_ids="$(extract_pci_ids_for_vendor "$lines" "8086" || true)"
  nvidia_ids="$(extract_pci_ids_for_vendor "$lines" "10de" || true)"

  [[ -n "$amd_ids" ]] && install_amd
  [[ -n "$intel_ids" ]] && install_intel
  if [[ -n "$nvidia_ids" ]]; then
    NVIDIA_TOUCHED=1
    install_nvidia_auto "$lines"
  fi

  if (( NVIDIA_TOUCHED )); then
    log "GPU install complete. Reboot recommended after NVIDIA changes."
  else
    log "GPU install complete."
  fi
}

gpu_dependencies_original_main "$@"
}

update_reset_backup_main() {
set -Eeuo pipefail
umask 022

REPO_OWNER="dillacorn"
REPO_NAME="awtarchy"
LOG_PREFIX="[awtarchy-update]"

log()  { printf '%s %s\n' "$LOG_PREFIX" "$*"; }
warn() { printf '%s WARN: %s\n' "$LOG_PREFIX" "$*" >&2; }
die()  { printf '%s ERROR: %s\n' "$LOG_PREFIX" "$*" >&2; exit 1; }
need_cmd() { command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"; }
ts() { date -Iseconds; }
stamp() { date +%Y%m%d-%H%M%S; }

TARGET_USER=""
HOME_DIR=""
STATE_DIR=""
BASELINE_HOME=""
MANIFEST_FILE=""
HARDWARE_FILE=""
ACTIVE_THEME_FILE=""
GIT_TESTING_FILE=""
AUDIT_LOG=""
AWTARCHY_PACMAN_404_RECOVERY_ATTEMPTED=0
UPDATE_MODE=""
CONFLICT_POLICY="keep-local"
MERGE_CONFLICT_RESOLUTION=""
REVIEW_ONLY=0
ASSUME_YES=0
TAG_OVERRIDE=""
TESTING_BRANCH=""
TESTING_COMMIT=""
RESOLVED_RELEASE_COMMIT=""
BACKUPS=()
CHANGED=()
PRESERVED=()
MERGED=()
REMOVED=()
FAILED=()
ROLLBACK_PATHS=()
MOUSE_ENABLED=0
GPU_DETECTION_RELIABLE=0
TMPD=""
TARGET_STAGE_HOME=""
QUICKSHELL_UPDATE_RESTORE_ON_EXIT=0
QUICKSHELL_UPDATE_RECOVERY_MARKER=""
UPDATE_AUR_SUDO_KEEPALIVE_PID=""

stop_update_aur_sudo_keepalive() {
  local pid="${UPDATE_AUR_SUDO_KEEPALIVE_PID:-}"
  UPDATE_AUR_SUDO_KEEPALIVE_PID=""
  [[ "$pid" =~ ^[0-9]+$ ]] || return 0
  kill "$pid" 2>/dev/null || true
  wait "$pid" 2>/dev/null || true
}

restore_quickshell_update_shell_on_exit() {
  local marker="${QUICKSHELL_UPDATE_RECOVERY_MARKER:-}" marker_pending=0
  if [[ -n "$marker" && -f "$marker" && ! -L "$marker" ]]; then
    marker_pending=1
  fi
  (( QUICKSHELL_UPDATE_RESTORE_ON_EXIT == 1 || marker_pending == 1 )) || return 0
  QUICKSHELL_UPDATE_RESTORE_ON_EXIT=0

  [[ -n "${HOME_DIR:-}" ]] || {
    warn "Could not restore Quickshell after interrupted update: target home is unavailable."
    return 1
  }

  local manager="${HOME_DIR}/.config/hypr/scripts/quickshell.sh"
  local status=""
  [[ -f "$manager" && ! -L "$manager" ]] || {
    warn "Could not restore Quickshell after interrupted update: manager is unavailable."
    return 1
  }

  status="$(run_target bash "$manager" status 9>&- 2>/dev/null || true)"
  if [[ "$status" == "running" ]]; then
    (( marker_pending == 0 )) || rm -f -- "$marker"
    return 0
  fi

  log "Update interrupted; restoring Quickshell..."
  if ! AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 run_target bash "$manager" start 9>&-; then
    warn "Could not restore Quickshell after interrupted update."
    return 1
  fi

  status="$(run_target bash "$manager" status 9>&- 2>/dev/null || true)"
  if [[ "$status" == "running" ]]; then
    [[ -z "$marker" ]] || rm -f -- "$marker"
    log "Quickshell restored."
    return 0
  fi

  warn "Could not verify Quickshell after interrupted-update recovery."
  return 1
}

recover_interrupted_quickshell_update() {
  local marker="${QUICKSHELL_UPDATE_RECOVERY_MARKER:-}"
  [[ -n "$marker" ]] || return 0
  if [[ -L "$marker" ]]; then
    warn "Refusing unsafe Quickshell interrupted-update recovery marker: ${marker}"
    return 1
  fi
  [[ -f "$marker" ]] || return 0

  log "Recovering Quickshell from a previously interrupted update..."
  QUICKSHELL_UPDATE_RESTORE_ON_EXIT=1
  restore_quickshell_update_shell_on_exit
}

cleanup_update() {
  local exit_rc=$?
  stop_update_aur_sudo_keepalive
  if (( MOUSE_ENABLED == 1 )); then
    printf '\033[?1000l\033[?1006l' >/dev/tty 2>/dev/null || true
  fi
  [[ -n "${TMPD:-}" ]] && rm -rf -- "$TMPD" 2>/dev/null || true
  restore_quickshell_update_shell_on_exit || true
  return "$exit_rc"
}
trap cleanup_update EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

run_target() {
  if [[ "${EUID}" -eq 0 ]]; then
    local -a user_env=(env "HOME=${HOME_DIR}" "USER=${TARGET_USER}" "LOGNAME=${TARGET_USER}")
    if command -v runuser >/dev/null 2>&1; then
      runuser -u "$TARGET_USER" -- "${user_env[@]}" "$@"
    elif command -v sudo >/dev/null 2>&1; then
      sudo -u "$TARGET_USER" -H -- "${user_env[@]}" "$@"
    else
      die "Running as root but neither runuser nor sudo is available to run commands as ${TARGET_USER}"
    fi
  else
    "$@"
  fi
}

start_update_aur_sudo_keepalive() {
  local owner_pid="$$"

  stop_update_aur_sudo_keepalive
  (
    while kill -0 "$owner_pid" 2>/dev/null; do
      sleep 30
      kill -0 "$owner_pid" 2>/dev/null || break
      run_target /usr/bin/sudo -n -v >/dev/null 2>&1 || break
    done
  ) &
  UPDATE_AUR_SUDO_KEEPALIVE_PID=$!
}

# Managed updates stage the shared Foot palette using the global Hyprland
# theme. In Sway/Umbriel, restore that session's own selected theme after all
# managed files are committed, just as session startup already does.
reapply_active_compositor_theme_after_update() {
  local desktop="${XDG_CURRENT_DESKTOP:-}" helper=""
  desktop="${desktop,,}"
  case "$desktop" in
    sway|umbriel) ;;
    *) return 0 ;;
  esac
  [[ -n "${WAYLAND_DISPLAY:-}" ]] || return 0

  helper="${HOME_DIR}/.config/awtarchy/scripts/quickshell_theme_restore.sh"
  if [[ ! -f "$helper" || -L "$helper" ]]; then
    warn "Could not restore the current ${desktop} theme: theme helper is unavailable."
    return 0
  fi

  log "Restoring the current ${desktop} theme to Foot and shared applications..."
  if ! run_target env \
    "HOME=${HOME_DIR}" \
    "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    "XDG_STATE_HOME=${STATE_DIR%/awtarchy}" \
    "XDG_CURRENT_DESKTOP=${desktop}" \
    "WAYLAND_DISPLAY=${WAYLAND_DISPLAY}" \
    bash "$helper"; then
    warn "Could not restore the current ${desktop} theme; it will be retried on next login."
  fi
}

reapply_cursor_theme_after_update() {
  local helper="${HOME_DIR}/.config/hypr/scripts/quickshell_cursor_theme.sh"
  local interpreter=bash desktop="${XDG_CURRENT_DESKTOP:-}"
  desktop="${desktop,,}"
  if [[ "$desktop" == umbriel && -n ${WAYLAND_DISPLAY:-} ]]; then
    helper="${HOME_DIR}/.config/umbriel/awtarchy/scripts/cursor-theme.py"
    interpreter=python3
  elif [[ "$desktop" == sway && -n ${SWAYSOCK:-} && -n ${WAYLAND_DISPLAY:-} ]]; then
    helper="${HOME_DIR}/.config/sway/awtarchy/scripts/cursor-theme.sh"
  fi
  [[ -f "$helper" && ! -L "$helper" ]] || return 0

  log "Applying saved Bibata cursor theme to the current session..."
  if ! run_target env \
    "HOME=${HOME_DIR}" \
    "USER=${TARGET_USER}" \
    "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    "XDG_CACHE_HOME=${HOME_DIR}/.cache" \
    "XDG_DATA_HOME=${HOME_DIR}/.local/share" \
    "$interpreter" "$helper" reapply; then
    warn "Bibata cursor settings could not be reapplied in the current session."
  fi
}

restart_hypridle_after_update() {
  local helper="${HOME_DIR}/.config/hypr/scripts/hypridle_restart.sh"
  local target_uid=""

  [[ -f "$helper" ]] || return 0

  # A direct desktop update has the Hyprland signature. When an update was
  # launched through sudo and that variable was filtered, an existing
  # per-user Hypridle process is enough evidence that it should be refreshed.
  if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
    command -v pgrep >/dev/null 2>&1 || return 0
    target_uid="$(id -u "$TARGET_USER" 2>/dev/null || true)"
    [[ "$target_uid" =~ ^[0-9]+$ ]] || return 0
    run_target pgrep -u "$target_uid" -x hypridle >/dev/null 2>&1 || return 0
  fi

  log "Restarting Hypridle to load updated idle callbacks..."
  if ! run_target env \
    "HOME=${HOME_DIR}" \
    "USER=${TARGET_USER}" \
    "LOGNAME=${TARGET_USER}" \
    "HYPRIDLE_CONFIG=${HOME_DIR}/.config/hypr/hypridle.conf" \
    "HYPRIDLE_RESTORE_SCRIPT=${HOME_DIR}/.config/hypr/scripts/quickshell_bar_restore.sh" \
    bash "$helper" 9>&-
  then
    warn "Hypridle could not be restarted automatically. Run ${helper} after the update."
  fi
}

init_target_user() {
  if [[ "${EUID}" -eq 0 && -n "${SUDO_USER:-}" && "${SUDO_USER}" != "root" ]]; then
    TARGET_USER="${SUDO_USER}"
  elif [[ "${EUID}" -eq 0 ]]; then
    # Issue #106: fail closed. Guessing the first uid>=1000 account could
    # place managed configuration and state in the wrong user's home on a
    # multi-user machine. The explicit updater test-harness hook is the only
    # sanctioned root context without SUDO_USER; it mirrors
    # drop_update_privileges, which dies in the same situation.
    [[ -n "${AWTARCHY_TEST_TARGET_USER:-}" ]] ||
      die "Do not run Awtarchy config maintenance directly as root. Run awtarchy as your normal user, or via sudo from that user's account."
    TARGET_USER="${AWTARCHY_TEST_TARGET_USER}"
  else
    TARGET_USER="${USER:-$(id -un)}"
  fi
  [[ -n "$TARGET_USER" ]] || die "Could not determine the target desktop user. Run with sudo from that user account."

  HOME_DIR="$(getent passwd "$TARGET_USER" | cut -d: -f6 || true)"
  [[ -n "$HOME_DIR" && -d "$HOME_DIR" ]] || die "Could not resolve HOME for user: ${TARGET_USER}"

  STATE_DIR="${HOME_DIR}/.local/state/awtarchy"
  BASELINE_HOME="${STATE_DIR}/baseline/home"
  MANIFEST_FILE="${STATE_DIR}/baseline/manifest.paths"
  HARDWARE_FILE="${STATE_DIR}/hardware-state"
  ACTIVE_THEME_FILE="${STATE_DIR}/active-theme"
  GIT_TESTING_FILE="${STATE_DIR}/git-testing"
  mkdir -p -- "${STATE_DIR}/logs"
  # A losing contender must never touch another updater's baseline or
  # consume its Quickshell recovery marker through the EXIT trap.
  acquire_lock
  if (( REVIEW_ONLY )); then
    local pending
    for pending in baseline.new baseline.old quickshell-update-stopped; do
      [[ ! -e "$STATE_DIR/$pending" && ! -L "$STATE_DIR/$pending" ]] ||
        die "Interrupted update requires recovery. Run Update configs before reviewing a new plan."
    done
    return 0
  fi
  QUICKSHELL_UPDATE_RECOVERY_MARKER="${STATE_DIR}/quickshell-update-stopped"
  AUDIT_LOG="${STATE_DIR}/logs/update-$(stamp).log"
  if [[ "${EUID}" -eq 0 ]]; then
    chown -R "${TARGET_USER}:${TARGET_USER}" "$STATE_DIR" 2>/dev/null || true
  fi
  # Issue #105: recover any interrupted baseline swap before consumers read
  # the baseline state.
  reconcile_baseline_leftovers ||
    die "Could not recover the interrupted Awtarchy baseline state."
}

parse_args() {
  while (( $# )); do
    case "$1" in
      --tag)
        TAG_OVERRIDE="${2:-}"
        [[ -n "$TAG_OVERRIDE" ]] || die "--tag requires a release tag"
        shift 2
        ;;
      --testing-commit)
        TESTING_COMMIT="${2:-}"
        [[ "$TESTING_COMMIT" =~ ^[0-9a-fA-F]{40}$ ]] \
          || die "--testing-commit requires a full 40-character commit SHA"
        TESTING_COMMIT="${TESTING_COMMIT,,}"
        shift 2
        ;;
      --testing-branch)
        TESTING_BRANCH="${2:-}"
        [[ -n "$TESTING_BRANCH" ]] || die "--testing-branch requires a remote branch name"
        [[ $TESTING_BRANCH != *$'\n'* \
          && $TESTING_BRANCH != *$'\r'* \
          && $TESTING_BRANCH != *$'\t'* ]] \
          || die "--testing-branch contains unsupported control characters"
        shift 2
        ;;
      --choose-mode)
        UPDATE_MODE=""
        shift
        ;;
      --mode)
        UPDATE_MODE="${2:-}"
        [[ "$UPDATE_MODE" == "preserve" || "$UPDATE_MODE" == "clean" ]] || die "--mode must be preserve or clean"
        shift 2
        ;;
      --conflict-policy)
        CONFLICT_POLICY="${2:-}"
        case "$CONFLICT_POLICY" in
          prompt|keep-local|use-release|abort) ;;
          *) die "--conflict-policy must be prompt, keep-local, use-release, or abort" ;;
        esac
        shift 2
        ;;
      --review-only)
        REVIEW_ONLY=1
        shift
        ;;
      --yes|-y)
        ASSUME_YES=1
        shift
        ;;
      --help|-h)
        cat <<'EOF'
Usage:
  awtarchy.sh update-reset-backup [options]

Options:
  --tag <tag>              Update from an exact GitHub release tag
  --testing-branch <name>  Selected Awtarchy remote branch for Git testing
  --testing-commit <sha>   Exact commit verified against --testing-branch
  --mode preserve|clean    Select update mode without the menu
  --choose-mode            Show the update mode menu (interactive)
  --conflict-policy <mode> Resolve merge conflicts with prompt, keep-local,
                           use-release, or abort (default: prompt)
  --review-only            Download, classify, and review without changing files
  --yes                    Accept conservative hardware cleanup prompts
EOF
        return 2
        ;;
      *)
        die "Unknown update option: $1"
        ;;
    esac
  done

  [[ -z "$TAG_OVERRIDE" || -z "$TESTING_COMMIT" ]] \
    || die "--tag and --testing-commit cannot be used together"
  if [[ -n "$TESTING_BRANCH" || -n "$TESTING_COMMIT" ]]; then
    [[ -n "$TESTING_BRANCH" && -n "$TESTING_COMMIT" ]] \
      || die "--testing-branch and --testing-commit must be used together"
  fi
}

# AWTARCHY_EXPLICIT_GITEA_V2
private_source_enabled() {
  [[ ${AWTARCHY_REQUIRE_GITEA:-0} == 1 ]]
}

private_source() {
  local helper
  helper="$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-source.py"
  [[ $EUID -ne 0 && -f "$helper" && ! -L "$helper" && -O "$helper" ]] || {
    printf 'ERROR: Missing or unsafe private update-source helper.\n' >&2
    return 1
  }
  HOME="$HOME_DIR" /usr/bin/python3 -I -B "$helper" "$@"
}

curl_headers() {
  CURL_ARGS=(
    -fL
    --show-error
    --retry 3
    --retry-delay 1
    -H "User-Agent: awtarchy-update"
  )
  if [[ -n "${GITHUB_TOKEN:-}" ]]; then
    CURL_ARGS+=(-H "Authorization: Bearer ${GITHUB_TOKEN}")
  fi
}

fetch_latest_release_tag() {
  if private_source_enabled; then
    private_source latest
    return $?
  fi
  local api="https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases/latest"
  local json
  json="$(curl "${CURL_ARGS[@]}" \
    --silent \
    --connect-timeout 10 \
    --max-time 30 \
    -H "Accept: application/vnd.github+json" "$api")" \
    || die "Failed to query GitHub latest release API"
  python3 - "$json" <<'PY'
import json, sys
j = json.loads(sys.argv[1])
tag = (j.get("tag_name") or "").strip()
if not tag:
    raise SystemExit(2)
print(tag)
PY
}

urlencode_path_segment() {
  python3 - "$1" <<'PY'
import sys
from urllib.parse import quote
print(quote(sys.argv[1], safe="-._~"))
PY
}

resolve_remote_testing_branch_head() {
  local branch="$1" branch_enc="" branch_json=""
  if private_source_enabled; then
    private_source branch-head "$branch"
    return $?
  fi

  branch_enc="$(urlencode_path_segment "$branch")" || return 1
  branch_json="$(curl "${CURL_ARGS[@]}" --silent --connect-timeout 10 --max-time 20 \
    -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/branches/${branch_enc}")" \
    || return 1
  python3 - "$branch_json" "$branch" <<'PY'
import json
import re
import sys

try:
    payload = json.loads(sys.argv[1])
except (IndexError, json.JSONDecodeError):
    raise SystemExit(1)

expected = sys.argv[2]
name = str(payload.get("name") or "")
revision = str((payload.get("commit") or {}).get("sha") or "").lower()
if name != expected or not re.fullmatch(r"[0-9a-f]{40}", revision):
    raise SystemExit(1)
print(revision)
PY
}

testing_commit_belongs_to_branch() {
  local commit="$1" branch_head="$2" compare_json=""

  [[ $commit == "$branch_head" ]] && return 0
  if private_source_enabled; then
    private_source ancestor "$commit" "$branch_head"
    return $?
  fi
  compare_json="$(curl "${CURL_ARGS[@]}" --silent --connect-timeout 10 --max-time 20 \
    -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/compare/${commit}...${branch_head}")" \
    || return 1
  python3 - "$compare_json" "$commit" <<'PY'
import json
import sys

try:
    payload = json.loads(sys.argv[1])
except (IndexError, json.JSONDecodeError):
    raise SystemExit(1)

requested = sys.argv[2].lower()
status = str(payload.get("status") or "")
merge_base = str((payload.get("merge_base_commit") or {}).get("sha") or "").lower()
if status not in {"ahead", "identical"} or merge_base != requested:
    raise SystemExit(1)
PY
}

parse_github_git_object() {
  python3 - "$1" <<'PY'
import json
import re
import sys

try:
    payload = json.loads(sys.argv[1])
    obj = payload["object"]
    kind = str(obj["type"]).strip()
    revision = str(obj["sha"]).strip().lower()
except (IndexError, KeyError, TypeError, json.JSONDecodeError):
    raise SystemExit(1)
if kind not in {"commit", "tag"} or not re.fullmatch(r"[0-9a-f]{40}", revision):
    raise SystemExit(1)
print(kind)
print(revision)
PY
}

resolve_release_tag_commit() {
  local tag="$1" tag_enc="" release_json="" object_json=""
  local kind="" revision="" depth=0
  local -a object_fields=()
  local -A seen=()
  if private_source_enabled; then
    private_source release-commit "$tag"
    return $?
  fi

  tag_enc="$(urlencode_path_segment "$tag")" || return 1
  release_json="$(curl "${CURL_ARGS[@]}" --silent --connect-timeout 10 --max-time 20 \
    -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/releases/tags/${tag_enc}")" \
    || return 1
  python3 - "$release_json" "$tag" <<'PY' || return 1
import json
import sys

try:
    payload = json.loads(sys.argv[1])
except (IndexError, json.JSONDecodeError):
    raise SystemExit(1)
if (
    str(payload.get("tag_name") or "") != sys.argv[2]
    or payload.get("draft") is not False
    or not str(payload.get("published_at") or "").strip()
):
    raise SystemExit(1)
PY

  object_json="$(curl "${CURL_ARGS[@]}" --silent --connect-timeout 10 --max-time 20 \
    -H 'Accept: application/vnd.github+json' \
    "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/git/ref/tags/${tag_enc}")" \
    || return 1
  mapfile -t object_fields < <(parse_github_git_object "$object_json")
  (( ${#object_fields[@]} == 2 )) || return 1
  kind="${object_fields[0]}"
  revision="${object_fields[1]}"

  while (( depth < 8 )); do
    case "$kind" in
      commit)
        printf '%s\n' "$revision"
        return 0
        ;;
      tag)
        [[ -z ${seen[$revision]:-} ]] || return 1
        seen[$revision]=1
        object_json="$(curl "${CURL_ARGS[@]}" --silent --connect-timeout 10 --max-time 20 \
          -H 'Accept: application/vnd.github+json' \
          "https://api.github.com/repos/${REPO_OWNER}/${REPO_NAME}/git/tags/${revision}")" \
          || return 1
        object_fields=()
        mapfile -t object_fields < <(parse_github_git_object "$object_json")
        (( ${#object_fields[@]} == 2 )) || return 1
        kind="${object_fields[0]}"
        revision="${object_fields[1]}"
        ;;
      *) return 1 ;;
    esac
    (( depth += 1 ))
  done
  return 1
}

download_release_tarball() {
  local tag="$1" out="$2" max_time="${3:-300}" commit
  commit="$(resolve_release_tag_commit "$tag")" || return 1
  RESOLVED_RELEASE_COMMIT="$commit"
  download_testing_commit_tarball "$commit" "$out" "$max_time"
}

download_testing_commit_tarball() {
  local commit="$1" out="$2" max_time="${3:-300}"
  [[ "$commit" =~ ^[0-9a-f]{40}$ ]] || return 2
  if private_source_enabled; then
    private_source archive "$commit" "$out"
    return $?
  fi

  # Git verifies the exact selected commit and produces the archive locally.
  # Preserve the caller's existing timeout for the entire transport.
  [[ $max_time =~ ^[0-9]+$ ]] || return 2
  local helper
  helper="$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-source.py"
  [[ $EUID -ne 0 && -f $helper && ! -L $helper && -O $helper ]] || return 1
  HOME="$HOME_DIR" /usr/bin/timeout "$max_time" /usr/bin/python3 -I -B "$helper" github-archive "$commit" "$out"
}
validate_source_archive() {
  local archive="$1" expected_top="${2:-}"
  /usr/bin/python3 -I -B - "$archive" "$expected_top" <<'PY'
from pathlib import PurePosixPath
import sys
import tarfile

# Keep limits and member/path verification aligned across the independently
# executable updater and maintenance runtime. Stop at the first invalid
# member instead of collecting an unbounded getmembers() list.
MAX_MEMBERS = 100000
MAX_UNPACKED_BYTES = 2 * 1024 * 1024 * 1024
expected = sys.argv[2]
top = ""
seen = set()
count = 0
unpacked = 0
try:
    with tarfile.open(sys.argv[1], "r:gz") as archive:
        for member in archive:
            count += 1
            if count > MAX_MEMBERS:
                raise SystemExit("archive exceeds member limit")
            name = member.name.rstrip("/")
            if not name or any(ord(c) < 32 or ord(c) == 127 or c == "\\" for c in name):
                raise SystemExit("unsafe archive path")
            path = PurePosixPath(name)
            if path.is_absolute() or any(part in {"", ".", ".."} for part in name.split("/")):
                raise SystemExit("unsafe archive path")
            if member.type not in (tarfile.REGTYPE, tarfile.AREGTYPE, tarfile.DIRTYPE) or member.sparse:
                raise SystemExit("unsupported archive entry")
            if member.size < 0:
                raise SystemExit("unsafe archive member size")
            normalized = path.as_posix()
            if normalized in seen:
                raise SystemExit("duplicate archive entry")
            seen.add(normalized)
            unpacked += member.size
            if unpacked > MAX_UNPACKED_BYTES:
                raise SystemExit("archive exceeds unpacked size limit")
            if not top:
                top = path.parts[0]
            elif path.parts[0] != top:
                raise SystemExit("archive has multiple top-level paths")
except (OSError, tarfile.TarError):
    raise SystemExit(1)

if not count or not top:
    raise SystemExit(1)
if expected and top != expected:
    raise SystemExit("archive root does not match immutable revision")
print(top)
PY
}

tar_topdir() {
  validate_source_archive "$@"
}

has_controlling_tty() {
  [[ -r /dev/tty && -w /dev/tty ]] || return 1
  { true </dev/tty >/dev/tty; } 2>/dev/null
}

is_interactive() {
  [[ -t 0 && -t 1 ]] && has_controlling_tty
}

ask_yes_no() {
  local prompt="$1" ans=""
  (( ASSUME_YES == 1 )) && return 0
  is_interactive || return 1
  while true; do
    printf '%s [y/n] ' "$prompt" >/dev/tty
    IFS= read -r ans </dev/tty || return 1
    case "$ans" in
      y|Y) return 0 ;;
      n|N) return 1 ;;
      *) printf '%s\n' 'Please answer y or n.' >/dev/tty ;;
    esac
  done
}

plan_changes_yazi() {
  local plan_file="$1" class rel local_file target_file baseline_file
  while IFS=$'\t' read -r class rel local_file target_file baseline_file; do
    [[ -n "$class" ]] || continue
    case "$rel" in
      .config/yazi/*) return 0 ;;
    esac
  done <"$plan_file"
  return 1
}

acquire_lock() {
  need_cmd flock
  # Use a home-scoped lock, not session-specific XDG_RUNTIME_DIR. The
  # standalone stable compositor manager holds this same lock.
  local lock="${STATE_DIR}/awtarchy-update.lock"
  [[ -d "$STATE_DIR" && ! -L "$STATE_DIR" && -O "$STATE_DIR" &&
     ! -L "$lock" ]] || die "Unsafe Awtarchy update lock path."
  if [[ -e "$lock" ]]; then
    [[ -f "$lock" && -O "$lock" && "$(stat -c %h -- "$lock")" == 1 ]] ||
      die "Unsafe Awtarchy update lock file."
  fi
  (umask 077; touch -- "$lock") || die "Cannot create Awtarchy update lock."
  exec 9>>"$lock"
  flock -n 9 || die "Another Awtarchy update or compositor operation is already running."
}

copy_target() {
  local src="$1" dest="$2"
  [[ -e "$src" || -L "$src" ]] || return 0
  mkdir -p -- "$(dirname "$dest")"
  cp -a --no-preserve=ownership -- "$src" "$dest"
}

normalize_managed_executables() {
  local root="$1" rel dir
  for rel in \
    .config/awtarchy/scripts \
    .config/hypr/scripts \
    .config/hypr/themes \
    .config/waybar/scripts
  do
    dir="${root}/${rel}"
    [[ -d "$dir" ]] || continue
    find "$dir" -type f -exec chmod 0755 {} +
  done
}

build_target_home() {
  local repo_dir="$1" target_home="$2" d
  mkdir -p -- "$target_home"

  copy_target "${repo_dir}/bashrc" "${target_home}/.bashrc"
  copy_target "${repo_dir}/bash_profile" "${target_home}/.bash_profile"
  copy_target "${repo_dir}/Xresources" "${target_home}/.Xresources"
  copy_target "${repo_dir}/config/mimeapps.list" "${target_home}/.config/mimeapps.list"
  copy_target "${repo_dir}/config/gamemode.ini" "${target_home}/.config/gamemode.ini"

  # Every directory under config/ is Awtarchy-managed. Discover them from
  # the exact release instead of maintaining a list that can omit new paths.
  while IFS= read -r -d '' config_dir; do
    d="${config_dir##*/}"
    [[ "$d" == "SpeedCrunch" ]] && continue  # Preserve legacy data as user-owned.
    mkdir -p -- "${target_home}/.config/${d}"
    cp -a --no-preserve=ownership -- "${config_dir}/." "${target_home}/.config/${d}/"
  done < <(find "${repo_dir}/config" -mindepth 1 -maxdepth 1 -type d -print0 | sort -z)

  # This tracked starter is installed separately, not included in managed
  # baselines, updates, resets, rollback plans or orphan cleanup.
  rm -f -- "${target_home}/.config/yazi/custom.lua"

  copy_target "${repo_dir}/local/share/nwg-look/gsettings" \
    "${target_home}/.local/share/nwg-look/gsettings"

  if [[ -d "${repo_dir}/local/share/applications" ]]; then
    mkdir -p -- "${target_home}/.local/share/applications"
    cp -a --no-preserve=ownership -- \
      "${repo_dir}/local/share/applications/." \
      "${target_home}/.local/share/applications/"
  fi

  copy_target "${repo_dir}/awtarchy_geology.png" \
    "${target_home}/Pictures/wallpapers/awtarchy_geology.png"

  # GitHub release archives can expose managed scripts without executable bits.
  # Normalize staging so comparison, installation, and saved baselines all use
  # the executable modes expected by Awtarchy.
  normalize_managed_executables "$target_home"
}

valid_theme_name() {
  local name="$1"
  [[ -n "$name" && "$name" != */* && "$name" != "." && "$name" != ".." && "$name" != *$'\n'* ]]
}

infer_active_theme() {
  local repo_dir="$1" theme="" speed="${HOME_DIR}/.config/SpeedCrunch/SpeedCrunch.ini"
  if [[ -r "$ACTIVE_THEME_FILE" ]]; then
    IFS= read -r theme <"$ACTIVE_THEME_FILE" || true
    if [[ "$theme" =~ ^(community-[0-9a-f]{24}|personal-[0-9a-f]{32})$ ]]; then
      # Resolve the user library at staging time, never fall back silently.
      printf '%s\n' "$theme"
      return 0
    fi
    if valid_theme_name "$theme" && [[ -f "${repo_dir}/config/hypr/themes/${theme}" ]]; then
      printf '%s\n' "$theme"
      return 0
    fi
  fi

  if [[ -r "$speed" ]]; then
    theme="$(sed -n 's/^Display\\ColorSchemeName=//p' "$speed" | head -n1 | tr -d '\r')"
    if valid_theme_name "$theme" && [[ -f "${repo_dir}/config/hypr/themes/${theme}" ]]; then
      printf '%s\n' "$theme"
      return 0
    fi
  fi

  return 1
}


render_theme_target() {
  local theme_file="$1" target_home="$2" theme="$3" staged_foot="${4:-}" app_policy="${5:-}"
  python3 - "$theme_file" "$target_home" "$theme" "$staged_foot" "$app_policy" <<'PY'
from pathlib import Path
import json
import re
import sys

theme_path = Path(sys.argv[1]) if sys.argv[1] else None
home = Path(sys.argv[2])
theme_name = sys.argv[3]
app_policy = {"foot": True, "micro": True, "foot_palette": None}
stock_overrides = {}
qt_colors = {}
foot_fonts = {}
if sys.argv[5]:
    policy_file = Path(sys.argv[5])
    if policy_file.stat().st_size > 32768:
        raise SystemExit("oversized application theme preferences")
    app_policy = json.loads(policy_file.read_text(encoding="utf-8"))
    if not isinstance(app_policy, dict) or not {"foot", "micro", "foot_palette"} <= set(app_policy) <= {"foot", "micro", "foot_palette", "stock_overrides", "qt_colors", "foot_fonts"} or any(type(app_policy[k]) is not bool for k in ("foot", "micro")):
        raise SystemExit("invalid application theme preferences")
    stock_overrides = app_policy.get("stock_overrides", {})
    stock_keys = {"shell." + k for k in ("background", "foreground", "hover", "focus", "active", "urgent", "charging", "critical", "dark", "muted")} | {"border.active", "border.inactive"} | {"foot." + k for k in ("background", "foreground", *(f"regular{i}" for i in range(8)), *(f"bright{i}" for i in range(8)))}
    if not isinstance(stock_overrides, dict) or not set(stock_overrides) <= stock_keys or any(not isinstance(v, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", v) for v in stock_overrides.values()):
        raise SystemExit("invalid built-in overrides")
    qt_colors = app_policy.get("qt_colors", {})
    if not isinstance(qt_colors, dict) or not set(qt_colors) <= {"5", "6"}:
        raise SystemExit("invalid excluded Qt palette versions")
    for values in qt_colors.values():
        if (not isinstance(values, dict) or set(values) != {"color_scheme_path", "custom_palette"}
                or any(not isinstance(v, str) or len(v) > 2048 or any(ch in v for ch in "\r\n\0") for v in values.values())
                or values["custom_palette"].lower() not in ("true", "false")):
            raise SystemExit("invalid excluded Qt palette settings")
    foot_fonts = app_policy.get("foot_fonts", {})
    if "foot_fonts" in app_policy and (
            not isinstance(foot_fonts, dict) or set(foot_fonts) != {"font", "font-bold", "font-italic", "font-bold-italic"}
            or any(not isinstance(v, str) or not v or len(v) > 2048
                   or any(ord(ch) < 32 or ord(ch) == 127 for ch in v) for v in foot_fonts.values())):
        raise SystemExit("invalid staged Foot font settings")
    excluded = app_policy["foot_palette"]
    if excluded is not None:
        if app_policy["foot"] or not isinstance(excluded, dict) or set(excluded) != {"background", "foreground", *(f"regular{i}" for i in range(8)), *(f"bright{i}" for i in range(8))} or any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-fA-F]{6}", v) for v in excluded.values()):
            raise SystemExit("invalid excluded Foot palette")

if theme_path is not None:
    if theme_path.stat().st_size > 131072:
        raise SystemExit("theme data exceeds the safety limit")

    allowed = {
        "NEW_ACTIVE_BORDER", "NEW_INACTIVE_BORDER",
        "QS_BACKGROUND", "QS_HOVER", "QS_FOCUS", "QS_ACTIVE",
        "QS_URGENT", "QS_CHARGING", "QS_CRITICAL", "QS_FOREGROUND",
        "QS_DARK", "QS_MUTED", "MICRO_COLORSCHEME",
        # Read-only compatibility keys from pre-Quickshell Awtarchy themes.
        "W_BG", "W_COLOR", "W_CUSTOM_HOVER_BG", "W_FOCUS_BG",
        "W_ACTIVE_BG", "W_URGENT_BG", "W_BATT_CHARGING_BG",
        "W_BATT_CRITICAL_BG", "W_ACTIVE_COLOR", "W_MUTED",
    }
    values = {}
    text = theme_path.read_text(encoding="utf-8", errors="replace")
    for raw in text.splitlines():
        if len(raw) > 4096:
            raise SystemExit("theme data contains an oversized line")
        match = re.match(r"^([A-Z_][A-Z0-9_]*)=(.*)$", raw.strip())
        if not match or match.group(1) not in allowed:
            continue
        key, value = match.groups()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values.setdefault(key, value)

    def first(*keys, default):
        for key in keys:
            value = values.get(key, "").strip()
            if value:
                return value
        return default

    def color(*keys, default, border=False):
        value = first(*keys, default=default)
        pattern = r"[0-9A-Fa-f]{8}" if border else r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?"
        if not re.fullmatch(pattern, value):
            raise SystemExit(f"invalid theme color for {keys[0]}")
        return value

    def safe_name(value, label, suffix=None):
        if not value or len(value) > 128 or any(c in value for c in "/\\\n\r\t\0"):
            raise SystemExit(f"invalid {label}")
        if suffix and not value.endswith(suffix):
            raise SystemExit(f"invalid {label}")
        return value

    active_border = color("NEW_ACTIVE_BORDER", default="a0a0a0ff", border=True)
    inactive_border = color("NEW_INACTIVE_BORDER", default="4b4b4bff", border=True)
    palette = {
        "background": color("QS_BACKGROUND", "W_BG", default="#353535"),
        "hover": color("QS_HOVER", "W_CUSTOM_HOVER_BG", default="#404040"),
        "focus": color("QS_FOCUS", "W_FOCUS_BG", default="#4a4a4a"),
        "active": color("QS_ACTIVE", "W_ACTIVE_BG", default="#2b2b2b"),
        "urgent": color("QS_URGENT", "W_URGENT_BG", default="#ff5555"),
        "charging": color("QS_CHARGING", "W_BATT_CHARGING_BG", default="#6a9955"),
        "critical": color("QS_CRITICAL", "W_BATT_CRITICAL_BG", default="#ff5555"),
        "foreground": color("QS_FOREGROUND", "W_COLOR", default="#d0d0d0"),
        "dark": color("QS_DARK", "W_ACTIVE_COLOR", default="#1a1a1a"),
        "muted": color("QS_MUTED", "W_MUTED", default="#404040"),
        "lockAccent": f"#{active_border[:6]}",
    }

    for role, value in stock_overrides.items():
        if role.startswith("shell."):
            palette[role[6:]] = value
        elif role == "border.active":
            active_border = value[1:] + active_border[6:]
            palette["lockAccent"] = value
        elif role == "border.inactive":
            inactive_border = value[1:] + inactive_border[6:]

    micro = values.get("MICRO_COLORSCHEME", "").strip()
    if not micro:
        match = re.search(r'"colorscheme"\s*:\s*"([^"]+)"', text)
        micro = match.group(1).strip() if match else "geany"
    micro = safe_name(micro, "Micro colorscheme")

    hypr_lua = home / ".config/hypr/hyprland.lua"
    hypr_conf = home / ".config/hypr/hyprland.conf"
    if hypr_lua.is_file():
        content = hypr_lua.read_text(encoding="utf-8")
        for key, value in {
            "active_border": f"rgba({active_border})",
            "inactive_border": f"rgba({inactive_border})",
        }.items():
            pattern = re.compile(
                r'(^[ \t]*(?!--)[^\n]*?\b' + re.escape(key)
                + r'\s*=\s*)"[^"\\]*(?:\\.[^"\\]*)*"',
                re.MULTILINE,
            )
            content, count = pattern.subn(lambda m, v=value: m.group(1) + json.dumps(v), content)
            if count == 0:
                raise SystemExit(f"did not find Hyprland Lua key: {key}")
        hypr_lua.write_text(content, encoding="utf-8")
    elif hypr_conf.is_file():
        content = hypr_conf.read_text(encoding="utf-8")
        content = re.sub(r"(?m)^ *col\.active_border *= *.*$", f"col.active_border = rgba({active_border})", content)
        content = re.sub(r"(?m)^ *col\.inactive_border *= *.*$", f"col.inactive_border = rgba({inactive_border})", content)
        hypr_conf.write_text(content, encoding="utf-8")

    micro_settings = home / ".config/micro/settings.json"
    if app_policy["micro"] and micro_settings.is_file():
        content = micro_settings.read_text(encoding="utf-8")
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = json.loads(re.sub(r",(\s*[}\]])", r"\1", content))
        data["colorscheme"] = micro
        micro_settings.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")

foot_ini = home / ".config/foot/foot.ini"
if foot_ini.is_file():
    content = foot_ini.read_bytes().decode("utf-8")
    # Match the full ANSI palette of the previously selected Alacritty theme.
    foot_palette = Path(sys.argv[4]) if sys.argv[4] else home / ".config/foot/themes" / (theme_name + ".ini")
    foot_keys = ("background", "foreground", *(f"regular{i}" for i in range(8)), *(f"bright{i}" for i in range(8)))
    palette_options = {}
    if not app_policy["foot"]:
        palette_options = app_policy["foot_palette"] or {}
    elif theme_path is None:
        pass  # Keep the release palette when there is no selected theme.
    elif foot_palette.is_file():
        for raw in foot_palette.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            entry = re.fullmatch(r"([a-z]+[0-9]?)=([0-9a-fA-F]{6})", line)
            if not entry or entry.group(1) not in foot_keys or entry.group(1) in palette_options:
                raise SystemExit(f"invalid staged Foot palette entry: {foot_palette}")
            palette_options[entry.group(1)] = entry.group(2).lower()
        if set(palette_options) != set(foot_keys):
            raise SystemExit(f"incomplete staged Foot palette: {foot_palette}")
    else:
        # Custom themes without a shipped Foot palette use theme UI colors.
        palette_options = {
            "background": palette["background"].lstrip("#")[:6],
            "foreground": palette["foreground"].lstrip("#")[:6],
            "regular1": palette["urgent"].lstrip("#")[:6],
            "regular2": palette["charging"].lstrip("#")[:6],
            "regular4": palette["focus"].lstrip("#")[:6],
            "regular5": palette["lockAccent"].lstrip("#")[:6],
        }
    if app_policy["foot"] and theme_path is not None:
        for role, value in stock_overrides.items():
            if role.startswith("foot."):
                palette_options[role[5:]] = value[1:]
    if palette_options:
        lines = content.splitlines(keepends=True)
        section = ""
        seen = set()
        for index, line in enumerate(lines):
            stripped = line.strip()
            if stripped.startswith("[") and stripped.endswith("]"):
                section = stripped[1:-1].strip()
                continue
            if section != "colors-dark":
                continue
            key, sep, value = line.partition("=")
            name = key.strip()
            if not sep or name not in palette_options:
                continue
            if name in seen or not re.fullmatch(r"[0-9a-fA-F]{6}", value.strip()):
                raise SystemExit(f"invalid or duplicate Foot palette entry: {name}")
            seen.add(name)
            lines[index] = key + sep + value.replace(value.strip(), palette_options[name], 1)
        if seen != set(palette_options):
            raise SystemExit("missing Foot colors-dark palette entries")
        content = "".join(lines)
    if foot_fonts:
        lines = content.splitlines(keepends=True)
        section = "main"
        seen = set()
        for index, line in enumerate(lines):
            header = re.fullmatch(r"[ \t]*\[([^\]\r\n]+)\][ \t]*(?:\r?\n)?", line)
            if header:
                section = header[1]
                continue
            if section != "main":
                continue
            entry = re.fullmatch(r"([ \t]*(font|font-bold|font-italic|font-bold-italic)[ \t]*=[ \t]*)([^\r\n]*)(\r?\n)?", line)
            if entry:
                key = entry[2]
                if key in seen:
                    raise SystemExit("duplicate staged Foot font key")
                seen.add(key)
                lines[index] = entry[1] + foot_fonts[key] + (entry[4] or "")
        if seen != set(foot_fonts):
            raise SystemExit("incomplete staged Foot font keys")
        content = "".join(lines)
    foot_ini.write_bytes(content.encode("utf-8"))

# Qt exclusions preserve only the two selected palette keys. The local
# generated scheme itself is not in the release manifest and is not replaced.
for major, values in qt_colors.items():
    path = home / f".config/qt{major}ct/qt{major}ct.conf"
    if path.is_symlink():
        raise SystemExit("unsafe staged Qt config")
    if not path.is_file():
        continue
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    section = ""
    count = 0
    found = set()
    for index, line in enumerate(lines):
        header = re.fullmatch(r"\s*\[([^\]\r\n]+)\]\s*", line)
        if header:
            section = header[1]
            count += int(section == "Appearance")
            continue
        if section != "Appearance":
            continue
        match = re.fullmatch(r"([ \t]*)(color_scheme_path|custom_palette)([ \t]*=[ \t]*)([^\r\n]*)(\r?\n)?", line)
        if match:
            key = match[2]
            if key in found:
                raise SystemExit("duplicate staged Qt palette setting")
            found.add(key)
            lines[index] = match[1] + key + match[3] + values[key] + (match[5] or "")
    if count != 1 or found != set(values):
        raise SystemExit("unsupported staged Qt appearance configuration")
    path.write_text("".join(lines), encoding="utf-8")

if theme_path is not None:
    theme_json = home / ".config/quickshell/awtarchy/theme.json"
    theme_json.parent.mkdir(parents=True, exist_ok=True)
    theme_json.write_text(json.dumps(palette, indent=2) + "\n", encoding="utf-8")
PY
}

apply_theme_to_target() {
  local repo_dir="$1" target_home="$2" theme="$3"
  local theme_script="${repo_dir}/config/hypr/themes/${theme}"
  local staged_foot="" bundle_dir="" app_policy="" engine="$repo_dir/config/awtarchy/scripts/theme_engine.py"
  if [[ -f "$engine" && ! -L "$engine" ]]; then
    app_policy="$(mktemp "${TMPD}/theme-app-policy.XXXXXXXX")" || return 1
    if ! run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 -I - stage-app-policy --theme "$theme" <"$engine" >"$app_policy"; then
      warn "Cannot safely preserve excluded application colors."
      return 1
    fi
  fi
  if [[ -z "$theme" ]]; then
    [[ -n "$app_policy" ]] || return 0
    render_theme_target "" "$target_home" "" "" "$app_policy" >/dev/null
    return
  fi
  if [[ ! -f "$theme_script" ]]; then
    [[ "$theme" =~ ^(community-[0-9a-f]{24}|personal-[0-9a-f]{32})$ &&
       -f "$engine" && ! -L "$engine" ]] || {
      warn "Selected theme is unsupported by this release: ${theme}. Select a built-in theme first."
      return 1
    }
    bundle_dir="$(mktemp -d "${TMPD}/theme-bundle.XXXXXXXX")" || return 1
    # TMPD may be root-private. Execute the trusted release source as the
    # target user via stdin, and validate the generated data before staging.
    if ! run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 -I - bundle "$theme" <"$engine" >"$bundle_dir/bundle.json"; then
      warn "Cannot read selected user theme: ${theme}"
      return 1
    fi
    python3 - "$bundle_dir" <<'PY_THEME_BUNDLE' || return 1
from pathlib import Path
import json
import re
import sys

root = Path(sys.argv[1])
source = root / "bundle.json"
if source.stat().st_size > 16384:
    raise SystemExit("oversized theme bundle")
bundle = json.loads(source.read_text(encoding="utf-8"))
if not isinstance(bundle, dict) or set(bundle) != {"legacy", "foot"}:
    raise SystemExit("invalid theme bundle")
roles = {"QS_" + key for key in ("BACKGROUND", "FOREGROUND", "HOVER", "FOCUS",
                                 "ACTIVE", "URGENT", "DARK", "CHARGING", "CRITICAL", "MUTED")}
borders = {"NEW_ACTIVE_BORDER", "NEW_INACTIVE_BORDER"}
seen = set()
for line in bundle["legacy"].splitlines():
    match = re.fullmatch(r'([A-Z_]+)="([^"]+)"', line)
    if not match:
        raise SystemExit("invalid theme assignment")
    key, value = match.groups()
    if key in seen or not (key in roles and re.fullmatch(r"#[0-9a-fA-F]{6}", value)
                           or key in borders and re.fullmatch(r"[0-9a-fA-F]{8}", value)
                           or key == "MICRO_COLORSCHEME" and value == "geany"):
        raise SystemExit("invalid theme value")
    seen.add(key)
if seen != roles | borders | {"MICRO_COLORSCHEME"}:
    raise SystemExit("incomplete theme bundle")
seen = set()
for line in bundle["foot"].splitlines():
    match = re.fullmatch(r"(background|foreground|regular[0-7]|bright[0-7])=([0-9a-fA-F]{6})", line)
    if not match or match.group(1) in seen:
        raise SystemExit("invalid Foot palette")
    seen.add(match.group(1))
if len(seen) != 18:
    raise SystemExit("incomplete Foot palette")
(root / "theme").write_text(bundle["legacy"], encoding="utf-8")
(root / "foot.ini").write_text(bundle["foot"], encoding="utf-8")
PY_THEME_BUNDLE
    theme_script="$bundle_dir/theme"
    staged_foot="$bundle_dir/foot.ini"
  fi

  local support_manifest="${TMPD}/theme-support.paths"
  : >"$support_manifest"

  # Theme scripts may touch application-owned files that are not stored in the
  # repository. Seed throwaway staging copies so target generation can run,
  # then remove them before the managed-file manifest is built.
  local micro_rel=".config/micro/settings.json"
  local micro_target="${target_home}/${micro_rel}"
  if [[ ! -e "$micro_target" && ! -L "$micro_target" ]]; then
    mkdir -p -- "$(dirname "$micro_target")"
    if [[ -f "${HOME_DIR}/${micro_rel}" ]]; then
      cp -a --no-preserve=ownership -- "${HOME_DIR}/${micro_rel}" "$micro_target"
    else
      cat >"$micro_target" <<'EOF'
{
    "colorscheme": "default",
    "autosave": 0
}
EOF
    fi
    printf '%s\n' "$micro_rel" >>"$support_manifest"
  fi

  log "Generating release target with theme: ${theme}"
  local rc=0 support_rel=""
  render_theme_target "$theme_script" "$target_home" "$theme" "$staged_foot" "$app_policy" >/dev/null || rc=$?

  while IFS= read -r support_rel; do
    [[ -n "$support_rel" ]] || continue
    rm -f -- "${target_home}/${support_rel}"
    rmdir --ignore-fail-on-non-empty "$(dirname "${target_home}/${support_rel}")" 2>/dev/null || true
  done <"$support_manifest"

  return "$rc"
}

capture_fuzzel_anchor() {
  local file="${HOME_DIR}/.config/fuzzel/fuzzel.ini"
  [[ -f "$file" ]] || return 1
  python3 - "$file" <<'PY'
import re, sys
path = sys.argv[1]
in_main = False
for raw in open(path, encoding="utf-8", errors="replace"):
    line = raw.rstrip("\n")
    if re.match(r"^\s*\[main\]\s*$", line):
        in_main = True
        continue
    if re.match(r"^\s*\[", line):
        in_main = False
    if in_main and not re.match(r"^\s*[#;]", line):
        m = re.match(r"^\s*anchor\s*=\s*(.*?)\s*$", line)
        if m:
            print(m.group(1))
            raise SystemExit(0)
raise SystemExit(1)
PY
}

restore_fuzzel_anchor() {
  local value="$1" file="${HOME_DIR}/.config/fuzzel/fuzzel.ini"
  [[ -n "$value" && -f "$file" ]] || return 0
  python3 - "$file" "$value" <<'PY'
from pathlib import Path
import re, sys
path = Path(sys.argv[1])
value = sys.argv[2]
lines = path.read_text(encoding="utf-8").splitlines()
out = []
in_main = False
main_seen = False
written = False
for line in lines:
    if re.match(r"^\s*\[main\]\s*$", line):
        if in_main and not written:
            out.append(f"anchor={value}")
            written = True
        in_main = True
        main_seen = True
        out.append(line)
        continue
    if re.match(r"^\s*\[", line):
        if in_main and not written:
            out.append(f"anchor={value}")
            written = True
        in_main = False
    if in_main and not re.match(r"^\s*[#;]", line) and re.match(r"^\s*anchor\s*=", line):
        if not written:
            out.append(f"anchor={value}")
            written = True
        continue
    out.append(line)
if in_main and not written:
    out.append(f"anchor={value}")
    written = True
if not main_seen:
    out.extend(["", "[main]", f"anchor={value}"])
path.write_text("\n".join(out) + "\n", encoding="utf-8")
PY
}

detect_hardware() {
  CPU_VENDOR="unknown"
  GPU_VENDORS=""
  GPU_DETECTION_RELIABLE=0
  IS_LAPTOP_NOW=0

  if grep -qi 'GenuineIntel' /proc/cpuinfo 2>/dev/null; then
    CPU_VENDOR="intel"
  elif grep -qi 'AuthenticAMD' /proc/cpuinfo 2>/dev/null; then
    CPU_VENDOR="amd"
  fi

  if command -v lspci >/dev/null 2>&1; then
    local lines
    lines="$(lspci -nn 2>/dev/null | grep -Ei 'VGA compatible controller|3D controller|Display controller|2D controller' || true)"
    if [[ -n "$lines" ]]; then
      local -a vendors=()
      grep -qi '\[1002:' <<<"$lines" && vendors+=(amd)
      grep -qi '\[8086:' <<<"$lines" && vendors+=(intel)
      grep -qi '\[10de:' <<<"$lines" && vendors+=(nvidia)
      if (( ${#vendors[@]} )); then
        GPU_DETECTION_RELIABLE=1
        GPU_VENDORS="$(IFS=,; printf '%s' "${vendors[*]}")"
      fi
    fi
  fi

  if [[ -d /sys/class/power_supply ]] && find /sys/class/power_supply -maxdepth 1 -type l -name 'BAT*' -print -quit 2>/dev/null | grep -q .; then
    IS_LAPTOP_NOW=1
  fi
}

state_value() {
  local key="$1" file="$2"
  [[ -r "$file" ]] || return 1
  sed -n "s/^${key}=//p" "$file" | head -n1
}

vendor_present() {
  local vendor="$1" list=",${2},"
  [[ "$list" == *",${vendor},"* ]]
}

managed_packages_file() {
  if [[ -n ${AWTARCHY_MANAGED_PACKAGES_FILE:-}
    && ${AWTARCHY_MANAGED_PACKAGES_FILE} == /tmp/*
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]];
  then
    printf '%s\n' "$AWTARCHY_MANAGED_PACKAGES_FILE"
    return 0
  fi
  printf '%s\n' '/var/lib/awtarchy/managed-packages'
}

run_update_root() {
  if [[ "${EUID}" -eq 0 ]]; then
    "$@"
    return
  fi

  have sudo || {
    warn "sudo is required for hardware system reconciliation."
    return 1
  }
  sudo -- "$@"
}

atomic_update_root_file_from_stdin() {
  local mode="$1" uid="$2" gid="$3" dest="$4"
  local dir tmp=""

  [[ "$mode" =~ ^[0-7]{3,4}$ ]] || return 1
  [[ "$uid" =~ ^[0-9]+$ && "$gid" =~ ^[0-9]+$ ]] || return 1
  [[ "$dest" == /* && "$dest" != *$'\n'* && "$dest" != *$'\r'* ]] || return 1

  dir="${dest%/*}"
  run_update_root /usr/bin/test -d "$dir" || return 1
  if ! run_update_root /usr/bin/test ! -L "$dir"; then
    warn "Refusing root write through symbolic-link directory: ${dir}"
    return 1
  fi
  if run_update_root /usr/bin/test -L "$dest"; then
    warn "Refusing root write to symbolic-link destination: ${dest}"
    return 1
  fi

  tmp="$(run_update_root /usr/bin/mktemp "${dir}/.awtarchy-write.XXXXXX")" || return 1
  if ! run_update_root /usr/bin/tee "$tmp" >/dev/null; then
    run_update_root /usr/bin/rm -f -- "$tmp" || true
    return 1
  fi
  if ! run_update_root /usr/bin/chmod "$mode" "$tmp" \
    || ! run_update_root /usr/bin/chown "${uid}:${gid}" "$tmp" \
    || ! run_update_root /usr/bin/mv -Tf -- "$tmp" "$dest";
  then
    run_update_root /usr/bin/rm -f -- "$tmp" || true
    return 1
  fi
}

managed_package_recorded() {
  local package="$1" manifest
  manifest="$(managed_packages_file)"
  [[ -r "$manifest" ]] && grep -Fxq "$package" "$manifest"
}

remove_managed_packages_matching() {
  local label="$1" regex="$2"
  local manifest tmp pkg
  local -a pkgs=()

  manifest="$(managed_packages_file)"
  [[ -r "$manifest" ]] || {
    warn "No Awtarchy package ownership manifest exists; refusing automatic ${label} package removal."
    return 0
  }

  while IFS= read -r pkg; do
    [[ -n "$pkg" ]] || continue
    [[ "$pkg" =~ $regex ]] || continue
    pacman -Qq "$pkg" >/dev/null 2>&1 && pkgs+=("$pkg")
  done <"$manifest"

  (( ${#pkgs[@]} )) || return 0
  printf '%s\n' "${label} packages installed by Awtarchy:" >&2
  printf '  %s\n' "${pkgs[@]}" >&2
  ask_yes_no "Remove these obsolete ${label} packages?" || return 0

  run_update_root /usr/bin/pacman -Rns --noconfirm "${pkgs[@]}"

  tmp="$(mktemp)"
  grep -Fvx -f <(printf '%s\n' "${pkgs[@]}") "$manifest" >"$tmp" || true
  if ! cat -- "$tmp" | atomic_update_root_file_from_stdin 0644 0 0 "$manifest"; then
    rm -f -- "$tmp"
    return 1
  fi
  rm -f -- "$tmp"
}

record_managed_packages() {
  local manifest package tmp
  manifest="$(managed_packages_file)"
  tmp="$(mktemp)"

  if [[ -r "$manifest" ]]; then
    cat -- "$manifest" >"$tmp"
  else
    : >"$tmp"
  fi

  for package in "$@"; do
    [[ -n "$package" ]] || continue
    pacman -Qq "$package" >/dev/null 2>&1 || continue
    grep -Fxq "$package" "$tmp" || printf '%s\n' "$package" >>"$tmp"
  done
  LC_ALL=C sort -u -o "$tmp" "$tmp"

  if ! run_update_root /usr/bin/install -d -m 0755 "$(dirname "$manifest")" \
    || ! cat -- "$tmp" | atomic_update_root_file_from_stdin 0644 0 0 "$manifest";
  then
    rm -f -- "$tmp"
    return 1
  fi
  rm -f -- "$tmp"
}

install_managed_pacman_packages() {
  local label="$1"
  shift
  local -a requested=("$@") missing=()
  local package

  command -v pacman >/dev/null 2>&1 || return 0

  for package in "${requested[@]}"; do
    pacman -Qq "$package" >/dev/null 2>&1 || missing+=("$package")
  done
  (( ${#missing[@]} )) || return 0

  printf '%s\n' "Required ${label} packages are missing:" >&2
  printf '  %s\n' "${missing[@]}" >&2
  ask_yes_no "Install the missing ${label} packages?" || return 0
  run_update_root /usr/bin/pacman -S --needed --noconfirm "${missing[@]}"
  record_managed_packages "${missing[@]}"
}

target_uses_direct_aur_scanner() {
  local target_home="$1"
  local target_bashrc="${target_home}/.bashrc"

  [[ -f "$target_bashrc" && ! -L "$target_bashrc" ]] || return 1
  grep -Fq 'github.com/dillacorn/awtarchy' "$target_bashrc" || return 1
  grep -Fq 'aur-scan' "$target_bashrc" || return 1
  if grep -Eq '^(aurguard|aurverify|aurinstall)[[:space:]]*\(\)' "$target_bashrc"; then
    return 1
  fi
}

ensure_update_aur_scanner() {
  if [[ -x /usr/bin/aur-scan ]] && /usr/bin/aur-scan --version >/dev/null 2>&1; then
    return 0
  fi

  if [[ ! -x /usr/bin/yay ]] || ! /usr/bin/yay --version >/dev/null 2>&1; then
    warn "The direct aur-scanner shell is ready to migrate, but /usr/bin/aur-scan is missing and a usable /usr/bin/yay is unavailable for bootstrap."
    return 1
  fi

  log "Installing stable aur-scanner before replacing the AurGuard-era shell..."
  if ! /usr/bin/yay -S --noconfirm --pgpfetch aur-scanner; then
    warn "Failed to bootstrap stable aur-scanner; the managed shell has not been migrated."
    return 1
  fi

  if [[ ! -x /usr/bin/aur-scan ]] || ! /usr/bin/aur-scan --version >/dev/null 2>&1; then
    warn "aur-scanner bootstrap completed without a usable /usr/bin/aur-scan."
    return 1
  fi
}

multilib_enabled_update() {
  [[ -f /etc/pacman.conf ]] || return 1
  awk '
    /^[[:space:]]*#/ { next }
    /^\[multilib\]/ { found=1; next }
    found && /^[[:space:]]*Include[[:space:]]*=/ { ok=1 }
    END { exit(ok ? 0 : 1) }
  ' /etc/pacman.conf
}

nvidia_stack_installed() {
  command -v pacman >/dev/null 2>&1 || return 1
  pacman -Qq 2>/dev/null | grep -E '^(nvidia|nvidia-open|nvidia-[0-9]{3}xx|linux-cachyos.*-nvidia)(-|$)|^nvidia-utils$' >/dev/null
}

ensure_current_hardware_packages() {
  command -v pacman >/dev/null 2>&1 || return 0

  local -a common=(mesa libglvnd vulkan-icd-loader)
  local -a amd=(vulkan-radeon) intel=(vulkan-intel)
  if multilib_enabled_update; then
    common+=(lib32-mesa lib32-libglvnd lib32-vulkan-icd-loader)
    amd+=(lib32-vulkan-radeon)
    intel+=(lib32-vulkan-intel)
  fi
  install_managed_pacman_packages "common graphics" "${common[@]}"
  if vendor_present amd "$GPU_VENDORS"; then
    install_managed_pacman_packages "AMD Vulkan" "${amd[@]}"
  fi
  if vendor_present intel "$GPU_VENDORS"; then
    install_managed_pacman_packages "Intel Vulkan" "${intel[@]}"
  fi

  if vendor_present nvidia "$GPU_VENDORS" && ! nvidia_stack_installed; then
    warn "NVIDIA hardware is detected but no NVIDIA driver stack is installed."
    if ask_yes_no "Run Awtarchy GPU dependency automation for the detected GPU hardware?"; then
      if ! ( install_gpu_dependencies_main ); then
        warn "GPU dependency automation failed. Existing configuration was not removed."
      fi
    fi
  fi

  local tlp_was_missing=0 thermald_was_missing=0
  if (( IS_LAPTOP_NOW == 1 )); then
    pacman -Qq tlp >/dev/null 2>&1 || tlp_was_missing=1
    install_managed_pacman_packages "laptop power-management" tlp
    if (( tlp_was_missing == 1 )) && pacman -Qq tlp >/dev/null 2>&1; then
      run_update_root /usr/bin/systemctl enable --now tlp.service || true
    fi

    if [[ "$CPU_VENDOR" == "intel" ]]; then
      pacman -Qq thermald >/dev/null 2>&1 || thermald_was_missing=1
      install_managed_pacman_packages "Intel laptop thermald" thermald
      if (( thermald_was_missing == 1 )) && pacman -Qq thermald >/dev/null 2>&1; then
        run_update_root /usr/bin/systemctl enable --now thermald.service || true
      fi
    fi
  fi
}

comment_nvidia_lua_env() {
  local rel=".config/hypr/hyprland.lua"
  local file="${HOME_DIR}/${rel}" tmp
  [[ -f "$file" ]] || return 0
  tmp="$(mktemp)"
  python3 - "$file" "$tmp" <<'PY'
from pathlib import Path
import re, sys
source = Path(sys.argv[1])
out = Path(sys.argv[2])
keys = {
    "GBM_BACKEND", "__GLX_VENDOR_LIBRARY_NAME", "LIBVA_DRIVER_NAME",
    "NVD_BACKEND", "__GL_GSYNC_ALLOWED", "__GL_VRR_ALLOWED"
}
lines = []
for line in source.read_text(encoding="utf-8").splitlines():
    match = re.match(r'^(\s*)(?!--)hl\.env\("([^"]+)"', line)
    if match and match.group(2) in keys:
        line = match.group(1) + "-- " + line[len(match.group(1)):]
    lines.append(line)
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
PY

  if cmp -s -- "$file" "$tmp"; then
    rm -f -- "$tmp"
    return 0
  fi

  local already_changed=0 item
  for item in "${CHANGED[@]}"; do
    [[ "$item" == "$rel" ]] && already_changed=1
  done
  if (( already_changed == 0 )); then
    snapshot_for_rollback "$rel" "$file" || return 1
    make_persistent_backup "$file" || return 1
    ROLLBACK_PATHS+=("$rel")
    CHANGED+=("$rel")
  fi
  if ! validate_candidate "$tmp" "$rel" || ! atomic_copy "$tmp" "$file"; then
    rm -f -- "$tmp"
    rollback_changes
    return 1
  fi
  rm -f -- "$tmp"
}

remove_exact_nvidia_files() {
  local file normalized
  for file in /etc/modprobe.d/nvidia-drm.conf /etc/modprobe.d/blacklist-nouveau.conf; do
    [[ -e "$file" ]] || continue
    if [[ -L "$file" ]]; then
      warn "Leaving symbolic-link NVIDIA system file untouched: $file"
      continue
    fi
    normalized="$(run_update_root /usr/bin/cat -- "$file" 2>/dev/null | sed '/^[[:space:]]*$/d' | sed 's/[[:space:]]*$//')" || continue
    case "$file:$normalized" in
      "/etc/modprobe.d/nvidia-drm.conf:options nvidia_drm modeset=1")
        run_update_root /usr/bin/rm -f -- "$file"
        ;;
      "/etc/modprobe.d/blacklist-nouveau.conf:"$'blacklist nouveau\noptions nouveau modeset=0')
        run_update_root /usr/bin/rm -f -- "$file"
        ;;
      *)
        warn "Leaving modified NVIDIA system file untouched: $file"
        ;;
    esac
  done
}

remove_nvidia_boot_entries() {
  local changed=0 file tmp mode uid gid backup source_tmp
  local -a files=()

  if run_update_root /usr/bin/test -d /boot/loader/entries; then
    while IFS= read -r -d '' file; do
      files+=("$file")
    done < <(run_update_root /usr/bin/find /boot/loader/entries -maxdepth 1 -type f -name '*.conf' -print0 2>/dev/null || true)
  fi

  for file in /etc/default/grub /boot/limine/limine.conf /boot/limine.conf /boot/EFI/limine/limine.conf /boot/limine/limine.cfg /boot/limine.cfg; do
    run_update_root /usr/bin/test -f "$file" && files+=("$file")
  done

  for file in "${files[@]}"; do
    run_update_root /usr/bin/test ! -L "$file" || {
      warn "Leaving symbolic-link bootloader file untouched: $file"
      continue
    }
    run_update_root /usr/bin/grep -Eq 'nvidia[-_]drm\.modeset=1' "$file" || continue

    tmp="$(mktemp)"
    run_update_root /usr/bin/cat -- "$file" \
      | sed -E 's/(^|[[:space:]])nvidia[-_]drm\.modeset=1([[:space:]]|$)/ /g; s/[[:space:]]+/ /g; s/ =/=/g; s/[[:space:]]+$//' \
      >"$tmp"
    mode="$(run_update_root /usr/bin/stat -c '%a' -- "$file")"
    uid="$(run_update_root /usr/bin/stat -c '%u' -- "$file")"
    gid="$(run_update_root /usr/bin/stat -c '%g' -- "$file")"
    backup="${file}.backup.$(stamp)"
    run_update_root /usr/bin/cp -a -- "$file" "$backup"
    if ! cat -- "$tmp" | atomic_update_root_file_from_stdin "$mode" "$uid" "$gid" "$file"; then
      rm -f -- "$tmp"
      return 1
    fi
    rm -f -- "$tmp"
    changed=1
  done

  if run_update_root /usr/bin/test -f /etc/mkinitcpio.conf \
    && run_update_root /usr/bin/test ! -L /etc/mkinitcpio.conf \
    && run_update_root /usr/bin/grep -Eq 'MODULES=.*nvidia' /etc/mkinitcpio.conf;
  then
    source_tmp="$(mktemp)"
    tmp="$(mktemp)"
    run_update_root /usr/bin/cat -- /etc/mkinitcpio.conf >"$source_tmp"
    python3 - "$source_tmp" "$tmp" <<'PY'
from pathlib import Path
import re, sys
source = Path(sys.argv[1])
out_path = Path(sys.argv[2])
remove = {"nvidia", "nvidia_modeset", "nvidia_uvm", "nvidia_drm"}
out = []
for line in source.read_text().splitlines():
    m = re.match(r'^(\s*MODULES=\()(.*)(\)\s*)$', line)
    if m:
        words = [w for w in m.group(2).split() if w not in remove]
        line = m.group(1) + " ".join(words) + m.group(3)
    out.append(line)
out_path.write_text("\n".join(out) + "\n")
PY
    mode="$(run_update_root /usr/bin/stat -c '%a' -- /etc/mkinitcpio.conf)"
    uid="$(run_update_root /usr/bin/stat -c '%u' -- /etc/mkinitcpio.conf)"
    gid="$(run_update_root /usr/bin/stat -c '%g' -- /etc/mkinitcpio.conf)"
    backup="/etc/mkinitcpio.conf.backup.$(stamp)"
    run_update_root /usr/bin/cp -a -- /etc/mkinitcpio.conf "$backup"
    if ! cat -- "$tmp" | atomic_update_root_file_from_stdin "$mode" "$uid" "$gid" /etc/mkinitcpio.conf; then
      rm -f -- "$source_tmp" "$tmp"
      return 1
    fi
    rm -f -- "$source_tmp" "$tmp"
    changed=1
  fi

  if (( changed == 1 )); then
    if command -v grub-mkconfig >/dev/null 2>&1 && run_update_root /usr/bin/test -f /boot/grub/grub.cfg; then
      run_update_root /usr/bin/grub-mkconfig -o /boot/grub/grub.cfg || true
    fi
    if command -v mkinitcpio >/dev/null 2>&1; then
      run_update_root /usr/bin/mkinitcpio -P
    elif command -v dracut >/dev/null 2>&1; then
      run_update_root /usr/bin/dracut --regenerate-all --force
    fi
  fi
}

hardware_reconcile() {
  detect_hardware
  local prev_cpu="" prev_gpu="" prev_laptop="" gpu_cleanup_allowed=1
  prev_cpu="$(state_value cpu_vendor "$HARDWARE_FILE" || true)"
  prev_gpu="$(state_value gpu_vendors "$HARDWARE_FILE" || true)"
  prev_laptop="$(state_value is_laptop "$HARDWARE_FILE" || true)"

  {
    printf 'Hardware detected:\n'
    printf '  CPU vendor: %s\n' "$CPU_VENDOR"
    printf '  GPU vendors: %s\n' "${GPU_VENDORS:-unknown}"
    printf '  Laptop: %s\n' "$IS_LAPTOP_NOW"
    if [[ -n "$prev_cpu" ]]; then
      printf 'Previous Awtarchy state: CPU=%s GPU=%s laptop=%s\n' "$prev_cpu" "$prev_gpu" "$prev_laptop"
    fi
  } | tee -a "$AUDIT_LOG"

  if (( GPU_DETECTION_RELIABLE == 0 )); then
    gpu_cleanup_allowed=0
    warn "GPU detection was inconclusive; no vendor cleanup will be attempted."
  fi

  if (( gpu_cleanup_allowed == 1 )); then
    if vendor_present nvidia "$prev_gpu" && ! vendor_present nvidia "$GPU_VENDORS"; then
      warn "NVIDIA hardware was previously recorded but is no longer detected."
      if ask_yes_no "Disable obsolete NVIDIA Hyprland settings and clean Awtarchy-owned NVIDIA system state?"; then
        comment_nvidia_lua_env
        remove_managed_packages_matching "NVIDIA" '^(nvidia|lib32-nvidia|opencl-nvidia|lib32-opencl-nvidia|libva-nvidia-driver|egl-wayland|linux-cachyos.*-nvidia)'
        remove_exact_nvidia_files
        remove_nvidia_boot_entries
      fi
    fi

    if vendor_present amd "$prev_gpu" && ! vendor_present amd "$GPU_VENDORS"; then
      remove_managed_packages_matching "AMD Vulkan" '^(vulkan-radeon|lib32-vulkan-radeon)$'
    fi

    if vendor_present intel "$prev_gpu" && ! vendor_present intel "$GPU_VENDORS"; then
      remove_managed_packages_matching "Intel Vulkan" '^(vulkan-intel|lib32-vulkan-intel)$'
    fi
  fi

  if [[ "$prev_cpu" == "intel" && "$CPU_VENDOR" != "intel" && "$CPU_VENDOR" != "unknown" ]]; then
    if managed_package_recorded thermald; then
      if systemctl is-enabled thermald.service >/dev/null 2>&1; then
        run_update_root /usr/bin/systemctl disable --now thermald.service || true
      fi
      remove_managed_packages_matching "Intel CPU thermald" '^thermald$'
    else
      warn "thermald is not recorded as Awtarchy-owned; leaving it untouched."
    fi
  fi

  if [[ "$prev_laptop" == "1" && "$IS_LAPTOP_NOW" == "0" ]]; then
    if managed_package_recorded tlp; then
      if systemctl is-enabled tlp.service >/dev/null 2>&1; then
        run_update_root /usr/bin/systemctl disable --now tlp.service || true
      fi
    fi
    remove_managed_packages_matching "laptop power-management" '^(tlp|tlpui)$'
  fi

  if (( gpu_cleanup_allowed == 0 )); then
    local saved_gpu="$GPU_VENDORS"
    GPU_VENDORS=""
    ensure_current_hardware_packages
    GPU_VENDORS="$saved_gpu"
  else
    ensure_current_hardware_packages
  fi

  if ! is_cachyos_install; then
    configure_mdns_stack
  fi
}


print_hardware_preview() {
  detect_hardware
  local prev_cpu="" prev_gpu="" prev_laptop=""
  prev_cpu="$(state_value cpu_vendor "$HARDWARE_FILE" || true)"
  prev_gpu="$(state_value gpu_vendors "$HARDWARE_FILE" || true)"
  prev_laptop="$(state_value is_laptop "$HARDWARE_FILE" || true)"

  printf '\nHardware review:\n'
  printf '  Current CPU vendor: %s\n' "$CPU_VENDOR"
  printf '  Current GPU vendors: %s\n' "${GPU_VENDORS:-unknown}"
  printf '  Current form factor: %s\n' "$([[ "$IS_LAPTOP_NOW" == 1 ]] && printf laptop || printf desktop)"
  if [[ -n "$prev_cpu" || -n "$prev_gpu" || -n "$prev_laptop" ]]; then
    printf '  Previous state: CPU=%s GPU=%s laptop=%s\n' "${prev_cpu:-unknown}" "${prev_gpu:-unknown}" "${prev_laptop:-unknown}"
  else
    printf '  Previous state: not recorded yet\n'
  fi

  if (( GPU_DETECTION_RELIABLE == 0 )); then
    printf '  GPU cleanup: disabled because detection is inconclusive\n'
  else
    vendor_present nvidia "$prev_gpu" && ! vendor_present nvidia "$GPU_VENDORS" \
      && printf '  Proposed transition: remove Awtarchy-owned NVIDIA state after confirmation\n'
    vendor_present amd "$prev_gpu" && ! vendor_present amd "$GPU_VENDORS" \
      && printf '  Proposed transition: remove Awtarchy-owned AMD Vulkan packages after confirmation\n'
    vendor_present intel "$prev_gpu" && ! vendor_present intel "$GPU_VENDORS" \
      && printf '  Proposed transition: remove Awtarchy-owned Intel Vulkan packages after confirmation\n'
  fi
  if [[ "$prev_cpu" == intel && "$CPU_VENDOR" != intel && "$CPU_VENDOR" != unknown ]]; then
    printf '  Proposed transition: disable/remove Awtarchy-owned thermald after confirmation\n'
  fi
  if [[ "$prev_laptop" == 1 && "$IS_LAPTOP_NOW" == 0 ]]; then
    printf '  Proposed transition: disable/remove Awtarchy-owned laptop power tools after confirmation\n'
  fi
  printf '\n'
}

write_hardware_state() {
  local saved_cpu="$CPU_VENDOR" saved_gpu="$GPU_VENDORS"
  if [[ "$saved_cpu" == "unknown" && -r "$HARDWARE_FILE" ]]; then
    saved_cpu="$(state_value cpu_vendor "$HARDWARE_FILE" || printf 'unknown')"
  fi
  if (( GPU_DETECTION_RELIABLE == 0 )) && [[ -r "$HARDWARE_FILE" ]]; then
    saved_gpu="$(state_value gpu_vendors "$HARDWARE_FILE" || true)"
  fi

  mkdir -p -- "$(dirname "$HARDWARE_FILE")"
  {
    printf 'cpu_vendor=%s\n' "$saved_cpu"
    printf 'gpu_vendors=%s\n' "$saved_gpu"
    printf 'is_laptop=%s\n' "$IS_LAPTOP_NOW"
    printf 'updated_at=%s\n' "$(ts)"
  } >"$HARDWARE_FILE"
}

bootstrap_previous_baseline() {
  local active_theme="$1"
  local version_file="" old_tag="" old_updated_at=""
  local old_tgz old_top old_repo old_home old_manifest
  local source_repo="" local_ref="" history_ref="" archive_ready=0 recovered_locally=0

  if [[ -d "$BASELINE_HOME" && -r "$MANIFEST_FILE" ]]; then
    if quickshell_hyprland_has_legacy_refs "${HOME_DIR}/.config/hypr/hyprland.lua" \
      && ! quickshell_hyprland_has_legacy_refs "${BASELINE_HOME}/.config/hypr/hyprland.lua";
    then
      log "Live Hyprland still references the retired Awtarchy shell; reconstructing the previous stable baseline before migration."
    else
      return 0
    fi
  fi

  for version_file in \
    "${STATE_DIR}/config-version" \
    "${STATE_DIR}/baseline/metadata" \
    "${STATE_DIR}/command-version" \
    "${HOME_DIR}/.cache/awtarchy/version"
  do
    old_tag="$(sed -n 's/^tag=//p' "$version_file" 2>/dev/null | head -n1 || true)"
    [[ -n "$old_tag" ]] || continue
    case "$old_tag" in
      unknown|unreleased)
        old_tag=""
        continue
        ;;
    esac
    if [[ $old_tag =~ ^.+@[0-9a-fA-F]{40}$ ]]; then
      old_tag=""
      continue
    fi
    old_updated_at="$(
      sed -n -E 's/^(updated_at|installed_at|migrated_at|generated_at)=//p' \
        "$version_file" 2>/dev/null | head -n1 || true
    )"
    break
  done

  [[ -n "$old_tag" ]] || {
    warn "No previous release tag is available; legacy differences will be preserved conservatively."
    return 0
  }

  log "Reconstructing previous generated baseline from release: ${old_tag}"
  old_tgz="${TMPD}/previous-awtarchy.tgz"

  if download_release_tarball "$old_tag" "$old_tgz" 30; then
    archive_ready=1
  else
    warn "The previous release tag ${old_tag} is no longer available from GitHub."

    source_repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
    if command -v git >/dev/null 2>&1 && git -C "$source_repo" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
      local_ref="$(
        git -C "$source_repo" rev-parse --verify "refs/tags/${old_tag}^{commit}" 2>/dev/null \
          || true
      )"

      if [[ -z "$local_ref" && -n "$old_updated_at" ]]; then
        for history_ref in refs/remotes/origin/main refs/heads/main HEAD; do
          git -C "$source_repo" rev-parse --verify "${history_ref}^{commit}" >/dev/null 2>&1 \
            || continue
          local_ref="$(
            git -C "$source_repo" rev-list -1 --before="$old_updated_at" "$history_ref" 2>/dev/null \
              || true
          )"
          [[ -n "$local_ref" ]] && break
        done
      fi

      if [[ -n "$local_ref" ]]; then
        local prefix="awtarchy-previous-${local_ref:0:12}"
        if git -C "$source_repo" archive \
          --format=tar.gz \
          --prefix="${prefix}/" \
          --output="$old_tgz" \
          "$local_ref"
        then
          archive_ready=1
          recovered_locally=1
          log "Recovered a previous-release candidate from local Git history: ${local_ref:0:12}"
        fi
      fi
    fi
  fi

  if (( archive_ready == 0 )); then
    warn "Could not reconstruct previous release ${old_tag}; using conservative legacy handling."
    return 0
  fi

  if ! old_top="$(tar_topdir "$old_tgz")"; then
    warn "Previous release archive ${old_tag} was unreadable; using conservative legacy handling."
    return 0
  fi

  mkdir -p -- "${TMPD}/previous-release"
  tar -xzf "$old_tgz" -C "${TMPD}/previous-release"
  old_repo="${TMPD}/previous-release/${old_top}"
  old_home="${TMPD}/previous-target-home"
  build_target_home "$old_repo" "$old_home"

  if [[ -n "$active_theme" && -f "${old_repo}/config/hypr/themes/${active_theme}" ]]; then
    if ! apply_theme_to_target "$old_repo" "$old_home" "$active_theme"; then
      warn "Could not generate the previous themed baseline; using conservative legacy handling."
      return 0
    fi
  fi

  if (( recovered_locally == 1 )); then
    local score exact comparable percent
    score="$(
      python3 - "$HOME_DIR" "$old_home" <<'PY'
from pathlib import Path
import os
import sys

live = Path(sys.argv[1])
candidate = Path(sys.argv[2])

exact = 0
comparable = 0

for candidate_path in candidate.rglob("*"):
    if not (candidate_path.is_file() or candidate_path.is_symlink()):
        continue

    rel = candidate_path.relative_to(candidate)
    live_path = live / rel

    if not (live_path.exists() or live_path.is_symlink()):
        continue

    comparable += 1

    if candidate_path.is_symlink() or live_path.is_symlink():
        if (
            candidate_path.is_symlink()
            and live_path.is_symlink()
            and os.readlink(candidate_path) == os.readlink(live_path)
        ):
            exact += 1
        continue

    try:
        if candidate_path.read_bytes() == live_path.read_bytes():
            exact += 1
    except OSError:
        pass

percent = int((exact * 100) / comparable) if comparable else 0
print(exact, comparable, percent)
PY
    )"
    IFS=" " read -r exact comparable percent <<<"$score"

    log "Recovered baseline confidence: ${exact}/${comparable} comparable files match exactly (${percent}%)."

    if (( comparable < 10 || exact < 5 || percent < 35 )); then
      warn "The recovered local-history candidate does not match enough installed files to trust."
      warn "Using conservative legacy handling instead of risking an incorrect three-way baseline."
      return 0
    fi
  fi

  old_manifest="${TMPD}/previous-manifest.paths"
  find "$old_home" \( -type f -o -type l \) -printf '%P\n' | LC_ALL=C sort >"$old_manifest"
  BASELINE_HOME="$old_home"
  MANIFEST_FILE="$old_manifest"
}

home_rel_to_repo_path() {
  local rel="$1"
  case "$rel" in
    .config/*)
      printf 'config/%s\n' "${rel#.config/}"
      ;;
    .local/share/*)
      printf 'local/share/%s\n' "${rel#.local/share/}"
      ;;
    .bashrc)
      printf 'bashrc\n'
      ;;
    .bash_profile)
      printf 'bash_profile\n'
      ;;
    .Xresources)
      printf 'Xresources\n'
      ;;
    Pictures/wallpapers/awtarchy_geology.png)
      printf 'awtarchy_geology.png\n'
      ;;
    *)
      return 1
      ;;
  esac
}

augment_baseline_from_local_git_history() {
  local target_home="$1"
  local source_repo augmented_root augmented_home augmented_manifest
  local rel repo_path local_file recovered_file commit tree_mode
  local recovered=0

  source_repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
  command -v git >/dev/null 2>&1 || return 0
  git -C "$source_repo" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 0

  augmented_root="${TMPD}/augmented-baseline"
  augmented_home="${augmented_root}/home"
  augmented_manifest="${augmented_root}/manifest.paths"
  rm -rf -- "$augmented_root"
  mkdir -p -- "$augmented_home"

  if [[ -d "$BASELINE_HOME" ]]; then
    cp -a --no-preserve=ownership -- "$BASELINE_HOME/." "$augmented_home/"
  fi
  if [[ -r "$MANIFEST_FILE" ]]; then
    cp -- "$MANIFEST_FILE" "$augmented_manifest"
  else
    : >"$augmented_manifest"
  fi

  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    [[ -e "${augmented_home}/${rel}" || -L "${augmented_home}/${rel}" ]] && continue

    local_file="${HOME_DIR}/${rel}"
    [[ -f "$local_file" && ! -L "$local_file" ]] || continue

    repo_path="$(home_rel_to_repo_path "$rel" || true)"
    [[ -n "$repo_path" ]] || continue

    recovered_file="${augmented_root}/candidate"
    while IFS= read -r commit; do
      [[ -n "$commit" ]] || continue
      if ! git -C "$source_repo" show "${commit}:${repo_path}" >"$recovered_file" 2>/dev/null; then
        continue
      fi
      cmp -s -- "$local_file" "$recovered_file" || continue

      mkdir -p -- "$(dirname -- "${augmented_home}/${rel}")"
      cp -- "$recovered_file" "${augmented_home}/${rel}"

      tree_mode="$(
        git -C "$source_repo" ls-tree "$commit" -- "$repo_path" 2>/dev/null \
          | awk 'NR == 1 { print $1 }'
      )"
      case "$rel" in
        .config/awtarchy/scripts/*|.config/hypr/scripts/*|.config/hypr/themes/*|.config/waybar/scripts/*)
          chmod 0755 "${augmented_home}/${rel}"
          ;;
        *)
          if [[ "$tree_mode" == "100755" ]]; then
            chmod 0755 "${augmented_home}/${rel}"
          else
            chmod 0644 "${augmented_home}/${rel}"
          fi
          ;;
      esac

      printf '%s\n' "$rel" >>"$augmented_manifest"
      ((recovered++)) || true
      break
    done < <(
      git -C "$source_repo" log --all --format='%H' -- "$repo_path" 2>/dev/null
    )
  done < <(
    find "$target_home" \( -type f -o -type l \) -printf '%P\n' \
      | LC_ALL=C sort
  )

  if (( recovered == 0 )); then
    rm -rf -- "$augmented_root"
    return 0
  fi

  LC_ALL=C sort -u -o "$augmented_manifest" "$augmented_manifest"
  normalize_managed_executables "$augmented_home"
  BASELINE_HOME="$augmented_home"
  MANIFEST_FILE="$augmented_manifest"
  log "Recovered ${recovered} missing baseline file(s) by matching installed content to local Git history."
}

validate_managed_relative_path() {
  local rel="$1"
  [[ -n $rel && $rel != /* \
    && $rel != *$'\n'* && $rel != *$'\r'* && $rel != *$'\t'* \
    && $rel != *$'\\'* \
    && "/$rel/" != *'/../'* && "/$rel/" != *'/./'* && "/$rel/" != *'//'* ]] \
    || return 1

  case "$rel" in
    .bashrc|.bash_profile|.Xresources|.config/mimeapps.list|.config/gamemode.ini)
      return 0
      ;;
    .config/awtarchy/scripts/*|.config/hypr/*|.config/quickshell/*|.config/alacritty/*|.config/foot/*|.config/gtk-3.0/*|\
    .config/Kvantum/*|.config/SpeedCrunch/*|.config/fastfetch/*|\
    .config/pcmanfm-qt/*|.config/yazi/*|.config/xdg-desktop-portal/*|\
    .config/qt5ct/*|.config/qt6ct/*|.config/lsfg-vk/*|.config/wiremix/*|\
    .config/cava/*|.config/micro/*|.config/ddcutil/*|\
    .config/waybar/*|.config/fuzzel/*|.config/mako/*|.config/wlogout/*|.config/wofi/*|\
    .local/share/nwg-look/*|.local/share/SpeedCrunch/*|.local/share/applications/*|\
    Pictures/wallpapers/awtarchy_geology.png)
      return 0
      ;;
  esac
  return 1
}

validate_plan_row() {
  local class="$1" rel="$2" local_file="$3" target_file="$4" baseline_file="$5"
  case "$class" in
    NEW|OUTDATED|USER|LEGACY|BOTH|REMOVED|ORPHANED) ;;
    *) return 1 ;;
  esac
  validate_managed_relative_path "$rel" || return 1
  [[ $local_file == "${HOME_DIR}/${rel}" \
    && $target_file == "${TARGET_STAGE_HOME}/${rel}" \
    && $baseline_file == "${BASELINE_HOME}/${rel}" ]]
}

build_plan() {
  local target_home="$1" plan_file="$2"
  python3 - "$HOME_DIR" "$target_home" "$BASELINE_HOME" "$MANIFEST_FILE" "$plan_file" <<'PY'
from pathlib import Path, PurePosixPath
import json, os, re, stat, sys
home, target, baseline, manifest, out = map(Path, sys.argv[1:])

CONFIG_ROOTS = {
    "hypr", "quickshell", "alacritty", "foot", "gtk-3.0", "Kvantum",
    "SpeedCrunch", "fastfetch", "pcmanfm-qt", "yazi",
    "xdg-desktop-portal", "qt5ct", "qt6ct", "lsfg-vk", "wiremix",
    "cava", "micro", "ddcutil", "waybar", "fuzzel", "mako",
    "wlogout", "wofi",
}

def valid_rel(raw):
    if not raw or raw.startswith("/") or "\\" in raw or any(c in raw for c in "\n\r\t\0"):
        return False
    path = PurePosixPath(raw)
    if any(part in {"", ".", ".."} for part in raw.split("/")):
        return False
    parts = path.parts
    if raw in {".bashrc", ".bash_profile", ".Xresources", ".config/mimeapps.list", ".config/gamemode.ini"}:
        return True
    if len(parts) >= 4 and parts[:3] == (".config", "awtarchy", "scripts"):
        return True
    if len(parts) >= 3 and parts[0] == ".config" and parts[1] in CONFIG_ROOTS:
        return True
    if len(parts) >= 4 and parts[:3] in {
        (".local", "share", "nwg-look"),
        (".local", "share", "SpeedCrunch"),
        (".local", "share", "applications"),
    }:
        return True
    return raw == "Pictures/wallpapers/awtarchy_geology.png"

def paths(root):
    if not root.exists():
        return set()
    found = set()
    for p in root.rglob("*"):
        if p.is_file() or p.is_symlink():
            rel = p.relative_to(root).as_posix()
            if not valid_rel(rel):
                raise SystemExit(f"unsafe managed target path: {rel}")
            found.add(rel)
    return found

def semantic_file_bytes(rel, path):
    data = path.read_bytes()

    if rel == ".config/micro/bindings.json":
        try:
            parsed = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return data
        return json.dumps(
            parsed,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")

    ini_like = {
        ".config/SpeedCrunch/SpeedCrunch.ini",
        ".config/pcmanfm-qt/default/settings.conf",
        ".config/qt5ct/qt5ct.conf",
        ".config/qt6ct/qt6ct.conf",
    }
    if rel not in ini_like:
        return data

    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data

    section = ""
    normalized = []
    speedcrunch_noise = {
        "Layout\\ManualWindowGeometry",
        "Layout\\State",
        "Layout\\WindowGeometry",
        "Layout\\WindowOnFullScreen",
    }
    pcman_noise = {
        "Desktop": {
            "LastSlide",
            "ScreenNames",
            "WallpaperDialogSize",
            "WallpaperDialogSplitterPos",
        },
        "FolderView": {"CustomColumnWidths"},
        "Search": {"ContentPatterns", "NamePatterns"},
        "Window": {
            "LastWindowHeight",
            "LastWindowMaximized",
            "LastWindowWidth",
            "SplitViewTabsNum",
            "SplitterPos",
            "TabPaths",
        },
    }

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            normalized.append(raw_line)
            continue

        key = stripped.split("=", 1)[0] if "=" in stripped else ""

        if rel == ".config/SpeedCrunch/SpeedCrunch.ini" and section == "SpeedCrunch" and key in speedcrunch_noise:
            continue

        if rel == ".config/pcmanfm-qt/default/settings.conf":
            if key in pcman_noise.get(section, set()):
                continue
            if (
                section == "Desktop"
                and key == "NoItemTooltip"
                and stripped.split("=", 1)[1].strip().lower() == "false"
            ):
                continue
            if section == "Desktop" and key == "Font":
                raw_line = re.sub(r',,0,0"$', '"', raw_line)

        if (
            rel in {".config/qt5ct/qt5ct.conf", ".config/qt6ct/qt6ct.conf"}
            and section == "SettingsWindow"
            and key == "geometry"
        ):
            continue

        normalized.append(raw_line)

    return ("\n".join(normalized) + "\n").encode("utf-8")


def identity(rel, path):
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink():
        return ("link", os.readlink(path))
    mode = stat.S_IMODE(path.stat().st_mode)
    return ("file", mode, semantic_file_bytes(rel, path))

new_paths = paths(target)
old_paths = set()
legacy_nonmanaged_baseline_paths = {
    ".local/state/awtarchy/active-theme",
}
if manifest.is_file():
    for line in manifest.read_text().splitlines():
        rel = line.strip()
        if not rel:
            continue
        if rel in legacy_nonmanaged_baseline_paths:
            continue
        if not valid_rel(rel):
            raise SystemExit(f"unsafe managed baseline path: {rel}")
        old_paths.add(rel)
all_paths = sorted(new_paths | old_paths)
rows = []
for rel in all_paths:
    local = home / rel
    new = target / rel
    old = baseline / rel
    li, ni, oi = identity(rel, local), identity(rel, new), identity(rel, old)
    # Alacritty is optional after the Foot transition. Do not delete an
    # existing Alacritty configuration merely because Awtarchy no longer
    # ships or updates it. Dropping it from the new baseline makes it
    # user-owned for subsequent updates, even in clean/reset mode.
    if (rel.startswith(".config/alacritty/")
        or rel.startswith(".config/SpeedCrunch/")
        or rel.startswith(".local/share/SpeedCrunch/")) and ni is None:
        continue
    if ni is not None and li == ni:
        continue
    if ni is None:
        cls = "REMOVED" if oi is not None and li == oi else "ORPHANED"
    elif li is None:
        cls = "NEW"
    elif oi is None:
        cls = "LEGACY"
    elif li == oi:
        cls = "OUTDATED"
    elif ni == oi:
        cls = "USER"
    else:
        cls = "BOTH"
    rows.append((cls, rel, str(local), str(new), str(old)))
with out.open("w", encoding="utf-8") as f:
    for row in rows:
        f.write("\t".join(row) + "\n")
PY
}

read_update_key() {
  local key="" rest="" c=""
  IFS= read -rsn1 key </dev/tty || return 1
  if [[ "$key" == $'\033' ]]; then
    rest=""
    while IFS= read -rsn1 -t 0.02 c </dev/tty; do
      rest+="$c"
      [[ "$c" == "M" || "$c" == "m" || ${#rest} -ge 32 ]] && break
    done
    key+="$rest"
  fi
  printf '%s' "$key"
}

enable_mouse() {
  printf '\033[?1000h\033[?1006h' >/dev/tty
  MOUSE_ENABLED=1
}

disable_mouse() {
  printf '\033[?1000l\033[?1006l' >/dev/tty 2>/dev/null || true
  MOUSE_ENABLED=0
}

file_summary() {
  local label="$1" file="$2"
  if [[ -f "$file" ]]; then
    printf '%s SHA-256: %s\n' "$label" "$(sha256sum "$file" | awk '{print $1}')"
    printf '%s lines: %s\n' "$label" "$(wc -l <"$file")"
  elif [[ -L "$file" ]]; then
    printf '%s symlink: %s\n' "$label" "$(readlink "$file")"
  else
    printf '%s: missing\n' "$label"
  fi
}

view_diff_file() {
  local file="$1" key="" height=24 page_size=20 offset=0 max_offset=0 i=0
  local -a lines=()

  mapfile -t lines <"$file"
  while true; do
    height="$(tput lines 2>/dev/null || printf '24')"
    [[ "$height" =~ ^[0-9]+$ ]] || height=24
    page_size=$((height - 4))
    (( page_size < 5 )) && page_size=5

    max_offset=$((${#lines[@]} - page_size))
    (( max_offset < 0 )) && max_offset=0
    (( offset > max_offset )) && offset="$max_offset"
    (( offset < 0 )) && offset=0

    printf '\033[H\033[2J' >/dev/tty
    printf 'Awtarchy diff review  [q/Esc/Enter: return]  [Up/Down/PgUp/PgDn: scroll]\n\n' >/dev/tty
    for (( i = 0; i < page_size && offset + i < ${#lines[@]}; i++ )); do
      printf '%s\n' "${lines[offset + i]}" >/dev/tty
    done

    printf '\nLines %d-%d of %d\n' \
      "$(( ${#lines[@]} == 0 ? 0 : offset + 1 ))" \
      "$(( offset + i ))" "${#lines[@]}" >/dev/tty

    key="$(read_update_key || true)"
    case "$key" in
      q|Q) return 0 ;;
      $'\033') return 0 ;;
      $'\n'|$'\r'|"") return 0 ;;
      $'\033[A') (( offset > 0 )) && offset=$((offset - 1)) || true ;;
      $'\033[B') (( offset < max_offset )) && offset=$((offset + 1)) || true ;;
      $'\033[5~') offset=$((offset - page_size)); (( offset < 0 )) && offset=0 ;;
      $'\033[6~') offset=$((offset + page_size)); (( offset > max_offset )) && offset="$max_offset" ;;
    esac
  done
}

show_diff() {
  local class="$1" rel="$2" local_file="$3" target_file="$4" baseline_file="$5"
  disable_mouse
  local tmp="${TMPD}/diff.$RANDOM" left="$local_file" right="$target_file"
  [[ -e "$left" || -L "$left" ]] || left=/dev/null
  [[ -e "$right" || -L "$right" ]] || right=/dev/null
  {
    printf 'Classification: %s\n' "$class"
    printf 'Managed path: %s\n' "$rel"
    file_summary Local "$local_file"
    file_summary Release "$target_file"
    printf '\nLines beginning with - are local. Lines beginning with + are the release target.\n\n'
    if command -v git >/dev/null 2>&1; then
      git --no-pager diff --no-index --color=always -- "$left" "$right" || true
    else
      diff -u -- "$left" "$right" || true
    fi
  } >"$tmp"

  view_diff_file "$tmp"
  rm -f -- "$tmp"
  enable_mouse
}
review_plan() {
  local plan_file="$1" review_mode="${2:-update}"
  local -a classes=() rels=() locals=() targets=() baselines=()
  local class rel local_file target_file baseline_file
  while IFS=$'\t' read -r class rel local_file target_file baseline_file; do
    [[ -n "$class" ]] || continue
    validate_plan_row "$class" "$rel" "$local_file" "$target_file" "$baseline_file" \
      || die "Refusing unsafe managed-file review row: ${rel:-<empty>}"
    classes+=("$class")
    rels+=("$rel")
    locals+=("$local_file")
    targets+=("$target_file")
    baselines+=("$baseline_file")
  done <"$plan_file"

  if (( ${#classes[@]} == 0 )); then
    [[ -z "${awtwall_plan_note:-}" ]] || log "$awtwall_plan_note"
    log "All managed files exactly match the generated release target."
    return 0
  fi

  if ! is_interactive; then
    warn "Non-interactive shell: printing mismatch list without the browser."
    [[ -z "${awtwall_plan_note:-}" ]] || log "$awtwall_plan_note"
    local i
    for i in "${!classes[@]}"; do
      printf '%4d  %-12s  %s\n' "$((i + 1))" "[${classes[i]}]" "${rels[i]}"
    done
    return 0
  fi

  local index=0 page_start=0 page_size=12 key="" i mouse_y mouse_index approval_choice="" note_rows=0 cols
  [[ -z "${awtwall_plan_note:-}" ]] || note_rows=1
  enable_mouse
  while true; do
    local lines
    lines="$(tput lines 2>/dev/null || printf '24')"
    [[ "$lines" =~ ^[0-9]+$ ]] || lines=24
    page_size=$((lines - 9 - note_rows))
    (( page_size < 5 )) && page_size=5
    page_start=$((index / page_size * page_size))

    printf '\033[H\033[2J' >/dev/tty
    printf 'Awtarchy managed-file differences: %d\n\n' "${#classes[@]}" >/dev/tty
    if (( note_rows )); then
      cols="$(tput cols 2>/dev/null || printf '80')"
      [[ "$cols" =~ ^[0-9]+$ ]] || cols=80
      printf '%.*s\n' "$cols" "$awtwall_plan_note" >/dev/tty
    fi
    printf 'Click/Enter or press 1-9 to view a diff. Entries are informational, not update toggles.\n' >/dev/tty
    if [[ "$review_mode" == "update" ]]; then
      if [[ -n "$approval_choice" ]]; then
        printf 'Page Up/Page Down changes pages. Approve update? y/n: %s  (Enter confirms)\n\n' "$approval_choice" >/dev/tty
      else
        printf 'Page Up/Page Down changes pages. Approve update? y/n  (Enter confirms selection)\n\n' >/dev/tty
      fi
    else
      printf 'Page Up/Page Down changes pages. q closes review.\n\n' >/dev/tty
    fi

    for (( i = 0; i < page_size && page_start + i < ${#classes[@]}; i++ )); do
      local absolute=$((page_start + i)) marker=' '
      (( absolute == index )) && marker='>'
      printf '%s %2d. %-12s %s\n' "$marker" "$((i + 1))" "[${classes[absolute]}]" "${rels[absolute]}" >/dev/tty
    done

    key="$(read_update_key || true)"
    case "$key" in
      $'\033[A')
        approval_choice=""
        if (( index > 0 )); then
          ((index--)) || true
        else
          index=$((${#classes[@]} - 1))
        fi
        ;;
      $'\033[B')
        approval_choice=""
        if (( index + 1 < ${#classes[@]} )); then
          ((index++)) || true
        else
          index=0
        fi
        ;;
      $'\033[5~') approval_choice=""; index=$((index - page_size)); (( index < 0 )) && index=0 ;;
      $'\033[6~') approval_choice=""; index=$((index + page_size)); (( index >= ${#classes[@]} )) && index=$((${#classes[@]} - 1)) ;;
      $'\n'|$'\r'|"")
        if [[ "$review_mode" == "update" && -n "$approval_choice" ]]; then
          disable_mouse
          case "$approval_choice" in
            y) return 0 ;;
            n) return 1 ;;
          esac
        fi
        show_diff "${classes[index]}" "${rels[index]}" "${locals[index]}" "${targets[index]}" "${baselines[index]}"
        ;;
      y|Y)
        if [[ "$review_mode" == "update" ]]; then
          approval_choice="y"
        fi
        ;;
      n|N)
        if [[ "$review_mode" == "update" ]]; then
          approval_choice="n"
        else
          disable_mouse
          return 0
        fi
        ;;
      $'\177'|$'\b')
        if [[ "$review_mode" == "update" ]]; then
          approval_choice=""
        fi
        ;;
      q|Q)
        if [[ "$review_mode" != "update" ]]; then
          disable_mouse
          return 0
        fi
        ;;
      [1-9])
        approval_choice=""
        i=$((10#$key - 1))
        if (( i < page_size && page_start + i < ${#classes[@]} )); then
          index=$((page_start + i))
          show_diff "${classes[index]}" "${rels[index]}" "${locals[index]}" "${targets[index]}" "${baselines[index]}"
        fi
        ;;
      $'\033[<'*M|$'\033[<'*m)
        approval_choice=""
        if [[ "$key" =~ ^$'\033'\[\<([0-9]+)\;([0-9]+)\;([0-9]+)(M|m)$ ]]; then
          mouse_y="${BASH_REMATCH[3]}"
          mouse_index=$((mouse_y - 6 - note_rows))
          if (( mouse_index >= 0 && mouse_index < page_size && page_start + mouse_index < ${#classes[@]} )); then
            index=$((page_start + mouse_index))
            show_diff "${classes[index]}" "${rels[index]}" "${locals[index]}" "${targets[index]}" "${baselines[index]}"
          fi
        fi
        ;;
    esac
  done
}

select_update_mode() {
  [[ -n "$UPDATE_MODE" ]] && return 0
  if (( ASSUME_YES == 1 )) || ! is_interactive; then
    UPDATE_MODE="preserve"
    warn "Non-interactive shell: defaulting to preserve mode."
    return 0
  fi

  local choice=""
  while true; do
    printf '\nUpdate mode:\n' >/dev/tty
    printf '  1. Update managed files and preserve supported personal settings (recommended)\n' >/dev/tty
    printf '  2. Clean-slate managed files\n' >/dev/tty
    printf '  3. Cancel\n' >/dev/tty
    printf 'Choose [1]: ' >/dev/tty
    IFS= read -r choice </dev/tty || die "Update canceled."
    case "$choice" in
      ""|1) UPDATE_MODE="preserve"; return 0 ;;
      2) UPDATE_MODE="clean"; return 0 ;;
      3) die "Update canceled." ;;
    esac
  done
}

make_persistent_backup() {
  local dest="$1"
  [[ -e "$dest" || -L "$dest" ]] || return 0
  local backup="${dest}.backup"
  [[ -e "$backup" || -L "$backup" ]] && backup="${dest}.backup.$(stamp)"
  [[ ! -e "$backup" && ! -L "$backup" ]] || { warn "Backup already exists: $backup"; return 1; }
  cp -a -- "$dest" "$backup" || { warn "Could not create backup: $backup"; return 1; }
  BACKUPS+=("$backup")
}

snapshot_for_rollback() {
  local rel="$1" dest="$2"
  local root="${TMPD}/rollback/home/${rel}"
  mkdir -p -- "$(dirname "$root")" || return 1
  # A legacy directory snapshot can already include this managed child.
  [[ ! -e "$root" && ! -L "$root" ]] || return 0
  if [[ -e "$dest" || -L "$dest" ]]; then
    cp -a -- "$dest" "$root"
  else
    : >"${root}.awtarchy-absent"
  fi
}

rollback_changes() {
  warn "Rolling back changed user files."
  local rel dest saved failed=0
  for rel in "${ROLLBACK_PATHS[@]}"; do
    dest="${HOME_DIR}/${rel}"
    saved="${TMPD}/rollback/home/${rel}"
    if [[ -e "$saved" || -L "$saved" ]]; then
      if [[ -d "$saved" && ! -L "$saved" ]] || [[ -d "$dest" && ! -L "$dest" ]]; then
        if mkdir -p -- "$(dirname "$dest")" && rm -rf -- "$dest" && cp -a -- "$saved" "$dest"; then
          continue
        fi
      elif atomic_copy "$saved" "$dest"; then
        continue
      fi
    elif [[ -f "${saved}.awtarchy-absent" ]] && rm -rf -- "$dest"; then
      continue
    fi
    warn "Could not restore $dest"
    failed=1
  done
  if (( failed )); then
    local recovery="$TMPD"
    TMPD=""  # Keep the only good snapshots out of EXIT cleanup.
    die "Rollback incomplete. Recovery files retained in $recovery/rollback/home"
  fi
}

atomic_copy() {
  local src="$1" dest="$2" tmp
  [[ -e "$src" || -L "$src" ]] || return 1
  mkdir -p -- "$(dirname "$dest")" || return 1
  tmp="$(mktemp --tmpdir="$(dirname "$dest")" '.awtarchy.tmp.XXXXXX')" || return 1
  # A failed copy can leave a partial file. Never rename it into place.
  if ! cp -aT --remove-destination --no-preserve=ownership -- "$src" "$tmp" ||
     { (( EUID == 0 )) && ! chown -h "${TARGET_USER}:${TARGET_USER}" "$tmp"; } ||
     ! mv -Tf -- "$tmp" "$dest"; then
    rm -f -- "$tmp"
    return 1
  fi
}

validate_candidate() {
  local file="$1" rel="$2"
  [[ -f "$file" ]] || return 0
  case "$rel" in
    *.sh|.bashrc|.bash_profile) bash -n "$file" ;;
    *.lua)
      command -v lua >/dev/null 2>&1 || return 0
      AWTARCHY_LUA_VALIDATE_FILE="$file" lua -e 'local path = assert(os.getenv("AWTARCHY_LUA_VALIDATE_FILE")); assert(loadfile(path))'
      ;;
    *.json)
      python3 -m json.tool "$file" >/dev/null
      ;;
    *.toml)
      python3 - "$file" <<'PY'
import sys, tomllib
with open(sys.argv[1], "rb") as f:
    tomllib.load(f)
PY
      ;;
    *.desktop)
      # Awtarchy intentionally uses shell-based Exec= launchers that work in the
      # target desktop environment but are rejected by desktop-file-validate.
      # Validate the required desktop-entry structure without making those
      # intentional shell commands fatal to an update.
      grep -Fqx '[Desktop Entry]' "$file" \
        && grep -Eq '^Type=(Application|Link|Directory)$' "$file" \
        && grep -Eq '^Name=.+$' "$file"
      ;;
  esac
}

attempt_merge() {
  local local_file="$1" baseline_file="$2" target_file="$3" rel="$4" out="$5"
  command -v git >/dev/null 2>&1 || return 1
  [[ -f "$local_file" && -f "$baseline_file" && -f "$target_file" ]] || return 1
  set +e
  git merge-file -p -- "$local_file" "$baseline_file" "$target_file" >"$out"
  local rc=$?
  set -e
  (( rc == 0 )) || return 1
  validate_candidate "$out" "$rel"
}

install_live_file() {
  local rel="$1" target_file="$2" local_file="$3" persistent_backup="${4:-0}"
  if ! validate_candidate "$target_file" "$rel"; then
    FAILED+=("$rel")
    return 1
  fi
  snapshot_for_rollback "$rel" "$local_file" || return 1
  if (( persistent_backup == 1 )); then make_persistent_backup "$local_file" || return 1; fi
  local replaced_dir=0
  if [[ -d "$local_file" && ! -L "$local_file" ]]; then
    ROLLBACK_PATHS+=("$rel")
    replaced_dir=1
    rm -rf -- "$local_file" || return 1
  fi
  if ! atomic_copy "$target_file" "$local_file"; then
    FAILED+=("$rel")
    return 1
  fi
  (( replaced_dir )) || ROLLBACK_PATHS+=("$rel")
  CHANGED+=("$rel")
}

remove_live_file() {
  local rel="$1" local_file="$2" persistent_backup="${3:-0}"
  snapshot_for_rollback "$rel" "$local_file" || return 1
  if (( persistent_backup == 1 )); then make_persistent_backup "$local_file" || return 1; fi
  ROLLBACK_PATHS+=("$rel")
  if ! rm -rf -- "$local_file"; then
    FAILED+=("$rel")
    return 1
  fi
  CHANGED+=("$rel")
  REMOVED+=("$rel")
}

apply_gpu_cursor_policy_to_preserved_hyprland() {
  local helper="$1" rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}" candidate=""

  [[ "$UPDATE_MODE" == preserve ]] || return 0
  [[ -f "$helper" && ! -L "$helper" ]] || return 0
  local item
  local preserved=0
  for item in "${PRESERVED[@]}"; do
    [[ "$item" == "$rel" ]] && preserved=1
  done
  (( preserved == 1 )) || return 0
  [[ -f "$live" && ! -L "$live" ]] || return 1

  candidate="$(mktemp --tmpdir="$TMPD" '.gpu-cursor-preserved.XXXXXX')" || return 1
  cp -- "$live" "$candidate" || return 1
  python3 "$helper" --config "$candidate" || return 1

  if ! cmp -s -- "$live" "$candidate"; then
    install_live_file "$rel" "$candidate" "$live" 1 || return 1
    log "Applied GPU cursor policy to preserved Hyprland configuration (backup and rollback available)."
  fi
}

apply_plan() {
  local plan_file="$1"
  local class rel local_file target_file baseline_file merge_tmp
  while IFS=$'\t' read -r class rel local_file target_file baseline_file; do
    [[ -n "$class" ]] || continue
    validate_plan_row "$class" "$rel" "$local_file" "$target_file" "$baseline_file" \
      || { FAILED+=("${rel:-unsafe-plan-row}"); return 1; }
    # Retired workspace mixing is no longer managed. Keep installed copies
    # even in reset mode: a preserved personal Hyprland config or helper may
    # still reference them. The new baseline excludes the retired source.
    if [[ "$rel" == ".config/hypr/scripts/workspace_mix.sh" ]] &&
       [[ "$class" == REMOVED || "$class" == ORPHANED ]]; then
      PRESERVED+=("$rel")
      continue
    fi
    # Sharing compositor-neutral helpers must never overwrite a customized
    # prior helper or its new destination in preserve mode. Exact managed
    # stock copies still update normally; unknown files are retained.
    if [[ "$UPDATE_MODE" == "preserve" ]] &&
       { [[ "$rel" == ".config/hypr/scripts/foot_theme_live.py" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/foot_theme_live.py" ]] ||
         [[ "$rel" == ".config/hypr/scripts/default_terminal.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/default_terminal.sh" ]] ||
         [[ "$rel" == ".config/hypr/scripts/play_pause.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/play_pause.sh" ]] ||
         [[ "$rel" == ".config/hypr/scripts/quickshell_theme_restore.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/quickshell_theme_restore.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/theme_engine.py" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/quickshell_application_state.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/idle_inhibitor_global.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/idle_media_guard.py" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/ai_activity_guard.py" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/obs_output_active.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/quickshell_volume.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/awtwall.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/login_sound.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/cpu_temp.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/system_temperatures.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/memory_topology.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/quickshell_battery_care.sh" ]] ||
         [[ "$rel" == ".config/awtarchy/scripts/quickshell_battery_health.sh" ]]; }; then
      case "$class" in
        USER|LEGACY|BOTH)
          PRESERVED+=("$rel")
          warn "PRESERVE customized legacy/shared helper: $rel (shared helper is now authoritative)"
          continue
          ;;
      esac
    fi
    # #396: Users extend Awtarchy's Yazi Lua, keybindings, themes and plugin
    # sources in place. A backup is not equivalent to keeping their active
    # customizations: never replace or remove a modified Yazi file in preserve
    # mode. Unmodified managed files still receive upstream updates. An older
    # release or absent baseline is not authority to overwrite personal code.
    if [[ "$UPDATE_MODE" == "preserve" && "$rel" == .config/yazi/* ]]; then
      case "$class" in
        USER|LEGACY|BOTH|ORPHANED)
          PRESERVED+=("$rel")
          warn "PRESERVE customized Yazi file: $rel (review upstream changes manually)"
          continue
          ;;
      esac
    fi
    case "$class" in
      NEW|OUTDATED)
        install_live_file "$rel" "$target_file" "$local_file" 0 || return 1
        ;;
      USER)
        if [[ "$UPDATE_MODE" == "preserve" && "$rel" == ".config/hypr/hyprland.lua" ]]; then
          PRESERVED+=("$rel")
        else
          install_live_file "$rel" "$target_file" "$local_file" 1 || return 1
        fi
        ;;
      LEGACY)
        if [[ "$UPDATE_MODE" == "preserve" && "$rel" == ".config/hypr/hyprland.lua" ]]; then
          PRESERVED+=("$rel")
          warn "Legacy Hyprland difference retained because no trusted old baseline exists: $rel"
        else
          install_live_file "$rel" "$target_file" "$local_file" 1 || return 1
        fi
        ;;
      BOTH)
        if [[ "$UPDATE_MODE" == "preserve" && "$rel" == ".config/hypr/hyprland.lua" ]]; then
          merge_tmp="${TMPD}/merge/${rel}"
          mkdir -p -- "$(dirname "$merge_tmp")"
          if attempt_merge "$local_file" "$baseline_file" "$target_file" "$rel" "$merge_tmp"; then
            install_live_file "$rel" "$merge_tmp" "$local_file" 1 || return 1
            MERGED+=("$rel")
          else
            case "$CONFLICT_POLICY" in
              use-release)
                install_live_file "$rel" "$target_file" "$local_file" 1 || return 1
                warn "Explicit conflict policy installed the release Hyprland file and kept the local file as a backup: $rel"
                ;;
              abort)
                FAILED+=("$rel")
                warn "Explicit conflict policy aborted on Hyprland merge conflict: $rel"
                return 1
                ;;
              prompt|keep-local)
                PRESERVED+=("$rel")
                warn "Hyprland merge conflict; kept the local file and skipped overlapping release changes: $rel"
                ;;
              *)
                FAILED+=("$rel")
                warn "Unsupported merge conflict policy: $CONFLICT_POLICY"
                return 1
                ;;
            esac
          fi
        else
          install_live_file "$rel" "$target_file" "$local_file" 1 || return 1
        fi
        ;;
      REMOVED)
        if [[ "$rel" == ".config/hypr/scripts/default_applications.py" ]]; then
          # A relocation is not permission to break customized callers.
          # Inspect the legacy copy only after the whole update succeeds.
          PRESERVED+=("$rel")
          continue
        fi
        remove_live_file "$rel" "$local_file" 0 || return 1
        ;;
      ORPHANED)
        if [[ "$rel" == ".config/hypr/scripts/default_applications.py" ]]; then
          # Unlike retired Awtarchy-owned UI assets, custom script copies
          # must remain user-owned and must not be auto-deleted.
          PRESERVED+=("$rel")
          continue
        fi
        if [[ "$UPDATE_MODE" == "preserve" ]]; then
          warn "A locally modified managed file was removed upstream; removing it from the live tree and keeping a backup: $rel"
        fi
        remove_live_file "$rel" "$local_file" 1 || return 1
        ;;
    esac
  done <"$plan_file"
}

cleanup_retired_shared_default_apps() {
  # This runs only after the user accepted a successful managed update.
  # It never removes a script owned by someone else, a symlink, a modified
  # copy, or a copy still mentioned by a known desktop configuration.
  local legacy="$HOME_DIR/.config/hypr/scripts/default_applications.py"
  local shared="$HOME_DIR/.config/awtarchy/scripts/default_applications.py"
  local stock="$1/config/awtarchy/scripts/default_applications.py"
  local needle='hypr/scripts/default_applications.py' root result

  [[ -e "$legacy" || -L "$legacy" ]] || return 0
  # Never remove through a linked directory, even when the final file is
  # regular and byte-identical: its actual location is user-managed.
  local ancestor
  for ancestor in \
    "$HOME_DIR/.config" "$HOME_DIR/.config/hypr" \
    "$HOME_DIR/.config/hypr/scripts" "$HOME_DIR/.config/awtarchy" \
    "$HOME_DIR/.config/awtarchy/scripts"
  do
    if [[ -L "$ancestor" ]]; then
      warn "Preserved legacy helper through a linked parent directory: $ancestor"
      return 0
    fi
  done
  if [[ ! -f "$legacy" || -L "$legacy" ||
        "$(stat -c %u -- "$legacy" 2>/dev/null)" != "$(id -u "$TARGET_USER")" ]]; then
    warn "Preserved unowned, linked or nonregular legacy default-app helper: $legacy"
    return 0
  fi
  if [[ ! -f "$shared" || -L "$shared" ||
        "$(stat -c %u -- "$shared" 2>/dev/null)" != "$(id -u "$TARGET_USER")" ]] \
      || ! cmp -s -- "$legacy" "$shared"; then
    warn "Preserved customized legacy default-app helper: $legacy"
    return 0
  fi
  # Identical user-local copies are not necessarily stock: users may have
  # customized both. Require the verified update checkout as authority.
  if [[ ! -f "$stock" || -L "$stock" ]] ||
     ! cmp -s -- "$legacy" "$stock"; then
    warn "Preserved customized or unrecognized legacy default-app helper: $legacy"
    return 0
  fi

  for root in \
    "$HOME_DIR/.config/hypr" \
    "$HOME_DIR/.config/sway" \
    "$HOME_DIR/.config/umbriel" \
    "$HOME_DIR/.config/quickshell" \
    "$HOME_DIR/.config/autostart" \
    "$HOME_DIR/.config/systemd/user" \
    "$HOME_DIR/.local/share/systemd/user" \
    "$HOME_DIR/.local/share/applications" \
    "$HOME_DIR/.local/bin" \
    "$HOME_DIR/.bashrc" "$HOME_DIR/.bash_profile"
  do
    [[ -e "$root" || -L "$root" ]] || continue
    if [[ -L "$root" ]]; then
      warn "Could not inspect linked configuration root; keeping legacy helper: $root"
      return 0
    fi
    result=0
    grep -rIFq -- "$needle" "$root" 2>/dev/null || result=$?
    case "$result" in
      0) warn "A desktop configuration still references the old default-app helper; keeping compatibility copy."; return 0 ;;
      1) ;;
      *) warn "Cannot check all old helper references under $root; keeping compatibility copy."; return 0 ;;
    esac
  done

  if run_target rm -f -- "$legacy"; then
    log "Removed byte-identical, unreferenced legacy default-app script (shared script retained)."
  else
    warn "Unable to remove exact duplicate helper; the shared script is in place."
  fi
}

fix_managed_perms() {
  local target_home="$1" rel dest mode
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    dest="${HOME_DIR}/${rel}"
    [[ -e "$dest" || -L "$dest" ]] || continue
    if [[ ! -L "$target_home/$rel" ]]; then
      mode="$(stat -c '%a' "$target_home/$rel" 2>/dev/null || true)"
      [[ -n "$mode" ]] && chmod "$mode" "$dest" 2>/dev/null || true
    fi
    if [[ "${EUID}" -eq 0 ]]; then
      chown -h "${TARGET_USER}:${TARGET_USER}" "$dest" 2>/dev/null || true
      chown "${TARGET_USER}:${TARGET_USER}" "$(dirname "$dest")" 2>/dev/null || true
    fi
  done < <(find "$target_home" \( -type f -o -type l \) -printf '%P\n' | LC_ALL=C sort)
}

validate_live() {
  local rel file
  for rel in "${CHANGED[@]}"; do
    file="${HOME_DIR}/${rel}"
    [[ -e "$file" || -L "$file" ]] || continue
    validate_candidate "$file" "$rel" || return 1
  done

  # A freshly upgraded compositor is not running until the user logs in again.
  # Reloading or validating its new Lua config inside an older live compositor
  # can produce false errors or destabilize the session.
  if hyprland_session_needs_restart; then
    warn "Hyprland was upgraded or differs from the running session; deferring compositor config validation until a fresh login."
    return 0
  fi

  if command -v hyprctl >/dev/null 2>&1 && [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
    local errors
    errors="$(hyprctl configerrors 2>&1 || true)"
    if [[ -n "${errors//[[:space:]]/}" ]] && ! grep -Eqi 'no (config )?errors' <<<"$errors"; then
      warn "Hyprland reported configuration errors:"
      printf '%s\n' "$errors" >&2
      return 1
    fi
  fi
}

reconcile_baseline_leftovers() {
  # Issue #105: an interrupted commit_baseline swap can leave baseline.new
  # and/or baseline.old beside a missing baseline. Recover deterministically
  # before any consumer reads the baseline state, instead of silently
  # degrading to a re-bootstrap.
  local baseline="${STATE_DIR}/baseline"
  local new_baseline="${STATE_DIR}/baseline.new"
  local old_baseline="${STATE_DIR}/baseline.old"

  if [[ -d "$baseline" ]]; then
    # The live baseline is authoritative; leftovers are stale fragments.
    rm -rf -- "$new_baseline" "$old_baseline"
    return 0
  fi

  # metadata is written last by commit_baseline, so its presence proves the
  # candidate was built completely before the swap was interrupted. Promote
  # it; otherwise discard the partial candidate and restore the previous
  # baseline kept aside by the interrupted swap.
  if [[ -f "$new_baseline/metadata" ]]; then
    mv -- "$new_baseline" "$baseline" || return 1
    rm -rf -- "$old_baseline"
  else
    rm -rf -- "$new_baseline"
    if [[ -d "$old_baseline" ]]; then
      mv -- "$old_baseline" "$baseline" || return 1
    fi
  fi
  return 0
}

commit_baseline() {
  local target_home="$1" tag="$2" active_theme="$3" new_baseline="${STATE_DIR}/baseline.new"
  rm -rf -- "$new_baseline"
  mkdir -p -- "$new_baseline/home"
  cp -a --no-preserve=ownership -- "$target_home/." "$new_baseline/home/"
  find "$target_home" \( -type f -o -type l \) -printf '%P\n' | LC_ALL=C sort >"$new_baseline/manifest.paths"
  {
    printf 'tag=%s\n' "$tag"
    printf 'theme=%s\n' "$active_theme"
    printf 'generated_at=%s\n' "$(ts)"
  } >"$new_baseline/metadata"
  # Issue #105: never destroy the previous baseline before the replacement is
  # in place. The old baseline is kept aside as baseline.old until the new one
  # is renamed into position; an interrupted swap is recovered by
  # reconcile_baseline_leftovers on the next run instead of losing both.
  local old_baseline="${STATE_DIR}/baseline.old"
  rm -rf -- "$old_baseline"
  if [[ -d "${STATE_DIR}/baseline" ]]; then
    mv -- "${STATE_DIR}/baseline" "$old_baseline"
  fi
  if ! mv -- "$new_baseline" "${STATE_DIR}/baseline"; then
    if [[ -d "$old_baseline" ]]; then
      mv -- "$old_baseline" "${STATE_DIR}/baseline" || true
    fi
    return 1
  fi
  rm -rf -- "$old_baseline"
  BASELINE_HOME="${STATE_DIR}/baseline/home"
  MANIFEST_FILE="${STATE_DIR}/baseline/manifest.paths"
}

refresh_cursor_assets() {
  [[ "${AWTARCHY_TEST_SKIP_CURSOR_REFRESH:-0}" == "1" ]] && return 0

  # Refresh only the packaged Bibata assets, mirroring the fresh-install
  # dual-copy loop. The system default icon alias and the user's Flatpak
  # GTK_CURSOR_THEME override are release baselines established by the
  # installer; overwriting them here would destroy explicit cursor
  # preferences, custom/native cursor ownership, personalized aliases, and
  # Flatpak overrides on existing installations. The saved-variant selection
  # is applied through the compositor theme adapter reapply path instead.
  local cursor_theme icon_root="${AWTARCHY_CURSOR_ICON_ROOT:-/usr/share/icons}"
  for cursor_theme in Bibata-Modern-Classic Bibata-Modern-Ice; do
    mkdir -p -- "${HOME_DIR}/.local/share/icons/${cursor_theme}"
    if [[ -d "${icon_root}/${cursor_theme}" ]]; then
      cp -a --no-preserve=ownership "${icon_root}/${cursor_theme}/." \
        "${HOME_DIR}/.local/share/icons/${cursor_theme}/" 2>/dev/null || true
      [[ "${EUID}" -eq 0 ]] && chown -R "${TARGET_USER}:${TARGET_USER}" \
        "${HOME_DIR}/.local/share/icons/${cursor_theme}" 2>/dev/null || true
    fi
  done
}

write_version_stamp() {
  local tag="$1" revision="$2" dest="${HOME_DIR}/.local/state/awtarchy/config-version" tmp
  [[ "$revision" =~ ^[0-9a-f]{40}$ ]] || return 1
  [[ ! -L "$dest" && ( ! -e "$dest" || ( -f "$dest" && -O "$dest" ) ) ]] || return 1
  tmp="$(mktemp "${dest}.tmp.XXXXXX")" || return 1
  if ! printf 'tag=%s\nrevision=%s\nupdated_at=%s\n' "$tag" "$revision" "$(ts)" >"$tmp"; then
    rm -f -- "$tmp"
    return 1
  fi
  if (( EUID == 0 )) && ! chown "${TARGET_USER}:${TARGET_USER}" "$tmp"; then
    rm -f -- "$tmp"
    return 1
  fi
  if ! mv -Tf -- "$tmp" "$dest"; then
    rm -f -- "$tmp"
    return 1
  fi
}

stable_release_before_git_test() {
  local value="" file=""
  value="$(state_value stable_release "$GIT_TESTING_FILE" 2>/dev/null || true)"
  if [[ -n $value ]]; then
    printf '%s\n' "$value"
    return 0
  fi

  for file in \
    "${STATE_DIR}/config-version" \
    "${STATE_DIR}/baseline/metadata"
  do
    value="$(state_value tag "$file" 2>/dev/null || true)"
    [[ -n $value ]] || continue
    case "$value" in
      unknown|unreleased) continue ;;
    esac
    if [[ $value =~ ^.+@[0-9a-fA-F]{40}$ ]]; then
      continue
    fi
    printf '%s\n' "$value"
    return 0
  done
  printf '%s\n' unknown
}

write_git_testing_state() {
  local branch="$1" revision="$2" stable_release="$3" dir="" tmp=""
  dir="$(dirname "$GIT_TESTING_FILE")"
  mkdir -p -- "$dir"
  tmp="$(mktemp --tmpdir="$dir" '.git-testing.tmp.XXXXXX')"
  {
    printf 'branch=%s\n' "$branch"
    printf 'revision=%s\n' "$revision"
    printf 'stable_release=%s\n' "$stable_release"
    printf 'tested_at=%s\n' "$(ts)"
  } >"$tmp"
  chmod 0644 "$tmp"
  if [[ "${EUID}" -eq 0 ]]; then
    chown "${TARGET_USER}:${TARGET_USER}" "$tmp" 2>/dev/null || true
  fi
  mv -Tf -- "$tmp" "$GIT_TESTING_FILE"
}

clear_git_testing_state() {
  rm -f -- "$GIT_TESTING_FILE"
}

write_audit() {
  local tag="$1" theme="$2"
  {
    printf 'Awtarchy update completed\n'
    printf 'target_user=%s\n' "$TARGET_USER"
    printf 'release=%s\n' "$tag"
    printf 'mode=%s\n' "$UPDATE_MODE"
    printf 'theme=%s\n' "$theme"
    printf 'changed=%s\n' "${#CHANGED[@]}"
    printf 'preserved=%s\n' "${#PRESERVED[@]}"
    printf 'merged=%s\n' "${#MERGED[@]}"
    printf 'removed=%s\n' "${#REMOVED[@]}"
    printf 'backups=%s\n' "${#BACKUPS[@]}"
    printf '\nChanged files:\n'; printf '  %s\n' "${CHANGED[@]:-}"
    printf '\nPreserved files:\n'; printf '  %s\n' "${PRESERVED[@]:-}"
    printf '\nMerged files:\n'; printf '  %s\n' "${MERGED[@]:-}"
    printf '\nRemoved files:\n'; printf '  %s\n' "${REMOVED[@]:-}"
    printf '\nFailed files:\n'; printf '  %s\n' "${FAILED[@]:-}"
    printf '\nBackups:\n'; printf '  %s\n' "${BACKUPS[@]:-}"
  } >>"$AUDIT_LOG"
}


QUICKSHELL_UPDATE_LEGACY_SNAPSHOT=""

QUICKSHELL_HYPRLAND_USER_PATCH=""

quickshell_hyprland_has_legacy_refs() {
  local file="$1"
  [[ -r "$file" ]] || return 1
  grep -Eq \
    'waybar\.sh start|waybar_ready_sound\.sh|fuzzel_toggle\.sh|wlogout_toggle\.sh|mako_dismiss\.sh|cliphist-(fuzzel|wofi)\.sh|waybar_(toggle|flip|rotate)\.sh|hypr_quicksettings\.sh --ui' \
    "$file"
}

stage_quickshell_hyprland_user_patch() {
  local target_home="$1" rel=".config/hypr/hyprland.lua"
  local live="${HOME_DIR}/${rel}" baseline="${BASELINE_HOME}/${rel}"
  local target="${target_home}/${rel}" patch="${TMPD}/quickshell-hyprland-user.patch" rc=0

  quickshell_hyprland_has_legacy_refs "$live" || return 0
  quickshell_hyprland_has_legacy_refs "$baseline" || return 0
  [[ -f "$target" ]] || return 0
  command -v git >/dev/null 2>&1 \
    || die "git is required to record personal Hyprland modifications during migration."

  set +e
  git --no-pager diff --no-index --no-prefix -- "$baseline" "$live" >"$patch" 2>/dev/null
  rc=$?
  set -e
  (( rc <= 1 )) || die "Could not record personal Hyprland modifications before migration."

  if [[ -s "$patch" ]]; then
    QUICKSHELL_HYPRLAND_USER_PATCH="$patch"
    log "Recorded personal Hyprland modifications against the previous Awtarchy baseline."
  else
    rm -f -- "$patch"
  fi
}

persist_quickshell_hyprland_user_patch() {
  [[ -n "$QUICKSHELL_HYPRLAND_USER_PATCH" && -s "$QUICKSHELL_HYPRLAND_USER_PATCH" ]] || return 0
  local dir="${STATE_DIR}/migrations"
  local dest="${dir}/quickshell-hyprland-user.patch"
  mkdir -p -- "$dir"
  install -m 0600 "$QUICKSHELL_HYPRLAND_USER_PATCH" "$dest"
  if [[ "${EUID}" -eq 0 ]]; then
    chown "${TARGET_USER}:${TARGET_USER}" "$dest" 2>/dev/null || true
  fi
  log "Saved the pre-migration Hyprland user delta: ${dest}"
}

run_quickshell_update_pacman() {
  if [[ "${EUID}" -eq 0 ]]; then
    pacman "$@"
    return
  fi

  command -v sudo >/dev/null 2>&1 \
    || die "sudo is required to install the Quickshell migration packages"
  sudo -v || die "sudo authentication failed; no managed configs were changed"
  sudo pacman "$@"
}

record_quickshell_update_packages() {
  local managed_file="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
  local tmp pkg
  local -a packages=("$@")
  (( ${#packages[@]} )) || return 0

  tmp="$(mktemp)"
  [[ -r "$managed_file" ]] && cat "$managed_file" >"$tmp" || : >"$tmp"
  for pkg in "${packages[@]}"; do
    printf '%s\n' "$pkg" >>"$tmp"
  done
  LC_ALL=C sort -u -o "$tmp" "$tmp"

  if [[ "${EUID}" -eq 0 ]]; then
    install -d -m 0755 "$(dirname "$managed_file")"
    install -m 0644 "$tmp" "$managed_file"
  else
    sudo install -d -m 0755 "$(dirname "$managed_file")"
    sudo install -m 0644 "$tmp" "$managed_file"
  fi
  rm -f -- "$tmp"
}

repair_v342_mouse_submap_target() {
  local target_home="$1" tag="$2"
  local file="${target_home}/.config/hypr/hyprland.lua"

  [[ "$tag" == "v3.4.2" ]] || return 0
  [[ -f "$file" && ! -L "$file" ]] \
    || die "v3.4.2 post-release Hyprland target is unavailable."

  python3 - "$file" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

old = '''hl.define_submap("mouse", function()
    -- Submap references in "mouse" (Toggle off)  [empty file on exit]
    local mouse_off = _submap_off_cmd("mouse")

    -- Resize (MOUSE-left/right / hold)
    for _, bind in ipairs(resize_keys) do
        hl.bind(bind[1], hl.dsp.window.resize({ x = bind[2], y = bind[3], relative = true }), { repeating = true })
    end

    hl.bind("mouse:272", hl.dsp.window.drag(), { mouse = true })
    hl.bind("mouse:273", hl.dsp.window.resize(), { mouse = true })
    hl.bind("mouse:274", hl.dsp.window.float({ action = "toggle" }), {})
    hl.bind("Escape", hl.dsp.exec_cmd(mouse_off), {})
    hl.bind("Return", hl.dsp.exec_cmd(mouse_off), {})

    -- Submap binds in "mouse"  (Toggle off/on)
    hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_off), {})
    hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_on), {})
    hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_on), {})
end)'''

new = '''hl.define_submap("mouse", function()
    -- Submap references in "mouse" (Toggle off)  [empty file on exit]
    local mouse_off = _submap_off_cmd("mouse")

    -- Pointer-only window controls. Keep normal keyboard input available to
    -- focused applications while mouse mode is active.
    hl.bind("mouse:272", hl.dsp.window.drag(), { mouse = true })
    hl.bind("mouse:273", hl.dsp.window.resize(), { mouse = true })
    hl.bind("mouse:274", hl.dsp.window.float({ action = "toggle" }), {})

    -- Submap binds in "mouse"  (Toggle off/on)
    hl.bind("SUPER + ALT + M", hl.dsp.exec_cmd(mouse_off), {})
    hl.bind("SUPER + ALT + N", hl.dsp.exec_cmd(noalt_on), {})
    hl.bind("SUPER + ALT + V", hl.dsp.exec_cmd(vm_on), {})
end)'''

if new in text:
    raise SystemExit(0)
if text.count(old) != 1:
    raise SystemExit("v3.4.2 mouse-submap repair anchor mismatch")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY
  log "Applied v3.4.2 mouse-submap post-release repair to generated target."
}

repair_v342_workspace_focus_target() {
  local target_home="$1" tag="$2"
  local bar_file="${target_home}/.config/quickshell/awtarchy/Bar.qml"
  local shell_file="${target_home}/.config/quickshell/awtarchy/shell.qml"

  [[ "$tag" == "v3.4.2" ]] || return 0
  [[ -f "$bar_file" && ! -L "$bar_file" ]] \
    || die "v3.4.2 post-release Bar target is unavailable."
  [[ -f "$shell_file" && ! -L "$shell_file" ]] \
    || die "v3.4.2 post-release shell target is unavailable."

  python3 - "$bar_file" "$shell_file" <<'PY_WORKSPACE_FOCUS'
from pathlib import Path
import sys

bar_path = Path(sys.argv[1])
shell_path = Path(sys.argv[2])

bar_text = bar_path.read_text(encoding="utf-8")
old = 'normalBackground: modelData.urgent ? Theme.urgent : (modelData.active ? Theme.subtleActive : "transparent")'
new = 'normalBackground: modelData.urgent ? Theme.urgent : (modelData.focused ? Theme.subtleActive : "transparent")'
old_count = bar_text.count(old)
new_count = bar_text.count(new)

if old_count == 0 and new_count == 2:
    pass
elif old_count == 2:
    bar_path.write_text(bar_text.replace(old, new), encoding="utf-8")
else:
    raise SystemExit(f"v3.4.2 workspace-focus Bar repair anchor mismatch: old={old_count}, new={new_count}")

shell_text = shell_path.read_text(encoding="utf-8")
move_block = '''            if (event.name === "moveworkspace" || event.name === "moveworkspacev2") {
                Hyprland.refreshMonitors();
                return;
            }

'''
config_anchor = '''            if (event.name === "configreloaded") {
                runtimeRules.exec([root.runtimeRulesScript]);
                NumlockSessionTweak.enforce();
                return;
            }
'''
if move_block not in shell_text:
    if shell_text.count(config_anchor) != 1:
        raise SystemExit("v3.4.2 workspace-focus shell repair anchor mismatch")
    shell_path.write_text(shell_text.replace(config_anchor, move_block + config_anchor, 1), encoding="utf-8")
PY_WORKSPACE_FOCUS
  log "Applied v3.4.2 workspace-focus post-release repair to generated target."
}
repair_v343_transient_task_icons_target() {
  local target_home="$1" tag="$2"
  local bar_file="${target_home}/.config/quickshell/awtarchy/Bar.qml"

  [[ "$tag" == "v3.4.3" ]] || return 0
  [[ -f "$bar_file" && ! -L "$bar_file" ]] \
    || die "v3.4.3 post-release Bar target is unavailable."

  python3 - "$bar_file" <<'PY_TRANSIENT_TASK_ICONS'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
guard = '''        const taskTitle = String(toplevel.title || "").trim();
        if (taskTitle.length === 0)
            return false;
'''
if guard in text:
    raise SystemExit(0)

anchor = '''        if (!toplevel || !toplevel.monitor || toplevel.monitor.name !== monitorName)
            return false;
        if (isAwtarchyFlyout(toplevel))
            return false;
'''
replacement = '''        if (!toplevel || !toplevel.monitor || toplevel.monitor.name !== monitorName)
            return false;
        const taskTitle = String(toplevel.title || "").trim();
        if (taskTitle.length === 0)
            return false;
        if (isAwtarchyFlyout(toplevel))
            return false;
'''
if text.count(anchor) != 1:
    raise SystemExit("v3.4.3 transient-task repair anchor mismatch")
path.write_text(text.replace(anchor, replacement, 1), encoding="utf-8")
PY_TRANSIENT_TASK_ICONS
  log "Applied v3.4.3 transient-task-icon post-release repair to generated target."
}

repair_v347_idle_inhibitor_feedback_target() {
  local target_home="$1" tag="$2"
  local state_file="${target_home}/.config/quickshell/awtarchy/SystemState.qml"

  [[ "$tag" == "v3.4.7" ]] || return 0
  [[ -f "$state_file" && ! -L "$state_file" ]] \
    || die "v3.4.7 post-release SystemState target is unavailable."

  python3 - "$state_file" <<'PY_V347_IDLE_INHIBITOR'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")

def block(*lines):
    return "\n".join(lines) + "\n"

replacements = [
    (
        block(
            "    property bool idleInhibited: false",
            "    property bool idleBroken: false",
            "    property var coreUsage: ({})",
        ),
        block(
            "    property bool idleInhibited: false",
            "    property bool idleBroken: false",
            "    property bool idleReconcilePending: false",
            "    property var coreUsage: ({})",
        ),
    ),
    (
        block(
            "    Process {",
            "        id: idleStatusProcess",
            "        command: [\"sh\", \"-c\", \"if [ -x '\" + root.idleScript + \"' ]; then '\" + root.idleScript + \"'; fi\"]",
            "        stdout: StdioCollector {",
            "            onStreamFinished: {",
            "                try {",
            "                    const status = JSON.parse(text.trim());",
            "                    const classes = status.class || [];",
            "                    root.idleInhibited = classes.indexOf(\"activated\") >= 0;",
            "                    root.idleBroken = classes.indexOf(\"error\") >= 0;",
            "                } catch (error) {",
            "                    root.idleInhibited = false;",
            "                    root.idleBroken = false;",
            "                }",
            "            }",
            "        }",
            "    }",
        ),
        block(
            "    Process {",
            "        id: idleStatusProcess",
            "        command: [\"sh\", \"-c\", \"if [ -x '\" + root.idleScript + \"' ]; then '\" + root.idleScript + \"'; fi\"]",
            "        stdout: StdioCollector {",
            "            onStreamFinished: {",
            "                if (idleReconcilePending)",
            "                    return;",
            "                try {",
            "                    const status = JSON.parse(text.trim());",
            "                    const classes = status.class || [];",
            "                    root.idleInhibited = classes.indexOf(\"activated\") >= 0;",
            "                    root.idleBroken = classes.indexOf(\"error\") >= 0;",
            "                } catch (error) {",
            "                    root.idleInhibited = false;",
            "                    root.idleBroken = false;",
            "                }",
            "            }",
            "        }",
            "        onExited: {",
            "            if (root.idleReconcilePending && !idleToggleProcess.running)",
            "                root.refreshIdleAfterToggle();",
            "        }",
            "    }",
            "",
            "    Process {",
            "        id: idleToggleProcess",
            "        onExited: root.refreshIdleAfterToggle()",
            "    }",
        ),
    ),
    (
        block(
            "            if (!metricsProcess.running)",
            "                metricsProcess.running = true;",
            "            if (!idleStatusProcess.running)",
            "                idleStatusProcess.running = true;",
        ),
        block(
            "            if (!metricsProcess.running)",
            "                metricsProcess.running = true;",
            "            if (!idleStatusProcess.running && !idleToggleProcess.running && !root.idleReconcilePending)",
            "                idleStatusProcess.running = true;",
        ),
    ),
    (
        block(
            "    function toggleIdle() {",
            "        Quickshell.execDetached([idleScript, \"toggle\"]);",
            "        refreshIdleTimer.restart();",
            "    }",
            "",
            "    Timer {",
            "        id: refreshIdleTimer",
            "        interval: 350",
            "        repeat: false",
            "        onTriggered: {",
            "            if (!idleStatusProcess.running)",
            "                idleStatusProcess.running = true;",
            "        }",
            "    }",
        ),
        block(
            "    function refreshIdleAfterToggle() {",
            "        if (!root.idleReconcilePending || idleToggleProcess.running || idleStatusProcess.running)",
            "            return;",
            "        root.idleReconcilePending = false;",
            "        idleStatusProcess.running = true;",
            "    }",
            "",
            "    function toggleIdle() {",
            "        if (idleToggleProcess.running)",
            "            return;",
            "        root.idleInhibited = !root.idleInhibited;",
            "        root.idleReconcilePending = true;",
            "        idleToggleProcess.exec([idleScript, \"toggle\"]);",
            "    }",
        ),
    ),
]

for index, (old, new) in enumerate(replacements, start=1):
    if text.count(old) != 1:
        raise SystemExit(f"v3.4.7 idle inhibitor target repair anchor mismatch: block {index}")
    text = text.replace(old, new, 1)

path.write_text(text, encoding="utf-8")
PY_V347_IDLE_INHIBITOR
  log "Applied v3.4.7 idle-inhibitor post-release repair to generated target."
}

repair_v350_aur_helper_policy_target() {
  local target_home="$1" tag="$2"
  local bashrc_file="${target_home}/.bashrc"

  [[ "$tag" == "v3.5.0" ]] || return 0
  [[ -f "$bashrc_file" && ! -L "$bashrc_file" ]] \
    || die "v3.5.0 post-release bashrc target is unavailable."

  python3 - "$bashrc_file" <<'PY_V350_AUR_HELPER'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")


def replace_once(old: str, new: str, label: str) -> None:
    global text
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"v3.5.0 AUR helper target repair anchor mismatch: {label} count={count}")
    text = text.replace(old, new, 1)


def replace_line_once(old: str, new: str, label: str) -> None:
    global text
    lines = text.splitlines(keepends=True)
    matches = []
    for index, line in enumerate(lines):
        body = line[:-1] if line.endswith("\n") else line
        if body == old:
            matches.append(index)
    if len(matches) != 1:
        raise SystemExit(f"v3.5.0 AUR helper target repair line mismatch: {label} count={len(matches)}")
    index = matches[0]
    newline = "\n" if lines[index].endswith("\n") else ""
    lines[index] = new + newline
    text = "".join(lines)


replace_once(
    "# Upstream aur-scanner owns AUR scanning and installation. Keep yay/paru useful\n"
    "# for read-only inspection while preventing accidental package transactions.\n"
    "_awtarchy_aur_helper_is_read_only() {\n",
    "# Upstream aur-scanner owns AUR scanning and installation. Keep yay/paru useful\n"
    "# for read-only inspection and explicit package removal while blocking installs,\n"
    "# upgrades, cleanup operations, and other unsupported package transactions.\n"
    "_awtarchy_aur_helper_is_allowed() {\n",
    "policy header",
)
replace_line_once(
    "    -Ss|-Si|-Sl|-Sg)",
    "    -Ss|-Si|-Sl|-Sg|-Sp|-R*|--remove|--remove=*)",
    "first-argument allowlist",
)
replace_line_once(
    "      -Ss|-Si|-Sl|-Sg)",
    "      -Ss|-Si|-Sl|-Sg|-Sp|-R*|--remove|--remove=*)",
    "per-argument allowlist",
)
replace_line_once(
    "      -S*|-R*|-U*|-D*|-F*|-G*|-Y*|\\",
    "      -S*|-U*|-D*|-F*|-G*|-Y*|\\",
    "short-option mutation block",
)
replace_line_once(
    "      --sync|--sync=*|--remove|--remove=*|--upgrade|--upgrade=*|\\",
    "      --sync|--sync=*|--upgrade|--upgrade=*|\\",
    "long-option mutation block",
)
replace_once(
    'if _awtarchy_aur_helper_is_read_only "$@"; then',
    'if _awtarchy_aur_helper_is_allowed "$@"; then',
    "helper predicate call",
)
replace_once(
    'printf \'Awtarchy blocks package-changing %s transactions.\\n\' "$helper" >&2',
    'printf \'Awtarchy blocks this %s transaction.\\n\' "$helper" >&2',
    "blocked-transaction message",
)

path.write_text(text, encoding="utf-8")
PY_V350_AUR_HELPER
  log "Applied v3.5.0 AUR helper post-release repair to generated target."
}

repair_v353_update_notifier_target() {
  local target_home="$1" tag="$2"
  local notifier_file="${target_home}/.config/hypr/scripts/quickshell_update_notifications.sh"

  [[ "$tag" == "v3.5.3" ]] || return 0
  [[ -f "$notifier_file" && ! -L "$notifier_file" ]] \
    || die "v3.5.3 post-release update notifier target is unavailable."

  python3 - "$notifier_file" <<'PY_V353_UPDATE_NOTIFIER'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
old = '        "$DEFAULT_TERMINAL" \\\n'
new = '        /usr/bin/setsid -f --wait "$DEFAULT_TERMINAL" \\\n'
count = text.count(old)
if count != 2:
    raise SystemExit(f"expected 2 legacy notifier terminal launches, found {count}")
text = text.replace(old, new)
path.write_text(text, encoding="utf-8")
PY_V353_UPDATE_NOTIFIER
  log "Applied v3.5.3 update-notifier post-release repair to generated target."
}

repair_v354_sony_battery_disable_repo() {
  local repo_dir="$1" tag="$2"
  local helper="${repo_dir}/local/libexec/awtarchy/power-profile-helper"

  [[ "$tag" == "v3.5.4" ]] || return 0
  [[ -f "$helper" && ! -L "$helper" ]]     || die "v3.5.4 post-release battery helper source is unavailable."

  python3 - "$helper" <<'PY_V354_SONY_BATTERY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
old = """    huawei)
      /usr/bin/grep -Eq 'charge_control_thresholds[^=]*=[[:space:]]*[0-9]+[[:space:]]+100([^0-9]|$)' <<<"$report"
      ;;
    *)
"""
new = """    huawei)
      /usr/bin/grep -Eq 'charge_control_thresholds[^=]*=[[:space:]]*[0-9]+[[:space:]]+100([^0-9]|$)' <<<"$report"
      ;;
    sony)
      /usr/bin/grep -Eq 'battery_care_limiter[^=]*=[[:space:]]*0([^0-9]|$)' <<<"$report"
      ;;
    *)
"""
if new in text:
    raise SystemExit(0)
if text.count(old) != 1:
    raise SystemExit("v3.5.4 Sony battery helper repair could not find the expected release source")
path.write_text(text.replace(old, new, 1), encoding="utf-8")
PY_V354_SONY_BATTERY
  /usr/bin/bash -n "$helper"     || die "v3.5.4 post-release Sony battery helper failed Bash syntax validation."
  log "Applied v3.5.4 Sony battery-disable post-release repair to release helper source."
}


repair_v355_clipboard_thumbnail_repo() {
  local repo_dir="$1" tag="$2"
  local backend="${repo_dir}/config/hypr/scripts/quickshell_clipboard.sh"
  local history="${repo_dir}/local/share/awtarchy/quickshell-managed-history.sha256"
  local expected_hash="ab73a9056ecd3cd692112cf218464c9abe1de5792b0fdaad1f6401b063a0d967"
  local actual_hash=""

  [[ "$tag" == "v3.5.5" ]] || return 0
  [[ -f "$backend" && ! -L "$backend" ]] \
    || die "v3.5.5 clipboard source is unavailable for the stable repair."
  [[ -f "$history" && ! -L "$history" ]] \
    || die "v3.5.5 managed-history source is unavailable for the stable repair."

  actual_hash="$(sha256sum "$backend" | awk '{print $1}')"
  if [[ "$actual_hash" != "$expected_hash" ]]; then
    python3 - "$backend" "$history" <<'PY_V355_CLIPBOARD'
from pathlib import Path
import sys

backend = Path(sys.argv[1])
history = Path(sys.argv[2])
text = backend.read_text(encoding="utf-8")
old_timeout = 'DECODE_TIMEOUT="${DECODE_TIMEOUT:-0.70s}"\nLIST_PRODUCER_PID=""'
new_timeout = 'DECODE_TIMEOUT="${DECODE_TIMEOUT:-0.70s}"\nTHUMB_TIMEOUT="${THUMB_TIMEOUT:-2s}"\nLIST_PRODUCER_PID=""'
old_magick = '        && magick "$tmp" -thumbnail "${THUMB_SIZE}x${THUMB_SIZE}>" "png:$png" >/dev/null 2>&1; then'
new_magick = (
    '        && timeout --kill-after=1s "$THUMB_TIMEOUT" magick \\\n'
    '            -limit memory 256MiB -limit map 256MiB -limit disk 512MiB \\\n'
    '            "${tmp}[0]" -thumbnail "${THUMB_SIZE}x${THUMB_SIZE}>" "png:$png" >/dev/null 2>&1; then'
)
if text.count(old_timeout) != 1 or text.count(old_magick) != 1:
    raise SystemExit("v3.5.5 clipboard repair could not find the expected release source")
backend.write_text(text.replace(old_timeout, new_timeout, 1).replace(old_magick, new_magick, 1), encoding="utf-8")

lines = [
    "8891de8271fa22f3932e7f9ee355c47f0807ab27f1151c77abf54bf10603fd02\t.config/hypr/scripts/quickshell_clipboard.sh",
    "ab73a9056ecd3cd692112cf218464c9abe1de5792b0fdaad1f6401b063a0d967\t.config/hypr/scripts/quickshell_clipboard.sh",
]
htext = history.read_text(encoding="utf-8")
if htext and not htext.endswith("\n"):
    htext += "\n"
existing = set(htext.splitlines())
for line in lines:
    if line not in existing:
        htext += line + "\n"
history.write_text(htext, encoding="utf-8")
PY_V355_CLIPBOARD
  fi

  actual_hash="$(sha256sum "$backend" | awk '{print $1}')"
  [[ "$actual_hash" == "$expected_hash" ]] \
    || die "v3.5.5 clipboard repair produced unexpected source hash ${actual_hash}."
  /usr/bin/bash -n "$backend" \
    || die "v3.5.5 clipboard repair failed Bash syntax validation."
  log "Applied v3.5.5 clipboard thumbnail resource hardening to release source."
}


repair_v380_yazi_drag_target() {
  local target_home="$1" tag="$2"
  local yazi_dir="${target_home}/.config/yazi"
  local init_file="${yazi_dir}/init.lua"
  local keymap_file="${yazi_dir}/keymap.toml"
  local plugin_dir="${yazi_dir}/plugins/drag.yazi"

  [[ "$tag" == "v3.8.0" ]] || return 0
  [[ -f "$init_file" && ! -L "$init_file" ]] \
    || die "v3.8.0 Yazi init target is unavailable for the outbound-drag repair."
  [[ -f "$keymap_file" && ! -L "$keymap_file" ]] \
    || die "v3.8.0 Yazi keymap target is unavailable for the outbound-drag repair."

  python3 - "$init_file" "$keymap_file" <<'PY_V380_YAZI_DRAG'
from pathlib import Path
import sys

init_path = Path(sys.argv[1])
keymap_path = Path(sys.argv[2])
init_text = init_path.read_text(encoding="utf-8")
keymap_text = keymap_path.read_text(encoding="utf-8")

key_anchor = '''  { on = ["<S-Enter>"], run = 'lua "AwtarchyYaziOpen(true)"', desc = "Open selected files interactively" },
'''
key_drag = '''  { on = ["d", "g"], run = "plugin drag", desc = "Drag selected file(s) out" },
'''
if key_drag not in keymap_text:
    if keymap_text.count(key_anchor) != 1:
        raise SystemExit("v3.8.0 Yazi drag keymap anchor mismatch")
    keymap_text = keymap_text.replace(key_anchor, key_anchor + key_drag, 1)

file_old = '''    { label = "Rename", shortcut = "r", action = "rename" },
    { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
file_new = '''    { label = "Rename", shortcut = "r", action = "rename" },
    { label = "Drag out...", shortcut = "d g", action = "drag_out" },
    { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
if file_new not in init_text:
    if init_text.count(file_old) != 1:
        raise SystemExit("v3.8.0 Yazi file-action drag anchor mismatch")
    init_text = init_text.replace(file_old, file_new, 1)

multi_old = '''            {
                label = "Rename " .. tostring(self._selection_count) .. " items...",
                shortcut = "r",
                action = "bulk_rename",
            },
            { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
multi_new = '''            {
                label = "Rename " .. tostring(self._selection_count) .. " items...",
                shortcut = "r",
                action = "bulk_rename",
            },
            { label = "Drag out...", shortcut = "d g", action = "drag_out" },
            { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
if multi_new not in init_text:
    if init_text.count(multi_old) != 1:
        raise SystemExit("v3.8.0 Yazi multi-selection drag anchor mismatch")
    init_text = init_text.replace(multi_old, multi_new, 1)

dir_old = '''            { label = "Rename", shortcut = "r", action = "rename" },
            { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
dir_new = '''            { label = "Rename", shortcut = "r", action = "rename" },
            { label = "Drag out...", shortcut = "d g", action = "drag_out" },
            { label = "Copy", shortcut = "Ctrl+C / y", action = "copy" },
'''
if dir_new not in init_text:
    if init_text.count(dir_old) != 1:
        raise SystemExit("v3.8.0 Yazi directory drag anchor mismatch")
    init_text = init_text.replace(dir_old, dir_new, 1)

run_old = '''    elseif action == "bookmark_current" then
        AwtarchyYaziBookmarkTarget(tostring(cx.active.current.cwd), true)
    elseif action == "copy" then
'''
run_new = '''    elseif action == "bookmark_current" then
        AwtarchyYaziBookmarkTarget(tostring(cx.active.current.cwd), true)
    elseif action == "drag_out" then
        ya.emit("plugin", { "drag" })
    elseif action == "copy" then
'''
if run_new not in init_text:
    if init_text.count(run_old) != 1:
        raise SystemExit("v3.8.0 Yazi drag action-dispatch anchor mismatch")
    init_text = init_text.replace(run_old, run_new, 1)

required = (
    '{ label = "Drag out...", shortcut = "d g", action = "drag_out" }',
    'ya.emit("plugin", { "drag" })',
)
for marker in required:
    if marker not in init_text:
        raise SystemExit(f"v3.8.0 Yazi drag repair missing marker: {marker}")
if key_drag not in keymap_text:
    raise SystemExit("v3.8.0 Yazi drag repair did not add d g")

init_path.write_text(init_text, encoding="utf-8")
keymap_path.write_text(keymap_text, encoding="utf-8")
PY_V380_YAZI_DRAG

  mkdir -p -- "$plugin_dir"
  cat >"${plugin_dir}/main.lua" <<'EOF_V380_DRAG_MAIN'
---@param s string
local function fail(s, ...)
    ya.notify({
        title = "ripdrag",
        content = string.format(s, ...),
        timeout = 4,
        level = "error",
    })
end

---@return string[]
local selected_files = ya.sync(function()
    local tab, paths = cx.active, {}

    for _, file in pairs(tab.selected) do
        paths[#paths + 1] = tostring(file.url)
    end

    if #paths == 0 and tab.current.hovered then
        paths[1] = tostring(tab.current.hovered.url)
    end

    return paths
end)

return {
    entry = function()
        local files = selected_files()
        if #files == 0 then
            return
        end

        local child, err = Command("ripdrag")
            :arg({
                "--all-compact",
                "--and-exit",
                "--no-click",
                "--basename",
            })
            :arg(files)
            :spawn()

        if not child then
            fail("Unable to start ripdrag: %s", err or "unknown error")
            return
        end

        local output
        output, err = child:wait_with_output()
        if not output then
            fail("Unable to read ripdrag result: %s", err or "unknown error")
        elseif not output.status.success and output.status.code ~= 131 then
            fail("ripdrag exited with code %s", output.status.code)
        end
    end,
}
EOF_V380_DRAG_MAIN

  cat >"${plugin_dir}/README.md" <<'EOF_V380_DRAG_README'
# Awtarchy Yazi outbound drag

This managed plugin is adapted from [Joao-Queiroga/drag.yazi](https://github.com/Joao-Queiroga/drag.yazi).

Awtarchy uses it only for explicit outbound drag from Yazi:

- `d g`
- right-click an item or selected set -> **Drag out...**

The plugin launches `ripdrag` as a compact drag surface and exits after the first successful drop. Internal Yazi drag-to-folder remains handled by Awtarchy's existing Yazi Lua workflow.

Runtime dependency: stable `ripdrag` from the Arch User Repository.
EOF_V380_DRAG_README

  cat >"${plugin_dir}/LICENSE" <<'EOF_V380_DRAG_LICENSE'
MIT License

Copyright (c) 2024 Ciarán O'Brien

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
EOF_V380_DRAG_LICENSE

  log "Applied v3.8.0 Yazi outbound-drag post-release repair to generated target."
}

target_requires_yazi_application() {
  local target_home="$1"
  local init_file="${target_home}/.config/yazi/init.lua"

  [[ -f "$init_file" && ! -L "$init_file" ]] || return 1
  grep -Fq 'require("bookmarks"):setup()' "$init_file"
}

ensure_qalc_for_target() {
  local target_home="$1" target_lua="${1}/.config/hypr/hyprland.lua"
  [[ -f "$target_lua" && ! -L "$target_lua" ]] || return 0
  grep -Fq 'local calculator = "foot --app-id awtarchy-qalc' "$target_lua" || return 0
  command -v qalc >/dev/null 2>&1 && return 0
  install_managed_pacman_packages "Qalc calculator" libqalculate || return 1
  command -v qalc >/dev/null 2>&1 || {
    warn "Qalc is unavailable; install libqalculate before this configuration update."
    return 1
  }
}

ensure_yazi_application_for_target() {
  local target_home="$1" pacman_bin="/usr/bin/pacman"

  target_requires_yazi_application "$target_home" || return 0

  if [[ -n ${AWTARCHY_TEST_PACMAN_BIN:-}
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]];
  then
    pacman_bin="$AWTARCHY_TEST_PACMAN_BIN"
  fi
  [[ -x "$pacman_bin" ]] \
    || die "Yazi is required by the target managed configuration, but pacman is unavailable."

  "$pacman_bin" -Qq yazi >/dev/null 2>&1 && return 0

  log "Installing required Yazi application before managed configuration..."
  update_pacman_install_with_404_recovery root "$pacman_bin" yazi \
    || die "Could not install required Yazi application: yazi"
  record_managed_packages yazi
  "$pacman_bin" -Qq yazi >/dev/null 2>&1 \
    || die "Yazi installation completed without a detectable yazi package."
}

# #65: swayidle is shared by the managed Sway trial and Umbriel idle
# policies. A Sway removal with optional dependencies, an interrupted
# transaction, or a manual package change can leave a managed profile
# without its idle manager. Repair it for managed installations only,
# through the same approved package path as the other runtime repairs.
swayidle_repair_pacman_bin() {
  if [[ -n ${AWTARCHY_TEST_PACMAN_BIN:-}
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]];
  then
    printf '%s\n' "$AWTARCHY_TEST_PACMAN_BIN"
  else
    printf '%s\n' '/usr/bin/pacman'
  fi
}

# Verify the real executable, not just pacman registration: an interrupted
# transaction can leave the package database listing swayidle while
# /usr/bin/swayidle is gone (#65 review).
swayidle_dependency_present() {
  "$1" -Qq swayidle >/dev/null 2>&1 || return 1
  # The executable-override hook is honored only inside the isolated test
  # fixture (stub pacman + /tmp target home + archive), exactly like
  # swayidle_repair_pacman_bin; a stray environment variable must never
  # redirect the production check (#65 review).
  if [[ -n ${AWTARCHY_TEST_SWAYIDLE_BIN:-}
    && -n ${AWTARCHY_TEST_PACMAN_BIN:-}
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]]; then
    [[ -x ${AWTARCHY_TEST_SWAYIDLE_BIN} ]]
    return
  fi
  [[ -x /usr/bin/swayidle ]]
}

swayidle_managed_profile_installed() {
  local pacman_bin="$1" managed_state_home="$2"

  if "$pacman_bin" -Qq sway >/dev/null 2>&1 &&
     [[ -f "${managed_state_home}/.local/state/awtarchy/sway-managed-baseline.json" &&
        ! -L "${managed_state_home}/.local/state/awtarchy/sway-managed-baseline.json" ]]; then
    return 0
  fi
  if { "$pacman_bin" -Qq umbriel >/dev/null 2>&1 ||
       "$pacman_bin" -Qq umbriel-git >/dev/null 2>&1; } &&
     { [[ -f "${managed_state_home}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
          ! -L "${managed_state_home}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
        [[ -f "${managed_state_home}/.local/state/awtarchy/umbriel-trial-baseline.json" &&
          ! -L "${managed_state_home}/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; }; then
    return 0
  fi
  return 1
}

# True when a managed profile would need the swayidle repair. Used to gate
# the pre-approval recovery prompt without performing any transaction.
swayidle_repair_is_needed() {
  local pacman_bin managed_state_home="${HOME_DIR:-}"

  pacman_bin="$(swayidle_repair_pacman_bin)"
  [[ -n $managed_state_home && -x "$pacman_bin" ]] || return 1
  swayidle_dependency_present "$pacman_bin" && return 1
  swayidle_managed_profile_installed "$pacman_bin" "$managed_state_home"
}

ensure_swayidle_for_managed_profiles() {
  local pacman_bin managed_state_home="${HOME_DIR:-}"

  pacman_bin="$(swayidle_repair_pacman_bin)"
  [[ -n $managed_state_home ]] || return 0
  [[ -x "$pacman_bin" ]] \
    || die "A managed compositor profile needs swayidle, but pacman is unavailable."
  swayidle_dependency_present "$pacman_bin" && return 0
  swayidle_managed_profile_installed "$pacman_bin" "$managed_state_home" || return 0

  if "$pacman_bin" -Qq swayidle >/dev/null 2>&1; then
    # The package is registered but its executable is gone; --needed would
    # skip it, so force a plain reinstall through the same bounded 404
    # recovery as the fresh-install path (#65 review).
    log "swayidle package is registered but its executable is missing; reinstalling swayidle."
    update_pacman_install_with_404_recovery root "$pacman_bin" --force-reinstall swayidle ||
      die "Could not reinstall swayidle; no managed configurations changed."
  else
    log "Repairing shared idle dependency for a managed compositor profile: swayidle"
    update_pacman_install_with_404_recovery root "$pacman_bin" swayidle ||
      die "Could not install swayidle; no managed configurations changed."
  fi
  swayidle_dependency_present "$pacman_bin" ||
    die "swayidle repair could not be verified; run 'sudo pacman -S swayidle', confirm /usr/bin/swayidle exists, then retry the update."
  record_managed_packages swayidle
}

target_requires_yazi_fd() {
  local target_home="$1"
  local init_file="${target_home}/.config/yazi/init.lua"

  [[ -f "$init_file" && ! -L "$init_file" ]] || return 1
  grep -Fq 'ya.emit("search", { via = "fd" })' "$init_file"
}

# A stale pacman sync database can point to archives already removed from
# rolling-repository mirrors. Recover only after a confirmed HTTP 404; a full
# -Syyu prevents the partial-upgrade hazard of refreshing sync databases alone.
# "quickshell" retains its existing sudo/test wrapper; "root" takes a pacman
# executable (also used by the isolated updater tests).
update_pacman_install_with_404_recovery() {
  local mode="$1" output_file
  local -a pacman_command=() install_flags=(-S --needed --noconfirm)
  case "$mode" in
    root)
      [[ $# -ge 3 ]] || return 2
      pacman_command=(run_update_root "$2")
      shift 2
      ;;
    quickshell)
      [[ $# -ge 2 ]] || return 2
      pacman_command=(run_quickshell_update_pacman)
      shift
      ;;
    *)
      return 2
      ;;
  esac

  # An optional --force-reinstall drops --needed so pacman reinstalls a
  # package it still registers (#65: swayidle whose executable was removed).
  # Every other caller keeps the --needed behavior unchanged.
  if [[ ${1:-} == --force-reinstall ]]; then
    install_flags=(-S --noconfirm)
    shift
  fi
  [[ $# -ge 1 ]] || return 2

  output_file="$(mktemp)" || return 1
  if "${pacman_command[@]}" "${install_flags[@]}" "$@" 2>&1 | tee "$output_file"; then
    rm -f -- "$output_file"
    return 0
  fi

  if ! grep -Fq 'The requested URL returned error: 404' "$output_file"; then
    rm -f -- "$output_file"
    return 1
  fi
  rm -f -- "$output_file"

  if (( AWTARCHY_PACMAN_404_RECOVERY_ATTEMPTED )); then
    warn "Package download returned HTTP 404 after recovery was already attempted; not repeating the system upgrade."
    return 1
  fi
  AWTARCHY_PACMAN_404_RECOVERY_ATTEMPTED=1

  warn "Package mirror returned HTTP 404. Refreshing pacman databases and performing a full system upgrade to repair stale package references."
  warn "A reboot may be necessary if the kernel or graphics drivers are upgraded."
  if ! "${pacman_command[@]}" -Syyu --noconfirm; then
    warn "Automatic pacman recovery failed; required packages and managed configuration updates were not completed."
    return 1
  fi

  log "Retrying required package installation after pacman recovery..."
  "${pacman_command[@]}" "${install_flags[@]}" "$@"
}

ensure_yazi_fd_dependency_for_target() {
  local target_home="$1" pacman_bin="/usr/bin/pacman"

  target_requires_yazi_fd "$target_home" || return 0

  if [[ -n ${AWTARCHY_TEST_PACMAN_BIN:-}
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]];
  then
    pacman_bin="$AWTARCHY_TEST_PACMAN_BIN"
  fi
  [[ -x "$pacman_bin" ]] \
    || die "fd is required by the target Yazi configuration, but pacman is unavailable."

  "$pacman_bin" -Qq fd >/dev/null 2>&1 && return 0

  log "Installing required Yazi filename-search dependency: fd"
  update_pacman_install_with_404_recovery root "$pacman_bin" fd \
    || die "Could not install required Yazi filename-search dependency: fd"
  record_managed_packages fd
  "$pacman_bin" -Qq fd >/dev/null 2>&1 \
    || die "fd installation completed without a detectable fd package."
}

target_requires_yazi_7zip() {
  local target_home="$1"
  local init_file="${target_home}/.config/yazi/init.lua"

  [[ -f "$init_file" && ! -L "$init_file" ]] || return 1
  grep -Fq 'local function AwtarchyYaziRun7z' "$init_file" \
    && grep -Fq 'function AwtarchyYaziCompressSelection()' "$init_file"
}

ensure_yazi_7zip_dependency_for_target() {
  local target_home="$1" pacman_bin="/usr/bin/pacman"

  target_requires_yazi_7zip "$target_home" || return 0

  if [[ -n ${AWTARCHY_TEST_PACMAN_BIN:-}
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/*
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]];
  then
    pacman_bin="$AWTARCHY_TEST_PACMAN_BIN"
  fi
  [[ -x "$pacman_bin" ]] \
    || die "7zip is required by the target Yazi archive configuration, but pacman is unavailable."

  "$pacman_bin" -Qq 7zip >/dev/null 2>&1 && return 0

  log "Installing required Yazi archive dependency: 7zip"
  update_pacman_install_with_404_recovery root "$pacman_bin" 7zip \
    || die "Could not install required Yazi archive dependency: 7zip"
  record_managed_packages 7zip
  "$pacman_bin" -Qq 7zip >/dev/null 2>&1 \
    || die "7zip installation completed without a detectable 7zip package."
}

# The selected release, not the currently installed launcher, owns this
# compatibility requirement. Return 1 for historical targets without a gate,
# 2 for a malformed explicit contract.
awtwall_target_requirement() {
  local launcher="$1/config/awtarchy/scripts/awtwall.sh" contract
  [[ -f "$launcher" && ! -L "$launcher" ]] || return 1
  if contract="$(grep '^# AWTARCHY_AWTWALL_MIN_VERSION' "$launcher")"; then
    [[ "$contract" =~ ^#\ AWTARCHY_AWTWALL_MIN_VERSION=([0-9]+\.[0-9]+\.[0-9]+)$ ]] || return 2
    printf '%s\t1\n' "${BASH_REMATCH[1]}"
  elif grep -Fxq 'export WALLPICKER_ICONS="${WALLPICKER_ICONS:-nerd}"' "$launcher"; then
    # Historical releases predate the explicit compatibility contract.
    printf '3.0.1\t0\n'
  else
    return 1
  fi
}

awtwall_update_plan_note() {
  local requirement installed minimum status=0 comparison
  requirement="$(awtwall_target_requirement "$1")" || status=$?
  case "$status" in
    0) ;;
    1) return 0 ;;
    *) printf 'Invalid Awtwall compatibility requirement; update cannot proceed.\n'; return 0 ;;
  esac
  IFS=$'\t' read -r minimum _ <<<"$requirement"
  if installed="$(pacman -Q awtwall 2>/dev/null)" && [[ "$installed" =~ ^awtwall[[:space:]]+([^[:space:]]+)$ ]]; then
    installed="${BASH_REMATCH[1]}"
    comparison="$(vercmp "$installed" "$minimum")" || comparison=""
    if [[ "$comparison" == -1 ]]; then
      printf 'Required upgrade: Awtwall %s -> >= %s (aur-scanner).\n' "$installed" "$minimum"
    else
      printf 'Awtwall requirement: at least %s (installed: %s).\n' "$minimum" "$installed"
    fi
  elif pacman -Qq awtwall-git >/dev/null 2>&1; then
    printf 'Custom Awtwall retained; API compatibility unverified.\n'
  fi
}

# Enforce the target release's Awtwall API contract before activating managed
# configuration. Keep Awtwall optional; do not replace custom providers.
ensure_awtwall_version_for_target() {
  local repo_dir="$1" inventory installed comparison requirement response
  local minimum directory_api status=0
  requirement="$(awtwall_target_requirement "$repo_dir")" || status=$?
  case "$status" in
    0) ;;
    1) return 0 ;;
    *) die "Invalid Awtwall compatibility contract in selected release; no managed configs changed." ;;
  esac
  IFS=$'\t' read -r minimum directory_api <<<"$requirement"

  inventory="$(pacman -Qq)" ||
    die "Cannot read installed package names before Awtwall upgrade; no managed configs changed."
  if ! grep -Fxq awtwall <<<"$inventory"; then
    if grep -Fxq awtwall-git <<<"$inventory"; then
      log "Custom Awtwall provider (awtwall-git) retained; Theme Manager API compatibility is not verified."
    fi
    return 0
  fi
  installed="$(pacman -Q awtwall)" ||
    die "Cannot read installed Awtwall version; no managed configs changed."
  [[ "$installed" =~ ^awtwall[[:space:]]+([^[:space:]]+)$ ]] ||
    die "Unexpected Awtwall package identity or version; no managed configs changed."
  installed="${BASH_REMATCH[1]}"
  comparison="$(vercmp "$installed" "$minimum")" ||
    die "Cannot compare Awtwall versions; no managed configs changed."
  case "$comparison" in
    0|1) ;;
    -1)
      log "Awtwall $installed is installed; this update requires at least $minimum."
      if [[ -e "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" || -L "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" ]] &&
         [[ ${vaur_awtwall_checked:-0} != 1 ]]; then
        local -a vaur_flags=()
        if (( ${ASSUME_YES:-0} )); then vaur_flags+=(--noninteractive); fi
        run_target /usr/bin/python3 -I -B "$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py" gate "${vaur_flags[@]}" awtwall ||
          die "Required Awtwall update deferred by VAUR advisory; no managed configs changed."
      fi
      log "Updating Awtwall through aur-scanner before managed configuration..."
      run_target /usr/bin/sudo -v ||
        die "sudo authentication failed before Awtwall upgrade; no managed configs changed."
      start_update_aur_sudo_keepalive
      if ! ensure_update_aur_scanner ||
         ! run_target /usr/bin/aur-scan install awtwall --noconfirm; then
        stop_update_aur_sudo_keepalive
        die "Awtwall upgrade failed; retry when the required package is available. No managed configs changed."
      fi
      stop_update_aur_sudo_keepalive

      inventory="$(pacman -Qq)" ||
        die "Cannot verify installed package names after Awtwall upgrade."
      grep -Fxq awtwall <<<"$inventory" ||
        die "Awtwall package missing after upgrade; no managed configs changed."
      installed="$(pacman -Q awtwall)" ||
        die "Cannot verify installed Awtwall version after upgrade; no managed configs changed."
      [[ "$installed" =~ ^awtwall[[:space:]]+([^[:space:]]+)$ ]] ||
        die "Unexpected Awtwall package identity after upgrade; no managed configs changed."
      installed="${BASH_REMATCH[1]}"
      comparison="$(vercmp "$installed" "$minimum")" ||
        die "Cannot compare upgraded Awtwall version; no managed configs changed."
      [[ "$comparison" == 0 || "$comparison" == 1 ]] ||
        die "Awtwall remains below $minimum; no managed configs changed."
      log "Verified installed Awtwall: $installed"
      ;;
    *) die "Unexpected Awtwall version comparison; no managed configs changed." ;;
  esac

  # A package version is necessary but not sufficient. Check the actual
  # packaged executable, as the desktop user, using the read-only API.
  if (( directory_api )); then
    response="$(run_target /usr/bin/timeout 15 /usr/bin/awtwall --wallpaper-directory)" ||
      die "Awtwall's wallpaper API is unavailable; retry after repairing Awtwall. No managed configs changed."
    if ! python3 -c '
import json, sys
data = json.load(sys.stdin)
path = data.get("path")
if not (type(data.get("schema")) is int and data["schema"] == 1
        and data.get("source") == "awtwall-config"
        and isinstance(path, str) and path.startswith("/")
        and not any(c in path for c in "\x00\n\r\t")):
    raise SystemExit(1)
' <<<"$response" >/dev/null 2>&1; then
      die "Awtwall returned an unsupported wallpaper API response; no managed configs changed."
    fi
    log "Verified Awtwall wallpaper API ($installed)."
  fi
}

target_requires_yazi_ripdrag() {
  local target_home="$1"
  local plugin="${target_home}/.config/yazi/plugins/drag.yazi/main.lua"
  local keymap="${target_home}/.config/yazi/keymap.toml"

  [[ -f "$plugin" && ! -L "$plugin" && -f "$keymap" && ! -L "$keymap" ]] || return 1
  grep -Fq 'Command("ripdrag")' "$plugin" \
    && grep -Fq 'run = "plugin drag"' "$keymap"
}

ensure_yazi_ripdrag_dependency_for_target() {
  local target_home="$1"

  target_requires_yazi_ripdrag "$target_home" || return 0
  aur_selected_package_installed ripdrag && return 0

  command -v sudo >/dev/null 2>&1 \
    || die "ripdrag is required by the target Yazi configuration, but sudo is unavailable."

  if [[ -e "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" || -L "${HOME_DIR:-$HOME}/.local/state/awtarchy/vaur-advisory.enabled" ]] &&
     [[ ${vaur_ripdrag_checked:-0} != 1 ]]; then
    local -a vaur_flags=()
    if (( ${ASSUME_YES:-0} )); then vaur_flags+=(--noninteractive); fi
    run_target /usr/bin/python3 -I -B "$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py" gate "${vaur_flags[@]}" ripdrag ||
      die "Required ripdrag installation deferred by VAUR advisory; no managed configs changed."
  fi
  log "Installing required Yazi outbound-drag dependency: ripdrag"
  run_target /usr/bin/sudo -v \
    || die "sudo authentication failed while preparing the required ripdrag dependency."
  start_update_aur_sudo_keepalive

  update_pacman_install_with_404_recovery root /usr/bin/pacman base-devel git gnupg rust gtk4 \
    || die "Could not install the Arch build/runtime prerequisites required by ripdrag."

  ensure_update_aur_scanner \
    || die "ripdrag requires a working aur-scan installation before managed Yazi files can be updated."

  if ! run_target /usr/bin/aur-scan install ripdrag --noconfirm; then
    stop_update_aur_sudo_keepalive
    die "Required AUR dependency failed to install: ripdrag"
  fi
  stop_update_aur_sudo_keepalive
  aur_selected_package_installed ripdrag \
    || die "ripdrag installation completed without a detectable ripdrag package."
}

repair_v373_yazi_default_editor_target() {
  local target_home="$1" tag="$2"
  local yazi_dir="${target_home}/.config/yazi"
  local yazi_config="${yazi_dir}/yazi.toml"

  [[ "$tag" == "v3.7.3" ]] || return 0
  [[ -d "$yazi_dir" && ! -L "$yazi_dir" ]] \
    || die "v3.7.3 Yazi config directory is unavailable for the stable repair."
  [[ ! -e "$yazi_config" && ! -L "$yazi_config" ]] \
    || die "v3.7.3 stable repair found an unexpected yazi.toml in the immutable release target."

  cat >"$yazi_config" <<'EOF_V373_YAZI_EDITOR'
# github.com/dillacorn/awtarchy/tree/main/config/yazi
# ~/.config/yazi/yazi.toml

[opener]
edit = [
  { run = "/usr/bin/xdg-open %s", for = "unix", desc = "Open with default editor" },
]
EOF_V373_YAZI_EDITOR

  log "Applied v3.7.3 Yazi default-editor post-release repair to generated target."
}

prepare_quickshell_update_target() {
  local target_home="$1" rel

  # Retired shell paths must never enter the generated target or saved baseline,
  # including when migrating from an older or manually repackaged archive.
  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    rm -rf -- "${target_home:?}/${rel}"
  done < <(quickshell_update_legacy_paths)
}

normalize_quickshell_update_plan() {
  local repo_dir="$1" plan_file="$2" manifest result
  local managed_count legacy_count

  manifest="${AWTARCHY_QUICKSHELL_MANAGED_HISTORY:-${repo_dir}/local/share/awtarchy/quickshell-managed-history.sha256}"
  [[ -r "$manifest" ]] \
    || die "Quickshell managed-file history is missing: ${manifest}"

  result="$(python3 - "$plan_file" "$manifest" <<'PY_UPDATE_PLAN'
from pathlib import Path
import hashlib
import re
import sys

plan_path, manifest_path = map(Path, sys.argv[1:])

known = {}
for raw in manifest_path.read_text(encoding="utf-8").splitlines():
    if not raw or raw.startswith("#"):
        continue
    try:
        digest, rel = raw.split("\t", 1)
    except ValueError:
        raise SystemExit(f"invalid managed-history row: {raw!r}")
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise SystemExit(f"invalid managed-history checksum: {digest!r}")
    known.setdefault(rel, set()).add(digest)

rows = []
managed_count = 0
legacy_count = 0
for raw in plan_path.read_text(encoding="utf-8").splitlines():
    if not raw:
        continue
    fields = raw.split("\t")
    if len(fields) != 5:
        raise SystemExit(f"invalid update-plan row: {raw!r}")
    cls, rel, local_file, target_file, baseline_file = fields
    local_path = Path(local_file)

    if cls in {"USER", "LEGACY", "BOTH"} and rel in known:
        if local_path.is_file() and not local_path.is_symlink():
            digest = hashlib.sha256(local_path.read_bytes()).hexdigest()
            if digest in known[rel]:
                cls = "OUTDATED"
                managed_count += 1

    rows.append((cls, rel, local_file, target_file, baseline_file))

plan_path.write_text(
    "".join("\t".join(row) + "\n" for row in rows),
    encoding="utf-8",
)
print(managed_count, legacy_count)
PY_UPDATE_PLAN
)" || die "Could not normalize the Quickshell managed-file update plan"

  IFS=' ' read -r managed_count legacy_count <<<"$result"
  if (( managed_count > 0 )); then
    log "Recognized ${managed_count} previously shipped Awtarchy file(s) as managed updates."
  fi
  if (( legacy_count > 0 )); then
    log "Marked ${legacy_count} retired shell file(s) for removal without backups."
  fi
}

# Existing root-owned directories are trust boundaries, not paths to repair
# with chmod/chown. Check every parent before creating or replacing a file.
trusted_update_system_directory() {
  local directory="$1" create_mode="${2:-0755}" parent metadata mode
  [[ $directory == /* ]] || return 1
  if [[ $directory != / ]]; then
    parent="${directory%/*}"
    trusted_update_system_directory "${parent:-/}" || return 1
  fi
  sudo /usr/bin/test ! -L "$directory" || return 1
  if ! sudo /usr/bin/test -e "$directory"; then
    sudo /usr/bin/install -d -m "$create_mode" -o root -g root -- "$directory" || return 1
  fi
  sudo /usr/bin/test -d "$directory" && sudo /usr/bin/test ! -L "$directory" || return 1
  metadata="$(sudo /usr/bin/stat -c '%u:%g:%a' -- "$directory")" || return 1
  mode="${metadata##*:}"
  [[ $metadata =~ ^0:0:[0-7]{3,4}$ ]] && (( (8#$mode & 8#022) == 0 ))
}

update_system_file_matches() {
  local destination="$1" expected="$2" mode="$3" actual metadata
  sudo /usr/bin/test -f "$destination" && sudo /usr/bin/test ! -L "$destination" || return 1
  metadata="$(sudo /usr/bin/stat -c '%u:%g:%a' -- "$destination")" || return 1
  [[ $metadata == "0:0:$mode" ]] || return 1
  actual="$(sudo /usr/bin/sha256sum -- "$destination")" || return 1
  [[ ${actual%% *} == "$expected" ]]
}

# Read candidate bytes as the desktop user. Root stages only into its own
# directory/file; the checked bytes cannot be swapped before atomic activation.
activate_update_system_file() {
  local source="$1" destination="$2" kind="$3" mode="$4"
  local directory="${destination%/*}" temporary expected actual metadata
  [[ -f $source && ! -L $source ]] || return 1
  trusted_update_system_directory "$directory" || return 1
  expected="$(/usr/bin/sha256sum -- "$source")" || return 1
  expected="${expected%% *}"
  update_system_file_matches "$destination" "$expected" "$mode" && return 0
  if sudo /usr/bin/test -e "$destination" || sudo /usr/bin/test -L "$destination"; then
    sudo /usr/bin/test -f "$destination" && sudo /usr/bin/test ! -L "$destination" || return 1
    metadata="$(sudo /usr/bin/stat -c '%u:%g:%a' -- "$destination")" || return 1
    [[ $metadata =~ ^0:0:([0-7]{3,4})$ ]] && (( (8#${BASH_REMATCH[1]} & 8#022) == 0 )) || return 1
  fi
  temporary="$(sudo /usr/bin/mktemp "${directory}/.${destination##*/}.XXXXXX")" || return 1
  if ! /usr/bin/cat -- "$source" | sudo /usr/bin/tee "$temporary" >/dev/null ||
     ! update_system_file_matches "$temporary" "$expected" 600; then
    sudo /usr/bin/rm -f -- "$temporary"
    return 1
  fi
  case "$kind" in
    bash)
      actual="$(sudo /usr/bin/head -n1 -- "$temporary")" || actual=""
      [[ $actual == '#!/usr/bin/bash -p' ]] &&
        sudo /usr/bin/bash -p -n "$temporary" || {
          sudo /usr/bin/rm -f -- "$temporary"; return 1;
        }
      ;;
    python)
      actual="$(sudo /usr/bin/head -n1 -- "$temporary")" || actual=""
      [[ $actual == '#!/usr/bin/python3 -I' ]] &&
        sudo /usr/bin/python3 -I -B -c 'import pathlib,sys; compile(pathlib.Path(sys.argv[1]).read_bytes(), sys.argv[1], "exec")' "$temporary" || {
          sudo /usr/bin/rm -f -- "$temporary"; return 1;
        }
      ;;
    sudoers)
      sudo /usr/bin/visudo -cf "$temporary" >/dev/null || {
        sudo /usr/bin/rm -f -- "$temporary"; return 1;
      }
      ;;
    *) sudo /usr/bin/rm -f -- "$temporary"; return 1 ;;
  esac
  if ! sudo /usr/bin/chmod "$mode" -- "$temporary" ||
     ! update_system_file_matches "$temporary" "$expected" "$mode" ||
     ! sudo /usr/bin/mv -Tf -- "$temporary" "$destination"; then
    sudo /usr/bin/rm -f -- "$temporary"
    return 1
  fi
  update_system_file_matches "$destination" "$expected" "$mode"
}

repair_scxctl_update_helper() {
  local repo_dir="$1"
  local source="${repo_dir}/local/libexec/awtarchy/scxctl-helper"
  local destination="/usr/local/libexec/awtarchy/scxctl-helper"
  [[ -f $source && ! -L $source ]] || die "Release is missing the trusted sched-ext helper."
  # Explicit historical rollback must not reinstall a less-isolated helper.
  if [[ $(/usr/bin/head -n1 -- "$source") == '#!/usr/bin/bash' ]]; then
    warn "Retaining the installed sched-ext helper for the historical release."
    return 0
  fi
  activate_update_system_file "$source" "$destination" bash 755 ||
    die "Trusted sched-ext helper activation failed."
}

repair_update_privileged_helpers() {
  local repo_dir="$1" directory=/usr/local/libexec/awtarchy
  local source="$repo_dir/config/hypr/scripts/usb_refresh_fixer.sh"
  local wireguard="$repo_dir/local/libexec/awtarchy/wireguard-helper"
  local shim=/usr/local/bin/awtarchy shim_source="$TMPD/system-command-shim"
  local policy="$TMPD/usb-refresh-sudoers" policy_dir=/etc/sudoers.d legacy
  local command="$directory/usb-refresh-fixer" username
  # Older targets lack the isolated helper contract. Do not downgrade the
  # system integration when the user explicitly selects a historical release.
  if [[ ! -f $source || -L $source || $(/usr/bin/head -n1 -- "$source") != '#!/usr/bin/bash -p' ||
        ! -f $wireguard || -L $wireguard || $(/usr/bin/head -n1 -- "$wireguard") != '#!/usr/bin/python3 -I' ]]; then
    if [[ -f $repo_dir/awtarchy-install.sh ]] &&
       /usr/bin/grep -Fq 'install_trusted_helper()' "$repo_dir/awtarchy-install.sh"; then
      die "Release privileged helper sources are missing or unsafe."
    fi
    warn "Retaining installed privileged helpers for the historical release."
    return 0
  fi
  username="$(/usr/bin/id -un)" || die "Could not identify the desktop user."
  [[ $username =~ ^[a-z_][a-z0-9_-]*[$]?$ && $username != root ]] ||
    die "Unsafe username for USB refresh policy."
  legacy="$policy_dir/usb_refresh_fixer-$username"
  trusted_update_system_directory "$policy_dir" 0750 ||
    die "USB refresh policy directory is not trusted."
  # Refuse unexpected objects at the legacy managed policy path.
  if sudo /usr/bin/test -e "$legacy" || sudo /usr/bin/test -L "$legacy"; then
    sudo /usr/bin/test -f "$legacy" && sudo /usr/bin/test ! -L "$legacy" &&
      [[ $(sudo /usr/bin/stat -c '%u:%g:%a' -- "$legacy") == 0:0:440 ]] ||
      die "Unsafe legacy USB sudoers policy; inspect it before updating."
  fi
  activate_update_system_file "$source" "$command" bash 755 ||
    die "Trusted USB refresh helper activation failed."
  activate_update_system_file "$wireguard" "$directory/wireguard-helper" python 755 ||
    die "Trusted WireGuard helper activation failed."
  printf '%s\n' "$username ALL=(root) NOPASSWD: $command refresh *, $command refresh-audio *, $command refresh-audio-default *, $command audio-default *, $command refresh-all" >"$policy"
  activate_update_system_file "$policy" "$policy_dir/awtarchy-usb-refresh-$username" sudoers 440 ||
    die "USB refresh policy activation failed."
  sudo /usr/bin/rm -f -- "$legacy" || die "Could not retire the legacy USB policy."
  # Update only the recognized overlay shim. Never replace a package-owned
  # or otherwise unrelated command, and do not create a shim if absent.
  if [[ -f $shim && ! -L $shim && $(/usr/bin/stat -c '%u:%g:%a' -- "$shim") == 0:0:755 ]] &&
     /usr/bin/grep -Fxq '# Awtarchy user-local command shim' "$shim"; then
    /usr/bin/awk '/^  cat >"\$temporary" <<.EOF_SHIM.$/{body=1;next} /^EOF_SHIM$/{if(body) complete=1;body=0} body{print} END{if(!complete) exit 1}' \
      "$repo_dir/awtarchy-install.sh" >"$shim_source" ||
      die "Could not extract the verified command shim."
    activate_update_system_file "$shim_source" "$shim" bash 755 ||
      die "Trusted command shim activation failed."
  fi
}

# Check Hyprland without changing the host's pacman sync databases.
# checkupdates uses an isolated sync database; pacman -Qu is a stale-cache fallback.
# Record an already-approved stable config update for one later login.
stage_hyprland_resume_update() {
  local target_tag="$1" marker="${STATE_DIR}/hyprland-update-resume-pending" tmp="" provider=github
  [[ ${AWTARCHY_REQUIRE_GITEA:-0} != 1 ]] || provider=gitea
  [[ -z ${TESTING_COMMIT:-} ]] || {
    warn "Git-testing updates require manual continuation after logging back in."
    return 0
  }
  [[ $target_tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    warn "Cannot schedule automatic continuation for an unrecognized release tag."
    return 0
  }
  [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} && ! -L $marker ]] || return 0
  local hypr_file="${HOME_DIR}/.config/hypr/hyprland.lua"
  if [[ ! -f $hypr_file || -L $hypr_file ]] ||
     ! grep -Fq 'hyprland-update-resume-pending' "$hypr_file" ||
     ! grep -Fq 'resume-update' "$hypr_file"; then
    warn "This installed Hyprland config lacks Awtarchy's next-login resume hook."
    warn "No automatic continuation scheduled; run 'awtarchy update' manually after logging back in."
    return 0
  fi
  tmp="$(mktemp "${STATE_DIR}/.hyprland-resume.XXXXXXXX")" || {
    warn "Could not create the pending Hyprland update marker."
    return 0
  }
  chmod 0600 -- "$tmp"
  if ! printf '%s\n%s\n%s\n' "$target_tag" "$HYPRLAND_INSTANCE_SIGNATURE" "$provider" >"$tmp" ||
     ! mv -f -- "$tmp" "$marker"; then
    rm -f -- "$tmp"
    warn "Could not persist pending Hyprland update; run awtarchy update manually after login."
    return 0
  fi
  log "Scheduled one-time Awtarchy update continuation for the next Hyprland login (release ${target_tag})."
}

hyprland_pending_upgrade() {
  local line="" query="" rc=0
  pacman -Qq hyprland >/dev/null 2>&1 || return 1
  if command -v checkupdates >/dev/null 2>&1; then
    query="$(checkupdates --nocolor 2>/dev/null)" || rc=$?
    if (( rc == 0 || rc == 2 )); then
      while IFS= read -r line; do
        [[ $line == hyprland[[:space:]]* ]] || continue
        printf '%s\n' "$line"
        return 0
      done <<<"$query"
      return 1
    fi
    warn "Fresh Hyprland update check failed; checking cached pacman databases."
  fi

  query="$(pacman -Qu hyprland 2>/dev/null)" || return 1
  while IFS= read -r line; do
    [[ $line == hyprland[[:space:]]* ]] || continue
    printf '%s\n' "$line"
    return 0
  done <<<"$query"
  return 1
}

hyprland_installed_version() {
  local result="" name="" version="" rest=""
  result="$(pacman -Q hyprland 2>/dev/null)" || return 1
  IFS=" " read -r name version rest <<<"$result"
  [[ $name == hyprland && -n $version ]] || return 1
  printf '%s\n' "$version"
}

# Only migrate existing Awtarchy-managed Umbriel profiles when the selected
# source revision supports the stable package pair. Older tags remain immutable.
umbriel_owned_update_pid() {
  local pids owner executable desktop="${XDG_CURRENT_DESKTOP:-}"
  [[ "${desktop,,}" == umbriel && -n ${WAYLAND_DISPLAY:-} ]] || return 1
  (( EUID != 0 )) || return 1
  pids="$(pgrep -x umbriel)" || return 1
  [[ "$pids" =~ ^[1-9][0-9]*$ ]] || return 1
  owner="$(stat -c %u -- "/proc/$pids")" || return 1
  [[ "$owner" == "$EUID" ]] || return 1
  executable="$(readlink -- "/proc/$pids/exe")" || return 1
  [[ "$executable" == /usr/bin/umbriel || "$executable" == '/usr/bin/umbriel (deleted)' ]] || return 1
  printf '%s\n' "$pids"
}

# 0: same binary; 1: older/replaced binary; 2: identity could not be read.
umbriel_update_binary_matches() {
  local pid="$1" running installed
  running="$(stat -Lc '%d:%i' -- "/proc/$pid/exe")" || return 2
  installed="$(stat -Lc '%d:%i' -- /usr/bin/umbriel)" || return 2
  [[ "$running" =~ ^[0-9]+:[0-9]+$ && "$installed" =~ ^[0-9]+:[0-9]+$ ]] || return 2
  [[ "$running" == "$installed" ]]
}

maybe_migrate_umbriel_stable_before_config() {
  local repo_dir="$1" label="${2:-}" revision="${3:-}" reconciler runtime
  local desktop="${XDG_CURRENT_DESKTOP:-}" active_pid="" binary_rc=0 stable_pair=0 inventory
  reconciler="$repo_dir/local/share/awtarchy/awtarchy-package-reconcile.sh"
  runtime="$repo_dir/local/share/awtarchy/awtarchy-runtime.sh"
  [[ -f "$reconciler" && ! -L "$reconciler" ]] || return 0
  grep -Fxq -- '    --umbriel-stable)' "$reconciler" || return 0
  local baseline="${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json"
  local trial="${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json"
  { [[ -f "$baseline" && ! -L "$baseline" && -O "$baseline" ]] ||
    [[ -f "$trial" && ! -L "$trial" && -O "$trial" ]]; } || return 0
  # A targeted pacman query can resolve provides (e.g. umbriel-git).
  inventory="$(pacman -Qq)" || die "Cannot read installed package names; no managed configs changed."
  { grep -Fxq umbriel <<<"$inventory" || grep -Fxq umbriel-git <<<"$inventory"; } || return 0
  if grep -Fxq umbriel <<<"$inventory" && grep -Fxq xdg-desktop-portal-umbriel <<<"$inventory" &&
     ! grep -Fxq umbriel-git <<<"$inventory" && ! grep -Fxq xdg-desktop-portal-umbriel-git <<<"$inventory"; then
    stable_pair=1
  fi
  if [[ ":${desktop,,}:" == *:umbriel:* ]]; then
    active_pid="$(umbriel_owned_update_pid)" ||
      die "Cannot identify one current, user-owned Umbriel session. Close all Umbriel sessions and retry from a local TTY."
    umbriel_update_binary_matches "$active_pid" || binary_rc=$?
    (( binary_rc != 2 )) || die "Cannot verify Umbriel executable identity; no managed configs changed."
    if (( stable_pair && binary_rc == 0 )); then
      return 0
    fi
    if (( ! stable_pair && binary_rc != 0 )); then
      die "The running Umbriel executable was already replaced. Log out and retry from a local TTY before starting a new session."
    fi
  elif (( stable_pair )); then
    return 0
  fi
  if (( ASSUME_YES == 1 )) || ! is_interactive; then
    die "Umbriel stable migration or restart staging needs interactive update review; no managed configs changed."
  fi
  [[ -f "$runtime" && ! -L "$runtime" ]] ||
    die "Release package runtime unavailable; no managed configs changed."
  bash -n "$reconciler" ||
    die "Release package reconciler failed syntax validation; no managed configs changed."
  local -a reset_args=()
  [[ "$UPDATE_MODE" != clean ]] || reset_args+=(--reset-managed)
  # Verify the merge and TOML before changing packages. Only an exact legacy
  # Git-package preview may defer the native parser until after replacement.
  run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    python3 "$repo_dir/compositors/umbriel/sync.py" preview --repo "$repo_dir" "${reset_args[@]}" ||
    die "Umbriel profile preflight failed; no managed configs changed."
  if [[ -n "$active_pid" ]]; then
    warn "Umbriel is running. Save open work before continuing: the migration requires a fresh login."
    warn "The next-login profile will be staged with backups; the old compositor will not be explicitly reloaded or restarted."
    ask_yes_no "Continue with Umbriel migration and restart staging?" ||
      die "Umbriel migration canceled; no managed configs changed."
    # The Umbriel profile owns the shared launcher too. Its new version must
    # not become visible until the existing Awtwall package is compatible.
    ensure_awtwall_version_for_target "$repo_dir"
  fi
  if (( ! stable_pair )); then
    log "Migrating the installed Awtarchy Umbriel and portal to Arch Extra."
    warn "The full system upgrade may update the kernel and drivers. Config rollback does not reverse package changes."
    AWTARCHY_RUNTIME="$runtime" AWTARCHY_UMBRIEL_MIGRATION_PID="$active_pid" \
      bash "$reconciler" --umbriel-stable ||
      die "Umbriel stable migration did not complete; no managed configs changed."
    run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
      python3 "$repo_dir/compositors/umbriel/sync.py" preview --repo "$repo_dir" "${reset_args[@]}" ||
      die "Stable Umbriel rejected the planned profile; package migration completed. Retry from a local TTY before logging back into Umbriel."
  fi
  if [[ -n "$active_pid" ]]; then
    # The new parser must accept the real merged profile before next login.
    # Use ordinary transactional profile staging, never old-session live IPC.
    record_component_update umbriel pending "$label" "$revision" ||
      die "Cannot record the pending Umbriel profile; retry from a local TTY."
    if ! run_target env -u WAYLAND_DISPLAY -u UMBRIEL_SOCKET -u DISPLAY -u XDG_CURRENT_DESKTOP \
        "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 "$repo_dir/compositors/umbriel/sync.py" apply --repo "$repo_dir" "${reset_args[@]}" 9>&-; then
      record_component_update umbriel review-required "$label" "$revision" || true
      die "Umbriel profile staging failed; inspect backups and retry from a local TTY before starting a new session."
    fi
    log "Stable Umbriel profile staged for next login; primary configuration update is not finalized."
    warn "Log out of Umbriel and log back in. Run the same Awtarchy update again to finish live validation."
    return 21
  fi
}

# Package upgrades are delegated to the reconciler, which owns the full
# transaction, NVIDIA snapshot, and NVIDIA recovery/rollback controls.
maybe_upgrade_hyprland_before_config() {
  local repo_dir="$1" available="" installed="" upgraded="" rc=0
  # Stable config tags are immutable, but the installed updater/reconciler
  # refresh from main. Git testing uses the staged revision's reconciler.
  local data_home="${XDG_DATA_HOME:-${HOME_DIR}/.local/share}"
  [[ $data_home == /* ]] || data_home="${HOME_DIR}/.local/share"
  local reconciler="${data_home}/awtarchy/awtarchy-package-reconcile.sh"
  if [[ -n ${TESTING_COMMIT:-} ]]; then
    reconciler="${repo_dir}/local/share/awtarchy/awtarchy-package-reconcile.sh"
  fi
  HYPRLAND_PACKAGE_UPGRADED=0

  if ! installed="$(hyprland_installed_version)"; then
    warn "The pacman hyprland package is missing; custom compositor installations are not modified."
    return 0
  fi
  log "Installed Hyprland package: ${installed}"
  if ! available="$(hyprland_pending_upgrade)"; then
    log "No Hyprland upgrade detected (local databases may be stale without checkupdates)."
    return 0
  fi

  log "Hyprland package upgrade available: ${available}"
  warn "Updating Hyprland requires a full Arch/CachyOS system upgrade, potentially including kernel and NVIDIA packages."
  warn "Awtarchy can restore managed configs, but cannot automatically undo a full system upgrade."
  if ! ask_optional_yes_no "Upgrade Hyprland and the system before applying Awtarchy configs?"; then
    warn "Hyprland upgrade declined; proceeding with the installed version."
    return 0
  fi

  [[ -f $reconciler && ! -L $reconciler ]] ||
    die "Release package reconciler is unavailable; no managed configs changed."
  bash -n "$reconciler" ||
    die "Release package reconciler failed syntax validation; no managed configs changed."
  bash "$reconciler" --hyprland-upgrade || rc=$?
  case "$rc" in
    0) ;;
    20) die "Hyprland upgrade was rolled back through NVIDIA recovery; no managed configs changed." ;;
    *) die "System upgrade failed or was canceled; no managed configs changed." ;;
  esac

  upgraded="$(hyprland_installed_version)" ||
    die "Hyprland is missing after the system upgrade; no managed configs changed."
  log "Hyprland package after upgrade: ${upgraded}"
  if [[ $upgraded != "$installed" ]]; then
    HYPRLAND_PACKAGE_UPGRADED=1
  else
    die "Hyprland remained at ${installed} after the full system upgrade. Check IgnorePkg and package sources before applying Awtarchy configuration. No managed configs changed."
  fi
}

# Compare the running compositor with the installed package without guessing
# from the version of the hyprctl executable on disk.
hyprland_running_version() {
  local json="" tag=""
  [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] || return 1
  command -v hyprctl >/dev/null 2>&1 || return 1
  json="$(hyprctl -j version 2>/dev/null)" || return 1
  tag="$(python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("tag") or d.get("version") or "")' <<<"$json" 2>/dev/null)" || return 1
  if [[ $tag =~ v?([0-9]+\.[0-9]+\.[0-9]+) ]]; then
    printf '%s\n' "${BASH_REMATCH[1]}"
    return 0
  fi
  return 1
}

hyprland_session_needs_restart() {
  local installed="" running=""
  (( ${HYPRLAND_PACKAGE_UPGRADED:-0} == 1 )) && return 0
  [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] || return 1
  installed="$(hyprland_installed_version)" || return 1
  # If the running compositor cannot be queried, avoid reloading a possibly
  # older instance with an upgraded on-disk Hyprland client.
  running="$(hyprland_running_version)" || return 0
  if [[ $installed =~ ^([0-9]+\.[0-9]+\.[0-9]+) ]]; then
    [[ ${BASH_REMATCH[1]} != "$running" ]]
    return
  fi
  return 1
}

warn_hyprland_session_restart() {
  hyprland_session_needs_restart || return 0
  if [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]]; then
    warn "Hyprland session restart recommended: your current session may still use the older compositor."
    warn "Log out of Hyprland and log back in to load the installed version."
  else
    warn "Hyprland was upgraded. Start a fresh Hyprland session to load the installed version."
  fi
  warn "A full reboot is only needed if a kernel/driver upgrade requires it. Restarting cannot repair invalid configs."
}

ensure_quickshell_update_prerequisites() {
  command -v pacman >/dev/null 2>&1 \
    || die "pacman is required for the Quickshell migration"

  local pkg
  local -a required=(quickshell foot upower playerctl hyprland-qt-support polkit python-gobject) missing=()
  for pkg in "${required[@]}"; do
    pacman -Q "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
  done
  (( ${#missing[@]} )) || return 0

  log "Installing required Quickshell migration packages: ${missing[*]}"
  update_pacman_install_with_404_recovery quickshell "${missing[@]}" \
    || die "Could not install the Quickshell migration packages; no managed configs were changed"

  for pkg in "${missing[@]}"; do
    pacman -Q "$pkg" >/dev/null 2>&1 \
      || die "Required package is still missing after installation: ${pkg}"
  done
  record_quickshell_update_packages "${missing[@]}"
}

quickshell_update_legacy_paths() {
  printf '%s\n' \
    .config/waybar \
    .config/fuzzel \
    .config/mako \
    .config/wlogout \
    .config/wofi \
    .cache/waybar \
    .cache/fuzzel \
    .cache/wofi \
    .config/hypr/scripts/cliphist-fuzzel.sh \
    .config/hypr/scripts/cliphist-wofi.sh \
    .config/hypr/scripts/fuzzel_toggle.sh \
    .config/hypr/scripts/mako_dismiss.sh \
    .config/hypr/scripts/quickshell_flyout_state_collect.py \
    .config/hypr/scripts/waybar.sh \
    .config/hypr/scripts/waybar_flip.sh \
    .config/hypr/scripts/waybar_ready_sound.sh \
    .config/hypr/scripts/waybar_restore_resume.sh \
    .config/hypr/scripts/waybar_rotate.sh \
    .config/hypr/scripts/waybar_toggle.sh \
    .config/hypr/scripts/waybar_toggle_idle.sh \
    .config/hypr/scripts/wlogout_toggle.sh \
    .local/share/applications/hypr_quicksettings.desktop \
    .local/share/applications/waybar_flip.desktop \
    .local/share/applications/waybar_rotate.desktop \
    .local/share/applications/waybar_toggle.desktop
}

quickshell_update_existing_legacy_paths() {
  local rel dest candidate

  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    dest="${HOME_DIR}/${rel}"
    for candidate in "$dest" "${dest}.backup" "${dest}.backup."*; do
      [[ -e "$candidate" || -L "$candidate" ]] || continue
      printf '%s\n' "${candidate#"${HOME_DIR}/"}"
    done
  done < <(quickshell_update_legacy_paths)

  for candidate in "${HOME_DIR}/.cache/wofi-"*; do
    [[ -e "$candidate" || -L "$candidate" ]] || continue
    printf '%s\n' "${candidate#"${HOME_DIR}/"}"
  done
}

snapshot_quickshell_update_legacy_paths() {
  local rel dest
  QUICKSHELL_UPDATE_LEGACY_SNAPSHOT="${TMPD}/quickshell-existing-legacy.paths"
  quickshell_update_existing_legacy_paths \
    | LC_ALL=C sort -u >"$QUICKSHELL_UPDATE_LEGACY_SNAPSHOT"

  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    dest="${HOME_DIR}/${rel}"
    snapshot_for_rollback "$rel" "$dest" || die "Could not snapshot legacy path: $rel"
    ROLLBACK_PATHS+=("$rel")
  done <"$QUICKSHELL_UPDATE_LEGACY_SNAPSHOT"
}

prune_removed_quickshell_paths_from_preserved() {
  local item root remove
  local -a retained=()

  for item in "${PRESERVED[@]}"; do
    remove=0
    while IFS= read -r root; do
      [[ -n "$root" ]] || continue
      if [[ "$item" == "$root" || "$item" == "$root/"* ]]; then
        remove=1
        break
      fi
    done < <(quickshell_update_legacy_paths)
    (( remove == 1 )) || retained+=("$item")
  done

  PRESERVED=("${retained[@]}")
}

remove_quickshell_update_legacy_files() {
  local rel dest removal_file
  removal_file="${TMPD}/quickshell-remove-legacy.paths"
  {
    [[ -r "$QUICKSHELL_UPDATE_LEGACY_SNAPSHOT" ]] \
      && cat "$QUICKSHELL_UPDATE_LEGACY_SNAPSHOT"
    quickshell_update_existing_legacy_paths
  } | LC_ALL=C sort -u >"$removal_file"

  while IFS= read -r rel; do
    [[ -n "$rel" ]] || continue
    dest="${HOME_DIR}/${rel}"
    [[ -e "$dest" || -L "$dest" ]] || continue
    if ! rm -rf -- "$dest"; then
      FAILED+=("$rel")
      return 1
    fi
    CHANGED+=("$rel")
    REMOVED+=("$rel")
  done <"$removal_file"

  prune_removed_quickshell_paths_from_preserved
}

reload_quickshell_update_hyprland() {
  command -v hyprctl >/dev/null 2>&1 || return 0
  [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] || return 0
  if hyprland_session_needs_restart; then
    log "Deferring Hyprland config reload until the upgraded compositor session starts."
    return 0
  fi
  run_target hyprctl reload >/dev/null 2>&1
}

quickshell_update_proc_root() {
  if [[ ${AWTARCHY_TEST_MODE:-0} == 1 && -n ${AWTARCHY_TEST_PROC_ROOT:-} ]]; then
    printf '%s\n' "$AWTARCHY_TEST_PROC_ROOT"
  else
    printf '%s\n' /proc
  fi
}

quickshell_update_process_state_start_time() {
  local pid="$1" proc_root="" stat_line="" stat_tail=""
  local -a stat_fields=()

  [[ "$pid" =~ ^[1-9][0-9]*$ ]] || return 1
  proc_root="$(quickshell_update_proc_root)"
  IFS= read -r stat_line 2>/dev/null <"${proc_root}/${pid}/stat" || return 1
  [[ "$stat_line" == *') '* ]] || return 1
  stat_tail="${stat_line##*) }"
  IFS=' ' read -r -a stat_fields <<<"$stat_tail"
  (( ${#stat_fields[@]} >= 20 )) || return 1
  [[ "${stat_fields[0]}" =~ ^[A-Za-z]$ ]] || return 1
  [[ "${stat_fields[19]}" =~ ^[0-9]+$ ]] || return 1
  printf '%s %s\n' "${stat_fields[0]}" "${stat_fields[19]}"
}

quickshell_update_process_identity_is_running() {
  local pid="$1" expected_start_time="$2" state="" start_time=""

  IFS=' ' read -r state start_time < <(quickshell_update_process_state_start_time "$pid") || return 1
  case "$state" in
    Z|X|x) return 1 ;;
  esac
  [[ "$start_time" == "$expected_start_time" ]]
}

quickshell_update_pid_is_quickshell() {
  local pid="$1" proc_root="" executable=""

  proc_root="$(quickshell_update_proc_root)"
  executable="$(readlink "${proc_root}/${pid}/exe" 2>/dev/null)" || return 1
  executable="${executable% (deleted)}"
  [[ "${executable##*/}" == quickshell ]]
}

quickshell_update_signal_identity() {
  local pid="$1" expected_start_time="$2" rc=0

  run_target python3 - "$pid" "$expected_start_time" 9>&- <<'PY' || rc=$?
import os
import signal
import sys

GONE_OR_REUSED = 3
UNSAFE = 4

try:
    pid = int(sys.argv[1])
    expected_start_time = sys.argv[2]
except (IndexError, ValueError):
    raise SystemExit(UNSAFE)

if pid <= 0 or not expected_start_time.isdecimal():
    raise SystemExit(UNSAFE)

try:
    pidfd = os.pidfd_open(pid, 0)
except ProcessLookupError:
    raise SystemExit(GONE_OR_REUSED)
except (AttributeError, OSError):
    raise SystemExit(UNSAFE)

try:
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8", errors="surrogateescape") as handle:
            stat_line = handle.read()
    except FileNotFoundError:
        raise SystemExit(GONE_OR_REUSED)
    except OSError:
        raise SystemExit(UNSAFE)

    marker = stat_line.rfind(") ")
    if marker < 0:
        raise SystemExit(UNSAFE)
    fields = stat_line[marker + 2:].split()
    if len(fields) < 20 or len(fields[0]) != 1 or not fields[19].isdecimal():
        raise SystemExit(UNSAFE)
    if fields[0] in {"Z", "X", "x"} or fields[19] != expected_start_time:
        raise SystemExit(GONE_OR_REUSED)

    try:
        executable = os.readlink(f"/proc/{pid}/exe")
    except FileNotFoundError:
        raise SystemExit(GONE_OR_REUSED)
    except OSError:
        raise SystemExit(UNSAFE)
    if executable.endswith(" (deleted)"):
        executable = executable[:-10]
    if os.path.basename(executable) != "quickshell":
        raise SystemExit(UNSAFE)

    try:
        signal.pidfd_send_signal(pidfd, signal.SIGTERM)
    except ProcessLookupError:
        raise SystemExit(GONE_OR_REUSED)
    except (AttributeError, OSError):
        raise SystemExit(UNSAFE)
finally:
    os.close(pidfd)
PY
  return "$rc"
}

quickshell_update_target_has_process() {
  local target_uid=""
  command -v pgrep >/dev/null 2>&1 || return 2
  target_uid="$(id -u "$TARGET_USER" 2>/dev/null || true)"
  [[ "$target_uid" =~ ^[0-9]+$ ]] || return 2
  run_target pgrep -u "$target_uid" -x quickshell >/dev/null 2>&1
}

quickshell_update_instance_pids() {
  local config_name="${QUICKSHELL_CONFIG_NAME:-awtarchy}" instances="" list_rc=0 process_rc=0

  instances="$(run_target qs -c "$config_name" list --json 9>&- 2>/dev/null)" || list_rc=$?
  if (( list_rc != 0 )) || ! jq -e 'type == "array"' <<<"$instances" >/dev/null 2>&1; then
    quickshell_update_target_has_process || process_rc=$?
    case "$process_rc" in
      1) return 0 ;;
      *) return 1 ;;
    esac
  fi
  jq -r '.[] | .pid | select(type == "number" and . > 0)' <<<"$instances"
}

stop_quickshell_update_instances() {
  local pid="" state="" start_time="" identity="" pid_output="" proc_root="" signal_rc=0
  local identity_error=0 signal_error=0 alive=0
  local -a pids=() identities=() alive_pids=()

  pid_output="$(quickshell_update_instance_pids)" || {
    warn "Updater recovery could not enumerate the running Quickshell instance."
    return 1
  }
  [[ -n "$pid_output" ]] && mapfile -t pids <<<"$pid_output"
  (( ${#pids[@]} > 0 )) || return 0
  proc_root="$(quickshell_update_proc_root)"

  for pid in "${pids[@]}"; do
    if ! IFS=' ' read -r state start_time < <(quickshell_update_process_state_start_time "$pid"); then
      if [[ -d "${proc_root}/${pid}" ]]; then
        warn "Updater recovery could not verify process identity for PID ${pid}; refusing to signal it."
        identity_error=1
      fi
      continue
    fi
    case "$state" in
      Z|X|x) continue ;;
    esac
    if ! quickshell_update_pid_is_quickshell "$pid"; then
      if quickshell_update_process_identity_is_running "$pid" "$start_time"; then
        warn "Updater recovery refused to signal PID ${pid} because it does not identify as Quickshell."
        identity_error=1
      fi
      continue
    fi
    identities+=("${pid}:${start_time}")
  done

  (( identity_error == 0 )) || return 1
  (( ${#identities[@]} > 0 )) || return 0

  QUICKSHELL_UPDATE_RESTORE_ON_EXIT=1
  if [[ -n "${QUICKSHELL_UPDATE_RECOVERY_MARKER:-}" ]]; then
    if [[ -L "$QUICKSHELL_UPDATE_RECOVERY_MARKER" ]]; then
      warn "Refusing unsafe Quickshell interrupted-update recovery marker: ${QUICKSHELL_UPDATE_RECOVERY_MARKER}"
      return 1
    fi
    mkdir -p -- "$(dirname -- "$QUICKSHELL_UPDATE_RECOVERY_MARKER")" || return 1
    : >"$QUICKSHELL_UPDATE_RECOVERY_MARKER" || return 1
  fi

  for identity in "${identities[@]}"; do
    IFS=: read -r pid start_time <<<"$identity"
    signal_rc=0
    quickshell_update_signal_identity "$pid" "$start_time" || signal_rc=$?
    case "$signal_rc" in
      0|3) ;;
      *)
        warn "Updater recovery could not safely signal Quickshell PID ${pid}."
        signal_error=1
        ;;
    esac
  done

  (( signal_error == 0 )) || return 1

  for _ in {1..100}; do
    alive=0
    for identity in "${identities[@]}"; do
      IFS=: read -r pid start_time <<<"$identity"
      if quickshell_update_process_identity_is_running "$pid" "$start_time"; then
        alive=1
        break
      fi
    done
    (( alive == 0 )) && return 0
    sleep 0.05
  done

  for identity in "${identities[@]}"; do
    IFS=: read -r pid start_time <<<"$identity"
    quickshell_update_process_identity_is_running "$pid" "$start_time" \
      && alive_pids+=("$pid")
  done
  if (( ${#alive_pids[@]} == 0 )); then
    return 0
  fi
  warn "Updater recovery could not stop Quickshell PID(s): ${alive_pids[*]}"
  return 1
}

stop_quickshell_update_shell() {
  command -v hyprctl >/dev/null 2>&1 || return 0
  [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] || return 0
  stop_quickshell_update_instances
}

start_quickshell_update_shell() {
  command -v hyprctl >/dev/null 2>&1 || return 0
  [[ -n "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]] || return 0

  local manager="${HOME_DIR}/.config/hypr/scripts/quickshell.sh"
  local status=""
  [[ -f "$manager" ]] || return 1
  # Descriptor 9 owns the updater lock. Keep it in this runtime, but do not
  # let the long-lived Quickshell process or its children inherit it.
  if ! AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 run_target bash "$manager" restart 9>&-; then
    # The updater runtime refreshes from main before managed configs refresh
    # from the latest release. Keep this recovery here so an older release
    # manager can still recover a package-replaced "quickshell (deleted)"
    # process during the same ordinary `awtarchy update` invocation.
    warn "Quickshell manager restart failed; retrying with updater-managed process shutdown."
    stop_quickshell_update_instances || return 1
    AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 run_target bash "$manager" start 9>&- || return 1
  fi
  status="$(run_target bash "$manager" status 9>&- 2>/dev/null || true)"
  if [[ "$status" == "running" ]]; then
    QUICKSHELL_UPDATE_RESTORE_ON_EXIT=0
    if [[ -n "${QUICKSHELL_UPDATE_RECOVERY_MARKER:-}" && ! -L "$QUICKSHELL_UPDATE_RECOVERY_MARKER" ]]; then
      rm -f -- "$QUICKSHELL_UPDATE_RECOVERY_MARKER"
    fi
    return 0
  fi
  return 1
}

rollback_quickshell_update() {
  local manager="${HOME_DIR}/.config/hypr/scripts/quickshell.sh"
  local desktop="${XDG_CURRENT_DESKTOP:-}"
  if [[ -n "${WAYLAND_DISPLAY:-}" && ( "${desktop,,}" == sway || "${desktop,,}" == umbriel ) ]]; then
    rollback_changes
    return 0
  fi
  if [[ -f "$manager" ]]; then
    run_target bash "$manager" stop 9>&- >/dev/null 2>&1 || true
  fi
  rollback_changes
  reload_quickshell_update_hyprland || true
  if [[ -f "$manager" ]] \
    && ! AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 run_target bash "$manager" start 9>&-;
  then
    warn "User files were restored, but the restored Quickshell could not be restarted automatically."
  fi
}

# Persist the attempted immutable source and last successful component
# revision independently of the primary config version.
record_component_update() {
  local component="$1" phase="$2" label="$3" revision="$4"
  local dest tmp previous_label="" previous_revision="" owner_uid="$EUID"
  # Root-run updates must keep component records readable by the actual
  # desktop user, and accept that user's existing records on later updates.
  if (( EUID == 0 )) && [[ -n ${TARGET_USER:-} ]]; then
    owner_uid="$(id -u -- "$TARGET_USER")" || return 1
    [[ "$owner_uid" =~ ^[0-9]+$ ]] || return 1
  fi
  case "$component" in sway|umbriel) ;; *) return 1 ;; esac
  case "$phase" in pending|current|review-required) ;; *) return 1 ;; esac
  [[ -n "$label" && "$label" != *$'\n'* && "$label" != *$'\r'* &&
     "$revision" =~ ^[0-9a-f]{40}$ ]] || return 1
  dest="${STATE_DIR}/${component}-component-update"
  [[ -d "$STATE_DIR" && ! -L "$STATE_DIR" && ! -L "$dest" ]] || return 1
  [[ "$(stat -c %u -- "$STATE_DIR")" == "$owner_uid" ]] || return 1
  if [[ -e "$dest" ]]; then
    [[ -f "$dest" && "$(stat -c %u -- "$dest")" == "$owner_uid" &&
       "$(stat -c %h -- "$dest")" == 1 ]] || return 1
    previous_label="$(state_value applied "$dest" || true)"
    previous_revision="$(state_value applied_revision "$dest" || true)"
    if [[ ! "$previous_revision" =~ ^[0-9a-f]{40}$ ]]; then
      previous_label=""
      previous_revision=""
    fi
  fi
  if [[ "$phase" == current ]]; then
    previous_label="$label"
    previous_revision="$revision"
  fi
  tmp="$(mktemp "${dest}.tmp.XXXXXX")" || return 1
  if ! printf 'state=%s\nattempted=%s\nattempted_revision=%s\napplied=%s\napplied_revision=%s\n' \
      "$phase" "$label" "$revision" "$previous_label" "$previous_revision" >"$tmp"; then
    rm -f -- "$tmp"
    return 1
  fi
  if (( EUID == 0 )) && [[ "$owner_uid" != "$EUID" ]]; then
    if ! chown -- "+$owner_uid" "$tmp"; then
      rm -f -- "$tmp"
      return 1
    fi
  fi
  if ! mv -Tf -- "$tmp" "$dest"; then
    rm -f -- "$tmp"
    return 1
  fi
}

# The current managed optional compositor participates in live acceptance.
# Inactive profiles retain their independent post-acceptance update.
preview_active_component_update() {
  local repo_dir="$1"; shift
  local desktop="${XDG_CURRENT_DESKTOP:-}" helper="" mode=confirm rc=0
  desktop="${desktop,,}"
  [[ -n "${WAYLAND_DISPLAY:-}" ]] || return 0
  case "$desktop" in
    sway)
      [[ -n "${SWAYSOCK:-}" && -f "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" &&
         ! -L "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" ]] || return 0
      ;;
    umbriel)
      { pacman -Qq umbriel-git >/dev/null 2>&1 || pacman -Qq umbriel >/dev/null 2>&1; } || return 0
      [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
         ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] || return 0
      ;;
    *) return 0 ;;
  esac
  helper="$repo_dir/compositors/$desktop/sync.py"
  if [[ ! -f "$helper" || -L "$helper" ||
        ! -f "$repo_dir/compositors/live_preview.py" || -L "$repo_dir/compositors/live_preview.py" ]] ||
      ! grep -Fq -- '"--live-preview"' "$helper"; then
    warn "Selected source predates live $desktop rollback support; its profile will be staged separately after primary acceptance."
    return 0
  fi
  if (( ASSUME_YES == 1 )) || ! is_interactive; then mode=accept; fi
  log "Applying and restarting the current $desktop desktop before final acceptance..."
  run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
    python3 "$helper" apply --repo "$repo_dir" "$@" --live-preview "$mode" 9>&- || rc=$?
  case "$rc" in
    0|22)
      active_component_preview="$desktop"
      active_component_preview_status="$rc"
      return 0
      ;;
    *)
      if [[ "$rc" == 23 || -e "${STATE_DIR}/compositor-transaction" ||
            -L "${STATE_DIR}/compositor-transaction" ]]; then
        warn "The $desktop rollback/recovery is incomplete. Preserving journal and backups; inspect before retrying."
        return 1
      fi
      rollback_changes
      if ! run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
          python3 "$repo_dir/compositors/live_preview.py" "$desktop" 9>&-; then
        warn "Managed files were restored, but the restored $desktop shell could not be restarted."
        return 1
      fi
      if [[ "$rc" == 20 ]]; then
        log "Update rolled back by user before finalizing Awtarchy state."
        return 20
      fi
      warn "Live $desktop validation failed; managed files were restored."
      return 1
      ;;
  esac
}

confirm_live_update_result() {
  if [[ -n "${active_component_preview:-}" ]] || (( ASSUME_YES == 1 )) || ! is_interactive; then
    return 0
  fi

  local choice="" confirmation_text="Primary managed configuration applied and live Hyprland validation passed."
  if [[ -z "${HYPRLAND_INSTANCE_SIGNATURE:-}" ]]; then
    confirmation_text="Primary managed configuration applied and file validation passed. No active Hyprland session was validated."
  elif hyprland_session_needs_restart; then
    confirmation_text="Primary managed configuration applied. Hyprland config validation is deferred until a fresh compositor login."
  fi
  choice="$(single_select_menu \
    "${confirmation_text}

Check the primary desktop configuration before Awtarchy finalizes it.
If anything looks wrong, choose rollback now.

Inactive separately managed Sway and Umbriel profiles are staged after acceptance.
Their failures are reported separately; inactive sessions take effect on next login." \
    0 \
    "Keep changes" \
    "Roll back managed config changes")" || choice=1

  case "$choice" in
    0)
      log "User accepted the live update."
      return 0
      ;;
    *)
      rollback_quickshell_update
      log "Update rolled back by user before finalizing Awtarchy state."
      return 1
      ;;
  esac
}

remove_quickshell_update_legacy_packages() {
  local marker="${STATE_DIR}/quickshell-connectivity-migration-complete"
  local managed_file="${AWTARCHY_MANAGED_PACKAGES_FILE:-/var/lib/awtarchy/managed-packages}"
  local pkg process tmp installed_names installed_list
  local -a obsolete_packages=(waybar waybar-git fuzzel wlogout mako wofi network-manager-applet blueman)
  local -a obsolete_processes=(waybar fuzzel wlogout mako wofi nm-applet blueman-applet blueman-manager)
  local -a installed=()

  if ! installed_names="$(pacman -Qq 2>/dev/null)"; then
    warn "Could not query exact installed package names; retired shell package cleanup will retry later."
    return 0
  fi
  for pkg in "${obsolete_packages[@]}"; do
    grep -Fxq -- "$pkg" <<<"$installed_names" && installed+=("$pkg")
  done

  for process in "${obsolete_processes[@]}"; do
    run_target pkill -x "$process" >/dev/null 2>&1 || true
  done

  if (( ${#installed[@]} )); then
    installed_list="$(IFS=' '; printf '%s' "${installed[*]}")"
    log "Removing retired Awtarchy shell packages: ${installed_list}"
    if ! run_quickshell_update_pacman -Rns --noconfirm "${installed[@]}"; then
      warn "Could not remove all retired shell packages; the migration will retry later."
      return 0
    fi
  fi

  if [[ -f "$managed_file" ]]; then
    tmp="$(mktemp)"
    grep -Ev '^(waybar|waybar-git|fuzzel|wlogout|mako|wofi|network-manager-applet|blueman)$' "$managed_file" >"$tmp" || true
    if [[ "${EUID}" -eq 0 ]]; then
      install -m 0644 "$tmp" "$managed_file" \
        || warn "Retired packages were removed but the Awtarchy package ledger could not be updated."
    elif command -v sudo >/dev/null 2>&1 \
      && sudo -v \
      && sudo install -m 0644 "$tmp" "$managed_file";
    then
      :
    else
      warn "Retired packages were removed but the Awtarchy package ledger could not be updated."
    fi
    rm -f -- "$tmp"
  fi

  : >"$marker"
  [[ "${EUID}" -eq 0 ]] && chown "${TARGET_USER}:${TARGET_USER}" "$marker" 2>/dev/null || true
}

drop_update_privileges() {
  [[ ${EUID} -eq 0 ]] || return 0

  local target="${SUDO_USER:-${AWTARCHY_TEST_TARGET_USER:-}}" target_home=""
  if [[ ${AWTARCHY_TEST_TARGET_USER:-} == root \
    && ${AWTARCHY_TEST_TARGET_HOME:-} == /tmp/* \
    && -n ${AWTARCHY_TEST_ARCHIVE:-} ]]; then
    return 0
  fi
  [[ -n $target && $target != root ]] \
    || die "Do not run Awtarchy config maintenance as root. Run awtarchy as your normal user."
  target_home="$(getent passwd "$target" 2>/dev/null | cut -d: -f6 || true)"
  [[ -n $target_home && -d $target_home ]] \
    || die "Could not resolve the invoking user's home before dropping root privileges."
  command -v runuser >/dev/null 2>&1 \
    || die "runuser is required to drop root privileges for config maintenance."

  exec runuser -u "$target" -- env \
    HOME="$target_home" USER="$target" LOGNAME="$target" \
    bash "${BASH_SOURCE[0]}" update-reset-backup "$@"
}

main() {
  drop_update_privileges "$@"
  parse_args "$@" || return 0
  need_cmd curl
  need_cmd tar
  need_cmd find
  need_cmd cmp
  need_cmd mktemp
  need_cmd getent
  need_cmd python3
  need_cmd sha256sum

  init_target_user
  awtarchy_polkit_recover_session_environment || true
  recover_interrupted_quickshell_update \
    || die "Could not recover Quickshell from the previous interrupted update."
  curl_headers

  TMPD="$(mktemp -d)"
  local tag="$TAG_OVERRIDE" source_label="" source_revision="" stable_predecessor=""
  local testing_branch_head="" yazi_config_changed=0
  if [[ -n "$TESTING_COMMIT" ]]; then
    testing_branch_head="$(resolve_remote_testing_branch_head "$TESTING_BRANCH")" \
      || die "Could not resolve remote Awtarchy branch: ${TESTING_BRANCH}"
    testing_commit_belongs_to_branch "$TESTING_COMMIT" "$testing_branch_head" \
      || die "Commit ${TESTING_COMMIT} does not belong to selected branch ${TESTING_BRANCH}."
    source_revision="$TESTING_COMMIT"
    source_label="${TESTING_BRANCH}@${TESTING_COMMIT}"
    stable_predecessor="$(stable_release_before_git_test)"
  else
    [[ -n "$tag" ]] || tag="$(fetch_latest_release_tag)"
    source_label="$tag"
  fi
  log "Target user: ${TARGET_USER}"
  if [[ -n "$source_revision" ]]; then
    log "Git testing branch: ${TESTING_BRANCH}"
    log "Resolved branch head: ${testing_branch_head}"
    log "Git testing commit: ${source_revision}"
    log "Stable predecessor: ${stable_predecessor}"
  else
    log "Release tag: ${tag}"
  fi

  local tgz="${TMPD}/awtarchy.tgz" top archive_revision expected_top repo_dir target_home plan_file active_theme=""
  log "Downloading source archive for ${source_label} (stalled transfers abort after 30 seconds)..."
  if [[ -n "$source_revision" ]]; then
    download_testing_commit_tarball "$source_revision" "$tgz" \
      || die "Failed to download testing commit ${source_revision}"
    archive_revision="$source_revision"
  else
    download_release_tarball "$tag" "$tgz" \
      || die "Failed to download release tarball for ${tag}"
    archive_revision="$RESOLVED_RELEASE_COMMIT"
  fi
  expected_top="${REPO_NAME}-${archive_revision}"
  top="$(validate_source_archive "$tgz" "$expected_top")" \
    || die "Source archive does not match immutable revision ${archive_revision}"
  tar -xzf "$tgz" -C "$TMPD"
  repo_dir="${TMPD}/${top}"
  [[ -d "$repo_dir" ]] || die "Extracted repo directory is missing"

  # A previous optional update may have changed shared helpers before it
  # was interrupted. Resolve its journal before planning any primary writes.
  # A read-only review must never perform this recovery itself.
  if [[ -e "${STATE_DIR}/compositor-transaction" || -L "${STATE_DIR}/compositor-transaction" ]]; then
    (( REVIEW_ONLY == 0 )) ||
      die "Interrupted compositor update requires recovery. Run Update configs before reviewing a new plan."
    [[ -f "$repo_dir/compositors/update_transaction.py" &&
       ! -L "$repo_dir/compositors/update_transaction.py" ]] ||
      die "This target lacks compositor recovery support; select a recovery-capable release."
    # #65: recovery can restore a managed Sway/Umbriel profile that relies
    # on the shared swayidle dependency. The repair performs package
    # transactions (including a full upgrade after an HTTP 404), so it runs
    # only with explicit approval: an interactive y/n prompt, or the explicit
    # --yes flag in noninteractive runs. Read-only review never reaches here.
    if swayidle_repair_is_needed; then
      ask_yes_no "A managed compositor profile is missing the shared swayidle dependency. Repair it before recovering the interrupted transaction?" ||
        die "Declined swayidle repair; the interrupted transaction was not recovered."
      ensure_swayidle_for_managed_profiles
    fi
    log "Recovering the previous interrupted compositor staging transaction..."
    run_target env "HOME=${HOME_DIR}" python3 "$repo_dir/compositors/update_transaction.py" recover ||
      die "Compositor recovery requires manual review; no new managed files were changed."
  fi

  repair_v354_sony_battery_disable_repo "$repo_dir" "$tag"
  repair_v355_clipboard_thumbnail_repo "$repo_dir" "$tag"

  target_home="${TMPD}/target-home"
  TARGET_STAGE_HOME="$target_home"
  build_target_home "$repo_dir" "$target_home"
  repair_v373_yazi_default_editor_target "$target_home" "$tag"
  repair_v380_yazi_drag_target "$target_home" "$tag"

  active_theme="$(infer_active_theme "$repo_dir" || true)"
  if [[ -n "$active_theme" ]]; then
    apply_theme_to_target "$repo_dir" "$target_home" "$active_theme"       || die "Theme generation failed for ${active_theme}; no live files were changed."
  else
    warn "No trusted active-theme state was found. The release defaults will be used."
    apply_theme_to_target "$repo_dir" "$target_home" "" ||
      die "Could not safely preserve application appearance preferences; no live files were changed."
  fi

  prepare_quickshell_update_target "$target_home"
  repair_v342_mouse_submap_target "$target_home" "$tag"
  repair_v342_workspace_focus_target "$target_home" "$tag"
  repair_v343_transient_task_icons_target "$target_home" "$tag"
  repair_v347_idle_inhibitor_feedback_target "$target_home" "$tag"
  repair_v350_aur_helper_policy_target "$target_home" "$tag"
  repair_v353_update_notifier_target "$target_home" "$tag"

  # Configure the staged release BEFORE building the update plan, so the GPU
  # choice participates in normal review, three-way merge, and rollback.
  local gpu_cursor_helper="${repo_dir}/local/share/awtarchy/awtarchy-gpu-cursor.py"
  if [[ -f "$gpu_cursor_helper" && ! -L "$gpu_cursor_helper" ]]; then
    python3 "$gpu_cursor_helper" \
      --config "${target_home}/.config/hypr/hyprland.lua" \
      --fallback "${HOME_DIR}/.config/hypr/hyprland.lua" \
      || die "Could not prepare the GPU-specific Hyprland cursor policy; live files were not changed."
  fi

  bootstrap_previous_baseline "$active_theme"
  augment_baseline_from_local_git_history "$target_home"
  print_hardware_preview

  plan_file="${TMPD}/plan.tsv"
  build_plan "$target_home" "$plan_file"
  normalize_quickshell_update_plan "$repo_dir" "$plan_file"
  if plan_changes_yazi "$plan_file"; then
    yazi_config_changed=1
  fi
  stage_quickshell_hyprland_user_patch "$target_home"

  local awtwall_plan_note
  awtwall_plan_note="$(awtwall_update_plan_note "$repo_dir")"
  if (( REVIEW_ONLY == 1 )); then
    review_plan "$plan_file" review-only
    if [[ -f "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" &&
          -f "$repo_dir/compositors/sway/sync.py" ]]; then
      log "Reviewing Sway managed changes from the same immutable release..."
      run_target python3 "$repo_dir/compositors/sway/sync.py" review --repo "$repo_dir" ||
        die "Sway review failed; no managed files were changed."
      # Review the privileged session pieces before applying any updates.
      # These guards preserve customized files and package-owned sessions.
      if [[ -f "$repo_dir/compositors/sway/session-wrapper-update.sh" &&
            ! -L "$repo_dir/compositors/sway/session-wrapper-update.sh" ]]; then
        run_target env "AWTARCHY_COMPOSITOR_RELEASE_SOURCE=$repo_dir" \
          bash "$repo_dir/compositors/sway/session-wrapper-update.sh" plan "$repo_dir" ||
          warn "Could not preview the existing root-owned Sway launcher; it remains untouched."
      fi
      if [[ -f "$repo_dir/compositors/sway/legacy-session-cleanup.sh" &&
            ! -L "$repo_dir/compositors/sway/legacy-session-cleanup.sh" ]]; then
        run_target bash "$repo_dir/compositors/sway/legacy-session-cleanup.sh" plan "$repo_dir" ||
          warn "Unrecognized Sway Ly session entry will be preserved."
      fi
    fi
    # Umbriel has an independent exact-hash managed ownership baseline.
    # Review only installations that actually staged this Awtarchy profile.
    if { pacman -Qq umbriel-git >/dev/null 2>&1 ||
         pacman -Qq umbriel >/dev/null 2>&1; } &&
       { [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
            ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
         [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" &&
            ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; } &&
       [[ -f "$repo_dir/compositors/umbriel/sync.py" &&
          ! -L "$repo_dir/compositors/umbriel/sync.py" ]]; then
      log "Reviewing Umbriel managed changes from the same immutable release..."
      run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 "$repo_dir/compositors/umbriel/sync.py" preview --repo "$repo_dir" ||
        die "Umbriel review failed; no managed Umbriel files were changed."
    fi
    log "Review-only mode complete. No files were changed."
    return 0
  fi

  select_update_mode
  if [[ "$UPDATE_MODE" == "preserve" ]]; then
    log "Selected update mode: preserve hyprland.lua; update other managed files"
  else
    log "Selected update mode: clean"
  fi

  # Optional compositor resets must be visible and explicitly approved,
  # even when the primary managed-file plan has no differences. Older
  # immutable release helpers reject the reset flag before primary writes.
  local -a optional_reset_args=()
  local optional_reset_previewed=0
  if [[ "$UPDATE_MODE" == clean ]]; then
    optional_reset_args=(--reset-managed)
    if [[ -f "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" ]]; then
      [[ -f "$repo_dir/compositors/sway/sync.py" &&
         ! -L "$repo_dir/compositors/sway/sync.py" ]] ||
        die "Selected release lacks a safe Sway reset helper; no reset applied."
      log "Previewing Sway managed reset (separate display/workspace settings retained)..."
      run_target python3 "$repo_dir/compositors/sway/sync.py" review --repo "$repo_dir" --reset-managed ||
        die "Sway reset preview failed or selected release lacks reset support; no reset applied."
      optional_reset_previewed=1
    fi
    if { pacman -Qq umbriel-git >/dev/null 2>&1 ||
         pacman -Qq umbriel >/dev/null 2>&1; } &&
       { [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
            ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
         [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" &&
            ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; }; then
      [[ -f "$repo_dir/compositors/umbriel/sync.py" &&
         ! -L "$repo_dir/compositors/umbriel/sync.py" ]] ||
        die "Selected release lacks a safe Umbriel reset helper; no reset applied."
      log "Previewing Umbriel managed reset (separate display/preferences retained)..."
      run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
        python3 "$repo_dir/compositors/umbriel/sync.py" preview --repo "$repo_dir" --reset-managed ||
        die "Umbriel reset preview failed or selected release lacks reset support; no reset applied."
      optional_reset_previewed=1
    fi
    if (( optional_reset_previewed )); then
      ask_yes_no "Reset the listed private Sway/Umbriel managed files to release defaults (backups retained)?" ||
        die "Reset canceled. No managed files were changed."
    fi
  fi

  if ! review_plan "$plan_file" update; then
    die "Update canceled. No managed files were changed."
  fi

  # Only after actual update approval (never review-only or canceled). Offer
  # once to an existing user; do not silently turn on third-party lookups.
  local vaur_helper="$repo_dir/local/share/awtarchy/awtarchy-vaur.py"
  if (( ASSUME_YES == 0 )) && is_interactive &&
     [[ -f "$vaur_helper" && ! -L "$vaur_helper" &&
        ! -e "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -L "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" &&
        ! -e "$HOME_DIR/.local/state/awtarchy/vaur-advisory.disabled" &&
        ! -L "$HOME_DIR/.local/state/awtarchy/vaur-advisory.disabled" ]]; then
    run_target /usr/bin/python3 -I -B "$vaur_helper" offer-existing || {
      local offer_rc=$?
      (( offer_rc != 130 )) || return 130
      warn "VAUR preference could not be recorded. Local aur-scanner remains mandatory."
    }
  fi

  local umbriel_migration_rc=0
  maybe_migrate_umbriel_stable_before_config "$repo_dir" "$source_label" "$archive_revision" || umbriel_migration_rc=$?
  (( umbriel_migration_rc == 0 )) || return "$umbriel_migration_rc"
  maybe_upgrade_hyprland_before_config "$repo_dir"

  # Hyprland auto-reloads its Lua configuration when the file changes.
  # Even if we skip explicit hyprctl reload, applying new configs to an old
  # running compositor is unsafe after a package upgrade. Leave every
  # managed config untouched until the next login, then retry the update.
  if [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] && hyprland_session_needs_restart; then
    warn "Managed Awtarchy config changes are deferred because the running Hyprland session does not match the installed version."
    stage_hyprland_resume_update "$tag"
    warn "Log out of Hyprland and log back in. If the one-time startup hook is installed, Foot opens the pending update; otherwise run 'awtarchy update' manually."
    warn_hyprland_session_restart
    return 21
  fi

  log "Update approved. Preparing required dependencies..."
  local vaur_awtwall_checked=0 vaur_ripdrag_checked=0
  local -a vaur_required=()
  if [[ -e "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" || -L "$HOME_DIR/.local/state/awtarchy/vaur-advisory.enabled" ]]; then
    local requirement installed minimum comparison
    if requirement="$(awtwall_target_requirement "$repo_dir")" &&
       installed="$(pacman -Q awtwall 2>/dev/null)" &&
       [[ "$installed" =~ ^awtwall[[:space:]]+([^[:space:]]+)$ ]]; then
      installed="${BASH_REMATCH[1]}"
      IFS=$'\t' read -r minimum _ <<<"$requirement"
      comparison="$(vercmp "$installed" "$minimum")" || comparison=""
      if [[ "$comparison" == -1 ]]; then
        vaur_required+=(awtwall)
        vaur_awtwall_checked=1
      fi
    fi
    if target_requires_yazi_ripdrag "$target_home" && ! aur_selected_package_installed ripdrag; then
      vaur_required+=(ripdrag)
      vaur_ripdrag_checked=1
    fi
    if (( ${#vaur_required[@]} )); then
      local -a vaur_flags=()
      if (( ASSUME_YES )); then vaur_flags+=(--noninteractive); fi
      run_target /usr/bin/python3 -I -B "$(dirname -- "${BASH_SOURCE[0]}")/awtarchy-vaur.py" gate "${vaur_flags[@]}" "${vaur_required[@]}" ||
        die "Required AUR dependency group deferred by VAUR advisory; no managed configs changed."
    fi
  fi
  ensure_awtwall_version_for_target "$repo_dir"
  ensure_yazi_application_for_target "$target_home"
  ensure_yazi_fd_dependency_for_target "$target_home"
  ensure_yazi_7zip_dependency_for_target "$target_home"
  ensure_yazi_ripdrag_dependency_for_target "$target_home"
  ensure_qalc_for_target "$target_home" \
    || die "Qalc is required for the new calculator shortcut; no managed files were changed."
  # #65: keep the shared Sway/Umbriel idle dependency present even after a
  # Sway removal with optional dependencies removed swayidle.
  ensure_swayidle_for_managed_profiles

  # Repair portable utility dependencies only for managed optional profiles
  # and only when the exact selected release ships the shared adapter.
  if [[ -f "$repo_dir/compositors/desktop-tools.py" && ! -L "$repo_dir/compositors/desktop-tools.py" ]] &&
     { { pacman -Qq sway >/dev/null 2>&1 &&
         [[ -f "$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json" &&
            ! -L "$HOME_DIR/.local/state/awtarchy/sway-managed-baseline.json" ]]; } ||
       { { pacman -Qq umbriel >/dev/null 2>&1 || pacman -Qq umbriel-git >/dev/null 2>&1; } &&
         [[ -f "$HOME_DIR/.local/state/awtarchy/umbriel-managed-baseline.json" &&
            ! -L "$HOME_DIR/.local/state/awtarchy/umbriel-managed-baseline.json" ]]; }; }; then
    local tool_pkg
    for tool_pkg in hyprpicker zbar wf-recorder ffmpeg gammastep; do
      pacman -Qq "$tool_pkg" >/dev/null 2>&1 && continue
      log "Installing managed desktop utility dependency: $tool_pkg"
      update_pacman_install_with_404_recovery root /usr/bin/pacman "$tool_pkg" ||
        die "Could not install $tool_pkg; no managed configurations changed."
      pacman -Qq "$tool_pkg" >/dev/null 2>&1 ||
        die "Desktop utility dependency installation could not be verified: $tool_pkg"
      record_managed_packages "$tool_pkg"
    done
  fi

  # Only an installed managed Umbriel profile using this new helper needs wtype.
  if [[ -f "$repo_dir/compositors/umbriel/mouse_modifier.py" &&
        ! -L "$repo_dir/compositors/umbriel/mouse_modifier.py" ]] &&
     { pacman -Qq umbriel-git >/dev/null 2>&1 || pacman -Qq umbriel >/dev/null 2>&1; } &&
     { [[ -f "$HOME_DIR/.local/state/awtarchy/umbriel-managed-baseline.json" &&
          ! -L "$HOME_DIR/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
       [[ -f "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json" &&
          ! -L "$HOME_DIR/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; } &&
     ! pacman -Qq wtype >/dev/null 2>&1; then
    log "Installing Umbriel mouse mode dependency: wtype"
    update_pacman_install_with_404_recovery root /usr/bin/pacman wtype ||
      die "Could not install wtype; no managed configurations changed."
    pacman -Qq wtype >/dev/null 2>&1 ||
      die "Umbriel mouse mode dependency installation could not be verified."
    record_managed_packages wtype
  fi

  # Repair existing managed Umbriel installations only when the selected
  # profile actually starts the graphical agent. Older tags remain unchanged.
  if [[ -f "$repo_dir/compositors/umbriel/session.sh" &&
        ! -L "$repo_dir/compositors/umbriel/session.sh" ]] &&
     grep -Fq 'command -v lxqt-policykit-agent' "$repo_dir/compositors/umbriel/session.sh" &&
     { pacman -Qq umbriel-git >/dev/null 2>&1 || pacman -Qq umbriel >/dev/null 2>&1; } &&
     { [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
       [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; } &&
     ! pacman -Qq lxqt-policykit >/dev/null 2>&1; then
    log "Installing Umbriel graphical authentication dependency: lxqt-policykit"
    update_pacman_install_with_404_recovery root /usr/bin/pacman lxqt-policykit ||
      die "Could not install lxqt-policykit; no managed configurations changed."
    pacman -Qq lxqt-policykit >/dev/null 2>&1 ||
      die "Umbriel graphical authentication dependency installation could not be verified."
    record_managed_packages lxqt-policykit
  fi

  log "Checking Awtarchy system integration..."
  if target_uses_direct_aur_scanner "$target_home"; then
    ensure_update_aur_scanner       || die "aur-scanner is required before replacing the AurGuard-era managed shell. No managed files were changed."
  fi

  if [[ ${AWTARCHY_TEST_SKIP_SCXCTL_HELPER_REPAIR:-0} != 1 ]]; then
    repair_scxctl_update_helper "$repo_dir"
    repair_update_privileged_helpers "$repo_dir"
    if (( IS_LAPTOP_NOW == 1 )); then
      reconcile_power_profile_backend "$repo_dir"
    fi
  fi
  if (( REVIEW_ONLY == 0 )); then
    cleanup_legacy_keyring_pam_stage "$repo_dir"
  fi
  log "Checking desktop update prerequisites..."
  ensure_quickshell_update_prerequisites
  log "Preparing package and rollback state..."
  migrate_cheese_to_snapshot_stage \
    "${repo_dir}/local/share/awtarchy/awtarchy-package-reconcile.sh" \
    "${repo_dir}/local/share/awtarchy/awtarchy-runtime.sh"
  snapshot_quickshell_update_legacy_paths

  log "Pausing Quickshell before managed files are replaced..."
  stop_quickshell_update_shell \
    || die "Could not stop Quickshell safely before updating managed files."
  log "Applying approved managed-file changes..."
  # Handle every failed row here, including validation and backup errors.
  apply_plan "$plan_file" || {
    rollback_quickshell_update
    die "Update failed and user files were rolled back."
  }

  # Preserve mode may keep a personalized Hyprland file unchanged even when
  # the GPU-specific cursor setting needs to change. Apply the same narrowly
  # scoped policy with normal update snapshots/backups before live validation.
  if ! apply_gpu_cursor_policy_to_preserved_hyprland "$gpu_cursor_helper"; then
    rollback_quickshell_update
    die "Could not apply the GPU cursor policy to preserved Hyprland settings; user files were rolled back."
  fi

  if ! migrate_legacy_foot_hyprland "$repo_dir" "$target_home"; then
    rollback_quickshell_update
    die "Could not migrate preserved Hyprland terminal shortcuts to Foot; user files were rolled back."
  fi

  if ! migrate_qalc_hyprland "$repo_dir" "$target_home"; then
    rollback_quickshell_update
    die "Could not migrate preserved Qalc calculator settings; user files were rolled back."
  fi

  if ! migrate_default_apps_hyprland "$repo_dir" "$target_home"; then
    rollback_quickshell_update
    die "Could not migrate preserved Default Applications settings; user files were rolled back."
  fi

  if ! migrate_opencode_hyprland "$repo_dir" "$target_home"; then
    rollback_quickshell_update
    die "Could not migrate preserved OpenCode settings; user files were rolled back."
  fi

  log "Refreshing Awtarchy PolicyKit integration..."
  if ! install_awtarchy_polkit_agent_runtime "$repo_dir"; then
    rollback_quickshell_update
    die "Could not install the root-owned Awtarchy PolicyKit authentication runtime."
  fi

  local polkit_migration_rc=0 polkit_activation_rc=0 polkit_remove_legacy_ready=0
  migrate_awtarchy_polkit_autostart || polkit_migration_rc=$?
  case "$polkit_migration_rc" in
    0)
      activate_awtarchy_polkit_agent || polkit_activation_rc=$?
      case "$polkit_activation_rc" in
        0)
          polkit_remove_legacy_ready=1
          ;;
        2)
          warn "No live Hyprland user session is available; the appropriate PolicyKit agent starts on the next graphical login."
          warn "Leaving polkit-gnome installed as a fallback until live activation is confirmed."
          ;;
        *)
          rollback_quickshell_update
          die "Awtarchy PolicyKit activation failed; polkit-gnome was restored and managed user files were rolled back."
          ;;
      esac
      ;;
    2)
      warn "Custom PolicyKit startup was detected; the Awtarchy runtime was installed but that custom startup was not replaced."
      ;;
    *)
      rollback_quickshell_update
      die "Could not migrate Hyprland PolicyKit startup; managed user files were rolled back."
      ;;
  esac

  log "Finalizing managed file permissions and desktop assets..."
  fix_managed_perms "$target_home"
  normalize_managed_executables "$HOME_DIR"
  refresh_cursor_assets

  log "Reloading Hyprland and validating the updated configuration..."
  if ! reload_quickshell_update_hyprland; then
    rollback_quickshell_update
    warn_hyprland_session_restart
    die "Hyprland reload failed. User files were rolled back."
  fi

  if ! validate_live; then
    rollback_quickshell_update
    warn_hyprland_session_restart
    die "Live validation failed. User files were rolled back."
  fi

  log "Restarting Quickshell..."
  if ! start_quickshell_update_shell; then
    rollback_quickshell_update
    die "Quickshell did not start successfully. User files were rolled back."
  fi

  local active_component_preview="" active_component_preview_status=0 preview_rc=0
  preview_active_component_update "$repo_dir" "${optional_reset_args[@]}" || preview_rc=$?
  if (( preview_rc != 0 )); then
    return "$preview_rc"
  fi

  if ! confirm_live_update_result; then
    return 20
  fi

  # Do not mutate hardware/package state until the user accepts the live config.
  log "Reconciling hardware and managed packages..."
  hardware_reconcile
  maybe_offer_mic_suppression_update
  configure_sunshine_awtarchy_hook_stage

  log "Cleaning retired managed shell state..."
  if ! remove_quickshell_update_legacy_files; then
    if [[ -n "$active_component_preview" ]]; then
      die "Accepted $active_component_preview desktop; primary legacy cleanup failed. Inspect backups and retry finalization."
    fi
    rollback_quickshell_update
    die "Legacy shell cleanup failed. User files were rolled back."
  fi

  persist_quickshell_hyprland_user_patch
  remove_quickshell_update_legacy_packages
  migrate_retired_hyprlock_stage "$repo_dir"
  migrate_screenshare_guard_hyprland_stage "$repo_dir" "$target_home"

  if (( polkit_remove_legacy_ready == 1 )); then
    remove_legacy_polkit_gnome_package
  fi

  log "Saving Awtarchy update state..."
  commit_baseline "$target_home" "$source_label" "$active_theme"
  if ! seed_user_yazi_custom_lua "$repo_dir/config/yazi/custom.lua"; then
    warn "Could not create the optional Yazi custom.lua starter; existing personal files were preserved."
  fi
  cleanup_retired_shared_default_apps "$repo_dir"
  write_hardware_state
  [[ -n "$active_theme" ]] && printf '%s\n' "$active_theme" >"$ACTIVE_THEME_FILE"
  if [[ -n "$source_revision" ]]; then
    write_version_stamp "$source_label" "$archive_revision" || die "Could not record the primary config revision; retry update after inspection."
    write_git_testing_state "$TESTING_BRANCH" "$source_revision" "$stable_predecessor"
  else
    clear_git_testing_state
    write_version_stamp "$source_label" "$archive_revision" || die "Could not record the primary config revision; retry update after inspection."
  fi
  write_audit "$source_label" "$active_theme"
  [[ "${EUID}" -eq 0 ]] && chown -R "${TARGET_USER}:${TARGET_USER}" "$STATE_DIR" 2>/dev/null || true

  local optional_update_failed=0 component_failed=0 phase
  # Inactive component updates run after the primary transaction commits.
  # The active component was already previewed and accepted above.
  if [[ -f "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" &&
        ! -L "${HOME_DIR}/.local/state/awtarchy/sway-managed-baseline.json" ]]; then
    component_failed=0
    if ! record_component_update sway pending "$source_label" "$archive_revision"; then
      warn "Cannot record Sway update attempt; leaving its files unchanged."
      optional_update_failed=1
    else
      if [[ -f "$repo_dir/compositors/sway/sync.py" &&
            ! -L "$repo_dir/compositors/sway/sync.py" ]]; then
        log "Updating separately managed Sway configuration from ${source_label}..."
        if [[ "$active_component_preview" == sway ]] && (( active_component_preview_status != 0 )); then
          component_failed=1
          warn "Accepted Sway desktop; activation bookkeeping requires review."
        elif [[ "$active_component_preview" != sway ]] &&
            ! run_target python3 "$repo_dir/compositors/sway/sync.py" apply --repo "$repo_dir" "${optional_reset_args[@]}" 9>&-; then
          component_failed=1
          warn "Sway config update did not finish; inspect its backups and retry."
          warn "A later Update configs can retry this Sway component; check the reported failure first."
        else
          # Previously handled by the separate Update Sway button. Both helpers
          # operate on the verified immutable release and refuse custom files.
          if [[ -f "$repo_dir/compositors/sway/session-wrapper-update.sh" &&
                ! -L "$repo_dir/compositors/sway/session-wrapper-update.sh" ]]; then
            run_target env "AWTARCHY_COMPOSITOR_RELEASE_SOURCE=$repo_dir" \
              bash "$repo_dir/compositors/sway/session-wrapper-update.sh" apply "$repo_dir" ||
              { component_failed=1; warn "Root-owned Sway launcher was not updated; review its ownership/customizations."; }
          fi
          if [[ -f "$repo_dir/compositors/sway/legacy-session-cleanup.sh" &&
                ! -L "$repo_dir/compositors/sway/legacy-session-cleanup.sh" ]]; then
            run_target bash "$repo_dir/compositors/sway/legacy-session-cleanup.sh" apply "$repo_dir" ||
              { component_failed=1; warn "Additional Sway Ly entry is customized or unrecognized; it was preserved."; }
          fi
        fi
      else
        component_failed=1
        warn "The selected release has no Sway updater. Existing Sway files were left unchanged."
      fi
      phase=current
      if (( component_failed )); then phase=review-required; optional_update_failed=1; fi
      if ! record_component_update sway "$phase" "$source_label" "$archive_revision"; then
        optional_update_failed=1
        warn "Could not finalize Sway component update status."
      fi
    fi
  fi

  # Umbriel shares the same release snapshot as Hyprland and Sway, but
  # owns a separate exact-hash manifest. Only Awtarchy-staged profiles
  # are updated; the active profile is previewed before acceptance, while
  # inactive profiles are staged here. Post-acceptance errors are independent.
  if { pacman -Qq umbriel-git >/dev/null 2>&1 ||
       pacman -Qq umbriel >/dev/null 2>&1; } &&
     { [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-managed-baseline.json" ]] ||
       [[ -f "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" &&
          ! -L "${HOME_DIR}/.local/state/awtarchy/umbriel-trial-baseline.json" ]]; }; then
    component_failed=0
    if ! record_component_update umbriel pending "$source_label" "$archive_revision"; then
      warn "Cannot record Umbriel update attempt; leaving its files unchanged."
      optional_update_failed=1
    else
      if [[ -f "$repo_dir/compositors/umbriel/sync.py" &&
            ! -L "$repo_dir/compositors/umbriel/sync.py" ]]; then
        log "Updating separately managed Umbriel configuration from ${source_label}..."
        if [[ "$active_component_preview" == umbriel ]] && (( active_component_preview_status != 0 )); then
          component_failed=1
          warn "Accepted Umbriel desktop; activation bookkeeping requires review."
        elif [[ "$active_component_preview" != umbriel ]] &&
            ! run_target env "HOME=${HOME_DIR}" "XDG_CONFIG_HOME=${HOME_DIR}/.config" \
            python3 "$repo_dir/compositors/umbriel/sync.py" apply --repo "$repo_dir" "${optional_reset_args[@]}" 9>&-; then
          component_failed=1
          warn "Umbriel config update did not finish; inspect its backups and retry."
          warn "A later Update configs can retry this Umbriel component after inspection."
        else
          if [[ "$active_component_preview" == umbriel ]]; then
            log "Umbriel profile updated and accepted in the current session."
          else
            log "Umbriel profile updated. New shell files take effect on next Umbriel login."
          fi
        fi
      else
        component_failed=1
        warn "The selected release has no Umbriel updater. Existing Umbriel files were left unchanged."
      fi
      phase=current
      if (( component_failed )); then phase=review-required; optional_update_failed=1; fi
      if ! record_component_update umbriel "$phase" "$source_label" "$archive_revision"; then
        optional_update_failed=1
        warn "Could not finalize Umbriel component update status."
      fi
    fi
  fi

  # Only after the approved live update is committed: preserve rollback
  # boundaries and avoid touching unrecognized/custom Fish configuration.
  local cachyos_fish_helper="${repo_dir}/local/share/awtarchy/cachyos-fish-greeting.py"
  if [[ -f "$cachyos_fish_helper" && ! -L "$cachyos_fish_helper" ]]; then
    run_target env "HOME=${HOME_DIR}" python3 "$cachyos_fish_helper" --home "$HOME_DIR" \
      || warn "Could not adjust CachyOS's stock Fish greeting; the existing shell config was preserved."
  fi

  # A preserved hyprland.lua may have intentionally won a three-way merge
  # conflict. Apply only the one-time, conflict-safe Hyprmoncfg integration;
  # never replace the user's file or take an already-owned shortcut.
  if [[ "$UPDATE_MODE" == "preserve" ]]; then
    hyprmoncfg_migrator="${HOME_DIR}/.config/hypr/scripts/hyprmoncfg_config_migrate.py"
    if [[ -f "$hyprmoncfg_migrator" ]]; then
      if command -v python3 >/dev/null 2>&1; then
        run_target env \
          "HOME=${HOME_DIR}" \
          "HYPRLAND_CONFIG=${HOME_DIR}/.config/hypr/hyprland.lua" \
          python3 "$hyprmoncfg_migrator" \
          || warn "Hyprmoncfg integration could not be added to the preserved hyprland.lua; local configuration was left intact."
      else
        warn "python3 is unavailable; skipped preserved Hyprmoncfg config migration."
      fi
    fi
  fi

  local legacy_yazi_clipboard="${HOME_DIR}/.config/yazi/plugins/clipboard.yazi"
  if is_legacy_yazi_clipboard_plugin "$legacy_yazi_clipboard"; then
    log "Removing deprecated Awtarchy Yazi clipboard plugin..."
    run_target rm -rf -- "$legacy_yazi_clipboard" \
      || warn "Could not remove deprecated Yazi clipboard plugin: ${legacy_yazi_clipboard}"
  elif [[ -e "$legacy_yazi_clipboard" ]]; then
    warn "A custom Yazi clipboard.yazi plugin remains at ${legacy_yazi_clipboard}; Awtarchy left it untouched."
  fi

  if [[ -f "${HOME_DIR}/.config/yazi/package.toml" ]]; then
    if run_target sh -c 'command -v ya >/dev/null 2>&1'; then
      log "Installing Yazi plugins..."
      run_target env "XDG_CONFIG_HOME=${HOME_DIR}/.config" ya pkg install \
        || warn "Could not install Yazi plugins automatically. Run 'ya pkg install' after the update."
    else
      warn "Yazi package helper 'ya' is unavailable; run 'ya pkg install' after installing Yazi."
    fi
  fi

  reload_quickshell_update_hyprland || true
  reapply_active_compositor_theme_after_update
  reapply_cursor_theme_after_update
  restart_hypridle_after_update
  if (( ${#BACKUPS[@]} )); then
    warn "Backups created:"
    printf '  %s\n' "${BACKUPS[@]}"
  else
    log "No persistent backups were required."
  fi

  log "Changed: ${#CHANGED[@]}, preserved: ${#PRESERVED[@]}, merged: ${#MERGED[@]}, removed: ${#REMOVED[@]}"
  if (( yazi_config_changed == 1 )); then
    log "Yazi configuration was updated. Restart any open Yazi sessions to load the new configuration."
  fi
  log "Audit log: ${AUDIT_LOG}"
  warn_hyprland_session_restart
  if (( optional_update_failed )); then
    warn "Primary config committed; one or more optional compositor updates require review."
    warn "Retry Update configs after inspecting the component status. No global rollback was performed."
    return 1
  fi
  log "Done."
}

main "$@"
}

update_backup_cleaner_main() {
set -Eeuo pipefail
umask 022

SCRIPT_NAME="update-backup-cleaner.sh"
LOG_PREFIX="[${SCRIPT_NAME}]"

log()  { printf '%s %s\n'  "$LOG_PREFIX" "$*"; }
warn() { printf '%s WARN: %s\n' "$LOG_PREFIX" "$*" >&2; }
die()  { printf '%s ERROR: %s\n' "$LOG_PREFIX" "$*" >&2; exit 1; }

need_cmd() { command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"; }

usage() {
  cat <<'EOF'
Usage:
  awtarchy clean-backups [options]

IMPORTANT:
  - Do NOT run with sudo. This scans backups under your home directory.

Default (interactive TTY):
  - Scans common awtarchy-managed paths under $HOME for:
      *.backup
      *.backup.YYYYMMDD-HHMMSS
      *.backup-YYYYMMDD-HHMMSS-ffffff (Sway/Umbriel managed paths)
  - Includes top-level backup files in ~/.local/state/awtarchy
  - Does not scan nested Awtarchy state snapshots or transaction journals
  - Shows a paged list (default 20 items/page)
  - Press a number to toggle KEEP immediately (no Enter)
  - Press [D] to delete everything NOT marked KEEP

Options:
  --dry-run              Print full list and exit (no menu, no deletes)
  --yes                  Delete ALL matches without prompts (ignores KEEP UI)
  --older-than <days>    Only match files with mtime strictly greater than <days> (integer)
  --archive <tar.gz>     Create a tar.gz archive (relative to $HOME if not absolute)
  --help                 Show help

Paging config:
  - Default page size: 20
  - Change via:
      AWTARCHY_BACKUP_CLEAN_PAGE_SIZE_DEFAULT=40 awtarchy clean-backups
    or press [G] in the menu (saved in ~/.config/awtarchy/backup_clean_page_size)

Examples:
  awtarchy clean-backups
  awtarchy clean-backups --dry-run
EOF
}

# Refuse sudo/root: this script is designed to run as the user who owns the backups.
if [[ "${EUID}" -eq 0 ]]; then
  die "Do not run this with sudo. Run as your normal user.
Example:
  awtarchy clean-backups"
fi

# --- args ---
DRY_RUN=0
YES=0
OLDER_THAN=""
ARCHIVE=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run) DRY_RUN=1; shift ;;
    --yes) YES=1; shift ;;
    --older-than)
      OLDER_THAN="${2:-}"
      [[ "$OLDER_THAN" =~ ^[0-9]+$ ]] || die "--older-than expects an integer days value"
      shift 2
      ;;
    --archive)
      ARCHIVE="${2:-}"
      [[ -n "$ARCHIVE" ]] || die "Missing value for --archive"
      shift 2
      ;;
    --help|-h) usage; exit 0 ;;
    *) die "Unknown arg: $1 (use --help)" ;;
  esac
done

need_cmd find
need_cmd stat
need_cmd rm
need_cmd sort
need_cmd mktemp
need_cmd head
need_cmd tr
if [[ -n "$ARCHIVE" ]]; then
  need_cmd tar
fi

HOME_DIR="${HOME:-}"
[[ -n "$HOME_DIR" && -d "$HOME_DIR" ]] || die "\$HOME is not set to a valid directory"

# If archive is not absolute, treat it as under $HOME.
if [[ -n "$ARCHIVE" && "$ARCHIVE" != /* ]]; then
  ARCHIVE="${HOME_DIR}/${ARCHIVE}"
fi

# Match both historical shell and current compositor atomic-write formats.
regex_stamp='.*\.backup\.[0-9]{8}-[0-9]{6}$'
regex_component_stamp='.*\.backup-[0-9]{8}-[0-9]{6}-[0-9]{6}$'

# Default roots (all under $HOME):
ROOTS=(
  "${HOME_DIR}"
  "${HOME_DIR}/.config"
  "${HOME_DIR}/.local/share"
  "${HOME_DIR}/Pictures"
)

# Restrict the additional compositor timestamp format to known managed
# locations. In particular, do not expand the scan to ~/.local/bin or
# recursively enter updater state (baselines, journals and test snapshots).
COMPONENT_BACKUP_ROOTS=(
  ".config/sway"
  ".config/umbriel"
  ".config/quickshell/awtarchy-sway"
  ".config/quickshell/awtarchy-umbriel"
  ".config/xdg-desktop-portal-wlr"
)

mtime_args=()
if [[ -n "$OLDER_THAN" ]]; then
  mtime_args+=(-mtime "+${OLDER_THAN}")
fi

safe_backup_root() {
  local path="$HOME_DIR/$1"
  while [[ "$path" != "$HOME_DIR" ]]; do
    [[ -d "$path" && ! -L "$path" ]] || return 1
    path="${path%/*}"
  done
}

collect_backups() {
  local r
  local -a roots=()
  for r in "${ROOTS[@]}"; do
    [[ -e "$r" ]] || continue
    roots+=("$r")
  done
  (( ${#roots[@]} > 0 )) || return 0

  # Top-level in $HOME (dotfile backups like ~/.bashrc.backup)
  find "$HOME_DIR" -regextype posix-extended -maxdepth 1 -type f "${mtime_args[@]}" \
    \( -name '*.backup' -o -regex "$regex_stamp" \) \
    -print0 2>/dev/null || true

  # Existing historical scan scope.
  for r in "${roots[@]}"; do
    [[ "$r" == "$HOME_DIR" ]] && continue
    find "$r" -regextype posix-extended -type f "${mtime_args[@]}" \
      \( -name '*.backup' -o -regex "$regex_stamp" \) \
      -print0 2>/dev/null || true
  done

  for r in "${COMPONENT_BACKUP_ROOTS[@]}"; do
    safe_backup_root "$r" || continue
    find "$HOME_DIR/$r" -regextype posix-extended -type f "${mtime_args[@]}" \
      -regex "$regex_component_stamp" -print0 2>/dev/null || true
  done

  # Only top-level state backups; never recurse into transaction/recovery data.
  r=".local/state/awtarchy"
  if safe_backup_root "$r"; then
    find "$HOME_DIR/$r" -regextype posix-extended -maxdepth 1 -type f "${mtime_args[@]}" \
      \( -name '*.backup' -o -regex "$regex_stamp" -o -regex "$regex_component_stamp" \) \
      -print0 2>/dev/null || true
  fi
}

dedupe_and_sort() {
  local line
  while IFS= read -r -d '' line; do
    # The paged UI is line-oriented. Never split an unusual pathname into
    # multiple deletion targets or present an ambiguous candidate.
    if [[ "$line" == *$'\n'* || "$line" == *$'\r'* ]]; then
      warn "Skipping backup with a newline or carriage return in its path."
      continue
    fi
    printf '%s\n' "$line"
  done | LC_ALL=C sort -u
}

bytes_total_for_list() {
  local -a arr=("$@")
  local f sz
  local total=0
  for f in "${arr[@]}"; do
    sz="$(stat -c '%s' -- "$f" 2>/dev/null || printf '0')"
    [[ "$sz" =~ ^[0-9]+$ ]] && total=$((total + sz))
  done
  printf '%s\n' "$total"
}

print_full_list() {
  local -a arr=("$@")
  local bytes
  bytes="$(bytes_total_for_list "${arr[@]}")"
  log "Matches: ${#arr[@]}"
  log "Total size: ${bytes} bytes"
  log "Files:"
  local i
  for i in "${!arr[@]}"; do
    printf '  [%d] %s\n' "$((i+1))" "${arr[$i]}"
  done
}

make_archive_for_delete_list() {
  local archive_path="$1"
  shift
  local -a del_list=("$@")

  [[ -n "$archive_path" ]] || return 0
  (( ${#del_list[@]} > 0 )) || return 0

  local rel_tmp
  rel_tmp="$(mktemp)"
  : >"$rel_tmp"

  local f rel
  for f in "${del_list[@]}"; do
    case "$f" in
      "$HOME_DIR"/*)
        rel="${f#"$HOME_DIR"/}"
        printf '%s\0' "$rel" >>"$rel_tmp"
        ;;
      *)
        warn "Skipping (not under \$HOME, will not archive): $f"
        ;;
    esac
  done

  mkdir -p -- "$(dirname -- "$archive_path")"
  log "Creating archive: $archive_path"
  tar -C "$HOME_DIR" --null -T "$rel_tmp" -czf "$archive_path"
  rm -f -- "$rel_tmp" 2>/dev/null || true
}

delete_files_verified() {
  local -a del_list=("$@")
  local removed=0 failed=0 skipped=0 f existed=0
  for f in "${del_list[@]}"; do
    existed=0
    [[ -e "$f" ]] && existed=1
    rm -f -- "$f" 2>/dev/null || true

    if (( existed == 0 )); then
      ((skipped++)) || true
      continue
    fi

    if [[ ! -e "$f" ]]; then
      ((removed++)) || true
    else
      ((failed++)) || true
      warn "Failed to delete (still exists): $f"
    fi
  done

  log "Removed: ${removed}"
  (( skipped > 0 )) && log "Skipped (already gone): ${skipped}"
  if (( failed > 0 )); then
    warn "Failed: ${failed}"
    return 2
  fi
  return 0
}

clear_screen() {
  if command -v clear >/dev/null 2>&1; then
    clear
  else
    printf '\033[H\033[2J'
  fi
}

# --- gather files ---
mapfile -t ALL_FILES < <(collect_backups | dedupe_and_sort)

if (( ${#ALL_FILES[@]} == 0 )); then
  log "No backup files found in awtarchy-managed paths."
  exit 0
fi

if [[ ! -t 0 ]] && (( DRY_RUN == 0 && YES == 0 )); then
  warn "Non-interactive stdin. Showing list only. Use --yes to delete."
  print_full_list "${ALL_FILES[@]}"
  exit 0
fi

if (( DRY_RUN == 1 )); then
  print_full_list "${ALL_FILES[@]}"
  exit 0
fi

if (( YES == 1 )); then
  [[ -n "$ARCHIVE" ]] && make_archive_for_delete_list "$ARCHIVE" "${ALL_FILES[@]}"
  delete_files_verified "${ALL_FILES[@]}"
  exit $?
fi

# --- interactive paged UI ---
CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME_DIR/.config}/awtarchy"
PAGE_SIZE_DEFAULT="${AWTARCHY_BACKUP_CLEAN_PAGE_SIZE_DEFAULT:-20}"
PAGE_SIZE_MAX="${AWTARCHY_BACKUP_CLEAN_PAGE_SIZE_MAX:-200}"
PAGE_SIZE_FILE="${AWTARCHY_BACKUP_CLEAN_PAGE_SIZE_FILE:-$CONFIG_DIR/backup_clean_page_size}"

get_page_size() {
  local def="$PAGE_SIZE_DEFAULT"
  local max="$PAGE_SIZE_MAX"
  local v=""
  if [[ -r "$PAGE_SIZE_FILE" ]]; then
    v="$(head -n1 "$PAGE_SIZE_FILE" 2>/dev/null | tr -d '\r' || true)"
  fi
  if [[ "$v" =~ ^[0-9]+$ ]] && (( v >= 5 && v <= max )); then
    printf '%s\n' "$v"
    return 0
  fi
  if [[ "$def" =~ ^[0-9]+$ ]] && (( def >= 5 && def <= max )); then
    printf '%s\n' "$def"
  else
    printf '%s\n' "20"
  fi
}

save_page_size() {
  local n="${1:-}"
  [[ "$n" =~ ^[0-9]+$ ]] || return 1
  (( n >= 5 && n <= PAGE_SIZE_MAX )) || return 1
  mkdir -p "$CONFIG_DIR"
  printf '%s\n' "$n" >"$PAGE_SIZE_FILE"
}

declare -A KEEP=()
FILTER=""
page_size="$(get_page_size)"
page=0

build_view() {
  local f q
  if [[ -z "$FILTER" ]]; then
    printf '%s\n' "${ALL_FILES[@]}"
    return 0
  fi
  q="${FILTER,,}"
  for f in "${ALL_FILES[@]}"; do
    [[ "${f,,}" == *"$q"* ]] && printf '%s\n' "$f"
  done
}

prompt_set_page_size() {
  local cur="$1"
  local input
  while :; do
    printf '%s Page size [%s] (5-%s, q=cancel): ' "$LOG_PREFIX" "$cur" "$PAGE_SIZE_MAX"
    read -r input || exit 1
    [[ "${input,,}" == "q" ]] && return 0
    [[ -z "$input" ]] && return 0
    if ! save_page_size "$input"; then
      printf '%s Invalid page size.\n' "$LOG_PREFIX"
      continue
    fi
    page_size="$input"
    printf '%s Saved page size: %s\n' "$LOG_PREFIX" "$page_size"
    return 0
  done
}

prompt_find() {
  local input
  printf '%s Find (substring, empty clears): ' "$LOG_PREFIX"
  read -r input || exit 1
  FILTER="$input"
  page=0
}

toggle_keep_by_local_index() {
  local local_sel="$1"
  local start="$2"
  shift 2
  local -a view=("$@")
  local idx=$(( start + local_sel - 1 ))
  (( idx < 0 || idx >= ${#view[@]} )) && return 1
  local f="${view[$idx]}"
  if [[ -n "${KEEP[$f]:-}" ]]; then
    unset 'KEEP[$f]'
  else
    KEEP["$f"]=1
  fi
}

confirm_delete() {
  local del_count="$1"
  local keep_count="$2"
  local ans
  printf '%s Delete %s files (keeping %s)? [y/N]: ' "$LOG_PREFIX" "$del_count" "$keep_count"
  read -r ans || exit 1
  [[ "$ans" == "y" || "$ans" == "Y" ]]
}

PENDING_KEY=""

read_key() {
  local ch=""
  if [[ -n "$PENDING_KEY" ]]; then
    ch="$PENDING_KEY"
    PENDING_KEY=""
    printf '%s' "$ch"
    return 0
  fi
  IFS= read -rsn1 ch || exit 1
  printf '%s' "$ch"
}

read_number_no_enter() {
  local sel="$1"
  local max="$2"
  local next=""
  local prefix

  prefix="$sel"
  if (( prefix * 10 > max )); then
    printf '%s' "$sel"
    return 0
  fi

  if IFS= read -rsn1 -t 0.12 next; then
    if [[ "$next" =~ ^[0-9]$ ]]; then
      sel+="$next"
      prefix="$sel"
      if (( prefix * 10 <= max )); then
        next=""
        if IFS= read -rsn1 -t 0.12 next; then
          if [[ "$next" =~ ^[0-9]$ ]]; then
            sel+="$next"
          else
            PENDING_KEY="$next"
          fi
        fi
      fi
    else
      PENDING_KEY="$next"
    fi
  fi

  printf '%s' "$sel"
}

quit_clean() {
  clear_screen
  exit 0
}

while :; do
  mapfile -t VIEW_FILES < <(build_view)

  total="${#VIEW_FILES[@]}"
  pages=$(( (total + page_size - 1) / page_size ))
  (( pages < 1 )) && pages=1
  (( page < 0 )) && page=0
  if (( page >= pages )); then
    page=$(( pages - 1 ))
  fi

  start=$(( page * page_size ))
  end=$(( start + page_size ))
  (( end > total )) && end=$total
  on_page=$(( end - start ))

  clear_screen
  printf '%s Backup files\n' "$LOG_PREFIX"

  if (( total == 0 )); then
    echo "No matches."
    echo
  else
    printf 'Page %d/%d, %d-%d of %d, size %d\n\n' \
      "$((page + 1))" "$pages" "$((start + 1))" "$end" "$total" "$page_size"

    i="$start"
    local_i=1
    while (( i < end )); do
      f="${VIEW_FILES[$i]}"
      if [[ -n "${KEEP[$f]:-}" ]]; then
        mark="[KEEP]"
      else
        mark="[    ]"
      fi
      printf '  [%d] %s %s\n' "$local_i" "$mark" "$f"
      ((i++)) || true
      ((local_i++)) || true
    done
    echo
  fi

  echo "  [N]Next [P]Prev [G]Page [F]Find"
  echo "  [D]Delete [Q]Quit"
  echo

  if (( on_page > 0 )); then
    printf 'Select 1-%d or key: ' "$on_page"
  else
    printf 'Key: '
  fi

  ch="$(read_key)"

  case "$ch" in
    $'\r'|$'\n') ;;
    [qQ]) quit_clean ;;
    [nN])
      if (( page + 1 < pages )); then
        page=$((page + 1))
      fi
      ;;
    [pP])
      if (( page > 0 )); then
        page=$((page - 1))
      fi
      ;;
    [gG])
      echo
      prompt_set_page_size "$page_size"
      page=0
      ;;
    [fF])
      echo
      prompt_find
      ;;
    [dD])
      declare -a DEL_LIST=()
      keep_count=0

      for f in "${ALL_FILES[@]}"; do
        if [[ -n "${KEEP[$f]:-}" ]]; then
          ((keep_count++)) || true
        else
          DEL_LIST+=("$f")
        fi
      done

      del_count="${#DEL_LIST[@]}"

      echo
      if (( del_count == 0 )); then
        log "Nothing to delete (everything is KEEP)."
        printf '%s Press any key...' "$LOG_PREFIX"
        IFS= read -rsn1 _ || true
        continue
      fi

      if ! confirm_delete "$del_count" "$keep_count"; then
        continue
      fi

      [[ -n "$ARCHIVE" ]] && make_archive_for_delete_list "$ARCHIVE" "${DEL_LIST[@]}"

      delete_files_verified "${DEL_LIST[@]}"
      exit $?
      ;;
    [0-9])
      if (( on_page == 0 )); then
        continue
      fi
      [[ "$ch" == "0" ]] && continue

      sel="$(read_number_no_enter "$ch" "$on_page")"
      [[ "$sel" =~ ^[0-9]+$ ]] || continue
      if (( sel < 1 || sel > on_page )); then
        continue
      fi
      toggle_keep_by_local_index "$sel" "$start" "${VIEW_FILES[@]}" || true
      ;;
    *) ;;
  esac
done
}

troubleshoot_main() {
  local command_name="awtarchy"
  local target_user="" target_home="" state_root="" log_dir="" report="" timestamp=""
  local hypr_file="" baseline_hypr="" binds_json="" clients_json="" path="" pkg="" unit="" f=""
  local -a recent_logs=()

  if [[ "${EUID}" -eq 0 && -n "${SUDO_USER:-}" && "${SUDO_USER}" != root ]]; then
    target_user="$SUDO_USER"
    target_home="$(getent passwd "$target_user" 2>/dev/null | cut -d: -f6 || true)"
  else
    target_user="${USER:-$(id -un 2>/dev/null || printf unknown)}"
    target_home="${HOME:-}"
  fi
  if [[ -z "$target_home" || ! -d "$target_home" ]]; then
    target_home="$(getent passwd "$target_user" 2>/dev/null | cut -d: -f6 || true)"
  fi
  [[ -n "$target_home" && -d "$target_home" ]] \
    || die "Could not determine the user home directory for troubleshooting."

  state_root="${target_home}/.local/state"
  log_dir="${state_root}/awtarchy/logs"
  timestamp="$(date +%Y%m%d-%H%M%S)"
  umask 077
  mkdir -p -- "$log_dir"
  report="${log_dir}/troubleshoot-${timestamp}.log"
  hypr_file="${target_home}/.config/hypr/hyprland.lua"
  baseline_hypr="${state_root}/awtarchy/baseline/home/.config/hypr/hyprland.lua"

  diag_section() {
    printf '\n================ %s ================\n' "$1"
  }

  diag_timeout() {
    if command -v timeout >/dev/null 2>&1; then
      timeout 5 "$@"
    else
      "$@"
    fi
  }

  diag_hash() {
    local candidate="$1"
    if [[ -f "$candidate" ]]; then
      printf '%s  %s\n' "$(sha256sum "$candidate" 2>/dev/null | awk '{print $1}')" "$candidate"
    elif [[ -L "$candidate" ]]; then
      printf 'SYMLINK %s -> %s\n' "$candidate" "$(readlink "$candidate" 2>/dev/null || true)"
    else
      printf 'MISSING %s\n' "$candidate"
    fi
  }

  diag_script() {
    local candidate="$1"
    printf '%-48s ' "${candidate#"${target_home}/"}"
    if [[ -x "$candidate" ]]; then
      printf 'EXECUTABLE'
    elif [[ -e "$candidate" ]]; then
      printf 'PRESENT-NOT-EXECUTABLE'
    else
      printf 'MISSING\n'
      return 0
    fi
    if [[ -f "$candidate" ]]; then
      if bash -n "$candidate" >/dev/null 2>&1; then
        printf ' bash-n=OK'
      else
        printf ' bash-n=FAIL'
      fi
      printf ' sha256=%s' "$(sha256sum "$candidate" 2>/dev/null | awk '{print $1}')"
    fi
    printf '\n'
  }

  {
    printf 'Awtarchy troubleshooting report\n'
    printf 'command=%s\n' "$command_name"
    printf 'generated_at=%s\n' "$(date -Iseconds)"
    printf 'target_user=%s\n' "$target_user"
    printf 'target_home=%s\n' "$target_home"
    printf 'read_only_checks=yes\n'

    diag_section "SYSTEM"
    uname -a 2>&1 || true
    [[ -r /etc/os-release ]] && cat /etc/os-release || true
    printf '\n--- CPU ---\n'
    diag_timeout lscpu 2>&1 | grep -E '^(Architecture|CPU\(s\)|Model name|Vendor ID):' || true
    printf '\n--- DISPLAY CONTROLLERS ---\n'
    diag_timeout lspci -nn 2>&1 | grep -Ei 'VGA compatible controller|3D controller|Display controller|2D controller' || true

    diag_section "COMMANDS AND LOCAL VERSION STATE"
    path="$(command -v awtarchy 2>/dev/null || true)"
    printf 'awtarchy=%s\n' "${path:-MISSING}"
    [[ -n "$path" ]] && diag_hash "$path"
    for f in \
      "${state_root}/awtarchy/command-version" \
      "${state_root}/awtarchy/config-version" \
      "${state_root}/awtarchy/git-testing" \
      "${state_root}/awtarchy/hardware-state" \
      "${state_root}/awtarchy/active-theme"
    do
      printf '\n--- %s ---\n' "$f"
      if [[ -r "$f" ]]; then cat "$f"; else printf 'MISSING\n'; fi
    done
    printf '\n--- installed runtimes ---\n'
    diag_hash "${target_home}/.local/share/awtarchy/awtarchy-runtime.sh"
    printf '\n--- managed package ledger ---\n'
    if [[ -r /var/lib/awtarchy/managed-packages ]]; then
      cat /var/lib/awtarchy/managed-packages
    else
      printf 'MISSING OR UNREADABLE\n'
    fi

    diag_section "RELEVANT PACKAGES"
    if command -v pacman >/dev/null 2>&1; then
      for pkg in \
        hyprland hyprland-qt-support quickshell upower playerctl \
        waybar waybar-git fuzzel wlogout mako wofi \
        network-manager-applet blueman \
        tlp tlp-pd power-profiles-daemon \
        jq python
      do
        pacman -Q "$pkg" 2>/dev/null || printf '%-30s MISSING\n' "$pkg"
      done
    else
      printf 'pacman is unavailable\n'
    fi

    diag_section "SERVICES"
    if command -v systemctl >/dev/null 2>&1; then
      for unit in tlp.service tlp-pd.service power-profiles-daemon.service; do
        printf '%-34s enabled=' "$unit"
        diag_timeout systemctl is-enabled "$unit" 2>/dev/null || printf 'not-found'
        printf ' active='
        diag_timeout systemctl is-active "$unit" 2>/dev/null || printf 'inactive/not-found'
        printf '\n'
      done
      printf '\n--- failed system units ---\n'
      diag_timeout systemctl --failed --no-pager --full 2>&1 || true
      printf '\n--- failed user units ---\n'
      diag_timeout systemctl --user --failed --no-pager --full 2>&1 || true
      printf '\n--- relevant user units ---\n'
      diag_timeout systemctl --user list-units --all --no-pager --full 2>&1 \
        | grep -Ei 'awtarchy|quick|hypr|waybar|mako|wlogout|fuzzel' || true
      printf '\n--- user timers ---\n'
      diag_timeout systemctl --user list-timers --all --no-pager --full 2>&1 || true
    else
      printf 'systemctl is unavailable\n'
    fi

    diag_section "HYPRLAND"
    if command -v hyprctl >/dev/null 2>&1; then
      printf '%s\n' '--- version ---'
      diag_timeout hyprctl version 2>&1 || true
      printf '%s\n' '--- config errors ---'
      diag_timeout hyprctl configerrors 2>&1 || true
      printf '%s\n' '--- monitors ---'
      diag_timeout hyprctl monitors -j 2>&1 || true
    else
      printf 'hyprctl is unavailable\n'
    fi

    printf '\n--- live hyprland.lua ---\n'
    diag_hash "$hypr_file"
    if [[ -r "$hypr_file" ]]; then
      if command -v lua >/dev/null 2>&1; then
        if AWTARCHY_LUA_VALIDATE_FILE="$hypr_file" lua -e 'local p=assert(os.getenv("AWTARCHY_LUA_VALIDATE_FILE")); assert(loadfile(p))' >/dev/null 2>&1; then
          printf 'lua_syntax=OK\n'
        else
          printf 'lua_syntax=FAIL\n'
        fi
      else
        printf 'lua_syntax=NOT_CHECKED(lua missing)\n'
      fi
      grep -nE -C 3 \
        'quickshell|waybar|mako|wlogout|fuzzel|hypr_quicksettings|nm-applet|blueman-applet|local (app_launcher|wlogout|power_menu|hypr_quicksettings|waybar_|bar_|mako_dismiss|notification_dismiss|clipboard_history)|SUPER \+ P|SUPER \+ SPACE|SUPER \+ ALT \+ B|SUPER \+ CTRL \+ B|SUPER \+ ALT \+ backspace' \
        "$hypr_file" 2>/dev/null || true
    fi

    printf '\n--- saved baseline hyprland.lua ---\n'
    diag_hash "$baseline_hypr"
    if [[ -r "$baseline_hypr" ]]; then
      grep -nE -C 3 \
        'quickshell|waybar|mako|wlogout|fuzzel|hypr_quicksettings|nm-applet|blueman-applet|SUPER \+ P|SUPER \+ SPACE|SUPER \+ ALT \+ B|SUPER \+ CTRL \+ B|SUPER \+ ALT \+ backspace' \
        "$baseline_hypr" 2>/dev/null || true
    fi
    printf '\n--- baseline metadata ---\n'
    [[ -r "${state_root}/awtarchy/baseline/metadata" ]] \
      && cat "${state_root}/awtarchy/baseline/metadata" \
      || printf 'MISSING\n'
    printf '\n--- baseline manifest summary ---\n'
    if [[ -r "${state_root}/awtarchy/baseline/manifest.paths" ]]; then
      printf 'entries=%s\n' "$(wc -l <"${state_root}/awtarchy/baseline/manifest.paths")"
      grep -E 'hyprland\.lua|quickshell|waybar|mako|wlogout|fuzzel|hypr_quicksettings' \
        "${state_root}/awtarchy/baseline/manifest.paths" 2>/dev/null || true
    else
      printf 'MISSING\n'
    fi

    diag_section "LOADED SHELL BINDS"
    if command -v hyprctl >/dev/null 2>&1; then
      binds_json="$(diag_timeout hyprctl binds -j 2>/dev/null || true)"
      if [[ -n "$binds_json" ]] && command -v jq >/dev/null 2>&1; then
        printf '%s\n' "$binds_json" | jq '
          .[]
          | select(
              ((.key // "" | ascii_upcase) == "P")
              or ((.arg // "") | test("quick|waybar|mako|wlogout|fuzzel|awtarchy"; "i"))
            )
        ' 2>/dev/null || true
      else
        printf '%s\n' "${binds_json:-unavailable}"
      fi
    else
      printf 'hyprctl is unavailable\n'
    fi

    diag_section "CURRENT QUICKSHELL HELPERS"
    for f in \
      quickshell.sh \
      quickshell_launcher.sh \
      quickshell_power_menu.sh \
      quickshell_quick_settings_toggle.sh \
      quickshell_clipboard_toggle.sh \
      quickshell_notification_dismiss.sh \
      quickshell_bar_toggle.sh \
      quickshell_bar_flip.sh \
      quickshell_bar_rotate.sh \
      quickshell_resume_recover.sh \
      hypr_quicksettings.sh \
      hypr_quicksettings_core.sh
    do
      diag_script "${target_home}/.config/hypr/scripts/${f}"
    done

    diag_section "RETIRED SHELL HELPER STATUS"
    for f in \
      waybar.sh waybar_ready_sound.sh waybar_toggle.sh waybar_flip.sh waybar_rotate.sh \
      fuzzel_toggle.sh wlogout_toggle.sh mako_dismiss.sh cliphist-fuzzel.sh cliphist-wofi.sh
    do
      diag_script "${target_home}/.config/hypr/scripts/${f}"
    done
    printf '\n--- legacy desktop entry ---\n'
    diag_hash "${target_home}/.local/share/applications/hypr_quicksettings.desktop"
    if [[ -r "${target_home}/.local/share/applications/hypr_quicksettings.desktop" ]]; then
      cat "${target_home}/.local/share/applications/hypr_quicksettings.desktop"
    fi

    diag_section "QUICKSHELL CONFIG HASHES"
    if [[ -d "${target_home}/.config/quickshell/awtarchy" ]]; then
      find "${target_home}/.config/quickshell/awtarchy" -maxdepth 1 -type f -print0 2>/dev/null \
        | sort -z \
        | xargs -0 -r sha256sum 2>/dev/null || true
    else
      printf 'MISSING %s\n' "${target_home}/.config/quickshell/awtarchy"
    fi

    diag_section "RUNNING SHELL PROCESSES"
    ps -eo pid,ppid,lstart,etime,args 2>/dev/null \
      | grep -Ei '(^|[ /])(qs|quickshell|waybar|mako|wlogout|fuzzel)([ /]|$)|hypr_quicksettings|nm-applet|blueman' \
      | grep -vE 'grep -Ei|troubleshoot' || true

    diag_section "RELEVANT HYPRLAND CLIENTS"
    if command -v hyprctl >/dev/null 2>&1; then
      clients_json="$(diag_timeout hyprctl clients -j 2>/dev/null || true)"
      if [[ -n "$clients_json" ]] && command -v jq >/dev/null 2>&1; then
        printf '%s\n' "$clients_json" | jq '
          .[]
          | select(
              ((.class // "") | test("quick|waybar|mako|wlogout|fuzzel|foot"; "i"))
              or ((.initialClass // "") | test("quick|waybar|mako|wlogout|fuzzel|foot"; "i"))
              or ((.title // "") | test("quick settings|awtarchy"; "i"))
            )
          | {address,pid,class,initialClass,title,initialTitle}
        ' 2>/dev/null || true
      else
        printf '%s\n' "${clients_json:-unavailable}"
      fi
    else
      printf 'hyprctl is unavailable\n'
    fi

    diag_section "QUICKSHELL IPC"
    printf 'qs_path=%s\n' "$(command -v qs 2>/dev/null || printf MISSING)"
    if command -v qs >/dev/null 2>&1; then
      diag_timeout qs --version 2>&1 || true
      printf '%s\n' '--- awtarchy control ping ---'
      diag_timeout qs -c awtarchy ipc call control ping 2>&1 || true
    fi

    diag_section "QUICKSHELL STATE AND LOG"
    printf '%s\n' '--- quickshell-state.json ---'
    if [[ -r "${target_home}/.cache/awtarchy/quickshell-state.json" ]]; then
      cat "${target_home}/.cache/awtarchy/quickshell-state.json"
    else
      printf 'MISSING\n'
    fi
    printf '%s\n' '--- quickshell.log (last 1000 lines) ---'
    if [[ -r "${target_home}/.cache/awtarchy/quickshell.log" ]]; then
      tail -n 1000 "${target_home}/.cache/awtarchy/quickshell.log"
    else
      printf 'MISSING\n'
    fi

    diag_section "AUTOSTART AND USER SERVICE REFERENCES"
    grep -RInE \
      'quickshell|waybar|mako|wlogout|fuzzel|hypr_quicksettings|nm-applet|blueman' \
      "${target_home}/.config/autostart" \
      "${target_home}/.config/systemd/user" \
      "${target_home}/.local/share/systemd/user" \
      "${target_home}/.bash_profile" \
      "${target_home}/.profile" \
      2>/dev/null || true

    diag_section "RECENT AWTARCHY UPDATE LOGS"
    mapfile -t recent_logs < <(
      find \
        "${state_root}/awtarchy/logs" \
        -maxdepth 1 -type f -name 'update-*.log' -printf '%T@ %p\n' 2>/dev/null \
        | sort -nr | head -n 5 | cut -d' ' -f2-
    )
    if (( ${#recent_logs[@]} == 0 )); then
      printf 'No update logs found.\n'
    else
      for f in "${recent_logs[@]}"; do
        printf '\n---------------- %s ----------------\n' "$f"
        cat "$f" 2>/dev/null || true
      done
    fi

    diag_section "CURRENT BOOT USER JOURNAL"
    if command -v journalctl >/dev/null 2>&1; then
      diag_timeout journalctl --user -b --no-pager 2>/dev/null \
        | grep -Ei 'quickshell|(^|/)qs|hyprland|waybar|mako|wlogout|fuzzel|quick.?settings|awtarchy' \
        | tail -n 1000 || true
    else
      printf 'journalctl is unavailable\n'
    fi

    diag_section "CURRENT BOOT SYSTEM JOURNAL"
    if command -v journalctl >/dev/null 2>&1; then
      diag_timeout journalctl -b --no-pager 2>/dev/null \
        | grep -Ei 'quickshell|(^|/)qs|hyprland|waybar|mako|wlogout|fuzzel|quick.?settings|awtarchy' \
        | tail -n 1000 || true
    else
      printf 'journalctl is unavailable\n'
    fi

    diag_section "COREDUMPS"
    if command -v coredumpctl >/dev/null 2>&1; then
      diag_timeout coredumpctl --no-pager list 2>/dev/null \
        | grep -Ei 'quickshell|(^|[ /])qs([ /]|$)|hyprland|waybar|mako|wlogout|fuzzel' \
        | tail -n 100 || true
    else
      printf 'coredumpctl is unavailable\n'
    fi

    diag_section "REPORT"
    printf 'saved_to=%s\n' "$report"
    printf 'No configuration, packages, services, or shell processes were changed by this command.\n'
  } | tee "$report"
}

main_awtarchy() {
  case "${1:-}" in
    "") top_menu ;;
    dry-run|dryrun|test) shift; run_install --dry-run "$@" ;;
    install) shift; run_install "$@" ;;
    update-reset-backup|update-reset) shift; update_reset_backup_main "$@" ;;
    update-backup-cleaner|clean-backups|backup-cleaner) shift; run_backup_cleaner_entry "$@" ;;
    troubleshoot) shift; (( $# == 0 )) || die "troubleshoot does not accept options."; troubleshoot_main ;;
    __backup-cleaner) shift; update_backup_cleaner_main "$@" ;;
    help|-h|--help) usage ;;
    *) die "Unknown command: $1" ;;
  esac
}

main_awtarchy "$@"
