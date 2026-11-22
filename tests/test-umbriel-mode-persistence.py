#!/usr/bin/env python3
"""Offline Umbriel noalt persistence and native-mode verification regressions."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / "compositors/umbriel/mode-control.py"
SESSION = (ROOT / "compositors/umbriel/session.sh").read_text()
assert 'python3 "$trial/mode-control.py" restore' in SESSION
assert "mode-control.py toggle noalt" in (ROOT / "compositors/umbriel/config.toml").read_text()

with tempfile.TemporaryDirectory(prefix="umbriel-noalt-") as d:
    home = Path(d)
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    statehome = home / "state"
    binpath = home / "bin"
    binpath.mkdir()
    native = home / "native-mode"
    native.write_text("default")
    (binpath / "umbriel").write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
mode = pathlib.Path(os.environ["MOCK_MODE_FILE"])
args = sys.argv[1:]
if args == ["submap", "--json"]:
    if os.environ.get("MOCK_NO_IPC") == "1":
        sys.exit(7)
    print(json.dumps({"ok": mode.read_text()}))
elif args[:2] == ["msg", "submap"] and len(args) == 3:
    if os.environ.get("MOCK_REJECT") == "1":
        sys.exit(8)
    mode.write_text("default" if args[2] == "reset" else args[2])
else:
    sys.exit(4)
""")
    (binpath / "umbriel").chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(runtime),
               XDG_STATE_HOME=str(statehome), XDG_CURRENT_DESKTOP="Umbriel",
               WAYLAND_DISPLAY="wayland-test", MOCK_MODE_FILE=str(native),
               PATH=str(binpath) + os.pathsep + os.environ["PATH"])
    live_state = runtime / "awtarchy-umbriel-submap"
    preference = statehome / "awtarchy/umbriel-submap"

    def call(*args, **overrides):
        return subprocess.run([sys.executable, str(CONTROL), *args],
                              env=dict(env, **overrides),
                              capture_output=True, text=True, timeout=10)

    assert call("restore").returncode == 0
    assert native.read_text() == "default"
    assert live_state.read_text() == ""
    assert not preference.exists()  # mere sync never saves a preference

    result = call("toggle", "noalt")
    assert result.returncode == 0, result.stderr
    assert native.read_text() == "noalt"
    assert live_state.read_text() == "noalt"
    assert preference.read_text() == "noalt\n"
    assert preference.stat().st_mode & 0o077 == 0

    native.write_text("default")
    live_state.unlink()
    result = call("restore")
    assert result.returncode == 0, result.stderr
    assert native.read_text() == "noalt"
    assert live_state.read_text() == "noalt"
    assert call("toggle", "noalt").returncode == 0
    assert native.read_text() == "default"
    assert preference.read_text() == ""
    assert call("restore").returncode == 0
    assert native.read_text() == "default"

    for mode in ("mouse", "vm"):
        assert call("toggle", mode).returncode == 0
        assert native.read_text() == mode
        assert live_state.read_text() == mode
        assert preference.read_text() == ""  # no new persistence contract
        native.write_text("default")
        assert call("restore").returncode == 0
        assert native.read_text() == "default"
        assert live_state.read_text() == ""

    # A native-command rejection must leave the bar at the native mode.
    preference.write_text("noalt\n")
    result = call("restore", MOCK_REJECT="1")
    assert result.returncode != 0
    assert native.read_text() == "default"
    assert live_state.read_text() == ""
    assert preference.read_text() == "noalt\n"
    assert call("restore").returncode == 0
    assert native.read_text() == "noalt"

    # Missing IPC cannot be interpreted as success or rewrite the preference.
    assert call("sync", MOCK_NO_IPC="1").returncode != 0
    assert preference.read_text() == "noalt\n"

    native.write_text("default")
    preference.write_text("corrupt\n")
    result = call("restore")
    assert result.returncode == 0, result.stderr
    assert native.read_text() == "default"
    assert live_state.read_text() == ""
    assert preference.read_text() == "corrupt\n"

    preference.unlink()
    other = home / "custom-user-state"
    other.write_text("noalt\n")
    preference.symlink_to(other)
    assert call("restore").returncode != 0
    assert native.read_text() == "default"
    assert other.read_text() == "noalt\n"
    preference.unlink()

    preference.write_text("noalt\n")
    native.write_text("vm")  # don't override a mode picked by a custom startup
    assert call("restore").returncode == 0
    assert native.read_text() == "vm"
    assert live_state.read_text() == "vm"
    assert preference.read_text() == "noalt\n"

print("PASS: Umbriel noalt preference survives login with verified native state")
