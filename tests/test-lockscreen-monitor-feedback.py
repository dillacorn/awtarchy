#!/usr/bin/env python3
"""Offline secure-lock monitor targeting tests for Sway and Umbriel."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "config/hypr/scripts/quickshell_lock_focus_monitor.sh"
LOCKER = ROOT / "config/quickshell/awtarchy-lock"
SHELL = (LOCKER / "shell.qml").read_text(encoding="utf-8")
SURFACE = (LOCKER / "LockSurface.qml").read_text(encoding="utf-8")
AUTH = (LOCKER / "LockAuth.qml").read_text(encoding="utf-8")

subprocess.run(["bash", "-n", str(HELPER)], check=True)

with tempfile.TemporaryDirectory(prefix="awtarchy-lock-output-") as tmp:
    base = Path(tmp)
    fakebin = base / "bin"
    fakebin.mkdir()
    payload = base / "outputs.json"
    for executable in ("swaymsg", "umbriel"):
        cmd = fakebin / executable
        cmd.write_text('#!/usr/bin/env bash\ncat "$MOCK_LOCK_OUTPUT_JSON"\n', encoding="utf-8")
        cmd.chmod(0o755)

    env = dict(os.environ, PATH=str(fakebin) + os.pathsep + os.environ.get("PATH", ""),
               XDG_CURRENT_DESKTOP="sway", SWAYSOCK="/mock/sway.sock",
               WAYLAND_DISPLAY="wayland-test", MOCK_LOCK_OUTPUT_JSON=str(payload))

    def focus(desktop, outputs, expected):
        env["XDG_CURRENT_DESKTOP"] = desktop
        payload.write_text(json.dumps(outputs), encoding="utf-8")
        result = subprocess.run(["bash", str(HELPER)], env=env,
                                capture_output=True, text=True, timeout=5)
        if expected is None:
            assert result.returncode != 0 and not result.stdout, (desktop, result)
        else:
            assert result.returncode == 0 and result.stdout.strip() == expected, (
                desktop, result)

    focus("sway", [
        {"name": "DP-1", "focused": False, "active": True},
        {"name": "HDMI-A-1", "focused": True, "active": True},
    ], "HDMI-A-1")
    focus("Umbriel", [
        {"name": "DP-1", "focused": True, "enabled": True},
        {"name": "DP-2", "focused": False, "enabled": True},
    ], "DP-1")
    # Never pick a disabled output, guess from ambiguous focus, or use an
    # unsafe name as a QML/output identifier.
    focus("sway", [{"name": "DP-1", "focused": True, "active": False}], None)
    focus("sway", [
        {"name": "DP-1", "focused": True},
        {"name": "DP-2", "focused": True},
    ], None)
    focus("Umbriel", [{"name": "DP-1", "focused": True, "enabled": False}], None)
    focus("Umbriel", [{"name": "bad/name", "focused": True}], None)
    focus("sway", {"focused": True, "name": "DP-1"}, None)
    focus("sway", [], None)
    env["XDG_CURRENT_DESKTOP"] = "Hyprland"
    result = subprocess.run(["bash", str(HELPER)], env=env, capture_output=True, text=True)
    assert result.returncode == 0 and not result.stdout, result

for name in ("sway", "umbriel"):
    manager = (ROOT / "compositors" / name / "lock-manager.sh").read_text(encoding="utf-8")
    subprocess.run(["bash", "-n", str(ROOT / "compositors" / name / "lock-manager.sh")],
                   check=True)
    assert 'timeout 1 bash "$focus_helper"' in manager, name
    assert 'AWTARCHY_LOCK_PREFERRED_MONITOR="$preferred_monitor"' in manager, name
    assert '[[ "$preferred_monitor" =~ ^[A-Za-z0-9._-]{1,128}$ ]]' in manager, name
    assert 'wait_secure 5' in manager and 'stopTest' in manager, name

# Focus changes only which secure surface renders masks; all monitors keep a
# WlSessionLockSurface and authentication continues through the same PAM owner.
assert "WlSessionLock {" in SHELL and "locked: true" in SHELL
assert "surface: Component {" in SHELL and "LockSurface {" in SHELL
assert "sessionLock.secure" in SHELL and "LockAuth {" in SHELL
assert "PamContext {" in AUTH and "pam.respond(root.pendingResponse)" in AUTH
assert "Quickshell.screens.map" in SHELL
assert "names.indexOf(preferredLockMonitor)" in SHELL
assert "return names.length > 0 ? names[0] : \"\";" in SHELL
assert "routePasswordFeedback: preferredLockMonitor.length > 0" in SHELL
assert "sharedPasswordMaskCount" in SHELL and "sharedSubmittedMaskCount" in SHELL
assert "recordPasswordLength(length, growing)" in SHELL
assert "recordPasswordSubmission(length)" in SHELL
assert "password.text" not in SHELL, "Do not share actual passwords across lock surfaces"
assert "WlSessionLockSurface {" in SURFACE
assert "required property bool routeFeedback" in SURFACE
assert "readonly property bool showPasswordFeedback" in SURFACE
assert "root.passwordEdited(nextLength" in SURFACE
assert "root.passwordSubmitted(root.submittedMaskCount)" in SURFACE
assert "root.feedbackMonitorSelected(root.monitorName" in SURFACE
assert "echoMode: TextInput.Password" in SURFACE
assert "inputMethodHints: Qt.ImhSensitiveData" in SURFACE

print("PASS: secure focused monitor feedback, missing/ambiguous focus and hotplug fallback contracts")
