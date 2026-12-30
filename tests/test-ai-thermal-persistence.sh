#!/usr/bin/env bash
# Persistent GPU thermal monitoring lifecycle (issue #77 reliability follow-up).
# Exercises the managed user-unit install/enable/linger/remove lifecycle with a
# fake systemctl/loginctl, the state-machine query, consent behavior, and the
# Python supervisor health warnings without real systemd or hardware.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
CLI="$ROOT/local/bin/awtarchy"
assert_euid_nonroot() { [[ $(id -u) -ne 0 ]]; }
assert_euid_nonroot

WORK="$(mktemp -d)"
trap 'rm -rf -- "$WORK"' EXIT

fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# ---------------------------------------------------------------------------
# Fake systemd/logind. The unit inventory is derived from the real fixture unit
# file, enablement from a fixture marker, lingering from a fixture value, and
# the runtime state from a fixture value; every query is bounded and logged.
# ---------------------------------------------------------------------------
make_fake_bin() {
    local dir="$1"
    mkdir -p "$dir"
    cat >"$dir/systemctl" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
[[ ${1:-} == --user ]] || { printf 'non-user query\n' >&2; exit 100; }
shift
unit="${!#}"
config_home="${XDG_CONFIG_HOME:?}"
unit_file="$config_home/systemd/user/$unit"
state_file="${FIXTURE:?}/unit-state"
enabled_file="${FIXTURE:?}/unit-enabled"
case "$1" in
  daemon-reload) exit 0 ;;
  list-unit-files)
    [[ ${2:-} == --no-legend && ${3:-} == --no-pager ]] || exit 2
    [[ ! -e ${FIXTURE}/query-fails ]] || exit 1
    # The CLI queries this both filtered (Python health checks) and unfiltered
    # (the menu state machine, which filters with awk); answer from the
    # canonical managed unit path in both cases.
    canonical="$config_home/systemd/user/awtarchy-ai-thermal.service"
    [[ -e "$canonical" ]] || exit 0
    if [[ -f $enabled_file ]]; then printf 'awtarchy-ai-thermal.service enabled enabled\n'
    else printf 'awtarchy-ai-thermal.service disabled enabled\n'; fi
    ;;
  show)
    shift
    properties=()
    target=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --property=*) properties+=("${1#--property=}");;
        -p) properties+=("${2:-}"); shift;;
        --value) ;;
        *) [[ -z $target ]] && target="$1";;
      esac
      shift
    done
    unit_file="$config_home/systemd/user/$target"
    if [[ ! -e "$unit_file" ]]; then
      if printf '%s\n' "${properties[@]}" | grep -qx LoadState; then
        printf 'not-found\n'
      fi
      exit 0
    fi
    for prop in "${properties[@]}"; do
      case "$prop" in
        Description) printf 'Awtarchy AI thermal protection monitor\n' ;;
        LoadState) printf 'loaded\n' ;;
        FragmentPath) printf 'FragmentPath=%s\n' "$unit_file" ;;
        DropInPaths) printf 'DropInPaths=\n' ;;
      esac
    done
    ;;
  is-active)
    [[ -e ${FIXTURE}/query-fails ]] && exit 3
    if [[ -f $state_file ]]; then cat -- "$state_file"
    else printf 'inactive\n'; fi
    ;;
  enable|disable|start|stop|restart)
    printf '%s %s\n' "$1" "$unit" >>"${FIXTURE}/events"
    case "$1" in
      enable) [[ ! -e ${FIXTURE}/enable-fails ]] && touch "$enabled_file" ;;
      disable) [[ ! -e ${FIXTURE}/disable-fails ]] && rm -f -- "$enabled_file" ;;
      restart) printf 'active\n' >"$state_file" ;;
      stop) [[ ! -e ${FIXTURE}/stop-fails ]] && printf 'inactive\n' >"$state_file" ;;
      start) printf 'active\n' >"$state_file" ;;
    esac
    ;;
  *) exit 2 ;;
esac
FAKE
    cat >"$dir/loginctl" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
case "${1:-}" in
  show-user)
    [[ ${2:-} =~ ^[0-9]+$ ]] || exit 2
    [[ ${3:-} == --property=Linger && ${4:-} == --value ]] || exit 2
    [[ ! -e "${FIXTURE:?}/query-fails" ]] || exit 1
    [[ -f ${FIXTURE}/linger ]] || printf 'no\n'
    cat -- "${FIXTURE}/linger"
    ;;
  enable-linger)
    [[ ${2:-} =~ ^[0-9]+$ ]] || exit 2
    printf 'enable-linger %s\n' "$2" >>"${FIXTURE}/events"
    [[ ! -e "${FIXTURE:?}/linger-fails" ]] || exit 1
    printf 'yes\n' >"${FIXTURE}/linger"
    ;;
  *) exit 2 ;;
esac
FAKE
    chmod 700 "$dir/systemctl" "$dir/loginctl"
}

# Source the CLI and override the environment-dependent pieces, exactly like
# the OpenCode boot suite does. init_target() is not called when sourcing, so
# the target home and state home are set explicitly before the source.
make_runner() {
    local dir="$1" consent="${2:-yes}"
    cat >"$dir/run.sh" <<RUN
#!/usr/bin/env bash
set -euo pipefail
export HOME="\$AWTARCHY_TEST_HOME"
export XDG_CONFIG_HOME="\$AWTARCHY_TEST_CONFIG"
export XDG_STATE_HOME="\$AWTARCHY_TEST_STATE"
export FIXTURE="\$AWTARCHY_TEST_FIXTURE"
export PATH="\$AWTARCHY_TEST_BIN:\$PATH"
TARGET_HOME="\$AWTARCHY_TEST_HOME"
STATE_HOME="\$AWTARCHY_TEST_STATE"
source <(sed '\$d' "\$AWTARCHY_TEST_CLI")
eval "\$(declare -f ai_thermal_python | sed '1s/ai_thermal_python/ai_thermal_python_real/')"
have() { command -v -- "\$1" >/dev/null 2>&1; }
timeout() { shift; "\$@"; }
sleep() { :; }
ai_confirm() {
    if [[ "$consent" == yes ]]; then
        printf 'confirm yes\n' >>"\$FIXTURE/events"
        return 0
    fi
    printf 'confirm declined\n' >>"\$FIXTURE/events"
    return 1
}
ai_thermal_python() {
    # Only the lifecycle functions are exercised here; the Python health tests
    # run the embedded source directly.
    printf 'lifecycle-only fixture\n'
}
if [[ \${1:-} == -c ]]; then shift; eval "\${1:?}"; fi
RUN
    chmod 700 "$dir/run.sh"
}

run_cli() {
    local runner="$1"; shift
    env AWTARCHY_TEST_CLI="$CLI" AWTARCHY_TEST_HOME="$WORK/home" \
        AWTARCHY_TEST_CONFIG="$WORK/config" AWTARCHY_TEST_STATE="$WORK/state" \
        AWTARCHY_TEST_FIXTURE="$WORK/fixture" AWTARCHY_TEST_BIN="$WORK/bin" \
        bash "$runner" "$@"
}

setup_case() {
    rm -rf -- "$WORK"
    mkdir -p "$WORK/home/.local/bin" "$WORK/config" "$WORK/state" "$WORK/fixture" "$WORK/bin"
    printf '#!/usr/bin/env bash\nexit 0\n' >"$WORK/home/.local/bin/awtarchy"
    chmod 700 "$WORK/home/.local/bin/awtarchy"
    make_fake_bin "$WORK/bin"
    make_runner "$WORK" "$WORK/config" "$WORK/state"
    : >"$WORK/fixture/events"
    printf 'no\n' >"$WORK/fixture/linger"
}

