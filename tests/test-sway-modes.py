#!/usr/bin/env python3
"""Regression coverage for native Sway modes and compositor-confirmed UI state."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "compositors/sway"
raw_config = (TRIAL / "config").read_text()
assert "set $alt Mod1\nset $super Mod4\nset $mouse Mod4\nfloating_modifier $mouse normal" in raw_config
for line in raw_config.splitlines():
    if line.lstrip().startswith(("bindsym ", "bindcode ")):
        chord = next(word for word in line.split()[1:] if not word.startswith("--"))
        assert not set(chord.split("+")) & {"Mod1", "Mod4", "Alt", "Super"}, chord
# Check the effective stock chords (including explicit Alt alias in old source).
def binding_lines(body):
    return [line for line in body.splitlines() if line.lstrip().startswith(("bindsym ", "bindcode "))]
config = raw_config.replace("$alt", "Mod1").replace("$super", "Mod4").replace("$mouse", "Mod4")
old = (TRIAL / "config-history/v4.5.1.conf").read_text()
# Retain historical bindings and order except explicitly reviewed parity corrections.
added = "bindsym Mod4+o exec python3 $trial/toggle-utility.py opencode"
current = binding_lines(config)
expected = [line.replace("+Alt+", "+Mod1+") for line in binding_lines(old)]
for indent in ("", "    "):
    anchor = indent + "bindsym Mod4+Shift+b exec python3 $trial/toggle-utility.py btop"
    expected.insert(expected.index(anchor) + 1, indent + added)
# The historical fixture is immutable. Remove only the known erroneous aliases
# and direct quit shortcuts, and route ordinary terminals through the shared resolver.
removed = {
    "bindsym Mod1+Return exec foot",
    "bindsym Mod4+Shift+space exec bash $trial/ipc.sh launcher toggle",
    "bindsym Mod4+Mod1+Control+f fullscreen toggle",
    "bindsym Mod4+Control+Mod1+Shift+q exec swaymsg exit",
}
expected = [line for line in expected if line.strip() not in removed]
expected = [
    line.replace(" exec foot", " exec python3 $HOME/.config/awtarchy/scripts/default_applications.py launch terminal")
    if line.endswith("Return exec foot") else line
    for line in expected
]
# Desktop tools are explicit reviewed additions. Keep the original ordering
# and unchanged bindings; the cross-compositor parity test checks the chords.
expected = [line.replace("bindsym ", "bindsym --no-repeat ").replace(" split toggle", " exec python3 $trial/desktop-tools.py swap")
            if line.strip() in {"bindsym Mod1+r split toggle", "bindsym Mod4+r split toggle"}
            else line for line in expected]
for indent in ("", "    "):
    anchor = indent + "bindsym Mod4+Shift+d exec bash $trial/capture.sh display-copy"
    new_actions = (
        "Mod4+i exec hyprpicker -a -f hex",
        "Mod4+s exec python3 $trial/desktop-tools.py qr",
        "Mod4+Shift+g exec python3 $trial/desktop-tools.py gif",
        "Mod4+F12 exec python3 $trial/desktop-tools.py version",
        "Mod4+Control+F12 exec python3 $trial/desktop-tools.py debug",
        "Mod4+Mod1+Control+bracketright exec python3 $trial/desktop-tools.py night-light up",
        "Mod4+Mod1+Control+bracketleft exec python3 $trial/desktop-tools.py night-light down",
        "Mod4+Mod1+Control+n exec python3 $trial/desktop-tools.py night-light toggle",
    )
    index = expected.index(anchor) + 1
    expected[index:index] = [indent + "bindsym --no-repeat " + action for action in new_actions]
index = expected.index("    bindsym Mod4+Mod1+d exec bash $trial/capture.sh display-copy") + 1
expected[index:index] = [
    "    bindsym --no-repeat Mod4+Mod1+Control+s exec python3 $trial/desktop-tools.py qr",
    "    bindsym --no-repeat Mod4+Mod1+g exec python3 $trial/desktop-tools.py gif",
]
# Management launches a new terminal in normal/NoAlt and uses the VM chord
# in VM mode. Preserve the immutable historical fixture and exact order.
for indent in ("", "    "):
    anchor = indent + "bindsym Mod4+Shift+e exec foot yazi"
    expected.insert(expected.index(anchor) + 1,
                    indent + "bindsym --no-repeat Mod4+Shift+a exec ~/.local/bin/awtarchy launch")
anchor = "    bindsym Mod4+Mod1+p exec bash $trial/ipc.sh launcher toggle"
expected.insert(expected.index(anchor) + 1,
                "    bindsym --no-repeat Mod4+Mod1+Shift+a exec ~/.local/bin/awtarchy launch")
assert current == expected
# Custom Alt and mouse definitions must actually appear in their own native
# commands; native parser CI separately validates the real config.
assert "bindsym $alt+Tab " in raw_config
assert "floating_modifier $mouse normal" in raw_config

blocks = {}
for name in ("noalt", "mouse", "vm"):
    prefix = 'mode "' + name + '" {\n'
    assert config.count(prefix) == 1, name
    blocks[name] = config.split(prefix, 1)[1].split('\n}', 1)[0]
    for key, target in (("n", "noalt"), ("m", "mouse"), ("v", "vm")):
        assert (f"bindsym --inhibited Mod4+Mod1+{key} exec bash "
                f"$trial/mode-control.sh toggle {target}") in blocks[name]
# In noalt mode Alt is deliberately released to applications;
# Super+Ctrl resize must still provide all eight inverse width/height actions.
resize_actions = {
    "Left": "resize shrink width 30 px",
    "Right": "resize grow width 30 px",
    "Up": "resize shrink height 30 px",
    "Down": "resize grow height 30 px",
    "h": "resize shrink width 30 px",
    "l": "resize grow width 30 px",
    "k": "resize shrink height 30 px",
    "j": "resize grow height 30 px",
}
for key, action in resize_actions.items():
    binding = f"bindsym Mod4+Control+{key} {action}"
    assert blocks["noalt"].splitlines().count("    " + binding) == 1, binding
    assert ("bindsym Mod1+Control+" + key) not in blocks["noalt"]
# NoAlt releases Alt-only chords while retaining Super and explicit
# Super+Alt utility/mode chords.
assert not any(line.strip().startswith("bindsym Mod1+")
               for line in blocks["noalt"].splitlines())
for line in (
    "bindsym Mod4+space exec bash $trial/ipc.sh notifications hideFirstPopup",
    "bindsym Mod4+Shift+w exec bash $trial/awtwall.sh --random-current",
    "bindsym Mod4+Control+w exec bash $trial/awtwall.sh --random-all",
    "bindsym Mod4+Mod1+w exec bash $trial/awtwall.sh --random-all-different",
    "bindsym Mod4+Mod1+e exec bash $trial/ipc.sh control toggleLockscreenEditor",
    "bindsym Mod4+Mod1+equal exec bash $trial/hypr-ddc-brightness.sh up 5",
    "bindsym Mod4+Mod1+minus exec bash $trial/hypr-ddc-brightness.sh down 5",
    "bindsym Mod4+Mod1+Shift+r reload",
    "bindsym Mod4+Control+Shift+bracketleft move workspace to output left",
    "bindsym Mod4+Control+Shift+bracketright move workspace to output right",
):
    assert blocks["noalt"].splitlines().count("    " + line) == 1, line
assert "fuzzel" not in config
assert "Mod4+2 workspace number 2" in blocks["noalt"]
assert "Mod4+Tab exec python3 $trial/focus-cycle.py next" in blocks["noalt"]
assert "Mod4+Shift+Tab exec python3 $trial/focus-cycle.py prev" in blocks["noalt"]
assert "Mod4+Mod1+2 workspace number 2" in blocks["vm"]
assert "Mod4+Mod1+Shift+2 move container to workspace number 2" in blocks["vm"]
assert "button1" not in blocks["mouse"]
assert 'exec_always bash $trial/mode-state.sh sync' in config
render = (TRIAL / "render-quickshell.py").read_text()
assert "'/sway/awtarchy/scripts/mode-control.sh'" in render
assert '[bar.mouseSubmapScript, "toggle", "mouse"]' in render
assert 'boolean:transient:true' in (TRIAL / "mode-control.sh").read_text()
assert 'submap: ON' in (TRIAL / "mode-control.sh").read_text()
assert 'Mouse submap (native drag modifier required)' in render
assert 'Current mode: ' not in render
flyout = (TRIAL / "SwayFlyoutWindow.qml").read_text()
assert '((cornerRole || notificationRole) && (placement === "top"' in flyout
assert '((cornerRole || notificationRole) && (placement === "left"' in flyout
with tempfile.TemporaryDirectory(prefix="sway-modes-") as tmp:
    home = Path(tmp)
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    binpath = home / "bin"
    binpath.mkdir()
    installed = home / ".config/sway/awtarchy/scripts"
    installed.mkdir(parents=True)
    (installed / "mode-state.sh").write_text((TRIAL / "mode-state.sh").read_text())
    mock = binpath / "swaymsg"
    mock.write_text("""#!/usr/bin/env python3
