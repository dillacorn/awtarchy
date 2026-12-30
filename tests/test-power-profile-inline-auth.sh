#!/usr/bin/env bash
# shellcheck disable=SC2016
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
QML="${ROOT}/config/quickshell/awtarchy/PowerModeCard.qml"
HELPER="${ROOT}/local/libexec/awtarchy/power-profile-helper"
LEGACY_SETUP="${ROOT}/config/hypr/scripts/quickshell_power_profile_setup.sh"
HISTORY="${ROOT}/local/share/awtarchy/quickshell-managed-history.sha256"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

assert_contains() {
  local file="$1" needle="$2" message="$3"
  grep -Fq -- "$needle" "$file" || fail "$message"
}

assert_not_contains() {
  local file="$1" needle="$2" message="$3"
  ! grep -Fq -- "$needle" "$file" || fail "$message"
}

[[ -f "$HELPER" ]] || fail 'trusted Power Mode helper is missing'
[[ $(head -n1 -- "$HELPER") == '#!/usr/bin/bash -p' ]] \
  || fail 'Power Mode helper does not use isolated /usr/bin/bash -p interpreter'
[[ ! -e "$LEGACY_SETUP" && ! -L "$LEGACY_SETUP" ]] \
  || fail 'terminal-based Power Mode setup script still ships'
assert_contains "$HISTORY" $'ae114864b02b45d1bd63147c302fa036133543cbea349ff85e823b5fe58a2193\t.config/hypr/scripts/quickshell_power_profile_setup.sh' \
  'managed history is missing the retired terminal setup script hash'

assert_contains "$QML" 'property bool setupAuthOpen: false' \
  'Power Mode card has no inline authorization state'
assert_contains "$QML" 'id: setupAuthRunner' \
  'Power Mode card has no tracked authorization process'
assert_contains "$QML" 'stdinEnabled: true' \
  'Power Mode authorization process does not accept password on stdin'
assert_contains "$QML" 'echoMode: TextInput.Password' \
  'Power Mode password input is not masked'
assert_contains "$QML" 'setupPasswordInput.text = "";' \
  'Power Mode password field is not cleared after submission'
assert_contains "$QML" '"/usr/bin/sudo", "-S", "-p", ""' \
  'Power Mode authorization does not use fixed sudo stdin arguments'
assert_contains "$QML" '"/usr/local/libexec/awtarchy/power-profile-helper"' \
  'Power Mode authorization does not invoke the trusted root-owned helper'
assert_contains "$QML" 'root.conflictDetected ? "resolve-tlp-conflict" : "setup"' \
  'Power Mode authorization does not restrict setup to fixed helper actions'

assert_not_contains "$QML" 'terminalLauncher' \
  'Power Mode card still depends on a terminal launcher'
assert_not_contains "$QML" 'setupScript' \
  'Power Mode card still executes the user-writable setup script'
assert_not_contains "$QML" 'awtarchy-power-mode-setup' \
  'Power Mode card still opens the terminal setup window'
assert_not_contains "$QML" 'setupTerminal' \
  'Power Mode card still contains the terminal setup process'

assert_contains "$HELPER" '[[ $# -eq 1 ]]' \
  'Power Mode helper does not reject extra arguments'
assert_contains "$HELPER" 'setup|resolve-tlp-conflict|battery-disable)' \
  'Power Mode helper no-argument action allowlist is not restricted'
assert_contains "$HELPER" 'battery-set)' \
  'Power Mode helper does not explicitly validate the battery-set action'
assert_not_contains "$HELPER" 'battery-enable-fixed' \
  'Power Mode helper still exposes the retired vendor selector action'
assert_contains "$HELPER" '/usr/bin/pacman' \
  'Power Mode helper does not use the fixed pacman path'
assert_contains "$HELPER" '/usr/bin/systemctl' \
  'Power Mode helper does not use the fixed systemctl path'
assert_contains "$HELPER" 'grep -Fx -- "$1"' \
  'Power Mode helper does not use exact package-name matching'
assert_not_contains "$HELPER" 'eval ' \
  'Power Mode helper contains eval'
assert_not_contains "$HELPER" 'bash -c' \
  'Power Mode helper contains arbitrary bash -c execution'
assert_not_contains "$HELPER" 'sh -c' \
  'Power Mode helper contains arbitrary sh -c execution'

if /usr/bin/bash "$HELPER" setup extra >/dev/null 2>&1; then
  fail 'Power Mode helper accepted extra arguments'
fi
if /usr/bin/bash "$HELPER" arbitrary-action >/dev/null 2>&1; then
  fail 'Power Mode helper accepted an unknown action'
fi

# Exercise the installed shebang, not a caller-selected Bash invocation. The
# startup payload must not run even when the request is rejected.
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
chmod 0755 "$TMP"
printf 'touch %q\n' "$TMP/startup-ran" >"$TMP/startup"
for name in power-profile-helper battery-status-helper; do
  cp -- "$ROOT/local/libexec/awtarchy/$name" "$TMP/$name"
  chmod 0755 "$TMP/$name"
  if BASH_ENV="$TMP/startup" "$TMP/$name" unexpected-action >/dev/null 2>&1; then
    fail "$name accepted an unsupported request"
  fi
  [[ ! -e "$TMP/startup-ran" ]] || fail "$name executed caller shell startup code"