# ---------------------------------------------------------------------------
# 1. Clean install: unit published with managed content, enabled, linger
#    enabled, service started and verified active.
# ---------------------------------------------------------------------------
setup_case
printf 'active\n' >"$WORK/fixture/unit-state"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' \
    >"$WORK/out" 2>&1 || fail "clean install failed: $(cat "$WORK/out")"
unit="$WORK/config/systemd/user/awtarchy-ai-thermal.service"
[[ -f $unit ]] || fail "unit file not published"
[[ ! -L $unit ]] || fail "unit file is a symlink"
[[ $(stat -c %a -- "$unit") == 644 || $(stat -c %a -- "$unit") == 600 ]] \
    || fail "unit file permissions unsafe: $(stat -c %a -- "$unit")"
grep -q 'Description=Awtarchy AI thermal protection monitor' "$unit" || fail "unit description missing"
grep -q 'Restart=on-failure' "$unit" || fail "restart policy missing"
grep -q 'RestartSec=15' "$unit" || fail "restart delay missing"
grep -q 'StartLimitBurst=5' "$unit" || fail "start limit missing"
grep -q 'ExecStart=/usr/bin/bash "%h/.local/bin/awtarchy" ai thermal monitor' "$unit" \
    || fail "exec start missing"
grep -q 'WantedBy=default.target' "$unit" || fail "install target missing"
grep -qx 'enable awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "unit not enabled"
grep -qx 'enable-linger '"$(id -u)" "$WORK/fixture/events" || fail "linger not enabled"
grep -qx 'restart awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "unit not started"
grep -q 'Persistent thermal monitoring is enabled' "$WORK/out" || fail "success message missing"

# Idempotent re-install restarts without duplicating or replacing content.
before="$(cat -- "$unit")"
: >"$WORK/fixture/events"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >/dev/null 2>&1 \
    || fail "re-install failed"
[[ $(cat -- "$unit") == "$before" ]] || fail "re-install changed unit content"
grep -qx 'restart awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "re-install did not restart"

# ---------------------------------------------------------------------------
# 2. State machine query.
# ---------------------------------------------------------------------------
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 \
    || fail "state query failed: $(cat "$WORK/out")"
[[ $(cat -- "$WORK/out") == Persistent ]] || fail "expected Persistent, got: $(cat "$WORK/out")"

# Linger off -> Incomplete.
printf 'no\n' >"$WORK/fixture/linger"
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 || fail "state query failed"
[[ $(cat -- "$WORK/out") == Incomplete ]] || fail "expected Incomplete with linger off, got: $(cat "$WORK/out")"

# Disabled -> Off.
rm -f -- "$WORK/fixture/unit-enabled"
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 || fail "state query failed"
[[ $(cat -- "$WORK/out") == Off ]] || fail "expected Off, got: $(cat "$WORK/out")"

# Unit file absent, transient unit loaded -> Legacy.
rm -f -- "$unit"
printf 'Awtarchy AI thermal protection\n' >"$WORK/fixture/transient-description"
cat >"$WORK/bin/systemctl" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
[[ ${1:-} == --user ]] || exit 100
shift
case "$1" in
  list-unit-files) printf '' ;;
  show)
    shift
    property=""
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --property=*) property="${1#--property=}";;
        -p) property="${2:-}"; shift;;
        --value) ;;
      esac
      shift
    done
    case "$property" in
      LoadState) printf 'loaded\n' ;;
      Description) cat -- "${FIXTURE:?}/transient-description" ;;
      *) printf '\n' ;;
    esac
    ;;
  is-active) printf 'active\n' ;;
  *) exit 2 ;;
esac
FAKE
chmod 700 "$WORK/bin/systemctl"
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 || fail "state query failed"
[[ $(cat -- "$WORK/out") == Legacy ]] || fail "expected Legacy, got: $(cat "$WORK/out")"

# Foreign unit at the same path -> User-managed.
make_fake_bin "$WORK/bin"
printf 'foreign unit\n' >"$unit"
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 || fail "state query failed"
[[ $(cat -- "$WORK/out") == User-managed ]] || fail "expected User-managed, got: $(cat "$WORK/out")"
rm -f -- "$unit"

# No unit anywhere -> Off.
run_cli "$WORK/run.sh" -c 'ai_thermal_unit_state' >"$WORK/out" 2>&1 || fail "state query failed"
[[ $(cat -- "$WORK/out") == Off ]] || fail "expected Off, got: $(cat "$WORK/out")"

# ---------------------------------------------------------------------------
# 3. User-managed unit is never touched by install or remove.
# ---------------------------------------------------------------------------
printf '# user custom unit\n' >"$unit"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >"$WORK/out" 2>&1 \
    && fail "install accepted a user-managed unit"
grep -q 'user-managed' "$WORK/out" || fail "user-managed message missing"
[[ $(cat -- "$unit") == '# user custom unit' ]] || fail "user-managed unit was modified"
run_cli "$WORK/run.sh" -c 'ai_thermal_remove_persistent_monitor' >"$WORK/out" 2>&1 \
    && fail "remove accepted a user-managed unit"
[[ $(cat -- "$unit") == '# user custom unit' ]] || fail "remove modified the user-managed unit"
rm -f -- "$unit"

# ---------------------------------------------------------------------------
# 4. Legacy transient is stopped before the persistent unit is installed.
# ---------------------------------------------------------------------------
printf 'active\n' >"$WORK/fixture/unit-state"
: >"$WORK/fixture/events"
printf 'Awtarchy AI thermal protection\n' >"$WORK/fixture/transient-description"
# Restore the inventory-aware fake whose show answers LoadState/Description from
# the transient fixture when no unit file exists.
cat >"$WORK/bin/systemctl" <<'FAKE'
#!/usr/bin/env bash
set -euo pipefail
[[ ${1:-} == --user ]] || exit 100
shift
unit="${!#}"
unit_file="${XDG_CONFIG_HOME:?}/systemd/user/$unit"
case "$1" in
  daemon-reload) exit 0 ;;
  list-unit-files)
    [[ -e "$unit_file" ]] || exit 0
    if [[ -f ${FIXTURE:?}/unit-enabled ]]; then printf '%s enabled enabled\n' "$unit"
    else printf '%s disabled enabled\n' "$unit"; fi
    ;;
  show)
    shift
    properties=()
    while [[ $# -gt 0 ]]; do
      case "$1" in
        --property=*) properties+=("${1#--property=}");;
        -p) properties+=("${2:-}"); shift;;
        --value) ;;
      esac
      shift
    done
    if [[ ! -e "$unit_file" ]]; then
      for prop in "${properties[@]}"; do
        case "$prop" in
          LoadState) printf 'loaded\n' ;;
          Description) cat -- "${FIXTURE:?}/transient-description" ;;
        esac
      done
      exit 0
    fi
    for prop in "${properties[@]}"; do
      case "$prop" in
        Description) printf 'Awtarchy AI thermal protection monitor\n' ;;
        LoadState) printf 'loaded\n' ;;
        FragmentPath) printf 'FragmentPath=%s\n' "$unit_file" ;;
        DropInPaths) printf 'DropInPaths=\n' ;;
      esac
    done
    ;;
  is-active)
    if [[ -f ${FIXTURE:?}/unit-state ]]; then cat -- "$FIXTURE/unit-state"
    else printf 'inactive\n'; fi
    ;;
  stop)
    printf 'stop %s\n' "$unit" >>"${FIXTURE}/events"
    [[ ! -e "$FIXTURE/stop-fails" ]] || exit 1
    printf 'inactive\n' >"$FIXTURE/unit-state"
    ;;
  restart|start)
    printf '%s %s\n' "$1" "$unit" >>"${FIXTURE}/events"
    printf 'active\n' >"$FIXTURE/unit-state"
    ;;
  enable)
    printf 'enable %s\n' "$unit" >>"${FIXTURE}/events"
    touch "$FIXTURE/unit-enabled"
    ;;
  disable)
    printf 'disable %s\n' "$unit" >>"${FIXTURE}/events"
    [[ ! -e "$FIXTURE/disable-fails" ]] || exit 1
    rm -f -- "$FIXTURE/unit-enabled"
    ;;
  *) exit 2 ;;