import json, os, pathlib, sys
p = pathlib.Path(os.environ["MOCK_MODE_FILE"])
args = sys.argv[1:]
if args == ["-r", "-t", "get_binding_state"]:
    if os.environ.get("MOCK_NO_IPC") == "1":
        sys.exit(9)
    print(json.dumps({"name": p.read_text().strip()}))
elif args[:3] == ["-r", "-t", "command"]:
    name = args[3].removeprefix('mode "').removesuffix('"')
    if os.environ.get("MOCK_REJECT") == "1":
        print('[{"success": false}]')
    else:
        p.write_text(name)
        print('[{"success": true}]')
else:
    sys.exit(3)
""")
    mock.chmod(0o755)
    state = home / "fake-mode"
    state.write_text("default")
    env = dict(os.environ, HOME=str(home), XDG_RUNTIME_DIR=str(runtime),
               XDG_STATE_HOME=str(home / "state"),
               XDG_CURRENT_DESKTOP="sway", WAYLAND_DISPLAY="wayland-1",
               SWAYSOCK=str(home / "socket"), MOCK_MODE_FILE=str(state),
               PATH=str(binpath) + os.pathsep + os.environ["PATH"])
    def call(*args, reject=False):
        return subprocess.run(["bash", str(TRIAL / "mode-control.sh"), *args],
                              env=dict(env, MOCK_REJECT="1" if reject else "0"),
                              capture_output=True, text=True, timeout=6)
    for name in ("noalt", "mouse", "vm"):
        result = call("toggle", name)
        assert result.returncode == 0, result.stderr
        assert state.read_text() == name
        assert (runtime / "awtarchy-sway-submap").read_text().strip() == name
    assert call("toggle", "vm").returncode == 0
    assert state.read_text() == "default"
    assert call("toggle", "mouse").returncode == 0
    assert call("reset").returncode == 0
    assert state.read_text() == "default"
    assert (runtime / "awtarchy-sway-submap").read_text() == ""
    assert call("toggle", "noalt", reject=True).returncode != 0
    assert state.read_text() == "default"
    state.write_text("custom-user-mode")
    assert call("toggle", "vm").returncode != 0
    assert state.read_text() == "custom-user-mode"
    state.write_text("noalt")
    result = subprocess.run(["bash", str(installed / "mode-state.sh"), "sync"],
                            env=env, capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert (runtime / "awtarchy-sway-submap").read_text().strip() == "noalt"
    # Every native submap survives a relogin; switching it off survives too.
    preference = home / "state/awtarchy/sway-submap"
    def restore(**overrides):
        return subprocess.run(["bash", str(installed / "mode-state.sh"), "restore"],
                              env=dict(env, **overrides), capture_output=True,
                              text=True, timeout=6)

    for name in ("noalt", "mouse", "vm"):
        state.write_text("default")
        assert call("toggle", name).returncode == 0
        assert preference.read_text() == name + "\n"
        assert preference.stat().st_mode & 0o077 == 0
        state.write_text("default")
        (runtime / "awtarchy-sway-submap").unlink(missing_ok=True)
        result = restore()
        assert result.returncode == 0, (name, result.stderr)
        assert state.read_text() == name
        assert (runtime / "awtarchy-sway-submap").read_text().strip() == name
        assert call("toggle", name).returncode == 0
        assert state.read_text() == "default"
        assert preference.read_text() == ""
        assert restore().returncode == 0
        assert state.read_text() == "default"

    # Do not replace a custom mode already selected by native startup.
    preference.write_text("mouse\n")
    state.write_text("vm")
    assert restore().returncode == 0
    assert state.read_text() == "vm"
    assert (runtime / "awtarchy-sway-submap").read_text().strip() == "vm"
    assert preference.read_text() == "mouse\n"
    state.write_text("default")

    # A failed native restore cannot misrepresent the bar or erase preference.
    preference.write_text("vm\n")
    result = restore(MOCK_REJECT="1")
    assert result.returncode != 0, result.stderr
    assert state.read_text() == "default"
    assert (runtime / "awtarchy-sway-submap").read_text() == ""
    assert preference.read_text() == "vm\n"
    assert restore().returncode == 0
    assert state.read_text() == "vm"

    # Relogin with unavailable IPC must not display a previous mode.
    live = runtime / "awtarchy-sway-submap"
    live.write_text("noalt")
    assert restore(MOCK_NO_IPC="1").returncode != 0
    assert not live.exists()
    assert preference.read_text() == "vm\n"
    assert restore().returncode == 0
    assert live.read_text().strip() == "vm"

    # Invalid/user-controlled state is never dispatched or overwritten.
    state.write_text("default")
    preference.write_text("garbage\n")
    assert restore().returncode == 0
    assert state.read_text() == "default"
    assert preference.read_text() == "garbage\n"
    preference.unlink()
    linked_target = home / "user-mode"
    linked_target.write_text("noalt\n")
    preference.symlink_to(linked_target)
    assert restore().returncode != 0
    assert state.read_text() == "default"
    assert linked_target.read_text() == "noalt\n"

print("PASS: Sway all native submaps persist across relogin with confirmed state")
