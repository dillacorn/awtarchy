#!/usr/bin/env python3
"""Generate an isolated Sway profile from Awtarchy's current Hyprland UI source.

This does not modify or symlink the existing shell. Scripts that need native
Sway IPC must be implemented separately and reviewed before a live trial.
"""
import argparse
from pathlib import Path
import re
import shutil
import sys

BRIDGE_FILES = ("ScreenSharePicker.qml", "SwayBridge.qml", "SwayFocusGrab.qml", "ScreenShareGuardCard.qml", "SwayDragBridge.qml", "SwayFlyoutWindow.qml")
# The shared Awtarchy UI has per-flyout capture exclusion controls.
# Sway does not provide a verified equivalent to Hyprland's capture rules.
# Never advertise those controls as effective, or corrupt shared Hyprland
# capture preferences while a Sway user saves other appearance settings.
CAPTURE_SURFACES = {
    "Launcher.qml": "launcher",
    "ClipboardMenu.qml": "clipboard",
    "Notifications.qml": "notifications",
    "NetworkMenu.qml": "network",
    "QuickSettings.qml": "quick_settings",
    "BluetoothMenu.qml": "bluetooth",
    "BatteryMenu.qml": "battery",
    "AiMenu.qml": "ai",
}

# These eight modules declare regular application toplevels in the Hyprland
# source. The Sway render uses native layer-shell panels instead so no Sway
# workspace ever sees an intermediate tiled window.
SWAY_LAYER_FLYOUTS = {
    "Launcher.qml": ("launcherWindow", "launcher", "requestedPlacement"),
    "ClipboardMenu.qml": ("clipboardWindow", "clipboard", "placement"),
    "Notifications.qml": ("centerWindow", "notifications", "placement"),
    "QuickSettings.qml": ("quickSettingsWindow", "quick-settings", "placement"),
    "NetworkMenu.qml": ("networkWindow", "network", "placement"),
    "BluetoothMenu.qml": ("bluetoothWindow", "bluetooth", "placement"),
    "BatteryMenu.qml": ("batteryWindow", "battery", "placement"),
    "AiMenu.qml": ("aiWindow", "ai", "placement"),
}


def render_layer_flyout(text: str, filename: str) -> str:
    window_id, role, placement = SWAY_LAYER_FLYOUTS[filename]
    source = f'    FloatingWindow {{\\n        id: {window_id}\\n'
    target = (
        f'    SwayFlyoutWindow {{\\n'
        f'        id: {window_id}\\n'
        f'        surfaceRole: "{role}"\\n'
        f'        placement: root.{placement}\\n'
    )
    # Use actual newlines above: escaping in a code-generation helper is
    # intentional, but the generated content remains ordinary QML.
    source = source.replace('\\n', '\n')
    target = target.replace('\\n', '\n')
    if filename == "Notifications.qml":
        target += "        edgeAnchor: root.anchorAlongEdge\\n".replace('\\n', '\n')
    # Each original menu owns its per-monitor size overrides, settingsDirty
    # flag and Save button. Keep that binding instead of writing directly to
    # PanelWindow.implicitWidth/Height from the shared Sway drag handler.
    size_method = "setWindowSize" if filename == "Launcher.qml" else "applyWindowSize"
    target += (
        f"        onResizeCommitted: (width, height) => root.{size_method}(width, height)\\n"
    ).replace('\\n', '\n')
    if text.count(source) != 1:
        raise ValueError(f"Missing exact Sway flyout window: {filename}:{window_id}")
    if text.count("FloatingWindow {") != 1:
        raise ValueError(f"Unexpected extra toplevel windows in {filename}")
    # The Hyprland owners read QWindow.width/height, where the compositor
    # reports the resized floating toplevel dimensions. Under Sway's layer
    # shell the requested geometry is instead driven by implicitWidth/Height,
    # or by each popup's configuredPanelWidth/Height. Reading the mapped
    # PanelWindow geometry for Save can silently persist the old dimensions
    # (and leave settingsDirty false after a successful drag).
    #
    # Keep the existing owner save/cancel/restore logic intact, but make its
    # "live" dimension source authoritative for Sway alone.
    if filename == "Launcher.qml":
        substitutions = {
            "readonly property int liveWidth: Math.round(launcherWindow.width)":
                "readonly property int liveWidth: Math.round(launcherWindow.implicitWidth)",
            "readonly property int liveHeight: Math.round(launcherWindow.height)":
                "readonly property int liveHeight: Math.round(launcherWindow.implicitHeight)",
        }
    else:
        expected_width = (
            f"readonly property int livePanelWidth: {window_id}.visible "
            f"&& {window_id}.width > 0\\n"
            f"        ? clampWidth(Math.round({window_id}.width)) : configuredPanelWidth"
        ).replace('\\n', '\n')
        if filename == "QuickSettings.qml":
            expected_height = (
                f"readonly property int livePanelHeight: {window_id}.visible "
                f"&& !root.settingsOpen\\n"
                f"        && {window_id}.height > 0\\n"
                f"        ? clampHeight(Math.round({window_id}.height)) : configuredPanelHeight"
            ).replace('\\n', '\n')
        else:
            expected_height = (
                f"readonly property int livePanelHeight: {window_id}.visible "
                f"&& {window_id}.height > 0\\n"
                f"        ? clampHeight(Math.round({window_id}.height)) : configuredPanelHeight"
            ).replace('\\n', '\n')
        substitutions = {
            expected_width: "readonly property int livePanelWidth: configuredPanelWidth",
            expected_height: "readonly property int livePanelHeight: configuredPanelHeight",
        }
    rendered = text.replace(source, target, 1)
    for original, replacement in substitutions.items():
        if rendered.count(original) != 1:
            raise ValueError(f"Sway flyout live geometry source changed: {filename}")
        rendered = rendered.replace(original, replacement, 1)
    return rendered



