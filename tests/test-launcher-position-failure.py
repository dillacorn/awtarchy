#!/usr/bin/env python3
"""Regression coverage for issue #101: a failed launcher position helper
must not pull the keyboard into a surface the user cannot see.

positionProcess.onExited previously ignored exitCode/exitStatus, so a
failed or crashed position script still forced focus into the search field
and activated the HyprlandFocusGrab, leaving the user with a possibly
mispositioned launcher holding keyboard focus. The shipped fix keeps the
launcher visible and dismissable (Esc/click) but skips the focus grab and
initial focus on failure. This test drives the real extracted QML logic
with Node.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "config/quickshell/awtarchy/Launcher.qml"
source = LAUNCHER.read_text(encoding="utf-8")

# --- static contracts --------------------------------------------------------
handler_match = re.search(
    r"id: positionProcess\s*\n\s*onExited: \(exitCode, exitStatus\) => \{(.*?)\n        \}",
    source, re.DOTALL)
assert handler_match, "positionProcess no longer inspects its exit arguments"
body = handler_match.group(1)
assert "exitCode !== 0 || exitStatus !== 0" in body, \
    "position failure is not detected in onExited"
# Failure must return before the focus grab / initial focus.
failure_index = body.index("exitCode !== 0 || exitStatus !== 0")
assert "return;" in body[failure_index:], \
    "position failure does not skip the focus grab"
assert "search.forceActiveFocus();" in body and "focusGrab.active = true;" in body
assert "launcherWindow.visible" in body, "the hidden-window guard was lost"
# The failure-branch return must come after the positioned assignment so the
# launcher stays visible/dismissable, and before the focus grab.
failure_return = body.index("return;", failure_index)
assert failure_return > body.index("root.launcherPositioned = true;")
assert failure_return < body.index("search.forceActiveFocus();")

qmlformat = Path("/usr/lib/qt6/bin/qmlformat")
if qmlformat.is_file():
    subprocess.run([str(qmlformat), str(LAUNCHER)],
                   capture_output=True, check=True, timeout=30)

# --- behavioral coverage of the shipped QML logic ---------------------------
assert shutil.which("node"), "Node.js is required for the launcher position regression"

with tempfile.TemporaryDirectory(prefix="awtarchy-launcher-position-") as tmp:
    handler_path = Path(tmp) / "handler.js"
    handler_path.write_text(body, encoding="utf-8")

    js = """
const fs = require("fs");
const state = {
    launcherPositioned: false,
    launcherWindow: { visible: true },
    search: { focused: 0, forceActiveFocus() { this.focused += 1; } },
    focusGrab: { active: false },
};
state.root = state;
let failures = 0;
function check(ok, description) {
    if (!ok) { failures += 1; console.error("FAIL: " + description); }
}
function reset(visible) {
    state.launcherPositioned = false;
    state.launcherWindow.visible = visible;
    state.search.focused = 0;
    state.focusGrab.active = false;
}
let fn;
{
    const src = fs.readFileSync(%s, "utf8");
    with (state) {
        fn = eval("(function(exitCode, exitStatus) {" + src + "})");
    }
}

// 1. Successful positioning: visible, focused, grab activated (established).
reset(true);
fn(0, 0);
check(state.launcherPositioned && state.search.focused === 1
        && state.focusGrab.active,
    "successful positioning regressed");

// 2. Non-zero exit: the launcher stays visible/dismissable but must not
//    steal the keyboard into a possibly mispositioned surface.
reset(true);
fn(1, 0);
check(state.launcherPositioned, "failed positioning hid the launcher");
check(state.search.focused === 0 && !state.focusGrab.active,
    "failed positioning grabbed the keyboard");

// 3. Crash/signal exit status: same protection.
reset(true);
fn(0, 1);
check(state.launcherPositioned && state.search.focused === 0
        && !state.focusGrab.active,
    "crashed position helper grabbed the keyboard");

// 4. Hidden window: nothing changes (pre-existing guard).
reset(false);
fn(0, 0);
check(!state.launcherPositioned && state.search.focused === 0
        && !state.focusGrab.active,
    "hidden launcher reacted to the position exit");

if (failures > 0) process.exit(1);
""" % repr(str(handler_path))

    result = subprocess.run(["node", "-e", js], capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0, result.stderr

print("PASS: failed launcher positioning keeps the window visible but skips "
      "the focus grab; successful positioning is unchanged")