esac
FAKE
chmod 700 "$WORK/bin/systemctl"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >"$WORK/out" 2>&1 \
    || fail "legacy migration failed: $(cat "$WORK/out")"
grep -qx 'stop awtarchy-ai-thermal.service' "$WORK/fixture/events" \
    || fail "transient unit was not stopped"
[[ -f $unit ]] || fail "persistent unit not installed during migration"

# Foreign transient description: the install must refuse and leave it running.
rm -f -- "$unit" "$WORK/fixture/unit-enabled"
: >"$WORK/fixture/events"
printf 'some other service\n' >"$WORK/fixture/transient-description"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >"$WORK/out" 2>&1 \
    && fail "install proceeded over a foreign transient unit"
grep -q 'used by another service' "$WORK/out" || fail "foreign-service message missing"
[[ ! -f $unit ]] || fail "unit installed despite foreign transient"
grep -qx 'stop awtarchy-ai-thermal.service' "$WORK/fixture/events" \
    && fail "foreign transient unit was stopped"
rm -f -- "$WORK/fixture/transient-description"

# ---------------------------------------------------------------------------
# 5. Linger failure rolls back enablement when the unit was previously Off.
# ---------------------------------------------------------------------------
printf 'no\n' >"$WORK/fixture/linger"
touch "$WORK/fixture/linger-fails"
# The legacy transient is still loaded; give it back the owned description so
# the migration proceeds to the linger step.
printf 'Awtarchy AI thermal protection\n' >"$WORK/fixture/transient-description"
: >"$WORK/fixture/events"
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >"$WORK/out" 2>&1 \
    && fail "install succeeded despite linger failure"
grep -q 'lingering' "$WORK/out" || fail "linger failure message missing"
grep -qx 'disable awtarchy-ai-thermal.service' "$WORK/fixture/events" \
    || fail "enablement was not rolled back"
[[ ! -e $unit ]] || fail "unit file was not removed during rollback"
rm -f -- "$WORK/fixture/linger-fails"

# ---------------------------------------------------------------------------
# 6. Remove: stop, disable, delete, reload; lingering untouched.
# ---------------------------------------------------------------------------
printf 'yes\n' >"$WORK/fixture/linger"
# The rollback removed the unit file; reinstall so removal has a target.
run_cli "$WORK/run.sh" -c 'ai_thermal_install_persistent_monitor' >"$WORK/out" 2>&1 \
    || fail "reinstall before remove failed: $(cat "$WORK/out")"
for operation in stop disable; do
    touch "$WORK/fixture/$operation-fails"
    if run_cli "$WORK/run.sh" -c 'ai_thermal_remove_persistent_monitor' >"$WORK/out" 2>&1; then
        fail "remove accepted a failed $operation"
    fi
    [[ -f $unit && -f $WORK/fixture/unit-enabled ]] || fail "unit lost after failed $operation"
    rm -f -- "$WORK/fixture/$operation-fails"
done
: >"$WORK/fixture/events"
run_cli "$WORK/run.sh" -c 'ai_thermal_remove_persistent_monitor' >"$WORK/out" 2>&1 \
    || fail "remove failed: $(cat "$WORK/out")"
[[ ! -e $unit ]] || fail "unit file still present after remove"
grep -qx 'stop awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "unit not stopped"
grep -qx 'disable awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "unit not disabled"
grep -q 'linger' "$WORK/out" || fail "lingering-unchanged message missing"
grep -q 'unchanged' "$WORK/out" || fail "lingering-unchanged message missing"
[[ $(cat -- "$WORK/fixture/linger") == yes ]] || fail "linger was modified by remove"

# ---------------------------------------------------------------------------
# 7. CLI persist status/enable/disable routing and consent.
# ---------------------------------------------------------------------------
setup_case
run_cli "$WORK/run.sh" -c 'ai_thermal_persist status' >"$WORK/out" 2>&1 || fail "persist status failed"
grep -q 'Off' "$WORK/out" || fail "status does not report Off"
# Consent declined: nothing is installed.
make_runner "$WORK" no
run_cli "$WORK/run.sh" -c 'ai_thermal_persist enable' >"$WORK/out" 2>&1 || fail "declined consent errored"
grep -q 'confirm declined' "$WORK/fixture/events" || fail "enable did not ask for consent"
[[ ! -e $unit ]] || fail "unit installed without consent"
run_cli "$WORK/run.sh" -c 'ai_thermal_persist disable' >"$WORK/out" 2>&1 || fail "declined disable errored"
grep -q 'confirm declined' "$WORK/fixture/events" || fail "disable did not ask for consent"

# ---------------------------------------------------------------------------
# 8. Python supervisor health warnings (embedded source, fake unit queries).
# ---------------------------------------------------------------------------
PY_TEST_DIR="$WORK/py"
mkdir -p "$PY_TEST_DIR"
extract_python() {
    python3 - "$CLI" "$PY_TEST_DIR/thermal.py" <<'PY'
import sys
text = open(sys.argv[1], encoding="utf-8").read()
tag = "AWTARCHY_THERMAL_PY"
marker = "  cat <<'%s'\n" % tag
start = text.index(marker) + len(marker)
end = text.index("\n%s\n" % tag, start)
# The embedded source already carries its __main__ guard.
open(sys.argv[2], "w", encoding="utf-8").write(text[start:end + 1])
PY
}
extract_python

py_run() {
    # All arguments are thermal actions/parameters, e.g. "bar", "summary",
    # or "policy bounds warn_offset".
    env -i PATH="$WORK/bin:/usr/bin:/bin" HOME="$WORK/home" \
        XDG_CONFIG_HOME="$WORK/config" XDG_STATE_HOME="$WORK/state" \
        FIXTURE="$WORK/fixture" \
        python3 -I -B "$PY_TEST_DIR/thermal.py" \
        "$WORK/state/awtarchy/ai-thermal" "$WORK/launcher" "$@"
}

# Create a fake launcher so the embedded monitor/backend wiring stays inert.
printf '#!/usr/bin/env bash\nexit 0\n' >"$WORK/launcher"
chmod 700 "$WORK/launcher"

# An enabled configuration with no monitor and no unit file must warn about
# both the missing monitor and the non-persistent lifecycle.
rm -f -- "$WORK/fixture/unit-state"
mkdir -p "$WORK/state/awtarchy/ai-thermal"
cat >"$WORK/state/awtarchy/ai-thermal/thermal-protection.json" <<'JSON'
{"schema": 1, "enabled": true, "gpus": ["hwmon0"],
 "policy": {"warn_offset": 25, "intervene_offset": 15, "critical_margin": 10,
            "debounce_samples": 3, "interval_seconds": 5}}
