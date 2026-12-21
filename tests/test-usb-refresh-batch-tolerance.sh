#!/usr/bin/env bash
# Regression coverage for issue #109: cmd_refresh_all must tolerate a failed
# device. cmd_refresh ends its failure paths with die/exit, which used to
# terminate the whole batch in the current shell, so one dead or unmapped
# device skipped the remaining devices' port/controller rebinds. Each device
# now runs in a subshell; the batch still exits non-zero when any device
# failed.

set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
USB_HELPER="${ROOT}/config/hypr/scripts/usb_refresh_fixer.sh"
TMPD="$(mktemp -d)"
trap 'rm -rf -- "$TMPD"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

bash -n "$USB_HELPER"

command -v basename >/dev/null 2>&1 || fail "basename is required"

# Two mapped devices; neither ever comes back after the reset attempts.
config_dir="${TMPD}/configs"
rebind_log="${TMPD}/rebind.log"
mkdir -p "$config_dir"
: >"$rebind_log"

write_fixture() {
  local name="$1" id="$2" port="$3" bdf="$4"
  cat >"${config_dir}/${name}.conf" <<EOF
EXPECTED_ID=${id}
USB_PORT_PATH=${port}
HOST_CONTROLLER_BDF=${bdf}
RESET_DELAY_SECONDS=0
EOF
  chmod 0644 "${config_dir}/${name}.conf"
}
write_fixture alpha 20b1:3008 5-2 0000:0c:00.3
write_fixture beta 2109:3431 4-1 0000:0d:00.4

# Source the real helper and exercise the real cmd_refresh_all with the
# hardware boundary stubbed: load_config stays real (the fixture is not
# root-owned, so the owner probe is stubbed), sleeps are no-ops, and the
# rebind/presence probes only record that each device was attempted.
(
  # shellcheck source=/dev/null
  source "$USB_HELPER"
  # shellcheck disable=SC2034  # consumed by the sourced cmd_refresh_all
  CONFIG_DIR="$config_dir"
  # shellcheck disable=SC2317,SC2329
  stat() {
    if [[ ${1:-} == -c && ${2:-} == %u ]]; then
      printf '0\n'
    else
      command stat "$@"
    fi
  }
  # shellcheck disable=SC2317,SC2329
  sleep() { :; }
  # shellcheck disable=SC2317,SC2329
  rebind_usb_port() {
    printf 'port %s\n' "$1" >>"$rebind_log"
    return 1
  }
  # shellcheck disable=SC2317,SC2329
  rebind_usb_controller() {
    printf 'controller %s\n' "$1" >>"$rebind_log"
    return 0
  }
  # shellcheck disable=SC2317,SC2329
  device_present_by_id() {
    return 1
  }

  rc=0
  cmd_refresh_all || rc=$?
  printf '%s\n' "$rc" >"${TMPD}/rc"
) || fail "batch harness failed unexpectedly"

rc="$(cat "${TMPD}/rc")"
[[ "$rc" == 1 ]] || fail "batch did not exit 1 when devices failed (rc=$rc)"

grep -Fq 'port 5-2' "$rebind_log" \
  || fail "first device port rebind was not attempted"
grep -Fq 'controller 0000:0c:00.3' "$rebind_log" \
  || fail "first device controller fallback was not attempted"
# The decisive assertion: the failed first device must not abort the batch.
grep -Fq 'port 4-1' "$rebind_log" \
  || fail "second device was skipped after the first device failed"
grep -Fq 'controller 0000:0d:00.4' "$rebind_log" \
  || fail "second device controller fallback was not attempted"

# The static contract: the tolerant loop must run each device in a subshell.
# The single quotes are literal source text, not meant to expand here.
# shellcheck disable=SC2016
grep -Fq '( cmd_refresh "$name" ) || rc=1' "$USB_HELPER" \
  || fail "cmd_refresh_all no longer isolates per-device failures in a subshell"
# shellcheck disable=SC2016
! grep -Fq '        cmd_refresh "$name" || rc=1' "$USB_HELPER" \
  || fail "cmd_refresh_all still calls cmd_refresh in the current shell"

printf 'PASS: USB refresh-all keeps rebinding remaining devices after a failure\n'
