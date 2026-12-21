#!/usr/bin/env python3
"""Regression coverage for issue #99: unknown idle status is never rendered
as a confident "deactivated".

The idle-status QML process previously forced idleMode="off",
idleInhibited=false and idleBroken=false on empty/malformed output, while a
missing script produced empty stdout indistinguishable from a parse failure
and the exit code was never inspected. The wrapper now emits an explicit
unavailable status for a missing script, and empty/malformed/non-zero-exit
results mark the distinct broken state instead of a confident negative.
The script-side suspend decision chain remains fail-closed independently.
"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "config/quickshell/awtarchy/SystemState.qml"
BAR = ROOT / "config/quickshell/awtarchy/Bar.qml"
TOOLTIP = ROOT / "config/quickshell/awtarchy/BarTooltip.qml"
state = STATE.read_text()
bar = BAR.read_text()
tooltip = TOOLTIP.read_text()

# --- static contracts -------------------------------------------------------
assert 'script-unavailable' in state and '\\"class\\":[\\"error\\"' in state, \
    "idle-status wrapper lacks a distinguishable missing-script sentinel"
assert "idleStatusOutput; waitForEnd: true" in state
on_exited = re.search(
    r"idleStatusProcess.*?onExited: \(exitCode, exitStatus\) => \{.*?\n        \}",
    state, re.DOTALL)
assert on_exited, "idleStatusProcess no longer inspects its exit code"
assert "exitCode !== 0 || exitStatus !== 0 || text.length === 0" in on_exited.group(0)
unknown = re.search(r"function markIdleStatusUnknown\(\) \{.*?\n    \}", state, re.DOTALL)
assert unknown and "root.idleBroken = true" in unknown.group(0), \
    "markIdleStatusUnknown does not surface the broken state"
# The old confident-negative catch block is gone: the handler's catch and its
# failure branches all route through markIdleStatusUnknown.
handler_slice = state[state.index("id: idleStatusProcess"):]
assert "catch (error) {\n                root.markIdleStatusUnknown();" \
    in handler_slice
assert bar.count("Idle inhibitor: status unavailable") == 2, \
    "both bar layouts need an explicit unavailable tooltip"
assert 'SystemState.idleBroken ? "Keep Awake: status unavailable"' in tooltip

# QML syntax is enforced by the native-parser CI job; check locally when the
# formatter is present so development catches syntax errors early.
qmlformat = Path("/usr/lib/qt6/bin/qmlformat")
if qmlformat.is_file():
    for qml in (STATE, BAR, TOOLTIP):
        subprocess.run([str(qmlformat), str(qml)],
                       capture_output=True, check=True, timeout=30)

# --- the shipped wrapper command is behaviorally correct --------------------
# Reconstruct the exact sh -c program the QML builds and run it against stub
# scripts: a missing script must emit the error-class sentinel.
with tempfile.TemporaryDirectory(prefix="awtarchy-idle-status-") as tmp:
    base = Path(tmp)

    def wrapper(idle_script: Path) -> tuple[int, str]:
        command = ("if [ -x '" + str(idle_script) + "' ]; then '"
                   + str(idle_script) + "'; else printf '%s\\n' "
                   "'{\"class\":[\"error\"],\"reason\":\"script-unavailable\"}'; fi")
        result = subprocess.run(["sh", "-c", command], capture_output=True,
                                text=True, timeout=10)
        return result.returncode, result.stdout.strip()

    code, missing = wrapper(base / "absent.sh")
    assert code == 0 and json.loads(missing)["class"] == ["error"], missing

    broken = base / "broken.sh"
    broken.write_text("#!/bin/sh\nexit 3\n")
    broken.chmod(0o755)
    code, out = wrapper(broken)
    assert code == 3 and out == "", "non-zero script must not fabricate output"

    malformed = base / "malformed.sh"
    malformed.write_text("#!/bin/sh\nprintf 'not json\\n'\n")
    malformed.chmod(0o755)
    code, out = wrapper(malformed)
    assert code == 0 and out == "not json"

# --- the shipped QML decision logic -----------------------------------------
# Extract the real onExited handler plus its helper functions and drive them
# with Node against every failure mode.
handler_slice = state[state.index("id: idleStatusProcess"):]
handler = re.search(
    r"onExited: \(exitCode, exitStatus\) => \{.*?\n        \}",
    handler_slice, re.DOTALL)
assert handler
handler_js = handler.group(0)
handler_js = handler_js.replace(
    "onExited: (exitCode, exitStatus) =>",
    "function run(idleStatusOutput, exitCode, exitStatus)")
normalize = re.search(r"function normalizeIdleMode\(mode\) \{.*?\n    \}", state, re.DOTALL).group(0)
mark = unknown.group(0)
assert shutil.which("node"), "Node.js is required for the QML status regression"

js = """
const state = {
    idleMode: "keep-awake", idleInhibited: true, alwaysAwakePersistent: true,
    idleDisplayTimeoutAllowed: true, idleBroken: false, idleReconcilePending: false,
};
const root = state;
let refreshed = 0;
const idleToggleProcess = { running: false };
function refreshIdleAfterToggle() { refreshed += 1; }
function check(ok, description) { if (!ok) throw new Error(description); }
""" + normalize + "\n" + mark + "\n" + handler_js + """
root.normalizeIdleMode = normalizeIdleMode;
root.markIdleStatusUnknown = markIdleStatusUnknown;
root.refreshIdleAfterToggle = refreshIdleAfterToggle;
function reset() {
    state.idleMode = "keep-awake"; state.idleInhibited = true;
    state.alwaysAwakePersistent = true; state.idleDisplayTimeoutAllowed = true;
    state.idleBroken = false; state.idleReconcilePending = false; refreshed = 0;
}
const collector = text => ({ text });

// Valid status keeps the established parse behavior.
reset();
run(collector(JSON.stringify({ class: ["activated"], mode: "keep-awake",
                              displayTimeout: "on" })), 0, 0);
check(state.idleMode === "keep-awake" && state.idleInhibited &&
      state.idleDisplayTimeoutAllowed && !state.idleBroken,
      "valid status regressed");

// The missing-script sentinel surfaces the broken state, not "deactivated".
reset();
run(collector('{"class":["error"],"reason":"script-unavailable"}'), 0, 0);
check(state.idleBroken && !state.idleInhibited,
      "missing-script sentinel did not mark the broken state");

// Malformed output, empty output and non-zero exits are all unknown.
for (const [text, code, status] of [["{oops", 0, 0], ["", 0, 0],
                                    ["", 1, 0], ["", 0, 1],
                                    ['{"class":["activated"]}', 1, 0]]) {
    reset();
    run(collector(text), code, status);
    check(state.idleBroken && state.idleMode === "off" && !state.idleInhibited,
          "failure mode did not surface unknown state: " + JSON.stringify([text, code, status]));
    check(!state.alwaysAwakePersistent && !state.idleDisplayTimeoutAllowed,
          "failure mode left stale asserted state");
}

// Reconcile-pending behavior is unchanged: refresh, never parse.
reset();
state.idleReconcilePending = true;
run(collector("{oops"), 0, 0);
check(refreshed === 1 && !state.idleBroken,
      "reconcile-pending path changed");
"""
result = subprocess.run(["node", "-e", js], capture_output=True, text=True,
                        timeout=30)
assert result.returncode == 0, result.stderr

print("PASS: unknown idle status surfaces the distinct broken state in the "
      "bar, tooltip and QML logic; valid parsing is unchanged")
