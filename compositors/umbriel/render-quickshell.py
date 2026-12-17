#!/usr/bin/env python3
"""Render the actual Awtarchy Quickshell UI for an isolated Umbriel session.

Reuse the maintained Sway layer-shell conversion, then substitute only the
Umbriel compositor bridge. Hyprland and Sway source/config files are read-only.
Compositor-specific operations require separate runtime validation.
"""
import argparse
import importlib.util
from pathlib import Path
import shutil
import sys
import tempfile

RENAME = {
    "SwayBridge.qml": "UmbrielBridge.qml",
    "SwayFocusGrab.qml": "UmbrielFocusGrab.qml",
    "SwayDragBridge.qml": "UmbrielDragBridge.qml",
    "SwayFlyoutWindow.qml": "UmbrielFlyoutWindow.qml",
}


def render(repo: Path, destination: Path):
    root = repo.resolve()
    bridge_dir = root / "compositors/umbriel"
    sway_renderer = root / "compositors/sway/render-quickshell.py"
    if destination.exists() or destination.is_symlink():
        raise ValueError("Refusing to replace existing Umbriel shell")
    spec = importlib.util.spec_from_file_location("awtarchy_sway_renderer", sway_renderer)
    sway = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sway)
    capture_spec = importlib.util.spec_from_file_location(
        "awtarchy_umbriel_capture_renderer", bridge_dir / "capture-flyouts.py")
    capture = importlib.util.module_from_spec(capture_spec)
    capture_spec.loader.exec_module(capture)
    with tempfile.TemporaryDirectory(prefix="awtarchy-umbriel-qs-") as temp:
        stage = Path(temp) / "awtarchy-sway"
        sway.render(root / "config/quickshell/awtarchy", stage, root / "compositors/sway")
        result = Path(temp) / "awtarchy-umbriel"
        result.mkdir()
        for source in sorted(stage.iterdir()):
            if not source.is_file() or source.is_symlink():
                raise ValueError("Unexpected generated Sway shell asset")
            target = RENAME.get(source.name, source.name)
            if source.name == "SwayBridge.qml":
                text = (bridge_dir / "UmbrielBridge.qml").read_text(encoding="utf-8")
            elif source.name == "ScreenSharePicker.qml":
                text = (bridge_dir / "ScreenSharePicker.qml").read_text(encoding="utf-8")
            elif source.name == "CursorThemeSettings.qml":
                # Start with stock QML, not the Sway-specific cursor adapter.
                text = (root / "config/quickshell/awtarchy" / source.name).read_text(encoding="utf-8")
                replacements = (
                    ('/hypr/scripts/quickshell_cursor_theme.sh',
                     '/umbriel/awtarchy/scripts/cursor-theme.py', 1),
                    ('["bash", root.cursorScript,', '["python3", root.cursorScript,', 2),
                    ('property string cursorVariant: "classic"', 'property string cursorVariant: ""\n    property bool nativeCursor: false', 1),
                    ('if (writer.running || variant === cursorVariant',
                     'if (writer.running || statusRunner.running || root.nativeCursor', 1),
                    ('if (root.supportedVariants.indexOf(value) >= 0)\n                    root.cursorVariant = value;',
                     'const wasNative = root.nativeCursor;\n                root.nativeCursor = value === "native";\n                root.cursorVariant = root.supportedVariants.indexOf(value) >= 0 ? value : "";\n                if (root.nativeCursor) root.message = "Native configuration owns cursor theme";\n                else if (wasNative) root.message = "";', 1),
                    ('active: root.cursorColor ===', 'active: root.cursorVariant.length > 0 && root.cursorColor ===', 3),
                    ('active: !root.cursorSharp', 'active: root.cursorVariant.length > 0 && !root.cursorSharp', 1),
                    ('active: root.cursorSharp', 'active: root.cursorVariant.length > 0 && root.cursorSharp', 1),
                    ('active: !root.cursorRightHand', 'active: root.cursorVariant.length > 0 && !root.cursorRightHand', 1),
                    ('active: root.cursorRightHand', 'active: root.cursorVariant.length > 0 && root.cursorRightHand', 1),
                    ('available: !writer.running', 'available: !writer.running && !statusRunner.running && !root.nativeCursor', 7),
                    ('root.message = "Bibata cursor applied";',
                     'root.message = root.runnerError.length > 0 ? root.runnerError.split("\\n")[0] : "Bibata cursor applied";', 1),
                )
                for old, new, count in replacements:
                    if text.count(old) != count:
                        raise ValueError("Umbriel cursor UI source drift: " + old)
                    text = text.replace(old, new)
            elif source.name == "TitleBarsCard.qml":
                text = (bridge_dir / "TitleBarsCard.qml").read_text(encoding="utf-8")
            elif source.name == "NumlockSessionTweak.qml":
                # Sway hides its unsupported NumLock control. Umbriel has a
                # native, user-scoped runtime config override.
                text = (bridge_dir / "NumlockSessionTweak.qml").read_text(encoding="utf-8")
            elif source.name == "ScreenShareGuardCard.qml":
                # Sway's static unavailable card is incorrect: Umbriel provides
                # genuine block_capture window rules and has its own backend.
                text = (root / "config/quickshell/awtarchy"
                        / "ScreenShareGuardCard.qml").read_text(encoding="utf-8")
                before = "/hypr/scripts/screenshare_guard.sh"
                if text.count(before) != 1:
                    raise ValueError("Source Screen Share Guard path changed")
                text = text.replace(before,
                    "/umbriel/awtarchy/scripts/screenshare-guard.sh")
                description = ("Block sensitive windows from screenshots and screen sharing. "
                               "Unlocked changes last for this session; lock a row to remember it.")
                if text.count(description) != 1:
                    raise ValueError("Screen Share Guard explanatory text changed")
                text = text.replace(description,
                    "Protect sensitive application windows from screenshots and screen shares. "
                    "Umbriel XDG flyouts have individual capture-protection eyes. "
                    "Unlocked changes last for this session; lock a row to remember it.", 1)
            else:
                try:
                    text = source.read_text(encoding="utf-8")
                except UnicodeError:
                    shutil.copyfile(source, result / target)
                    continue
                if source.suffix == ".qml":
                    original = None
                    if source.name in sway.CAPTURE_SURFACES:
                        original = (root / "config/quickshell/awtarchy" /
                                    source.name).read_text(encoding="utf-8")
                    if source.name in ("CaptureEyeButton.qml", "FlyoutSettings.qml"):
                        text = (root / "config/quickshell/awtarchy" /
                                source.name).read_text(encoding="utf-8")
                        # Sway's disabled eye and settings controls must not
                        # leak into the capture-capable Umbriel renderer.
                        for old, new in sway.TRANSLATIONS.items():
                            text = text.replace(old, new)
                    if original is not None:
                        text = capture.restore_capture_ui(
                            text, original, sway.CAPTURE_SURFACES[source.name])
                    if source.name == "FlyoutSettings.qml":
                        # The inline eye for Network/Bluetooth delegates to
                        # the same owner as the header eye. No second writer
                        # with stale state can desynchronize the window title.
                        start = text.index(
                            "    readonly property bool effectiveCaptureAllowed:")
                        end = text.index(
                            "    readonly property bool effectiveShowCaptureControl:", start)
                        text = (text[:start]
                                + "    readonly property bool effectiveCaptureAllowed: captureAllowed\n"
                                + text[end:])
                        start = text.index("    function toggleCaptureControl() {")
                        end = text.index("    Process {\n        id: captureWriter", start)
                        text = (text[:start]
                                + "    function toggleCaptureControl() {\n"
                                + "        captureToggleRequested();\n"
                                + "    }\n\n"
                                + text[end:])
                    if source.name in ("NetworkMenu.qml", "BluetoothMenu.qml"):
                        # Both connectivity settings panels previously had
                        # their own writer and no parent capture signal.
                        state = ("                        captureAllowed: false\n"
                                 "                        showCaptureControl: false")
                        if text.count(state) != 1:
                            raise ValueError("Umbriel connectivity eye state drift")
                        text = text.replace(state,
                            "                        captureAllowed: root.captureAllowed\n"
                            "                        showCaptureControl: false", 1)
                        state = "                        onResetRequested: root.resetDisplaySettings()"
                        if text.count(state) != 1:
                            raise ValueError("Umbriel connectivity signal drift")
                        text = text.replace(state,
                            state + "\n"
                            "                        onCaptureToggleRequested: root.toggleCaptureAllowed()", 1)
                    if source.name == "QuickSettings.qml":
                        # Restore the stock NumLock row that the intermediate
                        # Sway renderer hides. Its Umbriel-specific singleton
                        # owns the native compositor override.
                        before_numlock = ('Layout.row: root.quickSettingsSectionRow("numlock")\n'
                                          '                            visible: false')
                        after_numlock = ('Layout.row: root.quickSettingsSectionRow("numlock")\n'
                                         '                            visible: root.quickSettingsSectionVisible("numlock")')
                        if text.count(before_numlock) != 1:
                            raise ValueError("Umbriel NumLock settings source changed")
                        text = text.replace(before_numlock, after_numlock, 1)
                        anchor = "                  FloatingWindowsCard {"
                        if text.count(anchor) != 1:
                            raise ValueError("Umbriel game cursor settings source changed")
                        text = text.replace(anchor, (
                            "                  GameCursorLockCard {\n"
                            "                      active: root.secondaryCardsActive\n"
                            "                      textScale: root.effectiveTextScale\n"
                            "                      iconScale: root.effectiveIconScale\n"
                            "                  }\n\n" + anchor), 1)
                    if source.name in ("DisplayScaleSettings.qml", "FloatingWindowsState.qml",
                                        "FloatingWindowsCard.qml"):
                        # Restore stock controls before applying Umbriel's
                        # native adapters; do not inherit Sway limitations.
                        text = (root / "config/quickshell/awtarchy" /
                                source.name).read_text(encoding="utf-8")
                        for old, new in sway.TRANSLATIONS.items():
                            text = text.replace(old, new)
                    if source.name == "DisplayScaleSettings.qml":
                        # Keep a single saved display state: wdisplays and Quick
                        # Settings use the same Umbriel display-settings helper.
                        old_script = "/hypr/scripts/quickshell_display_scale.sh"
                        old_command = '["bash", root.displayScaleScript,'
                        if text.count(old_script) != 1 or text.count(old_command) != 2:
                            raise ValueError("Umbriel display-scale UI source changed")
                        text = text.replace(
                            old_script, "/umbriel/awtarchy/scripts/display-settings.py", 1)
                        text = text.replace(
                            old_command, '["python3", root.displayScaleScript,')
                    if source.name == "Launcher.qml":
                        # Umbriel's native spawn records the selected output and
                        # workspace, including when the window maps after a
                        # workspace switch. Preserve cwd and argv exactly using
                        # shell quoting; never parse a .desktop command as text.
                        before = r"""        const workingDirectory = entry.workingDirectory || "";
        if (entry.runInTerminal) {
            Quickshell.execDetached({
                command: ["foot", ...entry.command],
                workingDirectory: workingDirectory
            });
        } else {
            Quickshell.execDetached({
                command: entry.command,
                workingDirectory: workingDirectory
            });
        }
"""
                        after = r"""        const workingDirectory = entry.workingDirectory || "";
        const args = entry.runInTerminal ? ["foot", ...entry.command] : [...entry.command];
        if (args.length === 0)
            return;
        // Each argument is one shell token; never interpolate unquoted data.
        const quote = value => "'" + String(value).replace(/'/g, "'\\''") + "'";
        let command = args.map(quote).join(" ");
        if (workingDirectory.length > 0)
            command = "cd -- " + quote(workingDirectory) + " && " + command;
        // Umbriel records a Wayland activation token and original workspace.
        Quickshell.execDetached({
            command: ["umbriel", "msg", "spawn", command]
        });
"""
                        if text.count(before) != 1:
                            raise ValueError("Umbriel launcher activation source changed")
                        text = text.replace(before, after, 1)
                    if source.name == "SwayFlyoutWindow.qml":
                        # Live-resize Umbriel layer-shell panels throughout the
                        # pointer drag. Leave the Sway profile untouched.
                        release = """                } else if (popup.resizeInProgress) {
                    popup.resizeInProgress = false;
                    // Tell the original flyout owner to update its dimension
                    // overrides; this preserves the normal Save/Restore path.
                    // Commit only on release to keep the Wayland pointer grab.
                    popup.resizeCommitted(popup.resizePreviewWidth,
                        popup.resizePreviewHeight);
                }
"""
                        live_release = """                } else if (popup.resizeInProgress) {
                    popup.resizeInProgress = false;
                }
"""
                        movement = """                    Math.round(popup.resizeStartHeight + activeTranslation.y
                        * (popup.dragFromBottom ? -1 : 1))));
"""
                        live_movement = movement + """                // Show the new dimensions during the drag and preserve
                // the existing Save/Restore flow for persistent preferences.
                popup.resizeCommitted(popup.resizePreviewWidth,
                    popup.resizePreviewHeight);
"""
                        overlay = """        Rectangle {
            visible: swayResizeDrag.active
"""
                        if (text.count(release) != 1 or text.count(movement) != 1
                                or text.count(overlay) != 1):
                            raise ValueError("Umbriel live flyout resize source changed")
                        text = text.replace(release, live_release, 1)
                        text = text.replace(movement, live_movement, 1)
                        start = text.index(overlay)
                        end = text.find("\n        }\n    }\n\n}\n", start)
                        if end < 0:
                            raise ValueError("Umbriel resize overlay boundary changed")
                        text = text[:start] + text[end + len("\n        }"):]
                    text = text.replace("SwayBridge", "UmbrielBridge")
                    text = text.replace("SwayFocusGrab", "UmbrielFocusGrab")
                    text = text.replace("SwayDragBridge", "UmbrielDragBridge")
                    text = text.replace("SwayFlyoutWindow", "UmbrielFlyoutWindow")
                    text = text.replace("/sway/awtarchy/scripts/", "/umbriel/awtarchy/scripts/")
                    text = text.replace("/quickshell/awtarchy-sway/", "/quickshell/awtarchy-umbriel/")
                    text = text.replace("awtarchy-sway", "awtarchy-umbriel")
                    text = text.replace("active-theme-sway", "active-theme-umbriel")
                    text = text.replace("Sway", "Umbriel")
                    if source.name in sway.SWAY_LAYER_FLYOUTS:
                        text = capture.render_floating(
                            text, original, source.name, sway)
                        # Umbriel's translated prepareScript invokes
                        # position.sh prepare, an explicit no-op. Launching Bash
                        # here blocks every click on an asynchronous process.
                        # Preserve the owner's normal cache/state commit but
                        # complete this no-op preparation in the QML turn.
                        before = "        prepareProcess.exec(preparation.args);"
                        callback = ("finishPreparedCenterOpen" if source.name
                                    == "Notifications.qml"
                                    else "finishPreparedOpen")
                        if text.count(before) != 1:
                            raise ValueError(
                                "Umbriel flyout preparation drift: " + source.name)
                        text = text.replace(
                            before, f"        {callback}(0, false);", 1)
                    if source.name == "shell.qml":
                        # Quickshell sets this app id on its XDG toplevels, not
                        # on layer-shell panels. Umbriel can block capture of
                        # the former; it cannot yet exclude the latter.
                        marker = "//@ pragma ShellId awtarchy-umbriel\n"
                        if text.count(marker) != 1:
                            raise ValueError("Umbriel shell identity changed")
                        text = text.replace(
                            marker, marker + "//@ pragma AppId awtarchy-umbriel-quickshell\n", 1)
                    if source.name == "NetworkMenu.qml":
                        # Preserve the existing (unsupported) layer-shell VPN
                        # section in a permanently unmapped state. Render
                        # sensitive content in a dedicated XDG toplevel, which
                        # matches Umbriel's preinstalled block_capture app-id.
                        old_guard = (
                            "        if (!vpnLayerCaptureSupported) {\n"
                            "            // Make the explanation visible even when the user clicked the VPN\n"
                            "            // shield while the flyout settings panel was expanded.\n"
                            "            settingsOpen = false;\n"
                            "            settingsPanel.resetCopySelection();\n"
                            '            actionMessage = "VPN panel blocked";\n'
                            '            vpnPrivacyError = "This compositor cannot exclude Quickshell VPN flyouts from screenshots or screen shares. The VPN panel remains closed.";\n'
                            "            return;\n"
                            "        }\n"
                        )
                        if text.count(old_guard) != 1:
                            raise ValueError("Umbriel VPN unsupported-layer gate drift")
                        text = text.replace(old_guard,
                            "        // The layer-shell VPN section remains permanently hidden.\n"
                            "        // A verified privacy preflight gates the XDG toplevel instead.\n", 1)
                        old_show = (
                            "    function showVpnAfterPrivacyLock() {\n"
                            "        networkWindow.visible = false;\n"
                            "        vpnPrivacyOpening = false;\n"
                            "        vpnOpen = true;\n"
                            "        Qt.callLater(() => {\n"
                            '            if (FlyoutManager.activeSurface !== "network" || !root.vpnOpen)\n'
                            "                return;\n"
                            "            networkWindow.visible = true;\n"
                            "            root.positionWindow();\n"
                            "        });\n"
                            "    }\n"
                        )
                        new_show = (
                            "    function showVpnAfterPrivacyLock() {\n"
                            "        // Only the compositor-protected FloatingWindow receives VPN data.\n"
                            "        networkWindow.visible = false;\n"
                            "        vpnPrivacyOpening = false;\n"
                            "        vpnOpen = true;\n"
                            "    }\n"
                        )
                        if text.count(old_show) != 1:
                            raise ValueError("Umbriel VPN visibility transition drift")
                        text = text.replace(old_show, new_show, 1)
                        old_close = ('            if (exceptSurface !== "network"\n'
                            '                && (networkWindow.visible || root.openPreparing))')
                        new_close = ('            if (exceptSurface !== "network"\n'
                            '                && (networkWindow.visible || protectedVpnWindow.visible\n'
                            '                    || root.openPreparing))')
                        if text.count(old_close) != 1:
                            raise ValueError("Umbriel VPN flyout close contract drift")
                        text = text.replace(old_close, new_close, 1)
                        old_toggle = "        if ((networkWindow.visible || openPreparing) && currentName === targetName)"
                        new_toggle = "        if ((networkWindow.visible || protectedVpnWindow.visible || openPreparing) && currentName === targetName)"
                        if text.count(old_toggle) != 1:
                            raise ValueError("Umbriel Network toggle contract drift")
                        text = text.replace(old_toggle, new_toggle, 1)
                        old_available = "        if (!available && (networkWindow.visible || openPreparing))"
                        new_available = "        if (!available && (networkWindow.visible || protectedVpnWindow.visible || openPreparing))"
                        if text.count(old_available) != 1:
                            raise ValueError("Umbriel Network availability contract drift")
                        text = text.replace(old_available, new_available, 1)
                        before_ipc = '    IpcHandler {\n        target: "network"\n'
                        if text.count(before_ipc) != 1:
                            raise ValueError("Umbriel Network IPC boundary drift")
                        private_vpn = """    // Do not expose private data in the layer-shell network menu.
    // This is an XDG toplevel with a dedicated, capture-protected app id.
    FloatingWindow {
        id: protectedVpnWindow
        visible: root.vpnOpen && !root.vpnPrivacyOpening
        // Native title-matched default_position places the window before
        // its first visible buffer. No post-map move or 190 ms delay.
        property bool vpnPositionReady: false
        title: "Awtarchy Flyout vpn " + root.placement + " "
            + (vpnPositionReady
                ? (root.vpnCaptureAllowed ? "Public" : "Protected") : "Pending")
        color: "transparent"
        surfaceFormat.opaque: false
        implicitWidth: root.configuredPanelWidth
        implicitHeight: root.configuredPanelHeight
        screen: root.activeScreen
        onVisibleChanged: {
            if (visible) vpnFadeDelay.restart();
            else {
                vpnFadeDelay.stop();
                vpnPositionReady = false;
            }
        }
        onClosed: root.closeVpnView()
        Timer {
            id: vpnFadeDelay
            interval: 0
            repeat: false
            onTriggered: {
                if (protectedVpnWindow.visible)
                    protectedVpnWindow.vpnPositionReady = true;
            }
        }

        Rectangle {
            anchors.fill: parent
            // Keep the content transparent for the initial event turn.
            // The native capture and positioning rules own the first frame.
            opacity: protectedVpnWindow.vpnPositionReady ? 1 : 0
            Behavior on opacity {
                enabled: FlyoutManager.animationsEnabled
                NumberAnimation {
                    duration: 140
                    easing.type: Easing.OutCubic
                }
            }
            color: Theme.popupBackground
            border.color: Theme.active
            border.width: 1

            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 10
                spacing: 6

                RowLayout {
                    Layout.fillWidth: true
                    Text {
                        Layout.fillWidth: true
                        text: root.vpnCaptureAllowed
                            ? "WireGuard VPN · visible in captures"
                            : "Protected WireGuard VPN"
                        color: Theme.foreground
                        font.family: Theme.fontFamily
                        font.pixelSize: root.scaledText(12)
                    }
                    CaptureEyeButton {
                        captureAllowed: root.vpnCaptureAllowed
                        textSize: root.scaledIcon(12)
                        onClicked: root.vpnCaptureAllowed = !root.vpnCaptureAllowed
                    }
                    SettingsButton {
                        label: "Close"
                        textSize: root.scaledText(10)
                        onClicked: root.closeVpnView()
                    }
                }

                Flickable {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    contentWidth: width
                    contentHeight: vpnPrivateContents.implicitHeight + 12
                    NetworkVpnSection {
                        id: vpnPrivateContents
                        x: 6
                        y: 6
                        width: Math.max(1, parent.width - 12)
                        height: Math.max(1, implicitHeight)
                        standalone: true
                        active: protectedVpnWindow.visible
                        textScale: root.effectiveTextScale
                        iconScale: root.effectiveIconScale
                    }
                }
            }
        }
    }

"""
                        text = text.replace(before_ipc, private_vpn + before_ipc, 1)
                        marker = "    property bool vpnOpen: false\n"
                        if text.count(marker) != 1:
                            raise ValueError("Umbriel VPN capture state drift")
                        text = text.replace(marker, marker
                            + "    property bool vpnCaptureAllowed: false\n", 1)
                        marker = "    function closeVpnView() {\n"
                        if text.count(marker) != 1:
                            raise ValueError("Umbriel VPN capture close drift")
                        text = text.replace(marker, marker
                            + "        vpnCaptureAllowed = false;\n", 1)
                    if source.name == "Bar.qml":
                        # Umbriel panel drag feedback starts on Alt+left PRESS,
                        # before the original Sway DragHandler crosses threshold.
                        # Animate content, not layer-shell margins: changing
                        # margins mid-grab can interrupt the Wayland gesture.
                        guard = "    function beginUmbrielDrag() {\n"
                        if text.count(guard) != 1:
                            raise ValueError("Umbriel bar drag function drift")
                        text = text.replace(guard, guard +
                            "        if (swayDragActive) return;\n", 1)
                        for orient, layout in (("Horizontal", "horizontalLayout"),
                                               ("Vertical", "verticalLayout")):
                            start = ("        DragHandler {\n"
                                     "            id: swayBarDrag" + orient + "\n")
                            if text.count(start) != 1:
                                raise ValueError("Umbriel bar pointer handler drift")
                            press = (
                                "        TapHandler {\n"
                                "            id: umbrielBarPress" + orient + "\n"
                                "            acceptedButtons: Qt.LeftButton\n"
                                "            acceptedModifiers: Qt.AltModifier\n"
                                "            gesturePolicy: TapHandler.DragThreshold\n"
                                "            onPressedChanged: {\n"
                                "                if (pressed) bar.beginUmbrielDrag();\n"
                                "                else if (!swayBarDrag" + orient + ".active)\n"
                                "                    bar.finishUmbrielDrag();\n"
                                "            }\n"
                                "        }\n\n"
                            )
                            text = text.replace(start, press + start, 1)
                            visual_anchor = "    Item {\n        id: " + layout + "\n"
                            if text.count(visual_anchor) != 1:
                                raise ValueError("Umbriel bar visual anchor drift")
                            visual = (
                                "        opacity: bar.swayDragActive ? 0.84 : 1\n"
                                "        scale: bar.swayDragActive ? 0.992 : 1\n"
                                "        Behavior on opacity { NumberAnimation { duration: 125; easing.type: Easing.OutCubic } }\n"
                                "        Behavior on scale { NumberAnimation { duration: 125; easing.type: Easing.OutCubic } }\n"
                            )
                            text = text.replace(visual_anchor, visual_anchor + visual, 1)
                        # The visual press feedback does not affect native
                        # Quickshell buttons or modifier-free clicks.
                        cursor = "    property bool wsDrawerOpen: false"
                        if text.count(cursor) != 1:
                            raise ValueError("Umbriel bar state anchor drift")
                    if source.name == "Bar.qml":
                        # Native mouse mode holds only its configured virtual modifier.
                        old = 'tooltip: "Mouse submap (native drag modifier required)"'
                        if text.count(old) != 2:
                            raise ValueError("Umbriel mouse-mode tooltip source changed")
                        text = text.replace(
                            old, 'tooltip: "Mouse submap (drag without holding a modifier)"')
                        text = text.replace(
                            "/umbriel/awtarchy/scripts/mode-control.sh",
                            "/umbriel/awtarchy/scripts/mode-control.py")
                        # The state manager stages .py with 0644, so the
                        # bar must invoke it through the Python interpreter.
                        old = '[bar.mouseSubmapScript, "toggle", "mouse"]'
                        new = '["python3", bar.mouseSubmapScript, "toggle", "mouse"]'
                        if text.count(old) != 4:
                            raise ValueError("Umbriel mouse-mode toggle count changed")
                        text = text.replace(old, new)
                        old = '[bar.mouseSubmapScript, "reset"]'
                        new = '["python3", bar.mouseSubmapScript, "reset"]'
                        if text.count(old) != 3:
                            raise ValueError("Umbriel mouse-mode reset count changed")
                        text = text.replace(old, new)
                        # Umbriel has one active workspace on EACH output; focused
                        # is true only on the keyboard-focused output. A hidden
                        # empty active workspace would make the bar appear stuck.
                        old_visible = ("return workspace.focused || workspace.active "
                                       "|| workspace.toplevels.values.length > 0;")
                        if text.count(old_visible) != 1:
                            raise ValueError("Umbriel workspace visibility predicate changed")
                        text = text.replace(
                            old_visible,
                            "return workspace.active || workspace.toplevels.values.length > 0;",
                            1)
                        # Local workspaces have stable string selectors. Label
                        # them distinctly instead of passing them to global
                        # numbered icon packs (which only know 1 through 10).
                        old_guard = "if (!workspace || workspace.id < 1 || workspace.id > 10)"
                        new_guard = "if (!workspace || (!workspace.local && (workspace.id < 1 || workspace.id > 10)))"
                        if text.count(old_guard) != 1:
                            raise ValueError("Umbriel workspace ID filter drift")
                        text = text.replace(old_guard, new_guard, 1)
                        for label in ("workspaceLabelFor", "workspaceVerticalLabelFor"):
                            old = "label: BarState." + label + "(modelData.id)"
                            if text.count(old) != 1:
                                raise ValueError("Umbriel workspace label drift")
                            text = text.replace(old,
                                'label: modelData.local ? "•" : BarState.' + label + "(modelData.id)", 1)
                        old = 'tooltip: "Workspace " + modelData.name'
                        if text.count(old) != 2:
                            raise ValueError("Umbriel workspace tooltip drift")
                        text = text.replace(old,
                            'tooltip: modelData.local ? "Local workspace " + modelData.name + " (" + modelData.monitor.name + ")" : "Workspace " + modelData.name')
                        old_selected = ("modelData.focused ? Theme.subtleActive "
                                        ': "transparent"')
                        selected_count = text.count(old_selected)
                        if selected_count < 2:
                            raise ValueError("Umbriel workspace selection highlights changed")
                        text = text.replace(
                            old_selected,
                            'modelData.active ? Theme.subtleActive : "transparent"')
                        old = "        UmbrielBridge.activateWorkspace(selector);"
                        new = "        UmbrielBridge.activateWorkspace(selector, monitorName);"
                        if text.count(old) != 1:
                            raise ValueError("Umbriel bar workspace target changed")
                        text = text.replace(old, new, 1)
                    if source.name == "FloatingWindowsState.qml":
                        source_helper = "/hypr/scripts/quickshell_floating_windows.sh"
                        if text.count(source_helper) != 1:
                            raise ValueError("Umbriel global floating source helper changed")
                        text = text.replace(source_helper,
                            "/umbriel/awtarchy/scripts/floating-windows.sh")
                        original_state = "/awtarchy-floating-windows-state"
                        if text.count(original_state) != 1:
                            raise ValueError("Umbriel global floating state path changed")
                        text = text.replace(original_state,
                            "/awtarchy-umbriel-floating-windows-state")
                    if source.name == "PowerMenu.qml":
                        # An Umbriel-specific logout must not depend on a
                        # logind session ID being exported into Quickshell.
                        # The Power Menu itself already asks for the action.
                        logout = r'command: "loginctl kill-session \"$XDG_SESSION_ID\""'
                        if text.count(logout) != 1:
                            raise ValueError("Umbriel power menu logout source changed")
                        text = text.replace(
                            logout,
                            'command: "umbriel msg session-quit skip-confirmation"', 1)
                    if "swaymsg " in text or "hyprctl " in text or "import Quickshell.I3" in text:
                        raise ValueError("Unported compositor-specific QML: " + source.name)
            (result / target).write_text(text, encoding="utf-8")
        for name in ("GameCursorLockCard.qml", "GameCursorLockState.qml"):
            shutil.copyfile(bridge_dir / name, result / name)
        if not (result / "UmbrielBridge.qml").is_file():
            raise ValueError("Umbriel bridge not generated")
        shutil.copytree(result, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    try:
        render(args.repo, args.dest)
    except (OSError, ValueError, UnicodeError) as exc:
        print("Umbriel Quickshell render: " + str(exc), file=sys.stderr)
        sys.exit(1)