JSON
printf 'no\n' >"$WORK/fixture/linger"

py_run bar >"$WORK/out" 2>&1 || fail "bar action failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "bar health warnings wrong"
import json, sys
bar = json.load(open(sys.argv[1]))
assert bar["enabled"] is True, bar
assert bar["monitor_running"] is False, bar
assert bar["monitor_persistence"] == "none", bar
assert bar["stale"] is False, bar
assert any("monitor is not running" in w for w in bar["warnings"]), bar
assert any("not survive a reboot" in w for w in bar["warnings"]), bar
PY

# A running monitor with a stale state snapshot is reported as stale.
printf '{"updated": 1, "gpus": []}\n' >"$WORK/state/awtarchy/ai-thermal/state.json"
printf '%d\n' "$$" >"$WORK/state/awtarchy/ai-thermal/monitor.pid"
py_run bar >"$WORK/out" 2>&1 || fail "bar action failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "stale detection wrong"
import json, sys
bar = json.load(open(sys.argv[1]))
assert bar["monitor_running"] is True, bar
assert bar["stale"] is True, bar
assert any("not refreshed" in w for w in bar["warnings"]), bar
PY
rm -f -- "$WORK/state/awtarchy/ai-thermal/monitor.pid" "$WORK/state/awtarchy/ai-thermal/state.json"

# Summary must never say plain "Enabled, monitor not running" for the
# attention state.
py_run summary >"$WORK/out" 2>&1 || fail "summary failed"
grep -q 'monitor NOT running' "$WORK/out" || fail "summary attention state missing: $(cat "$WORK/out")"

# A failed unit runtime with a live (but freshly refreshing) monitor is
# reported honestly as failed.
printf 'failed\n' >"$WORK/fixture/unit-state"
printf '%d\n' "$$" >"$WORK/state/awtarchy/ai-thermal/monitor.pid"
python3 - "$WORK/state/awtarchy/ai-thermal/state.json" <<'PY'
import json, sys, time
json.dump({"updated": int(time.time()), "gpus": []}, open(sys.argv[1], "w"))
PY
py_run summary >"$WORK/out" 2>&1 || fail "summary failed"
grep -q 'monitor unit FAILED' "$WORK/out" || fail "failed-unit summary missing: $(cat "$WORK/out")"
rm -f -- "$WORK/fixture/unit-state" "$WORK/state/awtarchy/ai-thermal/monitor.pid" \
      "$WORK/state/awtarchy/ai-thermal/state.json"

# Legacy transient mode is flagged for migration.
printf 'active\n' >"$WORK/fixture/unit-state"
py_run bar >"$WORK/out" 2>&1 || fail "bar action failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "legacy transient detection wrong"
import json, sys
bar = json.load(open(sys.argv[1]))
assert bar["monitor_persistence"] == "legacy-transient", bar
assert any("retired transient lifecycle" in w for w in bar["warnings"]), bar
PY
rm -f -- "$WORK/fixture/unit-state"

# Installed but disabled unit is distinguished from not installed.
printf 'inactive\n' >"$WORK/fixture/unit-state"
# Install the managed unit content through the same generator the CLI uses.
python3 - "$CLI" "$WORK/config/systemd/user/awtarchy-ai-thermal.service" <<'PY'
import sys, os
text = open(sys.argv[1], encoding="utf-8").read()
tag = "AWTARCHY_THERMAL_UNIT"
marker = "  cat <<'%s'\n" % tag
start = text.index(marker) + len(marker)
end = text.index("\n%s\n" % tag, start)
os.makedirs(os.path.dirname(sys.argv[2]), exist_ok=True)
open(sys.argv[2], "w", encoding="utf-8").write(text[start:end + 1])
PY
# The fake systemctl reports the unit as disabled when no enable marker exists.
rm -f -- "$WORK/fixture/unit-enabled"
py_run bar >"$WORK/out" 2>&1 || fail "bar action failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "not-enabled detection wrong"
import json, sys
bar = json.load(open(sys.argv[1]))
assert bar["monitor_persistence"] == "not-enabled", bar
assert any("installed but not enabled" in w for w in bar["warnings"]), bar
PY
rm -f -- "$WORK/config/systemd/user/awtarchy-ai-thermal.service"

# Disabled protection is silent even with no monitor (no false alarm).
python3 - "$WORK/state/awtarchy/ai-thermal/thermal-protection.json" <<'PY'
import json, sys
path = sys.argv[1]
config = json.load(open(path))
config["enabled"] = False
json.dump(config, open(path, "w"))
PY
py_run bar >"$WORK/out" 2>&1 || fail "bar action failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "disabled protection must not warn"
import json, sys
bar = json.load(open(sys.argv[1]))
assert bar["enabled"] is False, bar
assert bar["warnings"] == [], bar
PY

# Conservative defaults are within the documented bounds.
py_run policy bounds warn_offset >"$WORK/out" 2>&1 || fail "bounds failed"
grep -q '5-30' "$WORK/out" || fail "warn bounds wrong: $(cat "$WORK/out")"
py_run policy bounds intervene_offset >"$WORK/out" 2>&1 || fail "bounds failed"
grep -q '2-15' "$WORK/out" || fail "intervene bounds wrong: $(cat "$WORK/out")"
py_run policy bounds critical_margin >"$WORK/out" 2>&1 || fail "bounds failed"
grep -q '2-15' "$WORK/out" || fail "critical_margin bounds wrong: $(cat "$WORK/out")"

# ---------------------------------------------------------------------------
# 9. Process-level workload scan (SSH/direct launch detection, issue #77).
#    Exercises the real ai_thermal_backends embedded scanner against an
#    isolated fixture process tree; the #67/#69 service classifiers are
#    overridden so only the scan behavior is under test.
# ---------------------------------------------------------------------------
setup_case
proc_root="$WORK/home/proc-fixture"
mkdir -p "$proc_root/1234" "$proc_root/5678/bin"
printf '#!/bin/sh\n' >"$WORK/home/llama-server"
chmod 700 "$WORK/home/llama-server"
ln -s "$WORK/home/llama-server" "$proc_root/1234/exe"
# A non-allowlisted process must be ignored by the fixed allowlist.
printf '#!/bin/sh\n' >"$proc_root/5678/bin/some-other-app"
chmod 700 "$proc_root/5678/bin/some-other-app"
ln -s "$proc_root/5678/bin/some-other-app" "$proc_root/5678/exe"

# Expand the fixture home inside the run_cli child shell, not this shell.
# shellcheck disable=SC2016
run_cli "$WORK/run.sh" -c '
ai_local_service_state() { printf "Stopped\n"; }
ai_llama_detect() { printf "UNAVAILABLE\n"; }
ai_llama_state_from_row() { printf "Unknown\n"; }
export AWTARCHY_THERMAL_PROC_ROOT="$AWTARCHY_TEST_HOME/proc-fixture"
ai_thermal_backends
' >"$WORK/out" 2>&1 || fail "backends scan failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "process scan result wrong"
import json, sys
value = json.load(open(sys.argv[1]))
assert value["processes"] == ["llama-server"], value
assert value["running"] == [], value
assert value["llama_cpp"] == "Unknown", value
assert value["ollama"] == "Stopped", value
PY

