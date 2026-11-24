#!/usr/bin/env python3
"""Umbriel XDG flyout rendering: live capture eyes and pre-reveal placement.

Sway keeps its layer-shell flyouts; Umbriel uses compositor-protected XDG
windows because block_capture is currently a window rule, not a layer rule.
"""
from __future__ import annotations

import re


def source_property(original: str, name: str) -> str:
    marker = "    readonly property int " + name + ":"
    start = original.index(marker)
    next_decl = re.search(
        r"(?m)^    (?:readonly property|property|function|on[A-Z]) ",
        original[start + len(marker):],
    )
    if next_decl is None:
        raise ValueError("Missing source property boundary: " + name)
    return original[start:start + len(marker) + next_decl.start()].rstrip()


def restore_capture_ui(text: str, original: str, surface: str) -> str:
    """Restore real persisted capture choices, not Sway's inert placeholders."""
    # Copy ONLY captureAllowed. Other declarations may sit between it and
    # settingsDirty (e.g. Clipboard's activeMonitorName and Notifications'
    # popup preferences), and Sway already retained those declarations.
    marker = "    readonly property bool captureAllowed:"
    start = original.index(marker)
    boundary = re.search(
        r"(?m)^    (?:readonly property|property|function|signal|on[A-Z]) ",
        original[start + len(marker):],
    )
    if boundary is None:
        raise ValueError("Capture property boundary missing: " + surface)
    end = start + len(marker) + boundary.start()
    restored_capture = original[start:end]
    if restored_capture.count("BarState.captureAllowedFor(") != 1:
        raise ValueError("Capture property is not isolated: " + surface)
    old = "    readonly property bool captureAllowed: true\n"
    if text.count(old) != 1:
        raise ValueError("Capture property drift: " + surface)
    text = text.replace(old, restored_capture, 1)

    capture_line = "        || savedView.captureAllowed !== captureAllowed\n"
    start = original.index("    readonly property bool settingsDirty:")
    end = original.index(capture_line, start) + len(capture_line)
    restored = original[start:end]
    disabled = restored.replace(capture_line, "")
    if text.count(disabled) != 1:
        raise ValueError("Capture Save state drift: " + surface)
    text = text.replace(disabled, restored, 1)

    pattern = r"(?ms)^    function toggleCaptureAllowed\(\) \{.*?^    \}"
    source_fn = re.search(pattern, original)
    stub = re.search(pattern, text)
    if source_fn is None or stub is None:
        raise ValueError("Capture toggle missing: " + surface)
    if "capture exclusion is unavailable" not in stub.group():
        raise ValueError("Unrecognized capture toggle: " + surface)
    text = text[:stub.start()] + source_fn.group() + text[stub.end():]

    # The common backend preserves capture permission on visual saves.
    # Restore only the intentional immediate capture toggle, not a
    # stale capture value bundled into geometry persistence.
    save = re.search(r"(?ms)^    function saveDisplaySettings\(\) \{.*?^    \}", text)
    if save is None or '"keep"' not in save.group():
        raise ValueError("Capture-safe visual save drift: " + surface)

    # Title changes update the compositor rule immediately. Do not remap an
    # XDG window for a capture preference or reset.
    for original_flag in (
        "privacyRemapPending = true;",
        "privacyRemapPending = wasCaptureAllowed;",
        "privacyRemapPending = privacyRemapPending || wasCaptureAllowed;",
    ):
        text = text.replace(original_flag, "privacyRemapPending = false;")
    return text


