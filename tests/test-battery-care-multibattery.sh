#!/usr/bin/env bash
# shellcheck disable=SC1090
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
HELPER="${ROOT}/local/libexec/awtarchy/power-profile-helper"
DETECTOR="${ROOT}/config/hypr/scripts/quickshell_battery_care.sh"
CARD="${ROOT}/config/quickshell/awtarchy/BatteryCareCard.qml"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[[ -f "$HELPER" ]] || fail 'power-profile-helper is missing'
[[ -f "$DETECTOR" ]] || fail 'battery-care detector is missing'
[[ -f "$CARD" ]] || fail 'BatteryCareCard.qml is missing'
command -v jq >/dev/null 2>&1 || fail 'jq is required'

TEST_HELPER="$TMP/power-profile-helper"
FAKE_BIN="$TMP/bin"
CONF_DIR="$TMP/tlp.d"
USER_CONF="$TMP/tlp.conf"
LOG="$TMP/tlp.log"
mkdir -p -- "$FAKE_BIN" "$CONF_DIR"
: >"$USER_CONF"
: >"$LOG"
cp -- "$HELPER" "$TEST_HELPER"
chmod 0755 "$TEST_HELPER"

python3 - "$TEST_HELPER" "$FAKE_BIN/tlp" "$FAKE_BIN/tlp-stat" "$CONF_DIR" "$USER_CONF" "$(id -u)" <<'PY'
from pathlib import Path
import sys
path = Path(sys.argv[1])
text = path.read_text()
text = text.replace('TLP="/usr/bin/tlp"', f'TLP="{sys.argv[2]}"')
text = text.replace('TLP_STAT="/usr/bin/tlp-stat"', f'TLP_STAT="{sys.argv[3]}"')
text = text.replace('CONFIG_DIR="/etc/tlp.d"', f'CONFIG_DIR="{sys.argv[4]}"')
text = text.replace('USER_CONFIG="/etc/tlp.conf"', f'USER_CONFIG="{sys.argv[5]}"')
text = text.replace("(( EUID == 0 )) || fail 'must run as root'", ': # test copy: root check bypassed')
text = text.replace('[[ "$dir_owner" == 0 && "$dir_mode" =~ ^[0-7]{3,4}$ ]]',
                    f'[[ "$dir_owner" == {sys.argv[6]} && "$dir_mode" =~ ^[0-7]{{3,4}}$ ]]')
# Pass only the named simulation controls through the real clean-env wrapper.
old_env = '/usr/bin/env -i PATH=/usr/bin:/usr/sbin LC_ALL=C HOME=/root "$@"'
assert text.count(old_env) == 1
text = text.replace(old_env, '/usr/bin/env -i PATH=/usr/bin:/usr/sbin LC_ALL=C HOME=/root AWTARCHY_TEST_LOG="${AWTARCHY_TEST_LOG:-}" AWTARCHY_FAIL_FULLCHARGE_BAT0="${AWTARCHY_FAIL_FULLCHARGE_BAT0:-0}" "$@"')
path.write_text(text)
PY

cat >"$FAKE_BIN/tlp-stat" <<'FAKE_STAT'
#!/usr/bin/env bash
set -euo pipefail
cat <<'EOF'
+++ Battery Care
Plugin: arbitrary-range
Supported features: charge thresholds
Parameter value ranges:
* START_CHARGE_THRESH_BAT0/1: 50..95(default)
* STOP_CHARGE_THRESH_BAT0/1: 55..100(default)
+++ Battery Status: BAT0
/sys/class/power_supply/BAT0/charge_control_end_threshold = 100 [%]
+++ Battery Status: BAT1
/sys/class/power_supply/BAT1/charge_control_end_threshold = 100 [%]
EOF
FAKE_STAT
chmod 0755 "$FAKE_BIN/tlp-stat"

cat >"$FAKE_BIN/tlp" <<'FAKE_TLP'
#!/usr/bin/env bash
set -euo pipefail
printf '%s\n' "$*" >>"${AWTARCHY_TEST_LOG:?}"
case "${1:-}" in
  fullcharge)
    if [[ ${AWTARCHY_FAIL_FULLCHARGE_BAT0:-0} == 1 && ${2:-} == BAT0 ]]; then
      exit 5
    fi
    ;;
  setcharge) ;;
  *) exit 64 ;;
esac
FAKE_TLP
chmod 0755 "$FAKE_BIN/tlp"

AWTARCHY_TEST_LOG="$LOG" "$TEST_HELPER" battery-disable

grep -Fxq 'fullcharge BAT0' "$LOG" || fail 'battery-disable did not restore BAT0 full charge'
grep -Fxq 'fullcharge BAT1' "$LOG" || fail 'battery-disable did not restore BAT1 full charge'
[[ "$(grep -Fc 'fullcharge' "$LOG")" -eq 2 ]] \
  || fail 'battery-disable issued an unexpected number of fullcharge operations'

