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
            elif source.name == "TitleBarsCard.qml":
                text = (bridge_dir / "TitleBarsCard.qml").read_text(encoding="utf-8")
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
                    "Quickshell flyouts are not protected in Umbriel. "
                    "Unlocked changes last for this session; lock a row to remember it.", 1)
            else:
                try:
                    text = source.read_text(encoding="utf-8")
                except UnicodeError:
                    shutil.copyfile(source, result / target)
                    continue
                if source.suffix == ".qml":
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
                        # The compositor's native drag modifier is Alt; the
                        # Super keyboard chords are bound explicitly.
                        text = text.replace(
                            "Toggle Umbriel mouse mode (Alt still required to drag/resize)",
                            "Toggle Umbriel mouse mode (Alt+drag/resize)")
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
                    if source.name == "ScreenshotSoundSettings.qml":
                        # Both the inherited Sway and Hyprland preference paths
                        # must read the same shared file during an Umbriel login.
                        text = text.replace(
                            "/hypr/scripts/screenshot_sound.sh",
                            "/umbriel/awtarchy/scripts/screenshot_sound.sh")
                    if "swaymsg " in text or "hyprctl " in text or "import Quickshell.I3" in text:
                        raise ValueError("Unported compositor-specific QML: " + source.name)
            (result / target).write_text(text, encoding="utf-8")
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
