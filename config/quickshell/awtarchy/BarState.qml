pragma Singleton

import QtQuick
import Quickshell
import Quickshell.Hyprland
import Quickshell.Io
import "LockscreenPresentationState.js" as LockscreenPresentationState

Singleton {
    id: root

    readonly property string statePath: (Quickshell.env("XDG_CACHE_HOME") || (Quickshell.env("HOME") + "/.cache")) + "/awtarchy/quickshell-state.json"
    readonly property string runtimeDir: Quickshell.env("XDG_RUNTIME_DIR") || "/tmp"
    readonly property string idleStatePath: runtimeDir + "/awtarchy-quickshell-idle-hidden"
    // Read the same session-owned submap state as the bar indicator.
    readonly property string shortcutModePath: Quickshell.env("HYPR_SUBMAP_STATE_FILE") || ((Quickshell.env("XDG_RUNTIME_DIR") || Quickshell.env("XDG_CACHE_HOME") || (Quickshell.env("HOME") + "/.cache")) + "/awtarchy-hypr-submap")
    readonly property string shortcutMode: shortcutModeFile.text().trim()
    readonly property bool standardShortcutMode: ["", "reset", "default", "noalt"].indexOf(shortcutMode) >= 0
    readonly property string launcherShortcutHint: shortcutMode === "vm" ? "SUPER+ALT+P"
        : shortcutMode === "noalt" ? "SUPER+D"
        : standardShortcutMode ? "ALT+P / SUPER+D" : ""

    FileView {
        id: shortcutModeFile
        path: root.shortcutModePath
        blockLoading: false
        watchChanges: true
        printErrors: false
        onFileChanged: reload()
    }

    readonly property int explicitSaveVersion: 2

    // Default window dimensions are reference values designed around a
    // 1920x1080 logical desktop at scale 1.0. Unsaved defaults are scaled from
    // the target monitor's logical size while explicit per-monitor saves remain
    // exact logical-pixel dimensions.
    readonly property int referenceScreenWidth: 1920
    readonly property int referenceScreenHeight: 1080
    readonly property int referenceLauncherWidth: 420
    readonly property int referenceLauncherHeight: 582
    readonly property int referenceClipboardWidth: 880
    readonly property int referenceClipboardHeight: 760
    readonly property int referenceNotificationWidth: 531
    readonly property int referenceNotificationHeight: 760
    readonly property int referenceQuickSettingsWidth: 860
    readonly property int referenceQuickSettingsHeight: 850
    readonly property int referenceNetworkWidth: 520
    readonly property int referenceNetworkHeight: 600
    readonly property int referenceBluetoothWidth: 500
    readonly property int referenceBluetoothHeight: 600
    readonly property int referenceBatteryWidth: 560
    readonly property int referenceBatteryHeight: 560
    readonly property int referenceAiWidth: 470
    readonly property int referenceAiHeight: 420

    // Compatibility properties used by the existing Reset buttons. Clicking a
    // Reset control focuses that flyout, so these resolve against its monitor.
    readonly property int defaultLauncherWidth: launcherDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultLauncherHeight: launcherDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultClipboardWidth: clipboardDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultClipboardHeight: clipboardDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultNotificationWidth: notificationDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultNotificationHeight: notificationDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultQuickSettingsWidth: quickSettingsDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultQuickSettingsHeight: quickSettingsDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultNetworkWidth: networkDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultNetworkHeight: networkDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultBluetoothWidth: bluetoothDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultBluetoothHeight: bluetoothDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultBatteryWidth: batteryDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultBatteryHeight: batteryDefaultSizeFor(focusedMonitorName()).height
    readonly property int defaultAiWidth: aiDefaultSizeFor(focusedMonitorName()).width
    readonly property int defaultAiHeight: aiDefaultSizeFor(focusedMonitorName()).height

    readonly property int defaultAppTextSize: 14
    readonly property int defaultAppIconSize: 18
    readonly property int defaultNotificationPopupLimit: 4
    readonly property var defaultQuickSettingsSectionOrder: [
        "brightness",
        "output-volume",
        "bar",
        "display-effects",
        "submap",
        "wallpaper",
        "awtarchy",
        "smtty",
        "scheduler",
        "numlock",
        "title-bars"
    ]

    readonly property var stockWorkspaceIcons: ({
        "1": "󰞷",
        "2": "",
        "3": "",
        "4": "",
        "5": "",
        "6": "",
        "7": "",
        "8": "",
        "9": "",
        "10": ""
    })
    readonly property var workspaceIconStylePresets: [
        { key: "off", label: "Off", symbols: [], glyphSize: 18, glyphYOffset: 0 },
        {
            key: "awtarchy",
            label: "Awtarchy",
            symbols: ["󰞷", "", "", "", "", "", "", "", "", ""],
            glyphSize: 20,
            glyphYOffset: 0
        },
        {
            key: "workflow",
            label: "Workflow",
            symbols: ["", "", "", "", "", "", "", "", "", ""],
            glyphSize: 20,
            glyphYOffset: -1
        },
        {
            key: "phases",
            label: "Phases",
            symbols: ["◐", "◑", "◒", "◓", "◔", "◕", "○", "●", "◉", "◎"],
            glyphSize: 22,
            glyphYOffset: -2
        },
        { key: "custom-symbol", label: "Custom", symbols: [], glyphSize: 18, glyphYOffset: 0 }
    ];
    readonly property var workspaceStylePresets: [
        { key: "awtarchy", label: "Awtarchy", sample: "1󰞷" },
        { key: "numbers", label: "Numbers", sample: "1" },
        { key: "icons", label: "Icons", sample: "󰞷" },
        { key: "workflow", label: "Workflow", sample: "" },
        { key: "phases", label: "Phases", sample: "◐◑" },
        { key: "custom-symbol", label: "Custom", sample: "…" }
    ]
    readonly property var launcherIconPresets: [
        { label: "Awtarchy", value: "" },
        { label: "Menu", value: "☰" },
        { label: "Tux", value: "" },
        { label: "Arch", value: "" },
        { label: "Diamond", value: "◆" },
        { label: "Circle", value: "●" }
    ]
    readonly property var lockscreenAnimationPresets: [
        { key: "random", label: "Random" },
        { key: "swarm", label: "Swarm" },
        { key: "edges", label: "Edges" },
        { key: "center", label: "Center" },
        { key: "split", label: "Split" },
        { key: "off", label: "Off" }
    ]
    readonly property var lockscreenEntryTransitionPresets: [
        { key: "fade", label: "Fade" },
        { key: "pixel", label: "Pixel" },
        { key: "edges", label: "Edges" },
        { key: "wipe", label: "Wipe" }
    ]
    readonly property var lockscreenCustomImageSpawnPresets: [
        { key: "none", label: "No Spawn Animation" },
        { key: "pixel-warp", label: "Pixel Warp In" },
        { key: "closest-edge", label: "Fly In From Closest Edge" },
        { key: "top", label: "Fly In From Top" },
        { key: "bottom", label: "Fly In From Bottom" },
        { key: "left", label: "Fly In From Left" },
        { key: "right", label: "Fly In From Right" }
    ]
    readonly property var defaultLockscreenComposition: ({
        lockscreen_wallpaper_fit: "cover",
        lockscreen_wallpaper_focal_x: 0.5,
        lockscreen_wallpaper_focal_y: 0.5,
        lockscreen_overlay_mode: "none",
        lockscreen_overlay_strength: 0,
        lockscreen_wallpaper_blur: 10,
        lockscreen_blur_style: "pixelated",
        lockscreen_background_opacity_previous: 100,
    })
    readonly property var defaultLockscreenVisualizer: ({
        enabled: false,
        x: 0.50,
        y: 0.80,
        scale: 1.0,
        stretch_x: 1.0,
        stretch_y: 1.0,
        opacity: 100,
        rotation: 0,
        color: "auto",
        bands: 16,
        gap: 4,
        height: 100,
        sensitivity: 180,
        shape: "straight",
        bend: 45,
        performance: "balanced"
    })
    readonly property var defaultLockscreenLayout: ({
        logo: ({ x: 0.50, y: 0.34, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" }),
        time: ({ x: 0.50, y: 0.51, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" }),
        date: ({ x: 0.50, y: 0.555, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" }),
        username: ({ x: 0.50, y: 0.595, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" }),
        weather: ({ x: 0.50, y: 0.635, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" }),
        password: ({ x: 0.50, y: 0.70, scale: 1.0, stretch_x: 1.0, stretch_y: 1.0, opacity: 100, rotation: 0, color: "auto" })
    })
    readonly property var workspaceLegacyStyleAliases: ({
        "filled-dot": "workflow",
        "filled-diamond": "workflow",
        "center-diamond": "workflow",
        "filled-square": "workflow",
        "small-square": "workflow",
        "filled-triangle": "workflow",
        "spark": "workflow",
        "minimal-bar": "workflow",
        "dots": "workflow",
        "diamonds": "workflow",
        "squares": "workflow",
        "triangles": "workflow",
        "minimal": "workflow"
    })

    property int revision: 0
    property int idleRevision: 0
    property var stateCache: ({})
    property bool stateCacheReady: false

    // Immediate in-process overrides keep bar geometry and icon sizing
    // responsive while persistent JSON writes complete in the background.
    property var livePositions: ({})
    property var liveEnabled: ({})
    property var liveAutoHide: ({})
    property var liveBarSizes: ({})
    property var liveIconScales: ({})
    property var liveBarTransparencies: ({})

    function focusedMonitorName() {
        const monitor = Hyprland.focusedMonitor;
        return monitor && monitor.name ? String(monitor.name) : "";
    }

    function screenFor(name) {
        if (!name || name.length === 0)
            return null;
        const screens = Quickshell.screens || [];
        for (let i = 0; i < screens.length; ++i) {
            const screen = screens[i];
            if (screen && screen.name === name)
                return screen;
        }
        return null;
    }

    function adaptiveDefaultSizeFor(name, referenceWidth, referenceHeight) {
        const screen = screenFor(name);
        const rawWidth = screen ? Number(screen.width) : referenceScreenWidth;
        const rawHeight = screen ? Number(screen.height) : referenceScreenHeight;
        const logicalWidth = Number.isFinite(rawWidth) && rawWidth > 0
            ? rawWidth : referenceScreenWidth;
        const logicalHeight = Number.isFinite(rawHeight) && rawHeight > 0
            ? rawHeight : referenceScreenHeight;
        const widthScale = logicalWidth / referenceScreenWidth;
        const heightScale = logicalHeight / referenceScreenHeight;
        const factor = Math.min(widthScale, heightScale);

        return ({
            width: Math.max(1, Math.round(referenceWidth * factor)),
            height: Math.max(1, Math.round(referenceHeight * factor))
        });
    }

    function launcherDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceLauncherWidth, referenceLauncherHeight);
    }

    function clipboardDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceClipboardWidth, referenceClipboardHeight);
    }

    function notificationDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceNotificationWidth, referenceNotificationHeight);
    }

    function quickSettingsDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceQuickSettingsWidth, referenceQuickSettingsHeight);
    }

    function networkDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceNetworkWidth, referenceNetworkHeight);
    }

    function bluetoothDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceBluetoothWidth, referenceBluetoothHeight);
    }

    function batteryDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceBatteryWidth, referenceBatteryHeight);
    }

    function aiDefaultSizeFor(name) {
        return adaptiveDefaultSizeFor(name, referenceAiWidth, referenceAiHeight);
    }

    property string aiVisibilityMessage: ""
    readonly property bool aiVisibilityBusy: aiVisibilityWriter.running || aiVisibilityAck.running
    property int aiVisibilityExpected: -1

    function aiBarVisible() {
        return data().ai_bar_visible !== false;
    }

    function setAiBarVisible(visible) {
        if (aiVisibilityBusy)
            return;
        aiVisibilityExpected = visible ? 1 : 0;
        aiVisibilityMessage = "";
        const configHome = Quickshell.env("XDG_CONFIG_HOME") || (Quickshell.env("HOME") + "/.config");
        aiVisibilityWriter.exec([configHome + "/hypr/scripts/quickshell_application_state.sh",
            "set-ai-bar-visible", visible ? "true" : "false"]);
    }

    Process {
        id: aiVisibilityWriter
        onExited: (code, status) => {
            if (code !== 0 || status !== 0) {
                root.aiVisibilityExpected = -1;
                root.aiVisibilityMessage = "AI bar preference write failed";
            } else {
                aiVisibilityAck.restart();
            }
            root.refresh();
        }
    }

    Timer {
        id: aiVisibilityAck
        interval: 3000
        repeat: false
        onTriggered: {
            root.aiVisibilityExpected = -1;
            root.aiVisibilityMessage = "Could not verify AI bar preference; reopen settings";
            root.refresh();
        }
    }

    function refresh() {
        stateFile.reload();
    }

    function refreshIdleState() {
        idleStateFile.reload();
        idleRevision++;
    }

    function setIdleHidden(hidden) {
        idleStateFile.setText(hidden ? "1\n" : "0\n");
        idleRevision++;
    }

    function idleHidden() {
        const dependency = idleRevision;
        return idleStateFile.text().trim() === "1";
    }

    function setLivePosition(name, value) {
        const next = Object.assign({}, livePositions);
        next[name] = value;
        livePositions = next;
    }

    function setLiveEnabled(name, value) {
        const next = Object.assign({}, liveEnabled);
        next[name] = !!value;
        liveEnabled = next;
    }

    function setLiveAutoHide(name, value) {
        const next = Object.assign({}, liveAutoHide);
        next[name] = !!value;
        liveAutoHide = next;
    }

    function setLiveBarSize(name, value) {
        const next = Object.assign({}, liveBarSizes);
        next[name] = Number(value);
        liveBarSizes = next;
    }

    function setLiveIconScale(name, value) {
        const next = Object.assign({}, liveIconScales);
        next[name] = Number(value);
        liveIconScales = next;
    }

    function setLiveBarTransparency(name, value) {
        const numeric = Number(value);
        if (!Number.isFinite(numeric))
            return;
        const percent = Math.max(0, Math.min(100, Math.round(numeric)));
        if (liveBarTransparencies[name] === percent)
            return;
        const next = Object.assign({}, liveBarTransparencies);
        next[name] = percent;
        liveBarTransparencies = next;
    }

    function clearLiveBarTransparency(name) {
        if (liveBarTransparencies[name] === undefined)
            return;
        const next = Object.assign({}, liveBarTransparencies);
        delete next[name];
        liveBarTransparencies = next;
    }

    function clearLiveOverrides(name) {
        const positions = Object.assign({}, livePositions);
        const enabled = Object.assign({}, liveEnabled);
        const autoHide = Object.assign({}, liveAutoHide);
        const sizes = Object.assign({}, liveBarSizes);
        const scales = Object.assign({}, liveIconScales);
        const transparencies = Object.assign({}, liveBarTransparencies);
        delete positions[name];
        delete enabled[name];
        delete autoHide[name];
        delete sizes[name];
        delete scales[name];
        delete transparencies[name];
        livePositions = positions;
        liveEnabled = enabled;
        liveAutoHide = autoHide;
        liveBarSizes = sizes;
        liveIconScales = scales;
        liveBarTransparencies = transparencies;
    }

    function reconcileHotkeyOverrides() {
        const positions = Object.assign({}, livePositions);
        const autoHide = Object.assign({}, liveAutoHide);
        let changed = false;

        for (const name of Object.keys(positions)) {
            const mon = monitorState(name);
            const persisted = ["top", "bottom", "left", "right"].indexOf(mon.position) >= 0
                ? mon.position : "top";
            if (positions[name] === persisted) {
                delete positions[name];
                changed = true;
            }
        }

        for (const name of Object.keys(autoHide)) {
            const persisted = monitorState(name).auto_hide === true;
            if (!!autoHide[name] === persisted) {
                delete autoHide[name];
                changed = true;
            }
        }

        if (changed) {
            livePositions = positions;
            liveAutoHide = autoHide;
        }
    }

    FileView {
        id: stateFile
        path: root.statePath
        watchChanges: true
        blockLoading: false
        printErrors: false
        onLoaded: root.rebuildStateCache()
        onFileChanged: root.refresh()
    }

    FileView {
        id: idleStateFile
        path: root.idleStatePath
        watchChanges: true
        blockLoading: false
        printErrors: false
        onLoaded: root.idleRevision++
        onFileChanged: root.refreshIdleState()
    }

    IpcHandler {
        target: "barstate"
        function refresh(): void { root.refresh(); }
        function refreshIdle(): void { root.refreshIdleState(); }
        function setIdleHidden(hidden: bool): void { root.setIdleHidden(hidden); }
    }

    function emptyData() {
        return ({
            enabled: true,
            update_notifications_enabled: true,
            lockscreen_animation: "split",
            lockscreen_entry_transition: "fade",
            lockscreen_logo_physics_hz: 30,
            lockscreen_audio_reactive: true,
            lockscreen_mouse_interactive: true,
            lockscreen_show_logo: true,
            lockscreen_show_time: false,
            lockscreen_show_date: false,
            lockscreen_show_username: false,
            lockscreen_show_weather: false,
            lockscreen_background: "black",
            lockscreen_background_color: "#000000",
            lockscreen_wallpaper_path: "",
            lockscreen_weather_location: "",
            lockscreen_layout: root.defaultLockscreenLayout,
            lockscreen_custom_images: [],
            lockscreen_visualizer: root.defaultLockscreenVisualizer,
            lockscreen_background_opacity: 100,
            lockscreen_monitor_overrides: {},
            lockscreen_saved_profiles: [],
            monitors: {},
            launcher_sizes: {},
            clipboard_views: {},
            notification_views: {},
            notification_popup_positions: {},
            quick_settings_views: {},
            quick_settings_layouts: {},
            quick_settings_layout_presets: {},
            network_views: {},
            bluetooth_views: {},
            battery_views: {},
            ai_views: {},
            ai_bar_visible: true,
            capture_allowed: {},
            bar_appearance: {}
        });
    }

    function parseStateText(text) {
        if (!text || text.length === 0)
            return emptyData();

        try {
            const parsed = JSON.parse(text);
            if (!parsed || typeof parsed !== "object" || Array.isArray(parsed))
                return emptyData();
            if (!parsed.monitors || typeof parsed.monitors !== "object"
                || Array.isArray(parsed.monitors))
                parsed.monitors = {};
            if (!parsed.launcher_sizes || typeof parsed.launcher_sizes !== "object"
                || Array.isArray(parsed.launcher_sizes))
                parsed.launcher_sizes = {};
            for (const key of [
                "clipboard_views",
                "notification_views",
                "notification_popup_positions",
                "quick_settings_views",
                "quick_settings_layouts",
                "quick_settings_layout_presets",
                "network_views",
                "bluetooth_views",
                "battery_views",
                "ai_views",
                "capture_allowed",
                "bar_appearance"
            ]) {
                if (!parsed[key] || typeof parsed[key] !== "object" || Array.isArray(parsed[key]))
                    parsed[key] = {};
            }
            if (!parsed.bar_appearance.workspace_overrides
                    || typeof parsed.bar_appearance.workspace_overrides !== "object"
                    || Array.isArray(parsed.bar_appearance.workspace_overrides))
                parsed.bar_appearance.workspace_overrides = {};
            if (parsed.enabled === undefined)
                parsed.enabled = true;
            if (parsed.update_notifications_enabled === undefined)
                parsed.update_notifications_enabled = true;
            return parsed;
        } catch (error) {
            console.warn("Awtarchy Quickshell: invalid shell state:", error);
            return emptyData();
        }
    }

    function rebuildStateCache() {
        stateCache = parseStateText(stateFile.text());
        stateCacheReady = true;
        if (aiVisibilityAck.running && stateCache.ai_bar_visible === (aiVisibilityExpected === 1)) {
            aiVisibilityAck.stop();
            aiVisibilityExpected = -1;
            aiVisibilityMessage = "";
        }
        reconcileHotkeyOverrides();
        revision++;
    }

    function data() {
        const dependency = revision;
        return stateCacheReady ? stateCache : emptyData();
    }

    function lockscreenMonitorProfiles() {
        const dependency = revision;
        return LockscreenPresentationState.migratedMonitorProfiles(data());
    }

    function lockscreenLastEditedProfile() {
        const dependency = revision;
        return LockscreenPresentationState.lastEditedProfile(data());
    }

    function lockscreenProfileForMonitor(name) {
        return LockscreenPresentationState.profileForMonitor(
            lockscreenMonitorProfiles(), lockscreenLastEditedProfile(), String(name || ""));
    }

    function lockscreenSavedProfiles() {
        const dependency = revision;
        const value = data().lockscreen_saved_profiles;
        if (!Array.isArray(value) || value.length > 32)
            return [];
        const result = [];
        const ids = ({});
        const names = ({});
        for (const raw of value) {
            if (!raw || typeof raw !== "object" || Array.isArray(raw))
                return [];
            const id = String(raw.id || "");
            const name = String(raw.name || "");
            const points = Array.from(name);
            const nameKey = name.toLowerCase();
            if (!/^profile-[A-Za-z0-9_-]{1,64}$/.test(id) || ids[id]
                    || points.length < 1 || points.length > 64 || name.trim().length === 0
                    || /[\u0000-\u001f\u007f-\u009f]/.test(name) || names[nameKey]
                    || !raw.profile || typeof raw.profile !== "object" || Array.isArray(raw.profile))
                return [];
            ids[id] = true;
            names[nameKey] = true;
            result.push(({
                id: id,
                name: name,
                profile: LockscreenPresentationState.cloneProfile(raw.profile)
            }));
        }
        return result;
    }

    function identityLabelValid(value) {
        if (typeof value !== "string")
            return false;
        const points = Array.from(value);
        if (points.length < 1 || points.length > 8 || value.trim().length === 0)
            return false;
        if (value.indexOf("\n") >= 0 || value.indexOf("\r") >= 0)
            return false;
        for (const point of points) {
            const code = point.codePointAt(0);
            if ((code >= 0 && code <= 31) || (code >= 127 && code <= 159))
                return false;
        }
        return true;
    }

    function workspaceId(id) {
        const value = Math.round(Number(id));
        return Number.isFinite(value) && value >= 1 && value <= 10 ? value : 0;
    }

    function stockWorkspaceIconFor(id) {
        const value = workspaceId(id);
        return value > 0 ? String(stockWorkspaceIcons[String(value)] || "") : "";
    }

    function stockWorkspaceLabelFor(id, vertical) {
        const value = workspaceId(id);
        if (value === 0)
            return String(id);
        const icon = stockWorkspaceIconFor(value);
        if (icon.length === 0)
            return String(value);
        return vertical ? String(value) + icon : String(value) + " " + icon;
    }

    function workspaceIconStyleAllowed(style) {
        for (const preset of workspaceIconStylePresets) {
            if (preset.key === style)
                return true;
        }
        return false;
    }

    function normalizedWorkspaceIconStyle(style) {
        const value = String(style || "");
        if (workspaceIconStyleAllowed(value))
            return value;
        const alias = String(workspaceLegacyStyleAliases[value] || "");
        return workspaceIconStyleAllowed(alias) ? alias : "";
    }

    function workspaceNumbersEnabled() {
        const appearance = data().bar_appearance || ({});
        if (typeof appearance.workspace_numbers_enabled === "boolean")
            return appearance.workspace_numbers_enabled;
        const legacy = String(appearance.workspace_style || "awtarchy");
        return legacy === "awtarchy" || legacy === "numbers";
    }

    function workspaceIconStyle() {
        const appearance = data().bar_appearance || ({});
        const explicitStyle = normalizedWorkspaceIconStyle(appearance.workspace_icon_style);
        if (explicitStyle.length > 0)
            return explicitStyle;
        const legacy = String(appearance.workspace_style || "awtarchy");
        if (legacy === "numbers")
            return "off";
        if (legacy === "awtarchy" || legacy === "icons")
            return "awtarchy";
        const normalizedLegacy = normalizedWorkspaceIconStyle(legacy);
        return normalizedLegacy.length > 0 ? normalizedLegacy : "awtarchy";
    }

    function workspaceIconPackFor(style) {
        const normalized = normalizedWorkspaceIconStyle(style);
        for (const preset of workspaceIconStylePresets) {
            if (preset.key === normalized)
                return preset;
        }
        return null;
    }

    function workspaceIconPixelSize() {
        const pack = workspaceIconPackFor(workspaceIconStyle());
        const size = pack ? Number(pack.glyphSize) : 18;
        return Number.isFinite(size) ? Math.max(8, Math.round(size)) : 18;
    }

    function workspaceIconYOffset() {
        const pack = workspaceIconPackFor(workspaceIconStyle());
        const offset = pack ? Number(pack.glyphYOffset) : 0;
        return Number.isFinite(offset)
            ? Math.max(-4, Math.min(4, Math.round(offset))) : 0;
    }

    function workspaceIconFor(id) {
        const value = workspaceId(id);
        if (value === 0)
            return "";
        const style = workspaceIconStyle();
        if (style === "off")
            return "";
        if (style === "custom-symbol") {
            const custom = workspaceCustomLabel();
            return custom.length > 0 ? custom : stockWorkspaceIconFor(value);
        }
        const pack = workspaceIconPackFor(style);
        if (!pack || !Array.isArray(pack.symbols))
            return stockWorkspaceIconFor(value);
        return String(pack.symbols[value - 1] || "");
    }

    function composeWorkspaceLabel(id, vertical) {
        const value = workspaceId(id);
        if (value === 0)
            return String(id);
        const override = workspaceOverrideFor(value);
        if (override.length > 0)
            return override;
        const number = workspaceNumbersEnabled() ? String(value) : "";
        const icon = workspaceIconFor(value);
        if (number.length > 0 && icon.length > 0)
            return number + (vertical ? " " : " ") + icon;
        if (number.length > 0)
            return number;
        return icon;
    }

    function workspaceStyle() {
        const appearance = data().bar_appearance || ({});
        const value = String(appearance.workspace_style || "awtarchy");
        if (value === "awtarchy" || value === "numbers" || value === "icons"
                || value === "custom-symbol")
            return value;
        const normalized = normalizedWorkspaceIconStyle(value);
        return normalized.length > 0 ? normalized : "awtarchy";
    }

    function workspaceCustomLabel() {
        const appearance = data().bar_appearance || ({});
        const value = appearance.workspace_custom_label;
        return identityLabelValid(value) ? value : "";
    }

    function workspaceOverrideFor(id) {
        const value = workspaceId(id);
        if (value === 0)
            return "";
        const overrides = (data().bar_appearance || ({})).workspace_overrides || ({});
        const label = overrides[String(value)];
        return identityLabelValid(label) ? label : "";
    }

    function workspaceStyleLabelFor(id, vertical) {
        const value = workspaceId(id);
        if (value === 0)
            return String(id);
        const style = workspaceStyle();
        if (style === "awtarchy")
            return stockWorkspaceLabelFor(value, vertical);
        if (style === "numbers")
            return String(value);
        if (style === "icons") {
            const icon = stockWorkspaceIconFor(value);
            return icon.length > 0 ? icon : String(value);
        }
        if (style === "custom-symbol") {
            const custom = workspaceCustomLabel();
            return custom.length > 0 ? custom : stockWorkspaceLabelFor(value, vertical);
        }
        const pack = workspaceIconPackFor(style);
        const symbol = pack && Array.isArray(pack.symbols)
            ? String(pack.symbols[value - 1] || "") : "";
        return symbol.length > 0 ? symbol : stockWorkspaceLabelFor(value, vertical);
    }

    function workspaceLabelFor(id) {
        return composeWorkspaceLabel(id, false);
    }

    function workspaceVerticalLabelFor(id) {
        return composeWorkspaceLabel(id, true);
    }

    function launcherIcon() {
        const appearance = data().bar_appearance || ({});
        const value = appearance.launcher_icon;
        if (identityLabelValid(value))
            return value;
        return "";
    }

    function lockscreenAnimationPreference() {
        const value = String(data().lockscreen_animation || "split");
        for (const preset of lockscreenAnimationPresets) {
            if (preset.key === value)
                return value;
        }
        return "split";
    }

    function lockscreenEntryTransition() {
        const value = String(data().lockscreen_entry_transition || "fade");
        for (const preset of lockscreenEntryTransitionPresets) {
            if (preset.key === value)
                return value;
        }
        return "fade";
    }

    function lockscreenEntryTransitionDuration() {
        const value = Math.round(Number(data().lockscreen_entry_transition_duration));
        return Number.isFinite(value)
            ? Math.max(800, Math.min(6000, value)) : 1800;
    }

    function lockscreenBooleanPreference(field, fallback) {
        const value = data()[field];
        return typeof value === "boolean" ? value : fallback;
    }

    function lockscreenLogoPhysicsHz() {
        const value = Math.round(Number(data().lockscreen_logo_physics_hz));
        return [30, 60, 90].indexOf(value) >= 0 ? value : 30;
    }

    function lockscreenVisualizer() {
        const defaults = root.defaultLockscreenVisualizer;
        const value = data().lockscreen_visualizer;
        if (!value || typeof value !== "object" || Array.isArray(value))
            return defaults;

        const enabled = typeof value.enabled === "boolean" ? value.enabled : defaults.enabled;
        const x = Number(value.x ?? defaults.x);
        const y = Number(value.y ?? defaults.y);
        const scale = Number(value.scale ?? defaults.scale);
        const stretchX = Number(value.stretch_x ?? defaults.stretch_x);
        const stretchY = Number(value.stretch_y ?? defaults.stretch_y);
        const opacity = Number(value.opacity ?? defaults.opacity);
        const rotation = Number(value.rotation ?? defaults.rotation);
        const color = String(value.color ?? defaults.color).toLowerCase();
        const bands = Number(value.bands ?? defaults.bands);
        const gap = Number(value.gap ?? defaults.gap);
        const height = Number(value.height ?? defaults.height);
        const sensitivity = Number(value.sensitivity ?? defaults.sensitivity);
        const shape = String(value.shape ?? defaults.shape);
        const bend = Number(value.bend ?? defaults.bend);
        const performance = String(value.performance ?? defaults.performance);

        if (!Number.isFinite(x) || x < 0.05 || x > 0.95
                || !Number.isFinite(y) || y < 0.08 || y > 0.92
                || !Number.isFinite(scale) || scale < 0.5 || scale > 100
                || !Number.isFinite(stretchX) || stretchX < 0.25 || stretchX > 4
                || !Number.isFinite(stretchY) || stretchY < 0.25 || stretchY > 4
                || !Number.isFinite(opacity) || opacity < 0 || opacity > 100
                || !Number.isFinite(rotation) || rotation < -180 || rotation > 180
                || (color !== "auto" && !/^#[0-9a-f]{6}$/.test(color))
                || !Number.isInteger(bands) || bands < 4 || bands > 64
                || !Number.isInteger(gap) || gap < 0 || gap > 24
                || !Number.isInteger(height) || height < 25 || height > 300
                || !Number.isInteger(sensitivity) || sensitivity < 25 || sensitivity > 300
                || ["straight", "arc", "circle"].indexOf(shape) < 0
                || ["balanced", "responsive", "high"].indexOf(performance) < 0
                || !Number.isInteger(bend) || bend < -2000 || bend > 2000)
            return defaults;

        return ({
            enabled: enabled,
            x: x,
            y: y,
            scale: scale,
            stretch_x: stretchX,
            stretch_y: stretchY,
            opacity: Math.round(opacity),
            rotation: rotation,
            color: color,
            bands: bands,
            gap: gap,
            height: height,
            sensitivity: sensitivity,
            shape: shape,
            bend: bend,
            performance: performance
        });
    }

    function lockscreenBackgroundOpacity() {
        const value = Number(data().lockscreen_background_opacity);
        if (!Number.isFinite(value) || !Number.isInteger(value) || value < 0 || value > 100)
            return 100;
        return value;
    }

    function lockscreenPreviousBackgroundOpacity() {
        const value = Number(data().lockscreen_background_opacity_previous);
        if (Number.isFinite(value) && Number.isInteger(value) && value >= 0 && value < 100)
            return value;
        const current = lockscreenBackgroundOpacity();
        return current < 100 ? current : 100;
    }

    function lockscreenAudioReactiveEnabled() {
        return lockscreenBooleanPreference("lockscreen_audio_reactive", true);
    }

    function lockscreenMouseInteractiveEnabled() {
        return lockscreenBooleanPreference("lockscreen_mouse_interactive", true);
    }

    function lockscreenShowLogo() {
        return lockscreenBooleanPreference("lockscreen_show_logo", true);
    }

    function lockscreenShowTime() {
        return lockscreenBooleanPreference("lockscreen_show_time", false);
    }

    function lockscreenShowDate() {
        return lockscreenBooleanPreference("lockscreen_show_date", false);
    }

    function lockscreenShowUsername() {
        return lockscreenBooleanPreference("lockscreen_show_username", false);
    }

    function lockscreenShowWeather() {
        return lockscreenBooleanPreference("lockscreen_show_weather", false);
    }


    function lockscreenBackground() {
        const value = String(data().lockscreen_background || "");
        return ["black", "wallpaper", "color"].indexOf(value) >= 0 ? value : "black";
    }

    function lockscreenBackgroundColor() {
        const value = String(data().lockscreen_background_color || "#000000").toLowerCase();
        return /^#[0-9a-f]{6}$/.test(value) ? value : "#000000";
    }

    function lockscreenWallpaperPath() {
        const value = data().lockscreen_wallpaper_path;
        if (typeof value !== "string" || !value.startsWith("/")
                || value.indexOf("://") >= 0 || /[\u0000-\u001f\u007f-\u009f]/.test(value))
            return "";
        return value;
    }

    function lockscreenWallpaperFit() {
        const value = String(data().lockscreen_wallpaper_fit || "");
        return ["cover", "contain"].indexOf(value) >= 0 ? value : "cover";
    }

    function lockscreenWallpaperFocalX() {
        const value = Number(data().lockscreen_wallpaper_focal_x);
        return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0.5;
    }

    function lockscreenWallpaperFocalY() {
        const value = Number(data().lockscreen_wallpaper_focal_y);
        return Number.isFinite(value) ? Math.max(0, Math.min(1, value)) : 0.5;
    }

    function lockscreenOverlayMode() {
        const value = String(data().lockscreen_overlay_mode || "");
        return ["none", "dark", "light"].indexOf(value) >= 0 ? value : "none";
    }

    function lockscreenOverlayStrength() {
        const value = Number(data().lockscreen_overlay_strength);
        return Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0;
    }

    function lockscreenWallpaperBlur() {
        const value = Number(data().lockscreen_wallpaper_blur);
        return Number.isFinite(value) ? Math.max(0, Math.min(200, Math.round(value))) : 10;
    }

    function lockscreenBlurStyle() {
        const value = String(data().lockscreen_blur_style || "pixelated");
        return ["smooth", "pixelated"].indexOf(value) >= 0 ? value : "pixelated";
    }

    function lockscreenWeatherUnits() {
        const value = String(data().lockscreen_weather_units || "auto");
        return ["auto", "fahrenheit", "celsius"].indexOf(value) >= 0 ? value : "auto";
    }

    function lockscreenWeatherLocation() {
        const value = data().lockscreen_weather_location;
        if (typeof value !== "string")
            return "";
        const trimmed = value.trim();
        const points = Array.from(trimmed);
        if (points.length > 96)
            return "";
        for (const point of points) {
            const code = point.codePointAt(0);
            if ((code >= 0 && code <= 31) || (code >= 127 && code <= 159))
                return "";
        }
        return trimmed;
    }

    function lockscreenLayoutPoint(value, fallback, password) {
        const fallbackColor = String(fallback.color || "auto");
        const fallbackPoint = ({
            x: fallback.x, y: fallback.y, scale: fallback.scale,
            stretch_x: fallback.stretch_x, stretch_y: fallback.stretch_y,
            opacity: fallback.opacity, rotation: fallback.rotation || 0, color: fallbackColor
        });
        if (!value || typeof value !== "object" || Array.isArray(value))
            return fallbackPoint;
        const x = Number(value.x);
        const y = Number(value.y);
        const scale = Number(value.scale === undefined ? 1 : value.scale);
        const stretchX = Number(value.stretch_x === undefined ? 1 : value.stretch_x);
        const stretchY = Number(value.stretch_y === undefined ? 1 : value.stretch_y);
        const opacity = Number(value.opacity === undefined ? 100 : value.opacity);
        const rotation = Number(value.rotation === undefined ? 0 : value.rotation);
        const rawColor = String(value.color === undefined ? "auto" : value.color);
        const color = rawColor === "auto" || /^#[0-9a-fA-F]{6}$/.test(rawColor)
            ? rawColor.toLowerCase() : fallbackColor;
        const minX = password ? 0.15 : 0.05;
        const maxX = password ? 0.85 : 0.95;
        const minY = password ? 0.20 : 0.08;
        const maxY = password ? 0.86 : 0.92;
        const minOpacity = password ? 20 : 0;
        if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(scale)
                || !Number.isFinite(stretchX) || !Number.isFinite(stretchY)
                || !Number.isFinite(opacity) || !Number.isFinite(rotation)
                || x < minX || x > maxX || y < minY || y > maxY
                || scale < 0.50 || scale > 100.00
                || stretchX < 0.25 || stretchX > 4.00
                || stretchY < 0.25 || stretchY > 4.00
                || opacity < minOpacity || opacity > 100
                || rotation < -180 || rotation > 180)
            return fallbackPoint;
        return ({ x: x, y: y, scale: scale, stretch_x: stretchX,
            stretch_y: stretchY, opacity: opacity, rotation: rotation, color: color });
    }
    function lockscreenLayout() {
        const defaults = root.defaultLockscreenLayout;
        const value = data().lockscreen_layout;
        if (!value || typeof value !== "object" || Array.isArray(value))
            return defaults;
        return ({
            logo: lockscreenLayoutPoint(value.logo, defaults.logo, false),
            time: lockscreenLayoutPoint(value.time, defaults.time, false),
            date: lockscreenLayoutPoint(value.date, defaults.date, false),
            username: lockscreenLayoutPoint(value.username, defaults.username, false),
            weather: lockscreenLayoutPoint(value.weather, defaults.weather, false),
            password: lockscreenLayoutPoint(value.password, defaults.password, true)
        });
    }

    function lockscreenCustomImageSpawnMode(value) {
        const key = String(value === undefined ? "none" : value);
        for (const preset of lockscreenCustomImageSpawnPresets) {
            if (preset.key === key)
                return key;
        }
        return "none";
    }

    function lockscreenCustomImages() {
        const value = data().lockscreen_custom_images;
        if (!Array.isArray(value) || value.length > 12)
            return [];
        const result = [];
        const ids = ({});
        for (const raw of value) {
            if (!raw || typeof raw !== "object" || Array.isArray(raw))
                return [];
            const id = String(raw.id || "");
            const path = String(raw.path || "");
            const x = Number(raw.x);
            const y = Number(raw.y);
            const scale = Number(raw.scale);
            const stretchX = Number(raw.stretch_x);
            const stretchY = Number(raw.stretch_y);
            const opacity = Number(raw.opacity);
            const rotation = Number(raw.rotation === undefined ? 0 : raw.rotation);
            const spawnAnimation = lockscreenCustomImageSpawnMode(raw.spawn_animation);
            const spawnTiming = String(raw.spawn_timing || "") === "after-logo" ? "after-logo" : "during-logo";
            if (!/^image-[A-Za-z0-9_-]{1,64}$/.test(id) || ids[id]
                    || !path.startsWith("/") || path.indexOf("://") >= 0
                    || /[\u0000-\u001f\u007f-\u009f]/.test(path)
                    || !Number.isFinite(x) || x < 0.05 || x > 0.95
                    || !Number.isFinite(y) || y < 0.08 || y > 0.92
                    || !Number.isFinite(scale) || scale < 0.50 || scale > 100.00
                    || !Number.isFinite(stretchX) || stretchX < 0.25 || stretchX > 4.00
                    || !Number.isFinite(stretchY) || stretchY < 0.25 || stretchY > 4.00
                    || !Number.isFinite(opacity) || opacity < 0 || opacity > 100
                    || !Number.isFinite(rotation) || rotation < -180 || rotation > 180
                    || typeof raw.visible !== "boolean")
                return [];
            ids[id] = true;
            result.push(({ id: id, path: path, x: x, y: y, scale: scale,
                stretch_x: stretchX, stretch_y: stretchY,
                opacity: opacity, rotation: rotation,
                spawn_animation: spawnAnimation, spawn_timing: spawnTiming, visible: raw.visible }));
        }
        return result;
    }

    function lockscreenTimezoneClocks() {
        const value = data().lockscreen_timezone_clocks;
        if (!Array.isArray(value) || value.length > 12) return [];
        const result = []; const ids = ({});
        for (const raw of value) {
            if (!raw || typeof raw !== "object" || Array.isArray(raw)) return [];
            const id = String(raw.id || ""); const timezone = String(raw.timezone || "UTC");
            const format = String(raw.format || "24h") === "12h" ? "12h" : "24h";
            const x = Number(raw.x), y = Number(raw.y), scale = Number(raw.scale);
            const sx = Number(raw.stretch_x), sy = Number(raw.stretch_y), opacity = Number(raw.opacity), rotation = Number(raw.rotation);
            const color = String(raw.color || "auto").toLowerCase();
            if (!/^timezone-[A-Za-z0-9_-]{1,64}$/.test(id) || ids[id]
                    || timezone.startsWith("/") || timezone.indexOf("..") >= 0 || /[\u0000-\u001f\u007f-\u009f]/.test(timezone)
                    || !Number.isFinite(x) || x < 0.05 || x > 0.95 || !Number.isFinite(y) || y < 0.08 || y > 0.92
                    || !Number.isFinite(scale) || scale < 0.5 || scale > 100 || !Number.isFinite(sx) || sx < 0.25 || sx > 4
                    || !Number.isFinite(sy) || sy < 0.25 || sy > 4 || !Number.isFinite(opacity) || opacity < 0 || opacity > 100
                    || !Number.isFinite(rotation) || rotation < -180 || rotation > 180
                    || (color !== "auto" && !/^#[0-9a-f]{6}$/.test(color)) || typeof raw.visible !== "boolean") return [];
            ids[id] = true;
            result.push(({ id: id, timezone: timezone, format: format, show_label: raw.show_label !== false, x: x, y: y, scale: scale,
                stretch_x: sx, stretch_y: sy, opacity: opacity, rotation: rotation, color: color, visible: raw.visible }));
        }
        return result;
    }

    function lockscreenCustomTexts() {
        const value = data().lockscreen_custom_texts;
        if (!Array.isArray(value) || value.length > 12) return [];
        const result = []; const ids = ({});
        for (const raw of value) {
            if (!raw || typeof raw !== "object" || Array.isArray(raw)) return [];
            const id = String(raw.id || ""); const text = String(raw.text === undefined ? "Custom Text" : raw.text);
            const variants = Array.isArray(raw.variants) ? raw.variants.map(value => String(value)) : [];
            const alignment = ["left", "center", "right"].indexOf(String(raw.alignment)) >= 0 ? String(raw.alignment) : "center";
            const x = Number(raw.x), y = Number(raw.y), scale = Number(raw.scale);
            const sx = Number(raw.stretch_x), sy = Number(raw.stretch_y), opacity = Number(raw.opacity), rotation = Number(raw.rotation);
            const color = String(raw.color || "auto").toLowerCase();
            if (!/^text-[A-Za-z0-9_-]{1,64}$/.test(id) || ids[id] || text.length > 4096 || variants.length > 32
                    || variants.some(value => value.length > 4096)
                    || !Number.isFinite(x) || x < 0.05 || x > 0.95 || !Number.isFinite(y) || y < 0.08 || y > 0.92
                    || !Number.isFinite(scale) || scale < 0.5 || scale > 100 || !Number.isFinite(sx) || sx < 0.25 || sx > 4
                    || !Number.isFinite(sy) || sy < 0.25 || sy > 4 || !Number.isFinite(opacity) || opacity < 0 || opacity > 100
                    || !Number.isFinite(rotation) || rotation < -180 || rotation > 180
                    || (color !== "auto" && !/^#[0-9a-f]{6}$/.test(color)) || typeof raw.visible !== "boolean") return [];
            ids[id] = true;
            result.push(({ id: id, text: text, variants: variants, randomize: raw.randomize === true,
                alignment: alignment, x: x, y: y, scale: scale, stretch_x: sx, stretch_y: sy,
                opacity: opacity, rotation: rotation, color: color, visible: raw.visible }));
        }
        return result;
    }

    function updateNotificationsEnabled() {
        return data().update_notifications_enabled !== false;
    }

    function monitorState(name) {
        const d = data();
        return d.monitors[name] || ({});
    }

    function hiddenWorkspaceIds() {
        const appearance = data().bar_appearance || ({});
        const values = Array.isArray(appearance.hidden_workspaces)
            ? appearance.hidden_workspaces : [];
        const result = [];
        for (const raw of values) {
            const value = workspaceId(raw);
            if (value > 0 && result.indexOf(value) < 0)
                result.push(value);
        }
        return result;
    }

    function workspaceVisible(id) {
        const value = workspaceId(id);
        return value > 0 && hiddenWorkspaceIds().indexOf(value) < 0;
    }

    function activeWorkspaceIdForMonitor(name) {
        const workspaces = Hyprland.workspaces.values;
        for (const workspace of workspaces) {
            if (workspace && workspace.monitor && workspace.monitor.name === name
                    && workspace.active)
                return workspaceId(workspace.id);
        }
        return 0;
    }

    function workspaceHiddenForMonitor(name) {
        const workspace = activeWorkspaceIdForMonitor(name);
        return workspace > 0 && !workspaceVisible(workspace);
    }

    function enabledFor(name) {
        const dependency = revision;
        const idleDependency = idleRevision;
        if (idleHidden())
            return false;

        if (liveEnabled[name] !== undefined) {
            if (!liveEnabled[name])
                return false;
            if (workspaceHiddenForMonitor(name))
                return false;
            return true;
        }

        const d = data();
        if (!d.enabled)
            return false;
        const mon = d.monitors[name];
        const enabled = !mon || mon.enabled === undefined ? true : !!mon.enabled;
        if (!enabled)
            return false;
        if (workspaceHiddenForMonitor(name))
            return false;
        return true;
    }

    function autoHideFor(name) {
        const dependency = revision;
        if (liveAutoHide[name] !== undefined)
            return !!liveAutoHide[name];
        return monitorState(name).auto_hide === true;
    }

    function positionFor(name) {
        const dependency = revision;
        if (livePositions[name] !== undefined)
            return livePositions[name];
        const mon = monitorState(name);
        const pos = mon.position || "top";
        return ["top", "bottom", "left", "right"].indexOf(pos) >= 0 ? pos : "top";
    }

    function clockDateFor(name) {
        const dependency = revision;
        return monitorState(name).clock_date === true;
    }

    function barSizeFor(name, vertical) {
        const dependency = revision;
        const override = liveBarSizes[name];
        const custom = override !== undefined
            ? Number(override)
            : Number(monitorState(name).bar_size || 0);
        if (Number.isFinite(custom) && custom >= 20 && custom <= 80)
            return Math.round(custom);
        return vertical ? 36 : 28;
    }

    function iconScaleFor(name) {
        const dependency = revision;
        const override = liveIconScales[name];
        const mon = monitorState(name);
        const percent = Number(override !== undefined
            ? override
            : (mon.icon_scale === undefined ? 100 : mon.icon_scale));
        if (!Number.isFinite(percent))
            return 1.0;
        return Math.max(50, Math.min(200, percent)) / 100.0;
    }

    function barTransparencyFor(name) {
        const dependency = revision;
        const override = liveBarTransparencies[name];
        const mon = monitorState(name);
        const percent = Number(override !== undefined
            ? override
            : (mon.bar_transparency === undefined ? 0 : mon.bar_transparency));
        if (!Number.isFinite(percent))
            return 0;
        return Math.max(0, Math.min(100, Math.round(percent)));
    }

    function launcherViewFor(name) {
        const d = data();
        const defaults = launcherDefaultSizeFor(name);
        const rawView = (d.launcher_sizes || ({}))[name];
        const view = rawView && typeof rawView === "object" && !Array.isArray(rawView)
            ? rawView : ({});
        // Only a save written by the current explicit-save implementation, or
        // the old intentional locked flag, may survive reopening the launcher.
        // Historical auto-written drafts are deliberately ignored.
        const saved = (view.saved === true
                && Number(view.save_version || 0) >= explicitSaveVersion)
            || view.locked === true;
        const rawWidth = Number(view.width);
        const rawHeight = Number(view.height);
        const validWidth = Number.isFinite(rawWidth) && rawWidth >= 1 && rawWidth <= 16384;
        const validHeight = Number.isFinite(rawHeight) && rawHeight >= 1 && rawHeight <= 16384;

        let rawTextScale = view.text_scale;
        if (rawTextScale === undefined && view.text_size !== undefined)
            rawTextScale = Number(view.text_size) * 100 / defaultAppTextSize;

        let rawIconScale = view.icon_scale;
        if (rawIconScale === undefined && view.icon_size !== undefined)
            rawIconScale = Number(view.icon_size) * 100 / defaultAppIconSize;

        const textScale = Number(rawTextScale === undefined ? 100 : rawTextScale);
        const iconScale = Number(rawIconScale === undefined ? 100 : rawIconScale);

        if (!saved) {
            return ({
                saved: false,
                locked: false,
                width: defaults.width,
                height: defaults.height,
                centered: false,
                textScale: 100,
                iconScale: 100
            });
        }

        return ({
            saved: true,
            locked: view.locked === true && validWidth && validHeight,
            width: validWidth ? Math.round(rawWidth) : defaults.width,
            height: validHeight ? Math.round(rawHeight) : defaults.height,
            centered: view.centered === true,
            textScale: Number.isFinite(textScale)
                ? Math.max(50, Math.min(200, Math.round(textScale))) : 100,
            iconScale: Number.isFinite(iconScale)
                ? Math.max(50, Math.min(200, Math.round(iconScale))) : 100
        });
    }

    function applicationSizeLockedFor(name) {
        return launcherViewFor(name).locked;
    }

    function launcherWidthFor(name, globalOnly) {
        return launcherViewFor(name).width;
    }

    function launcherHeightFor(name, globalOnly) {
        return launcherViewFor(name).height;
    }

    function appTextScaleFor(name) {
        return launcherViewFor(name).textScale;
    }

    function appIconScaleFor(name) {
        return launcherViewFor(name).iconScale;
    }

    function launcherCenteredFor(name) {
        return launcherViewFor(name).centered;
    }

    function flyoutViewFor(collection, name, referenceWidth, referenceHeight) {
        const d = data();
        const defaults = adaptiveDefaultSizeFor(name, referenceWidth, referenceHeight);
        const views = d[collection] && typeof d[collection] === "object"
            ? d[collection] : ({});
        const raw = views[name];
        const view = raw && typeof raw === "object" && !Array.isArray(raw)
            ? raw : ({});
        const explicitlySaved = view.saved === true
            && Number(view.save_version || 0) >= explicitSaveVersion;

        if (!explicitlySaved) {
            return ({
                saved: false,
                width: defaults.width,
                height: defaults.height,
                textScale: 100,
                iconScale: 100
            });
        }

        const width = Number(view.width);
        const height = Number(view.height);
        const textScale = Number(view.text_scale === undefined ? 100 : view.text_scale);
        const iconScale = Number(view.icon_scale === undefined ? 100 : view.icon_scale);

        return ({
            saved: true,
            width: Number.isFinite(width) && width >= 1 && width <= 16384
                ? Math.round(width) : defaults.width,
            height: Number.isFinite(height) && height >= 1 && height <= 16384
                ? Math.round(height) : defaults.height,
            textScale: Number.isFinite(textScale)
                ? Math.max(50, Math.min(200, Math.round(textScale))) : 100,
            iconScale: Number.isFinite(iconScale)
                ? Math.max(50, Math.min(200, Math.round(iconScale))) : 100
        });
    }

    function clipboardViewFor(name) {
        return flyoutViewFor("clipboard_views", name,
            referenceClipboardWidth, referenceClipboardHeight);
    }

    function notificationPopupLimit() {
        const d = data();
        if (Number(d.notification_popup_limit_save_version || 0) < explicitSaveVersion)
            return defaultNotificationPopupLimit;
        const value = Number(d.notification_popup_limit);
        if (!Number.isFinite(value))
            return defaultNotificationPopupLimit;
        return Math.max(1, Math.min(20, Math.round(value)));
    }

    function notificationPopupPositionFor(name) {
        const positions = data().notification_popup_positions || ({});
        const value = String(positions[name] || "automatic");
        return [
            "automatic",
            "top-left",
            "top-center",
            "top-right",
            "bottom-left",
            "bottom-center",
            "bottom-right"
        ].indexOf(value) >= 0 ? value : "automatic";
    }

    function notificationViewFor(name) {
        return flyoutViewFor("notification_views", name,
            referenceNotificationWidth, referenceNotificationHeight);
    }

    function quickSettingsViewFor(name) {
        return flyoutViewFor("quick_settings_views", name,
            referenceQuickSettingsWidth, referenceQuickSettingsHeight);
    }

    function quickSettingsLayoutFor(name) {
        const layouts = data().quick_settings_layouts || ({});
        const raw = layouts[name] && typeof layouts[name] === "object"
            && !Array.isArray(layouts[name]) ? layouts[name] : ({});
        return normalizeQuickSettingsLayout(raw);
    }

    function quickSettingsPresets() {
        const raw = data().quick_settings_layout_presets || ({});
        return Object.keys(raw).filter(name =>
            /^[A-Za-z0-9][A-Za-z0-9 _.-]{0,47}$/.test(name)
            && raw[name] && typeof raw[name] === "object"
            && Array.isArray(raw[name].order) && Array.isArray(raw[name].hidden))
            .sort().map(name => Object.assign({ name: name }, normalizeQuickSettingsLayout(raw[name])));
    }

    function normalizeQuickSettingsLayout(raw) {
        const defaults = defaultQuickSettingsSectionOrder;
        const order = [];
        const rawOrder = Array.isArray(raw.order) ? raw.order : [];

        for (const value of rawOrder) {
            const sectionId = String(value || "");
            if (defaults.indexOf(sectionId) >= 0 && order.indexOf(sectionId) < 0)
                order.push(sectionId);
        }
        for (const sectionId of defaults) {
            if (order.indexOf(sectionId) < 0)
                order.push(sectionId);
        }

        const hidden = [];
        const rawHidden = Array.isArray(raw.hidden) ? raw.hidden : [];
        for (const value of rawHidden) {
            const sectionId = String(value || "");
            if (defaults.indexOf(sectionId) >= 0 && hidden.indexOf(sectionId) < 0)
                hidden.push(sectionId);
        }

        return ({
            order: order,
            hidden: hidden.length < order.length ? hidden : []
        });
    }

    function networkViewFor(name) {
        return flyoutViewFor("network_views", name,
            referenceNetworkWidth, referenceNetworkHeight);
    }

    function bluetoothViewFor(name) {
        return flyoutViewFor("bluetooth_views", name,
            referenceBluetoothWidth, referenceBluetoothHeight);
    }

    function batteryViewFor(name) {
        return flyoutViewFor("battery_views", name,
            referenceBatteryWidth, referenceBatteryHeight);
    }

    function aiViewFor(name) {
        return flyoutViewFor("ai_views", name,
            referenceAiWidth, referenceAiHeight);
    }

    function captureAllowedFor(surface) {
        const allowed = data().capture_allowed || ({});
        return allowed[surface] === true;
    }

    function appTextSizeFor(name, globalOnly) {
        return Math.max(7, Math.round(defaultAppTextSize * appTextScaleFor(name) / 100));
    }

    function appIconSizeFor(name, globalOnly) {
        return Math.max(9, Math.round(defaultAppIconSize * appIconScaleFor(name) / 100));
    }
}
