#!/usr/bin/env bash
# shellcheck disable=SC1090
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
HELPER="${ROOT}/local/libexec/awtarchy/power-profile-helper"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[[ -f "$HELPER" ]] || fail 'power-profile-helper is missing'

FAKE_BIN="$TMP/bin"
CONF_DIR="$TMP/tlp.d"
USER_CONF="$TMP/tlp.conf"
STATE="$TMP/state"
BACKUP="$TMP/previous.conf"
MANAGED="$CONF_DIR/00-awtarchy-battery-care.conf"
mkdir -p -- "$FAKE_BIN" "$CONF_DIR"
: >"$USER_CONF"

# Source the helper with the privileged tools redirected to fixtures. The
# rollback path under test never consults the config-directory ownership gate
# (that lives on the set path), so no root transition is required here.
TEST_HELPER="$TMP/power-profile-helper"
sed '/^main "\$@"$/d' "$HELPER" >"$TEST_HELPER"
python3 - "$TEST_HELPER" "$FAKE_BIN/tlp" "$FAKE_BIN/tlp-stat" "$CONF_DIR" "$USER_CONF" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text()
text = text.replace('TLP="/usr/bin/tlp"', f'TLP="{sys.argv[2]}"')
text = text.replace('TLP_STAT="/usr/bin/tlp-stat"', f'TLP_STAT="{sys.argv[3]}"')
text = text.replace('CONFIG_DIR="/etc/tlp.d"', f'CONFIG_DIR="{sys.argv[4]}"')
text = text.replace('USER_CONFIG="/etc/tlp.conf"', f'USER_CONFIG="{sys.argv[5]}"')
# Pass only the named simulation controls through the real clean-env wrapper.
old_env = '/usr/bin/env -i PATH=/usr/bin:/usr/sbin LC_ALL=C HOME=/root "$@"'
assert text.count(old_env) == 1
text = text.replace(old_env, '/usr/bin/env -i PATH=/usr/bin:/usr/sbin LC_ALL=C HOME=/root AWTARCHY_TEST_STATE="${AWTARCHY_TEST_STATE:-}" AWTARCHY_TEST_CONFIG="${AWTARCHY_TEST_CONFIG:-}" AWTARCHY_TEST_READBACK="${AWTARCHY_TEST_READBACK:-yes}" AWTARCHY_STALE_ROLLBACK="${AWTARCHY_STALE_ROLLBACK:-0}" "$@"')
path.write_text(text)
PY
source "$TEST_HELPER"

# TLP report fixture. The read-back line mirrors the current simulated
# hardware threshold (AWTARCHY_TEST_STATE); AWTARCHY_TEST_READBACK=no models a
# plugin that exposes no threshold read-back at all.
cat >"$FAKE_BIN/tlp-stat" <<'EOF_STAT'
#!/usr/bin/env bash
set -euo pipefail
cat <<EOF
+++ Battery Care
Plugin: arbitrary-range
Supported features: charge thresholds
Parameter value ranges:
* START_CHARGE_THRESH_BAT0/1: 50..95(default)
* STOP_CHARGE_THRESH_BAT0/1: 55..100(default)
+++ Battery Status: BAT0
EOF
if [[ ${AWTARCHY_TEST_READBACK:-yes} == yes ]]; then
  printf '/sys/class/power_supply/BAT0/charge_control_end_threshold = %s [%%]\n' \
    "$(cat "${AWTARCHY_TEST_STATE:?}")"
fi
EOF_STAT
chmod 0755 "$FAKE_BIN/tlp-stat"

# TLP fixture. A successful setcharge/fullcharge return is not sufficient: the
# simulated hardware only adopts the restored threshold unless
# AWTARCHY_STALE_ROLLBACK=1, which models an apply loop that returns success
# while the firmware never reaches the restored value.
cat >"$FAKE_BIN/tlp" <<'EOF_TLP'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  setcharge)
    if [[ ${AWTARCHY_STALE_ROLLBACK:-0} != 1 ]]; then
      target="$(sed -n -E 's/^# target=([0-9]+)$/\1/p' "${AWTARCHY_TEST_CONFIG:?}" | head -n1)"
      [[ -n "$target" ]] && printf '%s\n' "$target" >"${AWTARCHY_TEST_STATE:?}"
    fi
    ;;
  fullcharge*)
    if [[ ${AWTARCHY_STALE_ROLLBACK:-0} != 1 ]]; then
      printf '%s\n' 100 >"${AWTARCHY_TEST_STATE:?}"
    fi
    ;;
  *) exit 64 ;;
esac
EOF_TLP
chmod 0755 "$FAKE_BIN/tlp"

cat >"$BACKUP" <<'EOF_BACKUP'
# Managed by Awtarchy Battery flyout.
# target=80
START_CHARGE_THRESH_BAT0=75
STOP_CHARGE_THRESH_BAT0=80
EOF_BACKUP

export AWTARCHY_TEST_STATE="$STATE"
export AWTARCHY_TEST_CONFIG="$MANAGED"

# A successful command return is insufficient: TLP apply loops may return
# success even when hardware did not reach the restored threshold. Rollback
# must verify the TLP-reported state before claiming success.
printf '%s\n' 77 >"$STATE"
if AWTARCHY_STALE_ROLLBACK=1 rollback_apply present "$BACKUP"; then
  fail 'rollback accepted a stale 77% hardware state after restoring an 80% config'
fi
grep -Fxq 'STOP_CHARGE_THRESH_BAT0=80' "$MANAGED" \
  || fail 'rollback did not restore the previous managed configuration before verification'

# When the TLP report proves the restored threshold, the same rollback succeeds
# and the simulated hardware adopts the restored target.
printf '%s\n' 77 >"$STATE"
AWTARCHY_STALE_ROLLBACK=0 rollback_apply present "$BACKUP" \
  || fail 'verified restoration of the previous 80% limit was rejected'
grep -Fxq '80' "$STATE" || fail 'previous 80% hardware state was not restored'

# The same rule applies when the prior state was no managed limit: full-charge
# recovery may return success while hardware remains limited below 100%.
rm -f -- "$MANAGED"
printf '%s\n' 80 >"$STATE"
if AWTARCHY_STALE_ROLLBACK=1 rollback_apply absent "$TMP/no-backup"; then
  fail 'rollback accepted a stale 80% hardware state after full-charge recovery'
fi

rm -f -- "$MANAGED"
printf '%s\n' 80 >"$STATE"
AWTARCHY_STALE_ROLLBACK=0 rollback_apply absent "$TMP/no-backup" \
  || fail 'verified restoration to full charge was rejected'
grep -Fxq '100' "$STATE" || fail 'full-charge hardware state was not restored'

# Where the TLP report exposes no threshold read-back, verification is skipped
# rather than failing a rollback that TLP applied successfully.
printf '%s\n' 77 >"$STATE"
AWTARCHY_TEST_READBACK=no AWTARCHY_STALE_ROLLBACK=1 rollback_apply present "$BACKUP" \
  || fail 'an unverifiable read-back was treated as a rollback failure'

# Callers must not tell the user that prior settings were restored unless the
# hardware read-back proves it, and must carry a truthful failure message.
grep -Fq 'hardware rollback could not be verified' "$HELPER" \
  || fail 'helper has no truthful error path for an unverified hardware rollback'
grep -Fq 'previous settings were restored' "$HELPER" \
  || fail 'helper lost the verified-restore success message'

printf '%s\n' 'PASS: battery rollback claims require TLP-reported hardware read-back verification.'