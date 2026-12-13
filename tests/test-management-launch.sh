#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
launcher="$root/local/bin/awtarchy"
bash -n "$launcher"
source <(sed '$d' "$launcher")
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
TARGET_HOME="$tmp/home"
STATE_HOME="$tmp/state"
mkdir -p "$TARGET_HOME/.local/bin" "$STATE_HOME"
cp "$launcher" "$TARGET_HOME/.local/bin/awtarchy"
chmod 700 "$TARGET_HOME/.local/bin/awtarchy"
trace="$tmp/foot"
foot() {
    # The sourced launcher uses newline/tab IFS. Record one invocation per
    # line, not one argument per line, without changing production IFS.
    local IFS=' '
    printf '%s\n' "$*" >>"$trace"
}
have() { [[ "$1" == foot ]]; }
eac_trace="$tmp/eac-hook"
# Keep the Management test isolated from the real machine and assert the
# independent hook runs even when the optional window is disabled.
original_eac_login_launch="$(declare -f eac_login_launch)"
eac_login_launch() { printf 'eac\n' >>"$eac_trace"; }
mouse_trace="$tmp/mouse-hook"
original_mouse_login_apply="$(declare -f mouse_login_apply)"
mouse_login_apply() { printf 'mouse\n' >>"$mouse_trace"; }
[[ "$(management_autostart_state)" == Enabled ]]
management_launch
management_launch
[[ "$(wc -l <"$trace")" == 2 ]]
[[ "$(grep -c 'awtarchy-management' "$trace")" == 2 ]]
management_launch --autostart
grep -Fq 'env AWTARCHY_LOGIN_MENU=1' "$trace"
management_autostart disable
[[ "$(management_autostart_state)" == Disabled ]]
management_launch --autostart
[[ "$(wc -l <"$trace")" == 3 ]]
management_launch
[[ "$(wc -l <"$trace")" == 4 ]]
management_autostart enable
[[ "$(management_autostart_state)" == Enabled ]]
management_launch --autostart
[[ "$(wc -l <"$trace")" == 5 ]]
marker="$STATE_HOME/awtarchy/management-autostart-disabled"
printf 'preserve\n' >"$tmp/foreign"
ln -s "$tmp/foreign" "$marker"
[[ "$(management_autostart_state)" == Unavailable ]]
if management_autostart enable || management_autostart disable; then
    printf 'FAIL: unsafe preference marker accepted\n' >&2
    return_code=1
else
    return_code=0
fi
[[ "$return_code" == 0 ]]
[[ -L "$marker" && "$(<"$tmp/foreign")" == preserve ]]
management_launch --autostart
wait
[[ "$(wc -l <"$trace")" == 5 ]]
[[ "$(wc -l <"$eac_trace")" == 4 ]]
[[ "$(wc -l <"$mouse_trace")" == 4 ]]
eval "$original_eac_login_launch"
eval "$original_mouse_login_apply"
(
    unset XDG_CURRENT_DESKTOP
    run_mouse_manager() { return 1; }
    mouse_login_apply
)
for p in "$root/compositors/sway/session.sh" "$root/compositors/umbriel/session.sh"; do
    bash -n "$p"
    grep -Fq 'awtarchy" launch --autostart' "$p"
    grep -Fq 'awtarchy-tips-disabled' "$p"
done
grep -Fq 'awtarchy launch --autostart' "$root/config/hypr/hyprland.lua"
grep -Fq 'Quickshell.execDetached([launcher, "launch"])' "$root/config/quickshell/awtarchy/QuickSettings.qml"
grep -Fq 'Exec=awtarchy launch' "$root/local/share/applications/awtarchy-management.desktop"
grep -Fq 'SUPER+SHIFT+A' "$root/config/hypr/scripts/awtarchy-tips-tui.sh"
grep -Fq 'Management on login' "$launcher"
# Explicit normal command path still runs the standard pre-menu checks.
python3 - "$launcher" <<'PY'
from pathlib import Path
import sys
s = Path(sys.argv[1]).read_text()
case = s.split('    "")\n      if [[ ${AWTARCHY_LOGIN_MENU:-0} != 1 ]]; then', 1)[1]
pre, rest = case.split("      fi\n      unset AWTARCHY_LOGIN_MENU\n      maintenance_menu", 1)
for name in ("refresh_menu_updater_if_available", "check_package_mirrors_once", "menu_managed_file_health"):
    assert name in pre
PY
printf 'PASS: independent login preference, launch-only behavior, preserved normal terminal startup and all compositor entrypoints\n'