# Recovery must still attempt later batteries if an earlier fullcharge fails.
SOURCE_HELPER="$TMP/power-profile-helper-source"
sed '/^main "\$@"$/d' "$TEST_HELPER" >"$SOURCE_HELPER"
source "$SOURCE_HELPER"
: >"$LOG"
set +e
AWTARCHY_TEST_LOG="$LOG" AWTARCHY_FAIL_FULLCHARGE_BAT0=1 battery_fullcharge_all
fullcharge_rc=$?
set -e
[[ "$fullcharge_rc" -ne 0 ]] || fail 'multi-battery fullcharge hid a BAT0 failure'
grep -Fxq 'fullcharge BAT0' "$LOG" || fail 'multi-battery recovery did not attempt BAT0'
grep -Fxq 'fullcharge BAT1' "$LOG" || fail 'multi-battery recovery stopped before BAT1 after BAT0 failed'
[[ "$(grep -Fc 'fullcharge' "$LOG")" -eq 2 ]] \
  || fail 'multi-battery recovery issued an unexpected number of fullcharge operations'

# Reject an option-shaped battery name without suppressing the valid pack.
cat >"$FAKE_BIN/tlp-stat" <<'FAKE_UNSAFE_STAT'
#!/usr/bin/env bash
printf '%s\n' '+++ Battery Status: --unexpected' '+++ Battery Status: BAT1'
FAKE_UNSAFE_STAT
chmod 0755 "$FAKE_BIN/tlp-stat"
: >"$LOG"
if AWTARCHY_TEST_LOG="$LOG" battery_fullcharge_all; then
  fail 'unsafe battery identifier was treated as a successful restore'
fi
[[ $(cat -- "$LOG") == 'fullcharge BAT1' ]] || fail 'unsafe battery identifier reached TLP or valid battery was skipped'

# Divergent live percentage limits remain per-battery facts, never a fabricated
# singular target.
POWER_ROOT="$TMP/power"
for battery in BAT0 BAT1; do
  mkdir -p -- "$POWER_ROOT/$battery"
  printf '%s\n' Battery >"$POWER_ROOT/$battery/type"
  printf '%s\n' TestVendor >"$POWER_ROOT/$battery/manufacturer"
  printf '%s\n' "$battery" >"$POWER_ROOT/$battery/model_name"
  printf '%s\n' 75 >"$POWER_ROOT/$battery/charge_control_start_threshold"
done
printf '%s\n' 80 >"$POWER_ROOT/BAT0/charge_control_end_threshold"
printf '%s\n' 100 >"$POWER_ROOT/BAT1/charge_control_end_threshold"

cat >"$FAKE_BIN/tlp-stat" <<'FAKE_MIXED_STAT'
#!/usr/bin/env bash
set -euo pipefail
cat <<'EOF'
+++ Battery Care
Plugin: arbitrary-range
Supported features: charge thresholds
Parameter value ranges:
* START_CHARGE_THRESH_BAT0/1: 50..95(default)
* STOP_CHARGE_THRESH_BAT0/1: 55..100(default)
/sys/class/power_supply/BAT0/charge_control_end_threshold = 80 [%]
/sys/class/power_supply/BAT1/charge_control_end_threshold = 100 [%]
EOF
FAKE_MIXED_STAT
chmod 0755 "$FAKE_BIN/tlp-stat"

json="$(
  AWTARCHY_POWER_SUPPLY_ROOT="$POWER_ROOT" \
  AWTARCHY_TLP_STAT_BIN="$FAKE_BIN/tlp-stat" \
  AWTARCHY_TLP_CONFIG_DIR="$CONF_DIR" \
  AWTARCHY_TLP_USER_CONFIG="$USER_CONF" \
    bash "$DETECTOR" --status-json
)"

jq -e '
  .mixed_stop_thresholds == true
  and .current_stop == null
  and .target == null
  and .enabled == null
  and (.batteries | map(.stop_threshold)) == [80, 100]
' <<<"$json" >/dev/null \
  || fail "mixed BAT0/BAT1 stop thresholds were collapsed into one global state: $json"

grep -Fq 'readonly property bool mixedStopThresholds: Boolean(statusData.mixed_stop_thresholds)' "$CARD" \
  || fail 'Battery Care QML does not expose mixed stop-threshold state'
grep -Fq 'mixed_stop_thresholds: false' "$CARD" \
  || fail 'Battery Care empty status does not initialize mixed stop-threshold state'
grep -Fq 'mixedStopThresholds || statusData.enabled === true' "$CARD" \
  || fail 'mixed battery limits are not treated as an active limit for the OFF toggle'
grep -Fq 'if (!mixedStopThresholds && statusData.target !== null && statusData.target !== undefined)' "$CARD" \
  || fail 'Battery Care can still collapse mixed thresholds into a singular maximum-charge label'
grep -Fq 'return "Mixed";' "$CARD" \
  || fail 'Battery Care mixed-state control label is missing'

printf '%s\n' 'PASS: multi-battery Battery Care behavior is generic and preserves per-pack state.'
