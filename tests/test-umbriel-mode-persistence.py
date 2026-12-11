#!/usr/bin/env python3
"""Offline Umbriel all-mode persistence and native-mode verification regressions."""
import json
import os
from pathlib import Path
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
CONTROL = ROOT / "compositors/umbriel/mode-control.py"
SESSION = (ROOT / "compositors/umbriel/session.sh").read_text()
assert 'python3 "$scripts/mode-control.py" restore' in SESSION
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
    override = home / "override"
    override.touch()
    config = home / ".config/umbriel/awtarchy/config/config.toml"
    config.parent.mkdir(parents=True)
    original = '[general]\nmod_key = "Alt" # Awtarchy default mode\n# mod_key = "Super" # Awtarchy alternate modes\n\n[layout]\ngap = 12 # personal\n'
    config.write_text(original)
    (binpath / "umbriel").write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys, tomllib
mode = pathlib.Path(os.environ["MOCK_MODE_FILE"])
args = sys.argv[1:]
modifier = pathlib.Path(os.environ["MOCK_MODIFIER_FILE"])
config = pathlib.Path(os.environ["MOCK_CONFIG"])
override = pathlib.Path(os.environ["MOCK_OVERRIDE"])
def load_file():
    modifier.write_text(tomllib.loads(config.read_text())["general"]["mod_key"])
if args == ["config", "get", "general.mod_key", "--json"]:
    print(json.dumps({"value": modifier.read_text(), "override": override.exists()}))
elif args == ["config", "validate"]:
    tomllib.loads(config.read_text())
elif args == ["msg", "config-reload"]:
    if os.environ.get("MOCK_MOD_REJECT") == "1" and 'mod_key = "Super" # Awtarchy alternate modes' in config.read_text().splitlines():
        sys.exit(9)
    if not override.exists() and os.environ.get("MOCK_MOD_NOOP") != "1":
        load_file()
