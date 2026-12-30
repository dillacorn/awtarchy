#!/usr/bin/bash
# Standalone menu: no managed runtime, installer, autostart or updater calls.
set -Eeuo pipefail
IFS=$'\n\t'
(( EUID != 0 )) || { printf 'Run Awtarchy as your desktop user, not root.\n' >&2; exit 2; }
[[ -t 0 && -t 1 && -r /dev/tty && -w /dev/tty ]] || {
  printf 'The Awtarchy menu requires an interactive terminal.\n' >&2
  exit 2
}
unset MENU_LIVE_TITLE
assets="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
have() { command -v "$1" >/dev/null 2>&1; }
# shellcheck source=/dev/null
source "$assets/menu-ui.sh"
app() { /usr/bin/python3 -I "$assets/standalone.py" "$@"; }

desktop_menu() {
  local choice
  while true; do
    menu_choose choice desktop "Desktop Manager" 0 \
      "View desktop and compatibility status" \
      "Full Awtarchy desktop setup guide" \
      "Isolated Awtarchy sessions [not available yet]" \
      "Back" || return 0
    [[ $choice != 3 ]] || return 0
    clear_screen
    case "$choice" in
      0) app desktop status || true ;;
      1) app overlay ;;
      2) printf '%s\n' "Separate Awtarchy sessions are not available in this preview." \
           "Your current desktop, compositor, Quickshell and configuration remain unchanged." ;;
    esac
    pause_menu
  done
}

aur_menu() {
  local choice status toggle action package answer
  while true; do
    status="$(app aur-security status 2>&1)" || true
    toggle="Enable VAUR advisory checks"
    if [[ $status == *"VAUR advisory: Enabled"* ]]; then toggle="Disable VAUR advisory checks"; fi
    menu_choose choice aur-security "AUR Security"$'\n'"$status" 0 \
      "Check an AUR package" \
      "Audit installed AUR packages (refresh build recipes)" \
      "aur-scanner command help" \
      "$toggle" \
      "View a VAUR package report" \
      "Install an AUR package with protection" \
      "Back" || return 0
    [[ $choice != 6 ]] || return 0
    clear_screen
    case "$choice" in
      0|4|5)
        case "$choice" in
          0) action=check ;;
          4) action=report ;;
          5) action=install ;;
        esac
        printf 'AUR package name (blank cancels): ' >/dev/tty
        IFS= read -r package </dev/tty || package=""
        [[ -n $package ]] || continue
        app aur-security "$action" "$package" || true
        ;;
      1) app aur-security audit || true ;;
      2) app aur-security help || true ;;
      3)
        if [[ $toggle == Disable* ]]; then
          app aur-security disable || true
        else
          printf '%s\n' "VAUR sends requested AUR package names to VAUR and the official AUR." \
            "Local aur-scanner remains required."
          printf 'Enable optional VAUR checks? [y/N] ' >/dev/tty
          IFS= read -r answer </dev/tty || answer=""
          [[ ${answer,,} == y || ${answer,,} == yes ]] || continue
          app aur-security enable || true
        fi
        ;;
    esac
    pause_menu
  done
}

maintenance() {
  local choice i state title suffix guidance detail
  local -a labels=()
  # Explicit package menu (including fallback): managed actions remain
  # unavailable here; normal interactive entrypoints hand off in Python.
  state="$(app desktop --overlay-state)" || state=unknown
  case "$state" in
    managed)
      detail=""
      suffix=" [managed overlay only]"
      guidance="Open your existing awtarchy command to use this feature."
      ;;
    absent)
      detail=$'\nDesktop configuration is not managed by this app.'
      suffix=" [setup required]"
      guidance="See Desktop Manager for setup information."
      ;;
    *)
      detail=$'\nManaged desktop not verified. Existing files will not be changed.'
      suffix=" [managed overlay only]"
      guidance="See Desktop Manager for installation status."
      ;;
  esac
  mapfile -t labels < <(maintenance_menu_labels "Update source (package-managed)" "Management on login")
  # Explicit allowlist; new managed rows are unavailable until independently
  # implemented. The expected catalog size is also checked in regression tests.
  [[ ${#labels[@]} == 19 && ${labels[0]} == "Refresh Awtarchy updater from main" &&
     ${labels[9]} == "Version information" && ${labels[10]} == "Desktop Manager" &&
     ${labels[15]} == "Update source (package-managed)" && ${labels[17]} == "AUR Security" &&
     ${labels[18]} == "Exit" ]] || { printf 'Menu catalog mismatch. Repair the Awtarchy package.\n' >&2; return 2; }
  for i in "${!labels[@]}"; do
    case "$i" in
      0) labels[i]+=" [managed overlay only]" ;;
      9|10|17|18) ;;
      15) labels[i]+=" [read-only]" ;;
      *) labels[i]+="$suffix" ;;
    esac
  done
  while true; do
    title="$(management_menu_title "$HOME")$detail"
    menu_choose choice maintenance "$title" 0 \
      --groups "0:Updates and maintenance|6:Utilities|10:Management" "${labels[@]}" || return 0
    clear_screen
    case "$choice" in
      0|15) app self-update || true ;;
      9) app version ;;
      10) desktop_menu; continue ;;
      17) aur_menu; continue ;;
      18) return 0 ;;
      *)
        printf '%s\n' "${labels[choice]}" \
          "This action requires the full Awtarchy managed overlay." \
          "Nothing was changed. $guidance"
        ;;
    esac
    pause_menu
  done
}

case "${1:-}" in
  "") maintenance ;;
  desktop) desktop_menu ;;
  *) printf 'Unknown menu.\n' >&2; exit 2 ;;
esac