def prefer_sway_discrete_wheel(text: str) -> str:
    """Give a full mouse-wheel notch precedence over its pixel companion.

    Sway exposes 120 axis-value units plus a 15-unit surface axis movement
    per notch. If Qt forwards both deltas, upstream BarButton consumes the
    15-unit pixel movement first and waits for its 24-pixel threshold, so the
    brightness control may need two notches for one 5% adjustment. Only full
    discrete angle steps take precedence: keep smooth touchpad gestures on
    their existing pixel accumulator and preserve high-resolution fractions.
    """
    pixel_source = (
        "        const rawPixelDelta = Number(wheel.pixelDelta.y);\n"
        "        if (Number.isFinite(rawPixelDelta) && rawPixelDelta !== 0) {"
    )
    pixel_target = (
        "        const angleDelta = Number(wheel.angleDelta.y);\n"
        "        const rawPixelDelta = Number(wheel.pixelDelta.y);\n"
        "        if (Number.isFinite(rawPixelDelta) && rawPixelDelta !== 0\n"
        "                && !(Number.isFinite(angleDelta)\n"
        "                     && Math.abs(angleDelta) >= wheelAngleStep)) {"
    )
    angle_source = (
        "        const angleDelta = Number(wheel.angleDelta.y);\n"
        "        if (Number.isFinite(angleDelta) && angleDelta !== 0) {"
    )
    angle_target = "        if (Number.isFinite(angleDelta) && angleDelta !== 0) {"
    for source, replacement in (
        (pixel_source, pixel_target),
        (angle_source, angle_target),
    ):
        if text.count(source) != 1:
            raise ValueError("Sway wheel source changed; refusing unverified rewrite")
        text = text.replace(source, replacement, 1)
    return text


def disable_unavailable_capture_controls(text: str, surface: str) -> str:
    expr = (
        r'readonly property bool captureAllowed: captureAllowedOverride >= 0'
        r'\n[ \t]*\? captureAllowedOverride === 1 : '
        r'BarState\.captureAllowedFor\("' + re.escape(surface) + r'"\)'
    )
    text, replaced = re.subn(expr, 'readonly property bool captureAllowed: true', text)
    if replaced != 1:
        raise ValueError("Capture state changed in " + surface + "; refusing unsafe UI rewrite")
    # On Sway/Umbriel this property is forced true only to mark the layer
    # visible in captures. It is not a user-editable preference. Comparing
    # it with a saved false preference makes every Save button permanently
    # clickable despite no size/appearance change.
    capture_dirty = "        || savedView.captureAllowed !== captureAllowed\n"
    if text.count(capture_dirty) != 1:
        raise ValueError("Capture dirty-state predicate changed in " + surface)
    text = text.replace(capture_dirty, "", 1)
    fn = re.compile(
        r'(?m)^    function toggleCaptureAllowed\(\) \{.*?^    \}',
        flags=re.DOTALL
    )
    replacement = (
        '    function toggleCaptureAllowed() {\n'
        '        settingsMessage = "Sway: capture exclusion is unavailable; '
        'this surface is visible in screen shares.";\n'
        '    }'
    )
    text, replaced = fn.subn(lambda _: replacement, text)
    if replaced != 1:
        raise ValueError("Capture toggle changed in " + surface + "; refusing unsafe UI rewrite")
    # Visual saves deliberately preserve capture state in the backend;
    # never substitute a stale cached capture permission on Sway.
    save = re.search(r"(?ms)^    function saveDisplaySettings\(\) \{.*?^    \}", text)
    if save is None or '"keep"' not in save.group():
        raise ValueError("Capture-safe visual save changed in " + surface)
    return text

TRANSLATIONS = {
    "/hypr/scripts/quickshell.sh": "/sway/awtarchy/scripts/quickshell.sh",
    "/hypr/scripts/quickshell_runtime_rules.sh": "/sway/awtarchy/scripts/runtime-rules.sh",
    "/hypr/scripts/quickshell_launcher_position.sh": "/sway/awtarchy/scripts/position.sh",
    "/hypr/scripts/quickshell_flyout_position.sh": "/sway/awtarchy/scripts/position.sh",
    "/hypr/scripts/quickshell_flyout_prepare.sh": "/sway/awtarchy/scripts/position.sh",
    "/hypr/scripts/hypr_quicksettings.sh": "/sway/awtarchy/scripts/quicksettings.sh",
    "/hypr/scripts/quickshell_application_state.sh": "/sway/awtarchy/scripts/application-state.sh",
    "/hypr/scripts/quickshell_cursor_theme.sh": "/sway/awtarchy/scripts/cursor-theme.sh",
    "/hypr/scripts/quickshell_sensitive_capture.sh": "/sway/awtarchy/scripts/sensitive-capture.sh",
    "/hypr/scripts/quickshell_wireguard.sh": "/awtarchy/scripts/quickshell_wireguard.sh",
    # Issue #107: the Tips TUI is provisioned in the shared directory for
    # optional compositors instead of depending on Hyprland dotfiles.
    "/hypr/scripts/awtarchy-tips-tui.sh": "/awtarchy/scripts/awtarchy-tips-tui.sh",
    "/hypr/scripts/quickshell_bar_drag_runtime.sh": "/sway/awtarchy/scripts/runtime-rules.sh",
    "/hypr/scripts/quickshell_theme_apply.sh": "/sway/awtarchy/scripts/theme-apply.sh",
    "/hypr/scripts/ddc_brightness.sh": "/sway/awtarchy/scripts/ddc.sh",
}

