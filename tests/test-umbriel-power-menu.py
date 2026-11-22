#!/usr/bin/env python3
"""Umbriel power menu shortcuts, command targets, secure-lock delegation."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
UMB = ROOT / "compositors/umbriel"
LOCK = UMB / "lock.sh"
for path in ("lock.sh", "lock-manager.sh", "lock-capture.sh"):
    subprocess.run(["bash", "-n", str(UMB / path)], check=True)
assert "swaymsg" not in (UMB / "lock-capture.sh").read_text()
assert "umbriel outputs --json" in (UMB / "lock-capture.sh").read_text()
assert "select(.enabled == true)" in (UMB / "lock-capture.sh").read_text()
assert "wait_secure 5 || return $?" in (UMB / "lock-manager.sh").read_text()
sync = (UMB / "sync.py").read_text()
for path in ("lock.sh", "lock-manager.sh", "lock-capture.sh"):
    assert f'"{path}"' in sync, f"Umbriel must stage {path}"

with tempfile.TemporaryDirectory(prefix="awtarchy-umbriel-lock-test-") as directory:
    work = Path(directory)
    config = work / "config"
    manager = config / "umbriel/awtarchy/scripts/lock-manager.sh"
    manager.parent.mkdir(parents=True)
    log = work / "actions.txt"
    manager.write_text(
        '#!/usr/bin/env bash\n'
        'printf "manager:%s\\n" "$*" >>"$UMBRIEL_LOCK_TEST_LOG"\n'
        'case "$1" in\n'
        '  lock|lock-prepared|suspend|hibernate|status) true ;;\n'
        '  wait-secure) [[ "$UMBRIEL_LOCK_TEST_REJECT" != 1 ]] ;;\n'
        '  *) false ;;\n'
        'esac\n'
    )
    env = os.environ.copy()
    env.update(XDG_CONFIG_HOME=str(config), WAYLAND_DISPLAY="wayland-test",
               XDG_CURRENT_DESKTOP="Umbriel", UMBRIEL_LOCK_TEST_LOG=str(log))
    def run(action, environment=env):
        return subprocess.run(["bash", str(LOCK), action],
                              env=environment, capture_output=True,
                              text=True, timeout=8)
    for action in ("lock", "lock-prepared"):
        log.write_text("")
        done = run(action)
        assert done.returncode == 0, done.stderr
        assert log.read_text().splitlines() == [
            "manager:" + action, "manager:wait-secure 5"]
    log.write_text("")
    for action in ("suspend", "hibernate"):
        assert run(action).returncode == 0
    assert log.read_text().splitlines() == [
        "manager:suspend", "manager:hibernate"]
    bad = dict(env, UMBRIEL_LOCK_TEST_REJECT="1")
    log.write_text("")
    assert run("lock", bad).returncode != 0
    assert "manager:wait-secure 5" in log.read_text()
    manager.unlink()
    assert run("lock").returncode != 0
    assert run("suspend").returncode != 0
    assert run("hibernate").returncode != 0
    wrong = dict(env, XDG_CURRENT_DESKTOP="Hyprland")
    assert run("lock", wrong).returncode != 0

with tempfile.TemporaryDirectory(prefix="awtarchy-umbriel-power-render-") as directory:
    destination = Path(directory) / "shell"
    subprocess.run([sys.executable, str(UMB / "render-quickshell.py"),
                    "--repo", str(ROOT), "--dest", str(destination)],
                   check=True, timeout=75)
    menu = (destination / "PowerMenu.qml").read_text()
    actions = {
        "l": "/umbriel/awtarchy/scripts/lock.sh lock-prepared",
        "h": "/umbriel/awtarchy/scripts/lock.sh hibernate",
        "r": "systemctl reboot",
        "s": "systemctl poweroff",
        "o": "umbriel msg session-quit skip-confirmation",
        "z": "/umbriel/awtarchy/scripts/lock.sh suspend"
    }
    for key, cmd in actions.items():
        assert f'key: "{key}"' in menu, key
        assert cmd in menu, cmd
    assert 'function fastKey(key: string): bool' in menu
    assert 'Keys.onPressed: event =>' in menu
    assert 'root.runAction(root.actions[i])' in menu
    assert 'WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive' in menu
    assert 'keyCatcher.forceActiveFocus();' in menu
    assert "/sway/awtarchy-trial/lock.sh" not in menu
    assert "/hypr/scripts/awtarchy_lock.sh" not in menu

print("PASS: Umbriel power menu L/H/R/S/O/Z bindings, secure lock delegation, missing-manager refusal")
