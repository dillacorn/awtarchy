#!/usr/bin/env python3
"""Offline Umbriel all-mode persistence and native-mode verification regressions."""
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
    modifier = home / "native-modifier"
    modifier.write_text("Super")
    (binpath / "umbriel").write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
mode = pathlib.Path(os.environ["MOCK_MODE_FILE"])
args = sys.argv[1:]
modifier = pathlib.Path(os.environ["MOCK_MODIFIER_FILE"])
if args == ["config", "get", "general.mod_key", "--json"]:
    print(json.dumps({"value": modifier.read_text(), "override": True}))
elif args[:3] == ["config", "set", "general.mod_key"] and len(args) == 4:
    if os.environ.get("MOCK_MOD_REJECT") == "1":
        sys.exit(9)
    if os.environ.get("MOCK_MOD_NOOP") != "1":
        modifier.write_text(json.loads(args[3]))
elif args == ["submap", "--json"]:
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
               MOCK_MODIFIER_FILE=str(modifier),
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
    assert modifier.read_text() == "Alt"
    for rejection in ("MOCK_MOD_REJECT", "MOCK_MOD_NOOP"):
        result = call("toggle", "noalt", **{rejection: "1"})
        assert result.returncode != 0
        assert native.read_text() == "default"
        assert modifier.read_text() == "Alt"
        assert not preference.exists()


    # All three native submaps restore from independent user-owned state.
    for mode in ("noalt", "mouse", "vm"):
        result = call("toggle", mode)
        assert result.returncode == 0, (mode, result.stderr)
        assert native.read_text() == mode
        assert live_state.read_text() == mode
        assert preference.read_text() == mode + "\n"
        assert modifier.read_text() == "Super"
        assert preference.stat().st_mode & 0o077 == 0
        native.write_text("default")
        modifier.write_text("Alt")
        live_state.unlink(missing_ok=True)
        result = call("restore")
        assert result.returncode == 0, (mode, result.stderr)
        assert native.read_text() == mode
        assert live_state.read_text() == mode
        assert modifier.read_text() == "Super"
        assert call("toggle", mode).returncode == 0
        assert native.read_text() == "default"
        assert preference.read_text() == ""
        assert modifier.read_text() == "Alt"
        assert call("restore").returncode == 0
        assert native.read_text() == "default"

    # A native-command rejection must leave the bar at the native mode.
    preference.write_text("mouse\n")
    result = call("restore", MOCK_REJECT="1")
    assert result.returncode != 0
    assert native.read_text() == "default"
    assert live_state.read_text() == ""
    assert preference.read_text() == "mouse\n"
    assert modifier.read_text() == "Alt"
    assert call("restore").returncode == 0
    assert native.read_text() == "mouse"

    # Missing IPC cannot be interpreted as success or rewrite the preference.
    # A runtime state left by an earlier login must no longer show a stale mode.
    live_state.write_text("vm")
    assert call("sync", MOCK_NO_IPC="1").returncode != 0
    assert not live_state.exists()
    assert preference.read_text() == "mouse\n"
    assert call("restore").returncode == 0
    assert live_state.read_text() == "mouse"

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
    assert modifier.read_text() == "Super"
    assert live_state.read_text() == "vm"
    assert preference.read_text() == "noalt\n"

print("PASS: Umbriel all native submaps persist across relogin with verified state")