# The real /proc tree is never a fixture root: the scan fails closed.
run_cli "$WORK/run.sh" -c '
ai_local_service_state() { printf "Stopped\n"; }
ai_llama_detect() { printf "UNAVAILABLE\n"; }
ai_llama_state_from_row() { printf "Unknown\n"; }
export AWTARCHY_THERMAL_PROC_ROOT=/proc
ai_thermal_backends
' >"$WORK/out" 2>&1 && fail "real /proc was accepted as a fixture root"
grep -q "invalid thermal process fixture root" "$WORK/out" || fail "fail-closed message missing"

# No override means the real /proc scan: it must run and return a valid JSON
# inventory without touching any matched process.
run_cli "$WORK/run.sh" -c '
ai_local_service_state() { printf "Stopped\n"; }
ai_llama_detect() { printf "UNAVAILABLE\n"; }
ai_llama_state_from_row() { printf "Unknown\n"; }
ai_thermal_backends
' >"$WORK/out" 2>&1 || fail "real /proc scan failed: $(cat "$WORK/out")"
python3 - "$WORK/out" <<'PY' || fail "real /proc scan shape wrong"
import json, sys
value = json.load(open(sys.argv[1]))
assert isinstance(value["processes"], list), value
assert all(isinstance(item, str) for item in value["processes"]), value
PY

# ---------------------------------------------------------------------------
# 10. Repeated-enable helper staging (issue #117): a verified existing helper
#    and rule are reused when the recovery journal is settled; stale artifacts
#    are rebuilt inside the same authenticated transaction; a pending recovery
#    record or partial artifacts fail closed without deleting anything. The
#    PATH-intercepting fake sudo maps absolute system paths into a fixture
#    sysroot and records every invocation; no real sudo or root is involved.
# ---------------------------------------------------------------------------
setup_case
stage_helper_path="/usr/local/libexec/awtarchy/thermal-fan-helper"
stage_journal_dir="/var/lib/awtarchy/thermal-fan"
stage_user="$(/usr/bin/id -un)"
stage_expected_rule="${stage_user} ALL=(root) NOPASSWD: ${stage_helper_path} write-max *, ${stage_helper_path} restore *, ${stage_helper_path} pending"

# The canonical helper source, extracted from the CLI under test.
run_cli "$WORK/run.sh" -c 'ai_thermal_helper_source' >"$WORK/helper-source.py" \
    || fail "helper source extraction failed"
[[ -s "$WORK/helper-source.py" ]] || fail "empty helper source extraction"
stage_source_hash="$(sha256sum -- "$WORK/helper-source.py" | awk '{print $1}')"

cat >"$WORK/bin/sudo" <<'FAKE'
#!/usr/bin/env bash
set -uo pipefail
SYSROOT="${STAGE_SYSROOT:?}"
printf '%s\n' "sudo $*" >>"${STAGE_SUDO_LOG:-/dev/null}"
# Strip sudo's own options (-v, -n, --) before dispatching.
while [[ $# -gt 0 ]]; do
  if [[ "$1" == "--" || "$1" == -* ]]; then shift; else break; fi
done
[[ $# -gt 0 ]] || exit 0
cmd="$1"; shift
case "$cmd" in
  *thermal-fan-helper*)
    op="${1:-}"
    case "$op" in
      pending)
        if [[ -e ${STAGE_PENDING:-/nonexistent} ]]; then
          printf '{"pending": true}\n'
        else
          printf '{"pending": false}\n'
        fi
        ;;
      revoke-authorization)
        rm -f -- "$SYSROOT${STAGE_JOURNAL_DIR}/authorization.json"
        ;;
      reset-released) printf '{"ok": true}\n' ;;
      *)
        printf '{"ok": false, "error": "invalid fan helper arguments"}\n'
        exit 1
        ;;
    esac
    ;;
  /usr/bin/test)
    flag="${1:-}"; target="${2:-}"
    [[ -n $target ]] || exit 2
    target="$SYSROOT$target"
    case "$flag" in
      -d) [[ -d $target ]] ;;
      -e) [[ -e $target ]] ;;
      -L) [[ -L $target ]] ;;
      *) exit 2 ;;
    esac
    ;;
  /usr/bin/cat)
    [[ "${1:-}" == "--" ]] && shift
    cat -- "$SYSROOT${1:?}"
    ;;
  /usr/bin/sha256sum)
    [[ "${1:-}" == "--" ]] && shift
    sha256sum -- "$SYSROOT${1:?}"
    ;;
  /usr/bin/install)
    dirs=false; mode=""; args=()
    while [[ $# -gt 0 ]]; do
      case "$1" in
        -d) dirs=true ;;
        -m) mode="${2:-}"; shift ;;
        -o|-g) shift ;;
        *) args+=("$1") ;;
      esac
      shift
    done
    if [[ $dirs == true ]]; then
      for target in "${args[@]}"; do mkdir -p -- "$SYSROOT$target"; done
    else
      mkdir -p -- "$(dirname -- "$SYSROOT${args[1]}")"
      cp -- "${args[0]}" "$SYSROOT${args[1]}"
      [[ -z $mode ]] || chmod "$mode" "$SYSROOT${args[1]}"
    fi
    ;;
  /usr/bin/mktemp)
    pattern="${1:?}"
    mkdir -p -- "$(dirname -- "$SYSROOT$pattern")"
    created="$(mktemp "$SYSROOT$pattern")" || exit 1
    printf '%s\n' "${created#"$SYSROOT"}"
    ;;
  /usr/bin/stat)
    [[ ${1:-} == -c && ${3:-} == -- ]] || exit 2
    target="$SYSROOT${4:?}"
    # Simulate root ownership for files created through the fixture sudo;
    # permission bits and file existence are still read from disk.
    mode="$(stat -c %a -- "$target")" || exit 1
    case "$2" in
      %u:%a) printf '0:%s\n' "$mode" ;;
      %u:%g:%a) printf '0:0:%s\n' "$mode" ;;
      *) exit 2 ;;
    esac
    ;;
  /usr/bin/tee)
    [[ ${1:-} == -- && ${2:-} == /etc/sudoers.d/.awtarchy-thermal-fan-* ]] || exit 2
    [[ -f "$SYSROOT$2" && ! -L "$SYSROOT$2" ]] || exit 2
    tee -- "$SYSROOT$2" || exit 1
    if [[ -e "$SYSROOT/alter-policy" ]]; then
      printf '# unexpected fixture bytes\n' >>"$SYSROOT$2"
    fi
    ;;
  /usr/bin/chown)
    [[ ${1:-} == root:root && ${2:-} == -- ]] || exit 2
    [[ -f "$SYSROOT${3:?}" ]]
    ;;
  /usr/bin/chmod)
    [[ ${1:-} == 0440 && ${2:-} == -- ]] || exit 2
    chmod "$1" -- "$SYSROOT${3:?}"
    ;;
  /usr/bin/ln)
    [[ "${1:-}" == "-T" ]] && shift
    [[ "${1:-}" == "--" ]] && shift
    if [[ ${2:-} == /etc/sudoers.d/awtarchy-thermal-fan-* && -e "$SYSROOT/policy-collision" ]]; then
      printf 'competing fixture policy\n' >"$SYSROOT$2"
    fi
    ln -T -- "$SYSROOT${1:?}" "$SYSROOT${2:?}"
    ;;
  /usr/bin/rm)
    [[ "${1:-}" == "-f" ]] && shift
    [[ "${1:-}" == "--" ]] && shift
    rm -f -- "$SYSROOT${1:?}"
    ;;
  /usr/bin/flock)
    [[ "$1 $2 $3" == "-w 5 --" ]] || exit 2
    shift 4
    "$0" "$@"
    ;;
  /usr/bin/head)
    while [[ "${1:-}" == -n* ]]; do shift; done
    [[ "${1:-}" == "--" ]] && shift
    head -n1 -- "$SYSROOT${1:?}"
    ;;
  /usr/sbin/visudo)
    [[ "${1:-}" == "-cf" && ${2:-} == /etc/sudoers.d/.awtarchy-thermal-fan-* ]] || exit 2
    [[ ! -e "$SYSROOT/reject-policy" ]] || exit 1
    [[ -f "$SYSROOT$2" && ! -L "$SYSROOT$2" && $(stat -c %a -- "$SYSROOT$2") == 440 ]] || exit 1
    grep -q . -- "$SYSROOT$2"
    ;;
  *)
    printf 'unexpected fake sudo command: %s\n' "$cmd" >&2
    exit 2
    ;;
