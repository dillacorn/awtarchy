#!/usr/bin/env bash
set -euo pipefail
SCRIPT="${1:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/config/hypr/scripts/quickshell.sh}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
BIN="$TMP/bin"
mkdir -p "$BIN" "$TMP/cache" "$TMP/config" "$TMP/home" "$TMP/proc" "$TMP/data"
REPORT_LOG="$TMP/reports.log"

cat >"$BIN/qs" <<'SH'
#!/usr/bin/env bash
if [[ "$*" == *'list --json'* ]]; then printf '[]\n'; exit 0; fi
if [[ "$*" == *'ipc call control ping'* ]]; then exit 1; fi
exit 0
SH
cat >"$BIN/hyprctl" <<'SH'
#!/usr/bin/env bash
if [[ "$*" == 'monitors -j' ]]; then printf '[]\n'; else printf '{}\n'; fi
SH
cat >"$BIN/sleep" <<'SH'
#!/usr/bin/env bash
exit 0
SH
cat >"$TMP/report" <<'SH'
#!/usr/bin/env bash
printf '%s\n' "$*" >>"$REPORT_LOG"
SH
chmod +x "$BIN"/* "$TMP/report"

export PATH="$BIN:/usr/bin:/bin"
export HOME="$TMP/home"
export XDG_DATA_HOME="$TMP/data"
export AWTARCHY_TEST_MODE=1
export AWTARCHY_TEST_PROC_ROOT="$TMP/proc"
command -v python3 >/dev/null || { printf "FAIL: fixture PATH does not provide python3\n" >&2; exit 1; }
export XDG_CACHE_HOME="$TMP/cache"
export XDG_CONFIG_HOME="$TMP/config"
export AWTARCHY_REPORT_SCRIPT="$TMP/report"
export REPORT_LOG

set +e
bash "$SCRIPT" start >"$TMP/manager-output" 2>&1
rc=$?
set -e
if [[ $rc -ne 1 ]]; then
    cat "$TMP/manager-output" >&2
    printf "FAIL: expected readiness failure (1), received %s\n" "$rc" >&2
    exit 1
fi
grep -Fq "Quickshell did not become ready" "$TMP/manager-output" || { cat "$TMP/manager-output" >&2; exit 1; }
[[ ! -s "$REPORT_LOG" ]]

: >"$REPORT_LOG"
set +e
bash "$SCRIPT" restart >"$TMP/manager-output" 2>&1
rc=$?
set -e
if [[ $rc -ne 1 ]]; then
    cat "$TMP/manager-output" >&2
    printf "FAIL: expected readiness failure (1), received %s\n" "$rc" >&2
    exit 1
fi
grep -Fq "Quickshell did not become ready" "$TMP/manager-output" || { cat "$TMP/manager-output" >&2; exit 1; }
[[ ! -s "$REPORT_LOG" ]]

: >"$REPORT_LOG"
set +e
AWTARCHY_REPORT_FAILURE_STAGE=restart_after_update bash "$SCRIPT" restart >"$TMP/manager-output" 2>&1
rc=$?
set -e
if [[ $rc -ne 1 ]]; then
    cat "$TMP/manager-output" >&2
    printf "FAIL: expected readiness failure (1), received %s\n" "$rc" >&2
    exit 1
fi
grep -Fq "Quickshell did not become ready" "$TMP/manager-output" || { cat "$TMP/manager-output" >&2; exit 1; }
[[ ! -s "$REPORT_LOG" ]]

: >"$REPORT_LOG"
set +e
AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 bash "$SCRIPT" start >"$TMP/manager-output" 2>&1
rc=$?
set -e
if [[ $rc -ne 1 ]]; then
    cat "$TMP/manager-output" >&2
    printf "FAIL: expected readiness failure (1), received %s\n" "$rc" >&2
    exit 1
fi
grep -Fq "Quickshell did not become ready" "$TMP/manager-output" || { cat "$TMP/manager-output" >&2; exit 1; }
[[ ! -s "$REPORT_LOG" ]]

printf 'PASS: Quickshell failures do not call the retired reporting helper\n'