elif args == ["config", "unset", "general.mod_key"]:
    override.unlink(missing_ok=True)
    load_file()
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
    held = home / "held-modifier"
    (binpath / "wtype").write_text("""#!/usr/bin/env python3
import os, pathlib, sys
args = sys.argv[1:]
assert len(args) == 5 and args[0] == "-M" and args[2:4] == ["-", "-m"] and args[1] == args[4]
if os.environ.get("MOCK_WTYPE_FAIL") == "1":
    sys.exit(9)
marker = pathlib.Path(os.environ["MOCK_HELD"])
marker.write_text(args[1])
try:
    assert sys.stdin.buffer.read() == b""
finally:
    marker.unlink()
""")
    (binpath / "wtype").chmod(0o755)
    clients = []

    class Subscription(socketserver.StreamRequestHandler):
        def handle(self):
            assert json.loads(self.rfile.readline()) == {"cmd": "subscribe", "events": ["submap"]}
            clients.append(self.connection)
            self.wfile.write((json.dumps({"event": "submap", "data": native.read_text()}) + "\n").encode())
            self.connection.recv(1)

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

    ipc_path = runtime / "umbriel-wayland-test.sock"
    server = Server(str(ipc_path), Subscription)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def release_event(mode):
        native.write_text(mode)
        for peer in clients[:]:
            try:
                peer.sendall((json.dumps({"event": "submap", "data": mode}) + "\n").encode())
            except OSError:
                pass
        for _ in range(100):
            if not held.exists():
                break
            time.sleep(0.02)
        assert not held.exists(), "Virtual keyboard survived native mode exit"

    env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(runtime),
               UMBRIEL_SOCKET=str(ipc_path), MOCK_HELD=str(held),
               XDG_STATE_HOME=str(statehome), XDG_CURRENT_DESKTOP="Umbriel",
               WAYLAND_DISPLAY="wayland-test", MOCK_MODE_FILE=str(native),
               MOCK_MODIFIER_FILE=str(modifier), MOCK_CONFIG=str(config),
               MOCK_OVERRIDE=str(override), XDG_CONFIG_HOME=str(home / ".config"),
               PATH=str(binpath) + os.pathsep + os.environ["PATH"])
    live_state = runtime / "awtarchy-umbriel-submap"
    preference = statehome / "awtarchy/umbriel-submap"

    def call(*args, **overrides):
        return subprocess.run([sys.executable, str(CONTROL), *args],
                              env=dict(env, **overrides),
                              capture_output=True, text=True, timeout=20)

    assert call("restore").returncode == 0
    assert native.read_text() == "default"
    assert live_state.read_text() == ""
    assert not preference.exists()  # mere sync never saves a preference
    assert modifier.read_text() == "Alt"
    assert not override.exists()
    assert config.read_text() == original
    for rejection in ("MOCK_MOD_REJECT", "MOCK_MOD_NOOP"):
        result = call("toggle", "noalt", **{rejection: "1"})
        assert result.returncode != 0
        assert native.read_text() == "default"
        assert modifier.read_text() == "Alt"
        assert not preference.exists()
        assert config.read_text() == original


    # All three native submaps restore from independent user-owned state.
    for mode in ("noalt", "mouse", "vm"):
        result = call("toggle", mode)
        assert result.returncode == 0, (mode, result.stderr)
        assert native.read_text() == mode
        assert live_state.read_text() == mode
        assert preference.read_text() == mode + "\n"
        assert modifier.read_text() == "Super"
        assert not override.exists()
        assert '# mod_key = "Alt" # Awtarchy default mode' in config.read_text()
        assert 'gap = 12 # personal' in config.read_text()
        assert preference.stat().st_mode & 0o077 == 0
        assert held.exists() == (mode == "mouse")
        if mode == "mouse":
            assert held.read_text() == "logo"
            release_event("default")
        else:
            native.write_text("default")
        modifier.write_text("Alt")
        live_state.unlink(missing_ok=True)
        result = call("restore")
        assert result.returncode == 0, (mode, result.stderr)
        assert native.read_text() == mode
        assert live_state.read_text() == mode
        assert modifier.read_text() == "Super"
        assert held.exists() == (mode == "mouse")
        assert call("toggle", mode).returncode == 0
        assert not held.exists()
        assert native.read_text() == "default"
        assert preference.read_text() == ""
        assert modifier.read_text() == "Alt"
        assert config.read_text() == original
        assert call("restore").returncode == 0
        assert native.read_text() == "default"

    # A failed virtual keyboard must not activate mouse mode or change preference.
    result = call("toggle", "mouse", MOCK_WTYPE_FAIL="1")
    assert result.returncode != 0, result.stderr
    assert native.read_text() == "default" and modifier.read_text() == "Alt"
    assert live_state.read_text() == "" and preference.read_text() == ""
    assert not held.exists()

    assert call("toggle", "mouse").returncode == 0
    assert held.read_text() == "logo"
    assert call("status").stdout.strip() == "mouse"
    # A managed lock releases the synthetic modifier and exits only mouse mode.
    assert call("reset-mouse").returncode == 0
    assert native.read_text() == "default" and modifier.read_text() == "Alt"
    assert preference.read_text() == "" and not held.exists()
    assert call("toggle", "noalt").returncode == 0
    assert call("reset-mouse").returncode == 0
    assert native.read_text() == "noalt" and preference.read_text() == "noalt\n"
    assert call("reset").returncode == 0

    # Native disconnect releases the exact worker even without a toggle.
    assert call("toggle", "mouse").returncode == 0
    for peer in clients[:]:
        try:
            peer.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    for _ in range(100):
        if not held.exists():
            break
        time.sleep(0.02)
    assert not held.exists()
    assert call("status").returncode != 0
    assert not live_state.exists()
    assert call("reset").returncode == 0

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
    assert not held.exists()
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

    config.write_text(original.replace('"Alt"', '"Ctrl"').replace('"Super"', '"Shift"'))
    modifier.write_text("Ctrl")
    native.write_text("default")
    preference.write_text("")
    assert call("restore").returncode == 0
    assert call("toggle", "noalt").returncode == 0
    assert modifier.read_text() == "Shift"
    assert call("toggle", "noalt").returncode == 0
    assert modifier.read_text() == "Ctrl"
    assert call("toggle", "mouse").returncode == 0
    assert held.read_text() == "shift"
    assert call("toggle", "mouse").returncode == 0
    assert not held.exists()
    assert modifier.read_text() == "Ctrl"
    assert 'gap = 12 # personal' in config.read_text()

    plain = '[general]\nmod_key = "Super" # my choice\n'
    config.write_text(plain)
    modifier.write_text("Super")
    assert call("toggle", "noalt").returncode == 0
    assert config.read_text() == plain and modifier.read_text() == "Super"
    assert call("toggle", "noalt").returncode == 0
    assert config.read_text() == plain
    incomplete = original.replace('# mod_key = "Super" # Awtarchy alternate modes\n', '')
    config.write_text(incomplete)
    assert call("toggle", "noalt").returncode != 0
    assert config.read_text() == incomplete and native.read_text() == "default"
    config.unlink()
    other = home / "personal.toml"
    other.write_text(original)
    config.symlink_to(other)
    assert call("toggle", "noalt").returncode != 0
    assert other.read_text() == original and native.read_text() == "default"

    assert not held.exists()
    server.shutdown()
    server.server_close()

print("PASS: native submap persistence, virtual modifier lifetime, config-owned modifiers and rollback")
