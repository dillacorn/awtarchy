#!/usr/bin/env python3
"""Regression coverage for first-login Sway Quickshell failures."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "compositors/sway"


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


state = load("sway_state", TRIAL / "workspace-state.py")
sync = load("sway_sync", TRIAL / "sync.py")
# Late-added assets become tracked only when they match exact managed bytes.
source_sync = (TRIAL / "sync.py").read_text(encoding="utf-8")
# Existing stale hashes must also reconcile exact current stock; the actual
# A/B/C transition is exercised in test-sway-sync.py.
assert "if original.get(key) != target:" in source_sync
assert "updated[key] = target" in source_sync
assert "exact source match; no file write" in source_sync
monitors = [
    {"type": "output", "name": "DP-1", "nodes": [
        {"type": "workspace", "name": "2", "nodes": [
            {"type": "con", "name": "Firefox", "app_id": "firefox",
             "visible": True, "focused": True, "id": 20}
        ], "floating_nodes": []},
        {"type": "workspace", "name": "4", "nodes": [
            {"type": "con", "name": "Steam", "app_id": None, "window": 40,
             "window_properties": {"class": "steam"}, "visible": False,
             "focused": False, "id": 40}
        ], "floating_nodes": []},
        {"type": "workspace", "name": "__i3_scratch", "nodes": [
            {"type": "con", "name": "Awtarchy Quick Settings",
             "app_id": "quickshell", "id": 44}
        ], "floating_nodes": []},
    ], "floating_nodes": []}
]
workspaces = [
    {"num": 2, "name": "2", "output": "DP-1", "visible": True, "focused": True},
    {"num": 4, "name": "4", "output": "DP-1", "visible": False, "focused": False},
    {"num": -1, "name": "__i3_scratch", "output": "__i3", "visible": False},
]
result = state.collect({"type": "root", "nodes": monitors}, workspaces)
assert [w["id"] for w in result] == [2, 4], result
assert [len(w["clients"]) for w in result] == [1, 1], result
assert result[1]["clients"][0]["app_id"] == "steam"
assert result[1]["clients"][0]["title"] == "Steam"
assert result[0]["focused"] and not result[1]["focused"]

config = (TRIAL / "config").read_bytes()
profile = ("output DP-1 mode 1920x1080@400.00201Hz position 0 1080 scale 1\n"
           "output DP-3 mode 1920x1080@239.761Hz position 0 0 scale 1\n")
start = b"# AWTARCHY-SWAY-OUTPUTS-BEGIN"
end = b"# AWTARCHY-SWAY-OUTPUTS-END"
old = config.replace(start + b"\n", start + b"\n" + profile.encode(), 1)
new = config.replace(b"gaps inner 6", b"gaps inner 7")
merged = sync.prepare_config_update(old, new)
assert profile.encode() in merged
assert b"gaps inner 7" in merged
assert merged.split(start, 1)[1].split(end, 1)[0] == old.split(start, 1)[1].split(end, 1)[0]
for invalid in (old.replace(start, b"missing"), new.replace(end, b"missing")):
    try:
        sync.prepare_config_update(invalid, new)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid compositor output markers accepted")

with tempfile.TemporaryDirectory(prefix="sway-ui-regression-") as directory:
    temp = Path(directory)
    shell = temp / "awtarchy-sway"
    subprocess.run([
        "python3", str(TRIAL / "render-quickshell.py"),
        "--source", str(ROOT / "config/quickshell/awtarchy"),
        "--dest", str(shell), "--bridge-dir", str(TRIAL)
    ], check=True, timeout=40)
    bar = (shell / "Bar.qml").read_text(encoding="utf-8")
    qml_shell = (shell / "shell.qml").read_text(encoding="utf-8")
    # Prevent foreign compositor operations even on dual installs.
    for name in ("TitleBarsCard.qml", "DisplayScaleSettings.qml",
                 "FloatingWindowsCard.qml", "FloatingWindowsState.qml"):
        rendered = (shell / name).read_text(encoding="utf-8")
        assert rendered == (TRIAL / name).read_text(encoding="utf-8")
        assert "/hypr/" not in rendered and "scxctl-helper" not in rendered
    titlebars = (shell / "TitleBarsCard.qml").read_text()
    assert "Process {" not in titlebars and "FileView {" not in titlebars
    floating = (shell / "FloatingWindowsState.qml").read_text()
    assert '"/sway/awtarchy/scripts/native-settings.py"' in floating
    assert '["python3", root.helper, "floating", "watch"]' in floating
    assert "Timer {" not in floating
    assert "listenerReady" in floating and "requestedEnabled" in floating
    scale = (shell / "DisplayScaleSettings.qml").read_text()
    assert '"/sway/awtarchy/scripts/native-settings.py"' in scale
    assert '"scale", "status", statusMonitor' in scale
    assert '"scale", "set", writeMonitor' in scale
    assert "nwg-displays" in scale
    theme = (shell / "Theme.qml").read_text(encoding="utf-8")
    quicksettings = (shell / "QuickSettings.qml").read_text(encoding="utf-8")
    upstream_quicksettings = (
        ROOT / "config/quickshell/awtarchy/QuickSettings.qml"
    ).read_text(encoding="utf-8")
    # The Sway backend has two independent output parameters: the popup's
    # panel output and the selected display's brightness output. Do not
    # refresh the slider from the popup output after changing DP-3 -> DP-1.
    assert (
        '"--status-json",\n'
        '            monitorName,\n'
        '            (brightnessTarget.length > 0 ? brightnessTarget : monitorName)'
    ) in quicksettings
    assert (
        '"--status-json",\n'
        '            monitorName,\n'
        '            (brightnessTarget.length > 0 ? brightnessTarget : monitorName)'
    ) in upstream_quicksettings
    for source in (quicksettings, upstream_quicksettings):
        assert 'refreshBrightness ? "refresh-brightness" : "cached-brightness"' in source
    assert 'queueAction(["brightness-percent", target, String(next)]' in quicksettings
    picker = (shell / "ThemePicker.qml").read_text(encoding="utf-8")
    assert bar.count("acceptedModifiers: Qt.AltModifier") == 2
    assert bar.count("SwayDragBridge.beginBarDrag") == 1
    assert bar.count("onActiveTranslationChanged:") == 2
    assert qml_shell.count("target: SwayDragBridge") == 1
    assert "root.barDropPending && root.barDragMonitor === monitorName ? 5 : 0" in qml_shell, (
        "Sway bar must keep layer-shell geometry stable throughout ALT+left drag")
    assert "dragVisualActive ? 5 : 0" not in qml_shell
    assert "SwayBridge.moveWorkspace" in bar
    assert 'return workspace.focused || workspace.active || workspace.toplevels.values.length > 0;' in bar
    assert '/sway/awtarchy/scripts/ddc.sh' in bar
    assert '/hypr/scripts/ddc_brightness.sh' not in bar
    assert "/quickshell/awtarchy-sway/theme.json" in theme
    assert "/sway/awtarchy/scripts/theme-apply.sh" in picker
    assert (shell / "SwayDragBridge.qml").is_file()
    assert (shell / "ScreenSharePicker.qml").is_file()
    assert 'target: "screenshare"' in qml_shell
    assert 'ScreenSharePicker.open(requestFile)' in qml_shell
    assert "SwayBridge" in qml_shell
    # Sway does not have toplevel title at initial map; pre-float by app ID.
    assert 'for_window [app_id="(?i)^(quickshell|awtarchy-sway|awtarchy-sway-quickshell)$"] floating enable' in config.decode()
    # Do not erase the workspace bar on a temporary empty Sway IPC snapshot.
    bridge = (shell / "SwayBridge.qml").read_text(encoding="utf-8")
    # Quickshell exports ToplevelManager from Quickshell.Wayland, not
    # Quickshell.WindowManager. A missing optional native toplevel module must
    # not prevent the independent swaymsg workspaces from populating the bar.
    assert "import Quickshell.Wayland" in bridge
    assert "import Quickshell.WindowManager" not in bridge
    # Utility toggles now use Sway IPC, not the optional toplevel manager.
    assert bridge.count('typeof ToplevelManager === "undefined"') == 1
    assert 'const mappedWorkspaces = [];' in bridge
    assert 'root.workspaces = { values: mappedWorkspaces };' in bridge

    assert "if (!mappedWorkspaces.length)" in bridge
    assert "I3.workspaces.values || []" in bridge

source = (TRIAL / "capture.sh").read_text(encoding="utf-8")
assert 'satty --filename "$image"' in source
assert "slurp -r -f" in source
assert "hyprpicker" not in source
assert "hyprctl" not in source
assert "wl-copy --type image/png" in source
script = (TRIAL / "theme-apply.sh").read_text(encoding="utf-8")
assert '/quickshell/awtarchy-sway/theme.json' in script
assert "hyprctl" not in script
assert 'HYPR_LUA=' not in script

for name, title in (
    ("launcher", "Awtarchy Application Search"),
    ("clipboard", "Awtarchy Clipboard History"),
    ("quick-settings", "Awtarchy Quick Settings"),
    ("notifications", "Awtarchy Notification Center"),
    ("network", "Awtarchy Network"),
    ("bluetooth", "Awtarchy Bluetooth"),
    ("battery", "Awtarchy Battery"),
):
    cfg = config.decode()
    assert 'for_window [title="^' + title + '$"] floating enable' in cfg, name
assert "bindsym $alt+Shift+m exec python3 $trial/toggle-utility.py maccel" in config.decode()
assert "bindsym $super+Shift+m exec python3 $trial/toggle-utility.py maccel" in config.decode()
assert 'bindsym $super+t exec bash $trial/ipc.sh themes toggle' in config.decode()
assert "exec_always bash $trial/theme-colors.sh" in config.decode()
assert "client.focused" in (TRIAL / "theme-colors.sh").read_text()
assert "theme-colors.sh" in (TRIAL / "theme-apply.sh").read_text()
assert 'themes:toggle' in (TRIAL / "ipc.sh").read_text()
assert 'toggle-utility.py' in (TRIAL / "SwayBridge.qml").read_text()
assert 'for_window [app_id="^maccel$"] floating enable' in config.decode()
assert 'for_window [class="^maccel$"] floating enable' in config.decode()

print("PASS: Sway hidden workspace occupancy, scratchpad filtering, UI positioning, gestures, theme and Satty")