esac
FAKE
chmod 700 "$WORK/bin/sudo"

stage_reset() {
    rm -rf -- "$WORK/stage"
    mkdir -p "$WORK/stage/sysroot/usr/local/libexec/awtarchy" \
        "$WORK/stage/sysroot/etc/sudoers.d" \
        "$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan"
    : >"$WORK/stage/sudo.log"
    rm -f -- "$WORK/stage/pending"
}

stage_run() {
    export STAGE_SYSROOT="$WORK/stage/sysroot"
    export STAGE_SUDO_LOG="$WORK/stage/sudo.log"
    export STAGE_PENDING="$WORK/stage/pending"
    export STAGE_JOURNAL_DIR="$stage_journal_dir"
    run_cli "$WORK/run.sh" -c '
export USER=spoofed-user SUDO_USER=spoofed-sudo-user
ai_thermal_stage_helper
' >"$WORK/out" 2>&1
}

# 10a. Settled journal with a verified matching helper and rule: reuse, with
# no revocation, removal or restaging of anything.
stage_reset
cp -- "$WORK/helper-source.py" "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
chmod 0755 "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
printf '%s\n' "$stage_expected_rule" \
    >"$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
chmod 0440 "$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
printf '{"schema": 1, "authorized": []}\n' \
    >"$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json"
stage_run || fail "reuse failed: $(cat "$WORK/out")"
grep -q "Reusing the existing verified thermal fan helper and authorization." "$WORK/out" \
    || fail "reuse message missing: $(cat "$WORK/out")"
! grep -q "revoke-authorization" "$WORK/stage/sudo.log" || fail "reuse revoked authorization"
! grep -q " install" "$WORK/stage/sudo.log" || fail "reuse restaged artifacts"
! grep -q " rm -f" "$WORK/stage/sudo.log" || fail "reuse removed artifacts"
[[ -f "$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json" ]] \
    || fail "reuse deleted the authorization record"

# The successful reuse above ran with conflicting USER and SUDO_USER hints.
# The real account must also govern revocation; a different fixture policy
# must never be selected by environment variables.
spoof_policy="$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-spoofed-sudo-user"
printf 'unrelated fixture policy\n' >"$spoof_policy"
run_cli "$WORK/run.sh" -c '
export USER=spoofed-user SUDO_USER=spoofed-sudo-user
ai_thermal_unstage_helper
' >"$WORK/out" 2>&1 || fail "policy revocation failed: $(cat "$WORK/out")"
[[ ! -e "$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}" ]] || fail "real-user policy remained after revocation"
[[ $(cat "$spoof_policy") == 'unrelated fixture policy' ]] || fail "spoofed-user policy changed"

# A direct thermal helper invocation must ignore untrusted module search
# paths. Invalid arguments test startup without touching any system device.
mkdir -p "$WORK/module-shadow"
printf '%s\n' 'raise RuntimeError("unexpected user module imported")' >"$WORK/module-shadow/re.py"
chmod 0700 "$WORK/helper-source.py"
if PYTHONPATH="$WORK/module-shadow" "$WORK/helper-source.py" >"$WORK/out" 2>&1; then
    fail "invalid helper arguments accepted"
fi
grep -Fq 'invalid fan helper arguments' "$WORK/out" || fail "thermal helper startup affected by PYTHONPATH"

# 10b. Settled journal with stale helper content and a mismatched rule:
# rebuild inside the same transaction and end with verified artifacts.
stage_reset
printf '%s\n# stale fixture content\n' \
    "$(cat "$WORK/helper-source.py")" \
    >"$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
chmod 0755 "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
printf 'someone ALL=(root) NOPASSWD: /bin/sh\n' \
    >"$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
printf '{"schema": 1, "authorized": []}\n' \
    >"$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json"
stage_run || fail "rebuild failed: $(cat "$WORK/out")"
grep -q "does not match this Awtarchy version; rebuilding it." "$WORK/out" \
    || fail "rebuild message missing: $(cat "$WORK/out")"
grep -q "revoke-authorization" "$WORK/stage/sudo.log" || fail "rebuild did not revoke first"
stage_new_hash="$(sha256sum -- "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper" | awk '{print $1}')"
[[ $stage_new_hash == "$stage_source_hash" ]] || fail "rebuilt helper content does not match the validated source"
[[ "$(cat "$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}")" == "$stage_expected_rule" ]] \
    || fail "rebuilt rule does not match: $(cat "$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}")"
grep -q "Trusted thermal fan helper installed and authorized for fan writes only." "$WORK/out" \
    || fail "rebuild success message missing: $(cat "$WORK/out")"

# Verify the exact staged root-policy path is validated and linked into place,
# never copied from a writable user temporary path after validation.
policy="$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
[[ $(stat -c %a -- "$policy") == 440 ]] || fail "installed policy must be read-only"
grep -Fq "sudo /usr/bin/mktemp /etc/sudoers.d/.awtarchy-thermal-fan-${stage_user}." "$WORK/stage/sudo.log" || fail "policy was not created by root"
grep -Fq "sudo /usr/sbin/visudo -cf /etc/sudoers.d/.awtarchy-thermal-fan-${stage_user}." "$WORK/stage/sudo.log" || fail "validation did not use root staging"
grep -F "sudo /usr/bin/ln -T -- /etc/sudoers.d/.awtarchy-thermal-fan-${stage_user}." "$WORK/stage/sudo.log" | grep -Fq " /etc/sudoers.d/awtarchy-thermal-fan-${stage_user}" || fail "validated policy was not published atomically"
[[ -z $(find "$WORK/stage/sysroot/etc/sudoers.d" -maxdepth 1 -name '.awtarchy-thermal-fan-*' -print) ]] || fail "policy staging leaked after success"

