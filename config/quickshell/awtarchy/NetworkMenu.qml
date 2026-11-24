pragma Singleton
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import Quickshell.Networking
import "FlyoutEdgeLayout.js" as FlyoutEdgeLayout

Singleton {
    id: root

    property string placement: "center"
    readonly property bool bottomEdgeLayout: FlyoutEdgeLayout.isBottom(placement)
    property var pendingWifiNetwork: null
    property string wifiPassword: ""
    property string actionMessage: ""
    property string vpnPrivacyError: ""
    // The optional compositor renderers override this at build time.
    readonly property bool vpnLayerCaptureSupported: true
    property bool settingsOpen: false
    property bool vpnOpen: false
    property bool vpnPrivacyOpening: false
    property bool vpnPrivacyUnlockPending: false
    property string vpnPrivacyAction: ""
    property int panelWidthOverride: -1
    property int panelHeightOverride: -1
    property int textScaleOverride: -1
    property int iconScaleOverride: -1
    property int captureAllowedOverride: -1
    property bool privacyRemapPending: false
    property string settingsMessage: ""
    property var savedView: ({
        width: BarState.defaultNetworkWidth,
        height: BarState.defaultNetworkHeight,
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
    readonly property int panelFadeDuration: 140
    property var flyoutScreen: null

    readonly property var wifiDevices: devicesOfType(DeviceType.Wifi)
    readonly property var wiredDevices: devicesOfType(DeviceType.Wired)
    readonly property var primaryWifiDevice: wifiDevices.length > 0 ? wifiDevices[0] : null
    readonly property var connectedWifiNetworks: wifiNetworks().filter(network => network.connected)
    readonly property var connectedWiredDevices: wiredDevices.filter(device => device && device.network && device.network.connected)
    readonly property bool wifiPresent: wifiDevices.length > 0
    readonly property bool wiredPresent: wiredDevices.length > 0
    readonly property bool available: wifiPresent || wiredPresent
    readonly property bool wifiConnected: connectedWifiNetworks.length > 0
    readonly property bool wiredConnected: connectedWiredDevices.length > 0
    readonly property string barLabel: buildBarLabel()
    readonly property string verticalBarLabel: buildVerticalBarLabel()
    readonly property string barTooltip: buildBarTooltip()
    readonly property color barForeground: wifiConnected || wiredConnected
        ? Theme.foreground : Theme.muted
    readonly property string configHome: Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config")
    readonly property string stateScript: configHome + "/hypr/scripts/quickshell_application_state.sh"
    readonly property string runtimeRulesScript: configHome + "/hypr/scripts/quickshell_runtime_rules.sh"
    readonly property string sensitiveCaptureScript: configHome + "/hypr/scripts/quickshell_sensitive_capture.sh"
    readonly property string positionScript: configHome + "/hypr/scripts/quickshell_flyout_position.sh"
    readonly property string prepareScript: configHome + "/hypr/scripts/quickshell_flyout_prepare.sh"
    readonly property var activeScreen: flyoutScreen || networkWindow.screen
    readonly property string activeMonitorName: activeScreen && activeScreen.name
        ? String(activeScreen.name) : ""
    readonly property int targetScreenWidth: activeScreen ? activeScreen.width : 1920
    readonly property int targetScreenHeight: activeScreen ? activeScreen.height : 1080
    readonly property int maximumPanelWidth: Math.max(1, targetScreenWidth - 20)
    readonly property int maximumPanelHeight: Math.max(1, targetScreenHeight - 20)
    readonly property int minimumPanelWidth: Math.min(360, maximumPanelWidth)
    readonly property int minimumPanelHeight: Math.min(360, maximumPanelHeight)
    readonly property int configuredPanelWidth: clampWidth(panelWidthOverride >= 0
        ? panelWidthOverride : BarState.networkViewFor(activeMonitorName).width)
    readonly property int configuredPanelHeight: clampHeight(panelHeightOverride >= 0
        ? panelHeightOverride : BarState.networkViewFor(activeMonitorName).height)
    readonly property int livePanelWidth: networkWindow.visible && networkWindow.width > 0
        ? clampWidth(Math.round(networkWindow.width)) : configuredPanelWidth
    readonly property int livePanelHeight: networkWindow.visible && networkWindow.height > 0
        ? clampHeight(Math.round(networkWindow.height)) : configuredPanelHeight
    readonly property int effectiveTextScale: textScaleOverride >= 0
        ? textScaleOverride : BarState.networkViewFor(activeMonitorName).textScale
    readonly property int effectiveIconScale: iconScaleOverride >= 0
        ? iconScaleOverride : BarState.networkViewFor(activeMonitorName).iconScale
    readonly property bool captureAllowed: captureAllowedOverride >= 0
        ? captureAllowedOverride === 1 : BarState.captureAllowedFor("network")
    readonly property bool settingsDirty: savedView.width !== livePanelWidth
        || savedView.height !== livePanelHeight
        || savedView.textScale !== effectiveTextScale
        || savedView.iconScale !== effectiveIconScale
        || savedView.captureAllowed !== captureAllowed

    onBottomEdgeLayoutChanged: Qt.callLater(() => alignContentToBar())

    function devicesOfType(type) {
        const devices = Networking.devices ? Networking.devices.values : [];
        return [...devices].filter(device => device && device.type === type);
    }

    function wifiNetworks() {
        const networks = [];
        for (const device of wifiDevices) {
            if (!device || !device.networks)
                continue;
            for (const network of device.networks.values) {
                if (network)
                    networks.push(network);
            }
        }
        return networks.sort((left, right) => {
            if (Boolean(left.connected) !== Boolean(right.connected))
                return left.connected ? -1 : 1;
            if (Boolean(left.known) !== Boolean(right.known))
                return left.known ? -1 : 1;
            return Number(right.signalStrength || 0) - Number(left.signalStrength || 0);
        });
    }

    function wifiSignalPercent(network) {
        return Math.max(0, Math.min(100,
            Math.round(Number(network && network.signalStrength || 0) * 100)));
    }

    function wifiSignalIcon(network) {
        const percent = wifiSignalPercent(network);
        if (percent >= 75)
            return "󰤨";
        if (percent >= 50)
            return "󰤥";
        if (percent >= 25)
            return "󰤢";
        if (percent > 0)
            return "󰤟";
        return "󰤯";
    }

    function buildBarLabel() {
        if (wifiConnected)
            return wifiSignalIcon(connectedWifiNetworks[0]);
        if (wiredConnected)
            return "󰈀";
        if (wifiPresent)
            return "󰤯";
        if (wiredPresent)
            return "󰈂";
        return "";
    }

    function buildVerticalBarLabel() {
        if (wifiConnected)
            return wifiSignalIcon(connectedWifiNetworks[0]);
        if (wiredConnected)
            return "󰈀";
        if (wifiPresent)
            return "󰤯";
        if (wiredPresent)
            return "󰈂";
        return "";
    }

    function wiredConnectionName(device) {
        if (!device)
            return "Ethernet";
        const network = device.network;
        return network && network.name ? network.name : (device.name || "Ethernet");
    }

    function toggleWiredConnection(device) {
        const network = device ? device.network : null;
        if (!network)
            return;
        if (network.connected) {
            network.disconnect();
            actionMessage = "Disconnecting " + wiredConnectionName(device) + "…";
        } else {
            network.connect();
            actionMessage = "Connecting " + wiredConnectionName(device) + "…";
        }
    }

    function buildBarTooltip() {
        const lines = [];
        for (const device of connectedWiredDevices) {
            let line = "Ethernet: " + wiredConnectionName(device);
            if (Number(device.linkSpeed || 0) > 0)
                line += " · " + device.linkSpeed + " Mb/s";
            lines.push(line);
        }
        for (const network of connectedWifiNetworks) {
            lines.push("Wi-Fi: " + (network.name || "Hidden network")
                + " · " + wifiSignalPercent(network) + "%");
        }
        if (lines.length === 0) {
            if (wifiPresent && !Networking.wifiHardwareEnabled)
                lines.push("Wi-Fi blocked by hardware switch");
            else if (wifiPresent && !Networking.wifiEnabled)
                lines.push("Wi-Fi disabled");
            if (wiredPresent)
                lines.push("Ethernet disconnected");
            if (wifiPresent && Networking.wifiEnabled)
                lines.push("Wi-Fi disconnected");
        }
        lines.push("Click: network connections");
        return lines.join("\n");
    }

    function wifiNeedsPassword(network) {
        if (!network || network.known)
            return false;
        return network.security === WifiSecurityType.WpaPsk
            || network.security === WifiSecurityType.Wpa2Psk
            || network.security === WifiSecurityType.Sae;
    }

    function wifiSecurityLabel(network) {
        if (!network)
            return "";
        if (network.security === WifiSecurityType.Open)
            return "Open";
        return WifiSecurityType.toString(network.security);
    }

    function requestWifiConnection(network) {
        if (!network)
            return;
        if (network.connected) {
            network.disconnect();
            actionMessage = "Disconnecting " + (network.name || "Wi-Fi") + "…";
            return;
        }
        if (!wifiNeedsPassword(network)) {
            network.connect();
            actionMessage = "Connecting to " + (network.name || "Wi-Fi") + "…";
            return;
        }
        pendingWifiNetwork = network;
        wifiPassword = "";
        actionMessage = "Password required for " + (network.name || "Wi-Fi");
        Qt.callLater(() => wifiPasswordInput.forceActiveFocus());
    }

    function connectPendingWifi() {
        if (!pendingWifiNetwork || wifiPassword.length === 0)
            return;
        const network = pendingWifiNetwork;
        network.connectWithPsk(wifiPassword);
        actionMessage = "Connecting to " + (network.name || "Wi-Fi") + "…";
        wifiPassword = "";
        pendingWifiNetwork = null;
    }

    function cancelWifiPassword() {
        wifiPassword = "";
        pendingWifiNetwork = null;
    }

    function setWifiScanning(enabled) {
        for (const device of wifiDevices) {
            if (device)
                device.scannerEnabled = Boolean(enabled) && Networking.wifiEnabled;
        }
    }

    function wifiScanning() {
        return wifiDevices.some(device => device && device.scannerEnabled);
    }

    function toggleWifi() {
        if (!wifiPresent || !Networking.wifiHardwareEnabled)
            return;
        Networking.wifiEnabled = !Networking.wifiEnabled;
        if (Networking.wifiEnabled)
            setWifiScanning(true);
        else {
            setWifiScanning(false);
            cancelWifiPassword();
        }
        actionMessage = Networking.wifiEnabled ? "Wi-Fi enabled" : "Wi-Fi disabled";
    }

    function toggleWifiScanning() {
        if (!wifiPresent || !Networking.wifiEnabled)
            return;
        setWifiScanning(!wifiScanning());
        actionMessage = wifiScanning() ? "Scanning for Wi-Fi networks…" : "Wi-Fi scan stopped";
    }

    function focusedScreen() {
        const name = Hyprland.focusedMonitor ? Hyprland.focusedMonitor.name : "";
        const matches = Quickshell.screens.filter(screen => screen.name === name);
        return matches.length > 0 ? matches[0]
            : (Quickshell.screens.length > 0 ? Quickshell.screens[0] : null);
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
        if (networkWindow.visible && activeMonitorName.length > 0) {
            Quickshell.execDetached([
                positionScript, "network", activeMonitorName, placement, "resize",
                String(panelWidthOverride), String(panelHeightOverride)
            ]);
        }
    }

    function positionWindow() {
        if (!networkWindow.visible || activeMonitorName.length === 0)
            return;
        Quickshell.execDetached([
            positionScript, "network", activeMonitorName, placement, "spawn"
        ]);
    }

    function preparationForScreen(targetScreen) {
        if (!targetScreen)
            return null;
        const targetPlacement = placementForScreen(targetScreen);
        const view = BarState.networkViewFor(targetScreen.name);
        const screenWidth = Math.max(1, Math.round(Number(targetScreen.width) || 1920));
        const screenHeight = Math.max(1, Math.round(Number(targetScreen.height) || 1080));
        const maxWidth = Math.max(1, screenWidth - 20);
        const maxHeight = Math.max(1, screenHeight - 20);
        const width = Math.max(Math.min(360, maxWidth),
            Math.min(maxWidth, Math.round(Number(view.width) || BarState.defaultNetworkWidth)));
        const height = Math.max(Math.min(360, maxHeight),
            Math.min(maxHeight, Math.round(Number(view.height) || BarState.defaultNetworkHeight)));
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
                "bash", prepareScript, "network", targetScreen.name, targetPlacement,
                String(width), String(height), String(barSize), "-1",
                String(screenWidth), String(screenHeight)
            ]
        });
    }

    function prewarmForScreen(targetScreen) {
        if (networkWindow.visible || openPreparing || prewarmProcess.running)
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

        const wasVisible = networkWindow.visible;

        openPreparing = false;
        panelPresented = false;
        networkWindow.visible = true;
        panelPresented = true;
        if (wasVisible)
            Qt.callLater(() => root.positionWindow());
        if (wifiPresent && Networking.wifiEnabled)
            setWifiScanning(true);
    }

    function scaledText(baseSize) {
        return Math.max(7, Math.round(baseSize * effectiveTextScale / 100));
    }

    function scaledIcon(baseSize) {
        return Math.max(8, Math.round(baseSize * effectiveIconScale / 100));
    }

    function alignContentToBar() {
        const minimumY = networkFlick.originY;
        const maximumY = Math.max(minimumY,
            minimumY + networkFlick.contentHeight - networkFlick.height);
        networkFlick.contentY = bottomEdgeLayout ? maximumY : minimumY;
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
        const persisted = BarState.networkViewFor(targetScreen.name);
        panelWidthOverride = clampWidth(persisted.width);
        panelHeightOverride = clampHeight(persisted.height);
        textScaleOverride = persisted.textScale;
        iconScaleOverride = persisted.iconScale;
        captureAllowedOverride = BarState.captureAllowedFor("network") ? 1 : 0;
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
            settingsMessage = "Saved Network settings for " + snapshot.monitor;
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
        settingsMessage = "Saving Network settings for " + monitor;
        queueStateCommand([
            "save-flyout", "network", monitor,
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
        applyWindowSize(BarState.defaultNetworkWidth, BarState.defaultNetworkHeight);
        settingsMessage = "Network defaults previewed; use Save to keep them";
    }

    function copyDisplaySettings(targets) {
        if (!targets || targets.length === 0 || pendingDisplayCopy !== null || activeMonitorName.length === 0)
            return;
        pendingDisplayCopy = ({
            monitor: activeMonitorName, generation: displaySettingsGeneration,
            count: targets.length
        });
        settingsMessage = "Copying Network settings...";
        queueStateCommand([
            "copy-flyout", "network",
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
            ? "Copied Network settings to " + snapshot.count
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
        queueStateCommand(["set-capture", "network", next ? "true" : "false"]);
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

    function startVpnUnlock() {
        if (vpnPrivacyProcess.running) {
            vpnPrivacyUnlockPending = true;
            return;
        }
        vpnPrivacyUnlockPending = false;
        vpnPrivacyAction = "unlock";
        vpnPrivacyProcess.exec(["bash", root.sensitiveCaptureScript, "network", "unlock"]);
    }

    function openVpnView() {
        if (vpnOpen || vpnPrivacyOpening)
            return;
        if (!vpnLayerCaptureSupported) {
            // Make the explanation visible even when the user clicked the VPN
            // shield while the flyout settings panel was expanded.
            settingsOpen = false;
            settingsPanel.resetCopySelection();
            actionMessage = "VPN panel blocked";
            vpnPrivacyError = "This compositor cannot exclude Quickshell VPN flyouts from screenshots or screen shares. The VPN panel remains closed.";
            return;
        }
        if (vpnPrivacyProcess.running) {
            actionMessage = "VPN privacy protection is still initializing";
            return;
        }
        settingsOpen = false;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
        vpnPrivacyError = "";
        cancelWifiPassword();
        vpnPrivacyUnlockPending = false;
        vpnPrivacyOpening = true;
        vpnPrivacyAction = "lock";
        // Bash must start even when the optional compositor helper is absent;
        // otherwise Process may fail to spawn and leave vpnPrivacyOpening stuck.
        // A missing helper now exits nonzero and the visible fail-closed handler runs.
        vpnPrivacyProcess.exec(["bash", root.sensitiveCaptureScript, "network", "lock"]);
    }

    function closeVpnView() {
        const wasSensitive = vpnOpen || vpnPrivacyOpening;
        vpnOpen = false;
        vpnPrivacyOpening = false;
        if (wasSensitive)
            startVpnUnlock();
    }

    function showVpnAfterPrivacyLock() {
        networkWindow.visible = false;
        vpnPrivacyOpening = false;
        vpnOpen = true;
        Qt.callLater(() => {
            if (FlyoutManager.activeSurface !== "network" || !root.vpnOpen)
                return;
            networkWindow.visible = true;
            root.positionWindow();
        });
    }

    function remapNetworkAfterVpnUnlock() {
        if (!networkWindow.visible || vpnOpen || vpnPrivacyOpening)
            return;
        networkWindow.visible = false;
        Qt.callLater(() => {
            if (FlyoutManager.activeSurface !== "network"
                || root.vpnOpen || root.vpnPrivacyOpening)
                return;
            networkWindow.visible = true;
            root.positionWindow();
        });
    }

    function toggleSettings() {
        if (vpnOpen || vpnPrivacyOpening)
            closeVpnView();
        vpnPrivacyError = "";
        settingsOpen = !settingsOpen;
        settingsPanel.resetCopySelection();
        settingsMessage = "";
    }
    function toggleVpn() {
        if (vpnOpen || vpnPrivacyOpening)
            closeVpnView();
        else
            openVpnView();
    }
    function openForScreen(targetScreen) {
        if (!targetScreen || !available)
            return;
        FlyoutManager.claim("network", targetScreen.name);
        flyoutScreen = targetScreen;
        if (!networkWindow.visible)
            networkWindow.screen = targetScreen;
        placement = placementForScreen(targetScreen);
        actionMessage = "";
        vpnPrivacyError = "";
        settingsOpen = false;
        if (vpnOpen || vpnPrivacyOpening)
            closeVpnView();
        settingsMessage = "";
        settingsPanel.resetCopySelection();
        cancelWifiPassword();
        loadSavedView(targetScreen);
        prepareWindowOpen(targetScreen);
    }

    function close() {
        openPreparing = false;
        if (prepareProcess.running)
            prepareProcess.running = false;
        if (settingsDirty)
            discardDraft();
        networkWindow.visible = false;
        panelPresented = false;
        if (vpnOpen || vpnPrivacyOpening)
            closeVpnView();
        setWifiScanning(false);
        cancelWifiPassword();
        actionMessage = "";
        settingsOpen = false;
        settingsMessage = "";
        settingsPanel.resetCopySelection();
        FlyoutManager.release("network");
    }

    function toggleForScreen(targetScreen) {
        if (!FlyoutManager.acceptToggle("network"))
            return;
        const currentName = activeMonitorName;
        const targetName = targetScreen ? targetScreen.name : "";
        if ((networkWindow.visible || openPreparing) && currentName === targetName)
            close();
        else
            openForScreen(targetScreen);
    }

    onAvailableChanged: {
        if (!available && (networkWindow.visible || openPreparing))
            close();
    }

    Connections {
        target: FlyoutManager
        function onCloseRequested(exceptSurface) {
            if (exceptSurface !== "network"
                && (networkWindow.visible || root.openPreparing))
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
            if (!networkWindow.visible || root.vpnOpen || root.vpnPrivacyOpening)
                return;
            networkWindow.visible = false;
            Qt.callLater(() => {
                networkWindow.visible = true;
                root.positionWindow();
            });
        }
    }

    Process {
        id: vpnPrivacyProcess
        onExited: (exitCode, exitStatus) => {
            const completedAction = root.vpnPrivacyAction;
            root.vpnPrivacyAction = "";

            if (completedAction === "lock") {
                if (exitCode !== 0) {
                    root.vpnPrivacyOpening = false;
                    root.vpnOpen = false;
                    root.actionMessage = "VPN panel blocked";
                    root.vpnPrivacyError = "Cannot verify screenshot or screen-share protection for this VPN panel. The VPN panel remains closed to protect private information.";
                    root.vpnPrivacyUnlockPending = false;
                    Qt.callLater(() => root.startVpnUnlock());
                    return;
                }
                if (root.vpnPrivacyUnlockPending) {
                    root.vpnPrivacyOpening = false;
                    root.vpnOpen = false;
                    root.vpnPrivacyUnlockPending = false;
                    Qt.callLater(() => root.startVpnUnlock());
                    return;
                }
                root.showVpnAfterPrivacyLock();
                return;
            }

            if (completedAction === "unlock") {
                root.vpnPrivacyUnlockPending = false;
                if (exitCode === 0)
                    root.remapNetworkAfterVpnUnlock();
            }
        }
    }

    Component.onCompleted: {
        networkWindow.visible = false;
        root.vpnPrivacyAction = "unlock";
        vpnPrivacyProcess.exec(["bash", root.sensitiveCaptureScript, "network", "unlock"]);
    }

    IpcHandler {
        target: "network"
        function available(): bool { return root.available; }
        function toggle(): void { root.toggleForScreen(root.focusedScreen()); }
        function open(): void { root.openForScreen(root.focusedScreen()); }
        function close(): void { root.close(); }
    }


    FloatingWindow {
        id: networkWindow
        visible: false
        title: "Awtarchy Network"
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
                            text: ""
                            color: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: root.scaledIcon(14)
                        }
                        Text {
                            Layout.fillWidth: true
                            text: root.actionMessage.length > 0
                                ? "Network · " + root.actionMessage : "Network"
                            color: Theme.foreground
                            font.family: Theme.fontFamily
                            font.pixelSize: root.scaledText(13)
                            font.weight: Font.Medium
                            elide: Text.ElideRight
                        }
                        SettingsButton {
                            label: ""
                            available: root.settingsDirty
                            textSize: root.scaledIcon(12)
                            horizontalPadding: 10
                            onClicked: root.saveDisplaySettings()
                        }
                        CaptureEyeButton {
                            captureAllowed: root.captureAllowed && !root.vpnOpen && !root.vpnPrivacyOpening
                            locked: root.vpnOpen || root.vpnPrivacyOpening
                            textSize: root.scaledIcon(12)
                            onClicked: root.toggleCaptureAllowed()
                        }

                        SettingsButton {
                            label: "󰒃"
                            active: root.vpnOpen || root.vpnPrivacyOpening
                            textSize: root.scaledIcon(12)
                            horizontalPadding: 10
                            onClicked: root.toggleVpn()
                        }
                        SettingsButton {
                            label: ""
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
                        surfaceLabel: "Network"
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

                // A capture lock failure is a privacy decision, not a silent
                // button failure. Keep the protected VPN section unmapped and
                // explain the result in the visible flyout without showing data.
                Rectangle {
                    Layout.row: 1
                    Layout.fillWidth: true
                    Layout.preferredHeight: visible ? 76 : 0
                    visible: root.vpnPrivacyError.length > 0 && !root.settingsOpen
                    color: Theme.popupButton
                    border.width: 1
                    border.color: Theme.muted

                    Text {
                        anchors.fill: parent
                        anchors.margins: 10
                        text: root.vpnPrivacyError
                        color: Theme.foreground
                        font.family: Theme.fontFamily
                        font.pixelSize: root.scaledText(12)
                        wrapMode: Text.WordWrap
                        verticalAlignment: Text.AlignVCenter
                    }
                }

                NetworkVpnSection {
                    id: vpnSection
                    Layout.row: root.bottomEdgeLayout ? 0 : 2
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.margins: 6
                    visible: root.vpnOpen && root.vpnLayerCaptureSupported
                    standalone: true
                    active: visible && networkWindow.visible
                    textScale: root.effectiveTextScale
                    iconScale: root.effectiveIconScale
                }

                Flickable {
                    id: networkFlick
                    Layout.row: root.bottomEdgeLayout ? 0 : 2
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: !root.vpnOpen
                    contentWidth: width
                    contentHeight: Math.max(height, networkColumn.implicitHeight + 12)
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds

                    GridLayout {
                        id: networkColumn
                        columns: 1
                        x: 6
                        y: root.bottomEdgeLayout
                            ? Math.max(6, networkFlick.contentHeight - implicitHeight - 6) : 6
                        width: networkFlick.width - (networkScroll.visible ? 26 : 12)
                        rowSpacing: 8
                        columnSpacing: 0

                        Rectangle {
                            Layout.row: FlyoutEdgeLayout.sectionRow(root.bottomEdgeLayout, 0, 2)
                            visible: root.wiredPresent
                            Layout.fillWidth: true
                            Layout.preferredHeight: visible ? wiredContent.implicitHeight + 16 : 0
                            color: Theme.popupButton
                            border.width: 1
                            border.color: Theme.active

                            ColumnLayout {
                                id: wiredContent
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 5

                                Text {
                                    text: "󰈀 Ethernet"
                                    color: Theme.foreground
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.scaledText(12)
                                    font.bold: true
                                }

                                Repeater {
                                    model: ScriptModel { values: root.wiredDevices }

                                    Rectangle {
                                        id: wiredRow
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: Math.max(38,
                                            root.scaledText(10) + root.scaledText(8) + 16)
                                        color: modelData.connected ? Theme.active : "transparent"
                                        border.width: 0

                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: 6
                                            anchors.rightMargin: 6
                                            spacing: 8
                                            Text {
                                                text: wiredRow.modelData.connected ? "●" : "○"
                                                color: wiredRow.modelData.connected ? Theme.focus : Theme.muted
                                                font.family: Theme.fontFamily
                                                font.pixelSize: root.scaledIcon(10)
                                            }
                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: 0
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: root.wiredConnectionName(wiredRow.modelData)
                                                    color: Theme.foreground
                                                    font.family: Theme.fontFamily
                                                    font.pixelSize: root.scaledText(10)
                                                    font.bold: wiredRow.modelData.connected
                                                    elide: Text.ElideRight
                                                }
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: wiredRow.modelData.connected
                                                        ? "Connected · " + (wiredRow.modelData.name || "Ethernet")
                                                            + (Number(wiredRow.modelData.linkSpeed || 0) > 0
                                                                ? " · " + wiredRow.modelData.linkSpeed + " Mb/s" : "")
                                                        : (wiredRow.modelData.hasLink ? "Cable connected" : "Cable unplugged")
                                                    color: Theme.muted
                                                    font.family: Theme.fontFamily
                                                    font.pixelSize: root.scaledText(8)
                                                    elide: Text.ElideRight
                                                }
                                            }
                                            SettingsButton {
                                                readonly property var wiredNetwork: wiredRow.modelData.network
                                                visible: Boolean(wiredNetwork)
                                                label: wiredNetwork && wiredNetwork.stateChanging ? "Working…"
                                                    : (wiredNetwork && wiredNetwork.connected ? "Disconnect" : "Connect")
                                                available: Boolean(wiredNetwork) && !wiredNetwork.stateChanging
                                                active: wiredNetwork ? wiredNetwork.connected : false
                                                textSize: root.scaledText(9)
                                                onClicked: root.toggleWiredConnection(wiredRow.modelData)
                                            }
                                        }
                                    }
                                }
                            }
                        }

                        Rectangle {
                            Layout.row: FlyoutEdgeLayout.sectionRow(root.bottomEdgeLayout, 1, 2)
                            visible: root.wifiPresent
                            Layout.fillWidth: true
                            Layout.preferredHeight: visible ? wifiContent.implicitHeight + 16 : 0
                            color: Theme.popupButton
                            border.width: 1
                            border.color: Theme.active

                            ColumnLayout {
                                id: wifiContent
                                anchors.fill: parent
                                anchors.margins: 8
                                spacing: 6

                                RowLayout {
                                    Layout.fillWidth: true
                                    Text {
                                        Layout.fillWidth: true
                                        text: " Wi-Fi"
                                        color: Theme.foreground
                                        font.family: Theme.fontFamily
                                        font.pixelSize: root.scaledText(12)
                                        font.bold: true
                                    }
                                    SettingsButton {
                                        label: Networking.wifiEnabled ? "On" : "Off"
                                        active: Networking.wifiEnabled
                                        available: Networking.wifiHardwareEnabled
                                        textSize: root.scaledText(9)
                                        onClicked: root.toggleWifi()
                                    }
                                    SettingsButton {
                                        label: root.wifiScanning() ? "Scanning…" : "Scan"
                                        active: root.wifiScanning()
                                        available: Networking.wifiEnabled
                                            && Networking.wifiHardwareEnabled
                                        textSize: root.scaledText(9)
                                        onClicked: root.toggleWifiScanning()
                                    }
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: !Networking.wifiHardwareEnabled || !Networking.wifiEnabled
                                    text: !Networking.wifiHardwareEnabled
                                        ? "Wi-Fi is blocked by a hardware switch"
                                        : "Wi-Fi is disabled"
                                    color: Theme.muted
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.scaledText(9)
                                }

                                Text {
                                    Layout.fillWidth: true
                                    visible: Networking.wifiEnabled && root.wifiNetworks().length === 0
                                    text: root.wifiScanning()
                                        ? "Scanning for networks…" : "No Wi-Fi networks found"
                                    color: Theme.muted
                                    font.family: Theme.fontFamily
                                    font.pixelSize: root.scaledText(9)
                                }

                                Repeater {
                                    model: ScriptModel {
                                        values: Networking.wifiEnabled ? root.wifiNetworks() : []
                                    }

                                    Rectangle {
                                        id: wifiRow
                                        required property var modelData
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: Math.max(40,
                                            root.scaledText(10) + root.scaledText(8) + 16)
                                        color: modelData.connected ? Theme.active : "transparent"
                                        border.width: 0

                                        Connections {
                                            target: wifiRow.modelData
                                            function onConnectionFailed(reason) {
                                                root.actionMessage = "Could not connect to "
                                                    + (wifiRow.modelData.name || "Wi-Fi")
                                                    + ": " + String(reason);
                                            }
                                        }

                                        RowLayout {
                                            anchors.fill: parent
                                            anchors.leftMargin: 6
                                            anchors.rightMargin: 4
                                            spacing: 7
                                            Text {
                                                text: wifiRow.modelData.connected ? "●" : ""
                                                color: wifiRow.modelData.connected ? Theme.focus : Theme.foreground
                                                font.family: Theme.fontFamily
                                                font.pixelSize: root.scaledIcon(11)
                                            }
                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: 0
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: wifiRow.modelData.name || "Hidden network"
                                                    color: Theme.foreground
                                                    font.family: Theme.fontFamily
                                                    font.pixelSize: root.scaledText(10)
                                                    font.bold: wifiRow.modelData.connected
                                                    elide: Text.ElideRight
                                                }
                                                Text {
                                                    Layout.fillWidth: true
                                                    text: root.wifiSignalPercent(wifiRow.modelData)
                                                        + "% · " + root.wifiSecurityLabel(wifiRow.modelData)
                                                        + (wifiRow.modelData.known ? " · saved" : "")
                                                    color: Theme.muted
                                                    font.family: Theme.fontFamily
                                                    font.pixelSize: root.scaledText(8)
                                                    elide: Text.ElideRight
                                                }
                                            }
                                            SettingsButton {
                                                label: wifiRow.modelData.stateChanging ? "Working…"
                                                    : (wifiRow.modelData.connected ? "Disconnect" : "Connect")
                                                available: !wifiRow.modelData.stateChanging
                                                active: wifiRow.modelData.connected
                                                textSize: root.scaledText(9)
                                                onClicked: root.requestWifiConnection(wifiRow.modelData)
                                            }
                                        }
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: visible ? Math.max(40, root.scaledText(9) + 20) : 0
                                    visible: root.pendingWifiNetwork !== null
                                    color: Theme.active
                                    border.width: 1
                                    border.color: Theme.focus

                                    RowLayout {
                                        anchors.fill: parent
                                        anchors.margins: 5
                                        spacing: 6
                                        Text {
                                            text: "Password"
                                            color: Theme.foreground
                                            font.family: Theme.fontFamily
                                            font.pixelSize: root.scaledText(9)
                                        }
                                        Rectangle {
                                            Layout.fillWidth: true
                                            Layout.fillHeight: true
                                            color: Theme.popupBackground
                                            border.width: 1
                                            border.color: wifiPasswordInput.activeFocus
                                                ? Theme.focus : Theme.muted
                                            TextInput {
                                                id: wifiPasswordInput
                                                anchors.fill: parent
                                                anchors.leftMargin: 7
                                                anchors.rightMargin: 7
                                                text: root.wifiPassword
                                                echoMode: TextInput.Password
                                                color: Theme.foreground
                                                selectionColor: Theme.focus
                                                selectedTextColor: Theme.foreground
                                                font.family: Theme.fontFamily
                                                font.pixelSize: root.scaledText(9)
                                                verticalAlignment: TextInput.AlignVCenter
                                                clip: true
                                                onTextEdited: root.wifiPassword = text
                                                Keys.onReturnPressed: root.connectPendingWifi()
                                                Keys.onEscapePressed: root.cancelWifiPassword()
                                            }
                                        }
                                        SettingsButton {
                                            label: "Cancel"
                                            textSize: root.scaledText(9)
                                            onClicked: root.cancelWifiPassword()
                                        }
                                        SettingsButton {
                                            label: "Connect"
                                            available: root.wifiPassword.length > 0
                                            textSize: root.scaledText(9)
                                            onClicked: root.connectPendingWifi()
                                        }
                                    }
                                }
                            }
                        }
                    }

                    ListScrollBar {
                        id: networkScroll
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        anchors.right: parent.right
                        flickable: networkFlick
                        z: 10
                    }
                }
            }
        }
    }
}
