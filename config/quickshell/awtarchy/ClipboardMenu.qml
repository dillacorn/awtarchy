pragma ComponentBehavior: Bound

pragma Singleton

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "ClipboardLoadState.js" as ClipboardLoadState
import "FlyoutEdgeLayout.js" as FlyoutEdgeLayout

Singleton {
    id: root

    property var entries: []
    property string placement: "center"
    readonly property bool bottomEdgeLayout: FlyoutEdgeLayout.isBottom(placement)
    property bool settingsOpen: false
    property bool detailOpen: false
    property var detailEntry: null
    property string detailText: ""
    property bool detailLoading: false
    property string detailError: ""
    // Issue #100: monotonic invalidation tokens so a decode that finishes
    // after the detail view closed (or was replaced) can never repopulate
    // detailText with content the user explicitly dismissed. The running
    // decode is never killed for a replacement; the newest entry is queued
    // and started when the running decode exits, so no killed-run event can
    // race the new view.
    property int detailSession: 0
    property int detailProcessSession: 0
    property var detailPendingEntry: null
    property int panelWidthOverride: -1
    property int panelHeightOverride: -1
    property int textScaleOverride: -1
    property int iconScaleOverride: -1
    property int captureAllowedOverride: -1
    property string settingsMessage: ""
    property var savedView: ({
        width: BarState.defaultClipboardWidth,
        height: BarState.defaultClipboardHeight,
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
    property bool privacyRemapPending: false
    property bool openPreparing: false
    property bool panelPresented: false
    property string preparedOpenKey: ""
    property string pendingPrewarmKey: ""
    property bool prewarmEnabled: false
    property string preparedStateMonitor: ""
    property int preparedStateRevision: -1
    property var incomingEntries: []
    property bool retainingSnapshot: false
    property bool legacySnapshotValid: false
    property var deletedDuringRefresh: ({})
    readonly property int panelFadeDuration: 140
    property var flyoutScreen: null
    property bool listLoading: false
    property string listError: ""
    property bool listStopping: false
    property bool listRestartPending: false
    property var thumbnailQueue: []
    property var thumbnailKnown: ({})
    property bool thumbnailStopping: false
    property string activeThumbnailKey: ""
    property string activeThumbnailPath: ""
    property string selectionMessage: ""
    property bool selectionCloseOnSuccess: false
    property string deletingEntryKey: ""
    property real deleteViewportY: 0
    // Keyboard search owns the selected row until physical mouse motion.
    // A list reflow beneath a stationary pointer is not a hover selection.
    property bool pointerSelectionActive: false
    property bool pointerSampleValid: false
    property real lastPointerX: 0
    property real lastPointerY: 0

    function resetPointerTracking() {
        pointerSelectionActive = false;
        pointerSampleValid = false;
    }

    function selectOnPointerMotion(row, mouse) {
        // Map from the moving delegate to the fixed clipboard panel. Local
        // MouseArea coordinates can change while the actual mouse stays put.
        const pos = row.mapToItem(panel, mouse.x, mouse.y);
        if (!pointerSampleValid) {
            lastPointerX = pos.x;
            lastPointerY = pos.y;
            pointerSampleValid = true;
            return;
        }
        const deltaX = pos.x - lastPointerX;
        const deltaY = pos.y - lastPointerY;
        lastPointerX = pos.x;
        lastPointerY = pos.y;
        if (deltaX * deltaX + deltaY * deltaY < 4)
            return;
        pointerSelectionActive = true;
        clipboardList.currentIndex = row.index;
    }

    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")
    readonly property string backend: configHome + "/hypr/scripts/quickshell_clipboard.sh"
    readonly property string stateScript: configHome + "/hypr/scripts/quickshell_application_state.sh"
    readonly property string runtimeRulesScript: configHome + "/hypr/scripts/quickshell_runtime_rules.sh"
    readonly property string positionScript: configHome + "/hypr/scripts/quickshell_flyout_position.sh"
    readonly property string prepareScript: configHome + "/hypr/scripts/quickshell_flyout_prepare.sh"
    readonly property var activeScreen: flyoutScreen || clipboardWindow.screen
    readonly property int minimumPanelWidth: Math.min(480, maximumPanelWidth)
    readonly property int minimumPanelHeight: Math.min(360, maximumPanelHeight)
    readonly property int targetScreenWidth: activeScreen ? activeScreen.width : 1920
    readonly property int targetScreenHeight: activeScreen ? activeScreen.height : 1080
    readonly property int maximumPanelWidth: Math.max(1, targetScreenWidth - 20)
    readonly property int maximumPanelHeight: Math.max(1, targetScreenHeight - 20)
    readonly property int configuredPanelWidth: clampWidth(panelWidthOverride >= 0
        ? panelWidthOverride : BarState.clipboardViewFor(activeMonitorName).width)
    readonly property int configuredPanelHeight: clampHeight(panelHeightOverride >= 0
        ? panelHeightOverride : BarState.clipboardViewFor(activeMonitorName).height)
    readonly property int livePanelWidth: clipboardWindow.visible && clipboardWindow.width > 0
        ? clampWidth(Math.round(clipboardWindow.width)) : configuredPanelWidth
    readonly property int livePanelHeight: clipboardWindow.visible && clipboardWindow.height > 0
        ? clampHeight(Math.round(clipboardWindow.height)) : configuredPanelHeight
    readonly property int effectiveTextScale: textScaleOverride >= 0
        ? textScaleOverride : BarState.clipboardViewFor(activeMonitorName).textScale
    readonly property int effectiveIconScale: iconScaleOverride >= 0
        ? iconScaleOverride : BarState.clipboardViewFor(activeMonitorName).iconScale
    readonly property bool captureAllowed: captureAllowedOverride >= 0
        ? captureAllowedOverride === 1 : BarState.captureAllowedFor("clipboard")
    readonly property string activeMonitorName: activeScreen && activeScreen.name
        ? String(activeScreen.name) : ""
    readonly property bool settingsDirty: savedView.width !== livePanelWidth
        || savedView.height !== livePanelHeight
        || savedView.textScale !== effectiveTextScale
        || savedView.iconScale !== effectiveIconScale
        || savedView.captureAllowed !== captureAllowed

    onBottomEdgeLayoutChanged: Qt.callLater(() => clipboardList.positionViewAtBeginning())

    function focusedScreen() {
        const name = Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : "";
        const matches = Quickshell.screens.filter(screen => screen.name === name);
        return matches.length > 0 ? matches[0] : (Quickshell.screens.length > 0 ? Quickshell.screens[0] : null);
    }

    function placementForScreen(targetScreen) {
        if (!targetScreen || !FlyoutManager.barVisibleOnMonitor(targetScreen.name))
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
        if (clipboardWindow.visible && activeMonitorName.length > 0) {
            Quickshell.execDetached([
                positionScript, "clipboard", activeMonitorName, placement, "resize",
                String(panelWidthOverride), String(panelHeightOverride)
            ]);
        }
    }

    function positionWindow() {
        if (!clipboardWindow.visible || activeMonitorName.length === 0)
            return;
        Quickshell.execDetached([
            positionScript, "clipboard", activeMonitorName, placement, "spawn"
        ]);
    }

    function ensurePreparedState(targetScreen) {
        if (!targetScreen || !targetScreen.name)
            return;
        const monitorName = String(targetScreen.name);
        if (preparedStateMonitor === monitorName
            && preparedStateRevision === BarState.revision)
            return;
        loadSavedView(targetScreen);
        preparedStateMonitor = monitorName;
        preparedStateRevision = BarState.revision;
    }

    function clipboardPreparation(targetScreen) {
        if (!targetScreen)
            return null;
        const targetPlacement = placementForScreen(targetScreen);
        const view = BarState.clipboardViewFor(targetScreen.name);
        const screenWidth = Math.max(1, Math.round(Number(targetScreen.width) || 1920));
        const screenHeight = Math.max(1, Math.round(Number(targetScreen.height) || 1080));
        const width = Math.max(Math.min(480, screenWidth - 20),
            Math.min(screenWidth - 20, Math.round(Number(view.width) || BarState.defaultClipboardWidth)));
        const height = Math.max(Math.min(360, screenHeight - 20),
            Math.min(screenHeight - 20, Math.round(Number(view.height) || BarState.defaultClipboardHeight)));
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
                "bash", prepareScript, "clipboard", targetScreen.name, targetPlacement,
                String(width), String(height), String(barSize), "-1",
                String(screenWidth), String(screenHeight)
            ]
        });
    }

    function prewarmForScreen(targetScreen) {
        if (clipboardWindow.visible || openPreparing || prewarmProcess.running)
            return;
        const preparation = clipboardPreparation(targetScreen);
        if (!targetScreen || !preparation)
            return;
        flyoutScreen = targetScreen;
        placement = preparation.placement;
        ensurePreparedState(targetScreen);
        if (preparedOpenKey === preparation.key)
            return;
        pendingPrewarmKey = preparation.key;
        prewarmProcess.exec(preparation.args);
    }

    function prewarmFocused() {
        prewarmForScreen(focusedScreen());
    }

    function finishPrewarm(exitCode) {
        if (exitCode === 0 && pendingPrewarmKey.length > 0)
            preparedOpenKey = pendingPrewarmKey;
        pendingPrewarmKey = "";
    }

    function prepareWindowOpen(targetScreen) {
        if (!targetScreen)
            return;
        const preparation = clipboardPreparation(targetScreen);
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
            const preparation = clipboardPreparation(activeScreen);
            if (preparation)
                preparedOpenKey = preparation.key;
        }

        const wasVisible = clipboardWindow.visible;
        openPreparing = false;
        legacySnapshotValid = false;
        listLoading = true;
        panelPresented = true;
        clipboardWindow.visible = true;
        if (wasVisible)
            Qt.callLater(() => root.positionWindow());
        clipboardListRefresh.restart();
        Qt.callLater(() => {
            clipboardList.positionViewAtBeginning();
            search.forceActiveFocus();
        });
    }

    function loadSavedView(targetScreen) {
        displaySettingsGeneration += 1;
        if (!targetScreen)
            return;

        const persisted = BarState.clipboardViewFor(targetScreen.name);
        panelWidthOverride = clampWidth(persisted.width);
        panelHeightOverride = clampHeight(persisted.height);
        textScaleOverride = persisted.textScale;
        iconScaleOverride = persisted.iconScale;
        captureAllowedOverride = BarState.captureAllowedFor("clipboard") ? 1 : 0;
        savedView = ({
            width: panelWidthOverride,
            height: panelHeightOverride,
            textScale: textScaleOverride,
            iconScale: iconScaleOverride,
            captureAllowed: captureAllowed
        });
    }

    function acceptDraftAsSaved(snapshot) {
        // A successful write acknowledges exactly the values sent, never
        // edits made while the asynchronous state writer was running.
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
            settingsMessage = "Saved Clipboard settings for " + snapshot.monitor;
        } else {
            settingsMessage = "Settings write failed; changes were not saved";
        }
    }

    function discardDraft() {
        const width = savedView.width;
        const height = savedView.height;
        textScaleOverride = savedView.textScale;
        iconScaleOverride = savedView.iconScale;
        captureAllowedOverride = savedView.captureAllowed ? 1 : 0;
        applyWindowSize(width, height);
    }

    function openForScreen(target) {
        if (!target)
            return;

        selectionMessage = "";
        resetPointerTracking();
        FlyoutManager.claim("clipboard", target.name);
        flyoutScreen = target;
        if (!clipboardWindow.visible)
            clipboardWindow.screen = target;
        placement = placementForScreen(target);
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        closeDetail();
        ensurePreparedState(target);
        search.text = "";
        clipboardList.currentIndex = entries.length > 0 ? 0 : -1;
        prepareWindowOpen(target);
    }

    function openFocused() { openForScreen(focusedScreen()); }

    function close() {
        // A delayed copy completion must not close a subsequently opened flyout.
        selectionCloseOnSuccess = false;
        selectionMessage = "";
        openPreparing = false;
        if (prepareProcess.running)
            prepareProcess.running = false;
        listRestartPending = false;
        if (listProcess.running && !listStopping) {
            listStopping = true;
            listProcess.running = false;
        }
        if (thumbnailProcess.running && !thumbnailStopping) {
            thumbnailStopping = true;
            thumbnailProcess.running = false;
        }
        listLoading = false;
        legacySnapshotValid = false;
        clipboardListRefresh.stop();
        clipboardPublishBatch.stop();
        thumbnailQueue = [];
        thumbnailKnown = ({});
        activeThumbnailKey = "";
        activeThumbnailPath = "";
        if (settingsDirty)
            discardDraft();
        clipboardWindow.visible = false;
        panelPresented = false;
        FlyoutManager.release("clipboard");
        search.text = "";
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        closeDetail();
    }

    function toggleFocused() {
        if (clipboardWindow.visible || openPreparing)
            close();
        else
            openFocused();
    }

    function toggleForScreen(target) {
        if (!FlyoutManager.acceptToggle("clipboard"))
            return;
        const currentName = activeMonitorName;
        const targetName = target ? target.name : "";
        if ((clipboardWindow.visible || openPreparing)
            && currentName.length > 0 && currentName === targetName)
            close();
        else
            openForScreen(target);
    }

    function otherMonitorNames() {
        return Quickshell.screens
            .map(target => target ? target.name : "")
            .filter(name => name.length > 0 && name !== activeMonitorName);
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
        // Invoke the known shell so a missing backend produces an exit
        // status rather than a failed-to-start Process with no acknowledgment.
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
        settingsMessage = "Saving Clipboard settings for " + monitor;
        queueStateCommand([
            "save-flyout", "clipboard", monitor,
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
        applyWindowSize(BarState.defaultClipboardWidth, BarState.defaultClipboardHeight);
        settingsMessage = "Clipboard defaults previewed; use Save to keep them";
    }

    function copyDisplaySettings(targets) {
        if (!targets || targets.length === 0 || pendingDisplayCopy !== null || activeMonitorName.length === 0)
            return;
        pendingDisplayCopy = ({
            monitor: activeMonitorName, generation: displaySettingsGeneration,
            count: targets.length
        });
        settingsMessage = "Copying Clipboard settings...";
        queueStateCommand([
            "copy-flyout", "clipboard",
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
            ? "Copied Clipboard settings to " + snapshot.count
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
        queueStateCommand(["set-capture", "clipboard", next ? "true" : "false"]);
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

    function actionReady(entry) {
        // New records are addressed by native cliphist identity. A preserved
        // older custom backend may emit positional records; never act on
        // those while its raw list is being rebuilt.
        return entry && (ClipboardLoadState.stableKey(entry.key)
            || (legacySnapshotValid && !listLoading));
    }

    function choose(entry) {
        if (selectProcess.running)
            return;
        if (!actionReady(entry)) {
            selectionMessage = "History refreshing; retry";
            return;
        }
        selectionMessage = "Copying…";
        selectionCloseOnSuccess = true;
        selectProcess.exec([backend, "select", entry.key]);
    }

    function finishSelection(exitCode, exitStatus) {
        const ownsView = selectionCloseOnSuccess;
        selectionCloseOnSuccess = false;
        if (!ownsView || !clipboardWindowVisible())
            return;
        if (exitCode === 0 && exitStatus === 0) {
            close();
        } else {
            selectionMessage = "Copy failed (" + exitCode + "); retry";
            search.forceActiveFocus();
        }
    }

    function clipboardWindowVisible() {
        return clipboardWindow.visible;
    }

    function deleteEntry(entry) {
        if (!actionReady(entry) || deleteProcess.running)
            return;
        deletingEntryKey = entry.key;
        deleteViewportY = clipboardList.contentY;
        deleteProcess.exec([backend, "delete", entry.key]);
    }

    function finishDelete(exitCode) {
        const deletedKey = deletingEntryKey;
        const savedY = deleteViewportY;
        deletingEntryKey = "";
        deleteViewportY = 0;

        if (exitCode !== 0 || deletedKey.length === 0)
            return;

        entries = ClipboardLoadState.removeRecord(entries, deletedKey);
        incomingEntries = ClipboardLoadState.removeRecord(incomingEntries, deletedKey);
        deletedDuringRefresh = Object.assign({}, deletedDuringRefresh, { [deletedKey]: true });
        thumbnailQueue = thumbnailQueue.filter(key => key !== deletedKey);
        const nextKnown = Object.assign({}, thumbnailKnown);
        delete nextKnown[deletedKey];
        thumbnailKnown = nextKnown;
        if (!clipboardWindowVisible())
            return;

        Qt.callLater(() => {
            const minY = clipboardList.originY;
            const maxY = Math.max(minY,
                minY + clipboardList.contentHeight - clipboardList.height);
            clipboardList.contentY = Math.max(minY, Math.min(maxY, savedY));

            if (clipboardList.count === 0)
                clipboardList.currentIndex = -1;
            else if (clipboardList.currentIndex < 0)
                clipboardList.currentIndex = 0;
            else if (clipboardList.currentIndex >= clipboardList.count)
                clipboardList.currentIndex = clipboardList.count - 1;

            search.forceActiveFocus();
        });
    }

    function openDetail(entry) {
        if (!actionReady(entry) || entry.binary)
            return;
        detailEntry = entry;
        detailText = "";
        detailError = "";
        detailLoading = true;
        detailOpen = true;
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        if (detailProcess.running) {
            // Issue #100: never overlap decodes on the shared process.
            // Invalidate the running entry's late output and queue this
            // entry; it starts when the running decode exits, so its
            // content is the only one that can apply to this view.
            detailSession += 1;
            detailPendingEntry = entry;
            return;
        }
        detailPendingEntry = null;
        detailSession += 1;
        detailProcessSession = detailSession;
        detailProcess.exec([backend, "decode", entry.key]);
    }

    function closeDetail() {
        detailOpen = false;
        detailEntry = null;
        detailText = "";
        detailError = "";
        detailLoading = false;
        // Issue #100: stop and invalidate any in-flight or queued decode:
        // late stdout must not repopulate detailText after the user closed
        // the detail view.
        detailPendingEntry = null;
        detailSession += 1;
        if (detailProcess.running)
            detailProcess.running = false;
        if (clipboardWindow.visible)
            Qt.callLater(() => search.forceActiveFocus());
    }

    function fuzzyScore(haystack, query) {
        if (query.length === 0)
            return 0;
        const exact = haystack.indexOf(query);
        if (exact >= 0)
            return 5000 - exact * 4 + (exact === 0 ? 1000 : 0);

        let score = 0;
        let at = 0;
        let previous = -2;
        for (let i = 0; i < query.length; ++i) {
            const found = haystack.indexOf(query[i], at);
            if (found < 0)
                return -1;
            score += 20;
            if (found === previous + 1)
                score += 35;
            if (found === 0 || " -_./".indexOf(haystack[found - 1]) >= 0)
                score += 45;
            score -= Math.min(20, found - at);
            previous = found;
            at = found + 1;
        }
        return score - Math.min(200, haystack.length);
    }

    function filteredEntries() {
        const query = search.text.trim().toLowerCase();
        const useGlob = query.indexOf("*") >= 0;
        const scored = entries.map(entry => {
            const label = String(entry.label || "").toLowerCase();
            return {
                entry: entry,
                score: useGlob
                    ? (ClipboardLoadState.globMatch(label, query) ? 0 : -1)
                    : fuzzyScore(label, query)
            };
        }).filter(item => item.score >= 0);

        if (query.length > 0 && !useGlob)
            scored.sort((a, b) => b.score - a.score);
        return scored.map(item => item.entry);
    }

    function beginListLoad() {
        const transition = ClipboardLoadState.requestListLoad(
            listProcess.running, listStopping);
        listRestartPending = transition.restartPending;

        if (transition.stopNow) {
            listStopping = true;
            listProcess.running = false;
        }
        if (transition.startNow)
            startListLoadNow();
    }

    function startListLoadNow() {
        if (!clipboardWindow.visible) {
            listLoading = false;
            listRestartPending = false;
            return;
        }

        if (thumbnailProcess.running && !thumbnailStopping) {
            thumbnailStopping = true;
            thumbnailProcess.running = false;
        }

        incomingEntries = [];
        retainingSnapshot = entries.length > 0;
        legacySnapshotValid = false;
        deletedDuringRefresh = ({});
        clipboardPublishBatch.stop();
        listError = "";
        listLoading = true;
        listStopping = false;
        listRestartPending = false;
        thumbnailQueue = [];
        thumbnailKnown = ({});
        activeThumbnailKey = "";
        activeThumbnailPath = "";
        if (!retainingSnapshot)
            clipboardList.currentIndex = -1;
        listProcess.running = true;
    }

    function finishListProcess(exitCode) {
        const wasStopping = listStopping;
        const transition = ClipboardLoadState.finishListLoad(
            listRestartPending, clipboardWindow.visible);
        listStopping = false;
        listRestartPending = false;
        listLoading = transition.keepLoading
            || (wasStopping && clipboardWindow.visible && clipboardListRefresh.running);
        clipboardPublishBatch.stop();

        if (transition.startNext) {
            Qt.callLater(() => root.startListLoadNow());
            return;
        }
        if (wasStopping || !clipboardWindow.visible)
            return;
        if (exitCode === 0 || (!retainingSnapshot && incomingEntries.length > 0))
            publishIncoming();
        legacySnapshotValid = exitCode === 0;
        if (exitCode !== 0 && listError.length === 0)
            listError = "Clipboard history could not be loaded";
        Qt.callLater(() => root.queueVisibleThumbnails());
    }

    function publishIncoming() {
        const nextEntries = ClipboardLoadState.reconcileSnapshot(entries, incomingEntries);
        if (nextEntries === entries)
            return;
        const firstEntry = entries.length === 0 && nextEntries.length > 0;
        const preserveSelection = pointerSelectionActive || clipboardList.currentIndex > 0;
        const selected = preserveSelection ? filteredEntries()[clipboardList.currentIndex] : null;
        entries = nextEntries;
        if (firstEntry) {
            clipboardList.currentIndex = 0;
            Qt.callLater(() => clipboardList.positionViewAtBeginning());
        } else {
            const visibleEntries = filteredEntries();
            const selectedIndex = selected
                ? visibleEntries.findIndex(entry => entry.key === selected.key) : -1;
            clipboardList.currentIndex = selectedIndex >= 0 ? selectedIndex
                : (visibleEntries.length > 0 ? 0 : -1);
        }
        Qt.callLater(() => root.queueVisibleThumbnails());
    }

    function appendClipboardRecord(line) {
        if (listStopping || !clipboardWindow.visible)
            return;
        const record = ClipboardLoadState.parseRecord(line);
        if (!record) {
            // Never print clipboard content to the shell log.
            console.warn("Awtarchy clipboard record parse failed");
            return;
        }
        if (deletedDuringRefresh[record.key] === true)
            return;
        incomingEntries = incomingEntries.concat([record]);
        if (retainingSnapshot)
            return;
        if (entries.length === 0)
            publishIncoming();
        else if (!clipboardPublishBatch.running)
            clipboardPublishBatch.start();
    }

    function queueVisibleThumbnails() {
        if (!clipboardWindow.visible)
            return;
        for (const item of clipboardList.contentItem.children) {
            if (item.visible && typeof item.queueThumbnailIfNeeded === "function")
                item.queueThumbnailIfNeeded();
        }
    }

    function queueThumbnail(key) {
        if (!clipboardWindow.visible || (!ClipboardLoadState.stableKey(key)
                && (!legacySnapshotValid || listLoading)))
            return;
        const nextState = ClipboardLoadState.enqueueThumbnail(
            thumbnailQueue, thumbnailKnown, key);
        thumbnailQueue = nextState.queue;
        thumbnailKnown = nextState.known;
        runNextThumbnail();
    }

    function runNextThumbnail() {
        if (thumbnailProcess.running || thumbnailStopping
                || thumbnailQueue.length === 0
                || !clipboardWindow.visible)
            return;

        const key = thumbnailQueue[0];
        thumbnailQueue = thumbnailQueue.slice(1);
        if (!entries.some(entry => entry.key === key)) {
            Qt.callLater(() => root.runNextThumbnail());
            return;
        }
        activeThumbnailKey = key;
        activeThumbnailPath = "";
        thumbnailProcess.exec(
            [root.backend, "thumb", root.activeThumbnailKey]);
    }

    IpcHandler {
        target: "clipboard"
        readonly property int diagnosticEntryCount: root.entries.length
        readonly property bool diagnosticFirstRowReady: clipboardWindow.visible
            && panel.opacity >= 0.99
            && clipboardList.count > 0
            && clipboardList.currentItem !== null
            && clipboardList.currentItem.visible
        readonly property int diagnosticThumbnailCandidateCount: Object.keys(root.thumbnailKnown).length
        readonly property int diagnosticThumbnailReadyCount: root.entries.filter(entry =>
            entry && entry.thumb && String(entry.thumb).length > 0).length
        readonly property bool diagnosticListLoading: root.listLoading
        function toggle(): void { root.toggleFocused(); }
        function open(): void { root.openFocused(); }
        function close(): void { root.close(); }
    }

    Process {
        id: prepareProcess
        onExited: (exitCode, exitStatus) => root.finishPreparedOpen(exitCode, false)
    }

    Process {
        id: prewarmProcess
        onExited: (exitCode, exitStatus) => root.finishPrewarm(exitCode)
    }

    Timer {
        id: clipboardStartupPrewarm
        interval: 1300
        repeat: false
        running: true
        onTriggered: {
            root.prewarmEnabled = true;
            root.prewarmFocused();
        }
    }

    Timer {
        id: clipboardPrewarmRefresh
        interval: 220
        repeat: false
        onTriggered: root.prewarmFocused()
    }

    Timer {
        id: clipboardListRefresh
        interval: 120
        repeat: false
        onTriggered: {
            if (clipboardWindow.visible)
                root.beginListLoad();
        }
    }

    Timer {
        id: clipboardPublishBatch
        interval: 16
        repeat: false
        onTriggered: {
            if (clipboardWindow.visible && !root.listStopping && !root.retainingSnapshot)
                root.publishIncoming();
        }
    }

    Connections {
        target: BarState
        function onRevisionChanged() {
            if (root.prewarmEnabled && !clipboardWindow.visible && !root.openPreparing)
                clipboardPrewarmRefresh.restart();
        }
    }

    Connections {
        target: Hyprland
        function onRawEvent(event) {
            if (!root.prewarmEnabled || !event || clipboardWindow.visible || root.openPreparing)
                return;
            if (event.name === "focusedmon" || event.name === "focusedmonv2")
                clipboardPrewarmRefresh.restart();
        }
    }

    Process {
        id: listProcess
        command: [root.backend, "list"]
        stdout: SplitParser {
            onRead: line => root.appendClipboardRecord(line)
        }
        stderr: StdioCollector {
            onStreamFinished: {
                const detail = text.trim();
                if (detail.length > 0)
                    root.listError = detail.split("\n")[0];
            }
        }
        onExited: (exitCode, exitStatus) => root.finishListProcess(exitCode)
    }

    Process {
        id: thumbnailProcess
        stdout: StdioCollector {
            onStreamFinished: root.activeThumbnailPath = text.trim()
        }
        onExited: (exitCode, exitStatus) => {
            const wasStopping = root.thumbnailStopping;
            root.thumbnailStopping = false;
            if (!wasStopping && exitCode === 0 && root.activeThumbnailPath.length > 0) {
                root.entries = ClipboardLoadState.updateThumbnail(
                    root.entries, root.activeThumbnailKey, root.activeThumbnailPath);
                root.incomingEntries = ClipboardLoadState.updateThumbnail(
                    root.incomingEntries, root.activeThumbnailKey, root.activeThumbnailPath);
            }
            root.activeThumbnailKey = "";
            root.activeThumbnailPath = "";
            Qt.callLater(() => root.runNextThumbnail());
        }
    }

    Process {
        id: detailProcess
        stdout: StdioCollector {
            onStreamFinished: {
                if (root.detailProcessSession !== root.detailSession)
                    return;
                root.detailText = text;
                root.detailLoading = false;
                if (root.detailOpen)
                    Qt.callLater(() => detailTextArea.forceActiveFocus());
            }
        }
        stderr: StdioCollector {
            onStreamFinished: {
                if (root.detailProcessSession !== root.detailSession)
                    return;
                const errorText = text.trim();
                if (errorText.length > 0)
                    root.detailError = errorText.split("\n")[0];
            }
        }
        onExited: {
            if (root.detailProcessSession !== root.detailSession) {
                // Issue #100: the exited decode belonged to an invalidated
                // session (replaced or dismissed). Start the newest queued
                // entry while the view is still open so its content is the
                // only one that can apply.
                if (root.detailPendingEntry && root.detailOpen) {
                    const pending = root.detailPendingEntry;
                    root.detailPendingEntry = null;
                    root.detailSession += 1;
                    root.detailProcessSession = root.detailSession;
                    root.detailProcess.exec([backend, "decode", pending.key]);
                }
                return;
            }
            if (root.detailLoading)
                root.detailLoading = false;
            if (root.detailOpen && root.detailText.length === 0 && root.detailError.length === 0)
                root.detailError = "Clipboard text is empty or unavailable";
        }
    }

    Process {
        id: selectProcess
        onExited: (exitCode, exitStatus) => root.finishSelection(exitCode, exitStatus)
    }

    Process {
        id: deleteProcess
        onExited: (exitCode, exitStatus) => root.finishDelete(exitCode)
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
            if (!clipboardWindow.visible)
                return;
            clipboardWindow.visible = false;
            Qt.callLater(() => {
                clipboardWindow.visible = true;
                root.positionWindow();
                if (root.detailOpen)
                    detailTextArea.forceActiveFocus();
                else
                    search.forceActiveFocus();
            });
        }
    }

    Connections {
        target: FlyoutManager
        function onCloseRequested(exceptSurface) {
            if (exceptSurface !== "clipboard"
                && (clipboardWindow.visible || root.openPreparing))
                root.close();
        }
    }


    FloatingWindow {
        id: clipboardWindow
        visible: false
        title: "Awtarchy Clipboard History"
        color: "transparent"
        surfaceFormat.opaque: false
        implicitWidth: root.configuredPanelWidth
        implicitHeight: root.configuredPanelHeight
        minimumSize: Qt.size(root.minimumPanelWidth, root.minimumPanelHeight)
        maximumSize: Qt.size(root.maximumPanelWidth, root.maximumPanelHeight)

        onClosed: root.close()
        onVisibleChanged: {
            if (visible) {
                root.resetPointerTracking();
                Qt.callLater(() => {
                    root.positionWindow();
                    if (root.detailOpen)
                        detailTextArea.forceActiveFocus();
                    else
                        search.forceActiveFocus();
                });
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
            radius: 0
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
                    Layout.preferredHeight: 38
                    color: Theme.active
                    border.width: 0

                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: 10
                        anchors.rightMargin: 10
                        spacing: 8

                        Text {
                            text: "Clipboard"
                            color: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.max(10, Math.round(14 * root.effectiveTextScale / 100))
                            font.weight: Font.Medium
                        }

                        TextInput {
                            id: search
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            visible: !root.detailOpen
                            enabled: visible
                            color: Theme.foreground
                            selectionColor: Theme.focus
                            selectedTextColor: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.max(10, Math.round(14 * root.effectiveTextScale / 100))
                            font.weight: Font.Medium
                            verticalAlignment: TextInput.AlignVCenter
                            clip: true

                            Keys.onPressed: event => {
                                if (event.key === Qt.Key_Escape) {
                                    root.close();
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Down && clipboardList.count > 0) {
                                    root.resetPointerTracking();
                                    clipboardList.currentIndex = root.bottomEdgeLayout
                                        ? Math.max(0, clipboardList.currentIndex - 1)
                                        : Math.min(clipboardList.count - 1, clipboardList.currentIndex + 1);
                                    clipboardList.positionViewAtIndex(clipboardList.currentIndex, ListView.Contain);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Up && clipboardList.count > 0) {
                                    root.resetPointerTracking();
                                    clipboardList.currentIndex = root.bottomEdgeLayout
                                        ? Math.min(clipboardList.count - 1, clipboardList.currentIndex + 1)
                                        : Math.max(0, clipboardList.currentIndex - 1);
                                    clipboardList.positionViewAtIndex(clipboardList.currentIndex, ListView.Contain);
                                    event.accepted = true;
                                } else if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
                                    const values = root.filteredEntries();
                                    if (clipboardList.currentIndex >= 0 && clipboardList.currentIndex < values.length)
                                        root.choose(values[clipboardList.currentIndex]);
                                    event.accepted = true;
                                }
                            }

                            onTextChanged: {
                                root.resetPointerTracking();
                                clipboardList.currentIndex = 0;
                                Qt.callLater(() => clipboardList.positionViewAtBeginning());
                            }
                        }

                        Item {
                            Layout.fillWidth: true
                            visible: root.detailOpen
                        }

                        Text {
                            text: root.selectionMessage || "SUPER+C"
                            visible: root.selectionMessage.length > 0
                                || (BarState.standardShortcutMode && parent.width >= 230)
                            color: root.selectionMessage.startsWith("Copy failed") ? Theme.urgent : Theme.muted
                            font.family: Theme.fontFamily
                            font.pixelSize: 8
                        }

                        Rectangle {
                            Layout.preferredWidth: 30
                            Layout.preferredHeight: 26
                            color: root.settingsDirty
                                ? (saveMouse.containsMouse ? Theme.focus : Theme.subtleHover)
                                : "transparent"
                            opacity: root.settingsDirty ? 1 : 0.45
                            border.width: 1
                            border.color: root.settingsDirty ? Theme.focus : Theme.muted

                            Text {
                                anchors.centerIn: parent
                                text: ""
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: 13
                            }

                            MouseArea {
                                id: saveMouse
                                anchors.fill: parent
                                enabled: root.settingsDirty
                                hoverEnabled: enabled
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: root.saveDisplaySettings()
                            }
                        }

                        CaptureEyeButton {
                            captureAllowed: root.captureAllowed
                            textSize: Math.max(11, Math.round(13 * root.effectiveIconScale / 100))
                            onClicked: root.toggleCaptureAllowed()
                        }

                        Rectangle {
                            Layout.preferredWidth: 28
                            Layout.preferredHeight: 26
                            color: root.settingsOpen ? Theme.focus
                                : (settingsMouse.containsMouse ? Theme.subtleHover : "transparent")
                            border.width: 1
                            border.color: root.settingsOpen ? Theme.focus : Theme.muted
                            radius: 0

                            Text {
                                anchors.centerIn: parent
                                text: ""
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: 13
                            }

                            MouseArea {
                                id: settingsMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.toggleSettings()
                            }
                        }

                        Rectangle {
                            Layout.preferredWidth: 28
                            Layout.preferredHeight: 26
                            color: closeMouse.containsMouse ? Theme.focus : "transparent"
                            border.width: 1
                            border.color: closeMouse.containsMouse ? Theme.focus : Theme.muted
                            radius: 0

                            Text {
                                anchors.centerIn: parent
                                text: "×"
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: 15
                            }

                            MouseArea {
                                id: closeMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: root.close()
                            }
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
                        surfaceLabel: "Clipboard"
                        monitorName: root.activeMonitorName
                        panelWidth: root.livePanelWidth
                        panelHeight: root.livePanelHeight
                        minimumWidth: root.minimumPanelWidth
                        maximumWidth: root.maximumPanelWidth
                        minimumHeight: root.minimumPanelHeight
                        maximumHeight: root.maximumPanelHeight
                        textScale: root.effectiveTextScale
                        iconScale: root.effectiveIconScale
                        captureAllowed: root.captureAllowed
                        message: root.settingsMessage
                        otherMonitorNames: root.otherMonitorNames()

                        onResetRequested: root.resetDisplaySettings()
                        onWidthAdjustmentRequested: delta => root.adjustPanelWidth(delta)
                        onHeightAdjustmentRequested: delta => root.adjustPanelHeight(delta)
                        onTextScaleAdjustmentRequested: delta => root.adjustTextScale(delta)
                        onIconScaleAdjustmentRequested: delta => root.adjustIconScale(delta)
                        onCaptureToggleRequested: root.toggleCaptureAllowed()
                        onCopyRequested: monitorNames => root.copyDisplaySettings(monitorNames)
                    }
                }

                Item {
                    id: clipboardContent
                    Layout.row: root.bottomEdgeLayout ? 0 : 2
                    Layout.fillWidth: true
                    Layout.fillHeight: true

                    ListView {
                        id: clipboardList
                        anchors.fill: parent
                        visible: !root.detailOpen
                    model: ScriptModel {
                        objectProp: "key"
                        values: root.filteredEntries()
                    }
                    clip: true
                    currentIndex: count > 0 ? 0 : -1
                    boundsBehavior: Flickable.StopAtBounds
                    reuseItems: true
                    cacheBuffer: 0
                    verticalLayoutDirection: root.bottomEdgeLayout
                        ? ListView.BottomToTop : ListView.TopToBottom

                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        width: ListView.view.width
                        readonly property bool binaryRow: Boolean(modelData && modelData.binary)
                        readonly property string thumbnailPath: modelData && modelData.thumb
                            ? String(modelData.thumb) : ""
                        readonly property bool hasThumbnail: thumbnailPath.length > 0
                        readonly property string previewLabel: modelData
                            ? String(modelData.label || "").replace(/[\r\n]+/g, " ") : ""
                        readonly property int thumbnailSize: Math.max(48,
                            Math.min(160, Math.round(96 * root.effectiveIconScale / 100)))
                        readonly property color previewBackground: ListView.isCurrentItem
                            ? Theme.focus
                            : (root.pointerSelectionActive
                                && (rowMouse.containsMouse || viewMouse.containsMouse
                                    || deleteMouse.containsMouse)
                                ? Theme.subtleHover : Theme.popupBackground)
                        // Reserve thumbnail geometry before lazy decoding so
                        // newly arriving image pixels cannot move other rows.
                        height: binaryRow
                            ? thumbnailSize + 20
                            : Math.max(40, Math.round(44 * root.effectiveTextScale / 100))
                        color: previewBackground

                        function queueThumbnailIfNeeded() {
                            if (binaryRow && thumbnailPath.length === 0)
                                root.queueThumbnail(modelData.key);
                        }

                        Component.onCompleted: queueThumbnailIfNeeded()
                        onModelDataChanged: queueThumbnailIfNeeded()
                        ListView.onReused: queueThumbnailIfNeeded()

                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 10
                            anchors.rightMargin: (clipboardScrollBar.visible ? 20 : 10)
                                + (deleteButton.visible ? 36 : 0)
                                + (viewButton.visible ? 36 : 0)
                            spacing: 12

                            Item {
                                visible: row.binaryRow
                                Layout.preferredWidth: row.binaryRow ? row.thumbnailSize : 0
                                Layout.preferredHeight: row.binaryRow ? row.thumbnailSize : 0

                                Text {
                                    anchors.centerIn: parent
                                    visible: thumbnailImage.status !== Image.Ready
                                    text: ""
                                    color: Theme.muted
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(12, Math.round(18 * root.effectiveIconScale / 100))
                                }

                                Image {
                                    id: thumbnailImage
                                    anchors.fill: parent
                                    source: row.hasThumbnail ? "file://" + row.thumbnailPath : ""
                                    fillMode: Image.PreserveAspectFit
                                    asynchronous: true
                                    cache: true
                                }
                            }

                            Text {
                                id: previewText
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignVCenter
                                text: row.previewLabel
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.max(8, Math.round(14 * root.effectiveTextScale / 100))
                                wrapMode: Text.NoWrap
                                elide: Text.ElideNone
                                clip: true
                            }
                        }

                        Rectangle {
                            id: previewFade
                            visible: Boolean(row.modelData)
                                && row.modelData.binary === false
                                && previewText.contentWidth > previewText.width + 1
                            anchors.top: parent.top
                            anchors.bottom: parent.bottom
                            anchors.right: parent.right
                            anchors.rightMargin: (clipboardScrollBar.visible ? 20 : 10)
                                + (deleteButton.visible ? 36 : 0)
                                + (viewButton.visible ? 36 : 0)
                            width: Math.min(56, Math.max(32, row.width * 0.08))
                            z: 8
                            gradient: Gradient {
                                orientation: Gradient.Horizontal
                                GradientStop {
                                    position: 0.0
                                    color: Qt.rgba(row.previewBackground.r,
                                        row.previewBackground.g,
                                        row.previewBackground.b, 0)
                                }
                                GradientStop {
                                    position: 1.0
                                    color: row.previewBackground
                                }
                            }
                        }

                        MouseArea {
                            id: rowMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            onPositionChanged: mouse => root.selectOnPointerMotion(row, mouse)
                            onClicked: root.choose(row.modelData)
                            onWheel: wheel => {
                                const minY = clipboardList.originY;
                                const maxY = Math.max(minY,
                                    minY + clipboardList.contentHeight - clipboardList.height);
                                clipboardList.contentY = Math.max(minY,
                                    Math.min(maxY, clipboardList.contentY - wheel.angleDelta.y));
                                wheel.accepted = true;
                            }
                        }

                        Rectangle {
                            id: viewButton
                            visible: Boolean(row.modelData)
                                && row.modelData.binary === false
                                && root.pointerSelectionActive
                                && (rowMouse.containsMouse || viewMouse.containsMouse
                                    || deleteMouse.containsMouse)
                            width: 28
                            height: 28
                            anchors.right: parent.right
                            anchors.rightMargin: (clipboardScrollBar.visible ? 18 : 7) + 36
                            anchors.verticalCenter: parent.verticalCenter
                            color: viewMouse.containsMouse ? Theme.focus : Theme.active
                            border.width: 1
                            border.color: Theme.focus
                            z: 20

                            Text {
                                anchors.centerIn: parent
                                text: ""
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.max(9,
                                    Math.round(12 * root.effectiveIconScale / 100))
                            }

                            MouseArea {
                                id: viewMouse
                                anchors.fill: parent
                                hoverEnabled: true
                                cursorShape: Qt.PointingHandCursor
                                onClicked: mouse => {
                                    root.openDetail(row.modelData);
                                    mouse.accepted = true;
                                }
                            }
                        }

                        Rectangle {
                            id: deleteButton
                            visible: Boolean(row.modelData)
                                && root.pointerSelectionActive
                                && (rowMouse.containsMouse || viewMouse.containsMouse
                                    || deleteMouse.containsMouse)
                            width: 28
                            height: 28
                            anchors.right: parent.right
                            anchors.rightMargin: clipboardScrollBar.visible ? 18 : 7
                            anchors.verticalCenter: parent.verticalCenter
                            color: deleteMouse.containsMouse ? Theme.urgent : Theme.active
                            border.width: 1
                            border.color: deleteMouse.containsMouse ? Theme.urgent : Theme.focus
                            z: 21

                            Text {
                                anchors.centerIn: parent
                                text: "×"
                                color: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.max(11,
                                    Math.round(14 * root.effectiveIconScale / 100))
                            }

                            MouseArea {
                                id: deleteMouse
                                anchors.fill: parent
                                enabled: !deleteProcess.running
                                hoverEnabled: true
                                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
                                onClicked: mouse => {
                                    root.deleteEntry(row.modelData);
                                    mouse.accepted = true;
                                }
                            }
                        }
                    }

                    ListScrollBar {
                        id: clipboardScrollBar
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        flickable: clipboardList
                        z: 10
                    }
                }

                    Item {
                        id: clipboardStatus
                        anchors.fill: parent
                        visible: !root.detailOpen
                            && (root.entries.length === 0 || clipboardList.count === 0)
                    z: 12

                    Text {
                        id: loadingLabel
                        anchors.centerIn: parent
                        visible: root.listLoading && root.entries.length === 0
                        text: "Loading clipboard history…"
                        color: Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.max(9,
                            Math.round(12 * root.effectiveTextScale / 100))

                    }

                    Text {
                        anchors.centerIn: parent
                        visible: !root.listLoading && root.entries.length === 0
                        text: root.listError.length > 0
                            ? root.listError : "Clipboard history is empty"
                        color: root.listError.length > 0 ? Theme.urgent : Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.max(9,
                            Math.round(12 * root.effectiveTextScale / 100))
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap
                        width: Math.max(1, parent.width - 40)
                    }

                    Text {
                        anchors.centerIn: parent
                        visible: !root.listLoading && root.entries.length > 0
                            && clipboardList.count === 0
                        text: "No clipboard matches"
                        color: Theme.muted
                        font.family: Theme.fontFamily
                        font.pixelSize: Math.max(9,
                            Math.round(12 * root.effectiveTextScale / 100))
                        horizontalAlignment: Text.AlignHCenter
                    }
                }

                    Item {
                        id: clipboardDetail
                        anchors.fill: parent
                        visible: root.detailOpen

                    GridLayout {
                        anchors.fill: parent
                        columns: 1
                        rowSpacing: 0
                        columnSpacing: 0

                        Rectangle {
                            Layout.row: root.bottomEdgeLayout ? 2 : 0
                            Layout.fillWidth: true
                            Layout.preferredHeight: 36
                            color: Theme.popupButton
                            border.width: 0

                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: 8
                                anchors.rightMargin: 8
                                spacing: 6

                                SettingsButton {
                                    label: "← Back"
                                    textSize: Math.max(9,
                                        Math.round(10 * root.effectiveTextScale / 100))
                                    onClicked: root.closeDetail()
                                }

                                Text {
                                    Layout.fillWidth: true
                                    text: root.detailLoading
                                        ? "Loading full clipboard text…" : "Full clipboard text"
                                    color: Theme.foreground
                                    font.family: Theme.fontFamily
                                    font.pixelSize: Math.max(9,
                                        Math.round(11 * root.effectiveTextScale / 100))
                                    font.weight: Font.Medium
                                    elide: Text.ElideRight
                                }

                                SettingsButton {
                                    label: "Select All"
                                    available: !root.detailLoading && root.detailText.length > 0
                                    textSize: Math.max(9,
                                        Math.round(10 * root.effectiveTextScale / 100))
                                    onClicked: detailTextArea.selectAll()
                                }

                                SettingsButton {
                                    label: "Copy Selected"
                                    available: !root.detailLoading
                                        && detailTextArea.selectionStart !== detailTextArea.selectionEnd
                                    textSize: Math.max(9,
                                        Math.round(10 * root.effectiveTextScale / 100))
                                    onClicked: detailTextArea.copy()
                                }
                            }
                        }

                        Text {
                            Layout.row: 1
                            Layout.fillWidth: true
                            Layout.leftMargin: 10
                            Layout.rightMargin: 10
                            Layout.topMargin: 6
                            Layout.bottomMargin: 6
                            text: "Select text with the mouse · Ctrl+C or Copy Selected"
                            color: Theme.muted
                            font.family: Theme.fontFamily
                            font.pixelSize: Math.max(8,
                                Math.round(9 * root.effectiveTextScale / 100))
                            elide: Text.ElideRight
                        }

                        Flickable {
                            id: detailFlick
                            Layout.row: root.bottomEdgeLayout ? 0 : 2
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            contentWidth: width
                            contentHeight: Math.max(height, detailTextArea.height + 20)
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds

                            TextEdit {
                                id: detailTextArea
                                x: 10
                                y: 10
                                width: Math.max(1, detailFlick.width
                                    - (detailScrollBar.visible ? 34 : 20))
                                height: Math.max(detailFlick.height - 20, contentHeight)
                                text: root.detailText
                                readOnly: true
                                selectByMouse: true
                                persistentSelection: true
                                textFormat: TextEdit.PlainText
                                wrapMode: TextEdit.Wrap
                                color: Theme.foreground
                                selectionColor: Theme.focus
                                selectedTextColor: Theme.foreground
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.max(9,
                                    Math.round(13 * root.effectiveTextScale / 100))

                                Keys.onPressed: event => {
                                    if ((event.modifiers & Qt.ControlModifier)
                                        && event.key === Qt.Key_C) {
                                        copy();
                                        event.accepted = true;
                                    } else if (event.key === Qt.Key_Escape) {
                                        root.closeDetail();
                                        event.accepted = true;
                                    }
                                }
                            }

                            Text {
                                anchors.centerIn: parent
                                visible: root.detailLoading
                                    || root.detailError.length > 0
                                    || (!root.detailLoading && root.detailText.length === 0)
                                text: root.detailLoading ? "Loading…"
                                    : (root.detailError.length > 0
                                        ? root.detailError : "Clipboard text is empty")
                                color: Theme.muted
                                font.family: Theme.fontFamily
                                font.pixelSize: Math.max(9,
                                    Math.round(11 * root.effectiveTextScale / 100))
                                horizontalAlignment: Text.AlignHCenter
                            }

                            ListScrollBar {
                                id: detailScrollBar
                                anchors.top: parent.top
                                anchors.bottom: parent.bottom
                                anchors.right: parent.right
                                flickable: detailFlick
                                z: 10
                            }
                        }
                    }
                }
                }
            }
        }
    }
}
