#!/usr/bin/env python3
"""Regression checks for Sway Quickshell popups using layer-shell surfaces.

These checks prove the generated Sway shell does not expose its flyouts as
ordinary Sway tiled application windows. Live rendering still needs a real
Sway + Quickshell session.
"""
from pathlib import Path
import importlib.util
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
TRIAL = ROOT / "compositors/sway"
RENDERER = TRIAL / "render-quickshell.py"
UPSTREAM = ROOT / "config/quickshell/awtarchy"

spec = importlib.util.spec_from_file_location("sway_renderer", RENDERER)
renderer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(renderer)

expected = {
    "Launcher.qml": ("launcherWindow", "launcher", "requestedPlacement"),
    "ClipboardMenu.qml": ("clipboardWindow", "clipboard", "placement"),
    "Notifications.qml": ("centerWindow", "notifications", "placement"),
    "QuickSettings.qml": ("quickSettingsWindow", "quick-settings", "placement"),
    "NetworkMenu.qml": ("networkWindow", "network", "placement"),
    "BluetoothMenu.qml": ("bluetoothWindow", "bluetooth", "placement"),
    "BatteryMenu.qml": ("batteryWindow", "battery", "placement"),
    "AiMenu.qml": ("aiWindow", "ai", "placement"),
}
assert renderer.SWAY_LAYER_FLYOUTS == expected
shell_helper = (TRIAL / "SwayFlyoutWindow.qml").read_text(encoding="utf-8")
for required in (
    "PanelWindow {",
    "WlrLayershell.layer: WlrLayer.Top",
    'WlrLayershell.keyboardFocus: surfaceRole === "launcher"',
    "WlrKeyboardFocus.OnDemand",
    "exclusionMode: ExclusionMode.Ignore",
    "anchors {",
    "left: true",
    "top: true",
    "margins {",
    "left: popup.offsetX",
    "top: popup.offsetY",
    'surfaceRole === "launcher"',
    'placement === "top"',
    'placement === "left"',
    "BarState.barSizeFor(",
):
    assert required in shell_helper, f"Layer-shell helper missing {required!r}"
assert "\nFloatingWindow {" not in shell_helper
for required in (
    "acceptedButtons: Qt.RightButton",
    "acceptedModifiers: Qt.AltModifier",
    "grabPermissions: PointerHandler.CanTakeOverFromAnything",
    "resizePreviewWidth",
    "resizePreviewHeight",
    "signal resizeCommitted(int resizedWidth, int resizedHeight)",
    "popup.resizeCommitted(popup.resizePreviewWidth,",
    "popup.resizePreviewHeight);",
    "popup.requestActivate()",
    'surfaceRole === "launcher"',
    "WlrKeyboardFocus.Exclusive",
):
    assert required in shell_helper, required
assert shell_helper.index("popup.resizeCommitted(popup.resizePreviewWidth,") < shell_helper.index("onActiveTranslationChanged:"), (
    "Sway resize must notify original size owner only on release")
assert "popup.implicitWidth = popup.resizePreviewWidth" not in shell_helper
assert "popup.implicitHeight = popup.resizePreviewHeight" not in shell_helper

