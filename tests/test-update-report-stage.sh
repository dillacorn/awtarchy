#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
LAUNCHER="$ROOT/local/bin/awtarchy"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
MANAGER="$ROOT/config/hypr/scripts/quickshell.sh"
RESUME="$ROOT/config/hypr/scripts/quickshell_resume_recover.sh"

for script in "$LAUNCHER" "$RUNTIME" "$MANAGER" "$RESUME"; do
    bash -n "$script"
done
[[ ! -e "$ROOT/config/hypr/scripts/awtarchy_report_failure.sh" ]]
[[ ! -e "$ROOT/services/report-service" ]]
[[ ! -d "$ROOT/.github/workflows" ]]
python3 - "$LAUNCHER" "$RUNTIME" "$MANAGER" "$RESUME" <<'PY'
from pathlib import Path
import sys
launcher, runtime, manager, resume = [Path(p).read_text() for p in sys.argv[1:]]
for text in (launcher, runtime, manager, resume):
    for forbidden in ("awtarchy_report_failure.sh", "prompt-pending", "notify-pending",
                      "report_quickshell_update_failure", "report_resume_failure",
                      "run_failure_reports", "awtarchy-reports.dillacorn.workers.dev"):
        assert forbidden not in text, forbidden
assert "\n    report)\n" not in launcher
assert "awtarchy report\n" not in launcher
assert "awtarchy troubleshoot" in launcher
assert '''if ! start_quickshell_update_shell; then
    rollback_quickshell_update
    die "Quickshell did not start successfully. User files were rolled back."
  fi''' in runtime
# The only retained legacy reporting variables disable old managed helpers,
# including those still present during rollback or before config refresh.
assert 'AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 bash "$manager" restart' in launcher
assert runtime.count('AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 run_target bash "$manager"') >= 4
assert 'AWTARCHY_REPORT_SCRIPT=/dev/null AWTARCHY_REPORT_SUPPRESS_QUICKSHELL=1 bash "$MANAGER_SCRIPT"' in resume
PY
printf 'PASS: reporting retired; local troubleshooting and rollback preserved\n'