def render(source: Path, destination: Path, trial: Path):
    if not source.is_dir() or source.is_symlink():
        raise ValueError("Unsafe Quickshell source")
    if destination.exists() or destination.is_symlink():
        raise ValueError("Sway Quickshell destination already exists")
    candidates = sorted(source.iterdir())
    if not candidates or not any(p.name == "shell.qml" for p in candidates):
        raise ValueError("Quickshell source missing shell.qml")
    if any(p.is_symlink() or not p.is_file() for p in candidates):
        raise ValueError("Refusing unexpected Quickshell source entry")
    if any(not (trial / name).is_file() or (trial / name).is_symlink() for name in BRIDGE_FILES):
        raise ValueError("Missing Sway Wayland QML bridge")
    destination.mkdir(parents=True)
    try:
        for path in candidates:
            # Sway has no verified dynamic capture-shield API. Never allow the
            # Hyprland capture toggle to misrepresent protection.
            if path.name == "ScreenShareGuardCard.qml":
                shutil.copyfile(trial / path.name, destination / path.name)
                continue
            # Never call Hyprland configuration writers from a Sway session,
            # including when Hyprland is also installed.
            if path.name in ("TitleBarsCard.qml", "DisplayScaleSettings.qml",
                             "FloatingWindowsCard.qml", "FloatingWindowsState.qml"):
                shutil.copyfile(trial / path.name, destination / path.name)
                continue
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".qml":
                text = text.replace("import Quickshell.Hyprland\n", "import Quickshell.Wayland\n")
                text = text.replace("HyprlandFocusGrab", "SwayFocusGrab")
                text = re.sub(r"\bHyprland\b", "SwayBridge", text)
                if path.name in CAPTURE_SURFACES:
                    text = disable_unavailable_capture_controls(
                        text, CAPTURE_SURFACES[path.name])
                if path.name == "NetworkMenu.qml":
                    # Native layer-shell privacy exclusion is unverified in
                    # Sway and Umbriel. A customized helper returning success
                    # must not permit VPN secrets to appear in a captured layer.
                    guard = 'readonly property bool vpnLayerCaptureSupported: true'
                    if text.count(guard) != 1:
                        raise ValueError("Network VPN capture gate changed")
                    text = text.replace(
                        guard, 'readonly property bool vpnLayerCaptureSupported: false', 1)
                for old, new in TRANSLATIONS.items():
                    text = text.replace(old, new)
                if path.name == "BarState.qml":
                    old = 'Quickshell.env("HYPR_SUBMAP_STATE_FILE") || ((Quickshell.env("XDG_RUNTIME_DIR") || Quickshell.env("XDG_CACHE_HOME") || (Quickshell.env("HOME") + "/.cache")) + "/awtarchy-hypr-submap")'
                    new = '((Quickshell.env("XDG_RUNTIME_DIR") || Quickshell.env("XDG_CACHE_HOME") || (Quickshell.env("HOME") + "/.cache")) + "/awtarchy-sway-submap")'
                    if text.count(old) != 1:
                        raise ValueError("Shortcut hint mode state source changed")
                    text = text.replace(old, new, 1)
                if path.name == "CursorThemeSettings.qml":
                    replacements = (
                        ('property string cursorVariant: "classic"', 'property string cursorVariant: ""\n    property bool nativeCursor: false', 1),
                        ('if (writer.running || variant === cursorVariant',
                         'if (writer.running || statusRunner.running || root.nativeCursor', 1),
                        ('if (root.supportedVariants.indexOf(value) >= 0)\n                    root.cursorVariant = value;',
                         'const wasNative = root.nativeCursor;\n                root.nativeCursor = value === "native";\n                root.cursorVariant = root.supportedVariants.indexOf(value) >= 0 ? value : "";\n                if (root.nativeCursor) root.message = "Native configuration owns cursor theme";\n                else if (wasNative) root.message = "Saved preference; Sway has no live cursor readback";', 1),
                        ('active: root.cursorColor ===', 'active: root.cursorVariant.length > 0 && root.cursorColor ===', 3),
                        ('active: !root.cursorSharp', 'active: root.cursorVariant.length > 0 && !root.cursorSharp', 1),
                        ('active: root.cursorSharp', 'active: root.cursorVariant.length > 0 && root.cursorSharp', 1),
                        ('active: !root.cursorRightHand', 'active: root.cursorVariant.length > 0 && !root.cursorRightHand', 1),
                        ('active: root.cursorRightHand', 'active: root.cursorVariant.length > 0 && root.cursorRightHand', 1),
                        ('available: !writer.running', 'available: !writer.running && !statusRunner.running && !root.nativeCursor', 7),
                        ('root.message = "Bibata cursor applied";',
                         'root.message = root.runnerError.length > 0 ? root.runnerError.split("\\n")[0] : "Sway accepted the cursor theme";', 1),
                        ('property string message: ""',
                         'property string message: "Saved preference; Sway has no live cursor readback"', 1),
                    )
                    for old, new, count in replacements:
                        if text.count(old) != count:
                            raise ValueError("Sway cursor UI source drift: " + old)
                        text = text.replace(old, new)
                if path.name in SWAY_LAYER_FLYOUTS:
                    text = render_layer_flyout(text, path.name)
                    # Sway layer-shell positions belong to the target output.
                    # The Hyprland source keeps mapped windows on their old
                    # screen and moves them by compositor IPC. That no-op
                    # positioning path is wrong for a Sway PanelWindow, so
                    # explicitly remap on a cross-monitor handoff instead.
                    window_id, _, _ = SWAY_LAYER_FLYOUTS[path.name]
                    target_name = "target" if path.name == "ClipboardMenu.qml" else "targetScreen"
                    old_screen = (f"        if (!{window_id}.visible)\\n"
                                  f"            {window_id}.screen = {target_name};").replace('\\n', '\n')
                    new_screen = (f"        if ({window_id}.visible "
                                  f"&& {window_id}.screen !== {target_name})\\n"
                                  f"            {window_id}.visible = false;\\n"
                                  f"        {window_id}.screen = {target_name};").replace('\\n', '\n')
                    if text.count(old_screen) != 1:
                        raise ValueError(f"Missing Sway output handoff: {path.name}")
                    text = text.replace(old_screen, new_screen, 1)
                if path.name == "shell.qml":
                    text = text.replace("//@ pragma ShellId awtarchy", "//@ pragma ShellId awtarchy-sway")
                    text = text.replace("awtarchy-quickshell", "awtarchy-sway-quickshell")
                    # IPC only in the private Sway shell; Hyprland stays untouched.
                    idle_policy = """    // Native swayidle remains the normal timeout and pre-sleep owner. This
    // scope only rechecks an explicitly deferred suspend, and observes the
    // four-hour input-only display safeguard (ext-idle-notify v2).
    Scope {
        id: optionalIdlePolicy
        readonly property string script: root.configHome + "/sway/awtarchy/scripts/idle-action.sh"
        property bool deferredSuspend: false
        property bool safetyPoweredOff: false

        function cancelDeferred() {
            deferredSuspend = false;
        }

        IdleMonitor {
            id: nativeSuspendIdle
            timeout: 540
            respectInhibitors: true
            onIsIdleChanged: if (!isIdle) optionalIdlePolicy.cancelDeferred()
        }

        Timer {
            interval: 60000
            repeat: true
            running: optionalIdlePolicy.deferredSuspend && nativeSuspendIdle.isIdle
            onTriggered: if (!retrySuspend.running) retrySuspend.running = true
        }

        Process {
            id: retrySuspend
            command: ["bash", optionalIdlePolicy.script, "retry-suspend"]
            onExited: (exitCode, exitStatus) => {
                if (exitCode !== 75)
                    optionalIdlePolicy.cancelDeferred();
            }
        }

        IdleMonitor {
            id: inputSafetyIdle
            timeout: 14400
            respectInhibitors: false
            onIsIdleChanged: {
                if (isIdle) {
                    if (!safetyAction.running) safetyAction.running = true;
                } else if (optionalIdlePolicy.safetyPoweredOff) {
                    optionalIdlePolicy.safetyPoweredOff = false;
                    if (!wakeDisplays.running) wakeDisplays.running = true;
                }
            }
        }

        Process {
            id: safetyAction
            command: ["bash", optionalIdlePolicy.script, "protected-safety"]
            onExited: (exitCode, exitStatus) => {
                if (exitCode !== 0) return;
                if (inputSafetyIdle.isIdle)
                    optionalIdlePolicy.safetyPoweredOff = true;
                else if (!wakeDisplays.running)
                    wakeDisplays.running = true;
            }
        }

        Process {
            id: wakeDisplays
            command: ["bash", optionalIdlePolicy.script, "dpms-on"]
        }

        IpcHandler {
            target: "idlepolicy"
            function deferSuspend(): bool {
                optionalIdlePolicy.deferredSuspend = true;
                return true;
            }
            function cancelSuspend(): bool {
                optionalIdlePolicy.cancelDeferred();
                return true;
            }
            function canRetry(): bool {
                return optionalIdlePolicy.deferredSuspend && nativeSuspendIdle.isIdle;
            }
            function safetyIdle(): bool { return inputSafetyIdle.isIdle; }
        }
    }

"""
                    marker = "ShellRoot {\n    id: root\n"
                    if text.count(marker) != 1:
                        raise ValueError("Unexpected idle policy shell root")
                    text = text.replace(marker, marker + "\n" + idle_policy, 1)
                    if not text.endswith("\n}\n"):
                        raise ValueError("Unexpected Sway shell root ending")
                    text = text[:-2] + ("\\n"
                        '    IpcHandler {\\n'
                        '        target: "screenshare"\\n'
                        '        function open(requestFile: string): bool {\\n'
                        '            return ScreenSharePicker.open(requestFile);\\n'
                        '        }\\n'
                        '    }\\n'
                        '}\\n'
                    ).replace('\\n', '\n')
                if path.name == "FlyoutManager.qml":
                    # Hyprland's activewindow event does not exist on wlroots
                    # compositors. A stale event gate left competing layer-shell
                    # flyouts visible together. Close previous flyouts at the
                    # moment a different surface is claimed, inside Quickshell.
                    marker = "    property Connections hyprEventConnection: Connections {"
                    ending = "    function titleForSurface(surface) {"
                    if text.count(marker) != 1 or text.count(ending) != 1:
                        raise ValueError("Flyout focus ownership changed")
                    start = text.index(marker)
                    end = text.index(ending, start)
                    text = text[:start] + text[end:]
                    for old, new in (
                        ("        activeSurface = surface;",
                         "        closeRequested(surface);\n        activeSurface = surface;"),
                        ("        overlaySurface = key;",
                         '        closeRequested(key);\n        overlaySurface = key;'),
                    ):
                        if text.count(old) != 1:
                            raise ValueError("Flyout ownership protocol changed")
                        text = text.replace(old, new, 1)
                if path.name == "ThemePicker.qml":
                    # The theme manager is a native toplevel but still owns
                    # the themes overlay in the shared flyout coordinator.
                    marker = '    IpcHandler {\n        target: "themes"'
                    if text.count(marker) != 1:
                        raise ValueError("Theme picker IPC source changed")
                    text = text.replace(marker, '''    Connections {
        target: FlyoutManager
        function onCloseRequested(exceptSurface) {
            if (exceptSurface !== "themes" && pickerWindow.visible)
                root.close();
        }
    }

''' + marker, 1)
                if path.name == "BarButton.qml":
                    text = prefer_sway_discrete_wheel(text)
                if path.name == "Bar.qml":
                    # Sway has a separate active workspace on every output;
                    # focused is true on only one output. Show each visible
                    # empty workspace, not just the globally focused one.
                    predicate = 'return workspace.focused || workspace.toplevels.values.length > 0;'
                    if text.count(predicate) != 1:
                        raise ValueError("Sway workspace visibility predicate changed")
                    text = text.replace(
                        predicate,
                        'return workspace.focused || workspace.active '
                        '|| workspace.toplevels.values.length > 0;', 1)
                    text = text.replace(
                        'onRightClicked: Quickshell.execDetached([bar.wiremixScript])',
                        'onRightClicked: SwayBridge.toggleUtility("Wiremix", '
                        '["foot", "--app-id", "Wiremix", "--title", "Wiremix", '
                        '"wiremix", "-p", "auto", "-f", "30"])')
                    text = text.replace(
                        'readonly property string wiremixScript: configHome + "/hypr/scripts/wiremix-toggle.sh"\n',
                        '')
                    text = text.replace(
                        '/hypr/scripts/toggle_mouse_submap.sh',
                        '/sway/awtarchy/scripts/mode-control.sh')
                    text = text.replace(
                        'tooltip: "Toggle mouse submap"',
                        'tooltip: "Mouse submap (native drag modifier required)"')
                    # Retain the shared "Current submap" terminology for all
                    # supported compositors. The mouse mode cannot intercept
                    # bare pointer buttons in Sway or Umbriel.
                    text = text.replace(
                        '[bar.mouseSubmapScript, "reset"]',
                        '[bar.mouseSubmapScript, "reset"]')
                    text = text.replace(
                        '[bar.mouseSubmapScript, "toggle"]',
                        '[bar.mouseSubmapScript, "toggle", "mouse"]')
                    text = text.replace(
                        'Quickshell.env("HYPR_SUBMAP_STATE_FILE") || (runtimeHome + "/awtarchy-hypr-submap")',
                        '(runtimeHome + "/awtarchy-sway-submap")')
                    start = text.index("    function focusWorkspace(selector) {")
                    end = text.index("\n    }", start) + len("\n    }")
                    text = text[:start] + """    function focusWorkspace(selector) {
        SwayBridge.activateWorkspace(selector);
    }""" + text[end:]
                    # Sway provides workspace-manager Wayland operations; no
                    # false "move window" substitution for whole workspace.
                    # Both horizontal and vertical workspace arrows must be
                    # translated. Reject source drift instead of keeping a
                    # runnable-looking Hyprland command in the Sway shell.
                    for arrow in ("arrowSlot", "arrowSlotVertical"):
                        matches = [
                            line.strip() for line in text.splitlines()
                            if 'onClicked: Quickshell.execDetached(["hyprctl"' in line
                            and arrow + ".modelData.dir" in line
                        ]
                        if len(matches) != 1:
                            raise ValueError(
                                "Missing or duplicated workspace arrow: " + arrow
                            )
                        text = text.replace(
                            matches[0],
                            'onClicked: SwayBridge.moveWorkspace('
                            + arrow + '.modelData.dir)'
                        )
                if path.name == "Bar.qml":
                    # Layer-shell bars cannot be moved with Sway's window
                    # floating_modifier. Capture ALT+left drag in the bar Item
                    # and forward the preview/commit through Quickshell itself.
                    props = '    property bool wsDrawerOpen: false'
                    if text.count(props) != 1:
                        raise ValueError("Bar root state changed")
                    text = text.replace(props, props + '''
    property bool swayDragActive: false
    property string swayDragCandidate: "none"

    function beginSwayDrag() {
        swayDragActive = true;
        swayDragCandidate = "none";
        console.info("SwayBarDrag: received ALT+left press", monitorName);
        SwayDragBridge.beginBarDrag(monitorName);
    }
    function previewSwayDrag(dx, dy) {
        if (!swayDragActive || Math.max(Math.abs(dx), Math.abs(dy)) < 18)
            return;
        const candidate = Math.abs(dx) * 1.2 >= Math.abs(dy)
            ? (dx > 0 ? "right" : "left")
            : (dy > 0 ? "bottom" : "top");
        if (candidate !== swayDragCandidate) {
            swayDragCandidate = candidate;
            SwayDragBridge.previewBarDrag(monitorName, candidate);
        }
    }
    function finishSwayDrag() {
        if (!swayDragActive)
            return;
        swayDragActive = false;
        console.info("SwayBarDrag: released", monitorName, swayDragCandidate);
        SwayDragBridge.finishBarDrag(monitorName, swayDragCandidate);
        swayDragCandidate = "none";
    }
''')
                    for orientation, layout in (
                        ("Horizontal", "horizontalLayout"),
                        ("Vertical", "verticalLayout"),
                    ):
                        anchor = '    Item {\n        id: ' + layout + '\n'
                        if text.count(anchor) != 1:
                            raise ValueError("Missing Sway bar layout: " + layout)
                        handler = '''
        DragHandler {
            id: swayBarDragORIENTATION
            acceptedButtons: Qt.LeftButton
            acceptedModifiers: Qt.AltModifier
            target: null
            dragThreshold: 5
            grabPermissions: PointerHandler.CanTakeOverFromAnything
            onActiveChanged: {
                if (active)
                    bar.beginSwayDrag();
                else
                    bar.finishSwayDrag();
            }
            onActiveTranslationChanged: {
                if (active)
                    bar.previewSwayDrag(activeTranslation.x, activeTranslation.y);
            }
        }
'''.replace("ORIENTATION", orientation)
                        text = text.replace(anchor, anchor + handler, 1)
                if path.name == "shell.qml":
                    # Changing WlrLayershell margins during the pressed-pointer
                    # gesture interrupts Qt's DragHandler in Sway. Keep the
                    # bar anchored until release, then apply the 5px drop
                    # animation only while settling the finished move.
                    old_gap = "property real dragFloatGap: dragVisualActive ? 5 : 0"
                    new_gap = ("property real dragFloatGap: "
                        "root.barDropPending && root.barDragMonitor === monitorName ? 5 : 0")
                    if text.count(old_gap) != 1:
                        raise ValueError("Sway drag margin source changed")
                    text = text.replace(old_gap, new_gap)
                if path.name == "shell.qml":
                    # Direct signals preserve drag event ordering and avoid
                    # subprocess races between begin/preview/finish.
                    needle = '    IpcHandler {\n        target: "control"'
                    if text.count(needle) != 1:
                        raise ValueError("Quickshell control section changed")
                    text = text.replace(needle, '''    Connections {
        target: SwayDragBridge
        function onBeginBarDrag(monitor) { root.beginBarDrag(monitor); }
        function onPreviewBarDrag(monitor, candidate) {
            root.previewBarDrag(monitor, candidate);
        }
        function onFinishBarDrag(monitor, candidate) {
            root.finishBarDrag(monitor, candidate);
        }
    }

''' + needle)
                if path.name == "shell.qml":
                    text = text.replace(
                        'function ping(): string { return "ok"; }',
                        'function ping(): string { return "ok"; }\n'
                        '        function toggleDefaultApps(): void {\n'
                        '            SwayBridge.toggleUtility("awtarchy-default-apps", '
                        '["foot", "--app-id", "awtarchy-default-apps", '
                        '"--title", "awtarchy-default-apps", "python3", '
                        '(Quickshell.env("XDG_CONFIG_HOME") || '
                        '(Quickshell.env("HOME") + "/.config")) '
                        '+ "/awtarchy/scripts/default_applications.py", "tui"]);\n'
                        '        }')
                if path.name == "Theme.qml":
                    old_theme = '/quickshell/awtarchy/theme.json'
                    if text.count(old_theme) != 1:
                        raise ValueError("Quickshell theme path changed; refusing port")
                    text = text.replace(old_theme, '/quickshell/awtarchy-sway/theme.json')
                if path.name == "ThemePicker.qml":
                    if '/sway/awtarchy/scripts/theme-apply.sh' not in text:
                        raise ValueError("ThemePicker still uses Hyprland apply backend")
                    state_name = '/awtarchy/active-theme'
                    if text.count(state_name) != 1:
                        raise ValueError("ThemePicker active state location changed")
                    text = text.replace(state_name, '/awtarchy/active-theme-sway')
                    # Preserve the local Escape route for Sway/Umbriel.
                    # Target the named native window surface, not a generic
                    # rectangle shape shared by other controls and popups.
                    # The needle includes the search handler's first body
                    # line so the wallpaper grid's identical opener does not
                    # match here.
                    needle = (
                        '                            Keys.onPressed: event => {\n'
                        '                                if (event.key === Qt.Key_Down '
                        '&& event.modifiers === Qt.NoModifier) {\n'
                    )
                    if text.count(needle) != 1:
                        raise ValueError("Theme search keyboard handler changed")
                    text = text.replace(
                        needle,
                        '                            Keys.onEscapePressed: root.close()\n\n'
                        + needle, 1)
                    panel = '        Rectangle {\n            id: pickerSurface\n'
                    if text.count(panel) != 1:
                        raise ValueError("Theme window surface changed")
                    text = text.replace(
                        panel, panel + '            Keys.onEscapePressed: root.close()\n', 1)
                if path.name == "KeyboardLockState.qml":
                    # Umbriel inherits this adapter and rewrites only its private
                    # script path. The stock Hyprland singleton stays unchanged.
                    text = """pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Io

Singleton {
    id: root
    property bool capsLockOn: false
    property bool watchEnabled: true

    // One persistent, unprivileged LED watcher per shell, not per bar.
    // No key interception, compositor IPC, or per-sample subprocesses.
    Process {
        id: keyboardWatcher
        running: root.watchEnabled
        command: ["python3", (Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")) + "/sway/awtarchy/scripts/keyboard-state.py", "--watch"]
        stdout: SplitParser {
            onRead: line => {
                const state = line.trim();
                if (state === "1" || state === "0")
                    root.capsLockOn = state === "1";
            }
        }
        onExited: {
            root.capsLockOn = false;
            root.watchEnabled = false;
            retry.restart();
        }
    }

    Timer {
        id: retry
        interval: 2000
        repeat: false
        onTriggered: root.watchEnabled = true
    }
}
"""
                if path.name == "NumlockSessionTweak.qml":
                    # Sway does not have a verified equivalent to Hyprland's
                    # numlock_by_default mutation. Do not run synthetic commands
                    # or imply that a saved preference was actually applied.
                    text = """pragma Singleton
import QtQuick
import Quickshell as Qs
Qs.Singleton {
    readonly property bool enabled: false
    function enforce() { return false; }
}
"""
                    (destination / path.name).write_text(text, encoding="utf-8")
                    continue
                if path.name == "FlyoutSettings.qml":
                    # This shared panel has a *second* independent capture
                    # writer for Network and Bluetooth. Remove it in Sway.
                    raw = 'readonly property bool effectiveShowCaptureControl: showCaptureControl\n        || managedConnectivityCapture'
                    if raw not in text:
                        raise ValueError("FlyoutSettings capture controls changed")
                    text = text.replace(
                        raw,
                        'readonly property bool effectiveShowCaptureControl: false')
                    start = text.index('    function toggleCaptureControl() {')
                    end = text.index('\n    }', start) + len('\n    }')
                    text = text[:start] + (
                        '    function toggleCaptureControl() {\n'
                        '        managedMessage = "Sway does not support per-window capture exclusion.";\n'
                        '    }') + text[end:]
                if path.name == "CaptureEyeButton.qml":
                    # Neither Sway nor Umbriel verifies capture exclusion for
                    # layer-shell flyouts. Keep the eye inert and visibly
                    # disabled, but explain the limitation on hover rather
                    # than presenting a button that silently does nothing.
                    required = (
                        'import QtQuick\n',
                        'opacity: root.locked ? 0.5 : 1',
                        'enabled: !root.locked',
                        'hoverEnabled: enabled',
                        'cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor',
                        'onClicked: root.clicked()',
                    )
                    if any(text.count(value) != 1 for value in required):
                        raise ValueError("CaptureEyeButton changed")
                    text = text.replace('import QtQuick\n',
                                        'import QtQuick\nimport QtQuick.Controls\n', 1)
                    text = text.replace('opacity: root.locked ? 0.5 : 1',
                                        'opacity: 0.4', 1)
                    text = text.replace('enabled: !root.locked', 'enabled: true', 1)
                    text = text.replace('hoverEnabled: enabled', 'hoverEnabled: true', 1)
                    text = text.replace('cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor',
                                        'cursorShape: Qt.ArrowCursor', 1)
                    text = text.replace('onClicked: root.clicked()', 'onClicked: {}', 1)
                    anchor = '    signal clicked()\n'
                    if text.count(anchor) != 1:
                        raise ValueError("CaptureEyeButton signal changed")
                    text = text.replace(anchor, anchor +
                        '    ToolTip.visible: captureMouse.containsMouse\n'
                        '    ToolTip.delay: 350\n'
                        '    ToolTip.text: "Capture exclusion is unavailable for Quickshell flyouts in this compositor."\n', 1)
                if path.name == "QuickSettings.qml":
                    # The status adapter is asynchronous and may momentarily
                    # provide a missing/stale bar.enabled value during startup.
                    # It must not override Quickshell's authoritative in-process
                    # per-output BarState and center a previously edge-anchored
                    # popup. This is shared by Sway and Umbriel renderers.
                    before = (
                        '                    const nextPlacement = '
                        'String((root.statusData.bar || ({})).position || "");\\n'
                        '                    if (!Boolean((root.statusData.bar || ({})).enabled))\\n'
                        '                        root.placement = "center";\\n'
                        '                    else if (["top", "bottom", "left", "right"].indexOf(nextPlacement) >= 0)\\n'
                        '                        root.placement = nextPlacement;'
                    ).replace('\\n', '\n')
                    after = (
                        '                    if (root.activeScreen)\\n'
                        '                        root.placement = root.placementForScreen(root.activeScreen);'
                    ).replace('\\n', '\n')
                    if text.count(before) != 1:
                        raise ValueError("Quick Settings placement status source changed")
                    text = text.replace(before, after, 1)

                    old_revision = (
                        '        function onRevisionChanged() {\\n'
                        '            if (root.prewarmEnabled && !quickSettingsWindow.visible && !root.openPreparing)\\n'
                        '                quickSettingsPrewarmRefresh.restart();\\n'
                        '        }'
                    ).replace('\\n', '\n')
                    new_revision = (
                        '        function onRevisionChanged() {\\n'
                        '            if (quickSettingsWindow.visible && root.activeScreen)\\n'
                        '                root.placement = root.placementForScreen(root.activeScreen);\\n'
                        '            else if (root.prewarmEnabled && !root.openPreparing)\\n'
                        '                quickSettingsPrewarmRefresh.restart();\\n'
                        '        }'
                    ).replace('\\n', '\n')
                    if text.count(old_revision) != 1:
                        raise ValueError("Quick Settings bar state revision source changed")
                    text = text.replace(old_revision, new_revision, 1)

                    # A child process exiting nonzero is a failure even if
                    # stderr was silent. Never tell the user "Updated" after a
                    # failed wallpaper, brightness, bar or input-mode action.
                    old_result = (
                        '        onExited: {\\n'
                        '            const finishedKind = root.runningActionKind;\\n'
                        '            root.runningActionKind = "";\\n'
                        '            if (root.actionError.length > 0)\\n'
                        '                root.actionMessage = root.actionError;\\n'
                        '            else\\n'
                        '                root.actionMessage = "Updated";'
                    ).replace('\\n', '\n')
                    new_result = (
                        '        onExited: (exitCode, exitStatus) => {\\n'
                        '            const finishedKind = root.runningActionKind;\\n'
                        '            root.runningActionKind = "";\\n'
                        '            if (root.actionError.length > 0)\\n'
                        '                root.actionMessage = root.actionError;\\n'
                        '            else if (exitCode !== 0)\\n'
                        '                root.actionMessage = "Action failed (" + exitCode + ")";\\n'
                        '            else\\n'
                        '                root.actionMessage = "Updated";'
                    ).replace('\\n', '\n')
                    if text.count(old_result) != 1:
                        raise ValueError("Quick Settings action-result handler changed")
                    text = text.replace(old_result, new_result, 1)

                    # Preserve the user's saved state on a failed write.
                    # An optimistic UI refresh previously claimed that Save/
                    # Copy had succeeded even if the backend exited nonzero.
                    # The shared source now acknowledges actual write results
                    # for all flyouts. Keep that logic, including queued saves.
                    if 'root.finishDisplaySave(success);' not in text:
                        raise ValueError("Quick Settings write acknowledgment missing")

                    # Every compositor now uses the stock selected-output
                    # and explicit hardware-refresh contract.
                    if '(brightnessTarget.length > 0 ? brightnessTarget : monitorName)' not in text:
                        raise ValueError("Quick Settings selected brightness output missing")
                    if 'refreshBrightness ? "refresh-brightness" : "cached-brightness"' not in text:
                        raise ValueError("Quick Settings brightness refresh intent missing")
                    text = text.replace(
                        '/hypr/scripts/default_applications.sh',
                        '/sway/awtarchy/scripts/default-apps.sh')
                    # Preserve supported bar + audio and native input-mode
                    # controls. Night-light/vibrance remain unsupported.
                    text = text.replace(
                        'visible: root.quickSettingsSectionVisible("display-effects")',
                        'visible: false')
                    # Both Sway and Umbriel now implement the native mode
                    # transition in Quick Settings; do not hide this control.
                    text = text.replace(
                        'visible: root.quickSettingsSectionVisible("numlock")',
                        'visible: false')
                    text = text.replace(
                        'text: "SwayBridge Submap"',
                        'text: "Sway input modes (keyboard shortcuts)"')
                if path.name == "Launcher.qml":
                    # The Sway layer-shell facade provides the common
                    # Alt+right resize handler. Keeping the Hyprland-specific
                    # handler would compete for the same pointer grab and
                    # resize the surface during the gesture.
                    old_resize = """            DragHandler {
                target: null
                acceptedButtons: Qt.RightButton
                acceptedModifiers: Qt.AltModifier
                onActiveChanged: {
                    if (active) {
                        positionTimer.stop();
                        root.resizeStartWidth = root.liveWidth;
                        root.resizeStartHeight = root.liveHeight;
                    } else {
                        boundsGuardTimer.restart();
                    }
                }
                onActiveTranslationChanged: {
                    if (!active)
                        return;
                    root.setWindowSize(
                        root.resizeStartWidth + activeTranslation.x,
                        root.resizeStartHeight + activeTranslation.y
                    );
                }
            }

"""
                    if text.count(old_resize) != 1:
                        raise ValueError("Original launcher resize handler changed")
                    text = text.replace(old_resize, "", 1)
                if path.name == "PowerMenu.qml":
                    # PowerMenu is a full-screen modal layer-shell window.
                    # OnDemand focus leaves keyCatcher without keyboard input
                    # until clicked on Sway. Exclusive is scoped to visibility
                    # and Escape remains a direct menu handler.
                    power = '    PanelWindow {\\n        id: powerWindow\\n'
                    power = power.replace('\\n', '\n')
                    if text.count(power) != 1:
                        raise ValueError("PowerMenu panel changed")
                    power_focus = (
                        '    PanelWindow {\\n'
                        '        id: powerWindow\\n'
                        '        WlrLayershell.layer: WlrLayer.Overlay\\n'
                        '        WlrLayershell.keyboardFocus: WlrKeyboardFocus.Exclusive\\n'
                        '        onVisibleChanged: {\\n'
                        '            if (visible)\\n'
                        '                Qt.callLater(() => {\\n'
                        '                    powerWindow.requestActivate();\\n'
                        '                    keyCatcher.forceActiveFocus();\\n'
                        '                });\\n'
                        '        }\\n'
                    ).replace('\\n', '\n')
                    text = text.replace(power, power_focus, 1)
                    secondary = (
                        '    PanelWindow {\\n'
                        '            id: secondaryShadeWindow\\n'
                    ).replace('\\n', '\n')
                    secondary_overlay = (
                        '    PanelWindow {\\n'
                        '            id: secondaryShadeWindow\\n'
                        '            WlrLayershell.layer: WlrLayer.Overlay\\n'
                    ).replace('\\n', '\n')
                    # Secondary shades must also cover fullscreen clients
                    # so a game on any output cannot bleed through the menu.
                    if text.count(secondary) != 1:
                        raise ValueError("Sway secondary power shade changed")
                    text = text.replace(secondary, secondary_overlay, 1)
                    text = text.replace(
                        "/hypr/scripts/awtarchy_lock.sh",
                        "/sway/awtarchy/scripts/lock.sh")
                    # Preserve the original secure-lock verification:
                    # Sway has no swaylock fallback and must wait for the
                    # Quickshell WlSessionLock confirmation before success.
                    text = text.replace(
                        "/hypr/scripts/quickshell_lockscreen_capture.sh",
                        "/sway/awtarchy/scripts/lock-capture.sh")
                if '"hyprctl"' in text or "hl.dispatch(" in text:
                    raise ValueError("Unported Hyprland QML dispatch: " + path.name)
            (destination / path.name).write_text(text, encoding="utf-8")
        for name in BRIDGE_FILES:
            shutil.copyfile(trial / name, destination / name)
    except Exception:
        shutil.rmtree(destination)
        raise

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--dest", type=Path, required=True)
    p.add_argument("--bridge-dir", type=Path, required=True)
    opts = p.parse_args()
    try:
        render(opts.source, opts.dest, opts.bridge_dir)
    except (ValueError, OSError, UnicodeError) as exc:
        print(f"Sway render failed: {exc}", file=sys.stderr)
        sys.exit(1)