with tempfile.TemporaryDirectory(prefix="awtarchy-sway-flyout-") as directory:
    output = Path(directory) / "awtarchy-sway"
    subprocess.run([
        sys.executable, str(RENDERER),
        "--source", str(UPSTREAM),
        "--dest", str(output),
        "--bridge-dir", str(TRIAL),
    ], check=True, timeout=40)

    assert (output / "SwayFlyoutWindow.qml").read_bytes() == (
        TRIAL / "SwayFlyoutWindow.qml").read_bytes()

    for filename, (window_id, role, placement) in expected.items():
        original = (UPSTREAM / filename).read_text(encoding="utf-8")
        rendered = (output / filename).read_text(encoding="utf-8")
        assert original.count("FloatingWindow {") == 1, filename
        assert rendered.count("SwayFlyoutWindow {") == 1, filename
        assert "FloatingWindow {" not in rendered, filename
        assert (
            f"    SwayFlyoutWindow {{\n"
            f"        id: {window_id}\n"
            f'        surfaceRole: "{role}"\n'
            f"        placement: root.{placement}\n"
        ) in rendered, filename
        # Awtarchy's common source for Hyprland must retain its original
        # toplevel type, instead of being mutated by Sway's renderer.
        assert "    FloatingWindow {" in original, filename
        assert "SwayFlyoutWindow" not in original, filename
        owner_method = "setWindowSize" if filename == "Launcher.qml" else "applyWindowSize"
        assert (
            f"onResizeCommitted: (width, height) => root.{owner_method}(width, height)"
        ) in rendered, filename
        assert f"function {owner_method}(width, height)" in rendered, filename

        # The Sway window's Qt mapped width/height can lag or differ from
        # the requested layer-shell geometry. The owner must use the same
        # authoritative dimensions for dirty state, Save, Copy and Restore.
        if filename == "Launcher.qml":
            assert (
                "readonly property int liveWidth: "
                "Math.round(launcherWindow.implicitWidth)"
            ) in rendered, filename
            assert (
                "readonly property int liveHeight: "
                "Math.round(launcherWindow.implicitHeight)"
            ) in rendered, filename
            assert "Math.round(launcherWindow.width)" not in rendered, filename
            assert "Math.round(launcherWindow.height)" not in rendered, filename
            assert '"save-view",' in rendered, filename
            assert "String(liveWidth)" in rendered, filename
            assert "String(liveHeight)" in rendered, filename
        else:
            assert (
                "readonly property int livePanelWidth: configuredPanelWidth"
            ) in rendered, filename
            assert (
                "readonly property int livePanelHeight: configuredPanelHeight"
            ) in rendered, filename
            assert (
                f"Math.round({window_id}.width)"
            ) not in rendered, filename
            assert (
                f"Math.round({window_id}.height)"
            ) not in rendered, filename
            assert '"save-flyout",' in rendered, filename
            assert "String(livePanelWidth)" in rendered, filename
            assert "String(livePanelHeight)" in rendered, filename
            assert "savedView.width !== livePanelWidth" in rendered, filename
            assert "savedView.height !== livePanelHeight" in rendered, filename

        assert "function saveDisplaySettings()" in rendered, filename
        assert "function discardDraft()" in rendered, filename

        # The shared Hyprland implementation must still read its actual
        # floating toplevel size and retain the original save semantics.
        if filename == "Launcher.qml":
            assert "Math.round(launcherWindow.width)" in original
            assert "Math.round(launcherWindow.height)" in original
        else:
            assert f"Math.round({window_id}.width)" in original
            assert f"Math.round({window_id}.height)" in original

    # Sway's wl_pointer sends one full 120-unit wheel notch alongside a
    # 15-unit axis movement. Qt can expose both in a WheelEvent. A pixel-first
    # 24-unit threshold would require two notches for each brightness action.
    # Only complete angle steps take precedence; keep pixel-only/small-angle
    # input (such as a touchpad) on the existing smoothing path.
    upstream_button = (UPSTREAM / "BarButton.qml").read_text(encoding="utf-8")
    sway_button = (output / "BarButton.qml").read_text(encoding="utf-8")
    assert (
        "const rawPixelDelta = Number(wheel.pixelDelta.y);\\n"
        "        if (Number.isFinite(rawPixelDelta) && rawPixelDelta !== 0) {"
    ).replace("\\n", "\n") in upstream_button
    assert (
        "const angleDelta = Number(wheel.angleDelta.y);\\n"
        "        const rawPixelDelta = Number(wheel.pixelDelta.y);"
    ).replace("\\n", "\n") in sway_button
    assert (
        "if (Number.isFinite(rawPixelDelta) && rawPixelDelta !== 0\\n"
        "                && !(Number.isFinite(angleDelta)\\n"
        "                     && Math.abs(angleDelta) >= wheelAngleStep)) {"
    ).replace("\\n", "\n") in sway_button
    assert sway_button.count("const angleDelta = Number(wheel.angleDelta.y);") == 1
    assert "wheelAngleRemainder += angleDelta;" in sway_button
    assert "wheelPixelRemainder += pixelDelta;" in sway_button
    assert "readonly property real wheelAngleStep: 120" in sway_button
    assert "readonly property real wheelPixelStep: 24" in sway_button

    # Native notification popups already use layer-shell; only the
    # notification center should be replaced.
    notifications = (output / "Notifications.qml").read_text(encoding="utf-8")
    assert notifications.count("PanelWindow {") >= 1
    assert 'WlrLayershell.namespace: "awtarchy-notification-popup"' in notifications

    # The existing Quickshell prewarm and focus callbacks remain present.
    launcher = (output / "Launcher.qml").read_text(encoding="utf-8")
    assert "root.positionLauncher()" in launcher
    assert "search.forceActiveFocus();" in launcher
    assert "launcherWindow.visible = true;" in launcher
    assert "root.resizeStartWidth + activeTranslation.x" not in launcher, (
        "Hyprland live-resize handler must not compete with Sway drag handler")

    power = (output / "PowerMenu.qml").read_text(encoding="utf-8")
    assert 'WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive' in power
    assert 'powerWindow.requestActivate();' in power
    assert 'keyCatcher.forceActiveFocus();' in power
    assert 'function beginOnOutput(output: string): string { return root.beginOnOutput(output); }' in power
    begin = power.split("    function beginOnOutput(output: string): string {", 1)[1].split(
        "    function openFocused()", 1)[0]
    assert begin.index("if (actionPending)") < begin.index("if (powerWindow.visible)")
    assert begin.index("close();") < begin.index("Quickshell.screens.find")
    assert 'const screen = Quickshell.screens.find(s => s.name === output);' in begin
    assert 'if (!output || !screen)' in begin
    assert 'return "unavailable";' in begin
    assert 'openForScreen(screen);' in begin
    assert "focusedScreen()" not in begin and "Quickshell.screens[0]" not in begin
    assert "powerWindow.screen = targetScreen;" in power

    picker = (output / "ThemePicker.qml").read_text(encoding="utf-8")
    assert picker.count("Keys.onEscapePressed: root.close()") >= 2

position = (TRIAL / "position.sh").read_text(encoding="utf-8")
assert "if [[ \"$action\" == prepare ]]" in position
assert "post-map floating or" in position
assert "swaymsg -r -t get_tree" not in position
assert "floating enable, resize" not in position
assert "move absolute position" not in position
assert "exit 0" in position

# The user updater gets the new component from the same generator and treats
# it as a managed file, not a symlink back into Hyprland's shell.
sync = (TRIAL / "sync.py").read_text(encoding="utf-8")
setup = (TRIAL / "setup.sh").read_text(encoding="utf-8")
assert "render-quickshell.py" in sync
assert "render-quickshell.py" in setup
assert '"$temp/awtarchy-sway/"*' in setup

print("PASS: eight Sway flyouts map directly as layer-shell, with no tiled intermediary")
