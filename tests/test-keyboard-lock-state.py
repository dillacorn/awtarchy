#!/usr/bin/env python3
"""Exercise the real LED watcher and both generated Quickshell adapters."""
import importlib.util
from pathlib import Path
import select
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SWAY = ROOT / "compositors/sway"
HELPER = SWAY / "keyboard-state.py"
spec = importlib.util.spec_from_file_location("keyboard_state", HELPER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def read_state(process, expected):
    assert select.select([process.stdout], [], [], 5)[0], "watcher timed out"
    actual = process.stdout.readline()
    assert actual == expected, (actual, expected)


with tempfile.TemporaryDirectory(prefix="awtarchy-capslock-") as tmp:
    root = Path(tmp)
    leds = root / "leds"
    leds.mkdir()
    first = leds / "input1::capslock"
    first.mkdir()
    brightness = first / "brightness"
    brightness.write_text("0")
    unrelated = leds / "input1::numlock"
    unrelated.mkdir()
    (unrelated / "brightness").write_text("1")
    assert module.read_keyboards(leds) == [{"capsLock": False}]

    # Run the actual watch loop in a subprocess, with a fake sysfs root.
    code = (
        "import runpy, sys; from pathlib import Path; "
        "runpy.run_path(sys.argv[1])['watch'](Path(sys.argv[2]), 0.02)"
    )
    with subprocess.Popen([sys.executable, "-c", code, str(HELPER), str(leds)],
                          stdout=subprocess.PIPE, bufsize=0) as process:
        try:
            read_state(process, b"0\n")
            assert not select.select([process.stdout], [], [], 0.12)[0], "unchanged state emitted"
            brightness.write_text("1")
            read_state(process, b"1\n")
            second = leds / "input2::capslock"
            second.mkdir()
            other = second / "brightness"
            other.write_text("1")
            brightness.write_text("0")
            assert not select.select([process.stdout], [], [], 0.12)[0], "lost active second keyboard"
            other.unlink()
            read_state(process, b"0\n")
            brightness.write_text("invalid")
            assert not select.select([process.stdout], [], [], 0.12)[0], "invalid LED state emitted"
            brightness.write_text("1")
            read_state(process, b"1\n")
            brightness.unlink()
            read_state(process, b"0\n")
        finally:
            process.terminate()
            process.wait(timeout=5)

    sway = root / "sway"
    umbriel = root / "umbriel"
    subprocess.run([sys.executable, str(SWAY / "render-quickshell.py"),
                    "--source", str(ROOT / "config/quickshell/awtarchy"),
                    "--dest", str(sway), "--bridge-dir", str(SWAY)],
                   check=True, timeout=90)
    subprocess.run([sys.executable, str(ROOT / "compositors/umbriel/render-quickshell.py"),
                    "--repo", str(ROOT), "--dest", str(umbriel)],
                   check=True, timeout=90)
    for compositor, shell in (("sway", sway), ("umbriel", umbriel)):
        qml = (shell / "KeyboardLockState.qml").read_text()
        assert f'/{compositor}/awtarchy/scripts/keyboard-state.py", "--watch"]' in qml
        assert "hyprctl" not in qml and "SwayBridge" not in qml and "UmbrielBridge" not in qml
        assert qml.count("Process {") == 1 and "stdout: SplitParser {" in qml
        assert 'root.capsLockOn = state === "1";' in qml
        assert "root.capsLockOn = false;" in qml and "retry.restart();" in qml
        assert (shell / "Bar.qml").read_text().count("visible: KeyboardLockState.capsLockOn") == 2
        policy = (shell / "shell.qml").read_text()
        assert policy.count('target: "idlepolicy"') == 1
        assert f'/{compositor}/awtarchy/scripts/idle-action.sh"' in policy
        assert "timeout: 540\n            respectInhibitors: true" in policy
        assert "timeout: 14400\n            respectInhibitors: false" in policy
        assert "optionalIdlePolicy.deferredSuspend && nativeSuspendIdle.isIdle" in policy
        assert 'exitCode !== 75' in policy
        assert '"retry-suspend"' in policy and '"protected-safety"' in policy

print("Caps Lock LED watcher and compositor renderer regression passed.")
