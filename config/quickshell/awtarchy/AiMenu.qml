pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "FlyoutEdgeLayout.js" as FlyoutEdgeLayout

Singleton {
    id: root

    property string placement: "center"
    readonly property bool bottomEdgeLayout: FlyoutEdgeLayout.isBottom(placement)
    property bool settingsOpen: false
    property bool diagnosticsOpen: false
    property int panelWidthOverride: -1
    property int panelHeightOverride: -1
    property int textScaleOverride: -1
    property int iconScaleOverride: -1
    property int captureAllowedOverride: -1
    property bool privacyRemapPending: false
    property string settingsMessage: ""
    property string actionMessage: ""
    property var savedView: ({
        width: BarState.defaultAiWidth,
        height: BarState.defaultAiHeight,
        textScale: 100,
        iconScale: 100,
        captureAllowed: false
    })
    property var stateCommandQueue: []
    property string activeStateCommand: ""
    property int displaySettingsGeneration: 0
    property var pendingDisplaySave: null
    property var pendingDisplayCopy: null
    property var pendingCaptureSave: null
    property bool openPreparing: false
    property bool panelPresented: false
    property string preparedOpenKey: ""
    property string pendingPrewarmKey: ""
    property var flyoutScreen: null
    readonly property bool available: AiState.available
    readonly property int panelFadeDuration: 140

    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME")
        || (Quickshell.env("HOME") + "/.config")
    readonly property string sharedScripts: configHome + "/awtarchy/scripts"
    readonly property string terminalLauncher: sharedScripts + "/default_terminal.sh"
    readonly property string awtarchyCommand: (Quickshell.env("HOME") || "") + "/.local/bin/awtarchy"
    readonly property string stateScript: configHome + "/hypr/scripts/quickshell_application_state.sh"
    readonly property string runtimeRulesScript: configHome + "/hypr/scripts/quickshell_runtime_rules.sh"
    readonly property string positionScript: configHome + "/hypr/scripts/quickshell_flyout_position.sh"
    readonly property string prepareScript: configHome + "/hypr/scripts/quickshell_flyout_prepare.sh"
    readonly property var activeScreen: flyoutScreen || aiWindow.screen
    readonly property string activeMonitorName: activeScreen && activeScreen.name
        ? String(activeScreen.name) : ""
    readonly property int targetScreenWidth: activeScreen ? activeScreen.width : 1920
    readonly property int targetScreenHeight: activeScreen ? activeScreen.height : 1080
    readonly property int maximumPanelWidth: Math.max(1, targetScreenWidth - 20)
    readonly property int maximumPanelHeight: Math.max(1, targetScreenHeight - 20)
    readonly property int minimumPanelWidth: Math.min(440, maximumPanelWidth)
    readonly property int minimumPanelHeight: Math.min(380, maximumPanelHeight)
    readonly property int configuredPanelWidth: clampWidth(panelWidthOverride >= 0
        ? panelWidthOverride : BarState.aiViewFor(activeMonitorName).width)
    readonly property int configuredPanelHeight: clampHeight(panelHeightOverride >= 0
        ? panelHeightOverride : BarState.aiViewFor(activeMonitorName).height)
    readonly property int livePanelWidth: aiWindow.visible && aiWindow.width > 0
        ? clampWidth(Math.round(aiWindow.width)) : configuredPanelWidth
    readonly property int livePanelHeight: aiWindow.visible && aiWindow.height > 0
        ? clampHeight(Math.round(aiWindow.height)) : configuredPanelHeight
    readonly property int effectiveTextScale: textScaleOverride >= 0
        ? textScaleOverride : BarState.aiViewFor(activeMonitorName).textScale
    readonly property int effectiveIconScale: iconScaleOverride >= 0
        ? iconScaleOverride : BarState.aiViewFor(activeMonitorName).iconScale
    readonly property bool captureAllowed: captureAllowedOverride >= 0
        ? captureAllowedOverride === 1 : BarState.captureAllowedFor("ai")
    readonly property bool settingsDirty: savedView.width !== livePanelWidth
        || savedView.height !== livePanelHeight
        || savedView.textScale !== effectiveTextScale
        || savedView.iconScale !== effectiveIconScale
        || savedView.captureAllowed !== captureAllowed

    onBottomEdgeLayoutChanged: Qt.callLater(() => alignContentToBar())

    function focusedScreen() {
        const name = Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : "";
        const matches = Quickshell.screens.filter(screen => screen.name === name);
        return matches.length > 0 ? matches[0]
            : (Quickshell.screens.length > 0 ? Quickshell.screens[0] : null);
    }

    function placementForScreen(targetScreen) {
        if (!targetScreen || !BarState.enabledFor(targetScreen.name))
            return "center";
        return BarState.positionFor(targetScreen.name);
    }

    function clampWidth(value) {
        return Math.max(minimumPanelWidth, Math.min(maximumPanelWidth, Math.round(value)));
    }

    function clampHeight(value) {
        return Math.max(minimumPanelHeight, Math.min(maximumPanelHeight, Math.round(value)));
    }

    function applyWindowSize(width, height) {
        panelWidthOverride = clampWidth(width);
        panelHeightOverride = clampHeight(height);
        if (aiWindow.visible && activeMonitorName.length > 0) {
            Quickshell.execDetached([
                positionScript, "ai", activeMonitorName, placement, "resize",
                String(panelWidthOverride), String(panelHeightOverride)
            ]);
        }
    }

    function positionWindow() {
        if (!aiWindow.visible || activeMonitorName.length === 0)
            return;
        Quickshell.execDetached([
            positionScript, "ai", activeMonitorName, placement, "spawn"
        ]);
    }

    function preparationForScreen(targetScreen) {
        if (!targetScreen)
            return null;
        const targetPlacement = placementForScreen(targetScreen);
        const view = BarState.aiViewFor(targetScreen.name);
        const screenWidth = Math.max(1, Math.round(Number(targetScreen.width) || 1920));
        const screenHeight = Math.max(1, Math.round(Number(targetScreen.height) || 1080));
        const maxWidth = Math.max(1, screenWidth - 20);
        const maxHeight = Math.max(1, screenHeight - 20);
        const width = Math.max(Math.min(440, maxWidth),
            Math.min(maxWidth, Math.round(Number(view.width) || BarState.defaultAiWidth)));
        const height = Math.max(Math.min(380, maxHeight),
            Math.min(maxHeight, Math.round(Number(view.height) || BarState.defaultAiHeight)));
        const vertical = targetPlacement === "left" || targetPlacement === "right";
        const barSize = targetPlacement === "center"
            ? 0 : BarState.barSizeFor(targetScreen.name, vertical);
        const key = [
            targetScreen.name, targetPlacement, width, height,
            barSize, screenWidth, screenHeight
        ].join("|");
        return ({
            key: key,
            placement: targetPlacement,
            args: [
                "bash", prepareScript, "ai", targetScreen.name, targetPlacement,
                String(width), String(height), String(barSize), "-1",
                String(screenWidth), String(screenHeight)
            ]
        });
    }

    function prewarmForScreen(targetScreen) {
        if (aiWindow.visible || openPreparing || prewarmProcess.running)
            return;
        const preparation = preparationForScreen(targetScreen);
        if (!preparation || preparedOpenKey === preparation.key)
            return;
        pendingPrewarmKey = preparation.key;
        prewarmProcess.exec(preparation.args);
    }

    function finishPrewarm(exitCode) {
        if (exitCode === 0 && pendingPrewarmKey.length > 0)
            preparedOpenKey = pendingPrewarmKey;
        pendingPrewarmKey = "";
    }

    function prepareWindowOpen(targetScreen) {
        if (!targetScreen)
            return;
        const preparation = preparationForScreen(targetScreen);
        if (!preparation)
            return;
        placement = preparation.placement;
        openPreparing = true;
        if (preparedOpenKey === preparation.key) {
            finishPreparedOpen(0, true);
            return;
        }
        if (prewarmProcess.running)
            prewarmProcess.running = false;
        prepareProcess.exec(preparation.args);
    }

    function finishPreparedOpen(exitCode, usedPrewarm) {
        if (!openPreparing)
            return;
        if (!usedPrewarm && exitCode === 0) {
            const preparation = preparationForScreen(activeScreen);
            if (preparation)
                preparedOpenKey = preparation.key;
        }
        const wasVisible = aiWindow.visible;
        openPreparing = false;
        panelPresented = false;
        aiWindow.visible = true;
        panelPresented = true;
        if (wasVisible)
            Qt.callLater(() => root.positionWindow());
    }

    function scaledText(baseSize) {
        return Math.max(7, Math.round(baseSize * effectiveTextScale / 100));
    }

    function scaledIcon(baseSize) {
        return Math.max(8, Math.round(baseSize * effectiveIconScale / 100));
    }

    function alignContentToBar() {
        const minimumY = contentFlick.originY;
        const maximumY = Math.max(minimumY,
            minimumY + contentFlick.contentHeight - contentFlick.height);
        contentFlick.contentY = bottomEdgeLayout ? maximumY : minimumY;
    }

    function otherMonitorNames() {
        return Quickshell.screens
            .map(target => target ? target.name : "")
            .filter(name => name.length > 0 && name !== activeMonitorName);
    }

    function loadSavedView(targetScreen) {
        displaySettingsGeneration += 1;
        if (!targetScreen)
            return;
        const persisted = BarState.aiViewFor(targetScreen.name);
        panelWidthOverride = clampWidth(persisted.width);
        panelHeightOverride = clampHeight(persisted.height);
        textScaleOverride = persisted.textScale;
        iconScaleOverride = persisted.iconScale;
        captureAllowedOverride = BarState.captureAllowedFor("ai") ? 1 : 0;
        savedView = ({
            width: panelWidthOverride,
            height: panelHeightOverride,
            textScale: textScaleOverride,
            iconScale: iconScaleOverride,
            captureAllowed: captureAllowed
        });
    }

    function acceptDraftAsSaved(snapshot) {
        savedView = Object.assign({}, snapshot.view, { captureAllowed: savedView.captureAllowed });
    }

    function finishDisplaySave(success) {
        const snapshot = pendingDisplaySave;
        pendingDisplaySave = null;
        if (!snapshot || snapshot.generation !== displaySettingsGeneration
                || snapshot.monitor !== activeMonitorName)
            return;
        if (success) {
            acceptDraftAsSaved(snapshot);
            settingsMessage = "Saved AI settings for " + snapshot.monitor;
        } else {
            settingsMessage = "Settings write failed; changes were not saved";
        }
    }

    function discardDraft() {
        applyWindowSize(savedView.width, savedView.height);
        textScaleOverride = savedView.textScale;
        iconScaleOverride = savedView.iconScale;
        captureAllowedOverride = savedView.captureAllowed ? 1 : 0;
    }

    function queueStateCommand(commandArgs) {
        const nextQueue = stateCommandQueue.slice();
        nextQueue.push(commandArgs);
        stateCommandQueue = nextQueue;
        runNextStateCommand();
    }

    function runNextStateCommand() {
        if (stateWriter.running || activeStateCommand.length > 0 || stateCommandQueue.length === 0)
            return;
        const nextCommand = stateCommandQueue[0];
        stateCommandQueue = stateCommandQueue.slice(1);
        activeStateCommand = nextCommand[0];
        stateWriter.exec(["bash", stateScript, ...nextCommand]);
    }

    function saveDisplaySettings() {
        const monitor = activeMonitorName;
        if (monitor.length === 0 || !settingsDirty || pendingDisplaySave !== null)
            return;
        const view = ({
            width: livePanelWidth,
            height: livePanelHeight,
            textScale: effectiveTextScale,
            iconScale: effectiveIconScale
        });
        pendingDisplaySave = ({
            monitor: monitor, generation: displaySettingsGeneration, view: view
        });
        panelWidthOverride = view.width;
        panelHeightOverride = view.height;
        settingsMessage = "Saving AI settings for " + monitor;
        queueStateCommand([
            "save-flyout", "ai", monitor,
            String(view.width), String(view.height),
            String(view.textScale), String(view.iconScale),
            "keep"
        ]);
    }

    function resetDisplaySettings() {
        if (activeMonitorName.length === 0)
            return;
        textScaleOverride = 100;
        iconScaleOverride = 100;
        if (captureAllowed)
            toggleCaptureAllowed();
        applyWindowSize(BarState.defaultAiWidth, BarState.defaultAiHeight);
        settingsMessage = "AI defaults previewed; use Save to keep them";
    }

    function copyDisplaySettings(targets) {
        if (!targets || targets.length === 0 || pendingDisplayCopy !== null || activeMonitorName.length === 0)
            return;
        pendingDisplayCopy = ({
            monitor: activeMonitorName, generation: displaySettingsGeneration,
            count: targets.length
        });
        settingsMessage = "Copying AI settings...";
        queueStateCommand([
            "copy-flyout", "ai",
            String(livePanelWidth), String(livePanelHeight),
            String(effectiveTextScale), String(effectiveIconScale),
            ...targets
        ]);
    }

    function finishDisplayCopy(success) {
        const snapshot = pendingDisplayCopy;
        pendingDisplayCopy = null;
        if (!snapshot || snapshot.generation !== displaySettingsGeneration
                || snapshot.monitor !== activeMonitorName)
            return;
        settingsMessage = success
            ? "Copied AI settings to " + snapshot.count
                + (snapshot.count === 1 ? " display" : " displays")
            : "Copy failed; changes were not saved";
    }

    function adjustPanelWidth(delta) {
        applyWindowSize(livePanelWidth + delta, livePanelHeight);
        settingsMessage = "Width " + panelWidthOverride + " px";
    }

    function adjustPanelHeight(delta) {
        applyWindowSize(livePanelWidth, livePanelHeight + delta);
        settingsMessage = "Height " + panelHeightOverride + " px";
    }

    function adjustTextScale(delta) {
        textScaleOverride = Math.max(50, Math.min(200, effectiveTextScale + delta));
        settingsMessage = "Text size " + textScaleOverride + "%";
    }

    function adjustIconScale(delta) {
        iconScaleOverride = Math.max(50, Math.min(200, effectiveIconScale + delta));
        settingsMessage = "Icon size " + iconScaleOverride + "%";
    }

    function toggleCaptureAllowed() {
        if (pendingCaptureSave !== null)
            return;
        const next = !captureAllowed;
        pendingCaptureSave = next;
        settingsMessage = "Saving capture preference...";
        queueStateCommand(["set-capture", "ai", next ? "true" : "false"]);
    }

    function finishCaptureSave(success) {
        const next = pendingCaptureSave;
        pendingCaptureSave = null;
        if (next === null)
            return;
        if (!success) {
            settingsMessage = "Capture preference write failed; previous setting retained";
            return;
        }
        captureAllowedOverride = next ? 1 : 0;
        savedView = Object.assign({}, savedView, { captureAllowed: next });
        privacyRemapPending = true;
        settingsMessage = "Capture preference saved";
    }

    function toggleSettings() {
        settingsOpen = !settingsOpen;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
    }

    function openManagedAiAction(args) {
        if (!Array.isArray(args))
            return;
        actionMessage = "Opening AI management in a terminal…";
        Quickshell.execDetached([
            terminalLauncher, "--class", "awtarchy-ai", "--hold", "--no-profile", "--",
            awtarchyCommand, "ai", ...args
        ]);
        close();
    }

    function serviceState(backend) {
        if (!available)
            return "Unavailable";
        if (backend === "ollama")
            return String(statusDataForMenu().ollama.service);
        if (backend === "llama_cpp")
            return String(statusDataForMenu().llama_cpp.service);
        return "Unavailable";
    }

    function statusDataForMenu() {
        return AiState.statusData;
    }

    function canStartService(backend) {
        const state = serviceState(backend);
        return available && (state === "Stopped" || state === "Failed");
    }

    function canStopService(backend) {
        return available && serviceState(backend) === "Running";
    }

    function openForScreen(targetScreen) {
        diagnosticsOpen = false;
        if (!targetScreen || !available)
            return;
        FlyoutManager.claim("ai", targetScreen.name);
        flyoutScreen = targetScreen;
        if (!aiWindow.visible)
            aiWindow.screen = targetScreen;
        placement = placementForScreen(targetScreen);
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        actionMessage = "";
        loadSavedView(targetScreen);
        prepareWindowOpen(targetScreen);
        AiState.refresh();
    }

    function openFocused() {
        openForScreen(focusedScreen());
    }

    function close() {
        openPreparing = false;
        if (prepareProcess.running)
            prepareProcess.running = false;
        if (settingsDirty)
            discardDraft();
        aiWindow.visible = false;
        panelPresented = false;
        FlyoutManager.release("ai");
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        actionMessage = "";
    }

    function toggleForScreen(targetScreen) {
        if (!FlyoutManager.acceptToggle("ai"))
            return;
        const currentName = activeMonitorName;
        const targetName = targetScreen ? targetScreen.name : "";
        if ((aiWindow.visible || openPreparing)
            && currentName.length > 0 && currentName === targetName)
            close();
        else
            openForScreen(targetScreen);
    }

    onAvailableChanged: {
        if (!available && (aiWindow.visible || openPreparing))
            close();
    }

    Connections {
        target: FlyoutManager
        function onCloseRequested(exceptSurface) {
            if (exceptSurface !== "ai"
                && (aiWindow.visible || root.openPreparing))
                root.close();
        }
    }

    Process {
        id: prepareProcess
        onExited: (exitCode, exitStatus) => root.finishPreparedOpen(exitCode, false)
    }

    Process {
        id: prewarmProcess
        onExited: (exitCode, exitStatus) => root.finishPrewarm(exitCode)
    }

    Process {
        id: stateWriter
        onExited: (exitCode, exitStatus) => {
            const success = exitCode === 0 && exitStatus === 0;
            const finished = root.activeStateCommand;
            root.activeStateCommand = "";
            if (finished === "save-flyout")
                root.finishDisplaySave(success);
            else if (finished === "copy-flyout")
                root.finishDisplayCopy(success);
            else if (finished === "set-capture")
                root.finishCaptureSave(success);
            else if (!success)
                root.settingsMessage = "Settings write failed (" + exitCode + ")";
            BarState.refresh();
            if (success)
                privacyRuleUpdater.exec([root.runtimeRulesScript]);
            Qt.callLater(() => root.runNextStateCommand());
        }
    }

    Process {
        id: privacyRuleUpdater
        onExited: {
            if (!root.privacyRemapPending)
                return;
            root.privacyRemapPending = false;
            if (!aiWindow.visible)
                return;
            aiWindow.visible = false;
            Qt.callLater(() => {
                if (FlyoutManager.activeSurface !== "ai")
                    return;
                aiWindow.visible = true;
                root.positionWindow();
            });
        }
    }

    IpcHandler {
        target: "ai"
        function available(): bool { return root.available; }
        function toggle(): void { root.toggleForScreen(root.focusedScreen()); }
        function open(): void { root.openFocused(); }
        function close(): void { root.close(); }
    }

    FloatingWindow {
        id: aiWindow
        visible: false
        title: "Awtarchy AI"
        color: "transparent"
        surfaceFormat.opaque: false
        implicitWidth: root.configuredPanelWidth
        implicitHeight: root.configuredPanelHeight
        minimumSize: Qt.size(root.minimumPanelWidth, root.minimumPanelHeight)
        maximumSize: Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)

        onClosed: root.close()
        onVisibleChanged: {
            if (visible) {
                Qt.callLater(() => root.positionWindow());
                Qt.callLater(() => root.alignContentToBar());
            }
        }

        Rectangle {
            id: panel
            opacity: root.panelPresented ? 1 : 0
            Behavior on opacity {
                enabled: FlyoutManager.animationsEnabled
                NumberAnimation {
                    duration: root.panelFadeDuration
                    easing.type: Easing.OutCubic
                }
            }
            anchors.fill: parent
            color: Theme.popupBackground
            border.width: 0
            focus: true
            Keys.onEscapePressed: root.close()

            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.LeftButton
                onPressed: mouse => mouse.accepted = true
            }

            GridLayout {
                anchors.fill: parent
                columns: 1
                rowSpacing: 0
                columnSpacing: 0

                Rectangle {
                    Layout.row: root.bottomEdgeLayout ? 2 : 0
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.max(38, root.scaledText(13) + 18)
                    color: Theme.active
                    border.width: 0

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 9
                        anchors.rightMargin: 7
                        spacing: 7

                        Text {
                            text: "󰚩"
                            color: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: root.scaledIcon(14)
                        }
                        Text {
                            Layout.fillWidth: true
                            text: "AI management"
                            color: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: root.scaledText(13)
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        SettingsButton {
                            label: ""
                            tooltip: "Save AI flyout size and appearance"
                            available: root.settingsDirty
                            textSize: root.scaledIcon(12)
                            horizontalPadding: 10
                            onClicked: root.saveDisplaySettings()
                        }
                        CaptureEyeButton {
                            captureAllowed: root.captureAllowed
                            textSize: root.scaledIcon(12)
                            onClicked: root.toggleCaptureAllowed()
                        }
                        SettingsButton {
                            label: ""
                            tooltip: "AI flyout settings"
                            active: root.settingsOpen
                            textSize: root.scaledIcon(12)
                            horizontalPadding: 10
                            onClicked: root.toggleSettings()
                        }
                        SettingsButton {
                            label: "×"
                            textSize: root.scaledIcon(14)
                            horizontalPadding: 10
                            onClicked: root.close()
                        }
                    }
                }

                Rectangle {
                    Layout.row: 1
                    Layout.fillWidth: true
                    Layout.preferredHeight: root.settingsOpen ? settingsPanel.implicitHeight + 12 : 0
                    visible: root.settingsOpen
                    color: Theme.popupButton
                    border.width: 0
                    clip: true

                    FlyoutSettings {
                        id: settingsPanel
                        anchors.fill: parent
                        anchors.margins: 6
                        surfaceLabel: "AI"
                        showAiVisibility: true
                        monitorName: root.activeMonitorName
                        panelWidth: root.livePanelWidth
                        panelHeight: root.livePanelHeight
                        minimumWidth: root.minimumPanelWidth
                        maximumWidth: root.maximumPanelWidth
                        minimumHeight: root.minimumPanelHeight
                        maximumHeight: root.maximumPanelHeight
                        textScale: root.effectiveTextScale
                        iconScale: root.effectiveIconScale
                        captureAllowed: false
                        showCaptureControl: false
                        message: root.settingsMessage
                        otherMonitorNames: root.otherMonitorNames()
                        onResetRequested: root.resetDisplaySettings()
                        onWidthAdjustmentRequested: delta => root.adjustPanelWidth(delta)
                        onHeightAdjustmentRequested: delta => root.adjustPanelHeight(delta)
                        onTextScaleAdjustmentRequested: delta => root.adjustTextScale(delta)
                        onIconScaleAdjustmentRequested: delta => root.adjustIconScale(delta)
                        onCopyRequested: monitorNames => root.copyDisplaySettings(monitorNames)
                    }
                }

                Item {
                    Layout.row: root.bottomEdgeLayout ? 0 : 2
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    Flickable {
                        id: contentFlick
                        anchors.fill: parent
                        anchors.leftMargin: 6
                        anchors.topMargin: 6
                        anchors.bottomMargin: 6
                        anchors.rightMargin: contentScrollBar.visible ? 19 : 6
                        contentWidth: width
                        contentHeight: Math.max(height, contentColumn.implicitHeight)
                        clip: true
                        boundsBehavior: Flickable.StopAtBounds

                        GridLayout {
                            id: contentColumn
                            columns: 1
                            y: root.bottomEdgeLayout
                                ? Math.max(0, contentFlick.contentHeight - implicitHeight) : 0
                            width: contentFlick.width
                            rowSpacing: 8
                            columnSpacing: 0

                            Text {
                                Layout.fillWidth: true
                                visible: !AiState.available
                                text: AiState.statusLoading ? "Refreshing AI status…" : "AI status unavailable"
                                color: Theme.muted
                                font.family: Theme.fontFamily
                                font.pixelSize: root.scaledText(12)
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: AiState.available && text.length > 0
                                text: AiState.statusData.default_model
                                    ? "Preferred: " + AiState.statusData.default_model : ""
                                color: Theme.muted
                                font.family: Theme.fontFamily
                                font.pixelSize: root.scaledText(11)
                                elide: Text.ElideRight
                            }

                            Repeater {
                                model: AiState.overviewRows()
                                delegate: Rectangle {
                                    id: backendCard
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: backendLayout.implicitHeight + 12
                                    color: Theme.popupButton

                                    RowLayout {
                                        id: backendLayout
                                        anchors.fill: parent
                                        anchors.margins: 6
                                        spacing: 8
                                        ColumnLayout {
                                            Layout.fillWidth: true
                                            spacing: 2
                                            Text {
                                                Layout.fillWidth: true
                                                text: backendCard.modelData.label + " · " + backendCard.modelData.state
                                                font.family: Theme.fontFamily
                                                font.pixelSize: root.scaledText(12)
                                                font.weight: Font.Medium
                                                color: Theme.foreground
                                                elide: Text.ElideRight
                                            }
                                            Text {
                                                Layout.fillWidth: true
                                                visible: text.length > 0
                                                text: backendCard.modelData.detail
                                                font.family: Theme.fontFamily
                                                font.pixelSize: root.scaledText(11)
                                                color: Theme.muted
                                                elide: Text.ElideRight
                                            }
                                        }

                                        SettingsButton {
                                            label: {
                                                const backend = backendCard.modelData.backend;
                                                if (backend === "ollama" || backend === "llama_cpp") {
                                                    if (root.canStartService(backend)) return "Start";
                                                    if (root.canStopService(backend)) return "Stop";
                                                }
                                                return "Manage";
                                            }
                                            tooltip: "Open controls for " + backendCard.modelData.label
                                            onClicked: {
                                                const backend = backendCard.modelData.backend;
                                                if (backend === "ollama") {
                                                    if (root.canStartService(backend))
                                                        root.openManagedAiAction(["service", "start"]);
                                                    else if (root.canStopService(backend))
                                                        root.openManagedAiAction(["service", "stop"]);
                                                    else
                                                        root.openManagedAiAction(["menu"]);
                                                } else if (backend === "llama_cpp") {
                                                    if (root.canStartService(backend))
                                                        root.openManagedAiAction(["llama", "start"]);
                                                    else if (root.canStopService(backend))
                                                        root.openManagedAiAction(["llama", "stop"]);
                                                    else
                                                        root.openManagedAiAction(["llama", "menu"]);
                                                } else if (backend === "strata") {
                                                    root.openManagedAiAction(["strata"]);
                                                } else {
                                                    root.openManagedAiAction(["basalt", "status"]);
                                                }
                                            }
                                        }
                                    }
                                }
                            }

                            Repeater {
                                model: AiState.confirmedResidentModelNames()
                                delegate: SettingsButton {
                                    required property string modelData
                                    Layout.fillWidth: true
                                    label: "Unload " + modelData
                                    tooltip: "Unload this resident Ollama model; Ollama remains running"
                                    onClicked: root.openManagedAiAction(["models", "unload", modelData])
                                }
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 8
                                Text {
                                    Layout.fillWidth: true
                                    text: AiState.thermalOverview()
                                    color: Theme.foreground
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.scaledText(11)
                                    wrapMode: Text.WordWrap
                                }
                                SettingsButton {
                                    label: "GPU"
                                    tooltip: "GPU thermal management settings and live readings"
                                    onClicked: root.openManagedAiAction(["thermal"])
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: AiState.available && AiState.statusData.thermal.warnings.length > 0
                                text: "Thermal warning — open GPU controls"
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: root.scaledText(11)
                            }

                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 6
                                SettingsButton {
                                    label: root.diagnosticsOpen ? "Hide details" : "Details"
                                    onClicked: root.diagnosticsOpen = !root.diagnosticsOpen
                                }
                                Item { Layout.fillWidth: true }
                                SettingsButton {
                                    label: "AI management"
                                    tooltip: "Open all AI settings"
                                    onClicked: root.openManagedAiAction(["menu"])
                                }
                            }

                            Text {
                                Layout.fillWidth: true
                                visible: root.diagnosticsOpen
                                text: root.diagnosticsOpen ? AiState.providerLines().join("\n") : ""
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: root.scaledText(11)
                                wrapMode: Text.Wrap
                            }

                            Text {
                                Layout.fillWidth: true
                                text: root.captureAllowed ? "Capture allowed · click eye to protect"
                                    : "Capture protected · click eye to allow screenshots"
                                color: Theme.muted
                                font.family: Theme.fontFamily
                                font.pixelSize: root.scaledText(10)
                                wrapMode: Text.WordWrap
                            }
                        }
                    }

                    ListScrollBar {
                        id: contentScrollBar
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        flickable: contentFlick
                    }
                }
            }
        }
    }
}