# Exercise the real EAC login state machine with isolated state and mocked
# privileged calls. Never inspect or change the runner's firmware or packages.
(
  trap 'printf "FAIL: EAC continuation fixture at line %s\n" "$LINENO" >&2' ERR
  STATE_HOME="$tmp/eac-state"
  export XDG_RUNTIME_DIR="$tmp/eac-runtime" WAYLAND_DISPLAY=wayland-test
  mkdir -p "$STATE_HOME" "$XDG_RUNTIME_DIR"
  # Prefix the mocked firmware value: Bash locals in callers are dynamically scoped.
  installed=0 fixture_secure=enabled running=0 approve=0 result=0
  pkg_hash="$(printf 'a%.0s' {1..64})"
  boot_hash="$(printf 'b%.0s' {1..64})"
  status_text='All checks passed. This boot meets the requirements of Easy Anti-Cheat Linux v2.'
  actions="$tmp/eac-actions"
  : >"$actions"
  pacman() { [[ "$installed" == 1 && "$1" == -Q && "$2" == linux-cachyos-eac ]]; }
  eac_secure_boot() {
    if [[ ${1:-} == privileged ]]; then
      printf 'privileged-read\n' >>"$actions"
      printf '%s\n' "$privileged_secure"
    elif [[ "$fixture_secure" != unknown ]]; then
      printf '%s\n' "$fixture_secure"
    else
      return 1
    fi
  }
  eac_running_kernel() { [[ "$running" == 1 ]]; }
  eac_package_fingerprint() { printf '%s\n' "$pkg_hash"; }
  eac_boot_fingerprint() { printf '%s\n' "$boot_hash"; }
  eac_confirm() { [[ "$approve" == 1 ]]; }
  eac_wait() { :; }
  eac_official_tool_ready() { [[ "$tool_ready" == 1 ]]; }
  sudo() {
    printf '%s\n' "$*" >>"$actions"
    if [[ "$2" == /usr/bin/eac-status ]]; then
      printf '%s\n' "$status_text"
      return "$result"
    fi
  }
  marker="$STATE_HOME/awtarchy/eac-verified"
  pending_marker="$STATE_HOME/awtarchy/eac-setup-pending"
  tool_ready=1 privileged_secure=enabled
  [[ "$(eac_login_stage)" == none ]]
  eac_continue
  [[ ! -s "$actions" && ! -e "$marker" ]]
  installed=1 fixture_secure=disabled
  # Existing installations without an explicitly pending setup are quiet on
  # normal kernels, even if firmware is disabled or unreadable.
  [[ "$(eac_login_stage)" == none ]]
  [[ "$(eac_login_stage "" manual)" == firmware ]]
  fixture_secure=unknown
  [[ "$(eac_login_stage)" == none ]]
  fixture_secure=enabled
  [[ "$(eac_login_stage)" == none ]]
  [[ "$(eac_login_stage "" manual)" == boot ]]
  mkdir -p "$STATE_HOME/awtarchy"
  printf '%s\n' pending-v1 >"$pending_marker"
  chmod 600 "$pending_marker"
  fixture_secure=disabled
  [[ "$(eac_login_stage)" == firmware ]]
  output="$(eac_continue)"
  grep -Fq 'Enable Secure Boot in BIOS/UEFI to play EACv2-protected games' <<<"$output"
  [[ ! -s "$actions" && ! -e "$marker" ]]
  approve=1
  eac_continue >/dev/null
  grep -Fq '/usr/bin/systemctl' "$actions"
  : >"$actions"
  fixture_secure=unknown approve=0
  [[ "$(eac_login_stage)" == unknown ]]
  eac_continue >/dev/null
  [[ ! -s "$actions" ]]
  approve=1 privileged_secure=disabled
  eac_continue >/dev/null
  grep -Fq 'privileged-read' "$actions"
  grep -Fq '/usr/bin/systemctl' "$actions"
  : >"$actions"
  fixture_secure=enabled running=0 status_text='The boot files are ready. Boot the EAC entry to check the running kernel.'
  [[ "$(eac_login_stage)" == boot ]]
  eac_continue >/dev/null
  grep -Fq '/usr/bin/eac-status' "$actions"
  grep -Fq '/usr/bin/eac-setup' "$actions"
  [[ ! -e "$marker" ]]
  : >"$actions"
  status_text='[FAIL] boot files missing' result=1
  if eac_continue >/dev/null; then false; fi
  ! grep -Fq '/usr/bin/eac-setup' "$actions"
  [[ ! -e "$marker" ]]
  : >"$actions"
  result=0 tool_ready=0
  if eac_continue >/dev/null; then false; fi
  [[ ! -s "$actions" ]]
  tool_ready=1 running=1 approve=0
  [[ "$(eac_login_stage)" == verify ]]
  eac_continue login >/dev/null
  [[ ! -s "$actions" && ! -e "$pending_marker" ]]
  running=0
  [[ "$(eac_login_stage)" == none ]]
  running=1
  [[ "$(eac_login_stage)" == verify ]]
  approve=1 status_text='The boot files are ready. Boot the EAC entry to check the running kernel.'
  if eac_continue >/dev/null; then false; fi
  [[ ! -e "$marker" ]]
  status_text=$'[WARN] warning\nAll checks passed.'
  if eac_continue >/dev/null; then false; fi
  [[ ! -e "$marker" ]]
  status_text=$'[WARN] AMD GPU IOMMU bypass\nNo check failed, but Easy Anti-Cheat may not accept the warnings above.'
  output="$(eac_continue login)"
  grep -Fq 'game compatibility remains unconfirmed' <<<"$output"
  ! grep -Fq 'EACv2 ready:' <<<"$output"
  [[ -f "$marker" && "$(stat -c %a "$marker")" == 600 ]]
  [[ "$(tail -n 1 "$marker")" == warnings ]]
  [[ "$(eac_login_stage)" == none ]]
  [[ "$(eac_login_stage "" manual)" == verify ]]
  running=0
  [[ "$(eac_login_stage)" == none ]]
  running=1
  status_text=$'[WARN] warning\n[FAIL] invalid boot\nNo check failed, but Easy Anti-Cheat may not accept the warnings above.'
  rm -- "$marker"
  if eac_continue login >/dev/null; then false; fi
  [[ ! -e "$marker" ]]
  status_text='All checks passed. This boot meets the requirements of Easy Anti-Cheat Linux v2.'
  eac_continue login >/dev/null
  [[ -f "$marker" && "$(stat -c %a "$marker")" == 600 ]]
  [[ "$(wc -l <"$marker")" == 2 ]]
  [[ "$(eac_login_stage)" == none ]]
  running=0
  [[ "$(eac_login_stage)" == none ]]
  running=1 boot_hash="$(printf 'c%.0s' {1..64})"
  [[ "$(eac_login_stage)" == verify ]]
  boot_hash="$(printf 'b%.0s' {1..64})"
  running=0 pkg_hash="$(printf 'd%.0s' {1..64})"
  [[ "$(eac_login_stage)" == none ]]
  [[ "$(eac_login_stage "" manual)" == boot ]]
  fixture_secure=disabled approve=0
  eac_continue login >/dev/null
  [[ -e "$marker" ]]
  eac_continue manual >/dev/null
  [[ ! -e "$marker" ]]
  printf 'foreign\n' >"$tmp/foreign-eac"
  ln -s "$tmp/foreign-eac" "$marker"
  fixture_secure=enabled running=1 approve=1
  if eac_continue >/dev/null; then false; fi
  [[ -L "$marker" && "$(cat "$tmp/foreign-eac")" == foreign ]]
  rm -- "$marker"
  # An unsafe pending marker is never consumed or followed on normal boots.
  ln -s "$tmp/foreign-eac" "$pending_marker"
  running=0
  [[ "$(eac_login_stage)" == none ]]
  eac_continue login >/dev/null
  [[ -L "$pending_marker" && "$(cat "$tmp/foreign-eac")" == foreign ]]
  rm -- "$pending_marker"
  running=1
  # Concurrent login hooks share one lock while the floating window is open.
  have() { command -v "$1" >/dev/null 2>&1 || [[ "$1" == foot || "$1" == pacman ]]; }
  foot() { printf 'window\n' >>"$tmp/eac-windows"; sleep 0.4; }
  eac_login_launch &
  first=$!
  for _ in {1..40}; do
    [[ -s "$tmp/eac-windows" ]] && break
    sleep 0.05
  done
  eac_login_launch
  wait "$first"
  [[ "$(wc -l <"$tmp/eac-windows")" == 1 ]]
  installed=0
  eac_login_launch
  [[ "$(wc -l <"$tmp/eac-windows")" == 1 ]]
)
printf 'PASS: EAC login continuation, explicit consent, firmware priority, official verification, receipt and duplicate prevention\n'
