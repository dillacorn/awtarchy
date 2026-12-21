#!/usr/bin/env bash
# The pre-TLP-delegation Battery Care detector exposed a vendor-specific Sony
# read path (plugin == "sony", fixed 50/80/100 presets) that the TLP
# delegation intentionally superseded. What remains worth pinning is the
# generic contract: when `tlp-stat` is unavailable to the unprivileged Quickshell
# reader (it is a root command on real TLP), detection must degrade to an
# honest "unsupported" state instead of crashing or inventing a writable
# target. No vendor-specific compatibility policy is restored here.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
SCRIPT="${ROOT}/config/hypr/scripts/quickshell_battery_care.sh"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
    printf 'FAIL: %s\n' "$*" >&2
    exit 1
}

assert_json() {
    local json="$1" filter="$2" description="$3"
    jq -e "$filter" <<<"$json" >/dev/null || fail "$description: $json"
}

command -v jq >/dev/null 2>&1 || fail 'jq is required'
[[ -f "$SCRIPT" ]] || fail 'battery care detector is missing'

power_root="$TMP/power"
mkdir -p "$power_root/BAT0"
printf '%s\n' Battery >"$power_root/BAT0/type"
printf '%s\n' 'Generic' >"$power_root/BAT0/manufacturer"
printf '%s\n' 'TestModel' >"$power_root/BAT0/model_name"

cat >"$TMP/tlp-stat" <<'EOF_TLP'
#!/usr/bin/env bash
# Real TLP documents `tlp-stat -b` as a root command. Simulate the
# unprivileged Quickshell reader receiving no battery-care report.
exit 1
EOF_TLP
chmod 0755 "$TMP/tlp-stat"

json="$(
    AWTARCHY_POWER_SUPPLY_ROOT="$power_root" \
    AWTARCHY_TLP_STAT_BIN="$TMP/tlp-stat" \
    AWTARCHY_BATTERY_STATUS_HELPER="$TMP/nonexistent-helper" \
        bash "$SCRIPT" --status-json
)"

assert_json "$json" \
    '.supported == false and .tlp_available == false and .mode == "unsupported"' \
    'unprivileged battery-care detection did not degrade to unsupported'
assert_json "$json" \
    '.writable == false and .target == null and .stop_presets == []' \
    'unprivileged detection exposed a writable or active battery-care target'

printf '%s\n' 'PASS: unprivileged battery-care detection degrades gracefully without TLP access.'