# An unsafe policy directory or failed visudo must not install either artifact.
stage_reset
chmod 0777 "$WORK/stage/sysroot/etc/sudoers.d"
stage_run && fail "unsafe policy directory accepted"
[[ ! -e "$WORK/stage/sysroot$stage_helper_path" && ! -e "$policy" ]] || fail "unsafe directory activated artifacts"
stage_reset
printf 'unrelated fixture file\n' >"$WORK/stage/sysroot/other-policy"
ln -s "$WORK/stage/sysroot/other-policy" "$policy"
stage_run && fail "symlinked policy accepted"
[[ -L "$policy" && $(cat "$policy") == 'unrelated fixture file' ]] || fail "symlinked policy changed"
[[ ! -e "$WORK/stage/sysroot$stage_helper_path" ]] || fail "symlinked policy activated a helper"
stage_reset
touch "$WORK/stage/sysroot/alter-policy"
stage_run && fail "modified staged policy accepted"
[[ ! -e "$WORK/stage/sysroot$stage_helper_path" && ! -e "$policy" ]] || fail "modified policy activated artifacts"
[[ -z $(find "$WORK/stage/sysroot/etc/sudoers.d" -maxdepth 1 -name '.awtarchy-thermal-fan-*' -print) ]] || fail "modified policy staging leaked"
stage_reset
touch "$WORK/stage/sysroot/reject-policy"
stage_run && fail "invalid policy was accepted"
[[ ! -e "$WORK/stage/sysroot$stage_helper_path" && ! -e "$policy" ]] || fail "invalid policy activated artifacts"
[[ -z $(find "$WORK/stage/sysroot/etc/sudoers.d" -maxdepth 1 -name '.awtarchy-thermal-fan-*' -print) ]] || fail "invalid policy staging leaked"

# If another administrator creates a policy before publication, the atomic
# no-clobber operation must refuse it and not delete the competing policy.
stage_reset
touch "$WORK/stage/sysroot/policy-collision"
stage_run && fail "competing policy was overwritten"
[[ $(cat "$policy") == 'competing fixture policy' ]] || fail "competing policy removed or replaced"
[[ ! -e "$WORK/stage/sysroot$stage_helper_path" ]] || fail "policy collision left staged helper active"
[[ -z $(find "$WORK/stage/sysroot/etc/sudoers.d" -maxdepth 1 -name '.awtarchy-thermal-fan-*' -print) ]] || fail "policy collision staging leaked"

# 10c. Pending recovery journal: fail closed, keep the authorization record,
# and give an actionable message instead of the opaque historical error.
stage_reset
cp -- "$WORK/helper-source.py" "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
chmod 0755 "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper"
printf '%s\n' "$stage_expected_rule" \
    >"$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
printf '{"schema": 1, "authorized": [{"pci": "0000:03:00.0", "channels": [1]}]}\n' \
    >"$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json"
touch "$WORK/stage/pending"
stage_run && fail "pending journal did not block the repeated enable"
grep -q "Previous fan intervention recovery is pending" "$WORK/out" \
    || fail "pending message missing: $(cat "$WORK/out")"
grep -q "No recovery record was deleted." "$WORK/out" || fail "pending guidance missing"
! grep -q "A previous thermal fan helper or authorization is present" "$WORK/out" \
    || fail "opaque historical error resurfaced"
[[ -f "$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json" ]] \
    || fail "pending path deleted the authorization record"
! grep -q "revoke-authorization" "$WORK/stage/sudo.log" || fail "pending path revoked authorization"

# 10d. Partial artifacts (authorization or rule without the trusted helper):
# fail closed and change nothing.
stage_reset
printf '{"schema": 1, "authorized": []}\n' \
    >"$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json"
printf '%s\n' "$stage_expected_rule" \
    >"$WORK/stage/sysroot/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
stage_run && fail "partial artifacts did not block the enable"
grep -q "installation is incomplete" "$WORK/out" || fail "partial message missing: $(cat "$WORK/out")"
[[ -f "$WORK/stage/sysroot/var/lib/awtarchy/thermal-fan/authorization.json" ]] \
    || fail "partial path deleted the authorization record"
[[ ! -e "$WORK/stage/sysroot/usr/local/libexec/awtarchy/thermal-fan-helper" ]] \
    || fail "partial path staged a helper"

# 11. Exercise the entire existing-enabled repair transaction, not just the
# helper-staging function. Reproduce the field failure where staging succeeded
# before the Python enable action rejected the already-enabled configuration.
# A real config/detection program runs with fake hwmon, systemd and sudo.
make_runner "$WORK" yes
stage_reset
cp -- "$WORK/helper-source.py" "$STAGE_SYSROOT$stage_helper_path"
printf '# stale helper\n' >>"$STAGE_SYSROOT$stage_helper_path"
chmod 0755 "$STAGE_SYSROOT$stage_helper_path"
printf '%s\n' "$stage_expected_rule" >"$STAGE_SYSROOT/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
printf '{"schema": 1, "authorized": [{"pci": "0000:03:00.0", "channels": [1]}]}\n' >"$STAGE_SYSROOT$stage_journal_dir/authorization.json"
mkdir -p "$WORK/hwmon/hwmon3" "$WORK/pci/0000:03:00.0" "$WORK/state/awtarchy/ai-thermal"
ln -s "$WORK/pci/0000:03:00.0" "$WORK/hwmon/hwmon3/device"
printf 'amdgpu\n' >"$WORK/hwmon/hwmon3/name"
printf '29000\n' >"$WORK/hwmon/hwmon3/temp1_input"
printf '100000\n' >"$WORK/hwmon/hwmon3/temp1_crit"
printf '0\n' >"$WORK/hwmon/hwmon3/pwm1"
printf '2\n' >"$WORK/hwmon/hwmon3/pwm1_enable"
printf '255\n' >"$WORK/hwmon/hwmon3/pwm1_max"
printf '0\n' >"$WORK/hwmon/hwmon3/fan1_input"
chmod 0444 "$WORK/hwmon/hwmon3/pwm1" "$WORK/hwmon/hwmon3/pwm1_enable"
# Another detected AMD GPU must not be selected/authorized during repair.
mkdir -p "$WORK/hwmon/hwmon4" "$WORK/pci/0000:04:00.0"
cp -p "$WORK/hwmon/hwmon3/"{name,temp1_input,temp1_crit,pwm1,pwm1_enable,pwm1_max,fan1_input} "$WORK/hwmon/hwmon4/"
ln -s "$WORK/pci/0000:04:00.0" "$WORK/hwmon/hwmon4/device"
export AWTARCHY_THERMAL_HWMON_ROOT="$WORK/hwmon"
export AWTARCHY_THERMAL_FAN_HELPER="$STAGE_SYSROOT$stage_helper_path"
# Expand fixture variables in the run_cli child shell, not here.
# shellcheck disable=SC2016
repair_cli='export USER=spoofed-user SUDO_USER=spoofed-sudo-user; STATE_HOME="$AWTARCHY_TEST_STATE"; TARGET_HOME="$AWTARCHY_TEST_HOME"; ai_thermal_launcher() { printf "%s\n" "$AWTARCHY_TEST_CLI"; }; ai_thermal_python() { ai_thermal_python_real "$@"; };'
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python enable --gpus 0000:03:00.0; ai_thermal_python workload-mode set any; ai_thermal_python policy set warn_offset 30; ai_thermal_install_persistent_monitor" >"$WORK/out" 2>&1 || fail "repair fixture setup failed: $(cat "$WORK/out")"
repair_config="$WORK/state/awtarchy/ai-thermal/thermal-protection.json"
cp "$repair_config" "$WORK/config-before.json"
: >"$WORK/fixture/events"
  : >"$STAGE_SUDO_LOG"