done

# No privileged tool should inherit caller-controlled bus or runtime settings.
# Use the real wrapper with an inert executable rather than the real package or
# hardware tools. No elevation is required for this environment contract.
sed '/^main "\$@"$/d' "$HELPER" >"$TMP/helper-functions"
child_env="$(
  ATTACK=present DBUS_SYSTEM_BUS_ADDRESS=untrusted HOME="$TMP" PATH="$TMP" \
    /usr/bin/bash -p -c 'source "$1"; run_system_tool /usr/bin/env' _ "$TMP/helper-functions"
)"
grep -Fxq 'PATH=/usr/bin:/usr/sbin' <<<"$child_env" || fail 'child executable resolution is not fixed'
grep -Fxq 'LC_ALL=C' <<<"$child_env" || fail 'child locale is not fixed'
grep -Fxq 'HOME=/root' <<<"$child_env" || fail 'child home is not fixed'
! grep -Eq '^(ATTACK|DBUS_SYSTEM_BUS_ADDRESS)=' <<<"$child_env" || fail 'privileged child inherited caller settings'
for invalid in 0 08 100 -1 80.5 9999999999999999999999; do
  if "$TMP/power-profile-helper" battery-set "$invalid" >"$TMP/arg.out" 2>"$TMP/arg.err"; then
    fail "invalid percentage was accepted: $invalid"
  fi
  grep -Fq 'integer percentage from 1 to 99' "$TMP/arg.err" || fail "invalid percentage reached the root or hardware boundary: $invalid"
done

# Simulate root ownership and visudo only for the isolated policy directory.
# Stop the ancestry walk at the fixture root, not the host's shared /tmp.
# The copied function still validates the fixture root and every descendant.
# All real writes, hashes, modes, atomic moves and symlinks are fixture files.
sed -e '/^main "\$@"$/d' \
  -e 's|^  if \[\[ \$directory != / \]\]; then$|  if [[ $directory != "$TMP" ]]; then|' \
  "$ROOT/local/share/awtarchy/awtarchy-power-profile.sh" >"$TMP/reconciler-functions"
grep -Fxq '  if [[ $directory != "$TMP" ]]; then' "$TMP/reconciler-functions" \
  || fail 'fixture directory walk was not isolated'
(
  # shellcheck disable=SC1090,SC1091
  source "$TMP/reconciler-functions"
  SUDOERS_DIR="$TMP/sudoers"
  mkdir -m 0750 "$SUDOERS_DIR"
  # Invoked via the sourced reconciler functions.
  # shellcheck disable=SC2317,SC2329
  battery_status_policy_user() { printf 'testuser\n'; }
  # shellcheck disable=SC2317,SC2329
  run_root() {
    local path mode
    case "$1" in
      /usr/bin/stat)
        [[ $# -eq 5 && $2 == -c && $3 == %u:%g:%a && $4 == -- ]] || return 1
        path="$5"
        mode="$(/usr/bin/stat -c %a -- "$path")" || return 1
        printf '0:0:%s\n' "$mode"
        ;;
      /usr/bin/chown) return 0 ;;
      /usr/sbin/visudo)
        [[ $# -eq 3 && $2 == -cf ]] || return 1
        path="$3"
        if [[ ${CORRUPT_STAGE:-0} == 1 && $path == "$SUDOERS_DIR"/.awtarchy-battery-status.* ]]; then
          chmod 0600 "$path"
          printf '# altered during validation\n' >>"$path"
          chmod 0440 "$path"
        fi
        return 0
        ;;
      *) "$@" ;;
    esac
  }
  policy="$SUDOERS_DIR/awtarchy-battery-status-testuser"
  # A writable ancestor inside the isolated root must still fail closed.
  chmod 0775 "$TMP"
  if (install_battery_status_policy) >/dev/null 2>&1; then
    chmod 0755 "$TMP"
    fail 'writable policy ancestor was accepted'
  fi
  chmod 0755 "$TMP"
  [[ ! -e "$policy" ]] || fail 'unsafe ancestor allowed policy publication'
  install_battery_status_policy
  battery_status_policy_is_current testuser || fail 'exact staged policy did not verify'
  cmp -s "$policy" <(battery_status_policy_expected testuser) || fail 'published policy bytes differ'
  chmod 0600 "$policy"
  if (install_battery_status_policy) >/dev/null 2>&1; then
    fail 'unsafe existing policy mode was accepted'
  fi
  [[ $(stat -c %a -- "$policy") == 600 ]] || fail 'unsafe policy was modified'
  rm -- "$policy"
  if (CORRUPT_STAGE=1 install_battery_status_policy) >/dev/null 2>&1; then
    fail 'policy changed during validation was published'
  fi
  [[ ! -e "$policy" ]] || fail 'unverified policy reached the destination'
  [[ -z $(find "$SUDOERS_DIR" -mindepth 1 -maxdepth 1 -print -quit) ]] || fail 'failed staging left a policy file'
  ln -s "$TMP/startup" "$policy"
  if (install_battery_status_policy) >/dev/null 2>&1; then
    fail 'symlinked policy was accepted'
  fi
  [[ -L "$policy" ]] || fail 'symlinked policy was overwritten'
)
printf '%s\n' 'PASS: Power Mode and Battery Care keep authenticated writes behind a restricted root-owned helper.'