def render_floating(text: str, original: str, filename: str, sway) -> str:
    """Replace Sway's non-capturable PanelWindow with a movable XDG toplevel."""
    window, role, placement = sway.SWAY_LAYER_FLYOUTS[filename]
    opening = (
        f"    UmbrielFlyoutWindow {{\n        id: {window}\n"
        f'        surfaceRole: "{role}"\n'
        f"        placement: root.{placement}\n"
    )
    if filename == "Notifications.qml":
        opening += "        edgeAnchor: root.anchorAlongEdge\n"
    method = "setWindowSize" if filename == "Launcher.qml" else "applyWindowSize"
    opening += (
        "        onResizeCommitted: (width, height) => "
        f"root.{method}(width, height)\n"
    )
    if text.count(opening) != 1:
        raise ValueError("Umbriel flyout facade drift: " + filename)

    replacement = (
        f"    FloatingWindow {{\n        id: {window}\n"
        f'        property string surfaceRole: "{role}"\n'
        f"        property string placement: root.{placement}\n"
        "        property real edgeAnchor: "
        + ("root.anchorAlongEdge" if filename == "Notifications.qml" else "-1")
        + "\n"
        "        property bool capturePositionReady: false\n"
        "        property bool capturePositionQueued: false\n"
        "        property bool captureMappedOnce: false\n"
        "        property bool captureRestoringGeometry: true\n"
        "        readonly property int captureTargetWidth: Math.round(implicitWidth)\n"
        "        readonly property int captureTargetHeight: Math.round(implicitHeight)\n"
        "\n"
        "        function settleCapturedGeometry() {\n"
        "            if (!visible || !captureRestoringGeometry) return;\n"
        + ('            if (root.settingsOpen) return;\n'
           if filename == "QuickSettings.qml" else "")
        + "            if (Math.abs(width - captureTargetWidth) > 1\n"
        "                || Math.abs(height - captureTargetHeight) > 1) return;\n"
        "            Qt.callLater(() => {\n"
        "                if (visible && captureRestoringGeometry\n"
        "                    && Math.abs(width - captureTargetWidth) <= 1\n"
        "                    && Math.abs(height - captureTargetHeight) <= 1)\n"
        "                    captureRestoringGeometry = false;\n"
        "            });\n"
        "        }\n"
        "\n"
        "        function reanchorOnChange() {\n"
        "            if (!visible || !captureMappedOnce) return;\n"
        "            // Never hide an already mapped flyout during resize.\n"
        "            capturePlacementDelay.restart();\n"
        "        }\n"
        "\n"
        "        function placeBeforeReveal() {\n"
        "            if (!visible) return;\n"
        "            captureRevealDelay.stop();\n"
        "            if (!captureMappedOnce) capturePositionReady = false;\n"
        "            if (capturePlacementProcess.running) {\n"
        "                capturePositionQueued = true;\n"
        "                return;\n"
        "            }\n"
        "            const vertical = placement === \"left\" || placement === \"right\"\n"
        "                || placement === \"left-center\" || placement === \"right-center\";\n"
        "            const extent = screen ? (vertical ? screen.height : screen.width) : 0;\n"
        "            capturePlacementProcess.exec([\n"
        "                \"python3\", root.configHome + \"/umbriel/awtarchy/scripts/vpn-position.py\",\n"
        "                root.activeMonitorName, placement, surfaceRole,\n"
        "                String(Math.round(edgeAnchor)), String(Math.round(extent))\n"
        "            ]);\n"
        "        }\n"
        "        onPlacementChanged: reanchorOnChange()\n"
        "        onEdgeAnchorChanged: reanchorOnChange()\n"
        "        onImplicitWidthChanged: {\n"
        "            captureRestoringGeometry = true;\n"
        "            reanchorOnChange();\n"
        "        }\n"
        "        onImplicitHeightChanged: {\n"
        "            captureRestoringGeometry = true;\n"
        "            reanchorOnChange();\n"
        "        }\n"
        "        Timer {\n"
        "            id: capturePlacementDelay\n"
        "            interval: 10\n"
        "            repeat: false\n"
        f"            onTriggered: {window}.placeBeforeReveal()\n"
        "        }\n"
        "        // Umbriel's windows_move lasts 165 ms. Do not reveal the\n"
        "        // relocated window before its compositor movement has ended.\n"
        "        Timer {\n"
        "            id: captureRevealDelay\n"
        "            interval: 190\n"
        "            repeat: false\n"
        f"            onTriggered: {{ if ({window}.visible && !{window}.capturePositionQueued) {{\n"
        f"                {window}.capturePositionReady = true;\n"
        f"                {window}.captureMappedOnce = true; }} }}\n"
        "        }\n"
        "        Process {\n"
        "            id: capturePlacementProcess\n"
        "            onExited: (exitCode, exitStatus) => {\n"
        f"                if ({window}.capturePositionQueued) {{\n"
        f"                    {window}.capturePositionQueued = false;\n"
        f"                    if ({window}.visible) capturePlacementDelay.restart();\n"
        "                    return;\n"
        "                }\n"
        f"                if (!{window}.visible) return;\n"
        "                if (exitCode === 0) {\n"
        "                    if (!captureMappedOnce) captureRevealDelay.restart();\n"
        "                } else {\n"
        f'                    console.warn("Umbriel could not position {role} flyout");\n'
        "                    // A failed live re-anchor must not dismiss a flyout\n"
        "                    // already placed by the native opening rule.\n"
        "                    // An unrevealed surface still fails closed.\n"
        "                    if (!captureMappedOnce || !capturePositionReady)\n"
        f"                        {window}.visible = false;\n"
        "                }\n"
        "            }\n"
        "        }\n"
    )
    # The compositor may remember floating-window geometry when a QWindow
    # is hidden. Lock to the requested size ONLY until the size is restored.
    # Releasing the bounds afterward preserves normal native mouse resizing.
    # Quick Settings remains locked while its compact settings mode is open.
    if filename == "Launcher.qml":
        old_bounds = (
            "        minimumSize: Qt.size(\n"
            "            root.safeMinimumWidth(screen),\n"
            "            root.safeMinimumHeight(screen)\n"
            "        )\n"
            "        maximumSize: Qt.size(\n"
            "            root.safeMaximumWidth(screen),\n"
            "            root.safeMaximumHeight(screen)\n"
            "        )\n"
        )
        min_dims = "Qt.size(root.safeMinimumWidth(screen), root.safeMinimumHeight(screen))"
        max_dims = "Qt.size(root.safeMaximumWidth(screen), root.safeMaximumHeight(screen))"
    elif filename == "QuickSettings.qml":
        old_bounds = (
            "        minimumSize: Qt.size(root.minimumPanelWidth,\n"
            "            root.settingsOpen ? root.minimumSettingsPanelHeight : root.minimumPanelHeight)\n"
            "        maximumSize: Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)\n"
        )
        min_dims = "Qt.size(root.minimumPanelWidth, root.minimumPanelHeight)"
        max_dims = "Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)"
    else:
        old_bounds = (
            "        minimumSize: Qt.size(root.minimumPanelWidth, root.minimumPanelHeight)\n"
            "        maximumSize: Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)\n"
        )
        min_dims = "Qt.size(root.minimumPanelWidth, root.minimumPanelHeight)"
        max_dims = "Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)"
    if text.count(old_bounds) != 1:
        raise ValueError("Umbriel sizing bounds drift: " + filename)
    new_bounds = (
        "        minimumSize: captureRestoringGeometry\n"
        "            ? Qt.size(captureTargetWidth, captureTargetHeight)\n"
        f"            : {min_dims}\n"
        "        maximumSize: captureRestoringGeometry\n"
        "            ? Qt.size(captureTargetWidth, captureTargetHeight)\n"
        f"            : {max_dims}\n"
    )
    text = text.replace(old_bounds, new_bounds, 1)
    if filename == "QuickSettings.qml":
        # Enforce compact geometry without waiting on compositor movement.
        # When Settings closes, implicitHeight re-locks to the normal draft.
        # The QWindow is never concealed or delayed for this resize.
        marker = "        property bool captureRestoringGeometry: true\n"
        if replacement.count(marker) != 1:
            raise ValueError("Umbriel Quick Settings compact mode drift")
        replacement = replacement.replace(
            marker,
            marker + "        readonly property bool captureCompactMode: root.settingsOpen\n"
                     "        onCaptureCompactModeChanged: {\n"
                     "            captureRestoringGeometry = true;\n"
                     "            settleCapturedGeometry();\n"
                     "        }\n",
            1)
    # React to actual Wayland geometry so an asynchronous compositor resize
    # cannot release the restore lock early. Keep the original Launcher's
    # bounds-guard events intact, just add settling ahead of them.
    if filename == "Launcher.qml":
        for dimension in ("Width", "Height"):
            handler = "        on" + dimension + "Changed: {\n"
            if text.count(handler) != 1:
                raise ValueError("Umbriel launcher size handler drift")
            text = text.replace(
                handler,
                handler + "            settleCapturedGeometry();\n"
                          "            reanchorOnChange();\n", 1)
    else:
        marker = "        property bool captureRestoringGeometry: true\n"
        if replacement.count(marker) != 1:
            raise ValueError("Umbriel mapped size handler drift")
        replacement = replacement.replace(
            marker,
            marker + "        onWidthChanged: { settleCapturedGeometry(); reanchorOnChange(); }\n"
                     "        onHeightChanged: { settleCapturedGeometry(); reanchorOnChange(); }\n",
            1)

    text = text.replace(opening, replacement, 1)

    # A default-protected app ID is the fail-closed policy. Only titles that
    # explicitly say Public match the later opt-in exception.
    source_window = original.index(f"    FloatingWindow {{\n        id: {window}\n")
    match = re.search(r'(?m)^        title: "[^"]+"$', original[source_window:])
    if match is None or text.count(match.group()) != 1:
        raise ValueError("Umbriel flyout identity drift: " + filename)
    # All bar-triggered flyouts use native opening anchors selected by the
    # title before the first XDG buffer. Notifications follow the same fast
    # path; their along-edge coordinate remains available for repositioning
    # when the bell is moved while the window is already open.
    native_open = True
    title = (
        f'        title: "Awtarchy Flyout {role} " + placement + " " + '
        '(capturePositionReady ? (root.captureAllowed ? "Public" : "Protected")'
        ' : "Pending")'
    )
    text = text.replace(match.group(), title, 1)

    hook = "        onVisibleChanged: {\n"
    start = text.index(f"    FloatingWindow {{\n        id: {window}\n")
    index = text.index(hook, start)
    on_open = (
        "            if (visible) {\n"
        "                captureRestoringGeometry = true;\n"
        "                settleCapturedGeometry();\n"
        "                // Native window rule places this role at first map.\n"
        "                // Defer content fade by one event turn, not 190 ms.\n"
        "                Qt.callLater(() => {\n"
        "                    if (!visible || captureMappedOnce) return;\n"
        "                    captureMappedOnce = true;\n"
        "                    capturePositionReady = true;\n"
        "                });\n"
        "            }\n"
    )
    text = (
        text[:index] + hook + on_open
        + "            else {\n"
        + "                captureRestoringGeometry = true;\n"
        + "                captureMappedOnce = false;\n"
        + "                capturePositionReady = false;\n"
        + "                capturePlacementDelay.stop();\n"
        + "                captureRevealDelay.stop();\n"
        + "            }\n"
        + text[index + len(hook):]
    )

    # Preserve the 140 ms content fade. Native initial positioning removes
    # the click-path Python/IPC/move/reveal wait for bar-triggered flyouts.
    # Dynamic resize/re-anchor stays visible; only the first pending map is hidden.
    panel_opacity = ("root.launcherPositioned" if filename == "Launcher.qml"
                     else "root.panelPresented")
    old_opacity = f"            opacity: {panel_opacity} ? 1 : 0"
    new_opacity = (f"            opacity: {panel_opacity} "
                   f"&& {window}.capturePositionReady ? 1 : 0")
    if text.count(old_opacity) != 1:
        raise ValueError("Umbriel flyout fade binding changed: " + filename)
    text = text.replace(old_opacity, new_opacity, 1)

    if filename == "Launcher.qml":
        for name in ("liveWidth", "liveHeight"):
            disabled = (
                f"    readonly property int {name}: Math.round(launcherWindow.implicit"
                + ("Width" if name == "liveWidth" else "Height") + ")"
            )
            if text.count(disabled) != 1:
                raise ValueError("Umbriel launcher geometry drift: " + name)
            restored = source_property(original, name)
            restored = restored.replace(
                "Math.round(launcherWindow." + ("width" if name == "liveWidth" else "height") + ")",
                "(launcherWindow.captureRestoringGeometry ? Math.round(launcherWindow.implicit"
                + ("Width" if name == "liveWidth" else "Height")
                + ") : Math.round(launcherWindow."
                + ("width" if name == "liveWidth" else "height") + "))")
            text = text.replace(disabled, restored, 1)
    else:
        for name in ("livePanelWidth", "livePanelHeight"):
            disabled = (
                f"    readonly property int {name}: configuredPanel"
                + ("Width" if name == "livePanelWidth" else "Height")
            )
            if text.count(disabled) != 1:
                raise ValueError("Umbriel flyout geometry drift: " + name)
            restored = source_property(original, name)
            prefix = "    readonly property int " + name + ": "
            if restored.count(prefix) != 1:
                raise ValueError("Umbriel draft geometry source drift: " + name)
            restored = restored.replace(
                prefix, prefix + f"{window}.captureRestoringGeometry ? "
                + ("configuredPanelWidth" if name == "livePanelWidth"
                   else "configuredPanelHeight") + " : ", 1)
            text = text.replace(disabled, restored, 1)
    # These programmatic size edits are drafts, not compositor-authoritative
    # saved geometry. Request a one-shot bounds clamp even when the desired
    # dimension is unchanged (for example, Reset after native mouse resizing).
    if filename == "Launcher.qml":
        setter = "        settingWindowSize = true;\n"
        target = (setter + "        launcherWindow.captureRestoringGeometry = true;\n"
                  + "        Qt.callLater(() => launcherWindow.settleCapturedGeometry());\n")
    else:
        setter = "        panelHeightOverride = clampHeight(height);\n"
        target = (setter + f"        {window}.captureRestoringGeometry = true;\n"
                  + f"        Qt.callLater(() => {window}.settleCapturedGeometry());\n")
    if text.count(setter) != 1:
        raise ValueError("Umbriel draft resize entrypoint drift: " + filename)
    text = text.replace(setter, target, 1)
    return text