# A read-only compatibility status must notice the exact field mismatch before
# any Max fan request or sudo invocation. The aged helper is real fixture text.
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python repair-status" >"$WORK/out" 2>&1 || fail "compatibility status failed: $(cat "$WORK/out")"
[[ $(cat "$WORK/out") == "Helper update required" ]] || fail "stale helper not detected: $(cat "$WORK/out")"
[[ ! -s "$STAGE_SUDO_LOG" ]] || fail "compatibility status invoked sudo"
run_cli "$WORK/run.sh" -c "$repair_cli menu_choose() { printf '%s\n' "\$@"; return 1; }; ai_thermal_menu" >"$WORK/out" 2>&1 || fail "GPU menu compatibility display failed: $(cat "$WORK/out")"
grep -Fxq 'Protection [Enabled]' "$WORK/out" || fail "enabled protection menu toggle disappeared"
grep -Fxq 'Repair fan control [Helper update required]' "$WORK/out" || fail "GPU menu did not expose the actionable stale helper state"
[[ ! -s "$STAGE_SUDO_LOG" ]] || fail "opening GPU Manager invoked sudo"

run_cli_tty() {
    env AWTARCHY_TEST_CLI="$CLI" AWTARCHY_TEST_HOME="$WORK/home" \
        AWTARCHY_TEST_CONFIG="$WORK/config" AWTARCHY_TEST_STATE="$WORK/state" \
        AWTARCHY_TEST_FIXTURE="$WORK/fixture" AWTARCHY_TEST_BIN="$WORK/bin" \
        python3 - "$WORK/run.sh" "$1" <<'PYTTY'
import errno, os, pty, select, subprocess, sys, time
master, slave = pty.openpty()
process = subprocess.Popen(["bash", sys.argv[1], "-c", sys.argv[2]], stdin=slave, stdout=slave, stderr=slave)
os.close(slave)
deadline = time.monotonic() + 45
try:
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
            process.terminate()
            raise RuntimeError("thermal repair fixture timed out")
        try:
            data = os.read(master, 8192)
        except OSError as exc:
            if exc.errno == errno.EIO:
                break
            raise
        if not data:
            break
        sys.stdout.buffer.write(data)
finally:
    os.close(master)
raise SystemExit(process.wait(timeout=30))
PYTTY
}
run_cli_tty "$repair_cli ai_thermal_enable" >"$WORK/out" 2>&1 || fail "already-enabled repair failed: $(cat "$WORK/out")"
cmp -s "$repair_config" "$WORK/config-before.json" || fail "repair changed saved protection settings"
[[ $(sha256sum "$STAGE_SYSROOT$stage_helper_path" | awk '{print $1}') == "$stage_source_hash" ]] || fail "repair left stale helper installed"
[[ -f "$STAGE_SYSROOT$stage_journal_dir/authorization.json" ]] || fail "repair rolled back working authorization"
python3 - "$STAGE_SYSROOT$stage_journal_dir/authorization.json" <<'PYAUTH' || fail "repair changed GPU authorization scope"
import json, sys
assert json.load(open(sys.argv[1])) == {"schema": 1, "authorized": [{"pci": "0000:03:00.0", "channels": [1]}]}
PYAUTH

grep -qx 'stop awtarchy-ai-thermal.service' "$WORK/fixture/events" || fail "repair did not stop the monitor before rebuilding"
grep -Eq '^(start|restart) awtarchy-ai-thermal.service$' "$WORK/fixture/events" || fail "repair did not restart monitoring"
! grep -Eq '^(enable|disable|enable-linger) ' "$WORK/fixture/events" || fail "repair changed persistence preference"
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python repair-status" >"$WORK/out" 2>&1 || fail "post-repair compatibility status failed"
[[ $(cat "$WORK/out") == "Monitor not running" ]] || fail "repaired helper not recognized: $(cat "$WORK/out")"

# A launcher-only update must also refuse a stale running monitor even when
# the root helper content is already correct.
repair_state="$WORK/state/awtarchy/ai-thermal"
printf '%s\n' "$$" >"$repair_state/monitor.pid"
printf '{"schema":2,"monitor_pid":%s,"monitor_sha256":"old","intervention":{"active":false,"channels":[]}}\n' "$$" >"$repair_state/state.json"
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python repair-status" >"$WORK/out" 2>&1 || fail "monitor compatibility check failed"
[[ $(cat "$WORK/out") == "Monitor update required" ]] || fail "stale monitor not detected: $(cat "$WORK/out")"
cp "$repair_state/manual-max.json" "$WORK/manual-before.json"
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python manual-max on" >"$WORK/out" 2>&1 && fail "manual request accepted by stale monitor"
grep -q "Monitor update required" "$WORK/out" || fail "manual request did not explain monitor mismatch"
cmp -s "$repair_state/manual-max.json" "$WORK/manual-before.json" || fail "stale-monitor request was queued"
rm -f "$repair_state/monitor.pid"

# Declining the repair and attempting to change the selection on an already
# enabled configuration must be read-only, before sudo or monitor stop.
make_runner "$WORK" no
: >"$STAGE_SUDO_LOG"
: >"$WORK/fixture/events"
run_cli_tty "$repair_cli ai_thermal_enable --repair" >"$WORK/out" 2>&1 || fail "declined repair should be a clean no-op"
[[ ! -s "$STAGE_SUDO_LOG" ]] || fail "declined repair invoked sudo"
! grep -Eq '^(stop|start|restart) ' "$WORK/fixture/events" || fail "declined repair changed monitor state"
make_runner "$WORK" yes
run_cli_tty "$repair_cli ai_thermal_enable --gpu 0000:04:00.0" >"$WORK/out" 2>&1 && fail "enabled repair allowed a different GPU"
[[ ! -s "$STAGE_SUDO_LOG" ]] || fail "changed-selection repair invoked sudo"
cmp -s "$repair_config" "$WORK/config-before.json" || fail "declined or refused repair changed config"

# Existing settings and recovery must survive refusal as well as success.
printf '# stale again
' >>"$STAGE_SYSROOT$stage_helper_path"
touch "$STAGE_PENDING"
: >"$STAGE_SUDO_LOG"
: >"$WORK/fixture/events"
run_cli_tty "$repair_cli ai_thermal_enable" >"$WORK/out" 2>&1 && fail "repair ignored pending root recovery"
cmp -s "$repair_config" "$WORK/config-before.json" || fail "failed repair changed protection settings"
[[ -f "$STAGE_SYSROOT$stage_journal_dir/authorization.json" ]] || fail "failed repair removed authorization"
! grep -q "revoke-authorization" "$STAGE_SUDO_LOG" || fail "failed repair revoked pending authorization"
grep -Eq '^(start|restart) awtarchy-ai-thermal.service$' "$WORK/fixture/events" || fail "failed repair stranded monitoring"
rm -f "$STAGE_PENDING"

# Recovery after the original failed re-enable left no helper/rule/authorization.
rm -f "$STAGE_SYSROOT$stage_helper_path" "$STAGE_SYSROOT$stage_journal_dir/authorization.json" "$STAGE_SYSROOT/etc/sudoers.d/awtarchy-thermal-fan-${stage_user}"
run_cli "$WORK/run.sh" -c "$repair_cli ai_thermal_python repair-status" >"$WORK/out" 2>&1 || fail "missing-helper check failed"
[[ $(cat "$WORK/out") == "Helper missing" ]] || fail "missing helper not detected: $(cat "$WORK/out")"
run_cli_tty "$repair_cli ai_thermal_enable --repair" >"$WORK/out" 2>&1 || fail "missing-helper repair failed: $(cat "$WORK/out")"
cmp -s "$repair_config" "$WORK/config-before.json" || fail "missing-helper repair changed protection settings"
[[ $(sha256sum "$STAGE_SYSROOT$stage_helper_path" | awk '{print $1}') == "$stage_source_hash" ]] || fail "missing-helper repair installed wrong contents"


printf 'PASS: ai-thermal-persistence\n'
